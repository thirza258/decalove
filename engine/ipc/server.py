"""Local-only JSON-RPC server for the desktop UI.

Listens on a Unix domain socket in an owner-only directory, or on 127.0.0.1 with an
ephemeral port where Unix sockets are unavailable. Every connection must authenticate
with the per-launch secret before anything else; messages are size-limited, versioned and
schema-checked; requests run concurrently, can be cancelled, and push back when a client
sends too many at once.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import socket
import tempfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from engine.core import EngineCore, EngineError
from shared.contracts import protocol as P

log = logging.getLogger(__name__)


class Connection:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer
        self.lock = asyncio.Lock()
        self.tasks: dict[str, asyncio.Task] = {}
        self.authenticated = False

    async def send(self, message: dict) -> None:
        data = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
        async with self.lock:
            self.writer.write(data)
            await self.writer.drain()  # backpressure: a slow reader slows us down, never grows memory


class EngineServer:
    def __init__(self, core: EngineCore, secret: str, transport: str = "auto") -> None:
        self.core = core
        self.secret = secret
        self.transport = "tcp" if transport == "tcp" or (transport == "auto" and not hasattr(socket, "AF_UNIX")) else "unix"
        self.connections: set[Connection] = set()
        self.server: asyncio.AbstractServer | None = None
        self.address: str = ""
        self.socket_dir: Path | None = None
        self.stopped = asyncio.Event()
        core.emit = self.broadcast

    async def start(self) -> dict:
        if self.transport == "unix":
            self.socket_dir = Path(tempfile.mkdtemp(prefix="dl-"))
            os.chmod(self.socket_dir, 0o700)
            path = self.socket_dir / "engine.sock"
            self.server = await asyncio.start_unix_server(self._serve, path=str(path), limit=P.MAX_MESSAGE_BYTES)
            os.chmod(path, 0o600)
            self.address = str(path)
        else:
            self.server = await asyncio.start_server(self._serve, host="127.0.0.1", port=0, limit=P.MAX_MESSAGE_BYTES)
            port = self.server.sockets[0].getsockname()[1]
            self.address = f"127.0.0.1:{port}"
        return {"transport": self.transport, "address": self.address}

    async def stop(self) -> None:
        if self.stopped.is_set():
            return
        if self.server is not None:
            self.server.close()  # no new connections
        # Close live connections before waiting: since Python 3.12 ``wait_closed`` waits
        # for every connection handler, so waiting first would never return.
        for connection in list(self.connections):
            for task in list(connection.tasks.values()):
                task.cancel()
            with contextlib.suppress(Exception):
                connection.writer.close()
        if self.server is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.server.wait_closed(), 5)
        if self.socket_dir is not None:
            for item in self.socket_dir.iterdir():
                with contextlib.suppress(OSError):
                    item.unlink()
            with contextlib.suppress(OSError):
                self.socket_dir.rmdir()
        self.stopped.set()

    def broadcast(self, method: str, params: dict) -> None:
        message = P.event(method, params)
        for connection in list(self.connections):
            if connection.authenticated:
                asyncio.create_task(self._safe_send(connection, message))

    async def _safe_send(self, connection: Connection, message: dict) -> None:
        with contextlib.suppress(Exception):
            await connection.send(message)

    async def _read(self, connection: Connection, timeout: float | None) -> dict | None:
        try:
            line = await asyncio.wait_for(connection.reader.readline(), timeout)
        except (asyncio.LimitOverrunError, ValueError):
            await connection.send(P.error(None, P.INVALID_REQUEST, f"message larger than {P.MAX_MESSAGE_BYTES} bytes"))
            return None
        except asyncio.TimeoutError:
            return None
        if not line:
            return None
        try:
            message = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            await connection.send(P.error(None, P.PARSE_ERROR, "not valid JSON"))
            return {}
        return message if isinstance(message, dict) else {"_invalid": True}

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connection = Connection(reader, writer)
        try:
            hello = await self._read(connection, P.HELLO_TIMEOUT_S)
            if not hello or not await self._hello(connection, hello):
                return
            self.connections.add(connection)
            while True:
                message = await self._read(connection, None)
                if message is None:
                    return
                if message:
                    await self._dispatch(connection, message)
        except (ConnectionError, OSError):
            return
        finally:
            self.connections.discard(connection)
            for task in connection.tasks.values():
                task.cancel()
            with contextlib.suppress(Exception):
                writer.close()

    def _check_envelope(self, message: dict) -> tuple[Any, str] | dict:
        message_id = message.get("id")
        if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return P.error(message_id if isinstance(message_id, (str, int)) else None, P.INVALID_REQUEST, "not a JSON-RPC 2.0 request")
        if message.get("protocol_version") != P.PROTOCOL_VERSION:
            return P.error(message_id, P.UNSUPPORTED_VERSION,
                           f"protocol version {message.get('protocol_version')!r} is not supported",
                           {"supported": [P.PROTOCOL_VERSION]})
        if message_id is not None and not isinstance(message_id, (str, int)):
            return P.error(None, P.INVALID_REQUEST, "id must be a string or number")
        return message_id, message["method"]

    async def _hello(self, connection: Connection, message: dict) -> bool:
        checked = self._check_envelope(message)
        if isinstance(checked, dict):
            await connection.send(checked)
            return False
        message_id, method = checked
        try:
            params = P.Hello.model_validate(message.get("params") or {})
        except ValidationError:
            params = None
        if method != "session.hello" or params is None or not hmac.compare_digest(params.secret, self.secret):
            log.warning("refused an unauthenticated IPC connection")
            await connection.send(P.error(message_id, P.UNAUTHENTICATED, "authenticate with session.hello first"))
            return False
        connection.authenticated = True
        await connection.send(P.result(message_id, {
            "protocol_version": P.PROTOCOL_VERSION, "engine_version": __import__("engine").__version__,
            "data_dir": str(self.core.data.root), "capabilities": sorted(P.METHODS), "events": list(P.EVENTS),
            "health": await self.core.health()}))
        return True

    async def _dispatch(self, connection: Connection, message: dict) -> None:
        checked = self._check_envelope(message)
        if isinstance(checked, dict):
            await connection.send(checked)
            return
        message_id, method = checked
        schema = P.METHODS.get(method)
        if schema is None:
            await connection.send(P.error(message_id, P.METHOD_NOT_FOUND, f"unknown method {method!r}"))
            return
        try:
            params = schema.model_validate(message.get("params") or {})
        except ValidationError as exc:
            await connection.send(P.error(message_id, P.INVALID_PARAMS, "invalid params",
                                          [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()[:5]]))
            return
        if method == "$/cancel":
            task = connection.tasks.get(str(params.id))
            if task is not None:
                task.cancel()
            if message_id is not None:
                await connection.send(P.result(message_id, {"cancelled": task is not None}))
            return
        if message_id is None:
            return  # notifications other than $/cancel have nothing to answer
        key = str(message_id)
        if key in connection.tasks:
            await connection.send(P.error(message_id, P.INVALID_REQUEST, "a request with this id is already running"))
            return
        if len(connection.tasks) >= P.MAX_IN_FLIGHT:
            await connection.send(P.error(message_id, P.BUSY, "too many requests in flight; retry shortly"))
            return
        task = asyncio.create_task(self._run(connection, message_id, method, params))
        connection.tasks[key] = task
        task.add_done_callback(lambda _: connection.tasks.pop(key, None))

    async def _run(self, connection: Connection, message_id, method: str, params) -> None:
        try:
            value = await self._handle(method, params)
            reply = P.result(message_id, value)
        except asyncio.CancelledError:
            reply = P.error(message_id, P.CANCELLED, "cancelled")
        except EngineError as exc:
            reply = P.error(message_id, exc.code, str(exc), exc.data)
        except Exception:
            log.exception("engine method %s failed", method)
            reply = P.error(message_id, P.INTERNAL_ERROR, "The engine hit an unexpected error. Details are in the log.")
        with contextlib.suppress(Exception):
            await connection.send(reply)

    async def _handle(self, method: str, p) -> Any:
        core = self.core
        if method == "engine.health":
            return await core.health()
        if method == "engine.shutdown":
            asyncio.get_running_loop().call_later(0.05, lambda: asyncio.create_task(self.stop()))
            return {"stopping": True}
        if method == "world.get":
            return await core.world()
        if method == "library.list":
            return await core.library_list(p.query, p.sort, p.include_archived)
        if method == "library.update":
            return await core.library_update(p.game_id, title=p.title, pinned=p.pinned, archived=p.archived)
        if method == "game.create":
            return await core.game_create(p.player_name, p.pronouns, p.tone, p.route, p.romance_focus, p.title)
        if method == "game.get":
            return await core.game_get(p.game_id)
        if method == "game.delete":
            return await core.game_delete(p.game_id)
        if method == "game.next_batch":
            return await core.next_batch(p.game_id, p.limit, p.wait_ms, p.after_index)
        if method == "game.submit_action":
            return await core.submit_action(p.game_id, p.action.model_dump(), p.request_id)
        if method == "game.retry":
            return await core.retry(p.game_id)
        if method == "game.history":
            return await core.history(p.game_id, p.limit)
        if method == "game.new_game_plus":
            return await core.new_game_plus(p.game_id)
        if method == "game.resume":
            return await core.resume(p.game_id)
        if method == "game.mark_read":
            return await core.mark_read(p.game_id, p.index)
        if method == "save.create":
            return await core.save_create(p.game_id, p.slot, p.label)
        if method == "save.list":
            return {"saves": await core.saves.list(p.game_id)}
        if method == "save.load":
            return await core.save_load(p.save_id)
        if method == "save.delete":
            return await core.save_delete(p.save_id)
        if method == "save.export":
            return await core.export_story(p.game_id, p.path, p.include_cache)
        if method == "save.import":
            return await core.import_story(p.path)
        if method == "settings.get":
            return core.settings_view()
        if method == "settings.update":
            return await core.settings_update(dict(p.patch), dict(p.secrets))
        if method == "providers.status":
            return core.providers_status()
        if method == "providers.test":
            return await core.providers_test(p.domain)
        if method == "tts.speak":
            return await core.speak(p.text, p.character_id)
        if method == "usage.get":
            return await core.usage_get()
        if method == "diagnostics.verify_local_only":
            return await core.verify_local_only()
        if method == "diagnostics.integrity":
            return await core.integrity()
        if method == "logs.tail":
            return core.logs_tail(p.lines)
        raise EngineError(P.METHOD_NOT_FOUND, f"unknown method {method!r}")
