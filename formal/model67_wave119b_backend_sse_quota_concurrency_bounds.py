"""Model 67 — Wave 119B backend SSE global quota concurrency and recovery boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave119b-backend-sse-quota-concurrency-boundary'

CASE_ORDER = ('quota-timing-finite-positive', 'quota-renew-shorter-than-lease', 'quota-timing-caps-exact', 'quota-active-session-transaction-rejected', 'quota-timeout-wraps-transaction', 'quota-autocommit-rejected', 'quota-postgres-read-committed', 'quota-postgres-lock-statement-timeouts', 'quota-advisory-lock-before-clock', 'quota-sqlite-busy-timeout-before-immediate', 'quota-sqlite-timezone-required', 'quota-unsupported-dialect-fails-closed', 'quota-errors-hide-sql-fail-closed', 'quota-acquire-sweeps-before-count', 'quota-counts-unexpired-inside-lock', 'quota-caps-64-4-exact', 'quota-lease-id-server-uuid4', 'quota-expiry-server-now-plus-ttl', 'quota-return-after-commit', 'quota-metadata-id-shape-closed', 'quota-lease-id-canonical-uuid4', 'quota-bind-scoped-unexpired-rowcount', 'quota-renew-expiry-owner-gated', 'quota-release-owner-scoped-rowcount', 'quota-sweep-strict-bounded-deterministic')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'quota-timing-finite-positive': ('quota timing configuration rejects nonfinite and nonpositive values', ('finite-positive-required', 'invalid-timing-rejected'), ('nan-or-negative-accepted', 'lease-never-expires')),
    'quota-renew-shorter-than-lease': ('the renewal interval must remain strictly shorter than the lease TTL', ('renew<lease', 'invalid-config-rejected'), ('renew>=lease', 'expiry-before-renewal')),
    'quota-timing-caps-exact': ('quota lease and transaction timing cannot exceed their documented upper caps', ('lease<=86400', 'db-timeout<=30'), ('oversized-timing-accepted', 'cleanup-stalls-or-leases-pin-capacity')),
    'quota-active-session-transaction-rejected': ('quota operations refuse a session already carrying another transaction', ('in-transaction', 'quota-unavailable-before-touch'), ('foreign-transaction-reused', 'business-work-commit-confused')),
    'quota-timeout-wraps-transaction': ('the database timeout wraps transaction begin lock acquisition and quota mutation', ('asyncio-timeout', 'db-begin-inside'), ('unbounded-lock-wait', 'worker-cancellation-stalls')),
    'quota-autocommit-rejected': ('virtual autocommit connections are rejected before quota mutation', ('autocommit-detected', 'quota-unavailable'), ('autocommit-used', 'advisory-lock-not-transactional')),
    'quota-postgres-read-committed': ('PostgreSQL quota transactions require exactly READ COMMITTED isolation', ('read-committed-required', 'otherwise-unavailable'), ('weak-or-stale-isolation', 'count-after-lock-untrustworthy')),
    'quota-postgres-lock-statement-timeouts': ('PostgreSQL quota transactions install bounded lock and statement timeouts', ('lock-timeout-set', 'statement-timeout-set', 'ms-derived-from-db-timeout'), ('no-local-timeouts', 'quota-lock-wait-unbounded')),
    'quota-advisory-lock-before-clock': ('PostgreSQL quota capacity reads use the fixed advisory transaction lock before sampling the clock', ('fixed-advisory-key', 'clock-after-lock'), ('clock-before-lock', 'stale-capacity-snapshot')),
    'quota-sqlite-busy-timeout-before-immediate': ('SQLite fallback configures bounded busy waiting before BEGIN IMMEDIATE serialization', ('busy-timeout-ms', 'begin-immediate-after'), ('begin-before-busy-setting', 'writer-thread-waits-unbounded')),
    'quota-sqlite-timezone-required': ('SQLite quota clocks must produce timezone-aware datetimes normalized to UTC', ('tzinfo-required', 'utc-normalized'), ('naive-clock-accepted', 'lease-comparison-corrupt')),
    'quota-unsupported-dialect-fails-closed': ('unsupported database dialects fail closed instead of using an unserialized local path', ('unknown-dialect', 'quota-unavailable'), ('unknown-dialect', 'unserialized-quota-accepted')),
    'quota-errors-hide-sql-fail-closed': ('SQLAlchemy and timeout failures collapse to QuotaUnavailable without chaining internal details', ('sql-or-timeout', 'quota-unavailable-from-none'), ('internal-error-propagates', 'dsn-sql-or-id-leaks')),
    'quota-acquire-sweeps-before-count': ('acquire deletes expired leases inside the serialized transaction before counting capacity', ('delete-expired', 'then-count-active'), ('count-before-delete', 'expired-leases-block-new-streams')),
    'quota-counts-unexpired-inside-lock': ('capacity counts include only unexpired rows inside the same serialized transaction', ('count-total-and-user', 'expires-at-gt-now'), ('count-includes-expired', 'ghost-capacity')),
    'quota-caps-64-4-exact': ('admission rejects at sixty-four total streams or four streams for one authenticated user', ('cap-total:64', 'cap-user:4'), ('cap-missing-or-widened', 'resource-exhaustion')),
    'quota-lease-id-server-uuid4': ('new lease capabilities are fresh server-generated UUID4 values', ('uuid4-server-generated', 'client-cannot-choose-lease'), ('client-or-predictable-lease-id', 'lease-capability-forged')),
    'quota-expiry-server-now-plus-ttl': ('new lease expiry derives from the post-lock server clock plus exactly the configured TTL', ('server-now', 'plus-configured-ttl'), ('client-or-stale-time', 'lease-lifetime-corrupt')),
    'quota-return-after-commit': ('an acquired lease object returns only after the insertion transaction has committed', ('insert-inside-transaction', 'return-after-commit'), ('uncommitted-lease-exposed', 'rollback-creates-orphan-capability')),
    'quota-metadata-id-shape-closed': ('user task and hub quota metadata use the closed ASCII identifier grammar before storage', ('closed-id-regex', 'validated-before-write'), ('arbitrary-metadata', 'log-or-sql-shape-confusion')),
    'quota-lease-id-canonical-uuid4': ('quota lease ids accepted at operation boundaries must be canonical UUID4 strings', ('uuid4-version-and-canonical-string', 'otherwise-invalid-metadata'), ('any-uuid-or-noncanonical-string', 'wrong-lease-matched')),
    'quota-bind-scoped-unexpired-rowcount': ('task binding updates only the same-hub unexpired lease and reports success by exact rowcount', ('lease+hub+unexpired', 'rowcount==1'), ('wrong-hub-or-expired-bound', 'reservation-hijacked')),
    'quota-renew-expiry-owner-gated': ('renewal updates only the same-hub unexpired lease and never resurrects an expired or foreign lease', ('lease+hub+unexpired-update', 'none-when-no-row'), ('expired-or-wrong-hub-renewed', 'zombie-stream-revived')),
    'quota-release-owner-scoped-rowcount': ('release deletes only the same-hub lease capability and reports exact rowcount', ('lease+hub-delete', 'rowcount==1'), ('unscoped-release', 'other-hub-stream-stolen')),
    'quota-sweep-strict-bounded-deterministic': ('sweep uses a strict integer bound and deterministic expiry plus lease-id ordering', ('strict-int-bound', 'ordered-limited-delete'), ('unbounded-or-nondeterministic-sweep', 'cleanup-storm')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model67[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 124A production boundary",
    )
