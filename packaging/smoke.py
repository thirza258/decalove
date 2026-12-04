"""Checks a packaged DecaLove: the binary starts as the engine, authenticates, plays offline.

    python packaging/smoke.py path/to/DecaLove[.exe]

Runs the frozen binary exactly as the window does (``--engine``, secret on stdin, ready
line on stdout), then opens a story over the socket, reads to the opening choice, answers
it and shuts the engine down. Exits non-zero on any failure.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop.ipc.client import EngineClient  # noqa: E402


def main(binary: str) -> int:
    data = Path(tempfile.mkdtemp(prefix="decalove-smoke-"))
    secret = secrets.token_urlsafe(32)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env["DECALOVE_SECRET_STORE"] = "file"  # CI machines have no usable keychain
    proc = subprocess.Popen([binary, "--engine", "--data-dir", str(data)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags, env=env)
    proc.stdin.write((secret + "\n").encode())
    proc.stdin.flush()
    line: list[bytes] = []
    reader = threading.Thread(target=lambda: line.append(proc.stdout.readline()), daemon=True)
    reader.start()
    reader.join(120)
    if not line or not line[0]:
        proc.kill()
        print("no ready line; stderr:\n" + proc.stderr.read().decode(errors="replace")[-4000:])
        return 1
    ready = json.loads(line[0])
    print("ready:", ready)
    assert ready["ready"] and ready["protocol_version"] == 1, ready
    client = EngineClient(ready["transport"], ready["address"], secret)
    hello = client.connect(timeout=30)
    assert hello["health"]["narrator"] == "scripted (offline)", hello
    game_id = client.call("game.create", {"player_name": "Smoke"})["state"]["game_id"]
    decision = None
    for _ in range(20):
        out = client.call("game.next_batch", {"game_id": game_id, "limit": 20, "wait_ms": 3000})
        decision = next((s for s in out["steps"] if s["type"] in ("choice", "prompt")), None)
        if decision:
            break
    assert decision and decision["index"] == 14, decision
    client.call("game.submit_action", {"game_id": game_id, "action": {
        "type": "choice", "step_id": decision["step_id"], "choice_id": decision["next_choices"][0]["id"]}})
    for _ in range(40):
        out = client.call("game.next_batch", {"game_id": game_id, "limit": 20, "wait_ms": 3000})
        if any(s["index"] > 19 for s in out["steps"]):
            break
    else:
        raise AssertionError("the answered turn never arrived")
    assert client.call("diagnostics.verify_local_only", {})["local_only"] is True
    client.call("engine.shutdown", {})
    client.close()
    proc.stdin.close()
    code = proc.wait(30)
    print("engine exited with", code)
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
