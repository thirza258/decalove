"""The Game Editor's API: projects, assets, reviewed changes, the agent, builds and MCP.

A project id is a capability, like a writing workspace id: anyone holding the editor link
can open and change the project. Agents never get it: MCP uses a separate, revocable token
(``/editor/mcp/<token>``) that reaches only the MCP tools, so the permission the author
chose cannot be bypassed through the REST routes. A build id only plays the frozen build;
it never reveals the project.
"""

from __future__ import annotations

import asyncio
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import PyMongoError
from urllib3.exceptions import HTTPError

from app.assets.base import AssetStoreError
from app.config import settings
from app.dependencies import RuntimeDep
from app.editor.agent import AgentRequest
from app.editor.build import BuildRequest
from app.editor.schema import TruthField
from app.editor.script import import_character_doc, import_script
from app.editor.service import EDITOR_ACTOR, EditorConflict, EditorNotFound
from app.editor.templates import TEMPLATE_IDS, catalogue
from app.editor.tools import TOOLS, ToolContext, ToolError, brief
from app.llm.base import LLMError
from app.routes.writing import propose
from app.runtime import Runtime

router = APIRouter(prefix="/editor", tags=["editor"])
MAX_UPLOAD = 12_000_000


async def call(work, timeout: float = 20):
    try:
        return await asyncio.wait_for(work, timeout=timeout)
    except EditorConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EditorNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0]) if exc.args else "Not found") from exc
    except ValueError as exc:  # includes ToolError and pydantic's ValidationError
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (TimeoutError, PyMongoError, AssetStoreError, OSError, HTTPError) as exc:
        raise HTTPException(status_code=503,
                            detail="Storage is unavailable. Your edits are kept in this browser; retry saving.") from exc


def media(data: bytes, content_type: str, *, download: str | None = None) -> Response:
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
               "Content-Security-Policy": "default-src 'none'; sandbox"}
    headers["Content-Disposition"] = f'attachment; filename="{download}"' if download else "inline"
    return Response(content=data, media_type=content_type, headers=headers)


async def body_of(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="Files are up to 12 MB.")
    payload = await request.body()
    if len(payload) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="Files are up to 12 MB.")
    return payload


class CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: str = Field(default="blank", max_length=40)
    title: str = Field(default="", max_length=120)
    author: str = Field(default="", max_length=120)


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    data: dict


class DocumentImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=200_000)
    path: str = Field(min_length=1, max_length=400)
    source_id: str = Field(default="", max_length=64)
    role: Literal["story", "character"] = "story"
    truth: list[TruthField] = Field(default_factory=list, max_length=5)
    chapter: str = Field(default="", max_length=120)
    sync: bool = False


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str = Field(max_length=64)
    args: dict = Field(default_factory=dict)


class ProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(default="", max_length=2000)
    source: Literal["editor", "import", "sync"] = "editor"
    actor: str = Field(default="", max_length=60)
    ops: list[Operation] = Field(min_length=1, max_length=500)
    references: list[str] = Field(default_factory=list, max_length=50)
    warnings: list[str] = Field(default_factory=list, max_length=50)


class ApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    include: list[int] | None = Field(default=None, max_length=500)


class RevertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    force: bool = False
    latest_only: bool = False


class ActivityEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(max_length=60)
    summary: str = Field(max_length=300)


class ActivityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entries: list[ActivityEntry] = Field(min_length=1, max_length=50)


class ToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    args: dict = Field(default_factory=dict)


# -- projects ------------------------------------------------------------------------


@router.get("/status")
async def status(runtime: Runtime = RuntimeDep) -> dict:
    return {**runtime.editor.describe(mcp_enabled=settings.EDITOR_MCP_ENABLED), "files": runtime.store.name,
            "templates": catalogue()}


@router.post("/projects")
async def create_project(request: CreateRequest, runtime: Runtime = RuntimeDep) -> dict:
    if request.template not in TEMPLATE_IDS:
        raise HTTPException(status_code=422, detail="Unknown template")
    return await call(runtime.editor.service.create(template=request.template, title=request.title,
                                                    author=request.author))


@router.post("/projects/import")
async def import_project(request: Request, runtime: Runtime = RuntimeDep) -> dict:
    payload = await body_of(request)
    return await call(runtime.editor.service.import_archive(payload), timeout=60)


@router.get("/projects/{project_id}")
async def open_project(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.open(str(project_id)))


@router.put("/projects/{project_id}")
async def save_project(project_id: UUID, request: SaveRequest, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.save(str(project_id), request.revision, request.data))


@router.get("/projects/{project_id}/head")
async def project_head(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.head(str(project_id)))


@router.post("/projects/{project_id}/duplicate")
async def duplicate_project(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.duplicate(str(project_id)))


