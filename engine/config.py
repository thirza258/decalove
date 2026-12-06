"""Player settings: three independent provider domains, privacy, budgets and story options.

Stored as JSON in the data directory. Secrets are never in that file: they live in the
OS credential store (Keychain, Credential Manager, Secret Service) through ``keyring``,
or, where none is available, in a separate owner-only file the diagnostics report on.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.netguard import classify_url
from engine.paths import DataDir

log = logging.getLogger(__name__)
SERVICE = "DecaLove"


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Endpoint(Model):
    """An OpenAI-compatible HTTP endpoint: OpenRouter, OpenAI, Ollama, LM Studio, llama.cpp…"""

    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=200)
    timeout_s: float = Field(default=120.0, ge=5, le=900)
    #: How to ask for JSON. ``auto`` tries a strict schema, then JSON mode, then a prompt.
    structured: Literal["auto", "json_schema", "json_object", "prompt"] = "auto"
    #: Name of the secret holding this endpoint's API key; empty for keyless local servers.
    secret: str = Field(default="", max_length=60)

    @property
    def location(self) -> str:
        return classify_url(self.base_url) if self.base_url else "local"


class LLMSettings(Model):
    #: Off means the authored, deterministic narrator writes the story.
    enabled: bool = False
    primary: Endpoint = Field(default_factory=lambda: Endpoint(base_url="http://localhost:11434/v1", model="llama3.1"))
    fallback: Endpoint | None = None
    #: A fallback that is a cloud endpoint is used only when this is on (and never in local-only mode).
    cloud_fallback: bool = False
    #: Which endpoint reads the player's typed intent; "scripted" keeps it deterministic.
    intent_model: Literal["primary", "fallback", "scripted"] = "primary"
    temperature: float = Field(default=0.85, ge=0, le=2)
    max_output_tokens: int = Field(default=6000, ge=500, le=32000)


class TTSSettings(Model):
    enabled: bool = False
    #: OpenAI-compatible ``/audio/speech``: OpenAI, Kokoro-FastAPI, openedai-speech, LocalAI…
    endpoint: Endpoint = Field(default_factory=lambda: Endpoint(base_url="http://localhost:8880/v1", model="kokoro", timeout_s=60))
    default_voice: str = Field(default="af_heart", max_length=80)
    voices: dict[str, str] = Field(default_factory=dict)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    auto_play: bool = True
    volume: float = Field(default=0.9, ge=0, le=1)


class ImageSettings(Model):
    enabled: bool = False
    provider: Literal["a1111", "openai", "openrouter"] = "a1111"
    endpoint: Endpoint = Field(default_factory=lambda: Endpoint(base_url="http://localhost:7860", model="", timeout_s=300))
    quality: Literal["draft", "standard", "high"] = "standard"
    width: int = Field(default=1024, ge=256, le=2048)
    height: int = Field(default=576, ge=256, le=2048)
    #: Share of new scenes that may ask for fresh art; the rest reuse cache or placeholders.
    frequency: float = Field(default=0.25, ge=0, le=1)
    cache_limit_mb: int = Field(default=2048, ge=50, le=200000)


class PrivacySettings(Model):
    mode: Literal["local-only", "hybrid", "cloud"] = "local-only"
    #: Set once the player has read what cloud providers receive.
    cloud_disclosure_accepted: bool = False


class BudgetSettings(Model):
    monthly_cloud_tokens: int | None = Field(default=None, ge=1000)
    warn_at_percent: int = Field(default=80, ge=1, le=100)
    hard_stop: bool = False
    #: Optional price, so usage can be shown as an estimated cost (always labelled an estimate).
    usd_per_million_tokens: float | None = Field(default=None, ge=0)


class StorySettings(Model):
    #: ``endless`` never authorises a finale; ``enabled`` lets the Director end a story
    #: once it has earned one (no earlier than ``ending_min_steps``). Neither is a cap.
    endings: Literal["enabled", "endless"] = "enabled"
    ending_min_steps: int = Field(default=300, ge=50, le=100000)
    context_chars: int = Field(default=24000, ge=4000, le=200000)
    memory_budget: int = Field(default=1200, ge=200, le=20000)
    autosave_every_steps: int = Field(default=20, ge=0, le=1000)


class EngineSettings(Model):
    version: Literal[1] = 1
    llm: LLMSettings = Field(default_factory=LLMSettings)
    tts: TTSSettings = Field(default_factory=TTSSettings)
    image: ImageSettings = Field(default_factory=ImageSettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    budget: BudgetSettings = Field(default_factory=BudgetSettings)
    story: StorySettings = Field(default_factory=StorySettings)


PRESETS = {
    "local-first": {"privacy": {"mode": "local-only"}, "llm": {"cloud_fallback": False}},
    "cloud-first": {"privacy": {"mode": "cloud"}},
    "hybrid": {"privacy": {"mode": "hybrid"}},
}


def merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for key, value in patch.items():
        out[key] = merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


class SecretStore:
    """Secrets by name. The OS keyring when it works; otherwise an owner-only file."""

    def __init__(self, data: DataDir) -> None:
        self.file = data.secrets_file
        self.backend = "file"
        self._keyring = None
        #: Every secret value this process has seen, so logging can redact keys added later.
        self.seen: set[str] = set()
        if os.environ.get("DECALOVE_SECRET_STORE", "keyring") == "keyring":
            try:
                import keyring
                from keyring.backends.fail import Keyring as FailKeyring

                if not isinstance(keyring.get_keyring(), FailKeyring):
                    self._keyring = keyring
                    self.backend = "keyring"
            except Exception:  # no usable OS store: fall back, and say so in diagnostics
                self._keyring = None

    def _read_file(self) -> dict[str, str]:
        try:
            return json.loads(self.file.read_text())
        except (OSError, ValueError):
            return {}

    def get(self, name: str) -> str:
        if not name:
            return ""
        if self._keyring is not None:
            try:
                value = self._keyring.get_password(SERVICE, name) or ""
            except Exception:
                log.warning("keyring read failed for %s", name)
                return ""
        else:
            value = self._read_file().get(name, "")
        if value:
            self.seen.add(value)
        return value

    def set(self, name: str, value: str) -> None:
        if value:
            self.seen.add(value)
        if self._keyring is not None:
            if value:
                self._keyring.set_password(SERVICE, name, value)
            else:
                try:
                    self._keyring.delete_password(SERVICE, name)
                except Exception:
                    pass
            return
        values = self._read_file()
        if value:
            values[name] = value
        else:
            values.pop(name, None)
        tmp = self.file.with_suffix(".tmp")
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
        # Created owner-only from the start: there is no moment the keys are world-readable.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(values))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.file)

    def values(self, names: list[str]) -> list[str]:
        return [value for value in (self.get(name) for name in names) if value]


def load_settings(data: DataDir) -> EngineSettings:
    try:
        return EngineSettings.model_validate(json.loads(data.settings_file.read_text()))
    except FileNotFoundError:
        return EngineSettings()
    except (OSError, ValueError):
        log.warning("settings.json unreadable; keeping a copy and starting from defaults")
        try:
            os.replace(data.settings_file, data.settings_file.with_suffix(".broken.json"))
        except OSError:
            pass
        return EngineSettings()


def save_settings(data: DataDir, settings: EngineSettings) -> None:
    tmp = data.settings_file.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(settings.model_dump(mode="json"), indent=2))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, data.settings_file)
