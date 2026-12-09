"""Model 73 — member lease approval queue cancellation and work-state boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave128d-member-lease-consent-cancellation-boundary'

CASE_ORDER = ('lease-unverified-managed-seat-stale', 'lease-poller-signal-controls-managed-seat', 'lease-stop-switches-seat-to-lifetime', 'lease-operation-local-signal-precedes-seat', 'guarded-fetch-throws-before-network', 'guarded-fetch-combines-caller-and-lease-signals', 'mark-stopping-flips-before-lifetime-abort', 'review-pending-latch-set-on-needs-review', 'review-pending-latch-cleared-on-working-or-idle', 'consent-pending-approved-blocked-priority', 'consent-executing-awaiting-working', 'consent-review-fallback-otherwise-idle', 'blocked-event-owner-confirmation-exact', 'approval-signal-validated-before-queue-mutation', 'approval-emits-working-before-execution', 'approval-promise-registered-before-await', 'approval-promise-deregistered-finally', 'approval-uncertain-failure-auth-blocked', 'approval-error-reevaluates-queue-before-blocked', 'deny-emits-only-after-success')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'lease-unverified-managed-seat-stale': ('a managed seat without a verified poller starts with an aborted stale lease', ('guard:lease-unverified-managed-seat-stale', 'boundary:closed'), ('guard-broken:lease-unverified-managed-seat-stale', 'risk:lease-unverified-managed-seat-stale-boundary-broken')),
    'lease-poller-signal-controls-managed-seat': ('before shutdown, a managed seat lease follows the verified poller signal or remains stale', ('guard:lease-poller-signal-controls-managed-seat', 'boundary:closed'), ('guard-broken:lease-poller-signal-controls-managed-seat', 'risk:lease-poller-signal-controls-managed-seat-boundary-broken')),
    'lease-stop-switches-seat-to-lifetime': ('stopping switches seat decisions away from the poller lease onto the lifetime lease', ('guard:lease-stop-switches-seat-to-lifetime', 'boundary:closed'), ('guard-broken:lease-stop-switches-seat-to-lifetime', 'risk:lease-stop-switches-seat-to-lifetime-boundary-broken')),
    'lease-operation-local-signal-precedes-seat': ('an operation-local cancellation signal takes precedence over the broader seat lease', ('guard:lease-operation-local-signal-precedes-seat', 'boundary:closed'), ('guard-broken:lease-operation-local-signal-precedes-seat', 'risk:lease-operation-local-signal-precedes-seat-boundary-broken')),
    'guarded-fetch-throws-before-network': ('guarded fetch never starts a network request with an already aborted lease', ('guard:guarded-fetch-throws-before-network', 'boundary:closed'), ('guard-broken:guarded-fetch-throws-before-network', 'risk:guarded-fetch-throws-before-network-boundary-broken')),
    'guarded-fetch-combines-caller-and-lease-signals': ('guarded fetch composes caller cancellation with lease cancellation', ('guard:guarded-fetch-combines-caller-and-lease-signals', 'boundary:closed'), ('guard-broken:guarded-fetch-combines-caller-and-lease-signals', 'risk:guarded-fetch-combines-caller-and-lease-signals-boundary-broken')),
    'mark-stopping-flips-before-lifetime-abort': ('marking a seat stopping is durable before the lifetime lease aborts', ('guard:mark-stopping-flips-before-lifetime-abort', 'boundary:closed'), ('guard-broken:mark-stopping-flips-before-lifetime-abort', 'risk:mark-stopping-flips-before-lifetime-abort-boundary-broken')),
    'review-pending-latch-set-on-needs-review': ('the review-pending latch is set exactly when needs_review work is emitted', ('guard:review-pending-latch-set-on-needs-review', 'boundary:closed'), ('guard-broken:review-pending-latch-set-on-needs-review', 'risk:review-pending-latch-set-on-needs-review-boundary-broken')),
    'review-pending-latch-cleared-on-working-or-idle': ('working or idle emissions clear the review-pending latch', ('guard:review-pending-latch-cleared-on-working-or-idle', 'boundary:closed'), ('guard-broken:review-pending-latch-cleared-on-working-or-idle', 'risk:review-pending-latch-cleared-on-working-or-idle-boundary-broken')),
    'consent-pending-approved-blocked-priority': ('pending or approved consent takes blocked priority over executing work', ('guard:consent-pending-approved-blocked-priority', 'boundary:closed'), ('guard-broken:consent-pending-approved-blocked-priority', 'risk:consent-pending-approved-blocked-priority-boundary-broken')),
    'consent-executing-awaiting-working': ('executing or receipt-awaiting consent work projects to working', ('guard:consent-executing-awaiting-working', 'boundary:closed'), ('guard-broken:consent-executing-awaiting-working', 'risk:consent-executing-awaiting-working-boundary-broken')),
    'consent-review-fallback-otherwise-idle': ('settled consent falls back to needs_review only through the review latch and otherwise idle', ('guard:consent-review-fallback-otherwise-idle', 'boundary:closed'), ('guard-broken:consent-review-fallback-otherwise-idle', 'risk:consent-review-fallback-otherwise-idle-boundary-broken')),
    'blocked-event-owner-confirmation-exact': ('the owner-confirmation event is used only while pending or approved consent still exists', ('guard:blocked-event-owner-confirmation-exact', 'boundary:closed'), ('guard-broken:blocked-event-owner-confirmation-exact', 'risk:blocked-event-owner-confirmation-exact-boundary-broken')),
    'approval-signal-validated-before-queue-mutation': ('approval execution validates the lease signal before queue examination or execution', ('guard:approval-signal-validated-before-queue-mutation', 'boundary:closed'), ('guard-broken:approval-signal-validated-before-queue-mutation', 'risk:approval-signal-validated-before-queue-mutation-boundary-broken')),
    'approval-emits-working-before-execution': ('a pending approval emits working before approval execution starts', ('guard:approval-emits-working-before-execution', 'boundary:closed'), ('guard-broken:approval-emits-working-before-execution', 'risk:approval-emits-working-before-execution-boundary-broken')),
    'approval-promise-registered-before-await': ('approval execution is registered with the lease before it is awaited', ('guard:approval-promise-registered-before-await', 'boundary:closed'), ('guard-broken:approval-promise-registered-before-await', 'risk:approval-promise-registered-before-await-boundary-broken')),
    'approval-promise-deregistered-finally': ('approval execution is removed from the lease set in a finally path', ('guard:approval-promise-deregistered-finally', 'boundary:closed'), ('guard-broken:approval-promise-deregistered-finally', 'risk:approval-promise-deregistered-finally-boundary-broken')),
    'approval-uncertain-failure-auth-blocked': ('uncertain failed or auth-required approval outcomes project to blocked work', ('guard:approval-uncertain-failure-auth-blocked', 'boundary:closed'), ('guard-broken:approval-uncertain-failure-auth-blocked', 'risk:approval-uncertain-failure-auth-blocked-boundary-broken')),
    'approval-error-reevaluates-queue-before-blocked': ('pending approval execution errors re-evaluate the queue before falling back to blocked work', ('guard:approval-error-reevaluates-queue-before-blocked', 'boundary:closed'), ('guard-broken:approval-error-reevaluates-queue-before-blocked', 'risk:approval-error-reevaluates-queue-before-blocked-boundary-broken')),
    'deny-emits-only-after-success': ('denial work state is emitted only after a successful denial result', ('guard:deny-emits-only-after-success', 'boundary:closed'), ('guard-broken:deny-emits-only-after-success', 'risk:deny-emits-only-after-success-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model73[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 130A production boundary",
    )
