"""Where a player's data lives: the OS application-data directory, never the install dir."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from shared.paths import APP_NAME, default_data_dir  # noqa: F401 - re-exported

LAYOUT = (
    "config", "database", "saves", "assets/characters", "assets/backgrounds", "assets/cgs",
    "assets/audio", "assets/generated", "models/manifests", "cache/llm", "cache/tts", "cache/images",
    "backups", "logs",
)
#: Writes that could leave a half-written file are refused below this much free space.
MIN_FREE_BYTES = 200 * 1024 * 1024


class DataDir:
    """The data directory, created with the documented layout and private permissions."""

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root).expanduser().resolve() if root else default_data_dir()
        for part in LAYOUT:
            (self.root / part).mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self.root, 0o700)

    @property
    def database(self) -> Path:
        return self.root / "database" / "decalove.sqlite3"

    @property
    def settings_file(self) -> Path:
        return self.root / "config" / "settings.json"

    @property
    def secrets_file(self) -> Path:
        return self.root / "config" / "secrets.json"

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.root).free

    def __truediv__(self, part: str) -> Path:
        return self.root / part

    def contains(self, path: Path) -> bool:
        """Whether ``path`` resolves inside the data directory (no traversal out)."""
        try:
            path.resolve().relative_to(self.root)
            return True
        except ValueError:
            return False
