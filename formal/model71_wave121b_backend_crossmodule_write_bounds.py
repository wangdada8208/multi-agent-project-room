"""Model 71 — wave121b backend cross-module write boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave121b-backend-crossmodule-write-boundary'

CASE_ORDER = ('template-unsupported-key-fixed-detail', 'template-decision-closed-ask-cannot', 'template-scope-hard-rules-validated', 'template-house-rules-bounded', 'template-default-rounds-exact-integer-range', 'knowledge-requires-authenticated-author', 'knowledge-author-row-required', 'knowledge-write-revalidates-member-under-lock', 'knowledge-authorization-before-add-commit', 'activity-helper-permission-row-for-update', 'activity-helper-owner-role-rechecked-under-lock', 'activity-locked-permission-feeds-actor-allowlist', 'service-common-permission-for-update', 'manage-gate-room-lock-before-permission', 'create-seat-helper-lock-before-room-lock', 'create-seat-revoked-helper-rechecked', 'mark-group-added-gate-before-conditional-write', 'pause-gate-before-write', 'helper-workstate-locked-owner-role-before-write', 'user-workstate-manage-and-state-gates-before-write')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'template-unsupported-key-fixed-detail': ('unsupported template house-rule keys use fixed non-reflecting errors', ('guard:template-unsupported-key-fixed-detail', 'boundary:closed'), ('guard-broken:template-unsupported-key-fixed-detail', 'risk:template-unsupported-key-fixed-detail-boundary-broken')),
    'template-decision-closed-ask-cannot': ('template house-rule decisions are closed to ask or cannot', ('guard:template-decision-closed-ask-cannot', 'boundary:closed'), ('guard-broken:template-decision-closed-ask-cannot', 'risk:template-decision-closed-ask-cannot-boundary-broken')),
    'template-scope-hard-rules-validated': ('non-wildcard template scopes use the shared hard-forbidden scope validator', ('guard:template-scope-hard-rules-validated', 'boundary:closed'), ('guard-broken:template-scope-hard-rules-validated', 'risk:template-scope-hard-rules-validated-boundary-broken')),
    'template-house-rules-bounded': ('template house rules enforce scope note count and note length bounds', ('guard:template-house-rules-bounded', 'boundary:closed'), ('guard-broken:template-house-rules-bounded', 'risk:template-house-rules-bounded-boundary-broken')),
    'template-default-rounds-exact-integer-range': ('template default rounds reject bools and values outside one through sixty-four', ('guard:template-default-rounds-exact-integer-range', 'boundary:closed'), ('guard-broken:template-default-rounds-exact-integer-range', 'risk:template-default-rounds-exact-integer-range-boundary-broken')),
    'knowledge-requires-authenticated-author': ('knowledge document creation requires an authenticated author id', ('guard:knowledge-requires-authenticated-author', 'boundary:closed'), ('guard-broken:knowledge-requires-authenticated-author', 'risk:knowledge-requires-authenticated-author-boundary-broken')),
    'knowledge-author-row-required': ('knowledge document creation requires the author row to exist', ('guard:knowledge-author-row-required', 'boundary:closed'), ('guard-broken:knowledge-author-row-required', 'risk:knowledge-author-row-required-boundary-broken')),
    'knowledge-write-revalidates-member-under-lock': ('knowledge creation revalidates member role at the write serialization point', ('guard:knowledge-write-revalidates-member-under-lock', 'boundary:closed'), ('guard-broken:knowledge-write-revalidates-member-under-lock', 'risk:knowledge-write-revalidates-member-under-lock-boundary-broken')),
    'knowledge-authorization-before-add-commit': ('knowledge authorization completes before document insertion and commit', ('guard:knowledge-authorization-before-add-commit', 'boundary:closed'), ('guard-broken:knowledge-authorization-before-add-commit', 'risk:knowledge-authorization-before-add-commit-boundary-broken')),
    'activity-helper-permission-row-for-update': ('helper activity authorization locks the owner permission row on PostgreSQL', ('guard:activity-helper-permission-row-for-update', 'boundary:closed'), ('guard-broken:activity-helper-permission-row-for-update', 'risk:activity-helper-permission-row-for-update-boundary-broken')),
    'activity-helper-owner-role-rechecked-under-lock': ('helper activity rereads owner or member role from the locked row', ('guard:activity-helper-owner-role-rechecked-under-lock', 'boundary:closed'), ('guard-broken:activity-helper-owner-role-rechecked-under-lock', 'risk:activity-helper-owner-role-rechecked-under-lock-boundary-broken')),
    'activity-locked-permission-feeds-actor-allowlist': ('helper actor allowlists are derived from the locked permission row address', ('guard:activity-locked-permission-feeds-actor-allowlist', 'boundary:closed'), ('guard-broken:activity-locked-permission-feeds-actor-allowlist', 'risk:activity-locked-permission-feeds-actor-allowlist-boundary-broken')),
    'service-common-permission-for-update': ('the shared room permission helper locks rows on PostgreSQL', ('guard:service-common-permission-for-update', 'boundary:closed'), ('guard-broken:service-common-permission-for-update', 'risk:service-common-permission-for-update-boundary-broken')),
    'manage-gate-room-lock-before-permission': ('seat management takes the room lifecycle lock before reading permission', ('guard:manage-gate-room-lock-before-permission', 'boundary:closed'), ('guard-broken:manage-gate-room-lock-before-permission', 'risk:manage-gate-room-lock-before-permission-boundary-broken')),
    'create-seat-helper-lock-before-room-lock': ('seat creation locks the helper row before the room lifecycle row', ('guard:create-seat-helper-lock-before-room-lock', 'boundary:closed'), ('guard-broken:create-seat-helper-lock-before-room-lock', 'risk:create-seat-helper-lock-before-room-lock-boundary-broken')),
    'create-seat-revoked-helper-rechecked': ('seat creation rejects a freshly reread revoked helper before room writes', ('guard:create-seat-revoked-helper-rechecked', 'boundary:closed'), ('guard-broken:create-seat-revoked-helper-rechecked', 'risk:create-seat-revoked-helper-rechecked-boundary-broken')),
    'mark-group-added-gate-before-conditional-write': ('group-added uses the manage gate before its conditional pending update', ('guard:mark-group-added-gate-before-conditional-write', 'boundary:closed'), ('guard-broken:mark-group-added-gate-before-conditional-write', 'risk:mark-group-added-gate-before-conditional-write-boundary-broken')),
    'pause-gate-before-write': ('seat pause and resume use the manage gate before mutation and commit', ('guard:pause-gate-before-write', 'boundary:closed'), ('guard-broken:pause-gate-before-write', 'risk:pause-gate-before-write-boundary-broken')),
    'helper-workstate-locked-owner-role-before-write': ('helper work-state writes recheck the locked owner permission immediately before writing', ('guard:helper-workstate-locked-owner-role-before-write', 'boundary:closed'), ('guard-broken:helper-workstate-locked-owner-role-before-write', 'risk:helper-workstate-locked-owner-role-before-write-boundary-broken')),
    'user-workstate-manage-and-state-gates-before-write': ('user work-state writes pass manage removed and paused gates before writing', ('guard:user-workstate-manage-and-state-gates-before-write', 'boundary:closed'), ('guard-broken:user-workstate-manage-and-state-gates-before-write', 'risk:user-workstate-manage-and-state-gates-before-write-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model71[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 128A production boundary",
    )
