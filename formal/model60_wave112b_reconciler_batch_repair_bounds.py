"""Model 60 — Wave 112B task reconciler batching and repair-lock boundary.

Grounding: ``backend/app/chat/task_reconciler.py`` locks the parent task row
through ``delivery_service._lock_task_row`` before refreshing and repairing a
delivery.  PostgreSQL locks with ``SELECT ... FOR UPDATE``; SQLite keeps its
legacy self-update fence.  Page scanning reads the task rows for one delivery
batch with one ``IN`` query rather than one ``db.get`` per row.  Cancellation
control frames are emitted before access validation and carry no body.  Repair
errors are isolated so later rows continue, and database sessions are closed
before network sends.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-task-reconciler-batch-in-query-repair-lock-isolation-boundary"

# case -> (kind, dialect or scan shape)
CASES = {
    "pg-repair-expired": ("repair", "postgres"),
    "sqlite-repair-expired": ("repair", "sqlite"),
    "pg-repair-fresh-lease": ("repair-fresh", "postgres"),
    "pg-repair-wrong-attempt": ("repair-wrong-attempt", "postgres"),
    "pg-repair-nonpending": ("repair-nonpending", "postgres"),
    "pg-repair-missing-delivery": ("repair-missing", "postgres"),
    "scan-empty": ("scan", "empty"),
    "scan-valid-two": ("scan", "valid-two"),
    "scan-missing-task": ("scan", "missing-task"),
    "scan-cancelled-foreign": ("scan", "cancelled-foreign"),
    "scan-repair-error-continues": ("scan", "repair-error"),
    "scan-completed-ack": ("scan", "completed-ack"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    lock_method: str = ""
    dead_update_used: bool = False
    lock_count: int = 0
    refresh_count: int = 0
    offered: bool = False
    committed: bool = False
    skipped: bool = False
    task_queries: int = 0
    batched_in_query: bool = False
    rows_scanned: int = 0
    frames: tuple[str, ...] = ()
    frame_has_body: bool = False
    scan_crashed: bool = False
    repair_error_isolated: bool = False
    session_closed_before_send: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _repair_steps(state: S, mutation: str, shape: str) -> Iterable[tuple[str, S]]:
    events: list[str] = ["load-delivery-row"]
    if shape == "repair-missing":
        events.append("delivery-missing-return-none")
        yield "return without work when the delivery row is missing", replace(
            state,
            terminal=True,
            skipped=True,
            events=tuple(events),
        )
        return

    dialect = CASES[state.case][1]
    lock_method = ""
    dead_update = False

    def lock() -> tuple[str, bool]:
        if dialect == "postgres":
            if mutation == "postgres-dead-update":
                return "dead-tuple-update", True
            return "select-for-update-task-row", False
        if mutation == "sqlite-fence-removed":
            return "none", False
        return "sqlite-self-update-fence", True

    def do_lock() -> None:
        nonlocal lock_method, dead_update
        lock_method, dead_update = lock()
        events.append(lock_method)

    def do_offer() -> None:
        events.append("offer-and-commit-repair")

    if mutation == "work-before-lock":
        do_offer()
        do_lock()
    else:
        do_lock()
    events.append("refresh-delivery-inside-lock")

    if shape != "repair":
        events.append("repair-precondition-not-met-skip")
        yield "skip repair when the refreshed delivery precondition no longer holds", replace(
            state,
            terminal=True,
            lock_method=lock_method,
            dead_update_used=dead_update,
            lock_count=0 if lock_method == "none" else 1,
            refresh_count=1,
            skipped=True,
            events=tuple(events),
        )
        return

    yield "repair an expired pending delivery only inside the parent task lock", replace(
        state,
        terminal=True,
        lock_method=lock_method,
        dead_update_used=dead_update,
        lock_count=0 if lock_method == "none" else 1,
        refresh_count=1,
        offered=True,
        committed=True,
        events=tuple(events),
    )


def _scan_rows(shape: str) -> tuple[str, ...]:
    return {
        "empty": (),
        "valid-two": ("valid-1", "valid-2"),
        "missing-task": ("missing", "valid-2"),
        "cancelled-foreign": ("cancelled",),
        "repair-error": ("expired-bad", "expired-good"),
        "completed-ack": ("completed",),
    }[shape]


def _scan_steps(state: S, mutation: str, shape: str) -> Iterable[tuple[str, S]]:
    rows = _scan_rows(shape)
    if mutation == "unbounded-scan" and rows:
        rows = rows + ("valid-extra",)
    events: list[str] = ["scan-delivery-page-bounded"]
    frames: list[str] = []
    task_queries = 0
    batched = False
    crashed = False
    error_isolated = False
    frame_has_body = False

    if rows:
        if mutation == "n-plus-one-task-gets":
            task_queries = len(rows)
            events.append("mutation-one-task-get-per-delivery-row")
        else:
            task_queries = 1
            batched = True
            events.append("select-tasks-where-id-in-page-batch")
    else:
        events.append("empty-page-no-task-query")

    if mutation == "scan-before-session-close":
        events.append("mutation-send-before-session-close")
    for row in rows:
        if row.startswith("valid"):
            frames.append("agent_task")
            frame_has_body = True
        elif row == "missing":
            if mutation == "missing-task-crashes":
                crashed = True
                events.append("mutation-missing-task-crashes-scan")
                break
            events.append("missing-task-deliverydenied-continue")
        elif row == "cancelled":
            if mutation == "cancel-requires-validation":
                events.append("mutation-cancel-suppressed-by-validation")
                continue
            frames.append("task_cancel")
            events.append("emit-cancel-control-before-validation-no-body")
        elif row == "expired-bad":
            if mutation != "repair-error-stops-scan":
                error_isolated = True
                events.append("repair-error-isolated-continue")
            else:
                events.append("mutation-repair-error-stops-scan")
                break
        elif row == "expired-good":
            frames.append("agent_task")
            frame_has_body = True
            events.append("later-expired-row-repaired")
        elif row == "completed":
            frames.append("task_result_ack")
            events.append("emit-completed-ack-for-owner-connection")

    if mutation == "drop-cancel-frame" and shape == "cancelled-foreign":
        frames.clear()
        events.append("mutation-drop-cancel-frame")

    session_closed = mutation != "scan-before-session-close"
    if session_closed:
        events.append("close-db-session-before-network-send")
    events.append("send-frames-after-session-close")
    yield "scan one bounded delivery page with batched task reads", replace(
        state,
        terminal=True,
        task_queries=task_queries,
        batched_in_query=batched,
        rows_scanned=len(rows),
        frames=tuple(frames),
        frame_has_body=frame_has_body,
        scan_crashed=crashed,
        repair_error_isolated=error_isolated,
        session_closed_before_send=session_closed,
        events=tuple(events),
    )


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    kind, shape = CASES[state.case]
    if kind.startswith("repair"):
        yield from _repair_steps(state, mutation, kind)
        return
    yield from _scan_steps(state, mutation, shape)


def fmt(s: S) -> str:
    return f"reconciler[{s.case}, method={s.lock_method or '-'}, offered={s.offered}, queries={s.task_queries}, frames={s.frames}]"


def postgres_repair_lock_is_select_for_update_without_dead_update(s: S) -> bool:
    if not s.terminal or s.case not in {"pg-repair-expired", "pg-repair-fresh-lease", "pg-repair-wrong-attempt", "pg-repair-nonpending"}:
        return True
    return s.lock_method == "select-for-update-task-row" and not s.dead_update_used


def sqlite_repair_lock_keeps_self_update_fence(s: S) -> bool:
    if not s.terminal or s.case != "sqlite-repair-expired":
        return True
    return s.lock_method == "sqlite-self-update-fence"


def repair_refresh_and_offer_never_precede_task_lock(s: S) -> bool:
    if not s.terminal or not s.case.startswith(("pg-repair", "sqlite-repair")) or s.case == "pg-repair-missing-delivery":
        return True
    if "offer-and-commit-repair" in s.events:
        offer_index = s.events.index("offer-and-commit-repair")
        lock_events = ("select-for-update-task-row", "sqlite-self-update-fence")
        return any(event in s.events[:offer_index] for event in lock_events)
    return s.lock_count == 1 and "refresh-delivery-inside-lock" in s.events


def stale_fresh_or_nonpending_deliveries_skip_without_offer(s: S) -> bool:
    if not s.terminal or s.case not in {"pg-repair-fresh-lease", "pg-repair-wrong-attempt", "pg-repair-nonpending"}:
        return True
    return s.skipped and not s.offered and not s.committed


def missing_delivery_is_a_noop_before_locking(s: S) -> bool:
    if not s.terminal or s.case != "pg-repair-missing-delivery":
        return True
    return s.skipped and s.lock_count == 0 and not s.offered


def nonempty_scan_reads_tasks_with_one_in_query(s: S) -> bool:
    if not s.terminal or s.case not in {"scan-valid-two", "scan-missing-task", "scan-cancelled-foreign", "scan-repair-error-continues", "scan-completed-ack"}:
        return True
    return s.task_queries == 1 and s.batched_in_query


def empty_scan_never_queries_tasks(s: S) -> bool:
    if not s.terminal or s.case != "scan-empty":
        return True
    return s.task_queries == 0 and not s.batched_in_query and not s.frames


def missing_task_rows_do_not_crash_or_emit_frames(s: S) -> bool:
    if not s.terminal or s.case != "scan-missing-task":
        return True
    return not s.scan_crashed and s.frames == ("agent_task",)


def cancel_control_is_emitted_before_validation_without_body(s: S) -> bool:
    if not s.terminal or s.case != "scan-cancelled-foreign":
        return True
    return s.frames == ("task_cancel",) and not s.frame_has_body and "emit-cancel-control-before-validation-no-body" in s.events


def one_repair_error_does_not_stop_later_rows(s: S) -> bool:
    if not s.terminal or s.case != "scan-repair-error-continues":
        return True
    return s.repair_error_isolated and s.frames == ("agent_task",) and "later-expired-row-repaired" in s.events


def database_session_closes_before_network_send(s: S) -> bool:
    if not s.terminal or not s.case.startswith("scan-"):
        return True
    return s.session_closed_before_send and "mutation-send-before-session-close" not in s.events


def scan_remains_bounded_to_the_page_rows(s: S) -> bool:
    if not s.terminal or not s.case.startswith("scan-"):
        return True
    return s.rows_scanned <= 2


SPECS = (
    ("PostgreSQL repair lock is SELECT FOR UPDATE without dead update", postgres_repair_lock_is_select_for_update_without_dead_update),
    ("SQLite repair lock keeps the self update fence", sqlite_repair_lock_keeps_self_update_fence),
    ("repair refresh and offer never precede the task lock", repair_refresh_and_offer_never_precede_task_lock),
    ("stale fresh or nonpending deliveries skip without offer", stale_fresh_or_nonpending_deliveries_skip_without_offer),
    ("a missing delivery is a no-op before locking", missing_delivery_is_a_noop_before_locking),
    ("a nonempty scan reads tasks with one IN query", nonempty_scan_reads_tasks_with_one_in_query),
    ("an empty scan never queries tasks", empty_scan_never_queries_tasks),
    ("missing task rows do not crash or emit frames", missing_task_rows_do_not_crash_or_emit_frames),
    ("cancel control is emitted before validation without a body", cancel_control_is_emitted_before_validation_without_body),
    ("one repair error does not stop later rows", one_repair_error_does_not_stop_later_rows),
    ("the database session closes before network send", database_session_closes_before_network_send),
    ("the scan remains bounded to the page rows", scan_remains_bounded_to_the_page_rows),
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
        ("postgres-dead-update", "mutation repairing through a self update recreates PostgreSQL dead tuples", postgres_repair_lock_is_select_for_update_without_dead_update),
        ("sqlite-fence-removed", "mutation removing the SQLite repair fence leaves delivery recovery unserialized", sqlite_repair_lock_keeps_self_update_fence),
        ("work-before-lock", "mutation offering before locking reverses repair serialization", repair_refresh_and_offer_never_precede_task_lock),
        ("unbounded-scan", "mutation removing the page bound scans beyond the bounded batch", scan_remains_bounded_to_the_page_rows),
        ("n-plus-one-task-gets", "mutation restoring per-row task gets reintroduces N+1 scan reads", nonempty_scan_reads_tasks_with_one_in_query),
        ("missing-task-crashes", "mutation crashing on a missing task suppresses the rest of the page", missing_task_rows_do_not_crash_or_emit_frames),
        ("cancel-requires-validation", "mutation validating before cancel suppresses revocation-safe stop control", cancel_control_is_emitted_before_validation_without_body),
        ("drop-cancel-frame", "mutation dropping cancel control leaves revoked executors running", cancel_control_is_emitted_before_validation_without_body),
        ("repair-error-stops-scan", "mutation letting one repair error stop the scan strands later deliveries", one_repair_error_does_not_stop_later_rows),
        ("scan-before-session-close", "mutation sending before session close retains database resources across network waits", database_session_closes_before_network_send),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
