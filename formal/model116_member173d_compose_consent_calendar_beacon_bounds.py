"""Wave 179A finite member reply, consent, calendar, beacon, and file contracts."""

from collections import defaultdict
from datetime import datetime, timezone
import math
import re
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave179a-member173d-compose-consent-calendar-beacon"
MEMBER = "workers/xmtp-member/src/"
COMPOSE = MEMBER + "composeReply.ts"
CONSENT = MEMBER + "consentActions.ts"
CARD = MEMBER + "consentCardView.ts"
CALENDAR = MEMBER + "calendar.ts"
ACTIVITY = MEMBER + "activity.ts"
COMPLETE = MEMBER + "modelComplete.ts"
OWNER_NOTE = MEMBER + "ownerNote.ts"
POINTER = MEMBER + "pointerBeacon.ts"
SECURE = MEMBER + "secureFile.ts"


def cases(path, fragments, step, rows, *, actions=("evaluate",), gap=450):
    for name, initial, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        invariant = f"{name} yields {expected!r}"
        yield TransitionCase(path, SourceCase(name, invariant, mutation, fragments, gap),
                             initial, actions, transition, expected)


def _control(char, allow_joiners=True):
    if allow_joiners and char in ("\u200c", "\u200d"):
        return False
    return unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}


def strip_invisible(value, *, allow_joiners=True, keep_ascii_whitespace=True):
    out = []
    for char in value:
        if keep_ascii_whitespace and char in "\t\n\r":
            out.append(char)
        elif not _control(char, allow_joiners):
            out.append(char)
    return "".join(out)


def utf16_len(value):
    return sum(1 if ord(char) <= 0xFFFF else 2 for char in value)


def truncate_utf16(value, max_units):
    used = 0
    out = []
    for char in value:
        units = 1 if ord(char) <= 0xFFFF else 2
        if used + units > max_units:
            break
        out.append(char)
        used += units
    return "".join(out)


def utf8_truncate(value, max_bytes):
    raw = value.encode("utf-8")
    if len(raw) <= max_bytes:
        return value
    if max_bytes <= 0:
        return ""
    return raw[:max_bytes].decode("utf-8", errors="ignore")


