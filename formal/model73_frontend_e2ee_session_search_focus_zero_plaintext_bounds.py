"""Model 73 — frontend E2EE session search focus and zero-plaintext boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-e2ee-session-search-focus-zero-plaintext-boundary'

CASE_ORDER = ('deadline-expired-failclosed-swallows-late-rejection', 'deadline-winner-rechecked-before-accept', 'close-client-once-idempotent-forgets-deadline', 'deadline-timeout-closes-active-client-only-same-connecting', 'rollback-preserves-draft-before-lock-invalidation', 'rollback-erases-key-and-first-unlock-draft-before-lock', 'new-key-rolls-back-prior-handoff-before-install', 'clear-session-generation-before-cancel-and-close', 'creation-cancel-marks-finished-before-cancel', 'stale-client-completion-closes-late-result', 'group-resolution-syncs-then-rereads-once', 'reply-idempotency-binds-group-reference-content', 'preview-conflicted-chunks-fail-before-assembly', 'preview-assembly-singleflight', 'preview-inactive-never-publishes-plaintext', 'search-malformed-entries-excluded', 'search-invalid-timestamps-excluded', 'search-sender-filter-exact', 'search-nontext-content-excluded', 'scroll-stale-highlight-cannot-clear-new-focus')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'deadline-expired-failclosed-swallows-late-rejection': ('an expired XMTP deadline fails closed and deliberately settles the late work rejection', ('guard:deadline-expired-failclosed-swallows-late-rejection', 'boundary:closed'), ('guard-broken:deadline-expired-failclosed-swallows-late-rejection', 'risk:deadline-expired-failclosed-swallows-late-rejection-boundary-broken')),
    'deadline-winner-rechecked-before-accept': ('even a winning XMTP operation is rechecked against the shared deadline before acceptance', ('guard:deadline-winner-rechecked-before-accept', 'boundary:closed'), ('guard-broken:deadline-winner-rechecked-before-accept', 'risk:deadline-winner-rechecked-before-accept-boundary-broken')),
    'close-client-once-idempotent-forgets-deadline': ('closing an XMTP client is idempotent and forgets its deadline before close', ('guard:close-client-once-idempotent-forgets-deadline', 'boundary:closed'), ('guard-broken:close-client-once-idempotent-forgets-deadline', 'risk:close-client-once-idempotent-forgets-deadline-boundary-broken')),
    'deadline-timeout-closes-active-client-only-same-connecting': ('the deadline timer closes the active client only for the same still-connecting deadline', ('guard:deadline-timeout-closes-active-client-only-same-connecting', 'boundary:closed'), ('guard-broken:deadline-timeout-closes-active-client-only-same-connecting', 'risk:deadline-timeout-closes-active-client-only-same-connecting-boundary-broken')),
    'rollback-preserves-draft-before-lock-invalidation': ('interactive unlock rollback preserves the waiting draft before invalidating the lock generation', ('guard:rollback-preserves-draft-before-lock-invalidation', 'boundary:closed'), ('guard-broken:rollback-preserves-draft-before-lock-invalidation', 'risk:rollback-preserves-draft-before-lock-invalidation-boundary-broken')),
    'rollback-erases-key-and-first-unlock-draft-before-lock': ('interactive unlock rollback erases key material and the first-unlock plaintext draft before the lock state is published', ('guard:rollback-erases-key-and-first-unlock-draft-before-lock', 'boundary:closed'), ('guard-broken:rollback-erases-key-and-first-unlock-draft-before-lock', 'risk:rollback-erases-key-and-first-unlock-draft-before-lock-boundary-broken')),
    'new-key-rolls-back-prior-handoff-before-install': ('installing a new unlocked key first cancels any prior unlock handoff', ('guard:new-key-rolls-back-prior-handoff-before-install', 'boundary:closed'), ('guard-broken:new-key-rolls-back-prior-handoff-before-install', 'risk:new-key-rolls-back-prior-handoff-before-install-boundary-broken')),
    'clear-session-generation-before-cancel-and-close': ('session clearing invalidates the generation before cancelling creation or closing the live client', ('guard:clear-session-generation-before-cancel-and-close', 'boundary:closed'), ('guard-broken:clear-session-generation-before-cancel-and-close', 'risk:clear-session-generation-before-cancel-and-close-boundary-broken')),
    'creation-cancel-marks-finished-before-cancel': ('client creation cancellation marks the attempt finished before cancelling the underlying task', ('guard:creation-cancel-marks-finished-before-cancel', 'boundary:closed'), ('guard-broken:creation-cancel-marks-finished-before-cancel', 'risk:creation-cancel-marks-finished-before-cancel-boundary-broken')),
    'stale-client-completion-closes-late-result': ('a stale or over-deadline client creation result is closed instead of exposed', ('guard:stale-client-completion-closes-late-result', 'boundary:closed'), ('guard-broken:stale-client-completion-closes-late-result', 'risk:stale-client-completion-closes-late-result-boundary-broken')),
    'group-resolution-syncs-then-rereads-once': ('missing XMTP conversations are synchronized once and then re-read by exact group id', ('guard:group-resolution-syncs-then-rereads-once', 'boundary:closed'), ('guard-broken:group-resolution-syncs-then-rereads-once', 'risk:group-resolution-syncs-then-rereads-once-boundary-broken')),
    'reply-idempotency-binds-group-reference-content': ('reply idempotency keys bind the exact group reference and content together', ('guard:reply-idempotency-binds-group-reference-content', 'boundary:closed'), ('guard-broken:reply-idempotency-binds-group-reference-content', 'risk:reply-idempotency-binds-group-reference-content-boundary-broken')),
    'preview-conflicted-chunks-fail-before-assembly': ('conflicted chunk reception fails before plaintext assembly can begin', ('guard:preview-conflicted-chunks-fail-before-assembly', 'boundary:closed'), ('guard-broken:preview-conflicted-chunks-fail-before-assembly', 'risk:preview-conflicted-chunks-fail-before-assembly-boundary-broken')),
    'preview-assembly-singleflight': ('chunked attachment plaintext assembly is single-flight per open preview', ('guard:preview-assembly-singleflight', 'boundary:closed'), ('guard-broken:preview-assembly-singleflight', 'risk:preview-assembly-singleflight-boundary-broken')),
    'preview-inactive-never-publishes-plaintext': ('a closed or superseded preview never publishes decrypted plaintext state', ('guard:preview-inactive-never-publishes-plaintext', 'boundary:closed'), ('guard-broken:preview-inactive-never-publishes-plaintext', 'risk:preview-inactive-never-publishes-plaintext-boundary-broken')),
    'search-malformed-entries-excluded': ('XMTP search drops entries missing id sender or content before indexing', ('guard:search-malformed-entries-excluded', 'boundary:closed'), ('guard-broken:search-malformed-entries-excluded', 'risk:search-malformed-entries-excluded-boundary-broken')),
    'search-invalid-timestamps-excluded': ('XMTP search drops entries whose timestamps cannot be parsed', ('guard:search-invalid-timestamps-excluded', 'boundary:closed'), ('guard-broken:search-invalid-timestamps-excluded', 'risk:search-invalid-timestamps-excluded-boundary-broken')),
    'search-sender-filter-exact': ('XMTP search sender filtering is an exact inbox-id equality check', ('guard:search-sender-filter-exact', 'boundary:closed'), ('guard-broken:search-sender-filter-exact', 'risk:search-sender-filter-exact-boundary-broken')),
    'search-nontext-content-excluded': ('non-text non-reply XMTP content is excluded from search indexing and chat text extraction', ('guard:search-nontext-content-excluded', 'boundary:closed'), ('guard-broken:search-nontext-content-excluded', 'risk:search-nontext-content-excluded-boundary-broken')),
    'scroll-stale-highlight-cannot-clear-new-focus': ('an old scroll-highlight timer cannot clear a newer focused message', ('guard:scroll-stale-highlight-cannot-clear-new-focus', 'boundary:closed'), ('guard-broken:scroll-stale-highlight-cannot-clear-new-focus', 'risk:scroll-stale-highlight-cannot-clear-new-focus-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model73[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 130A production boundary",
    )
