"""Model 59 — Wave 111B ordering integer schema boundaries.

Grounding: ``backend/app/helper/work_state.py`` and
``backend/app/activity/workstream.py`` accept epoch/seq only as a paired,
positive, exact-integer ordering bounded by ``2**53 - 1``.  The Redis Lua
comparison treats the decimal strings as arbitrary-precision decimal integers
(length first, then lexicographic digits), avoiding JavaScript/Lua floating
rounding at the boundary.
"""
from __future__ import annotations

from dataclasses import replace, dataclass
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave111b-ordering-paired-safe-integer-schema-boundary"
MAXI = 2**53 - 1

CASES = (
    "valid-small", "valid-max", "legacy-absent", "epoch-only", "seq-only",
    "zero", "negative", "bool", "float", "text", "over-max",
    "stored-valid", "stored-extra", "stored-half", "stored-overmax",
    "epoch-dominance", "lua-length-order",
)

# epoch-kind, epoch, seq-kind, seq for input-shaped cases.
INPUT = {
    "valid-small": ("int", 7, "int", 9),
    "valid-max": ("int", MAXI, "int", MAXI),
    "legacy-absent": ("none", None, "none", None),
    "epoch-only": ("int", 7, "none", None),
    "seq-only": ("none", None, "int", 9),
    "zero": ("int", 0, "int", 1),
    "negative": ("int", -1, "int", 1),
    "bool": ("bool", True, "int", 1),
    "float": ("float", 1.5, "int", 1),
    "text": ("text", "7", "int", 1),
    "over-max": ("int", MAXI + 1, "int", 1),
}

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    accepted: bool = False
    ordering: tuple[object, object] | None = None
    stored_keys: tuple[str, ...] = ()
    stored_accepted: bool = False
    comparison: str = ""
    events: tuple[str, ...] = ()

INITIAL = tuple(S(case) for case in CASES)


def _valid_scalar(kind: str, value: object, mutation: str) -> bool:
    if kind == "none":
        return True
    if kind != "int" or type(value) is not int:
        return mutation == "accept-wrong-type"
    assert isinstance(value, int)
    if value <= 0:
        return mutation == "accept-zero-negative"
    if value > MAXI:
        return mutation == "accept-overmax"
    if value == MAXI and mutation == "reject-max-boundary":
        return False
    return True


def _validate_input(case: str, mutation: str) -> tuple[bool, tuple[int, int] | None]:
    ek, ev, sk, sv = INPUT[case]
    missing = (ek == "none") != (sk == "none")
    if missing and mutation != "accept-unpaired":
        return False, None
    if not (_valid_scalar(ek, ev, mutation) and _valid_scalar(sk, sv, mutation)):
        return False, None
    if ek == sk == "none":
        return (True, (1, 1)) if mutation == "synthesize-ordering" else (True, None)
    return True, (ev, sv)  # mutation mode can expose the rejected raw shape


def _stored_shape(case: str, mutation: str) -> tuple[bool, tuple[str, ...]]:
    if case == "stored-valid":
        keys = ("work_state", "updated_at", "epoch", "seq")
    elif case == "stored-extra":
        keys = ("work_state", "updated_at", "epoch", "seq", "payload")
    elif case == "stored-half":
        keys = ("work_state", "updated_at", "epoch")
    else:
        keys = ("work_state", "updated_at", "epoch", "seq")
    exact = keys in (
        ("work_state", "updated_at"),
        ("work_state", "updated_at", "epoch", "seq"),
    )
    if case == "stored-overmax":
        exact = mutation == "accept-overmax"
    if mutation == "add-extra-key" and case == "stored-valid":
        keys += ("payload",)
        exact = mutation == "accept-malformed-stored"
    return exact or mutation == "accept-malformed-stored", keys


def _numstr_lt(left: int, right: int, mutation: str) -> bool:
    if mutation == "lua-float-round":
        # The broken alternative first passes through a binary float.  At this
        # boundary two distinct decimal inputs can collapse to the same float.
        return float(left) < float(right) and float(left) != float(right)
    a, b = str(left), str(right)
    return (len(a), a) < (len(b), b)


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    case = state.case
    if case in INPUT:
        accepted, ordering = _validate_input(case, mutation)
        yield "validate the boundary ordering schema", replace(
            state, terminal=True, accepted=accepted, ordering=ordering,
            events=("schema-validated",) if accepted else ("schema-rejected",),
        )
        return
    if case.startswith("stored-"):
        accepted, keys = _stored_shape(case, mutation)
        yield "parse the stored ordering envelope shape", replace(
            state, terminal=True, stored_accepted=accepted, stored_keys=keys,
            events=("stored-accepted",) if accepted else ("stored-rejected",),
        )
        return
    if case == "epoch-dominance":
        remote = (9, MAXI)
        candidate = (10, 1)
        if mutation == "seq-dominates":
            outcome = "stale" if candidate[1] < remote[1] else "newer"
        else:
            outcome = "newer" if candidate > remote else "stale"
        yield "compare candidate and remote lane ordering", replace(
            state, terminal=True, comparison=outcome, events=("ordering-compared",),
        )
        return
    low, high = MAXI + 1, MAXI + 2
    lt = _numstr_lt(low, high, mutation)
    equal_rounded = mutation == "lua-float-round"
    outcome = "ordered" if lt and not equal_rounded else "collapsed"
    yield "compare boundary decimal strings inside the Lua ordering rule", replace(
        state, terminal=True, comparison=outcome, events=("lua-numstr-compared",),
    )


