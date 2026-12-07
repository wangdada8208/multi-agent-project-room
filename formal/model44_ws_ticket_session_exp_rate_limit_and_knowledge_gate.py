"""Model 44 — WS ticket session expiry, per-connection frame rate limiting, and knowledge gates.

Grounding (real source at the Wave 101A base, origin/main after Wave 100A):

- ``backend/app/core/security.py`` makes ``ws_ticket_session_expired`` fail closed for
  a missing, non-numeric, or non-finite ``session_exp`` and treats equality with the
  current clock as expired.  ``issue_ws_ticket`` refuses missing or naturally expired
  session time bounds, registers the session, and writes ``session_exp`` into the
  server-held ticket payload.  ``_valid_ws_ticket_payload`` checks the short ticket
  consumption expiry, then the bound session's natural expiry, then revocation.
- ``backend/app/chat/ws_handler.py`` evaluates the ticket branch of ``live_claims``
  in that order before every action frame.  The same credentials are consulted by
  the outbound authorization closure used for fanout and by the idle room
  synchronizer in ``backend/app/chat/room_synchronizer.py``.  The handler creates
  one ``FrameRateLimiter(10.0, 240)`` per accepted connection; the limiter clamps
  backwards clock movement, caps refills at burst, rejects when fewer than one token
  is available, and the receive loop closes with ``4029`` before echoing a
  ``FrameRejected`` error or dispatching the triggering frame.
- ``backend/app/knowledge/routes.py`` has no pre-authorization ``_ensure_room``
  probe.  ``create_doc`` performs ``require_role(..., min_role="member")`` before
  the XMTP transport guard, author-impersonation rejection, and service write.  The
  other three document routes perform viewer authorization before the same XMTP
  guard and before their service reads.

Finite scope and honesty boundary: time is discretized to the security-relevant
boundary slots before/expired, exact zero refill intervals, the 10/s steady rate,
clock regression, and a very large refill interval.  The token bucket uses exact
rational arithmetic at those boundaries rather than floating-point sampling.  The
ticket model covers representative malformed field shapes proved by the anchored
``type(value) not in (int, float) or not math.isfinite`` guard; it does not enumerate
every Python object type.  WebSocket closure is modeled at the internal fail-closed
cause boundary (``ValueError("session expired")`` followed by disconnect); the outer
close frame uses the anchored generic authentication-failure close path.  Knowledge
authorization outcomes are modeled at the stable route-boundary result, not by
re-proving the permissions service internals.  The XMTP property proved here is
that plaintext document service reads/writes are never reached for encrypted rooms;
transport encryption itself is outside this finite model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Literal

from modelcheck import bfs_check

TicketMutation = Literal[
    "none",
    "issue-omits-session-exp",
    "missing-session-exp-not-expired",
    "consume-skips-session-expiry",
    "live-skips-session-expiry",
    "issue-accepts-expired-session",
]
RateMutation = Literal[
    "none",
    "frame-rejected-skips-rate-check",
    "burst-cap-removed",
    "overlimit-continues",
    "tokens-below-one-allowed",
]
KnowledgeMutation = Literal[
    "none",
    "ensure-room-oracle-restored",
    "encrypted-room-guard-removed",
    "create-member-gate-removed",
    "author-impersonation-check-removed",
]

TICKET_MODEL = "ws-ticket-session-expiry-end-to-end"
RATE_MODEL = "ws-per-connection-frame-rate-limiter"
KNOWLEDGE_MODEL = "knowledge-role-before-room-lookup-and-xmtp-isolation"

TICKET_NOW = 100.0
TICKET_SESSION_EXP = 200.0
TICKET_SESSION_IAT = 90.0
TICKET_TTL_SECONDS = 30

FRAME_RATE = Fraction(10, 1)
FRAME_BURST = Fraction(240, 1)


# ── Machine 1: WS ticket issuance, consumption, live frames, and idle scans ──


@dataclass(frozen=True)
class TicketIssueFixture:
    issued_at_kind: str
    session_exp_kind: str
    store_available: bool = True


TICKET_ISSUE_FIXTURES = {
    "valid-session": TicketIssueFixture("valid", "valid"),
    "missing-issued-at": TicketIssueFixture("missing", "valid"),
    "boolean-issued-at": TicketIssueFixture("bool", "valid"),
    "missing-session-exp": TicketIssueFixture("valid", "missing"),
    "boolean-session-exp": TicketIssueFixture("valid", "bool"),
    "string-session-exp": TicketIssueFixture("valid", "string"),
    "nan-session-exp": TicketIssueFixture("valid", "nan"),
    "infinite-session-exp": TicketIssueFixture("valid", "inf"),
    "expired-at-now": TicketIssueFixture("valid", "equal-now"),
    "expired-in-past": TicketIssueFixture("valid", "past"),
    "registration-store-unavailable": TicketIssueFixture("valid", "valid", store_available=False),
}


def _issue_numeric(kind: str, valid_value: float) -> float | None:
    if kind == "valid":
        return valid_value
    if kind == "equal-now":
        return TICKET_NOW
    if kind == "past":
        return TICKET_NOW - 1.0
    return None


@dataclass(frozen=True)
class TicketIssueState:
    scenario: str
    terminal: bool = False
    issued: bool = False
    payload_has_session_exp: bool = False
    payload_session_exp: float | None = None
    payload_ticket_exp: int | None = None
    input_session_exp: float | None = None
    payload_matches_input: bool = False
    registered_session: bool = False


def _ticket_issue_steps(state: TicketIssueState, mutation: TicketMutation):
    if state.terminal:
        return []
    fixture = TICKET_ISSUE_FIXTURES[state.scenario]
    issued_at = _issue_numeric(fixture.issued_at_kind, TICKET_SESSION_IAT)
    session_exp = _issue_numeric(fixture.session_exp_kind, TICKET_SESSION_EXP)
    expired = session_exp is not None and session_exp <= TICKET_NOW
    invalid = issued_at is None or session_exp is None or expired
    if mutation == "issue-accepts-expired-session" and issued_at is not None and session_exp is not None:
        invalid = False
    if invalid or not fixture.store_available:
        action = "issue_ws_ticket rejects the missing malformed or naturally expired session time boundary"
        if mutation == "issue-accepts-expired-session" and invalid:
            action = "mutation: issue_ws_ticket still rejects a missing non-finite time boundary"
        return [(action, replace(state, terminal=True, issued=False))]
    writes_session_exp = mutation != "issue-omits-session-exp"
    action = "issue_ws_ticket registers the session and writes the exact session_exp binding"
    if mutation == "issue-omits-session-exp":
        action = "mutation: issue_ws_ticket omits session_exp from the stored ticket payload"
    elif mutation == "issue-accepts-expired-session" and expired:
        action = "mutation: issue_ws_ticket accepts an already expired underlying session"
    return [(action, replace(
        state,
        terminal=True,
        issued=True,
        payload_has_session_exp=writes_session_exp,
        payload_session_exp=session_exp if writes_session_exp else None,
        payload_ticket_exp=int(TICKET_NOW) + TICKET_TTL_SECONDS,
        input_session_exp=session_exp,
        payload_matches_input=payload_session_exp_equal(session_exp if writes_session_exp else None, session_exp),
        registered_session=True,
    ))]


def payload_session_exp_equal(left: float | None, right: float | None) -> bool:
    return type(left) is float and type(right) is float and left == right


@dataclass(frozen=True)
class TicketExpiryFixture:
    field_kind: str
    now: float
    expected_expired: bool


TICKET_EXPIRY_FIXTURES = {
    "missing-field": TicketExpiryFixture("missing", 100.0, True),
    "boolean-field": TicketExpiryFixture("bool", 100.0, True),
    "string-field": TicketExpiryFixture("string", 100.0, True),
    "nan-field": TicketExpiryFixture("nan", 100.0, True),
    "infinite-field": TicketExpiryFixture("inf", 100.0, True),
    "future-150-at-100": TicketExpiryFixture("finite-150", 100.0, False),
    "equal-100-at-100": TicketExpiryFixture("finite-100", 100.0, True),
    "past-90-at-100": TicketExpiryFixture("finite-90", 100.0, True),
    "future-150-at-160": TicketExpiryFixture("finite-150", 160.0, True),
}


def _expiry_numeric(kind: str) -> float | None:
    if kind == "finite-150":
        return 150.0
    if kind == "finite-100":
        return 100.0
    if kind == "finite-90":
        return 90.0
    return None


def _ticket_session_expired_model(kind: str, now: float, mutation: TicketMutation = "none") -> bool:
    if kind == "missing" and mutation == "missing-session-exp-not-expired":
        return False
    value = _expiry_numeric(kind)
    if value is None:
        return True
    return value <= now


@dataclass(frozen=True)
class TicketExpiryState:
    scenario: str
    terminal: bool = False
    expired_result: bool = False


def _ticket_expiry_steps(state: TicketExpiryState, mutation: TicketMutation):
    if state.terminal:
        return []
    fixture = TICKET_EXPIRY_FIXTURES[state.scenario]
    result = _ticket_session_expired_model(fixture.field_kind, fixture.now, mutation)
    action = "ws_ticket_session_expired applies the exact finite time boundary"
    if mutation == "missing-session-exp-not-expired" and fixture.field_kind == "missing":
        action = "mutation: a missing session_exp field is treated as unexpired"
    return [(action, replace(state, terminal=True, expired_result=result))]


@dataclass(frozen=True)
class TicketConsumeFixture:
    shape: str
    ticket_exp: str
    session_exp: str
    revoked: bool
    expected_reason: str


TICKET_CONSUME_FIXTURES = {
    "valid-unexpired-unrevoked": TicketConsumeFixture("valid", "future", "future", False, "accepted"),
    "valid-unexpired-revoked": TicketConsumeFixture("valid", "future", "future", True, "session-revoked"),
    "short-ticket-expired": TicketConsumeFixture("valid", "expired", "future", False, "ticket-expired"),
    "session-expired-ticket-valid": TicketConsumeFixture("valid", "future", "past", False, "session-expired"),
    "session-at-expiry-boundary": TicketConsumeFixture("valid", "future", "equal", False, "session-expired"),
    "legacy-missing-session-exp": TicketConsumeFixture("valid", "future", "missing", False, "session-expired"),
    "forged-malformed-session-exp": TicketConsumeFixture("valid", "future", "malformed", False, "session-expired"),
    "expired-and-revoked": TicketConsumeFixture("valid", "future", "past", True, "session-expired"),
    "bad-shape": TicketConsumeFixture("bad-shape", "future", "future", False, "bad-shape"),
}


def _consume_session_expired(kind: str, mutation: TicketMutation) -> bool:
    if mutation == "consume-skips-session-expiry":
        return False
    if mutation == "missing-session-exp-not-expired" and kind == "missing":
        return False
    return kind in {"past", "equal", "missing", "malformed"}


@dataclass(frozen=True)
class TicketConsumeState:
    scenario: str
    terminal: bool = False
    accepted: bool = False
    reason: str = ""


def _ticket_consume_steps(state: TicketConsumeState, mutation: TicketMutation):
    if state.terminal:
        return []
    fixture = TICKET_CONSUME_FIXTURES[state.scenario]
    if fixture.shape != "valid":
        reason = "bad-shape"
    elif fixture.ticket_exp == "expired":
        reason = "ticket-expired"
    elif _consume_session_expired(fixture.session_exp, mutation):
        reason = "session-expired"
    elif fixture.revoked:
        reason = "session-revoked"
    else:
        reason = "accepted"
    action = "_valid_ws_ticket_payload checks ticket expiry then session expiry then revocation"
    if mutation == "consume-skips-session-expiry" and fixture.session_exp in {"past", "equal", "missing", "malformed"}:
        action = "mutation: ticket consumption skips the underlying session expiry check"
    elif mutation == "missing-session-exp-not-expired" and fixture.session_exp == "missing":
        action = "mutation: ticket consumption accepts a legacy payload without session_exp"
    return [(action, replace(state, terminal=True, accepted=reason == "accepted", reason=reason))]


@dataclass(frozen=True)
class LiveConnectionState:
    scenario: str  # healthy / missing-payload / malformed-payload / revocable
    now: str = "before"  # before / after the finite session_exp boundary
    revoked: bool = False
    connected: bool = True
    close_code: int = 0
    live_error: str = ""
    pre_action_attempted: bool = False
    pre_action_dispatched: bool = False
    pre_action_close_error: str = ""
    post_action_attempted: bool = False
    post_action_dispatched: bool = False
    post_action_close_error: str = ""
    pre_scan_attempted: bool = False
    pre_scan_frame_sent: bool = False
    pre_scan_close_error: str = ""
    post_scan_attempted: bool = False
    post_scan_frame_sent: bool = False
    post_scan_close_error: str = ""


def _live_session_expired(state: LiveConnectionState, mutation: TicketMutation) -> bool:
    if mutation == "live-skips-session-expiry":
        return False
    if state.scenario == "missing-payload" and mutation == "missing-session-exp-not-expired":
        return False
    return state.scenario in {"missing-payload", "malformed-payload"} or state.now == "after"


def _live_error(state: LiveConnectionState, mutation: TicketMutation) -> str:
    if _live_session_expired(state, mutation):
        return "session expired"
    if state.revoked:
        return "session revoked"
    return ""


def _apply_live_event(state: LiveConnectionState, mutation: TicketMutation, event: str) -> LiveConnectionState:
    error = _live_error(state, mutation)
    if event == "action":
        prefix = "post_action" if state.now == "after" else "pre_action"
        updates = {
            f"{prefix}_attempted": True,
            f"{prefix}_close_error": error,
        }
        if not error:
            updates[f"{prefix}_dispatched"] = True
    else:
        prefix = "post_scan" if state.now == "after" else "pre_scan"
        updates = {
            f"{prefix}_attempted": True,
            f"{prefix}_close_error": error,
        }
        if not error:
            updates[f"{prefix}_frame_sent"] = True
    if error:
        updates.update({"connected": False, "close_code": 4003, "live_error": error})
    return replace(state, **updates)


def _live_connection_steps(state: LiveConnectionState, mutation: TicketMutation):
    if not state.connected:
        return []
    out = []
    if state.now == "before":
        out.append((
            "time advances beyond the underlying human session expiry",
            replace(state, now="after"),
        ))
    if state.scenario == "revocable" and not state.revoked:
        out.append((
            "the bound human session is revoked while the websocket remains open",
            replace(state, revoked=True),
        ))
    action_attempted = state.post_action_attempted if state.now == "after" else state.pre_action_attempted
    if not action_attempted:
        label = "an action frame runs the ticket live_claims boundary before dispatch"
        if mutation == "live-skips-session-expiry" and state.now == "after":
            label = "mutation: the ticket live check skips session expiry and dispatches a post-expiry action frame"
        out.append((label, _apply_live_event(state, mutation, "action")))
    scan_attempted = state.post_scan_attempted if state.now == "after" else state.pre_scan_attempted
    if not scan_attempted:
        label = "the idle room scan reauthorizes through live_claims before sending any room frame"
        if mutation == "live-skips-session-expiry" and state.now == "after":
            label = "mutation: the idle scan skips session expiry and sends a post-expiry room frame"
        out.append((label, _apply_live_event(state, mutation, "scan")))
    return out


TICKET_INITIAL = tuple(
    [TicketIssueState(name) for name in TICKET_ISSUE_FIXTURES]
    + [TicketExpiryState(name) for name in TICKET_EXPIRY_FIXTURES]
    + [TicketConsumeState(name) for name in TICKET_CONSUME_FIXTURES]
    + [
        LiveConnectionState("healthy"),
        LiveConnectionState("missing-payload"),
        LiveConnectionState("malformed-payload"),
        LiveConnectionState("revocable"),
    ]
)


def ticket_issue_boundary_accepts_exactly_valid_future_session_times(state) -> bool:
    if not isinstance(state, TicketIssueState) or not state.terminal:
        return True
    fixture = TICKET_ISSUE_FIXTURES[state.scenario]
    expected = (
        fixture.issued_at_kind == "valid"
        and fixture.session_exp_kind == "valid"
        and fixture.store_available
    )
    return state.issued == expected


def issued_ticket_payload_carries_exact_finite_session_binding(state) -> bool:
    if not isinstance(state, TicketIssueState) or not state.terminal or not state.issued:
        return True
    return (
        state.payload_has_session_exp
        and payload_session_exp_equal(state.payload_session_exp, state.input_session_exp)
        and state.payload_matches_input
        and state.payload_session_exp is not None
        and state.payload_session_exp > TICKET_NOW
        and state.payload_ticket_exp == int(TICKET_NOW) + TICKET_TTL_SECONDS
        and state.registered_session
    )


def ticket_session_expiry_predicate_is_exact_and_fail_closed(state) -> bool:
    if not isinstance(state, TicketExpiryState) or not state.terminal:
        return True
    fixture = TICKET_EXPIRY_FIXTURES[state.scenario]
    return state.expired_result == fixture.expected_expired


def ticket_consumption_boundary_and_error_order_are_exact(state) -> bool:
    if not isinstance(state, TicketConsumeState) or not state.terminal:
        return True
    fixture = TICKET_CONSUME_FIXTURES[state.scenario]
    return state.reason == fixture.expected_reason and state.accepted == (fixture.expected_reason == "accepted")


def natural_session_expiry_rejects_even_when_ticket_expiry_is_future(state) -> bool:
    if not isinstance(state, TicketConsumeState) or not state.terminal:
        return True
    fixture = TICKET_CONSUME_FIXTURES[state.scenario]
    if fixture.ticket_exp == "future" and fixture.session_exp in {"past", "equal"}:
        return not state.accepted and state.reason == "session-expired"
    return True


def missing_or_malformed_session_exp_fails_consumption_and_live_checks(state) -> bool:
    if isinstance(state, TicketConsumeState) and state.terminal:
        fixture = TICKET_CONSUME_FIXTURES[state.scenario]
        if fixture.session_exp in {"missing", "malformed"}:
            return not state.accepted and state.reason == "session-expired"
    if isinstance(state, LiveConnectionState) and state.scenario in {"missing-payload", "malformed-payload"}:
        checks = (
            (state.pre_action_attempted, state.pre_action_dispatched, state.pre_action_close_error),
            (state.post_action_attempted, state.post_action_dispatched, state.post_action_close_error),
            (state.pre_scan_attempted, state.pre_scan_frame_sent, state.pre_scan_close_error),
            (state.post_scan_attempted, state.post_scan_frame_sent, state.post_scan_close_error),
        )
        for attempted, progressed, error in checks:
            if attempted and (progressed or error != "session expired" or state.connected):
                return False
    return True


def post_expiry_action_frames_close_before_dispatch_and_valid_frames_pass(state) -> bool:
    if not isinstance(state, LiveConnectionState):
        return True
    if state.post_action_attempted:
        if state.post_action_dispatched or state.connected or state.post_action_close_error != "session expired":
            return False
    if state.scenario == "healthy" and state.pre_action_attempted:
        return state.pre_action_dispatched and not state.pre_action_close_error
    return True


def post_expiry_idle_scans_close_before_frames_and_valid_scans_pass(state) -> bool:
    if not isinstance(state, LiveConnectionState):
        return True
    if state.post_scan_attempted:
        if state.post_scan_frame_sent or state.connected or state.post_scan_close_error != "session expired":
            return False
    if state.scenario == "healthy" and state.pre_scan_attempted:
        return state.pre_scan_frame_sent and not state.pre_scan_close_error
    return True


# ── Machine 2: exact token bucket and receive-loop close ordering ──


def _repeat(value, count: int) -> tuple:
    return tuple(value for _ in range(count))


RATE_DELTAS = {
    "zero-time-burst": _repeat(Fraction(0), 245),
    "clock-regression": _repeat(Fraction(0), 240) + (
        Fraction(-100), Fraction(1, 10), Fraction(0), Fraction(1000),
        Fraction(0), Fraction(0), Fraction(0), Fraction(0),
    ),
    "huge-interval-cap": (Fraction(1000), Fraction(0), Fraction(0)),
    "steady-ten-per-second": _repeat(Fraction(1, 10), 300),
    "slower-five-per-second": _repeat(Fraction(1, 5), 300),
}


def _bucket_allow(tokens: Fraction, delta: Fraction, mutation: RateMutation) -> tuple[Fraction, bool, bool]:
    elapsed = max(Fraction(0), delta)
    refilled = tokens + elapsed * FRAME_RATE
    if mutation != "burst-cap-removed":
        refilled = min(FRAME_BURST, refilled)
    floor_hit = refilled < 1
    if floor_hit:
        if mutation == "tokens-below-one-allowed":
            return refilled - 1, True, True
        return refilled, False, True
    return refilled - 1, True, False


@dataclass(frozen=True)
class RateBucketState:
    scenario: str
    index: int = 0
    tokens: Fraction = FRAME_BURST
    results: tuple[bool, ...] = ()
    terminal: bool = False


def _rate_bucket_steps(state: RateBucketState, mutation: RateMutation):
    if state.terminal:
        return []
    deltas = RATE_DELTAS[state.scenario]
    delta = deltas[state.index]
    tokens, allowed, floor_hit = _bucket_allow(state.tokens, delta, mutation)
    index = state.index + 1
    action = f"token bucket allow() consumes frame {index} after clock delta {delta}"
    if mutation == "burst-cap-removed" and delta > 0:
        action = "mutation: refill is not clamped to the configured burst ceiling"
    elif mutation == "tokens-below-one-allowed" and floor_hit:
        action = "mutation: fewer than one token still allows the frame"
    return [(action, replace(
        state,
        index=index,
        tokens=tokens,
        results=state.results + (allowed,),
        terminal=index == len(deltas),
    ))]


@dataclass(frozen=True)
class FrameScenario:
    kinds: tuple[str, ...]
    deltas: tuple[Fraction, ...]


def _frame_scenario(kind: str, count: int, delta: Fraction) -> FrameScenario:
    return FrameScenario(_repeat(kind, count), _repeat(delta, count))


def _mixed_rejected_frames(count: int) -> tuple[str, ...]:
    return tuple("malformed" if index % 2 == 0 else "oversize" for index in range(count))


FRAME_SCENARIOS = {
    "zero-valid-overlimit": _frame_scenario("valid", 245, Fraction(0)),
    "zero-malformed-spam": _frame_scenario("malformed", 245, Fraction(0)),
    "mixed-rejected-spam": FrameScenario(_mixed_rejected_frames(245), _repeat(Fraction(0), 245)),
    "steady-valid-ten-per-second": _frame_scenario("valid", 300, Fraction(1, 10)),
}


@dataclass(frozen=True)
class FrameLoopState:
    scenario: str
    index: int = 0
    tokens: Fraction = FRAME_BURST
    terminal: bool = False
    closed: bool = False
    close_code: int = 0
    disconnect_code: int = 0
    error_frames: int = 0
    dispatched: int = 0
    rate_limited: bool = False
    trigger_frame_error: bool = False
    rate_denied_without_close: bool = False


def _frame_loop_steps(state: FrameLoopState, mutation: RateMutation):
    if state.terminal:
        return []
    fixture = FRAME_SCENARIOS[state.scenario]
    kind = fixture.kinds[state.index]
    delta = fixture.deltas[state.index]
    frame_error = kind in {"malformed", "oversize"}
    skip_rate = mutation == "frame-rejected-skips-rate-check" and frame_error
    if skip_rate:
        tokens, allowed = state.tokens, True
    else:
        tokens, allowed, floor_hit = _bucket_allow(state.tokens, delta, mutation)
    index = state.index + 1
    if not allowed and mutation != "overlimit-continues":
        action = "the over-limit frame closes the websocket with 4029 before error echo or dispatch"
        return [(action, replace(
            state,
            index=index,
            tokens=tokens,
            terminal=True,
            closed=True,
            close_code=4029,
            disconnect_code=4029,
            rate_limited=True,
            trigger_frame_error=frame_error,
        ))]
    denied_without_close = not allowed
    action = "a frame consumes one token before validation outcome handling"
    if skip_rate:
        action = "mutation: a FrameRejected frame bypasses the token bucket"
    elif denied_without_close:
        action = "mutation: an over-limit frame continues through the receive loop without closing"
    error_frames = state.error_frames + (1 if frame_error else 0)
    dispatched = state.dispatched + (0 if frame_error else 1)
    return [(action, replace(
        state,
        index=index,
        tokens=tokens,
        terminal=index == len(fixture.kinds),
        error_frames=error_frames,
        dispatched=dispatched,
        rate_limited=state.rate_limited or denied_without_close,
        rate_denied_without_close=state.rate_denied_without_close or denied_without_close,
    ))]


@dataclass(frozen=True)
class ConnectionIsolationState:
    spam_index: int = 0
    healthy_index: int = 0
    spam_tokens: Fraction = FRAME_BURST
    healthy_tokens: Fraction = FRAME_BURST
    spam_closed: bool = False
    healthy_closed: bool = False
    spam_error_frames: int = 0
    healthy_frames: int = 0

    @property
    def terminal(self) -> bool:
        return self.spam_closed and self.healthy_index == 3


def _connection_isolation_steps(state: ConnectionIsolationState, mutation: RateMutation):
    out = []
    if not state.spam_closed:
        if state.spam_index < 240:
            out.append((
                "a zero-time malformed spam frame spends one token only from the spam connection bucket",
                replace(
                    state,
                    spam_index=state.spam_index + 1,
                    spam_tokens=state.spam_tokens - 1,
                    spam_error_frames=state.spam_error_frames + 1,
                ),
            ))
        elif state.spam_index == 240:
            out.append((
                "the 241st spam frame closes only the spam connection with 4029",
                replace(state, spam_index=state.spam_index + 1, spam_closed=True),
            ))
    if state.healthy_index < 3:
        out.append((
            "an interleaved healthy connection frame spends one token only from the healthy bucket",
            replace(
                state,
                healthy_index=state.healthy_index + 1,
                healthy_tokens=state.healthy_tokens - 1,
                healthy_frames=state.healthy_frames + 1,
            ),
        ))
    return out


RATE_INITIAL = tuple(
    [RateBucketState(name) for name in RATE_DELTAS]
    + [FrameLoopState(name) for name in FRAME_SCENARIOS]
    + [ConnectionIsolationState()]
)


def token_bucket_balance_always_stays_inside_zero_and_burst(state) -> bool:
    if isinstance(state, RateBucketState):
        return Fraction(0) <= state.tokens <= FRAME_BURST
    if isinstance(state, FrameLoopState):
        return Fraction(0) <= state.tokens <= FRAME_BURST
    if isinstance(state, ConnectionIsolationState):
        return (
            Fraction(0) <= state.spam_tokens <= FRAME_BURST
            and Fraction(0) <= state.healthy_tokens <= FRAME_BURST
        )
    return True


def clock_regression_never_refills_and_large_intervals_clamp_exactly(state) -> bool:
    if not isinstance(state, RateBucketState) or not state.terminal:
        return True
    if state.scenario == "clock-regression":
        expected = _repeat(True, 240) + (False, True, False) + _repeat(True, 5)
        return state.results == expected
    if state.scenario == "huge-interval-cap":
        return state.results == (True, True, True) and state.tokens == FRAME_BURST - 3
    return True


def zero_time_burst_accepts_exactly_240_then_rejects(state) -> bool:
    if not isinstance(state, RateBucketState) or state.scenario != "zero-time-burst":
        return True
    if len(state.results) > 240 and state.results[240]:
        return False
    if not state.terminal:
        return True
    return state.results == _repeat(True, 240) + _repeat(False, 5)


def steady_clients_at_or_below_ten_frames_per_second_are_never_rejected(state) -> bool:
    if not isinstance(state, RateBucketState) or state.scenario not in {"steady-ten-per-second", "slower-five-per-second"}:
        return True
    if False in state.results:
        return False
    return not state.terminal or len(state.results) == 300


def rejected_frames_consume_tokens_and_error_echo_is_bounded(state) -> bool:
    if not isinstance(state, FrameLoopState) or state.scenario not in {"zero-malformed-spam", "mixed-rejected-spam"}:
        return True
    if state.error_frames > 240:
        return False
    if not state.terminal:
        return True
    return (
        state.closed
        and state.close_code == 4029
        and state.disconnect_code == 4029
        and state.rate_limited
        and state.trigger_frame_error
        and state.error_frames == 240
    )


def overlimit_close_is_4029_before_echo_or_dispatch_and_loop_stops(state) -> bool:
    if not isinstance(state, FrameLoopState):
        return True
    if state.rate_denied_without_close:
        return False
    if not state.terminal or state.scenario != "zero-valid-overlimit":
        return True
    return (
        state.closed
        and state.close_code == 4029
        and state.disconnect_code == 4029
        and state.rate_limited
        and not state.trigger_frame_error
        and state.dispatched == 240
        and state.index == 241
    )


def frame_limiter_state_is_independent_per_connection(state) -> bool:
    if not isinstance(state, ConnectionIsolationState):
        return True
    if state.healthy_tokens != FRAME_BURST - state.healthy_index:
        return False
    if state.spam_index <= 240 and state.spam_tokens != FRAME_BURST - state.spam_index:
        return False
    if not state.terminal:
        return True
    return (
        state.spam_closed
        and state.spam_index == 241
        and state.spam_error_frames == 240
        and state.spam_tokens == 0
        and not state.healthy_closed
        and state.healthy_index == 3
        and state.healthy_frames == 3
        and state.healthy_tokens == FRAME_BURST - 3
    )


# ── Machine 3: knowledge authorization before existence/transport/service ──


ROUTES = ("create", "list", "search", "get")
ROLES = ("outsider", "viewer", "member", "owner")
ROOMS = ("hub", "xmtp", "missing")
CREATE_AUTHORS = ("omitted", "self", "foreign")
ROLE_RANK = {"outsider": -1, "viewer": 0, "member": 1, "owner": 2}


def _knowledge_fixtures() -> dict[str, tuple[str, str, str, str]]:
    fixtures = {}
    for role in ROLES:
        for room in ROOMS:
            for author in CREATE_AUTHORS:
                key = f"create|{role}|{room}|{author}"
                fixtures[key] = ("create", role, room, author)
            for route in ("list", "search", "get"):
                key = f"{route}|{role}|{room}|none"
                fixtures[key] = (route, role, room, "none")
    return fixtures


KNOWLEDGE_FIXTURES = _knowledge_fixtures()


@dataclass(frozen=True)
class KnowledgeRouteState:
    scenario: str
    stage: str = "entry"  # entry / after-auth / after-transport / ready / terminal
    events: tuple[str, ...] = ()
    status: str = ""
    service_kind: str = ""
    service_author: str = ""
    room_lookup_before_auth: bool = False
    transport_guard_reached: bool = False
    author_check_reached: bool = False
    foreign_payload_reached_service: bool = False


def _knowledge_terminal(state: KnowledgeRouteState, events: tuple[str, ...], status: str, **updates) -> KnowledgeRouteState:
    return replace(state, stage="terminal", events=events, status=status, **updates)


def _knowledge_authorized(role: str, room: str, route: str, mutation: KnowledgeMutation) -> tuple[bool, str]:
    if room == "missing" or role == "outsider":
        return False, "no-access"
    minimum = 0
    if route == "create" and mutation != "create-member-gate-removed":
        minimum = 1
    if ROLE_RANK[role] < minimum:
        return False, "requires-member"
    return True, ""


def _knowledge_steps(state: KnowledgeRouteState, mutation: KnowledgeMutation):
    if state.stage == "terminal":
        return []
    route, role, room, author = KNOWLEDGE_FIXTURES[state.scenario]
    events = state.events
    if state.stage == "entry":
        room_probe = mutation == "ensure-room-oracle-restored"
        if room_probe:
            events = events + ("ensure-room-probe",)
            if room == "missing":
                return [(
                    "mutation: the restored pre-auth room probe returns 404 for a missing room",
                    _knowledge_terminal(state, events, "404:room-not-found", room_lookup_before_auth=True),
                )]
        events = events + ("require-role",)
        authorized, reason = _knowledge_authorized(role, room, route, mutation)
        action = "require_role is the first authorization boundary for the knowledge route"
        if room_probe:
            action = "mutation: a room existence probe runs before require_role"
        elif mutation == "create-member-gate-removed" and route == "create" and role == "viewer" and authorized:
            action = "mutation: create_doc admits a viewer because the member gate is removed"
        if not authorized:
            return [(action, _knowledge_terminal(
                state,
                events,
                f"403:{reason}",
                room_lookup_before_auth=room_probe,
            ))]
        return [(action, replace(
            state,
            stage="after-auth",
            events=events,
            room_lookup_before_auth=room_probe,
        ))]
    if state.stage == "after-auth":
        guard_removed = mutation == "encrypted-room-guard-removed"
        if not guard_removed:
            events = events + ("reject-encrypted-room",)
        action = "_reject_encrypted_room runs before any knowledge service read or write"
        if guard_removed:
            action = "mutation: the encrypted-room transport guard is removed"
        if room == "xmtp" and not guard_removed:
            return [(action, _knowledge_terminal(
                state,
                events,
                "409:body-not-on-hub",
                transport_guard_reached=True,
            ))]
        return [(action, replace(
            state,
            stage="after-transport",
            events=events,
            transport_guard_reached=not guard_removed,
        ))]
    if state.stage == "after-transport":
        check_removed = mutation == "author-impersonation-check-removed"
        if route == "create" and not check_removed:
            events = events + ("author-impersonation-check",)
        if route == "create" and author == "foreign" and not check_removed:
            return [(
                "a foreign author_id is rejected before the knowledge service write",
                _knowledge_terminal(state, events, "403:author-impersonation", author_check_reached=True),
            )]
        action = "the author boundary passes control to the service call"
        if route == "create" and author == "foreign" and check_removed:
            action = "mutation: a foreign author_id bypasses the removed validation and reaches the service boundary"
        return [(
            action,
            replace(
                state,
                stage="ready",
                events=events,
                author_check_reached=route == "create" and not check_removed,
            ),
        )]
    if state.stage == "ready":
        write = route == "create"
        service_author = "current-user" if write else ""
        service_kind = "write" if write else "read"
        events = events + (f"service-{service_kind}",)
        return [(
            "the knowledge service operation runs only after every route guard",
            _knowledge_terminal(
                state,
                events,
                "200",
                service_kind=service_kind,
                service_author=service_author,
                foreign_payload_reached_service=write and author == "foreign",
            ),
        )]
    return []


KNOWLEDGE_INITIAL = tuple(KnowledgeRouteState(name) for name in KNOWLEDGE_FIXTURES)


def _parts(state: KnowledgeRouteState) -> tuple[str, str, str, str]:
    return KNOWLEDGE_FIXTURES[state.scenario]


def require_role_is_first_and_no_preauth_room_probe_exists(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or not state.events:
        return True
    if state.room_lookup_before_auth or state.events[0] != "require-role":
        return False
    if "service-write" in state.events:
        return state.events.index("require-role") < state.events.index("service-write")
    if "service-read" in state.events:
        return state.events.index("require-role") < state.events.index("service-read")
    return True


def outsider_existing_room_and_missing_room_have_one_indistinguishable_failure(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or state.stage != "terminal":
        return True
    route, role, room, author = _parts(state)
    if role != "outsider":
        return True
    return (
        state.status == "403:no-access"
        and not state.status.startswith("404")
        and not state.service_kind
        and not state.transport_guard_reached
    )


def create_role_boundary_is_exact_for_viewer_member_and_owner(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or state.stage != "terminal":
        return True
    route, role, room, author = _parts(state)
    if (route, room, author) != ("create", "hub", "omitted"):
        return True
    if role == "outsider":
        return state.status == "403:no-access" and not state.service_kind
    if role == "viewer":
        return state.status == "403:requires-member" and not state.service_kind
    return state.status == "200" and state.service_kind == "write" and state.service_author == "current-user"


def author_id_cannot_impersonate_another_user_before_service(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or state.stage != "terminal":
        return True
    route, role, room, author = _parts(state)
    if route != "create" or room != "hub" or role not in {"member", "owner"}:
        return True
    if author == "foreign":
        return (
            state.status == "403:author-impersonation"
            and state.author_check_reached
            and not state.service_kind
            and not state.foreign_payload_reached_service
        )
    return state.status == "200" and state.service_kind == "write" and state.service_author == "current-user"


def xmtp_rooms_never_reach_knowledge_service_reads_or_writes(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or state.stage != "terminal":
        return True
    route, role, room, author = _parts(state)
    if room != "xmtp":
        return True
    if state.service_kind:
        return False
    authorized_for_transport_gate = (
        role in {"member", "owner"} if route == "create" else role in {"viewer", "member", "owner"}
    )
    if authorized_for_transport_gate:
        return state.status == "409:body-not-on-hub" and state.transport_guard_reached
    return state.status.startswith("403:")


def xmtp_service_read_or_write_is_never_reached(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or state.stage != "terminal":
        return True
    route, role, room, author = _parts(state)
    return room != "xmtp" or not state.service_kind


def successful_operations_use_the_exact_guard_order_and_service_boundary(state) -> bool:
    if not isinstance(state, KnowledgeRouteState) or state.stage != "terminal":
        return True
    route, role, room, author = _parts(state)
    if not state.service_kind:
        return state.status != "200"
    if state.status != "200":
        return False
    if route == "create":
        expected = ("require-role", "reject-encrypted-room", "author-impersonation-check", "service-write")
    else:
        expected = ("require-role", "reject-encrypted-room", "service-read")
    return state.events == expected


# ── Formatters, check constructors, and mutation matrix ──


def fmt_ticket_state(state) -> str:
    if isinstance(state, TicketIssueState):
        return (
            f"issue={state.scenario}, terminal={state.terminal}, issued={state.issued}, "
            f"has_session_exp={state.payload_has_session_exp}, session_exp={state.payload_session_exp}"
        )
    if isinstance(state, TicketExpiryState):
        return f"expiry={state.scenario}, terminal={state.terminal}, expired={state.expired_result}"
    if isinstance(state, TicketConsumeState):
        return f"consume={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, reason={state.reason}"
    if isinstance(state, LiveConnectionState):
        return (
            f"live={state.scenario}, now={state.now}, revoked={state.revoked}, connected={state.connected}, "
            f"pre_action={state.pre_action_attempted}/{state.pre_action_dispatched}/{state.pre_action_close_error}, "
            f"post_action={state.post_action_attempted}/{state.post_action_dispatched}/{state.post_action_close_error}, "
            f"pre_scan={state.pre_scan_attempted}/{state.pre_scan_frame_sent}/{state.pre_scan_close_error}, "
            f"post_scan={state.post_scan_attempted}/{state.post_scan_frame_sent}/{state.post_scan_close_error}"
        )
    return repr(state)


def fmt_rate_state(state) -> str:
    if isinstance(state, RateBucketState):
        shown = state.results[-4:]
        return f"bucket={state.scenario}, index={state.index}, tokens={state.tokens}, tail={shown}, terminal={state.terminal}"
    if isinstance(state, FrameLoopState):
        return (
            f"loop={state.scenario}, index={state.index}, tokens={state.tokens}, closed={state.closed}/{state.close_code}, "
            f"errors={state.error_frames}, dispatched={state.dispatched}, terminal={state.terminal}"
        )
    if isinstance(state, ConnectionIsolationState):
        return (
            f"isolation spam={state.spam_index}/{state.spam_tokens}/closed={state.spam_closed}, "
            f"healthy={state.healthy_index}/{state.healthy_tokens}/closed={state.healthy_closed}"
        )
    return repr(state)


def fmt_knowledge_state(state) -> str:
    if isinstance(state, KnowledgeRouteState):
        return (
            f"knowledge={state.scenario}, stage={state.stage}, status={state.status}, "
            f"events={list(state.events)}, service={state.service_kind}/{state.service_author}"
        )
    return repr(state)


def _ticket_successors(mutation: TicketMutation):
    def steps(state):
        if isinstance(state, TicketIssueState):
            return _ticket_issue_steps(state, mutation)
        if isinstance(state, TicketExpiryState):
            return _ticket_expiry_steps(state, mutation)
        if isinstance(state, TicketConsumeState):
            return _ticket_consume_steps(state, mutation)
        if isinstance(state, LiveConnectionState):
            return _live_connection_steps(state, mutation)
        return []
    return steps


def _rate_successors(mutation: RateMutation):
    def steps(state):
        if isinstance(state, RateBucketState):
            return _rate_bucket_steps(state, mutation)
        if isinstance(state, FrameLoopState):
            return _frame_loop_steps(state, mutation)
        if isinstance(state, ConnectionIsolationState):
            return _connection_isolation_steps(state, mutation)
        return []
    return steps


def _knowledge_successors(mutation: KnowledgeMutation):
    def steps(state):
        if isinstance(state, KnowledgeRouteState):
            return _knowledge_steps(state, mutation)
        return []
    return steps


def _ticket_check(invariant: str, predicate, mutation: TicketMutation = "none"):
    return bfs_check(
        model=TICKET_MODEL,
        invariant=invariant,
        initial=TICKET_INITIAL,
        successors=_ticket_successors(mutation),
        holds=predicate,
    )


def _rate_check(invariant: str, predicate, mutation: RateMutation = "none"):
    return bfs_check(
        model=RATE_MODEL,
        invariant=invariant,
        initial=RATE_INITIAL,
        successors=_rate_successors(mutation),
        holds=predicate,
    )


def _knowledge_check(invariant: str, predicate, mutation: KnowledgeMutation = "none"):
    return bfs_check(
        model=KNOWLEDGE_MODEL,
        invariant=invariant,
        initial=KNOWLEDGE_INITIAL,
        successors=_knowledge_successors(mutation),
        holds=predicate,
    )


TICKET_SPECS = (
    ("WS ticket issuance accepts exactly finite unexpired session time bounds", ticket_issue_boundary_accepts_exactly_valid_future_session_times),
    ("every issued WS ticket payload carries the exact finite session_exp binding", issued_ticket_payload_carries_exact_finite_session_binding),
    ("ws_ticket_session_expired is exact at future equality past missing and non-finite boundaries", ticket_session_expiry_predicate_is_exact_and_fail_closed),
    ("ticket consumption checks short expiry then natural session expiry then revocation exactly", ticket_consumption_boundary_and_error_order_are_exact),
    ("natural session expiry rejects consumption even when the short ticket expiry remains future", natural_session_expiry_rejects_even_when_ticket_expiry_is_future),
    ("missing or malformed session_exp payloads fail closed at consumption and live checks", missing_or_malformed_session_exp_fails_consumption_and_live_checks),
    ("the next post-expiry action frame closes before dispatch while valid unexpired frames pass", post_expiry_action_frames_close_before_dispatch_and_valid_frames_pass),
    ("the next post-expiry idle scan closes before any room frame while valid scans pass", post_expiry_idle_scans_close_before_frames_and_valid_scans_pass),
)

RATE_SPECS = (
    ("token bucket balance always remains within zero and the 240-frame burst", token_bucket_balance_always_stays_inside_zero_and_burst),
    ("clock regression never refills and large intervals clamp exactly at burst", clock_regression_never_refills_and_large_intervals_clamp_exactly),
    ("a zero-time burst accepts exactly 240 frames and rejects frame 241", zero_time_burst_accepts_exactly_240_then_rejects),
    ("clients at or below ten frames per second are never rejected", steady_clients_at_or_below_ten_frames_per_second_are_never_rejected),
    ("malformed and oversize rejected frames consume tokens so error echo stops at the burst", rejected_frames_consume_tokens_and_error_echo_is_bounded),
    ("the over-limit frame closes with 4029 before error echo or dispatch and stops the loop", overlimit_close_is_4029_before_echo_or_dispatch_and_loop_stops),
    ("frame limiter tokens and closure are independent per connection", frame_limiter_state_is_independent_per_connection),
)

KNOWLEDGE_SPECS = (
    ("require_role is the first boundary and no pre-auth room existence probe exists", require_role_is_first_and_no_preauth_room_probe_exists),
    ("outsiders and missing rooms receive one indistinguishable unauthorized failure", outsider_existing_room_and_missing_room_have_one_indistinguishable_failure),
    ("create_doc admits exactly member and owner while viewer is denied before service", create_role_boundary_is_exact_for_viewer_member_and_owner),
    ("member and owner cannot pass a foreign author_id into the document service", author_id_cannot_impersonate_another_user_before_service),
    ("xmtp encrypted rooms never reach knowledge service reads or writes", xmtp_rooms_never_reach_knowledge_service_reads_or_writes),
    ("successful knowledge operations use the exact require-role transport author service order", successful_operations_use_the_exact_guard_order_and_service_boundary),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_ticket_check(name, predicate), fmt_ticket_state, "proved") for name, predicate in TICKET_SPECS]
        checks.extend((_rate_check(name, predicate), fmt_rate_state, "proved") for name, predicate in RATE_SPECS)
        checks.extend((_knowledge_check(name, predicate), fmt_knowledge_state, "proved") for name, predicate in KNOWLEDGE_SPECS)
        return checks

    ticket_variants = (
        (
            "issue-omits-session-exp",
            "mutation omitting session_exp from an issued ticket breaks the exact payload binding",
            issued_ticket_payload_carries_exact_finite_session_binding,
        ),
        (
            "missing-session-exp-not-expired",
            "mutation treating missing session_exp as unexpired admits a legacy or forged payload",
            missing_or_malformed_session_exp_fails_consumption_and_live_checks,
        ),
        (
            "consume-skips-session-expiry",
            "mutation skipping consumption session-expiry validation accepts a naturally expired session",
            natural_session_expiry_rejects_even_when_ticket_expiry_is_future,
        ),
        (
            "live-skips-session-expiry",
            "mutation skipping the ticket live session-expiry check dispatches a post-expiry action frame",
            post_expiry_action_frames_close_before_dispatch_and_valid_frames_pass,
        ),
        (
            "issue-accepts-expired-session",
            "mutation accepting an expired session during issuance violates the exact issuance boundary",
            ticket_issue_boundary_accepts_exactly_valid_future_session_times,
        ),
    )
    rate_variants = (
        (
            "frame-rejected-skips-rate-check",
            "mutation bypassing rate limiting for FrameRejected traffic amplifies error echo beyond the burst",
            rejected_frames_consume_tokens_and_error_echo_is_bounded,
        ),
        (
            "burst-cap-removed",
            "mutation removing the burst ceiling overflows the token bucket",
            token_bucket_balance_always_stays_inside_zero_and_burst,
        ),
        (
            "overlimit-continues",
            "mutation continuing after an over-limit frame bypasses the 4029 close boundary",
            overlimit_close_is_4029_before_echo_or_dispatch_and_loop_stops,
        ),
        (
            "tokens-below-one-allowed",
            "mutation allowing frames below one token accepts zero-time frame 241",
            zero_time_burst_accepts_exactly_240_then_rejects,
        ),
    )
    knowledge_variants = (
        (
            "ensure-room-oracle-restored",
            "mutation restoring a pre-auth room probe exposes a 404 room-existence oracle",
            outsider_existing_room_and_missing_room_have_one_indistinguishable_failure,
        ),
        (
            "encrypted-room-guard-removed",
            "mutation removing the encrypted-room guard reaches plaintext knowledge service operations",
            xmtp_service_read_or_write_is_never_reached,
        ),
        (
            "create-member-gate-removed",
            "mutation removing the create_doc member gate admits a viewer writer",
            create_role_boundary_is_exact_for_viewer_member_and_owner,
        ),
        (
            "author-impersonation-check-removed",
            "mutation removing author validation reaches service with a foreign author payload",
            author_id_cannot_impersonate_another_user_before_service,
        ),
    )

    checks = []
    for mutation, invariant, predicate in ticket_variants:
        checks.append((_ticket_check(invariant, predicate, mutation), fmt_ticket_state, "counterexample"))
    for mutation, invariant, predicate in rate_variants:
        checks.append((_rate_check(invariant, predicate, mutation), fmt_rate_state, "counterexample"))
    for mutation, invariant, predicate in knowledge_variants:
        checks.append((_knowledge_check(invariant, predicate, mutation), fmt_knowledge_state, "counterexample"))
    return checks
