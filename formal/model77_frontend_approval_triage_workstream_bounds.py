"""Model 77 — frontend approval triage and workstream state boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave134a-frontend-approval-triage-workstream-boundary"

CASE_ORDER = (
    "workstream-timing-budgets-exact",
    "home-summary-shape-gated",
    "owned-rooms-created-by-current-user",
    "current-room-count-live-replacement-clamped",
    "decide-many-only-succeeded-cache-remove",
    "home-summary-decision-count-recomputed",
    "global-approval-decision-count-recomputed",
    "decide-many-room-global-invalidations",
    "home-real-applicant-human-only",
    "home-pending-rows-closed-kind",
    "attention-selectable-excludes-active-decisions",
    "undo-expiry-before-action",
    "cancel-decision-waiting-only-cleanup",
    "empty-detached-batch-timer-undo-cleanup",
    "submit-requires-waiting-before-submitting",
    "summary-cancel-before-optimistic-removal",
    "snapshots-before-optimistic-removal",
    "failures-restore-exact-snapshots",
    "room-invalidations-before-active-summary-refetch",
    "schedule-detaches-waiting-skips-submitting",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    "workstream-timing-budgets-exact": ("room workstream queries use exact freshness polling garbage-collection and delayed-first-fetch budgets", ("guard:workstream-timing-budgets-exact", "boundary:closed"), ("guard-broken:workstream-timing-budgets-exact", "risk:workstream-timing-budgets-exact-boundary-broken")),
    "home-summary-shape-gated": ("home summary cache data is used only after the rooms array and room_summaries object shape gate", ("guard:home-summary-shape-gated", "boundary:closed"), ("guard-broken:home-summary-shape-gated", "risk:home-summary-shape-gated-boundary-broken")),
    "owned-rooms-created-by-current-user": ("approval ownership filtering admits only rooms created by the current authenticated user", ("guard:owned-rooms-created-by-current-user", "boundary:closed"), ("guard-broken:owned-rooms-created-by-current-user", "risk:owned-rooms-created-by-current-user-boundary-broken")),
    "current-room-count-live-replacement-clamped": ("the current room pending count replaces stale fetched counts without allowing a negative total", ("guard:current-room-count-live-replacement-clamped", "boundary:closed"), ("guard-broken:current-room-count-live-replacement-clamped", "risk:current-room-count-live-replacement-clamped-boundary-broken")),
    "decide-many-only-succeeded-cache-remove": ("batch approval optimistic cache removal is limited to requests whose individual decision calls succeeded", ("guard:decide-many-only-succeeded-cache-remove", "boundary:closed"), ("guard-broken:decide-many-only-succeeded-cache-remove", "risk:decide-many-only-succeeded-cache-remove-boundary-broken")),
    "home-summary-decision-count-recomputed": ("home summary optimistic removal recomputes each room pending count from the exact remaining rows", ("guard:home-summary-decision-count-recomputed", "boundary:closed"), ("guard-broken:home-summary-decision-count-recomputed", "risk:home-summary-decision-count-recomputed-boundary-broken")),
    "global-approval-decision-count-recomputed": ("global approval optimistic removal recomputes count from the exact remaining rows", ("guard:global-approval-decision-count-recomputed", "boundary:closed"), ("guard-broken:global-approval-decision-count-recomputed", "risk:global-approval-decision-count-recomputed-boundary-broken")),
    "decide-many-room-global-invalidations": ("successful batch decisions invalidate exact room redemption seat permission home and global approval queries", ("guard:decide-many-room-global-invalidations", "boundary:closed"), ("guard-broken:decide-many-room-global-invalidations", "risk:decide-many-room-global-invalidations-boundary-broken")),
    "home-real-applicant-human-only": ("real applicant identity substitution applies only to human requests with nonempty identity text", ("guard:home-real-applicant-human-only", "boundary:closed"), ("guard-broken:home-real-applicant-human-only", "risk:home-real-applicant-human-only-boundary-broken")),
    "home-pending-rows-closed-kind": ("home pending rows become attention requests only when pending and exactly human or agent kind", ("guard:home-pending-rows-closed-kind", "boundary:closed"), ("guard-broken:home-pending-rows-closed-kind", "risk:home-pending-rows-closed-kind-boundary-broken")),
    "attention-selectable-excludes-active-decisions": ("approval attention selection excludes items already waiting or submitting in a decision batch", ("guard:attention-selectable-excludes-active-decisions", "boundary:closed"), ("guard-broken:attention-selectable-excludes-active-decisions", "risk:attention-selectable-excludes-active-decisions-boundary-broken")),
    "undo-expiry-before-action": ("expired triage undo entries are discarded before any cancel or restore action is attempted", ("guard:undo-expiry-before-action", "boundary:closed"), ("guard-broken:undo-expiry-before-action", "risk:undo-expiry-before-action-boundary-broken")),
    "cancel-decision-waiting-only-cleanup": ("decision cancellation acts only on waiting batches and clears timers state ownership and undo affordances", ("guard:cancel-decision-waiting-only-cleanup", "boundary:closed"), ("guard-broken:cancel-decision-waiting-only-cleanup", "risk:cancel-decision-waiting-only-cleanup-boundary-broken")),
    "empty-detached-batch-timer-undo-cleanup": ("detaching the final waiting item clears the batch timer and removes batch and undo state", ("guard:empty-detached-batch-timer-undo-cleanup", "boundary:closed"), ("guard-broken:empty-detached-batch-timer-undo-cleanup", "risk:empty-detached-batch-timer-undo-cleanup-boundary-broken")),
    "submit-requires-waiting-before-submitting": ("decision submission requires a waiting batch before marking it submitting and starting network work", ("guard:submit-requires-waiting-before-submitting", "boundary:closed"), ("guard-broken:submit-requires-waiting-before-submitting", "risk:submit-requires-waiting-before-submitting-boundary-broken")),
    "summary-cancel-before-optimistic-removal": ("home summary queries are cancelled before optimistic approval removal begins", ("guard:summary-cancel-before-optimistic-removal", "boundary:closed"), ("guard-broken:summary-cancel-before-optimistic-removal", "risk:summary-cancel-before-optimistic-removal-boundary-broken")),
    "snapshots-before-optimistic-removal": ("exact redemption snapshots are captured before optimistic removal so partial failure can restore them", ("guard:snapshots-before-optimistic-removal", "boundary:closed"), ("guard-broken:snapshots-before-optimistic-removal", "risk:snapshots-before-optimistic-removal-boundary-broken")),
    "failures-restore-exact-snapshots": ("failed batch decisions restore only the exact prior redemption snapshots into the home summary", ("guard:failures-restore-exact-snapshots", "boundary:closed"), ("guard-broken:failures-restore-exact-snapshots", "risk:failures-restore-exact-snapshots-boundary-broken")),
    "room-invalidations-before-active-summary-refetch": ("room redemption seat and permission invalidations finish before the active home summary refetch", ("guard:room-invalidations-before-active-summary-refetch", "boundary:closed"), ("guard-broken:room-invalidations-before-active-summary-refetch", "risk:room-invalidations-before-active-summary-refetch-boundary-broken")),
    "schedule-detaches-waiting-skips-submitting": ("scheduling a new decision skips submitting items and atomically detaches items already waiting in another batch", ("guard:schedule-detaches-waiting-skips-submitting", "boundary:closed"), ("guard-broken:schedule-detaches-waiting-skips-submitting", "risk:schedule-detaches-waiting-skips-submitting-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model77[{s.case}, facts={s.facts}, outcome={s.outcome}]"


SPECS = declarative_specs(CASES, CASE_ORDER)


def run_checks(*, mutate: bool = False):
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=declarative_variants(CASES, CASE_ORDER),
        mutate=mutate,
        action="commit the modeled Wave 134A frontend approval triage and workstream boundary",
    )
