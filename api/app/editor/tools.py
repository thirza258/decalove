"""The controlled tool vocabulary: the only way an agent changes a project.

The MCP endpoint lists these tools to external agents; the in-app Game Agent's plans are
sequences of calls to them; the document importer emits them. Each mutating call is
validated on its own, applied to a working copy, and recorded with a before-image of
everything it touched, so any change can be reviewed as a diff and reverted later.

Names use underscores (``scene_create``), not dots: MCP clients prefix tool names with
the server's name and several only accept ``[A-Za-z0-9_-]``.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from typing import Annotated, Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.editor import schema as S
from app.editor.schema import (
    AUDIO_TYPES,
    IMAGE_TYPES,
    POSITIONS,
    CallEvent,
    Character,
    ChoiceEvent,
    ConditionEvent,
    DialogueEvent,
    EndingEvent,
    EventTemplate,
    Expression,
    HideEvent,
    JumpEvent,
    Project,
    ReturnEvent,
    Scene,
    SetEvent,
    ShowEvent,
    Variable,
    character_label,
    dump,
    find_character,
    find_event,
    find_scene,
    find_variable,
    outgoing,
    scene_label,
)
from app.editor.script import (
    PALETTE,
    describe_event,
    import_script,
    project_script,
    scene_script,
    slugify,
)
from app.editor.validation import leaves_scene, project_stats, reachable_from, validate_project


class ToolError(ValueError):
    """A call that cannot be applied, explained so an agent can correct it."""


EVENT_ADAPTER: TypeAdapter = TypeAdapter(S.Event)
COLLECTIONS = {"scene": "scenes", "character": "characters", "variable": "variables",
               "asset": "assets", "template": "templates"}


def brief(exc: ValidationError) -> str:
    parts = []
    for error in exc.errors()[:3]:
        where = ".".join(str(part) for part in error.get("loc", ()) if part not in ("function-after",))
        parts.append(f"{where}: {error.get('msg', 'invalid')}" if where else error.get("msg", "invalid"))
    return "; ".join(parts)


def new_id(prefix: str, taken: set[str]) -> str:
    while True:
        candidate = f"{prefix}_{secrets.token_hex(4)}"
        if candidate not in taken:
            return candidate


def _normal(text: str) -> str:
    stem = text.rsplit(".", 1)[0] if re.search(r"\.[a-z0-9]{2,4}$", text.lower()) else text
    return re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")


# -- before-images: what a change touched, so it can be reviewed and reverted ------


def snapshot(project: Project, key: str) -> dict | None:
    kind, _, entity_id = key.partition(":")
    if kind == "settings":
        return {"data": {"meta": dump(project.meta), "settings": dump(project.settings)}}
    if kind == "order":
        return {"data": [scene.id for scene in project.scenes]}
    items = getattr(project, COLLECTIONS[kind])
    for index, item in enumerate(items):
        if item.id == entity_id:
            return {"index": index, "data": dump(item)}
    return None


def restore(project: Project, key: str, image: dict | None) -> None:
    kind, _, entity_id = key.partition(":")
    if kind == "settings":
        project.meta = S.ProjectMeta.model_validate(image["data"]["meta"])
        project.settings = S.ProjectSettings.model_validate(image["data"]["settings"])
        return
    if kind == "order":
        rank = {scene_id: index for index, scene_id in enumerate(image["data"])}
        project.scenes.sort(key=lambda scene: rank.get(scene.id, len(rank)))
        return
    items = getattr(project, COLLECTIONS[kind])
    current = next((index for index, item in enumerate(items) if item.id == entity_id), None)
    if current is not None:
        items.pop(current)
    if image is not None:
        model = {"scene": Scene, "character": Character, "variable": Variable, "asset": S.Asset,
                 "template": EventTemplate}[kind]
        items.insert(min(image["index"], len(items)), model.model_validate(image["data"]))


# -- the working context ---------------------------------------------------------


class ToolContext:
    def __init__(self, project: Project, *, project_id: str = ""):
        self.project = project
        self.project_id = project_id
        self.idmap: dict[str, dict[str, str]] = {kind: {} for kind in ("scene", "character", "variable", "event",
                                                                        "template")}
        self.before: dict[str, dict | None] = {}
        self.event_ids = {event.id for scene in project.scenes for event in scene.events}

    def touch(self, key: str) -> None:
        if key not in self.before:
            self.before[key] = snapshot(self.project, key)

    def claim(self, kind: str, requested: str | None, prefix: str) -> str:
        taken = self.event_ids if kind == "event" else {item.id for item in getattr(self.project, COLLECTIONS[kind])}
        valid = bool(requested) and re.fullmatch(S.ID_PATTERN, requested or "") is not None
        if valid and requested not in taken:
            result = requested
        elif valid:
            base, number = requested[:56], 2
            while f"{base}_{number}" in taken:
                number += 1
            result = f"{base}_{number}"
            self.idmap[kind][requested] = result
        else:
            result = new_id(prefix, taken)
            if requested:
                self.idmap[kind][str(requested)] = result
        if kind == "event":
            self.event_ids.add(result)
        return result

    # -- resolving what people and models call things --------------------------

    def scene_id(self, ref: str | None, *, must_exist: bool = True) -> str | None:
        if ref is None or not str(ref).strip():
            return None
        ref = str(ref).strip()
        mapped = self.idmap["scene"].get(ref, ref)
        if any(scene.id == mapped for scene in self.project.scenes):
            return mapped
        lowered = ref.lower()
        for scene in self.project.scenes:
            if scene.name.strip().lower() == lowered:
                return scene.id
        if must_exist:
            raise ToolError(f'No scene "{ref}". scene_list shows every scene and its id.')
        # A forward reference to a scene a later call creates; fixed up when the plan ends.
        return mapped if re.fullmatch(S.ID_PATTERN, mapped) else slugify(ref, "scene")

    def scene(self, ref: str) -> Scene:
        return find_scene(self.project, self.scene_id(ref))

    def character_id(self, ref: str | None) -> str | None:
        if ref is None or not str(ref).strip():
            return None
        ref = str(ref).strip()
        mapped = self.idmap["character"].get(ref, ref)
        if find_character(self.project, mapped):
            return mapped
        key = ref.lower().replace("_", " ")
        for character in self.project.characters:
            if key in (character.name.lower(), character.displayName.lower(), character.id.lower().replace("_", " ")):
                return character.id
        raise ToolError(f'No character "{ref}". Create it with character_create first.')

    def variable_id(self, ref: str | None) -> str | None:
        if ref is None or not str(ref).strip():
            return None
        ref = str(ref).strip()
        mapped = self.idmap["variable"].get(ref, ref)
        if find_variable(self.project, mapped):
            return mapped
        for variable in self.project.variables:
            if variable.name.lower() == ref.lower():
                return variable.id
        # Possibly created later in the same plan; validation reports it if never.
        return mapped if re.fullmatch(S.ID_PATTERN, mapped) else slugify(ref, "var")

    def event_location(self, ref: str) -> tuple[Scene, int]:
        found = find_event(self.project, self.idmap["event"].get(ref, ref))
        if found is None:
            raise ToolError(f'No event "{ref}". scene_get lists a scene\'s events with their ids.')
        return found

    def asset(self, ref: str | None, kinds: tuple[str, ...]) -> tuple[str | None, str]:
        """An asset id for a name or id, or ``(None, hint)`` when nothing matches yet."""
        if ref is None or not str(ref).strip() or str(ref).strip().lower() in ("none", "stop"):
            return None, ""
        ref = str(ref).strip()
        candidates = [asset for asset in self.project.assets if asset.contentType in kinds]
        if any(asset.id == ref for asset in candidates):
            return ref, ""
        wanted = _normal(ref)
        exact = [asset for asset in candidates if _normal(asset.name) == wanted
                 or wanted in {_normal(tag) for tag in asset.tags}]
        if len(exact) >= 1:
            return exact[0].id, ""
        partial = [asset for asset in candidates if wanted and wanted in _normal(asset.name)]
        if len(partial) == 1:
            return partial[0].id, ""
        return None, ref[:120]

    def condition(self, data: Any) -> dict:
        if not isinstance(data, dict):
            raise ToolError("A condition is an object: {variableId, op, value}.")
        item = dict(data)
        if "variable" in item:
            item["variableId"] = item.pop("variable")
        item["variableId"] = self.variable_id(item.get("variableId"))
        return item

    # -- building events --------------------------------------------------------

    def make_event(self, data: Any, *, keep_id: str | None = None):
        if not isinstance(data, dict):
            raise ToolError("An event is an object with a type, e.g. {\"type\": \"dialogue\", ...}.")
        item = dict(data)
        kind = item.get("type")
        if kind not in S.EVENT_TYPES:
            raise ToolError(f"Unknown event type {kind!r}. Use one of: {', '.join(S.EVENT_TYPES)}.")
        requested = item.pop("id", None)
        item["id"] = keep_id or self.claim("event", requested if isinstance(requested, str) else None, "e")
        media = {"background": IMAGE_TYPES, "music": AUDIO_TYPES, "sound": AUDIO_TYPES}.get(kind)
        if "asset" in item or (media and item.get("assetId") and not re.fullmatch(S.ASSET_ID_PATTERN, str(item["assetId"]))):
            if media is None:
                raise ToolError("Only background, music and sound events take an asset.")
            asset_id, hint = self.asset(item.pop("asset", None) or item.get("assetId"), media)
            item["assetId"] = asset_id
            if hint and not item.get("assetHint"):
                item["assetHint"] = hint
        if kind in ("show", "hide") and item.get("characterId"):
            item["characterId"] = self.character_id(item["characterId"])
        if kind == "show":
            position = item.pop("position", None)
            if isinstance(item.get("x"), str):
                position = item.pop("x")
            if position is not None:
                if isinstance(position, str) and position.lower() in POSITIONS:
                    item["x"] = POSITIONS[position.lower()]
                elif isinstance(position, (int, float)) and not isinstance(position, bool):
                    item["x"] = max(0.0, min(1.0, float(position)))
                else:
                    raise ToolError(f"Position is one of {', '.join(POSITIONS)} or a number from 0 to 1.")
        if kind == "dialogue":
            if "speaker" in item:
                item["speakerId"] = item.pop("speaker")
            speaker = item.get("speakerId")
            if speaker and str(speaker).strip().lower() not in ("narrator", "narration", "none", ""):
                item["speakerId"] = self.character_id(speaker)
            else:
                item["speakerId"] = None
            if "voice" in item:
                item["voiceAssetId"], _ = self.asset(item.pop("voice"), AUDIO_TYPES)
        for key in ("target", "thenTarget", "elseTarget"):
            if key in item:
                item[key] = self.scene_id(item[key], must_exist=False)
        if kind == "choice":
            options, used = [], set()
            for raw in item.get("options") or []:
                if not isinstance(raw, dict):
                    raise ToolError("A choice option is an object: {text, target, conditions, effects}.")
                option = dict(raw)
                option_id = option.pop("id", None)
                if not (isinstance(option_id, str) and re.fullmatch(S.ID_PATTERN, option_id)) or option_id in used:
                    option_id = new_id("o", used)
                used.add(option_id)
                option["id"] = option_id
                if "target" in option:
                    option["target"] = self.scene_id(option["target"], must_exist=False)
                option["conditions"] = [self.condition(c) for c in option.get("conditions") or []]
                option["effects"] = [self.condition(c) for c in option.get("effects") or []]
                options.append(option)
            item["options"] = options
        if kind == "condition":
            item["conditions"] = [self.condition(c) for c in item.get("conditions") or []]
        if kind == "set":
            if "variable" in item:
                item["variableId"] = item.pop("variable")
            item["variableId"] = self.variable_id(item.get("variableId"))
        try:
            return EVENT_ADAPTER.validate_python(item)
        except ValidationError as exc:
            raise ToolError(f"Invalid {kind} event: {brief(exc)}") from exc

    def insert_at(self, scene: Scene, after_event_id: str | None, index: int | None) -> int:
        if after_event_id:
            wanted = self.idmap["event"].get(after_event_id, after_event_id)
            for position, event in enumerate(scene.events):
                if event.id == wanted:
                    return position + 1
            raise ToolError(f'Event "{after_event_id}" is not in scene "{scene.id}".')
        if index is not None:
            return max(0, min(index, len(scene.events)))
        return len(scene.events)

    def add_events(self, scene: Scene, events: list, at: int) -> None:
        if len(scene.events) + len(events) > 2000:
            raise ToolError("A scene holds at most 2,000 events. Split the scene first.")
        self.touch(f"scene:{scene.id}")
        scene.events[at:at] = events


# -- arguments --------------------------------------------------------------------


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


Ref = Annotated[str, Field(min_length=1, max_length=120)]
Position = str | float


class NoArgs(Args):
    pass


class SearchArgs(Args):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=30, ge=1, le=100)


class SceneListArgs(Args):
    chapter: str | None = Field(default=None, max_length=120)


class SceneRefArgs(Args):
    scene_id: Ref


class CharacterRefArgs(Args):
    character_id: Ref


class AssetListArgs(Args):
    category: S.AssetCategory | None = None


class AssetFindArgs(Args):
    query: str = Field(min_length=1, max_length=120)
    category: S.AssetCategory | None = None
    limit: int = Field(default=10, ge=1, le=50)


class PreviewArgs(Args):
    scene_id: Ref | None = None
    max_lines: int = Field(default=60, ge=1, le=400)


class ScriptArgs(Args):
    scene_ids: list[Ref] | None = Field(default=None, max_length=100)


class SceneCreateArgs(Args):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(default="Untitled scene", max_length=120)
    chapter: str = Field(default="", max_length=120)
    after_scene_id: Ref | None = None
    next: Ref | None = None
    events: list[dict] = Field(default_factory=list, max_length=600)
    notes: str = Field(default="", max_length=4000)
    tags: list[S.Tag] = Field(default_factory=list, max_length=20)
    source: S.SourceRef | None = None
    position: S.Position | None = None


class SceneUpdateArgs(Args):
    scene_id: Ref
    name: str | None = Field(default=None, max_length=120)
    chapter: str | None = Field(default=None, max_length=120)
    next: Ref | None = None
    events: list[dict] | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[S.Tag] | None = Field(default=None, max_length=20)
    source: S.SourceRef | None = None
    position: S.Position | None = None


class SceneDeleteArgs(Args):
    scene_id: Ref
    retarget_to: Ref | None = None


class SceneMoveArgs(Args):
    scene_id: Ref
    after_scene_id: Ref | None = None


class Line(Args):
    speaker: str | None = Field(default=None, max_length=60)
    text: str = Field(max_length=4000)
    expression: str = Field(default="", max_length=40)


class DialogueCreateArgs(Args):
    scene_id: Ref
    lines: list[Line] = Field(min_length=1, max_length=300)
    after_event_id: Ref | None = None
    index: int | None = Field(default=None, ge=0)


class DialogueUpdateArgs(Args):
    event_id: Ref
    text: str | None = Field(default=None, max_length=4000)
    speaker: str | None = Field(default=None, max_length=60)
    expression: str | None = Field(default=None, max_length=40)


class EventRefArgs(Args):
    event_id: Ref


class EventCreateArgs(Args):
    scene_id: Ref
    event: dict
    after_event_id: Ref | None = None
    index: int | None = Field(default=None, ge=0)


class EventUpdateArgs(Args):
    event_id: Ref
    changes: dict


class EventMoveArgs(Args):
    event_id: Ref
    scene_id: Ref | None = None
    after_event_id: Ref | None = None
    index: int | None = Field(default=None, ge=0)


class OptionArg(Args):
    id: str | None = Field(default=None, max_length=64)
    text: str = Field(max_length=200)
    target: Ref | None = None
    conditions: list[dict] = Field(default_factory=list, max_length=10)
    effects: list[dict] = Field(default_factory=list, max_length=10)
    note: str = Field(default="", max_length=1000)


class ChoiceCreateArgs(Args):
    scene_id: Ref
    prompt: str = Field(default="", max_length=300)
    options: list[OptionArg] = Field(min_length=1, max_length=8)
    after_event_id: Ref | None = None
    index: int | None = Field(default=None, ge=0)


class ChoiceUpdateArgs(Args):
    event_id: Ref
    prompt: str | None = Field(default=None, max_length=300)
    options: list[OptionArg] | None = Field(default=None, min_length=1, max_length=8)


class ChoiceConnectArgs(Args):
    event_id: Ref
    option_id: str | None = Field(default=None, max_length=64)
    option_index: int | None = Field(default=None, ge=0)
    branch: Literal["then", "else"] | None = None
    target: Ref | None = None


class ExpressionArg(Args):
    name: str = Field(min_length=1, max_length=40)
    asset: str | None = Field(default=None, max_length=200)


class CharacterCreateArgs(Args):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    display_name: str = Field(default="", max_length=60)
    color: S.Color | None = None
    description: str = Field(default="", max_length=4000)
    personality: str = Field(default="", max_length=2000)
    voice_style: str = Field(default="", max_length=1000)
    expressions: list[str | ExpressionArg] = Field(default_factory=lambda: ["neutral"], max_length=40)
    default_expression: str = Field(default="", max_length=40)
    position: Position | None = None
    notes: str = Field(default="", max_length=4000)
    source: S.SourceRef | None = None


class CharacterUpdateArgs(Args):
    character_id: Ref
    name: str | None = Field(default=None, min_length=1, max_length=60)
    display_name: str | None = Field(default=None, max_length=60)
    color: S.Color | None = None
    description: str | None = Field(default=None, max_length=4000)
    personality: str | None = Field(default=None, max_length=2000)
    voice_style: str | None = Field(default=None, max_length=1000)
    expressions: list[str | ExpressionArg] | None = Field(default=None, max_length=40)
    default_expression: str | None = Field(default=None, max_length=40)
    position: Position | None = None
    notes: str | None = Field(default=None, max_length=4000)
    source: S.SourceRef | None = None


class CharacterDeleteArgs(Args):
    character_id: Ref
    remove_references: bool = False


class VariableCreateArgs(Args):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    type: Literal["boolean", "integer", "float", "string", "enum"] = "integer"
    initial: S.Scalar | None = None
    options: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=30)
    description: str = Field(default="", max_length=500)


class VariableUpdateArgs(Args):
    variable_id: Ref
    name: str | None = Field(default=None, min_length=1, max_length=60)
    type: Literal["boolean", "integer", "float", "string", "enum"] | None = None
    initial: S.Scalar | None = None
    options: list[Annotated[str, Field(max_length=60)]] | None = Field(default=None, max_length=30)
    description: str | None = Field(default=None, max_length=500)


class VariableRefArgs(Args):
    variable_id: Ref


class AssetUpdateArgs(Args):
    asset_id: Annotated[str, Field(pattern=S.ASSET_ID_PATTERN)]
    name: str | None = Field(default=None, max_length=200)
    category: S.AssetCategory | None = None
    tags: list[S.Tag] | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)


class ProjectUpdateArgs(Args):
    title: str | None = Field(default=None, max_length=120)
    author: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    version: str | None = Field(default=None, max_length=32)
    start_scene_id: Ref | None = None
    text_speed: int | None = Field(default=None, ge=5, le=400)


class TemplateCreateArgs(Args):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)
    events: list[dict] = Field(min_length=1, max_length=200)


class ImportScriptArgs(Args):
    script: str = Field(min_length=1, max_length=200_000)
    path: str = Field(default="", max_length=400)
    source_id: str = Field(default="", max_length=64)
    chapter: str = Field(default="", max_length=120)


# -- the registry ------------------------------------------------------------------


@dataclass
class Tool:
    name: str
    description: str
    args: type[Args]
    handler: Callable[[ToolContext, Any], dict]
    mutating: bool = False
    #: The permission that applies this call directly. Below it, a call becomes a
    #: suggestion for the author to review instead.
    level: Literal["read", "edit", "full"] = "read"
    destructive: bool = False


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, args: type[Args] = NoArgs, *, mutating: bool = False,
         level: Literal["read", "edit", "full"] = "read", destructive: bool = False):
    def register(handler):
        TOOLS[name] = Tool(name, description, args, handler, mutating,
                           level if mutating else "read", destructive)
        return handler
    return register


def _initial(kind: str, options: list[str]):
    return {"boolean": False, "integer": 0, "float": 0.0, "string": "", "enum": options[0] if options else ""}[kind]


def _expressions(ctx: ToolContext, items: list, existing: list[Expression]) -> list[Expression]:
    known = {e.name: e for e in existing}
    result: dict[str, Expression] = {}
    for item in items:
        name = slugify(item if isinstance(item, str) else item.name, "")
        if not name:
            continue
        asset_id = known[name].assetId if name in known else None
        if not isinstance(item, str) and item.asset:
            asset_id, hint = ctx.asset(item.asset, IMAGE_TYPES)
            if asset_id is None:
                raise ToolError(f'No image named "{hint}" for the {name} expression. asset_find lists candidates.')
        result[name] = Expression(name=name, assetId=asset_id)
    return list(result.values())[:40]


def _position(value: Position | None, default: float) -> float:
    if value is None:
        return default
    if isinstance(value, str):
        if value.lower() not in POSITIONS:
            raise ToolError(f"Position is one of {', '.join(POSITIONS)} or a number from 0 to 1.")
        return POSITIONS[value.lower()]
    return max(0.0, min(1.0, float(value)))


# -- reading -------------------------------------------------------------------------


def _event_brief(project: Project, event) -> dict:
    return {"id": event.id, "type": event.type, "summary": describe_event(project, event)}


def _scene_row(project: Project, scene: Scene) -> dict:
    ending = next((e.title for e in scene.events if isinstance(e, EndingEvent)), None)
    return {
        "id": scene.id, "name": scene.name, "chapter": scene.chapter, "events": len(scene.events),
        "dialogue": sum(1 for e in scene.events if isinstance(e, DialogueEvent)),
        "next": scene.next, "start": scene.id == project.settings.startSceneId, "ending": ending,
        "outgoing": [{key: edge[key] for key in ("target", "kind", "label")} for edge in outgoing(scene)],
    }


@tool("project_get_info", "Title, settings, chapters, cast, variables and counts for the project.")
def project_get_info(ctx: ToolContext, _: NoArgs) -> dict:
    project = ctx.project
    issues = validate_project(project)
    chapters: dict[str, int] = {}
    for scene in project.scenes:
        chapters[scene.chapter or "(no chapter)"] = chapters.get(scene.chapter or "(no chapter)", 0) + 1
    return {
        "title": project.meta.title, "author": project.meta.author, "description": project.meta.description,
        "version": project.meta.version, "start_scene_id": project.settings.startSceneId,
        "agent_permission": project.settings.agentPermission,
        "source_of_truth": project.settings.sourceOfTruth,
        "chapters": [{"name": name, "scenes": count} for name, count in chapters.items()],
        "characters": [{"id": c.id, "name": character_label(c), "expressions": [e.name for e in c.expressions]}
                       for c in project.characters],
        "variables": [{"id": v.id, "name": v.name, "type": v.type, "initial": v.initial} for v in project.variables],
        "stats": project_stats(project, issues),
    }


@tool("project_search", "Find scenes, dialogue, choices, characters, variables, assets, tags and notes by text.",
      SearchArgs)
def project_search(ctx: ToolContext, args: SearchArgs) -> dict:
    project, needle = ctx.project, args.query.lower()
    hits: list[dict] = []

    def hit(kind: str, label: str, text: str, **ids) -> None:
        position = text.lower().find(needle)
        if position >= 0 and len(hits) < args.limit:
            start = max(0, position - 40)
            hits.append({"kind": kind, "label": label, "excerpt": text[start:position + len(needle) + 60], **ids})

    for scene in project.scenes:
        hit("scene", scene_label(scene), f"{scene.name} {scene.chapter}", scene_id=scene.id)
        hit("tag", scene_label(scene), " ".join(scene.tags), scene_id=scene.id)
        hit("note", scene_label(scene), scene.notes, scene_id=scene.id)
        for event in scene.events:
            if isinstance(event, DialogueEvent):
                hit("dialogue", scene_label(scene), describe_event(project, event), scene_id=scene.id, event_id=event.id)
            elif isinstance(event, ChoiceEvent):
                hit("choice", scene_label(scene), describe_event(project, event), scene_id=scene.id, event_id=event.id)
            if event.note:
                hit("note", scene_label(scene), event.note, scene_id=scene.id, event_id=event.id)
    for character in project.characters:
        hit("character", character_label(character),
            f"{character.name} {character.displayName} {character.description} {character.personality}",
            character_id=character.id)
    for variable in project.variables:
        hit("variable", variable.name, f"{variable.name} {variable.description}", variable_id=variable.id)
    for asset in project.assets:
        hit("asset", asset.name, f"{asset.name} {' '.join(asset.tags)} {asset.category}", asset_id=asset.id)
    return {"query": args.query, "results": hits}


@tool("project_validate", "Problems in the project: broken links, missing assets, unreachable scenes and more.")
def project_validate(ctx: ToolContext, _: NoArgs) -> dict:
    issues = validate_project(ctx.project)
    return {"issues": issues, "stats": project_stats(ctx.project, issues)}


@tool("scene_list", "Every scene in story order with its chapter and outgoing connections.", SceneListArgs)
def scene_list(ctx: ToolContext, args: SceneListArgs) -> dict:
    return {"scenes": [_scene_row(ctx.project, scene) for scene in ctx.project.scenes
                       if args.chapter is None or scene.chapter == args.chapter]}


@tool("scene_get", "One scene: its events with ids, readable as DecaLove Script too.", SceneRefArgs)
def scene_get(ctx: ToolContext, args: SceneRefArgs) -> dict:
    scene = ctx.scene(args.scene_id)
    return {**_scene_row(ctx.project, scene), "notes": scene.notes, "tags": scene.tags,
            "events": [{**_event_brief(ctx.project, e), "data": dump(e)} for e in scene.events],
            "script": "\n".join(scene_script(ctx.project, scene))}


@tool("character_list", "The cast: ids, names, expressions and whether each has sprites.")
def character_list(ctx: ToolContext, _: NoArgs) -> dict:
    return {"characters": [{"id": c.id, "name": c.name, "display_name": c.displayName, "color": c.color,
                            "expressions": [{"name": e.name, "has_sprite": bool(e.assetId)} for e in c.expressions]}
                           for c in ctx.project.characters]}


@tool("character_get", "Everything about one character, with where they appear.", CharacterRefArgs)
def character_get(ctx: ToolContext, args: CharacterRefArgs) -> dict:
    character = find_character(ctx.project, ctx.character_id(args.character_id))
    appears = [scene.id for scene in ctx.project.scenes if any(
        getattr(e, "speakerId", None) == character.id or getattr(e, "characterId", None) == character.id
        for e in scene.events)]
    lines = sum(1 for s in ctx.project.scenes for e in s.events
                if isinstance(e, DialogueEvent) and e.speakerId == character.id)
    return {"character": dump(character), "scenes": appears, "lines": lines}


@tool("variable_list", "Game-state variables with their types and starting values.")
def variable_list(ctx: ToolContext, _: NoArgs) -> dict:
    return {"variables": [dump(variable) for variable in ctx.project.variables]}


@tool("asset_list", "Uploaded pictures and audio, optionally one category.", AssetListArgs)
def asset_list(ctx: ToolContext, args: AssetListArgs) -> dict:
    return {"assets": [{"id": a.id, "name": a.name, "category": a.category, "type": a.contentType,
                        "tags": a.tags} for a in ctx.project.assets
                       if args.category is None or a.category == args.category]}


def _asset_suggestion(project: Project, name: str) -> dict | None:
    """``alice_happy.png`` -> Alice's happy sprite; ``rooftop_sunset`` -> a background."""
    tokens = _normal(name).split("_")
    for character in project.characters:
        names = {_normal(character.name), _normal(character.displayName), _normal(character.id)} - {""}
        for size in (2, 1):
            head = "_".join(tokens[:size])
            if head in names:
                expression = "_".join(tokens[size:]) or character.defaultExpression or "neutral"
                return {"character_id": character.id, "expression": expression}
    return None


