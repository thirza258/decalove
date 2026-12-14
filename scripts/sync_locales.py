"""Build each client's translation files from ``locales/<code>.json``.

    python3 scripts/sync_locales.py            write the generated files
    python3 scripts/sync_locales.py --check    fail if any generated file is out of date
    python3 scripts/sync_locales.py --report   how much of each language is translated

``locales/`` is the only place to edit. This script writes:

* ``game/tl/<code>/decalove.rpy`` for the Ren'Py client: a ``translate <code> strings``
  block for the strings the game shows, and the fonts for scripts DejaVuSans lacks.
* ``frontend/src/locales/<code>.json`` for the web client, which cannot read the
  repository root from its Docker build context.

The desktop app reads ``locales/`` directly (see ``shared/i18n.py``).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shared.i18n import LANGUAGES, SOURCE_LANGUAGE, catalog, game_key, load, translated  # noqa: E402

LOCALES = ROOT / "locales"
RENPY_SOURCES = ("game/*.rpy", "game/decalove/*.rpy")
WEB_EXCLUDED_PREFIXES = ("desktop.", "screen.")

#: Fonts for the scripts DejaVuSans.ttf has no glyphs for. Paths are relative to game/.
RENPY_FONTS = {
    "hi": "fonts/NotoSansDevanagari-Regular.ttf",
    "ja": "fonts/NotoSansJP-Regular.otf",
    "zh": "fonts/NotoSansSC-Regular.otf",
}
#: Characters a font draws when it has no Latin of its own. Noto Sans Devanagari has
#: none, yet names, the player's own words and untranslated lines are Latin, so it gets
#: Devanagari (with its Vedic and extended blocks, the joiners, the dotted circle and the
#: rupee sign) and DejaVuSans draws the rest. The CJK fonts cover Latin and Cyrillic.
RENPY_FONT_RANGES = {
    "hi": ((0x0900, 0x097F), (0x1CD0, 0x1CFF), (0xA8E0, 0xA8FF), (0x200C, 0x200D),
           (0x20B9, 0x20B9), (0x25CC, 0x25CC)),
}
# gui.rpy copies some of these from others at init, so each one is set (Ren'Py docs,
# "Translation and GUI Variables").
RENPY_FONT_VARIABLES = (
    "gui.text_font", "gui.name_text_font", "gui.interface_text_font",
    "gui.button_text_font", "gui.choice_button_text_font",
)

HEADER = (
    "# Generated from locales/{code}.json by scripts/sync_locales.py. Do not edit by hand:\n"
    "# change the JSON, then run `python3 scripts/sync_locales.py`.\n"
)


def renpy_strings() -> list[str]:
    """Every ``_("...")`` string in the game's own scripts, in file order."""
    found: list[str] = []
    for pattern in RENPY_SOURCES:
        for path in sorted(ROOT.glob(pattern)):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r'_\(\s*"((?:[^"\\\n]|\\.)*)"\s*\)', text):
                value = ast.literal_eval(f'"{match.group(1)}"')
                if value not in found:
                    found.append(value)
    return found


def renpy_quote(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    # A Ren'Py string literal folds runs of spaces; escape every space after the first.
    return '"' + re.sub(r"(?<= ) ", r"\\ ", text) + '"'


def renpy_font(code: str) -> str | None:
    """The Python expression for ``code``'s interface font, if it needs its own."""
    font = RENPY_FONTS.get(code)
    if not font:
        return None
    ranges = RENPY_FONT_RANGES.get(code)
    if not ranges:
        return renpy_quote(font)
    # A FontGroup gives each character to the first font whose range holds it.
    adds = "".join(f".add({renpy_quote(font)}, 0x{start:04X}, 0x{end:04X})" for start, end in ranges)
    return f'FontGroup(){adds}.add("DejaVuSans.ttf", None, None)'


def renpy_file(code: str, shown: set[str]) -> str:
    parts = [HEADER.format(code=code)]
    font = renpy_font(code)
    if font:
        first, *rest = RENPY_FONT_VARIABLES
        parts.append(f"\ntranslate {code} python:\n    {first} = {font}\n")
        parts.extend(f"    {name} = {first}\n" for name in rest)
    strings = {old: new for old, new in catalog(code, LOCALES, keys=game_key).items() if old in shown}
    if strings:
        parts.append(f"\ntranslate {code} strings:\n")
        for old, new in strings.items():
            parts.append(f"\n    old {renpy_quote(old)}\n    new {renpy_quote(new)}\n")
    return "".join(parts)


def web_file(code: str) -> str:
    strings = load(SOURCE_LANGUAGE, LOCALES) if code == SOURCE_LANGUAGE else translated(code, LOCALES)
    strings = {key: value for key, value in strings.items() if not key.startswith(WEB_EXCLUDED_PREFIXES)}
    return json.dumps(strings, ensure_ascii=False, indent=2) + "\n"


def outputs() -> dict[Path, str]:
    shown = set(renpy_strings())
    files: dict[Path, str] = {}
    for code in LANGUAGES:
        files[ROOT / "frontend" / "src" / "locales" / f"{code}.json"] = web_file(code)
        if code != SOURCE_LANGUAGE:
            files[ROOT / "game" / "tl" / code / "decalove.rpy"] = renpy_file(code, shown)
    return files


def report() -> None:
    english = load(SOURCE_LANGUAGE, LOCALES)
    print(f"{len(english)} English strings in locales/{SOURCE_LANGUAGE}.json")
    for code in LANGUAGES:
        if code == SOURCE_LANGUAGE:
            continue
        done = translated(code, LOCALES)
        unknown = sorted(set(load(code, LOCALES)) - set(english))
        groups: dict[str, int] = {}
        for key in english:
            if key not in done:
                group = {"desktop": "desktop", "landing": "web"}.get(key.split(".")[0], "game")
                groups[group] = groups.get(group, 0) + 1
        missing = ", ".join(f"{group} {count}" for group, count in sorted(groups.items()))
        print(f"  {code}: {len(done)}/{len(english)} translated; missing: {missing or 'none'}"
              + (f"; unknown keys: {', '.join(unknown)}" if unknown else ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="fail if a generated file is out of date")
    parser.add_argument("--report", action="store_true", help="show translation coverage per language")
    args = parser.parse_args(argv)
    if args.report:
        report()
        return 0
    files = outputs()
    stale = [path for path, text in files.items()
             if not path.exists() or path.read_text(encoding="utf-8") != text]
    if args.check:
        for path in stale:
            print(f"out of date: {path.relative_to(ROOT)}", file=sys.stderr)
        if stale:
            print("run: python3 scripts/sync_locales.py", file=sys.stderr)
        return 1 if stale else 0
    for path in stale:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(files[path], encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
