"""DecaLove Script: a plain-text way to write a visual novel, and its reader.

The same reader turns a story document into scenes (the offline document importer),
lets an MCP client write a whole scene in one call, and lets the Game Agent answer in
prose a person could have typed. It produces *tool calls*, never project data directly,
so everything it creates goes through the same checks as every other change.

    # Chapter 1                          a chapter
    ## School Gate {#gate}               a scene (the id is optional)
    [bg school_gate fade]                background, by asset name
    [show alice happy left]              character enters / changes
    [music morning_theme]                music ([music stop] stops it)
    Alice (happy): You came!             dialogue, with an optional expression
    The bell rings somewhere above us.   narration
    ? What do you say?                   a choice ...
    * Wave back -> Classroom             ... its options, with a destination,
    * Say nothing [if courage < 2] {courage += 1}   requirements and effects
    [set courage += 1]  [if courage >= 3 -> Rooftop | Library]
    [jump Rooftop]  [call Flashback]  [return]  [wait 2]  [ending good: Together]
    @next Classroom                      where the scene goes when it ends

Anything unrecognised is narration, so ordinary prose imports as a kinetic novel.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field

from app.editor.schema import (
    POSITIONS,
    BackgroundEvent,
    CallEvent,
    ChoiceEvent,
    ConditionEvent,
    DialogueEvent,
    EndingEvent,
    HideEvent,
    JumpEvent,
    MusicEvent,
    Project,
    ReturnEvent,
    Scene,
    SetEvent,
    ShowEvent,
    SoundEvent,
    WaitEvent,
    character_label,
    find_asset,
    find_character,
    find_scene,
    find_variable,
    scene_label,
)

MAX_SCRIPT_CHARS = 200_000
MAX_LINE = 300
#: Words that end in a colon in prose without anybody speaking.
NOT_SPEAKERS = {
    "note", "notes", "setting", "location", "time", "scene", "chapter", "summary", "todo", "act",
    "date", "place", "warning", "tip", "example", "author", "title", "pov", "mood", "goal", "theme",
}
PALETTE = ["#c2547a", "#3f7fbf", "#4f9a6a", "#b07a2a", "#7a5cc2", "#2f9a9a", "#c0623a", "#5a6c8a"]
_CONDITION = re.compile(r"^\s*([A-Za-z_][\w]*)\s*(==|!=|>=|<=|>|<|=)\s*(.+?)\s*$")
_EFFECT = re.compile(r"^\s*([A-Za-z_][\w]*)\s*(\+=|-=|=)\s*(.+?)\s*$")
_SPOKEN = re.compile(r"^\**([^\W\d_][\w .'’-]{0,40}?)\**(?:\s*\(([\w -]{1,40})\))?\s*\**:\**\s+(.+)$")


def spoken_line(line: str) -> re.Match | None:
    """``Name (mood): words`` -- unless the "name" is a label or ordinary prose."""
    match = _SPOKEN.match(line)
    if not match:
        return None
    name = match.group(1).strip()
    words = name.split()
    if name.lower() in NOT_SPEAKERS or not words or len(words) > 3 or any(w[0].islower() for w in words):
        return None
    return match


def slugify(text: str, fallback: str = "item") -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")[:40]
    if not slug:
        return fallback
    return f"{fallback}_{slug}" if slug[0].isdigit() else slug


def parse_value(raw: str):
    raw = raw.strip()
    lowered = raw.lower()
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?\d*\.\d+", raw):
        return float(raw)
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1][:200]
    return raw[:200]


def _value_text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _split_long(text: str, limit: int = MAX_LINE) -> list[str]:
    """Splits a prose paragraph into box-sized lines at sentence boundaries."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return [text] if text else []
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    lines, current = [], ""
    for sentence in sentences:
        while len(sentence) > limit:  # one enormous sentence: cut at a space
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            if current:
                lines.append(current)
                current = ""
            lines.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > limit:
            lines.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        lines.append(current)
    return lines


