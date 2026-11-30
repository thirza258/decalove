"""DecaLove AI plans through the tool vocabulary; builds publish and package safely."""

import io
import json
import zipfile

from app.assets.png import encode_png
from app.editor.renpy import export_renpy, say_text
from app.editor.schema import Project, dump
from app.editor.templates import build_project

API = "/api/v1/editor"
PNG = encode_png(2, 2, [b"\x00\xff\x00" * 2] * 2)


class Provider:
    def __init__(self, payload, name="test-model"):
        self.payload, self.name, self.calls = payload, name, []

    async def complete_json(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def plan(**overrides):
    return {"summary": "Adds a rainy night after the rooftop.", "steps": ["Create the scene", "Link it"],
            "operations": [], "script": "", "references": [], "warnings": [], **overrides}


def create(client, template="traditional"):
    return client.post(f"{API}/projects", json={"template": template}).json()


def test_without_a_model_the_agent_says_so_and_everything_else_still_works(client):
    project = create(client)
    response = client.post(f"{API}/projects/{project['id']}/agent", json={"instruction": "Add a scene"})
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]
    assert client.get(f"{API}/status").json()["agent"] is False
    imported = client.post(f"{API}/projects/{project['id']}/import-document", json={
        "text": "## Library\nHana: Quiet in here.\n", "path": "story/ch2.md"})
    assert imported.status_code == 200 and imported.json()["actor"] == "Document importer"


