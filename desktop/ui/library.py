"""Home: the library of stories, and starting a new one."""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from desktop.bridge import EngineBridge


def _ago(stamp: str) -> str:
    try:
        when = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return ""
    return when.astimezone().strftime("%Y-%m-%d %H:%M")


def _playtime(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m"


class LibraryPage(QWidget):
    play = Signal(str)
    new_game = Signal()

    def __init__(self, bridge: EngineBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.items: list[dict] = []
        title = QLabel(self.tr("Your stories"), objectName="title")
        self.search = QLineEdit(placeholderText=self.tr("Search titles"))
        self.search.setAccessibleName(self.tr("Search stories"))
        self.search.textChanged.connect(self.refresh)
        self.sort = QComboBox()
        self.sort.setAccessibleName(self.tr("Sort stories"))
        for label, key in ((self.tr("Last played"), "last_played"), (self.tr("Title"), "title"),
                           (self.tr("Created"), "created")):
            self.sort.addItem(label, key)
        self.sort.currentIndexChanged.connect(self.refresh)
        self.archived = QCheckBox(self.tr("Show archived"), toggled=self.refresh)
        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(self.search, 2)
        top.addWidget(self.sort)
        top.addWidget(self.archived)

        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Stories"))
        self.list.itemActivated.connect(lambda item: self.play.emit(item.data(Qt.ItemDataRole.UserRole)))
        self.list.currentItemChanged.connect(self._selection)
        self.empty = QLabel(self.tr("No stories yet. Start one: the opening plays right away, offline."),
                            objectName="muted", alignment=Qt.AlignmentFlag.AlignCenter)

        actions = QHBoxLayout()
        self.actions: dict[str, QPushButton] = {}
        for key, label, slot, name in (
            ("new", self.tr("New game"), self.new_game.emit, "primary"),
            ("continue", self.tr("Continue"), self._continue, "primary"),
            ("pin", self.tr("Pin"), self._pin, ""), ("archive", self.tr("Archive"), self._archive, ""),
            ("rename", self.tr("Rename"), self._rename, ""), ("export", self.tr("Export…"), self._export, ""),
            ("import", self.tr("Import…"), self._import, ""), ("delete", self.tr("Delete…"), self._delete, "danger"),
        ):
            button = QPushButton(label, clicked=slot, objectName=name)
            button.setAccessibleName(label)
            self.actions[key] = button
            actions.addWidget(button)
        actions.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty)
        layout.addLayout(actions)
        self._selection()

    def selected(self) -> dict | None:
        item = self.list.currentItem()
        if item is None:
            return None
        game_id = item.data(Qt.ItemDataRole.UserRole)
        return next((i for i in self.items if i["game_id"] == game_id), None)

    def _selection(self, *_) -> None:
        item = self.selected()
        for key in ("continue", "pin", "archive", "rename", "export", "delete"):
            self.actions[key].setEnabled(item is not None)
        if item:
            self.actions["pin"].setText(self.tr("Unpin") if item["pinned"] else self.tr("Pin"))
            self.actions["archive"].setText(self.tr("Unarchive") if item["archived"] else self.tr("Archive"))

    def refresh(self, *_) -> None:
        params = {"query": self.search.text()[:120], "sort": self.sort.currentData(),
                  "include_archived": self.archived.isChecked()}
        self.bridge.request("library.list", params, self._listed)

    def _listed(self, result, error) -> None:
        if error:
            return
        current = (self.selected() or {}).get("game_id")
        self.items = result["items"]
        self.list.clear()
        for row in self.items:
            flags = []
            if row["pinned"]:
                flags.append("📌")
            if row["archived"]:
                flags.append(self.tr("archived"))
            if row["ended"]:
                flags.append(self.tr("ended"))
            text = (f"{row['title']} {' '.join(flags)}\n"
                    f"{row['world_title']} · {self.tr('last played')} {_ago(row['last_played_at'])} · "
                    f"{_playtime(row['playtime_s'])} · {row['steps_read']} {self.tr('lines')} · "
                    f"{row['saves']} {self.tr('saves')}")
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, row["game_id"])
            item.setData(Qt.ItemDataRole.AccessibleTextRole, text.replace("\n", ". "))
            self.list.addItem(item)
            if row["game_id"] == current:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.empty.setVisible(not self.items)
        self._selection()

    def _continue(self) -> None:
        if item := self.selected():
            self.play.emit(item["game_id"])

    def _pin(self) -> None:
        if item := self.selected():
            self.bridge.request("library.update", {"game_id": item["game_id"], "pinned": not item["pinned"]},
                                lambda r, e: self.refresh())

    def _archive(self) -> None:
        if item := self.selected():
            self.bridge.request("library.update", {"game_id": item["game_id"], "archived": not item["archived"]},
                                lambda r, e: self.refresh())

    def _rename(self) -> None:
        item = self.selected()
        if not item:
            return
        text, ok = QInputDialog.getText(self, self.tr("Rename story"), self.tr("Title"), text=item["title"])
        if ok and text.strip():
            self.bridge.request("library.update", {"game_id": item["game_id"], "title": text.strip()[:120]},
                                lambda r, e: self.refresh())

    def _delete(self) -> None:
        item = self.selected()
        if not item:
            return
        answer = QMessageBox.warning(
            self, self.tr("Delete story"),
            self.tr("Delete “{title}” and all of its saves? This cannot be undone. Export it first to keep a copy.")
            .format(title=html.escape(item["title"])),
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            self.bridge.request("game.delete", {"game_id": item["game_id"], "confirm": True}, lambda r, e: self.refresh())

    def _export(self) -> None:
        item = self.selected()
        if not item:
            return
        safe = "".join(ch for ch in item["title"] if ch.isalnum() or ch in " -_").strip() or "story"
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Export story"), f"{safe}.dlstory",
                                              self.tr("DecaLove story (*.dlstory)"))
        if path:
            self.bridge.request("save.export", {"game_id": item["game_id"], "path": path},
                                lambda r, e: QMessageBox.information(
                                    self, self.tr("Export"), str(e) if e else self.tr("Saved to {path}").format(
                                        path=r["path"])))

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self.tr("Import story"), "", self.tr("DecaLove story (*.dlstory)"))
        if path:
            def done(result, error) -> None:
                if error:
                    QMessageBox.warning(self, self.tr("Import"), str(error))
                self.refresh()
            self.bridge.request("save.import", {"path": path}, done)


