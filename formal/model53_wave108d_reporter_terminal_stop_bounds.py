"""Model 53 — Wave 108D reporter terminal-stop, forget, and heartbeat cooldown bounds.

Grounding in Wave 108D (PR #334) on origin/main:

- ``helper/workStateReporter.ts`` and ``helper/workstreamHeartbeatReporter.ts``
  both keep a module-local ``reporterStopped`` terminal flag.  ``report()``
  checks it before ``entryFor``; therefore a late report cannot create a lane or
  append a POST after global stop.
- ``stopEntry`` marks a lane stopped, resolves and drops pending work, cancels
  retry/refresh/wake timers, and aborts in-flight POSTs.  Retry and refresh
  callbacks re-check ``entry.stopped`` before re-enqueueing.
- ``forget(target)`` uses the same stopEntry cleanup and then deletes the lane.
  A later report while the reporter is still running starts a fresh lane.
- heartbeat ``404/405/501`` responses mark a room unsupported until a bounded
  cooldown.  The unsupported-room map is insertion-order bounded at 512 entries,
  and success deletes the room marker.

Finite scope: this models lane and callback state at API boundaries.  Network
latency is abstracted into success/retryable/permanent/unsupported outcomes.
Promise resolution is represented as a boolean terminal fact, not JavaScript
microtask ordering.  These abstractions preserve the safety properties of lane
creation, resurrection, cleanup, and bounded cooldown state.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

STOP_MODEL = "wave108d-work-reporters-terminal-stop-lock-boundary"
FORGET_MODEL = "wave108d-work-reporters-forget-fresh-lane-boundary"
COOLDOWN_MODEL = "wave108d-workstream-heartbeat-unsupported-cooldown-512-boundary"

StopMutation = Literal[
    "none",
    "reporter-flag-not-checked",
    "stop-entry-not-called",
    "pending-left-unresolved",
    "inflight-not-aborted",
    "timers-not-cancelled",
]
ForgetMutation = Literal["none", "forget-does-not-stop", "forget-does-not-delete", "old-callback-resurrects"]
CooldownMutation = Literal["none", "unsupported-not-recorded", "cooldown-bypassed", "cap-unbounded", "oldest-not-evicted"]

MAX_UNSUPPORTED_ROOMS = 512


# ── Machine 1: terminal stop lock for both reporters ────────────────────

# case -> (flavor, initial lane exists, late target is new)
STOP_CASES = {
    "workstate-existing-lane": ("workstate", True, False),
    "workstate-new-target": ("workstate", False, True),
    "heartbeat-existing-lane": ("heartbeat", True, False),
    "heartbeat-new-target": ("heartbeat", False, True),
}


@dataclass(frozen=True)
class StopState:
    case: str
    stage: str = "running"  # running / stopped / late-report / late-callback / terminal
    terminal: bool = False
    reporter_stopped: bool = False
    lane_present: bool = False
    lane_stopped: bool = False
    pending_present: bool = False
    pending_resolved: bool = False
    retry_timer: bool = False
    refresh_timer: bool = False
    wake_timer: bool = False
    inflight: bool = False
    inflight_aborted: bool = False
    post_count: int = 0
    new_lane_created_after_stop: bool = False
    late_enqueue_after_stop: bool = False
    events: tuple[str, ...] = ()


STOP_INITIAL = tuple(
    StopState(
        case,
        lane_present=has_lane,
        pending_present=has_lane,
        retry_timer=has_lane,
        refresh_timer=has_lane,
        wake_timer=has_lane,
        inflight=has_lane,
    )
    for case, (_flavor, has_lane, _new_target) in STOP_CASES.items()
)


def stop_steps(state: StopState, mutation: StopMutation) -> Iterable[tuple[str, StopState]]:
    if state.terminal:
        return
    flavor, has_lane, _new_target = STOP_CASES[state.case]

    if state.stage == "running":
        entry_cleanup = has_lane and mutation != "stop-entry-not-called"
        pending_resolved = entry_cleanup and mutation != "pending-left-unresolved"
        timers_cancelled = entry_cleanup and mutation != "timers-not-cancelled"
        inflight_aborted = entry_cleanup and mutation != "inflight-not-aborted"
        events = state.events + ("reporter-stop",)
        if entry_cleanup:
            events += ("stop-entry", "resolve-drop-pending", "cancel-retry-refresh-wake", "abort-inflight")
        elif has_lane:
            events += ("mutation-stop-entry-not-called",)
        yield "global stop becomes terminal and stopEntry synchronously cleans every existing lane", replace(
            state,
            stage="stopped",
            reporter_stopped=True,
            lane_stopped=state.lane_stopped or entry_cleanup,
            pending_present=state.pending_present and (not entry_cleanup or mutation == "pending-left-unresolved"),
            pending_resolved=state.pending_resolved or pending_resolved,
            retry_timer=state.retry_timer and not timers_cancelled,
            refresh_timer=state.refresh_timer and not timers_cancelled,
            wake_timer=state.wake_timer and not timers_cancelled,
            inflight=state.inflight and not inflight_aborted,
            inflight_aborted=state.inflight_aborted or inflight_aborted,
            events=events,
        )
        return

    if state.stage == "stopped":
        bypass = mutation == "reporter-flag-not-checked"
        creates_lane = bypass and not state.lane_present
        accepts = bypass and (not state.lane_present or not state.lane_stopped)
        yield "a report arriving after global stop is checked before lane lookup or creation", replace(
            state,
            stage="late-report",
            lane_present=state.lane_present or creates_lane,
            new_lane_created_after_stop=creates_lane,
            post_count=state.post_count + (1 if accepts else 0),
            events=state.events + (("late-report-noop",) if not accepts else ("mutation-late-report-enqueues-post",)),
        )
        return

    if state.stage == "late-report":
        lane_alive = state.lane_present and not state.lane_stopped
        enqueues = lane_alive and mutation == "stop-entry-not-called"
        yield "late retry and refresh callbacks re-check the stopped lane before re-enqueueing", replace(
            state,
            stage="terminal",
            terminal=True,
            late_enqueue_after_stop=enqueues,
            post_count=state.post_count + (1 if enqueues else 0),
            events=state.events + (("late-retry-refresh-guard-noop",) if not enqueues else ("mutation-late-callback-enqueues",)),
        )


def post_stop_reports_create_no_lane_and_append_no_post(state: StopState) -> bool:
    if not state.terminal:
        return True
    return not state.new_lane_created_after_stop and "mutation-late-report-enqueues-post" not in state.events


def post_stop_retry_and_refresh_callbacks_never_reenqueue_a_stopped_lane(state: StopState) -> bool:
    if not state.terminal:
        return True
    return not state.late_enqueue_after_stop and "mutation-late-callback-enqueues" not in state.events


def stop_resolves_and_drops_pending_reporter_work(state: StopState) -> bool:
    if not state.terminal or not STOP_CASES[state.case][1]:
        return True
    return state.lane_stopped and not state.pending_present and state.pending_resolved


def stop_cleans_reporter_timers_and_aborts_inflight_posts(state: StopState) -> bool:
    if not state.terminal or not STOP_CASES[state.case][1]:
        return True
    return not state.retry_timer and not state.refresh_timer and not state.wake_timer and state.inflight_aborted and not state.inflight


def reporter_stop_is_terminal_for_workstate_and_heartbeat_flavors(state: StopState) -> bool:
    if not state.terminal:
        return True
    return state.reporter_stopped and "late-report-noop" in state.events and state.post_count == 0


def fmt_stop(state: StopState) -> str:
    return (
        f"reporter-stop[{state.case}/{state.stage}, lane={state.lane_present}/{state.lane_stopped}, "
        f"posts={state.post_count}, timers={state.retry_timer}/{state.refresh_timer}/{state.wake_timer}]"
    )


# ── Machine 2: forget stops, deletes, and permits only a fresh lane ─────

FORGET_CASES = ("workstate", "heartbeat")


@dataclass(frozen=True)
class ReporterForgetState:
    flavor: str
    stage: str = "lane-present"  # lane-present / forgotten / reported / terminal
    terminal: bool = False
    lane_present: bool = True
    lane_stopped: bool = False
    lane_generation: int = 1
    retry_timer: bool = True
    inflight: bool = True
    inflight_aborted: bool = False
    fresh_lane_created: bool = False
    fresh_sequence_reset: bool = False
    old_callback_enqueued: bool = False
    events: tuple[str, ...] = ()


REPORTER_FORGET_INITIAL = tuple(ReporterForgetState(flavor) for flavor in FORGET_CASES)


def reporter_forget_steps(state: ReporterForgetState, mutation: ForgetMutation) -> Iterable[tuple[str, ReporterForgetState]]:
    if state.terminal:
        return

    if state.stage == "lane-present":
        stop = mutation != "forget-does-not-stop"
        delete = mutation != "forget-does-not-delete"
        events = state.events + ("forget-target",)
        if stop:
            events += ("stop-entry-before-delete", "cancel-timers", "abort-inflight")
        else:
            events += ("mutation-forget-without-stop",)
        if delete:
            events += ("delete-lane-entry",)
        else:
            events += ("mutation-forget-keeps-lane-entry",)
        yield "forget performs stopEntry cleanup before deleting the target lane", replace(
            state,
            stage="forgotten",
            lane_present=not delete,
            lane_stopped=stop,
            retry_timer=state.retry_timer and not stop,
            inflight=state.inflight and not stop,
            inflight_aborted=stop,
            events=events,
        )
        return

    if state.stage == "forgotten":
        fresh = not state.lane_present
        yield "a post-forget report while the reporter is running can only create a fresh lane", replace(
            state,
            stage="reported",
            lane_present=True,
            lane_generation=2 if fresh else state.lane_generation,
            lane_stopped=False if fresh else state.lane_stopped,
            fresh_lane_created=fresh,
            fresh_sequence_reset=fresh,
            events=state.events + (("fresh-lane-sequence-reset",) if fresh else ("report-reuses-retained-old-lane",)),
        )
        return

    if state.stage == "reported":
        resurrect = mutation == "old-callback-resurrects"
        yield "a stale callback associated with the forgotten lane cannot resurrect it", replace(
            state,
            stage="terminal",
            terminal=True,
            old_callback_enqueued=resurrect,
            events=state.events + (("mutation-old-callback-resurrects-lane",) if resurrect else ("old-callback-discarded",)),
        )


def reporter_forget_stops_the_lane_before_deleting_it(state: ReporterForgetState) -> bool:
    if not state.terminal:
        return True
    try:
        stopped = state.events.index("stop-entry-before-delete")
        deleted = state.events.index("delete-lane-entry")
    except ValueError:
        return False
    return stopped < deleted and state.inflight_aborted and not state.retry_timer


def completed_reporter_forget_deletes_the_old_lane_entry(state: ReporterForgetState) -> bool:
    if not state.terminal:
        return True
    return state.fresh_lane_created and state.lane_generation == 2 and "report-reuses-retained-old-lane" not in state.events


def post_forget_report_starts_a_fresh_sequence_and_old_callbacks_cannot_resurrect(state: ReporterForgetState) -> bool:
    if not state.terminal:
        return True
    return state.fresh_sequence_reset and not state.old_callback_enqueued and "old-callback-discarded" in state.events


def fmt_reporter_forget(state: ReporterForgetState) -> str:
    return f"reporter-forget[{state.flavor}/{state.stage}, generation={state.lane_generation}, fresh={state.fresh_lane_created}, resurrect={state.old_callback_enqueued}]"


# ── Machine 3: heartbeat unsupported-room cooldown and 512 bound ────────

# case -> operation script.  U=unsupported outcome, E=expiry, R=report, S=success,
# F513=fill 513 distinct unsupported rooms.
COOLDOWN_CASES = {
    "unsupported-suppresses-report": ("U", "R"),
    "expiry-success-clears": ("U", "E", "R", "S"),
    "overflow-evicts-oldest": tuple(["F513"]),
}


@dataclass(frozen=True)
class CooldownState:
    case: str
    step: int = 0
    terminal: bool = False
    cooldown_rooms: tuple[str, ...] = ()
    expired: bool = False
    report_posted: bool = False
    suppressed_report: bool = False
    success_cleared: bool = False
    events: tuple[str, ...] = ()


COOLDOWN_INITIAL = tuple(CooldownState(case) for case in COOLDOWN_CASES)


def cooldown_steps(state: CooldownState, mutation: CooldownMutation) -> Iterable[tuple[str, CooldownState]]:
    if state.terminal:
        return
    script = COOLDOWN_CASES[state.case]
    if state.step >= len(script):
        yield "finish the heartbeat unsupported-room fixture", replace(state, terminal=True)
        return
    op = script[state.step]

    if op == "U":
        record = mutation != "unsupported-not-recorded"
        rooms = state.cooldown_rooms + (("room-a",) if record and "room-a" not in state.cooldown_rooms else ())
        yield "a 404 405 or 501 heartbeat response records the room cooldown", replace(
            state,
            step=state.step + 1,
            terminal=state.step + 1 == len(script),
            cooldown_rooms=rooms,
            events=state.events + (("unsupported-recorded",) if record else ("mutation-unsupported-not-recorded",)),
        )
        return
    if op == "E":
        yield "the unsupported cooldown expires and is removed lazily on the next room check", replace(
            state,
            step=state.step + 1,
            expired=True,
            cooldown_rooms=(),
            events=state.events + ("cooldown-expired-lazy-delete",),
        )
        return
    if op == "R":
        active = "room-a" in state.cooldown_rooms and not state.expired
        suppressed = active and mutation != "cooldown-bypassed"
        yield "a heartbeat report during unsupported cooldown is dropped before lane work or POST", replace(
            state,
            step=state.step + 1,
            terminal=state.step + 1 == len(script),
            suppressed_report=suppressed,
            report_posted=not suppressed,
            events=state.events + (("report-suppressed-by-cooldown",) if suppressed else ("report-posted",)),
        )
        return
    if op == "S":
        yield "a successful heartbeat deletes any expired unsupported-room marker", replace(
            state,
            step=state.step + 1,
            terminal=True,
            cooldown_rooms=tuple(room for room in state.cooldown_rooms if room != "room-a"),
            success_cleared=True,
            events=state.events + ("success-deletes-unsupported-marker",),
        )
        return
    if op == "F513":
        rooms = tuple(f"room-{index}" for index in range(1, MAX_UNSUPPORTED_ROOMS + 2))
        if mutation == "cap-unbounded":
            final = rooms
        else:
            final = rooms[-MAX_UNSUPPORTED_ROOMS:]
            if mutation == "oldest-not-evicted":
                final = ("room-1",) + rooms[-(MAX_UNSUPPORTED_ROOMS - 1):]
        yield "insert 513 unsupported rooms and bound the insertion-ordered cooldown map", replace(
            state,
            step=state.step + 1,
            terminal=True,
            cooldown_rooms=final,
            events=state.events + ("fill-513-unsupported-rooms",),
        )
        return


def unsupported_heartbeat_response_suppresses_reports_until_cooldown_expiry(state: CooldownState) -> bool:
    if not state.terminal or state.case != "unsupported-suppresses-report":
        return True
    return "room-a" in state.cooldown_rooms and state.suppressed_report and not state.report_posted


def successful_heartbeat_after_expiry_clears_the_unsupported_marker(state: CooldownState) -> bool:
    if not state.terminal or state.case != "expiry-success-clears":
        return True
    return state.expired and state.success_cleared and "room-a" not in state.cooldown_rooms


def unsupported_room_cooldown_map_never_exceeds_512_and_evicts_oldest(state: CooldownState) -> bool:
    if state.case != "overflow-evicts-oldest":
        return len(state.cooldown_rooms) <= MAX_UNSUPPORTED_ROOMS
    if not state.terminal:
        return len(state.cooldown_rooms) <= MAX_UNSUPPORTED_ROOMS
    return len(state.cooldown_rooms) == MAX_UNSUPPORTED_ROOMS and "room-1" not in state.cooldown_rooms and f"room-{MAX_UNSUPPORTED_ROOMS + 1}" in state.cooldown_rooms


def fmt_cooldown(state: CooldownState) -> str:
    return f"heartbeat-cooldown[{state.case}, rooms={len(state.cooldown_rooms)}, posted={state.report_posted}, suppressed={state.suppressed_report}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _stop_check(invariant: str, predicate, mutation: StopMutation = "none"):
    return bfs_check(
        model=STOP_MODEL if mutation == "none" else f"{STOP_MODEL}/{mutation}",
        invariant=invariant,
        initial=STOP_INITIAL,
        successors=lambda state: stop_steps(state, mutation),
        holds=predicate,
    )


def _forget_check(invariant: str, predicate, mutation: ForgetMutation = "none"):
    return bfs_check(
        model=FORGET_MODEL if mutation == "none" else f"{FORGET_MODEL}/{mutation}",
        invariant=invariant,
        initial=REPORTER_FORGET_INITIAL,
        successors=lambda state: reporter_forget_steps(state, mutation),
        holds=predicate,
    )


def _cooldown_check(invariant: str, predicate, mutation: CooldownMutation = "none"):
    return bfs_check(
        model=COOLDOWN_MODEL if mutation == "none" else f"{COOLDOWN_MODEL}/{mutation}",
        invariant=invariant,
        initial=COOLDOWN_INITIAL,
        successors=lambda state: cooldown_steps(state, mutation),
        holds=predicate,
    )


STOP_SPECS = (
    ("post-stop reports create no lane and append no POST", post_stop_reports_create_no_lane_and_append_no_post),
    ("post-stop retry and refresh callbacks never reenqueue a stopped lane", post_stop_retry_and_refresh_callbacks_never_reenqueue_a_stopped_lane),
    ("stop resolves and drops pending reporter work", stop_resolves_and_drops_pending_reporter_work),
    ("stop cleans reporter timers and aborts in-flight posts", stop_cleans_reporter_timers_and_aborts_inflight_posts),
    ("reporter stop is terminal for workstate and heartbeat flavors", reporter_stop_is_terminal_for_workstate_and_heartbeat_flavors),
)

FORGET_SPECS = (
    ("reporter forget stops the lane before deleting it", reporter_forget_stops_the_lane_before_deleting_it),
    ("completed reporter forget deletes the old lane entry", completed_reporter_forget_deletes_the_old_lane_entry),
    ("post-forget report starts a fresh sequence and old callbacks cannot resurrect", post_forget_report_starts_a_fresh_sequence_and_old_callbacks_cannot_resurrect),
)

COOLDOWN_SPECS = (
    ("unsupported heartbeat response suppresses reports until cooldown expiry", unsupported_heartbeat_response_suppresses_reports_until_cooldown_expiry),
    ("successful heartbeat after expiry clears the unsupported marker", successful_heartbeat_after_expiry_clears_the_unsupported_marker),
    ("unsupported-room cooldown map never exceeds 512 and evicts oldest", unsupported_room_cooldown_map_never_exceeds_512_and_evicts_oldest),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_stop_check(name, predicate), fmt_stop, "proved") for name, predicate in STOP_SPECS]
        checks.extend((_forget_check(name, predicate), fmt_reporter_forget, "proved") for name, predicate in FORGET_SPECS)
        checks.extend((_cooldown_check(name, predicate), fmt_cooldown, "proved") for name, predicate in COOLDOWN_SPECS)
        return checks

    stop_variants = (
        ("reporter-flag-not-checked", "mutation skipping the terminal flag lets a late report create a lane and POST", post_stop_reports_create_no_lane_and_append_no_post),
        ("stop-entry-not-called", "mutation skipping stopEntry lets late retry or refresh callbacks reenqueue", post_stop_retry_and_refresh_callbacks_never_reenqueue_a_stopped_lane),
        ("pending-left-unresolved", "mutation leaving pending work unresolved breaks terminal cleanup", stop_resolves_and_drops_pending_reporter_work),
        ("inflight-not-aborted", "mutation not aborting in-flight posts leaks terminal-stop work", stop_cleans_reporter_timers_and_aborts_inflight_posts),
        ("timers-not-cancelled", "mutation leaving retry refresh or wake timers leaks callbacks after stop", stop_cleans_reporter_timers_and_aborts_inflight_posts),
    )
    forget_variants = (
        ("forget-does-not-stop", "mutation forgetting without stopEntry leaves live lane work", reporter_forget_stops_the_lane_before_deleting_it),
        ("forget-does-not-delete", "mutation keeping the lane entry reuses stale stopped state", completed_reporter_forget_deletes_the_old_lane_entry),
        ("old-callback-resurrects", "mutation resurrecting an old callback breaks forget isolation", post_forget_report_starts_a_fresh_sequence_and_old_callbacks_cannot_resurrect),
    )
    cooldown_variants = (
        ("unsupported-not-recorded", "mutation not recording unsupported rooms posts repeatedly instead of cooling down", unsupported_heartbeat_response_suppresses_reports_until_cooldown_expiry),
        ("cooldown-bypassed", "mutation bypassing cooldown posts to an unsupported room", unsupported_heartbeat_response_suppresses_reports_until_cooldown_expiry),
        ("cap-unbounded", "mutation removing the unsupported-room cap grows beyond 512 entries", unsupported_room_cooldown_map_never_exceeds_512_and_evicts_oldest),
        ("oldest-not-evicted", "mutation retaining the oldest unsupported room breaks insertion-order eviction", unsupported_room_cooldown_map_never_exceeds_512_and_evicts_oldest),
    )

    checks = []
    for mutation, invariant, predicate in stop_variants:
        checks.append((_stop_check(invariant, predicate, mutation), fmt_stop, "counterexample"))
    for mutation, invariant, predicate in forget_variants:
        checks.append((_forget_check(invariant, predicate, mutation), fmt_reporter_forget, "counterexample"))
    for mutation, invariant, predicate in cooldown_variants:
        checks.append((_cooldown_check(invariant, predicate, mutation), fmt_cooldown, "counterexample"))
    return checks
