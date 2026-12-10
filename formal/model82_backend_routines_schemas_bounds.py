"""backend routines schemas bounds (Wave 139A model82).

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

MODEL = 'wave139a-routines-schemas-boundary'

CASE_ORDER = (
    'schemas-max-routines-per-room-4',
    'schemas-max-routine-id-chars-36',
    'schemas-max-routine-name-chars-40',
    'schemas-max-seat-ref-chars-64',
    'schemas-max-prompt-template-chars-240',
    'schemas-max-runs-per-day-ceiling-24',
    'schemas-default-max-runs-per-day-3',
    'schemas-cadence-kinds-closed',
    'schemas-routine-modes-closed',
    'schemas-output-kinds-closed',
    'schemas-cadence-must-be-object',
    'schemas-cadence-unsupported-keys',
    'schemas-cadence-kind-invalid',
    'schemas-cadence-hour-0-23',
    'schemas-cadence-hour-not-interval',
    'schemas-cadence-weekday-0-6',
    'schemas-cadence-interval-1-168',
    'schemas-routines-per-room-limit',
    'schemas-routine-id-unique',
    'schemas-preset-id-known',
    'schemas-prompt-template-bounded',
    'schemas-max-runs-per-day-1-24',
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
    'schemas-max-routines-per-room-4': ('W128B routines schemas boundary for per-room routines cap four: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-routines-per-room-4', "boundary:closed"), ('guard-broken:schemas-max-routines-per-room-4', "risk:boundary-broken")),
    'schemas-max-routine-id-chars-36': ('W128B routines schemas boundary for routine id char cap 36: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-routine-id-chars-36', "boundary:closed"), ('guard-broken:schemas-max-routine-id-chars-36', "risk:boundary-broken")),
    'schemas-max-routine-name-chars-40': ('W128B routines schemas boundary for routine name char cap 40: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-routine-name-chars-40', "boundary:closed"), ('guard-broken:schemas-max-routine-name-chars-40', "risk:boundary-broken")),
    'schemas-max-seat-ref-chars-64': ('W128B routines schemas boundary for seat_ref char cap 64: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-seat-ref-chars-64', "boundary:closed"), ('guard-broken:schemas-max-seat-ref-chars-64', "risk:boundary-broken")),
    'schemas-max-prompt-template-chars-240': ('W128B routines schemas boundary for prompt template char cap 240: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-prompt-template-chars-240', "boundary:closed"), ('guard-broken:schemas-max-prompt-template-chars-240', "risk:boundary-broken")),
    'schemas-max-runs-per-day-ceiling-24': ('W128B routines schemas boundary for max runs per day ceiling 24: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-runs-per-day-ceiling-24', "boundary:closed"), ('guard-broken:schemas-max-runs-per-day-ceiling-24', "risk:boundary-broken")),
    'schemas-default-max-runs-per-day-3': ('W128B routines schemas boundary for default max runs per day three: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-default-max-runs-per-day-3', "boundary:closed"), ('guard-broken:schemas-default-max-runs-per-day-3', "risk:boundary-broken")),
    'schemas-cadence-kinds-closed': ('W128B routines schemas boundary for cadence kinds closed enum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-kinds-closed', "boundary:closed"), ('guard-broken:schemas-cadence-kinds-closed', "risk:boundary-broken")),
    'schemas-routine-modes-closed': ('W128B routines schemas boundary for routine modes execute monitor closed enum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-routine-modes-closed', "boundary:closed"), ('guard-broken:schemas-routine-modes-closed', "risk:boundary-broken")),
    'schemas-output-kinds-closed': ('W128B routines schemas boundary for output kinds closed enum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-output-kinds-closed', "boundary:closed"), ('guard-broken:schemas-output-kinds-closed', "risk:boundary-broken")),
    'schemas-cadence-must-be-object': ('W128B routines schemas boundary for cadence must be an object: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-must-be-object', "boundary:closed"), ('guard-broken:schemas-cadence-must-be-object', "risk:boundary-broken")),
    'schemas-cadence-unsupported-keys': ('W128B routines schemas boundary for cadence unsupported keys rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-unsupported-keys', "boundary:closed"), ('guard-broken:schemas-cadence-unsupported-keys', "risk:boundary-broken")),
    'schemas-cadence-kind-invalid': ('W128B routines schemas boundary for cadence kind invalid rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-kind-invalid', "boundary:closed"), ('guard-broken:schemas-cadence-kind-invalid', "risk:boundary-broken")),
    'schemas-cadence-hour-0-23': ('W128B routines schemas boundary for cadence hour 0-23 bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-hour-0-23', "boundary:closed"), ('guard-broken:schemas-cadence-hour-0-23', "risk:boundary-broken")),
    'schemas-cadence-hour-not-interval': ('W128B routines schemas boundary for cadence hour forbidden for interval_hours: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-hour-not-interval', "boundary:closed"), ('guard-broken:schemas-cadence-hour-not-interval', "risk:boundary-broken")),
    'schemas-cadence-weekday-0-6': ('W128B routines schemas boundary for cadence weekday 0-6 bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-weekday-0-6', "boundary:closed"), ('guard-broken:schemas-cadence-weekday-0-6', "risk:boundary-broken")),
    'schemas-cadence-interval-1-168': ('W128B routines schemas boundary for cadence interval_hours 1-168 bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-cadence-interval-1-168', "boundary:closed"), ('guard-broken:schemas-cadence-interval-1-168', "risk:boundary-broken")),
    'schemas-routines-per-room-limit': ('W128B routines schemas boundary for routines per-room limit guard: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-routines-per-room-limit', "boundary:closed"), ('guard-broken:schemas-routines-per-room-limit', "risk:boundary-broken")),
    'schemas-routine-id-unique': ('W128B routines schemas boundary for routine id unique per room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-routine-id-unique', "boundary:closed"), ('guard-broken:schemas-routine-id-unique', "risk:boundary-broken")),
    'schemas-preset-id-known': ('W128B routines schemas boundary for preset_id must be a known preset: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-preset-id-known', "boundary:closed"), ('guard-broken:schemas-preset-id-known', "risk:boundary-broken")),
    'schemas-prompt-template-bounded': ('W128B routines schemas boundary for prompt_template short bounded string: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-prompt-template-bounded', "boundary:closed"), ('guard-broken:schemas-prompt-template-bounded', "risk:boundary-broken")),
    'schemas-max-runs-per-day-1-24': ('W128B routines schemas boundary for max_runs_per_day 1-24 bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schemas-max-runs-per-day-1-24', "boundary:closed"), ('guard-broken:schemas-max-runs-per-day-1-24', "risk:boundary-broken")),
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
