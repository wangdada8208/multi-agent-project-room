"""Model 60 — Wave 112B task-event append fail-closed boundary.

Grounding: ``backend/app/a2a/task_service.py::_append_event`` increments the
parent ``A2ATask.event_seq`` with one atomic ``UPDATE ... RETURNING`` and uses
``scalar_one``.  A missing parent therefore raises before any ``TaskEvent``
insert or wakeup.  Explicit sequence numbers are reserved for the initial
``task_created`` event.  Payloads are sanitized before insertion.  The
concurrent machine interleaves two appending transactions to check sequence
uniqueness under the parent-row serialization boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-task-event-parent-returning-failclosed-sequence-boundary"
CASES = (
    "single-present",
    "single-missing",
    "explicit-create",
    "payload-sensitive",
    "concurrent",
)

# rows are (actor, event_seq, event_type, sanitized).  The system row is the
# initial task_created row that already exists for normal append cases.
Row = tuple[str, int, str, bool]


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    parent_exists: bool = True
    parent_seq: int = 1
    rows: tuple[Row, ...] = ()
    a_phase: str = "idle"
    b_phase: str = "idle"
    a_claimed: bool = False
    b_claimed: bool = False
    a_seq: int = 0
    b_seq: int = 0
    error: str = ""
    parent_increments: int = 0
    notify_count: int = 0
    events: tuple[str, ...] = ()


def _initial(case: str) -> S:
    if case == "single-missing":
        return S(case, parent_exists=False, rows=())
    if case == "explicit-create":
        return S(case, parent_exists=True, parent_seq=1, rows=())
    return S(case, parent_exists=True, parent_seq=1, rows=(("system", 1, "task_created", True),))


INITIAL = tuple(_initial(case) for case in CASES)


def _finish_single(state: S, mutation: str) -> tuple[str, S]:
    events: list[str] = []
    if state.case == "single-missing":
        if mutation in {"fallback-missing", "orphan-notify"}:
            row = ("single", 1, "probe", True)
            events.append("mutation-fallback-max-child-seq")
            events.append("insert-orphan-event")
            notify = 1 if mutation == "orphan-notify" else 0
            if notify:
                events.append("notify-orphan-task")
            return "mutation: fall back to a child-sequence probe for a missing parent", replace(
                state,
                terminal=True,
                rows=(row,),
                notify_count=notify,
                events=tuple(events),
            )
        events.extend(("parent-update-returning-no-row", "scalar-one-raises-noresultfound"))
        return "fail closed when the parent task row is missing", replace(
            state,
            terminal=True,
            error="NoResultFound",
            events=tuple(events),
        )

    if state.case == "explicit-create":
        seq = 2 if mutation == "explicit-seq-shifted" else 1
        events.append("explicit-initial-sequence-selected")
        if mutation != "explicit-seq-shifted":
            events.append("parent-counter-not-incremented-for-initial-row")
        row = ("single", seq, "task_created", True)
        events.extend(("insert-task-created", "notify-after-flush"))
        return "insert the initial task_created event at its explicit sequence", replace(
            state,
            terminal=True,
            rows=(row,),
            notify_count=1,
            events=tuple(events),
        )

    sanitized = mutation != "unsanitized-payload"
    if mutation in {"skip-parent-increment", "counter-not-returned"}:
        seq = 1
        events.append("mutation-skip-parent-counter-returning")
    else:
        seq = state.parent_seq + 1
        events.append("atomic-parent-increment-returning")
    if mutation == "child-before-parent":
        events.insert(0, "mutation-insert-before-parent-increment")
    row = ("single", seq, "probe", sanitized)
    events.append("insert-event-after-parent-increment" if mutation != "child-before-parent" else "insert-event-before-parent-increment")
    notify = 0 if mutation == "no-notify" else 1
    if notify:
        events.append("notify-after-flush")
    return "append one event through the parent counter boundary", replace(
        state,
        terminal=True,
        parent_seq=seq if mutation not in {"skip-parent-increment", "counter-not-returned"} else state.parent_seq,
        rows=state.rows + (row,),
        parent_increments=0 if mutation in {"skip-parent-increment", "counter-not-returned"} else 1,
        notify_count=notify,
        events=tuple(events),
    )


def _actor_state(state: S, actor: str) -> tuple[str, bool, int]:
    if actor == "a":
        return state.a_phase, state.a_claimed, state.a_seq
    return state.b_phase, state.b_claimed, state.b_seq


def _set_actor(state: S, actor: str, *, phase: str, claimed: bool | None = None, seq: int | None = None, terminal: bool = False, **extra) -> S:
    values = {"terminal": terminal, **extra}
    if actor == "a":
        values["a_phase"] = phase
        if claimed is not None:
            values["a_claimed"] = claimed
        if seq is not None:
            values["a_seq"] = seq
    else:
        values["b_phase"] = phase
        if claimed is not None:
            values["b_claimed"] = claimed
        if seq is not None:
            values["b_seq"] = seq
    return replace(state, **values)


def _concurrent_steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    for actor in ("a", "b"):
        phase, claimed, seq = _actor_state(state, actor)
        if phase == "done":
            continue
        if phase == "idle":
            if mutation == "child-before-parent":
                bad_seq = state.parent_seq + 1
                row = (actor, bad_seq, "probe", True)
                nxt = _set_actor(
                    state,
                    actor,
                    phase="inserted",
                    claimed=False,
                    seq=bad_seq,
                    rows=state.rows + (row,),
                    events=state.events + (f"{actor}-mutation-insert-before-claim",),
                )
                yield f"{actor}: mutation inserts before claiming the parent counter", nxt
                continue
            if mutation == "read-before-increment":
                new_seq = 2
                parent_seq = max(state.parent_seq, 2)
                increments = state.parent_increments + 1
                event = f"{actor}-mutation-stale-read-claims-seq2"
            elif mutation == "counter-not-returned":
                new_seq = state.parent_seq + 1
                parent_seq = state.parent_seq
                increments = state.parent_increments + 1
                event = f"{actor}-mutation-counter-not-returned"
            else:
                new_seq = state.parent_seq + 1
                parent_seq = new_seq
                increments = state.parent_increments + 1
                event = f"{actor}-atomic-parent-increment-returning"
            nxt = _set_actor(
                state,
                actor,
                phase="claimed",
                claimed=True,
                seq=new_seq,
                parent_seq=parent_seq,
                parent_increments=increments,
                events=state.events + (event,),
            )
            yield f"{actor}: atomically claim the next parent event sequence", nxt
            continue
        if phase == "claimed":
            if mutation == "notify-before-insert":
                nxt = _set_actor(
                    state,
                    actor,
                    phase="notified",
                    notify_count=state.notify_count + 1,
                    events=state.events + (f"{actor}-mutation-notify-before-insert",),
                )
                yield f"{actor}: mutation notifies before the event row exists", nxt
                continue
            row = (actor, seq, "probe", True)
            nxt = _set_actor(
                state,
                actor,
                phase="inserted",
                rows=state.rows + (row,),
                events=state.events + (f"{actor}-insert-event-after-claim",),
            )
            yield f"{actor}: insert the event row after the parent claim", nxt
            continue
        if phase == "inserted":
            if mutation == "child-before-parent" and not claimed:
                new_seq = state.parent_seq + 1
                nxt = _set_actor(
                    state,
                    actor,
                    phase="claimed",
                    claimed=True,
                    seq=seq or new_seq,
                    parent_seq=new_seq,
                    parent_increments=state.parent_increments + 1,
                    events=state.events + (f"{actor}-late-parent-claim",),
                )
                yield f"{actor}: late parent claim after the mutation insert", nxt
                continue
            if mutation == "no-notify":
                terminal = (state.b_phase == "done" if actor == "a" else state.a_phase == "done")
                nxt = _set_actor(
                    state,
                    actor,
                    phase="done",
                    terminal=terminal,
                    events=state.events + (f"{actor}-mutation-finish-without-notify",),
                )
                yield f"{actor}: mutation finishes without wakeup notification", nxt
                continue
            nxt = _set_actor(
                state,
                actor,
                phase="notified",
                notify_count=state.notify_count + 1,
                events=state.events + (f"{actor}-notify-after-insert",),
            )
            yield f"{actor}: notify after flushing the inserted event", nxt
            continue
        if phase == "notified":
            terminal = (state.b_phase == "done" if actor == "a" else state.a_phase == "done")
            if mutation == "notify-before-insert":
                row = (actor, seq, "probe", True)
                nxt = _set_actor(
                    state,
                    actor,
                    phase="done",
                    terminal=terminal,
                    rows=state.rows + (row,),
                    events=state.events + (f"{actor}-late-insert-after-notify",),
                )
                yield f"{actor}: late mutation insert after notification", nxt
            else:
                nxt = _set_actor(
                    state,
                    actor,
                    phase="done",
                    terminal=terminal,
                    events=state.events + (f"{actor}-done",),
                )
                yield f"{actor}: finish the append transaction", nxt


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    if state.case == "concurrent":
        yield from _concurrent_steps(state, mutation)
        return
    yield _finish_single(state, mutation)


def fmt(s: S) -> str:
    return f"append[{s.case}, parent={s.parent_seq}, rows={s.rows}, error={s.error or '-'}, notify={s.notify_count}]"


def _new_rows(s: S) -> tuple[Row, ...]:
    return tuple(row for row in s.rows if row[0] != "system")


def missing_parent_raises_before_event_or_notify(s: S) -> bool:
    if not s.terminal or s.case != "single-missing":
        return True
    return s.error == "NoResultFound" and not s.rows and s.notify_count == 0


def normal_append_uses_exactly_one_parent_increment_returned_seq(s: S) -> bool:
    if not s.terminal or s.case != "single-present":
        return True
    return s.parent_increments == 1 and s.parent_seq == 2 and ("single", 2, "probe", True) in s.rows


def concurrent_event_sequences_are_unique(s: S) -> bool:
    if s.case != "concurrent":
        return True
    seqs = [row[1] for row in s.rows]
    return len(seqs) == len(set(seqs))


def parent_counter_finishes_at_max_allocated_sequence(s: S) -> bool:
    if not s.terminal or s.case != "concurrent":
        return True
    seqs = [row[1] for row in s.rows]
    return s.parent_seq == max(seqs) == 3 and sorted(seqs) == [1, 2, 3]


def event_insert_never_precedes_parent_claim(s: S) -> bool:
    if s.case != "concurrent":
        return True
    for actor, _seq, _kind, _san in _new_rows(s):
        claimed = s.a_claimed if actor == "a" else s.b_claimed
        if not claimed:
            return False
    return True


def notify_never_precedes_event_insert(s: S) -> bool:
    if s.case != "concurrent":
        return True
    for actor in ("a", "b"):
        phase = s.a_phase if actor == "a" else s.b_phase
        if phase in {"notified", "done"} and not any(row[0] == actor for row in s.rows):
            return False
    return True


def explicit_initial_event_uses_seq1_without_parent_increment(s: S) -> bool:
    if not s.terminal or s.case != "explicit-create":
        return True
    return ("single", 1, "task_created", True) in s.rows and s.parent_seq == 1 and s.parent_increments == 0


def sensitive_payload_is_sanitized_before_insert(s: S) -> bool:
    if not s.terminal or s.case != "payload-sensitive":
        return True
    rows = _new_rows(s)
    return bool(rows) and all(row[3] for row in rows)


def missing_parent_failure_leaves_no_partial_event(s: S) -> bool:
    if not s.terminal or s.case != "single-missing":
        return True
    return s.error == "NoResultFound" and not _new_rows(s)


def concurrent_appends_both_finish_with_wakeup_per_event(s: S) -> bool:
    if not s.terminal or s.case != "concurrent":
        return True
    actors = {row[0] for row in _new_rows(s)}
    return s.a_phase == s.b_phase == "done" and actors == {"a", "b"} and s.notify_count == 2


def allocated_sequences_are_positive(s: S) -> bool:
    return all(row[1] > 0 for row in s.rows)


SPECS = (
    ("missing parent raises before event insert or wakeup", missing_parent_raises_before_event_or_notify),
    ("normal append uses exactly one parent increment returned sequence", normal_append_uses_exactly_one_parent_increment_returned_seq),
    ("concurrent event sequences are unique", concurrent_event_sequences_are_unique),
    ("the parent counter finishes at the max allocated sequence", parent_counter_finishes_at_max_allocated_sequence),
    ("event insert never precedes the parent claim", event_insert_never_precedes_parent_claim),
    ("wakeup never precedes event insert", notify_never_precedes_event_insert),
    ("the explicit initial event uses seq1 without parent increment", explicit_initial_event_uses_seq1_without_parent_increment),
    ("sensitive payloads are sanitized before insert", sensitive_payload_is_sanitized_before_insert),
    ("missing parent failure leaves no partial event", missing_parent_failure_leaves_no_partial_event),
    ("concurrent appends both finish with one wakeup per event", concurrent_appends_both_finish_with_wakeup_per_event),
    ("allocated event sequences are positive", allocated_sequences_are_positive),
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
        ("fallback-missing", "mutation falling back to child max writes orphan events", missing_parent_raises_before_event_or_notify),
        ("skip-parent-increment", "mutation skipping parent increment reuses the initial sequence", normal_append_uses_exactly_one_parent_increment_returned_seq),
        ("read-before-increment", "mutation using stale reads before increment duplicates concurrent sequences", concurrent_event_sequences_are_unique),
        ("counter-not-returned", "mutation not using the returned counter desynchronizes parent and child sequences", parent_counter_finishes_at_max_allocated_sequence),
        ("child-before-parent", "mutation inserting before the parent claim reverses the atomic boundary", event_insert_never_precedes_parent_claim),
        ("notify-before-insert", "mutation notifying before insert can wake readers for a missing event", notify_never_precedes_event_insert),
        ("explicit-seq-shifted", "mutation shifting the explicit initial sequence breaks creation ordering", explicit_initial_event_uses_seq1_without_parent_increment),
        ("unsanitized-payload", "mutation storing payloads before sanitization leaks sensitive fields", sensitive_payload_is_sanitized_before_insert),
        ("orphan-notify", "mutation notifying an orphan event compounds partial write visibility", missing_parent_failure_leaves_no_partial_event),
        ("no-notify", "mutation dropping wakeup leaves durable events invisible to listeners", concurrent_appends_both_finish_with_wakeup_per_event),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