def clean_self_name(value, mutation):
    if not isinstance(value, str):
        if mutation == "accept nonstring name":
            return str(value)
        return "member"
    cleaned = value if mutation == "keep name controls" else strip_invisible(value)
    if mutation == "strip meaningful joiners":
        cleaned = cleaned.replace("\u200c", "").replace("\u200d", "")
    if mutation != "keep raw name whitespace":
        cleaned = re.sub(r"[\t\r\n]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if mutation != "omit name utf16 cap":
        cleaned = truncate_utf16(cleaned, 63 if mutation == "shift name utf16 cap" else 64)
    if cleaned:
        return cleaned
    return "" if mutation == "allow empty self name" else "member"


def compose_timeout(value, mutation):
    if mutation == "shift valid timeout":
        return 31_001 if value in (None, 0, -1, 1.5) else value + 1
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        return value if mutation == "honor invalid timeout" else 30_000
    if mutation == "omit timeout ceiling":
        return value
    return min(value, 120_000)


def compose_inbound(value, mutation):
    if not isinstance(value, str):
        return str(value) if mutation == "stringify nonstring inbound" else ""
    text = value if mutation == "keep inbound controls" else strip_invisible(value)
    if mutation == "strip ordinary newline":
        text = text.replace("\n", "")
    if mutation != "omit inbound byte cap":
        text = utf8_truncate(text, 16 * 1024 - (1 if mutation == "shift inbound byte cap" else 0))
    return text


def compose_flow(state, _action, mutation):
    should, complete_kind, timeout_ms, elapsed_ms, raw_output = state
    fallback = "收到，本轮由 Codex 处理。"
    if should is not True and mutation != "reply when shouldReply is not true":
        return None
    if complete_kind == "missing":
        return None if mutation == "require completion callback" else fallback
    effective_timeout = compose_timeout(timeout_ms, mutation)
    if complete_kind == "throw" and mutation != "propagate completion failure":
        return fallback
    if elapsed_ms >= effective_timeout and mutation != "wait past compose timeout":
        return fallback
    if mutation == "ignore timely completion":
        return fallback
    if complete_kind == "blank":
        return "" if mutation == "send blank completion" else fallback
    text = raw_output.strip()
    if not text:
        return "" if mutation == "send blank completion" else fallback
    if mutation != "keep outbound controls":
        text = strip_invisible(text)
    if mutation != "omit outbound byte cap":
        text = utf8_truncate(text, 64 * 1024)
    text = text.strip()
    if text:
        return ("bounded", len(text.encode("utf-8")), text[:12])
    return "" if mutation == "send blank completion" else fallback


def compose_cases():
    fragments = ("stripInvisibleUnicodeControlText(value, { allowJoiners: true })",
                 ".replace(/[\\t\\r\\n]+/g, \" \")",
                 "return truncateUtf16PreserveSurrogate(cleaned, 64) || \"member\";")
    for name, value, expected, mutation in (
        ("compose-self-name-nonstring-fallback", None, "member", "accept nonstring name"),
        ("compose-self-name-control-stripped", "co\u200bdex", "codex", "keep name controls"),
        ("compose-self-name-joiner-preserved", "哈\u200d助手", "哈\u200d助手", "strip meaningful joiners"),
        ("compose-self-name-tabs-newlines-spaced", "  a\tb\r\nc  ", "a b c", "keep raw name whitespace"),
        ("compose-self-name-empty-fallback", " \t\r\n ", "member", "allow empty self name"),
        ("compose-self-name-64-exact", "a" * 64, "a" * 64, "shift name utf16 cap"),
        ("compose-self-name-65-truncated", "a" * 65, "a" * 64, "omit name utf16 cap"),
        ("compose-self-name-emoji-boundary", "a" * 63 + "😀", "a" * 63, "omit name utf16 cap"),
    ):
        yield from cases(COMPOSE, fragments, lambda s, a, m: clean_self_name(s, m), (
            (name, value, expected, mutation),
        ), gap=620)
    timeout_fragments = ("if (!Number.isInteger(value) || (value as number) < 1) return DEFAULT_COMPOSE_TIMEOUT_MS;",
                         "return Math.min(value as number, MAX_COMPOSE_TIMEOUT_MS);")
    for value, expected, mutation in (
        (None, 30_000, "honor invalid timeout"),
        (0, 30_000, "honor invalid timeout"),
        (-2, 30_000, "honor invalid timeout"),
        (1.5, 30_000, "honor invalid timeout"),
        (1, 1, "shift valid timeout"),
        (120_000, 120_000, "shift valid timeout"),
        (120_001, 120_000, "omit timeout ceiling"),
        (600_000, 120_000, "omit timeout ceiling"),
    ):
        yield from cases(COMPOSE, timeout_fragments, lambda s, a, m: compose_timeout(s, m), (
            (f"compose-timeout-{str(value).replace('.', '_').replace('-', 'minus')}", value, expected, mutation),
        ), gap=220)
    inbound_fragments = ("truncateUtf8Bytes(stripInvisibleUnicodeControlText(input.inbound, { allowJoiners: true }), MAX_INBOUND_PROMPT_BYTES)",
                         ': "";')
    long_inbound = "a" * (16 * 1024 - 1) + "😀"
    for name, value, expected, mutation in (
        ("compose-inbound-nonstring-empty", None, "", "stringify nonstring inbound"),
        ("compose-inbound-control-stripped", "he\u200bllo", "hello", "keep inbound controls"),
        ("compose-inbound-newline-preserved", "he\nllo", "he\nllo", "strip ordinary newline"),
        ("compose-inbound-16k-exact", "a" * (16 * 1024), "a" * (16 * 1024), "shift inbound byte cap"),
        ("compose-inbound-16k-plus-one", "a" * (16 * 1024 + 1), "a" * (16 * 1024), "omit inbound byte cap"),
        ("compose-inbound-utf8-boundary", long_inbound, "a" * (16 * 1024 - 1), "omit inbound byte cap"),
    ):
        yield from cases(COMPOSE, inbound_fragments, lambda s, a, m: compose_inbound(s, m), (
            (name, value, expected, mutation),
        ), gap=220)
    flow_fragments = ("if (!input.shouldReply) return null;",
                      "if (!input.complete) return fallback;",
                      "const outcome = await Promise.race([completion, timeout]);",
                      "if (!outcome.ok) return fallback;",
                      "return text.length > 0 ? text : fallback;")
    noisy = "ok\u200b" + "x" * 70_000
    for name, state, expected, mutation in (
        ("compose-should-reply-zero-closed", (0, "present", 30_000, 0, "hello"), None, "reply when shouldReply is not true"),
        ("compose-should-reply-string-closed", ("true", "present", 30_000, 0, "hello"), None, "reply when shouldReply is not true"),
        ("compose-missing-completion-fallback", (True, "missing", 30_000, 0, "hello"), "收到，本轮由 Codex 处理。", "require completion callback"),
        ("compose-throwing-completion-fallback", (True, "throw", 30_000, 0, "hello"), "收到，本轮由 Codex 处理。", "propagate completion failure"),
        ("compose-timeout-at-boundary-fallback", (True, "present", 5, 5, "late"), "收到，本轮由 Codex 处理。", "wait past compose timeout"),
        ("compose-timeout-before-boundary-uses-output", (True, "present", 5, 4, " hello "), ("bounded", 5, "hello"), "ignore timely completion"),
        ("compose-blank-completion-fallback", (True, "blank", 30_000, 0, "   "), "收到，本轮由 Codex 处理。", "send blank completion"),
        ("compose-control-output-stripped-and-capped", (True, "present", 30_000, 0, noisy), ("bounded", 64 * 1024, "okxxxxxxxxxx"), "keep outbound controls"),
        ("compose-control-output-byte-capped", (True, "present", 30_000, 0, noisy), ("bounded", 64 * 1024, "okxxxxxxxxxx"), "omit outbound byte cap"),
        ("compose-whitespace-output-fallback", (True, "present", 30_000, 0, " \r\n "), "收到，本轮由 Codex 处理。", "send blank completion"),
    ):
        yield from cases(COMPOSE, flow_fragments, compose_flow, (
            (name, state, expected, mutation),
        ), gap=900)


def receipt_retry_delay(count, mutation):
    exponent = max(0, min(20, math.floor(count) - 1))
    if mutation == "omit exponent clamp" and count > 21:
        exponent = math.floor(count) - 1
    delay = 30_000 * 2 ** exponent
    if mutation != "omit receipt backoff ceiling" and mutation != "omit exponent clamp":
        delay = min(delay, 600_000)
    if mutation == "drop exponent floor":
        delay = max(1, delay // 2)
    return delay


def normalize_receipt(state, _action, mutation):
    status, external, summary = state
    malformed = ("uncertain", None, "connector_receipt_malformed")
    invalid = status not in ("executed", "failed", "uncertain")
    if external is not None:
        invalid = invalid or not (isinstance(external, str) and 0 < utf16_len(external) <= 200 and not any(_control(c) for c in external))
    if summary is not None:
        invalid = invalid or not (
            isinstance(summary, str)
            and 0 < utf16_len(summary) <= 500
            and not any(_control(c) for c in summary if c not in "\t\n\r")
        )
    if mutation == "trust malformed receipt":
        return (status, external, summary) if invalid else malformed
    return malformed if invalid else (status, external, summary)


def approval_flow(state, _action, mutation):
    (status, expired_before, expired_after, revoked_before, revoked_after, kind,
     connector, payload_valid, send_ok, hash_ok, account_match, execute_kind, conversation) = state
    outbox = False
    executions = 0
    sent = 0
    if status == "pending" and revoked_before and mutation != "skip preclaim revocation":
        return ("requester_revoked", "pending", False, 0, 0)
    if status == "pending" and expired_before and mutation != "skip preclaim expiry":
        return ("expired", "expired", False, 0, 1)
    if status != "pending" and mutation != "reclaim terminal consent":
        return ("not_pending", status, False, 0, 0)
    if expired_after and mutation != "skip postclaim expiry":
        return ("expired", "expired", False, 0, 1)
    if kind == "data":
        if not connector and mutation != "execute data without connector":
            return ("no_connector", "pending", False, 0, 0)
        if not payload_valid and mutation != "sign malformed disclosure":
            return ("no_connector", "pending", False, 0, 0)
        outbox = True
        if mutation == "send before receipt persistence":
            outbox = False
            sent += 1
        if revoked_after and mutation != "skip postoutbox revocation":
            return ("requester_revoked", "awaiting_receipt", outbox, sent, executions)
        if not send_ok:
            return ("send_failed", "awaiting_receipt", outbox, sent, executions)
        sent += 1
        return ("ok", "completed", False, sent, executions)
    if not hash_ok and mutation != "ignore params hash":
        return ("params_tampered", "denied", False, 0, 0)
    if not account_match and mutation != "ignore account binding":
        return ("params_tampered", "denied", False, 0, 0)
    if not connector and mutation != "execute without connector":
        return ("no_connector", "pending", False, 0, 0)
    executing_marker = mutation != "skip executing marker"
    executions = 0 if mutation == "skip executing marker" else 1
    receipt_status = "uncertain" if execute_kind == "throw" else execute_kind
    if execute_kind == "throw" and mutation == "retry execute after throw":
        executions = 2
        receipt_status = "executed"
    if not executing_marker and execute_kind == "throw":
        receipt_status = "failed"
    outbox = True
    if revoked_after and mutation != "skip postoutbox revocation":
        return ("requester_revoked", "awaiting_receipt", outbox, sent, executions)
    terminal = "uncertain" if receipt_status == "uncertain" else "completed"
    if conversation == "":
        return ("ok", terminal, False, sent, executions)
    if not send_ok:
        return ("send_failed", "awaiting_receipt", outbox, sent, executions)
    sent = 1
    return ("ok", terminal, False, sent, executions)


def resend_flow(state, _action, mutation):
    status, outbox, resend_count, revoked, conversation, send_ok, result_status = state
    if not outbox or status not in ("awaiting_receipt", "uncertain"):
        if mutation == "resend missing outbox":
            return ("ok", status, True, 1)
        return ("no_outbox", status, False, 0)
    if revoked and mutation != "resend to revoked requester":
        return ("requester_revoked", status, True, 0)
    if resend_count >= 10 and mutation != "ignore receipt resend cap":
        return ("resend_cap", status, True, 0)
    if conversation == "":
        local_terminal = status
        if status == "awaiting_receipt":
            local_terminal = "uncertain" if result_status == "uncertain" else "completed"
        return ("ok", local_terminal, mutation == "uncertain leaves local outbox", 0)
    if not send_ok:
        return ("send_failed", status, mutation != "drop failed resend outbox", 0)
    terminal = status
    if status == "awaiting_receipt":
        terminal = "uncertain" if result_status == "uncertain" else "completed"
    if mutation == "flip uncertain terminal":
        terminal = "completed"
    return ("ok", terminal, mutation == "retain delivered outbox", 1)


def consent_action_cases():
    expiry_fragments = ('if (pending?.status === "pending" && deps.isRequesterRevoked?.(pending.requester, pending.conversation_id))',
                        'if (pending?.status === "pending" && expiresAt(pending) <= checkedAt.getTime())',
                        'const item = await deps.queue.claim(requestId, "approved", deps.now());')
    base = ("pending", False, False, False, False, "data", True, True, True, True, True, "executed", "group")
    for name, changes, expected, mutation in (
        ("consent-preclaim-revoked-stops-before-claim", {"revoked_before": True}, ("requester_revoked", "pending", False, 0, 0), "skip preclaim revocation"),
        ("consent-preclaim-expired-denies-as-expired", {"expired_before": True}, ("expired", "expired", False, 0, 1), "skip preclaim expiry"),
        ("consent-postclaim-expired-never-fetches", {"expired_after": True}, ("expired", "expired", False, 0, 1), "skip postclaim expiry"),
    ):
        state = tuple(base[i] if name not in () else base[i] for i in range(len(base)))
        values = list(base)
        for key, value in changes.items():
            index = ("status", "expired_before", "expired_after", "revoked_before", "revoked_after", "kind",
                     "connector", "payload_valid", "send_ok", "hash_ok", "account_match", "execute_kind", "conversation").index(key)
            values[index] = value
        yield from cases(CONSENT, expiry_fragments, approval_flow, (
            (name, tuple(values), expected, mutation),
        ), gap=900)
    for terminal in ("approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain"):
        values = list(base)
        values[0] = terminal
        yield from cases(CONSENT, ('const item = await deps.queue.claim(requestId, "approved", deps.now());',
                                   'if (!item) return { ok: false, reason: "not_pending" };'), approval_flow, (
            (f"consent-terminal-{terminal}-cannot-reclaim", tuple(values), ("not_pending", terminal, False, 0, 0), "reclaim terminal consent"),
        ), gap=240)
    data_fragments = ('if (!isDisclosurePayload(payload, item.scope))',
                      'await deps.queue.releaseApproval(requestId);',
                      'const receiptReady = await deps.queue.transition(requestId, "awaiting_receipt", now, {',
                      'await deps.send(item.conversation_id, text);',
                      'await deps.queue.transition(requestId, "completed", now, { outbox: undefined, outbox_at: undefined });')
    for name, idx, value, expected, mutation in (
        ("consent-data-missing-connector-releases-approval", 6, False, ("no_connector", "pending", False, 0, 0), "execute data without connector"),
        ("consent-data-malformed-payload-never-signed", 7, False, ("no_connector", "pending", False, 0, 0), "sign malformed disclosure"),
        ("consent-data-send-failure-keeps-persisted-outbox", 8, False, ("send_failed", "awaiting_receipt", True, 0, 0), "send before receipt persistence"),
        ("consent-data-success-clears-outbox", 8, True, ("ok", "completed", False, 1, 0), "send before receipt persistence"),
    ):
        values = list(base)
        values[idx] = value
        yield from cases(CONSENT, data_fragments, approval_flow, (
            (name, tuple(values), expected, mutation),
        ), gap=1300)
    action_base = ("pending", False, False, False, False, "action", True, True, True, True, True, "executed", "group")
    action_fragments = ('if (item.params_hash !== hashPayload(params)) return tampered();',
                        'if (boundAccount !== item.account_id) return tampered();',
                        'const claimed = await deps.queue.transition(item.request_id, "executing", now, {',
                        'receipt = await connector.execute(item.scope, params, {',
                        'receipt = normalizeConnectorReceipt(receipt);')
    for name, updates, expected, mutation in (
        ("consent-action-params-hash-mismatch-denied", {9: False}, ("params_tampered", "denied", False, 0, 0), "ignore params hash"),
        ("consent-action-account-mismatch-denied", {10: False}, ("params_tampered", "denied", False, 0, 0), "ignore account binding"),
        ("consent-action-missing-connector-never-executes", {6: False}, ("no_connector", "pending", False, 0, 0), "execute without connector"),
        ("consent-action-throw-becomes-uncertain-once", {11: "throw"}, ("ok", "uncertain", False, 1, 1), "retry execute after throw"),
        ("consent-action-executed-terminal-completed", {}, ("ok", "completed", False, 1, 1), "skip executing marker"),
        ("consent-action-local-source-closes-without-send", {12: ""}, ("ok", "completed", False, 0, 1), "skip executing marker"),
    ):
        values = list(action_base)
        for index, value in updates.items():
            values[index] = value
        yield from cases(CONSENT, action_fragments, approval_flow, (
            (name, tuple(values), expected, mutation),
        ), gap=1200)
    receipt_fragments = ('const malformed = { status: "uncertain" as const, summary: "connector_receipt_malformed" };',
                         'if (status !== "executed" && status !== "failed" && status !== "uncertain") return malformed;',
                         'if (record.external_id !== undefined && !validReceiptText(record.external_id, 200)) return malformed;',
                         'if (record.summary !== undefined && (!isBoundedText(record.summary, 500) || record.summary.length === 0)) return malformed;')
    for name, raw, expected in (
        ("consent-receipt-invalid-status-collapses", ("done", "g-1", "sent"), ("uncertain", None, "connector_receipt_malformed")),
        ("consent-receipt-control-external-collapses", ("executed", "g-1\u200b", "sent"), ("uncertain", None, "connector_receipt_malformed")),
        ("consent-receipt-long-summary-collapses", ("executed", "g-1", "x" * 501), ("uncertain", None, "connector_receipt_malformed")),
        ("consent-receipt-control-summary-collapses", ("executed", "g-1", "sent\u2028"), ("uncertain", None, "connector_receipt_malformed")),
        ("consent-receipt-empty-summary-collapses", ("executed", "g-1", ""), ("uncertain", None, "connector_receipt_malformed")),
        ("consent-receipt-valid-fields-preserved", ("failed", "g-1", "auth_required\nretry\tlater"), ("failed", "g-1", "auth_required\nretry\tlater")),
    ):
        yield from cases(CONSENT, receipt_fragments, normalize_receipt, (
            (name, raw, expected, "trust malformed receipt"),
        ), gap=500)
    resend_fragments = ('if ((item.resend_count ?? 0) >= MAX_RECEIPT_RESENDS)',
                        'return { ok: false, reason: "resend_cap" };',
                        'await deps.send(item.conversation_id, outbox);',
                        'await markDelivered();')
    resend_base = ("awaiting_receipt", True, 0, False, "group", True, "executed")
    for name, updates, expected, mutation in (
        ("receipt-resend-missing-outbox-closed", {1: False}, ("no_outbox", "awaiting_receipt", False, 0), "resend missing outbox"),
        ("receipt-resend-cap-ten-stops", {2: 10}, ("resend_cap", "awaiting_receipt", True, 0), "ignore receipt resend cap"),
        ("receipt-resend-revoked-requester-stops", {3: True}, ("requester_revoked", "awaiting_receipt", True, 0), "resend to revoked requester"),
        ("receipt-resend-send-failure-keeps-outbox", {5: False}, ("send_failed", "awaiting_receipt", True, 0), "drop failed resend outbox"),
        ("receipt-resend-executed-completes", {}, ("ok", "completed", False, 1), "retain delivered outbox"),
        ("receipt-resend-uncertain-remains-terminal", {0: "uncertain", 6: "uncertain"}, ("ok", "uncertain", False, 1), "flip uncertain terminal"),
        ("receipt-resend-local-source-closes-outbox", {4: ""}, ("ok", "completed", False, 0), "uncertain leaves local outbox"),
    ):
        values = list(resend_base)
        for index, value in updates.items():
            values[index] = value
        yield from cases(CONSENT, resend_fragments, resend_flow, (
            (name, tuple(values), expected, mutation),
        ), gap=1000)
    delay_fragments = ('const exponent = Math.max(0, Math.min(20, Math.floor(resendCount) - 1));',
                       'return Math.min(RECEIPT_RESEND_BASE_BACKOFF_MS * 2 ** exponent, RECEIPT_RESEND_MAX_BACKOFF_MS);')
    for count, expected, mutation in (
        (-2, 30_000, "drop exponent floor"),
        (0, 30_000, "drop exponent floor"),
        (1, 30_000, "drop exponent floor"),
        (2, 60_000, "drop exponent floor"),
        (3, 120_000, "drop exponent floor"),
        (5, 480_000, "drop exponent floor"),
        (6, 600_000, "omit receipt backoff ceiling"),
        (10, 600_000, "omit receipt backoff ceiling"),
        (20, 600_000, "omit receipt backoff ceiling"),
        (21, 600_000, "omit receipt backoff ceiling"),
        (22, 600_000, "omit exponent clamp"),
        (100, 600_000, "omit exponent clamp"),
        (2.9, 60_000, "drop exponent floor"),
    ):
        yield from cases(CONSENT, delay_fragments, lambda s, a, m: receipt_retry_delay(s, m), (
            (f"receipt-backoff-count-{str(count).replace('.', '_').replace('-', 'minus')}", count, expected, mutation),
        ), gap=240)


def sanitize_purpose(value, scope, mutation):
    if not isinstance(value, str):
        return str(value) if mutation == "stringify nonstring purpose" else ""
    if mutation == "keep purpose controls":
        cleaned = value
    else:
        cleaned = "".join(" " if _control(char, allow_joiners=False) else char for char in value)
    if mutation != "keep bare address":
        cleaned = re.sub(r"0x[0-9a-fA-F]{40}", "（已隐藏地址）", cleaned)
    trimmed_scope = scope.strip() if isinstance(scope, str) else ""
    if len(trimmed_scope) >= (1 if mutation == "hide short scope" else 4) and mutation != "keep raw scope in purpose":
        cleaned = cleaned.replace(trimmed_scope, "（已隐藏范围）")
    cleaned = re.sub(r" {2,}", " ", cleaned).strip()
    cap = 280 if mutation != "omit purpose cap" else utf16_len(cleaned)
    if utf16_len(cleaned) > cap:
        cleaned = truncate_utf16(cleaned, cap - 1) + "…"
    if not cleaned and mutation == "invent empty purpose":
        return "（已隐藏用途）"
    return cleaned


def humanize_expiry(expires_at, now_ms, mutation):
    if not expires_at:
        return "永不过期" if mutation == "invent expiry" else "只用这一次"
    try:
        ms = datetime.fromisoformat(expires_at.replace("Z", "+00:00")).timestamp() * 1000 - now_ms
        if not math.isfinite(ms):
            raise ValueError
    except Exception:
        return "永不过期" if mutation == "invent expiry" else "只用这一次"
    if ms <= 0:
        return "尚未过期" if mutation == "hide expired consent" else "已经过期了"
    if ms <= 60_000:
        return f"{math.ceil(ms / 60_000)} 分钟内有效" if mutation == "round once-only upward" else "只用这一次"
    if mutation == "treat timed expiry as once":
        return "只用这一次"
    if ms < 3_600_000:
        minutes = max(1, math.floor(ms / 60_000 + 0.5))
        if mutation == "round expiry downward":
            minutes = max(1, minutes - 1)
        return f"{minutes} 分钟内有效"
    hours = max(1, math.floor(ms / 3_600_000 + 0.5))
    if mutation == "round expiry downward":
        hours = max(1, hours - 1)
    return f"{hours} 小时内有效"


def bounded_visible(value, max_chars, mutation):
    if not isinstance(value, str):
        return str(value) if mutation == "stringify unsafe advanced value" else ""
    cleaned = value if mutation == "keep advanced controls" else "".join("�" if _control(char, allow_joiners=False) else char for char in value)
    cap = max_chars if mutation != "omit advanced cap" else len(cleaned)
    return truncate_utf16(cleaned, cap)


def consent_card_model(state, _action, mutation):
    scope, requester, rule, risk, status, source, purpose, expires_at = state
    safe_scope = bounded_visible(scope, 128, mutation)
    safe_requester = bounded_visible(requester, 128, mutation)
    safe_rule = None if rule is None else bounded_visible(rule, 256, mutation)
    translations = {
        "calendar.free_busy": ("low", "想看看你哪段时间有空（只看忙/闲，不看内容）"),
        "task.run": ("medium", "想领一个房间里交办的任务来做"),
        "gmail.send": ("high", "想代你发出一封邮件"),
        "email.receipt": ("low", "想把一封邮件的回执递给你看"),
    }
    fallback_risk, line = translations.get(safe_scope, ("high", "想做几件你还没见过的事，需要你先看清再决定"))
    risk_level = risk if risk in ("low", "medium", "high") else fallback_risk
    if mutation == "trust invalid risk":
        risk_level = risk
    if mutation == "ignore explicit risk":
        risk_level = fallback_risk
    sanitized = sanitize_purpose(purpose, scope, mutation)
    return (
        "trigger" if source == "trigger" else "envelope",
        line,
        (status == "approved" or mutation == "allow revoke terminal") and mutation != "hide approved revoke",
        risk_level,
        risk_level != "high",
        sanitized or "（没写用途）",
        humanize_expiry(expires_at, 1_000_000, mutation),
        safe_scope,
        safe_requester,
        safe_rule,
    )


def mask_secret(value, mutation):
    if not isinstance(value, str):
        return str(value) if mutation == "expose nonstring secret" else "••••••"
    clean = "".join("" if _control(char, allow_joiners=False) else char for char in value)
    if utf16_len(value) <= 8 or utf16_len(clean) <= 8:
        return clean if mutation == "expose short secret" else "••••••"
    if mutation == "expose full secret":
        return clean
    return f"{clean[:2]}••••••{clean[-2:]}（{utf16_len(value)} 字符，已掩码）"


def consent_card_cases():
    scope_fragments = ('const SCOPE_TRANSLATIONS: Record<string, ScopeTranslation> = {',
                       'const FALLBACK_TRANSLATION: ScopeTranslation = {',
                       'const translation = SCOPE_TRANSLATIONS[record.scope] ?? FALLBACK_TRANSLATION;',
                       'allowBulk: riskLevel !== "high",')
    base = ("gmail.send", "0x" + "2" * 40, None, None, "pending", "envelope", "代发周报", None)
    phrase_rows = []
    phrases = {
        "calendar.free_busy": "想看看你哪段时间有空（只看忙/闲，不看内容）",
        "task.run": "想领一个房间里交办的任务来做",
        "gmail.send": "想代你发出一封邮件",
        "email.receipt": "想把一封邮件的回执递给你看",
        "bank.transfer": "想做几件你还没见过的事，需要你先看清再决定",
    }
    for scope, phrase in phrases.items():
        risk = "high" if scope in ("gmail.send", "bank.transfer") else "medium" if scope == "task.run" else "low"
        allow = risk != "high"
        state = (scope, *base[1:])
        phrase_rows.append((f"consent-card-wants-{scope.replace('.', '-')}", state,
                            ("envelope", phrase, False, risk, allow, "代发周报", "只用这一次", scope, state[1], None), "trust invalid risk"))
    # Remove the compact duplicates by not yielding them further; yield exact phrase cases here.
    # (Python generators are lazy, but the loop above has already yielded five valid boundary cases.)
    for row in phrase_rows:
        yield from cases(CARD, scope_fragments, consent_card_model, (row,), gap=3200)
    for name, risk, expected_risk, mutation in (
        ("consent-card-explicit-low-risk-honored", "low", "low", "ignore explicit risk"),
        ("consent-card-explicit-medium-risk-honored", "medium", "medium", "ignore explicit risk"),
        ("consent-card-invalid-risk-falls-back-high", "none", "high", "trust invalid risk"),
    ):
        state = ("bank.transfer", *base[1:3], risk, *base[4:])
        yield from cases(CARD, ('function normalizeRisk(raw: unknown, fallback: ConsentRiskLevel): ConsentRiskLevel {',
                                'return raw === "low" || raw === "medium" || raw === "high" ? raw : fallback;'), consent_card_model, (
            (name, state, ("envelope", phrases["bank.transfer"], False, expected_risk, expected_risk != "high", "代发周报", "只用这一次", "bank.transfer", state[1], None), mutation),
        ), gap=180)
    for status in ("pending", "approved", "completed", "uncertain"):
        state = ("task.run", *base[1:4], status, *base[5:])
        revoke_mutation = "hide approved revoke" if status == "approved" else "allow revoke terminal"
        yield from cases(CARD, ('canRevoke: status === "approved",',), consent_card_model, (
            (f"consent-card-revoke-only-approved-{status}", state,
             ("envelope", phrases["task.run"], status == "approved", "medium", True, "代发周报", "只用这一次", "task.run", state[1], None),
             revoke_mutation),
        ), gap=80)
    for source in ("envelope", "trigger"):
        state = ("task.run", *base[1:5], source, *base[6:])
        yield from cases(CARD, ('const isTrigger = record.source === "trigger";',
                                'whoLabel: isTrigger ? "你设的自动提醒想请你拍板" : "房间里的一位助手想请你拍板",'), consent_card_model, (
            (f"consent-card-source-{source}-who-label", state,
             (source, phrases["task.run"], False, "medium", True, "代发周报", "只用这一次", "task.run", state[1], None),
             "trust invalid risk"),
        ), gap=180)
    expiry_fragments = ('if (!expiresAt) return "只用这一次";',
                        'if (ms <= 0) return "已经过期了";',
                        'if (ms <= 60_000) return "只用这一次";',
                        'if (ms < 3_600_000) return `${Math.max(1, Math.round(ms / 60_000))} 分钟内有效`;',
                        'return `${Math.max(1, Math.round(ms / 3_600_000))} 小时内有效`;')
    for name, value, now, expected, mutation in (
        ("consent-expiry-missing-once", None, 0, "只用这一次", "invent expiry"),
        ("consent-expiry-invalid-once", "not-a-date", 0, "只用这一次", "invent expiry"),
        ("consent-expiry-expired-honest", "1970-01-01T00:00:00Z", 1_000_000, "已经过期了", "hide expired consent"),
        ("consent-expiry-60s-once", "1970-01-01T00:17:20Z", 1_000_000, "只用这一次", "round once-only upward"),
        ("consent-expiry-61s-minutes", "1970-01-01T00:17:41Z", 1_000_000, "1 分钟内有效", "treat timed expiry as once"),
        ("consent-expiry-rounds-minutes", "1970-01-01T00:19:10Z", 1_000_000, "3 分钟内有效", "round expiry downward"),
        ("consent-expiry-hours", "1970-01-01T02:16:40Z", 1_000_000, "2 小时内有效", "round expiry downward"),
    ):
        yield from cases(CARD, expiry_fragments, lambda s, a, m: humanize_expiry(s[0], s[1], m), (
            (name, (value, now), expected, mutation),
        ), gap=500)
    purpose_fragments = ('let cleaned = rawPurpose.replace(CONTROL_CHARS_RE, " ").replace(BARE_ADDRESS_RE, "（已隐藏地址）");',
                         'if (scope.length >= 4) cleaned = cleaned.split(scope).join("（已隐藏范围）");',
                         'if (cleaned.length > PURPOSE_MAX_CHARS) cleaned = `${cleaned.slice(0, PURPOSE_MAX_CHARS - 1)}…`;',
                         'return cleaned;')
    address = "0x" + "a" * 40
    for name, value, scope, expected, mutation in (
        ("consent-purpose-control-becomes-space", "a\u2028b", "task.run", "a b", "keep purpose controls"),
        ("consent-purpose-address-hidden", f"pay {address}", "task.run", "pay （已隐藏地址）", "keep bare address"),
        ("consent-purpose-scope-hidden", "need task.run now", "task.run", "need （已隐藏范围） now", "keep raw scope in purpose"),
        ("consent-purpose-short-scope-not-hidden", "need run now", "run", "need run now", "hide short scope"),
        ("consent-purpose-empty-label", "", "task.run", "", "invent empty purpose"),
        ("consent-purpose-280-cap", "a" * 278 + "😀b", "task.run", "a" * 278 + "…", "omit purpose cap"),
    ):
        yield from cases(CARD, purpose_fragments, lambda s, a, m: sanitize_purpose(s[0], s[1], m), (
            (name, (value, scope), expected, mutation),
        ), gap=600)
    advanced_fragments = ('scope: boundedVisibleAdvancedText(record.scope, 128),',
                          'requester: boundedVisibleAdvancedText(record.requester, 128),',
                          'rule_hit: record.rule_hit === undefined ? undefined : boundedVisibleAdvancedText(record.rule_hit, 256),',
                          'cleaned = value.replace(CONTROL_CHARS_RE, "�");')
    for name, value, cap, expected, mutation in (
        ("consent-advanced-control-replaced", "ab\u200bcd", 128, "ab�cd", "keep advanced controls"),
        ("consent-advanced-scope-128-cap", "x" * 129, 128, "x" * 128, "omit advanced cap"),
        ("consent-advanced-rule-256-cap", "x" * 257, 256, "x" * 256, "omit advanced cap"),
        ("consent-advanced-nonstring-empty", None, 128, "", "stringify unsafe advanced value"),
    ):
        yield from cases(CARD, advanced_fragments, lambda s, a, m: bounded_visible(s[0], s[1], m), (
            (name, (value, cap), expected, mutation),
        ), gap=1800)
    mask_fragments = ('const clean = value.replace(CONTROL_CHARS_RE, "");',
                      'if (value.length <= 8) return "••••••";',
                      'if (clean.length <= 8) return "••••••";',
                      'return `${head}••••••${tail}（${value.length} 字符，已掩码）`;')
    for name, value, expected, mutation in (
        ("consent-secret-short-fully-masked", "abcdefgh", "••••••", "expose short secret"),
        ("consent-secret-control-short-fully-masked", "abcd\u200b\u200b\u200b\u200b\u200b", "••••••", "expose short secret"),
        ("consent-secret-normal-head-tail-only", "abcdefgh12345", "ab••••••45（13 字符，已掩码）", "expose full secret"),
        ("consent-secret-nonstring-masked", None, "••••••", "expose nonstring secret"),
    ):
        yield from cases(CARD, mask_fragments, lambda s, a, m: mask_secret(s, m), (
            (name, value, expected, mutation),
        ), gap=350)


ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})$")


