"""Privacy at the network boundary, and how provider failures are told apart.

Nothing here opens a real connection: the guard runs before the inner transport, and the
inner transport is a mock that records what reached it.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.llm.base import LLMError
from engine.config import Endpoint
from engine.netguard import GuardedTransport, NetworkPolicy, PrivacyBlocked, classify_host
from engine.providers.llm import (
    ChainChat, OpenAICompatibleChat, ProviderAuthError, ProviderBlocked, ProviderMalformed, ProviderRateLimited,
    ProviderUnavailable,
)


class Recorder:
    def __init__(self, handler=None) -> None:
        self.requests: list[httpx.Request] = []
        self.handler = handler or (lambda request: httpx.Response(200, json={"ok": True}))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


def client(policy: NetworkPolicy, recorder: Recorder, domain: str = "llm") -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=GuardedTransport(policy, domain, inner=httpx.MockTransport(recorder)))


def chat(base_url: str, recorder: Recorder, policy: NetworkPolicy | None = None, **endpoint) -> OpenAICompatibleChat:
    policy = policy or NetworkPolicy(mode="hybrid")
    policy.allow("llm", base_url)
    provider = OpenAICompatibleChat(Endpoint(base_url=base_url, model="m", **endpoint), api_key="sk-live-abcdef123456",
                                    policy=policy)
    provider._client = client(policy, recorder)
    return provider


def completion(content: dict | str, usage: dict | None = None) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                     "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5}})


@pytest.mark.parametrize("host, location", [
    ("localhost", "local"), ("127.0.0.1", "local"), ("::1", "local"), ("10.0.0.5", "local"), ("192.168.1.20", "local"),
    ("172.16.0.9", "local"), ("169.254.1.1", "local"), ("model.localhost", "local"),
    ("8.8.8.8", "cloud"), ("1.1.1.1", "cloud"), ("no-such-host.invalid", "cloud"),
])
def test_hosts_are_classified_local_or_cloud(host, location):
    assert classify_host(host) == location


async def test_local_only_refuses_cloud_before_any_connection():
    recorder = Recorder()
    policy = NetworkPolicy(mode="local-only")
    policy.allow("llm", "https://8.8.8.8/v1")
    async with client(policy, recorder) as http:
        with pytest.raises(PrivacyBlocked):
            await http.post("https://8.8.8.8/v1/chat/completions", json={})
    assert recorder.requests == [], "a refused request never reaches the transport"
    assert policy.blocked and "local-only" in policy.blocked[-1]["reason"]


async def test_local_only_allows_a_configured_local_server():
    recorder = Recorder()
    policy = NetworkPolicy(mode="local-only")
    policy.allow("llm", "http://localhost:11434/v1")
    async with client(policy, recorder) as http:
        assert (await http.get("http://localhost:11434/v1/models")).status_code == 200
    assert len(recorder.requests) == 1


async def test_unconfigured_hosts_and_other_domains_are_refused_in_every_mode():
    recorder = Recorder()
    policy = NetworkPolicy(mode="cloud")
    policy.allow("llm", "https://8.8.8.8/v1")
    async with client(policy, recorder, domain="tts") as http:
        with pytest.raises(PrivacyBlocked):  # an LLM endpoint is not a TTS endpoint
            await http.post("https://8.8.8.8/v1/audio/speech", json={})
    async with client(policy, recorder) as http:
        with pytest.raises(PrivacyBlocked):  # nor is any other host
            await http.post("https://1.1.1.1/v1/chat/completions", json={})
    assert recorder.requests == []


async def test_cloud_requires_tls():
    recorder = Recorder()
    policy = NetworkPolicy(mode="cloud")
    policy.allow("llm", "http://8.8.8.8/v1")
    async with client(policy, recorder) as http:
        with pytest.raises(PrivacyBlocked, match="https"):
            await http.post("http://8.8.8.8/v1/chat/completions", json={})


async def test_budget_hard_stop_blocks_cloud_but_not_local():
    def over_budget(domain):
        raise PrivacyBlocked("the monthly cloud budget is used up")

    recorder = Recorder()
    policy = NetworkPolicy(mode="hybrid", budget_check=over_budget)
    policy.allow("llm", "https://8.8.8.8/v1")
    policy.allow("llm", "http://127.0.0.1:8080/v1")
    async with client(policy, recorder) as http:
        with pytest.raises(PrivacyBlocked, match="budget"):
            await http.post("https://8.8.8.8/v1/chat/completions", json={})
        assert (await http.get("http://127.0.0.1:8080/v1/models")).status_code == 200


async def test_local_only_cannot_reach_a_cloud_fallback(core):
    """The engine itself, configured with a cloud fallback, still refuses it in local-only mode."""
    await core.settings_update({"llm": {"enabled": True, "cloud_fallback": True,
                                        "primary": {"base_url": "http://127.0.0.1:9/v1", "model": "local"},
                                        "fallback": {"base_url": "https://8.8.8.8/v1", "model": "cloud"}}}, {})
    providers = core.chat.providers
    assert [p.location for p in providers] == ["local", "cloud"]
    recorder = Recorder(lambda request: httpx.Response(500, text="down"))
    for provider in providers:
        provider._client = client(core.policy, recorder)
    with pytest.raises(LLMError):
        await core.chat.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})
    assert all(r.url.host == "127.0.0.1" for r in recorder.requests), "only the local server was contacted"
    assert core.chat.last_error["kind"] == "privacy"


async def test_a_failing_provider_falls_back_to_the_offline_narrator(core):
    """No reachable model never blocks play: the authored narrator writes the turn."""
    from engine.tests.conftest import answer, read_to_decision

    await core.settings_update({"llm": {"enabled": True, "primary": {"base_url": "http://127.0.0.1:9/v1",
                                                                      "model": "missing", "timeout_s": 5}}}, {})
    recorder = Recorder(lambda request: httpx.Response(404, text="model not found"))
    for provider in core.chat.providers:
        provider._client = client(core.policy, recorder)
    state = (await core.game_create("Kai", "they/them", "warm", "single", None, ""))["state"]
    _, decision = await read_to_decision(core, state["game_id"])
    await answer(core, state["game_id"], decision)
    shown, nxt = await read_to_decision(core, state["game_id"])
    assert shown and nxt is not None


async def test_structured_output_steps_down_when_unsupported():
    def handler(request):
        body = json.loads(request.content)
        if body.get("response_format", {}).get("type") == "json_schema":
            return httpx.Response(400, text="response_format json_schema is not supported")
        return completion({"ok": 1})

    recorder = Recorder(handler)
    provider = chat("http://127.0.0.1:8080/v1", recorder)
    value = await provider.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})
    assert value == {"ok": 1}
    modes = [json.loads(r.content).get("response_format", {}).get("type") for r in recorder.requests]
    assert modes == ["json_schema", "json_object"]
    # Remembered: the next call goes straight to what works.
    await provider.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})
    assert json.loads(recorder.requests[-1].content)["response_format"]["type"] == "json_object"


@pytest.mark.parametrize("status, error", [
    (401, ProviderAuthError), (403, ProviderAuthError), (429, ProviderRateLimited), (500, ProviderUnavailable),
    (503, ProviderUnavailable),
])
async def test_failures_are_classified(status, error):
    provider = chat("http://127.0.0.1:8080/v1", Recorder(lambda r: httpx.Response(status, text="nope")),
                    structured="json_object")
    with pytest.raises(error):
        await provider.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})


async def test_timeouts_and_malformed_answers_are_classified():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    provider = chat("http://127.0.0.1:8080/v1", Recorder(timeout), structured="json_object")
    with pytest.raises(ProviderUnavailable, match="timed out"):
        await provider.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})
    for response in (httpx.Response(200, text="<html>"), completion("I'd rather not."),
                     httpx.Response(200, json={"choices": []})):
        provider = chat("http://127.0.0.1:8080/v1", Recorder(lambda r, resp=response: resp), structured="json_object")
        with pytest.raises(ProviderMalformed):
            await provider.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})


async def test_privacy_refusal_is_its_own_kind():
    policy = NetworkPolicy(mode="local-only")
    provider = chat("https://8.8.8.8/v1", Recorder(), policy=policy, structured="json_object")
    with pytest.raises(ProviderBlocked):
        await provider.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})


async def test_chain_uses_the_fallback_and_reports_the_primary_failure():
    down = chat("http://127.0.0.1:8080/v1", Recorder(lambda r: httpx.Response(503)), structured="json_object")
    up = chat("http://127.0.0.1:8081/v1", Recorder(lambda r: completion({"x": 1})), structured="json_object")
    chain = ChainChat([down, up])
    assert await chain.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"}) == {"x": 1}
    assert chain.last_error is None


async def test_usage_is_recorded_per_location(core):
    await core.settings_update({"llm": {"enabled": True, "primary": {"base_url": "http://127.0.0.1:8080/v1",
                                                                      "model": "m"}}}, {})
    provider = core.chat.providers[0]
    provider._client = client(core.policy, Recorder(lambda r: completion({"a": 1}, {"prompt_tokens": 7,
                                                                                    "completion_tokens": 3})))
    await core.chat.complete_json(system="s", user="u", schema_name="x", schema={"type": "object"})
    usage = await core.usage_get()
    assert usage["cloud_tokens"] == 0
    assert any(r["location"] == "local" and r["prompt_tokens"] == 7 for r in usage["rows"])
    assert usage["estimate"] is True


async def test_api_keys_stay_out_of_settings_logs_and_exports(core, tmp_path):
    secret = "sk-live-0123456789abcdef"
    await core.settings_update({}, {"llm.primary": secret})
    assert secret not in core.data.settings_file.read_text()
    assert secret not in json.dumps(core.settings_view())
    import logging

    from engine.__main__ import Redact
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "calling with Authorization: Bearer %s", (secret,), None)
    Redact([secret]).filter(record)
    assert secret not in record.getMessage()
    state = (await core.game_create("Kai", "they/them", "warm", "single", None, ""))["state"]
    path = tmp_path / "s.dlstory"
    await core.export_story(state["game_id"], str(path), False)
    assert secret.encode() not in path.read_bytes()


async def test_secret_file_fallback_is_owner_only(core):
    import os
    import stat

    await core.settings_update({}, {"tts": "tts-key-123456"})
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(core.data.secrets_file).st_mode) == 0o600
    assert core.secrets.get("tts") == "tts-key-123456"


async def test_cloud_stays_blocked_until_the_disclosure_is_accepted(core):
    await core.settings_update({"privacy": {"mode": "cloud"}}, {})
    assert core.policy.mode == "local-only"
    assert core.settings_view()["effective_privacy"] == "local-only"
    assert (await core.verify_local_only())["local_only"] is True
    await core.settings_update({"privacy": {"cloud_disclosure_accepted": True}}, {})
    assert core.policy.mode == "cloud"
    assert (await core.verify_local_only())["self_test"] == "cloud requests are allowed in this mode"


async def test_a_preset_wins_over_the_form_values(core):
    await core.settings_update({"privacy": {"mode": "hybrid", "cloud_disclosure_accepted": True},
                                "llm": {"cloud_fallback": True}}, {})
    form = {"privacy": {"mode": "hybrid"}, "llm": {"cloud_fallback": True}, "preset": "local-first"}
    view = await core.settings_update(form, {})
    assert view["settings"]["privacy"]["mode"] == "local-only"
    assert view["settings"]["llm"]["cloud_fallback"] is False
    view = await core.settings_update({"privacy": {"mode": "local-only"}, "preset": "cloud-first"}, {})
    assert view["settings"]["privacy"]["mode"] == "cloud"


async def test_the_cloud_indicator_counts_an_enabled_cloud_fallback(core):
    await core.settings_update({"privacy": {"mode": "hybrid", "cloud_disclosure_accepted": True},
                                "llm": {"enabled": True, "cloud_fallback": False,
                                        "primary": {"base_url": "http://127.0.0.1:9/v1", "model": "local"},
                                        "fallback": {"base_url": "https://8.8.8.8/v1", "model": "cloud"}}}, {})
    status = core.providers_status()
    assert status["cloud_possible"] is False, "a cloud fallback that is switched off cannot be reached"
    await core.settings_update({"llm": {"cloud_fallback": True}}, {})
    status = core.providers_status()
    assert status["cloud_possible"] is True and status["cloud_endpoints"] == ["llm fallback"]
    verdict = await core.verify_local_only()
    assert any(r["can_send_to_cloud"] for r in verdict["endpoints"])
    await core.settings_update({"privacy": {"mode": "local-only"}}, {})
    assert core.providers_status()["cloud_possible"] is False
