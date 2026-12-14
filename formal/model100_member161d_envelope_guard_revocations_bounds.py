"""Wave 163A model100 member Wave 161D envelope, executor, inbox, local guard, secure file, group, revocation, and trigger boundary facts.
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

MODEL = 'wave163a-member161d-envelope-guard-revocations-boundary'

CASE_ORDER = (
    'envelope-prefix-string-gate-before-byte-cap',
    'envelope-star-recipient-only-revocation-beacon',
    'envelope-disclosure-grant-signature-payload-order',
    'envelope-action-result-grant-signature-hash-status',
    'envelope-member-revoked-lowercase-output',
    'envelope-reaction-glyph-and-closed-keyset',
    'envelope-pin-beacon-forbids-glyph-closed-keyset',
    'envelope-task-goal-acceptance-round-order',
    'envelope-result-round-summary-evidence-order',
    'envelope-verdict-accepted-empty-rejected-bounded',
    'envelope-builder-purpose-trim-length-boundary',
    'envelope-builder-random-id-normalized-action-params',
    'executor-criteria-numbered-in-request-order',
    'executor-prompt-round-and-trustframe',
    'executor-team-block-only-when-present',
    'executor-json-summary-overrides-raw-output',
    'executor-json-evidence-keeps-only-strings',
    'executor-parse-failure-raw-summary-empty-evidence',
    'executor-result-binds-request-round-lowercase-recipient',
    'executor-result-invisible-stripped-capped-bounded',
    'inbox-action-result-closed-keysets',
    'inbox-action-result-kind-status-closed',
    'inbox-action-receipt-bounded-controlfree',
    'inbox-action-summary-invisible-control-rejected',
    'inbox-entry-timestamp-address-ids-validated',
    'inbox-append-normalizes-before-dedupe-and-write',
    'inbox-append-newest-window-after-push',
    'localloop-status-nonfinite-chain-clamped-zero',
    'localloop-create-zero-counters-active',
    'localloop-ingest-agent-increments-human-resets',
    'localloop-every-ingest-advances-turn-and-seen',
    'localloop-save-canonicalizes-state-before-write',
    'localloop-load-rejects-negative-noninteger-counters',
    'securefile-exclusive-lstat-before-hardlink-publish',
    'securefile-exclusive-cleanup-three-spaced-retries',
    'securefile-exclusive-rollback-only-same-dev-inode',
    'securefile-stale-temp-exact-prefix-suffix-age',
    'securefile-write-directory-mkdir-lstat-no-symlink',
    'securefile-write-wx-0600-fsync-close-before-publish',
    'securefile-read-private-rejects-group-other-bits',
    'securefile-read-growth-or-shrink-fails-closed',
    'groupmembers-lowercase-deduped-order-preserved',
    'groupplan-env-trim-priority-over-hub-and-create',
    'groupplan-hub-trim-priority-over-create',
    'groupplan-room-id-nonempty-capped-controlfree',
    'groupplan-seat-peers-nonok-or-shape-invalid-null',
    'groupupdates-self-removal-exact-inbox-id',
    'groupupdates-cache-invalidation-active-group-match',
    'revocation-overflow-markers-persisted-after-exact',
    'revocation-dedup-seen-evicts-oldest-at-cap',
    'revocation-dedup-global-window-before-address',
    'revocation-retries-schedule-lowercase-save-rollback',
    'revocation-retries-stalled-resets-attempts-lowfrequency',
    'revocation-verifyabsent-empty-invalid-members-unknown',
    'revocation-apply-no-revocable-before-dedup-network',
    'trigger-template-recursion-depth-cap',
    'trigger-store-list-get-deep-copy',
    'trigger-gmail-history-page-cap-maxresults',
    'trigger-first-poll-baseline-seeds-without-candidates',
    'trigger-autoapprove-inbox-result-closed-shape',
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
    'envelope-prefix-string-gate-before-byte-cap': ('W163A model100 boundary for envelope decoding first requires a string carrying the exact MAPR1 prefix and then rejects wire text over sixty-four KiB before JSON parsing: the anchored production guard preserves the modeled boundary', ('guard:envelope-prefix-string-gate-before-byte-cap', 'boundary:closed'), ('guard-broken:envelope-prefix-string-gate-before-byte-cap', 'risk:boundary-broken')),
    'envelope-star-recipient-only-revocation-beacon': ('W163A model100 boundary for the wildcard recipient is accepted only for member revocation and pointer beacon broadcasts while every other envelope recipient remains a lowercase forty-hex address: the anchored production guard preserves the modeled boundary', ('guard:envelope-star-recipient-only-revocation-beacon', 'boundary:closed'), ('guard-broken:envelope-star-recipient-only-revocation-beacon', 'risk:boundary-broken')),
    'envelope-disclosure-grant-signature-payload-order': ('W163A model100 boundary for disclosure decoding requires a grant object then bounds the grant signature and validates the payload against the grant scope before exposing the envelope: the anchored production guard preserves the modeled boundary', ('guard:envelope-disclosure-grant-signature-payload-order', 'boundary:closed'), ('guard-broken:envelope-disclosure-grant-signature-payload-order', 'risk:boundary-broken')),
    'envelope-action-result-grant-signature-hash-status': ('W163A model100 boundary for action-result decoding requires grant material bounded signature and params hash fields and a closed executed failed uncertain status before optional receipt data is exposed: the anchored production guard preserves the modeled boundary', ('guard:envelope-action-result-grant-signature-hash-status', 'boundary:closed'), ('guard-broken:envelope-action-result-grant-signature-hash-status', 'risk:boundary-broken')),
    'envelope-member-revoked-lowercase-output': ('W163A model100 boundary for member-revocation decoding validates the target address shape and emits the target lowercased while keeping the optional reason bounded: the anchored production guard preserves the modeled boundary', ('guard:envelope-member-revoked-lowercase-output', 'boundary:closed'), ('guard-broken:envelope-member-revoked-lowercase-output', 'risk:boundary-broken')),
    'envelope-reaction-glyph-and-closed-keyset': ('W163A model100 boundary for reaction beacons admit exactly the three glyph values and exactly the closed reaction key set so no text excerpt or extra field can ride along: the anchored production guard preserves the modeled boundary', ('guard:envelope-reaction-glyph-and-closed-keyset', 'boundary:closed'), ('guard-broken:envelope-reaction-glyph-and-closed-keyset', 'risk:boundary-broken')),
    'envelope-pin-beacon-forbids-glyph-closed-keyset': ('W163A model100 boundary for room pin and unpin beacons forbid a glyph and use the smaller closed key set so the broadcast carries only message pointer and sequence metadata: the anchored production guard preserves the modeled boundary', ('guard:envelope-pin-beacon-forbids-glyph-closed-keyset', 'boundary:closed'), ('guard-broken:envelope-pin-beacon-forbids-glyph-closed-keyset', 'risk:boundary-broken')),
    'envelope-task-goal-acceptance-round-order': ('W163A model100 boundary for task decoding validates the bounded goal first then requires one-to-five bounded acceptance strings and finally enforces the integer round window: the anchored production guard preserves the modeled boundary', ('guard:envelope-task-goal-acceptance-round-order', 'boundary:closed'), ('guard-broken:envelope-task-goal-acceptance-round-order', 'risk:boundary-broken')),
    'envelope-result-round-summary-evidence-order': ('W163A model100 boundary for result decoding enforces the round window before the two-thousand-character summary and ten-item evidence bounds and copies accepted evidence into a fresh array: the anchored production guard preserves the modeled boundary', ('guard:envelope-result-round-summary-evidence-order', 'boundary:closed'), ('guard-broken:envelope-result-round-summary-evidence-order', 'risk:boundary-broken')),
    'envelope-verdict-accepted-empty-rejected-bounded': ('W163A model100 boundary for verdict decoding requires an empty challenge for acceptance and a nonempty bounded control-free challenge for rejection: the anchored production guard preserves the modeled boundary', ('guard:envelope-verdict-accepted-empty-rejected-bounded', 'boundary:closed'), ('guard-broken:envelope-verdict-accepted-empty-rejected-bounded', 'risk:boundary-broken')),
    'envelope-builder-purpose-trim-length-boundary': ('W163A model100 boundary for the action-request builder trims purpose text before applying the two-hundred-eighty-character length and invisible-control boundary with distinct failure reasons: the anchored production guard preserves the modeled boundary', ('guard:envelope-builder-purpose-trim-length-boundary', 'boundary:closed'), ('guard-broken:envelope-builder-purpose-trim-length-boundary', 'risk:boundary-broken')),
    'envelope-builder-random-id-normalized-action-params': ('W163A model100 boundary for a successful action-request builder emits a fresh random request id the normalized action the original params object and the bounded purpose: the anchored production guard preserves the modeled boundary', ('guard:envelope-builder-random-id-normalized-action-params', 'boundary:closed'), ('guard-broken:envelope-builder-random-id-normalized-action-params', 'risk:boundary-broken')),
    'executor-criteria-numbered-in-request-order': ("W163A model100 boundary for the executor prompt renders acceptance criteria as a newline joined one-based numbered list in the task's original order: the anchored production guard preserves the modeled boundary", ('guard:executor-criteria-numbered-in-request-order', 'boundary:closed'), ('guard-broken:executor-criteria-numbered-in-request-order', 'risk:boundary-broken')),
    'executor-prompt-round-and-trustframe': ('W163A model100 boundary for the executor prompt includes the current round and places goal plus acceptance text inside the trust frame with source and verified-owner context: the anchored production guard preserves the modeled boundary', ('guard:executor-prompt-round-and-trustframe', 'boundary:closed'), ('guard-broken:executor-prompt-round-and-trustframe', 'risk:boundary-broken')),
    'executor-team-block-only-when-present': ('W163A model100 boundary for the team configuration prompt block is included only when teamConfigPromptBlock returns content: the anchored production guard preserves the modeled boundary', ('guard:executor-team-block-only-when-present', 'boundary:closed'), ('guard-broken:executor-team-block-only-when-present', 'risk:boundary-broken')),
    'executor-json-summary-overrides-raw-output': ('W163A model100 boundary for a parseable model JSON object with a string summary replaces the raw model text as the result summary: the anchored production guard preserves the modeled boundary', ('guard:executor-json-summary-overrides-raw-output', 'boundary:closed'), ('guard-broken:executor-json-summary-overrides-raw-output', 'risk:boundary-broken')),
    'executor-json-evidence-keeps-only-strings': ("W163A model100 boundary for a parseable model object's evidence array contributes only its string entries and drops every non-string value: the anchored production guard preserves the modeled boundary", ('guard:executor-json-evidence-keeps-only-strings', 'boundary:closed'), ('guard-broken:executor-json-evidence-keeps-only-strings', 'risk:boundary-broken')),
    'executor-parse-failure-raw-summary-empty-evidence': ('W163A model100 boundary for unparseable model output falls back to the raw text as summary with an empty evidence list: the anchored production guard preserves the modeled boundary', ('guard:executor-parse-failure-raw-summary-empty-evidence', 'boundary:closed'), ('guard-broken:executor-parse-failure-raw-summary-empty-evidence', 'risk:boundary-broken')),
    'executor-result-binds-request-round-lowercase-recipient': ('W163A model100 boundary for the emitted result envelope reuses the task request id and round and lowercases the recipient address: the anchored production guard preserves the modeled boundary', ('guard:executor-result-binds-request-round-lowercase-recipient', 'boundary:closed'), ('guard-broken:executor-result-binds-request-round-lowercase-recipient', 'risk:boundary-broken')),
    'executor-result-invisible-stripped-capped-bounded': ('W163A model100 boundary for executor result text strips invisible Unicode controls before preserving surrogate pairs under the two-thousand-character summary ten-item five-hundred-character evidence bounds: the anchored production guard preserves the modeled boundary', ('guard:executor-result-invisible-stripped-capped-bounded', 'boundary:closed'), ('guard-broken:executor-result-invisible-stripped-capped-bounded', 'risk:boundary-broken')),
    'inbox-action-result-closed-keysets': ('W163A model100 boundary for inbox action results accept only one of four closed key sets containing kind status and optional receipt or summary: the anchored production guard preserves the modeled boundary', ('guard:inbox-action-result-closed-keysets', 'boundary:closed'), ('guard-broken:inbox-action-result-closed-keysets', 'risk:boundary-broken')),
    'inbox-action-result-kind-status-closed': ('W163A model100 boundary for inbox action results require the exact action_result kind and one of the executed failed uncertain statuses: the anchored production guard preserves the modeled boundary', ('guard:inbox-action-result-kind-status-closed', 'boundary:closed'), ('guard-broken:inbox-action-result-kind-status-closed', 'risk:boundary-broken')),
    'inbox-action-receipt-bounded-controlfree': ('W163A model100 boundary for an inbox action receipt is optional but when present must be nonempty at most two hundred characters and free of Unicode control text: the anchored production guard preserves the modeled boundary', ('guard:inbox-action-receipt-bounded-controlfree', 'boundary:closed'), ('guard-broken:inbox-action-receipt-bounded-controlfree', 'risk:boundary-broken')),
    'inbox-action-summary-invisible-control-rejected': ('W163A model100 boundary for an inbox action summary must be nonempty at most five hundred characters and reject invisible Unicode controls while allowing meaningful joiners: the anchored production guard preserves the modeled boundary', ('guard:inbox-action-summary-invisible-control-rejected', 'boundary:closed'), ('guard-broken:inbox-action-summary-invisible-control-rejected', 'risk:boundary-broken')),
    'inbox-entry-timestamp-address-ids-validated': ('W163A model100 boundary for inbox entries require strict timestamps valid lowercase sender addresses bounded request ids and bounded grant ids before payload normalization: the anchored production guard preserves the modeled boundary', ('guard:inbox-entry-timestamp-address-ids-validated', 'boundary:closed'), ('guard-broken:inbox-entry-timestamp-address-ids-validated', 'risk:boundary-broken')),
    'inbox-append-normalizes-before-dedupe-and-write': ("W163A model100 boundary for appendInboxOnce normalizes the caller's entry before reading the inbox checking grant id duplication or writing state: the anchored production guard preserves the modeled boundary", ('guard:inbox-append-normalizes-before-dedupe-and-write', 'boundary:closed'), ('guard-broken:inbox-append-normalizes-before-dedupe-and-write', 'risk:boundary-broken')),
    'inbox-append-newest-window-after-push': ('W163A model100 boundary for inbox append pushes the accepted entry and persists only the newest maxEntries window: the anchored production guard preserves the modeled boundary', ('guard:inbox-append-newest-window-after-push', 'boundary:closed'), ('guard-broken:inbox-append-newest-window-after-push', 'risk:boundary-broken')),
    'localloop-status-nonfinite-chain-clamped-zero': ('W163A model100 boundary for loop guard status clamps nonfinite or negative agent-chain input to zero before comparing it with the guard limit: the anchored production guard preserves the modeled boundary', ('guard:localloop-status-nonfinite-chain-clamped-zero', 'boundary:closed'), ('guard-broken:localloop-status-nonfinite-chain-clamped-zero', 'risk:boundary-broken')),
    'localloop-create-zero-counters-active': ('W163A model100 boundary for createLocalLoop starts with the supplied participants and self name zero turns seen zero agent chain active status and a default zero turn index: the anchored production guard preserves the modeled boundary', ('guard:localloop-create-zero-counters-active', 'boundary:closed'), ('guard-broken:localloop-create-zero-counters-active', 'risk:boundary-broken')),
    'localloop-ingest-agent-increments-human-resets': ('W163A model100 boundary for each ingest increments the agent chain for an agent sender and resets it to zero for a human sender before guard evaluation: the anchored production guard preserves the modeled boundary', ('guard:localloop-ingest-agent-increments-human-resets', 'boundary:closed'), ('guard-broken:localloop-ingest-agent-increments-human-resets', 'risk:boundary-broken')),
    'localloop-every-ingest-advances-turn-and-seen': ('W163A model100 boundary for every ingest advances turnIndex and turnsSeen exactly once regardless of whether the guard suppresses or permits an outbound reply: the anchored production guard preserves the modeled boundary', ('guard:localloop-every-ingest-advances-turn-and-seen', 'boundary:closed'), ('guard-broken:localloop-every-ingest-advances-turn-and-seen', 'risk:boundary-broken')),
    'localloop-save-canonicalizes-state-before-write': ('W163A model100 boundary for saveLoopState copies participants stringifies selfName numericizes turn counters uses finite agentChain or zero and forces active status before writeJsonSecure: the anchored production guard preserves the modeled boundary', ('guard:localloop-save-canonicalizes-state-before-write', 'boundary:closed'), ('guard-broken:localloop-save-canonicalizes-state-before-write', 'risk:boundary-broken')),
    'localloop-load-rejects-negative-noninteger-counters': ('W163A model100 boundary for loadLoopState rejects non-array participants non-string names negative or non-integer counters non-active status and invalid stored agent chains: the anchored production guard preserves the modeled boundary', ('guard:localloop-load-rejects-negative-noninteger-counters', 'boundary:closed'), ('guard-broken:localloop-load-rejects-negative-noninteger-counters', 'risk:boundary-broken')),
    'securefile-exclusive-lstat-before-hardlink-publish': ('W163A model100 boundary for exclusive publication captures the temporary file inode with lstat before hard-linking it to the destination: the anchored production guard preserves the modeled boundary', ('guard:securefile-exclusive-lstat-before-hardlink-publish', 'boundary:closed'), ('guard-broken:securefile-exclusive-lstat-before-hardlink-publish', 'risk:boundary-broken')),
    'securefile-exclusive-cleanup-three-spaced-retries': ('W163A model100 boundary for exclusive publication retries temporary cleanup up to three times with increasing twenty-five millisecond spacing before considering rollback: the anchored production guard preserves the modeled boundary', ('guard:securefile-exclusive-cleanup-three-spaced-retries', 'boundary:closed'), ('guard-broken:securefile-exclusive-cleanup-three-spaced-retries', 'risk:boundary-broken')),
    'securefile-exclusive-rollback-only-same-dev-inode': ('W163A model100 boundary for failed exclusive cleanup removes the published destination only when its device and inode still exactly match the captured temporary inode: the anchored production guard preserves the modeled boundary', ('guard:securefile-exclusive-rollback-only-same-dev-inode', 'boundary:closed'), ('guard-broken:securefile-exclusive-rollback-only-same-dev-inode', 'risk:boundary-broken')),
    'securefile-stale-temp-exact-prefix-suffix-age': ('W163A model100 boundary for stale temporary cleanup touches only dot-basename-random-tmp files older than twenty-four hours: the anchored production guard preserves the modeled boundary', ('guard:securefile-stale-temp-exact-prefix-suffix-age', 'boundary:closed'), ('guard-broken:securefile-stale-temp-exact-prefix-suffix-age', 'risk:boundary-broken')),
    'securefile-write-directory-mkdir-lstat-no-symlink': ('W163A model100 boundary for secure writes create the containing directory then reject symlink or non-directory paths before any temporary file is opened: the anchored production guard preserves the modeled boundary', ('guard:securefile-write-directory-mkdir-lstat-no-symlink', 'boundary:closed'), ('guard-broken:securefile-write-directory-mkdir-lstat-no-symlink', 'risk:boundary-broken')),
    'securefile-write-wx-0600-fsync-close-before-publish': ('W163A model100 boundary for secure snapshots open the random temporary file exclusively with mode zero-six-hundred write and fsync it and close it before rename or hard-link publication: the anchored production guard preserves the modeled boundary', ('guard:securefile-write-wx-0600-fsync-close-before-publish', 'boundary:closed'), ('guard-broken:securefile-write-wx-0600-fsync-close-before-publish', 'risk:boundary-broken')),
    'securefile-read-private-rejects-group-other-bits': ('W163A model100 boundary for private state reads reject any group or other permission bit after fstat confirms the opened inode is a regular file: the anchored production guard preserves the modeled boundary', ('guard:securefile-read-private-rejects-group-other-bits', 'boundary:closed'), ('guard-broken:securefile-read-private-rejects-group-other-bits', 'risk:boundary-broken')),
    'securefile-read-growth-or-shrink-fails-closed': ('W163A model100 boundary for bounded state reads fail closed when the file grows beyond the cap or shrinks between fstat and the full read: the anchored production guard preserves the modeled boundary', ('guard:securefile-read-growth-or-shrink-fails-closed', 'boundary:closed'), ('guard-broken:securefile-read-growth-or-shrink-fails-closed', 'risk:boundary-broken')),
    'groupmembers-lowercase-deduped-order-preserved': ('W163A model100 boundary for missingMembers lowercases present and wanted addresses deduplicates emitted missing addresses and preserves the first wanted-order occurrence: the anchored production guard preserves the modeled boundary', ('guard:groupmembers-lowercase-deduped-order-preserved', 'boundary:closed'), ('guard-broken:groupmembers-lowercase-deduped-order-preserved', 'risk:boundary-broken')),
    'groupplan-env-trim-priority-over-hub-and-create': ('W163A model100 boundary for resolveGroupPlan trims and prioritizes an environment group id over Hub state and peer-driven creation: the anchored production guard preserves the modeled boundary', ('guard:groupplan-env-trim-priority-over-hub-and-create', 'boundary:closed'), ('guard-broken:groupplan-env-trim-priority-over-hub-and-create', 'risk:boundary-broken')),
    'groupplan-hub-trim-priority-over-create': ('W163A model100 boundary for resolveGroupPlan trims and prioritizes a Hub group id over creating a group for peers: the anchored production guard preserves the modeled boundary', ('guard:groupplan-hub-trim-priority-over-create', 'boundary:closed'), ('guard-broken:groupplan-hub-trim-priority-over-create', 'risk:boundary-broken')),
    'groupplan-room-id-nonempty-capped-controlfree': ('W163A model100 boundary for Hub room path segments reject empty over-one-hundred-twenty-eight-character and control-or-surrogate-bearing room ids before percent encoding: the anchored production guard preserves the modeled boundary', ('guard:groupplan-room-id-nonempty-capped-controlfree', 'boundary:closed'), ('guard-broken:groupplan-room-id-nonempty-capped-controlfree', 'risk:boundary-broken')),
    'groupplan-seat-peers-nonok-or-shape-invalid-null': ('W163A model100 boundary for seat peer fetching closes non-OK responses returns null for non-array data and requires every peer to carry string xmtp address and display name fields: the anchored production guard preserves the modeled boundary', ('guard:groupplan-seat-peers-nonok-or-shape-invalid-null', 'boundary:closed'), ('guard-broken:groupplan-seat-peers-nonok-or-shape-invalid-null', 'risk:boundary-broken')),
    'groupupdates-self-removal-exact-inbox-id': ('W163A model100 boundary for self-removal detection requires object content a nonempty self inbox id an array of removed inboxes and an exact inboxId match: the anchored production guard preserves the modeled boundary', ('guard:groupupdates-self-removal-exact-inbox-id', 'boundary:closed'), ('guard-broken:groupupdates-self-removal-exact-inbox-id', 'risk:boundary-broken')),
    'groupupdates-cache-invalidation-active-group-match': ('W163A model100 boundary for membership cache invalidation returns unless the update belongs to the current active group and invalidates only after an added or removed inbox list mutation: the anchored production guard preserves the modeled boundary', ('guard:groupupdates-cache-invalidation-active-group-match', 'boundary:closed'), ('guard-broken:groupupdates-cache-invalidation-active-group-match', 'risk:boundary-broken')),
    'revocation-overflow-markers-persisted-after-exact': ('W163A model100 boundary for the revocation store persists exact entries first and then either the global overflow marker or per-conversation overflow markers: the anchored production guard preserves the modeled boundary', ('guard:revocation-overflow-markers-persisted-after-exact', 'boundary:closed'), ('guard-broken:revocation-overflow-markers-persisted-after-exact', 'risk:boundary-broken')),
    'revocation-dedup-seen-evicts-oldest-at-cap': ('W163A model100 boundary for revocation request id deduplication keeps insertion order and evicts the oldest id from both the array and set once maxSeen is exceeded: the anchored production guard preserves the modeled boundary', ('guard:revocation-dedup-seen-evicts-oldest-at-cap', 'boundary:closed'), ('guard-broken:revocation-dedup-seen-evicts-oldest-at-cap', 'risk:boundary-broken')),
    'revocation-dedup-global-window-before-address': ('W163A model100 boundary for verification throttling rejects inside the global verification window before consulting the per-address window or retry bypass: the anchored production guard preserves the modeled boundary', ('guard:revocation-dedup-global-window-before-address', 'boundary:closed'), ('guard-broken:revocation-dedup-global-window-before-address', 'risk:boundary-broken')),
    'revocation-retries-schedule-lowercase-save-rollback': ('W163A model100 boundary for retry scheduling lowercases actor addresses before insertion and rolls the in-memory entry back if persistence fails: the anchored production guard preserves the modeled boundary', ('guard:revocation-retries-schedule-lowercase-save-rollback', 'boundary:closed'), ('guard-broken:revocation-retries-schedule-lowercase-save-rollback', 'risk:boundary-broken')),
    'revocation-retries-stalled-resets-attempts-lowfrequency': ('W163A model100 boundary for a retry that reaches maxAttempts moves nextAttemptAt to the stalled low-frequency delay and resets attempts to zero while keeping the pending record: the anchored production guard preserves the modeled boundary', ('guard:revocation-retries-stalled-resets-attempts-lowfrequency', 'boundary:closed'), ('guard-broken:revocation-retries-stalled-resets-attempts-lowfrequency', 'risk:boundary-broken')),
    'revocation-verifyabsent-empty-invalid-members-unknown': ('W163A model100 boundary for member verification returns unknown when the member list is empty or any member lacks valid account identifiers rather than treating the target as absent: the anchored production guard preserves the modeled boundary', ('guard:revocation-verifyabsent-empty-invalid-members-unknown', 'boundary:closed'), ('guard-broken:revocation-verifyabsent-empty-invalid-members-unknown', 'risk:boundary-broken')),
    'revocation-apply-no-revocable-before-dedup-network': ('W163A model100 boundary for applyMemberRevoked checks policy allowance sender state and pending revocable work before dedupe throttling or any member-list network verification: the anchored production guard preserves the modeled boundary', ('guard:revocation-apply-no-revocable-before-dedup-network', 'boundary:closed'), ('guard-broken:revocation-apply-no-revocable-before-dedup-network', 'risk:boundary-broken')),
    'trigger-template-recursion-depth-cap': ('W163A model100 boundary for trigger template rendering stops recursive substitution beyond depth eight for arrays and objects: the anchored production guard preserves the modeled boundary', ('guard:trigger-template-recursion-depth-cap', 'boundary:closed'), ('guard-broken:trigger-template-recursion-depth-cap', 'risk:boundary-broken')),
    'trigger-store-list-get-deep-copy': ('W163A model100 boundary for TriggerStore list and get return copied trigger objects with copied seen ids and structured-cloned action parameter templates: the anchored production guard preserves the modeled boundary', ('guard:trigger-store-list-get-deep-copy', 'boundary:closed'), ('guard-broken:trigger-store-list-get-deep-copy', 'risk:boundary-broken')),
    'trigger-gmail-history-page-cap-maxresults': ('W163A model100 boundary for Gmail history polling uses at most three pages encodes the start history and page tokens requests messageAdded with maxResults one hundred and bounds record and message ids: the anchored production guard preserves the modeled boundary', ('guard:trigger-gmail-history-page-cap-maxresults', 'boundary:closed'), ('guard-broken:trigger-gmail-history-page-cap-maxresults', 'risk:boundary-broken')),
    'trigger-first-poll-baseline-seeds-without-candidates': ('W163A model100 boundary for a trigger with neither poll timestamp nor history cursor only seeds the current mailbox as seen records the cursor and returns without enqueueing candidates: the anchored production guard preserves the modeled boundary', ('guard:trigger-first-poll-baseline-seeds-without-candidates', 'boundary:closed'), ('guard-broken:trigger-first-poll-baseline-seeds-without-candidates', 'risk:boundary-broken')),
    'trigger-autoapprove-inbox-result-closed-shape': ('W163A model100 boundary for successful trigger auto-approval asks the inbox append boundary to record an action_result with trigger-scoped grant id closed status fallback uncertain optional receipt and trigger-scoped summary: the anchored production guard preserves the modeled boundary', ('guard:trigger-autoapprove-inbox-result-closed-shape', 'boundary:closed'), ('guard-broken:trigger-autoapprove-inbox-result-closed-shape', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave163a-member161d-envelope-guard-revocations-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 163A model100 member envelope guard revocation boundary',
    )
