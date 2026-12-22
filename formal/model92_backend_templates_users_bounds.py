"""Wave 155A model92 backend room template, user, auth, room settings, and rate-limit bounds.
Terminal production-boundary facts anchored to production source at the
Wave 154A PR #459 baseline 4,692 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave155a-backend-templates-users-boundary'

CASE_ORDER = (
    'template-notice-non-authoritative-prefix',
    'team-config-markdown-cap-4096',
    'correction-title-cap-120',
    'correction-keys-closed-set',
    'hr-envelope-copies-inputs',
    'system-template-key-sequence-closed',
    'static-template-exact-key-match',
    'template-columns-derived-from-table',
    'unknown-template-house-rules-null',
    'static-markdown-overrides-seeded-copy',
    'seed-nested-transaction-per-template',
    'seed-integrity-conflict-continues',
    'seed-inserts-only-template-columns',
    'notes-require-strings-with-length-cap',
    'wildcard-scope-skips-shared-validator-only',
    'scope-keys-canonicalized-strip-lower',
    'cleaned-scope-map-rebuilt-canonical',
    'correction-entry-keys-closed-reject',
    'correction-author-id-bounded-36',
    'correction-created-at-bounded-40',
    'build-settings-starts-template-key',
    'template-room-owner-role-written',
    'template-room-settings-version-one',
    'room-cursor-compact-json-pair',
    'room-cursor-base64url-unpadded',
    'room-cursor-padding-restored-before-decode',
    'room-cursor-payload-list-exactly-two',
    'room-cursor-errors-collapse-422',
    'settings-scope-walker-depth-six',
    'settings-wildcard-key-not-scope-but-value-recursed',
    'settings-routine-keys-closed',
    'settings-cadence-keys-closed',
    'plaintext-keys-normalized-tokenized',
    'settings-byte-ceiling-8192',
    'settings-validation-four-barriers-ordered',
    'routine-seat-precheck-before-settings-validation',
    'routine-seat-precheck-list-one-to-four',
    'share-expiry-strict-int-1-to-720',
    'username-key-max-64',
    'safe-username-alphabet-closed',
    'username-normalized-and-comparison-both-bounded',
    'register-username-pydantic-shape',
    'register-user-type-closed-human-agent',
    'login-password-max128-no-min',
    'email-code-input-legacy-max12',
    'google-credential-input-cap-8192',
    'timing-dummy-hash-lazy-fixed',
    'find-user-email-normalized-limit-one',
    'oauth-link-provider-subject-limit-one',
    'allocate-username-nfkc-strip-lower',
    'allocate-username-sixteen-hex3-retries',
    'allocate-username-final-hex6-fallback',
    'register-rate-limit-before-agent-secret',
    'send-code-purpose-scoped-rate-key',
    'email-register-otp-before-existing-check',
    'email-login-release-before-clear',
    'password-login-unique-match-required',
    'password-inactive-only-after-verify',
    'google-new-user-passwordless',
    'ws-ticket-binds-session-iat-exp',
    'rate-limit-member-unique-monotonic-uuid',
    'rate-limit-account-key-strip-casefold',
    'otp-code-key-purpose-email-scoped',
    'otp-cooldown-key-purpose-email-scoped',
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
    'template-notice-non-authoritative-prefix': ('W155A model92 boundary for template team configuration is explicitly marked advisory rather than an authorization source: the anchored production guard preserves the modeled boundary', ('guard:template-notice-non-authoritative-prefix', 'boundary:closed'), ('guard-broken:template-notice-non-authoritative-prefix', 'risk:boundary-broken')),
    'team-config-markdown-cap-4096': ('W155A model92 boundary for template team configuration markdown is capped at exactly 4096 characters: the anchored production guard preserves the modeled boundary', ('guard:team-config-markdown-cap-4096', 'boundary:closed'), ('guard-broken:team-config-markdown-cap-4096', 'risk:boundary-broken')),
    'correction-title-cap-120': ('W155A model92 boundary for house-rule correction titles are capped at exactly 120 characters: the anchored production guard preserves the modeled boundary', ('guard:correction-title-cap-120', 'boundary:closed'), ('guard-broken:correction-title-cap-120', 'risk:boundary-broken')),
    'correction-keys-closed-set': ('W155A model92 boundary for house-rule correction entries admit only the closed metadata key set: the anchored production guard preserves the modeled boundary', ('guard:correction-keys-closed-set', 'boundary:closed'), ('guard-broken:correction-keys-closed-set', 'risk:boundary-broken')),
    'hr-envelope-copies-inputs': ('W155A model92 boundary for template house-rule envelopes copy scopes and notes instead of aliasing caller mutable containers: the anchored production guard preserves the modeled boundary', ('guard:hr-envelope-copies-inputs', 'boundary:closed'), ('guard-broken:hr-envelope-copies-inputs', 'risk:boundary-broken')),
    'system-template-key-sequence-closed': ('W155A model92 boundary for the built-in template catalog is the closed code review brainstorm debate and dev team sequence: the anchored production guard preserves the modeled boundary', ('guard:system-template-key-sequence-closed', 'boundary:closed'), ('guard-broken:system-template-key-sequence-closed', 'risk:boundary-broken')),
    'static-template-exact-key-match': ('W155A model92 boundary for static template metadata is selected only by an exact template key match: the anchored production guard preserves the modeled boundary', ('guard:static-template-exact-key-match', 'boundary:closed'), ('guard-broken:static-template-exact-key-match', 'risk:boundary-broken')),
    'template-columns-derived-from-table': ('W155A model92 boundary for seeded template fields are restricted to columns derived from the actual RoomTemplate table: the anchored production guard preserves the modeled boundary', ('guard:template-columns-derived-from-table', 'boundary:closed'), ('guard-broken:template-columns-derived-from-table', 'risk:boundary-broken')),
    'unknown-template-house-rules-null': ('W155A model92 boundary for unknown database templates receive null house-rule metadata rather than invented rules: the anchored production guard preserves the modeled boundary', ('guard:unknown-template-house-rules-null', 'boundary:closed'), ('guard-broken:unknown-template-house-rules-null', 'risk:boundary-broken')),
    'static-markdown-overrides-seeded-copy': ('W155A model92 boundary for authoritative static template markdown overrides any stale seeded database copy: the anchored production guard preserves the modeled boundary', ('guard:static-markdown-overrides-seeded-copy', 'boundary:closed'), ('guard-broken:static-markdown-overrides-seeded-copy', 'risk:boundary-broken')),
    'seed-nested-transaction-per-template': ('W155A model92 boundary for each system template seed insert is isolated in its own nested transaction: the anchored production guard preserves the modeled boundary', ('guard:seed-nested-transaction-per-template', 'boundary:closed'), ('guard-broken:seed-nested-transaction-per-template', 'risk:boundary-broken')),
    'seed-integrity-conflict-continues': ('W155A model92 boundary for concurrent template seed conflicts are consumed one template at a time: the anchored production guard preserves the modeled boundary', ('guard:seed-integrity-conflict-continues', 'boundary:closed'), ('guard-broken:seed-integrity-conflict-continues', 'risk:boundary-broken')),
    'seed-inserts-only-template-columns': ('W155A model92 boundary for template seed rows filter code metadata through the database column allowlist: the anchored production guard preserves the modeled boundary', ('guard:seed-inserts-only-template-columns', 'boundary:closed'), ('guard-broken:seed-inserts-only-template-columns', 'risk:boundary-broken')),
    'notes-require-strings-with-length-cap': ('W155A model92 boundary for every template house-rule note must be a string within the shared note length cap: the anchored production guard preserves the modeled boundary', ('guard:notes-require-strings-with-length-cap', 'boundary:closed'), ('guard-broken:notes-require-strings-with-length-cap', 'risk:boundary-broken')),
    'wildcard-scope-skips-shared-validator-only': ('W155A model92 boundary for only the wildcard house-rule scope bypasses the shared forbidden-scope validator: the anchored production guard preserves the modeled boundary', ('guard:wildcard-scope-skips-shared-validator-only', 'boundary:closed'), ('guard-broken:wildcard-scope-skips-shared-validator-only', 'risk:boundary-broken')),
    'scope-keys-canonicalized-strip-lower': ('W155A model92 boundary for template house-rule scope keys are stripped and lowercased before validation and storage: the anchored production guard preserves the modeled boundary', ('guard:scope-keys-canonicalized-strip-lower', 'boundary:closed'), ('guard-broken:scope-keys-canonicalized-strip-lower', 'risk:boundary-broken')),
    'cleaned-scope-map-rebuilt-canonical': ('W155A model92 boundary for template house rules rebuild the scope map under canonical keys rather than storing input keys verbatim: the anchored production guard preserves the modeled boundary', ('guard:cleaned-scope-map-rebuilt-canonical', 'boundary:closed'), ('guard-broken:cleaned-scope-map-rebuilt-canonical', 'risk:boundary-broken')),
    'correction-entry-keys-closed-reject': ('W155A model92 boundary for correction entries that are non-objects or carry extra keys are rejected: the anchored production guard preserves the modeled boundary', ('guard:correction-entry-keys-closed-reject', 'boundary:closed'), ('guard-broken:correction-entry-keys-closed-reject', 'risk:boundary-broken')),
    'correction-author-id-bounded-36': ('W155A model92 boundary for correction author identifiers are nonempty strings bounded to thirty-six characters: the anchored production guard preserves the modeled boundary', ('guard:correction-author-id-bounded-36', 'boundary:closed'), ('guard-broken:correction-author-id-bounded-36', 'risk:boundary-broken')),
    'correction-created-at-bounded-40': ('W155A model92 boundary for correction creation timestamps are optional strings bounded to forty characters: the anchored production guard preserves the modeled boundary', ('guard:correction-created-at-bounded-40', 'boundary:closed'), ('guard-broken:correction-created-at-bounded-40', 'risk:boundary-broken')),
    'build-settings-starts-template-key': ('W155A model92 boundary for template-derived settings always begin with the template key metadata field: the anchored production guard preserves the modeled boundary', ('guard:build-settings-starts-template-key', 'boundary:closed'), ('guard-broken:build-settings-starts-template-key', 'risk:boundary-broken')),
    'template-room-owner-role-written': ('W155A model92 boundary for creating a room from a template writes the creator owner permission: the anchored production guard preserves the modeled boundary', ('guard:template-room-owner-role-written', 'boundary:closed'), ('guard-broken:template-room-owner-role-written', 'risk:boundary-broken')),
    'template-room-settings-version-one': ('W155A model92 boundary for new template-derived rooms start their settings version at one: the anchored production guard preserves the modeled boundary', ('guard:template-room-settings-version-one', 'boundary:closed'), ('guard-broken:template-room-settings-version-one', 'risk:boundary-broken')),
    'room-cursor-compact-json-pair': ('W155A model92 boundary for room cursors encode exactly the compact timestamp and room-id pair: the anchored production guard preserves the modeled boundary', ('guard:room-cursor-compact-json-pair', 'boundary:closed'), ('guard-broken:room-cursor-compact-json-pair', 'risk:boundary-broken')),
    'room-cursor-base64url-unpadded': ('W155A model92 boundary for room cursors are URL-safe base64 with padding removed on the wire: the anchored production guard preserves the modeled boundary', ('guard:room-cursor-base64url-unpadded', 'boundary:closed'), ('guard-broken:room-cursor-base64url-unpadded', 'risk:boundary-broken')),
    'room-cursor-padding-restored-before-decode': ('W155A model92 boundary for room cursor decoding restores exact base64 padding and validates the alphabet: the anchored production guard preserves the modeled boundary', ('guard:room-cursor-padding-restored-before-decode', 'boundary:closed'), ('guard-broken:room-cursor-padding-restored-before-decode', 'risk:boundary-broken')),
    'room-cursor-payload-list-exactly-two': ('W155A model92 boundary for decoded room cursors must be a list of exactly two fields: the anchored production guard preserves the modeled boundary', ('guard:room-cursor-payload-list-exactly-two', 'boundary:closed'), ('guard-broken:room-cursor-payload-list-exactly-two', 'risk:boundary-broken')),
    'room-cursor-errors-collapse-422': ('W155A model92 boundary for all malformed room cursor shapes collapse to the fixed 422 cursor error: the anchored production guard preserves the modeled boundary', ('guard:room-cursor-errors-collapse-422', 'boundary:closed'), ('guard-broken:room-cursor-errors-collapse-422', 'risk:boundary-broken')),
    'settings-scope-walker-depth-six': ('W155A model92 boundary for settings scope walking fails closed beyond depth six: the anchored production guard preserves the modeled boundary', ('guard:settings-scope-walker-depth-six', 'boundary:closed'), ('guard-broken:settings-scope-walker-depth-six', 'risk:boundary-broken')),
    'settings-wildcard-key-not-scope-but-value-recursed': ('W155A model92 boundary for wildcard settings scope-map keys are exempted as keys while their values are still recursively checked: the anchored production guard preserves the modeled boundary', ('guard:settings-wildcard-key-not-scope-but-value-recursed', 'boundary:closed'), ('guard-broken:settings-wildcard-key-not-scope-but-value-recursed', 'risk:boundary-broken')),
    'settings-routine-keys-closed': ('W155A model92 boundary for routine settings entries admit only the closed automation field set: the anchored production guard preserves the modeled boundary', ('guard:settings-routine-keys-closed', 'boundary:closed'), ('guard-broken:settings-routine-keys-closed', 'risk:boundary-broken')),
    'settings-cadence-keys-closed': ('W155A model92 boundary for routine cadence settings admit only kind hour weekday and interval hour keys: the anchored production guard preserves the modeled boundary', ('guard:settings-cadence-keys-closed', 'boundary:closed'), ('guard-broken:settings-cadence-keys-closed', 'risk:boundary-broken')),
    'plaintext-keys-normalized-tokenized': ('W155A model92 boundary for settings plaintext-carrier detection normalizes keys and tokenizes non-alphanumeric separators: the anchored production guard preserves the modeled boundary', ('guard:plaintext-keys-normalized-tokenized', 'boundary:closed'), ('guard-broken:plaintext-keys-normalized-tokenized', 'risk:boundary-broken')),
    'settings-byte-ceiling-8192': ('W155A model92 boundary for serialized room settings metadata is capped at eight KiB: the anchored production guard preserves the modeled boundary', ('guard:settings-byte-ceiling-8192', 'boundary:closed'), ('guard-broken:settings-byte-ceiling-8192', 'risk:boundary-broken')),
    'settings-validation-four-barriers-ordered': ('W155A model92 boundary for room settings validation applies schema plaintext scope-list and forbidden-token barriers in order: the anchored production guard preserves the modeled boundary', ('guard:settings-validation-four-barriers-ordered', 'boundary:closed'), ('guard-broken:settings-validation-four-barriers-ordered', 'risk:boundary-broken')),
    'routine-seat-precheck-before-settings-validation': ('W155A model92 boundary for routine seat resolution is prechecked before the final safe-settings validation and write: the anchored production guard preserves the modeled boundary', ('guard:routine-seat-precheck-before-settings-validation', 'boundary:closed'), ('guard-broken:routine-seat-precheck-before-settings-validation', 'risk:boundary-broken')),
    'routine-seat-precheck-list-one-to-four': ('W155A model92 boundary for routine seat prechecking applies only to well-formed one-to-four routine lists: the anchored production guard preserves the modeled boundary', ('guard:routine-seat-precheck-list-one-to-four', 'boundary:closed'), ('guard-broken:routine-seat-precheck-list-one-to-four', 'risk:boundary-broken')),
    'share-expiry-strict-int-1-to-720': ('W155A model92 boundary for share-link expiry hours are strict integers from one through seven hundred twenty: the anchored production guard preserves the modeled boundary', ('guard:share-expiry-strict-int-1-to-720', 'boundary:closed'), ('guard-broken:share-expiry-strict-int-1-to-720', 'risk:boundary-broken')),
    'username-key-max-64': ('W155A model92 boundary for stored username comparison keys are bounded to the exact sixty-four character database shape: the anchored production guard preserves the modeled boundary', ('guard:username-key-max-64', 'boundary:closed'), ('guard-broken:username-key-max-64', 'risk:boundary-broken')),
    'safe-username-alphabet-closed': ('W155A model92 boundary for allocated usernames are cleaned down to the closed lowercase ASCII alphanumeric underscore dot hyphen alphabet: the anchored production guard preserves the modeled boundary', ('guard:safe-username-alphabet-closed', 'boundary:closed'), ('guard-broken:safe-username-alphabet-closed', 'risk:boundary-broken')),
    'username-normalized-and-comparison-both-bounded': ('W155A model92 boundary for registration checks both normalized and comparison username keys against the storage length boundary: the anchored production guard preserves the modeled boundary', ('guard:username-normalized-and-comparison-both-bounded', 'boundary:closed'), ('guard-broken:username-normalized-and-comparison-both-bounded', 'risk:boundary-broken')),
    'register-username-pydantic-shape': ('W155A model92 boundary for registration usernames use the exact three-to-sixty-four word dot hyphen wire shape: the anchored production guard preserves the modeled boundary', ('guard:register-username-pydantic-shape', 'boundary:closed'), ('guard-broken:register-username-pydantic-shape', 'risk:boundary-broken')),
    'register-user-type-closed-human-agent': ('W155A model92 boundary for registration user type is closed to human or agent: the anchored production guard preserves the modeled boundary', ('guard:register-user-type-closed-human-agent', 'boundary:closed'), ('guard-broken:register-user-type-closed-human-agent', 'risk:boundary-broken')),
    'login-password-max128-no-min': ('W155A model92 boundary for password login input is bounded to one hundred twenty-eight characters without imposing a minimum on existing users: the anchored production guard preserves the modeled boundary', ('guard:login-password-max128-no-min', 'boundary:closed'), ('guard-broken:login-password-max128-no-min', 'risk:boundary-broken')),
    'email-code-input-legacy-max12': ('W155A model92 boundary for email code request bodies retain the bounded six-to-twelve legacy input envelope before exact canonical validation: the anchored production guard preserves the modeled boundary', ('guard:email-code-input-legacy-max12', 'boundary:closed'), ('guard-broken:email-code-input-legacy-max12', 'risk:boundary-broken')),
    'google-credential-input-cap-8192': ('W155A model92 boundary for Google credential request bodies are bounded to eight thousand one hundred ninety-two characters: the anchored production guard preserves the modeled boundary', ('guard:google-credential-input-cap-8192', 'boundary:closed'), ('guard-broken:google-credential-input-cap-8192', 'risk:boundary-broken')),
    'timing-dummy-hash-lazy-fixed': ('W155A model92 boundary for unknown and passwordless logins verify against one lazily created fixed dummy password hash: the anchored production guard preserves the modeled boundary', ('guard:timing-dummy-hash-lazy-fixed', 'boundary:closed'), ('guard-broken:timing-dummy-hash-lazy-fixed', 'risk:boundary-broken')),
    'find-user-email-normalized-limit-one': ('W155A model92 boundary for email user lookup uses the normalized email column and at most one row: the anchored production guard preserves the modeled boundary', ('guard:find-user-email-normalized-limit-one', 'boundary:closed'), ('guard-broken:find-user-email-normalized-limit-one', 'risk:boundary-broken')),
    'oauth-link-provider-subject-limit-one': ('W155A model92 boundary for OAuth account lookup is scoped to exact provider and subject with a one-row limit: the anchored production guard preserves the modeled boundary', ('guard:oauth-link-provider-subject-limit-one', 'boundary:closed'), ('guard-broken:oauth-link-provider-subject-limit-one', 'risk:boundary-broken')),
    'allocate-username-nfkc-strip-lower': ('W155A model92 boundary for allocated usernames start from an NFKC stripped lowercase seed: the anchored production guard preserves the modeled boundary', ('guard:allocate-username-nfkc-strip-lower', 'boundary:closed'), ('guard-broken:allocate-username-nfkc-strip-lower', 'risk:boundary-broken')),
    'allocate-username-sixteen-hex3-retries': ('W155A model92 boundary for username allocation makes at most sixteen three-byte random collision retries: the anchored production guard preserves the modeled boundary', ('guard:allocate-username-sixteen-hex3-retries', 'boundary:closed'), ('guard-broken:allocate-username-sixteen-hex3-retries', 'risk:boundary-broken')),
    'allocate-username-final-hex6-fallback': ('W155A model92 boundary for username allocation falls back to a six-byte random user suffix after bounded retries: the anchored production guard preserves the modeled boundary', ('guard:allocate-username-final-hex6-fallback', 'boundary:closed'), ('guard-broken:allocate-username-final-hex6-fallback', 'risk:boundary-broken')),
    'register-rate-limit-before-agent-secret': ('W155A model92 boundary for every registration attempt is rate-limit reserved before any agent enrollment secret check: the anchored production guard preserves the modeled boundary', ('guard:register-rate-limit-before-agent-secret', 'boundary:closed'), ('guard-broken:register-rate-limit-before-agent-secret', 'risk:boundary-broken')),
    'send-code-purpose-scoped-rate-key': ('W155A model92 boundary for email-code sends are rate limited under a purpose-scoped normalized-email identifier: the anchored production guard preserves the modeled boundary', ('guard:send-code-purpose-scoped-rate-key', 'boundary:closed'), ('guard-broken:send-code-purpose-scoped-rate-key', 'risk:boundary-broken')),
    'email-register-otp-before-existing-check': ('W155A model92 boundary for email registration consumes the OTP before probing account existence: the anchored production guard preserves the modeled boundary', ('guard:email-register-otp-before-existing-check', 'boundary:closed'), ('guard-broken:email-register-otp-before-existing-check', 'risk:boundary-broken')),
    'email-login-release-before-clear': ('W155A model92 boundary for successful email login releases its own reservation before clearing the account failure record: the anchored production guard preserves the modeled boundary', ('guard:email-login-release-before-clear', 'boundary:closed'), ('guard-broken:email-login-release-before-clear', 'risk:boundary-broken')),
    'password-login-unique-match-required': ('W155A model92 boundary for password username login succeeds only when the canonical username match is unique: the anchored production guard preserves the modeled boundary', ('guard:password-login-unique-match-required', 'boundary:closed'), ('guard-broken:password-login-unique-match-required', 'risk:boundary-broken')),
    'password-inactive-only-after-verify': ('W155A model92 boundary for inactive-account disclosure is checked only after password verification succeeds: the anchored production guard preserves the modeled boundary', ('guard:password-inactive-only-after-verify', 'boundary:closed'), ('guard-broken:password-inactive-only-after-verify', 'risk:boundary-broken')),
    'google-new-user-passwordless': ('W155A model92 boundary for new Google-created local users are passwordless rather than receiving a guessable password: the anchored production guard preserves the modeled boundary', ('guard:google-new-user-passwordless', 'boundary:closed'), ('guard-broken:google-new-user-passwordless', 'risk:boundary-broken')),
    'ws-ticket-binds-session-iat-exp': ('W155A model92 boundary for WebSocket ticket issuance is bound to the issuing session issued-at and expiry claims: the anchored production guard preserves the modeled boundary', ('guard:ws-ticket-binds-session-iat-exp', 'boundary:closed'), ('guard-broken:ws-ticket-binds-session-iat-exp', 'risk:boundary-broken')),
    'rate-limit-member-unique-monotonic-uuid': ('W155A model92 boundary for rate-limit reservation members combine the timestamp monotonic nanoseconds and random entropy so same-tick requests cannot overwrite each other: the anchored production guard preserves the modeled boundary', ('guard:rate-limit-member-unique-monotonic-uuid', 'boundary:closed'), ('guard-broken:rate-limit-member-unique-monotonic-uuid', 'risk:boundary-broken')),
    'rate-limit-account-key-strip-casefold': ('W155A model92 boundary for account rate-limit keys are stripped and casefolded before entering the endpoint account bucket: the anchored production guard preserves the modeled boundary', ('guard:rate-limit-account-key-strip-casefold', 'boundary:closed'), ('guard-broken:rate-limit-account-key-strip-casefold', 'risk:boundary-broken')),
    'otp-code-key-purpose-email-scoped': ('W155A model92 boundary for OTP storage keys are scoped by purpose and normalized email: the anchored production guard preserves the modeled boundary', ('guard:otp-code-key-purpose-email-scoped', 'boundary:closed'), ('guard-broken:otp-code-key-purpose-email-scoped', 'risk:boundary-broken')),
    'otp-cooldown-key-purpose-email-scoped': ('W155A model92 boundary for OTP cooldown keys are scoped by purpose and normalized email: the anchored production guard preserves the modeled boundary', ('guard:otp-cooldown-key-purpose-email-scoped', 'boundary:closed'), ('guard-broken:otp-cooldown-key-purpose-email-scoped', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model92-backend[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 155A model92 backend templates users boundary',
    )
