"""Model 72 — cross-repository revocation concurrency lock ordering and private file boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'crossrepo-revocation-lockorder-private-file-boundary'

CASE_ORDER = ('helper-row-lock-populate-existing', 'room-row-lock-for-update', 'create-helper-lock-before-room-lock', 'ticket-row-lock-rereads-secret', 'conditional-consume-rowcount', 'replay-requires-same-address-kind-active', 'owner-permission-read-after-room-lock', 'agent-identity-conflict-reread', 'agent-membership-nested-insert', 'removed-seat-active-revocation-blocks-reseat', 'revocation-generation-max-plus-one', 'revocation-insert-nested-idempotent', 'retire-room-lock-before-intent', 'retire-marks-removed-before-membership-release', 'heartbeat-reported-removed-included', 'heartbeat-revoked-helper-no-room-or-pause', 'write-directory-rejects-symlink', 'write-temp-exclusive-private-fsync-rename', 'append-nofollow-fstat-private', 'read-nofollow-bounded-private')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'helper-row-lock-populate-existing': ('helper lifecycle locks refresh the locked row on PostgreSQL', ('guard:helper-row-lock-populate-existing', 'boundary:closed'), ('guard-broken:helper-row-lock-populate-existing', 'risk:helper-row-lock-populate-existing-boundary-broken')),
    'room-row-lock-for-update': ('room lifecycle transitions take a PostgreSQL row lock', ('guard:room-row-lock-for-update', 'boundary:closed'), ('guard-broken:room-row-lock-for-update', 'risk:room-row-lock-for-update-boundary-broken')),
    'create-helper-lock-before-room-lock': ('seat creation locks the helper row before the room lifecycle row', ('guard:create-helper-lock-before-room-lock', 'boundary:closed'), ('guard-broken:create-helper-lock-before-room-lock', 'risk:create-helper-lock-before-room-lock-boundary-broken')),
    'ticket-row-lock-rereads-secret': ('join ticket consumption locks and rereads the ticket before trusting its hash', ('guard:ticket-row-lock-rereads-secret', 'boundary:closed'), ('guard-broken:ticket-row-lock-rereads-secret', 'risk:ticket-row-lock-rereads-secret-boundary-broken')),
    'conditional-consume-rowcount': ('join tickets are consumed by one conditional update judged by rowcount', ('guard:conditional-consume-rowcount', 'boundary:closed'), ('guard-broken:conditional-consume-rowcount', 'risk:conditional-consume-rowcount-boundary-broken')),
    'replay-requires-same-address-kind-active': ('ticket replay is accepted only for the same live seat address and kind', ('guard:replay-requires-same-address-kind-active', 'boundary:closed'), ('guard-broken:replay-requires-same-address-kind-active', 'risk:replay-requires-same-address-kind-active-boundary-broken')),
    'owner-permission-read-after-room-lock': ('seat owner authorization reads permission after taking the room lifecycle lock', ('guard:owner-permission-read-after-room-lock', 'boundary:closed'), ('guard-broken:owner-permission-read-after-room-lock', 'risk:owner-permission-read-after-room-lock-boundary-broken')),
    'agent-identity-conflict-reread': ('agent account creation races re-read the winner and reject identity conflicts', ('guard:agent-identity-conflict-reread', 'boundary:closed'), ('guard-broken:agent-identity-conflict-reread', 'risk:agent-identity-conflict-reread-boundary-broken')),
    'agent-membership-nested-insert': ('agent membership insertion uses a nested transaction so creation races do not break the seat write', ('guard:agent-membership-nested-insert', 'boundary:closed'), ('guard-broken:agent-membership-nested-insert', 'risk:agent-membership-nested-insert-boundary-broken')),
    'removed-seat-active-revocation-blocks-reseat': ('a removed seat cannot be rearmed while encrypted-group revocation is pending', ('guard:removed-seat-active-revocation-blocks-reseat', 'boundary:closed'), ('guard-broken:removed-seat-active-revocation-blocks-reseat', 'risk:removed-seat-active-revocation-blocks-reseat-boundary-broken')),
    'revocation-generation-max-plus-one': ('revocation generations advance as the target maximum plus one', ('guard:revocation-generation-max-plus-one', 'boundary:closed'), ('guard-broken:revocation-generation-max-plus-one', 'risk:revocation-generation-max-plus-one-boundary-broken')),
    'revocation-insert-nested-idempotent': ('revocation insertion uses a nested transaction and reuses the active row on conflict', ('guard:revocation-insert-nested-idempotent', 'boundary:closed'), ('guard-broken:revocation-insert-nested-idempotent', 'risk:revocation-insert-nested-idempotent-boundary-broken')),
    'retire-room-lock-before-intent': ('seat retirement takes the room lifecycle lock before writing the revocation intent', ('guard:retire-room-lock-before-intent', 'boundary:closed'), ('guard-broken:retire-room-lock-before-intent', 'risk:retire-room-lock-before-intent-boundary-broken')),
    'retire-marks-removed-before-membership-release': ('seat retirement marks removal before releasing the agent membership row', ('guard:retire-marks-removed-before-membership-release', 'boundary:closed'), ('guard-broken:retire-marks-removed-before-membership-release', 'risk:retire-marks-removed-before-membership-release-boundary-broken')),
    'heartbeat-reported-removed-included': ('heartbeat revocation results include client-reported seats even when their timestamps look old', ('guard:heartbeat-reported-removed-included', 'boundary:closed'), ('guard-broken:heartbeat-reported-removed-included', 'risk:heartbeat-reported-removed-included-boundary-broken')),
    'heartbeat-revoked-helper-no-room-or-pause': ('a revoked helper receives no room metadata or pause work in heartbeat responses', ('guard:heartbeat-revoked-helper-no-room-or-pause', 'boundary:closed'), ('guard-broken:heartbeat-revoked-helper-no-room-or-pause', 'risk:heartbeat-revoked-helper-no-room-or-pause-boundary-broken')),
    'write-directory-rejects-symlink': ('secure writes reject symlink or non-directory state directories', ('guard:write-directory-rejects-symlink', 'boundary:closed'), ('guard-broken:write-directory-rejects-symlink', 'risk:write-directory-rejects-symlink-boundary-broken')),
    'write-temp-exclusive-private-fsync-rename': ('secure writes use exclusive private temporary files fsync then atomic rename', ('guard:write-temp-exclusive-private-fsync-rename', 'boundary:closed'), ('guard-broken:write-temp-exclusive-private-fsync-rename', 'risk:write-temp-exclusive-private-fsync-rename-boundary-broken')),
    'append-nofollow-fstat-private': ('state appends use O_NOFOLLOW verify a regular file fsync and force private permissions', ('guard:append-nofollow-fstat-private', 'boundary:closed'), ('guard-broken:append-nofollow-fstat-private', 'risk:append-nofollow-fstat-private-boundary-broken')),
    'read-nofollow-bounded-private': ('private state reads use O_NOFOLLOW fstat bounded reads and reject permissive modes', ('guard:read-nofollow-bounded-private', 'boundary:closed'), ('guard-broken:read-nofollow-bounded-private', 'risk:read-nofollow-bounded-private-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model72[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 129A production boundary",
    )
