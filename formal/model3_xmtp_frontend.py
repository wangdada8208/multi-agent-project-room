"""Model 3 — frontend XMTP unlock/session/message visibility state machine.

App.tsx remounts the workspace by user and room. The session hook keeps
the startup deadline above that remount in a WeakMap keyed by unlock identity,
then by user. The message listener spends the same budget. Explicit retry
starts a new deadline; lock discards the unlock identity and the message epoch.

The time abstraction admits arbitrarily many instantaneous room switches.
While the page event loop runs, elapsed time must eventually advance. A
continuously connecting execution therefore requires a repeatable cycle with
a time-advance edge. In the reset mutation, room changes restore the budget
and make such a cycle reachable.
"""
from __future__ import annotations

from collections import deque
from typing import Iterable

from modelcheck import bfs_check, CheckResult, Step, Violation

ROOMS = ("roomA", "roomB")
GROUP_BOUND = {"roomA": True, "roomB": False}

FrontState = tuple[
    str,        # current room
    bool,       # private key unlocked
    bool,       # client object exists
    str,        # session: locked/connecting/ready/noGroup/notInGroup/error
    str | None, # retained history origin room; None means no plaintext history retained
    bool,       # an established listener or catch-up loop can still resolve
    int,        # remaining time steps in the continuous connection episode
]

STARTUP_BUDGET = 3
INITIAL: FrontState = ("roomA", False, False, "locked", None, False, 0)
TICK = "monotonic startup time advances"


def successors(
    state: FrontState, *, mutate: bool = False, reset_deadline: bool = False,
) -> Iterable[tuple[str, FrontState]]:
    room, key, client, session, history, async_pending, remaining = state

    if not key:
        yield "user unlocks the local identity", (room, True, False, "connecting", history, False, STARTUP_BUDGET)

    if key and session == "connecting":
        if remaining > 1:
            yield TICK, (room, key, client, session, history, async_pending, remaining - 1)
        else:
            yield "absolute XMTP deadline expires with a retryable error", (room, key, False, "error", history, False, 0)
        if GROUP_BOUND[room]:
            yield "client creation and group sync succeed", (room, key, True, "ready", history, True, 0)
        else:
            yield "client creation completes without a bound group", (room, key, True, "noGroup", history, False, 0)

    if key and session in ("error", "noGroup"):
        yield "user explicitly retries or binds a group", (room, key, False, "connecting", history, False, STARTUP_BUDGET)

    if key and session == "ready":
        yield "a message for the current group is decrypted", (room, key, client, session, room, async_pending, remaining)

    if key:
        yield "user presses immediate lock", (
            room, False, False, "locked", history if mutate else None, async_pending if mutate else False, 0,
        )

    if not key and async_pending and mutate:
        yield "a late stream or catch-up message resolves after lock", (room, key, client, session, history or room, True, 0)

    other = "roomB" if room == "roomA" else "roomA"
    if mutate:
        yield "switch rooms without resetting retained history (mutation)", (
            other, key, client, session, history, async_pending, remaining,
        )
    elif not key:
        yield "switch rooms while locked", (other, key, False, "locked", None, False, 0)
    elif session in ("connecting", "error") and not reset_deadline:
        yield "switch rooms and keep the absolute deadline", (other, key, False, session, None, False, remaining)
    else:
        action = "switch rooms and reset the startup deadline (mutation)" if reset_deadline else "switch rooms after connection settled"
        yield action, (other, key, False, "connecting", None, False, STARTUP_BUDGET)


def retained_message_is_in_current_room(state: FrontState) -> bool:
    room, _key, _client, _session, history, _async_pending, _remaining = state
    return history is None or history == room


def lock_hides_decrypted_history(state: FrontState) -> bool:
    room, key, _client, _session, history, _async_pending, _remaining = state
    return key or history != room


def fmt(state: FrontState) -> str:
    room, key, client, session, history, async_pending, remaining = state
    return (
        f"room={room}, keyUnlocked={key}, client={client}, session={session}, "
        f"retainedHistoryFrom={history}, asyncPending={async_pending}, remainingTicks={remaining}"
    )


def connecting_progress_proof(mutate: bool = False) -> CheckResult[FrontState, str]:
    """Find a time-divergent cycle in the continuously connecting subgraph."""
    path: dict[FrontState, tuple[Step[FrontState, str], ...]] = {INITIAL: ()}
    outgoing: dict[FrontState, list[Step[FrontState, str]]] = {}
    queue = deque([INITIAL])
    while queue:
        state = queue.popleft()
        outgoing[state] = []
        for action, next_state in successors(state, reset_deadline=mutate):
            step = Step(action, next_state)
            outgoing[state].append(step)
            if next_state not in path:
                path[next_state] = (*path[state], step)
                queue.append(next_state)

    violation = None
    for start, edges in outgoing.items():
        for tick in (step for step in edges if step.action == TICK):
            candidates = deque([(tick.state, (tick,))])
            seen = {tick.state}
            while candidates:
                state, cycle = candidates.popleft()
                if state == start:
                    trace = (*path[start], *cycle)
                    if violation is None or len(trace) < len(violation.trace):
                        violation = Violation("repeatable connecting cycle with elapsed time", trace, state)
                    break
                for step in outgoing[state]:
                    if step.state[3] == "connecting" and step.state not in seen:
                        seen.add(step.state)
                        candidates.append((step.state, (*cycle, step)))

    return CheckResult(
        "xmtp-frontend-session",
        "no UI path remains continuously connecting forever under rapid room switching",
        violation is None,
        len(path),
        sum(map(len, outgoing.values())),
        0,
        violation,
    )


def run_checks(*, mutate: bool = False):
    checks = []
    isolation = bfs_check(
        model="xmtp-frontend-session",
        invariant="decrypted history shown in a room originated in that same room",
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutate=mutate),
        holds=retained_message_is_in_current_room,
    )
    checks.append((isolation, fmt, "counterexample" if mutate else "proved"))

    lock = bfs_check(
        model="xmtp-frontend-session",
        invariant="after immediate lock, decrypted history is no longer visible in the room",
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutate=mutate),
        holds=lock_hides_decrypted_history,
    )
    checks.append((lock, fmt, "counterexample" if mutate else "proved"))

    progress = connecting_progress_proof(mutate=mutate)
    checks.append((progress, fmt, "counterexample" if mutate else "proved"))
    return checks
