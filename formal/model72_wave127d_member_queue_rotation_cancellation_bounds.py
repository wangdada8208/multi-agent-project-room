"""Model 72 — member receipt queue seat rotation and network cancellation boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave127d-member-queue-rotation-cancellation-boundary'

CASE_ORDER = ('receipt-flight-weakmap-per-queue', 'receipt-flight-shared-per-request', 'receipt-flight-cleanup-same-promise', 'consent-operations-serialized-per-queue', 'resend-count-persisted-schema-bounded', 'resend-count-increments-after-failure', 'receipt-retry-timestamped-on-count', 'resend-cap-fail-closed', 'revoked-requester-blocks-resend-before-network', 'uncertain-patch-excludes-status', 'create-seat-entry-serialized', 'seat-rekey-stops-current-before-save', 'rekey-save-failure-preserves-hub-seat', 'rekey-durable-before-stale-cleanup', 'stale-copy-stopped-before-remove', 'rekey-preserves-response-port-created', 'response-mode-change-save-before-restart', 'hub-request-redirects-error', 'hub-timeout-and-lifetime-combined', 'hub-stream-error-cancels-and-releases')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'receipt-flight-weakmap-per-queue': ('receipt resend flights are isolated per consent queue instance', ('guard:receipt-flight-weakmap-per-queue', 'boundary:closed'), ('guard-broken:receipt-flight-weakmap-per-queue', 'risk:receipt-flight-weakmap-per-queue-boundary-broken')),
    'receipt-flight-shared-per-request': ('concurrent resend calls share one in-flight network send per request', ('guard:receipt-flight-shared-per-request', 'boundary:closed'), ('guard-broken:receipt-flight-shared-per-request', 'risk:receipt-flight-shared-per-request-boundary-broken')),
    'receipt-flight-cleanup-same-promise': ('receipt flight cleanup removes only the promise that created it', ('guard:receipt-flight-cleanup-same-promise', 'boundary:closed'), ('guard-broken:receipt-flight-cleanup-same-promise', 'risk:receipt-flight-cleanup-same-promise-boundary-broken')),
    'consent-operations-serialized-per-queue': ('consent queue mutations are serialized through one per-file promise chain', ('guard:consent-operations-serialized-per-queue', 'boundary:closed'), ('guard-broken:consent-operations-serialized-per-queue', 'risk:consent-operations-serialized-per-queue-boundary-broken')),
    'resend-count-persisted-schema-bounded': ('persisted resend counts must be integers from zero through the resend cap', ('guard:resend-count-persisted-schema-bounded', 'boundary:closed'), ('guard-broken:resend-count-persisted-schema-bounded', 'risk:resend-count-persisted-schema-bounded-boundary-broken')),
    'resend-count-increments-after-failure': ('failed receipt resends increment only the bounded retry counter', ('guard:resend-count-increments-after-failure', 'boundary:closed'), ('guard-broken:resend-count-increments-after-failure', 'risk:resend-count-increments-after-failure-boundary-broken')),
    'receipt-retry-timestamped-on-count': ('positive resend-count patches stamp the next backoff input', ('guard:receipt-retry-timestamped-on-count', 'boundary:closed'), ('guard-broken:receipt-retry-timestamped-on-count', 'risk:receipt-retry-timestamped-on-count-boundary-broken')),
    'resend-cap-fail-closed': ('receipt resend stops at the configured cap instead of looping forever', ('guard:resend-cap-fail-closed', 'boundary:closed'), ('guard-broken:resend-cap-fail-closed', 'risk:resend-cap-fail-closed-boundary-broken')),
    'revoked-requester-blocks-resend-before-network': ('a revoked requester blocks receipt resend before any network send', ('guard:revoked-requester-blocks-resend-before-network', 'boundary:closed'), ('guard-broken:revoked-requester-blocks-resend-before-network', 'risk:revoked-requester-blocks-resend-before-network-boundary-broken')),
    'uncertain-patch-excludes-status': ('the uncertain receipt patch endpoint can alter receipt fields but never status', ('guard:uncertain-patch-excludes-status', 'boundary:closed'), ('guard-broken:uncertain-patch-excludes-status', 'risk:uncertain-patch-excludes-status-boundary-broken')),
    'create-seat-entry-serialized': ('seat creation enters through the serialized lifecycle lock', ('guard:create-seat-entry-serialized', 'boundary:closed'), ('guard-broken:create-seat-entry-serialized', 'risk:create-seat-entry-serialized-boundary-broken')),
    'seat-rekey-stops-current-before-save': ('same-seat rekeying stops the old process before replacing durable keys', ('guard:seat-rekey-stops-current-before-save', 'boundary:closed'), ('guard-broken:seat-rekey-stops-current-before-save', 'risk:seat-rekey-stops-current-before-save-boundary-broken')),
    'rekey-save-failure-preserves-hub-seat': ('durable-key save failure does not compensate-delete an existing Hub seat', ('guard:rekey-save-failure-preserves-hub-seat', 'boundary:closed'), ('guard-broken:rekey-save-failure-preserves-hub-seat', 'risk:rekey-save-failure-preserves-hub-seat-boundary-broken')),
    'rekey-durable-before-stale-cleanup': ('new seat keys are durable before stale duplicate copies are cleaned', ('guard:rekey-durable-before-stale-cleanup', 'boundary:closed'), ('guard-broken:rekey-durable-before-stale-cleanup', 'risk:rekey-durable-before-stale-cleanup-boundary-broken')),
    'stale-copy-stopped-before-remove': ('stale seat copies are stopped before their records are removed', ('guard:stale-copy-stopped-before-remove', 'boundary:closed'), ('guard-broken:stale-copy-stopped-before-remove', 'risk:stale-copy-stopped-before-remove-boundary-broken')),
    'rekey-preserves-response-port-created': ('same-seat rekeying preserves response mode console port and creation time', ('guard:rekey-preserves-response-port-created', 'boundary:closed'), ('guard-broken:rekey-preserves-response-port-created', 'risk:rekey-preserves-response-port-created-boundary-broken')),
    'response-mode-change-save-before-restart': ('response mode is persisted before a running seat is restarted', ('guard:response-mode-change-save-before-restart', 'boundary:closed'), ('guard-broken:response-mode-change-save-before-restart', 'risk:response-mode-change-save-before-restart-boundary-broken')),
    'hub-request-redirects-error': ('member Hub requests fail instead of following redirects', ('guard:hub-request-redirects-error', 'boundary:closed'), ('guard-broken:hub-request-redirects-error', 'risk:hub-request-redirects-error-boundary-broken')),
    'hub-timeout-and-lifetime-combined': ('member Hub requests combine caller lifetime and bounded timeout signals', ('guard:hub-timeout-and-lifetime-combined', 'boundary:closed'), ('guard-broken:hub-timeout-and-lifetime-combined', 'risk:hub-timeout-and-lifetime-combined-boundary-broken')),
    'hub-stream-error-cancels-and-releases': ('bounded Hub JSON reads cancel the stream on error and always release the reader', ('guard:hub-stream-error-cancels-and-releases', 'boundary:closed'), ('guard-broken:hub-stream-error-cancels-and-releases', 'risk:hub-stream-error-cancels-and-releases-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model72[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 129A production boundary",
    )
