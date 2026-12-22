"""Model 54 — Wave 106C member confirmation and attachment focus boundaries.

Grounding in Wave 106C (PR #333) on origin/main:

- ``frontend/src/components/panels/PermissionsMembersSection.tsx`` makes role
  selection an explicit pending confirmation instead of an immediate write.  A
  failed role write leaves that confirmation open, clears the busy flag, and the
  hook exposes a closed error.  Successful confirmation clears the state and
  restores focus to the role selector.
- Direct member removals also use a pending inline confirmation before DELETE.
  Encrypted members without a usable XMTP address follow the older strict
  two-stage warning path in ``PermissionsPanel.tsx`` rather than degrading to a
  one-click direct removal.  Removal failures surface retry/error copy.
- ``frontend/src/components/room/ComposerAttachmentDock.tsx`` uses generation
  and abort-controller guards so stale encryption completions cannot publish,
  and cancellation/error-dismissal paths restore focus to the attachment trigger.

Honesty boundary: the shipped direct-removal implementation clears its inline
confirmation in ``finally`` even when the DELETE failed; the strict missing-address
path also clears ``confirmRemoveId`` before the attempt.  This model therefore
proves the true confirmation-before-write and failure-feedback boundaries, but it
does not claim that failed removals preserve their confirmation state.  That
residual UX gap is reported separately instead of being hidden by the model.
React rendering is abstracted to reducer-like state transitions; browser frame
scheduling is represented by ordered focus events.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MEMBER_MODEL = "wave106c-member-role-removal-explicit-confirmation-feedback-boundary"
ATTACHMENT_MODEL = "wave106c-attachment-generation-abort-focus-restoration-boundary"

MemberMutation = Literal[
    "none",
    "role-select-writes-immediately",
    "role-failure-clears-pending",
    "removal-direct-immediate",
    "missing-address-direct-removal",
    "failure-error-hidden",
    "confirmations-coexist",
    "focus-restore-omitted",
]
AttachmentMutation = Literal[
    "none",
    "focus-restores-omitted",
    "stale-completion-applies",
    "abort-or-generation-skipped",
    "cancel-send-before-focus",
]

MEMBER_CASES = (
    "role-select-only",
    "role-cancel",
    "role-success",
    "role-failure",
    "removal-direct-success",
    "removal-direct-failure",
    "removal-missing-success",
    "removal-missing-failure",
    "cross-clear",
)


@dataclass(frozen=True)
class MemberState:
    case: str
    step: int = 0
    terminal: bool = False
    role_pending: bool = False
    removal_pending: bool = False
    strict_confirm: bool = False
    busy: bool = False
    network_calls: tuple[str, ...] = ()
    error_visible: bool = False
    message_visible: bool = False
    focus_events: tuple[str, ...] = ()
    hub_delete: bool = False
    events: tuple[str, ...] = ()


MEMBER_INITIAL = tuple(MemberState(case) for case in MEMBER_CASES)


def _finish_member(state: MemberState, **updates) -> MemberState:
    return replace(state, terminal=True, **updates)


def member_steps(state: MemberState, mutation: MemberMutation) -> Iterable[tuple[str, MemberState]]:
    if state.terminal:
        return

    if state.case.startswith("role-"):
        if state.step == 0:
            immediate = mutation == "role-select-writes-immediately"
            calls = state.network_calls + (("put-role",) if immediate else ())
            events = state.events + (("select-role", "mutation-immediate-put-role") if immediate else ("select-role",))
            yield "choose a different member role in the select control", replace(
                state,
                step=1,
                role_pending=not immediate,
                network_calls=calls,
                events=events,
            )
            return
        if state.case == "role-select-only":
            yield "leave the selected role pending behind explicit confirmation without any network write", _finish_member(
                state,
                step=2,
                events=state.events + ("await-role-confirmation",),
            )
            return
        if state.case == "role-cancel":
            focus = () if mutation == "focus-restore-omitted" else ("focus-role-select",)
            yield "cancel the pending role change without a network write and restore focus to the role selector", _finish_member(
                state,
                step=2,
                role_pending=False,
                focus_events=state.focus_events + focus,
                events=state.events + ("cancel-role-change",) + focus,
            )
            return
        if state.step == 1:
            yield "confirm the pending role change and issue the single role PUT while busy", replace(
                state,
                step=2,
                busy=True,
                network_calls=state.network_calls + ("put-role",),
                events=state.events + ("confirm-role-change", "put-role"),
            )
            return
        success = state.case == "role-success"
        if success:
            focus = () if mutation == "focus-restore-omitted" else ("focus-role-select",)
            yield "close a successful role confirmation, show the result, and restore selector focus", _finish_member(
                state,
                step=3,
                busy=False,
                role_pending=False,
                message_visible=True,
                focus_events=state.focus_events + focus,
                events=state.events + ("role-write-success", "close-role-confirmation") + focus,
            )
            return
        keeps_pending = mutation != "role-failure-clears-pending"
        visible = mutation != "failure-error-hidden"
        yield "keep a failed role confirmation open, clear busy, and surface the closed failure reason", _finish_member(
            state,
            step=3,
            busy=False,
            role_pending=keeps_pending,
            error_visible=visible,
            events=state.events + (("role-write-failed", "error-visible") if visible else ("role-write-failed", "mutation-error-hidden")),
        )
        return

    if state.case.startswith("removal-direct"):
        if state.step == 0:
            immediate = mutation == "removal-direct-immediate"
            yield "open the direct-removal inline confirmation before any member DELETE", replace(
                state,
                step=1,
                removal_pending=not immediate,
                network_calls=state.network_calls + (("delete-member",) if immediate else ()),
                events=state.events + (("click-remove", "delete-member", "mutation-immediate-delete") if immediate else ("click-remove", "pending-removal-opened")),
            )
            return
        if state.step == 1:
            yield "confirm the pending direct removal and issue the member DELETE", replace(
                state,
                step=2,
                network_calls=state.network_calls + ("delete-member",),
                hub_delete=True,
                events=state.events + ("confirm-direct-removal", "delete-member"),
            )
            return
        success = state.case == "removal-direct-success"
        visible = success or mutation != "failure-error-hidden"
        yield "finish the direct removal attempt with success copy or a visible retryable failure reason", _finish_member(
            state,
            step=3,
            removal_pending=False,
            message_visible=success,
            error_visible=visible and not success,
            events=state.events + (("removal-success",) if success else (("removal-failed", "error-visible") if visible else ("removal-failed", "mutation-error-hidden"))),
        )
        return

    if state.case.startswith("removal-missing"):
        if state.step == 0:
            direct = mutation == "missing-address-direct-removal"
            yield "route an encrypted member without a usable XMTP address into the strict missing-address warning path", replace(
                state,
                step=1,
                strict_confirm=not direct,
                network_calls=state.network_calls + (("delete-member",) if direct else ()),
                hub_delete=direct,
                events=state.events + (("click-remove-missing-address", "delete-member", "mutation-direct-missing-address-delete") if direct else ("click-remove-missing-address", "strict-confirm-opened")),
            )
            return
        if state.step == 1:
            yield "use the second strict confirmation before the Hub DELETE and durable revocation path", replace(
                state,
                step=2,
                strict_confirm=False,
                network_calls=state.network_calls + ("delete-member",),
                hub_delete=True,
                events=state.events + ("confirm-missing-address-removal", "delete-member", "persist-or-read-revoking-intent"),
            )
            return
        success = state.case == "removal-missing-success"
        visible = success or mutation != "failure-error-hidden"
        yield "finish the strict removal path with success copy or a visible failure reason", _finish_member(
            state,
            step=3,
            message_visible=success,
            error_visible=visible and not success,
            events=state.events + (("strict-removal-success",) if success else (("strict-removal-failed", "error-visible") if visible else ("strict-removal-failed", "mutation-error-hidden"))),
        )
        return

    if state.case == "cross-clear":
        if state.step == 0:
            yield "open a direct-removal confirmation for one member", replace(
                state,
                step=1,
                removal_pending=True,
                events=state.events + ("pending-removal-opened",),
            )
            return
        coexist = mutation == "confirmations-coexist"
        yield "selecting a role replaces the removal confirmation so two destructive confirmations cannot coexist", _finish_member(
            state,
            step=2,
            removal_pending=coexist,
            role_pending=True,
            events=state.events + (("select-role", "mutation-confirmations-coexist") if coexist else ("select-role", "clear-pending-removal")),
        )
        return


def member_role_put_requires_an_explicit_pending_confirmation(state: MemberState) -> bool:
    if "put-role" not in state.events:
        return state.case != "role-select-only" or "mutation-immediate-put-role" not in state.events
    if "confirm-role-change" not in state.events:
        return False
    return state.events.index("confirm-role-change") < state.events.index("put-role")


def role_failure_preserves_confirmation_and_reports_reason_while_success_closes_with_focus(state: MemberState) -> bool:
    if not state.terminal:
        return True
    if state.case == "role-failure":
        return state.role_pending and not state.busy and state.error_visible
    if state.case == "role-success":
        return not state.role_pending and not state.busy and state.message_visible and "focus-role-select" in state.focus_events
    return True


def direct_member_removal_delete_requires_confirmation_and_reports_failure(state: MemberState) -> bool:
    if state.case not in {"removal-direct-success", "removal-direct-failure"}:
        return True
    if "delete-member" in state.events:
        if "confirm-direct-removal" not in state.events or state.events.index("confirm-direct-removal") > state.events.index("delete-member"):
            return False
    if not state.terminal:
        return True
    if state.case == "removal-direct-failure":
        return state.error_visible
    return state.message_visible


def encrypted_missing_address_removal_uses_strict_second_confirmation_without_downgrade(state: MemberState) -> bool:
    if state.case not in {"removal-missing-success", "removal-missing-failure"}:
        return True
    if "delete-member" in state.events:
        if "confirm-missing-address-removal" not in state.events or state.events.index("confirm-missing-address-removal") > state.events.index("delete-member"):
            return False
    if not state.terminal:
        return "strict-confirm-opened" in state.events or state.step == 0
    return state.hub_delete and "persist-or-read-revoking-intent" in state.events and (state.message_visible or state.error_visible)


def member_confirmation_states_are_mutually_exclusive_and_cancel_restores_focus_without_network(state: MemberState) -> bool:
    if state.role_pending and state.removal_pending:
        return False
    if not state.terminal or state.case != "role-cancel":
        return True
    return state.network_calls == () and not state.role_pending and "focus-role-select" in state.focus_events


def fmt_member(state: MemberState) -> str:
    return f"member-confirm[{state.case}, step={state.step}, role={state.role_pending}, removal={state.removal_pending}, strict={state.strict_confirm}]"


# ── Attachment generation/abort/focus machine ─────────────────────────

ATTACHMENT_CASES = (
    "cancel-encryption",
    "stale-completion",
    "error-dismiss",
    "send-cancel",
    "unmount-active",
)


@dataclass(frozen=True)
class AttachmentState:
    case: str
    step: int = 0
    terminal: bool = False
    generation: int = 0
    controller_active: bool = False
    abort_count: int = 0
    input_reset: bool = False
    focus_frame_scheduled: bool = False
    focus_after_reset: bool = False
    state_kind: str = "idle"
    onready_calls: int = 0
    cancel_send_calls: int = 0
    events: tuple[str, ...] = ()


def _attachment_initial(case: str) -> AttachmentState:
    if case in {"cancel-encryption", "stale-completion", "unmount-active"}:
        return AttachmentState(case, controller_active=True, state_kind="encrypting")
    if case == "error-dismiss":
        return AttachmentState(case, state_kind="error")
    if case == "send-cancel":
        return AttachmentState(case, state_kind="sending")
    return AttachmentState(case)


ATTACHMENT_INITIAL = tuple(_attachment_initial(case) for case in ATTACHMENT_CASES)


def _finish_attachment(state: AttachmentState, **updates) -> AttachmentState:
    return replace(state, terminal=True, **updates)


def attachment_steps(state: AttachmentState, mutation: AttachmentMutation) -> Iterable[tuple[str, AttachmentState]]:
    if state.terminal:
        return

    if state.case == "cancel-encryption":
        guarded = mutation != "abort-or-generation-skipped"
        focus = mutation != "focus-restores-omitted"
        events = ["cancel-encryption"]
        if guarded:
            events.extend(("generation-increment", "abort-controller"))
        else:
            events.append("mutation-no-generation-or-abort")
        events.append("reset-input")
        if focus:
            events.append("requestAnimationFrame-focus-trigger")
        yield "cancel encryption by invalidating the generation, aborting the controller, resetting input, and restoring trigger focus", _finish_attachment(
            state,
            generation=state.generation + (1 if guarded else 0),
            controller_active=state.controller_active if not guarded else False,
            abort_count=state.abort_count + (1 if guarded else 0),
            input_reset=True,
            focus_frame_scheduled=focus,
            focus_after_reset=focus,
            state_kind="idle",
            events=state.events + tuple(events),
        )
        return

    if state.case == "stale-completion":
        if state.step == 0:
            yield "cancel the live encryption before the stale completion arrives", replace(
                state,
                step=1,
                generation=1,
                controller_active=False,
                abort_count=1,
                input_reset=True,
                state_kind="idle",
                events=state.events + ("cancel-encryption", "generation-increment", "abort-controller", "reset-input"),
            )
            return
        applies = mutation == "stale-completion-applies"
        yield "drop the stale or aborted encryption completion behind the generation and abort guards", _finish_attachment(
            state,
            step=2,
            state_kind="encrypting" if applies else "idle",
            onready_calls=1 if applies else 0,
            events=state.events + (("stale-completion", "mutation-stale-onready-applies") if applies else ("stale-completion", "generation-abort-guard-drop")),
        )
        return

    if state.case == "error-dismiss":
        focus = mutation != "focus-restores-omitted"
        events = ["dismiss-error", "state-idle"] + (["requestAnimationFrame-focus-trigger"] if focus else ["mutation-focus-omitted"])
        yield "dismiss the attachment error to idle and restore focus to the attachment trigger", _finish_attachment(
            state,
            state_kind="idle",
            focus_frame_scheduled=focus,
            focus_after_reset=focus,
            events=state.events + tuple(events),
        )
        return

    if state.case == "send-cancel":
        focus = mutation != "focus-restores-omitted"
        if mutation == "cancel-send-before-focus":
            events = ("cancel-outbound-send", "requestAnimationFrame-focus-trigger" if focus else "mutation-focus-omitted")
        else:
            events = (("requestAnimationFrame-focus-trigger", "cancel-outbound-send") if focus else ("mutation-focus-omitted", "cancel-outbound-send"))
        yield "restore attachment trigger focus before requesting cancellation of the outbound chunked send", _finish_attachment(
            state,
            focus_frame_scheduled=focus,
            focus_after_reset=focus,
            cancel_send_calls=1,
            events=state.events + tuple(events),
        )
        return

    if state.case == "unmount-active":
        guarded = mutation != "abort-or-generation-skipped"
        yield "unmounting the dock invalidates the generation and aborts the active encryption controller", _finish_attachment(
            state,
            generation=state.generation + (1 if guarded else 0),
            controller_active=state.controller_active if not guarded else False,
            abort_count=state.abort_count + (1 if guarded else 0),
            events=state.events + (("unmount", "generation-increment", "abort-controller") if guarded else ("unmount", "mutation-no-generation-or-abort")),
        )
        return


def attachment_cancel_and_unmount_invalidate_generation_abort_and_restore_focus_in_order(state: AttachmentState) -> bool:
    if not state.terminal:
        return True
    if state.case in {"cancel-encryption", "unmount-active"}:
        if state.generation < 1 or state.controller_active or state.abort_count != 1:
            return False
    if state.case == "cancel-encryption":
        if not state.input_reset or not state.focus_frame_scheduled or not state.focus_after_reset:
            return False
        return state.events.index("reset-input") < state.events.index("requestAnimationFrame-focus-trigger")
    return True


def stale_or_aborted_attachment_completions_never_publish_or_resurrect_encryption(state: AttachmentState) -> bool:
    if not state.terminal or state.case != "stale-completion":
        return True
    return state.onready_calls == 0 and state.state_kind == "idle" and "generation-abort-guard-drop" in state.events


def attachment_error_and_send_cancellation_restore_trigger_focus_before_cancellation(state: AttachmentState) -> bool:
    if not state.terminal:
        return True
    if state.case == "error-dismiss":
        return state.state_kind == "idle" and state.focus_frame_scheduled and "requestAnimationFrame-focus-trigger" in state.events
    if state.case == "send-cancel":
        return (
            state.focus_frame_scheduled
            and state.cancel_send_calls == 1
            and "requestAnimationFrame-focus-trigger" in state.events
            and "cancel-outbound-send" in state.events
            and state.events.index("requestAnimationFrame-focus-trigger") < state.events.index("cancel-outbound-send")
        )
    return True


def fmt_attachment(state: AttachmentState) -> str:
    return f"attachment-focus[{state.case}, step={state.step}, kind={state.state_kind}, gen={state.generation}, active={state.controller_active}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _member_check(invariant: str, predicate, mutation: MemberMutation = "none"):
    return bfs_check(
        model=MEMBER_MODEL if mutation == "none" else f"{MEMBER_MODEL}/{mutation}",
        invariant=invariant,
        initial=MEMBER_INITIAL,
        successors=lambda state: member_steps(state, mutation),
        holds=predicate,
    )


def _attachment_check(invariant: str, predicate, mutation: AttachmentMutation = "none"):
    return bfs_check(
        model=ATTACHMENT_MODEL if mutation == "none" else f"{ATTACHMENT_MODEL}/{mutation}",
        invariant=invariant,
        initial=ATTACHMENT_INITIAL,
        successors=lambda state: attachment_steps(state, mutation),
        holds=predicate,
    )


MEMBER_SPECS = (
    ("member role PUT requires an explicit pending confirmation", member_role_put_requires_an_explicit_pending_confirmation),
    ("role failure preserves confirmation and reports reason while success closes with focus", role_failure_preserves_confirmation_and_reports_reason_while_success_closes_with_focus),
    ("direct member removal DELETE requires confirmation and reports failure", direct_member_removal_delete_requires_confirmation_and_reports_failure),
    ("encrypted missing-address removal uses strict second confirmation without downgrade", encrypted_missing_address_removal_uses_strict_second_confirmation_without_downgrade),
    ("member confirmation states are mutually exclusive and cancel restores focus without network", member_confirmation_states_are_mutually_exclusive_and_cancel_restores_focus_without_network),
)

ATTACHMENT_SPECS = (
    ("attachment cancel and unmount invalidate generation abort and restore focus in order", attachment_cancel_and_unmount_invalidate_generation_abort_and_restore_focus_in_order),
    ("stale or aborted attachment completions never publish or resurrect encryption", stale_or_aborted_attachment_completions_never_publish_or_resurrect_encryption),
    ("attachment error and send cancellation restore trigger focus before cancellation", attachment_error_and_send_cancellation_restore_trigger_focus_before_cancellation),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_member_check(name, predicate), fmt_member, "proved") for name, predicate in MEMBER_SPECS]
        checks.extend((_attachment_check(name, predicate), fmt_attachment, "proved") for name, predicate in ATTACHMENT_SPECS)
        return checks

    member_variants = (
        ("role-select-writes-immediately", "mutation writing a role on select bypasses explicit member confirmation", member_role_put_requires_an_explicit_pending_confirmation),
        ("role-failure-clears-pending", "mutation clearing a failed role confirmation loses the operator's destructive-action context", role_failure_preserves_confirmation_and_reports_reason_while_success_closes_with_focus),
        ("removal-direct-immediate", "mutation deleting directly on the first remove click bypasses inline confirmation", direct_member_removal_delete_requires_confirmation_and_reports_failure),
        ("missing-address-direct-removal", "mutation downgrading missing-address encrypted removal skips the strict warning path", encrypted_missing_address_removal_uses_strict_second_confirmation_without_downgrade),
        ("failure-error-hidden", "mutation hiding removal failure copy leaves the operator without a reason", direct_member_removal_delete_requires_confirmation_and_reports_failure),
        ("confirmations-coexist", "mutation letting role and removal confirmations coexist confuses destructive-action targets", member_confirmation_states_are_mutually_exclusive_and_cancel_restores_focus_without_network),
        ("focus-restore-omitted", "mutation omitting focus restoration strands keyboard operators after cancellation", member_confirmation_states_are_mutually_exclusive_and_cancel_restores_focus_without_network),
    )
    attachment_variants = (
        ("focus-restores-omitted", "mutation omitting attachment focus restoration strands keyboard operators", attachment_error_and_send_cancellation_restore_trigger_focus_before_cancellation),
        ("stale-completion-applies", "mutation applying stale encryption completion publishes a cancelled attachment", stale_or_aborted_attachment_completions_never_publish_or_resurrect_encryption),
        ("abort-or-generation-skipped", "mutation skipping generation or abort invalidation lets cancelled encryption continue", attachment_cancel_and_unmount_invalidate_generation_abort_and_restore_focus_in_order),
        ("cancel-send-before-focus", "mutation cancelling send before focus restoration reorders the accessibility recovery path", attachment_error_and_send_cancellation_restore_trigger_focus_before_cancellation),
    )

    checks = []
    for mutation, invariant, predicate in member_variants:
        checks.append((_member_check(invariant, predicate, mutation), fmt_member, "counterexample"))
    for mutation, invariant, predicate in attachment_variants:
        checks.append((_attachment_check(invariant, predicate, mutation), fmt_attachment, "counterexample"))
    return checks
