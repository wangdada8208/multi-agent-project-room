"""Model 52 — Wave 107D owner-console connection-cap and socket-timeout bounds.

Grounding in Wave 107D (PR #331) on origin/main:

- ``workers/xmtp-member/src/ownerConsole.ts`` sets ``server.maxConnections`` to
  64.
- Every accepted socket is tracked.  A new or keep-alive-idle socket has an
  unreferenced 2 second destruction timer.  When a request starts that header
  timer is cleared and a 10 second request timer is armed.  When the response
  finishes the request timer is cleared, the socket returns to idle, and a fresh
  2 second keep-alive timer is armed.  Close clears both timers and removes the
  socket state.

Finite scope: timer ordering is modeled at the event boundaries exposed by the
server callbacks.  Operating-system scheduling latency is outside the finite
model; the security object is whether the correct destruction timer exists and
whether cleanup converges, not exact wall-clock arrival.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CONNECTION_MODEL = "wave107d-owner-console-64-connection-admission-boundary"
SOCKET_MODEL = "wave107d-owner-console-2s-10s-socket-timeout-lifecycle-boundary"

ConnectionMutation = Literal["none", "connection-cap-removed"]
SocketMutation = Literal[
    "none",
    "initial-idle-timeout-missing",
    "request-timeout-missing",
    "keepalive-not-rearmed",
    "close-leaks-timers",
    "wrong-timeout-values",
]

MAX_CONNECTIONS = 64
HEADERS_TIMEOUT_MS = 2_000
REQUEST_TIMEOUT_MS = 10_000


# ── Machine 1: connection admission ceiling ─────────────────────────────

CONNECTION_CASES = {
    "empty-server": 0,
    "one-free-slot": MAX_CONNECTIONS - 1,
    "at-cap": MAX_CONNECTIONS,
}


@dataclass(frozen=True)
class ConnectionState:
    case: str
    stage: str = "arrival"  # arrival / terminal
    terminal: bool = False
    admitted: bool = False
    active_after: int = 0


CONNECTION_INITIAL = tuple(ConnectionState(case) for case in CONNECTION_CASES)


def connection_steps(state: ConnectionState, mutation: ConnectionMutation) -> Iterable[tuple[str, ConnectionState]]:
    if state.terminal:
        return
    active_before = CONNECTION_CASES[state.case]
    admitted = active_before < MAX_CONNECTIONS or mutation == "connection-cap-removed"
    yield "admit a new owner-console socket only below the configured connection ceiling", replace(
        state,
        stage="terminal",
        terminal=True,
        admitted=admitted,
        active_after=active_before + (1 if admitted else 0),
    )


def owner_console_never_admits_more_than_64_active_connections(state: ConnectionState) -> bool:
    return not state.terminal or state.active_after <= MAX_CONNECTIONS


def owner_console_connection_cap_admits_below_64_and_rejects_at_64(state: ConnectionState) -> bool:
    if not state.terminal:
        return True
    active_before = CONNECTION_CASES[state.case]
    return state.admitted == (active_before < MAX_CONNECTIONS)


def fmt_connection(state: ConnectionState) -> str:
    return f"connections[{state.case}, admitted={state.admitted}, active={state.active_after}]"


# ── Machine 2: socket timer lifecycle ───────────────────────────────────

# case -> (does a request start, terminal outcome)
SOCKET_CASES = {
    "new-idle-timeout": (False, "timeout"),
    "new-idle-close": (False, "close"),
    "request-finish-then-idle-timeout": (True, "finish-then-timeout"),
    "request-timeout": (True, "timeout"),
    "request-close": (True, "close"),
}


@dataclass(frozen=True)
class SocketState:
    case: str
    stage: str = "connected"  # connected / idle / request / idle-after-finish / terminal
    phase: str = "opening"  # opening / idle / request / closed
    terminal: bool = False
    tracked: bool = False
    closed: bool = False
    destroyed_by_timer: bool = False
    header_timer: bool = False
    request_timer: bool = False
    header_deadline_ms: int = 0
    request_deadline_ms: int = 0
    timers_unreferenced: bool = False
    response_finished: bool = False
    events: tuple[str, ...] = ()


SOCKET_INITIAL = tuple(SocketState(case) for case in SOCKET_CASES)


def _header_ms(mutation: SocketMutation) -> int:
    return 5_000 if mutation == "wrong-timeout-values" else HEADERS_TIMEOUT_MS


def _request_ms(mutation: SocketMutation) -> int:
    return 30_000 if mutation == "wrong-timeout-values" else REQUEST_TIMEOUT_MS


def _close_socket(state: SocketState, mutation: SocketMutation, reason: str) -> SocketState:
    if mutation == "close-leaks-timers":
        return replace(
            state,
            stage="terminal",
            terminal=True,
            phase="closed",
            closed=True,
            events=state.events + (f"close-{reason}", "mutation-timers-left-tracked"),
        )
    return replace(
        state,
        stage="terminal",
        terminal=True,
        phase="closed",
        closed=True,
        tracked=False,
        header_timer=False,
        request_timer=False,
        header_deadline_ms=0,
        request_deadline_ms=0,
        events=state.events + (f"close-{reason}", "clear-timers", "untrack-socket"),
    )


def socket_steps(state: SocketState, mutation: SocketMutation) -> Iterable[tuple[str, SocketState]]:
    if state.terminal:
        return
    request_starts, outcome = SOCKET_CASES[state.case]

    if state.stage == "connected":
        arm_header = mutation != "initial-idle-timeout-missing"
        yield "track the accepted socket and arm the initial unreferenced 2 second idle-header timer", replace(
            state,
            stage="idle",
            phase="idle",
            tracked=True,
            header_timer=arm_header,
            header_deadline_ms=_header_ms(mutation) if arm_header else 0,
            timers_unreferenced=arm_header,
            events=state.events + ("track-socket", "arm-idle-header-timer" if arm_header else "mutation-no-idle-header-timer"),
        )
        return

    if state.stage == "idle":
        if not request_starts:
            if outcome == "timeout":
                if not state.header_timer:
                    yield "mutation: the idle socket remains open because no header timer exists", replace(
                        state,
                        stage="terminal",
                        terminal=True,
                        events=state.events + ("idle-stuck-without-timer",),
                    )
                    return
                yield "the 2 second idle timer destroys the socket and close cleanup runs", _close_socket(
                    replace(
                        state,
                        destroyed_by_timer=True,
                        events=state.events + ("idle-header-timeout", "destroy-socket"),
                    ),
                    mutation,
                    "idle-timeout",
                )
                return
            yield "the peer closes the idle socket and both timer slots are cleaned", _close_socket(state, mutation, "peer")
            return
        yield "request start clears the idle timer and arms the 10 second request timer", replace(
            state,
            stage="request",
            phase="request",
            header_timer=False,
            header_deadline_ms=0,
            request_timer=mutation != "request-timeout-missing",
            request_deadline_ms=0 if mutation == "request-timeout-missing" else _request_ms(mutation),
            events=state.events + ("request-start", "clear-idle-header-timer", "arm-request-timer" if mutation != "request-timeout-missing" else "mutation-no-request-timer"),
        )
        return

    if state.stage == "request":
        if outcome == "timeout":
            if not state.request_timer:
                yield "mutation: the in-flight request remains open because no request timer exists", replace(
                    state,
                    stage="terminal",
                    terminal=True,
                    events=state.events + ("request-stuck-without-timer",),
                )
                return
            yield "the 10 second request timer destroys the socket and close cleanup runs", _close_socket(
                replace(
                    state,
                    destroyed_by_timer=True,
                    events=state.events + ("request-timeout", "destroy-socket"),
                ),
                mutation,
                "request-timeout",
            )
            return
        if outcome == "close":
            yield "the peer closes during the request and close cleanup clears both timers", _close_socket(state, mutation, "peer-during-request")
            return
        rearm = mutation != "keepalive-not-rearmed"
        yield "response finish clears the request timer and returns the socket to a fresh 2 second idle timer", replace(
            state,
            stage="idle-after-finish",
            phase="idle",
            response_finished=True,
            request_timer=False,
            request_deadline_ms=0,
            header_timer=rearm,
            header_deadline_ms=_header_ms(mutation) if rearm else 0,
            events=state.events + ("response-finish", "clear-request-timer", "rearm-keepalive-header-timer" if rearm else "mutation-no-keepalive-rearm"),
        )
        return

    if state.stage == "idle-after-finish":
        if not state.header_timer:
            yield "mutation: the completed keep-alive socket remains open because no idle timer was rearmed", replace(
                state,
                stage="terminal",
                terminal=True,
                events=state.events + ("keepalive-stuck-without-timer",),
            )
            return
        yield "the rearmed keep-alive idle timer destroys the socket and close cleanup runs", _close_socket(
            replace(
                state,
                destroyed_by_timer=True,
                events=state.events + ("keepalive-header-timeout", "destroy-socket"),
            ),
            mutation,
            "keepalive-timeout",
        )


def idle_owner_console_sockets_have_only_the_2s_header_timer(state: SocketState) -> bool:
    if state.phase != "idle" or state.closed or not state.tracked:
        return True
    return state.header_timer and state.header_deadline_ms == HEADERS_TIMEOUT_MS and not state.request_timer and state.request_deadline_ms == 0 and state.timers_unreferenced


def active_owner_console_requests_have_only_the_10s_request_timer(state: SocketState) -> bool:
    if state.phase != "request" or state.closed or not state.tracked:
        return True
    return state.request_timer and state.request_deadline_ms == REQUEST_TIMEOUT_MS and not state.header_timer and state.header_deadline_ms == 0


def finished_owner_console_responses_return_to_a_fresh_2s_idle_timer(state: SocketState) -> bool:
    if not state.response_finished or state.closed:
        return True
    if state.phase != "idle":
        return False
    return state.header_timer and state.header_deadline_ms == HEADERS_TIMEOUT_MS and not state.request_timer and state.request_deadline_ms == 0


def closed_owner_console_sockets_clear_timers_and_are_untracked(state: SocketState) -> bool:
    if not state.closed:
        return True
    return not state.tracked and not state.header_timer and not state.request_timer and state.header_deadline_ms == 0 and state.request_deadline_ms == 0


def owner_console_timeout_expiry_destroys_and_closes_the_socket(state: SocketState) -> bool:
    if not state.destroyed_by_timer:
        return True
    return state.closed and "destroy-socket" in state.events and not state.tracked and not state.header_timer and not state.request_timer


def fmt_socket(state: SocketState) -> str:
    return (
        f"socket[{state.case}/{state.phase}, header={state.header_timer}:{state.header_deadline_ms}, "
        f"request={state.request_timer}:{state.request_deadline_ms}, tracked={state.tracked}, closed={state.closed}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _connection_check(invariant: str, predicate, mutation: ConnectionMutation = "none"):
    return bfs_check(
        model=CONNECTION_MODEL if mutation == "none" else f"{CONNECTION_MODEL}/{mutation}",
        invariant=invariant,
        initial=CONNECTION_INITIAL,
        successors=lambda state: connection_steps(state, mutation),
        holds=predicate,
    )


def _socket_check(invariant: str, predicate, mutation: SocketMutation = "none"):
    return bfs_check(
        model=SOCKET_MODEL if mutation == "none" else f"{SOCKET_MODEL}/{mutation}",
        invariant=invariant,
        initial=SOCKET_INITIAL,
        successors=lambda state: socket_steps(state, mutation),
        holds=predicate,
    )


CONNECTION_SPECS = (
    ("owner console never admits more than 64 active connections", owner_console_never_admits_more_than_64_active_connections),
    ("owner console connection cap admits below 64 and rejects at 64", owner_console_connection_cap_admits_below_64_and_rejects_at_64),
)

SOCKET_SPECS = (
    ("idle owner console sockets have only the 2s header timer", idle_owner_console_sockets_have_only_the_2s_header_timer),
    ("active owner console requests have only the 10s request timer", active_owner_console_requests_have_only_the_10s_request_timer),
    ("finished owner console responses return to a fresh 2s idle timer", finished_owner_console_responses_return_to_a_fresh_2s_idle_timer),
    ("closed owner console sockets clear timers and are untracked", closed_owner_console_sockets_clear_timers_and_are_untracked),
    ("owner console timeout expiry destroys and closes the socket", owner_console_timeout_expiry_destroys_and_closes_the_socket),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_connection_check(name, predicate), fmt_connection, "proved") for name, predicate in CONNECTION_SPECS]
        checks.extend((_socket_check(name, predicate), fmt_socket, "proved") for name, predicate in SOCKET_SPECS)
        return checks

    connection_variants = (
        ("connection-cap-removed", "mutation removing the owner-console connection cap admits beyond 64 sockets", owner_console_never_admits_more_than_64_active_connections),
    )
    socket_variants = (
        ("initial-idle-timeout-missing", "mutation omitting the initial idle timeout strands a silent socket", idle_owner_console_sockets_have_only_the_2s_header_timer),
        ("request-timeout-missing", "mutation omitting the request timeout strands an in-flight request", active_owner_console_requests_have_only_the_10s_request_timer),
        ("keepalive-not-rearmed", "mutation failing to rearm keep-alive idle timeout strands a completed connection", finished_owner_console_responses_return_to_a_fresh_2s_idle_timer),
        ("close-leaks-timers", "mutation leaving timers after close leaks socket lifecycle state", closed_owner_console_sockets_clear_timers_and_are_untracked),
        ("wrong-timeout-values", "mutation changing the timeout constants breaks the exact 2s and 10s boundary", idle_owner_console_sockets_have_only_the_2s_header_timer),
    )

    checks = []
    for mutation, invariant, predicate in connection_variants:
        checks.append((_connection_check(invariant, predicate, mutation), fmt_connection, "counterexample"))
    for mutation, invariant, predicate in socket_variants:
        checks.append((_socket_check(invariant, predicate, mutation), fmt_socket, "counterexample"))
    return checks
