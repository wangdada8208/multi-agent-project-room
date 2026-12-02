"""Model 2 — rate-limit failover and ephemeral seat work-state convergence.

Grounding (real code, commit 2d1bef3):
- Redis uses one Lua check/reserve script so concurrent requests in the shared
  store cannot both pass a stale count: backend/app/auth/rate_limit.py:58-103.
- Production/distributed authentication admission is fail-closed when shared
  Redis is unavailable or uncertain: backend/app/auth/rate_limit.py raises a
  503 with Retry-After instead of admitting through private process memory.
- The bounded per-process fallback remains only as the development/test
  mutation surface: backend/app/auth/rate_limit.py keeps private buckets and
  merges them before a Redis write in non-production mode.
- Work states are only an enum + server-assigned timestamp:
  backend/app/helper/work_state.py:24-29 and 61-80.  Explicit ``idle`` is a
  timestamped tombstone with the same TTL: 133-137 and 324-349.  Dirty mirror
  writeback compares the server timestamps and adopts the newer record:
  248-297.
- The reporter sends exactly ``{"work_state": state}``:
  workers/xmtp-member/src/helper/workStateReporter.ts:105-123.
"""
from __future__ import annotations

from typing import Iterable

from modelcheck import bfs_check

MAX_ATTEMPTS = 5
WORKERS = 2

RateState = tuple[
    bool,       # redis_up
    bool,       # outage_already_happened (one outage/recovery cycle is modeled)
    int,        # shared Redis reservation count in the fixed window
    tuple[int, int],  # per-worker mirror entries created while Redis served them
    tuple[int, int],  # per-worker fallback-only entries during the outage
    int,        # total admitted requests in the window
]

RATE_INITIAL: RateState = (True, False, 0, (0, 0), (0, 0), 0)


def rate_successors(state: RateState, *, allow_outage: bool, mutate: bool = False) -> Iterable[tuple[str, RateState]]:
    redis_up, outage_done, shared, mirrored, fallback, admitted = state
    if allow_outage and redis_up and not outage_done:
        yield "Redis outage opens the circuit breaker", (False, True, shared, mirrored, fallback, admitted)
    if allow_outage and not redis_up:
        # Recovery merges fallback-only entries.  Entries mirrored while Redis
        # served the original write are already present in Redis and therefore
        # are not counted twice.
        merged = min(10, shared + sum(fallback))
        yield "Redis recovers and fallback reservations are merged", (True, outage_done, merged, mirrored, fallback, admitted)

    if admitted >= 10:
        return
    for worker in range(WORKERS):
        name = f"worker{worker + 1}"
        if redis_up:
            # In the mutation the atomic threshold guard is removed.  Real code
            # reaches the Lua script, whose ZCARD test is atomic with ZADD.
            shared_has_room = mutate or shared < MAX_ATTEMPTS
            if shared_has_room:
                new_mirrored = list(mirrored)
                new_mirrored[worker] += 1
                yield f"{name} request is reserved atomically in Redis", (
                    redis_up, outage_done, shared + 1, tuple(new_mirrored), fallback, admitted + 1,
                )
            else:
                yield f"{name} request is rejected by the shared limiter", state
        else:
            if not mutate:
                # The real distributed path closes admission while the shared
                # reservation result is unknown.  The self-loop models a 503:
                # the client may retry, but no attempt budget is consumed.
                yield f"{name} request is rejected fail-closed with 503", state
                continue
            local_total = mirrored[worker] + fallback[worker]
            if local_total < MAX_ATTEMPTS:
                new_fallback = list(fallback)
                new_fallback[worker] += 1
                yield f"mutation: {name} request is admitted by its private fallback bucket", (
                    redis_up, outage_done, shared, mirrored, tuple(new_fallback), admitted + 1,
                )
            else:
                yield f"mutation: {name} request is rejected by its private fallback bucket", state


def rate_limit_respected(state: RateState) -> bool:
    return state[5] <= MAX_ATTEMPTS


def fmt_rate(state: RateState) -> str:
    redis_up, outage_done, shared, mirrored, fallback, admitted = state
    return (
        f"redis={'up' if redis_up else 'down'}, outageDone={outage_done}, shared={shared}, "
        f"mirror={mirrored[0]}/{mirrored[1]}, fallback={fallback[0]}/{fallback[1]}, admitted={admitted}"
    )


# ---------------------------------------------------------------------------
# Seat work-state convergence.  This is the smallest faithful deployment:
# worker helper process W and owner/web process O are separate Hub processes.
# Redis is down while both write, then recovers.  ``idle`` is a durable,
# timestamped tombstone, so failover writeback is ordered by causality rather
# than by process flush order.
# ---------------------------------------------------------------------------

