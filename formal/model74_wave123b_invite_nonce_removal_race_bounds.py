"""Model 74 — Wave 123B invite nonce and member-removal race boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave123b-invite-nonce-removal-race-boundary'

CASE_ORDER = (
    'accept-approval-room-lock-before-pending-guard',
    'redeem-approval-room-lock-before-pending-guard',
    'agent-register-room-lock-before-pending-guard',
    'pending-guard-rechecks-revoked-inside-lock',
    'pending-guard-rechecks-expiry-before-count',
    'pending-row-insert-after-removal-cutoff',
    'approval-passes-invite-created-at-to-permission',
    'latest-revocation-created-generation-order',
    'invite-cutoff-inclusive',
    'permission-cutoff-before-insert',
    'nonce-advisory-lock-action-address-digest',
    'nonce-expired-delete-before-live-count',
    'nonce-live-count-unconsumed-unexpired',
    'nonce-random-entropy-and-ttl',
    'nonce-binding-exact-action-resource-address',
    'signature-verified-before-consume',
    'nonce-consume-conditional-unexpired-rowcount',
    'nonce-race-reread-distinguishes-replay-expiry',
    'google-first-login-race-returns-winner',
    'username-normalized-keys-bounded-before-registration',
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
    'accept-approval-room-lock-before-pending-guard': ('the approval accept path takes the active-room write lock before the pending queue guard or insertion', ('guard:accept-approval-room-lock-before-pending-guard', 'boundary:closed'), ('guard-broken:accept-approval-room-lock-before-pending-guard', 'risk:accept-approval-room-lock-before-pending-guard-boundary-broken')),
    'redeem-approval-room-lock-before-pending-guard': ('the signed redeem approval path takes the active-room write lock before the pending queue guard or insertion', ('guard:redeem-approval-room-lock-before-pending-guard', 'boundary:closed'), ('guard-broken:redeem-approval-room-lock-before-pending-guard', 'risk:redeem-approval-room-lock-before-pending-guard-boundary-broken')),
    'agent-register-room-lock-before-pending-guard': ('agent self-registration takes the active-room write lock before the pending queue guard or insertion', ('guard:agent-register-room-lock-before-pending-guard', 'boundary:closed'), ('guard-broken:agent-register-room-lock-before-pending-guard', 'risk:agent-register-room-lock-before-pending-guard-boundary-broken')),
    'pending-guard-rechecks-revoked-inside-lock': ('the pending guard re-reads the invite and rejects a revoked invite before counting queue rows', ('guard:pending-guard-rechecks-revoked-inside-lock', 'boundary:closed'), ('guard-broken:pending-guard-rechecks-revoked-inside-lock', 'risk:pending-guard-rechecks-revoked-inside-lock-boundary-broken')),
    'pending-guard-rechecks-expiry-before-count': ('the pending guard re-reads the invite and rejects exact expiry before counting queue rows', ('guard:pending-guard-rechecks-expiry-before-count', 'boundary:closed'), ('guard-broken:pending-guard-rechecks-expiry-before-count', 'risk:pending-guard-rechecks-expiry-before-count-boundary-broken')),
    'pending-row-insert-after-removal-cutoff': ('a human pending row is inserted only after the member-removal cutoff gate succeeds', ('guard:pending-row-insert-after-removal-cutoff', 'boundary:closed'), ('guard-broken:pending-row-insert-after-removal-cutoff', 'risk:pending-row-insert-after-removal-cutoff-boundary-broken')),
    'approval-passes-invite-created-at-to-permission': ('owner approval passes the invite creation time into the membership admission boundary', ('guard:approval-passes-invite-created-at-to-permission', 'boundary:closed'), ('guard-broken:approval-passes-invite-created-at-to-permission', 'risk:approval-passes-invite-created-at-to-permission-boundary-broken')),
    'latest-revocation-created-generation-order': ('the latest member removal is ordered by creation time and then revocation generation', ('guard:latest-revocation-created-generation-order', 'boundary:closed'), ('guard-broken:latest-revocation-created-generation-order', 'risk:latest-revocation-created-generation-order-boundary-broken')),
    'invite-cutoff-inclusive': ('an invite created at exactly the removal time is too old to readmit that member', ('guard:invite-cutoff-inclusive', 'boundary:closed'), ('guard-broken:invite-cutoff-inclusive', 'risk:invite-cutoff-inclusive-boundary-broken')),
    'permission-cutoff-before-insert': ('the invite-age cutoff runs before a replacement permission row is added or flushed', ('guard:permission-cutoff-before-insert', 'boundary:closed'), ('guard-broken:permission-cutoff-before-insert', 'risk:permission-cutoff-before-insert-boundary-broken')),
    'nonce-advisory-lock-action-address-digest': ('PostgreSQL nonce issuance serializes on a signed advisory key derived from action and normalized address', ('guard:nonce-advisory-lock-action-address-digest', 'boundary:closed'), ('guard-broken:nonce-advisory-lock-action-address-digest', 'risk:nonce-advisory-lock-action-address-digest-boundary-broken')),
    'nonce-expired-delete-before-live-count': ('expired nonce rows are deleted before the live-challenge count is measured', ('guard:nonce-expired-delete-before-live-count', 'boundary:closed'), ('guard-broken:nonce-expired-delete-before-live-count', 'risk:nonce-expired-delete-before-live-count-boundary-broken')),
    'nonce-live-count-unconsumed-unexpired': ('the nonce cap counts only rows for the same action and address that are unconsumed and unexpired', ('guard:nonce-live-count-unconsumed-unexpired', 'boundary:closed'), ('guard-broken:nonce-live-count-unconsumed-unexpired', 'risk:nonce-live-count-unconsumed-unexpired-boundary-broken')),
    'nonce-random-entropy-and-ttl': ('each nonce is fresh URL-safe entropy with the fixed bounded challenge lifetime', ('guard:nonce-random-entropy-and-ttl', 'boundary:closed'), ('guard-broken:nonce-random-entropy-and-ttl', 'risk:nonce-random-entropy-and-ttl-boundary-broken')),
    'nonce-binding-exact-action-resource-address': ('verification rejects a nonce unless action resource and normalized address exactly match the stored row', ('guard:nonce-binding-exact-action-resource-address', 'boundary:closed'), ('guard-broken:nonce-binding-exact-action-resource-address', 'risk:nonce-binding-exact-action-resource-address-boundary-broken')),
    'signature-verified-before-consume': ('the recovered signer is compared with the claimed address before any nonce consumption update', ('guard:signature-verified-before-consume', 'boundary:closed'), ('guard-broken:signature-verified-before-consume', 'risk:signature-verified-before-consume-boundary-broken')),
    'nonce-consume-conditional-unexpired-rowcount': ('nonce consumption is one conditional unconsumed unexpired update whose rowcount decides success', ('guard:nonce-consume-conditional-unexpired-rowcount', 'boundary:closed'), ('guard-broken:nonce-consume-conditional-unexpired-rowcount', 'risk:nonce-consume-conditional-unexpired-rowcount-boundary-broken')),
    'nonce-race-reread-distinguishes-replay-expiry': ('a lost nonce consume race is re-read and reported truthfully as replay or expiry', ('guard:nonce-race-reread-distinguishes-replay-expiry', 'boundary:closed'), ('guard-broken:nonce-race-reread-distinguishes-replay-expiry', 'risk:nonce-race-reread-distinguishes-replay-expiry-boundary-broken')),
    'google-first-login-race-returns-winner': ('concurrent first Google logins roll back the loser and converge to the winning human account', ('guard:google-first-login-race-returns-winner', 'boundary:closed'), ('guard-broken:google-first-login-race-returns-winner', 'risk:google-first-login-race-returns-winner-boundary-broken')),
    'username-normalized-keys-bounded-before-registration': ('registration rejects a username whose casefolded or comparison identity key exceeds the database boundary', ('guard:username-normalized-keys-bounded-before-registration', 'boundary:closed'), ('guard-broken:username-normalized-keys-bounded-before-registration', 'risk:username-normalized-keys-bounded-before-registration-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model74[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 131A invite and authentication boundary',
    )
