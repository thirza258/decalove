"""The engine's application services: everything the IPC methods do.

It assembles the existing story engine (``app.runtime.build_runtime``) on SQLite, the local
filesystem and the providers the player chose, and adds what a desktop needs around it:
a library, save slots, portable exports, settings, usage and diagnostics. Only delivered,
validated beats change a story; everything here reads or snapshots that state.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable

import httpx

from app.assets.local_store import LocalAssetStore
from app.config import Settings
from app.domain.enums import BatchStatus, Route
from app.domain.state import PlayerProfile
from app.llm.base import LLMError
from app.llm.embeddings import HashingEmbedding
from app.llm.placeholder_image import PlaceholderImageProvider
from app.runtime import ProviderSet, Runtime, RuntimeOverrides, build_runtime
from app.services.game_service import GameNotFound, InvalidAction
from engine import __version__
from engine.config import EngineSettings, SecretStore, load_settings, merge, save_settings, PRESETS
from engine.netguard import NetworkPolicy, PrivacyBlocked, classify_url, guarded_client
from engine.paths import MIN_FREE_BYTES, DataDir
from engine.persistence.sqlite import (
    Database, LibraryStore, SaveStore, SQLiteAssetRepository, SQLiteChronicleRepository, SQLiteGameRepository,
    SQLiteKnowledgeRepository, SQLiteMemoryRepository, SQLiteThreadRepository, SQLiteTraceRepository, UsageStore,
    restore_rows, snapshot_rows,
)
from engine.providers.image import build_image
from engine.providers.llm import ChainChat, OpenAICompatibleChat
from engine.providers.tts import SpeechService

log = logging.getLogger(__name__)
SECRET_NAMES = ("llm.primary", "llm.fallback", "tts", "image")
ASSET_NAME = re.compile(r"^assets/[A-Za-z0-9_-]{1,80}\.(png|jpg|jpeg|webp)$")
MAX_IMPORT_BYTES = 2_000_000_000
EXPORT_FORMAT = "decalove-story"


def _looks_like(data: bytes, content_type: str) -> bool:
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def _validate_rows(rows: dict, game_id: str) -> None:
    """Checks an imported snapshot the way the engine will read it back. Raises on anything off."""
    from app.domain.chronicle import ChronicleEntry
    from app.domain.knowledge import CharacterKnowledge
    from app.domain.memory import MemoryRecord
    from app.domain.state import GameSession
    from app.domain.threads import NarrativeThread

    if not isinstance(rows, dict) or len(rows.get("games") or []) != 1:
        raise ValueError("exactly one story expected")
    head = json.loads(rows["games"][0]["head"])
    session = GameSession.model_validate({**head, "steps": [json.loads(r["data"]) for r in rows.get("game_steps", [])]})
    if session.id != game_id:
        raise ValueError("the story head names another story")
    for table, model in (("memories", MemoryRecord), ("knowledge", CharacterKnowledge), ("threads", NarrativeThread),
                         ("chronicle", ChronicleEntry)):
        for row in rows.get(table, []):
            item = model.model_validate_json(row["data"])
            if item.game_id != game_id or item.id != row.get("id"):
                raise ValueError(f"a {table} record does not match its row")


def rekey_rows(rows: dict[str, list], old: str, new: str, character_ids: list[str]) -> dict[str, list]:
    """Moves a story snapshot to a new game id, for a copy of a story already in the library.

    Record ids derived from the game id are derived again for the copy, so the engine's
    idempotent upserts keep matching them; ids that cannot be derived again (memories of
    delivered steps, which are never re-recorded, and threads, which the planner re-derives
    and reconciles on the next turn) get a stable new id.
    """
    from app.agents.knowledge import fact_id_for_step, knowledge_id, secret_fact_id

    mapping: dict[str, str] = {}
    for row in rows.get("game_steps", []):
        step_id = json.loads(row["data"]).get("step_id")
        if step_id:
            mapping[fact_id_for_step(old, step_id)] = fact_id_for_step(new, step_id)
    for character in character_ids:
        mapping[secret_fact_id(old, character)] = secret_fact_id(new, character)
    for row in rows.get("knowledge", []):
        data = json.loads(row["data"])
        fact = data.get("fact_id", "")
        mapping[row["id"]] = knowledge_id(new, data.get("character_id", ""), mapping.get(fact, fact))
    for table in ("memories", "threads", "knowledge"):
        for row in rows.get(table, []):
            mapping.setdefault(row["id"], uuid.uuid5(uuid.NAMESPACE_URL, f"decalove:copy:{new}:{row['id']}").hex)
    text = json.dumps(rows).replace(old, new)
    for before, after in mapping.items():
        text = text.replace(before, after)
    return json.loads(text)


class EngineError(Exception):
    """An error the UI can show as is. ``code`` is a protocol error code."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


