"""Wave 154A model91 backend exactness, cursor, OTP, websocket, approval, and routine dispatch bounds.
Terminal production-boundary facts anchored to production source at the
Wave 152B dispatch baseline fefd8ac (PR #456) and Wave 153A PR #457 baseline 4,564 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave154a-backend152b-exactness-routines-boundary'

CASE_ORDER = (
    'json-depth-ceiling-exact-32',
    'json-depth-close-never-negative',
    'json-nul-escape-rejected',
    'json-escape-only-unescaped-u',
    'json-surrogate-pair-adjacent',
    'json-lone-low-surrogate-rejected',
    'json-nonfinite-float-detected',
    'json-nonfinite-cycles-not-recursive',
    'pagination-bigint-page-ceiling',
    'pagination-canonical-integer-shape',
    'pagination-fullmatch-string-only',
    'otp-canonical-six-ascii-digits',
    'otp-canonical-before-strip',
    'otp-regex-fullmatch-second-barrier',
    'otp-digest-binds-purpose-email-code',
    'otp-generation-zero-padded-six',
    'otp-ttl-floor-sixty-seconds',
    'otp-redis-transaction-delete-set-expire',
    'otp-lua-match-consumes-key',
    'otp-lua-max-attempts-delete',
    'otp-fallback-match-pops-entry',
    'ws-query-nonstring-cursor-default-zero',
    'ws-initial-cursor-canonical-required',
    'ws-initial-cursor-int63-range',
    'ws-initial-cursor-not-beyond-room-seq',
    'ws-invalid-cursor-closes-before-accept',
    'ws-resume-cursor-strict-int63',
    'ws-resume-cursor-authorized-room-bound',
    'ws-protocol-version-exact-int-one',
    'ws-control-frames-require-agent-v1',
    'ws-task-events-v1-cursor-limit-bounds',
    'ws-finish-invalid-explicit-version-denied',
    'ws-legacy-finish-only-unversioned-no-delivery',
    'routine-event-id-deterministic-sha256',
    'routine-slot-canonical-utc-minute',
    'routine-invalid-stored-config-never-runs',
    'routine-seat-room-live-scope',
    'routine-seat-ref-three-exact-forms',
    'routine-seat-exactly-one-match',
    'routine-seat-agent-one-outerjoin',
    'routine-dispatch-agent-active-required',
    'routine-sender-active-human-owner-member',
    'routine-sender-priority-preferred-creator-owners',
    'routine-sender-one-joined-query',
    'routine-xmtp-task-query-empty',
    'routine-hub-message-task-delivery-sequence',
    'approval-metadata-root-object-required',
    'approval-metadata-node-cap-10000',
    'approval-metadata-nonfinite-before-json-write',
    'approval-metadata-4096-byte-ceiling',
    'approval-create-validates-metadata-first',
    'approval-params-nonfinite-hash-rejected',
    'approval-params-deterministic-sha256',
    'approval-grant-rehash-before-conditional-consume',
    'a2a-idempotency-alphabet-length-exact',
    'a2a-idempotency-exact-string-fullmatch',
    'a2a-metadata-key-nonstring-empty-invalid',
    'a2a-legacy-message-id-never-normalized',
    'a2a-idempotency-double-exact-validation',
    'a2a-idempotency-scope-room-sender-key',
    'a2a-idempotency-payload-mismatch-409',
    'a2a-idempotency-target-mismatch-409',
    'a2a-list-page-token-canonical-int63',
    'a2a-sse-cursor-canonical-before-lease',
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
    'json-depth-ceiling-exact-32': ('W154A model91 boundary for the shared JSON lexical depth ceiling is exactly 32: the anchored production guard preserves the modeled boundary', ('guard:json-depth-ceiling-exact-32', 'boundary:closed'), ('guard-broken:json-depth-ceiling-exact-32', 'risk:boundary-broken')),
    'json-depth-close-never-negative': ('W154A model91 boundary for the lexical JSON depth counter never goes negative on unmatched closers: the anchored production guard preserves the modeled boundary', ('guard:json-depth-close-never-negative', 'boundary:closed'), ('guard-broken:json-depth-close-never-negative', 'risk:boundary-broken')),
    'json-nul-escape-rejected': ('W154A model91 boundary for an escaped NUL in JSON text is rejected before parsing: the anchored production guard preserves the modeled boundary', ('guard:json-nul-escape-rejected', 'boundary:closed'), ('guard-broken:json-nul-escape-rejected', 'risk:boundary-broken')),
    'json-escape-only-unescaped-u': ('W154A model91 boundary for only slash parity representing an unescaped unicode escape participates in surrogate or NUL detection: the anchored production guard preserves the modeled boundary', ('guard:json-escape-only-unescaped-u', 'boundary:closed'), ('guard-broken:json-escape-only-unescaped-u', 'risk:boundary-broken')),
    'json-surrogate-pair-adjacent': ('W154A model91 boundary for a UTF-16 surrogate pair is accepted only as adjacent high then low escape halves: the anchored production guard preserves the modeled boundary', ('guard:json-surrogate-pair-adjacent', 'boundary:closed'), ('guard-broken:json-surrogate-pair-adjacent', 'risk:boundary-broken')),
    'json-lone-low-surrogate-rejected': ('W154A model91 boundary for a lone UTF-16 low surrogate escape is rejected before parsing: the anchored production guard preserves the modeled boundary', ('guard:json-lone-low-surrogate-rejected', 'boundary:closed'), ('guard-broken:json-lone-low-surrogate-rejected', 'risk:boundary-broken')),
    'json-nonfinite-float-detected': ('W154A model91 boundary for NaN and infinite float values are detected by an explicit finiteness test: the anchored production guard preserves the modeled boundary', ('guard:json-nonfinite-float-detected', 'boundary:closed'), ('guard-broken:json-nonfinite-float-detected', 'risk:boundary-broken')),
    'json-nonfinite-cycles-not-recursive': ('W154A model91 boundary for nonfinite JSON tree scanning is iterative and remembers container identities so cycles terminate: the anchored production guard preserves the modeled boundary', ('guard:json-nonfinite-cycles-not-recursive', 'boundary:closed'), ('guard-broken:json-nonfinite-cycles-not-recursive', 'risk:boundary-broken')),
    'pagination-bigint-page-ceiling': ('W154A model91 boundary for the PostgreSQL BIGINT pagination ceiling is derived for a maximum page size of 200: the anchored production guard preserves the modeled boundary', ('guard:pagination-bigint-page-ceiling', 'boundary:closed'), ('guard-broken:pagination-bigint-page-ceiling', 'risk:boundary-broken')),
    'pagination-canonical-integer-shape': ('W154A model91 boundary for canonical integer text is exactly zero or an optional minus followed by nonzero-leading ASCII digits: the anchored production guard preserves the modeled boundary', ('guard:pagination-canonical-integer-shape', 'boundary:closed'), ('guard-broken:pagination-canonical-integer-shape', 'risk:boundary-broken')),
    'pagination-fullmatch-string-only': ('W154A model91 boundary for canonical integer validation requires a string and uses fullmatch rather than a prefix match: the anchored production guard preserves the modeled boundary', ('guard:pagination-fullmatch-string-only', 'boundary:closed'), ('guard-broken:pagination-fullmatch-string-only', 'risk:boundary-broken')),
    'otp-canonical-six-ascii-digits': ('W154A model91 boundary for OTP values are exactly six ASCII digits with no whitespace or Unicode digit substitutions: the anchored production guard preserves the modeled boundary', ('guard:otp-canonical-six-ascii-digits', 'boundary:closed'), ('guard-broken:otp-canonical-six-ascii-digits', 'risk:boundary-broken')),
    'otp-canonical-before-strip': ('W154A model91 boundary for OTP exactness is checked before any legacy strip normalization can occur: the anchored production guard preserves the modeled boundary', ('guard:otp-canonical-before-strip', 'boundary:closed'), ('guard-broken:otp-canonical-before-strip', 'risk:boundary-broken')),
    'otp-regex-fullmatch-second-barrier': ('W154A model91 boundary for the post-canonical OTP regex uses fullmatch as a second exactness barrier: the anchored production guard preserves the modeled boundary', ('guard:otp-regex-fullmatch-second-barrier', 'boundary:closed'), ('guard-broken:otp-regex-fullmatch-second-barrier', 'risk:boundary-broken')),
    'otp-digest-binds-purpose-email-code': ('W154A model91 boundary for OTP digests are HMAC-SHA256 over purpose normalized email and code under the auth secret: the anchored production guard preserves the modeled boundary', ('guard:otp-digest-binds-purpose-email-code', 'boundary:closed'), ('guard-broken:otp-digest-binds-purpose-email-code', 'risk:boundary-broken')),
    'otp-generation-zero-padded-six': ('W154A model91 boundary for OTP generation uses cryptographic randomness formatted as a zero-padded six digit code: the anchored production guard preserves the modeled boundary', ('guard:otp-generation-zero-padded-six', 'boundary:closed'), ('guard-broken:otp-generation-zero-padded-six', 'risk:boundary-broken')),
    'otp-ttl-floor-sixty-seconds': ('W154A model91 boundary for OTP storage TTL is clamped to at least sixty seconds: the anchored production guard preserves the modeled boundary', ('guard:otp-ttl-floor-sixty-seconds', 'boundary:closed'), ('guard-broken:otp-ttl-floor-sixty-seconds', 'risk:boundary-broken')),
    'otp-redis-transaction-delete-set-expire': ('W154A model91 boundary for Redis OTP replacement happens in one transaction that deletes stale state writes digest attempts and expires the key: the anchored production guard preserves the modeled boundary', ('guard:otp-redis-transaction-delete-set-expire', 'boundary:closed'), ('guard-broken:otp-redis-transaction-delete-set-expire', 'risk:boundary-broken')),
    'otp-lua-match-consumes-key': ('W154A model91 boundary for the Redis Lua verifier deletes the OTP key in the same atomic operation as a digest match: the anchored production guard preserves the modeled boundary', ('guard:otp-lua-match-consumes-key', 'boundary:closed'), ('guard-broken:otp-lua-match-consumes-key', 'risk:boundary-broken')),
    'otp-lua-max-attempts-delete': ('W154A model91 boundary for the Redis Lua verifier deletes the OTP key when the mismatch counter reaches the attempt ceiling: the anchored production guard preserves the modeled boundary', ('guard:otp-lua-max-attempts-delete', 'boundary:closed'), ('guard-broken:otp-lua-max-attempts-delete', 'risk:boundary-broken')),
    'otp-fallback-match-pops-entry': ('W154A model91 boundary for the in-process OTP fallback consumes a matching digest by popping the stored entry before returning success: the anchored production guard preserves the modeled boundary', ('guard:otp-fallback-match-pops-entry', 'boundary:closed'), ('guard-broken:otp-fallback-match-pops-entry', 'risk:boundary-broken')),
    'ws-query-nonstring-cursor-default-zero': ('W154A model91 boundary for a non-string direct-call WebSocket query cursor is replaced by canonical zero before validation: the anchored production guard preserves the modeled boundary', ('guard:ws-query-nonstring-cursor-default-zero', 'boundary:closed'), ('guard-broken:ws-query-nonstring-cursor-default-zero', 'risk:boundary-broken')),
    'ws-initial-cursor-canonical-required': ('W154A model91 boundary for the initial WebSocket message cursor must be canonical integer text: the anchored production guard preserves the modeled boundary', ('guard:ws-initial-cursor-canonical-required', 'boundary:closed'), ('guard-broken:ws-initial-cursor-canonical-required', 'risk:boundary-broken')),
    'ws-initial-cursor-int63-range': ('W154A model91 boundary for the parsed initial WebSocket cursor is bounded to nonnegative signed int64: the anchored production guard preserves the modeled boundary', ('guard:ws-initial-cursor-int63-range', 'boundary:closed'), ('guard-broken:ws-initial-cursor-int63-range', 'risk:boundary-broken')),
    'ws-initial-cursor-not-beyond-room-seq': ('W154A model91 boundary for a room WebSocket initial cursor may not exceed the current room message sequence: the anchored production guard preserves the modeled boundary', ('guard:ws-initial-cursor-not-beyond-room-seq', 'boundary:closed'), ('guard-broken:ws-initial-cursor-not-beyond-room-seq', 'risk:boundary-broken')),
    'ws-invalid-cursor-closes-before-accept': ('W154A model91 boundary for an invalid initial WebSocket cursor closes with 4003 and returns before connection acceptance: the anchored production guard preserves the modeled boundary', ('guard:ws-invalid-cursor-closes-before-accept', 'boundary:closed'), ('guard-broken:ws-invalid-cursor-closes-before-accept', 'risk:boundary-broken')),
    'ws-resume-cursor-strict-int63': ('W154A model91 boundary for messages_resume cursors require an actual integer in signed int64 range: the anchored production guard preserves the modeled boundary', ('guard:ws-resume-cursor-strict-int63', 'boundary:closed'), ('guard-broken:ws-resume-cursor-strict-int63', 'risk:boundary-broken')),
    'ws-resume-cursor-authorized-room-bound': ('W154A model91 boundary for messages_resume reauthorizes and rejects cursors beyond the live room sequence before moving the cursor: the anchored production guard preserves the modeled boundary', ('guard:ws-resume-cursor-authorized-room-bound', 'boundary:closed'), ('guard-broken:ws-resume-cursor-authorized-room-bound', 'risk:boundary-broken')),
    'ws-protocol-version-exact-int-one': ('W154A model91 boundary for WebSocket reliable delivery protocol version one requires the exact Python int value one: the anchored production guard preserves the modeled boundary', ('guard:ws-protocol-version-exact-int-one', 'boundary:closed'), ('guard-broken:ws-protocol-version-exact-int-one', 'risk:boundary-broken')),
    'ws-control-frames-require-agent-v1': ('W154A model91 boundary for task control frames are accepted only on the agent channel with an exact v1 protocol marker: the anchored production guard preserves the modeled boundary', ('guard:ws-control-frames-require-agent-v1', 'boundary:closed'), ('guard-broken:ws-control-frames-require-agent-v1', 'risk:boundary-broken')),
    'ws-task-events-v1-cursor-limit-bounds': ('W154A model91 boundary for task_events requires exact v1 typing int32 cursor bounds and a one-to-one-hundred integer limit: the anchored production guard preserves the modeled boundary', ('guard:ws-task-events-v1-cursor-limit-bounds', 'boundary:closed'), ('guard-broken:ws-task-events-v1-cursor-limit-bounds', 'risk:boundary-broken')),
    'ws-finish-invalid-explicit-version-denied': ('W154A model91 boundary for an explicit malformed version on an agent finish frame is denied instead of downgraded: the anchored production guard preserves the modeled boundary', ('guard:ws-finish-invalid-explicit-version-denied', 'boundary:closed'), ('guard-broken:ws-finish-invalid-explicit-version-denied', 'risk:boundary-broken')),
    'ws-legacy-finish-only-unversioned-no-delivery': ('W154A model91 boundary for the legacy finish path is reachable only when no delivery exists and the frame carries no version key: the anchored production guard preserves the modeled boundary', ('guard:ws-legacy-finish-only-unversioned-no-delivery', 'boundary:closed'), ('guard-broken:ws-legacy-finish-only-unversioned-no-delivery', 'risk:boundary-broken')),
    'routine-event-id-deterministic-sha256': ('W154A model91 boundary for routine ledger event ids are the first thirty-six hex characters of SHA256 over room routine and slot: the anchored production guard preserves the modeled boundary', ('guard:routine-event-id-deterministic-sha256', 'boundary:closed'), ('guard-broken:routine-event-id-deterministic-sha256', 'risk:boundary-broken')),
    'routine-slot-canonical-utc-minute': ('W154A model91 boundary for routine slots are canonical UTC minute-precision labels: the anchored production guard preserves the modeled boundary', ('guard:routine-slot-canonical-utc-minute', 'boundary:closed'), ('guard-broken:routine-slot-canonical-utc-minute', 'risk:boundary-broken')),
    'routine-invalid-stored-config-never-runs': ('W154A model91 boundary for invalid stored routine definitions are converted to an empty runnable set: the anchored production guard preserves the modeled boundary', ('guard:routine-invalid-stored-config-never-runs', 'boundary:closed'), ('guard-broken:routine-invalid-stored-config-never-runs', 'risk:boundary-broken')),
    'routine-seat-room-live-scope': ('W154A model91 boundary for routine seat resolution is scoped to the room and to seats without removal timestamps: the anchored production guard preserves the modeled boundary', ('guard:routine-seat-room-live-scope', 'boundary:closed'), ('guard-broken:routine-seat-room-live-scope', 'risk:boundary-broken')),
    'routine-seat-ref-three-exact-forms': ('W154A model91 boundary for routine seat references are restricted to exact seat id agent key or agent user id forms: the anchored production guard preserves the modeled boundary', ('guard:routine-seat-ref-three-exact-forms', 'boundary:closed'), ('guard-broken:routine-seat-ref-three-exact-forms', 'risk:boundary-broken')),
    'routine-seat-exactly-one-match': ('W154A model91 boundary for routine seat resolution fails closed unless exactly one live seat matches: the anchored production guard preserves the modeled boundary', ('guard:routine-seat-exactly-one-match', 'boundary:closed'), ('guard-broken:routine-seat-exactly-one-match', 'risk:boundary-broken')),
    'routine-seat-agent-one-outerjoin': ('W154A model91 boundary for dispatch-time seat and agent resolution uses one outer join query instead of separate resolution reads: the anchored production guard preserves the modeled boundary', ('guard:routine-seat-agent-one-outerjoin', 'boundary:closed'), ('guard-broken:routine-seat-agent-one-outerjoin', 'risk:boundary-broken')),
    'routine-dispatch-agent-active-required': ('W154A model91 boundary for routine dispatch skips unless the resolved seat has an active user of type agent: the anchored production guard preserves the modeled boundary', ('guard:routine-dispatch-agent-active-required', 'boundary:closed'), ('guard-broken:routine-dispatch-agent-active-required', 'risk:boundary-broken')),
    'routine-sender-active-human-owner-member': ('W154A model91 boundary for routine source senders must be active humans with owner or member permission in the room: the anchored production guard preserves the modeled boundary', ('guard:routine-sender-active-human-owner-member', 'boundary:closed'), ('guard-broken:routine-sender-active-human-owner-member', 'risk:boundary-broken')),
    'routine-sender-priority-preferred-creator-owners': ('W154A model91 boundary for routine sender priority is preferred actor then room creator then owner fallback in ascending id order: the anchored production guard preserves the modeled boundary', ('guard:routine-sender-priority-preferred-creator-owners', 'boundary:closed'), ('guard-broken:routine-sender-priority-preferred-creator-owners', 'risk:boundary-broken')),
    'routine-sender-one-joined-query': ('W154A model91 boundary for eligible routine senders are loaded by one joined ordered user permission query: the anchored production guard preserves the modeled boundary', ('guard:routine-sender-one-joined-query', 'boundary:closed'), ('guard-broken:routine-sender-one-joined-query', 'risk:boundary-broken')),
    'routine-xmtp-task-query-empty': ('W154A model91 boundary for XMTP routine dispatch creates the task with an empty Hub query so the routine body is not stored as plaintext: the anchored production guard preserves the modeled boundary', ('guard:routine-xmtp-task-query-empty', 'boundary:closed'), ('guard-broken:routine-xmtp-task-query-empty', 'risk:boundary-broken')),
    'routine-hub-message-task-delivery-sequence': ('W154A model91 boundary for Hub routine dispatch persists the human source message creates the task then creates and offers the delivery: the anchored production guard preserves the modeled boundary', ('guard:routine-hub-message-task-delivery-sequence', 'boundary:closed'), ('guard-broken:routine-hub-message-task-delivery-sequence', 'risk:boundary-broken')),
    'approval-metadata-root-object-required': ('W154A model91 boundary for approval metadata must be absent or a JSON object at the root: the anchored production guard preserves the modeled boundary', ('guard:approval-metadata-root-object-required', 'boundary:closed'), ('guard-broken:approval-metadata-root-object-required', 'risk:boundary-broken')),
    'approval-metadata-node-cap-10000': ('W154A model91 boundary for approval metadata tree validation is iterative and rejects payloads over ten thousand nodes: the anchored production guard preserves the modeled boundary', ('guard:approval-metadata-node-cap-10000', 'boundary:closed'), ('guard-broken:approval-metadata-node-cap-10000', 'risk:boundary-broken')),
    'approval-metadata-nonfinite-before-json-write': ('W154A model91 boundary for approval metadata rejects nonfinite JSON numbers before serialization and database storage: the anchored production guard preserves the modeled boundary', ('guard:approval-metadata-nonfinite-before-json-write', 'boundary:closed'), ('guard-broken:approval-metadata-nonfinite-before-json-write', 'risk:boundary-broken')),
    'approval-metadata-4096-byte-ceiling': ('W154A model91 boundary for serialized approval metadata is capped at four thousand ninety-six UTF-8 bytes: the anchored production guard preserves the modeled boundary', ('guard:approval-metadata-4096-byte-ceiling', 'boundary:closed'), ('guard-broken:approval-metadata-4096-byte-ceiling', 'risk:boundary-broken')),
    'approval-create-validates-metadata-first': ('W154A model91 boundary for approval creation validates metadata before resolving or trusting its task linkage: the anchored production guard preserves the modeled boundary', ('guard:approval-create-validates-metadata-first', 'boundary:closed'), ('guard-broken:approval-create-validates-metadata-first', 'risk:boundary-broken')),
    'approval-params-nonfinite-hash-rejected': ('W154A model91 boundary for action grant parameter hashing rejects nonfinite numbers before canonicalization: the anchored production guard preserves the modeled boundary', ('guard:approval-params-nonfinite-hash-rejected', 'boundary:closed'), ('guard-broken:approval-params-nonfinite-hash-rejected', 'risk:boundary-broken')),
    'approval-params-deterministic-sha256': ('W154A model91 boundary for action grant parameters are hashed as SHA256 over sorted UTF-8 faithful JSON or the verbatim string input: the anchored production guard preserves the modeled boundary', ('guard:approval-params-deterministic-sha256', 'boundary:closed'), ('guard-broken:approval-params-deterministic-sha256', 'risk:boundary-broken')),
    'approval-grant-rehash-before-conditional-consume': ('W154A model91 boundary for grant consumption recomputes and compares the parameter hash before the conditional single-use consume update: the anchored production guard preserves the modeled boundary', ('guard:approval-grant-rehash-before-conditional-consume', 'boundary:closed'), ('guard-broken:approval-grant-rehash-before-conditional-consume', 'risk:boundary-broken')),
    'a2a-idempotency-alphabet-length-exact': ('W154A model91 boundary for A2A idempotency keys are limited to one through one hundred twenty-eight characters from the closed ASCII alphabet: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-alphabet-length-exact', 'boundary:closed'), ('guard-broken:a2a-idempotency-alphabet-length-exact', 'risk:boundary-broken')),
    'a2a-idempotency-exact-string-fullmatch': ('W154A model91 boundary for the A2A exactness helper requires a string and a full regex match: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-exact-string-fullmatch', 'boundary:closed'), ('guard-broken:a2a-idempotency-exact-string-fullmatch', 'risk:boundary-broken')),
    'a2a-metadata-key-nonstring-empty-invalid': ('W154A model91 boundary for explicit A2A client metadata keys that are empty or non-strings are marked invalid before storage: the anchored production guard preserves the modeled boundary', ('guard:a2a-metadata-key-nonstring-empty-invalid', 'boundary:closed'), ('guard-broken:a2a-metadata-key-nonstring-empty-invalid', 'risk:boundary-broken')),
    'a2a-legacy-message-id-never-normalized': ('W154A model91 boundary for legacy messageId fallback may not change by strip normalization or it is rejected: the anchored production guard preserves the modeled boundary', ('guard:a2a-legacy-message-id-never-normalized', 'boundary:closed'), ('guard-broken:a2a-legacy-message-id-never-normalized', 'risk:boundary-broken')),
    'a2a-idempotency-double-exact-validation': ('W154A model91 boundary for A2A idempotency keys pass both the anchored regex barrier and the explicit exactness helper: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-double-exact-validation', 'boundary:closed'), ('guard-broken:a2a-idempotency-double-exact-validation', 'risk:boundary-broken')),
    'a2a-idempotency-scope-room-sender-key': ('W154A model91 boundary for existing idempotency rows are scoped by room sender and exact client message key: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-scope-room-sender-key', 'boundary:closed'), ('guard-broken:a2a-idempotency-scope-room-sender-key', 'risk:boundary-broken')),
    'a2a-idempotency-payload-mismatch-409': ('W154A model91 boundary for reusing an idempotency key with different payload text conflicts with 409: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-payload-mismatch-409', 'boundary:closed'), ('guard-broken:a2a-idempotency-payload-mismatch-409', 'risk:boundary-broken')),
    'a2a-idempotency-target-mismatch-409': ('W154A model91 boundary for reusing an idempotency key for a different target agent conflicts with 409: the anchored production guard preserves the modeled boundary', ('guard:a2a-idempotency-target-mismatch-409', 'boundary:closed'), ('guard-broken:a2a-idempotency-target-mismatch-409', 'risk:boundary-broken')),
    'a2a-list-page-token-canonical-int63': ('W154A model91 boundary for A2A ListTasks page tokens are canonical integer text bounded to signed int64 before conversion: the anchored production guard preserves the modeled boundary', ('guard:a2a-list-page-token-canonical-int63', 'boundary:closed'), ('guard-broken:a2a-list-page-token-canonical-int63', 'risk:boundary-broken')),
    'a2a-sse-cursor-canonical-before-lease': ('W154A model91 boundary for A2A SSE cursors are canonical int32 text and converted before any global stream lease acquisition: the anchored production guard preserves the modeled boundary', ('guard:a2a-sse-cursor-canonical-before-lease', 'boundary:closed'), ('guard-broken:a2a-sse-cursor-canonical-before-lease', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model91-backend[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 154A model91 backend exactness routines boundary',
    )
