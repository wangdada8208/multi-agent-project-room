"""Trusted-proxy and client-IP resolution for the auth rate limiter."""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import os

from fastapi import Request

logger = logging.getLogger(__name__)
_DEFAULT_PRIVATE_NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
_TRUSTED_PROXIES_ENV = "MAPR_TRUSTED_PROXIES"

def _is_production() -> bool:
    from app.auth import rate_limit as canonical

    env = (canonical.get_settings().environment or "").strip().lower()
    return env not in ("development", "test", "testing", "dev")


def _effective_trusted_proxies() -> list[str]:
    """Trusted proxy list, with the development private-range default removed."""
    from app.auth import rate_limit as canonical

    configured = list(getattr(canonical.get_settings(), "trusted_proxies", []) or [])
    if not _is_production():
        return configured
    if os.environ.get(_TRUSTED_PROXIES_ENV):
        return configured
    if not canonical._production_proxy_warning_emitted:
        canonical._production_proxy_warning_emitted = True
        logger.warning(
            "MAPR_TRUSTED_PROXIES is not set; only loopback is trusted for "
            "X-Forwarded-For. Set it to the reverse proxy subnet or client IP "
            "resolution will collapse to the proxy address."
        )
    return [proxy for proxy in configured if proxy not in _DEFAULT_PRIVATE_NETWORKS]


def _is_trusted_proxy(client_host: str) -> bool:
    trusted = _effective_trusted_proxies()
    if client_host in trusted:
        return True
    try:
        host_ip = ipaddress.ip_address(client_host)
    except ValueError:
        return False
    for proxy in trusted:
        try:
            if "/" in proxy:
                if host_ip in ipaddress.ip_network(proxy, strict=False):
                    return True
            elif host_ip == ipaddress.ip_address(proxy):
                return True
        except ValueError:
            continue
    return False


def _rate_limit_bucket_key(host: str) -> str:
    """Return a bounded, canonical rate-limit bucket key for a client hop."""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        digest = hashlib.sha256(host.encode("utf-8", "surrogatepass")).hexdigest()[:32]
        return f"xff:{digest}"


def _client_ip(request: Request) -> str:
    """Resolve the client address, walking ``X-Forwarded-For`` right to left.

    Only a directly connected trusted proxy may contribute the header, and the
    rightmost untrusted hop wins -- that is the address the last trusted proxy
    actually observed.  Reading the leftmost entry instead would let any client
    prepend a forged address of its choosing.
    """
    client_host = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("X-Forwarded-For")
    if not forwarded or not _is_trusted_proxy(client_host):
        return _rate_limit_bucket_key(client_host)
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    if not hops:
        return _rate_limit_bucket_key(client_host)
    for hop in reversed(hops):
        if not _is_trusted_proxy(hop):
            return _rate_limit_bucket_key(hop)
    # Every hop is a trusted proxy; the leftmost entry is the origin.
    return _rate_limit_bucket_key(hops[0])
