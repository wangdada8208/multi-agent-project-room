"""Model 76 — cross-repo XMTP group synchronization and revocation boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave133a-xmtp-group-sync-revocation-boundary"

CASE_ORDER = (
    "unclosed-revocations-only-revoking",
    "revocation-confirm-body-pins-generation-group-target",
    "revocation-step-timeouts-five-phase-values",
    "missing-invalid-address-failclosed",
    "sync-members-before-removal-decision",
    "notice-failure-not-authoritative",
    "still-present-skips-confirm",
    "own-pending-seats-exact-owner-valid-address",
    "invite-pending-seats-exact-source-valid-address",
    "owner-merge-dedupes-seat-ids",
    "collect-blocks-unapproved-redemption-addresses",
    "remove-only-after-present-then-besteffort-notice",
    "group-sync-tick-hidden-reentrant-skipped",
    "notingroup-sync-list-restart-when-found",
    "startup-refresh-skipped-inside-stale-window",
    "cancelled-sync-never-updates-inbox",
    "reported-seats-trigger-refetch",
    "collaborator-sync-owner-only",
    "additions-cause-second-sync-member-refresh",
    "cleanup-clears-interval-and-visibility-listener",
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
    "unclosed-revocations-only-revoking": ("unclosed revocation filters admit only rows still in revoking state", ("guard:unclosed-revocations-only-revoking", "boundary:closed"), ("guard-broken:unclosed-revocations-only-revoking", "risk:unclosed-revocations-only-revoking-boundary-broken")),
    "revocation-confirm-body-pins-generation-group-target": ("revocation confirmation sends exact generation group and target-address pins", ("guard:revocation-confirm-body-pins-generation-group-target", "boundary:closed"), ("guard-broken:revocation-confirm-body-pins-generation-group-target", "risk:revocation-confirm-body-pins-generation-group-target-boundary-broken")),
    "revocation-step-timeouts-five-phase-values": ("revocation sync remove verify confirm and notify phases have exact finite timeout bounds", ("guard:revocation-step-timeouts-five-phase-values", "boundary:closed"), ("guard-broken:revocation-step-timeouts-five-phase-values", "risk:revocation-step-timeouts-five-phase-values-boundary-broken")),
    "missing-invalid-address-failclosed": ("revocation execution returns missing-address before client work when the target address is absent or invalid", ("guard:missing-invalid-address-failclosed", "boundary:closed"), ("guard-broken:missing-invalid-address-failclosed", "risk:missing-invalid-address-failclosed-boundary-broken")),
    "sync-members-before-removal-decision": ("revocation execution syncs and reads current members before deciding whether removal is needed", ("guard:sync-members-before-removal-decision", "boundary:closed"), ("guard-broken:sync-members-before-removal-decision", "risk:sync-members-before-removal-decision-boundary-broken")),
    "notice-failure-not-authoritative": ("member-revoked notice failure is ignored because the later member re-read is authoritative", ("guard:notice-failure-not-authoritative", "boundary:closed"), ("guard-broken:notice-failure-not-authoritative", "risk:notice-failure-not-authoritative-boundary-broken")),
    "still-present-skips-confirm": ("a target still present after verification is never confirmed as revoked", ("guard:still-present-skips-confirm", "boundary:closed"), ("guard-broken:still-present-skips-confirm", "risk:still-present-skips-confirm-boundary-broken")),
    "own-pending-seats-exact-owner-valid-address": ("own pending seat sync targets exactly pending seats owned by the current user with valid XMTP addresses", ("guard:own-pending-seats-exact-owner-valid-address", "boundary:closed"), ("guard-broken:own-pending-seats-exact-owner-valid-address", "risk:own-pending-seats-exact-owner-valid-address-boundary-broken")),
    "invite-pending-seats-exact-source-valid-address": ("cloud invite pending seat sync targets exactly pending invite-source seats with valid XMTP addresses", ("guard:invite-pending-seats-exact-source-valid-address", "boundary:closed"), ("guard-broken:invite-pending-seats-exact-source-valid-address", "risk:invite-pending-seats-exact-source-valid-address-boundary-broken")),
    "owner-merge-dedupes-seat-ids": ("owner seat synchronization merges own and invite targets without duplicate seat ids", ("guard:owner-merge-dedupes-seat-ids", "boundary:closed"), ("guard-broken:owner-merge-dedupes-seat-ids", "risk:owner-merge-dedupes-seat-ids-boundary-broken")),
    "collect-blocks-unapproved-redemption-addresses": ("group-sync address collection blocks pending denied expired and revoked redemption addresses unless a later approved or consumed row admits them", ("guard:collect-blocks-unapproved-redemption-addresses", "boundary:closed"), ("guard-broken:collect-blocks-unapproved-redemption-addresses", "risk:collect-blocks-unapproved-redemption-addresses-boundary-broken")),
    "remove-only-after-present-then-besteffort-notice": ("manual group removal returns not-member before removal and sends the revocation notice only after removal as best effort", ("guard:remove-only-after-present-then-besteffort-notice", "boundary:closed"), ("guard-broken:remove-only-after-present-then-besteffort-notice", "risk:remove-only-after-present-then-besteffort-notice-boundary-broken")),
    "group-sync-tick-hidden-reentrant-skipped": ("the group synchronization tick does not overlap itself and does not run while the document is hidden", ("guard:group-sync-tick-hidden-reentrant-skipped", "boundary:closed"), ("guard-broken:group-sync-tick-hidden-reentrant-skipped", "risk:group-sync-tick-hidden-reentrant-skipped-boundary-broken")),
    "notingroup-sync-list-restart-when-found": ("a not-in-group client syncs conversations and restarts the listener only when the exact group appears", ("guard:notingroup-sync-list-restart-when-found", "boundary:closed"), ("guard-broken:notingroup-sync-list-restart-when-found", "risk:notingroup-sync-list-restart-when-found-boundary-broken")),
    "startup-refresh-skipped-inside-stale-window": ("group member refresh is skipped only inside the startup-sync stale window", ("guard:startup-refresh-skipped-inside-stale-window", "boundary:closed"), ("guard-broken:startup-refresh-skipped-inside-stale-window", "risk:startup-refresh-skipped-inside-stale-window-boundary-broken")),
    "cancelled-sync-never-updates-inbox": ("a cancelled group synchronization does not publish member data into the inbox map", ("guard:cancelled-sync-never-updates-inbox", "boundary:closed"), ("guard-broken:cancelled-sync-never-updates-inbox", "risk:cancelled-sync-never-updates-inbox-boundary-broken")),
    "reported-seats-trigger-refetch": ("seat additions reported back to the Hub trigger a seat refetch", ("guard:reported-seats-trigger-refetch", "boundary:closed"), ("guard-broken:reported-seats-trigger-refetch", "risk:reported-seats-trigger-refetch-boundary-broken")),
    "collaborator-sync-owner-only": ("redeemed collaborator invite synchronization runs only for the room owner", ("guard:collaborator-sync-owner-only", "boundary:closed"), ("guard-broken:collaborator-sync-owner-only", "risk:collaborator-sync-owner-only-boundary-broken")),
    "additions-cause-second-sync-member-refresh": ("seat or collaborator additions cause a second group sync and a cancellation-aware member refresh", ("guard:additions-cause-second-sync-member-refresh", "boundary:closed"), ("guard-broken:additions-cause-second-sync-member-refresh", "risk:additions-cause-second-sync-member-refresh-boundary-broken")),
    "cleanup-clears-interval-and-visibility-listener": ("group synchronization cleanup clears its interval and removes the visibility recovery listener", ("guard:cleanup-clears-interval-and-visibility-listener", "boundary:closed"), ("guard-broken:cleanup-clears-interval-and-visibility-listener", "risk:cleanup-clears-interval-and-visibility-listener-boundary-broken")),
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
        action="commit the modeled Wave 133A XMTP group synchronization and revocation boundary",
    )
