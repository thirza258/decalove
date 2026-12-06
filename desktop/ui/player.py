"""The player screen: scene, dialogue, choices, free text, backlog, saves, auto and skip.

``Playback`` decides what comes next; this screen draws it and turns the player's input
into engine requests. Nothing here waits on the engine: every request answers later.
"""

from __future__ import annotations

import html
import uuid

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTextBrowser, QVBoxLayout, QWidget,
)

from desktop.bridge import EngineBridge
from desktop.playback import Decide, Ended, Failed, Fetch, Playback, Show, Wait
from desktop.prefs import Prefs
from desktop.ui.scene import SceneView

try:  # voices are optional: without QtMultimedia the story is text-only
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
except Exception:  # pragma: no cover - depends on the platform's media backend
    QAudioOutput = QMediaPlayer = None


class Voice:
    def __init__(self) -> None:
        self.player = self.output = None
        if QMediaPlayer is not None:
            try:
                self.player, self.output = QMediaPlayer(), QAudioOutput()
                self.player.setAudioOutput(self.output)
            except Exception:
                self.player = self.output = None

    @property
    def available(self) -> bool:
        return self.player is not None

    def play(self, path: str, volume: float) -> None:
        if self.player is None:
            return
        self.output.setVolume(volume)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def stop(self) -> None:
        if self.player is not None:
            self.player.stop()


