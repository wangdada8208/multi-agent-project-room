"""Model 11 — auth rate-limit circuit breaker and in-flight reservation upper bound.

Grounding (real code, commit 7fabb53; the implementation lives in
``backend/app/auth/rate_limit.py``):

- The Redis threshold test and reservation are one Lua critical section:
  backend/app/auth/rate_limit.py:62-107.
- A request using Redis increments ``_inflight_counts`` before fallback
  synchronization and Lua evaluation, and the context manager decrements it in
  ``finally``: backend/app/auth/rate_limit.py:537-551 and 821-845.
- Fallback admission is serialized by ``_fallback_state_lock`` and counts both
  the local attempt list and the in-flight reservations:
  backend/app/auth/rate_limit.py:565-579.
- Redis-served successes are mirrored into the same process-local fallback
  list, so a later outage does not restart an empty window:
  backend/app/auth/rate_limit.py:836-845 and 929-939.
- Dirty fallback-only entries are copied into Redis before the next shared Lua
  check, with dirty versions protecting entries that arrive during writeback:
  backend/app/auth/rate_limit.py:677-720.
- The breaker moves closed -> open on Redis errors, open -> half-open after a
  cooldown, and half-open -> closed after a successful probe:
  backend/app/auth/rate_limit.py:241-267 and 298-334.

Finite scope: one limiter key, the real limit of five, and six concurrent
requests.  Six is the smallest population that can exhibit the historical
``6 > 5`` over-admission.  Requests with the same phase are symmetric, so the
state stores phase counts rather than request identities.  A fixed window is
modeled; window expiry only removes pressure and cannot increase admissions.
A client timeout is modeled as no Redis commit.  A hidden commit after a
timeout can only consume extra Redis budget for the same logical request, so
the no-commit case is the admission-maximizing case for this upper-bound proof.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MAX_ATTEMPTS = 5
REQUEST_COUNT = 6

Mutation = Literal["none", "no-inflight", "lost-writeback"]


@dataclass(frozen=True)
class RateCircuitState:
    breaker: str  # closed / open / half-open
    recovery_complete: bool
    unstarted: int
    redis_syncing: int
    redis_evaluating: int
    redis_reserved: int
    to_fallback: int
    admitted: int
    rejected: int
    redis_mirrored: int
    fallback_dirty: int
    fallback_synced: int


INITIAL = RateCircuitState(
    breaker="closed",
    recovery_complete=False,
    unstarted=REQUEST_COUNT,
    redis_syncing=0,
    redis_evaluating=0,
    redis_reserved=0,
    to_fallback=0,
    admitted=0,
    rejected=0,
    redis_mirrored=0,
    fallback_dirty=0,
    fallback_synced=0,
)


def inflight_count(state: RateCircuitState) -> int:
    return state.redis_syncing + state.redis_evaluating + state.redis_reserved


def fallback_mirror_count(state: RateCircuitState) -> int:
    return state.redis_mirrored + state.fallback_dirty + state.fallback_synced


def redis_count(state: RateCircuitState) -> int:
    """Distinct reservation members visible to the shared Redis Lua script."""
    return state.redis_mirrored + state.redis_reserved + state.fallback_synced


def _open_breaker(state: RateCircuitState) -> RateCircuitState:
    return replace(state, breaker="open")


def _fallback_outcomes(state: RateCircuitState, mutation: Mutation) -> Iterable[tuple[str, RateCircuitState]]:
    inflight = 0 if mutation == "no-inflight" else inflight_count(state)
    local_count = fallback_mirror_count(state) + inflight
    if local_count < MAX_ATTEMPTS:
        yield "fallback atomically reserves one degraded attempt and marks it dirty", replace(
            state,
            to_fallback=state.to_fallback - 1,
            admitted=state.admitted + 1,
            fallback_dirty=state.fallback_dirty + 1,
        )
    else:
        yield "fallback rejects because attempts plus in-flight reservations reach five", replace(
            state,
            to_fallback=state.to_fallback - 1,
            rejected=state.rejected + 1,
        )


def successors(
    state: RateCircuitState,
    *,
    mutation: Mutation = "none",
) -> Iterable[tuple[str, RateCircuitState]]:
    # New requests choose the Redis path while the breaker permits it.  In the
    # open state they queue for the serialized fallback critical section.
    if state.unstarted and state.breaker == "closed":
        yield "request enters Redis critical section and takes an in-flight reservation", replace(
            state,
            unstarted=state.unstarted - 1,
            redis_syncing=state.redis_syncing + 1,
        )
    if state.unstarted and state.breaker == "open":
        yield "request bypasses open Redis breaker and waits for the fallback lock", replace(
            state,
            unstarted=state.unstarted - 1,
            to_fallback=state.to_fallback + 1,
        )
    if state.unstarted and state.breaker == "half-open":
        yield "half-open Redis probe succeeds and the probing request enters Redis", replace(
            state,
            breaker="closed",
            recovery_complete=True,
            unstarted=state.unstarted - 1,
            redis_syncing=state.redis_syncing + 1,
        )
        yield "half-open Redis probe fails and the probing request degrades to fallback", replace(
            state,
            breaker="open",
            unstarted=state.unstarted - 1,
            to_fallback=state.to_fallback + 1,
        )

    # Breaker time transitions.  The control-plane probe with no modeled
    # request left represents the next outside-scope request's ping only; it
    # does not consume one of the six admission attempts.
    if state.breaker == "open":
        yield "breaker cooldown elapses and the circuit becomes half-open", replace(
            state,
            breaker="half-open",
        )
    elif state.breaker == "half-open" and not state.unstarted:
        yield "a later control-plane probe closes the half-open circuit", replace(
            state,
            breaker="closed",
            recovery_complete=True,
        )

    # Fallback writeback linearizes at the moment the dirty ZSET mapping is
    # snapshotted.  Entries admitted after that snapshot remain dirty for a
    # later sync in the real implementation because their version changes.
    if state.redis_syncing:
        if mutation == "lost-writeback":
            merged = 0
            action = "mutation: degraded writeback loses dirty fallback entries before Redis evaluation"
        else:
            merged = state.fallback_dirty
            action = "fallback writeback merges every dirty degraded reservation into Redis before evaluation"
        yield action, replace(
            state,
            redis_syncing=state.redis_syncing - 1,
            redis_evaluating=state.redis_evaluating + 1,
            fallback_dirty=state.fallback_dirty - merged,
            fallback_synced=state.fallback_synced + merged,
        )
        if not state.recovery_complete:
            yield "Redis timeout during fallback writeback opens the circuit", replace(
                _open_breaker(state),
                redis_syncing=state.redis_syncing - 1,
                to_fallback=state.to_fallback + 1,
            )

    # The Lua script is atomic.  Its capacity input is the distinct Redis
    # member count after successful writeback, never a fallback mirror copy.
    if state.redis_evaluating:
        if redis_count(state) < MAX_ATTEMPTS:
            yield "Redis Lua atomically observes capacity and reserves one unique member", replace(
                state,
                redis_evaluating=state.redis_evaluating - 1,
                redis_reserved=state.redis_reserved + 1,
            )
        else:
            yield "Redis Lua atomically rejects at the five-attempt threshold", replace(
                state,
                redis_evaluating=state.redis_evaluating - 1,
                rejected=state.rejected + 1,
            )
        if not state.recovery_complete:
            yield "Redis timeout before commit opens the circuit and releases this in-flight reservation", replace(
                _open_breaker(state),
                redis_evaluating=state.redis_evaluating - 1,
                to_fallback=state.to_fallback + 1,
            )

    # The mirror append happens before the in-flight reservation is released.
    # Collapsing those two adjacent steps is safe for an upper-bound proof:
    # the omitted intermediate state only double-counts and therefore rejects
    # more fallback requests, never fewer.
    if state.redis_reserved:
        yield "Redis success is mirrored locally before its in-flight reservation is released", replace(
            state,
            redis_reserved=state.redis_reserved - 1,
            admitted=state.admitted + 1,
            redis_mirrored=state.redis_mirrored + 1,
        )

    if state.to_fallback:
        yield from _fallback_outcomes(state, mutation)


def request_accounting_is_exact(state: RateCircuitState) -> bool:
    total = (
        state.unstarted
        + state.redis_syncing
        + state.redis_evaluating
        + state.redis_reserved
        + state.to_fallback
        + state.admitted
        + state.rejected
    )
    visible_entries = fallback_mirror_count(state)
    return total == REQUEST_COUNT and visible_entries == state.admitted


def strict_upper_bound(state: RateCircuitState) -> bool:
    return state.admitted <= MAX_ATTEMPTS


def terminal_work_releases_inflight_and_breaker_progresses(state: RateCircuitState) -> bool:
    terminal = state.admitted + state.rejected == REQUEST_COUNT
    if terminal:
        return inflight_count(state) == 0 and state.to_fallback == 0
    # The transition system has no stuttering self-loop.  Therefore any state
    # with unfinished modeled work must have at least one real successor.
    return any(True for _ in successors(state, mutation="none"))


def fmt(state: RateCircuitState) -> str:
    return (
        f"breaker={state.breaker}, recoveryComplete={state.recovery_complete}, "
        f"unstarted={state.unstarted}, syncing={state.redis_syncing}, evaluating={state.redis_evaluating}, "
        f"reserved={state.redis_reserved}, toFallback={state.to_fallback}, admitted={state.admitted}, "
        f"rejected={state.rejected}, redisCount={redis_count(state)}, redisMirrored={state.redis_mirrored}, "
        f"fallbackDirty={state.fallback_dirty}, fallbackSynced={state.fallback_synced}, "
        f"inflight={inflight_count(state)}, fallbackMirror={fallback_mirror_count(state)}"
    )


def _check(model: str, invariant: str, predicate, mutation: Mutation):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutation=mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        specs = [
            (
                "rate-limit-circuit-inflight-bound",
                "six concurrent requests admit at most five across Redis, fallback, outage, and recovery interleavings",
                strict_upper_bound,
            ),
            (
                "rate-limit-circuit-reservation-accounting",
                "every admitted attempt has exactly one fallback mirror entry and every request remains accounted for",
                request_accounting_is_exact,
            ),
            (
                "rate-limit-circuit-progress",
                "terminal work releases every in-flight reservation and unfinished work always has a progress transition",
                terminal_work_releases_inflight_and_breaker_progresses,
            ),
        ]
        return [(_check(model, invariant, predicate, "none"), fmt, "proved") for model, invariant, predicate in specs]

    mutations: list[tuple[Mutation, str, str]] = [
        (
            "no-inflight",
            "rate-limit-circuit-inflight-bound",
            "mutation without in-flight reservations admits a sixth concurrent request",
        ),
        (
            "lost-writeback",
            "rate-limit-circuit-inflight-bound",
            "mutation losing degraded writeback admits extra requests after Redis recovery",
        ),
    ]
    checks = []
    for mutation, model, invariant in mutations:
        checks.append((_check(model, invariant, strict_upper_bound, mutation), fmt, "counterexample"))
    return checks
