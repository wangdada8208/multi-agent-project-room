"""Model 58 — Wave 108C permissions, decision disclosure, and helper progress.

Grounding in Wave 108C on origin/main:

- ``frontend/src/components/panels/PermissionsPanel.tsx`` and
  ``PermissionsMembersSection.tsx`` keep direct-removal and strict
  missing-address confirmation state open on API/network failure, preserve the
  error message, and clear confirmation only after a successful removal.
- ``frontend/src/components/room/InlineDecisionCard.tsx`` defaults consequence
  details to closed, keeps ``aria-expanded`` and detail mounting synchronized,
  remembers approvals only for synchronization, clears rejection/non-syncing
  keys, hides actions while syncing, and surfaces errors with ``role=alert``.
- ``frontend/src/pages/HelperPage.tsx`` and ``PairingGuide.tsx`` keep the
  three-step pairing progression monotone: pairing implies a running helper,
  the room-selection link appears only after pairing, expired codes disable
  copying, and mobile flows do not probe the local helper.

Finite scope: React rendering is represented as a finite UI state machine.
Events are user/API/probe transitions; visual text is abstracted to the state
bits that control disclosure, confirmation, accessibility, and progression.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

REMOVAL_MODEL = "wave108c-permissions-removal-confirmation-failure-boundary"
UI_MODEL = "wave108c-decision-disclosure-helper-progress-boundary"

# ── Machine 1: direct and strict member-removal confirmation ──────────────

RemovalMutation = Literal[
    "none",
    "strict-skips-confirm",
    "failure-clears-confirm",
    "success-keeps-confirm",
    "failure-marks-done",
    "failure-drops-error",
]

REMOVAL_CASES = (
    "direct-api-failure",
    "direct-timeout",
    "direct-success",
    "strict-first-failure",
    "strict-success",
    "strict-settle-incomplete",
)


@dataclass(frozen=True)
class RemovalState:
    case: str
    phase: int = 0
    terminal: bool = False
    confirm_open: bool = False
    pending_open: bool = False
    error: str = "stale error"
    revocation_state: str = "none"
    removal_result: str = ""
    api_started: bool = False
    first_click_without_api: bool = False
    events: tuple[str, ...] = ()


REMOVAL_INITIAL = tuple(RemovalState(case) for case in REMOVAL_CASES)


def _strict(case: str) -> bool:
    return case.startswith("strict-")


def _api_outcome(case: str) -> str:
    if case in {"direct-api-failure", "strict-first-failure"}:
        return "api-error"
    if case == "direct-timeout":
        return "timeout"
    if case == "strict-settle-incomplete":
        return "settle-incomplete"
    return "success"


def removal_steps(state: RemovalState, mutation: RemovalMutation) -> Iterable[tuple[str, RemovalState]]:
    if state.terminal:
        return

    if state.phase == 0:
        if _strict(state.case):
            if mutation == "strict-skips-confirm":
                yield "mutation: strict missing-address removal skips the explicit warning confirmation", replace(
                    state,
                    phase=1,
                    api_started=True,
                    revocation_state="working",
                    error="",
                    events=("mutation-strict-skip-confirm", "api-start"),
                )
            else:
                yield "first strict missing-address click opens the warning without calling the API", replace(
                    state,
                    phase=1,
                    confirm_open=True,
                    error="",
                    first_click_without_api=True,
                    events=("strict-confirm-open", "clear-stale-error"),
                )
            return
        yield "direct removal first opens its inline confirmation without calling the API", replace(
            state,
            phase=1,
            pending_open=True,
            first_click_without_api=True,
            events=("direct-confirm-open",),
        )
        return

    if state.phase == 1:
        if not state.api_started:
            yield "the owner confirms removal and the hub DELETE begins in a working revocation state", replace(
                state,
                phase=2,
                api_started=True,
                revocation_state="working",
                error="",
                events=state.events + ("confirm-remove-click", "api-start", "revocation-working"),
            )
            return
        yield "the strict warning confirmation proceeds to the hub DELETE", replace(
            state,
            phase=2,
            events=state.events + ("confirm-remove-click",),
        )
        return

    if state.phase == 2:
        outcome = _api_outcome(state.case)
        if outcome in {"api-error", "timeout"}:
            error = "收回房间权限超时，请检查网络后重试" if outcome == "timeout" else "移除成员失败"
            if mutation == "failure-drops-error":
                error = ""
            revocation = "done" if mutation == "failure-marks-done" else "retry"
            confirm_open = state.confirm_open
            pending_open = state.pending_open
            if mutation == "failure-clears-confirm":
                confirm_open = False
                pending_open = False
            yield "API or network failure keeps confirmation and error state while marking revocation retryable", replace(
                state,
                terminal=True,
                confirm_open=confirm_open,
                pending_open=pending_open,
                error=error,
                revocation_state=revocation,
                removal_result="failed",
                events=state.events + ("api-failure", "remove-error-visible"),
            )
            return

        incomplete = outcome == "settle-incomplete"
        error = "加密群核对还没完成" if incomplete else ""
        confirm_open = state.confirm_open
        pending_open = state.pending_open
        if mutation == "success-keeps-confirm":
            confirm_open = True
            pending_open = True
        else:
            confirm_open = False
            pending_open = False
        yield "successful hub removal settles revocation work and only then clears confirmation state", replace(
            state,
            terminal=True,
            confirm_open=confirm_open,
            pending_open=pending_open,
            error=error,
            revocation_state="retry" if incomplete else "done",
            removal_result="removed",
            events=state.events + ("api-success", "refresh-revocations", "settle-revocations", "clear-confirmation"),
        )
        return


def strict_missing_address_first_click_opens_warning_without_api_and_clears_stale_error(state: RemovalState) -> bool:
    if not state.terminal or not _strict(state.case):
        return True
    return state.first_click_without_api and "strict-confirm-open" in state.events and state.events.index("strict-confirm-open") < state.events.index("api-start")


def direct_api_failure_keeps_inline_confirmation_open_with_error_visible(state: RemovalState) -> bool:
    if not state.terminal or state.case != "direct-api-failure":
        return True
    return state.pending_open and bool(state.error) and state.removal_result == "failed"


def strict_api_failure_keeps_warning_confirmation_open_with_error_visible(state: RemovalState) -> bool:
    if not state.terminal or state.case != "strict-first-failure":
        return True
    return state.confirm_open and bool(state.error) and state.removal_result == "failed"


def successful_removal_clears_direct_and_strict_confirmation_state(state: RemovalState) -> bool:
    if not state.terminal or state.case not in {"direct-success", "strict-success", "strict-settle-incomplete"}:
        return True
    return state.removal_result == "removed" and not state.confirm_open and not state.pending_open


def failed_or_timed_out_removal_marks_revocation_retryable_without_dropping_error(state: RemovalState) -> bool:
    if not state.terminal or state.case not in {"direct-api-failure", "direct-timeout", "strict-first-failure"}:
        return True
    return state.revocation_state == "retry" and bool(state.error) and state.removal_result == "failed"


def fmt_removal(state: RemovalState) -> str:
    return f"removal[{state.case}, confirm={state.confirm_open}, pending={state.pending_open}, error={state.error or '-'}, result={state.removal_result or '-'}]"


# ── Machine 2: decision disclosure and helper pairing progression ─────────

UiMutation = Literal[
    "none",
    "details-default-open",
    "aria-mismatch",
    "no-completion-cleanup",
    "remember-on-reject",
    "syncing-shows-actions",
    "helper-final-without-pair",
    "expired-copy-enabled",
    "mobile-probes",
]

UI_CASES = (
    "decision-initial",
    "decision-toggle",
    "decision-approval",
    "decision-rejection",
    "decision-syncing",
    "helper-not-started",
    "helper-running-unpaired",
    "helper-paired",
    "helper-mobile",
    "pairing-expired",
)


@dataclass(frozen=True)
class UiState:
    case: str
    phase: int = 0
    terminal: bool = False
    details_open: bool = False
    aria_expanded: bool = False
    detail_mounted: bool = False
    key_stored: bool = False
    syncing: bool = False
    actions_visible: bool = True
    detail_toggle_visible: bool = True
    status_visible: bool = False
    running: bool = False
    paired: bool = False
    mobile: bool = False
    final_link: bool = False
    copy_enabled: bool = True
    probe_visible: bool = True
    troubleshooting_visible: bool = False
    regenerate_primary: bool = False
    events: tuple[str, ...] = ()


UI_INITIAL = tuple(UiState(case) for case in UI_CASES)


def ui_steps(state: UiState, mutation: UiMutation) -> Iterable[tuple[str, UiState]]:
    if state.terminal:
        return

    if state.phase == 0:
        updates = {}
        if state.case.startswith("decision-"):
            open_initial = mutation == "details-default-open"
            updates.update(
                details_open=open_initial,
                aria_expanded=open_initial,
                detail_mounted=open_initial,
                key_stored=False,
                syncing=state.case == "decision-syncing",
            )
            if state.case == "decision-syncing":
                actions = mutation == "syncing-shows-actions"
                updates.update(
                    actions_visible=actions,
                    detail_toggle_visible=actions,
                    status_visible=True,
                    key_stored=True,
                )
        elif state.case.startswith("helper-"):
            running = state.case in {"helper-running-unpaired", "helper-paired"}
            paired = state.case == "helper-paired"
            mobile = state.case == "helper-mobile"
            final = paired or mutation == "helper-final-without-pair"
            probing = mutation == "mobile-probes" if mobile else not mobile
            updates.update(
                running=running,
                paired=paired,
                mobile=mobile,
                final_link=final,
                probe_visible=probing,
                troubleshooting_visible=False,
            )
        elif state.case == "pairing-expired":
            copy_enabled = mutation == "expired-copy-enabled"
            updates.update(copy_enabled=copy_enabled, regenerate_primary=True, final_link=False)

        yield "render the initial decision card or helper pairing state", replace(
            state,
            phase=1,
            events=state.events + ("initial-render",),
            **updates,
        )
        return

    if state.phase == 1:
        if state.case == "decision-toggle":
            opened = not state.details_open
            aria = (not opened) if mutation == "aria-mismatch" else opened
            mounted = opened
            yield "toggle consequence details and synchronize expanded state with detail mounting", replace(
                state,
                terminal=True,
                details_open=opened,
                aria_expanded=aria,
                detail_mounted=mounted,
                events=state.events + ("details-toggle",),
            )
            return
        if state.case == "decision-approval":
            yield "approve the request, remember its key for synchronization, and enter syncing", replace(
                state,
                phase=2,
                key_stored=True,
                syncing=True,
                actions_visible=False,
                detail_toggle_visible=False,
                status_visible=True,
                events=state.events + ("approve-remember-key", "syncing-start"),
            )
            return
        if state.case == "decision-rejection":
            key = mutation == "remember-on-reject"
            yield "reject the request and clear any approved decision key", replace(
                state,
                terminal=True,
                key_stored=key,
                events=state.events + (("reject-clear-key" if not key else "mutation-remember-on-reject"),),
            )
            return
        yield "settle the UI state without further user action", replace(state, terminal=True)
        return

    if state.phase == 2 and state.case == "decision-approval":
        cleanup = mutation != "no-completion-cleanup"
        yield "when synchronization leaves the card, the non-syncing effect clears the approved key", replace(
            state,
            terminal=True,
            syncing=False,
            key_stored=not cleanup,
            events=state.events + ("syncing-complete", "effect-clear-approved-key" if cleanup else "mutation-no-completion-cleanup"),
        )


def decision_details_default_closed_with_aria_and_mount_consistent(state: UiState) -> bool:
    if not state.terminal or state.case != "decision-initial":
        return True
    return not state.details_open and not state.aria_expanded and not state.detail_mounted


def toggling_decision_details_keeps_open_aria_and_mounted_state_consistent(state: UiState) -> bool:
    if not state.terminal or state.case != "decision-toggle":
        return True
    return state.details_open and state.aria_expanded and state.detail_mounted and "details-toggle" in state.events


def approval_keys_are_retained_only_during_syncing_and_rejections_store_none(state: UiState) -> bool:
    if not state.terminal or state.case not in {"decision-approval", "decision-rejection"}:
        return True
    if state.case == "decision-rejection":
        return not state.key_stored
    return not state.syncing and not state.key_stored and "approve-remember-key" in state.events and "effect-clear-approved-key" in state.events


def syncing_decision_cards_hide_actions_and_details_while_showing_status(state: UiState) -> bool:
    if not state.terminal or state.case != "decision-syncing":
        return True
    return state.syncing and not state.actions_visible and not state.detail_toggle_visible and state.status_visible


def helper_progress_is_monotone_and_final_room_link_requires_pairing(state: UiState) -> bool:
    if not state.terminal or not state.case.startswith("helper-"):
        return True
    if state.paired and not state.running:
        return False
    if state.final_link and not state.paired:
        return False
    if state.case == "helper-paired":
        return state.running and state.final_link
    return not state.final_link


def expired_pairing_disables_copy_and_mobile_hides_local_probing(state: UiState) -> bool:
    if not state.terminal:
        return True
    if state.case == "pairing-expired":
        return not state.copy_enabled and state.regenerate_primary and not state.final_link
    if state.case == "helper-mobile":
        return state.mobile and not state.probe_visible and not state.troubleshooting_visible
    return True


def fmt_ui(state: UiState) -> str:
    return f"ui[{state.case}, details={state.details_open}/{state.aria_expanded}/{state.detail_mounted}, key={state.key_stored}, running={state.running}, paired={state.paired}]"


def _check(model: str, invariant: str, initial, steps, predicate, mutation="none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: steps(state, mutation),
        holds=predicate,
    )


REMOVAL_SPECS = (
    ("strict missing address first click opens warning without api and clears stale error", strict_missing_address_first_click_opens_warning_without_api_and_clears_stale_error),
    ("direct api failure keeps inline confirmation open with error visible", direct_api_failure_keeps_inline_confirmation_open_with_error_visible),
    ("strict api failure keeps warning confirmation open with error visible", strict_api_failure_keeps_warning_confirmation_open_with_error_visible),
    ("successful removal clears direct and strict confirmation state", successful_removal_clears_direct_and_strict_confirmation_state),
    ("failed or timed out removal marks revocation retryable without dropping error", failed_or_timed_out_removal_marks_revocation_retryable_without_dropping_error),
)

UI_SPECS = (
    ("decision details default closed with aria and mount consistent", decision_details_default_closed_with_aria_and_mount_consistent),
    ("toggling decision details keeps open aria and mounted state consistent", toggling_decision_details_keeps_open_aria_and_mounted_state_consistent),
    ("approval keys are retained only during syncing and rejections store none", approval_keys_are_retained_only_during_syncing_and_rejections_store_none),
    ("syncing decision cards hide actions and details while showing status", syncing_decision_cards_hide_actions_and_details_while_showing_status),
    ("helper progress is monotone and final room link requires pairing", helper_progress_is_monotone_and_final_room_link_requires_pairing),
    ("expired pairing disables copy and mobile hides local probing", expired_pairing_disables_copy_and_mobile_hides_local_probing),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(REMOVAL_MODEL, name, REMOVAL_INITIAL, removal_steps, predicate), fmt_removal, "proved")
            for name, predicate in REMOVAL_SPECS
        ]
        checks.extend(
            (_check(UI_MODEL, name, UI_INITIAL, ui_steps, predicate), fmt_ui, "proved")
            for name, predicate in UI_SPECS
        )
        return checks

    checks = []
    removal_variants = (
        ("strict-skips-confirm", "mutation skipping strict missing-address confirmation removes the warning boundary", strict_missing_address_first_click_opens_warning_without_api_and_clears_stale_error),
        ("failure-clears-confirm", "mutation clearing direct confirmation on failure hides the retry decision", direct_api_failure_keeps_inline_confirmation_open_with_error_visible),
        ("failure-clears-confirm", "mutation clearing strict confirmation on failure loses the missing-address warning", strict_api_failure_keeps_warning_confirmation_open_with_error_visible),
        ("success-keeps-confirm", "mutation keeping confirmation after success leaves stale destructive controls", successful_removal_clears_direct_and_strict_confirmation_state),
        ("failure-marks-done", "mutation marking failed revocation done hides unfinished encryption cleanup", failed_or_timed_out_removal_marks_revocation_retryable_without_dropping_error),
        ("failure-drops-error", "mutation dropping failure text loses the operator-visible retry reason", failed_or_timed_out_removal_marks_revocation_retryable_without_dropping_error),
    )
    checks.extend(
        (_check(REMOVAL_MODEL, invariant, REMOVAL_INITIAL, removal_steps, predicate, mutation), fmt_removal, "counterexample")
        for mutation, invariant, predicate in removal_variants
    )
    ui_variants = (
        ("details-default-open", "mutation opening consequence details by default violates the three-level disclosure boundary", decision_details_default_closed_with_aria_and_mount_consistent),
        ("aria-mismatch", "mutation desynchronizing aria-expanded from mounted details breaks assistive disclosure", toggling_decision_details_keeps_open_aria_and_mounted_state_consistent),
        ("no-completion-cleanup", "mutation leaving approval keys after synchronization completion leaks stale decision state", approval_keys_are_retained_only_during_syncing_and_rejections_store_none),
        ("remember-on-reject", "mutation remembering rejected decision keys confuses later synchronization", approval_keys_are_retained_only_during_syncing_and_rejections_store_none),
        ("syncing-shows-actions", "mutation showing actions while syncing permits duplicate approval decisions", syncing_decision_cards_hide_actions_and_details_while_showing_status),
        ("helper-final-without-pair", "mutation exposing room selection before pairing breaks the three-step progression", helper_progress_is_monotone_and_final_room_link_requires_pairing),
        ("expired-copy-enabled", "mutation enabling copy for expired pairing commands hands users dead credentials", expired_pairing_disables_copy_and_mobile_hides_local_probing),
        ("mobile-probes", "mutation probing local helpers on mobile creates impossible pairing expectations", expired_pairing_disables_copy_and_mobile_hides_local_probing),
    )
    checks.extend(
        (_check(UI_MODEL, invariant, UI_INITIAL, ui_steps, predicate, mutation), fmt_ui, "counterexample")
        for mutation, invariant, predicate in ui_variants
    )
    return checks