@tool("asset_find", "Rank assets against a description such as 'rooftop at sunset' or 'alice happy'.",
      AssetFindArgs)
def asset_find(ctx: ToolContext, args: AssetFindArgs) -> dict:
    wanted = set(_normal(args.query).split("_")) - {"", "the", "a", "at", "of", "in", "on"}
    scored = []
    for asset in ctx.project.assets:
        if args.category and asset.category != args.category:
            continue
        words = set(_normal(asset.name).split("_")) | {w for tag in asset.tags for w in _normal(tag).split("_")}
        score = len(wanted & words)
        if score:
            scored.append((score, asset))
    scored.sort(key=lambda item: (-item[0], item[1].name))
    return {"query": args.query, "matches": [
        {"id": asset.id, "name": asset.name, "category": asset.category, "score": score,
         "suggested_use": _asset_suggestion(ctx.project, asset.name)} for score, asset in scored[:args.limit]]}


@tool("story_graph", "Scenes as nodes and every connection between them as edges.")
def story_graph(ctx: ToolContext, _: NoArgs) -> dict:
    project = ctx.project
    return {
        "start": project.settings.startSceneId,
        "nodes": [{"id": s.id, "name": s.name, "chapter": s.chapter,
                   "ending": next((e.title for e in s.events if isinstance(e, EndingEvent)), None)}
                  for s in project.scenes],
        "edges": [{"source": s.id, **edge} for s in project.scenes for edge in outgoing(s)],
    }


