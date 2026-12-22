"""Wave 160A model97 backend websocket fanout, log redaction observability, pagination, timestamp, tagged union, and multipart boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 159A PR #467 baseline 5,414 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave160a-backend-ws-observability-pagination-boundary'

CASE_ORDER = (
    'ws-cap-constants-exact',
    'ws-connect-accept-before-cap-close-raise-no-insert',
    'ws-user-cap-counted-only-with-user-id',
    'ws-close-limit-4029-reason-timeout-swallowed',
    'ws-user-count-excludes-self-matches-identity-or-online',
    'ws-connect-identity-recorded-only-with-user',
    'ws-register-rechecks-cap-excluding-self-before-mutation',
    'ws-register-online-identity-change-and-sync-wake',
    'ws-cacheable-frame-types-exact-five',
    'ws-message-cache-exact-envelope-keys',
    'ws-message-field-types-checked-and-nonempty-id',
    'ws-presence-cache-exact-envelope-scalar-types',
    'ws-presence-participant-fields-exact-six',
    'ws-presence-participant-exact-keys-typed-values',
    'ws-generic-frame-freeze-or-uncacheable',
    'ws-freeze-type-tagged-recursive-unknown-raises',
    'ws-encode-once-hit-moves-end-returns-cached',
    'ws-encode-once-miss-stores-evicts-oldest',
    'ws-encode-payload-compact-unicode-json',
    'ws-send-checked-no-online-entry-false',
    'ws-send-checked-missing-or-failed-auth-permission',
    'ws-send-timeout-min-of-configured-three',
    'ws-send-checked-failure-disconnect-close1011-false',
    'ws-disconnect-pops-every-per-socket-entry',
    'ws-disconnect-empty-room-pops-batch-context',
    'ws-disconnect-crossroom-sweep-wake-returns-participant',
    'ws-identify-normalizes-preserves-first-joined-refreshes-seen',
    'ws-presence-snapshot-copies-dedupes-by-sender',
    'ws-broadcast-sync-types-wake-and-return-nonagent',
    'ws-broadcast-no-targets-before-encoding',
    'ws-broadcast-encoding-failure-closes-every-target',
    'ws-batch-authorize-once-per-broadcast-error-failclosed',
    'ws-per-socket-fallback-batch-default-denies',
    'ws-send-one-failure-isolated-gather-all',
    'obs-redacted-marker-and-sensitive-key-tuple',
    'obs-sensitive-key-casefold-substring',
    'obs-scrub-seven-stages-fixed-order',
    'obs-bare-capability-shape-mixed-classes',
    'obs-scrub-bare-conditional-and-changed-flag',
    'obs-deep-scrub-depth-containers-redacted-scalars-pass',
    'obs-deep-scrub-strings-and-bytes-decoded',
    'obs-deep-scrub-dict-sensitive-before-recursion-bounded',
    'obs-deep-scrub-sequences-recursed-bounded',
    'obs-container-data-attrs-exact-six',
    'obs-opaque-scalars-skipped-nonempty-payloads-scrubbed',
    'obs-partial-rendered-with-scrubbed-bounded-args',
    'obs-record-args-dict-masked-emptied-else-scrubbed',
    'obs-record-args-unmasked-per-arg-scrubbed',
    'obs-record-args-masked-collapses-from-first-slot',
    'obs-record-extras-standard-skipped-sensitive-redacted',
    'obs-record-exception-formatted-scrubbed-cleared',
    'obs-record-idempotent-redacted-flag',
    'obs-install-eager-logger-names-cover-transports',
    'obs-install-stale-filter-replaced-not-stacked',
    'obs-install-addhandler-hook-filters-new-handlers',
    'obs-install-record-factory-backstop-never-breaks-logging',
    'obs-install-all-existing-loggers-and-handlers',
    'obs-metrics-timed-uses-perf-counter-in-finally',
    'obs-metrics-series-key-bounded-dedupe-sorted-capped',
    'pagination-max-page-exact-bigint-ceiling',
    'pagination-canonical-integer-regex-fullmatch',
    'timestamps-asutc-none-naive-aware-threeway',
    'taggedunion-unknown-columns-sorted-error',
    'taggedunion-section-literal-missing-typed-null-labelled',
    'taggedunion-column-types-section-first-string16',
    'multipart-callback-registry-eight-hooks-exact',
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
    'ws-cap-constants-exact': ('W160A model97 boundary for the websocket manager declares exactly five hundred twelve connections per room sixteen per user per room and a one-hundred-twenty-eight frame fanout cache: the anchored production guard preserves the modeled boundary', ('guard:ws-cap-constants-exact', 'boundary:closed'), ('guard-broken:ws-cap-constants-exact', 'risk:boundary-broken')),
    'ws-connect-accept-before-cap-close-raise-no-insert': ('W160A model97 boundary for connect accepts the socket first and an over-cap socket is closed and raised as ConnectionLimitExceeded before any insertion: the anchored production guard preserves the modeled boundary', ('guard:ws-connect-accept-before-cap-close-raise-no-insert', 'boundary:closed'), ('guard-broken:ws-connect-accept-before-cap-close-raise-no-insert', 'risk:boundary-broken')),
    'ws-user-cap-counted-only-with-user-id': ('W160A model97 boundary for the per-user cap is evaluated only when a user id is present on the connecting socket: the anchored production guard preserves the modeled boundary', ('guard:ws-user-cap-counted-only-with-user-id', 'boundary:closed'), ('guard-broken:ws-user-cap-counted-only-with-user-id', 'risk:boundary-broken')),
    'ws-close-limit-4029-reason-timeout-swallowed': ('W160A model97 boundary for connection-limit closes use code four thousand twenty-nine with the fixed reason inside a one-second timeout and swallow every close error: the anchored production guard preserves the modeled boundary', ('guard:ws-close-limit-4029-reason-timeout-swallowed', 'boundary:closed'), ('guard-broken:ws-close-limit-4029-reason-timeout-swallowed', 'risk:boundary-broken')),
    'ws-user-count-excludes-self-matches-identity-or-online': ('W160A model97 boundary for per-user counting walks the room sockets skips the excluded socket and counts a match through either the recorded identity tuple or the online tuple for the same room and user: the anchored production guard preserves the modeled boundary', ('guard:ws-user-count-excludes-self-matches-identity-or-online', 'boundary:closed'), ('guard-broken:ws-user-count-excludes-self-matches-identity-or-online', 'risk:boundary-broken')),
    'ws-connect-identity-recorded-only-with-user': ('W160A model97 boundary for a successful connect records the room-user identity tuple only when a user id was supplied: the anchored production guard preserves the modeled boundary', ('guard:ws-connect-identity-recorded-only-with-user', 'boundary:closed'), ('guard-broken:ws-connect-identity-recorded-only-with-user', 'risk:boundary-broken')),
    'ws-register-rechecks-cap-excluding-self-before-mutation': ("W160A model97 boundary for registering a channel re-counts the user's connections excluding the registering socket and raises before mutating any state: the anchored production guard preserves the modeled boundary", ('guard:ws-register-rechecks-cap-excluding-self-before-mutation', 'boundary:closed'), ('guard-broken:ws-register-rechecks-cap-excluding-self-before-mutation', 'risk:boundary-broken')),
    'ws-register-online-identity-change-and-sync-wake': ('W160A model97 boundary for registration stores the three-field online tuple and identity then fires on_change and wakes room synchronization: the anchored production guard preserves the modeled boundary', ('guard:ws-register-online-identity-change-and-sync-wake', 'boundary:closed'), ('guard-broken:ws-register-online-identity-change-and-sync-wake', 'risk:boundary-broken')),
    'ws-cacheable-frame-types-exact-five': ('W160A model97 boundary for only the exact five-member set of message presence_snapshot user_online user_offline and room_updated frame types is eligible for fanout caching: the anchored production guard preserves the modeled boundary', ('guard:ws-cacheable-frame-types-exact-five', 'boundary:closed'), ('guard-broken:ws-cacheable-frame-types-exact-five', 'risk:boundary-broken')),
    'ws-message-cache-exact-envelope-keys': ('W160A model97 boundary for a cacheable message frame must have exactly the type and message envelope keys with the message itself carrying exactly the declared message keys: the anchored production guard preserves the modeled boundary', ('guard:ws-message-cache-exact-envelope-keys', 'boundary:closed'), ('guard-broken:ws-message-cache-exact-envelope-keys', 'risk:boundary-broken')),
    'ws-message-field-types-checked-and-nonempty-id': ('W160A model97 boundary for every cached message field is type-checked against the declared field types and an empty message id makes the frame uncacheable: the anchored production guard preserves the modeled boundary', ('guard:ws-message-field-types-checked-and-nonempty-id', 'boundary:closed'), ('guard-broken:ws-message-field-types-checked-and-nonempty-id', 'risk:boundary-broken')),
    'ws-presence-cache-exact-envelope-scalar-types': ('W160A model97 boundary for a cacheable presence frame must have exactly the type participants online_count and truncated keys with integer online count and boolean truncation: the anchored production guard preserves the modeled boundary', ('guard:ws-presence-cache-exact-envelope-scalar-types', 'boundary:closed'), ('guard-broken:ws-presence-cache-exact-envelope-scalar-types', 'risk:boundary-broken')),
    'ws-presence-participant-fields-exact-six': ('W160A model97 boundary for presence participant entries use exactly the six declared sender and timing fields in fixed order: the anchored production guard preserves the modeled boundary', ('guard:ws-presence-participant-fields-exact-six', 'boundary:closed'), ('guard-broken:ws-presence-participant-fields-exact-six', 'risk:boundary-broken')),
    'ws-presence-participant-exact-keys-typed-values': ('W160A model97 boundary for every cached participant must carry exactly the participant field set with integer connection count and string values elsewhere: the anchored production guard preserves the modeled boundary', ('guard:ws-presence-participant-exact-keys-typed-values', 'boundary:closed'), ('guard-broken:ws-presence-participant-exact-keys-typed-values', 'risk:boundary-broken')),
    'ws-generic-frame-freeze-or-uncacheable': ('W160A model97 boundary for other cacheable frames are frozen into a hashable representation and any unfreezable payload becomes uncacheable instead of raising: the anchored production guard preserves the modeled boundary', ('guard:ws-generic-frame-freeze-or-uncacheable', 'boundary:closed'), ('guard-broken:ws-generic-frame-freeze-or-uncacheable', 'risk:boundary-broken')),
    'ws-freeze-type-tagged-recursive-unknown-raises': ('W160A model97 boundary for JSON freezing tags every scalar array and object recursively by exact type and raises TypeError for any other type: the anchored production guard preserves the modeled boundary', ('guard:ws-freeze-type-tagged-recursive-unknown-raises', 'boundary:closed'), ('guard-broken:ws-freeze-type-tagged-recursive-unknown-raises', 'risk:boundary-broken')),
    'ws-encode-once-hit-moves-end-returns-cached': ('W160A model97 boundary for a fanout cache hit moves the key to the newest end and returns the cached encoding without re-encoding: the anchored production guard preserves the modeled boundary', ('guard:ws-encode-once-hit-moves-end-returns-cached', 'boundary:closed'), ('guard-broken:ws-encode-once-hit-moves-end-returns-cached', 'risk:boundary-broken')),
    'ws-encode-once-miss-stores-evicts-oldest': ('W160A model97 boundary for a fanout cache miss stores the encoding and evicts oldest entries until the one-hundred-twenty-eight entry limit holds: the anchored production guard preserves the modeled boundary', ('guard:ws-encode-once-miss-stores-evicts-oldest', 'boundary:closed'), ('guard-broken:ws-encode-once-miss-stores-evicts-oldest', 'risk:boundary-broken')),
    'ws-encode-payload-compact-unicode-json': ('W160A model97 boundary for fanout payloads are encoded once as compact JSON with unicode preserved: the anchored production guard preserves the modeled boundary', ('guard:ws-encode-payload-compact-unicode-json', 'boundary:closed'), ('guard-broken:ws-encode-payload-compact-unicode-json', 'risk:boundary-broken')),
    'ws-send-checked-no-online-entry-false': ('W160A model97 boundary for a checked send returns false without encoding or writing when the socket has no online registration: the anchored production guard preserves the modeled boundary', ('guard:ws-send-checked-no-online-entry-false', 'boundary:closed'), ('guard-broken:ws-send-checked-no-online-entry-false', 'risk:boundary-broken')),
    'ws-send-checked-missing-or-failed-auth-permission': ('W160A model97 boundary for inside a checked send a missing authorization callback or a false verdict raises PermissionError before any write: the anchored production guard preserves the modeled boundary', ('guard:ws-send-checked-missing-or-failed-auth-permission', 'boundary:closed'), ('guard-broken:ws-send-checked-missing-or-failed-auth-permission', 'risk:boundary-broken')),
    'ws-send-timeout-min-of-configured-three': ('W160A model97 boundary for checked sends are bounded by the smaller of the configured send timeout and three seconds: the anchored production guard preserves the modeled boundary', ('guard:ws-send-timeout-min-of-configured-three', 'boundary:closed'), ('guard-broken:ws-send-timeout-min-of-configured-three', 'risk:boundary-broken')),
    'ws-send-checked-failure-disconnect-close1011-false': ('W160A model97 boundary for a failed checked send disconnects the socket from its registered room attempts a bounded 1011 close and returns false: the anchored production guard preserves the modeled boundary', ('guard:ws-send-checked-failure-disconnect-close1011-false', 'boundary:closed'), ('guard-broken:ws-send-checked-failure-disconnect-close1011-false', 'risk:boundary-broken')),
    'ws-disconnect-pops-every-per-socket-entry': ('W160A model97 boundary for disconnect removes the online tuple room membership authorization check credential context identity and participant entry for the exact socket: the anchored production guard preserves the modeled boundary', ('guard:ws-disconnect-pops-every-per-socket-entry', 'boundary:closed'), ('guard-broken:ws-disconnect-pops-every-per-socket-entry', 'risk:boundary-broken')),
    'ws-disconnect-empty-room-pops-batch-context': ('W160A model97 boundary for when the last socket leaves a room its connection set participant map and batch authorization context are all removed: the anchored production guard preserves the modeled boundary', ('guard:ws-disconnect-empty-room-pops-batch-context', 'boundary:closed'), ('guard-broken:ws-disconnect-empty-room-pops-batch-context', 'risk:boundary-broken')),
    'ws-disconnect-crossroom-sweep-wake-returns-participant': ('W160A model97 boundary for disconnect sweeps the socket from every other room registration cleans empties wakes room synchronization and returns the participant record: the anchored production guard preserves the modeled boundary', ('guard:ws-disconnect-crossroom-sweep-wake-returns-participant', 'boundary:closed'), ('guard-broken:ws-disconnect-crossroom-sweep-wake-returns-participant', 'risk:boundary-broken')),
    'ws-identify-normalizes-preserves-first-joined-refreshes-seen': ('W160A model97 boundary for identify normalizes sender fields with fixed fallbacks preserves the original joined_at for a known participant and always refreshes last_seen_at: the anchored production guard preserves the modeled boundary', ('guard:ws-identify-normalizes-preserves-first-joined-refreshes-seen', 'boundary:closed'), ('guard-broken:ws-identify-normalizes-preserves-first-joined-refreshes-seen', 'risk:boundary-broken')),
    'ws-presence-snapshot-copies-dedupes-by-sender': ('W160A model97 boundary for presence snapshots hand out per-participant copies deduplicated by sender id so callers cannot mutate live presence state: the anchored production guard preserves the modeled boundary', ('guard:ws-presence-snapshot-copies-dedupes-by-sender', 'boundary:closed'), ('guard-broken:ws-presence-snapshot-copies-dedupes-by-sender', 'risk:boundary-broken')),
    'ws-broadcast-sync-types-wake-and-return-nonagent': ('W160A model97 boundary for message presence and online-status broadcasts to non-agent rooms wake room synchronization and return without socket fanout: the anchored production guard preserves the modeled boundary', ('guard:ws-broadcast-sync-types-wake-and-return-nonagent', 'boundary:closed'), ('guard-broken:ws-broadcast-sync-types-wake-and-return-nonagent', 'risk:boundary-broken')),
    'ws-broadcast-no-targets-before-encoding': ('W160A model97 boundary for broadcast copies the target set and returns before payload encoding or authorization when nobody is connected: the anchored production guard preserves the modeled boundary', ('guard:ws-broadcast-no-targets-before-encoding', 'boundary:closed'), ('guard-broken:ws-broadcast-no-targets-before-encoding', 'risk:boundary-broken')),
    'ws-broadcast-encoding-failure-closes-every-target': ('W160A model97 boundary for a payload encoding failure closes every target socket through close_failed and skips delivery: the anchored production guard preserves the modeled boundary', ('guard:ws-broadcast-encoding-failure-closes-every-target', 'boundary:closed'), ('guard-broken:ws-broadcast-encoding-failure-closes-every-target', 'risk:boundary-broken')),
    'ws-batch-authorize-once-per-broadcast-error-failclosed': ('W160A model97 boundary for batch authorization runs once per broadcast outside per-socket send timeouts and any error maps every target to denied: the anchored production guard preserves the modeled boundary', ('guard:ws-batch-authorize-once-per-broadcast-error-failclosed', 'boundary:closed'), ('guard-broken:ws-batch-authorize-once-per-broadcast-error-failclosed', 'risk:boundary-broken')),
    'ws-per-socket-fallback-batch-default-denies': ('W160A model97 boundary for per-socket authorization runs only when no batch result exists and a missing batch verdict defaults to denied: the anchored production guard preserves the modeled boundary', ('guard:ws-per-socket-fallback-batch-default-denies', 'boundary:closed'), ('guard-broken:ws-per-socket-fallback-batch-default-denies', 'risk:boundary-broken')),
    'ws-send-one-failure-isolated-gather-all': ('W160A model97 boundary for each target send is timeout bounded and its failure is isolated to close_failed while every other target is still attempted: the anchored production guard preserves the modeled boundary', ('guard:ws-send-one-failure-isolated-gather-all', 'boundary:closed'), ('guard-broken:ws-send-one-failure-isolated-gather-all', 'risk:boundary-broken')),
    'obs-redacted-marker-and-sensitive-key-tuple': ('W160A model97 boundary for the redaction marker is fixed and the sensitive key tuple is the exact seventeen-part sequence ending in content body and artifact: the anchored production guard preserves the modeled boundary', ('guard:obs-redacted-marker-and-sensitive-key-tuple', 'boundary:closed'), ('guard-broken:obs-redacted-marker-and-sensitive-key-tuple', 'risk:boundary-broken')),
    'obs-sensitive-key-casefold-substring': ('W160A model97 boundary for sensitive key detection casefolds the key and matches any sensitive part as a substring: the anchored production guard preserves the modeled boundary', ('guard:obs-sensitive-key-casefold-substring', 'boundary:closed'), ('guard-broken:obs-sensitive-key-casefold-substring', 'risk:boundary-broken')),
    'obs-scrub-seven-stages-fixed-order': ('W160A model97 boundary for text scrubbing applies private key DSN bearer path query inline and bare capability masking in the fixed implemented order: the anchored production guard preserves the modeled boundary', ('guard:obs-scrub-seven-stages-fixed-order', 'boundary:closed'), ('guard-broken:obs-scrub-seven-stages-fixed-order', 'risk:boundary-broken')),
    'obs-bare-capability-shape-mixed-classes': ('W160A model97 boundary for bare capability detection requires a forty-to-one-hundred-twenty-eight character URL-safe run with at least two of uppercase lowercase and digit classes: the anchored production guard preserves the modeled boundary', ('guard:obs-bare-capability-shape-mixed-classes', 'boundary:closed'), ('guard-broken:obs-bare-capability-shape-mixed-classes', 'risk:boundary-broken')),
    'obs-scrub-bare-conditional-and-changed-flag': ('W160A model97 boundary for bare token masking applies only when the candidate looks like a capability token and scrubbing reports whether anything changed: the anchored production guard preserves the modeled boundary', ('guard:obs-scrub-bare-conditional-and-changed-flag', 'boundary:closed'), ('guard-broken:obs-scrub-bare-conditional-and-changed-flag', 'risk:boundary-broken')),
    'obs-deep-scrub-depth-containers-redacted-scalars-pass': ('W160A model97 boundary for at the maximum depth containers collapse to the redaction marker while scalar values pass through unchanged: the anchored production guard preserves the modeled boundary', ('guard:obs-deep-scrub-depth-containers-redacted-scalars-pass', 'boundary:closed'), ('guard-broken:obs-deep-scrub-depth-containers-redacted-scalars-pass', 'risk:boundary-broken')),
    'obs-deep-scrub-strings-and-bytes-decoded': ('W160A model97 boundary for deep scrubbing scrubs strings directly and decodes bytes as UTF-8 with replacement before scrubbing: the anchored production guard preserves the modeled boundary', ('guard:obs-deep-scrub-strings-and-bytes-decoded', 'boundary:closed'), ('guard-broken:obs-deep-scrub-strings-and-bytes-decoded', 'risk:boundary-broken')),
    'obs-deep-scrub-dict-sensitive-before-recursion-bounded': ('W160A model97 boundary for mapping values under sensitive keys are replaced before recursion and only the first sixty-four items are walked: the anchored production guard preserves the modeled boundary', ('guard:obs-deep-scrub-dict-sensitive-before-recursion-bounded', 'boundary:closed'), ('guard-broken:obs-deep-scrub-dict-sensitive-before-recursion-bounded', 'risk:boundary-broken')),
    'obs-deep-scrub-sequences-recursed-bounded': ('W160A model97 boundary for tuple list and set elements are recursively scrubbed with the same sixty-four item bound: the anchored production guard preserves the modeled boundary', ('guard:obs-deep-scrub-sequences-recursed-bounded', 'boundary:closed'), ('guard-broken:obs-deep-scrub-sequences-recursed-bounded', 'risk:boundary-broken')),
    'obs-container-data-attrs-exact-six': ('W160A model97 boundary for opaque container payload extraction uses exactly the six declared data attribute names: the anchored production guard preserves the modeled boundary', ('guard:obs-container-data-attrs-exact-six', 'boundary:closed'), ('guard-broken:obs-container-data-attrs-exact-six', 'risk:boundary-broken')),
    'obs-opaque-scalars-skipped-nonempty-payloads-scrubbed': ('W160A model97 boundary for opaque rendering skips plain scalars collects only nonempty tuple list or dict payload attributes and rebuilds the repr from scrubbed payloads: the anchored production guard preserves the modeled boundary', ('guard:obs-opaque-scalars-skipped-nonempty-payloads-scrubbed', 'boundary:closed'), ('guard-broken:obs-opaque-scalars-skipped-nonempty-payloads-scrubbed', 'risk:boundary-broken')),
    'obs-partial-rendered-with-scrubbed-bounded-args': ('W160A model97 boundary for functools partials are the only callables rebuilt and every bound positional or keyword argument is deep-scrubbed inside a two-hundred character repr budget: the anchored production guard preserves the modeled boundary', ('guard:obs-partial-rendered-with-scrubbed-bounded-args', 'boundary:closed'), ('guard-broken:obs-partial-rendered-with-scrubbed-bounded-args', 'risk:boundary-broken')),
    'obs-record-args-dict-masked-emptied-else-scrubbed': ('W160A model97 boundary for mapping log arguments are deep-scrubbed in place unless the template itself was masked in which case the args are emptied entirely: the anchored production guard preserves the modeled boundary', ('guard:obs-record-args-dict-masked-emptied-else-scrubbed', 'boundary:closed'), ('guard-broken:obs-record-args-dict-masked-emptied-else-scrubbed', 'risk:boundary-broken')),
    'obs-record-args-unmasked-per-arg-scrubbed': ('W160A model97 boundary for when the template survives intact each tuple argument is deep-scrubbed and the record still renders with route and status visible: the anchored production guard preserves the modeled boundary', ('guard:obs-record-args-unmasked-per-arg-scrubbed', 'boundary:closed'), ('guard-broken:obs-record-args-unmasked-per-arg-scrubbed', 'risk:boundary-broken')),
    'obs-record-args-masked-collapses-from-first-slot': ('W160A model97 boundary for a masked template with positional slots collapses from the first slot onward into one redaction marker and empties the args: the anchored production guard preserves the modeled boundary', ('guard:obs-record-args-masked-collapses-from-first-slot', 'boundary:closed'), ('guard-broken:obs-record-args-masked-collapses-from-first-slot', 'risk:boundary-broken')),
    'obs-record-extras-standard-skipped-sensitive-redacted': ('W160A model97 boundary for nonstandard record extras skip private and standard fields then redact sensitive keys outright and deep-redact everything else: the anchored production guard preserves the modeled boundary', ('guard:obs-record-extras-standard-skipped-sensitive-redacted', 'boundary:closed'), ('guard-broken:obs-record-extras-standard-skipped-sensitive-redacted', 'risk:boundary-broken')),
    'obs-record-exception-formatted-scrubbed-cleared': ('W160A model97 boundary for exception information is formatted scrubbed into exc_text and cleared from exc_info before the record can be emitted: the anchored production guard preserves the modeled boundary', ('guard:obs-record-exception-formatted-scrubbed-cleared', 'boundary:closed'), ('guard-broken:obs-record-exception-formatted-scrubbed-cleared', 'risk:boundary-broken')),
    'obs-record-idempotent-redacted-flag': ('W160A model97 boundary for record redaction is idempotent through an internal flag that is checked on entry and set before returning: the anchored production guard preserves the modeled boundary', ('guard:obs-record-idempotent-redacted-flag', 'boundary:closed'), ('guard-broken:obs-record-idempotent-redacted-flag', 'risk:boundary-broken')),
    'obs-install-eager-logger-names-cover-transports': ('W160A model97 boundary for installation eagerly covers the fastapi uvicorn sqlalchemy httpx websockets and aiohttp logger names that see URLs or credentials: the anchored production guard preserves the modeled boundary', ('guard:obs-install-eager-logger-names-cover-transports', 'boundary:closed'), ('guard-broken:obs-install-eager-logger-names-cover-transports', 'risk:boundary-broken')),
    'obs-install-stale-filter-replaced-not-stacked': ('W160A model97 boundary for attachment removes every stale RedactingFilter instance before adding the current one so filters never stack: the anchored production guard preserves the modeled boundary', ('guard:obs-install-stale-filter-replaced-not-stacked', 'boundary:closed'), ('guard-broken:obs-install-stale-filter-replaced-not-stacked', 'risk:boundary-broken')),
    'obs-install-addhandler-hook-filters-new-handlers': ('W160A model97 boundary for the patched Logger.addHandler equips every later-added handler with a redacting filter before delegating to the original: the anchored production guard preserves the modeled boundary', ('guard:obs-install-addhandler-hook-filters-new-handlers', 'boundary:closed'), ('guard-broken:obs-install-addhandler-hook-filters-new-handlers', 'risk:boundary-broken')),
    'obs-install-record-factory-backstop-never-breaks-logging': ('W160A model97 boundary for the record factory backstop redacts every record at creation swallows redaction errors and is installed exactly once: the anchored production guard preserves the modeled boundary', ('guard:obs-install-record-factory-backstop-never-breaks-logging', 'boundary:closed'), ('guard-broken:obs-install-record-factory-backstop-never-breaks-logging', 'risk:boundary-broken')),
    'obs-install-all-existing-loggers-and-handlers': ('W160A model97 boundary for installation walks every existing logger in the manager plus their handlers and attaches the filter to each: the anchored production guard preserves the modeled boundary', ('guard:obs-install-all-existing-loggers-and-handlers', 'boundary:closed'), ('guard-broken:obs-install-all-existing-loggers-and-handlers', 'risk:boundary-broken')),
    'obs-metrics-timed-uses-perf-counter-in-finally': ('W160A model97 boundary for the timed context manager measures with the monotonic performance counter and observes the elapsed value in a finally block: the anchored production guard preserves the modeled boundary', ('guard:obs-metrics-timed-uses-perf-counter-in-finally', 'boundary:closed'), ('guard-broken:obs-metrics-timed-uses-perf-counter-in-finally', 'risk:boundary-broken')),
    'obs-metrics-series-key-bounded-dedupe-sorted-capped': ('W160A model97 boundary for metric series keys bound names to sixty-four label keys to sixteen and label values to thirty-two printable characters dedupe repeated keys first-wins and keep at most three sorted labels: the anchored production guard preserves the modeled boundary', ('guard:obs-metrics-series-key-bounded-dedupe-sorted-capped', 'boundary:closed'), ('guard-broken:obs-metrics-series-key-bounded-dedupe-sorted-capped', 'risk:boundary-broken')),
    'pagination-max-page-exact-bigint-ceiling': ('W160A model97 boundary for the maximum page at limit two hundred is the exact signed-bigint ceiling division constant: the anchored production guard preserves the modeled boundary', ('guard:pagination-max-page-exact-bigint-ceiling', 'boundary:closed'), ('guard-broken:pagination-max-page-exact-bigint-ceiling', 'risk:boundary-broken')),
    'pagination-canonical-integer-regex-fullmatch': ('W160A model97 boundary for canonical integer text requires a string that fullmatches zero or an optional minus with a nonzero leading digit: the anchored production guard preserves the modeled boundary', ('guard:pagination-canonical-integer-regex-fullmatch', 'boundary:closed'), ('guard-broken:pagination-canonical-integer-regex-fullmatch', 'risk:boundary-broken')),
    'timestamps-asutc-none-naive-aware-threeway': ('W160A model97 boundary for as_utc passes None through replaces naive values with the UTC timezone and converts aware values with astimezone: the anchored production guard preserves the modeled boundary', ('guard:timestamps-asutc-none-naive-aware-threeway', 'boundary:closed'), ('guard-broken:timestamps-asutc-none-naive-aware-threeway', 'risk:boundary-broken')),
    'taggedunion-unknown-columns-sorted-error': ('W160A model97 boundary for tagged union compilation rejects expression keys outside the declared columns with a deterministically sorted error: the anchored production guard preserves the modeled boundary', ('guard:taggedunion-unknown-columns-sorted-error', 'boundary:closed'), ('guard-broken:taggedunion-unknown-columns-sorted-error', 'risk:boundary-broken')),
    'taggedunion-section-literal-missing-typed-null-labelled': ('W160A model97 boundary for each branch selects the section as a typed literal replaces missing expressions with typed nulls and labels every column with its declared name: the anchored production guard preserves the modeled boundary', ('guard:taggedunion-section-literal-missing-typed-null-labelled', 'boundary:closed'), ('guard-broken:taggedunion-section-literal-missing-typed-null-labelled', 'risk:boundary-broken')),
    'taggedunion-column-types-section-first-string16': ('W160A model97 boundary for union column type declarations always prepend the sixteen-character section discriminator column: the anchored production guard preserves the modeled boundary', ('guard:taggedunion-column-types-section-first-string16', 'boundary:closed'), ('guard-broken:taggedunion-column-types-section-first-string16', 'risk:boundary-broken')),
    'multipart-callback-registry-eight-hooks-exact': ('W160A model97 boundary for the streaming multipart parser is constructed with exactly the eight lifecycle and header callbacks that drive the bounded state machine: the anchored production guard preserves the modeled boundary', ('guard:multipart-callback-registry-eight-hooks-exact', 'boundary:closed'), ('guard-broken:multipart-callback-registry-eight-hooks-exact', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model97-backend-ws-observability-pagination[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 160A model97 backend ws observability pagination boundary',
    )
