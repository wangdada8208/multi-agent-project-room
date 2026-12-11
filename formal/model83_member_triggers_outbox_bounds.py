"""member trigger store engine and outbox retry bounds (Wave 142A model83).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main d1a7548 (Wave 134D member helper hardening, Wave 121C and
Wave 140A-140Z frozen frontend primitives). Mutations remove exactly the
guarded facts; every mutation must therefore produce a shortest non-empty
counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave142a-member-triggers-outbox-boundary'

CASE_ORDER = (
    'trigger-id-shape',
    'trigger-request-id-digest',
    'trigger-seen-ids-cap-five-hundred',
    'trigger-query-length-and-controls',
    'trigger-max-per-hour-bounds',
    'trigger-poll-interval-bounds',
    'trigger-template-depth-cap',
    'trigger-rendered-account-forced',
    'trigger-creation-unknown-account',
    'trigger-creation-cannot-rule',
    'trigger-stored-text-bounded',
    'trigger-stored-timestamp-parseable',
    'trigger-stored-count-clamped',
    'trigger-seen-ids-slice-cap',
    'outbox-now-nonfinite-zero',
    'outbox-highwater-raise-only',
    'outbox-highwater-returned',
    'outbox-canrun-retry-gate',
    'outbox-failure-increments',
    'outbox-success-clears-retry-at',
    'outbox-next-retry-at-returned',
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
    'trigger-id-shape': ('W142A trigger boundary for trigger id shape is bounded to sixty-four safe characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-id-shape', 'boundary:closed'), ('guard-broken:trigger-id-shape', 'risk:boundary-broken')),
    'trigger-request-id-digest': ('W142A trigger boundary for trigger request id is a bounded sha256 digest of trigger and event: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-request-id-digest', 'boundary:closed'), ('guard-broken:trigger-request-id-digest', 'risk:boundary-broken')),
    'trigger-seen-ids-cap-five-hundred': ('W142A trigger boundary for trigger seen ids are capped at five hundred: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-seen-ids-cap-five-hundred', 'boundary:closed'), ('guard-broken:trigger-seen-ids-cap-five-hundred', 'risk:boundary-broken')),
    'trigger-query-length-and-controls': ('W142A trigger boundary for trigger query length and control characters are rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-query-length-and-controls', 'boundary:closed'), ('guard-broken:trigger-query-length-and-controls', 'risk:boundary-broken')),
    'trigger-max-per-hour-bounds': ('W142A trigger boundary for trigger max per hour must be an integer within the ceiling: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-max-per-hour-bounds', 'boundary:closed'), ('guard-broken:trigger-max-per-hour-bounds', 'risk:boundary-broken')),
    'trigger-poll-interval-bounds': ('W142A trigger boundary for trigger poll interval must stay within the poll bounds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-poll-interval-bounds', 'boundary:closed'), ('guard-broken:trigger-poll-interval-bounds', 'risk:boundary-broken')),
    'trigger-template-depth-cap': ('W142A trigger boundary for trigger template rendering stops recursing past depth eight: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-template-depth-cap', 'boundary:closed'), ('guard-broken:trigger-template-depth-cap', 'risk:boundary-broken')),
    'trigger-rendered-account-forced': ('W142A trigger boundary for rendered trigger params force the trigger own account id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-rendered-account-forced', 'boundary:closed'), ('guard-broken:trigger-rendered-account-forced', 'risk:boundary-broken')),
    'trigger-creation-unknown-account': ('W142A trigger boundary for trigger creation rejects an unknown account: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-creation-unknown-account', 'boundary:closed'), ('guard-broken:trigger-creation-unknown-account', 'risk:boundary-broken')),
    'trigger-creation-cannot-rule': ('W142A trigger boundary for trigger creation rejects a cannot policy decision: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-creation-cannot-rule', 'boundary:closed'), ('guard-broken:trigger-creation-cannot-rule', 'risk:boundary-broken')),
    'trigger-stored-text-bounded': ('W142A trigger boundary for stored trigger text is returned only within its char bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-stored-text-bounded', 'boundary:closed'), ('guard-broken:trigger-stored-text-bounded', 'risk:boundary-broken')),
    'trigger-stored-timestamp-parseable': ('W142A trigger boundary for stored trigger timestamps must parse as dates: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-stored-timestamp-parseable', 'boundary:closed'), ('guard-broken:trigger-stored-timestamp-parseable', 'risk:boundary-broken')),
    'trigger-stored-count-clamped': ('W142A trigger boundary for stored trigger counts are clamped into their bound or zero: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-stored-count-clamped', 'boundary:closed'), ('guard-broken:trigger-stored-count-clamped', 'risk:boundary-broken')),
    'trigger-seen-ids-slice-cap': ('W142A trigger boundary for stored seen ids are filtered by length and sliced to the cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trigger-seen-ids-slice-cap', 'boundary:closed'), ('guard-broken:trigger-seen-ids-slice-cap', 'risk:boundary-broken')),
    'outbox-now-nonfinite-zero': ('W142A outbox boundary for outbox monotonic now maps non-finite clock values to zero: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-now-nonfinite-zero', 'boundary:closed'), ('guard-broken:outbox-now-nonfinite-zero', 'risk:boundary-broken')),
    'outbox-highwater-raise-only': ('W142A outbox boundary for outbox clock high water only ever rises: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-highwater-raise-only', 'boundary:closed'), ('guard-broken:outbox-highwater-raise-only', 'risk:boundary-broken')),
    'outbox-highwater-returned': ('W142A outbox boundary for outbox clock returns the high water mark: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-highwater-returned', 'boundary:closed'), ('guard-broken:outbox-highwater-returned', 'risk:boundary-broken')),
    'outbox-canrun-retry-gate': ('W142A outbox boundary for outbox can run only at or after the retry time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-canrun-retry-gate', 'boundary:closed'), ('guard-broken:outbox-canrun-retry-gate', 'risk:boundary-broken')),
    'outbox-failure-increments': ('W142A outbox boundary for outbox failure increments the failure count: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-failure-increments', 'boundary:closed'), ('guard-broken:outbox-failure-increments', 'risk:boundary-broken')),
    'outbox-success-clears-retry-at': ('W142A outbox boundary for outbox success clears the retry time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-success-clears-retry-at', 'boundary:closed'), ('guard-broken:outbox-success-clears-retry-at', 'risk:boundary-broken')),
    'outbox-next-retry-at-returned': ('W142A outbox boundary for outbox exposes the current retry time unchanged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-next-retry-at-returned', 'boundary:closed'), ('guard-broken:outbox-next-retry-at-returned', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model83[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 142A model83 boundary",
    )
