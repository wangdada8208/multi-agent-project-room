"""Model 57 — Wave 112D consent-queue lifecycle, durability, and expiry bounds.

Grounding in Wave 112D (PR #347) on origin/main:

- ``workers/xmtp-member/src/consentQueue.ts`` serializes every write through
  one promise chain, snapshots before mutation, and restores the exact snapshot
  when the durable write fails.
- Persisted queues fail closed when malformed, over the durable item cap, or
  containing duplicate request ids.  Terminal-item eviction is bounded and is
  rolled back if its write fails.
- The lifecycle separates pending/approved/executing/awaiting_receipt from
  terminal states.  ``uncertain`` is never replayed; its patch surface is only
  receipt accounting.  Signed receipts are persisted before resend operations.
- Expiry normalization clamps explicit expiry to the kind TTL and clamps date
  arithmetic to the JavaScript Date range; malformed creation time falls back
  to the epoch instead of producing NaN.

Finite scope: queue, pending, and TTL constants are scaled where needed so all
overflow and eviction branches are reachable.  Production values are pinned by
source anchors.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CONSENT_LIFECYCLE_MODEL = "wave112d-consent-lifecycle-uncertain-receipt-no-replay-boundary"
CONSENT_STORE_MODEL = "wave112d-consent-store-serialized-rollback-transition-patch-boundary"
CONSENT_LOAD_MODEL = "wave112d-consent-load-cap-eviction-failclosed-boundary"
CONSENT_EXPIRY_MODEL = "wave112d-consent-expiry-kind-ttl-safe-date-clamp-boundary"

# ── Machine 1: lifecycle and uncertain receipt boundary ───────────────────

ConsentLifecycleMutation = Literal[
    "none",
    "execute-without-attempt",
    "execute-without-approval",
    "replay-uncertain",
    "patch-status-replay",
    "resend-reexecutes",
]


@dataclass(frozen=True)
class ConsentLifeState:
    status: str = "pending"
    approved_once: bool = False
    attempt_persisted: bool = False
    execution_count: int = 0
    outbox: bool = False
    receipt_persisted: bool = False
    send_attempted: bool = False
    resend_count: int = 0
    patch_count: int = 0
    uncertain_seen: bool = False
    purpose_changed: bool = False


CONSENT_LIFE_INITIAL = (ConsentLifeState(),)


def consent_life_steps(state: ConsentLifeState, mutation: ConsentLifecycleMutation) -> Iterable[tuple[str, ConsentLifeState]]:
    status = state.status
    if status == "pending":
        yield "owner approves the pending consent", replace(state, status="approved", approved_once=True)
        yield "owner denies the pending consent", replace(state, status="denied")
        yield "expiry closes the pending consent", replace(state, status="expired")
        if mutation == "execute-without-approval":
            yield "mutation: execute directly from pending without owner approval", replace(
                state,
                status="executing",
                attempt_persisted=True,
                execution_count=state.execution_count + 1,
            )

    if status == "approved":
        if not state.attempt_persisted:
            yield "release an unstarted approval back to pending before transport", replace(state, status="pending")
        yield "begin execution only after persisting the attempt marker", replace(
            state,
            status="executing",
            attempt_persisted=mutation != "execute-without-attempt",
            execution_count=state.execution_count + 1,
        )
        yield "owner can still deny an approved but unstarted consent", replace(state, status="denied")
        yield "owner can still expire an approved but unstarted consent", replace(state, status="expired")
        yield "reconcile an approved consent to completed without a pending outbox", replace(state, status="completed")
        yield "mark an approved consent uncertain instead of replaying it", replace(
            state, status="uncertain", uncertain_seen=True
        )

    if status == "executing":
        yield "execution becomes ambiguous and enters uncertain", replace(
            state, status="uncertain", uncertain_seen=True
        )
        yield "execution finishes and the signed receipt is persisted before transport", replace(
            state,
            status="awaiting_receipt",
            outbox=True,
            receipt_persisted=True,
        )
        yield "execution completes synchronously with no pending receipt", replace(state, status="completed")
        yield "restart reconciliation turns executing into uncertain rather than replaying", replace(
            state, status="uncertain", uncertain_seen=True
        )

    if status == "awaiting_receipt":
        if state.outbox and state.resend_count < 2:
            yield "resend only the already persisted signed receipt", replace(
                state,
                resend_count=state.resend_count + 1,
                send_attempted=True,
                execution_count=state.execution_count + (1 if mutation == "resend-reexecutes" else 0),
            )
        if state.outbox:
            yield "send the persisted receipt envelope", replace(state, send_attempted=True)
            yield "receipt delivery completes the consent and clears the outbox", replace(
                state, status="completed", outbox=False
            )
        yield "ambiguous receipt transport enters uncertain", replace(
            state, status="uncertain", uncertain_seen=True
        )

    if status == "uncertain":
        if mutation == "replay-uncertain":
            yield "mutation: replay an uncertain external side effect", replace(
                state,
                status="executing",
                execution_count=state.execution_count + 1,
            )
        if state.patch_count < 2:
            replay_patch = mutation == "patch-status-replay"
            yield "patch only receipt accounting on the uncertain terminal item", replace(
                state,
                status="approved" if replay_patch else "uncertain",
                outbox=True,
                receipt_persisted=True,
                patch_count=state.patch_count + 1,
                purpose_changed=state.purpose_changed or replay_patch,
            )
        if state.outbox:
            yield "deliver the uncertain receipt without changing the terminal status", replace(state, outbox=False)


def executing_consent_always_has_a_persisted_attempt_marker(state: ConsentLifeState) -> bool:
    return state.status != "executing" or state.attempt_persisted


def consent_execution_never_replays_a_side_effect(state: ConsentLifeState) -> bool:
    return state.execution_count <= 1


def uncertain_consent_never_returns_to_a_replayable_status(state: ConsentLifeState) -> bool:
    return not (state.uncertain_seen and state.status in {"pending", "approved", "executing"})


def consent_outbox_exists_only_while_receipt_delivery_is_unconfirmed(state: ConsentLifeState) -> bool:
    return not state.outbox or state.status in {"awaiting_receipt", "uncertain"}


def completed_consent_has_no_pending_outbox(state: ConsentLifeState) -> bool:
    return state.status != "completed" or not state.outbox


def consent_receipt_send_requires_a_persisted_signed_receipt(state: ConsentLifeState) -> bool:
    return not state.send_attempted or state.receipt_persisted


def uncertain_receipt_patches_never_change_status_or_application_fields(state: ConsentLifeState) -> bool:
    if state.purpose_changed:
        return False
    return state.patch_count == 0 or state.status == "uncertain"


def consent_execution_requires_prior_owner_approval(state: ConsentLifeState) -> bool:
    return state.execution_count == 0 or state.approved_once


def consent_resend_count_is_bounded_and_never_implies_execution(state: ConsentLifeState) -> bool:
    return state.resend_count <= 2 and (state.resend_count == 0 or state.receipt_persisted)


def fmt_consent_life(state: ConsentLifeState) -> str:
    return f"consentlife[{state.status}, exec={state.execution_count}, outbox={state.outbox}, resend={state.resend_count}]"


# ── Machine 2: serialized store mutation, rollback, and patch surface ─────

@dataclass(frozen=True)
class ConsentItemImage:
    request_id: str
    status: str
    attempt: bool = False
    outbox: bool = False
    purpose_changed: bool = False


CONSENT_OPS = (
    "add-r1",
    "add-r2",
    "add-r1-duplicate",
    "claim-r1-approved",
    "transition-r1-executing",
    "release-r1-after-executing",
    "transition-r1-uncertain",
    "patch-r1-uncertain",
    "claim-r2-approved",
    "release-r2-approved",
    "denyall-requester",
    "illegal-complete-r2",
)

CONSENT_STORE_SCENARIOS = {
    "all-writes-succeed": (),
    "add-write-fails": ("add-r1",),
    "executing-write-fails": ("transition-r1-executing",),
    "patch-write-fails": ("patch-r1-uncertain",),
    "denyall-write-fails": ("denyall-requester",),
}

ConsentStoreMutation = Literal[
    "none",
    "lifo-serializer",
    "overlap-active",
    "no-rollback",
    "skip-durable-write",
    "accept-duplicate-or-illegal",
    "patch-replay-fields",
    "deny-active-work",
    "lose-completion",
]

_CONSENT_TRANSITIONS = {
    "pending": {"approved", "denied", "expired"},
    "approved": {"executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"},
    "executing": {"awaiting_receipt", "completed", "uncertain"},
    "awaiting_receipt": {"awaiting_receipt", "completed", "uncertain"},
    "completed": set(),
    "denied": set(),
    "expired": set(),
    "uncertain": set(),
}


@dataclass(frozen=True)
class ActiveConsentWrite:
    op: str
    snapshot: tuple[ConsentItemImage, ...]


@dataclass(frozen=True)
class ConsentStoreState:
    scenario: str
    arrivals: tuple[str, ...] = CONSENT_OPS
    queued: tuple[str, ...] = ()
    active: tuple[ActiveConsentWrite, ...] = ()
    memory: tuple[ConsentItemImage, ...] = ()
    durable: tuple[ConsentItemImage, ...] = ()
    start_order: tuple[str, ...] = ()
    completed: tuple[str, ...] = ()
    write_attempts: tuple[str, ...] = ()
    write_images: tuple[tuple[str, tuple[ConsentItemImage, ...]], ...] = ()
    outcomes: tuple[tuple[str, str, tuple[ConsentItemImage, ...]], ...] = ()
    rollback_records: tuple[tuple[str, tuple[ConsentItemImage, ...], tuple[ConsentItemImage, ...]], ...] = ()
    events: tuple[str, ...] = ()


CONSENT_STORE_INITIAL = tuple(ConsentStoreState(scenario) for scenario in CONSENT_STORE_SCENARIOS)


def _find_consent(items: tuple[ConsentItemImage, ...], request_id: str) -> ConsentItemImage | None:
    for item in items:
        if item.request_id == request_id:
            return item
    return None


def _replace_consent(items: tuple[ConsentItemImage, ...], replacement: ConsentItemImage) -> tuple[ConsentItemImage, ...]:
    return tuple(replacement if item.request_id == replacement.request_id else item for item in items)


def _apply_consent_op(
    memory: tuple[ConsentItemImage, ...],
    op: str,
    mutation: ConsentStoreMutation,
) -> tuple[tuple[ConsentItemImage, ...] | None, str | None]:
    """Return (image after mutation, rejection).  None image means rejected."""
    if op == "add-r1" or op == "add-r2" or op == "add-r1-duplicate":
        request_id = "r1" if op != "add-r2" else "r2"
        if _find_consent(memory, request_id) is not None and mutation != "accept-duplicate-or-illegal":
            return None, "duplicate"
        return memory + (ConsentItemImage(request_id, "pending"),), None

    if op == "claim-r1-approved" or op == "claim-r2-approved":
        request_id = "r1" if op == "claim-r1-approved" else "r2"
        item = _find_consent(memory, request_id)
        if item is None or "approved" not in _CONSENT_TRANSITIONS[item.status]:
            return None, "illegal-transition"
        return _replace_consent(memory, replace(item, status="approved")), None

    if op == "transition-r1-executing" or op == "transition-r1-uncertain" or op == "illegal-complete-r2":
        if op == "transition-r1-executing":
            request_id, target = "r1", "executing"
        elif op == "transition-r1-uncertain":
            request_id, target = "r1", "uncertain"
        else:
            request_id, target = "r2", "completed"
        item = _find_consent(memory, request_id)
        legal = item is not None and target in _CONSENT_TRANSITIONS[item.status]
        if not legal and mutation != "accept-duplicate-or-illegal":
            return None, "illegal-transition"
        if item is None:
            return None, "illegal-transition"
        return _replace_consent(
            memory,
            replace(item, status=target, attempt=item.attempt or target == "executing"),
        ), None

    if op == "release-r1-after-executing" or op == "release-r2-approved":
        request_id = "r1" if op == "release-r1-after-executing" else "r2"
        item = _find_consent(memory, request_id)
        if item is None or item.status != "approved":
            if mutation == "accept-duplicate-or-illegal" and item is not None:
                return _replace_consent(memory, replace(item, status="pending")), None
            return None, "release-unavailable"
        return _replace_consent(memory, replace(item, status="pending")), None

    if op == "patch-r1-uncertain":
        item = _find_consent(memory, "r1")
        if item is None or item.status != "uncertain":
            return None, "patch-unavailable"
        if mutation == "patch-replay-fields":
            return _replace_consent(memory, replace(item, status="approved", outbox=True, purpose_changed=True)), None
        return _replace_consent(memory, replace(item, outbox=True)), None

    if op == "denyall-requester":
        changed = []
        for item in memory:
            if item.status in {"pending", "approved"}:
                changed.append(replace(item, status="denied"))
            elif mutation == "deny-active-work" and item.status in {"executing", "awaiting_receipt", "uncertain"}:
                changed.append(replace(item, status="denied"))
            else:
                changed.append(item)
        if tuple(changed) == memory:
            return None, "nothing-to-deny"
        return tuple(changed), None

    raise AssertionError(f"unknown consent op {op}")


def _settle_consent_write(state: ConsentStoreState, active_index: int, mutation: ConsentStoreMutation) -> ConsentStoreState:
    active_write = state.active[active_index]
    op = active_write.op
    remaining_active = state.active[:active_index] + state.active[active_index + 1:]
    image, rejection = _apply_consent_op(state.memory, op, mutation)
    memory = state.memory
    durable = state.durable
    events = state.events
    write_attempts = state.write_attempts
    write_images = state.write_images
    outcomes = state.outcomes
    rollback_records = state.rollback_records

    if rejection is not None or image is None:
        outcomes += ((op, rejection or "rejected", memory),)
        events += (f"reject-without-write:{op}",)
    else:
        write_fails = op in CONSENT_STORE_SCENARIOS[state.scenario]
        events += (f"memory-mutate:{op}",)
        if mutation == "skip-durable-write":
            memory = image
            outcomes += ((op, "ok", image),)
            events += (f"mutation-skip-durable-write:{op}", f"return-success:{op}")
        elif write_fails:
            write_attempts += (op,)
            after_failure = image if mutation == "no-rollback" else active_write.snapshot
            rollback_records += ((op, active_write.snapshot, after_failure),)
            memory = after_failure
            outcomes += ((op, "error", after_failure),)
            events += (f"durable-write-failed:{op}", f"rollback:{op}")
        else:
            write_attempts += (op,)
            write_images += ((op, image),)
            memory = image
            durable = image
            outcomes += ((op, "ok", image),)
            events += (f"write-commit:{op}", f"return-success:{op}")

    completed = state.completed if mutation == "lose-completion" else state.completed + (op,)
    return replace(
        state,
        active=remaining_active,
        memory=memory,
        durable=durable,
        completed=completed,
        write_attempts=write_attempts,
        write_images=write_images,
        outcomes=outcomes,
        rollback_records=rollback_records,
        events=state.events,
    )


def consent_store_steps(state: ConsentStoreState, mutation: ConsentStoreMutation) -> Iterable[tuple[str, ConsentStoreState]]:
    if state.arrivals:
        op = state.arrivals[0]
        yield "invoke the next consent write and append it to the promise serializer", replace(
            state,
            arrivals=state.arrivals[1:],
            queued=state.queued + (op,),
        )
    if state.queued and (not state.active or mutation == "overlap-active"):
        index = len(state.queued) - 1 if mutation == "lifo-serializer" else 0
        op = state.queued[index]
        queued = state.queued[:index] + state.queued[index + 1:]
        yield "start one serialized consent write with a deep snapshot", replace(
            state,
            queued=queued,
            active=state.active + (ActiveConsentWrite(op, state.memory),),
            start_order=state.start_order + (op,),
        )
    for index, active_write in enumerate(state.active):
        yield f"settle serialized consent write {active_write.op} through rejection commit or rollback", _settle_consent_write(state, index, mutation)


def consent_serializer_starts_invocations_in_fifo_order(state: ConsentStoreState) -> bool:
    positions = {op: index for index, op in enumerate(CONSENT_OPS)}
    indexes = [positions[op] for op in state.start_order]
    return all(left < right for left, right in zip(indexes, indexes[1:]))


def consent_serializer_never_overlaps_active_writes(state: ConsentStoreState) -> bool:
    return len(state.active) <= 1


def consent_failed_durable_writes_restore_the_exact_snapshot(state: ConsentStoreState) -> bool:
    return all(after == snapshot for _, snapshot, after in state.rollback_records)


def consent_successful_writes_persist_the_exact_memory_image(state: ConsentStoreState) -> bool:
    for op, result, image in state.outcomes:
        if result == "ok" and (op, image) not in state.write_images:
            return False
    return True


def consent_rejections_never_attempt_durable_writes(state: ConsentStoreState) -> bool:
    for op, result, _ in state.outcomes:
        if result != "ok" and result != "error" and op in state.write_attempts:
            return False
    return True


def consent_request_ids_never_duplicate_in_memory_or_durable(state: ConsentStoreState) -> bool:
    memory_ids = [item.request_id for item in state.memory]
    durable_ids = [item.request_id for item in state.durable]
    return len(set(memory_ids)) == len(memory_ids) and len(set(durable_ids)) == len(durable_ids)


def release_after_execution_never_returns_consent_to_pending(state: ConsentStoreState) -> bool:
    for op, result, image in state.outcomes:
        if op != "release-r1-after-executing" or result != "ok":
            continue
        item = _find_consent(image, "r1")
        if item is not None and item.attempt:
            return False
    return True


def uncertain_patches_never_change_status_or_nonreceipt_fields(state: ConsentStoreState) -> bool:
    patched = any(op == "patch-r1-uncertain" and result == "ok" for op, result, _ in state.outcomes)
    if not patched:
        return True
    item = _find_consent(state.memory, "r1") or _find_consent(state.durable, "r1")
    return item is not None and item.status == "uncertain" and not item.purpose_changed


def denial_cascades_never_rewrite_active_or_uncertain_work(state: ConsentStoreState) -> bool:
    denied = any(op == "denyall-requester" and result == "ok" for op, result, _ in state.outcomes)
    if not denied:
        return True
    item = _find_consent(state.memory, "r1")
    return item is None or item.status != "denied" or not item.attempt


def every_invoked_consent_write_settles_exactly_once(state: ConsentStoreState) -> bool:
    if state.arrivals or state.queued or state.active:
        return True
    return sorted(state.completed) == sorted(CONSENT_OPS) and len(set(state.completed)) == len(state.completed)


def fmt_consent_store(state: ConsentStoreState) -> str:
    return f"consentstore[q={state.queued}, active={len(state.active)}, memory={state.memory}]"


# ── Machine 3: persisted caps, duplicate fail-close, and terminal eviction ─

QUEUE_CAP = 3
PENDING_CAP = 2
PER_REQUESTER_PENDING_CAP = 1

# item tuple entries are (request_id, status, requester)
_CONSENT_LOAD_CASES = {
    "valid-load-add": ((("r1", "pending", "a"),), "add-new", False),
    "overcap-load": ((("r1", "pending", "a"), ("r2", "pending", "a"), ("r3", "completed", "a"), ("r4", "completed", "a")), "none", False),
    "duplicate-load": ((("r1", "pending", "a"), ("r1", "completed", "a")), "none", False),
    "corrupt-load": ((), "corrupt", False),
    "eviction-success": ((("c1", "completed", "a"), ("c2", "denied", "a"), ("c3", "expired", "a")), "add-new", False),
    "eviction-write-failure": ((("c1", "completed", "a"), ("c2", "denied", "a"), ("c3", "expired", "a")), "add-new", True),
    "no-terminal-full": ((("p1", "pending", "a"), ("p2", "approved", "a"), ("p3", "executing", "a")), "add-new", False),
    "global-pending-full": ((("p1", "pending", "a"), ("p2", "pending", "b"), ("c1", "completed", "a")), "add-new", False),
    "requester-pending-full": ((("p1", "pending", "a"), ("c1", "completed", "a"), ("c2", "denied", "a")), "add-same-requester", False),
    "duplicate-live-add": ((("r1", "pending", "a"),), "add-duplicate", False),
}

ConsentLoadMutation = Literal[
    "none",
    "load-overcap-truncate",
    "tolerate-duplicate-load",
    "evict-active-work",
    "no-eviction-rollback",
    "ignore-pending-caps",
]

_TERMINAL_CONSENT_STATUSES = {"completed", "denied", "expired", "uncertain"}


@dataclass(frozen=True)
class ConsentLoadState:
    case: str
    terminal: bool = False
    outcome: str = ""
    memory: tuple[tuple[str, str, str], ...] = ()
    write_attempted: bool = False
    events: tuple[str, ...] = ()


CONSENT_LOAD_INITIAL = tuple(ConsentLoadState(case) for case in _CONSENT_LOAD_CASES)


def consent_load_steps(state: ConsentLoadState, mutation: ConsentLoadMutation) -> Iterable[tuple[str, ConsentLoadState]]:
    if state.terminal:
        return
    items, action, write_fails = _CONSENT_LOAD_CASES[state.case]
    events = state.events + ("read-consent-queue-nofollow",)
    if action == "corrupt":
        yield "reject malformed queue JSON fail closed", replace(
            state, terminal=True, outcome="error-corrupt", events=events + ("parse-fail-closed",)
        )
        return

    if len(items) > QUEUE_CAP:
        if mutation == "load-overcap-truncate":
            items = items[:QUEUE_CAP]
            events += ("mutation-load-overcap-truncate",)
        else:
            yield "reject a persisted queue above the durable item cap fail closed", replace(
                state, terminal=True, outcome="error-corrupt", events=events + ("overcap-fail-closed",)
            )
            return

    ids = [item[0] for item in items]
    if len(set(ids)) != len(ids):
        if mutation == "tolerate-duplicate-load":
            events += ("mutation-tolerate-duplicate-load",)
        else:
            yield "reject duplicate persisted request ids fail closed", replace(
                state, terminal=True, outcome="error-corrupt", events=events + ("duplicate-request-id-fail-closed",)
            )
            return

    memory = tuple(items)
    if action == "none":
        yield "load a bounded unique queue without mutation", replace(
            state, terminal=True, outcome="loaded", memory=memory, events=events + ("adopt-valid-queue",)
        )
        return

    requester = "a" if action == "add-same-requester" else "b"
    new_id = "r1" if action == "add-duplicate" else "new"
    if new_id in ids:
        yield "reject a duplicate live request id before mutation or durable write", replace(
            state, terminal=True, outcome="duplicate", memory=memory, events=events + ("duplicate-live-add-no-write",)
        )
        return

    pending_total = sum(1 for _, status, _ in memory if status == "pending")
    pending_requester = sum(1 for _, status, owner in memory if status == "pending" and owner == requester)
    if mutation != "ignore-pending-caps" and (pending_total >= PENDING_CAP or pending_requester >= PER_REQUESTER_PENDING_CAP):
        yield "reject additions at the global or per-requester pending cap before eviction and write", replace(
            state, terminal=True, outcome="full", memory=memory, events=events + ("pending-cap-no-write",)
        )
        return
    if mutation == "ignore-pending-caps":
        events += ("mutation-ignore-pending-caps",)

    write_attempted = False
    while len(memory) >= QUEUE_CAP:
        eviction_index = None
        for index, (_, status, _) in enumerate(memory):
            terminal_status = status in _TERMINAL_CONSENT_STATUSES or mutation == "evict-active-work"
            if terminal_status:
                eviction_index = index
                break
        if eviction_index is None:
            yield "return full when no terminal item can be evicted", replace(
                state, terminal=True, outcome="full", memory=memory, events=events + ("no-terminal-eviction-no-write",)
            )
            return
        victim = memory[eviction_index]
        memory = memory[:eviction_index] + memory[eviction_index + 1:]
        events += (f"evict-{victim[1]}:{victim[0]}",)

    memory = memory + ((new_id, "pending", requester),)
    write_attempted = True
    if write_fails:
        rolled_back = memory if mutation == "no-eviction-rollback" else tuple(items)
        yield "roll back the terminal eviction and the new pending row when the durable write fails", replace(
            state,
            terminal=True,
            outcome="error-write",
            memory=rolled_back,
            write_attempted=write_attempted,
            events=events + ("durable-write-failed", "rollback-eviction-and-add"),
        )
        return

    yield "evict only terminal rows then persist the bounded queue with the new pending row", replace(
        state,
        terminal=True,
        outcome="added",
        memory=memory,
        write_attempted=write_attempted,
        events=events + ("write-bounded-queue",),
    )


def corrupt_overcap_or_duplicate_persisted_consent_queues_fail_closed(state: ConsentLoadState) -> bool:
    if not state.terminal or state.case not in {"overcap-load", "duplicate-load", "corrupt-load"}:
        return True
    return state.outcome == "error-corrupt" and not state.memory


def consent_pending_caps_reject_before_eviction_or_write(state: ConsentLoadState) -> bool:
    if not state.terminal or state.case not in {"global-pending-full", "requester-pending-full"}:
        return True
    return state.outcome == "full" and not state.write_attempted and not any(event.startswith("evict-") for event in state.events)


def consent_eviction_never_removes_live_work(state: ConsentLoadState) -> bool:
    for event in state.events:
        if event.startswith("evict-") and not event.split(":", 1)[0].removeprefix("evict-") in _TERMINAL_CONSENT_STATUSES:
            return False
    return True


def failed_consent_eviction_write_restores_the_exact_loaded_image(state: ConsentLoadState) -> bool:
    if not state.terminal or state.case != "eviction-write-failure":
        return True
    items, _, _ = _CONSENT_LOAD_CASES[state.case]
    return state.outcome == "error-write" and state.memory == tuple(items)


def full_consent_queue_without_terminal_rows_never_evicts_or_writes(state: ConsentLoadState) -> bool:
    if not state.terminal or state.case != "no-terminal-full":
        return True
    items, _, _ = _CONSENT_LOAD_CASES[state.case]
    return state.outcome == "full" and state.memory == tuple(items) and not state.write_attempted


def successful_consent_eviction_keeps_queue_bounded_and_adds_one_pending_row(state: ConsentLoadState) -> bool:
    if not state.terminal or state.case != "eviction-success":
        return True
    return (
        state.outcome == "added"
        and len(state.memory) <= QUEUE_CAP
        and sum(1 for item in state.memory if item[0] == "new" and item[1] == "pending") == 1
    )


def fmt_consent_load(state: ConsentLoadState) -> str:
    return f"consentload[{state.case}, outcome={state.outcome or '-'}, memory={len(state.memory)}]"


# ── Machine 4: kind TTL and safe JavaScript Date arithmetic ───────────────

MAX_DATE_UNIX_MS = 8_640_000_000_000_000
DATA_TTL_MS = 10 * 60 * 1000
ACTION_TTL_MS = 24 * 60 * 60 * 1000

# case -> (kind, created ms or None for malformed, explicit expiry ms or None, explicit expiry present/parseable)
_CONSENT_EXPIRY_CASES = {
    "data-default": ("data", 1_000_000, None, False),
    "action-default": ("action", 1_000_000, None, False),
    "data-explicit-within": ("data", 1_000_000, 1_100_000, True),
    "data-explicit-beyond": ("data", 1_000_000, 1_000_000 + DATA_TTL_MS + 1, True),
    "action-explicit-beyond": ("action", 1_000_000, 1_000_000 + ACTION_TTL_MS + 1, True),
    "malformed-expiry": ("data", 1_000_000, None, True),
    "invalid-created": ("data", None, None, False),
    "near-positive-max": ("data", MAX_DATE_UNIX_MS - 1, None, False),
    "near-negative-max": ("action", -MAX_DATE_UNIX_MS + 1, None, False),
}

ConsentExpiryMutation = Literal[
    "none",
    "trust-explicit-expiry",
    "unclamped-overflow",
    "invalid-created-nan",
    "malformed-expiry-extends",
    "non-iso-output",
]


@dataclass(frozen=True)
class ConsentExpiryState:
    case: str
    terminal: bool = False
    normalized_ms: int | None = None
    iso_utc: bool = False
    events: tuple[str, ...] = ()


CONSENT_EXPIRY_INITIAL = tuple(ConsentExpiryState(case) for case in _CONSENT_EXPIRY_CASES)


def _clamp_date_ms(value: int) -> int:
    return max(-MAX_DATE_UNIX_MS, min(MAX_DATE_UNIX_MS, value))


def _kind_ttl(kind: str) -> int:
    return ACTION_TTL_MS if kind == "action" else DATA_TTL_MS


def consent_expiry_steps(state: ConsentExpiryState, mutation: ConsentExpiryMutation) -> Iterable[tuple[str, ConsentExpiryState]]:
    if state.terminal:
        return
    kind, created, explicit, explicit_present = _CONSENT_EXPIRY_CASES[state.case]
    ttl = _kind_ttl(kind)
    if created is None and mutation == "invalid-created-nan":
        normalized = None
        yield "mutation: preserve NaN creation arithmetic in expiry", replace(
            state, terminal=True, normalized_ms=None, events=("mutation-invalid-created-nan",)
        )
        return
    safe_created = 0 if created is None else created
    unclamped_latest = safe_created + ttl
    latest = unclamped_latest if mutation == "unclamped-overflow" else _clamp_date_ms(unclamped_latest)
    if explicit_present and explicit is not None and mutation == "trust-explicit-expiry":
        chosen = explicit
    elif explicit_present and explicit is not None:
        chosen = min(explicit, latest)
    elif explicit_present and mutation == "malformed-expiry-extends":
        chosen = latest + 1
    else:
        chosen = latest
    yield "normalize expiry by kind TTL with explicit-time minimum and safe Date clamping", replace(
        state,
        terminal=True,
        normalized_ms=chosen,
        iso_utc=mutation != "non-iso-output",
        events=("normalize-created", "clamp-kind-ttl", "serialize-iso-utc"),
    )


def consent_expiry_is_finite_and_inside_the_javascript_date_range(state: ConsentExpiryState) -> bool:
    if not state.terminal:
        return True
    return state.normalized_ms is not None and abs(state.normalized_ms) <= MAX_DATE_UNIX_MS


def consent_expiry_never_exceeds_the_kind_ttl_from_creation(state: ConsentExpiryState) -> bool:
    if not state.terminal or state.normalized_ms is None:
        return True
    kind, created, _, _ = _CONSENT_EXPIRY_CASES[state.case]
    safe_created = 0 if created is None else created
    return state.normalized_ms - safe_created <= _kind_ttl(kind)


def consent_explicit_earlier_expiry_is_preserved_not_extended(state: ConsentExpiryState) -> bool:
    if not state.terminal or state.case != "data-explicit-within" or state.normalized_ms is None:
        return True
    _, _, explicit, _ = _CONSENT_EXPIRY_CASES[state.case]
    return state.normalized_ms == explicit


def malformed_or_missing_consent_expiry_defaults_to_clamped_kind_ttl(state: ConsentExpiryState) -> bool:
    if not state.terminal or state.case not in {"data-default", "action-default", "malformed-expiry"} or state.normalized_ms is None:
        return True
    kind, created, _, _ = _CONSENT_EXPIRY_CASES[state.case]
    expected = _clamp_date_ms((created or 0) + _kind_ttl(kind))
    return state.normalized_ms == expected


def invalid_consent_creation_time_normalizes_to_epoch(state: ConsentExpiryState) -> bool:
    if not state.terminal or state.case != "invalid-created" or state.normalized_ms is None:
        return True
    return state.normalized_ms == DATA_TTL_MS


def consent_kind_ttls_are_the_action_and_data_production_boundaries(state: ConsentExpiryState) -> bool:
    if not state.terminal or state.case not in {"data-default", "action-default"} or state.normalized_ms is None:
        return True
    kind, created, _, _ = _CONSENT_EXPIRY_CASES[state.case]
    return state.normalized_ms - (created or 0) == _kind_ttl(kind)


def consent_expiry_is_serialized_as_iso_utc(state: ConsentExpiryState) -> bool:
    return not state.terminal or state.iso_utc


def fmt_consent_expiry(state: ConsentExpiryState) -> str:
    return f"consentexpiry[{state.case}, normalized={state.normalized_ms}]"


# ── Check wiring ───────────────────────────────────────────────────────────


def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


CONSENT_LIFE_SPECS = (
    ("executing consent always has a persisted attempt marker", executing_consent_always_has_a_persisted_attempt_marker),
    ("consent execution never replays a side effect", consent_execution_never_replays_a_side_effect),
    ("uncertain consent never returns to a replayable status", uncertain_consent_never_returns_to_a_replayable_status),
    ("consent outbox exists only while receipt delivery is unconfirmed", consent_outbox_exists_only_while_receipt_delivery_is_unconfirmed),
    ("completed consent has no pending outbox", completed_consent_has_no_pending_outbox),
    ("consent receipt send requires a persisted signed receipt", consent_receipt_send_requires_a_persisted_signed_receipt),
    ("uncertain receipt patches never change status or application fields", uncertain_receipt_patches_never_change_status_or_application_fields),
    ("consent execution requires prior owner approval", consent_execution_requires_prior_owner_approval),
    ("consent resend count is bounded and never implies execution", consent_resend_count_is_bounded_and_never_implies_execution),
)

CONSENT_STORE_SPECS = (
    ("consent serializer starts invoked writes in FIFO order", consent_serializer_starts_invocations_in_fifo_order),
    ("consent serializer never overlaps active writes", consent_serializer_never_overlaps_active_writes),
    ("consent failed durable writes restore the exact snapshot", consent_failed_durable_writes_restore_the_exact_snapshot),
    ("consent successful writes persist the exact memory image", consent_successful_writes_persist_the_exact_memory_image),
    ("consent rejections never attempt durable writes", consent_rejections_never_attempt_durable_writes),
    ("consent request ids never duplicate in memory or durable state", consent_request_ids_never_duplicate_in_memory_or_durable),
    ("release after execution never returns consent to pending", release_after_execution_never_returns_consent_to_pending),
    ("uncertain patches never change status or nonreceipt fields", uncertain_patches_never_change_status_or_nonreceipt_fields),
    ("denial cascades never rewrite active or uncertain work", denial_cascades_never_rewrite_active_or_uncertain_work),
    ("every invoked consent write settles exactly once", every_invoked_consent_write_settles_exactly_once),
)

CONSENT_LOAD_SPECS = (
    ("corrupt overcap or duplicate persisted consent queues fail closed", corrupt_overcap_or_duplicate_persisted_consent_queues_fail_closed),
    ("consent pending caps reject before eviction or write", consent_pending_caps_reject_before_eviction_or_write),
    ("consent eviction never removes live work", consent_eviction_never_removes_live_work),
    ("failed consent eviction writes restore the exact loaded image", failed_consent_eviction_write_restores_the_exact_loaded_image),
    ("full consent queues without terminal rows never evict or write", full_consent_queue_without_terminal_rows_never_evicts_or_writes),
    ("successful consent eviction keeps the queue bounded and adds one pending row", successful_consent_eviction_keeps_queue_bounded_and_adds_one_pending_row),
)

CONSENT_EXPIRY_SPECS = (
    ("consent expiry is finite and inside the JavaScript Date range", consent_expiry_is_finite_and_inside_the_javascript_date_range),
    ("consent expiry never exceeds the kind TTL from creation", consent_expiry_never_exceeds_the_kind_ttl_from_creation),
    ("consent explicit earlier expiry is preserved not extended", consent_explicit_earlier_expiry_is_preserved_not_extended),
    ("malformed or missing consent expiry defaults to clamped kind TTL", malformed_or_missing_consent_expiry_defaults_to_clamped_kind_ttl),
    ("invalid consent creation time normalizes to epoch", invalid_consent_creation_time_normalizes_to_epoch),
    ("consent kind TTLs are the production action and data boundaries", consent_kind_ttls_are_the_action_and_data_production_boundaries),
    ("consent expiry is serialized as ISO UTC", consent_expiry_is_serialized_as_iso_utc),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(CONSENT_LIFECYCLE_MODEL, name, CONSENT_LIFE_INITIAL, consent_life_steps, predicate), fmt_consent_life, "proved")
            for name, predicate in CONSENT_LIFE_SPECS
        ]
        checks.extend(
            (_check(CONSENT_STORE_MODEL, name, CONSENT_STORE_INITIAL, consent_store_steps, predicate), fmt_consent_store, "proved")
            for name, predicate in CONSENT_STORE_SPECS
        )
        checks.extend(
            (_check(CONSENT_LOAD_MODEL, name, CONSENT_LOAD_INITIAL, consent_load_steps, predicate), fmt_consent_load, "proved")
            for name, predicate in CONSENT_LOAD_SPECS
        )
        checks.extend(
            (_check(CONSENT_EXPIRY_MODEL, name, CONSENT_EXPIRY_INITIAL, consent_expiry_steps, predicate), fmt_consent_expiry, "proved")
            for name, predicate in CONSENT_EXPIRY_SPECS
        )
        return checks

    checks = []
    lifecycle_variants = (
        ("execute-without-attempt", "mutation executing before the attempt marker loses crash reconciliation", executing_consent_always_has_a_persisted_attempt_marker),
        ("execute-without-approval", "mutation executing without approval bypasses owner consent", consent_execution_requires_prior_owner_approval),
        ("replay-uncertain", "mutation replaying uncertain work can duplicate an external side effect", uncertain_consent_never_returns_to_a_replayable_status),
        ("patch-status-replay", "mutation letting receipt patches edit status reopens the replay lane", uncertain_receipt_patches_never_change_status_or_application_fields),
        ("resend-reexecutes", "mutation reexecuting during receipt resend violates exactly-once execution", consent_execution_never_replays_a_side_effect),
    )
    checks.extend(
        (_check(CONSENT_LIFECYCLE_MODEL, invariant, CONSENT_LIFE_INITIAL, consent_life_steps, predicate, mutation), fmt_consent_life, "counterexample")
        for mutation, invariant, predicate in lifecycle_variants
    )
    store_variants = (
        ("lifo-serializer", "mutation pumping consent writes LIFO reorders durable lifecycle transitions", consent_serializer_starts_invocations_in_fifo_order),
        ("overlap-active", "mutation overlapping consent writes breaks atomic queue ownership", consent_serializer_never_overlaps_active_writes),
        ("no-rollback", "mutation skipping rollback leaves volatile state ahead of durable consent state", consent_failed_durable_writes_restore_the_exact_snapshot),
        ("skip-durable-write", "mutation reporting success without a durable write loses consent state after restart", consent_successful_writes_persist_the_exact_memory_image),
        ("accept-duplicate-or-illegal", "mutation accepting duplicate ids or illegal transitions creates replay lanes", consent_request_ids_never_duplicate_in_memory_or_durable),
        ("patch-replay-fields", "mutation patching status through the receipt lane reopens execution", uncertain_patches_never_change_status_or_nonreceipt_fields),
        ("deny-active-work", "mutation denying active or uncertain work erases the true execution state", denial_cascades_never_rewrite_active_or_uncertain_work),
        ("lose-completion", "mutation losing settlement breaks exactly-once serializer accounting", every_invoked_consent_write_settles_exactly_once),
    )
    checks.extend(
        (_check(CONSENT_STORE_MODEL, invariant, CONSENT_STORE_INITIAL, consent_store_steps, predicate, mutation), fmt_consent_store, "counterexample")
        for mutation, invariant, predicate in store_variants
    )
    load_variants = (
        ("load-overcap-truncate", "mutation truncating an overcap persisted queue hides durable corruption", corrupt_overcap_or_duplicate_persisted_consent_queues_fail_closed),
        ("tolerate-duplicate-load", "mutation tolerating duplicate persisted ids creates a replay lane", corrupt_overcap_or_duplicate_persisted_consent_queues_fail_closed),
        ("evict-active-work", "mutation evicting live work destroys pending or executing consent state", consent_eviction_never_removes_live_work),
        ("no-eviction-rollback", "mutation failing to roll back eviction loses durable terminal history", failed_consent_eviction_write_restores_the_exact_loaded_image),
        ("ignore-pending-caps", "mutation ignoring pending caps admits unbounded approval backlog", consent_pending_caps_reject_before_eviction_or_write),
    )
    checks.extend(
        (_check(CONSENT_LOAD_MODEL, invariant, CONSENT_LOAD_INITIAL, consent_load_steps, predicate, mutation), fmt_consent_load, "counterexample")
        for mutation, invariant, predicate in load_variants
    )
    expiry_variants = (
        ("trust-explicit-expiry", "mutation trusting explicit expiry extends consent beyond its kind TTL", consent_expiry_never_exceeds_the_kind_ttl_from_creation),
        ("unclamped-overflow", "mutation leaving Date arithmetic unclamped produces nonfinite expiry", consent_expiry_is_finite_and_inside_the_javascript_date_range),
        ("invalid-created-nan", "mutation preserving NaN creation time poisons expiry comparison", consent_expiry_is_finite_and_inside_the_javascript_date_range),
        ("malformed-expiry-extends", "mutation extending malformed expiry hides parser failure", malformed_or_missing_consent_expiry_defaults_to_clamped_kind_ttl),
        ("non-iso-output", "mutation writing non ISO expiry breaks the durable timestamp contract", consent_expiry_is_serialized_as_iso_utc),
    )
    checks.extend(
        (_check(CONSENT_EXPIRY_MODEL, invariant, CONSENT_EXPIRY_INITIAL, consent_expiry_steps, predicate, mutation), fmt_consent_expiry, "counterexample")
        for mutation, invariant, predicate in expiry_variants
    )
    return checks
