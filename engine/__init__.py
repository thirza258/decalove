"""The DecaLove engine sidecar: the story engine, run locally behind an IPC socket.

It reuses the web API's engine (``api/app``: Director, Narrative Agent, Validator, memory,
quality, world content) and replaces what a desktop must not need: MongoDB, MinIO,
Redis and a hosted server become SQLite, the local filesystem and in-process jobs.
It never imports the UI toolkit.
"""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "0.1.0"

# In a source checkout the engine package lives next to ``api/``; frozen builds bundle
# ``app`` directly. Either way ``import app`` must work.
_API = Path(__file__).resolve().parent.parent / "api"
if _API.is_dir() and str(_API) not in sys.path:
    sys.path.insert(0, str(_API))
