"""Model 54 — Wave 109D outgoing-request and trigger-store persistence boundaries.

Grounding in Wave 109D (PR #337) on origin/main:

- ``workers/xmtp-member/src/outgoingRequests.ts`` normalizes closed record fields,
  rejects malformed or duplicate persisted request IDs, serializes every mutating
  operation through one per-instance promise queue, and rolls memory back when a
  durable write fails.
- ``workers/xmtp-member/src/triggers.ts`` applies the same fail-closed persisted
  shape rules to trigger records, trims only the bounded overflow window, and
  restores the exact previous tuple element after failed add/remove/toggle/update
  writes.

Finite scope: durable writes are represented as success or failure boundaries;
the concrete JSON text, filesystem permissions, and promise scheduling timing are
outside this finite model.  Encoded records are immutable tuples so accidental
mutation is visible in the state transition system.  The serialization machine
models the security-relevant interleaving of two same-instance operations rather
than every promise callback ordering in Node.js.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

OUTGOING_MODEL = "wave109d-outgoing-request-normalization-rollback-serialization-boundary"
TRIGGER_MODEL = "wave109d-trigger-store-failclosed-rollback-serialization-boundary"

OutgoingMutation = Literal[
    "none",
    "load-accepts-invalid-fields",
    "load-accepts-duplicates",
    "register-rollback-missing",
    "respond-rollback-missing",
    "duplicate-overwrites",
    "queue-removed",
]
TriggerMutation = Literal[
    "none",
    "load-accepts-invalid-or-duplicates",
    "overflow-unbounded",
    "rollback-missing",
    "invalid-add-accepted",
    "duplicate-add-overwrites",
    "queue-removed",
]

PEER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
PEER_UPPER = "0xF39FD6E51AAD88F6F4CE6AB8827279CFFFB92266"
MAX_TRIGGER_COUNT = 128


# ── Outgoing request registry ─────────────────────────────────────────

# record: (request_id, to, scope, responded_at, response_grant_id)
Record = tuple[str, str, str, str, str]

OUTGOING_CASES = (
    "load-valid",
    "load-duplicate",
    "load-long-id",
    "load-bad-address",
    "load-bad-timestamp",
    "register-write-error",
    "register-success",
    "register-duplicate",
    "respond-write-error",
    "respond-success",
    "queue-two-writers",
)


def _record(request_id: str = "req-a", to: str = PEER, scope: str = "calendar.free_busy", responded: str = "", grant: str = "") -> Record:
    return (request_id, to, scope, responded, grant)


@dataclass(frozen=True)
class OutgoingState:
    case: str
    step: int = 0
    terminal: bool = False
    items: tuple[Record, ...] = ()
    loaded: bool = False
    error: str = ""
    result: str = ""
    write_attempts: int = 0
    active_first: bool = False
    active_second: bool = False
    first_finished: bool = False
    events: tuple[str, ...] = ()


def _outgoing_initial(case: str) -> OutgoingState:
    if case in {"register-write-error", "register-success", "register-duplicate", "respond-write-error", "respond-success", "queue-two-writers"}:
        return OutgoingState(case, items=(_record(),), loaded=True)
    return OutgoingState(case)


OUTGOING_INITIAL = tuple(_outgoing_initial(case) for case in OUTGOING_CASES)


def _valid_outgoing_shape(case: str, mutation: OutgoingMutation) -> bool:
    if case == "load-valid":
        return True
    if case == "load-duplicate":
        return mutation == "load-accepts-duplicates"
    return mutation == "load-accepts-invalid-fields"


def _load_outgoing_items(case: str) -> tuple[Record, ...]:
    if case == "load-valid":
        return (_record(),)
    if case == "load-duplicate":
        return (_record(), _record())
    if case == "load-long-id":
        return (_record("r" * 65),)
    if case == "load-bad-address":
        return (_record(to="not-an-address"),)
    return (_record(responded="not-a-time"),)


def _finish_outgoing(state: OutgoingState, **updates) -> OutgoingState:
    return replace(state, terminal=True, **updates)


def outgoing_steps(state: OutgoingState, mutation: OutgoingMutation) -> Iterable[tuple[str, OutgoingState]]:
    if state.terminal:
        return

    if state.case.startswith("load-"):
        valid = _valid_outgoing_shape(state.case, mutation)
        if valid:
            yield "validate and commit the persisted outgoing request registry", _finish_outgoing(
                state,
                items=_load_outgoing_items(state.case),
                loaded=True,
                events=state.events + ("load-validated", "items-committed"),
            )
        else:
            yield "reject the corrupt outgoing request registry before exposing partial items", _finish_outgoing(
                state,
                error="corrupt",
                events=state.events + ("load-rejected",),
            )
        return

    if state.case == "register-write-error":
        if state.step == 0:
            yield "append the new outgoing request in memory before its durable write attempt", replace(
                state,
                step=1,
                items=state.items + (_record("req-b"),),
                write_attempts=1,
                events=state.events + ("snapshot-items", "append-req-b", "write-attempt"),
            )
            return
        restored = mutation != "register-rollback-missing"
        yield "the failed registry write propagates and the pre-write memory snapshot is restored", _finish_outgoing(
            state,
            step=2,
            items=state.items[:1] if restored else state.items,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-register") if restored else ("write-failed", "mutation-register-memory-only")),
        )
        return

    if state.case == "register-success":
        normalized = _record("req-b", PEER, "calendar.free_busy")
        yield "validate, normalize, append, and durably write the new outgoing request", _finish_outgoing(
            state,
            items=state.items + (normalized,),
            result="added",
            write_attempts=1,
            events=state.events + ("normalize-lowercase-address", "normalize-scope", "write-attempt", "write-succeeded"),
        )
        return

    if state.case == "register-duplicate":
        if mutation == "duplicate-overwrites":
            replacement = _record("req-a", PEER, "calendar.free_busy", "", "")
            yield "mutation: a duplicate request ID overwrites the existing registry entry", _finish_outgoing(
                state,
                items=(replacement,),
                result="added",
                write_attempts=1,
                events=state.events + ("mutation-duplicate-overwrite", "write-attempt"),
            )
            return
        yield "reject a duplicate request ID without touching memory or the durable registry", _finish_outgoing(
            state,
            result="duplicate",
            events=state.events + ("duplicate-rejected-before-write",),
        )
        return

    if state.case == "respond-write-error":
        if state.step == 0:
            yield "pin the first terminal response marker in memory before its durable write attempt", replace(
                state,
                step=1,
                items=(_record(responded="2026-11-19T12:01:00.000Z", grant="grant-1"),),
                write_attempts=1,
                events=state.events + ("snapshot-response-fields", "mark-responded", "write-attempt"),
            )
            return
        restored = mutation != "respond-rollback-missing"
        yield "the failed response-marker write restores the prior unresponded fields", _finish_outgoing(
            state,
            step=2,
            items=(_record(),) if restored else state.items,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-response-fields") if restored else ("write-failed", "mutation-response-memory-only")),
        )
        return

    if state.case == "respond-success":
        if state.step == 0:
            yield "persist the first terminal response marker for the registered request", replace(
                state,
                step=1,
                items=(_record(responded="2026-11-19T12:01:00.000Z", grant="grant-1"),),
                result="marked",
                write_attempts=1,
                events=state.events + ("first-response-pinned", "write-attempt", "write-succeeded"),
            )
            return
        yield "treat a repeated terminal response as idempotent without rewriting the first marker", _finish_outgoing(
            state,
            step=2,
            result="duplicate-response",
            events=state.events + ("duplicate-response-ignored",),
        )
        return

    if state.case == "queue-two-writers":
        if state.step == 0:
            yield "the first registry mutation enters the per-instance serialized operation queue", replace(
                state,
                step=1,
                active_first=True,
                events=state.events + ("enter-first",),
            )
            return
        if state.step == 1:
            if mutation == "queue-removed":
                yield "mutation: the second registry mutation enters while the first write is still active", replace(
                    state,
                    step=2,
                    active_second=True,
                    events=state.events + ("overlap-enter-second",),
                )
                return
            yield "the first mutation finishes before the queued second mutation may enter", replace(
                state,
                step=2,
                active_first=False,
                first_finished=True,
                events=state.events + ("exit-first",),
            )
            return
        if state.step == 2:
            if mutation == "queue-removed":
                yield "mutation: the overlapping writes finish in an uncontrolled order", _finish_outgoing(
                    state,
                    step=3,
                    active_first=False,
                    active_second=False,
                    first_finished=True,
                    events=state.events + ("overlap-exit-second", "exit-first"),
                )
                return
            yield "the queued second mutation enters only after the first critical section is closed", replace(
                state,
                step=3,
                active_second=True,
                events=state.events + ("enter-second",),
            )
            return
        yield "the second mutation finishes and the per-instance queue tail is empty", _finish_outgoing(
            state,
            step=4,
            active_second=False,
            events=state.events + ("exit-second", "queue-tail-empty"),
        )
        return


def malformed_outgoing_rows_fail_closed_without_partial_items(state: OutgoingState) -> bool:
    if not state.terminal or not state.case.startswith("load-") or state.case == "load-valid":
        return True
    return state.error == "corrupt" and not state.loaded and state.items == ()


def duplicate_persisted_outgoing_request_ids_fail_closed(state: OutgoingState) -> bool:
    if not state.terminal or state.case != "load-duplicate":
        return True
    return state.error == "corrupt" and not state.loaded and state.items == ()


def failed_outgoing_writes_restore_the_exact_pre_write_memory_state(state: OutgoingState) -> bool:
    if not state.terminal:
        return True
    if state.case in {"register-write-error", "respond-write-error"}:
        return state.error == "write-failed" and state.items == (_record(),)
    return True


def outgoing_registration_normalizes_bounds_and_duplicate_ids_never_rewrite(state: OutgoingState) -> bool:
    if not state.terminal:
        return True
    if state.case == "register-success":
        return state.items == (_record(), _record("req-b", PEER, "calendar.free_busy")) and state.write_attempts == 1
    if state.case == "register-duplicate":
        return state.result == "duplicate" and state.items == (_record(),) and state.write_attempts == 0
    return True


def same_instance_outgoing_write_operations_never_overlap(state: OutgoingState) -> bool:
    if state.active_first and state.active_second:
        return False
    if state.active_second and not state.first_finished:
        return False
    if not state.terminal or state.case != "queue-two-writers":
        return True
    return "enter-first" in state.events and "exit-first" in state.events and "enter-second" in state.events and state.events.index("enter-first") < state.events.index("exit-first") < state.events.index("enter-second")


def fmt_outgoing(state: OutgoingState) -> str:
    return f"outgoing[{state.case}, step={state.step}, items={len(state.items)}, writes={state.write_attempts}, err={state.error or '-'}]"


# ── Trigger store ─────────────────────────────────────────────────────

# trigger record: (trigger_id, enabled, cursor)
TriggerRecord = tuple[str, bool, str]

TRIGGER_CASES = (
    "load-valid",
    "load-duplicate",
    "load-malformed",
    "load-overflow",
    "add-write-error",
    "remove-write-error",
    "toggle-write-error",
    "update-write-error",
    "invalid-add",
    "duplicate-add",
    "full-add",
    "queue-two-writers",
)


def _trigger(trigger_id: str, enabled: bool = True, cursor: str = "") -> TriggerRecord:
    return (trigger_id, enabled, cursor)


@dataclass(frozen=True)
class TriggerStateModel:
    case: str
    step: int = 0
    terminal: bool = False
    items: tuple[TriggerRecord, ...] = ()
    loaded: bool = False
    error: str = ""
    result: str = ""
    write_attempts: int = 0
    active_first: bool = False
    active_second: bool = False
    first_finished: bool = False
    events: tuple[str, ...] = ()


def _trigger_initial(case: str) -> TriggerStateModel:
    if case == "load-overflow":
        return TriggerStateModel(case)
    if case in {"add-write-error", "invalid-add", "duplicate-add", "full-add", "queue-two-writers"}:
        return TriggerStateModel(case, items=(_trigger("t1"), _trigger("t2", False)), loaded=True)
    if case == "remove-write-error":
        return TriggerStateModel(case, items=(_trigger("t1"), _trigger("t2", False, "c2"), _trigger("t3")), loaded=True)
    if case in {"toggle-write-error", "update-write-error"}:
        return TriggerStateModel(case, items=(_trigger("t1", True, "cursor-old"),), loaded=True)
    return TriggerStateModel(case)


TRIGGER_INITIAL = tuple(_trigger_initial(case) for case in TRIGGER_CASES)


def _finish_trigger(state: TriggerStateModel, **updates) -> TriggerStateModel:
    return replace(state, terminal=True, **updates)



def trigger_steps(state: TriggerStateModel, mutation: TriggerMutation) -> Iterable[tuple[str, TriggerStateModel]]:
    if state.terminal:
        return

    if state.case in {"load-valid", "load-duplicate", "load-malformed"}:
        malformed = state.case != "load-valid"
        accepted = mutation == "load-accepts-invalid-or-duplicates" or not malformed
        items = (_trigger("t1"),) if state.case == "load-valid" else ((_trigger("t1"), _trigger("t1")) if state.case == "load-duplicate" else ((_trigger("bad id with spaces"),),))
        if accepted:
            yield "validate and commit the persisted trigger registry", _finish_trigger(
                state,
                items=items,
                loaded=True,
                events=state.events + ("load-validated", "items-committed"),
            )
        else:
            yield "reject malformed or duplicate persisted triggers before exposing partial items", _finish_trigger(
                state,
                error="corrupt",
                events=state.events + ("load-rejected",),
            )
        return

    if state.case == "load-overflow":
        incoming = tuple(_trigger(f"t{i}") for i in range(MAX_TRIGGER_COUNT + 2))
        bounded = mutation != "overflow-unbounded"
        kept = incoming[-MAX_TRIGGER_COUNT:] if bounded else incoming
        yield "load at most the newest bounded trigger window and rewrite the trimmed durable state", _finish_trigger(
            state,
            items=kept,
            loaded=True,
            write_attempts=1 if bounded else 0,
            events=state.events + (("slice-newest-128", "rewrite-trimmed") if bounded else ("mutation-load-all-overflow",)),
        )
        return

    if state.case == "add-write-error":
        original = _trigger_initial(state.case).items
        if state.step == 0:
            yield "append the valid trigger in memory before its durable write attempt", replace(
                state,
                step=1,
                items=original + (_trigger("t3"),),
                write_attempts=1,
                events=state.events + ("append-trigger", "write-attempt"),
            )
            return
        restored = mutation != "rollback-missing"
        yield "the failed trigger add write removes the uncommitted appended row", _finish_trigger(
            state,
            step=2,
            items=original if restored else state.items,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-add-pop") if restored else ("write-failed", "mutation-add-memory-only")),
        )
        return

    if state.case == "remove-write-error":
        original = _trigger_initial(state.case).items
        if state.step == 0:
            yield "remove the target trigger in memory before its durable write attempt", replace(
                state,
                step=1,
                items=(original[0], original[2]),
                write_attempts=1,
                events=state.events + ("remove-t2-at-index-1", "write-attempt"),
            )
            return
        restored = mutation != "rollback-missing"
        yield "the failed trigger removal write restores the row at its original index", _finish_trigger(
            state,
            step=2,
            items=original if restored else state.items,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-remove-splice-original-index") if restored else ("write-failed", "mutation-remove-memory-only")),
        )
        return

    if state.case == "toggle-write-error":
        original = _trigger_initial(state.case).items
        if state.step == 0:
            yield "toggle the enabled flag in memory before its durable write attempt", replace(
                state,
                step=1,
                items=((_trigger("t1", False, "cursor-old")),),
                write_attempts=1,
                events=state.events + ("set-enabled-false", "write-attempt"),
            )
            return
        restored = mutation != "rollback-missing"
        yield "the failed enablement write restores the prior boolean flag", _finish_trigger(
            state,
            step=2,
            items=original if restored else state.items,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-enabled-flag") if restored else ("write-failed", "mutation-toggle-memory-only")),
        )
        return

    if state.case == "update-write-error":
        original = _trigger_initial(state.case).items
        if state.step == 0:
            yield "replace the whole trigger state object in memory before its durable write attempt", replace(
                state,
                step=1,
                items=((_trigger("t1", True, "cursor-new")),),
                write_attempts=1,
                events=state.events + ("replace-state-object", "write-attempt"),
            )
            return
        restored = mutation != "rollback-missing"
        yield "the failed cursor update write restores the complete previous state object", _finish_trigger(
            state,
            step=2,
            items=original if restored else state.items,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-whole-state-object") if restored else ("write-failed", "mutation-update-memory-only")),
        )
        return

    if state.case in {"invalid-add", "duplicate-add", "full-add"}:
        accepted = False
        result = {"invalid-add": "invalid", "duplicate-add": "duplicate", "full-add": "full"}[state.case]
        if state.case == "invalid-add" and mutation == "invalid-add-accepted":
            accepted = True
        if state.case == "duplicate-add" and mutation == "duplicate-add-overwrites":
            accepted = True
        if accepted:
            items = state.items + (_trigger("bad id with spaces"),) if state.case == "invalid-add" else (_trigger("t1", False, "overwritten"), state.items[1])
            yield "mutation: a non-addable trigger row mutates memory and reaches the durable write", _finish_trigger(
                state,
                items=items,
                result="added",
                write_attempts=1,
                events=state.events + ("mutation-nonaddable-write",),
            )
            return
        yield "reject invalid, duplicate, or capacity-exceeding additions before memory mutation or durable write", _finish_trigger(
            state,
            result=result,
            events=state.events + (f"add-rejected-{result}",),
        )
        return

    if state.case == "queue-two-writers":
        if state.step == 0:
            yield "the first trigger mutation enters the per-store serialized operation queue", replace(
                state,
                step=1,
                active_first=True,
                events=state.events + ("enter-first",),
            )
            return
        if state.step == 1:
            if mutation == "queue-removed":
                yield "mutation: the second trigger mutation enters while the first write is still active", replace(
                    state,
                    step=2,
                    active_second=True,
                    events=state.events + ("overlap-enter-second",),
                )
                return
            yield "the first trigger mutation finishes before the queued second mutation may enter", replace(
                state,
                step=2,
                active_first=False,
                first_finished=True,
                events=state.events + ("exit-first",),
            )
            return
        if state.step == 2:
            if mutation == "queue-removed":
                yield "mutation: the overlapping trigger writes finish in an uncontrolled order", _finish_trigger(
                    state,
                    step=3,
                    active_first=False,
                    active_second=False,
                    first_finished=True,
                    events=state.events + ("overlap-exit-second", "exit-first"),
                )
                return
            yield "the queued second trigger mutation enters only after the first critical section is closed", replace(
                state,
                step=3,
                active_second=True,
                events=state.events + ("enter-second",),
            )
            return
        yield "the second trigger mutation finishes and the per-store queue tail is empty", _finish_trigger(
            state,
            step=4,
            active_second=False,
            events=state.events + ("exit-second", "queue-tail-empty"),
        )
        return


def malformed_or_duplicate_persisted_triggers_fail_closed(state: TriggerStateModel) -> bool:
    if not state.terminal or state.case not in {"load-duplicate", "load-malformed"}:
        return True
    return state.error == "corrupt" and not state.loaded and state.items == ()


def trigger_load_overflow_is_bounded_to_the_newest_window_and_rewritten(state: TriggerStateModel) -> bool:
    if not state.terminal or state.case != "load-overflow":
        return True
    return (
        len(state.items) == MAX_TRIGGER_COUNT
        and state.items[0][0] == "t2"
        and state.items[-1][0] == f"t{MAX_TRIGGER_COUNT + 1}"
        and state.write_attempts == 1
    )


def failed_trigger_writes_restore_the_exact_previous_record_tuple(state: TriggerStateModel) -> bool:
    if not state.terminal:
        return True
    originals = {
        "add-write-error": _trigger_initial("add-write-error").items,
        "remove-write-error": _trigger_initial("remove-write-error").items,
        "toggle-write-error": _trigger_initial("toggle-write-error").items,
        "update-write-error": _trigger_initial("update-write-error").items,
    }
    if state.case not in originals:
        return True
    return state.error == "write-failed" and state.items == originals[state.case]


def nonaddable_triggers_never_mutate_memory_or_reach_the_durable_write(state: TriggerStateModel) -> bool:
    if not state.terminal or state.case not in {"invalid-add", "duplicate-add", "full-add"}:
        return True
    return state.items == _trigger_initial(state.case).items and state.write_attempts == 0 and state.result in {"invalid", "duplicate", "full"}


def same_instance_trigger_write_operations_never_overlap(state: TriggerStateModel) -> bool:
    if state.active_first and state.active_second:
        return False
    if state.active_second and not state.first_finished:
        return False
    if not state.terminal or state.case != "queue-two-writers":
        return True
    return "enter-first" in state.events and "exit-first" in state.events and "enter-second" in state.events and state.events.index("enter-first") < state.events.index("exit-first") < state.events.index("enter-second")


def fmt_trigger(state: TriggerStateModel) -> str:
    return f"trigger-store[{state.case}, step={state.step}, items={len(state.items)}, writes={state.write_attempts}, err={state.error or '-'}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _outgoing_check(invariant: str, predicate, mutation: OutgoingMutation = "none"):
    return bfs_check(
        model=OUTGOING_MODEL if mutation == "none" else f"{OUTGOING_MODEL}/{mutation}",
        invariant=invariant,
        initial=OUTGOING_INITIAL,
        successors=lambda state: outgoing_steps(state, mutation),
        holds=predicate,
    )


def _trigger_check(invariant: str, predicate, mutation: TriggerMutation = "none"):
    return bfs_check(
        model=TRIGGER_MODEL if mutation == "none" else f"{TRIGGER_MODEL}/{mutation}",
        invariant=invariant,
        initial=TRIGGER_INITIAL,
        successors=lambda state: trigger_steps(state, mutation),
        holds=predicate,
    )


OUTGOING_SPECS = (
    ("malformed outgoing rows fail closed without partial items", malformed_outgoing_rows_fail_closed_without_partial_items),
    ("duplicate persisted outgoing request ids fail closed", duplicate_persisted_outgoing_request_ids_fail_closed),
    ("failed outgoing writes restore the exact pre-write memory state", failed_outgoing_writes_restore_the_exact_pre_write_memory_state),
    ("outgoing registration normalizes bounds and duplicate ids never rewrite", outgoing_registration_normalizes_bounds_and_duplicate_ids_never_rewrite),
    ("same-instance outgoing write operations never overlap", same_instance_outgoing_write_operations_never_overlap),
)

TRIGGER_SPECS = (
    ("malformed or duplicate persisted triggers fail closed", malformed_or_duplicate_persisted_triggers_fail_closed),
    ("trigger load overflow is bounded to the newest window and rewritten", trigger_load_overflow_is_bounded_to_the_newest_window_and_rewritten),
    ("failed trigger writes restore the exact previous record tuple", failed_trigger_writes_restore_the_exact_previous_record_tuple),
    ("nonaddable triggers never mutate memory or reach the durable write", nonaddable_triggers_never_mutate_memory_or_reach_the_durable_write),
    ("same-instance trigger write operations never overlap", same_instance_trigger_write_operations_never_overlap),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_outgoing_check(name, predicate), fmt_outgoing, "proved") for name, predicate in OUTGOING_SPECS]
        checks.extend((_trigger_check(name, predicate), fmt_trigger, "proved") for name, predicate in TRIGGER_SPECS)
        return checks

    outgoing_variants = (
        ("load-accepts-invalid-fields", "mutation accepting malformed outgoing fields reopens partial trust in corrupt state", malformed_outgoing_rows_fail_closed_without_partial_items),
        ("load-accepts-duplicates", "mutation accepting duplicate outgoing IDs breaks request correlation uniqueness", duplicate_persisted_outgoing_request_ids_fail_closed),
        ("register-rollback-missing", "mutation omitting register rollback creates memory-only outgoing requests", failed_outgoing_writes_restore_the_exact_pre_write_memory_state),
        ("respond-rollback-missing", "mutation omitting response rollback creates memory-only response pins", failed_outgoing_writes_restore_the_exact_pre_write_memory_state),
        ("duplicate-overwrites", "mutation overwriting duplicate outgoing IDs rewrites request correlation state", outgoing_registration_normalizes_bounds_and_duplicate_ids_never_rewrite),
        ("queue-removed", "mutation removing the outgoing operation queue overlaps same-instance writes", same_instance_outgoing_write_operations_never_overlap),
    )
    trigger_variants = (
        ("load-accepts-invalid-or-duplicates", "mutation accepting malformed or duplicate triggers breaks fail-closed loading", malformed_or_duplicate_persisted_triggers_fail_closed),
        ("overflow-unbounded", "mutation loading every overflowing trigger breaks the bounded persisted window", trigger_load_overflow_is_bounded_to_the_newest_window_and_rewritten),
        ("rollback-missing", "mutation omitting trigger rollback creates memory-only mutations after failed writes", failed_trigger_writes_restore_the_exact_previous_record_tuple),
        ("invalid-add-accepted", "mutation accepting invalid trigger additions reaches durable state", nonaddable_triggers_never_mutate_memory_or_reach_the_durable_write),
        ("duplicate-add-overwrites", "mutation overwriting duplicate trigger IDs rewrites existing automation state", nonaddable_triggers_never_mutate_memory_or_reach_the_durable_write),
        ("queue-removed", "mutation removing the trigger operation queue overlaps same-store writes", same_instance_trigger_write_operations_never_overlap),
    )

    checks = []
    for mutation, invariant, predicate in outgoing_variants:
        checks.append((_outgoing_check(invariant, predicate, mutation), fmt_outgoing, "counterexample"))
    for mutation, invariant, predicate in trigger_variants:
        checks.append((_trigger_check(invariant, predicate, mutation), fmt_trigger, "counterexample"))
    return checks
