"""Model 62 — Wave 114B lifespan realtime-worker cleanup.

Grounding: ``backend/app/main.py::lifespan`` starts the SSE quota sweeper,
delivery sweeper, room synchronizer, and task reconciler, then shuts them down
through one ``finally`` loop in the order reconciler, room synchronizer,
delivery sweeper, quota sweeper.  A ordinary stop exception is remembered, but
it does not short-circuit the remaining cleanup; the first such exception is
raised only after the loop has attempted every worker.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave114b-lifespan-realtime-cleanup-boundary"
STARTUP_ORDER = ("quota", "delivery", "room_sync", "reconciler")
SHUTDOWN_ORDER = ("reconciler", "room_sync", "delivery", "quota")


@dataclass(frozen=True)
class Case:
    failures: tuple[str, ...] = ()
    body_error: bool = False


CASES: dict[str, Case] = {
    "clean": Case(),
    "fail-reconciler": Case(("reconciler",)),
    "fail-room-sync": Case(("room_sync",)),
    "fail-delivery": Case(("delivery",)),
    "fail-quota": Case(("quota",)),
    "fail-first-two": Case(("reconciler", "room_sync")),
    "fail-middle-two": Case(("room_sync", "delivery")),
    "fail-last-two": Case(("delivery", "quota")),
    "fail-all": Case(SHUTDOWN_ORDER),
    "body-error-clean": Case((), True),
    "body-error-fail-delivery": Case(("delivery",), True),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    started: tuple[str, ...] = ()
    duplicate_starts: int = 0
    yielded: bool = False
    stopped: tuple[str, ...] = ()
    duplicate_stops: int = 0
    errors: tuple[str, ...] = ()
    raised: str = ""
    cleanup_ran: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: Case, mutation: str) -> dict:
    events: list[str] = []
    startup_order = tuple(reversed(STARTUP_ORDER)) if mutation == "reverse-startup-order" else STARTUP_ORDER
    if mutation == "yield-before-startup-complete":
        startup_order = startup_order[:2]
    started: list[str] = []
    duplicate_starts = 0
    for worker in startup_order:
        started.append(worker)
        events.append(f"start-{worker}")
        if mutation == "duplicate-reconciler-start" and worker == "reconciler":
            duplicate_starts += 1
            events.append("mutation-duplicate-reconciler-start")
    yielded = True
    events.append("yield-application")

    cleanup_ran = not (mutation == "suppress-cleanup-after-body-error" and case.body_error)
    stopped: list[str] = []
    duplicate_stops = 0
    errors: list[str] = []
    raised = ""
    outcome = "body-error" if case.body_error else "clean"

    if cleanup_ran:
        events.append("enter-finally-cleanup")
        shutdown_order = list(SHUTDOWN_ORDER)
        if mutation == "reverse-shutdown-order":
            shutdown_order.reverse()
        elif mutation == "reorder-middle-stops":
            shutdown_order = ["reconciler", "delivery", "room_sync", "quota"]
        if mutation == "drop-earlier-stops-when-quota-fails" and "quota" in case.failures:
            shutdown_order = ["quota"]

        early_raise = False
        for worker in shutdown_order:
            skip_worker = (
                (mutation == "skip-clean-worker-stop" and worker == "delivery" and worker not in case.failures)
                or (mutation == "skip-reconciler-stop" and worker == "reconciler")
                or (mutation == "skip-quota-stop" and worker == "quota")
            )
            if skip_worker:
                events.append(f"mutation-skip-{worker}-stop")
                continue
            stopped.append(worker)
            events.append(f"stop-{worker}")
            if mutation == "duplicate-room-sync-stop" and worker == "room_sync":
                stopped.append(worker)
                duplicate_stops += 1
                events.append("mutation-duplicate-room-sync-stop")
            if worker in case.failures:
                errors.append(worker)
                events.append(f"stop-error-{worker}")
                short_circuit = (
                    mutation == "short-circuit-after-reconciler-error" and worker == "reconciler"
                ) or (
                    mutation == "short-circuit-after-room-sync-error" and worker == "room_sync"
                ) or (
                    mutation == "short-circuit-after-delivery-error" and worker == "delivery"
                )
                if mutation == "raise-before-stopping-finishes":
                    raised = worker
                    early_raise = True
                    events.append("mutation-rethrow-before-remaining-stops")
                    break
                if short_circuit:
                    events.append("mutation-stop-loop-short-circuits")
                    break

        if mutation == "raise-on-clean-shutdown" and not errors:
            raised = "synthetic-clean-error"
            events.append("mutation-clean-shutdown-raises")
        elif errors and not early_raise:
            if mutation == "swallow-first-error":
                events.append("mutation-first-stop-error-swallowed")
            else:
                raised = errors[-1] if mutation == "raise-last-error" else errors[0]
                events.append(f"rethrow-first-stop-error-{raised}" if mutation != "raise-last-error" else f"mutation-rethrow-last-stop-error-{raised}")
    else:
        events.append("mutation-body-error-suppresses-finally-cleanup")

    if case.body_error and raised:
        outcome = "stop-error-masked-body-error"
    elif raised:
        outcome = "stop-error"
    return {
        "terminal": True,
        "started": tuple(started),
        "duplicate_starts": duplicate_starts,
        "yielded": yielded,
        "stopped": tuple(stopped),
        "duplicate_stops": duplicate_stops,
        "errors": tuple(errors),
        "raised": raised,
        "cleanup_ran": cleanup_ran,
        "outcome": outcome,
        "events": tuple(events),
    }


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    result = _simulate(CASES[state.case], mutation)
    yield "run application lifespan startup and cleanup", replace(state, **result)


def fmt(s: S) -> str:
    return f"lifespan[{s.case}, out={s.outcome}, stopped={'/'.join(s.stopped) or '-'}, raised={s.raised or '-'}]"


def startup_order_is_exact(s: S) -> bool:
    return not s.terminal or s.started == tuple(STARTUP_ORDER)


def every_worker_starts_exactly_once_before_yield(s: S) -> bool:
    if not s.terminal or not s.yielded:
        return bool(s.terminal) is False
    return sorted(s.started) == sorted(STARTUP_ORDER) and len(s.started) == len(STARTUP_ORDER) and s.duplicate_starts == 0


def shutdown_order_is_exact(s: S) -> bool:
    return not s.terminal or not s.cleanup_ran or s.stopped[:4] == tuple(SHUTDOWN_ORDER)


def every_worker_stops_exactly_once(s: S) -> bool:
    return not s.terminal or not s.cleanup_ran or (
        sorted(s.stopped) == sorted(SHUTDOWN_ORDER) and len(s.stopped) == len(SHUTDOWN_ORDER)
    )


def no_worker_stop_is_duplicated(s: S) -> bool:
    return not s.terminal or (s.duplicate_stops == 0 and len(set(s.stopped)) == len(s.stopped))


def reconciler_failure_does_not_prevent_room_sync_stop(s: S) -> bool:
    return not s.terminal or "reconciler" not in CASES[s.case].failures or "room_sync" in s.stopped


def room_sync_failure_does_not_prevent_delivery_stop(s: S) -> bool:
    return not s.terminal or "room_sync" not in CASES[s.case].failures or "delivery" in s.stopped


def delivery_failure_does_not_prevent_quota_stop(s: S) -> bool:
    return not s.terminal or "delivery" not in CASES[s.case].failures or "quota" in s.stopped


def quota_failure_still_follows_the_earlier_stop_attempts(s: S) -> bool:
    return not s.terminal or "quota" not in CASES[s.case].failures or s.stopped == tuple(SHUTDOWN_ORDER)


def first_stop_exception_is_rethrown(s: S) -> bool:
    return not s.terminal or not s.errors or bool(s.raised)


def rethrown_exception_is_earliest_in_shutdown_order(s: S) -> bool:
    return not s.terminal or not s.errors or s.raised == s.errors[0]


def rethrow_happens_only_after_all_stop_attempts(s: S) -> bool:
    if not s.terminal or not s.raised or s.raised == "synthetic-clean-error":
        return True
    rethrow_events = [index for index, event in enumerate(s.events) if event.startswith("rethrow-first-stop-error-")]
    if not rethrow_events:
        return False
    return all(f"stop-{worker}" in s.events[:rethrow_events[0]] for worker in SHUTDOWN_ORDER)


def clean_shutdown_raises_no_stop_error(s: S) -> bool:
    return not s.terminal or CASES[s.case].failures or not s.raised


def body_error_still_runs_complete_cleanup(s: S) -> bool:
    return not s.terminal or not CASES[s.case].body_error or (
        s.cleanup_ran and sorted(s.stopped) == sorted(SHUTDOWN_ORDER)
    )


SPECS = (
    ("startup order is quota, delivery, room sync, reconciler", startup_order_is_exact),
    ("every worker starts exactly once before yield", every_worker_starts_exactly_once_before_yield),
    ("shutdown order is reconciler, room sync, delivery, quota", shutdown_order_is_exact),
    ("every worker stops exactly once", every_worker_stops_exactly_once),
    ("no worker stop is duplicated", no_worker_stop_is_duplicated),
    ("reconciler failure does not prevent room-sync stop", reconciler_failure_does_not_prevent_room_sync_stop),
    ("room-sync failure does not prevent delivery stop", room_sync_failure_does_not_prevent_delivery_stop),
    ("delivery failure does not prevent quota stop", delivery_failure_does_not_prevent_quota_stop),
    ("quota failure still follows the earlier stop attempts", quota_failure_still_follows_the_earlier_stop_attempts),
    ("the first stop exception is rethrown", first_stop_exception_is_rethrown),
    ("the rethrown exception is earliest in shutdown order", rethrown_exception_is_earliest_in_shutdown_order),
    ("rethrow happens only after all stop attempts", rethrow_happens_only_after_all_stop_attempts),
    ("clean shutdown raises no stop error", clean_shutdown_raises_no_stop_error),
    ("a body error still runs complete cleanup", body_error_still_runs_complete_cleanup),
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
        ("reverse-startup-order", "mutation reversing startup order breaks the lifecycle dependency order", startup_order_is_exact),
        ("duplicate-reconciler-start", "mutation duplicating reconciler startup breaks exactly-once startup", every_worker_starts_exactly_once_before_yield),
        ("reverse-shutdown-order", "mutation reversing shutdown order strands dependents before their cleanup", shutdown_order_is_exact),
        ("skip-clean-worker-stop", "mutation skipping a clean worker stop violates complete cleanup", every_worker_stops_exactly_once),
        ("duplicate-room-sync-stop", "mutation duplicating a stop violates exactly-once cleanup", no_worker_stop_is_duplicated),
        ("short-circuit-after-reconciler-error", "mutation short-circuiting after reconciler failure skips room-sync cleanup", reconciler_failure_does_not_prevent_room_sync_stop),
        ("short-circuit-after-room-sync-error", "mutation short-circuiting after room-sync failure skips delivery cleanup", room_sync_failure_does_not_prevent_delivery_stop),
        ("short-circuit-after-delivery-error", "mutation short-circuiting after delivery failure skips quota cleanup", delivery_failure_does_not_prevent_quota_stop),
        ("drop-earlier-stops-when-quota-fails", "mutation dropping earlier stops when quota fails breaks ordered cleanup", quota_failure_still_follows_the_earlier_stop_attempts),
        ("swallow-first-error", "mutation swallowing the first stop exception hides realtime cleanup failure", first_stop_exception_is_rethrown),
        ("raise-last-error", "mutation raising the last exception loses the first shutdown failure", rethrown_exception_is_earliest_in_shutdown_order),
        ("raise-before-stopping-finishes", "mutation raising early prevents later workers from stopping", rethrow_happens_only_after_all_stop_attempts),
        ("raise-on-clean-shutdown", "mutation raising during clean shutdown creates a false failure", clean_shutdown_raises_no_stop_error),
        ("suppress-cleanup-after-body-error", "mutation suppressing finally cleanup after a body error strands every worker", body_error_still_runs_complete_cleanup),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
