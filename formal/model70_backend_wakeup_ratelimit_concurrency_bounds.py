"""Model 70 — backend wakeup fanout and rate-limit concurrency boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'backend-wakeup-ratelimit-concurrency-boundary'

CASE_ORDER = ('wakeup-hint-closed-shape', 'sync-wakeup-requires-transaction', 'async-wakeup-rejects-autocommit', 'wakeup-payload-canonical-minimal', 'wakeup-start-idempotent-under-lock', 'wakeup-stop-cancels-clears-callbacks', 'wakeup-callback-timeout-isolated', 'wakeup-callbacks-serialized', 'wakeup-notification-strict-shape', 'wakeup-full-queue-requests-reconcile', 'wakeup-dispatch-failure-requests-reconcile', 'wakeup-listener-idle-private-connection', 'sse-subscription-single-slot-coalesced', 'sse-subscribe-starts-once-under-lock', 'sse-last-unsubscribe-stops-bus', 'sse-room-hint-exact-targets', 'ratelimit-account-key-normalized', 'ratelimit-member-unique-under-same-timestamp', 'ratelimit-release-exact-member-cleanup', 'ratelimit-dirty-drop-version-matched')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'wakeup-hint-closed-shape': ('wakeup hints admit only the closed kind set and bounded ASCII identifier grammar', ('guard:wakeup-hint-closed-shape', 'boundary:closed'), ('guard-broken:wakeup-hint-closed-shape', 'risk:wakeup-metadata-injection')),
    'sync-wakeup-requires-transaction': ('synchronous wakeup emission rejects calls outside a non-autocommit transaction', ('guard:sync-wakeup-requires-transaction', 'boundary:closed'), ('guard-broken:sync-wakeup-requires-transaction', 'risk:notification-before-commit')),
    'async-wakeup-rejects-autocommit': ('async wakeup emission checks the real connection isolation rather than only the virtual transaction flag', ('guard:async-wakeup-rejects-autocommit', 'boundary:closed'), ('guard-broken:async-wakeup-rejects-autocommit', 'risk:autocommit-wakeup-before-durable-write')),
    'wakeup-payload-canonical-minimal': ('wakeup payloads are compact versioned JSON containing only kind and id', ('guard:wakeup-payload-canonical-minimal', 'boundary:closed'), ('guard-broken:wakeup-payload-canonical-minimal', 'risk:secret-or-sql-in-wakeup-payload')),
    'wakeup-start-idempotent-under-lock': ('wakeup startup is serialized and an already running instance returns without duplicate tasks', ('guard:wakeup-start-idempotent-under-lock', 'boundary:closed'), ('guard-broken:wakeup-start-idempotent-under-lock', 'risk:duplicate-listener-tasks')),
    'wakeup-stop-cancels-clears-callbacks': ('wakeup shutdown cancels tasks clears pending queue state and drops callbacks', ('guard:wakeup-stop-cancels-clears-callbacks', 'boundary:closed'), ('guard-broken:wakeup-stop-cancels-clears-callbacks', 'risk:stale-wakeup-after-shutdown')),
    'wakeup-callback-timeout-isolated': ('callback exceptions self cancellation and timeout are isolated from wakeup infrastructure', ('guard:wakeup-callback-timeout-isolated', 'boundary:closed'), ('guard-broken:wakeup-callback-timeout-isolated', 'risk:one-callback-kills-wakeup-loop')),
    'wakeup-callbacks-serialized': ('reconcile and hint dispatch callbacks share the same async callback lock', ('guard:wakeup-callbacks-serialized', 'boundary:closed'), ('guard-broken:wakeup-callbacks-serialized', 'risk:concurrent-wakeup-callbacks')),
    'wakeup-notification-strict-shape': ('listener notifications require the live connection exact channel bounded payload exact keys and valid hint', ('guard:wakeup-notification-strict-shape', 'boundary:closed'), ('guard-broken:wakeup-notification-strict-shape', 'risk:forged-or-oversized-wakeup-payload')),
    'wakeup-full-queue-requests-reconcile': ('a full wakeup queue coalesces into database reconciliation instead of pretending delivery', ('guard:wakeup-full-queue-requests-reconcile', 'boundary:closed'), ('guard-broken:wakeup-full-queue-requests-reconcile', 'risk:lost-wakeup-never-reconciled')),
    'wakeup-dispatch-failure-requests-reconcile': ('a failed hint dispatch requests database reconciliation after queue removal', ('guard:wakeup-dispatch-failure-requests-reconcile', 'boundary:closed'), ('guard-broken:wakeup-dispatch-failure-requests-reconcile', 'risk:failed-callback-drops-hint-forever')),
    'wakeup-listener-idle-private-connection': ('the PG listener rejects a connection already inside a transaction before LISTEN starts', ('guard:wakeup-listener-idle-private-connection', 'boundary:closed'), ('guard-broken:wakeup-listener-idle-private-connection', 'risk:business-transaction-used-as-listener')),
    'sse-subscription-single-slot-coalesced': ('each A2A SSE subscription coalesces repeated wakeups into one bounded queue slot', ('guard:sse-subscription-single-slot-coalesced', 'boundary:closed'), ('guard-broken:sse-subscription-single-slot-coalesced', 'risk:wakeup-memory-or-task-amplification')),
    'sse-subscribe-starts-once-under-lock': ('the first subscriber starts the shared wakeup bus exactly once under the subscriber lock', ('guard:sse-subscribe-starts-once-under-lock', 'boundary:closed'), ('guard-broken:sse-subscribe-starts-once-under-lock', 'risk:duplicate-sse-wakeup-bus-start')),
    'sse-last-unsubscribe-stops-bus': ('removing the final subscriber stops the shared wakeup bus', ('guard:sse-last-unsubscribe-stops-bus', 'boundary:closed'), ('guard-broken:sse-last-unsubscribe-stops-bus', 'risk:sse-listener-leaks-after-last-unsubscribe')),
    'sse-room-hint-exact-targets': ('A2A wakeup fanout handles only room hints and notifies exactly that room subscriber set', ('guard:sse-room-hint-exact-targets', 'boundary:closed'), ('guard-broken:sse-room-hint-exact-targets', 'risk:cross-room-sse-wakeup')),
    'ratelimit-account-key-normalized': ('account rate-limit keys strip and casefold the identifier before bucketing', ('guard:ratelimit-account-key-normalized', 'boundary:closed'), ('guard-broken:ratelimit-account-key-normalized', 'risk:case-or-space-rate-limit-bypass')),
    'ratelimit-member-unique-under-same-timestamp': ('fallback reservations combine wall time monotonic nanoseconds and random entropy so identical timestamps cannot overwrite each other', ('guard:ratelimit-member-unique-under-same-timestamp', 'boundary:closed'), ('guard-broken:ratelimit-member-unique-under-same-timestamp', 'risk:same-timestamp-rate-limit-undercount')),
    'ratelimit-release-exact-member-cleanup': ('fallback release removes one exact reservation and deletes empty per-key state', ('guard:ratelimit-release-exact-member-cleanup', 'boundary:closed'), ('guard-broken:ratelimit-release-exact-member-cleanup', 'risk:reservation-release-removes-wrong-attempt')),
    'ratelimit-dirty-drop-version-matched': ('fallback dirty markers are dropped only when their version still matches the synchronized writeback', ('guard:ratelimit-dirty-drop-version-matched', 'boundary:closed'), ('guard-broken:ratelimit-dirty-drop-version-matched', 'risk:stale-writeback-unblocks-newer-local-attempts')),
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