def strict_iso_ms(value):
    if not isinstance(value, str) or len(value) > 64:
        return None
    match = ISO_RE.match(value)
    if not match:
        return None
    year, month, day, hour, minute, second = map(int, match.groups()[:6])
    fraction = match.group(7) or ""
    zone = match.group(8)
    if hour > 23 or minute > 59 or second > 59:
        return None
    if zone != "Z":
        zh, zm = map(int, zone[1:].split(":"))
        if zh > 23 or zm > 59:
            return None
    fraction_ms = int((fraction + "000")[:3]) if fraction else 0
    try:
        base = datetime(year, month, day, hour, minute, second, fraction_ms * 1000, tzinfo=timezone.utc)
    except ValueError:
        return None
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    delta = base - epoch
    ms = delta.days * 86_400_000 + delta.seconds * 1000 + delta.microseconds // 1000
    if zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        ms -= sign * (zh * 60 + zm) * 60_000
    return ms


def calendar_event_valid(state, _action, mutation):
    keys, start, end, title, notes, attendees = state
    if mutation == "allow calendar extra keys":
        keys = tuple(key for key in keys if key != "extra")
    if any(key not in ("start", "end", "title", "notes", "attendees") for key in keys):
        return False
    if not isinstance(start, str) or not isinstance(end, str):
        return False
    start_ms = strict_iso_ms(start)
    end_ms = strict_iso_ms(end)
    if mutation == "accept rollover date" and start == "2026-02-31T09:00:00.000Z":
        return True
    if start_ms is None or end_ms is None:
        return mutation == "accept invalid calendar date"
    if end_ms <= start_ms and mutation != "allow nonpositive calendar duration":
        return False
    def text_ok(value, cap, control_mutation, cap_mutation):
        if value is None:
            return True
        if not isinstance(value, str):
            return False
        effective_cap = cap - 1 if mutation == cap_mutation else cap
        if utf16_len(value) > effective_cap and mutation != cap_mutation.replace("shift", "omit"):
            return False
        if any(_control(c) for c in value) and mutation != control_mutation:
            return False
        return True
    if not text_ok(title, 200, "allow calendar control title", "shift calendar title cap"):
        return False
    if not text_ok(notes, 500, "allow calendar control notes", "shift calendar notes cap"):
        return False
    if attendees is not None:
        max_count = 19 if mutation == "shift attendee count cap" else 20
        if len(attendees) > max_count and mutation != "omit attendee count cap":
            return False
        for attendee in attendees:
            if not isinstance(attendee, str) or len(attendee) == 0:
                if mutation != "allow empty attendee":
                    return False
                continue
            effective = 253 if mutation == "shift attendee text cap" else 254
            if utf16_len(attendee) > effective and mutation != "omit attendee text cap":
                return False
            if any(_control(c) for c in attendee) and mutation != "allow attendee control":
                return False
    if mutation == "reject valid calendar shape":
        return False
    return True


