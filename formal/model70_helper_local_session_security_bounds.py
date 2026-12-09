"""Model 70 — helper local session and capability security boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'helper-local-session-security-boundary'

CASE_ORDER = ('pause-resume-owner-write-classification', 'session-mode-routes-narrow-classification', 'seatwrite-body-dependent-classification', 'uri-segment-decode-fails-closed', 'capability-compare-length-before-timing-safe', 'local-session-random-32-byte-capability', 'session-expiry-safe-integer-bounded', 'ambiguous-security-headers-forbidden', 'local-session-helper-token-reread', 'local-session-origin-and-capability-required', 'local-bootstrap-single-use', 'session-proof-seat-id-grammar', 'session-proof-exact-shape', 'session-proof-binds-helper-instance-seat-expiry', 'mode-capability-seat-scoped', 'pair-existing-requires-local-session', 'unpair-resets-local-session-and-bootstrap', 'owner-write-seat-create-requires-session', 'mode-hub-session-expiry-hmac-required', 'pause-resume-delete-require-local-session')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'pause-resume-owner-write-classification': ('pause and resume routes are owner-write rather than the narrower seat-mode capability class', ('guard:pause-resume-owner-write-classification', 'boundary:closed'), ('guard-broken:pause-resume-owner-write-classification', 'risk:seat-mode-capability-escalates-to-process-control')),
    'session-mode-routes-narrow-classification': ('session proof and response-mode routes use the narrow seat-mode write class', ('guard:session-mode-routes-narrow-classification', 'boundary:closed'), ('guard-broken:session-mode-routes-narrow-classification', 'risk:overbroad-local-write-classification')),
    'seatwrite-body-dependent-classification': ('seat creation is classified only after body.via chooses local owner-write or ticket-write', ('guard:seatwrite-body-dependent-classification', 'boundary:closed'), ('guard-broken:seatwrite-body-dependent-classification', 'risk:ticket-write-confused-with-owner-write')),
    'uri-segment-decode-fails-closed': ('malformed URI route segments fail closed as bad_uri_segment', ('guard:uri-segment-decode-fails-closed', 'boundary:closed'), ('guard-broken:uri-segment-decode-fails-closed', 'risk:encoded-path-confusion')),
    'capability-compare-length-before-timing-safe': ('capability comparison requires equal byte length before timingSafeEqual', ('guard:capability-compare-length-before-timing-safe', 'boundary:closed'), ('guard-broken:capability-compare-length-before-timing-safe', 'risk:capability-comparison-type-confusion')),
    'local-session-random-32-byte-capability': ('each local session capability is fresh thirty-two byte randomness in base64url form', ('guard:local-session-random-32-byte-capability', 'boundary:closed'), ('guard-broken:local-session-random-32-byte-capability', 'risk:predictable-local-session-capability')),
    'session-expiry-safe-integer-bounded': ('session expiry must be a safe integer in the future and inside TTL plus clock skew', ('guard:session-expiry-safe-integer-bounded', 'boundary:closed'), ('guard-broken:session-expiry-safe-integer-bounded', 'risk:expired-or-unbounded-session-proof')),
    'ambiguous-security-headers-forbidden': ('missing or repeated host and repeated origin owner capability security headers fail closed', ('guard:ambiguous-security-headers-forbidden', 'boundary:closed'), ('guard-broken:ambiguous-security-headers-forbidden', 'risk:duplicate-header-smuggling')),
    'local-session-helper-token-reread': ('local session validation rereads the live helper token instead of trusting only the original snapshot', ('guard:local-session-helper-token-reread', 'boundary:closed'), ('guard-broken:local-session-helper-token-reread', 'risk:stale-helper-token-session-survives-repair')),
    'local-session-origin-and-capability-required': ('local session validation requires a same-origin browser or no browser origin plus the exact capability', ('guard:local-session-origin-and-capability-required', 'boundary:closed'), ('guard-broken:local-session-origin-and-capability-required', 'risk:cross-origin-local-session-use')),
    'local-bootstrap-single-use': ('the local session bootstrap is consumed before the replacement capability is issued', ('guard:local-bootstrap-single-use', 'boundary:closed'), ('guard-broken:local-bootstrap-single-use', 'risk:bootstrap-replay')),
    'session-proof-seat-id-grammar': ('session proof seat ids use the closed alphanumeric underscore dash grammar', ('guard:session-proof-seat-id-grammar', 'boundary:closed'), ('guard-broken:session-proof-seat-id-grammar', 'risk:seat-id-injection-in-session-proof')),
    'session-proof-exact-shape': ('session proofs must exactly contain ten digit expiry thirty-two hex salt and sixty-four hex signature fields', ('guard:session-proof-exact-shape', 'boundary:closed'), ('guard-broken:session-proof-exact-shape', 'risk:malformed-session-proof')),
    'session-proof-binds-helper-instance-seat-expiry': ('the session HMAC message binds helper id server instance seat id and expiry', ('guard:session-proof-binds-helper-instance-seat-expiry', 'boundary:closed'), ('guard-broken:session-proof-binds-helper-instance-seat-expiry', 'risk:session-proof-rebound-across-seat-or-instance')),
    'mode-capability-seat-scoped': ('response mode capabilities are HMACed per helper seat and expiry', ('guard:mode-capability-seat-scoped', 'boundary:closed'), ('guard-broken:mode-capability-seat-scoped', 'risk:mode-capability-reused-across-seats')),
    'pair-existing-requires-local-session': ('re-pairing an already paired helper requires a valid local session before pairing starts', ('guard:pair-existing-requires-local-session', 'boundary:closed'), ('guard-broken:pair-existing-requires-local-session', 'risk:cross-site-repairing')),
    'unpair-resets-local-session-and-bootstrap': ('successful unpair clears both the local session capability and any bootstrap secret', ('guard:unpair-resets-local-session-and-bootstrap', 'boundary:closed'), ('guard-broken:unpair-resets-local-session-and-bootstrap', 'risk:stale-local-capability-after-unpair')),
    'owner-write-seat-create-requires-session': ('local owner-write seat creation requires a local session after classification', ('guard:owner-write-seat-create-requires-session', 'boundary:closed'), ('guard-broken:owner-write-seat-create-requires-session', 'risk:browser-owner-write-without-session')),
    'mode-hub-session-expiry-hmac-required': ('Hub-originated mode changes require valid expiry and exact per-seat HMAC unless a local session exists', ('guard:mode-hub-session-expiry-hmac-required', 'boundary:closed'), ('guard-broken:mode-hub-session-expiry-hmac-required', 'risk:forged-hub-mode-change')),
    'pause-resume-delete-require-local-session': ('pause resume and delete seat routes all require a local session before dispatch', ('guard:pause-resume-delete-require-local-session', 'boundary:closed'), ('guard-broken:pause-resume-delete-require-local-session', 'risk:local-process-control-without-session')),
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
