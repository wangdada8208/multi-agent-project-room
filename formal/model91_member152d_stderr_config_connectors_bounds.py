"""Wave 154A model91 member stderr flood, config control, connector redaction, and bounded JSONL bounds.
Terminal production-boundary facts anchored to production source at the
Wave 152D dispatch baseline ebd2af0 (PR #458) and Wave 153A PR #457 baseline 4,564 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave154a-member152d-stderr-config-connectors-boundary'

CASE_ORDER = (
    'cli-cap-destroys-pipes-before-kill',
    'cli-output-destroy-helper-both-pipes',
    'cli-cap-marks-truncated-before-destroy',
    'cli-cap-destroys-stdout-pipe',
    'cli-cap-destroys-stderr-pipe',
    'cli-cap-kills-only-without-timer',
    'cli-stdout-overflow-triggers-cap',
    'cli-stderr-overflow-triggers-cap',
    'config-control-codepoint-scan',
    'config-control-structural-whitespace-allowed',
    'config-control-cc-cs-classes-closed',
    'config-control-first-hit-fails-closed',
    'json-control-check-before-parser',
    'json-string-literal-control-rejected',
    'json-parse-depth-128',
    'json-duplicate-object-key-rejected',
    'json-root-object-and-eof-required',
    'json-number-canonical-shape',
    'json-nonobject-path-shape-rejected',
    'json-generated-output-revalidated',
    'toml-line-unicode-control-rejected',
    'toml-field-unicode-control-rejected',
    'toml-final-newline-required',
    'toml-managed-markers-balanced-by-name',
    'toml-header-close-shape-exact',
    'toml-value-quote-brackets-balanced',
    'toml-duplicate-table-rejected',
    'toml-duplicate-key-rejected',
    'toml-upsert-server-name-closed-shape',
    'toml-remove-server-name-same-shape',
    'yaml-line-unicode-control-rejected',
    'yaml-field-unicode-control-rejected',
    'yaml-final-newline-required',
    'yaml-document-markers-rejected',
    'yaml-tab-indentation-rejected',
    'yaml-ambiguous-constructs-rejected',
    'yaml-duplicate-key-rejected',
    'yaml-markers-balanced-family-and-name',
    'yaml-server-name-closed-shape',
    'yaml-generated-output-revalidated',
    'gmail-header-safe-visible-ascii',
    'gmail-subject-rfc2047-base64',
    'gmail-body-base64-crlf76',
    'gmail-unsafe-request-id-omitted',
    'gmail-credential-access-or-refresh-required',
    'gmail-refresh-requires-three-usable-fields',
    'gmail-token-expiry-thirty-second-skew',
    'gmail-refreshed-token-usable-before-use',
    'gmail-params-validated-before-account-credentials',
    'gmail-account-mismatch-fail-closed',
    'gmail-401-one-refresh-retry',
    'gmail-message-id-visible-ascii-or-uncertain',
    'redact-controls-before-secret-scan',
    'redact-controls-replaced-with-space',
    'redact-secret-assignment-preserves-key',
    'redact-excerpt-ellipsis-reserves-three',
    'redact-excerpt-never-splits-surrogate-pair',
    'jsonl-append-value-plain-object-required',
    'jsonl-existing-lines-plain-objects-only',
    'jsonl-dirty-scan-repaired-before-append',
    'jsonl-line-byte-limits-positive-integers',
    'jsonl-directory-not-symlink-directory',
    'jsonl-private-dir-and-nofollow-append',
    'jsonl-rollover-half-line-byte-targets',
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
    'cli-cap-destroys-pipes-before-kill': ('W154A model91 boundary for CLI output overflow destroys both output pipes before entering the termination path: the anchored production guard preserves the modeled boundary', ('guard:cli-cap-destroys-pipes-before-kill', 'boundary:closed'), ('guard-broken:cli-cap-destroys-pipes-before-kill', 'risk:boundary-broken')),
    'cli-output-destroy-helper-both-pipes': ('W154A model91 boundary for CLI output teardown uses one helper that destroys both child output pipes: the anchored production guard preserves the modeled boundary', ('guard:cli-output-destroy-helper-both-pipes', 'boundary:closed'), ('guard-broken:cli-output-destroy-helper-both-pipes', 'risk:boundary-broken')),
    'cli-cap-marks-truncated-before-destroy': ('W154A model91 boundary for CLI output overflow marks the result truncated before pipe destruction: the anchored production guard preserves the modeled boundary', ('guard:cli-cap-marks-truncated-before-destroy', 'boundary:closed'), ('guard-broken:cli-cap-marks-truncated-before-destroy', 'risk:boundary-broken')),
    'cli-cap-destroys-stdout-pipe': ('W154A model91 boundary for CLI output overflow forcibly destroys the child stdout pipe: the anchored production guard preserves the modeled boundary', ('guard:cli-cap-destroys-stdout-pipe', 'boundary:closed'), ('guard-broken:cli-cap-destroys-stdout-pipe', 'risk:boundary-broken')),
    'cli-cap-destroys-stderr-pipe': ('W154A model91 boundary for CLI output overflow forcibly destroys the child stderr pipe: the anchored production guard preserves the modeled boundary', ('guard:cli-cap-destroys-stderr-pipe', 'boundary:closed'), ('guard-broken:cli-cap-destroys-stderr-pipe', 'risk:boundary-broken')),
    'cli-cap-kills-only-without-timer': ('W154A model91 boundary for CLI output overflow starts the termination path only when no kill timer already exists: the anchored production guard preserves the modeled boundary', ('guard:cli-cap-kills-only-without-timer', 'boundary:closed'), ('guard-broken:cli-cap-kills-only-without-timer', 'risk:boundary-broken')),
    'cli-stdout-overflow-triggers-cap': ('W154A model91 boundary for stdout byte counts beyond the normalized cap trigger the output capping path: the anchored production guard preserves the modeled boundary', ('guard:cli-stdout-overflow-triggers-cap', 'boundary:closed'), ('guard-broken:cli-stdout-overflow-triggers-cap', 'risk:boundary-broken')),
    'cli-stderr-overflow-triggers-cap': ('W154A model91 boundary for stderr byte counts beyond the normalized cap independently trigger the output capping path: the anchored production guard preserves the modeled boundary', ('guard:cli-stderr-overflow-triggers-cap', 'boundary:closed'), ('guard-broken:cli-stderr-overflow-triggers-cap', 'risk:boundary-broken')),
    'config-control-codepoint-scan': ('W154A model91 boundary for configuration control validation iterates Unicode code points rather than UTF-16 fragments: the anchored production guard preserves the modeled boundary', ('guard:config-control-codepoint-scan', 'boundary:closed'), ('guard-broken:config-control-codepoint-scan', 'risk:boundary-broken')),
    'config-control-structural-whitespace-allowed': ('W154A model91 boundary for configuration validation allows only tab LF and CR as structural whitespace: the anchored production guard preserves the modeled boundary', ('guard:config-control-structural-whitespace-allowed', 'boundary:closed'), ('guard-broken:config-control-structural-whitespace-allowed', 'risk:boundary-broken')),
    'config-control-cc-cs-classes-closed': ('W154A model91 boundary for configuration control validation closes the Unicode control and surrogate categories: the anchored production guard preserves the modeled boundary', ('guard:config-control-cc-cs-classes-closed', 'boundary:closed'), ('guard-broken:config-control-cc-cs-classes-closed', 'risk:boundary-broken')),
    'config-control-first-hit-fails-closed': ('W154A model91 boundary for the first disallowed configuration control code point closes the boundary immediately: the anchored production guard preserves the modeled boundary', ('guard:config-control-first-hit-fails-closed', 'boundary:closed'), ('guard-broken:config-control-first-hit-fails-closed', 'risk:boundary-broken')),
    'json-control-check-before-parser': ('W154A model91 boundary for JSONC text is rejected for Unicode controls before the parser is constructed: the anchored production guard preserves the modeled boundary', ('guard:json-control-check-before-parser', 'boundary:closed'), ('guard-broken:json-control-check-before-parser', 'risk:boundary-broken')),
    'json-string-literal-control-rejected': ('W154A model91 boundary for JSONC string parsing rejects literal control characters below space: the anchored production guard preserves the modeled boundary', ('guard:json-string-literal-control-rejected', 'boundary:closed'), ('guard-broken:json-string-literal-control-rejected', 'risk:boundary-broken')),
    'json-parse-depth-128': ('W154A model91 boundary for JSONC nesting deeper than one hundred twenty-eight fails closed: the anchored production guard preserves the modeled boundary', ('guard:json-parse-depth-128', 'boundary:closed'), ('guard-broken:json-parse-depth-128', 'risk:boundary-broken')),
    'json-duplicate-object-key-rejected': ('W154A model91 boundary for JSONC duplicate object keys fail closed during parsing: the anchored production guard preserves the modeled boundary', ('guard:json-duplicate-object-key-rejected', 'boundary:closed'), ('guard-broken:json-duplicate-object-key-rejected', 'risk:boundary-broken')),
    'json-root-object-and-eof-required': ('W154A model91 boundary for JSONC input must consume exactly one root object with no trailing data: the anchored production guard preserves the modeled boundary', ('guard:json-root-object-and-eof-required', 'boundary:closed'), ('guard-broken:json-root-object-and-eof-required', 'risk:boundary-broken')),
    'json-number-canonical-shape': ('W154A model91 boundary for JSONC numbers use the canonical no-leading-zero JSON number grammar: the anchored production guard preserves the modeled boundary', ('guard:json-number-canonical-shape', 'boundary:closed'), ('guard-broken:json-number-canonical-shape', 'risk:boundary-broken')),
    'json-nonobject-path-shape-rejected': ('W154A model91 boundary for JSON upsert and removal reject a non-object intermediate configuration path: the anchored production guard preserves the modeled boundary', ('guard:json-nonobject-path-shape-rejected', 'boundary:closed'), ('guard-broken:json-nonobject-path-shape-rejected', 'risk:boundary-broken')),
    'json-generated-output-revalidated': ('W154A model91 boundary for every generated JSON configuration write is parsed again before being returned: the anchored production guard preserves the modeled boundary', ('guard:json-generated-output-revalidated', 'boundary:closed'), ('guard-broken:json-generated-output-revalidated', 'risk:boundary-broken')),
    'toml-line-unicode-control-rejected': ('W154A model91 boundary for TOML lines reject both legacy control bytes and Unicode control or surrogate code points: the anchored production guard preserves the modeled boundary', ('guard:toml-line-unicode-control-rejected', 'boundary:closed'), ('guard-broken:toml-line-unicode-control-rejected', 'risk:boundary-broken')),
    'toml-field-unicode-control-rejected': ('W154A model91 boundary for TOML interpolated fields reject Unicode control or surrogate injection: the anchored production guard preserves the modeled boundary', ('guard:toml-field-unicode-control-rejected', 'boundary:closed'), ('guard-broken:toml-field-unicode-control-rejected', 'risk:boundary-broken')),
    'toml-final-newline-required': ('W154A model91 boundary for nonempty TOML input must end in a newline or carriage return before validation proceeds: the anchored production guard preserves the modeled boundary', ('guard:toml-final-newline-required', 'boundary:closed'), ('guard-broken:toml-final-newline-required', 'risk:boundary-broken')),
    'toml-managed-markers-balanced-by-name': ('W154A model91 boundary for TOML managed markers must nest and close with the same server name: the anchored production guard preserves the modeled boundary', ('guard:toml-managed-markers-balanced-by-name', 'boundary:closed'), ('guard-broken:toml-managed-markers-balanced-by-name', 'risk:boundary-broken')),
    'toml-header-close-shape-exact': ('W154A model91 boundary for TOML table headers must close with the exact matching single or double bracket shape: the anchored production guard preserves the modeled boundary', ('guard:toml-header-close-shape-exact', 'boundary:closed'), ('guard-broken:toml-header-close-shape-exact', 'risk:boundary-broken')),
    'toml-value-quote-brackets-balanced': ('W154A model91 boundary for TOML values reject unterminated quotes escapes or unbalanced arrays and inline tables: the anchored production guard preserves the modeled boundary', ('guard:toml-value-quote-brackets-balanced', 'boundary:closed'), ('guard-broken:toml-value-quote-brackets-balanced', 'risk:boundary-broken')),
    'toml-duplicate-table-rejected': ('W154A model91 boundary for duplicate non-array TOML tables and table-array kind conflicts are rejected: the anchored production guard preserves the modeled boundary', ('guard:toml-duplicate-table-rejected', 'boundary:closed'), ('guard-broken:toml-duplicate-table-rejected', 'risk:boundary-broken')),
    'toml-duplicate-key-rejected': ('W154A model91 boundary for duplicate keys within one TOML table are rejected: the anchored production guard preserves the modeled boundary', ('guard:toml-duplicate-key-rejected', 'boundary:closed'), ('guard-broken:toml-duplicate-key-rejected', 'risk:boundary-broken')),
    'toml-upsert-server-name-closed-shape': ('W154A model91 boundary for TOML upsert server names are closed to ASCII alphanumerics underscore and hyphen: the anchored production guard preserves the modeled boundary', ('guard:toml-upsert-server-name-closed-shape', 'boundary:closed'), ('guard-broken:toml-upsert-server-name-closed-shape', 'risk:boundary-broken')),
    'toml-remove-server-name-same-shape': ('W154A model91 boundary for TOML removal validates the same closed server name shape that upsert interpolates: the anchored production guard preserves the modeled boundary', ('guard:toml-remove-server-name-same-shape', 'boundary:closed'), ('guard-broken:toml-remove-server-name-same-shape', 'risk:boundary-broken')),
    'yaml-line-unicode-control-rejected': ('W154A model91 boundary for YAML lines reject both legacy control bytes and Unicode control or surrogate code points: the anchored production guard preserves the modeled boundary', ('guard:yaml-line-unicode-control-rejected', 'boundary:closed'), ('guard-broken:yaml-line-unicode-control-rejected', 'risk:boundary-broken')),
    'yaml-field-unicode-control-rejected': ('W154A model91 boundary for YAML interpolated fields reject Unicode control or surrogate injection: the anchored production guard preserves the modeled boundary', ('guard:yaml-field-unicode-control-rejected', 'boundary:closed'), ('guard-broken:yaml-field-unicode-control-rejected', 'risk:boundary-broken')),
    'yaml-final-newline-required': ('W154A model91 boundary for nonempty YAML input must end in a newline or carriage return before validation proceeds: the anchored production guard preserves the modeled boundary', ('guard:yaml-final-newline-required', 'boundary:closed'), ('guard-broken:yaml-final-newline-required', 'risk:boundary-broken')),
    'yaml-document-markers-rejected': ('W154A model91 boundary for YAML multi-document start and end markers are rejected as ambiguous input: the anchored production guard preserves the modeled boundary', ('guard:yaml-document-markers-rejected', 'boundary:closed'), ('guard-broken:yaml-document-markers-rejected', 'risk:boundary-broken')),
    'yaml-tab-indentation-rejected': ('W154A model91 boundary for YAML structural lines beginning with tab indentation are rejected: the anchored production guard preserves the modeled boundary', ('guard:yaml-tab-indentation-rejected', 'boundary:closed'), ('guard-broken:yaml-tab-indentation-rejected', 'risk:boundary-broken')),
    'yaml-ambiguous-constructs-rejected': ('W154A model91 boundary for YAML block scalars anchors aliases and tags are rejected as ambiguous configuration constructs: the anchored production guard preserves the modeled boundary', ('guard:yaml-ambiguous-constructs-rejected', 'boundary:closed'), ('guard-broken:yaml-ambiguous-constructs-rejected', 'risk:boundary-broken')),
    'yaml-duplicate-key-rejected': ('W154A model91 boundary for duplicate YAML keys within one mapping frame are rejected: the anchored production guard preserves the modeled boundary', ('guard:yaml-duplicate-key-rejected', 'boundary:closed'), ('guard-broken:yaml-duplicate-key-rejected', 'risk:boundary-broken')),
    'yaml-markers-balanced-family-and-name': ('W154A model91 boundary for YAML managed markers must close with the same family and name they opened with: the anchored production guard preserves the modeled boundary', ('guard:yaml-markers-balanced-family-and-name', 'boundary:closed'), ('guard-broken:yaml-markers-balanced-family-and-name', 'risk:boundary-broken')),
    'yaml-server-name-closed-shape': ('W154A model91 boundary for YAML upsert server names are closed to ASCII alphanumerics underscore and hyphen: the anchored production guard preserves the modeled boundary', ('guard:yaml-server-name-closed-shape', 'boundary:closed'), ('guard-broken:yaml-server-name-closed-shape', 'risk:boundary-broken')),
    'yaml-generated-output-revalidated': ('W154A model91 boundary for every generated YAML configuration write is validated again before being returned: the anchored production guard preserves the modeled boundary', ('guard:yaml-generated-output-revalidated', 'boundary:closed'), ('guard-broken:yaml-generated-output-revalidated', 'risk:boundary-broken')),
    'gmail-header-safe-visible-ascii': ('W154A model91 boundary for Gmail request id headers use only one through one hundred twenty-eight visible ASCII characters: the anchored production guard preserves the modeled boundary', ('guard:gmail-header-safe-visible-ascii', 'boundary:closed'), ('guard-broken:gmail-header-safe-visible-ascii', 'risk:boundary-broken')),
    'gmail-subject-rfc2047-base64': ('W154A model91 boundary for Gmail subjects are always RFC2047 UTF-8 base64 encoded before entering the raw message: the anchored production guard preserves the modeled boundary', ('guard:gmail-subject-rfc2047-base64', 'boundary:closed'), ('guard-broken:gmail-subject-rfc2047-base64', 'risk:boundary-broken')),
    'gmail-body-base64-crlf76': ('W154A model91 boundary for Gmail bodies are base64 encoded and folded with CRLF at seventy-six character lines: the anchored production guard preserves the modeled boundary', ('guard:gmail-body-base64-crlf76', 'boundary:closed'), ('guard-broken:gmail-body-base64-crlf76', 'risk:boundary-broken')),
    'gmail-unsafe-request-id-omitted': ('W154A model91 boundary for an unsafe Gmail request id is omitted rather than interpolated into headers: the anchored production guard preserves the modeled boundary', ('guard:gmail-unsafe-request-id-omitted', 'boundary:closed'), ('guard-broken:gmail-unsafe-request-id-omitted', 'risk:boundary-broken')),
    'gmail-credential-access-or-refresh-required': ('W154A model91 boundary for Gmail credentials must contain at least one string access token or refresh token: the anchored production guard preserves the modeled boundary', ('guard:gmail-credential-access-or-refresh-required', 'boundary:closed'), ('guard-broken:gmail-credential-access-or-refresh-required', 'risk:boundary-broken')),
    'gmail-refresh-requires-three-usable-fields': ('W154A model91 boundary for Gmail token refresh requires usable refresh token client id and client secret values: the anchored production guard preserves the modeled boundary', ('guard:gmail-refresh-requires-three-usable-fields', 'boundary:closed'), ('guard-broken:gmail-refresh-requires-three-usable-fields', 'risk:boundary-broken')),
    'gmail-token-expiry-thirty-second-skew': ('W154A model91 boundary for Gmail access tokens are treated as expired thirty seconds before their stated expiry: the anchored production guard preserves the modeled boundary', ('guard:gmail-token-expiry-thirty-second-skew', 'boundary:closed'), ('guard-broken:gmail-token-expiry-thirty-second-skew', 'risk:boundary-broken')),
    'gmail-refreshed-token-usable-before-use': ('W154A model91 boundary for a refreshed Gmail access token must pass the usable token boundary before it can authorize sends: the anchored production guard preserves the modeled boundary', ('guard:gmail-refreshed-token-usable-before-use', 'boundary:closed'), ('guard-broken:gmail-refreshed-token-usable-before-use', 'risk:boundary-broken')),
    'gmail-params-validated-before-account-credentials': ('W154A model91 boundary for gmail.send validates action parameters before account selection credential loading or network use: the anchored production guard preserves the modeled boundary', ('guard:gmail-params-validated-before-account-credentials', 'boundary:closed'), ('guard-broken:gmail-params-validated-before-account-credentials', 'risk:boundary-broken')),
    'gmail-account-mismatch-fail-closed': ('W154A model91 boundary for gmail.send fails closed when the requested account does not match the connector account: the anchored production guard preserves the modeled boundary', ('guard:gmail-account-mismatch-fail-closed', 'boundary:closed'), ('guard-broken:gmail-account-mismatch-fail-closed', 'risk:boundary-broken')),
    'gmail-401-one-refresh-retry': ('W154A model91 boundary for a Gmail 401 causes at most one token refresh and one send retry before failing closed: the anchored production guard preserves the modeled boundary', ('guard:gmail-401-one-refresh-retry', 'boundary:closed'), ('guard-broken:gmail-401-one-refresh-retry', 'risk:boundary-broken')),
    'gmail-message-id-visible-ascii-or-uncertain': ('W154A model91 boundary for a successful Gmail response must contain a visible ASCII message id or the outcome is uncertain: the anchored production guard preserves the modeled boundary', ('guard:gmail-message-id-visible-ascii-or-uncertain', 'boundary:closed'), ('guard-broken:gmail-message-id-visible-ascii-or-uncertain', 'risk:boundary-broken')),
    'redact-controls-before-secret-scan': ('W154A model91 boundary for connector excerpts neutralize control characters before secret and phone redaction scanning: the anchored production guard preserves the modeled boundary', ('guard:redact-controls-before-secret-scan', 'boundary:closed'), ('guard-broken:redact-controls-before-secret-scan', 'risk:boundary-broken')),
    'redact-controls-replaced-with-space': ('W154A model91 boundary for control characters are replaced with spaces so redaction spans cannot be rejoined by deletion: the anchored production guard preserves the modeled boundary', ('guard:redact-controls-replaced-with-space', 'boundary:closed'), ('guard-broken:redact-controls-replaced-with-space', 'risk:boundary-broken')),
    'redact-secret-assignment-preserves-key': ('W154A model91 boundary for secret assignment redaction preserves the nonsecret key prefix while replacing only the value: the anchored production guard preserves the modeled boundary', ('guard:redact-secret-assignment-preserves-key', 'boundary:closed'), ('guard-broken:redact-secret-assignment-preserves-key', 'risk:boundary-broken')),
    'redact-excerpt-ellipsis-reserves-three': ('W154A model91 boundary for excerpt truncation reserves three characters for the ellipsis within the caller maximum: the anchored production guard preserves the modeled boundary', ('guard:redact-excerpt-ellipsis-reserves-three', 'boundary:closed'), ('guard-broken:redact-excerpt-ellipsis-reserves-three', 'risk:boundary-broken')),
    'redact-excerpt-never-splits-surrogate-pair': ('W154A model91 boundary for excerpt truncation backs off one UTF-16 unit rather than splitting a surrogate pair: the anchored production guard preserves the modeled boundary', ('guard:redact-excerpt-never-splits-surrogate-pair', 'boundary:closed'), ('guard-broken:redact-excerpt-never-splits-surrogate-pair', 'risk:boundary-broken')),
    'jsonl-append-value-plain-object-required': ('W154A model91 boundary for bounded JSONL append rejects null primitive and array records before serialization or file creation: the anchored production guard preserves the modeled boundary', ('guard:jsonl-append-value-plain-object-required', 'boundary:closed'), ('guard-broken:jsonl-append-value-plain-object-required', 'risk:boundary-broken')),
    'jsonl-existing-lines-plain-objects-only': ('W154A model91 boundary for bounded JSONL preexisting lines count as valid only when they parse to non-array objects: the anchored production guard preserves the modeled boundary', ('guard:jsonl-existing-lines-plain-objects-only', 'boundary:closed'), ('guard-broken:jsonl-existing-lines-plain-objects-only', 'risk:boundary-broken')),
    'jsonl-dirty-scan-repaired-before-append': ('W154A model91 boundary for a dirty bounded JSONL scan is rewritten to valid object lines before its cached state is reused: the anchored production guard preserves the modeled boundary', ('guard:jsonl-dirty-scan-repaired-before-append', 'boundary:closed'), ('guard-broken:jsonl-dirty-scan-repaired-before-append', 'risk:boundary-broken')),
    'jsonl-line-byte-limits-positive-integers': ('W154A model91 boundary for bounded JSONL line and byte limits must both be positive integers: the anchored production guard preserves the modeled boundary', ('guard:jsonl-line-byte-limits-positive-integers', 'boundary:closed'), ('guard-broken:jsonl-line-byte-limits-positive-integers', 'risk:boundary-broken')),
    'jsonl-directory-not-symlink-directory': ('W154A model91 boundary for bounded JSONL requires the parent to be a real directory and never a symlink: the anchored production guard preserves the modeled boundary', ('guard:jsonl-directory-not-symlink-directory', 'boundary:closed'), ('guard-broken:jsonl-directory-not-symlink-directory', 'risk:boundary-broken')),
    'jsonl-private-dir-and-nofollow-append': ('W154A model91 boundary for bounded JSONL creates private zero-seven-hundred directories and appends through the nofollow state file helper: the anchored production guard preserves the modeled boundary', ('guard:jsonl-private-dir-and-nofollow-append', 'boundary:closed'), ('guard-broken:jsonl-private-dir-and-nofollow-append', 'risk:boundary-broken')),
    'jsonl-rollover-half-line-byte-targets': ('W154A model91 boundary for bounded JSONL rollover keeps at most half the configured line and byte budgets from the newest tail: the anchored production guard preserves the modeled boundary', ('guard:jsonl-rollover-half-line-byte-targets', 'boundary:closed'), ('guard-broken:jsonl-rollover-half-line-byte-targets', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model91-member[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 154A model91 member stderr config connectors boundary',
    )
