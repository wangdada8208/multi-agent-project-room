"""Wave 149A model86 member connector and secure config-write bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main 6ca4600 (member connector and configWrite security boundaries).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave149a-member-connectors-configwrite-boundary'

CASE_ORDER = (
    'schema-unknown-keys',
    'schema-no-schema-normalized',
    'schema-email-list-bounded',
    'schema-email-address-shape',
    'schema-subject-bounded-control',
    'schema-body-bounded-control',
    'schema-account-shape',
    'gmailsend-action-exact',
    'gmailsend-params-revalidated',
    'gmailsend-account-exact',
    'gmailsend-credential-authrequired',
    'gmailsend-header-requestid-safe',
    'gmailsend-subject-rfc2047',
    'gmailsend-uncertain-no-retry',
    'registry-unbound-no-account-credentials',
    'registry-exact-account-only',
    'receipt-attachment-integrity',
    'calendar-busy-bounded-valid-sorted',
    'config-lstat-rejects-link-hardlink-large',
    'config-open-nofollow-fstat',
    'config-invalid-utf8-rejected',
    'config-temp-rename-fsync-private',
    'config-backup-rotation-private',
    'config-path-stays-in-root',
    'config-ancestor-symlink-rejected',
    'config-write-output-size-capped',
    'config-per-path-serialized',
    'mcp-connection-private-localhost',
    'writable-target-file-first-only',
    'install-whitelisted-symlink-before-edit',
    'server-name-strict-prefix',
    'json-parser-duplicate-depth-control',
    'yaml-control-duplicate-marker-reject',
    'toml-control-duplicate-marker-reject',
    'snippet-redaction-home-token',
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
    'schema-unknown-keys': ('W149A model86 boundary for gmail.send parameters use a whitelist and unknown keys are rejected before enqueueing execution: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-unknown-keys', 'boundary:closed'), ('guard-broken:schema-unknown-keys', 'risk:boundary-broken')),
    'schema-no-schema-normalized': ('W149A model86 boundary for write actions without an explicit schema are refused after scope normalization so case tricks cannot bypass validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-no-schema-normalized', 'boundary:closed'), ('guard-broken:schema-no-schema-normalized', 'risk:boundary-broken')),
    'schema-email-list-bounded': ('W149A model86 boundary for recipient lists are arrays bounded at twenty entries and every entry must pass the email shape validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-email-list-bounded', 'boundary:closed'), ('guard-broken:schema-email-list-bounded', 'risk:boundary-broken')),
    'schema-email-address-shape': ('W149A model86 boundary for email addresses are bounded visible strings matching the closed RFC5322 subset: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-email-address-shape', 'boundary:closed'), ('guard-broken:schema-email-address-shape', 'risk:boundary-broken')),
    'schema-subject-bounded-control': ('W149A model86 boundary for gmail subjects are one through two hundred characters and reject control characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-subject-bounded-control', 'boundary:closed'), ('guard-broken:schema-subject-bounded-control', 'risk:boundary-broken')),
    'schema-body-bounded-control': ('W149A model86 boundary for gmail bodies are nonempty, capped at thirty-two kibibytes, and reject controls other than real whitespace: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-body-bounded-control', 'boundary:closed'), ('guard-broken:schema-body-bounded-control', 'risk:boundary-broken')),
    'schema-account-shape': ('W149A model86 boundary for optional connector account ids match only the bounded alphanumeric dot underscore dash shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-account-shape', 'boundary:closed'), ('guard-broken:schema-account-shape', 'risk:boundary-broken')),
    'gmailsend-action-exact': ('W149A model86 boundary for the Gmail send connector executes only the exact gmail.send action: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-action-exact', 'boundary:closed'), ('guard-broken:gmailsend-action-exact', 'risk:boundary-broken')),
    'gmailsend-params-revalidated': ('W149A model86 boundary for execution revalidates the approved params against the schema immediately before any credential or network use: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-params-revalidated', 'boundary:closed'), ('guard-broken:gmailsend-params-revalidated', 'risk:boundary-broken')),
    'gmailsend-account-exact': ('W149A model86 boundary for the connector refuses a requested account unless it exactly equals the credential-bound account id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-account-exact', 'boundary:closed'), ('guard-broken:gmailsend-account-exact', 'risk:boundary-broken')),
    'gmailsend-credential-authrequired': ('W149A model86 boundary for missing or malformed Gmail credentials fail closed as auth_required before any send request: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-credential-authrequired', 'boundary:closed'), ('guard-broken:gmailsend-credential-authrequired', 'risk:boundary-broken')),
    'gmailsend-header-requestid-safe': ('W149A model86 boundary for the external request id header is emitted only when it is visible ASCII within one hundred twenty-eight characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-header-requestid-safe', 'boundary:closed'), ('guard-broken:gmailsend-header-requestid-safe', 'risk:boundary-broken')),
    'gmailsend-subject-rfc2047': ('W149A model86 boundary for subjects are always RFC2047 base64 encoded so header injection cannot be smuggled through Unicode text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-subject-rfc2047', 'boundary:closed'), ('guard-broken:gmailsend-subject-rfc2047', 'risk:boundary-broken')),
    'gmailsend-uncertain-no-retry': ('W149A model86 boundary for network errors, timeouts, ambiguous responses, and non-deterministic statuses become uncertain rather than being retried: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmailsend-uncertain-no-retry', 'boundary:closed'), ('guard-broken:gmailsend-uncertain-no-retry', 'risk:boundary-broken')),
    'registry-unbound-no-account-credentials': ('W149A model86 boundary for an unaccounted connector request never silently uses a connector bound to a concrete external account: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:registry-unbound-no-account-credentials', 'boundary:closed'), ('guard-broken:registry-unbound-no-account-credentials', 'risk:boundary-broken')),
    'registry-exact-account-only': ('W149A model86 boundary for an account-qualified connector request routes only to a connector whose account id is exactly equal: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:registry-exact-account-only', 'boundary:closed'), ('guard-broken:registry-exact-account-only', 'risk:boundary-broken')),
    'receipt-attachment-integrity': ('W149A model86 boundary for receipt attachments require bounded declared size, canonical base64url, matching byte length, and a SHA-256 digest: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:receipt-attachment-integrity', 'boundary:closed'), ('guard-broken:receipt-attachment-integrity', 'risk:boundary-broken')),
    'calendar-busy-bounded-valid-sorted': ('W149A model86 boundary for calendar free/busy responses are capped, malformed intervals are rejected, and surviving slots are canonicalized in sorted order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:calendar-busy-bounded-valid-sorted', 'boundary:closed'), ('guard-broken:calendar-busy-bounded-valid-sorted', 'risk:boundary-broken')),
    'config-lstat-rejects-link-hardlink-large': ('W149A model86 boundary for config targets are lstat-validated as regular single-link files within the one-mebibyte cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-lstat-rejects-link-hardlink-large', 'boundary:closed'), ('guard-broken:config-lstat-rejects-link-hardlink-large', 'risk:boundary-broken')),
    'config-open-nofollow-fstat': ('W149A model86 boundary for config reads use O_NOFOLLOW and then revalidate the opened file type, link count, and size: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-open-nofollow-fstat', 'boundary:closed'), ('guard-broken:config-open-nofollow-fstat', 'risk:boundary-broken')),
    'config-invalid-utf8-rejected': ('W149A model86 boundary for configuration bytes must decode as fatal UTF-8 or the write is refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-invalid-utf8-rejected', 'boundary:closed'), ('guard-broken:config-invalid-utf8-rejected', 'risk:boundary-broken')),
    'config-temp-rename-fsync-private': ('W149A model86 boundary for config writes use a same-directory exclusive temporary file, mode 0600, file fsync, atomic rename, and directory fsync: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-temp-rename-fsync-private', 'boundary:closed'), ('guard-broken:config-temp-rename-fsync-private', 'risk:boundary-broken')),
    'config-backup-rotation-private': ('W149A model86 boundary for config backups rotate through five safe regular files and are forced back to mode 0600: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-backup-rotation-private', 'boundary:closed'), ('guard-broken:config-backup-rotation-private', 'risk:boundary-broken')),
    'config-path-stays-in-root': ('W149A model86 boundary for a target whose resolved path escapes the whitelisted root is rejected before any ancestor is inspected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-path-stays-in-root', 'boundary:closed'), ('guard-broken:config-path-stays-in-root', 'risk:boundary-broken')),
    'config-ancestor-symlink-rejected': ('W149A model86 boundary for every existing ancestor inside the whitelisted root must be a real directory and never a symbolic link: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-ancestor-symlink-rejected', 'boundary:closed'), ('guard-broken:config-ancestor-symlink-rejected', 'risk:boundary-broken')),
    'config-write-output-size-capped': ('W149A model86 boundary for even a valid editor result is rejected when its replacement text exceeds the config size cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-write-output-size-capped', 'boundary:closed'), ('guard-broken:config-write-output-size-capped', 'risk:boundary-broken')),
    'config-per-path-serialized': ('W149A model86 boundary for atomic edits are serialized per resolved path so concurrent writers in this process cannot interleave rename sequences: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:config-per-path-serialized', 'boundary:closed'), ('guard-broken:config-per-path-serialized', 'risk:boundary-broken')),
    'mcp-connection-private-localhost': ('W149A model86 boundary for the MCP connection file must be a small private regular file with a hex token and a loopback /mcp URL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-connection-private-localhost', 'boundary:closed'), ('guard-broken:mcp-connection-private-localhost', 'risk:boundary-broken')),
    'writable-target-file-first-only': ('W149A model86 boundary for copy-only or non-file-first personal agents are refused before any config path is written: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writable-target-file-first-only', 'boundary:closed'), ('guard-broken:writable-target-file-first-only', 'risk:boundary-broken')),
    'install-whitelisted-symlink-before-edit': ('W149A model86 boundary for installation resolves the whitelisted target and checks symlinks before the atomic edit begins: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:install-whitelisted-symlink-before-edit', 'boundary:closed'), ('guard-broken:install-whitelisted-symlink-before-edit', 'risk:boundary-broken')),
    'server-name-strict-prefix': ('W149A model86 boundary for managed MCP server names derive only from a strict seat id and always carry the parlor- prefix: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:server-name-strict-prefix', 'boundary:closed'), ('guard-broken:server-name-strict-prefix', 'risk:boundary-broken')),
    'json-parser-duplicate-depth-control': ('W149A model86 boundary for JSON config parsing rejects excessive depth, duplicate object keys, and raw control characters in strings: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:json-parser-duplicate-depth-control', 'boundary:closed'), ('guard-broken:json-parser-duplicate-depth-control', 'risk:boundary-broken')),
    'yaml-control-duplicate-marker-reject': ('W149A model86 boundary for YAML config parsing rejects control characters, duplicate keys, ambiguous documents, and malformed managed markers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:yaml-control-duplicate-marker-reject', 'boundary:closed'), ('guard-broken:yaml-control-duplicate-marker-reject', 'risk:boundary-broken')),
    'toml-control-duplicate-marker-reject': ('W149A model86 boundary for TOML config parsing rejects control characters, duplicate tables or keys, and malformed managed markers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:toml-control-duplicate-marker-reject', 'boundary:closed'), ('guard-broken:toml-control-duplicate-marker-reject', 'risk:boundary-broken')),
    'snippet-redaction-home-token': ('W149A model86 boundary for rendered integration snippets cannot contain a real sixty-four hex digit token or a concrete home-directory path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:snippet-redaction-home-token', 'boundary:closed'), ('guard-broken:snippet-redaction-home-token', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model86[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 149A model86 member boundary',
    )
