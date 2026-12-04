"""The window, offscreen, against the real engine sidecar: library → new game → choice → save.

Runs headless (``QT_QPA_PLATFORM=offscreen``). It checks behaviour a player depends on,
not pixels: the opening plays, the choice is offered and accepted, the story continues,
saves and the library reflect it, the window survives an engine crash.
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication(["decalove-test"])


def wait_until(condition, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        QTest.qWait(30)
    raise AssertionError("timed out waiting for the UI")


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from desktop.ui.main_window import MainWindow

    # Dialogs would block a headless run; answer them like a careful player would.
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.StandardButton.Ok)
    win = MainWindow(tmp_path / "data")
    win.prefs.text_speed = 0  # no typing effect: the test reads at machine speed
    win.show()
    win.start()
    wait_until(lambda: win.bridge.connected and win.player.world)
    yield win
    win.shutdown()
    win.close()


def read_until_choice(win) -> None:
    player = win.player
    for _ in range(400):
        if player.choice_box.isVisible() and player.choices.count() and not player.submitting:
            return
        player._click()
        QTest.qWait(20)
    raise AssertionError("no choice was offered")


def test_new_game_choice_save_and_library(window):
    win = window
    assert win.stack.currentWidget() is win.library
    win._show(win.new_game)
    win.new_game.name.setText("Mio")
    win.new_game.start.click()
    wait_until(lambda: win.stack.currentWidget() is win.player and win.player.current is not None)
    read_until_choice(win)
    decision = win.player.playback.decision
    assert decision["index"] == 14
    assert "●" in win.player.privacy.text(), "local play shows the local indicator"
    first = win.player.choices.itemAt(0).widget()
    first.click()
    wait_until(lambda: not win.player.submitting and win.player.playback.decision is None)
    read_until_choice(win)
    assert win.player.playback.read_index > 19, "the story continued past the opening"

    win.player.quick_save()
    wait_until(lambda: "Quick saved" in win.player.status.text())
    game_id = win.player.playback.game_id
    win.open_saves(game_id)
    wait_until(lambda: win.saves.table.rowCount() >= 1)
    win._show(win.library)
    wait_until(lambda: win.library.list.count() == 1)
    assert "Mio" in win.library.list.item(0).text()


def test_free_text_keeps_exact_words_until_accepted(window):
    win = window
    win.bridge.request("game.create", {"player_name": "Ari"}, lambda r, e: win.play(r["state"]["game_id"]))
    wait_until(lambda: win.player.current is not None)
    read_until_choice(win)
    win.player.free_text.setText("  I ask about the rain.  ")
    win.player._submit_text()
    wait_until(lambda: not win.player.submitting)
    assert win.player.free_text.text() == "", "cleared only once the engine accepted the action"
    read_until_choice(win)


def test_settings_and_diagnostics_render(window):
    win = window
    win._show(win.settings)
    wait_until(lambda: bool(win.settings.view))
    assert win.settings.mode.currentData() == "local-only"
    win._show(win.diagnostics)
    win.diagnostics.verify()
    wait_until(lambda: "No story content can leave this computer" in win.diagnostics.report.toPlainText())


def test_engine_crash_shows_a_banner_and_restart_recovers(window):
    win = window
    win.bridge.request("game.create", {}, lambda r, e: win.play(r["state"]["game_id"]))
    wait_until(lambda: win.player.current is not None)
    win.bridge.process.kill()
    wait_until(lambda: win.banner_box.isVisible())
    win.restart.click()
    wait_until(lambda: win.bridge.connected and not win.banner_box.isVisible())
    wait_until(lambda: win.player.current is not None)
    read_until_choice(win)
