"""Wave 164A model101 backend helper, websocket-adjacent seat, routine, and A2A boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 163A baseline 6,011 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave164a-backend-helper-ws-routines-boundary'

CASE_ORDER = (
    'routes-human-rereads-stored-user-type',
    'routes-helper-bearer-requires-mhp-prefix',
    'routes-heartbeat-allows-revoked-for-discovery',
    'routes-database-errors-rollback-and-hide-sql',
    'routes-secret-endpoints-set-no-store',
    'common-secret-rowid-rejects-prefix-overlength',
    'common-digest-salt-hmac-compare',
    'common-attempt-limiter-sliding-window-cap',
    'common-postgres-helper-room-row-locks',
    'common-agent-user-integrity-race-conflict',
    'pairing-issue-human-lock-count-rollback',
    'pairing-install-command-shell-quotes',
    'pairing-local-session-revalidates-paused-under-lock',
    'pairing-join-ticket-owner-member-ttl-hash',
    'pairing-consume-pair-code-conditional-rowcount',
    'revocation-active-target-latest-revoking',
    'revocation-member-key-exact-latest-generation',
    'revocation-next-generation-max-plus-one',
    'revocation-insert-integrity-reuses-active-or-409',
    'service-non-xmtp-no-revocation-intent',
    'service-intent-pins-target-group-generation-revoking',
    'service-retire-locks-revokes-before-removed',
    'service-revoke-helper-retires-live-seats',
    'seats-manage-owner-or-sponsoring-member-under-lock',
    'seats-mark-added-conditional-pending-rowcount',
    'seats-agent-token-rechecks-live-membership-sponsor',
    'seats-create-ticket-rowlock-hash-agent-key',
    'seats-create-consume-join-rowcount-or-replay',
    'seats-removed-revocation-pending-blocks-revival',
    'seats-heartbeat-stop-pause-and-settings-separated',
    'workstate-user-manage-fresh-lock-live-unpaused',
    'workstate-helper-locked-owner-member-rechecked',
    'workstate-list-member-removed-idle',
    'workstate-summary-owner-member-active-rooms-only',
    'workstate-batch-dedupe-single-mget-breaker',
    'routines-cadence-shape-valueerror-bounds',
    'routines-next-prev-minute-utc-strict',
    'routines-parse-invalid-stored-never-runs',
    'routines-seat-ref-exactly-one-live',
    'routines-eligible-human-owner-member-active-priority',
    'routines-monitor-counts-metadata-as-at',
    'routines-deterministic-event-duplicate-no-dispatch',
    'routines-xmtp-blank-query-no-hub-delivery',
    'runner-discovery-active-capped-ordered',
    'runner-per-room-lock-commit-before-broadcast',
    'runner-expired-slips-never-backfilled',
    'runner-errors-isolated-metrics-continue',
    'routes-state-viewer-active-room-derived-constant-queries',
    'routes-run-now-owner-manual-commit-before-broadcast',
    'routes-correction-schema-clean-visible-extra-forbid',
    'routes-correction-xmtp-no-doc-idempotent-settings-version',
    'dialogue-remote-local-or-missing-fallback-no-egress',
    'dialogue-identity-exactly-one-agent-and-room-role',
    'dialogue-call-capped-by-expiry',
    'dialogue-end-always-broadcast-discard-cleanup',
    'wakeup-null-sleeps-timeout-false',
    'wakeup-queue-coalesces-notifications',
    'wakeup-subscribe-starts-once-unsubscribe-stops-empty',
    'wakeup-non-postgres-or-bad-url-null',
    'executor-textparts-joined-metadata-submit',
    'executor-submission-failure-suppressed-generic-failed',
    'executor-cancel-only-with-task-id',
    'manager-submit-persist-commit-broadcast-before-remote',
    'manager-remote-missing-or-error-fails-task',
    'manager-terminal-results-not-overridden',
    'manager-xmtp-broadcast-metadata-only',
    'task-service-redacts-sensitive-keys-and-token-shapes',
    'task-service-append-event-cas-monotonic-sanitized',
    'task-service-cas-terminal-transitions-late-discarded',
    'task-service-read-pagination-clamped',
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
    'routes-human-rereads-stored-user-type': ('W164A model101 boundary for helper human endpoints re-read the user row with populate-existing and reject any stored user whose type is not human: the anchored production guard preserves the modeled boundary', ('guard:routes-human-rereads-stored-user-type', 'boundary:closed'), ('guard-broken:routes-human-rereads-stored-user-type', 'risk:boundary-broken')),
    'routes-helper-bearer-requires-mhp-prefix': ('W164A model101 boundary for helper bearer authentication requires credentials carrying the exact mhp prefix before token lookup: the anchored production guard preserves the modeled boundary', ('guard:routes-helper-bearer-requires-mhp-prefix', 'boundary:closed'), ('guard-broken:routes-helper-bearer-requires-mhp-prefix', 'risk:boundary-broken')),
    'routes-heartbeat-allows-revoked-for-discovery': ('W164A model101 boundary for heartbeat alone authenticates with allow-revoked so a revoked helper can learn revocation instead of receiving a bare rejection: the anchored production guard preserves the modeled boundary', ('guard:routes-heartbeat-allows-revoked-for-discovery', 'boundary:closed'), ('guard-broken:routes-heartbeat-allows-revoked-for-discovery', 'risk:boundary-broken')),
    'routes-database-errors-rollback-and-hide-sql': ('W164A model101 boundary for helper database failures attempts rollback suppresses chained SQL detail and returns a generic five-oh-three storage error: the anchored production guard preserves the modeled boundary', ('guard:routes-database-errors-rollback-and-hide-sql', 'boundary:closed'), ('guard-broken:routes-database-errors-rollback-and-hide-sql', 'risk:boundary-broken')),
    'routes-secret-endpoints-set-no-store': ('W164A model101 boundary for pairing session ticket pair seat-grant and token endpoints set Cache-Control no-store before returning bearer material: the anchored production guard preserves the modeled boundary', ('guard:routes-secret-endpoints-set-no-store', 'boundary:closed'), ('guard-broken:routes-secret-endpoints-set-no-store', 'risk:boundary-broken')),
    'common-secret-rowid-rejects-prefix-overlength': ('W164A model101 boundary for helper secret row-id parsing rejects a wrong prefix or over-one-hundred-twenty-eight-character bearer before hashing or database lookup: the anchored production guard preserves the modeled boundary', ('guard:common-secret-rowid-rejects-prefix-overlength', 'boundary:closed'), ('guard-broken:common-secret-rowid-rejects-prefix-overlength', 'risk:boundary-broken')),
    'common-digest-salt-hmac-compare': ('W164A model101 boundary for pair join and helper secrets are verified as salted SHA-256 digests through constant-time hmac comparison: the anchored production guard preserves the modeled boundary', ('guard:common-digest-salt-hmac-compare', 'boundary:closed'), ('guard-broken:common-digest-salt-hmac-compare', 'risk:boundary-broken')),
    'common-attempt-limiter-sliding-window-cap': ('W164A model101 boundary for the helper attempt limiter evicts expired monotonic timestamps and raises four-twenty-nine once the per-user action window reaches its cap: the anchored production guard preserves the modeled boundary', ('guard:common-attempt-limiter-sliding-window-cap', 'boundary:closed'), ('guard-broken:common-attempt-limiter-sliding-window-cap', 'risk:boundary-broken')),
    'common-postgres-helper-room-row-locks': ('W164A model101 boundary for helper and room lifecycle serialization applies PostgreSQL row locks before seat ownership or membership transitions: the anchored production guard preserves the modeled boundary', ('guard:common-postgres-helper-room-row-locks', 'boundary:closed'), ('guard-broken:common-postgres-helper-room-row-locks', 'risk:boundary-broken')),
    'common-agent-user-integrity-race-conflict': ('W164A model101 boundary for first agent-user creation uses a nested transaction and on integrity conflict re-reads the winner while rejecting a non-agent or wrong-owner row with four-oh-nine: the anchored production guard preserves the modeled boundary', ('guard:common-agent-user-integrity-race-conflict', 'boundary:closed'), ('guard-broken:common-agent-user-integrity-race-conflict', 'risk:boundary-broken')),
    'pairing-issue-human-lock-count-rollback': ('W164A model101 boundary for pairing-code issuance locks an active human owner row on PostgreSQL counts unexpired pair codes under that lock and rolls back before the ten-code four-twenty-nine rejection: the anchored production guard preserves the modeled boundary', ('guard:pairing-issue-human-lock-count-rollback', 'boundary:closed'), ('guard-broken:pairing-issue-human-lock-count-rollback', 'risk:boundary-broken')),
    'pairing-install-command-shell-quotes': ('W164A model101 boundary for the pairing install command shell-quotes the hub origin and pairing code before embedding them in the curl pipeline: the anchored production guard preserves the modeled boundary', ('guard:pairing-install-command-shell-quotes', 'boundary:closed'), ('guard-broken:pairing-install-command-shell-quotes', 'risk:boundary-broken')),
    'pairing-local-session-revalidates-paused-under-lock': ('W164A model101 boundary for local helper-session proof minting checks membership and pause state then re-reads the same seat under the room lifecycle lock and rejects removed or paused seats again: the anchored production guard preserves the modeled boundary', ('guard:pairing-local-session-revalidates-paused-under-lock', 'boundary:closed'), ('guard-broken:pairing-local-session-revalidates-paused-under-lock', 'risk:boundary-broken')),
    'pairing-join-ticket-owner-member-ttl-hash': ('W164A model101 boundary for join-ticket issuance requires an unrevoked owner-helper and owner-or-member room authority then stores only the salted hash with a one-hundred-twenty-second expiry: the anchored production guard preserves the modeled boundary', ('guard:pairing-join-ticket-owner-member-ttl-hash', 'boundary:closed'), ('guard-broken:pairing-join-ticket-owner-member-ttl-hash', 'risk:boundary-broken')),
    'pairing-consume-pair-code-conditional-rowcount': ('W164A model101 boundary for pair-code consumption is one conditional update constrained to unconsumed unexpired rows and succeeds only when rowcount is exactly one: the anchored production guard preserves the modeled boundary', ('guard:pairing-consume-pair-code-conditional-rowcount', 'boundary:closed'), ('guard-broken:pairing-consume-pair-code-conditional-rowcount', 'risk:boundary-broken')),
    'revocation-active-target-latest-revoking': ('W164A model101 boundary for active revocation lookup filters the exact target key to revoking rows and returns at most the latest generation: the anchored production guard preserves the modeled boundary', ('guard:revocation-active-target-latest-revoking', 'boundary:closed'), ('guard-broken:revocation-active-target-latest-revoking', 'risk:boundary-broken')),
    'revocation-member-key-exact-latest-generation': ('W164A model101 boundary for member revocation reads use the exact member room user target key and order by creation then descending generation: the anchored production guard preserves the modeled boundary', ('guard:revocation-member-key-exact-latest-generation', 'boundary:closed'), ('guard-broken:revocation-member-key-exact-latest-generation', 'risk:boundary-broken')),
    'revocation-next-generation-max-plus-one': ('W164A model101 boundary for a new revocation generation is the maximum generation for the same target key plus one with zero as the empty baseline: the anchored production guard preserves the modeled boundary', ('guard:revocation-next-generation-max-plus-one', 'boundary:closed'), ('guard-broken:revocation-next-generation-max-plus-one', 'risk:boundary-broken')),
    'revocation-insert-integrity-reuses-active-or-409': ('W164A model101 boundary for revocation insertion uses a nested transaction and an integrity conflict reuses the active target intent or fails closed with four-oh-nine: the anchored production guard preserves the modeled boundary', ('guard:revocation-insert-integrity-reuses-active-or-409', 'boundary:closed'), ('guard-broken:revocation-insert-integrity-reuses-active-or-409', 'risk:boundary-broken')),
    'service-non-xmtp-no-revocation-intent': ('W164A model101 boundary for a missing or non-XMTP room creates no durable revocation intent because there is no second encrypted membership domain: the anchored production guard preserves the modeled boundary', ('guard:service-non-xmtp-no-revocation-intent', 'boundary:closed'), ('guard-broken:service-non-xmtp-no-revocation-intent', 'risk:boundary-broken')),
    'service-intent-pins-target-group-generation-revoking': ('W164A model101 boundary for a new revocation intent pins target identifiers the current physical XMTP group the next generation and revoking status in one durable row: the anchored production guard preserves the modeled boundary', ('guard:service-intent-pins-target-group-generation-revoking', 'boundary:closed'), ('guard-broken:service-intent-pins-target-group-generation-revoking', 'risk:boundary-broken')),
    'service-retire-locks-revokes-before-removed': ('W164A model101 boundary for seat retirement takes the room lifecycle lock creates the encrypted revocation intent before marking removal and only then releases unused agent membership: the anchored production guard preserves the modeled boundary', ('guard:service-retire-locks-revokes-before-removed', 'boundary:closed'), ('guard-broken:service-retire-locks-revokes-before-removed', 'risk:boundary-broken')),
    'service-revoke-helper-retires-live-seats': ('W164A model101 boundary for helper revocation locks the helper verifies ownership stamps revoked-at once and retires every live seat in deterministic room creation id order before commit: the anchored production guard preserves the modeled boundary', ('guard:service-revoke-helper-retires-live-seats', 'boundary:closed'), ('guard-broken:service-revoke-helper-retires-live-seats', 'risk:boundary-broken')),
    'seats-manage-owner-or-sponsoring-member-under-lock': ('W164A model101 boundary for seat management allows a room owner or the sponsoring member only after taking the room lifecycle lock and reading the locked permission row: the anchored production guard preserves the modeled boundary', ('guard:seats-manage-owner-or-sponsoring-member-under-lock', 'boundary:closed'), ('guard-broken:seats-manage-owner-or-sponsoring-member-under-lock', 'risk:boundary-broken')),
    'seats-mark-added-conditional-pending-rowcount': ('W164A model101 boundary for group-added marking is a conditional update from pending and not-removed whose rowcount must be one unless a fresh row proves the same added state: the anchored production guard preserves the modeled boundary', ('guard:seats-mark-added-conditional-pending-rowcount', 'boundary:closed'), ('guard-broken:seats-mark-added-conditional-pending-rowcount', 'risk:boundary-broken')),
    'seats-agent-token-rechecks-live-membership-sponsor': ('W164A model101 boundary for cloud agent token renewal rechecks seat ownership removal and pause under the room lock then requires both agent membership and an active sponsoring owner-member: the anchored production guard preserves the modeled boundary', ('guard:seats-agent-token-rechecks-live-membership-sponsor', 'boundary:closed'), ('guard-broken:seats-agent-token-rechecks-live-membership-sponsor', 'risk:boundary-broken')),
    'seats-create-ticket-rowlock-hash-agent-key': ('W164A model101 boundary for ticket-based seat creation binds the ticket to the helper and agent key then row-locks and re-verifies the presented hash on PostgreSQL before consumption: the anchored production guard preserves the modeled boundary', ('guard:seats-create-ticket-rowlock-hash-agent-key', 'boundary:closed'), ('guard-broken:seats-create-ticket-rowlock-hash-agent-key', 'risk:boundary-broken')),
    'seats-create-consume-join-rowcount-or-replay': ('W164A model101 boundary for join-ticket consumption is one conditional update and a failed consume can only replay the same live helper agent room seat with identical address and kind: the anchored production guard preserves the modeled boundary', ('guard:seats-create-consume-join-rowcount-or-replay', 'boundary:closed'), ('guard-broken:seats-create-consume-join-rowcount-or-replay', 'risk:boundary-broken')),
    'seats-removed-revocation-pending-blocks-revival': ('W164A model101 boundary for a removed seat with an active encrypted revocation cannot be revived because creation fails with four-oh-nine until confirmation completes: the anchored production guard preserves the modeled boundary', ('guard:seats-removed-revocation-pending-blocks-revival', 'boundary:closed'), ('guard-broken:seats-removed-revocation-pending-blocks-revival', 'risk:boundary-broken')),
    'seats-heartbeat-stop-pause-and-settings-separated': ('W164A model101 boundary for heartbeat keeps removed seats in seats-to-stop separate from paused seats in seats-to-pause and suppresses pause and room-setting payloads after helper revocation: the anchored production guard preserves the modeled boundary', ('guard:seats-heartbeat-stop-pause-and-settings-separated', 'boundary:closed'), ('guard-broken:seats-heartbeat-stop-pause-and-settings-separated', 'risk:boundary-broken')),
    'workstate-user-manage-fresh-lock-live-unpaused': ('W164A model101 boundary for human seat work-state writes require member access and seat-management authority then re-read a live unpaused seat under the room lock before writing: the anchored production guard preserves the modeled boundary', ('guard:workstate-user-manage-fresh-lock-live-unpaused', 'boundary:closed'), ('guard-broken:workstate-user-manage-fresh-lock-live-unpaused', 'risk:boundary-broken')),
    'workstate-helper-locked-owner-member-rechecked': ('W164A model101 boundary for helper work-state writes lock the helper reject revoked or inactive-owner paths and recheck room seat binding plus owner-member permission under the room lock: the anchored production guard preserves the modeled boundary', ('guard:workstate-helper-locked-owner-member-rechecked', 'boundary:closed'), ('guard-broken:workstate-helper-locked-owner-member-rechecked', 'risk:boundary-broken')),
    'workstate-list-member-removed-idle': ('W164A model101 boundary for room work-state listing requires member access and reports removed seats as idle rather than exposing stale ephemeral state: the anchored production guard preserves the modeled boundary', ('guard:workstate-list-member-removed-idle', 'boundary:closed'), ('guard-broken:workstate-list-member-removed-idle', 'risk:boundary-broken')),
    'workstate-summary-owner-member-active-rooms-only': ('W164A model101 boundary for cross-room work-state counts include only active rooms where the user is owner or member and never viewer rooms: the anchored production guard preserves the modeled boundary', ('guard:workstate-summary-owner-member-active-rooms-only', 'boundary:closed'), ('guard-broken:workstate-summary-owner-member-active-rooms-only', 'risk:boundary-broken')),
    'workstate-batch-dedupe-single-mget-breaker': ('W164A model101 boundary for batch work-state reads deduplicate seat references synchronize mirrored keys perform one MGET and trip the breaker while dropping remote data on Redis failure: the anchored production guard preserves the modeled boundary', ('guard:workstate-batch-dedupe-single-mget-breaker', 'boundary:closed'), ('guard-broken:workstate-batch-dedupe-single-mget-breaker', 'risk:boundary-broken')),
    'routines-cadence-shape-valueerror-bounds': ('W164A model101 boundary for routine cadence parsing raises ValueError for malformed shapes and enforces exact interval hour and weekday numeric bounds: the anchored production guard preserves the modeled boundary', ('guard:routines-cadence-shape-valueerror-bounds', 'boundary:closed'), ('guard-broken:routines-cadence-shape-valueerror-bounds', 'risk:boundary-broken')),
    'routines-next-prev-minute-utc-strict': ('W164A model101 boundary for routine scheduling truncates to UTC minute precision and makes next slots strictly after the input while previous slots are at or before it: the anchored production guard preserves the modeled boundary', ('guard:routines-next-prev-minute-utc-strict', 'boundary:closed'), ('guard-broken:routines-next-prev-minute-utc-strict', 'risk:boundary-broken')),
    'routines-parse-invalid-stored-never-runs': ('W164A model101 boundary for malformed stored routine definitions are revalidated and converted to an empty runnable list instead of executing corrupt input: the anchored production guard preserves the modeled boundary', ('guard:routines-parse-invalid-stored-never-runs', 'boundary:closed'), ('guard-broken:routines-parse-invalid-stored-never-runs', 'risk:boundary-broken')),
    'routines-seat-ref-exactly-one-live': ('W164A model101 boundary for routine seat resolution accepts a seat reference only when exactly one live seat in the same room matches id agent key or agent user id: the anchored production guard preserves the modeled boundary', ('guard:routines-seat-ref-exactly-one-live', 'boundary:closed'), ('guard-broken:routines-seat-ref-exactly-one-live', 'risk:boundary-broken')),
    'routines-eligible-human-owner-member-active-priority': ('W164A model101 boundary for hub routine dispatch admits active human owners generally or the preferred actor and room creator specifically then orders those special actors before fallback user id: the anchored production guard preserves the modeled boundary', ('guard:routines-eligible-human-owner-member-active-priority', 'boundary:closed'), ('guard-broken:routines-eligible-human-owner-member-active-priority', 'risk:boundary-broken')),
    'routines-monitor-counts-metadata-as-at': ('W164A model101 boundary for monitor routines reconstruct pending approvals applications and activity counts as metadata at explicit instants and exclude routine-run rows from activity counts: the anchored production guard preserves the modeled boundary', ('guard:routines-monitor-counts-metadata-as-at', 'boundary:closed'), ('guard-broken:routines-monitor-counts-metadata-as-at', 'risk:boundary-broken')),
    'routines-deterministic-event-duplicate-no-dispatch': ('W164A model101 boundary for a routine slot uses the deterministic room routine slot event id and an existing event returns duplicate before any task or delivery dispatch: the anchored production guard preserves the modeled boundary', ('guard:routines-deterministic-event-duplicate-no-dispatch', 'boundary:closed'), ('guard-broken:routines-deterministic-event-duplicate-no-dispatch', 'risk:boundary-broken')),
    'routines-xmtp-blank-query-no-hub-delivery': ('W164A model101 boundary for XMTP routine dispatch creates the task with an empty hub query and never creates a hub delivery row because payload traversal stays on the encrypted channel: the anchored production guard preserves the modeled boundary', ('guard:routines-xmtp-blank-query-no-hub-delivery', 'boundary:closed'), ('guard-broken:routines-xmtp-blank-query-no-hub-delivery', 'risk:boundary-broken')),
    'runner-discovery-active-capped-ordered': ('W164A model101 boundary for routine-room discovery selects only active room ids and settings versions in deterministic id order capped by the configured discovery limit: the anchored production guard preserves the modeled boundary', ('guard:runner-discovery-active-capped-ordered', 'boundary:closed'), ('guard-broken:runner-discovery-active-capped-ordered', 'risk:boundary-broken')),
    'runner-per-room-lock-commit-before-broadcast': ('W164A model101 boundary for each routine room pass serializes work under a per-room lock commits the database transaction and only then broadcasts collected frames: the anchored production guard preserves the modeled boundary', ('guard:runner-per-room-lock-commit-before-broadcast', 'boundary:closed'), ('guard-broken:runner-per-room-lock-commit-before-broadcast', 'risk:boundary-broken')),
    'runner-expired-slips-never-backfilled': ('W164A model101 boundary for a routine slot older than the grace window increments the expired summary and is skipped without processing or back-fill: the anchored production guard preserves the modeled boundary', ('guard:runner-expired-slips-never-backfilled', 'boundary:closed'), ('guard-broken:runner-expired-slips-never-backfilled', 'risk:boundary-broken')),
    'runner-errors-isolated-metrics-continue': ('W164A model101 boundary for a routine room failure increments error metrics logs a generic warning and continues the tick while cancellation is re-raised: the anchored production guard preserves the modeled boundary', ('guard:runner-errors-isolated-metrics-continue', 'boundary:closed'), ('guard-broken:runner-errors-isolated-metrics-continue', 'risk:boundary-broken')),
    'routes-state-viewer-active-room-derived-constant-queries': ('W164A model101 boundary for routine state requires viewer access to an active room and derives latest runs plus today counts through constant grouped queries rather than per-routine scans: the anchored production guard preserves the modeled boundary', ('guard:routes-state-viewer-active-room-derived-constant-queries', 'boundary:closed'), ('guard-broken:routes-state-viewer-active-room-derived-constant-queries', 'risk:boundary-broken')),
    'routes-run-now-owner-manual-commit-before-broadcast': ('W164A model101 boundary for manual routine runs require owner use manual mode under the room lock commit and only then broadcast frames: the anchored production guard preserves the modeled boundary', ('guard:routes-run-now-owner-manual-commit-before-broadcast', 'boundary:closed'), ('guard-broken:routes-run-now-owner-manual-commit-before-broadcast', 'risk:boundary-broken')),
    'routes-correction-schema-clean-visible-extra-forbid': ('W164A model101 boundary for correction payloads forbid extra fields cap title and rule text strip blank input reject control text and require visible text: the anchored production guard preserves the modeled boundary', ('guard:routes-correction-schema-clean-visible-extra-forbid', 'boundary:closed'), ('guard-broken:routes-correction-schema-clean-visible-extra-forbid', 'risk:boundary-broken')),
    'routes-correction-xmtp-no-doc-idempotent-settings-version': ('W164A model101 boundary for correction conversion reuses the same source approval entry skips knowledge-document creation in XMTP rooms validates settings and increments the bounded settings version before commit: the anchored production guard preserves the modeled boundary', ('guard:routes-correction-xmtp-no-doc-idempotent-settings-version', 'boundary:closed'), ('guard-broken:routes-correction-xmtp-no-doc-idempotent-settings-version', 'risk:boundary-broken')),
    'dialogue-remote-local-or-missing-fallback-no-egress': ('W164A model101 boundary for dialogue agent dispatch returns a fixed unavailable response for missing or local-only targets without constructing remote egress: the anchored production guard preserves the modeled boundary', ('guard:dialogue-remote-local-or-missing-fallback-no-egress', 'boundary:closed'), ('guard-broken:dialogue-remote-local-or-missing-fallback-no-egress', 'risk:boundary-broken')),
    'dialogue-identity-exactly-one-agent-and-room-role': ('W164A model101 boundary for non-hub dialogue turns resolve exactly one agent identity and require executor and creator room roles before remote execution and again before persistence while hub control turns skip egress: the anchored production guard preserves the modeled boundary', ('guard:dialogue-identity-exactly-one-agent-and-room-role', 'boundary:closed'), ('guard-broken:dialogue-identity-exactly-one-agent-and-room-role', 'risk:boundary-broken')),
    'dialogue-call-capped-by-expiry': ('W164A model101 boundary for a remote dialogue turn is wrapped in wait-for bounded by the remaining dialogue expiry and timeout marks the dialogue expired: the anchored production guard preserves the modeled boundary', ('guard:dialogue-call-capped-by-expiry', 'boundary:closed'), ('guard-broken:dialogue-call-capped-by-expiry', 'risk:boundary-broken')),
    'dialogue-end-always-broadcast-discard-cleanup': ('W164A model101 boundary for dialogue loop termination attempts the terminal broadcast in a finally block and still discards the running-loop marker then schedules cleanup in nested finally order: the anchored production guard preserves the modeled boundary', ('guard:dialogue-end-always-broadcast-discard-cleanup', 'boundary:closed'), ('guard-broken:dialogue-end-always-broadcast-discard-cleanup', 'risk:boundary-broken')),
    'wakeup-null-sleeps-timeout-false': ('W164A model101 boundary for the null wakeup subscription sleeps for the caller timeout and always returns false without producing a wakeup: the anchored production guard preserves the modeled boundary', ('guard:wakeup-null-sleeps-timeout-false', 'boundary:closed'), ('guard-broken:wakeup-null-sleeps-timeout-false', 'risk:boundary-broken')),
    'wakeup-queue-coalesces-notifications': ('W164A model101 boundary for wakeup subscriptions use a queue of size one so duplicate notifications coalesce instead of unbounded buffering: the anchored production guard preserves the modeled boundary', ('guard:wakeup-queue-coalesces-notifications', 'boundary:closed'), ('guard-broken:wakeup-queue-coalesces-notifications', 'risk:boundary-broken')),
    'wakeup-subscribe-starts-once-unsubscribe-stops-empty': ('W164A model101 boundary for the wakeup bus starts PostgreSQL listening once under a lock and stops it when the last subscriber is removed: the anchored production guard preserves the modeled boundary', ('guard:wakeup-subscribe-starts-once-unsubscribe-stops-empty', 'boundary:closed'), ('guard-broken:wakeup-subscribe-starts-once-unsubscribe-stops-empty', 'risk:boundary-broken')),
    'wakeup-non-postgres-or-bad-url-null': ('W164A model101 boundary for task wakeup subscriptions fall back to the null subscription for missing unparsable or non-PostgreSQL database URLs: the anchored production guard preserves the modeled boundary', ('guard:wakeup-non-postgres-or-bad-url-null', 'boundary:closed'), ('guard-broken:wakeup-non-postgres-or-bad-url-null', 'risk:boundary-broken')),
    'executor-textparts-joined-metadata-submit': ('W164A model101 boundary for the room executor joins only text parts into the query and submits room source and target metadata through the existing task manager: the anchored production guard preserves the modeled boundary', ('guard:executor-textparts-joined-metadata-submit', 'boundary:closed'), ('guard-broken:executor-textparts-joined-metadata-submit', 'risk:boundary-broken')),
    'executor-submission-failure-suppressed-generic-failed': ('W164A model101 boundary for room executor submission failure logs a detail-suppressed warning and returns a generic failed task payload instead of leaking exception text: the anchored production guard preserves the modeled boundary', ('guard:executor-submission-failure-suppressed-generic-failed', 'boundary:closed'), ('guard-broken:executor-submission-failure-suppressed-generic-failed', 'risk:boundary-broken')),
    'executor-cancel-only-with-task-id': ('W164A model101 boundary for room executor cancellation calls task cancellation only when a task id is present: the anchored production guard preserves the modeled boundary', ('guard:executor-cancel-only-with-task-id', 'boundary:closed'), ('guard-broken:executor-cancel-only-with-task-id', 'risk:boundary-broken')),
    'manager-submit-persist-commit-broadcast-before-remote': ('W164A model101 boundary for task submission persists the initial task and audit event commits and broadcasts that state before any remote routing begins: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-persist-commit-broadcast-before-remote', 'boundary:closed'), ('guard-broken:manager-submit-persist-commit-broadcast-before-remote', 'risk:boundary-broken')),
    'manager-remote-missing-or-error-fails-task': ('W164A model101 boundary for remote task routing marks the persisted task failed when discovery has no URL or the delivery call raises: the anchored production guard preserves the modeled boundary', ('guard:manager-remote-missing-or-error-fails-task', 'boundary:closed'), ('guard-broken:manager-remote-missing-or-error-fails-task', 'risk:boundary-broken')),
    'manager-terminal-results-not-overridden': ('W164A model101 boundary for completion failure and cancellation wrappers return the persisted terminal state when CAS rejects a late transition instead of overwriting it: the anchored production guard preserves the modeled boundary', ('guard:manager-terminal-results-not-overridden', 'boundary:closed'), ('guard-broken:manager-terminal-results-not-overridden', 'risk:boundary-broken')),
    'manager-xmtp-broadcast-metadata-only': ('W164A model101 boundary for task-update broadcasts use the full task payload only for hub transport and blank query plus result for every other transport: the anchored production guard preserves the modeled boundary', ('guard:manager-xmtp-broadcast-metadata-only', 'boundary:closed'), ('guard-broken:manager-xmtp-broadcast-metadata-only', 'risk:boundary-broken')),
    'task-service-redacts-sensitive-keys-and-token-shapes': ('W164A model101 boundary for audit sanitization redacts sensitive keys bearer and authorization headers JWTs vendor tokens private keys cookies URL userinfo and credential assignments recursively with a depth cap: the anchored production guard preserves the modeled boundary', ('guard:task-service-redacts-sensitive-keys-and-token-shapes', 'boundary:closed'), ('guard-broken:task-service-redacts-sensitive-keys-and-token-shapes', 'risk:boundary-broken')),
    'task-service-append-event-cas-monotonic-sanitized': ('W164A model101 boundary for audit event append sanitizes payload validates explicit sequence bounds and otherwise uses one atomic parent-row increment bounded by signed integer maximum before flushing and wake signaling: the anchored production guard preserves the modeled boundary', ('guard:task-service-append-event-cas-monotonic-sanitized', 'boundary:closed'), ('guard-broken:task-service-append-event-cas-monotonic-sanitized', 'risk:boundary-broken')),
    'task-service-cas-terminal-transitions-late-discarded': ('W164A model101 boundary for completion failure and cancellation use active-status CAS and terminal collisions produce already-final or late-discarded audit outcomes without overwriting the terminal state: the anchored production guard preserves the modeled boundary', ('guard:task-service-cas-terminal-transitions-late-discarded', 'boundary:closed'), ('guard-broken:task-service-cas-terminal-transitions-late-discarded', 'risk:boundary-broken')),
    'task-service-read-pagination-clamped': ('W164A model101 boundary for task event and task list reads clamp cursor page limit and offset types before SQL and cap event pages at one hundred rows: the anchored production guard preserves the modeled boundary', ('guard:task-service-read-pagination-clamped', 'boundary:closed'), ('guard-broken:task-service-read-pagination-clamped', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave164a-backend-helper-ws-routines-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 164A model101 backend helper routines boundary',
    )
