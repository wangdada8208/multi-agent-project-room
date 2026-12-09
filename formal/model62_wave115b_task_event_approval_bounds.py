"""Model 62 — Wave 115B task listing, event sequence, and approval lookup bounds.

Grounding: Wave 115B keeps human task-list authorization in the SQL join so
visible rows do not pay per-row room/permission rereads, keeps agent rows behind
`check_task`, validates approval task links with one direct room lookup instead
of the expiry-scanning task manager, and treats signed-int4 event sequence
limits as part of the atomic append boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave115b-task-event-approval-boundary"
MAX_SEQ = 2**31 - 1
CASES = (
    "human-list-three-visible",
    "agent-list-one-hidden",
    "approval-valid-task",
    "approval-missing-task",
    "approval-wrong-room",
    "eventseq-explicit-one",
    "eventseq-explicit-max",
    "eventseq-zero",
    "eventseq-overflow-int",
    "eventseq-bool",
    "eventseq-float",
    "eventseq-text",
    "append-at-max",
    "append-below-max",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    visible_rows: int = 0
    room_rereads: int = 0
    permission_rereads: int = 0
    task_checks: int = 0
    accepted: bool = False
    rejected: bool = False
    before_sql: bool = False
    direct_task_lookups: int = 0
    expiry_scans: int = 0
    next_seq: int = 0
    final_seq: int = 0
    atomic: bool = True
    duplicate_seq: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _sim(case: str, mutation: str) -> dict:
    e: list[str] = []
    if case == "human-list-three-visible":
        bad = mutation == "human-reread-per-row"
        e.append("sql-active-room-role-join-selects-transport-once")
        if bad: e.append("mutation-reread-room-and-permission-per-row")
        return dict(terminal=True, outcome="listed", visible_rows=3,
                    room_rereads=3 if bad else 0, permission_rereads=3 if bad else 0,
                    events=tuple(e))
    if case == "agent-list-one-hidden":
        bad = mutation == "skip-agent-task-check"
        e.append("agent-row-passes-through-check-task" if not bad else "mutation-sql-prefilter-alone-authorizes-agent")
        return dict(terminal=True, outcome="listed" if bad else "filtered",
                    visible_rows=1 if bad else 0, task_checks=0 if bad else 1,
                    events=tuple(e))
    if case.startswith("approval-"):
        valid = case == "approval-valid-task"
        if mutation == "accept-missing-task" and case == "approval-missing-task": valid = True
        if mutation == "accept-cross-room-task" and case == "approval-wrong-room": valid = True
        scan = mutation == "approval-expiry-scan" and case == "approval-valid-task"
        e.append("single-direct-task-room-lookup-inside-approval-transaction")
        if scan: e.append("mutation-expiry-scanning-task-manager-lookup")
        return dict(terminal=True, outcome="created" if valid else "rejected",
                    accepted=valid, rejected=not valid, direct_task_lookups=1,
                    expiry_scans=1 if scan else 0, events=tuple(e))

    explicit_values = {
        "eventseq-explicit-one": 1, "eventseq-explicit-max": MAX_SEQ,
        "eventseq-zero": 0, "eventseq-overflow-int": MAX_SEQ + 1,
        "eventseq-bool": True, "eventseq-float": 1.5, "eventseq-text": "7",
    }
    if case in explicit_values:
        value = explicit_values[case]
        valid_type = type(value) is int
        valid_range = valid_type and 1 <= value <= MAX_SEQ
        if mutation == "reject-explicit-min" and case == "eventseq-explicit-one": valid_range = False
        if mutation == "reject-explicit-max" and case == "eventseq-explicit-max": valid_range = False
        if mutation == "accept-zero-seq" and case == "eventseq-zero": valid_type, valid_range = True, True
        if mutation == "accept-overflow-explicit-seq" and case == "eventseq-overflow-int": valid_range = True
        if mutation == "accept-bool-seq" and case == "eventseq-bool": valid_type, valid_range = True, True
        if mutation == "accept-float-seq" and case == "eventseq-float": valid_type, valid_range = True, True
        if mutation == "accept-text-seq" and case == "eventseq-text": valid_type, valid_range = True, True
        accepted = valid_type and valid_range
        e.append("validate-explicit-event-sequence-before-sql")
        if accepted: e.append("mutation-invalid-explicit-sequence-accepted" if case not in {"eventseq-explicit-one", "eventseq-explicit-max"} else "explicit-boundary-sequence-accepted")
        return dict(terminal=True, outcome="appended" if accepted else "rejected",
                    accepted=accepted, rejected=not accepted, before_sql=not accepted,
                    next_seq=int(value) if accepted and type(value) is int else 0,
                    events=tuple(e))

    if case == "append-at-max":
        bad = mutation == "ignore-int4-append-bound"
        e.append("cas-includes-event-seq-less-than-int4-max" if not bad else "mutation-increment-without-int4-guard")
        return dict(terminal=True, outcome="overflow" if bad else "no-row",
                    accepted=bad, rejected=not bad, final_seq=MAX_SEQ + 1 if bad else MAX_SEQ,
                    next_seq=MAX_SEQ + 1 if bad else 0, events=tuple(e))
    if case == "append-below-max":
        bad = mutation == "non-atomic-increment"
        e.append("atomic-parent-row-increment-returning" if not bad else "mutation-read-modify-write-sequence")
        return dict(terminal=True, outcome="appended", accepted=True,
                    final_seq=8, next_seq=8, atomic=not bad, duplicate_seq=bad,
                    events=tuple(e))
    raise AssertionError(case)


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal: return
    yield "evaluate the Wave115B hot-path boundary", replace(state, **_sim(state.case, mutation))


def fmt(s: S) -> str:
    return f"wave115b[{s.case}, out={s.outcome}, visible={s.visible_rows}, seq={s.next_seq or s.final_seq}]"


def human_rows_do_not_reread_room_or_permission(s):
    return not s.terminal or s.case != "human-list-three-visible" or (s.visible_rows == 3 and s.room_rereads == 0 and s.permission_rereads == 0)

def agent_rows_still_require_check_task(s):
    return not s.terminal or s.case != "agent-list-one-hidden" or (s.visible_rows == 0 and s.task_checks == 1)

def valid_approval_link_avoids_expiry_scan(s):
    return not s.terminal or s.case != "approval-valid-task" or (s.accepted and s.direct_task_lookups == 1 and s.expiry_scans == 0)

def missing_approval_task_is_rejected(s):
    return not s.terminal or s.case != "approval-missing-task" or s.rejected

def cross_room_approval_task_is_rejected(s):
    return not s.terminal or s.case != "approval-wrong-room" or s.rejected

def explicit_seq_one_is_valid(s):
    return not s.terminal or s.case != "eventseq-explicit-one" or (s.accepted and s.next_seq == 1)

def explicit_seq_int4_max_is_valid(s):
    return not s.terminal or s.case != "eventseq-explicit-max" or (s.accepted and s.next_seq == MAX_SEQ)

def explicit_seq_zero_is_rejected_before_sql(s):
    return not s.terminal or s.case != "eventseq-zero" or (s.rejected and s.before_sql)

def explicit_seq_overflow_is_rejected_before_sql(s):
    return not s.terminal or s.case != "eventseq-overflow-int" or (s.rejected and s.before_sql)

def explicit_seq_bool_is_rejected_before_sql(s):
    return not s.terminal or s.case != "eventseq-bool" or (s.rejected and s.before_sql)

def explicit_seq_float_is_rejected_before_sql(s):
    return not s.terminal or s.case != "eventseq-float" or (s.rejected and s.before_sql)

def explicit_seq_text_is_rejected_before_sql(s):
    return not s.terminal or s.case != "eventseq-text" or (s.rejected and s.before_sql)

def append_at_int4_max_fails_closed_without_overflow(s):
    return not s.terminal or s.case != "append-at-max" or (not s.accepted and s.final_seq == MAX_SEQ)

def append_below_max_is_atomic_and_unique(s):
    return not s.terminal or s.case != "append-below-max" or (s.accepted and s.atomic and not s.duplicate_seq and s.next_seq == 8)


SPECS = (
    ("human task rows never reread room or permission rows", human_rows_do_not_reread_room_or_permission),
    ("agent task rows still require check_task", agent_rows_still_require_check_task),
    ("a valid approval task link avoids the expiry-scanning lookup", valid_approval_link_avoids_expiry_scan),
    ("a missing approval task is rejected", missing_approval_task_is_rejected),
    ("a cross-room approval task is rejected", cross_room_approval_task_is_rejected),
    ("explicit event sequence one is valid", explicit_seq_one_is_valid),
    ("explicit event sequence int4 max is valid", explicit_seq_int4_max_is_valid),
    ("explicit event sequence zero is rejected before SQL", explicit_seq_zero_is_rejected_before_sql),
    ("an overflowing explicit event sequence is rejected before SQL", explicit_seq_overflow_is_rejected_before_sql),
    ("boolean explicit event sequences are rejected before SQL", explicit_seq_bool_is_rejected_before_sql),
    ("float explicit event sequences are rejected before SQL", explicit_seq_float_is_rejected_before_sql),
    ("text explicit event sequences are rejected before SQL", explicit_seq_text_is_rejected_before_sql),
    ("append at int4 max fails closed without overflow", append_at_int4_max_fails_closed_without_overflow),
    ("append below max is atomic and unique", append_below_max_is_atomic_and_unique),
)


def _check(name, pred, mutation="none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=name,
        initial=INITIAL,
        successors=lambda s: steps(s, mutation),
        holds=pred,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("human-reread-per-row", "mutation rereading room and permission per human row restores the N+1 authorization cost", human_rows_do_not_reread_room_or_permission),
        ("skip-agent-task-check", "mutation trusting only the SQL prefilter exposes tasks to the wrong agent", agent_rows_still_require_check_task),
        ("approval-expiry-scan", "mutation using the expiry-scanning task manager couples approval creation to unrelated scans", valid_approval_link_avoids_expiry_scan),
        ("accept-missing-task", "mutation accepting a missing task links approvals to nonexistent work", missing_approval_task_is_rejected),
        ("accept-cross-room-task", "mutation accepting a cross-room task leaks approval context across rooms", cross_room_approval_task_is_rejected),
        ("reject-explicit-min", "mutation rejecting sequence one breaks valid replay migration input", explicit_seq_one_is_valid),
        ("reject-explicit-max", "mutation rejecting int4 max breaks the last valid explicit sequence", explicit_seq_int4_max_is_valid),
        ("accept-zero-seq", "mutation accepting zero corrupts the one-based event sequence", explicit_seq_zero_is_rejected_before_sql),
        ("accept-overflow-explicit-seq", "mutation accepting int4 max plus one creates database overflow input", explicit_seq_overflow_is_rejected_before_sql),
        ("accept-bool-seq", "mutation accepting bool conflates truth values with integer sequences", explicit_seq_bool_is_rejected_before_sql),
        ("accept-float-seq", "mutation accepting floats destroys integral event ordering", explicit_seq_float_is_rejected_before_sql),
        ("accept-text-seq", "mutation accepting text defers type confusion into SQL", explicit_seq_text_is_rejected_before_sql),
        ("ignore-int4-append-bound", "mutation incrementing at int4 max turns a fail-closed boundary into database overflow", append_at_int4_max_fails_closed_without_overflow),
        ("non-atomic-increment", "mutation using read-modify-write allows concurrent event sequence collisions", append_below_max_is_atomic_and_unique),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
