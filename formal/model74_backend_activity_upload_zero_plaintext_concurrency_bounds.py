"""Model 74 — backend activity upload zero-plaintext and concurrency boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'backend-activity-upload-zero-plaintext-concurrency-boundary'

CASE_ORDER = (
    'agent-room-row-lock-before-permission',
    'agent-seat-authority-excludes-removed',
    'agent-paused-seats-fail-closed',
    'checkpoint-signer-permissions-owner-member',
    'merged-xmtp-approval-title-never-selected',
    'merged-output-title-transport-recheck',
    'batched-title-sql-case-per-room',
    'batched-output-title-transport-recheck',
    'event-wire-projection-safe-fields',
    'event-duplicate-payload-compare-before-idempotent',
    'event-flush-per-item-before-batch-commit',
    'event-integrity-rolls-back-whole-batch',
    'helper-authorizes-all-rooms-before-actor-loop',
    'agent-event-path-before-actor-check',
    'checkpoint-insert-stores-normalized-signer',
    'checkpoint-integrity-rolls-back-before-409',
    'upload-size-accounting-before-write',
    'upload-baseexception-close-unlink-rethrow',
    'upload-scan-deterministic-no-symlink-children',
    'safe-child-resolution-errors-failclosed',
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
    'agent-room-row-lock-before-permission': ('agent activity authority takes the room row lock before reading permission or seat authority', ('guard:agent-room-row-lock-before-permission', 'boundary:closed'), ('guard-broken:agent-room-row-lock-before-permission', 'risk:agent-room-row-lock-before-permission-boundary-broken')),
    'agent-seat-authority-excludes-removed': ('agent seat authority queries exclude removed seats in SQL', ('guard:agent-seat-authority-excludes-removed', 'boundary:closed'), ('guard-broken:agent-seat-authority-excludes-removed', 'risk:agent-seat-authority-excludes-removed-boundary-broken')),
    'agent-paused-seats-fail-closed': ('an agent whose every seat is paused cannot ingest activity', ('guard:agent-paused-seats-fail-closed', 'boundary:closed'), ('guard-broken:agent-paused-seats-fail-closed', 'risk:agent-paused-seats-fail-closed-boundary-broken')),
    'checkpoint-signer-permissions-owner-member': ('checkpoint signer permission addresses come only from owner or member rows', ('guard:checkpoint-signer-permissions-owner-member', 'boundary:closed'), ('guard-broken:checkpoint-signer-permissions-owner-member', 'risk:checkpoint-signer-permissions-owner-member-boundary-broken')),
    'merged-xmtp-approval-title-never-selected': ('the merged SQL projection selects approval titles only when the room is plaintext', ('guard:merged-xmtp-approval-title-never-selected', 'boundary:closed'), ('guard-broken:merged-xmtp-approval-title-never-selected', 'risk:merged-xmtp-approval-title-never-selected-boundary-broken')),
    'merged-output-title-transport-recheck': ('merged output reapplies the plaintext-room check before exposing an approval title', ('guard:merged-output-title-transport-recheck', 'boundary:closed'), ('guard-broken:merged-output-title-transport-recheck', 'risk:merged-output-title-transport-recheck-boundary-broken')),
    'batched-title-sql-case-per-room': ('the batched SQL projection computes approval title visibility per row room with a CASE expression', ('guard:batched-title-sql-case-per-room', 'boundary:closed'), ('guard-broken:batched-title-sql-case-per-room', 'risk:batched-title-sql-case-per-room-boundary-broken')),
    'batched-output-title-transport-recheck': ('batched output rechecks the row room transport before exposing the SQL title field', ('guard:batched-output-title-transport-recheck', 'boundary:closed'), ('guard-broken:batched-output-title-transport-recheck', 'risk:batched-output-title-transport-recheck-boundary-broken')),
    'event-wire-projection-safe-fields': ('activity events are re-projected through the fixed safe metadata constructor rather than copied wholesale', ('guard:event-wire-projection-safe-fields', 'boundary:closed'), ('guard-broken:event-wire-projection-safe-fields', 'risk:event-wire-projection-safe-fields-boundary-broken')),
    'event-duplicate-payload-compare-before-idempotent': ('an existing event id is accepted as a duplicate only after canonical payload comparison', ('guard:event-duplicate-payload-compare-before-idempotent', 'boundary:closed'), ('guard-broken:event-duplicate-payload-compare-before-idempotent', 'risk:event-duplicate-payload-compare-before-idempotent-boundary-broken')),
    'event-flush-per-item-before-batch-commit': ('each event insert is flushed immediately so id races surface before the atomic batch commit', ('guard:event-flush-per-item-before-batch-commit', 'boundary:closed'), ('guard-broken:event-flush-per-item-before-batch-commit', 'risk:event-flush-per-item-before-batch-commit-boundary-broken')),
    'event-integrity-rolls-back-whole-batch': ('an activity insert integrity conflict rolls back the whole batch before returning 409', ('guard:event-integrity-rolls-back-whole-batch', 'boundary:closed'), ('guard-broken:event-integrity-rolls-back-whole-batch', 'risk:event-integrity-rolls-back-whole-batch-boundary-broken')),
    'helper-authorizes-all-rooms-before-actor-loop': ('helper ingest loads room authority and actor allowlists before the event acceptance loop', ('guard:helper-authorizes-all-rooms-before-actor-loop', 'boundary:closed'), ('guard-broken:helper-authorizes-all-rooms-before-actor-loop', 'risk:helper-authorizes-all-rooms-before-actor-loop-boundary-broken')),
    'agent-event-path-before-actor-check': ('agent ingest rejects a room-path mismatch before evaluating actor authority', ('guard:agent-event-path-before-actor-check', 'boundary:closed'), ('guard-broken:agent-event-path-before-actor-check', 'risk:agent-event-path-before-actor-check-boundary-broken')),
    'checkpoint-insert-stores-normalized-signer': ('checkpoint persistence stores the verified normalized signer rather than the client-supplied signer text', ('guard:checkpoint-insert-stores-normalized-signer', 'boundary:closed'), ('guard-broken:checkpoint-insert-stores-normalized-signer', 'risk:checkpoint-insert-stores-normalized-signer-boundary-broken')),
    'checkpoint-integrity-rolls-back-before-409': ('a concurrent checkpoint insert race rolls back the atomic batch before conflict is returned', ('guard:checkpoint-integrity-rolls-back-before-409', 'boundary:closed'), ('guard-broken:checkpoint-integrity-rolls-back-before-409', 'risk:checkpoint-integrity-rolls-back-before-409-boundary-broken')),
    'upload-size-accounting-before-write': ('upload size accounting and limit rejection happen before each chunk write', ('guard:upload-size-accounting-before-write', 'boundary:closed'), ('guard-broken:upload-size-accounting-before-write', 'risk:upload-size-accounting-before-write-boundary-broken')),
    'upload-baseexception-close-unlink-rethrow': ('every controlled upload exception closes and unlinks the temporary file before rethrowing', ('guard:upload-baseexception-close-unlink-rethrow', 'boundary:closed'), ('guard-broken:upload-baseexception-close-unlink-rethrow', 'risk:upload-baseexception-close-unlink-rethrow-boundary-broken')),
    'upload-scan-deterministic-no-symlink-children': ('upload reconciliation scans room directories and files deterministically while skipping symlinks', ('guard:upload-scan-deterministic-no-symlink-children', 'boundary:closed'), ('guard-broken:upload-scan-deterministic-no-symlink-children', 'risk:upload-scan-deterministic-no-symlink-children-boundary-broken')),
    'safe-child-resolution-errors-failclosed': ('safe upload child resolution converts filesystem and path-value errors into rejection', ('guard:safe-child-resolution-errors-failclosed', 'boundary:closed'), ('guard-broken:safe-child-resolution-errors-failclosed', 'risk:safe-child-resolution-errors-failclosed-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model74[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 131A backend activity and upload boundary',
    )
