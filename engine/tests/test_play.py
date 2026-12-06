"""Offline play through the engine core: no network, no keys, no services."""

from __future__ import annotations

import json
import zipfile

import pytest

from engine.core import EngineError
from engine.tests.conftest import answer, read_to_decision, reopen


async def new_game(core, **kw) -> str:
    out = await core.game_create(kw.get("name", "Kai"), kw.get("pronouns", "they/them"), "warm", "single", None,
                                 kw.get("title", ""))
    return out["state"]["game_id"]


async def test_health_reports_offline_local_only_engine(core):
    health = await core.health()
    assert health["narrator"] == "scripted (offline)"
    assert health["privacy"] == "local-only"
    assert health["storage"] == "sqlite"
    assert health["secret_store"] == "file"


async def test_authored_opening_plays_immediately_and_offers_the_static_choice(core):
    game_id = await new_game(core)
    first = await core.next_batch(game_id, limit=20, wait_ms=0, after_index=None)
    assert first["status"] == "ready" and first["steps"], "the opening must not wait for a model"
    shown, decision = await read_to_decision(core, game_id)
    assert decision is not None
    assert decision["index"] == 14, "the static opening's choice is server index 14"
    assert len(decision["next_choices"]) >= 2


async def test_choices_and_free_text_continue_the_story(core):
    game_id = await new_game(core)
    _, decision = await read_to_decision(core, game_id)
    await answer(core, game_id, decision)
    shown, second = await read_to_decision(core, game_id)
    assert shown, "an answered choice must produce new scenes"
    assert second is not None and second["index"] > decision["index"]
    out = await answer(core, game_id, second, text="I ask Hana what she is reading.")
    assert out["intent"]["action"]
    shown, third = await read_to_decision(core, game_id)
    assert third is not None and third["index"] > second["index"]


async def test_asking_for_more_while_a_decision_is_open_offers_it_again(core):
    game_id = await new_game(core)
    _, decision = await read_to_decision(core, game_id)
    # Drain whatever the batch delivered past the decision, as a careless client would.
    for _ in range(3):
        out = await core.next_batch(game_id, limit=20, wait_ms=0, after_index=None)
    assert out["status"] == "awaiting_player"
    assert out["steps"][0]["step_id"] == decision["step_id"]
    state = (await core.game_get(game_id))["state"]
    pending = state["pending"]
    assert not pending or pending["status"] not in ("queued", "running"), \
        "the story must not run on without the player's answer"
    assert state["current_step_index"] < 20 + decision["index"]


async def test_restart_resumes_at_the_read_position_with_the_open_decision(core):
    game_id = await new_game(core)
    _, decision = await read_to_decision(core, game_id)
    before = (await core.game_get(game_id))["state"]
    core = await reopen(core)
    try:
        resumed = await core.resume(game_id)
        assert resumed["state"]["current_step_index"] == before["current_step_index"]
        assert resumed["state"]["characters"] == before["characters"]
        assert resumed["read_index"] == decision["index"]
        assert resumed["decision"]["step_id"] == decision["step_id"]
        assert resumed["decision_seen"] is True
        assert [s["index"] for s in resumed["unread"]] == list(range(decision["index"] + 1,
                                                                    before["current_step_index"] + 1))
        await answer(core, game_id, resumed["decision"])
        shown, nxt = await read_to_decision(core, game_id)
        assert shown and nxt is not None
    finally:
        await core.close()


async def test_relationships_and_memories_survive_restart(core):
    game_id = await new_game(core)
    for _ in range(3):
        _, decision = await read_to_decision(core, game_id)
        await answer(core, game_id, decision)
    _, decision = await read_to_decision(core, game_id)
    state = (await core.game_get(game_id))["state"]
    memories = await core.memories.for_game(game_id)
    core = await reopen(core)
    try:
        again = (await core.game_get(game_id))["state"]
        assert again["characters"] == state["characters"]
        assert again["world"] == state["world"]
        assert len(await core.memories.for_game(game_id)) == len(memories)
        history = await core.history(game_id, 2000)
        assert history["lines"], "the backlog survives a restart"
    finally:
        await core.close()


