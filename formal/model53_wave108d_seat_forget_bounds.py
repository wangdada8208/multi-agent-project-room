"""Model 53 — Wave 108D seat-supervisor forget serialization and ticket cleanup.

Grounding in Wave 108D (PR #334) on origin/main:

- ``SeatSupervisor.forget()`` first publishes cancellation synchronously through
  ``cancelInFlightStart``: issued start tickets are invalidated, the seat
  generation advances, ``stopping`` is set, and timers are cleared before any
  serialized wait.
- The destructive part of ``forget`` runs inside ``serialized(seatId, ...)``:
  stop a live child if present, clear timers again, then remove ``states``,
  ``startTickets``, and ``invalidatedStartTickets`` together.
- A start ticket issued before that invalidation cannot land afterwards.  A
  start issued after a completed forget sees a clean ticket baseline.
- ``spawnMember`` rechecks generation/stopping after slow setup and after spawn;
  a cancelled child is terminated instead of landing in the state map.

Finite scope: child process exit is represented as a terminal live/dead fact,
not as operating-system signal delivery timing.  The promise chain is modeled
at critical-section boundaries.  This is the right abstraction for overlap,
ordering, cancellation visibility, and map-cleanup safety; it does not model
Node.js microtask scheduling exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

FORGET_MODEL = "wave108d-seat-forget-serialized-atomic-cleanup-boundary"
TICKET_MODEL = "wave108d-seat-start-ticket-invalidation-generation-boundary"

ForgetMutation = Literal[
    "none",
    "invalidation-not-published",
    "serialization-bypassed",
    "delete-before-stop",
    "timers-left",
    "ticket-maps-retained",
]
TicketMutation = Literal[
    "none",
    "stale-start-lands",
    "generation-recheck-removed",
    "forget-state-retained",
]


# ── Machine 1: serialized forget critical section and atomic cleanup ────

FORGET_CASES = {
    "forget-live-child": (True, True),
    "forget-idle-state": (False, True),
}
# case -> (child present, timer present)


@dataclass(frozen=True)
class ForgetState:
    case: str
    stage: str = "api-entry"  # api-entry / cancelled / entered / stop-child / clear-timers / delete-maps / exited / terminal
    terminal: bool = False
    cancel_published: bool = False
    invalidation_level: int = 0
    generation: int = 0
    stopping: bool = False
    child_present: bool = False
    child_running: bool = False
    timers_active: bool = False
    state_present: bool = True
    start_ticket_present: bool = True
    invalidated_ticket_present: bool = True
    maps_deleted: bool = False
    forget_in_section: bool = False
    other_in_section: bool = False
    other_entered: bool = False
    events: tuple[str, ...] = ()


FORGET_INITIAL = tuple(
    ForgetState(case, child_present=child, child_running=child, timers_active=timers)
    for case, (child, timers) in FORGET_CASES.items()
)


def _delete_maps(state: ForgetState, mutation: ForgetMutation) -> ForgetState:
    retain = mutation == "ticket-maps-retained"
    deletion_events = ("delete-states", "delete-startTickets", "delete-invalidatedStartTickets") if not retain else ("mutation-retain-lifecycle-maps",)
    return replace(
        state,
        state_present=retain,
        start_ticket_present=retain,
        invalidated_ticket_present=retain,
        maps_deleted=not retain,
        events=state.events + deletion_events,
    )


def _finish_delete(state: ForgetState, mutation: ForgetMutation) -> ForgetState:
    deleted = _delete_maps(state, mutation)
    return replace(
        deleted,
        stage="exited",
        forget_in_section=False,
        events=deleted.events + ("exit-forget-serialized",),
    )


def forget_steps(state: ForgetState, mutation: ForgetMutation) -> Iterable[tuple[str, ForgetState]]:
    if state.terminal:
        return

    if state.stage == "api-entry":
        publish = mutation != "invalidation-not-published"
        yield "forget synchronously invalidates issued starts, advances generation, stops the state, and clears timers", replace(
            state,
            stage="cancelled",
            cancel_published=publish,
            invalidation_level=1 if publish else 0,
            generation=state.generation + (1 if publish else 0),
            stopping=publish,
            timers_active=False if publish else state.timers_active,
            events=state.events + (("cancel-inflight-start", "invalidate-issued-tickets", "advance-generation", "set-stopping", "clear-timers") if publish else ("mutation-invalidation-not-published",)),
        )
        return

    if state.stage == "cancelled":
        yield "forget enters the per-seat serialized lifecycle chain before destructive cleanup", replace(
            state,
            stage="entered",
            forget_in_section=True,
            events=state.events + ("enter-forget-serialized",),
        )
        return

    if mutation == "serialization-bypassed" and state.forget_in_section and not state.other_entered and state.stage in {"entered", "stop-child", "clear-timers", "delete-maps"}:
        yield "mutation: another lifecycle operation bypasses the per-seat serialized chain", replace(
            state,
            other_in_section=True,
            other_entered=True,
            events=state.events + ("mutation-overlapping-lifecycle-enter",),
        )
        return

    if state.stage == "entered":
        if mutation == "delete-before-stop":
            deleted = _delete_maps(state, mutation)
            yield "mutation: lifecycle maps are deleted before the live child is stopped", replace(
                deleted,
                stage="stop-child",
                forget_in_section=True,
                events=deleted.events + ("mutation-delete-before-stop",),
            )
            return
        if state.child_present:
            yield "forget stops the live seat child inside the serialized section", replace(
                state,
                stage="clear-timers",
                child_present=False,
                child_running=False,
                events=state.events + ("sigterm-seat-child", "wait-seat-close", "child-stopped"),
            )
            return
        yield "forget has no live child and proceeds to timer cleanup", replace(
            state,
            stage="clear-timers",
            events=state.events + ("no-live-child",),
        )
        return

    if state.stage == "stop-child":
        yield "the delayed child stop finishes after the mutated early deletion", replace(
            state,
            stage="clear-timers",
            child_present=False,
            child_running=False,
            events=state.events + ("sigterm-seat-child", "wait-seat-close", "child-stopped"),
        )
        return

    if state.stage == "clear-timers":
        leave = mutation == "timers-left"
        yield "forget clears restart and startup timers before deleting lifecycle state", replace(
            state,
            stage="delete-maps",
            timers_active=leave,
            events=state.events + (("clear-restart-up-timers",) if not leave else ("mutation-timers-left",)),
        )
        return

    if state.stage == "delete-maps":
        if state.maps_deleted:
            yield "the mutated forget leaves the chain after deleting maps before child stop", replace(
                state,
                stage="exited",
                forget_in_section=False,
                events=state.events + ("exit-forget-serialized",),
            )
            return
        yield "forget atomically removes state and both ticket maps before leaving the chain", _finish_delete(state, mutation)
        return

    if state.stage == "exited":
        yield "a later lifecycle operation may enter only after forget leaves the serialized section", replace(
            state,
            stage="terminal",
            terminal=True,
            other_in_section=False,
            events=state.events + (("later-lifecycle-enter-after-exit",) if state.other_entered or mutation != "serialization-bypassed" else ()),
        )


def seat_forget_publishes_start_invalidation_before_serialized_cleanup(state: ForgetState) -> bool:
    if "enter-forget-serialized" not in state.events:
        return True
    required = ("cancel-inflight-start", "invalidate-issued-tickets", "advance-generation", "set-stopping")
    try:
        enter = state.events.index("enter-forget-serialized")
    except ValueError:
        return True
    return all(event in state.events[:enter] for event in required) and state.cancel_published and state.invalidation_level >= 1 and state.stopping


def seat_forget_serialized_cleanup_never_overlaps_another_lifecycle_operation(state: ForgetState) -> bool:
    return not (state.forget_in_section and state.other_in_section)


def seat_forget_stops_a_live_child_before_deleting_lifecycle_state(state: ForgetState) -> bool:
    if not state.terminal or not FORGET_CASES[state.case][0]:
        return True
    try:
        stopped = state.events.index("child-stopped")
        deleted = state.events.index("delete-states")
    except ValueError:
        return False
    return stopped < deleted and not state.child_running and not state.child_present


def seat_forget_clears_timers_before_deleting_lifecycle_state(state: ForgetState) -> bool:
    if not state.terminal:
        return True
    try:
        cleared = state.events.index("clear-restart-up-timers")
        deleted = state.events.index("delete-states")
    except ValueError:
        return False
    return cleared < deleted and not state.timers_active


def completed_seat_forget_removes_state_and_both_ticket_maps_together(state: ForgetState) -> bool:
    if not state.terminal:
        return True
    return not state.state_present and not state.start_ticket_present and not state.invalidated_ticket_present


def fmt_forget(state: ForgetState) -> str:
    return (
        f"seat-forget[{state.case}/{state.stage}, child={state.child_running}, timers={state.timers_active}, "
        f"maps={state.state_present}/{state.start_ticket_present}/{state.invalidated_ticket_present}]"
    )


# ── Machine 2: start tickets and generation cancellation ────────────────

TICKET_CASES = {
    "stale-start-after-forget": "stale-ticket",
    "inflight-start-cancelled": "inflight-generation",
    "fresh-start-after-forget": "fresh-ticket",
}


@dataclass(frozen=True)
class TicketState:
    case: str
    stage: str = "issued"  # issued / forget-cleanup / fresh-issue / cancelled / body / terminal
    terminal: bool = False
    ticket: int = 0
    invalidated_level: int = 0
    start_generation: int = 0
    current_generation: int = 0
    stopping: bool = False
    maps_present: bool = True
    start_body_reached: bool = False
    spawn_prepared: bool = False
    child_landed: bool = False
    child_killed: bool = False
    fresh_start_allowed: bool = False
    events: tuple[str, ...] = ()


TICKET_INITIAL = tuple(
    TicketState(case, stage="forget-cleanup" if case == "fresh-start-after-forget" else "issued")
    for case in TICKET_CASES
)


def ticket_steps(state: TicketState, mutation: TicketMutation) -> Iterable[tuple[str, TicketState]]:
    if state.terminal:
        return
    shape = TICKET_CASES[state.case]


    if state.stage == "forget-cleanup":
        retained = mutation == "forget-state-retained"
        yield "forget completes before the fresh start and removes the old per-seat ticket state", replace(
            state,
            stage="fresh-issue",
            invalidated_level=1,
            current_generation=1,
            stopping=True,
            maps_present=retained,
            events=state.events + ("invalidate-old-ticket-1", "advance-generation") + (("delete-forget-maps",) if not retained else ("mutation-forget-state-retained",)),
        )
        return

    if state.stage == "fresh-issue":
        retained_ticket = 2 if state.maps_present else 1
        retained_invalidated = 1 if state.maps_present else 0
        yield "a start issued after completed forget receives a clean monotonic ticket baseline", replace(
            state,
            stage="body",
            ticket=retained_ticket,
            invalidated_level=retained_invalidated,
            events=state.events + ((f"fresh-ticket-{retained_ticket}-issued",) if state.maps_present else ("fresh-ticket-1-issued",)),
        )
        return

    if state.stage == "issued":
        yield "issue a start ticket and capture the current seat generation", replace(
            state,
            stage="cancelled",
            ticket=1,
            start_generation=0,
            spawn_prepared=shape == "inflight-generation",
            events=state.events + ("issue-start-ticket-1",) + (("slow-start-preparation-inflight",) if shape == "inflight-generation" else ()),
        )
        return

    if state.stage == "cancelled":
        increments = mutation != "generation-recheck-removed"
        retained = mutation == "forget-state-retained"
        yield "forget invalidates issued tickets, advances generation, and then removes the per-seat maps", replace(
            state,
            stage="body",
            invalidated_level=1,
            current_generation=state.current_generation + (1 if increments else 0),
            stopping=increments,
            maps_present=retained,
            events=state.events + ("invalidate-ticket-1", "advance-generation" if increments else "mutation-generation-recheck-removed") + (("delete-forget-maps",) if not retained else ("mutation-forget-state-retained",)),
        )
        return

    if state.stage == "body":
        if shape == "stale-ticket":
            invalidated = state.invalidated_level >= state.ticket
            if mutation == "stale-start-lands":
                invalidated = False
            yield "the stale serialized start body checks its ticket against the invalidation watermark", replace(
                state,
                stage="terminal",
                terminal=True,
                start_body_reached=True,
                child_landed=not invalidated,
                events=state.events + (("stale-ticket-skipped",) if invalidated else ("mutation-stale-start-lands",)),
            )
            return
        if shape == "inflight-generation":
            current = state.current_generation
            stale_generation = current != state.start_generation or state.stopping
            yield "slow spawn preparation rechecks generation and stopping before the child can land", replace(
                state,
                stage="terminal",
                terminal=True,
                start_body_reached=True,
                child_landed=not stale_generation,
                child_killed=stale_generation,
                events=state.events + (("generation-mismatch-kill-child",) if stale_generation else ("mutation-cancelled-child-lands",)),
            )
            return
        clean = not state.maps_present and state.ticket == 1 and state.invalidated_level == 0
        yield "a post-forget start uses the clean ticket baseline rather than stale invalidation state", replace(
            state,
            stage="terminal",
            terminal=True,
            start_body_reached=True,
            fresh_start_allowed=clean,
            child_landed=True,
            events=state.events + (("fresh-ticket-starts-cleanly",) if clean else ("mutation-fresh-start-sees-retained-state",)),
        )
        return


def preforget_start_ticket_cannot_land_after_invalidation(state: TicketState) -> bool:
    if not state.terminal or TICKET_CASES[state.case] != "stale-ticket":
        return True
    return state.invalidated_level >= state.ticket and not state.child_landed and "stale-ticket-skipped" in state.events


def cancelled_inflight_start_generation_prevents_the_child_from_landing(state: TicketState) -> bool:
    if not state.terminal or TICKET_CASES[state.case] != "inflight-generation":
        return True
    return state.current_generation != state.start_generation and state.stopping and state.child_killed and not state.child_landed


def postforget_fresh_start_sees_clean_ticket_and_invalidation_maps(state: TicketState) -> bool:
    if not state.terminal or TICKET_CASES[state.case] != "fresh-ticket":
        return True
    return not state.maps_present and state.fresh_start_allowed and state.child_landed and "fresh-ticket-starts-cleanly" in state.events


def fmt_ticket(state: TicketState) -> str:
    return (
        f"seat-ticket[{state.case}/{state.stage}, ticket={state.ticket}, invalidated={state.invalidated_level}, "
        f"gen={state.start_generation}->{state.current_generation}, landed={state.child_landed}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _forget_check(invariant: str, predicate, mutation: ForgetMutation = "none"):
    return bfs_check(
        model=FORGET_MODEL if mutation == "none" else f"{FORGET_MODEL}/{mutation}",
        invariant=invariant,
        initial=FORGET_INITIAL,
        successors=lambda state: forget_steps(state, mutation),
        holds=predicate,
    )


def _ticket_check(invariant: str, predicate, mutation: TicketMutation = "none"):
    return bfs_check(
        model=TICKET_MODEL if mutation == "none" else f"{TICKET_MODEL}/{mutation}",
        invariant=invariant,
        initial=TICKET_INITIAL,
        successors=lambda state: ticket_steps(state, mutation),
        holds=predicate,
    )


FORGET_SPECS = (
    ("seat forget publishes start invalidation before serialized cleanup", seat_forget_publishes_start_invalidation_before_serialized_cleanup),
    ("seat forget serialized cleanup never overlaps another lifecycle operation", seat_forget_serialized_cleanup_never_overlaps_another_lifecycle_operation),
    ("seat forget stops a live child before deleting lifecycle state", seat_forget_stops_a_live_child_before_deleting_lifecycle_state),
    ("seat forget clears timers before deleting lifecycle state", seat_forget_clears_timers_before_deleting_lifecycle_state),
    ("completed seat forget removes state and both ticket maps together", completed_seat_forget_removes_state_and_both_ticket_maps_together),
)

TICKET_SPECS = (
    ("pre-forget start ticket cannot land after invalidation", preforget_start_ticket_cannot_land_after_invalidation),
    ("cancelled in-flight start generation prevents the child from landing", cancelled_inflight_start_generation_prevents_the_child_from_landing),
    ("post-forget fresh start sees clean ticket and invalidation maps", postforget_fresh_start_sees_clean_ticket_and_invalidation_maps),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_forget_check(name, predicate), fmt_forget, "proved") for name, predicate in FORGET_SPECS]
        checks.extend((_ticket_check(name, predicate), fmt_ticket, "proved") for name, predicate in TICKET_SPECS)
        return checks

    forget_variants = (
        ("invalidation-not-published", "mutation delaying invalidation lets cleanup begin without cancellation visibility", seat_forget_publishes_start_invalidation_before_serialized_cleanup),
        ("serialization-bypassed", "mutation bypassing serialization overlaps seat lifecycle critical sections", seat_forget_serialized_cleanup_never_overlaps_another_lifecycle_operation),
        ("delete-before-stop", "mutation deleting maps before stopping the child breaks forget cleanup ordering", seat_forget_stops_a_live_child_before_deleting_lifecycle_state),
        ("timers-left", "mutation leaving timers across deletion leaks seat lifecycle callbacks", seat_forget_clears_timers_before_deleting_lifecycle_state),
        ("ticket-maps-retained", "mutation retaining lifecycle maps violates atomic forget cleanup", completed_seat_forget_removes_state_and_both_ticket_maps_together),
    )
    ticket_variants = (
        ("stale-start-lands", "mutation skipping the ticket watermark lets a stale start land", preforget_start_ticket_cannot_land_after_invalidation),
        ("generation-recheck-removed", "mutation not advancing generation lets a cancelled in-flight child land", cancelled_inflight_start_generation_prevents_the_child_from_landing),
        ("forget-state-retained", "mutation retaining forget state contaminates the fresh start baseline", postforget_fresh_start_sees_clean_ticket_and_invalidation_maps),
    )

    checks = []
    for mutation, invariant, predicate in forget_variants:
        checks.append((_forget_check(invariant, predicate, mutation), fmt_forget, "counterexample"))
    for mutation, invariant, predicate in ticket_variants:
        checks.append((_ticket_check(invariant, predicate, mutation), fmt_ticket, "counterexample"))
    return checks
