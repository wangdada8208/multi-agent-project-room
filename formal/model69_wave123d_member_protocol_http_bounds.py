"""Model 69 — wave123d member protocol http boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave123d-member-protocol-http-boundary'

CASE_ORDER = ('chunked-frame-always-closed', 'plain-text-passes-unmodified', 'oversized-inline-closed', 'invalid-json-frame-closed', 'inline-text-wellformed-utf16', 'exact-v1-kind-required', 'envelope-version-one', 'bucket-and-sha256-exact', 'iv-ciphertext-lengths-exact', 'attachment-key-exactly-32', 'history-sentatns-closed-types', 'history-ms-projection-exact', 'history-future-skew-closed', 'history-page-order-nondecreasing', 'history-tie-overflow-closed', 'helper-security-headers-always', 'helper-absolute-target-closed', 'gmail-receipt-error-body-cancelled', 'gmail-send-error-body-cancelled', 'calendar-error-body-cancelled')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'chunked-frame-always-closed': ('chunked ciphertext attachment frames are never treated as room text', ('guard:chunked-frame-always-closed', 'boundary:closed'), ('guard-broken:chunked-frame-always-closed', 'risk:ciphertext-enters-prompt-or-inbox')),
    'plain-text-passes-unmodified': ('non-attachment room content passes through unmodified', ('guard:plain-text-passes-unmodified', 'boundary:closed'), ('guard-broken:plain-text-passes-unmodified', 'risk:ordinary-message-lost')),
    'oversized-inline-closed': ('an inline attachment frame over the byte ceiling is closed before parsing', ('guard:oversized-inline-closed', 'boundary:closed'), ('guard-broken:oversized-inline-closed', 'risk:oversized-frame-allocated')),
    'invalid-json-frame-closed': ('malformed attachment JSON fails closed with no extracted text', ('guard:invalid-json-frame-closed', 'boundary:closed'), ('guard-broken:invalid-json-frame-closed', 'risk:malformed-frame-smuggles-instructions')),
    'inline-text-wellformed-utf16': ('inline attachment text must be well-formed UTF-16 before entering processing', ('guard:inline-text-wellformed-utf16', 'boundary:closed'), ('guard-broken:inline-text-wellformed-utf16', 'risk:lone-surrogate-corrupts-text-pipeline')),
    'exact-v1-kind-required': ('only exact version-one encrypted-attachment control frames can expose text', ('guard:exact-v1-kind-required', 'boundary:closed'), ('guard-broken:exact-v1-kind-required', 'risk:wrong-frame-type-trusted')),
    'envelope-version-one': ('the attachment envelope version must be exactly one', ('guard:envelope-version-one', 'boundary:closed'), ('guard-broken:envelope-version-one', 'risk:unknown-envelope-trusted')),
    'bucket-and-sha256-exact': ('attachment ciphertext size must use the closed bucket set and the hash must be exactly SHA-256 hex', ('guard:bucket-and-sha256-exact', 'boundary:closed'), ('guard-broken:bucket-and-sha256-exact', 'risk:size-or-integrity-shape-confused')),
    'iv-ciphertext-lengths-exact': ('metadata IV must decode to twelve bytes and ciphertext must exactly fill its declared bucket', ('guard:iv-ciphertext-lengths-exact', 'boundary:closed'), ('guard-broken:iv-ciphertext-lengths-exact', 'risk:malformed-envelope-accepted')),
    'attachment-key-exactly-32': ('the inline attachment key must decode to exactly thirty-two bytes', ('guard:attachment-key-exactly-32', 'boundary:closed'), ('guard-broken:attachment-key-exactly-32', 'risk:wrong-key-shape-trusted')),
    'history-sentatns-closed-types': ('history nanosecond timestamps accept only bounded nonnegative bigint number or decimal-string shapes', ('guard:history-sentatns-closed-types', 'boundary:closed'), ('guard-broken:history-sentatns-closed-types', 'risk:malformed-cursor-time-admitted')),
    'history-ms-projection-exact': ('the millisecond sentAt value must exactly project the nanosecond cursor', ('guard:history-ms-projection-exact', 'boundary:closed'), ('guard-broken:history-ms-projection-exact', 'risk:multi-device-time-inconsistency-captured')),
    'history-future-skew-closed': ('device-supplied history timestamps may not jump beyond the bounded clock-skew window', ('guard:history-future-skew-closed', 'boundary:closed'), ('guard-broken:history-future-skew-closed', 'risk:future-cursor-swallows-history')),
    'history-page-order-nondecreasing': ('history pages must arrive in nondecreasing timestamp order before capture', ('guard:history-page-order-nondecreasing', 'boundary:closed'), ('guard-broken:history-page-order-nondecreasing', 'risk:out-of-order-page-corrupts-cursor')),
    'history-tie-overflow-closed': ('equal timestamp pages expand the fetch limit only up to the closed tie ceiling', ('guard:history-tie-overflow-closed', 'boundary:closed'), ('guard-broken:history-tie-overflow-closed', 'risk:timestamp-tie-loops-forever')),
    'helper-security-headers-always': ('helper API responses always carry nosniff no-referrer and no-store security headers', ('guard:helper-security-headers-always', 'boundary:closed'), ('guard-broken:helper-security-headers-always', 'risk:local-api-response-cache-or-sniffing')),
    'helper-absolute-target-closed': ('absolute-form protocol-relative and control-character request targets fail closed as bad_request_target', ('guard:helper-absolute-target-closed', 'boundary:closed'), ('guard-broken:helper-absolute-target-closed', 'risk:absolute-url-crosses-local-host-boundary')),
    'gmail-receipt-error-body-cancelled': ('a failed Gmail receipt list response body is cancelled before throwing', ('guard:gmail-receipt-error-body-cancelled', 'boundary:closed'), ('guard-broken:gmail-receipt-error-body-cancelled', 'risk:keep-alive-resource-leak')),
    'gmail-send-error-body-cancelled': ('a non-success Gmail send response body is cancelled before receipt classification', ('guard:gmail-send-error-body-cancelled', 'boundary:closed'), ('guard-broken:gmail-send-error-body-cancelled', 'risk:send-response-resource-leak')),
    'calendar-error-body-cancelled': ('a failed calendar freeBusy response body is cancelled before throwing', ('guard:calendar-error-body-cancelled', 'boundary:closed'), ('guard-broken:calendar-error-body-cancelled', 'risk:calendar-response-resource-leak')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model69[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 126A production boundary",
    )
