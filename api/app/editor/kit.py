"""The editor's composition: one storage service, and the agent, MCP server and builder on it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.assets.base import AssetStore
from app.editor.agent import GameAgent
from app.editor.build import Builder
from app.editor.mcp import McpServer
from app.editor.repository import EditorRepository
from app.editor.service import EditorService
from app.services.writing_service import WritingService


@dataclass
class EditorKit:
    service: EditorService
    agent: GameAgent
    mcp: McpServer
    builder: Builder

    def describe(self, *, mcp_enabled: bool) -> dict:
        return {"storage": self.service.repo.backend, "agent": self.agent.available, "mcp": mcp_enabled}


async def build_editor(*, storage_backend: str, store: AssetStore, writing: WritingService, db: Any = None) -> EditorKit:
    repository = await EditorRepository.mongo(db) if storage_backend == "mongo" else EditorRepository.memory()
    service = EditorService(repository, store)
    return EditorKit(service=service, agent=GameAgent(service, writing), mcp=McpServer(service), builder=Builder(service))
