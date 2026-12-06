"""Speech over the OpenAI-compatible ``/audio/speech`` API, cached on disk.

Works with cloud TTS (OpenAI and compatible services) and local servers such as
Kokoro-FastAPI, openedai-speech or LocalAI. A line is synthesised once per text, voice,
model and speed. Failure is never fatal: the caller shows the text without audio.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx

from engine.config import TTSSettings
from engine.netguard import NetworkPolicy, PrivacyBlocked, guarded_client
from engine.providers.llm import ProviderBlocked, ProviderMalformed, ProviderUnavailable, UsageSink, classify_status


class SpeechService:
    def __init__(self, settings: TTSSettings, *, api_key: str, policy: NetworkPolicy, cache: Path,
                 usage: UsageSink | None = None) -> None:
        self.settings = settings
        self.cache = cache
        self._key = api_key
        self._usage = usage
        self._client = guarded_client(policy, "tts", settings.endpoint.timeout_s)

    def voice_for(self, character_id: str | None) -> str:
        return self.settings.voices.get(character_id or "", "") or self.settings.default_voice

    def cache_path(self, text: str, voice: str) -> Path:
        endpoint = self.settings.endpoint
        key = hashlib.sha256("\x00".join([text, voice, endpoint.base_url, endpoint.model,
                                          f"{self.settings.speed:.2f}"]).encode("utf-8")).hexdigest()
        return self.cache / f"{key}.mp3"

    async def speak(self, text: str, character_id: str | None = None) -> dict:
        voice = self.voice_for(character_id)
        path = self.cache_path(text, voice)
        if path.exists() and path.stat().st_size > 0:
            return {"path": str(path), "cached": True, "voice": voice}
        endpoint = self.settings.endpoint
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        payload = {"model": endpoint.model, "input": text, "voice": voice, "speed": self.settings.speed,
                   "response_format": "mp3"}
        try:
            response = await self._client.post(f"{endpoint.base_url.rstrip('/')}/audio/speech", json=payload, headers=headers)
        except PrivacyBlocked as exc:
            raise ProviderBlocked(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"cannot reach {endpoint.base_url}: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise classify_status(response.status_code, response.text)
        audio = response.content
        if not audio or response.headers.get("content-type", "").startswith(("application/json", "text/")):
            raise ProviderMalformed("the TTS server did not return audio")
        tmp = path.with_suffix(".part")
        tmp.write_bytes(audio)
        tmp.replace(path)
        if self._usage:
            await self._usage("tts", f"tts:{endpoint.model}", endpoint.location, 0, 0)
        return {"path": str(path), "cached": False, "voice": voice}

    async def aclose(self) -> None:
        await self._client.aclose()
