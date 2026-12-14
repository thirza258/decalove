"""Interface translations, read from ``locales/<code>.json``.

``locales/en.json`` maps every key to the exact English that a client shows. Each other
file maps the same keys to one language. The desktop window and the Ren'Py client look
strings up by their English (Qt's ``tr`` and Ren'Py's ``_()`` both work that way), so
when the English in the code changes, its value in ``en.json`` must change with it.

Looking up by English, each of those clients reads only its own keys, because one word
can mean different things: Ren'Py's "Back" rolls the story back, the desktop's "Back"
leaves a page. The desktop window owns ``desktop.*`` and the Ren'Py client every key that
is not ``desktop.*`` or ``landing.*``. The web client looks strings up by key.

A value is only used when it is a real translation. One that is English already in
``en.json`` (a placeholder left for a translator) is skipped, and so is one whose
``{placeholders}``, ``[interpolations]`` or text tags are not all in its English:
substituting a name the code never passes would crash the client.

This module does not import Qt or Ren'Py.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

SOURCE_LANGUAGE = "en"

#: Every language with a locale file, by code, with its name in that language.
LANGUAGES: dict[str, str] = {
    "en": "English",
    "es": "Español",
    "hi": "हिन्दी",
    "id": "Bahasa Indonesia",
    "ja": "日本語",
    "ru": "Русский",
    "zh": "中文（简体）",
}

_TOKEN = re.compile(r"\{[^{}]*\}|\[[^\[\]]*\]")
_MARKUP = re.compile(r"<[^>]*>|\{a=[^}]*\}|\{/a\}")
_QUOTES = str.maketrans("", "", "'\"‘’“”")


def locales_dir() -> Path:
    """The folder of locale files: beside the packaged binary, or at the repository root."""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        return Path(bundle) / "locales"
    return Path(__file__).resolve().parent.parent / "locales"


def load(code: str, directory: Path | None = None) -> dict[str, str]:
    """One locale file as key -> text. A missing or unreadable file is an empty locale."""
    if code not in LANGUAGES:
        return {}
    path = (directory or locales_dir()) / f"{code}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: value for key, value in data.items() if isinstance(key, str) and isinstance(value, str)}


def _plain(text: str) -> str:
    text = _MARKUP.sub(" ", text.translate(_QUOTES))
    return " ".join(text.split()).rstrip(".").casefold()


def is_translation(value: str, english: str) -> bool:
    """Whether ``value`` is usable in place of ``english``."""
    if not value.strip() or _plain(value) == _plain(english):
        return False
    return set(_TOKEN.findall(value)) <= set(_TOKEN.findall(english))


def _keep_edges(value: str, english: str) -> str:
    # Surrounding newlines are layout, not words ("Version [config.version!t]\n").
    lead = english[: len(english) - len(english.lstrip())]
    trail = english[len(english.rstrip()):]
    return lead + value.strip() + trail


def translated(code: str, directory: Path | None = None) -> dict[str, str]:
    """Key -> text for the keys ``code`` really translates, in ``en.json`` order."""
    if code == SOURCE_LANGUAGE:
        return {}
    english = load(SOURCE_LANGUAGE, directory)
    strings = load(code, directory)
    known = {_plain(text) for text in english.values()}
    return {
        key: _keep_edges(strings[key], source)
        for key, source in english.items()
        if key in strings and is_translation(strings[key], source) and _plain(strings[key]) not in known
    }


def desktop_key(key: str) -> bool:
    return key.startswith("desktop.")


def game_key(key: str) -> bool:
    return not key.startswith(("desktop.", "landing."))


def catalog(code: str, directory: Path | None = None,
            keys: Callable[[str], bool] = lambda key: True) -> dict[str, str]:
    """English -> text for ``code`` over the ``keys`` one client owns.

    Where two of those keys share one English, the first in ``en.json`` order wins.
    """
    english = load(SOURCE_LANGUAGE, directory)
    out: dict[str, str] = {}
    for key, text in translated(code, directory).items():
        if keys(key):
            out.setdefault(english[key], text)
    return out


def resolve(preference: str | None, system_locale: str = "") -> str:
    """The language to show: the saved choice, else the system's, else English."""
    if preference in LANGUAGES:
        return preference
    base = (system_locale or "").replace("-", "_").split("_")[0].lower()
    return base if base in LANGUAGES else SOURCE_LANGUAGE
