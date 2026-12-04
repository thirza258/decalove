"""The playback order against the real engine core, without Qt."""

from __future__ import annotations

import pytest

from desktop.playback import Decide, Ended, Failed, Fetch, Playback, Show, Wait
from engine.core import EngineCore
from engine.paths import DataDir


@pytest.fixture
async def core(tmp_path):
    engine = EngineCore(DataDir(tmp_path / "data"))
    await engine.start()
    yield engine
    await engine.close()


async def drive(core: EngineCore, play: Playback, *, until_decision: bool = True, budget: int = 400) -> list:
    """Runs the instructions like the screen would. Returns what was shown, ending on a decision."""
    seen = []
    for _ in range(budget):
        action = play.next()
        if isinstance(action, Show):
            seen.append(action.step)
            play.shown(action.step)
            await core.mark_read(play.game_id, action.step["index"])
            if action.decide and until_decision:
                return seen
        elif isinstance(action, Decide):
            return seen
        elif isinstance(action, Fetch):
            play.batch(await core.next_batch(play.game_id, 20, 5000, None))
        elif isinstance(action, Wait):
            assert action.ms > 0
        elif isinstance(action, (Failed, Ended)):
            return seen
    raise AssertionError("playback never settled")


async def answer(core: EngineCore, play: Playback, choice: int = 0) -> None:
    step = play.decision
    await core.submit_action(play.game_id, {"type": "choice", "step_id": step["step_id"],
                                            "choice_id": step["next_choices"][choice]["id"]}, None)
    play.answered()


async def test_opening_then_choice_then_tail_then_new_scene(core):
    game_id = (await core.game_create("Kai", "they/them", "warm", "single", None, ""))["state"]["game_id"]
    play = Playback(game_id)
    seen = await drive(core, play)
    assert [s["index"] for s in seen] == list(range(15)), "every opening line, in order, up to the choice"
    assert isinstance(play.next(), Decide), "the choice stays up until answered"
    await answer(core, play)
    seen = await drive(core, play)
    indexes = [s["index"] for s in seen]
    assert indexes[:5] == [15, 16, 17, 18, 19], "the tail plays after the answer, before new scenes"
    assert indexes == list(range(15, indexes[-1] + 1)), "no line is skipped or repeated"
    assert seen[-1]["type"] in ("choice", "prompt")


async def test_resume_mid_batch_shows_the_unread_lines(core):
    game_id = (await core.game_create("Kai", "they/them", "warm", "single", None, ""))["state"]["game_id"]
    play = Playback(game_id)
    play.batch(await core.next_batch(game_id, 20, 0, None))
    for _ in range(5):
        action = play.next()
        play.shown(action.step)
        await core.mark_read(game_id, action.step["index"])
    # The app quits here, with lines delivered but unread.
    again = Playback(game_id)
    again.resume(await core.resume(game_id))
    seen = await drive(core, again)
    assert [s["index"] for s in seen] == list(range(5, 15))


async def test_resume_with_a_seen_decision_offers_it_first_then_the_tail(core):
    game_id = (await core.game_create("Kai", "they/them", "warm", "single", None, ""))["state"]["game_id"]
    play = Playback(game_id)
    await drive(core, play)
    again = Playback(game_id)
    again.resume(await core.resume(game_id))
    action = again.next()
    assert isinstance(action, Decide) and action.step["index"] == 14
    await answer(core, again)
    seen = await drive(core, again)
    assert [s["index"] for s in seen][:5] == [15, 16, 17, 18, 19]


async def test_pending_waits_and_failed_offers_retry():
    play = Playback("g")
    play.batch({"status": "pending", "retry_after_ms": 300, "ambience": ["Rain on the windows."], "steps": []})
    action = play.next()
    assert isinstance(action, Wait) and action.ms == 300 and action.ambience
    assert isinstance(play.next(), Fetch)
    play.batch({"status": "failed", "error": "Story generation failed.", "steps": []})
    assert isinstance(play.next(), Failed)
    assert isinstance(play.next(), Fetch)


async def test_ending_plays_the_final_line_then_stays_ended():
    play = Playback("g")
    ending = {"index": 400, "type": "ending", "step_id": "step_00400"}
    play.batch({"status": "ended", "steps": [ending]})
    action = play.next()
    assert isinstance(action, Show) and action.step is ending
    play.shown(ending)
    assert isinstance(play.next(), Ended)
    assert isinstance(play.next(), Ended)


async def test_awaiting_player_reoffers_the_decision():
    play = Playback("g")
    decision = {"index": 14, "type": "choice", "step_id": "step_00014", "next_choices": [{"id": "a", "text": "A"}]}
    play.batch({"status": "awaiting_player", "steps": [decision]})
    assert isinstance(play.next(), Decide)
