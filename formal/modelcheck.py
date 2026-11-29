"""Small explicit-state model checker used by the Parlor formal models.

The checker is deliberately boring: breadth-first search over finite, hashable
states.  BFS is important because every violation reported by this suite is a
shortest counterexample in the modeled transition system, not merely a trace
found by random simulation.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Generic, Hashable, Iterable, TypeVar

S = TypeVar("S", bound=Hashable)
A = TypeVar("A", bound=Hashable)


@dataclass(frozen=True)
class Step(Generic[S, A]):
    action: A
    state: S


@dataclass(frozen=True)
class Violation(Generic[S, A]):
    invariant: str
    trace: tuple[Step[S, A], ...]
    state: S


@dataclass(frozen=True)
class CheckResult(Generic[S, A]):
    model: str
    invariant: str
    proved: bool
    states_explored: int
    transitions_explored: int
    max_depth: int
    violation: Violation[S, A] | None = None


def bfs_check(
    *,
    model: str,
    invariant: str,
    initial: Iterable[S],
    successors: Callable[[S], Iterable[tuple[A, S]]],
    holds: Callable[[S], bool],
    max_states: int = 250_000,
) -> CheckResult[S, A]:
    """Exhaustively check a safety invariant and return a shortest violation.

    ``successors`` must enumerate every atomic transition in the modeled
    interleaving semantics.  The function deliberately does not prune "boring"
    actions; only duplicate states are pruned.
    """
    start_states = tuple(initial)
    if not start_states:
        raise ValueError("at least one initial state is required")
    queue = deque(start_states)
    parent: dict[S, tuple[S, A] | None] = {state: None for state in start_states}
    depth: dict[S, int] = {state: 0 for state in start_states}
    transitions = 0
    first_bad: S | None = None

    while queue:
        state = queue.popleft()
        if not holds(state):
            first_bad = state
            break
        if len(parent) > max_states:
            raise RuntimeError(f"state budget {max_states} exhausted before proof completed")
        for action, nxt in successors(state):
            transitions += 1
            if nxt in parent:
                continue
            parent[nxt] = (state, action)
            depth[nxt] = depth[state] + 1
            queue.append(nxt)

    explored = len(parent)
    max_depth = max(depth.values(), default=0)
    if first_bad is None and not queue:
        return CheckResult(model, invariant, True, explored, transitions, max_depth)
    if first_bad is None:
        raise RuntimeError("BFS stopped unexpectedly before exhaustion")

    rev: list[Step[S, A]] = []
    cur = first_bad
    while True:
        link = parent[cur]
        if link is None:
            break
        prev, action = link
        rev.append(Step(action, cur))
        cur = prev
    rev.reverse()
    violation = Violation(invariant, tuple(rev), first_bad)
    return CheckResult(model, invariant, False, explored, transitions, max_depth, violation)


def render_trace(result: CheckResult[S, A], fmt_state: Callable[[S], str] = str) -> str:
    """Render a shortest counterexample in reviewer-readable form."""
    if result.violation is None:
        return ""
    lines = []
    for index, step in enumerate(result.violation.trace, 1):
        lines.append(f"{index}. {step.action}  →  {fmt_state(step.state)}")
    lines.append(f"violation-state: {fmt_state(result.violation.state)}")
    return "\n".join(lines)