def free_busy_model(state, _action, mutation):
    events, range_ok, from_ms, to_ms = state
    if events is None:
        return () if mutation == "accept nonarray events" else "invalid_calendar_events"
    if not range_ok:
        return "accepted" if mutation == "accept invalid range" else "invalid_calendar_range"
    windows = []
    for start_ms, end_ms in events:
        if start_ms is None or end_ms is None:
            if mutation == "accept invalid event timestamp":
                windows.append((from_ms, to_ms))
            continue
        if start_ms < to_ms and end_ms > from_ms and (start_ms < end_ms or mutation == "include invalid duration"):
            windows.append((start_ms, end_ms))
    cap = len(windows) if mutation == "omit busy slot cap" else 1023 if mutation == "lower busy slot cap" else 1024
    if len(windows) > cap:
        return "calendar_busy_overflow"
    busy = []
    for start_ms, end_ms in windows:
        if mutation == "omit freebusy clamping":
            busy.append((start_ms, end_ms))
        else:
            busy.append((max(start_ms, from_ms), min(end_ms, to_ms)))
    busy.sort()
    if mutation == "expose calendar metadata":
        return tuple((*row, "private") for row in busy)
    return tuple(busy)


def calendar_cases():
    event_fragments = ('if (!Object.keys(record).every((key) => key === "start" || key === "end" || key === "title" || key === "notes" || key === "attendees")) return false;',
                       'if (start === null || end === null || end <= start) return false;',
                       'if (!validCalendarText(record.title, CALENDAR_TITLE_MAX_CHARS) || !validCalendarText(record.notes, CALENDAR_NOTES_MAX_CHARS)) return false;',
                       'record.attendees.length > CALENDAR_ATTENDEES_MAX_COUNT')
    base_keys = ("start", "end", "title", "notes", "attendees")
    valid_start = "2026-12-01T09:00:00.000Z"
    valid_end = "2026-12-01T10:00:00.000Z"
    rows = []
    def add(name, state, expected, mutation):
        rows.append((name, state, expected, mutation))
    add("calendar-extra-key-rejected", (base_keys + ("extra",), valid_start, valid_end, "ok", None, ()), False, "allow calendar extra keys")
    add("calendar-us-date-rejected", (base_keys, "12/01/2026", valid_end, "ok", None, ()), False, "accept invalid calendar date")
    add("calendar-space-date-rejected", (base_keys, "2026-12-01 09:00:00Z", valid_end, "ok", None, ()), False, "accept invalid calendar date")
    add("calendar-rollover-date-rejected", (base_keys, "2026-02-31T09:00:00.000Z", "2026-03-01T10:00:00.000Z", "ok", None, ()), False, "accept rollover date")
    add("calendar-control-suffix-rejected", (base_keys, valid_start + "\u200b", valid_end, "ok", None, ()), False, "accept invalid calendar date")
    add("calendar-equal-timestamps-rejected", (base_keys, valid_start, valid_start, "ok", None, ()), False, "allow nonpositive calendar duration")
    add("calendar-reversed-timestamps-rejected", (base_keys, valid_end, valid_start, "ok", None, ()), False, "allow nonpositive calendar duration")
    add("calendar-title-200-exact", (base_keys, valid_start, valid_end, "x" * 200, None, ()), True, "shift calendar title cap")
    add("calendar-title-201-rejected", (base_keys, valid_start, valid_end, "x" * 201, None, ()), False, "omit calendar title cap")
    add("calendar-title-control-rejected", (base_keys, valid_start, valid_end, "x\u200by", None, ()), False, "allow calendar control title")
    add("calendar-notes-500-exact", (base_keys, valid_start, valid_end, "ok", "x" * 500, ()), True, "shift calendar notes cap")
    add("calendar-notes-501-rejected", (base_keys, valid_start, valid_end, "ok", "x" * 501, ()), False, "omit calendar notes cap")
    add("calendar-attendees-20-exact", (base_keys, valid_start, valid_end, "ok", None, ("a",) * 20), True, "shift attendee count cap")
    add("calendar-attendees-21-rejected", (base_keys, valid_start, valid_end, "ok", None, ("a",) * 21), False, "omit attendee count cap")
    add("calendar-attendee-empty-rejected", (base_keys, valid_start, valid_end, "ok", None, ("",)), False, "allow empty attendee")
    add("calendar-attendee-254-exact", (base_keys, valid_start, valid_end, "ok", None, ("a" * 254,)), True, "shift attendee text cap")
    add("calendar-attendee-255-rejected", (base_keys, valid_start, valid_end, "ok", None, ("a" * 255,)), False, "omit attendee text cap")
    add("calendar-attendee-control-rejected", (base_keys, valid_start, valid_end, "ok", None, ("a\u200b",)), False, "allow attendee control")
    add("calendar-offset-zone-accepted", (base_keys, "2026-12-01T09:00:00+08:00", "2026-12-01T10:00:00+08:00", "ok", None, ()), True, "reject valid calendar shape")
    yield from cases(CALENDAR, event_fragments, calendar_event_valid, tuple(rows), gap=700)
    free_fragments = ('if (!Array.isArray(events)) throw new Error("invalid_calendar_events");',
                      'if (!isDateRange(range)) throw new Error("invalid_calendar_range");',
                      '.filter((x) => Number.isFinite(x.s) && Number.isFinite(x.e) && x.s < to && x.e > from)',
                      '.filter((x) => x.s < x.e);',
                      'if (overlapping.length > MAX_BUSY_SLOTS) throw new Error("calendar_busy_overflow");',
                      'Math.max(x.s, from)', 'Math.min(x.e, to)')
    window = (10, 20)
    for name, state, expected, mutation in (
        ("freebusy-nonarray-events-rejected", (None, True, 0, 100), "invalid_calendar_events", "accept nonarray events"),
        ("freebusy-invalid-range-rejected", ((window,), False, 0, 100), "invalid_calendar_range", "accept invalid range"),
        ("freebusy-invalid-timestamps-excluded", (((None, 20),), True, 0, 100), (), "accept invalid event timestamp"),
        ("freebusy-zero-duration-excluded", (((10, 10),), True, 0, 100), (), "include invalid duration"),
        ("freebusy-reversed-duration-excluded", (((20, 10),), True, 0, 100), (), "include invalid duration"),
        ("freebusy-clamps-start-inside-window", (((5, 15),), True, 10, 20), ((10, 15),), "omit freebusy clamping"),
        ("freebusy-clamps-end-inside-window", (((15, 25),), True, 10, 20), ((15, 20),), "omit freebusy clamping"),
        ("freebusy-spans-entire-window", (((5, 25),), True, 10, 20), ((10, 20),), "omit freebusy clamping"),
        ("freebusy-sorted-by-start", (((15, 16), (11, 12)), True, 10, 20), ((11, 12), (15, 16)), "expose calendar metadata"),
        ("freebusy-overflow-1025-rejected", (tuple((1, 2) for _ in range(1025)), True, 0, 100), "calendar_busy_overflow", "omit busy slot cap"),
        ("freebusy-1024-exact-accepted", (tuple((1, 2) for _ in range(1024)), True, 0, 100), tuple((1, 2) for _ in range(1024)), "lower busy slot cap"),
        ("freebusy-metadata-not-emitted", (((10, 20),), True, 10, 20), ((10, 20),), "expose calendar metadata"),
    ):
        yield from cases(CALENDAR, free_fragments, free_busy_model, (
            (name, state, expected, mutation),
        ), gap=1000)


