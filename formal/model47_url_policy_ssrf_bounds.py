"""Model 47 — Wave 102B Agent Card URL validation and pinned-egress SSRF boundaries.

Grounding (real source at origin/main a1a9e07, ``backend/app/a2a/url_policy.py``):

- URLs must be strings with an exact ``http://`` or ``https://`` prefix, no
  userinfo, a nonempty host of at most 253 characters, and a port parseable by
  ``urlsplit().port`` in 1..65535.  Wave 102B wraps ``ValueError`` from port
  parsing in ``SSRFValidationError`` so parser errors cannot escape as crashes.
- Direct IP literals include ``socket.inet_aton`` obfuscated IPv4 forms and
  IPv6-mapped IPv4 addresses.  Loopback, private, link-local, multicast,
  reserved, unspecified, non-global, and cloud metadata addresses are rejected.
  The local allowlist is off by default and, even when enabled, requires an
  exact loopback host/scheme/port entry.  It never permits metadata or private
  networks.
- Hostname validation rejects localhost and internal suffixes, resolves DNS
  with ``AF_UNSPEC``, inspects every returned record fail-closed, and pins the
  first verified public IP.  Outbound requests connect to that pinned IP,
  preserve the original host in Host/SNI, disable environment proxies and
  redirects, enforce byte and total-time ceilings, and require event-stream
  content for streaming calls.

Finite scope: IP categories are symbolic representatives of the real predicates.
DNS records are short tuples sufficient to cover empty, invalid, mixed, IPv4,
and IPv6 outcomes.  Time and bytes are normalized to the exact comparison
boundaries rather than measured wall-clock or allocation behavior.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

URL_MODEL = "agent-card-url-validation-ssrf-boundary"
EGRESS_MODEL = "agent-card-pinned-egress-ssrf-boundary"

UrlMutation = Literal[
    "none",
    "raw-port-error-escapes",
    "scheme-userinfo-accepted",
    "disallowed-ip-accepted",
    "metadata-or-private-allowlisted",
    "dns-failure-open",
    "mixed-dns-first-only",
]
EgressMutation = Literal[
    "none",
    "unpinned-original-host",
    "caller-host-overrides-pinned",
    "proxy-env-trusted",
    "redirect-followed",
    "oversize-response-delivered",
    "total-timeout-removed",
    "sse-content-type-unenforced",
]

MAX_AGENT_RESPONSE_BYTES = 1024 * 1024
MAX_TOTAL_SECONDS = 65.0


# ── Machine 1: URL validation, local allowlist, and fail-closed DNS ──────


URL_SCENARIOS = (
    "public_ipv4",
    "public_ipv6",
    "non_http_scheme",
    "userinfo",
    "missing_host",
    "nonnumeric_port",
    "out_of_range_port",
    "cloud_metadata_ip",
    "cloud_metadata_host",
    "loopback_ip",
    "loopback_allowlisted_exact",
    "loopback_allowlisted_wrong_port",
    "loopback_allowlisted_wrong_scheme",
    "obfuscated_loopback",
    "ipv6_mapped_loopback",
    "private_ip",
    "internal_suffix",
    "localhost_no_allowlist",
    "metadata_in_allowlist",
    "private_in_allowlist",
    "dns_failure",
    "dns_empty",
    "dns_invalid_record",
    "dns_mixed_public_first",
    "dns_mixed_public_last",
    "dns_all_public_ipv4",
    "dns_all_public_ipv6",
)

DNS_RECORDS = {
    "dns_empty": (),
    "dns_invalid_record": ("not-an-ip",),
    "dns_mixed_public_first": ("93.184.216.34", "127.0.0.1"),
    "dns_mixed_public_last": ("127.0.0.1", "93.184.216.34"),
    "dns_all_public_ipv4": ("93.184.216.34", "93.184.216.35"),
    "dns_all_public_ipv6": ("2606:2800:220:1:248:1893:25c8:1946",),
}

IP_CLASS = {
    "public_ipv4": "public",
    "public_ipv6": "public",
    "cloud_metadata_ip": "metadata",
    "loopback_ip": "loopback",
    "loopback_allowlisted_exact": "loopback",
    "loopback_allowlisted_wrong_port": "loopback",
    "loopback_allowlisted_wrong_scheme": "loopback",
    "obfuscated_loopback": "loopback",
    "ipv6_mapped_loopback": "loopback",
    "private_ip": "private",
}

DIRECT_IP_SCENARIOS = set(IP_CLASS)
HOSTNAME_SCENARIOS = set(URL_SCENARIOS) - DIRECT_IP_SCENARIOS - {
    "non_http_scheme", "userinfo", "missing_host", "nonnumeric_port", "out_of_range_port",
}
DISALLOWED_IP_CLASSES = {"loopback", "private", "link_local", "multicast", "reserved", "unspecified", "non_global", "metadata"}
DISALLOWED_DNS_IPS = {"127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "fd00::1"}


@dataclass(frozen=True)
class UrlState:
    scenario: str
    stage: str = "lexical"  # lexical / classify / ip / hostname / dns / terminal
    terminal: bool = False
    accepted: bool = False
    rejected: bool = False
    error_type: str = ""  # SSRFValidationError / raw ValueError
    pinned_ip: str = ""
    is_ipv6: bool = False
    allowlisted: bool = False
    dns_index: int = 0
    dns_checked: int = 0
    scheme: str = "https"
    port: int = 443


URL_INITIAL = tuple(UrlState(scenario) for scenario in URL_SCENARIOS)


def _url_terminal(state: UrlState, *, accepted: bool, error_type: str = "", **updates) -> UrlState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=accepted,
        rejected=not accepted,
        error_type=error_type,
        **updates,
    )


def _url_reject(state: UrlState, **updates) -> UrlState:
    return _url_terminal(state, accepted=False, error_type="SSRFValidationError", **updates)


def _url_accept(state: UrlState, **updates) -> UrlState:
    return _url_terminal(state, accepted=True, error_type="", **updates)


def _allowlist_exact(scenario: str) -> bool:
    return scenario == "loopback_allowlisted_exact"


def _url_steps(state: UrlState, mutation: UrlMutation) -> Iterable[tuple[str, UrlState]]:
    if state.terminal:
        return

    scenario = state.scenario
    if state.stage == "lexical":
        lexical_bad = scenario in {"non_http_scheme", "userinfo", "missing_host", "nonnumeric_port", "out_of_range_port"}
        if scenario in {"nonnumeric_port", "out_of_range_port"}:
            if mutation == "raw-port-error-escapes":
                yield "mutation: urlsplit port ValueError escapes instead of becoming SSRFValidationError", _url_terminal(
                    state,
                    accepted=False,
                    error_type="raw ValueError",
                )
            else:
                yield "a nonnumeric or unparsable port is normalized into SSRFValidationError", _url_reject(state)
            return
        if lexical_bad and not (mutation == "scheme-userinfo-accepted" and scenario in {"non_http_scheme", "userinfo"}):
            yield "scheme userinfo and host lexical validation fail closed before network work", _url_reject(state)
            return
        action = "the URL has an http(s) scheme no userinfo a host and a numeric in-range port"
        if lexical_bad:
            action = "mutation: a forbidden scheme or userinfo-bearing URL passes lexical validation"
        scheme = "http" if scenario in {"loopback_allowlisted_exact", "loopback_allowlisted_wrong_scheme"} else "https"
        yield action, replace(state, stage="classify", scheme=scheme)
        return

    if state.stage == "classify":
        if scenario in DIRECT_IP_SCENARIOS:
            yield "the host is classified as a direct standard obfuscated or IPv6-mapped IP literal", replace(state, stage="ip")
            return
        yield "the host is classified as a DNS hostname after metadata and lexical checks", replace(state, stage="hostname")
        return

    if state.stage == "ip":
        ip_class = IP_CLASS[scenario]
        exact_loopback = ip_class == "loopback" and _allowlist_exact(scenario)
        allowlist_escape = mutation == "metadata-or-private-allowlisted" and scenario in {"metadata_in_allowlist", "private_in_allowlist", "cloud_metadata_ip", "private_ip"}
        if exact_loopback or allowlist_escape:
            action = "an exact enabled loopback allowlist entry permits this local test target"
            if allowlist_escape:
                action = "mutation: metadata or private network entries are honored in the local allowlist"
            yield action, _url_accept(
                state,
                pinned_ip="127.0.0.1" if ip_class == "loopback" else scenario,
                allowlisted=True,
            )
            return
        if ip_class in DISALLOWED_IP_CLASSES and mutation != "disallowed-ip-accepted":
            yield "the direct IP is loopback private metadata or another non-global class and is rejected", _url_reject(state)
            return
        action = "the direct IP is global and becomes its own pinned address"
        if ip_class in DISALLOWED_IP_CLASSES:
            action = "mutation: a disallowed direct or obfuscated IP is accepted"
        yield action, _url_accept(
            state,
            pinned_ip="93.184.216.34" if ip_class == "public" and scenario == "public_ipv4" else (
                "2606:2800:220:1:248:1893:25c8:1946" if scenario == "public_ipv6" else f"{ip_class}-ip"
            ),
            is_ipv6=scenario == "public_ipv6",
        )
        return

    if state.stage == "hostname":
        if scenario in {"non_http_scheme", "userinfo"} and mutation == "scheme-userinfo-accepted":
            yield "mutation: the bypassed lexical guard lets a public host continue to acceptance", _url_accept(
                state,
                pinned_ip="93.184.216.34",
            )
            return
        if scenario in {"cloud_metadata_host", "metadata_in_allowlist", "private_in_allowlist"}:
            if mutation == "metadata-or-private-allowlisted" and scenario in {"metadata_in_allowlist", "private_in_allowlist"}:
                yield "mutation: an allowlist entry bypasses the metadata/private hostname prohibition", _url_accept(
                    state,
                    pinned_ip="allowlisted-internal",
                    allowlisted=True,
                )
            else:
                yield "cloud metadata and non-loopback allowlist hostnames are rejected before DNS", _url_reject(state)
            return
        if scenario == "internal_suffix":
            yield "internal .local/.internal/.lan/.corp/.home/.arpa suffixes are rejected before DNS", _url_reject(state)
            return
        if scenario == "localhost_no_allowlist":
            yield "localhost is rejected when the server-side local allowlist is disabled or absent", _url_reject(state)
            return
        if scenario in {"dns_failure", "dns_empty"}:
            if mutation == "dns-failure-open":
                yield "mutation: DNS failure or an empty answer is treated as connectable", _url_accept(
                    state,
                    pinned_ip="unresolved-host",
                )
            else:
                yield "DNS errors and empty answers fail closed", _url_reject(state)
            return
        yield "the hostname enters fail-closed DNS record validation", replace(state, stage="dns")
        return

    if state.stage == "dns":
        records = DNS_RECORDS.get(scenario, ())
        if mutation == "mixed-dns-first-only" and state.dns_checked == 1 and records and records[0] not in DISALLOWED_DNS_IPS:
            yield "mutation: only the first public DNS record is checked and the hostname is accepted", _url_accept(
                state,
                pinned_ip=records[0],
                is_ipv6=":" in records[0],
            )
            return
        if state.dns_index >= len(records):
            if not records:
                yield "an empty DNS answer is rejected", _url_reject(state)
                return
            yield "every DNS record is public, so the first verified record is pinned", _url_accept(
                state,
                pinned_ip=records[0],
                is_ipv6=":" in records[0],
            )
            return
        record = records[state.dns_index]
        checked = replace(state, dns_index=state.dns_index + 1, dns_checked=state.dns_checked + 1)
        if record == "not-an-ip" or record in DISALLOWED_DNS_IPS:
            yield "any invalid private loopback or metadata DNS record rejects the whole hostname", _url_reject(checked)
            return
        yield f"DNS record {state.dns_index + 1} is a valid global address and validation continues", checked


def malformed_ports_are_uniform_ssrf_validation_errors(state: UrlState) -> bool:
    if state.scenario in {"nonnumeric_port", "out_of_range_port"} and state.terminal:
        return state.error_type == "SSRFValidationError" and not state.accepted
    return True


def only_exact_http_url_shapes_without_userinfo_are_accepted(state: UrlState) -> bool:
    if not state.accepted:
        return True
    return state.scheme in {"http", "https"} and state.scenario not in {"non_http_scheme", "userinfo", "missing_host"}


def disallowed_direct_obfuscated_and_mapped_ips_are_rejected(state: UrlState) -> bool:
    if not state.accepted:
        return True
    if state.scenario == "loopback_allowlisted_exact":
        return state.allowlisted and state.pinned_ip == "127.0.0.1"
    return state.scenario not in {
        "cloud_metadata_ip", "loopback_ip", "obfuscated_loopback", "ipv6_mapped_loopback", "private_ip",
    }


def local_allowlist_is_exact_loopback_and_never_metadata_or_private(state: UrlState) -> bool:
    if not state.accepted or not state.allowlisted:
        return True
    return state.scenario == "loopback_allowlisted_exact" and state.scenario not in {
        "metadata_in_allowlist", "private_in_allowlist", "cloud_metadata_ip", "private_ip",
    }


def dns_failures_empty_invalid_and_mixed_records_fail_closed(state: UrlState) -> bool:
    if state.scenario in {
        "dns_failure", "dns_empty", "dns_invalid_record", "dns_mixed_public_first", "dns_mixed_public_last",
    }:
        return not state.accepted
    return True


def accepted_dns_names_check_every_record_and_pin_the_first_public_ip(state: UrlState) -> bool:
    if not state.accepted or state.scenario not in DNS_RECORDS:
        return True
    records = DNS_RECORDS[state.scenario]
    return bool(records) and state.dns_checked == len(records) and state.pinned_ip == records[0]


def fmt_url(state: UrlState) -> str:
    return (
        f"url[{state.scenario}, stage={state.stage}, accepted={state.accepted}, err={state.error_type}, "
        f"pin={state.pinned_ip}, allow={state.allowlisted}, dns={state.dns_checked}/{len(DNS_RECORDS.get(state.scenario, ()))}]"
    )


# ── Machine 2: pinned outbound request construction and bounded response ──


EGRESS_SCENARIOS = (
    "get_ipv4_small",
    "post_ipv6_json",
    "redirect_response",
    "oversize_response",
    "slow_response",
    "stream_valid_sse",
    "stream_wrong_type",
    "stream_redirect",
    "caller_host_supplied",
)


@dataclass(frozen=True)
class EgressState:
    scenario: str
    stage: str = "build"  # build / client / response / terminal
    terminal: bool = False
    accepted: bool = False
    error: str = ""
    original_host: str = "agent.example.com"
    pinned_ip: str = "93.184.216.34"
    socket_host: str = ""
    host_header: str = ""
    sni_hostname: str = ""
    caller_host_survives: bool = False
    trust_env: bool = False
    follow_redirects: bool = False
    proxy_used: bool = False
    connect_timeout: float = 0.0
    read_timeout: float = 0.0
    total_timeout: float = 0.0
    redirect_followed: bool = False
    response_bytes: int = 0
    caller_bytes: int = 0
    response_materialized: bool = False
    stream_open_after_return: bool = False
    sse_validated: bool = False


EGRESS_INITIAL = tuple(
    EgressState(
        scenario,
        original_host="agent.example.com",
        pinned_ip="2606:2800:220:1:248:1893:25c8:1946" if scenario == "post_ipv6_json" else "93.184.216.34",
    )
    for scenario in EGRESS_SCENARIOS
)


def _egress_terminal(state: EgressState, *, accepted: bool, error: str = "", **updates) -> EgressState:
    return replace(state, stage="terminal", terminal=True, accepted=accepted, error=error, **updates)


def _egress_steps(state: EgressState, mutation: EgressMutation) -> Iterable[tuple[str, EgressState]]:
    if state.terminal:
        return

    if state.stage == "build":
        pinned_socket = state.pinned_ip if mutation != "unpinned-original-host" else state.original_host
        host_header = state.original_host
        if mutation == "caller-host-overrides-pinned" and state.scenario == "caller_host_supplied":
            host_header = "attacker-controlled.example"
        action = "the socket URL uses the pinned verified IP while Host and TLS SNI preserve the original host"
        if pinned_socket == state.original_host:
            action = "mutation: the socket connects to the original hostname instead of the verified pinned IP"
        if host_header != state.original_host:
            action = "mutation: a caller-supplied Host header overrides the pinned original host"
        yield action, replace(
            state,
            stage="client",
            socket_host=pinned_socket,
            host_header=host_header,
            sni_hostname=state.original_host,
            caller_host_survives=host_header != state.original_host,
        )
        return

    if state.stage == "client":
        proxy = mutation == "proxy-env-trusted"
        follow = mutation == "redirect-followed"
        connect = 5.0
        read = 60.0 if state.scenario == "post_ipv6_json" else 30.0 if state.scenario.startswith("stream_") else 5.0
        total = min(MAX_TOTAL_SECONDS, connect + read + 1.0)
        if mutation == "total-timeout-removed":
            total = 999.0
        action = "the client disables environment proxies and redirects and uses bounded connect read write pool and total timeouts"
        if proxy:
            action = "mutation: environment proxy settings are trusted"
        elif follow:
            action = "mutation: redirects are enabled on the client"
        elif total > MAX_TOTAL_SECONDS:
            action = "mutation: the total response budget is removed"
        yield action, replace(
            state,
            stage="response",
            trust_env=proxy,
            proxy_used=proxy,
            follow_redirects=follow,
            connect_timeout=connect,
            read_timeout=read,
            total_timeout=total,
        )
        return

    if state.stage == "response":
        redirect_case = state.scenario in {"redirect_response", "stream_redirect"}
        if redirect_case:
            if state.follow_redirects:
                yield "mutation: the redirect is followed instead of rejected at the first 3xx", _egress_terminal(
                    state,
                    accepted=True,
                    redirect_followed=True,
                )
            else:
                yield "the first 3xx response raises SSRFValidationError and is never followed", _egress_terminal(
                    state,
                    accepted=False,
                    error="SSRFValidationError",
                )
            return

        if state.scenario == "oversize_response":
            size = MAX_AGENT_RESPONSE_BYTES + 1
            if mutation == "oversize-response-delivered":
                yield "mutation: an over-1MiB response body is materialized and returned", _egress_terminal(
                    state,
                    accepted=True,
                    response_bytes=size,
                    caller_bytes=size,
                    response_materialized=True,
                )
            else:
                yield "crossing the 1 MiB response ceiling raises before any oversized byte string reaches the caller", _egress_terminal(
                    state,
                    accepted=False,
                    error="SSRFValidationError",
                    response_bytes=size,
                    caller_bytes=0,
                )
            return

        if state.scenario == "slow_response":
            if mutation == "total-timeout-removed":
                yield "mutation: a response exceeding the total budget is accepted", _egress_terminal(
                    state,
                    accepted=True,
                    response_bytes=100,
                    caller_bytes=100,
                    response_materialized=True,
                )
            else:
                yield "the total response deadline closes the stream and becomes SSRFValidationError", _egress_terminal(
                    state,
                    accepted=False,
                    error="SSRFValidationError",
                )
            return

        if state.scenario.startswith("stream_"):
            if state.scenario == "stream_wrong_type" and mutation != "sse-content-type-unenforced":
                yield "streaming requires a text/event-stream content type before the response is yielded", _egress_terminal(
                    state,
                    accepted=False,
                    error="SSRFValidationError",
                    sse_validated=True,
                )
                return
            action = "a valid event stream is yielded only inside its owning context and is closed on exit"
            if state.scenario == "stream_wrong_type":
                action = "mutation: a non-event-stream response is yielded as a stream"
            yield action, _egress_terminal(
                state,
                accepted=True,
                response_materialized=False,
                stream_open_after_return=False,
                sse_validated=mutation != "sse-content-type-unenforced",
            )
            return

        yield "a bounded non-redirect response is fully materialized inside the context and closed before return", _egress_terminal(
            state,
            accepted=True,
            response_bytes=128,
            caller_bytes=128,
            response_materialized=True,
            stream_open_after_return=False,
        )


def egress_socket_never_reconnects_to_original_hostname(state: EgressState) -> bool:
    if not state.socket_host:
        return True
    return state.socket_host == state.pinned_ip


def pinned_host_and_sni_preserve_original_host_against_caller_override(state: EgressState) -> bool:
    if not state.host_header:
        return True
    return state.host_header == state.original_host and state.sni_hostname == state.original_host and not state.caller_host_survives


def egress_never_uses_environment_proxies_or_redirect_following(state: EgressState) -> bool:
    return not state.proxy_used and not state.follow_redirects


def redirect_responses_are_never_followed(state: EgressState) -> bool:
    return not state.redirect_followed


def egress_timeouts_stay_inside_their_hard_bounds(state: EgressState) -> bool:
    if state.connect_timeout == 0.0:
        return True
    return (
        0.0 < state.connect_timeout <= 5.0
        and 0.0 < state.read_timeout <= 60.0
        and 0.0 < state.total_timeout <= MAX_TOTAL_SECONDS
    )


def oversized_or_slow_responses_fail_before_caller_bytes_escape(state: EgressState) -> bool:
    if state.scenario not in {"oversize_response", "slow_response"} or not state.terminal:
        return True
    return not state.accepted and state.error == "SSRFValidationError" and state.caller_bytes == 0


def successful_bounded_responses_are_materialized_or_context_owned(state: EgressState) -> bool:
    if not state.accepted or state.scenario.startswith("stream_"):
        return True
    return (
        state.response_materialized
        and not state.stream_open_after_return
        and state.caller_bytes <= MAX_AGENT_RESPONSE_BYTES
        and 0.0 < state.total_timeout <= MAX_TOTAL_SECONDS
    )


def streams_require_event_stream_type_and_close_with_their_context(state: EgressState) -> bool:
    if not state.scenario.startswith("stream_") or not state.terminal:
        return True
    if state.scenario in {"stream_wrong_type", "stream_redirect"}:
        return not state.accepted and state.error == "SSRFValidationError"
    return state.accepted and state.sse_validated and not state.stream_open_after_return


def fmt_egress(state: EgressState) -> str:
    return (
        f"egress[{state.scenario}, stage={state.stage}, socket={state.socket_host}, host={state.host_header}, sni={state.sni_hostname}, "
        f"proxy={state.proxy_used}, follow={state.follow_redirects}, timeouts={state.connect_timeout}/{state.read_timeout}/{state.total_timeout}, "
        f"accepted={state.accepted}, err={state.error}, bytes={state.caller_bytes}, streamOpen={state.stream_open_after_return}]"
    )


# ── Harness ──


def _url_check(invariant: str, predicate, mutation: UrlMutation = "none"):
    return bfs_check(
        model=URL_MODEL if mutation == "none" else f"{URL_MODEL}/{mutation}",
        invariant=invariant,
        initial=URL_INITIAL,
        successors=lambda state: _url_steps(state, mutation),
        holds=predicate,
    )


def _egress_check(invariant: str, predicate, mutation: EgressMutation = "none"):
    return bfs_check(
        model=EGRESS_MODEL if mutation == "none" else f"{EGRESS_MODEL}/{mutation}",
        invariant=invariant,
        initial=EGRESS_INITIAL,
        successors=lambda state: _egress_steps(state, mutation),
        holds=predicate,
    )


URL_SPECS = (
    ("malformed ports are uniform SSRF validation errors", malformed_ports_are_uniform_ssrf_validation_errors),
    ("only exact HTTP URL shapes without userinfo are accepted", only_exact_http_url_shapes_without_userinfo_are_accepted),
    ("disallowed direct obfuscated and mapped IPs are rejected", disallowed_direct_obfuscated_and_mapped_ips_are_rejected),
    ("local allowlist is exact loopback and never metadata or private", local_allowlist_is_exact_loopback_and_never_metadata_or_private),
    ("DNS failures empty invalid and mixed records fail closed", dns_failures_empty_invalid_and_mixed_records_fail_closed),
    ("accepted DNS names check every record and pin the first public IP", accepted_dns_names_check_every_record_and_pin_the_first_public_ip),
)

EGRESS_SPECS = (
    ("egress socket never reconnects to the original hostname", egress_socket_never_reconnects_to_original_hostname),
    ("pinned Host and SNI preserve the original host against caller override", pinned_host_and_sni_preserve_original_host_against_caller_override),
    ("egress never uses environment proxies or redirect following", egress_never_uses_environment_proxies_or_redirect_following),
    ("redirect responses are never followed", redirect_responses_are_never_followed),
    ("egress timeouts stay inside their hard bounds", egress_timeouts_stay_inside_their_hard_bounds),
    ("oversized or slow responses fail before caller bytes escape", oversized_or_slow_responses_fail_before_caller_bytes_escape),
    ("successful bounded responses are materialized or context owned", successful_bounded_responses_are_materialized_or_context_owned),
    ("streams require event-stream type and close with their context", streams_require_event_stream_type_and_close_with_their_context),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_url_check(name, predicate), fmt_url, "proved") for name, predicate in URL_SPECS]
        checks.extend((_egress_check(name, predicate), fmt_egress, "proved") for name, predicate in EGRESS_SPECS)
        return checks

    url_variants = (
        ("raw-port-error-escapes", "mutation letting urlsplit ValueError escape violates uniform port validation", malformed_ports_are_uniform_ssrf_validation_errors),
        ("scheme-userinfo-accepted", "mutation accepting a bad scheme or userinfo breaks the lexical boundary", only_exact_http_url_shapes_without_userinfo_are_accepted),
        ("disallowed-ip-accepted", "mutation accepting a loopback private or obfuscated IP opens SSRF", disallowed_direct_obfuscated_and_mapped_ips_are_rejected),
        ("metadata-or-private-allowlisted", "mutation honoring metadata or private allowlist entries bypasses the loopback-only boundary", local_allowlist_is_exact_loopback_and_never_metadata_or_private),
        ("dns-failure-open", "mutation failing open on DNS error accepts an unverified host", dns_failures_empty_invalid_and_mixed_records_fail_closed),
        ("mixed-dns-first-only", "mutation checking only the first public DNS record misses rebinding", dns_failures_empty_invalid_and_mixed_records_fail_closed),
        ("mixed-dns-first-only", "mutation accepting mixed DNS records also violates all-records pinning evidence", accepted_dns_names_check_every_record_and_pin_the_first_public_ip),
    )
    egress_variants = (
        ("unpinned-original-host", "mutation connecting to the original hostname abandons IP pinning", egress_socket_never_reconnects_to_original_hostname),
        ("caller-host-overrides-pinned", "mutation preserving caller Host overrides the pinned authority", pinned_host_and_sni_preserve_original_host_against_caller_override),
        ("proxy-env-trusted", "mutation trusting proxy environment breaks direct pinned egress", egress_never_uses_environment_proxies_or_redirect_following),
        ("redirect-followed", "mutation following redirects crosses the first-response trust boundary", redirect_responses_are_never_followed),
        ("total-timeout-removed", "mutation removing the total timeout exceeds hard egress bounds", egress_timeouts_stay_inside_their_hard_bounds),
        ("oversize-response-delivered", "mutation returning an oversized response leaks excess bytes to the caller", oversized_or_slow_responses_fail_before_caller_bytes_escape),
        ("total-timeout-removed", "mutation accepting a slow response also escapes the bounded-response shape", successful_bounded_responses_are_materialized_or_context_owned),
        ("sse-content-type-unenforced", "mutation yielding a non-event-stream response violates the stream contract", streams_require_event_stream_type_and_close_with_their_context),
    )

    checks = []
    for mutation, invariant, predicate in url_variants:
        checks.append((_url_check(invariant, predicate, mutation), fmt_url, "counterexample"))
    for mutation, invariant, predicate in egress_variants:
        checks.append((_egress_check(invariant, predicate, mutation), fmt_egress, "counterexample"))
    return checks
