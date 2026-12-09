"""Shared declarative case tables for the Wave 122A model65 modules."""
from __future__ import annotations

from typing import Any, Callable, Hashable, Mapping, TypeVar

S = TypeVar("S", bound=Hashable)


def case_predicate(case: str, expected: Mapping[str, object]) -> Callable[[S], bool]:
    """Build the safety predicate for one terminal production-boundary case."""
    items = tuple(expected.items())

    def predicate(state: S) -> bool:
        if not getattr(state, "terminal") or getattr(state, "case") != case:
            return True
        return all(getattr(state, key) == value for key, value in items)

    return predicate


def declarative_outcome(cases: Mapping[str, Mapping[str, Any]], case: str, mutation: str) -> dict[str, object]:
    """Return the atomic normal or mutated terminal fact vector for a case."""
    spec = cases[case]
    outcome = dict(spec["normal"])
    if mutation == spec["mutation"]:
        outcome.update(spec["mutant"])
    outcome["terminal"] = True
    outcome["outcome"] = "mutation" if mutation == spec["mutation"] else "done"
    return outcome


def declarative_specs(cases: Mapping[str, Mapping[str, Any]], order: tuple[str, ...]):
    """Build proof specs in case order from declarative terminal expectations."""
    return tuple(
        (cases[case]["invariant"], case_predicate(case, cases[case]["expect"]))
        for case in order
    )


def declarative_variants(cases: Mapping[str, Mapping[str, Any]], order: tuple[str, ...]):
    """Build mutation specs in case order from declarative terminal expectations."""
    return tuple(
        (cases[case]["mutation"], cases[case]["mutation_why"], case_predicate(case, cases[case]["expect"]))
        for case in order
    )
