"""Model 59 — Wave 111B paused-seat fail-closed write boundaries.

Grounding: both write paths in ``backend/app/helper/service_work_states.py``
authorize first, reject removed and paused seats with 409, and only then call
the ephemeral work-state store.  The model covers the human path and the
helper-token path independently.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave111b-paused-seat-human-helper-prewrite-failclosed-boundary"
CASES = (
    "user-active", "user-paused", "user-removed", "user-forbidden",
    "helper-active", "helper-paused", "helper-removed", "helper-wrong-binding",
    "helper-owner-inactive", "helper-owner-not-member",
)

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int = 0
    writes: int = 0
    stored_state: str = "working"
    events: tuple[str, ...] = ()

INITIAL = tuple(S(case) for case in CASES)


def _facts(case: str) -> tuple[str, bool, bool, bool, bool, bool]:
    path = "helper" if case.startswith("helper-") else "user"
    active = not case.endswith("paused")
    removed = case.endswith("removed")
    forbidden = case == "user-forbidden"
    wrong_binding = case == "helper-wrong-binding"
    owner_bad = case in {"helper-owner-inactive", "helper-owner-not-member"}
    return path, active, removed, forbidden, wrong_binding, owner_bad


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    path, active, removed, forbidden, wrong_binding, owner_bad = _facts(state.case)
    events = ["authorize"]
    status = 0
    writes = 0
    stored = state.stored_state

    if forbidden or owner_bad:
        status = 403
        events.append("authorization-rejected")
    elif wrong_binding and mutation != "wrong-binding-allowed":
        status = 404
        events.append("binding-rejected")
    elif removed:
        status = 409
        events.append("removed-rejected")
    elif not active and mutation not in {"allow-paused-user", "allow-paused-helper"}:
        status = 409
        events.append("paused-rejected-before-write")
    elif not active and ((path == "user" and mutation == "allow-paused-user") or (path == "helper" and mutation == "allow-paused-helper")):
        status = 204
        events.extend(("mutation-paused-write", "store-write"))
        writes = 1
        stored = "blocked"
    else:
        if mutation in {"skip-user-checks", "skip-helper-checks"}:
            events.append("mutation-checks-skipped")
        status = 204
        events.append("store-write")
        writes = 2 if mutation == "duplicate-write" else 1
        stored = "blocked"

    if mutation == "write-before-error" and status >= 400:
        events.insert(1, "mutation-write-before-error")
        writes = 1
        stored = "blocked"
    if mutation == "mutate-state-on-reject" and status >= 400:
        stored = "blocked"
    if mutation == "error-500" and status == 409:
        status = 500

    yield "run the ordered authorization and paused-seat write boundary", replace(
        state, terminal=True, status=status, writes=writes, stored_state=stored,
        events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"seat-write[{s.case}, status={s.status}, writes={s.writes}, stored={s.stored_state}]"


def user_paused_409_before_write(s: S) -> bool:
    return not s.terminal or s.case != "user-paused" or (s.status == 409 and s.writes == 0 and s.events.index("paused-rejected-before-write") >= 0)


def helper_paused_409_before_write(s: S) -> bool:
    return not s.terminal or s.case != "helper-paused" or (s.status == 409 and s.writes == 0 and "store-write" not in s.events)


def active_user_writes_once_after_checks(s: S) -> bool:
    return not s.terminal or s.case != "user-active" or (s.status == 204 and s.writes == 1 and s.events == ("authorize", "store-write"))


def active_helper_writes_once_after_checks(s: S) -> bool:
    return not s.terminal or s.case != "helper-active" or (s.status == 204 and s.writes == 1 and s.events == ("authorize", "store-write"))


def removed_never_writes(s: S) -> bool:
    return not s.terminal or not s.case.endswith("removed") or (s.status == 409 and s.writes == 0)


def wrong_helper_binding_never_writes(s: S) -> bool:
    return not s.terminal or s.case != "helper-wrong-binding" or (s.status == 404 and s.writes == 0)


def unauthorized_principal_never_writes(s: S) -> bool:
    return not s.terminal or s.case not in {"user-forbidden", "helper-owner-inactive", "helper-owner-not-member"} or (s.status == 403 and s.writes == 0)


def rejection_preserves_previous_state(s: S) -> bool:
    return not s.terminal or s.status < 400 or (s.writes == 0 and s.stored_state == "working")


def paused_rejection_is_conflict_not_server_error(s: S) -> bool:
    return not s.terminal or not s.case.endswith("paused") or s.status == 409


def rejection_never_precedes_a_store_write(s: S) -> bool:
    return not s.terminal or s.status < 400 or "mutation-write-before-error" not in s.events


SPECS = (
    ("human paused seats fail with 409 before any store write", user_paused_409_before_write),
    ("helper paused seats fail with 409 before any store write", helper_paused_409_before_write),
    ("authorized active human writes exactly once after checks", active_user_writes_once_after_checks),
    ("bound active helper writes exactly once after checks", active_helper_writes_once_after_checks),
    ("removed seats never reach the store", removed_never_writes),
    ("wrong helper bindings fail closed without a store write", wrong_helper_binding_never_writes),
    ("unauthorized principals never reach the store", unauthorized_principal_never_writes),
    ("rejected writes preserve the previous work state", rejection_preserves_previous_state),
    ("paused rejection is a conflict rather than a server error", paused_rejection_is_conflict_not_server_error),
    ("a rejected write never precedes or follows a store mutation", rejection_never_precedes_a_store_write),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("allow-paused-user", "mutation allowing a human paused-seat write resurrects paused work", user_paused_409_before_write),
        ("allow-paused-helper", "mutation allowing a helper paused-seat write resurrects paused work", helper_paused_409_before_write),
        ("duplicate-write", "mutation duplicating an active human write breaks single-write ordering", active_user_writes_once_after_checks),
        ("duplicate-write", "mutation duplicating an active helper write breaks single-write ordering", active_helper_writes_once_after_checks),
        ("write-before-error", "mutation writing before a removed-seat error mutates state despite rejection", removed_never_writes),
        ("wrong-binding-allowed", "mutation accepting a wrong helper binding crosses seat authority", wrong_helper_binding_never_writes),
        ("write-before-error", "mutation writing before authorization mutates state despite rejection", unauthorized_principal_never_writes),
        ("mutate-state-on-reject", "mutation changing state on rejection loses the pre-write fail-closed meaning", rejection_preserves_previous_state),
        ("error-500", "mutation converting paused conflicts to 500 hides a deterministic client boundary", paused_rejection_is_conflict_not_server_error),
        ("write-before-error", "mutation writing before an error violates rejection atomicity", rejection_never_precedes_a_store_write),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
