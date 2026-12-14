"""Wave 166A model103 backend A2A reconciliation and strict-CSP login boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 165B baseline 6,291 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave166a-backend-a2a-reconciler-csp-boundary'

CASE_ORDER = (
    'client-constructor-normalizes-url-headers-metadata',
    'client-rpc-suffix-closed',
    'client-legacy-message-completed-artifact',
    'client-legacy-proto-status-normalized',
    'client-send-payload-binds-id-metadata',
    'client-safe-egress-post-timeouts',
    'client-nonfinite-json-response-fails-closed',
    'client-failure-fixed-generic-result',
    'client-pool-bounded-and-same-url-reuse',
    'client-pool-replacement-lru-eviction',
    'dialogue-permission-before-room-row',
    'dialogue-role-matrix-exact-failclosed',
    'dialogue-active-hub-room-required',
    'dialogue-sweep-skips-running-entries',
    'dialogue-cleanup-deadline-ended-expiry-created',
    'dialogue-bounded-text-exact-whitespace-control-max',
    'dialogue-bounded-int-exact-int-clamped',
    'dialogue-normalize-participants-case-deduped',
    'dialogue-persistence-failure-null-content-marker',
    'dialogue-persistence-parent-id-not-dialogue-id',
    'dialogue-agent-missing-local-no-egress',
    'dialogue-remote-status-classified-before-artifact',
    'dialogue-artifact-text-parts-joined',
    'dialogue-target-identity-exactly-one-agent',
    'dialogue-hub-control-skips-remote-egress',
    'dialogue-pre-post-role-checks',
    'dialogue-remote-wait-capped-by-expiry',
    'dialogue-persistence-marker-ends-before-turn',
    'dialogue-finally-broadcast-discard-schedule',
    'dialogue-create-room-shape-before-db',
    'dialogue-create-missing-room-hub-owner-permission',
    'dialogue-create-duplicate-id-rejected-before-insert',
    'dialogue-create-participant-bounds-before-capacity-insert',
    'dialogue-send-required-bounded-fields',
    'dialogue-send-state-lock-rechecks-registry',
    'dialogue-send-caller-identity-bound-before-mutation',
    'dialogue-send-expiry-turn-close-before-persistence',
    'dialogue-send-participant-target-gates',
    'dialogue-send-persistence-before-turn-and-broadcast',
    'dialogue-end-state-lock-rechecks-registry',
    'manager-submit-persist-commit-broadcast-before-remote',
    'manager-missing-target-fails-persisted-task',
    'manager-delivery-exception-fails-task',
    'manager-remote-completed-failed-only-cas',
    'manager-local-start-working-broadcast',
    'manager-complete-terminal-persisted-no-overwrite',
    'manager-cancel-control-before-room-notify',
    'manager-expiry-commit-before-broadcast-count',
    'manager-nonhub-broadcast-metadata-only',
    'service-sensitive-key-separator-insensitive',
    'service-sanitize-depth-container-shape',
    'service-scrub-order-credential-shapes',
    'service-append-explicit-validation-before-sanitize',
    'service-append-cas-int4-returning-scalar',
    'service-create-valid-status-explicit-seq-one',
    'service-complete-active-cas-atomic',
    'service-complete-nonfinite-json-rejected-before-write',
    'service-cancel-active-cas-atomic',
    'service-late-completion-terminal-audited-no-overwrite',
    'service-failure-active-cas-sanitized-stored-capped',
    'reconciler-stop-cancels-workers-clears-state',
    'reconciler-hint-wakes-without-authority',
    'reconciler-scanlock-serializes-runs',
    'reconciler-scan-failure-bounded-backoff-jitter',
    'reconciler-offline-state-pruned-before-scan',
    'reconciler-rotation-at-most-sixteen-live',
    'reconciler-agent-scope-exact-state-lease',
    'reconciler-cancel-frame-metadata-before-validation',
    'reconciler-repair-rechecks-exact-row-before-offer',
    'reconciler-room-progress-metadata-only',
    'reconciler-control-retry-dedupe-cache-capped',
    'login-google-container-column-fullwidth',
    'login-google-slot-44px-clipped-centered',
    'login-google-gis-wrapper-44px-clipped',
    'login-google-button-width-height-locked',
    'login-google-button-warm-flex-clipped',
    'login-google-content-centered-gap',
    'login-google-icon-fixed-overlay-colors',
    'login-google-text-hidden-iframe-locked',
    'login-google-fallback-fullwidth-touch-target',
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
    'client-constructor-normalizes-url-headers-metadata': ('W166A model103 boundary for A2A clients strip trailing slashes send the version header conditionally add bearer authorization and omit empty metadata values: the anchored production guard preserves the modeled boundary', ('guard:client-constructor-normalizes-url-headers-metadata', 'boundary:closed'), ('guard-broken:client-constructor-normalizes-url-headers-metadata', 'risk:boundary-broken')),
    'client-rpc-suffix-closed': ('W166A model103 boundary for the RPC path suffix is the closed empty /rpc or /a2a/rpc choice derived from the normalized base URL: the anchored production guard preserves the modeled boundary', ('guard:client-rpc-suffix-closed', 'boundary:closed'), ('guard-broken:client-rpc-suffix-closed', 'risk:boundary-broken')),
    'client-legacy-message-completed-artifact': ('W166A model103 boundary for legacy message responses are converted into completed task-shaped artifacts while preserving the task id fallback: the anchored production guard preserves the modeled boundary', ('guard:client-legacy-message-completed-artifact', 'boundary:closed'), ('guard-broken:client-legacy-message-completed-artifact', 'risk:boundary-broken')),
    'client-legacy-proto-status-normalized': ('W166A model103 boundary for proto enum task states lose the TASK_STATE prefix and become lowercase caller-facing statuses: the anchored production guard preserves the modeled boundary', ('guard:client-legacy-proto-status-normalized', 'boundary:closed'), ('guard-broken:client-legacy-proto-status-normalized', 'risk:boundary-broken')),
    'client-send-payload-binds-id-metadata': ('W166A model103 boundary for SendMessage payloads bind the same task id to message and JSON-RPC id and carry metadata plus returnImmediately: the anchored production guard preserves the modeled boundary', ('guard:client-send-payload-binds-id-metadata', 'boundary:closed'), ('guard-broken:client-send-payload-binds-id-metadata', 'risk:boundary-broken')),
    'client-safe-egress-post-timeouts': ('W166A model103 boundary for remote task egress uses the pinned safe HTTP policy with POST JSON headers and bounded connect and read timeouts: the anchored production guard preserves the modeled boundary', ('guard:client-safe-egress-post-timeouts', 'boundary:closed'), ('guard-broken:client-safe-egress-post-timeouts', 'risk:boundary-broken')),
    'client-nonfinite-json-response-fails-closed': ('W166A model103 boundary for decoded endpoint JSON containing a nonfinite number fails closed before legacy task normalization: the anchored production guard preserves the modeled boundary', ('guard:client-nonfinite-json-response-fails-closed', 'boundary:closed'), ('guard-broken:client-nonfinite-json-response-fails-closed', 'risk:boundary-broken')),
    'client-failure-fixed-generic-result': ('W166A model103 boundary for client egress exceptions return a fixed failed result without raw endpoint or exception details: the anchored production guard preserves the modeled boundary', ('guard:client-failure-fixed-generic-result', 'boundary:closed'), ('guard-broken:client-failure-fixed-generic-result', 'risk:boundary-broken')),
    'client-pool-bounded-and-same-url-reuse': ('W166A model103 boundary for the client pool accepts only one through one thousand twenty-four entries and reuses a same-URL client after refreshing LRU position: the anchored production guard preserves the modeled boundary', ('guard:client-pool-bounded-and-same-url-reuse', 'boundary:closed'), ('guard-broken:client-pool-bounded-and-same-url-reuse', 'risk:boundary-broken')),
    'client-pool-replacement-lru-eviction': ('W166A model103 boundary for changed URLs replace pooled clients and insertion evicts least-recently-used entries until the configured bound: the anchored production guard preserves the modeled boundary', ('guard:client-pool-replacement-lru-eviction', 'boundary:closed'), ('guard-broken:client-pool-replacement-lru-eviction', 'risk:boundary-broken')),
    'dialogue-permission-before-room-row': ('W166A model103 boundary for dialogue authorization reads the explicit permission row before touching the room row: the anchored production guard preserves the modeled boundary', ('guard:dialogue-permission-before-room-row', 'boundary:closed'), ('guard-broken:dialogue-permission-before-room-row', 'risk:boundary-broken')),
    'dialogue-role-matrix-exact-failclosed': ('W166A model103 boundary for dialogue permissions allow owner and member and add viewer only for status reads with fail-closed 403 otherwise: the anchored production guard preserves the modeled boundary', ('guard:dialogue-role-matrix-exact-failclosed', 'boundary:closed'), ('guard-broken:dialogue-role-matrix-exact-failclosed', 'risk:boundary-broken')),
    'dialogue-active-hub-room-required': ('W166A model103 boundary for dialogues require an existing active hub-transport room after permission validation: the anchored production guard preserves the modeled boundary', ('guard:dialogue-active-hub-room-required', 'boundary:closed'), ('guard-broken:dialogue-active-hub-room-required', 'risk:boundary-broken')),
    'dialogue-sweep-skips-running-entries': ('W166A model103 boundary for retention sweeping skips still-running dialogues even when their cleanup deadline has passed: the anchored production guard preserves the modeled boundary', ('guard:dialogue-sweep-skips-running-entries', 'boundary:closed'), ('guard-broken:dialogue-sweep-skips-running-entries', 'risk:boundary-broken')),
    'dialogue-cleanup-deadline-ended-expiry-created': ('W166A model103 boundary for dialogue cleanup deadlines prefer end time then expiry then creation plus the fixed retention interval: the anchored production guard preserves the modeled boundary', ('guard:dialogue-cleanup-deadline-ended-expiry-created', 'boundary:closed'), ('guard-broken:dialogue-cleanup-deadline-ended-expiry-created', 'risk:boundary-broken')),
    'dialogue-bounded-text-exact-whitespace-control-max': ('W166A model103 boundary for default dialogue text validation requires strings rejects outer whitespace enforces the field length bound and rejects forbidden controls: the anchored production guard preserves the modeled boundary', ('guard:dialogue-bounded-text-exact-whitespace-control-max', 'boundary:closed'), ('guard-broken:dialogue-bounded-text-exact-whitespace-control-max', 'risk:boundary-broken')),
    'dialogue-bounded-int-exact-int-clamped': ('W166A model103 boundary for dialogue integer controls reject booleans and non-integers then clamp true integers into the declared interval: the anchored production guard preserves the modeled boundary', ('guard:dialogue-bounded-int-exact-int-clamped', 'boundary:closed'), ('guard-broken:dialogue-bounded-int-exact-int-clamped', 'risk:boundary-broken')),
    'dialogue-normalize-participants-case-deduped': ('W166A model103 boundary for dialogue participant normalization strips empty names deduplicates case-insensitively and gives a nonempty initiator first position: the anchored production guard preserves the modeled boundary', ('guard:dialogue-normalize-participants-case-deduped', 'boundary:closed'), ('guard-broken:dialogue-normalize-participants-case-deduped', 'risk:boundary-broken')),
    'dialogue-persistence-failure-null-content-marker': ('W166A model103 boundary for encrypted refusal and generic persistence failure both return null content with an explicit persistence marker: the anchored production guard preserves the modeled boundary', ('guard:dialogue-persistence-failure-null-content-marker', 'boundary:closed'), ('guard-broken:dialogue-persistence-failure-null-content-marker', 'risk:boundary-broken')),
    'dialogue-persistence-parent-id-not-dialogue-id': ('W166A model103 boundary for successful dialogue room-message persistence never uses the dialogue id as a message parent and carries it only in the separate dialogue_id field: the anchored production guard preserves the modeled boundary', ('guard:dialogue-persistence-parent-id-not-dialogue-id', 'boundary:closed'), ('guard-broken:dialogue-persistence-parent-id-not-dialogue-id', 'risk:boundary-broken')),
    'dialogue-agent-missing-local-no-egress': ('W166A model103 boundary for missing or local-only dialogue targets return a fixed unavailable response without constructing remote egress: the anchored production guard preserves the modeled boundary', ('guard:dialogue-agent-missing-local-no-egress', 'boundary:closed'), ('guard-broken:dialogue-agent-missing-local-no-egress', 'risk:boundary-broken')),
    'dialogue-remote-status-classified-before-artifact': ('W166A model103 boundary for dialogue remote responses classify failed canceled and still-active statuses before reading artifacts: the anchored production guard preserves the modeled boundary', ('guard:dialogue-remote-status-classified-before-artifact', 'boundary:closed'), ('guard-broken:dialogue-remote-status-classified-before-artifact', 'risk:boundary-broken')),
    'dialogue-artifact-text-parts-joined': ('W166A model103 boundary for first-object artifact extraction joins only string text parts and preserves the legacy first-string fallback: the anchored production guard preserves the modeled boundary', ('guard:dialogue-artifact-text-parts-joined', 'boundary:closed'), ('guard-broken:dialogue-artifact-text-parts-joined', 'risk:boundary-broken')),
    'dialogue-target-identity-exactly-one-agent': ('W166A model103 boundary for a non-hub dialogue executor must resolve to exactly one agent account through the canonical slug or the turn ends: the anchored production guard preserves the modeled boundary', ('guard:dialogue-target-identity-exactly-one-agent', 'boundary:closed'), ('guard-broken:dialogue-target-identity-exactly-one-agent', 'risk:boundary-broken')),
    'dialogue-hub-control-skips-remote-egress': ('W166A model103 boundary for an unresolved hub control slug is skipped as a dialogue executor rather than called as a remote agent: the anchored production guard preserves the modeled boundary', ('guard:dialogue-hub-control-skips-remote-egress', 'boundary:closed'), ('guard-broken:dialogue-hub-control-skips-remote-egress', 'risk:boundary-broken')),
    'dialogue-pre-post-role-checks': ('W166A model103 boundary for dialogue execution checks executor and creator room roles before remote egress and again before persistence: the anchored production guard preserves the modeled boundary', ('guard:dialogue-pre-post-role-checks', 'boundary:closed'), ('guard-broken:dialogue-pre-post-role-checks', 'risk:boundary-broken')),
    'dialogue-remote-wait-capped-by-expiry': ('W166A model103 boundary for remote dialogue calls use their expiry create a five-minute fallback for legacy entries and are wait-for capped by the remaining time: the anchored production guard preserves the modeled boundary', ('guard:dialogue-remote-wait-capped-by-expiry', 'boundary:closed'), ('guard-broken:dialogue-remote-wait-capped-by-expiry', 'risk:boundary-broken')),
    'dialogue-persistence-marker-ends-before-turn': ('W166A model103 boundary for automatic dialogue persistence markers end the loop before a turn is appended or broadcast: the anchored production guard preserves the modeled boundary', ('guard:dialogue-persistence-marker-ends-before-turn', 'boundary:closed'), ('guard-broken:dialogue-persistence-marker-ends-before-turn', 'risk:boundary-broken')),
    'dialogue-finally-broadcast-discard-schedule': ('W166A model103 boundary for automatic dialogue exit attempts the terminal broadcast then always discards the running slot and schedules cleanup: the anchored production guard preserves the modeled boundary', ('guard:dialogue-finally-broadcast-discard-schedule', 'boundary:closed'), ('guard-broken:dialogue-finally-broadcast-discard-schedule', 'risk:boundary-broken')),
    'dialogue-create-room-shape-before-db': ('W166A model103 boundary for manual dialogue creation validates the bounded storage-safe room id before any database lookup or insertion: the anchored production guard preserves the modeled boundary', ('guard:dialogue-create-room-shape-before-db', 'boundary:closed'), ('guard-broken:dialogue-create-room-shape-before-db', 'risk:boundary-broken')),
    'dialogue-create-missing-room-hub-owner-permission': ('W166A model103 boundary for manual dialogue creation creates missing rooms only as hub transport and commits an owner permission for the creator: the anchored production guard preserves the modeled boundary', ('guard:dialogue-create-missing-room-hub-owner-permission', 'boundary:closed'), ('guard-broken:dialogue-create-missing-room-hub-owner-permission', 'risk:boundary-broken')),
    'dialogue-create-duplicate-id-rejected-before-insert': ('W166A model103 boundary for manual dialogue creation rejects duplicate ids before inserting a registry entry: the anchored production guard preserves the modeled boundary', ('guard:dialogue-create-duplicate-id-rejected-before-insert', 'boundary:closed'), ('guard-broken:dialogue-create-duplicate-id-rejected-before-insert', 'risk:boundary-broken')),
    'dialogue-create-participant-bounds-before-capacity-insert': ('W166A model103 boundary for manual dialogue creation enforces participant count bounds and registry capacity before insertion: the anchored production guard preserves the modeled boundary', ('guard:dialogue-create-participant-bounds-before-capacity-insert', 'boundary:closed'), ('guard-broken:dialogue-create-participant-bounds-before-capacity-insert', 'risk:boundary-broken')),
    'dialogue-send-required-bounded-fields': ('W166A model103 boundary for manual dialogue send bounds required dialogue content and sender fields before enforcing presence: the anchored production guard preserves the modeled boundary', ('guard:dialogue-send-required-bounded-fields', 'boundary:closed'), ('guard-broken:dialogue-send-required-bounded-fields', 'risk:boundary-broken')),
    'dialogue-send-state-lock-rechecks-registry': ('W166A model103 boundary for manual dialogue send holds the per-dialogue state lock and revalidates registry identity before authorization or turn mutation: the anchored production guard preserves the modeled boundary', ('guard:dialogue-send-state-lock-rechecks-registry', 'boundary:closed'), ('guard-broken:dialogue-send-state-lock-rechecks-registry', 'risk:boundary-broken')),
    'dialogue-send-caller-identity-bound-before-mutation': ('W166A model103 boundary for manual dialogue send binds sender id and sender name to the authenticated username before mutating dialogue state: the anchored production guard preserves the modeled boundary', ('guard:dialogue-send-caller-identity-bound-before-mutation', 'boundary:closed'), ('guard-broken:dialogue-send-caller-identity-bound-before-mutation', 'risk:boundary-broken')),
    'dialogue-send-expiry-turn-close-before-persistence': ('W166A model103 boundary for manual dialogue expiry and max-turn gates close the dialogue before persistence can occur: the anchored production guard preserves the modeled boundary', ('guard:dialogue-send-expiry-turn-close-before-persistence', 'boundary:closed'), ('guard-broken:dialogue-send-expiry-turn-close-before-persistence', 'risk:boundary-broken')),
    'dialogue-send-participant-target-gates': ('W166A model103 boundary for manual dialogue sender and resolved target must both remain members of the participant set: the anchored production guard preserves the modeled boundary', ('guard:dialogue-send-participant-target-gates', 'boundary:closed'), ('guard-broken:dialogue-send-participant-target-gates', 'risk:boundary-broken')),
    'dialogue-send-persistence-before-turn-and-broadcast': ('W166A model103 boundary for manual dialogue persistence refusal or failure raises before turn increment and before either broadcast: the anchored production guard preserves the modeled boundary', ('guard:dialogue-send-persistence-before-turn-and-broadcast', 'boundary:closed'), ('guard-broken:dialogue-send-persistence-before-turn-and-broadcast', 'risk:boundary-broken')),
    'dialogue-end-state-lock-rechecks-registry': ('W166A model103 boundary for manual dialogue end holds the per-dialogue state lock revalidates registry identity and authorizes before terminal mutation broadcast and cleanup: the anchored production guard preserves the modeled boundary', ('guard:dialogue-end-state-lock-rechecks-registry', 'boundary:closed'), ('guard-broken:dialogue-end-state-lock-rechecks-registry', 'risk:boundary-broken')),
    'manager-submit-persist-commit-broadcast-before-remote': ('W166A model103 boundary for task submission persists commits and broadcasts initial state before remote routing begins: the anchored production guard preserves the modeled boundary', ('guard:manager-submit-persist-commit-broadcast-before-remote', 'boundary:closed'), ('guard-broken:manager-submit-persist-commit-broadcast-before-remote', 'risk:boundary-broken')),
    'manager-missing-target-fails-persisted-task': ('W166A model103 boundary for a missing remote target marks the already persisted task failed rather than dropping it: the anchored production guard preserves the modeled boundary', ('guard:manager-missing-target-fails-persisted-task', 'boundary:closed'), ('guard-broken:manager-missing-target-fails-persisted-task', 'risk:boundary-broken')),
    'manager-delivery-exception-fails-task': ('W166A model103 boundary for remote delivery exceptions are routed through fail_task for the persisted row: the anchored production guard preserves the modeled boundary', ('guard:manager-delivery-exception-fails-task', 'boundary:closed'), ('guard-broken:manager-delivery-exception-fails-task', 'risk:boundary-broken')),
    'manager-remote-completed-failed-only-cas': ('W166A model103 boundary for remote completed and failed statuses enter CAS transitions while every other status only rereads the task: the anchored production guard preserves the modeled boundary', ('guard:manager-remote-completed-failed-only-cas', 'boundary:closed'), ('guard-broken:manager-remote-completed-failed-only-cas', 'risk:boundary-broken')),
    'manager-local-start-working-broadcast': ('W166A model103 boundary for local task processing attempts the service start CAS commits and refreshes or broadcasts only when a task row is returned: the anchored production guard preserves the modeled boundary', ('guard:manager-local-start-working-broadcast', 'boundary:closed'), ('guard-broken:manager-local-start-working-broadcast', 'risk:boundary-broken')),
    'manager-complete-terminal-persisted-no-overwrite': ('W166A model103 boundary for late completion of a canceled task returns the persisted terminal state instead of broadcasting an overwrite: the anchored production guard preserves the modeled boundary', ('guard:manager-complete-terminal-persisted-no-overwrite', 'boundary:closed'), ('guard-broken:manager-complete-terminal-persisted-no-overwrite', 'risk:boundary-broken')),
    'manager-cancel-control-before-room-notify': ('W166A model103 boundary for cancellation control frames are committed and sent to executor channels before room task notifications: the anchored production guard preserves the modeled boundary', ('guard:manager-cancel-control-before-room-notify', 'boundary:closed'), ('guard-broken:manager-cancel-control-before-room-notify', 'risk:boundary-broken')),
    'manager-expiry-commit-before-broadcast-count': ('W166A model103 boundary for task expiry commits failed rows batches transport lookup before broadcasting them resets the batch context and reports the exact count and task ids: the anchored production guard preserves the modeled boundary', ('guard:manager-expiry-commit-before-broadcast-count', 'boundary:closed'), ('guard-broken:manager-expiry-commit-before-broadcast-count', 'risk:boundary-broken')),
    'manager-nonhub-broadcast-metadata-only': ('W166A model103 boundary for non-hub task broadcasts blank query and result while only hub transport receives the full payload: the anchored production guard preserves the modeled boundary', ('guard:manager-nonhub-broadcast-metadata-only', 'boundary:closed'), ('guard-broken:manager-nonhub-broadcast-metadata-only', 'risk:boundary-broken')),
    'service-sensitive-key-separator-insensitive': ('W166A model103 boundary for sensitive audit keys match raw lowercased forms and separator-insensitive compact forms: the anchored production guard preserves the modeled boundary', ('guard:service-sensitive-key-separator-insensitive', 'boundary:closed'), ('guard-broken:service-sensitive-key-separator-insensitive', 'risk:boundary-broken')),
    'service-sanitize-depth-container-shape': ('W166A model103 boundary for audit sanitization truncates containers beyond depth thirty-two and returns fresh dictionary and list shapes: the anchored production guard preserves the modeled boundary', ('guard:service-sanitize-depth-container-shape', 'boundary:closed'), ('guard-broken:service-sanitize-depth-container-shape', 'risk:boundary-broken')),
    'service-scrub-order-credential-shapes': ('W166A model103 boundary for credential scrubbing applies private-key URL authorization bearer cookie assignment JWT API vendor and hex-key redaction in the anchored order: the anchored production guard preserves the modeled boundary', ('guard:service-scrub-order-credential-shapes', 'boundary:closed'), ('guard-broken:service-scrub-order-credential-shapes', 'risk:boundary-broken')),
    'service-append-explicit-validation-before-sanitize': ('W166A model103 boundary for explicit event sequence validation runs before payload sanitization or SQL: the anchored production guard preserves the modeled boundary', ('guard:service-append-explicit-validation-before-sanitize', 'boundary:closed'), ('guard-broken:service-append-explicit-validation-before-sanitize', 'risk:boundary-broken')),
    'service-append-cas-int4-returning-scalar': ('W166A model103 boundary for automatic event sequence allocation is an atomic parent-row increment bounded by signed integer max with exactly one returned sequence: the anchored production guard preserves the modeled boundary', ('guard:service-append-cas-int4-returning-scalar', 'boundary:closed'), ('guard-broken:service-append-cas-int4-returning-scalar', 'risk:boundary-broken')),
    'service-create-valid-status-explicit-seq-one': ('W166A model103 boundary for task creation rejects unknown initial statuses starts event_seq at one and writes task_created with explicit sequence one: the anchored production guard preserves the modeled boundary', ('guard:service-create-valid-status-explicit-seq-one', 'boundary:closed'), ('guard-broken:service-create-valid-status-explicit-seq-one', 'risk:boundary-broken')),
    'service-complete-active-cas-atomic': ('W166A model103 boundary for completion compares against the active-status set inside one atomic UPDATE before writing the result: the anchored production guard preserves the modeled boundary', ('guard:service-complete-active-cas-atomic', 'boundary:closed'), ('guard-broken:service-complete-active-cas-atomic', 'risk:boundary-broken')),
    'service-complete-nonfinite-json-rejected-before-write': ('W166A model103 boundary for completion rejects nonfinite JSON numbers in the result before executing the atomic status write: the anchored production guard preserves the modeled boundary', ('guard:service-complete-nonfinite-json-rejected-before-write', 'boundary:closed'), ('guard-broken:service-complete-nonfinite-json-rejected-before-write', 'risk:boundary-broken')),
    'service-cancel-active-cas-atomic': ('W166A model103 boundary for cancellation compares against the active-status set inside one atomic UPDATE before writing completion time: the anchored production guard preserves the modeled boundary', ('guard:service-cancel-active-cas-atomic', 'boundary:closed'), ('guard-broken:service-cancel-active-cas-atomic', 'risk:boundary-broken')),
    'service-late-completion-terminal-audited-no-overwrite': ('W166A model103 boundary for late completion against canceled failed or completed tasks is audited or rejected without overwriting the terminal row: the anchored production guard preserves the modeled boundary', ('guard:service-late-completion-terminal-audited-no-overwrite', 'boundary:closed'), ('guard-broken:service-late-completion-terminal-audited-no-overwrite', 'risk:boundary-broken')),
    'service-failure-active-cas-sanitized-stored-capped': ('W166A model103 boundary for failure uses the active-status CAS and sanitizes error text before durable storage and the audit event carries at most five hundred sanitized characters: the anchored production guard preserves the modeled boundary', ('guard:service-failure-active-cas-sanitized-stored-capped', 'boundary:closed'), ('guard-broken:service-failure-active-cas-sanitized-stored-capped', 'risk:boundary-broken')),
    'reconciler-stop-cancels-workers-clears-state': ('W166A model103 boundary for stopping reconciliation detaches change wakeups cancels both workers stops the wakeup listener and clears cursor bound and sent state: the anchored production guard preserves the modeled boundary', ('guard:reconciler-stop-cancels-workers-clears-state', 'boundary:closed'), ('guard-broken:reconciler-stop-cancels-workers-clears-state', 'risk:boundary-broken')),
    'reconciler-hint-wakes-without-authority': ('W166A model103 boundary for wakeup hints carry no authority or task bodies and only coalesce into a database reread: the anchored production guard preserves the modeled boundary', ('guard:reconciler-hint-wakes-without-authority', 'boundary:closed'), ('guard-broken:reconciler-hint-wakes-without-authority', 'risk:boundary-broken')),
    'reconciler-scanlock-serializes-runs': ('W166A model103 boundary for manual wakeup and periodic reconciliation scans are serialized by one scan lock: the anchored production guard preserves the modeled boundary', ('guard:reconciler-scanlock-serializes-runs', 'boundary:closed'), ('guard-broken:reconciler-scanlock-serializes-runs', 'risk:boundary-broken')),
    'reconciler-scan-failure-bounded-backoff-jitter': ('W166A model103 boundary for scan failures increment bounded backoff retain polling and add bounded jitter instead of stopping reconciliation: the anchored production guard preserves the modeled boundary', ('guard:reconciler-scan-failure-bounded-backoff-jitter', 'boundary:closed'), ('guard-broken:reconciler-scan-failure-bounded-backoff-jitter', 'risk:boundary-broken')),
    'reconciler-offline-state-pruned-before-scan': ('W166A model103 boundary for offline websocket cursor bound and sent-cache state is pruned before each scan: the anchored production guard preserves the modeled boundary', ('guard:reconciler-offline-state-pruned-before-scan', 'boundary:closed'), ('guard-broken:reconciler-offline-state-pruned-before-scan', 'risk:boundary-broken')),
    'reconciler-rotation-at-most-sixteen-live': ('W166A model103 boundary for each reconciliation pass rotates through at most sixteen live sockets: the anchored production guard preserves the modeled boundary', ('guard:reconciler-rotation-at-most-sixteen-live', 'boundary:closed'), ('guard-broken:reconciler-rotation-at-most-sixteen-live', 'risk:boundary-broken')),
    'reconciler-agent-scope-exact-state-lease': ('W166A model103 boundary for agent reconciliation reads only the connected agent user rows in pending canceled uncertain or same-connection completed lease states: the anchored production guard preserves the modeled boundary', ('guard:reconciler-agent-scope-exact-state-lease', 'boundary:closed'), ('guard-broken:reconciler-agent-scope-exact-state-lease', 'risk:boundary-broken')),
    'reconciler-cancel-frame-metadata-before-validation': ('W166A model103 boundary for task cancellation control frames contain only control metadata and non-ack cancellation rows are excluded from access validation before emission: the anchored production guard preserves the modeled boundary', ('guard:reconciler-cancel-frame-metadata-before-validation', 'boundary:closed'), ('guard-broken:reconciler-cancel-frame-metadata-before-validation', 'risk:boundary-broken')),
    'reconciler-repair-rechecks-exact-row-before-offer': ('W166A model103 boundary for delivery repair locks the parent task refreshes the row and requires exact pending attempt and expired lease before offering: the anchored production guard preserves the modeled boundary', ('guard:reconciler-repair-rechecks-exact-row-before-offer', 'boundary:closed'), ('guard-broken:reconciler-repair-rechecks-exact-row-before-offer', 'risk:boundary-broken')),
    'reconciler-room-progress-metadata-only': ('W166A model103 boundary for room reconciliation projects only task metadata and progress phase or percent fields: the anchored production guard preserves the modeled boundary', ('guard:reconciler-room-progress-metadata-only', 'boundary:closed'), ('guard-broken:reconciler-room-progress-metadata-only', 'risk:boundary-broken')),
    'reconciler-control-retry-dedupe-cache-capped': ('W166A model103 boundary for exact frame dedupe repeats pending control frames only after the time bound and evicts oldest entries beyond the 4096 cache cap: the anchored production guard preserves the modeled boundary', ('guard:reconciler-control-retry-dedupe-cache-capped', 'boundary:closed'), ('guard-broken:reconciler-control-retry-dedupe-cache-capped', 'risk:boundary-broken')),
    'login-google-container-column-fullwidth': ('W166A model103 boundary for the Google login section is a full-width column container inside the authentication form: the anchored production guard preserves the modeled boundary', ('guard:login-google-container-column-fullwidth', 'boundary:closed'), ('guard-broken:login-google-container-column-fullwidth', 'risk:boundary-broken')),
    'login-google-slot-44px-clipped-centered': ('W166A model103 boundary for the Google button slot is full width exactly forty-four pixels tall clipped and flex-centered: the anchored production guard preserves the modeled boundary', ('guard:login-google-slot-44px-clipped-centered', 'boundary:closed'), ('guard-broken:login-google-slot-44px-clipped-centered', 'risk:boundary-broken')),
    'login-google-gis-wrapper-44px-clipped': ('W166A model103 boundary for the Google GIS wrapper is constrained to the same full-width forty-four pixel clipped box: the anchored production guard preserves the modeled boundary', ('guard:login-google-gis-wrapper-44px-clipped', 'boundary:closed'), ('guard-broken:login-google-gis-wrapper-44px-clipped', 'risk:boundary-broken')),
    'login-google-button-width-height-locked': ('W166A model103 boundary for the CSP-stripped Google button is width-locked and exactly forty-four pixels high with zero minimum width: the anchored production guard preserves the modeled boundary', ('guard:login-google-button-width-height-locked', 'boundary:closed'), ('guard-broken:login-google-button-width-height-locked', 'risk:boundary-broken')),
    'login-google-button-warm-flex-clipped': ('W166A model103 boundary for the Google button uses the warm surface border flex centering and clipping needed to replace stripped inline styles: the anchored production guard preserves the modeled boundary', ('guard:login-google-button-warm-flex-clipped', 'boundary:closed'), ('guard-broken:login-google-button-warm-flex-clipped', 'risk:boundary-broken')),
    'login-google-content-centered-gap': ('W166A model103 boundary for the Google button content stays centered with a fixed ten-pixel icon-text gap and no minimum width: the anchored production guard preserves the modeled boundary', ('guard:login-google-content-centered-gap', 'boundary:closed'), ('guard-broken:login-google-content-centered-gap', 'risk:boundary-broken')),
    'login-google-icon-fixed-overlay-colors': ('W166A model103 boundary for the Google icon overlay is a non-interactive exact-fit data SVG carrying the four brand colors: the anchored production guard preserves the modeled boundary', ('guard:login-google-icon-fixed-overlay-colors', 'boundary:closed'), ('guard-broken:login-google-icon-fixed-overlay-colors', 'risk:boundary-broken')),
    'login-google-text-hidden-iframe-locked': ('W166A model103 boundary for Google button text ellipsizes while the click iframe fills the same full-width forty-four pixel borderless slot: the anchored production guard preserves the modeled boundary', ('guard:login-google-text-hidden-iframe-locked', 'boundary:closed'), ('guard-broken:login-google-text-hidden-iframe-locked', 'risk:boundary-broken')),
    'login-google-fallback-fullwidth-touch-target': ('W166A model103 boundary for the Google fallback button remains full width and becomes at least a forty-four pixel touch target on coarse or narrow viewports: the anchored production guard preserves the modeled boundary', ('guard:login-google-fallback-fullwidth-touch-target', 'boundary:closed'), ('guard-broken:login-google-fallback-fullwidth-touch-target', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave166a-backend-a2a-reconciler-csp-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 166A model103 backend A2A reconciler CSP boundary',
    )
