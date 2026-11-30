"""The DecaLove MCP server: the project's tools for agents, over Streamable HTTP.

One endpoint per project (``/api/v1/editor/mcp/<token>``). The token is created, rotated
and revoked by the author in the editor; it is not the project id, so it opens the MCP
tools and nothing else. What a client may *do* is the author's choice, made in the editor
and never by an agent:

* **read**    - read tools only
* **suggest** - (default) changes become one proposal per session, which the author
                reviews, edits and applies in the editor; reads see the proposal applied
* **edit**    - content changes apply at once, each recorded and revertible
* **full**    - edit, plus project settings (title, start scene)

Implemented without an SDK: JSON-RPC 2.0 over POST, answered with ``application/json``.
Tool failures are results with ``isError`` so the agent can read and correct them;
protocol failures are JSON-RPC errors.
"""

from __future__ import annotations

import json
import uuid

from app.editor.schema import Project, character_label, scene_label
from app.editor.script import project_script
from app.editor.service import EditorConflict, EditorNotFound, EditorService, stamp
from app.editor.tools import EVENT_GUIDE, TOOLS, ToolContext, ToolError, brief, tool_schema
from app.editor.validation import project_stats, validate_project

from pydantic import ValidationError

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "decalove-editor", "title": "DecaLove Game Editor", "version": "1.0.0"}

SCRIPT_GUIDE = """DecaLove Script (project_import_script reads it; project_get_script writes it):
# Chapter title                     ## Scene name {#optional_id}
[bg school_gate fade]  [show Alice happy left]  [hide Alice]  [music theme] [music stop]  [sound bell]  [wait 1.5]
Alice (happy): A line of dialogue.  Plain lines are narration.  > Forces narration.
? Choice prompt
* Option text -> Target Scene [if affection >= 5] {affection += 2, has_key = true}
[set affection += 1]  [toggle has_key]  [if affection >= 3 and has_key -> Scene A | Scene B]
[jump Scene]  [call Scene]  [return]  [ending good: Title]  @next Scene (where the scene goes when it ends)
New speakers become characters and new variables are created with an inferred type."""

GUIDE = f"""# Authoring a DecaLove visual novel

A project is scenes (ordered events), characters (with named expressions and sprites),
variables (boolean, integer, float, string, enum) and assets (uploaded pictures and audio,
which agents can find and tag but not upload). The author owns the story: ground changes
in what the project and the author's documents already establish.

Work like this:
1. project_get_info, then scene_list / scene_get / project_get_script to read.
2. Write new scenes with project_import_script (DecaLove Script), or make targeted
   changes with the scene_, dialogue_, event_, choice_, character_ and variable_ tools.
3. project_validate, and fix what you broke. project_preview reads the story back.

Ids are shown by the read tools; names work almost everywhere an id does. A choice
option or condition branch without a target continues the scene. Assets are matched by
name; when nothing matches, the event keeps your description so the author can pick one.

{EVENT_GUIDE}

{SCRIPT_GUIDE}
"""


def _summary(project: Project) -> str:
    issues = validate_project(project)
    stats = project_stats(project, issues)
    lines = [f"# {project.meta.title}", "", project.meta.description, "",
             f"{stats['scenes']} scenes, {stats['characters']} characters, {stats['dialogueLines']} lines, "
             f"{stats['choices']} choices, {stats['endings']} endings; {stats['completion']}% complete.", "",
             "## Scenes"]
    for scene in project.scenes:
        marker = " (start)" if scene.id == project.settings.startSceneId else ""
        lines.append(f"- {scene.id}: {scene_label(scene)}{marker} [{scene.chapter or 'no chapter'}]")
    lines += ["", "## Characters"] + [f"- {c.id}: {character_label(c)}" for c in project.characters]
    lines += ["", "## Variables"] + [f"- {v.id}: {v.name} ({v.type}, starts {v.initial!r})" for v in project.variables]
    if issues:
        lines += ["", "## Problems"] + [f"- [{i['severity']}] {i['message']}" for i in issues[:40]]
    return "\n".join(lines)


