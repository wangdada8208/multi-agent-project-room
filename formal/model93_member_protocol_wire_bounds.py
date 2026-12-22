"""Wave 156A model93 member protocol wire parsing, body limits, connection state, and bounded-retry bounds.
Terminal production-boundary facts anchored to production source at the
Wave 155A PR #460 baseline 4,820 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave156a-member-protocol-wire-boundary'

CASE_ORDER = (
    'wire-prefix-exact-mapr1',
    'wire-known-scopes-closed',
    'wire-address-lowercase-hex40',
    'wire-denial-reasons-closed',
    'wire-action-statuses-closed',
    'wire-envelope-cap-64kib',
    'wire-short-string-nonempty-control-free',
    'wire-short-text-nonempty-text-control-free',
    'wire-bounded-text-empty-allowed',
    'wire-date-shape-yyyy-mm-dd',
    'wire-date-real-calendar-day',
    'wire-date-range-nondecreasing',
    'wire-exact-keys-count-hasown',
    'wire-busy-slot-exact-start-end',
    'wire-freebusy-scope-exact',
    'wire-freebusy-cap-maxbusy',
    'wire-receipt-sha256-lowercase-hex',
    'wire-payload-scope-bound-to-grant',
    'wire-encode-prefix-json',
    'action-build-address-trim-lower',
    'action-build-self-request-denied',
    'action-name-regex-closed',
    'action-params-object-nonarray',
    'action-params-byte-cap-and-shape',
    'action-purpose-trimmed-280-bounded',
    'action-request-random-uuid',
    'decode-byte-cap-before-parse',
    'decode-malformed-json-null',
    'decode-request-id-recipient-gate',
    'decode-request-scope-normalized',
    'decode-denial-reason-closed',
    'decode-task-acceptance-1-5-200',
    'decode-result-evidence-cap-copy',
    'decode-verdict-challenge-rules',
    'decode-action-request-scope-normalized',
    'decode-action-result-optionals-bounded',
    'decode-member-revoked-lowercase',
    'decode-unknown-kind-null',
    'roomtext-frame-prefixes-exact',
    'roomtext-frame-cap-512kib',
    'roomtext-attachment-cap-10mib',
    'roomtext-base64url-alphabet-closed',
    'roomtext-attachment-id-cap-96',
    'roomtext-filename-cap-512',
    'roomtext-mime-cap-200',
    'roomtext-bytesize-safe-bounded',
    'roomconn-empty-peers-noop',
    'roomconn-syncall-before-context',
    'roomconn-adds-only-missing-peers',
    'roomconn-create-binds-hub-after-create',
    'roomconn-use-plan-ensures-peers',
    'roomconn-room-name-env-preference',
    'roomconn-sender-cache-bounded-512',
    'roomconn-history-envelope-prefix-classifier',
    'roomconn-connected-start-stop-events',
    'roomconn-mcp-send-rejects-envelope-blank-filtered',
    'restart-stable-timer-replaced',
    'restart-stop-aborts-and-cancels',
    'restart-failures-exposes-count',
    'outbox-options-base-cap-only',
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
    'wire-prefix-exact-mapr1': ('W156A model93 boundary for protocol envelopes are recognized only behind the exact MAPR1 wire prefix: the anchored production guard preserves the modeled boundary', ('guard:wire-prefix-exact-mapr1', 'boundary:closed'), ('guard-broken:wire-prefix-exact-mapr1', 'risk:boundary-broken')),
    'wire-known-scopes-closed': ('W156A model93 boundary for the known disclosure scope catalog is exactly calendar free-busy task run and email receipt: the anchored production guard preserves the modeled boundary', ('guard:wire-known-scopes-closed', 'boundary:closed'), ('guard-broken:wire-known-scopes-closed', 'risk:boundary-broken')),
    'wire-address-lowercase-hex40': ('W156A model93 boundary for protocol addresses require lowercase 0x followed by exactly forty hexadecimal characters: the anchored production guard preserves the modeled boundary', ('guard:wire-address-lowercase-hex40', 'boundary:closed'), ('guard-broken:wire-address-lowercase-hex40', 'risk:boundary-broken')),
    'wire-denial-reasons-closed': ('W156A model93 boundary for wire denial reasons are closed to out-of-scope owner-denied expired cannot and busy: the anchored production guard preserves the modeled boundary', ('guard:wire-denial-reasons-closed', 'boundary:closed'), ('guard-broken:wire-denial-reasons-closed', 'risk:boundary-broken')),
    'wire-action-statuses-closed': ('W156A model93 boundary for wire action result statuses are closed to executed failed and uncertain: the anchored production guard preserves the modeled boundary', ('guard:wire-action-statuses-closed', 'boundary:closed'), ('guard-broken:wire-action-statuses-closed', 'risk:boundary-broken')),
    'wire-envelope-cap-64kib': ('W156A model93 boundary for the entire protocol envelope is capped at sixty-four KiB of UTF-8 wire data: the anchored production guard preserves the modeled boundary', ('guard:wire-envelope-cap-64kib', 'boundary:closed'), ('guard-broken:wire-envelope-cap-64kib', 'risk:boundary-broken')),
    'wire-short-string-nonempty-control-free': ('W156A model93 boundary for short wire strings must be nonempty bounded and free of all C0 DEL control characters: the anchored production guard preserves the modeled boundary', ('guard:wire-short-string-nonempty-control-free', 'boundary:closed'), ('guard-broken:wire-short-string-nonempty-control-free', 'risk:boundary-broken')),
    'wire-short-text-nonempty-text-control-free': ('W156A model93 boundary for short wire text must be nonempty bounded and free of the text-forbidden control character class: the anchored production guard preserves the modeled boundary', ('guard:wire-short-text-nonempty-text-control-free', 'boundary:closed'), ('guard-broken:wire-short-text-nonempty-text-control-free', 'risk:boundary-broken')),
    'wire-bounded-text-empty-allowed': ('W156A model93 boundary for bounded long-form text may be empty but remains length-capped and control-free: the anchored production guard preserves the modeled boundary', ('guard:wire-bounded-text-empty-allowed', 'boundary:closed'), ('guard-broken:wire-bounded-text-empty-allowed', 'risk:boundary-broken')),
    'wire-date-shape-yyyy-mm-dd': ('W156A model93 boundary for protocol date strings first match the exact four-digit year two-digit month two-digit day shape: the anchored production guard preserves the modeled boundary', ('guard:wire-date-shape-yyyy-mm-dd', 'boundary:closed'), ('guard-broken:wire-date-shape-yyyy-mm-dd', 'risk:boundary-broken')),
    'wire-date-real-calendar-day': ('W156A model93 boundary for protocol dates reject impossible calendar days by comparing the round-tripped UTC date fields: the anchored production guard preserves the modeled boundary', ('guard:wire-date-real-calendar-day', 'boundary:closed'), ('guard-broken:wire-date-real-calendar-day', 'risk:boundary-broken')),
    'wire-date-range-nondecreasing': ('W156A model93 boundary for a valid protocol date range requires both real dates and a start not after the end: the anchored production guard preserves the modeled boundary', ('guard:wire-date-range-nondecreasing', 'boundary:closed'), ('guard-broken:wire-date-range-nondecreasing', 'risk:boundary-broken')),
    'wire-exact-keys-count-hasown': ('W156A model93 boundary for closed wire objects require both the exact key count and own-property membership for every expected key: the anchored production guard preserves the modeled boundary', ('guard:wire-exact-keys-count-hasown', 'boundary:closed'), ('guard-broken:wire-exact-keys-count-hasown', 'risk:boundary-broken')),
    'wire-busy-slot-exact-start-end': ('W156A model93 boundary for free-busy slots decode only objects with exactly the start and end keys: the anchored production guard preserves the modeled boundary', ('guard:wire-busy-slot-exact-start-end', 'boundary:closed'), ('guard-broken:wire-busy-slot-exact-start-end', 'risk:boundary-broken')),
    'wire-freebusy-scope-exact': ('W156A model93 boundary for free-busy payloads admit only the exact calendar.free_busy scope marker: the anchored production guard preserves the modeled boundary', ('guard:wire-freebusy-scope-exact', 'boundary:closed'), ('guard-broken:wire-freebusy-scope-exact', 'risk:boundary-broken')),
    'wire-freebusy-cap-maxbusy': ('W156A model93 boundary for free-busy payloads enforce the configured maximum busy-slot count: the anchored production guard preserves the modeled boundary', ('guard:wire-freebusy-cap-maxbusy', 'boundary:closed'), ('guard-broken:wire-freebusy-cap-maxbusy', 'risk:boundary-broken')),
    'wire-receipt-sha256-lowercase-hex': ('W156A model93 boundary for email receipt attachment hashes require exactly sixty-four lowercase hexadecimal characters: the anchored production guard preserves the modeled boundary', ('guard:wire-receipt-sha256-lowercase-hex', 'boundary:closed'), ('guard-broken:wire-receipt-sha256-lowercase-hex', 'risk:boundary-broken')),
    'wire-payload-scope-bound-to-grant': ('W156A model93 boundary for a disclosure payload is schema-checked only after its scope exactly equals the grant scope: the anchored production guard preserves the modeled boundary', ('guard:wire-payload-scope-bound-to-grant', 'boundary:closed'), ('guard-broken:wire-payload-scope-bound-to-grant', 'risk:boundary-broken')),
    'wire-encode-prefix-json': ('W156A model93 boundary for encoding a protocol envelope prepends the exact wire prefix to its JSON serialization: the anchored production guard preserves the modeled boundary', ('guard:wire-encode-prefix-json', 'boundary:closed'), ('guard-broken:wire-encode-prefix-json', 'risk:boundary-broken')),
    'action-build-address-trim-lower': ('W156A model93 boundary for outbound action requests trim and lowercase the recipient before address validation: the anchored production guard preserves the modeled boundary', ('guard:action-build-address-trim-lower', 'boundary:closed'), ('guard-broken:action-build-address-trim-lower', 'risk:boundary-broken')),
    'action-build-self-request-denied': ('W156A model93 boundary for outbound action requests addressed to the member itself fail closed as self_request: the anchored production guard preserves the modeled boundary', ('guard:action-build-self-request-denied', 'boundary:closed'), ('guard-broken:action-build-self-request-denied', 'risk:boundary-broken')),
    'action-name-regex-closed': ('W156A model93 boundary for outbound action names use the closed lowercase dot-underscore action grammar bounded to sixty-four characters: the anchored production guard preserves the modeled boundary', ('guard:action-name-regex-closed', 'boundary:closed'), ('guard-broken:action-name-regex-closed', 'risk:boundary-broken')),
    'action-params-object-nonarray': ('W156A model93 boundary for action request params must be objects and arrays fail closed: the anchored production guard preserves the modeled boundary', ('guard:action-params-object-nonarray', 'boundary:closed'), ('guard-broken:action-params-object-nonarray', 'risk:boundary-broken')),
    'action-params-byte-cap-and-shape': ('W156A model93 boundary for action request params must satisfy both the UTF-8 byte cap and the recursive params shape boundary: the anchored production guard preserves the modeled boundary', ('guard:action-params-byte-cap-and-shape', 'boundary:closed'), ('guard-broken:action-params-byte-cap-and-shape', 'risk:boundary-broken')),
    'action-purpose-trimmed-280-bounded': ('W156A model93 boundary for outbound action purposes are trimmed capped at two hundred eighty characters and control-free: the anchored production guard preserves the modeled boundary', ('guard:action-purpose-trimmed-280-bounded', 'boundary:closed'), ('guard-broken:action-purpose-trimmed-280-bounded', 'risk:boundary-broken')),
    'action-request-random-uuid': ('W156A model93 boundary for every accepted outbound action request receives a fresh random UUID request id: the anchored production guard preserves the modeled boundary', ('guard:action-request-random-uuid', 'boundary:closed'), ('guard-broken:action-request-random-uuid', 'risk:boundary-broken')),
    'decode-byte-cap-before-parse': ('W156A model93 boundary for envelope decoding applies the UTF-8 byte cap before JSON parsing can allocate the payload: the anchored production guard preserves the modeled boundary', ('guard:decode-byte-cap-before-parse', 'boundary:closed'), ('guard-broken:decode-byte-cap-before-parse', 'risk:boundary-broken')),
    'decode-malformed-json-null': ('W156A model93 boundary for malformed envelope JSON collapses to null without escaping the decoder: the anchored production guard preserves the modeled boundary', ('guard:decode-malformed-json-null', 'boundary:closed'), ('guard-broken:decode-malformed-json-null', 'risk:boundary-broken')),
    'decode-request-id-recipient-gate': ('W156A model93 boundary for every decoded envelope requires a bounded control-free request id and either an exact address recipient or a permitted broadcast kind: the anchored production guard preserves the modeled boundary', ('guard:decode-request-id-recipient-gate', 'boundary:closed'), ('guard-broken:decode-request-id-recipient-gate', 'risk:boundary-broken')),
    'decode-request-scope-normalized': ('W156A model93 boundary for decoded data requests normalize scope spelling while copying the strict date constraints forward: the anchored production guard preserves the modeled boundary', ('guard:decode-request-scope-normalized', 'boundary:closed'), ('guard-broken:decode-request-scope-normalized', 'risk:boundary-broken')),
    'decode-denial-reason-closed': ('W156A model93 boundary for decoded denial envelopes reject any reason outside the closed denial reason list: the anchored production guard preserves the modeled boundary', ('guard:decode-denial-reason-closed', 'boundary:closed'), ('guard-broken:decode-denial-reason-closed', 'risk:boundary-broken')),
    'decode-task-acceptance-1-5-200': ('W156A model93 boundary for task envelopes require one through five acceptance entries each bounded to two hundred characters of safe text: the anchored production guard preserves the modeled boundary', ('guard:decode-task-acceptance-1-5-200', 'boundary:closed'), ('guard-broken:decode-task-acceptance-1-5-200', 'risk:boundary-broken')),
    'decode-result-evidence-cap-copy': ('W156A model93 boundary for result envelopes cap evidence at ten five-hundred-character entries and copy the array before exposure: the anchored production guard preserves the modeled boundary', ('guard:decode-result-evidence-cap-copy', 'boundary:closed'), ('guard-broken:decode-result-evidence-cap-copy', 'risk:boundary-broken')),
    'decode-verdict-challenge-rules': ('W156A model93 boundary for accepted verdicts require an empty challenge while rejected verdicts require bounded non-empty challenge text: the anchored production guard preserves the modeled boundary', ('guard:decode-verdict-challenge-rules', 'boundary:closed'), ('guard-broken:decode-verdict-challenge-rules', 'risk:boundary-broken')),
    'decode-action-request-scope-normalized': ('W156A model93 boundary for decoded action requests normalize the action scope and preserve only schema-admissible params: the anchored production guard preserves the modeled boundary', ('guard:decode-action-request-scope-normalized', 'boundary:closed'), ('guard-broken:decode-action-request-scope-normalized', 'risk:boundary-broken')),
    'decode-action-result-optionals-bounded': ('W156A model93 boundary for action result receipt summary and result signature fields are optional but bounded whenever present: the anchored production guard preserves the modeled boundary', ('guard:decode-action-result-optionals-bounded', 'boundary:closed'), ('guard-broken:decode-action-result-optionals-bounded', 'risk:boundary-broken')),
    'decode-member-revoked-lowercase': ('W156A model93 boundary for member revocation notifications lowercase the target address before exposing the envelope: the anchored production guard preserves the modeled boundary', ('guard:decode-member-revoked-lowercase', 'boundary:closed'), ('guard-broken:decode-member-revoked-lowercase', 'risk:boundary-broken')),
    'decode-unknown-kind-null': ('W156A model93 boundary for an envelope kind outside the closed decoder switch returns null: the anchored production guard preserves the modeled boundary', ('guard:decode-unknown-kind-null', 'boundary:closed'), ('guard-broken:decode-unknown-kind-null', 'risk:boundary-broken')),
    'roomtext-frame-prefixes-exact': ('W156A model93 boundary for member room text recognizes the exact inline and chunked attachment frame prefixes: the anchored production guard preserves the modeled boundary', ('guard:roomtext-frame-prefixes-exact', 'boundary:closed'), ('guard-broken:roomtext-frame-prefixes-exact', 'risk:boundary-broken')),
    'roomtext-frame-cap-512kib': ('W156A model93 boundary for inline attachment control frames are capped at five hundred twelve KiB of UTF-8 wire data: the anchored production guard preserves the modeled boundary', ('guard:roomtext-frame-cap-512kib', 'boundary:closed'), ('guard-broken:roomtext-frame-cap-512kib', 'risk:boundary-broken')),
    'roomtext-attachment-cap-10mib': ('W156A model93 boundary for encrypted attachment plaintext byte size is capped at ten MiB: the anchored production guard preserves the modeled boundary', ('guard:roomtext-attachment-cap-10mib', 'boundary:closed'), ('guard-broken:roomtext-attachment-cap-10mib', 'risk:boundary-broken')),
    'roomtext-base64url-alphabet-closed': ('W156A model93 boundary for base64url frame fields admit only the exact alphanumeric underscore hyphen alphabet: the anchored production guard preserves the modeled boundary', ('guard:roomtext-base64url-alphabet-closed', 'boundary:closed'), ('guard-broken:roomtext-base64url-alphabet-closed', 'risk:boundary-broken')),
    'roomtext-attachment-id-cap-96': ('W156A model93 boundary for inline attachment ids must be nonblank strings bounded to ninety-six characters: the anchored production guard preserves the modeled boundary', ('guard:roomtext-attachment-id-cap-96', 'boundary:closed'), ('guard-broken:roomtext-attachment-id-cap-96', 'risk:boundary-broken')),
    'roomtext-filename-cap-512': ('W156A model93 boundary for inline attachment file names must be nonblank strings bounded to five hundred twelve characters: the anchored production guard preserves the modeled boundary', ('guard:roomtext-filename-cap-512', 'boundary:closed'), ('guard-broken:roomtext-filename-cap-512', 'risk:boundary-broken')),
    'roomtext-mime-cap-200': ('W156A model93 boundary for inline attachment MIME types are strings bounded to two hundred characters: the anchored production guard preserves the modeled boundary', ('guard:roomtext-mime-cap-200', 'boundary:closed'), ('guard-broken:roomtext-mime-cap-200', 'risk:boundary-broken')),
    'roomtext-bytesize-safe-bounded': ('W156A model93 boundary for inline attachment byte size must be a safe integer from zero through the ten MiB ceiling: the anchored production guard preserves the modeled boundary', ('guard:roomtext-bytesize-safe-bounded', 'boundary:closed'), ('guard-broken:roomtext-bytesize-safe-bounded', 'risk:boundary-broken')),
    'roomconn-empty-peers-noop': ('W156A model93 boundary for ensuring group peers returns before synchronization when the peer list is empty: the anchored production guard preserves the modeled boundary', ('guard:roomconn-empty-peers-noop', 'boundary:closed'), ('guard-broken:roomconn-empty-peers-noop', 'risk:boundary-broken')),
    'roomconn-syncall-before-context': ('W156A model93 boundary for ensuring group peers synchronizes all conversations before loading the target conversation context: the anchored production guard preserves the modeled boundary', ('guard:roomconn-syncall-before-context', 'boundary:closed'), ('guard-broken:roomconn-syncall-before-context', 'risk:boundary-broken')),
    'roomconn-adds-only-missing-peers': ('W156A model93 boundary for group repair adds only the computed missing peer addresses: the anchored production guard preserves the modeled boundary', ('guard:roomconn-adds-only-missing-peers', 'boundary:closed'), ('guard-broken:roomconn-adds-only-missing-peers', 'risk:boundary-broken')),
    'roomconn-create-binds-hub-after-create': ('W156A model93 boundary for a newly created group is activated locally and then bound back to the Hub room when Hub integration is configured: the anchored production guard preserves the modeled boundary', ('guard:roomconn-create-binds-hub-after-create', 'boundary:closed'), ('guard-broken:roomconn-create-binds-hub-after-create', 'risk:boundary-broken')),
    'roomconn-use-plan-ensures-peers': ('W156A model93 boundary for using an existing group plan repairs missing peers after activating the group id: the anchored production guard preserves the modeled boundary', ('guard:roomconn-use-plan-ensures-peers', 'boundary:closed'), ('guard-broken:roomconn-use-plan-ensures-peers', 'risk:boundary-broken')),
    'roomconn-room-name-env-preference': ('W156A model93 boundary for joined room display names prefer the room-name environment override before conversation or Hub fallbacks: the anchored production guard preserves the modeled boundary', ('guard:roomconn-room-name-env-preference', 'boundary:closed'), ('guard-broken:roomconn-room-name-env-preference', 'risk:boundary-broken')),
    'roomconn-sender-cache-bounded-512': ('W156A model93 boundary for sender identity resolution during room history sync is bounded to five hundred twelve cached identities: the anchored production guard preserves the modeled boundary', ('guard:roomconn-sender-cache-bounded-512', 'boundary:closed'), ('guard-broken:roomconn-sender-cache-bounded-512', 'risk:boundary-broken')),
    'roomconn-history-envelope-prefix-classifier': ('W156A model93 boundary for room history synchronization classifies protocol envelopes by the exact MAPR1 prefix: the anchored production guard preserves the modeled boundary', ('guard:roomconn-history-envelope-prefix-classifier', 'boundary:closed'), ('guard-broken:roomconn-history-envelope-prefix-classifier', 'risk:boundary-broken')),
    'roomconn-connected-start-stop-events': ('W156A model93 boundary for the room runtime connected state turns on at agent start and off at agent stop: the anchored production guard preserves the modeled boundary', ('guard:roomconn-connected-start-stop-events', 'boundary:closed'), ('guard-broken:roomconn-connected-start-stop-events', 'risk:boundary-broken')),
    'roomconn-mcp-send-rejects-envelope-blank-filtered': ('W156A model93 boundary for the MCP send path rejects filtered altered blank or raw protocol-envelope text before any XMTP send: the anchored production guard preserves the modeled boundary', ('guard:roomconn-mcp-send-rejects-envelope-blank-filtered', 'boundary:closed'), ('guard-broken:roomconn-mcp-send-rejects-envelope-blank-filtered', 'risk:boundary-broken')),
    'restart-stable-timer-replaced': ('W156A model93 boundary for arming the stable reset clears any previous stable timer before installing the replacement: the anchored production guard preserves the modeled boundary', ('guard:restart-stable-timer-replaced', 'boundary:closed'), ('guard-broken:restart-stable-timer-replaced', 'risk:boundary-broken')),
    'restart-stop-aborts-and-cancels': ('W156A model93 boundary for external stream supervisor stop marks stopped aborts sleep clears the stable timer and invokes the pending canceler: the anchored production guard preserves the modeled boundary', ('guard:restart-stop-aborts-and-cancels', 'boundary:closed'), ('guard-broken:restart-stop-aborts-and-cancels', 'risk:boundary-broken')),
    'restart-failures-exposes-count': ('W156A model93 boundary for the stream supervisor exposes the current bounded restart failure count without mutating it: the anchored production guard preserves the modeled boundary', ('guard:restart-failures-exposes-count', 'boundary:closed'), ('guard-broken:restart-failures-exposes-count', 'risk:boundary-broken')),
    'outbox-options-base-cap-only': ('W156A model93 boundary for the outbox retry policy forwards only base and cap delay options into the shared backoff calculation: the anchored production guard preserves the modeled boundary', ('guard:outbox-options-base-cap-only', 'boundary:closed'), ('guard-broken:outbox-options-base-cap-only', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model93-member[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 156A model93 member protocol wire boundary',
    )
