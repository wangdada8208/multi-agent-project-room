"""member pairing/tray/envelope boundary (Wave 138A model81).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 23dd62a (Wave 133D / Wave 127B / backlog B201-B234
remaining stable boundaries). Mutations remove exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave138a-pairing-tray-boundary'

CASE_ORDER = (
    'pairing-tray-device-label-nonstring',
    'pairing-tray-device-label-empty',
    'pairing-tray-device-label-codepoint-cap',
    'pairing-tray-device-label-control-chars',
    'pairing-tray-device-label-max24',
    'pairing-tray-install-empty-artifact-skip',
    'pairing-tray-heartbeat-interval-30',
    'pairing-tray-offline-threshold-triple',
    'pairing-tray-pending-clamped-floor',
    'pairing-tray-offline-nonfinite-or-stale',
    'pairing-tray-needs-you-badges-pending',
    'pairing-tray-paused-over-working',
    'pairing-tray-beacon-broadcast-to-star',
    'pairing-tray-beacon-kind-closed',
    'pairing-tray-beacon-message-id-shape',
    'pairing-tray-beacon-reaction-exact-keys',
    'pairing-tray-beacon-branch',
    'pairing-tray-beacon-deps-missing-invalid',
    'pairing-tray-beacon-applied-ledger',
    'pairing-tray-beacon-duplicate-shortcircuit',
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
    'pairing-tray-device-label-nonstring': ('W133D pairing boundary for validateDeviceLabel nonstring: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-device-label-nonstring', "boundary:closed"), ('guard-broken:pairing-tray-device-label-nonstring', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-device-label-empty': ('W133D pairing boundary for validateDeviceLabel empty trimmed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-device-label-empty', "boundary:closed"), ('guard-broken:pairing-tray-device-label-empty', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-device-label-codepoint-cap': ('W133D pairing boundary for validateDeviceLabel codepoint cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-device-label-codepoint-cap', "boundary:closed"), ('guard-broken:pairing-tray-device-label-codepoint-cap', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-device-label-control-chars': ('W133D pairing boundary for validateDeviceLabel control chars: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-device-label-control-chars', "boundary:closed"), ('guard-broken:pairing-tray-device-label-control-chars', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-device-label-max24': ('W133D pairing boundary for MAX_DEVICE_LABEL_CHARS 24: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-device-label-max24', "boundary:closed"), ('guard-broken:pairing-tray-device-label-max24', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-install-empty-artifact-skip': ('W133D pairing boundary for resolveInstallArtifact empty artifact skip: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-install-empty-artifact-skip', "boundary:closed"), ('guard-broken:pairing-tray-install-empty-artifact-skip', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-heartbeat-interval-30': ('W133D tray boundary for HEARTBEAT_INTERVAL_SECONDS 30: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-heartbeat-interval-30', "boundary:closed"), ('guard-broken:pairing-tray-heartbeat-interval-30', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-offline-threshold-triple': ('W133D tray boundary for offline threshold triple heartbeat: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-offline-threshold-triple', "boundary:closed"), ('guard-broken:pairing-tray-offline-threshold-triple', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-pending-clamped-floor': ('W133D tray boundary for deriveTrayState pending clamped floor: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-pending-clamped-floor', "boundary:closed"), ('guard-broken:pairing-tray-pending-clamped-floor', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-offline-nonfinite-or-stale': ('W133D tray boundary for deriveTrayState offline nonfinite or stale: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-offline-nonfinite-or-stale', "boundary:closed"), ('guard-broken:pairing-tray-offline-nonfinite-or-stale', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-needs-you-badges-pending': ('W133D tray boundary for deriveTrayState needs_you badges pending: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-needs-you-badges-pending', "boundary:closed"), ('guard-broken:pairing-tray-needs-you-badges-pending', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-paused-over-working': ('W133D tray boundary for deriveTrayState paused over working: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-paused-over-working', "boundary:closed"), ('guard-broken:pairing-tray-paused-over-working', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-broadcast-to-star': ('W133D envelope boundary for pointer_beacon broadcast recipient: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-broadcast-to-star', "boundary:closed"), ('guard-broken:pairing-tray-beacon-broadcast-to-star', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-kind-closed': ('W133D envelope boundary for pointer_beacon kind closed set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-kind-closed', "boundary:closed"), ('guard-broken:pairing-tray-beacon-kind-closed', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-message-id-shape': ('W133D envelope boundary for pointer_beacon message id shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-message-id-shape', "boundary:closed"), ('guard-broken:pairing-tray-beacon-message-id-shape', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-reaction-exact-keys': ('W133D envelope boundary for pointer_beacon reaction exact keys no plaintext: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-reaction-exact-keys', "boundary:closed"), ('guard-broken:pairing-tray-beacon-reaction-exact-keys', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-branch': ('W133D handleEnvelope boundary for pointer_beacon branch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-branch', "boundary:closed"), ('guard-broken:pairing-tray-beacon-branch', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-deps-missing-invalid': ('W133D handleEnvelope boundary for pointer_beacon missing reducer invalid: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-deps-missing-invalid', "boundary:closed"), ('guard-broken:pairing-tray-beacon-deps-missing-invalid', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-applied-ledger': ('W133D handleEnvelope boundary for pointer_beacon applied ledger: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-applied-ledger', "boundary:closed"), ('guard-broken:pairing-tray-beacon-applied-ledger', "risk:pairing-tray-boundary-broken")),
    'pairing-tray-beacon-duplicate-shortcircuit': ('W133D handleEnvelope boundary for pointer_beacon duplicate shortcircuit: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-tray-beacon-duplicate-shortcircuit', "boundary:closed"), ('guard-broken:pairing-tray-beacon-duplicate-shortcircuit', "risk:pairing-tray-boundary-broken"))
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model81[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 138A pairing-tray boundary",
    )
