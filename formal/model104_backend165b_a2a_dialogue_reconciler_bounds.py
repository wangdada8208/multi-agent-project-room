"""Wave 167A model104 backend Wave165B A2A dialogue task and reconciliation boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 166A baseline 6,446 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample."""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave167a-backend165b-a2a-dialogue-reconciler-boundary'

CASE_ORDER = (
    'client-constructor-url-auth-metadata-shape',
    'client-rpc-suffix-three-way-closed',
    'client-legacy-message-fallback-completed-artifact',
    'client-proto-enum-normalized-lowercase',
    'client-sendmessage-wire-shape',
    'client-egress-safe-post-timeouts-headers',
    'client-nonfinite-rejected-before-result-translation',
    'client-pool-lru-replacement-eviction',
    'common-registry-hard-caps',
    'common-room-id-closed-storage-grammar',
    'common-permission-row-before-room-read',
    'common-role-matrix-and-active-hub',
    'common-aware-datetime-naive-utc-non-datetime-null',
    'common-cleanup-deadline-priority-retention',
    'common-sweep-preserves-running-and-capacity-rechecks',
    'common-bounded-text-none-exact-strip-controls',
    'common-state-lock-created-per-dialogue-and-hidden',
    'common-save-success-parent-none-agent-text',
    'loop-target-discovery-case-insensitive',
    'loop-local-or-missing-remote-no-egress-fixed-reply',
    'loop-nonfinal-statuses-no-artifact',
    'loop-artifact-texts-joined-or-legacy-string',
    'loop-reserved-registration-deduped',
    'loop-expiry-before-identity-terminates',
    'loop-identity-slug-exactly-one-agent',
    'loop-hub-control-no-egress',
    'loop-roles-checked-before-and-after-remote',
    'loop-context-recent-two-turns-truncated',
    'loop-remote-wait-capped-to-expiry',
    'loop-persistence-marker-ends-before-turn-append',
    'rpc-create-room-id-validated-before-room-row',
    'rpc-create-missing-room-hub-owner-commit',
    'rpc-create-existing-room-requires-caller-role',
    'rpc-create-inputs-bounded-exact',
    'rpc-create-duplicate-id-before-mutation',
    'rpc-create-normalized-participant-count-before-capacity-insert',
    'rpc-send-required-fields-after-bounding',
    'rpc-send-lock-registry-recheck-before-authorization',
    'rpc-send-caller-identity-id-composite-username-only',
    'rpc-send-caller-displayname-not-identity',
    'rpc-send-expiry-and-turn-terminal-before-persistence',
    'rpc-send-participants-and-target-case-insensitive',
    'rpc-send-persistence-refusal-or-failure-before-turn',
    'rpc-send-turn-increment-ending-and-payload-annotations-in-lock',
    'rpc-send-ordered-broadcasts-and-return-current-state',
    'manager-submit-create-persist-commit-broadcast-before-remote',
    'manager-submit-remote-missing-target-fails-persisted',
    'manager-submit-remote-send-exception-fails-through-service',
    'manager-submit-remote-status-closed-cas-only',
    'manager-submit-local-start-working-broadcast',
    'manager-complete-terminal-rejected-before-refresh-broadcast',
    'manager-cancel-control-after-commit-before-room-notify',
    'manager-expiry-batched-transport-context-reset-metadata-fallback',
    'service-status-sets-exact',
    'service-sensitive-keys-raw-compact',
    'service-sanitize-depth-container-key-redaction',
    'service-scrub-order-credential-patterns',
    'service-append-event-explicit-seq-validated-before-sanitize',
    'service-append-event-atomic-increment-int4-returning',
    'service-create-valid-status-eventseq-one-explicit',
    'service-complete-nonfinite-before-cas-execute',
    'service-complete-late-terminal-audit-no-overwrite',
    'service-fail-sanitized-active-cas-capped-audit',
    'reconciler-constructor-bounds-and-wakeup-jitter',
    'reconciler-scanlock-shared-by-hint-and-manual',
    'reconciler-agent-page-tasks-loaded-one-batch',
    'reconciler-validation-batch-excludes-cancel-control',
    'reconciler-cancel-frame-control-metadata-no-body',
    'reconciler-pending-lease-repair-or-deadline-content',
    'reconciler-repair-lock-refresh-exact-attempt-before-offer',
    'reconciler-room-progress-latest-rank-metadata-only',
    'reconciler-dedupe-control-retry-cap-lru',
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
    'client-constructor-url-auth-metadata-shape': ('W167A model104 boundary for the A2A client constructor strips trailing slashes always sends the version header conditionally adds bearer authorization and omits absent room or target metadata: the anchored production guard preserves the modeled boundary', ('guard:client-constructor-url-auth-metadata-shape', 'boundary:closed'), ('guard-broken:client-constructor-url-auth-metadata-shape', 'risk:boundary-broken')),
    'client-rpc-suffix-three-way-closed': ('W167A model104 boundary for the RPC suffix is exactly empty for /rpc bases /rpc for /a2a bases and /a2a/rpc otherwise: the anchored production guard preserves the modeled boundary', ('guard:client-rpc-suffix-three-way-closed', 'boundary:closed'), ('guard-broken:client-rpc-suffix-three-way-closed', 'risk:boundary-broken')),
    'client-legacy-message-fallback-completed-artifact': ('W167A model104 boundary for legacy message responses become completed task-shaped artifacts using taskId or the caller task id as fallback: the anchored production guard preserves the modeled boundary', ('guard:client-legacy-message-fallback-completed-artifact', 'boundary:closed'), ('guard-broken:client-legacy-message-fallback-completed-artifact', 'risk:boundary-broken')),
    'client-proto-enum-normalized-lowercase': ('W167A model104 boundary for legacy proto task status dictionaries lose the TASK_STATE prefix and become lowercase caller-facing statuses: the anchored production guard preserves the modeled boundary', ('guard:client-proto-enum-normalized-lowercase', 'boundary:closed'), ('guard-broken:client-proto-enum-normalized-lowercase', 'risk:boundary-broken')),
    'client-sendmessage-wire-shape': ('W167A model104 boundary for send_task emits one JSON-RPC SendMessage request whose user message id role metadata returnImmediately flag and RPC id are bound to the same task: the anchored production guard preserves the modeled boundary', ('guard:client-sendmessage-wire-shape', 'boundary:closed'), ('guard-broken:client-sendmessage-wire-shape', 'risk:boundary-broken')),
    'client-egress-safe-post-timeouts-headers': ('W167A model104 boundary for remote egress goes only through safe_agent_http_request as a POST with caller headers and fixed connect/read timeouts: the anchored production guard preserves the modeled boundary', ('guard:client-egress-safe-post-timeouts-headers', 'boundary:closed'), ('guard-broken:client-egress-safe-post-timeouts-headers', 'risk:boundary-broken')),
    'client-nonfinite-rejected-before-result-translation': ('W167A model104 boundary for a nonfinite JSON number anywhere in the RPC response fails closed before result extraction or legacy status translation: the anchored production guard preserves the modeled boundary', ('guard:client-nonfinite-rejected-before-result-translation', 'boundary:closed'), ('guard-broken:client-nonfinite-rejected-before-result-translation', 'risk:boundary-broken')),
    'client-pool-lru-replacement-eviction': ('W167A model104 boundary for the client pool enforces the one-to-1024 bound reuses only exact same-URL entries refreshes LRU position replaces changed URLs and evicts oldest entries: the anchored production guard preserves the modeled boundary', ('guard:client-pool-lru-replacement-eviction', 'boundary:closed'), ('guard-broken:client-pool-lru-replacement-eviction', 'risk:boundary-broken')),
    'common-registry-hard-caps': ('W167A model104 boundary for dialogue registries are hard capped at 128 dialogues 8 participants 5 running loops and 60 seconds of retention: the anchored production guard preserves the modeled boundary', ('guard:common-registry-hard-caps', 'boundary:closed'), ('guard-broken:common-registry-hard-caps', 'risk:boundary-broken')),
    'common-room-id-closed-storage-grammar': ('W167A model104 boundary for dialogue room ids must exactly match the closed alphanumeric punctuation storage grammar before use: the anchored production guard preserves the modeled boundary', ('guard:common-room-id-closed-storage-grammar', 'boundary:closed'), ('guard-broken:common-room-id-closed-storage-grammar', 'risk:boundary-broken')),
    'common-permission-row-before-room-read': ('W167A model104 boundary for dialogue authorization reads the explicit permission row before touching the room row so missing rooms do not become existence oracles: the anchored production guard preserves the modeled boundary', ('guard:common-permission-row-before-room-read', 'boundary:closed'), ('guard-broken:common-permission-row-before-room-read', 'risk:boundary-broken')),
    'common-role-matrix-and-active-hub': ('W167A model104 boundary for dialogue authorization admits owner/member plus viewer only for reads and then requires an active hub-transport room: the anchored production guard preserves the modeled boundary', ('guard:common-role-matrix-and-active-hub', 'boundary:closed'), ('guard-broken:common-role-matrix-and-active-hub', 'risk:boundary-broken')),
    'common-aware-datetime-naive-utc-non-datetime-null': ('W167A model104 boundary for dialogue datetime normalization rejects non-datetimes and treats naive datetimes as UTC without changing aware values: the anchored production guard preserves the modeled boundary', ('guard:common-aware-datetime-naive-utc-non-datetime-null', 'boundary:closed'), ('guard-broken:common-aware-datetime-naive-utc-non-datetime-null', 'risk:boundary-broken')),
    'common-cleanup-deadline-priority-retention': ('W167A model104 boundary for cleanup deadlines prefer ended time then expiry then creation and add the fixed retention interval: the anchored production guard preserves the modeled boundary', ('guard:common-cleanup-deadline-priority-retention', 'boundary:closed'), ('guard-broken:common-cleanup-deadline-priority-retention', 'risk:boundary-broken')),
    'common-sweep-preserves-running-and-capacity-rechecks': ('W167A model104 boundary for dialogue sweeping preserves running loops removes elapsed entries and capacity checks sweep before enforcing the registry cap: the anchored production guard preserves the modeled boundary', ('guard:common-sweep-preserves-running-and-capacity-rechecks', 'boundary:closed'), ('guard-broken:common-sweep-preserves-running-and-capacity-rechecks', 'risk:boundary-broken')),
    'common-bounded-text-none-exact-strip-controls': ('W167A model104 boundary for bounded dialogue text maps None to empty rejects exact-mode outer whitespace strips only nonexact input caps length and enforces control cleanliness: the anchored production guard preserves the modeled boundary', ('guard:common-bounded-text-none-exact-strip-controls', 'boundary:closed'), ('guard-broken:common-bounded-text-none-exact-strip-controls', 'risk:boundary-broken')),
    'common-state-lock-created-per-dialogue-and-hidden': ('W167A model104 boundary for each dialogue lazily gets one asyncio state lock and serialization hides that private lock from callers: the anchored production guard preserves the modeled boundary', ('guard:common-state-lock-created-per-dialogue-and-hidden', 'boundary:closed'), ('guard-broken:common-state-lock-created-per-dialogue-and-hidden', 'risk:boundary-broken')),
    'common-save-success-parent-none-agent-text': ('W167A model104 boundary for successful dialogue persistence saves an agent text message with parent_id explicitly None rather than treating the dialogue id as a message parent: the anchored production guard preserves the modeled boundary', ('guard:common-save-success-parent-none-agent-text', 'boundary:closed'), ('guard-broken:common-save-success-parent-none-agent-text', 'risk:boundary-broken')),
    'loop-target-discovery-case-insensitive': ('W167A model104 boundary for automatic dialogue target discovery matches registered agent names case-insensitively: the anchored production guard preserves the modeled boundary', ('guard:loop-target-discovery-case-insensitive', 'boundary:closed'), ('guard-broken:loop-target-discovery-case-insensitive', 'risk:boundary-broken')),
    'loop-local-or-missing-remote-no-egress-fixed-reply': ('W167A model104 boundary for missing local or URL-less automatic dialogue targets return a fixed unavailable reply without remote egress: the anchored production guard preserves the modeled boundary', ('guard:loop-local-or-missing-remote-no-egress-fixed-reply', 'boundary:closed'), ('guard-broken:loop-local-or-missing-remote-no-egress-fixed-reply', 'risk:boundary-broken')),
    'loop-nonfinal-statuses-no-artifact': ('W167A model104 boundary for failed canceled submitted queued and working remote statuses are classified before artifacts and never become final reply text: the anchored production guard preserves the modeled boundary', ('guard:loop-nonfinal-statuses-no-artifact', 'boundary:closed'), ('guard-broken:loop-nonfinal-statuses-no-artifact', 'risk:boundary-broken')),
    'loop-artifact-texts-joined-or-legacy-string': ('W167A model104 boundary for artifact replies join only string text parts with newlines and retain the legacy first-string artifact fallback: the anchored production guard preserves the modeled boundary', ('guard:loop-artifact-texts-joined-or-legacy-string', 'boundary:closed'), ('guard-broken:loop-artifact-texts-joined-or-legacy-string', 'risk:boundary-broken')),
    'loop-reserved-registration-deduped': ('W167A model104 boundary for automatic loop startup honors pre-reserved running entries and otherwise deduplicates before inserting into RUNNING_LOOPS: the anchored production guard preserves the modeled boundary', ('guard:loop-reserved-registration-deduped', 'boundary:closed'), ('guard-broken:loop-reserved-registration-deduped', 'risk:boundary-broken')),
    'loop-expiry-before-identity-terminates': ('W167A model104 boundary for an expired automatic dialogue becomes expired with duration_expired before identity lookup or remote execution: the anchored production guard preserves the modeled boundary', ('guard:loop-expiry-before-identity-terminates', 'boundary:closed'), ('guard-broken:loop-expiry-before-identity-terminates', 'risk:boundary-broken')),
    'loop-identity-slug-exactly-one-agent': ('W167A model104 boundary for execution identity resolution canonicalizes username slugs and requires exactly one agent user match: the anchored production guard preserves the modeled boundary', ('guard:loop-identity-slug-exactly-one-agent', 'boundary:closed'), ('guard-broken:loop-identity-slug-exactly-one-agent', 'risk:boundary-broken')),
    'loop-hub-control-no-egress': ('W167A model104 boundary for the hub control participant is skipped as an initiator rather than called as a remote executor: the anchored production guard preserves the modeled boundary', ('guard:loop-hub-control-no-egress', 'boundary:closed'), ('guard-broken:loop-hub-control-no-egress', 'risk:boundary-broken')),
    'loop-roles-checked-before-and-after-remote': ('W167A model104 boundary for automatic dialogue execution checks both executor and creator room roles before and after the remote call: the anchored production guard preserves the modeled boundary', ('guard:loop-roles-checked-before-and-after-remote', 'boundary:closed'), ('guard-broken:loop-roles-checked-before-and-after-remote', 'risk:boundary-broken')),
    'loop-context-recent-two-turns-truncated': ('W167A model104 boundary for each automatic turn rebuilds context from at most the two latest turns truncated to two hundred characters: the anchored production guard preserves the modeled boundary', ('guard:loop-context-recent-two-turns-truncated', 'boundary:closed'), ('guard-broken:loop-context-recent-two-turns-truncated', 'risk:boundary-broken')),
    'loop-remote-wait-capped-to-expiry': ('W167A model104 boundary for the remote call wait is capped by the dialogue expiry and timeout expiry terminates the dialogue: the anchored production guard preserves the modeled boundary', ('guard:loop-remote-wait-capped-to-expiry', 'boundary:closed'), ('guard-broken:loop-remote-wait-capped-to-expiry', 'risk:boundary-broken')),
    'loop-persistence-marker-ends-before-turn-append': ('W167A model104 boundary for a persistence marker ends the automatic dialogue before its turn is appended or broadcast: the anchored production guard preserves the modeled boundary', ('guard:loop-persistence-marker-ends-before-turn-append', 'boundary:closed'), ('guard-broken:loop-persistence-marker-ends-before-turn-append', 'risk:boundary-broken')),
    'rpc-create-room-id-validated-before-room-row': ('W167A model104 boundary for manual dialogue creation validates and requires a safe room id shape before room lookup or insertion: the anchored production guard preserves the modeled boundary', ('guard:rpc-create-room-id-validated-before-room-row', 'boundary:closed'), ('guard-broken:rpc-create-room-id-validated-before-room-row', 'risk:boundary-broken')),
    'rpc-create-missing-room-hub-owner-commit': ('W167A model104 boundary for creating a missing manual dialogue room inserts a hub room and owner permission then commits that ownership boundary: the anchored production guard preserves the modeled boundary', ('guard:rpc-create-missing-room-hub-owner-commit', 'boundary:closed'), ('guard-broken:rpc-create-missing-room-hub-owner-commit', 'risk:boundary-broken')),
    'rpc-create-existing-room-requires-caller-role': ('W167A model104 boundary for manual dialogue creation in an existing room requires the caller to pass the shared room-role check: the anchored production guard preserves the modeled boundary', ('guard:rpc-create-existing-room-requires-caller-role', 'boundary:closed'), ('guard-broken:rpc-create-existing-room-requires-caller-role', 'risk:boundary-broken')),
    'rpc-create-inputs-bounded-exact': ('W167A model104 boundary for manual dialogue creation bounds initiator participants duration max turns and dialogue id with the declared exact limits: the anchored production guard preserves the modeled boundary', ('guard:rpc-create-inputs-bounded-exact', 'boundary:closed'), ('guard-broken:rpc-create-inputs-bounded-exact', 'risk:boundary-broken')),
    'rpc-create-duplicate-id-before-mutation': ('W167A model104 boundary for an existing dialogue id is rejected before a replacement registry entry can be constructed or inserted: the anchored production guard preserves the modeled boundary', ('guard:rpc-create-duplicate-id-before-mutation', 'boundary:closed'), ('guard-broken:rpc-create-duplicate-id-before-mutation', 'risk:boundary-broken')),
    'rpc-create-normalized-participant-count-before-capacity-insert': ('W167A model104 boundary for manual creation normalizes participants enforces the two-to-eight count then sweeps capacity before registry insertion: the anchored production guard preserves the modeled boundary', ('guard:rpc-create-normalized-participant-count-before-capacity-insert', 'boundary:closed'), ('guard-broken:rpc-create-normalized-participant-count-before-capacity-insert', 'risk:boundary-broken')),
    'rpc-send-required-fields-after-bounding': ('W167A model104 boundary for manual send bounds dialogue id content sender id and sender name before requiring all four fields: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-required-fields-after-bounding', 'boundary:closed'), ('guard-broken:rpc-send-required-fields-after-bounding', 'risk:boundary-broken')),
    'rpc-send-lock-registry-recheck-before-authorization': ('W167A model104 boundary for manual send holds the per-dialogue state lock rechecks the registry object and only then authorizes or mutates: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-lock-registry-recheck-before-authorization', 'boundary:closed'), ('guard-broken:rpc-send-lock-registry-recheck-before-authorization', 'risk:boundary-broken')),
    'rpc-send-caller-identity-id-composite-username-only': ('W167A model104 boundary for manual send accepts only the caller user id or the composite agent id derived from the unique username: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-caller-identity-id-composite-username-only', 'boundary:closed'), ('guard-broken:rpc-send-caller-identity-id-composite-username-only', 'risk:boundary-broken')),
    'rpc-send-caller-displayname-not-identity': ('W167A model104 boundary for manual send binds sender_name casefold-exactly to the username and never to the non-unique display name: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-caller-displayname-not-identity', 'boundary:closed'), ('guard-broken:rpc-send-caller-displayname-not-identity', 'risk:boundary-broken')),
    'rpc-send-expiry-and-turn-terminal-before-persistence': ('W167A model104 boundary for expired or exhausted manual dialogues transition to their terminal reason before any message persistence attempt: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-expiry-and-turn-terminal-before-persistence', 'boundary:closed'), ('guard-broken:rpc-send-expiry-and-turn-terminal-before-persistence', 'risk:boundary-broken')),
    'rpc-send-participants-and-target-case-insensitive': ('W167A model104 boundary for manual send requires sender and resolved target to be dialogue participants using case-insensitive membership: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-participants-and-target-case-insensitive', 'boundary:closed'), ('guard-broken:rpc-send-participants-and-target-case-insensitive', 'risk:boundary-broken')),
    'rpc-send-persistence-refusal-or-failure-before-turn': ('W167A model104 boundary for encrypted-room refusal or persistence failure raises before turn advancement broadcast or caller success: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-persistence-refusal-or-failure-before-turn', 'boundary:closed'), ('guard-broken:rpc-send-persistence-refusal-or-failure-before-turn', 'risk:boundary-broken')),
    'rpc-send-turn-increment-ending-and-payload-annotations-in-lock': ('W167A model104 boundary for a successful manual send advances current_turn once inside the state lock marks ending at the cap and annotates dialogue/target metadata: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-turn-increment-ending-and-payload-annotations-in-lock', 'boundary:closed'), ('guard-broken:rpc-send-turn-increment-ending-and-payload-annotations-in-lock', 'risk:boundary-broken')),
    'rpc-send-ordered-broadcasts-and-return-current-state': ('W167A model104 boundary for manual send broadcasts the room message before the dialogue event and returns the persisted message target current turn and status: the anchored production guard preserves the modeled boundary', ('guard:rpc-send-ordered-broadcasts-and-return-current-state', 'boundary:closed'), ('guard-broken:rpc-send-ordered-broadcasts-and-return-current-state', 'risk:boundary-broken')),
    'manager-submit-create-persist-commit-broadcast-before-remote': ('W167A model104 boundary for submit_task durably creates the submitted task commits refreshes and broadcasts it before remote discovery or delivery: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-create-persist-commit-broadcast-before-remote', 'boundary:closed'), ('guard-broken:manager-submit-create-persist-commit-broadcast-before-remote', 'risk:boundary-broken')),
    'manager-submit-remote-missing-target-fails-persisted': ('W167A model104 boundary for a missing or URL-less remote target transitions the persisted task to failure instead of leaving it active: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-remote-missing-target-fails-persisted', 'boundary:closed'), ('guard-broken:manager-submit-remote-missing-target-fails-persisted', 'risk:boundary-broken')),
    'manager-submit-remote-send-exception-fails-through-service': ('W167A model104 boundary for remote delivery exceptions are routed through the service failure transition for the persisted task: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-remote-send-exception-fails-through-service', 'boundary:closed'), ('guard-broken:manager-submit-remote-send-exception-fails-through-service', 'risk:boundary-broken')),
    'manager-submit-remote-status-closed-cas-only': ('W167A model104 boundary for only completed and failed remote statuses invoke CAS transitions while every other status leaves the stored task unchanged: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-remote-status-closed-cas-only', 'boundary:closed'), ('guard-broken:manager-submit-remote-status-closed-cas-only', 'risk:boundary-broken')),
    'manager-submit-local-start-working-broadcast': ('W167A model104 boundary for local submission uses the service start transition commits refreshes broadcasts and reports working: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-local-start-working-broadcast', 'boundary:closed'), ('guard-broken:manager-submit-local-start-working-broadcast', 'risk:boundary-broken')),
    'manager-complete-terminal-rejected-before-refresh-broadcast': ('W167A model104 boundary for late completion outcomes for finalized tasks return their persisted terminal state before refresh broadcast or overwrite: the anchored production guard preserves the modeled boundary', ('guard:manager-complete-terminal-rejected-before-refresh-broadcast', 'boundary:closed'), ('guard-broken:manager-complete-terminal-rejected-before-refresh-broadcast', 'risk:boundary-broken')),
    'manager-cancel-control-after-commit-before-room-notify': ('W167A model104 boundary for task cancellation commits delivery control frames before emitting executor controls ahead of any room notification: the anchored production guard preserves the modeled boundary', ('guard:manager-cancel-control-after-commit-before-room-notify', 'boundary:closed'), ('guard-broken:manager-cancel-control-after-commit-before-room-notify', 'risk:boundary-broken')),
    'manager-expiry-batched-transport-context-reset-metadata-fallback': ('W167A model104 boundary for task expiry batch-loads room transports with one IN query scopes that batch through a reset context variable and falls back to metadata-only broadcasts: the anchored production guard preserves the modeled boundary', ('guard:manager-expiry-batched-transport-context-reset-metadata-fallback', 'boundary:closed'), ('guard-broken:manager-expiry-batched-transport-context-reset-metadata-fallback', 'risk:boundary-broken')),
    'service-status-sets-exact': ('W167A model104 boundary for the task service status lattice is exactly submitted/working/input_required/queued active and completed/failed/canceled terminal: the anchored production guard preserves the modeled boundary', ('guard:service-status-sets-exact', 'boundary:closed'), ('guard-broken:service-status-sets-exact', 'risk:boundary-broken')),
    'service-sensitive-keys-raw-compact': ('W167A model104 boundary for sensitive audit keys match both raw lowercase substrings and separator-insensitive compact alphanumeric forms: the anchored production guard preserves the modeled boundary', ('guard:service-sensitive-keys-raw-compact', 'boundary:closed'), ('guard-broken:service-sensitive-keys-raw-compact', 'risk:boundary-broken')),
    'service-sanitize-depth-container-key-redaction': ('W167A model104 boundary for payload sanitization redacts sensitive keys truncates containers beyond depth thirty-two and rebuilds dictionaries and lists: the anchored production guard preserves the modeled boundary', ('guard:service-sanitize-depth-container-key-redaction', 'boundary:closed'), ('guard-broken:service-sanitize-depth-container-key-redaction', 'risk:boundary-broken')),
    'service-scrub-order-credential-patterns': ('W167A model104 boundary for text scrubbing applies private-key URL authorization bearer cookie assignment JWT API vendor-token and hex-key redaction in the anchored order: the anchored production guard preserves the modeled boundary', ('guard:service-scrub-order-credential-patterns', 'boundary:closed'), ('guard-broken:service-scrub-order-credential-patterns', 'risk:boundary-broken')),
    'service-append-event-explicit-seq-validated-before-sanitize': ('W167A model104 boundary for explicit task event sequences are type and range validated before payload sanitization or SQL execution: the anchored production guard preserves the modeled boundary', ('guard:service-append-event-explicit-seq-validated-before-sanitize', 'boundary:closed'), ('guard-broken:service-append-event-explicit-seq-validated-before-sanitize', 'risk:boundary-broken')),
    'service-append-event-atomic-increment-int4-returning': ('W167A model104 boundary for automatic event sequence allocation is one atomic parent-row increment bounded by signed integer max and read through RETURNING: the anchored production guard preserves the modeled boundary', ('guard:service-append-event-atomic-increment-int4-returning', 'boundary:closed'), ('guard-broken:service-append-event-atomic-increment-int4-returning', 'risk:boundary-broken')),
    'service-create-valid-status-eventseq-one-explicit': ('W167A model104 boundary for task creation rejects unknown initial statuses initializes event_seq at one and writes task_created with explicit sequence one: the anchored production guard preserves the modeled boundary', ('guard:service-create-valid-status-eventseq-one-explicit', 'boundary:closed'), ('guard-broken:service-create-valid-status-eventseq-one-explicit', 'risk:boundary-broken')),
    'service-complete-nonfinite-before-cas-execute': ('W167A model104 boundary for task completion rejects nonfinite JSON numbers before executing the atomic completion UPDATE: the anchored production guard preserves the modeled boundary', ('guard:service-complete-nonfinite-before-cas-execute', 'boundary:closed'), ('guard-broken:service-complete-nonfinite-before-cas-execute', 'risk:boundary-broken')),
    'service-complete-late-terminal-audit-no-overwrite': ('W167A model104 boundary for completion against canceled failed or completed tasks is audited or rejected without overwriting the terminal row: the anchored production guard preserves the modeled boundary', ('guard:service-complete-late-terminal-audit-no-overwrite', 'boundary:closed'), ('guard-broken:service-complete-late-terminal-audit-no-overwrite', 'risk:boundary-broken')),
    'service-fail-sanitized-active-cas-capped-audit': ('W167A model104 boundary for task failure sanitizes error text before the active-status CAS stores it in the result and caps the audit copy at five hundred characters: the anchored production guard preserves the modeled boundary', ('guard:service-fail-sanitized-active-cas-capped-audit', 'boundary:closed'), ('guard-broken:service-fail-sanitized-active-cas-capped-audit', 'risk:boundary-broken')),
    'reconciler-constructor-bounds-and-wakeup-jitter': ('W167A model104 boundary for reconciliation construction rejects nonpositive intervals and out-of-range batches while wakeup timing remains bounded and jittered: the anchored production guard preserves the modeled boundary', ('guard:reconciler-constructor-bounds-and-wakeup-jitter', 'boundary:closed'), ('guard-broken:reconciler-constructor-bounds-and-wakeup-jitter', 'risk:boundary-broken')),
    'reconciler-scanlock-shared-by-hint-and-manual': ('W167A model104 boundary for wakeup-triggered and manual reconciliation passes share the same scan lock: the anchored production guard preserves the modeled boundary', ('guard:reconciler-scanlock-shared-by-hint-and-manual', 'boundary:closed'), ('guard-broken:reconciler-scanlock-shared-by-hint-and-manual', 'risk:boundary-broken')),
    'reconciler-agent-page-tasks-loaded-one-batch': ('W167A model104 boundary for agent reconciliation loads all tasks for one delivery page with one IN query instead of per-row reads: the anchored production guard preserves the modeled boundary', ('guard:reconciler-agent-page-tasks-loaded-one-batch', 'boundary:closed'), ('guard-broken:reconciler-agent-page-tasks-loaded-one-batch', 'risk:boundary-broken')),
    'reconciler-validation-batch-excludes-cancel-control': ('W167A model104 boundary for batch access validation excludes cancel control rows and validates the remaining task set once per page: the anchored production guard preserves the modeled boundary', ('guard:reconciler-validation-batch-excludes-cancel-control', 'boundary:closed'), ('guard-broken:reconciler-validation-batch-excludes-cancel-control', 'risk:boundary-broken')),
    'reconciler-cancel-frame-control-metadata-no-body': ('W167A model104 boundary for cancel control frames carry only version task delivery attempt and origin metadata and never message bodies: the anchored production guard preserves the modeled boundary', ('guard:reconciler-cancel-frame-control-metadata-no-body', 'boundary:closed'), ('guard-broken:reconciler-cancel-frame-control-metadata-no-body', 'risk:boundary-broken')),
    'reconciler-pending-lease-repair-or-deadline-content': ('W167A model104 boundary for pending deliveries are repaired only after lease expiry while live deliveries carry content plus the exact lease deadline: the anchored production guard preserves the modeled boundary', ('guard:reconciler-pending-lease-repair-or-deadline-content', 'boundary:closed'), ('guard-broken:reconciler-pending-lease-repair-or-deadline-content', 'risk:boundary-broken')),
    'reconciler-repair-lock-refresh-exact-attempt-before-offer': ('W167A model104 boundary for delivery repair locks the parent task refreshes the row and requires exact pending attempt and expired lease before offer and commit: the anchored production guard preserves the modeled boundary', ('guard:reconciler-repair-lock-refresh-exact-attempt-before-offer', 'boundary:closed'), ('guard-broken:reconciler-repair-lock-refresh-exact-attempt-before-offer', 'risk:boundary-broken')),
    'reconciler-room-progress-latest-rank-metadata-only': ('W167A model104 boundary for room reconciliation emits latest-per-task progress rows and projects only phase or percent payload fields beside metadata: the anchored production guard preserves the modeled boundary', ('guard:reconciler-room-progress-latest-rank-metadata-only', 'boundary:closed'), ('guard-broken:reconciler-room-progress-latest-rank-metadata-only', 'risk:boundary-broken')),
    'reconciler-dedupe-control-retry-cap-lru': ('W167A model104 boundary for exact frame dedupe retries pending control frames only after the time bound and evicts oldest entries beyond the 4096 cache cap: the anchored production guard preserves the modeled boundary', ('guard:reconciler-dedupe-control-retry-cap-lru', 'boundary:closed'), ('guard-broken:reconciler-dedupe-control-retry-cap-lru', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave167a-backend165b-a2a-dialogue-reconciler-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 167A model104 backend A2A dialogue reconciler boundary',
    )
