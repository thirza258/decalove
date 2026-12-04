"""Language models over the OpenAI-compatible chat API, cloud or local.

One adapter covers OpenRouter, OpenAI and other cloud endpoints, and Ollama, LM Studio and
llama.cpp servers on this machine. Structured output is negotiated: a strict JSON schema
where the server supports one, then JSON mode, then the schema in the prompt; the engine
validates every answer either way. Failures are classified, so the UI can say whether a
key is wrong, a server is down or a model is rate-limited.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable

import httpx

from app.llm.base import LLMError, record_usage, reset_usage
from app.llm.openrouter import _repair_json
from engine.config import Endpoint
from engine.netguard import NetworkPolicy, PrivacyBlocked, guarded_client

log = logging.getLogger(__name__)


class ProviderAuthError(LLMError):
    kind = "auth"


class ProviderRateLimited(LLMError):
    kind = "rate_limited"


class ProviderUnavailable(LLMError):
    kind = "unavailable"


class ProviderMalformed(LLMError):
    kind = "malformed"


class ProviderBlocked(LLMError):
    kind = "privacy"


UsageSink = Callable[[str, str, str, int, int], Awaitable[None]]


def classify_status(status: int, body: str) -> LLMError:
    if status in (401, 403):
        return ProviderAuthError(f"authentication failed (HTTP {status}): check the API key")
    if status == 429:
        return ProviderRateLimited(f"rate limited (HTTP 429): {body[:200]}")
    if status >= 500 or status in (408, 409, 425):
        return ProviderUnavailable(f"server error (HTTP {status}): {body[:200]}")
    return LLMError(f"request rejected (HTTP {status}): {body[:300]}")


class OpenAICompatibleChat:
    def __init__(self, endpoint: Endpoint, *, api_key: str, policy: NetworkPolicy, usage: UsageSink | None = None,
                 label: str = "llm") -> None:
        if not endpoint.base_url or not endpoint.model:
            raise ValueError("An LLM endpoint needs a base URL and a model")
        self.endpoint = endpoint
        self.location = endpoint.location
        self.name = f"{label}:{endpoint.model}"
        self.model = endpoint.model
        self._key = api_key
        self._usage = usage
        self._client = guarded_client(policy, "llm", endpoint.timeout_s)
        self._modes = (["json_schema", "json_object", "prompt"] if endpoint.structured == "auto"
                       else [endpoint.structured])

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        return headers

    async def _post(self, path: str, payload: dict) -> dict:
        try:
            response = await self._client.post(f"{self.endpoint.base_url.rstrip('/')}{path}", json=payload,
                                               headers=self._headers())
        except PrivacyBlocked as exc:
            raise ProviderBlocked(str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(f"timed out after {self.endpoint.timeout_s:.0f}s") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"cannot reach {self.endpoint.base_url}: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise classify_status(response.status_code, response.text)
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderMalformed("the server did not answer with JSON") from exc

    async def complete_json(self, *, system: str, user: str, schema_name: str, schema: dict[str, Any],
                            max_tokens: int = 6000, temperature: float = 0.8) -> dict[str, Any]:
        reset_usage()
        last: LLMError | None = None
        for mode in list(self._modes):
            messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            payload: dict[str, Any] = {"model": self.model, "messages": messages, "max_tokens": max_tokens,
                                       "temperature": temperature, "stream": False}
            if mode == "json_schema":
                payload["response_format"] = {"type": "json_schema",
                                              "json_schema": {"name": schema_name, "strict": True, "schema": schema}}
            elif mode == "json_object":
                payload["response_format"] = {"type": "json_object"}
            if mode != "json_schema":
                messages[0]["content"] = (f"{system}\n\nAnswer with one JSON object only, no prose, matching this "
                                          f"JSON Schema:\n{json.dumps(schema)}")
            try:
                data = await self._post("/chat/completions", payload)
            except LLMError as exc:
                # A server that does not know response_format says so with a 400: step down.
                if type(exc) is LLMError and mode != self._modes[-1]:
                    self._modes.remove(mode)
                    last = exc
                    continue
                raise
            usage = data.get("usage") if isinstance(data, dict) else None
            record_usage(usage)
            if self._usage and usage:
                await self._usage("llm", self.name, self.location, int(usage.get("prompt_tokens") or 0),
                                  int(usage.get("completion_tokens") or 0))
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as exc:
                raise ProviderMalformed("the answer had no message") from exc
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            try:
                value = _repair_json(content or "")
            except Exception as exc:
                raise ProviderMalformed(f"the model did not return JSON: {exc}") from exc
            if not isinstance(value, dict):
                raise ProviderMalformed("the model returned something other than a JSON object")
            return value
        raise last or LLMError("no structured-output mode worked")

    async def models(self) -> list[str]:
        try:
            response = await self._client.get(f"{self.endpoint.base_url.rstrip('/')}/models", headers=self._headers())
        except PrivacyBlocked as exc:
            raise ProviderBlocked(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"cannot reach {self.endpoint.base_url}: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise classify_status(response.status_code, response.text)
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderMalformed("model list was not JSON") from exc
        return [str(item.get("id")) for item in data.get("data", []) if isinstance(item, dict)][:500]

    async def aclose(self) -> None:
        await self._client.aclose()


class ChainChat:
    """Primary, then fallback, as the player configured. Privacy is enforced below this."""

    def __init__(self, providers: list[OpenAICompatibleChat]) -> None:
        self.providers = providers
        self.name = " → ".join(p.name for p in providers)
        self.model = providers[0].model
        self.last_error: dict | None = None

    async def complete_json(self, **kwargs) -> dict[str, Any]:
        last: Exception | None = None
        for provider in self.providers:
            try:
                value = await provider.complete_json(**kwargs)
                self.last_error = None
                return value
            except LLMError as exc:
                last = exc
                self.last_error = {"provider": provider.name, "kind": getattr(exc, "kind", "error"), "message": str(exc)[:300]}
                log.warning("LLM %s failed (%s)", provider.name, getattr(exc, "kind", type(exc).__name__))
        raise last or LLMError("no LLM provider configured")

    async def aclose(self) -> None:
        for provider in self.providers:
            await provider.aclose()