@tool("story_analyze", "Routes, endings, pacing and problems: how the story is shaped, without a model.")
def story_analyze(ctx: ToolContext, _: NoArgs) -> dict:
    project = ctx.project
    issues = validate_project(project)
    reachable = reachable_from(project, project.settings.startSceneId)
    endings = [{"scene_id": s.id, "title": e.title, "kind": e.kind, "reachable": s.id in reachable}
               for s in project.scenes for e in s.events if isinstance(e, EndingEvent)]
    lines: dict[str, int] = {}
    longest_run, run, run_scene = 0, 0, None
    for scene in project.scenes:
        for event in scene.events:
            if isinstance(event, DialogueEvent):
                key = event.speakerId or "narration"
                lines[key] = lines.get(key, 0) + 1
                run += 1
                if run > longest_run:
                    longest_run, run_scene = run, scene.id
            elif isinstance(event, (ChoiceEvent, ConditionEvent)):
                run = 0
    findings = []
    if longest_run >= 40:
        findings.append(f"{longest_run} lines play in a row without a choice, ending in "
                        f'"{scene_label(find_scene(project, run_scene))}". Consider a decision earlier.')
    if endings and all(e["reachable"] for e in endings):
        findings.append("All endings are reachable.")
    return {
        "chapters": list(dict.fromkeys(s.chapter or "(no chapter)" for s in project.scenes)),
        "endings": endings,
        "unreachable": [i["sceneId"] for i in issues if i["code"] in ("unreachable-scene", "unreachable-ending")],
        "dead_ends": [i["sceneId"] for i in issues if i["code"] == "dead-end"],
        "loops": [i["message"] for i in issues if i["code"] == "endless-loop"],
        "lines_by_speaker": lines, "longest_run_without_choice": longest_run, "findings": findings,
        "stats": project_stats(project, issues),
    }


