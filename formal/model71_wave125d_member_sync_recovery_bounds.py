"""Model 71 — wave125d member sync and recovery boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave125d-member-sync-recovery-boundary'

CASE_ORDER = ('calendar-nofollow-private-byte-bound', 'calendar-json-array-required', 'calendar-entry-shape-filtered', 'freebusy-invalid-nonoverlap-filtered', 'freebusy-clamped-sorted-approved-window', 'hub-settings-nofollow-private-64k', 'hub-settings-version-nonnegative-integer', 'hub-scope-grammar-or-star-bounded', 'hub-notes-count-item-bounds', 'hub-team-markdown-bound', 'team-prompt-nonauthoritative-bounded', 'history-start-signal-checked', 'history-after-fetch-signal-checked', 'history-before-restore-signal-checked', 'history-page-limit-and-max-pages-bounded', 'connection-seat-signal-passed-history', 'connection-conversation-sync-cancel-checked', 'outbox-canrun-gate-before-flush', 'outbox-read-or-send-failure-marks-round', 'outbox-final-failure-success-retry-accounting')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'calendar-nofollow-private-byte-bound': ('calendar state reads use no-follow private bounded input', ('guard:calendar-nofollow-private-byte-bound', 'boundary:closed'), ('guard-broken:calendar-nofollow-private-byte-bound', 'risk:calendar-nofollow-private-byte-bound-boundary-broken')),
    'calendar-json-array-required': ('calendar state must decode to a JSON array', ('guard:calendar-json-array-required', 'boundary:closed'), ('guard-broken:calendar-json-array-required', 'risk:calendar-json-array-required-boundary-broken')),
    'calendar-entry-shape-filtered': ('calendar entries require string start and end fields', ('guard:calendar-entry-shape-filtered', 'boundary:closed'), ('guard-broken:calendar-entry-shape-filtered', 'risk:calendar-entry-shape-filtered-boundary-broken')),
    'freebusy-invalid-nonoverlap-filtered': ('free-busy drops invalid or non-overlapping events', ('guard:freebusy-invalid-nonoverlap-filtered', 'boundary:closed'), ('guard-broken:freebusy-invalid-nonoverlap-filtered', 'risk:freebusy-invalid-nonoverlap-filtered-boundary-broken')),
    'freebusy-clamped-sorted-approved-window': ('free-busy clamps results to the approved window and sorts them', ('guard:freebusy-clamped-sorted-approved-window', 'boundary:closed'), ('guard-broken:freebusy-clamped-sorted-approved-window', 'risk:freebusy-clamped-sorted-approved-window-boundary-broken')),
    'hub-settings-nofollow-private-64k': ('Hub room settings use no-follow private 64 KiB input', ('guard:hub-settings-nofollow-private-64k', 'boundary:closed'), ('guard-broken:hub-settings-nofollow-private-64k', 'risk:hub-settings-nofollow-private-64k-boundary-broken')),
    'hub-settings-version-nonnegative-integer': ('Hub settings versions must be nonnegative integers', ('guard:hub-settings-version-nonnegative-integer', 'boundary:closed'), ('guard-broken:hub-settings-version-nonnegative-integer', 'risk:hub-settings-version-nonnegative-integer-boundary-broken')),
    'hub-scope-grammar-or-star-bounded': ('Hub rule scopes accept only star or the closed scope grammar', ('guard:hub-scope-grammar-or-star-bounded', 'boundary:closed'), ('guard-broken:hub-scope-grammar-or-star-bounded', 'risk:hub-scope-grammar-or-star-bounded-boundary-broken')),
    'hub-notes-count-item-bounds': ('Hub rule notes are count and length bounded', ('guard:hub-notes-count-item-bounds', 'boundary:closed'), ('guard-broken:hub-notes-count-item-bounds', 'risk:hub-notes-count-item-bounds-boundary-broken')),
    'hub-team-markdown-bound': ('Hub team configuration markdown is bounded before use', ('guard:hub-team-markdown-bound', 'boundary:closed'), ('guard-broken:hub-team-markdown-bound', 'risk:hub-team-markdown-bound-boundary-broken')),
    'team-prompt-nonauthoritative-bounded': ('team configuration prompt text is bounded and marked non-authoritative', ('guard:team-prompt-nonauthoritative-bounded', 'boundary:closed'), ('guard-broken:team-prompt-nonauthoritative-bounded', 'risk:team-prompt-nonauthoritative-bounded-boundary-broken')),
    'history-start-signal-checked': ('history sync checks cancellation before paging starts', ('guard:history-start-signal-checked', 'boundary:closed'), ('guard-broken:history-start-signal-checked', 'risk:history-start-signal-checked-boundary-broken')),
    'history-after-fetch-signal-checked': ('history sync checks cancellation after every fetched page', ('guard:history-after-fetch-signal-checked', 'boundary:closed'), ('guard-broken:history-after-fetch-signal-checked', 'risk:history-after-fetch-signal-checked-boundary-broken')),
    'history-before-restore-signal-checked': ('history sync rechecks cancellation before persisting a page', ('guard:history-before-restore-signal-checked', 'boundary:closed'), ('guard-broken:history-before-restore-signal-checked', 'risk:history-before-restore-signal-checked-boundary-broken')),
    'history-page-limit-and-max-pages-bounded': ('history paging parameters use closed safe-integer ranges', ('guard:history-page-limit-and-max-pages-bounded', 'boundary:closed'), ('guard-broken:history-page-limit-and-max-pages-bounded', 'risk:history-page-limit-and-max-pages-bounded-boundary-broken')),
    'connection-seat-signal-passed-history': ('room runtime passes the live seat signal into history sync', ('guard:connection-seat-signal-passed-history', 'boundary:closed'), ('guard-broken:connection-seat-signal-passed-history', 'risk:connection-seat-signal-passed-history-boundary-broken')),
    'connection-conversation-sync-cancel-checked': ('room runtime checks cancellation after local and room conversation syncs', ('guard:connection-conversation-sync-cancel-checked', 'boundary:closed'), ('guard-broken:connection-conversation-sync-cancel-checked', 'risk:connection-conversation-sync-cancel-checked-boundary-broken')),
    'outbox-canrun-gate-before-flush': ('outbox flushing is non-reentrant aborted-aware and retry-gated', ('guard:outbox-canrun-gate-before-flush', 'boundary:closed'), ('guard-broken:outbox-canrun-gate-before-flush', 'risk:outbox-canrun-gate-before-flush-boundary-broken')),
    'outbox-read-or-send-failure-marks-round': ('outbox read failure continues while send failure marks failure and stops ordering', ('guard:outbox-read-or-send-failure-marks-round', 'boundary:closed'), ('guard-broken:outbox-read-or-send-failure-marks-round', 'risk:outbox-read-or-send-failure-marks-round-boundary-broken')),
    'outbox-final-failure-success-retry-accounting': ('only a clean unaborted outbox round resets retry backoff', ('guard:outbox-final-failure-success-retry-accounting', 'boundary:closed'), ('guard-broken:outbox-final-failure-success-retry-accounting', 'risk:outbox-final-failure-success-retry-accounting-boundary-broken')),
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
