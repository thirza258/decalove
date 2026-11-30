"""Game Editor projects: templates, saving, assets, import/export and the shared schema."""

import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest

from app.assets.png import encode_png
from app.editor.schema import Project, dump
from app.editor.templates import TEMPLATES

API = "/api/v1/editor"
PNG = encode_png(2, 2, [b"\xff\x00\x00" * 2] * 2)
WAV = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 24
WEBP_LIKE = b"RIFF" + (36).to_bytes(4, "little") + b"WEBPVP8 " + b"\x00" * 24
SAMPLE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "editor" / "fixtures" / "sample-project.json"


def create(client, template="blank", **extra):
    response = client.post(f"{API}/projects", json={"template": template, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_every_template_creates_a_playable_project_without_errors(client):
    for template in TEMPLATES:
        project = create(client, template.id, title="My VN")
        assert project["revision"] == 0
        assert project["data"]["meta"]["title"] == "My VN"
        assert project["data"]["settings"]["startSceneId"]
        assert not [i for i in project["issues"] if i["severity"] == "error"], template.id
        assert project["stats"]["scenes"] == len(project["data"]["scenes"])
    assert client.post(f"{API}/projects", json={"template": "nope"}).status_code == 422


def test_save_is_revisioned_idempotent_and_reports_health(client):
    project = create(client, "dating-sim")
    path = f"{API}/projects/{project['id']}"
    data = project["data"]
    data["scenes"][0]["events"].append({"id": "jump_nowhere", "type": "jump", "target": "missing_scene", "note": ""})
    saved = client.put(path, json={"revision": 0, "data": data})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["revision"] == 1 and "data" not in body
    assert any(i["code"] == "broken-target" and i["eventId"] == "jump_nowhere" for i in body["issues"])
    # A retried save whose response was lost succeeds without a second revision.
    assert client.put(path, json={"revision": 0, "data": data}).json()["revision"] == 1
    data["meta"]["title"] = "Another tab"
    conflict = client.put(path, json={"revision": 0, "data": data})
    assert conflict.status_code == 409
    assert "changed elsewhere" in conflict.json()["detail"]
    head = client.get(f"{path}/head").json()
    assert head["revision"] == 1 and head["pendingProposals"] == 0


def test_schema_refuses_malformed_projects_but_accepts_unfinished_ones(client):
    project = create(client)
    path = f"{API}/projects/{project['id']}"
    data = project["data"]
    data["scenes"].append({**data["scenes"][0]})  # duplicate id
    assert client.put(path, json={"revision": 0, "data": data}).status_code == 422
    data["scenes"].pop()
    data["scenes"][0]["events"] = [{"id": "x", "type": "teleport"}]
    assert client.put(path, json={"revision": 0, "data": data}).status_code == 422
    # Unfinished is fine: a show event with nobody picked yet is a warning, not a refusal.
    data["scenes"][0]["events"] = [{"id": "s1", "type": "show"}]
    saved = client.put(path, json={"revision": 0, "data": data})
    assert saved.status_code == 200
    assert any(i["code"] == "character-unset" for i in saved.json()["issues"])


def test_assets_are_sniffed_deduplicated_and_scoped_to_their_project(client):
    project = create(client)
    other = create(client)
    upload = f"{API}/projects/{project['id']}/assets?name=classroom.png&category=background"
    first = client.post(upload, content=PNG, headers={"Content-Type": "image/png"})
    assert first.status_code == 200, first.text
    asset = first.json()["asset"]
    assert asset["id"].startswith("a_") and asset["category"] == "background" and not first.json()["duplicate"]
    again = client.post(upload, content=PNG, headers={"Content-Type": "image/png"})
    assert again.json()["duplicate"] is True and again.json()["asset"]["id"] == asset["id"]
    served = client.get(f"{API}/projects/{project['id']}/assets/{asset['id']}")
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in served.headers["content-security-policy"]
    assert client.get(f"{API}/projects/{other['id']}/assets/{asset['id']}").status_code == 404
    # A declared type is not evidence: WebP bytes are not a WAV, and text is not a PNG.
    wav_path = f"{API}/projects/{project['id']}/assets?name=a.wav&category=sound"
    assert client.post(wav_path, content=WEBP_LIKE, headers={"Content-Type": "audio/wav"}).status_code == 422
    assert client.post(wav_path, content=WAV, headers={"Content-Type": "audio/wav"}).status_code == 200
    ogg = client.post(f"{API}/projects/{project['id']}/assets?name=theme.ogg&category=music",
                      content=b"OggS" + b"\x00" * 40, headers={"Content-Type": "video/ogg"})
    assert ogg.status_code == 200 and ogg.json()["asset"]["contentType"] == "audio/ogg"
    assert client.post(upload, content=b"<svg/>", headers={"Content-Type": "image/svg+xml"}).status_code == 422
    assert client.post(upload, content=b"not a png", headers={"Content-Type": "image/png"}).status_code == 422


def test_validation_reports_missing_files_and_unused_assets(client):
    project = create(client)
    pid = project["id"]
    data = project["data"]
    stored = client.post(f"{API}/projects/{pid}/assets?name=bg.png&category=background", content=PNG,
                         headers={"Content-Type": "image/png"}).json()["asset"]
    ghost = {**stored, "id": "a_" + "9" * 20, "name": "ghost.png"}
    data["assets"] = [stored, ghost]
    data["scenes"][0]["events"] = [{"id": "bg", "type": "background", "assetId": ghost["id"]}]
    issues = client.put(f"{API}/projects/{pid}", json={"revision": 0, "data": data}).json()["issues"]
    codes = {(i["code"], i.get("assetId")) for i in issues}
    assert ("missing-asset", ghost["id"]) in codes
    assert ("unused-asset", stored["id"]) in codes


def test_duplicate_and_zip_round_trip_keep_story_and_assets(client):
    project = create(client, "mystery", title="Ashgrove")
    pid = project["id"]
    asset = client.post(f"{API}/projects/{pid}/assets?name=hall.png&category=background", content=PNG,
                        headers={"Content-Type": "image/png"}).json()["asset"]
    data = project["data"]
    data["assets"].append(asset)
    data["scenes"][0]["events"][0] = {"id": data["scenes"][0]["events"][0]["id"], "type": "background",
                                      "assetId": asset["id"]}
    client.put(f"{API}/projects/{pid}", json={"revision": 0, "data": data})

    copy = client.post(f"{API}/projects/{pid}/duplicate").json()
    assert copy["id"] != pid and copy["data"]["meta"]["title"] == "Ashgrove (copy)"
    assert client.get(f"{API}/projects/{copy['id']}/assets/{asset['id']}").content == PNG

    exported = client.get(f"{API}/projects/{pid}/export")
    assert exported.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(exported.content)).namelist()
    assert "ashgrove/project.json" in names and "ashgrove/story.dlv" in names
    assert any(name.startswith("ashgrove/scenes/") for name in names)
    assert any(name.startswith("ashgrove/assets/background/") for name in names)
    imported = client.post(f"{API}/projects/import", content=exported.content,
                           headers={"Content-Type": "application/zip"})
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["warnings"] == []
    original = client.get(f"{API}/projects/{pid}").json()["data"]
    assert [s["id"] for s in body["data"]["scenes"]] == [s["id"] for s in original["scenes"]]
    assert body["data"]["scenes"] == original["scenes"]
    assert client.get(f"{API}/projects/{body['id']}/assets/{asset['id']}").content == PNG


def test_import_refuses_archives_that_are_not_projects(client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", "hello")
    assert client.post(f"{API}/projects/import", content=buffer.getvalue()).status_code == 422
    assert client.post(f"{API}/projects/import", content=b"{not json").status_code == 422
    single = client.post(f"{API}/projects/import", content=json.dumps(dump(Project())).encode())
    assert single.status_code == 200


def test_unknown_projects_are_not_found(client):
    assert client.get(f"{API}/projects/{uuid4()}").status_code == 404
    assert client.get(f"{API}/projects/not-a-uuid").status_code == 422


@pytest.mark.skipif(not SAMPLE.exists(), reason="the web client's fixture is not in this checkout")
def test_the_web_clients_sample_project_round_trips_through_the_schema():
    """The client and server define the same schema: every field, every event kind."""
    sample = json.loads(SAMPLE.read_text())
    assert dump(Project.model_validate(sample)) == sample
    kinds = {event["type"] for scene in sample["scenes"] for event in scene["events"]}
    from app.editor.schema import EVENT_TYPES

    assert kinds == set(EVENT_TYPES)
