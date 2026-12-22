"""Model 67 — Wave 113C frontend login, registration, and recovery boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave113c-frontend-login-register-recovery-boundary'

CASE_ORDER = ('route-register-path-opens-register', 'requireauth-next-includes-search-hash', 'login-route-keyed-by-search', 'safe-next-trims-before-policy', 'safe-next-empty-fallback-home', 'otp-nondigit-only-input-ignored', 'otp-partial-edit-preserves-unedited-slots', 'otp-paste-prevents-default-before-update', 'otp-backspace-empty-moves-to-previous', 'otp-arrow-navigation-clamped', 'otp-error-links-every-cell', 'friendly-error-hides-technical-detail', 'field-error-alert-stable-id', 'password-toggle-type-and-pressed-state', 'provider-requires-google-flag-and-client-id', 'provider-failure-disables-google', 'provider-late-response-cannot-write-unmounted', 'gis-existing-script-reused-no-duplicate', 'google-width-bounded-nonzero-deduped', 'google-render-replaces-children-before-rerender', 'google-observer-disconnects-on-cleanup', 'send-code-purpose-follows-active-mode', 'validation-order-deterministic-first-invalid', 'register-short-password-stays-local', 'mode-switch-clears-otp-and-messages')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'route-register-path-opens-register': ('the dedicated register route opens registration without relying on a mutable query parameter', ('path:/register', 'initial-mode:register'), ('path:/register', 'initial-mode:login')),
    'requireauth-next-includes-search-hash': ('protected-route redirects preserve path query and hash in the encoded login next target', ('path+search+hash', 'encoded-next'), ('path-only', 'query-hash-lost')),
    'login-route-keyed-by-search': ('login state is remounted when the search portion carrying next changes', ('key:search', 'next-change-isolated'), ('key:static', 'stale-next-or-credentials')),
    'safe-next-trims-before-policy': ('safe next validation trims whitespace before applying the internal-path policy', ('trim-first', 'policy-on-trimmed'), ('untrimmed-policy', 'whitespace-smuggling')),
    'safe-next-empty-fallback-home': ('missing or empty next values fall back to home instead of becoming navigation input', ('missing-next', 'fallback:/home'), ('missing-next', 'raw-empty-navigation')),
    'otp-nondigit-only-input-ignored': ('OTP edits containing no digits are ignored rather than erasing the current code', ('nondigit-input', 'return-before-state-write'), ('nondigit-input', 'slots-cleared')),
    'otp-partial-edit-preserves-unedited-slots': ('partial OTP edits splice only their covered slots and preserve every other digit', ('copy-current-slots', 'splice-covered-range-only'), ('replace-whole-code', 'unedited-slots-lost')),
    'otp-paste-prevents-default-before-update': ('OTP paste handling cancels the browser paste before applying the normalized digit model', ('preventDefault', 'clipboard-normalized-update'), ('browser-paste-first', 'raw-text-reaches-input')),
    'otp-backspace-empty-moves-to-previous': ('backspace in an empty OTP slot clears and focuses the previous slot', ('empty-slot-backspace', 'previous-cleared-and-focused'), ('empty-slot-backspace', 'current-or-all-slots-cleared')),
    'otp-arrow-navigation-clamped': ('OTP arrow navigation is clamped inside the six-slot boundary', ('focus-index-clamped', 'arrow-left-right-bounded'), ('focus-index-unclamped', 'focus-leaves-code-grid')),
    'otp-error-links-every-cell': ('an OTP validation error is exposed from every digit cell through shared aria wiring', ('each-cell-errorprops', 'aria-describedby-code-error'), ('only-top-error', 'cells-not-linked')),
    'friendly-error-hides-technical-detail': ('authentication errors suppress raw technical exception detail unless the server already supplies safe Chinese text', ('technical-token-blocked', 'fallback-safe-copy'), ('raw-exception-rendered', 'technical-detail-leaked')),
    'field-error-alert-stable-id': ('field errors use stable input-derived ids and alert semantics for assistive technology', ('stable-input-error-id', 'role:alert'), ('unlinked-error-text', 'screen-reader-misses-field')),
    'password-toggle-type-and-pressed-state': ('the password visibility control synchronizes input type label and pressed state', ('type-password-or-text', 'aria-pressed-synced'), ('type-without-state', 'control-state-misrepresented')),
    'provider-requires-google-flag-and-client-id': ('Google sign-in is enabled only when provider discovery returns both the flag and a nonempty client id', ('flag-and-client-id-required', 'otherwise-disabled'), ('flag-alone-enables', 'empty-client-id-reaches-google')),
    'provider-failure-disables-google': ('provider discovery failure disables Google sign-in and clears the client id', ('provider-error', 'google-disabled-client-cleared'), ('provider-error', 'stale-google-client-retained')),
    'provider-late-response-cannot-write-unmounted': ('late provider responses cannot write login state after the component unmounts', ('active-guard', 'cleanup-active-false'), ('late-response-writes', 'unmounted-state-update')),
    'gis-existing-script-reused-no-duplicate': ('an existing Google Identity script element is reused instead of duplicated', ('existing-script-listeners', 'no-duplicate-append'), ('new-script-per-attempt', 'duplicate-handlers')),
    'google-width-bounded-nonzero-deduped': ('Google button rendering uses a positive width capped at the form width and skips duplicate renders', ('width:min336', 'zero-duplicate-skipped'), ('width-unbounded-or-zero', 'layout-loop')),
    'google-render-replaces-children-before-rerender': ('Google button rerenders remove the previous child tree before rendering a replacement', ('replace-children', 'then-render-button'), ('append-without-clear', 'duplicate-google-buttons')),
    'google-observer-disconnects-on-cleanup': ('the Google button resize observer is disconnected when the effect cleans up', ('resize-observer', 'cleanup-disconnect'), ('observer-leaked', 'stale-container-render')),
    'send-code-purpose-follows-active-mode': ('email-code requests use the purpose of the active login or registration mode', ('active-purpose-mode', 'purpose-sent-exact'), ('wrong-purpose', 'code-rejected-or-confused')),
    'validation-order-deterministic-first-invalid': ('validation focuses the first invalid field in one deterministic identifier email code password order', ('fixed-field-order', 'first-invalid-focused'), ('unordered-errors', 'focus-jumps-or-lost')),
    'register-short-password-stays-local': ('a short registration password produces a local field error before any network submit', ('password<8', 'local-error-before-submit'), ('password<8', 'network-register-attempted')),
    'mode-switch-clears-otp-and-messages': ('switching authentication mode clears prior OTP digits and all visible messages', ('switch-mode', 'messages-and-code-cleared'), ('switch-mode', 'stale-code-or-error-carried')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model67[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 124A production boundary",
    )