async def test_save_load_rewinds_and_keeps_a_safety_save(core):
    game_id = await new_game(core)
    _, decision = await read_to_decision(core, game_id)
    save = (await core.save_create(game_id, "manual", "At the first choice"))["save"]
    await answer(core, game_id, decision)
    await read_to_decision(core, game_id)
    moved = (await core.game_get(game_id))["state"]["current_step_index"]
    assert moved > save["step_index"]
    loaded = await core.save_load(save["id"])
    assert loaded["state"]["current_step_index"] == save["step_index"]
    assert loaded["read_index"] == decision["index"]
    assert loaded["decision"]["step_id"] == decision["step_id"]
    slots = {s["slot"] for s in await core.saves.list(game_id)}
    assert "before-load" in slots, "loading never silently discards where the player was"
    # The rewound story plays on.
    await answer(core, game_id, loaded["decision"])
    shown, _ = await read_to_decision(core, game_id)
    assert shown


async def test_quick_save_is_one_rolling_slot_and_manual_saves_accumulate(core):
    game_id = await new_game(core)
    await read_to_decision(core, game_id)
    for _ in range(3):
        await core.save_create(game_id, "quick", "")
        await core.save_create(game_id, "manual", "")
    slots = [s["slot"] for s in await core.saves.list(game_id)]
    assert slots.count("quick") == 1
    assert slots.count("manual") == 3


async def test_export_import_round_trip_makes_an_independent_copy(core, tmp_path):
    game_id = await new_game(core, title="Rainy library")
    _, decision = await read_to_decision(core, game_id)
    await answer(core, game_id, decision)
    await read_to_decision(core, game_id)
    path = tmp_path / "out" / "story.dlstory"
    exported = await core.export_story(game_id, str(path), False)
    assert path.exists() and exported["path"] == str(path)
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        blob = b"".join(archive.read(n) for n in archive.namelist())
    assert manifest["format"] == "decalove-story"
    assert b"Bearer" not in blob and b"sk-" not in blob

    imported = await core.import_story(str(path))
    copy = imported["game_id"]
    assert copy != game_id
    original = (await core.game_get(game_id))["state"]
    clone = (await core.game_get(copy))["state"]
    assert clone["current_step_index"] == original["current_step_index"]
    assert clone["characters"] == original["characters"]
    titles = {i["game_id"]: i["title"] for i in (await core.library_list("", "title", False))["items"]}
    assert titles[copy] == "Rainy library"
    # The copy plays on its own.
    resumed = await core.resume(copy)
    if resumed["decision"]:
        await answer(core, copy, resumed["decision"])
    shown, _ = await read_to_decision(core, copy)
    assert shown
    assert (await core.game_get(game_id))["state"]["current_step_index"] == original["current_step_index"]


@pytest.mark.parametrize("name", ["../evil.png", "assets/../../x.png", "/etc/passwd", "assets/a/b.png", "script.py"])
async def test_import_refuses_path_traversal_and_unexpected_files(core, tmp_path, name):
    game_id = await new_game(core)
    await read_to_decision(core, game_id)
    good = tmp_path / "good.dlstory"
    await core.export_story(game_id, str(good), False)
    bad = tmp_path / "bad.dlstory"
    with zipfile.ZipFile(good) as src, zipfile.ZipFile(bad, "w") as dst:
        for item in src.namelist():
            dst.writestr(item, src.read(item))
        dst.writestr(name, b"x")
    with pytest.raises(EngineError) as info:
        await core.import_story(str(bad))
    assert info.value.code == -32602
    assert not (tmp_path / "evil.png").exists()


async def test_import_refuses_damaged_or_foreign_files(core, tmp_path):
    junk = tmp_path / "junk.dlstory"
    junk.write_bytes(b"not a zip")
    with pytest.raises(EngineError):
        await core.import_story(str(junk))
    foreign = tmp_path / "foreign.dlstory"
    with zipfile.ZipFile(foreign, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"format": "other", "version": 1}))
        archive.writestr("rows.json", "{}")
    with pytest.raises(EngineError):
        await core.import_story(str(foreign))


