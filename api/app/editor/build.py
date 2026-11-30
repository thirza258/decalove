"""Build: validate, resolve assets, package, and publish a playable game.

Two targets, the platforms DecaLove already plays on:

* ``web``   - a frozen release published by this deployment and played in the browser
              at ``#/game?build=<id>``. The link exposes the build, never the project.
* ``renpy`` - a ``game/`` folder for the Ren'Py launcher, which builds desktop, mobile
              and web distributions.

A release never contains writer notes, connected-document metadata or templates, and an
optimised one carries only the assets the story uses.
"""

from __future__ import annotations

import io
import uuid
import zipfile
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.editor.renpy import export_renpy
from app.editor.schema import Project, dump
from app.editor.script import slugify
from app.editor.service import EditorNotFound, EditorService, stamp
from app.editor.validation import validate_project


class BuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: Literal["web", "renpy"] = "web"
    configuration: Literal["release", "debug"] = "release"
    optimize_assets: bool = True
    validate_story: bool = True
    include_debug: bool = False


def used_assets(project: Project) -> set[str]:
    used = {project.meta.coverAssetId} if project.meta.coverAssetId else set()
    for character in project.characters:
        used |= {e.assetId for e in character.expressions if e.assetId}
    for scene in project.scenes:
        for event in scene.events:
            for key in ("assetId", "voiceAssetId"):
                value = getattr(event, key, None)
                if value:
                    used.add(value)
    return used


def release(project: Project, keep: set[str]) -> dict:
    """The player-facing copy: no notes, sources, knowledge or templates."""
    data = dump(project)
    data["knowledge"] = {"sources": []}
    data["templates"] = []
    data["assets"] = [{**asset, "notes": ""} for asset in data["assets"] if asset["id"] in keep]
    for character in data["characters"]:
        character.update(notes="", source=None)
    for scene in data["scenes"]:
        scene.update(notes="", source=None)
        for event in scene["events"]:
            event["note"] = ""
            for option in event.get("options", []):
                option["note"] = ""
    return data


class Builder:
    def __init__(self, service: EditorService) -> None:
        self.service = service

    async def build(self, project_id: str, request: BuildRequest) -> dict:
        project, _ = await self.service.load(project_id)
        stored = await self.service.stored_assets(project_id)
        issues = validate_project(project, stored_assets=stored)
        errors = [issue for issue in issues if issue["severity"] == "error"]
        warnings = [issue for issue in issues if issue["severity"] == "warning"]
        steps = [{"name": "Validate", "ok": not (errors and request.validate_story),
                  "detail": f"{len(errors)} errors, {len(warnings)} warnings"
                            + ("" if request.validate_story else " (not enforced)")}]
        if errors and request.validate_story:
            return {"ok": False, "steps": steps, "issues": errors}

        keep = used_assets(project) if request.optimize_assets else {asset.id for asset in project.assets}
        keep &= {asset.id for asset in project.assets}
        files: dict[str, bytes] = {}
        missing = []
        for asset_id in sorted(keep):
            found = await self.service.read_asset(project_id, asset_id)
            if found is None:
                missing.append(asset_id)
            else:
                files[asset_id] = found[0]
        skipped = len(project.assets) - len(keep)
        steps.append({"name": "Resolve assets", "ok": True,
                      "detail": f"{len(files)} included" + (f", {skipped} unused left out" if skipped else "")
                                + (f", {len(missing)} missing" if missing else "")})

        build_id = uuid.uuid4().hex
        debug = request.configuration == "debug" or request.include_debug
        record = {"_id": build_id, "project_id": project_id, "target": request.target, "created_at": stamp(),
                  "title": project.meta.title, "version": project.meta.version, "debug": debug,
                  "assets": sorted(files)}
        if request.target == "web":
            snapshot = release(project, set(files))
            record["snapshot"] = snapshot
            steps.append({"name": "Package", "ok": True, "detail": f"{len(project.scenes)} scenes"})
            result = {"url": f"#/game?build={build_id}"}
        else:
            packaged = export_renpy(Project.model_validate(release(project, set(files))), files, debug=debug)
            buffer = io.BytesIO()
            root = slugify(project.meta.title, "decalove_game")
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for path, payload in sorted(packaged.items()):
                    archive.writestr(f"{root}/{path}", payload)
            key = f"editor/builds/{build_id}.zip"
            await self.service.store.put(key, buffer.getvalue(), "application/zip")
            record["object_key"] = key
            record["filename"] = f"{root}-{slugify(project.meta.version, 'v')}-renpy.zip"
            steps.append({"name": "Package", "ok": True, "detail": f"{len(packaged)} files"})
            result = {"download": f"/editor/builds/{build_id}/download", "filename": record["filename"]}
        await self.service.repo.builds.put(record)
        steps.append({"name": "Build", "ok": True, "detail": f"{request.target} {request.configuration}"})
        await self.service.log(project_id, "DecaLove", "build",
                               f"Built {request.target} ({request.configuration}) {project.meta.version}")
        return {"ok": True, "id": build_id, "target": request.target, "steps": steps,
                "warnings": [w["message"] for w in warnings[:20]], **result}

    async def record(self, build_id: str) -> dict:
        record = await self.service.repo.builds.get(build_id)
        if record is None:
            raise EditorNotFound("Build not found")
        return record

    async def published(self, build_id: str) -> dict:
        record = await self.record(build_id)
        if record["target"] != "web":
            raise EditorNotFound("Build not found")
        return {"id": build_id, "title": record["title"], "version": record["version"], "debug": record["debug"],
                "created_at": record["created_at"], "project": record["snapshot"]}

    async def asset(self, build_id: str, asset_id: str) -> tuple[bytes, str] | None:
        record = await self.record(build_id)
        if asset_id not in record.get("assets", []):
            return None
        return await self.service.read_asset(record["project_id"], asset_id)

    async def download(self, build_id: str) -> tuple[bytes, str]:
        record = await self.record(build_id)
        if record["target"] != "renpy":
            raise EditorNotFound("Build not found")
        payload, _ = await self.service.store.get(record["object_key"])
        return payload, record["filename"]
