"""Project health: what is broken, unfinished or unreachable, said in an author's words.

One validator serves the editor's Project Health panel (issues come back with every
save), the MCP ``project_validate`` tool, the review of a change plan, and the build. An
issue never blocks saving; ``error`` issues block a build that asks to validate.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass

from app.editor.schema import (
    AUDIO_TYPES,
    IMAGE_TYPES,
    BackgroundEvent,
    CallEvent,
    ChoiceEvent,
    Condition,
    ConditionEvent,
    DialogueEvent,
    Effect,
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
    Variable,
    character_label,
    outgoing,
    scene_label,
)


@dataclass
class Issue:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    sceneId: str | None = None
    eventId: str | None = None
    characterId: str | None = None
    assetId: str | None = None
    variableId: str | None = None

    def as_dict(self) -> dict:
        return {key: value for key, value in asdict(self).items() if value is not None}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _value_fits(variable: Variable, value) -> bool:
    if variable.type == "boolean":
        return isinstance(value, bool)
    if variable.type == "integer":
        return _is_number(value) and float(value).is_integer()
    if variable.type == "float":
        return _is_number(value)
    if variable.type == "enum":
        return isinstance(value, str) and value in variable.options
    return isinstance(value, str)


def reachable_from(project: Project, start: str | None) -> set[str]:
    ids = {scene.id for scene in project.scenes}
    by_id = {scene.id: scene for scene in project.scenes}
    seen: set[str] = set()
    queue = deque([start] if start in ids else [])
    while queue:
        scene_id = queue.popleft()
        if scene_id in seen:
            continue
        seen.add(scene_id)
        for edge in outgoing(by_id[scene_id]):
            if edge["target"] in ids and edge["target"] not in seen:
                queue.append(edge["target"])
    return seen


def leaves_scene(scene: Scene) -> bool:
    """Whether every path through the scene's events ends somewhere deliberate.

    Flow continues past a choice option or a condition branch without a target, so only
    an unconditional jump, an ending, a return, or a choice/condition whose every branch
    leaves will stop it falling off the end.
    """
    for event in scene.events:
        if isinstance(event, (EndingEvent, ReturnEvent)):
            return True
        if isinstance(event, JumpEvent) and event.target:
            return True
        if isinstance(event, ChoiceEvent) and event.options and all(o.target for o in event.options):
            return True
        if isinstance(event, ConditionEvent) and event.thenTarget and event.elseTarget:
            return True
    return bool(scene.next)


def _loops_without_choice(project: Project) -> list[list[str]]:
    """Strongly connected groups of scenes the player can never leave or influence."""
    ids = {scene.id for scene in project.scenes}
    graph = {scene.id: [e["target"] for e in outgoing(scene) if e["target"] in ids] for scene in project.scenes}
    index_of: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    groups: list[list[str]] = []
    counter = 0

    # Iterative Tarjan: a long linear story must not hit Python's recursion limit.
    for root in graph:
        if root in index_of:
            continue
        work = [(root, 0)]
        while work:
            node, child = work.pop()
            if child == 0:
                index_of[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            if child < len(graph[node]):
                work.append((node, child + 1))
                target = graph[node][child]
                if target not in index_of:
                    work.append((target, 0))
                elif target in on_stack:
                    low[node] = min(low[node], index_of[target])
                continue
            if low[node] == index_of[node]:
                group = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    group.append(member)
                    if member == node:
                        break
                groups.append(group)
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])

    by_id = {scene.id: scene for scene in project.scenes}
    trapped = []
    for group in groups:
        cyclic = len(group) > 1 or group[0] in graph[group[0]]
        if not cyclic:
            continue
        members = [by_id[scene_id] for scene_id in group]
        steerable = any(isinstance(event, (ChoiceEvent, ConditionEvent, EndingEvent, ReturnEvent))
                        for scene in members for event in scene.events)
        if not steerable:
            trapped.append(sorted(group, key=lambda scene_id: [s.id for s in project.scenes].index(scene_id)))
    return trapped


def validate_project(project: Project, *, stored_assets: set[str] | None = None) -> list[dict]:
    issues: list[Issue] = []
    add = issues.append
    scenes = {scene.id: scene for scene in project.scenes}
    characters = {character.id: character for character in project.characters}
    variables = {variable.id: variable for variable in project.variables}
    assets = {asset.id: asset for asset in project.assets}
    used_assets: set[str] = set()

    if not project.scenes:
        add(Issue("no-scenes", "error", "The project has no scenes yet. Add a scene to start the story."))
    start = project.settings.startSceneId
    if project.scenes and not start:
        add(Issue("start-missing", "error", "Choose the scene the story starts with."))
    elif start and start not in scenes:
        add(Issue("start-missing", "error", "The start scene was deleted. Choose a new start scene."))

    for variable in project.variables:
        if not variable.name.strip() or not variable.name.replace("_", "a").isalnum() or variable.name[0].isdigit():
            add(Issue("variable-name", "warning",
                      f'Variable "{variable.name}" should use letters, digits and underscores, and not start with a digit.',
                      variableId=variable.id))
        if variable.type == "enum" and not variable.options:
            add(Issue("variable-type", "warning", f'Enum variable "{variable.name}" has no values to choose from.',
                      variableId=variable.id))
        elif not _value_fits(variable, variable.initial):
            add(Issue("variable-type", "warning",
                      f'Variable "{variable.name}" starts with a value that is not a {variable.type}.',
                      variableId=variable.id))

    def asset_ref(asset_id: str | None, kinds: tuple[str, ...], what: str, *, scene: Scene | None = None,
                  event_id: str | None = None, character_id: str | None = None) -> None:
        if not asset_id:
            return
        used_assets.add(asset_id)
        asset = assets.get(asset_id)
        where = {"sceneId": scene.id if scene else None, "eventId": event_id, "characterId": character_id}
        if asset is None:
            add(Issue("missing-asset", "error", f"{what} uses an asset that is no longer in the project.",
                      assetId=asset_id, **where))
        elif stored_assets is not None and asset_id not in stored_assets:
            add(Issue("missing-asset", "error", f'The file for "{asset.name}" is missing. Upload it again.',
                      assetId=asset_id, **where))
        elif asset.contentType not in kinds:
            kind = "an image" if kinds == IMAGE_TYPES else "an audio file"
            add(Issue("asset-kind", "error", f'{what} needs {kind}, but "{asset.name}" is not one.',
                      assetId=asset_id, **where))

    def scene_ref(target: str | None, scene: Scene, event_id: str | None, described: str) -> None:
        if target and target not in scenes:
            add(Issue("broken-target", "error", f"{described} points to a deleted scene.",
                      sceneId=scene.id, eventId=event_id))

    def check_variable_use(item: Condition | Effect | SetEvent, scene: Scene, event_id: str) -> None:
        variable = variables.get(item.variableId) if item.variableId else None
        if not item.variableId:
            add(Issue("variable-unset", "warning", "Pick the variable this step uses.", sceneId=scene.id,
                      eventId=event_id))
            return
        if variable is None:
            add(Issue("unknown-variable", "error",
                      f'Variable "{item.variableId}" is referenced but never created.',
                      sceneId=scene.id, eventId=event_id, variableId=item.variableId))
            return
        op = item.op
        if isinstance(item, Condition):
            if op in (">", ">=", "<", "<=") and variable.type not in ("integer", "float"):
                add(Issue("type-mismatch", "warning", f'"{variable.name}" is a {variable.type}; it cannot be compared with {op}.',
                          sceneId=scene.id, eventId=event_id, variableId=variable.id))
            elif not _value_fits(variable, item.value) and not (variable.type == "float" and _is_number(item.value)):
                add(Issue("type-mismatch", "warning", f'"{variable.name}" is compared with a value that is not a {variable.type}.',
                          sceneId=scene.id, eventId=event_id, variableId=variable.id))
            return
        if op in ("add", "subtract"):
            if variable.type not in ("integer", "float") or not _is_number(item.value):
                add(Issue("type-mismatch", "warning", f'Only numbers can be added to; "{variable.name}" is a {variable.type}.',
                          sceneId=scene.id, eventId=event_id, variableId=variable.id))
        elif op == "toggle":
            if variable.type != "boolean":
                add(Issue("type-mismatch", "warning", f'Only true/false variables can be toggled; "{variable.name}" is a {variable.type}.',
                          sceneId=scene.id, eventId=event_id, variableId=variable.id))
        elif item.value is None or not _value_fits(variable, item.value):
            add(Issue("type-mismatch", "warning", f'"{variable.name}" is set to a value that is not a {variable.type}.',
                      sceneId=scene.id, eventId=event_id, variableId=variable.id))

    shown: set[str] = set()
    called: set[str] = set()
    for scene in project.scenes:
        label = scene_label(scene)
        if not scene.name.strip():
            add(Issue("scene-name", "warning", "A scene has no name.", sceneId=scene.id))
        if not scene.events:
            add(Issue("empty-scene", "warning", f'Scene "{label}" has no events yet.', sceneId=scene.id))
        scene_ref(scene.next, scene, None, f'Scene "{label}"')
        for event in scene.events:
            if isinstance(event, BackgroundEvent):
                asset_ref(event.assetId, IMAGE_TYPES, "A background", scene=scene, event_id=event.id)
                if not event.assetId:
                    wanted = f' "{event.assetHint}"' if event.assetHint else ""
                    add(Issue("asset-needed", "warning", f"Background{wanted} in \"{label}\" needs an image.",
                              sceneId=scene.id, eventId=event.id))
            elif isinstance(event, (MusicEvent, SoundEvent)):
                is_stop = isinstance(event, MusicEvent) and event.action == "stop"
                asset_ref(event.assetId, AUDIO_TYPES, "A music cue" if isinstance(event, MusicEvent) else "A sound",
                          scene=scene, event_id=event.id)
                if not event.assetId and not is_stop:
                    wanted = f' "{event.assetHint}"' if event.assetHint else ""
                    add(Issue("asset-needed", "warning", f"Audio{wanted} in \"{label}\" needs a file.",
                              sceneId=scene.id, eventId=event.id))
            elif isinstance(event, (ShowEvent, HideEvent)):
                if not event.characterId:
                    add(Issue("character-unset", "warning", f'Pick who this step shows or hides in "{label}".',
                              sceneId=scene.id, eventId=event.id))
                elif event.characterId not in characters:
                    add(Issue("missing-character", "error", f'"{label}" uses a character that was deleted.',
                              sceneId=scene.id, eventId=event.id, characterId=event.characterId))
                elif isinstance(event, ShowEvent):
                    shown.add(event.characterId)
                    character = characters[event.characterId]
                    names = {e.name for e in character.expressions}
                    if event.expression and names and event.expression not in names:
                        add(Issue("missing-expression", "warning",
                                  f'{character_label(character)} has no "{event.expression}" expression.',
                                  sceneId=scene.id, eventId=event.id, characterId=character.id))
            elif isinstance(event, DialogueEvent):
                if not event.text.strip():
                    add(Issue("empty-dialogue", "warning", f'A line in "{label}" is empty.', sceneId=scene.id,
                              eventId=event.id))
                if event.speakerId and event.speakerId not in characters:
                    add(Issue("missing-character", "error", f'A line in "{label}" is spoken by a deleted character.',
                              sceneId=scene.id, eventId=event.id, characterId=event.speakerId))
                elif event.speakerId and event.expression:
                    character = characters[event.speakerId]
                    names = {e.name for e in character.expressions}
                    if names and event.expression not in names:
                        add(Issue("missing-expression", "warning",
                                  f'{character_label(character)} has no "{event.expression}" expression.',
                                  sceneId=scene.id, eventId=event.id, characterId=character.id))
                asset_ref(event.voiceAssetId, AUDIO_TYPES, "A voice line", scene=scene, event_id=event.id)
            elif isinstance(event, ChoiceEvent):
                if not event.options:
                    add(Issue("empty-choice", "error", f'A choice in "{label}" has no options.', sceneId=scene.id,
                              eventId=event.id))
                for option in event.options:
                    text = option.text.strip() or "an option"
                    if not option.text.strip():
                        add(Issue("empty-option", "warning", f'A choice in "{label}" has an option with no text.',
                                  sceneId=scene.id, eventId=event.id))
                    scene_ref(option.target, scene, event.id, f'Choice "{text}"')
                    for condition in option.conditions:
                        check_variable_use(condition, scene, event.id)
                    for effect in option.effects:
                        check_variable_use(effect, scene, event.id)
            elif isinstance(event, ConditionEvent):
                if not event.conditions:
                    add(Issue("empty-condition", "warning", f'A condition in "{label}" has nothing to check.',
                              sceneId=scene.id, eventId=event.id))
                for condition in event.conditions:
                    check_variable_use(condition, scene, event.id)
                scene_ref(event.thenTarget, scene, event.id, "A condition's true branch")
                scene_ref(event.elseTarget, scene, event.id, "A condition's false branch")
            elif isinstance(event, SetEvent):
                check_variable_use(event, scene, event.id)
            elif isinstance(event, (JumpEvent, CallEvent)):
                if not event.target:
                    add(Issue("target-unset", "warning", f'A {event.type} in "{label}" has no destination.',
                              sceneId=scene.id, eventId=event.id))
                scene_ref(event.target, scene, event.id, f"A {event.type}")
                if isinstance(event, CallEvent) and event.target:
                    called.add(event.target)

    for character in project.characters:
        for expression in character.expressions:
            asset_ref(expression.assetId, IMAGE_TYPES, f"{character_label(character)}'s {expression.name} sprite",
                      character_id=character.id)
        if character.id in shown and not any(e.assetId for e in character.expressions):
            add(Issue("character-no-sprite", "warning", f'Character "{character_label(character)}" has no default sprite.',
                      characterId=character.id))
    asset_ref(project.meta.coverAssetId, IMAGE_TYPES, "The project cover")

    reachable = reachable_from(project, start)
    if start in scenes:
        for scene in project.scenes:
            if scene.id in reachable:
                continue
            ending = next((e for e in scene.events if isinstance(e, EndingEvent)), None)
            if ending is not None:
                add(Issue("unreachable-ending", "warning", f'Ending "{ending.title}" is unreachable.', sceneId=scene.id))
            else:
                add(Issue("unreachable-scene", "warning", f'Scene "{scene_label(scene)}" can never be reached.',
                          sceneId=scene.id))
    for scene in project.scenes:
        if scene.events and not leaves_scene(scene) and scene.id not in called:
            add(Issue("dead-end", "warning", f'Scene "{scene_label(scene)}" has no outgoing connection.',
                      sceneId=scene.id))
    for group in _loops_without_choice(project):
        names = " → ".join(scene_label(scenes[scene_id]) for scene_id in group)
        add(Issue("endless-loop", "warning", f"{names} loop forever without a choice.", sceneId=group[0]))

    if project.scenes and not any(isinstance(e, EndingEvent) for s in project.scenes for e in s.events):
        add(Issue("no-ending", "info", "The story has no ending yet. Add an ending event where it should finish."))
    for asset in project.assets:
        if asset.id not in used_assets:
            add(Issue("unused-asset", "info", f'"{asset.name}" is not used anywhere.', assetId=asset.id))

    order = {"error": 0, "warning": 1, "info": 2}
    return [issue.as_dict() for issue in sorted(issues, key=lambda i: order[i.severity])]


def project_stats(project: Project, issues: list[dict]) -> dict:
    """The numbers the dashboard shows, including how finished the story is.

    A scene counts as complete when it has content, goes somewhere deliberate (or ends
    the story) and has no error or warning of its own.
    """
    troubled = {issue.get("sceneId") for issue in issues if issue["severity"] != "info" and issue.get("sceneId")}
    complete = sum(1 for scene in project.scenes
                   if scene.events and scene.id not in troubled and (leaves_scene(scene) or any(
                       isinstance(e, EndingEvent) for e in scene.events)))
    events = [event for scene in project.scenes for event in scene.events]
    dialogue = [event for event in events if isinstance(event, DialogueEvent)]
    return {
        "scenes": len(project.scenes),
        "chapters": len(dict.fromkeys(scene.chapter for scene in project.scenes if scene.chapter)),
        "characters": len(project.characters),
        "dialogueLines": len(dialogue),
        "words": sum(len(event.text.split()) for event in dialogue),
        "choices": sum(1 for event in events if isinstance(event, ChoiceEvent)),
        "endings": sum(1 for event in events if isinstance(event, EndingEvent)),
        "variables": len(project.variables),
        "assets": len(project.assets),
        "backgrounds": sum(1 for asset in project.assets if asset.category == "background"),
        "music": sum(1 for asset in project.assets if asset.category == "music"),
        "completion": round(100 * complete / len(project.scenes)) if project.scenes else 0,
        "errors": sum(1 for issue in issues if issue["severity"] == "error"),
        "warnings": sum(1 for issue in issues if issue["severity"] == "warning"),
    }
