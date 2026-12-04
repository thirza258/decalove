"""Image generation adapters: AUTOMATIC1111-compatible (local SD/SDXL), OpenAI images, OpenRouter.

They implement the engine's ``ImageProvider`` protocol, so the existing asset pipeline
(cache keys, seeds, consistent prompts, placeholders) is reused unchanged. Image jobs run
apart from narrative; a failure leaves cached art or a placeholder, never a stuck scene.
"""

from __future__ import annotations

import base64

import httpx

from app.llm.base import ImageError
from engine.config import ImageSettings
from engine.netguard import NetworkPolicy, PrivacyBlocked, guarded_client

STEPS = {"draft": 14, "standard": 26, "high": 40}


class _GuardedImage:
    def __init__(self, settings: ImageSettings, *, api_key: str, policy: NetworkPolicy) -> None:
        self.settings = settings
        self._key = api_key
        self._client = guarded_client(policy, "image", settings.endpoint.timeout_s)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        return headers

    async def _post(self, path: str, payload: dict) -> dict:
        url = f"{self.settings.endpoint.base_url.rstrip('/')}{path}"
        try:
            response = await self._client.post(url, json=payload, headers=self._headers())
        except PrivacyBlocked as exc:
            raise ImageError(f"blocked by privacy settings: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ImageError(f"cannot reach the image server: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ImageError(f"image server answered HTTP {response.status_code}: {response.text[:200]}")
        try:
            return response.json()
        except ValueError as exc:
            raise ImageError("image server did not answer with JSON") from exc

    async def aclose(self) -> None:
        await self._client.aclose()


class A1111Image(_GuardedImage):
    """Stable Diffusion / SDXL behind the AUTOMATIC1111 or Forge web API (``--api``)."""

    name = "a1111"

    async def generate(self, prompt: str, *, width: int = 1024, height: int = 576, seed: int | None = None,
                       negative: str | None = None) -> tuple[bytes, str]:
        payload = {"prompt": prompt, "negative_prompt": negative or "", "width": width, "height": height,
                   "steps": STEPS[self.settings.quality], "seed": seed if seed is not None else -1, "cfg_scale": 7}
        if self.settings.endpoint.model:
            payload["override_settings"] = {"sd_model_checkpoint": self.settings.endpoint.model}
        data = await self._post("/sdapi/v1/txt2img", payload)
        try:
            return base64.b64decode(data["images"][0]), "image/png"
        except (KeyError, IndexError, ValueError) as exc:
            raise ImageError("image server returned no image") from exc


class OpenAIImage(_GuardedImage):
    """``/images/generations``: OpenAI and compatible servers (LocalAI and others)."""

    name = "openai-images"

    async def generate(self, prompt: str, *, width: int = 1024, height: int = 576, seed: int | None = None,
                       negative: str | None = None) -> tuple[bytes, str]:
        data = await self._post("/images/generations", {"model": self.settings.endpoint.model, "prompt": prompt,
                                                        "size": f"{width}x{height}", "response_format": "b64_json", "n": 1})
        try:
            return base64.b64decode(data["data"][0]["b64_json"]), "image/png"
        except (KeyError, IndexError, ValueError) as exc:
            raise ImageError("image server returned no image") from exc


class OpenRouterGuardedImage(_GuardedImage):
    """OpenRouter's image endpoint (``POST /images``), through the same guard."""

    name = "openrouter-image"

    async def generate(self, prompt: str, *, width: int = 1024, height: int = 576, seed: int | None = None,
                       negative: str | None = None) -> tuple[bytes, str]:
        data = await self._post("/images", {"model": self.settings.endpoint.model, "prompt": prompt})
        try:
            item = data["data"][0]
            return base64.b64decode(item["b64_json"]), item.get("media_type", "image/png")
        except (KeyError, IndexError, ValueError) as exc:
            raise ImageError("image server returned no image") from exc


def build_image(settings: ImageSettings, *, api_key: str, policy: NetworkPolicy):
    kind = {"a1111": A1111Image, "openai": OpenAIImage, "openrouter": OpenRouterGuardedImage}[settings.provider]
    return kind(settings, api_key=api_key, policy=policy)
