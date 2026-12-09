"""Shared case-boundary runner for the Wave 120A model63 modules.

The individual modules keep their own state shape, production grounding, and
invariants.  This helper only removes the repeated BFS plumbing: every case is
an explicit initial state, the boundary transition is atomic in the modeled
interleaving, and mutation runs must produce a shortest non-empty violation.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Callable, Hashable, Iterable, Mapping, TypeVar

from modelcheck import bfs_check

S = TypeVar("S", bound=Hashable)


def run_case_boundary(
    *,
    model: str,
    initial: tuple[S, ...],
    simulate: Callable[[str, str], Mapping[str, object]],
    formatter: Callable[[S], str],
    specs: tuple[tuple[str, Callable[[S], bool]], ...],
    variants: tuple[tuple[str, str, Callable[[S], bool]], ...],
    mutate: bool,
    action: str = "commit the modeled production boundary transition",
):
    """Run one atomic boundary transition for every modeled production case."""
    if not hasattr(initial[0], "case") or not hasattr(initial[0], "terminal"):
        raise TypeError("case-boundary states must expose case and terminal fields")

    def steps(state: S, mutation: str):
        if getattr(state, "terminal"):
            return ()
        return ((action, replace(state, **simulate(getattr(state, "case"), mutation))),)

    def check(name: str, pred: Callable[[S], bool], mutation: str = "none"):
        return bfs_check(
            model=model if mutation == "none" else f"{model}/{mutation}",
            invariant=name,
            initial=initial,
            successors=lambda state: steps(state, mutation),
            holds=pred,
        )

    if not mutate:
        return [(check(name, pred), formatter, "proved") for name, pred in specs]
    return [(check(name, pred, mutation), formatter, "counterexample") for mutation, name, pred in variants]