RESOURCES = [
    {"uri": "decalove://guide", "name": "guide", "title": "Authoring guide",
     "description": "How DecaLove projects, events and DecaLove Script work.", "mimeType": "text/markdown"},
    {"uri": "decalove://project/summary", "name": "summary", "title": "Project summary",
     "description": "Scenes, cast, variables and current problems.", "mimeType": "text/markdown"},
    {"uri": "decalove://project/script", "name": "script", "title": "Story as DecaLove Script",
     "description": "Every scene, written out.", "mimeType": "text/plain"},
]


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def _ok(message_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def _text_result(payload: dict, *, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=1)}],
            "structuredContent": payload, "isError": error}


class McpServer:
    def __init__(self, service: EditorService) -> None:
        self.service = service

    async def session(self, project_id: str, session_id: str | None) -> dict:
        if session_id:
            record = await self.service.repo.sessions.get(session_id)
            if record is not None and record["project_id"] == project_id:
                return record
        return {"_id": session_id or "anonymous", "project_id": project_id, "client": "MCP client"}

    async def handle(self, project_id: str, message, session_id: str | None) -> tuple[dict | None, str | None]:
        """Returns (response, session id to announce). Notifications have no response."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return {"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None,
                    "error": {"code": -32600, "message": "Invalid JSON-RPC request"}}, None
        method, params, message_id = message["method"], message.get("params") or {}, message.get("id")
        if "id" not in message:  # a notification, e.g. notifications/initialized
            return None, None
        try:
            if method == "initialize":
                return await self.initialize(project_id, message_id, params)
            if method == "ping":
                return _ok(message_id, {}), None
            session = await self.session(project_id, session_id)
            if method == "tools/list":
                project, _ = await self.service.load(project_id)
                read_only = project.settings.agentPermission == "read"
                tools = []
                for entry in TOOLS.values():
                    if read_only and entry.mutating:
                        continue
                    tools.append({"name": entry.name, "description": entry.description,
                                  "inputSchema": tool_schema(entry),
                                  "annotations": {"readOnlyHint": not entry.mutating,
                                                  "destructiveHint": entry.destructive,
                                                  "openWorldHint": False}})
                return _ok(message_id, {"tools": tools}), None
            if method == "tools/call":
                return _ok(message_id, await self.call(project_id, session, params)), None
            if method == "resources/list":
                return _ok(message_id, {"resources": RESOURCES}), None
            if method == "resources/templates/list":
                return _ok(message_id, {"resourceTemplates": []}), None
            if method == "resources/read":
                return _ok(message_id, await self.read_resource(project_id, session, params)), None
            if method == "prompts/list":
                return _ok(message_id, {"prompts": []}), None
            raise RpcError(-32601, f"Method not found: {method}")
        except RpcError as exc:
            return {"jsonrpc": "2.0", "id": message_id, "error": {"code": exc.code, "message": str(exc)}}, None
        except EditorNotFound:
            return {"jsonrpc": "2.0", "id": message_id, "error": {"code": -32002, "message": "Project not found"}}, None

    async def initialize(self, project_id: str, message_id, params: dict) -> tuple[dict, str]:
        project, _ = await self.service.load(project_id)
        requested = params.get("protocolVersion")
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[1]
        client = params.get("clientInfo") or {}
        name = str(client.get("title") or client.get("name") or "MCP client")[:60]
        session_id = uuid.uuid4().hex
        await self.service.repo.sessions.put({"_id": session_id, "project_id": project_id, "client": name,
                                              "version": str(client.get("version", ""))[:40], "protocol": version,
                                              "created_at": stamp()})
        await self.service.log(project_id, f"{name} (MCP)", "connect", f"Connected with {project.settings.agentPermission} permission")
        permission = project.settings.agentPermission
        instructions = (
            f"You are connected to the DecaLove project “{project.meta.title}” with {permission} permission. "
            + {"read": "You can read but not change it.",
               "suggest": "Your changes are collected as a proposal the author reviews and applies in the editor; "
                          "reads show your pending changes applied.",
               "edit": "Content changes apply immediately and are recorded so the author can revert them.",
               "full": "Changes apply immediately, including project settings."}[permission]
            + " Read the decalove://guide resource first."
        )
        return _ok(message_id, {"protocolVersion": version,
                                "capabilities": {"tools": {"listChanged": False},
                                                 "resources": {"listChanged": False, "subscribe": False}},
                                "serverInfo": SERVER_INFO, "instructions": instructions}), session_id

    async def read_resource(self, project_id: str, session: dict, params: dict) -> dict:
        uri = params.get("uri")
        if uri == "decalove://guide":
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": GUIDE}]}
        project = await self.service.session_view(project_id, session["_id"])
        if uri == "decalove://project/summary":
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": _summary(project)}]}
        if uri == "decalove://project/script":
            return {"contents": [{"uri": uri, "mimeType": "text/plain", "text": project_script(project)}]}
        raise RpcError(-32002, f"Resource not found: {uri}")

    async def call(self, project_id: str, session: dict, params: dict) -> dict:
        name = params.get("name")
        arguments = params.get("arguments") or {}
        entry = TOOLS.get(name if isinstance(name, str) else "")
        if entry is None:
            raise RpcError(-32602, f"Unknown tool: {name}")
        if not isinstance(arguments, dict):
            return _text_result({"error": "Arguments must be an object."}, error=True)
        actor = f"{session.get('client', 'MCP client')} (MCP)"
        project, _ = await self.service.load(project_id)
        permission = project.settings.agentPermission

        if not entry.mutating:
            view = await self.service.session_view(project_id, session["_id"]) if permission == "suggest" else project
            try:
                result = entry.handler(ToolContext(view, project_id=project_id), entry.args.model_validate(arguments))
            except ValidationError as exc:
                return _text_result({"error": f"Invalid arguments: {brief(exc)}"}, error=True)
            except ToolError as exc:
                return _text_result({"error": str(exc)}, error=True)
            if view is not project:
                result = {**result, "draft": "Includes your pending, unreviewed changes."}
            await self.service.log(project_id, actor, name, _describe_read(name, arguments))
            return _text_result(result)

        if permission == "read":
            await self.service.log(project_id, actor, name, "Refused: the project is read-only for agents", "error")
            return _text_result({"error": "This project lets agents read only. The author can allow suggestions "
                                          "in the editor under MCP & Knowledge."}, error=True)
        op = {"tool": name, "args": arguments}
        direct = permission == "full" or (permission == "edit" and entry.level == "edit")
        try:
            if direct:
                outcome = await self.service.apply_now(project_id, actor=actor, op=op)
            else:
                proposal, outcome = await self.service.append_to_session(project_id, session=session["_id"],
                                                                         actor=actor, op=op)
        except (EditorConflict, ValueError) as exc:
            await self.service.log(project_id, actor, name, str(exc), "error")
            return _text_result({"error": str(exc)}, error=True)
        if not outcome["ok"]:
            await self.service.log(project_id, actor, name, outcome["error"], "error")
            return _text_result({"error": outcome["error"]}, error=True)
        if direct:
            await self.service.log(project_id, actor, name, _describe_change(outcome["result"]))
            return _text_result({"status": "applied", "result": outcome["result"],
                                 "history_id": outcome["history_id"]})
        await self.service.log(project_id, actor, name, _describe_change(outcome["result"]), "proposed")
        return _text_result({"status": "proposed", "proposal_id": proposal["_id"], "result": outcome["result"],
                             "pending_changes": outcome["lines"], "new_errors": outcome["issues"],
                             "note": "Awaiting the author's review in the DecaLove editor."})


def _describe_read(name: str, arguments: dict) -> str:
    detail = next((str(arguments[key]) for key in ("query", "scene_id", "character_id", "category")
                   if arguments.get(key)), "")
    return f"{name.replace('_', ' ')}{': ' + detail[:80] if detail else ''}"


def _describe_change(result: dict) -> str:
    if result.get("summary"):
        return str(result["summary"])[:200]
    if result.get("scenes"):
        return f"Scenes: {', '.join(result['scenes'])}"[:200]
    return ", ".join(f"{key}={value}" for key, value in result.items()
                     if isinstance(value, (str, int)))[:200] or "done"