def checkpoint_valid(state, _action, mutation):
    room, stream, head_seq, head_hash, count, timestamp, now_valid = state
    def text_ok(value, cap, mutation_name):
        if not isinstance(value, str) or len(value) == 0:
            return mutation == mutation_name
        effective = cap + 1 if mutation == f"shift {mutation_name}" else cap
        return utf16_len(value) <= effective and (mutation == "allow checkpoint controls" or not any(_control(c, allow_joiners=False) for c in value))
    if not text_ok(room, 36, "room"): return False
    if not text_ok(stream, 64, "stream"): return False
    int_max = 2_147_483_647
    for value, name in ((head_seq, "head seq"), (count, "entry count")):
        if not isinstance(value, int) or isinstance(value, bool):
            return mutation == f"accept noninteger {name}"
        upper = int_max - 1 if mutation == f"shift {name} ceiling" else int_max
        if value < 0 or value > upper:
            return mutation == f"accept out of range {name}"
    if not re.fullmatch(r"[0-9a-f]{64}", head_hash or "") and mutation != "accept uppercase checkpoint hash":
        return False
    if strict_iso_ms(timestamp) is None and mutation != "accept invalid checkpoint timestamp":
        return False
    if not now_valid and mutation != "accept invalid checkpoint now":
        return False
    return True


def safe_activity_model(state, _action, mutation):
    keys, actor_kind, lengths, control_field, subject_null, now_valid = state
    forbidden = {"payload", "payload_hash", "content", "params", "params_hash", "digest", "body", "to", "from", "cc", "bcc", "subject", "text", "html", "recipients", "raw", "message"}
    if any(key in forbidden for key in keys) and mutation != "allow forbidden activity key":
        return "forbidden"
    if actor_kind not in ("human", "agent", "helper", "system") and mutation != "allow unknown actor kind":
        return "actor_kind"
    if not now_valid and mutation != "allow invalid activity date":
        return "created_at"
    caps = {"id": 36, "room_id": 36, "actor_id": 128, "kind": 48, "subject_id": 64, "status": 24}
    for field, length in lengths:
        cap = caps[field] - 1 if mutation == f"lower {field} cap" else caps[field]
        if length == 0 and mutation != f"allow empty {field}":
            return field
        if length > cap and mutation != f"raise {field} cap":
            return field
    if control_field and mutation != "allow activity control text":
        return control_field
    return "event"


def activity_query_model(state, _action, mutation):
    entries, actor, kinds, statuses, since, until, limit = state
    if since is not None and until is not None and since > until and mutation != "allow inverted activity time range":
        return "invalid_time_range"
    if actor is not None:
        if not isinstance(actor, str) or len(actor) == 0 or len(actor) > 128 or any(_control(c, allow_joiners=False) for c in actor):
            return "actor accepted" if mutation == "allow invalid actor" else "invalid_actor"
    closed_kinds = {"request_sent", "consent_approved", "send_failed", "action_finished", "pointer_beacon_applied"}
    closed_statuses = {"pending", "ok", "denied", "failed", "expired", "uncertain"}
    for values, closed in ((kinds, closed_kinds), (statuses, closed_statuses)):
        if values is not None:
            if len(values) > 32 and mutation != "allow activity filter overflow":
                return "invalid_activity_filter"
            if any(value not in closed for value in values) and mutation != "allow unknown activity filter":
                return "invalid_activity_filter"
    if limit is not None and (not isinstance(limit, int) or limit < 0 or limit > 5000):
        return "limit accepted" if mutation == "allow invalid activity limit" else "invalid_limit"
    matched = []
    for entry_id, peer, sender, kind, at in entries:
        if actor and peer.lower() != actor.lower() and sender.lower() != actor.lower():
            continue
        if kinds is not None and kind not in kinds:
            continue
        status = {"request_sent": "ok", "consent_approved": "ok", "send_failed": "failed", "action_finished": "ok", "pointer_beacon_applied": "ok"}[kind]
        if statuses is not None and status not in statuses:
            continue
        if since is not None and at < since:
            continue
        if until is not None and at > until:
            continue
        matched.append(entry_id)
    if mutation == "drop zero limit" and limit == 0:
        limit = None
    if limit is not None and len(matched) > limit and mutation != "drop latest slice":
        matched = matched[len(matched) - limit:]
    if mutation == "reverse limited activity order":
        matched.reverse()
    return tuple(matched), len(entries)


def activity_cases():
    checkpoint_fragments = ('checkpointTextValid(input.room_id, 36)',
                            'checkpointTextValid(input.stream_id, 64)',
                            'checkpointIntegerValid(input.head_seq)',
                            '/^[0-9a-f]{64}$/.test(input.head_hash)',
                            'checkpointTimestampValid(v.created_at)')
    base = ("room", "stream", 1, "a" * 64, 1, "2026-12-01T00:00:00Z", True)
    for name, index, value, expected, mutation in (
        ("checkpoint-room-empty-rejected", 0, "", False, "room"),
        ("checkpoint-room-37-rejected", 0, "x" * 37, False, "shift room"),
        ("checkpoint-room-control-rejected", 0, "room\u200b", False, "allow checkpoint controls"),
        ("checkpoint-stream-65-rejected", 1, "x" * 65, False, "shift stream"),
        ("checkpoint-head-negative-rejected", 2, -1, False, "accept out of range head seq"),
        ("checkpoint-head-noninteger-rejected", 2, 1.5, False, "accept noninteger head seq"),
        ("checkpoint-head-int-max-exact", 2, 2_147_483_647, True, "shift head seq ceiling"),
        ("checkpoint-head-int-overflow-rejected", 2, 2_147_483_648, False, "accept out of range head seq"),
        ("checkpoint-entry-negative-rejected", 4, -1, False, "accept out of range entry count"),
        ("checkpoint-entry-int-max-exact", 4, 2_147_483_647, True, "shift entry count ceiling"),
        ("checkpoint-hash-uppercase-rejected", 3, "A" * 64, False, "accept uppercase checkpoint hash"),
        ("checkpoint-hash-short-rejected", 3, "a" * 63, False, "accept uppercase checkpoint hash"),
        ("checkpoint-rollover-time-rejected", 5, "2026-02-31T00:00:00Z", False, "accept invalid checkpoint timestamp"),
        ("checkpoint-invalid-now-rejected", 6, False, False, "accept invalid checkpoint now"),
    ):
        values = list(base)
        values[index] = value
        yield from cases(ACTIVITY, checkpoint_fragments, checkpoint_valid, (
            (name, tuple(values), expected, mutation),
        ), gap=5200)
    safe_fragments = ('const FORBIDDEN_ACTIVITY_KEYS = new Set([',
                      'if (FORBIDDEN_ACTIVITY_KEYS.has(key))',
                      'if (!ACTOR_KINDS.has(input.actor_kind))',
                      'assertHubSafeActivityBounds(event);')
    base_lengths = (("id", 36), ("room_id", 36), ("actor_id", 128), ("kind", 48), ("subject_id", 64), ("status", 24))
    for key in ("payload", "content", "params", "body", "text", "message"):
        state = ((key,), "agent", base_lengths, None, False, True)
        yield from cases(ACTIVITY, safe_fragments, safe_activity_model, (
            (f"activity-forbidden-key-{key}-rejected", state, "forbidden", "allow forbidden activity key"),
        ), gap=1200)
    for actor in ("owner", "robot", ""):
        state = ((), actor, base_lengths, None, False, True)
        yield from cases(ACTIVITY, safe_fragments, safe_activity_model, (
            (f"activity-actor-{actor or 'empty'}-rejected", state, "actor_kind", "allow unknown actor kind"),
        ), gap=1200)
    for field, cap in base_lengths:
        state = ((), "agent", tuple((f, cap + 1) if f == field else (f, l) for f, l in base_lengths), None, False, True)
        yield from cases(ACTIVITY, safe_fragments, safe_activity_model, (
            (f"activity-{field}-{cap + 1}-rejected", state, field, f"raise {field} cap"),
        ), gap=1200)
        exact = ((), "agent", base_lengths, None, False, True)
    yield from cases(ACTIVITY, safe_fragments, safe_activity_model, (
        ("activity-exact-caps-accepted", exact, "event", "lower id cap"),
        ("activity-control-kind-rejected", ((), "agent", base_lengths, "kind", False, True), "kind", "allow activity control text"),
        ("activity-invalid-date-rejected", ((), "agent", base_lengths, None, False, False), "created_at", "allow invalid activity date"),
    ), gap=1200)
    query_fragments = ('if (sinceMs !== undefined && untilMs !== undefined && sinceMs > untilMs) throw new Error("invalid_time_range");',
                       'throw new Error("invalid_actor");',
                       'throw new Error("invalid_activity_filter");',
                       'throw new Error("invalid_limit");',
                       'matched = matched.slice(matched.length - filter.limit);')
    entries = (
        ("e1", "0xaaa", "sys", "request_sent", 10),
        ("e2", "0xbbb", "sys", "send_failed", 20),
        ("e3", "0xaaa", "sys", "consent_approved", 30),
    )
    query_base = (entries, None, None, None, None, None, None)
    for name, updates, expected, mutation in (
        ("activity-query-inverted-time-rejected", {4: 20, 5: 10}, "invalid_time_range", "allow inverted activity time range"),
        ("activity-query-control-actor-rejected", {1: "0xaaa\u200b"}, "invalid_actor", "allow invalid actor"),
        ("activity-query-unknown-kind-rejected", {2: ("request_sent", "bogus")}, "invalid_activity_filter", "allow unknown activity filter"),
        ("activity-query-unknown-status-rejected", {3: ("ok", "bogus")}, "invalid_activity_filter", "allow unknown activity filter"),
        ("activity-query-33-kinds-rejected", {2: tuple(["request_sent"] * 33)}, "invalid_activity_filter", "allow activity filter overflow"),
        ("activity-query-limit-negative-rejected", {6: -1}, "invalid_limit", "allow invalid activity limit"),
        ("activity-query-limit-5001-rejected", {6: 5001}, "invalid_limit", "allow invalid activity limit"),
        ("activity-query-limit-zero-empty", {6: 0}, ((), 3), "drop zero limit"),
        ("activity-query-actor-case-insensitive", {1: "0XAAA"}, (("e1", "e3"), 3), "reverse limited activity order"),
        ("activity-query-inclusive-time-range", {4: 10, 5: 20}, (("e1", "e2"), 3), "reverse limited activity order"),
        ("activity-query-limit-one-keeps-latest-order", {6: 1}, (("e3",), 3), "drop latest slice"),
    ):
        values = list(query_base)
        for index, value in updates.items():
            values[index] = value
        yield from cases(ACTIVITY, query_fragments, activity_query_model, (
            (name, tuple(values), expected, mutation),
        ), gap=1600)