def _dump(model) -> Any:
    return model.model_dump(mode="json")


class EngineCore:
    def __init__(self, data: DataDir) -> None:
        self.data = data
        self.db = Database(data.database)
        self.games = SQLiteGameRepository(self.db)
        self.memories = SQLiteMemoryRepository(self.db)
        self.chronicle = SQLiteChronicleRepository(self.db)
        self.assets_repo = SQLiteAssetRepository(self.db)
        self.knowledge = SQLiteKnowledgeRepository(self.db)
        self.threads = SQLiteThreadRepository(self.db)
        self.traces = SQLiteTraceRepository(self.db)
        self.library = LibraryStore(self.db)
        self.saves = SaveStore(self.db, self.games)
        self.usage = UsageStore(self.db)
        self.store = LocalAssetStore(data / "assets" / "generated")
        self.secrets = SecretStore(data)
        self.settings = load_settings(data)
        self.policy = NetworkPolicy()
        self.runtime: Runtime | None = None
        self.chat: ChainChat | None = None
        self.director_chat: ChainChat | None = None
        self.speech: SpeechService | None = None
        self.emit: Callable[[str, dict], None] = lambda method, params: None
        self._watchers: dict[str, asyncio.Task] = {}
        self._played: dict[str, float] = {}
        self._build_lock = asyncio.Lock()
        self.started = time.time()

    # -- assembly ----------------------------------------------------------------------

    def app_settings(self) -> Settings:
        story, llm, image = self.settings.story, self.settings.llm, self.settings.image
        return Settings(
            _env_file=None, OPENROUTER_API_KEY="", WEB_MODE=False, STORAGE_BACKEND="memory", ASSET_BACKEND="local",
            LOCAL_ASSET_DIR=str(self.data / "assets" / "generated"), SESSION_GC_ENABLED=False,
            OPENROUTER_DISCOVER_FREE_MODELS=False, QUALITY_JUDGE_ENABLED=False, EDITOR_MCP_ENABLED=False,
            IMAGE_GENERATION_ENABLED=image.enabled, IMAGE_GENERATION_PROBABILITY=image.frequency,
            IMAGE_WIDTH=image.width, IMAGE_HEIGHT=image.height,
            ENDING_MIN_STEPS=story.ending_min_steps if story.endings == "enabled" else 10**9,
            CONTEXT_MAX_CHARS=story.context_chars, MEMORY_CONTEXT_BUDGET=story.memory_budget,
            TEMPERATURE=llm.temperature, MAX_OUTPUT_TOKENS=llm.max_output_tokens,
            GENERATION_TIMEOUT_S=max(60.0, llm.primary.timeout_s * (2 if llm.fallback else 1) + 30),
            WEB_AI_ATTEMPT_TIMEOUT_S=llm.primary.timeout_s,
        )

    @property
    def privacy_mode(self) -> str:
        """The mode the network boundary enforces. Cloud stays off until the player has
        read what cloud providers receive, whatever the setting says."""
        privacy = self.settings.privacy
        return privacy.mode if privacy.cloud_disclosure_accepted else "local-only"

    def _budget_check(self, domain: str) -> None:
        budget = self.settings.budget
        if not budget.hard_stop or not budget.monthly_cloud_tokens:
            return
        if self.usage.month_cloud_tokens_sync() >= budget.monthly_cloud_tokens:
            raise PrivacyBlocked("the monthly cloud budget is used up (hard stop is on)")

    async def _record_usage(self, domain: str, endpoint: str, location: str, prompt: int, completion: int) -> None:
        try:
            await self.usage.record(domain, endpoint, location, prompt, completion)
        except Exception:
            log.warning("usage could not be recorded", exc_info=True)

    def _llm_providers(self) -> tuple[ChainChat | None, ChainChat | None]:
        llm = self.settings.llm
        if not llm.enabled:
            return None, None
        built = {}
        for name, endpoint in (("primary", llm.primary), ("fallback", llm.fallback)):
            if endpoint is None or not endpoint.base_url or not endpoint.model:
                continue
            if name == "fallback" and endpoint.location == "cloud" and not llm.cloud_fallback:
                continue  # a cloud fallback is only ever used when the player turned it on
            built[name] = OpenAICompatibleChat(endpoint, api_key=self.secrets.get(endpoint.secret), policy=self.policy,
                                               usage=self._record_usage, label=name)
        if not built:
            return None, None
        chain = ChainChat(list(built.values()))
        if llm.intent_model == "scripted":
            return chain, None
        if llm.intent_model == "fallback" and "fallback" in built:
            return chain, ChainChat([built["fallback"]])
        return chain, chain

    async def build(self) -> None:
        """(Re)assembles the engine for the current settings. Saved stories are untouched."""
        async with self._build_lock:
            await self._close_runtime()
            settings = self.settings
            self.policy = NetworkPolicy(mode=self.privacy_mode, budget_check=self._budget_check)
            for domain, endpoint in (("llm", settings.llm.primary), ("llm", settings.llm.fallback),
                                     ("tts", settings.tts.endpoint), ("image", settings.image.endpoint)):
                if endpoint is not None:
                    self.policy.allow(domain, endpoint.base_url)
            self.chat, self.director_chat = self._llm_providers()
            image = (build_image(settings.image, api_key=self.secrets.get(settings.image.endpoint.secret), policy=self.policy)
                     if settings.image.enabled else PlaceholderImageProvider())
            app_settings = self.app_settings()
            providers = ProviderSet(chat=self.chat, fallback_chats=[], image=image,
                                    embedder=HashingEmbedding(app_settings.EMBEDDING_DIMENSIONS),
                                    model_chain=[self.chat.name] if self.chat else [],
                                    director_chat=self.director_chat, director_chat_set=True)
            self.runtime = await build_runtime(app_settings, RuntimeOverrides(
                persistence=(self.games, self.memories, self.chronicle, self.assets_repo, "sqlite"),
                intel=(self.knowledge, self.threads, self.traces),
                store=(self.store, "local"),
                providers=providers,
            ))
            self.speech = (SpeechService(settings.tts, api_key=self.secrets.get(settings.tts.endpoint.secret),
                                         policy=self.policy, cache=self.data / "cache" / "tts", usage=self._record_usage)
                           if settings.tts.enabled else None)

    async def _close_runtime(self) -> None:
        for task in self._watchers.values():
            task.cancel()
        self._watchers.clear()
        if self.runtime is not None:
            await self.runtime.close()
            self.runtime = None
        if self.director_chat is not None and self.director_chat is not self.chat:
            await self.director_chat.aclose()
        if self.speech is not None:
            await self.speech.aclose()
        self.chat = self.director_chat = self.speech = None

    async def start(self) -> None:
        await self.build()
        await self.recover()

    async def recover(self) -> None:
        """Resubmits turns a crash or restart interrupted; nothing unvalidated was committed."""
        rt = self.rt
        for game_id in await self.games.list_ids(100000):
            session = await self.games.get(game_id)
            pending = session.pending if session else None
            if not session or session.ended or not pending or pending.status not in (BatchStatus.queued, BatchStatus.running):
                continue
            if not pending.intent or not pending.decision:
                continue
            async with rt.generation.lock(game_id):
                current = await self.games.get(game_id)
                current.pending.status = BatchStatus.failed
                current.pending.error = "interrupted by a restart"
                await self.games.save(current)
            await rt.generation.submit(game_id, pending.intent, decision=pending.decision,
                                       refine_input=pending.refine_input)
            self._watch(game_id)
            log.info("resumed an interrupted turn for %s", game_id)

    async def close(self) -> None:
        await self._close_runtime()
        self.db.close()

    @property
    def rt(self) -> Runtime:
        if self.runtime is None:
            raise EngineError(-32603, "The engine is restarting; try again.")
        return self.runtime

    # -- helpers --------------------------------------------------------------------------

    async def _session(self, game_id: str):
        try:
            return await self.rt.game_service.get(game_id)
        except GameNotFound as exc:
            raise EngineError(-32004, "That story no longer exists.") from exc

    def _watch(self, game_id: str) -> None:
        """Reports a background turn's progress until it is ready or failed. Never fakes a percentage."""
        if game_id in self._watchers and not self._watchers[game_id].done():
            return

        async def watch() -> None:
            last = None
            for _ in range(4000):
                session = await self.games.get(game_id)
                pending = session.pending if session else None
                status = pending.status.value if pending else "ready"
                if status != last:
                    self.emit("generation.progress", {"game_id": game_id, "job_id": pending.batch_id if pending else None,
                                                      "stage": "narrative", "status": status, "progress": None,
                                                      "error": pending.error if pending else None,
                                                      "used_fallback": bool(pending and pending.used_fallback)})
                    last = status
                if status not in ("queued", "running"):
                    return
                await asyncio.sleep(0.25)

        self._watchers[game_id] = asyncio.create_task(watch())

    async def _annotate(self, steps: list[dict]) -> list[dict]:
        """Adds a local file path to every ready generated image, for the UI to draw."""
        for step in steps:
            for key in ("background_asset", "character_asset"):
                ref = step.get(key)
                if not ref or ref.get("status") != "ready" or not ref.get("asset_id"):
                    continue
                record = await self.assets_repo.get(ref["asset_id"])
                if record and record.object_key:
                    path = self.store._path(record.object_key)  # noqa: SLF001 - same package family
                    if path.exists():
                        ref["path"] = str(path)
        return steps

    def _require_space(self, needed: int = 0) -> None:
        """Refuses a write the disk cannot hold, before anything is half-written."""
        try:
            free = self.data.free_bytes()
        except OSError:
            return
        if free < MIN_FREE_BYTES + needed:
            raise EngineError(-32010, f"Your disk is nearly full ({free // (1024 * 1024)} MB free). Free some space and "
                                      "try again; nothing was changed.")

    @staticmethod
    def _open_decision(session):
        """The delivered decision the player has not answered yet, if any.

        Batches deliver past a decision (its tail plays after the answer), so the cursor
        alone does not say whether the player still owes an answer.
        """
        delivered = session.steps[: session.cursor + 1]
        latest = next((s for s in reversed(delivered) if s.is_blocking), None)
        if latest is None or session.ended:
            return None
        if any(s.index > latest.index and (s.is_blocking or s.batch_id != latest.batch_id) for s in session.steps):
            return None  # the story already moved on from it
        pending = session.pending
        if (pending and pending.decision and pending.decision.step_id == latest.step_id
                and pending.status is not BatchStatus.failed):
            return None  # answered; the response is being written or is ready
        return latest

    async def _played_for(self, game_id: str) -> None:
        now = time.monotonic()
        last = self._played.get(game_id)
        self._played[game_id] = now
        await self.library.touch(game_id, min(now - last, 120.0) if last else 0.0)

    # -- methods ---------------------------------------------------------------------------

    async def health(self) -> dict:
        return {"engine_version": __version__, "uptime_s": round(time.time() - self.started, 1),
                "data_dir": str(self.data.root), "storage": "sqlite", "secret_store": self.secrets.backend,
                "privacy": self.privacy_mode, "narrator": self.chat.name if self.chat else "scripted (offline)",
                "tts": bool(self.speech), "images": self.settings.image.enabled, "world": self.rt.world.id,
                "disk_free_mb": self._free_mb(), "disk_low": 0 <= self._free_mb() * 1024 * 1024 < MIN_FREE_BYTES}

    def _free_mb(self) -> int:
        try:
            return self.data.free_bytes() // (1024 * 1024)
        except OSError:
            return -1

    async def world(self) -> dict:
        world = self.rt.world
        return {"id": world.id, "title": world.title, "premise": world.premise, "tone": world.tone, "rating": world.rating,
                "opening_location": world.opening_location,
                "characters": [{"id": c.id, "name": c.name, "pronouns": c.pronouns, "role": c.role,
                                "expressions": list(c.expressions), "palette": list(c.palette)} for c in world.characters],
                "locations": [{"id": l.id, "name": l.name, "description": l.description, "palette": list(l.palette),
                               "ambience": list(l.ambience)} for l in world.locations],
                "art_dir": str(self.data / "assets")}

    async def library_list(self, query: str, sort: str, include_archived: bool) -> dict:
        rows = await self.library.rows()
        world = self.rt.world
        needle = query.strip().lower()
        out = []
        for row in rows:
            if row["archived"] and not include_archived:
                continue
            title = row["title"] or "Untitled story"
            if needle and needle not in title.lower():
                continue
            out.append({**row, "title": title, "pinned": bool(row["pinned"]), "archived": bool(row["archived"]),
                        "ended": bool(row["ended"]), "world_title": world.title if row["world_id"] == world.id else row["world_id"],
                        "steps_read": row["cursor"] + 1})
        key = {"title": lambda r: r["title"].lower(), "created": lambda r: r["created_at"],
               "last_played": lambda r: r["last_played_at"]}[sort]
        out.sort(key=key, reverse=sort != "title")
        out.sort(key=lambda r: not r["pinned"])
        return {"items": out}

    async def library_update(self, game_id: str, **fields) -> dict:
        if not await self.library.update(game_id, **fields):
            raise EngineError(-32004, "That story no longer exists.")
        return {"ok": True}

    async def game_create(self, player_name: str, pronouns: str, tone: str, route: str, romance_focus: str | None, title: str) -> dict:
        rt = self.rt
        profile = PlayerProfile(name=player_name.strip() or "You", pronouns=pronouns, tone=tone,
                                romance_focus=rt.world.resolve_character(romance_focus), route=Route(route))
        session = await rt.game_service.create_game(profile)
        await self.library.ensure(session.id, title.strip() or f"{profile.name}'s story")
        return {"state": _dump(rt.game_service.to_state(session))}

    async def game_get(self, game_id: str) -> dict:
        session = await self._session(game_id)
        return {"state": _dump(self.rt.game_service.to_state(session))}

    async def game_delete(self, game_id: str) -> dict:
        rt = self.rt
        await self._session(game_id)
        rt.game_service.forget(game_id)
        for repo in (self.memories, self.knowledge, self.threads, self.chronicle, self.traces):
            await repo.purge_game(game_id)
        await self.games.delete(game_id)
        await self.library.delete(game_id)
        await self.db.tx(lambda conn: conn.execute("DELETE FROM saves WHERE game_id = ?", (game_id,)))
        return {"deleted": game_id}

    async def next_batch(self, game_id: str, limit: int, wait_ms: int, after_index: int | None) -> dict:
        session = await self._session(game_id)
        decision = self._open_decision(session)
        if decision is not None and session.queue_depth == 0:
            # Asking for more while a decision is open would let the story run on without
            # the player's answer. Offer the decision again instead.
            await self._played_for(game_id)
            return {"status": "awaiting_player", "steps": await self._annotate([_dump(decision)]), "queue_depth": 0,
                    "error": None, "batch_id": None, "retry_after_ms": 0, "ambience": []}
        try:
            out = await self.rt.game_service.next_batch(game_id, limit=limit, wait_ms=wait_ms, after_index=after_index)
        except GameNotFound as exc:
            raise EngineError(-32004, "That story no longer exists.") from exc
        body = _dump(out)
        body["steps"] = await self._annotate(body["steps"])
        await self._played_for(game_id)
        await self._autosave(game_id)
        return body

    async def _autosave(self, game_id: str) -> None:
        every = self.settings.story.autosave_every_steps
        if not every:
            return
        session = await self.games.get(game_id)
        if session is None or session.cursor < 0:
            return
        saves = [s for s in await self.saves.list(game_id) if s["slot"] == "auto"]
        last = saves[0]["step_index"] if saves else -1
        if session.cursor - last >= every:
            try:
                self._require_space()
            except EngineError:
                self.emit("engine.notice", {"level": "warning", "message": "Autosave skipped: the disk is nearly full."})
                return
            await self.saves.create(game_id, "auto", "Autosave")

    async def submit_action(self, game_id: str, action: dict, request_id: str | None) -> dict:
        rt = self.rt
        await self._session(game_id)
        try:
            if action["type"] == "choice":
                batch, intent = await rt.game_service.submit_choice(game_id, action["step_id"], action["choice_id"],
                                                                    request_id=request_id)
            else:
                batch, intent = await rt.game_service.submit_action(game_id, action["text"], step_id=action.get("step_id"),
                                                                    request_id=request_id)
        except InvalidAction as exc:
            raise EngineError(-32005, str(exc)) from exc
        self._watch(game_id)
        return {"batch_id": batch.batch_id if batch else None, "status": batch.status.value if batch else None,
                "intent": {"action": intent.action, "target": intent.target, "meaningful": intent.meaningful}}

    async def retry(self, game_id: str) -> dict:
        session = await self._session(game_id)
        pending = session.pending
        if not pending or pending.status in (BatchStatus.queued, BatchStatus.running) or not pending.intent or not pending.decision:
            raise EngineError(-32005, "There is no failed turn to retry.")
        batch = await self.rt.generation.submit(game_id, pending.intent, decision=pending.decision, refine_input=pending.refine_input)
        self._watch(game_id)
        return {"batch_id": batch.batch_id if batch else None, "status": batch.status.value if batch else None}

    async def history(self, game_id: str, limit: int) -> dict:
        session = await self._session(game_id)
        delivered = session.steps[: session.cursor + 1][-limit:]
        names = {c.id: c.name for c in self.rt.world.characters}
        lines = []
        for step in delivered:
            dialogue = step.dialogue
            if dialogue and dialogue.text:
                lines.append({"index": step.index, "speaker": names.get(dialogue.speaker, dialogue.speaker), "text": dialogue.text})
            elif step.narration:
                lines.append({"index": step.index, "speaker": None, "text": step.narration})
        return {"lines": lines}

    async def resume(self, game_id: str) -> dict:
        """Everything a relaunched UI needs to put the player back where they stopped reading."""
        session = await self._session(game_id)
        delivered = session.steps[: session.cursor + 1]
        read = max(-1, min(await self.library.read_index(game_id), session.cursor))  # -1: nothing read yet
        decision = self._open_decision(session)
        unread = delivered[read + 1:][-200:]
        scene = next((s for s in reversed(delivered[: read + 1]) if s.location), None)
        return {"state": _dump(self.rt.game_service.to_state(session)), "read_index": read,
                "scene": (await self._annotate([_dump(scene)]))[0] if scene else None,
                "unread": await self._annotate([_dump(s) for s in unread]),
                "decision": _dump(decision) if decision else None,
                "decision_seen": bool(decision and decision.index <= read)}

    async def mark_read(self, game_id: str, index: int) -> dict:
        session = await self._session(game_id)
        await self.library.set_read(game_id, max(-1, min(index, session.cursor)))
        return {"ok": True}

    async def new_game_plus(self, game_id: str) -> dict:
        session = await self._session(game_id)
        rows = {r["game_id"]: r for r in await self.library.rows()}
        title = rows.get(game_id, {}).get("title") or "Story"
        player = session.player
        return await self.game_create(player.name, player.pronouns, player.tone, player.route.value, None, f"{title} — New Game+")

    # -- saves, export, import ------------------------------------------------------------------

    async def save_create(self, game_id: str, slot: str, label: str) -> dict:
        await self._session(game_id)
        self._require_space()
        return {"save": await self.saves.create(game_id, slot, label)}

    async def save_load(self, save_id: str) -> dict:
        rt = self.rt
        try:
            game_id, _ = await self.saves.rows(save_id)
        except KeyError as exc:
            raise EngineError(-32004, "That save no longer exists.") from exc
        self._require_space()
        async with rt.generation.lock(game_id):  # nothing writes the story while it is rewound
            await self.saves.load(save_id)
        rt.game_service.forget(game_id)
        await self._session(game_id)
        return await self.resume(game_id)

    async def save_delete(self, save_id: str) -> dict:
        if not await self.saves.delete(save_id):
            raise EngineError(-32004, "That save no longer exists.")
        return {"deleted": save_id}

    async def export_story(self, game_id: str, path: str, include_cache: bool) -> dict:
        await self._session(game_id)
        self._require_space()
        rows = await self.db.run(lambda conn: snapshot_rows(conn, game_id))
        library = {r["game_id"]: r for r in await self.library.rows()}.get(game_id, {})
        asset_ids = set(re.findall(r'"asset_id":\s*"([A-Za-z0-9_-]+)"', json.dumps(rows["game_steps"])))
        records = [r for r in [await self.assets_repo.get(a) for a in sorted(asset_ids)] if r]
        target = Path(path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps({"format": EXPORT_FORMAT, "version": 1, "game_id": game_id,
                                                          "title": library.get("title", ""), "engine": __version__,
                                                          "read_index": library.get("read_index", -1),
                                                          "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
            archive.writestr("rows.json", json.dumps(rows))
            archive.writestr("assets.json", json.dumps([_dump(r) for r in records]))
            for record in records:
                file = self.store._path(record.object_key)  # noqa: SLF001
                if file.exists():
                    archive.write(file, f"assets/{record.id}.{file.suffix.lstrip('.') or 'png'}")
        tmp.replace(target)
        return {"path": str(target), "assets": len(records)}

    async def import_story(self, path: str) -> dict:
        source = Path(path).expanduser()
        if not source.is_file():
            raise EngineError(-32602, "Choose a DecaLove story file (.dlstory).")
        try:
            archive = zipfile.ZipFile(source)
        except zipfile.BadZipFile as exc:
            raise EngineError(-32602, "This file is damaged or is not a DecaLove story.") from exc
        with archive:
            names = archive.namelist()
            size = sum(i.file_size for i in archive.infolist())
            if size > MAX_IMPORT_BYTES:
                raise EngineError(-32602, "This story file is too large to import.")
            self._require_space(size)
            for name in names:
                if name not in ("manifest.json", "rows.json", "assets.json") and not ASSET_NAME.match(name):
                    raise EngineError(-32602, f"Unexpected file in the story archive: {name[:80]}")
            try:
                manifest = json.loads(archive.read("manifest.json"))
                rows = json.loads(archive.read("rows.json"))
                assets = json.loads(archive.read("assets.json")) if "assets.json" in names else []
            except (KeyError, ValueError) as exc:
                raise EngineError(-32602, "This story file is incomplete.") from exc
            if manifest.get("format") != EXPORT_FORMAT or manifest.get("version") != 1:
                raise EngineError(-32602, "This file was made by an unsupported DecaLove version.")
            old = manifest.get("game_id", "")
            if not re.fullmatch(r"[0-9a-f]{32}", old or "") or not rows.get("games"):
                raise EngineError(-32602, "This story file is incomplete.")
            if await self.games.get(old) is None:
                new = old  # moving a story to this computer: keep it exactly as it was
            else:  # it is already here: import an independent copy
                new = uuid.uuid4().hex
                rows = rekey_rows(rows, old, new, [c.id for c in self.rt.world.characters])
            # Validate everything before it touches the database: the file is untrusted.
            try:
                _validate_rows(rows, new)
            except Exception as exc:
                raise EngineError(-32602, "The story in this file does not validate.") from exc
            for record in assets if isinstance(assets, list) else []:
                await self._import_asset(archive, names, record)
        try:
            await self.db.tx(lambda conn: restore_rows(conn, new, rows))
        except (ValueError, sqlite3.Error) as exc:
            raise EngineError(-32602, "The story in this file does not fit this library; nothing was imported.") from exc
        await self.library.ensure(new, (str(manifest.get("title") or "Imported story"))[:120])
        read = manifest.get("read_index")
        if isinstance(read, int) and read >= -1:
            await self.library.set_read(new, min(read, int(rows["games"][0]["cursor"])))
        return {"game_id": new, "title": manifest.get("title", "")}

    async def _import_asset(self, archive: zipfile.ZipFile, names: list[str], record: Any) -> None:
        """Stores one imported image under a key chosen here, never one from the file.

        Art already in this library (same id) is kept as it is, and imported art gets its
        own cache key, so a story file can neither overwrite nor poison the shared cache.
        """
        from app.domain.asset import AssetRecord

        asset_id = record.get("id") if isinstance(record, dict) else None
        if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", asset_id):
            return
        stored = next((n for n in names if n.startswith(f"assets/{asset_id}.") and ASSET_NAME.match(n)), None)
        if stored is None or await self.assets_repo.get(asset_id) is not None:
            return
        data = archive.read(stored)
        extension = stored.rsplit(".", 1)[1].lower()
        content_type = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}[extension]
        if not _looks_like(data, content_type):
            return  # not the image it claims to be: the scene falls back to a placeholder
        try:
            asset = AssetRecord.model_validate({**record, "id": asset_id, "cache_key": f"imported:{asset_id}",
                                                "object_key": f"imported/{asset_id}.{extension}",
                                                "content_type": content_type, "size_bytes": len(data)})
        except Exception:
            return
        await self.store.put(asset.object_key, data, asset.content_type)
        await self.assets_repo.put(asset)

    # -- settings, providers, diagnostics -------------------------------------------------------

    def settings_view(self) -> dict:
        return {"settings": _dump(self.settings), "secrets": {name: bool(self.secrets.get(name)) for name in SECRET_NAMES},
                "secret_store": self.secrets.backend, "presets": list(PRESETS), "effective_privacy": self.privacy_mode,
                "locations": {"llm.primary": self.settings.llm.primary.location,
                              "llm.fallback": self.settings.llm.fallback.location if self.settings.llm.fallback else None,
                              "tts": self.settings.tts.endpoint.location, "image": self.settings.image.endpoint.location}}

    async def settings_update(self, patch: dict, secrets: dict[str, str]) -> dict:
        preset = patch.pop("preset", None)
        if preset:
            if preset not in PRESETS:
                raise EngineError(-32602, f"Unknown preset {preset!r}.")
            patch = merge(patch, PRESETS[preset])  # the preset is applied last: it wins
        try:
            updated = EngineSettings.model_validate(merge(_dump(self.settings), patch))
        except Exception as exc:
            raise EngineError(-32602, f"Those settings are not valid: {str(exc)[:300]}") from exc
        for name, value in secrets.items():
            if name not in SECRET_NAMES:
                raise EngineError(-32602, f"Unknown secret {name!r}.")
            self.secrets.set(name, value)
        save_settings(self.data, updated)
        self.settings = updated
        await self.build()
        return self.settings_view()

    def providers_status(self) -> dict:
        s = self.settings
        def endpoint(e):
            return None if e is None else {"base_url": e.base_url, "model": e.model, "location": e.location,
                                           "allowed": not (e.location == "cloud" and self.privacy_mode == "local-only")}
        rows = self._endpoint_rows()
        return {"privacy": self.privacy_mode, "privacy_setting": s.privacy.mode,
                "cloud_disclosure_accepted": s.privacy.cloud_disclosure_accepted,
                "cloud_possible": any(r["can_send_to_cloud"] for r in rows),
                "cloud_endpoints": [f"{r['domain']} {r['role']}" for r in rows if r["can_send_to_cloud"]],
                "llm": {"enabled": s.llm.enabled, "narrator": self.chat.name if self.chat else "scripted (offline)",
                        "primary": endpoint(s.llm.primary), "fallback": endpoint(s.llm.fallback),
                        "cloud_fallback": s.llm.cloud_fallback, "last_error": self.chat.last_error if self.chat else None},
                "tts": {"enabled": s.tts.enabled, "endpoint": endpoint(s.tts.endpoint)},
                "image": {"enabled": s.image.enabled, "provider": s.image.provider, "endpoint": endpoint(s.image.endpoint)},
                "blocked": self.policy.blocked[-10:]}

    async def providers_test(self, domain: str) -> dict:
        s = self.settings
        endpoint = {"llm": s.llm.primary, "tts": s.tts.endpoint, "image": s.image.endpoint}[domain]
        path = {"llm": "/models", "tts": "/models", "image": "/sdapi/v1/sd-models" if s.image.provider == "a1111" else "/models"}[domain]
        if not endpoint.base_url:
            return {"ok": False, "kind": "config", "message": "No endpoint is configured."}
        policy = self.policy
        policy.allow(domain, endpoint.base_url)
        client = guarded_client(policy, domain, min(endpoint.timeout_s, 15))
        headers = {"Authorization": f"Bearer {self.secrets.get(endpoint.secret)}"} if endpoint.secret and self.secrets.get(endpoint.secret) else {}
        try:
            response = await client.get(f"{endpoint.base_url.rstrip('/')}{path}", headers=headers)
        except PrivacyBlocked as exc:
            return {"ok": False, "kind": "privacy", "message": str(exc), "location": endpoint.location}
        except httpx.HTTPError as exc:
            return {"ok": False, "kind": "unavailable", "message": f"Cannot reach {endpoint.base_url} ({type(exc).__name__}).",
                    "location": endpoint.location}
        finally:
            await client.aclose()
        if response.status_code in (401, 403):
            return {"ok": False, "kind": "auth", "message": "The server refused the API key.", "location": endpoint.location}
        if response.status_code >= 400:
            return {"ok": False, "kind": "error", "message": f"HTTP {response.status_code}", "location": endpoint.location}
        models: list[str] = []
        try:
            body = response.json()
            items = body.get("data", body) if isinstance(body, dict) else body
            models = [str(i.get("id") or i.get("model_name") or i.get("title")) for i in items if isinstance(i, dict)][:50]
        except ValueError:
            pass
        found = not endpoint.model or not models or any(endpoint.model in m for m in models)
        return {"ok": True, "location": endpoint.location, "models": models, "model_found": found,
                "message": "Connected." if found else f"Connected, but {endpoint.model!r} is not listed."}

    async def speak(self, text: str, character_id: str | None) -> dict:
        if self.speech is None:
            raise EngineError(-32007, "Voices are off.")
        try:
            return await self.speech.speak(text, character_id)
        except LLMError as exc:
            raise EngineError(-32009 if getattr(exc, "kind", "") == "privacy" else -32007, str(exc)) from exc

    async def usage_get(self) -> dict:
        summary = await self.usage.summary()
        budget = self.settings.budget
        cloud = sum(r["prompt_tokens"] + r["completion_tokens"] for r in summary["rows"] if r["location"] == "cloud")
        estimate = (cloud / 1_000_000 * budget.usd_per_million_tokens) if budget.usd_per_million_tokens is not None else None
        share = (cloud / budget.monthly_cloud_tokens) if budget.monthly_cloud_tokens else None
        return {**summary, "cloud_tokens": cloud, "estimated_usd": estimate, "estimate": True,
                "budget": _dump(budget), "budget_used": share,
                "warning": bool(share is not None and share * 100 >= budget.warn_at_percent)}

    def _endpoint_rows(self) -> list[dict]:
        """Every configured endpoint, whether it is in use, and whether it can reach the cloud.

        The same rule as the provider assembly: a cloud fallback counts only when the
        player turned cloud fallback on, and nothing counts in local-only mode.
        """
        s = self.settings
        fallback = s.llm.fallback
        fallback_used = bool(s.llm.enabled and fallback and fallback.base_url and fallback.model
                             and (fallback.location == "local" or s.llm.cloud_fallback))
        rows = []
        for domain, role, enabled, endpoint in (("llm", "primary", s.llm.enabled, s.llm.primary),
                                                ("llm", "fallback", fallback_used, fallback),
                                                ("tts", "speech", s.tts.enabled, s.tts.endpoint),
                                                ("image", "images", s.image.enabled, s.image.endpoint)):
            if endpoint is None:
                continue
            location = classify_url(endpoint.base_url) if endpoint.base_url else "local"
            rows.append({"domain": domain, "role": role, "enabled": enabled, "url": endpoint.base_url,
                         "location": location,
                         "can_send_to_cloud": enabled and location == "cloud" and self.privacy_mode != "local-only"})
        return rows

    async def verify_local_only(self) -> dict:
        s = self.settings
        rows = self._endpoint_rows()
        # Prove the boundary refuses a cloud host, without any network traffic.
        probe = NetworkPolicy(mode=self.privacy_mode)
        probe.allow("llm", "https://api.openai.com/v1")
        try:
            probe.check("llm", httpx.URL("https://api.openai.com/v1/chat/completions"), "cloud")
            self_test = "cloud requests are allowed in this mode"
        except PrivacyBlocked:
            self_test = "cloud requests are refused at the network boundary"
        local_only = self.privacy_mode == "local-only"
        return {"mode": self.privacy_mode, "local_only": local_only, "endpoints": rows, "self_test": self_test,
                "verdict": "No story content can leave this computer." if local_only
                else ("No cloud endpoint is enabled." if not any(r["can_send_to_cloud"] for r in rows)
                      else "Some content can go to cloud providers you configured."),
                "telemetry": "none"}

    async def integrity(self) -> dict:
        check = await asyncio.to_thread(self.db.integrity)
        counts = await self.db.run(lambda conn: {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                                                 for t in ("games", "game_steps", "memories", "saves", "assets")})
        return {"database": check, "counts": counts}

    def logs_tail(self, lines: int) -> dict:
        path = self.data / "logs" / "engine.log"
        try:
            text = path.read_text(errors="replace").splitlines()[-lines:]
        except OSError:
            text = []
        return {"lines": text}

