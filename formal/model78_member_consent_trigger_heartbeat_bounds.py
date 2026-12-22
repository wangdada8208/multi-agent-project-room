"""Model 78 — member consent trigger and heartbeat lifecycle boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave135a-member-consent-trigger-heartbeat-boundary"

CASE_ORDER = (
    "expire-approved-transition-before-notification",
    "approved-expiry-send-failure-still-ledgers-expired",
    "expire-item-errors-isolated",
    "expiry-count-terminal-state-only",
    "expiry-failures-fixed-aggregate-log",
    "resend-flight-weakmap-deduped",
    "resend-requires-durable-outbox-terminal-class",
    "uncertain-delivery-clears-outbox-not-state",
    "crash-recovery-binds-original-params-hash",
    "refreshed-outbox-persisted-before-send",
    "trigger-failure-backoff-capped",
    "trigger-failure-ledger-closed-classes",
    "trigger-failure-defers-next-poll-only",
    "stale-history-cursor-cleared",
    "first-poll-baseline-seeds-bounded-and-returns",
    "rate-limit-withholds-cursor",
    "queue-full-inactive-withholds-cursor",
    "heartbeat-duplicate-window-clock-rollback-closed",
    "heartbeat-retry-latest-no-pending-only",
    "heartbeat-lowercase-hex64-capability-secret",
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
    "expire-approved-transition-before-notification": ("approved consent expiry first transitions durable state to expired and only then sends any denial notification", ("guard:expire-approved-transition-before-notification", "boundary:closed"), ("guard-broken:expire-approved-transition-before-notification", "risk:expire-approved-transition-before-notification-boundary-broken")),
    "approved-expiry-send-failure-still-ledgers-expired": ("an approved consent expiry records send failure and still appends the terminal consent_expired ledger entry", ("guard:approved-expiry-send-failure-still-ledgers-expired", "boundary:closed"), ("guard-broken:approved-expiry-send-failure-still-ledgers-expired", "risk:approved-expiry-send-failure-still-ledgers-expired-boundary-broken")),
    "expire-item-errors-isolated": ("one expired consent item failure is caught and counted without aborting the rest of the expiry sweep", ("guard:expire-item-errors-isolated", "boundary:closed"), ("guard-broken:expire-item-errors-isolated", "risk:expire-item-errors-isolated-boundary-broken")),
    "expiry-count-terminal-state-only": ("expiry sweep counts an item only when the queue state observed after the attempt is exactly expired", ("guard:expiry-count-terminal-state-only", "boundary:closed"), ("guard-broken:expiry-count-terminal-state-only", "risk:expiry-count-terminal-state-only-boundary-broken")),
    "expiry-failures-fixed-aggregate-log": ("expiry item failures emit only the fixed aggregate consent_expiry_item_failed diagnostic", ("guard:expiry-failures-fixed-aggregate-log", "boundary:closed"), ("guard-broken:expiry-failures-fixed-aggregate-log", "risk:expiry-failures-fixed-aggregate-log-boundary-broken")),
    "resend-flight-weakmap-deduped": ("receipt resend flights are keyed by queue object in a WeakMap and an existing same-request flight is reused", ("guard:resend-flight-weakmap-deduped", "boundary:closed"), ("guard-broken:resend-flight-weakmap-deduped", "risk:resend-flight-weakmap-deduped-boundary-broken")),
    "resend-requires-durable-outbox-terminal-class": ("receipt resend fails closed unless the item has a string outbox in awaiting_receipt or uncertain state", ("guard:resend-requires-durable-outbox-terminal-class", "boundary:closed"), ("guard-broken:resend-requires-durable-outbox-terminal-class", "risk:resend-requires-durable-outbox-terminal-class-boundary-broken")),
    "uncertain-delivery-clears-outbox-not-state": ("successful uncertain receipt delivery clears only outbox fields and never transitions the uncertain terminal state", ("guard:uncertain-delivery-clears-outbox-not-state", "boundary:closed"), ("guard-broken:uncertain-delivery-clears-outbox-not-state", "risk:uncertain-delivery-clears-outbox-not-state-boundary-broken")),
    "crash-recovery-binds-original-params-hash": ("crash recovery receipts bind the original approval params_hash rather than trusting mutable queue params", ("guard:crash-recovery-binds-original-params-hash", "boundary:closed"), ("guard-broken:crash-recovery-binds-original-params-hash", "risk:crash-recovery-binds-original-params-hash-boundary-broken")),
    "refreshed-outbox-persisted-before-send": ("refreshed receipt grants are persisted to the queue before the resend path may transmit them", ("guard:refreshed-outbox-persisted-before-send", "boundary:closed"), ("guard-broken:refreshed-outbox-persisted-before-send", "risk:refreshed-outbox-persisted-before-send-boundary-broken")),
    "trigger-failure-backoff-capped": ("trigger failure backoff doubles with an exponent capped at six and a maximum delay of MAX_BACKOFF_MS", ("guard:trigger-failure-backoff-capped", "boundary:closed"), ("guard-broken:trigger-failure-backoff-capped", "risk:trigger-failure-backoff-capped-boundary-broken")),
    "trigger-failure-ledger-closed-classes": ("trigger failure ledgers collapse errors to history_stale timeout network_error or connector_error without raw error text", ("guard:trigger-failure-ledger-closed-classes", "boundary:closed"), ("guard-broken:trigger-failure-ledger-closed-classes", "risk:trigger-failure-ledger-closed-classes-boundary-broken")),
    "trigger-failure-defers-next-poll-only": ("trigger failure state update writes consecutive_failures and next_poll_at without marking a successful poll timestamp", ("guard:trigger-failure-defers-next-poll-only", "boundary:closed"), ("guard-broken:trigger-failure-defers-next-poll-only", "risk:trigger-failure-defers-next-poll-only-boundary-broken")),
    "stale-history-cursor-cleared": ("a stale Gmail history cursor is cleared after ledgering so the next poll falls back to baseline listing", ("guard:stale-history-cursor-cleared", "boundary:closed"), ("guard-broken:stale-history-cursor-cleared", "risk:stale-history-cursor-cleared-boundary-broken")),
    "first-poll-baseline-seeds-bounded-and-returns": ("a never-polled trigger without a cursor seeds current message ids into the bounded seen set stores cursor timing and returns before enqueueing", ("guard:first-poll-baseline-seeds-bounded-and-returns", "boundary:closed"), ("guard-broken:first-poll-baseline-seeds-bounded-and-returns", "risk:first-poll-baseline-seeds-bounded-and-returns-boundary-broken")),
    "rate-limit-withholds-cursor": ("when the hourly trigger budget is exhausted polling stops marks cursorWithheld and leaves events unseen for the next window", ("guard:rate-limit-withholds-cursor", "boundary:closed"), ("guard-broken:rate-limit-withholds-cursor", "risk:rate-limit-withholds-cursor-boundary-broken")),
    "queue-full-inactive-withholds-cursor": ("approval queue full and trigger inactive outcomes both stop processing with cursorWithheld set", ("guard:queue-full-inactive-withholds-cursor", "boundary:closed"), ("guard-broken:queue-full-inactive-withholds-cursor", "risk:queue-full-inactive-withholds-cursor-boundary-broken")),
    "heartbeat-duplicate-window-clock-rollback-closed": ("same-fingerprint heartbeat suppression uses the upper same-phase bound even when the monotonic clock sample appears to move backward", ("guard:heartbeat-duplicate-window-clock-rollback-closed", "boundary:closed"), ("guard-broken:heartbeat-duplicate-window-clock-rollback-closed", "risk:heartbeat-duplicate-window-clock-rollback-closed-boundary-broken")),
    "heartbeat-retry-latest-no-pending-only": ("retryable heartbeat posts schedule another attempt only when the entry is running the sequence is still latest and no newer pending report exists", ("guard:heartbeat-retry-latest-no-pending-only", "boundary:closed"), ("guard-broken:heartbeat-retry-latest-no-pending-only", "risk:heartbeat-retry-latest-no-pending-only-boundary-broken")),
    "heartbeat-lowercase-hex64-capability-secret": ("heartbeat secret detection treats lowercase or mixed hexadecimal sixty-four character strings as capability tokens before requiring character diversity", ("guard:heartbeat-lowercase-hex64-capability-secret", "boundary:closed"), ("guard-broken:heartbeat-lowercase-hex64-capability-secret", "risk:heartbeat-lowercase-hex64-capability-secret-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model78[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 135A consent trigger and heartbeat lifecycle boundary",
    )
