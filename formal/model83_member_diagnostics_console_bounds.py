"""member diagnostics, owner console preview and pointer beacon bounds (Wave 142A model83).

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

MODEL = 'wave142a-member-diagnostics-console-boundary'

CASE_ORDER = (
    'diag-sens-key-cookie-session',
    'diag-url-query-userinfo-redacted',
    'diag-upper-env-assignment-redacted',
    'diag-bare-sensitive-token-redacted',
    'diag-home-collapsed-only-if-longer-than-one',
    'diag-quoted-json-double-key-redacted',
    'diag-quoted-json-single-key-redacted',
    'diag-cookie-header-whole-line-redacted',
    'diag-basic-credential-redacted',
    'diag-authorization-residue-redacted',
    'diag-string-tail-capped',
    'console-string-preview-sixty-char-cap',
    'console-secret-param-keys-length-only',
    'console-sensitive-param-key-length-only',
    'console-nonsensitive-falls-through-to-preview',
    'console-preview-built-per-key',
    'beacon-message-id-shape',
    'beacon-recipient-shape-or-broadcast',
    'beacon-reducer-constructor-member-only',
    'beacon-same-seq-duplicate-or-conflict',
    'beacon-snapshot-reactions-and-pin-only',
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
    'diag-sens-key-cookie-session': ('W142A diag boundary for sensitive object key set includes cookie and session names so those values are redacted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-sens-key-cookie-session', 'boundary:closed'), ('guard-broken:diag-sens-key-cookie-session', 'risk:boundary-broken')),
    'diag-url-query-userinfo-redacted': ('W142A diag boundary for url query values and userinfo are redacted in diagnostic text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-url-query-userinfo-redacted', 'boundary:closed'), ('guard-broken:diag-url-query-userinfo-redacted', 'risk:boundary-broken')),
    'diag-upper-env-assignment-redacted': ('W142A diag boundary for uppercase sensitive env assignments are redacted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-upper-env-assignment-redacted', 'boundary:closed'), ('guard-broken:diag-upper-env-assignment-redacted', 'risk:boundary-broken')),
    'diag-bare-sensitive-token-redacted': ('W142A diag boundary for bare sensitive token names are redacted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-bare-sensitive-token-redacted', 'boundary:closed'), ('guard-broken:diag-bare-sensitive-token-redacted', 'risk:boundary-broken')),
    'diag-home-collapsed-only-if-longer-than-one': ('W142A diag boundary for home path collapse requires a home longer than one character: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-home-collapsed-only-if-longer-than-one', 'boundary:closed'), ('guard-broken:diag-home-collapsed-only-if-longer-than-one', 'risk:boundary-broken')),
    'diag-quoted-json-double-key-redacted': ('W142A diag boundary for double-quoted json sensitive keys have their whole value replaced: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-quoted-json-double-key-redacted', 'boundary:closed'), ('guard-broken:diag-quoted-json-double-key-redacted', 'risk:boundary-broken')),
    'diag-quoted-json-single-key-redacted': ('W142A diag boundary for single-quoted json sensitive keys have their whole value replaced: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-quoted-json-single-key-redacted', 'boundary:closed'), ('guard-broken:diag-quoted-json-single-key-redacted', 'risk:boundary-broken')),
    'diag-cookie-header-whole-line-redacted': ('W142A diag boundary for cookie and set-cookie header lines are replaced as a whole line: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-cookie-header-whole-line-redacted', 'boundary:closed'), ('guard-broken:diag-cookie-header-whole-line-redacted', 'risk:boundary-broken')),
    'diag-basic-credential-redacted': ('W142A diag boundary for basic credential payload is replaced with a fixed redaction marker: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-basic-credential-redacted', 'boundary:closed'), ('guard-broken:diag-basic-credential-redacted', 'risk:boundary-broken')),
    'diag-authorization-residue-redacted': ('W142A diag boundary for authorization residue after the redaction marker is also redacted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-authorization-residue-redacted', 'boundary:closed'), ('guard-broken:diag-authorization-residue-redacted', 'risk:boundary-broken')),
    'diag-string-tail-capped': ('W142A diag boundary for string diagnostic fields keep only the bounded tail: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:diag-string-tail-capped', 'boundary:closed'), ('guard-broken:diag-string-tail-capped', 'risk:boundary-broken')),
    'console-string-preview-sixty-char-cap': ('W142A console boundary for console string previews are capped at sixty characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-string-preview-sixty-char-cap', 'boundary:closed'), ('guard-broken:console-string-preview-sixty-char-cap', 'risk:boundary-broken')),
    'console-secret-param-keys-length-only': ('W142A console boundary for secret param keys preview only a length for strings: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-secret-param-keys-length-only', 'boundary:closed'), ('guard-broken:console-secret-param-keys-length-only', 'risk:boundary-broken')),
    'console-sensitive-param-key-length-only': ('W142A console boundary for sensitive param keys preview only a length and never content: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-sensitive-param-key-length-only', 'boundary:closed'), ('guard-broken:console-sensitive-param-key-length-only', 'risk:boundary-broken')),
    'console-nonsensitive-falls-through-to-preview': ('W142A console boundary for non-sensitive param keys fall through to the bounded preview: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-nonsensitive-falls-through-to-preview', 'boundary:closed'), ('guard-broken:console-nonsensitive-falls-through-to-preview', 'risk:boundary-broken')),
    'console-preview-built-per-key': ('W142A console boundary for consent state preview is built per param key through the guarded preview: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-preview-built-per-key', 'boundary:closed'), ('guard-broken:console-preview-built-per-key', 'risk:boundary-broken')),
    'beacon-message-id-shape': ('W142A beacon boundary for pointer beacon message ids are confined to a bounded alphanumeric shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:beacon-message-id-shape', 'boundary:closed'), ('guard-broken:beacon-message-id-shape', 'risk:boundary-broken')),
    'beacon-recipient-shape-or-broadcast': ('W142A beacon boundary for pointer beacon recipient must be broadcast or a forty-hex address: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:beacon-recipient-shape-or-broadcast', 'boundary:closed'), ('guard-broken:beacon-recipient-shape-or-broadcast', 'risk:boundary-broken')),
    'beacon-reducer-constructor-member-only': ('W142A beacon boundary for pointer beacon reducer options carry only the injected membership predicate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:beacon-reducer-constructor-member-only', 'boundary:closed'), ('guard-broken:beacon-reducer-constructor-member-only', 'risk:boundary-broken')),
    'beacon-same-seq-duplicate-or-conflict': ('W142A beacon boundary for same sequence with same signature is duplicate and different signature is conflict: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:beacon-same-seq-duplicate-or-conflict', 'boundary:closed'), ('guard-broken:beacon-same-seq-duplicate-or-conflict', 'risk:boundary-broken')),
    'beacon-snapshot-reactions-and-pin-only': ('W142A beacon boundary for pointer beacon snapshot returns only reactions and the pinned message id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:beacon-snapshot-reactions-and-pin-only', 'boundary:closed'), ('guard-broken:beacon-snapshot-reactions-and-pin-only', 'risk:boundary-broken')),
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