@router.get("/projects/{project_id}/export")
async def export_project(project_id: UUID, runtime: Runtime = RuntimeDep) -> Response:
    payload, filename = await call(runtime.editor.service.export_archive(str(project_id)), timeout=60)
    return Response(content=payload, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "private, no-store"})


# -- assets ----------------------------------------------------------------------------


@router.post("/projects/{project_id}/assets")
async def upload_asset(project_id: UUID, request: Request, name: str = "asset", category: str = "other",
                       runtime: Runtime = RuntimeDep) -> dict:
    payload = await body_of(request)
    return await call(runtime.editor.service.upload_asset(
        str(project_id), name=name[:200], category=category[:20],
        content_type=request.headers.get("content-type", ""), payload=payload), timeout=45)


@router.get("/projects/{project_id}/assets/{asset_id}")
async def read_asset(project_id: UUID, asset_id: str, runtime: Runtime = RuntimeDep) -> Response:
    found = await call(runtime.editor.service.read_asset(str(project_id), asset_id))
    if found is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    return media(*found)


# -- documents, proposals, history, activity ----------------------------------------------


@router.post("/projects/{project_id}/import-document")
async def import_document(project_id: UUID, request: DocumentImport, runtime: Runtime = RuntimeDep) -> dict:
    service = runtime.editor.service

    async def work():
        project, _ = await service.load(str(project_id))
        if request.role == "character":
            reading = import_character_doc(project, request.text, path=request.path, source_id=request.source_id,
                                           truth=request.truth or None)
        else:
            reading = import_script(project, request.text, path=request.path, source_id=request.source_id,
                                    chapter=request.chapter, replace_from_source=request.sync)
        verb = "Sync" if request.sync else "Import"
        what = ", ".join(filter(None, [f"{len(reading.scenes)} scenes" if reading.scenes else "",
                                       f"{len(reading.characters)} new characters" if reading.characters else ""]))
        await service.log(str(project_id), "Document importer", "knowledge_read", f"Read {request.path}")
        return await service.propose(
            str(project_id), actor="Document importer", source="sync" if request.sync else "import",
            ops=reading.ops, summary=f"{verb} {request.path}{': ' + what if what else ''}",
            references=[request.path], warnings=reading.warnings)

    return await call(work(), timeout=30)


@router.post("/projects/{project_id}/proposals")
async def create_proposal(project_id: UUID, request: ProposalRequest, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.propose(
        str(project_id), actor=request.actor or EDITOR_ACTOR, source=request.source,
        ops=[op.model_dump() for op in request.ops], summary=request.summary, references=request.references,
        warnings=request.warnings))


@router.get("/projects/{project_id}/proposals")
async def list_proposals(project_id: UUID, status: str | None = "pending", runtime: Runtime = RuntimeDep) -> dict:
    return {"proposals": await call(runtime.editor.service.proposals(str(project_id), status or None))}


@router.get("/projects/{project_id}/proposals/{proposal_id}")
async def get_proposal(project_id: UUID, proposal_id: str, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.proposal(str(project_id), proposal_id))


@router.post("/projects/{project_id}/proposals/{proposal_id}/apply")
async def apply_proposal(project_id: UUID, proposal_id: str, request: ApplyRequest,
                         runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.apply(str(project_id), proposal_id, request.revision, request.include))


@router.post("/projects/{project_id}/proposals/{proposal_id}/reject")
async def reject_proposal(project_id: UUID, proposal_id: str, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.reject(str(project_id), proposal_id))


