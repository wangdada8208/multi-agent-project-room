"""Model 64 — Wave 111C encrypted attachment dock, composer menu scroll, and room shell bounds.

Grounding: ``frontend/src/components/room/ComposerAttachmentDock.tsx`` keeps
attachment selection out of keyboard navigation, rejects oversize files before
reading or encryption, invalidates stale encryption generations, preserves
failed files for local retry without claiming plaintext was sent, and restores
trigger focus across cancel and error paths.  ``composerMenuScroll.ts`` scrolls
only the nearest listbox by exact overflow deltas; the command and mention
menus both use it.  ``RoomShell.tsx`` measures the floating dock into stream
clearance and keeps drawer focus/cancellation behavior inside the room shell.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary

MODEL = "wave111c-encrypted-attachment-shell-keyboard-boundary"
CASES = (
    "hidden-input-keyboard-excluded",
    "trigger-discloses-e2ee-budget",
    "disabled-choice-noop",
    "oversize-before-read",
    "oversize-aborts-inflight-no-retry",
    "stale-arraybuffer-no-ready",
    "aborted-arraybuffer-no-error",
    "stale-progress-ignored",
    "active-progress-preserves-encrypting",
    "inline-threshold-exact-no-chunks",
    "threshold-plus-one-chunked",
    "chunk-registered-before-ready",
    "ready-payload-no-plaintext",
    "xmtp-abort-no-error",
    "chunked-abort-no-error",
    "failure-retry-file-original-not-sent",
    "unknown-failure-generic-safe",
    "retry-uses-same-file",
    "cancel-generation-abort-input-focus",
    "sending-cancel-uses-prepared-id",
    "menu-below-scroll-delta",
    "menu-above-scroll-delta",
    "menu-visible-noop",
    "menu-without-listbox-noop",
    "command-menu-uses-local-scroll",
    "mention-menu-uses-local-scroll",
    "dock-clearance-ceiling-plus-eight",
    "zero-height-clearance-unwritten",
    "resize-observer-cleanup",
    "drawer-focus-and-cancel-close",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    aria_hidden: bool = False
    tab_index: int = 99
    trigger_discloses: bool = False
    choose_ignored: bool = False
    encryption_started: bool = False
    array_buffer_read: bool = False
    abort_called: bool = False
    retry_file: bool = False
    ready_calls: int = 0
    progress_applied: bool = False
    state_after: str = ""
    chunk_count: int = -1
    register_before_ready: bool = False
    plaintext_exposed: bool = False
    error_message: str = ""
    same_file: bool = False
    focus_restored: bool = False
    input_reset: bool = False
    cancel_calls: int = 0
    uses_prepared_id: bool = False
    scroll_top: int = 0
    uses_utility: bool = False
    clearance: str = ""
    observer_disconnected: bool = False
    resize_listener_removed: bool = False
    drawer_focused: bool = False
    cancel_prevented: bool = False
    close_called: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "hidden-input-keyboard-excluded":
        bad = mutation == "hidden-input-keyboard-focusable"
        events.append("hidden-file-input-is-aria-hidden-and-untabbable" if not bad else "mutation-hidden-input-tabbable")
        base.update(aria_hidden=not bad, tab_index=0 if bad else -1)
    elif case == "trigger-discloses-e2ee-budget":
        bad = mutation == "trigger-omits-budget-disclosure"
        events.append("trigger-discloses-10mb-end-to-end-budget" if not bad else "mutation-budget-undisclosed")
        base.update(trigger_discloses=not bad)
    elif case == "disabled-choice-noop":
        bad = mutation == "disabled-choice-encrypts"
        events.append("disabled-attachment-choice-is-exact-noop" if not bad else "mutation-disabled-choice-encrypts")
        base.update(choose_ignored=not bad, encryption_started=bad, array_buffer_read=bad)
    elif case == "oversize-before-read":
        bad = mutation == "oversize-reads-before-reject"
        events.append("oversize-file-rejected-before-read-or-encryption" if not bad else "mutation-oversize-read-first")
        base.update(array_buffer_read=bad, encryption_started=bad)
    elif case == "oversize-aborts-inflight-no-retry":
        bad = mutation == "oversize-keeps-inflight-or-retry"
        events.append("oversize-choice-aborts-inflight-and-has-no-retry-file" if not bad else "mutation-oversize-keeps-inflight")
        base.update(abort_called=not bad, retry_file=bad)
    elif case == "stale-arraybuffer-no-ready":
        bad = mutation == "stale-arraybuffer-ready"
        events.append("stale-arraybuffer-completion-never-readies" if not bad else "mutation-stale-arraybuffer-ready")
        base.update(ready_calls=1 if bad else 0, error_message="")
    elif case == "aborted-arraybuffer-no-error":
        bad = mutation == "aborted-arraybuffer-shows-error"
        events.append("aborted-arraybuffer-completion-is-quiet" if not bad else "mutation-abort-shows-error")
        base.update(ready_calls=0, error_message="附件加密失败" if bad else "")
    elif case == "stale-progress-ignored":
        bad = mutation == "stale-progress-applied"
        events.append("stale-progress-callback-is-ignored" if not bad else "mutation-stale-progress-applied")
        base.update(progress_applied=bad)
    elif case == "active-progress-preserves-encrypting":
        bad = mutation == "active-progress-leaves-encrypting-state"
        events.append("active-progress-updates-inside-encrypting-state" if not bad else "mutation-progress-breaks-state")
        base.update(progress_applied=not bad, state_after="idle" if bad else "encrypting")
    elif case == "inline-threshold-exact-no-chunks":
        bad = mutation == "inline-threshold-exact-chunks"
        events.append("exact-inline-threshold-does-not-chunk" if not bad else "mutation-exact-threshold-chunks")
        base.update(chunk_count=2 if bad else -1, ready_calls=1)
    elif case == "threshold-plus-one-chunked":
        bad = mutation == "threshold-plus-one-inline"
        events.append("one-byte-over-inline-threshold-chunks" if not bad else "mutation-plus-one-inline")
        base.update(chunk_count=-1 if bad else 2, ready_calls=1)
    elif case == "chunk-registered-before-ready":
        bad = mutation == "chunk-ready-before-register"
        events.append("outbound-chunks-register-before-ready-callback" if not bad else "mutation-ready-before-register")
        base.update(register_before_ready=not bad, ready_calls=1, chunk_count=2)
    elif case == "ready-payload-no-plaintext":
        bad = mutation == "ready-payload-exposes-plaintext"
        events.append("ready-payload-carries-ciphertext-and-key-without-plaintext" if not bad else "mutation-ready-payload-plaintext")
        base.update(ready_calls=1, plaintext_exposed=bad)
    elif case == "xmtp-abort-no-error":
        bad = mutation == "xmtp-abort-shows-error"
        events.append("xmtp-abort-is-not-a-user-error" if not bad else "mutation-xmtp-abort-error")
        base.update(ready_calls=0, error_message="附件加密失败" if bad else "")
    elif case == "chunked-abort-no-error":
        bad = mutation == "chunked-abort-shows-error"
        events.append("chunked-abort-is-not-a-user-error" if not bad else "mutation-chunked-abort-error")
        base.update(ready_calls=0, error_message="附件加密失败" if bad else "")
    elif case == "failure-retry-file-original-not-sent":
        bad = mutation == "failure-drops-retry-or-claims-sent"
        normal = "temporary crypto failure 原文件没有发出。"
        events.append("failure-keeps-file-and-says-original-not-sent" if not bad else "mutation-failure-drops-retry")
        base.update(retry_file=not bad, error_message="temporary crypto failure" if bad else normal, ready_calls=0)
    elif case == "unknown-failure-generic-safe":
        bad = mutation == "unknown-failure-leaks-error-detail"
        normal = "附件加密失败，原文件没有发出。请再试一次。"
        events.append("unknown-failure-uses-generic-safe-copy" if not bad else "mutation-unknown-failure-leaks")
        base.update(retry_file=True, error_message="secret parser detail" if bad else normal, ready_calls=0)
    elif case == "retry-uses-same-file":
        bad = mutation == "retry-uses-different-file"
        events.append("retry-reencrypts-the-same-failed-file" if not bad else "mutation-retry-different-file")
        base.update(encryption_started=True, same_file=not bad)
    elif case == "cancel-generation-abort-input-focus":
        bad = mutation == "cancel-misses-abort-reset-or-focus"
        events.append("cancel-aborts-generation-resets-input-and-restores-focus" if not bad else "mutation-cancel-incomplete")
        base.update(abort_called=not bad, input_reset=not bad, focus_restored=not bad, state_after="idle")
    elif case == "sending-cancel-uses-prepared-id":
        bad = mutation == "sending-cancel-loses-prepared-id"
        events.append("sending-cancel-targets-the-prepared-attachment-id" if not bad else "mutation-cancel-loses-id")
        base.update(cancel_calls=1, uses_prepared_id=not bad)
    elif case == "menu-below-scroll-delta":
        bad = mutation == "menu-below-scroll-wrong-delta"
        events.append("below-visible-option-scrolls-nearest-listbox-by-exact-delta" if not bad else "mutation-below-scroll-wrong")
        base.update(scroll_top=100 if bad else 140)
    elif case == "menu-above-scroll-delta":
        bad = mutation == "menu-above-scroll-wrong-delta"
        events.append("above-visible-option-scrolls-nearest-listbox-by-exact-delta" if not bad else "mutation-above-scroll-wrong")
        base.update(scroll_top=120 if bad else 70)
    elif case == "menu-visible-noop":
        bad = mutation == "menu-visible-scrolls"
        events.append("visible-option-does-not-scroll" if not bad else "mutation-visible-scrolls")
        base.update(scroll_top=140 if bad else 100)
    elif case == "menu-without-listbox-noop":
        bad = mutation == "menu-without-listbox-scrolls-document"
        events.append("option-without-listbox-is-a-noop" if not bad else "mutation-document-scrolls")
        base.update(scroll_top=40 if bad else 100)
    elif case == "command-menu-uses-local-scroll":
        bad = mutation == "command-menu-uses-document-scroll"
        events.append("command-menu-uses-nearest-listbox-scroll-utility" if not bad else "mutation-command-document-scroll")
        base.update(uses_utility=not bad)
    elif case == "mention-menu-uses-local-scroll":
        bad = mutation == "mention-menu-uses-document-scroll"
        events.append("mention-menu-uses-nearest-listbox-scroll-utility" if not bad else "mutation-mention-document-scroll")
        base.update(uses_utility=not bad)
    elif case == "dock-clearance-ceiling-plus-eight":
        bad = mutation == "dock-clearance-wrong-or-missing"
        events.append("dock-clearance-is-ceiling-height-plus-eight" if not bad else "mutation-clearance-wrong")
        base.update(clearance="180px" if bad else "188px")
    elif case == "zero-height-clearance-unwritten":
        bad = mutation == "zero-height-clearance-written"
        events.append("zero-height-dock-does-not-write-clearance" if not bad else "mutation-zero-clearance-written")
        base.update(clearance="8px" if bad else "")
    elif case == "resize-observer-cleanup":
        bad = mutation == "resize-observer-cleanup-missing"
        events.append("resize-observer-and-window-listener-are-cleaned-up" if not bad else "mutation-resize-cleanup-missing")
        base.update(observer_disconnected=not bad, resize_listener_removed=not bad)
    elif case == "drawer-focus-and-cancel-close":
        bad = mutation == "drawer-focus-cancel-broken"
        events.append("drawer-focuses-close-control-and-cancel-routes-to-close" if not bad else "mutation-drawer-focus-cancel-broken")
        base.update(drawer_focused=not bad, cancel_prevented=not bad, close_called=not bad)
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"frontend64[{s.case}, ready={s.ready_calls}, state={s.state_after or '-'}, scroll={s.scroll_top}, clearance={s.clearance or '-'}]"


def hidden_file_input_is_not_keyboard_focusable(s: S) -> bool:
    return not s.terminal or s.case != "hidden-input-keyboard-excluded" or (s.aria_hidden and s.tab_index == -1)


def trigger_discloses_the_end_to_end_attachment_budget(s: S) -> bool:
    return not s.terminal or s.case != "trigger-discloses-e2ee-budget" or s.trigger_discloses


def disabled_attachment_choice_is_an_exact_noop(s: S) -> bool:
    return not s.terminal or s.case != "disabled-choice-noop" or (s.choose_ignored and not s.encryption_started and not s.array_buffer_read)


def oversize_files_are_rejected_before_read_or_encryption(s: S) -> bool:
    return not s.terminal or s.case != "oversize-before-read" or (not s.array_buffer_read and not s.encryption_started)


def oversize_choice_aborts_inflight_encryption_and_has_no_retry_file(s: S) -> bool:
    return not s.terminal or s.case != "oversize-aborts-inflight-no-retry" or (s.abort_called and not s.retry_file)


def stale_arraybuffer_completion_never_readies_an_attachment(s: S) -> bool:
    return not s.terminal or s.case != "stale-arraybuffer-no-ready" or (s.ready_calls == 0 and not s.error_message)


def aborted_arraybuffer_completion_is_quiet(s: S) -> bool:
    return not s.terminal or s.case != "aborted-arraybuffer-no-error" or (s.ready_calls == 0 and not s.error_message)


def stale_progress_callbacks_are_ignored(s: S) -> bool:
    return not s.terminal or s.case != "stale-progress-ignored" or not s.progress_applied


def active_progress_updates_inside_the_encrypting_state(s: S) -> bool:
    return not s.terminal or s.case != "active-progress-preserves-encrypting" or (s.progress_applied and s.state_after == "encrypting")


def exact_inline_threshold_does_not_chunk(s: S) -> bool:
    return not s.terminal or s.case != "inline-threshold-exact-no-chunks" or (s.chunk_count == -1 and s.ready_calls == 1)


def one_byte_over_the_inline_threshold_chunks(s: S) -> bool:
    return not s.terminal or s.case != "threshold-plus-one-chunked" or (s.chunk_count == 2 and s.ready_calls == 1)


def outbound_chunks_register_before_the_ready_callback(s: S) -> bool:
    return not s.terminal or s.case != "chunk-registered-before-ready" or (s.register_before_ready and s.ready_calls == 1)


def ready_payload_carries_ciphertext_without_plaintext(s: S) -> bool:
    return not s.terminal or s.case != "ready-payload-no-plaintext" or (s.ready_calls == 1 and not s.plaintext_exposed)


def xmtp_abort_is_not_a_user_error(s: S) -> bool:
    return not s.terminal or s.case != "xmtp-abort-no-error" or (s.ready_calls == 0 and not s.error_message)


def chunked_abort_is_not_a_user_error(s: S) -> bool:
    return not s.terminal or s.case != "chunked-abort-no-error" or (s.ready_calls == 0 and not s.error_message)


def encryption_failure_keeps_the_file_and_says_the_original_was_not_sent(s: S) -> bool:
    return not s.terminal or s.case != "failure-retry-file-original-not-sent" or (
        s.retry_file and "原文件没有发出" in s.error_message and s.ready_calls == 0
    )


def unknown_encryption_failure_uses_generic_safe_copy(s: S) -> bool:
    expected = "附件加密失败，原文件没有发出。请再试一次。"
    return not s.terminal or s.case != "unknown-failure-generic-safe" or (s.error_message == expected and s.retry_file)


def encryption_retry_reuses_the_same_failed_file(s: S) -> bool:
    return not s.terminal or s.case != "retry-uses-same-file" or (s.encryption_started and s.same_file)


def cancel_aborts_generation_resets_input_and_restores_focus(s: S) -> bool:
    return not s.terminal or s.case != "cancel-generation-abort-input-focus" or (
        s.abort_called and s.input_reset and s.focus_restored and s.state_after == "idle"
    )


def sending_cancel_targets_the_prepared_attachment_id(s: S) -> bool:
    return not s.terminal or s.case != "sending-cancel-uses-prepared-id" or (s.cancel_calls == 1 and s.uses_prepared_id)


def below_visible_option_scrolls_the_nearest_listbox_by_exact_delta(s: S) -> bool:
    return not s.terminal or s.case != "menu-below-scroll-delta" or s.scroll_top == 140


def above_visible_option_scrolls_the_nearest_listbox_by_exact_delta(s: S) -> bool:
    return not s.terminal or s.case != "menu-above-scroll-delta" or s.scroll_top == 70


def visible_option_does_not_scroll(s: S) -> bool:
    return not s.terminal or s.case != "menu-visible-noop" or s.scroll_top == 100


def an_option_without_a_listbox_is_a_noop(s: S) -> bool:
    return not s.terminal or s.case != "menu-without-listbox-noop" or s.scroll_top == 100


def command_menu_uses_the_nearest_listbox_scroll_utility(s: S) -> bool:
    return not s.terminal or s.case != "command-menu-uses-local-scroll" or s.uses_utility


def mention_menu_uses_the_nearest_listbox_scroll_utility(s: S) -> bool:
    return not s.terminal or s.case != "mention-menu-uses-local-scroll" or s.uses_utility


def dock_clearance_is_ceiling_height_plus_eight(s: S) -> bool:
    return not s.terminal or s.case != "dock-clearance-ceiling-plus-eight" or s.clearance == "188px"


def zero_height_dock_does_not_write_clearance(s: S) -> bool:
    return not s.terminal or s.case != "zero-height-clearance-unwritten" or s.clearance == ""


def resize_observer_and_window_listener_are_cleaned_up(s: S) -> bool:
    return not s.terminal or s.case != "resize-observer-cleanup" or (s.observer_disconnected and s.resize_listener_removed)


def drawer_focuses_close_control_and_cancel_routes_to_close(s: S) -> bool:
    return not s.terminal or s.case != "drawer-focus-and-cancel-close" or (s.drawer_focused and s.cancel_prevented and s.close_called)


SPECS = (
    ("the hidden file input is not keyboard focusable", hidden_file_input_is_not_keyboard_focusable),
    ("the trigger discloses the end-to-end attachment budget", trigger_discloses_the_end_to_end_attachment_budget),
    ("a disabled attachment choice is an exact noop", disabled_attachment_choice_is_an_exact_noop),
    ("oversize files are rejected before read or encryption", oversize_files_are_rejected_before_read_or_encryption),
    ("an oversize choice aborts in-flight encryption and has no retry file", oversize_choice_aborts_inflight_encryption_and_has_no_retry_file),
    ("a stale arrayBuffer completion never readies an attachment", stale_arraybuffer_completion_never_readies_an_attachment),
    ("an aborted arrayBuffer completion is quiet", aborted_arraybuffer_completion_is_quiet),
    ("stale progress callbacks are ignored", stale_progress_callbacks_are_ignored),
    ("active progress updates inside the encrypting state", active_progress_updates_inside_the_encrypting_state),
    ("the exact inline threshold does not chunk", exact_inline_threshold_does_not_chunk),
    ("one byte over the inline threshold chunks", one_byte_over_the_inline_threshold_chunks),
    ("outbound chunks register before the ready callback", outbound_chunks_register_before_the_ready_callback),
    ("the ready payload carries ciphertext without plaintext", ready_payload_carries_ciphertext_without_plaintext),
    ("XMTP abort is not a user error", xmtp_abort_is_not_a_user_error),
    ("chunked abort is not a user error", chunked_abort_is_not_a_user_error),
    ("encryption failure keeps the file and says the original was not sent", encryption_failure_keeps_the_file_and_says_the_original_was_not_sent),
    ("unknown encryption failure uses generic safe copy", unknown_encryption_failure_uses_generic_safe_copy),
    ("encryption retry reuses the same failed file", encryption_retry_reuses_the_same_failed_file),
    ("cancel aborts generation resets input and restores focus", cancel_aborts_generation_resets_input_and_restores_focus),
    ("sending cancel targets the prepared attachment id", sending_cancel_targets_the_prepared_attachment_id),
    ("a below-visible option scrolls the nearest listbox by exact delta", below_visible_option_scrolls_the_nearest_listbox_by_exact_delta),
    ("an above-visible option scrolls the nearest listbox by exact delta", above_visible_option_scrolls_the_nearest_listbox_by_exact_delta),
    ("a visible option does not scroll", visible_option_does_not_scroll),
    ("an option without a listbox is a noop", an_option_without_a_listbox_is_a_noop),
    ("the command menu uses the nearest-listbox scroll utility", command_menu_uses_the_nearest_listbox_scroll_utility),
    ("the mention menu uses the nearest-listbox scroll utility", mention_menu_uses_the_nearest_listbox_scroll_utility),
    ("dock clearance is ceiling height plus eight", dock_clearance_is_ceiling_height_plus_eight),
    ("a zero-height dock does not write clearance", zero_height_dock_does_not_write_clearance),
    ("the resize observer and window listener are cleaned up", resize_observer_and_window_listener_are_cleaned_up),
    ("the drawer focuses close control and cancel routes to close", drawer_focuses_close_control_and_cancel_routes_to_close),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("hidden-input-keyboard-focusable", "mutation making the hidden file input tabbable breaks keyboard navigation", hidden_file_input_is_not_keyboard_focusable),
        ("trigger-omits-budget-disclosure", "mutation omitting the budget disclosure hides the end-to-end attachment limit", trigger_discloses_the_end_to_end_attachment_budget),
        ("disabled-choice-encrypts", "mutation encrypting while disabled violates the composer disabled boundary", disabled_attachment_choice_is_an_exact_noop),
        ("oversize-reads-before-reject", "mutation reading oversize files before rejection consumes memory for a file that must never send", oversize_files_are_rejected_before_read_or_encryption),
        ("oversize-keeps-inflight-or-retry", "mutation keeping in-flight encryption or retry state after oversize selection conflates files", oversize_choice_aborts_inflight_encryption_and_has_no_retry_file),
        ("stale-arraybuffer-ready", "mutation readying a stale arrayBuffer can attach the wrong file after cancellation or replacement", stale_arraybuffer_completion_never_readies_an_attachment),
        ("aborted-arraybuffer-shows-error", "mutation surfacing an intentional abort as an error misleads the user", aborted_arraybuffer_completion_is_quiet),
        ("stale-progress-applied", "mutation applying stale progress corrupts the live encryption card", stale_progress_callbacks_are_ignored),
        ("active-progress-leaves-encrypting-state", "mutation leaving encrypting state during progress loses the cancelable operation", active_progress_updates_inside_the_encrypting_state),
        ("inline-threshold-exact-chunks", "mutation chunking at the exact inline threshold changes the transfer boundary unnecessarily", exact_inline_threshold_does_not_chunk),
        ("threshold-plus-one-inline", "mutation sending one byte over the threshold inline violates the chunking boundary", one_byte_over_the_inline_threshold_chunks),
        ("chunk-ready-before-register", "mutation calling ready before chunk registration can send uncancellable untracked ciphertext", outbound_chunks_register_before_the_ready_callback),
        ("ready-payload-exposes-plaintext", "mutation exposing plaintext in the ready payload breaks end-to-end attachment confidentiality", ready_payload_carries_ciphertext_without_plaintext),
        ("xmtp-abort-shows-error", "mutation treating an XMTP abort as failure creates a false error state", xmtp_abort_is_not_a_user_error),
        ("chunked-abort-shows-error", "mutation treating a chunked abort as failure creates a false error state", chunked_abort_is_not_a_user_error),
        ("failure-drops-retry-or-claims-sent", "mutation dropping retry state or omitting not-sent copy loses user data or misrepresents plaintext transmission", encryption_failure_keeps_the_file_and_says_the_original_was_not_sent),
        ("unknown-failure-leaks-error-detail", "mutation surfacing unknown error details can leak local file or crypto internals", unknown_encryption_failure_uses_generic_safe_copy),
        ("retry-uses-different-file", "mutation retrying a different file can encrypt and send content the user did not choose", encryption_retry_reuses_the_same_failed_file),
        ("cancel-misses-abort-reset-or-focus", "mutation incomplete cancellation can resurrect stale encryption or trap focus", cancel_aborts_generation_resets_input_and_restores_focus),
        ("sending-cancel-loses-prepared-id", "mutation losing the prepared id makes chunked send cancellation miss its target", sending_cancel_targets_the_prepared_attachment_id),
        ("menu-below-scroll-wrong-delta", "mutation using the wrong downward delta hides the active composer option", below_visible_option_scrolls_the_nearest_listbox_by_exact_delta),
        ("menu-above-scroll-wrong-delta", "mutation using the wrong upward delta hides the active composer option", above_visible_option_scrolls_the_nearest_listbox_by_exact_delta),
        ("menu-visible-scrolls", "mutation scrolling a visible option causes needless composer jump", visible_option_does_not_scroll),
        ("menu-without-listbox-scrolls-document", "mutation scrolling the document without a listbox moves the whole room unexpectedly", an_option_without_a_listbox_is_a_noop),
        ("command-menu-uses-document-scroll", "mutation using document scrolling in the command menu moves the room instead of the option list", command_menu_uses_the_nearest_listbox_scroll_utility),
        ("mention-menu-uses-document-scroll", "mutation using document scrolling in the mention menu moves the room instead of the option list", mention_menu_uses_the_nearest_listbox_scroll_utility),
        ("dock-clearance-wrong-or-missing", "mutation wrong clearance lets the floating dock cover the message stream", dock_clearance_is_ceiling_height_plus_eight),
        ("zero-height-clearance-written", "mutation writing clearance for a zero-height dock creates phantom stream spacing", zero_height_dock_does_not_write_clearance),
        ("resize-observer-cleanup-missing", "mutation missing observer cleanup leaks room-specific listeners across navigation", resize_observer_and_window_listener_are_cleaned_up),
        ("drawer-focus-cancel-broken", "mutation breaking drawer focus or cancel handling traps keyboard users in the checklist", drawer_focuses_close_control_and_cancel_routes_to_close),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the Wave 111C encrypted attachment shell and keyboard boundary",
    )
