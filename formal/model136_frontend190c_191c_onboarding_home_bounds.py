"""Bounded Wave 190C/191C frontend onboarding, login, shared-room, and home workspace contracts (model136).

Anchors only already-merged production files on main (ae1dfd5), zero overlap with open PRs (#578-#583):
- frontend/src/lib/domain/onboardingFlow.ts
- frontend/src/pages/LoginPage.tsx
- frontend/src/pages/OnboardingPage.tsx
- frontend/src/pages/SharedRoomPage.tsx
- frontend/src/lib/domain/homeWorkspace.ts
- frontend/src/pages/HomePage.tsx
- frontend/src/components/home/HomeAttention.tsx
- frontend/src/components/home/HomeRoomCard.tsx
- frontend/src/components/layout/ShellSidebar.tsx

All family IDs use the unique prefix ``m136_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product
import math
import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave199a-frontend190c-191c-onboarding-home-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ONBOARDING_FLOW_TS = "frontend/src/lib/domain/onboardingFlow.ts"
LOGIN_PAGE_TSX = "frontend/src/pages/LoginPage.tsx"
ONBOARDING_PAGE_TSX = "frontend/src/pages/OnboardingPage.tsx"
SHARED_ROOM_PAGE_TSX = "frontend/src/pages/SharedRoomPage.tsx"
HOME_WORKSPACE_TS = "frontend/src/lib/domain/homeWorkspace.ts"
HOME_PAGE_TSX = "frontend/src/pages/HomePage.tsx"
HOME_ATTENTION_TSX = "frontend/src/components/home/HomeAttention.tsx"
HOME_ROOM_CARD_TSX = "frontend/src/components/home/HomeRoomCard.tsx"
SHELL_SIDEBAR_TSX = "frontend/src/components/layout/ShellSidebar.tsx"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1200):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _encode_uri_component(text: str) -> str:
    return quote(text, safe="-_.!~*'()")


def _normalize_invite_path(raw: str, *, allow_dot: bool = False, allow_http: bool = True, reject_trailing: bool = False, require_invite_trim: bool = True):
    trimmed = raw.strip()
    if not trimmed:
        return None
    if trimmed.startswith("/"):
        idx = trimmed.find("?")
        pathname = trimmed[:idx] if idx >= 0 else trimmed
        search = trimmed[idx:] if idx >= 0 else ""
    elif re.match(r"^https?://", trimmed, re.IGNORECASE) and allow_http:
        try:
            parsed = urlsplit(trimmed)
            if not parsed.netloc:
                return None
            pathname = parsed.path
            search = f"?{parsed.query}" if parsed.query else ""
        except ValueError:
            return None
    else:
        return None
    pattern = r"^/rooms/([^/?#]+)$" if reject_trailing else r"^/rooms/([^/?#]+)/?$"
    m = re.match(pattern, pathname)
    if not m:
        return None
    room_id = m.group(1)
    query_params = parse_qs(search.lstrip("?"), keep_blank_values=True)
    raw_invite = query_params.get("invite", [None])[0]
    invite = raw_invite.strip() if (raw_invite is not None and require_invite_trim) else raw_invite
    if "%" in room_id:
        for bad in ("%ZZ", "%2", "%E0%A4%A"):
            if bad.lower() in room_id.lower():
                return None
    try:
        decoded = unquote(room_id)
    except Exception:
        return None
    if not decoded or (not allow_dot and re.match(r"^\.{1,2}$", decoded)):
        return None
    base_path = f"/rooms/{_encode_uri_component(decoded)}"
    return f"{base_path}?invite={_encode_uri_component(invite)}" if invite else base_path


# ==============================================================================
# 1. frontend/src/lib/domain/onboardingFlow.ts
# ==============================================================================

def _of_steps_percent_model(state, fault):
    room_count, has_agent, has_invite = state
    if fault == "room-gte-zero":
        r_done = room_count >= 0
    else:
        r_done = room_count > 0
    a_done = has_agent if fault != "swap-agent-invite" else has_invite
    i_done = has_invite if fault != "swap-agent-invite" else has_agent
    done_tuple = (r_done, a_done, i_done)
    count = sum(1 for d in done_tuple if d)
    if fault == "floor-percent":
        pct = math.floor((count / 3) * 100)
    elif fault == "wrong-denom":
        pct = _js_round((count / 4) * 100)
    else:
        pct = _js_round((count / 3) * 100)
    return (done_tuple, count, pct)


OF_SP_FAULTS = ("room-gte-zero", "swap-agent-invite", "floor-percent", "wrong-denom")
OF_SP_ITEMS = [
    (f"r{rc}-a{int(a)}-i{int(i)}", (rc, a, i))
    for rc in (0, 1, 2)
    for a in (False, True)
    for i in (False, True)
]

matrix(ONBOARDING_FLOW_TS, "m136_of_derive_steps_and_percent", (
    "export function deriveOnboardingSteps(",
    "done: progress.roomCount > 0",
    "done: progress.hasAgentSeat",
    "done: progress.hasInvitedMember",
    "export function countCompletedSteps(",
    "export function computeOnboardingPercent(",
    "Math.round((countCompletedSteps(steps) / steps.length) * 100)",
), observable_rows(computed_rows(OF_SP_ITEMS, _of_steps_percent_model), _of_steps_percent_model, OF_SP_FAULTS),
    _of_steps_percent_model, OF_SP_FAULTS, gap=2000)


def _of_next_action_model(state, fault):
    room_count, has_agent, has_invite, first_room_id = state
    if room_count <= 0 and fault != "skip-room-step":
        return ("/home?create=1", "room")
    if not has_agent and fault != "skip-agent-step":
        return ("/agents", "agent")
    if not has_invite and first_room_id:
        encoded = first_room_id if fault == "no-encode-room" else _encode_uri_component(first_room_id)
        return (f"/rooms/{encoded}?panel=invite", "invite")
    if not has_invite:
        return ("/home", "done" if fault == "invite-as-done" else "invite")
    return ("/home", "done")


OF_NA_FAULTS = ("skip-room-step", "skip-agent-step", "no-encode-room", "invite-as-done")
OF_NA_ITEMS = [
    (f"r{rc}-a{int(a)}-i{int(i)}-f{fi}", (rc, a, i, fr))
    for rc in (0, 1, 2)
    for a in (False, True)
    for i in (False, True)
    for fi, fr in enumerate((None, "r-1", "room a/b"))
]

matrix(ONBOARDING_FLOW_TS, "m136_of_resolve_next_action", (
    "export function resolveNextOnboardingAction(",
    "if (progress.roomCount <= 0)",
    'href: "/home?create=1"',
    "if (!progress.hasAgentSeat)",
    'href: "/agents"',
    "if (!progress.hasInvitedMember && progress.firstRoomId)",
    "`/rooms/${encodeURIComponent(progress.firstRoomId)}?panel=invite`",
    'stepKey: "done"',
), observable_rows(computed_rows(OF_NA_ITEMS, _of_next_action_model), _of_next_action_model, OF_NA_FAULTS),
    _of_next_action_model, OF_NA_FAULTS, gap=2000)


def _of_norm_invite_model(raw, fault):
    return _normalize_invite_path(
        raw,
        allow_dot=(fault == "allow-dot"),
        allow_http=(fault != "block-http"),
        reject_trailing=(fault == "reject-trailing"),
        require_invite_trim=(fault != "no-trim-invite"),
    )


OF_NI_FAULTS = ("allow-dot", "block-http", "reject-trailing", "no-trim-invite")
OF_NI_ITEMS = [
    ("rel-basic", "/rooms/abc"),
    ("rel-trailing", "/rooms/abc/"),
    ("rel-invite", "/rooms/abc?invite=tok-1"),
    ("rel-invite-space", "/rooms/abc?invite=%20tok%20"),
    ("rel-invite-blank", "/rooms/abc?invite=%20%20"),
    ("rel-encoded", "/rooms/team%20alpha?invite=k1"),
    ("https-full", "https://parlor.app/rooms/r1?invite=xyz"),
    ("http-full", "http://localhost:5173/rooms/r2"),
    ("dot-single", "/rooms/."),
    ("dot-double", "/rooms/.."),
    ("dot-encoded", "/rooms/%2e%2e"),
    ("empty", ""),
    ("spaces", "   "),
    ("js-scheme", "javascript:alert(1)"),
    ("nested-path", "/rooms/a/b"),
    ("other-path", "/settings"),
    ("bad-pct", "/rooms/%ZZ"),
    ("trimmed-spaces", "  /rooms/r9?invite=a1  "),
    ("bare-host", "parlor.app/rooms/r1"),
    ("https-no-host", "https:///rooms/r1"),
    ("rel-empty-id", "/rooms/"),
    ("https-trailing", "https://parlor.app/rooms/r3/"),
]

matrix(ONBOARDING_FLOW_TS, "m136_of_normalize_invite_path", (
    "export function normalizeInviteRoomPath(raw: string): string | null {",
    "if (/^https?:\\/\\/".replace("\\/", "\\/"),
    "const match = pathname.match(/^\\/rooms\\/([^/?#]+)\\/?$/);",
    "if (!decodedRoomId || /^\\.{1,2}$/.test(decodedRoomId)) return null;",
    "return invite ? `${basePath}?invite=${encodeURIComponent(invite)}` : basePath;",
), observable_rows(computed_rows(OF_NI_ITEMS, _of_norm_invite_model), _of_norm_invite_model, OF_NI_FAULTS),
    _of_norm_invite_model, OF_NI_FAULTS, gap=2000)


def _of_practice_stage_model(state, fault):
    done, streaming, has_q = state
    if done and fault != "streaming-beats-done":
        return "done"
    if streaming and fault != "q-beats-streaming":
        return "replying"
    if has_q:
        return "confirm"
    if done:
        return "done"
    return "pick"


OF_PS_FAULTS = ("streaming-beats-done", "q-beats-streaming")
OF_PS_ITEMS = [
    (f"d{int(d)}-s{int(s)}-q{int(q)}", (d, s, q))
    for d, s, q in product((False, True), repeat=3)
]

matrix(ONBOARDING_FLOW_TS, "m136_of_practice_stage", (
    "export function derivePracticeStage(input: {",
    'if (input.done) return "done";',
    'if (input.isStreaming) return "replying";',
    'if (input.hasQuestion) return "confirm";',
    'return "pick";',
), observable_rows(computed_rows(OF_PS_ITEMS, _of_practice_stage_model), _of_practice_stage_model, OF_PS_FAULTS),
    _of_practice_stage_model, OF_PS_FAULTS, gap=800)


def _of_practice_reply_slice_model(state, fault):
    prompt, idx, step = state
    norm = prompt.strip()
    if "清单" in norm and fault != "skip-checklist":
        reply = "checklist"
    elif "开场白" in norm:
        reply = "meeting"
    elif "总结" in norm:
        reply = "summary"
    else:
        preview = norm[:40] if fault == "short-preview" else norm[:60]
        reply = f"fallback:{len(preview)}"
    # slice logic against a fixed 10-char text
    text = "0123456789"
    safe_step = int(step) if (isinstance(step, (int, float)) and math.isfinite(step) and step > 0) else 2
    if fault == "allow-neg-step" and isinstance(step, (int, float)) and math.isfinite(step):
        safe_step = int(step)
    safe_idx = int(idx) if (isinstance(idx, (int, float)) and math.isfinite(idx) and idx >= 0) else 0
    if fault == "allow-neg-idx" and isinstance(idx, (int, float)) and math.isfinite(idx):
        safe_idx = int(idx)
    next_idx = min(len(text), safe_idx + safe_step)
    finished = (next_idx > len(text)) if fault == "strict-finished" else (next_idx >= len(text))
    return (reply, next_idx, finished)


OF_PRS_FAULTS = ("skip-checklist", "short-preview", "allow-neg-step", "allow-neg-idx", "strict-finished")
OF_PRS_ITEMS = [
    ("checklist-zero", ("帮我把这周待办理成一张清单", 0, 2)),
    ("meeting-mid", ("开会前帮我准备三句开场白", 4, 3)),
    ("summary-end", ("总结一下刚才聊的重点", 8, 2)),
    ("fallback-long", ("a" * 80, 0, 2)),
    ("fallback-short", (" hello ", 5, 2)),
    ("step-zero", ("清单", 2, 0)),
    ("step-neg", ("清单", 4, -3)),
    ("step-nan", ("总结", 1, float("nan"))),
    ("idx-neg", ("开场白", -2, 3)),
    ("idx-nan", ("开场白", float("nan"), 2)),
    ("idx-past-end", ("总结", 12, 2)),
    ("exact-boundary", ("清单", 7, 3)),
    ("float-step", ("清单", 0, 2.9)),
    ("float-idx", ("清单", 3.8, 2)),
]

matrix(ONBOARDING_FLOW_TS, "m136_of_practice_reply_and_slice", (
    "export function resolvePracticeReply(prompt: string): string {",
    'if (normalized.includes("清单"))',
    'if (normalized.includes("开场白"))',
    'if (normalized.includes("总结"))',
    "const preview = normalized.slice(0, 60);",
    "export function advanceStreamSlice(reply: string, currentIndex: number, stepSize = 2):",
    "const safeStep = Number.isFinite(stepSize) && stepSize > 0 ? Math.floor(stepSize) : 2;",
    "finished: nextIndex >= reply.length,",
), observable_rows(computed_rows(OF_PRS_ITEMS, _of_practice_reply_slice_model), _of_practice_reply_slice_model, OF_PRS_FAULTS),
    _of_practice_reply_slice_model, OF_PRS_FAULTS, gap=2500)


def _of_otp_model(slots, fault):
    if fault == "allow-non-digit":
        filled = sum(1 for s in slots if s != "")
    else:
        filled = sum(1 for s in slots if re.match(r"^\d$", s))
    if fault == "ignore-len-check":
        complete = all(re.match(r"^\d$", s) for s in slots)
    else:
        complete = len(slots) == 6 and all(re.match(r"^\d$", s) for s in slots)
    if filled == 0:
        hint = "empty"
    elif filled >= 6 and fault != "strict-gt-6":
        hint = "full"
    else:
        hint = f"partial:{filled}"
    return (filled, complete, hint)


OF_OTP_FAULTS = ("allow-non-digit", "ignore-len-check", "strict-gt-6")
OF_OTP_ITEMS = [
    ("all-empty", ("", "", "", "", "", "")),
    ("one-digit", ("1", "", "", "", "", "")),
    ("two-digits", ("1", "2", "", "", "", "")),
    ("three-digits", ("1", "2", "3", "", "", "")),
    ("four-digits", ("1", "2", "3", "4", "", "")),
    ("five-digits", ("1", "2", "3", "4", "5", "")),
    ("six-digits", ("1", "2", "3", "4", "5", "6")),
    ("six-with-alpha", ("1", "a", "3", "4", "5", "6")),
    ("six-with-double", ("12", "2", "3", "4", "5", "6")),
    ("len-5-full", ("1", "2", "3", "4", "5")),
    ("len-7-full", ("1", "2", "3", "4", "5", "6", "7")),
    ("len-0", ()),
    ("all-spaces", (" ", " ", " ", " ", " ", " ")),
    ("all-alpha", ("a", "b", "c", "d", "e", "f")),
]

matrix(ONBOARDING_FLOW_TS, "m136_of_otp_slots_and_hint", (
    "export const OTP_SLOT_COUNT = 6;",
    "export function countFilledOtpSlots(slots: readonly string[]): number {",
    "export function isOtpComplete(slots: readonly string[]): boolean {",
    "export function formatOtpProgressHint(slots: readonly string[]): string {",
    "if (filled >= OTP_SLOT_COUNT)",
), observable_rows(computed_rows(OF_OTP_ITEMS, _of_otp_model), _of_otp_model, OF_OTP_FAULTS),
    _of_otp_model, OF_OTP_FAULTS, gap=1200)


_SHARED_INVALID_RE = re.compile(r"失效|不存在|过期|无权|expired|not found|invalid|revoked|404|410", re.IGNORECASE)
_SHARED_ZH_RE = re.compile(r"[\u4e00-\u9fff]")
_SHARED_JARGON_RE = re.compile(r"\b(?:xmtp|hub|mcp|webhook|traceback|exception)\b", re.IGNORECASE)


def _of_friendly_shared_error(raw: str, fault=None) -> str:
    trimmed = raw.strip()
    if not trimmed:
        return "temp_unavailable"
    if re.search(r"expired|过期", trimmed, re.IGNORECASE):
        return "expired"
    if re.search(r"revoked|撤销|作废", trimmed, re.IGNORECASE) and fault != "skip-revoked":
        return "revoked"
    if re.search(r"not found|404|不存在", trimmed, re.IGNORECASE):
        return "not_found"
    if re.search(r"network|failed to fetch|load failed|网络", trimmed, re.IGNORECASE):
        return "network"
    has_zh = bool(_SHARED_ZH_RE.search(trimmed))
    has_jargon = bool(_SHARED_JARGON_RE.search(trimmed))
    if has_zh and (fault == "leak-jargon" or not has_jargon):
        return "passthrough_zh"
    return "fallback"


def _of_shared_state_model(state, fault):
    loading, error, room_name, msg_count = state
    if loading and fault != "error-beats-loading":
        return ("loading", None, None)
    trimmed_err = error.strip()
    if trimmed_err:
        invalid = bool(_SHARED_INVALID_RE.search(trimmed_err))
        retryable = True if fault == "always-retryable" else (not invalid)
        return ("error", _of_friendly_shared_error(trimmed_err, fault), retryable)
    safe_name = room_name.strip() or "受邀分享的房间"
    count = max(0, math.floor(msg_count))
    if fault == "no-floor-clamp":
        count = math.floor(msg_count)
    if count == 0:
        return ("empty", safe_name, 0)
    return ("ready", safe_name, count)


OF_SS_FAULTS = ("error-beats-loading", "always-retryable", "skip-revoked", "leak-jargon", "no-floor-clamp")
OF_SS_ITEMS = [
    ("loading-with-err", (True, "404 not found", "R1", 5)),
    ("loading-clean", (True, "", "", 0)),
    ("err-expired", (False, "Link expired", "R1", 1)),
    ("err-expired-zh", (False, "链接已过期", "R1", 0)),
    ("err-revoked", (False, "revoked", "R1", 0)),
    ("err-revoked-zh", (False, "已被撤销", "R1", 0)),
    ("err-voided-zh", (False, "链接已作废", "R1", 0)),
    ("err-404", (False, "404", "R1", 0)),
    ("err-not-found", (False, "not found", "R1", 0)),
    ("err-missing-zh", (False, "房间不存在", "R1", 0)),
    ("err-410", (False, "410 gone", "R1", 0)),
    ("err-invalid", (False, "invalid token", "R1", 0)),
    ("err-no-perm-zh", (False, "无权访问", "R1", 0)),
    ("err-network", (False, "network error", "R1", 0)),
    ("err-fetch", (False, "Failed to fetch", "R1", 0)),
    ("err-load", (False, "Load failed", "R1", 0)),
    ("err-net-zh", (False, "网络中断", "R1", 0)),
    ("err-zh-clean", (False, "暂时无法打开，请稍后再试", "R1", 0)),
    ("err-zh-xmtp", (False, "xmtp 连接失败", "R1", 0)),
    ("err-zh-hub", (False, "hub 响应错误", "R1", 0)),
    ("err-zh-mcp", (False, "mcp 超时", "R1", 0)),
    ("err-zh-webhook", (False, "webhook 错误", "R1", 0)),
    ("err-zh-trace", (False, "系统 traceback 异常", "R1", 0)),
    ("err-generic-en", (False, "boom", "R1", 0)),
    ("empty-neg-count", (False, "", "R1", -3)),
    ("empty-zero-name", (False, "", "  ", 0)),
    ("ready-trim-name", (False, "", "  设计评审  ", 4)),
    ("ready-default-name", (False, "", "", 2)),
    ("ready-float-count", (False, "", "R", 2.9)),
]

matrix(ONBOARDING_FLOW_TS, "m136_of_classify_shared_room_state", (
    "export function classifySharedRoomState(input: {",
    'if (input.loading) return { kind: "loading" };',
    "retryable: !looksInvalidLink,",
    "const count = Math.max(0, Math.floor(input.messageCount));",
    "export function friendlySharedError(raw: string): string {",
    "if (/revoked|撤销|作废/iu.test(trimmed))",
), observable_rows(computed_rows(OF_SS_ITEMS, _of_shared_state_model), _of_shared_state_model, OF_SS_FAULTS),
    _of_shared_state_model, OF_SS_FAULTS, gap=2500)


_BANNED_ONB_JARGON = ("XMTP", "MCP", "Webhook", "Hub API", "vault", "智能助手")


def _of_jargon_and_initial_model(state, fault):
    text, sender_name, sender_id = state
    lower = text.lower()
    if fault == "case-sensitive-jargon":
        banned = any(t in text for t in _BANNED_ONB_JARGON)
    elif fault == "skip-vault":
        banned = any(t.lower() in lower for t in _BANNED_ONB_JARGON if t != "vault")
    else:
        banned = any(t.lower() in lower for t in _BANNED_ONB_JARGON)
    cand = (sender_name or "").strip() or sender_id.strip()
    if not cand:
        initial = "?" if fault == "question-fallback" else "成"
    else:
        initial = cand[0] if fault == "no-upper" else cand[0].upper()
    return (banned, initial)


OF_JI_FAULTS = ("case-sensitive-jargon", "skip-vault", "question-fallback", "no-upper")
OF_JI_ITEMS = [
    ("xmtp-lower", ("use xmtp now", "alice", "u1")),
    ("mcp-lower", ("enable mcp", "bob", "u2")),
    ("webhook-lower", ("webhook url", "", "charlie")),
    ("hub-api-lower", ("hub api error", "", "")),
    ("vault-lower", ("open vault", "  ", "  ")),
    ("smart-assistant", ("智能助手已就绪", "diana", "u4")),
    ("clean-zh", ("端到端加密房间", "张三", "u5")),
    ("clean-en", ("Welcome home", "zoe", "u6")),
    ("xmtp-upper", ("XMTP", "  eve ", "u7")),
    ("vault-upper", ("VAULT", None, "frank")),
    ("empty-all", ("", "", "")),
    ("sender-id-fallback", ("ok", "  ", "grace")),
    ("upper-zh", ("ok", "李四", "u8")),
    ("webhook-title", ("Webhook", "henry", "u9")),
]

matrix(ONBOARDING_FLOW_TS, "m136_of_banned_jargon_and_initial", (
    "export function formatSharedSenderInitial(",
    'if (!candidate) return "成";',
    "return candidate.charAt(0).toUpperCase();",
    "export const BANNED_USER_FACING_JARGON = [",
    "export function containsBannedJargon(text: string): boolean {",
), observable_rows(computed_rows(OF_JI_ITEMS, _of_jargon_and_initial_model), _of_jargon_and_initial_model, OF_JI_FAULTS),
    _of_jargon_and_initial_model, OF_JI_FAULTS, gap=1500)


# ==============================================================================
# 2. frontend/src/pages/LoginPage.tsx
# ==============================================================================

def _lp_safe_next_model(raw, fault):
    if not raw:
        return "/home"
    trimmed = raw.strip()
    if fault == "allow-protocol-relative":
        if trimmed.startswith("/") and not trimmed.startswith("/login"):
            return trimmed
        return "/home"
    if fault == "allow-login-loop":
        if trimmed.startswith("/") and not trimmed.startswith("//"):
            return trimmed
        return "/home"
    if trimmed.startswith("/") and not trimmed.startswith("//") and not trimmed.startswith("/login"):
        return trimmed
    return "/home"


LP_SN_FAULTS = ("allow-protocol-relative", "allow-login-loop")
LP_SN_ITEMS = [
    ("none", None),
    ("empty", ""),
    ("home", "/home"),
    ("room-invite", "/rooms/r1?invite=tok"),
    ("room-trimmed", "  /rooms/r2  "),
    ("proto-rel", "//evil.com/phish"),
    ("proto-rel-path", "//evil.com"),
    ("login-self", "/login"),
    ("login-query", "/login?next=/home"),
    ("https-ext", "https://evil.com/"),
    ("js-uri", "javascript:alert(1)"),
    ("agents", "/agents"),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_resolve_safe_next", (
    "export function resolveSafeNext(raw: string | null): string {",
    'if (!raw) return "/home";',
    'if (trimmed.startsWith("/") && !trimmed.startsWith("//") && !trimmed.startsWith("/login")) {',
    'return "/home";',
), observable_rows(computed_rows(LP_SN_ITEMS, _lp_safe_next_model), _lp_safe_next_model, LP_SN_FAULTS),
    _lp_safe_next_model, LP_SN_FAULTS, gap=800)


def _lp_otp_update_model(state, fault):
    import unicodedata
    value, index, raw = state
    norm = raw if fault == "skip-nfkc" else unicodedata.normalize("NFKC", raw)
    digits = re.sub(r"\D", "", norm)
    if raw and not digits:
        return (tuple(value), index)
    if fault == "no-full-replace":
        start = index
    else:
        start = 0 if len(digits) >= 6 else index
    nxt = list(value)
    rep = digits[:6 - start]
    rep_chars = list(rep) if rep else [""]
    nxt[start:start + len(rep_chars)] = rep_chars
    if rep:
        focus = max(0, min(5, start + len(rep)))
    else:
        focus = index
    return (tuple(nxt), focus)


LP_OU_FAULTS = ("skip-nfkc", "no-full-replace")
LP_OU_ITEMS = [
    ("single-digit", (("",) * 6, 0, "5")),
    ("fullwidth-digit", (("",) * 6, 1, "７")),
    ("fullwidth-paste-full", (("",) * 6, 3, "１２３４５６")),
    ("ascii-paste-full-from-mid", (("9", "", "", "", "", ""), 2, "123456")),
    ("ascii-paste-full-from-end", (("",) * 6, 5, "654321")),
    ("mixed-noise-paste", (("",) * 6, 0, "code: 48-29-10")),
    ("alpha-ignored", (("1", "", "", "", "", ""), 1, "abc")),
    ("clear-slot", (("1", "2", "", "", "", ""), 1, "")),
    ("short-paste-mid", (("1", "", "", "", "", ""), 2, "78")),
    ("overlong-paste", (("",) * 6, 4, "12345678")),
    ("fullwidth-mixed", (("",) * 6, 0, "０a９")),
    ("paste-at-last-slot", (("1", "2", "3", "4", "5", ""), 5, "9")),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_otp_digits_and_update", (
    "function otpDigits(raw: string) {",
    'return raw.normalize("NFKC").replace(/\\D/g, "");',
    "const start = digits.length >= OTP_LENGTH ? 0 : index;",
    "const replacement = digits.slice(0, OTP_LENGTH - start);",
    "if (replacement) focusAt(start + replacement.length);",
), observable_rows(computed_rows(LP_OU_ITEMS, _lp_otp_update_model), _lp_otp_update_model, LP_OU_FAULTS),
    _lp_otp_update_model, LP_OU_FAULTS, gap=5000)


def _lp_friendly_auth_error_model(raw, fault):
    if not raw.strip():
        return "fallback"
    if re.search(r"invalid username or password|账号或密码错误", raw, re.IGNORECASE):
        return "bad_creds"
    if re.search(r"inactive account", raw, re.IGNORECASE) and fault != "skip-inactive":
        return "inactive"
    if re.search(r"username already exists|该用户名已被注册", raw, re.IGNORECASE):
        return "dup_username"
    if re.search(r"failed to fetch|networkerror|load failed|timeout|timed out", raw, re.IGNORECASE):
        return "network"
    if re.search(r"password", raw, re.IGNORECASE) and re.search(r"8|at least", raw, re.IGNORECASE):
        return "pw_short"
    if re.search(r"[\u4e00-\u9fff]", raw) and (
        fault == "leak-auth-jargon" or not re.search(r"\b(?:xmtp|hub|scope|traceback|exception)\b", raw, re.IGNORECASE)
    ):
        return "passthrough_zh"
    return "fallback"


LP_FE_FAULTS = ("skip-inactive", "leak-auth-jargon")
LP_FE_ITEMS = [
    ("empty", ""),
    ("bad-creds-en", "Invalid username or password"),
    ("bad-creds-zh", "账号或密码错误"),
    ("inactive", "Inactive account"),
    ("dup-user-en", "Username already exists"),
    ("dup-user-zh", "该用户名已被注册"),
    ("fetch", "Failed to fetch"),
    ("networkerror", "NetworkError when attempting"),
    ("timeout", "Request timed out"),
    ("pw-8", "password must be at least 8 chars"),
    ("zh-clean", "验证码已过期，请重新获取"),
    ("zh-xmtp", "xmtp 初始化失败"),
    ("zh-scope", "缺少 scope 权限"),
    ("zh-traceback", "发生 traceback"),
    ("zh-exception", "抛出 exception 错误"),
    ("unknown-en", "server exploded"),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_friendly_auth_error", (
    "function friendlyAuthError(error: unknown, fallback: string): string {",
    "if (/invalid username or password|账号或密码错误/iu.test(raw))",
    "if (/inactive account/iu.test(raw))",
    "if (/username already exists|该用户名已被注册/iu.test(raw))",
    "if (/failed to fetch|networkerror|load failed|timeout|timed out/iu.test(raw))",
    "if (/password/iu.test(raw) && /8|at least/iu.test(raw))",
), observable_rows(computed_rows(LP_FE_ITEMS, _lp_friendly_auth_error_model), _lp_friendly_auth_error_model, LP_FE_FAULTS),
    _lp_friendly_auth_error_model, LP_FE_FAULTS, gap=1000)


_AUTH_USER_RE = re.compile(r"^[\w.-]{3,64}$")


def _lp_validate_form_model(state, fault):
    mode, login_method, reg_method, identifier, email, code_complete, pw_len = state
    errors = {}
    t_email = email.strip()
    t_id = identifier.strip()
    if mode == "register" and reg_method == "username":
        if not t_id:
            errors["identifier"] = "missing"
        elif fault != "skip-username-re" and not _AUTH_USER_RE.match(t_id):
            errors["identifier"] = "pattern"
    if mode == "login" and login_method == "password" and not t_id:
        errors["identifier"] = "missing"
    uses_email = (mode == "login" and login_method == "email_code") or (mode == "register" and reg_method == "email")
    if uses_email:
        if not t_email:
            errors["email"] = "missing"
        elif "@" not in t_email:
            errors["email"] = "invalid"
        if not code_complete:
            errors["code"] = "missing"
    uses_pw = mode == "register" or (mode == "login" and login_method == "password")
    if uses_pw:
        if pw_len == 0:
            errors["password"] = "missing"
        elif mode == "register" and (pw_len < 7 if fault == "pw-min-7" else pw_len < 8):
            errors["password"] = "short"
    order = ("password", "code", "email", "identifier") if fault == "reverse-order" else ("identifier", "email", "code", "password")
    first = next((f for f in order if f in errors), None)
    return (first, errors.get(first) if first else None)


LP_VF_FAULTS = ("skip-username-re", "pw-min-7", "reverse-order")
LP_VF_ITEMS = [
    ("login-email-ok", ("login", "email_code", "email", "", "a@b.co", True, 0)),
    ("login-email-no-email", ("login", "email_code", "email", "", "", False, 0)),
    ("login-email-bad-email", ("login", "email_code", "email", "", "abc", True, 0)),
    ("login-email-no-code", ("login", "email_code", "email", "", "a@b.co", False, 0)),
    ("login-pw-ok", ("login", "password", "email", "alice", "", False, 1)),
    ("login-pw-no-id", ("login", "password", "email", "  ", "", False, 0)),
    ("login-pw-no-pw", ("login", "password", "email", "alice", "", False, 0)),
    ("login-pw-short-allowed", ("login", "password", "email", "alice", "", False, 4)),
    ("reg-email-ok", ("register", "email_code", "email", "", "a@b.co", True, 8)),
    ("reg-email-pw-7", ("register", "email_code", "email", "", "a@b.co", True, 7)),
    ("reg-email-no-email-and-pw", ("register", "email_code", "email", "", "", False, 0)),
    ("reg-email-no-code-and-pw", ("register", "email_code", "email", "", "a@b.co", False, 7)),
    ("reg-email-no-pw", ("register", "email_code", "email", "", "a@b.co", True, 0)),
    ("reg-user-ok", ("register", "email_code", "username", "bob_1", "", False, 8)),
    ("reg-user-no-id", ("register", "email_code", "username", "", "", False, 0)),
    ("reg-user-short-id", ("register", "email_code", "username", "ab", "", False, 8)),
    ("reg-user-bad-chars", ("register", "email_code", "username", "a!b", "", False, 8)),
    ("reg-user-long-id", ("register", "email_code", "username", "a" * 65, "", False, 8)),
    ("reg-user-pw-7", ("register", "email_code", "username", "valid_u", "", False, 7)),
    ("reg-user-pw-0", ("register", "email_code", "username", "valid_u", "", False, 0)),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_validate_form", (
    "const AUTH_USERNAME_RE = /^[\\w.-]{3,64}$/;",
    "function validateForm(): AuthField | null {",
    "else if (mode === \"register\" && password.length < 8)",
    'const order: AuthField[] = ["identifier", "email", "code", "password"];',
), observable_rows(computed_rows(LP_VF_ITEMS, _lp_validate_form_model), _lp_validate_form_model, LP_VF_FAULTS),
    _lp_validate_form_model, LP_VF_FAULTS, gap=14000)


def _lp_selector_and_google_model(state, fault):
    field, mode, login_method, reg_method, g_enabled, g_cid, email_enabled = state
    if field == "identifier":
        if mode == "register" and reg_method == "username":
            sel = "#auth-username"
        elif mode == "login" and login_method == "password":
            sel = "#auth-identifier"
        else:
            sel = None
    elif field == "email":
        sel = "#auth-reg-email" if mode == "register" else "#auth-email"
    elif field == "code":
        sel = ".wb-otp-cell"
    else:
        if mode == "register" and reg_method == "username":
            sel = "#auth-user-password"
        elif mode == "register":
            sel = "#auth-reg-password"
        elif login_method == "password":
            sel = "#auth-password"
        else:
            sel = None
    allow_g = (g_enabled or g_cid) if fault == "or-google-gate" else (g_enabled and g_cid)
    fallback_pw = (not email_enabled) and fault != "ignore-email-disabled"
    return (sel, allow_g, fallback_pw)


LP_SG_FAULTS = ("or-google-gate", "ignore-email-disabled")
LP_SG_ITEMS = [
    (f"{f}-{m[0]}-{lm[0]}-{rm[0]}-g{int(ge)}{int(gc)}-e{int(ee)}", (f, m, lm, rm, ge, gc, ee))
    for f in ("identifier", "email", "code", "password")
    for m, lm, rm in (("login", "email_code", "email"), ("login", "password", "email"), ("register", "email_code", "email"), ("register", "email_code", "username"))
    for ge, gc in ((False, False), (True, False), (False, True), (True, True))
    for ee in (False,)
    if (ge, gc) in ((True, False), (False, True)) or f == "password"
]

matrix(LOGIN_PAGE_TSX, "m136_lp_auth_field_selector_and_google", (
    "const allowGoogle = Boolean(providers.google_enabled && cid);",
    "if (!providers.email_enabled) {",
    "function authFieldSelector(field: AuthField): string | null {",
    "const showGoogleSection = googleEnabled && Boolean(googleClientId);",
), observable_rows(computed_rows(LP_SG_ITEMS, _lp_selector_and_google_model), _lp_selector_and_google_model, LP_SG_FAULTS),
    _lp_selector_and_google_model, LP_SG_FAULTS, gap=12000)


# ==============================================================================
# 3. frontend/src/pages/OnboardingPage.tsx
# ==============================================================================

def _op_parse_invite_model(raw, fault):
    return _normalize_invite_path(
        raw,
        allow_dot=(fault == "allow-dot"),
        allow_http=(fault != "block-http"),
        reject_trailing=(fault == "reject-trailing"),
    )


OP_PI_FAULTS = ("allow-dot", "block-http", "reject-trailing")
OP_PI_ITEMS = [
    ("rel", "/rooms/r1"),
    ("rel-trailing", "/rooms/r1/"),
    ("rel-inv", "/rooms/r1?invite=abc"),
    ("https", "https://example.com/rooms/r2?invite=t"),
    ("http", "http://127.0.0.1:8000/rooms/r3"),
    ("dot", "/rooms/."),
    ("ddot", "/rooms/.."),
    ("encoded-ddot", "/rooms/%2e%2e"),
    ("bad-scheme", "ftp://example.com/rooms/r1"),
    ("empty", ""),
    ("subpath", "/rooms/r1/extra"),
    ("bad-pct", "/rooms/%ZZ"),
    ("encoded-space", "/rooms/my%20room?invite=k"),
    ("non-room", "/home"),
]

matrix(ONBOARDING_PAGE_TSX, "m136_op_parse_invite_link_target", (
    "export function parseInviteLinkTarget(raw: string): string | null {",
    "const match = pathname.match(/^\\/rooms\\/([^/?#]+)\\/?$/);",
    "if (/^\\.{1,2}$/.test(decodeURIComponent(roomId))) return null;",
    "return invite ? `${basePath}?invite=${encodeURIComponent(invite)}` : basePath;",
), observable_rows(computed_rows(OP_PI_ITEMS, _op_parse_invite_model), _op_parse_invite_model, OP_PI_FAULTS),
    _op_parse_invite_model, OP_PI_FAULTS, gap=1500)


def _op_progress_view_model(state, fault):
    room_count, has_agent, has_invite, rooms_loading, detail_loading = state
    all_complete = (room_count > 0 or has_agent or has_invite) if fault == "or-complete" else (room_count > 0 and has_agent and has_invite)
    is_loading = rooms_loading or (room_count > 0 and detail_loading)
    if fault == "ignore-detail-loading":
        is_loading = rooms_loading
    if all_complete:
        view = "done"
    elif room_count > 0 and fault != "skip-continue-view":
        view = "continue"
    else:
        view = "first_time"
    return (all_complete, is_loading, view)


OP_PV_FAULTS = ("or-complete", "ignore-detail-loading", "skip-continue-view")
OP_PV_ITEMS = [
    (f"r{rc}-a{int(a)}-i{int(i)}-rl{int(rl)}-dl{int(dl)}", (rc, a, i, rl, dl))
    for rc in (0, 1)
    for a in (False, True)
    for i in (False, True)
    for rl in (False, True)
    for dl in (False, True)
    if not (rl and dl)
]

matrix(ONBOARDING_PAGE_TSX, "m136_op_progress_and_view_branch", (
    "const detailLoading = rooms.length > 0 && (",
    "const allComplete = roomCount > 0 && hasAgentSeat && hasInvitedMember;",
    "if (progress.allComplete) {",
    "if (progress.roomCount > 0) {",
), observable_rows(computed_rows(OP_PV_ITEMS, _op_progress_view_model), _op_progress_view_model, OP_PV_FAULTS),
    _op_progress_view_model, OP_PV_FAULTS, gap=5500)


# ==============================================================================
# 4. frontend/src/pages/SharedRoomPage.tsx
# ==============================================================================

def _sr_req_seq_model(state, fault):
    cancelled, req_seq, active_seq, ok = state
    if fault == "ignore-cancel":
        apply_result = (req_seq == active_seq)
    elif fault == "ignore-seq":
        apply_result = not cancelled
    else:
        apply_result = (not cancelled) and (req_seq == active_seq)
    if not apply_result:
        return ("ignored", False)
    return ("data" if ok else "error", True)


SR_RS_FAULTS = ("ignore-cancel", "ignore-seq")
SR_RS_ITEMS = [
    (f"c{int(c)}-r{r}-a{a}-o{int(o)}", (c, r, a, o))
    for c in (False, True)
    for r, a in ((1, 1), (1, 2), (2, 2))
    for o in (False, True)
]

matrix(SHARED_ROOM_PAGE_TSX, "m136_sr_request_seq_and_cancel", (
    "const seq = requestSeqRef.current + 1;",
    "if (cancelled) return;",
    "if (requestSeqRef.current !== seq) return;",
    "if (requestSeqRef.current === seq) setLoading(false);",
), observable_rows(computed_rows(SR_RS_ITEMS, _sr_req_seq_model), _sr_req_seq_model, SR_RS_FAULTS),
    _sr_req_seq_model, SR_RS_FAULTS, gap=2500)


def _sr_view_model(state, fault):
    loading, has_error, retryable, msg_count, sender_type = state
    show_cta = (not has_error) if fault != "cta-on-error" else True
    show_retry = (has_error and retryable) if fault != "always-retry" else has_error
    show_list = (not loading and not has_error) if fault != "list-while-loading" else (not has_error)
    show_empty = show_list and msg_count == 0
    show_role_tag = (sender_type == "agent")
    return (show_cta, show_retry, show_list, show_empty, show_role_tag)


SR_VM_FAULTS = ("cta-on-error", "always-retry", "list-while-loading")
SR_VM_ITEMS = [
    (f"l{int(l)}-e{int(e)}-r{int(r)}-m{m}-{st}", (l, e, r, m, st))
    for l in (False, True)
    for e, r in ((False, False), (True, False), (True, True))
    for m in (0, 2)
    for st in ("human", "agent")
]

matrix(SHARED_ROOM_PAGE_TSX, "m136_sr_error_card_and_cta_gates", (
    "{!error && (",
    "{loading && (",
    "{error && (",
    "{!loading && !error && (",
    "{messages.length === 0 && (",
    '{isAgent && <span className="shared-msg__role">助手</span>}',
), observable_rows(computed_rows(SR_VM_ITEMS, _sr_view_model), _sr_view_model, SR_VM_FAULTS),
    _sr_view_model, SR_VM_FAULTS, gap=3000)


# ==============================================================================
# 5. frontend/src/lib/domain/homeWorkspace.ts
# ==============================================================================

_BANNED_HOME_JARGON = (
    "XMTP", "E2EE", "WASM", "WebSocket", "JSON", "RPC", "API",
    "UUID", "MLS", "SDK", "endpoint", "payload", "mutation", "redemption_id", "workState",
)


def _hw_plain_copy_model(text, fault):
    if not text:
        return True
    for term in _BANNED_HOME_JARGON:
        if fault == "skip-workstate" and term == "workState":
            continue
        esc = re.escape(term)
        if re.match(r"^[a-z0-9_]+$", term, re.IGNORECASE) and fault != "no-token-boundary":
            pat = re.compile(rf"(?<![a-z0-9]){esc}(?![a-z0-9])", re.IGNORECASE)
        else:
            pat = re.compile(esc, re.IGNORECASE)
        flags = 0 if fault == "case-sensitive" else re.IGNORECASE
        if re.search(pat.pattern, text, flags):
            return False
    return True


HW_PC_FAULTS = ("skip-workstate", "no-token-boundary", "case-sensitive")
HW_PC_ITEMS = [
    ("empty", ""),
    ("xmtp-lower", "xmtp group"),
    ("e2ee", "e2ee enabled"),
    ("wasm", "loading wasm"),
    ("websocket", "websocket closed"),
    ("json", "invalid json"),
    ("rpc", "rpc timeout"),
    ("api-token", "call api now"),
    ("api-in-rapid", "rapid reply"),
    ("uuid", "uuid missing"),
    ("mls", "mls epoch"),
    ("sdk-token", "using sdk"),
    ("sdk-subword", "sdktest"),
    ("endpoint", "bad endpoint"),
    ("payload", "empty payload"),
    ("mutation", "mutation failed"),
    ("redemption-id", "redemption_id=1"),
    ("workstate-lower", "workstate changed"),
    ("workstate-camel", "workState ok"),
    ("clean-zh-1", "有 2 件事等你处理。"),
    ("clean-zh-2", "加密房间已就绪"),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_is_plain_home_copy", (
    "export const BANNED_HOME_JARGON = [",
    "export function isPlainHomeCopy(text: string): boolean {",
    "new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`, \"iu\")",
), observable_rows(computed_rows(HW_PC_ITEMS, _hw_plain_copy_model), _hw_plain_copy_model, HW_PC_FAULTS),
    _hw_plain_copy_model, HW_PC_FAULTS, gap=1500)


def _hw_dedupe_model(items, fault):
    seen_ids = set()
    seen_red = set()
    out = []
    for item_id, kind, red_id in items:
        if fault != "skip-id-dedupe" and item_id in seen_ids:
            continue
        if kind == "approval" and fault != "skip-redemption-dedupe":
            if red_id in seen_red:
                continue
            seen_red.add(red_id)
        seen_ids.add(item_id)
        out.append(item_id)
    return tuple(out)


HW_DD_FAULTS = ("skip-id-dedupe", "skip-redemption-dedupe")
HW_DD_ITEMS = [
    ("dup-id", (("a", "approval", "r1"), ("a", "approval", "r2"))),
    ("dup-redemption", (("a", "approval", "r1"), ("b", "approval", "r1"))),
    ("mixed-redemption", (("a", "approval", "r1"), ("b", "blocked", "r1"), ("c", "approval", "r1"))),
    ("dup-blocked-id", (("b1", "blocked", "r1"), ("b1", "blocked", "r1"))),
    ("distinct-all", (("a", "approval", "r1"), ("b", "approval", "r2"), ("c", "needsReview", "r3"))),
    ("dup-both", (("a", "approval", "r1"), ("a", "approval", "r1"), ("b", "approval", "r1"))),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_dedupe_attention_items", (
    "export function dedupeAttentionItems(items: readonly AttentionItemVm[]): AttentionItemVm[] {",
    "if (seenIds.has(item.id)) continue;",
    'if (item.kind === "approval") {',
    "if (seenRedemptions.has(item.redemptionId)) continue;",
), observable_rows(computed_rows(HW_DD_ITEMS, _hw_dedupe_model), _hw_dedupe_model, HW_DD_FAULTS),
    _hw_dedupe_model, HW_DD_FAULTS, gap=1000)


def _hw_bucket_eval(state, fault):
    kind, has_attention = state
    if fault == "review-as-working":
        if has_attention or kind == "decide":
            return "attention"
        if kind in ("working", "review"):
            return "working"
        return "steady"
    if has_attention and fault != "ignore-attention":
        return "attention"
    if kind in ("decide", "review"):
        return "attention"
    if kind == "working":
        return "working"
    return "steady"


HW_BK_FAULTS = ("ignore-attention", "review-as-working")
HW_BK_ITEMS = [
    (f"k-{k}-a{int(a)}", (k, a))
    for k in (None, "idle", "working", "review", "decide")
    for a in (False, True)
]

matrix(HOME_WORKSPACE_TS, "m136_hw_classify_room_bucket", (
    "export function classifyRoomBucket(",
    'if (hasActiveAttention || status?.kind === "decide" || status?.kind === "review") {',
    'return "attention";',
    'if (status?.kind === "working") {',
    'return "working";',
    'return "steady";',
), observable_rows(computed_rows(HW_BK_ITEMS, _hw_bucket_eval), _hw_bucket_eval, HW_BK_FAULTS),
    _hw_bucket_eval, HW_BK_FAULTS, gap=800)


def _hw_filter_model(state, fault):
    flt, is_owner, has_user, kind, has_att, unread, mentioned = state
    if flt == "all":
        return True
    if flt == "pending":
        return has_att if fault == "pending-only-att" else (has_att or kind == "decide")
    if flt == "working":
        return kind == "working"
    if flt == "review":
        return kind == "review"
    if flt == "mine":
        return is_owner if fault == "mine-ignore-user" else (has_user and is_owner)
    if flt == "new":
        return unread if fault == "new-only-unread" else (unread or has_att)
    return mentioned


HW_FM_FAULTS = ("pending-only-att", "mine-ignore-user", "new-only-unread")
HW_FM_ITEMS = [
    (f"{flt}-o{int(o)}-u{int(u)}-k{k}-a{int(a)}-r{int(r)}-m{int(m)}", (flt, o, u, k, a, r, m))
    for flt in ("pending", "mine", "new")
    for o, u in ((True, True), (True, False), (False, True))
    for k in ("idle", "decide")
    for a in (False, True)
    for r in (False, True)
    for m in (False,)
]

matrix(HOME_WORKSPACE_TS, "m136_hw_matches_home_filter", (
    "export function matchesHomeFilter<TRoom extends Pick<Room, \"id\" | \"created_by\">>(",
    'case "pending":',
    'return hasAttention || status?.kind === "decide";',
    'case "mine":',
    "return Boolean(currentUserId) && room.created_by === currentUserId;",
    'case "new":',
    "return unreadRoomIds.has(room.id) || hasAttention;",
    'case "mentions":',
), observable_rows(computed_rows(HW_FM_ITEMS, _hw_filter_model), _hw_filter_model, HW_FM_FAULTS),
    _hw_filter_model, HW_FM_FAULTS, gap=1500)


_STATUS_RANK = {"decide": 0, "review": 1, "working": 2, "idle": 3}


def _hw_sort_pair_model(state, fault):
    l_id, l_kind, l_ms, r_id, r_kind, r_ms = state
    if fault == "ignore-rank":
        rd = 0
    else:
        rd = _STATUS_RANK[l_kind] - _STATUS_RANK[r_kind]
    if rd != 0:
        return l_id if rd < 0 else r_id
    if l_ms != r_ms:
        if fault == "oldest-first":
            return l_id if l_ms < r_ms else r_id
        return l_id if l_ms > r_ms else r_id
    if fault == "id-desc":
        return l_id if l_id > r_id else r_id
    return l_id if l_id < r_id else r_id


HW_SP_FAULTS = ("ignore-rank", "oldest-first", "id-desc")
HW_SP_ITEMS = [
    ("decide-vs-idle", ("a", "idle", 200, "b", "decide", 100)),
    ("review-vs-working", ("a", "working", 300, "b", "review", 100)),
    ("working-vs-idle", ("a", "working", 100, "b", "idle", 999)),
    ("same-rank-newer-left", ("a", "idle", 200, "b", "idle", 100)),
    ("same-rank-newer-right", ("a", "working", 100, "b", "working", 200)),
    ("tie-id-asc", ("alpha", "decide", 500, "beta", "decide", 500)),
    ("tie-id-reversed", ("zeta", "review", 500, "alpha", "review", 500)),
    ("decide-vs-review", ("a", "review", 900, "b", "decide", 10)),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_sort_home_rooms", (
    "export function sortHomeRooms<TRoom extends Pick<Room, \"id\" | \"created_at\">>(",
    "if (rankDiff !== 0) return rankDiff;",
    "if (leftMs !== rightMs) return rightMs - leftMs;",
    "return left.id.localeCompare(right.id);",
), observable_rows(computed_rows(HW_SP_ITEMS, _hw_sort_pair_model), _hw_sort_pair_model, HW_SP_FAULTS),
    _hw_sort_pair_model, HW_SP_FAULTS, gap=1000)


def _hw_options_summary_model(state, fault):
    total_att, working_rooms, room_len, mentions, include_mentions, archived = state
    show_mentions = (include_mentions and mentions > 0) if fault == "and-mentions" else (include_mentions or mentions > 0)
    safe_archived = archived if fault == "no-clamp-archived" else max(0, int(archived))
    if total_att > 0:
        headline = f"pending:{total_att}"
    elif working_rooms > 0 and fault != "skip-working-headline":
        headline = f"working:{working_rooms}"
    elif room_len == 0:
        headline = "empty"
    else:
        headline = "calm"
    is_all_clear = total_att == 0
    return (show_mentions, safe_archived, is_all_clear, headline)


HW_OS_FAULTS = ("and-mentions", "no-clamp-archived", "skip-working-headline")
HW_OS_ITEMS = [
    (f"ta{ta}-w{w}-r{r}-m{m}-im{int(im)}-ar{ar}", (ta, w, r, m, im, ar))
    for ta, w, r in ((2, 1, 3), (0, 2, 2), (0, 0, 0), (0, 0, 4))
    for m, im in ((0, False), (1, False), (0, True))
    for ar in (-1, 0, 3)
    if ar in (-1, 3) or (m, im) == (1, False) or (ta, w, r) == (0, 2, 2)
]

matrix(HOME_WORKSPACE_TS, "m136_hw_filter_options_and_summary", (
    "export function buildHomeFilterOptions(",
    "if (includeMentions || counts.mentions > 0) {",
    "export function summarizeHomeWorkspace({",
    "const safeArchived = Math.max(0, Math.trunc(archivedCount));",
    "const isAllClear = totalAttention === 0;",
    "headline = `有 ${totalAttention} 件事等你处理。`;",
), observable_rows(computed_rows(HW_OS_ITEMS, _hw_options_summary_model), _hw_options_summary_model, HW_OS_FAULTS),
    _hw_options_summary_model, HW_OS_FAULTS, gap=2500)


def _hw_empty_and_badge_model(state, fault):
    flt, has_search, count, cap, status_kind, badge_count, populated_len = state
    if has_search:
        empty_meta = (True, False, "search")
    elif flt == "all":
        empty_meta = (False, True, "all")
    elif flt == "mine":
        empty_meta = (True, True, "mine")
    else:
        empty_meta = (True, False, flt)
    safe = max(0, int(count))
    safe_cap = max(1, int(cap))
    compact = f"{safe_cap}+" if (safe > safe_cap and fault != "strict-gte-cap") else (f"{safe_cap}+" if safe >= safe_cap and fault == "strict-gte-cap" else str(safe))
    if badge_count > 1 and (fault == "badge-on-idle" or status_kind != "idle"):
        badge = f"{status_kind}:{compact}"
    else:
        badge = status_kind
    show_grouped = (flt == "all" and not has_search and populated_len > 1)
    if fault == "group-when-single":
        show_grouped = (flt == "all" and not has_search and populated_len >= 1)
    return (empty_meta, compact, badge, show_grouped)


HW_EB_FAULTS = ("strict-gte-cap", "badge-on-idle", "group-when-single")
HW_EB_ITEMS = [
    ("cap-eq-99", ("all", False, 99, 99, "decide", 1, 2)),
    ("cap-gt-99", ("all", False, 100, 99, "decide", 2, 1)),
    ("cap-eq-10", ("pending", False, 10, 10, "working", 3, 2)),
    ("idle-count-5", ("mine", False, 5, 99, "idle", 5, 0)),
    ("review-count-2", ("review", False, 2, 99, "review", 2, 2)),
    ("search-all-group", ("all", True, 0, 99, "idle", 2, 2)),
    ("all-single-bucket", ("all", False, 1, 99, "decide", 2, 1)),
    ("all-two-buckets", ("all", False, 12, 12, "working", 2, 2)),
    ("neg-count-cap", ("all", False, -3, 0, "idle", 4, 1)),
    ("custom-cap-5", ("new", False, 5, 5, "review", 5, 3)),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_empty_badge_and_grouping", (
    "export function homeEmptyStateCopy(",
    "export function formatCompactCount(count: number, cap = 99): string {",
    "return safe > safeCap ? `${safeCap}+` : String(safe);",
    "export function formatRoomStatusBadge(status: HomeRoomStatusVm): string {",
    'if (status.count > 1 && status.kind !== "idle") {',
    'showGroupedRooms: filter === "all" && !trimmedSearch && populatedBuckets.length > 1,',
), observable_rows(computed_rows(HW_EB_ITEMS, _hw_empty_and_badge_model), _hw_empty_and_badge_model, HW_EB_FAULTS),
    _hw_empty_and_badge_model, HW_EB_FAULTS, gap=3500)


# ==============================================================================
# 6. frontend/src/pages/HomePage.tsx
# ==============================================================================

def _hp_onboarding_model(state, fault):
    loading, error, dismissed, all_complete, rooms_len, has_agent, pending, waiting, done_count = state
    show_onb = (not loading and not error and not dismissed and not all_complete)
    if fault == "show-on-error":
        show_onb = (not loading and not dismissed and not all_complete)
    show_first = show_onb and rooms_len == 0
    needs_assist = show_onb and rooms_len > 0 and not has_agent
    if fault == "collapse-done-3":
        collapse = pending > 0 or waiting > 0 or done_count >= 3
    else:
        collapse = pending > 0 or waiting > 0 or done_count >= 2
    return (show_onb, show_first, needs_assist, collapse)


HP_OB_FAULTS = ("show-on-error", "collapse-done-3")
HP_OB_ITEMS = [
    ("normal-empty", (False, False, False, False, 0, False, 0, 0, 0)),
    ("error-empty", (False, True, False, False, 0, False, 0, 0, 0)),
    ("error-rooms", (False, True, False, False, 1, False, 0, 0, 1)),
    ("loading", (True, False, False, False, 0, False, 0, 0, 0)),
    ("dismissed", (False, False, True, False, 1, False, 0, 0, 1)),
    ("complete", (False, False, False, True, 2, True, 0, 0, 3)),
    ("done-2-collapse", (False, False, False, False, 1, True, 0, 0, 2)),
    ("done-1-expanded", (False, False, False, False, 1, False, 0, 0, 1)),
    ("pending-collapse", (False, False, False, False, 1, False, 1, 0, 1)),
    ("waiting-collapse", (False, False, False, False, 1, False, 0, 1, 1)),
    ("done-2-with-pending", (False, False, False, False, 2, True, 2, 0, 2)),
    ("needs-assistant", (False, False, False, False, 3, False, 0, 0, 1)),
]

matrix(HOME_PAGE_TSX, "m136_hp_onboarding_and_collapse", (
    "const showOnboarding =",
    "!roomsLoading && !roomsError && !onboardingDismissed && !onboardingProgress.allComplete;",
    "const showFirstTimeOnboarding = showOnboarding && rooms.length === 0;",
    "const needsAssistantStart = showOnboarding && rooms.length > 0 && !onboardingProgress.hasAgentSeat;",
    "const shouldCollapseOnboarding = totalPending > 0 || homeStatusSummary.waitingCount > 0 || onboardingDoneCount >= 2;",
), observable_rows(computed_rows(HP_OB_ITEMS, _hp_onboarding_model), _hp_onboarding_model, HP_OB_FAULTS),
    _hp_onboarding_model, HP_OB_FAULTS, gap=800)


def _hp_greeting_and_legacy_model(state, fault):
    hour, home_summary_kind, delete_status = state
    if fault == "greeting-lte-12":
        greet = "am" if hour <= 12 else ("pm" if hour < 18 else "eve")
    else:
        greet = "am" if hour < 12 else ("pm" if hour < 18 else "eve")
    if fault == "legacy-on-undefined":
        use_legacy = home_summary_kind in ("null", "undefined")
    else:
        use_legacy = (home_summary_kind == "null")
    if delete_status == 403:
        del_outcome = "forbidden"
    elif 200 <= delete_status < 300:
        del_outcome = "ok"
    elif delete_status == 0:
        del_outcome = "network"
    else:
        del_outcome = "failed"
    return (greet, use_legacy, del_outcome)


HP_GL_FAULTS = ("greeting-lte-12", "legacy-on-undefined")
HP_GL_ITEMS = [
    ("h0-null-200", (0, "null", 200)),
    ("h11-undef-403", (11, "undefined", 403)),
    ("h12-present-500", (12, "present", 500)),
    ("h12-undef-200", (12, "undefined", 200)),
    ("h17-null-0", (17, "null", 0)),
    ("h18-present-403", (18, "present", 403)),
    ("h23-undef-204", (23, "undefined", 204)),
]

matrix(HOME_PAGE_TSX, "m136_hp_greeting_legacy_and_delete", (
    "const useLegacyHome = homeSummary === null;",
    'if (res.status === 403) {',
    'setActionError("只有房主可以删除房间。");',
    'const greeting = hour < 12 ? "上午好" : hour < 18 ? "下午好" : "晚上好";',
), observable_rows(computed_rows(HP_GL_ITEMS, _hp_greeting_and_legacy_model), _hp_greeting_and_legacy_model, HP_GL_FAULTS),
    _hp_greeting_and_legacy_model, HP_GL_FAULTS, gap=36000)


def _hp_kbd_model(state, fault):
    composing, has_mod, editable_or_dialog, key, sel_mode, mention_size, hl_room, item_kind = state
    if composing and fault != "ignore-composing":
        return "noop"
    if has_mod and fault != "ignore-mod":
        return "noop"
    if editable_or_dialog:
        return "noop"
    if key == "escape" and sel_mode:
        return "exit_sel"
    if key == "/":
        return "focus_search"
    if key == "n":
        return "new_room"
    if key == "u":
        return "toggle_mentions" if mention_size > 0 else "undo"
    if key == "x" and not hl_room:
        return "toggle_item"
    if key in ("a", "r") and not hl_room:
        if sel_mode:
            return f"batch_{key}"
        return f"decide_{key}" if item_kind == "approval" else "noop"
    if key == "s" and not hl_room:
        if sel_mode:
            return "batch_s"
        return "snooze" if item_kind != "approval" else "noop"
    return "noop"


HP_KB_FAULTS = ("ignore-composing", "ignore-mod")
HP_KB_ITEMS = [
    ("composing-n", (True, False, False, "n", False, 0, False, "approval")),
    ("composing-slash", (True, False, False, "/", False, 0, False, "approval")),
    ("mod-n", (False, True, False, "n", False, 0, False, "approval")),
    ("mod-a", (False, True, False, "a", False, 0, False, "approval")),
    ("mod-u", (False, True, False, "u", False, 2, False, "approval")),
    ("clean-n", (False, False, False, "n", False, 0, False, "approval")),
    ("clean-u-mentions", (False, False, False, "u", False, 1, False, "approval")),
    ("clean-u-undo", (False, False, False, "u", False, 0, False, "approval")),
    ("clean-esc-sel", (False, False, False, "escape", True, 0, False, "approval")),
    ("clean-a-approval", (False, False, False, "a", False, 0, False, "approval")),
    ("clean-s-blocked", (False, False, False, "s", False, 0, False, "blocked")),
    ("clean-s-approval-noop", (False, False, False, "s", False, 0, False, "approval")),
    ("clean-a-blocked-noop", (False, False, False, "a", False, 0, False, "blocked")),
    ("clean-batch-s", (False, False, False, "s", True, 0, False, "approval")),
    ("editable-n", (False, False, True, "n", False, 0, False, "approval")),
]

matrix(HOME_PAGE_TSX, "m136_hp_keyboard_shortcut_guards", (
    "if (event.isComposing || event.keyCode === 229) return;",
    "if (event.metaKey || event.ctrlKey || event.altKey) return;",
    "if (isEditableShortcutTarget(event.target) || homeDialogIsOpen()) return;",
    'if (key === "escape" && attentionSelectionMode)',
    'if (item.kind === "approval" && (key === "a" || key === "r"))',
), observable_rows(computed_rows(HP_KB_ITEMS, _hp_kbd_model), _hp_kbd_model, HP_KB_FAULTS),
    _hp_kbd_model, HP_KB_FAULTS, gap=3000)


# ==============================================================================
# 7. frontend/src/components/home/HomeAttention.tsx
# ==============================================================================

def _ha_render_gates_model(state, fault):
    waiting_c, working_len, done_len, items_len, snoozed_len, sel_mode = state
    if fault == "pulse-always":
        show_pulse = True
    else:
        show_pulse = not (waiting_c == 0 and working_len == 0 and done_len == 0)
    show_att = not (items_len == 0 and snoozed_len == 0)
    show_snooze_capsule = show_att and snoozed_len > 0
    if fault == "batch-at-1":
        show_batch_btn = show_att and items_len >= 1
    else:
        show_batch_btn = show_att and items_len >= 2
    return (show_pulse, show_att, show_snooze_capsule, show_batch_btn, sel_mode)


HA_RG_FAULTS = ("pulse-always", "batch-at-1")
HA_RG_ITEMS = [
    ("all-zero", (0, 0, 0, 0, 0, False)),
    ("pulse-waiting", (1, 0, 0, 1, 0, False)),
    ("pulse-working", (0, 1, 0, 1, 0, False)),
    ("pulse-done", (0, 0, 1, 0, 1, False)),
    ("two-items-batch", (2, 0, 0, 2, 0, False)),
    ("one-item-no-batch", (1, 0, 0, 1, 1, True)),
    ("snoozed-only", (0, 0, 0, 0, 2, False)),
    ("three-items", (1, 1, 1, 3, 2, True)),
]

matrix(HOME_ATTENTION_TSX, "m136_ha_pulse_and_batch_gates", (
    "if (waitingCount === 0 && workingItems.length === 0 && completedItems.length === 0) return null;",
    "if (items.length === 0 && snoozedItems.length === 0) return null;",
    "{snoozedItems.length > 0 && (",
    "{items.length >= 2 && (",
), observable_rows(computed_rows(HA_RG_ITEMS, _ha_render_gates_model), _ha_render_gates_model, HA_RG_FAULTS),
    _ha_render_gates_model, HA_RG_FAULTS, gap=5000)


def _ha_item_actions_model(state, fault):
    kind, decision_status, batch_size, sel_mode = state
    if fault == "actions-while-waiting":
        decide_vis = (kind == "approval")
    else:
        decide_vis = (kind == "approval") and (decision_status in (None, "failed"))
    show_undo = (decision_status == "waiting") and (batch_size == 1 if fault != "undo-in-batch" else True)
    if fault == "snooze-on-approval":
        show_snooze = (not sel_mode)
    else:
        show_snooze = (not sel_mode) and (kind != "approval")
    show_expand = not sel_mode
    return (decide_vis, show_undo, show_snooze, show_expand)


HA_IA_FAULTS = ("actions-while-waiting", "undo-in-batch", "snooze-on-approval")
HA_IA_ITEMS = [
    (f"{k}-{ds or 'none'}-b{bs}-s{int(sm)}", (k, ds, bs, sm))
    for k in ("approval", "blocked", "needsReview")
    for ds in (None, "waiting", "submitting", "failed")
    for bs in (1, 2)
    for sm in (False, True)
    if not (k != "approval" and ds is not None)
    if not (ds in (None, "failed") and bs == 2)
]

matrix(HOME_ATTENTION_TSX, "m136_ha_item_decision_and_snooze_gates", (
    'const decisionActionsVisible = item.kind === "approval" && (!decisionState || decisionState.status === "failed");',
    "{decisionBatchSize === 1 && (",
    '{!selectionMode && item.kind !== "approval" && (',
    "{!selectionMode && (",
), observable_rows(computed_rows(HA_IA_ITEMS, _ha_item_actions_model), _ha_item_actions_model, HA_IA_FAULTS),
    _ha_item_actions_model, HA_IA_FAULTS, gap=3500)


# ==============================================================================
# 8. frontend/src/components/home/HomeRoomCard.tsx
# ==============================================================================

def _hr_card_state_model(state, fault):
    is_owner, has_group, att_kind, pending_count, live_seats, archived = state
    if att_kind is not None:
        vis_kind = att_kind
    elif pending_count > 0:
        vis_kind = "decide"
    else:
        vis_kind = None
    tone = vis_kind if vis_kind is not None else "idle"
    dot = "attention" if tone == "decide" else ("working" if tone == "working" else ("done" if tone == "review" else "idle"))
    show_lock = has_group
    show_delete = True if fault == "delete-non-owner" else is_owner
    hide_idle_badge = (tone == "idle" and live_seats == 0) if fault != "show-empty-idle-badge" else False
    archive_label = "restore" if archived else "archive"
    if fault == "invert-archive-label":
        archive_label = "archive" if archived else "restore"
    return (tone, dot, show_lock, show_delete, hide_idle_badge, archive_label)


HR_CS_FAULTS = ("delete-non-owner", "show-empty-idle-badge", "invert-archive-label")
HR_CS_ITEMS = [
    (f"o{int(o)}-g{int(g)}-k{k or 'none'}-p{p}-l{ls}-a{int(a)}", (o, g, k, p, ls, a))
    for o in (False, True)
    for g in (False, True)
    for k in (None, "idle", "working", "review", "decide")
    for p in (0, 2)
    for ls in (0, 1)
    for a in (False, True)
    if (k is None or p == 0) and not (k in ("working", "review", "decide") and ls == 1)
]

matrix(HOME_ROOM_CARD_TSX, "m136_hr_card_owner_badge_and_archive", (
    "const isOwner = Boolean(currentUserId && room.created_by === currentUserId);",
    "const isGroupReady = Boolean(room.xmtp_group_id);",
    'const visibleAttention = attention ?? (pendingCount > 0',
    'visibleAttention.kind === "idle" && liveSeats.length === 0 ? " sr-only" : ""',
    'title={archived ? "恢复到房间列表" : "收进已完成"}',
    '{isOwner && <button type="button" className="wb-room-card__delete"',
), observable_rows(computed_rows(HR_CS_ITEMS, _hr_card_state_model), _hr_card_state_model, HR_CS_FAULTS),
    _hr_card_state_model, HR_CS_FAULTS, gap=3000)


# ==============================================================================
# 9. frontend/src/components/layout/ShellSidebar.tsx
# ==============================================================================

def _ss_summary_and_empty_model(state, fault):
    rooms_len, rooms_ready, decide_c, working_c, review_c = state
    if fault == "empty-before-ready":
        show_empty = (rooms_len == 0)
    else:
        show_empty = (rooms_len == 0 and rooms_ready)
    show_strip = not (decide_c == 0 and working_c == 0 and review_c == 0)
    chip_decide = decide_c > 0
    chip_working = working_c > 0
    if fault == "always-review-chip":
        chip_review = review_c > 0
    else:
        chip_review = (decide_c == 0 and working_c == 0 and review_c > 0)
    return (show_empty, show_strip, chip_decide, chip_working, chip_review)


SS_SE_FAULTS = ("empty-before-ready", "always-review-chip")
SS_SE_ITEMS = [
    ("not-ready-empty", (0, False, 0, 0, 0)),
    ("ready-empty", (0, True, 0, 0, 0)),
    ("nonempty-all-zero", (2, True, 0, 0, 0)),
    ("review-only", (2, True, 0, 0, 3)),
    ("decide-and-review", (2, True, 1, 0, 2)),
    ("working-and-review", (2, True, 0, 2, 1)),
    ("all-three", (3, True, 1, 2, 3)),
    ("decide-only", (1, True, 4, 0, 0)),
    ("working-only", (1, True, 0, 5, 0)),
]

matrix(SHELL_SIDEBAR_TSX, "m136_ss_empty_gate_and_summary_strip", (
    '{rooms.length === 0 && roomsReady && <p className="app-rail__empty">还没有房间</p>}',
    "if (summary.decideCount === 0 && summary.workingCount === 0 && summary.reviewCount === 0) return null;",
    "{summary.decideCount > 0 && (",
    "{summary.workingCount > 0 && (",
    "{summary.decideCount === 0 && summary.workingCount === 0 && summary.reviewCount > 0 && (",
), observable_rows(computed_rows(SS_SE_ITEMS, _ss_summary_and_empty_model), _ss_summary_and_empty_model, SS_SE_FAULTS),
    _ss_summary_and_empty_model, SS_SE_FAULTS, gap=2500)


def _ss_hint_and_link_close_model(state, fault):
    dismissed, has_assistant_sc, default_prevented, button, has_mod, on_link = state
    if fault == "hide-assistant-hint":
        show_hint = not dismissed
    else:
        show_hint = (not dismissed) or has_assistant_sc
    if fault == "close-on-mod-click":
        closes = (not default_prevented) and button == 0 and on_link
    else:
        closes = (not default_prevented) and button == 0 and (not has_mod) and on_link
    return (show_hint, closes)


SS_HL_FAULTS = ("hide-assistant-hint", "close-on-mod-click")
SS_HL_ITEMS = [
    ("hint-dismissed-assist", (True, True, False, 0, False, True)),
    ("hint-dismissed-normal", (True, False, False, 0, False, True)),
    ("hint-open-normal", (False, False, False, 0, False, False)),
    ("click-mod-link", (False, False, False, 0, True, True)),
    ("click-right-link", (False, False, False, 2, False, True)),
    ("click-prevented-link", (False, False, True, 0, False, True)),
    ("click-plain-link", (False, False, False, 0, False, True)),
    ("click-mod-nonlink", (False, False, False, 0, True, False)),
]

matrix(SHELL_SIDEBAR_TSX, "m136_ss_keyboard_hint_and_close_on_link", (
    "if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.altKey || event.ctrlKey || event.shiftKey) return;",
    'if (event.target instanceof Element && event.target.closest("a[href]")) onNavigate?.();',
    "if (dismissed && !assistantShortcuts) return null;",
), observable_rows(computed_rows(SS_HL_ITEMS, _ss_hint_and_link_close_model), _ss_hint_and_link_close_model, SS_HL_FAULTS),
    _ss_hint_and_link_close_model, SS_HL_FAULTS, gap=5500)


# ==============================================================================
# 10. Additional high-signal Wave 190C / 191C contracts (expanding past 540+)
# ==============================================================================

def _of_scenario_and_chip_model(state, fault):
    scenario, focus = state
    expected_focus = "checklist" if scenario == "solo" else "meeting"
    if fault == "swap-scenario-focus":
        expected_focus = "meeting" if scenario == "solo" else "checklist"
    chip_labels = {"checklist": "整理待办", "meeting": "会议开场", "summary": "重点总结"}
    if fault == "rename-summary-chip":
        chip_labels["summary"] = "摘要"
    return (expected_focus, chip_labels[focus], focus == expected_focus)


OF_SC_FAULTS = ("swap-scenario-focus", "rename-summary-chip")
OF_SC_ITEMS = [
    (f"{sc}-{fo}", (sc, fo))
    for sc in ("solo", "team")
    for fo in ("checklist", "meeting", "summary")
]

matrix(ONBOARDING_FLOW_TS, "m136_of_scenario_starter_and_practice_chips", (
    "export const ONBOARDING_SCENARIOS:",
    'starterFocus: "checklist",',
    'starterFocus: "meeting",',
    "export const PRACTICE_CHIP_OPTIONS:",
    'label: "整理待办",',
    'label: "会议开场",',
    'label: "重点总结",',
), observable_rows(computed_rows(OF_SC_ITEMS, _of_scenario_and_chip_model), _of_scenario_and_chip_model, OF_SC_FAULTS),
    _of_scenario_and_chip_model, OF_SC_FAULTS, gap=5500)


def _lp_apply_auth_error_model(msg, fault):
    if "账号或密码错误" in msg and fault != "skip-bad-creds-route":
        return "password"
    if ("用户名已被注册" in msg or "用户名格式" in msg) and fault != "skip-username-route":
        return "identifier"
    if "邮箱" in msg and fault != "email-as-global":
        return "email"
    if "密码" in msg:
        return "password"
    return "global"


LP_AE_FAULTS = ("skip-bad-creds-route", "skip-username-route", "email-as-global")
LP_AE_ITEMS = [
    ("bad-creds", "账号或密码错误，请检查后重试"),
    ("dup-username", "这个用户名已被注册，请换一个"),
    ("bad-username-fmt", "用户名格式不正确"),
    ("bad-email", "请输入有效的邮箱地址"),
    ("bad-email-and-pw", "邮箱与密码均需填写"),
    ("bad-pw", "密码至少需要 8 位字符"),
    ("dup-user-and-email", "用户名已被注册或邮箱冲突"),
    ("network", "网络连接异常，请稍后重试"),
    ("inactive", "该账号已被停用，请换用其他账号"),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_apply_auth_error_routing", (
    "function applyAuthError(err: unknown, fallback: string) {",
    'if (message.includes("账号或密码错误")) {',
    'if (message.includes("用户名已被注册") || message.includes("用户名格式")) {',
    'if (message.includes("邮箱")) {',
    'if (message.includes("密码")) {',
), observable_rows(computed_rows(LP_AE_ITEMS, _lp_apply_auth_error_model), _lp_apply_auth_error_model, LP_AE_FAULTS),
    _lp_apply_auth_error_model, LP_AE_FAULTS, gap=1000)


def _lp_otp_kbd_and_send_model(state, fault):
    composing, key_code, key, index, has_digit, sending, cooldown, email = state
    if (composing or key_code == 229) and fault != "ignore-ime":
        kbd = "ignore"
    elif key == "Backspace" and not has_digit and index > 0:
        kbd = "move_left_clear"
    elif key == "ArrowLeft" and index > 0:
        kbd = "move_left"
    elif key == "ArrowRight" and index < 5:
        kbd = "move_right"
    else:
        kbd = "noop"
    if fault == "allow-send-during-cooldown":
        send_disabled = sending or not email.strip()
    elif fault == "allow-send-empty-email":
        send_disabled = sending or cooldown > 0
    else:
        send_disabled = sending or cooldown > 0 or not email.strip()
    return (kbd, send_disabled)


LP_OK_FAULTS = ("ignore-ime", "allow-send-during-cooldown", "allow-send-empty-email")
LP_OK_ITEMS = [
    ("ime-backspace", (True, 0, "Backspace", 2, False, False, 0, "a@b.co")),
    ("kc229-arrowleft", (False, 229, "ArrowLeft", 2, False, False, 0, "a@b.co")),
    ("bs-empty-mid", (False, 8, "Backspace", 2, False, False, 0, "a@b.co")),
    ("bs-empty-zero", (False, 8, "Backspace", 0, False, False, 0, "a@b.co")),
    ("bs-filled-mid", (False, 8, "Backspace", 2, True, False, 0, "a@b.co")),
    ("left-mid", (False, 37, "ArrowLeft", 1, True, False, 0, "a@b.co")),
    ("right-last", (False, 39, "ArrowRight", 5, False, False, 0, "a@b.co")),
    ("right-mid", (False, 39, "ArrowRight", 4, False, False, 0, "a@b.co")),
    ("send-cooldown", (False, 0, "a", 0, False, False, 30, "a@b.co")),
    ("send-empty-email", (False, 0, "a", 0, False, False, 0, "   ")),
    ("send-sending", (False, 0, "a", 0, False, True, 0, "a@b.co")),
    ("send-ready", (False, 0, "a", 0, False, False, 0, "a@b.co")),
    ("send-cd-and-empty", (False, 0, "a", 0, False, False, 10, "")),
    ("ime-right", (True, 229, "ArrowRight", 1, False, False, 0, "a@b.co")),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_otp_keydown_and_send_gate", (
    "if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;",
    'if (event.key === "Backspace" && !value[index] && index > 0) {',
    'else if (event.key === "ArrowLeft" && index > 0) {',
    'else if (event.key === "ArrowRight" && index < OTP_LENGTH - 1) {',
    "disabled={sendingCode || activeCooldown > 0 || !email.trim()}",
), observable_rows(computed_rows(LP_OK_ITEMS, _lp_otp_kbd_and_send_model), _lp_otp_kbd_and_send_model, LP_OK_FAULTS),
    _lp_otp_kbd_and_send_model, LP_OK_FAULTS, gap=22000)


def _lp_mode_submit_and_pill_model(state, fault):
    mode, submitting, next_path = state
    if fault == "always-show-pill":
        pill = True
    else:
        pill = next_path.startswith("/rooms/")
    if submitting:
        label = "正在登录…" if mode == "login" else "正在创建账户…"
    else:
        label = "登录" if mode == "login" else "创建账户并继续"
    if fault == "swap-mode-label":
        label = "登录" if mode == "register" else "创建账户并继续"
    return (pill, label, submitting)


LP_MS_FAULTS = ("always-show-pill", "swap-mode-label")
LP_MS_ITEMS = [
    (f"{m}-s{int(s)}-p{pi}", (m, s, p))
    for m in ("login", "register")
    for s in (False, True)
    for pi, p in enumerate(("/home", "/rooms/r1", "/rooms/r2?invite=k", "/settings"))
]

matrix(LOGIN_PAGE_TSX, "m136_lp_invite_pill_and_submit_state", (
    'const hasInviteTarget = nextPath.startsWith("/rooms/");',
    "{hasInviteTarget && (",
    "aria-busy={submitting}",
    "disabled={submitting}",
    '? mode === "login" ? "正在登录…" : "正在创建账户…"',
    ': mode === "login" ? "登录" : "创建账户并继续"',
), observable_rows(computed_rows(LP_MS_ITEMS, _lp_mode_submit_and_pill_model), _lp_mode_submit_and_pill_model, LP_MS_FAULTS),
    _lp_mode_submit_and_pill_model, LP_MS_FAULTS, gap=12000)


def _hw_sidebar_summary_model(rooms, fault):
    decide_c = review_c = working_c = unread_c = pinned_c = 0
    for status, pinned, unread in rooms:
        if status == "decide":
            decide_c += 1
        elif status == "review":
            review_c += 1
        elif status == "working":
            working_c += 1
        if unread > 0 or fault == "add-negative-unread":
            unread_c += int(unread)
        if pinned:
            pinned_c += 1
    if fault == "include-working-in-attention":
        att_total = decide_c + review_c + working_c
    else:
        att_total = decide_c + review_c
    return (len(rooms), decide_c, review_c, working_c, unread_c, pinned_c, att_total)


HW_SS_FAULTS = ("add-negative-unread", "include-working-in-attention")
HW_SS_ITEMS = [
    ("empty", ()),
    ("all-statuses", (("decide", True, 2), ("review", False, 1), ("working", True, 3), ("idle", False, 0))),
    ("neg-unread", (("idle", False, -5), ("decide", False, 3))),
    ("float-unread", (("review", True, 2.9), ("working", False, 1.8))),
    ("only-working", (("working", False, 0), ("working", True, 1))),
    ("only-decide-review", (("decide", True, 0), ("review", True, 0))),
    ("mixed-neg-zero", (("working", False, -2), ("idle", True, 0))),
    ("all-pinned", (("decide", True, 1), ("working", True, 2))),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_summarize_sidebar_rooms", (
    "export function summarizeSidebarRooms(",
    'if (room.status === "decide") decideCount += 1;',
    'else if (room.status === "review") reviewCount += 1;',
    'else if (room.status === "working") workingCount += 1;',
    "if (room.unread > 0) unreadCount += Math.trunc(room.unread);",
    "attentionTotal: decideCount + reviewCount,",
), observable_rows(computed_rows(HW_SS_ITEMS, _hw_sidebar_summary_model), _hw_sidebar_summary_model, HW_SS_FAULTS),
    _hw_sidebar_summary_model, HW_SS_FAULTS, gap=1200)


def _hw_empty_all_filters_model(state, fault):
    flt, has_search = state
    if has_search and fault != "ignore-search":
        return ("search", True, False)
    if flt == "all":
        return ("all", False, True)
    if flt == "mine":
        return ("mine", True, False if fault == "mine-no-create" else True)
    return (flt, True, False)


HW_EA_FAULTS = ("ignore-search", "mine-no-create")
HW_EA_ITEMS = [
    (f"{flt}-s{int(s)}", (flt, s))
    for flt in ("all", "pending", "working", "review", "mine", "new", "mentions")
    for s in (False, True)
]

matrix(HOME_WORKSPACE_TS, "m136_hw_empty_state_all_filters", (
    "export function homeEmptyStateCopy(",
    "if (hasSearch) {",
    'case "pending":',
    'case "working":',
    'case "review":',
    'case "mentions":',
    'case "mine":',
    'case "new":',
    'case "all":',
), observable_rows(computed_rows(HW_EA_ITEMS, _hw_empty_all_filters_model), _hw_empty_all_filters_model, HW_EA_FAULTS),
    _hw_empty_all_filters_model, HW_EA_FAULTS, gap=3000)


def _hw_bucket_meta_model(bucket, fault):
    meta = {
        "attention": ("需要你处理", "拍板或验收"),
        "working": ("正在干活", "助手处理中"),
        "steady": ("全部房间", "安静待命"),
    }
    if fault == "swap-working-steady":
        meta["working"], meta["steady"] = meta["steady"], meta["working"]
    return meta[bucket]


HW_BM_FAULTS = ("swap-working-steady",)
HW_BM_ITEMS = [("attention", "attention"), ("working", "working"), ("steady", "steady")]

matrix(HOME_WORKSPACE_TS, "m136_hw_home_bucket_meta", (
    "export function homeBucketMeta(bucket: HomeRoomBucket):",
    'case "attention":',
    'case "working":',
    'case "steady":',
), observable_rows(computed_rows(HW_BM_ITEMS, _hw_bucket_meta_model), _hw_bucket_meta_model, HW_BM_FAULTS),
    _hw_bucket_meta_model, HW_BM_FAULTS, gap=800)


def _hw_count_filter_rooms_model(rooms, fault):
    pending = working = review = mentions = 0
    for kind, has_att, has_mention in rooms:
        if (has_att and fault != "pending-skip-att") or kind == "decide":
            pending += 1
        if kind == "working":
            working += 1
        if kind == "review" or (fault == "review-includes-decide" and kind == "decide"):
            review += 1
        if has_mention:
            mentions += 1
    return (len(rooms), pending, working, review, mentions)


HW_CF_FAULTS = ("pending-skip-att", "review-includes-decide")
HW_CF_ITEMS = [
    ("att-on-idle", (("idle", True, False),)),
    ("decide-only", (("decide", False, False),)),
    ("working-mention", (("working", False, True), ("idle", False, False))),
    ("review-and-att", (("review", True, True), ("decide", True, False))),
    ("mixed-four", (("decide", False, False), ("review", False, True), ("working", True, False), ("idle", False, False))),
    ("empty", ()),
    ("att-on-working", (("working", True, True),)),
    ("all-idle-mentions", (("idle", False, True), ("idle", False, True))),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_count_home_filter_rooms", (
    "export function countHomeFilterRooms<TRoom extends Pick<Room, \"id\">>(",
    'if (activeAttentionRoomIds.has(room.id) || kind === "decide") pending += 1;',
    'if (kind === "working") working += 1;',
    'if (kind === "review") review += 1;',
    "if (mentionRoomIds.has(room.id)) mentions += 1;",
), observable_rows(computed_rows(HW_CF_ITEMS, _hw_count_filter_rooms_model), _hw_count_filter_rooms_model, HW_CF_FAULTS),
    _hw_count_filter_rooms_model, HW_CF_FAULTS, gap=1000)


def _hp_selectable_and_batch_model(state, fault):
    action, item_kinds, approval_statuses = state
    selectable = []
    for i, kind in enumerate(item_kinds):
        if kind != "approval":
            selectable.append(i)
            continue
        st = approval_statuses[i]
        if fault == "allow-submitting-select" or st not in ("waiting", "submitting"):
            selectable.append(i)
    if action == "snooze":
        batch_ok = len(item_kinds) > 0
    else:
        if fault == "allow-mixed-approve":
            batch_ok = any(k == "approval" for k in item_kinds)
        else:
            batch_ok = len(item_kinds) > 0 and all(k == "approval" for k in item_kinds)
    return (tuple(selectable), batch_ok)


HP_SB_FAULTS = ("allow-submitting-select", "allow-mixed-approve")
HP_SB_ITEMS = [
    ("approve-pure", ("approve", ("approval", "approval"), (None, "failed"))),
    ("approve-mixed", ("approve", ("approval", "blocked"), (None, None))),
    ("deny-mixed", ("deny", ("approval", "needsReview"), ("failed", None))),
    ("snooze-mixed", ("snooze", ("approval", "blocked", "needsReview"), (None, None, None))),
    ("waiting-excluded", ("approve", ("approval", "approval"), ("waiting", None))),
    ("submitting-excluded", ("approve", ("approval", "blocked"), ("submitting", None))),
    ("empty", ("approve", (), ())),
    ("deny-pure", ("deny", ("approval",), ("failed",))),
    ("submitting-only", ("deny", ("approval",), ("submitting",))),
    ("blocked-only-approve", ("approve", ("blocked",), (None,))),
]

matrix(HOME_PAGE_TSX, "m136_hp_selectable_and_batch_guard", (
    "const attentionSelectableItems = useMemo(() => activeAttentionItems.filter((item) => {",
    'if (item.kind !== "approval") return true;',
    'return state?.status !== "waiting" && state?.status !== "submitting";',
    "function executeTriageBatchAction(action: TriageBatchAction): boolean {",
    "if (approvalItems.length !== plan.items.length) return false;",
), observable_rows(computed_rows(HP_SB_ITEMS, _hp_selectable_and_batch_model), _hp_selectable_and_batch_model, HP_SB_FAULTS),
    _hp_selectable_and_batch_model, HP_SB_FAULTS, gap=14000)


def _ha_facts_hint_model(state, fault):
    kind, actor_kind = state
    if kind == "approval":
        hint = "undo_5s"
        if fault == "swap-actor-facts":
            actor_kind = "human" if actor_kind == "agent" else "agent"
        fact = "agent_rules" if actor_kind == "agent" else "collab_no_history"
    elif kind == "blocked":
        hint = "enter_room"
        fact = "stopped"
    else:
        hint = "record_checklist" if fault != "blocked-hint-on-review" else "enter_room"
        fact = "done_review"
    return (fact, hint)


HA_FH_FAULTS = ("swap-actor-facts", "blocked-hint-on-review")
HA_FH_ITEMS = [
    (f"{k}-{a}", (k, a))
    for k in ("approval", "blocked", "needsReview")
    for a in ("agent", "human")
]

matrix(HOME_ATTENTION_TSX, "m136_ha_attention_facts_and_hint", (
    "function attentionFacts(item: AttentionItemVm):",
    'if (item.kind === "approval") {',
    'return item.actor?.kind === "agent"',
    'if (item.kind === "blocked")',
    "function attentionHint(item: AttentionItemVm): string {",
    'if (item.kind === "approval") return "同意后 5 秒内可以撤销";',
), observable_rows(computed_rows(HA_FH_ITEMS, _ha_facts_hint_model), _ha_facts_hint_model, HA_FH_FAULTS),
    _ha_facts_hint_model, HA_FH_FAULTS, gap=1200)


def _hr_activity_summary_model(state, fault):
    has_latest, has_title, source, has_kind, has_desc, is_xmtp, has_group = state
    if has_latest:
        if has_title and fault != "skip-title":
            return "title"
        if source == "approval":
            return "approval"
        if source == "task_event":
            return "task_event"
        if has_kind:
            return "new_msg"
    if has_desc:
        return "desc"
    if is_xmtp and (not has_group) and fault != "ignore-xmtp-group-check":
        return "empty_xmtp"
    return "ready"


HR_AS_FAULTS = ("skip-title", "ignore-xmtp-group-check")
HR_AS_ITEMS = [
    ("latest-title", (True, True, "approval", True, True, True, True)),
    ("latest-approval", (True, False, "approval", True, True, True, True)),
    ("latest-task", (True, False, "task_event", True, True, True, True)),
    ("latest-kind", (True, False, "other", True, True, True, True)),
    ("latest-empty-desc", (True, False, "other", False, True, True, False)),
    ("no-latest-desc", (False, False, "other", False, True, True, False)),
    ("xmtp-no-group", (False, False, "other", False, False, True, False)),
    ("xmtp-with-group", (False, False, "other", False, False, True, True)),
    ("hub-no-group", (False, False, "other", False, False, False, False)),
    ("latest-title-no-desc", (True, True, "other", False, False, True, False)),
]

matrix(HOME_ROOM_CARD_TSX, "m136_hr_safe_activity_summary_priority", (
    "function safeActivitySummary(",
    "if (latest.title) return",
    'if (latest.source === "approval") return',
    'if (latest.source === "task_event") return',
    "if (latest.kind) return",
    "if (room.description?.trim()) return",
    'if (room.transport === "xmtp" && !room.xmtp_group_id) {',
), observable_rows(computed_rows(HR_AS_ITEMS, _hr_activity_summary_model), _hr_activity_summary_model, HR_AS_FAULTS),
    _hr_activity_summary_model, HR_AS_FAULTS, gap=1200)


def _ss_markers_merge_model(state, fault):
    user_matches, id_matches, has_plain, has_enc = state
    plain = has_plain and (user_matches or fault == "ignore-user-scope")
    enc = has_enc and user_matches and (id_matches or fault == "ignore-identity-scope")
    if plain and enc:
        return "merged"
    if enc:
        return "encrypted_only"
    if plain:
        return "plain_only"
    return "empty"


SS_MM_FAULTS = ("ignore-user-scope", "ignore-identity-scope")
SS_MM_ITEMS = [
    (f"u{int(u)}-i{int(i)}-p{int(p)}-e{int(e)}", (u, i, p, e))
    for u, i, p, e in product((False, True), repeat=4)
]

matrix(SHELL_SIDEBAR_TSX, "m136_ss_rail_room_markers_scope", (
    "const unsubscribe = subscribeSessionInvalidation(() => setEncrypted(undefined));",
    "const plainRooms = local && local.userId === userId ? local.markers : emptyMarkers;",
    "return encrypted && encrypted.userId === userId && encrypted.identity === xmtpIdentity",
    "? new Map([...plainRooms, ...encrypted.markers]) : plainRooms;",
), observable_rows(computed_rows(SS_MM_ITEMS, _ss_markers_merge_model), _ss_markers_merge_model, SS_MM_FAULTS),
    _ss_markers_merge_model, SS_MM_FAULTS, gap=1000)


def _hp_search_and_legacy_notice_model(state, fault):
    has_query, has_done, use_legacy, loading, error, rooms_len = state
    show_clear_search = has_query
    show_legacy_notice = (use_legacy and not loading and not error)
    if fault == "legacy-notice-while-loading":
        show_legacy_notice = (use_legacy and not error)
    show_start_card = (not loading and not error and rooms_len == 0)
    show_archive = has_done and not loading and not error and rooms_len > 0
    if fault == "archive-without-rooms":
        show_archive = has_done
    return (show_clear_search, show_legacy_notice, show_start_card, show_archive)


HP_SL_FAULTS = ("legacy-notice-while-loading", "archive-without-rooms")
HP_SL_ITEMS = [
    (f"q{int(q)}-d{int(d)}-l{int(lg)}-ld{int(ld)}-e{int(e)}-r{r}", (q, d, lg, ld, e, r))
    for q in (False,)
    for d in (False, True)
    for lg in (False, True)
    for ld in (False, True)
    for e in (False, True)
    for r in (0, 2)
    if not (ld and e)
]

matrix(HOME_PAGE_TSX, "m136_hp_legacy_notice_start_and_archive_gates", (
    "{useLegacyHome && !roomsLoading && !roomsError && (",
    "{!roomsLoading && !roomsError && rooms.length === 0 && (",
    "{!roomsLoading && !roomsError && rooms.length > 0 && (",
    "{archivedRooms.length > 0 && (",
), observable_rows(computed_rows(HP_SL_ITEMS, _hp_search_and_legacy_notice_model), _hp_search_and_legacy_notice_model, HP_SL_FAULTS),
    _hp_search_and_legacy_notice_model, HP_SL_FAULTS, gap=8000)


def _hw_derive_filter_value_model(flt, fault):
    if flt in ("pending", "working", "review", "mentions"):
        return flt if not (fault == "drop-mentions" and flt == "mentions") else "all"
    return "pending" if fault == "mine-as-pending" and flt == "mine" else "all"


HW_DF_FAULTS = ("drop-mentions", "mine-as-pending")
HW_DF_ITEMS = [(f"flt-{f}", f) for f in ("all", "pending", "working", "review", "mine", "new", "mentions")]

matrix(HOME_WORKSPACE_TS, "m136_hw_active_primary_filter_value", (
    "const activeFilterValue: HomePrimaryFilter = (",
    'filter === "pending" || filter === "working" || filter === "review" || filter === "mentions"',
    "? filter",
    ': "all"',
), observable_rows(computed_rows(HW_DF_ITEMS, _hw_derive_filter_value_model), _hw_derive_filter_value_model, HW_DF_FAULTS),
    _hw_derive_filter_value_model, HW_DF_FAULTS, gap=800)


def _op_dismiss_and_scenario_model(state, fault):
    raw_stored, throws, scenario, invite_input = state
    if throws:
        dismissed = True if fault == "throw-as-dismissed" else False
    else:
        dismissed = (raw_stored == "1")
    submit_disabled = False if fault == "allow-blank-invite-submit" else (not invite_input.strip())
    return (dismissed, scenario, submit_disabled)


OP_DS_FAULTS = ("throw-as-dismissed", "allow-blank-invite-submit")
OP_DS_ITEMS = [
    ("val-1", ("1", False, "solo", "https://x/rooms/1")),
    ("val-0", ("0", False, "team", "")),
    ("val-none", (None, False, "solo", "   ")),
    ("throws", (None, True, "team", "/rooms/r1")),
    ("throws-blank", ("1", True, "solo", "")),
    ("val-1-blank", ("1", False, "team", "  \t ")),
]

matrix(ONBOARDING_PAGE_TSX, "m136_op_dismiss_storage_and_invite_submit", (
    'return localStorage.getItem(ONBOARDING_DISMISSED_KEY) === "1";',
    "disabled={!inviteInput.trim()}",
), observable_rows(computed_rows(OP_DS_ITEMS, _op_dismiss_and_scenario_model), _op_dismiss_and_scenario_model, OP_DS_FAULTS),
    _op_dismiss_and_scenario_model, OP_DS_FAULTS, gap=14000)


def _hw_safe_ts_and_partition_model(state, fault):
    iso, kinds = state
    if iso is None or iso == "":
        ts_ok = False
    elif iso.startswith("2026-"):
        ts_ok = True
    else:
        ts_ok = (fault == "allow-nan-ts")
    buckets = {"attention": [], "working": [], "steady": []}
    for idx, (kind, has_att) in enumerate(kinds):
        if has_att or kind in ("decide", "review"):
            buckets["attention"].append(idx)
        elif kind == "working":
            buckets["working"].append(idx)
        else:
            buckets["steady"].append(idx)
    if fault == "reverse-bucket-order":
        buckets["attention"].reverse()
    return (ts_ok, tuple(buckets["attention"]), tuple(buckets["working"]), tuple(buckets["steady"]))


HW_TP_FAULTS = ("allow-nan-ts", "reverse-bucket-order")
HW_TP_ITEMS = [
    ("none-ts", (None, (("decide", False), ("working", False), ("idle", False)))),
    ("empty-ts", ("", (("idle", True), ("decide", False), ("review", False)))),
    ("bad-ts", ("not-a-date", (("idle", False), ("working", False), ("working", False)))),
    ("valid-ts-mixed", ("2026-12-20T00:00:00Z", (("idle", True), ("review", False), ("decide", False), ("idle", False)))),
    ("valid-ts-working", ("2026-01-01T12:00:00Z", (("working", False), ("working", True), ("idle", False)))),
    ("nan-ts-att", ("9999-99-99", (("decide", False), ("review", True)))),
    ("valid-ts-steady", ("2026-06-15T08:30:00Z", (("idle", False), ("idle", False)))),
    ("bad-ts-all", ("invalid", (("decide", True), ("idle", True), ("working", False)))),
    ("valid-ts-order", ("2026-12-01T00:00:00Z", (("review", False), ("idle", True), ("decide", False)))),
    ("empty-rooms", ("2026-12-01T00:00:00Z", ())),
]

matrix(HOME_WORKSPACE_TS, "m136_hw_safe_timestamp_and_partition_order", (
    "export function partitionHomeRooms<TRoom extends Pick<Room, \"id\">>(",
    "const bucket = classifyRoomBucket(",
    "export function safeTimestampMs(iso: string | null | undefined): number {",
    "return Number.isFinite(parsed) ? parsed : 0;",
), observable_rows(computed_rows(HW_TP_ITEMS, _hw_safe_ts_and_partition_model), _hw_safe_ts_and_partition_model, HW_TP_FAULTS),
    _hw_safe_ts_and_partition_model, HW_TP_FAULTS, gap=3000)


def _hp_decision_err_model(state, fault):
    decision, is_hub_err, has_zh, is_conn_err = state
    if is_hub_err and has_zh and fault != "skip-hub-zh":
        return "hub_zh"
    if is_conn_err and fault != "skip-conn-err":
        return "connectivity"
    return f"fallback:{decision}"


HP_DE_FAULTS = ("skip-hub-zh", "skip-conn-err")
HP_DE_ITEMS = [
    (f"{dec}-h{int(h)}-z{int(z)}-c{int(c)}", (dec, h, z, c))
    for dec in ("approve", "deny")
    for h, z, c in product((False, True), repeat=3)
]

matrix(HOME_PAGE_TSX, "m136_hp_decision_error_message_routing", (
    "function decisionErrorMessage(error: unknown, decision: AttentionDecision): string {",
    "if (error instanceof HubHttpError && /[\\u3400-\\u9fff]/u.test(error.message)) {",
    "if (isNativeConnectivityError(error)) {",
    "return `暂时不能提交「${label}」。申请还在，请稍后再试。`;",
), observable_rows(computed_rows(HP_DE_ITEMS, _hp_decision_err_model), _hp_decision_err_model, HP_DE_FAULTS),
    _hp_decision_err_model, HP_DE_FAULTS, gap=800)


def _lp_google_width_and_pending_model(state, fault):
    container_w, rendered_w, mode, cred = state
    width = container_w if fault == "no-width-cap" else min(336, container_w)
    should_render = (width != 0 and width != rendered_w)
    btn_text = "signup_with" if mode == "register" else "signin_with"
    if fault == "ignore-empty-cred":
        accept_cred = True
    else:
        accept_cred = bool(cred.strip())
    return (width, should_render, btn_text, accept_cred)


LP_GW_FAULTS = ("no-width-cap", "ignore-empty-cred")
LP_GW_ITEMS = [
    ("wide-login-ok", (480, 0, "login", "jwt-token")),
    ("wide-reg-same", (400, 336, "register", "jwt-token")),
    ("narrow-login-ok", (280, 0, "login", "jwt-token")),
    ("zero-width", (0, 0, "login", "jwt-token")),
    ("empty-cred", (320, 0, "login", "")),
    ("space-cred", (320, 0, "register", "   ")),
    ("cap-boundary", (336, 0, "register", "tok")),
    ("cap-337", (337, 0, "login", "tok")),
    ("same-narrow", (240, 240, "login", "tok")),
    ("shrink-width", (240, 300, "register", "tok")),
    ("wide-empty-cred", (500, 0, "register", "")),
    ("narrow-space-cred", (200, 0, "login", "\t")),
]

matrix(LOGIN_PAGE_TSX, "m136_lp_google_width_and_credential_guard", (
    "const credential = response?.credential?.trim();",
    "if (!credential) {",
    "const width = Math.min(336, container.clientWidth);",
    "if (width === 0 || width === renderedWidth) return;",
    'text: mode === "register" ? "signup_with" : "signin_with",',
), observable_rows(computed_rows(LP_GW_ITEMS, _lp_google_width_and_pending_model), _lp_google_width_and_pending_model, LP_GW_FAULTS),
    _lp_google_width_and_pending_model, LP_GW_FAULTS, gap=5000)


def _ha_row_click_and_aria_model(state, fault):
    on_interactive, sel_mode, selectable = state
    if on_interactive and fault != "ignore-interactive-target":
        return "noop"
    if sel_mode:
        if selectable or fault == "toggle-unselectable":
            return "toggle_select"
        return "noop"
    return "toggle_expand"


HA_RC_FAULTS = ("ignore-interactive-target", "toggle-unselectable")
HA_RC_ITEMS = [
    (f"i{int(i)}-m{int(m)}-s{int(s)}", (i, m, s))
    for i, m, s in product((False, True), repeat=3)
]

matrix(HOME_ATTENTION_TSX, "m136_ha_row_click_and_selection_guard", (
    'if (event.target instanceof Element && event.target.closest("button, a, input, label, summary")) return;',
    "if (selectionMode && selectable) onToggleSelection(item);",
    "else if (!selectionMode) toggle();",
), observable_rows(computed_rows(HA_RC_ITEMS, _ha_row_click_and_aria_model), _ha_row_click_and_aria_model, HA_RC_FAULTS),
    _ha_row_click_and_aria_model, HA_RC_FAULTS, gap=800)


def _op_onboarding_steps_model(state, fault):
    room_count, has_agent, has_invite = state
    s1 = (room_count >= 0) if fault == "room-gte-zero" else (room_count > 0)
    s2 = has_agent
    s3 = has_invite
    return (s1, s2, s3)


OP_OS_FAULTS = ("room-gte-zero",)
OP_OS_ITEMS = [
    (f"r{rc}-a{int(a)}-i{int(i)}", (rc, a, i))
    for rc in (0, 1, 2)
    for a in (False, True)
    for i in (False, True)
]

matrix(ONBOARDING_PAGE_TSX, "m136_op_onboarding_steps_done", (
    "export function onboardingSteps(",
    'done: progress.roomCount > 0',
    'done: progress.hasAgentSeat',
    'done: progress.hasInvitedMember',
), observable_rows(computed_rows(OP_OS_ITEMS, _op_onboarding_steps_model), _op_onboarding_steps_model, OP_OS_FAULTS),
    _op_onboarding_steps_model, OP_OS_FAULTS, gap=800)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
