"""Model 62 — Wave 110C attachment recovery, menu scrolling, and room shell.

Grounding: ``ComposerAttachmentDock.tsx`` keeps a failed file in ``retryFile``
for an in-place encryption retry, states that the original file was not sent,
omits retry for an oversized file, invalidates stale/cancelled generations,
resets the hidden input after each attempt, and keeps that input out of Tab
order.  ``composerMenuScroll.ts`` adjusts only the nearest ``role=listbox``
container by the exact overflow delta.  ``RoomShell.tsx`` measures the real
floating dock into composer clearance and focuses the mobile checklist drawer
without scrolling.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave110c-attachment-menu-scroll-roomshell-boundary"
CASES = (
    "input-render",
    "trigger-render-click",
    "failure-crypto",
    "retry-success",
    "failure-copy",
    "retry-visibility-retryable",
    "oversized",
    "cancel-encryption",
    "stale-generation",
    "success-small",
    "success-chunked",
    "input-reset",
    "menu-below",
    "menu-above-nested",
    "menu-visible",
    "menu-no-listbox",
    "roomshell-measure-cleanup",
    "roomshell-drawer",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    input_tab_index: int = -1
    input_aria_hidden: bool = True
    trigger_disabled: bool = False
    trigger_aria: str = "添加加密附件。支持图片与常见文件，单个文件最大 10 MB，端到端加密直传。"
    picker_opened: bool = False
    retry_file: str = ""
    retried_file: str = ""
    retry_visible: bool = False
    choose_other_visible: bool = False
    message_says_not_sent: bool = False
    encryption_started: bool = False
    ready_count: int = 0
    envelope_ciphertext: bool = False
    envelope_has_plaintext: bool = False
    key_present: bool = False
    chunk_registration_before_ready: bool = False
    input_reset: bool = False
    generation_invalidated: bool = False
    menu_scroll_initial: int = 0
    menu_scroll_final: int = 0
    document_scroll_delta: int = 0
    scroll_error: bool = False
    clearance_px: int = 0
    observer_disconnected: bool = False
    resize_listener_removed: bool = False
    drawer_modal_open: bool = False
    drawer_focus_prevent_scroll: bool = False
    drawer_cancel_prevented: bool = False
    drawer_close_called: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _menu(case: str, mutation: str) -> dict:
    events: list[str] = []
    if case == "menu-below":
        initial, menu_top, menu_bottom, option_top, option_bottom = 100, 100, 200, 210, 240
    elif case == "menu-above-nested":
        initial, menu_top, menu_bottom, option_top, option_bottom = 100, 100, 200, 70, 90
    elif case == "menu-visible":
        initial, menu_top, menu_bottom, option_top, option_bottom = 100, 100, 200, 120, 180
    else:
        initial, menu_top, menu_bottom, option_top, option_bottom = 100, 0, 0, 0, 0

    final = initial
    document_delta = 0
    error = False
    has_menu = case != "menu-no-listbox"
    if mutation == "missing-listbox-throws" and not has_menu:
        error = True
        events.append("mutation-missing-listbox-throws")
    elif not has_menu:
        events.append("no-listbox-ancestor-noop")
    elif mutation in {"scroll-outer-document", "menu-scroll-touches-document"}:
        document_delta = 40
        events.append("mutation-document-scrolled-instead-of-listbox")
    elif option_top < menu_top:
        delta = menu_top - option_top
        if mutation == "upward-wrong-delta":
            delta += 9
            events.append("mutation-upward-scroll-uses-wrong-delta")
        final -= delta
        events.append("scroll-nearest-listbox-upward-exact-delta")
    elif option_bottom > menu_bottom:
        delta = option_bottom - menu_bottom
        final += delta
        events.append("scroll-nearest-listbox-downward-exact-delta")
    elif mutation == "visible-scrolls-anyway":
        final += 25
        events.append("mutation-visible-option-scrolls-anyway")
    else:
        events.append("visible-option-no-scroll")
    return {
        "terminal": True, "outcome": "scroll-error" if error else "scrolled",
        "menu_scroll_initial": initial, "menu_scroll_final": final,
        "document_scroll_delta": document_delta, "scroll_error": error,
        "events": tuple(events),
    }


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "input-render":
        tab = 0 if mutation == "input-tabbable" else -1
        hidden = mutation != "input-tabbable"
        events.append("render-hidden-file-input")
        base.update(input_tab_index=tab, input_aria_hidden=hidden)
    elif case == "trigger-render-click":
        aria = "添加加密附件" if mutation == "trigger-missing-budget" else "添加加密附件。支持图片与常见文件，单个文件最大 10 MB，端到端加密直传。"
        opened = mutation != "trigger-missing-budget"
        events.append("click-visible-attachment-trigger")
        base.update(trigger_aria=aria, picker_opened=opened, trigger_disabled=False)
    elif case == "failure-crypto":
        retry_file = "" if mutation == "drop-retry-file" else "file-original-reference"
        events.append("encryption-fails-before-any-send")
        base.update(retry_file=retry_file, message_says_not_sent=True, encryption_started=True, ready_count=0)
    elif case == "retry-success":
        original = "file-original-reference"
        retried = "file-new-reference" if mutation == "retry-uses-new-file" else original
        events.append("retry-click-uses-retained-file")
        base.update(retry_file=original, retried_file=retried, ready_count=1 if retried == original else 0)
    elif case == "failure-copy":
        says = mutation != "failure-copy-omits-not-sent"
        events.append("render-encryption-failure-copy")
        base.update(message_says_not_sent=says, retry_file="file-original-reference")
    elif case == "retry-visibility-retryable":
        retry_visible = mutation != "drop-retry-file"
        choose_other = True
        events.append("render-retryable-error-actions")
        base.update(retry_file="file-original-reference" if retry_visible else "", retry_visible=retry_visible, choose_other_visible=choose_other)
    elif case == "oversized":
        started = mutation == "oversized-starts-encryption"
        retry_visible = mutation == "retry-shown-without-file"
        events.append("validate-size-before-encryption" if not started else "mutation-oversized-encryption-started")
        base.update(
            encryption_started=started, retry_file="", retry_visible=retry_visible,
            choose_other_visible=True, ready_count=0,
        )
    elif case == "cancel-encryption":
        ready = 1 if mutation == "cancel-completion-still-ready" else 0
        events.append("cancel-aborts-controller-and-advances-generation")
        base.update(ready_count=ready, generation_invalidated=True, input_reset=True)
    elif case == "stale-generation":
        ready = 1 if mutation == "stale-completion-ready" else 0
        events.append("stale-generation-completion-checked")
        base.update(ready_count=ready, generation_invalidated=True)
    elif case == "success-small":
        plaintext = mutation == "envelope-contains-plaintext"
        events.append("local-encryption-produces-envelope-and-key")
        base.update(
            ready_count=1, envelope_ciphertext=True, envelope_has_plaintext=plaintext,
            key_present=True, input_reset=True,
        )
    elif case == "success-chunked":
        ordered = mutation != "ready-before-chunk-registration"
        events.append("register-outbound-chunks-before-ready" if ordered else "mutation-ready-before-chunk-registration")
        base.update(ready_count=1, chunk_registration_before_ready=ordered, envelope_ciphertext=True, key_present=True)
    elif case == "input-reset":
        reset = mutation != "input-not-reset"
        events.append("finally-reset-file-input" if reset else "mutation-file-input-value-retained")
        base.update(input_reset=reset, encryption_started=True)
    elif case == "roomshell-measure-cleanup":
        clearance = 180 if mutation == "missing-clearance-gap" else 188
        disconnected = mutation != "cleanup-leaves-observer"
        removed = mutation != "cleanup-leaves-observer"
        events.append("measure-floating-dock-and-cleanup-observer")
        base.update(clearance_px=clearance, observer_disconnected=disconnected, resize_listener_removed=removed)
    elif case == "roomshell-drawer":
        prevent_scroll = mutation != "drawer-focus-scrolls-or-no-close"
        close_called = mutation != "drawer-focus-scrolls-or-no-close"
        events.append("open-drawer-focus-close-control-and-cancel")
        base.update(
            drawer_modal_open=True, drawer_focus_prevent_scroll=prevent_scroll,
            drawer_cancel_prevented=True, drawer_close_called=close_called,
        )
    else:
        return _menu(case, mutation)
    base["events"] = tuple(events)
    return base


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    yield "evaluate the attachment, menu scroll, or room shell boundary", replace(state, **_simulate(state.case, mutation))


def fmt(s: S) -> str:
    return f"dock[{s.case}, ready={s.ready_count}, scroll={s.menu_scroll_initial}->{s.menu_scroll_final}, doc={s.document_scroll_delta}]"


def hidden_file_input_is_not_tab_focusable(s: S) -> bool:
    return not s.terminal or s.case != "input-render" or (s.input_tab_index == -1 and s.input_aria_hidden)


def visible_trigger_discloses_budget_and_opens_picker(s: S) -> bool:
    return not s.terminal or s.case != "trigger-render-click" or (
        not s.trigger_disabled and "单个文件最大 10 MB" in s.trigger_aria and "端到端加密" in s.trigger_aria and s.picker_opened
    )


def encryption_failure_retains_the_original_file_reference(s: S) -> bool:
    return not s.terminal or s.case != "failure-crypto" or s.retry_file == "file-original-reference"


def retry_uses_the_retained_file_reference(s: S) -> bool:
    return not s.terminal or s.case != "retry-success" or (
        s.retry_file == "file-original-reference" and s.retried_file == s.retry_file and s.ready_count == 1
    )


def failure_copy_says_the_original_file_was_not_sent(s: S) -> bool:
    return not s.terminal or s.case != "failure-copy" or s.message_says_not_sent


def retry_action_is_visible_only_with_a_retry_file(s: S) -> bool:
    if not s.terminal:
        return True
    if s.case == "retry-visibility-retryable":
        return s.retry_visible and s.choose_other_visible
    if s.case == "oversized":
        return not s.retry_visible and s.choose_other_visible
    return True


def oversized_file_never_starts_encryption_or_becomes_retryable(s: S) -> bool:
    return not s.terminal or s.case != "oversized" or (
        not s.encryption_started and not s.retry_file and s.ready_count == 0
    )


def cancellation_invalidates_completion_without_ready_attachment(s: S) -> bool:
    return not s.terminal or s.case != "cancel-encryption" or (
        s.generation_invalidated and s.ready_count == 0
    )


def stale_generation_completion_cannot_publish_attachment(s: S) -> bool:
    return not s.terminal or s.case != "stale-generation" or s.ready_count == 0


def successful_attachment_is_ciphertext_plus_key_without_plaintext(s: S) -> bool:
    return not s.terminal or s.case != "success-small" or (
        s.ready_count == 1 and s.envelope_ciphertext and s.key_present and not s.envelope_has_plaintext
    )


def chunked_attachment_registers_before_ready(s: S) -> bool:
    return not s.terminal or s.case != "success-chunked" or s.chunk_registration_before_ready


def file_input_resets_after_each_attempt(s: S) -> bool:
    return not s.terminal or s.case != "input-reset" or s.input_reset


def downward_overflow_scrolls_nearest_listbox_exactly(s: S) -> bool:
    return not s.terminal or s.case != "menu-below" or (s.menu_scroll_initial == 100 and s.menu_scroll_final == 140)


def upward_overflow_scrolls_nested_listbox_exactly(s: S) -> bool:
    return not s.terminal or s.case != "menu-above-nested" or (s.menu_scroll_initial == 100 and s.menu_scroll_final == 70)


def visible_or_detached_option_never_scrolls(s: S) -> bool:
    if not s.terminal or s.case not in {"menu-visible", "menu-no-listbox"}:
        return True
    return s.menu_scroll_final == s.menu_scroll_initial and not s.scroll_error


def menu_scrolling_never_moves_the_outer_document(s: S) -> bool:
    return not s.terminal or not s.case.startswith("menu-") or s.document_scroll_delta == 0


def floating_dock_clearance_is_measured_height_plus_gap(s: S) -> bool:
    return not s.terminal or s.case != "roomshell-measure-cleanup" or s.clearance_px == 188


def drawer_focus_and_cancel_are_accessible_without_scroll(s: S) -> bool:
    return not s.terminal or s.case != "roomshell-drawer" or (
        s.drawer_modal_open and s.drawer_focus_prevent_scroll and s.drawer_cancel_prevented and s.drawer_close_called
    )


SPECS = (
    ("the hidden file input is not Tab-focusable", hidden_file_input_is_not_tab_focusable),
    ("the visible trigger discloses the budget and opens the picker", visible_trigger_discloses_budget_and_opens_picker),
    ("encryption failure retains the original file reference", encryption_failure_retains_the_original_file_reference),
    ("retry uses the retained file reference", retry_uses_the_retained_file_reference),
    ("failure copy says the original file was not sent", failure_copy_says_the_original_file_was_not_sent),
    ("the retry action is visible only with a retry file", retry_action_is_visible_only_with_a_retry_file),
    ("an oversized file never starts encryption or becomes retryable", oversized_file_never_starts_encryption_or_becomes_retryable),
    ("cancellation invalidates completion without a ready attachment", cancellation_invalidates_completion_without_ready_attachment),
    ("a stale generation completion cannot publish an attachment", stale_generation_completion_cannot_publish_attachment),
    ("a successful attachment is ciphertext plus key without plaintext", successful_attachment_is_ciphertext_plus_key_without_plaintext),
    ("a chunked attachment registers before ready", chunked_attachment_registers_before_ready),
    ("the file input resets after each attempt", file_input_resets_after_each_attempt),
    ("downward overflow scrolls the nearest listbox exactly", downward_overflow_scrolls_nearest_listbox_exactly),
    ("upward overflow scrolls the nested listbox exactly", upward_overflow_scrolls_nested_listbox_exactly),
    ("a visible or detached option never scrolls", visible_or_detached_option_never_scrolls),
    ("menu scrolling never moves the outer document", menu_scrolling_never_moves_the_outer_document),
    ("floating dock clearance is measured height plus gap", floating_dock_clearance_is_measured_height_plus_gap),
    ("drawer focus and cancel are accessible without scroll", drawer_focus_and_cancel_are_accessible_without_scroll),
)


def _check(name, pred, mutation="none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=name,
        initial=INITIAL,
        successors=lambda s: steps(s, mutation),
        holds=pred,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("input-tabbable", "mutation making the hidden file input tabbable breaks keyboard navigation", hidden_file_input_is_not_tab_focusable),
        ("trigger-missing-budget", "mutation hiding the attachment budget or picker path leaves users uninformed", visible_trigger_discloses_budget_and_opens_picker),
        ("drop-retry-file", "mutation dropping the failed file prevents in-place retry", encryption_failure_retains_the_original_file_reference),
        ("retry-uses-new-file", "mutation retrying a different file violates the user's chosen retry target", retry_uses_the_retained_file_reference),
        ("failure-copy-omits-not-sent", "mutation omitting the not-sent guarantee hides the safety state", failure_copy_says_the_original_file_was_not_sent),
        ("retry-shown-without-file", "mutation showing retry without a file offers an impossible action", retry_action_is_visible_only_with_a_retry_file),
        ("oversized-starts-encryption", "mutation encrypting an oversized file bypasses the declared budget", oversized_file_never_starts_encryption_or_becomes_retryable),
        ("cancel-completion-still-ready", "mutation publishing after cancel violates cancellation", cancellation_invalidates_completion_without_ready_attachment),
        ("stale-completion-ready", "mutation publishing a stale completion overwrites the newer attachment choice", stale_generation_completion_cannot_publish_attachment),
        ("envelope-contains-plaintext", "mutation placing plaintext in the envelope violates local encryption", successful_attachment_is_ciphertext_plus_key_without_plaintext),
        ("ready-before-chunk-registration", "mutation becoming ready before chunk registration loses resumable send state", chunked_attachment_registers_before_ready),
        ("input-not-reset", "mutation keeping the file input value blocks reselecting the same file", file_input_resets_after_each_attempt),
        ("scroll-outer-document", "mutation scrolling the outer document instead of the listbox moves the whole viewport", downward_overflow_scrolls_nearest_listbox_exactly),
        ("upward-wrong-delta", "mutation using the wrong upward delta misaligns the active option", upward_overflow_scrolls_nested_listbox_exactly),
        ("visible-scrolls-anyway", "mutation scrolling a visible option creates needless motion", visible_or_detached_option_never_scrolls),
        ("menu-scroll-touches-document", "mutation moving document scroll breaks composer viewport stability", menu_scrolling_never_moves_the_outer_document),
        ("missing-clearance-gap", "mutation omitting the dock clearance gap lets the composer cover messages", floating_dock_clearance_is_measured_height_plus_gap),
        ("drawer-focus-scrolls-or-no-close", "mutation scrolling focus or swallowing cancel breaks drawer accessibility", drawer_focus_and_cancel_are_accessible_without_scroll),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
