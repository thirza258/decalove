"""Editor projects: storage, assets, reviewed changes, history and the activity log.

Writes are compare-and-swap on a revision, as writing workspaces are. A browser saves
whole projects; agents change them only through tool calls (``tools``), which are either
applied (and recorded with before-images so they can be reverted) or kept as a
proposal until the author reviews it.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import uuid
import zipfile
from datetime import datetime, timezone

from pydantic import ValidationError

from app.assets.base import AssetStore
from app.editor import schema as S
from app.editor.repository import EditorRepository
from app.editor.schema import MAX_PROJECT_BYTES, Project, dump
from app.editor.script import project_script, slugify
from app.editor.templates import build_project
from app.editor.tools import (
    PlanOutcome,
    ToolError,
    brief,
    diff_projects,
    read_tool,
    restore,
    revert_changes,
    run_plan,
    summarize_diff,
)
from app.editor.validation import project_stats, validate_project
from app.models.writing_storage import is_image

MAX_IMAGE_BYTES = 8_000_000
MAX_AUDIO_BYTES = 10_000_000
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif",
              "audio/mpeg": "mp3", "audio/ogg": "ogg", "audio/wav": "wav"}
EDITOR_ACTOR = "You (editor)"


class EditorConflict(ValueError):
    def __init__(self, message: str, *, details: list[str] | None = None):
        super().__init__(message)
        self.details = details or []


class EditorNotFound(KeyError):
    pass


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def sniff(payload: bytes, content_type: str) -> bool:
    """Whether the bytes are what they claim to be. A declared type is only a hint."""
    if content_type.startswith("image/"):
        return is_image(payload, content_type)
    if content_type == "audio/ogg":
        return payload[:4] == b"OggS"
    if content_type == "audio/wav":  # RIFF is shared with WebP: the format tag decides.
        return payload[:4] == b"RIFF" and payload[8:12] == b"WAVE"
    if content_type == "audio/mpeg":
        return payload[:3] == b"ID3" or (len(payload) > 1 and payload[0] == 0xFF and payload[1] & 0xE0 == 0xE0)
    return False


def safe_name(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return re.sub(r"[\x00-\x1f]", "", name)[:200] or "asset"


class EditorService:
    def __init__(self, repository: EditorRepository, store: AssetStore) -> None:
        self.repo = repository
        self.store = store

    # -- projects -------------------------------------------------------------------

    def response(self, record: dict, project: Project, issues: list[dict], *, with_data: bool = True) -> dict:
        body = {
            "id": record["_id"], "revision": record["revision"], "stats": project_stats(project, issues),
            "issues": issues, "storage": self.repo.backend, "files": self.store.name,
            "updatedAt": record.get("updated_at", ""), "updatedBy": record.get("updated_by", ""),
        }
        if with_data:
            body["data"] = record["data"]
        return body

    async def load(self, project_id: str) -> tuple[Project, dict]:
        record = await self.repo.projects.get(project_id)
        if record is None:
            raise EditorNotFound("Project not found")
        return Project.model_validate(record["data"]), record

    async def issues(self, project_id: str, project: Project) -> list[dict]:
        return validate_project(project, stored_assets=await self.stored_assets(project_id))

    async def create(self, *, template: str = "blank", title: str = "", author: str = "",
                     project: Project | None = None) -> dict:
        project = project or build_project(template, title=title, author=author)
        project_id = str(uuid.uuid4())
        data = dump(project)
        record = {"_id": project_id, "revision": 0, "data": data, "created_at": stamp(),
                  "updated_at": stamp(), "updated_by": EDITOR_ACTOR}
        await self.repo.projects.insert_new(record)
        return self.response(record, project, await self.issues(project_id, project))

    async def open(self, project_id: str) -> dict:
        project, record = await self.load(project_id)
        return self.response(record, project, await self.issues(project_id, project))

    async def head(self, project_id: str) -> dict:
        record = await self.repo.projects.get(project_id)
        if record is None:
            raise EditorNotFound("Project not found")
        pending = await self.repo.proposals.count({"project_id": project_id, "status": "pending"})
        return {"revision": record["revision"], "updatedAt": record.get("updated_at", ""),
                "updatedBy": record.get("updated_by", ""), "pendingProposals": pending}

    def checked(self, data: dict) -> tuple[Project, dict]:
        try:
            project = Project.model_validate(data)
        except ValidationError as exc:
            raise ValueError(f"This project could not be saved: {brief(exc)}") from exc
        normalized = dump(project)
        if len(json.dumps(normalized, ensure_ascii=False)) > MAX_PROJECT_BYTES:
            raise ValueError("This project is over 6 MB of text. Split the story into two projects.")
        return project, normalized

    async def save(self, project_id: str, revision: int, data: dict) -> dict:
        project, normalized = self.checked(data)
        record = await self.repo.projects.swap(project_id, revision, {
            "data": normalized, "updated_at": stamp(), "updated_by": EDITOR_ACTOR})
        if record is None:
            current = await self.repo.projects.get(project_id)
            if current is None:
                raise EditorNotFound("Project not found")
            # A lost response is safe to retry when its exact content already committed.
            if current["data"] != normalized:
                raise EditorConflict("This project was changed elsewhere — by an agent or another tab. "
                                     "Load the latest version, or keep yours and save over it.")
            record = current
        return self.response(record, project, await self.issues(project_id, project), with_data=False)

    async def commit(self, project_id: str, revision: int, project: Project, *, actor: str) -> dict:
        project.meta.updatedAt = S.now()
        _, normalized = self.checked(dump(project))
        record = await self.repo.projects.swap(project_id, revision, {
            "data": normalized, "updated_at": stamp(), "updated_by": actor})
        if record is None:
            raise EditorConflict("The project changed while the change was being applied. Review it again.")
        return record

    async def duplicate(self, project_id: str) -> dict:
        project, _ = await self.load(project_id)
        project.meta.title = f"{project.meta.title} (copy)"[:120]
        project.meta.createdAt = project.meta.updatedAt = S.now()
        created = await self.create(project=project)
        for record in await self.repo.files.find({"project_id": project_id}, sort="created_at", limit=1000):
            await self.repo.files.put({**record, "_id": f"{created['id']}:{record['asset_id']}",
                                       "project_id": created["id"]})
        return await self.open(created["id"])

    # -- MCP access -----------------------------------------------------------------
    #
    # Agents get their own revocable token, never the project id: the id is the editor's
    # capability (save, apply, revert, settings), and an agent holding it could step past
    # the permission the author chose. A token reaches only the MCP endpoint.

    @staticmethod
    def token_hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    async def mcp_token(self, project_id: str) -> dict:
        if await self.repo.projects.get(project_id) is None:
            raise EditorNotFound("Project not found")
        record = await self.repo.tokens.get(project_id)
        return {"token": record["token"] if record else None, "created_at": record["created_at"] if record else None}

    async def issue_mcp_token(self, project_id: str) -> dict:
        """A new MCP address for the project. Any previous one stops working at once."""
        if await self.repo.projects.get(project_id) is None:
            raise EditorNotFound("Project not found")
        token = secrets.token_urlsafe(32)
        await self.repo.tokens.put({"_id": project_id, "project_id": project_id, "token": token,
                                    "token_hash": self.token_hash(token), "created_at": stamp()})
        await self.repo.sessions.delete({"project_id": project_id})
        await self.log(project_id, EDITOR_ACTOR, "mcp_token", "Created a new MCP address; the old one no longer works")
        return {"token": token, "created_at": stamp()}

    async def revoke_mcp_token(self, project_id: str) -> dict:
        if await self.repo.projects.get(project_id) is None:
            raise EditorNotFound("Project not found")
        await self.repo.tokens.delete({"project_id": project_id})
        await self.repo.sessions.delete({"project_id": project_id})
        await self.log(project_id, EDITOR_ACTOR, "mcp_token", "Revoked MCP access")
        return {"token": None, "created_at": None}

    async def project_for_token(self, token: str) -> str:
        if not token or len(token) > 200:
            raise EditorNotFound("Unknown MCP address")
        found = await self.repo.tokens.find({"token_hash": self.token_hash(token)}, sort="created_at", limit=1)
        if not found:
            raise EditorNotFound("Unknown MCP address")
        return found[0]["project_id"]

    # -- assets -----------------------------------------------------------------------

    async def stored_assets(self, project_id: str) -> set[str]:
        records = await self.repo.files.find({"project_id": project_id}, sort="created_at", limit=2000)
        return {record["asset_id"] for record in records}

    async def upload_asset(self, project_id: str, *, name: str, category: str, content_type: str,
                           payload: bytes) -> dict:
        if await self.repo.projects.get(project_id) is None:
            raise EditorNotFound("Project not found")
        content_type = content_type.split(";")[0].strip().lower()
        if content_type == "audio/mp3":
            content_type = "audio/mpeg"
        if content_type in ("audio/x-wav", "audio/wave"):
            content_type = "audio/wav"
        if content_type in ("video/ogg", "application/ogg"):  # how some browsers label .ogg
            content_type = "audio/ogg"
        if content_type not in EXTENSIONS:
            raise ValueError("Upload PNG, JPEG, WebP or GIF pictures, or MP3, OGG or WAV audio.")
        image = content_type.startswith("image/")
        limit = MAX_IMAGE_BYTES if image else MAX_AUDIO_BYTES
        if not payload or len(payload) > limit:
            raise ValueError(f"{'Pictures' if image else 'Audio files'} are up to {limit // 1_000_000} MB.")
        if not sniff(payload, content_type):
            raise ValueError(f"This file is not really {content_type}. Export it again and retry.")
        if category not in (S.IMAGE_CATEGORIES if image else S.AUDIO_CATEGORIES) and category != "other":
            category = "background" if image else "sound"
        digest = hashlib.sha256(payload).hexdigest()
        asset_id = f"a_{digest[:20]}"
        key = f"editor/assets/{digest}.{EXTENSIONS[content_type]}"
        record_id = f"{project_id}:{asset_id}"
        duplicate = await self.repo.files.get(record_id) is not None
        if not duplicate:
            if not await self.store.exists(key):
                await self.store.put(key, payload, content_type)
            await self.repo.files.put({"_id": record_id, "project_id": project_id, "asset_id": asset_id,
                                       "object_key": key, "content_type": content_type, "size": len(payload),
                                       "created_at": stamp()})
        asset = {"id": asset_id, "name": safe_name(name), "category": category, "contentType": content_type,
                 "size": len(payload), "tags": [], "notes": ""}
        return {"asset": asset, "duplicate": duplicate}

    async def read_asset(self, project_id: str, asset_id: str) -> tuple[bytes, str] | None:
        record = await self.repo.files.get(f"{project_id}:{asset_id}")
        if record is None:
            return None
        data, _ = await self.store.get(record["object_key"])
        return data, record["content_type"] if record["content_type"] in EXTENSIONS else "application/octet-stream"

    # -- activity ------------------------------------------------------------------------

    async def log(self, project_id: str, actor: str, action: str, summary: str, status: str = "ok") -> None:
        await self.repo.activity.put({"_id": uuid.uuid4().hex, "project_id": project_id, "created_at": stamp(),
                                      "actor": actor[:80], "action": action[:60], "summary": summary[:300],
                                      "status": status})

    async def activity(self, project_id: str, limit: int = 200) -> list[dict]:
        rows = await self.repo.activity.find({"project_id": project_id}, sort="created_at", limit=limit)
        return [{key: row[key] for key in ("created_at", "actor", "action", "summary", "status")} for row in rows]

    # -- reviewed changes -------------------------------------------------------------

    def preview(self, project: Project, ops: list[dict], project_id: str = "") -> tuple[PlanOutcome, dict]:
        outcome = run_plan(project, ops, project_id=project_id)
        diff = diff_projects(project, outcome.project)
        issues = validate_project(outcome.project)
        return outcome, {
            "lines": summarize_diff(diff), "diff": diff, "results": [r.as_dict() for r in outcome.results],
            "applicable": outcome.applied, "issues": issues, "stats": project_stats(outcome.project, issues),
        }

    def proposal_view(self, record: dict, preview: dict | None = None, after: Project | None = None) -> dict:
        view = {key: record.get(key) for key in (
            "_id", "status", "actor", "source", "instruction", "summary", "steps", "references", "warnings",
            "created_at", "updated_at", "history_id", "provider")}
        view["id"] = view.pop("_id")
        view["ops"] = record["ops"]
        if preview is not None:
            view.update(preview)
        if after is not None:
            view["after"] = dump(after)
        return view

    async def propose(self, project_id: str, *, actor: str, source: str, ops: list[dict], summary: str = "",
                      instruction: str = "", steps: list[str] | None = None, references: list[str] | None = None,
                      warnings: list[str] | None = None, session: str | None = None, provider: str = "") -> dict:
        project, record = await self.load(project_id)
        if not ops:
            raise ValueError("There is nothing to change.")
        outcome, preview = self.preview(project, ops, project_id)
        if outcome.applied == 0:
            reasons = "; ".join(sorted({r.error for r in outcome.results if r.error}))[:500]
            raise ValueError(f"None of the proposed changes can be applied: {reasons}")
        proposal = {
            "_id": uuid.uuid4().hex[:16], "project_id": project_id, "status": "pending", "actor": actor,
            "source": source, "session": session, "instruction": instruction[:4000],
            "summary": summary[:2000] or "; ".join(preview["lines"][:3]), "steps": (steps or [])[:30],
            "ops": ops, "references": (references or [])[:50], "warnings": (warnings or [])[:50],
            "created_at": stamp(), "updated_at": stamp(), "base_revision": record["revision"],
            "history_id": None, "provider": provider,
        }
        await self.repo.proposals.put(proposal)
        await self.log(project_id, actor, "propose", f"Proposed {len(ops)} change(s): {proposal['summary']}",
                       "proposed")
        return self.proposal_view(proposal, preview, outcome.project)

    async def append_to_session(self, project_id: str, *, session: str, actor: str, op: dict) -> tuple[dict, dict]:
        """An MCP call made in Suggest mode: added to that client's open proposal."""
        project, record = await self.load(project_id)
        found = await self.repo.proposals.find({"project_id": project_id, "session": session, "status": "pending"},
                                               sort="created_at", limit=1)
        proposal = found[0] if found else {
            "_id": uuid.uuid4().hex[:16], "project_id": project_id, "status": "pending", "actor": actor,
            "source": "mcp", "session": session, "instruction": "", "summary": "", "steps": [], "ops": [],
            "references": [], "warnings": [], "created_at": stamp(), "base_revision": record["revision"],
            "history_id": None, "provider": "",
        }
        ops = proposal["ops"] + [op]
        outcome, preview = self.preview(project, ops, project_id)
        last = outcome.results[-1]
        if not last.ok:
            return proposal, {"ok": False, "error": last.error}
        proposal.update(ops=ops, updated_at=stamp(), summary="; ".join(preview["lines"][:4]))
        await self.repo.proposals.put(proposal)
        return proposal, {"ok": True, "result": last.result, "lines": preview["lines"],
                          "issues": [i for i in preview["issues"] if i["severity"] == "error"][:10]}

    async def session_view(self, project_id: str, session: str | None) -> Project:
        """The project as a Suggest-mode client sees it: with its own pending calls applied."""
        project, _ = await self.load(project_id)
        if not session:
            return project
        found = await self.repo.proposals.find({"project_id": project_id, "session": session, "status": "pending"},
                                               sort="created_at", limit=1)
        if not found or not found[0]["ops"]:
            return project
        return run_plan(project, found[0]["ops"], project_id=project_id).project

    async def proposals(self, project_id: str, status: str | None = "pending") -> list[dict]:
        match = {"project_id": project_id}
        if status:
            match["status"] = status
        rows = await self.repo.proposals.find(match, sort="created_at", limit=50)
        return [self.proposal_view(row) for row in rows]

    async def proposal(self, project_id: str, proposal_id: str) -> dict:
        record = await self.repo.proposals.get(proposal_id)
        if record is None or record["project_id"] != project_id:
            raise EditorNotFound("Proposal not found")
        project, _ = await self.load(project_id)
        if record["status"] != "pending":
            return self.proposal_view(record)
        outcome, preview = self.preview(project, record["ops"], project_id)
        return self.proposal_view(record, preview, outcome.project)

    async def apply(self, project_id: str, proposal_id: str, revision: int, include: list[int] | None) -> dict:
        record = await self.repo.proposals.get(proposal_id)
        if record is None or record["project_id"] != project_id:
            raise EditorNotFound("Proposal not found")
        if record["status"] != "pending":
            raise EditorConflict(f"This change was already {record['status']}.")
        project, current = await self.load(project_id)
        if current["revision"] != revision:
            raise EditorConflict("The project changed after you reviewed this. Review the changes again.")
        ops = [op for index, op in enumerate(record["ops"]) if include is None or index in include]
        if not ops:
            raise ValueError("Select at least one change to apply.")
        outcome = run_plan(project, ops, project_id=project_id)
        if outcome.applied == 0:
            raise ValueError("None of the selected changes can be applied any more.")
        saved = await self.commit(project_id, revision, outcome.project, actor=record["actor"])
        entry = await self.record_history(project_id, actor=record["actor"], source=record["source"],
                                          summary=record["summary"], ops=ops, references=record["references"],
                                          before_project=project, outcome=outcome, revision=saved["revision"],
                                          proposal_id=proposal_id)
        await self.repo.proposals.update(proposal_id, {"status": "applied", "updated_at": stamp(),
                                                       "history_id": entry["id"]})
        for result in outcome.results:
            await self.log(project_id, record["actor"], result.tool,
                           result.error or _result_text(result.result), "ok" if result.ok else "error")
        issues = await self.issues(project_id, outcome.project)
        await self.log(project_id, "DecaLove", "project_validate",
                       f"Validation complete: {sum(i['severity'] == 'error' for i in issues)} errors, "
                       f"{sum(i['severity'] == 'warning' for i in issues)} warnings")
        return {**self.response(saved, outcome.project, issues), "history": entry,
                "results": [r.as_dict() for r in outcome.results]}

    async def reject(self, project_id: str, proposal_id: str) -> dict:
        record = await self.repo.proposals.get(proposal_id)
        if record is None or record["project_id"] != project_id:
            raise EditorNotFound("Proposal not found")
        if record["status"] == "pending":
            await self.repo.proposals.update(proposal_id, {"status": "rejected", "updated_at": stamp()})
            await self.log(project_id, EDITOR_ACTOR, "reject", f"Declined: {record['summary'][:200]}")
        return {"id": proposal_id, "status": "rejected" if record["status"] == "pending" else record["status"]}

    async def apply_now(self, project_id: str, *, actor: str, op: dict) -> dict:
        """An MCP call made with Edit permission: applied at once and recorded."""
        for _ in range(3):  # a concurrent save moves the revision: re-read and re-apply
            project, current = await self.load(project_id)
            outcome = run_plan(project, [op], project_id=project_id)
            result = outcome.results[0]
            if not result.ok:
                return {"ok": False, "error": result.error}
            try:
                saved = await self.commit(project_id, current["revision"], outcome.project, actor=actor)
            except EditorConflict:
                continue
            diff = diff_projects(project, outcome.project)
            entry = await self.record_history(project_id, actor=actor, source="mcp",
                                              summary="; ".join(summarize_diff(diff)[:3]) or op["tool"], ops=[op],
                                              references=[], before_project=project, outcome=outcome,
                                              revision=saved["revision"])
            return {"ok": True, "result": result.result, "history_id": entry["id"], "revision": saved["revision"]}
        raise EditorConflict("The project keeps changing; try the call again.")

    # -- history ------------------------------------------------------------------------

    async def record_history(self, project_id: str, *, actor: str, source: str, summary: str, ops: list[dict],
                             references: list[str], before_project: Project, outcome: PlanOutcome, revision: int,
                             proposal_id: str | None = None, reverts: str | None = None) -> dict:
        seq = await self.repo.history.count({"project_id": project_id}) + 1
        diff = diff_projects(before_project, outcome.project)
        entry = {
            "_id": uuid.uuid4().hex[:16], "project_id": project_id, "seq": seq, "actor": actor, "source": source,
            "summary": summary[:2000], "lines": summarize_diff(diff), "ops": ops, "references": references,
            "before": outcome.before, "after": outcome.after, "created_at": stamp(), "revision": revision,
            "reverted": False, "proposal_id": proposal_id, "reverts": reverts,
        }
        await self.repo.history.put(entry)
        return self.history_view(entry)

    def history_view(self, entry: dict) -> dict:
        view = {key: entry.get(key) for key in ("seq", "actor", "source", "summary", "lines", "references",
                                                "created_at", "revision", "reverted", "proposal_id", "reverts")}
        view["id"] = entry["_id"]
        view["operations"] = len(entry.get("ops", []))
        view["touched"] = list(entry.get("before", {}))
        return view

    async def history(self, project_id: str) -> list[dict]:
        rows = await self.repo.history.find({"project_id": project_id}, sort="created_at", limit=100)
        return [self.history_view(row) for row in rows]

    async def history_entry(self, project_id: str, history_id: str) -> dict:
        entry = await self.repo.history.get(history_id)
        if entry is None or entry["project_id"] != project_id:
            raise EditorNotFound("Change not found")
        project, _ = await self.load(project_id)
        before, after = project.model_copy(deep=True), project.model_copy(deep=True)
        for key, image in entry["before"].items():
            restore(before, key, image)
        for key, image in entry["after"].items():
            restore(after, key, image)
        diff = diff_projects(before, after)
        return {**self.history_view(entry), "diff": diff, "ops": entry["ops"]}

    async def revert(self, project_id: str, history_id: str, revision: int, *, force: bool = False,
                     latest_only: bool = False) -> dict:
        entry = await self.repo.history.get(history_id)
        if entry is None or entry["project_id"] != project_id:
            raise EditorNotFound("Change not found")
        if entry["reverted"]:
            raise EditorConflict("This change was already reverted.")
        if latest_only:
            newest = await self.repo.history.find({"project_id": project_id, "reverted": False},
                                                  sort="created_at", limit=1)
            if newest and newest[0]["_id"] != history_id:
                raise EditorConflict("Undo works on the most recent AI change. Use Revert for older ones.")
        project, current = await self.load(project_id)
        if current["revision"] != revision:
            raise EditorConflict("The project has unsaved or newer changes. Save, then try again.")
        reverted, conflicts = revert_changes(project, entry["before"], entry["after"], force=force)
        if conflicts and not force:
            raise EditorConflict("Parts of this change were edited afterwards. Reverting will discard those edits.",
                                 details=conflicts)
        outcome = PlanOutcome(reverted, [], dict(entry["after"]), dict(entry["before"]))
        saved = await self.commit(project_id, revision, reverted, actor=EDITOR_ACTOR)
        record = await self.record_history(project_id, actor=EDITOR_ACTOR, source="revert",
                                           summary=f"Reverted change #{entry['seq']}: {entry['summary']}"[:2000],
                                           ops=[], references=[], before_project=project, outcome=outcome,
                                           revision=saved["revision"], reverts=history_id)
        await self.repo.history.update(history_id, {"reverted": True})
        await self.log(project_id, EDITOR_ACTOR, "revert", f"Reverted change #{entry['seq']}")
        issues = await self.issues(project_id, reverted)
        return {**self.response(saved, reverted, issues), "history": record}

    # -- export and import --------------------------------------------------------------

    async def export_archive(self, project_id: str) -> tuple[bytes, str]:
        """The project as a folder people can read, diff and merge (PRD §26)."""
        project, _ = await self.load(project_id)
        root = slugify(project.meta.title, "project")
        data = dump(project)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            def write(path: str, value) -> None:
                text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"
                archive.writestr(f"{root}/{path}", text)

            write("project.json", {key: data[key] for key in ("format", "version", "kind", "meta")}
                  | {"sceneOrder": [scene["id"] for scene in data["scenes"]]})
            write("settings.json", data["settings"])
            write("variables.json", data["variables"])
            write("knowledge.json", data["knowledge"])
            for scene in data["scenes"]:
                write(f"scenes/{scene['id']}.json", scene)
            for character in data["characters"]:
                write(f"characters/{character['id']}.json", character)
            for template in data["templates"]:
                write(f"templates/{template['id']}.json", template)
            write("routes/routes.json", read_tool(project, "story_graph", {}))
            write("assets/manifest.json", data["assets"])
            write("story.dlv", project_script(project))
            write("README.md", f"# {project.meta.title}\n\nA DecaLove project. Import this folder (zipped) in the "
                               "DecaLove Game Editor. `story.dlv` is the whole story as DecaLove Script; "
                               "`routes/routes.json` is generated and read-only.\n")
            for asset in project.assets:
                found = await self.read_asset(project_id, asset.id)
                if found is not None:
                    name = safe_name(asset.name).rsplit(".", 1)[0]
                    archive.writestr(f"{root}/assets/{asset.category}/{asset.id}-{slugify(name, 'asset')}."
                                     f"{EXTENSIONS[asset.contentType]}", found[0])
        return buffer.getvalue(), f"{root}.zip"

    async def import_archive(self, payload: bytes) -> dict:
        warnings: list[str] = []
        if payload[:2] != b"PK":
            try:
                data = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Choose a DecaLove project (.zip or .json).") from exc
            project, _ = self.checked(data.get("project", data) if isinstance(data, dict) else {})
            created = await self.create(project=project)
            return {**created, "warnings": ["Pictures and audio are not inside a .json export; upload them again."]
                    if project.assets else []}
        try:
            archive = zipfile.ZipFile(io.BytesIO(payload))
        except zipfile.BadZipFile as exc:
            raise ValueError("This .zip file is damaged.") from exc
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > 3000 or sum(info.file_size for info in infos) > 200_000_000:
            raise ValueError("This archive is too large to import.")
        files = {info.filename: info for info in infos}
        manifest = next((name for name in files if name.endswith("project.json")), None)
        if manifest is None:
            raise ValueError("This .zip is not a DecaLove project: project.json is missing.")
        root = manifest[: -len("project.json")]

        def read(path: str, default=None):
            info = files.get(root + path)
            return json.loads(archive.read(info).decode("utf-8")) if info else default

        head = read("project.json")
        scenes = {name: read(name[len(root):]) for name in files if name.startswith(root + "scenes/")}
        by_id = {scene["id"]: scene for scene in scenes.values() if isinstance(scene, dict) and "id" in scene}
        order = head.get("sceneOrder") or list(by_id)
        data = {
            **{key: head[key] for key in ("format", "version", "kind", "meta") if key in head},
            "settings": read("settings.json", {}), "variables": read("variables.json", []),
            "knowledge": read("knowledge.json", {}),
            "scenes": [by_id[i] for i in order if i in by_id] + [s for i, s in by_id.items() if i not in order],
            "characters": [read(name[len(root):]) for name in files if name.startswith(root + "characters/")],
            "templates": [read(name[len(root):]) for name in files if name.startswith(root + "templates/")],
            "assets": [],
        }
        assets = read("assets/manifest.json", [])
        project, _ = self.checked(data)
        created = await self.create(project=project)
        project_id = created["id"]
        kept = []
        for asset in assets if isinstance(assets, list) else []:
            entry = next((name for name in files if name.startswith(f"{root}assets/") and
                          name.rsplit("/", 1)[-1].startswith(f"{asset.get('id')}-")), None)
            if entry is None:
                warnings.append(f"{asset.get('name', 'An asset')} was not in the archive.")
                continue
            try:
                uploaded = await self.upload_asset(project_id, name=asset.get("name", "asset"),
                                                   category=asset.get("category", "other"),
                                                   content_type=asset.get("contentType", ""),
                                                   payload=archive.read(files[entry]))
            except ValueError as exc:
                warnings.append(f"{asset.get('name', 'An asset')}: {exc}")
                continue
            if uploaded["asset"]["id"] != asset.get("id"):
                warnings.append(f"{asset.get('name', 'An asset')} did not match its fingerprint and was skipped.")
                continue
            kept.append({**uploaded["asset"], "tags": asset.get("tags", [])[:20], "notes": asset.get("notes", "")})
        if kept:
            project.assets = [S.Asset.model_validate(asset) for asset in kept]
            record = await self.repo.projects.get(project_id)
            saved = await self.commit(project_id, record["revision"], project, actor=EDITOR_ACTOR)
            created = self.response(saved, project, await self.issues(project_id, project))
        return {**created, "warnings": warnings}


def _result_text(result: dict) -> str:
    if result.get("scenes") and not result.get("summary"):
        return f"Scenes: {', '.join(result['scenes'])}"[:200]
    parts = [f"{key}={value}" for key, value in result.items() if isinstance(value, (str, int)) and key != "summary"]
    return result.get("summary") or ", ".join(parts)[:200] or "done"


__all__ = ["EditorService", "EditorConflict", "EditorNotFound", "ToolError", "sniff"]
