"""The editor's tool vocabulary, validator, DecaLove Script and change history."""

import pytest

from app.editor.schema import Project, dump
from app.editor.script import import_character_doc, import_script, project_script, read_character_doc
from app.editor.templates import build_project
from app.editor.tools import diff_projects, read_tool, revert_changes, run_plan, summarize_diff
from app.editor.validation import project_stats, validate_project


def plan(project, *ops):
    return run_plan(project, [{"tool": tool, "args": args} for tool, args in ops])


def codes(project):
    return {issue["code"] for issue in validate_project(project)}


def test_a_plan_can_create_scenes_that_refer_to_each_other_before_they_exist():
    outcome = plan(Project(),
                   ("character_create", {"name": "Alice", "expressions": ["neutral", "angry"]}),
                   ("scene_create", {"name": "Rooftop", "events": [
                       {"type": "dialogue", "speaker": "Alice", "text": "Up here."},
                       {"type": "choice", "prompt": "Well?", "options": [
                           {"text": "Stay", "target": "Rainy Night"}, {"text": "Leave"}]}]}),
                   ("scene_create", {"name": "Rainy Night", "events": [
                       {"type": "show", "characterId": "alice", "expression": "angry", "position": "left"},
                       {"type": "ending", "title": "Wet", "kind": "bad"}]}))
    assert all(result.ok for result in outcome.results), [r.error for r in outcome.results]
    project = outcome.project
    rooftop, night = project.scenes
    assert project.settings.startSceneId == rooftop.id
    assert rooftop.events[1].options[0].target == night.id
    assert rooftop.events[0].speakerId == "alice"
    assert night.events[0].x == 0.28
    assert "broken-target" not in codes(project)


def test_failing_calls_are_reported_and_skipped_without_touching_the_rest():
    project = build_project("traditional")
    outcome = plan(project,
                   ("dialogue_create", {"scene_id": "nowhere", "lines": [{"text": "Hi"}]}),
                   ("dialogue_create", {"scene_id": "school_gate", "lines": [{"speaker": "Nobody", "text": "?"}]}),
                   ("event_create", {"scene_id": "school_gate", "event": {"type": "explode"}}),
                   ("project_validate", {}),
                   ("dialogue_create", {"scene_id": "School Gate", "lines": [{"speaker": "hana", "text": "Wait!"}]}))
    assert [r.ok for r in outcome.results] == [False, False, False, False, True]
    assert "No scene" in outcome.results[0].error
    assert "character_create" in outcome.results[1].error
    assert "Read-only" in outcome.results[3].error
    assert outcome.project.scenes[0].events[-1].text == "Wait!"
    assert len(project.scenes[0].events) + 1 == len(outcome.project.scenes[0].events)


def test_colliding_ids_are_renamed_and_later_references_follow():
    project = build_project("traditional")
    outcome = plan(project,
                   ("scene_create", {"id": "school_gate", "name": "Second Gate"}),
                   ("dialogue_create", {"scene_id": "school_gate_2", "lines": [{"text": "A new gate."}]}))
    assert outcome.results[0].result["scene_id"] == "school_gate_2"
    assert outcome.results[1].ok
    assert project.scenes[0].name == "School Gate"


def test_assets_are_matched_by_name_or_kept_as_a_hint():
    project = Project.model_validate({**dump(Project()), "assets": [
        {"id": "a_" + "1" * 20, "name": "rooftop_sunset.png", "category": "background", "contentType": "image/png"},
        {"id": "a_" + "2" * 20, "name": "theme.ogg", "category": "music", "contentType": "audio/ogg"}]})
    outcome = plan(project, ("scene_create", {"name": "Roof", "events": [
        {"type": "background", "asset": "Rooftop Sunset"}, {"type": "music", "asset": "theme"},
        {"type": "background", "asset": "harbour at dawn"}]}))
    events = outcome.project.scenes[0].events
    assert events[0].assetId == "a_" + "1" * 20 and events[1].assetId == "a_" + "2" * 20
    assert events[2].assetId is None and events[2].assetHint == "harbour at dawn"
    found = read_tool(outcome.project, "asset_find", {"query": "rooftop at sunset"})
    assert found["matches"][0]["name"] == "rooftop_sunset.png"


