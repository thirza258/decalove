from __future__ import annotations

import os

os.environ["DECALOVE_SECRET_STORE"] = "file"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
