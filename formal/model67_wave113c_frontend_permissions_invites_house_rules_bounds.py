"""Model 67 — Wave 113C permissions, invite, revocation, and house-rule state boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave113c-frontend-permissions-invites-house-rules-boundary'

CASE_ORDER = ('role-change-reentry-blocked', 'role-change-success-clears-and-refocuses', 'role-selection-clears-pending-removal', 'removal-selection-clears-pending-role', 'direct-removal-confirmed-before-delete', 'missing-address-first-click-no-network', 'missing-address-second-confirm-passes', 'removal-delete-timeout-bounded-8s', 'removal-busy-always-cleared', 'removal-created-filter-revoking-only', 'removal-empty-revocations-refresh-before-done', 'active-revocations-polled-5s-cleanup', 'nonencrypted-revocations-cleared-no-poll', 'settle-non-revoking-noop-success', 'settle-missing-address-blocked-explicit', 'revocation-busy-reset-finally', 'invite-blank-username-no-network', 'invite-role-body-exact-clears-success', 'owner-derived-only-current-user-owner-row', 'bind-requires-valid-unlocked-address-before-nonce', 'bind-nonce-sign-then-put-order', 'invite-maxuses-clamped-integer-1-32', 'invite-scopes-sanitized-before-create', 'invite-url-token-room-encoded', 'invite-regeneration-hides-url-by-default')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'role-change-reentry-blocked': ('a busy role-change confirmation cannot be entered a second time', ('role-change-busy', 'return-before-second-write'), ('role-change-busy', 'duplicate-write')),
    'role-change-success-clears-and-refocuses': ('a successful role change closes its confirmation and returns focus to the same role control', ('write-success', 'pending-cleared', 'focus-role-select'), ('write-success', 'confirmation-stuck-or-focus-lost')),
    'role-selection-clears-pending-removal': ('starting a role change abandons any pending member-removal confirmation', ('select-role', 'pending-removal-cleared'), ('select-role', 'two-dangerous-confirmations-active')),
    'removal-selection-clears-pending-role': ('starting a member removal abandons any pending role-change confirmation', ('select-remove', 'pending-role-cleared'), ('select-remove', 'two-dangerous-confirmations-active')),
    'direct-removal-confirmed-before-delete': ('direct member removal opens a confirmation state before invoking the delete handler', ('plan:direct', 'pending-removal-before-handler'), ('plan:direct', 'delete-handler-immediate')),
    'missing-address-first-click-no-network': ('the first removal click for a missing encryption address records confirmation and returns before network deletion', ('needs-confirm-first-click', 'return-before-delete'), ('needs-confirm-first-click', 'delete-request-sent')),
    'missing-address-second-confirm-passes': ('only the repeated confirmation for the same member proceeds into the removal workflow', ('same-member-confirmed', 'removal-workflow-starts'), ('different-or-unconfirmed-member', 'removal-workflow-starts')),
    'removal-delete-timeout-bounded-8s': ('member removal deletion uses the bounded eight-second request timeout path', ('delete-request', 'timeout:8000'), ('delete-request', 'unbounded-network-wait')),
    'removal-busy-always-cleared': ('the member removal busy marker is cleared in a finally path after success failure or timeout', ('finally', 'removing-id-cleared'), ('missing-finally', 'member-permanently-busy')),
    'removal-created-filter-revoking-only': ('only newly created rows still in revoking state enter encrypted group settlement', ('created-filter:revoking', 'settle-created-only'), ('all-returned-rows-settled', 'closed-row-reprocessed')),
    'removal-empty-revocations-refresh-before-done': ('a removal without created revocations refreshes revocation state before reporting completion', ('refresh-revocations', 'empty-created-done'), ('stale-revocations-retained', 'false-positive-completion')),
    'active-revocations-polled-5s-cleanup': ('encrypted-room revocation state polls every five seconds and cleans up its interval', ('poll:5000', 'interval-cleared'), ('no-poll-or-leaked-interval', 'stale-or-repeating-after-unmount')),
    'nonencrypted-revocations-cleared-no-poll': ('non-encrypted rooms clear revocation state and do not start encrypted-group polling', ('not-encrypted', 'revocations-cleared-return'), ('not-encrypted', 'encrypted-polling-still-active')),
    'settle-non-revoking-noop-success': ('settlement of a row no longer in revoking state is a successful no-op', ('status-not-revoking', 'return-true-no-write'), ('status-not-revoking', 'terminal-row-reprocessed')),
    'settle-missing-address-blocked-explicit': ('a missing-address settlement result becomes an explicit blocked state with the old-group send pause explained', ('outcome:missing-address', 'state:blocked', 'send-pause-explained'), ('outcome:missing-address', 'state:done-or-retry')),
    'revocation-busy-reset-finally': ('the per-revocation busy marker is reset even when settlement throws', ('finally', 'revocation-busy-null'), ('throw-skips-reset', 'retry-forever-disabled')),
    'invite-blank-username-no-network': ('blank usernames return before any invite network request', ('blank-username', 'return-before-post'), ('blank-username', 'post-sent')),
    'invite-role-body-exact-clears-success': ('successful username invite sends the selected role and clears the username input', ('body-selected-role', 'success-clears-input'), ('wrong-role-or-input-retained', 'ambiguous-invite-state')),
    'owner-derived-only-current-user-owner-row': ("owner authority is derived only from the current user's own owner membership row", ('current-user-row', 'role-owner-required'), ('any-owner-row', 'viewer-escalated-to-owner')),
    'bind-requires-valid-unlocked-address-before-nonce': ('address binding refuses missing or malformed unlocked addresses before nonce issuance', ('valid-unlocked-address-required', 'return-before-nonce'), ('malformed-address', 'nonce-issued')),
    'bind-nonce-sign-then-put-order': ('address binding obtains a nonce signs that exact challenge and only then submits the bind request', ('nonce', 'signature', 'bind-request'), ('bind-before-signature', 'replayable-binding')),
    'invite-maxuses-clamped-integer-1-32': ('generated invite max_uses is floored and clamped into the one-to-thirty-two range', ('floor', 'min1-max32'), ('raw-or-float-maxuses', 'unbounded-invite-capacity')),
    'invite-scopes-sanitized-before-create': ('invite scopes pass through the sanitizer before creation and dropped scopes are surfaced', ('sanitize-before-create', 'dropped-visible'), ('raw-scopes-created', 'unsupported-scope-granted')),
    'invite-url-token-room-encoded': ('generated invite URLs percent-encode both room id and token before presentation or copy', ('room-encoded', 'token-encoded'), ('raw-room-or-token', 'url-parser-confusion')),
    'invite-regeneration-hides-url-by-default': ('starting a new invite generation clears the old URL and returns the full link to hidden state', ('old-generated-cleared', 'show-url-false-before-create'), ('old-token-visible-during-regeneration', 'wrong-link-copied')),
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
