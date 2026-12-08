"""Model 53 — Wave 105C frontend invite, approval-undo, rejection-confirm, and safe-next bounds.

Grounding in Wave 105C (PR #327) on origin/main:

- ``frontend/src/lib/domain/inviteFlow.ts`` is a token-pinned reducer.  Non-accept
  events for another token are ignored; a new accept restarts that token's flow.
  Redemption can begin only after invite acceptance or a retryable redemption
  failure; terminal redemption outcomes are accepted only from ``redeeming``.
- ``frontend/src/hooks/useApprovalCenter.ts`` queues approval decisions for the
  5 second ``APPROVAL_UNDO_WINDOW_MS``.  Undo before flush performs no network
  submission.  Flush clears the undo timer, marks the batch submitting exactly
  once, removes failed items from the decision entry map, and leaves a closed
  error message.  Successful items exit through the bounded success timer.
- ``frontend/src/pages/ApprovalsPage.tsx`` requires the rejection confirmation
  state before scheduling a reject decision; approve remains the direct positive
  action.  Keyboard navigation keys are swallowed while confirmation is open.
- ``frontend/src/pages/LoginPage.tsx`` accepts only local non-login ``next``
  paths.  Protocol-relative, absolute external, and login-loop destinations fall
  back to ``/home``.

Finite scope: React rendering is abstracted to reducer/action state.  Network
ordering is modeled at the queue API boundary, not browser event-loop timing.
The approval fixtures cover single-item batches because multi-item batching uses
the same per-entry transition loop; item-count aggregation is outside this model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

INVITE_MODEL = "wave105c-frontend-invite-token-pinned-redemption-state-boundary"
APPROVAL_MODEL = "wave105c-frontend-approval-undo-reject-confirmation-lifecycle-boundary"
NEXT_MODEL = "wave105c-frontend-login-local-next-redirect-boundary"

InviteMutation = Literal[
    "none",
    "wrong-token-events-apply",
    "direct-redeem-from-idle",
    "terminal-without-redeeming",
    "nonretryable-retry-allowed",
]
ApprovalMutation = Literal[
    "none",
    "reject-without-confirm",
    "submit-before-window",
    "undo-does-not-cancel",
    "duplicate-flush-resubmits",
    "timer-or-plan-leaked",
    "failure-keeps-entry-no-error",
]
NextMutation = Literal["none", "protocol-relative-accepted", "login-loop-accepted", "external-url-accepted"]

# ── Machine 1: token-pinned invite redemption reducer ───────────────────


@dataclass(frozen=True)
class InviteState:
    kind: str = "idle"
    token: str = ""
    retryable: bool = False
    accept_completed: bool = False
    redeem_started: bool = False
    wrong_token_moved: bool = False
    final_failure_seen: bool = False
    redeem_after_final_failure: bool = False


INVITE_INITIAL = (InviteState(),)
_INVITE_EVENTS = tuple(
    (kind, token, retryable)
    for token in ("a", "b")
    for kind, retryable in (
        ("accept", False),
        ("accepted", False),
        ("acceptFailed", False),
        ("redeem", False),
        ("pendingApproval", False),
        ("redeemed", False),
        ("redeemFailed-retryable", True),
        ("redeemFailed-final", False),
    )
)


def _invite_reducer_core(state: InviteState, event: tuple[str, str, bool], mutation: InviteMutation) -> InviteState:
    kind, token, retryable = event
    if kind == "accept":
        return replace(
            state,
            kind="accepting",
            token=token,
            retryable=False,
            accept_completed=False,
            redeem_started=False,
            final_failure_seen=False,
            redeem_after_final_failure=False,
        )
    wrong_token = state.kind != "idle" and state.token != token
    if wrong_token and mutation != "wrong-token-events-apply":
        return state

    if kind == "accepted" and state.kind == "accepting":
        return replace(state, kind="accepted", retryable=False, accept_completed=True)
    if kind == "acceptFailed" and state.kind == "accepting":
        return replace(state, kind="acceptFailed", retryable=False, accept_completed=True)
    if kind == "redeem":
        allowed = state.kind in {"accepted", "acceptFailed"} or (state.kind == "redeemFailed" and state.retryable)
        if mutation == "nonretryable-retry-allowed" and state.kind == "redeemFailed" and not state.retryable:
            allowed = True
        if mutation == "direct-redeem-from-idle" and state.kind == "idle":
            allowed = True
        if allowed:
            return replace(
                state,
                kind="redeeming",
                token=token or state.token,
                retryable=False,
                redeem_started=True,
                redeem_after_final_failure=state.redeem_after_final_failure or state.final_failure_seen,
            )
        return state
    if kind in {"pendingApproval", "redeemed"}:
        allowed = state.kind == "redeeming" or mutation == "terminal-without-redeeming"
        if allowed:
            return replace(state, kind=kind)
        return state
    if kind.startswith("redeemFailed") and state.kind == "redeeming":
        return replace(state, kind="redeemFailed", retryable=retryable, final_failure_seen=state.final_failure_seen or not retryable)
    return state


def _invite_reducer(state: InviteState, event: tuple[str, str, bool], mutation: InviteMutation) -> InviteState:
    kind, token, _retryable = event
    wrong_token = state.kind != "idle" and state.token != token and kind != "accept"
    before = (state.kind, state.token, state.retryable)
    nxt = _invite_reducer_core(state, event, mutation)
    after = (nxt.kind, nxt.token, nxt.retryable)
    if wrong_token and mutation == "wrong-token-events-apply" and after != before:
        return replace(nxt, wrong_token_moved=True)
    return nxt


def invite_steps(state: InviteState, mutation: InviteMutation) -> Iterable[tuple[str, InviteState]]:
    for event in _INVITE_EVENTS:
        nxt = _invite_reducer(state, event, mutation)
        yield f"invite event {event[0]} for token {event[1]}", nxt


def invite_redemption_never_starts_before_acceptance_or_retryable_failure(state: InviteState) -> bool:
    if state.kind != "redeeming":
        return True
    return state.accept_completed


def invite_terminal_redemption_outcomes_require_an_active_redeeming_state(state: InviteState) -> bool:
    if state.kind not in {"pendingApproval", "redeemed"}:
        return True
    return state.redeem_started


def invite_events_for_a_different_token_cannot_move_the_state(state: InviteState) -> bool:
    return not state.wrong_token_moved


def nonretryable_invite_redemption_failure_cannot_reenter_redeeming(state: InviteState) -> bool:
    return not state.redeem_after_final_failure


def invite_states_remain_inside_the_closed_kind_machine(state: InviteState) -> bool:
    return state.kind in {"idle", "accepting", "accepted", "acceptFailed", "redeeming", "pendingApproval", "redeemed", "redeemFailed"}


def fmt_invite(state: InviteState) -> str:
    return f"invite[{state.kind}:{state.token or '-'}, retryable={state.retryable}]"


# ── Machine 2: approval undo queue and rejection confirmation ───────────

# case -> (action, operator path, outcome)
APPROVAL_CASES = {
    "approve-success": ("approve", "direct", "success"),
    "approve-undo": ("approve", "direct-undo", "success"),
    "reject-success": ("reject", "confirm", "success"),
    "reject-failure": ("reject", "confirm", "failure"),
    "reject-undo": ("reject", "confirm-undo", "success"),
}


@dataclass(frozen=True)
class ApprovalState:
    case: str
    stage: str = "browse"  # browse / confirm / scheduled / flushed / settled / terminal
    terminal: bool = False
    confirmation_open: bool = False
    confirmation_used: bool = False
    entry_status: str = ""
    timer_active: bool = False
    plan_present: bool = False
    duplicate_flush_observed: bool = False
    submissions: int = 0
    undo_called: bool = False
    undo_effective: bool = False
    error_visible: bool = False
    success_exit_timer: bool = False
    events: tuple[str, ...] = ()


APPROVAL_INITIAL = tuple(ApprovalState(case) for case in APPROVAL_CASES)


def approval_steps(state: ApprovalState, mutation: ApprovalMutation) -> Iterable[tuple[str, ApprovalState]]:
    if state.terminal:
        return
    action, operator, outcome = APPROVAL_CASES[state.case]

    if state.stage == "browse":
        if action == "reject":
            if mutation == "reject-without-confirm":
                yield "mutation: reject is scheduled without the explicit confirmation state", replace(
                    state,
                    stage="scheduled",
                    entry_status="undo",
                    timer_active=True,
                    plan_present=True,
                    events=state.events + ("mutation-reject-scheduled-without-confirm",),
                )
                return
            yield "the first reject request opens the explicit rejection confirmation", replace(
                state,
                stage="confirm",
                confirmation_open=True,
                events=state.events + ("reject-confirmation-opened",),
            )
            return
        yield "approve is the direct positive action and enters the undo queue", replace(
            state,
            stage="scheduled",
            entry_status="undo",
            timer_active=True,
            plan_present=True,
            events=state.events + ("approve-scheduled-in-undo-queue",),
        )
        return

    if state.stage == "confirm":
        yield "the explicit confirm-reject action schedules rejection into the undo queue", replace(
            state,
            stage="scheduled",
            confirmation_open=False,
            confirmation_used=True,
            entry_status="undo",
            timer_active=True,
            plan_present=True,
            events=state.events + ("reject-confirmed", "reject-scheduled-in-undo-queue"),
        )
        return

    if state.stage == "scheduled":
        if operator.endswith("undo"):
            undo_can_apply = mutation != "undo-does-not-cancel"
            yield "undo inside the five-second window cancels the timer and plan before any network submission", replace(
                state,
                stage="terminal",
                terminal=True,
                entry_status="" if undo_can_apply else "undo",
                timer_active=False if undo_can_apply else state.timer_active,
                plan_present=False if undo_can_apply else state.plan_present,
                undo_called=True,
                undo_effective=undo_can_apply,
                events=state.events + (("undo-before-flush-cancels-decision",) if undo_can_apply else ("mutation-undo-fails-to-cancel",)),
            )
            return
        early = mutation == "submit-before-window"
        yield "the undo deadline or explicit flush starts exactly one batch submission", replace(
            state,
            stage="flushed",
            entry_status="submitting",
            timer_active=False,
            submissions=1,
            events=state.events + (("mutation-submit-before-undo-window",) if early else ("undo-window-elapsed-or-flushed",)) + ("batch-submitting",),
        )
        return

    if state.stage == "flushed":
        if not state.duplicate_flush_observed:
            duplicate_resubmits = mutation == "duplicate-flush-resubmits"
            yield "a duplicate timeout or explicit flush races the in-flight batch submission", replace(
                state,
                duplicate_flush_observed=True,
                submissions=state.submissions + (1 if duplicate_resubmits else 0),
                events=state.events + (("mutation-duplicate-flush-resubmits",) if duplicate_resubmits else ("duplicate-flush-blocked-by-submitting-guard",)),
            )
            return
        leak = mutation == "timer-or-plan-leaked"
        yield "submission cleanup clears the undo timer and plan exactly once", replace(
            state,
            stage="settled",
            timer_active=leak,
            plan_present=leak,
            events=state.events + (("clear-undo-timer-and-plan",) if not leak else ("mutation-timer-or-plan-leaked",)),
        )
        return

    if state.stage == "settled":
        if outcome == "failure":
            keeps_entry = mutation == "failure-keeps-entry-no-error"
            yield "a failed approval decision returns the item to the list with a closed error message", replace(
                state,
                stage="terminal",
                terminal=True,
                entry_status="submitting" if keeps_entry else "",
                error_visible=not keeps_entry,
                events=state.events + (("mutation-failure-keeps-entry-no-error",) if keeps_entry else ("decision-failed-item-restored-with-error",)),
            )
            return
        yield "a successful approval decision enters the bounded success-exit path", replace(
            state,
            stage="terminal",
            terminal=True,
            entry_status="succeeded",
            success_exit_timer=True,
            events=state.events + ("decision-succeeded", "success-exit-timer-armed"),
        )


def rejection_is_never_scheduled_without_explicit_confirmation(state: ApprovalState) -> bool:
    action, _operator, _outcome = APPROVAL_CASES[state.case]
    if action != "reject" or not state.entry_status:
        return True
    return state.confirmation_used and "mutation-reject-scheduled-without-confirm" not in state.events


def queued_approval_decisions_do_not_submit_before_undo_window_flush(state: ApprovalState) -> bool:
    if "mutation-submit-before-undo-window" in state.events:
        return False
    if state.submissions == 0:
        return True
    return "undo-window-elapsed-or-flushed" in state.events


def undo_before_flush_cancels_the_decision_without_network_submission(state: ApprovalState) -> bool:
    _action, operator, _outcome = APPROVAL_CASES[state.case]
    if not state.terminal or not operator.endswith("undo"):
        return True
    return state.undo_called and state.undo_effective and state.submissions == 0 and not state.timer_active and not state.plan_present and not state.entry_status


def flushed_approval_batch_submits_once_and_clears_undo_lifecycle_state(state: ApprovalState) -> bool:
    _action, operator, _outcome = APPROVAL_CASES[state.case]
    if not state.terminal or operator.endswith("undo"):
        return True
    return state.submissions == 1 and not state.timer_active and not state.plan_present


def failed_approval_decisions_restore_items_with_closed_errors_and_successes_exit_bounded(state: ApprovalState) -> bool:
    if not state.terminal:
        return True
    _action, operator, outcome = APPROVAL_CASES[state.case]
    if operator.endswith("undo"):
        return True
    if outcome == "failure":
        return state.error_visible and state.entry_status == "" and state.submissions == 1
    return state.entry_status == "succeeded" and state.success_exit_timer and state.submissions == 1


def fmt_approval(state: ApprovalState) -> str:
    return (
        f"approval[{state.case}/{state.stage}, entry={state.entry_status or '-'}, submissions={state.submissions}, "
        f"timer={state.timer_active}, plan={state.plan_present}, error={state.error_visible}]"
    )


# ── Machine 3: login next remains a local non-login path ────────────────

NEXT_CASES = {
    "empty": "",
    "home": "/home",
    "room": " /rooms/room-1?tab=chat ",
    "protocol-relative": "//evil.example/path",
    "external": "https://evil.example/path",
    "login-loop": "/login?next=%2Fhome",
}


@dataclass(frozen=True)
class NextState:
    case: str
    terminal: bool = False
    resolved: str = ""
    accepted: bool = False


NEXT_INITIAL = tuple(NextState(case) for case in NEXT_CASES)


def next_steps(state: NextState, mutation: NextMutation) -> Iterable[tuple[str, NextState]]:
    if state.terminal:
        return
    raw = NEXT_CASES[state.case]
    trimmed = raw.strip()
    safe = bool(trimmed) and trimmed.startswith("/") and not trimmed.startswith("//") and not trimmed.startswith("/login")
    if mutation == "protocol-relative-accepted" and trimmed.startswith("//"):
        safe = True
    if mutation == "login-loop-accepted" and trimmed.startswith("/login"):
        safe = True
    if mutation == "external-url-accepted" and trimmed.startswith("https://"):
        safe = True
    yield "resolve the post-login next path through the local non-login fallback boundary", replace(
        state,
        terminal=True,
        resolved=trimmed if safe else "/home",
        accepted=safe,
    )


def login_next_resolution_accepts_only_local_non_login_paths(state: NextState) -> bool:
    if not state.terminal:
        return True
    expected_safe = state.case in {"home", "room"}
    return state.accepted == expected_safe


def login_next_resolution_never_leaves_the_origin_or_returns_to_login(state: NextState) -> bool:
    if not state.terminal:
        return True
    return state.resolved.startswith("/") and not state.resolved.startswith("//") and not state.resolved.startswith("/login")


def fmt_next(state: NextState) -> str:
    return f"login-next[{state.case}, resolved={state.resolved or '-'}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _invite_check(invariant: str, predicate, mutation: InviteMutation = "none"):
    return bfs_check(
        model=INVITE_MODEL if mutation == "none" else f"{INVITE_MODEL}/{mutation}",
        invariant=invariant,
        initial=INVITE_INITIAL,
        successors=lambda state: invite_steps(state, mutation),
        holds=predicate,
        max_states=100_000,
    )


def _approval_check(invariant: str, predicate, mutation: ApprovalMutation = "none"):
    return bfs_check(
        model=APPROVAL_MODEL if mutation == "none" else f"{APPROVAL_MODEL}/{mutation}",
        invariant=invariant,
        initial=APPROVAL_INITIAL,
        successors=lambda state: approval_steps(state, mutation),
        holds=predicate,
    )


def _next_check(invariant: str, predicate, mutation: NextMutation = "none"):
    return bfs_check(
        model=NEXT_MODEL if mutation == "none" else f"{NEXT_MODEL}/{mutation}",
        invariant=invariant,
        initial=NEXT_INITIAL,
        successors=lambda state: next_steps(state, mutation),
        holds=predicate,
    )


INVITE_SPECS = (
    ("invite redemption never starts before acceptance or retryable failure", invite_redemption_never_starts_before_acceptance_or_retryable_failure),
    ("invite terminal redemption outcomes require an active redeeming state", invite_terminal_redemption_outcomes_require_an_active_redeeming_state),
    ("invite events for a different token cannot move the state", invite_events_for_a_different_token_cannot_move_the_state),
    ("nonretryable invite redemption failure cannot reenter redeeming", nonretryable_invite_redemption_failure_cannot_reenter_redeeming),
    ("invite states remain inside the closed kind machine", invite_states_remain_inside_the_closed_kind_machine),
)

APPROVAL_SPECS = (
    ("rejection is never scheduled without explicit confirmation", rejection_is_never_scheduled_without_explicit_confirmation),
    ("queued approval decisions do not submit before undo-window flush", queued_approval_decisions_do_not_submit_before_undo_window_flush),
    ("undo before flush cancels the decision without network submission", undo_before_flush_cancels_the_decision_without_network_submission),
    ("flushed approval batch submits once and clears undo lifecycle state", flushed_approval_batch_submits_once_and_clears_undo_lifecycle_state),
    ("failed approval decisions restore items with closed errors and successes exit bounded", failed_approval_decisions_restore_items_with_closed_errors_and_successes_exit_bounded),
)

NEXT_SPECS = (
    ("login next resolution accepts only local non-login paths", login_next_resolution_accepts_only_local_non_login_paths),
    ("login next resolution never leaves the origin or returns to login", login_next_resolution_never_leaves_the_origin_or_returns_to_login),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_invite_check(name, predicate), fmt_invite, "proved") for name, predicate in INVITE_SPECS]
        checks.extend((_approval_check(name, predicate), fmt_approval, "proved") for name, predicate in APPROVAL_SPECS)
        checks.extend((_next_check(name, predicate), fmt_next, "proved") for name, predicate in NEXT_SPECS)
        return checks

    invite_variants = (
        ("wrong-token-events-apply", "mutation accepting wrong-token events breaks invite token pinning", invite_events_for_a_different_token_cannot_move_the_state),
        ("direct-redeem-from-idle", "mutation allowing direct redemption bypasses invite acceptance", invite_redemption_never_starts_before_acceptance_or_retryable_failure),
        ("terminal-without-redeeming", "mutation accepting terminal redemption without redeeming breaks lifecycle ordering", invite_terminal_redemption_outcomes_require_an_active_redeeming_state),
        ("nonretryable-retry-allowed", "mutation retrying a nonretryable invite failure breaks terminal failure semantics", nonretryable_invite_redemption_failure_cannot_reenter_redeeming),
    )
    approval_variants = (
        ("reject-without-confirm", "mutation scheduling reject without confirmation bypasses the destructive-action gate", rejection_is_never_scheduled_without_explicit_confirmation),
        ("submit-before-window", "mutation submitting inside the undo window defeats the approval undo boundary", queued_approval_decisions_do_not_submit_before_undo_window_flush),
        ("undo-does-not-cancel", "mutation letting undo fail after submission leaves stale undo lifecycle state", undo_before_flush_cancels_the_decision_without_network_submission),
        ("duplicate-flush-resubmits", "mutation letting a duplicate flush resubmit breaks exactly-once approval submission", flushed_approval_batch_submits_once_and_clears_undo_lifecycle_state),
        ("timer-or-plan-leaked", "mutation leaking the undo timer or plan breaks exactly-once batch cleanup", flushed_approval_batch_submits_once_and_clears_undo_lifecycle_state),
        ("failure-keeps-entry-no-error", "mutation hiding a failed decision keeps the item stuck without a closed error", failed_approval_decisions_restore_items_with_closed_errors_and_successes_exit_bounded),
    )
    next_variants = (
        ("protocol-relative-accepted", "mutation accepting protocol-relative next leaves the origin", login_next_resolution_never_leaves_the_origin_or_returns_to_login),
        ("login-loop-accepted", "mutation accepting a login next creates a login redirect loop", login_next_resolution_accepts_only_local_non_login_paths),
        ("external-url-accepted", "mutation accepting external next URLs leaves the origin", login_next_resolution_never_leaves_the_origin_or_returns_to_login),
    )

    checks = []
    for mutation, invariant, predicate in invite_variants:
        checks.append((_invite_check(invariant, predicate, mutation), fmt_invite, "counterexample"))
    for mutation, invariant, predicate in approval_variants:
        checks.append((_approval_check(invariant, predicate, mutation), fmt_approval, "counterexample"))
    for mutation, invariant, predicate in next_variants:
        checks.append((_next_check(invariant, predicate, mutation), fmt_next, "counterexample"))
    return checks
