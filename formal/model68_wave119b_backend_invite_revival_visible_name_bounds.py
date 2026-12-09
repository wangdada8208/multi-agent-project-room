"""Model 68 — Wave 119B invite anti-revival and visible-name boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave119b-backend-invite-revival-visible-name-boundary'

CASE_ORDER = ('visible-blank-alphabet-closed', 'blank-preconverted-before-printable', 'meaningful-joiners-preserved', 'whitespace-collapsed-single-line', 'all-invisible-none', 'register-display-normalized-rejects-none', 'email-register-fallback-local-part', 'room-name-normalized-rejects-none', 'room-write-lock-postgres-for-update', 'room-write-lock-rechecks-active', 'accept-open-locks-before-revocation', 'active-revocation-exact-room-user-revoking', 'active-revocation-newest-generation', 'accept-active-revocation-blocks-409', 'latest-revocation-member-key-exact', 'latest-revocation-newest-created-generation', 'stale-invite-created-before-removal-blocks', 'revocation-checks-before-capacity-consume', 'replayed-member-removal-blocks-rebuild', 'consumed-replay-locks-room-before-rebuild', 'human-prior-consumed-locks-before-rebind', 'missing-redeemer-address-only-bound', 'bind-integrity-error-409-no-500', 'pending-human-address-attached-no-duplicate', 'pending-expiry-min-invite-and-ttl')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'visible-blank-alphabet-closed': ('the visually blank Unicode alphabet is the closed five-character production set', ('blank-set:5-exact', 'blank-rendered-as-space'), ('blank-set-widened-or-missing', 'visible-name-confusion')),
    'blank-preconverted-before-printable': ('blank glyph conversion happens before the printable-character normalization pass', ('blank-to-space-first', 'then-printable-filter'), ('printable-first', 'blank-letter-survives')),
    'meaningful-joiners-preserved': ('meaningful zero-width joiners survive while other invisible controls become spaces', ('joiner-preserved', 'other-controls-space'), ('joiners-dropped-or-controls-kept', 'names-corrupt')),
    'whitespace-collapsed-single-line': ('visible names collapse all whitespace to one single-line space-separated form', ('whitespace-collapsed', 'edges-trimmed'), ('newlines-or-runs-survive', 'display-shape-confusion')),
    'all-invisible-none': ('a name with no visible printable character normalizes to rejection instead of an empty visible identity', ('no-visible-char', 'none'), ('blank-only-name', 'empty-or-invisible-identity-accepted')),
    'register-display-normalized-rejects-none': ('password registration normalizes display names and rejects a none result', ('register-validator', 'none-rejected-422'), ('raw-display-name-stored', 'blank-identity-accepted')),
    'email-register-fallback-local-part': ('email registration uses a normalized display name or the bounded local-part fallback', ('normalize-first', 'local-part-fallback<=128'), ('blank-or-raw-display-stored', 'invisible-or-oversized-identity')),
    'room-name-normalized-rejects-none': ('room creation normalizes names and rejects invisible-only Unicode names', ('room-name-validator', 'none-rejected'), ('raw-room-name-stored', 'blank-room-accepted')),
    'room-write-lock-postgres-for-update': ('invite writes serialize on the active room row with FOR UPDATE on PostgreSQL', ('postgres-room-row', 'with_for_update'), ('no-room-row-lock', 'close-or-owner-race')),
    'room-write-lock-rechecks-active': ('the locked invite-write room is reread and missing or inactive rooms are rejected', ('locked-room-reread', 'inactive-or-missing-404'), ('stale-room-used', 'closed-room-membership-written')),
    'accept-open-locks-before-revocation': ('open invite acceptance takes the room lifecycle lock before revocation resurrection checks', ('lock-first', 'then-revocation-checks'), ('revocation-check-unlocked', 'removal-race-resurrects-member')),
    'active-revocation-exact-room-user-revoking': ('active revocation lookup is scoped to the exact room user and revoking state', ('room+user+revoking', 'exact-row-only'), ('wrong-scope-or-status', 'foreign-or-finished-intent-blocks-or-allows')),
    'active-revocation-newest-generation': ('an active member revocation chooses the newest generation only', ('generation-desc', 'limit:1'), ('stale-generation-used', 'revocation-state-confused')),
    'accept-active-revocation-blocks-409': ('an in-flight member revocation blocks self-service open invite acceptance with 409', ('active-revoking', '409-before-capacity'), ('active-revoking', 'membership-recreated')),
    'latest-revocation-member-key-exact': ('latest revocation lookup uses the exact durable member room user target key', ('target-key:member-room-user', 'exact'), ('wrong-target-key', 'removal-history-missed')),
    'latest-revocation-newest-created-generation': ('latest revocation ordering uses created time then generation descending with limit one', ('created-at-desc', 'generation-desc-limit1'), ('oldest-or-unordered', 'stale-removal-compared')),
    'stale-invite-created-before-removal-blocks': ('an invite created at or before the latest removal cannot re-admit that removed member', ('invite-created<=removal', '409'), ('stale-invite-accepted', 'removed-member-resurrected')),
    'revocation-checks-before-capacity-consume': ('open invite capacity is consumed only after active and latest revocation checks pass', ('revocation-checks-first', 'then-conditional-capacity-update'), ('capacity-first', 'denied-member-burns-or-reuses-slot')),
    'replayed-member-removal-blocks-rebuild': ('a consumed redemption cannot rebuild missing membership after any explicit member removal', ('replayed-membership', 'member-revocation-exists-409'), ('consumed-token-permanent-capability', 'removal-bypassed')),
    'consumed-replay-locks-room-before-rebuild': ('consumed redemption replay locks the active room before rebuilding membership', ('room-lock', 'then-ensure-replayed-member'), ('unlocked-rebuild', 'room-close-or-removal-race')),
    'human-prior-consumed-locks-before-rebind': ('a prior human consumption locks the active room before binding the verified XMTP address', ('lock-first', 'then-address-bind-and-membership'), ('bind-before-lock', 'revocation-or-close-race')),
    'missing-redeemer-address-only-bound': ('only a missing redeemer address is filled on replay; an existing binding is never overwritten', ('redeemer-address-none', 'fill-once'), ('existing-address-overwritten', 'identity-rebinding')),
    'bind-integrity-error-409-no-500': ('address binding uniqueness conflicts roll back and become a 409 rather than a server error', ('integrity-error', 'rollback+409'), ('integrity-error', '500-or-partial-write')),
    'pending-human-address-attached-no-duplicate': ('a verified address attaches to the existing pending human request instead of filing a duplicate', ('pending-human', 'attach-address-no-duplicate'), ('duplicate-pending-created', 'approval-queue-confused')),
    'pending-expiry-min-invite-and-ttl': ('pending invite redemption expiry is the minimum of invite expiry and the bounded pending TTL', ('min(invite-expiry,now+ttl)', 'stored-before-commit'), ('unbounded-or-later-expiry', 'stale-pending-revival')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model68[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 125A production boundary",
    )
