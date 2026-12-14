"""Wave 164A model101 XMTP member onboarding, consent, policy, and group boundary facts.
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

MODEL = 'wave164a-member-onboarding-consent-policy-boundary'

CASE_ORDER = (
    'member-consent-ttl-kind-exact',
    'member-consent-expiry-clamped-date-max',
    'member-consent-transition-table-terminal-closed',
    'member-consent-corrupt-action-status-uncertain',
    'member-consent-load-rejects-corrupt-oversized-duplicates',
    'member-consent-copy-structured-clone-params',
    'member-consent-add-pending-caps-rollback',
    'member-consent-transition-legal-save-rollback',
    'member-consent-release-approval-only-approved',
    'member-consent-pending-receipts-outbox-states',
    'member-consent-patch-uncertain-no-status',
    'member-consent-deny-all-only-pending-approved-same-conversation',
    'member-consent-recover-executing-uncertain-save-rollback',
    'member-action-approve-revoked-or-expired-before-claim',
    'member-action-data-no-connector-releases-approval',
    'member-action-receipt-persisted-before-send',
    'member-action-completed-clears-outbox-ledger-hash',
    'member-action-params-hash-account-tamper-denied',
    'member-action-attempt-persisted-before-execute',
    'member-action-execute-throw-uncertain-never-replay',
    'member-action-receipt-signed-fields-bound',
    'member-action-refresh-preserves-result-rebinds-grant',
    'member-action-resend-flight-deduped-cap-backedoff',
    'member-action-send-failure-increments-count-stays-awaiting',
    'member-action-crash-recovery-signs-uncertain-once',
    'member-action-pending-resend-isolated-failures',
    'member-action-deny-expire-send-ledger',
    'member-action-expire-approved-never-executed',
    'member-action-local-empty-conversation-closes-no-send',
    'member-policy-normalize-lowercase-normalized-scopes',
    'member-policy-max-range-clamped-conservatively',
    'member-policy-load-nofollow-bounded-default',
    'member-policy-scope-known-task-run-constraintless',
    'member-policy-date-range-strict-utc-max',
    'member-sender-parse-allowed-exact-lowercase',
    'member-sender-nonhex-or-invalid-input-false',
    'member-sender-roster-shape-cap-fail-closed',
    'member-sender-cache-config-validated',
    'member-sender-stale-grace-half-ttl-never-force',
    'member-sender-invalidation-epoch-drops-cache',
    'member-sender-authorization-dm-group-epoch-revocation',
    'member-turn-direct-mention-boundary-longest',
    'member-turn-broadcast-exact-boundary',
    'member-turn-safe-index-modulo',
    'member-connect-redirect-empty-allowed-malformed-rejected',
    'member-connect-redirect-https-or-localhost-no-credential-hash',
    'member-invite-hubcall-timeout-bounded-status-zero',
    'member-invite-parse-url-or-bare-token',
    'member-invite-challenge-exact-six-lines',
    'member-invite-signed-proof-validates-before-sign',
    'member-groupmembers-lowercase-dedupe-wanted-order',
    'member-groupplan-env-trim-priority',
    'member-groupplan-hub-trim-priority-create-none',
    'member-groupplan-roomid-capped-controlfree-encoded',
    'member-groupplan-seatpeers-nonok-shape-null',
    'member-groupplan-hubgroup-nonok-throws-shape-null',
    'member-groupupdates-self-removal-exact-inbox',
    'member-groupupdates-membership-list-nonempty',
    'member-groupupdates-invalidate-only-active-group',
    'member-binding-owner-port-canonical-range',
    'member-binding-inputs-validated-before-fetch',
    'member-binding-post-encoded-bearer-group-only',
    'member-binding-close-body-nonok-throws',
    'member-envelope-request-rules-scope-before-queue',
    'member-envelope-action-schema-hash-account-before-queue',
    'member-envelope-response-outgoing-match-required',
    'member-envelope-action-result-double-signature-before-store',
    'member-envelope-member-revoked-unconfirmed-hint-ledger',
    'member-cli-flag-allowlist-duplicates-values-positionals',
    'member-cli-errors-safe-reason-or-classified-join',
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
    'member-consent-ttl-kind-exact': ('W164A model101 boundary for consent lifetime selects exactly twenty-four hours for action requests and ten minutes for data requests: the anchored production guard preserves the modeled boundary', ('guard:member-consent-ttl-kind-exact', 'boundary:closed'), ('guard-broken:member-consent-ttl-kind-exact', 'risk:boundary-broken')),
    'member-consent-expiry-clamped-date-max': ('W164A model101 boundary for consent expiry arithmetic clamps addition to the valid JavaScript date range and chooses no later than the kind TTL cap: the anchored production guard preserves the modeled boundary', ('guard:member-consent-expiry-clamped-date-max', 'boundary:closed'), ('guard-broken:member-consent-expiry-clamped-date-max', 'risk:boundary-broken')),
    'member-consent-transition-table-terminal-closed': ('W164A model101 boundary for consent transitions come only from the explicit table where completed denied expired and uncertain have no outbound edges: the anchored production guard preserves the modeled boundary', ('guard:member-consent-transition-table-terminal-closed', 'boundary:closed'), ('guard-broken:member-consent-transition-table-terminal-closed', 'risk:boundary-broken')),
    'member-consent-corrupt-action-status-uncertain': ('W164A model101 boundary for corrupted stored consent status fails closed to uncertain for action work and only data work may return to pending: the anchored production guard preserves the modeled boundary', ('guard:member-consent-corrupt-action-status-uncertain', 'boundary:closed'), ('guard-broken:member-consent-corrupt-action-status-uncertain', 'risk:boundary-broken')),
    'member-consent-load-rejects-corrupt-oversized-duplicates': ('W164A model101 boundary for consent-queue load uses a bounded no-follow read and refuses invalid JSON non-arrays dropped rows over-cap queues and duplicate request ids: the anchored production guard preserves the modeled boundary', ('guard:member-consent-load-rejects-corrupt-oversized-duplicates', 'boundary:closed'), ('guard-broken:member-consent-load-rejects-corrupt-oversized-duplicates', 'risk:boundary-broken')),
    'member-consent-copy-structured-clone-params': ('W164A model101 boundary for consent-queue reads return copied items with copied constraints and structured-cloned params so callers cannot mutate stored authority state: the anchored production guard preserves the modeled boundary', ('guard:member-consent-copy-structured-clone-params', 'boundary:closed'), ('guard-broken:member-consent-copy-structured-clone-params', 'risk:boundary-broken')),
    'member-consent-add-pending-caps-rollback': ('W164A model101 boundary for consent insertion rejects duplicates global pending caps and per-requester caps then rolls back the in-memory insertion when persistence fails: the anchored production guard preserves the modeled boundary', ('guard:member-consent-add-pending-caps-rollback', 'boundary:closed'), ('guard-broken:member-consent-add-pending-caps-rollback', 'risk:boundary-broken')),
    'member-consent-transition-legal-save-rollback': ('W164A model101 boundary for consent transition mutates only legal target states inside the serialized operation queue and restores the prior snapshot when saving fails: the anchored production guard preserves the modeled boundary', ('guard:member-consent-transition-legal-save-rollback', 'boundary:closed'), ('guard-broken:member-consent-transition-legal-save-rollback', 'risk:boundary-broken')),
    'member-consent-release-approval-only-approved': ('W164A model101 boundary for releasing an approval only affects rows still in approved status and returns them to pending before transport is attempted: the anchored production guard preserves the modeled boundary', ('guard:member-consent-release-approval-only-approved', 'boundary:closed'), ('guard-broken:member-consent-release-approval-only-approved', 'risk:boundary-broken')),
    'member-consent-pending-receipts-outbox-states': ('W164A model101 boundary for pending receipts are exactly rows with string outbox in awaiting-receipt or uncertain status so resend never rebuilds or replays execution: the anchored production guard preserves the modeled boundary', ('guard:member-consent-pending-receipts-outbox-states', 'boundary:closed'), ('guard-broken:member-consent-pending-receipts-outbox-states', 'risk:boundary-broken')),
    'member-consent-patch-uncertain-no-status': ('W164A model101 boundary for uncertain receipt patching accepts only uncertain rows and writes only receipt fields while never changing terminal status: the anchored production guard preserves the modeled boundary', ('guard:member-consent-patch-uncertain-no-status', 'boundary:closed'), ('guard-broken:member-consent-patch-uncertain-no-status', 'risk:boundary-broken')),
    'member-consent-deny-all-only-pending-approved-same-conversation': ('W164A model101 boundary for group revocation denial affects only pending or approved rows for the same requester and conversation while executing and receipt states remain truthful: the anchored production guard preserves the modeled boundary', ('guard:member-consent-deny-all-only-pending-approved-same-conversation', 'boundary:closed'), ('guard-broken:member-consent-deny-all-only-pending-approved-same-conversation', 'risk:boundary-broken')),
    'member-consent-recover-executing-uncertain-save-rollback': ('W164A model101 boundary for restart recovery converts executing rows to uncertain and persists that change with rollback on failure rather than replaying execution: the anchored production guard preserves the modeled boundary', ('guard:member-consent-recover-executing-uncertain-save-rollback', 'boundary:closed'), ('guard-broken:member-consent-recover-executing-uncertain-save-rollback', 'risk:boundary-broken')),
    'member-action-approve-revoked-or-expired-before-claim': ('W164A model101 boundary for approval checks requester revocation and expiry while the row is still pending before claiming it as approved: the anchored production guard preserves the modeled boundary', ('guard:member-action-approve-revoked-or-expired-before-claim', 'boundary:closed'), ('guard-broken:member-action-approve-revoked-or-expired-before-claim', 'risk:boundary-broken')),
    'member-action-data-no-connector-releases-approval': ('W164A model101 boundary for data approval failure before any disclosure releases the unused approval back to pending instead of losing the request: the anchored production guard preserves the modeled boundary', ('guard:member-action-data-no-connector-releases-approval', 'boundary:closed'), ('guard-broken:member-action-data-no-connector-releases-approval', 'risk:boundary-broken')),
    'member-action-receipt-persisted-before-send': ('W164A model101 boundary for disclosure and action receipts are persisted into outbox before any send attempt so a send failure can resend without rebuilding or re-executing: the anchored production guard preserves the modeled boundary', ('guard:member-action-receipt-persisted-before-send', 'boundary:closed'), ('guard-broken:member-action-receipt-persisted-before-send', 'risk:boundary-broken')),
    'member-action-completed-clears-outbox-ledger-hash': ('W164A model101 boundary for confirmed delivery transitions to completed clears outbox fields and appends a ledger entry carrying the grant payload hash: the anchored production guard preserves the modeled boundary', ('guard:member-action-completed-clears-outbox-ledger-hash', 'boundary:closed'), ('guard-broken:member-action-completed-clears-outbox-ledger-hash', 'risk:boundary-broken')),
    'member-action-params-hash-account-tamper-denied': ('W164A model101 boundary for approved action execution denies as tampered when either the params hash or bound account id differs from the approved immutable values: the anchored production guard preserves the modeled boundary', ('guard:member-action-params-hash-account-tamper-denied', 'boundary:closed'), ('guard-broken:member-action-params-hash-account-tamper-denied', 'risk:boundary-broken')),
    'member-action-attempt-persisted-before-execute': ('W164A model101 boundary for action execution first persists executing status with attempt-at so a crash inside the external side effect is distinguishable on restart: the anchored production guard preserves the modeled boundary', ('guard:member-action-attempt-persisted-before-execute', 'boundary:closed'), ('guard-broken:member-action-attempt-persisted-before-execute', 'risk:boundary-broken')),
    'member-action-execute-throw-uncertain-never-replay': ('W164A model101 boundary for connector execution exceptions are treated as uncertain because the external effect may already exist and are never automatically replayed: the anchored production guard preserves the modeled boundary', ('guard:member-action-execute-throw-uncertain-never-replay', 'boundary:closed'), ('guard-broken:member-action-execute-throw-uncertain-never-replay', 'risk:boundary-broken')),
    'member-action-receipt-signed-fields-bound': ('W164A model101 boundary for action-result signatures bind grant id request id params hash status receipt and summary so a forwarder cannot rewrite the execution outcome: the anchored production guard preserves the modeled boundary', ('guard:member-action-receipt-signed-fields-bound', 'boundary:closed'), ('guard-broken:member-action-receipt-signed-fields-bound', 'risk:boundary-broken')),
    'member-action-refresh-preserves-result-rebinds-grant': ('W164A model101 boundary for expiring outbox refresh keeps the original request scope audience payload hash and persisted result fields while only re-signing a fresh grant before persistence: the anchored production guard preserves the modeled boundary', ('guard:member-action-refresh-preserves-result-rebinds-grant', 'boundary:closed'), ('guard-broken:member-action-refresh-preserves-result-rebinds-grant', 'risk:boundary-broken')),
    'member-action-resend-flight-deduped-cap-backedoff': ('W164A model101 boundary for receipt resend deduplicates concurrent flights per queue and request enforces the ten-resend cap and uses bounded exponential backoff: the anchored production guard preserves the modeled boundary', ('guard:member-action-resend-flight-deduped-cap-backedoff', 'boundary:closed'), ('guard-broken:member-action-resend-flight-deduped-cap-backedoff', 'risk:boundary-broken')),
    'member-action-send-failure-increments-count-stays-awaiting': ('W164A model101 boundary for failed receipt resend increments the persisted resend count and keeps the row awaiting receipt instead of executing again: the anchored production guard preserves the modeled boundary', ('guard:member-action-send-failure-increments-count-stays-awaiting', 'boundary:closed'), ('guard-broken:member-action-send-failure-increments-count-stays-awaiting', 'risk:boundary-broken')),
    'member-action-crash-recovery-signs-uncertain-once': ('W164A model101 boundary for crash recovery signs at most one uncertain action receipt for recovered rows without an existing outbox and binds the approved params hash: the anchored production guard preserves the modeled boundary', ('guard:member-action-crash-recovery-signs-uncertain-once', 'boundary:closed'), ('guard-broken:member-action-crash-recovery-signs-uncertain-once', 'risk:boundary-broken')),
    'member-action-pending-resend-isolated-failures': ('W164A model101 boundary for pending receipt sweeps skip rows not yet due and isolate per-row failures so one bad receipt does not block the rest: the anchored production guard preserves the modeled boundary', ('guard:member-action-pending-resend-isolated-failures', 'boundary:closed'), ('guard-broken:member-action-pending-resend-isolated-failures', 'risk:boundary-broken')),
    'member-action-deny-expire-send-ledger': ('W164A model101 boundary for denial and expiry claim the terminal row before optional notification and append the matching denial or expiry ledger outcome: the anchored production guard preserves the modeled boundary', ('guard:member-action-deny-expire-send-ledger', 'boundary:closed'), ('guard-broken:member-action-deny-expire-send-ledger', 'risk:boundary-broken')),
    'member-action-expire-approved-never-executed': ('W164A model101 boundary for an approved row that never started execution can expire safely because no external side effect was attempted: the anchored production guard preserves the modeled boundary', ('guard:member-action-expire-approved-never-executed', 'boundary:closed'), ('guard-broken:member-action-expire-approved-never-executed', 'risk:boundary-broken')),
    'member-action-local-empty-conversation-closes-no-send': ('W164A model101 boundary for a local trigger with an empty conversation id closes receipt state locally without attempting a group send while still writing the ledger: the anchored production guard preserves the modeled boundary', ('guard:member-action-local-empty-conversation-closes-no-send', 'boundary:closed'), ('guard-broken:member-action-local-empty-conversation-closes-no-send', 'risk:boundary-broken')),
    'member-policy-normalize-lowercase-normalized-scopes': ('W164A model101 boundary for policy normalization lowercases account keys keeps only string scopes and canonicalizes each scope: the anchored production guard preserves the modeled boundary', ('guard:member-policy-normalize-lowercase-normalized-scopes', 'boundary:closed'), ('guard-broken:member-policy-normalize-lowercase-normalized-scopes', 'risk:boundary-broken')),
    'member-policy-max-range-clamped-conservatively': ('W164A model101 boundary for policy max-range normalization makes nonfinite or over-thirty-one-day input fourteen days clamps below-one input to one and floors valid values: the anchored production guard preserves the modeled boundary', ('guard:member-policy-max-range-clamped-conservatively', 'boundary:closed'), ('guard-broken:member-policy-max-range-clamped-conservatively', 'risk:boundary-broken')),
    'member-policy-load-nofollow-bounded-default': ('W164A model101 boundary for policy loading uses a no-follow bounded file read falls back to default only when the read is absent and otherwise parses or fails closed rather than silently widening policy: the anchored production guard preserves the modeled boundary', ('guard:member-policy-load-nofollow-bounded-default', 'boundary:closed'), ('guard-broken:member-policy-load-nofollow-bounded-default', 'risk:boundary-broken')),
    'member-policy-scope-known-task-run-constraintless': ('W164A model101 boundary for scope validation rejects unknown scopes and permits task-run without calendar-style constraints while all other scopes require constraints: the anchored production guard preserves the modeled boundary', ('guard:member-policy-scope-known-task-run-constraintless', 'boundary:closed'), ('guard-broken:member-policy-scope-known-task-run-constraintless', 'risk:boundary-broken')),
    'member-policy-date-range-strict-utc-max': ('W164A model101 boundary for calendar-like scopes parse strict UTC dates reject reversed ranges and enforce the policy maximum inclusive day count: the anchored production guard preserves the modeled boundary', ('guard:member-policy-date-range-strict-utc-max', 'boundary:closed'), ('guard-broken:member-policy-date-range-strict-utc-max', 'risk:boundary-broken')),
    'member-sender-parse-allowed-exact-lowercase': ('W164A model101 boundary for allowed-sender parsing trims lowercases and accepts only exact forty-hex-character Ethereum-style addresses: the anchored production guard preserves the modeled boundary', ('guard:member-sender-parse-allowed-exact-lowercase', 'boundary:closed'), ('guard-broken:member-sender-parse-allowed-exact-lowercase', 'risk:boundary-broken')),
    'member-sender-nonhex-or-invalid-input-false': ('W164A model101 boundary for sender authorization rejects nonboolean group input lowercases typed sender text and rejects anything that is not then an exact hex address before any group or allowlist decision: the anchored production guard preserves the modeled boundary', ('guard:member-sender-nonhex-or-invalid-input-false', 'boundary:closed'), ('guard-broken:member-sender-nonhex-or-invalid-input-false', 'risk:boundary-broken')),
    'member-sender-roster-shape-cap-fail-closed': ('W164A model101 boundary for group roster parsing rejects empty over-four-thousand-ninety-six-member malformed or invalid-identifier rosters by returning no members: the anchored production guard preserves the modeled boundary', ('guard:member-sender-roster-shape-cap-fail-closed', 'boundary:closed'), ('guard-broken:member-sender-roster-shape-cap-fail-closed', 'risk:boundary-broken')),
    'member-sender-cache-config-validated': ('W164A model101 boundary for group-member cache construction rejects nonfinite negative TTLs and noninteger or nonpositive group caps: the anchored production guard preserves the modeled boundary', ('guard:member-sender-cache-config-validated', 'boundary:closed'), ('guard-broken:member-sender-cache-config-validated', 'risk:boundary-broken')),
    'member-sender-stale-grace-half-ttl-never-force': ('W164A model101 boundary for roster fetch failure may restore only an unexpired stale snapshot for at most half a TTL and never on a forced revocation refresh: the anchored production guard preserves the modeled boundary', ('guard:member-sender-stale-grace-half-ttl-never-force', 'boundary:closed'), ('guard-broken:member-sender-stale-grace-half-ttl-never-force', 'risk:boundary-broken')),
    'member-sender-invalidation-epoch-drops-cache': ('W164A model101 boundary for group invalidation advances a bounded epoch map deletes the cached roster and causes stale refresh results to authorize nobody: the anchored production guard preserves the modeled boundary', ('guard:member-sender-invalidation-epoch-drops-cache', 'boundary:closed'), ('guard-broken:member-sender-invalidation-epoch-drops-cache', 'risk:boundary-broken')),
    'member-sender-authorization-dm-group-epoch-revocation': ('W164A model101 boundary for sender authorization uses explicit allowlist only outside groups and inside groups requires current membership stable cache epoch and revocation removal success before reauthorizing: the anchored production guard preserves the modeled boundary', ('guard:member-sender-authorization-dm-group-epoch-revocation', 'boundary:closed'), ('guard-broken:member-sender-authorization-dm-group-epoch-revocation', 'risk:boundary-broken')),
    'member-turn-direct-mention-boundary-longest': ('W164A model101 boundary for direct mention detection deduplicates candidates sorts longest first and requires nonword nonhyphen boundaries before treating the self mention as authoritative: the anchored production guard preserves the modeled boundary', ('guard:member-turn-direct-mention-boundary-longest', 'boundary:closed'), ('guard-broken:member-turn-direct-mention-boundary-longest', 'risk:boundary-broken')),
    'member-turn-broadcast-exact-boundary': ('W164A model101 boundary for broadcast mention detection matches only boundary-delimited all or Chinese all-forms and never arbitrary substrings: the anchored production guard preserves the modeled boundary', ('guard:member-turn-broadcast-exact-boundary', 'boundary:closed'), ('guard-broken:member-turn-broadcast-exact-boundary', 'risk:boundary-broken')),
    'member-turn-safe-index-modulo': ('W164A model101 boundary for turn selection uses a nonnegative safe integer turn index or zero and compares the modulo-selected participant case-insensitively with self: the anchored production guard preserves the modeled boundary', ('guard:member-turn-safe-index-modulo', 'boundary:closed'), ('guard-broken:member-turn-safe-index-modulo', 'risk:boundary-broken')),
    'member-connect-redirect-empty-allowed-malformed-rejected': ('W164A model101 boundary for connect redirect validation allows only absent or empty input and rejects nonstrings overlong untrimmed or control-bearing values before URL parsing: the anchored production guard preserves the modeled boundary', ('guard:member-connect-redirect-empty-allowed-malformed-rejected', 'boundary:closed'), ('guard-broken:member-connect-redirect-empty-allowed-malformed-rejected', 'risk:boundary-broken')),
    'member-connect-redirect-https-or-localhost-no-credential-hash': ('W164A model101 boundary for connect redirects allow HTTPS or loopback-only HTTP while rejecting credentials fragments and every nonlocal HTTP host: the anchored production guard preserves the modeled boundary', ('guard:member-connect-redirect-https-or-localhost-no-credential-hash', 'boundary:closed'), ('guard-broken:member-connect-redirect-https-or-localhost-no-credential-hash', 'risk:boundary-broken')),
    'member-invite-hubcall-timeout-bounded-status-zero': ('W164A model101 boundary for invite hub calls use bounded request timeout and bounded JSON parsing while network or parse failures collapse to status zero or null body: the anchored production guard preserves the modeled boundary', ('guard:member-invite-hubcall-timeout-bounded-status-zero', 'boundary:closed'), ('guard-broken:member-invite-hubcall-timeout-bounded-status-zero', 'risk:boundary-broken')),
    'member-invite-parse-url-or-bare-token': ('W164A model101 boundary for invite input accepts a constrained token from query parameters invite or join paths or a bare token and rejects malformed missing or overlong input: the anchored production guard preserves the modeled boundary', ('guard:member-invite-parse-url-or-bare-token', 'boundary:closed'), ('guard-broken:member-invite-parse-url-or-bare-token', 'risk:boundary-broken')),
    'member-invite-challenge-exact-six-lines': ('W164A model101 boundary for invite registration signs only the exact six-line MAPR-XP1 challenge with bounded token nonce lowercased address and parseable expiry: the anchored production guard preserves the modeled boundary', ('guard:member-invite-challenge-exact-six-lines', 'boundary:closed'), ('guard-broken:member-invite-challenge-exact-six-lines', 'risk:boundary-broken')),
    'member-invite-signed-proof-validates-before-sign': ('W164A model101 boundary for signed proof fetches a one-time nonce validates the returned challenge before signing and never signs arbitrary server text: the anchored production guard preserves the modeled boundary', ('guard:member-invite-signed-proof-validates-before-sign', 'boundary:closed'), ('guard-broken:member-invite-signed-proof-validates-before-sign', 'risk:boundary-broken')),
    'member-groupmembers-lowercase-dedupe-wanted-order': ('W164A model101 boundary for missing member calculation lowercases present and wanted addresses deduplicates output and preserves first wanted-order occurrence: the anchored production guard preserves the modeled boundary', ('guard:member-groupmembers-lowercase-dedupe-wanted-order', 'boundary:closed'), ('guard-broken:member-groupmembers-lowercase-dedupe-wanted-order', 'risk:boundary-broken')),
    'member-groupplan-env-trim-priority': ('W164A model101 boundary for group planning trims and prioritizes environment group id over hub state or peer-driven creation: the anchored production guard preserves the modeled boundary', ('guard:member-groupplan-env-trim-priority', 'boundary:closed'), ('guard-broken:member-groupplan-env-trim-priority', 'risk:boundary-broken')),
    'member-groupplan-hub-trim-priority-create-none': ('W164A model101 boundary for group planning trims and prioritizes hub group id over creation while peers trigger create and no inputs produce none: the anchored production guard preserves the modeled boundary', ('guard:member-groupplan-hub-trim-priority-create-none', 'boundary:closed'), ('guard-broken:member-groupplan-hub-trim-priority-create-none', 'risk:boundary-broken')),
    'member-groupplan-roomid-capped-controlfree-encoded': ('W164A model101 boundary for hub room path segments reject empty over-one-hundred-twenty-eight-character and control-or-surrogate-bearing ids before percent encoding: the anchored production guard preserves the modeled boundary', ('guard:member-groupplan-roomid-capped-controlfree-encoded', 'boundary:closed'), ('guard-broken:member-groupplan-roomid-capped-controlfree-encoded', 'risk:boundary-broken')),
    'member-groupplan-seatpeers-nonok-shape-null': ('W164A model101 boundary for seat-peer fetching closes non-OK responses returns null for non-array data and requires string XMTP address plus display name on every peer: the anchored production guard preserves the modeled boundary', ('guard:member-groupplan-seatpeers-nonok-shape-null', 'boundary:closed'), ('guard-broken:member-groupplan-seatpeers-nonok-shape-null', 'risk:boundary-broken')),
    'member-groupplan-hubgroup-nonok-throws-shape-null': ('W164A model101 boundary for hub group lookup closes and throws on non-OK responses then returns a nonempty string XMTP group id or null: the anchored production guard preserves the modeled boundary', ('guard:member-groupplan-hubgroup-nonok-throws-shape-null', 'boundary:closed'), ('guard-broken:member-groupplan-hubgroup-nonok-throws-shape-null', 'risk:boundary-broken')),
    'member-groupupdates-self-removal-exact-inbox': ('W164A model101 boundary for self-removal detection requires object content nonempty self inbox id an array of removed inboxes and exact inboxId equality: the anchored production guard preserves the modeled boundary', ('guard:member-groupupdates-self-removal-exact-inbox', 'boundary:closed'), ('guard-broken:member-groupupdates-self-removal-exact-inbox', 'risk:boundary-broken')),
    'member-groupupdates-membership-list-nonempty': ('W164A model101 boundary for membership mutation detection requires a nonempty added or removed inbox array rather than treating every group update as a roster change: the anchored production guard preserves the modeled boundary', ('guard:member-groupupdates-membership-list-nonempty', 'boundary:closed'), ('guard-broken:member-groupupdates-membership-list-nonempty', 'risk:boundary-broken')),
    'member-groupupdates-invalidate-only-active-group': ('W164A model101 boundary for membership-cache invalidation returns unless the update belongs to the current active group and invalidates only after a real membership list mutation: the anchored production guard preserves the modeled boundary', ('guard:member-groupupdates-invalidate-only-active-group', 'boundary:closed'), ('guard-broken:member-groupupdates-invalidate-only-active-group', 'risk:boundary-broken')),
    'member-binding-owner-port-canonical-range': ('W164A model101 boundary for owner-notes port normalization accepts only digits that form a safe integer from one through six-five-five-three-five and returns canonical decimal text: the anchored production guard preserves the modeled boundary', ('guard:member-binding-owner-port-canonical-range', 'boundary:closed'), ('guard-broken:member-binding-owner-port-canonical-range', 'risk:boundary-broken')),
    'member-binding-inputs-validated-before-fetch': ('W164A model101 boundary for hub binding validates room id group id printable token and exact origin shape before constructing any fetch request: the anchored production guard preserves the modeled boundary', ('guard:member-binding-inputs-validated-before-fetch', 'boundary:closed'), ('guard-broken:member-binding-inputs-validated-before-fetch', 'risk:boundary-broken')),
    'member-binding-post-encoded-bearer-group-only': ('W164A model101 boundary for hub binding POSTs to the encoded room xmtp-binding path with bearer authorization JSON content type and a body containing only the group id field: the anchored production guard preserves the modeled boundary', ('guard:member-binding-post-encoded-bearer-group-only', 'boundary:closed'), ('guard-broken:member-binding-post-encoded-bearer-group-only', 'risk:boundary-broken')),
    'member-binding-close-body-nonok-throws': ('W164A model101 boundary for hub binding closes the response body and throws a status-only error for every non-OK result: the anchored production guard preserves the modeled boundary', ('guard:member-binding-close-body-nonok-throws', 'boundary:closed'), ('guard-broken:member-binding-close-body-nonok-throws', 'risk:boundary-broken')),
    'member-envelope-request-rules-scope-before-queue': ('W164A model101 boundary for data requests evaluate merged rules then scope constraints before queueing and send denial plus ledger on either rejection: the anchored production guard preserves the modeled boundary', ('guard:member-envelope-request-rules-scope-before-queue', 'boundary:closed'), ('guard-broken:member-envelope-request-rules-scope-before-queue', 'risk:boundary-broken')),
    'member-envelope-action-schema-hash-account-before-queue': ('W164A model101 boundary for action requests check connector availability and parameter schema before enqueueing immutable params hash and bound account id: the anchored production guard preserves the modeled boundary', ('guard:member-envelope-action-schema-hash-account-before-queue', 'boundary:closed'), ('guard-broken:member-envelope-action-schema-hash-account-before-queue', 'risk:boundary-broken')),
    'member-envelope-response-outgoing-match-required': ('W164A model101 boundary for incoming responses must match a live outgoing request by responder kind scope params hash and expiry before they can change local state: the anchored production guard preserves the modeled boundary', ('guard:member-envelope-response-outgoing-match-required', 'boundary:closed'), ('guard-broken:member-envelope-response-outgoing-match-required', 'risk:boundary-broken')),
    'member-envelope-action-result-double-signature-before-store': ('W164A model101 boundary for action results verify both the grant signature and the separate result signature before storage or response settlement: the anchored production guard preserves the modeled boundary', ('guard:member-envelope-action-result-double-signature-before-store', 'boundary:closed'), ('guard-broken:member-envelope-action-result-double-signature-before-store', 'risk:boundary-broken')),
    'member-envelope-member-revoked-unconfirmed-hint-ledger': ('W164A model101 boundary for member-revoked broadcast is only an untrusted hint delegated to confirmed revocation handling and is ledgered except when no revocable state exists: the anchored production guard preserves the modeled boundary', ('guard:member-envelope-member-revoked-unconfirmed-hint-ledger', 'boundary:closed'), ('guard-broken:member-envelope-member-revoked-unconfirmed-hint-ledger', 'risk:boundary-broken')),
    'member-cli-flag-allowlist-duplicates-values-positionals': ('W164A model101 boundary for CLI parsing enforces per-command flag allowlists rejects duplicate flags except the explicitly mergeable cap flag rejects missing values and enforces positional count contracts before dispatch: the anchored production guard preserves the modeled boundary', ('guard:member-cli-flag-allowlist-duplicates-values-positionals', 'boundary:closed'), ('guard-broken:member-cli-flag-allowlist-duplicates-values-positionals', 'risk:boundary-broken')),
    'member-cli-errors-safe-reason-or-classified-join': ('W164A model101 boundary for CLI failure output emits only a safe machine reason or the classified join message instead of raw exception text: the anchored production guard preserves the modeled boundary', ('guard:member-cli-errors-safe-reason-or-classified-join', 'boundary:closed'), ('guard-broken:member-cli-errors-safe-reason-or-classified-join', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave164a-member-onboarding-consent-policy-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 164A model101 member onboarding consent policy boundary',
    )
