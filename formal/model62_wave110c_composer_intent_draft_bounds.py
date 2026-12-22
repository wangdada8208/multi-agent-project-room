"""Model 62 — Wave 110C Composer 2.0 intent, draft, and command boundaries.

Grounding: ``frontend/src/components/room/Composer.tsx`` toggles chat/handoff
mode with Alt+M, the composer toggle, or the exact ``/交办`` command without
losing the draft.  ``frontend/src/lib/domain/composerCommands.ts`` serializes
handoff submissions into the plain-Chinese completion-report framing, parses
only known line-start commands, removes only that command line, and leaves
unknown slash text, URLs, and dates untouched.  Send completion clears only an
unchanged draft; failures, offline state, and room switches retain user text.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave110c-composer-intent-draft-command-boundary"
CASES = (
    "altm-chat",
    "altm-handoff",
    "copy-chat",
    "copy-handoff",
    "send-chat",
    "send-handoff",
    "command-handoff-chat",
    "command-handoff-again",
    "command-later-line",
    "unknown-slash",
    "url-date",
    "success-unchanged",
    "success-changed-during-send",
    "failed-send",
    "room-switch-inflight",
    "offline-send",
)
HANDOFF_SUFFIX = "\n完成后请告诉我：做成了什么、还需要我决定什么、下一步是什么。"


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    final_intent: str = "chat"
    input_text: str = ""
    cursor: int = 0
    draft_text: str = ""
    sent_payloads: tuple[str, ...] = ()
    send_calls: int = 0
    recovery: str = ""
    placeholder: str = ""
    mode_note: str = ""
    aria_status: str = ""
    recipients: int = 0
    attachments: int = 0
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def handoff_frame(text: str) -> str:
    body = text.strip()
    sentence = body if body.endswith(("。", "！", "？", "!", "?")) else body + "。"
    return f"【交办】{sentence}{HANDOFF_SUFFIX}"


def _copy(intent: str, mutation: str) -> tuple[str, str, str]:
    wrong_handoff = mutation == "handoff-copy-mismatch" and intent == "handoff"
    wrong_chat = mutation == "chat-copy-mismatch" and intent == "chat"
    if intent == "handoff" and not wrong_handoff:
        return "说清要助手做成什么样…", "交给助手做", "当前是交办方式"
    if intent == "chat" and not wrong_chat:
        return "发消息，输入 @ 呼叫助手…", "只聊天", "当前是聊天方式"
    # Mutated copy inverts the mode contract while leaving the mode itself set.
    return ("发消息，输入 @ 呼叫助手…", "只聊天", "当前是聊天方式") if intent == "handoff" else ("说清要助手做成什么样…", "交给助手做", "当前是交办方式")


def _base(case: str) -> dict:
    return {
        "terminal": True,
        "outcome": "done",
        "final_intent": "chat",
        "input_text": "",
        "cursor": 0,
        "draft_text": "",
        "sent_payloads": (),
        "send_calls": 0,
        "recovery": "",
        "placeholder": "发消息，输入 @ 呼叫助手…",
        "mode_note": "只聊天",
        "aria_status": "当前是聊天方式",
        "recipients": 0,
        "attachments": 0,
        "events": (),
    }


def _simulate(case: str, mutation: str) -> dict:
    result = _base(case)
    events: list[str] = []

    if case in {"altm-chat", "altm-handoff"}:
        initial_intent = "chat" if case == "altm-chat" else "handoff"
        final = "handoff" if initial_intent == "chat" else "chat"
        text = "切换模式前的重要草稿"
        cursor = 7
        if mutation == "clear-draft-on-altm":
            text = ""
            events.append("mutation-altm-clears-draft")
        if mutation == "reset-cursor-on-altm":
            cursor = 0
            events.append("mutation-altm-resets-cursor")
        events.append(f"altm-toggle-{initial_intent}-to-{final}")
        placeholder, note, aria = _copy(final, mutation)
        result.update(
            final_intent=final, input_text=text, cursor=cursor, draft_text=text,
            placeholder=placeholder, mode_note=note, aria_status=aria, events=tuple(events),
        )
    elif case in {"copy-chat", "copy-handoff"}:
        intent = "chat" if case == "copy-chat" else "handoff"
        placeholder, note, aria = _copy(intent, mutation)
        result.update(final_intent=intent, placeholder=placeholder, mode_note=note, aria_status=aria, events=("render-intent-copy",))
    elif case in {"send-chat", "send-handoff"}:
        intent = "chat" if case == "send-chat" else "handoff"
        typed = "  请把这三项整理成今天能验收的结果  "
        body = typed.strip()
        if intent == "handoff":
            payload = body if mutation == "handoff-send-unframed" else handoff_frame(body)
        else:
            payload = handoff_frame(body) if mutation == "chat-send-framed" else body
        events.append(f"serialize-{intent}-submission")
        result.update(
            final_intent=intent, input_text="", draft_text="", sent_payloads=(payload,), send_calls=1,
            events=tuple(events),
        )
    elif case in {"command-handoff-chat", "command-handoff-again"}:
        initial = "handoff" if case == "command-handoff-again" else "chat"
        if mutation == "command-sends-message":
            events.append("mutation-handoff-command-sent-as-message")
            result.update(
                final_intent=initial, input_text="", sent_payloads=("/交办",), send_calls=1,
                events=tuple(events),
            )
        else:
            if initial == "handoff" and mutation == "handoff-command-no-toggle-back":
                final = "handoff"
                events.append("mutation-handoff-command-does-not-toggle-back")
            else:
                final = "chat" if initial == "handoff" else "handoff"
                events.append(f"exact-handoff-command-toggles-{initial}-to-{final}")
            placeholder, note, aria = _copy(final, mutation)
            result.update(
                final_intent=final, input_text="", draft_text="", send_calls=0,
                placeholder=placeholder, mode_note=note, aria_status=aria, events=tuple(events),
            )
    elif case == "command-later-line":
        command = "/搜索 价格"
        if mutation == "cleanup-swallows-draft":
            remaining = ""
            events.append("mutation-command-cleanup-swallows-whole-draft")
        else:
            remaining = "前面要保留\n后面也要保留"
            events.append("remove-only-command-line")
        result.update(
            input_text=remaining, draft_text=remaining, sent_payloads=(command,), send_calls=1,
            cursor=len("前面要保留"), events=tuple(events),
        )
    elif case == "unknown-slash":
        typed = "/foo 不要丢"
        if mutation == "unknown-slash-eaten":
            events.append("mutation-unknown-slash-command-eaten")
            result.update(input_text="", sent_payloads=(), send_calls=0, events=tuple(events))
        else:
            events.append("unknown-slash-passes-through-as-text")
            result.update(input_text="", sent_payloads=(typed,), send_calls=1, events=tuple(events))
    elif case == "url-date":
        typed = "请看 https://example.com/a/b 和 2026/11/30"
        if mutation == "url-line-parsed-as-command":
            events.append("mutation-url-or-date-slash-parsed-as-command")
            result.update(input_text="请看 https://example.com/a/b 和 2026", sent_payloads=("/11/30",), send_calls=1, events=tuple(events))
        else:
            events.append("slash-inside-url-or-date-remains-text")
            result.update(input_text="", sent_payloads=(typed,), send_calls=1, events=tuple(events))
    elif case == "success-unchanged":
        events.append("successful-send-with-unchanged-draft")
        recipients = 1 if mutation == "success-leaves-recipient-pill" else 0
        if recipients:
            events.append("mutation-success-leaves-recipient-pill")
        result.update(
            input_text="", draft_text="", sent_payloads=("原草稿",), send_calls=1,
            recipients=recipients, attachments=0, events=tuple(events),
        )
    elif case == "success-changed-during-send":
        edited = "发送期间新增的修改"
        if mutation == "clear-even-if-draft-changed":
            remaining = ""
            events.append("mutation-success-clears-newer-edit")
        else:
            remaining = edited
            events.append("newer-edit-survives-successful-send")
        result.update(
            input_text=remaining, draft_text=remaining, sent_payloads=("原草稿",), send_calls=1,
            events=tuple(events),
        )
    elif case == "failed-send":
        text = "发送失败也不能丢的内容"
        if mutation == "failed-send-clears-draft":
            remaining = ""
            recovery = ""
            events.append("mutation-failure-clears-draft")
        else:
            remaining = text
            recovery = "send-failed"
            events.append("failure-keeps-draft-and-offers-retry")
        result.update(
            input_text=remaining, draft_text=remaining, sent_payloads=(), send_calls=1,
            recovery=recovery, events=tuple(events),
        )
    elif case == "room-switch-inflight":
        new_room_draft = "新房间里的草稿"
        if mutation == "room-switch-clears-new-draft":
            remaining = ""
            events.append("mutation-stale-send-completion-clears-new-room")
        else:
            remaining = new_room_draft
            events.append("stale-send-completion-ignored-after-room-switch")
        result.update(
            input_text=remaining, draft_text=remaining, sent_payloads=("旧房间消息",), send_calls=1,
            events=tuple(events),
        )
    elif case == "offline-send":
        text = "离线时写下的重要草稿"
        if mutation == "offline-send-calls-send":
            calls = 1
            events.append("mutation-offline-submit-calls-send")
        else:
            calls = 0
            events.append("offline-submit-withheld-and-draft-kept")
        result.update(
            input_text=text, draft_text=text, send_calls=calls, recovery="offline",
            events=tuple(events),
        )
    return result


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    yield "evaluate the Composer intent and draft boundary", replace(state, **_simulate(state.case, mutation))


def fmt(s: S) -> str:
    return f"composer[{s.case}, intent={s.final_intent}, calls={s.send_calls}, text={len(s.input_text)}]"


def altm_chat_to_handoff_preserves_draft_text(s: S) -> bool:
    return not s.terminal or s.case != "altm-chat" or (
        s.final_intent == "handoff" and s.input_text == "切换模式前的重要草稿" and s.draft_text == s.input_text
    )


def altm_handoff_to_chat_preserves_draft_and_cursor(s: S) -> bool:
    return not s.terminal or s.case != "altm-handoff" or (
        s.final_intent == "chat" and s.input_text == "切换模式前的重要草稿" and s.cursor == 7
    )


def handoff_copy_is_consistent(s: S) -> bool:
    return not s.terminal or s.case != "copy-handoff" or (
        s.placeholder == "说清要助手做成什么样…" and s.mode_note == "交给助手做" and s.aria_status == "当前是交办方式"
    )


def chat_copy_is_consistent(s: S) -> bool:
    return not s.terminal or s.case != "copy-chat" or (
        s.placeholder == "发消息，输入 @ 呼叫助手…" and s.mode_note == "只聊天" and s.aria_status == "当前是聊天方式"
    )


def handoff_send_uses_plain_chinese_completion_frame(s: S) -> bool:
    expected = handoff_frame("请把这三项整理成今天能验收的结果")
    return not s.terminal or s.case != "send-handoff" or s.sent_payloads == (expected,)


def chat_send_is_trimmed_and_unframed(s: S) -> bool:
    return not s.terminal or s.case != "send-chat" or s.sent_payloads == ("请把这三项整理成今天能验收的结果",)


def exact_handoff_command_toggles_without_sending(s: S) -> bool:
    return not s.terminal or s.case != "command-handoff-chat" or (
        s.final_intent == "handoff" and s.send_calls == 0 and s.input_text == ""
    )


def handoff_command_toggles_back_to_chat(s: S) -> bool:
    return not s.terminal or s.case != "command-handoff-again" or (
        s.final_intent == "chat" and s.send_calls == 0
    )


def later_line_command_preserves_the_rest_of_the_draft(s: S) -> bool:
    return not s.terminal or s.case != "command-later-line" or (
        s.sent_payloads == ("/搜索 价格",) and s.input_text == "前面要保留\n后面也要保留"
    )


def unknown_slash_text_is_sent_verbatim(s: S) -> bool:
    return not s.terminal or s.case != "unknown-slash" or s.sent_payloads == ("/foo 不要丢",)


def slash_inside_url_or_date_is_not_a_command(s: S) -> bool:
    text = "请看 https://example.com/a/b 和 2026/11/30"
    return not s.terminal or s.case != "url-date" or s.sent_payloads == (text,)


def successful_unchanged_send_clears_input_draft_recipients_and_attachment(s: S) -> bool:
    return not s.terminal or s.case != "success-unchanged" or (
        s.input_text == "" and s.draft_text == "" and s.recipients == 0 and s.attachments == 0
    )


def successful_send_does_not_clear_a_newer_edit(s: S) -> bool:
    return not s.terminal or s.case != "success-changed-during-send" or (
        s.input_text == "发送期间新增的修改" and s.draft_text == "发送期间新增的修改"
    )


def failed_send_preserves_draft_and_exposes_retry_recovery(s: S) -> bool:
    return not s.terminal or s.case != "failed-send" or (
        s.input_text == "发送失败也不能丢的内容" and s.draft_text == s.input_text and s.recovery == "send-failed"
    )


def room_switch_makes_stale_send_completion_inert(s: S) -> bool:
    return not s.terminal or s.case != "room-switch-inflight" or (
        s.input_text == "新房间里的草稿" and s.draft_text == "新房间里的草稿"
    )


def offline_submit_is_withheld_and_draft_is_kept(s: S) -> bool:
    return not s.terminal or s.case != "offline-send" or (
        s.send_calls == 0 and s.input_text == "离线时写下的重要草稿" and s.recovery == "offline"
    )


SPECS = (
    ("Alt+M from chat to handoff preserves draft text", altm_chat_to_handoff_preserves_draft_text),
    ("Alt+M from handoff to chat preserves draft and cursor", altm_handoff_to_chat_preserves_draft_and_cursor),
    ("handoff copy is consistent", handoff_copy_is_consistent),
    ("chat copy is consistent", chat_copy_is_consistent),
    ("handoff send uses the plain-Chinese completion frame", handoff_send_uses_plain_chinese_completion_frame),
    ("chat send is trimmed and unframed", chat_send_is_trimmed_and_unframed),
    ("the exact handoff command toggles without sending", exact_handoff_command_toggles_without_sending),
    ("the handoff command toggles back to chat", handoff_command_toggles_back_to_chat),
    ("a later-line command preserves the rest of the draft", later_line_command_preserves_the_rest_of_the_draft),
    ("unknown slash text is sent verbatim", unknown_slash_text_is_sent_verbatim),
    ("a slash inside a URL or date is not a command", slash_inside_url_or_date_is_not_a_command),
    ("a successful unchanged send clears input draft recipients and attachment", successful_unchanged_send_clears_input_draft_recipients_and_attachment),
    ("a successful send does not clear a newer edit", successful_send_does_not_clear_a_newer_edit),
    ("a failed send preserves the draft and exposes retry recovery", failed_send_preserves_draft_and_exposes_retry_recovery),
    ("a room switch makes stale send completion inert", room_switch_makes_stale_send_completion_inert),
    ("offline submit is withheld and the draft is kept", offline_submit_is_withheld_and_draft_is_kept),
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
        ("clear-draft-on-altm", "mutation clearing the draft on Alt+M loses user work during a mode switch", altm_chat_to_handoff_preserves_draft_text),
        ("reset-cursor-on-altm", "mutation resetting the cursor on Alt+M corrupts editing continuity", altm_handoff_to_chat_preserves_draft_and_cursor),
        ("handoff-copy-mismatch", "mutation showing chat copy in handoff mode misstates what will be sent", handoff_copy_is_consistent),
        ("chat-copy-mismatch", "mutation showing handoff copy in chat mode misstates what will be sent", chat_copy_is_consistent),
        ("handoff-send-unframed", "mutation sending handoff text unframed loses the completion-report contract", handoff_send_uses_plain_chinese_completion_frame),
        ("chat-send-framed", "mutation framing ordinary chat as a handoff changes user meaning", chat_send_is_trimmed_and_unframed),
        ("command-sends-message", "mutation sending the mode command as a message leaks local control text", exact_handoff_command_toggles_without_sending),
        ("handoff-command-no-toggle-back", "mutation failing to toggle back traps the composer in handoff mode", handoff_command_toggles_back_to_chat),
        ("cleanup-swallows-draft", "mutation swallowing surrounding lines loses draft content around a command", later_line_command_preserves_the_rest_of_the_draft),
        ("unknown-slash-eaten", "mutation eating unknown slash text drops user content", unknown_slash_text_is_sent_verbatim),
        ("url-line-parsed-as-command", "mutation parsing slashes inside URLs or dates corrupts ordinary text", slash_inside_url_or_date_is_not_a_command),
        ("success-leaves-recipient-pill", "mutation leaving recipient state after an unchanged successful send corrupts the cleared composer", successful_unchanged_send_clears_input_draft_recipients_and_attachment),
        ("clear-even-if-draft-changed", "mutation clearing a newer edit after send loses concurrent user work", successful_send_does_not_clear_a_newer_edit),
        ("failed-send-clears-draft", "mutation clearing a failed send makes retry impossible", failed_send_preserves_draft_and_exposes_retry_recovery),
        ("room-switch-clears-new-draft", "mutation applying a stale send completion clears the new room draft", room_switch_makes_stale_send_completion_inert),
        ("offline-send-calls-send", "mutation sending while offline loses a draft the UI promised to keep", offline_submit_is_withheld_and_draft_is_kept),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