async def test_library_search_sort_pin_archive_and_confirmed_delete(core):
    a = await new_game(core, title="Alpha")
    b = await new_game(core, title="Beta")
    await core.library_update(b, pinned=True)
    items = (await core.library_list("", "title", False))["items"]
    assert [i["game_id"] for i in items][:1] == [b], "pinned stories sort first"
    assert [i["title"] for i in (await core.library_list("alp", "title", False))["items"]] == ["Alpha"]
    await core.library_update(a, archived=True)
    assert a not in [i["game_id"] for i in (await core.library_list("", "title", False))["items"]]
    assert a in [i["game_id"] for i in (await core.library_list("", "title", True))["items"]]
    await core.save_create(a, "manual", "")
    await core.game_delete(a)
    with pytest.raises(EngineError) as info:
        await core.game_get(a)
    assert info.value.code == -32004
    assert await core.saves.list(a) == []


async def test_endless_mode_never_sets_an_ending_gate(core):
    await core.settings_update({"story": {"endings": "endless"}}, {})
    assert core.rt.settings.ENDING_MIN_STEPS >= 10**9


async def test_new_game_plus_starts_a_fresh_story_with_the_same_player(core):
    game_id = await new_game(core, name="Rin", title="First run")
    out = await core.new_game_plus(game_id)
    state = out["state"]
    assert state["game_id"] != game_id
    assert state["player"]["name"] == "Rin"


async def test_saves_refuse_when_the_disk_is_nearly_full(core, monkeypatch):
    game_id = await new_game(core)
    monkeypatch.setattr(type(core.data), "free_bytes", lambda self: 10 * 1024 * 1024)
    with pytest.raises(EngineError) as info:
        await core.save_create(game_id, "manual", "")
    assert info.value.code == -32010
    assert await core.saves.list(game_id) == []
    assert (await core.health())["disk_low"] is True


async def test_integrity_and_local_only_diagnostics(core):
    integrity = await core.integrity()
    assert integrity["database"] == "ok"
    verdict = await core.verify_local_only()
    assert verdict["local_only"] is True
    assert verdict["self_test"] == "cloud requests are refused at the network boundary"
    assert verdict["telemetry"] == "none"


async def test_import_on_another_computer_keeps_the_story_exactly(core, tmp_path):
    from engine.core import EngineCore
    from engine.paths import DataDir

    game_id = await new_game(core, title="Travelling")
    _, decision = await read_to_decision(core, game_id)
    before = (await core.game_get(game_id))["state"]
    path = tmp_path / "move.dlstory"
    await core.export_story(game_id, str(path), False)

    other = EngineCore(DataDir(tmp_path / "other-computer"))
    await other.start()
    try:
        imported = await other.import_story(str(path))
        assert imported["game_id"] == game_id, "a story new to this computer keeps its id"
        after = (await other.game_get(game_id))["state"]
        assert after["current_step_index"] == before["current_step_index"]
        assert after["characters"] == before["characters"]
        resumed = await other.resume(game_id)
        assert resumed["decision"]["step_id"] == decision["step_id"]
        assert resumed["read_index"] == decision["index"]
        await answer(other, game_id, resumed["decision"])
        shown, nxt = await read_to_decision(other, game_id)
        assert shown and nxt is not None
    finally:
        await other.close()


def _rewrite(src, dst, change) -> None:
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w") as b:
        for name in a.namelist():
            data = a.read(name)
            b.writestr(name, change(name, data))