@dataclass
class ParsedScene:
    name: str
    chapter: str
    explicit_id: str | None = None
    next: str | None = None
    events: list[dict] = field(default_factory=list)
    open_choice: dict | None = None


@dataclass
class ScriptImport:
    """Tool calls that turn a document into game content, with what needs a person."""

    ops: list[dict]
    warnings: list[str]
    scenes: list[str]
    characters: list[str]
    variables: list[str]


class ScriptReader:
    def __init__(self, project: Project, *, path: str = "", source_id: str = "", chapter: str = ""):
        self.project = project
        self.path = path
        self.source_id = source_id
        self.chapter = chapter
        self.scenes: list[ParsedScene] = []
        self.warnings: list[str] = []
        self.speakers: dict[str, dict] = {}  # lower name -> {"name", "expressions"}
        self.variables: dict[str, dict] = {}  # lower name -> {"name", "type", "initial"}

    # -- scenes and lines -------------------------------------------------------

    def scene(self) -> ParsedScene:
        if not self.scenes:
            stem = self.path.rsplit("/", 1)[-1].rsplit(".", 1)[0] if self.path else ""
            name = stem.replace("_", " ").replace("-", " ").strip().title() or "Opening"
            self.scenes.append(ParsedScene(name=name[:120], chapter=self.chapter))
        return self.scenes[-1]

    def add(self, event: dict) -> None:
        scene = self.scene()
        if event["type"] != "choice":
            scene.open_choice = None
        if len(scene.events) < 2000:
            scene.events.append(event)

    def speaker(self, name: str, expression: str = "") -> str:
        name = name.strip().strip("*").replace("_", " ").strip()
        key = name.lower()
        existing = next((c for c in self.project.characters
                         if key in (c.name.lower(), c.displayName.lower(), c.id.lower().replace("_", " "))), None)
        if existing is not None:
            if expression and expression not in {e.name for e in existing.expressions}:
                entry = self.speakers.setdefault(existing.name.lower(), {"name": existing.name, "expressions": [],
                                                                         "existing": existing.id})
                if expression not in entry["expressions"]:
                    entry["expressions"].append(expression)
            return existing.id
        display = name.title() if name.isupper() or name.islower() else name
        entry = self.speakers.setdefault(display.lower(), {"name": display, "expressions": []})
        if expression and expression not in entry["expressions"]:
            entry["expressions"].append(expression)
        return display

    def variable(self, name: str, value=None) -> str:
        existing = find_variable(self.project, name) or next(
            (v for v in self.project.variables if v.name.lower() == name.lower()), None)
        if existing is not None:
            return existing.id
        entry = self.variables.setdefault(name.lower(), {"name": name, "type": None})
        if value is not None and entry["type"] is None:
            if isinstance(value, bool):
                entry.update(type="boolean", initial=False)
            elif isinstance(value, int):
                entry.update(type="integer", initial=0)
            elif isinstance(value, float):
                entry.update(type="float", initial=0.0)
            else:
                entry.update(type="string", initial="")
        return slugify(name, "var")

    def conditions(self, text: str) -> list[dict]:
        found = []
        for part in re.split(r"\s+(?:and|&&)\s+|\s*,\s*", text.strip()):
            if not part.strip():
                continue
            match = _CONDITION.match(part)
            if match:
                name, op, raw = match.groups()
                value = parse_value(raw)
                found.append({"variableId": self.variable(name, value), "op": "==" if op == "=" else op,
                              "value": value})
            elif re.fullmatch(r"\s*(not\s+|!)?([A-Za-z_]\w*)\s*", part):
                negated, name = re.fullmatch(r"\s*(not\s+|!)?([A-Za-z_]\w*)\s*", part).groups()
                found.append({"variableId": self.variable(name, True), "op": "==", "value": not negated})
            else:
                self.warnings.append(f"Could not read the condition “{part.strip()}”.")
        return found[:10]

    def effects(self, text: str) -> list[dict]:
        found = []
        for part in re.split(r"\s*[,;]\s*", text.strip()):
            if not part:
                continue
            toggle = re.fullmatch(r"\s*toggle\s+([A-Za-z_]\w*)\s*", part)
            if toggle:
                found.append({"variableId": self.variable(toggle.group(1), True), "op": "toggle", "value": None})
                continue
            match = _EFFECT.match(part)
            if not match:
                self.warnings.append(f"Could not read the effect “{part}”.")
                continue
            name, op, raw = match.groups()
            value = parse_value(raw)
            found.append({"variableId": self.variable(name, value),
                          "op": {"+=": "add", "-=": "subtract", "=": "set"}[op], "value": value})
        return found[:10]

    # -- commands ------------------------------------------------------------------

    def command(self, body: str) -> None:
        words = body.split()
        if not words:
            return
        verb, rest = words[0].lower(), body[len(words[0]):].strip()
        if verb in ("bg", "background", "scene"):
            parts = rest.split()
            transition = next((p for p in parts[1:] if p in ("none", "fade", "dissolve", "slide-left", "slide-right")),
                              "fade")
            duration = next((float(p) for p in parts[1:] if re.fullmatch(r"\d*\.?\d+", p)), 0.5)
            self.add({"type": "background", "asset": parts[0] if parts else "", "transition": transition,
                      "duration": min(duration, 10)})
        elif verb == "show":
            parts = rest.split()
            if not parts:
                return
            name, x, flip, expression = parts[0], None, False, ""
            for index, part in enumerate(parts[1:], 1):
                lowered = part.lower()
                if lowered in POSITIONS:
                    x = POSITIONS[lowered]
                elif lowered == "at" and index + 1 < len(parts) and re.fullmatch(r"\d*\.?\d+", parts[index + 1]):
                    x = max(0.0, min(1.0, float(parts[index + 1])))
                elif lowered == "flip":
                    flip = True
                elif re.fullmatch(r"[a-z0-9_-]{1,40}", lowered) and not expression and not re.fullmatch(r"\d*\.?\d+", lowered):
                    expression = lowered
            event = {"type": "show", "characterId": self.speaker(name, expression), "expression": expression,
                     "flip": flip}
            if x is not None:
                event["x"] = x
            self.add(event)
        elif verb == "hide":
            if rest:
                self.add({"type": "hide", "characterId": self.speaker(rest.split()[0])})
        elif verb == "music":
            if rest.lower() in ("stop", "off", ""):
                self.add({"type": "music", "action": "stop"})
            else:
                self.add({"type": "music", "action": "play", "asset": rest.split()[0]})
        elif verb == "stop" and rest.lower().startswith("music"):
            self.add({"type": "music", "action": "stop"})
        elif verb in ("sound", "sfx"):
            if rest:
                self.add({"type": "sound", "asset": rest.split()[0]})
        elif verb in ("wait", "pause"):
            seconds = float(rest) if re.fullmatch(r"\d*\.?\d+", rest) else 1.0
            self.add({"type": "wait", "seconds": min(seconds, 30)})
        elif verb in ("set", "toggle"):
            for effect in self.effects(body if verb == "toggle" else rest):
                self.add({"type": "set", **effect})
        elif verb == "if":
            condition, _, branches = rest.partition("->")
            then_target, _, else_target = branches.partition("|")
            self.add({"type": "condition", "conditions": self.conditions(condition),
                      "thenTarget": then_target.strip() or None, "elseTarget": else_target.strip() or None})
        elif verb in ("jump", "goto"):
            self.add({"type": "jump", "target": rest or None})
        elif verb == "call":
            self.add({"type": "call", "target": rest or None})
        elif verb == "return":
            self.add({"type": "return"})
        elif verb in ("ending", "end"):
            kind, title = "normal", rest
            match = re.match(r"^(normal|good|bad|true|secret)\s*:\s*(.*)$", rest, re.IGNORECASE)
            if match:
                kind, title = match.group(1).lower(), match.group(2)
            self.add({"type": "ending", "kind": kind, "title": (title or "The End")[:120]})
        elif verb == "next":
            self.scene().next = rest or None
        elif verb == "choice":
            self.choice(rest)
        else:
            self.warnings.append(f"Unknown command [{body[:60]}] was kept as a note.")
            self.add({"type": "wait", "seconds": 0, "note": f"[{body[:200]}]"})

    def choice(self, prompt: str) -> None:
        choice = {"type": "choice", "prompt": prompt.strip()[:300], "options": []}
        self.add(choice)
        self.scene().open_choice = choice

    def option(self, text: str) -> None:
        scene = self.scene()
        if scene.open_choice is None or len(scene.open_choice["options"]) >= 8:
            self.choice("")
        conditions, effects = [], []
        requirement = re.search(r"\[if\s+([^\]]+)\]", text)
        if requirement:
            conditions = self.conditions(requirement.group(1))
            text = text.replace(requirement.group(0), "")
        consequence = re.search(r"\{([^}]+)\}", text)
        if consequence:
            effects = self.effects(consequence.group(1))
            text = text.replace(consequence.group(0), "")
        label, _, target = text.partition("->")
        scene.open_choice["options"].append({
            "text": label.strip()[:200], "target": target.strip() or None,
            "conditions": conditions, "effects": effects,
        })

    # -- the reader ----------------------------------------------------------------

    def read(self, text: str) -> None:
        paragraph: list[str] = []
        lines = text.replace("\r\n", "\n").split("\n")
        # The deepest heading level is a scene and the one above it a chapter, so
        # "# Book / ## Chapter / ### Scene" and "# Chapter / ## Scene" both read right.
        levels = sorted({len(m.group(1)) for m in (re.match(r"^(#{1,6})\s+\S", l.strip()) for l in lines) if m})
        scene_level = levels[-1] if levels else 2
        chapter_level = levels[-2] if len(levels) > 1 else None

        def flush() -> None:
            if paragraph:
                for line in _split_long(" ".join(paragraph)):
                    self.add({"type": "dialogue", "speakerId": None, "text": line})
                paragraph.clear()

        def prose(line: str) -> None:
            # Hard-wrapped prose joins into one paragraph; a line that finishes a
            # sentence is a beat of its own, as it is in a script.
            if paragraph and re.search(r"[.!?…\"”’)\]]$", paragraph[-1]):
                flush()
            paragraph.append(line)

        for raw in lines:
            line = raw.strip()
            if not line or re.fullmatch(r"<!--.*-->", line) or line.startswith("//") or re.fullmatch(r"[-*_]{3,}", line):
                flush()
                continue
            heading = re.match(r"^(#{1,6})\s+(.*)$", line)
            if heading:
                flush()
                level, title = len(heading.group(1)), heading.group(2).strip()
                explicit = re.search(r"\{#([A-Za-z0-9_-]{1,64})\}\s*$", title)
                if explicit:
                    title = title[:explicit.start()].strip()
                title = re.sub(r"^(scene|chapter)\s*[:\-–—]\s*", "", title, flags=re.IGNORECASE) or title
                if level != scene_level:
                    if level == chapter_level:
                        self.chapter = title[:120]
                    continue  # a document title above the chapters
                self.scenes.append(ParsedScene(name=title[:120] or "Untitled scene", chapter=self.chapter,
                                               explicit_id=explicit.group(1) if explicit else None))
                continue
            if line.startswith("@next"):
                flush()
                self.scene().next = line[5:].strip() or None
                continue
            command = re.fullmatch(r"\[([^\]]+)\]", line)
            if command:
                flush()
                self.command(command.group(1).strip())
                continue
            if line.startswith("?"):
                flush()
                self.choice(line[1:].strip())
                continue
            option = re.match(r"^[*+-]\s+(.*)$", line)
            if option and (self.scenes and self.scene().open_choice is not None or "->" in line):
                flush()
                self.option(option.group(1))
                continue
            if option:
                line = option.group(1)
            if line.startswith(">"):  # quoted: always narration, whatever it looks like
                prose(line.lstrip("> ").strip())
                continue
            spoken = spoken_line(line)
            if spoken:
                flush()
                name, expression, said = spoken.groups()
                expression = slugify(expression, "") if expression else ""
                said = said.strip()
                if len(said) >= 2 and said[0] in "\"“" and said[-1] in "\"”":
                    said = said[1:-1]
                for chunk in _split_long(said, 4000):
                    self.add({"type": "dialogue", "speakerId": self.speaker(name, expression),
                              "expression": expression, "text": chunk})
                continue
            prose(line)
        flush()

    # -- turning the reading into tool calls ---------------------------------------

    def to_import(self, *, replace_from_source: bool) -> ScriptImport:
        ops: list[dict] = []
        new_characters, new_variables = [], []
        colours = iter(PALETTE[len(self.project.characters) % len(PALETTE):] + PALETTE)
        for entry in self.speakers.values():
            if entry.get("existing"):
                character = find_character(self.project, entry["existing"])
                names = [e.name for e in character.expressions] + entry["expressions"]
                ops.append({"tool": "character_update", "args": {
                    "character_id": character.id, "expressions": list(dict.fromkeys(names))[:40]}})
                continue
            new_characters.append(entry["name"])
            expressions = list(dict.fromkeys(["neutral", *entry["expressions"]]))[:40]
            ops.append({"tool": "character_create", "args": {
                "id": slugify(entry["name"], "character"), "name": entry["name"][:60],
                "color": next(colours, "#7a5cc2"), "expressions": expressions,
                "source": {"sourceId": self.source_id, "path": self.path} if self.path else None}})
        for entry in self.variables.values():
            new_variables.append(entry["name"])
            kind = entry.get("type") or "boolean"
            ops.append({"tool": "variable_create", "args": {
                "id": slugify(entry["name"], "var"), "name": entry["name"][:60], "type": kind,
                "initial": entry.get("initial", False)}})

        previous = [s for s in self.project.scenes if replace_from_source and s.source is not None
                    and s.source.path == self.path and (not self.source_id or s.source.sourceId == self.source_id)]
        matched: set[str] = set()
        names = []
        for parsed in self.scenes:
            if parsed.open_choice is not None and not parsed.open_choice["options"]:
                self.warnings.append(f"A choice in “{parsed.name}” has no options yet.")
            names.append(parsed.name)
            source = {"sourceId": self.source_id, "path": self.path, "section": parsed.name} if self.path else None
            existing = next((s for s in previous if s.id not in matched and (
                s.id == parsed.explicit_id or s.name.lower() == parsed.name.lower())), None)
            if existing is not None:
                matched.add(existing.id)
                ops.append({"tool": "scene_update", "args": {
                    "scene_id": existing.id, "name": parsed.name, "chapter": parsed.chapter,
                    "next": parsed.next, "events": parsed.events, "source": source}})
            else:
                ops.append({"tool": "scene_create", "args": {
                    "id": parsed.explicit_id or slugify(parsed.name, "scene"), "name": parsed.name,
                    "chapter": parsed.chapter, "next": parsed.next, "events": parsed.events, "source": source}})
        for scene in previous:
            if scene.id not in matched:
                ops.append({"tool": "scene_delete", "args": {"scene_id": scene.id}})
        return ScriptImport(ops=ops, warnings=list(dict.fromkeys(self.warnings)), scenes=names,
                            characters=new_characters, variables=new_variables)


