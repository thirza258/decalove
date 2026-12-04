"""Engine fixtures: a fresh data directory per test, the offline narrator, no network.

Secrets go to the owner-only file store so tests never touch the real OS keychain, and
the same environment the launcher scrubs is cleared here so a developer's shell (API
keys, a WEB_MODE .env) cannot change what is tested.
"""

from __future__ import annotations

import os

os.environ["DECALOVE_SECRET_STORE"] = "file"
os.environ["STORAGE_BACKEND"] = "memory"
os.environ["ASSET_BACKEND"] = "local"
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["WEB_MODE"] = "False"
os.environ["IMAGE_GENERATION_ENABLED"] = "False"

import pytest  # noqa: E402

from engine.core import EngineCore  # noqa: E402
from engine.paths import DataDir  # noqa: E402


@pytest.fixture
def data_dir(tmp_path) -> DataDir:
    return DataDir(tmp_path / "data")


@pytest.fixture
async def core(data_dir):
    engine = EngineCore(data_dir)
    await engine.start()
    yield engine
    await engine.close()


async def reopen(engine: EngineCore) -> EngineCore:
    """Closes an engine and opens a new one on the same data, like an app restart."""
    data = engine.data
    await engine.close()
    fresh = EngineCore(DataDir(data.root))
    await fresh.start()
    return fresh


async def read_to_decision(engine: EngineCore, game_id: str, budget: int = 400) -> tuple[list[dict], dict | None]:
    """Plays forward like the UI does: shows each delivered step, stops at a decision.

    Returns the steps shown and the open decision (None when the story ended). Steps
    delivered after the decision (its tail) are left unread, as a player would leave them.
    """
    shown: list[dict] = []
    for _ in range(budget):
        out = await engine.next_batch(game_id, limit=20, wait_ms=5000, after_index=None)
        status = out["status"]
        if status == "ready":
            for step in out["steps"]:
                shown.append(step)
                await engine.mark_read(game_id, step["index"])
                if step["type"] in ("choice", "prompt"):
                    return shown, step
            continue
        if status == "awaiting_player":
            return shown, out["steps"][0] if out["steps"] else None
        if status == "ended":
            return shown, None
        assert status == "pending", out
    raise AssertionError("never reached a decision")


async def answer(engine: EngineCore, game_id: str, decision: dict, text: str | None = None) -> dict:
    if text is None and decision.get("next_choices"):
        action = {"type": "choice", "step_id": decision["step_id"], "choice_id": decision["next_choices"][0]["id"]}
    else:
        action = {"type": "text", "text": text or "I wait and listen.", "step_id": decision["step_id"]}
    return await engine.submit_action(game_id, action, None)
