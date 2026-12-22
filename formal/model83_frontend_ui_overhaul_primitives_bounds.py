"""frontend atmosphere toast brand landing login recovery and peek primitives (Wave 142A model83).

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

MODEL = 'wave142a-frontend-ui-primitives-boundary'

CASE_ORDER = (
    'atmo-dormant-or-reduced-motion-idle',
    'atmo-timer-stage-landing-only',
    'atmo-hidden-document-skips-step',
    'atmo-phase-base-mod-eight',
    'atmo-phase-step-mod-eight',
    'toast-danger-eight-second-life',
    'toast-sonner-lazily-imported',
    'toast-arms-only-with-items',
    'toast-unarmed-renders-null',
    'brand-name-trimmed-lowercased',
    'brand-grok-xai-alias',
    'brand-icon-current-color-stroke',
    'brand-named-fallback-agent',
    'landing-atmosphere-lazy',
    'landing-brand-color-lazy',
    'landing-start-href-auth-aware',
    'login-atmosphere-lazy',
    'login-otp-length-six',
    'recovery-try-requires-saved',
    'recovery-family-requires-tried',
    'peek-composing-or-ime-space-ignored',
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
    'atmo-dormant-or-reduced-motion-idle': ('W142A atmo boundary for atmosphere timer stays idle when dormant or reduced motion is preferred: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:atmo-dormant-or-reduced-motion-idle', 'boundary:closed'), ('guard-broken:atmo-dormant-or-reduced-motion-idle', 'risk:boundary-broken')),
    'atmo-timer-stage-landing-only': ('W142A atmo boundary for atmosphere auto pulse runs only in stage and landing modes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:atmo-timer-stage-landing-only', 'boundary:closed'), ('guard-broken:atmo-timer-stage-landing-only', 'risk:boundary-broken')),
    'atmo-hidden-document-skips-step': ('W142A atmo boundary for atmosphere step skips while the document is hidden: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:atmo-hidden-document-skips-step', 'boundary:closed'), ('guard-broken:atmo-hidden-document-skips-step', 'risk:boundary-broken')),
    'atmo-phase-base-mod-eight': ('W142A atmo boundary for atmosphere base phase is the seed modulo eight: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:atmo-phase-base-mod-eight', 'boundary:closed'), ('guard-broken:atmo-phase-base-mod-eight', 'risk:boundary-broken')),
    'atmo-phase-step-mod-eight': ('W142A atmo boundary for atmosphere phase advances modulo eight: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:atmo-phase-step-mod-eight', 'boundary:closed'), ('guard-broken:atmo-phase-step-mod-eight', 'risk:boundary-broken')),
    'toast-danger-eight-second-life': ('W142A toast boundary for danger toasts live eight seconds and others five: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:toast-danger-eight-second-life', 'boundary:closed'), ('guard-broken:toast-danger-eight-second-life', 'risk:boundary-broken')),
    'toast-sonner-lazily-imported': ('W142A toast boundary for sonner toaster is lazily imported: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:toast-sonner-lazily-imported', 'boundary:closed'), ('guard-broken:toast-sonner-lazily-imported', 'risk:boundary-broken')),
    'toast-arms-only-with-items': ('W142A toast boundary for toast container arms only after the first item appears: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:toast-arms-only-with-items', 'boundary:closed'), ('guard-broken:toast-arms-only-with-items', 'risk:boundary-broken')),
    'toast-unarmed-renders-null': ('W142A toast boundary for unarmed toast container renders null without loading the toaster: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:toast-unarmed-renders-null', 'boundary:closed'), ('guard-broken:toast-unarmed-renders-null', 'risk:boundary-broken')),
    'brand-name-trimmed-lowercased': ('W142A brand boundary for brand key lookup trims and lowercases the name: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:brand-name-trimmed-lowercased', 'boundary:closed'), ('guard-broken:brand-name-trimmed-lowercased', 'risk:boundary-broken')),
    'brand-grok-xai-alias': ('W142A brand boundary for brand key lookup maps grok and xai names to grok: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:brand-grok-xai-alias', 'boundary:closed'), ('guard-broken:brand-grok-xai-alias', 'risk:boundary-broken')),
    'brand-icon-current-color-stroke': ('W142A brand boundary for brand icon strokes with current color: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:brand-icon-current-color-stroke', 'boundary:closed'), ('guard-broken:brand-icon-current-color-stroke', 'risk:boundary-broken')),
    'brand-named-fallback-agent': ('W142A brand boundary for named brand icon falls back to the agent kind: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:brand-named-fallback-agent', 'boundary:closed'), ('guard-broken:brand-named-fallback-agent', 'risk:boundary-broken')),
    'landing-atmosphere-lazy': ('W142A landing boundary for landing atmosphere wallpaper is lazily imported: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:landing-atmosphere-lazy', 'boundary:closed'), ('guard-broken:landing-atmosphere-lazy', 'risk:boundary-broken')),
    'landing-brand-color-lazy': ('W142A landing boundary for landing brand color icons are lazily imported: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:landing-brand-color-lazy', 'boundary:closed'), ('guard-broken:landing-brand-color-lazy', 'risk:boundary-broken')),
    'landing-start-href-auth-aware': ('W142A landing boundary for landing start href depends on authentication state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:landing-start-href-auth-aware', 'boundary:closed'), ('guard-broken:landing-start-href-auth-aware', 'risk:boundary-broken')),
    'login-atmosphere-lazy': ('W142A login boundary for login atmosphere wallpaper is lazily imported: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:login-atmosphere-lazy', 'boundary:closed'), ('guard-broken:login-atmosphere-lazy', 'risk:boundary-broken')),
    'login-otp-length-six': ('W142A login boundary for login otp length is fixed at six digits: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:login-otp-length-six', 'boundary:closed'), ('guard-broken:login-otp-length-six', 'risk:boundary-broken')),
    'recovery-try-requires-saved': ('W142A recovery boundary for recovery try step requires the saved step first: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:recovery-try-requires-saved', 'boundary:closed'), ('guard-broken:recovery-try-requires-saved', 'risk:boundary-broken')),
    'recovery-family-requires-tried': ('W142A recovery boundary for recovery family step requires the try step first: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:recovery-family-requires-tried', 'boundary:closed'), ('guard-broken:recovery-family-requires-tried', 'risk:boundary-broken')),
    'peek-composing-or-ime-space-ignored': ('W142A peek boundary for space peek key ignores composing and ime confirm keycodes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:peek-composing-or-ime-space-ignored', 'boundary:closed'), ('guard-broken:peek-composing-or-ime-space-ignored', 'risk:boundary-broken')),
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