def test_deleting_a_scene_clears_every_link_and_revert_restores_it():
    project = build_project("dating-sim")
    target = project.scenes[2].id  # Mina's Route
    outcome = plan(project, ("scene_delete", {"scene_id": target}))
    after = outcome.project
    assert target not in {s.id for s in after.scenes}
    assert "broken-target" not in codes(after)
    restored, conflicts = revert_changes(after, outcome.before, outcome.after)
    assert conflicts == []
    assert dump(restored) == dump(project)


def test_revert_refuses_to_discard_later_edits_unless_forced():
    project = build_project("traditional")
    outcome = plan(project, ("dialogue_create", {"scene_id": "classroom", "lines": [{"text": "Bell."}]}))
    edited = plan(outcome.project, ("scene_update", {"scene_id": "classroom", "name": "Homeroom"})).project
    _, conflicts = revert_changes(edited, outcome.before, outcome.after)
    assert conflicts == ["scene:classroom"]
    forced, _ = revert_changes(edited, outcome.before, outcome.after, force=True)
    assert forced.scenes[1].name == "Classroom"


def test_updates_merge_fields_and_rename_a_character_everywhere():
    project = build_project("traditional")
    line = next(e for e in project.scenes[0].events if e.type == "dialogue" and e.speakerId)
    outcome = plan(project,
                   ("event_update", {"event_id": line.id, "changes": {"text": "New words", "expression": "happy"}}),
                   ("character_update", {"character_id": "Hana", "display_name": "Hana Mori"}),
                   ("choice_connect", {"event_id": next(e.id for e in project.scenes[0].events if e.type == "choice"),
                                       "option_index": 1, "target": "Classroom"}))
    assert all(r.ok for r in outcome.results), [r.error for r in outcome.results]
    updated = outcome.project
    changed = next(e for e in updated.scenes[0].events if e.id == line.id)
    assert (changed.text, changed.expression, changed.speakerId) == ("New words", "happy", line.speakerId)
    assert "Hana (happy): New words" in project_script(updated)
    assert updated.characters[0].displayName == "Hana Mori"
    choice = next(e for e in updated.scenes[0].events if e.type == "choice")
    assert choice.options[1].target == "classroom"
    lines = summarize_diff(diff_projects(project, updated))
    assert any("character" in text for text in lines) and any("Change" in text for text in lines)


def test_validator_finds_the_problems_authors_need_to_know_about():
    project = Project.model_validate({**dump(Project()), "settings": {**dump(Project())["settings"], "startSceneId": "a"},
        "variables": [{"id": "trust", "name": "trust", "type": "integer", "initial": 0}],
        "characters": [{"id": "bob", "name": "Bob", "expressions": [{"name": "neutral"}]}],
        "scenes": [
            {"id": "a", "name": "A", "next": "b", "events": [
                {"id": "1", "type": "show", "characterId": "bob", "expression": "furious"},
                {"id": "2", "type": "choice", "options": [{"id": "o", "text": "Talk to Bob", "target": "gone"}]},
                {"id": "3", "type": "set", "variableId": "affection", "op": "add", "value": 1},
                {"id": "4", "type": "set", "variableId": "trust", "op": "toggle"}]},
            {"id": "b", "name": "B", "next": "c", "events": [{"id": "5", "type": "dialogue", "text": "Loop"}]},
            {"id": "c", "name": "C", "next": "b", "events": [{"id": "6", "type": "dialogue", "text": "Again"}]},
            {"id": "d", "name": "Lost", "events": [{"id": "7", "type": "ending", "title": "Bad Ending"}]},
            {"id": "e", "name": "Dead end", "events": [{"id": "8", "type": "dialogue", "text": "…"}]},
        ]})
    issues = validate_project(project)
    found = {i["code"] for i in issues}
    assert {"broken-target", "unknown-variable", "type-mismatch", "missing-expression", "character-no-sprite",
            "unreachable-ending", "dead-end", "endless-loop"} <= found
    messages = " ".join(i["message"] for i in issues)
    assert 'Choice "Talk to Bob" points to a deleted scene.' in messages
    assert 'Variable "affection" is referenced but never created.' in messages
    assert 'Ending "Bad Ending" is unreachable.' in messages
    assert 'Character "Bob" has no default sprite.' in messages
    stats = project_stats(project, issues)
    assert stats["scenes"] == 5 and 0 <= stats["completion"] < 100