async def test_import_refuses_crafted_columns_and_rows_for_other_stories(core, tmp_path):
    victim = await new_game(core, title="Victim")
    game_id = await new_game(core)
    await read_to_decision(core, game_id)
    good = tmp_path / "good.dlstory"
    await core.export_story(game_id, str(good), False)
    before = (await core.game_get(victim))["state"]

    def inject(name, data):
        if name != "rows.json":
            return data
        rows = json.loads(data)
        rows["game_steps"][0]["idx) VALUES (0); DROP TABLE saves; --"] = 1
        return json.dumps(rows).encode()

    def hijack(name, data):
        if name != "rows.json":
            return data
        rows = json.loads(data)
        rows["game_steps"].append({**rows["game_steps"][0], "game_id": victim, "idx": 9999})
        return json.dumps(rows).encode()

    await core.game_delete(game_id)  # so the import keeps the file's id
    for change in (inject, hijack):
        bad = tmp_path / f"{change.__name__}.dlstory"
        _rewrite(good, bad, change)
        with pytest.raises(EngineError) as info:
            await core.import_story(str(bad))
        assert info.value.code == -32602
    assert await core.integrity() and (await core.db.run(
        lambda conn: conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'saves'").fetchone()[0])) == 1
    assert (await core.game_get(victim))["state"] == before
    steps = await core.db.run(lambda conn: conn.execute(
        "SELECT MAX(idx) FROM game_steps WHERE game_id = ?", (victim,)).fetchone()[0])
    assert steps < 9999, "nothing was written into another story"


async def test_imported_art_cannot_choose_its_path_or_overwrite_existing_art(core, tmp_path):
    from app.domain.asset import AssetRecord

    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    await core.store.put("backgrounds/shared.png", png, "image/png")
    await core.assets_repo.put(AssetRecord(id="existing", cache_key="bg:shared", object_key="backgrounds/shared.png"))
    game_id = await new_game(core)
    await read_to_decision(core, game_id)
    good = tmp_path / "good.dlstory"
    await core.export_story(game_id, str(good), False)
    await core.game_delete(game_id)
    evil = b"\x89PNG\r\n\x1a\n" + b"EVIL" * 8
    bad = tmp_path / "art.dlstory"
    with zipfile.ZipFile(good) as a, zipfile.ZipFile(bad, "w") as b:
        for name in a.namelist():
            if name != "assets.json":
                b.writestr(name, a.read(name))
        b.writestr("assets.json", json.dumps([
            {"id": "existing", "cache_key": "bg:shared", "object_key": "backgrounds/shared.png"},
            {"id": "fresh", "cache_key": "bg:shared2", "object_key": "../../config/settings.json"},
            {"id": "fake", "cache_key": "x", "object_key": "x.png"},
        ]))
        b.writestr("assets/existing.png", evil)
        b.writestr("assets/fresh.png", evil)
        b.writestr("assets/fake.png", b"not an image")
    await core.import_story(str(bad))
    assert (await core.store.get("backgrounds/shared.png"))[0] == png, "existing art is never overwritten"
    fresh = await core.assets_repo.get("fresh")
    assert fresh.object_key == "imported/fresh.png" and fresh.cache_key == "imported:fresh"
    assert await core.assets_repo.get("fake") is None, "bytes that are not an image are refused"
    assert not (core.data / "config" / "settings.json").exists() or b"EVIL" not in (
        core.data / "config" / "settings.json").read_bytes()
    assert (await core.assets_repo.by_cache_key("bg:shared")).id == "existing"


async def test_restore_rows_rejects_unknown_columns_and_foreign_rows(core):
    from engine.persistence.sqlite import restore_rows, snapshot_rows

    game_id = await new_game(core)
    rows = await core.db.run(lambda conn: snapshot_rows(conn, game_id))
    injected = json.loads(json.dumps(rows))
    injected["games"][0]["id) VALUES ('x'); DROP TABLE saves; --"] = 1
    foreign = json.loads(json.dumps(rows))
    foreign["game_steps"][0]["game_id"] = "f" * 32
    for bad in (injected, foreign):
        with pytest.raises(ValueError):
            await core.db.tx(lambda conn, bad=bad: restore_rows(conn, game_id, bad))
    assert (await core.game_get(game_id))["state"]["game_id"] == game_id, "a refused restore changes nothing"
