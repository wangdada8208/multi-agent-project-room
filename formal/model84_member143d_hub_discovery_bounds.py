"""Wave 144A model84 member hub and discovery bounds.

Terminal production-boundary facts anchored to merged production source on
origin/main 4499c1e (Wave 126B backend invite/bind/remove concurrency,
Wave 143D member hub/discovery hardening, and frozen frontend core).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave144a-member143d-hub-discovery-boundary'

CASE_ORDER = (
    'hubhttp-max-bytes',
    'hubhttp-timeout',
    'hubhttp-error-name',
    'hubhttp-safe-timeout',
    'hubhttp-safe-maxbytes',
    'hubhttp-redirect-error',
    'hubhttp-declared-length',
    'hubhttp-streamed-total',
    'hubhttp-release-lock',
    'hubclient-lease-ms',
    'hubclient-revoked-terminal',
    'hubclient-verify-window',
    'hubclient-not-paired',
    'hubclient-network-masked',
    'hubclient-204',
    'scancache-ttl-default',
    'scancache-ttl-invalid',
    'scancache-clone',
    'scancache-fresh-hit',
    'scancache-invalidate',
    'pairing-label-codepoints',
    'pairing-label-controls',
    'pairing-symlink-skip',
    'knownagents-octet-guard',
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
    'hubhttp-max-bytes': ('W144A member hub and discovery boundary for hub responses are capped at one mebibyte: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-max-bytes', 'boundary:closed'), ('guard-broken:hubhttp-max-bytes', 'risk:boundary-broken')),
    'hubhttp-timeout': ('W144A member hub and discovery boundary for hub requests time out at fifteen seconds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-timeout', 'boundary:closed'), ('guard-broken:hubhttp-timeout', 'risk:boundary-broken')),
    'hubhttp-error-name': ('W144A member hub and discovery boundary for oversized hub responses raise the dedicated error type: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-error-name', 'boundary:closed'), ('guard-broken:hubhttp-error-name', 'risk:boundary-broken')),
    'hubhttp-safe-timeout': ('W144A member hub and discovery boundary for invalid hub timeouts fall back to the default timeout: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-safe-timeout', 'boundary:closed'), ('guard-broken:hubhttp-safe-timeout', 'risk:boundary-broken')),
    'hubhttp-safe-maxbytes': ('W144A member hub and discovery boundary for hub response byte caps are clamped to the maximum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-safe-maxbytes', 'boundary:closed'), ('guard-broken:hubhttp-safe-maxbytes', 'risk:boundary-broken')),
    'hubhttp-redirect-error': ('W144A member hub and discovery boundary for hub requests refuse redirects: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-redirect-error', 'boundary:closed'), ('guard-broken:hubhttp-redirect-error', 'risk:boundary-broken')),
    'hubhttp-declared-length': ('W144A member hub and discovery boundary for a declared content length above the cap cancels the body immediately: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-declared-length', 'boundary:closed'), ('guard-broken:hubhttp-declared-length', 'risk:boundary-broken')),
    'hubhttp-streamed-total': ('W144A member hub and discovery boundary for streamed hub bodies are cancelled once the cap is exceeded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-streamed-total', 'boundary:closed'), ('guard-broken:hubhttp-streamed-total', 'risk:boundary-broken')),
    'hubhttp-release-lock': ('W144A member hub and discovery boundary for bounded body readers always release their lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubhttp-release-lock', 'boundary:closed'), ('guard-broken:hubhttp-release-lock', 'risk:boundary-broken')),
    'hubclient-lease-ms': ('W144A member hub and discovery boundary for seat leases last forty-five seconds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubclient-lease-ms', 'boundary:closed'), ('guard-broken:hubclient-lease-ms', 'risk:boundary-broken')),
    'hubclient-revoked-terminal': ('W144A member hub and discovery boundary for a revoked seat lease can never leave the revoked state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubclient-revoked-terminal', 'boundary:closed'), ('guard-broken:hubclient-revoked-terminal', 'risk:boundary-broken')),
    'hubclient-verify-window': ('W144A member hub and discovery boundary for lease verification rejects future or stale verification times: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubclient-verify-window', 'boundary:closed'), ('guard-broken:hubclient-verify-window', 'risk:boundary-broken')),
    'hubclient-not-paired': ('W144A member hub and discovery boundary for authed hub calls without a helper token fail before any request: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubclient-not-paired', 'boundary:closed'), ('guard-broken:hubclient-not-paired', 'risk:boundary-broken')),
    'hubclient-network-masked': ('W144A member hub and discovery boundary for network failures are masked as status zero hub errors: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubclient-network-masked', 'boundary:closed'), ('guard-broken:hubclient-network-masked', 'risk:boundary-broken')),
    'hubclient-204': ('W144A member hub and discovery boundary for empty hub responses decode as undefined: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hubclient-204', 'boundary:closed'), ('guard-broken:hubclient-204', 'risk:boundary-broken')),
    'scancache-ttl-default': ('W144A member hub and discovery boundary for agent scans are cached for five minutes by default: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scancache-ttl-default', 'boundary:closed'), ('guard-broken:scancache-ttl-default', 'risk:boundary-broken')),
    'scancache-ttl-invalid': ('W144A member hub and discovery boundary for invalid agent scan TTLs are refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scancache-ttl-invalid', 'boundary:closed'), ('guard-broken:scancache-ttl-invalid', 'risk:boundary-broken')),
    'scancache-clone': ('W144A member hub and discovery boundary for cached agent rows are cloned per item on the way out: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scancache-clone', 'boundary:closed'), ('guard-broken:scancache-clone', 'risk:boundary-broken')),
    'scancache-fresh-hit': ('W144A member hub and discovery boundary for fresh cache snapshots are served without rescanning: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scancache-fresh-hit', 'boundary:closed'), ('guard-broken:scancache-fresh-hit', 'risk:boundary-broken')),
    'scancache-invalidate': ('W144A member hub and discovery boundary for invalidation bumps the scan generation so stale scans cannot publish: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:scancache-invalidate', 'boundary:closed'), ('guard-broken:scancache-invalidate', 'risk:boundary-broken')),
    'pairing-label-codepoints': ('W144A member hub and discovery boundary for device labels are capped at twenty-four unicode code points: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-label-codepoints', 'boundary:closed'), ('guard-broken:pairing-label-codepoints', 'risk:boundary-broken')),
    'pairing-label-controls': ('W144A member hub and discovery boundary for device labels with control characters are refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-label-controls', 'boundary:closed'), ('guard-broken:pairing-label-controls', 'risk:boundary-broken')),
    'pairing-symlink-skip': ('W144A member hub and discovery boundary for symlinked install artifacts are skipped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:pairing-symlink-skip', 'boundary:closed'), ('guard-broken:pairing-symlink-skip', 'risk:boundary-broken')),
    'knownagents-octet-guard': ('W144A member hub and discovery boundary for gateway IPv4 octets above 255 are refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:knownagents-octet-guard', 'boundary:closed'), ('guard-broken:knownagents-octet-guard', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model84[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 144A model84 boundary",
    )