def import_script(project: Project, text: str, *, path: str = "", source_id: str = "", chapter: str = "",
                  replace_from_source: bool = False) -> ScriptImport:
    if len(text) > MAX_SCRIPT_CHARS:
        raise ValueError("Import at most 200,000 characters at a time (about one long chapter).")
    reader = ScriptReader(project, path=path, source_id=source_id, chapter=chapter)
    reader.read(text)
    if not reader.scenes:
        raise ValueError("Nothing to import: the document has no scenes, dialogue or narration.")
    return reader.to_import(replace_from_source=replace_from_source)


# -- character documents ---------------------------------------------------------

_SECTIONS = (
    ("personality", ("personality", "traits", "temperament", "character", "nature")),
    ("voiceStyle", ("voice", "speech", "dialogue", "style", "speaks", "manner")),
    ("expressions", ("expressions", "emotions", "sprites", "poses")),
    ("description", ("appearance", "description", "look", "background", "bio", "about", "summary",
                     "overview", "history", "role")),
)


def read_character_doc(text: str, path: str = "") -> dict:
    """Reads a character sheet: a name, a description, and the sections authors write."""
    name = ""
    fields: dict[str, list[str]] = {"description": [], "personality": [], "voiceStyle": [], "expressions": []}
    color = None
    current = "description"
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            title = heading.group(2).strip()
            if len(heading.group(1)) == 1 and not name:
                name = title
                continue
            lowered = title.lower()
            current = next((key for key, words in _SECTIONS if any(w in lowered for w in words)), "description")
            continue
        labelled = re.match(r"^\**(name|colou?r)\**\s*:\s*(.+)$", line, re.IGNORECASE)
        if labelled:
            if labelled.group(1).lower() == "name" and not name:
                name = labelled.group(2).strip()
            elif labelled.group(1).lower() != "name":
                hex_value = re.search(r"#[0-9a-fA-F]{6}", labelled.group(2))
                color = hex_value.group(0) if hex_value else color
            continue
        if not line:
            continue
        if current == "expressions":
            for item in re.split(r"\s*,\s*", re.sub(r"^[*+-]\s+", "", line)):
                slug = slugify(item.split(":")[0].split("(")[0], "")
                if slug and slug not in fields["expressions"]:
                    fields["expressions"].append(slug)
        else:
            fields[current].append(line)
    if not name:
        stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0] if path else "Character"
        name = stem.replace("_", " ").replace("-", " ").title()
    result = {
        "name": name[:60],
        "description": "\n".join(fields["description"])[:4000],
        "personality": "\n".join(fields["personality"])[:2000],
        "voiceStyle": "\n".join(fields["voiceStyle"])[:1000],
        "expressions": fields["expressions"][:40],
    }
    if color:
        result["color"] = color
    return result


