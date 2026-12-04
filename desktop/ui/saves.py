"""Save manager: every slot of a story, with load, delete and new saves. No slot limits."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from desktop.bridge import EngineBridge

SLOT_NAMES = {"quick": "Quick", "auto": "Auto", "manual": "Manual", "before-load": "Before loading"}


class SavesPage(QWidget):
    load = Signal(str)  # save id
    back = Signal()

    def __init__(self, bridge: EngineBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.game_id: str | None = None
        self.saves: list[dict] = []
        self.title = QLabel(self.tr("Saves"), objectName="title")
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([self.tr("Name"), self.tr("Kind"), self.tr("Saved"), self.tr("Line"),
                                              self.tr("Last event")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setAccessibleName(self.tr("Saves"))
        self.table.doubleClicked.connect(self._load)
        row = QHBoxLayout()
        for label, slot, name in ((self.tr("Save now…"), self._create, "primary"), (self.tr("Load"), self._load, ""),
                                  (self.tr("Delete…"), self._delete, "danger"), (self.tr("Back"), self.back.emit, "")):
            button = QPushButton(label, clicked=slot, objectName=name)
            button.setAccessibleName(label)
            row.addWidget(button)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(QLabel(self.tr("Loading a save rewinds the story. Where you were is kept as “Before loading”."),
                                objectName="muted"))
        layout.addWidget(self.table, 1)
        layout.addLayout(row)

    def open(self, game_id: str) -> None:
        self.game_id = game_id
        self.refresh()

    def refresh(self) -> None:
        if self.game_id:
            self.bridge.request("save.list", {"game_id": self.game_id}, self._listed)

    def _listed(self, result, error) -> None:
        if error:
            return
        self.saves = result["saves"]
        self.table.setRowCount(len(self.saves))
        for row, save in enumerate(self.saves):
            try:
                when = datetime.fromisoformat(save["created_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
            except ValueError:
                when = save["created_at"]
            for column, value in enumerate((save["label"], SLOT_NAMES.get(save["slot"], save["slot"]), when,
                                            str(save["step_index"] + 1), save["summary"])):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, save["id"])
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()

    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        return self.saves[row] if 0 <= row < len(self.saves) else None

    def _create(self) -> None:
        label, ok = QInputDialog.getText(self, self.tr("Save"), self.tr("Name this save"))
        if ok:
            self.bridge.request("save.create", {"game_id": self.game_id, "slot": "manual", "label": label.strip()[:120]},
                                lambda r, e: QMessageBox.warning(self, self.tr("Save"), str(e)) if e else self.refresh())

    def _load(self, *_) -> None:
        if save := self._selected():
            self.load.emit(save["id"])

    def _delete(self) -> None:
        save = self._selected()
        if not save:
            return
        answer = QMessageBox.warning(self, self.tr("Delete save"),
                                     self.tr("Delete the save “{label}”? This cannot be undone.").format(label=save["label"]),
                                     QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
                                     QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            self.bridge.request("save.delete", {"save_id": save["id"], "confirm": True}, lambda r, e: self.refresh())
