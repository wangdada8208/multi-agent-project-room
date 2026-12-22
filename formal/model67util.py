"""Shared compact case-table construction for Wave 124A model67 modules."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Hashable, Mapping

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from modelcheck import bfs_check


@dataclass(frozen=True)
class SourceCase:
    name: str
    invariant: str
    mutation_outcome: str
    fragments: tuple[str, ...]
    gap: int = 0


@dataclass(frozen=True)
class TransitionCase:
    path: str
    source: SourceCase
    initial: Hashable
    actions: tuple[str | tuple[str, ...], ...]
    step: Callable[[Hashable, str, bool], Hashable]
    expected: Hashable

    def run(self, model: str, *, mutate: bool):
        return run_transition_case(
            model, self.source, initial=self.initial, actions=self.actions,
            step=self.step, expected=self.expected, mutate=mutate,
        )


def run_transition_case(
    model: str,
    case: SourceCase,
    *,
    initial: Hashable,
    actions: tuple[str | tuple[str, ...], ...],
    step: Callable[[Hashable, str, bool], Hashable],
    expected: Hashable,
    mutate: bool,
):
    """Check an observable result over bounded production event sequences."""
    def successors(state):
        position, value = state
        if position < len(actions):
            choices = actions[position]
            for action in (choices,) if isinstance(choices, str) else choices:
                yield action, (position + 1, step(value, action, mutate))

    result = bfs_check(
        model=f"{model}/{case.name}-mutant" if mutate else model,
        invariant=case.invariant,
        initial=((0, initial),),
        successors=successors,
        holds=lambda state: state[0] < len(actions) or state[1] == expected,
    )
    return result, lambda state: repr(state[1]), "counterexample" if mutate else "proved"


@dataclass(frozen=True)
class _SourceCaseState:
    case: str
    terminal: bool = False
    facts: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    outcome: str = "pending"


def run_source_cases(
    model: str, groups: Mapping[str, tuple[SourceCase, ...]], *, mutate: bool
):
    """Run declarative cases whose source fragments also register as anchors."""
    entries = [case for group in groups.values() for case in group]
    order = tuple(case.name for case in entries)
    cases = boundary_cases(order, {
        case.name: (case.invariant, (case.invariant,), (case.mutation_outcome,))
        for case in entries
    })
    return run_case_boundary(
        model=model,
        initial=tuple(_SourceCaseState(name) for name in order),
        simulate=lambda name, mutation: declarative_outcome(cases, name, mutation),
        formatter=lambda state: f"{state.case}: {state.facts[0] if state.terminal else 'pending'}",
        specs=declarative_specs(cases, order),
        variants=declarative_variants(cases, order),
        mutate=mutate,
    )


def boundary_cases(order: tuple[str, ...], entries: Mapping[str, tuple[str, tuple[str, ...], tuple[str, ...]]]):
    """Build declarative terminal-boundary cases keyed by stable case name."""
    if set(entries) != set(order):
        missing = sorted(set(order) - set(entries))
        extra = sorted(set(entries) - set(order))
        raise ValueError(f"case table mismatch: missing={missing}, extra={extra}")
    cases = {}
    for case in order:
        invariant, expected_facts, mutant_facts = entries[case]
        mutation = f"{case}-boundary-broken"
        cases[case] = {
            "invariant": invariant,
            "mutation": mutation,
            "mutation_why": f"mutation breaks the anchored boundary: {invariant}",
            "expect": {"facts": tuple(expected_facts)},
            "normal": {
                "facts": tuple(expected_facts),
                "events": (f"{case}-ok",),
            },
            "mutant": {
                "facts": tuple(mutant_facts),
                "events": (f"mutation-{case}",),
            },
        }
    return cases
