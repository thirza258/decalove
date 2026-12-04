"""What the player sees next, decided without Qt so it can be tested on its own.

The engine delivers steps in batches that run ahead of the reader: a batch may hold a
decision followed by its tail, the lines that play after the answer while the response is
written. ``Playback`` turns engine replies (``game.resume``, ``game.next_batch``) into one
instruction at a time for the screen:

* ``Show(step)``: display a line; when the step is a decision, offer its choices too.
* ``Decide(step)``: re-offer a decision the player saw but has not answered.
* ``Fetch()``: ask the engine for more.
* ``Wait(ms, ambience)``: the next scene is being written; keep the player company.
* ``Failed(message)``: the turn could not be written; offer a retry of the same turn.
* ``Ended(step)``: the story reached its ending; offer New Game+.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Show:
    step: dict
    decide: bool = False


@dataclass
class Decide:
    step: dict


@dataclass
class Fetch:
    pass


@dataclass
class Wait:
    ms: int
    ambience: list[str] = field(default_factory=list)


@dataclass
class Failed:
    message: str


@dataclass
class Ended:
    step: dict | None


def is_decision(step: dict | None) -> bool:
    return bool(step) and step.get("type") in ("choice", "prompt")


class Playback:
    def __init__(self, game_id: str) -> None:
        self.game_id = game_id
        self.queue: list[dict] = []
        self.decision: dict | None = None  # shown, not yet answered
        self.scene: dict | None = None  # the step whose place and people are on screen
        self.read_index = -1
        self.highest_read = -1  # for skip-read: steps at or below this were seen before
        self._status: Wait | Failed | Ended | None = None

    # -- feeding -------------------------------------------------------------------------

    def resume(self, resumed: dict) -> None:
        self.queue = list(resumed.get("unread") or [])
        self.scene = resumed.get("scene")
        self.read_index = resumed.get("read_index", -1)
        self.highest_read = self.read_index  # after a load, later indexes hold new lines
        decision = resumed.get("decision")
        self.decision = decision if decision and resumed.get("decision_seen") else None
        state = resumed.get("state") or {}
        self._status = Ended(self.scene) if state.get("ended") and not self.queue else None

    def batch(self, out: dict) -> None:
        status = out.get("status")
        steps = out.get("steps") or []
        self._status = None
        if status == "ready":
            known = {s.get("index") for s in self.queue}
            self.queue.extend(s for s in steps if s.get("index") not in known and s.get("index", -1) > self.read_index)
        elif status == "awaiting_player":
            if steps and is_decision(steps[0]):
                self.decision = steps[0]
        elif status == "pending":
            self._status = Wait(int(out.get("retry_after_ms") or 700), list(out.get("ambience") or []))
        elif status == "failed":
            self._status = Failed(out.get("error") or "The next scene could not be written.")
        elif status == "ended":
            ending = steps[0] if steps else None
            if ending and ending.get("index", -1) > self.read_index:
                self.queue.append(ending)
            self._status = Ended(ending)

    def answered(self) -> None:
        self.decision = None
        self._status = None

    def shown(self, step: dict) -> None:
        self.read_index = max(self.read_index, step.get("index", -1))
        self.highest_read = max(self.highest_read, self.read_index)
        self.scene = step
        if is_decision(step):
            self.decision = step

    # -- reading ---------------------------------------------------------------------------

    def next(self) -> Show | Decide | Fetch | Wait | Failed | Ended:
        if self.decision is not None:
            return Decide(self.decision)
        if self.queue:
            step = self.queue.pop(0)
            return Show(step, decide=is_decision(step))
        if isinstance(self._status, Ended):
            return self._status
        if self._status is not None:
            status, self._status = self._status, None
            return status
        return Fetch()

    def was_read(self, step: dict) -> bool:
        return step.get("index", -1) <= self.highest_read
