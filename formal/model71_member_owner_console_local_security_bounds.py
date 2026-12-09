"""Model 71 — member owner console local security boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'member-owner-console-local-security-boundary'

CASE_ORDER = ('console-csp-sha256-framing', 'state-consents-redacted', 'state-inbox-redacted', 'state-ledger-reason-sanitized', 'secret-params-never-preview-content', 'inbox-full-requires-owner', 'consent-detail-requires-owner', 'observer-write-routes-readonly', 'connect-approve-redirect-before-fetch', 'connect-deny-redirect-before-ledger', 'accounts-get-requires-owner', 'account-cred-path-before-write', 'account-cred-write-failure-rolls-back', 'shared-cred-file-preserved', 'triggers-get-requires-owner', 'trigger-list-hides-seen-ids', 'trigger-validation-before-add-refresh', 'activity-query-bounds-validated', 'activity-anchor-verified-before-use', 'activity-response-sanitized-event-id-exact')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'console-csp-sha256-framing': ('owner console HTML uses a sha256 script CSP with framing and base-uri closed', ('guard:console-csp-sha256-framing', 'boundary:closed'), ('guard-broken:console-csp-sha256-framing', 'risk:console-csp-sha256-framing-boundary-broken')),
    'state-consents-redacted': ('unauthenticated state lists consents only through parameter redaction', ('guard:state-consents-redacted', 'boundary:closed'), ('guard-broken:state-consents-redacted', 'risk:state-consents-redacted-boundary-broken')),
    'state-inbox-redacted': ('unauthenticated state lists inbox entries only through payload redaction', ('guard:state-inbox-redacted', 'boundary:closed'), ('guard-broken:state-inbox-redacted', 'risk:state-inbox-redacted-boundary-broken')),
    'state-ledger-reason-sanitized': ('unauthenticated state ledger entries pass through reason sanitization', ('guard:state-ledger-reason-sanitized', 'boundary:closed'), ('guard-broken:state-ledger-reason-sanitized', 'risk:state-ledger-reason-sanitized-boundary-broken')),
    'secret-params-never-preview-content': ('secret parameter keys render only lengths counts or types', ('guard:secret-params-never-preview-content', 'boundary:closed'), ('guard-broken:secret-params-never-preview-content', 'risk:secret-params-never-preview-content-boundary-broken')),
    'inbox-full-requires-owner': ('full inbox disclosure requires the owner header', ('guard:inbox-full-requires-owner', 'boundary:closed'), ('guard-broken:inbox-full-requires-owner', 'risk:inbox-full-requires-owner-boundary-broken')),
    'consent-detail-requires-owner': ('full consent parameters require the owner header', ('guard:consent-detail-requires-owner', 'boundary:closed'), ('guard-broken:consent-detail-requires-owner', 'risk:consent-detail-requires-owner-boundary-broken')),
    'observer-write-routes-readonly': ('observer role cannot submit requests action requests or tasks', ('guard:observer-write-routes-readonly', 'boundary:closed'), ('guard-broken:observer-write-routes-readonly', 'risk:observer-write-routes-readonly-boundary-broken')),
    'connect-approve-redirect-before-fetch': ('connect approval validates redirect before connector fetch or grant issuance', ('guard:connect-approve-redirect-before-fetch', 'boundary:closed'), ('guard-broken:connect-approve-redirect-before-fetch', 'risk:connect-approve-redirect-before-fetch-boundary-broken')),
    'connect-deny-redirect-before-ledger': ('connect denial validates redirect before ledger write or redirect construction', ('guard:connect-deny-redirect-before-ledger', 'boundary:closed'), ('guard-broken:connect-deny-redirect-before-ledger', 'risk:connect-deny-redirect-before-ledger-boundary-broken')),
    'accounts-get-requires-owner': ('account metadata reads including GET require the owner header', ('guard:accounts-get-requires-owner', 'boundary:closed'), ('guard-broken:accounts-get-requires-owner', 'risk:accounts-get-requires-owner-boundary-broken')),
    'account-cred-path-before-write': ('account credential paths are shape validated before secure credential writes', ('guard:account-cred-path-before-write', 'boundary:closed'), ('guard-broken:account-cred-path-before-write', 'risk:account-cred-path-before-write-boundary-broken')),
    'account-cred-write-failure-rolls-back': ('failed credential writes remove the newly registered account row', ('guard:account-cred-write-failure-rolls-back', 'boundary:closed'), ('guard-broken:account-cred-write-failure-rolls-back', 'risk:account-cred-write-failure-rolls-back-boundary-broken')),
    'shared-cred-file-preserved': ('account deletion removes a credential file only when no remaining account uses it', ('guard:shared-cred-file-preserved', 'boundary:closed'), ('guard-broken:shared-cred-file-preserved', 'risk:shared-cred-file-preserved-boundary-broken')),
    'triggers-get-requires-owner': ('trigger metadata reads including GET require the owner header', ('guard:triggers-get-requires-owner', 'boundary:closed'), ('guard-broken:triggers-get-requires-owner', 'risk:triggers-get-requires-owner-boundary-broken')),
    'trigger-list-hides-seen-ids': ('trigger lists hide seen id arrays and expose only counts', ('guard:trigger-list-hides-seen-ids', 'boundary:closed'), ('guard-broken:trigger-list-hides-seen-ids', 'risk:trigger-list-hides-seen-ids-boundary-broken')),
    'trigger-validation-before-add-refresh': ('trigger writes validate policy before insertion and refresh after mutation', ('guard:trigger-validation-before-add-refresh', 'boundary:closed'), ('guard-broken:trigger-validation-before-add-refresh', 'risk:trigger-validation-before-add-refresh-boundary-broken')),
    'activity-query-bounds-validated': ('activity query limits filters and dates are bounded and validated before reads', ('guard:activity-query-bounds-validated', 'boundary:closed'), ('guard-broken:activity-query-bounds-validated', 'risk:activity-query-bounds-validated-boundary-broken')),
    'activity-anchor-verified-before-use': ('activity ledger checkpoints must verify for this self address before use', ('guard:activity-anchor-verified-before-use', 'boundary:closed'), ('guard-broken:activity-anchor-verified-before-use', 'risk:activity-anchor-verified-before-use-boundary-broken')),
    'activity-response-sanitized-event-id-exact': ('activity responses sanitize reasons and mint event ids only for positive integer sequences with hashes', ('guard:activity-response-sanitized-event-id-exact', 'boundary:closed'), ('guard-broken:activity-response-sanitized-event-id-exact', 'risk:activity-response-sanitized-event-id-exact-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model71[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 128A production boundary",
    )
