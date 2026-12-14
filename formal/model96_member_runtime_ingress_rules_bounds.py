"""Wave 159A model96 member runtime lease, maintenance, ingress, rules, sender policy, restart, outbound filter, and trust-frame boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 158A PR #466 baseline 5,273 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave159a-member-runtime-ingress-rules-outbound-boundary'

CASE_ORDER = (
    'lease-unverified-seat-starts-aborted-stale',
    'lease-seat-signal-stopping-poller-or-lifetime',
    'lease-operation-signal-local-override-then-seat',
    'lease-seat-unavailable-mirrors-current-signal',
    'lease-guarded-fetch-throws-before-network-and-links-signals',
    'lease-mark-stopping-latches-and-aborts-lifetime',
    'maintenance-consent-reconciler-single-flight-finally-reset',
    'maintenance-expiry-failure-logged-receipt-still-runs',
    'maintenance-settled-state-emitted-only-change-and-transition',
    'maintenance-invalid-ledger-no-checkpoint-write',
    'maintenance-checkpoint-signed-and-secure-before-upload',
    'maintenance-upload-requires-config-token-and-newer-seq',
    'maintenance-upload-signal-endpoint-close-and-ack-ok-only',
    'maintenance-timer-lane-gates-thirty-seconds-unrefed',
    'roomconn-ensure-peers-syncall-before-context-member-diff-add',
    'roomconn-roster-nonstring-self-address-or-name-rejected',
    'roomconn-roster-address-lowercase-exact-hex',
    'roomconn-roster-control-name-rejected-before-128-cap',
    'roomconn-replace-roster-sync-clear-refill-stable-identities',
    'roomconn-peer-refresh-single-flight-finally-reset',
    'roomconn-null-peer-response-preserves-roster',
    'roomconn-validated-roster-before-names-and-replacement',
    'roomconn-restore-singleflight-seat-signal-around-syncs',
    'roomconn-missing-group-terminal-after-observed-or-grace',
    'roomconn-mcp-send-exact-room-active-filter-before-send',
    'streamrestart-jitter-unit-finite-clamped-or-half',
    'streamrestart-random-throw-falls-back-half',
    'streamrestart-exponential-capped-jitter-floor-one',
    'streamrestart-stable-input-positive-int32-or-60s',
    'streamrestart-failure-increments-and-stop-errors-contained',
    'streamrestart-sleep-rejection-contained-and-stop-rechecked',
    'streamrestart-stop-failure-queues-without-start',
    'streamrestart-start-failure-self-queues-retry',
    'streamrestart-stable-reset-after-success-unrefed-replaced',
    'streamrestart-stop-aborts-cancels-and-clears',
    'ingress-seat-unavailable-first-drop',
    'ingress-unknown-type-before-room-routing',
    'ingress-nonroom-admits-standalone-exact-type',
    'ingress-dm-handoff-explicit-or-default-drop',
    'ingress-bound-group-exact-id-and-active-true',
    'ingress-dm-handoff-separate-whitelist-no-group-policy',
    'ingress-skip-log-fixed-fields-kind-no-content-ids',
    'rules-hard-forbidden-prefixes-and-scopes-exact',
    'rules-normalization-bounded-valid-decisions-magic-safe',
    'rules-default-star-ask-under-local-overrides',
    'rules-magic-key-cannot-before-hard-check',
    'rules-hard-cannot-beats-actor-and-house',
    'rules-actor-before-house-own-property-only',
    'rules-legacy-data-allow-means-ask-never-allow',
    'rules-hub-normalization-capped-versioned-and-downgraded',
    'rules-hub-merge-never-widens-local-floor-or-scope',
    'rules-team-prompt-bounded-and-nonauthoritative',
    'sender-parse-list-trim-lowercase-exact-addresses',
    'sender-roster-nonarray-empty-or-over4096-empty',
    'sender-roster-malformed-member-or-address-whole-empty',
    'sender-cache-constructor-validates-ttl-and-limit',
    'sender-expired-entry-deleted-synchronously-before-refresh',
    'sender-stale-grace-half-ttl-same-version-not-force',
    'sender-latest-nonempty-same-epoch-write-bounded',
    'sender-authorization-type-and-address-shape-failclosed',
    'sender-revoked-force-refresh-epoch-recheck-removal-failclosed',
    'turn-word-and-broadcast-regex-exact',
    'turn-candidates-trim-dedupe-casefold-longest-first',
    'turn-at-inside-word-skipped-and-boundary-required',
    'turn-direct-broadcast-before-safe-modulo-turn',
    'outbound-approved-days-normalized-three-letter-codes',
    'outbound-unapproved-weekday-blocks-before-redaction',
    'outbound-sensitive-keywords-len-over-one-escaped-global-redaction',
    'trust-utf8-prefix-never-splits-characters',
    'trust-owner-requires-verified-exact-human-sender-within-field-cap',
    'trust-json-escapes-dangerous-unicode-and-angle-wrapper',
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
    'lease-unverified-seat-starts-aborted-stale': ('W159A model96 boundary for an unverified managed seat begins with an already aborted stale_lease AbortError signal: the anchored production guard preserves the modeled boundary', ('guard:lease-unverified-seat-starts-aborted-stale', 'boundary:closed'), ('guard-broken:lease-unverified-seat-starts-aborted-stale', 'risk:boundary-broken')),
    'lease-seat-signal-stopping-poller-or-lifetime': ('W159A model96 boundary for seatSignal selects lifetime while stopping otherwise the current poller signal then unverified for managed seats and lifetime for unmanaged seats: the anchored production guard preserves the modeled boundary', ('guard:lease-seat-signal-stopping-poller-or-lifetime', 'boundary:closed'), ('guard-broken:lease-seat-signal-stopping-poller-or-lifetime', 'risk:boundary-broken')),
    'lease-operation-signal-local-override-then-seat': ('W159A model96 boundary for operationSignal prefers the AsyncLocalStorage operation scope and falls back to the current seat signal: the anchored production guard preserves the modeled boundary', ('guard:lease-operation-signal-local-override-then-seat', 'boundary:closed'), ('guard-broken:lease-operation-signal-local-override-then-seat', 'risk:boundary-broken')),
    'lease-seat-unavailable-mirrors-current-signal': ('W159A model96 boundary for seat unavailability is exactly the aborted state of the currently selected seat signal: the anchored production guard preserves the modeled boundary', ('guard:lease-seat-unavailable-mirrors-current-signal', 'boundary:closed'), ('guard-broken:lease-seat-unavailable-mirrors-current-signal', 'risk:boundary-broken')),
    'lease-guarded-fetch-throws-before-network-and-links-signals': ('W159A model96 boundary for guarded fetch throws before any network call when the operation is aborted and otherwise links the caller signal with the lease signal: the anchored production guard preserves the modeled boundary', ('guard:lease-guarded-fetch-throws-before-network-and-links-signals', 'boundary:closed'), ('guard-broken:lease-guarded-fetch-throws-before-network-and-links-signals', 'risk:boundary-broken')),
    'lease-mark-stopping-latches-and-aborts-lifetime': ('W159A model96 boundary for markStopping latches the stopping flag and aborts the lease lifetime signal: the anchored production guard preserves the modeled boundary', ('guard:lease-mark-stopping-latches-and-aborts-lifetime', 'boundary:closed'), ('guard-broken:lease-mark-stopping-latches-and-aborts-lifetime', 'risk:boundary-broken')),
    'maintenance-consent-reconciler-single-flight-finally-reset': ('W159A model96 boundary for consent reconciliation is single-flighted on one promise and clears that promise only in finally: the anchored production guard preserves the modeled boundary', ('guard:maintenance-consent-reconciler-single-flight-finally-reset', 'boundary:closed'), ('guard-broken:maintenance-consent-reconciler-single-flight-finally-reset', 'risk:boundary-broken')),
    'maintenance-expiry-failure-logged-receipt-still-runs': ('W159A model96 boundary for a consent expiry failure is logged with the fixed consent_expiry_failed marker and does not prevent receipt resend from running: the anchored production guard preserves the modeled boundary', ('guard:maintenance-expiry-failure-logged-receipt-still-runs', 'boundary:closed'), ('guard-broken:maintenance-expiry-failure-logged-receipt-still-runs', 'risk:boundary-broken')),
    'maintenance-settled-state-emitted-only-change-and-transition': ('W159A model96 boundary for the settled consent work state is emitted only when at least one item changed and the observed work state object changed during reconciliation: the anchored production guard preserves the modeled boundary', ('guard:maintenance-settled-state-emitted-only-change-and-transition', 'boundary:closed'), ('guard-broken:maintenance-settled-state-emitted-only-change-and-transition', 'risk:boundary-broken')),
    'maintenance-invalid-ledger-no-checkpoint-write': ('W159A model96 boundary for checkpoint writing stops before selecting a room or signing when ledger verification fails or has no head: the anchored production guard preserves the modeled boundary', ('guard:maintenance-invalid-ledger-no-checkpoint-write', 'boundary:closed'), ('guard-broken:maintenance-invalid-ledger-no-checkpoint-write', 'risk:boundary-broken')),
    'maintenance-checkpoint-signed-and-secure-before-upload': ('W159A model96 boundary for the ledger checkpoint is projected signed and written through the secure JSON file boundary before any Hub upload is attempted: the anchored production guard preserves the modeled boundary', ('guard:maintenance-checkpoint-signed-and-secure-before-upload', 'boundary:closed'), ('guard-broken:maintenance-checkpoint-signed-and-secure-before-upload', 'risk:boundary-broken')),
    'maintenance-upload-requires-config-token-and-newer-seq': ('W159A model96 boundary for checkpoint upload requires seat id Hub origin room id current token and a head sequence newer than the last acknowledged upload: the anchored production guard preserves the modeled boundary', ('guard:maintenance-upload-requires-config-token-and-newer-seq', 'boundary:closed'), ('guard-broken:maintenance-upload-requires-config-token-and-newer-seq', 'risk:boundary-broken')),
    'maintenance-upload-signal-endpoint-close-and-ack-ok-only': ('W159A model96 boundary for checkpoint upload combines lifetime with current authorization posts only projected checkpoints to the exact room endpoint closes the response body and advances the acknowledged sequence only for an OK response: the anchored production guard preserves the modeled boundary', ('guard:maintenance-upload-signal-endpoint-close-and-ack-ok-only', 'boundary:closed'), ('guard-broken:maintenance-upload-signal-endpoint-close-and-ack-ok-only', 'risk:boundary-broken')),
    'maintenance-timer-lane-gates-thirty-seconds-unrefed': ('W159A model96 boundary for the thirty-second unrefed maintenance timer runs consent only for an active available seat while ledger and room settings run every tick and revocation remains readiness-gated: the anchored production guard preserves the modeled boundary', ('guard:maintenance-timer-lane-gates-thirty-seconds-unrefed', 'boundary:closed'), ('guard-broken:maintenance-timer-lane-gates-thirty-seconds-unrefed', 'risk:boundary-broken')),
    'roomconn-ensure-peers-syncall-before-context-member-diff-add': ('W159A model96 boundary for peer repair syncs all conversations before reading the exact group context members and adds only the computed missing peer addresses: the anchored production guard preserves the modeled boundary', ('guard:roomconn-ensure-peers-syncall-before-context-member-diff-add', 'boundary:closed'), ('guard-broken:roomconn-ensure-peers-syncall-before-context-member-diff-add', 'risk:boundary-broken')),
    'roomconn-roster-nonstring-self-address-or-name-rejected': ('W159A model96 boundary for seat roster construction rejects a non-string self address or any non-string peer address or display name before mutating existing state: the anchored production guard preserves the modeled boundary', ('guard:roomconn-roster-nonstring-self-address-or-name-rejected', 'boundary:closed'), ('guard-broken:roomconn-roster-nonstring-self-address-or-name-rejected', 'risk:boundary-broken')),
    'roomconn-roster-address-lowercase-exact-hex': ('W159A model96 boundary for seat roster addresses are lowercased and must exactly match forty lowercase hexadecimal digits after 0x: the anchored production guard preserves the modeled boundary', ('guard:roomconn-roster-address-lowercase-exact-hex', 'boundary:closed'), ('guard-broken:roomconn-roster-address-lowercase-exact-hex', 'risk:boundary-broken')),
    'roomconn-roster-control-name-rejected-before-128-cap': ('W159A model96 boundary for seat roster display names reject Unicode control or surrogate code points before truncation to one hundred twenty-eight code points: the anchored production guard preserves the modeled boundary', ('guard:roomconn-roster-control-name-rejected-before-128-cap', 'boundary:closed'), ('guard-broken:roomconn-roster-control-name-rejected-before-128-cap', 'risk:boundary-broken')),
    'roomconn-replace-roster-sync-clear-refill-stable-identities': ('W159A model96 boundary for seat roster replacement synchronously clears and refills the existing Set and Map so observers keep stable collection identities: the anchored production guard preserves the modeled boundary', ('guard:roomconn-replace-roster-sync-clear-refill-stable-identities', 'boundary:closed'), ('guard-broken:roomconn-replace-roster-sync-clear-refill-stable-identities', 'risk:boundary-broken')),
    'roomconn-peer-refresh-single-flight-finally-reset': ('W159A model96 boundary for seat peer refresh is single-flighted with refreshingPeers and always resets that flag in finally: the anchored production guard preserves the modeled boundary', ('guard:roomconn-peer-refresh-single-flight-finally-reset', 'boundary:closed'), ('guard-broken:roomconn-peer-refresh-single-flight-finally-reset', 'risk:boundary-broken')),
    'roomconn-null-peer-response-preserves-roster': ('W159A model96 boundary for a null Hub peer response returns before roster construction or replacement so the prior roster is preserved: the anchored production guard preserves the modeled boundary', ('guard:roomconn-null-peer-response-preserves-roster', 'boundary:closed'), ('guard-broken:roomconn-null-peer-response-preserves-roster', 'risk:boundary-broken')),
    'roomconn-validated-roster-before-names-and-replacement': ('W159A model96 boundary for peer refresh fully builds and validates the replacement roster before deriving display names or touching live collections: the anchored production guard preserves the modeled boundary', ('guard:roomconn-validated-roster-before-names-and-replacement', 'boundary:closed'), ('guard-broken:roomconn-validated-roster-before-names-and-replacement', 'risk:boundary-broken')),
    'roomconn-restore-singleflight-seat-signal-around-syncs': ('W159A model96 boundary for encrypted room restoration is single-flighted captures the current seat signal once and checks it before and after conversation synchronization: the anchored production guard preserves the modeled boundary', ('guard:roomconn-restore-singleflight-seat-signal-around-syncs', 'boundary:closed'), ('guard-broken:roomconn-restore-singleflight-seat-signal-around-syncs', 'risk:boundary-broken')),
    'roomconn-missing-group-terminal-after-observed-or-grace': ('W159A model96 boundary for a missing active group becomes terminal only after it was once observed or the bounded join grace has elapsed: the anchored production guard preserves the modeled boundary', ('guard:roomconn-missing-group-terminal-after-observed-or-grace', 'boundary:closed'), ('guard-broken:roomconn-missing-group-terminal-after-observed-or-grace', 'risk:boundary-broken')),
    'roomconn-mcp-send-exact-room-active-filter-before-send': ('W159A model96 boundary for the MCP send path requires the exact active room and rejects blocked transformed blank or envelope-prefixed outbound text before sendText: the anchored production guard preserves the modeled boundary', ('guard:roomconn-mcp-send-exact-room-active-filter-before-send', 'boundary:closed'), ('guard-broken:roomconn-mcp-send-exact-room-active-filter-before-send', 'risk:boundary-broken')),
    'streamrestart-jitter-unit-finite-clamped-or-half': ('W159A model96 boundary for restart jitter input is finite-clamped into zero through point nine nine nine nine nine nine and invalid input becomes one half: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-jitter-unit-finite-clamped-or-half', 'boundary:closed'), ('guard-broken:streamrestart-jitter-unit-finite-clamped-or-half', 'risk:boundary-broken')),
    'streamrestart-random-throw-falls-back-half': ('W159A model96 boundary for a throwing random source cannot escape restart delay calculation and falls back to one half: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-random-throw-falls-back-half', 'boundary:closed'), ('guard-broken:streamrestart-random-throw-falls-back-half', 'risk:boundary-broken')),
    'streamrestart-exponential-capped-jitter-floor-one': ('W159A model96 boundary for restart delay is exponential up to the configured cap multiplied by half-to-one jitter and returned as an integer of at least one millisecond: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-exponential-capped-jitter-floor-one', 'boundary:closed'), ('guard-broken:streamrestart-exponential-capped-jitter-floor-one', 'risk:boundary-broken')),
    'streamrestart-stable-input-positive-int32-or-60s': ('W159A model96 boundary for stable reset delay accepts only positive finite input capped at the timer int32 maximum and otherwise defaults to sixty seconds: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-stable-input-positive-int32-or-60s', 'boundary:closed'), ('guard-broken:streamrestart-stable-input-positive-int32-or-60s', 'risk:boundary-broken')),
    'streamrestart-failure-increments-and-stop-errors-contained': ('W159A model96 boundary for each restart increments the failure count before stopping and both asynchronous and synchronous stop failures are contained and observed: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-failure-increments-and-stop-errors-contained', 'boundary:closed'), ('guard-broken:streamrestart-failure-increments-and-stop-errors-contained', 'risk:boundary-broken')),
    'streamrestart-sleep-rejection-contained-and-stop-rechecked': ('W159A model96 boundary for injected sleep failures are contained recheck the stopped state and otherwise wait the same backoff before continuing: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-sleep-rejection-contained-and-stop-rechecked', 'boundary:closed'), ('guard-broken:streamrestart-sleep-rejection-contained-and-stop-rechecked', 'risk:boundary-broken')),
    'streamrestart-stop-failure-queues-without-start': ('W159A model96 boundary for a failed stop never reaches start and instead queues another supervised restart while the stream is not stopped: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-stop-failure-queues-without-start', 'boundary:closed'), ('guard-broken:streamrestart-stop-failure-queues-without-start', 'risk:boundary-broken')),
    'streamrestart-start-failure-self-queues-retry': ('W159A model96 boundary for a failed start queues another supervised retry because no later stream error can be relied on: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-start-failure-self-queues-retry', 'boundary:closed'), ('guard-broken:streamrestart-start-failure-self-queues-retry', 'risk:boundary-broken')),
    'streamrestart-stable-reset-after-success-unrefed-replaced': ('W159A model96 boundary for the stable failure reset is armed only after successful start and replaces the prior unrefed timer: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-stable-reset-after-success-unrefed-replaced', 'boundary:closed'), ('guard-broken:streamrestart-stable-reset-after-success-unrefed-replaced', 'risk:boundary-broken')),
    'streamrestart-stop-aborts-cancels-and-clears': ('W159A model96 boundary for supervisor stop latches stopped aborts backoff cancellation clears the stable timer and resolves any cancellable sleep: the anchored production guard preserves the modeled boundary', ('guard:streamrestart-stop-aborts-cancels-and-clears', 'boundary:closed'), ('guard-broken:streamrestart-stop-aborts-cancels-and-clears', 'risk:boundary-broken')),
    'ingress-seat-unavailable-first-drop': ('W159A model96 boundary for seat unavailability is the first ingress check and drops before conversation type routing: the anchored production guard preserves the modeled boundary', ('guard:ingress-seat-unavailable-first-drop', 'boundary:closed'), ('guard-broken:ingress-seat-unavailable-first-drop', 'risk:boundary-broken')),
    'ingress-unknown-type-before-room-routing': ('W159A model96 boundary for a non-boolean conversation type is dropped before standalone room or DM routing: the anchored production guard preserves the modeled boundary', ('guard:ingress-unknown-type-before-room-routing', 'boundary:closed'), ('guard-broken:ingress-unknown-type-before-room-routing', 'risk:boundary-broken')),
    'ingress-nonroom-admits-standalone-exact-type': ('W159A model96 boundary for non-room seats admit conversations only as the exact standalone group or standalone DM channel implied by the boolean type: the anchored production guard preserves the modeled boundary', ('guard:ingress-nonroom-admits-standalone-exact-type', 'boundary:closed'), ('guard-broken:ingress-nonroom-admits-standalone-exact-type', 'risk:boundary-broken')),
    'ingress-dm-handoff-explicit-or-default-drop': ('W159A model96 boundary for a room-seat DM enters the handoff channel only when explicitly enabled and otherwise drops by default: the anchored production guard preserves the modeled boundary', ('guard:ingress-dm-handoff-explicit-or-default-drop', 'boundary:closed'), ('guard-broken:ingress-dm-handoff-explicit-or-default-drop', 'risk:boundary-broken')),
    'ingress-bound-group-exact-id-and-active-true': ('W159A model96 boundary for bound group admission requires a configured active id exact conversation equality and conversationActive exactly true: the anchored production guard preserves the modeled boundary', ('guard:ingress-bound-group-exact-id-and-active-true', 'boundary:closed'), ('guard-broken:ingress-bound-group-exact-id-and-active-true', 'risk:boundary-broken')),
    'ingress-dm-handoff-separate-whitelist-no-group-policy': ('W159A model96 boundary for DM handoff authorization uses only its separate sender whitelist and returns before any group member policy can widen it: the anchored production guard preserves the modeled boundary', ('guard:ingress-dm-handoff-separate-whitelist-no-group-policy', 'boundary:closed'), ('guard-broken:ingress-dm-handoff-separate-whitelist-no-group-policy', 'risk:boundary-broken')),
    'ingress-skip-log-fixed-fields-kind-no-content-ids': ('W159A model96 boundary for ingress skip logs expose only event reason coarse conversation kind and timestamp with no content sender or conversation identifier fields: the anchored production guard preserves the modeled boundary', ('guard:ingress-skip-log-fixed-fields-kind-no-content-ids', 'boundary:closed'), ('guard-broken:ingress-skip-log-fixed-fields-kind-no-content-ids', 'risk:boundary-broken')),
    'rules-hard-forbidden-prefixes-and-scopes-exact': ('W159A model96 boundary for the hard forbidden boundary is exactly the payment banking credentials password card and wallet prefixes plus data.export_all: the anchored production guard preserves the modeled boundary', ('guard:rules-hard-forbidden-prefixes-and-scopes-exact', 'boundary:closed'), ('guard-broken:rules-hard-forbidden-prefixes-and-scopes-exact', 'risk:boundary-broken')),
    'rules-normalization-bounded-valid-decisions-magic-safe': ('W159A model96 boundary for rule normalization bounds entry counts actor and scope lengths validates exact decisions normalizes keys and excludes object magic keys: the anchored production guard preserves the modeled boundary', ('guard:rules-normalization-bounded-valid-decisions-magic-safe', 'boundary:closed'), ('guard-broken:rules-normalization-bounded-valid-decisions-magic-safe', 'risk:boundary-broken')),
    'rules-default-star-ask-under-local-overrides': ('W159A model96 boundary for the factory default star ask rule is placed underneath configured house rules rather than replacing them: the anchored production guard preserves the modeled boundary', ('guard:rules-default-star-ask-under-local-overrides', 'boundary:closed'), ('guard-broken:rules-default-star-ask-under-local-overrides', 'risk:boundary-broken')),
    'rules-magic-key-cannot-before-hard-check': ('W159A model96 boundary for object magic scope or actor keys return cannot before any hard forbidden or configurable rule lookup: the anchored production guard preserves the modeled boundary', ('guard:rules-magic-key-cannot-before-hard-check', 'boundary:closed'), ('guard-broken:rules-magic-key-cannot-before-hard-check', 'risk:boundary-broken')),
    'rules-hard-cannot-beats-actor-and-house': ('W159A model96 boundary for hard forbidden scopes return cannot before actor-specific or house rules can allow them: the anchored production guard preserves the modeled boundary', ('guard:rules-hard-cannot-beats-actor-and-house', 'boundary:closed'), ('guard-broken:rules-hard-cannot-beats-actor-and-house', 'risk:boundary-broken')),
    'rules-actor-before-house-own-property-only': ('W159A model96 boundary for rule lookup gives exact own-property actor scope rules priority over exact own-property house rules: the anchored production guard preserves the modeled boundary', ('guard:rules-actor-before-house-own-property-only', 'boundary:closed'), ('guard-broken:rules-actor-before-house-own-property-only', 'risk:boundary-broken')),
    'rules-legacy-data-allow-means-ask-never-allow': ('W159A model96 boundary for legacy data allow entries map only to ask and never become automatic allow: the anchored production guard preserves the modeled boundary', ('guard:rules-legacy-data-allow-means-ask-never-allow', 'boundary:closed'), ('guard-broken:rules-legacy-data-allow-means-ask-never-allow', 'risk:boundary-broken')),
    'rules-hub-normalization-capped-versioned-and-downgraded': ('W159A model96 boundary for Hub room settings require a nonnegative integer version reject malformed roots cap scopes notes and markdown normalize scope shape and downgrade remote allow or ask to ask while preserving only cannot tightening: the anchored production guard preserves the modeled boundary', ('guard:rules-hub-normalization-capped-versioned-and-downgraded', 'boundary:closed'), ('guard-broken:rules-hub-normalization-capped-versioned-and-downgraded', 'risk:boundary-broken')),
    'rules-hub-merge-never-widens-local-floor-or-scope': ('W159A model96 boundary for Hub house rule merge never replaces local wildcard or scope rules and never inserts a suggestion less strict than the local floor: the anchored production guard preserves the modeled boundary', ('guard:rules-hub-merge-never-widens-local-floor-or-scope', 'boundary:closed'), ('guard-broken:rules-hub-merge-never-widens-local-floor-or-scope', 'risk:boundary-broken')),
    'rules-team-prompt-bounded-and-nonauthoritative': ('W159A model96 boundary for team configuration prompt text is trimmed to the four thousand ninety-six character cap and wrapped as non-authoritative background that cannot widen permissions or bypass approval: the anchored production guard preserves the modeled boundary', ('guard:rules-team-prompt-bounded-and-nonauthoritative', 'boundary:closed'), ('guard-broken:rules-team-prompt-bounded-and-nonauthoritative', 'risk:boundary-broken')),
    'sender-parse-list-trim-lowercase-exact-addresses': ('W159A model96 boundary for configured allowed senders are comma-split trimmed lowercased and filtered to exact forty-hex 0x addresses: the anchored production guard preserves the modeled boundary', ('guard:sender-parse-list-trim-lowercase-exact-addresses', 'boundary:closed'), ('guard-broken:sender-parse-list-trim-lowercase-exact-addresses', 'risk:boundary-broken')),
    'sender-roster-nonarray-empty-or-over4096-empty': ('W159A model96 boundary for group roster parsing returns an empty fail-closed set for non-array empty or over-four-thousand-ninety-six-member input: the anchored production guard preserves the modeled boundary', ('guard:sender-roster-nonarray-empty-or-over4096-empty', 'boundary:closed'), ('guard-broken:sender-roster-nonarray-empty-or-over4096-empty', 'risk:boundary-broken')),
    'sender-roster-malformed-member-or-address-whole-empty': ('W159A model96 boundary for any malformed member account identifiers or non-exact address makes the whole roster empty rather than partially trusted: the anchored production guard preserves the modeled boundary', ('guard:sender-roster-malformed-member-or-address-whole-empty', 'boundary:closed'), ('guard-broken:sender-roster-malformed-member-or-address-whole-empty', 'risk:boundary-broken')),
    'sender-cache-constructor-validates-ttl-and-limit': ('W159A model96 boundary for group member cache construction rejects nonfinite negative TTLs and non-integer or nonpositive group limits: the anchored production guard preserves the modeled boundary', ('guard:sender-cache-constructor-validates-ttl-and-limit', 'boundary:closed'), ('guard-broken:sender-cache-constructor-validates-ttl-and-limit', 'risk:boundary-broken')),
    'sender-expired-entry-deleted-synchronously-before-refresh': ('W159A model96 boundary for an expired cache entry is deleted in the synchronous pre-refresh section so it cannot be resurrected as fresh authorization: the anchored production guard preserves the modeled boundary', ('guard:sender-expired-entry-deleted-synchronously-before-refresh', 'boundary:closed'), ('guard-broken:sender-expired-entry-deleted-synchronously-before-refresh', 'risk:boundary-broken')),
    'sender-stale-grace-half-ttl-same-version-not-force': ('W159A model96 boundary for fetch failure may restore only a same-epoch same-version unexpired stale snapshot with at most half a TTL of grace and never for forced revocation refresh: the anchored production guard preserves the modeled boundary', ('guard:sender-stale-grace-half-ttl-same-version-not-force', 'boundary:closed'), ('guard-broken:sender-stale-grace-half-ttl-same-version-not-force', 'risk:boundary-broken')),
    'sender-latest-nonempty-same-epoch-write-bounded': ('W159A model96 boundary for only a latest-version nonempty same-epoch roster is written and cache growth evicts oldest groups down to the configured bound: the anchored production guard preserves the modeled boundary', ('guard:sender-latest-nonempty-same-epoch-write-bounded', 'boundary:closed'), ('guard-broken:sender-latest-nonempty-same-epoch-write-bounded', 'risk:boundary-broken')),
    'sender-authorization-type-and-address-shape-failclosed': ('W159A model96 boundary for sender authorization fails closed for non-boolean conversation type and non-exact lowercase forty-hex sender addresses: the anchored production guard preserves the modeled boundary', ('guard:sender-authorization-type-and-address-shape-failclosed', 'boundary:closed'), ('guard-broken:sender-authorization-type-and-address-shape-failclosed', 'risk:boundary-broken')),
    'sender-revoked-force-refresh-epoch-recheck-removal-failclosed': ('W159A model96 boundary for a revoked sender forces roster refresh must still be present must survive an exact epoch recheck and is reauthorized only when revocation removal succeeds: the anchored production guard preserves the modeled boundary', ('guard:sender-revoked-force-refresh-epoch-recheck-removal-failclosed', 'boundary:closed'), ('guard-broken:sender-revoked-force-refresh-epoch-recheck-removal-failclosed', 'risk:boundary-broken')),
    'turn-word-and-broadcast-regex-exact': ('W159A model96 boundary for turn detection uses Unicode letter number underscore hyphen word boundaries and broadcast mention only for @all or the exact Chinese collective form: the anchored production guard preserves the modeled boundary', ('guard:turn-word-and-broadcast-regex-exact', 'boundary:closed'), ('guard-broken:turn-word-and-broadcast-regex-exact', 'risk:boundary-broken')),
    'turn-candidates-trim-dedupe-casefold-longest-first': ('W159A model96 boundary for mention candidates are trimmed nonempty case-insensitively deduplicated and sorted longest first: the anchored production guard preserves the modeled boundary', ('guard:turn-candidates-trim-dedupe-casefold-longest-first', 'boundary:closed'), ('guard-broken:turn-candidates-trim-dedupe-casefold-longest-first', 'risk:boundary-broken')),
    'turn-at-inside-word-skipped-and-boundary-required': ('W159A model96 boundary for an at sign preceded by a word character is skipped and a candidate mention must end before another Unicode word or hyphen character: the anchored production guard preserves the modeled boundary', ('guard:turn-at-inside-word-skipped-and-boundary-required', 'boundary:closed'), ('guard-broken:turn-at-inside-word-skipped-and-boundary-required', 'risk:boundary-broken')),
    'turn-direct-broadcast-before-safe-modulo-turn': ('W159A model96 boundary for direct self mention is decided before broadcast mention and only then does a nonnegative safe integer turn index modulo participants decide the turn fallback: the anchored production guard preserves the modeled boundary', ('guard:turn-direct-broadcast-before-safe-modulo-turn', 'boundary:closed'), ('guard-broken:turn-direct-broadcast-before-safe-modulo-turn', 'risk:boundary-broken')),
    'outbound-approved-days-normalized-three-letter-codes': ('W159A model96 boundary for approved day names are trimmed lowercased and reduced to their first three letters before comparison: the anchored production guard preserves the modeled boundary', ('guard:outbound-approved-days-normalized-three-letter-codes', 'boundary:closed'), ('guard-broken:outbound-approved-days-normalized-three-letter-codes', 'risk:boundary-broken')),
    'outbound-unapproved-weekday-blocks-before-redaction': ('W159A model96 boundary for a mention of any English or Chinese weekday outside the approved set blocks the whole outbound text with null before sensitive-word redaction: the anchored production guard preserves the modeled boundary', ('guard:outbound-unapproved-weekday-blocks-before-redaction', 'boundary:closed'), ('guard-broken:outbound-unapproved-weekday-blocks-before-redaction', 'risk:boundary-broken')),
    'outbound-sensitive-keywords-len-over-one-escaped-global-redaction': ('W159A model96 boundary for sensitive keywords longer than one character are regex-escaped and replaced globally case-insensitively with the fixed redaction marker: the anchored production guard preserves the modeled boundary', ('guard:outbound-sensitive-keywords-len-over-one-escaped-global-redaction', 'boundary:closed'), ('guard-broken:outbound-sensitive-keywords-len-over-one-escaped-global-redaction', 'risk:boundary-broken')),
    'trust-utf8-prefix-never-splits-characters': ('W159A model96 boundary for UTF-8 truncation walks whole characters accumulates their byte widths and cuts only before a character that would cross the byte budget: the anchored production guard preserves the modeled boundary', ('guard:trust-utf8-prefix-never-splits-characters', 'boundary:closed'), ('guard-broken:trust-utf8-prefix-never-splits-characters', 'risk:boundary-broken')),
    'trust-owner-requires-verified-exact-human-sender-within-field-cap': ('W159A model96 boundary for owner trust requires a verified owner exact sender equality human role and sender byte length within the two hundred fifty-six byte field cap while all metadata fields and text are bounded: the anchored production guard preserves the modeled boundary', ('guard:trust-owner-requires-verified-exact-human-sender-within-field-cap', 'boundary:closed'), ('guard-broken:trust-owner-requires-verified-exact-human-sender-within-field-cap', 'risk:boundary-broken')),
    'trust-json-escapes-dangerous-unicode-and-angle-wrapper': ('W159A model96 boundary for trust-frame JSON escapes angle brackets and dangerous or non-ASCII default-ignorable Unicode after NFKC inspection inside fixed parlor owner or untrusted wrappers: the anchored production guard preserves the modeled boundary', ('guard:trust-json-escapes-dangerous-unicode-and-angle-wrapper', 'boundary:closed'), ('guard-broken:trust-json-escapes-dangerous-unicode-and-angle-wrapper', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model96-member-runtime-ingress-rules[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 159A model96 member runtime ingress rules outbound boundary',
    )