@router.get("/projects/{project_id}/history")
async def history(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return {"history": await call(runtime.editor.service.history(str(project_id)))}


@router.get("/projects/{project_id}/history/{history_id}")
async def history_entry(project_id: UUID, history_id: str, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.history_entry(str(project_id), history_id))


@router.post("/projects/{project_id}/history/{history_id}/revert")
async def revert(project_id: UUID, history_id: str, request: RevertRequest, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.revert(str(project_id), history_id, request.revision,
                                                    force=request.force, latest_only=request.latest_only))


@router.get("/projects/{project_id}/activity")
async def activity(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return {"activity": await call(runtime.editor.service.activity(str(project_id)))}


@router.post("/projects/{project_id}/activity")
async def record_activity(project_id: UUID, request: ActivityRequest, runtime: Runtime = RuntimeDep) -> dict:
    service = runtime.editor.service

    async def work():
        await service.load(str(project_id))
        for entry in request.entries:
            await service.log(str(project_id), "Your browser", entry.action, entry.summary)
        return {"recorded": len(request.entries)}

    return await call(work())


@router.post("/projects/{project_id}/tools/{name}")
async def read_tool(project_id: UUID, name: str, request: ToolRequest, runtime: Runtime = RuntimeDep) -> dict:
    entry = TOOLS.get(name)
    if entry is None or entry.mutating:
        raise HTTPException(status_code=404, detail="No such read-only tool")

    async def work():
        project, _ = await runtime.editor.service.load(str(project_id))
        try:
            return entry.handler(ToolContext(project, project_id=str(project_id)), entry.args.model_validate(request.args))
        except ToolError:
            raise
        except ValueError as exc:
            raise ToolError(brief(exc) if hasattr(exc, "errors") else str(exc)) from exc

    return await call(work())


# -- the agent ---------------------------------------------------------------------------


@router.post("/projects/{project_id}/agent")
async def agent(project_id: UUID, request: AgentRequest, http_request: Request, runtime: Runtime = RuntimeDep) -> dict:
    try:
        return await propose(call(runtime.editor.agent.run(str(project_id), request),
                                  timeout=settings.GENERATION_TIMEOUT_S + 10), http_request)
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# -- builds ---------------------------------------------------------------------------------


@router.post("/projects/{project_id}/builds")
async def build(project_id: UUID, request: BuildRequest, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.builder.build(str(project_id), request), timeout=120)


@router.get("/builds/{build_id}")
async def published_build(build_id: str, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.builder.published(build_id))


@router.get("/builds/{build_id}/assets/{asset_id}")
async def build_asset(build_id: str, asset_id: str, runtime: Runtime = RuntimeDep) -> Response:
    found = await call(runtime.editor.builder.asset(build_id, asset_id))
    if found is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    return media(*found)


@router.get("/builds/{build_id}/download")
async def build_download(build_id: str, runtime: Runtime = RuntimeDep) -> Response:
    payload, filename = await call(runtime.editor.builder.download(build_id))
    return media(payload, "application/zip", download=filename)


# -- MCP ------------------------------------------------------------------------------------


def _mcp_allowed(request: Request) -> None:
    if not settings.EDITOR_MCP_ENABLED:
        raise HTTPException(status_code=404, detail="MCP is disabled on this server")
    origin = request.headers.get("origin")
    # Browsers send Origin; MCP clients do not. Refusing foreign pages stops a website
    # from driving a local editor through the visitor's browser (DNS rebinding).
    if origin and "*" not in settings.CORS_ORIGINS and origin not in settings.CORS_ORIGINS:
        raise HTTPException(status_code=403, detail="Origin not allowed")


@router.get("/projects/{project_id}/mcp-token")
async def mcp_token(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.mcp_token(str(project_id)))


@router.post("/projects/{project_id}/mcp-token")
async def issue_mcp_token(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.issue_mcp_token(str(project_id)))


@router.delete("/projects/{project_id}/mcp-token")
async def revoke_mcp_token(project_id: UUID, runtime: Runtime = RuntimeDep) -> dict:
    return await call(runtime.editor.service.revoke_mcp_token(str(project_id)))


async def _mcp_project(token: str, runtime: Runtime) -> str:
    try:
        return await asyncio.wait_for(runtime.editor.service.project_for_token(token), timeout=12)
    except EditorNotFound as exc:
        raise HTTPException(status_code=404, detail="Unknown or revoked MCP address") from exc


@router.post("/mcp/{token}")
async def mcp(token: str, request: Request, runtime: Runtime = RuntimeDep) -> Response:
    _mcp_allowed(request)
    project_id = await _mcp_project(token, runtime)
    try:
        message = json.loads(await body_of(request))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}},
                            status_code=400)
    session = request.headers.get("mcp-session-id")
    server = runtime.editor.mcp
    if isinstance(message, list):
        replies = []
        for item in message[:50]:
            reply, _ = await call(server.handle(project_id, item, session), timeout=30)
            if reply is not None:
                replies.append(reply)
        return JSONResponse(replies) if replies else Response(status_code=202)
    reply, new_session = await call(server.handle(project_id, message, session), timeout=30)
    if reply is None:
        return Response(status_code=202)
    return JSONResponse(reply, headers={"Mcp-Session-Id": new_session} if new_session else None)


@router.get("/mcp/{token}")
async def mcp_stream(token: str, request: Request, runtime: Runtime = RuntimeDep) -> Response:
    _mcp_allowed(request)
    await _mcp_project(token, runtime)
    # No server-initiated messages: the spec's answer is 405 to the SSE GET.
    return Response(status_code=405, headers={"Allow": "POST, DELETE"})


@router.delete("/mcp/{token}")
async def mcp_end(token: str, request: Request, runtime: Runtime = RuntimeDep) -> Response:
    _mcp_allowed(request)
    await _mcp_project(token, runtime)
    return Response(status_code=204)
