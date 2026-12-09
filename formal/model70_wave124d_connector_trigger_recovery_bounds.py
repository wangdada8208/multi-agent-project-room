"""Model 70 — wave124d connector trigger and recovery boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave124d-connector-trigger-recovery-boundary'

CASE_ORDER = ('gmail-first-401-close-before-refresh', 'gmail-retry-401-close-before-fail', 'gmail-message-id-strict', 'gmail-network-uncertain-no-retry', 'trigger-error-body-closed-before-status', 'trigger-query-pagination-fails-closed', 'trigger-query-id-shape-bounded', 'trigger-history-record-id-bounded', 'trigger-poll-nonreentrant', 'trigger-failure-reason-closed', 'trigger-stale-history-clears-cursor', 'manual-secret-before-config', 'manual-config-failure-removes-secret', 'manual-config-copy-before-write', 'manual-remove-active-seat-closed', 'agent-test-error-scrubs-secrets', 'unpair-request-timeout-no-redirect-close', 'unpair-unconfirmed-fails-closed', 'remove-seat-uncertain-report-before-delete', 'remove-seat-forgets-progress-and-sandbox')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'gmail-first-401-close-before-refresh': ('the first Gmail unauthorized response body closes before token refresh', ('guard:gmail-first-401-close-before-refresh', 'boundary:closed'), ('guard-broken:gmail-first-401-close-before-refresh', 'risk:oauth-refresh-resource-leak')),
    'gmail-retry-401-close-before-fail': ('the retried Gmail unauthorized response body closes before auth failure', ('guard:gmail-retry-401-close-before-fail', 'boundary:closed'), ('guard-broken:gmail-retry-401-close-before-fail', 'risk:retried-response-resource-leak')),
    'gmail-message-id-strict': ('a sent Gmail receipt accepts only a bounded printable ASCII message id', ('guard:gmail-message-id-strict', 'boundary:closed'), ('guard-broken:gmail-message-id-strict', 'risk:malformed-receipt-id-trusted')),
    'gmail-network-uncertain-no-retry': ('network failure maps to uncertain timeout or network_error rather than silent retry', ('guard:gmail-network-uncertain-no-retry', 'boundary:closed'), ('guard-broken:gmail-network-uncertain-no-retry', 'risk:unsafe-automatic-send-retry')),
    'trigger-error-body-closed-before-status': ('failed Gmail trigger responses close their bodies before status classification', ('guard:trigger-error-body-closed-before-status', 'boundary:closed'), ('guard-broken:trigger-error-body-closed-before-status', 'risk:trigger-response-resource-leak')),
    'trigger-query-pagination-fails-closed': ('query pagination truncation fails closed instead of silently filtering incompletely', ('guard:trigger-query-pagination-fails-closed', 'boundary:closed'), ('guard-broken:trigger-query-pagination-fails-closed', 'risk:silent-query-filter-truncation')),
    'trigger-query-id-shape-bounded': ('query-filtered Gmail identifiers must be nonempty strings bounded to 128 bytes of id text', ('guard:trigger-query-id-shape-bounded', 'boundary:closed'), ('guard-broken:trigger-query-id-shape-bounded', 'risk:oversized-trigger-id-admitted')),
    'trigger-history-record-id-bounded': ('Gmail history cursor record ids must be nonempty and bounded', ('guard:trigger-history-record-id-bounded', 'boundary:closed'), ('guard-broken:trigger-history-record-id-bounded', 'risk:oversized-history-cursor-admitted')),
    'trigger-poll-nonreentrant': ('trigger polling returns immediately when the prior poll is still running', ('guard:trigger-poll-nonreentrant', 'boundary:closed'), ('guard-broken:trigger-poll-nonreentrant', 'risk:concurrent-trigger-poll-reentry')),
    'trigger-failure-reason-closed': ('trigger failure ledger reasons collapse into the closed history timeout network connector classes', ('guard:trigger-failure-reason-closed', 'boundary:closed'), ('guard-broken:trigger-failure-reason-closed', 'risk:secret-or-content-leaks-in-trigger-ledger')),
    'trigger-stale-history-clears-cursor': ('a stale Gmail history cursor is cleared before the messages.list fallback path', ('guard:trigger-stale-history-clears-cursor', 'boundary:closed'), ('guard-broken:trigger-stale-history-clears-cursor', 'risk:stale-cursor-replayed')),
    'manual-secret-before-config': ('manual agent secret material is written before metadata enters helper configuration', ('guard:manual-secret-before-config', 'boundary:closed'), ('guard-broken:manual-secret-before-config', 'risk:metadata-without-secret-or-reverse-leak')),
    'manual-config-failure-removes-secret': ('failed manual agent configuration removes the newly written secret before rethrowing', ('guard:manual-config-failure-removes-secret', 'boundary:closed'), ('guard-broken:manual-config-failure-removes-secret', 'risk:orphan-manual-agent-secret')),
    'manual-config-copy-before-write': ('manual agent configuration writes a copied list instead of mutating the live config first', ('guard:manual-config-copy-before-write', 'boundary:closed'), ('guard-broken:manual-config-copy-before-write', 'risk:partial-manual-agent-config-visibility')),
    'manual-remove-active-seat-closed': ('manual agent removal fails closed while any seat still uses that agent', ('guard:manual-remove-active-seat-closed', 'boundary:closed'), ('guard-broken:manual-remove-active-seat-closed', 'risk:agent-secret-removed-under-active-seat')),
    'agent-test-error-scrubs-secrets': ('manual agent probe errors scrub configured secrets before bounded display', ('guard:agent-test-error-scrubs-secrets', 'boundary:closed'), ('guard-broken:agent-test-error-scrubs-secrets', 'risk:manual-agent-secret-leaks-in-test-result')),
    'unpair-request-timeout-no-redirect-close': ('helper unpair uses a bounded nonredirect DELETE and closes its response body', ('guard:unpair-request-timeout-no-redirect-close', 'boundary:closed'), ('guard-broken:unpair-request-timeout-no-redirect-close', 'risk:unpair-redirect-or-resource-leak')),
    'unpair-unconfirmed-fails-closed': ('any unconfirmed or failed unpair attempt raises the closed unconfirmed error', ('guard:unpair-unconfirmed-fails-closed', 'boundary:closed'), ('guard-broken:unpair-unconfirmed-fails-closed', 'risk:local-pairing-retired-before-hub-confirm')),
    'remove-seat-uncertain-report-before-delete': ('uncertain external actions are written to a review report before seat state deletion', ('guard:remove-seat-uncertain-report-before-delete', 'boundary:closed'), ('guard-broken:remove-seat-uncertain-report-before-delete', 'risk:uncertain-external-action-lost')),
    'remove-seat-forgets-progress-and-sandbox': ('seat removal forgets reporters progress supervisor state and the sandbox after record removal', ('guard:remove-seat-forgets-progress-and-sandbox', 'boundary:closed'), ('guard-broken:remove-seat-forgets-progress-and-sandbox', 'risk:deleted-seat-state-or-sandbox-survives')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model70[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 127A production boundary",
    )