class NewGamePage(QWidget):
    started = Signal(str)
    cancelled = Signal()

    def __init__(self, bridge: EngineBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        title = QLabel(self.tr("New story"), objectName="title")
        self.world = QLabel(objectName="muted", wordWrap=True)
        self.name = QLineEdit(maxLength=40, placeholderText=self.tr("Your name"))
        self.pronouns = QComboBox(editable=True)
        self.pronouns.addItems(["they/them", "she/her", "he/him"])
        self.tone = QComboBox(editable=True)
        self.tone.addItems(["warm", "playful", "bittersweet", "dramatic", "slow-burn"])
        self.route = QComboBox()
        self.route.addItem(self.tr("One love interest"), "single")
        self.route.addItem(self.tr("Open to several"), "harem")
        self.focus = QComboBox()
        self.story_title = QLineEdit(maxLength=120, placeholderText=self.tr("Optional"))
        form = QFormLayout()
        for label, widget in ((self.tr("Name"), self.name), (self.tr("Pronouns"), self.pronouns),
                              (self.tr("Tone"), self.tone), (self.tr("Route"), self.route),
                              (self.tr("Romance focus"), self.focus), (self.tr("Story title"), self.story_title)):
            widget.setAccessibleName(label)
            form.addRow(label, widget)
        self.start = QPushButton(self.tr("Start"), objectName="primary", clicked=self._start)
        cancel = QPushButton(self.tr("Cancel"), clicked=self.cancelled.emit)
        self.error = QLabel(objectName="muted")
        row = QHBoxLayout()
        row.addWidget(self.start)
        row.addWidget(cancel)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.world)
        layout.addLayout(form)
        layout.addLayout(row)
        layout.addWidget(self.error)
        layout.addStretch(1)
        self.name.returnPressed.connect(self._start)

    def set_world(self, world: dict) -> None:
        self.world.setText(f"{world.get('title', '')}: {world.get('premise', '')}")
        self.focus.clear()
        self.focus.addItem(self.tr("Let the story decide"), None)
        for character in world.get("characters", []):
            if character.get("role") != "player":
                self.focus.addItem(character["name"], character["id"])

    def reset(self) -> None:
        self.error.setText("")
        self.start.setEnabled(True)
        self.name.setFocus()

    def _start(self) -> None:
        self.start.setEnabled(False)
        params = {"player_name": self.name.text().strip() or "You", "pronouns": self.pronouns.currentText()[:40],
                  "tone": self.tone.currentText()[:60], "route": self.route.currentData(),
                  "romance_focus": self.focus.currentData(), "title": self.story_title.text().strip()}

        def done(result, error) -> None:
            self.start.setEnabled(True)
            if error:
                self.error.setText(str(error))
                return
            self.started.emit(result["state"]["game_id"])
        self.bridge.request("game.create", params, done)
