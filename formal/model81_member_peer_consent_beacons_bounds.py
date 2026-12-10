"""member peer consent/beacon boundary (Wave 138A model81).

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

MODEL = 'wave138a-consent-beacon-boundary'

CASE_ORDER = (
    'consent-beacon-normalize-risk',
    'consent-beacon-expiry-missing-once',
    'consent-beacon-expiry-nonfinite-once',
    'consent-beacon-expiry-expired-honest',
    'consent-beacon-expiry-sixty-once',
    'consent-beacon-unknown-scope-fallback',
    'consent-beacon-can-revoke-approved-only',
    'consent-beacon-allow-bulk-not-high',
    'consent-beacon-purpose-empty-fallback',
    'consent-beacon-mask-secret-short',
    'consent-beacon-glyphs-closed-enum',
    'consent-beacon-build-bad-message-id',
    'consent-beacon-build-bad-conv-seq',
    'consent-beacon-build-bad-glyph',
    'consent-beacon-build-glyph-only-reaction',
    'consent-beacon-build-bad-recipient',
    'consent-beacon-build-bad-request-id',
    'consent-beacon-decode-nonstring-null',
    'consent-beacon-decode-wrong-kind-null',
    'consent-beacon-reducer-not-member',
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
    'consent-beacon-normalize-risk': ('W133D consent boundary for normalizeRisk: only low/medium/high survive, else fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-normalize-risk', "boundary:closed"), ('guard-broken:consent-beacon-normalize-risk', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-expiry-missing-once': ('W133D consent boundary for humanizeExpiry missing expiry: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-expiry-missing-once', "boundary:closed"), ('guard-broken:consent-beacon-expiry-missing-once', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-expiry-nonfinite-once': ('W133D consent boundary for humanizeExpiry nonfinite expiry: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-expiry-nonfinite-once', "boundary:closed"), ('guard-broken:consent-beacon-expiry-nonfinite-once', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-expiry-expired-honest': ('W133D consent boundary for humanizeExpiry expired label: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-expiry-expired-honest', "boundary:closed"), ('guard-broken:consent-beacon-expiry-expired-honest', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-expiry-sixty-once': ('W133D consent boundary for humanizeExpiry sixty-second once: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-expiry-sixty-once', "boundary:closed"), ('guard-broken:consent-beacon-expiry-sixty-once', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-unknown-scope-fallback': ('W133D consent boundary for consentCardView unknown scope fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-unknown-scope-fallback', "boundary:closed"), ('guard-broken:consent-beacon-unknown-scope-fallback', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-can-revoke-approved-only': ('W133D consent boundary for consentCardView canRevoke approved only: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-can-revoke-approved-only', "boundary:closed"), ('guard-broken:consent-beacon-can-revoke-approved-only', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-allow-bulk-not-high': ('W133D consent boundary for consentCardView allowBulk high-risk ban: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-allow-bulk-not-high', "boundary:closed"), ('guard-broken:consent-beacon-allow-bulk-not-high', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-purpose-empty-fallback': ('W133D consent boundary for consentCardView empty purpose fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-purpose-empty-fallback', "boundary:closed"), ('guard-broken:consent-beacon-purpose-empty-fallback', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-mask-secret-short': ('W133D consent boundary for maskSecretValue short secret mask: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-mask-secret-short', "boundary:closed"), ('guard-broken:consent-beacon-mask-secret-short', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-glyphs-closed-enum': ('W133D beacon boundary for POINTER_GLYPHS closed enum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-glyphs-closed-enum', "boundary:closed"), ('guard-broken:consent-beacon-glyphs-closed-enum', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-build-bad-message-id': ('W133D beacon boundary for buildPointerBeacon bad message id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-build-bad-message-id', "boundary:closed"), ('guard-broken:consent-beacon-build-bad-message-id', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-build-bad-conv-seq': ('W133D beacon boundary for buildPointerBeacon bad conv seq: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-build-bad-conv-seq', "boundary:closed"), ('guard-broken:consent-beacon-build-bad-conv-seq', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-build-bad-glyph': ('W133D beacon boundary for buildPointerBeacon bad glyph: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-build-bad-glyph', "boundary:closed"), ('guard-broken:consent-beacon-build-bad-glyph', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-build-glyph-only-reaction': ('W133D beacon boundary for buildPointerBeacon glyph only for reaction: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-build-glyph-only-reaction', "boundary:closed"), ('guard-broken:consent-beacon-build-glyph-only-reaction', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-build-bad-recipient': ('W133D beacon boundary for buildPointerBeacon bad recipient: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-build-bad-recipient', "boundary:closed"), ('guard-broken:consent-beacon-build-bad-recipient', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-build-bad-request-id': ('W133D beacon boundary for buildPointerBeacon bad request id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-build-bad-request-id', "boundary:closed"), ('guard-broken:consent-beacon-build-bad-request-id', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-decode-nonstring-null': ('W133D beacon boundary for decodePointerBeacon nonstring null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-decode-nonstring-null', "boundary:closed"), ('guard-broken:consent-beacon-decode-nonstring-null', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-decode-wrong-kind-null': ('W133D beacon boundary for decodePointerBeacon wrong kind null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-decode-wrong-kind-null', "boundary:closed"), ('guard-broken:consent-beacon-decode-wrong-kind-null', "risk:consent-beacon-boundary-broken")),
    'consent-beacon-reducer-not-member': ('W133D beacon boundary for PointerBeaconReducer not_member drop: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-beacon-reducer-not-member', "boundary:closed"), ('guard-broken:consent-beacon-reducer-not-member', "risk:consent-beacon-boundary-broken"))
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
        action="commit the modeled Wave 138A consent-beacon boundary",
    )
