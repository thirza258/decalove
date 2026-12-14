"""Display preferences: how the player likes to read. Kept with the player's data.

These never reach the engine; story, provider and privacy settings live in the engine.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class Prefs:
    text_speed: int = 45  # characters per second; 0 shows text at once
    font_size: int = 17
    high_contrast: bool = False
    reduce_motion: bool = False
    text_only: bool = False  # no art: names and words only
    auto_delay_ms: int = 1400  # pause after a line in auto mode, plus time to read it
    skip_read_only: bool = True
    voice_auto_play: bool = True
    voice_volume: float = 0.9
    show_status_panel: bool = False
    language: str = ""  # a code from shared.i18n.LANGUAGES; empty follows the system

    @staticmethod
    def path_for(data_dir: Path) -> Path:
        return data_dir / "config" / "ui.json"

    @classmethod
    def load(cls, path: Path) -> "Prefs":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        prefs = cls()
        for key, value in data.items():
            if key in known and isinstance(value, type(getattr(prefs, key))):
                setattr(prefs, key, value)
        return prefs

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(tmp, path)
