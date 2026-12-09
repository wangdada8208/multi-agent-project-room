"""Model 70 — wave124d member seat lifecycle boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave124d-member-seat-lifecycle-boundary'

CASE_ORDER = ('create-via-closed', 'create-hub-before-agent-lookup', 'create-local-room-required', 'create-existing-exact-agent-room', 'create-removed-hub-seat-cleanup', 'create-late-group-writeback', 'create-paused-existing-no-restart', 'create-ticket-required', 'create-fresh-key-material', 'create-hub-before-local-write', 'create-stale-copy-stop-before-remove', 'create-same-seat-stops-old-process', 'create-owner-binding-single-sender-ticket', 'create-save-failure-compensates-hub', 'mode-write-before-process-restart', 'mode-paused-seat-no-restart', 'pause-persist-before-stop', 'resume-clear-before-start', 'delete-hub-failure-keeps-local', 'lifecycle-public-wrappers-serialized')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'create-via-closed': ('seat creation accepts exactly the ticket or local issuance modes', ('guard:create-via-closed', 'boundary:closed'), ('guard-broken:create-via-closed', 'risk:cross-mode-seat-issuance')),
    'create-hub-before-agent-lookup': ('seat creation requires a paired Hub before agent lookup or key generation', ('guard:create-hub-before-agent-lookup', 'boundary:closed'), ('guard-broken:create-hub-before-agent-lookup', 'risk:unpaired-seat-write')),
    'create-local-room-required': ('local seat creation cannot proceed without its explicit room id', ('guard:create-local-room-required', 'boundary:closed'), ('guard-broken:create-local-room-required', 'risk:room-confusion-seat-create')),
    'create-existing-exact-agent-room': ('local idempotency reuses only the exact agent and room pair', ('guard:create-existing-exact-agent-room', 'boundary:closed'), ('guard-broken:create-existing-exact-agent-room', 'risk:duplicate-agent-room-seat')),
    'create-removed-hub-seat-cleanup': ('a Hub-removed existing seat is stopped before its local record is removed', ('guard:create-removed-hub-seat-cleanup', 'boundary:closed'), ('guard-broken:create-removed-hub-seat-cleanup', 'risk:zombie-member-process')),
    'create-late-group-writeback': ('a late Hub group id is written back before the existing seat view returns', ('guard:create-late-group-writeback', 'boundary:closed'), ('guard-broken:create-late-group-writeback', 'risk:stale-xmtp-group-binding')),
    'create-paused-existing-no-restart': ('reusing a paused seat does not restart its member process', ('guard:create-paused-existing-no-restart', 'boundary:closed'), ('guard-broken:create-paused-existing-no-restart', 'risk:pause-state-bypass')),
    'create-ticket-required': ('ticket seat creation requires the Hub-issued ticket before redemption', ('guard:create-ticket-required', 'boundary:closed'), ('guard-broken:create-ticket-required', 'risk:ticketless-seat-redemption')),
    'create-fresh-key-material': ('every new seat receives a fresh wallet key and thirty-two byte database key', ('guard:create-fresh-key-material', 'boundary:closed'), ('guard-broken:create-fresh-key-material', 'risk:reused-seat-key-material')),
    'create-hub-before-local-write': ('the Hub grant must exist before any local seat record is saved', ('guard:create-hub-before-local-write', 'boundary:closed'), ('guard-broken:create-hub-before-local-write', 'risk:untracked-local-seat-key')),
    'create-stale-copy-stop-before-remove': ('stale same-agent same-room copies stop before their records are removed', ('guard:create-stale-copy-stop-before-remove', 'boundary:closed'), ('guard-broken:create-stale-copy-stop-before-remove', 'risk:stale-copy-process-survives')),
    'create-same-seat-stops-old-process': ('rejoining the same Hub seat stops the old process before new keys are saved', ('guard:create-same-seat-stops-old-process', 'boundary:closed'), ('guard-broken:create-same-seat-stops-old-process', 'risk:old-key-process-survives-rejoin')),
    'create-owner-binding-single-sender-ticket': ('owner XMTP binding is recorded only for a ticket grant with exactly one allowed sender', ('guard:create-owner-binding-single-sender-ticket', 'boundary:closed'), ('guard-broken:create-owner-binding-single-sender-ticket', 'risk:wrong-owner-binding')),
    'create-save-failure-compensates-hub': ('a failed local seat save compensates the Hub grant before rethrowing', ('guard:create-save-failure-compensates-hub', 'boundary:closed'), ('guard-broken:create-save-failure-compensates-hub', 'risk:orphan-hub-seat-after-save-failure')),
    'mode-write-before-process-restart': ('response mode is persisted before the running member process is restarted', ('guard:mode-write-before-process-restart', 'boundary:closed'), ('guard-broken:mode-write-before-process-restart', 'risk:mode-restart-durable-order')),
    'mode-paused-seat-no-restart': ('response mode changes never restart a paused or already stopped seat', ('guard:mode-paused-seat-no-restart', 'boundary:closed'), ('guard-broken:mode-paused-seat-no-restart', 'risk:paused-seat-restarted-by-mode-change')),
    'pause-persist-before-stop': ('local pause state is durable before the member process is stopped', ('guard:pause-persist-before-stop', 'boundary:closed'), ('guard-broken:pause-persist-before-stop', 'risk:pause-lost-on-crash')),
    'resume-clear-before-start': ('resume clears both pause fields durably before starting the member process', ('guard:resume-clear-before-start', 'boundary:closed'), ('guard-broken:resume-clear-before-start', 'risk:resumed-seat-still-marked-paused')),
    'delete-hub-failure-keeps-local': ('a non missing Hub delete failure keeps the local record for retry', ('guard:delete-hub-failure-keeps-local', 'boundary:closed'), ('guard-broken:delete-hub-failure-keeps-local', 'risk:hub-orphan-seat-after-local-delete')),
    'lifecycle-public-wrappers-serialized': ('every public seat lifecycle mutation enters the shared serialized lifecycle lock', ('guard:lifecycle-public-wrappers-serialized', 'boundary:closed'), ('guard-broken:lifecycle-public-wrappers-serialized', 'risk:concurrent-seat-lifecycle-interleaving')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model70[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 127A production boundary",
    )
