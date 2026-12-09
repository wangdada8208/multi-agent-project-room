"""Model 63 — Wave 111C composer keyboard, draft recovery, and encrypted-send bounds.

Grounding: ``frontend/src/components/room/Composer.tsx`` keeps Enter submission
out of IME composition, adapts textarea height with a hard 160px cap, resets
per-room composer state without letting stale sends finish in the new room,
preserves drafts across offline/recovery transitions, flushes encrypted drafts
on pagehide/beforeunload/session invalidation, merges waiting drafts without
duplicates, blocks attachments before encryption is ready, and keeps menu and
recipient keyboard interactions local.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary

MODEL = "wave111c-composer-recovery-autoresize-focus-boundary"
CASES = (
    "enter-submit",
    "shift-enter-newline",
    "ime-composing-enter",
    "keycode-229",
    "whitespace-skip",
    "false-send-failed",
    "throw-send-failed",
    "autoresize-under-cap",
    "autoresize-over-cap",
    "room-switch-reset",
    "finish-send-stale-room",
    "offline-transition",
    "online-return-with-draft",
    "online-return-empty",
    "close-recovery-saves",
    "draft-save-failure",
    "pagehide-beforeunload-flush",
    "session-invalidation-close",
    "waiting-draft-merge",
    "unencrypted-attachment-blocked",
    "backspace-recipient-pill",
    "menu-arrow-wraps",
    "escape-dismisses-menu",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    submit_calls: int = 0
    send_calls: int = 0
    failed: bool = False
    skipped: bool = False
    height_px: int = 0
    overflow: str = ""
    input_text: str = ""
    draft_text: str = ""
    recipients: int = 0
    intent: str = "chat"
    attachment_present: bool = False
    errors_cleared: bool = False
    recovery: str = "none"
    sending: bool = False
    offline_since_recorded: bool = False
    save_attempted: bool = False
    draft_saved_text: str = ""
    draft_save_failed: bool = False
    flush_count: int = 0
    close_count: int = 0
    merged_text: str = ""
    attachment_send_error: str = ""
    serialization_attempted: bool = False
    active_index: int = 0
    menu_open: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "enter-submit":
        bad = mutation == "enter-does-not-submit"
        events.append("plain-enter-submits" if not bad else "mutation-plain-enter-ignored")
        base.update(submit_calls=0 if bad else 1)
    elif case == "shift-enter-newline":
        bad = mutation == "shift-enter-submits"
        events.append("shift-enter-remains-a-newline" if not bad else "mutation-shift-enter-submits")
        base.update(submit_calls=1 if bad else 0)
    elif case == "ime-composing-enter":
        bad = mutation == "ime-enter-submits"
        events.append("ime-composition-enter-never-submits" if not bad else "mutation-ime-enter-submits")
        base.update(submit_calls=1 if bad else 0)
    elif case == "keycode-229":
        bad = mutation == "keycode229-submits"
        events.append("keycode-229-composition-never-submits" if not bad else "mutation-keycode229-submits")
        base.update(submit_calls=1 if bad else 0)
    elif case == "whitespace-skip":
        bad = mutation == "whitespace-send-calls"
        events.append("whitespace-only-submit-is-skipped" if not bad else "mutation-whitespace-sent")
        base.update(send_calls=1 if bad else 0, skipped=not bad)
    elif case == "false-send-failed":
        bad = mutation == "false-send-success"
        events.append("false-send-result-is-failed-recovery" if not bad else "mutation-false-result-treated-as-sent")
        base.update(send_calls=1, failed=not bad)
    elif case == "throw-send-failed":
        bad = mutation == "throw-send-success"
        events.append("thrown-send-result-is-failed-recovery" if not bad else "mutation-throw-treated-as-sent")
        base.update(send_calls=1, failed=not bad)
    elif case == "autoresize-under-cap":
        bad = mutation == "under-cap-overflow-auto"
        events.append("under-cap-height-exact-and-overflow-hidden" if not bad else "mutation-under-cap-scrolls")
        base.update(height_px=96, overflow="auto" if bad else "hidden")
    elif case == "autoresize-over-cap":
        bad = mutation == "over-cap-uncapped"
        events.append("over-cap-height-clamped-to-160-with-internal-scroll" if not bad else "mutation-uncapped-height")
        base.update(height_px=220 if bad else 160, overflow="auto")
    elif case == "room-switch-reset":
        bad = mutation == "room-switch-keeps-state"
        events.append("room-switch-resets-composer-domain-state" if not bad else "mutation-room-switch-keeps-old-state")
        base.update(
            input_text="旧房间草稿" if bad else "",
            draft_text="旧房间草稿" if bad else "",
            recipients=1 if bad else 0,
            intent="handoff" if bad else "chat",
            attachment_present=bad,
            errors_cleared=not bad,
            recovery="send-failed" if bad else "none",
        )
    elif case == "finish-send-stale-room":
        bad = mutation == "stale-finish-clears-active"
        events.append("stale-send-finish-is-inert-in-active-room" if not bad else "mutation-stale-finish-clears-active-send")
        base.update(sending=not bad, input_text="" if bad else "新房间草稿", draft_text="" if bad else "新房间草稿")
    elif case == "offline-transition":
        bad = mutation == "offline-transition-sends"
        events.append("offline-submit-records-recovery-without-send" if not bad else "mutation-offline-submit-sends")
        base.update(recovery="none" if bad else "offline", offline_since_recorded=not bad, send_calls=1 if bad else 0)
    elif case == "online-return-with-draft":
        bad = mutation == "online-return-clears-draft"
        events.append("online-return-keeps-draft-and-offers-resend" if not bad else "mutation-online-return-clears-draft")
        base.update(recovery="none" if bad else "online-returned", input_text="" if bad else "离线草稿", draft_text="" if bad else "离线草稿")
    elif case == "online-return-empty":
        bad = mutation == "online-return-empty-stale-banner"
        events.append("empty-online-return-clears-offline-banner" if not bad else "mutation-empty-online-return-shows-stale-banner")
        base.update(recovery="online-returned" if bad else "none")
    elif case == "close-recovery-saves":
        bad = mutation == "close-without-save"
        events.append("closing-recovery-saves-current-text-first" if not bad else "mutation-recovery-closed-without-save")
        base.update(save_attempted=not bad, draft_saved_text="当前输入" if not bad else "", recovery="none")
    elif case == "draft-save-failure":
        bad = mutation == "save-failure-drops-text"
        events.append("draft-save-failure-is-surfaced-and-text-kept" if not bad else "mutation-save-failure-drops-text")
        base.update(draft_save_failed=True, input_text="" if bad else "未保存草稿", draft_text="" if bad else "未保存草稿")
    elif case == "pagehide-beforeunload-flush":
        bad = mutation == "missing-beforeunload-flush"
        events.append("pagehide-and-beforeunload-each-flush-draft" if not bad else "mutation-beforeunload-flush-missing")
        base.update(flush_count=1 if bad else 2)
    elif case == "session-invalidation-close":
        bad = mutation == "invalidation-close-without-flush"
        events.append("session-invalidation-flushes-then-closes-draft" if not bad else "mutation-close-without-final-flush")
        base.update(flush_count=0 if bad else 1, close_count=1)
    elif case == "waiting-draft-merge":
        bad = mutation == "merge-duplicates-waiting-draft"
        normal = "已存草稿\n\n等待草稿"
        merged = "已存草稿\n\n等待草稿\n\n等待草稿" if bad else normal
        events.append("saved-and-waiting-drafts-merge-deduplicated-in-order" if not bad else "mutation-waiting-draft-duplicated")
        base.update(merged_text=merged, input_text=merged)
    elif case == "unencrypted-attachment-blocked":
        bad = mutation == "unencrypted-attachment-serialized"
        events.append("attachment-without-encrypted-room-blocks-before-serialization" if not bad else "mutation-unencrypted-attachment-serialized")
        base.update(
            attachment_present=True,
            serialization_attempted=bad,
            send_calls=1 if bad else 0,
            attachment_send_error="" if bad else "private-connection-not-ready",
        )
    elif case == "backspace-recipient-pill":
        bad = mutation == "backspace-deletes-text"
        events.append("backspace-at-start-removes-recipient-pill-first" if not bad else "mutation-backspace-deletes-draft-text")
        base.update(recipients=1 if bad else 0, input_text="abcde"[:-1] if bad else "abcde")
    elif case == "menu-arrow-wraps":
        bad = mutation == "menu-arrow-no-wrap"
        events.append("menu-arrow-down-wraps-modulo-candidates" if not bad else "mutation-arrow-index-sticks-at-end")
        base.update(active_index=2 if bad else 0, menu_open=True)
    elif case == "escape-dismisses-menu":
        bad = mutation == "escape-clears-draft"
        events.append("escape-dismisses-menu-and-preserves-draft" if not bad else "mutation-escape-clears-draft")
        base.update(menu_open=bad, input_text="" if bad else "菜单前的草稿", draft_text="" if bad else "菜单前的草稿")
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"composer63[{s.case}, calls={s.submit_calls}/{s.send_calls}, recovery={s.recovery}, text={len(s.input_text)}]"


def plain_enter_submits(s: S) -> bool:
    return not s.terminal or s.case != "enter-submit" or s.submit_calls == 1


def shift_enter_never_submits(s: S) -> bool:
    return not s.terminal or s.case != "shift-enter-newline" or s.submit_calls == 0


def ime_composition_enter_never_submits(s: S) -> bool:
    return not s.terminal or s.case != "ime-composing-enter" or s.submit_calls == 0


def keycode_229_never_submits(s: S) -> bool:
    return not s.terminal or s.case != "keycode-229" or s.submit_calls == 0


def whitespace_only_submission_never_calls_send(s: S) -> bool:
    return not s.terminal or s.case != "whitespace-skip" or (s.send_calls == 0 and s.skipped)


def false_send_result_enters_failed_recovery(s: S) -> bool:
    return not s.terminal or s.case != "false-send-failed" or (s.send_calls == 1 and s.failed)


def thrown_send_result_enters_failed_recovery(s: S) -> bool:
    return not s.terminal or s.case != "throw-send-failed" or (s.send_calls == 1 and s.failed)


def under_cap_textarea_height_is_exact_without_scrolling(s: S) -> bool:
    return not s.terminal or s.case != "autoresize-under-cap" or (s.height_px == 96 and s.overflow == "hidden")


def over_cap_textarea_height_clamps_to_160_with_internal_scrolling(s: S) -> bool:
    return not s.terminal or s.case != "autoresize-over-cap" or (s.height_px == 160 and s.overflow == "auto")


def room_switch_resets_all_composer_domain_state(s: S) -> bool:
    return not s.terminal or s.case != "room-switch-reset" or (
        s.input_text == "" and s.draft_text == "" and s.recipients == 0 and s.intent == "chat"
        and not s.attachment_present and s.errors_cleared and s.recovery == "none"
    )


def stale_send_finish_never_clears_the_active_room_send(s: S) -> bool:
    return not s.terminal or s.case != "finish-send-stale-room" or (s.sending and s.input_text == "新房间草稿" and s.draft_text == "新房间草稿")


def offline_submit_is_withheld_and_offline_recovery_is_recorded(s: S) -> bool:
    return not s.terminal or s.case != "offline-transition" or (s.send_calls == 0 and s.recovery == "offline" and s.offline_since_recorded)


def online_return_with_a_draft_offers_resend_without_erasing_it(s: S) -> bool:
    return not s.terminal or s.case != "online-return-with-draft" or (
        s.recovery == "online-returned" and s.input_text == "离线草稿" and s.draft_text == "离线草稿"
    )


def online_return_with_no_content_clears_the_offline_banner(s: S) -> bool:
    return not s.terminal or s.case != "online-return-empty" or s.recovery == "none"


def closing_recovery_saves_current_text_first(s: S) -> bool:
    return not s.terminal or s.case != "close-recovery-saves" or (s.save_attempted and s.draft_saved_text == "当前输入" and s.recovery == "none")


def draft_save_failure_is_surfaced_without_dropping_text(s: S) -> bool:
    return not s.terminal or s.case != "draft-save-failure" or (s.draft_save_failed and s.input_text == "未保存草稿" and s.draft_text == "未保存草稿")


def pagehide_and_beforeunload_each_flush_the_draft(s: S) -> bool:
    return not s.terminal or s.case != "pagehide-beforeunload-flush" or s.flush_count == 2


def session_invalidation_flushes_before_closing_the_draft(s: S) -> bool:
    return not s.terminal or s.case != "session-invalidation-close" or (s.flush_count == 1 and s.close_count == 1)


def waiting_and_saved_drafts_merge_deduplicated_in_order(s: S) -> bool:
    expected = "已存草稿\n\n等待草稿"
    return not s.terminal or s.case != "waiting-draft-merge" or (s.merged_text == expected and s.input_text == expected)


def unencrypted_room_attachment_never_reaches_serialization_or_send(s: S) -> bool:
    return not s.terminal or s.case != "unencrypted-attachment-blocked" or (
        not s.serialization_attempted and s.send_calls == 0 and s.attachment_send_error == "private-connection-not-ready"
    )


def backspace_at_start_removes_the_recipient_pill_before_text(s: S) -> bool:
    return not s.terminal or s.case != "backspace-recipient-pill" or (s.recipients == 0 and s.input_text == "abcde")


def menu_arrow_navigation_wraps_modulo_candidates(s: S) -> bool:
    return not s.terminal or s.case != "menu-arrow-wraps" or (s.menu_open and s.active_index == 0)


def escape_dismisses_the_menu_without_erasing_draft(s: S) -> bool:
    return not s.terminal or s.case != "escape-dismisses-menu" or (not s.menu_open and s.input_text == "菜单前的草稿" and s.draft_text == "菜单前的草稿")


SPECS = (
    ("plain Enter submits", plain_enter_submits),
    ("Shift+Enter never submits", shift_enter_never_submits),
    ("IME composition Enter never submits", ime_composition_enter_never_submits),
    ("keyCode 229 never submits", keycode_229_never_submits),
    ("a whitespace-only submission never calls send", whitespace_only_submission_never_calls_send),
    ("a false send result enters failed recovery", false_send_result_enters_failed_recovery),
    ("a thrown send result enters failed recovery", thrown_send_result_enters_failed_recovery),
    ("under-cap textarea height is exact without scrolling", under_cap_textarea_height_is_exact_without_scrolling),
    ("over-cap textarea height clamps to 160 with internal scrolling", over_cap_textarea_height_clamps_to_160_with_internal_scrolling),
    ("room switch resets all composer domain state", room_switch_resets_all_composer_domain_state),
    ("stale send finish never clears the active room send", stale_send_finish_never_clears_the_active_room_send),
    ("offline submit is withheld and offline recovery is recorded", offline_submit_is_withheld_and_offline_recovery_is_recorded),
    ("online return with a draft offers resend without erasing it", online_return_with_a_draft_offers_resend_without_erasing_it),
    ("online return with no content clears the offline banner", online_return_with_no_content_clears_the_offline_banner),
    ("closing recovery saves current text first", closing_recovery_saves_current_text_first),
    ("draft save failure is surfaced without dropping text", draft_save_failure_is_surfaced_without_dropping_text),
    ("pagehide and beforeunload each flush the draft", pagehide_and_beforeunload_each_flush_the_draft),
    ("session invalidation flushes before closing the draft", session_invalidation_flushes_before_closing_the_draft),
    ("waiting and saved drafts merge deduplicated in order", waiting_and_saved_drafts_merge_deduplicated_in_order),
    ("an unencrypted-room attachment never reaches serialization or send", unencrypted_room_attachment_never_reaches_serialization_or_send),
    ("Backspace at start removes the recipient pill before text", backspace_at_start_removes_the_recipient_pill_before_text),
    ("menu arrow navigation wraps modulo candidates", menu_arrow_navigation_wraps_modulo_candidates),
    ("Escape dismisses the menu without erasing draft", escape_dismisses_the_menu_without_erasing_draft),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("enter-does-not-submit", "mutation ignoring plain Enter breaks the primary composer submission path", plain_enter_submits),
        ("shift-enter-submits", "mutation submitting Shift+Enter sends a message when the user asked for a newline", shift_enter_never_submits),
        ("ime-enter-submits", "mutation submitting during IME composition sends unfinished text", ime_composition_enter_never_submits),
        ("keycode229-submits", "mutation submitting keyCode 229 sends unfinished IME input", keycode_229_never_submits),
        ("whitespace-send-calls", "mutation sending whitespace creates empty room noise", whitespace_only_submission_never_calls_send),
        ("false-send-success", "mutation treating a false send result as success clears a message that never sent", false_send_result_enters_failed_recovery),
        ("throw-send-success", "mutation treating a thrown send as success clears a message that never sent", thrown_send_result_enters_failed_recovery),
        ("under-cap-overflow-auto", "mutation enabling scroll below the height cap changes the visible composer contract", under_cap_textarea_height_is_exact_without_scrolling),
        ("over-cap-uncapped", "mutation uncapping textarea height lets the composer cover the room stream", over_cap_textarea_height_clamps_to_160_with_internal_scrolling),
        ("room-switch-keeps-state", "mutation keeping composer state across rooms leaks drafts recipients and attachment context", room_switch_resets_all_composer_domain_state),
        ("stale-finish-clears-active", "mutation letting a stale send finish in the active room clears newer work", stale_send_finish_never_clears_the_active_room_send),
        ("offline-transition-sends", "mutation sending while offline loses a draft the UI promised to preserve", offline_submit_is_withheld_and_offline_recovery_is_recorded),
        ("online-return-clears-draft", "mutation clearing the draft on network recovery destroys content preserved offline", online_return_with_a_draft_offers_resend_without_erasing_it),
        ("online-return-empty-stale-banner", "mutation showing a resend banner with no content offers a meaningless recovery action", online_return_with_no_content_clears_the_offline_banner),
        ("close-without-save", "mutation closing recovery without saving discards the current draft", closing_recovery_saves_current_text_first),
        ("save-failure-drops-text", "mutation dropping text after a save failure hides the only recoverable copy", draft_save_failure_is_surfaced_without_dropping_text),
        ("missing-beforeunload-flush", "mutation missing beforeunload loses the last keystrokes during page close", pagehide_and_beforeunload_each_flush_the_draft),
        ("invalidation-close-without-flush", "mutation closing on session invalidation without a final flush loses draft text", session_invalidation_flushes_before_closing_the_draft),
        ("merge-duplicates-waiting-draft", "mutation duplicating the waiting draft corrupts restored user text", waiting_and_saved_drafts_merge_deduplicated_in_order),
        ("unencrypted-attachment-serialized", "mutation serializing an attachment before encryption readiness can expose plaintext", unencrypted_room_attachment_never_reaches_serialization_or_send),
        ("backspace-deletes-text", "mutation deleting text before the recipient pill violates the local editing contract", backspace_at_start_removes_the_recipient_pill_before_text),
        ("menu-arrow-no-wrap", "mutation failing to wrap menu navigation strands keyboard users at the end", menu_arrow_navigation_wraps_modulo_candidates),
        ("escape-clears-draft", "mutation clearing draft on Escape destroys text when the user only dismissed a menu", escape_dismisses_the_menu_without_erasing_draft),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the Wave111C composer boundary",
    )
