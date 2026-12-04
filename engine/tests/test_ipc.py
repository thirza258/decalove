"""The IPC contract, over a real socket: authentication, envelopes, limits, cancellation."""

from __future__ import annotations

import asyncio
import json
import os
import stat

import pytest

from engine.ipc.server import EngineServer
from shared.contracts import protocol as P

SECRET = "s" * 32


class Peer:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer
        self.events: list[dict] = []

    async def send(self, message: dict | bytes) -> None:
        data = message if isinstance(message, bytes) else (json.dumps(message) + "\n").encode()
        self.writer.write(data)
        await self.writer.drain()

    async def recv(self, timeout: float = 10.0) -> dict | None:
        while True:
            line = await asyncio.wait_for(self.reader.readline(), timeout)
            if not line:
                return None
            message = json.loads(line)
            if "id" not in message and "method" in message:
                self.events.append(message)
                continue
            return message

    async def call(self, method: str, params: dict | None = None, id_: str = "r1") -> dict:
        await self.send(P.request(id_, method, params))
        return await self.recv()

    async def closed(self, timeout: float = 5.0) -> bool:
        try:
            return await asyncio.wait_for(self.reader.read(), timeout) == b""
        except (ConnectionError, OSError):
            return True


@pytest.fixture(params=["unix", "tcp"])
async def server(core, request):
    if request.param == "unix" and os.name != "posix":
        pytest.skip("no Unix sockets here")
    srv = EngineServer(core, SECRET, request.param)
    await srv.start()
    yield srv
    await srv.stop()


async def connect(srv: EngineServer, hello: bool = True) -> Peer:
    if srv.transport == "unix":
        reader, writer = await asyncio.open_unix_connection(srv.address, limit=P.MAX_MESSAGE_BYTES * 2)
    else:
        host, port = srv.address.rsplit(":", 1)
        reader, writer = await asyncio.open_connection(host, int(port), limit=P.MAX_MESSAGE_BYTES * 2)
    peer = Peer(reader, writer)
    if hello:
        reply = await peer.call("session.hello", {"secret": SECRET}, "hello")
        assert reply["result"]["protocol_version"] == P.PROTOCOL_VERSION
    return peer


async def test_listens_only_locally_and_privately(server):
    if server.transport == "unix":
        assert stat.S_IMODE(os.stat(server.socket_dir).st_mode) == 0o700
        assert stat.S_IMODE(os.stat(server.address).st_mode) == 0o600
    else:
        assert server.address.startswith("127.0.0.1:")


async def test_hello_returns_capabilities_and_health(server):
    peer = await connect(server, hello=False)
    reply = await peer.call("session.hello", {"secret": SECRET, "client": "test"}, "h")
    body = reply["result"]
    assert reply["id"] == "h" and reply["protocol_version"] == 1
    assert "game.next_batch" in body["capabilities"] and "game.resume" in body["capabilities"]
    assert body["health"]["narrator"] == "scripted (offline)"


async def test_wrong_secret_is_refused_and_the_connection_closed(server):
    peer = await connect(server, hello=False)
    reply = await peer.call("session.hello", {"secret": "x" * 32}, "h")
    assert reply["error"]["code"] == P.UNAUTHENTICATED
    assert await peer.closed()


async def test_any_request_before_hello_is_refused(server):
    peer = await connect(server, hello=False)
    reply = await peer.call("library.list", {}, "early")
    assert reply["error"]["code"] == P.UNAUTHENTICATED
    assert await peer.closed()


async def test_silent_connections_are_dropped_after_the_hello_timeout(server, monkeypatch):
    monkeypatch.setattr(P, "HELLO_TIMEOUT_S", 0.2)
    peer = await connect(server, hello=False)
    assert await peer.closed(3)


