"""Model 74 — frontend workstream approval and zero-plaintext boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-workstream-approval-zero-plaintext-boundary'

CASE_ORDER = (
    'workstreams-query-key-room-scoped',
    'workstreams-initial-settled-immediate-or-cached',
    'workstreams-disabled-room-resets-settled',
    'workstreams-cached-or-zero-delay-bypasses-timer',
    'workstreams-delay-timer-cleaned',
    'workstreams-query-enabled-conjunction',
    'workstreams-polling-foreground-no-focus-retry',
    'workstreams-sorted-memo-empty-stable',
    'reply-target-room-scoped',
    'hub-message-query-disabled-encrypted',
    'hidden-plaintext-search-transport-undefined',
    'open-search-hidden-plaintext-returns',
    'wire-send-uses-stricter-fresh-or-cached-gate',
    'reply-metadata-only-manifest-part',
    'workstream-ask-only-blocked-or-working',
    'workstream-click-ask-or-open-exact',
    'workstream-hidden-overflow-first-hidden',
    'approval-items-pending-closed-kind',
    'approval-decisions-allsettled-partial-isolation',
    'approval-batch-identity-before-mutation',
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
    'workstreams-query-key-room-scoped': ('assistant workstream cache keys are exactly scoped to the room id', ('guard:workstreams-query-key-room-scoped', 'boundary:closed'), ('guard-broken:workstreams-query-key-room-scoped', 'risk:workstreams-query-key-room-scoped-boundary-broken')),
    'workstreams-initial-settled-immediate-or-cached': ('the first workstream fetch settles immediately only for explicit immediate mode or already cached room data', ('guard:workstreams-initial-settled-immediate-or-cached', 'boundary:closed'), ('guard-broken:workstreams-initial-settled-immediate-or-cached', 'risk:workstreams-initial-settled-immediate-or-cached-boundary-broken')),
    'workstreams-disabled-room-resets-settled': ('disabling the workstream query or losing the room resets the delayed settled state', ('guard:workstreams-disabled-room-resets-settled', 'boundary:closed'), ('guard-broken:workstreams-disabled-room-resets-settled', 'risk:workstreams-disabled-room-resets-settled-boundary-broken')),
    'workstreams-cached-or-zero-delay-bypasses-timer': ('cached immediate or zero-delay workstream fetches bypass the delayed first-fetch timer', ('guard:workstreams-cached-or-zero-delay-bypasses-timer', 'boundary:closed'), ('guard-broken:workstreams-cached-or-zero-delay-bypasses-timer', 'risk:workstreams-cached-or-zero-delay-bypasses-timer-boundary-broken')),
    'workstreams-delay-timer-cleaned': ('the delayed first-fetch timer is cancelled on dependency change or unmount', ('guard:workstreams-delay-timer-cleaned', 'boundary:closed'), ('guard-broken:workstreams-delay-timer-cleaned', 'risk:workstreams-delay-timer-cleaned-boundary-broken')),
    'workstreams-query-enabled-conjunction': ('workstream network fetching requires a room the feature flag and the settled first-fetch gate together', ('guard:workstreams-query-enabled-conjunction', 'boundary:closed'), ('guard-broken:workstreams-query-enabled-conjunction', 'risk:workstreams-query-enabled-conjunction-boundary-broken')),
    'workstreams-polling-foreground-no-focus-retry': ('workstream polling is foreground-only and does not refetch on focus or retry errors implicitly', ('guard:workstreams-polling-foreground-no-focus-retry', 'boundary:closed'), ('guard-broken:workstreams-polling-foreground-no-focus-retry', 'risk:workstreams-polling-foreground-no-focus-retry-boundary-broken')),
    'workstreams-sorted-memo-empty-stable': ('workstream rows are sorted only when data exists and otherwise use a stable empty array', ('guard:workstreams-sorted-memo-empty-stable', 'boundary:closed'), ('guard-broken:workstreams-sorted-memo-empty-stable', 'risk:workstreams-sorted-memo-empty-stable-boundary-broken')),
    'reply-target-room-scoped': ('a remembered reply target is visible only in the exact room that created it', ('guard:reply-target-room-scoped', 'boundary:closed'), ('guard-broken:reply-target-room-scoped', 'risk:reply-target-room-scoped-boundary-broken')),
    'hub-message-query-disabled-encrypted': ('the Hub plaintext message query is disabled for encrypted rooms', ('guard:hub-message-query-disabled-encrypted', 'boundary:closed'), ('guard-broken:hub-message-query-disabled-encrypted', 'risk:hub-message-query-disabled-encrypted-boundary-broken')),
    'hidden-plaintext-search-transport-undefined': ('message search receives no transport at all while encrypted plaintext is hidden', ('guard:hidden-plaintext-search-transport-undefined', 'boundary:closed'), ('guard-broken:hidden-plaintext-search-transport-undefined', 'risk:hidden-plaintext-search-transport-undefined-boundary-broken')),
    'open-search-hidden-plaintext-returns': ('the room search command returns before opening search while encrypted plaintext is hidden', ('guard:open-search-hidden-plaintext-returns', 'boundary:closed'), ('guard-broken:open-search-hidden-plaintext-returns', 'risk:open-search-hidden-plaintext-returns-boundary-broken')),
    'wire-send-uses-stricter-fresh-or-cached-gate': ('the XMTP wire send evaluates fresh and cached revocation gates and uses whichever gate is not clear', ('guard:wire-send-uses-stricter-fresh-or-cached-gate', 'boundary:closed'), ('guard-broken:wire-send-uses-stricter-fresh-or-cached-gate', 'risk:wire-send-uses-stricter-fresh-or-cached-gate-boundary-broken')),
    'reply-metadata-only-manifest-part': ('reply reference metadata is attached only to the manifest part and never repeated into chunk frames', ('guard:reply-metadata-only-manifest-part', 'boundary:closed'), ('guard-broken:reply-metadata-only-manifest-part', 'risk:reply-metadata-only-manifest-part-boundary-broken')),
    'workstream-ask-only-blocked-or-working': ('the assistant strip offers the ask action only for blocked or working lanes', ('guard:workstream-ask-only-blocked-or-working', 'boundary:closed'), ('guard-broken:workstream-ask-only-blocked-or-working', 'risk:workstream-ask-only-blocked-or-working-boundary-broken')),
    'workstream-click-ask-or-open-exact': ('clicking an assistant lane asks only when the lane is askable and a handler exists; otherwise it opens the lane', ('guard:workstream-click-ask-or-open-exact', 'boundary:closed'), ('guard-broken:workstream-click-ask-or-open-exact', 'risk:workstream-click-ask-or-open-exact-boundary-broken')),
    'workstream-hidden-overflow-first-hidden': ('the hidden assistant overflow action opens the first hidden lane rather than an arbitrary lane', ('guard:workstream-hidden-overflow-first-hidden', 'boundary:closed'), ('guard-broken:workstream-hidden-overflow-first-hidden', 'risk:workstream-hidden-overflow-first-hidden-boundary-broken')),
    'approval-items-pending-closed-kind': ('approval-center items require pending status and a closed human-or-agent kind', ('guard:approval-items-pending-closed-kind', 'boundary:closed'), ('guard-broken:approval-items-pending-closed-kind', 'risk:approval-items-pending-closed-kind-boundary-broken')),
    'approval-decisions-allsettled-partial-isolation': ('batched approval decisions use all-settled outcomes so one failure does not rewrite successful decisions as failures', ('guard:approval-decisions-allsettled-partial-isolation', 'boundary:closed'), ('guard-broken:approval-decisions-allsettled-partial-isolation', 'risk:approval-decisions-allsettled-partial-isolation-boundary-broken')),
    'approval-batch-identity-before-mutation': ('approval submission changes or removes only entries still belonging to the same batch', ('guard:approval-batch-identity-before-mutation', 'boundary:closed'), ('guard-broken:approval-batch-identity-before-mutation', 'risk:approval-batch-identity-before-mutation-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model74[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 131A frontend boundary',
    )