def import_character_doc(project: Project, text: str, *, path: str, source_id: str = "",
                         truth: list[str] | None = None) -> ScriptImport:
    sheet = read_character_doc(text, path)
    truth = truth or ["profile", "personality", "dialogue-style", "sprites"]
    existing = next((c for c in project.characters if c.source is not None and c.source.path == path), None) or next(
        (c for c in project.characters if c.name.lower() == sheet["name"].lower()), None)
    args: dict = {}
    if "profile" in truth:
        args["description"] = sheet["description"]
        if "color" in sheet:
            args["color"] = sheet["color"]
    if "personality" in truth:
        args["personality"] = sheet["personality"]
    if "dialogue-style" in truth:
        args["voice_style"] = sheet["voiceStyle"]
    source = {"sourceId": source_id, "path": path}
    if existing is not None:
        if "sprites" in truth and sheet["expressions"]:
            known = [e.name for e in existing.expressions]
            args["expressions"] = list(dict.fromkeys(known + sheet["expressions"]))[:40]
        op = {"tool": "character_update", "args": {"character_id": existing.id, "source": source, **args}}
        return ScriptImport(ops=[op], warnings=[], scenes=[], characters=[], variables=[])
    expressions = list(dict.fromkeys(["neutral", *sheet["expressions"]]))[:40]
    op = {"tool": "character_create", "args": {"id": slugify(sheet["name"], "character"), "name": sheet["name"],
                                               "expressions": expressions, "source": source, **args}}
    return ScriptImport(ops=[op], warnings=[], scenes=[], characters=[sheet["name"]], variables=[])


