"""The DecaLove desktop IPC contract, version 1.

JSON-RPC 2.0 messages, one per line (UTF-8 JSON, no embedded newlines), over a local-only
socket: a Unix domain socket in a private directory where the platform has one, otherwise
loopback TCP on an ephemeral port. Every message carries ``protocol_version``.

The first request on a connection must be ``session.hello`` with the per-launch secret the
UI handed the engine on stdin. Anything else, or a wrong secret, closes the connection.

Requests:   {"jsonrpc": "2.0", "id": "req_1", "method": "...", "params": {...}, "protocol_version": 1}
Responses:  {"jsonrpc": "2.0", "id": "req_1", "result": {...}, "protocol_version": 1}
            {"jsonrpc": "2.0", "id": "req_1", "error": {"code": ..., "message": ..., "data": ...}, ...}
Events:     {"jsonrpc": "2.0", "method": "generation.progress", "params": {...}, "protocol_version": 1}

Cancellation: ``$/cancel`` with ``{"id": <request id>}``; the cancelled request answers with
error ``CANCELLED`` and commits nothing.

This module defines the schemas both sides validate against. It imports neither the UI
toolkit nor the engine.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PROTOCOL_VERSION = 1
#: Messages larger than this are refused and the connection closed: a runaway or hostile
#: peer cannot make the other side buffer without bound.
MAX_MESSAGE_BYTES = 8 * 1024 * 1024
#: A connection that has not said hello by then is dropped.
HELLO_TIMEOUT_S = 5.0
#: Requests a single connection may have in flight before the engine pushes back.
MAX_IN_FLIGHT = 32

# JSON-RPC reserved codes, then DecaLove's own.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
UNSUPPORTED_VERSION = -32001
UNAUTHENTICATED = -32002
CANCELLED = -32003
NOT_FOUND = -32004
CONFLICT = -32005
BUSY = -32006
PROVIDER_ERROR = -32007
TIMEOUT = -32008
PRIVACY_BLOCKED = -32009
DISK_FULL = -32010


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# -- params -------------------------------------------------------------------------------


class Hello(Strict):
    secret: str = Field(min_length=16, max_length=256)
    client: str = Field(default="desktop", max_length=60)
    client_version: str = Field(default="", max_length=40)


class Cancel(Strict):
    id: str = Field(min_length=1, max_length=100)


class GameRef(Strict):
    game_id: str = Field(min_length=1, max_length=64)


class NewGame(Strict):
    player_name: str = Field(default="You", max_length=40)
    pronouns: str = Field(default="they/them", max_length=40)
    tone: str = Field(default="warm", max_length=60)
    route: Literal["single", "harem"] = "single"
    romance_focus: str | None = Field(default=None, max_length=40)
    title: str = Field(default="", max_length=120)


class NextBatch(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=20, ge=1, le=100)
    wait_ms: int = Field(default=0, ge=0, le=30000)
    after_index: int | None = Field(default=None, ge=-1)


class ChoiceAction(Strict):
    type: Literal["choice"]
    step_id: str = Field(min_length=1, max_length=64)
    choice_id: str = Field(min_length=1, max_length=64)


class TextAction(Strict):
    type: Literal["text"]
    text: str = Field(min_length=1, max_length=600)
    step_id: str | None = Field(default=None, max_length=64)


class SubmitAction(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    action: ChoiceAction | TextAction = Field(discriminator="type")
    request_id: str | None = Field(default=None, max_length=100)


class DeleteGame(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    #: Deleting a story is never implicit: the UI must say the player confirmed it.
    confirm: Literal[True]


class MarkRead(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    #: The last delivered step the player has seen. Lets a relaunch resume mid-batch.
    index: int = Field(ge=-1)


class LibraryList(Strict):
    query: str = Field(default="", max_length=120)
    sort: Literal["last_played", "title", "created"] = "last_played"
    include_archived: bool = False


class LibraryUpdate(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=120)
    pinned: bool | None = None
    archived: bool | None = None


class History(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=200, ge=1, le=2000)


class SaveCreate(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    slot: str = Field(default="manual", pattern=r"^(quick|auto|manual)$")
    label: str = Field(default="", max_length=120)


class SaveList(Strict):
    game_id: str | None = Field(default=None, max_length=64)


class SaveRef(Strict):
    save_id: str = Field(min_length=1, max_length=64)


class SaveDelete(Strict):
    save_id: str = Field(min_length=1, max_length=64)
    confirm: Literal[True]


class Export(Strict):
    game_id: str = Field(min_length=1, max_length=64)
    path: str = Field(min_length=1, max_length=4096)
    include_cache: bool = False


class Import(Strict):
    path: str = Field(min_length=1, max_length=4096)


class SettingsUpdate(Strict):
    #: A partial settings document; secrets go in ``secrets`` and are never echoed back.
    patch: dict = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)


class ProviderTest(Strict):
    domain: Literal["llm", "tts", "image"]


class Speak(Strict):
    text: str = Field(min_length=1, max_length=4000)
    character_id: str | None = Field(default=None, max_length=64)


class LogsTail(Strict):
    lines: int = Field(default=200, ge=1, le=5000)


class Empty(Strict):
    pass


#: Every method the engine answers, with the schema its params must satisfy.
METHODS: dict[str, type[BaseModel]] = {
    "session.hello": Hello,
    "$/cancel": Cancel,
    "engine.health": Empty,
    "engine.shutdown": Empty,
    "world.get": Empty,
    "library.list": LibraryList,
    "library.update": LibraryUpdate,
    "game.create": NewGame,
    "game.get": GameRef,
    "game.delete": DeleteGame,
    "game.next_batch": NextBatch,
    "game.submit_action": SubmitAction,
    "game.retry": GameRef,
    "game.history": History,
    "game.new_game_plus": GameRef,
    "game.resume": GameRef,
    "game.mark_read": MarkRead,
    "save.create": SaveCreate,
    "save.list": SaveList,
    "save.load": SaveRef,
    "save.delete": SaveDelete,
    "save.export": Export,
    "save.import": Import,
    "settings.get": Empty,
    "settings.update": SettingsUpdate,
    "providers.status": Empty,
    "providers.test": ProviderTest,
    "tts.speak": Speak,
    "usage.get": Empty,
    "diagnostics.verify_local_only": Empty,
    "diagnostics.integrity": Empty,
    "logs.tail": LogsTail,
}

#: Notifications the engine sends without being asked.
EVENTS = ("generation.progress", "provider.health", "engine.notice")


def request(id_: str, method: str, params: dict | None = None) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {},
            "protocol_version": PROTOCOL_VERSION}


def result(id_: str | None, value) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": value, "protocol_version": PROTOCOL_VERSION}


def error(id_: str | None, code: int, message: str, data=None) -> dict:
    body = {"code": code, "message": message}
    if data is not None:
        body["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": body, "protocol_version": PROTOCOL_VERSION}


def event(method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "method": method, "params": params, "protocol_version": PROTOCOL_VERSION}
