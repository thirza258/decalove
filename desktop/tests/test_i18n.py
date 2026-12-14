"""Interface translations: the locale files, what is generated from them, and the window.

``locales/en.json`` is the English every client looks strings up by, so these tests hold
it to the code: each string the game or the window marks for translation must be in it,
and each generated file must match what ``scripts/sync_locales.py`` would write now.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from shared import i18n

ROOT = Path(__file__).resolve().parents[2]
LOCALES = ROOT / "locales"
sys.path.insert(0, str(ROOT / "scripts"))
import sync_locales  # noqa: E402


def desktop_tr_strings() -> set[str]:
    found: set[str] = set()
    for path in [*(ROOT / "desktop").glob("*.py"), *(ROOT / "desktop" / "ui").glob("*.py"),
                 *(ROOT / "desktop" / "ipc").glob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and node.args:
                name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
                arg = node.args[0]
                if name == "tr" and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.add(arg.value)
    return found


# -- the locale files ------------------------------------------------------------------------


def test_every_language_has_a_valid_locale_file_and_no_unknown_keys():
    english = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
    assert {path.stem for path in LOCALES.glob("*.json")} == set(i18n.LANGUAGES)
    for code in i18n.LANGUAGES:
        strings = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
        assert all(isinstance(v, str) for v in strings.values()), code
        assert set(strings) <= set(english), f"{code}.json has keys en.json lacks"


def test_english_holds_every_string_the_game_and_the_window_translate():
    english = i18n.load("en", LOCALES)
    game = {text for key, text in english.items() if i18n.game_key(key)}
    window = {text for key, text in english.items() if i18n.desktop_key(key)}
    missing_game = [s for s in sync_locales.renpy_strings() if s not in game]
    missing_window = sorted(desktop_tr_strings() - window)
    assert not missing_game, f"add to locales/en.json: {missing_game}"
    assert not missing_window, f"add to locales/en.json: {missing_window}"


def test_generated_files_are_up_to_date():
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "sync_locales.py"), "--check"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_clients_offer_the_same_languages():
    screens = (ROOT / "game" / "screens.rpy").read_text(encoding="utf-8")
    offered = set(re.findall(r'action Language\("(\w+)"\)', screens))
    assert offered == set(i18n.LANGUAGES) - {"en"}
    assert 'action Language(None)' in screens
    web = (ROOT / "frontend" / "src" / "i18n.ts").read_text(encoding="utf-8")
    assert set(re.findall(r'code: "(\w+)"', web)) == set(i18n.LANGUAGES)
    for font in sync_locales.RENPY_FONTS.values():
        assert (ROOT / "game" / font).is_file(), font


# -- choosing what counts as a translation ----------------------------------------------------


def test_copies_of_the_english_are_not_translations():
    assert not i18n.is_translation("There's no required order", "There’s no required order.")
    assert not i18n.is_translation("Made with Ren'Py [renpy.version_only].",
                                   "Made with {a=https://www.renpy.org/}Ren'Py{/a} [renpy.version_only].")
    assert not i18n.is_translation("  ", "History")
    assert i18n.is_translation("履歴", "History")


def test_english_left_in_a_locale_is_not_a_translation(tmp_path):
    (tmp_path / "en.json").write_text(json.dumps({"nav": "Writing courses", "footer": "Courses", "q": "Pick “this”."}))
    (tmp_path / "es.json").write_text(json.dumps({"nav": "Courses", "footer": "Cursos", "q": "Pick 'this'"}))
    assert i18n.translated("es", tmp_path) == {"footer": "Cursos"}


def test_a_translation_may_not_name_a_value_the_code_never_passes():
    assert i18n.is_translation("ページ {}", "Page {}")
    assert i18n.is_translation("Ren'Py [renpy.version_only] で作成", "Made with [renpy.version_only] [renpy.license!t]")
    assert not i18n.is_translation("Hola {player}", "Hello {name}")
    assert not i18n.is_translation("[config.secret]", "Version [config.version!t]")


def test_each_client_reads_only_its_own_keys(tmp_path):
    (tmp_path / "en.json").write_text(json.dumps({"screen.undo": "Back", "desktop.saves.back": "Back"}))
    (tmp_path / "ja.json").write_text(json.dumps({"screen.undo": "ロールバック", "desktop.saves.back": "戻る"}))
    assert i18n.catalog("ja", tmp_path, keys=i18n.game_key) == {"Back": "ロールバック"}
    assert i18n.catalog("ja", tmp_path, keys=i18n.desktop_key) == {"Back": "戻る"}


def test_catalog_keeps_layout_newlines_and_the_first_of_duplicate_english():
    ja = i18n.catalog("ja", LOCALES)
    raw = i18n.load("ja", LOCALES)
    assert ja["What do you do?"] == raw["what.do.you.do"]
    assert ja["Version [config.version!t]\n"].endswith("\n")
    assert ja["History"] == raw["screen.history"], "the first key in en.json order wins"
    assert i18n.catalog("en", LOCALES) == {}


def test_resolve_prefers_the_saved_choice_then_the_system_language():
    assert i18n.resolve("ja", "en_US") == "ja"
    assert i18n.resolve("", "zh_CN") == "zh"
    assert i18n.resolve("", "pt-BR") == "en"
    assert i18n.resolve("xx", "id_ID") == "id"


def test_renpy_devanagari_font_leaves_latin_to_dejavu():
    hi = (ROOT / "game" / "tl" / "hi" / "decalove.rpy").read_text(encoding="utf-8")
    assert 'gui.text_font = FontGroup().add("fonts/NotoSansDevanagari-Regular.ttf", 0x0900, 0x097F)' in hi
    assert hi.count('.add("DejaVuSans.ttf", None, None)') == 1
    ja = (ROOT / "game" / "tl" / "ja" / "decalove.rpy").read_text(encoding="utf-8")
    assert 'gui.text_font = "fonts/NotoSansJP-Regular.otf"' in ja
    assert "gui.button_text_font = gui.text_font" in ja


def test_renpy_strings_keep_doubled_spaces():
    assert sync_locales.renpy_quote('Start it with:  "x"\n') == '"Start it with: \\ \\"x\\"\\n"'


def test_locales_dir_follows_a_frozen_build(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert i18n.locales_dir() == tmp_path / "locales"
    assert i18n.load("ja") == {}, "a missing file is an empty locale, not a crash"


# -- the window ---------------------------------------------------------------------------------


def test_prefs_keep_the_language(tmp_path):
    from desktop.prefs import Prefs

    path = Prefs.path_for(tmp_path)
    prefs = Prefs.load(path)
    assert prefs.language == ""
    prefs.language = "ru"
    prefs.save(path)
    assert Prefs.load(path).language == "ru"


def test_window_translator_answers_tr_and_leaves_the_rest_english():
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    from desktop.i18n import JsonTranslator

    app = QApplication.instance() or QApplication(["decalove-test"])
    translator = JsonTranslator({"Do it": "やる"})
    assert app.installTranslator(translator)
    try:
        assert QCoreApplication.translate("PlayerPage", "Do it") == "やる"
        assert QCoreApplication.translate("PlayerPage", "Writing the next scene…") == "Writing the next scene…"
    finally:
        app.removeTranslator(translator)
    assert QCoreApplication.translate("PlayerPage", "Do it") == "Do it"


def test_installed_language_reaches_widgets_built_afterwards(monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from desktop import i18n as window_i18n

    (tmp_path / "en.json").write_text(json.dumps({"desktop.player.do.it": "Do it"}))
    (tmp_path / "ja.json").write_text(json.dumps({"desktop.player.do.it": "やる"}))
    monkeypatch.setattr(i18n, "locales_dir", lambda: tmp_path)
    app = QApplication.instance() or QApplication(["decalove-test"])
    assert window_i18n.install(app, "ja") == "ja"
    try:
        from PySide6.QtWidgets import QWidget

        class Page(QWidget):
            def label(self) -> str:
                return self.tr("Do it")

        assert Page().label() == "やる", "self.tr() in a widget goes through the translator"
    finally:
        for translator in app._decalove_translators:
            app.removeTranslator(translator)
        app._decalove_translators = []


def test_english_installs_no_translator():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from desktop import i18n as window_i18n

    app = QApplication.instance() or QApplication(["decalove-test"])
    assert window_i18n.install(app, "en") == "en"
