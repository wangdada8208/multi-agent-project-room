"""Model 71 — frontend home onboarding and privacy boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-home-onboarding-privacy-boundary'

CASE_ORDER = ('assistant-href-encodes-room-seat', 'working-excludes-viewer', 'working-state-exact', 'working-sort-time-then-id', 'completion-kind-allowlist', 'completion-status-allowlist', 'completion-excludes-viewer', 'completion-limit-applied', 'latest-activity-one-per-room', 'pulse-duplicate-suppressed', 'pulse-sorted-bounded', 'triage-pulse-empty-hidden', 'triage-lanes-display-bounded', 'attention-expansion-pruned', 'batch-toggle-requires-two-items', 'error-report-shared-path-redacted', 'error-type-closed-shape', 'invite-target-only-path-or-http', 'invite-room-path-exact-reencoded', 'onboarding-progress-live-seats-and-humans')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'assistant-href-encodes-room-seat': ('assistant focus links encode room and seat ids', ('guard:assistant-href-encodes-room-seat', 'boundary:closed'), ('guard-broken:assistant-href-encodes-room-seat', 'risk:assistant-href-encodes-room-seat-boundary-broken')),
    'working-excludes-viewer': ('working assistant rows exclude viewer-only rooms', ('guard:working-excludes-viewer', 'boundary:closed'), ('guard-broken:working-excludes-viewer', 'risk:working-excludes-viewer-boundary-broken')),
    'working-state-exact': ('working assistant rows admit only exact working states', ('guard:working-state-exact', 'boundary:closed'), ('guard-broken:working-state-exact', 'risk:working-state-exact-boundary-broken')),
    'working-sort-time-then-id': ('working assistant ordering is newest first with id tie-break', ('guard:working-sort-time-then-id', 'boundary:closed'), ('guard-broken:working-sort-time-then-id', 'risk:working-sort-time-then-id-boundary-broken')),
    'completion-kind-allowlist': ('completion rows use a closed kind allowlist', ('guard:completion-kind-allowlist', 'boundary:closed'), ('guard-broken:completion-kind-allowlist', 'risk:completion-kind-allowlist-boundary-broken')),
    'completion-status-allowlist': ('completion rows reject non-success statuses', ('guard:completion-status-allowlist', 'boundary:closed'), ('guard-broken:completion-status-allowlist', 'risk:completion-status-allowlist-boundary-broken')),
    'completion-excludes-viewer': ('completion rows exclude viewer-only rooms', ('guard:completion-excludes-viewer', 'boundary:closed'), ('guard-broken:completion-excludes-viewer', 'risk:completion-excludes-viewer-boundary-broken')),
    'completion-limit-applied': ('completion rows are sorted then bounded to the requested limit', ('guard:completion-limit-applied', 'boundary:closed'), ('guard-broken:completion-limit-applied', 'risk:completion-limit-applied-boundary-broken')),
    'latest-activity-one-per-room': ('room pulse keeps only the latest activity row per room', ('guard:latest-activity-one-per-room', 'boundary:closed'), ('guard-broken:latest-activity-one-per-room', 'risk:latest-activity-one-per-room-boundary-broken')),
    'pulse-duplicate-suppressed': ('room pulse suppresses duplicate completion metadata', ('guard:pulse-duplicate-suppressed', 'boundary:closed'), ('guard-broken:pulse-duplicate-suppressed', 'risk:pulse-duplicate-suppressed-boundary-broken')),
    'pulse-sorted-bounded': ('room pulse output is sorted newest first and bounded', ('guard:pulse-sorted-bounded', 'boundary:closed'), ('guard-broken:pulse-sorted-bounded', 'risk:pulse-sorted-bounded-boundary-broken')),
    'triage-pulse-empty-hidden': ('the triage pulse renders nothing when all lanes are empty', ('guard:triage-pulse-empty-hidden', 'boundary:closed'), ('guard-broken:triage-pulse-empty-hidden', 'risk:triage-pulse-empty-hidden-boundary-broken')),
    'triage-lanes-display-bounded': ('working and recent lanes mount at most two rows each', ('guard:triage-lanes-display-bounded', 'boundary:closed'), ('guard-broken:triage-lanes-display-bounded', 'risk:triage-lanes-display-bounded-boundary-broken')),
    'attention-expansion-pruned': ('expanded attention state is cleared when the item disappears or selection starts', ('guard:attention-expansion-pruned', 'boundary:closed'), ('guard-broken:attention-expansion-pruned', 'risk:attention-expansion-pruned-boundary-broken')),
    'batch-toggle-requires-two-items': ('batch processing is offered only when at least two attention items exist', ('guard:batch-toggle-requires-two-items', 'boundary:closed'), ('guard-broken:batch-toggle-requires-two-items', 'risk:batch-toggle-requires-two-items-boundary-broken')),
    'error-report-shared-path-redacted': ('error reports hide shared-room path suffixes', ('guard:error-report-shared-path-redacted', 'boundary:closed'), ('guard-broken:error-report-shared-path-redacted', 'risk:error-report-shared-path-redacted-boundary-broken')),
    'error-type-closed-shape': ('copied error types use a closed alphanumeric shape or plain Error', ('guard:error-type-closed-shape', 'boundary:closed'), ('guard-broken:error-type-closed-shape', 'risk:error-type-closed-shape-boundary-broken')),
    'invite-target-only-path-or-http': ('onboarding invite links accept only local paths or HTTP(S) URLs', ('guard:invite-target-only-path-or-http', 'boundary:closed'), ('guard-broken:invite-target-only-path-or-http', 'risk:invite-target-only-path-or-http-boundary-broken')),
    'invite-room-path-exact-reencoded': ('onboarding invite targets require an exact room path and re-encode ids and tokens', ('guard:invite-room-path-exact-reencoded', 'boundary:closed'), ('guard-broken:invite-room-path-exact-reencoded', 'risk:invite-room-path-exact-reencoded-boundary-broken')),
    'onboarding-progress-live-seats-and-humans': ('onboarding completion requires a non-removed seat and more than one human member', ('guard:onboarding-progress-live-seats-and-humans', 'boundary:closed'), ('guard-broken:onboarding-progress-live-seats-and-humans', 'risk:onboarding-progress-live-seats-and-humans-boundary-broken')),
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
