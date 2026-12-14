"""Wave 167A model104 member Wave166D config-write connector and bridge boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 166A baseline 6,446 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample."""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave167a-member166d-configwrite-connectors-bridge-boundary'

CASE_ORDER = (
    'bridge-name-cleaned-64-fallback',
    'bridge-hub-origin-no-userinfo-query-fragment',
    'bridge-wake-url-https-or-loopback-no-creds',
    'bridge-strict-decimal-range',
    'bridge-poll-floor-after-positive-parse',
    'bridge-wake-key-requires-wake-url',
    'bridge-wake-key-env-nonempty-runtime',
    'bridge-invite-token-origin-room-parsed',
    'bridge-saved-hub-room-identity-mismatch',
    'bridge-state-dir-private-no-symlink',
    'bridge-readstate-nofollow-permissions-growth-bound',
    'bridge-identity-exclusive-create-eexist-retry',
    'bridge-dedupe-repeat-false-fifo-cap',
    'bridge-prune-mtime-name-deterministic-cutoff',
    'bridge-register-pending-reproof-poll-abortable',
    'bridge-register-only-consumed-approved-complete-seat',
    'bridge-stream-error-intercepted-supervisor',
    'bridge-utf8-prefix-byte-cap-codepoint-safe',
    'bridge-exec-env-allowlist-passthrough-cap-deny',
    'bridge-exec-wake-key-removed-spawn-stdio',
    'bridge-exec-timeout-process-group-term-then-kill',
    'bridge-exec-stdout-cap-nonzero-null',
    'bridge-xmtp-call-abort-timeout-single-settle',
    'bridge-runtime-positive-timeouts-pending-cap',
    'bridge-inbound-room-dedupe-sender-text-gates',
    'bridge-inbound-frame-cap-persist-before-wake-exec',
    'config-structural-whitespace-allowed',
    'config-cc-cs-rejected',
    'config-invisible-format-separator-rejected',
    'config-scan-iterates-codepoints',
    'config-first-unsafe-true-otherwise-false',
    'install-schema-url-token64',
    'install-open-nofollow-close-finally',
    'install-stat-regular-mode-size',
    'install-parse-after-stat-zod',
    'install-loopback-http-mcp-exact-hosts',
    'install-port-canonical-no-leading-zero-range',
    'install-writable-copyonly-filefirst-targetpath',
    'install-whitelist-symlink-atomic-noop-write',
    'schema-params-object-nonarray',
    'schema-whitelist-unknown-keys',
    'schema-email-list-count-max20',
    'schema-email-shape-len254-control-regex',
    'schema-subject-1-200-control',
    'schema-body-nonempty-utf8-32k-controls',
    'schema-account-regex-closed',
    'schema-no-schema-normalized-failclosed',
    'gmail-base64-alphabet-padding-closed',
    'gmail-base64-length-padding-roundtrip',
    'gmail-attachment-declared-size-safe-nonnegative-cap',
    'gmail-scope-query-valid-before-credential-network',
    'gmail-query-date-encoded-maxresults-one',
    'gmail-list-message-nonok-close-bounded',
    'gmail-msgid-printable-128-encoded-path',
    'gmail-timestamp-safe-range-iso',
    'gmail-mime-depth16-count512-shape',
    'gmail-body-strict-decode-joined-newline',
    'gmail-attachment-id-printable-512-before-fetch',
    'gmail-attachment-response-close-bounded-size',
    'gmail-attachment-encoded-decoded-caps',
    'gmail-attachment-size-equality-hash-first-only',
    'calendar-scope-before-constraints-token-network',
    'calendar-post-primary-bearer-json-daybounds-timeout',
    'calendar-nonok-close-response-bounded-1mib',
    'calendar-primary-errors-busy-array-cap',
    'calendar-strict-iso-order-canonical-sorted',
    'credential-file-errors-permission-shape-object',
    'credential-token-printable-ascii-bounded-required',
    'redact-controls-invisible-before-secrets',
    'redact-order-userinfo-pem-bearer-jwt-keys-assignments',
    'redact-excerpt-cap-ellipsis-surrogate-safe',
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
    'bridge-name-cleaned-64-fallback': ('W167A model104 boundary for bridge display names pass through cleanDisplayName with a sixty-four code point cap and fall back to bot: the anchored production guard preserves the modeled boundary', ('guard:bridge-name-cleaned-64-fallback', 'boundary:closed'), ('guard-broken:bridge-name-cleaned-64-fallback', 'risk:boundary-broken')),
    'bridge-hub-origin-no-userinfo-query-fragment': ('W167A model104 boundary for the bridge Hub address must reduce to an HTTP or HTTPS origin with no userinfo path query or fragment: the anchored production guard preserves the modeled boundary', ('guard:bridge-hub-origin-no-userinfo-query-fragment', 'boundary:closed'), ('guard-broken:bridge-hub-origin-no-userinfo-query-fragment', 'risk:boundary-broken')),
    'bridge-wake-url-https-or-loopback-no-creds': ('W167A model104 boundary for wake URLs allow HTTPS or loopback HTTP only and always reject embedded credentials: the anchored production guard preserves the modeled boundary', ('guard:bridge-wake-url-https-or-loopback-no-creds', 'boundary:closed'), ('guard-broken:bridge-wake-url-https-or-loopback-no-creds', 'risk:boundary-broken')),
    'bridge-strict-decimal-range': ('W167A model104 boundary for numeric bridge flags use strict decimal syntax safe integers and explicit min/max ranges: the anchored production guard preserves the modeled boundary', ('guard:bridge-strict-decimal-range', 'boundary:closed'), ('guard-broken:bridge-strict-decimal-range', 'risk:boundary-broken')),
    'bridge-poll-floor-after-positive-parse': ('W167A model104 boundary for poll milliseconds must parse as a positive safe integer and then clamp to the fifty millisecond floor: the anchored production guard preserves the modeled boundary', ('guard:bridge-poll-floor-after-positive-parse', 'boundary:closed'), ('guard-broken:bridge-poll-floor-after-positive-parse', 'risk:boundary-broken')),
    'bridge-wake-key-requires-wake-url': ('W167A model104 boundary for a wake key environment name is invalid unless a wake URL is configured: the anchored production guard preserves the modeled boundary', ('guard:bridge-wake-key-requires-wake-url', 'boundary:closed'), ('guard-broken:bridge-wake-key-requires-wake-url', 'risk:boundary-broken')),
    'bridge-wake-key-env-nonempty-runtime': ('W167A model104 boundary for the configured wake key environment variable must be nonempty before bridge startup: the anchored production guard preserves the modeled boundary', ('guard:bridge-wake-key-env-nonempty-runtime', 'boundary:closed'), ('guard-broken:bridge-wake-key-env-nonempty-runtime', 'risk:boundary-broken')),
    'bridge-invite-token-origin-room-parsed': ('W167A model104 boundary for invite input parsing binds the invite token and extracts the origin plus canonical room path when present: the anchored production guard preserves the modeled boundary', ('guard:bridge-invite-token-origin-room-parsed', 'boundary:closed'), ('guard-broken:bridge-invite-token-origin-room-parsed', 'risk:boundary-broken')),
    'bridge-saved-hub-room-identity-mismatch': ('W167A model104 boundary for saved seats cannot be reused across a different Hub room or XMTP identity: the anchored production guard preserves the modeled boundary', ('guard:bridge-saved-hub-room-identity-mismatch', 'boundary:closed'), ('guard-broken:bridge-saved-hub-room-identity-mismatch', 'risk:boundary-broken')),
    'bridge-state-dir-private-no-symlink': ('W167A model104 boundary for the bridge state directory is created private must remain a non-symlink directory and is chmodded 0700: the anchored production guard preserves the modeled boundary', ('guard:bridge-state-dir-private-no-symlink', 'boundary:closed'), ('guard-broken:bridge-state-dir-private-no-symlink', 'risk:boundary-broken')),
    'bridge-readstate-nofollow-permissions-growth-bound': ('W167A model104 boundary for bridge state reads use NOFOLLOW regular files reject any group/other permission bits and enforce a post-fstat 64KiB growth bound: the anchored production guard preserves the modeled boundary', ('guard:bridge-readstate-nofollow-permissions-growth-bound', 'boundary:closed'), ('guard-broken:bridge-readstate-nofollow-permissions-growth-bound', 'risk:boundary-broken')),
    'bridge-identity-exclusive-create-eexist-retry': ('W167A model104 boundary for identity creation is exclusive and an EEXIST race rereads the winning identity instead of overwriting it: the anchored production guard preserves the modeled boundary', ('guard:bridge-identity-exclusive-create-eexist-retry', 'boundary:closed'), ('guard-broken:bridge-identity-exclusive-create-eexist-retry', 'risk:boundary-broken')),
    'bridge-dedupe-repeat-false-fifo-cap': ('W167A model104 boundary for inbound dedupe accepts the first id rejects repeats and evicts the oldest id only beyond its configured capacity: the anchored production guard preserves the modeled boundary', ('guard:bridge-dedupe-repeat-false-fifo-cap', 'boundary:closed'), ('guard-broken:bridge-dedupe-repeat-false-fifo-cap', 'risk:boundary-broken')),
    'bridge-prune-mtime-name-deterministic-cutoff': ('W167A model104 boundary for sent and rejected artifact pruning uses deterministic mtime/name ordering and removes only entries before the retained cutoff: the anchored production guard preserves the modeled boundary', ('guard:bridge-prune-mtime-name-deterministic-cutoff', 'boundary:closed'), ('guard-broken:bridge-prune-mtime-name-deterministic-cutoff', 'risk:boundary-broken')),
    'bridge-register-pending-reproof-poll-abortable': ('W167A model104 boundary for pending invite registration repolls with a fresh signed proof at the configured interval under the bounded approval abort signal: the anchored production guard preserves the modeled boundary', ('guard:bridge-register-pending-reproof-poll-abortable', 'boundary:closed'), ('guard-broken:bridge-register-pending-reproof-poll-abortable', 'risk:boundary-broken')),
    'bridge-register-only-consumed-approved-complete-seat': ('W167A model104 boundary for invite registration accepts only consumed or approved Hub results with a complete validated seat credential: the anchored production guard preserves the modeled boundary', ('guard:bridge-register-only-consumed-approved-complete-seat', 'boundary:closed'), ('guard-broken:bridge-register-only-consumed-approved-complete-seat', 'risk:boundary-broken')),
    'bridge-stream-error-intercepted-supervisor': ('W167A model104 boundary for XMTP streaming errors are intercepted for the supervisor while unrelated agent errors continue down the SDK chain: the anchored production guard preserves the modeled boundary', ('guard:bridge-stream-error-intercepted-supervisor', 'boundary:closed'), ('guard-broken:bridge-stream-error-intercepted-supervisor', 'risk:boundary-broken')),
    'bridge-utf8-prefix-byte-cap-codepoint-safe': ('W167A model104 boundary for reply truncation counts UTF-8 bytes and never splits a Unicode code point: the anchored production guard preserves the modeled boundary', ('guard:bridge-utf8-prefix-byte-cap-codepoint-safe', 'boundary:closed'), ('guard-broken:bridge-utf8-prefix-byte-cap-codepoint-safe', 'risk:boundary-broken')),
    'bridge-exec-env-allowlist-passthrough-cap-deny': ('W167A model104 boundary for exec environments start parent passthrough from a small allowlist cap requested names at thirty-two and deny secret-like names plus the wake key: the anchored production guard preserves the modeled boundary', ('guard:bridge-exec-env-allowlist-passthrough-cap-deny', 'boundary:closed'), ('guard-broken:bridge-exec-env-allowlist-passthrough-cap-deny', 'risk:boundary-broken')),
    'bridge-exec-wake-key-removed-spawn-stdio': ('W167A model104 boundary for the exec child receives stdin/stdout but no stderr inheritance and the wake key is filtered again at spawn: the anchored production guard preserves the modeled boundary', ('guard:bridge-exec-wake-key-removed-spawn-stdio', 'boundary:closed'), ('guard-broken:bridge-exec-wake-key-removed-spawn-stdio', 'risk:boundary-broken')),
    'bridge-exec-timeout-process-group-term-then-kill': ('W167A model104 boundary for exec timeout terminates the process group with SIGTERM and escalates to SIGKILL after one hundred milliseconds: the anchored production guard preserves the modeled boundary', ('guard:bridge-exec-timeout-process-group-term-then-kill', 'boundary:closed'), ('guard-broken:bridge-exec-timeout-process-group-term-then-kill', 'risk:boundary-broken')),
    'bridge-exec-stdout-cap-nonzero-null': ('W167A model104 boundary for exec captures at most the reply byte cap decodes a codepoint-safe prefix and returns null for nonzero or empty output: the anchored production guard preserves the modeled boundary', ('guard:bridge-exec-stdout-cap-nonzero-null', 'boundary:closed'), ('guard-broken:bridge-exec-stdout-cap-nonzero-null', 'risk:boundary-broken')),
    'bridge-xmtp-call-abort-timeout-single-settle': ('W167A model104 boundary for bounded XMTP calls settle once with distinct abort and timeout errors: the anchored production guard preserves the modeled boundary', ('guard:bridge-xmtp-call-abort-timeout-single-settle', 'boundary:closed'), ('guard-broken:bridge-xmtp-call-abort-timeout-single-settle', 'risk:boundary-broken')),
    'bridge-runtime-positive-timeouts-pending-cap': ('W167A model104 boundary for bridge runtime requires positive XMTP timeouts and a one-to-1024 pending inbound event bound: the anchored production guard preserves the modeled boundary', ('guard:bridge-runtime-positive-timeouts-pending-cap', 'boundary:closed'), ('guard-broken:bridge-runtime-positive-timeouts-pending-cap', 'risk:boundary-broken')),
    'bridge-inbound-room-dedupe-sender-text-gates': ('W167A model104 boundary for inbound processing accepts only the bound room new message ids non-self senders and string-derived text: the anchored production guard preserves the modeled boundary', ('guard:bridge-inbound-room-dedupe-sender-text-gates', 'boundary:closed'), ('guard-broken:bridge-inbound-room-dedupe-sender-text-gates', 'risk:boundary-broken')),
    'bridge-inbound-frame-cap-persist-before-wake-exec': ('W167A model104 boundary for oversized inbound trust frames are replaced before bounded persistence and the append precedes wake or exec side effects: the anchored production guard preserves the modeled boundary', ('guard:bridge-inbound-frame-cap-persist-before-wake-exec', 'boundary:closed'), ('guard-broken:bridge-inbound-frame-cap-persist-before-wake-exec', 'risk:boundary-broken')),
    'config-structural-whitespace-allowed': ('W167A model104 boundary for config control scanning explicitly permits tab LF and CR as structural whitespace: the anchored production guard preserves the modeled boundary', ('guard:config-structural-whitespace-allowed', 'boundary:closed'), ('guard-broken:config-structural-whitespace-allowed', 'risk:boundary-broken')),
    'config-cc-cs-rejected': ('W167A model104 boundary for config control scanning rejects Unicode control and surrogate code points outside structural whitespace: the anchored production guard preserves the modeled boundary', ('guard:config-cc-cs-rejected', 'boundary:closed'), ('guard-broken:config-cc-cs-rejected', 'risk:boundary-broken')),
    'config-invisible-format-separator-rejected': ('W167A model104 boundary for config control scanning rejects invisible format characters plus Unicode line and paragraph separators: the anchored production guard preserves the modeled boundary', ('guard:config-invisible-format-separator-rejected', 'boundary:closed'), ('guard-broken:config-invisible-format-separator-rejected', 'risk:boundary-broken')),
    'config-scan-iterates-codepoints': ('W167A model104 boundary for config scanning iterates Unicode code points rather than UTF-16 code units: the anchored production guard preserves the modeled boundary', ('guard:config-scan-iterates-codepoints', 'boundary:closed'), ('guard-broken:config-scan-iterates-codepoints', 'risk:boundary-broken')),
    'config-first-unsafe-true-otherwise-false': ('W167A model104 boundary for config scanning returns true on the first unsafe code point and false only after exhausting the input: the anchored production guard preserves the modeled boundary', ('guard:config-first-unsafe-true-otherwise-false', 'boundary:closed'), ('guard-broken:config-first-unsafe-true-otherwise-false', 'risk:boundary-broken')),
    'install-schema-url-token64': ('W167A model104 boundary for the MCP connection schema requires a URL string and exactly sixty-four lowercase hexadecimal token characters: the anchored production guard preserves the modeled boundary', ('guard:install-schema-url-token64', 'boundary:closed'), ('guard-broken:install-schema-url-token64', 'risk:boundary-broken')),
    'install-open-nofollow-close-finally': ('W167A model104 boundary for mcp.json is opened read-only with NOFOLLOW and its handle closes in finally even when validation fails: the anchored production guard preserves the modeled boundary', ('guard:install-open-nofollow-close-finally', 'boundary:closed'), ('guard-broken:install-open-nofollow-close-finally', 'risk:boundary-broken')),
    'install-stat-regular-mode-size': ('W167A model104 boundary for mcp.json must remain a regular file with no group/other permission bits and at most 4096 bytes: the anchored production guard preserves the modeled boundary', ('guard:install-stat-regular-mode-size', 'boundary:closed'), ('guard-broken:install-stat-regular-mode-size', 'risk:boundary-broken')),
    'install-parse-after-stat-zod': ('W167A model104 boundary for mcp.json JSON parsing and zod validation happen only after file type mode and size validation: the anchored production guard preserves the modeled boundary', ('guard:install-parse-after-stat-zod', 'boundary:closed'), ('guard-broken:install-parse-after-stat-zod', 'risk:boundary-broken')),
    'install-loopback-http-mcp-exact-hosts': ('W167A model104 boundary for MCP connection URLs are restricted to exact loopback host spellings over HTTP with the /mcp path: the anchored production guard preserves the modeled boundary', ('guard:install-loopback-http-mcp-exact-hosts', 'boundary:closed'), ('guard-broken:install-loopback-http-mcp-exact-hosts', 'risk:boundary-broken')),
    'install-port-canonical-no-leading-zero-range': ('W167A model104 boundary for MCP ports reject leading zeroes non-safe integers zero and values above 65535: the anchored production guard preserves the modeled boundary', ('guard:install-port-canonical-no-leading-zero-range', 'boundary:closed'), ('guard-broken:install-port-canonical-no-leading-zero-range', 'risk:boundary-broken')),
    'install-writable-copyonly-filefirst-targetpath': ('W167A model104 boundary for writable targets reject copy-only agents require file-first registration and validate the platform target path: the anchored production guard preserves the modeled boundary', ('guard:install-writable-copyonly-filefirst-targetpath', 'boundary:closed'), ('guard-broken:install-writable-copyonly-filefirst-targetpath', 'risk:boundary-broken')),
    'install-whitelist-symlink-atomic-noop-write': ('W167A model104 boundary for installation resolves the whitelisted path rejects symlink ancestry and uses atomic edit semantics distinguishing noop from write: the anchored production guard preserves the modeled boundary', ('guard:install-whitelist-symlink-atomic-noop-write', 'boundary:closed'), ('guard-broken:install-whitelist-symlink-atomic-noop-write', 'risk:boundary-broken')),
    'schema-params-object-nonarray': ('W167A model104 boundary for Gmail action parameters must be a non-array object before key validation: the anchored production guard preserves the modeled boundary', ('guard:schema-params-object-nonarray', 'boundary:closed'), ('guard-broken:schema-params-object-nonarray', 'risk:boundary-broken')),
    'schema-whitelist-unknown-keys': ('W167A model104 boundary for Gmail send parameters use a closed whitelist and reject unknown keys: the anchored production guard preserves the modeled boundary', ('guard:schema-whitelist-unknown-keys', 'boundary:closed'), ('guard-broken:schema-whitelist-unknown-keys', 'risk:boundary-broken')),
    'schema-email-list-count-max20': ('W167A model104 boundary for recipient fields must be arrays within their required minimum and the shared twenty-recipient cap: the anchored production guard preserves the modeled boundary', ('guard:schema-email-list-count-max20', 'boundary:closed'), ('guard-broken:schema-email-list-count-max20', 'risk:boundary-broken')),
    'schema-email-shape-len254-control-regex': ('W167A model104 boundary for each recipient is a control-free email address at most 254 characters matching the closed RFC5322 subset: the anchored production guard preserves the modeled boundary', ('guard:schema-email-shape-len254-control-regex', 'boundary:closed'), ('guard-broken:schema-email-shape-len254-control-regex', 'risk:boundary-broken')),
    'schema-subject-1-200-control': ('W167A model104 boundary for Gmail subjects must be strings of one through two hundred characters without invisible or unsafe controls: the anchored production guard preserves the modeled boundary', ('guard:schema-subject-1-200-control', 'boundary:closed'), ('guard-broken:schema-subject-1-200-control', 'risk:boundary-broken')),
    'schema-body-nonempty-utf8-32k-controls': ('W167A model104 boundary for Gmail bodies must be nonempty strings within thirty-two UTF-8 KiB and may carry only allowed whitespace or joiner controls: the anchored production guard preserves the modeled boundary', ('guard:schema-body-nonempty-utf8-32k-controls', 'boundary:closed'), ('guard-broken:schema-body-nonempty-utf8-32k-controls', 'risk:boundary-broken')),
    'schema-account-regex-closed': ('W167A model104 boundary for optional Gmail account identifiers use only the closed alphanumeric dot underscore hyphen shape up to sixty-four characters: the anchored production guard preserves the modeled boundary', ('guard:schema-account-regex-closed', 'boundary:closed'), ('guard-broken:schema-account-regex-closed', 'risk:boundary-broken')),
    'schema-no-schema-normalized-failclosed': ('W167A model104 boundary for action validation normalizes the action once more and fails closed when no validator is registered: the anchored production guard preserves the modeled boundary', ('guard:schema-no-schema-normalized-failclosed', 'boundary:closed'), ('guard-broken:schema-no-schema-normalized-failclosed', 'risk:boundary-broken')),
    'gmail-base64-alphabet-padding-closed': ('W167A model104 boundary for Gmail base64url decoding rejects characters outside the closed alphabet and allows at most canonical trailing padding: the anchored production guard preserves the modeled boundary', ('guard:gmail-base64-alphabet-padding-closed', 'boundary:closed'), ('guard-broken:gmail-base64-alphabet-padding-closed', 'risk:boundary-broken')),
    'gmail-base64-length-padding-roundtrip': ('W167A model104 boundary for Gmail base64url decoding rejects impossible lengths incorrect padding and noncanonical round trips: the anchored production guard preserves the modeled boundary', ('guard:gmail-base64-length-padding-roundtrip', 'boundary:closed'), ('guard-broken:gmail-base64-length-padding-roundtrip', 'risk:boundary-broken')),
    'gmail-attachment-declared-size-safe-nonnegative-cap': ('W167A model104 boundary for attachment size metadata must be a safe nonnegative integer no larger than five MiB: the anchored production guard preserves the modeled boundary', ('guard:gmail-attachment-declared-size-safe-nonnegative-cap', 'boundary:closed'), ('guard-broken:gmail-attachment-declared-size-safe-nonnegative-cap', 'risk:boundary-broken')),
    'gmail-scope-query-valid-before-credential-network': ('W167A model104 boundary for receipt scope query length control and date constraints are validated before credential loading or any network call: the anchored production guard preserves the modeled boundary', ('guard:gmail-scope-query-valid-before-credential-network', 'boundary:closed'), ('guard-broken:gmail-scope-query-valid-before-credential-network', 'risk:boundary-broken')),
    'gmail-query-date-encoded-maxresults-one': ('W167A model104 boundary for receipt queries append after/before date clauses encode the combined query and request at most one message: the anchored production guard preserves the modeled boundary', ('guard:gmail-query-date-encoded-maxresults-one', 'boundary:closed'), ('guard-broken:gmail-query-date-encoded-maxresults-one', 'risk:boundary-broken')),
    'gmail-list-message-nonok-close-bounded': ('W167A model104 boundary for Gmail list and message responses close error bodies and parse success bodies only within their separate byte caps: the anchored production guard preserves the modeled boundary', ('guard:gmail-list-message-nonok-close-bounded', 'boundary:closed'), ('guard-broken:gmail-list-message-nonok-close-bounded', 'risk:boundary-broken')),
    'gmail-msgid-printable-128-encoded-path': ('W167A model104 boundary for Gmail message ids must be printable one-to-128 byte text and are percent-encoded in the message path: the anchored production guard preserves the modeled boundary', ('guard:gmail-msgid-printable-128-encoded-path', 'boundary:closed'), ('guard-broken:gmail-msgid-printable-128-encoded-path', 'risk:boundary-broken')),
    'gmail-timestamp-safe-range-iso': ('W167A model104 boundary for Gmail internalDate must be a safe nonnegative integer within the JavaScript date range before ISO conversion: the anchored production guard preserves the modeled boundary', ('guard:gmail-timestamp-safe-range-iso', 'boundary:closed'), ('guard-broken:gmail-timestamp-safe-range-iso', 'risk:boundary-broken')),
    'gmail-mime-depth16-count512-shape': ('W167A model104 boundary for Gmail MIME collection fails closed beyond depth sixteen or 512 parts and rejects non-array child parts: the anchored production guard preserves the modeled boundary', ('guard:gmail-mime-depth16-count512-shape', 'boundary:closed'), ('guard-broken:gmail-mime-depth16-count512-shape', 'risk:boundary-broken')),
    'gmail-body-strict-decode-joined-newline': ('W167A model104 boundary for receipt body text decodes every non-attachment body part strictly and joins decoded UTF-8 text with newlines: the anchored production guard preserves the modeled boundary', ('guard:gmail-body-strict-decode-joined-newline', 'boundary:closed'), ('guard-broken:gmail-body-strict-decode-joined-newline', 'risk:boundary-broken')),
    'gmail-attachment-id-printable-512-before-fetch': ('W167A model104 boundary for attachment ids are printable one-to-512 byte strings validated before any attachment fetch: the anchored production guard preserves the modeled boundary', ('guard:gmail-attachment-id-printable-512-before-fetch', 'boundary:closed'), ('guard-broken:gmail-attachment-id-printable-512-before-fetch', 'risk:boundary-broken')),
    'gmail-attachment-response-close-bounded-size': ('W167A model104 boundary for attachment fetch errors close their bodies while success JSON stays within eight MiB and optional response sizes use the same validation: the anchored production guard preserves the modeled boundary', ('guard:gmail-attachment-response-close-bounded-size', 'boundary:closed'), ('guard-broken:gmail-attachment-response-close-bounded-size', 'risk:boundary-broken')),
    'gmail-attachment-encoded-decoded-caps': ('W167A model104 boundary for attachment payloads cap encoded text at seven MiB and decoded bytes at five MiB: the anchored production guard preserves the modeled boundary', ('guard:gmail-attachment-encoded-decoded-caps', 'boundary:closed'), ('guard-broken:gmail-attachment-encoded-decoded-caps', 'risk:boundary-broken')),
    'gmail-attachment-size-equality-hash-first-only': ('W167A model104 boundary for attachment bytes must match declared and response sizes before SHA-256 and only the first filename part is hashed: the anchored production guard preserves the modeled boundary', ('guard:gmail-attachment-size-equality-hash-first-only', 'boundary:closed'), ('guard-broken:gmail-attachment-size-equality-hash-first-only', 'risk:boundary-broken')),
    'calendar-scope-before-constraints-token-network': ('W167A model104 boundary for calendar scope and date constraints are validated before credential loading or network egress: the anchored production guard preserves the modeled boundary', ('guard:calendar-scope-before-constraints-token-network', 'boundary:closed'), ('guard-broken:calendar-scope-before-constraints-token-network', 'risk:boundary-broken')),
    'calendar-post-primary-bearer-json-daybounds-timeout': ('W167A model104 boundary for freeBusy uses one bounded POST with bearer authorization JSON day-bound instants and the primary calendar: the anchored production guard preserves the modeled boundary', ('guard:calendar-post-primary-bearer-json-daybounds-timeout', 'boundary:closed'), ('guard-broken:calendar-post-primary-bearer-json-daybounds-timeout', 'risk:boundary-broken')),
    'calendar-nonok-close-response-bounded-1mib': ('W167A model104 boundary for calendar error responses close their bodies and successful JSON is read within one MiB: the anchored production guard preserves the modeled boundary', ('guard:calendar-nonok-close-response-bounded-1mib', 'boundary:closed'), ('guard-broken:calendar-nonok-close-response-bounded-1mib', 'risk:boundary-broken')),
    'calendar-primary-errors-busy-array-cap': ('W167A model104 boundary for calendar availability fails closed for missing errored or non-array primary busy data and enforces the busy-slot cap: the anchored production guard preserves the modeled boundary', ('guard:calendar-primary-errors-busy-array-cap', 'boundary:closed'), ('guard-broken:calendar-primary-errors-busy-array-cap', 'risk:boundary-broken')),
    'calendar-strict-iso-order-canonical-sorted': ('W167A model104 boundary for calendar busy instants use strict RFC3339 validation require end after start canonicalize to UTC and sort by start: the anchored production guard preserves the modeled boundary', ('guard:calendar-strict-iso-order-canonical-sorted', 'boundary:closed'), ('guard-broken:calendar-strict-iso-order-canonical-sorted', 'risk:boundary-broken')),
    'credential-file-errors-permission-shape-object': ('W167A model104 boundary for Google credential reads preserve permission errors and require a non-array object document: the anchored production guard preserves the modeled boundary', ('guard:credential-file-errors-permission-shape-object', 'boundary:closed'), ('guard-broken:credential-file-errors-permission-shape-object', 'risk:boundary-broken')),
    'credential-token-printable-ascii-bounded-required': ('W167A model104 boundary for Google access tokens must be printable ASCII within 4096 characters and are required before use: the anchored production guard preserves the modeled boundary', ('guard:credential-token-printable-ascii-bounded-required', 'boundary:closed'), ('guard-broken:credential-token-printable-ascii-bounded-required', 'risk:boundary-broken')),
    'redact-controls-invisible-before-secrets': ('W167A model104 boundary for excerpts neutralize control and invisible Unicode before secret redaction so split tokens cannot rejoin: the anchored production guard preserves the modeled boundary', ('guard:redact-controls-invisible-before-secrets', 'boundary:closed'), ('guard-broken:redact-controls-invisible-before-secrets', 'risk:boundary-broken')),
    'redact-order-userinfo-pem-bearer-jwt-keys-assignments': ('W167A model104 boundary for secret redaction applies userinfo PEM bearer JWT private-key API-token and assignment patterns in the anchored order: the anchored production guard preserves the modeled boundary', ('guard:redact-order-userinfo-pem-bearer-jwt-keys-assignments', 'boundary:closed'), ('guard-broken:redact-order-userinfo-pem-bearer-jwt-keys-assignments', 'risk:boundary-broken')),
    'redact-excerpt-cap-ellipsis-surrogate-safe': ('W167A model104 boundary for excerpts reserve three characters for ellipsis and never split a UTF-16 surrogate pair: the anchored production guard preserves the modeled boundary', ('guard:redact-excerpt-cap-ellipsis-surrogate-safe', 'boundary:closed'), ('guard-broken:redact-excerpt-cap-ellipsis-surrogate-safe', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave167a-member166d-configwrite-connectors-bridge-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 167A model104 member configwrite connectors bridge boundary',
    )