def evaluate(conditions, values: dict) -> bool:
    for condition in conditions:
        if condition.variableId not in values:  # unknown: never true, as in the exports
            return False
        left, right, op = values.get(condition.variableId), condition.value, condition.op
        numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (left, right))
        if op == "==" and not left == right:
            return False
        if op == "!=" and left == right:
            return False
        if op in (">", ">=", "<", "<="):
            if not numbers:
                return False
            if not {">": left > right, ">=": left >= right, "<": left < right, "<=": left <= right}[op]:
                return False
    return True


def apply_effect(values: dict, variable_id: str | None, op: str, value) -> None:
    if not variable_id or variable_id not in values:
        return
    current = values[variable_id]
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if op == "set" and value is not None:
        values[variable_id] = value
    elif op in ("add", "subtract") and number and isinstance(current, (int, float)) and not isinstance(current, bool):
        values[variable_id] = current + value if op == "add" else current - value
    elif op == "toggle" and isinstance(current, bool):
        values[variable_id] = not current


def transcript(project: Project, start: str | None, max_lines: int) -> list[str]:
    """A readable playthrough taking the first available option at every choice."""
    scenes = {scene.id: scene for scene in project.scenes}
    values = {variable.id: variable.initial for variable in project.variables}
    pointer = (start, 0) if start in scenes else None
    stack: list[tuple[str, int]] = []
    out: list[str] = []
    steps = 0
    while pointer and len(out) < max_lines and steps < 5000:
        steps += 1
        scene = scenes[pointer[0]]
        if pointer[1] == 0:
            out.append(f"== {scene_label(scene)} ==")
        if pointer[1] >= len(scene.events):
            if stack:
                pointer = stack.pop()
            elif scene.next in scenes:
                pointer = (scene.next, 0)
            else:
                out.append("[The story stops here without an ending]")
                pointer = None
            continue
        event = scene.events[pointer[1]]
        pointer = (scene.id, pointer[1] + 1)
        if isinstance(event, DialogueEvent):
            out.append(describe_event(project, event))
        elif isinstance(event, ChoiceEvent):
            offered = [o for o in event.options if evaluate(o.conditions, values)]
            if not offered:
                out.append("[Choice with no available option: continuing]")
                continue
            picked = offered[0]
            out.append(f"[Choice] {event.prompt} {' | '.join(o.text for o in offered)} → picks “{picked.text}”".strip())
            for effect in picked.effects:
                apply_effect(values, effect.variableId, effect.op, effect.value)
            if picked.target in scenes:
                pointer = (picked.target, 0)
        elif isinstance(event, ConditionEvent):
            target = event.thenTarget if evaluate(event.conditions, values) else event.elseTarget
            if target in scenes:
                pointer = (target, 0)
        elif isinstance(event, SetEvent):
            apply_effect(values, event.variableId, event.op, event.value)
        elif isinstance(event, JumpEvent):
            pointer = (event.target, 0) if event.target in scenes else None
        elif isinstance(event, CallEvent):
            if event.target in scenes:
                stack.append(pointer)
                pointer = (event.target, 0)
        elif isinstance(event, ReturnEvent):
            pointer = stack.pop() if stack else None
        elif isinstance(event, EndingEvent):
            out.append(f"[Ending — {event.title} ({event.kind})]")
            pointer = None
        else:
            out.append(f"({describe_event(project, event)})")
    return out[:max_lines]


