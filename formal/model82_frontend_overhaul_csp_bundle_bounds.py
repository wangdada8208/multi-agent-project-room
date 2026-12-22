"""frontend overhaul CSP and bundle bounds (Wave 139A model82).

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

MODEL = 'wave139a-frontend-csp-bundle-boundary'

CASE_ORDER = (
    'nginx-csp-default-src-none',
    'nginx-csp-style-src-self-hash',
    'nginx-csp-object-src-none',
    'nginx-csp-frame-ancestors-none',
    'nginx-nosniff-header',
    'nginx-referrer-no-referrer',
    'nginx-x-frame-options-deny',
    'nginx-permissions-policy-none',
    'nginx-access-log-off',
    'vite-external-injected-styles-plugin',
    'vite-injected-style-call-stripped',
    'vite-glisse-style-stripped',
    'vite-react-namespace-interop-scope',
    'vite-manualchunks-xmtp-isolated',
    'vite-manualchunks-vendor-react',
    'vite-assets-inline-fonts-excluded',
    'appshell-appshell-css-import',
    'tokens-tailwind-source-none-import',
    'tokens-bg-window-token',
    'xmtpunlock-unlock-static-css-import',
    'xmtpunlock-unlocked-key-handoff-only',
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
    'nginx-csp-default-src-none': ('W140 frontend overhaul CSP bundle boundary for CSP default-src none: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-csp-default-src-none', "boundary:closed"), ('guard-broken:nginx-csp-default-src-none', "risk:boundary-broken")),
    'nginx-csp-style-src-self-hash': ('W140 frontend overhaul CSP bundle boundary for CSP style-src self with pinned hash and no unsafe-inline: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-csp-style-src-self-hash', "boundary:closed"), ('guard-broken:nginx-csp-style-src-self-hash', "risk:boundary-broken")),
    'nginx-csp-object-src-none': ('W140 frontend overhaul CSP bundle boundary for CSP object-src none: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-csp-object-src-none', "boundary:closed"), ('guard-broken:nginx-csp-object-src-none', "risk:boundary-broken")),
    'nginx-csp-frame-ancestors-none': ('W140 frontend overhaul CSP bundle boundary for CSP frame-ancestors none: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-csp-frame-ancestors-none', "boundary:closed"), ('guard-broken:nginx-csp-frame-ancestors-none', "risk:boundary-broken")),
    'nginx-nosniff-header': ('W140 frontend overhaul CSP bundle boundary for X-Content-Type-Options nosniff at server scope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-nosniff-header', "boundary:closed"), ('guard-broken:nginx-nosniff-header', "risk:boundary-broken")),
    'nginx-referrer-no-referrer': ('W140 frontend overhaul CSP bundle boundary for Referrer-Policy no-referrer at server scope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-referrer-no-referrer', "boundary:closed"), ('guard-broken:nginx-referrer-no-referrer', "risk:boundary-broken")),
    'nginx-x-frame-options-deny': ('W140 frontend overhaul CSP bundle boundary for X-Frame-Options DENY at server scope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-x-frame-options-deny', "boundary:closed"), ('guard-broken:nginx-x-frame-options-deny', "risk:boundary-broken")),
    'nginx-permissions-policy-none': ('W140 frontend overhaul CSP bundle boundary for Permissions-Policy disables camera microphone geolocation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-permissions-policy-none', "boundary:closed"), ('guard-broken:nginx-permissions-policy-none', "risk:boundary-broken")),
    'nginx-access-log-off': ('W140 frontend overhaul CSP bundle boundary for access log off so capability URLs are never logged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nginx-access-log-off', "boundary:closed"), ('guard-broken:nginx-access-log-off', "risk:boundary-broken")),
    'vite-external-injected-styles-plugin': ('W140 frontend overhaul CSP bundle boundary for externalInjectedStyles build plugin strips runtime style injection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-external-injected-styles-plugin', "boundary:closed"), ('guard-broken:vite-external-injected-styles-plugin', "risk:boundary-broken")),
    'vite-injected-style-call-stripped': ('W140 frontend overhaul CSP bundle boundary for injected style call removed from sonner and vaul bundles: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-injected-style-call-stripped', "boundary:closed"), ('guard-broken:vite-injected-style-call-stripped', "risk:boundary-broken")),
    'vite-glisse-style-stripped': ('W140 frontend overhaul CSP bundle boundary for glisse runtime style injection removed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-glisse-style-stripped', "boundary:closed"), ('guard-broken:vite-glisse-style-stripped', "risk:boundary-broken")),
    'vite-react-namespace-interop-scope': ('W140 frontend overhaul CSP bundle boundary for reactNamespaceInterop limited to cmdk vaul radix-ui build scope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-react-namespace-interop-scope', "boundary:closed"), ('guard-broken:vite-react-namespace-interop-scope', "risk:boundary-broken")),
    'vite-manualchunks-xmtp-isolated': ('W140 frontend overhaul CSP bundle boundary for manualChunks leaves XMTP wasm primitives unchunked and isolated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-manualchunks-xmtp-isolated', "boundary:closed"), ('guard-broken:vite-manualchunks-xmtp-isolated', "risk:boundary-broken")),
    'vite-manualchunks-vendor-react': ('W140 frontend overhaul CSP bundle boundary for manualChunks vendor-react chunk boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-manualchunks-vendor-react', "boundary:closed"), ('guard-broken:vite-manualchunks-vendor-react', "risk:boundary-broken")),
    'vite-assets-inline-fonts-excluded': ('W140 frontend overhaul CSP bundle boundary for font assets never inlined against font-src self: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:vite-assets-inline-fonts-excluded', "boundary:closed"), ('guard-broken:vite-assets-inline-fonts-excluded', "risk:boundary-broken")),
    'appshell-appshell-css-import': ('W140 frontend overhaul CSP bundle boundary for AppShell imports its own static css not legacy skins: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:appshell-appshell-css-import', "boundary:closed"), ('guard-broken:appshell-appshell-css-import', "risk:boundary-broken")),
    'tokens-tailwind-source-none-import': ('W140 frontend overhaul CSP bundle boundary for tokens.css tailwind source-none import boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tokens-tailwind-source-none-import', "boundary:closed"), ('guard-broken:tokens-tailwind-source-none-import', "risk:boundary-broken")),
    'tokens-bg-window-token': ('W140 frontend overhaul CSP bundle boundary for new design tokens carry no legacy gallery variables: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tokens-bg-window-token', "boundary:closed"), ('guard-broken:tokens-bg-window-token', "risk:boundary-broken")),
    'xmtpunlock-unlock-static-css-import': ('W140 frontend overhaul CSP bundle boundary for unlock styles ship as static css not runtime style injection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xmtpunlock-unlock-static-css-import', "boundary:closed"), ('guard-broken:xmtpunlock-unlock-static-css-import', "risk:boundary-broken")),
    'xmtpunlock-unlocked-key-handoff-only': ('W140 frontend overhaul CSP bundle boundary for unlocked key handed off only after unlock succeeds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xmtpunlock-unlocked-key-handoff-only', "boundary:closed"), ('guard-broken:xmtpunlock-unlocked-key-handoff-only', "risk:boundary-broken")),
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
