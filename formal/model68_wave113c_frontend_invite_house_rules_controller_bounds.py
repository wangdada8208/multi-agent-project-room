"""Model 68 — Wave 113C frontend invite, direct-add, and house-rules controller boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave113c-frontend-invite-house-rules-controller-boundary'

CASE_ORDER = ('invite-list-owner-section-gate', 'redemptions-owner-gate', 'pending-query-refetch-preferred', 'generation-clears-old-link-and-error', 'generation-scope-union-sanitized', 'generation-expiry-72-exact', 'invite-viewer-role-exact-member-default', 'clipboard-failure-manual-notfatal', 'copy-missing-generated-invite-noop', 'copy-failure-manual-preserves-url', 'revoke-busy-token-and-error-cleared', 'revoke-success-refreshes-invites-redemptions', 'revoke-busy-reset-finally', 'decision-busy-and-error-cleared', 'pending-decision-uses-parent-mutation', 'standalone-approve-deny-exact-paths', 'decision-success-refreshes-invites-permissions', 'decision-busy-reset-finally', 'direct-add-requires-unlocked-group-before-network', 'direct-add-uses-current-group-exact-address', 'direct-add-success-clears-address', 'direct-add-busy-reset-finally', 'house-rules-merge-preserves-base-settings', 'house-rules-server-response-authoritative', 'house-rules-busy-reset-finally')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'invite-list-owner-section-gate': ('invite list refresh returns before network for non-owners and non-invite sections', ('owner-and-section-gate', 'no-unauthorized-list-read'), ('ungated-list-refresh', 'invite-metadata-leak-or-noise')),
    'redemptions-owner-gate': ('pending redemption refresh returns before network for non-owners', ('nonowner-return', 'no-redemption-query'), ('nonowner-query', 'approval-metadata-leak-or-403-noise')),
    'pending-query-refetch-preferred': ('a supplied pending-request query is refetched instead of issuing a duplicate standalone list read', ('parent-refetch', 'no-duplicate-list'), ('standalone-list-always', 'split-brain-pending-queue')),
    'generation-clears-old-link-and-error': ('starting invite generation clears the old generated link hidden state and stale error', ('creating', 'old-url-cleared-hidden'), ('stale-url-or-error-retained', 'wrong-capability-copied')),
    'generation-scope-union-sanitized': ('checked and custom invite scopes are unioned before closed sanitization', ('checks+custom-split', 'sanitize-before-create'), ('raw-scopes-created', 'unsupported-capability-requested')),
    'generation-expiry-72-exact': ('generated room invites request exactly seventy-two hours of validity', ('expires_hours:72', 'exact'), ('other-expiry', 'capability-lifetime-drift')),
    'invite-viewer-role-exact-member-default': ('invite generation preserves viewer exactly and otherwise uses the closed member default', ('viewer-exact', 'member-default'), ('arbitrary-role-forwarded', 'privilege-confusion')),
    'clipboard-failure-manual-notfatal': ('clipboard failure during generation falls back to manual copy without discarding the invite', ('clipboard-error', 'copy-state:manual'), ('clipboard-error', 'invite-lost-or-error')),
    'copy-missing-generated-invite-noop': ('the copy handler returns before clipboard access when no generated invite exists', ('generatedInvite:null', 'return-before-clipboard'), ('missing-invite-copy-attempted', 'clipboard-or-null-shape-error')),
    'copy-failure-manual-preserves-url': ('copying a generated invite preserves the URL and marks manual fallback when clipboard write fails', ('copy-error', 'url-preserved-manual'), ('copy-error', 'url-cleared-or false-copied')),
    'revoke-busy-token-and-error-cleared': ('invite revocation records the exact busy token and clears stale errors before the request', ('revoking-token-set', 'error-cleared-before-request'), ('wrong-or-no-busy-token', 'stale-error-confuses-state')),
    'revoke-success-refreshes-invites-redemptions': ('successful invite revocation refreshes both invite and pending-redemption views', ('revoke-success', 'refresh-invites+redemptions'), ('stale-invite-or-pending-row', 'revocation-not-visible')),
    'revoke-busy-reset-finally': ('invite revocation busy state is cleared in finally after success or failure', ('finally', 'revoking-token:null'), ('busy-token-stuck', 'future-revokes-blocked')),
    'decision-busy-and-error-cleared': ('redemption decisions mark the exact row busy and clear stale errors before mutation', ('busy-id-set', 'error-cleared'), ('wrong-row-or-stale-error', 'decision-state-confused')),
    'pending-decision-uses-parent-mutation': ('when the parent pending-request controller exists decisions use its mutation path', ('parent-decide-mutation', 'approved-boolean-exact'), ('parallel-endpoint-used', 'cache-and-server-split')),
    'standalone-approve-deny-exact-paths': ('standalone redemption decisions call approve with an empty patch or deny on the exact endpoints', ('approve:{}or-deny', 'exact-id'), ('wrong-action-or-body', 'approval-state-corrupt')),
    'decision-success-refreshes-invites-permissions': ('successful redemption decisions refresh invites and notify permission observers', ('decision-success', 'refresh-invites+permissions'), ('stale-capability-or-member-view', 'decision-not-effective-visible')),
    'decision-busy-reset-finally': ('redemption decision busy state is cleared in finally after success or failure', ('finally', 'redemption-busy:null'), ('busy-row-stuck', 'future-decisions-blocked')),
    'direct-add-requires-unlocked-group-before-network': ('direct XMTP add refuses missing client or group before any group mutation network call', ('missing-client-or-group', 'explicit-error-no-network'), ('network-without-group', 'wrong-or-undefined-group-mutated')),
    'direct-add-uses-current-group-exact-address': ('direct add targets the current XMTP group with the exact entered address', ('current-group-id', 'exact-address'), ('stale-group-or-normalized-input', 'wrong-member-added')),
    'direct-add-success-clears-address': ('a successful direct add clears the address input only after the mutation succeeds', ('add-success', 'direct-address-cleared'), ('input-cleared-before-success', 'operator-loses-unretried-address')),
    'direct-add-busy-reset-finally': ('direct-add busy state is cleared in finally after success or failure', ('finally', 'adding-direct:false'), ('busy-stuck', 'future-adds-blocked')),
    'house-rules-merge-preserves-base-settings': ('saving house rules spreads the saved or current base settings before replacing only house_rules', ('base-settings-spread', 'only-house-rules-replaced'), ('settings-object-replaced', 'unrelated-room-metadata-lost')),
    'house-rules-server-response-authoritative': ('successful house-rule saves adopt the returned settings JSON and version as authoritative', ('result.settings_json', 'result.settings_version'), ('local-optimistic-version', 'settings-version-conflict')),
    'house-rules-busy-reset-finally': ('house-rule saving busy state is cleared in finally after success or failure', ('finally', 'saving-rules:false'), ('busy-stuck', 'future-saves-blocked')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model68[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 125A production boundary",
    )
