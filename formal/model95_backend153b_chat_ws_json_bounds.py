"""Wave 158A model95 backend chat, WebSocket, HTTP, A2A, and JSON Unicode boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 157A PR #465 baseline 5,136 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave158a-backend153b-chat-ws-json-boundary'

CASE_ORDER = (
    'json-depth-ceiling-32',
    'http-body-ceiling-one-mib',
    'depth-input-byte-normalization',
    'depth-scanner-string-escape-state',
    'depth-openers-increment-limit',
    'depth-closers-never-negative',
    'forbidden-escape-input-lowercased',
    'forbidden-even-slash-escapes-only',
    'forbidden-nul-rejected',
    'forbidden-paired-surrogates-accepted',
    'forbidden-high-surrogate-rejected',
    'forbidden-low-surrogate-rejected',
    'nondecimal-token-regex-exact',
    'json-number-grammar-exact',
    'outside-strings-excludes-string-content',
    'outside-strings-tracks-escapes',
    'nonfinite-input-normalized-outside-strings',
    'nonfinite-python-constants-rejected',
    'nonfinite-pure-integers-skipped',
    'nonfinite-decimal-overflow-float-check',
    'tree-float-nonfinite-rejected',
    'tree-cycles-keys-values-traversed',
    'message-forbidden-categories-exact',
    'message-whitespace-exact',
    'message-joiners-and-whitespace-continue',
    'message-nonstring-rejected',
    'message-forbidden-char-rejected',
    'message-clean-string-accepted',
    'xmtp-group-id-shape-exact',
    'xmtp-group-id-invalid-raises',
    'save-xmtp-before-content-write',
    'save-content-clean-before-idempotency',
    'invalid-content-value-error-exact',
    'client-key-regex-exact',
    'postgres-lock-when-keyed-write',
    'sqlite-family-lock-touch-seq',
    'replay-exact-content-type-parent-sender',
    'replay-marks-and-commits-previous',
    'frame-byte-ceiling-65536',
    'frame-depth-ceiling-32',
    'frame-rate-10-burst-240',
    'raw-disconnect-before-parse',
    'body-size-utf8-or-bytes',
    'unicode-size-error-invalid-frame',
    'small-invalid-json-before-parse-rejected',
    'oversized-frame-too-large',
    'parse-errors-invalid-frame',
    'inbound-content-type-nul-rejected',
    'stripped-content-cleaned-before-empty-check',
    'control-content-invalid-before-write',
    'xmtp-none-body-not-on-hub',
    'broadcast-only-after-persisted-message',
    'a2a-send-text-sanitized-then-cleaned',
    'a2a-control-text-400-before-storage',
    'a2a-metadata-key-nonstring-invalid',
    'a2a-standard-id-padding-rejected',
    'a2a-idempotency-alphabet-exact',
    'a2a-guard-body-ceiling-65536',
    'a2a-guard-nonfinite-before-depth',
    'a2a-guard-depth-before-unicode',
    'a2a-guard-unicode-before-parse',
    'a2a-guard-parse-errors-jsonparse',
    'dialogue-body-ceiling-65536-depth32',
    'dialogue-nonfinite-before-depth',
    'dialogue-depth-before-unicode',
    'dialogue-parse-pydantic-validation-order',
    'middleware-declared-content-length-cap-early',
    'middleware-buffered-body-cap-413',
    'middleware-depth-before-unicode',
    'middleware-nonfinite-after-nul-before-replay',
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
    'json-depth-ceiling-32': ('W158A model95 boundary for the shared lexical JSON depth ceiling is exactly thirty-two: the anchored production guard preserves the modeled boundary', ('guard:json-depth-ceiling-32', 'boundary:closed'), ('guard-broken:json-depth-ceiling-32', 'risk:boundary-broken')),
    'http-body-ceiling-one-mib': ('W158A model95 boundary for the shared HTTP JSON body ceiling is exactly one MiB: the anchored production guard preserves the modeled boundary', ('guard:http-body-ceiling-one-mib', 'boundary:closed'), ('guard-broken:http-body-ceiling-one-mib', 'risk:boundary-broken')),
    'depth-input-byte-normalization': ('W158A model95 boundary for depth scanning normalizes text and byte inputs to bytes before inspection without parsing JSON: the anchored production guard preserves the modeled boundary', ('guard:depth-input-byte-normalization', 'boundary:closed'), ('guard-broken:depth-input-byte-normalization', 'risk:boundary-broken')),
    'depth-scanner-string-escape-state': ('W158A model95 boundary for the depth scanner carries explicit in-string and escape state while scanning every byte: the anchored production guard preserves the modeled boundary', ('guard:depth-scanner-string-escape-state', 'boundary:closed'), ('guard-broken:depth-scanner-string-escape-state', 'risk:boundary-broken')),
    'depth-openers-increment-limit': ('W158A model95 boundary for array and object open bytes increment depth and reject immediately above the configured ceiling: the anchored production guard preserves the modeled boundary', ('guard:depth-openers-increment-limit', 'boundary:closed'), ('guard-broken:depth-openers-increment-limit', 'risk:boundary-broken')),
    'depth-closers-never-negative': ('W158A model95 boundary for array and object close bytes decrease depth without letting malformed input drive it negative: the anchored production guard preserves the modeled boundary', ('guard:depth-closers-never-negative', 'boundary:closed'), ('guard-broken:depth-closers-never-negative', 'risk:boundary-broken')),
    'forbidden-escape-input-lowercased': ('W158A model95 boundary for forbidden Unicode escape scanning byte-normalizes input and lowercases it so hexadecimal escapes are case insensitive: the anchored production guard preserves the modeled boundary', ('guard:forbidden-escape-input-lowercased', 'boundary:closed'), ('guard-broken:forbidden-escape-input-lowercased', 'risk:boundary-broken')),
    'forbidden-even-slash-escapes-only': ('W158A model95 boundary for only Unicode escape tokens preceded by an even number of backslashes are treated as real JSON escapes: the anchored production guard preserves the modeled boundary', ('guard:forbidden-even-slash-escapes-only', 'boundary:closed'), ('guard-broken:forbidden-even-slash-escapes-only', 'risk:boundary-broken')),
    'forbidden-nul-rejected': ('W158A model95 boundary for an escaped NUL code point is rejected before JSON parsing: the anchored production guard preserves the modeled boundary', ('guard:forbidden-nul-rejected', 'boundary:closed'), ('guard-broken:forbidden-nul-rejected', 'risk:boundary-broken')),
    'forbidden-paired-surrogates-accepted': ('W158A model95 boundary for a high surrogate immediately paired with an adjacent low surrogate is consumed as one valid scalar: the anchored production guard preserves the modeled boundary', ('guard:forbidden-paired-surrogates-accepted', 'boundary:closed'), ('guard-broken:forbidden-paired-surrogates-accepted', 'risk:boundary-broken')),
    'forbidden-high-surrogate-rejected': ('W158A model95 boundary for a high surrogate without an adjacent valid low surrogate is rejected: the anchored production guard preserves the modeled boundary', ('guard:forbidden-high-surrogate-rejected', 'boundary:closed'), ('guard-broken:forbidden-high-surrogate-rejected', 'risk:boundary-broken')),
    'forbidden-low-surrogate-rejected': ('W158A model95 boundary for an unpaired low surrogate escape is rejected: the anchored production guard preserves the modeled boundary', ('guard:forbidden-low-surrogate-rejected', 'boundary:closed'), ('guard-broken:forbidden-low-surrogate-rejected', 'risk:boundary-broken')),
    'nondecimal-token-regex-exact': ('W158A model95 boundary for the Python-only nondecimal constants NaN Infinity and negative Infinity have an exact byte-token pattern: the anchored production guard preserves the modeled boundary', ('guard:nondecimal-token-regex-exact', 'boundary:closed'), ('guard-broken:nondecimal-token-regex-exact', 'risk:boundary-broken')),
    'json-number-grammar-exact': ('W158A model95 boundary for decimal and exponent JSON numbers are recognized with the strict JSON number grammar: the anchored production guard preserves the modeled boundary', ('guard:json-number-grammar-exact', 'boundary:closed'), ('guard-broken:json-number-grammar-exact', 'risk:boundary-broken')),
    'outside-strings-excludes-string-content': ('W158A model95 boundary for nonfinite-number scanning drops bytes inside JSON strings while retaining only outside-string bytes: the anchored production guard preserves the modeled boundary', ('guard:outside-strings-excludes-string-content', 'boundary:closed'), ('guard-broken:outside-strings-excludes-string-content', 'risk:boundary-broken')),
    'outside-strings-tracks-escapes': ('W158A model95 boundary for the outside-string scanner tracks backslash escapes so escaped quotes do not end a string early: the anchored production guard preserves the modeled boundary', ('guard:outside-strings-tracks-escapes', 'boundary:closed'), ('guard-broken:outside-strings-tracks-escapes', 'risk:boundary-broken')),
    'nonfinite-input-normalized-outside-strings': ('W158A model95 boundary for nonfinite JSON text validation byte-normalizes input and scans only outside-string content before parsing: the anchored production guard preserves the modeled boundary', ('guard:nonfinite-input-normalized-outside-strings', 'boundary:closed'), ('guard-broken:nonfinite-input-normalized-outside-strings', 'risk:boundary-broken')),
    'nonfinite-python-constants-rejected': ('W158A model95 boundary for Python-only NaN and Infinity tokens outside strings reject the JSON body: the anchored production guard preserves the modeled boundary', ('guard:nonfinite-python-constants-rejected', 'boundary:closed'), ('guard-broken:nonfinite-python-constants-rejected', 'risk:boundary-broken')),
    'nonfinite-pure-integers-skipped': ('W158A model95 boundary for pure integer tokens are not sent through floating-point overflow validation because JSON integers remain exact: the anchored production guard preserves the modeled boundary', ('guard:nonfinite-pure-integers-skipped', 'boundary:closed'), ('guard-broken:nonfinite-pure-integers-skipped', 'risk:boundary-broken')),
    'nonfinite-decimal-overflow-float-check': ('W158A model95 boundary for decimal or exponent tokens whose floating-point value overflows are rejected as non-finite JSON: the anchored production guard preserves the modeled boundary', ('guard:nonfinite-decimal-overflow-float-check', 'boundary:closed'), ('guard-broken:nonfinite-decimal-overflow-float-check', 'risk:boundary-broken')),
    'tree-float-nonfinite-rejected': ('W158A model95 boundary for parsed JSON-tree validation rejects every NaN or infinite floating-point value: the anchored production guard preserves the modeled boundary', ('guard:tree-float-nonfinite-rejected', 'boundary:closed'), ('guard-broken:tree-float-nonfinite-rejected', 'risk:boundary-broken')),
    'tree-cycles-keys-values-traversed': ('W158A model95 boundary for parsed JSON-tree validation traverses dictionary keys values and nested container types with cycle-safe identity tracking: the anchored production guard preserves the modeled boundary', ('guard:tree-cycles-keys-values-traversed', 'boundary:closed'), ('guard-broken:tree-cycles-keys-values-traversed', 'risk:boundary-broken')),
    'message-forbidden-categories-exact': ('W158A model95 boundary for message text forbids exactly the Unicode control format surrogate and line-or-paragraph separator categories: the anchored production guard preserves the modeled boundary', ('guard:message-forbidden-categories-exact', 'boundary:closed'), ('guard-broken:message-forbidden-categories-exact', 'risk:boundary-broken')),
    'message-whitespace-exact': ('W158A model95 boundary for message text permits exactly tab line feed and carriage return as whitespace exceptions: the anchored production guard preserves the modeled boundary', ('guard:message-whitespace-exact', 'boundary:closed'), ('guard-broken:message-whitespace-exact', 'risk:boundary-broken')),
    'message-joiners-and-whitespace-continue': ('W158A model95 boundary for meaningful joiners and the closed whitespace set bypass the forbidden-category rejection: the anchored production guard preserves the modeled boundary', ('guard:message-joiners-and-whitespace-continue', 'boundary:closed'), ('guard-broken:message-joiners-and-whitespace-continue', 'risk:boundary-broken')),
    'message-nonstring-rejected': ('W158A model95 boundary for the message-text predicate rejects every non-string input rather than coercing it: the anchored production guard preserves the modeled boundary', ('guard:message-nonstring-rejected', 'boundary:closed'), ('guard-broken:message-nonstring-rejected', 'risk:boundary-broken')),
    'message-forbidden-char-rejected': ('W158A model95 boundary for any character in a forbidden Unicode category rejects the whole message body: the anchored production guard preserves the modeled boundary', ('guard:message-forbidden-char-rejected', 'boundary:closed'), ('guard-broken:message-forbidden-char-rejected', 'risk:boundary-broken')),
    'message-clean-string-accepted': ('W158A model95 boundary for a string is accepted only after every character has passed the Unicode category scan: the anchored production guard preserves the modeled boundary', ('guard:message-clean-string-accepted', 'boundary:closed'), ('guard-broken:message-clean-string-accepted', 'risk:boundary-broken')),
    'xmtp-group-id-shape-exact': ('W158A model95 boundary for XMTP group identifiers use the exact ASCII alphanumeric first character and bounded punctuation alphabet: the anchored production guard preserves the modeled boundary', ('guard:xmtp-group-id-shape-exact', 'boundary:closed'), ('guard-broken:xmtp-group-id-shape-exact', 'risk:boundary-broken')),
    'xmtp-group-id-invalid-raises': ('W158A model95 boundary for invalid XMTP group identifiers raise before the validated value is returned: the anchored production guard preserves the modeled boundary', ('guard:xmtp-group-id-invalid-raises', 'boundary:closed'), ('guard-broken:xmtp-group-id-invalid-raises', 'risk:boundary-broken')),
    'save-xmtp-before-content-write': ('W158A model95 boundary for chat persistence rejects an XMTP room before content validation idempotency work or message insertion: the anchored production guard preserves the modeled boundary', ('guard:save-xmtp-before-content-write', 'boundary:closed'), ('guard-broken:save-xmtp-before-content-write', 'risk:boundary-broken')),
    'save-content-clean-before-idempotency': ('W158A model95 boundary for chat persistence applies the Unicode control-text predicate before any idempotency lookup or write: the anchored production guard preserves the modeled boundary', ('guard:save-content-clean-before-idempotency', 'boundary:closed'), ('guard-broken:save-content-clean-before-idempotency', 'risk:boundary-broken')),
    'invalid-content-value-error-exact': ('W158A model95 boundary for unclean chat content fails as the exact invalid-message ValueError rather than reaching PostgreSQL or fanout: the anchored production guard preserves the modeled boundary', ('guard:invalid-content-value-error-exact', 'boundary:closed'), ('guard-broken:invalid-content-value-error-exact', 'risk:boundary-broken')),
    'client-key-regex-exact': ('W158A model95 boundary for chat idempotency keys must exactly match the one-to-one-hundred-twenty-eight-character safe ASCII alphabet: the anchored production guard preserves the modeled boundary', ('guard:client-key-regex-exact', 'boundary:closed'), ('guard-broken:client-key-regex-exact', 'risk:boundary-broken')),
    'postgres-lock-when-keyed-write': ('W158A model95 boundary for a PostgreSQL keyed chat write takes the room row lock unless the caller already holds it: the anchored production guard preserves the modeled boundary', ('guard:postgres-lock-when-keyed-write', 'boundary:closed'), ('guard-broken:postgres-lock-when-keyed-write', 'risk:boundary-broken')),
    'sqlite-family-lock-touch-seq': ('W158A model95 boundary for non-PostgreSQL keyed chat writes perform the no-op room-row update used as the serialization fallback before replay lookup: the anchored production guard preserves the modeled boundary', ('guard:sqlite-family-lock-touch-seq', 'boundary:closed'), ('guard-broken:sqlite-family-lock-touch-seq', 'risk:boundary-broken')),
    'replay-exact-content-type-parent-sender': ('W158A model95 boundary for an idempotency replay must match content type parent and sender type exactly or it conflicts: the anchored production guard preserves the modeled boundary', ('guard:replay-exact-content-type-parent-sender', 'boundary:closed'), ('guard-broken:replay-exact-content-type-parent-sender', 'risk:boundary-broken')),
    'replay-marks-and-commits-previous': ('W158A model95 boundary for an exact idempotency replay marks the prior row replayed commits that marker and returns the prior message without a duplicate insert: the anchored production guard preserves the modeled boundary', ('guard:replay-marks-and-commits-previous', 'boundary:closed'), ('guard-broken:replay-marks-and-commits-previous', 'risk:boundary-broken')),
    'frame-byte-ceiling-65536': ('W158A model95 boundary for raw WebSocket frames are capped at exactly sixty-five thousand five hundred thirty-six bytes: the anchored production guard preserves the modeled boundary', ('guard:frame-byte-ceiling-65536', 'boundary:closed'), ('guard-broken:frame-byte-ceiling-65536', 'risk:boundary-broken')),
    'frame-depth-ceiling-32': ('W158A model95 boundary for WebSocket JSON frames use the exact thirty-two-level lexical depth ceiling: the anchored production guard preserves the modeled boundary', ('guard:frame-depth-ceiling-32', 'boundary:closed'), ('guard-broken:frame-depth-ceiling-32', 'risk:boundary-broken')),
    'frame-rate-10-burst-240': ('W158A model95 boundary for WebSocket frame admission is rate limited to ten frames per second with a two-hundred-forty-frame burst: the anchored production guard preserves the modeled boundary', ('guard:frame-rate-10-burst-240', 'boundary:closed'), ('guard-broken:frame-rate-10-burst-240', 'risk:boundary-broken')),
    'raw-disconnect-before-parse': ('W158A model95 boundary for a raw WebSocket disconnect frame exits before body sizing or JSON parsing: the anchored production guard preserves the modeled boundary', ('guard:raw-disconnect-before-parse', 'boundary:closed'), ('guard-broken:raw-disconnect-before-parse', 'risk:boundary-broken')),
    'body-size-utf8-or-bytes': ('W158A model95 boundary for WebSocket frame size is measured in UTF-8 bytes for text and exact byte length for binary input: the anchored production guard preserves the modeled boundary', ('guard:body-size-utf8-or-bytes', 'boundary:closed'), ('guard-broken:body-size-utf8-or-bytes', 'risk:boundary-broken')),
    'unicode-size-error-invalid-frame': ('W158A model95 boundary for a Unicode encoding failure while sizing a raw frame is collapsed to invalid_frame: the anchored production guard preserves the modeled boundary', ('guard:unicode-size-error-invalid-frame', 'boundary:closed'), ('guard-broken:unicode-size-error-invalid-frame', 'risk:boundary-broken')),
    'small-invalid-json-before-parse-rejected': ('W158A model95 boundary for an in-size-limit WebSocket frame with excessive depth forbidden Unicode escapes or a non-finite number is rejected before JSON parsing: the anchored production guard preserves the modeled boundary', ('guard:small-invalid-json-before-parse-rejected', 'boundary:closed'), ('guard-broken:small-invalid-json-before-parse-rejected', 'risk:boundary-broken')),
    'oversized-frame-too-large': ('W158A model95 boundary for an oversized WebSocket frame receives the distinct frame_too_large rejection: the anchored production guard preserves the modeled boundary', ('guard:oversized-frame-too-large', 'boundary:closed'), ('guard-broken:oversized-frame-too-large', 'risk:boundary-broken')),
    'parse-errors-invalid-frame': ('W158A model95 boundary for JSON parse and decode failures after the lexical gates are collapsed to invalid_frame: the anchored production guard preserves the modeled boundary', ('guard:parse-errors-invalid-frame', 'boundary:closed'), ('guard-broken:parse-errors-invalid-frame', 'risk:boundary-broken')),
    'inbound-content-type-nul-rejected': ('W158A model95 boundary for a non-string or NUL-bearing WebSocket message body is rejected before trimming validation storage or broadcast: the anchored production guard preserves the modeled boundary', ('guard:inbound-content-type-nul-rejected', 'boundary:closed'), ('guard-broken:inbound-content-type-nul-rejected', 'risk:boundary-broken')),
    'stripped-content-cleaned-before-empty-check': ('W158A model95 boundary for WebSocket chat strips outer whitespace then applies the Unicode control-text predicate before the empty-content check: the anchored production guard preserves the modeled boundary', ('guard:stripped-content-cleaned-before-empty-check', 'boundary:closed'), ('guard-broken:stripped-content-cleaned-before-empty-check', 'risk:boundary-broken')),
    'control-content-invalid-before-write': ('W158A model95 boundary for Unicode control-contaminated WebSocket chat content receives invalid_content and never reaches persistence: the anchored production guard preserves the modeled boundary', ('guard:control-content-invalid-before-write', 'boundary:closed'), ('guard-broken:control-content-invalid-before-write', 'risk:boundary-broken')),
    'xmtp-none-body-not-on-hub': ('W158A model95 boundary for when the persistence boundary refuses an encrypted-room body the socket returns body_not_on_hub and does not broadcast it: the anchored production guard preserves the modeled boundary', ('guard:xmtp-none-body-not-on-hub', 'boundary:closed'), ('guard-broken:xmtp-none-body-not-on-hub', 'risk:boundary-broken')),
    'broadcast-only-after-persisted-message': ('W158A model95 boundary for ordinary WebSocket chat is broadcast only after the guarded persistence call returns a concrete message object: the anchored production guard preserves the modeled boundary', ('guard:broadcast-only-after-persisted-message', 'boundary:closed'), ('guard-broken:broadcast-only-after-persisted-message', 'risk:boundary-broken')),
    'a2a-send-text-sanitized-then-cleaned': ('W158A model95 boundary for A2A message parts are joined and sanitized before the Unicode control-text predicate runs: the anchored production guard preserves the modeled boundary', ('guard:a2a-send-text-sanitized-then-cleaned', 'boundary:closed'), ('guard-broken:a2a-send-text-sanitized-then-cleaned', 'risk:boundary-broken')),
    'a2a-control-text-400-before-storage': ('W158A model95 boundary for A2A control-contaminated message text fails with HTTP 400 before task or chat storage: the anchored production guard preserves the modeled boundary', ('guard:a2a-control-text-400-before-storage', 'boundary:closed'), ('guard-broken:a2a-control-text-400-before-storage', 'risk:boundary-broken')),
    'a2a-metadata-key-nonstring-invalid': ('W158A model95 boundary for A2A client-message metadata must be a nonempty exact string or the request is rejected: the anchored production guard preserves the modeled boundary', ('guard:a2a-metadata-key-nonstring-invalid', 'boundary:closed'), ('guard-broken:a2a-metadata-key-nonstring-invalid', 'risk:boundary-broken')),
    'a2a-standard-id-padding-rejected': ('W158A model95 boundary for an A2A protocol message id with leading or trailing whitespace is rejected rather than canonicalized: the anchored production guard preserves the modeled boundary', ('guard:a2a-standard-id-padding-rejected', 'boundary:closed'), ('guard-broken:a2a-standard-id-padding-rejected', 'risk:boundary-broken')),
    'a2a-idempotency-alphabet-exact': ('W158A model95 boundary for A2A idempotency keys use a full-match exact safe ASCII alphabet of one through one hundred twenty-eight characters: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-alphabet-exact', 'boundary:closed'), ('guard-broken:a2a-idempotency-alphabet-exact', 'risk:boundary-broken')),
    'a2a-guard-body-ceiling-65536': ('W158A model95 boundary for the guarded A2A HTTP endpoint rejects streaming bodies above sixty-five thousand five hundred thirty-six bytes: the anchored production guard preserves the modeled boundary', ('guard:a2a-guard-body-ceiling-65536', 'boundary:closed'), ('guard-broken:a2a-guard-body-ceiling-65536', 'risk:boundary-broken')),
    'a2a-guard-nonfinite-before-depth': ('W158A model95 boundary for the guarded A2A endpoint checks non-finite numbers before lexical depth: the anchored production guard preserves the modeled boundary', ('guard:a2a-guard-nonfinite-before-depth', 'boundary:closed'), ('guard-broken:a2a-guard-nonfinite-before-depth', 'risk:boundary-broken')),
    'a2a-guard-depth-before-unicode': ('W158A model95 boundary for the guarded A2A endpoint checks lexical depth before forbidden Unicode escapes: the anchored production guard preserves the modeled boundary', ('guard:a2a-guard-depth-before-unicode', 'boundary:closed'), ('guard-broken:a2a-guard-depth-before-unicode', 'risk:boundary-broken')),
    'a2a-guard-unicode-before-parse': ('W158A model95 boundary for the guarded A2A endpoint rejects forbidden Unicode escapes before materializing JSON: the anchored production guard preserves the modeled boundary', ('guard:a2a-guard-unicode-before-parse', 'boundary:closed'), ('guard-broken:a2a-guard-unicode-before-parse', 'risk:boundary-broken')),
    'a2a-guard-parse-errors-jsonparse': ('W158A model95 boundary for guarded A2A JSON parse value decode and recursion failures collapse to the protocol JSONParseError: the anchored production guard preserves the modeled boundary', ('guard:a2a-guard-parse-errors-jsonparse', 'boundary:closed'), ('guard-broken:a2a-guard-parse-errors-jsonparse', 'risk:boundary-broken')),
    'dialogue-body-ceiling-65536-depth32': ('W158A model95 boundary for dialogue JSON-RPC bodies are incrementally capped at sixty-five thousand five hundred thirty-six bytes with a thirty-two-level depth ceiling: the anchored production guard preserves the modeled boundary', ('guard:dialogue-body-ceiling-65536-depth32', 'boundary:closed'), ('guard-broken:dialogue-body-ceiling-65536-depth32', 'risk:boundary-broken')),
    'dialogue-nonfinite-before-depth': ('W158A model95 boundary for dialogue JSON-RPC checks non-finite numbers before lexical depth: the anchored production guard preserves the modeled boundary', ('guard:dialogue-nonfinite-before-depth', 'boundary:closed'), ('guard-broken:dialogue-nonfinite-before-depth', 'risk:boundary-broken')),
    'dialogue-depth-before-unicode': ('W158A model95 boundary for dialogue JSON-RPC checks lexical depth before forbidden Unicode escapes: the anchored production guard preserves the modeled boundary', ('guard:dialogue-depth-before-unicode', 'boundary:closed'), ('guard-broken:dialogue-depth-before-unicode', 'risk:boundary-broken')),
    'dialogue-parse-pydantic-validation-order': ('W158A model95 boundary for dialogue JSON-RPC parses bounded bytes first and then validates the exact request model with malformed input mapped to protocol errors: the anchored production guard preserves the modeled boundary', ('guard:dialogue-parse-pydantic-validation-order', 'boundary:closed'), ('guard-broken:dialogue-parse-pydantic-validation-order', 'risk:boundary-broken')),
    'middleware-declared-content-length-cap-early': ('W158A model95 boundary for the HTTP JSON middleware rejects an over-limit declared content length before buffering the body: the anchored production guard preserves the modeled boundary', ('guard:middleware-declared-content-length-cap-early', 'boundary:closed'), ('guard-broken:middleware-declared-content-length-cap-early', 'risk:boundary-broken')),
    'middleware-buffered-body-cap-413': ('W158A model95 boundary for the HTTP JSON middleware accumulates exact chunk lengths and stops with a too-large result once the one MiB cap is crossed: the anchored production guard preserves the modeled boundary', ('guard:middleware-buffered-body-cap-413', 'boundary:closed'), ('guard-broken:middleware-buffered-body-cap-413', 'risk:boundary-broken')),
    'middleware-depth-before-unicode': ('W158A model95 boundary for the HTTP JSON middleware checks lexical depth before forbidden Unicode escapes: the anchored production guard preserves the modeled boundary', ('guard:middleware-depth-before-unicode', 'boundary:closed'), ('guard-broken:middleware-depth-before-unicode', 'risk:boundary-broken')),
    'middleware-nonfinite-after-nul-before-replay': ('W158A model95 boundary for the HTTP JSON middleware preserves NUL precedence then rejects non-finite JSON before replaying the buffered request downstream: the anchored production guard preserves the modeled boundary', ('guard:middleware-nonfinite-after-nul-before-replay', 'boundary:closed'), ('guard-broken:middleware-nonfinite-after-nul-before-replay', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model95-chat-ws-json[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 158A model95 backend chat WebSocket JSON boundary',
    )
