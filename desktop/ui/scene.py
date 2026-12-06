"""The stage: background, character sprites and expressions.

Art comes, in order, from images the engine generated for the step, from the player's own
art in the data folder (``assets/backgrounds/<location>.png``,
``assets/characters/<id>_<expression>.png`` or ``<id>.png``), and otherwise from drawn
placeholders in each character's and place's palette, so a story never waits for art.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

EXTENSIONS = (".png", ".webp", ".jpg", ".jpeg")


class SceneView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(480, 270)
        self.setAccessibleName(self.tr("Scene"))
        self.world: dict = {}
        self.art_dir: Path | None = None
        self.step: dict | None = None
        self.text_only = False
        self._cache: dict[str, QPixmap | None] = {}

    def set_world(self, world: dict) -> None:
        self.world = world
        self.art_dir = Path(world["art_dir"]) if world.get("art_dir") else None
        self._cache.clear()
        self.update()

    def show_step(self, step: dict | None) -> None:
        self.step = step
        if step:
            names = ", ".join(self._name(c) for c in step.get("characters") or [])
            place = self._location(step.get("location", "")).get("name", step.get("location", ""))
            self.setAccessibleDescription(self.tr("{place}. On screen: {names}").format(place=place, names=names or "-"))
        self.update()

    # -- lookups -------------------------------------------------------------------------------

    def _location(self, location_id: str) -> dict:
        return next((l for l in self.world.get("locations", []) if l["id"] == location_id), {})

    def _character(self, character_id: str) -> dict:
        return next((c for c in self.world.get("characters", []) if c["id"] == character_id), {})

    def _name(self, character_id: str) -> str:
        return self._character(character_id).get("name", character_id)

    def _pixmap(self, path: str | Path | None) -> QPixmap | None:
        if not path:
            return None
        key = str(path)
        if key not in self._cache:
            pixmap = QPixmap(key) if Path(key).is_file() else QPixmap()
            self._cache[key] = None if pixmap.isNull() else pixmap
        return self._cache[key]

    def _user_art(self, folder: str, *names: str) -> QPixmap | None:
        if self.art_dir is None:
            return None
        for name in names:
            for ext in EXTENSIONS:
                pixmap = self._pixmap(self.art_dir / folder / f"{name}{ext}")
                if pixmap:
                    return pixmap
        return None

    # -- painting ------------------------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        step = self.step or {}
        location = self._location(step.get("location", ""))
        if self.text_only:
            painter.fillRect(rect, QColor("#15131c"))
            return
        background = (self._pixmap((step.get("background_asset") or {}).get("path"))
                      or self._user_art("backgrounds", step.get("location", "")))
        if background:
            scaled = background.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                       Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(int((self.width() - scaled.width()) / 2), int((self.height() - scaled.height()) / 2), scaled)
        else:
            colours = location.get("palette") or ["#6c7ae0", "#1b1f3b"]
            gradient = QLinearGradient(QPointF(0, 0), QPointF(0, rect.height()))
            gradient.setColorAt(0, QColor(colours[0]).lighter(115))
            gradient.setColorAt(1, QColor(colours[-1]))
            painter.fillRect(rect, gradient)
        if location.get("name"):
            painter.setPen(QColor(255, 255, 255, 170))
            font = QFont(self.font())
            font.setPointSizeF(max(9.0, font.pointSizeF() * 0.85))
            painter.setFont(font)
            painter.drawText(QRectF(14, 10, rect.width() - 28, 24), Qt.AlignmentFlag.AlignLeft, location["name"])
        self._paint_characters(painter, rect, step)

    def _paint_characters(self, painter: QPainter, rect: QRectF, step: dict) -> None:
        cast = [c for c in step.get("characters") or [] if c and c != "player"][:4]
        if not cast:
            return
        speaker = ((step.get("dialogue") or {}).get("speaker")) or ""
        emotions = step.get("emotion") or {}
        if (step.get("dialogue") or {}).get("emotion") and speaker:
            emotions = {**emotions, speaker: step["dialogue"]["emotion"]}
        generated = self._pixmap((step.get("character_asset") or {}).get("path")) if len(cast) == 1 else None
        slot = rect.width() / (len(cast) + 1)
        height = min(rect.height() * 0.82, slot * 2.4)
        for n, character_id in enumerate(cast, start=1):
            x = slot * n
            dim = bool(speaker) and speaker != character_id
            expression = emotions.get(character_id, "neutral")
            art = generated or self._user_art("characters", f"{character_id}_{expression}", character_id)
            painter.save()
            if dim:
                painter.setOpacity(0.72)
            if art:
                scaled = art.scaledToHeight(int(height), Qt.TransformationMode.SmoothTransformation)
                painter.drawPixmap(int(x - scaled.width() / 2), int(rect.height() - scaled.height()), scaled)
            else:
                self._placeholder(painter, rect, x, height, self._character(character_id), expression)
            painter.restore()

    def _placeholder(self, painter: QPainter, rect: QRectF, x: float, height: float, character: dict,
                     expression: str) -> None:
        colours = character.get("palette") or ["#888888", "#333333"]
        base = rect.height()
        head = height * 0.1
        shoulders = base - height * 0.72
        body = QPainterPath()
        body.addRoundedRect(QRectF(x - height * 0.14, shoulders, height * 0.28, height * 0.76), height * 0.1, height * 0.1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colours[-1]))
        painter.drawPath(body)
        painter.setBrush(QColor(colours[0]))
        painter.drawEllipse(QPointF(x, shoulders - head * 0.9), head, head)
        painter.setPen(QColor(255, 255, 255, 230))
        label = character.get("name", "?")
        if expression and expression != "neutral":
            label += f" · {expression}"
        painter.drawText(QRectF(x - height * 0.4, shoulders + height * 0.12, height * 0.8, 28),
                         Qt.AlignmentFlag.AlignCenter, label)