# -- writing a project back out as script ----------------------------------------


def describe_event(project: Project, event) -> str:
    """One readable line, for diffs, search results, activity and transcripts."""
    def who(character_id):
        character = find_character(project, character_id)
        return character_label(character) if character else (character_id or "someone")

    def where(scene_id):
        scene = find_scene(project, scene_id)
        return scene_label(scene) if scene else (scene_id or "(continue)")

    def asset_name(asset_id, hint=""):
        asset = find_asset(project, asset_id)
        return asset.name if asset else (hint or "(none)")

    if isinstance(event, DialogueEvent):
        return f"{who(event.speakerId) if event.speakerId else 'Narration'}: {event.text}"
    if isinstance(event, ChoiceEvent):
        options = " / ".join(f"{o.text} → {where(o.target)}" for o in event.options)
        return f"Choice{': ' + event.prompt if event.prompt else ''} [{options}]"
    if isinstance(event, BackgroundEvent):
        return f"Background: {asset_name(event.assetId, event.assetHint)} ({event.transition})"
    if isinstance(event, ShowEvent):
        return f"Show {who(event.characterId)}{' (' + event.expression + ')' if event.expression else ''}"
    if isinstance(event, HideEvent):
        return f"Hide {who(event.characterId)}"
    if isinstance(event, MusicEvent):
        return "Stop music" if event.action == "stop" else f"Music: {asset_name(event.assetId, event.assetHint)}"
    if isinstance(event, SoundEvent):
        return f"Sound: {asset_name(event.assetId, event.assetHint)}"
    if isinstance(event, WaitEvent):
        return f"Wait {event.seconds:g}s"
    if isinstance(event, SetEvent):
        variable = find_variable(project, event.variableId)
        name = variable.name if variable else (event.variableId or "?")
        return f"Set {name} {event.op} {_value_text(event.value) if event.value is not None else ''}".strip()
    if isinstance(event, ConditionEvent):
        checks = _conditions_text(project, event.conditions) or "always"
        return f"If {checks} → {where(event.thenTarget)} | {where(event.elseTarget)}"
    if isinstance(event, (JumpEvent, CallEvent)):
        return f"{event.type.title()} → {where(event.target)}"
    if isinstance(event, ReturnEvent):
        return "Return"
    if isinstance(event, EndingEvent):
        return f"Ending ({event.kind}): {event.title}"
    return event.type


