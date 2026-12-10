"""Model 75 — frontend websocket reconciliation and merged activity privacy boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-websocket-activity-reconciliation-boundary'

CASE_ORDER = (
    'ws-ticket-post-before-connect',
    'ws-ticket-percent-encoded',
    'reconnect-backoff-capped-ten-seconds',
    'catchup-skipped-for-xmtp',
    'catchup-starts-zero-page-capped',
    'catchup-room-filter-and-id-dedup',
    'catchup-no-progress-stop-safe-cursor',
    'connect-generation-stale-gate',
    'auth-close-4001-no-reconnect-loop',
    'socket-payload-object-shape-required',
    'hub-message-added-only-nonxmtp-same-room',
    'hydrated-task-id-room-exact-before-upsert',
    'task-progress-schema-and-room-gate',
    'cleanup-disposes-timer-and-socket',
    'activity-query-drops-blank-and-encodes',
    'hub-activity-roomid-encoded',
    'local-activity-owner-header-nostore-timeout',
    'local-activity-error-unavailable-not-throw',
    'local-entries-app-filter-before-merge',
    'any-local-integrity-failure-red',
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
    'ws-ticket-post-before-connect': ('websocket setup obtains a ticket with a POST before opening the room socket', ('guard:ws-ticket-post-before-connect', 'boundary:closed'), ('guard-broken:ws-ticket-post-before-connect', 'risk:ws-ticket-post-before-connect-boundary-broken')),
    'ws-ticket-percent-encoded': ('websocket tickets are percent-encoded before entering the room socket URL', ('guard:ws-ticket-percent-encoded', 'boundary:closed'), ('guard-broken:ws-ticket-percent-encoded', 'risk:ws-ticket-percent-encoded-boundary-broken')),
    'reconnect-backoff-capped-ten-seconds': ('websocket reconnection backoff is exponential but capped at ten seconds', ('guard:reconnect-backoff-capped-ten-seconds', 'boundary:closed'), ('guard-broken:reconnect-backoff-capped-ten-seconds', 'risk:reconnect-backoff-capped-ten-seconds-boundary-broken')),
    'catchup-skipped-for-xmtp': ('XMTP rooms never replay Hub plaintext during websocket catch-up', ('guard:catchup-skipped-for-xmtp', 'boundary:closed'), ('guard-broken:catchup-skipped-for-xmtp', 'risk:catchup-skipped-for-xmtp-boundary-broken')),
    'catchup-starts-zero-page-capped': ('websocket catch-up starts at sequence zero and never exceeds one hundred pages', ('guard:catchup-starts-zero-page-capped', 'boundary:closed'), ('guard-broken:catchup-starts-zero-page-capped', 'risk:catchup-starts-zero-page-capped-boundary-broken')),
    'catchup-room-filter-and-id-dedup': ('websocket catch-up drops cross-room rows and deduplicates message ids', ('guard:catchup-room-filter-and-id-dedup', 'boundary:closed'), ('guard-broken:catchup-room-filter-and-id-dedup', 'risk:catchup-room-filter-and-id-dedup-boundary-broken')),
    'catchup-no-progress-stop-safe-cursor': ('websocket catch-up stops on legacy no-progress pages and advances only to a larger safe integer cursor', ('guard:catchup-no-progress-stop-safe-cursor', 'boundary:closed'), ('guard-broken:catchup-no-progress-stop-safe-cursor', 'risk:catchup-no-progress-stop-safe-cursor-boundary-broken')),
    'connect-generation-stale-gate': ('websocket ticket continuation is dropped when disposed or superseded by a newer connection generation', ('guard:connect-generation-stale-gate', 'boundary:closed'), ('guard-broken:connect-generation-stale-gate', 'risk:connect-generation-stale-gate-boundary-broken')),
    'auth-close-4001-no-reconnect-loop': ('websocket authentication close code 4001 returns before reconnect scheduling', ('guard:auth-close-4001-no-reconnect-loop', 'boundary:closed'), ('guard-broken:auth-close-4001-no-reconnect-loop', 'risk:auth-close-4001-no-reconnect-loop-boundary-broken')),
    'socket-payload-object-shape-required': ('websocket events must be non-array objects before any payload handling', ('guard:socket-payload-object-shape-required', 'boundary:closed'), ('guard-broken:socket-payload-object-shape-required', 'risk:socket-payload-object-shape-required-boundary-broken')),
    'hub-message-added-only-nonxmtp-same-room': ('Hub websocket plaintext messages are added only for non-XMTP transport and the exact room', ('guard:hub-message-added-only-nonxmtp-same-room', 'boundary:closed'), ('guard-broken:hub-message-added-only-nonxmtp-same-room', 'risk:hub-message-added-only-nonxmtp-same-room-boundary-broken')),
    'hydrated-task-id-room-exact-before-upsert': ('task hydration upserts only when the fetched task id and room exactly match the socket room', ('guard:hydrated-task-id-room-exact-before-upsert', 'boundary:closed'), ('guard-broken:hydrated-task-id-room-exact-before-upsert', 'risk:hydrated-task-id-room-exact-before-upsert-boundary-broken')),
    'task-progress-schema-and-room-gate': ('task progress events must satisfy the schema and room gate before updating local state', ('guard:task-progress-schema-and-room-gate', 'boundary:closed'), ('guard-broken:task-progress-schema-and-room-gate', 'risk:task-progress-schema-and-room-gate-boundary-broken')),
    'cleanup-disposes-timer-and-socket': ('websocket cleanup marks disposed clears reconnect timers detaches and closes the current socket', ('guard:cleanup-disposes-timer-and-socket', 'boundary:closed'), ('guard-broken:cleanup-disposes-timer-and-socket', 'risk:cleanup-disposes-timer-and-socket-boundary-broken')),
    'activity-query-drops-blank-and-encodes': ('activity filters drop empty values and are encoded through URLSearchParams', ('guard:activity-query-drops-blank-and-encodes', 'boundary:closed'), ('guard-broken:activity-query-drops-blank-and-encodes', 'risk:activity-query-drops-blank-and-encodes-boundary-broken')),
    'hub-activity-roomid-encoded': ('Hub activity requests percent-encode the room id path segment', ('guard:hub-activity-roomid-encoded', 'boundary:closed'), ('guard-broken:hub-activity-roomid-encoded', 'risk:hub-activity-roomid-encoded-boundary-broken')),
    'local-activity-owner-header-nostore-timeout': ('local activity reads use the owner header no-store cache mode and a five-second timeout', ('guard:local-activity-owner-header-nostore-timeout', 'boundary:closed'), ('guard-broken:local-activity-owner-header-nostore-timeout', 'risk:local-activity-owner-header-nostore-timeout-boundary-broken')),
    'local-activity-error-unavailable-not-throw': ('local activity HTTP failure returns unavailable metadata rather than throwing into the merge path', ('guard:local-activity-error-unavailable-not-throw', 'boundary:closed'), ('guard-broken:local-activity-error-unavailable-not-throw', 'risk:local-activity-error-unavailable-not-throw-boundary-broken')),
    'local-entries-app-filter-before-merge': ('local ledger entries are app-filtered before they enter the merged activity feed', ('guard:local-entries-app-filter-before-merge', 'boundary:closed'), ('guard-broken:local-entries-app-filter-before-merge', 'risk:local-entries-app-filter-before-merge-boundary-broken')),
    'any-local-integrity-failure-red': ('any unavailable-ok false local ledger integrity result makes merged integrity false', ('guard:any-local-integrity-failure-red', 'boundary:closed'), ('guard-broken:any-local-integrity-failure-red', 'risk:any-local-integrity-failure-red-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model75[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 132A websocket and activity boundary',
    )
