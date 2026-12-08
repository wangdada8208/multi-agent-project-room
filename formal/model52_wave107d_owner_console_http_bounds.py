"""Model 52 — Wave 107D owner-console local origin and HTTP anti-smuggling bounds.

Grounding in Wave 107D (PR #331) on origin/main:

- ``workers/xmtp-member/src/localGuard.ts`` accepts only loopback hostnames.  A
  write additionally requires ``x-mapr-owner: 1`` and, when an Origin header is
  present, exact same-origin equality including scheme, host, and port.  Another
  loopback port or a localhost/127.0.0.1 spelling mismatch is not same-origin.
- ``workers/xmtp-member/src/ownerConsole.ts`` inspects raw headers before route
  dispatch.  Duplicate Host, Origin, or owner headers are one closed 400;
  duplicate, malformed, or oversized Content-Length values are distinct closed
  rejections; Transfer-Encoding is forbidden; GET/HEAD/OPTIONS cannot declare a
  body.  Oversize and smuggling-shaped requests destroy the socket before any
  route or dependency effect.
- ``readJson`` enforces the same 16 KiB body ceiling while streaming.  Oversize
  bodies destroy the request and become ``body_too_large``; malformed JSON becomes
  ``bad_json``.  Route catches map internal failures to closed error reasons.

Finite scope: this models the owner-console request boundary before application
route semantics.  Owner-notes is a separately delegated handler but still passes
through the same header preflight; its application response is outside scope.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

LOCAL_GUARD_MODEL = "wave107d-owner-console-exact-loopback-same-origin-write-boundary"
HEADER_MODEL = "wave107d-owner-console-header-antismuggling-preflight-boundary"
BODY_MODEL = "wave107d-owner-console-16k-body-closed-error-boundary"

LocalGuardMutation = Literal[
    "none",
    "cross-port-origin-accepted",
    "owner-header-not-required",
    "nonloopback-host-accepted",
    "malformed-input-accepted",
]
HeaderMutation = Literal[
    "none",
    "duplicate-security-coalesced",
    "duplicate-content-length-accepted",
    "bad-or-oversize-content-length-accepted",
    "transfer-encoding-accepted",
    "method-body-accepted",
]
BodyMutation = Literal["none", "stream-cap-removed", "raw-json-error-leaked"]

MAX_BODY = 16 * 1024


# ── Machine 1: exact loopback same-origin write gate ────────────────────

# case -> (method, host kind, origin kind, owner header)
LOCAL_GUARD_CASES = {
    "get-loopback-no-origin": ("GET", "loopback-ip", "absent", "absent"),
    "head-loopback-no-origin": ("HEAD", "loopback-localhost", "absent", "absent"),
    "get-loopback-cross-port-origin": ("GET", "loopback-ip", "cross-port", "absent"),
    "post-loopback-owner-no-origin": ("POST", "loopback-ip", "absent", "1"),
    "post-loopback-owner-same-origin": ("POST", "loopback-ip", "same", "1"),
    "post-loopback-owner-cross-port": ("POST", "loopback-ip", "cross-port", "1"),
    "post-loopback-owner-localhost-alias": ("POST", "loopback-ip", "localhost-alias", "1"),
    "post-loopback-no-owner": ("POST", "loopback-ip", "absent", "absent"),
    "post-loopback-other-owner": ("POST", "loopback-ip", "absent", "yes"),
    "post-remote-owner": ("POST", "remote", "absent", "1"),
    "get-remote": ("GET", "remote", "absent", "absent"),
    "post-evil-suffix-owner": ("POST", "evil-suffix", "absent", "1"),
    "post-malformed-host-owner": ("POST", "malformed", "absent", "1"),
    "post-loopback-owner-remote-origin": ("POST", "loopback-ip", "remote", "1"),
    "post-loopback-owner-malformed-origin": ("POST", "loopback-ip", "malformed", "1"),
    "post-127high-owner-no-origin": ("POST", "loopback-127high", "absent", "1"),
    "post-localhost-dot-owner-no-origin": ("POST", "loopback-localhost-dot", "absent", "1"),
}

LOOPBACK_HOSTS = {"loopback-ip", "loopback-localhost", "loopback-127high", "loopback-localhost-dot"}
LOOPBACK_ORIGINS = {"same", "cross-port", "localhost-alias"}


@dataclass(frozen=True)
class LocalGuardState:
    case: str
    stage: str = "request"  # request / terminal
    terminal: bool = False
    accepted: bool = False
    route_reached: bool = False
    rejection_reason: str = ""


LOCAL_GUARD_INITIAL = tuple(LocalGuardState(case) for case in LOCAL_GUARD_CASES)


def local_guard_steps(state: LocalGuardState, mutation: LocalGuardMutation) -> Iterable[tuple[str, LocalGuardState]]:
    if state.terminal:
        return
    method, host_kind, origin_kind, owner = LOCAL_GUARD_CASES[state.case]
    host_loopback = host_kind in LOOPBACK_HOSTS
    if mutation == "nonloopback-host-accepted" and host_kind in {"remote", "evil-suffix"}:
        host_loopback = True
    if mutation == "malformed-input-accepted" and host_kind == "malformed":
        host_loopback = True

    origin_wellformed = origin_kind != "malformed" or mutation == "malformed-input-accepted"
    origin_loopback = origin_kind in LOOPBACK_ORIGINS or origin_kind == "absent"
    if mutation == "nonloopback-host-accepted" and origin_kind == "remote":
        origin_loopback = True

    accepted = host_loopback and origin_wellformed and origin_loopback
    if method not in {"GET", "HEAD"}:
        owner_ok = owner == "1" or mutation == "owner-header-not-required"
        same_origin_ok = origin_kind in {"absent", "same"} or (mutation == "cross-port-origin-accepted" and origin_kind in {"cross-port", "localhost-alias"})
        accepted = accepted and owner_ok and same_origin_ok
    yield "evaluate the loopback host owner-header and exact same-origin write boundary before routing", replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=accepted,
        route_reached=accepted,
        rejection_reason="" if accepted else "forbidden",
    )


def owner_console_requests_never_pass_remote_or_malformed_hosts(state: LocalGuardState) -> bool:
    if not state.terminal:
        return True
    _method, host_kind, _origin, _owner = LOCAL_GUARD_CASES[state.case]
    if host_kind in LOOPBACK_HOSTS:
        return True
    return not state.accepted and not state.route_reached


def owner_console_writes_require_exact_owner_header(state: LocalGuardState) -> bool:
    if not state.terminal:
        return True
    method, host_kind, origin_kind, owner = LOCAL_GUARD_CASES[state.case]
    if method in {"GET", "HEAD"} or host_kind not in LOOPBACK_HOSTS or origin_kind not in {"absent", "same"}:
        return True
    if owner == "1":
        return state.accepted
    return not state.accepted and not state.route_reached


def owner_console_write_origins_are_exactly_same_origin_or_absent(state: LocalGuardState) -> bool:
    if not state.terminal:
        return True
    method, host_kind, origin_kind, owner = LOCAL_GUARD_CASES[state.case]
    if method in {"GET", "HEAD"} or host_kind not in LOOPBACK_HOSTS or owner != "1":
        return True
    if origin_kind in {"absent", "same"}:
        return state.accepted
    return not state.accepted and not state.route_reached


def malformed_owner_console_hosts_and_origins_never_reach_routes(state: LocalGuardState) -> bool:
    if not state.terminal:
        return True
    _method, host_kind, origin_kind, _owner = LOCAL_GUARD_CASES[state.case]
    if host_kind != "malformed" and origin_kind != "malformed":
        return True
    return not state.accepted and not state.route_reached and state.rejection_reason == "forbidden"


def fmt_local_guard(state: LocalGuardState) -> str:
    return f"localguard[{state.case}, accepted={state.accepted}, route={state.route_reached}, reason={state.rejection_reason or '-'}]"


# ── Machine 2: raw-header anti-smuggling preflight ──────────────────────

# case -> (method, host count, origin count, owner count, content-length count, content-length text, transfer encoding)
HEADER_CASES = {
    "valid-post-exact-max": ("POST", 1, 1, 1, 1, str(MAX_BODY), False),
    "valid-post-no-length": ("POST", 1, 0, 1, 0, "", False),
    "valid-get-no-body": ("GET", 1, 0, 0, 0, "", False),
    "valid-leading-zero-length": ("POST", 1, 0, 1, 1, "000001", False),
    "duplicate-host": ("POST", 2, 0, 1, 0, "", False),
    "missing-host": ("POST", 0, 0, 1, 0, "", False),
    "duplicate-origin": ("POST", 1, 2, 1, 0, "", False),
    "duplicate-owner": ("POST", 1, 0, 2, 0, "", False),
    "duplicate-content-length": ("POST", 1, 0, 1, 2, "1", False),
    "bad-content-length": ("POST", 1, 0, 1, 1, "01x", False),
    "oversize-content-length": ("POST", 1, 0, 1, 1, str(MAX_BODY + 1), False),
    "huge-digit-content-length": ("POST", 1, 0, 1, 1, "9" * 40, False),
    "transfer-encoding-chunked": ("POST", 1, 0, 1, 0, "", True),
    "get-with-declared-body": ("GET", 1, 0, 0, 1, "1", False),
    "head-with-declared-body": ("HEAD", 1, 0, 0, 1, "1", False),
    "options-with-declared-body": ("OPTIONS", 1, 0, 0, 1, "1", False),
}


@dataclass(frozen=True)
class HeaderState:
    case: str
    stage: str = "preflight"  # preflight / terminal
    terminal: bool = False
    accepted: bool = False
    status: int = 0
    reason: str = ""
    socket_destroyed: bool = False
    route_reached: bool = False
    dependency_effect: bool = False
    declared_length: int = 0


HEADER_INITIAL = tuple(HeaderState(case) for case in HEADER_CASES)


def _parse_content_length(text: str) -> int | None:
    if not text or not text.isdigit():
        return None
    digits = text.lstrip("0") or "0"
    return MAX_BODY + 1 if len(digits) > len(str(MAX_BODY)) else int(digits)


def header_steps(state: HeaderState, mutation: HeaderMutation) -> Iterable[tuple[str, HeaderState]]:
    if state.terminal:
        return
    method, host_count, origin_count, owner_count, cl_count, cl_text, transfer_encoding = HEADER_CASES[state.case]

    ambiguous_security = host_count != 1 or origin_count > 1 or owner_count > 1
    if ambiguous_security and mutation != "duplicate-security-coalesced":
        yield "duplicate or missing security headers are one closed rejection before content-length handling", replace(
            state,
            stage="terminal",
            terminal=True,
            status=400,
            reason="ambiguous_security_headers",
        )
        return

    if cl_count > 1 and mutation != "duplicate-content-length-accepted":
        yield "duplicate content-length headers are a closed anti-smuggling rejection", replace(
            state,
            stage="terminal",
            terminal=True,
            status=400,
            reason="ambiguous_content_length",
        )
        return

    declared = 0
    if cl_count == 1:
        declared_parsed = _parse_content_length(cl_text)
        if declared_parsed is None and mutation != "bad-or-oversize-content-length-accepted":
            yield "a malformed content-length is rejected before transfer or route handling", replace(
                state,
                stage="terminal",
                terminal=True,
                status=400,
                reason="bad_content_length",
            )
            return
        declared = declared_parsed if declared_parsed is not None else 0
        if declared > MAX_BODY and mutation != "bad-or-oversize-content-length-accepted":
            yield "an over-ceiling declared content-length is rejected and the socket is destroyed", replace(
                state,
                stage="terminal",
                terminal=True,
                status=413,
                reason="body_too_large",
                socket_destroyed=True,
                declared_length=declared,
            )
            return

    if transfer_encoding and mutation != "transfer-encoding-accepted":
        yield "any transfer-encoding header is forbidden and the socket is destroyed", replace(
            state,
            stage="terminal",
            terminal=True,
            status=400,
            reason="transfer_encoding_not_allowed",
            socket_destroyed=True,
            declared_length=declared,
        )
        return

    if method in {"GET", "HEAD", "OPTIONS"} and declared > 0 and mutation != "method-body-accepted":
        yield "a body-safe method declaring a body is rejected and the socket is destroyed", replace(
            state,
            stage="terminal",
            terminal=True,
            status=400,
            reason="body_not_allowed",
            socket_destroyed=True,
            declared_length=declared,
        )
        return

    yield "the request passes preflight only with unambiguous headers valid length and no transfer encoding", replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=True,
        route_reached=True,
        dependency_effect=True,
        declared_length=declared,
    )


def duplicate_security_headers_receive_one_closed_rejection_before_routes(state: HeaderState) -> bool:
    if not state.terminal:
        return True
    _method, host_count, origin_count, owner_count, _cl_count, _cl_text, _te = HEADER_CASES[state.case]
    if not (host_count != 1 or origin_count > 1 or owner_count > 1):
        return True
    return (
        state.status == 400
        and state.reason == "ambiguous_security_headers"
        and not state.accepted
        and not state.route_reached
        and not state.dependency_effect
    )


def content_length_preflight_enforces_closed_syntax_and_16k_ceiling(state: HeaderState) -> bool:
    if not state.terminal:
        return True
    _method, host_count, origin_count, owner_count, cl_count, cl_text, _te = HEADER_CASES[state.case]
    if host_count != 1 or origin_count > 1 or owner_count > 1:
        return True
    if cl_count > 1:
        return state.status == 400 and state.reason == "ambiguous_content_length" and not state.route_reached and not state.socket_destroyed
    if cl_count == 1 and _parse_content_length(cl_text) is None:
        return state.status == 400 and state.reason == "bad_content_length" and not state.route_reached and not state.socket_destroyed
    if cl_count == 1 and (_parse_content_length(cl_text) or 0) > MAX_BODY:
        return state.status == 413 and state.reason == "body_too_large" and state.socket_destroyed and not state.route_reached
    return True


def transfer_encoding_and_safe_method_bodies_are_destroyed_before_routes(state: HeaderState) -> bool:
    if not state.terminal:
        return True
    method, host_count, origin_count, owner_count, cl_count, cl_text, transfer_encoding = HEADER_CASES[state.case]
    if host_count != 1 or origin_count > 1 or owner_count > 1 or cl_count > 1:
        return True
    parsed = _parse_content_length(cl_text) if cl_count == 1 else 0
    if parsed is None or parsed > MAX_BODY:
        return True
    if transfer_encoding:
        return state.status == 400 and state.reason == "transfer_encoding_not_allowed" and state.socket_destroyed and not state.route_reached
    if method in {"GET", "HEAD", "OPTIONS"} and parsed > 0:
        return state.status == 400 and state.reason == "body_not_allowed" and state.socket_destroyed and not state.route_reached
    return True


def accepted_owner_console_requests_have_unambiguous_bounded_header_shapes(state: HeaderState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    method, host_count, origin_count, owner_count, cl_count, cl_text, transfer_encoding = HEADER_CASES[state.case]
    parsed = _parse_content_length(cl_text) if cl_count == 1 else 0
    return (
        host_count == 1
        and origin_count <= 1
        and owner_count <= 1
        and cl_count <= 1
        and parsed is not None
        and parsed <= MAX_BODY
        and not transfer_encoding
        and not (method in {"GET", "HEAD", "OPTIONS"} and parsed > 0)
        and state.route_reached
    )


def fmt_header(state: HeaderState) -> str:
    return (
        f"header[{state.case}, status={state.status}, reason={state.reason or '-'}, accepted={state.accepted}, "
        f"destroyed={state.socket_destroyed}, route={state.route_reached}]"
    )


# ── Machine 3: streaming body ceiling and closed JSON errors ────────────

# case -> (body kind, bytes streamed, json valid)
BODY_CASES = {
    "empty-body": ("empty", 0, True),
    "small-valid-json": ("valid", 128, True),
    "exact-max-valid-json": ("valid", MAX_BODY, True),
    "over-max-json": ("valid", MAX_BODY + 1, True),
    "small-invalid-json": ("invalid", 128, False),
}


@dataclass(frozen=True)
class BodyState:
    case: str
    stage: str = "stream"  # stream / terminal
    terminal: bool = False
    status: int = 0
    reason: str = ""
    buffered_bytes: int = 0
    parse_attempted: bool = False
    object_returned: bool = False
    socket_destroyed: bool = False
    raw_error_leaked: bool = False


BODY_INITIAL = tuple(BodyState(case) for case in BODY_CASES)


def body_steps(state: BodyState, mutation: BodyMutation) -> Iterable[tuple[str, BodyState]]:
    if state.terminal:
        return
    kind, size, json_valid = BODY_CASES[state.case]
    if size > MAX_BODY and mutation != "stream-cap-removed":
        yield "the streaming reader stops at the 16 KiB ceiling destroys the request and never parses the body", replace(
            state,
            stage="terminal",
            terminal=True,
            status=413,
            reason="body_too_large",
            buffered_bytes=MAX_BODY,
            socket_destroyed=True,
        )
        return
    if size == 0:
        yield "an empty request body becomes an empty object without JSON parsing", replace(
            state,
            stage="terminal",
            terminal=True,
            status=200,
            object_returned=True,
        )
        return
    if not json_valid:
        raw = mutation == "raw-json-error-leaked"
        yield "malformed JSON is mapped at the route boundary", replace(
            state,
            stage="terminal",
            terminal=True,
            status=500 if raw else 400,
            reason="SyntaxError: unexpected token" if raw else "bad_json",
            buffered_bytes=size,
            parse_attempted=True,
            raw_error_leaked=raw,
        )
        return
    yield "a bounded complete JSON body is buffered parsed and returned to the route", replace(
        state,
        stage="terminal",
        terminal=True,
        status=200,
        buffered_bytes=size,
        parse_attempted=True,
        object_returned=True,
    )


def owner_console_bodies_enforce_the_exact_16k_streaming_ceiling(state: BodyState) -> bool:
    if not state.terminal:
        return True
    _kind, size, _json_valid = BODY_CASES[state.case]
    if size <= MAX_BODY:
        if size == 0:
            return state.object_returned
        return state.object_returned or state.status == 400
    return (
        state.status == 413
        and state.reason == "body_too_large"
        and state.socket_destroyed
        and not state.object_returned
        and not state.parse_attempted
        and state.buffered_bytes <= MAX_BODY
    )


def owner_console_body_errors_use_closed_reasons(state: BodyState) -> bool:
    if not state.terminal:
        return True
    if state.status in {200, 0}:
        return not state.raw_error_leaked
    return state.reason in {"body_too_large", "bad_json", "server_error"} and not state.raw_error_leaked


def fmt_body(state: BodyState) -> str:
    return (
        f"body[{state.case}, status={state.status}, reason={state.reason or '-'}, bytes={state.buffered_bytes}, "
        f"object={state.object_returned}, destroyed={state.socket_destroyed}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _local_guard_check(invariant: str, predicate, mutation: LocalGuardMutation = "none"):
    return bfs_check(
        model=LOCAL_GUARD_MODEL if mutation == "none" else f"{LOCAL_GUARD_MODEL}/{mutation}",
        invariant=invariant,
        initial=LOCAL_GUARD_INITIAL,
        successors=lambda state: local_guard_steps(state, mutation),
        holds=predicate,
    )


def _header_check(invariant: str, predicate, mutation: HeaderMutation = "none"):
    return bfs_check(
        model=HEADER_MODEL if mutation == "none" else f"{HEADER_MODEL}/{mutation}",
        invariant=invariant,
        initial=HEADER_INITIAL,
        successors=lambda state: header_steps(state, mutation),
        holds=predicate,
    )


def _body_check(invariant: str, predicate, mutation: BodyMutation = "none"):
    return bfs_check(
        model=BODY_MODEL if mutation == "none" else f"{BODY_MODEL}/{mutation}",
        invariant=invariant,
        initial=BODY_INITIAL,
        successors=lambda state: body_steps(state, mutation),
        holds=predicate,
    )


LOCAL_GUARD_SPECS = (
    ("owner console requests never pass remote or malformed hosts", owner_console_requests_never_pass_remote_or_malformed_hosts),
    ("owner console writes require the exact owner header", owner_console_writes_require_exact_owner_header),
    ("owner console write origins are exactly same-origin or absent", owner_console_write_origins_are_exactly_same_origin_or_absent),
    ("malformed owner console hosts and origins never reach routes", malformed_owner_console_hosts_and_origins_never_reach_routes),
)

HEADER_SPECS = (
    ("duplicate security headers receive one closed rejection before routes", duplicate_security_headers_receive_one_closed_rejection_before_routes),
    ("content length preflight enforces closed syntax and the 16k ceiling", content_length_preflight_enforces_closed_syntax_and_16k_ceiling),
    ("transfer encoding and safe-method bodies are destroyed before routes", transfer_encoding_and_safe_method_bodies_are_destroyed_before_routes),
    ("accepted owner console requests have unambiguous bounded header shapes", accepted_owner_console_requests_have_unambiguous_bounded_header_shapes),
)

BODY_SPECS = (
    ("owner console bodies enforce the exact 16k streaming ceiling", owner_console_bodies_enforce_the_exact_16k_streaming_ceiling),
    ("owner console body errors use closed reasons", owner_console_body_errors_use_closed_reasons),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_local_guard_check(name, predicate), fmt_local_guard, "proved") for name, predicate in LOCAL_GUARD_SPECS]
        checks.extend((_header_check(name, predicate), fmt_header, "proved") for name, predicate in HEADER_SPECS)
        checks.extend((_body_check(name, predicate), fmt_body, "proved") for name, predicate in BODY_SPECS)
        return checks

    local_variants = (
        ("cross-port-origin-accepted", "mutation accepting another loopback port violates exact same-origin writes", owner_console_write_origins_are_exactly_same_origin_or_absent),
        ("owner-header-not-required", "mutation dropping the owner-header requirement enables local writes", owner_console_writes_require_exact_owner_header),
        ("nonloopback-host-accepted", "mutation accepting remote hosts violates the loopback boundary", owner_console_requests_never_pass_remote_or_malformed_hosts),
        ("malformed-input-accepted", "mutation accepting malformed hosts or origins reaches routes", malformed_owner_console_hosts_and_origins_never_reach_routes),
    )
    header_variants = (
        ("duplicate-security-coalesced", "mutation coalescing duplicate security headers reopens ambiguity", duplicate_security_headers_receive_one_closed_rejection_before_routes),
        ("duplicate-content-length-accepted", "mutation accepting duplicate content lengths reopens smuggling", content_length_preflight_enforces_closed_syntax_and_16k_ceiling),
        ("bad-or-oversize-content-length-accepted", "mutation accepting malformed or oversized content lengths breaks the 16k boundary", content_length_preflight_enforces_closed_syntax_and_16k_ceiling),
        ("transfer-encoding-accepted", "mutation accepting transfer encoding reopens request smuggling", transfer_encoding_and_safe_method_bodies_are_destroyed_before_routes),
        ("method-body-accepted", "mutation accepting GET bodies reopens semantic smuggling", transfer_encoding_and_safe_method_bodies_are_destroyed_before_routes),
    )
    body_variants = (
        ("stream-cap-removed", "mutation removing the streaming cap buffers and parses oversized bodies", owner_console_bodies_enforce_the_exact_16k_streaming_ceiling),
        ("raw-json-error-leaked", "mutation leaking raw JSON errors breaks the closed error vocabulary", owner_console_body_errors_use_closed_reasons),
    )

    checks = []
    for mutation, invariant, predicate in local_variants:
        checks.append((_local_guard_check(invariant, predicate, mutation), fmt_local_guard, "counterexample"))
    for mutation, invariant, predicate in header_variants:
        checks.append((_header_check(invariant, predicate, mutation), fmt_header, "counterexample"))
    for mutation, invariant, predicate in body_variants:
        checks.append((_body_check(invariant, predicate, mutation), fmt_body, "counterexample"))
    return checks
