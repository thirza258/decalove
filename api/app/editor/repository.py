"""Editor persistence: MongoDB beside game saves, or memory for offline development.

Seven small collections, one shape of access each: projects are revisioned documents
(compare-and-swap on ``revision``, the writing workspace's rule), everything else is
append-mostly records filtered by project.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Protocol

from pymongo import ASCENDING, DESCENDING, ReturnDocument

NAMES = ("projects", "files", "proposals", "history", "activity", "sessions", "builds", "tokens")


class Collection(Protocol):
    async def get(self, key: str) -> dict | None: ...
    async def put(self, document: dict) -> None: ...
    async def insert_new(self, document: dict) -> bool: ...
    async def swap(self, key: str, revision: int, fields: dict) -> dict | None: ...
    async def update(self, key: str, fields: dict) -> None: ...
    async def find(self, match: dict, *, sort: str, descending: bool = True, limit: int = 100) -> list[dict]: ...
    async def count(self, match: dict) -> int: ...
    async def delete(self, match: dict) -> None: ...


class MemoryCollection:
    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    async def get(self, key: str) -> dict | None:
        return deepcopy(self.items.get(key))

    async def put(self, document: dict) -> None:
        self.items[document["_id"]] = deepcopy(document)

    async def insert_new(self, document: dict) -> bool:
        if document["_id"] in self.items:
            return False
        self.items[document["_id"]] = deepcopy(document)
        return True

    async def swap(self, key: str, revision: int, fields: dict) -> dict | None:
        current = self.items.get(key)
        if current is None or current.get("revision") != revision:
            return None
        current.update(deepcopy(fields))
        current["revision"] = revision + 1
        return deepcopy(current)

    async def update(self, key: str, fields: dict) -> None:
        if key in self.items:
            self.items[key].update(deepcopy(fields))

    def _matches(self, document: dict, match: dict) -> bool:
        return all(document.get(field) == value for field, value in match.items())

    async def find(self, match: dict, *, sort: str, descending: bool = True, limit: int = 100) -> list[dict]:
        found = [d for d in self.items.values() if self._matches(d, match)]
        found.sort(key=lambda d: d.get(sort) or 0, reverse=descending)
        return deepcopy(found[:limit])

    async def count(self, match: dict) -> int:
        return sum(1 for d in self.items.values() if self._matches(d, match))

    async def delete(self, match: dict) -> None:
        for key in [k for k, d in self.items.items() if self._matches(d, match)]:
            del self.items[key]


class MongoCollection:
    def __init__(self, collection: Any) -> None:
        self.collection = collection

    async def get(self, key: str) -> dict | None:
        return await self.collection.find_one({"_id": key})

    async def put(self, document: dict) -> None:
        await self.collection.replace_one({"_id": document["_id"]}, document, upsert=True)

    async def insert_new(self, document: dict) -> bool:
        result = await self.collection.update_one({"_id": document["_id"]}, {"$setOnInsert": document}, upsert=True)
        return result.upserted_id is not None

    async def swap(self, key: str, revision: int, fields: dict) -> dict | None:
        return await self.collection.find_one_and_update(
            {"_id": key, "revision": revision}, {"$set": fields, "$inc": {"revision": 1}},
            return_document=ReturnDocument.AFTER,
        )

    async def update(self, key: str, fields: dict) -> None:
        await self.collection.update_one({"_id": key}, {"$set": fields})

    async def find(self, match: dict, *, sort: str, descending: bool = True, limit: int = 100) -> list[dict]:
        cursor = self.collection.find(match).sort(sort, DESCENDING if descending else ASCENDING).limit(limit)
        return await cursor.to_list(length=limit)

    async def count(self, match: dict) -> int:
        return await self.collection.count_documents(match)

    async def delete(self, match: dict) -> None:
        await self.collection.delete_many(match)


class EditorRepository:
    def __init__(self, collections: dict[str, Collection], backend: str) -> None:
        self.backend = backend
        self.projects = collections["projects"]
        self.files = collections["files"]
        self.proposals = collections["proposals"]
        self.history = collections["history"]
        self.activity = collections["activity"]
        self.sessions = collections["sessions"]
        self.builds = collections["builds"]
        #: One MCP token per project, looked up by its SHA-256 (``token_hash``).
        self.tokens = collections["tokens"]

    @classmethod
    def memory(cls) -> EditorRepository:
        return cls({name: MemoryCollection() for name in NAMES}, "memory")

    @classmethod
    async def mongo(cls, db: Any) -> EditorRepository:
        repository = cls({name: MongoCollection(db[f"editor_{name}"]) for name in NAMES}, "mongo")
        for name in ("files", "proposals", "history", "activity", "builds", "sessions"):
            await db[f"editor_{name}"].create_index([("project_id", ASCENDING), ("created_at", DESCENDING)])
        await db["editor_tokens"].create_index([("token_hash", ASCENDING)], unique=True)
        return repository
