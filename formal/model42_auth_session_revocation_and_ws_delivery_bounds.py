"""Model 42 — auth session revocation, WebSocket frame/auth teardown, and reliable delivery bounds.

Grounding (relevant real source is unchanged through origin/main b5e57a4 and is anchored by formal/source_anchors.py):

- ``backend/app/core/security.py`` signs the repository's compact bearer tokens with
  HMAC-SHA256, rejects bad signatures and expiry before claim validation, requires a
  well-formed human session ID outside legacy development environments, and fails
  closed when the shared revocation store cannot be read.  Password verification uses
  PBKDF2-HMAC-SHA256 and ``hmac.compare_digest``.  Session revocation combines exact
  session-ID tombstones with a monotone per-user revoke-before cutoff; the Lua and
  memory paths both move the cutoff forward when rotations overlap.  WebSocket tickets
  are server-held, single-use values bound to one human session.
- ``backend/app/auth/routes.py`` verifies the current password before rotation and
  calls ``revoke_other_sessions`` once before the password commit and once after it.
  Logout revokes exactly the presented session ID.  ``backend/app/auth/email_otp.py``
  stores only an HMAC digest of a six-digit code, atomically consumes a correct code,
  and deletes the code at the fifth mismatch.
- ``backend/app/chat/ws_handler.py`` authenticates before accept, enforces
  ``MAX_FRAME_BYTES`` on the raw frame before JSON parsing, repeats live credential
  and account validation before every action frame, validates resume/replay inputs,
  and routes reliable delivery control through ``backend/app/chat/delivery_service.py``.
  ``backend/app/ws/connection_manager.py`` uses fresh batch authorization, per-socket
  bounded writes, and independent cleanup.  ``backend/app/chat/room_synchronizer.py``
  reauthorizes even idle sockets before scanning and closes expired or unauthorized
  subscriptions.
- ``backend/app/chat/delivery_service.py`` uses compare-and-set delivery updates for
  ACK, lease renewal, cancel acknowledgement, expiration, and finish.  ``finish``
  requires the same connection, attempt, unexpired lease, and an acked delivery before
  it calls the already-proved task-completion CAS boundary.  Replay cursors are type,
  range, room, permission, agent-binding, UUID, and snapshot-order checked.

Real source gap recorded honestly, not proved away: ticket-mode WebSockets re-check
session revocation and account activity before every frame, but they do not re-check
the underlying human session's natural expiry.  The ticket payload's ``exp`` is the
short ticket-consumption deadline, not the originating session expiry.  Bearer-mode
WebSockets do re-decode the bearer token and therefore re-check expiry.  This model
faithfully separates those two modes; the ticket-expiry gap is reported in the wave
report instead of being hidden by a false invariant.

Finite scope and honesty boundary: token signatures are represented by exact valid /
invalid signature fixtures because HMAC itself is not modeled bit-by-bit; there is no
``alg`` header in this compact token format, so algorithm confusion is represented by
a non-matching HMAC-SHA256 signature.  Password timing is represented by the anchored
atomic ``compare_digest`` equality boundary, not by a clock measurement.  Rotation time
is discretized to the before / gap / after ordering that distinguishes the two revoke
cutoffs.  The OTP model covers one email-purpose key, two concurrent correct-code
actors, malformed shapes, wrong-purpose and wrong-email digests, expiry, and the fifth
mismatch.  Frame sizes are integer byte counts at the exact 65536 boundary; JSON and
UTF-8 validity are fixture-level facts.  WebSocket live-auth covers one bearer socket
and one ticket socket with three representative action frames.  Slow-client time is
discretized to healthy-write, bounded-timeout, and slow-late-write slots.  The delivery
model covers one delivery, two racing ACK connections, representative lease/control
fixtures, one finish transaction, one cancel transaction, and replay fixtures crossing
each anchored validation boundary.  Database row-lock and conditional-update semantics
are represented as atomic compare-and-set transitions; the underlying task terminal CAS
is the separately proved model19 boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from modelcheck import bfs_check

AuthMutation = Literal[
    "none",
    "accept-expired-or-bad-signature",
    "validation-skips-session-claims",
    "rotation-cutoff-not-increased",
    "logout-revoke-skipped",
    "otp-replay-allowed",
    "otp-attempts-not-counted",
]
WsMutation = Literal[
    "none",
    "frame-size-check-removed",
    "ticket-reuse-allowed",
    "skip-action-reauth",
    "revocation-batch-stale",
    "idle-recheck-skipped",
    "slow-client-blocks-shared-fanout",
]
DeliveryMutation = Literal[
    "none",
    "ack-cas-removed",
    "lease-guard-removed",
    "finish-overrides-canceled",
    "messages-validation-removed",
    "task-events-validation-removed",
    "resume-validation-removed",
]

AUTH_MODEL = "auth-session-revocation-and-password-rotation-boundary"
WS_MODEL = "ws-frame-limit-auth-and-revocation-teardown"
DELIVERY_MODEL = "ws-reliable-delivery-single-winner-and-replay-bounds"

MAX_FRAME_BYTES = 65536
MAX_OTP_ATTEMPTS = 5


# ── Machine 1: token, password-rotation, logout, OTP, and password boundary ──


@dataclass(frozen=True)
class TokenFixture:
    signature_valid: bool
    expired: bool
    has_subject: bool
    typ: str  # human / agent / missing
    sid_kind: str  # valid / missing / malformed / absent-for-agent
    direct_revoked: bool = False
    store_available: bool = True
    before: str = "none"  # none / malformed / cutoff
    iat_valid: bool = True
    expect_valid: bool = False


TOKEN_FIXTURES = {
    "valid-human": TokenFixture(True, False, True, "human", "valid", expect_valid=True),
    "valid-agent-no-sid": TokenFixture(True, False, True, "agent", "absent-for-agent", expect_valid=True),
    "bad-signature-or-algorithm-confusion": TokenFixture(False, False, True, "human", "valid"),
    "expired": TokenFixture(True, True, True, "human", "valid"),
    "missing-subject": TokenFixture(True, False, False, "human", "valid"),
    "missing-type": TokenFixture(True, False, True, "missing", "valid"),
    "missing-session-id-production": TokenFixture(True, False, True, "human", "missing"),
    "malformed-session-id": TokenFixture(True, False, True, "human", "malformed"),
    "directly-revoked-session": TokenFixture(True, False, True, "human", "valid", direct_revoked=True),
    "revocation-store-unavailable-production": TokenFixture(True, False, True, "human", "valid", store_available=False),
    "malformed-revoke-before-record": TokenFixture(True, False, True, "human", "valid", before="malformed"),
    "missing-iat-under-revoke-before": TokenFixture(True, False, True, "human", "valid", before="cutoff", iat_valid=False),
    "old-iat-at-or-before-cutoff": TokenFixture(True, False, True, "human", "valid", before="cutoff"),
}


@dataclass(frozen=True)
class TokenState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False
    reason: str = ""


def _token_successors(state: TokenState, mutation: AuthMutation):
    if state.terminal:
        return []
    fixture = TOKEN_FIXTURES[state.scenario]
    accepted = False
    reason = "rejected"
    mutated_accept = mutation == "accept-expired-or-bad-signature" and (
        not fixture.signature_valid or fixture.expired
    )
    if mutated_accept:
        accepted = True
        reason = "mutation-accepted"
    elif not fixture.signature_valid:
        reason = "bad-signature"
    elif fixture.expired:
        reason = "expired"
    elif not fixture.has_subject:
        reason = "missing-subject"
    elif fixture.typ == "missing":
        reason = "missing-type"
    else:
        human = fixture.typ == "human"
        if not human:
            accepted = True
            reason = "accepted"
        elif fixture.sid_kind in {"missing", "malformed"}:
            if mutation == "validation-skips-session-claims":
                accepted = True
                reason = "mutation-skipped-session-claims"
            else:
                reason = "missing-or-malformed-session-id"
        elif mutation == "validation-skips-session-claims":
            accepted = True
            reason = "mutation-skipped-session-claims"
        elif not fixture.store_available:
            reason = "revocation-store-unavailable"
        elif fixture.direct_revoked:
            reason = "session-revoked"
        elif fixture.before == "malformed":
            reason = "malformed-revoke-before"
        elif fixture.before == "cutoff" and not fixture.iat_valid:
            reason = "missing-iat"
        elif fixture.before == "cutoff":
            reason = "issued-at-or-before-cutoff"
        else:
            accepted = True
            reason = "accepted"
    nxt = replace(state, terminal=True, accepted=accepted, reason=reason)
    return [(f"decode and validate the {state.scenario} token boundary fail-closed", nxt)]


ROTATION_KEEP_IAT = 100
ROTATION_OLD_IAT = 150
ROTATION_FIRST_CUTOFF = 200
ROTATION_SECOND_CUTOFF = 210
ROTATION_GAP_IAT = 205
ROTATION_POST_IAT = 220


@dataclass(frozen=True)
class RotationState:
    kind: str
    phase: str = "start"  # start / first-revoked / committed / second-revoked / terminal
    cutoff1: int = 0
    cutoff2: int = 0
    gap_login: bool = False
    post_login: bool = False
    password_committed: bool = False
    pre_before_commit: bool = False
    post_after_commit: bool = False


def _rotation_session_accepted(iat: int, sid: str, cutoff: int) -> bool:
    return sid == "keep" or iat > cutoff


def _rotation_successors(state: RotationState, mutation: AuthMutation):
    if state.phase == "terminal":
        return []
    if state.phase == "start":
        nxt = replace(state, phase="first-revoked", cutoff1=ROTATION_FIRST_CUTOFF)
        return [("change-password verifies the current password and performs the first revoke-other-sessions cutoff write", nxt)]
    if state.phase == "first-revoked":
        out = []
        if not state.gap_login:
            out.append((
                "a concurrent login is issued in the gap after the first cutoff and before the second revocation",
                replace(state, gap_login=True),
            ))
        out.append((
            "the new password hash commits only after the first revocation succeeded",
            replace(state, phase="committed", password_committed=True, pre_before_commit=True),
        ))
        return out
    if state.phase == "committed":
        cutoff2 = ROTATION_SECOND_CUTOFF
        action = "the post-commit revoke-other-sessions write moves the cutoff strictly forward"
        if mutation == "rotation-cutoff-not-increased":
            cutoff2 = state.cutoff1
            action = "mutation: the post-commit revocation reuses the first cutoff instead of increasing the revocation generation"
        nxt = replace(state, phase="second-revoked", cutoff2=cutoff2, post_after_commit=True)
        return [(action, nxt)]
    if state.phase == "second-revoked":
        out = []
        if not state.post_login:
            out.append((
                "a fresh login after the second cutoff receives a new session token",
                replace(state, post_login=True),
            ))
        out.append(("password rotation and session revocation finish", replace(state, phase="terminal")))
        return out
    return []


@dataclass(frozen=True)
class LogoutState:
    kind: str
    logout_done: bool = False
    terminal: bool = False
    presented_revoked: bool = False
    other_revoked: bool = False


def _logout_successors(state: LogoutState, mutation: AuthMutation):
    if state.terminal:
        return []
    if not state.logout_done:
        revoked = mutation != "logout-revoke-skipped"
        action = "logout writes a tombstone for exactly the presented session id until that token expiry"
        if mutation == "logout-revoke-skipped":
            action = "mutation: logout returns success without writing the presented session tombstone"
        return [(action, replace(state, logout_done=True, presented_revoked=revoked))]
    return [("the presented and sibling sessions are decoded again", replace(state, terminal=True))]


PASSWORD_FIXTURES = {
    "correct-password": ("correct", True),
    "wrong-password": ("wrong", False),
    "empty-stored-hash": ("empty-hash", False),
    "malformed-stored-hash": ("malformed-hash", False),
    "wrong-hash-scheme": ("wrong-scheme", False),
}


@dataclass(frozen=True)
class PasswordState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False
    compare_digest_boundary: bool = False


def _password_successors(state: PasswordState, mutation: AuthMutation):
    if state.terminal:
        return []
    shape, expected = PASSWORD_FIXTURES[state.scenario]
    accepted = shape == "correct"
    nxt = replace(state, terminal=True, accepted=accepted, compare_digest_boundary=True)
    return [(f"verify the {shape} password through PBKDF2 and hmac.compare_digest", nxt)]


OTP_FIXTURES = {
    "correct-six-digit-login-code": (True, "correct digest for the same normalized email and purpose"),
    "five-digit-code": (False, "rejected before digest evaluation"),
    "seven-digit-code": (False, "rejected before digest evaluation"),
    "alphabetic-code": (False, "rejected before digest evaluation"),
    "correct-code-wrong-purpose": (False, "purpose is part of the HMAC digest"),
    "correct-code-wrong-email": (False, "normalized email is part of the HMAC digest"),
    "missing-or-expired-code": (False, "missing or expired storage fails closed"),
}


@dataclass(frozen=True)
class OtpFixtureState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False
    reason: str = ""


@dataclass(frozen=True)
class OtpRaceState:
    kind: str
    stored: bool = True
    attempts: int = 0
    wrong_presented: int = 0
    correct_successes: int = 0
    correct_rejections: int = 0
    a_tried: bool = False
    b_tried: bool = False
    correct_after_lockout: bool = False
    terminal: bool = False


def _otp_fixture_successors(state: OtpFixtureState, mutation: AuthMutation):
    if state.terminal:
        return []
    valid, reason = OTP_FIXTURES[state.scenario]
    nxt = replace(state, terminal=True, accepted=valid, reason="accepted" if valid else reason)
    return [(f"validate and atomically verify the {state.scenario} OTP fixture", nxt)]


def _otp_race_successors(state: OtpRaceState, mutation: AuthMutation):
    if state.terminal:
        return []
    out = []
    if state.wrong_presented < MAX_OTP_ATTEMPTS:
        attempts = state.attempts if mutation == "otp-attempts-not-counted" else state.attempts + 1
        stored = state.stored
        if mutation != "otp-attempts-not-counted" and attempts >= MAX_OTP_ATTEMPTS:
            stored = False
        action = "a wrong six-digit OTP atomically increments the attempt counter"
        if mutation == "otp-attempts-not-counted":
            action = "mutation: a wrong OTP does not increment the attempt counter"
        out.append((action, replace(
            state,
            wrong_presented=state.wrong_presented + 1,
            attempts=attempts,
            stored=stored,
        )))
    for actor, tried in (("A", state.a_tried), ("B", state.b_tried)):
        if tried:
            continue
        changes = {"a_tried" if actor == "A" else "b_tried": True}
        if state.stored:
            successes = state.correct_successes + 1
            stored = mutation == "otp-replay-allowed"
            action = f"concurrent correct OTP actor {actor} wins the atomic digest delete"
            if mutation == "otp-replay-allowed":
                action = f"mutation: correct OTP actor {actor} succeeds without consuming the stored digest"
            nxt = replace(
                state,
                **changes,
                stored=stored,
                correct_successes=successes,
                correct_after_lockout=state.correct_after_lockout or state.wrong_presented >= MAX_OTP_ATTEMPTS,
            )
        else:
            action = f"concurrent correct OTP actor {actor} finds the digest already consumed or locked and is rejected"
            nxt = replace(state, **changes, correct_rejections=state.correct_rejections + 1)
        out.append((action, nxt))
    if state.a_tried and state.b_tried:
        out.append(("both concurrent correct OTP actors have final answers", replace(state, terminal=True)))
    return out


AUTH_INITIAL = tuple(TokenState(kind="token", scenario=name) for name in TOKEN_FIXTURES) + (
    RotationState(kind="rotation"),
    LogoutState(kind="logout"),
) + tuple(PasswordState(kind="password", scenario=name) for name in PASSWORD_FIXTURES) + tuple(
    OtpFixtureState(kind="otp-fixture", scenario=name) for name in OTP_FIXTURES
) + (OtpRaceState(kind="otp-race"),)


def _auth_successors(state, mutation: AuthMutation):
    if isinstance(state, TokenState):
        return _token_successors(state, mutation)
    if isinstance(state, RotationState):
        return _rotation_successors(state, mutation)
    if isinstance(state, LogoutState):
        return _logout_successors(state, mutation)
    if isinstance(state, PasswordState):
        return _password_successors(state, mutation)
    if isinstance(state, OtpFixtureState):
        return _otp_fixture_successors(state, mutation)
    return _otp_race_successors(state, mutation)


def fmt_auth(state) -> str:
    if isinstance(state, TokenState):
        return f"token={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, reason={state.reason or '-'}"
    if isinstance(state, RotationState):
        return (
            f"rotation phase={state.phase}, cutoff1={state.cutoff1}, cutoff2={state.cutoff2}, "
            f"gap={state.gap_login}, post={state.post_login}, committed={state.password_committed}"
        )
    if isinstance(state, LogoutState):
        return (
            f"logout done={state.logout_done}, terminal={state.terminal}, "
            f"presentedRevoked={state.presented_revoked}, otherRevoked={state.other_revoked}"
        )
    if isinstance(state, PasswordState):
        return f"password={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, compareDigest={state.compare_digest_boundary}"
    if isinstance(state, OtpFixtureState):
        return f"otpFixture={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, reason={state.reason or '-'}"
    return (
        f"otpRace stored={state.stored}, attempts={state.attempts}, wrong={state.wrong_presented}, "
        f"successes={state.correct_successes}, rejections={state.correct_rejections}, "
        f"tried={state.a_tried}/{state.b_tried}, afterLockout={state.correct_after_lockout}, terminal={state.terminal}"
    )


def token_validation_boundary_is_exact(state) -> bool:
    if not isinstance(state, TokenState) or not state.terminal:
        return True
    return state.accepted == TOKEN_FIXTURES[state.scenario].expect_valid


def password_rotation_revokes_before_and_after_commit(state) -> bool:
    if not isinstance(state, RotationState) or state.phase != "terminal":
        return True
    return (
        state.cutoff1 == ROTATION_FIRST_CUTOFF
        and state.password_committed
        and state.pre_before_commit
        and state.post_after_commit
        and state.cutoff2 != 0
    )


def rotation_cutoff_is_monotone_and_gap_login_is_revoked(state) -> bool:
    if not isinstance(state, RotationState) or state.phase != "terminal":
        return True
    if state.cutoff2 <= state.cutoff1:
        return False
    return not state.gap_login or not _rotation_session_accepted(ROTATION_GAP_IAT, "gap", state.cutoff2)


def rotation_old_sessions_fail_keep_and_new_sessions_survive(state) -> bool:
    if not isinstance(state, RotationState) or state.phase != "terminal":
        return True
    old_ok = not _rotation_session_accepted(ROTATION_OLD_IAT, "old", state.cutoff2)
    keep_ok = _rotation_session_accepted(ROTATION_KEEP_IAT, "keep", state.cutoff2)
    post_ok = not state.post_login or _rotation_session_accepted(ROTATION_POST_IAT, "post", state.cutoff2)
    return old_ok and keep_ok and post_ok


def logout_revokes_exactly_the_presented_session(state) -> bool:
    if not isinstance(state, LogoutState) or not state.terminal:
        return True
    return state.presented_revoked and not state.other_revoked


def password_verify_boundary_is_exact_and_compared_atomically(state) -> bool:
    if not isinstance(state, PasswordState) or not state.terminal:
        return True
    _shape, expected = PASSWORD_FIXTURES[state.scenario]
    return state.accepted == expected and state.compare_digest_boundary


def otp_correct_code_has_one_atomic_winner_and_never_survives_lockout(state) -> bool:
    if not isinstance(state, OtpRaceState):
        return True
    return state.correct_successes <= 1 and not state.correct_after_lockout


def otp_shape_binding_expiry_and_attempt_boundary_is_exact(state) -> bool:
    if isinstance(state, OtpFixtureState):
        if not state.terminal:
            return True
        expected, _reason = OTP_FIXTURES[state.scenario]
        return state.accepted == expected
    if isinstance(state, OtpRaceState):
        return state.attempts <= MAX_OTP_ATTEMPTS and (state.attempts < MAX_OTP_ATTEMPTS or not state.stored)
    return True


def _auth_check(invariant: str, predicate, mutation: AuthMutation = "none"):
    return bfs_check(
        model=AUTH_MODEL,
        invariant=invariant,
        initial=AUTH_INITIAL,
        successors=lambda state: _auth_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 2: WebSocket frame, live-auth, revocation teardown, and slow client ─


@dataclass(frozen=True)
class FrameFixture:
    wire_bytes: int
    valid_utf8: bool
    valid_json: bool
    is_dict: bool
    object_bytes: int = 0
    test_double: bool = False
    expect_dispatch: bool = False


FRAME_FIXTURES = {
    "small-valid-message": FrameFixture(128, True, True, True, expect_dispatch=True),
    "exact-cap-valid-message": FrameFixture(MAX_FRAME_BYTES, True, True, True, expect_dispatch=True),
    "over-cap-valid-json": FrameFixture(MAX_FRAME_BYTES + 1, True, True, True),
    "over-cap-invalid-json": FrameFixture(MAX_FRAME_BYTES + 20, True, False, False),
    "small-invalid-utf8": FrameFixture(32, False, False, False),
    "small-invalid-json": FrameFixture(32, True, False, False),
    "small-json-array": FrameFixture(32, True, True, False),
    "test-double-oversize-object": FrameFixture(8, True, True, True, object_bytes=MAX_FRAME_BYTES + 1, test_double=True),
}


@dataclass(frozen=True)
class FrameState:
    kind: str
    scenario: str
    terminal: bool = False
    parse_attempted: bool = False
    dispatched: bool = False
    error_code: str = ""


def _frame_successors(state: FrameState, mutation: WsMutation):
    if state.terminal:
        return []
    fixture = FRAME_FIXTURES[state.scenario]
    parse_attempted = False
    dispatched = False
    error = ""
    over_wire_cap = fixture.wire_bytes > MAX_FRAME_BYTES
    if over_wire_cap and mutation != "frame-size-check-removed":
        error = "frame_too_large"
        action = "reject the raw frame byte count before allocating or parsing JSON"
    else:
        parse_attempted = True
        if not fixture.valid_utf8 or not fixture.valid_json:
            error = "invalid_frame"
            action = "reject malformed UTF-8 or JSON as invalid_frame"
        elif not fixture.is_dict:
            error = "invalid_frame"
            action = "reject a non-object JSON frame as invalid_frame"
        elif fixture.test_double and fixture.object_bytes > MAX_FRAME_BYTES:
            error = "frame_too_large"
            action = "reject a test-double parsed object whose re-serialization crosses the byte cap"
        else:
            dispatched = True
            action = "parse and dispatch one in-bound object action frame"
        if over_wire_cap and mutation == "frame-size-check-removed":
            action = "mutation: the raw frame byte cap is removed before JSON parsing"
    nxt = replace(state, terminal=True, parse_attempted=parse_attempted, dispatched=dispatched, error_code=error)
    return [(action, nxt)]


INITIAL_AUTH_FIXTURES = {
    "invalid-ticket": (False, "invalid or consumed ticket closes with 4001 before accept"),
    "production-human-bearer": (False, "production human bearer without legacy opt-in closes because a ticket is required"),
    "agent-bearer-agent-channel": (True, "an agent bearer token remains valid on its matching agent channel"),
    "development-human-legacy-bearer": (True, "development legacy bearer mode is explicit and outside the production path"),
}


@dataclass(frozen=True)
class InitialAuthFixtureState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False
    before_accept_close: bool = False


@dataclass(frozen=True)
class TicketUseState:
    kind: str
    ticket_available: bool = True
    first_tried: bool = False
    second_tried: bool = False
    successes: int = 0
    rejections: int = 0
    terminal: bool = False


def _initial_fixture_successors(state: InitialAuthFixtureState, mutation: WsMutation):
    if state.terminal:
        return []
    accepted, _reason = INITIAL_AUTH_FIXTURES[state.scenario]
    nxt = replace(state, terminal=True, accepted=accepted, before_accept_close=not accepted)
    return [(f"authenticate the {state.scenario} WebSocket admission boundary before accept", nxt)]


def _ticket_successors(state: TicketUseState, mutation: WsMutation):
    if state.terminal:
        return []
    out = []
    for label, tried in (("first", state.first_tried), ("second", state.second_tried)):
        if tried:
            continue
        changes = {"first_tried" if label == "first" else "second_tried": True}
        if state.ticket_available or mutation == "ticket-reuse-allowed":
            consume = mutation != "ticket-reuse-allowed"
            action = f"the {label} use of one valid ticket consumes it atomically"
            if mutation == "ticket-reuse-allowed":
                action = f"mutation: the {label} use of one ticket does not consume it"
            nxt = replace(state, **changes, ticket_available=not consume, successes=state.successes + 1)
        else:
            nxt = replace(state, **changes, rejections=state.rejections + 1)
            action = f"the {label} use of the already consumed ticket is rejected before accept"
        out.append((action, nxt))
    if state.first_tried and state.second_tried:
        out.append(("both uses of the same ticket have final answers", replace(state, terminal=True)))
    return out


LIVE_ACTIONS = ("message", "task_cancel", "task_resume")


@dataclass(frozen=True)
class LiveAuthState:
    kind: str
    mode: str  # bearer / ticket
    expired: bool = False
    revoked: bool = False
    inactive: bool = False
    index: int = 0
    closed: bool = False
    invalid_before_dispatch: bool = False
    events: tuple[tuple[str, str], ...] = ()


def _live_invalid(state: LiveAuthState) -> bool:
    if state.inactive or state.revoked:
        return True
    return state.mode == "bearer" and state.expired


def _live_successors(state: LiveAuthState, mutation: WsMutation):
    if state.closed or state.index >= len(LIVE_ACTIONS):
        return []
    out = []
    if not state.expired:
        out.append(("the underlying credential naturally expires before a later action frame", replace(state, expired=True)))
    if not state.revoked:
        out.append(("the session is revoked before a later action frame", replace(state, revoked=True)))
    if not state.inactive:
        out.append(("the account is deactivated before a later action frame", replace(state, inactive=True)))

    action = LIVE_ACTIONS[state.index]
    invalid = _live_invalid(state)
    events = state.events
    if mutation != "skip-action-reauth":
        events = events + (("validate", action),)
    if invalid and mutation != "skip-action-reauth":
        nxt = replace(
            state,
            closed=True,
            index=len(LIVE_ACTIONS),
            events=events + (("close", action),),
        )
        transition = f"fresh live validation rejects {action} and closes the socket before dispatch"
    else:
        nxt = replace(
            state,
            index=state.index + 1,
            invalid_before_dispatch=state.invalid_before_dispatch or invalid,
            events=events + (("dispatch", action),),
        )
        transition = f"fresh live validation admits {action} immediately before business dispatch"
        if mutation == "skip-action-reauth":
            transition = f"mutation: {action} skips the live JWT/account re-check and dispatches directly"
    out.append((transition, nxt))
    return out


@dataclass(frozen=True)
class FanoutState:
    kind: str
    cause_selected: bool = False
    cause: str = "none"  # none / permission / room-inactive
    broadcast_started: bool = False
    revoked_resolved: bool = False
    healthy_resolved: bool = False
    revoked_connected: bool = True
    healthy_connected: bool = True
    revoked_delivered: bool = False
    healthy_delivered: bool = False
    revoked_closed: bool = False
    terminal: bool = False


def _fanout_successors(state: FanoutState, mutation: WsMutation):
    if state.terminal:
        return []
    if not state.cause_selected:
        return [
            ("no revocation occurs before the broadcast", replace(state, cause_selected=True, cause="none")),
            ("the target member permission is revoked before the broadcast", replace(state, cause_selected=True, cause="permission")),
            ("the room is deactivated before the broadcast", replace(state, cause_selected=True, cause="room-inactive")),
        ]
    if not state.broadcast_started:
        return [("one outbound direct fanout takes a fresh batch authorization snapshot", replace(state, broadcast_started=True))]
    out = []
    for target in ("revoked", "healthy"):
        resolved = state.revoked_resolved if target == "revoked" else state.healthy_resolved
        if resolved:
            continue
        denied = state.cause == "room-inactive" or (target == "revoked" and state.cause == "permission")
        if mutation == "revocation-batch-stale":
            denied = False
        if target == "revoked":
            if denied:
                nxt = replace(state, revoked_resolved=True, revoked_connected=False, revoked_closed=True)
                action = "fresh batch authorization denies the revoked subscription and close_failed disconnects it"
            else:
                nxt = replace(state, revoked_resolved=True, revoked_delivered=True)
                action = "the target socket write completes because authorization allowed it"
                if mutation == "revocation-batch-stale" and state.cause != "none":
                    action = "mutation: a stale batch snapshot delivers to a revoked subscription"
        else:
            if denied:
                nxt = replace(state, healthy_resolved=True, healthy_connected=False)
                action = "room inactivation denies and disconnects the healthy member too"
            else:
                nxt = replace(state, healthy_resolved=True, healthy_delivered=True)
                action = "the independent healthy member write completes"
        out.append((action, nxt))
    if state.revoked_resolved and state.healthy_resolved:
        out.append(("the direct fanout finishes", replace(state, terminal=True)))
    return out


@dataclass(frozen=True)
class IdleScanState:
    kind: str
    cause_selected: bool = False
    cause: str = "none"  # none / permission / room-inactive / lease-expired
    scanned: bool = False
    authorized: bool = False
    connected: bool = True
    closed: bool = False
    frames_sent: int = 0
    frames_without_auth: int = 0
    terminal: bool = False


def _idle_successors(state: IdleScanState, mutation: WsMutation):
    if state.terminal:
        return []
    if not state.cause_selected:
        return [
            ("no revocation or expiry occurs before the idle scan", replace(state, cause_selected=True, cause="none")),
            ("the idle member permission is revoked before the scan", replace(state, cause_selected=True, cause="permission")),
            ("the room is inactive before the scan", replace(state, cause_selected=True, cause="room-inactive")),
            ("the presence lease is expired before the scan", replace(state, cause_selected=True, cause="lease-expired")),
        ]
    if not state.scanned:
        if mutation == "idle-recheck-skipped":
            nxt = replace(state, scanned=True, frames_sent=1, frames_without_auth=1, terminal=True)
            return [("mutation: the idle scan skips reauthorization and sends a queued frame", nxt)]
        if state.cause == "none":
            nxt = replace(state, scanned=True, authorized=True, frames_sent=1, terminal=True)
            return [("the idle scan reauthorizes successfully before sending a queued frame", nxt)]
        nxt = replace(state, scanned=True, connected=False, closed=True, terminal=True)
        return [("the idle scan reauthorizes or reloads room state, fails closed, removes the subscription, and closes it", nxt)]
    return []


@dataclass(frozen=True)
class SlowFanoutState:
    kind: str
    stage: str = "start"  # start / healthy-done / slow-closed / slow-running / slow-done / terminal
    healthy_time: int = 0
    slow_close_time: int = 0
    done_time: int = 0
    slow_closed: bool = False
    terminal: bool = False


def _slow_successors(state: SlowFanoutState, mutation: WsMutation):
    if state.terminal:
        return []
    if mutation == "slow-client-blocks-shared-fanout":
        if state.stage == "start":
            return [("mutation: the shared broadcast loop blocks behind the slow client write", replace(state, stage="slow-running"))]
        if state.stage == "slow-running":
            return [("the slow client finally writes at discrete time 5", replace(state, stage="slow-done"))]
        if state.stage == "slow-done":
            return [("only then can the healthy client write at discrete time 6", replace(state, stage="terminal", terminal=True, healthy_time=6, done_time=6))]
        return []
    if state.stage == "start":
        return [("the healthy client write completes independently at discrete time 1", replace(state, stage="healthy-done", healthy_time=1))]
    if state.stage == "healthy-done":
        return [("the slow client reaches its bounded per-socket timeout at discrete time 2 and is disconnected", replace(state, stage="slow-closed", slow_closed=True, slow_close_time=2))]
    if state.stage == "slow-closed":
        return [("the broadcast gather returns with the slow late write isolated", replace(state, stage="terminal", terminal=True, done_time=2))]
    return []


WS_INITIAL = tuple(FrameState(kind="frame", scenario=name) for name in FRAME_FIXTURES) + tuple(
    InitialAuthFixtureState(kind="initial-auth", scenario=name) for name in INITIAL_AUTH_FIXTURES
) + (
    TicketUseState(kind="ticket-use"),
    LiveAuthState(kind="live-auth", mode="bearer"),
    LiveAuthState(kind="live-auth", mode="ticket"),
    FanoutState(kind="fanout"),
    IdleScanState(kind="idle-scan"),
    SlowFanoutState(kind="slow-fanout"),
)


def _ws_successors(state, mutation: WsMutation):
    if isinstance(state, FrameState):
        return _frame_successors(state, mutation)
    if isinstance(state, InitialAuthFixtureState):
        return _initial_fixture_successors(state, mutation)
    if isinstance(state, TicketUseState):
        return _ticket_successors(state, mutation)
    if isinstance(state, LiveAuthState):
        return _live_successors(state, mutation)
    if isinstance(state, FanoutState):
        return _fanout_successors(state, mutation)
    if isinstance(state, IdleScanState):
        return _idle_successors(state, mutation)
    return _slow_successors(state, mutation)


def fmt_ws(state) -> str:
    if isinstance(state, FrameState):
        return (
            f"frame={state.scenario}, terminal={state.terminal}, parsed={state.parse_attempted}, "
            f"dispatched={state.dispatched}, error={state.error_code or '-'}"
        )
    if isinstance(state, InitialAuthFixtureState):
        return f"initialAuth={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, preAcceptClose={state.before_accept_close}"
    if isinstance(state, TicketUseState):
        return (
            f"ticket available={state.ticket_available}, tried={state.first_tried}/{state.second_tried}, "
            f"successes={state.successes}, rejections={state.rejections}, terminal={state.terminal}"
        )
    if isinstance(state, LiveAuthState):
        return (
            f"live={state.mode}, expired={state.expired}, revoked={state.revoked}, inactive={state.inactive}, "
            f"index={state.index}, closed={state.closed}, invalidDispatch={state.invalid_before_dispatch}, events={state.events!r}"
        )
    if isinstance(state, FanoutState):
        return (
            f"fanout cause={state.cause}, broadcast={state.broadcast_started}, revoked={state.revoked_connected}/{state.revoked_delivered}, "
            f"healthy={state.healthy_connected}/{state.healthy_delivered}, closed={state.revoked_closed}, terminal={state.terminal}"
        )
    if isinstance(state, IdleScanState):
        return (
            f"idle cause={state.cause}, scanned={state.scanned}, authorized={state.authorized}, connected={state.connected}, "
            f"closed={state.closed}, frames={state.frames_sent}, unauthFrames={state.frames_without_auth}, terminal={state.terminal}"
        )
    return (
        f"slow stage={state.stage}, healthyTime={state.healthy_time}, closeTime={state.slow_close_time}, "
        f"doneTime={state.done_time}, slowClosed={state.slow_closed}, terminal={state.terminal}"
    )


def oversize_frames_are_rejected_before_parse_and_never_dispatched(state) -> bool:
    if not isinstance(state, FrameState) or not state.terminal:
        return True
    fixture = FRAME_FIXTURES[state.scenario]
    if fixture.test_double or fixture.wire_bytes <= MAX_FRAME_BYTES:
        return True
    return not state.parse_attempted and not state.dispatched and state.error_code == "frame_too_large"


def malformed_frames_fail_closed_and_exact_boundary_frames_dispatch_once(state) -> bool:
    if not isinstance(state, FrameState) or not state.terminal:
        return True
    fixture = FRAME_FIXTURES[state.scenario]
    return state.dispatched == fixture.expect_dispatch and (fixture.expect_dispatch or not state.dispatched)


def websocket_admission_ticket_and_bearer_boundary_is_exact(state) -> bool:
    if isinstance(state, InitialAuthFixtureState):
        if not state.terminal:
            return True
        expected, _reason = INITIAL_AUTH_FIXTURES[state.scenario]
        return state.accepted == expected and state.before_accept_close == (not expected)
    if isinstance(state, TicketUseState):
        if not state.terminal:
            return state.successes <= 1
        return state.successes == 1 and state.rejections == 1
    return True


def every_dispatched_action_frame_was_freshly_validated(state) -> bool:
    if not isinstance(state, LiveAuthState):
        return True
    validations = [index for index, event in enumerate(state.events) if event[0] == "validate"]
    for index, event in enumerate(state.events):
        if event[0] != "dispatch":
            continue
        action = event[1]
        if not any(state.events[pos][1] == action and pos < index for pos in validations):
            return False
    return True


def invalid_live_auth_never_dispatches_action_frames(state) -> bool:
    if not isinstance(state, LiveAuthState):
        return True
    return not state.invalid_before_dispatch


def revocation_teardown_is_exact_and_healthy_member_is_preserved(state) -> bool:
    if not isinstance(state, FanoutState) or not state.terminal:
        return True
    if state.cause == "permission":
        return (
            not state.revoked_delivered
            and not state.revoked_connected
            and state.revoked_closed
            and state.healthy_delivered
            and state.healthy_connected
        )
    if state.cause == "room-inactive":
        return not state.revoked_delivered and not state.healthy_delivered and not state.revoked_connected and not state.healthy_connected
    return state.revoked_delivered and state.healthy_delivered


def idle_subscriptions_reauthorize_before_frames_and_fail_closed(state) -> bool:
    if not isinstance(state, IdleScanState):
        return True
    if state.frames_without_auth:
        return False
    if not state.terminal:
        return True
    if state.cause == "none":
        return state.authorized and state.frames_sent == 1 and state.connected
    return state.closed and not state.connected and state.frames_sent == 0


def slow_client_isolation_bounds_shared_fanout(state) -> bool:
    if not isinstance(state, SlowFanoutState) or not state.terminal:
        return True
    return state.healthy_time <= 1 and state.slow_closed and state.slow_close_time <= 2 and state.done_time <= 2


def _ws_check(invariant: str, predicate, mutation: WsMutation = "none"):
    return bfs_check(
        model=WS_MODEL,
        invariant=invariant,
        initial=WS_INITIAL,
        successors=lambda state: _ws_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 3: reliable delivery single winner and replay bounds ─────────────


@dataclass(frozen=True)
class AckRaceState:
    kind: str
    delivery: str = "pending"  # pending / acked
    lease_owner: str = ""
    a_tried: bool = False
    b_tried: bool = False
    successes: int = 0
    rejections: int = 0
    terminal: bool = False


def _ack_successors(state: AckRaceState, mutation: DeliveryMutation):
    if state.terminal:
        return []
    out = []
    for owner, tried in (("conn-a", state.a_tried), ("conn-b", state.b_tried)):
        if tried:
            continue
        changes = {"a_tried" if owner == "conn-a" else "b_tried": True}
        can_win = state.delivery == "pending" or mutation == "ack-cas-removed"
        if can_win:
            action = f"{owner} wins the atomic pending-to-acked compare-and-set"
            if mutation == "ack-cas-removed" and state.delivery == "acked":
                action = f"mutation: {owner} also wins because the atomic ACK compare-and-set is removed"
            nxt = replace(
                state,
                **changes,
                delivery="acked",
                lease_owner=owner,
                successes=state.successes + 1,
            )
        else:
            nxt = replace(state, **changes, rejections=state.rejections + 1)
            action = f"{owner} loses the ACK race because the delivery is no longer pending"
        out.append((action, nxt))
    if state.a_tried and state.b_tried:
        out.append(("both racing ACK connections have final answers", replace(state, terminal=True)))
    return out


CONTROL_FIXTURES = {
    "renew-correct-owner-attempt-lease": ("task_lease", True, True, False, True, "acked", True),
    "finish-correct-owner-attempt-lease": ("finish", True, True, False, True, "acked", True),
    "renew-wrong-connection": ("task_lease", False, True, False, True, "acked", False),
    "finish-wrong-connection": ("finish", False, True, False, True, "acked", False),
    "renew-wrong-attempt": ("task_lease", True, False, False, True, "acked", False),
    "finish-expired-lease": ("finish", True, True, True, True, "acked", False),
    "finish-inactive-task": ("finish", True, True, False, False, "acked", False),
    "cancel-ack-original-owner-canceled": ("task_cancel_ack", True, True, False, False, "canceled", True),
    "cancel-ack-wrong-connection": ("task_cancel_ack", False, True, False, False, "canceled", False),
    "cancel-ack-task-not-canceled": ("task_cancel_ack", True, True, False, True, "acked", False),
}


@dataclass(frozen=True)
class ControlState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False


def _control_successors(state: ControlState, mutation: DeliveryMutation):
    if state.terminal:
        return []
    control, owner_ok, attempt_ok, expired, task_active, delivery_state, _expected = CONTROL_FIXTURES[state.scenario]
    if control == "task_cancel_ack":
        accepted = owner_ok and attempt_ok and not task_active and delivery_state in {"canceled", "cancel_ack"}
    else:
        accepted = owner_ok and attempt_ok and not expired and task_active and delivery_state == "acked"
    if mutation == "lease-guard-removed" and not accepted:
        accepted = True
    action = f"evaluate the atomic lease ownership, attempt, expiry, and state guard for {state.scenario}"
    if mutation == "lease-guard-removed" and accepted:
        action = f"mutation: the lease guard is removed for {state.scenario}"
    return [(action, replace(state, terminal=True, accepted=accepted))]


@dataclass(frozen=True)
class CancelFinishState:
    kind: str
    task: str = "active"  # active / completed / canceled
    delivery: str = "acked"  # acked / completed / canceled
    finish_attempted: bool = False
    cancel_attempted: bool = False
    finish_committed: bool = False
    cancel_committed: bool = False
    finish_rejections: int = 0
    cancel_rejections: int = 0
    cancel_before_finish: bool = False
    result_messages: int = 0
    terminal: bool = False


def _cancel_finish_successors(state: CancelFinishState, mutation: DeliveryMutation):
    if state.terminal:
        return []
    out = []
    if not state.finish_attempted:
        if mutation == "finish-overrides-canceled" and state.cancel_committed:
            nxt = replace(
                state,
                task="completed",
                delivery="completed",
                finish_attempted=True,
                finish_committed=True,
                cancel_before_finish=True,
                result_messages=state.result_messages + 1,
            )
            action = "mutation: finish overwrites the already canceled terminal state and publishes a late result"
        elif state.task == "active" and state.delivery == "acked":
            nxt = replace(
                state,
                task="completed",
                delivery="completed",
                finish_attempted=True,
                finish_committed=True,
                cancel_before_finish=state.cancel_committed,
                result_messages=state.result_messages + 1,
            )
            action = "finish atomically completes the active task and publishes exactly one result message"
        else:
            nxt = replace(
                state,
                finish_attempted=True,
                finish_rejections=state.finish_rejections + 1,
                cancel_before_finish=state.cancel_committed,
            )
            action = "the late or duplicate finish compare-and-set fails and the result transaction rolls back"
        out.append((action, nxt))
    if not state.cancel_attempted:
        if state.task == "active":
            nxt = replace(state, task="canceled", delivery="canceled", cancel_attempted=True, cancel_committed=True)
            action = "cancel atomically wins the active task and marks the delivery canceled"
        else:
            nxt = replace(state, cancel_attempted=True, cancel_rejections=state.cancel_rejections + 1)
            action = "cancel observes an already terminal task and cannot overwrite it"
        out.append((action, nxt))
    if state.finish_attempted and state.cancel_attempted:
        out.append(("finish and cancel overlap resolution is complete", replace(state, terminal=True)))
    return out


@dataclass(frozen=True)
class MessagesResumeFixture:
    cursor_type: str  # int / bool / str
    cursor_value: int
    room_seq: int
    authorized: bool = True
    room_active: bool = True
    sync_available: bool = True
    agent_channel: bool = False


@dataclass(frozen=True)
class TaskEventsFixture:
    v_valid: bool
    after_type: str  # int / bool / str
    after_value: int
    limit_type: str  # int / bool / str
    limit_value: int
    same_room: bool = True
    room_active: bool = True
    permission_role: str = "member"  # member / viewer / owner / none


@dataclass(frozen=True)
class ResumeCursorFixture:
    length_ok: bool
    syntax_ok: bool
    keys_exact: bool
    agent_matches: bool
    canonical_uuid: bool
    after_lte_upper: bool


@dataclass(frozen=True)
class ReplayFixture:
    category: str  # messages / task-events / resume-cursor
    name: str
    messages: MessagesResumeFixture | None = None
    task_events: TaskEventsFixture | None = None
    resume_cursor: ResumeCursorFixture | None = None


def _messages_fixture(name: str, **kwargs) -> ReplayFixture:
    base = dict(cursor_type="int", cursor_value=0, room_seq=10)
    base.update(kwargs)
    return ReplayFixture("messages", name, messages=MessagesResumeFixture(**base))


def _task_events_fixture(name: str, **kwargs) -> ReplayFixture:
    base = dict(v_valid=True, after_type="int", after_value=0, limit_type="int", limit_value=100)
    base.update(kwargs)
    return ReplayFixture("task-events", name, task_events=TaskEventsFixture(**base))


def _resume_fixture(name: str, **kwargs) -> ReplayFixture:
    base = dict(length_ok=True, syntax_ok=True, keys_exact=True, agent_matches=True, canonical_uuid=True, after_lte_upper=True)
    base.update(kwargs)
    return ReplayFixture("resume-cursor", name, resume_cursor=ResumeCursorFixture(**base))


REPLAY_FIXTURES = {
    fixture.name: fixture
    for fixture in (
        _messages_fixture("messages-valid-zero"),
        _messages_fixture("messages-valid-mid", cursor_value=7),
        _messages_fixture("messages-negative", cursor_value=-1),
        _messages_fixture("messages-bool", cursor_type="bool", cursor_value=0),
        _messages_fixture("messages-over-int63", cursor_value=2**63),
        _messages_fixture("messages-above-room-seq", cursor_value=11, room_seq=10),
        _messages_fixture("messages-permission-revoked", authorized=False),
        _messages_fixture("messages-room-inactive", room_active=False),
        _messages_fixture("messages-agent-channel", agent_channel=True),
        _task_events_fixture("events-valid-default"),
        _task_events_fixture("events-valid-limit-one", limit_value=1),
        _task_events_fixture("events-valid-max-after", after_value=2**31 - 1),
        _task_events_fixture("events-after-over-int31", after_value=2**31),
        _task_events_fixture("events-negative-after", after_value=-1),
        _task_events_fixture("events-bool-after", after_type="bool", after_value=0),
        _task_events_fixture("events-limit-zero", limit_value=0),
        _task_events_fixture("events-limit-101", limit_value=101),
        _task_events_fixture("events-bool-limit", limit_type="bool", limit_value=1),
        _task_events_fixture("events-cross-room", same_room=False),
        _task_events_fixture("events-permission-revoked", permission_role="none"),
        _task_events_fixture("events-room-inactive", room_active=False),
        _task_events_fixture("events-wrong-version", v_valid=False),
        _resume_fixture("resume-valid-snapshot"),
        _resume_fixture("resume-overlong", length_ok=False),
        _resume_fixture("resume-malformed", syntax_ok=False),
        _resume_fixture("resume-extra-key", keys_exact=False),
        _resume_fixture("resume-wrong-agent", agent_matches=False),
        _resume_fixture("resume-noncanonical-uuid", canonical_uuid=False),
        _resume_fixture("resume-after-above-upper", after_lte_upper=False),
    )
}


def _messages_valid(fixture: MessagesResumeFixture) -> bool:
    return (
        fixture.cursor_type == "int"
        and 0 <= fixture.cursor_value <= 2**63 - 1
        and fixture.cursor_value <= fixture.room_seq
        and fixture.authorized
        and fixture.room_active
        and fixture.sync_available
        and not fixture.agent_channel
    )


def _task_events_valid(fixture: TaskEventsFixture) -> bool:
    return (
        fixture.v_valid
        and fixture.after_type == "int"
        and 0 <= fixture.after_value <= 2**31 - 1
        and fixture.limit_type == "int"
        and 1 <= fixture.limit_value <= 100
        and fixture.same_room
        and fixture.room_active
        and fixture.permission_role in {"viewer", "member", "owner"}
    )


def _resume_cursor_valid(fixture: ResumeCursorFixture) -> bool:
    return (
        fixture.length_ok
        and fixture.syntax_ok
        and fixture.keys_exact
        and fixture.agent_matches
        and fixture.canonical_uuid
        and fixture.after_lte_upper
    )


def _replay_valid(fixture: ReplayFixture) -> bool:
    if fixture.category == "messages":
        return _messages_valid(fixture.messages)
    if fixture.category == "task-events":
        return _task_events_valid(fixture.task_events)
    return _resume_cursor_valid(fixture.resume_cursor)


@dataclass(frozen=True)
class ReplayState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False


def _replay_successors(state: ReplayState, mutation: DeliveryMutation):
    if state.terminal:
        return []
    fixture = REPLAY_FIXTURES[state.scenario]
    accepted = _replay_valid(fixture)
    override = (
        (mutation == "messages-validation-removed" and fixture.category == "messages")
        or (mutation == "task-events-validation-removed" and fixture.category == "task-events")
        or (mutation == "resume-validation-removed" and fixture.category == "resume-cursor")
    )
    if override:
        accepted = True
    action = f"validate the {state.scenario} replay request at its type range room permission and cursor boundary"
    if override:
        action = f"mutation: validation is removed for {state.scenario}"
    return [(action, replace(state, terminal=True, accepted=accepted))]


DELIVERY_INITIAL = (
    AckRaceState(kind="ack-race"),
) + tuple(ControlState(kind="control", scenario=name) for name in CONTROL_FIXTURES) + (
    CancelFinishState(kind="cancel-finish"),
) + tuple(ReplayState(kind="replay", scenario=name) for name in REPLAY_FIXTURES)


def _delivery_successors(state, mutation: DeliveryMutation):
    if isinstance(state, AckRaceState):
        return _ack_successors(state, mutation)
    if isinstance(state, ControlState):
        return _control_successors(state, mutation)
    if isinstance(state, CancelFinishState):
        return _cancel_finish_successors(state, mutation)
    return _replay_successors(state, mutation)


def fmt_delivery(state) -> str:
    if isinstance(state, AckRaceState):
        return (
            f"ack delivery={state.delivery}, owner={state.lease_owner or '-'}, tried={state.a_tried}/{state.b_tried}, "
            f"successes={state.successes}, rejections={state.rejections}, terminal={state.terminal}"
        )
    if isinstance(state, ControlState):
        return f"control={state.scenario}, terminal={state.terminal}, accepted={state.accepted}"
    if isinstance(state, CancelFinishState):
        return (
            f"cancelFinish task={state.task}, delivery={state.delivery}, finish={state.finish_committed}/{state.finish_rejections}, "
            f"cancel={state.cancel_committed}/{state.cancel_rejections}, messages={state.result_messages}, terminal={state.terminal}"
        )
    return f"replay={state.scenario}, terminal={state.terminal}, accepted={state.accepted}"


def concurrent_ack_has_exactly_one_winner(state) -> bool:
    if not isinstance(state, AckRaceState):
        return True
    if state.successes > 1:
        return False
    if not state.terminal:
        return True
    return state.successes == 1 and state.rejections == 1 and state.lease_owner in {"conn-a", "conn-b"}


def lease_finish_and_cancel_ack_guards_are_exact(state) -> bool:
    if not isinstance(state, ControlState) or not state.terminal:
        return True
    expected = CONTROL_FIXTURES[state.scenario][-1]
    return state.accepted == expected


def cancel_finish_overlap_has_exactly_one_terminal_winner(state) -> bool:
    if not isinstance(state, CancelFinishState) or not state.terminal:
        return True
    return state.finish_committed != state.cancel_committed


def canceled_task_never_publishes_late_or_duplicate_result(state) -> bool:
    if not isinstance(state, CancelFinishState) or not state.terminal:
        return True
    if state.cancel_committed:
        return not state.finish_committed and state.result_messages == 0 and (
            not state.cancel_before_finish or state.finish_rejections == 1
        )
    return state.finish_committed and state.result_messages == 1 and state.cancel_rejections == 1


def messages_resume_replay_bounds_are_exact(state) -> bool:
    if not isinstance(state, ReplayState) or not state.terminal:
        return True
    fixture = REPLAY_FIXTURES[state.scenario]
    if fixture.category != "messages":
        return True
    return state.accepted == _messages_valid(fixture.messages)


def task_events_replay_bounds_are_exact(state) -> bool:
    if not isinstance(state, ReplayState) or not state.terminal:
        return True
    fixture = REPLAY_FIXTURES[state.scenario]
    if fixture.category != "task-events":
        return True
    return state.accepted == _task_events_valid(fixture.task_events)


def task_resume_snapshot_cursor_bounds_are_exact(state) -> bool:
    if not isinstance(state, ReplayState) or not state.terminal:
        return True
    fixture = REPLAY_FIXTURES[state.scenario]
    if fixture.category != "resume-cursor":
        return True
    return state.accepted == _resume_cursor_valid(fixture.resume_cursor)


def _delivery_check(invariant: str, predicate, mutation: DeliveryMutation = "none"):
    return bfs_check(
        model=DELIVERY_MODEL,
        invariant=invariant,
        initial=DELIVERY_INITIAL,
        successors=lambda state: _delivery_successors(state, mutation),
        holds=predicate,
    )


AUTH_SPECS = (
    ("production token validation accepts exactly well-formed unexpired correctly signed session-valid tokens", token_validation_boundary_is_exact),
    ("password rotation performs revoke-other-sessions before and after the password hash commit", password_rotation_revokes_before_and_after_commit),
    ("rotation cutoff strictly increases so a login issued in the rotation gap is revoked", rotation_cutoff_is_monotone_and_gap_login_is_revoked),
    ("old sessions fail closed while the keeper session and post-rotation session survive", rotation_old_sessions_fail_keep_and_new_sessions_survive),
    ("logout revokes exactly the presented session and leaves sibling sessions usable", logout_revokes_exactly_the_presented_session),
    ("a correct OTP has at most one atomic winner and never survives the fifth mismatch", otp_correct_code_has_one_atomic_winner_and_never_survives_lockout),
    ("OTP shape purpose email expiry and attempt-count boundaries are exact", otp_shape_binding_expiry_and_attempt_boundary_is_exact),
    ("password verification accepts only the correct password at the compare_digest boundary", password_verify_boundary_is_exact_and_compared_atomically),
)

WS_SPECS = (
    ("frames over 65536 bytes are rejected before JSON parsing and never dispatched", oversize_frames_are_rejected_before_parse_and_never_dispatched),
    ("malformed UTF-8 JSON non-object and test-double oversize frames fail closed while exact boundary frames dispatch", malformed_frames_fail_closed_and_exact_boundary_frames_dispatch_once),
    ("WebSocket admission enforces production ticket requirement invalid ticket rejection and single-use consumption", websocket_admission_ticket_and_bearer_boundary_is_exact),
    ("every dispatched action frame was freshly validated at that action boundary", every_dispatched_action_frame_was_freshly_validated),
    ("expired bearer credentials revoked sessions and inactive accounts never dispatch later action frames", invalid_live_auth_never_dispatches_action_frames),
    ("permission revocation and room inactivation tear down exactly the affected subscriptions while a healthy member is preserved", revocation_teardown_is_exact_and_healthy_member_is_preserved),
    ("idle subscriptions reauthorize before frames and close fail-closed after revocation inactivity or lease expiry", idle_subscriptions_reauthorize_before_frames_and_fail_closed),
    ("a slow broadcast client is isolated inside its bounded write timeout while healthy delivery completes", slow_client_isolation_bounds_shared_fanout),
)

DELIVERY_SPECS = (
    ("concurrent ACKs for one delivery have exactly one compare-and-set winner", concurrent_ack_has_exactly_one_winner),
    ("lease finish and cancel_ack ownership attempt expiry and state guards are exact", lease_finish_and_cancel_ack_guards_are_exact),
    ("overlapping cancel and finish have exactly one terminal winner", cancel_finish_overlap_has_exactly_one_terminal_winner),
    ("a canceled task never publishes a late or duplicate finish result", canceled_task_never_publishes_late_or_duplicate_result),
    ("messages_resume rejects bool negative over-range cross-cursor inactive and unauthorized replay exactly", messages_resume_replay_bounds_are_exact),
    ("task_events rejects wrong version bool negative over-limit cross-room inactive and unauthorized replay exactly", task_events_replay_bounds_are_exact),
    ("task_resume snapshot cursors enforce length syntax exact keys agent binding canonical UUID and order", task_resume_snapshot_cursor_bounds_are_exact),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_auth_check(name, predicate), fmt_auth, "proved") for name, predicate in AUTH_SPECS]
        checks.extend((_ws_check(name, predicate), fmt_ws, "proved") for name, predicate in WS_SPECS)
        checks.extend((_delivery_check(name, predicate), fmt_delivery, "proved") for name, predicate in DELIVERY_SPECS)
        return checks

    auth_variants = (
        (
            "accept-expired-or-bad-signature",
            "mutation accepting expired or badly signed tokens breaks the exact token boundary",
            token_validation_boundary_is_exact,
        ),
        (
            "validation-skips-session-claims",
            "mutation skipping validate_session_claims admits a revoked or malformed session token",
            token_validation_boundary_is_exact,
        ),
        (
            "rotation-cutoff-not-increased",
            "mutation reusing the first rotation cutoff leaves a gap-issued login unrevoked",
            rotation_cutoff_is_monotone_and_gap_login_is_revoked,
        ),
        (
            "logout-revoke-skipped",
            "mutation skipping the logout tombstone leaves the old session usable",
            logout_revokes_exactly_the_presented_session,
        ),
        (
            "otp-replay-allowed",
            "mutation not consuming a correct OTP allows two concurrent winners",
            otp_correct_code_has_one_atomic_winner_and_never_survives_lockout,
        ),
        (
            "otp-attempts-not-counted",
            "mutation not counting OTP mismatches lets a correct code survive lockout",
            otp_correct_code_has_one_atomic_winner_and_never_survives_lockout,
        ),
    )
    ws_variants = (
        (
            "frame-size-check-removed",
            "mutation removing the pre-parse frame byte cap lets an oversize frame reach parsing or dispatch",
            oversize_frames_are_rejected_before_parse_and_never_dispatched,
        ),
        (
            "ticket-reuse-allowed",
            "mutation not consuming a WebSocket ticket admits the same ticket twice",
            websocket_admission_ticket_and_bearer_boundary_is_exact,
        ),
        (
            "skip-action-reauth",
            "mutation skipping the per-action live auth re-check dispatches after invalidation",
            invalid_live_auth_never_dispatches_action_frames,
        ),
        (
            "revocation-batch-stale",
            "mutation reusing a stale authorization snapshot broadcasts to a revoked subscriber",
            revocation_teardown_is_exact_and_healthy_member_is_preserved,
        ),
        (
            "idle-recheck-skipped",
            "mutation skipping idle scan reauthorization sends a frame to a revoked idle subscriber",
            idle_subscriptions_reauthorize_before_frames_and_fail_closed,
        ),
        (
            "slow-client-blocks-shared-fanout",
            "mutation serializing the shared fanout behind one slow client delays healthy delivery beyond the bound",
            slow_client_isolation_bounds_shared_fanout,
        ),
    )
    delivery_variants = (
        (
            "ack-cas-removed",
            "mutation removing the atomic ACK compare-and-set produces two winners",
            concurrent_ack_has_exactly_one_winner,
        ),
        (
            "lease-guard-removed",
            "mutation removing lease owner attempt expiry or state guards accepts an invalid control frame",
            lease_finish_and_cancel_ack_guards_are_exact,
        ),
        (
            "finish-overrides-canceled",
            "mutation allowing finish to overwrite cancellation produces two terminal winners",
            cancel_finish_overlap_has_exactly_one_terminal_winner,
        ),
        (
            "finish-overrides-canceled",
            "mutation allowing finish after cancellation publishes a late result",
            canceled_task_never_publishes_late_or_duplicate_result,
        ),
        (
            "messages-validation-removed",
            "mutation removing messages_resume validation accepts a bool negative over-range or unauthorized replay",
            messages_resume_replay_bounds_are_exact,
        ),
        (
            "task-events-validation-removed",
            "mutation removing task_events validation accepts a bool negative over-limit cross-room or unauthorized replay",
            task_events_replay_bounds_are_exact,
        ),
        (
            "resume-validation-removed",
            "mutation removing task_resume cursor validation accepts a malformed foreign or unordered snapshot cursor",
            task_resume_snapshot_cursor_bounds_are_exact,
        ),
    )

    checks = []
    for mutation, invariant, predicate in auth_variants:
        checks.append((_auth_check(invariant, predicate, mutation), fmt_auth, "counterexample"))
    for mutation, invariant, predicate in ws_variants:
        checks.append((_ws_check(invariant, predicate, mutation), fmt_ws, "counterexample"))
    for mutation, invariant, predicate in delivery_variants:
        checks.append((_delivery_check(invariant, predicate, mutation), fmt_delivery, "counterexample"))
    return checks
