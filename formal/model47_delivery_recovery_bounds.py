"""Model 47 — bounded delivery sweeping and task reconciliation recovery boundaries.

Grounding (real source at origin/main a1a9e07):

- ``backend/app/chat/delivery_sweeper.py`` validates ``run_once(limit)`` with
  ``type(limit) is int`` and ``1 <= limit <= 50``, selects only acked deliveries
  whose leases expired on active tasks in lease/task order, fences each row in
  its own transaction, isolates one item exception, records the first error,
  finishes the bounded batch, increments metrics, and only then re-raises that
  first error.  Notification is strictly after commit; notification failure does
  not undo durable fencing.  ``expire_delivery`` rechecks current state through
  a conditional update, so concurrent sweepers have one durable winner.
- ``backend/app/chat/task_reconciler.py`` serializes scans with a lock, prunes
  offline sockets, scans at most 16 live sockets per pass, applies the 1..50
  batch constructor bound, scopes agent rows to the connected agent and room
  rows to the room channel, keeps cancellation and room compensation frames
  metadata-only, isolates individual repair exceptions so later repairs still
  run, rechecks state/attempt/lease before re-offering, deduplicates exact
  frames, rate-limits retryable control frames to two seconds, and caps the
  sent cache at 4096 entries.

Finite scope: SQL rows are symbolic representatives of the states named in the
queries.  One row of each relevant class is enough to cross the security and
recovery branches.  The two-sweeper race has two interleaved workers because a
third worker adds no new safety shape.  Monotonic retry time uses integer
seconds around the exact two-second boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SWEEP_MODEL = "delivery-sweeper-item-isolation-and-commit-boundary"
RACE_MODEL = "delivery-sweeper-concurrent-single-winner"
RECON_MODEL = "task-reconciler-scope-repair-and-frame-boundary"
DEDUPE_MODEL = "task-reconciler-retry-dedupe-and-cache-boundary"

SweepMutation = Literal[
    "none",
    "invalid-limit-accepted",
    "candidate-filter-removed",
    "item-failure-aborts-batch",
    "first-error-swallowed",
    "broadcast-before-commit",
]
RaceMutation = Literal["none", "cas-removed"]
ReconMutation = Literal[
    "none",
    "cross-scope-included",
    "cancel-carries-body",
    "repair-failure-aborts",
    "repair-recheck-removed",
    "room-frame-includes-body",
    "batch-unbounded",
]
DedupeMutation = Literal["none", "duplicate-immediately", "cache-unbounded"]


# ── Machine 1: bounded sweeper batch and item isolation ──────────────────


SWEEP_SCENARIOS = (
    "valid_two_good",
    "first_bad_then_good",
    "good_bad_good",
    "broadcast_failure",
    "already_renewed_noop",
    "invalid_zero",
    "invalid_51",
    "invalid_bool",
)

ITEMS = {
    "valid_two_good": ("good", "good"),
    "first_bad_then_good": ("bad", "good"),
    "good_bad_good": ("good", "bad", "good"),
    "broadcast_failure": ("good",),
    "already_renewed_noop": ("renewed",),
    "invalid_zero": (),
    "invalid_51": (),
    "invalid_bool": (),
}


@dataclass(frozen=True)
class SweepState:
    scenario: str
    stage: str = "validate"  # validate / scan / item / finish / terminal
    terminal: bool = False
    limit_rejected: bool = False
    candidates: int = 0
    ineligible_candidates: int = 0
    index: int = 0
    good_fenced: int = 0
    bad_seen: int = 0
    processed_after_first_bad: int = 0
    first_error: bool = False
    first_error_raised: bool = False
    early_error_raised: bool = False
    committed: bool = False
    broadcast_attempted: bool = False
    broadcast_before_commit: bool = False
    broadcast_failed: bool = False
    rolled_back_good: bool = False
    metrics_incremented: bool = False


SWEEP_INITIAL = tuple(SweepState(scenario) for scenario in SWEEP_SCENARIOS)


def _sweep_terminal(state: SweepState, **updates) -> SweepState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _sweep_steps(state: SweepState, mutation: SweepMutation) -> Iterable[tuple[str, SweepState]]:
    if state.terminal:
        return

    scenario = state.scenario
    if state.stage == "validate":
        invalid = scenario in {"invalid_zero", "invalid_51", "invalid_bool"}
        if invalid and mutation != "invalid-limit-accepted":
            yield "non-int bool zero negative and over-50 limits are rejected before any database scan", _sweep_terminal(
                state,
                limit_rejected=True,
            )
            return
        action = "the exact integer limit passes validation"
        if invalid:
            action = "mutation: an invalid sweep limit is accepted"
        yield action, replace(state, stage="scan")
        return

    if state.stage == "scan":
        items = ITEMS[scenario]
        if mutation == "candidate-filter-removed" and scenario == "valid_two_good":
            yield "mutation: the candidate query includes fresh terminal or over-limit deliveries", replace(
                state,
                stage="item",
                candidates=51,
                ineligible_candidates=1,
            )
            return
        yield "the scan selects only acked expired active-task deliveries in bounded deterministic order", replace(
            state,
            stage="item" if items else "finish",
            candidates=len(items),
        )
        return

    if state.stage == "item":
        items = ITEMS[scenario]
        if state.index >= len(items):
            yield "all selected rows have had their isolated item transaction", replace(state, stage="finish")
            return
        item = items[state.index]
        next_index = state.index + 1
        if item == "bad":
            if mutation == "item-failure-aborts-batch":
                yield "mutation: the first bad item raises immediately and suppresses the rest of the batch", _sweep_terminal(
                    state,
                    bad_seen=state.bad_seen + 1,
                    first_error=True,
                    first_error_raised=True,
                    early_error_raised=True,
                )
                return
            yield "one bad item rolls back only its own transaction and is remembered as the first error", replace(
                state,
                index=next_index,
                bad_seen=state.bad_seen + 1,
                first_error=True,
                processed_after_first_bad=state.processed_after_first_bad if state.first_error else 0,
            )
            return
        if item == "renewed":
            yield "the durable conditional update rechecks the row and a renewed lease is a no-op", replace(
                state,
                index=next_index,
                processed_after_first_bad=state.processed_after_first_bad + (1 if state.first_error else 0),
            )
            return

        commit_first = mutation != "broadcast-before-commit"
        if commit_first:
            yield "expire_delivery commits durable fencing before any process-local notification", replace(
                state,
                index=next_index,
                good_fenced=state.good_fenced + 1,
                committed=True,
                broadcast_attempted=True,
                broadcast_failed=scenario == "broadcast_failure",
                processed_after_first_bad=state.processed_after_first_bad + (1 if state.first_error else 0),
            )
        else:
            yield "mutation: the notification is attempted before durable commit", replace(
                state,
                index=next_index,
                good_fenced=state.good_fenced + 1,
                committed=True,
                broadcast_attempted=True,
                broadcast_before_commit=True,
                broadcast_failed=scenario == "broadcast_failure",
                rolled_back_good=True,
                processed_after_first_bad=state.processed_after_first_bad + (1 if state.first_error else 0),
            )
        return

    if state.stage == "finish":
        if state.first_error and mutation == "first-error-swallowed":
            yield "mutation: the first item error is swallowed after the batch", _sweep_terminal(
                state,
                metrics_incremented=True,
            )
            return
        if state.first_error:
            yield "the batch completes, metrics are incremented, and only then the first item error is raised", _sweep_terminal(
                state,
                metrics_incremented=True,
                first_error_raised=True,
            )
            return
        yield "a clean bounded batch increments expired metrics and returns its changed count", _sweep_terminal(
            state,
            metrics_incremented=True,
        )


def sweep_batch_limit_is_exactly_one_to_fifty_int(state: SweepState) -> bool:
    if state.scenario in {"invalid_zero", "invalid_51", "invalid_bool"}:
        return state.limit_rejected or not state.terminal
    return True


def sweep_candidates_are_bounded_and_eligible(state: SweepState) -> bool:
    return state.candidates <= 50 and state.ineligible_candidates == 0


def one_bad_sweep_item_does_not_block_the_rest(state: SweepState) -> bool:
    if state.scenario not in {"first_bad_then_good", "good_bad_good"} or not state.terminal:
        return True
    return state.bad_seen == 1 and state.good_fenced >= 1 and state.processed_after_first_bad >= 1


def first_sweep_item_error_is_raised_only_after_batch_completion(state: SweepState) -> bool:
    if state.scenario not in {"first_bad_then_good", "good_bad_good"} or not state.terminal:
        return True
    return state.first_error_raised and not state.early_error_raised and state.metrics_incremented


def sweep_notification_follows_commit_and_never_rolls_back_fencing(state: SweepState) -> bool:
    if state.broadcast_before_commit:
        return False
    if state.scenario == "broadcast_failure" and state.terminal:
        return state.committed and state.broadcast_failed and not state.rolled_back_good
    return True


def fmt_sweep(state: SweepState) -> str:
    return (
        f"sweep[{state.scenario}, stage={state.stage}, cand={state.candidates}, idx={state.index}, good={state.good_fenced}, "
        f"bad={state.bad_seen}, afterBad={state.processed_after_first_bad}, err={state.first_error_raised}/{state.early_error_raised}, "
        f"commit={state.committed}, bcast={state.broadcast_attempted}/{state.broadcast_failed}]"
    )


# ── Machine 2: two sweepers, one durable winner ──────────────────────────


@dataclass(frozen=True)
class RaceState:
    a_phase: str = "idle"  # idle / tried / done
    b_phase: str = "idle"
    winner: str = ""
    uncertain_writes: int = 0
    frames: int = 0
    terminal: bool = False


RACE_INITIAL = (RaceState(),)


def _race_steps(state: RaceState, mutation: RaceMutation) -> Iterable[tuple[str, RaceState]]:
    if state.terminal:
        return
    if state.a_phase == "done" and state.b_phase == "done":
        yield "both sweeper passes finish with the durable row already fenced at most once", replace(state, terminal=True)
        return
    for worker in ("a", "b"):
        phase = state.a_phase if worker == "a" else state.b_phase
        if phase == "done":
            continue
        wins = not state.winner
        if mutation == "cas-removed":
            wins = True
        writes = state.uncertain_writes + (1 if wins else 0)
        frames = state.frames + (1 if wins else 0)
        winner = state.winner or (worker if wins else "")
        next_state = replace(
            state,
            a_phase="done" if worker == "a" else state.a_phase,
            b_phase="done" if worker == "b" else state.b_phase,
            winner=winner,
            uncertain_writes=writes,
            frames=frames,
        )
        if wins and not state.winner:
            action = f"sweeper {worker} wins the conditional acked-and-expired update"
        elif wins:
            action = f"mutation: sweeper {worker} also writes uncertainty after the CAS winner"
        else:
            action = f"sweeper {worker} rechecks the row after losing the conditional update and does nothing"
        yield action, next_state


def concurrent_sweepers_have_exactly_one_durable_winner(state: RaceState) -> bool:
    return state.uncertain_writes <= 1 and state.frames <= 1


def fmt_race(state: RaceState) -> str:
    return f"race[a={state.a_phase},b={state.b_phase},winner={state.winner},writes={state.uncertain_writes},frames={state.frames}]"


# ── Machine 3: reconciler scoping, metadata shape, and repair isolation ──


RECON_SCENARIOS = (
    "agent_mixed_rows",
    "cancel_after_revocation",
    "room_channel_projection",
    "cross_scope_rows",
    "oversized_batch_attempt",
)

# cancel / denied / uncertain / live pending / expired good / expired bad / completed owner / other scope
RECON_ROWS = {
    "agent_mixed_rows": ("expired_bad", "expired_good", "uncertain", "completed_owner"),
    "cancel_after_revocation": ("cancel",),
    "room_channel_projection": ("room_update",),
    "cross_scope_rows": ("wrong_agent", "wrong_room"),
    "oversized_batch_attempt": tuple("good" for _ in range(51)),
}


@dataclass(frozen=True)
class ReconState:
    scenario: str
    stage: str = "scan"  # scan / terminal
    terminal: bool = False
    index: int = 0
    rows_scanned: int = 0
    in_scope_rows: int = 0
    cross_scope_sent: int = 0
    repair_attempts: int = 0
    repair_failures: int = 0
    repairs_after_failure: int = 0
    duplicate_offers: int = 0
    cancel_frames: int = 0
    cancel_with_body: int = 0
    room_frames: int = 0
    room_with_body: int = 0
    uncertain_frames: int = 0
    ack_frames: int = 0
    batch_size: int = 50


RECON_INITIAL = tuple(ReconState(scenario) for scenario in RECON_SCENARIOS)


def _recon_terminal(state: ReconState, **updates) -> ReconState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _recon_steps(state: ReconState, mutation: ReconMutation) -> Iterable[tuple[str, ReconState]]:
    if state.terminal:
        return
    rows = RECON_ROWS[state.scenario]
    if state.scenario == "oversized_batch_attempt" and mutation != "batch-unbounded":
        rows = rows[:50]
    if state.index >= len(rows):
        yield "the bounded scan finishes after every scoped row and isolated repair attempt", _recon_terminal(state)
        return

    row = rows[state.index]
    idx = state.index + 1
    scanned = state.rows_scanned + 1
    base = replace(state, index=idx, rows_scanned=scanned)

    if row in {"wrong_agent", "wrong_room"}:
        if mutation == "cross-scope-included":
            yield "mutation: a row for another agent or room enters this socket's reconciliation frame set", replace(
                base,
                cross_scope_sent=state.cross_scope_sent + 1,
            )
        else:
            yield "agent and room SQL scopes exclude rows outside this socket before frame construction", base
        return

    if row == "cancel":
        carries_body = mutation == "cancel-carries-body"
        action = "canceled task compensation is emitted without task body even when execution access is revoked"
        if carries_body:
            action = "mutation: cancellation compensation carries the task body"
        yield action, replace(
            base,
            cancel_frames=state.cancel_frames + 1,
            cancel_with_body=state.cancel_with_body + (1 if carries_body else 0),
        )
        return

    if row == "room_update":
        carries_body = mutation == "room-frame-includes-body"
        action = "room reconciliation emits task_update/task_progress metadata without query or message content"
        if carries_body:
            action = "mutation: room reconciliation leaks task query or message content"
        yield action, replace(
            base,
            room_frames=state.room_frames + 1,
            room_with_body=state.room_with_body + (1 if carries_body else 0),
        )
        return

    if row == "uncertain":
        yield "an uncertain delivery is replayed as task_uncertain metadata", replace(
            base,
            uncertain_frames=state.uncertain_frames + 1,
        )
        return

    if row == "completed_owner":
        yield "a completed row owned by this connection receives only a positive result acknowledgement", replace(
            base,
            ack_frames=state.ack_frames + 1,
        )
        return

    if row == "expired_bad":
        if mutation == "repair-failure-aborts":
            yield "mutation: the first bad repair aborts the scan and suppresses later repairs", _recon_terminal(
                base,
                repair_attempts=state.repair_attempts + 1,
                repair_failures=state.repair_failures + 1,
            )
            return
        yield "one repair exception is isolated, counted, and the pending row remains for a later pass", replace(
            base,
            repair_attempts=state.repair_attempts + 1,
            repair_failures=state.repair_failures + 1,
        )
        return

    if row == "expired_good":
        rechecked = mutation != "repair-recheck-removed"
        action = "repair rechecks pending state exact attempt and expired lease before one durable re-offer"
        duplicates = state.duplicate_offers
        if not rechecked:
            action = "mutation: repair skips the state/attempt/lease recheck and re-offers a live or changed row"
            duplicates += 1
        yield action, replace(
            base,
            repair_attempts=state.repair_attempts + 1,
            repairs_after_failure=state.repairs_after_failure + (1 if state.repair_failures else 0),
            duplicate_offers=duplicates,
        )
        return

    yield "an ordinary in-scope row is processed inside the bounded scan", replace(
        base,
        in_scope_rows=state.in_scope_rows + 1,
    )


def reconciler_rows_stay_inside_socket_scope_and_batch_bounds(state: ReconState) -> bool:
    return state.cross_scope_sent == 0 and state.rows_scanned <= 50


def cancel_and_room_compensation_frames_carry_no_task_body(state: ReconState) -> bool:
    return state.cancel_with_body == 0 and state.room_with_body == 0


def one_bad_repair_does_not_block_later_repairs(state: ReconState) -> bool:
    if state.scenario != "agent_mixed_rows" or not state.terminal:
        return True
    return state.repair_failures == 1 and state.repairs_after_failure >= 1


def repair_requires_pending_same_attempt_and_expired_lease(state: ReconState) -> bool:
    return state.duplicate_offers == 0


def fmt_recon(state: ReconState) -> str:
    return (
        f"recon[{state.scenario}, idx={state.index}/{state.rows_scanned}, cross={state.cross_scope_sent}, "
        f"repair={state.repair_attempts}/{state.repair_failures}/{state.repairs_after_failure}, dup={state.duplicate_offers}, "
        f"cancel={state.cancel_frames}/body{state.cancel_with_body}, room={state.room_frames}/body{state.room_with_body}]"
    )


# ── Machine 4: exact-frame dedupe, retry cadence, and sent-cache bound ──


@dataclass(frozen=True)
class DedupeState:
    step: int = 0
    now: int = 0
    sent_count: int = 0
    duplicate_sends: int = 0
    retry_sends: int = 0
    cache_entries: int = 4095
    terminal: bool = False


DEDUPE_INITIAL = (DedupeState(),)


def _dedupe_steps(state: DedupeState, mutation: DedupeMutation) -> Iterable[tuple[str, DedupeState]]:
    if state.terminal:
        return
    if state.step == 0:
        yield "the first agent_task control frame is sent and recorded with its exact frame bytes and timestamp", replace(
            state,
            step=1,
            sent_count=1,
            retry_sends=1,
            cache_entries=state.cache_entries + 1,
        )
        return
    if state.step == 1:
        duplicate = mutation == "duplicate-immediately"
        action = "an exact repeat inside two seconds is suppressed until durable ACK state changes"
        if duplicate:
            action = "mutation: the exact retry frame is sent again immediately"
        yield action, replace(
            state,
            step=2,
            sent_count=state.sent_count + (1 if duplicate else 0),
            duplicate_sends=state.duplicate_sends + (1 if duplicate else 0),
        )
        return
    if state.step == 2:
        yield "after the two-second retry cadence a still-unacked control frame may repeat once", replace(
            state,
            step=3,
            now=2,
            sent_count=state.sent_count + 1,
            retry_sends=state.retry_sends + 1,
        )
        return
    if mutation == "cache-unbounded":
        yield "mutation: the sent-frame cache grows without its FIFO bound", replace(
            state,
            step=4,
            cache_entries=4097,
            terminal=True,
        )
        return
    yield "the 4097th distinct sent key evicts the oldest entry and keeps the cache at 4096", replace(
        state,
        step=4,
        cache_entries=4096,
        terminal=True,
    )


def exact_frames_dedupe_and_control_retries_wait_two_seconds(state: DedupeState) -> bool:
    return state.duplicate_sends == 0 and state.retry_sends <= 2


def sent_frame_cache_is_bounded_at_4096_with_fifo_eviction(state: DedupeState) -> bool:
    return state.cache_entries <= 4096


def fmt_dedupe(state: DedupeState) -> str:
    return f"dedupe[step={state.step},sent={state.sent_count},dup={state.duplicate_sends},retry={state.retry_sends},cache={state.cache_entries}]"


# ── Harness ──


def _sweep_check(invariant: str, predicate, mutation: SweepMutation = "none"):
    return bfs_check(
        model=SWEEP_MODEL if mutation == "none" else f"{SWEEP_MODEL}/{mutation}",
        invariant=invariant,
        initial=SWEEP_INITIAL,
        successors=lambda state: _sweep_steps(state, mutation),
        holds=predicate,
    )


def _race_check(invariant: str, predicate, mutation: RaceMutation = "none"):
    return bfs_check(
        model=RACE_MODEL if mutation == "none" else f"{RACE_MODEL}/{mutation}",
        invariant=invariant,
        initial=RACE_INITIAL,
        successors=lambda state: _race_steps(state, mutation),
        holds=predicate,
    )


def _recon_check(invariant: str, predicate, mutation: ReconMutation = "none"):
    return bfs_check(
        model=RECON_MODEL if mutation == "none" else f"{RECON_MODEL}/{mutation}",
        invariant=invariant,
        initial=RECON_INITIAL,
        successors=lambda state: _recon_steps(state, mutation),
        holds=predicate,
    )


def _dedupe_check(invariant: str, predicate, mutation: DedupeMutation = "none"):
    return bfs_check(
        model=DEDUPE_MODEL if mutation == "none" else f"{DEDUPE_MODEL}/{mutation}",
        invariant=invariant,
        initial=DEDUPE_INITIAL,
        successors=lambda state: _dedupe_steps(state, mutation),
        holds=predicate,
    )


SWEEP_SPECS = (
    ("sweep batch limit is exactly one to fifty int", sweep_batch_limit_is_exactly_one_to_fifty_int),
    ("sweep candidates are bounded and eligible", sweep_candidates_are_bounded_and_eligible),
    ("one bad sweep item does not block the rest", one_bad_sweep_item_does_not_block_the_rest),
    ("first sweep item error is raised only after batch completion", first_sweep_item_error_is_raised_only_after_batch_completion),
    ("sweep notification follows commit and never rolls back fencing", sweep_notification_follows_commit_and_never_rolls_back_fencing),
)

RACE_SPECS = (
    ("concurrent sweepers have exactly one durable winner", concurrent_sweepers_have_exactly_one_durable_winner),
)

RECON_SPECS = (
    ("reconciler rows stay inside socket scope and batch bounds", reconciler_rows_stay_inside_socket_scope_and_batch_bounds),
    ("cancel and room compensation frames carry no task body", cancel_and_room_compensation_frames_carry_no_task_body),
    ("one bad repair does not block later repairs", one_bad_repair_does_not_block_later_repairs),
    ("repair requires pending same attempt and expired lease", repair_requires_pending_same_attempt_and_expired_lease),
)

DEDUPE_SPECS = (
    ("exact frames dedupe and control retries wait two seconds", exact_frames_dedupe_and_control_retries_wait_two_seconds),
    ("sent frame cache is bounded at 4096 with FIFO eviction", sent_frame_cache_is_bounded_at_4096_with_fifo_eviction),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_sweep_check(name, predicate), fmt_sweep, "proved") for name, predicate in SWEEP_SPECS]
        checks.extend((_race_check(name, predicate), fmt_race, "proved") for name, predicate in RACE_SPECS)
        checks.extend((_recon_check(name, predicate), fmt_recon, "proved") for name, predicate in RECON_SPECS)
        checks.extend((_dedupe_check(name, predicate), fmt_dedupe, "proved") for name, predicate in DEDUPE_SPECS)
        return checks

    sweep_variants = (
        ("invalid-limit-accepted", "mutation accepting invalid limits bypasses the bounded batch contract", sweep_batch_limit_is_exactly_one_to_fifty_int),
        ("candidate-filter-removed", "mutation removing candidate filters admits ineligible or over-limit rows", sweep_candidates_are_bounded_and_eligible),
        ("item-failure-aborts-batch", "mutation aborting at the first bad item blocks later fencing", one_bad_sweep_item_does_not_block_the_rest),
        ("item-failure-aborts-batch", "mutation raising the first error early violates batch-end error ordering", first_sweep_item_error_is_raised_only_after_batch_completion),
        ("first-error-swallowed", "mutation swallowing the first error hides item failure from direct callers", first_sweep_item_error_is_raised_only_after_batch_completion),
        ("broadcast-before-commit", "mutation notifying before commit rolls back fenced state after a broadcast", sweep_notification_follows_commit_and_never_rolls_back_fencing),
    )
    race_variants = (
        ("cas-removed", "mutation removing the conditional update lets both sweepers write uncertainty", concurrent_sweepers_have_exactly_one_durable_winner),
    )
    recon_variants = (
        ("cross-scope-included", "mutation including cross-agent or cross-room rows violates socket isolation", reconciler_rows_stay_inside_socket_scope_and_batch_bounds),
        ("batch-unbounded", "mutation scanning more than fifty rows violates the bounded batch contract", reconciler_rows_stay_inside_socket_scope_and_batch_bounds),
        ("cancel-carries-body", "mutation putting task content in cancellation frames leaks bodies after revocation", cancel_and_room_compensation_frames_carry_no_task_body),
        ("room-frame-includes-body", "mutation putting query or content in room compensation frames leaks room data", cancel_and_room_compensation_frames_carry_no_task_body),
        ("repair-failure-aborts", "mutation aborting the scan on one bad repair blocks later repairs", one_bad_repair_does_not_block_later_repairs),
        ("repair-recheck-removed", "mutation skipping repair rechecks duplicates dispatch", repair_requires_pending_same_attempt_and_expired_lease),
    )
    dedupe_variants = (
        ("duplicate-immediately", "mutation resending an exact frame immediately violates dedupe cadence", exact_frames_dedupe_and_control_retries_wait_two_seconds),
        ("cache-unbounded", "mutation removing FIFO eviction grows the sent cache without bound", sent_frame_cache_is_bounded_at_4096_with_fifo_eviction),
    )

    checks = []
    for mutation, invariant, predicate in sweep_variants:
        checks.append((_sweep_check(invariant, predicate, mutation), fmt_sweep, "counterexample"))
    for mutation, invariant, predicate in race_variants:
        checks.append((_race_check(invariant, predicate, mutation), fmt_race, "counterexample"))
    for mutation, invariant, predicate in recon_variants:
        checks.append((_recon_check(invariant, predicate, mutation), fmt_recon, "counterexample"))
    for mutation, invariant, predicate in dedupe_variants:
        checks.append((_dedupe_check(invariant, predicate, mutation), fmt_dedupe, "counterexample"))
    return checks