def _target_text(project: Project, scene_id: str | None) -> str:
    scene = find_scene(project, scene_id)
    return scene.id if scene else (scene_id or "")


def _conditions_text(project: Project, conditions) -> str:
    parts = []
    for condition in conditions:
        variable = find_variable(project, condition.variableId)
        parts.append(f"{variable.name if variable else condition.variableId} {condition.op} {_value_text(condition.value)}")
    return " and ".join(parts)


def _effects_text(project: Project, effects) -> str:
    parts = []
    for effect in effects:
        variable = find_variable(project, effect.variableId)
        name = variable.name if variable else effect.variableId
        if effect.op == "toggle":
            parts.append(f"toggle {name}")
        else:
            symbol = {"set": "=", "add": "+=", "subtract": "-="}[effect.op]
            parts.append(f"{name} {symbol} {_value_text(effect.value)}")
    return ", ".join(parts)


def scene_script(project: Project, scene: Scene) -> list[str]:
    def speaker(character_id):
        character = find_character(project, character_id)
        return character.name if character else (character_id or "Someone")

    def asset_token(asset_id, hint):
        asset = find_asset(project, asset_id)
        if asset is not None:
            return re.sub(r"\s+", "_", asset.name)
        return re.sub(r"\s+", "_", hint) or "none"

    lines = [f"## {scene_label(scene)} {{#{scene.id}}}"]
    previous = None
    for event in scene.events:
        if isinstance(event, DialogueEvent) and not event.speakerId and isinstance(previous, DialogueEvent) \
                and not previous.speakerId:
            lines.append("")  # keeps two narration beats from reading back as one paragraph
        previous = event
        if isinstance(event, DialogueEvent):
            text = " ".join(event.text.split())
            if event.speakerId:
                mood = f" ({event.expression})" if event.expression else ""
                lines.append(f"{speaker(event.speakerId)}{mood}: {text}")
            else:
                plain = not re.match(r"^[\[?*@#>/+-]", text) and not spoken_line(text)
                lines.append(text if plain else f"> {text}")
        elif isinstance(event, BackgroundEvent):
            lines.append(f"[bg {asset_token(event.assetId, event.assetHint)} {event.transition}]")
        elif isinstance(event, ShowEvent):
            position = next((name for name, x in POSITIONS.items() if abs(x - event.x) < 0.01), None)
            where = position or f"at {event.x:g}"
            mood = f" {event.expression}" if event.expression else ""
            lines.append(f"[show {re.sub(r'\s+', '_', speaker(event.characterId))}{mood} {where}{' flip' if event.flip else ''}]")
        elif isinstance(event, HideEvent):
            lines.append(f"[hide {re.sub(r'\s+', '_', speaker(event.characterId))}]")
        elif isinstance(event, MusicEvent):
            lines.append("[music stop]" if event.action == "stop" else f"[music {asset_token(event.assetId, event.assetHint)}]")
        elif isinstance(event, SoundEvent):
            lines.append(f"[sound {asset_token(event.assetId, event.assetHint)}]")
        elif isinstance(event, WaitEvent):
            lines.append(f"[wait {event.seconds:g}]")
        elif isinstance(event, SetEvent):
            variable = find_variable(project, event.variableId)
            name = variable.name if variable else (event.variableId or "flag")
            if event.op == "toggle":
                lines.append(f"[toggle {name}]")
            else:
                symbol = {"set": "=", "add": "+=", "subtract": "-="}[event.op]
                lines.append(f"[set {name} {symbol} {_value_text(event.value if event.value is not None else 0)}]")
        elif isinstance(event, ConditionEvent):
            branches = _target_text(project, event.thenTarget)
            if event.elseTarget:
                branches += f" | {_target_text(project, event.elseTarget)}"
            lines.append(f"[if {_conditions_text(project, event.conditions) or 'true'} -> {branches}]")
        elif isinstance(event, ChoiceEvent):
            lines.append(f"? {event.prompt}".rstrip())
            for option in event.options:
                line = f"* {option.text}"
                if option.target:
                    line += f" -> {_target_text(project, option.target)}"
                if option.conditions:
                    line += f" [if {_conditions_text(project, option.conditions)}]"
                if option.effects:
                    line += f" {{{_effects_text(project, option.effects)}}}"
                lines.append(line)
        elif isinstance(event, (JumpEvent, CallEvent)):
            lines.append(f"[{event.type} {_target_text(project, event.target)}]")
        elif isinstance(event, ReturnEvent):
            lines.append("[return]")
        elif isinstance(event, EndingEvent):
            lines.append(f"[ending {event.kind}: {event.title}]")
    if scene.next:
        lines.append(f"@next {_target_text(project, scene.next)}")
    return lines


def project_script(project: Project, scene_ids: list[str] | None = None) -> str:
    chapter = None
    lines: list[str] = []
    for scene in project.scenes:
        if scene_ids is not None and scene.id not in scene_ids:
            continue
        if scene.chapter != chapter and scene.chapter:
            lines += ["", f"# {scene.chapter}"]
        chapter = scene.chapter
        lines += ["", *scene_script(project, scene)]
    return "\n".join(lines).strip() + "\n"
