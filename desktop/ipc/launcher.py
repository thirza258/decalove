"""Starts and stops the engine sidecar.

The engine gets a clean environment (no inherited API keys or cloud settings) and a
random per-launch secret on stdin, which stays open: when the UI exits, stdin closes and
the engine shuts down instead of lingering. It answers with one JSON line saying where to
connect.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from desktop.ipc.client import EngineClient
from shared.paths import default_data_dir

REPO = Path(__file__).resolve().parents[2]
KEEP_ENV = ("PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR",
            "LANG", "LC_ALL", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "DISPLAY",
            "DECALOVE_SECRET_STORE")


class EngineStartError(RuntimeError):
    pass


def engine_command(extra: list[str]) -> list[str]:
    if getattr(sys, "frozen", False):  # one binary: the UI runs itself in engine mode
        return [sys.executable, "--engine", *extra]
    return [sys.executable, "-m", "engine", *extra]


class EngineProcess:
    def __init__(self, data_dir: Path | str | None = None, transport: str = "auto") -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.transport = transport
        self.process: subprocess.Popen | None = None
        self.secret = secrets.token_urlsafe(32)
        self.ready: dict = {}

    def environment(self) -> dict[str, str]:
        env = {key: os.environ[key] for key in KEEP_ENV if key in os.environ}
        env["PYTHONUNBUFFERED"] = "1"
        if not getattr(sys, "frozen", False):
            env["PYTHONPATH"] = os.pathsep.join([str(REPO), str(REPO / "api")])
        return env

    def start(self, timeout: float = 60.0) -> dict:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "logs").mkdir(parents=True, exist_ok=True)
        stderr = open(self.data_dir / "logs" / "engine-stderr.log", "ab")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
        self.process = subprocess.Popen(
            engine_command(["--data-dir", str(self.data_dir), "--transport", self.transport]),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr, env=self.environment(),
            cwd=str(REPO) if not getattr(sys, "frozen", False) else None, creationflags=flags)
        stderr.close()
        self.process.stdin.write((self.secret + "\n").encode())
        self.process.stdin.flush()
        line: list[bytes] = []
        reader = threading.Thread(target=lambda: line.append(self.process.stdout.readline()), daemon=True)
        reader.start()
        reader.join(timeout)
        if not line or not line[0]:
            self.kill()
            raise EngineStartError("The story engine did not start. See logs/engine-stderr.log in your data folder.")
        try:
            ready = json.loads(line[0])
        except ValueError as exc:
            self.kill()
            raise EngineStartError("The story engine answered unexpectedly.") from exc
        if not ready.get("ready"):
            self.kill()
            raise EngineStartError(ready.get("error") or "The story engine refused to start.")
        if ready.get("protocol_version") != 1:
            self.kill()
            raise EngineStartError("This engine speaks a different protocol version; reinstall DecaLove.")
        self.ready = ready
        return ready

    def client(self, on_event=None, on_disconnect=None) -> EngineClient:
        client = EngineClient(self.ready["transport"], self.ready["address"], self.secret, on_event, on_disconnect)
        client.connect()
        return client

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def stop(self, client: EngineClient | None = None, timeout: float = 10.0) -> None:
        if client is not None and not client.closed:
            try:
                client.call("engine.shutdown", {}, timeout=5)
            except Exception:
                pass
            client.close()
        if self.process is not None:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            try:
                self.process.wait(timeout)
            except subprocess.TimeoutExpired:
                self.kill()

    def kill(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait(5)
