"""Wave 165A model102 member Wave 163D retry engine and outgoing boundary facts.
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

MODEL = 'wave165a-member163d-retry-engines-outgoing-boundary'

CASE_ORDER = (
    'retry-key-json-canonical-request-round-tuple',
    'retry-handler-declares-separate-first-and-round-claims',
    'retry-task-policy-evaluated-before-execution',
    'retry-task-denial-sends-ledgers-before-return',
    'retry-claim-after-permission-before-prompt',
    'retry-nonfirst-round-uses-round-claim',
    'retry-first-round-uses-request-id-claim',
    'retry-round-duplicate-before-model',
    'retry-first-duplicate-before-model',
    'retry-prompt-carries-room-source-owner-context',
    'retry-result-built-after-model-text',
    'retry-result-encoded-sent-before-executed-outcome',
    'retry-start-first-claim-durable-request-key',
    'retry-start-round-claim-shared-key-durable',
    'retry-start-envelope-deps-wire-both-claims',
    'outgoing-registry-read-nofollow-bounded-1mb',
    'outgoing-load-json-parse-corrupt-refusal',
    'outgoing-load-nonarray-corrupt-refusal',
    'outgoing-load-any-dropped-row-corrupt-refusal',
    'outgoing-load-duplicate-request-id-corrupt-refusal',
    'outgoing-request-id-bounded-visible',
    'outgoing-kind-closed-data-action-task',
    'outgoing-recipient-lowercase-valid-address',
    'outgoing-scope-normalized-bounded-visible',
    'outgoing-created-expiry-strict-iso-required',
    'outgoing-responded-at-strict-iso-when-present',
    'outgoing-params-hash-bounded-visible-when-present',
    'outgoing-grant-id-bounded-visible-when-present',
    'outgoing-hidden-control-text-rejected',
    'outgoing-visible-ordinary-unicode-preserved',
    'outgoing-register-normalizes-before-cap-or-duplicate',
    'outgoing-register-duplicate-false-no-append',
    'outgoing-register-save-failure-restores-items',
    'outgoing-claim-response-only-live-unclaimed-unresponded',
    'outgoing-mark-responded-first-terminal-only',
    'outgoing-mark-responded-save-failure-restores-response-fields',
    'outgoing-makeroom-evicts-only-responded-or-expired',
    'engine-env-control-set-includes-format-surrogate-separators',
    'engine-env-values-length-capped-control-rejected',
    'engine-required-env-trimmed-missing-fails',
    'engine-optional-env-empty-becomes-undefined',
    'engine-cli-binary-and-sandbox-must-be-absolute',
    'engine-timeout-default-120000-when-empty',
    'engine-timeout-decimal-digits-only',
    'engine-timeout-positive-max-900000',
    'engine-timeout-parsed-before-kind-dispatch',
    'engine-unknown-agent-kind-fails-closed',
    'engine-openai-env-requires-base-key-model',
    'engine-webhook-env-requires-url-secret',
    'engine-complete-composes-timeout-and-parent-signals',
    'openai-base-rejects-query-and-fragment',
    'openai-base-requires-https-or-loopback-policy',
    'openai-base-trims-and-strips-trailing-slashes',
    'openai-endpoint-single-chat-completions-suffix',
    'openai-invalid-base-throws-before-fetch',
    'openai-post-json-bearer-redirect-error-signal',
    'openai-nonok-closes-body-status-only-error',
    'openai-response-bounded-content-required-truncated',
    'webhook-url-policy-hmac-body-json-redirect-error',
    'cli-consent-id-hidden-unicode-rejected-before-dispatch',
    'cli-hidden-check-covers-approve-and-deny',
    'cli-approve-conflict-length-control-empty-rejected',
    'cli-approve-visible-id-encoded-owner-post',
    'cli-deny-visible-id-encoded-owner-post',
    'helper-manual-openai-url-uses-strict-openai-policy',
    'helper-manual-webhook-url-uses-general-https-loopback-policy',
    'helper-manual-secret-written-before-config-rollback',
    'runtime-loads-outgoing-registry-before-start',
    'runtime-engine-config-create-and-wire',
    'runtime-complete-enforces-operation-signal-and-timeout',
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
    'retry-key-json-canonical-request-round-tuple': ('W165A model102 boundary for retry-round dedupe keys use the exact inbound-task-round prefix over a JSON encoded two-item request-id round tuple: the anchored production guard preserves the modeled boundary', ('guard:retry-key-json-canonical-request-round-tuple', 'boundary:closed'), ('guard-broken:retry-key-json-canonical-request-round-tuple', 'risk:boundary-broken')),
    'retry-handler-declares-separate-first-and-round-claims': ('W165A model102 boundary for task handling declares separate injected claim hooks for first-round request ids and later retry rounds: the anchored production guard preserves the modeled boundary', ('guard:retry-handler-declares-separate-first-and-round-claims', 'boundary:closed'), ('guard-broken:retry-handler-declares-separate-first-and-round-claims', 'risk:boundary-broken')),
    'retry-task-policy-evaluated-before-execution': ('W165A model102 boundary for inbound tasks merge hub house rules and decide task.run authority before any retry claim prompt construction or model execution: the anchored production guard preserves the modeled boundary', ('guard:retry-task-policy-evaluated-before-execution', 'boundary:closed'), ('guard-broken:retry-task-policy-evaluated-before-execution', 'risk:boundary-broken')),
    'retry-task-denial-sends-ledgers-before-return': ('W165A model102 boundary for an impermissible inbound task sends the cannot or out-of-scope denial and appends the request-denied ledger entry before returning denied: the anchored production guard preserves the modeled boundary', ('guard:retry-task-denial-sends-ledgers-before-return', 'boundary:closed'), ('guard-broken:retry-task-denial-sends-ledgers-before-return', 'risk:boundary-broken')),
    'retry-claim-after-permission-before-prompt': ('W165A model102 boundary for retry claims run only after the permission branch and before task prompt construction so unauthorized redeliveries cannot consume dedupe state: the anchored production guard preserves the modeled boundary', ('guard:retry-claim-after-permission-before-prompt', 'boundary:closed'), ('guard-broken:retry-claim-after-permission-before-prompt', 'risk:boundary-broken')),
    'retry-nonfirst-round-uses-round-claim': ('W165A model102 boundary for every inbound task round other than one delegates dedupe to the round-scoped claim hook before execution: the anchored production guard preserves the modeled boundary', ('guard:retry-nonfirst-round-uses-round-claim', 'boundary:closed'), ('guard-broken:retry-nonfirst-round-uses-round-claim', 'risk:boundary-broken')),
    'retry-first-round-uses-request-id-claim': ('W165A model102 boundary for inbound task round one keeps the legacy request-id claim hook so old first-round dedupe state remains effective: the anchored production guard preserves the modeled boundary', ('guard:retry-first-round-uses-request-id-claim', 'boundary:closed'), ('guard-broken:retry-first-round-uses-request-id-claim', 'risk:boundary-broken')),
    'retry-round-duplicate-before-model': ('W165A model102 boundary for a duplicate nonfirst retry round returns duplicate before prompt construction model execution or result sending: the anchored production guard preserves the modeled boundary', ('guard:retry-round-duplicate-before-model', 'boundary:closed'), ('guard-broken:retry-round-duplicate-before-model', 'risk:boundary-broken')),
    'retry-first-duplicate-before-model': ('W165A model102 boundary for a duplicate first-round task returns duplicate before prompt construction model execution or result sending: the anchored production guard preserves the modeled boundary', ('guard:retry-first-duplicate-before-model', 'boundary:closed'), ('guard-broken:retry-first-duplicate-before-model', 'risk:boundary-broken')),
    'retry-prompt-carries-room-source-owner-context': ('W165A model102 boundary for an accepted nonduplicate task builds its prompt with team configuration source and verified-owner context rather than a bare goal: the anchored production guard preserves the modeled boundary', ('guard:retry-prompt-carries-room-source-owner-context', 'boundary:closed'), ('guard-broken:retry-prompt-carries-room-source-owner-context', 'risk:boundary-broken')),
    'retry-result-built-after-model-text': ('W165A model102 boundary for task execution awaits model completion before constructing the result envelope bound to that task and sender: the anchored production guard preserves the modeled boundary', ('guard:retry-result-built-after-model-text', 'boundary:closed'), ('guard-broken:retry-result-built-after-model-text', 'risk:boundary-broken')),
    'retry-result-encoded-sent-before-executed-outcome': ('W165A model102 boundary for task execution encodes and sends the result envelope before returning the task-executed outcome: the anchored production guard preserves the modeled boundary', ('guard:retry-result-encoded-sent-before-executed-outcome', 'boundary:closed'), ('guard-broken:retry-result-encoded-sent-before-executed-outcome', 'risk:boundary-broken')),
    'retry-start-first-claim-durable-request-key': ('W165A model102 boundary for runtime first-round dedupe writes the exact inbound-task request-id key into the durable room inbox claim store: the anchored production guard preserves the modeled boundary', ('guard:retry-start-first-claim-durable-request-key', 'boundary:closed'), ('guard-broken:retry-start-first-claim-durable-request-key', 'risk:boundary-broken')),
    'retry-start-round-claim-shared-key-durable': ('W165A model102 boundary for runtime retry-round dedupe writes the shared inboundTaskRoundClaimKey into the same durable room inbox claim store: the anchored production guard preserves the modeled boundary', ('guard:retry-start-round-claim-shared-key-durable', 'boundary:closed'), ('guard-broken:retry-start-round-claim-shared-key-durable', 'risk:boundary-broken')),
    'retry-start-envelope-deps-wire-both-claims': ('W165A model102 boundary for runtime envelope dependencies wire both first-round and retry-round claim hooks into the production handler rather than leaving optional dedupe absent: the anchored production guard preserves the modeled boundary', ('guard:retry-start-envelope-deps-wire-both-claims', 'boundary:closed'), ('guard-broken:retry-start-envelope-deps-wire-both-claims', 'risk:boundary-broken')),
    'outgoing-registry-read-nofollow-bounded-1mb': ('W165A model102 boundary for outgoing request registry loading reads the state file through the no-follow helper with the exact one MiB cap and registry label: the anchored production guard preserves the modeled boundary', ('guard:outgoing-registry-read-nofollow-bounded-1mb', 'boundary:closed'), ('guard-broken:outgoing-registry-read-nofollow-bounded-1mb', 'risk:boundary-broken')),
    'outgoing-load-json-parse-corrupt-refusal': ('W165A model102 boundary for outgoing request registry load treats JSON parse failure as corruption and refuses to load rather than starting empty: the anchored production guard preserves the modeled boundary', ('guard:outgoing-load-json-parse-corrupt-refusal', 'boundary:closed'), ('guard-broken:outgoing-load-json-parse-corrupt-refusal', 'risk:boundary-broken')),
    'outgoing-load-nonarray-corrupt-refusal': ('W165A model102 boundary for outgoing request registry load requires the top-level persisted value to be an array and otherwise refuses as corrupt: the anchored production guard preserves the modeled boundary', ('guard:outgoing-load-nonarray-corrupt-refusal', 'boundary:closed'), ('guard-broken:outgoing-load-nonarray-corrupt-refusal', 'risk:boundary-broken')),
    'outgoing-load-any-dropped-row-corrupt-refusal': ('W165A model102 boundary for outgoing request registry load normalizes every row and refuses the entire registry if any row was dropped as invalid: the anchored production guard preserves the modeled boundary', ('guard:outgoing-load-any-dropped-row-corrupt-refusal', 'boundary:closed'), ('guard-broken:outgoing-load-any-dropped-row-corrupt-refusal', 'risk:boundary-broken')),
    'outgoing-load-duplicate-request-id-corrupt-refusal': ('W165A model102 boundary for outgoing request registry load rejects duplicate request ids as corruption before exposing any persisted row to response matching: the anchored production guard preserves the modeled boundary', ('guard:outgoing-load-duplicate-request-id-corrupt-refusal', 'boundary:closed'), ('guard-broken:outgoing-load-duplicate-request-id-corrupt-refusal', 'risk:boundary-broken')),
    'outgoing-request-id-bounded-visible': ('W165A model102 boundary for outgoing request records require a nonempty request id of at most sixty-four characters with no hidden or control Unicode text: the anchored production guard preserves the modeled boundary', ('guard:outgoing-request-id-bounded-visible', 'boundary:closed'), ('guard-broken:outgoing-request-id-bounded-visible', 'risk:boundary-broken')),
    'outgoing-kind-closed-data-action-task': ('W165A model102 boundary for outgoing request records accept exactly the data action and task kinds and reject every other persisted kind: the anchored production guard preserves the modeled boundary', ('guard:outgoing-kind-closed-data-action-task', 'boundary:closed'), ('guard-broken:outgoing-kind-closed-data-action-task', 'risk:boundary-broken')),
    'outgoing-recipient-lowercase-valid-address': ('W165A model102 boundary for outgoing request records lowercase the expected responder and require it to be a valid address before normalization can succeed: the anchored production guard preserves the modeled boundary', ('guard:outgoing-recipient-lowercase-valid-address', 'boundary:closed'), ('guard-broken:outgoing-recipient-lowercase-valid-address', 'risk:boundary-broken')),
    'outgoing-scope-normalized-bounded-visible': ('W165A model102 boundary for outgoing request records normalize scope text then require the normalized scope to be nonempty bounded and free of hidden or control Unicode: the anchored production guard preserves the modeled boundary', ('guard:outgoing-scope-normalized-bounded-visible', 'boundary:closed'), ('guard-broken:outgoing-scope-normalized-bounded-visible', 'risk:boundary-broken')),
    'outgoing-created-expiry-strict-iso-required': ('W165A model102 boundary for outgoing request records require created-at and expires-at to pass strict ISO timestamp validation rather than loose Date.parse acceptance: the anchored production guard preserves the modeled boundary', ('guard:outgoing-created-expiry-strict-iso-required', 'boundary:closed'), ('guard-broken:outgoing-created-expiry-strict-iso-required', 'risk:boundary-broken')),
    'outgoing-responded-at-strict-iso-when-present': ('W165A model102 boundary for outgoing request records validate optional responded-at with the same strict ISO timestamp rule whenever the field is present: the anchored production guard preserves the modeled boundary', ('guard:outgoing-responded-at-strict-iso-when-present', 'boundary:closed'), ('guard-broken:outgoing-responded-at-strict-iso-when-present', 'risk:boundary-broken')),
    'outgoing-params-hash-bounded-visible-when-present': ('W165A model102 boundary for outgoing request records validate optional params-hash as bounded visible text no longer than one hundred twenty-eight characters: the anchored production guard preserves the modeled boundary', ('guard:outgoing-params-hash-bounded-visible-when-present', 'boundary:closed'), ('guard-broken:outgoing-params-hash-bounded-visible-when-present', 'risk:boundary-broken')),
    'outgoing-grant-id-bounded-visible-when-present': ('W165A model102 boundary for outgoing request records validate optional response grant ids as bounded visible text no longer than one hundred twenty-eight characters: the anchored production guard preserves the modeled boundary', ('guard:outgoing-grant-id-bounded-visible-when-present', 'boundary:closed'), ('guard-broken:outgoing-grant-id-bounded-visible-when-present', 'risk:boundary-broken')),
    'outgoing-hidden-control-text-rejected': ('W165A model102 boundary for outgoing request registry bounded text rejects zero-width formatting control surrogate and line or paragraph separator Unicode before persisted identifiers can match live traffic: the anchored production guard preserves the modeled boundary', ('guard:outgoing-hidden-control-text-rejected', 'boundary:closed'), ('guard-broken:outgoing-hidden-control-text-rejected', 'risk:boundary-broken')),
    'outgoing-visible-ordinary-unicode-preserved': ('W165A model102 boundary for outgoing request registry keeps ordinary visible Unicode request identifiers unchanged while rejecting only hidden control or boundary-invalid text: the anchored production guard preserves the modeled boundary', ('guard:outgoing-visible-ordinary-unicode-preserved', 'boundary:closed'), ('guard-broken:outgoing-visible-ordinary-unicode-preserved', 'risk:boundary-broken')),
    'outgoing-register-normalizes-before-cap-or-duplicate': ('W165A model102 boundary for outgoing registration normalizes and validates the input before duplicate or capacity decisions so invalid records never consume registry state: the anchored production guard preserves the modeled boundary', ('guard:outgoing-register-normalizes-before-cap-or-duplicate', 'boundary:closed'), ('guard-broken:outgoing-register-normalizes-before-cap-or-duplicate', 'risk:boundary-broken')),
    'outgoing-register-duplicate-false-no-append': ('W165A model102 boundary for outgoing registration returns false for an existing request id before appending or saving so duplicate registration cannot overwrite responder binding: the anchored production guard preserves the modeled boundary', ('guard:outgoing-register-duplicate-false-no-append', 'boundary:closed'), ('guard-broken:outgoing-register-duplicate-false-no-append', 'risk:boundary-broken')),
    'outgoing-register-save-failure-restores-items': ('W165A model102 boundary for outgoing registration restores the previous item array when the secure save fails so memory does not claim durable state that was never written: the anchored production guard preserves the modeled boundary', ('guard:outgoing-register-save-failure-restores-items', 'boundary:closed'), ('guard-broken:outgoing-register-save-failure-restores-items', 'risk:boundary-broken')),
    'outgoing-claim-response-only-live-unclaimed-unresponded': ('W165A model102 boundary for outgoing response claims succeed only for a registered request that has neither a terminal response nor an active in-memory claim: the anchored production guard preserves the modeled boundary', ('guard:outgoing-claim-response-only-live-unclaimed-unresponded', 'boundary:closed'), ('guard-broken:outgoing-claim-response-only-live-unclaimed-unresponded', 'risk:boundary-broken')),
    'outgoing-mark-responded-first-terminal-only': ('W165A model102 boundary for outgoing mark-responded returns false once a request is missing or already responded so duplicate terminal responses cannot overwrite the first response binding: the anchored production guard preserves the modeled boundary', ('guard:outgoing-mark-responded-first-terminal-only', 'boundary:closed'), ('guard-broken:outgoing-mark-responded-first-terminal-only', 'risk:boundary-broken')),
    'outgoing-mark-responded-save-failure-restores-response-fields': ('W165A model102 boundary for outgoing mark-responded rolls back responded-at and response-grant-id in memory when the secure save fails: the anchored production guard preserves the modeled boundary', ('guard:outgoing-mark-responded-save-failure-restores-response-fields', 'boundary:closed'), ('guard-broken:outgoing-mark-responded-save-failure-restores-response-fields', 'risk:boundary-broken')),
    'outgoing-makeroom-evicts-only-responded-or-expired': ('W165A model102 boundary for outgoing registry capacity eviction removes only rows already responded or expired and fails registration when no such row exists: the anchored production guard preserves the modeled boundary', ('guard:outgoing-makeroom-evicts-only-responded-or-expired', 'boundary:closed'), ('guard-broken:outgoing-makeroom-evicts-only-responded-or-expired', 'risk:boundary-broken')),
    'engine-env-control-set-includes-format-surrogate-separators': ('W165A model102 boundary for engine environment validation uses a Unicode control set covering control format surrogate and line or paragraph separator characters: the anchored production guard preserves the modeled boundary', ('guard:engine-env-control-set-includes-format-surrogate-separators', 'boundary:closed'), ('guard-broken:engine-env-control-set-includes-format-surrogate-separators', 'risk:boundary-broken')),
    'engine-env-values-length-capped-control-rejected': ('W165A model102 boundary for engine environment values are capped at four-thousand-ninety-six characters and rejected when the Unicode control set matches: the anchored production guard preserves the modeled boundary', ('guard:engine-env-values-length-capped-control-rejected', 'boundary:closed'), ('guard-broken:engine-env-values-length-capped-control-rejected', 'risk:boundary-broken')),
    'engine-required-env-trimmed-missing-fails': ('W165A model102 boundary for required engine environment values are trimmed and missing or empty values throw a named configuration error instead of being passed to a child process or network client: the anchored production guard preserves the modeled boundary', ('guard:engine-required-env-trimmed-missing-fails', 'boundary:closed'), ('guard-broken:engine-required-env-trimmed-missing-fails', 'risk:boundary-broken')),
    'engine-optional-env-empty-becomes-undefined': ('W165A model102 boundary for optional engine environment values are trimmed and empty input becomes undefined rather than a meaningful empty string: the anchored production guard preserves the modeled boundary', ('guard:engine-optional-env-empty-becomes-undefined', 'boundary:closed'), ('guard-broken:engine-optional-env-empty-becomes-undefined', 'risk:boundary-broken')),
    'engine-cli-binary-and-sandbox-must-be-absolute': ('W165A model102 boundary for command-line agent engines require both the binary path and sandbox directory to be absolute before spawning is configured: the anchored production guard preserves the modeled boundary', ('guard:engine-cli-binary-and-sandbox-must-be-absolute', 'boundary:closed'), ('guard-broken:engine-cli-binary-and-sandbox-must-be-absolute', 'risk:boundary-broken')),
    'engine-timeout-default-120000-when-empty': ('W165A model102 boundary for engine timeout parsing returns the exact one-hundred-twenty-second default when the environment value is empty: the anchored production guard preserves the modeled boundary', ('guard:engine-timeout-default-120000-when-empty', 'boundary:closed'), ('guard-broken:engine-timeout-default-120000-when-empty', 'risk:boundary-broken')),
    'engine-timeout-decimal-digits-only': ('W165A model102 boundary for engine timeout parsing accepts only decimal digit text and rejects hex exponent signed or fractional forms before numeric conversion: the anchored production guard preserves the modeled boundary', ('guard:engine-timeout-decimal-digits-only', 'boundary:closed'), ('guard-broken:engine-timeout-decimal-digits-only', 'risk:boundary-broken')),
    'engine-timeout-positive-max-900000': ('W165A model102 boundary for engine timeout parsing requires a positive integer no greater than nine hundred thousand milliseconds: the anchored production guard preserves the modeled boundary', ('guard:engine-timeout-positive-max-900000', 'boundary:closed'), ('guard-broken:engine-timeout-positive-max-900000', 'risk:boundary-broken')),
    'engine-timeout-parsed-before-kind-dispatch': ('W165A model102 boundary for engine configuration parses the shared timeout before kind-specific dispatch so malformed timeout input cannot be hidden by an otherwise valid engine kind: the anchored production guard preserves the modeled boundary', ('guard:engine-timeout-parsed-before-kind-dispatch', 'boundary:closed'), ('guard-broken:engine-timeout-parsed-before-kind-dispatch', 'risk:boundary-broken')),
    'engine-unknown-agent-kind-fails-closed': ('W165A model102 boundary for engine configuration rejects an unknown MEMBER_AGENT_KIND rather than silently disabling or substituting another execution engine: the anchored production guard preserves the modeled boundary', ('guard:engine-unknown-agent-kind-fails-closed', 'boundary:closed'), ('guard-broken:engine-unknown-agent-kind-fails-closed', 'risk:boundary-broken')),
    'engine-openai-env-requires-base-key-model': ('W165A model102 boundary for OpenAI-compatible engine configuration requires base URL API key and model fields before the engine can exist: the anchored production guard preserves the modeled boundary', ('guard:engine-openai-env-requires-base-key-model', 'boundary:closed'), ('guard-broken:engine-openai-env-requires-base-key-model', 'risk:boundary-broken')),
    'engine-webhook-env-requires-url-secret': ('W165A model102 boundary for webhook engine configuration requires both webhook URL and secret before the engine can exist: the anchored production guard preserves the modeled boundary', ('guard:engine-webhook-env-requires-url-secret', 'boundary:closed'), ('guard-broken:engine-webhook-env-requires-url-secret', 'risk:boundary-broken')),
    'engine-complete-composes-timeout-and-parent-signals': ('W165A model102 boundary for engine completion wraps each prompt in a fresh timeout signal composed with the optional parent cancellation signal: the anchored production guard preserves the modeled boundary', ('guard:engine-complete-composes-timeout-and-parent-signals', 'boundary:closed'), ('guard-broken:engine-complete-composes-timeout-and-parent-signals', 'risk:boundary-broken')),
    'openai-base-rejects-query-and-fragment': ('W165A model102 boundary for OpenAI-compatible base URL validation rejects any query string or fragment before endpoint concatenation: the anchored production guard preserves the modeled boundary', ('guard:openai-base-rejects-query-and-fragment', 'boundary:closed'), ('guard-broken:openai-base-rejects-query-and-fragment', 'risk:boundary-broken')),
    'openai-base-requires-https-or-loopback-policy': ('W165A model102 boundary for OpenAI-compatible base URL validation delegates the remaining origin decision to the HTTPS-or-loopback HTTP policy: the anchored production guard preserves the modeled boundary', ('guard:openai-base-requires-https-or-loopback-policy', 'boundary:closed'), ('guard-broken:openai-base-requires-https-or-loopback-policy', 'risk:boundary-broken')),
    'openai-base-trims-and-strips-trailing-slashes': ('W165A model102 boundary for OpenAI-compatible replies trim the configured base URL and remove trailing slashes before policy validation and endpoint construction: the anchored production guard preserves the modeled boundary', ('guard:openai-base-trims-and-strips-trailing-slashes', 'boundary:closed'), ('guard-broken:openai-base-trims-and-strips-trailing-slashes', 'risk:boundary-broken')),
    'openai-endpoint-single-chat-completions-suffix': ('W165A model102 boundary for OpenAI-compatible replies concatenate exactly one slash-delimited chat-completions suffix after the normalized base URL: the anchored production guard preserves the modeled boundary', ('guard:openai-endpoint-single-chat-completions-suffix', 'boundary:closed'), ('guard-broken:openai-endpoint-single-chat-completions-suffix', 'risk:boundary-broken')),
    'openai-invalid-base-throws-before-fetch': ('W165A model102 boundary for OpenAI-compatible replies throw the baseUrl error before any fetch call when policy validation fails: the anchored production guard preserves the modeled boundary', ('guard:openai-invalid-base-throws-before-fetch', 'boundary:closed'), ('guard-broken:openai-invalid-base-throws-before-fetch', 'risk:boundary-broken')),
    'openai-post-json-bearer-redirect-error-signal': ('W165A model102 boundary for OpenAI-compatible replies use POST JSON bearer authorization redirect-error and the caller abort signal for the single endpoint request: the anchored production guard preserves the modeled boundary', ('guard:openai-post-json-bearer-redirect-error-signal', 'boundary:closed'), ('guard-broken:openai-post-json-bearer-redirect-error-signal', 'risk:boundary-broken')),
    'openai-nonok-closes-body-status-only-error': ('W165A model102 boundary for OpenAI-compatible replies close non-OK response bodies and throw a status-only error without response text or API key material: the anchored production guard preserves the modeled boundary', ('guard:openai-nonok-closes-body-status-only-error', 'boundary:closed'), ('guard-broken:openai-nonok-closes-body-status-only-error', 'risk:boundary-broken')),
    'openai-response-bounded-content-required-truncated': ('W165A model102 boundary for OpenAI-compatible replies parse bounded JSON require string choices-zero message content and truncate it by UTF-8 byte budget: the anchored production guard preserves the modeled boundary', ('guard:openai-response-bounded-content-required-truncated', 'boundary:closed'), ('guard-broken:openai-response-bounded-content-required-truncated', 'risk:boundary-broken')),
    'webhook-url-policy-hmac-body-json-redirect-error': ('W165A model102 boundary for webhook replies require the HTTPS-or-loopback URL policy sign the exact JSON prompt body with hex HMAC-SHA256 and POST it with redirect-error plus the caller signal: the anchored production guard preserves the modeled boundary', ('guard:webhook-url-policy-hmac-body-json-redirect-error', 'boundary:closed'), ('guard-broken:webhook-url-policy-hmac-body-json-redirect-error', 'risk:boundary-broken')),
    'cli-consent-id-hidden-unicode-rejected-before-dispatch': ('W165A model102 boundary for CLI approval commands reject hidden Unicode in the consent id before any owner API request or command dispatch branch can act on it: the anchored production guard preserves the modeled boundary', ('guard:cli-consent-id-hidden-unicode-rejected-before-dispatch', 'boundary:closed'), ('guard-broken:cli-consent-id-hidden-unicode-rejected-before-dispatch', 'risk:boundary-broken')),
    'cli-hidden-check-covers-approve-and-deny': ('W165A model102 boundary for the CLI hidden-Unicode consent-id guard explicitly covers both approve and deny commands: the anchored production guard preserves the modeled boundary', ('guard:cli-hidden-check-covers-approve-and-deny', 'boundary:closed'), ('guard-broken:cli-hidden-check-covers-approve-and-deny', 'risk:boundary-broken')),
    'cli-approve-conflict-length-control-empty-rejected': ('W165A model102 boundary for CLI approve rejects conflicting positional and flag ids over-sixty-four-character ids ASCII control text and empty input before contacting the owner API: the anchored production guard preserves the modeled boundary', ('guard:cli-approve-conflict-length-control-empty-rejected', 'boundary:closed'), ('guard-broken:cli-approve-conflict-length-control-empty-rejected', 'risk:boundary-broken')),
    'cli-approve-visible-id-encoded-owner-post': ('W165A model102 boundary for CLI approve percent-encodes a visible consent id in the exact owner API approve path and uses a POST with the owner header: the anchored production guard preserves the modeled boundary', ('guard:cli-approve-visible-id-encoded-owner-post', 'boundary:closed'), ('guard-broken:cli-approve-visible-id-encoded-owner-post', 'risk:boundary-broken')),
    'cli-deny-visible-id-encoded-owner-post': ('W165A model102 boundary for CLI deny percent-encodes a visible consent id in the exact owner API deny path and uses a POST with the owner header: the anchored production guard preserves the modeled boundary', ('guard:cli-deny-visible-id-encoded-owner-post', 'boundary:closed'), ('guard-broken:cli-deny-visible-id-encoded-owner-post', 'risk:boundary-broken')),
    'helper-manual-openai-url-uses-strict-openai-policy': ('W165A model102 boundary for helper manual OpenAI-compatible agents trim trailing slashes and validate the base URL with the stricter OpenAI policy that also forbids query and fragment text: the anchored production guard preserves the modeled boundary', ('guard:helper-manual-openai-url-uses-strict-openai-policy', 'boundary:closed'), ('guard-broken:helper-manual-openai-url-uses-strict-openai-policy', 'risk:boundary-broken')),
    'helper-manual-webhook-url-uses-general-https-loopback-policy': ('W165A model102 boundary for helper manual webhook agents validate webhook URLs with the general HTTPS-or-loopback HTTP policy rather than the stricter OpenAI base-url rule: the anchored production guard preserves the modeled boundary', ('guard:helper-manual-webhook-url-uses-general-https-loopback-policy', 'boundary:closed'), ('guard-broken:helper-manual-webhook-url-uses-general-https-loopback-policy', 'risk:boundary-broken')),
    'helper-manual-secret-written-before-config-rollback': ('W165A model102 boundary for helper manual agent creation writes the secret file before config publication and removes that secret when config writing fails: the anchored production guard preserves the modeled boundary', ('guard:helper-manual-secret-written-before-config-rollback', 'boundary:closed'), ('guard-broken:helper-manual-secret-written-before-config-rollback', 'risk:boundary-broken')),
    'runtime-loads-outgoing-registry-before-start': ('W165A model102 boundary for member runtime constructs the outgoing request registry at the state path and awaits its fail-closed load before wiring envelope handling: the anchored production guard preserves the modeled boundary', ('guard:runtime-loads-outgoing-registry-before-start', 'boundary:closed'), ('guard-broken:runtime-loads-outgoing-registry-before-start', 'risk:boundary-broken')),
    'runtime-engine-config-create-and-wire': ('W165A model102 boundary for member runtime reads engine configuration from the environment creates the matching reply engine and only then wires a completion callback: the anchored production guard preserves the modeled boundary', ('guard:runtime-engine-config-create-and-wire', 'boundary:closed'), ('guard-broken:runtime-engine-config-create-and-wire', 'risk:boundary-broken')),
    'runtime-complete-enforces-operation-signal-and-timeout': ('W165A model102 boundary for member runtime completion checks the seat operation signal then composes that parent signal with the configured engine timeout for every prompt: the anchored production guard preserves the modeled boundary', ('guard:runtime-complete-enforces-operation-signal-and-timeout', 'boundary:closed'), ('guard-broken:runtime-complete-enforces-operation-signal-and-timeout', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave165a-member163d-retry-engines-outgoing-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 165A model102 member retry engines outgoing boundary',
    )