def test_a_plan_becomes_a_reviewable_proposal_with_bad_calls_left_out(client):
    project = create(client)
    pid = project["id"]
    provider = Provider(plan(
        script="## Rainy Night\n[bg rooftop_rain]\nHana (sad): You stayed.\n[ending good: Rain]\n",
        operations=[{"tool": "scene_update", "args_json": json.dumps({"scene_id": "rooftop", "next": "Rainy Night"})},
                    {"tool": "scene_delete", "args_json": "{not json"},
                    {"tool": "dialogue_create", "args_json": json.dumps({"scene_id": "nowhere", "lines": [{"text": "x"}]})}],
        references=["story/chapter_02.md"]))
    client.app.state.runtime.writing.providers = [provider]
    response = client.post(f"{API}/projects/{pid}/agent", json={
        "instruction": "Add a rainy-night scene after the rooftop conversation.", "scene_id": "rooftop",
        "excerpts": [{"source": "My VN", "path": "story/chapter_02.md", "text": "It rains. Hana waits."}]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "proposal" and body["provider"] == "test-model"
    proposal = body["proposal"]
    assert proposal["status"] == "pending" and proposal["references"] == ["story/chapter_02.md"]
    assert any("Rainy Night" in line for line in proposal["lines"])
    assert any("not valid JSON" in warning for warning in proposal["warnings"])
    failed = [r for r in proposal["results"] if not r["ok"]]
    assert len(failed) == 1 and "No scene" in failed[0]["error"]
    # The model saw the excerpt as material, and the focused scene in script form.
    sent = provider.calls[0]["user"]
    assert "It rains. Hana waits." in sent and "## Rooftop {#rooftop}" in sent
    # Nothing changed until the author applies it.
    assert len(client.get(f"{API}/projects/{pid}").json()["data"]["scenes"]) == 3
    applied = client.post(f"{API}/projects/{pid}/proposals/{proposal['id']}/apply", json={"revision": 0})
    assert applied.status_code == 200, applied.text
    scenes = {s["id"]: s for s in applied.json()["data"]["scenes"]}
    assert scenes["rooftop"]["next"] == "rainy_night"
    assert applied.json()["history"]["actor"] == "DecaLove AI"
    activity = client.get(f"{API}/projects/{pid}/activity").json()["activity"]
    assert any(row["action"] == "knowledge_read" and "chapter_02.md" in row["summary"] for row in activity)


def test_a_plan_that_cannot_apply_falls_over_to_the_next_model(client):
    project = create(client)
    broken = Provider(plan(operations=[{"tool": "scene_delete", "args_json": '{"scene_id": "ghost"}'}]), "first")
    good = Provider(plan(script="## Epilogue\nThe end, for now.\n"), "second")
    client.app.state.runtime.writing.providers = [broken, good]
    body = client.post(f"{API}/projects/{project['id']}/agent", json={"instruction": "Add an epilogue"}).json()
    assert body["provider"] == "second" and broken.calls


def test_applying_after_the_project_moved_on_asks_for_a_fresh_review(client):
    project = create(client)
    pid = project["id"]
    client.app.state.runtime.writing.providers = [Provider(plan(script="## Extra\nMore.\n"))]
    proposal = client.post(f"{API}/projects/{pid}/agent", json={"instruction": "More"}).json()["proposal"]
    data = project["data"]
    data["meta"]["title"] = "Edited meanwhile"
    client.put(f"{API}/projects/{pid}", json={"revision": 0, "data": data})
    stale = client.post(f"{API}/projects/{pid}/proposals/{proposal['id']}/apply", json={"revision": 0})
    assert stale.status_code == 409
    fresh = client.get(f"{API}/projects/{pid}/proposals/{proposal['id']}").json()
    assert fresh["applicable"] >= 1 and "after" in fresh
    partial = client.post(f"{API}/projects/{pid}/proposals/{proposal['id']}/apply", json={"revision": 1, "include": [0]})
    assert partial.status_code == 200
    assert client.post(f"{API}/projects/{pid}/proposals/{proposal['id']}/reject").json()["status"] == "applied"


def test_analysis_mode_reports_findings_alongside_deterministic_facts(client):
    project = create(client, "mystery")
    client.app.state.runtime.writing.providers = [Provider({"summary": "Tight and fair.", "findings": [
        {"severity": "warning", "message": "The coat is never explained.", "references": ["coat_rack"]}]})]
    body = client.post(f"{API}/projects/{project['id']}/agent",
                       json={"instruction": "Find plot holes", "mode": "analyze"}).json()
    assert body["kind"] == "analysis" and body["findings"][0]["severity"] == "warning"
    assert body["facts"]["endings"]


def test_web_build_publishes_a_release_that_hides_the_project(client):
    project = create(client)
    pid = project["id"]
    used = client.post(f"{API}/projects/{pid}/assets?name=gate.png&category=background", content=PNG,
                       headers={"Content-Type": "image/png"}).json()["asset"]
    unused = client.post(f"{API}/projects/{pid}/assets?name=spare.png&category=cg",
                         content=encode_png(1, 1, [b"\x01\x02\x03"]), headers={"Content-Type": "image/png"}).json()["asset"]
    data = project["data"]
    data["assets"] = [used, unused]
    data["scenes"][0]["notes"] = "SECRET: the twist"
    data["scenes"][0]["events"][0] = {"id": data["scenes"][0]["events"][0]["id"], "type": "background",
                                      "assetId": used["id"], "note": "writer only"}
    client.put(f"{API}/projects/{pid}", json={"revision": 0, "data": data})
    built = client.post(f"{API}/projects/{pid}/builds", json={"target": "web"}).json()
    assert built["ok"] and built["url"].startswith("#/game?build=")
    assert [step["name"] for step in built["steps"]] == ["Validate", "Resolve assets", "Package", "Build"]
    published = client.get(f"{API}/builds/{built['id']}").json()
    text = json.dumps(published)
    assert "SECRET" not in text and "writer only" not in text and pid not in text
    assert [a["id"] for a in published["project"]["assets"]] == [used["id"]]
    assert client.get(f"{API}/builds/{built['id']}/assets/{used['id']}").content == PNG
    assert client.get(f"{API}/builds/{built['id']}/assets/{unused['id']}").status_code == 404


def test_validation_blocks_a_broken_build_unless_told_otherwise(client):
    project = create(client)
    pid = project["id"]
    data = project["data"]
    data["scenes"][0]["events"].append({"id": "lost", "type": "jump", "target": "deleted"})
    client.put(f"{API}/projects/{pid}", json={"revision": 0, "data": data})
    blocked = client.post(f"{API}/projects/{pid}/builds", json={"target": "web"}).json()
    assert blocked["ok"] is False and blocked["issues"][0]["code"] == "broken-target"
    forced = client.post(f"{API}/projects/{pid}/builds", json={"target": "web", "validate_story": False}).json()
    assert forced["ok"] is True


def test_renpy_build_is_a_downloadable_game_folder(client):
    project = create(client, "dating-sim")
    built = client.post(f"{API}/projects/{project['id']}/builds", json={"target": "renpy"}).json()
    assert built["ok"], built
    download = client.get(f"/api/v1{built['download']}")
    assert download.status_code == 200 and "attachment" in download.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(download.content)).namelist()
    assert any(name.endswith("game/script.rpy") for name in names)
    assert any(name.endswith("game/decalove.rpy") for name in names)
    script = zipfile.ZipFile(io.BytesIO(download.content)).read(next(n for n in names if n.endswith("script.rpy")))
    assert b"label start:" in script and b"menu:" in script


def test_renpy_export_cannot_be_turned_into_code_by_story_text():
    # The strings below are hostile *data*: the test proves the exporter escapes them so
    # they stay text in the generated game. Nothing here is ever executed.
    project = build_project("blank")
    hostile = 'He said "hi" [config.developer] {b}\n$ renpy.quit()'
    data = dump(project)
    data["characters"] = [{"id": "x-1", "name": 'Eve"); renpy.quit(); ("', "expressions": [{"name": "neutral"}]}]
    data["variables"] = [{"id": "v1", "name": "import os", "type": "string", "initial": '"); os.system("x'}]
    data["scenes"][0]["events"] = [
        {"id": "a", "type": "dialogue", "speakerId": "x-1", "text": hostile},
        {"id": "b", "type": "set", "variableId": "v1", "op": "set", "value": "\\\"; import os"},
        {"id": "c", "type": "choice", "prompt": "[pick]", "options": [{"id": "o", "text": "{w}Go\"", "target": None,
                                                                       "conditions": [{"variableId": "v1", "op": "==", "value": "a\nb"}]}]},
    ]
    files = export_renpy(Project.model_validate(data), {})
    script = files["game/script.rpy"].decode()
    defs = files["game/decalove.rpy"].decode()
    assert say_text(hostile) in script
    assert "\n    $ renpy.quit()" not in script
    assert 'Character("Eve\\"); renpy.quit(); (\\"",' in defs
    assert "default dl_var_import_os = " in defs
    assert "\n$ " not in defs
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("$ "):
            assert stripped.startswith("$ dl_var_")
