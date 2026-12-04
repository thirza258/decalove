"""The real sidecar: launched as a process, reached over the socket, stopped and restarted."""

from __future__ import annotations

import json
import os
import threading

import pytest

from desktop.ipc.client import EngineClient, EngineGone, RpcError
from desktop.ipc.launcher import EngineProcess, EngineStartError
from shared.contracts import protocol as P


def play_to_decision(client: EngineClient, game_id: str) -> dict:
    for _ in range(50):
        out = client.call("game.next_batch", {"game_id": game_id, "limit": 20, "wait_ms": 3000})
        for step in out["steps"]:
            client.call("game.mark_read", {"game_id": game_id, "index": step["index"]})
            if step["type"] in ("choice", "prompt"):
                return step
    raise AssertionError("no decision")


@pytest.fixture
def engine(tmp_path):
    process = EngineProcess(tmp_path / "data")
    process.start()
    yield process
    process.kill()


def test_start_hello_play_quit_relaunch_continue(engine, tmp_path):
    events: list[tuple[str, dict]] = []
    client = engine.client(on_event=lambda m, p: events.append((m, p)))
    assert client.hello["protocol_version"] == P.PROTOCOL_VERSION
    assert client.hello["health"]["narrator"] == "scripted (offline)"
    game_id = client.call("game.create", {"player_name": "Mio", "title": "Relaunch"})["state"]["game_id"]
    decision = play_to_decision(client, game_id)
    client.call("game.submit_action", {"game_id": game_id, "action": {
        "type": "choice", "step_id": decision["step_id"], "choice_id": decision["next_choices"][0]["id"]}})
    second = play_to_decision(client, game_id)
    client.call("save.create", {"game_id": game_id, "slot": "manual", "label": "before quitting"})
    before = client.call("game.get", {"game_id": game_id})["state"]
    engine.stop(client)
    assert not engine.alive(), "the engine exits when asked"

    again = EngineProcess(tmp_path / "data")
    again.start()
    try:
        client = again.client()
        resumed = client.call("game.resume", {"game_id": game_id})
        assert resumed["state"]["current_step_index"] == before["current_step_index"]
        assert resumed["state"]["characters"] == before["characters"]
        assert resumed["decision"]["step_id"] == second["step_id"]
        items = client.call("library.list", {})["items"]
        assert [i["title"] for i in items] == ["Relaunch"]
        assert items[0]["saves"] >= 1
        client.call("game.submit_action", {"game_id": game_id, "action": {"type": "text", "text": "I smile at her."}})
        assert play_to_decision(client, game_id)["index"] > second["index"]
        again.stop(client)
    finally:
        again.kill()
    assert any(method == "generation.progress" for method, _ in events)


def test_the_engine_exits_when_the_ui_goes_away(engine):
    client = engine.client()
    client.close()
    engine.process.stdin.close()  # the UI process died: its end of the pipe closes
    engine.process.wait(15)
    assert not engine.alive()


def test_a_wrong_secret_cannot_connect(engine):
    impostor = EngineClient(engine.ready["transport"], engine.ready["address"], "w" * 40)
    with pytest.raises((RpcError, OSError)):
        impostor.connect(timeout=5)


def test_the_environment_is_scrubbed(engine, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-should-not-leak")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    env = engine.environment()
    assert "OPENROUTER_API_KEY" not in env and "OPENAI_API_KEY" not in env


def test_engine_crash_is_reported_and_a_restart_recovers_state(engine, tmp_path):
    gone = threading.Event()
    client = engine.client(on_disconnect=gone.set)
    game_id = client.call("game.create", {})["state"]["game_id"]
    decision = play_to_decision(client, game_id)
    client.call("game.submit_action", {"game_id": game_id, "action": {
        "type": "choice", "step_id": decision["step_id"], "choice_id": decision["next_choices"][0]["id"]}})
    engine.kill()  # a crash mid-generation
    assert gone.wait(10), "the UI hears that the engine went away"
    with pytest.raises(EngineGone):
        client.call("engine.health", {})

    again = EngineProcess(tmp_path / "data")
    again.start()
    try:
        client = again.client()
        state = client.call("game.get", {"game_id": game_id})["state"]
        assert state["current_step_index"] >= decision["index"]
        # The interrupted turn was resubmitted at start-up, or is still open to answer.
        resumed = client.call("game.resume", {"game_id": game_id})
        if resumed["decision"]:
            client.call("game.submit_action", {"game_id": game_id, "action": {
                "type": "choice", "step_id": resumed["decision"]["step_id"],
                "choice_id": resumed["decision"]["next_choices"][0]["id"]}})
        assert play_to_decision(client, game_id)["index"] > decision["index"]
        again.stop(client)
    finally:
        again.kill()


def test_data_from_a_newer_version_is_refused_clearly(tmp_path):
    import sqlite3

    data = tmp_path / "data"
    process = EngineProcess(data)
    process.start()
    process.stop(process.client())
    db = sqlite3.connect(data / "database" / "decalove.sqlite3")
    db.execute("UPDATE schema_version SET version = 999")
    db.commit()
    db.close()
    with pytest.raises(EngineStartError, match="newer DecaLove"):
        EngineProcess(data).start(timeout=30)


def test_requests_time_out_and_calls_are_thread_safe(engine):
    client = engine.client()
    results: list[dict] = []

    def worker():
        for _ in range(10):
            results.append(client.call("engine.health", {}))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(results) == 60
    engine.stop(client)


def test_ready_line_reports_where_to_connect(engine):
    ready = engine.ready
    assert ready["ready"] is True and ready["protocol_version"] == 1
    assert ready["transport"] in ("unix", "tcp")
    if ready["transport"] == "unix":
        assert os.path.exists(ready["address"])
    log = (engine.data_dir / "logs" / "engine.log").read_text()
    assert "ready" in log
    json.dumps(ready)  # it is plain JSON
