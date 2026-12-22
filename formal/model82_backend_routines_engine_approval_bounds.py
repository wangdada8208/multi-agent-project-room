"""backend routines engine approval templates bounds (Wave 139A model82).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 8eb38a3 (Wave 128B routines / Wave 132D member /
Wave 140 frontend overhaul stable boundaries). Mutations remove exactly the
guarded facts; every mutation must therefore produce a shortest non-empty
counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave139a-routines-engine-approval-boundary'

CASE_ORDER = (
    'engine-grace-10-minutes',
    'engine-deterministic-routine-run-id',
    'engine-slot-iso-minute-label',
    'engine-seat-removed-at-none',
    'engine-seat-exactly-one-match',
    'engine-duplicate-same-payload',
    'engine-daily-cap-short-circuit',
    'engine-monitor-baseline-none-quiet',
    'engine-monitor-unchanged-quiet',
    'engine-seat-vanished-skipped',
    'engine-begin-nested-atomic',
    'engine-delivery-denied-skipped',
    'engine-xmtp-empty-query-task',
    'engine-parse-routines-defensive',
    'approval-batch-high-risk-collect',
    'approval-batch-high-risk-reject-all',
    'approval-batch-422-high-risk-code',
    'approval-batch-empty-rejected',
    'approval-batch-decision-validate',
    'templates-corrections-cap',
    'templates-correction-rule-too-long',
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
    'engine-grace-10-minutes': ('W128B routines engine approval templates boundary for engine grace window ten minutes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-grace-10-minutes', "boundary:closed"), ('guard-broken:engine-grace-10-minutes', "risk:boundary-broken")),
    'engine-deterministic-routine-run-id': ('W128B routines engine approval templates boundary for deterministic routine_run id derivation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-deterministic-routine-run-id', "boundary:closed"), ('guard-broken:engine-deterministic-routine-run-id', "risk:boundary-broken")),
    'engine-slot-iso-minute-label': ('W128B routines engine approval templates boundary for slot_iso minute-precision label: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-slot-iso-minute-label', "boundary:closed"), ('guard-broken:engine-slot-iso-minute-label', "risk:boundary-broken")),
    'engine-seat-removed-at-none': ('W128B routines engine approval templates boundary for seat resolution excludes removed seats: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-seat-removed-at-none', "boundary:closed"), ('guard-broken:engine-seat-removed-at-none', "risk:boundary-broken")),
    'engine-seat-exactly-one-match': ('W128B routines engine approval templates boundary for seat_ref resolves to exactly one live seat: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-seat-exactly-one-match', "boundary:closed"), ('guard-broken:engine-seat-exactly-one-match', "risk:boundary-broken")),
    'engine-duplicate-same-payload': ('W128B routines engine approval templates boundary for same deterministic id same payload is duplicate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-duplicate-same-payload', "boundary:closed"), ('guard-broken:engine-duplicate-same-payload', "risk:boundary-broken")),
    'engine-daily-cap-short-circuit': ('W128B routines engine approval templates boundary for daily cap reached short-circuits to capped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-daily-cap-short-circuit', "boundary:closed"), ('guard-broken:engine-daily-cap-short-circuit', "risk:boundary-broken")),
    'engine-monitor-baseline-none-quiet': ('W128B routines engine approval templates boundary for monitor without baseline stays quiet: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-monitor-baseline-none-quiet', "boundary:closed"), ('guard-broken:engine-monitor-baseline-none-quiet', "risk:boundary-broken")),
    'engine-monitor-unchanged-quiet': ('W128B routines engine approval templates boundary for monitor unchanged counts stay quiet: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-monitor-unchanged-quiet', "boundary:closed"), ('guard-broken:engine-monitor-unchanged-quiet', "risk:boundary-broken")),
    'engine-seat-vanished-skipped': ('W128B routines engine approval templates boundary for vanished or non-agent seat is skipped with ledger row: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-seat-vanished-skipped', "boundary:closed"), ('guard-broken:engine-seat-vanished-skipped', "risk:boundary-broken")),
    'engine-begin-nested-atomic': ('W128B routines engine approval templates boundary for ledger and dispatch in one nested transaction: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-begin-nested-atomic', "boundary:closed"), ('guard-broken:engine-begin-nested-atomic', "risk:boundary-broken")),
    'engine-delivery-denied-skipped': ('W128B routines engine approval templates boundary for delivery denied converts run to skipped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-delivery-denied-skipped', "boundary:closed"), ('guard-broken:engine-delivery-denied-skipped', "risk:boundary-broken")),
    'engine-xmtp-empty-query-task': ('W128B routines engine approval templates boundary for XMTP dispatch carries empty hub query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-xmtp-empty-query-task', "boundary:closed"), ('guard-broken:engine-xmtp-empty-query-task', "risk:boundary-broken")),
    'engine-parse-routines-defensive': ('W128B routines engine approval templates boundary for stored routines defensively revalidated before running: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-parse-routines-defensive', "boundary:closed"), ('guard-broken:engine-parse-routines-defensive', "risk:boundary-broken")),
    'approval-batch-high-risk-collect': ('W128B routines engine approval templates boundary for batch collects every high-risk id before deciding: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-high-risk-collect', "boundary:closed"), ('guard-broken:approval-batch-high-risk-collect', "risk:boundary-broken")),
    'approval-batch-high-risk-reject-all': ('W128B routines engine approval templates boundary for high-risk batch rejected whole with zero writes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-high-risk-reject-all', "boundary:closed"), ('guard-broken:approval-batch-high-risk-reject-all', "risk:boundary-broken")),
    'approval-batch-422-high-risk-code': ('W128B routines engine approval templates boundary for batch high-risk guard maps to 422 code: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-422-high-risk-code', "boundary:closed"), ('guard-broken:approval-batch-422-high-risk-code', "risk:boundary-broken")),
    'approval-batch-empty-rejected': ('W128B routines engine approval templates boundary for empty batch approval_ids rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-empty-rejected', "boundary:closed"), ('guard-broken:approval-batch-empty-rejected', "risk:boundary-broken")),
    'approval-batch-decision-validate': ('W128B routines engine approval templates boundary for batch decision enum validated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-decision-validate', "boundary:closed"), ('guard-broken:approval-batch-decision-validate', "risk:boundary-broken")),
    'templates-corrections-cap': ('W128B routines engine approval templates boundary for house_rules corrections list cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:templates-corrections-cap', "boundary:closed"), ('guard-broken:templates-corrections-cap', "risk:boundary-broken")),
    'templates-correction-rule-too-long': ('W128B routines engine approval templates boundary for correction rule_text length bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:templates-correction-rule-too-long', "boundary:closed"), ('guard-broken:templates-correction-rule-too-long', "risk:boundary-broken")),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model82[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 139A model82 boundary",
    )
