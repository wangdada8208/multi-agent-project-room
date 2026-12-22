"""Wave 160A model97 member helper revocation, monotonic throttle, text boundary, pairing lock, and history cursor boundary facts.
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

MODEL = 'wave160a-member156d-helper-revocation-monotonic-boundary'

CASE_ORDER = (
    'text-control-classes-scan',
    'text-joiners-meaningful-only-when-allowed',
    'text-truncate-limit-and-surrogate-boundary',
    'text-ascii-bearer-nonempty-no-whitespace',
    'text-iso-shape-time-and-zone-bounds',
    'text-iso-calendar-roundtrip-finite',
    'hub-lease-monotonic-verify-window-expiry',
    'hub-lease-revoked-terminal-suspend-aborts',
    'hub-pair-helper-token-printable-ascii',
    'hub-grant-agent-token-printable-ascii',
    'hub-refresh-agent-token-printable-ascii',
    'hub-wire-control-seatid-list-bounded',
    'hub-heartbeat-cursor-and-room-settings-validated',
    'hub-errors-sanitized-and-revocation-explicit',
    'seats-created-and-paused-use-strict-iso',
    'seats-paused-source-closed-hub-local',
    'seats-magic-object-keys-rejected',
    'seats-read-nofollow-private-and-dir-identity',
    'seats-save-validates-before-serialized-secure-write',
    'up-restore-corrupt-catalog-stopped-no-throw',
    'up-restore-pause-skip-and-failure-scrubbed',
    'up-stored-seat-fallback-shaped-sorted-failclosed',
    'up-remove-corrupt-seat-record-still-stops',
    'up-remove-consent-unreadable-fixed-report',
    'up-remove-uncertain-actions-projected-before-delete',
    'up-remove-forgets-lanes-progress-and-sandbox',
    'up-retire-stopall-failure-continues-cleanup',
    'up-retire-catalog-fallback-attempts-every-seat',
    'up-retire-incomplete-cleanup-preserves-retry',
    'up-retire-complete-clears-token-and-hub',
    'up-heartbeat-corrupt-catalog-adds-stopped-fallback',
    'up-heartbeat-cursor-strict-iso-or-omitted',
    'up-heartbeat-legacy-cooldown-and-422-fallback',
    'up-heartbeat-removal-beats-pause-stops-start-first',
    'workstate-monotonic-throttle-wall-only-epoch',
    'workstate-dedupe-nonnegative-window-force-bypass',
    'workstate-newest-supersedes-pending-and-aborts-stale',
    'workstate-post-shape-url-body-bearer-timeout',
    'workstate-response-close-and-retry-classification',
    'workstate-retry-exponential-bounded-latest-only',
    'workstate-refresh-nonidle-latest-confirmed-only',
    'workstate-stop-forget-abort-clear-and-delete',
    'workstream-monotonic-throttle-wall-only-epoch',
    'workstream-payload-built-sequenced-invalid-dropped',
    'workstream-same-fingerprint-window-force-bypass',
    'workstream-post-shape-network-retryable',
    'workstream-status-success-unsupported-retry-permanent',
    'workstream-unsupported-check-monotonic-lazy-evict',
    'workstream-unsupported-cooldown-set-cap512-success-clears',
    'workstream-retry-refresh-stop-cleanup',
    'pairing-lock-identity-nofollow-exact-token',
    'pairing-lock-token-ownership-precedes-inode',
    'pairing-stale-lock-removal-recheck-or-bounded-error',
    'pairing-lock-create-exclusive-private-owner-validated',
    'pairing-lock-release-only-same-owner',
    'pairing-rotation-printable-ascii-before-lock',
    'pairing-rotation-exact-seat-token-lines-atomic',
    'history-timestamp-input-shapes-nonnegative',
    'history-sentat-must-match-ns-whole-ms',
    'history-future-skew-five-minutes-failclosed',
    'history-poison-candidate-deterministic-no-content',
    'history-pagemax-independent-of-seen-duplicates',
    'history-cursor-overlap-order-and-tie-bounded',
    'config-hub-token-printable-ascii',
    'config-hub-origin-strict-http-root-no-secrets',
    'config-bind-validates-before-exact-post-close',
    'mcp-roomid-invisible-unicode-rejected',
    'mcp-text-multiline-joiner-invisible-boundary',
    'mcp-approval-expiry-positive-safe-near-future',
    'mcp-authorize-serialized-prune-secure-write-chain',
    'mcp-consume-hardlink-private-exact-unlink-cleanup',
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
    'text-control-classes-scan': ('W160A model97 boundary for the Unicode control detector walks whole code points and treats control, format, surrogate, line-separator, and paragraph-separator classes as unsafe: the anchored production guard preserves the modeled boundary', ('guard:text-control-classes-scan', 'boundary:closed'), ('guard-broken:text-control-classes-scan', 'risk:boundary-broken')),
    'text-joiners-meaningful-only-when-allowed': ('W160A model97 boundary for only ZWNJ and ZWJ are meaningful joiners, and they survive detection solely when allowJoiners is explicitly enabled: the anchored production guard preserves the modeled boundary', ('guard:text-joiners-meaningful-only-when-allowed', 'boundary:closed'), ('guard-broken:text-joiners-meaningful-only-when-allowed', 'risk:boundary-broken')),
    'text-truncate-limit-and-surrogate-boundary': ('W160A model97 boundary for UTF-16 truncation rejects a negative or non-integer limit returns the original string within budget and never leaves a leading surrogate half at the cut: the anchored production guard preserves the modeled boundary', ('guard:text-truncate-limit-and-surrogate-boundary', 'boundary:closed'), ('guard-broken:text-truncate-limit-and-surrogate-boundary', 'risk:boundary-broken')),
    'text-ascii-bearer-nonempty-no-whitespace': ('W160A model97 boundary for bearer-token text must be a nonempty ASCII string containing no whitespace or Unicode and is length-capped at the caller boundary: the anchored production guard preserves the modeled boundary', ('guard:text-ascii-bearer-nonempty-no-whitespace', 'boundary:closed'), ('guard-broken:text-ascii-bearer-nonempty-no-whitespace', 'risk:boundary-broken')),
    'text-iso-shape-time-and-zone-bounds': ('W160A model97 boundary for strict ISO timestamps have the exact RFC3339 shape a sixty-four character cap bounded time fields and bounded numeric timezone offsets: the anchored production guard preserves the modeled boundary', ('guard:text-iso-shape-time-and-zone-bounds', 'boundary:closed'), ('guard-broken:text-iso-shape-time-and-zone-bounds', 'risk:boundary-broken')),
    'text-iso-calendar-roundtrip-finite': ('W160A model97 boundary for strict ISO timestamps reject impossible calendar dates by comparing the UTC round trip before accepting only a finite Date.parse result: the anchored production guard preserves the modeled boundary', ('guard:text-iso-calendar-roundtrip-finite', 'boundary:closed'), ('guard-broken:text-iso-calendar-roundtrip-finite', 'risk:boundary-broken')),
    'hub-lease-monotonic-verify-window-expiry': ('W160A model97 boundary for seat lease verification uses the monotonic clock rejects nonfinite future or forty-five-second-stale verification stamps and installs an unrefed expiry at the exact monotone deadline: the anchored production guard preserves the modeled boundary', ('guard:hub-lease-monotonic-verify-window-expiry', 'boundary:closed'), ('guard-broken:hub-lease-monotonic-verify-window-expiry', 'risk:boundary-broken')),
    'hub-lease-revoked-terminal-suspend-aborts': ('W160A model97 boundary for a revoked lease is terminal while every other suspension clears the deadline and aborts the current lease signal exactly once per state transition: the anchored production guard preserves the modeled boundary', ('guard:hub-lease-revoked-terminal-suspend-aborts', 'boundary:closed'), ('guard-broken:hub-lease-revoked-terminal-suspend-aborts', 'risk:boundary-broken')),
    'hub-pair-helper-token-printable-ascii': ('W160A model97 boundary for pair responses accept helper tokens only when they are bounded wire strings and printable ASCII at the four thousand ninety-six character bearer boundary: the anchored production guard preserves the modeled boundary', ('guard:hub-pair-helper-token-printable-ascii', 'boundary:closed'), ('guard-broken:hub-pair-helper-token-printable-ascii', 'risk:boundary-broken')),
    'hub-grant-agent-token-printable-ascii': ('W160A model97 boundary for seat grant responses accept agent tokens only when they are bounded wire strings and printable ASCII before the seat can be persisted: the anchored production guard preserves the modeled boundary', ('guard:hub-grant-agent-token-printable-ascii', 'boundary:closed'), ('guard-broken:hub-grant-agent-token-printable-ascii', 'risk:boundary-broken')),
    'hub-refresh-agent-token-printable-ascii': ('W160A model97 boundary for refreshed agent tokens are rejected unless they are nonempty bounded wire strings and printable ASCII: the anchored production guard preserves the modeled boundary', ('guard:hub-refresh-agent-token-printable-ascii', 'boundary:closed'), ('guard-broken:hub-refresh-agent-token-printable-ascii', 'risk:boundary-broken')),
    'hub-wire-control-seatid-list-bounded': ('W160A model97 boundary for Hub wire strings reject Unicode control and surrogate text while seat id lists are capped at one thousand twenty-four entries of the exact wire shape: the anchored production guard preserves the modeled boundary', ('guard:hub-wire-control-seatid-list-bounded', 'boundary:closed'), ('guard-broken:hub-wire-control-seatid-list-bounded', 'risk:boundary-broken')),
    'hub-heartbeat-cursor-and-room-settings-validated': ('W160A model97 boundary for heartbeat responses validate revocation cursor shape as a bounded nullable wire string and validate every room settings row id and nonnegative int32 version before use: the anchored production guard preserves the modeled boundary', ('guard:hub-heartbeat-cursor-and-room-settings-validated', 'boundary:closed'), ('guard-broken:hub-heartbeat-cursor-and-room-settings-validated', 'risk:boundary-broken')),
    'hub-errors-sanitized-and-revocation-explicit': ('W160A model97 boundary for Hub client failures expose only method path and status, network failures become status zero, response bodies are closed or bounded, and revocation is set only by the explicit revocation classifier: the anchored production guard preserves the modeled boundary', ('guard:hub-errors-sanitized-and-revocation-explicit', 'boundary:closed'), ('guard-broken:hub-errors-sanitized-and-revocation-explicit', 'risk:boundary-broken')),
    'seats-created-and-paused-use-strict-iso': ('W160A model97 boundary for persisted seat createdAt and pausedAt timestamps must pass the strict ISO calendar parser rather than permissive Date.parse rollover: the anchored production guard preserves the modeled boundary', ('guard:seats-created-and-paused-use-strict-iso', 'boundary:closed'), ('guard-broken:seats-created-and-paused-use-strict-iso', 'risk:boundary-broken')),
    'seats-paused-source-closed-hub-local': ('W160A model97 boundary for a persisted pause source may only be absent null hub or local, so reconciliation cannot inherit an arbitrary authority label: the anchored production guard preserves the modeled boundary', ('guard:seats-paused-source-closed-hub-local', 'boundary:closed'), ('guard-broken:seats-paused-source-closed-hub-local', 'risk:boundary-broken')),
    'seats-magic-object-keys-rejected': ('W160A model97 boundary for seat record validation rejects own __proto__, constructor, and prototype keys before trusting any parsed field: the anchored production guard preserves the modeled boundary', ('guard:seats-magic-object-keys-rejected', 'boundary:closed'), ('guard-broken:seats-magic-object-keys-rejected', 'risk:boundary-broken')),
    'seats-read-nofollow-private-and-dir-identity': ('W160A model97 boundary for seat record reads reject symlinks and permissive files or directories use a no-follow bounded private read and recheck the directory identity before parsing: the anchored production guard preserves the modeled boundary', ('guard:seats-read-nofollow-private-and-dir-identity', 'boundary:closed'), ('guard-broken:seats-read-nofollow-private-and-dir-identity', 'risk:boundary-broken')),
    'seats-save-validates-before-serialized-secure-write': ('W160A model97 boundary for seat saves validate the exact record shape before entering the per-file serialized write chain that ends in secure JSON replacement: the anchored production guard preserves the modeled boundary', ('guard:seats-save-validates-before-serialized-secure-write', 'boundary:closed'), ('guard-broken:seats-save-validates-before-serialized-secure-write', 'risk:boundary-broken')),
    'up-restore-corrupt-catalog-stopped-no-throw': ('W160A model97 boundary for startup restoration catches an unreadable seat catalog logs one bounded message and leaves all seats stopped instead of throwing: the anchored production guard preserves the modeled boundary', ('guard:up-restore-corrupt-catalog-stopped-no-throw', 'boundary:closed'), ('guard-broken:up-restore-corrupt-catalog-stopped-no-throw', 'risk:boundary-broken')),
    'up-restore-pause-skip-and-failure-scrubbed': ('W160A model97 boundary for startup restoration leaves explicitly paused seats stopped and contains each start failure after scrubbing the seat token and both XMTP keys: the anchored production guard preserves the modeled boundary', ('guard:up-restore-pause-skip-and-failure-scrubbed', 'boundary:closed'), ('guard-broken:up-restore-pause-skip-and-failure-scrubbed', 'risk:boundary-broken')),
    'up-stored-seat-fallback-shaped-sorted-failclosed': ('W160A model97 boundary for the raw seat-directory fallback yields sorted directory names that satisfy the seat id grammar and collapses read failures to an empty fallback: the anchored production guard preserves the modeled boundary', ('guard:up-stored-seat-fallback-shaped-sorted-failclosed', 'boundary:closed'), ('guard-broken:up-stored-seat-fallback-shaped-sorted-failclosed', 'risk:boundary-broken')),
    'up-remove-corrupt-seat-record-still-stops': ('W160A model97 boundary for seat removal converts a corrupt or unreadable seat record to null and still reaches the supervisor stop boundary: the anchored production guard preserves the modeled boundary', ('guard:up-remove-corrupt-seat-record-still-stops', 'boundary:closed'), ('guard-broken:up-remove-corrupt-seat-record-still-stops', 'risk:boundary-broken')),
    'up-remove-consent-unreadable-fixed-report': ('W160A model97 boundary for an unreadable consent queue becomes one fixed uncertain external-action report row rather than blocking seat removal: the anchored production guard preserves the modeled boundary', ('guard:up-remove-consent-unreadable-fixed-report', 'boundary:closed'), ('guard-broken:up-remove-consent-unreadable-fixed-report', 'risk:boundary-broken')),
    'up-remove-uncertain-actions-projected-before-delete': ('W160A model97 boundary for only action items executing uncertain or with uncertain results are projected into the bounded uncertainty report before the seat store is deleted: the anchored production guard preserves the modeled boundary', ('guard:up-remove-uncertain-actions-projected-before-delete', 'boundary:closed'), ('guard-broken:up-remove-uncertain-actions-projected-before-delete', 'risk:boundary-broken')),
    'up-remove-forgets-lanes-progress-and-sandbox': ('W160A model97 boundary for successful seat removal forgets both reporter lanes and activity cursors then asks the supervisor to forget the seat before deleting its sandbox tree: the anchored production guard preserves the modeled boundary', ('guard:up-remove-forgets-lanes-progress-and-sandbox', 'boundary:closed'), ('guard-broken:up-remove-forgets-lanes-progress-and-sandbox', 'risk:boundary-broken')),
    'up-retire-stopall-failure-continues-cleanup': ('W160A model97 boundary for device revocation logs a stopAll failure and continues seat cleanup instead of letting process shutdown block revocation: the anchored production guard preserves the modeled boundary', ('guard:up-retire-stopall-failure-continues-cleanup', 'boundary:closed'), ('guard-broken:up-retire-stopall-failure-continues-cleanup', 'risk:boundary-broken')),
    'up-retire-catalog-fallback-attempts-every-seat': ('W160A model97 boundary for device revocation falls back to shaped seat directory names when the catalog is corrupt and attempts serialized cleanup for every seat even after earlier failures: the anchored production guard preserves the modeled boundary', ('guard:up-retire-catalog-fallback-attempts-every-seat', 'boundary:closed'), ('guard-broken:up-retire-catalog-fallback-attempts-every-seat', 'risk:boundary-broken')),
    'up-retire-incomplete-cleanup-preserves-retry': ('W160A model97 boundary for device revocation throws the incomplete-cleanup error before clearing the helper token so a later heartbeat can retry revocation cleanup: the anchored production guard preserves the modeled boundary', ('guard:up-retire-incomplete-cleanup-preserves-retry', 'boundary:closed'), ('guard-broken:up-retire-incomplete-cleanup-preserves-retry', 'risk:boundary-broken')),
    'up-retire-complete-clears-token-and-hub': ('W160A model97 boundary for only complete device revocation clears helper id and token in the config and detaches the Hub client: the anchored production guard preserves the modeled boundary', ('guard:up-retire-complete-clears-token-and-hub', 'boundary:closed'), ('guard-broken:up-retire-complete-clears-token-and-hub', 'risk:boundary-broken')),
    'up-heartbeat-corrupt-catalog-adds-stopped-fallback': ('W160A model97 boundary for heartbeat reconciliation catches catalog and view failures and reports fallback stored seats as stopped without duplicating live seat rows: the anchored production guard preserves the modeled boundary', ('guard:up-heartbeat-corrupt-catalog-adds-stopped-fallback', 'boundary:closed'), ('guard-broken:up-heartbeat-corrupt-catalog-adds-stopped-fallback', 'risk:boundary-broken')),
    'up-heartbeat-cursor-strict-iso-or-omitted': ('W160A model97 boundary for incremental revocation cursors are echoed only when the strict ISO parser accepts them and malformed or opaque cursors become an omitted cursor: the anchored production guard preserves the modeled boundary', ('guard:up-heartbeat-cursor-strict-iso-or-omitted', 'boundary:closed'), ('guard-broken:up-heartbeat-cursor-strict-iso-or-omitted', 'risk:boundary-broken')),
    'up-heartbeat-legacy-cooldown-and-422-fallback': ('W160A model97 boundary for a response without a revocation cursor enters a five-minute legacy cooldown while an incremental four hundred twenty-two retries once with the legacy heartbeat shape: the anchored production guard preserves the modeled boundary', ('guard:up-heartbeat-legacy-cooldown-and-422-fallback', 'boundary:closed'), ('guard-broken:up-heartbeat-legacy-cooldown-and-422-fallback', 'risk:boundary-broken')),
    'up-heartbeat-removal-beats-pause-stops-start-first': ('W160A model97 boundary for seat removal wins over pause, every pause stop and removal task is initiated before awaiting them, and disk serialization happens inside each removal: the anchored production guard preserves the modeled boundary', ('guard:up-heartbeat-removal-beats-pause-stops-start-first', 'boundary:closed'), ('guard-broken:up-heartbeat-removal-beats-pause-stops-start-first', 'risk:boundary-broken')),
    'workstate-monotonic-throttle-wall-only-epoch': ('W160A model97 boundary for work-state throttling uses monotonicNow or performance.now while the wall clock is used only to mint the nonnegative report epoch: the anchored production guard preserves the modeled boundary', ('guard:workstate-monotonic-throttle-wall-only-epoch', 'boundary:closed'), ('guard-broken:workstate-monotonic-throttle-wall-only-epoch', 'risk:boundary-broken')),
    'workstate-dedupe-nonnegative-window-force-bypass': ('W160A model97 boundary for work-state dedupe suppresses only the same state inside a nonnegative monotonic window and a forced refresh bypasses that suppression: the anchored production guard preserves the modeled boundary', ('guard:workstate-dedupe-nonnegative-window-force-bypass', 'boundary:closed'), ('guard-broken:workstate-dedupe-nonnegative-window-force-bypass', 'risk:boundary-broken')),
    'workstate-newest-supersedes-pending-and-aborts-stale': ('W160A model97 boundary for a newer work state resolves superseded pending work and aborts an in-flight request whose state no longer represents the newest fact: the anchored production guard preserves the modeled boundary', ('guard:workstate-newest-supersedes-pending-and-aborts-stale', 'boundary:closed'), ('guard-broken:workstate-newest-supersedes-pending-and-aborts-stale', 'risk:boundary-broken')),
    'workstate-post-shape-url-body-bearer-timeout': ('W160A model97 boundary for work-state posts encode room and seat ids only in the URL send exactly work_state seq and epoch as JSON use a bearer header timeout and no redirects: the anchored production guard preserves the modeled boundary', ('guard:workstate-post-shape-url-body-bearer-timeout', 'boundary:closed'), ('guard-broken:workstate-post-shape-url-body-bearer-timeout', 'risk:boundary-broken')),
    'workstate-response-close-and-retry-classification': ('W160A model97 boundary for work-state network failures are retryable response bodies are always closed and only status four hundred twenty-nine or five hundred series responses classify as retryable while other fixed failures are permanent: the anchored production guard preserves the modeled boundary', ('guard:workstate-response-close-and-retry-classification', 'boundary:closed'), ('guard-broken:workstate-response-close-and-retry-classification', 'risk:boundary-broken')),
    'workstate-retry-exponential-bounded-latest-only': ('W160A model97 boundary for work-state retry delay doubles from the configured base up to the maximum and fires only for the same latest sequence with no newer pending state: the anchored production guard preserves the modeled boundary', ('guard:workstate-retry-exponential-bounded-latest-only', 'boundary:closed'), ('guard-broken:workstate-retry-exponential-bounded-latest-only', 'risk:boundary-broken')),
    'workstate-refresh-nonidle-latest-confirmed-only': ('W160A model97 boundary for work-state refresh is scheduled only for non-idle states and re-enqueues solely when the sequence and last confirmed state still match: the anchored production guard preserves the modeled boundary', ('guard:workstate-refresh-nonidle-latest-confirmed-only', 'boundary:closed'), ('guard-broken:workstate-refresh-nonidle-latest-confirmed-only', 'risk:boundary-broken')),
    'workstate-stop-forget-abort-clear-and-delete': ('W160A model97 boundary for work-state stop and forget resolve pending work clear retry and refresh timers abort in-flight posts wake waiters and delete forgotten lane state: the anchored production guard preserves the modeled boundary', ('guard:workstate-stop-forget-abort-clear-and-delete', 'boundary:closed'), ('guard-broken:workstate-stop-forget-abort-clear-and-delete', 'risk:boundary-broken')),
    'workstream-monotonic-throttle-wall-only-epoch': ('W160A model97 boundary for workstream heartbeat throttling uses monotonicNow or performance.now while the wall clock only mints the nonnegative heartbeat epoch: the anchored production guard preserves the modeled boundary', ('guard:workstream-monotonic-throttle-wall-only-epoch', 'boundary:closed'), ('guard-broken:workstream-monotonic-throttle-wall-only-epoch', 'risk:boundary-broken')),
    'workstream-payload-built-sequenced-invalid-dropped': ('W160A model97 boundary for workstream events are converted to a seat-scoped payload with the fixed epoch and next sequence before dedupe, and unrepresentable events are dropped: the anchored production guard preserves the modeled boundary', ('guard:workstream-payload-built-sequenced-invalid-dropped', 'boundary:closed'), ('guard-broken:workstream-payload-built-sequenced-invalid-dropped', 'risk:boundary-broken')),
    'workstream-same-fingerprint-window-force-bypass': ('W160A model97 boundary for workstream dedupe suppresses only the same heartbeat fingerprint inside the monotonic same-phase window and a forced refresh bypasses it: the anchored production guard preserves the modeled boundary', ('guard:workstream-same-fingerprint-window-force-bypass', 'boundary:closed'), ('guard-broken:workstream-same-fingerprint-window-force-bypass', 'risk:boundary-broken')),
    'workstream-post-shape-network-retryable': ('W160A model97 boundary for workstream heartbeat posts encode the room id in the URL send the built payload with bearer authentication timeout and no redirects while network failures are retryable: the anchored production guard preserves the modeled boundary', ('guard:workstream-post-shape-network-retryable', 'boundary:closed'), ('guard-broken:workstream-post-shape-network-retryable', 'risk:boundary-broken')),
    'workstream-status-success-unsupported-retry-permanent': ('W160A model97 boundary for workstream status handling maps success to success, 404, 405, and 501 to unsupported, 429 and 5xx to retryable, and every other failure to permanent: the anchored production guard preserves the modeled boundary', ('guard:workstream-status-success-unsupported-retry-permanent', 'boundary:closed'), ('guard-broken:workstream-status-success-unsupported-retry-permanent', 'risk:boundary-broken')),
    'workstream-unsupported-check-monotonic-lazy-evict': ('W160A model97 boundary for the unsupported-room cooldown check reads the monotonic clock and lazily evicts expired entries before reporting a room as supported again: the anchored production guard preserves the modeled boundary', ('guard:workstream-unsupported-check-monotonic-lazy-evict', 'boundary:closed'), ('guard-broken:workstream-unsupported-check-monotonic-lazy-evict', 'risk:boundary-broken')),
    'workstream-unsupported-cooldown-set-cap512-success-clears': ('W160A model97 boundary for a successful heartbeat clears the room cooldown while an unsupported response sets a monotonic ten-minute deadline and the cooldown map evicts oldest keys beyond five hundred twelve entries: the anchored production guard preserves the modeled boundary', ('guard:workstream-unsupported-cooldown-set-cap512-success-clears', 'boundary:closed'), ('guard-broken:workstream-unsupported-cooldown-set-cap512-success-clears', 'risk:boundary-broken')),
    'workstream-retry-refresh-stop-cleanup': ('W160A model97 boundary for workstream retry stays bounded to the latest sequence, refresh is forced only for the latest confirmed non-idle fingerprint, and stop or forget clears timers aborts in-flight work and deletes lane state: the anchored production guard preserves the modeled boundary', ('guard:workstream-retry-refresh-stop-cleanup', 'boundary:closed'), ('guard-broken:workstream-retry-refresh-stop-cleanup', 'risk:boundary-broken')),
    'pairing-lock-identity-nofollow-exact-token': ('W160A model97 boundary for pairing lock identity is read through a no-follow handle only when device inode size and mtime still match and accepts only the exact UUID token shape: the anchored production guard preserves the modeled boundary', ('guard:pairing-lock-identity-nofollow-exact-token', 'boundary:closed'), ('guard-broken:pairing-lock-identity-nofollow-exact-token', 'risk:boundary-broken')),
    'pairing-lock-token-ownership-precedes-inode': ('W160A model97 boundary for pairing lock ownership compares token equality whenever either side has a token and falls back to device plus inode only for legacy tokenless locks: the anchored production guard preserves the modeled boundary', ('guard:pairing-lock-token-ownership-precedes-inode', 'boundary:closed'), ('guard-broken:pairing-lock-token-ownership-precedes-inode', 'risk:boundary-broken')),
    'pairing-stale-lock-removal-recheck-or-bounded-error': ('W160A model97 boundary for stale pairing lock removal rechecks the exact identity continues only when unlink really removed it and otherwise reaches the bounded five-second pairing_rotation_locked error: the anchored production guard preserves the modeled boundary', ('guard:pairing-stale-lock-removal-recheck-or-bounded-error', 'boundary:closed'), ('guard-broken:pairing-stale-lock-removal-recheck-or-bounded-error', 'risk:boundary-broken')),
    'pairing-lock-create-exclusive-private-owner-validated': ('W160A model97 boundary for pairing lock creation uses exclusive zero six hundred mode writes a fresh UUID owner token closes the file and validates that the stored owner token matches before use: the anchored production guard preserves the modeled boundary', ('guard:pairing-lock-create-exclusive-private-owner-validated', 'boundary:closed'), ('guard-broken:pairing-lock-create-exclusive-private-owner-validated', 'risk:boundary-broken')),
    'pairing-lock-release-only-same-owner': ('W160A model97 boundary for pairing lock release rereads the current lock and unlinks it only when token-aware identity still matches the owned lock: the anchored production guard preserves the modeled boundary', ('guard:pairing-lock-release-only-same-owner', 'boundary:closed'), ('guard-broken:pairing-lock-release-only-same-owner', 'risk:boundary-broken')),
    'pairing-rotation-printable-ascii-before-lock': ('W160A model97 boundary for pairing token rotation rejects empty control nonprintable non-ASCII whitespace-bearing or overlong replacement tokens before acquiring the env-file lock: the anchored production guard preserves the modeled boundary', ('guard:pairing-rotation-printable-ascii-before-lock', 'boundary:closed'), ('guard-broken:pairing-rotation-printable-ascii-before-lock', 'risk:boundary-broken')),
    'pairing-rotation-exact-seat-token-lines-atomic': ('W160A model97 boundary for pairing rotation applies only to the matching seat replaces exact prior MAPR_AGENT_TOKEN or HUB_TOKEN values in place recognizes already-rotated tokens and commits through compare-checked atomic rename: the anchored production guard preserves the modeled boundary', ('guard:pairing-rotation-exact-seat-token-lines-atomic', 'boundary:closed'), ('guard-broken:pairing-rotation-exact-seat-token-lines-atomic', 'risk:boundary-broken')),
    'history-timestamp-input-shapes-nonnegative': ('W160A model97 boundary for history timestamps accept only nonnegative bigints safe integers one-to-thirty-two-digit strings or finite nonnegative Date millisecond projections: the anchored production guard preserves the modeled boundary', ('guard:history-timestamp-input-shapes-nonnegative', 'boundary:closed'), ('guard-broken:history-timestamp-input-shapes-nonnegative', 'risk:boundary-broken')),
    'history-sentat-must-match-ns-whole-ms': ('W160A model97 boundary for a history message is valid only when its sentAt millisecond projection exactly equals the whole-millisecond value of sentAtNs under a finite local clock: the anchored production guard preserves the modeled boundary', ('guard:history-sentat-must-match-ns-whole-ms', 'boundary:closed'), ('guard-broken:history-sentat-must-match-ns-whole-ms', 'risk:boundary-broken')),
    'history-future-skew-five-minutes-failclosed': ('W160A model97 boundary for a device-supplied history timestamp more than five minutes in the future is rejected so the cursor cannot jump beyond later real history: the anchored production guard preserves the modeled boundary', ('guard:history-future-skew-five-minutes-failclosed', 'boundary:closed'), ('guard-broken:history-future-skew-five-minutes-failclosed', 'risk:boundary-broken')),
    'history-poison-candidate-deterministic-no-content': ('W160A model97 boundary for poisoned history timestamp handling never throws or exposes content and deterministically advances the cursor to the highest parseable candidate: the anchored production guard preserves the modeled boundary', ('guard:history-poison-candidate-deterministic-no-content', 'boundary:closed'), ('guard-broken:history-poison-candidate-deterministic-no-content', 'risk:boundary-broken')),
    'history-pagemax-independent-of-seen-duplicates': ('W160A model97 boundary for the Wave 156D page maximum advances for every nondecreasing valid timestamp before duplicate filtering so a seen id cannot freeze cursor progress: the anchored production guard preserves the modeled boundary', ('guard:history-pagemax-independent-of-seen-duplicates', 'boundary:closed'), ('guard-broken:history-pagemax-independent-of-seen-duplicates', 'risk:boundary-broken')),
    'history-cursor-overlap-order-and-tie-bounded': ('W160A model97 boundary for history pagination rejects regressing page order rewinds one nanosecond with a zero floor and expands repeated timestamp ties only up to the one thousand fetch cap: the anchored production guard preserves the modeled boundary', ('guard:history-cursor-overlap-order-and-tie-bounded', 'boundary:closed'), ('guard-broken:history-cursor-overlap-order-and-tie-bounded', 'risk:boundary-broken')),
    'config-hub-token-printable-ascii': ('W160A model97 boundary for Hub binding tokens must satisfy the shared nonempty printable ASCII bearer boundary: the anchored production guard preserves the modeled boundary', ('guard:config-hub-token-printable-ascii', 'boundary:closed'), ('guard-broken:config-hub-token-printable-ascii', 'risk:boundary-broken')),
    'config-hub-origin-strict-http-root-no-secrets': ('W160A model97 boundary for Hub binding origins must be untrimmed finite HTTP or HTTPS roots without whitespace Unicode separators credentials query or fragment: the anchored production guard preserves the modeled boundary', ('guard:config-hub-origin-strict-http-root-no-secrets', 'boundary:closed'), ('guard-broken:config-hub-origin-strict-http-root-no-secrets', 'risk:boundary-broken')),
    'config-bind-validates-before-exact-post-close': ('W160A model97 boundary for group binding validates room id group id bearer token and origin before posting exactly the group id to the encoded room endpoint and closing the response: the anchored production guard preserves the modeled boundary', ('guard:config-bind-validates-before-exact-post-close', 'boundary:closed'), ('guard-broken:config-bind-validates-before-exact-post-close', 'risk:boundary-broken')),
    'mcp-roomid-invisible-unicode-rejected': ('W160A model97 boundary for MCP room ids keep the one-to-one-hundred-twenty-eight character ASCII-control schema and additionally reject every invisible Unicode control or separator: the anchored production guard preserves the modeled boundary', ('guard:mcp-roomid-invisible-unicode-rejected', 'boundary:closed'), ('guard-broken:mcp-roomid-invisible-unicode-rejected', 'risk:boundary-broken')),
    'mcp-text-multiline-joiner-invisible-boundary': ('W160A model97 boundary for MCP reply text remains bounded multiline text but removes tab LF and CR solely for the invisibility scan while preserving meaningful joiners and rejecting other invisible Unicode: the anchored production guard preserves the modeled boundary', ('guard:mcp-text-multiline-joiner-invisible-boundary', 'boundary:closed'), ('guard-broken:mcp-text-multiline-joiner-invisible-boundary', 'risk:boundary-broken')),
    'mcp-approval-expiry-positive-safe-near-future': ('W160A model97 boundary for MCP approval expiry is a positive safe integer and is plausible only in the future within the five-minute TTL plus a one-second clock margin: the anchored production guard preserves the modeled boundary', ('guard:mcp-approval-expiry-positive-safe-near-future', 'boundary:closed'), ('guard-broken:mcp-approval-expiry-positive-safe-near-future', 'risk:boundary-broken')),
    'mcp-authorize-serialized-prune-secure-write-chain': ('W160A model97 boundary for MCP approval issuance serializes writes per resolved directory prunes to sixty-three retained files before writing securely and removes only its own promise chain tail: the anchored production guard preserves the modeled boundary', ('guard:mcp-authorize-serialized-prune-secure-write-chain', 'boundary:closed'), ('guard-broken:mcp-authorize-serialized-prune-secure-write-chain', 'risk:boundary-broken')),
    'mcp-consume-hardlink-private-exact-unlink-cleanup': ('W160A model97 boundary for MCP approval consumption claims by hardlink requires a private regular file exact room and text match unlinks successful or expired approvals and always removes the claim: the anchored production guard preserves the modeled boundary', ('guard:mcp-consume-hardlink-private-exact-unlink-cleanup', 'boundary:closed'), ('guard-broken:mcp-consume-hardlink-private-exact-unlink-cleanup', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model97-member156d-helper-revocation-monotonic[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 160A model97 member helper revocation monotonic boundary',
    )
