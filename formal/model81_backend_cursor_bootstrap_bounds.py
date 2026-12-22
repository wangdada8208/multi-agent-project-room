"""backend cursor/bootstrap boundary (Wave 138A model81).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 23dd62a (Wave 133D / Wave 127B / backlog B201-B234
remaining stable boundaries). Mutations remove exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave138a-cursor-bootstrap-boundary'

CASE_ORDER = (
    'cursor-bootstrap-token-default-page1',
    'cursor-bootstrap-token-decode-fail-reset',
    'cursor-bootstrap-list-limit-cap-1000',
    'cursor-bootstrap-token-status-fallback',
    'cursor-bootstrap-token-context-fallback',
    'cursor-bootstrap-has-more-probe-exact',
    'cursor-bootstrap-next-page-token-b64',
    'cursor-bootstrap-events-seq-limit-clamp',
    'cursor-bootstrap-tasks-stable-order',
    'cursor-bootstrap-room-tasks-stable-order',
    'cursor-bootstrap-expiry-batch-limit',
    'cursor-bootstrap-approval-status-validate',
    'cursor-bootstrap-bootstrap-encrypted-transport',
    'cursor-bootstrap-bootstrap-task-query-literal-empty',
    'cursor-bootstrap-bootstrap-query-redacted-response',
    'cursor-bootstrap-bootstrap-result-redacted-response',
    'cursor-bootstrap-search-retention-single-capture',
    'cursor-bootstrap-search-filter-uses-cutoff',
    'cursor-bootstrap-search-xmtp-zero-body',
    'cursor-bootstrap-search-pattern-escaped',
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
    'cursor-bootstrap-token-default-page1': ('W127B cursor boundary for list token default page one: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-token-default-page1', "boundary:closed"), ('guard-broken:cursor-bootstrap-token-default-page1', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-token-decode-fail-reset': ('W127B cursor boundary for list bad page token reset: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-token-decode-fail-reset', "boundary:closed"), ('guard-broken:cursor-bootstrap-token-decode-fail-reset', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-list-limit-cap-1000': ('W127B cursor boundary for list limit cap 1000: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-list-limit-cap-1000', "boundary:closed"), ('guard-broken:cursor-bootstrap-list-limit-cap-1000', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-token-status-fallback': ('W127B cursor boundary for list token status fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-token-status-fallback', "boundary:closed"), ('guard-broken:cursor-bootstrap-token-status-fallback', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-token-context-fallback': ('W127B cursor boundary for list token context fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-token-context-fallback', "boundary:closed"), ('guard-broken:cursor-bootstrap-token-context-fallback', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-has-more-probe-exact': ('W127B cursor boundary for list has_more exact probe: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-has-more-probe-exact', "boundary:closed"), ('guard-broken:cursor-bootstrap-has-more-probe-exact', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-next-page-token-b64': ('W127B cursor boundary for list next page token opaque cursor: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-next-page-token-b64', "boundary:closed"), ('guard-broken:cursor-bootstrap-next-page-token-b64', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-events-seq-limit-clamp': ('W127B cursor boundary for task events seq order limit clamp: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-events-seq-limit-clamp', "boundary:closed"), ('guard-broken:cursor-bootstrap-events-seq-limit-clamp', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-tasks-stable-order': ('W127B cursor boundary for list_tasks stable created/id desc order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-tasks-stable-order', "boundary:closed"), ('guard-broken:cursor-bootstrap-tasks-stable-order', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-room-tasks-stable-order': ('W127B cursor boundary for list_room_tasks stable order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-room-tasks-stable-order', "boundary:closed"), ('guard-broken:cursor-bootstrap-room-tasks-stable-order', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-expiry-batch-limit': ('W127B cursor boundary for expire_stale_tasks batch limit: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-expiry-batch-limit', "boundary:closed"), ('guard-broken:cursor-bootstrap-expiry-batch-limit', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-approval-status-validate': ('W127B cursor boundary for invalid approval-linked task status: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-approval-status-validate', "boundary:closed"), ('guard-broken:cursor-bootstrap-approval-status-validate', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-bootstrap-encrypted-transport': ('W127B bootstrap boundary for encrypted_transport xmtp detection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-bootstrap-encrypted-transport', "boundary:closed"), ('guard-broken:cursor-bootstrap-bootstrap-encrypted-transport', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-bootstrap-task-query-literal-empty': ('W127B bootstrap redaction boundary for XMTP task query literal empty: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-bootstrap-task-query-literal-empty', "boundary:closed"), ('guard-broken:cursor-bootstrap-bootstrap-task-query-literal-empty', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-bootstrap-query-redacted-response': ('W127B bootstrap redaction boundary for XMTP query redacted in response: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-bootstrap-query-redacted-response', "boundary:closed"), ('guard-broken:cursor-bootstrap-bootstrap-query-redacted-response', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-bootstrap-result-redacted-response': ('W127B bootstrap redaction boundary for XMTP result redacted in response: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-bootstrap-result-redacted-response', "boundary:closed"), ('guard-broken:cursor-bootstrap-bootstrap-result-redacted-response', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-search-retention-single-capture': ('W127B search boundary for single retention cutoff capture: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-search-retention-single-capture', "boundary:closed"), ('guard-broken:cursor-bootstrap-search-retention-single-capture', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-search-filter-uses-cutoff': ('W127B search boundary for filter uses single cutoff: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-search-filter-uses-cutoff', "boundary:closed"), ('guard-broken:cursor-bootstrap-search-filter-uses-cutoff', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-search-xmtp-zero-body': ('W127B search boundary for XMTP room zero body results: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-search-xmtp-zero-body', "boundary:closed"), ('guard-broken:cursor-bootstrap-search-xmtp-zero-body', "risk:cursor-bootstrap-boundary-broken")),
    'cursor-bootstrap-search-pattern-escaped': ('W127B search boundary for LIKE pattern from escaped query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cursor-bootstrap-search-pattern-escaped', "boundary:closed"), ('guard-broken:cursor-bootstrap-search-pattern-escaped', "risk:cursor-bootstrap-boundary-broken"))
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model81[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 138A cursor-bootstrap boundary",
    )