async def test_unsupported_protocol_version_is_refused(server):
    peer = await connect(server)
    await peer.send({"jsonrpc": "2.0", "id": "v", "method": "engine.health", "params": {}, "protocol_version": 99})
    reply = await peer.recv()
    assert reply["error"]["code"] == P.UNSUPPORTED_VERSION
    assert reply["error"]["data"] == {"supported": [1]}


async def test_unknown_method_and_invalid_params_are_refused(server):
    peer = await connect(server)
    assert (await peer.call("game.explode", {}))["error"]["code"] == P.METHOD_NOT_FOUND
    bad = await peer.call("game.next_batch", {"game_id": "x", "limit": 5000}, "p")
    assert bad["error"]["code"] == P.INVALID_PARAMS
    extra = await peer.call("engine.health", {"surprise": 1}, "e")
    assert extra["error"]["code"] == P.INVALID_PARAMS
    unconfirmed = await peer.call("game.delete", {"game_id": "abc"}, "d")
    assert unconfirmed["error"]["code"] == P.INVALID_PARAMS, "deleting needs explicit confirmation"


async def test_malformed_json_and_envelopes_are_refused_but_the_session_survives(server):
    peer = await connect(server)
    await peer.send(b"{not json\n")
    assert (await peer.recv())["error"]["code"] == P.PARSE_ERROR
    await peer.send({"id": "x", "method": "engine.health", "protocol_version": 1})
    assert (await peer.recv())["error"]["code"] == P.INVALID_REQUEST
    await peer.send(b"[1, 2, 3]\n")
    assert (await peer.recv())["error"]["code"] == P.INVALID_REQUEST
    assert "result" in await peer.call("engine.health", {}, "ok")


async def test_stale_or_unknown_ids_are_reported_as_not_found(server):
    peer = await connect(server)
    reply = await peer.call("game.get", {"game_id": "0" * 32}, "g")
    assert reply["error"]["code"] == P.NOT_FOUND
    reply = await peer.call("save.load", {"save_id": "0" * 32}, "s")
    assert reply["error"]["code"] == P.NOT_FOUND


async def test_oversized_messages_close_the_connection(server):
    peer = await connect(server)
    await peer.send(b'{"pad": "' + b"x" * (P.MAX_MESSAGE_BYTES + 10) + b'"}\n')
    reply = await peer.recv()
    assert reply["error"]["code"] == P.INVALID_REQUEST
    assert await peer.closed()


async def test_full_turn_over_ipc_with_progress_events(server):
    peer = await connect(server)
    state = (await peer.call("game.create", {"player_name": "Ari", "title": "IPC"}, "c"))["result"]["state"]
    game_id = state["game_id"]
    decision = None
    for n in range(20):
        out = (await peer.call("game.next_batch", {"game_id": game_id, "limit": 20, "wait_ms": 2000}, f"n{n}"))["result"]
        decision = next((s for s in out["steps"] if s["type"] in ("choice", "prompt")), None)
        if decision:
            break
    assert decision and decision["index"] == 14
    choice = decision["next_choices"][0]["id"]
    reply = await peer.call("game.submit_action", {"game_id": game_id, "request_id": "turn-1", "action": {
        "type": "choice", "step_id": decision["step_id"], "choice_id": choice}}, "act")
    assert reply["result"]["batch_id"]
    # The same request id is idempotent: a resend never queues a second turn.
    again = await peer.call("game.submit_action", {"game_id": game_id, "request_id": "turn-1", "action": {
        "type": "choice", "step_id": decision["step_id"], "choice_id": choice}}, "act2")
    assert again["result"]["batch_id"] == reply["result"]["batch_id"]
    for n in range(40):
        out = (await peer.call("game.next_batch", {"game_id": game_id, "limit": 20, "wait_ms": 3000}, f"m{n}"))["result"]
        if out["status"] == "ready" and any(s["index"] > 19 for s in out["steps"]):
            break
    else:
        raise AssertionError("the answered turn never arrived")
    await asyncio.sleep(0.6)
    progress = [e for e in peer.events if e["method"] == "generation.progress"]
    assert progress and all(e["params"]["game_id"] == game_id for e in progress)
    assert all(e["params"]["progress"] is None for e in progress), "progress is never faked"