@tool("project_preview", "A text playthrough from the start (or a scene), taking the first option at each "
      "choice. Open the project in the DecaLove editor and press Play to see it staged.", PreviewArgs)
def project_preview(ctx: ToolContext, args: PreviewArgs) -> dict:
    start = ctx.scene_id(args.scene_id) if args.scene_id else ctx.project.settings.startSceneId
    return {"start": start, "lines": transcript(ctx.project, start, args.max_lines)}


@tool("project_get_script", "Scenes written out as DecaLove Script, the format project_import_script reads.",
      ScriptArgs)
def project_get_script(ctx: ToolContext, args: ScriptArgs) -> dict:
    ids = [ctx.scene_id(ref) for ref in args.scene_ids] if args.scene_ids else None
    return {"script": project_script(ctx.project, ids)}


@tool("template_list", "Reusable event sequences the author saved.")
def template_list(ctx: ToolContext, _: NoArgs) -> dict:
    return {"templates": [{"id": t.id, "name": t.name, "description": t.description, "events": len(t.events)}
                          for t in ctx.project.templates]}


# -- changing scenes ----------------------------------------------------------------


@tool("scene_create", "Create a scene, optionally with its events. Events are objects with a 'type'; see "
      "the authoring guide resource. Targets may name scenes created later in the same plan.",
      SceneCreateArgs, mutating=True, level="edit")
def scene_create(ctx: ToolContext, args: SceneCreateArgs) -> dict:
    project = ctx.project
    if len(project.scenes) >= 500:
        raise ToolError("A project holds at most 500 scenes.")
    after = ctx.scene_id(args.after_scene_id) if args.after_scene_id else None
    scene_id = ctx.claim("scene", args.id or slugify(args.name, "scene"), "scene")
    events = [ctx.make_event(item) for item in args.events]
    scene = Scene(id=scene_id, name=args.name, chapter=args.chapter, next=ctx.scene_id(args.next, must_exist=False),
                  events=events, notes=args.notes, tags=args.tags, source=args.source, position=args.position)
    ctx.touch(f"scene:{scene_id}")
    if after:
        ctx.touch("order:scenes")
        index = next(i for i, s in enumerate(project.scenes) if s.id == after) + 1
        project.scenes.insert(index, scene)
    else:
        project.scenes.append(scene)
    if not project.settings.startSceneId:
        ctx.touch("settings:project")
        project.settings.startSceneId = scene_id
    return {"scene_id": scene_id, "event_ids": [event.id for event in events]}


@tool("scene_update", "Rename, re-chapter, relink (next) or rewrite a scene. Passing 'events' replaces them all.",
      SceneUpdateArgs, mutating=True, level="edit")
def scene_update(ctx: ToolContext, args: SceneUpdateArgs) -> dict:
    scene = ctx.scene(args.scene_id)
    given = args.model_fields_set
    events = None
    if "events" in given and args.events is not None:
        own = {event.id for event in scene.events}
        ctx.event_ids -= own
        try:
            events = [ctx.make_event(item) for item in args.events]
        except Exception:
            ctx.event_ids |= own
            raise
    target = ctx.scene_id(args.next, must_exist=False) if "next" in given else None
    ctx.touch(f"scene:{scene.id}")
    for name in ("name", "chapter", "notes", "tags", "source", "position"):
        if name in given and (getattr(args, name) is not None or name in ("source", "position")):
            setattr(scene, name, getattr(args, name))
    if "next" in given:
        scene.next = target
    if events is not None:
        scene.events = events
    return {"scene_id": scene.id, "events": len(scene.events)}


@tool("scene_delete", "Delete a scene. Links to it are cleared, or moved to retarget_to.", SceneDeleteArgs,
      mutating=True, level="edit", destructive=True)
def scene_delete(ctx: ToolContext, args: SceneDeleteArgs) -> dict:
    project = ctx.project
    scene = ctx.scene(args.scene_id)
    replacement = ctx.scene_id(args.retarget_to) if args.retarget_to else None
    if replacement == scene.id:
        raise ToolError("A scene cannot be retargeted to itself.")
    ctx.touch(f"scene:{scene.id}")
    project.scenes = [s for s in project.scenes if s.id != scene.id]
    ctx.event_ids -= {event.id for event in scene.events}
    cleared = 0
    for other in project.scenes:
        changed = False
        if other.next == scene.id:
            ctx.touch(f"scene:{other.id}")
            other.next, changed = replacement, True
        for event in other.events:
            for holder, key in _targets(event):
                if getattr(holder, key) == scene.id:
                    ctx.touch(f"scene:{other.id}")
                    setattr(holder, key, replacement)
                    changed = True
        cleared += changed
    if project.settings.startSceneId == scene.id:
        ctx.touch("settings:project")
        project.settings.startSceneId = replacement or (project.scenes[0].id if project.scenes else None)
    return {"deleted": scene.id, "scenes_relinked": cleared}


def _targets(event) -> list[tuple[Any, str]]:
    if isinstance(event, ChoiceEvent):
        return [(option, "target") for option in event.options]
    if isinstance(event, ConditionEvent):
        return [(event, "thenTarget"), (event, "elseTarget")]
    if isinstance(event, (JumpEvent, CallEvent)):
        return [(event, "target")]
    return []


@tool("scene_move", "Reorder scenes: move one after another scene (or to the top).", SceneMoveArgs,
      mutating=True, level="edit")
def scene_move(ctx: ToolContext, args: SceneMoveArgs) -> dict:
    project = ctx.project
    scene = ctx.scene(args.scene_id)
    after = ctx.scene_id(args.after_scene_id) if args.after_scene_id else None
    ctx.touch("order:scenes")
    project.scenes.remove(scene)
    index = next(i for i, s in enumerate(project.scenes) if s.id == after) + 1 if after else 0
    project.scenes.insert(index, scene)
    return {"scene_id": scene.id, "position": index}


# -- changing events -----------------------------------------------------------------


@tool("dialogue_create", "Add dialogue lines to a scene. speaker is a character's id or name; omit it for "
      "narration. Lines go at the end unless after_event_id or index says otherwise.",
      DialogueCreateArgs, mutating=True, level="edit")
def dialogue_create(ctx: ToolContext, args: DialogueCreateArgs) -> dict:
    scene = ctx.scene(args.scene_id)
    events = [ctx.make_event({"type": "dialogue", "speaker": line.speaker, "text": line.text,
                              "expression": line.expression}) for line in args.lines]
    ctx.add_events(scene, events, ctx.insert_at(scene, args.after_event_id, args.index))
    return {"scene_id": scene.id, "event_ids": [event.id for event in events]}


@tool("dialogue_update", "Change a line's text, speaker or expression.", DialogueUpdateArgs,
      mutating=True, level="edit")
