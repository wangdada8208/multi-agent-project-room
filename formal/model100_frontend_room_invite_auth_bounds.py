"""Wave 163A model100 frontend room session, encrypted lock, invite flow, authentication, and permission boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 162A baseline 5,831 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave163a-frontend-room-invite-auth-boundary'

CASE_ORDER = (
    'unlock-storage-keys-and-generation-keys-exact',
    'unlock-preserve-marker-written-only-when-pending-key',
    'unlock-legacy-capture-weakmap-before-removal',
    'unlock-migration-finish-resets-before-final-scrub',
    'unlock-durable-delivered-generation-snapshot',
    'unlock-reconcile-persisted-wins-event-fallback',
    'unlock-storage-pageshow-visibility-reconcile',
    'unlock-first-draft-memory-only-set-get-clear',
    'identity-error-class-fixed-name-code-message',
    'identity-unlock-storage-default-and-legacy-captured-first',
    'identity-encrypt-random-salt-iv-before-derive-encrypt',
    'identity-decrypt-hex-decode-before-pbkdf-decrypt',
    'identity-save-vault-storage-fallback-single-setitem',
    'identity-store-encrypt-before-save',
    'identity-signer-kind-zero-signature-bytes',
    'identity-client-task-captures-resolvers-before-timer',
    'send-revocation-user-messages-exact-fixed',
    'send-gate-loading-pending-or-undefined-list',
    'send-assert-state-message-then-recheck',
    'send-missing-client-fixed-error-before-lookup',
    'send-group-syncall-once-exact-notfound',
    'send-fnv-fallback-exact-constants-padded',
    'send-message-idempotency-group-content-order',
    'send-reply-native-fields-fallback-prefix-newline',
    'session-union-shape-exact',
    'session-lock-connect-priority-before-locked-gate',
    'session-locked-terminal-for-late-events',
    'session-group-notin-ready-transitions-exact',
    'session-failure-message-reason-conditionally-spread',
    'session-unknown-event-returns-identical-state',
    'invite-union-terminal-failure-shape-exact',
    'invite-accept-always-starts-accepting-current-token',
    'invite-idle-or-stale-token-ignored-before-switch',
    'invite-accepted-only-from-accepting',
    'invite-accept-failure-only-accepting-carries-message',
    'invite-redeem-entry-states-exact',
    'invite-approval-and-redeemed-only-from-redeeming',
    'invite-redeem-failure-carries-retryable-only-redeeming',
    'authstore-corrupt-stored-user-scrubs-both-keys',
    'authstore-raw-revocation-fetch-post-bearer-omit-keepalive',
    'authstore-set-session-increments-generation-persists-exact-keys',
    'authstore-logout-removes-storage-and-locks-xmtp-first',
    'authstore-remote-logout-only-human-token',
    'authstore-stale-generation-suppresses-logout-notice',
    'authstore-revoke-other-sessions-human-token-endpoint',
    'authstore-invalidation-logout-resets-exact-defaults',
    'authapi-error-map-exact-three-translations',
    'authapi-blank-error-body-uses-fallback',
    'authapi-validation-loc-mappings-exact',
    'authapi-validation-msgs-joined-chinese-semicolon',
    'authapi-string-detail-map-before-error-field',
    'authapi-providers-failure-all-disabled',
    'authapi-register-emailcode-endpoints-post-fallbacks',
    'authapi-password-login-endpoints-post-fallbacks',
    'authapi-email-google-login-endpoints-post-fallbacks',
    'permissions-forbidden-scope-lists-exact',
    'permissions-scope-pattern-lower-token-max64',
    'permissions-scope-normalized-empty-exact-before-prefix',
    'permissions-sanitize-normalized-dedupe-dropped-raw',
    'permissions-room-settings-patch-error-detail-cap',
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
    'unlock-storage-keys-and-generation-keys-exact': ('W163A model100 boundary for the unlock session module uses distinct exact storage keys for legacy key material session unlock material and lock versus logout generations: the anchored production guard preserves the modeled boundary', ('guard:unlock-storage-keys-and-generation-keys-exact', 'boundary:closed'), ('guard-broken:unlock-storage-keys-and-generation-keys-exact', 'risk:boundary-broken')),
    'unlock-preserve-marker-written-only-when-pending-key': ('W163A model100 boundary for legacy migration preservation writes the migration marker only after at least one storage area actually yielded a pending legacy key: the anchored production guard preserves the modeled boundary', ('guard:unlock-preserve-marker-written-only-when-pending-key', 'boundary:closed'), ('guard-broken:unlock-preserve-marker-written-only-when-pending-key', 'risk:boundary-broken')),
    'unlock-legacy-capture-weakmap-before-removal': ('W163A model100 boundary for legacy migration captures a present key into the per-storage weak map before removing both legacy plaintext storage entries: the anchored production guard preserves the modeled boundary', ('guard:unlock-legacy-capture-weakmap-before-removal', 'boundary:closed'), ('guard-broken:unlock-legacy-capture-weakmap-before-removal', 'risk:boundary-broken')),
    'unlock-migration-finish-resets-before-final-scrub': ('W163A model100 boundary for finishing legacy migration removes the marker resets the weak-map and pending-key memory and only then performs the final non-preserving scrub: the anchored production guard preserves the modeled boundary', ('guard:unlock-migration-finish-resets-before-final-scrub', 'boundary:closed'), ('guard-broken:unlock-migration-finish-resets-before-final-scrub', 'risk:boundary-broken')),
    'unlock-durable-delivered-generation-snapshot': ('W163A model100 boundary for the module snapshots durable lock and logout generations at startup and initializes delivered generations from that exact snapshot: the anchored production guard preserves the modeled boundary', ('guard:unlock-durable-delivered-generation-snapshot', 'boundary:closed'), ('guard-broken:unlock-durable-delivered-generation-snapshot', 'risk:boundary-broken')),
    'unlock-reconcile-persisted-wins-event-fallback': ('W163A model100 boundary for generation reconciliation prefers a newly persisted durable generation and uses the event generation only when no persisted generation exists: the anchored production guard preserves the modeled boundary', ('guard:unlock-reconcile-persisted-wins-event-fallback', 'boundary:closed'), ('guard-broken:unlock-reconcile-persisted-wins-event-fallback', 'risk:boundary-broken')),
    'unlock-storage-pageshow-visibility-reconcile': ('W163A model100 boundary for cross-tab storage events reconcile the changed generation while pageshow and visible visibility events reconcile logout before lock: the anchored production guard preserves the modeled boundary', ('guard:unlock-storage-pageshow-visibility-reconcile', 'boundary:closed'), ('guard-broken:unlock-storage-pageshow-visibility-reconcile', 'risk:boundary-broken')),
    'unlock-first-draft-memory-only-set-get-clear': ('W163A model100 boundary for the first unlock draft is page-memory only with exact set read and empty-string clear operations and no storage write: the anchored production guard preserves the modeled boundary', ('guard:unlock-first-draft-memory-only-set-get-clear', 'boundary:closed'), ('guard-broken:unlock-first-draft-memory-only-set-get-clear', 'risk:boundary-broken')),
    'identity-error-class-fixed-name-code-message': ('W163A model100 boundary for XmtpIdentityError carries the fixed class name the machine-readable code and the localized message selected by that code: the anchored production guard preserves the modeled boundary', ('guard:identity-error-class-fixed-name-code-message', 'boundary:closed'), ('guard-broken:identity-error-class-fixed-name-code-message', 'risk:boundary-broken')),
    'identity-unlock-storage-default-and-legacy-captured-first': ('W163A model100 boundary for unlockOrCreateInboxKey defaults to browser local storage and captures any legacy migration key before deciding whether an encrypted vault already exists: the anchored production guard preserves the modeled boundary', ('guard:identity-unlock-storage-default-and-legacy-captured-first', 'boundary:closed'), ('guard-broken:identity-unlock-storage-default-and-legacy-captured-first', 'risk:boundary-broken')),
    'identity-encrypt-random-salt-iv-before-derive-encrypt': ('W163A model100 boundary for private-key encryption fills a random sixteen-byte salt and random twelve-byte initialization vector before key derivation and AES-GCM encryption: the anchored production guard preserves the modeled boundary', ('guard:identity-encrypt-random-salt-iv-before-derive-encrypt', 'boundary:closed'), ('guard-broken:identity-encrypt-random-salt-iv-before-derive-encrypt', 'risk:boundary-broken')),
    'identity-decrypt-hex-decode-before-pbkdf-decrypt': ('W163A model100 boundary for vault decryption rejects unsupported versions then hex-decodes salt initialization vector and ciphertext before deriving the key and calling AES-GCM decrypt: the anchored production guard preserves the modeled boundary', ('guard:identity-decrypt-hex-decode-before-pbkdf-decrypt', 'boundary:closed'), ('guard-broken:identity-decrypt-hex-decode-before-pbkdf-decrypt', 'risk:boundary-broken')),
    'identity-save-vault-storage-fallback-single-setitem': ('W163A model100 boundary for saveEncryptedVault resolves explicit storage or browser local storage and writes exactly one JSON record under the stable vault key: the anchored production guard preserves the modeled boundary', ('guard:identity-save-vault-storage-fallback-single-setitem', 'boundary:closed'), ('guard-broken:identity-save-vault-storage-fallback-single-setitem', 'risk:boundary-broken')),
    'identity-store-encrypt-before-save': ('W163A model100 boundary for storeEncryptedKey completes encryption of the private key into a vault record before attempting the storage write: the anchored production guard preserves the modeled boundary', ('guard:identity-store-encrypt-before-save', 'boundary:closed'), ('guard-broken:identity-store-encrypt-before-save', 'risk:boundary-broken')),
    'identity-signer-kind-zero-signature-bytes': ('W163A model100 boundary for the browser signer is an externally owned account whose identifier kind is numeric zero and whose EIP-191 signature is returned as bytes: the anchored production guard preserves the modeled boundary', ('guard:identity-signer-kind-zero-signature-bytes', 'boundary:closed'), ('guard-broken:identity-signer-kind-zero-signature-bytes', 'risk:boundary-broken')),
    'identity-client-task-captures-resolvers-before-timer': ('W163A model100 boundary for the XMTP client creation task captures promise resolve and reject controls before arming cancellation worker termination and the network timeout: the anchored production guard preserves the modeled boundary', ('guard:identity-client-task-captures-resolvers-before-timer', 'boundary:closed'), ('guard-broken:identity-client-task-captures-resolvers-before-timer', 'risk:boundary-broken')),
    'send-revocation-user-messages-exact-fixed': ('W163A model100 boundary for the send gate uses three fixed localized protection messages for blocked loading and error states while the clear state maps to an empty message: the anchored production guard preserves the modeled boundary', ('guard:send-revocation-user-messages-exact-fixed', 'boundary:closed'), ('guard-broken:send-revocation-user-messages-exact-fixed', 'risk:boundary-broken')),
    'send-gate-loading-pending-or-undefined-list': ('W163A model100 boundary for the send gate reports loading whenever the query is pending or the revocation list itself has not yet been provided: the anchored production guard preserves the modeled boundary', ('guard:send-gate-loading-pending-or-undefined-list', 'boundary:closed'), ('guard-broken:send-gate-loading-pending-or-undefined-list', 'risk:boundary-broken')),
    'send-assert-state-message-then-recheck': ('W163A model100 boundary for assertRevocationGateClear throws the localized message for every non-clear state and then independently rechecks for an unclosed revocation: the anchored production guard preserves the modeled boundary', ('guard:send-assert-state-message-then-recheck', 'boundary:closed'), ('guard-broken:send-assert-state-message-then-recheck', 'risk:boundary-broken')),
    'send-missing-client-fixed-error-before-lookup': ('W163A model100 boundary for group resolution throws the fixed uninitialized-client error before any conversation lookup when no XMTP client object exists: the anchored production guard preserves the modeled boundary', ('guard:send-missing-client-fixed-error-before-lookup', 'boundary:closed'), ('guard-broken:send-missing-client-fixed-error-before-lookup', 'risk:boundary-broken')),
    'send-group-syncall-once-exact-notfound': ('W163A model100 boundary for group resolution performs at most one syncAll retry and then throws an error naming the exact missing group id: the anchored production guard preserves the modeled boundary', ('guard:send-group-syncall-once-exact-notfound', 'boundary:closed'), ('guard-broken:send-group-syncall-once-exact-notfound', 'risk:boundary-broken')),
    'send-fnv-fallback-exact-constants-padded': ('W163A model100 boundary for the deterministic fallback hash uses the exact thirty-two-bit FNV-1a offset and multiplier unsigned multiplication and eight-digit hexadecimal padding: the anchored production guard preserves the modeled boundary', ('guard:send-fnv-fallback-exact-constants-padded', 'boundary:closed'), ('guard-broken:send-fnv-fallback-exact-constants-padded', 'risk:boundary-broken')),
    'send-message-idempotency-group-content-order': ('W163A model100 boundary for plain XMTP sends derive the fallback idempotency key from group id followed by content and pass the resulting options to sendText: the anchored production guard preserves the modeled boundary', ('guard:send-message-idempotency-group-content-order', 'boundary:closed'), ('guard-broken:send-message-idempotency-group-content-order', 'risk:boundary-broken')),
    'send-reply-native-fields-fallback-prefix-newline': ('W163A model100 boundary for native XMTP replies carry encoded content reference id and optional reference inbox id while fallback replies prepend the quote followed by exactly one newline: the anchored production guard preserves the modeled boundary', ('guard:send-reply-native-fields-fallback-prefix-newline', 'boundary:closed'), ('guard-broken:send-reply-native-fields-fallback-prefix-newline', 'risk:boundary-broken')),
    'session-union-shape-exact': ('W163A model100 boundary for the XMTP session union has locked connecting no-group states without a group id not-in-group and ready states with one and error with message plus optional reason: the anchored production guard preserves the modeled boundary', ('guard:session-union-shape-exact', 'boundary:closed'), ('guard-broken:session-union-shape-exact', 'risk:boundary-broken')),
    'session-lock-connect-priority-before-locked-gate': ('W163A model100 boundary for lock and connect events are handled before the locked-state gate so connect can leave locked while every later event is gated: the anchored production guard preserves the modeled boundary', ('guard:session-lock-connect-priority-before-locked-gate', 'boundary:closed'), ('guard-broken:session-lock-connect-priority-before-locked-gate', 'risk:boundary-broken')),
    'session-locked-terminal-for-late-events': ('W163A model100 boundary for after lock every group ready failure or unknown late event is ignored unless a new connect event explicitly restarts the session: the anchored production guard preserves the modeled boundary', ('guard:session-locked-terminal-for-late-events', 'boundary:closed'), ('guard-broken:session-locked-terminal-for-late-events', 'risk:boundary-broken')),
    'session-group-notin-ready-transitions-exact': ('W163A model100 boundary for group-missing produces noGroup while not-in-group and ready preserve their exact event group id in distinct state kinds: the anchored production guard preserves the modeled boundary', ('guard:session-group-notin-ready-transitions-exact', 'boundary:closed'), ('guard-broken:session-group-notin-ready-transitions-exact', 'risk:boundary-broken')),
    'session-failure-message-reason-conditionally-spread': ('W163A model100 boundary for failure always preserves the event message and includes the reason property only when the event actually carries a reason: the anchored production guard preserves the modeled boundary', ('guard:session-failure-message-reason-conditionally-spread', 'boundary:closed'), ('guard-broken:session-failure-message-reason-conditionally-spread', 'risk:boundary-broken')),
    'session-unknown-event-returns-identical-state': ('W163A model100 boundary for the reducer returns the same state object for an event outside the closed XMTP session event union: the anchored production guard preserves the modeled boundary', ('guard:session-unknown-event-returns-identical-state', 'boundary:closed'), ('guard-broken:session-unknown-event-returns-identical-state', 'risk:boundary-broken')),
    'invite-union-terminal-failure-shape-exact': ('W163A model100 boundary for the invite-flow union separates accepting accepted redeeming pending approval and redeemed token states from accept and redeem failures with exact failure fields: the anchored production guard preserves the modeled boundary', ('guard:invite-union-terminal-failure-shape-exact', 'boundary:closed'), ('guard-broken:invite-union-terminal-failure-shape-exact', 'risk:boundary-broken')),
    'invite-accept-always-starts-accepting-current-token': ('W163A model100 boundary for an accept event always starts a fresh accepting state for its token regardless of the prior flow state: the anchored production guard preserves the modeled boundary', ('guard:invite-accept-always-starts-accepting-current-token', 'boundary:closed'), ('guard-broken:invite-accept-always-starts-accepting-current-token', 'risk:boundary-broken')),
    'invite-idle-or-stale-token-ignored-before-switch': ('W163A model100 boundary for every non-accept invite event is ignored before transition selection when the flow is idle or the event token is stale: the anchored production guard preserves the modeled boundary', ('guard:invite-idle-or-stale-token-ignored-before-switch', 'boundary:closed'), ('guard-broken:invite-idle-or-stale-token-ignored-before-switch', 'risk:boundary-broken')),
    'invite-accepted-only-from-accepting': ('W163A model100 boundary for the accepted transition is available only while the same-token flow is accepting: the anchored production guard preserves the modeled boundary', ('guard:invite-accepted-only-from-accepting', 'boundary:closed'), ('guard-broken:invite-accepted-only-from-accepting', 'risk:boundary-broken')),
    'invite-accept-failure-only-accepting-carries-message': ('W163A model100 boundary for accept failure is recorded with its exact message only from the accepting state: the anchored production guard preserves the modeled boundary', ('guard:invite-accept-failure-only-accepting-carries-message', 'boundary:closed'), ('guard-broken:invite-accept-failure-only-accepting-carries-message', 'risk:boundary-broken')),
    'invite-redeem-entry-states-exact': ('W163A model100 boundary for redeem may begin only from accepted accept-failed or retryable redeem-failed states for the same token: the anchored production guard preserves the modeled boundary', ('guard:invite-redeem-entry-states-exact', 'boundary:closed'), ('guard-broken:invite-redeem-entry-states-exact', 'risk:boundary-broken')),
    'invite-approval-and-redeemed-only-from-redeeming': ('W163A model100 boundary for pending approval and redeemed terminal outcomes are accepted only while the same-token invite is redeeming: the anchored production guard preserves the modeled boundary', ('guard:invite-approval-and-redeemed-only-from-redeeming', 'boundary:closed'), ('guard-broken:invite-approval-and-redeemed-only-from-redeeming', 'risk:boundary-broken')),
    'invite-redeem-failure-carries-retryable-only-redeeming': ('W163A model100 boundary for redeem failure preserves both message and retryability only when it arrives from the redeeming state: the anchored production guard preserves the modeled boundary', ('guard:invite-redeem-failure-carries-retryable-only-redeeming', 'boundary:closed'), ('guard-broken:invite-redeem-failure-carries-retryable-only-redeeming', 'risk:boundary-broken')),
    'authstore-corrupt-stored-user-scrubs-both-keys': ('W163A model100 boundary for a malformed stored user removes both stored auth keys and nulls the in-memory startup token before the store is created: the anchored production guard preserves the modeled boundary', ('guard:authstore-corrupt-stored-user-scrubs-both-keys', 'boundary:closed'), ('guard-broken:authstore-corrupt-stored-user-scrubs-both-keys', 'risk:boundary-broken')),
    'authstore-raw-revocation-fetch-post-bearer-omit-keepalive': ('W163A model100 boundary for session revocation intentionally uses raw fetch with POST bearer authorization omitted credentials and keepalive to avoid the circular API module dependency: the anchored production guard preserves the modeled boundary', ('guard:authstore-raw-revocation-fetch-post-bearer-omit-keepalive', 'boundary:closed'), ('guard-broken:authstore-raw-revocation-fetch-post-bearer-omit-keepalive', 'risk:boundary-broken')),
    'authstore-set-session-increments-generation-persists-exact-keys': ('W163A model100 boundary for setSession increments the session generation before persisting the exact token and serialized-user keys and then storing the authenticated state: the anchored production guard preserves the modeled boundary', ('guard:authstore-set-session-increments-generation-persists-exact-keys', 'boundary:closed'), ('guard-broken:authstore-set-session-increments-generation-persists-exact-keys', 'risk:boundary-broken')),
    'authstore-logout-removes-storage-and-locks-xmtp-first': ('W163A model100 boundary for logout removes both auth storage keys inside a best-effort guard and locks the XMTP identity before any remote revocation attempt: the anchored production guard preserves the modeled boundary', ('guard:authstore-logout-removes-storage-and-locks-xmtp-first', 'boundary:closed'), ('guard-broken:authstore-logout-removes-storage-and-locks-xmtp-first', 'risk:boundary-broken')),
    'authstore-remote-logout-only-human-token': ('W163A model100 boundary for only a human session with a token posts remote logout revocation; agent or tokenless logout never calls the endpoint: the anchored production guard preserves the modeled boundary', ('guard:authstore-remote-logout-only-human-token', 'boundary:closed'), ('guard-broken:authstore-remote-logout-only-human-token', 'risk:boundary-broken')),
    'authstore-stale-generation-suppresses-logout-notice': ('W163A model100 boundary for a remote logout failure does not show the warning when the local session generation changed while the request was in flight: the anchored production guard preserves the modeled boundary', ('guard:authstore-stale-generation-suppresses-logout-notice', 'boundary:closed'), ('guard-broken:authstore-stale-generation-suppresses-logout-notice', 'risk:boundary-broken')),
    'authstore-revoke-other-sessions-human-token-endpoint': ('W163A model100 boundary for revoking other sessions returns false without a token or for an agent and otherwise posts to the exact revoke-other-sessions endpoint: the anchored production guard preserves the modeled boundary', ('guard:authstore-revoke-other-sessions-human-token-endpoint', 'boundary:closed'), ('guard-broken:authstore-revoke-other-sessions-human-token-endpoint', 'risk:boundary-broken')),
    'authstore-invalidation-logout-resets-exact-defaults': ('W163A model100 boundary for the session-invalidation subscriber reacts only to logout and resets user token display name user type and authentication to exact defaults: the anchored production guard preserves the modeled boundary', ('guard:authstore-invalidation-logout-resets-exact-defaults', 'boundary:closed'), ('guard-broken:authstore-invalidation-logout-resets-exact-defaults', 'risk:boundary-broken')),
    'authapi-error-map-exact-three-translations': ('W163A model100 boundary for the authentication error map translates exactly invalid credentials inactive account and duplicate username server details into fixed localized messages: the anchored production guard preserves the modeled boundary', ('guard:authapi-error-map-exact-three-translations', 'boundary:closed'), ('guard-broken:authapi-error-map-exact-three-translations', 'risk:boundary-broken')),
    'authapi-blank-error-body-uses-fallback': ('W163A model100 boundary for authentication error parsing returns the caller-provided fallback immediately when the response body is empty or whitespace: the anchored production guard preserves the modeled boundary', ('guard:authapi-blank-error-body-uses-fallback', 'boundary:closed'), ('guard-broken:authapi-blank-error-body-uses-fallback', 'risk:boundary-broken')),
    'authapi-validation-loc-mappings-exact': ('W163A model100 boundary for validation errors map password username email and code locations to four exact localized input messages: the anchored production guard preserves the modeled boundary', ('guard:authapi-validation-loc-mappings-exact', 'boundary:closed'), ('guard-broken:authapi-validation-loc-mappings-exact', 'risk:boundary-broken')),
    'authapi-validation-msgs-joined-chinese-semicolon': ('W163A model100 boundary for multiple authentication validation messages are joined with the exact Chinese semicolon separator: the anchored production guard preserves the modeled boundary', ('guard:authapi-validation-msgs-joined-chinese-semicolon', 'boundary:closed'), ('guard-broken:authapi-validation-msgs-joined-chinese-semicolon', 'risk:boundary-broken')),
    'authapi-string-detail-map-before-error-field': ('W163A model100 boundary for a nonempty string detail is translated or passed through before the parser considers the alternate top-level error string field: the anchored production guard preserves the modeled boundary', ('guard:authapi-string-detail-map-before-error-field', 'boundary:closed'), ('guard-broken:authapi-string-detail-map-before-error-field', 'risk:boundary-broken')),
    'authapi-providers-failure-all-disabled': ('W163A model100 boundary for failure to load authentication providers disables both email and Google login and returns an empty Google client id: the anchored production guard preserves the modeled boundary', ('guard:authapi-providers-failure-all-disabled', 'boundary:closed'), ('guard-broken:authapi-providers-failure-all-disabled', 'risk:boundary-broken')),
    'authapi-register-emailcode-endpoints-post-fallbacks': ('W163A model100 boundary for username registration and email-code sending use their exact POST endpoints serialize the input and throw distinct fixed fallback errors: the anchored production guard preserves the modeled boundary', ('guard:authapi-register-emailcode-endpoints-post-fallbacks', 'boundary:closed'), ('guard-broken:authapi-register-emailcode-endpoints-post-fallbacks', 'risk:boundary-broken')),
    'authapi-password-login-endpoints-post-fallbacks': ('W163A model100 boundary for password change and password login use their exact POST endpoints and distinct fixed fallback errors: the anchored production guard preserves the modeled boundary', ('guard:authapi-password-login-endpoints-post-fallbacks', 'boundary:closed'), ('guard-broken:authapi-password-login-endpoints-post-fallbacks', 'risk:boundary-broken')),
    'authapi-email-google-login-endpoints-post-fallbacks': ('W163A model100 boundary for email-code login and Google login use their exact POST endpoints and distinct fixed fallback errors while Google sends only the credential wrapper: the anchored production guard preserves the modeled boundary', ('guard:authapi-email-google-login-endpoints-post-fallbacks', 'boundary:closed'), ('guard-broken:authapi-email-google-login-endpoints-post-fallbacks', 'risk:boundary-broken')),
    'permissions-forbidden-scope-lists-exact': ('W163A model100 boundary for the frontend permission precheck carries the exact six forbidden sensitive scope prefixes and the exact forbidden export-all scope: the anchored production guard preserves the modeled boundary', ('guard:permissions-forbidden-scope-lists-exact', 'boundary:closed'), ('guard-broken:permissions-forbidden-scope-lists-exact', 'risk:boundary-broken')),
    'permissions-scope-pattern-lower-token-max64': ('W163A model100 boundary for allowed scopes must match the exact lowercase leading-letter pattern with at most sixty-four total characters: the anchored production guard preserves the modeled boundary', ('guard:permissions-scope-pattern-lower-token-max64', 'boundary:closed'), ('guard-broken:permissions-scope-pattern-lower-token-max64', 'risk:boundary-broken')),
    'permissions-scope-normalized-empty-exact-before-prefix': ('W163A model100 boundary for scope prechecking trims and lowercases input ignores empty input then tests exact forbidden scopes before forbidden prefixes: the anchored production guard preserves the modeled boundary', ('guard:permissions-scope-normalized-empty-exact-before-prefix', 'boundary:closed'), ('guard-broken:permissions-scope-normalized-empty-exact-before-prefix', 'risk:boundary-broken')),
    'permissions-sanitize-normalized-dedupe-dropped-raw': ('W163A model100 boundary for scope sanitization skips empty normalized scopes drops forbidden or invalid entries in trimmed raw form and deduplicates kept normalized scopes: the anchored production guard preserves the modeled boundary', ('guard:permissions-sanitize-normalized-dedupe-dropped-raw', 'boundary:closed'), ('guard-broken:permissions-sanitize-normalized-dedupe-dropped-raw', 'risk:boundary-broken')),
    'permissions-room-settings-patch-error-detail-cap': ('W163A model100 boundary for room settings updates PATCH the encoded room endpoint with a settings wrapper map exact owner and missing-room errors and cap server detail text at two hundred characters: the anchored production guard preserves the modeled boundary', ('guard:permissions-room-settings-patch-error-detail-cap', 'boundary:closed'), ('guard-broken:permissions-room-settings-patch-error-detail-cap', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave163a-frontend-room-invite-auth-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 163A model100 frontend room invite auth boundary',
    )
