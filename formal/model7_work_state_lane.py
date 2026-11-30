"""Model 7 — per-seat work-state lane ordering and request-body boundary.

Grounding (current real code):
- Each seat has one independent lane.  A newly accepted state increments
  ``latestSequence``, replaces the single pending value, and aborts a different
  in-flight state: workers/xmtp-member/src/helper/workStateReporter.ts:239-276.
- Retry callbacks requeue only when the record sequence is still latest and no
  newer pending value exists: workStateReporter.ts:227-237 and 330-337.
- ``stop`` resolves pending work, cancels retry/refresh timers, wakes the pump,
  and aborts in-flight requests: workStateReporter.ts:351-360.
- The serialized request body is exactly ``{"work_state": state, "seq": n,
  "epoch": reporterEpoch}``: workStateReporter.ts:46-51 and 174-194.  The Hub
  schema admits only those three keys and requires epoch/seq as a positive
  integer pair: backend/app/helper/work_state.py:87-113.
- Stop, clean exit, crash recovery, and pause paths report explicit ``idle``
  from the supervisor: workers/xmtp-member/src/helper/seats.ts:430-449,
  543-550, and 576-587.
- The Hub stores ``(epoch, seq)`` with the state and compares it atomically in
  Redis before replacing the current record: backend/app/helper/work_state.py:39-70
  and 361-375.  Aborting a client request still cannot retract bytes already in
  the network, but those stale bytes are now ignored instead of overwritten.

Finite scope: one seat lane, one old ``working`` sequence, one newer explicit
``idle`` sequence, at most five started POSTs, and one asynchronous network
message per started POST.  Three initial shapes are checked together: the old
working report is a slow in-flight request, a failed request waiting in backoff,
or an older-epoch sequence left in the network by a restarted reporter.  Five
POSTs are enough for the shortest stale-overwrite trace while keeping the
explicit-state graph finite.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

POST_BUDGET = 5
REPORTER_EPOCH = 2
OLD_REPORTER_EPOCH = 1

Pending = tuple[int, str]             # sequence, work state
Inflight = tuple[int, str, bool]      # sequence, work state, abort signaled
Timer = tuple[int, str, bool]         # sequence, work state, callback still active
Post = tuple[int, int, str, str]      # epoch, sequence, work state, body kind safe/plaintext
NetworkMessage = tuple[int, int, str]  # epoch, sequence, work state


@dataclass(frozen=True)
class LaneState:
    latest: int
    idle_accepted: bool
    idle_sequence: int
    pending: Pending | None
    inflight: Inflight | None
    retry_timer: Timer | None
    refresh_timer: Timer | None
    confirmed: tuple[int, str] | None
    stopped: bool
    posts: tuple[Post, ...]
    network: tuple[NetworkMessage, ...]
    delivered: tuple[NetworkMessage, ...]
    hub: NetworkMessage | None
    stale_post_after_idle: bool
    sequence_regression: bool
    plaintext_body: bool


def initial_lane(shape: str) -> LaneState:
    base = LaneState(
        latest=1,
        idle_accepted=False,
        idle_sequence=0,
        pending=None,
        inflight=None,
        retry_timer=None,
        refresh_timer=None,
        confirmed=None,
        stopped=False,
        posts=((REPORTER_EPOCH, 1, "working", "safe"),),
        network=(),
        delivered=(),
        hub=None,
        stale_post_after_idle=False,
        sequence_regression=False,
        plaintext_body=False,
    )
    if shape == "slow-inflight":
        return replace(
            base,
            inflight=(1, "working", False),
            network=((REPORTER_EPOCH, 1, "working"),),
        )
    if shape == "backoff-retry":
        return replace(base, retry_timer=(1, "working", True))
    if shape == "restart-stale-working":
        return replace(
            base,
            idle_accepted=True,
            idle_sequence=1,
            pending=(1, "idle"),
            posts=((OLD_REPORTER_EPOCH, 5, "working", "safe"),),
            network=((OLD_REPORTER_EPOCH, 5, "working"),),
        )
    raise ValueError(shape)


INITIALS = (
    initial_lane("slow-inflight"),
    initial_lane("backoff-retry"),
    initial_lane("restart-stale-working"),
)


def deactivate(timer: Timer | None) -> Timer | None:
    if timer is None:
        return None
    return (timer[0], timer[1], False)


def active(timer: Timer | None) -> bool:
    return bool(timer and timer[2])


def successors(state: LaneState, *, mutate: bool = False) -> Iterable[tuple[str, LaneState]]:
    # A newer explicit idle is the decisive edge in the modeled scenario.  It
    # replaces pending work, cancels both timer classes, increments the lane
    # sequence, and synchronously signals a different in-flight request.
    if not state.idle_accepted and not state.stopped:
        inflight = state.inflight
        if inflight and inflight[1] != "idle" and not mutate:
            inflight = (inflight[0], inflight[1], True)
        yield "explicit idle is accepted; retry/refresh cancel and stale in-flight working is aborted", replace(
            state,
            latest=state.latest + 1,
            idle_accepted=True,
            idle_sequence=state.latest + 1,
            pending=(state.latest + 1, "idle"),
            inflight=inflight,
            retry_timer=deactivate(state.retry_timer),
            refresh_timer=deactivate(state.refresh_timer),
        )

    # Fire a retry callback even when it was canceled.  That over-approximates
    # real timer behavior on purpose: it proves the latestSequence guard is a
    # genuine second barrier rather than a comment about happy-path timers.
    if state.retry_timer is not None:
        seq, work_state, _was_active = state.retry_timer
        if not state.stopped and (mutate or (seq == state.latest and state.pending is None)):
            regression = state.sequence_regression or (mutate and seq < state.latest)
            next_latest = seq if mutate and seq < state.latest else state.latest
            action = (
                "mutation: stale retry ignores latestSequence and requeues working"
                if seq != state.latest or state.pending is not None
                else "active retry callback requeues the still-latest state"
            )
            yield action, replace(
                state,
                latest=next_latest,
                pending=(seq, work_state),
                retry_timer=None,
                sequence_regression=regression,
            )
        else:
            yield "stale or canceled retry callback is discarded by latestSequence", replace(
                state,
                retry_timer=None,
            )

    # Refresh uses force-enqueue in the real implementation, so a valid refresh
    # receives a fresh sequence.  Cancellation plus the sequence/confirmed-state
    # guard is what prevents an old working refresh from resurrecting after idle.
    if state.refresh_timer is not None:
        seq, work_state, _was_active = state.refresh_timer
        guard_ok = (
            not state.stopped
            and state.pending is None
            and seq == state.latest
            and state.confirmed == (seq, work_state)
        )
        if mutate:
            guard_ok = not state.stopped
        if guard_ok:
            next_sequence = state.latest + 1
            yield "refresh callback re-enqueues its confirmed non-idle state as a new sequence", replace(
                state,
                latest=next_sequence,
                pending=(next_sequence, work_state),
                refresh_timer=None,
            )
        else:
            yield "stale or canceled refresh callback is discarded", replace(state, refresh_timer=None)

    # One pump flight at a time.  The 100ms debounce affects when this edge is
    # enabled, not which value can win: pending has already been coalesced to
    # the newest accepted sequence.
    if (
        state.pending is not None
        and state.inflight is None
        and not state.stopped
        and len(state.posts) < POST_BUDGET
    ):
        seq, work_state = state.pending
        body_kind = "plaintext" if mutate else "safe"
        post = (REPORTER_EPOCH, seq, work_state, body_kind)
        message = (REPORTER_EPOCH, seq, work_state)
        stale_after_idle = state.stale_post_after_idle or (
            state.idle_accepted and (work_state != "idle" or seq < state.idle_sequence)
        )
        yield "pump starts the coalesced POST with the serialized work_state/seq/epoch body", replace(
            state,
            pending=None,
            inflight=(seq, work_state, False),
            posts=state.posts + (post,),
            network=state.network + (message,),
            stale_post_after_idle=stale_after_idle,
            plaintext_body=state.plaintext_body or body_kind != "safe",
        )

    # A POST that has started may already be inside the network.  Abort affects
    # the client response; it cannot prove the server never saw the bytes.  The
    # real Hub accepts only a lexicographically newer (epoch, seq).  Mutation
    # removes that guard and reproduces the old server-arrival-order overwrite.
    for index, message in enumerate(state.network):
        epoch, seq, work_state = message
        network = state.network[:index] + state.network[index + 1:]
        if mutate or state.hub is None or (epoch, seq) > state.hub[:2]:
            hub = message
            outcome = "accepted by the Hub epoch/seq guard" if not mutate else "accepted because mutation removed the Hub guard"
        else:
            hub = state.hub
            outcome = "silently ignored by the Hub epoch/seq guard"
        yield f"network delivers epoch{epoch} seq{seq} {work_state}; {outcome}", replace(
            state,
            network=network,
            delivered=state.delivered + (message,),
            hub=hub,
        )

    if state.inflight is not None:
        seq, work_state, aborted = state.inflight
        delivered_seqs = {item[1] for item in state.delivered}
        if seq in delivered_seqs:
            refresh_timer = None if work_state == "idle" else (seq, work_state, True)
            yield "in-flight POST completes successfully after Hub processing", replace(
                state,
                inflight=None,
                confirmed=(seq, work_state),
                refresh_timer=None if state.stopped else refresh_timer,
            )
        retry_timer = None
        should_retry = (
            not state.stopped
            and (mutate or (seq == state.latest and state.pending is None))
        )
        if should_retry:
            retry_timer = (seq, work_state, True)
        label = "aborted in-flight POST settles as a client failure" if aborted else "in-flight POST fails retryably"
        yield label, replace(
            state,
            inflight=None,
            retry_timer=retry_timer,
        )
        yield "in-flight POST fails permanently and is not retried", replace(state, inflight=None)

    if not state.stopped:
        if mutate:
            # Mutation target: shutdown neither cancels timers nor aborts the
            # in-flight request.
            yield "mutation: stop leaves timers and in-flight working live", replace(
                state,
                stopped=True,
                pending=None,
            )
        else:
            yield "stop cancels timers and aborts any in-flight request", replace(
                state,
                stopped=True,
                pending=None,
                retry_timer=deactivate(state.retry_timer),
                refresh_timer=deactivate(state.refresh_timer),
                inflight=(state.inflight[0], state.inflight[1], True) if state.inflight else None,
            )


def lane_ordering_and_shutdown_boundary(state: LaneState) -> bool:
    if state.stale_post_after_idle or state.sequence_regression:
        return False
    if state.idle_accepted and state.inflight is not None:
        seq, work_state, aborted = state.inflight
        if seq < state.idle_sequence and work_state != "idle" and not aborted:
            return False
    if state.stopped:
        if active(state.retry_timer) or active(state.refresh_timer):
            return False
        if state.inflight is not None and not state.inflight[2]:
            return False
    return True


def request_body_stays_whitelisted(state: LaneState) -> bool:
    return not state.plaintext_body


def quiescent(state: LaneState) -> bool:
    return (
        state.pending is None
        and state.inflight is None
        and not state.network
        and not active(state.retry_timer)
        and not active(state.refresh_timer)
    )


def delivered_idle_is_never_overwritten_by_stale_working(state: LaneState) -> bool:
    if not state.idle_accepted or not quiescent(state):
        return True
    idle_delivered = any(
        epoch == REPORTER_EPOCH and seq == state.idle_sequence and work_state == "idle"
        for epoch, seq, work_state in state.delivered
    )
    hub_is_working = state.hub is not None and state.hub[2] == "working"
    return not (idle_delivered and hub_is_working)


def fmt(state: LaneState) -> str:
    return (
        f"latest={state.latest}, idleAccepted={state.idle_accepted}, idleSequence={state.idle_sequence}, pending={state.pending}, "
        f"inflight={state.inflight}, retryTimer={state.retry_timer}, refreshTimer={state.refresh_timer}, "
        f"stopped={state.stopped}, posts={len(state.posts)}, network={state.network}, "
        f"delivered={state.delivered}, hub={state.hub}, stalePost={state.stale_post_after_idle}, "
        f"sequenceRegression={state.sequence_regression}, plaintextBody={state.plaintext_body}"
    )


def run_checks(*, mutate: bool = False):
    specs = [
        (
            "after explicit idle, stale working cannot re-enter the lane unaborted or restart from an old retry",
            lane_ordering_and_shutdown_boundary,
            "counterexample" if mutate else "proved",
        ),
        (
            "every serialized POST body contains only the whitelisted work_state, seq and epoch fields",
            request_body_stays_whitelisted,
            "counterexample" if mutate else "proved",
        ),
        (
            "once explicit idle reaches Hub, a stale working request cannot be the final Hub state",
            delivered_idle_is_never_overwritten_by_stale_working,
            "counterexample" if mutate else "proved",
        ),
    ]
    out = []
    for name, predicate, expectation in specs:
        result = bfs_check(
            model="work-state-lane-ordering",
            invariant=name,
            initial=INITIALS,
            successors=lambda s: successors(s, mutate=mutate),
            holds=predicate,
            max_states=500_000,
        )
        out.append((result, fmt, expectation))
    return out
