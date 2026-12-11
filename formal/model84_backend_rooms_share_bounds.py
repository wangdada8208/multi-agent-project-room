"""Wave 144A model84 room share and binding bounds.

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

MODEL = 'wave144a-backend-rooms-share-boundary'

CASE_ORDER = (
    'deactivate-locked-get',
    'deactivate-owner-only',
    'deactivate-inactive',
    'share-xmtp-refused',
    'share-token-secret',
    'share-expiry-window',
    'shared-outerjoin-user',
    'shared-outerjoin-perm',
    'shared-outerjoin-room',
    'shared-expiry-where',
    'shared-missing-404',
    'shared-creator-guard',
    'shared-room-guard',
    'shared-xmtp-empty',
    'revoke-all-bulk',
    'revoke-all-count',
    'binding-conflict-code',
    'binding-is-null-claim',
    'binding-winner-rowcount',
    'binding-same-group-idempotent',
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
    'deactivate-locked-get': ('W144A room share and binding boundary for room deactivation loads the room locked and fresh from the identity map: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:deactivate-locked-get', 'boundary:closed'), ('guard-broken:deactivate-locked-get', 'risk:boundary-broken')),
    'deactivate-owner-only': ('W144A room share and binding boundary for only the room owner may deactivate a room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:deactivate-owner-only', 'boundary:closed'), ('guard-broken:deactivate-owner-only', 'risk:boundary-broken')),
    'deactivate-inactive': ('W144A room share and binding boundary for an inactive room deactivation returns the shared 404: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:deactivate-inactive', 'boundary:closed'), ('guard-broken:deactivate-inactive', 'risk:boundary-broken')),
    'share-xmtp-refused': ('W144A room share and binding boundary for encrypted rooms refuse read-only share link creation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:share-xmtp-refused', 'boundary:closed'), ('guard-broken:share-xmtp-refused', 'risk:boundary-broken')),
    'share-token-secret': ('W144A room share and binding boundary for share tokens are generated from the secrets module: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:share-token-secret', 'boundary:closed'), ('guard-broken:share-token-secret', 'risk:boundary-broken')),
    'share-expiry-window': ('W144A room share and binding boundary for share expiry is bounded by the validated expires_hours window: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:share-expiry-window', 'boundary:closed'), ('guard-broken:share-expiry-window', 'risk:boundary-broken')),
    'shared-outerjoin-user': ('W144A room share and binding boundary for the shared read loads the token creator in the same outer-join query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-outerjoin-user', 'boundary:closed'), ('guard-broken:shared-outerjoin-user', 'risk:boundary-broken')),
    'shared-outerjoin-perm': ('W144A room share and binding boundary for the shared read joins the creator permission in the same query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-outerjoin-perm', 'boundary:closed'), ('guard-broken:shared-outerjoin-perm', 'risk:boundary-broken')),
    'shared-outerjoin-room': ('W144A room share and binding boundary for the shared read loads the room in the same outer-join query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-outerjoin-room', 'boundary:closed'), ('guard-broken:shared-outerjoin-room', 'risk:boundary-broken')),
    'shared-expiry-where': ('W144A room share and binding boundary for the shared read filters expired tokens inside the boundary query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-expiry-where', 'boundary:closed'), ('guard-broken:shared-expiry-where', 'risk:boundary-broken')),
    'shared-missing-404': ('W144A room share and binding boundary for a missing or expired share token reads as 404: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-missing-404', 'boundary:closed'), ('guard-broken:shared-missing-404', 'risk:boundary-broken')),
    'shared-creator-guard': ('W144A room share and binding boundary for a share link dies when its creator is inactive or no longer privileged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-creator-guard', 'boundary:closed'), ('guard-broken:shared-creator-guard', 'risk:boundary-broken')),
    'shared-room-guard': ('W144A room share and binding boundary for a share link for a missing or inactive room reads as 404: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-room-guard', 'boundary:closed'), ('guard-broken:shared-room-guard', 'risk:boundary-broken')),
    'shared-xmtp-empty': ('W144A room share and binding boundary for encrypted rooms return no Hub messages through a share link: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shared-xmtp-empty', 'boundary:closed'), ('guard-broken:shared-xmtp-empty', 'risk:boundary-broken')),
    'revoke-all-bulk': ('W144A room share and binding boundary for revoking all share tokens is one bulk DELETE statement: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-all-bulk', 'boundary:closed'), ('guard-broken:revoke-all-bulk', 'risk:boundary-broken')),
    'revoke-all-count': ('W144A room share and binding boundary for bulk share revocation reports the deleted rowcount: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoke-all-count', 'boundary:closed'), ('guard-broken:revoke-all-count', 'risk:boundary-broken')),
    'binding-conflict-code': ('W144A room share and binding boundary for binding conflicts carry a stable machine-readable code: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:binding-conflict-code', 'boundary:closed'), ('guard-broken:binding-conflict-code', 'risk:boundary-broken')),
    'binding-is-null-claim': ('W144A room share and binding boundary for the first XMTP binding is claimed only while the group id is still null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:binding-is-null-claim', 'boundary:closed'), ('guard-broken:binding-is-null-claim', 'risk:boundary-broken')),
    'binding-winner-rowcount': ('W144A room share and binding boundary for a binding claim is judged by the single-row rowcount: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:binding-winner-rowcount', 'boundary:closed'), ('guard-broken:binding-winner-rowcount', 'risk:boundary-broken')),
    'binding-same-group-idempotent': ('W144A room share and binding boundary for re-binding the same XMTP group is idempotent after a lost claim race: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:binding-same-group-idempotent', 'boundary:closed'), ('guard-broken:binding-same-group-idempotent', 'risk:boundary-broken')),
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