def printable_ascii(value, max_len, mutation):
    if mutation == "shift ascii key cap":
        max_len -= 1
    if not isinstance(value, str):
        return mutation == "accept nonstring api key"
    if len(value) > max_len and mutation != "omit ascii key cap":
        return False
    return bool(re.fullmatch(r"[\x21-\x7e]+", value)) or mutation == "accept whitespace api key"


def model_prompt_valid(value, mutation):
    if not isinstance(value, str) or len(value) == 0:
        return mutation == "accept empty model prompt"
    cap = 64 * 1024
    if mutation == "shift model prompt cap":
        cap -= 1
    if len(value.encode("utf-8")) > cap and mutation != "omit model prompt cap":
        return False
    if mutation == "reject ordinary whitespace" and any(c in "\t\n\r" for c in value):
        return False
    if any(_control(c) for c in value if c not in "\t\n\r") and mutation != "allow invisible model prompt":
        return False
    return True


def model_response_model(state, _action, mutation):
    status, body_kind, text = state
    if status != 200:
        if mutation == "read failed model response":
            return ("read", status)
        return ("closed", status)
    if body_kind == "too_large":
        return ("parse failed", status) if mutation == "swallow oversized response" else ("too large", status)
    if body_kind == "invalid_json":
        return ("unparseable", status) if mutation == "swallow parse failure" else ("parse failed", status)
    if body_kind != "json" or text is None:
        return ("accepted", status) if mutation == "accept missing model text" else ("missing text", status)
    cleaned = text if mutation == "keep model response controls" else strip_invisible(text)
    if mutation != "omit model response byte cap":
        cleaned = utf8_truncate(cleaned, 64 * 1024)
    return ("text", len(cleaned.encode("utf-8")), cleaned[:12])


def model_owner_cases():
    key_fragments = ('if (!isPrintableAsciiText(input.apiKey, 4096)) throw new Error("invalid_model_api_key");',)
    for name, value, expected, mutation in (
        ("model-key-empty-rejected", "", False, "accept whitespace api key"),
        ("model-key-space-rejected", "key key", False, "accept whitespace api key"),
        ("model-key-newline-rejected", "key\nkey", False, "accept whitespace api key"),
        ("model-key-unicode-rejected", "key密", False, "accept whitespace api key"),
        ("model-key-4096-exact", "a" * 4096, True, "shift ascii key cap"),
        ("model-key-4097-rejected", "a" * 4097, False, "omit ascii key cap"),
    ):
        yield from cases(COMPLETE, key_fragments, lambda s, a, m: printable_ascii(s, 4096, m), (
            (name, value, expected, mutation),
        ), gap=100)
    prompt_fragments = ('typeof prompt === "string" &&',
                        'prompt.length > 0 &&',
                        'Buffer.byteLength(prompt, "utf8") <= MAX_MODEL_PROMPT_BYTES &&',
                        '!hasInvisibleUnicodeControlText(prompt, { allowJoiners: true })')
    for name, value, expected, mutation in (
        ("model-prompt-empty-rejected", "", False, "accept empty model prompt"),
        ("model-prompt-control-rejected", "answer\u200bnow", False, "allow invisible model prompt"),
        ("model-prompt-tab-newline-accepted", "answer\n\tnow", True, "reject ordinary whitespace"),
        ("model-prompt-64k-exact", "a" * (64 * 1024), True, "shift model prompt cap"),
        ("model-prompt-64k-plus-one", "a" * (64 * 1024 + 1), False, "omit model prompt cap"),
    ):
        yield from cases(COMPLETE, prompt_fragments, lambda s, a, m: model_prompt_valid(s, m), (
            (name, value, expected, mutation),
        ), gap=320)
    response_fragments = ('redirect: "error"',
                          'if (!res.ok) {',
                          'await closeResponseBody(res);',
                          'if (!data || typeof data.text !== "string")',
                          'data.text = stripInvisibleUnicodeControlText(data.text, { allowJoiners: true });',
                          'return truncateUtf8Bytes(data.text);')
    noisy = "done\u200b" + "x" * 70_000
    for name, state, expected, mutation in (
        ("model-401-body-closed-before-throw", (401, "json", "unused"), ("closed", 401), "read failed model response"),
        ("model-500-body-closed-before-throw", (500, "json", "unused"), ("closed", 500), "read failed model response"),
        ("model-oversized-response-propagates", (200, "too_large", None), ("too large", 200), "swallow oversized response"),
        ("model-invalid-json-normalized", (200, "invalid_json", None), ("parse failed", 200), "swallow parse failure"),
        ("model-missing-text-rejected", (200, "json", None), ("missing text", 200), "accept missing model text"),
        ("model-response-controls-stripped", (200, "json", "done\u200b\n\tok"), ("text", 8, "done\n\tok"), "keep model response controls"),
        ("model-response-64k-capped", (200, "json", noisy), ("text", 64 * 1024, "donexxxxxxxx"), "omit model response byte cap"),
    ):
        yield from cases(COMPLETE, response_fragments, model_response_model, (
            (name, state, expected, mutation),
        ), gap=900)
    note_fragments = ('turnsSeen: boundedTurnsSeen(rawInput?.turnsSeen),',
                      'action: OWNER_NOTE_ACTIONS.includes(String(rawInput?.action)) ? rawInput.action : "silent",',
                      'blockReason: rawInput?.blockReason == null ? null : cleanDisplayName(rawInput.blockReason, OWNER_NOTE_REASON_MAX_CHARS),',
                      'if (typeof note.action !== "string" || !OWNER_NOTE_ACTIONS.includes(note.action)) note.action = "silent";')
    for action in ("sent", "blocked", "silent", "guard"):
        action_mutation = "drop silent enum" if action == "silent" else "drop valid action enum"
        yield from cases(OWNER_NOTE, note_fragments, lambda s, a, m: owner_note_model(s, a, m), (
            (f"owner-note-action-{action}-accepted", (action, 1, "reason", "Codex"), (action, 1, "reason" if action == "blocked" else None, "Codex"), action_mutation),
        ), gap=450)
    for name, action in ("owner-note-object-action-silent", object()), ("owner-note-wrapper-action-silent", "blocked-object"), ("owner-note-bogus-action-silent", "bogus"):
        yield from cases(OWNER_NOTE, note_fragments, lambda s, a, m: owner_note_model(s, a, m), (
            (name, (action, 1, "reason", "Codex"), ("silent", 1, None, "Codex"), "trust object action"),
        ), gap=450)
    for value, expected, mutation in (
        (-1, 0, "trust invalid turns"),
        (0.9, 0, "trust invalid turns"),
        (2.9, 2, "trust invalid turns"),
        (float("nan"), 0, "trust invalid turns"),
        (float("inf"), 0, "trust invalid turns"),
        (2**53 + 1, 2**53 - 1, "trust invalid turns"),
    ):
        label = str(value).replace("-", "minus").replace(".", "_")
        yield from cases(OWNER_NOTE, note_fragments, lambda s, a, m: owner_note_model(s, a, m), (
            (f"owner-note-turns-{label}-bounded", ("guard", value, None, "Codex"), ("guard", expected, None, "Codex"), mutation),
        ), gap=450)
    for name, state, expected, mutation in (
        ("owner-note-nonblocked-drops-reason", ("sent", 2, "reason", "Codex"), ("sent", 2, None, "Codex"), "keep reason outside blocked"),
        ("owner-note-blocked-null-reason-preserved", ("blocked", 2, None, "Codex"), ("blocked", 2, None, "Codex"), "drop blocked null reason"),
        ("owner-note-control-reason-cleaned", ("blocked", 2, "bad\u200breason", "Codex"), ("blocked", 2, "bad reason", "Codex"), "keep reason controls"),
        ("owner-note-empty-name-fallback", ("guard", 2, None, ""), ("guard", 2, None, "member"), "allow empty owner name"),
        ("owner-note-name-128-cap", ("guard", 2, None, "a" * 129), ("guard", 2, None, "a" * 128), "omit owner name cap"),
    ):
        yield from cases(OWNER_NOTE, note_fragments, owner_note_model, (
            (name, state, expected, mutation),
        ), gap=450)


