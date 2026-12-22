"""Model 40 — SSE lease fencing, bounded close cleanup, revocation, and XMTP stream boundaries.

Grounding (real source at origin/main ce4754f, anchored by formal/source_anchors.py):

- ``backend/app/a2a/http_protocol.py`` installs ``fenced_send`` as the send callable
  for ``EventSourceResponse``.  The fence checks the lease's ``valid_until`` before
  every frame, wraps the downstream write in ``anyio.move_on_after(send_timeout)``,
  and raises ``SendTimeoutError`` when that cancel scope fired.  Because the
  sse-starlette response and its ping task both receive this callable, data frames
  and heartbeat ping frames share the same lease and timeout boundary.
- The lease heartbeat renews through an independent short ``sse_session`` and
  cancels the response task group on renewal failure, expiry, storage errors, or
  timeout.  Renewal success extends ``valid_until`` from the renewal start time.
- ``sse_session`` shields only bounded database work from socket cancellation.
  For a real ``AsyncSession`` it awaits ``session.close()`` directly inside a
  one-second ``asyncio.timeout`` instead of using SQLAlchemy's shielded
  ``AsyncSession.__aexit__``.  The response finally closes a suspended generator
  inside a bounded shield and then invokes the idempotent release closure.  The
  generator's own finally invokes the same closure; the ``released`` flag makes
  the local user-slot decrement single-shot, while lease storage release is
  bounded and expiry/sweep is the ambiguity recovery boundary.
- ``persisted_events`` calls ``stream_access`` before the snapshot and again on
  every polling/event boundary.  ``stream_access`` decodes the credential on
  every call, requires an active room and a current owner/member/viewer row, and
  falls back to ``check_task`` when the joined row disappeared.  Access errors
  emit the fixed subscription error and return.  XMTP snapshots clear artifacts;
  artifact frames are assembled only for non-XMTP completed tasks; the XMTP
  completion path falls back to status metadata; progress metadata copies only
  phase and percent.

Finite scope and honesty boundary: time is modeled in one-second quanta at the
anchored five-second send timeout, three-second read bound, and one-second close
bound.  A blocked send represents a downstream write that completes no frame;
already-buffered bytes outside the ASGI await are outside this application-level
model.  SQLAlchemy and driver cancellation are represented at the application
boundary as close completion, close error after driver invalidation, or close
cancellation/invalidation at the hard deadline; kernel socket reclamation and
driver-specific asynchronous I/O are not claimed.  The quota machine models five
strictly sequential stream lifecycles for one user against the anchored four-slot
per-user bound.  That is the rapid connect/disconnect starvation case; it does
not model simultaneous streams, cross-user multiplication toward the global 64
slot bound, or a Hub crash (the lease TTL/sweep recovery boundary is represented
explicitly).  The access machine models one protected stream, one revocation
cause per fixture, and one post-revocation event.  An access loss is security
relevant at the next access/event boundary; a frame already inside the network
send await is outside the retraction guarantee.  Payload fixtures cover the
snapshot, artifact-update, task-completed, and task-progress assembly branches
with XMTP and Hub positive controls.  They do not model protobuf encoding or
JSON serialization byte-for-byte.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from modelcheck import bfs_check

SendMutation = Literal[
    "none",
    "lease-check-removed",
    "expired-frame-continues",
    "ping-timeout-bypassed",
    "timeout-cancel-swallowed",
]
LifecycleMutation = Literal[
    "none",
    "unbounded-session-close",
    "cleanup-error-skips-release",
    "disconnect-no-user-release",
    "double-release-decrements",
]
AccessMutation = Literal[
    "none",
    "access-recheck-removed",
    "inactive-room-continues",
    "unauthenticated-admitted",
    "xmtp-artifact-clear-removed",
    "xmtp-completed-snapshot-allowed",
    "xmtp-query-copied-into-task",
    "event-metadata-passes-text",
]

SEND_MODEL = "sse-fenced-send-and-heartbeat-timeout"
CLOSE_MODEL = "sse-session-close-hard-budget-and-pool-release"
ACCESS_MODEL = "sse-access-revocation-and-xmtp-zero-plaintext"

SEND_TIMEOUT_TICKS = 5
SSE_DB_READ_TICKS = 3
SSE_DB_CLOSE_TICKS = 1
USER_STREAM_CAP = 4
RAPID_SEQUENTIAL_STREAMS = USER_STREAM_CAP + 1


# ── Machine 1: lease-fenced data and heartbeat ping sends ────────────────────


@dataclass(frozen=True)
class FencedSendState:
    frame_kind: str  # data / ping
    downstream: str  # fast / slow
    lease_state: str  # active / expired
    stage: str = "queued"  # queued / sending / sent / quota-error / timeout-error
    elapsed_ticks: int = 0
    write_started: bool = False
    frame_delivered: bool = False
    error: str = ""
    cancel_called: bool = False
    stream_open: bool = True
    terminal: bool = False


def _fenced_initial_states() -> tuple[FencedSendState, ...]:
    return tuple(
        FencedSendState(frame_kind=frame_kind, downstream=downstream, lease_state=lease_state)
        for frame_kind in ("data", "ping")
        for downstream in ("fast", "slow")
        for lease_state in ("active", "expired")
    )


FENCED_INITIAL = _fenced_initial_states()


def _send_successors(state: FencedSendState, mutation: SendMutation):
    if state.terminal:
        return []

    if state.stage == "queued":
        expired = state.lease_state == "expired"
        if expired and mutation not in ("lease-check-removed", "expired-frame-continues"):
            nxt = replace(
                state,
                stage="quota-error",
                error="QuotaUnavailable",
                stream_open=False,
                terminal=True,
            )
            return [(f"lease fence rejects the expired {state.frame_kind} frame before the network write", nxt)]
        action = f"lease fence admits the {state.frame_kind} frame and the downstream write starts"
        if expired and mutation == "lease-check-removed":
            action = f"mutation: expired {state.frame_kind} frame starts because the valid_until check was removed"
        elif expired and mutation == "expired-frame-continues":
            action = f"mutation: expired {state.frame_kind} frame continues after the quota fence"
        nxt = replace(state, stage="sending", write_started=True)
        return [(action, nxt)]

    if state.stage != "sending":
        return []

    ping_bypassed = mutation == "ping-timeout-bypassed" and state.frame_kind == "ping"
    if state.downstream == "fast":
        nxt = replace(state, stage="sent", frame_delivered=True, terminal=True)
        return [(f"fast downstream completes the {state.frame_kind} frame inside the send budget", nxt)]

    if ping_bypassed:
        nxt = replace(state, elapsed_ticks=state.elapsed_ticks + 1)
        return [("mutation: heartbeat ping uses the raw send and remains blocked without a timeout fence", nxt)]

    if state.elapsed_ticks < SEND_TIMEOUT_TICKS:
        nxt = replace(state, elapsed_ticks=state.elapsed_ticks + 1)
        return [(f"one second passes while the slow {state.frame_kind} write is blocked", nxt)]

    if mutation == "timeout-cancel-swallowed":
        nxt = replace(state, cancel_called=True, elapsed_ticks=state.elapsed_ticks + 1)
        return [("mutation: cancel_scope.cancel_called is swallowed and the blocked write remains open", nxt)]

    nxt = replace(
        state,
        stage="timeout-error",
        error="SendTimeoutError",
        cancel_called=True,
        stream_open=False,
        terminal=True,
    )
    return [(f"the shared send_timeout fence interrupts the slow {state.frame_kind} write", nxt)]


def fmt_send(state: FencedSendState) -> str:
    return (
        f"frame={state.frame_kind}, downstream={state.downstream}, lease={state.lease_state}, "
        f"stage={state.stage}, elapsed={state.elapsed_ticks}, writeStarted={state.write_started}, "
        f"delivered={state.frame_delivered}, error={state.error or '-'}, cancel={state.cancel_called}, "
        f"open={state.stream_open}"
    )


def expired_data_frames_raise_quota_before_any_write(state: FencedSendState) -> bool:
    if state.frame_kind != "data" or state.lease_state != "expired":
        return True
    if state.write_started or state.frame_delivered:
        return False
    if not state.terminal:
        return True
    return state.error == "QuotaUnavailable" and not state.stream_open


def expired_ping_frames_raise_quota_before_any_write(state: FencedSendState) -> bool:
    if state.frame_kind != "ping" or state.lease_state != "expired":
        return True
    if state.write_started or state.frame_delivered:
        return False
    if not state.terminal:
        return True
    return state.error == "QuotaUnavailable" and not state.stream_open


def slow_data_writes_raise_send_timeout_within_five_seconds(state: FencedSendState) -> bool:
    if (state.frame_kind, state.downstream, state.lease_state) != ("data", "slow", "active"):
        return True
    if state.elapsed_ticks > SEND_TIMEOUT_TICKS and not state.error:
        return False
    if not state.terminal:
        return True
    return (
        state.error == "SendTimeoutError"
        and state.cancel_called
        and state.elapsed_ticks <= SEND_TIMEOUT_TICKS
        and not state.frame_delivered
        and not state.stream_open
    )


def slow_ping_writes_raise_send_timeout_within_five_seconds(state: FencedSendState) -> bool:
    if (state.frame_kind, state.downstream, state.lease_state) != ("ping", "slow", "active"):
        return True
    if state.elapsed_ticks > SEND_TIMEOUT_TICKS and not state.error:
        return False
    if not state.terminal:
        return True
    return (
        state.error == "SendTimeoutError"
        and state.cancel_called
        and state.elapsed_ticks <= SEND_TIMEOUT_TICKS
        and not state.frame_delivered
        and not state.stream_open
    )


def no_data_or_ping_write_remains_open_past_the_send_timeout(state: FencedSendState) -> bool:
    return not (
        state.stage == "sending"
        and state.downstream == "slow"
        and state.elapsed_ticks > SEND_TIMEOUT_TICKS
        and not state.error
    )


def active_fast_data_frames_are_delivered_without_false_timeout(state: FencedSendState) -> bool:
    if (state.frame_kind, state.downstream, state.lease_state) != ("data", "fast", "active") or not state.terminal:
        return True
    return state.frame_delivered and not state.error and state.stream_open


def active_fast_ping_frames_are_delivered_without_false_timeout(state: FencedSendState) -> bool:
    if (state.frame_kind, state.downstream, state.lease_state) != ("ping", "fast", "active") or not state.terminal:
        return True
    return state.frame_delivered and not state.error and state.stream_open


def _send_check(invariant: str, predicate, mutation: SendMutation = "none"):
    return bfs_check(
        model=SEND_MODEL,
        invariant=invariant,
        initial=FENCED_INITIAL,
        successors=lambda state: _send_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 2: hard session close budget and rapid quota release ─────────────


@dataclass(frozen=True)
class CloseState:
    scenario: str  # normal-close / close-error / disconnect-hung-close / read-timeout-hung-close
    stage: str = "reading"  # reading / closing / terminal
    read_elapsed: int = 0
    close_elapsed: int = 0
    read_timed_out: bool = False
    close_started: bool = False
    close_finished: bool = False
    close_timed_out: bool = False
    close_error: bool = False
    session_open: bool = True
    pool_checked_out: bool = True
    terminal: bool = False


CLOSE_INITIAL = tuple(
    CloseState(scenario=scenario)
    for scenario in ("normal-close", "close-error", "disconnect-hung-close", "read-timeout-hung-close")
)


def _close_terminal(state: CloseState, **changes) -> CloseState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        session_open=False,
        pool_checked_out=False,
        **changes,
    )


def _close_successors(state: CloseState, mutation: LifecycleMutation):
    if state.terminal:
        return []

    if state.stage == "reading":
        if state.scenario == "disconnect-hung-close" and state.read_elapsed == 0:
            nxt = replace(state, stage="closing", close_started=True)
            return [("client disconnect leaves the bounded read and enters the session close finally", nxt)]
        if state.scenario == "read-timeout-hung-close":
            if state.read_elapsed < SSE_DB_READ_TICKS:
                nxt = replace(state, read_elapsed=state.read_elapsed + 1)
                return [("one second passes inside the bounded SSE database read", nxt)]
            nxt = replace(state, stage="closing", read_timed_out=True, close_started=True)
            return [("the three-second read deadline fires and the close finally still runs", nxt)]
        if state.read_elapsed < 1:
            nxt = replace(state, read_elapsed=state.read_elapsed + 1)
            return [("the database read completes inside its bounded window", nxt)]
        nxt = replace(state, stage="closing", close_started=True)
        return [("the bounded database read exits and the session close finally begins", nxt)]

    if state.stage != "closing":
        return []

    close_is_hung = "hung-close" in state.scenario
    if not close_is_hung:
        if state.scenario == "close-error":
            nxt = _close_terminal(state, close_error=True)
            return [("session close raises after driver invalidation; the bounded cleanup path exits", nxt)]
        nxt = _close_terminal(state, close_finished=True)
        return [("AsyncSession.close returns inside the one-second close budget and releases the checkout", nxt)]

    if mutation == "unbounded-session-close":
        nxt = replace(state, close_elapsed=state.close_elapsed + 1)
        return [("mutation: an uncapped SQLAlchemy session close remains blocked", nxt)]

    if state.close_elapsed < SSE_DB_CLOSE_TICKS:
        nxt = replace(state, close_elapsed=state.close_elapsed + 1)
        return [("one second passes while AsyncSession.close is blocked", nxt)]

    nxt = _close_terminal(state, close_timed_out=True)
    return [("the one-second hard close deadline cancels and invalidates the blocked session close", nxt)]


@dataclass(frozen=True)
class QuotaState:
    scenario: str  # rapid-success / release-storage-failure / cleanup-error / hung-close-release
    phase: str = "idle"  # idle/open/closing/releasing/lease-release/lease-ambiguous/complete/starved
    streams_started: int = 0
    streams_completed: int = 0
    user_slots: int = 0
    active_leases: int = 0
    global_leases: int = 0
    close_elapsed: int = 0
    release_attempted: bool = False
    release_attempts_total: int = 0
    release_calls: int = 0
    missing_release_attempts: int = 0
    cleanup_errors_isolated: int = 0
    current_release_failed: bool = False
    admission_denied: bool = False
    terminal: bool = False


QUOTA_INITIAL = tuple(
    QuotaState(scenario=scenario)
    for scenario in ("rapid-success", "release-storage-failure", "cleanup-error", "hung-close-release")
)


def _finish_quota_stream(state: QuotaState) -> QuotaState:
    completed = state.streams_completed + 1
    terminal = completed == RAPID_SEQUENTIAL_STREAMS
    return replace(
        state,
        phase="idle" if not terminal else "complete",
        streams_completed=completed,
        release_attempted=False,
        release_calls=0,
        current_release_failed=False,
        close_elapsed=0,
        terminal=terminal,
    )


def _quota_successors(state: QuotaState, mutation: LifecycleMutation):
    if state.terminal:
        return []

    if state.phase == "idle" and state.streams_started < RAPID_SEQUENTIAL_STREAMS:
        if state.active_leases >= USER_STREAM_CAP:
            nxt = replace(state, phase="starved", admission_denied=True, terminal=True)
            return [("the per-user stream cap rejects the next legal sequential request", nxt)]
        nxt = replace(
            state,
            phase="open",
            streams_started=state.streams_started + 1,
            user_slots=state.user_slots + 1,
            active_leases=state.active_leases + 1,
            global_leases=state.global_leases + 1,
            close_elapsed=0,
        )
        return [("admit the next rapid SSE stream and increment the user slot and lease count", nxt)]

    if state.phase == "open":
        nxt = replace(state, phase="closing")
        return [("the client disconnects or the generator ends, so bounded stream cleanup begins", nxt)]

    if state.phase == "closing":
        close_is_hung = state.scenario == "hung-close-release"
        if close_is_hung and mutation == "unbounded-session-close":
            nxt = replace(state, close_elapsed=state.close_elapsed + 1)
            return [("mutation: rapid-stream cleanup uses an uncapped close and remains blocked", nxt)]
        if close_is_hung and state.close_elapsed < SSE_DB_CLOSE_TICKS:
            nxt = replace(state, close_elapsed=state.close_elapsed + 1)
            return [("one second passes while the rapid stream AsyncSession.close is blocked", nxt)]
        if state.scenario == "cleanup-error" and state.cleanup_errors_isolated == 0:
            nxt = replace(state, phase="releasing", cleanup_errors_isolated=1)
            return [("a cleanup substep raises, but the outer finally still reaches release_slot", nxt)]
        nxt = replace(state, phase="releasing")
        return [("bounded session and generator cleanup finishes and control reaches release_slot", nxt)]

    if state.phase == "releasing":
        if mutation == "cleanup-error-skips-release":
            nxt = replace(
                state,
                phase="lease-ambiguous",
                missing_release_attempts=state.missing_release_attempts + 1,
            )
            return [("mutation: a cleanup exception skips the outer lease and slot release", nxt)]
        decrement_local = mutation != "disconnect-no-user-release"
        nxt = replace(
            state,
            phase="lease-release",
            release_attempted=True,
            release_attempts_total=state.release_attempts_total + 1,
            release_calls=1,
            user_slots=state.user_slots - 1 if decrement_local else state.user_slots,
        )
        if decrement_local:
            action = "the first release_slot call decrements the user slot once and starts bounded lease release"
        else:
            action = "mutation: disconnect cleanup skips the user-slot decrement but still attempts lease release"
        return [(action, nxt)]

    if state.phase == "lease-release":
        out = []
        if state.release_calls < 2:
            if mutation == "double-release-decrements":
                nxt = replace(state, release_calls=2, user_slots=state.user_slots - 1)
                out.append(("mutation: the generator/finally duplicate release decrements the user slot again", nxt))
            else:
                nxt = replace(state, release_calls=2)
                out.append(("the duplicate generator/finally release invocation is idempotent for the user slot", nxt))
        if state.scenario == "release-storage-failure" and not state.current_release_failed:
            nxt = replace(state, phase="lease-ambiguous", current_release_failed=True)
            out.append(("lease release storage fails after the local slot release; expiry remains the recovery boundary", nxt))
        else:
            nxt = replace(
                state,
                phase="complete-stream",
                active_leases=state.active_leases - 1,
                global_leases=state.global_leases - 1,
            )
            out.append(("bounded lease release commits and removes the lease row", nxt))
        return out

    if state.phase == "lease-ambiguous":
        nxt = replace(
            state,
            phase="complete-stream",
            active_leases=state.active_leases - 1,
            global_leases=state.global_leases - 1,
        )
        return [("lease expiry or the bounded sweeper removes the ambiguous lease row", nxt)]

    if state.phase == "complete-stream":
        nxt = _finish_quota_stream(state)
        return [("the stream lifecycle completes with its lease resolved before the next sequential admission", nxt)]

    return []


def fmt_lifecycle(state) -> str:
    if isinstance(state, CloseState):
        return (
            f"close={state.scenario}, stage={state.stage}, readElapsed={state.read_elapsed}, "
            f"closeElapsed={state.close_elapsed}, closeStarted={state.close_started}, "
            f"closeTimeout={state.close_timed_out}, closeError={state.close_error}, "
            f"sessionOpen={state.session_open}, checkedOut={state.pool_checked_out}"
        )
    return (
        f"quota={state.scenario}, phase={state.phase}, started={state.streams_started}, "
        f"completed={state.streams_completed}, userSlots={state.user_slots}, leases={state.active_leases}, "
        f"globalLeases={state.global_leases}, closeElapsed={state.close_elapsed}, "
        f"releaseAttempted={state.release_attempted}, releaseTotal={state.release_attempts_total}, "
        f"releaseCalls={state.release_calls}, "
        f"missingReleases={state.missing_release_attempts}, denied={state.admission_denied}"
    )


def opened_sessions_always_reach_the_close_finally(state) -> bool:
    if not isinstance(state, CloseState) or not state.terminal:
        return True
    return state.close_started


def hung_session_close_times_out_at_the_one_second_budget(state) -> bool:
    if not isinstance(state, CloseState) or "hung-close" not in state.scenario or not state.terminal:
        return True
    return state.close_timed_out and state.close_elapsed <= SSE_DB_CLOSE_TICKS and not state.pool_checked_out


def no_session_close_remains_blocked_beyond_the_hard_budget(state) -> bool:
    if isinstance(state, CloseState):
        return not (
            state.stage == "closing"
            and state.close_elapsed > SSE_DB_CLOSE_TICKS
            and state.session_open
            and state.pool_checked_out
        )
    if isinstance(state, QuotaState):
        return not (state.phase == "closing" and state.close_elapsed > SSE_DB_CLOSE_TICKS)
    return True


def read_timeout_still_closes_and_releases_the_pool_checkout(state) -> bool:
    if not isinstance(state, CloseState) or state.scenario != "read-timeout-hung-close" or not state.terminal:
        return True
    return state.read_timed_out and state.close_started and not state.pool_checked_out


def user_stream_slots_never_leak_or_go_negative(state) -> bool:
    if not isinstance(state, QuotaState):
        return True
    if state.user_slots < 0 or state.active_leases < 0 or state.global_leases < 0:
        return False
    return state.phase != "idle" or state.user_slots == 0


def every_completed_stream_attempted_outer_release(state) -> bool:
    if not isinstance(state, QuotaState):
        return True
    if state.missing_release_attempts != 0:
        return False
    if not state.terminal:
        return True
    return state.release_attempts_total == state.streams_completed


def rapid_cycles_leave_no_lease_and_the_fifth_request_is_not_starved(state) -> bool:
    if not isinstance(state, QuotaState) or not state.terminal:
        return True
    return (
        not state.admission_denied
        and state.streams_started == RAPID_SEQUENTIAL_STREAMS
        and state.streams_completed == RAPID_SEQUENTIAL_STREAMS
        and state.active_leases == 0
        and state.global_leases == 0
        and state.user_slots == 0
    )


def _lifecycle_check(invariant: str, predicate, mutation: LifecycleMutation = "none"):
    initial = CLOSE_INITIAL + QUOTA_INITIAL

    def successors(state):
        if isinstance(state, CloseState):
            return _close_successors(state, mutation)
        return _quota_successors(state, mutation)

    return bfs_check(
        model=CLOSE_MODEL,
        invariant=invariant,
        initial=initial,
        successors=successors,
        holds=predicate,
    )


# ── Machine 3: access revocation and XMTP zero-plaintext stream frames ───────


@dataclass(frozen=True)
class AccessFixture:
    scenario: str
    initial_access: bool
    loss: str  # none / permission / room / session


ACCESS_FIXTURES = {
    fixture.scenario: fixture
    for fixture in (
        AccessFixture("authorized-stable", True, "none"),
        AccessFixture("missing-permission", False, "none"),
        AccessFixture("inactive-initial", False, "room"),
        AccessFixture("member-revoked-midstream", True, "permission"),
        AccessFixture("room-inactivated-midstream", True, "room"),
        AccessFixture("session-revoked-midstream", True, "session"),
    )
}


@dataclass(frozen=True)
class AccessState:
    kind: str
    scenario: str
    stage: str = "connect"  # connect/open/boundary/event-check/closing/terminal
    access_revoked: bool = False
    post_event_pending: bool = False
    post_event_sent: bool = False
    checks_after_revocation: int = 0
    events_sent: int = 0
    post_revocation_events: int = 0
    error_sent: bool = False
    stream_open: bool = False
    lease_held: bool = False
    lease_released: bool = False
    terminal: bool = False


@dataclass(frozen=True)
class PayloadFixture:
    scenario: str
    transport: str  # hub / xmtp
    task_status: str
    event_type: str  # snapshot / artifact_update / task_completed / task_progress


PAYLOAD_FIXTURES = {
    fixture.scenario: fixture
    for fixture in (
        PayloadFixture("xmtp-snapshot-completed", "xmtp", "completed", "snapshot"),
        PayloadFixture("xmtp-artifact-update-completed", "xmtp", "completed", "artifact_update"),
        PayloadFixture("xmtp-task-completed", "xmtp", "completed", "task_completed"),
        PayloadFixture("xmtp-task-progress-secret", "xmtp", "working", "task_progress"),
        PayloadFixture("hub-snapshot-completed", "hub", "completed", "snapshot"),
        PayloadFixture("hub-artifact-update-completed", "hub", "completed", "artifact_update"),
        PayloadFixture("hub-task-completed", "hub", "completed", "task_completed"),
        PayloadFixture("hub-task-progress-secret", "hub", "working", "task_progress"),
    )
}


@dataclass(frozen=True)
class PayloadState:
    kind: str
    scenario: str
    stage: str = "start"  # start / emitted
    frame_fields: tuple[str, ...] = ()
    query_plaintext: bool = False
    result_plaintext: bool = False
    artifact_plaintext: bool = False
    event_text_plaintext: bool = False
    status_metadata_only: bool = False
    terminal: bool = False


def _access_initial_states() -> tuple[AccessState | PayloadState, ...]:
    access = tuple(AccessState(kind="access", scenario=scenario) for scenario in ACCESS_FIXTURES)
    payload = tuple(PayloadState(kind="payload", scenario=scenario) for scenario in PAYLOAD_FIXTURES)
    return access + payload


ACCESS_INITIAL = _access_initial_states()


def _access_loss_bypassed(fixture: AccessFixture, mutation: AccessMutation) -> bool:
    if mutation == "access-recheck-removed":
        return True
    return mutation == "inactive-room-continues" and fixture.loss == "room"


def _access_successors(state: AccessState, mutation: AccessMutation):
    if state.terminal:
        return []
    fixture = ACCESS_FIXTURES[state.scenario]

    if state.stage == "connect":
        admitted = fixture.initial_access or mutation == "unauthenticated-admitted"
        if not admitted:
            nxt = replace(state, stage="terminal", terminal=True)
            return [("initial authentication, membership, and room-activity validation denies the stream", nxt)]
        action = "the initial stream access check admits the subscription and emits only the pre-revocation snapshot"
        if not fixture.initial_access:
            action = "mutation: an unauthenticated or inactive-room subscription is admitted"
        nxt = replace(
            state,
            stage="open",
            stream_open=True,
            lease_held=True,
            events_sent=1,
        )
        return [(action, nxt)]

    if state.stage == "open":
        out = []
        if fixture.loss != "none" and not state.access_revoked:
            nxt = replace(state, access_revoked=True)
            out.append((f"the {fixture.loss} access revocation or room deactivation commits", nxt))
        if state.access_revoked and not state.post_event_pending and not state.post_event_sent:
            nxt = replace(state, post_event_pending=True)
            out.append(("a protected task event becomes available after the access loss", nxt))
        if state.access_revoked:
            nxt = replace(state, stage="boundary")
            out.append(("the next polling or event boundary reaches stream_access before reading events", nxt))
        else:
            nxt = replace(state, stage="closing", stream_open=False)
            out.append(("the authorized stream reaches its normal terminal boundary", nxt))
        return out

    if state.stage == "boundary":
        checks = state.checks_after_revocation + (1 if state.access_revoked else 0)
        denied = state.access_revoked and not _access_loss_bypassed(fixture, mutation)
        if denied:
            nxt = replace(
                state,
                stage="closing",
                checks_after_revocation=checks,
                error_sent=True,
                stream_open=False,
            )
            return [("the fresh access recheck fails closed, emits the fixed subscription error, and ends the stream", nxt)]
        action = "the fresh access recheck passes while authorization remains current"
        if state.access_revoked:
            action = "mutation: the post-revocation access recheck is skipped or ignores room inactivation"
        nxt = replace(state, stage="event-check", checks_after_revocation=checks)
        return [(action, nxt)]

    if state.stage == "event-check":
        if state.post_event_pending:
            nxt = replace(
                state,
                stage="open",
                post_event_pending=False,
                post_event_sent=True,
                events_sent=state.events_sent + 1,
                post_revocation_events=state.post_revocation_events + (1 if state.access_revoked else 0),
            )
            return [("the pending protected event is serialized to the stream", nxt)]
        nxt = replace(state, stage="open")
        return [("no protected event is available at this boundary", nxt)]

    if state.stage == "closing":
        nxt = replace(
            state,
            stage="terminal",
            lease_held=False,
            lease_released=True,
            terminal=True,
        )
        return [("the stream finally closes the generator and releases its SSE lease", nxt)]

    return []


def _payload_successors(state: PayloadState, mutation: AccessMutation):
    if state.terminal:
        return []
    fixture = PAYLOAD_FIXTURES[state.scenario]
    xmtp = fixture.transport == "xmtp"
    completed = fixture.task_status == "completed"

    fields: list[str] = ["task.id", "task.status"]
    query_plaintext = False
    result_plaintext = False
    artifact_plaintext = False
    event_text_plaintext = False
    metadata_only = False

    if fixture.event_type == "snapshot":
        artifacts_allowed = (not xmtp and completed) or (xmtp and mutation == "xmtp-artifact-clear-removed")
        if artifacts_allowed:
            fields.extend(("task.artifacts", "artifact.text"))
            result_plaintext = True
            artifact_plaintext = True
        if xmtp and mutation == "xmtp-query-copied-into-task":
            fields.append("task.query")
            query_plaintext = True
        action = "assemble the initial task snapshot with artifacts cleared for XMTP or failed tasks"
    elif fixture.event_type == "artifact_update":
        artifacts_allowed = (not xmtp and completed) or (xmtp and mutation == "xmtp-artifact-clear-removed")
        if artifacts_allowed:
            fields.extend(("artifactUpdate.artifact", "artifact.text"))
            result_plaintext = True
            artifact_plaintext = True
        else:
            fields.extend(("statusUpdate.metadata.eventType", "statusUpdate.metadata.eventSeq"))
            metadata_only = True
        action = "assemble an artifact update only when the non-XMTP completed artifact list contains the index"
    elif fixture.event_type == "task_completed":
        completed_snapshot_allowed = not xmtp or mutation == "xmtp-completed-snapshot-allowed"
        if completed_snapshot_allowed:
            if completed:
                fields.extend(("task.artifacts", "artifact.text"))
                result_plaintext = True
                artifact_plaintext = True
            if xmtp and mutation == "xmtp-query-copied-into-task":
                fields.append("task.query")
                query_plaintext = True
        else:
            fields.extend(("statusUpdate.metadata.eventType", "statusUpdate.metadata.eventSeq"))
            metadata_only = True
        action = "assemble task_completed through a full snapshot only outside XMTP rooms"
    else:
        fields.extend(("statusUpdate.metadata.eventType", "statusUpdate.metadata.eventSeq", "statusUpdate.metadata.phase"))
        metadata_only = True
        if mutation == "event-metadata-passes-text":
            fields.append("statusUpdate.metadata.text")
            event_text_plaintext = True
        action = "assemble task_progress metadata through the phase/percent whitelist"

    nxt = replace(
        state,
        stage="emitted",
        frame_fields=tuple(fields),
        query_plaintext=query_plaintext,
        result_plaintext=result_plaintext,
        artifact_plaintext=artifact_plaintext,
        event_text_plaintext=event_text_plaintext,
        status_metadata_only=metadata_only,
        terminal=True,
    )
    return [(action, nxt)]


def _stream_successors(state, mutation: AccessMutation):
    if isinstance(state, AccessState):
        return _access_successors(state, mutation)
    return _payload_successors(state, mutation)


def fmt_stream(state) -> str:
    if isinstance(state, AccessState):
        return (
            f"access={state.scenario}, stage={state.stage}, revoked={state.access_revoked}, "
            f"checks={state.checks_after_revocation}, events={state.events_sent}, "
            f"postEvents={state.post_revocation_events}, error={state.error_sent}, "
            f"open={state.stream_open}, leaseReleased={state.lease_released}"
        )
    return (
        f"payload={state.scenario}, stage={state.stage}, fields={list(state.frame_fields)!r}, "
        f"query={state.query_plaintext}, result={state.result_plaintext}, artifact={state.artifact_plaintext}, "
        f"eventText={state.event_text_plaintext}, metadataOnly={state.status_metadata_only}"
    )


def initially_denied_principals_never_open_or_receive_a_stream(state) -> bool:
    if not isinstance(state, AccessState):
        return True
    fixture = ACCESS_FIXTURES[state.scenario]
    if fixture.initial_access:
        return True
    return not state.stream_open and state.events_sent == 0 and not state.lease_held


def post_revocation_protected_events_never_reach_the_stream(state) -> bool:
    if not isinstance(state, AccessState):
        return True
    return state.post_revocation_events == 0


def access_loss_is_enforced_at_the_first_recheck(state) -> bool:
    if not isinstance(state, AccessState):
        return True
    return state.checks_after_revocation <= 1


def access_loss_terminal_states_emit_error_close_and_release_lease(state) -> bool:
    if not isinstance(state, AccessState) or not state.terminal or not state.access_revoked:
        return True
    return state.error_sent and not state.stream_open and not state.lease_held and state.lease_released


def xmtp_stream_frames_never_emit_query_result_artifact_or_event_plaintext(state) -> bool:
    if not isinstance(state, PayloadState):
        return True
    fixture = PAYLOAD_FIXTURES[state.scenario]
    if fixture.transport != "xmtp" or not state.terminal:
        return True
    return not (
        state.query_plaintext
        or state.result_plaintext
        or state.artifact_plaintext
        or state.event_text_plaintext
    )


def xmtp_events_use_metadata_only_while_hub_completed_positive_controls_keep_artifacts(state) -> bool:
    if not isinstance(state, PayloadState) or not state.terminal:
        return True
    fixture = PAYLOAD_FIXTURES[state.scenario]
    if fixture.transport == "xmtp" and fixture.event_type != "snapshot":
        if not state.status_metadata_only or state.artifact_plaintext or state.event_text_plaintext:
            return False
    if fixture.transport == "hub" and fixture.task_status == "completed" and fixture.event_type in (
        "snapshot",
        "artifact_update",
        "task_completed",
    ):
        return state.artifact_plaintext and not state.event_text_plaintext
    if fixture.event_type == "task_progress":
        return not state.event_text_plaintext
    return True


def _stream_check(invariant: str, predicate, mutation: AccessMutation = "none"):
    return bfs_check(
        model=ACCESS_MODEL,
        invariant=invariant,
        initial=ACCESS_INITIAL,
        successors=lambda state: _stream_successors(state, mutation),
        holds=predicate,
    )


SEND_SPECS = (
    ("expired data frames raise QuotaUnavailable before any network write", expired_data_frames_raise_quota_before_any_write),
    ("expired heartbeat ping frames raise QuotaUnavailable before any network write", expired_ping_frames_raise_quota_before_any_write),
    ("slow data writes raise SendTimeoutError within the five-second fence", slow_data_writes_raise_send_timeout_within_five_seconds),
    ("slow heartbeat ping writes raise SendTimeoutError within the five-second fence", slow_ping_writes_raise_send_timeout_within_five_seconds),
    ("no data or heartbeat ping write remains open past the send timeout", no_data_or_ping_write_remains_open_past_the_send_timeout),
    ("active fast data frames are delivered without a false timeout", active_fast_data_frames_are_delivered_without_false_timeout),
    ("active fast heartbeat ping frames are delivered without a false timeout", active_fast_ping_frames_are_delivered_without_false_timeout),
)

LIFECYCLE_SPECS = (
    ("every opened SSE session reaches the close finally", opened_sessions_always_reach_the_close_finally),
    ("a hung AsyncSession.close times out at the one-second hard budget", hung_session_close_times_out_at_the_one_second_budget),
    ("no session close remains blocked or checked out beyond the hard close budget", no_session_close_remains_blocked_beyond_the_hard_budget),
    ("a database read timeout still closes the session and releases the pool checkout", read_timeout_still_closes_and_releases_the_pool_checkout),
    ("rapid stream user slots never leak or go negative", user_stream_slots_never_leak_or_go_negative),
    ("every completed rapid stream attempts the outer lease and slot release", every_completed_stream_attempted_outer_release),
    ("rapid connect and close cycles leave no lease and never starve the fifth legal request", rapid_cycles_leave_no_lease_and_the_fifth_request_is_not_starved),
)

STREAM_SPECS = (
    ("unauthenticated nonmember or initially inactive-room principals never open or receive a protected stream", initially_denied_principals_never_open_or_receive_a_stream),
    ("protected events created after permission room or session revocation never reach the stream", post_revocation_protected_events_never_reach_the_stream),
    ("permission room or session access loss is enforced at the first fresh access recheck", access_loss_is_enforced_at_the_first_recheck),
    ("access-loss terminal states emit the fixed error close the stream and release the lease", access_loss_terminal_states_emit_error_close_and_release_lease),
    ("XMTP stream frames never emit query result artifact or event plaintext", xmtp_stream_frames_never_emit_query_result_artifact_or_event_plaintext),
    ("XMTP event frames use status metadata only while Hub completed positive controls keep artifacts", xmtp_events_use_metadata_only_while_hub_completed_positive_controls_keep_artifacts),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_send_check(name, predicate), fmt_send, "proved") for name, predicate in SEND_SPECS]
        checks.extend((_lifecycle_check(name, predicate), fmt_lifecycle, "proved") for name, predicate in LIFECYCLE_SPECS)
        checks.extend((_stream_check(name, predicate), fmt_stream, "proved") for name, predicate in STREAM_SPECS)
        return checks

    send_variants = (
        (
            "lease-check-removed",
            "mutation removing valid_until fencing writes an expired data frame",
            expired_data_frames_raise_quota_before_any_write,
        ),
        (
            "expired-frame-continues",
            "mutation continuing after lease expiry writes an expired heartbeat ping frame",
            expired_ping_frames_raise_quota_before_any_write,
        ),
        (
            "ping-timeout-bypassed",
            "mutation letting heartbeat ping bypass send_timeout leaves a slow ping open",
            slow_ping_writes_raise_send_timeout_within_five_seconds,
        ),
        (
            "timeout-cancel-swallowed",
            "mutation swallowing cancel_scope.cancel_called leaves a blocked write open past the timeout",
            no_data_or_ping_write_remains_open_past_the_send_timeout,
        ),
    )
    lifecycle_variants = (
        (
            "unbounded-session-close",
            "mutation using an uncapped session close leaves the checkout blocked beyond one second",
            no_session_close_remains_blocked_beyond_the_hard_budget,
        ),
        (
            "cleanup-error-skips-release",
            "mutation letting a cleanup exception skip release leaves the outer release unattempted",
            every_completed_stream_attempted_outer_release,
        ),
        (
            "disconnect-no-user-release",
            "mutation skipping the disconnect user-slot decrement leaks a local stream slot",
            user_stream_slots_never_leak_or_go_negative,
        ),
        (
            "double-release-decrements",
            "mutation making duplicate release non-idempotent drives the user slot negative",
            user_stream_slots_never_leak_or_go_negative,
        ),
    )
    stream_variants = (
        (
            "access-recheck-removed",
            "mutation removing the permission revocation recheck leaks a post-revocation event",
            post_revocation_protected_events_never_reach_the_stream,
        ),
        (
            "inactive-room-continues",
            "mutation ignoring room inactivation leaks a post-inactivation event",
            post_revocation_protected_events_never_reach_the_stream,
        ),
        (
            "unauthenticated-admitted",
            "mutation admitting an unauthenticated or initially inactive-room principal opens a protected stream",
            initially_denied_principals_never_open_or_receive_a_stream,
        ),
        (
            "xmtp-artifact-clear-removed",
            "mutation removing the XMTP artifact clear leaks result plaintext in the snapshot",
            xmtp_stream_frames_never_emit_query_result_artifact_or_event_plaintext,
        ),
        (
            "xmtp-completed-snapshot-allowed",
            "mutation allowing the XMTP task_completed snapshot leaks artifact plaintext",
            xmtp_stream_frames_never_emit_query_result_artifact_or_event_plaintext,
        ),
        (
            "xmtp-query-copied-into-task",
            "mutation copying the stored task query into an XMTP stream snapshot leaks query plaintext",
            xmtp_stream_frames_never_emit_query_result_artifact_or_event_plaintext,
        ),
        (
            "event-metadata-passes-text",
            "mutation widening progress metadata leaks event plaintext",
            xmtp_stream_frames_never_emit_query_result_artifact_or_event_plaintext,
        ),
    )

    checks = []
    for mutation, invariant, predicate in send_variants:
        checks.append((_send_check(invariant, predicate, mutation), fmt_send, "counterexample"))
    for mutation, invariant, predicate in lifecycle_variants:
        checks.append((_lifecycle_check(invariant, predicate, mutation), fmt_lifecycle, "counterexample"))
    for mutation, invariant, predicate in stream_variants:
        checks.append((_stream_check(invariant, predicate, mutation), fmt_stream, "counterexample"))
    return checks
