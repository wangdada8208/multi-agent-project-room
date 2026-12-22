"""Wave 151A model88 CLI join environment and policy write bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main dfbb7cb (Wave 148D 80da5d7 member boundary hardening plus Wave 150A PR #451).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave151a-member148d-clijoin-policy-boundary'

CASE_ORDER = (
    'join-env-max-exact-64kib',
    'readenv-private-bounded-nofollow',
    'readenv-unsafe-read-fail-closed',
    'readenv-missing-file-empty-map',
    'readenv-parser-key-equals-value-shape',
    'writeenv-known-keys-before-extras',
    'writeenv-key-shape-closed',
    'writeenv-value-rejects-cr-lf-nul',
    'writeenv-validation-before-serialization',
    'writeenv-secure-atomic-write-path',
    'join-state-dir-prepared-before-read-write',
    'join-wallet-shape-gates-reuse',
    'join-invalid-wallet-regenerated',
    'join-db-key-generated-32-bytes',
    'join-xmtp-env-default-dev',
    'join-hub-origin-http-https-only',
    'join-hub-origin-no-credentials-path-query-fragment',
    'join-wait-poll-strict-integer-bounds',
    'join-proof-before-register-post',
    'join-poll-fresh-proof-before-get',
    'join-non200-reports-status-only',
    'join-incomplete-token-seat-fail-closed',
    'join-registration-envtextsafe-first',
    'join-registration-printable-ascii-max2048',
    'join-registration-validation-before-env-write',
    'join-invalid-registration-field-fail-closed',
    'join-sensitive-values-written-after-validation',
    'join-empty-group-deletes-env-key',
    'approved-scopes-array-only',
    'approved-scopes-strings-only',
    'approved-scope-nonempty-max64',
    'approved-scope-no-control-chars',
    'approved-scope-hard-forbidden-filtered',
    'approved-scope-count-slice128',
    'approved-scope-filter-chain-before-policy-write',
    'join-prior-policy-read-private-bounded',
    'join-existing-local-decision-wins',
    'join-new-scope-ask-then-secure-write',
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
    'join-env-max-exact-64kib': ('W151A model88 boundary for join reads existing dotenv state through an exact sixty-four KiB cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-env-max-exact-64kib', 'boundary:closed'), ('guard-broken:join-env-max-exact-64kib', 'risk:boundary-broken')),
    'readenv-private-bounded-nofollow': ('W151A model88 boundary for join dotenv reads require private permissions bounded size and no-follow semantics: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:readenv-private-bounded-nofollow', 'boundary:closed'), ('guard-broken:readenv-private-bounded-nofollow', 'risk:boundary-broken')),
    'readenv-unsafe-read-fail-closed': ('W151A model88 boundary for any unsafe join dotenv read collapses to the stable unsafe_join_env_file failure: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:readenv-unsafe-read-fail-closed', 'boundary:closed'), ('guard-broken:readenv-unsafe-read-fail-closed', 'risk:boundary-broken')),
    'readenv-missing-file-empty-map': ('W151A model88 boundary for a missing join dotenv file produces an empty variable map rather than fabricated state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:readenv-missing-file-empty-map', 'boundary:closed'), ('guard-broken:readenv-missing-file-empty-map', 'risk:boundary-broken')),
    'readenv-parser-key-equals-value-shape': ('W151A model88 boundary for join dotenv parsing keeps only nonempty key equals value lines and ignores comments or malformed lines: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:readenv-parser-key-equals-value-shape', 'boundary:closed'), ('guard-broken:readenv-parser-key-equals-value-shape', 'risk:boundary-broken')),
    'writeenv-known-keys-before-extras': ('W151A model88 boundary for join dotenv rewriting serializes the known XMTP HUB and MAPR keys before any inherited extras: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writeenv-known-keys-before-extras', 'boundary:closed'), ('guard-broken:writeenv-known-keys-before-extras', 'risk:boundary-broken')),
    'writeenv-key-shape-closed': ('W151A model88 boundary for join dotenv rewriting rejects keys outside the closed environment-variable name shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writeenv-key-shape-closed', 'boundary:closed'), ('guard-broken:writeenv-key-shape-closed', 'risk:boundary-broken')),
    'writeenv-value-rejects-cr-lf-nul': ('W151A model88 boundary for join dotenv rewriting rejects carriage-return newline and NUL bytes in every value: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writeenv-value-rejects-cr-lf-nul', 'boundary:closed'), ('guard-broken:writeenv-value-rejects-cr-lf-nul', 'risk:boundary-broken')),
    'writeenv-validation-before-serialization': ('W151A model88 boundary for join dotenv key and value validation completes before the replacement file content is serialized: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writeenv-validation-before-serialization', 'boundary:closed'), ('guard-broken:writeenv-validation-before-serialization', 'risk:boundary-broken')),
    'writeenv-secure-atomic-write-path': ('W151A model88 boundary for join dotenv content reaches the secure write wrapper rather than a direct file write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writeenv-secure-atomic-write-path', 'boundary:closed'), ('guard-broken:writeenv-secure-atomic-write-path', 'risk:boundary-broken')),
    'join-state-dir-prepared-before-read-write': ('W151A model88 boundary for join prepares the user state directory before reading or writing dotenv and policy state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-state-dir-prepared-before-read-write', 'boundary:closed'), ('guard-broken:join-state-dir-prepared-before-read-write', 'risk:boundary-broken')),
    'join-wallet-shape-gates-reuse': ('W151A model88 boundary for an existing join wallet key is reusable only when it matches the exact sixty-four-hex private-key shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-wallet-shape-gates-reuse', 'boundary:closed'), ('guard-broken:join-wallet-shape-gates-reuse', 'risk:boundary-broken')),
    'join-invalid-wallet-regenerated': ('W151A model88 boundary for a missing or malformed join wallet key is replaced with a freshly generated key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-invalid-wallet-regenerated', 'boundary:closed'), ('guard-broken:join-invalid-wallet-regenerated', 'risk:boundary-broken')),
    'join-db-key-generated-32-bytes': ('W151A model88 boundary for a missing XMTP database encryption key is generated from thirty-two random bytes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-db-key-generated-32-bytes', 'boundary:closed'), ('guard-broken:join-db-key-generated-32-bytes', 'risk:boundary-broken')),
    'join-xmtp-env-default-dev': ('W151A model88 boundary for join supplies dev as the XMTP environment default when no value exists: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-xmtp-env-default-dev', 'boundary:closed'), ('guard-broken:join-xmtp-env-default-dev', 'risk:boundary-broken')),
    'join-hub-origin-http-https-only': ('W151A model88 boundary for join hub origins are limited to HTTP or HTTPS URLs: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-hub-origin-http-https-only', 'boundary:closed'), ('guard-broken:join-hub-origin-http-https-only', 'risk:boundary-broken')),
    'join-hub-origin-no-credentials-path-query-fragment': ('W151A model88 boundary for join hub origins reject credentials non-root paths queries and fragments: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-hub-origin-no-credentials-path-query-fragment', 'boundary:closed'), ('guard-broken:join-hub-origin-no-credentials-path-query-fragment', 'risk:boundary-broken')),
    'join-wait-poll-strict-integer-bounds': ('W151A model88 boundary for join wait and poll flags are strict decimal integers inside their documented bounds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-wait-poll-strict-integer-bounds', 'boundary:closed'), ('guard-broken:join-wait-poll-strict-integer-bounds', 'risk:boundary-broken')),
    'join-proof-before-register-post': ('W151A model88 boundary for join obtains a fresh signed proof before the initial agent-register POST: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-proof-before-register-post', 'boundary:closed'), ('guard-broken:join-proof-before-register-post', 'risk:boundary-broken')),
    'join-poll-fresh-proof-before-get': ('W151A model88 boundary for every pending join poll obtains a fresh signed proof before the agent-register GET: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-poll-fresh-proof-before-get', 'boundary:closed'), ('guard-broken:join-poll-fresh-proof-before-get', 'risk:boundary-broken')),
    'join-non200-reports-status-only': ('W151A model88 boundary for a non-200 join registration response reports only the HTTP status rather than echoing response body data: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-non200-reports-status-only', 'boundary:closed'), ('guard-broken:join-non200-reports-status-only', 'risk:boundary-broken')),
    'join-incomplete-token-seat-fail-closed': ('W151A model88 boundary for join fails closed when a successful registration lacks the agent token or seat id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-incomplete-token-seat-fail-closed', 'boundary:closed'), ('guard-broken:join-incomplete-token-seat-fail-closed', 'risk:boundary-broken')),
    'join-registration-envtextsafe-first': ('W151A model88 boundary for join registration hub token seat room and group values must first pass CR LF NUL rejection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-registration-envtextsafe-first', 'boundary:closed'), ('guard-broken:join-registration-envtextsafe-first', 'risk:boundary-broken')),
    'join-registration-printable-ascii-max2048': ('W151A model88 boundary for join registration token seat room and group values are bounded to 2048 visible ASCII characters with whitespace and controls excluded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-registration-printable-ascii-max2048', 'boundary:closed'), ('guard-broken:join-registration-printable-ascii-max2048', 'risk:boundary-broken')),
    'join-registration-validation-before-env-write': ('W151A model88 boundary for join registration field validation completes before token seat room or group values can be written to dotenv: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-registration-validation-before-env-write', 'boundary:closed'), ('guard-broken:join-registration-validation-before-env-write', 'risk:boundary-broken')),
    'join-invalid-registration-field-fail-closed': ('W151A model88 boundary for an over-long or non-printable join registration field returns invalid_registration_field before dotenv or policy writes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-invalid-registration-field-fail-closed', 'boundary:closed'), ('guard-broken:join-invalid-registration-field-fail-closed', 'risk:boundary-broken')),
    'join-sensitive-values-written-after-validation': ('W151A model88 boundary for join writes hub and agent credential fields only after the registration boundary checks complete: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-sensitive-values-written-after-validation', 'boundary:closed'), ('guard-broken:join-sensitive-values-written-after-validation', 'risk:boundary-broken')),
    'join-empty-group-deletes-env-key': ('W151A model88 boundary for an absent join XMTP group removes the stale dotenv group key instead of preserving or blanking it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-empty-group-deletes-env-key', 'boundary:closed'), ('guard-broken:join-empty-group-deletes-env-key', 'risk:boundary-broken')),
    'approved-scopes-array-only': ('W151A model88 boundary for join treats a non-array approved_scopes response as an empty scope list: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scopes-array-only', 'boundary:closed'), ('guard-broken:approved-scopes-array-only', 'risk:boundary-broken')),
    'approved-scopes-strings-only': ('W151A model88 boundary for join drops every non-string approved_scopes entry before policy writing: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scopes-strings-only', 'boundary:closed'), ('guard-broken:approved-scopes-strings-only', 'risk:boundary-broken')),
    'approved-scope-nonempty-max64': ('W151A model88 boundary for join approved scopes must be nonempty and at most sixty-four characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scope-nonempty-max64', 'boundary:closed'), ('guard-broken:approved-scope-nonempty-max64', 'risk:boundary-broken')),
    'approved-scope-no-control-chars': ('W151A model88 boundary for join approved scopes reject ASCII control and DEL characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scope-no-control-chars', 'boundary:closed'), ('guard-broken:approved-scope-no-control-chars', 'risk:boundary-broken')),
    'approved-scope-hard-forbidden-filtered': ('W151A model88 boundary for join approved scopes remove hard-forbidden scopes before they can become local policy suggestions: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scope-hard-forbidden-filtered', 'boundary:closed'), ('guard-broken:approved-scope-hard-forbidden-filtered', 'risk:boundary-broken')),
    'approved-scope-count-slice128': ('W151A model88 boundary for join approved scope suggestions are sliced to at most one hundred twenty-eight entries: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scope-count-slice128', 'boundary:closed'), ('guard-broken:approved-scope-count-slice128', 'risk:boundary-broken')),
    'approved-scope-filter-chain-before-policy-write': ('W151A model88 boundary for the complete approved scope type length charset hard-forbidden and count filter chain finishes before policy.json is written: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approved-scope-filter-chain-before-policy-write', 'boundary:closed'), ('guard-broken:approved-scope-filter-chain-before-policy-write', 'risk:boundary-broken')),
    'join-prior-policy-read-private-bounded': ('W151A model88 boundary for an existing join policy file is read through the same private bounded no-follow state-file path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-prior-policy-read-private-bounded', 'boundary:closed'), ('guard-broken:join-prior-policy-read-private-bounded', 'risk:boundary-broken')),
    'join-existing-local-decision-wins': ('W151A model88 boundary for an existing local policy decision is never overwritten by a server-approved scope suggestion: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-existing-local-decision-wins', 'boundary:closed'), ('guard-broken:join-existing-local-decision-wins', 'risk:boundary-broken')),
    'join-new-scope-ask-then-secure-write': ('W151A model88 boundary for new approved scopes enter policy only as ask suggestions before the secure policy.json write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-new-scope-ask-then-secure-write', 'boundary:closed'), ('guard-broken:join-new-scope-ask-then-secure-write', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model88[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 151A model88 CLI join policy boundary',
    )