WorkState = tuple[
    bool,  # worker_dirty_working: W holds dirty working t1 in its mirror
    bool,  # owner_dirty_idle: O holds dirty idle t2 in its mirror
    bool,  # redis_up
    str,   # remote_state: "empty", "working", or the newer "idle" tombstone
    bool,  # worker_synced
    bool,  # owner_synced
]

WORK_INITIAL: WorkState = (False, False, False, "empty", False, False)


def work_successors(state: WorkState, *, mutate: bool = False) -> Iterable[tuple[str, WorkState]]:
    worker_dirty, owner_dirty, redis_up, remote_state, worker_synced, owner_synced = state

    # Causality is fixed: worker's working report starts first, then the owner
    # marks the seat idle.  That is what makes the worker report stale.
    if not redis_up and not worker_dirty and not worker_synced and remote_state == "empty":
        yield "worker helper writes working while Redis is down", (
            True, owner_dirty, redis_up, remote_state, worker_synced, owner_synced,
        )
    if not redis_up and worker_dirty and not owner_dirty and not owner_synced:
        yield "owner writes the newer explicit idle while Redis is down", (
            worker_dirty, True, redis_up, remote_state, worker_synced, owner_synced,
        )
    if not redis_up and owner_dirty:
        yield "Redis recovers", (worker_dirty, owner_dirty, True, remote_state, worker_synced, owner_synced)

    if redis_up and owner_dirty and not owner_synced:
        if mutate:
            # Mutation restores the old DELETE representation: no comparable
            # idle tombstone is left behind for the worker process to see.
            new_remote = "empty"
            action = "mutation: owner process syncs idle by deleting the Redis key"
        else:
            # The tombstone write is timestamped t2.  It therefore wins even if
            # the worker's older t1 working entry reached Redis first.
            new_remote = "idle"
            action = "owner process syncs the newer idle tombstone"
        yield action, (worker_dirty, False, redis_up, new_remote, worker_synced, True)

    if redis_up and worker_dirty and not worker_synced:
        if mutate:
            new_remote = "working"
        elif remote_state == "idle":
            # The newer idle tombstone wins the timestamp comparison, so the
            # stale working entry is rejected and the remote value is adopted.
            new_remote = "idle"
        else:
            # If the worker flushes first its older entry is visible only until
            # the newer idle tombstone flush above overwrites it.
            new_remote = "working"
        yield "worker process syncs its dirty working entry after recovery", (
            False, owner_dirty, redis_up, new_remote, True, owner_synced,
        )


def idle_stays_idle_after_failover(state: WorkState) -> bool:
    worker_dirty, owner_dirty, redis_up, remote_state, worker_synced, owner_synced = state
    quiesced = redis_up and worker_synced and owner_synced and not worker_dirty and not owner_dirty
    return not (quiesced and remote_state == "working")


def fmt_work(state: WorkState) -> str:
    worker_dirty, owner_dirty, redis_up, remote_state, worker_synced, owner_synced = state
    return (
        f"workerDirtyWorking={worker_dirty}, ownerDirtyIdle={owner_dirty}, redis={'up' if redis_up else 'down'}, "
        f"remoteState={remote_state}, workerSynced={worker_synced}, ownerSynced={owner_synced}"
    )


def run_checks(*, mutate: bool = False):
    checks = []

    redis_only = bfs_check(
        model="rate-limiter-redis-shared",
        invariant="two concurrent workers together admit at most five attempts while Redis is authoritative",
        initial=(RATE_INITIAL,),
        successors=lambda s: rate_successors(s, allow_outage=False, mutate=mutate),
        holds=rate_limit_respected,
    )
    checks.append((redis_only, fmt_rate, "counterexample" if mutate else "proved"))

    outage = bfs_check(
        model="rate-limiter-outage-fallback",
        invariant="two workers together admit at most five attempts across outage and recovery",
        initial=(RATE_INITIAL,),
        successors=lambda s: rate_successors(s, allow_outage=True, mutate=mutate),
        holds=rate_limit_respected,
    )
    checks.append((outage, fmt_rate, "counterexample" if mutate else "proved"))

    work = bfs_check(
        model="seat-work-state-failover",
        invariant="a newer explicit idle is never resurrected to working after failover writeback",
        initial=(WORK_INITIAL,),
        successors=lambda s: work_successors(s, mutate=mutate),
        holds=idle_stays_idle_after_failover,
    )
    checks.append((work, fmt_work, "counterexample" if mutate else "proved"))
    return checks
