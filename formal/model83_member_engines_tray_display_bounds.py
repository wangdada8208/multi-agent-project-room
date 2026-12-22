"""member engine caps, tray state and display name bounds (Wave 142A model83).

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

MODEL = 'wave142a-member-engines-tray-display-boundary'

CASE_ORDER = (
    'tray-heartbeat-interval-thirty',
    'tray-offline-threshold-three-intervals',
    'tray-negative-heartbeat-age-clamped-zero',
    'tray-positive-infinite-pending-max-safe',
    'tray-pending-floored-nonnegative',
    'tray-nonfinite-age-offline',
    'tray-pending-positive-needs-you',
    'display-invisible-char-class',
    'display-nonstring-null',
    'display-cap-normalized-finite-positive',
    'display-invisible-becomes-space',
    'display-empty-printable-null',
    'display-normalize-fallback',
    'enginetypes-max-reply-64kib',
    'enginetypes-truncate-cap-normalized',
    'enginetypes-within-cap-unchanged',
    'enginetypes-utf8-boundary-backed-off',
    'cli-copy-chunk-room-clamped',
    'cli-max-output-zero-kept-otherwise-default',
    'cli-killgroup-negative-pid',
    'cli-spawn-error-handler',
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
    'tray-heartbeat-interval-thirty': ('W142A tray boundary for tray heartbeat interval is fixed at thirty seconds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-heartbeat-interval-thirty', 'boundary:closed'), ('guard-broken:tray-heartbeat-interval-thirty', 'risk:boundary-broken')),
    'tray-offline-threshold-three-intervals': ('W142A tray boundary for tray offline threshold is three heartbeat intervals: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-offline-threshold-three-intervals', 'boundary:closed'), ('guard-broken:tray-offline-threshold-three-intervals', 'risk:boundary-broken')),
    'tray-negative-heartbeat-age-clamped-zero': ('W142A tray boundary for finite negative heartbeat age is clamped to zero: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-negative-heartbeat-age-clamped-zero', 'boundary:closed'), ('guard-broken:tray-negative-heartbeat-age-clamped-zero', 'risk:boundary-broken')),
    'tray-positive-infinite-pending-max-safe': ('W142A tray boundary for positive infinite pending decisions clamp to the max safe integer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-positive-infinite-pending-max-safe', 'boundary:closed'), ('guard-broken:tray-positive-infinite-pending-max-safe', 'risk:boundary-broken')),
    'tray-pending-floored-nonnegative': ('W142A tray boundary for pending decisions are floored and never negative: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-pending-floored-nonnegative', 'boundary:closed'), ('guard-broken:tray-pending-floored-nonnegative', 'risk:boundary-broken')),
    'tray-nonfinite-age-offline': ('W142A tray boundary for non-finite heartbeat age derives the offline state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-nonfinite-age-offline', 'boundary:closed'), ('guard-broken:tray-nonfinite-age-offline', 'risk:boundary-broken')),
    'tray-pending-positive-needs-you': ('W142A tray boundary for positive pending count derives needs-you with that badge count: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tray-pending-positive-needs-you', 'boundary:closed'), ('guard-broken:tray-pending-positive-needs-you', 'risk:boundary-broken')),
    'display-invisible-char-class': ('W142A display boundary for display name cleaning targets control and format characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:display-invisible-char-class', 'boundary:closed'), ('guard-broken:display-invisible-char-class', 'risk:boundary-broken')),
    'display-nonstring-null': ('W142A display boundary for non-string display name input returns null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:display-nonstring-null', 'boundary:closed'), ('guard-broken:display-nonstring-null', 'risk:boundary-broken')),
    'display-cap-normalized-finite-positive': ('W142A display boundary for display name cap falls back unless finite and positive: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:display-cap-normalized-finite-positive', 'boundary:closed'), ('guard-broken:display-cap-normalized-finite-positive', 'risk:boundary-broken')),
    'display-invisible-becomes-space': ('W142A display boundary for invisible characters are replaced with a space: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:display-invisible-becomes-space', 'boundary:closed'), ('guard-broken:display-invisible-becomes-space', 'risk:boundary-broken')),
    'display-empty-printable-null': ('W142A display boundary for empty cleaned display name returns null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:display-empty-printable-null', 'boundary:closed'), ('guard-broken:display-empty-printable-null', 'risk:boundary-broken')),
    'display-normalize-fallback': ('W142A display boundary for normalize display name falls back only when cleaning returns null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:display-normalize-fallback', 'boundary:closed'), ('guard-broken:display-normalize-fallback', 'risk:boundary-broken')),
    'enginetypes-max-reply-64kib': ('W142A enginetypes boundary for default engine reply cap is sixty-four kibibytes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:enginetypes-max-reply-64kib', 'boundary:closed'), ('guard-broken:enginetypes-max-reply-64kib', 'risk:boundary-broken')),
    'enginetypes-truncate-cap-normalized': ('W142A enginetypes boundary for truncate cap normalization keeps explicit zero and floors positives to at least one: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:enginetypes-truncate-cap-normalized', 'boundary:closed'), ('guard-broken:enginetypes-truncate-cap-normalized', 'risk:boundary-broken')),
    'enginetypes-within-cap-unchanged': ('W142A enginetypes boundary for text within the byte cap is returned unchanged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:enginetypes-within-cap-unchanged', 'boundary:closed'), ('guard-broken:enginetypes-within-cap-unchanged', 'risk:boundary-broken')),
    'enginetypes-utf8-boundary-backed-off': ('W142A enginetypes boundary for utf8 truncation backs off a split multi-byte sequence: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:enginetypes-utf8-boundary-backed-off', 'boundary:closed'), ('guard-broken:enginetypes-utf8-boundary-backed-off', 'risk:boundary-broken')),
    'cli-copy-chunk-room-clamped': ('W142A cli boundary for output chunk copy clamps room between zero and the chunk length: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-copy-chunk-room-clamped', 'boundary:closed'), ('guard-broken:cli-copy-chunk-room-clamped', 'risk:boundary-broken')),
    'cli-max-output-zero-kept-otherwise-default': ('W142A cli boundary for cli output cap keeps explicit zero and otherwise falls back to the default cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-max-output-zero-kept-otherwise-default', 'boundary:closed'), ('guard-broken:cli-max-output-zero-kept-otherwise-default', 'risk:boundary-broken')),
    'cli-killgroup-negative-pid': ('W142A cli boundary for process group kill signals the negative child pid: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-killgroup-negative-pid', 'boundary:closed'), ('guard-broken:cli-killgroup-negative-pid', 'risk:boundary-broken')),
    'cli-spawn-error-handler': ('W142A cli boundary for cli child error handler is registered for spawn failures: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-spawn-error-handler', 'boundary:closed'), ('guard-broken:cli-spawn-error-handler', 'risk:boundary-broken')),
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
