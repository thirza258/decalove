"""``python -m engine``: start the engine sidecar.

The UI launches this with a clean environment and writes a per-launch secret as the first
line of stdin. The engine answers on stdout with one JSON line describing where to
connect, then serves until it is asked to shut down or its parent goes away (stdin closes).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import logging.handlers
import os
import re
import signal
import sys
import threading

from engine import __version__
from engine.paths import DataDir

SECRET_PATTERNS = [re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), re.compile(r"\bsk-[A-Za-z0-9_-]{8,}")]


class Redact(logging.Filter):
    """Keeps API keys out of logs, by value and by shape."""

    def __init__(self, values) -> None:
        super().__init__()
        #: A live collection (the secret store's ``seen`` set), so keys added later are covered.
        self.values = values

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for value in list(self.values):
            if len(value) >= 6:
                message = message.replace(value, "[redacted]")
        for pattern in SECRET_PATTERNS:
            message = pattern.sub(lambda m: (m.group(1) if m.lastindex else "") + "[redacted]", message)
        record.msg, record.args = message, ()
        return True


def configure_logging(data: DataDir, level: str, secrets) -> None:
    handler = logging.handlers.RotatingFileHandler(data / "logs" / "engine.log", maxBytes=2_000_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    handler.addFilter(Redact(secrets))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))


async def serve(args) -> int:
    from engine.core import EngineCore
    from engine.ipc.server import EngineServer

    secret = sys.stdin.readline().strip()
    if len(secret) < 16:
        print(json.dumps({"ready": False, "error": "a per-launch secret (16+ characters) is required on stdin"}), flush=True)
        return 2
    data = DataDir(args.data_dir)
    try:
        core = EngineCore(data)
    except RuntimeError as exc:  # e.g. data from a newer version
        print(json.dumps({"ready": False, "error": str(exc)}), flush=True)
        return 3
    core.secrets.values(["llm.primary", "llm.fallback", "tts", "image"])  # fills ``seen``
    configure_logging(data, args.log_level, core.secrets.seen)
    await core.start()
    server = EngineServer(core, secret, args.transport)
    address = await server.start()
    print(json.dumps({"ready": True, "protocol_version": 1, "engine_version": __version__, "pid": os.getpid(),
                      "data_dir": str(data.root), **address}), flush=True)
    # The UI reads only that line. Anything printed later would fill the pipe and block
    # the engine mid-story, so stdout goes nowhere from here on (logs go to the log file).
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.close(devnull)
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    logging.getLogger("engine").info("engine %s ready on %s", __version__, address["transport"])

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(server.stop()))
        except (NotImplementedError, RuntimeError):
            pass

    def watch_parent() -> None:
        # stdin closing means the UI is gone: shut down rather than linger as an orphan.
        # A daemon thread, so a parent that keeps stdin open never holds up exit.
        try:
            sys.stdin.read()
        except Exception:
            pass
        try:
            loop.call_soon_threadsafe(lambda: asyncio.create_task(server.stop()))
        except RuntimeError:  # the loop already finished
            pass

    threading.Thread(target=watch_parent, name="parent-watch", daemon=True).start()
    await server.stopped.wait()
    await core.close()
    logging.getLogger("engine").info("engine stopped")
    return 0


def _ensure_stdio() -> None:
    """A windowed Windows build starts without Python-level stdio even when the window
    hands it pipes; attach them so the secret and the ready line still flow."""
    if sys.platform != "win32" or (sys.stdin is not None and sys.stdout is not None):
        return
    import ctypes
    import msvcrt

    kernel32 = ctypes.windll.kernel32
    for name, handle_id, mode, flags in (("stdin", -10, "r", os.O_RDONLY), ("stdout", -11, "w", os.O_WRONLY),
                                         ("stderr", -12, "w", os.O_WRONLY)):
        if getattr(sys, name) is not None:
            continue
        handle = kernel32.GetStdHandle(handle_id)
        if handle in (0, -1, None):
            continue
        try:
            fd = msvcrt.open_osfhandle(handle, flags)
            setattr(sys, name, os.fdopen(fd, mode, encoding="utf-8", buffering=1))
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    _ensure_stdio()
    parser = argparse.ArgumentParser(prog="decalove-engine")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--transport", choices=["auto", "unix", "tcp"], default="auto")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)
    return asyncio.run(serve(args))


if __name__ == "__main__":
    sys.exit(main())