@pytest.mark.parametrize("template", ["adventure", "kinetic", "mystery", "rpg-dialogue"])
def test_decalove_script_round_trips_a_whole_story(template):
    project = build_project(template)
    script = project_script(project)
    again = run_plan(Project(), import_script(Project(), script).ops).project
    assert [s.name for s in again.scenes] == [s.name for s in project.scenes]
    assert [len(s.events) for s in again.scenes] == [len(s.events) for s in project.scenes]
    assert project_script(again) == script


def test_prose_imports_as_narration_and_labels_are_not_speakers():
    reading = import_script(Project(), "## Morning\nNote: the door is locked.\nThen she said: nothing at all.\n"
                                       "> Alice: this is quoted narration.\nALICE: Shouted line!\n", path="story/ch1.md")
    outcome = run_plan(Project(), reading.ops)
    events = outcome.project.scenes[0].events
    assert [e.speakerId for e in events] == [None, None, None, "alice"]
    assert events[2].text == "Alice: this is quoted narration."
    assert outcome.project.characters[0].name == "Alice"
    assert outcome.project.scenes[0].source.path == "story/ch1.md"


def test_reimporting_a_changed_document_updates_its_scenes_instead_of_duplicating():
    first = import_script(Project(), "## One\nHello.\n## Two\nBye.\n", path="story.md")
    project = run_plan(Project(), first.ops).project
    second = import_script(project, "## One\nHello again.\n## Three\nNew.\n", path="story.md", replace_from_source=True)
    tools = [op["tool"] for op in second.ops]
    assert tools == ["scene_update", "scene_create", "scene_delete"]
    synced = run_plan(project, second.ops).project
    assert [s.name for s in synced.scenes] == ["One", "Three"]
    assert synced.scenes[0].events[0].text == "Hello again."


def test_character_sheets_become_characters_and_respect_source_of_truth():
    sheet = "# Alice\nA transfer student.\n\n## Personality\nCurious, blunt.\n\n## Speech\nShort sentences.\n\n" \
            "## Expressions\n- happy\n- sad (crying)\n\nColor: #aa3355\n"
    read = read_character_doc(sheet, "characters/alice.md")
    assert read["name"] == "Alice" and read["personality"] == "Curious, blunt." and read["color"] == "#aa3355"
    assert read["expressions"] == ["happy", "sad"]
    project = run_plan(Project(), import_character_doc(Project(), sheet, path="characters/alice.md").ops).project
    alice = project.characters[0]
    assert alice.voiceStyle == "Short sentences." and [e.name for e in alice.expressions] == ["neutral", "happy", "sad"]
    changed = sheet.replace("Curious, blunt.", "Patient.").replace("A transfer student.", "Rewritten.")
    reading = import_character_doc(project, changed, path="characters/alice.md", truth=["personality"])
    updated = run_plan(project, reading.ops).project.characters[0]
    assert updated.personality == "Patient." and updated.description == "A transfer student."


def test_preview_and_analysis_read_the_story_without_a_model():
    project = build_project("rpg-dialogue")
    lines = read_tool(project, "project_preview", {"max_lines": 30})["lines"]
    assert lines[0] == "== Shop ==" and any(line.startswith("[Choice]") for line in lines)
    assert any(line.startswith("[Ending") for line in lines)
    analysis = read_tool(project, "story_analyze", {})
    assert analysis["endings"] and all(e["reachable"] for e in analysis["endings"])
    graph = read_tool(project, "story_graph", {})
    assert {edge["kind"] for edge in graph["edges"]} >= {"choice", "next"}
    hits = read_tool(project, "project_search", {"query": "bridge"})["results"]
    assert hits and hits[0]["kind"] == "dialogue"


@pytest.mark.parametrize("bad", [{"tool": "scene_create", "args": {"name": "x" * 500}},
                                 {"tool": "scene_create", "args": {"name": "ok", "surprise": 1}},
                                 {"tool": "nope", "args": {}}, {"args": {}}])
def test_malformed_calls_explain_themselves(bad):
    outcome = run_plan(Project(), [bad])
    assert not outcome.results[0].ok and outcome.results[0].error
