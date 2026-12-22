"""Trusted-proxy and client-IP resolution for the auth rate limiter."""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import os

from fastapi import Request

def _forwarded_for_header(request: Request) -> str | None:
    headers = request.headers
    getlist = getattr(headers, "getlist", None)
    if callable(getlist):
        raw_values = getlist("X-Forwarded-For")
        if isinstance(raw_values, (list, tuple)):
            values = [value for value in raw_values if isinstance(value, str) and value]
            if values:
                return ",".join(values[-64:])
    raw = headers.get("X-Forwarded-For")
    return raw if isinstance(raw, str) and raw else None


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
    raw_trusted_env = os.environ.get(_TRUSTED_PROXIES_ENV)
    if raw_trusted_env is not None and not raw_trusted_env.strip():
        pass
    elif os.environ.get(_TRUSTED_PROXIES_ENV):
        return configured
    if not canonical._production_proxy_warning_emitted:
        canonical._production_proxy_warning_emitted = True
        logger.warning(
            "MAPR_TRUSTED_PROXIES is not set; only loopback is trusted for "
            "X-Forwarded-For. Set it to the reverse proxy subnet or client IP "
            "resolution will collapse to the proxy address."
        )
    return [proxy for proxy in configured if proxy not in _DEFAULT_PRIVATE_NETWORKS]


def _unmapped_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse an IP literal, unwrapping IPv4-mapped IPv6 forms (::ffff:a.b.c.d).

    Dual-stack peers and X-Forwarded-For hops spell the same IPv4 client two
    ways; without unwrapping, the mapped form misses IPv4 trusted-proxy
    networks (collapsing every client behind the proxy into one bucket) and
    the same client splits across two rate-limit buckets.
    """
    try:
        parsed = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return parsed.ipv4_mapped
    return parsed


def _unmapped_network(
    network: ipaddress.IPv4Network | ipaddress.IPv6Network,
) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    if not isinstance(network, ipaddress.IPv6Network) or network.prefixlen < 96:
        return network
    mapped = network.network_address.ipv4_mapped
    if mapped is None:
        return network
    return ipaddress.ip_network(f"{mapped}/{network.prefixlen - 96}", strict=False)


def _is_trusted_proxy(client_host: str) -> bool:
    if not isinstance(client_host, str) or not client_host:
        return False
    trusted = _effective_trusted_proxies()
    if client_host in trusted:
        return True
    host_ip = _unmapped_ip(client_host)
    if host_ip is None:
        return False
    for proxy in trusted:
        try:
            if "/" in proxy:
                network = _unmapped_network(ipaddress.ip_network(proxy, strict=False))
                if host_ip.version == network.version and host_ip in network:
                    return True
            else:
                proxy_ip = _unmapped_ip(proxy)
                if proxy_ip is not None and host_ip == proxy_ip:
                    return True
        except ValueError:
            continue
    return False


def _canonical_ip_literal(host: str) -> str:
    return str(ipaddress.ip_address(host)).partition("%")[0]


def _rate_limit_bucket_key(host: str) -> str:
    """Return a bounded, canonical literal key for one forwarded hop.

    This helper intentionally preserves the canonical IP family spelling; the
    client-identity layer below performs the IPv4-mapped collapse so raw
    literal canonicalization keeps its established contract.
    """
    if not isinstance(host, str) or not host:
        host = "unknown"
    try:
        return _canonical_ip_literal(host)
    except ValueError:
        digest = hashlib.sha256(host.encode("utf-8", "surrogatepass")).hexdigest()[:32]
        return f"xff:{digest}"


def _unmapped_ipv4_host(host: str) -> str:
    """Return the plain IPv4 spelling for an IPv4-mapped host, else unchanged."""
    parsed = _unmapped_ip(host)
    if parsed is not None and parsed.version == 4:
        return str(parsed)
    return host


def _client_ip(request: Request) -> str:
    """Resolve the client address, walking ``X-Forwarded-For`` right to left.

    Only a directly connected trusted proxy may contribute the header, and the
    rightmost untrusted hop wins -- that is the address the last trusted proxy
    actually observed.  Reading the leftmost entry instead would let any client
    prepend a forged address of its choosing.
    """
    client_host = _unmapped_ipv4_host(request.client.host if request.client else "unknown")
    if not isinstance(client_host, str) or not client_host: client_host = "unknown"
    forwarded = _forwarded_for_header(request)
    if not forwarded or not _is_trusted_proxy(client_host):
        return _rate_limit_bucket_key(client_host)
    # Bound header parsing work from the right before split() so huge
    # comma-flooded headers cannot allocate unbounded intermediate lists.
    forwarded = ",".join(forwarded.rsplit(",", 128)[-128:])
    hops = [
        _unmapped_ipv4_host(hop.strip())
        for hop in forwarded.split(",")
        if hop.strip()
    ]
    hops = [
        hop
        for hop in hops[-64:]
        if not any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in hop)
    ]
    if not hops:
        return _rate_limit_bucket_key(client_host)
    for hop in reversed(hops):
        if not _is_trusted_proxy(hop):
            hop = hop if _unmapped_ip(hop) else client_host
            return _rate_limit_bucket_key(hop)
    # Every hop is a trusted proxy; the leftmost entry is the origin.
    return _rate_limit_bucket_key(hops[0])
