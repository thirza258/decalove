"""Long sessions: no step cap, restarts at many points, ledger and state stay consistent.

The default run is a few hundred steps so the suite stays quick. Set
``DECALOVE_SOAK_STEPS=3000`` for the multi-thousand-step run (it is marked ``slow``).
"""

from __future__ import annotations

import os
import time

import pytest

from engine.tests.conftest import answer, read_to_decision, reopen

ACTIONS = [None, "I ask what she thinks about the festival.", None, "I offer to walk home together.",
           None, "I tell the truth about the letter.", None, "I stay quiet and listen."]


def check_ledger(session) -> None:
    indexes = [step.index for step in session.steps]
    assert indexes == list(range(len(indexes))), "the ledger is contiguous and never rewritten"
    assert -1 <= session.cursor < len(session.steps)
    assert len({step.step_id for step in session.steps}) == len(session.steps)


async def soak(core, target_steps: int, restart_every: int) -> None:
    await core.settings_update({"story": {"endings": "endless", "autosave_every_steps": 50}}, {})
    state = (await core.game_create("Kai", "they/them", "warm", "single", None, "Soak"))["state"]
    game_id = state["game_id"]
    turn, last_cursor, restarts = 0, -1, 0
    started = time.monotonic()
    while True:
        shown, decision = await read_to_decision(core, game_id)
        assert decision is not None, "endless mode never ends the story"
        session = await core.games.get(game_id)
        check_ledger(session)
        assert session.cursor >= last_cursor, "delivery only moves forward"
        last_cursor = session.cursor
        if session.cursor >= target_steps:
            break
        await answer(core, game_id, decision, ACTIONS[turn % len(ACTIONS)])
        turn += 1
        if turn % restart_every == 0:
            before = (await core.game_get(game_id))["state"]
            core = await reopen(core)
            restarts += 1
            after = (await core.game_get(game_id))["state"]
            assert after["current_step_index"] == before["current_step_index"]
            assert after["characters"] == before["characters"]
            assert after["world"] == before["world"]
        assert time.monotonic() - started < 60 * 60, "soak took over an hour"

    history = await core.history(game_id, 2000)
    assert len(history["lines"]) >= min(target_steps, 2000) // 4
    saves = await core.saves.list(game_id)
    assert any(s["slot"] == "auto" for s in saves)
    integrity = await core.integrity()
    assert integrity["database"] == "ok"
    assert integrity["counts"]["game_steps"] >= target_steps
    assert restarts >= 1
    await core.close()


async def test_long_endless_session_survives_restarts(core):
    await soak(core, target_steps=int(os.environ.get("DECALOVE_SOAK_QUICK_STEPS", "240")), restart_every=4)


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("DECALOVE_SOAK_STEPS"), reason="set DECALOVE_SOAK_STEPS for the long soak")
async def test_multi_thousand_step_session(core):
    await soak(core, target_steps=int(os.environ["DECALOVE_SOAK_STEPS"]), restart_every=25)
