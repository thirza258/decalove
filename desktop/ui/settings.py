"""Settings: privacy, the three provider domains, budgets, story options and display.

Provider, privacy and story settings belong to the engine and are saved there; display
preferences are the UI's own. API keys go to the OS credential store through the engine
and are never shown again: a field only says whether one is saved.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from desktop.bridge import EngineBridge
from desktop.prefs import Prefs
from shared.i18n import LANGUAGES

DISCLOSURE = (
    "Cloud providers receive what they need to do their job, over an encrypted connection:\n\n"
    "• Language model: the story so far (recent scenes, summaries, character descriptions and memories) "
    "and your typed actions.\n"
    "• Voices: the text of each line to be spoken.\n"
    "• Images: scene and character descriptions used as image prompts.\n\n"
    "Each provider's own privacy policy and pricing apply. DecaLove sends no telemetry and keeps your saves on "
    "this computer. You can return to local-only at any time; it is enforced for every request."
)

LOCAL_SETUP = (
    "<b>Run models on this computer</b> (optional; the authored narrator works with nothing installed).<br><br>"
    "<b>Story (LLM):</b> any OpenAI-compatible server. Ollama: install, run <code>ollama pull llama3.1</code>, "
    "endpoint <code>http://localhost:11434/v1</code>. LM Studio: start its server, endpoint "
    "<code>http://localhost:1234/v1</code>. llama.cpp: <code>llama-server -m model.gguf</code>, endpoint "
    "<code>http://localhost:8080/v1</code>.<br>"
    "<b>Voices (TTS):</b> an OpenAI-compatible <code>/audio/speech</code> server such as Kokoro-FastAPI, "
    "endpoint <code>http://localhost:8880/v1</code>.<br>"
    "<b>Images:</b> AUTOMATIC1111 / Forge started with <code>--api</code>, endpoint <code>http://localhost:7860</code>.<br><br>"
    "Large models are never downloaded by DecaLove; you choose and install them, and their licences apply. "
    "Local inference still uses your electricity, storage and hardware."
)


class EndpointForm(QWidget):
    def __init__(self, secret: str, keyed: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.secret_name = secret
        self.base_url = QLineEdit(placeholderText="http://localhost:11434/v1")
        self.model = QLineEdit()
        self.timeout = QSpinBox(minimum=5, maximum=900, suffix=" s")
        self.structured = QComboBox()
        self.structured.addItems(["auto", "json_schema", "json_object", "prompt"])
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.clear_key = QCheckBox(self.tr("Remove saved key"))
        self.location = QLabel(objectName="muted")
        form = QFormLayout(self)
        form.addRow(self.tr("Endpoint"), self.base_url)
        form.addRow(self.tr("Model"), self.model)
        form.addRow(self.tr("Timeout"), self.timeout)
        form.addRow(self.tr("Structured output"), self.structured)
        if keyed:
            row = QHBoxLayout()
            row.addWidget(self.key, 1)
            row.addWidget(self.clear_key)
            form.addRow(self.tr("API key"), row)
        form.addRow("", self.location)
        for label, widget in (("Endpoint", self.base_url), ("Model", self.model), ("API key", self.key)):
            widget.setAccessibleName(f"{secret} {label}")

    def load(self, endpoint: dict | None, has_key: bool, location: str | None) -> None:
        endpoint = endpoint or {}
        self.base_url.setText(endpoint.get("base_url", ""))
        self.model.setText(endpoint.get("model", ""))
        self.timeout.setValue(int(endpoint.get("timeout_s", 120)))
        self.structured.setCurrentText(endpoint.get("structured", "auto"))
        self.key.clear()
        self.clear_key.setChecked(False)
        self.key.setPlaceholderText(self.tr("•••••• saved (type to replace)") if has_key else self.tr("none (local servers need none)"))
        self.location.setText(self.tr("Runs on: {where}").format(where=location) if location else "")

    def value(self) -> dict:
        return {"base_url": self.base_url.text().strip(), "model": self.model.text().strip(),
                "timeout_s": float(self.timeout.value()), "structured": self.structured.currentText(),
                "secret": self.secret_name}

    def secret(self) -> str | None:
        if self.clear_key.isChecked():
            return ""
        return self.key.text().strip() or None


class SettingsPage(QWidget):
    saved = Signal()
    prefs_changed = Signal()

    def __init__(self, bridge: EngineBridge, prefs: Prefs, save_prefs: Callable[[], None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.prefs = prefs
        self.save_prefs = save_prefs
        self.view: dict = {}
        self.tabs = QTabWidget()

        # Privacy
        self.mode = QComboBox()
        for label, key in ((self.tr("Local only: nothing leaves this computer"), "local-only"),
                           (self.tr("Hybrid: local first, cloud where you configure it"), "hybrid"),
                           (self.tr("Cloud: use the cloud providers you configure"), "cloud")):
            self.mode.addItem(label, key)
        self.mode.setAccessibleName(self.tr("Privacy mode"))
        self.preset = QComboBox()
        self.preset.addItem(self.tr("(no preset)"), "")
        for key in ("local-first", "hybrid", "cloud-first"):
            self.preset.addItem(key, key)
        self.effective = QLabel(objectName="muted", wordWrap=True)
        privacy = QWidget()
        form = QFormLayout(privacy)
        form.addRow(self.tr("Mode"), self.mode)
        form.addRow(self.tr("Preset"), self.preset)
        form.addRow("", self.effective)
        disclosure = QLabel(DISCLOSURE, wordWrap=True, objectName="muted")
        form.addRow(self.tr("What cloud providers receive"), disclosure)
        self.tabs.addTab(privacy, self.tr("Privacy"))

        # Story (LLM)
        self.llm_enabled = QCheckBox(self.tr("Use a language model (off: the authored offline narrator writes the story)"))
        self.primary = EndpointForm("llm.primary")
        self.fallback_enabled = QCheckBox(self.tr("Use a fallback model when the primary fails"))
        self.fallback = EndpointForm("llm.fallback")
        self.cloud_fallback = QCheckBox(self.tr("Allow a cloud fallback (never in local-only mode)"))
        self.intent = QComboBox()
        self.intent.addItems(["primary", "fallback", "scripted"])
        self.temperature = QDoubleSpinBox(minimum=0, maximum=2, singleStep=0.05)
        llm = QWidget()
        box = QVBoxLayout(llm)
        box.addWidget(self.llm_enabled)
        box.addWidget(self._group(self.tr("Primary"), self.primary))
        box.addWidget(self.fallback_enabled)
        box.addWidget(self._group(self.tr("Fallback"), self.fallback))
        box.addWidget(self.cloud_fallback)
        extra = QFormLayout()
        extra.addRow(self.tr("Reads typed actions"), self.intent)
        extra.addRow(self.tr("Temperature"), self.temperature)
        box.addLayout(extra)
        box.addLayout(self._test_row("llm"))
        self.tabs.addTab(self._scroll(llm), self.tr("Story model"))

        # Voices
        self.tts_enabled = QCheckBox(self.tr("Speak dialogue (failures never stop reading)"))
        self.tts = EndpointForm("tts")
        self.voice = QLineEdit()
        self.speed = QDoubleSpinBox(minimum=0.5, maximum=2.0, singleStep=0.1)
        self.voices = QLineEdit(placeholderText="hana=af_bella, aiko=af_sky")
        tts = QWidget()
        box = QVBoxLayout(tts)
        box.addWidget(self.tts_enabled)
        box.addWidget(self._group(self.tr("Speech endpoint"), self.tts))
        extra = QFormLayout()
        extra.addRow(self.tr("Default voice"), self.voice)
        extra.addRow(self.tr("Character voices"), self.voices)
        extra.addRow(self.tr("Speed"), self.speed)
        box.addLayout(extra)
        box.addLayout(self._test_row("tts"))
        self.tabs.addTab(self._scroll(tts), self.tr("Voices"))

        # Images
        self.image_enabled = QCheckBox(self.tr("Generate scene art (failures fall back to drawn placeholders)"))
        self.image_provider = QComboBox()
        self.image_provider.addItems(["a1111", "openai", "openrouter"])
        self.image = EndpointForm("image")
        self.quality = QComboBox()
        self.quality.addItems(["draft", "standard", "high"])
        self.frequency = QDoubleSpinBox(minimum=0, maximum=1, singleStep=0.05)
        image = QWidget()
        box = QVBoxLayout(image)
        box.addWidget(self.image_enabled)
        extra = QFormLayout()
        extra.addRow(self.tr("Provider"), self.image_provider)
        extra.addRow(self.tr("Quality"), self.quality)
        extra.addRow(self.tr("Share of new scenes"), self.frequency)
        box.addLayout(extra)
        box.addWidget(self._group(self.tr("Image endpoint"), self.image))
        box.addLayout(self._test_row("image"))
        self.tabs.addTab(self._scroll(image), self.tr("Images"))

        # Budget and story
        self.monthly = QSpinBox(minimum=0, maximum=2_000_000_000, singleStep=100_000, specialValueText=self.tr("no limit"))
        self.warn = QSpinBox(minimum=1, maximum=100, suffix=" %")
        self.hard_stop = QCheckBox(self.tr("Stop cloud requests when the budget is used up"))
        self.price = QDoubleSpinBox(minimum=0, maximum=1000, decimals=3, specialValueText=self.tr("unknown"))
        self.endings = QComboBox()
        self.endings.addItem(self.tr("Endings allowed when the story earns one"), "enabled")
        self.endings.addItem(self.tr("Endless: never end the story"), "endless")
        self.min_steps = QSpinBox(minimum=50, maximum=100000)
        self.autosave = QSpinBox(minimum=0, maximum=1000, specialValueText=self.tr("off"))
        budget = QWidget()
        form = QFormLayout(budget)
        form.addRow(self.tr("Monthly cloud tokens"), self.monthly)
        form.addRow(self.tr("Warn at"), self.warn)
        form.addRow("", self.hard_stop)
        form.addRow(self.tr("Price per million tokens (USD, for estimates)"), self.price)
        form.addRow(self.tr("Endings"), self.endings)
        form.addRow(self.tr("Earliest ending (lines)"), self.min_steps)
        form.addRow(self.tr("Autosave every (lines)"), self.autosave)
        self.tabs.addTab(budget, self.tr("Budget and story"))

        # Display (UI only)
        self.text_speed = QSpinBox(minimum=0, maximum=400, suffix=self.tr(" chars/s"), specialValueText=self.tr("instant"))
        self.font_size = QSpinBox(minimum=11, maximum=32, suffix=" px")
        self.high_contrast = QCheckBox(self.tr("High contrast"))
        self.reduce_motion = QCheckBox(self.tr("Reduce motion (no typing effect)"))
        self.text_only = QCheckBox(self.tr("Text only (no art)"))
        self.auto_delay = QSpinBox(minimum=200, maximum=10000, singleStep=100, suffix=" ms")
        self.skip_read = QCheckBox(self.tr("Skip only lines already read"))
        self.voice_auto = QCheckBox(self.tr("Play voices automatically"))
        self.volume = QDoubleSpinBox(minimum=0, maximum=1, singleStep=0.05)
        self.language = QComboBox()
        self.language.addItem(self.tr("System language"), "")
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setAccessibleName(self.tr("Language"))
        display = QWidget()
        form = QFormLayout(display)
        form.addRow(self.tr("Language"), self.language)
        form.addRow("", QLabel(self.tr("A new language shows after DecaLove restarts."), objectName="muted"))
        form.addRow(self.tr("Text speed"), self.text_speed)
        form.addRow(self.tr("Font size"), self.font_size)
        for widget in (self.high_contrast, self.reduce_motion, self.text_only, self.skip_read, self.voice_auto):
            form.addRow("", widget)
        form.addRow(self.tr("Auto mode pause"), self.auto_delay)
        form.addRow(self.tr("Voice volume"), self.volume)
        self.tabs.addTab(display, self.tr("Display"))

        self.tabs.addTab(self._scroll(QLabel(LOCAL_SETUP, wordWrap=True)), self.tr("Local model setup"))

        self.secret_store = QLabel(objectName="muted")
        save = QPushButton(self.tr("Save settings"), objectName="primary", clicked=self.save)
        revert = QPushButton(self.tr("Revert"), clicked=self.refresh)
        row = QHBoxLayout()
        row.addWidget(save)
        row.addWidget(revert)
        row.addStretch(1)
        row.addWidget(self.secret_store)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("Settings"), objectName="title"))
        layout.addWidget(self.tabs, 1)
        layout.addLayout(row)

    # -- helpers --------------------------------------------------------------------------------

    @staticmethod
    def _group(title: str, widget: QWidget) -> QGroupBox:
        group = QGroupBox(title)
        QVBoxLayout(group).addWidget(widget)
        return group

    @staticmethod
    def _scroll(widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(widget)
        return area

    def _test_row(self, domain: str) -> QHBoxLayout:
        result = QLabel(objectName="muted", wordWrap=True)
        button = QPushButton(self.tr("Test connection"))
        button.setAccessibleName(self.tr("Test {domain} connection").format(domain=domain))

        def done(out, error) -> None:
            button.setEnabled(True)
            if error:
                result.setText(str(error))
            else:
                where = out.get("location", "")
                result.setText(("✓ " if out["ok"] else "✗ ") + out.get("message", "") + (f" ({where})" if where else ""))

        def run() -> None:
            button.setEnabled(False)
            result.setText(self.tr("Testing… (save settings first to test new values)"))
            self.bridge.request("providers.test", {"domain": domain}, done)
        button.clicked.connect(run)
        row = QHBoxLayout()
        row.addWidget(button)
        row.addWidget(result, 1)
        return row

    # -- load and save ------------------------------------------------------------------------------

    def refresh(self) -> None:
        self.bridge.request("settings.get", {}, self._loaded)
        p = self.prefs
        self.text_speed.setValue(p.text_speed)
        self.font_size.setValue(p.font_size)
        self.high_contrast.setChecked(p.high_contrast)
        self.reduce_motion.setChecked(p.reduce_motion)
        self.text_only.setChecked(p.text_only)
        self.auto_delay.setValue(p.auto_delay_ms)
        self.skip_read.setChecked(p.skip_read_only)
        self.voice_auto.setChecked(p.voice_auto_play)
        self.volume.setValue(p.voice_volume)
        self.language.setCurrentIndex(max(self.language.findData(p.language), 0))

    def _loaded(self, view: dict | None, error) -> None:
        if error:
            return
        self.view = view
        s, secrets, where = view["settings"], view["secrets"], view["locations"]
        self.mode.setCurrentIndex(max(0, self.mode.findData(s["privacy"]["mode"])))
        self.preset.setCurrentIndex(0)
        effective = view.get("effective_privacy", s["privacy"]["mode"])
        self.effective.setText(self.tr("Enforced now: {mode}.").format(mode=effective) + (
            self.tr(" Cloud stays off until you accept the disclosure.") if effective != s["privacy"]["mode"] else ""))
        llm = s["llm"]
        self.llm_enabled.setChecked(llm["enabled"])
        self.primary.load(llm["primary"], secrets["llm.primary"], where.get("llm.primary"))
        self.fallback_enabled.setChecked(llm["fallback"] is not None)
        self.fallback.load(llm["fallback"], secrets["llm.fallback"], where.get("llm.fallback"))
        self.cloud_fallback.setChecked(llm["cloud_fallback"])
        self.intent.setCurrentText(llm["intent_model"])
        self.temperature.setValue(llm["temperature"])
        tts = s["tts"]
        self.tts_enabled.setChecked(tts["enabled"])
        self.tts.load(tts["endpoint"], secrets["tts"], where.get("tts"))
        self.voice.setText(tts["default_voice"])
        self.voices.setText(", ".join(f"{k}={v}" for k, v in tts["voices"].items()))
        self.speed.setValue(tts["speed"])
        image = s["image"]
        self.image_enabled.setChecked(image["enabled"])
        self.image_provider.setCurrentText(image["provider"])
        self.image.load(image["endpoint"], secrets["image"], where.get("image"))
        self.quality.setCurrentText(image["quality"])
        self.frequency.setValue(image["frequency"])
        budget, story = s["budget"], s["story"]
        self.monthly.setValue(budget["monthly_cloud_tokens"] or 0)
        self.warn.setValue(budget["warn_at_percent"])
        self.hard_stop.setChecked(budget["hard_stop"])
        self.price.setValue(budget["usd_per_million_tokens"] or 0)
        self.endings.setCurrentIndex(max(0, self.endings.findData(story["endings"])))
        self.min_steps.setValue(story["ending_min_steps"])
        self.autosave.setValue(story["autosave_every_steps"])
        self.secret_store.setText(self.tr("Keys are kept in: {store}").format(
            store=self.tr("the system keychain") if view["secret_store"] == "keyring"
            else self.tr("an owner-only file (no system keychain found)")))

    def _patch(self) -> dict[str, Any]:
        voices = {}
        for pair in self.voices.text().split(","):
            if "=" in pair:
                key, value = pair.split("=", 1)
                if key.strip() and value.strip():
                    voices[key.strip()] = value.strip()
        monthly = self.monthly.value()
        patch = {
            "privacy": {"mode": self.mode.currentData()},
            "llm": {"enabled": self.llm_enabled.isChecked(), "primary": self.primary.value(),
                    "fallback": self.fallback.value() if self.fallback_enabled.isChecked() else None,
                    "cloud_fallback": self.cloud_fallback.isChecked(), "intent_model": self.intent.currentText(),
                    "temperature": self.temperature.value()},
            "tts": {"enabled": self.tts_enabled.isChecked(), "endpoint": self.tts.value(),
                    "default_voice": self.voice.text().strip() or "af_heart", "voices": voices, "speed": self.speed.value()},
            "image": {"enabled": self.image_enabled.isChecked(), "provider": self.image_provider.currentText(),
                      "endpoint": self.image.value(), "quality": self.quality.currentText(),
                      "frequency": self.frequency.value()},
            "budget": {"monthly_cloud_tokens": monthly if monthly >= 1000 else None, "warn_at_percent": self.warn.value(),
                       "hard_stop": self.hard_stop.isChecked(),
                       "usd_per_million_tokens": self.price.value() or None},
            "story": {"endings": self.endings.currentData(), "ending_min_steps": self.min_steps.value(),
                      "autosave_every_steps": self.autosave.value()},
        }
        if self.preset.currentData():
            patch["preset"] = self.preset.currentData()
        return patch

    def save(self) -> None:
        p = self.prefs
        p.text_speed, p.font_size = self.text_speed.value(), self.font_size.value()
        p.high_contrast, p.reduce_motion, p.text_only = (self.high_contrast.isChecked(), self.reduce_motion.isChecked(),
                                                         self.text_only.isChecked())
        p.auto_delay_ms, p.skip_read_only = self.auto_delay.value(), self.skip_read.isChecked()
        p.voice_auto_play, p.voice_volume = self.voice_auto.isChecked(), self.volume.value()
        p.language = self.language.currentData() or ""
        self.save_prefs()
        self.prefs_changed.emit()

        patch = self._patch()
        mode = patch.get("preset") and {"local-first": "local-only", "hybrid": "hybrid",
                                        "cloud-first": "cloud"}[patch["preset"]] or patch["privacy"]["mode"]
        accepted = (self.view.get("settings") or {}).get("privacy", {}).get("cloud_disclosure_accepted", False)
        if mode != "local-only" and not accepted:
            answer = QMessageBox.question(self, self.tr("Before using cloud providers"), DISCLOSURE + "\n\n" +
                                          self.tr("Allow cloud providers?"),
                                          QMessageBox.StandardButton.No | QMessageBox.StandardButton.Yes,
                                          QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                patch["privacy"]["cloud_disclosure_accepted"] = True
        secrets = {form.secret_name: value for form in (self.primary, self.fallback, self.tts, self.image)
                   if (value := form.secret()) is not None}

        def done(view, error) -> None:
            if error:
                QMessageBox.warning(self, self.tr("Settings"), str(error))
                return
            self._loaded(view, None)
            self.saved.emit()
        self.bridge.request("settings.update", {"patch": patch, "secrets": secrets}, done)