async def test_cancellation_answers_cancelled_and_commits_nothing(server, core, monkeypatch):
    peer = await connect(server)
    state = (await peer.call("game.create", {}, "c"))["result"]["state"]
    game_id = state["game_id"]
    started = asyncio.Event()

    async def slow_next_batch(*args, **kwargs):
        started.set()
        await asyncio.sleep(30)
        raise AssertionError("not reached")

    monkeypatch.setattr(core, "next_batch", slow_next_batch)
    await peer.send(P.request("slow", "game.next_batch", {"game_id": game_id}))
    await asyncio.wait_for(started.wait(), 5)
    await peer.send({"jsonrpc": "2.0", "method": "$/cancel", "params": {"id": "slow"}, "protocol_version": 1})
    reply = await peer.recv()
    assert reply["id"] == "slow" and reply["error"]["code"] == P.CANCELLED
    monkeypatch.undo()
    after = (await peer.call("game.get", {"game_id": game_id}, "g"))["result"]["state"]
    assert after["current_step_index"] == -1


async def test_too_many_requests_in_flight_get_busy(server, core, monkeypatch):
    peer = await connect(server)
    gate = asyncio.Event()

    async def held(*args, **kwargs):
        await gate.wait()
        return {"ok": True}

    monkeypatch.setattr(core, "integrity", held)
    for n in range(P.MAX_IN_FLIGHT):
        await peer.send(P.request(f"q{n}", "diagnostics.integrity", {}))
    await asyncio.sleep(0.2)
    reply = await peer.call("diagnostics.integrity", {}, "overflow")
    assert reply["error"]["code"] == P.BUSY
    gate.set()
    answered = {(await peer.recv())["id"] for _ in range(P.MAX_IN_FLIGHT)}
    assert len(answered) == P.MAX_IN_FLIGHT


async def test_a_duplicate_running_id_is_refused(server, core, monkeypatch):
    peer = await connect(server)
    gate = asyncio.Event()

    async def held(*args, **kwargs):
        await gate.wait()
        return {"ok": True}

    monkeypatch.setattr(core, "integrity", held)
    await peer.send(P.request("dup", "diagnostics.integrity", {}))
    await asyncio.sleep(0.1)
    reply = await peer.call("diagnostics.integrity", {}, "dup")
    assert reply["error"]["code"] == P.INVALID_REQUEST
    gate.set()
    assert (await peer.recv())["result"] == {"ok": True}


async def test_unexpected_failures_do_not_leak_details(server, core, monkeypatch):
    peer = await connect(server)

    async def boom(*args, **kwargs):
        raise RuntimeError("secret internal path /Users/x/key=sk-abcdef123456")

    monkeypatch.setattr(core, "usage_get", boom)
    reply = await peer.call("usage.get", {}, "u")
    assert reply["error"]["code"] == P.INTERNAL_ERROR
    assert "sk-" not in json.dumps(reply)


async def test_settings_never_echo_secrets(server):
    peer = await connect(server)
    reply = await peer.call("settings.update", {"patch": {}, "secrets": {"llm.primary": "sk-test-1234567890"}}, "s")
    assert reply["result"]["secrets"]["llm.primary"] is True
    assert "sk-test-1234567890" not in json.dumps(reply)
    view = await peer.call("settings.get", {}, "g")
    assert "sk-test-1234567890" not in json.dumps(view)


async def test_shutdown_stops_the_server(server):
    peer = await connect(server)
    assert (await peer.call("engine.shutdown", {}, "bye"))["result"] == {"stopping": True}
    await asyncio.wait_for(server.stopped.wait(), 5)
    assert await peer.closed()
