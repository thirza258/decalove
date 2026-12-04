"""A thread-safe JSON-RPC client for the engine socket.

A reader thread matches responses to requests by id and hands events to a callback.
Calls can block (``call``) or complete through a callback (``call_async``); either can
be cancelled. Nothing here knows about Qt: the UI marshals callbacks onto its own thread.
"""

from __future__ import annotations

import itertools
import json
import socket
import threading
from concurrent.futures import Future
from typing import Any, Callable

from shared.contracts import protocol as P


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


class EngineGone(RpcError):
    def __init__(self, message: str = "The engine is not running.") -> None:
        super().__init__(P.INTERNAL_ERROR, message)


class EngineClient:
    def __init__(self, transport: str, address: str, secret: str,
                 on_event: Callable[[str, dict], None] | None = None,
                 on_disconnect: Callable[[], None] | None = None) -> None:
        self.transport = transport
        self.address = address
        self.secret = secret
        self.on_event = on_event or (lambda method, params: None)
        self.on_disconnect = on_disconnect or (lambda: None)
        self._ids = itertools.count(1)
        self._pending: dict[str, Future] = {}
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._reader: threading.Thread | None = None
        self.hello: dict = {}
        self.closed = False

    def connect(self, timeout: float = 10.0) -> dict:
        if self.transport == "unix":
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(self.address)
        else:
            host, port = self.address.rsplit(":", 1)
            if host not in ("127.0.0.1", "::1", "localhost"):
                raise ValueError("the engine only listens on this computer")
            sock = socket.create_connection((host, int(port)), timeout=timeout)
        sock.settimeout(None)
        self._sock = sock
        self._reader = threading.Thread(target=self._read_loop, name="engine-reader", daemon=True)
        self._reader.start()
        self.hello = self.call("session.hello", {"secret": self.secret, "client": "desktop"}, timeout=timeout)
        return self.hello

    def _send(self, message: dict) -> None:
        data = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
        if len(data) > P.MAX_MESSAGE_BYTES:
            raise RpcError(P.INVALID_REQUEST, "request too large")
        if self._sock is None or self.closed:
            raise EngineGone()
        with self._send_lock:
            try:
                self._sock.sendall(data)
            except OSError as exc:
                raise EngineGone() from exc

    def _read_loop(self) -> None:
        buffer = b""
        sock = self._sock
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                if len(buffer) > P.MAX_MESSAGE_BYTES and b"\n" not in buffer:
                    break
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if line.strip():
                        self._deliver(json.loads(line))
        except (OSError, ValueError):
            pass
        finally:
            self.closed = True
            with self._lock:
                pending, self._pending = self._pending, {}
            for future in pending.values():
                if not future.done():
                    future.set_exception(EngineGone())
            self.on_disconnect()

    def _deliver(self, message: dict) -> None:
        if "id" not in message or message.get("id") is None and "method" in message:
            if isinstance(message.get("method"), str):
                self.on_event(message["method"], message.get("params") or {})
                return
        with self._lock:
            future = self._pending.pop(str(message.get("id")), None)
        if future is None or future.done():
            return
        if "error" in message:
            err = message["error"] or {}
            future.set_exception(RpcError(err.get("code", P.INTERNAL_ERROR), err.get("message", "error"), err.get("data")))
        else:
            future.set_result(message.get("result"))

    def submit(self, method: str, params: dict | None = None) -> tuple[str, Future]:
        request_id = f"req_{next(self._ids)}"
        future: Future = Future()
        with self._lock:
            self._pending[request_id] = future
        try:
            self._send(P.request(request_id, method, params))
        except RpcError as exc:
            with self._lock:
                self._pending.pop(request_id, None)
            future.set_exception(exc)
        return request_id, future

    def call(self, method: str, params: dict | None = None, timeout: float = 60.0) -> Any:
        request_id, future = self.submit(method, params)
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            self.cancel(request_id)
            raise RpcError(P.TIMEOUT, f"{method} timed out") from None

    def call_async(self, method: str, params: dict | None, callback: Callable[[Any, RpcError | None], None]) -> str:
        request_id, future = self.submit(method, params)

        def done(f: Future) -> None:
            error = f.exception()
            callback(None if error else f.result(), error if isinstance(error, RpcError) or error is None
                     else RpcError(P.INTERNAL_ERROR, str(error)))
        future.add_done_callback(done)
        return request_id

    def cancel(self, request_id: str) -> None:
        try:
            self._send({"jsonrpc": "2.0", "method": "$/cancel", "params": {"id": request_id},
                        "protocol_version": P.PROTOCOL_VERSION})
        except RpcError:
            pass

    def close(self) -> None:
        self.closed = True
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._sock.close()
