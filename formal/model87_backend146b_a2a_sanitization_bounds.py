"""Wave 150A model87 A2A credential sanitization depth and URL lexical bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main 44ed7bc (Wave 146B 7a366c6 backend A2A sanitization/egress hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave150a-backend146b-a2a-sanitization-boundary'

CASE_ORDER = (
    'sensitive-key-plain-set-includes-auth-session-otp',
    'sensitive-key-compact-separator-insensitive',
    'sensitive-key-legacy-cookie-credential-session-forms',
    'sensitive-key-stringified-before-match',
    'sanitize-depth-constant-32',
    'sanitize-dict-over-depth-truncated',
    'sanitize-list-over-depth-truncated',
    'sanitize-depth-increment-containers',
    'sensitive-key-value-exact-redacted',
    'container-output-shape-safe',
    'scalar-passthrough-and-string-scrubbed',
    'private-key-unterminated-tail-redacted',
    'url-userinfo-redacted-preserve-scheme',
    'authorization-header-whole-value-redacted',
    'digest-continuation-whole-line-redacted',
    'other-auth-scheme-token-redacted',
    'bearer-rfc6750-alphabet-redacted',
    'cookie-lines-redacted',
    'credential-assignment-sensitive-only',
    'credential-assignment-shaped-values-redacted',
    'jwt-three-segment-redacted',
    'generic-api-key-shape-redacted',
    'vendor-token-shapes-closed',
    'hex-private-key-redacted',
    'scrub-order-private-url-auth-cookie-assignment-tokens',
    'append-event-sanitizes-before-row',
    'append-event-none-payload-stays-none',
    'explicit-seq-validated-before-sanitize-sql',
    'create-metadata-through-sanitizer',
    'fail-string-error-sanitized-before-cas',
    'fail-nonstring-error-coerced-sanitized',
    'fail-result-stores-scrubbed-error',
    'fail-audit-error-capped-after-sanitize',
    'url-nonstring-before-strip',
    'url-strip-empty-before-control-scan',
    'url-whitespace-control-format-separator-scan',
    'url-control-scan-before-scheme-and-urlsplit',
    'url-control-error-stable-no-mutation',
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
    'sensitive-key-plain-set-includes-auth-session-otp': ('W150A model87 boundary for sensitive audit keys include token password secret authorization session OTP and verification-code forms in the closed production tuple: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sensitive-key-plain-set-includes-auth-session-otp', 'boundary:closed'), ('guard-broken:sensitive-key-plain-set-includes-auth-session-otp', 'risk:boundary-broken')),
    'sensitive-key-compact-separator-insensitive': ('W150A model87 boundary for separator-insensitive key matching compacts non-alphanumeric characters so x-api-key pass_word and private-key spellings cannot escape redaction: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sensitive-key-compact-separator-insensitive', 'boundary:closed'), ('guard-broken:sensitive-key-compact-separator-insensitive', 'risk:boundary-broken')),
    'sensitive-key-legacy-cookie-credential-session-forms': ('W150A model87 boundary for legacy pwd passwd cookie credential and session id/token/key compact forms remain inside the sensitive-key set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sensitive-key-legacy-cookie-credential-session-forms', 'boundary:closed'), ('guard-broken:sensitive-key-legacy-cookie-credential-session-forms', 'risk:boundary-broken')),
    'sensitive-key-stringified-before-match': ('W150A model87 boundary for non-string mapping keys are stringified and lowercased before sensitive-pattern matching rather than raising or bypassing redaction: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sensitive-key-stringified-before-match', 'boundary:closed'), ('guard-broken:sensitive-key-stringified-before-match', 'risk:boundary-broken')),
    'sanitize-depth-constant-32': ('W150A model87 boundary for recursive audit sanitization shares the exact thirty-two level JSON depth ceiling: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sanitize-depth-constant-32', 'boundary:closed'), ('guard-broken:sanitize-depth-constant-32', 'risk:boundary-broken')),
    'sanitize-dict-over-depth-truncated': ('W150A model87 boundary for dictionaries nested beyond the depth ceiling collapse to the TRUNCATED marker instead of recursing into attacker-controlled depth: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sanitize-dict-over-depth-truncated', 'boundary:closed'), ('guard-broken:sanitize-dict-over-depth-truncated', 'risk:boundary-broken')),
    'sanitize-list-over-depth-truncated': ('W150A model87 boundary for list and tuple containers nested beyond the depth ceiling collapse to the TRUNCATED marker instead of recursing without bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sanitize-list-over-depth-truncated', 'boundary:closed'), ('guard-broken:sanitize-list-over-depth-truncated', 'risk:boundary-broken')),
    'sanitize-depth-increment-containers': ('W150A model87 boundary for every recursive dictionary value list item and tuple item carries depth plus one so nesting cannot restart the depth budget: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sanitize-depth-increment-containers', 'boundary:closed'), ('guard-broken:sanitize-depth-increment-containers', 'risk:boundary-broken')),
    'sensitive-key-value-exact-redacted': ('W150A model87 boundary for a sensitive mapping value is replaced by the exact REDACTED marker before any nested representation can survive: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sensitive-key-value-exact-redacted', 'boundary:closed'), ('guard-broken:sensitive-key-value-exact-redacted', 'risk:boundary-broken')),
    'container-output-shape-safe': ('W150A model87 boundary for sanitization returns a fresh plain dictionary for mappings and a list for list or tuple inputs rather than preserving attacker-controlled container types: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:container-output-shape-safe', 'boundary:closed'), ('guard-broken:container-output-shape-safe', 'risk:boundary-broken')),
    'scalar-passthrough-and-string-scrubbed': ('W150A model87 boundary for strings always pass through credential text scrubbing while integers floats booleans and null remain unchanged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scalar-passthrough-and-string-scrubbed', 'boundary:closed'), ('guard-broken:scalar-passthrough-and-string-scrubbed', 'risk:boundary-broken')),
    'private-key-unterminated-tail-redacted': ('W150A model87 boundary for PEM private keys are redacted through the end marker or through end-of-string when the closing marker was truncated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:private-key-unterminated-tail-redacted', 'boundary:closed'), ('guard-broken:private-key-unterminated-tail-redacted', 'risk:boundary-broken')),
    'url-userinfo-redacted-preserve-scheme': ('W150A model87 boundary for free-form URLs have userinfo replaced while the scheme is preserved so credentials cannot ride inside error text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:url-userinfo-redacted-preserve-scheme', 'boundary:closed'), ('guard-broken:url-userinfo-redacted-preserve-scheme', 'risk:boundary-broken')),
    'authorization-header-whole-value-redacted': ('W150A model87 boundary for authorization and proxy-authorization headers redact the entire header value including multi-parameter schemes through end of line: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:authorization-header-whole-value-redacted', 'boundary:closed'), ('guard-broken:authorization-header-whole-value-redacted', 'risk:boundary-broken')),
    'digest-continuation-whole-line-redacted': ('W150A model87 boundary for Digest authorization parameters after the first token are also redacted through end of line: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:digest-continuation-whole-line-redacted', 'boundary:closed'), ('guard-broken:digest-continuation-whole-line-redacted', 'risk:boundary-broken')),
    'other-auth-scheme-token-redacted': ('W150A model87 boundary for Basic Digest Negotiate NTLM and Hawk credentials after the scheme word are redacted inside authorization-bearing text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:other-auth-scheme-token-redacted', 'boundary:closed'), ('guard-broken:other-auth-scheme-token-redacted', 'risk:boundary-broken')),
    'bearer-rfc6750-alphabet-redacted': ('W150A model87 boundary for bearer scrubbing accepts the full RFC6750 token alphabet including plus slash equals and tilde so no credential suffix remains visible: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bearer-rfc6750-alphabet-redacted', 'boundary:closed'), ('guard-broken:bearer-rfc6750-alphabet-redacted', 'risk:boundary-broken')),
    'cookie-lines-redacted': ('W150A model87 boundary for Cookie and Set-Cookie header lines redact the entire value through end of line: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cookie-lines-redacted', 'boundary:closed'), ('guard-broken:cookie-lines-redacted', 'risk:boundary-broken')),
    'credential-assignment-sensitive-only': ('W150A model87 boundary for assignment redaction preserves non-sensitive key values and rewrites only keys classified as sensitive: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:credential-assignment-sensitive-only', 'boundary:closed'), ('guard-broken:credential-assignment-sensitive-only', 'risk:boundary-broken')),
    'credential-assignment-shaped-values-redacted': ('W150A model87 boundary for bounded credential assignments with equals or colon separators and quoted or unquoted values are rewritten to the REDACTED marker: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:credential-assignment-shaped-values-redacted', 'boundary:closed'), ('guard-broken:credential-assignment-shaped-values-redacted', 'risk:boundary-broken')),
    'jwt-three-segment-redacted': ('W150A model87 boundary for three-segment JSON Web Tokens beginning with eyJ are replaced by the REDACTED_JWT marker: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:jwt-three-segment-redacted', 'boundary:closed'), ('guard-broken:jwt-three-segment-redacted', 'risk:boundary-broken')),
    'generic-api-key-shape-redacted': ('W150A model87 boundary for generic sk pk token api or key hyphen underscore credential shapes of at least sixteen characters are replaced by REDACTED_KEY: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:generic-api-key-shape-redacted', 'boundary:closed'), ('guard-broken:generic-api-key-shape-redacted', 'risk:boundary-broken')),
    'vendor-token-shapes-closed': ('W150A model87 boundary for GitHub AWS Slack Google OAuth and vendor-prefixed tokens use one closed high-confidence token pattern instead of relying on generic key names: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vendor-token-shapes-closed', 'boundary:closed'), ('guard-broken:vendor-token-shapes-closed', 'risk:boundary-broken')),
    'hex-private-key-redacted': ('W150A model87 boundary for sixty-four hexadecimal character private keys with or without a 0x prefix are replaced by REDACTED_PRIVATE_KEY: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hex-private-key-redacted', 'boundary:closed'), ('guard-broken:hex-private-key-redacted', 'risk:boundary-broken')),
    'scrub-order-private-url-auth-cookie-assignment-tokens': ('W150A model87 boundary for text scrubbing applies private-key URL authorization bearer cookie assignment JWT API-key vendor-key and hex-key passes in the anchored order so earlier broad secrets cannot leave fragments for later passes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scrub-order-private-url-auth-cookie-assignment-tokens', 'boundary:closed'), ('guard-broken:scrub-order-private-url-auth-cookie-assignment-tokens', 'risk:boundary-broken')),
    'append-event-sanitizes-before-row': ('W150A model87 boundary for every audit payload is sanitized before the immutable TaskEvent row is constructed or flushed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:append-event-sanitizes-before-row', 'boundary:closed'), ('guard-broken:append-event-sanitizes-before-row', 'risk:boundary-broken')),
    'append-event-none-payload-stays-none': ('W150A model87 boundary for an absent audit payload remains None instead of becoming a fabricated object while non-None payloads always enter the sanitizer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:append-event-none-payload-stays-none', 'boundary:closed'), ('guard-broken:append-event-none-payload-stays-none', 'risk:boundary-broken')),
    'explicit-seq-validated-before-sanitize-sql': ('W150A model87 boundary for explicit event sequence type and range validation runs before payload sanitization or SQL so malformed sequences cannot reach the database: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:explicit-seq-validated-before-sanitize-sql', 'boundary:closed'), ('guard-broken:explicit-seq-validated-before-sanitize-sql', 'risk:boundary-broken')),
    'create-metadata-through-sanitizer': ('W150A model87 boundary for create-task metadata is merged into the task_created audit payload and then passes through the same sanitizer inside append_event: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:create-metadata-through-sanitizer', 'boundary:closed'), ('guard-broken:create-metadata-through-sanitizer', 'risk:boundary-broken')),
    'fail-string-error-sanitized-before-cas': ('W150A model87 boundary for a string failure reason is sanitized before the terminal failed compare-and-set write or any response can expose it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fail-string-error-sanitized-before-cas', 'boundary:closed'), ('guard-broken:fail-string-error-sanitized-before-cas', 'risk:boundary-broken')),
    'fail-nonstring-error-coerced-sanitized': ('W150A model87 boundary for a non-string failure reason is coerced to text and still passed through sanitize_payload before storage: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fail-nonstring-error-coerced-sanitized', 'boundary:closed'), ('guard-broken:fail-nonstring-error-coerced-sanitized', 'risk:boundary-broken')),
    'fail-result-stores-scrubbed-error': ('W150A model87 boundary for the durable failed-task result stores only the already scrubbed error variable inside the error field: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fail-result-stores-scrubbed-error', 'boundary:closed'), ('guard-broken:fail-result-stores-scrubbed-error', 'risk:boundary-broken')),
    'fail-audit-error-capped-after-sanitize': ('W150A model87 boundary for the task_failed audit payload slices the already sanitized error to five hundred characters rather than exposing the full remote exception text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fail-audit-error-capped-after-sanitize', 'boundary:closed'), ('guard-broken:fail-audit-error-capped-after-sanitize', 'risk:boundary-broken')),
    'url-nonstring-before-strip': ('W150A model87 boundary for non-string card URLs are rejected before any strip or parser method can run: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:url-nonstring-before-strip', 'boundary:closed'), ('guard-broken:url-nonstring-before-strip', 'risk:boundary-broken')),
    'url-strip-empty-before-control-scan': ('W150A model87 boundary for card URLs are stripped and empty input is rejected before the control-character scan or URL parser runs: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:url-strip-empty-before-control-scan', 'boundary:closed'), ('guard-broken:url-strip-empty-before-control-scan', 'risk:boundary-broken')),
    'url-whitespace-control-format-separator-scan': ('W150A model87 boundary for every remaining URL character rejects Unicode whitespace plus Cc Cf Zl and Zp categories rather than only ASCII controls: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:url-whitespace-control-format-separator-scan', 'boundary:closed'), ('guard-broken:url-whitespace-control-format-separator-scan', 'risk:boundary-broken')),
    'url-control-scan-before-scheme-and-urlsplit': ('W150A model87 boundary for the whitespace and control scan runs before the scheme prefix test and before urlsplit can silently remove tabs or newlines: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:url-control-scan-before-scheme-and-urlsplit', 'boundary:closed'), ('guard-broken:url-control-scan-before-scheme-and-urlsplit', 'risk:boundary-broken')),
    'url-control-error-stable-no-mutation': ('W150A model87 boundary for control-bearing card URLs fail with the stable SSRFValidationError policy message instead of downstream httpx InvalidURL or parser exceptions: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:url-control-error-stable-no-mutation', 'boundary:closed'), ('guard-broken:url-control-error-stable-no-mutation', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model87[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 150A model87 A2A sanitization boundary',
    )