def fmt(state: S) -> str:
    return f"ordering[{state.case}, accepted={state.accepted or state.stored_accepted}, ordering={state.ordering}, comparison={state.comparison or '-'}]"


def pairs_complete_or_absent(s: S) -> bool:
    if not s.terminal or s.case not in INPUT or not s.accepted:
        return True
    return (s.case in {"epoch-only", "seq-only"}) is False and (s.ordering is None) == (s.case == "legacy-absent")


def positive_only(s: S) -> bool:
    if not s.terminal or s.case not in {"zero", "negative"}:
        return True
    return not s.accepted


def exact_integer_type_only(s: S) -> bool:
    if not s.terminal or s.case not in {"bool", "float", "text"}:
        return True
    return not s.accepted


def max_safe_upper_bound(s: S) -> bool:
    if not s.terminal or s.case != "over-max":
        return True
    return not s.accepted


def exact_max_is_accepted(s: S) -> bool:
    if not s.terminal or s.case != "valid-max":
        return True
    return s.accepted and s.ordering == (MAXI, MAXI)


def legacy_absent_is_valid_without_ordering(s: S) -> bool:
    if not s.terminal or s.case != "legacy-absent":
        return True
    return s.accepted and s.ordering is None


def stored_shape_is_closed(s: S) -> bool:
    if not s.terminal or s.case not in {"stored-valid", "stored-extra", "stored-half", "stored-overmax"}:
        return True
    if s.case == "stored-valid":
        return s.stored_accepted and set(s.stored_keys) == {"work_state", "updated_at", "epoch", "seq"}
    return not s.stored_accepted


def malformed_stored_ordering_fails_closed(s: S) -> bool:
    if not s.terminal or s.case not in {"stored-extra", "stored-half"}:
        return True
    return not s.stored_accepted and "stored-rejected" in s.events


def epoch_dominates_sequence(s: S) -> bool:
    if not s.terminal or s.case != "epoch-dominance":
        return True
    return s.comparison == "newer"


def decimal_strings_do_not_round_at_boundary(s: S) -> bool:
    if not s.terminal or s.case != "lua-length-order":
        return True
    return s.comparison == "ordered"


SPECS = (
    ("ordering pairs are complete or wholly absent", pairs_complete_or_absent),
    ("ordering integers are positive", positive_only),
    ("ordering integers reject bool float and decimal text", exact_integer_type_only),
    ("ordering integers never exceed the max safe boundary", max_safe_upper_bound),
    ("the exact max safe integer pair remains acceptable", exact_max_is_accepted),
    ("legacy absent ordering remains valid without materializing ordering", legacy_absent_is_valid_without_ordering),
    ("stored ordered payloads use a closed four key shape", stored_shape_is_closed),
    ("malformed stored ordering shapes fail closed", malformed_stored_ordering_fails_closed),
    ("epoch comparison dominates sequence comparison", epoch_dominates_sequence),
    ("decimal string ordering does not round at the max boundary", decimal_strings_do_not_round_at_boundary),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("accept-unpaired", "mutation accepting half an ordering pair breaks lane comparability", pairs_complete_or_absent),
        ("accept-zero-negative", "mutation accepting nonpositive ordering permits replay before the lane start", positive_only),
        ("accept-wrong-type", "mutation accepting bool float or text ordering widens the exact integer schema", exact_integer_type_only),
        ("accept-overmax", "mutation accepting values above 2^53-1 admits rounding-prone ordering", max_safe_upper_bound),
        ("reject-max-boundary", "mutation rejecting the exact max boundary makes valid helper writes fail", exact_max_is_accepted),
        ("synthesize-ordering", "mutation inventing ordering for legacy writes corrupts mixed-version lanes", legacy_absent_is_valid_without_ordering),
        ("add-extra-key", "mutation adding payload keys breaks the closed stored envelope", stored_shape_is_closed),
        ("accept-malformed-stored", "mutation accepting malformed stored ordering bypasses fail-closed parsing", malformed_stored_ordering_fails_closed),
        ("seq-dominates", "mutation letting seq dominate epoch accepts cross-epoch regressions", epoch_dominates_sequence),
        ("lua-float-round", "mutation comparing through floats collapses distinct boundary integers", decimal_strings_do_not_round_at_boundary),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