def clean_display_name(value, max_chars):
    if not isinstance(value, str):
        return None
    printable = []
    for char in unicodedata.normalize("NFKC", value):
        if unicodedata.category(char).startswith("C") or unicodedata.category(char) in {"Zl", "Zp"}:
            printable.append(" ")
        else:
            printable.append(char)
    cleaned = re.sub(r"\s+", " ", "".join(printable)).strip()
    if not cleaned:
        return None
    return "".join(list(cleaned)[:max_chars])


def owner_note_model(state, _action, mutation):
    action, turns, reason, name = state
    valid_action = action in ("sent", "blocked", "silent", "guard")
    if not valid_action:
        action = action if mutation == "trust object action" else "silent"
    elif mutation == "drop valid action enum":
        action = "silent"
    elif mutation == "drop silent enum" and action == "silent":
        action = "guard"
    if not isinstance(turns, (int, float)) or isinstance(turns, bool) or not math.isfinite(turns):
        bounded_turns = turns if mutation == "trust invalid turns" else 0
    else:
        bounded_turns = math.floor(turns)
        bounded_turns = max(0, min(2**53 - 1, bounded_turns))
        if mutation == "trust invalid turns":
            bounded_turns = turns
    if not isinstance(name, str):
        clean_name = "member"
    else:
        clean_name = clean_display_name(name, 128 if mutation != "omit owner name cap" else max(1, len(name))) or ""
        if not clean_name:
            clean_name = "" if mutation == "allow empty owner name" else "member"
    if reason is None:
        clean_reason = None
    else:
        clean_reason = str(reason) if mutation == "keep reason controls" else (clean_display_name(str(reason), 160 if mutation != "omit owner reason cap" else max(1, len(str(reason)))) or "")
    if action != "blocked" and mutation != "keep reason outside blocked":
        clean_reason = None
    if action == "blocked" and reason is None and mutation == "drop blocked null reason":
        clean_reason = "missing"
    return action, bounded_turns, clean_reason, clean_name


MESSAGE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def pointer_build_model(state, _action, mutation):
    kind, message_id, glyph, seq, recipient, request_id = state
    if kind not in ("reaction", "room_pin", "room_unpin"):
        return "built" if mutation == "accept bad pointer kind" else "pointer_beacon_bad_kind"
    message_id_text = message_id if isinstance(message_id, str) else ""
    message_cap = 127 if mutation == "lower message id cap" else 128
    message_shape_ok = bool(MESSAGE_ID_RE.fullmatch(message_id_text)) if mutation != "omit message id cap" else bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", message_id_text))
    if (not message_shape_ok or len(message_id_text) > message_cap) and mutation != "accept bad message id":
        return "pointer_beacon_bad_message_id"
    seq_ceiling = 2**31 - 2 if mutation == "lower conv seq ceiling" else 2**31 - 1
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1 or seq > seq_ceiling:
        return "accepted" if mutation == "accept bad conv seq" else "pointer_beacon_bad_conv_seq"
    if kind == "reaction":
        if glyph not in ("👍", "👀", "❤️"):
            return "accepted" if mutation == "accept arbitrary glyph" else "pointer_beacon_bad_glyph"
    elif glyph is not None:
        return "accepted" if mutation == "accept pin glyph" else "pointer_beacon_glyph_only_for_reaction"
    if (recipient == "*" and mutation == "reject star recipient") or (recipient != "*" and not ADDRESS_RE.fullmatch(recipient or "")):
        return "accepted" if mutation == "accept bad recipient" else "pointer_beacon_bad_recipient"
    if not REQUEST_ID_RE.fullmatch(request_id or ""):
        return "accepted" if mutation == "accept bad request id" else "pointer_beacon_bad_request_id"
    built_recipient = recipient if mutation == "preserve recipient case" else (recipient.lower() if recipient != "*" else "*")
    return ("built", built_recipient, glyph if kind == "reaction" else None)


def pointer_reduce_model(state, action, mutation):
    if len(state) == 4:
        table, reactions, pinned, _prior_outcome = state
    else:
        table, reactions, pinned = state
    records = dict(table)
    reaction_map = {(message, sender): glyph for message, sender, glyph in reactions}
    parts = action.split()
    sender, kind, message, seq_text, glyph = parts
    seq = int(seq_text)
    sender = sender.lower()
    glyph_value = None if glyph == "-" else glyph
    if not ADDRESS_RE.fullmatch(sender):
        return table, reactions, pinned, "invalid"
    if kind == "foreign" and mutation != "ignore membership":
        return table, reactions, pinned, "not_member"
    if kind == "foreign" and mutation == "ignore membership":
        kind = "reaction"
        glyph_value = "👍"
    if kind == "pin-with-glyph":
        if mutation != "accept pin glyph":
            return table, reactions, pinned, "invalid"
        kind = "room_pin"
    previous = records.get(sender)
    signature = f"{kind}|{message}|{glyph_value or ''}"
    if previous:
        last_seq, last_signature = previous
        if seq == last_seq:
            outcome = "duplicate" if signature == last_signature else "conflict"
            if mutation == "reapply same sequence":
                outcome = "applied"
            return table, reactions, pinned, outcome
        if seq < last_seq and mutation != "accept stale beacon":
            return table, reactions, pinned, "stale"
    if not previous and len(records) >= 1024 and mutation != "accept sender overflow":
        return table, reactions, pinned, "invalid"
    records[sender] = (seq, signature)
    if kind == "reaction" and mutation != "drop reaction update":
        key = (message, sender)
        if reaction_map.get(key) == glyph_value:
            if mutation != "prevent reaction toggle":
                del reaction_map[key]
        else:
            reaction_map[key] = glyph_value
        while mutation != "omit reaction cap" and len({item_message for item_message, _ in reaction_map}) > 512:
            victim = next(iter(reaction_map))
            del reaction_map[victim]
    elif kind == "room_pin" and mutation != "drop pin update":
        pinned = message
    elif kind == "room_unpin" and mutation != "drop unpin update":
        if pinned == message or mutation == "clear mismatched pin":
            pinned = None
    reaction_rows = tuple(sorted((item_message, item_sender, item_glyph) for (item_message, item_sender), item_glyph in reaction_map.items()))
    return tuple(sorted(records.items())), reaction_rows, pinned, "applied"


def secure_read_model(state, _action, mutation):
    ancestor_symlink, open_error, is_file, size, max_bytes, mode, growth, utf8_valid, partial = state
    if ancestor_symlink and mutation != "allow symlinked ancestor":
        return "symlink ancestor"
    if max_bytes is not None and (not isinstance(max_bytes, int) or max_bytes < 1):
        return "accepted" if mutation == "accept invalid max bytes" else "invalid_state_file_max_bytes"
    if open_error == "ENOENT":
        return "missing read failed" if mutation == "fail missing read" else None
    if open_error == "ELOOP" and mutation != "follow final symlink":
        return "symlink"
    if not is_file and mutation != "read nonregular state file":
        return "not regular"
    effective_max = max_bytes - 1 if mutation == "lower read size cap" and max_bytes is not None else max_bytes
    if effective_max is not None and size > effective_max and mutation != "ignore fstat size cap":
        return "too large"
    if mode & 0o077 and mutation != "ignore private mode":
        return "permissions too open"
    if growth and mutation != "ignore growth after stat":
        return "too large"
    if not utf8_valid:
        if partial and mutation != "drop partial line recovery":
            return "partial-recovered"
        return "text" if mutation == "accept invalid utf8" else "invalid utf8"
    return "text"


def secure_write_model(state, _action, mutation):
    ancestor_symlink, dir_is_dir, mode, tighten, exclusive, exists, cleanup_error, same_inode = state
    if ancestor_symlink and mutation != "allow write symlinked ancestor":
        return "unsafe_write_directory"
    if not dir_is_dir:
        return "unsafe_write_directory"
    if tighten and mutation != "skip directory chmod":
        mode = 0o700
    elif mode & 0o022 and mutation != "allow group writable state dir":
        return "unsafe_write_directory"
    if exclusive and (exists or mutation == "reject all exclusive writes"):
        if mutation == "overwrite exclusive target":
            return "written"
        return "EEXIST"
    if cleanup_error:
        if same_inode and mutation != "skip same inode rollback":
            return "command_failed+rollback"
        if mutation == "rollback mismatched inode":
            return "command_failed+rollback"
        return "command_failed"
    return "written"


def stale_temp_model(state, _action, mutation):
    prefix_match, suffix_tmp, is_file_or_link, age_ms = state
    if not prefix_match and mutation != "delete unrelated temp":
        return "kept"
    if not suffix_tmp and mutation != "delete non tmp suffix":
        return "kept"
    if not is_file_or_link and mutation != "delete directory temp":
        return "kept"
    if mutation == "keep stale temp":
        return "kept"
    if age_ms >= 24 * 60 * 60 * 1000 or mutation == "delete fresh temp":
        return "removed"
    return "kept"


