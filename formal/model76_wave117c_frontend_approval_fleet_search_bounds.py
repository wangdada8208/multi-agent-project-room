"""Model 76 — Wave 117C frontend approval fleet and search boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave133a-frontend-approval-fleet-search-boundary"

CASE_ORDER = (
    "approval-feed-only-pending-human-agent",
    "approval-human-displayname-before-username",
    "approval-agent-token-lookup-fallback-cloud",
    "approval-agent-copy-limits-scope-to-room",
    "approval-human-encrypted-copy-requires-owner-sync",
    "blocked-kind-folds-into-decide-preserving-count",
    "review-kind-preserves-count",
    "working-kind-preserves-count",
    "idle-kind-zeroes-count",
    "plain-status-rank-total-order",
    "normalized-blank-query-open",
    "removed-seats-excluded-direct-and-status",
    "direct-match-before-status-phrases",
    "workstate-phrases-include-all-rows",
    "positive-pending-adds-approval-phrases-once",
    "paused-live-seat-adds-paused-phrase",
    "fleet-paused-counts-as-idle-summary",
    "fleet-display-state-deduped-after-paused-fold",
    "approval-succeeded-items-retained-in-room-groups",
    "approval-batch-checkbox-disabled-after-queue",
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
    "approval-feed-only-pending-human-agent": ("approval pending feeds include only pending human or agent redemptions", ("guard:approval-feed-only-pending-human-agent", "boundary:closed"), ("guard-broken:approval-feed-only-pending-human-agent", "risk:approval-feed-only-pending-human-agent-boundary-broken")),
    "approval-human-displayname-before-username": ("human applicant labels prefer a cleaned display name over a cleaned username", ("guard:approval-human-displayname-before-username", "boundary:closed"), ("guard-broken:approval-human-displayname-before-username", "risk:approval-human-displayname-before-username-boundary-broken")),
    "approval-agent-token-lookup-fallback-cloud": ("agent applicant labels use the invite-token lookup with the fixed cloud-assistant fallback", ("guard:approval-agent-token-lookup-fallback-cloud", "boundary:closed"), ("guard-broken:approval-agent-token-lookup-fallback-cloud", "risk:approval-agent-token-lookup-fallback-cloud-boundary-broken")),
    "approval-agent-copy-limits-scope-to-room": ("agent approval copy states the agent may read and speak only in the approved room", ("guard:approval-agent-copy-limits-scope-to-room", "boundary:closed"), ("guard-broken:approval-agent-copy-limits-scope-to-room", "risk:approval-agent-copy-limits-scope-to-room-boundary-broken")),
    "approval-human-encrypted-copy-requires-owner-sync": ("human approval copy for encrypted rooms states that owner-device synchronization is required before reading", ("guard:approval-human-encrypted-copy-requires-owner-sync", "boundary:closed"), ("guard-broken:approval-human-encrypted-copy-requires-owner-sync", "risk:approval-human-encrypted-copy-requires-owner-sync-boundary-broken")),
    "blocked-kind-folds-into-decide-preserving-count": ("blocked attention folds into the decide plain status while preserving source kind and count", ("guard:blocked-kind-folds-into-decide-preserving-count", "boundary:closed"), ("guard-broken:blocked-kind-folds-into-decide-preserving-count", "risk:blocked-kind-folds-into-decide-preserving-count-boundary-broken")),
    "review-kind-preserves-count": ("review attention preserves its review kind and count", ("guard:review-kind-preserves-count", "boundary:closed"), ("guard-broken:review-kind-preserves-count", "risk:review-kind-preserves-count-boundary-broken")),
    "working-kind-preserves-count": ("working attention preserves its working kind and count", ("guard:working-kind-preserves-count", "boundary:closed"), ("guard-broken:working-kind-preserves-count", "risk:working-kind-preserves-count-boundary-broken")),
    "idle-kind-zeroes-count": ("idle attention always displays a zero count", ("guard:idle-kind-zeroes-count", "boundary:closed"), ("guard-broken:idle-kind-zeroes-count", "risk:idle-kind-zeroes-count-boundary-broken")),
    "plain-status-rank-total-order": ("plain home statuses use the exact decide review working idle total order", ("guard:plain-status-rank-total-order", "boundary:closed"), ("guard-broken:plain-status-rank-total-order", "risk:plain-status-rank-total-order-boundary-broken")),
    "normalized-blank-query-open": ("room search trims and lowercases queries and a blank query matches every room", ("guard:normalized-blank-query-open", "boundary:closed"), ("guard-broken:normalized-blank-query-open", "risk:normalized-blank-query-open-boundary-broken")),
    "removed-seats-excluded-direct-and-status": ("removed seats are excluded from searchable seat text and status-derived phrases", ("guard:removed-seats-excluded-direct-and-status", "boundary:closed"), ("guard-broken:removed-seats-excluded-direct-and-status", "risk:removed-seats-excluded-direct-and-status-boundary-broken")),
    "direct-match-before-status-phrases": ("room search tries direct room and live-seat text before status-derived phrases", ("guard:direct-match-before-status-phrases", "boundary:closed"), ("guard-broken:direct-match-before-status-phrases", "risk:direct-match-before-status-phrases-boundary-broken")),
    "workstate-phrases-include-all-rows": ("room search appends the status phrases of every work-state row", ("guard:workstate-phrases-include-all-rows", "boundary:closed"), ("guard-broken:workstate-phrases-include-all-rows", "risk:workstate-phrases-include-all-rows-boundary-broken")),
    "positive-pending-adds-approval-phrases-once": ("positive pending counts add the approval phrase set only when approval is not already present", ("guard:positive-pending-adds-approval-phrases-once", "boundary:closed"), ("guard-broken:positive-pending-adds-approval-phrases-once", "risk:positive-pending-adds-approval-phrases-once-boundary-broken")),
    "paused-live-seat-adds-paused-phrase": ("a live paused seat adds paused search phrases", ("guard:paused-live-seat-adds-paused-phrase", "boundary:closed"), ("guard-broken:paused-live-seat-adds-paused-phrase", "risk:paused-live-seat-adds-paused-phrase-boundary-broken")),
    "fleet-paused-counts-as-idle-summary": ("agent fleet summary counts paused seats in the idle bucket", ("guard:fleet-paused-counts-as-idle-summary", "boundary:closed"), ("guard-broken:fleet-paused-counts-as-idle-summary", "risk:fleet-paused-counts-as-idle-summary-boundary-broken")),
    "fleet-display-state-deduped-after-paused-fold": ("fleet summary display states fold paused into idle and then remove duplicate states", ("guard:fleet-display-state-deduped-after-paused-fold", "boundary:closed"), ("guard-broken:fleet-display-state-deduped-after-paused-fold", "risk:fleet-display-state-deduped-after-paused-fold-boundary-broken")),
    "approval-succeeded-items-retained-in-room-groups": ("successful approval decisions remain visible in their room group during the trust receipt transition", ("guard:approval-succeeded-items-retained-in-room-groups", "boundary:closed"), ("guard-broken:approval-succeeded-items-retained-in-room-groups", "risk:approval-succeeded-items-retained-in-room-groups-boundary-broken")),
    "approval-batch-checkbox-disabled-after-queue": ("an approval batch checkbox is disabled once that item already has a queued or submitted decision", ("guard:approval-batch-checkbox-disabled-after-queue", "boundary:closed"), ("guard-broken:approval-batch-checkbox-disabled-after-queue", "risk:approval-batch-checkbox-disabled-after-queue-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model76[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 133A frontend approval fleet and search boundary",
    )
