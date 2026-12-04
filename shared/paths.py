"""The default per-user data directory, shared so the UI can find it without the engine."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "DecaLove"


def default_data_dir() -> Path:
    override = os.environ.get("DECALOVE_DATA_DIR")
    if override:
        return Path(override).expanduser()
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / APP_NAME
