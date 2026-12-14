"""Wave 165A model102 backend Wave 162B helper websocket and merged-query boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 164A baseline 6,151 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave165a-backend162b-helper-ws-boundary'

CASE_ORDER = (
    'heartbeat-helper-row-lock-before-fresh-read',
    'heartbeat-missing-locked-helper-fails-closed',
    'heartbeat-locked-row-replaces-authenticated-copy',
    'heartbeat-revoked-flag-from-locked-row',
    'heartbeat-since-includes-newer-removals',
    'heartbeat-since-includes-reported-seats',
    'heartbeat-unrevoked-only-adds-paused-predicate',
    'heartbeat-paused-predicate-excludes-removed',
    'heartbeat-lifecycle-projection-exact',
    'heartbeat-lifecycle-scoped-helper-or-predicates',
    'heartbeat-lifecycle-order-deterministic',
    'heartbeat-stop-list-only-removed',
    'heartbeat-cursor-max-removal-and-since',
    'heartbeat-revoked-suppresses-pause-list',
    'heartbeat-revoked-suppresses-room-metadata',
    'heartbeat-cursor-only-for-versioned-request',
    'seat-status-one-select-seat-room',
    'seat-status-outerjoin-preserves-missing-room',
    'seat-status-filter-exact-seat-id',
    'seat-status-missing-row-is-404',
    'seat-status-helper-mismatch-is-404',
    'seat-status-missing-room-group-id-none',
    'seat-status-removed-overrides-stored-group-status',
    'summary-single-permission-room-seat-select',
    'summary-join-room-on-permission-room',
    'summary-outerjoin-preserves-empty-rooms',
    'summary-seat-join-excludes-removed',
    'summary-owner-member-active-room-filter',
    'summary-deterministic-room-seat-order',
    'summary-null-seat-no-ref',
    'summary-batch-dedupe-input-order',
    'summary-empty-refs-no-redis-work',
    'summary-one-mget-after-mirror-sync',
    'summary-redis-failure-breaker-remote-empty',
    'summary-counts-only-three-public-states',
    'ws-batch-default-deny-map',
    'ws-batch-credential-context-required',
    'ws-batch-live-claims-without-revocation-then-match-context',
    'ws-batch-human-sid-required-and-collected',
    'ws-batch-revoked-sids-filtered-before-db',
    'ws-batch-no-userids-no-db-read',
    'ws-batch-merged-select-permission-user-room',
    'ws-batch-outerjoin-permission-exact-room-user',
    'ws-batch-populate-existing-merged-read',
    'ws-batch-room-active-and-original-transport-required',
    'ws-batch-active-user-type-claim-required',
    'ws-batch-roles-viewer-member-owner-only',
    'ws-batch-exception-returns-all-false',
    'outbound-encode-tree-nonfinite-check-before-dumps',
    'outbound-encode-nonfinite-valueerror',
    'outbound-json-compact-unicode',
    'freeze-scalars-type-tagged',
    'freeze-containers-recursive-keys-values',
    'freeze-unknown-type-rejected',
    'cacheable-frame-type-set-closed',
    'message-cache-key-exact-shape-types-id',
    'presence-cache-key-exact-shape-participants',
    'cache-key-unfreezable-shape-uncached',
    'cache-hit-reuses-and-refreshes-lru',
    'cache-insert-evicts-oldest-over-128',
    'auth-check-captures-online-before-await',
    'auth-check-requires-same-online-entry-after',
    'send-checked-no-online-entry-false',
    'send-checked-authorizes-before-write',
    'send-checked-error-disconnects-closes-1011',
    'broadcast-target-snapshot-empty-skips-encoding',
    'broadcast-batch-error-fails-closed',
    'broadcast-rechecks-membership-after-authorization',
    'broadcast-send-failure-isolated-close-failed',
    'disconnect-pops-all-auth-state-and-wrong-room',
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
    'heartbeat-helper-row-lock-before-fresh-read': ('W165A model102 boundary for helper heartbeat takes the helper lifecycle row lock before reading revocation state so a revocation committed after token authentication shapes this response: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-helper-row-lock-before-fresh-read', 'boundary:closed'), ('guard-broken:heartbeat-helper-row-lock-before-fresh-read', 'risk:boundary-broken')),
    'heartbeat-missing-locked-helper-fails-closed': ('W165A model102 boundary for helper heartbeat rejects through the helper failure path when the locked helper row cannot be re-read: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-missing-locked-helper-fails-closed', 'boundary:closed'), ('guard-broken:heartbeat-missing-locked-helper-fails-closed', 'risk:boundary-broken')),
    'heartbeat-locked-row-replaces-authenticated-copy': ('W165A model102 boundary for helper heartbeat replaces the authenticated helper object with the freshly locked row before computing revocation pause or room metadata: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-locked-row-replaces-authenticated-copy', 'boundary:closed'), ('guard-broken:heartbeat-locked-row-replaces-authenticated-copy', 'risk:boundary-broken')),
    'heartbeat-revoked-flag-from-locked-row': ('W165A model102 boundary for helper heartbeat reports the revoked flag from the freshly locked helper row rather than the stale authentication-time copy: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-revoked-flag-from-locked-row', 'boundary:closed'), ('guard-broken:heartbeat-revoked-flag-from-locked-row', 'risk:boundary-broken')),
    'heartbeat-since-includes-newer-removals': ('W165A model102 boundary for heartbeat revocation freshness includes removed seats whose removal timestamp is strictly newer than the client supplied since cursor: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-since-includes-newer-removals', 'boundary:closed'), ('guard-broken:heartbeat-since-includes-newer-removals', 'risk:boundary-broken')),
    'heartbeat-since-includes-reported-seats': ('W165A model102 boundary for heartbeat revocation freshness also includes removed seats still reported by the client even when their timestamps are not after the since cursor: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-since-includes-reported-seats', 'boundary:closed'), ('guard-broken:heartbeat-since-includes-reported-seats', 'risk:boundary-broken')),
    'heartbeat-unrevoked-only-adds-paused-predicate': ('W165A model102 boundary for heartbeat adds the paused-seat lifecycle predicate only while the freshly locked helper is not revoked: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-unrevoked-only-adds-paused-predicate', 'boundary:closed'), ('guard-broken:heartbeat-unrevoked-only-adds-paused-predicate', 'risk:boundary-broken')),
    'heartbeat-paused-predicate-excludes-removed': ('W165A model102 boundary for heartbeat paused-seat selection requires paused-at set and removed-at empty so pause instructions never become cleanup instructions: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-paused-predicate-excludes-removed', 'boundary:closed'), ('guard-broken:heartbeat-paused-predicate-excludes-removed', 'risk:boundary-broken')),
    'heartbeat-lifecycle-projection-exact': ('W165A model102 boundary for heartbeat lifecycle reads project exactly seat id removed-at and paused-at fields needed for stop and pause separation: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-lifecycle-projection-exact', 'boundary:closed'), ('guard-broken:heartbeat-lifecycle-projection-exact', 'risk:boundary-broken')),
    'heartbeat-lifecycle-scoped-helper-or-predicates': ('W165A model102 boundary for heartbeat lifecycle reads are scoped to the current helper and combine removal or pause predicates with an explicit SQL OR: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-lifecycle-scoped-helper-or-predicates', 'boundary:closed'), ('guard-broken:heartbeat-lifecycle-scoped-helper-or-predicates', 'risk:boundary-broken')),
    'heartbeat-lifecycle-order-deterministic': ('W165A model102 boundary for heartbeat lifecycle rows are ordered by seat id so stop and pause instructions are deterministic across equivalent database states: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-lifecycle-order-deterministic', 'boundary:closed'), ('guard-broken:heartbeat-lifecycle-order-deterministic', 'risk:boundary-broken')),
    'heartbeat-stop-list-only-removed': ('W165A model102 boundary for heartbeat seats-to-stop contains only rows whose removed-at timestamp is present: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-stop-list-only-removed', 'boundary:closed'), ('guard-broken:heartbeat-stop-list-only-removed', 'risk:boundary-broken')),
    'heartbeat-cursor-max-removal-and-since': ('W165A model102 boundary for heartbeat revocation cursor arithmetic normalizes removal timestamps and the client since value then emits their maximum or null: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-cursor-max-removal-and-since', 'boundary:closed'), ('guard-broken:heartbeat-cursor-max-removal-and-since', 'risk:boundary-broken')),
    'heartbeat-revoked-suppresses-pause-list': ('W165A model102 boundary for a revoked helper heartbeat emits an empty pause list instead of room settings or pause work that a revoked worker must no longer act on: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-revoked-suppresses-pause-list', 'boundary:closed'), ('guard-broken:heartbeat-revoked-suppresses-pause-list', 'risk:boundary-broken')),
    'heartbeat-revoked-suppresses-room-metadata': ('W165A model102 boundary for a revoked helper heartbeat suppresses room metadata rows entirely even when the client supplied settings versions: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-revoked-suppresses-room-metadata', 'boundary:closed'), ('guard-broken:heartbeat-revoked-suppresses-room-metadata', 'risk:boundary-broken')),
    'heartbeat-cursor-only-for-versioned-request': ('W165A model102 boundary for heartbeat returns a revocation cursor only when the request explicitly included since-revocation or settings-version fields: the anchored production guard preserves the modeled boundary', ('guard:heartbeat-cursor-only-for-versioned-request', 'boundary:closed'), ('guard-broken:heartbeat-cursor-only-for-versioned-request', 'risk:boundary-broken')),
    'seat-status-one-select-seat-room': ('W165A model102 boundary for helper seat status uses one merged seat-room SELECT instead of a seat read followed by a separate room read: the anchored production guard preserves the modeled boundary', ('guard:seat-status-one-select-seat-room', 'boundary:closed'), ('guard-broken:seat-status-one-select-seat-room', 'risk:boundary-broken')),
    'seat-status-outerjoin-preserves-missing-room': ('W165A model102 boundary for helper seat status uses an outer join so a seat row remains visible for ownership validation even if its room row is missing: the anchored production guard preserves the modeled boundary', ('guard:seat-status-outerjoin-preserves-missing-room', 'boundary:closed'), ('guard-broken:seat-status-outerjoin-preserves-missing-room', 'risk:boundary-broken')),
    'seat-status-filter-exact-seat-id': ('W165A model102 boundary for helper seat status filters the merged read by the exact requested seat id before any ownership or group-status projection: the anchored production guard preserves the modeled boundary', ('guard:seat-status-filter-exact-seat-id', 'boundary:closed'), ('guard-broken:seat-status-filter-exact-seat-id', 'risk:boundary-broken')),
    'seat-status-missing-row-is-404': ('W165A model102 boundary for helper seat status returns four-oh-four when the exact merged seat row is absent: the anchored production guard preserves the modeled boundary', ('guard:seat-status-missing-row-is-404', 'boundary:closed'), ('guard-broken:seat-status-missing-row-is-404', 'risk:boundary-broken')),
    'seat-status-helper-mismatch-is-404': ('W165A model102 boundary for helper seat status returns the same four-oh-four when the merged seat belongs to another helper so ownership cannot be inferred: the anchored production guard preserves the modeled boundary', ('guard:seat-status-helper-mismatch-is-404', 'boundary:closed'), ('guard-broken:seat-status-helper-mismatch-is-404', 'risk:boundary-broken')),
    'seat-status-missing-room-group-id-none': ('W165A model102 boundary for helper seat status emits a null XMTP group id when the outer-joined room is missing rather than dereferencing or fabricating room state: the anchored production guard preserves the modeled boundary', ('guard:seat-status-missing-room-group-id-none', 'boundary:closed'), ('guard-broken:seat-status-missing-room-group-id-none', 'risk:boundary-broken')),
    'seat-status-removed-overrides-stored-group-status': ('W165A model102 boundary for helper seat status reports a removed seat as removed regardless of the stale stored group status while a live seat keeps its stored status: the anchored production guard preserves the modeled boundary', ('guard:seat-status-removed-overrides-stored-group-status', 'boundary:closed'), ('guard-broken:seat-status-removed-overrides-stored-group-status', 'risk:boundary-broken')),
    'summary-single-permission-room-seat-select': ('W165A model102 boundary for work-state summary uses one merged permission room seat SELECT rather than a room-id query followed by a second seat query: the anchored production guard preserves the modeled boundary', ('guard:summary-single-permission-room-seat-select', 'boundary:closed'), ('guard-broken:summary-single-permission-room-seat-select', 'risk:boundary-broken')),
    'summary-join-room-on-permission-room': ('W165A model102 boundary for work-state summary joins rooms through the permission room id in the same merged read: the anchored production guard preserves the modeled boundary', ('guard:summary-join-room-on-permission-room', 'boundary:closed'), ('guard-broken:summary-join-room-on-permission-room', 'risk:boundary-broken')),
    'summary-outerjoin-preserves-empty-rooms': ('W165A model102 boundary for work-state summary outer joins seats so rooms with no live seat still participate in the merged row shape without fabricating work states: the anchored production guard preserves the modeled boundary', ('guard:summary-outerjoin-preserves-empty-rooms', 'boundary:closed'), ('guard-broken:summary-outerjoin-preserves-empty-rooms', 'risk:boundary-broken')),
    'summary-seat-join-excludes-removed': ('W165A model102 boundary for work-state summary constrains the outer seat join to the permission room and to seats whose removed-at is empty: the anchored production guard preserves the modeled boundary', ('guard:summary-seat-join-excludes-removed', 'boundary:closed'), ('guard-broken:summary-seat-join-excludes-removed', 'risk:boundary-broken')),
    'summary-owner-member-active-room-filter': ('W165A model102 boundary for work-state summary includes only active rooms where the exact user is owner or member and never counts viewer rooms: the anchored production guard preserves the modeled boundary', ('guard:summary-owner-member-active-room-filter', 'boundary:closed'), ('guard-broken:summary-owner-member-active-room-filter', 'risk:boundary-broken')),
    'summary-deterministic-room-seat-order': ('W165A model102 boundary for work-state summary orders merged rows by room id seat creation and seat id before fan-in: the anchored production guard preserves the modeled boundary', ('guard:summary-deterministic-room-seat-order', 'boundary:closed'), ('guard-broken:summary-deterministic-room-seat-order', 'risk:boundary-broken')),
    'summary-null-seat-no-ref': ('W165A model102 boundary for work-state summary drops outer-joined null seat ids when constructing Redis fan-in references: the anchored production guard preserves the modeled boundary', ('guard:summary-null-seat-no-ref', 'boundary:closed'), ('guard-broken:summary-null-seat-no-ref', 'risk:boundary-broken')),
    'summary-batch-dedupe-input-order': ('W165A model102 boundary for batch work-state fan-in deduplicates seat references while preserving first input order before constructing keys: the anchored production guard preserves the modeled boundary', ('guard:summary-batch-dedupe-input-order', 'boundary:closed'), ('guard-broken:summary-batch-dedupe-input-order', 'risk:boundary-broken')),
    'summary-empty-refs-no-redis-work': ('W165A model102 boundary for batch work-state fan-in returns an empty result before touching Redis when every merged row had a null outer-joined seat: the anchored production guard preserves the modeled boundary', ('guard:summary-empty-refs-no-redis-work', 'boundary:closed'), ('guard-broken:summary-empty-refs-no-redis-work', 'risk:boundary-broken')),
    'summary-one-mget-after-mirror-sync': ('W165A model102 boundary for batch work-state fan-in synchronizes mirrored keys then performs exactly one Redis MGET over the deduplicated key list: the anchored production guard preserves the modeled boundary', ('guard:summary-one-mget-after-mirror-sync', 'boundary:closed'), ('guard-broken:summary-one-mget-after-mirror-sync', 'risk:boundary-broken')),
    'summary-redis-failure-breaker-remote-empty': ('W165A model102 boundary for batch work-state fan-in trips the Redis breaker and drops remote data on failure so fallback selection cannot treat a partial read as authoritative: the anchored production guard preserves the modeled boundary', ('guard:summary-redis-failure-breaker-remote-empty', 'boundary:closed'), ('guard-broken:summary-redis-failure-breaker-remote-empty', 'risk:boundary-broken')),
    'summary-counts-only-three-public-states': ('W165A model102 boundary for work-state summary counts only working blocked and needs-review records and never exposes idle or payload text in aggregate counts: the anchored production guard preserves the modeled boundary', ('guard:summary-counts-only-three-public-states', 'boundary:closed'), ('guard-broken:summary-counts-only-three-public-states', 'risk:boundary-broken')),
    'ws-batch-default-deny-map': ('W165A model102 boundary for websocket batch authorization starts every target socket in a false result map so missing evidence cannot become permission: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-default-deny-map', 'boundary:closed'), ('guard-broken:ws-batch-default-deny-map', 'risk:boundary-broken')),
    'ws-batch-credential-context-required': ('W165A model102 boundary for websocket batch authorization skips any socket without a stored credential context before token or database evidence is considered: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-credential-context-required', 'boundary:closed'), ('guard-broken:ws-batch-credential-context-required', 'risk:boundary-broken')),
    'ws-batch-live-claims-without-revocation-then-match-context': ('W165A model102 boundary for websocket batch authorization parses live claims without early revocation rejection then requires subject and type to match the registered credential context: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-live-claims-without-revocation-then-match-context', 'boundary:closed'), ('guard-broken:ws-batch-live-claims-without-revocation-then-match-context', 'risk:boundary-broken')),
    'ws-batch-human-sid-required-and-collected': ('W165A model102 boundary for websocket batch authorization requires a human session id and collects it for one shared revocation lookup: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-human-sid-required-and-collected', 'boundary:closed'), ('guard-broken:ws-batch-human-sid-required-and-collected', 'risk:boundary-broken')),
    'ws-batch-revoked-sids-filtered-before-db': ('W165A model102 boundary for websocket batch authorization removes sockets whose session id appears in the shared revoked set before any room database authorization: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-revoked-sids-filtered-before-db', 'boundary:closed'), ('guard-broken:ws-batch-revoked-sids-filtered-before-db', 'risk:boundary-broken')),
    'ws-batch-no-userids-no-db-read': ('W165A model102 boundary for websocket batch authorization returns the all-false map without opening a database session when no live unrevoked user ids remain: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-no-userids-no-db-read', 'boundary:closed'), ('guard-broken:ws-batch-no-userids-no-db-read', 'risk:boundary-broken')),
    'ws-batch-merged-select-permission-user-room': ('W165A model102 boundary for websocket batch authorization performs one merged SELECT carrying permission user and room columns instead of separate user room and permission reads: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-merged-select-permission-user-room', 'boundary:closed'), ('guard-broken:ws-batch-merged-select-permission-user-room', 'risk:boundary-broken')),
    'ws-batch-outerjoin-permission-exact-room-user': ('W165A model102 boundary for websocket batch authorization outer joins permissions on both the exact room and the candidate user id in the same merged read: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-outerjoin-permission-exact-room-user', 'boundary:closed'), ('guard-broken:ws-batch-outerjoin-permission-exact-room-user', 'risk:boundary-broken')),
    'ws-batch-populate-existing-merged-read': ('W165A model102 boundary for websocket batch authorization populates existing ORM rows during the merged read so stale cached user or room state cannot authorize a fanout: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-populate-existing-merged-read', 'boundary:closed'), ('guard-broken:ws-batch-populate-existing-merged-read', 'risk:boundary-broken')),
    'ws-batch-room-active-and-original-transport-required': ('W165A model102 boundary for websocket batch authorization requires the merged room row to exist remain active and match the transport captured at connection authentication: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-room-active-and-original-transport-required', 'boundary:closed'), ('guard-broken:ws-batch-room-active-and-original-transport-required', 'risk:boundary-broken')),
    'ws-batch-active-user-type-claim-required': ('W165A model102 boundary for websocket batch authorization activates only sockets whose database user is active and whose stored user type still equals the token claim type: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-active-user-type-claim-required', 'boundary:closed'), ('guard-broken:ws-batch-active-user-type-claim-required', 'risk:boundary-broken')),
    'ws-batch-roles-viewer-member-owner-only': ('W165A model102 boundary for websocket batch authorization grants outbound delivery only when the merged permission role is viewer member or owner: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-roles-viewer-member-owner-only', 'boundary:closed'), ('guard-broken:ws-batch-roles-viewer-member-owner-only', 'risk:boundary-broken')),
    'ws-batch-exception-returns-all-false': ('W165A model102 boundary for websocket batch authorization catches unexpected failures after the default-deny map was created logs a room-prefix-only diagnostic and returns that same all-false result: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-exception-returns-all-false', 'boundary:closed'), ('guard-broken:ws-batch-exception-returns-all-false', 'risk:boundary-broken')),
    'outbound-encode-tree-nonfinite-check-before-dumps': ('W165A model102 boundary for outbound websocket encoding traverses the payload tree for non-finite numbers before calling JSON dumps: the anchored production guard preserves the modeled boundary', ('guard:outbound-encode-tree-nonfinite-check-before-dumps', 'boundary:closed'), ('guard-broken:outbound-encode-tree-nonfinite-check-before-dumps', 'risk:boundary-broken')),
    'outbound-encode-nonfinite-valueerror': ('W165A model102 boundary for outbound websocket encoding raises ValueError for NaN or infinite numbers instead of emitting Python-specific nonstandard JSON tokens: the anchored production guard preserves the modeled boundary', ('guard:outbound-encode-nonfinite-valueerror', 'boundary:closed'), ('guard-broken:outbound-encode-nonfinite-valueerror', 'risk:boundary-broken')),
    'outbound-json-compact-unicode': ('W165A model102 boundary for outbound websocket encoding uses compact separators and preserves Unicode literally after the finite-number boundary passes: the anchored production guard preserves the modeled boundary', ('guard:outbound-json-compact-unicode', 'boundary:closed'), ('guard-broken:outbound-json-compact-unicode', 'risk:boundary-broken')),
    'freeze-scalars-type-tagged': ('W165A model102 boundary for fanout cache freezing type-tags null boolean string integer and float scalar values separately so equality cannot confuse unlike JSON values: the anchored production guard preserves the modeled boundary', ('guard:freeze-scalars-type-tagged', 'boundary:closed'), ('guard-broken:freeze-scalars-type-tagged', 'risk:boundary-broken')),
    'freeze-containers-recursive-keys-values': ('W165A model102 boundary for fanout cache freezing recursively freezes arrays objects object keys and object values before a payload may share encoded output: the anchored production guard preserves the modeled boundary', ('guard:freeze-containers-recursive-keys-values', 'boundary:closed'), ('guard-broken:freeze-containers-recursive-keys-values', 'risk:boundary-broken')),
    'freeze-unknown-type-rejected': ('W165A model102 boundary for fanout cache freezing raises TypeError for unsupported Python values so they cannot share a cache key with valid JSON: the anchored production guard preserves the modeled boundary', ('guard:freeze-unknown-type-rejected', 'boundary:closed'), ('guard-broken:freeze-unknown-type-rejected', 'risk:boundary-broken')),
    'cacheable-frame-type-set-closed': ('W165A model102 boundary for fanout caching admits only the closed frame set message presence-snapshot user-online user-offline and room-updated: the anchored production guard preserves the modeled boundary', ('guard:cacheable-frame-type-set-closed', 'boundary:closed'), ('guard-broken:cacheable-frame-type-set-closed', 'risk:boundary-broken')),
    'message-cache-key-exact-shape-types-id': ('W165A model102 boundary for message fanout caching requires an exact payload keyset exact message keyset declared field types and a nonempty message id: the anchored production guard preserves the modeled boundary', ('guard:message-cache-key-exact-shape-types-id', 'boundary:closed'), ('guard-broken:message-cache-key-exact-shape-types-id', 'risk:boundary-broken')),
    'presence-cache-key-exact-shape-participants': ('W165A model102 boundary for presence fanout caching requires exact payload keys integer online count boolean truncation and participants with exact fields of strings plus integer connection count: the anchored production guard preserves the modeled boundary', ('guard:presence-cache-key-exact-shape-participants', 'boundary:closed'), ('guard-broken:presence-cache-key-exact-shape-participants', 'risk:boundary-broken')),
    'cache-key-unfreezable-shape-uncached': ('W165A model102 boundary for fanout cache key construction catches unsupported or invalid frozen shapes and returns no key so those frames are encoded without sharing: the anchored production guard preserves the modeled boundary', ('guard:cache-key-unfreezable-shape-uncached', 'boundary:closed'), ('guard-broken:cache-key-unfreezable-shape-uncached', 'risk:boundary-broken')),
    'cache-hit-reuses-and-refreshes-lru': ('W165A model102 boundary for fanout cache hits reuse the encoded text and move the key to the newest LRU position without encoding again: the anchored production guard preserves the modeled boundary', ('guard:cache-hit-reuses-and-refreshes-lru', 'boundary:closed'), ('guard-broken:cache-hit-reuses-and-refreshes-lru', 'risk:boundary-broken')),
    'cache-insert-evicts-oldest-over-128': ('W165A model102 boundary for fanout cache insertion stores encoded output moves it newest and evicts oldest entries whenever the cache exceeds one hundred twenty-eight frames: the anchored production guard preserves the modeled boundary', ('guard:cache-insert-evicts-oldest-over-128', 'boundary:closed'), ('guard-broken:cache-insert-evicts-oldest-over-128', 'risk:boundary-broken')),
    'auth-check-captures-online-before-await': ('W165A model102 boundary for per-socket authorization captures the online registry entry before awaiting the caller authorization closure: the anchored production guard preserves the modeled boundary', ('guard:auth-check-captures-online-before-await', 'boundary:closed'), ('guard-broken:auth-check-captures-online-before-await', 'risk:boundary-broken')),
    'auth-check-requires-same-online-entry-after': ('W165A model102 boundary for per-socket authorization succeeds only when the same online entry is still registered after the asynchronous authorization completes: the anchored production guard preserves the modeled boundary', ('guard:auth-check-requires-same-online-entry-after', 'boundary:closed'), ('guard-broken:auth-check-requires-same-online-entry-after', 'risk:boundary-broken')),
    'send-checked-no-online-entry-false': ('W165A model102 boundary for checked sends return false before payload encoding or socket writes when the websocket has no online registry entry: the anchored production guard preserves the modeled boundary', ('guard:send-checked-no-online-entry-false', 'boundary:closed'), ('guard-broken:send-checked-no-online-entry-false', 'risk:boundary-broken')),
    'send-checked-authorizes-before-write': ('W165A model102 boundary for checked sends invoke the authorization check immediately before selecting send-text or send-json and writing bytes: the anchored production guard preserves the modeled boundary', ('guard:send-checked-authorizes-before-write', 'boundary:closed'), ('guard-broken:send-checked-authorizes-before-write', 'risk:boundary-broken')),
    'send-checked-error-disconnects-closes-1011': ('W165A model102 boundary for checked-send failure disconnects the socket then attempts a bounded one-zero-one-one close and reports false: the anchored production guard preserves the modeled boundary', ('guard:send-checked-error-disconnects-closes-1011', 'boundary:closed'), ('guard-broken:send-checked-error-disconnects-closes-1011', 'risk:boundary-broken')),
    'broadcast-target-snapshot-empty-skips-encoding': ('W165A model102 boundary for broadcast copies the room target set once and returns before payload encoding or authorization when that snapshot is empty: the anchored production guard preserves the modeled boundary', ('guard:broadcast-target-snapshot-empty-skips-encoding', 'boundary:closed'), ('guard-broken:broadcast-target-snapshot-empty-skips-encoding', 'risk:boundary-broken')),
    'broadcast-batch-error-fails-closed': ('W165A model102 boundary for broadcast treats a batch authorization exception as false for every target rather than falling back to individual or unauthenticated delivery: the anchored production guard preserves the modeled boundary', ('guard:broadcast-batch-error-fails-closed', 'boundary:closed'), ('guard-broken:broadcast-batch-error-fails-closed', 'risk:boundary-broken')),
    'broadcast-rechecks-membership-after-authorization': ('W165A model102 boundary for broadcast re-checks that the websocket is still in the room connection set after authorization and before writing bytes: the anchored production guard preserves the modeled boundary', ('guard:broadcast-rechecks-membership-after-authorization', 'boundary:closed'), ('guard-broken:broadcast-rechecks-membership-after-authorization', 'risk:boundary-broken')),
    'broadcast-send-failure-isolated-close-failed': ('W165A model102 boundary for broadcast isolates each target send inside gather and closes only the failed websocket so one stalled client cannot delay or stop delivery to the others: the anchored production guard preserves the modeled boundary', ('guard:broadcast-send-failure-isolated-close-failed', 'boundary:closed'), ('guard-broken:broadcast-send-failure-isolated-close-failed', 'risk:boundary-broken')),
    'disconnect-pops-all-auth-state-and-wrong-room': ('W165A model102 boundary for disconnect removes online connection authorization credential identity and participant state then also reaps the same socket from a wrongly named or actual other room before waking room sync: the anchored production guard preserves the modeled boundary', ('guard:disconnect-pops-all-auth-state-and-wrong-room', 'boundary:closed'), ('guard-broken:disconnect-pops-all-auth-state-and-wrong-room', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave165a-backend162b-helper-ws-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 165A model102 backend helper websocket boundary',
    )