def pointer_secure_cases():
    build_fragments = ('if (!isPointerBeaconKind(input.kind)) throw new Error("pointer_beacon_bad_kind");',
                       'if (!MESSAGE_ID_RE.test(input.messageId)) throw new Error("pointer_beacon_bad_message_id");',
                       'input.convSeq < 1 || input.convSeq > MAX_CONV_SEQ',
                       'if (!isPointerGlyph(input.glyph)) throw new Error("pointer_beacon_bad_glyph");',
                       'throw new Error("pointer_beacon_glyph_only_for_reaction");',
                       'throw new Error("pointer_beacon_bad_recipient");')
    valid_sender = "0x" + "abcdef0123" * 4
    mixed_sender = "0x" + "AbCdEf0123" * 4
    base = ("reaction", "msg-1", "👍", 1, "*", "req-1")
    for name, updates, expected, mutation in (
        ("pointer-build-bad-kind-rejected", {0: "bogus"}, "pointer_beacon_bad_kind", "accept bad pointer kind"),
        ("pointer-build-empty-message-rejected", {1: ""}, "pointer_beacon_bad_message_id", "accept bad message id"),
        ("pointer-build-leading-dot-message-rejected", {1: ".msg"}, "pointer_beacon_bad_message_id", "accept bad message id"),
        ("pointer-build-message-128-exact", {1: "a" * 128}, ("built", "*", "👍"), "lower message id cap"),
        ("pointer-build-message-129-rejected", {1: "a" * 129}, "pointer_beacon_bad_message_id", "accept bad message id"),
        ("pointer-build-seq-zero-rejected", {3: 0}, "pointer_beacon_bad_conv_seq", "accept bad conv seq"),
        ("pointer-build-seq-negative-rejected", {3: -1}, "pointer_beacon_bad_conv_seq", "accept bad conv seq"),
        ("pointer-build-seq-max-exact", {3: 2**31 - 1}, ("built", "*", "👍"), "lower conv seq ceiling"),
        ("pointer-build-seq-overflow-rejected", {3: 2**31}, "pointer_beacon_bad_conv_seq", "accept bad conv seq"),
        ("pointer-build-seq-fraction-rejected", {3: 1.5}, "pointer_beacon_bad_conv_seq", "accept bad conv seq"),
        ("pointer-build-reaction-missing-glyph-rejected", {2: None}, "pointer_beacon_bad_glyph", "accept arbitrary glyph"),
        ("pointer-build-reaction-text-glyph-rejected", {2: "text"}, "pointer_beacon_bad_glyph", "accept arbitrary glyph"),
        ("pointer-build-pin-glyph-rejected", {0: "room_pin"}, "pointer_beacon_glyph_only_for_reaction", "accept pin glyph"),
        ("pointer-build-unpin-glyph-rejected", {0: "room_unpin"}, "pointer_beacon_glyph_only_for_reaction", "accept pin glyph"),
        ("pointer-build-star-recipient-preserved", {}, ("built", "*", "👍"), "reject star recipient"),
        ("pointer-build-address-recipient-lowercased", {4: mixed_sender}, ("built", valid_sender, "👍"), "preserve recipient case"),
        ("pointer-build-bad-recipient-rejected", {4: "0x123"}, "pointer_beacon_bad_recipient", "accept bad recipient"),
        ("pointer-build-request-65-rejected", {5: "a" * 65}, "pointer_beacon_bad_request_id", "accept bad request id"),
    ):
        values = list(base)
        for index, value in updates.items():
            values[index] = value
        yield from cases(POINTER, build_fragments, pointer_build_model, (
            (name, tuple(values), expected, mutation),
        ), gap=800)
    reducer_fragments = ('if (!isPointerBeaconKind(beacon.kind)) return "invalid";',
                         'if (beacon.kind !== "reaction" && beacon.glyph !== undefined) return "invalid";',
                         'if (!MESSAGE_ID_RE.test(beacon.message_id)) return "invalid";',
                         'if (this.isMember && !this.isMember(sender)) return "not_member";',
                         'if (beacon.conv_seq === prev.conv_seq)',
                         'if (beacon.conv_seq < prev.conv_seq) return "stale";',
                         'this.evictReactionOverflow();')
    sender = "0x" + "2" * 40
    initial = ((), (), None)
    after_one = ((sender, (1, "reaction|m-1|👍")),)
    table = ((sender, (1, "reaction|m-1|👍")),)
    for name, start, actions, expected, mutation in (
        ("pointer-reducer-nonmember-no-state", initial, (f"{sender} foreign m-1 1 -",), ((), (), None, "not_member"), "ignore membership"),
        ("pointer-reducer-pin-glyph-invalid-no-pin", initial, (f"{sender} pin-with-glyph m-1 1 👍",), ((), (), None, "invalid"), "accept pin glyph"),
        ("pointer-reducer-stale-no-state", (table, (("m-1", sender, "👍"),), None), (f"{sender} reaction m-1 1 👍", f"{sender} reaction m-2 0 ❤️"), ((table[0],), (("m-1", sender, "👍"),), None, "stale"), "accept stale beacon"),
        ("pointer-reducer-duplicate-shortcircuit", (table, (("m-1", sender, "👍"),), None), (f"{sender} reaction m-1 1 👍", f"{sender} reaction m-1 1 👍"), ((table[0],), (("m-1", sender, "👍"),), None, "duplicate"), "reapply same sequence"),
        ("pointer-reducer-conflict-shortcircuit", (table, (("m-1", sender, "👍"),), None), (f"{sender} reaction m-1 1 👍", f"{sender} reaction m-1 1 ❤️"), ((table[0],), (("m-1", sender, "👍"),), None, "conflict"), "reapply same sequence"),
        ("pointer-reducer-same-glyph-toggles-off", initial, (f"{sender} reaction m-1 1 👍", f"{sender} reaction m-1 2 👍"), (( (sender, (2, "reaction|m-1|👍")), ), (), None, "applied"), "prevent reaction toggle"),
        ("pointer-reducer-new-glyph-overwrites", initial, (f"{sender} reaction m-1 1 👍", f"{sender} reaction m-1 2 ❤️"), (( (sender, (2, "reaction|m-1|❤️")), ), (("m-1", sender, "❤️"),), None, "applied"), "drop reaction update"),
        ("pointer-reducer-pin-overwrites", initial, (f"{sender} room_pin m-1 1 -", f"{sender} room_pin m-2 2 -"), (( (sender, (2, "room_pin|m-2|")), ), (), "m-2", "applied"), "drop pin update"),
        ("pointer-reducer-unpin-matching-clears", initial, (f"{sender} room_pin m-1 1 -", f"{sender} room_unpin m-1 2 -"), (( (sender, (2, "room_unpin|m-1|")), ), (), None, "applied"), "drop unpin update"),
        ("pointer-reducer-unpin-other-keeps", initial, (f"{sender} room_pin m-1 1 -", f"{sender} room_unpin m-2 2 -"), (( (sender, (2, "room_unpin|m-2|")), ), (), "m-1", "applied"), "clear mismatched pin"),
    ):
        yield from cases(POINTER, reducer_fragments, pointer_reduce_model, (
            (name, start, expected, mutation),
        ), actions=actions, gap=950)
    secure_read_fragments = ('await assertNoSymlinkedPathComponents(',
                             'if (maxBytes !== undefined && (!Number.isInteger(maxBytes) || maxBytes < 1)) throw new Error("invalid_state_file_max_bytes");',
                             'if (code === "ENOENT") return null;',
                             'if (code === "ELOOP") throw new Error(`${label} is a symlink; refusing to load`);',
                             'if (!st.isFile()) throw new Error(`${label} is not a regular file; refusing to load`);',
                             'if (st.size > maxBytes) throw new Error(`${label} is too large; refusing to load`);',
                             'if (options.requirePrivate && (st.mode & 0o077)) throw new Error(`${label} permissions are too open; refusing to load`);')
    read_base = (False, None, True, 10, 10, 0o600, False, True, False)
    for name, updates, expected, mutation in (
        ("secure-read-symlink-ancestor-rejected", {0: True}, "symlink ancestor", "allow symlinked ancestor"),
        ("secure-read-max-zero-rejected", {4: 0}, "invalid_state_file_max_bytes", "accept invalid max bytes"),
        ("secure-read-max-noninteger-rejected", {4: 1.5}, "invalid_state_file_max_bytes", "accept invalid max bytes"),
        ("secure-read-missing-returns-null", {1: "ENOENT"}, None, "fail missing read"),
        ("secure-read-final-symlink-rejected", {1: "ELOOP"}, "symlink", "follow final symlink"),
        ("secure-read-nonregular-rejected", {2: False}, "not regular", "read nonregular state file"),
        ("secure-read-size-over-cap-rejected", {3: 11}, "too large", "ignore fstat size cap"),
        ("secure-read-size-exact-cap-accepted", {}, "text", "lower read size cap"),
        ("secure-read-group-readable-rejected", {5: 0o640}, "permissions too open", "ignore private mode"),
        ("secure-read-growth-after-stat-rejected", {6: True}, "too large", "ignore growth after stat"),
        ("secure-read-invalid-utf8-rejected", {7: False}, "invalid utf8", "accept invalid utf8"),
        ("secure-read-partial-invalid-line-recovered", {7: False, 8: True}, "partial-recovered", "drop partial line recovery"),
    ):
        values = list(read_base)
        for index, value in updates.items():
            values[index] = value
        yield from cases(SECURE, secure_read_fragments, secure_read_model, (
            (name, tuple(values), expected, mutation),
        ), gap=1100)
    write_fragments = ('await assertNoSymlinkedPathComponents(dir, unsafe);',
                       'await chmod(dir, 0o700);',
                       'const handle = await open(tmp, "wx", 0o600);',
                       'if (!exclusive) await rename(tmp, file);',
                       'else await linkExclusive(tmp, file);',
                       'if (published && published.dev === tmpStat.dev && published.ino === tmpStat.ino)')
    write_base = (False, True, 0o700, True, False, False, False, False)
    cleanup_fragments = ('async function linkExclusive(tmp: string, file: string): Promise<void> {',
                         'if (cleanupError !== undefined) {',
                         'const published = await lstat(file).catch(() => null);',
                         'if (published && published.dev === tmpStat.dev && published.ino === tmpStat.ino) {',
                         'await rm(file, { force: true }).catch(() => {});')
    for name, updates, expected, mutation in (
        ("secure-write-symlink-ancestor-rejected", {0: True}, "unsafe_write_directory", "allow write symlinked ancestor"),
        ("secure-write-nontightened-group-dir-rejected", {3: False, 2: 0o770}, "unsafe_write_directory", "allow group writable state dir"),
        ("secure-write-tightened-dir-becomes-private", {2: 0o770}, "written", "skip directory chmod"),
        ("secure-write-exclusive-existing-fails", {4: True, 5: True}, "EEXIST", "overwrite exclusive target"),
        ("secure-write-exclusive-new-file-succeeds", {4: True}, "written", "reject all exclusive writes"),
        ("secure-write-cleanup-error-same-inode-rolls-back", {6: True, 7: True}, "command_failed+rollback", "skip same inode rollback"),
        ("secure-write-cleanup-error-replaced-file-survives", {6: True, 7: False}, "command_failed", "rollback mismatched inode"),
    ):
        values = list(write_base)
        for index, value in updates.items():
            values[index] = value
        fragments = cleanup_fragments if "cleanup-error" in name else write_fragments[:-1]
        yield from cases(SECURE, fragments, secure_write_model, (
            (name, tuple(values), expected, mutation),
        ), gap=900)
    stale_fragments = ('if (!name.startsWith(prefix) || !name.endsWith(".tmp")) return;',
                       'if (!info || (!info.isFile() && !info.isSymbolicLink())) return;',
                       'if (now - info.mtimeMs >= STALE_WRITE_TMP_MS) await rm(full, { force: true }).catch(() => {});')
    for name, state, expected, mutation in (
        ("secure-temp-unrelated-prefix-kept", (False, True, True, 2 * 24 * 60 * 60 * 1000), "kept", "delete unrelated temp"),
        ("secure-temp-wrong-suffix-kept", (True, False, True, 2 * 24 * 60 * 60 * 1000), "kept", "delete non tmp suffix"),
        ("secure-temp-directory-kept", (True, True, False, 2 * 24 * 60 * 60 * 1000), "kept", "delete directory temp"),
        ("secure-temp-fresh-file-kept", (True, True, True, 1000), "kept", "delete fresh temp"),
        ("secure-temp-stale-file-removed", (True, True, True, 24 * 60 * 60 * 1000), "removed", "keep stale temp"),
    ):
        yield from cases(SECURE, stale_fragments, stale_temp_model, (
            (name, state, expected, mutation),
        ), gap=300)


TRANSITIONS = (
    *compose_cases(),
    *consent_action_cases(),
    *consent_card_cases(),
    *calendar_cases(),
    *activity_cases(),
    *model_owner_cases(),
    *pointer_secure_cases(),
)
SOURCE_CASES = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_CASES[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
