"""Model 70 — frontend command palette inspector privacy boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-command-palette-inspector-boundary'

CASE_ORDER = ('palette-lock-action-only-xmtp', 'palette-working-excludes-viewer', 'palette-attention-focus-retry-bounded', 'palette-later-parse-fails-empty', 'palette-selection-pruned-to-visible', 'palette-busy-approval-excluded', 'palette-later-excludes-approval-and-busy', 'palette-close-focus-before-continuation', 'palette-open-resets-query-selection-hotkeys', 'palette-composition-keys-do-not-execute', 'palette-room-lock-local-command', 'inspector-summary-uses-locked-gate', 'inspector-review-actions-disabled-locked', 'inspector-pass-exact-assignee', 'inspector-prefill-preserves-draft', 'inspector-locate-exact-message', 'inspector-lock-uses-shared-tactile-lock', 'checklist-editor-resets-per-room', 'checklist-locked-hides-data-controls', 'checklist-focus-exact-room-cleanup')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'palette-lock-action-only-xmtp': ('the room lock command is offered only for XMTP encrypted rooms', ('guard:palette-lock-action-only-xmtp', 'boundary:closed'), ('guard-broken:palette-lock-action-only-xmtp', 'risk:lock-control-exposed-for-plain-room')),
    'palette-working-excludes-viewer': ('working assistant entries ignore rooms where the user is only a viewer', ('guard:palette-working-excludes-viewer', 'boundary:closed'), ('guard-broken:palette-working-excludes-viewer', 'risk:viewer-sees-member-work-state')),
    'palette-attention-focus-retry-bounded': ('attention target focusing retries are bounded to forty attempts', ('guard:palette-attention-focus-retry-bounded', 'boundary:closed'), ('guard-broken:palette-attention-focus-retry-bounded', 'risk:foreground-focus-loop-never-stops')),
    'palette-later-parse-fails-empty': ('corrupt deferred-attention session state parses as an empty map instead of throwing', ('guard:palette-later-parse-fails-empty', 'boundary:closed'), ('guard-broken:palette-later-parse-fails-empty', 'risk:corrupt-session-state-breaks-palette')),
    'palette-selection-pruned-to-visible': ('selected attention ids are pruned to currently visible items after every refresh', ('guard:palette-selection-pruned-to-visible', 'boundary:closed'), ('guard-broken:palette-selection-pruned-to-visible', 'risk:stale-hidden-item-batch-action')),
    'palette-busy-approval-excluded': ('approval batch selection skips approvals that already have a decision in flight', ('guard:palette-busy-approval-excluded', 'boundary:closed'), ('guard-broken:palette-busy-approval-excluded', 'risk:duplicate-approval-submission')),
    'palette-later-excludes-approval-and-busy': ('the defer action excludes approvals and any busy attention item', ('guard:palette-later-excludes-approval-and-busy', 'boundary:closed'), ('guard-broken:palette-later-excludes-approval-and-busy', 'risk:approval-deferred-instead-of-decided')),
    'palette-close-focus-before-continuation': ('palette close restores the invoking focus before running a deferred continuation', ('guard:palette-close-focus-before-continuation', 'boundary:closed'), ('guard-broken:palette-close-focus-before-continuation', 'risk:focus-stolen-by-command-continuation')),
    'palette-open-resets-query-selection-hotkeys': ('opening the palette resets query active key hotkey state and selected attention items', ('guard:palette-open-resets-query-selection-hotkeys', 'boundary:closed'), ('guard-broken:palette-open-resets-query-selection-hotkeys', 'risk:stale-selection-applies-to-new-context')),
    'palette-composition-keys-do-not-execute': ('IME composition key events stop before command or approval hotkeys can execute', ('guard:palette-composition-keys-do-not-execute', 'boundary:closed'), ('guard-broken:palette-composition-keys-do-not-execute', 'risk:ime-composition-accidental-approval')),
    'palette-room-lock-local-command': ('the lock action emits the local room command instead of navigating away or calling a remote API', ('guard:palette-room-lock-local-command', 'boundary:closed'), ('guard-broken:palette-room-lock-local-command', 'risk:lock-action-leaves-room-context')),
    'inspector-summary-uses-locked-gate': ('assistant activity summaries are derived with the locked privacy gate', ('guard:inspector-summary-uses-locked-gate', 'boundary:closed'), ('guard-broken:inspector-summary-uses-locked-gate', 'risk:locked-activity-summary-leaks-plaintext')),
    'inspector-review-actions-disabled-locked': ('review and takeover controls are disabled while encrypted content is locked', ('guard:inspector-review-actions-disabled-locked', 'boundary:closed'), ('guard-broken:inspector-review-actions-disabled-locked', 'risk:locked-user-approves-or-commands-blindly')),
    'inspector-pass-exact-assignee': ('in-place approval clicks only the checklist pass control for the exact assignee label', ('guard:inspector-pass-exact-assignee', 'boundary:closed'), ('guard-broken:inspector-pass-exact-assignee', 'risk:approval-applied-to-wrong-assistant')),
    'inspector-prefill-preserves-draft': ('assistant command prefill appends to an existing draft instead of replacing it', ('guard:inspector-prefill-preserves-draft', 'boundary:closed'), ('guard-broken:inspector-prefill-preserves-draft', 'risk:user-draft-overwritten')),
    'inspector-locate-exact-message': ('blocked assistant navigation finds the exact data-message-id before scrolling or highlighting', ('guard:inspector-locate-exact-message', 'boundary:closed'), ('guard-broken:inspector-locate-exact-message', 'risk:wrong-message-highlighted')),
    'inspector-lock-uses-shared-tactile-lock': ('the inspector lock control uses the shared tactile lock lifecycle for the active identity', ('guard:inspector-lock-uses-shared-tactile-lock', 'boundary:closed'), ('guard-broken:inspector-lock-uses-shared-tactile-lock', 'risk:inspector-lock-diverges-from-room-lock')),
    'checklist-editor-resets-per-room': ('manual and edit checklist drafts reset whenever the room id changes', ('guard:checklist-editor-resets-per-room', 'boundary:closed'), ('guard-broken:checklist-editor-resets-per-room', 'risk:draft-leaks-across-rooms')),
    'checklist-locked-hides-data-controls': ('a locked checklist shows only the locked notice and hides counts progress items and editors', ('guard:checklist-locked-hides-data-controls', 'boundary:closed'), ('guard-broken:checklist-locked-hides-data-controls', 'risk:locked-checklist-plaintext-rendered')),
    'checklist-focus-exact-room-cleanup': ('checklist focus events require the exact room and cleanup cancels both frame and timer', ('guard:checklist-focus-exact-room-cleanup', 'boundary:closed'), ('guard-broken:checklist-focus-exact-room-cleanup', 'risk:cross-room-checklist-focus-or-late-callback')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model70[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 127A production boundary",
    )
