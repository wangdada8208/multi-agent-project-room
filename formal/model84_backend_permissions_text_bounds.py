"""Wave 144A model84 permission and text bounds.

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

MODEL = 'wave144a-backend-permissions-text-boundary'

CASE_ORDER = (
    'username-invisible',
    'username-trim',
    'username-blank',
    'confirm-generation-pin',
    'confirm-group-pin',
    'confirm-address-pin',
    'confirm-idempotent',
    'invite-ambiguous-409',
    'invite-already-member',
    'invite-revoking-block',
    'remove-savepoint',
    'remove-member-intent',
    'remove-seat-intents-read',
    'bind-viewer-role',
    'text-blank-set',
    'text-none-none',
    'text-blank-to-space',
    'text-printable-joiner',
    'text-collapse',
    'text-nothing-visible',
    'text-invisible-nonprintable',
    'text-invisible-cf-cc',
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
    'username-invisible': ('W144A permission and text boundary for invite usernames with invisible identity characters are refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-invisible', 'boundary:closed'), ('guard-broken:username-invisible', 'risk:boundary-broken')),
    'username-trim': ('W144A permission and text boundary for invite usernames are trimmed after the invisible-character refusal: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-trim', 'boundary:closed'), ('guard-broken:username-trim', 'risk:boundary-broken')),
    'username-blank': ('W144A permission and text boundary for a whitespace-only invite username is refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-blank', 'boundary:closed'), ('guard-broken:username-blank', 'risk:boundary-broken')),
    'confirm-generation-pin': ('W144A permission and text boundary for revocation confirmation is pinned to the stored generation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:confirm-generation-pin', 'boundary:closed'), ('guard-broken:confirm-generation-pin', 'risk:boundary-broken')),
    'confirm-group-pin': ('W144A permission and text boundary for revocation confirmation is pinned to the stored XMTP group: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:confirm-group-pin', 'boundary:closed'), ('guard-broken:confirm-group-pin', 'risk:boundary-broken')),
    'confirm-address-pin': ('W144A permission and text boundary for revocation confirmation is pinned to the stored target address: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:confirm-address-pin', 'boundary:closed'), ('guard-broken:confirm-address-pin', 'risk:boundary-broken')),
    'confirm-idempotent': ('W144A permission and text boundary for confirming an already-revoked intent is idempotent: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:confirm-idempotent', 'boundary:closed'), ('guard-broken:confirm-idempotent', 'risk:boundary-broken')),
    'invite-ambiguous-409': ('W144A permission and text boundary for an ambiguous username match is refused instead of inviting a guessed account: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:invite-ambiguous-409', 'boundary:closed'), ('guard-broken:invite-ambiguous-409', 'risk:boundary-broken')),
    'invite-already-member': ('W144A permission and text boundary for inviting an existing member is refused with 409: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:invite-already-member', 'boundary:closed'), ('guard-broken:invite-already-member', 'risk:boundary-broken')),
    'invite-revoking-block': ('W144A permission and text boundary for inviting a member still under revocation review is refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:invite-revoking-block', 'boundary:closed'), ('guard-broken:invite-revoking-block', 'risk:boundary-broken')),
    'remove-savepoint': ('W144A permission and text boundary for each seat retirement runs in its own savepoint during member removal: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:remove-savepoint', 'boundary:closed'), ('guard-broken:remove-savepoint', 'risk:boundary-broken')),
    'remove-member-intent': ('W144A permission and text boundary for a member-row revocation intent is still created for humans and directly bound addresses: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:remove-member-intent', 'boundary:closed'), ('guard-broken:remove-member-intent', 'risk:boundary-broken')),
    'remove-seat-intents-read': ('W144A permission and text boundary for seat revocation intents are re-read after the per-seat savepoint loop: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:remove-seat-intents-read', 'boundary:closed'), ('guard-broken:remove-seat-intents-read', 'risk:boundary-broken')),
    'bind-viewer-role': ('W144A permission and text boundary for address binding requires at least viewer membership inside the room lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bind-viewer-role', 'boundary:closed'), ('guard-broken:bind-viewer-role', 'risk:boundary-broken')),
    'text-blank-set': ('W144A permission and text boundary for the visually blank character set is enumerated at the text boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-blank-set', 'boundary:closed'), ('guard-broken:text-blank-set', 'risk:boundary-broken')),
    'text-none-none': ('W144A permission and text boundary for a missing display name normalizes to None: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-none-none', 'boundary:closed'), ('guard-broken:text-none-none', 'risk:boundary-broken')),
    'text-blank-to-space': ('W144A permission and text boundary for visually blank characters become spaces during name normalization: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-blank-to-space', 'boundary:closed'), ('guard-broken:text-blank-to-space', 'risk:boundary-broken')),
    'text-printable-joiner': ('W144A permission and text boundary for non-printable characters become spaces except meaningful joiners: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-printable-joiner', 'boundary:closed'), ('guard-broken:text-printable-joiner', 'risk:boundary-broken')),
    'text-collapse': ('W144A permission and text boundary for normalized names collapse whitespace runs to single spaces: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-collapse', 'boundary:closed'), ('guard-broken:text-collapse', 'risk:boundary-broken')),
    'text-nothing-visible': ('W144A permission and text boundary for a name with nothing visible remaining is rejected as None: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-nothing-visible', 'boundary:closed'), ('guard-broken:text-nothing-visible', 'risk:boundary-broken')),
    'text-invisible-nonprintable': ('W144A permission and text boundary for identity validation flags non-printable non-space characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-invisible-nonprintable', 'boundary:closed'), ('guard-broken:text-invisible-nonprintable', 'risk:boundary-broken')),
    'text-invisible-cf-cc': ('W144A permission and text boundary for identity validation flags Cf and Cc characters except meaningful joiners: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:text-invisible-cf-cc', 'boundary:closed'), ('guard-broken:text-invisible-cf-cc', 'risk:boundary-broken')),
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
