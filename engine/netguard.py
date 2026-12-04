"""The network boundary: where local-only is enforced, not merely displayed.

Every provider's HTTP client is built on ``GuardedTransport``. Before a byte leaves the
process the destination is classified as local (loopback, private or link-local
addresses) or cloud, and checked against the privacy mode, the endpoints the player
configured, TLS, and the cloud budget. A refusal raises ``PrivacyBlocked`` without any
connection being attempted.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from dataclasses import dataclass, field
from typing import Callable, Literal

import httpx

Location = Literal["local", "cloud"]
PrivacyMode = Literal["local-only", "hybrid", "cloud"]


class PrivacyBlocked(RuntimeError):
    """A request the player's settings do not allow. Never retried."""


_cache: dict[str, tuple[float, Location]] = {}


def _address_is_local(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def classify_host(host: str) -> Location:
    """Local when every address the host resolves to is on this machine or network.

    Unresolvable hosts count as cloud: when in doubt, local-only refuses.
    """
    host = host.strip("[]").lower()
    if host in ("localhost", "") or host.endswith(".localhost"):
        return "local"
    try:
        ipaddress.ip_address(host)
        return "local" if _address_is_local(host) else "cloud"
    except ValueError:
        pass
    cached = _cache.get(host)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        addresses = set()
    location: Location = "local" if addresses and all(_address_is_local(a) for a in addresses) else "cloud"
    _cache[host] = (time.monotonic() + 60, location)
    return location


def classify_url(url: str) -> Location:
    return classify_host(httpx.URL(url).host) if url else "local"


@dataclass
class NetworkPolicy:
    """What may leave this machine. Shared by every provider and changed only by the player."""

    mode: PrivacyMode = "local-only"
    #: ``host:port`` of endpoints the player configured, per domain.
    allowed: dict[str, set[str]] = field(default_factory=dict)
    #: Called before any cloud request; raises ``PrivacyBlocked`` when a budget hard stop applies.
    budget_check: Callable[[str], None] | None = None
    blocked: list[dict] = field(default_factory=list)

    def check(self, domain: str, url: httpx.URL, location: Location) -> None:
        target = f"{url.host}:{url.port or (443 if url.scheme == 'https' else 80)}"
        reason = None
        if target not in self.allowed.get(domain, set()):
            reason = f"{url.host} is not a configured {domain} endpoint"
        elif location == "cloud" and self.mode == "local-only":
            reason = f"local-only mode: {url.host} is a cloud endpoint"
        elif location == "cloud" and url.scheme != "https":
            reason = f"cloud endpoints must use https ({url.host})"
        if reason:
            self.blocked.append({"at": time.time(), "domain": domain, "host": url.host, "reason": reason})
            del self.blocked[:-50]
            raise PrivacyBlocked(reason)
        if location == "cloud" and self.budget_check:
            self.budget_check(domain)

    def allow(self, domain: str, base_url: str) -> None:
        if not base_url:
            return
        url = httpx.URL(base_url)
        self.allowed.setdefault(domain, set()).add(f"{url.host}:{url.port or (443 if url.scheme == 'https' else 80)}")


class GuardedTransport(httpx.AsyncBaseTransport):
    def __init__(self, policy: NetworkPolicy, domain: str, inner: httpx.AsyncBaseTransport | None = None) -> None:
        self.policy = policy
        self.domain = domain
        self.inner = inner or httpx.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        location = await asyncio.to_thread(classify_host, request.url.host)
        self.policy.check(self.domain, request.url, location)
        return await self.inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self.inner.aclose()


def guarded_client(policy: NetworkPolicy, domain: str, timeout: float) -> httpx.AsyncClient:
    # verify=True is httpx's default and is never turned off: TLS is checked for every cloud call.
    return httpx.AsyncClient(transport=GuardedTransport(policy, domain), timeout=timeout, follow_redirects=False)
