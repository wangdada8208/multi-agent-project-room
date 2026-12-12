"""Wave 144A model84 invite concurrency bounds.

Terminal production-boundary facts anchored to merged production source on
origin/main 4499c1e (Wave 126B backend invite/bind/remove concurrency,
Wave 143D member hub/discovery hardening, and frozen frontend core).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave144a-backend-invites-concurrency-boundary'

CASE_ORDER = (
    'consume-increment',
    'consume-legacy-used-at',
    'consume-legacy-address',
    'consume-multiuse-branch',
    'consume-used-count-branch',
    'consume-used-at-none',
    'consume-capacity',
    'consume-revoked-none',
    'consume-expiry',
    'consume-pg-room-lock',
    'consume-room-active',
    'consume-room-lock-cte',
    'consume-room-lock-exists',
    'revoke-owner-lock',
    'revoke-populate-existing',
    'revoke-room-mismatch',
    'revoke-consumed-single',
    'revoke-cascade',
    'approve-scopes-within',
    'approve-dead-redeemer',
    'grant-seat-savepoint',
    'grant-seat-display-clean',
    'agent-register-replay',
    'accept-expiry-guard',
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
    'consume-increment': ('W144A invite concurrency boundary for capacity consumption increments use_count by exactly one: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-increment', 'boundary:closed'), ('guard-broken:consume-increment', 'risk:boundary-broken')),
    'consume-legacy-used-at': ('W144A invite concurrency boundary for legacy used_at is stamped only when still empty via coalesce: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-legacy-used-at', 'boundary:closed'), ('guard-broken:consume-legacy-used-at', 'risk:boundary-broken')),
    'consume-legacy-address': ('W144A invite concurrency boundary for legacy redeemed_by_address is stamped only when still empty via coalesce: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-legacy-address', 'boundary:closed'), ('guard-broken:consume-legacy-address', 'risk:boundary-broken')),
    'consume-multiuse-branch': ('W144A invite concurrency boundary for multi-use invites bypass the legacy used_at single-use guard: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-multiuse-branch', 'boundary:closed'), ('guard-broken:consume-multiuse-branch', 'risk:boundary-broken')),
    'consume-used-count-branch': ('W144A invite concurrency boundary for already-counted invites bypass the legacy used_at guard: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-used-count-branch', 'boundary:closed'), ('guard-broken:consume-used-count-branch', 'risk:boundary-broken')),
    'consume-used-at-none': ('W144A invite concurrency boundary for counter-less legacy invites require an empty used_at: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-used-at-none', 'boundary:closed'), ('guard-broken:consume-used-at-none', 'risk:boundary-broken')),
    'consume-capacity': ('W144A invite concurrency boundary for capacity requires use_count below max_uses: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-capacity', 'boundary:closed'), ('guard-broken:consume-capacity', 'risk:boundary-broken')),
    'consume-revoked-none': ('W144A invite concurrency boundary for revoked invites cannot consume capacity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-revoked-none', 'boundary:closed'), ('guard-broken:consume-revoked-none', 'risk:boundary-broken')),
    'consume-expiry': ('W144A invite concurrency boundary for expired invites cannot consume capacity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-expiry', 'boundary:closed'), ('guard-broken:consume-expiry', 'risk:boundary-broken')),
    'consume-pg-room-lock': ('W144A invite concurrency boundary for the room seat-lifecycle lock is taken only on PostgreSQL with a room id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-pg-room-lock', 'boundary:closed'), ('guard-broken:consume-pg-room-lock', 'risk:boundary-broken')),
    'consume-room-active': ('W144A invite concurrency boundary for the room lock source requires an active room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-room-active', 'boundary:closed'), ('guard-broken:consume-room-active', 'risk:boundary-broken')),
    'consume-room-lock-cte': ('W144A invite concurrency boundary for the room lock is materialized as a named CTE: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-room-lock-cte', 'boundary:closed'), ('guard-broken:consume-room-lock-cte', 'risk:boundary-broken')),
    'consume-room-lock-exists': ('W144A invite concurrency boundary for capacity consumption is gated on the room lock existence: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consume-room-lock-exists', 'boundary:closed'), ('guard-broken:consume-room-lock-exists', 'risk:boundary-broken')),
    'revoke-owner-lock': ('W144A invite concurrency boundary for invite revocation requires the owner role under update locks: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-owner-lock', 'boundary:closed'), ('guard-broken:revoke-owner-lock', 'risk:boundary-broken')),
    'revoke-populate-existing': ('W144A invite concurrency boundary for invite revocation re-reads the locked row bypassing the identity map: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-populate-existing', 'boundary:closed'), ('guard-broken:revoke-populate-existing', 'risk:boundary-broken')),
    'revoke-room-mismatch': ('W144A invite concurrency boundary for a missing or cross-room invite is refused on revocation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-room-mismatch', 'boundary:closed'), ('guard-broken:revoke-room-mismatch', 'risk:boundary-broken')),
    'revoke-consumed-single': ('W144A invite concurrency boundary for a consumed single-use invite cannot be revoked: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-consumed-single', 'boundary:closed'), ('guard-broken:revoke-consumed-single', 'risk:boundary-broken')),
    'revoke-cascade': ('W144A invite concurrency boundary for revocation cascades pending redemptions to revoked in one update: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-cascade', 'boundary:closed'), ('guard-broken:revoke-cascade', 'risk:boundary-broken')),
    'approve-scopes-within': ('W144A invite concurrency boundary for approved scopes must stay within proposed scopes at approval time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approve-scopes-within', 'boundary:closed'), ('guard-broken:approve-scopes-within', 'risk:boundary-broken')),
    'approve-dead-redeemer': ('W144A invite concurrency boundary for approval refuses a dead human redeemer before burning capacity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approve-dead-redeemer', 'boundary:closed'), ('guard-broken:approve-dead-redeemer', 'risk:boundary-broken')),
    'grant-seat-savepoint': ('W144A invite concurrency boundary for agent creation uses a savepoint so a lost username race cannot roll back capacity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:grant-seat-savepoint', 'boundary:closed'), ('guard-broken:grant-seat-savepoint', 'risk:boundary-broken')),
    'grant-seat-display-clean': ('W144A invite concurrency boundary for agent display names are normalized through the visible-name boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:grant-seat-display-clean', 'boundary:closed'), ('guard-broken:grant-seat-display-clean', 'risk:boundary-broken')),
    'agent-register-replay': ('W144A invite concurrency boundary for a lost registration race replays the winner redemption instead of a 500: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:agent-register-replay', 'boundary:closed'), ('guard-broken:agent-register-replay', 'risk:boundary-broken')),
    'accept-expiry-guard': ('W144A invite concurrency boundary for the accept path re-checks invite expiry at the exact boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:accept-expiry-guard', 'boundary:closed'), ('guard-broken:accept-expiry-guard', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model84[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 144A model84 boundary",
    )
