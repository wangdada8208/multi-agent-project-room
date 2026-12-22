"""member room connection revocation sender-policy bounds (Wave 139A model82).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 8eb38a3 (Wave 128B routines / Wave 132D member /
Wave 140 frontend overhaul stable boundaries). Mutations remove exactly the
guarded facts; every mutation must therefore produce a shortest non-empty
counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave139a-member-connection-revocation-boundary'

CASE_ORDER = (
    'roomconn-group-join-grace-default',
    'roomconn-grace-expire-terminal',
    'roomconn-restore-reentrancy-guard',
    'roomconn-syncing-reset-finally',
    'roomconn-joined-room-active-check',
    'roomconn-history-malformed-warned',
    'roomconn-send-rejected-guard',
    'roomconn-seat-unavailable-no-room',
    'revocation-key-lowercase-address',
    'revocation-stored-address-shape',
    'revocation-corrupt-store-refuse-load',
    'revocation-overflow-conversations-cap',
    'revocation-overflow-failclosed-has',
    'revocation-remove-failure-restores-entry',
    'revocation-apply-target-lowercase',
    'senderpolicy-sender-lowercase',
    'senderpolicy-sender-address-shape',
    'senderpolicy-isgroup-boolean-required',
    'senderpolicy-roster-epoch-unchanged',
    'senderpolicy-stale-grace-half-ttl',
    'senderpolicy-stale-expired-not-restored',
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
    'roomconn-group-join-grace-default': ('W132D member connection revocation boundary for group join grace defaults to ten minutes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-group-join-grace-default', "boundary:closed"), ('guard-broken:roomconn-group-join-grace-default', "risk:boundary-broken")),
    'roomconn-grace-expire-terminal': ('W132D member connection revocation boundary for grace expiry marks active group terminal: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-grace-expire-terminal', "boundary:closed"), ('guard-broken:roomconn-grace-expire-terminal', "risk:boundary-broken")),
    'roomconn-restore-reentrancy-guard': ('W132D member connection revocation boundary for restoreInbox reentrancy and seat guards: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-restore-reentrancy-guard', "boundary:closed"), ('guard-broken:roomconn-restore-reentrancy-guard', "risk:boundary-broken")),
    'roomconn-syncing-reset-finally': ('W132D member connection revocation boundary for syncing flag reset in finally: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-syncing-reset-finally', "boundary:closed"), ('guard-broken:roomconn-syncing-reset-finally', "risk:boundary-broken")),
    'roomconn-joined-room-active-check': ('W132D member connection revocation boundary for joined room requires an active group conversation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-joined-room-active-check', "boundary:closed"), ('guard-broken:roomconn-joined-room-active-check', "risk:boundary-broken")),
    'roomconn-history-malformed-warned': ('W132D member connection revocation boundary for history sync warns when malformed messages were skipped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-history-malformed-warned', "boundary:closed"), ('guard-broken:roomconn-history-malformed-warned', "risk:boundary-broken")),
    'roomconn-send-rejected-guard': ('W132D member connection revocation boundary for outbound send rejection guard: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-send-rejected-guard', "boundary:closed"), ('guard-broken:roomconn-send-rejected-guard', "risk:boundary-broken")),
    'roomconn-seat-unavailable-no-room': ('W132D member connection revocation boundary for unavailable or terminal seat yields no joined room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roomconn-seat-unavailable-no-room', "boundary:closed"), ('guard-broken:roomconn-seat-unavailable-no-room', "risk:boundary-broken")),
    'revocation-key-lowercase-address': ('W132D member connection revocation boundary for revocation key lowercases the address: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-key-lowercase-address', "boundary:closed"), ('guard-broken:revocation-key-lowercase-address', "risk:boundary-broken")),
    'revocation-stored-address-shape': ('W132D member connection revocation boundary for stored revocation address must be lowercase hex shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-stored-address-shape', "boundary:closed"), ('guard-broken:revocation-stored-address-shape', "risk:boundary-broken")),
    'revocation-corrupt-store-refuse-load': ('W132D member connection revocation boundary for corrupt revocation store refuses to load: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-corrupt-store-refuse-load', "boundary:closed"), ('guard-broken:revocation-corrupt-store-refuse-load', "risk:boundary-broken")),
    'revocation-overflow-conversations-cap': ('W132D member connection revocation boundary for overflow conversations escalate to overflow-all: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-overflow-conversations-cap', "boundary:closed"), ('guard-broken:revocation-overflow-conversations-cap', "risk:boundary-broken")),
    'revocation-overflow-failclosed-has': ('W132D member connection revocation boundary for overflow-all makes has() fail closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-overflow-failclosed-has', "boundary:closed"), ('guard-broken:revocation-overflow-failclosed-has', "risk:boundary-broken")),
    'revocation-remove-failure-restores-entry': ('W132D member connection revocation boundary for failed remove persist restores the entry: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-remove-failure-restores-entry', "boundary:closed"), ('guard-broken:revocation-remove-failure-restores-entry', "risk:boundary-broken")),
    'revocation-apply-target-lowercase': ('W132D member connection revocation boundary for member_revoked target normalized lowercase: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-apply-target-lowercase', "boundary:closed"), ('guard-broken:revocation-apply-target-lowercase', "risk:boundary-broken")),
    'senderpolicy-sender-lowercase': ('W132D member connection revocation boundary for sender normalized lowercase before authorization: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:senderpolicy-sender-lowercase', "boundary:closed"), ('guard-broken:senderpolicy-sender-lowercase', "risk:boundary-broken")),
    'senderpolicy-sender-address-shape': ('W132D member connection revocation boundary for sender must match lowercase hex address shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:senderpolicy-sender-address-shape', "boundary:closed"), ('guard-broken:senderpolicy-sender-address-shape', "risk:boundary-broken")),
    'senderpolicy-isgroup-boolean-required': ('W132D member connection revocation boundary for unknown isGroup fails closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:senderpolicy-isgroup-boolean-required', "boundary:closed"), ('guard-broken:senderpolicy-isgroup-boolean-required', "risk:boundary-broken")),
    'senderpolicy-roster-epoch-unchanged': ('W132D member connection revocation boundary for roster epoch change during check fails closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:senderpolicy-roster-epoch-unchanged', "boundary:closed"), ('guard-broken:senderpolicy-roster-epoch-unchanged', "risk:boundary-broken")),
    'senderpolicy-stale-grace-half-ttl': ('W132D member connection revocation boundary for stale roster restored at half-TTL grace on fetch failure: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:senderpolicy-stale-grace-half-ttl', "boundary:closed"), ('guard-broken:senderpolicy-stale-grace-half-ttl', "risk:boundary-broken")),
    'senderpolicy-stale-expired-not-restored': ('W132D member connection revocation boundary for expired stale roster is not restored: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:senderpolicy-stale-expired-not-restored', "boundary:closed"), ('guard-broken:senderpolicy-stale-expired-not-restored', "risk:boundary-broken")),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model82[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 139A model82 boundary",
    )