def dialogue_update(ctx: ToolContext, args: DialogueUpdateArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    event = scene.events[index]
    if not isinstance(event, DialogueEvent):
        raise ToolError(f'Event "{args.event_id}" is a {event.type}, not dialogue. Use event_update.')
    changes = {key: value for key, value in (("text", args.text), ("expression", args.expression))
               if key in args.model_fields_set and value is not None}
    if "speaker" in args.model_fields_set:
        changes["speaker"] = args.speaker
    return _update_event(ctx, scene, index, changes)


def _update_event(ctx: ToolContext, scene: Scene, index: int, changes: dict) -> dict:
    event = scene.events[index]
    if "type" in changes and changes["type"] != event.type:
        raise ToolError("An event's type cannot change. Delete it and create the new kind instead.")
    merged = {**dump(event), **{k: v for k, v in changes.items() if k not in ("id", "type")}}
    if "speaker" in merged:
        merged.pop("speakerId", None)
    if "asset" in changes:
        merged.pop("assetId", None)
        merged.pop("assetHint", None)
    replacement = ctx.make_event(merged, keep_id=event.id)
    ctx.touch(f"scene:{scene.id}")
    scene.events[index] = replacement
    return {"event_id": event.id, "summary": describe_event(ctx.project, replacement)}


@tool("event_create", "Add any event to a scene: background, show, hide, dialogue, choice, condition, set, "
      "jump, call, return, music, sound, wait or ending. Assets and characters may be given by name.",
      EventCreateArgs, mutating=True, level="edit")
def event_create(ctx: ToolContext, args: EventCreateArgs) -> dict:
    scene = ctx.scene(args.scene_id)
    event = ctx.make_event(args.event)
    ctx.add_events(scene, [event], ctx.insert_at(scene, args.after_event_id, args.index))
    return {"scene_id": scene.id, "event_id": event.id, "summary": describe_event(ctx.project, event)}


@tool("event_update", "Change fields of an event. Only the given fields change; type and id cannot.",
      EventUpdateArgs, mutating=True, level="edit")
def event_update(ctx: ToolContext, args: EventUpdateArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    return _update_event(ctx, scene, index, args.changes)


@tool("event_delete", "Delete an event.", EventRefArgs, mutating=True, level="edit", destructive=True)
def event_delete(ctx: ToolContext, args: EventRefArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    ctx.touch(f"scene:{scene.id}")
    event = scene.events.pop(index)
    ctx.event_ids.discard(event.id)
    return {"deleted": event.id, "scene_id": scene.id}


@tool("dialogue_delete", "Delete a line of dialogue.", EventRefArgs, mutating=True, level="edit", destructive=True)
def dialogue_delete(ctx: ToolContext, args: EventRefArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    if not isinstance(scene.events[index], DialogueEvent):
        raise ToolError(f'Event "{args.event_id}" is not dialogue. Use event_delete.')
    return event_delete(ctx, args)


@tool("event_move", "Move an event within its scene or into another scene.", EventMoveArgs,
      mutating=True, level="edit")
def event_move(ctx: ToolContext, args: EventMoveArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    destination = ctx.scene(args.scene_id) if args.scene_id else scene
    if args.after_event_id and ctx.idmap["event"].get(args.after_event_id, args.after_event_id) == scene.events[index].id:
        return {"event_id": scene.events[index].id, "scene_id": scene.id}
    ctx.touch(f"scene:{scene.id}")
    ctx.touch(f"scene:{destination.id}")
    event = scene.events.pop(index)
    try:
        at = ctx.insert_at(destination, args.after_event_id, args.index)
    except ToolError:
        scene.events.insert(index, event)
        raise
    destination.events.insert(at, event)
    return {"event_id": event.id, "scene_id": destination.id, "index": at}


@tool("choice_create", "Add a player choice. Each option has text, an optional target scene, requirements "
      "(conditions) and consequences (effects). An option without a target continues the scene.",
      ChoiceCreateArgs, mutating=True, level="edit")
def choice_create(ctx: ToolContext, args: ChoiceCreateArgs) -> dict:
    scene = ctx.scene(args.scene_id)
    event = ctx.make_event({"type": "choice", "prompt": args.prompt,
                            "options": [option.model_dump(exclude_none=True) for option in args.options]})
    ctx.add_events(scene, [event], ctx.insert_at(scene, args.after_event_id, args.index))
    return {"event_id": event.id, "option_ids": [option.id for option in event.options]}


@tool("choice_update", "Change a choice's prompt, or replace its options.", ChoiceUpdateArgs,
      mutating=True, level="edit")
def choice_update(ctx: ToolContext, args: ChoiceUpdateArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    if not isinstance(scene.events[index], ChoiceEvent):
        raise ToolError(f'Event "{args.event_id}" is not a choice.')
    changes: dict = {}
    if args.prompt is not None:
        changes["prompt"] = args.prompt
    if args.options is not None:
        changes["options"] = [option.model_dump(exclude_none=True) for option in args.options]
    return _update_event(ctx, scene, index, changes)


@tool("choice_connect", "Point a choice option (by option_id or option_index) or a condition branch "
      "(then/else) at a scene. A null target disconnects it.", ChoiceConnectArgs, mutating=True, level="edit")
def choice_connect(ctx: ToolContext, args: ChoiceConnectArgs) -> dict:
    scene, index = ctx.event_location(args.event_id)
    event = scene.events[index]
    target = ctx.scene_id(args.target, must_exist=False) if args.target else None
    if isinstance(event, ConditionEvent):
        if args.branch is None:
            raise ToolError("Say which branch of the condition to connect: then or else.")
        ctx.touch(f"scene:{scene.id}")
        setattr(event, "thenTarget" if args.branch == "then" else "elseTarget", target)
        return {"event_id": event.id, "branch": args.branch, "target": target}
    if not isinstance(event, ChoiceEvent):
        raise ToolError(f'Event "{args.event_id}" is a {event.type}; only choices and conditions connect.')
    option = None
    if args.option_id is not None:
        option = next((o for o in event.options if o.id == args.option_id), None)
    elif args.option_index is not None and args.option_index < len(event.options):
        option = event.options[args.option_index]
    if option is None:
        raise ToolError("No such option. Give option_id or option_index (0-based).")
    ctx.touch(f"scene:{scene.id}")
    option.target = target
    return {"event_id": event.id, "option_id": option.id, "target": target}


# -- changing the cast, state and assets ----------------------------------------------


@tool("character_create", "Add a character to the cast.", CharacterCreateArgs, mutating=True, level="edit")
def character_create(ctx: ToolContext, args: CharacterCreateArgs) -> dict:
    project = ctx.project
    if len(project.characters) >= 100:
        raise ToolError("A project holds at most 100 characters.")
    if any(c.name.lower() == args.name.lower() for c in project.characters):
        raise ToolError(f'A character named "{args.name}" already exists. Use character_update.')
    expressions = _expressions(ctx, args.expressions, [])
    character_id = ctx.claim("character", args.id or slugify(args.name, "character"), "character")
    character = Character(
        id=character_id, name=args.name, displayName=args.display_name,
        color=args.color or PALETTE[len(project.characters) % len(PALETTE)],
        description=args.description, personality=args.personality, voiceStyle=args.voice_style,
        defaultExpression=slugify(args.default_expression, "") or (expressions[0].name if expressions else "neutral"),
        expressions=expressions, defaultX=_position(args.position, 0.5), notes=args.notes, source=args.source,
    )
    ctx.touch(f"character:{character_id}")
    project.characters.append(character)
    return {"character_id": character_id}


@tool("character_update", "Change a character. 'expressions' replaces the list; give {name, asset} to attach "
      "a sprite by asset name or id. Renaming here renames the character everywhere.",
      CharacterUpdateArgs, mutating=True, level="edit")
def character_update(ctx: ToolContext, args: CharacterUpdateArgs) -> dict:
    character = find_character(ctx.project, ctx.character_id(args.character_id))
    given = args.model_fields_set
    expressions = _expressions(ctx, args.expressions, character.expressions) if args.expressions is not None else None
    position = _position(args.position, character.defaultX)
    values = {
        "name": args.name, "displayName": args.display_name, "color": args.color,
        "description": args.description, "personality": args.personality, "voiceStyle": args.voice_style,
        "notes": args.notes,
    }
    ctx.touch(f"character:{character.id}")
    for key, value in values.items():
        if value is not None:
            setattr(character, key, value)
    if expressions is not None:
        character.expressions = expressions
    if args.default_expression is not None:
        character.defaultExpression = slugify(args.default_expression, "") or character.defaultExpression
    character.defaultX = position
    if "source" in given:
        character.source = args.source
    return {"character_id": character.id}


def _character_uses(project: Project, character_id: str) -> list[tuple[Scene, Any]]:
    return [(scene, event) for scene in project.scenes for event in scene.events
            if getattr(event, "speakerId", None) == character_id or getattr(event, "characterId", None) == character_id]


@tool("character_delete", "Remove a character. Refused while lines or stage events use them, unless "
      "remove_references is true (their lines become narration; show/hide events are removed).",
      CharacterDeleteArgs, mutating=True, level="edit", destructive=True)
def character_delete(ctx: ToolContext, args: CharacterDeleteArgs) -> dict:
    project = ctx.project
    character = find_character(project, ctx.character_id(args.character_id))
    uses = _character_uses(project, character.id)
    if uses and not args.remove_references:
        raise ToolError(f"{character_label(character)} is used by {len(uses)} events. "
                        "Pass remove_references: true to delete anyway.")
    for scene in {id(scene): scene for scene, _ in uses}.values():
        ctx.touch(f"scene:{scene.id}")
        kept = []
        for event in scene.events:
            if isinstance(event, (ShowEvent, HideEvent)) and event.characterId == character.id:
                ctx.event_ids.discard(event.id)
                continue
            if isinstance(event, DialogueEvent) and event.speakerId == character.id:
                event.speakerId, event.expression = None, ""
            kept.append(event)
        scene.events = kept
    ctx.touch(f"character:{character.id}")
    project.characters = [c for c in project.characters if c.id != character.id]
    return {"deleted": character.id, "events_changed": len(uses)}


@tool("variable_create", "Add a game-state variable (boolean, integer, float, string or enum).",
      VariableCreateArgs, mutating=True, level="edit")
def variable_create(ctx: ToolContext, args: VariableCreateArgs) -> dict:
    project = ctx.project
    if len(project.variables) >= 200:
        raise ToolError("A project holds at most 200 variables.")
    existing = next((v for v in project.variables if v.name.lower() == args.name.lower()), None)
    if existing is not None:
        raise ToolError(f'A variable named "{args.name}" already exists (id {existing.id}).')
    variable_id = ctx.claim("variable", args.id or slugify(args.name, "var"), "var")
    initial = args.initial if args.initial is not None else _initial(args.type, args.options)
    variable = Variable(id=variable_id, name=args.name, type=args.type, initial=initial, options=args.options,
                        description=args.description)
    ctx.touch(f"variable:{variable_id}")
    project.variables.append(variable)
    return {"variable_id": variable_id}


@tool("variable_update", "Change a variable's name, type, starting value, options or description.",
      VariableUpdateArgs, mutating=True, level="edit")
def variable_update(ctx: ToolContext, args: VariableUpdateArgs) -> dict:
    variable = find_variable(ctx.project, ctx.variable_id(args.variable_id))
    if variable is None:
        raise ToolError(f'No variable "{args.variable_id}". variable_list shows them.')
    ctx.touch(f"variable:{variable.id}")
    for key in ("name", "type", "options", "description"):
        value = getattr(args, key)
        if value is not None:
            setattr(variable, key, value)
    if args.initial is not None:
        variable.initial = args.initial
    elif args.type is not None:
        variable.initial = _initial(variable.type, variable.options)
    return {"variable_id": variable.id}


@tool("variable_delete", "Remove an unused variable.", VariableRefArgs, mutating=True, level="edit", destructive=True)
def variable_delete(ctx: ToolContext, args: VariableRefArgs) -> dict:
    project = ctx.project
    variable = find_variable(project, ctx.variable_id(args.variable_id))
    if variable is None:
        raise ToolError(f'No variable "{args.variable_id}".')
    for scene in project.scenes:
        for event in scene.events:
            items = [event] if isinstance(event, SetEvent) else list(getattr(event, "conditions", []))
            if isinstance(event, ChoiceEvent):
                items = [c for o in event.options for c in (*o.conditions, *o.effects)]
            if any(getattr(item, "variableId", None) == variable.id for item in items):
                raise ToolError(f'"{variable.name}" is used in scene "{scene_label(scene)}". Remove those uses first.')
    ctx.touch(f"variable:{variable.id}")
    project.variables = [v for v in project.variables if v.id != variable.id]
    return {"deleted": variable.id}


@tool("asset_update", "Rename, re-categorise, tag or annotate an uploaded asset.", AssetUpdateArgs,
      mutating=True, level="edit")
def asset_update(ctx: ToolContext, args: AssetUpdateArgs) -> dict:
    asset = next((a for a in ctx.project.assets if a.id == args.asset_id), None)
    if asset is None:
        raise ToolError(f'No asset "{args.asset_id}". asset_list shows them.')
    if args.category is not None:
        images = asset.contentType in IMAGE_TYPES
        if (args.category in S.AUDIO_CATEGORIES and images) or (args.category in S.IMAGE_CATEGORIES and not images):
            raise ToolError(f"{asset.name} cannot be a {args.category}: it is the wrong kind of file.")
    ctx.touch(f"asset:{asset.id}")
    for key in ("name", "category", "tags", "notes"):
        value = getattr(args, key)
        if value is not None:
            setattr(asset, key, value)
    return {"asset_id": asset.id}


@tool("project_update", "Change the title, author, description, version, start scene or text speed.",
      ProjectUpdateArgs, mutating=True, level="full")
def project_update(ctx: ToolContext, args: ProjectUpdateArgs) -> dict:
    project = ctx.project
    start = ctx.scene_id(args.start_scene_id) if args.start_scene_id else None
    ctx.touch("settings:project")
    for key, value in (("title", args.title), ("author", args.author), ("description", args.description),
                       ("version", args.version)):
        if value is not None:
            setattr(project.meta, key, value)
    if start:
        project.settings.startSceneId = start
    if args.text_speed is not None:
        project.settings.textSpeed = args.text_speed
    return {"title": project.meta.title, "start_scene_id": project.settings.startSceneId}


@tool("template_create", "Save an event sequence as a reusable template.", TemplateCreateArgs,
      mutating=True, level="edit")
def template_create(ctx: ToolContext, args: TemplateCreateArgs) -> dict:
    if len(ctx.project.templates) >= 100:
        raise ToolError("A project holds at most 100 templates.")
    events = [ctx.make_event(item) for item in args.events]
    template_id = ctx.claim("template", args.id or slugify(args.name, "template"), "template")
    ctx.touch(f"template:{template_id}")
    ctx.project.templates.append(EventTemplate(id=template_id, name=args.name, description=args.description,
                                               events=events))
    return {"template_id": template_id}


@tool("project_import_script", "Create characters, variables and scenes from DecaLove Script (see the guide). "
      "The cheapest way to write a whole scene or chapter in one call.", ImportScriptArgs,
      mutating=True, level="edit")
def project_import_script(ctx: ToolContext, args: ImportScriptArgs) -> dict:
    try:
        reading = import_script(ctx.project, args.script, path=args.path, source_id=args.source_id,
                                chapter=args.chapter)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    results = [run_op(ctx, op) for op in reading.ops]
    failed = [f"{r.tool}: {r.error}" for r in results if not r.ok]
    return {"scenes": reading.scenes, "characters": reading.characters, "variables": reading.variables,
            "warnings": reading.warnings + failed, "calls": len(results)}


# -- running calls and plans -------------------------------------------------------------


@dataclass
class OpResult:
    index: int
    tool: str
    ok: bool
    error: str = ""
    result: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"index": self.index, "tool": self.tool, "ok": self.ok, "error": self.error, "result": self.result}


def run_op(ctx: ToolContext, op: dict, index: int = 0) -> OpResult:
    name = op.get("tool") if isinstance(op, dict) else None
    entry = TOOLS.get(name or "")
    if entry is None:
        return OpResult(index, str(name), False, f"Unknown tool {name!r}.")
    try:
        args = entry.args.model_validate(op.get("args") or {})
        return OpResult(index, entry.name, True, result=entry.handler(ctx, args))
    except ValidationError as exc:
        return OpResult(index, entry.name, False, f"Invalid arguments: {brief(exc)}")
    except (ToolError, ValueError, KeyError, StopIteration) as exc:
        return OpResult(index, entry.name, False, str(exc) or type(exc).__name__)


def _fix_links(ctx: ToolContext) -> None:
    """Resolves forward references a plan made to scenes it created later."""
    ids = {scene.id for scene in ctx.project.scenes}
    by_name = {slugify(scene.name, "scene"): scene.id for scene in ctx.project.scenes}

    def resolve(target: str | None) -> str | None:
        if not target or target in ids:
            return target
        return ctx.idmap["scene"].get(target) or by_name.get(slugify(target, "scene")) or target

    for scene in ctx.project.scenes:
        holders = [(scene, "next")] + [pair for event in scene.events for pair in _targets(event)]
        for holder, key in holders:
            current = getattr(holder, key)
            fixed = resolve(current)
            if fixed != current:
                ctx.touch(f"scene:{scene.id}")
                setattr(holder, key, fixed)


@dataclass
class PlanOutcome:
    project: Project
    results: list[OpResult]
    before: dict[str, dict | None]
    after: dict[str, dict | None]

    @property
    def applied(self) -> int:
        return sum(1 for result in self.results if result.ok)


def run_plan(project: Project, ops: list[dict], *, project_id: str = "") -> PlanOutcome:
    """Applies calls to a copy. Each failing call is reported and skipped, not fatal."""
    ctx = ToolContext(project.model_copy(deep=True), project_id=project_id)
    results = []
    for index, op in enumerate(ops):
        entry = TOOLS.get(op.get("tool", "") if isinstance(op, dict) else "")
        if entry is not None and not entry.mutating:
            results.append(OpResult(index, entry.name, False, "Read-only tools have no place in a change plan."))
            continue
        results.append(run_op(ctx, op, index))
    _fix_links(ctx)
    try:
        checked = Project.model_validate(dump(ctx.project))
    except ValidationError as exc:
        raise ToolError(f"The changes together would make an invalid project: {brief(exc)}") from exc
    after = {key: snapshot(checked, key) for key in ctx.before}
    return PlanOutcome(checked, results, ctx.before, after)


def read_tool(project: Project, name: str, args: dict) -> dict:
    entry = TOOLS[name]
    ctx = ToolContext(project)
    return entry.handler(ctx, entry.args.model_validate(args or {}))


def revert_changes(project: Project, before: dict, after: dict, *, force: bool = False) -> tuple[Project, list[str]]:
    """Puts back what a change replaced. Refuses (unless forced) where it was edited since."""
    conflicts = [key for key, image in after.items() if snapshot(project, key) != image]
    if conflicts and not force:
        return project, conflicts
    working = project.model_copy(deep=True)
    for key in reversed(list(before)):
        restore(working, key, before[key])
    return Project.model_validate(dump(working)), conflicts


# -- diffs -------------------------------------------------------------------------------


def _field_changes(before: dict, after: dict, skip: tuple[str, ...] = ()) -> list[dict]:
    return [{"field": key, "before": before.get(key), "after": after.get(key)}
            for key in sorted(set(before) | set(after)) if key not in skip and before.get(key) != after.get(key)]


def diff_projects(before: Project, after: Project) -> dict:
    """What changed, entity by entity, with dialogue shown before and after."""
    result: dict[str, list] = {"scenes": [], "characters": [], "variables": [], "assets": [], "templates": [],
                               "settings": []}
    counts = {"scenesAdded": 0, "scenesRemoved": 0, "scenesModified": 0, "eventsAdded": 0, "eventsRemoved": 0,
              "eventsModified": 0, "dialogueAdded": 0, "choicesAdded": 0, "charactersAdded": 0,
              "variablesAdded": 0}
    old_scenes = {s.id: s for s in before.scenes}
    new_scenes = {s.id: s for s in after.scenes}
    for scene_id in list(old_scenes) + [i for i in new_scenes if i not in old_scenes]:
        old, new = old_scenes.get(scene_id), new_scenes.get(scene_id)
        if old is not None and new is not None and dump(old) == dump(new):
            continue
        entry = {"id": scene_id, "name": scene_label(new or old),
                 "change": "added" if old is None else "removed" if new is None else "modified", "events": []}
        if old is not None and new is not None:
            entry["fields"] = _field_changes(dump(old), dump(new), ("events",))
        old_events = {e.id: e for e in (old.events if old else [])}
        new_events = {e.id: e for e in (new.events if new else [])}
        for event_id in list(new_events) + [i for i in old_events if i not in new_events]:
            a, b = old_events.get(event_id), new_events.get(event_id)
            if a is not None and b is not None and dump(a) == dump(b):
                continue
            change = "added" if a is None else "removed" if b is None else "modified"
            entry["events"].append({
                "id": event_id, "type": (b or a).type, "change": change,
                "before": describe_event(before, a) if a is not None else None,
                "after": describe_event(after, b) if b is not None else None,
            })
            counts[{"added": "eventsAdded", "removed": "eventsRemoved", "modified": "eventsModified"}[change]] += 1
            if change == "added" and isinstance(b, DialogueEvent):
                counts["dialogueAdded"] += 1
            if change == "added" and isinstance(b, ChoiceEvent):
                counts["choicesAdded"] += 1
        counts[{"added": "scenesAdded", "removed": "scenesRemoved", "modified": "scenesModified"}[entry["change"]]] += 1
        result["scenes"].append(entry)
    for kind, label in (("characters", "name"), ("variables", "name"), ("assets", "name"), ("templates", "name")):
        old_items = {item.id: item for item in getattr(before, kind)}
        new_items = {item.id: item for item in getattr(after, kind)}
        for item_id in list(old_items) + [i for i in new_items if i not in old_items]:
            a, b = old_items.get(item_id), new_items.get(item_id)
            if a is not None and b is not None and dump(a) == dump(b):
                continue
            change = "added" if a is None else "removed" if b is None else "modified"
            entry = {"id": item_id, "name": getattr(b or a, label), "change": change}
            if change == "modified":
                entry["fields"] = _field_changes(dump(a), dump(b))
            result[kind].append(entry)
            if change == "added" and kind in ("characters", "variables"):
                counts[f"{kind}Added"] += 1
    result["settings"] = (_field_changes(dump(before.meta), dump(after.meta), ("updatedAt",))
                          + _field_changes(dump(before.settings), dump(after.settings)))
    result["counts"] = counts
    return result


def summarize_diff(diff: dict) -> list[str]:
    """``+ Create Scene: "First Meeting"`` lines, the way a person would list them."""
    lines = []
    for scene in diff["scenes"]:
        if scene["change"] == "added":
            lines.append(f'+ Create scene "{scene["name"]}"')
        elif scene["change"] == "removed":
            lines.append(f'− Delete scene "{scene["name"]}"')
    for kind, noun in (("characters", "character"), ("variables", "variable"), ("templates", "template")):
        for item in diff[kind]:
            sign = {"added": "+ Add", "removed": "− Remove", "modified": "~ Update"}[item["change"]]
            lines.append(f'{sign} {noun} "{item["name"]}"')
    counts = diff["counts"]
    if counts["dialogueAdded"]:
        lines.append(f"+ Add {counts['dialogueAdded']} dialogue line{'s' if counts['dialogueAdded'] != 1 else ''}")
    other_added = counts["eventsAdded"] - counts["dialogueAdded"] - counts["choicesAdded"]
    if counts["choicesAdded"]:
        lines.append(f"+ Add {counts['choicesAdded']} choice{'s' if counts['choicesAdded'] != 1 else ''}")
    if other_added > 0:
        lines.append(f"+ Add {other_added} other event{'s' if other_added != 1 else ''}")
    if counts["eventsModified"]:
        lines.append(f"~ Change {counts['eventsModified']} event{'s' if counts['eventsModified'] != 1 else ''}")
    if counts["eventsRemoved"]:
        lines.append(f"− Remove {counts['eventsRemoved']} event{'s' if counts['eventsRemoved'] != 1 else ''}")
    modified = [s["name"] for s in diff["scenes"] if s["change"] == "modified"]
    if modified:
        lines.append(f"~ Modify scene{'s' if len(modified) != 1 else ''}: {', '.join(modified[:6])}"
                     + ("…" if len(modified) > 6 else ""))
    for change in diff["settings"]:
        lines.append(f"~ Set {change['field']} to {change['after']!r}")
    for asset in diff["assets"]:
        lines.append(f'~ Update asset "{asset["name"]}"')
    return lines


# -- describing the vocabulary --------------------------------------------------------


def _inline(schema: dict) -> dict:
    """Inlines ``$defs`` so every MCP client can read the schema, whatever its resolver.

    ``title`` is dropped where it is a keyword and kept where it is a property name.
    """
    defs = schema.pop("$defs", {})

    def walk(node, names: bool = False):
        if isinstance(node, list):
            return [walk(item) for item in node]
        if not isinstance(node, dict):
            return node
        if names:
            return {key: walk(value) for key, value in node.items()}
        if "$ref" in node:
            target = node["$ref"].rsplit("/", 1)[-1]
            return {**walk(dict(defs.get(target, {}))),
                    **{key: walk(value) for key, value in node.items() if key != "$ref"}}
        return {key: walk(value, key in ("properties", "patternProperties")) for key, value in node.items()
                if key != "title"}

    return walk(schema)


def tool_schema(entry: Tool) -> dict:
    schema = _inline(entry.args.model_json_schema())
    schema.setdefault("properties", {})
    schema["type"] = "object"
    return schema


EVENT_GUIDE = """Events are objects with a "type" and these fields (all optional except type):
- background: asset (name or id), transition none|fade|dissolve|slide-left|slide-right, duration (s)
- show: characterId (id or name), expression, position far-left|left|center|right|far-right or x 0-1, flip, scale
- hide: characterId
- dialogue: speaker (id or name; omit for narration), text, expression
- choice: prompt, options [{text, target (scene id or name), conditions [], effects []}]
- condition: conditions [{variableId, op ==|!=|>|>=|<|<=, value}], thenTarget, elseTarget
- set: variableId, op set|add|subtract|toggle, value
- jump / call: target (scene)   - return   - wait: seconds
- music: action play|stop, asset   - sound: asset   - ending: title, kind normal|good|bad|true|secret
Variables in conditions and effects may be given by name. Values are true/false, numbers or strings."""
