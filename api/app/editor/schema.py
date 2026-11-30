"""The versioned DecaLove project schema (version 1).

A project is data, never code. Scenes are ordered events; characters, variables and
asset *metadata* sit beside them (asset bytes live in the asset store). Conditions and
effects are structured values, so neither the web runtime nor the Ren'Py export ever
evaluates text that a document, a person or an agent wrote.

The schema checks shape, bounds and identity. It deliberately does not check that a
reference resolves: a project being edited is allowed to be unfinished, and saying what
is unfinished is ``validation``'s job, where it can be explained instead of refused.

``frontend/src/editor/model.ts`` mirrors this file. The canonical sample
``frontend/src/editor/fixtures/sample-project.json`` names every field of every kind and
is checked by both test suites, so the two definitions cannot drift apart silently.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_FORMAT = "decalove-project"
SCHEMA_VERSION = 1

#: Ids are chosen by people and agents as well as generated, so they are readable but
#: restricted to characters that are safe in a URL, a file name and a Ren'Py label.
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
#: Content-addressed: the same bytes uploaded twice are one asset.
ASSET_ID_PATTERN = r"^a_[0-9a-f]{20}$"

Id = Annotated[str, Field(pattern=ID_PATTERN)]
AssetId = Annotated[str, Field(pattern=ASSET_ID_PATTERN)]
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Tag = Annotated[str, Field(min_length=1, max_length=40)]
ExpressionName = Annotated[str, Field(max_length=40)]
#: The value of a variable, a comparison or an effect. Never an expression.
Scalar = Union[bool, int, float, Annotated[str, Field(max_length=200)]]

Transition = Literal["none", "fade", "dissolve", "slide-left", "slide-right"]
CharacterTransition = Literal["none", "fade", "dissolve"]

IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")
AUDIO_TYPES = ("audio/mpeg", "audio/ogg", "audio/wav")
ContentType = Literal["image/png", "image/jpeg", "image/webp", "image/gif",
                      "audio/mpeg", "audio/ogg", "audio/wav"]
AssetCategory = Literal["background", "sprite", "cg", "ui", "music", "sound", "voice", "other"]
IMAGE_CATEGORIES = ("background", "sprite", "cg", "ui")
AUDIO_CATEGORIES = ("music", "sound", "voice")

#: The positions a stage editor snaps to, as a fraction of the stage width.
POSITIONS = {"far-left": 0.1, "left": 0.28, "center": 0.5, "right": 0.72, "far-right": 0.9}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceRef(Model):
    """Where an entity came from in a connected document. Writer metadata only."""

    sourceId: str = Field(default="", max_length=64)
    path: str = Field(default="", max_length=400)
    section: str = Field(default="", max_length=200)


class Position(Model):
    x: float = Field(default=0, ge=-100000, le=100000)
    y: float = Field(default=0, ge=-100000, le=100000)


class Condition(Model):
    variableId: Id
    op: Literal["==", "!=", ">", ">=", "<", "<="] = "=="
    value: Scalar = True


class Effect(Model):
    variableId: Id
    op: Literal["set", "add", "subtract", "toggle"] = "set"
    value: Scalar | None = None


# -- events -------------------------------------------------------------------------
#
# Every reference an event makes is optional in the schema: an author adds a "show"
# event and then picks who. An unpicked or dangling reference is a validation issue.


class EventBase(Model):
    id: Id
    #: A writer's note. Never shown to a player and never exported into a build.
    note: str = Field(default="", max_length=2000)


class BackgroundEvent(EventBase):
    type: Literal["background"] = "background"
    assetId: AssetId | None = None
    #: What the author asked for when no picture matched yet ("rooftop at sunset").
    assetHint: str = Field(default="", max_length=120)
    transition: Transition = "fade"
    duration: float = Field(default=0.5, ge=0, le=10)
    tint: Color | None = None
    blur: int = Field(default=0, ge=0, le=20)


class ShowEvent(EventBase):
    type: Literal["show"] = "show"
    characterId: Id | None = None
    #: Empty means the character's default expression.
    expression: ExpressionName = ""
    x: float = Field(default=0.5, ge=0, le=1)
    flip: bool = False
    scale: float = Field(default=1.0, ge=0.3, le=2.0)
    layer: int = Field(default=0, ge=0, le=9)
    transition: CharacterTransition = "dissolve"


class HideEvent(EventBase):
    type: Literal["hide"] = "hide"
    characterId: Id | None = None
    transition: CharacterTransition = "dissolve"


class DialogueEvent(EventBase):
    type: Literal["dialogue"] = "dialogue"
    #: ``None`` is the narrator.
    speakerId: Id | None = None
    text: str = Field(default="", max_length=4000)
    #: Changes the speaker's expression for this line, when they are on stage.
    expression: ExpressionName = ""
    voiceAssetId: AssetId | None = None
    #: Characters per second; ``None`` uses the project's text speed.
    textSpeed: int | None = Field(default=None, ge=5, le=400)
    autoAdvance: bool = False


class ChoiceOption(Model):
    id: Id
    text: str = Field(default="", max_length=200)
    #: ``None`` continues with the next event of the same scene.
    target: Id | None = None
    #: Requirements: the option is only offered when every one holds.
    conditions: list[Condition] = Field(default_factory=list, max_length=10)
    #: Consequences, applied when the option is picked.
    effects: list[Effect] = Field(default_factory=list, max_length=10)
    note: str = Field(default="", max_length=1000)


class ChoiceEvent(EventBase):
    type: Literal["choice"] = "choice"
    prompt: str = Field(default="", max_length=300)
    options: list[ChoiceOption] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def unique_options(self) -> ChoiceEvent:
        if len({option.id for option in self.options}) != len(self.options):
            raise ValueError("Choice option ids must be unique")
        return self


class ConditionEvent(EventBase):
    type: Literal["condition"] = "condition"
    #: All must hold (AND). An empty list always holds.
    conditions: list[Condition] = Field(default_factory=list, max_length=10)
    thenTarget: Id | None = None
    elseTarget: Id | None = None


class SetEvent(EventBase):
    type: Literal["set"] = "set"
    variableId: Id | None = None
    op: Literal["set", "add", "subtract", "toggle"] = "set"
    value: Scalar | None = None


class JumpEvent(EventBase):
    type: Literal["jump"] = "jump"
    target: Id | None = None


class CallEvent(EventBase):
    """Plays another scene, then comes back here."""

    type: Literal["call"] = "call"
    target: Id | None = None


class ReturnEvent(EventBase):
    type: Literal["return"] = "return"


class MusicEvent(EventBase):
    type: Literal["music"] = "music"
    action: Literal["play", "stop"] = "play"
    assetId: AssetId | None = None
    assetHint: str = Field(default="", max_length=120)
    loop: bool = True
    volume: float = Field(default=0.8, ge=0, le=1)
    fade: float = Field(default=1.0, ge=0, le=10)


class SoundEvent(EventBase):
    type: Literal["sound"] = "sound"
    assetId: AssetId | None = None
    assetHint: str = Field(default="", max_length=120)
    volume: float = Field(default=1.0, ge=0, le=1)


class WaitEvent(EventBase):
    type: Literal["wait"] = "wait"
    seconds: float = Field(default=1.0, ge=0, le=30)


class EndingEvent(EventBase):
    type: Literal["ending"] = "ending"
    title: str = Field(default="The End", max_length=120)
    kind: Literal["normal", "good", "bad", "true", "secret"] = "normal"


Event = Annotated[
    Union[
        BackgroundEvent, ShowEvent, HideEvent, DialogueEvent, ChoiceEvent, ConditionEvent,
        SetEvent, JumpEvent, CallEvent, ReturnEvent, MusicEvent, SoundEvent, WaitEvent,
        EndingEvent,
    ],
    Field(discriminator="type"),
]
EVENT_TYPES = (
    "background", "show", "hide", "dialogue", "choice", "condition", "set", "jump", "call",
    "return", "music", "sound", "wait", "ending",
)


# -- entities ------------------------------------------------------------------------


class Scene(Model):
    id: Id
    name: str = Field(default="Untitled scene", max_length=120)
    #: Chapters are labels: their order is the order their scenes appear in.
    chapter: str = Field(default="", max_length=120)
    #: Where the story goes when the last event has played.
    next: Id | None = None
    events: list[Event] = Field(default_factory=list, max_length=2000)
    notes: str = Field(default="", max_length=4000)
    tags: list[Tag] = Field(default_factory=list, max_length=20)
    #: The story map position. ``None`` lets the map lay the scene out itself.
    position: Position | None = None
    source: SourceRef | None = None


class Expression(Model):
    name: Annotated[str, Field(pattern=r"^[a-z0-9_-]{1,40}$")]
    assetId: AssetId | None = None


class Character(Model):
    id: Id
    name: str = Field(default="New character", max_length=60)
    #: Shown in the dialogue box; empty uses ``name``.
    displayName: str = Field(default="", max_length=60)
    color: Color = "#7a5cc2"
    description: str = Field(default="", max_length=4000)
    personality: str = Field(default="", max_length=2000)
    voiceStyle: str = Field(default="", max_length=1000)
    defaultExpression: ExpressionName = "neutral"
    expressions: list[Expression] = Field(default_factory=list, max_length=40)
    defaultX: float = Field(default=0.5, ge=0, le=1)
    notes: str = Field(default="", max_length=4000)
    source: SourceRef | None = None

    @model_validator(mode="after")
    def unique_expressions(self) -> Character:
        if len({e.name for e in self.expressions}) != len(self.expressions):
            raise ValueError(f"Character {self.id} repeats an expression name")
        return self


class Variable(Model):
    id: Id
    #: Shown to authors and used for exports, which sanitise it.
    name: str = Field(default="flag", max_length=60)
    type: Literal["boolean", "integer", "float", "string", "enum"] = "integer"
    initial: Scalar = 0
    #: The allowed values of an ``enum``.
    options: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=30)
    description: str = Field(default="", max_length=500)


class Asset(Model):
    id: AssetId
    name: str = Field(default="asset", max_length=200)
    category: AssetCategory = "other"
    contentType: ContentType
    size: int = Field(default=0, ge=0, le=20_000_000)
    tags: list[Tag] = Field(default_factory=list, max_length=20)
    notes: str = Field(default="", max_length=2000)


class EventTemplate(Model):
    """A reusable event sequence. Inserting one copies it with fresh ids."""

    id: Id
    name: str = Field(default="Template", max_length=80)
    description: str = Field(default="", max_length=300)
    events: list[Event] = Field(default_factory=list, max_length=200)


# -- connected knowledge (metadata only) ---------------------------------------------
#
# File contents never enter the project. What is kept is enough to say that a document
# changed and which parts of the game came from it: a path, a fingerprint, a role.

KnowledgeRole = Literal["auto", "story", "character", "world", "location", "assets", "ignore"]
TruthField = Literal["profile", "personality", "dialogue-style", "sprites", "scenes"]


class KnowledgeFile(Model):
    path: str = Field(min_length=1, max_length=400)
    hash: str = Field(default="", max_length=80)
    size: int = Field(default=0, ge=0)
    modified: str = Field(default="", max_length=40)
    role: KnowledgeRole = "auto"
    entityId: Id | None = None
    truth: list[TruthField] = Field(default_factory=list, max_length=5)
    #: The fingerprint last imported, synced or deliberately ignored.
    syncedHash: str = Field(default="", max_length=80)


class KnowledgeSource(Model):
    id: Id
    name: str = Field(default="Documents", max_length=120)
    kind: Literal["folder", "files", "mcp"] = "folder"
    location: str = Field(default="", max_length=400)
    permission: Literal["read", "write"] = "read"
    enabled: bool = True
    lastSync: str = Field(default="", max_length=40)
    files: list[KnowledgeFile] = Field(default_factory=list, max_length=2000)


class Knowledge(Model):
    sources: list[KnowledgeSource] = Field(default_factory=list, max_length=20)


class ProjectMeta(Model):
    title: str = Field(default="Untitled visual novel", max_length=120)
    author: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=2000)
    version: str = Field(default="0.1.0", max_length=32)
    coverAssetId: AssetId | None = None
    template: str = Field(default="blank", max_length=40)
    createdAt: str = Field(default_factory=now, max_length=40)
    updatedAt: str = Field(default_factory=now, max_length=40)


class ProjectSettings(Model):
    startSceneId: Id | None = None
    textSpeed: int = Field(default=45, ge=5, le=400)
    #: Which side wins when connected documents and the project disagree.
    sourceOfTruth: Literal["documents", "project", "manual"] = "manual"
    #: What an AI agent may do without the author: never changed by an agent.
    agentPermission: Literal["read", "suggest", "edit", "full"] = "suggest"
    #: Whether excerpts of local documents may be sent to a cloud model at all.
    contextSource: Literal["local", "cloud"] = "local"


class Project(Model):
    format: Literal["decalove-project"] = SCHEMA_FORMAT
    version: Literal[1] = SCHEMA_VERSION
    #: Room for other kinds of game later; the visual novel is the first workflow.
    kind: Literal["visual-novel"] = "visual-novel"
    meta: ProjectMeta = Field(default_factory=ProjectMeta)
    settings: ProjectSettings = Field(default_factory=ProjectSettings)
    characters: list[Character] = Field(default_factory=list, max_length=100)
    variables: list[Variable] = Field(default_factory=list, max_length=200)
    assets: list[Asset] = Field(default_factory=list, max_length=1000)
    scenes: list[Scene] = Field(default_factory=list, max_length=500)
    templates: list[EventTemplate] = Field(default_factory=list, max_length=100)
    knowledge: Knowledge = Field(default_factory=Knowledge)

    @model_validator(mode="after")
    def unique_ids(self) -> Project:
        for label, items in (("scene", self.scenes), ("character", self.characters),
                             ("variable", self.variables), ("asset", self.assets),
                             ("template", self.templates), ("knowledge source", self.knowledge.sources)):
            ids = [item.id for item in items]
            if len(set(ids)) != len(ids):
                raise ValueError(f"Every {label} needs its own id")
        event_ids = [event.id for scene in self.scenes for event in scene.events]
        if len(set(event_ids)) != len(event_ids):
            raise ValueError("Every event needs its own id")
        return self


#: The largest serialised project storage accepts (a writing workspace allows 2 MB; a
#: game carries its whole cast and script). Well inside nginx's 12 MB request limit.
MAX_PROJECT_BYTES = 6_000_000


def dump(model: BaseModel) -> dict:
    return model.model_dump(mode="json")


# -- reading helpers shared by validation, tools and exports ------------------------


def find_scene(project: Project, scene_id: str | None) -> Scene | None:
    return next((s for s in project.scenes if s.id == scene_id), None) if scene_id else None


def find_character(project: Project, character_id: str | None) -> Character | None:
    return next((c for c in project.characters if c.id == character_id), None) if character_id else None


def find_variable(project: Project, variable_id: str | None) -> Variable | None:
    return next((v for v in project.variables if v.id == variable_id), None) if variable_id else None


def find_asset(project: Project, asset_id: str | None) -> Asset | None:
    return next((a for a in project.assets if a.id == asset_id), None) if asset_id else None


def find_event(project: Project, event_id: str) -> tuple[Scene, int] | None:
    for scene in project.scenes:
        for index, event in enumerate(scene.events):
            if event.id == event_id:
                return scene, index
    return None


def character_label(character: Character) -> str:
    return character.displayName.strip() or character.name.strip() or character.id


def scene_label(scene: Scene) -> str:
    return scene.name.strip() or scene.id


def outgoing(scene: Scene) -> list[dict]:
    """Every connection a scene makes, in event order, then its fall-through."""
    edges: list[dict] = []
    for event in scene.events:
        if isinstance(event, ChoiceEvent):
            for option in event.options:
                if option.target:
                    edges.append({"target": option.target, "kind": "choice", "label": option.text,
                                  "eventId": event.id, "optionId": option.id})
        elif isinstance(event, ConditionEvent):
            if event.thenTarget:
                edges.append({"target": event.thenTarget, "kind": "condition-true", "label": "true",
                              "eventId": event.id})
            if event.elseTarget:
                edges.append({"target": event.elseTarget, "kind": "condition-false", "label": "false",
                              "eventId": event.id})
        elif isinstance(event, (JumpEvent, CallEvent)) and event.target:
            edges.append({"target": event.target, "kind": event.type, "label": event.type,
                          "eventId": event.id})
    if scene.next:
        edges.append({"target": scene.next, "kind": "next", "label": "next"})
    return edges
