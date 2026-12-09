"""Model 69 — wave122d member cli recovery boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave122d-member-cli-recovery-boundary'

CASE_ORDER = ('cli-valueless-flag-rejected', 'cli-duplicate-flag-rejected', 'cli-cap-repeat-merged-explicitly', 'cli-safe-reason-closed', 'join-env-nofollow-private-bounded', 'join-env-write-keys-values-closed', 'join-wait-poll-strict-decimal-bounds', 'join-hub-origin-closed-root', 'join-wallet-key-exact-or-regenerated', 'join-fresh-nonce-each-poll', 'join-failure-no-response-body-echo', 'secure-write-directory-no-symlink', 'secure-write-private-mode-enforced', 'secure-write-serialized-per-path', 'secure-write-fsync-rename-dirsync', 'secure-read-nofollow-fstat-private', 'diagnostic-userinfo-query-redacted', 'diagnostic-env-secret-home-redacted', 'bridge-numeric-strict-decimal', 'stream-success-onstarted-once')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'cli-valueless-flag-rejected': ('approval-sensitive CLI flags cannot arrive without values', ('guard:cli-valueless-flag-rejected', 'boundary:closed'), ('guard-broken:cli-valueless-flag-rejected', 'risk:valueless-flag-creates-approval')),
    'cli-duplicate-flag-rejected': ('duplicated non-capability CLI flags fail before command execution', ('guard:cli-duplicate-flag-rejected', 'boundary:closed'), ('guard-broken:cli-duplicate-flag-rejected', 'risk:conflicting-approval-inputs-accepted')),
    'cli-cap-repeat-merged-explicitly': ('only the cap flag repeats by explicit comma merging rather than accidental overwrite', ('guard:cli-cap-repeat-merged-explicitly', 'boundary:closed'), ('guard-broken:cli-cap-repeat-merged-explicitly', 'risk:capability-scope-lost-or-duplicated')),
    'cli-safe-reason-closed': ('machine-facing CLI errors expose only the closed safe reason grammar', ('guard:cli-safe-reason-closed', 'boundary:closed'), ('guard-broken:cli-safe-reason-closed', 'risk:secret-or-path-leaks-in-cli-error')),
    'join-env-nofollow-private-bounded': ('join reads .env only as a bounded private no-follow state file', ('guard:join-env-nofollow-private-bounded', 'boundary:closed'), ('guard-broken:join-env-nofollow-private-bounded', 'risk:symlinked-env-identity-trusted')),
    'join-env-write-keys-values-closed': ('rewritten environment keys and values must satisfy the closed no-newline no-NUL grammar', ('guard:join-env-write-keys-values-closed', 'boundary:closed'), ('guard-broken:join-env-write-keys-values-closed', 'risk:env-injection-or-corrupt-identity-file')),
    'join-wait-poll-strict-decimal-bounds': ('join wait and poll values use strict decimal grammar and closed numeric bounds', ('guard:join-wait-poll-strict-decimal-bounds', 'boundary:closed'), ('guard-broken:join-wait-poll-strict-decimal-bounds', 'risk:numeric-parser-confusion')),
    'join-hub-origin-closed-root': ('join accepts only credential-free root HTTP or HTTPS Hub origins', ('guard:join-hub-origin-closed-root', 'boundary:closed'), ('guard-broken:join-hub-origin-closed-root', 'risk:hub-origin-confusion-or-credential-leak')),
    'join-wallet-key-exact-or-regenerated': ('an existing wallet key must exactly match the private-key shape or is replaced with a generated key', ('guard:join-wallet-key-exact-or-regenerated', 'boundary:closed'), ('guard-broken:join-wallet-key-exact-or-regenerated', 'risk:malformed-identity-reused')),
    'join-fresh-nonce-each-poll': ('every pending approval poll obtains a fresh signed nonce', ('guard:join-fresh-nonce-each-poll', 'boundary:closed'), ('guard-broken:join-fresh-nonce-each-poll', 'risk:replayed-approval-poll')),
    'join-failure-no-response-body-echo': ('join registration failure reports only the HTTP status and never echoes the Hub response body', ('guard:join-failure-no-response-body-echo', 'boundary:closed'), ('guard-broken:join-failure-no-response-body-echo', 'risk:server-error-reflects-secret-input')),
    'secure-write-directory-no-symlink': ('secure state writes reject a symlinked or non-directory final write directory', ('guard:secure-write-directory-no-symlink', 'boundary:closed'), ('guard-broken:secure-write-directory-no-symlink', 'risk:state-write-escapes-directory')),
    'secure-write-private-mode-enforced': ('state write directories are tightened to 0700 or rejected when group or world writable', ('guard:secure-write-private-mode-enforced', 'boundary:closed'), ('guard-broken:secure-write-private-mode-enforced', 'risk:state-directory-permissions-too-open')),
    'secure-write-serialized-per-path': ('writes to the same resolved state path are serialized through one promise chain', ('guard:secure-write-serialized-per-path', 'boundary:closed'), ('guard-broken:secure-write-serialized-per-path', 'risk:interleaved-state-write-corruption')),
    'secure-write-fsync-rename-dirsync': ('secure writes fsync file content before atomic publication and fsync the directory after publication', ('guard:secure-write-fsync-rename-dirsync', 'boundary:closed'), ('guard-broken:secure-write-fsync-rename-dirsync', 'risk:crash-loss-or-torn-state-file')),
    'secure-read-nofollow-fstat-private': ('private state reads use no-follow open then fstat regular-file size and permission checks', ('guard:secure-read-nofollow-fstat-private', 'boundary:closed'), ('guard-broken:secure-read-nofollow-fstat-private', 'risk:state-read-follows-symlink-or-device')),
    'diagnostic-userinfo-query-redacted': ('diagnostic URL redaction removes both query secrets and userinfo credentials', ('guard:diagnostic-userinfo-query-redacted', 'boundary:closed'), ('guard-broken:diagnostic-userinfo-query-redacted', 'risk:credential-leaks-in-diagnostic-log')),
    'diagnostic-env-secret-home-redacted': ('environment secret values are replaced longest-first and the home path is collapsed in diagnostics', ('guard:diagnostic-env-secret-home-redacted', 'boundary:closed'), ('guard-broken:diagnostic-env-secret-home-redacted', 'risk:env-secret-or-home-path-leaks')),
    'bridge-numeric-strict-decimal': ('bridge poll and wait flags use strict decimal digits plus safe integer bounds', ('guard:bridge-numeric-strict-decimal', 'boundary:closed'), ('guard-broken:bridge-numeric-strict-decimal', 'risk:numeric-flag-parser-confusion')),
    'stream-success-onstarted-once': ('only one successful stream start invokes recovery synchronization exactly once before the stable timer arms', ('guard:stream-success-onstarted-once', 'boundary:closed'), ('guard-broken:stream-success-onstarted-once', 'risk:duplicate-or-missing-recovery-sync')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model69[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 126A production boundary",
    )