class PlayerPage(QWidget):
    back = Signal()
    open_saves = Signal(str)
    new_game_plus = Signal(str)

    def __init__(self, bridge: EngineBridge, prefs: Prefs, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.prefs = prefs
        self.playback: Playback | None = None
        self.world: dict = {}
        self.names: dict[str, str] = {}
        self.player_name = ""
        self.current: dict | None = None
        self.full_text = ""
        self.typed = 0
        self.fetching = False
        self.submitting = False
        self.auto = False
        self.skip = False
        self.voice = Voice()
        self.voice_on = True
        self.pending_turn: tuple[dict, str] | None = None  # (action, request id), kept until accepted

        self.typer = QTimer(self, timeout=self._type_tick)
        self.auto_timer = QTimer(self, singleShot=True, timeout=self._auto_advance)
        self.wait_timer = QTimer(self, singleShot=True, timeout=self._advance)

        self.scene = SceneView()
        self.dialogue = QFrame(objectName="dialogue")
        self.speaker = QLabel(objectName="speaker")
        self.line = QLabel(objectName="line", wordWrap=True, textFormat=Qt.TextFormat.RichText)
        self.line.setMinimumHeight(84)
        self.line.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.line.setAccessibleName(self.tr("Dialogue"))
        box = QVBoxLayout(self.dialogue)
        box.addWidget(self.speaker)
        box.addWidget(self.line)

        self.choices = QVBoxLayout()
        self.choice_box = QWidget()
        self.choice_box.setLayout(self.choices)
        self.free_text = QLineEdit(placeholderText=self.tr("Or say what you do…"), maxLength=600)
        self.free_text.setAccessibleName(self.tr("Your action"))
        self.free_text.returnPressed.connect(self._submit_text)
        self.send = QPushButton(self.tr("Do it"), objectName="primary", clicked=self._submit_text)
        free_row = QHBoxLayout()
        free_row.addWidget(self.free_text, 1)
        free_row.addWidget(self.send)
        self.free_box = QWidget()
        self.free_box.setLayout(free_row)

        self.status = QLabel(objectName="muted")
        self.status.setAccessibleName(self.tr("Generation status"))
        self.privacy = QLabel()
        self.privacy.setAccessibleName(self.tr("Where the story is written"))
        self.panel = QLabel(objectName="muted", wordWrap=True, textFormat=Qt.TextFormat.RichText)
        self.panel.setVisible(self.prefs.show_status_panel)

        bar = QHBoxLayout()
        self.buttons: dict[str, QPushButton] = {}
        for key, label, slot in (
            ("library", self.tr("Library"), self.back.emit), ("backlog", self.tr("Backlog (H)"), self.show_backlog),
            ("save", self.tr("Saves"), lambda: self.playback and self.open_saves.emit(self.playback.game_id)),
            ("qsave", self.tr("Quick save (F5)"), self.quick_save), ("qload", self.tr("Quick load (F9)"), self.quick_load),
            ("auto", self.tr("Auto (A)"), self.toggle_auto), ("skip", self.tr("Skip (S)"), self.toggle_skip),
            ("voice", self.tr("Voice (V)"), self.toggle_voice), ("panel", self.tr("Status (R)"), self.toggle_panel),
        ):
            button = QPushButton(label, clicked=slot)
            button.setAccessibleName(label)
            if key in ("auto", "skip", "voice", "panel"):
                button.setCheckable(True)
            self.buttons[key] = button
            bar.addWidget(button)
        self.buttons["voice"].setChecked(True)
        self.buttons["panel"].setChecked(self.prefs.show_status_panel)
        bar.addStretch(1)
        bar.addWidget(self.status)
        bar.addWidget(self.privacy)

        stage = QVBoxLayout()
        stage.addLayout(bar)
        middle = QHBoxLayout()
        middle.addWidget(self.scene, 1)
        middle.addWidget(self.panel)
        stage.addLayout(middle, 1)
        stage.addWidget(self.choice_box)
        stage.addWidget(self.free_box)
        stage.addWidget(self.dialogue)
        self.setLayout(stage)
        self._hide_decision()

        for key, slot in (("Space", self._click), ("Return", self._click), ("H", self.show_backlog),
                          ("F5", self.quick_save), ("F9", self.quick_load), ("A", self.toggle_auto),
                          ("S", self.toggle_skip), ("V", self.toggle_voice), ("R", self.toggle_panel),
                          ("Escape", self.back.emit)):
            shortcut = QShortcut(QKeySequence(key), self, activated=slot)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        for n in range(1, 10):
            QShortcut(QKeySequence(str(n)), self, activated=lambda n=n: self._choose_number(n),
                      context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.bridge.event.connect(self._on_event)

    # -- opening a story --------------------------------------------------------------------

    def set_world(self, world: dict) -> None:
        self.world = world
        self.names = {c["id"]: c["name"] for c in world.get("characters", [])}
        self.scene.set_world(world)

    def apply_prefs(self) -> None:
        self.scene.text_only = self.prefs.text_only
        self.scene.update()
        self.panel.setVisible(self.prefs.show_status_panel)

    def open(self, game_id: str) -> None:
        self._stop_timers()
        self.playback = Playback(game_id)
        self.pending_turn = None
        self.fetching = self.submitting = False
        self._show_line("", self.tr("Opening your story…"))
        self._hide_decision()
        self.bridge.request("game.resume", {"game_id": game_id}, self._resumed)
        self.refresh_privacy()

    def _resumed(self, result, error) -> None:
        if error:
            self._show_line("", html.escape(str(error)))
            return
        self.player_name = result["state"]["player"]["name"]
        self.playback.resume(result)
        if result.get("scene"):
            self.scene.show_step(result["scene"])
            self._render_text(result["scene"], instant=True)
        self._update_panel(result["state"])
        self._advance()

    def refresh_privacy(self) -> None:
        def done(status, error) -> None:
            if error:
                return
            cloud = bool(status.get("cloud_possible"))  # the engine's rule, not a guess here
            self.privacy.setText(self.tr("☁ Cloud") if cloud else self.tr("● Local"))
            self.privacy.setObjectName("privacy_cloud" if cloud else "privacy_local")
            reach = ", ".join(status.get("cloud_endpoints") or []) or self.tr("nothing")
            self.privacy.setToolTip(self.tr("Narrator: {name}. Privacy mode: {mode}. Can reach the cloud: {reach}.")
                                    .format(name=status["llm"]["narrator"], mode=status["privacy"], reach=reach))
            self.privacy.style().unpolish(self.privacy)
            self.privacy.style().polish(self.privacy)
        self.bridge.request("providers.status", {}, done)

    # -- the loop -----------------------------------------------------------------------------

    def _advance(self) -> None:
        if self.playback is None or self.fetching or self.submitting:
            return
        action = self.playback.next()
        if isinstance(action, Show):
            self._present(action.step)
            if action.decide:
                self._offer(action.step)
        elif isinstance(action, Decide):
            self._present(action.step, instant=True, mark=False)
            self._offer(action.step)
        elif isinstance(action, Fetch):
            self._fetch()
        elif isinstance(action, Wait):
            if action.ambience:
                self._show_line("", f"<i>{html.escape(action.ambience[0])}</i>")
            self.status.setText(self.tr("Writing the next scene…"))
            self.wait_timer.start(max(200, action.ms))
        elif isinstance(action, Failed):
            self._offer_retry(action.message)
        elif isinstance(action, Ended):
            self._offer_ending()

    def _fetch(self) -> None:
        self.fetching = True
        game_id = self.playback.game_id

        def done(out, error) -> None:
            self.fetching = False
            if self.playback is None or self.playback.game_id != game_id:
                return
            if error:
                self._offer_retry(str(error), fetch=True)
                return
            self.status.setText("")
            self.playback.batch(out)
            self._advance()
        self.bridge.request("game.next_batch", {"game_id": game_id, "limit": 20, "wait_ms": 2500}, done)

    def _present(self, step: dict, instant: bool = False, mark: bool = True) -> None:
        self.current = step
        self.scene.show_step(step)
        self.playback.shown(step)
        if mark:
            self.bridge.request("game.mark_read", {"game_id": self.playback.game_id, "index": step["index"]}, quiet=True)
        skipping = self.skip and (not self.prefs.skip_read_only or self.playback.was_read(step))
        self._render_text(step, instant=instant or skipping or self.prefs.text_speed == 0 or self.prefs.reduce_motion)
        if self.voice_on and self.prefs.voice_auto_play and not skipping and step.get("dialogue"):
            self._speak(step)
        if step.get("type") == "ending":
            self.status.setText(self.tr("The end"))

    def _render_text(self, step: dict, instant: bool) -> None:
        dialogue = step.get("dialogue") or {}
        speaker = dialogue.get("speaker")
        if dialogue.get("text"):
            name = self.player_name if speaker == "player" else self.names.get(speaker, speaker or "")
            text = dialogue["text"]
        else:
            name, text = "", step.get("narration") or ""
        self.speaker.setText(html.escape(name or ""))
        self.full_text = text
        self.typed = 0
        self.typer.stop()
        if instant:
            self._finish_typing()
        else:
            self.line.setText("")
            self.typer.start(max(5, int(1000 / max(1, self.prefs.text_speed))))

    def _show_line(self, speaker: str, rich: str) -> None:
        self.typer.stop()
        self.speaker.setText(html.escape(speaker))
        self.line.setText(rich)
        self.full_text = ""

    def _type_tick(self) -> None:
        self.typed += 1
        self.line.setText(html.escape(self.full_text[: self.typed]))
        if self.typed >= len(self.full_text):
            self._finish_typing()

    def _finish_typing(self) -> None:
        self.typer.stop()
        self.typed = len(self.full_text)
        self.line.setText(html.escape(self.full_text))
        self.line.setAccessibleDescription(self.full_text)
        if self.choice_box.isVisible() or self.current is None or (self.current or {}).get("type") == "ending":
            return
        if self.skip:
            self.auto_timer.start(40)
        elif self.auto:
            self.auto_timer.start(self.prefs.auto_delay_ms + 30 * len(self.full_text))

    def _click(self) -> None:
        if self.free_text.hasFocus():
            return
        if self.typer.isActive():
            self._finish_typing()
            return
        if self.choice_box.isVisible():
            return
        self.auto_timer.stop()
        self._advance()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self._click()
        super().mousePressEvent(event)

    def _auto_advance(self) -> None:
        if (self.auto or self.skip) and not self.choice_box.isVisible():
            self._advance()

    # -- decisions ------------------------------------------------------------------------------

    def _clear_choices(self) -> None:
        while self.choices.count():
            item = self.choices.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _hide_decision(self) -> None:
        self._clear_choices()
        self.choice_box.setVisible(False)
        self.free_box.setVisible(False)

    def _offer(self, step: dict) -> None:
        self.auto_timer.stop()
        if self.skip:
            self.toggle_skip()  # skipping always stops at a decision
        self._clear_choices()
        for n, choice in enumerate(step.get("next_choices") or [], start=1):
            button = QPushButton(f"{n}. {choice['text']}", objectName="choice")
            button.setAccessibleName(choice["text"])
            button.clicked.connect(lambda _=False, c=choice: self._choose(step, c))
            self.choices.addWidget(button)
        self.choice_box.setVisible(self.choices.count() > 0)
        self.free_box.setVisible(True)
        self.free_text.setEnabled(True)
        self.send.setEnabled(True)
        if self.choices.count():
            self.choices.itemAt(0).widget().setFocus()
        else:
            self.free_text.setFocus()

    def _choose_number(self, n: int) -> None:
        if self.choice_box.isVisible() and n <= self.choices.count() and not self.free_text.hasFocus():
            self.choices.itemAt(n - 1).widget().click()

    def _choose(self, step: dict, choice: dict) -> None:
        self._submit({"type": "choice", "step_id": step["step_id"], "choice_id": choice["id"]})

    def _submit_text(self) -> None:
        text = self.free_text.text().strip()
        if not text or self.playback is None or self.playback.decision is None:
            return
        self._submit({"type": "text", "text": text, "step_id": self.playback.decision["step_id"]})

    def _submit(self, action: dict) -> None:
        if self.submitting or self.playback is None:
            return
        # One request id per answer: resending after a failure can never queue a second turn.
        if self.pending_turn and self.pending_turn[0] == action:
            request_id = self.pending_turn[1]
        else:
            request_id = uuid.uuid4().hex
        self.pending_turn = (action, request_id)
        self.submitting = True
        for n in range(self.choices.count()):
            self.choices.itemAt(n).widget().setEnabled(False)
        self.free_text.setEnabled(False)
        self.send.setEnabled(False)
        self.status.setText(self.tr("Sending…"))
        game_id = self.playback.game_id

        def done(result, error) -> None:
            self.submitting = False
            if self.playback is None or self.playback.game_id != game_id:
                return
            if error:
                self.status.setText(self.tr("Not sent: {error}").format(error=error))
                for n in range(self.choices.count()):
                    self.choices.itemAt(n).widget().setEnabled(True)
                self.free_text.setEnabled(True)
                self.send.setEnabled(True)
                return
            self.pending_turn = None
            if action["type"] == "text":
                self.free_text.clear()  # the player's exact words stay until accepted
            self.status.setText("")
            self._hide_decision()
            self.playback.answered()
            self._advance()
        self.bridge.request("game.submit_action", {"game_id": game_id, "action": action, "request_id": request_id}, done)

    def _offer_retry(self, message: str, fetch: bool = False) -> None:
        self._clear_choices()
        self.status.setText("")
        self._show_line("", html.escape(message))
        retry = QPushButton(self.tr("Try again"), objectName="primary")
        retry.clicked.connect(self._retry_fetch if fetch else self._retry_turn)
        self.choices.addWidget(retry)
        self.choice_box.setVisible(True)
        retry.setFocus()

    def _retry_fetch(self) -> None:
        self._hide_decision()
        self._advance()

    def _retry_turn(self) -> None:
        self._hide_decision()
        game_id = self.playback.game_id

        def done(result, error) -> None:
            if error:
                self._offer_retry(str(error))
            else:
                self._advance()
        self.bridge.request("game.retry", {"game_id": game_id}, done)

    def _offer_ending(self) -> None:
        self._clear_choices()
        again = QPushButton(self.tr("New Game+"), objectName="primary")
        again.clicked.connect(lambda: self.new_game_plus.emit(self.playback.game_id))
        leave = QPushButton(self.tr("Back to library"), clicked=self.back.emit)
        self.choices.addWidget(again)
        self.choices.addWidget(leave)
        self.choice_box.setVisible(True)

    # -- events, voice, panels ------------------------------------------------------------------

    def _on_event(self, method: str, params: dict) -> None:
        if method != "generation.progress" or not self.playback or params.get("game_id") != self.playback.game_id:
            return
        status = params.get("status")
        if status in ("queued", "running"):
            self.status.setText(self.tr("Writing the next scene…"))
        elif status == "ready":
            self.status.setText(self.tr("Next scene ready") + (self.tr(" (fallback narrator)")
                                                               if params.get("used_fallback") else ""))
        elif status == "failed":
            self.status.setText(self.tr("The scene could not be written"))

    def _speak(self, step: dict) -> None:
        dialogue = step["dialogue"]
        if not self.voice.available or dialogue.get("speaker") == "player":
            return
        index = step["index"]

        def done(result, error) -> None:
            # A voice failure never stops reading: the line is already on screen.
            if not error and self.current and self.current.get("index") == index:
                self.voice.play(result["path"], self.prefs.voice_volume)
        self.bridge.request("tts.speak", {"text": dialogue["text"][:4000], "character_id": dialogue.get("speaker")}, done)

    def toggle_voice(self) -> None:
        self.voice_on = not self.voice_on
        self.buttons["voice"].setChecked(self.voice_on)
        if not self.voice_on:
            self.voice.stop()

    def toggle_auto(self) -> None:
        self.auto = not self.auto
        self.buttons["auto"].setChecked(self.auto)
        if self.auto and not self.typer.isActive():
            self._finish_typing()

    def toggle_skip(self) -> None:
        self.skip = not self.skip
        self.buttons["skip"].setChecked(self.skip)
        if self.skip and not self.choice_box.isVisible():
            self._finish_typing()

    def toggle_panel(self) -> None:
        self.prefs.show_status_panel = not self.prefs.show_status_panel
        self.buttons["panel"].setChecked(self.prefs.show_status_panel)
        self.panel.setVisible(self.prefs.show_status_panel)
        if self.prefs.show_status_panel and self.playback:
            self.bridge.request("game.get", {"game_id": self.playback.game_id},
                                lambda r, e: None if e else self._update_panel(r["state"]))

    def _update_panel(self, state: dict) -> None:
        rows = []
        for character in state.get("characters", {}).values():
            if not character.get("met"):
                continue
            axes = ", ".join(f"{k} {v}" for k, v in sorted(character.get("relationship", {}).items()))
            rows.append(f"<b>{html.escape(character['name'])}</b><br>{html.escape(axes)}")
        world = state.get("world", {})
        header = html.escape(f"Day {world.get('day', 1)} · {world.get('weekday', '')} · {world.get('time_of_day', '')}")
        self.panel.setText(header + "<br><br>" + "<br><br>".join(rows or [self.tr("No one met yet.")]))

    def show_backlog(self) -> None:
        if not self.playback:
            return

        def done(result, error) -> None:
            if error:
                return
            dialog = QDialog(self)
            dialog.setWindowTitle(self.tr("Backlog"))
            view = QTextBrowser()
            view.setAccessibleName(self.tr("Backlog"))
            view.setHtml("".join(
                f"<p><b>{html.escape(line['speaker'] or '')}</b> {html.escape(line['text'])}</p>"
                for line in result["lines"] if line["index"] <= self.playback.read_index))
            view.moveCursor(view.textCursor().MoveOperation.End)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, rejected=dialog.reject)
            layout = QVBoxLayout(dialog)
            layout.addWidget(view)
            layout.addWidget(buttons)
            dialog.resize(720, 520)
            dialog.exec()
        self.bridge.request("game.history", {"game_id": self.playback.game_id, "limit": 2000}, done)

    def quick_save(self) -> None:
        if not self.playback:
            return
        self.bridge.request("save.create", {"game_id": self.playback.game_id, "slot": "quick", "label": "Quick save"},
                            lambda r, e: self.status.setText(str(e) if e else self.tr("Quick saved")))

    def quick_load(self) -> None:
        if not self.playback:
            return
        game_id = self.playback.game_id

        def listed(result, error) -> None:
            quick = next((s for s in (result or {}).get("saves", []) if s["slot"] == "quick"), None)
            if error or quick is None:
                self.status.setText(self.tr("No quick save yet"))
                return
            self.load_save(quick["id"])
        self.bridge.request("save.list", {"game_id": game_id}, listed)

    def load_save(self, save_id: str) -> None:
        self._stop_timers()
        self._hide_decision()

        def done(result, error) -> None:
            if error:
                QMessageBox.warning(self, self.tr("Load"), str(error))
                return
            self.playback = Playback(result["state"]["game_id"])
            self.pending_turn = None
            self.status.setText(self.tr("Loaded"))
            self._resumed(result, None)
        self.bridge.request("save.load", {"save_id": save_id}, done)

    def _stop_timers(self) -> None:
        for timer in (self.typer, self.auto_timer, self.wait_timer):
            timer.stop()
        self.voice.stop()
