"""Connects the engine (its process and socket) to Qt without blocking the GUI thread.

``EngineClient`` answers on its reader thread. Every reply and event is handed to the GUI
thread through a queued signal, so widgets are only ever touched from the thread that owns
them, and no engine call waits on the GUI thread.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal, Slot

from desktop.ipc.client import EngineClient, RpcError
from desktop.ipc.launcher import EngineProcess, EngineStartError

log = logging.getLogger(__name__)
Done = Callable[[Any, RpcError | None], None]


class EngineBridge(QObject):
    started = Signal(dict)  # the hello: versions, capabilities, health
    start_failed = Signal(str)
    disconnected = Signal()
    event = Signal(str, dict)  # engine notifications: generation.progress, engine.notice…
    busy_changed = Signal(int)
    _run = Signal(object)  # a callable to run on the GUI thread

    def __init__(self, data_dir: Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.data_dir = data_dir
        self.process: EngineProcess | None = None
        self.client: EngineClient | None = None
        self.in_flight = 0
        self._stopping = False
        self._run.connect(self._invoke)

    @Slot(object)
    def _invoke(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:  # a broken handler must not take the window down with it
            log.exception("UI handler failed")

    def later(self, fn: Callable[[], None]) -> None:
        """Runs ``fn`` on the GUI thread, from any thread."""
        self._run.emit(fn)

    # -- lifecycle --------------------------------------------------------------------------

    def start(self) -> None:
        """Launches the engine in the background; ``started`` or ``start_failed`` follows."""
        self._stopping = False

        def work() -> None:
            try:
                process = EngineProcess(self.data_dir)
                process.start()
                client = process.client(on_event=self._on_event, on_disconnect=self._on_disconnect)
            except (EngineStartError, OSError, RpcError) as exc:
                self.later(lambda: self.start_failed.emit(str(exc)))
                return

            def ready() -> None:
                self.process, self.client = process, client
                self.started.emit(client.hello)
            self.later(ready)

        threading.Thread(target=work, name="engine-start", daemon=True).start()

    def restart(self) -> None:
        self.shutdown()
        self.start()

    def shutdown(self) -> None:
        self._stopping = True
        process, client = self.process, self.client
        self.process = self.client = None
        if process is not None:
            process.stop(client, timeout=5)

    def _on_event(self, method: str, params: dict) -> None:
        self.later(lambda: self.event.emit(method, params))

    def _on_disconnect(self) -> None:
        if not self._stopping:
            self.later(self.disconnected.emit)

    @property
    def connected(self) -> bool:
        return self.client is not None and not self.client.closed

    # -- requests ----------------------------------------------------------------------------

    def request(self, method: str, params: dict | None = None, done: Done | None = None,
                quiet: bool = False) -> str | None:
        """Sends a request; ``done(result, error)`` runs on the GUI thread. Never blocks.

        ``quiet`` requests (bookkeeping such as the read position) do not count as busy.
        """
        if not self.connected:
            if done:
                self.later(lambda: done(None, RpcError(-32603, "The story engine is not running.")))
            return None
        if not quiet:
            self.in_flight += 1
            self.busy_changed.emit(self.in_flight)

        def finished(result: Any, error: RpcError | None) -> None:
            def deliver() -> None:
                if not quiet:
                    self.in_flight = max(0, self.in_flight - 1)
                    self.busy_changed.emit(self.in_flight)
                if done:
                    done(result, error)
            self.later(deliver)

        return self.client.call_async(method, params or {}, finished)

    def cancel(self, request_id: str | None) -> None:
        if request_id and self.connected:
            self.client.cancel(request_id)
