"""Shared compact case-table construction for Wave 124A model67 modules."""
from __future__ import annotations

from typing import Mapping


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
