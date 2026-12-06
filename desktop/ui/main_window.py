"""The window: navigation, the pages, and what happens when the engine starts or stops."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QListWidget, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from desktop import __version__
from desktop.bridge import EngineBridge
from desktop.prefs import Prefs
from desktop.ui.diagnostics import DiagnosticsPage
from desktop.ui.library import LibraryPage, NewGamePage
from desktop.ui.player import PlayerPage
from desktop.ui.saves import SavesPage
from desktop.ui.settings import SettingsPage
from desktop.ui.theme import stylesheet
from shared.paths import default_data_dir


class MainWindow(QMainWindow):
    def __init__(self, data_dir: Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("DecaLove")
        self.resize(1280, 800)
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.prefs_path = self.data_dir / "config" / "ui.json"
        self.prefs = Prefs.load(self.prefs_path)
        self.bridge = EngineBridge(self.data_dir, self)
        self.current_game: str | None = None

        self.library = LibraryPage(self.bridge)
        self.new_game = NewGamePage(self.bridge)
        self.player = PlayerPage(self.bridge, self.prefs)
        self.saves = SavesPage(self.bridge)
        self.settings = SettingsPage(self.bridge, self.prefs, self.save_prefs)
        self.diagnostics = DiagnosticsPage(self.bridge)
        self.stack = QStackedWidget()
        for page in (self.library, self.new_game, self.player, self.saves, self.settings, self.diagnostics):
            self.stack.addWidget(page)

        self.nav = QListWidget(objectName="nav")
        self.nav.setAccessibleName(self.tr("Navigation"))
        self.nav.setFixedWidth(190)
        self.pages = [(self.tr("Library"), self.library), (self.tr("Continue playing"), self.player),
                      (self.tr("New game"), self.new_game), (self.tr("Saves"), self.saves),
                      (self.tr("Settings"), self.settings), (self.tr("Providers and logs"), self.diagnostics)]
        for label, _ in self.pages:
            self.nav.addItem(label)
        self.nav.currentRowChanged.connect(self._navigate)

        self.banner = QLabel(objectName="banner", wordWrap=True)
        self.restart = QPushButton(self.tr("Restart the engine"), clicked=self._restart)
        banner_row = QHBoxLayout()
        banner_row.addWidget(self.banner, 1)
        banner_row.addWidget(self.restart)
        self.banner_box = QWidget()
        self.banner_box.setLayout(banner_row)
        self.banner_box.setVisible(False)

        body = QHBoxLayout()
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        root = QVBoxLayout()
        root.addWidget(self.banner_box)
        root.addLayout(body, 1)
        container = QWidget()
        container.setLayout(root)
        self.setCentralWidget(container)
        self.statusBar().showMessage(self.tr("Starting the story engine…"))

        self.library.play.connect(self.play)
        self.library.new_game.connect(lambda: self._show(self.new_game))
        self.new_game.started.connect(self.play)
        self.new_game.cancelled.connect(lambda: self._show(self.library))
        self.player.back.connect(lambda: self._show(self.library))
        self.player.open_saves.connect(self.open_saves)
        self.player.new_game_plus.connect(self._new_game_plus)
        self.saves.back.connect(lambda: self._show(self.player if self.current_game else self.library))
        self.saves.load.connect(self._load_save)
        self.settings.saved.connect(self._settings_saved)
        self.settings.prefs_changed.connect(self.apply_prefs)
        self.bridge.started.connect(self._engine_started)
        self.bridge.start_failed.connect(self._engine_failed)
        self.bridge.disconnected.connect(self._engine_lost)
        self.bridge.event.connect(self._event)
        self.bridge.busy_changed.connect(lambda n: self.statusBar().showMessage(self.tr("Working…") if n else ""))
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)
        self.apply_prefs()

    # -- engine lifecycle ---------------------------------------------------------------------------

    def start(self) -> None:
        self.bridge.start()

    def shutdown(self) -> None:
        self.save_prefs()
        self.bridge.shutdown()

    def _engine_started(self, hello: dict) -> None:
        self.banner_box.setVisible(False)
        health = hello.get("health", {})
        self.statusBar().showMessage(self.tr("Engine {v} ready · narrator: {n} · privacy: {p}").format(
            v=hello.get("engine_version", "?"), n=health.get("narrator", "?"), p=health.get("privacy", "?")), 8000)
        if health.get("disk_low"):
            self._show_banner(self.tr("Your disk is nearly full. Saving is paused until you free some space."), restart=False)

        def world(result, error) -> None:
            if error:
                return
            self.player.set_world(result)
            self.new_game.set_world(result)
        self.bridge.request("world.get", {}, world)
        self.library.refresh()
        self.settings.refresh()
        if self.current_game and self.stack.currentWidget() is self.player:
            self.player.open(self.current_game)  # back where the player was before the engine stopped
        elif self.stack.currentWidget() is not self.player:
            self._show(self.library)

    def _engine_failed(self, message: str) -> None:
        self._show_banner(self.tr("The story engine could not start: {m}").format(m=message))

    def _engine_lost(self) -> None:
        self._show_banner(self.tr("The story engine stopped. Your story is saved up to the last line you were shown."))

    def _show_banner(self, text: str, restart: bool = True) -> None:
        self.banner.setText(text)
        self.restart.setVisible(restart)
        self.banner_box.setVisible(True)

    def _restart(self) -> None:
        self.banner.setText(self.tr("Restarting the story engine…"))
        self.restart.setVisible(False)
        self.bridge.restart()

    def _event(self, method: str, params: dict) -> None:
        if method == "engine.notice":
            self.statusBar().showMessage(params.get("message", ""), 10000)

    # -- navigation --------------------------------------------------------------------------------

    def _show(self, page: QWidget) -> None:
        self.stack.setCurrentWidget(page)
        row = next((n for n, (_, p) in enumerate(self.pages) if p is page), -1)
        self.nav.blockSignals(True)
        self.nav.setCurrentRow(row)
        self.nav.blockSignals(False)
        if page is self.library:
            self.library.refresh()
        elif page is self.new_game:
            self.new_game.reset()
        elif page is self.diagnostics:
            self.diagnostics.refresh()
        elif page is self.settings:
            self.settings.refresh()
        page.setFocus()

    def _navigate(self, row: int) -> None:
        page = self.pages[row][1]
        if page is self.player:
            if self.current_game:
                self.play(self.current_game)
            else:
                self.library.refresh()
                if item := self.library.selected():
                    self.play(item["game_id"])
                else:
                    self._show(self.library)
            return
        if page is self.saves:
            if self.current_game:
                self.open_saves(self.current_game)
            elif item := self.library.selected():
                self.open_saves(item["game_id"])
            else:
                self._show(self.library)
            return
        self._show(page)

    def play(self, game_id: str) -> None:
        self.current_game = game_id
        self._show(self.player)
        self.player.open(game_id)
        self.player.setFocus()

    def open_saves(self, game_id: str) -> None:
        self.current_game = game_id
        self.saves.open(game_id)
        self._show(self.saves)

    def _load_save(self, save_id: str) -> None:
        self._show(self.player)
        self.player.load_save(save_id)

    def _new_game_plus(self, game_id: str) -> None:
        self.bridge.request("game.new_game_plus", {"game_id": game_id},
                            lambda r, e: None if e else self.play(r["state"]["game_id"]))

    def _settings_saved(self) -> None:
        self.statusBar().showMessage(self.tr("Settings saved"), 5000)
        self.player.refresh_privacy()

    # -- preferences ----------------------------------------------------------------------------------

    def save_prefs(self) -> None:
        try:
            self.prefs.save(self.prefs_path)
        except OSError:
            pass

    def apply_prefs(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(stylesheet(self.prefs.high_contrast, self.prefs.font_size))
        self.player.apply_prefs()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.key() == Qt.Key.Key_F1:
            self.statusBar().showMessage(self.tr(
                "Space/Enter: next · 1-9: choose · H: backlog · F5/F9: quick save/load · A: auto · S: skip · "
                "V: voice · R: status · Esc: library · DecaLove {v}").format(v=__version__), 15000)
        super().keyPressEvent(event)
