"""SQLite: the desktop's database, with no server to install.

One file in the data directory, WAL journal and full sync, so a crash or power cut loses
at most the write in flight and never corrupts what was committed. Every statement runs
on one dedicated thread, which serialises access without blocking the event loop.

The step ledger is stored one row per step. Delivered steps are immutable, so a save
rewrites only the undelivered tail (which art back-fills may still patch) and the
session head; a three-thousand-step story costs the same to save as a new one.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.domain.asset import AssetRecord
from app.domain.chronicle import ChronicleEntry
from app.domain.knowledge import CharacterKnowledge
from app.domain.memory import MemoryRecord
from app.domain.state import GameSession
from app.domain.threads import NarrativeThread
from app.domain.trace import NarrativeTrace
from app.repositories.base import StaleSessionError
from app.repositories.memory_repo import InMemoryGameRepository

SCHEMA_VERSION = 3

MIGRATIONS: list[str] = [
    # 1: the engine's own records, one table per repository.
    """
    CREATE TABLE games (id TEXT PRIMARY KEY, world_id TEXT NOT NULL, head TEXT NOT NULL,
        cursor INTEGER NOT NULL, steps INTEGER NOT NULL, ended INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_played_at TEXT NOT NULL,
        version INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE game_steps (game_id TEXT NOT NULL, idx INTEGER NOT NULL, data TEXT NOT NULL,
        PRIMARY KEY (game_id, idx));
    CREATE TABLE memories (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, character TEXT, data TEXT NOT NULL);
    CREATE INDEX memories_game ON memories (game_id, character);
    CREATE TABLE knowledge (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, character_id TEXT, data TEXT NOT NULL);
    CREATE INDEX knowledge_game ON knowledge (game_id);
    CREATE TABLE threads (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, data TEXT NOT NULL);
    CREATE INDEX threads_game ON threads (game_id);
    CREATE TABLE traces (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, batch_id TEXT, created_at TEXT, data TEXT NOT NULL);
    CREATE INDEX traces_game ON traces (game_id, created_at);
    CREATE TABLE chronicle (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, idx INTEGER NOT NULL, data TEXT NOT NULL);
    CREATE INDEX chronicle_game ON chronicle (game_id, idx);
    CREATE TABLE assets (id TEXT PRIMARY KEY, cache_key TEXT UNIQUE NOT NULL, data TEXT NOT NULL);
    """,
    # 2: what the desktop adds around the engine.
    """
    CREATE TABLE library (game_id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', pinned INTEGER NOT NULL DEFAULT 0,
        archived INTEGER NOT NULL DEFAULT 0, playtime_s REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
        last_played_at TEXT NOT NULL);
    CREATE TABLE saves (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, slot TEXT NOT NULL, label TEXT NOT NULL,
        created_at TEXT NOT NULL, step_index INTEGER NOT NULL, summary TEXT NOT NULL, data BLOB NOT NULL);
    CREATE INDEX saves_game ON saves (game_id, created_at);
    CREATE TABLE usage (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, month TEXT NOT NULL,
        domain TEXT NOT NULL, endpoint TEXT NOT NULL, location TEXT NOT NULL,
        prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
        characters INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX usage_month ON usage (month, location);
    """,
    # 3: where the player stopped reading. Batches deliver ahead of the reader, so the
    # engine's cursor alone cannot say which delivered lines the player has seen.
    """
    ALTER TABLE library ADD COLUMN read_index INTEGER NOT NULL DEFAULT -1;
    ALTER TABLE saves ADD COLUMN read_index INTEGER NOT NULL DEFAULT -1;
    """,
]

#: Tables whose rows belong to one game, with the column naming it.
PER_GAME = {"games": "id", "game_steps": "game_id", "memories": "game_id", "knowledge": "game_id",
            "threads": "game_id", "chronicle": "game_id"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _iso(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sqlite")
        self.conn: sqlite3.Connection | None = None
        self._executor.submit(self._open).result()

    def _open(self) -> None:
        conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        self.conn = conn
        self._migrate()

    def _migrate(self) -> None:
        conn = self.conn
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        current = row[0] if row else 0
        if current > SCHEMA_VERSION:
            raise RuntimeError(f"This data was written by a newer DecaLove (schema {current}). Update the app to open it.")
        if 0 < current < SCHEMA_VERSION:  # an upgrade: keep the old database until the player deletes it
            backups = self.path.parent.parent / "backups"
            backups.mkdir(parents=True, exist_ok=True)
            dest = sqlite3.connect(backups / f"before-schema-{SCHEMA_VERSION}-{datetime.now():%Y%m%d-%H%M%S}.sqlite3")
            with dest:
                conn.backup(dest)
            dest.close()
        for number in range(current + 1, SCHEMA_VERSION + 1):
            conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in filter(str.strip, MIGRATIONS[number - 1].split(";")):
                    conn.execute(statement)
                conn.execute("DELETE FROM schema_version")
                conn.execute("INSERT INTO schema_version (version) VALUES (?)", (number,))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    async def run(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, fn, self.conn)

    async def tx(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        """Runs ``fn`` in one transaction: all of it commits, or none of it does."""
        def work(conn: sqlite3.Connection):
            conn.execute("BEGIN IMMEDIATE")
            try:
                value = fn(conn)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return value
        return await self.run(work)

    def integrity(self) -> str:
        return self._executor.submit(lambda: self.conn.execute("PRAGMA integrity_check").fetchone()[0]).result()

    def backup_to(self, target: Path) -> None:
        def work():
            dest = sqlite3.connect(target)
            with dest:
                self.conn.backup(dest)
            dest.close()
        self._executor.submit(work).result()

    def close(self) -> None:
        if self.conn is None:
            return  # already closed

        def work():
            if self.conn is not None:
                self.conn.close()
                self.conn = None
        self._executor.submit(work).result()
        self._executor.shutdown(wait=True)


def _dump(model) -> str:
    return model.model_dump_json()


# -- the engine's repositories ------------------------------------------------------------


class SQLiteGameRepository:
    name = "sqlite"

    def __init__(self, db: Database) -> None:
        self.db = db
        #: The last committed copy of each open game. Only this process writes, so the
        #: cache is never stale; it saves re-reading a long ledger on every poll.
        self._cache: dict[str, GameSession] = {}

    def invalidate(self, game_id: str | None = None) -> None:
        if game_id is None:
            self._cache.clear()
        else:
            self._cache.pop(game_id, None)

    async def create(self, session: GameSession) -> None:
        head = session.model_dump_json(exclude={"steps"})
        steps = [(session.id, index, _dump(step)) for index, step in enumerate(session.steps)]

        def work(conn):
            conn.execute(
                "INSERT INTO games (id, world_id, head, cursor, steps, ended, created_at, updated_at, last_played_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (session.id, session.world_id, head, session.cursor, len(session.steps), int(session.ended),
                 _iso(session.created_at), _iso(session.updated_at), _iso(session.last_played_at)))
            conn.executemany("INSERT INTO game_steps (game_id, idx, data) VALUES (?, ?, ?)", steps)
        await self.db.tx(work)
        self._cache[session.id] = InMemoryGameRepository._clone(session)

    async def get(self, game_id: str) -> GameSession | None:
        cached = self._cache.get(game_id)
        if cached is not None:
            return InMemoryGameRepository._clone(cached)

        def work(conn):
            row = conn.execute("SELECT head FROM games WHERE id = ?", (game_id,)).fetchone()
            if row is None:
                return None
            steps = [r[0] for r in conn.execute("SELECT data FROM game_steps WHERE game_id = ? ORDER BY idx", (game_id,))]
            return row[0], steps
        found = await self.db.run(work)
        if found is None:
            return None
        head, steps = found
        session = GameSession.model_validate({**json.loads(head), "steps": [json.loads(s) for s in steps]})
        self._cache[game_id] = InMemoryGameRepository._clone(session)
        return session

    async def save(self, session: GameSession) -> None:
        session.touch()
        head = session.model_dump_json(exclude={"steps"})
        total = len(session.steps)

        def work(conn):
            row = conn.execute("SELECT cursor FROM games WHERE id = ?", (session.id,)).fetchone()
            if row is None:
                raise StaleSessionError(f"game {session.id} does not exist")
            # Delivered steps never change; everything after the stored cursor might.
            start = max(0, min(row[0], session.cursor) + 1)
            conn.executemany(
                "INSERT INTO game_steps (game_id, idx, data) VALUES (?, ?, ?) "
                "ON CONFLICT (game_id, idx) DO UPDATE SET data = excluded.data",
                [(session.id, index, _dump(session.steps[index])) for index in range(start, total)])
            conn.execute("DELETE FROM game_steps WHERE game_id = ? AND idx >= ?", (session.id, total))
            conn.execute(
                "UPDATE games SET head = ?, cursor = ?, steps = ?, ended = ?, updated_at = ?, last_played_at = ?, "
                "version = version + 1 WHERE id = ?",
                (head, session.cursor, total, int(session.ended), _iso(session.updated_at),
                 _iso(session.last_played_at), session.id))
        await self.db.tx(work)
        self._cache[session.id] = InMemoryGameRepository._clone(session)

    async def delete(self, game_id: str) -> bool:
        def work(conn):
            gone = conn.execute("DELETE FROM games WHERE id = ?", (game_id,)).rowcount
            for table, column in PER_GAME.items():
                if table != "games":
                    conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (game_id,))
            conn.execute("DELETE FROM traces WHERE game_id = ?", (game_id,))
            return gone > 0
        self.invalidate(game_id)
        return await self.db.tx(work)

    async def list_ids(self, limit: int = 50) -> list[str]:
        return await self.db.run(lambda conn: [r[0] for r in conn.execute(
            "SELECT id FROM games ORDER BY last_played_at DESC LIMIT ?", (limit,))])

    async def delete_if_not_played_since(self, game_id: str, cutoff: datetime) -> bool:
        # The desktop never collects saves; the maintenance loop is not started.
        return False

    async def ids_not_played_since(self, cutoff: datetime, limit: int = 200) -> list[str]:
        return []


class _Documents:
    """Upsert-by-id JSON rows, filtered by game."""

    table = ""
    model: type = object

    def __init__(self, db: Database) -> None:
        self.db = db

    async def _for_game(self, game_id: str, where: str = "", args: tuple = (), order: str = "") -> list:
        rows = await self.db.run(lambda conn: [r[0] for r in conn.execute(
            f"SELECT data FROM {self.table} WHERE game_id = ? {where} {order}", (game_id, *args))])
        return [self.model.model_validate_json(row) for row in rows]

    async def purge_game(self, game_id: str) -> int:
        return await self.db.tx(lambda conn: conn.execute(f"DELETE FROM {self.table} WHERE game_id = ?", (game_id,)).rowcount)


class SQLiteMemoryRepository(_Documents):
    name = "sqlite"
    table = "memories"
    model = MemoryRecord

    async def add(self, record: MemoryRecord) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "INSERT OR IGNORE INTO memories (id, game_id, character, data) VALUES (?, ?, ?, ?)",
            (record.id, record.game_id, record.character, _dump(record))))

    async def replace(self, record: MemoryRecord) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO memories (id, game_id, character, data) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET data = excluded.data, character = excluded.character",
            (record.id, record.game_id, record.character, _dump(record))))

    async def for_game(self, game_id: str, character: str | None = None) -> list[MemoryRecord]:
        if character is None:
            return await self._for_game(game_id, order="ORDER BY rowid")
        return await self._for_game(game_id, "AND character = ?", (character,), "ORDER BY rowid")


class SQLiteKnowledgeRepository(_Documents):
    name = "sqlite"
    table = "knowledge"
    model = CharacterKnowledge

    async def upsert(self, record: CharacterKnowledge) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO knowledge (id, game_id, character_id, data) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET data = excluded.data",
            (record.id, record.game_id, record.character_id, _dump(record))))

    async def for_game(self, game_id: str, character_id: str | None = None) -> list[CharacterKnowledge]:
        if character_id is None:
            return await self._for_game(game_id, order="ORDER BY rowid")
        return await self._for_game(game_id, "AND character_id = ?", (character_id,), "ORDER BY rowid")


class SQLiteThreadRepository(_Documents):
    name = "sqlite"
    table = "threads"
    model = NarrativeThread

    async def upsert(self, record: NarrativeThread) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO threads (id, game_id, data) VALUES (?, ?, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data",
            (record.id, record.game_id, _dump(record))))

    async def for_game(self, game_id: str) -> list[NarrativeThread]:
        found = await self._for_game(game_id)
        found.sort(key=lambda thread: (thread.status.value, -thread.priority))
        return found


class SQLiteTraceRepository(_Documents):
    name = "sqlite"
    table = "traces"
    model = NarrativeTrace

    async def upsert(self, record: NarrativeTrace) -> None:
        record.updated_at = datetime.now(timezone.utc)
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO traces (id, game_id, batch_id, created_at, data) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET data = excluded.data, batch_id = excluded.batch_id",
            (record.id, record.game_id, record.batch_id, _iso(record.created_at), _dump(record))))

    async def for_game(self, game_id: str, limit: int = 200) -> list[NarrativeTrace]:
        found = await self._for_game(game_id, order="ORDER BY created_at")
        return found[-limit:]

    async def mark_delivered(self, game_id: str, batch_id: str, step_index: int) -> int:
        def work(conn):
            rows = conn.execute("SELECT id, data FROM traces WHERE game_id = ? AND batch_id = ?", (game_id, batch_id)).fetchall()
            for trace_id, data in rows:
                record = NarrativeTrace.model_validate_json(data)
                record.delivered = True
                record.step_index = max(record.step_index, step_index)
                conn.execute("UPDATE traces SET data = ? WHERE id = ?", (_dump(record), trace_id))
            return len(rows)
        return await self.db.tx(work)


class SQLiteChronicleRepository(_Documents):
    name = "sqlite"
    table = "chronicle"
    model = ChronicleEntry

    async def note_attempt(self, game_id: str, batch_id: str, action: str) -> None:
        key = ChronicleEntry.key(game_id, batch_id)

        def work(conn):
            row = conn.execute("SELECT data FROM chronicle WHERE id = ?", (key,)).fetchone()
            entry = ChronicleEntry.model_validate_json(row[0]) if row else ChronicleEntry(
                id=key, game_id=game_id, batch_id=batch_id, player_action=action)
            entry.player_action = action
            conn.execute("INSERT INTO chronicle (id, game_id, idx, data) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT (id) DO UPDATE SET data = excluded.data", (key, game_id, entry.index, _dump(entry)))
        await self.db.tx(work)

    async def record_scene(self, entry: ChronicleEntry) -> None:
        def work(conn):
            row = conn.execute("SELECT data FROM chronicle WHERE id = ?", (entry.id,)).fetchone()
            stored = entry.model_copy(deep=True)
            if row:
                existing = ChronicleEntry.model_validate_json(row[0])
                stored.player_action = existing.player_action or entry.player_action
                stored.created_at = existing.created_at
            conn.execute("INSERT INTO chronicle (id, game_id, idx, data) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT (id) DO UPDATE SET data = excluded.data, idx = excluded.idx",
                         (stored.id, stored.game_id, stored.index, _dump(stored)))
        await self.db.tx(work)

    async def for_game(self, game_id: str, limit: int = 200) -> list[ChronicleEntry]:
        found = await self._for_game(game_id, order="ORDER BY idx")
        return found[-limit:]


class SQLiteAssetRepository:
    name = "sqlite"

    def __init__(self, db: Database) -> None:
        self.db = db

    async def by_cache_key(self, cache_key: str) -> AssetRecord | None:
        row = await self.db.run(lambda conn: conn.execute("SELECT data FROM assets WHERE cache_key = ?", (cache_key,)).fetchone())
        return AssetRecord.model_validate_json(row[0]) if row else None

    async def get(self, asset_id: str) -> AssetRecord | None:
        row = await self.db.run(lambda conn: conn.execute("SELECT data FROM assets WHERE id = ?", (asset_id,)).fetchone())
        return AssetRecord.model_validate_json(row[0]) if row else None

    async def put(self, record: AssetRecord) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO assets (id, cache_key, data) VALUES (?, ?, ?) "
            "ON CONFLICT (cache_key) DO UPDATE SET data = excluded.data, id = excluded.id",
            (record.id, record.cache_key, _dump(record))))


# -- what the desktop adds ---------------------------------------------------------------


class LibraryStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def ensure(self, game_id: str, title: str = "") -> None:
        now = utcnow()
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO library (game_id, title, created_at, last_played_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (game_id) DO NOTHING", (game_id, title, now, now)))

    async def touch(self, game_id: str, played_s: float = 0.0) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "UPDATE library SET last_played_at = ?, playtime_s = playtime_s + ? WHERE game_id = ?",
            (utcnow(), max(0.0, played_s), game_id)))

    async def update(self, game_id: str, *, title=None, pinned=None, archived=None) -> bool:
        sets, args = [], []
        for column, value in (("title", title), ("pinned", pinned), ("archived", archived)):
            if value is not None:
                sets.append(f"{column} = ?")
                args.append(int(value) if isinstance(value, bool) else value)
        if not sets:
            return True
        return await self.db.tx(lambda conn: conn.execute(
            f"UPDATE library SET {', '.join(sets)} WHERE game_id = ?", (*args, game_id)).rowcount > 0)

    async def set_read(self, game_id: str, index: int) -> None:
        await self.db.tx(lambda conn: conn.execute(
            "UPDATE library SET read_index = ? WHERE game_id = ?", (index, game_id)))

    async def read_index(self, game_id: str) -> int:
        row = await self.db.run(lambda conn: conn.execute(
            "SELECT read_index FROM library WHERE game_id = ?", (game_id,)).fetchone())
        return int(row[0]) if row else -1

    async def rows(self) -> list[dict]:
        def work(conn):
            cursor = conn.execute(
                "SELECT l.game_id, l.title, l.pinned, l.archived, l.playtime_s, l.created_at, l.last_played_at, "
                "g.cursor, g.steps, g.ended, g.world_id, (SELECT COUNT(*) FROM saves s WHERE s.game_id = l.game_id), "
                "l.read_index FROM library l JOIN games g ON g.id = l.game_id")
            keys = ("game_id", "title", "pinned", "archived", "playtime_s", "created_at", "last_played_at",
                    "cursor", "steps", "ended", "world_id", "saves", "read_index")
            return [dict(zip(keys, row)) for row in cursor]
        return await self.db.run(work)

    async def delete(self, game_id: str) -> None:
        await self.db.tx(lambda conn: conn.execute("DELETE FROM library WHERE game_id = ?", (game_id,)))


def snapshot_rows(conn: sqlite3.Connection, game_id: str) -> dict[str, list]:
    """Every row of one game, for a save slot or an export. Traces are diagnostics: left out."""
    rows: dict[str, list] = {}
    for table, column in PER_GAME.items():
        cursor = conn.execute(f"SELECT * FROM {table} WHERE {column} = ?", (game_id,))
        names = [d[0] for d in cursor.description]
        rows[table] = [dict(zip(names, row)) for row in cursor]
    return rows


def restore_rows(conn: sqlite3.Connection, game_id: str, rows: dict[str, list]) -> None:
    """Replaces one game's rows. Rows may come from an imported file, so nothing in them
    reaches SQL text: tables are fixed, column names must be the table's own, and every
    row must belong to ``game_id``. Anything else raises ``ValueError`` before a write."""
    plan: list[tuple[str, list[str], list]] = []
    for table, column in PER_GAME.items():  # games first: steps and the rest refer to it
        columns = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        for row in rows.get(table, []):
            if not isinstance(row, dict) or not row or not set(row) <= set(columns):
                raise ValueError(f"unexpected columns in {table}")
            if row.get(column) != game_id:
                raise ValueError(f"a {table} row belongs to another story")
            names = [name for name in columns if name in row]  # the schema's own names, never the file's
            plan.append((table, names, [row[name] for name in names]))
    for table, column in PER_GAME.items():
        conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (game_id,))
    for table, names, values in plan:
        conn.execute(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})", values)


def remap_rows(rows: dict[str, list], old: str, new: str) -> dict[str, list]:
    """Moves a snapshot to another game id. Ids are opaque hex, so a textual swap is exact."""
    return json.loads(json.dumps(rows).replace(old, new))


class SaveStore:
    def __init__(self, db: Database, games: SQLiteGameRepository) -> None:
        self.db = db
        self.games = games

    async def create(self, game_id: str, slot: str, label: str) -> dict:
        save_id = uuid.uuid4().hex

        def work(conn):
            rows = snapshot_rows(conn, game_id)
            if not rows["games"]:
                raise KeyError(game_id)
            head = rows["games"][0]
            session_head = json.loads(head["head"])
            summary = (session_head.get("history") or [""])[-1][:200] if session_head.get("history") else ""
            found = conn.execute("SELECT read_index FROM library WHERE game_id = ?", (game_id,)).fetchone()
            read = min(int(found[0]), head["cursor"]) if found and found[0] >= 0 else head["cursor"]
            if slot in ("quick", "auto"):  # one rolling slot of each kind per story
                conn.execute("DELETE FROM saves WHERE game_id = ? AND slot = ?", (game_id, slot))
            blob = zlib.compress(json.dumps(rows).encode("utf-8"), 6)
            created = utcnow()
            conn.execute("INSERT INTO saves (id, game_id, slot, label, created_at, step_index, summary, data, read_index) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (save_id, game_id, slot, label or slot.title(), created, head["cursor"], summary, blob, read))
            return {"id": save_id, "game_id": game_id, "slot": slot, "label": label or slot.title(),
                    "created_at": created, "step_index": head["cursor"], "read_index": read, "summary": summary}
        return await self.db.tx(work)

    async def list(self, game_id: str | None = None) -> list[dict]:
        def work(conn):
            query = "SELECT id, game_id, slot, label, created_at, step_index, summary, read_index FROM saves"
            args: tuple = ()
            if game_id:
                query += " WHERE game_id = ?"
                args = (game_id,)
            keys = ("id", "game_id", "slot", "label", "created_at", "step_index", "summary", "read_index")
            return [dict(zip(keys, row)) for row in conn.execute(query + " ORDER BY created_at DESC", args)]
        return await self.db.run(work)

    async def rows(self, save_id: str) -> tuple[str, dict[str, list]]:
        row = await self.db.run(lambda conn: conn.execute("SELECT game_id, data FROM saves WHERE id = ?", (save_id,)).fetchone())
        if row is None:
            raise KeyError(save_id)
        return row[0], json.loads(zlib.decompress(row[1]))

    async def load(self, save_id: str) -> str:
        """Rewinds the story to the slot, keeping a safety save of where it was."""
        game_id, rows = await self.rows(save_id)

        def work(conn):
            current = snapshot_rows(conn, game_id)
            if current["games"]:
                found = conn.execute("SELECT read_index FROM library WHERE game_id = ?", (game_id,)).fetchone()
                conn.execute("DELETE FROM saves WHERE game_id = ? AND slot = 'before-load'", (game_id,))
                conn.execute("INSERT INTO saves (id, game_id, slot, label, created_at, step_index, summary, data, "
                             "read_index) VALUES (?, ?, 'before-load', 'Before loading', ?, ?, '', ?, ?)",
                             (uuid.uuid4().hex, game_id, utcnow(), current["games"][0]["cursor"],
                              zlib.compress(json.dumps(current).encode("utf-8"), 6), found[0] if found else -1))
            restore_rows(conn, game_id, rows)
            read = conn.execute("SELECT read_index FROM saves WHERE id = ?", (save_id,)).fetchone()
            conn.execute("UPDATE library SET read_index = ? WHERE game_id = ?",
                         (read[0] if read and read[0] >= 0 else rows["games"][0]["cursor"], game_id))
        await self.db.tx(work)
        self.games.invalidate(game_id)
        return game_id

    async def delete(self, save_id: str) -> bool:
        return await self.db.tx(lambda conn: conn.execute("DELETE FROM saves WHERE id = ?", (save_id,)).rowcount > 0)


class UsageStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def record(self, domain: str, endpoint: str, location: str, prompt: int = 0, completion: int = 0,
                     characters: int = 0) -> None:
        now = datetime.now(timezone.utc)
        await self.db.tx(lambda conn: conn.execute(
            "INSERT INTO usage (at, month, domain, endpoint, location, prompt_tokens, completion_tokens, characters) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (now.isoformat(), now.strftime("%Y-%m"), domain, endpoint, location, prompt, completion, characters)))

    def month_cloud_tokens_sync(self) -> int:
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        def work(conn):
            row = conn.execute("SELECT COALESCE(SUM(prompt_tokens + completion_tokens), 0) FROM usage "
                               "WHERE month = ? AND location = 'cloud'", (month,)).fetchone()
            return int(row[0])
        return self.db._executor.submit(work, self.db.conn).result()

    async def summary(self) -> dict:
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        def work(conn):
            rows = conn.execute(
                "SELECT domain, location, SUM(prompt_tokens), SUM(completion_tokens), SUM(characters), COUNT(*) "
                "FROM usage WHERE month = ? GROUP BY domain, location", (month,)).fetchall()
            return [{"domain": r[0], "location": r[1], "prompt_tokens": r[2] or 0, "completion_tokens": r[3] or 0,
                     "characters": r[4] or 0, "requests": r[5]} for r in rows]
        return {"month": month, "rows": await self.db.run(work)}
