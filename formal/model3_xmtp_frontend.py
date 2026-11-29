"""Model 3 — frontend XMTP unlock/session/message visibility state machine.

Grounding (real code, commit 2d1bef3):
- Route remounts the whole room page for each user+room pair:
  frontend/src/App.tsx:43.
- Lock clears the private key and reducer state, but not message history:
  frontend/src/hooks/room/useXmtpSession.ts:84-89;
  frontend/src/lib/xmtpUnlockSession.ts:46-53.
- Client creation has a real 15s timeout/cancel path:
  frontend/src/hooks/room/useXmtpSession.ts:101-129 and
  frontend/src/lib/xmtpLocalIdentity.ts:291-340.
- Listener sync/open uses a shared 15s deadline and closes on failure:
  frontend/src/hooks/room/useXmtpMessages.ts:62-81 and 113-127.
- Message history is retained in React state and returned whenever its groupId
  matches: frontend/src/hooks/room/useXmtpMessages.ts:18-20, 50-59, 138-140.
- Display derivation does not check lock/session state:
  frontend/src/hooks/room/useRoomWorkspace.ts:131-136; MessageList is rendered
  unconditionally at frontend/src/pages/RoomPage.tsx:313-318.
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
]

INITIAL: FrontState = ("roomA", False, False, "locked", None)


def successors(state: FrontState, *, mutate: bool = False) -> Iterable[tuple[str, FrontState]]:
    room, key, client, session, history = state

    if not key:
        yield "user unlocks the local identity", (room, True, False, "connecting", history)

    if key and session == "connecting":
        # Both client creation and listener sync have timeout transitions in
        # the real implementation.  Success chooses the group-dependent branch.
        yield "15 second XMTP deadline expires and produces a retryable error", (
            room, key, False, "error", history,
        )
        if GROUP_BOUND[room]:
            yield "client creation and group sync succeed", (room, key, True, "ready", history)
        else:
            yield "client creation succeeds but the room has no bound group", (room, key, True, "noGroup", history)

    if key and session == "error":
        yield "user retries after an error", (room, key, False, "connecting", history)

    if key and session == "ready":
        yield "an encrypted message for the current group is decrypted into history", (
            room, key, client, session, room,
        )

    if key and session == "noGroup" and room == "roomB":
        # Manual bind/retry is represented abstractly: after binding, the next
        # sync pass either succeeds or times out through the connecting state.
        yield "owner binds a group and reconnects", (room, key, False, "connecting", history)

    if key:
        # This is the crucial real-code shape: no message-history clear occurs
        # in lock().  The client close is asynchronous and irrelevant to the
        # already-decrypted React state.
        yield "user presses immediate lock", (room, False, False, "locked", history)

    other = "roomB" if room == "roomA" else "roomA"
    if mutate:
        # Mutation: remove the route-remount/history-reset guard.  The checker
        # must catch cross-room plaintext visibility; this proves non-vacuity.
        yield "switch rooms without remounting the room page (mutation)", (
            other, key, client, session, history,
        )
    else:
        # App.tsx keys RoomPage by user+room.  React state, including message
        # history and the client object, is discarded.  A still-unlocked key is
        # restored by the new mount, so a fresh connection starts.
        yield "switch rooms; keyed remount discards per-room React state", (
            other, key, False, "connecting" if key else "locked", None,
        )


def retained_message_is_in_current_room(state: FrontState) -> bool:
    room, _key, _client, _session, history = state
    return history is None or history == room


def lock_hides_decrypted_history(state: FrontState) -> bool:
    room, key, _client, _session, history = state
    return key or history != room


def fmt(state: FrontState) -> str:
    room, key, client, session, history = state
    return f"room={room}, keyUnlocked={key}, client={client}, session={session}, retainedHistoryFrom={history}"


def connecting_progress_proof(mutate: bool = False) -> CheckResult[FrontState, str]:
    """Finite structural liveness check for connecting episodes.

    Safety model checking alone cannot express "eventually".  For this small
    machine we additionally verify two finite facts over the reachable graph:
    every connecting state has a timeout edge, and the connecting-only subgraph
    is acyclic.  Under the standard fairness assumption that a continuously
    enabled timeout eventually fires, no execution can remain continuously in
    connecting forever.  Retries may re-enter connecting, but only after the
    UI has first reached error rather than being stuck in a loading state.
    """
    seen = {INITIAL}
    queue = deque([INITIAL])
    edges: list[tuple[FrontState, str, FrontState]] = []
    while queue:
        state = queue.popleft()
        for action, nxt in successors(state, mutate=mutate):
            edges.append((state, action, nxt))
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)

    connecting = {state for state in seen if state[3] == "connecting"}
    timeout_ok = all(
        any(src == state and "deadline expires" in action for src, action, _ in edges)
        for state in connecting
    )
    graph: dict[FrontState, list[FrontState]] = {state: [] for state in connecting}
    for src, _action, dst in edges:
        if src in connecting and dst in connecting:
            graph[src].append(dst)

    visiting: set[FrontState] = set()
    visited: set[FrontState] = set()
    cyclic = False

    def dfs(node: FrontState) -> None:
        nonlocal cyclic
        if node in visiting:
            cyclic = True
            return
        if node in visited:
            return
        visiting.add(node)
        for nxt in graph.get(node, []):
            dfs(nxt)
        visiting.remove(node)
        visited.add(node)

    for node in connecting:
        dfs(node)

    proved = timeout_ok and not cyclic
    violation = None
    if not proved:
        # Find a shortest positive-length cycle inside the connecting-only
        # subgraph, then prefix it with a shortest reachability path.  Such a
        # cycle is a valid infinite execution: rapid remounts keep cancelling
        # the old deadline and starting a fresh one before it can fire.
        outgoing: dict[FrontState, list[tuple[str, FrontState]]] = {}
        for src, action, dst in edges:
            if src in connecting and dst in connecting:
                outgoing.setdefault(src, []).append((action, dst))

        shortest_prefix: dict[FrontState, list[Step[FrontState, str]]] = {INITIAL: []}
        prefix_queue = deque([INITIAL])
        while prefix_queue:
            node = prefix_queue.popleft()
            for action, nxt in successors(node, mutate=mutate):
                if nxt not in shortest_prefix:
                    shortest_prefix[nxt] = shortest_prefix[node] + [Step(action, nxt)]
                    prefix_queue.append(nxt)

        best_start: FrontState | None = None
        best_cycle: list[Step[FrontState, str]] | None = None
        best_total: int | None = None
        for start in connecting:
            queue = deque([(start, [])])
            seen_local = {start}
            while queue:
                node, path = queue.popleft()
                for action, nxt in outgoing.get(node, []):
                    if nxt == start and path:
                        cycle = path + [Step(action, nxt)]
                        total = len(shortest_prefix.get(start, [])) + len(cycle)
                        if best_total is None or total < best_total:
                            best_start, best_cycle, best_total = start, cycle, total
                        continue
                    if nxt not in seen_local:
                        seen_local.add(nxt)
                        queue.append((nxt, path + [Step(action, nxt)]))

        if best_start is not None and best_cycle is not None:
            prefix = shortest_prefix.get(best_start, [])
            cycle_trace = tuple(prefix + best_cycle)
            violation = Violation(
                "repeatable connecting cycle",
                cycle_trace,
                cycle_trace[-1].state if cycle_trace else INITIAL,
            )

    return CheckResult(
        "xmtp-frontend-session",
        "no UI path remains continuously connecting forever under rapid room switching",
        proved,
        len(seen),
        len(edges),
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
    checks.append((lock, fmt, "counterexample"))

    progress = connecting_progress_proof(mutate=mutate)
    checks.append((progress, fmt, "counterexample"))
    return checks
