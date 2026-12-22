"""Bounded Wave 180B backend + Wave 186C frontend contracts (model131).

Anchors only already-merged production files on main (676829e):
- backend/app/api/rooms.py (Wave 180B, #559)
- backend/app/routines/engine.py (Wave 180B, #559)
- frontend/src/lib/domain/actionCards.ts (Wave 186C, #560)
- frontend/src/lib/domain/codeBlockSummary.ts (Wave 186C, #560)
- frontend/src/lib/domain/decisionStream.ts (Wave 186C, #560)
- frontend/src/components/room/AssistantActionCard.tsx (Wave 186C, #560)
- frontend/src/components/room/AssistantActionCard.css (Wave 186C, #560)
- frontend/src/components/room/InlineDecisionCard.tsx (Wave 186C, #560)
- frontend/src/components/room/InlineDecisionCard.css (Wave 186C, #560)
- frontend/src/components/room/MarkdownLite.tsx (Wave 186C, #560)
- frontend/src/components/room/MessageItem.tsx (Wave 186C, #560)
- frontend/src/components/room/MessageStream.css (Wave 186C, #560)

Deliberately excludes PR #561/#562 files and Wave 188C / Wave 185D target files.
"""

from collections import defaultdict
from itertools import product
import math
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave194a-backend180b-frontend186c-decision-cards-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ROOMS_PY = "backend/app/api/rooms.py"
ENGINE_PY = "backend/app/routines/engine.py"
ACTION_CARDS_TS = "frontend/src/lib/domain/actionCards.ts"
CODE_SUMMARY_TS = "frontend/src/lib/domain/codeBlockSummary.ts"
DECISION_STREAM_TS = "frontend/src/lib/domain/decisionStream.ts"
ACTION_CARD_TSX = "frontend/src/components/room/AssistantActionCard.tsx"
ACTION_CARD_CSS = "frontend/src/components/room/AssistantActionCard.css"
DECISION_CARD_TSX = "frontend/src/components/room/InlineDecisionCard.tsx"
DECISION_CARD_CSS = "frontend/src/components/room/InlineDecisionCard.css"
MARKDOWN_LITE_TSX = "frontend/src/components/room/MarkdownLite.tsx"
MESSAGE_ITEM_TSX = "frontend/src/components/room/MessageItem.tsx"
MESSAGE_STREAM_CSS = "frontend/src/components/room/MessageStream.css"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# Wave 180B — backend/app/api/rooms.py
# ==============================================================================

def _validate_routine_seats_model(state, fault):
    """Returns (did_batch_select, rejected_first_ref)."""
    settings_kind, routine_items, resolved_map = state
    if settings_kind != "dict":
        return (False, None)
    if routine_items is None or not (1 <= len(routine_items) <= 4):
        if fault != "ignore-len-bound":
            return (False, None)
    refs = []
    for item in (routine_items or ()):
        if isinstance(item, tuple) and item[0] == "dict" and isinstance(item[1], str):
            val = item[1] if fault == "skip-strip-check" else item[1].strip()
            if val:
                refs.append(item[1])
    if not refs:
        return (fault == "select-on-empty-refs", None)
    did_batch = fault != "skip-batch-prime"
    for item in (routine_items or ()):
        if isinstance(item, tuple) and item[0] == "dict" and isinstance(item[1], str):
            raw = item[1]
            if (raw if fault == "skip-strip-check" else raw.strip()):
                if dict(resolved_map).get(raw) is None:
                    return (did_batch, raw)
    return (did_batch, None)


ROOM_SEAT_FAULTS = ("ignore-len-bound", "skip-strip-check", "select-on-empty-refs", "skip-batch-prime")
ROOM_SEAT_ITEMS = [
    ("settings-not-dict", ("list", (("dict", "a"),), ())),
    ("settings-none", ("none", (("dict", "a"),), ())),
    ("routines-empty", ("dict", (), ())),
    ("routines-over-4-ok", ("dict", (("dict", "a"),) * 5, (("a", "s1"),))),
    ("routines-over-4-bad", ("dict", (("dict", "bad"),) * 5, ())),
    ("all-blank-refs", ("dict", (("dict", "   "), ("dict", "")), ())),
    ("non-str-ref", ("dict", (("dict", 123), ("dict", None)), ())),
    ("non-dict-item", ("dict", (("str", "x"),), ())),
    ("blank-plus-valid", ("dict", (("dict", "  "), ("dict", "s1")), (("s1", "seat1"),))),
    ("single-valid", ("dict", (("dict", "s1"),), (("s1", "seat1"),))),
    ("single-missing", ("dict", (("dict", "m1"),), ())),
    ("two-valid", ("dict", (("dict", "s1"), ("dict", "s2")), (("s1", "seat1"), ("s2", "seat2")))),
    ("first-missing-second-valid", ("dict", (("dict", "m1"), ("dict", "s2")), (("s2", "seat2"),))),
    ("first-valid-second-missing", ("dict", (("dict", "s1"), ("dict", "m2")), (("s1", "seat1"),))),
    ("first-missing-second-missing", ("dict", (("dict", "m1"), ("dict", "m2")), ())),
    ("four-valid", ("dict", (("dict", "a"), ("dict", "b"), ("dict", "c"), ("dict", "d")), (("a", "1"), ("b", "2"), ("c", "3"), ("d", "4")))),
    ("four-last-missing", ("dict", (("dict", "a"), ("dict", "b"), ("dict", "c"), ("dict", "z")), (("a", "1"), ("b", "2"), ("c", "3")))),
    ("whitespace-between-valid", ("dict", (("dict", "a"), ("dict", "\t "), ("dict", "b")), (("a", "1"), ("b", "2")))),
]

matrix(ROOMS_PY, "w180b-validate-routine-seats", (
    "if not isinstance(routines, list) or not 1 <= len(routines) <= 4:",
    "await resolve_room_seats(db, room.id, refs)",
    "for routine in routines:",
), observable_rows(computed_rows(ROOM_SEAT_ITEMS, _validate_routine_seats_model), _validate_routine_seats_model, ROOM_SEAT_FAULTS),
    _validate_routine_seats_model, ROOM_SEAT_FAULTS, gap=1200)


def _bind_xmtp_group_model(state, fault):
    """Returns (issued_reread_select, committed, outcome, returned_group_id)."""
    rowcount, existing_gid, requested_gid = state
    if rowcount == 1:
        reread = fault == "reread-after-claim"
        in_mem_gid = existing_gid if fault == "skip-in-memory-update" else requested_gid
        return (reread, True, "claimed", in_mem_gid)
    # rowcount != 1: rollback/end tx for fresh snapshot, then classify
    fresh_tx = fault != "skip-end-tx-on-miss"
    if not fresh_tx:
        return (False, False, "stale-snapshot", existing_gid)
    if existing_gid == requested_gid:
        return (True, False, "idempotent-retry", existing_gid)
    return (True, False, "conflict", existing_gid)


BIND_FAULTS = ("reread-after-claim", "skip-in-memory-update", "skip-end-tx-on-miss")
BIND_ITEMS = [
    ("claim-from-none", (1, None, "grp-a")),
    ("claim-group-b", (1, None, "grp-b")),
    ("claim-replace-stale", (1, "old", "grp-new")),
    ("miss-same-group-a", (0, "grp-a", "grp-a")),
    ("miss-same-group-b", (0, "grp-b", "grp-b")),
    ("miss-conflict-a-vs-b", (0, "grp-a", "grp-b")),
    ("miss-conflict-b-vs-c", (0, "grp-b", "grp-c")),
    ("miss-empty-vs-a", (0, None, "grp-a")),
]

matrix(ROOMS_PY, "w180b-bind-xmtp-group-claim", (
    "if result.rowcount == 1:",
    "await db.commit()",
    "room.xmtp_group_id = payload.xmtp_group_id",
    "return room.to_dict()",
), observable_rows(computed_rows(BIND_ITEMS, _bind_xmtp_group_model), _bind_xmtp_group_model, BIND_FAULTS),
    _bind_xmtp_group_model, BIND_FAULTS, gap=500)


# ==============================================================================
# Wave 180B — backend/app/routines/engine.py
# ==============================================================================

# Seat tuple: (id, room_id, removed, agent_key, agent_user_id)
_SEATS_FIXTURE = (
    ("s1", "r1", False, "alpha", "u-alpha"),
    ("s2", "r1", False, "beta", "u-beta"),
    ("s3", "r1", True, "removed-key", "u-removed"),
    ("s4", "r1", False, "dup-key", "u-dup1"),
    ("s5", "r1", False, "dup-key", "u-dup2"),
    ("s6", "r2", False, "alpha", "u-alpha-r2"),
    ("s7", "r1", False, "s1", "u-collide"),  # agent_key collides with s1.id
)


def _resolve_room_seats_model(state, fault):
    """Returns (did_select, result_dict_items)."""
    room_id, raw_refs = state
    refs = list(dict.fromkeys(raw_refs)) if fault != "keep-duplicates" else list(raw_refs)
    if not refs:
        return (fault == "select-empty", ())
    matches = {ref: {} for ref in refs}
    for sid, sroom, removed, akey, auid in _SEATS_FIXTURE:
        if fault != "ignore-room-filter" and sroom != room_id:
            continue
        if fault != "include-removed" and removed:
            continue
        keys = (sid, akey) if fault == "drop-user-id-match" else (sid, akey, auid)
        for k in keys:
            if k in matches:
                matches[k][sid] = sid
    out = []
    for ref in refs:
        found = matches[ref]
        if fault == "take-first-on-ambiguous":
            val = next(iter(found.values())) if found else None
        else:
            val = next(iter(found.values())) if len(found) == 1 else None
        out.append((ref, val))
    return (True, tuple(out))


SEATS_FAULTS = ("select-empty", "ignore-room-filter", "include-removed", "drop-user-id-match", "take-first-on-ambiguous", "keep-duplicates")
SEATS_ITEMS = [
    ("empty-refs", ("r1", ())),
    ("by-seat-id-unique", ("r1", ("s2",))),
    ("by-agent-key-unique", ("r1", ("alpha",))),
    ("by-agent-user-id", ("r1", ("u-beta",))),
    ("unknown-ref", ("r1", ("missing",))),
    ("removed-seat-key", ("r1", ("removed-key",))),
    ("removed-seat-id", ("r1", ("s3",))),
    ("removed-seat-user-id", ("r1", ("u-removed",))),
    ("ambiguous-dup-key", ("r1", ("dup-key",))),
    ("ambiguous-id-vs-key-collision", ("r1", ("s1",))),
    ("cross-room-isolation-r1", ("r1", ("u-alpha-r2",))),
    ("cross-room-isolation-r2", ("r2", ("u-alpha",))),
    ("r2-alpha-unique", ("r2", ("alpha",))),
    ("r2-beta-absent", ("r2", ("beta",))),
    ("dedupe-refs-order", ("r1", ("alpha", "beta", "alpha"))),
    ("mixed-valid-missing-ambig", ("r1", ("alpha", "missing", "dup-key", "u-beta"))),
    ("all-ambig-and-removed", ("r1", ("dup-key", "removed-key", "s1"))),
    ("dup-user-ids-unique", ("r1", ("u-dup1", "u-dup2"))),
]

matrix(ENGINE_PY, "w180b-resolve-room-seats-batch", (
    "async def resolve_room_seats(",
    "refs = list(dict.fromkeys(seat_refs))",
    "if not refs:",
    "return {}",
    "AgentSeat.removed_at.is_(None),",
    "if len(found) == 1 else None",
), observable_rows(computed_rows(SEATS_ITEMS, _resolve_room_seats_model), _resolve_room_seats_model, SEATS_FAULTS),
    _resolve_room_seats_model, SEATS_FAULTS, gap=1400)


def _primed_cache_model(state, fault):
    """Returns (cache_hit, needs_query, resolved_value)."""
    cached_tx, current_tx, cached_room, query_room, cached_ref, query_ref, cached_val = state
    if cached_tx is None:
        return (False, True, "fresh")
    if fault != "ignore-tx-mismatch" and cached_tx != current_tx:
        return (False, True, "fresh")
    if fault != "ignore-room-mismatch" and cached_room != query_room:
        return (False, True, "fresh")
    if cached_ref != query_ref:
        return (False, True, "fresh")
    if fault == "treat-none-as-miss" and cached_val is None:
        return (False, True, "fresh")
    return (True, False, cached_val)


CACHE_FAULTS = ("ignore-tx-mismatch", "ignore-room-mismatch", "treat-none-as-miss")
CACHE_ITEMS = [
    ("no-cache", (None, "tx1", "r1", "r1", "s1", "s1", "seat1")),
    ("same-tx-room-ref-hit", ("tx1", "tx1", "r1", "r1", "s1", "s1", "seat1")),
    ("same-tx-room-ref-none-hit", ("tx1", "tx1", "r1", "r1", "missing", "missing", None)),
    ("different-tx-invalidates", ("tx1", "tx2", "r1", "r1", "s1", "s1", "seat1")),
    ("different-tx-none-invalidates", ("tx1", "tx2", "r1", "r1", "missing", "missing", None)),
    ("different-room-misses", ("tx1", "tx1", "r1", "r2", "s1", "s1", "seat1")),
    ("different-ref-misses", ("tx1", "tx1", "r1", "r1", "s1", "s2", "seat1")),
    ("tx-closed-none-invalidates", ("tx1", None, "r1", "r1", "s1", "s1", "seat1")),
    ("post-commit-tx3-miss", ("tx2", "tx3", "r2", "r2", "beta", "beta", "s2")),
    ("room-r2-hit", ("tx2", "tx2", "r2", "r2", "beta", "beta", "s2")),
]

matrix(ENGINE_PY, "w180b-seat-resolution-tx-cache", (
    '_SEAT_RESOLUTION_CACHE = "mapr_room_seat_resolution"',
    "def _primed_seat_resolution(db: AsyncSession, room_id: str) -> dict | None:",
    "if transaction is not db.sync_session.get_transaction():",
    "if primed is not None and seat_ref in primed:",
    "return primed[seat_ref]",
), observable_rows(computed_rows(CACHE_ITEMS, _primed_cache_model), _primed_cache_model, CACHE_FAULTS),
    _primed_cache_model, CACHE_FAULTS, gap=1400)


# ==============================================================================
# Wave 186C — frontend/src/lib/domain/actionCards.ts
# ==============================================================================

_JARGON_SUBS = (
    (re.compile(r"\bXMTP\b", re.I), "加密消息"),
    (re.compile(r"\bMCP\b", re.I), "本地工具"),
    (re.compile(r"\bwebhook(?:s)?\b", re.I), "回调通知"),
    (re.compile(r"\bpayload(?:s)?\b", re.I), "内容"),
    (re.compile(r"\bscope(?:s)?\b", re.I), "权限范围"),
    (re.compile(r"\bvault\b", re.I), "密钥库"),
    (re.compile(r"\b0x[0-9a-f]{4,}\b", re.I), "编号"),
)


def _scrub(text: str) -> str:
    result = text
    for pat, repl in _JARGON_SUBS:
        result = pat.sub(repl, result)
    return re.sub(r"\s{2,}", " ", result).strip()


def _parse_step_marker_model(line: str, fault):
    trimmed = line.strip()
    m = re.match(r"^(?:[-*+]\s+)\[([ xX~!])\]\s+(.+)$", trimmed)
    if m:
        marker, body = m.group(1), m.group(2)
        if marker in ("x", "X"):
            status = "pending" if fault == "drop-upper-x" and marker == "X" else "done"
        elif marker == "~":
            status = "done" if fault == "running-as-done" else "running"
        elif marker == "!":
            status = "pending" if fault == "attention-as-pending" else "attention"
        else:
            status = "pending"
        label = body.strip() if fault == "skip-jargon-scrub" else _scrub(body.strip())
        return (status, label) if label else None
    m2 = re.match(r"^\d+[.)]\s+(✅|⏳|🔄|⚠️|!|○)\s*(.+)$", trimmed)
    if m2:
        icon, body = m2.group(1), m2.group(2)
        if icon == "✅":
            status = "done"
        elif icon in ("⏳", "🔄"):
            status = "done" if fault == "running-as-done" else "running"
        elif icon in ("⚠️", "!"):
            status = "pending" if fault == "attention-as-pending" else "attention"
        else:
            status = "pending"
        label = body.strip() if fault == "skip-jargon-scrub" else _scrub(body.strip())
        return (status, label) if label else None
    return None


STEP_FAULTS = ("drop-upper-x", "running-as-done", "attention-as-pending", "skip-jargon-scrub")
STEP_ITEMS = [
    ("cb-done-lower", "- [x] 读取配置"),
    ("cb-done-upper", "- [X] 保存记录"),
    ("cb-done-star", "* [X] 校验完成"),
    ("cb-running", "- [~] 同步 XMTP"),
    ("cb-attention", "+ [!] 等待确认 vault"),
    ("cb-pending", "- [ ] 发送 webhook"),
    ("cb-empty-label", "- [x]    "),
    ("num-dot-done", "1. ✅ 检查权限"),
    ("num-paren-running", "2) 🔄 更新 payload"),
    ("num-dot-hourglass", "3. ⏳ 等待回复"),
    ("num-dot-warn", "4. ⚠️ 需要确认 scope"),
    ("num-dot-bang", "5. ! 异常中断"),
    ("num-dot-circle", "6. ○ 尚未开始"),
    ("plain-text", "这是一条普通消息"),
    ("cb-jargon-only", "- [~] MCP"),
    ("cb-hex-scrub", "- [x] 处理 0xabcdef"),
]

matrix(ACTION_CARDS_TS, "w186c-action-parse-step-marker", (
    "function parseStepMarker(line: string): { status: ActionStepStatus; label: string } | null {",
    "const checkbox = /^(?:[-*+]\\s+)\\[([ xX~!])\\]\\s+(.+)$/u.exec(trimmed);",
    "const numbered = /^\\d+[.)]\\s+(✅|⏳|🔄|⚠️|!|○)\\s*(.+)$/u.exec(trimmed);",
), observable_rows(computed_rows(STEP_ITEMS, _parse_step_marker_model), _parse_step_marker_model, STEP_FAULTS),
    _parse_step_marker_model, STEP_FAULTS, gap=1400)


def _derive_overall_status_model(statuses, fault):
    if not statuses:
        return "done" if fault == "empty-as-done" else "pending"
    if fault == "running-beats-attention":
        if "running" in statuses:
            return "running"
        if "attention" in statuses:
            return "attention"
    else:
        if "attention" in statuses:
            return "attention"
        if "running" in statuses:
            return "running"
    if fault == "any-done-is-done":
        if any(s == "done" for s in statuses):
            return "done"
    else:
        if all(s == "done" for s in statuses):
            return "done"
    return "pending"


OVERALL_FAULTS = ("empty-as-done", "running-beats-attention", "any-done-is-done")
ALL_STATES = ("pending", "running", "done", "attention")
OVERALL_ITEMS = [
    ("empty", ()),
    *[
        (f"pair-{a}-{b}", (a, b))
        for a, b in product(ALL_STATES, repeat=2)
    ],
    *[
        (f"tri-{a}-{b}-{c}", (a, b, c))
        for a, b, c in (
            ("done", "done", "pending"),
            ("done", "running", "attention"),
            ("pending", "running", "done"),
            ("pending", "done", "attention"),
            ("done", "done", "done"),
            ("attention", "running", "pending"),
            ("running", "done", "pending"),
            ("pending", "pending", "done"),
        )
    ],
]

matrix(ACTION_CARDS_TS, "w186c-action-derive-overall-status", (
    "export function deriveOverallActionStatus(steps: readonly ActionCardStep[]): ActionStepStatus {",
    'if (steps.length === 0) return "pending";',
    'if (steps.some((step) => step.status === "attention")) return "attention";',
    'if (steps.some((step) => step.status === "running")) return "running";',
    'if (steps.every((step) => step.status === "done")) return "done";',
), observable_rows(computed_rows(OVERALL_ITEMS, _derive_overall_status_model), _derive_overall_status_model, OVERALL_FAULTS),
    _derive_overall_status_model, OVERALL_FAULTS, gap=500)


def _format_action_meta_model(state, fault):
    statuses = state
    total = len(statuses)
    done_count = sum(1 for s in statuses if s == "done")
    attn_count = sum(1 for s in statuses if s == "attention")
    running_idx = next((i for i, s in enumerate(statuses) if s == "running"), -1)
    overall = _derive_overall_status_model(statuses, None)
    status_label = {
        "done": "已完成",
        "running": "进行中",
        "attention": "等待" if fault == "wrong-attn-label" else "需你留意",
        "pending": "待开始",
    }[overall]
    if overall == "done":
        count_label = f"{done_count}/{total} 步"
    elif overall == "attention":
        count_label = f"{attn_count} 项待确认"
    elif overall == "running" and running_idx >= 0:
        idx = running_idx if fault == "zero-based-running-idx" else running_idx + 1
        count_label = f"第 {idx}/{total} 步"
    else:
        count_label = f"共 {total} 步"
    return (status_label, count_label)


META_FAULTS = ("wrong-attn-label", "zero-based-running-idx")
META_ITEMS = [
    ("all-done-2", ("done", "done")),
    ("all-done-3", ("done", "done", "done")),
    ("all-done-4", ("done", "done", "done", "done")),
    ("running-first", ("running", "pending")),
    ("running-second", ("done", "running", "pending")),
    ("running-third", ("done", "done", "running", "pending")),
    ("running-last", ("done", "pending", "running")),
    ("attn-one", ("done", "attention")),
    ("attn-two", ("attention", "attention", "done")),
    ("attn-beats-run", ("running", "attention", "pending")),
    ("attn-three", ("attention", "running", "attention", "attention")),
]

matrix(ACTION_CARDS_TS, "w186c-action-format-meta", (
    "export function formatActionCardMeta(card: ActionCardData): ActionCardMeta {",
    'const statusLabel =',
    '"需你留意"',
    "`${attentionCount} 项待确认`",
    "`第 ${runningIndex + 1}/${total} 步`",
), observable_rows(computed_rows(META_ITEMS, _format_action_meta_model), _format_action_meta_model, META_FAULTS),
    _format_action_meta_model, META_FAULTS, gap=1000)


def _clip_detail_model(state, fault):
    line_count, max_lines = state
    limit = max(0, math.floor(max_lines)) if fault == "allow-zero-limit" else max(1, math.floor(max_lines))
    if line_count <= limit:
        return (line_count, 0, False)
    hidden = line_count - limit + (1 if fault == "off-by-one-hidden" else 0)
    return (limit, hidden, True)


CLIP_FAULTS = ("allow-zero-limit", "off-by-one-hidden")
CLIP_ITEMS = [
    (f"lines-{lc}-max-{ml}", (lc, ml))
    for lc, ml in product((1, 4, 8, 9, 12, 20), (0, -2, 1, 5, 8, 12))
]

matrix(ACTION_CARDS_TS, "w186c-action-clip-detail", (
    "export const ACTION_CARD_DEFAULT_DETAIL_LINES = 8;",
    "export function clipActionDetail(",
    "const normalizedLimit = Math.max(1, Math.floor(maxLines));",
    "hiddenLineCount: lines.length - normalizedLimit,",
    "clipped: true,",
), observable_rows(computed_rows(CLIP_ITEMS, _clip_detail_model), _clip_detail_model, CLIP_FAULTS),
    _clip_detail_model, CLIP_FAULTS, gap=6500)


def _extract_action_card_model(state, fault):
    """Returns (extracted, title_kind, remainder_nonempty)."""
    kind, step_count, has_before, has_after = state
    min_steps = 1 if fault == "allow-single-step" else 2
    if kind == "empty":
        return (False, "none", False)
    if kind == "prose":
        return (False, "none", True)
    if kind in ("fence-progress", "fence-steps", "fence-action"):
        if fault == "ignore-fence-action" and kind == "fence-action":
            return (False, "none", True)
        if step_count < min_steps:
            return (False, "none", True)
        rem = has_before or has_after
        if fault == "drop-remainder":
            rem = False
        return (True, "fence", rem)
    if kind in ("hdr-exec", "hdr-progress", "hdr-handle"):
        if fault == "ignore-hdr-handle" and kind == "hdr-handle":
            return (False, "none", True)
        if step_count < min_steps:
            return (False, "none", True)
        rem = False if fault == "drop-remainder" else has_after
        return (True, "header", rem)
    return (False, "none", True)


EXTRACT_FAULTS = ("allow-single-step", "ignore-fence-action", "ignore-hdr-handle", "drop-remainder")
EXTRACT_ITEMS = [
    (f"{kind}-s{sc}-b{int(b)}-a{int(a)}", (kind, sc, b, a))
    for kind, sc, b, a in product(
        ("fence-progress", "fence-steps", "fence-action", "hdr-exec", "hdr-progress", "hdr-handle"),
        (1, 2, 3),
        (False, True),
        (False, True),
    )
]

matrix(ACTION_CARDS_TS, "w186c-action-extract-card", (
    "if (steps.length < 2) return null;",
    "export function extractAssistantActionCard(text: string): ExtractedActionCard | null {",
    "const fenceMatch = /```(?:progress|steps|action)(?:[ \\t]+([^\\r\\n]*))?\\r?\\n([\\s\\S]*?)\\r?\\n```/u.exec(text);",
    "const headerMatch = /^(执行步骤|进度汇报|处理步骤)(?:[：:]\\s*(.*))?$/u.exec(lines[0]?.trim() ?? \"\");",
), observable_rows(computed_rows(EXTRACT_ITEMS, _extract_action_card_model), _extract_action_card_model, EXTRACT_FAULTS),
    _extract_action_card_model, EXTRACT_FAULTS, gap=2500)


# ==============================================================================
# Wave 186C — frontend/src/lib/domain/codeBlockSummary.ts
# ==============================================================================

_LANG_LABELS = {
    "bash": "终端命令", "sh": "终端命令", "shell": "终端命令",
    "diff": "改动摘要", "patch": "改动摘要",
    "css": "CSS 样式", "html": "HTML 页面", "json": "JSON 数据",
    "md": "Markdown 文本", "markdown": "Markdown 文本",
    "py": "Python", "python": "Python", "rs": "Rust", "rust": "Rust",
    "ts": "TypeScript", "typescript": "TypeScript", "tsx": "React TSX",
    "js": "JavaScript", "javascript": "JavaScript", "jsx": "React JSX",
    "sql": "SQL 查询", "text": "纯文本", "plaintext": "纯文本",
    "yaml": "YAML 配置", "yml": "YAML 配置",
}


def _plain_lang_model(lang, fault):
    trimmed = lang.strip()
    if not trimmed:
        return "" if fault == "empty-lang-blank" else "代码"
    key = trimmed if fault == "case-sensitive-lang" else trimmed.lower()
    return _LANG_LABELS.get(key, trimmed)


LANG_FAULTS = ("empty-lang-blank", "case-sensitive-lang")
LANG_ITEMS = [
    ("empty", ""),
    ("whitespace", "   "),
    ("bash-upper", "BASH"),
    ("ts-upper", "TS"),
    ("tsx-mixed", "Tsx"),
    ("diff-upper", "DIFF"),
    ("patch-mixed", "Patch"),
    ("yaml-upper", "YML"),
    ("sql-upper", "SQL"),
    ("py-mixed", "Py"),
    ("rs-upper", "RS"),
    ("md-upper", "MD"),
    ("json-upper", "JSON"),
    ("css-upper", "CSS"),
    ("html-upper", "HTML"),
    ("plaintext-upper", "PLAINTEXT"),
]

matrix(CODE_SUMMARY_TS, "w186c-code-plain-language-label", (
    "export function plainLanguageLabel(language: string): string {",
    'if (!trimmed) return "代码";',
    "return LANGUAGE_LABELS[trimmed.toLowerCase()] ?? trimmed;",
), observable_rows(computed_rows(LANG_ITEMS, _plain_lang_model), _plain_lang_model, LANG_FAULTS),
    _plain_lang_model, LANG_FAULTS, gap=300)


def _is_diff_model(state, fault):
    lang, lines = state
    norm = lang.strip().lower()
    if norm in ("diff", "patch"):
        return False if fault == "ignore-patch-lang" and norm == "patch" else True
    has_hunk = any(l.startswith("@@") for l in lines)
    has_pair = any(l.startswith("--- ") for l in lines) and any(l.startswith("+++ ") for l in lines)
    has_git = any(l.startswith("diff --git ") for l in lines)
    if fault == "count-file-headers-as-changes":
        has_change = any(l.startswith("+") or l.startswith("-") for l in lines)
    else:
        has_change = any((l.startswith("+") and not l.startswith("+++")) or (l.startswith("-") and not l.startswith("---")) for l in lines)
    if fault == "ignore-git-header":
        return has_change and (has_hunk or has_pair)
    return has_change and (has_hunk or has_pair or has_git)


DIFF_DETECT_FAULTS = ("ignore-patch-lang", "count-file-headers-as-changes", "ignore-git-header")
DIFF_DETECT_ITEMS = [
    ("lang-patch", ("patch", ("hello",))),
    ("lang-patch-upper", ("PATCH", ())),
    ("headers-only-no-change", ("", ("--- a/x.ts", "+++ b/x.ts"))),
    ("headers-only-with-hunk", ("", ("--- a/x.ts", "+++ b/x.ts", "@@ -1 +1 @@"))),
    ("git-header-with-add", ("", ("diff --git a/x.ts b/x.ts", "+line"))),
    ("git-header-with-del", ("", ("diff --git a/x.ts b/x.ts", "-line"))),
    ("git-header-ts-lang", ("ts", ("diff --git a/f.py b/f.py", "+x"))),
    ("hunk-with-add", ("", ("@@ -1,2 +1,2 @@", "+new"))),
    ("hunk-with-del", ("", ("@@ -1,2 +1,2 @@", "-old"))),
    ("pair-with-add", ("", ("--- a/a.ts", "+++ b/a.ts", "+added"))),
    ("pair-with-del", ("", ("--- a/a.ts", "+++ b/a.ts", "-removed"))),
]

matrix(CODE_SUMMARY_TS, "w186c-code-is-diff-content", (
    "export function isDiffBlockContent(language: string, lines: readonly string[]): boolean {",
    'if (normalized === "diff" || normalized === "patch") return true;',
    '(line.startsWith("+") && !line.startsWith("+++")) || (line.startsWith("-") && !line.startsWith("---"))',
    "return hasChangedLine && (hasHunk || hasFilePair || hasGitHeader);",
), observable_rows(computed_rows(DIFF_DETECT_ITEMS, _is_diff_model), _is_diff_model, DIFF_DETECT_FAULTS),
    _is_diff_model, DIFF_DETECT_FAULTS, gap=600)


def _clean_diff_path(raw: str, fault=None) -> str:
    trimmed = raw.strip().strip("\"'")
    if not trimmed:
        return ""
    if fault != "keep-dev-null" and trimmed in ("/dev/null", "a/dev/null", "b/dev/null"):
        return ""
    if fault == "skip-ab-strip":
        return trimmed
    return re.sub(r"^(?:a|b)/", "", trimmed)


def _summarize_diff_model(state, fault):
    """Returns (header_title, stats_summary, file_count, added, removed, is_large)."""
    lang, lines, line_count = state
    safe_lc = max(0, math.floor(line_count))
    is_large = safe_lc >= 14 if fault == "gte-large-threshold" else safe_lc > 14
    if not _is_diff_model((lang, lines), None):
        label = _plain_lang_model(lang, None)
        return (label, f"{safe_lc} 行", 0, 0, 0, is_large)
    files = []
    seen = set()
    def add_f(raw):
        c = _clean_diff_path(raw, fault)
        if not c or c in seen:
            return
        seen.add(c)
        files.append(c)
    has_plus_hdr = any(l.startswith("+++ ") for l in lines)
    for l in lines:
        if l.startswith("diff --git "):
            m = re.match(r"^diff --git (\S+) (\S+)$", l.strip())
            if m:
                target = _clean_diff_path(m.group(2), fault)
                add_f(target or m.group(1))
            continue
        if l.startswith("+++ "):
            add_f(l[4:])
            continue
        if l.startswith("--- ") and not has_plus_hdr:
            add_f(l[4:])
    added = sum(1 for l in lines if l.startswith("+") and (fault == "count-meta-plus" or not l.startswith("+++")))
    removed = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
    if len(files) == 1:
        base = files[0].split("/")[-1]
        header = f"改动摘要 · {base}"
    elif len(files) > 1:
        header = f"改动摘要 · {len(files)} 个文件"
    else:
        header = "改动摘要"
    parts = []
    if added > 0:
        parts.append(f"新增 {added} 行")
    if removed > 0:
        parts.append(f"删除 {removed} 行")
    if not parts:
        parts.append(f"{safe_lc} 行")
    return (header, " · ".join(parts), len(files), added, removed, is_large)


DIFF_SUM_FAULTS = ("gte-large-threshold", "keep-dev-null", "skip-ab-strip", "count-meta-plus")
DIFF_SUM_ITEMS = [
    ("non-diff-14", ("ts", ("const a = 1;",), 14)),
    ("non-diff-15", ("ts", ("const a = 1;",), 15)),
    ("diff-14-single-file", ("diff", ("+++ b/src/app.ts", "+a", "-b"), 14)),
    ("diff-15-single-file", ("diff", ("+++ b/src/app.ts", "+a", "+b"), 15)),
    ("diff-deleted-to-dev-null", ("diff", ("diff --git a/old.ts b/dev/null", "--- a/old.ts", "+++ /dev/null", "-bye"), 4)),
    ("diff-new-from-dev-null", ("diff", ("diff --git a/dev/null b/new.ts", "--- /dev/null", "+++ b/new.ts", "+hi"), 4)),
    ("diff-two-files-git", ("diff", ("diff --git a/src/a.ts b/src/a.ts", "+1", "diff --git a/src/b.ts b/src/b.ts", "-2"), 4)),
    ("diff-only-plus-prefix", ("diff", ("+++ b/x.ts", "+++ b/y.ts"), 2)),
    ("diff-three-files", ("diff", ("+++ b/a.ts", "+++ b/b.ts", "+++ b/c.ts", "+x", "-y", "-z"), 6)),
    ("diff-dedupe-same-file", ("diff", ("diff --git a/src/a.ts b/src/a.ts", "+++ b/src/a.ts", "+1"), 3)),
    ("diff-add-only", ("diff", ("+++ b/one.py", "+1", "+2"), 14)),
    ("diff-del-only", ("diff", ("--- a/del.py", "-1", "-2"), 14)),
    ("diff-no-files", ("diff", ("+only-add", "-only-del"), 2)),
    ("diff-no-changes", ("diff", ("ctx line",), 3)),
    ("diff-quoted-path", ("diff", ('+++ "b/src/quoted.ts"', "+q"), 2)),
    ("diff-nested-dir", ("diff", ("+++ b/a/b/c/leaf.tsx", "+l"), 2)),
]

matrix(CODE_SUMMARY_TS, "w186c-code-summarize-block", (
    "const LARGE_BLOCK_LINE_THRESHOLD = 14;",
    "function cleanDiffPath(raw: string): string {",
    'if (!trimmed || trimmed === "/dev/null" || trimmed === "a/dev/null" || trimmed === "b/dev/null") return "";',
    "const isLarge = safeLineCount > LARGE_BLOCK_LINE_THRESHOLD;",
    "if (addedLines > 0) parts.push(`新增 ${addedLines} 行`);",
    "if (removedLines > 0) parts.push(`删除 ${removedLines} 行`);",
), observable_rows(computed_rows(DIFF_SUM_ITEMS, _summarize_diff_model), _summarize_diff_model, DIFF_SUM_FAULTS),
    _summarize_diff_model, DIFF_SUM_FAULTS, gap=5000)


# ==============================================================================
# Wave 186C — frontend/src/lib/domain/decisionStream.ts
# ==============================================================================

def _scrub_model(text, fault):
    if fault == "skip-xmtp":
        subs = [p for p in _JARGON_SUBS if "XMTP" not in p[0].pattern]
    elif fault == "skip-mcp":
        subs = [p for p in _JARGON_SUBS if "MCP" not in p[0].pattern]
    elif fault == "skip-webhook":
        subs = [p for p in _JARGON_SUBS if "webhook" not in p[0].pattern]
    elif fault == "skip-hex":
        subs = [p for p in _JARGON_SUBS if "0x" not in p[0].pattern]
    else:
        subs = _JARGON_SUBS
    result = text
    for pat, repl in subs:
        result = pat.sub(repl, result)
    return re.sub(r"\s{2,}", " ", result).strip()


SCRUB_FAULTS = ("skip-xmtp", "skip-mcp", "skip-webhook", "skip-hex")
SCRUB_ITEMS = [
    ("xmtp-upper", "通过 XMTP 同步"),
    ("xmtp-lower", "xmtp group"),
    ("mcp-upper", "启用 MCP 工具"),
    ("mcp-lower", "mcp server"),
    ("webhook-single", "触发 webhook"),
    ("webhook-plural", "配置 webhooks"),
    ("hex-4", "地址 0xabcd"),
    ("hex-8", "编号 0x1234abcd"),
    ("mixed-all", "XMTP + MCP webhook 0xdeadbeef"),
]

matrix(DECISION_STREAM_TS, "w186c-decision-scrub-jargon", (
    '[/\\bXMTP\\b/giu, "加密消息"],',
    '[/\\bMCP\\b/giu, "本地工具"],',
    '[/\\bwebhook(?:s)?\\b/giu, "回调通知"],',
    '[/\\b0x[0-9a-f]{4,}\\b/giu, "编号"],',
    "export function scrubEngineeringJargon(text: string): string {",
), observable_rows(computed_rows(SCRUB_ITEMS, _scrub_model), _scrub_model, SCRUB_FAULTS),
    _scrub_model, SCRUB_FAULTS, gap=800)


def _dedupe_requests_model(items, fault):
    """items: tuple of (id, redemption_id)."""
    seen = set()
    out = []
    for req_id, red_id in items:
        if fault == "ignore-redemption-id":
            key = req_id
        elif fault == "no-trim-redemption-id":
            key = red_id if isinstance(red_id, str) and red_id else req_id
        else:
            key = red_id.strip() if isinstance(red_id, str) and red_id.strip() else req_id
        if key in seen:
            continue
        seen.add(key)
        out.append(req_id)
    return tuple(out)


DEDUPE_REQ_FAULTS = ("ignore-redemption-id", "no-trim-redemption-id")
DEDUPE_REQ_ITEMS = [
    ("same-redemption-diff-id", (("r1", "red-1"), ("r2", "red-1"))),
    ("same-redemption-trimmed", (("r1", "red-1"), ("r2", " red-1 "))),
    ("blank-redemption-falls-back", (("r1", "  "), ("r2", "   "))),
    ("distinct-redemptions", (("r1", "red-1"), ("r2", "red-2"))),
    ("triple-preserve-first", (("a", "k1"), ("b", "k2"), ("c", "k1"), ("d", "k2"))),
    ("none-redemption-uses-id", (("r1", None), ("r1", None), ("r2", None))),
]

matrix(DECISION_STREAM_TS, "w186c-decision-dedupe-requests", (
    "function requestIdentityKey(request: PendingRequest): string {",
    'const candidate = "redemption_id" in request ? request.redemption_id : null;',
    "if (typeof candidate === \"string\" && candidate.trim()) return candidate.trim();",
    "export function dedupeDecisionRequests(requests: readonly PendingRequest[]): PendingRequest[] {",
), observable_rows(computed_rows(DEDUPE_REQ_ITEMS, _dedupe_requests_model), _dedupe_requests_model, DEDUPE_REQ_FAULTS),
    _dedupe_requests_model, DEDUPE_REQ_FAULTS, gap=800)


def _impact_summary_model(state, fault):
    kind, encrypted, can_decide, display_name = state
    name = _scrub(display_name) or ("" if fault == "no-default-name" else "新成员")
    is_agent = kind == "agent"
    app_kind = "云端助手" if is_agent else "协作者"
    eyebrow = ("等你拍板" if can_decide else "加入申请") if fault != "always-can-decide" else "等你拍板"
    if is_agent:
        impact = "同意后会占用一个助手席位；拒绝后不会进入。"
        title = f"{name} 想使用助手席位"
    else:
        if encrypted and fault != "ignore-encrypted":
            impact = "同意后可以进房；加密内容要等你这边确认后才可见。拒绝后不会进入。"
        else:
            impact = "同意后可以进房一起协作；拒绝后不会进入。"
        title = f"{name} 想加入房间"
    return (name, app_kind, title, impact, eyebrow)


IMPACT_FAULTS = ("no-default-name", "always-can-decide", "ignore-encrypted")
IMPACT_ITEMS = [
    (f"{k}-e{int(e)}-d{int(d)}-{nm}", (k, e, d, nm))
    for k, e, d, nm in product(("human", "agent"), (False, True), (False, True), ("小王", "   "))
]

matrix(DECISION_STREAM_TS, "w186c-decision-impact-summary", (
    "export function decisionImpactSummary(",
    'const applicantName = scrubEngineeringJargon(request.displayName) || "新成员";',
    "同意后可以进房；加密内容要等你这边确认后才可见。拒绝后不会进入。",
    'const eyebrow = canDecide ? "等你拍板" : "加入申请";',
), observable_rows(computed_rows(IMPACT_ITEMS, _impact_summary_model), _impact_summary_model, IMPACT_FAULTS),
    _impact_summary_model, IMPACT_FAULTS, gap=900)


def _receipt_model(state, fault):
    outcome, kind, has_by, has_note = state
    is_agent = kind == "agent"
    label = {"approved": "已同意", "denied": "已拒绝", "expired": "已过期"}[outcome]
    if outcome == "approved":
        if is_agent and fault != "same-headline-agent":
            headline = "X 已获得助手席位"
        else:
            headline = "X 已获准加入房间"
    elif outcome == "denied":
        headline = "X 的申请已拒绝，未进入房间"
    else:
        headline = "X 的申请已过期"
    has_detail = has_by or has_note
    if not has_detail:
        detail = {
            "approved": "已保留记录，方便之后随时核对。",
            "denied": "对方不会进入这个房间。",
            "expired": "如需加入，请重新发送邀请链接。",
        }[outcome]
        if fault == "empty-fallback-detail":
            detail = ""
    else:
        parts = []
        if has_by:
            parts.append("房主 处理")
        if has_note:
            parts.append("备注")
        detail = " · ".join(parts)
    return (label, headline, detail)


RECEIPT_FAULTS = ("same-headline-agent", "empty-fallback-detail")
RECEIPT_ITEMS = [
    (f"{o}-{k}-b{int(b)}-n{int(n)}", (o, k, b, n))
    for o, k, b, n in product(("approved", "denied", "expired"), ("human", "agent"), (False, True), (False, True))
]

matrix(DECISION_STREAM_TS, "w186c-decision-format-receipt", (
    "export function formatDecisionReceipt(",
    'outcome === "approved"',
    "`${applicantName} 已获得助手席位`",
    '"已保留记录，方便之后随时核对。"',
    '"对方不会进入这个房间。"',
    '"如需加入，请重新发送邀请链接。"',
), observable_rows(computed_rows(RECEIPT_ITEMS, _receipt_model), _receipt_model, RECEIPT_FAULTS),
    _receipt_model, RECEIPT_FAULTS, gap=1400)


def _classify_system_receipt_model(text, fault):
    norm = text.strip()
    if not norm:
        return None
    if ("审批已批准" in norm or "已同意加入" in norm) and fault != "skip-approved":
        return ("approved", "已同意")
    if ("审批已拒绝" in norm or "已拒绝加入" in norm) and fault != "skip-denied":
        return ("denied", "已拒绝")
    if ("审批请求" in norm or "申请加入" in norm) and fault != "skip-pending":
        return ("pending", "待处理")
    return None


SYS_REC_FAULTS = ("skip-approved", "skip-denied", "skip-pending")
SYS_REC_ITEMS = [
    ("approved-1", "审批已批准：小明"),
    ("approved-2", "小明已同意加入"),
    ("denied-1", "审批已拒绝：小明"),
    ("denied-2", "已拒绝加入房间"),
    ("pending-1", "新的审批请求"),
    ("pending-2", "小明申请加入"),
    ("empty", "   "),
    ("unrelated", "普通系统消息"),
]

matrix(DECISION_STREAM_TS, "w186c-decision-classify-system-receipt", (
    "export function classifySystemDecisionReceipt(text: string): SystemDecisionReceiptMeta | null {",
    'if (normalized.includes("审批已批准") || normalized.includes("已同意加入")) {',
    'if (normalized.includes("审批已拒绝") || normalized.includes("已拒绝加入")) {',
    'if (normalized.includes("审批请求") || normalized.includes("申请加入")) {',
), observable_rows(computed_rows(SYS_REC_ITEMS, _classify_system_receipt_model), _classify_system_receipt_model, SYS_REC_FAULTS),
    _classify_system_receipt_model, SYS_REC_FAULTS, gap=600)


# ==============================================================================
# Wave 186C — AssistantActionCard.tsx / AssistantActionCard.css
# ==============================================================================

def _action_card_view_model(state, fault):
    status, has_card, default_open, clipped, show_full = state
    if not has_card:
        return ("markdown-only", None, None, False)
    dot = {
        "done": "done",
        "running": "working",
        "attention": "idle" if fault == "attn-dot-idle" else "attention",
        "pending": "idle",
    }[status]
    open_state = (not default_open) if fault == "invert-default-open" else default_open
    show_toggle = open_state and clipped and (not show_full or True)
    if fault == "hide-detail-toggle":
        show_toggle = False
    return ("action-card", dot, open_state, show_toggle)


AC_VIEW_FAULTS = ("attn-dot-idle", "invert-default-open", "hide-detail-toggle")
AC_VIEW_ITEMS = [
    (f"{s}-c{int(c)}-o{int(o)}-cl{int(cl)}-f{int(f)}", (s, c, o, cl, f))
    for s, c, o, cl, f in product(ALL_STATES, (True,), (False, True), (False, True), (False, True))
]

matrix(ACTION_CARD_TSX, "w186c-action-card-view-contract", (
    "const STEP_DOT_KIND: Record<ActionStepStatus, StatusKind> = {",
    'attention: "attention",',
    "const [open, setOpen] = useState(defaultOpen);",
    "{clippedDetail.clipped && (",
), observable_rows(computed_rows(AC_VIEW_ITEMS, _action_card_view_model), _action_card_view_model, AC_VIEW_FAULTS),
    _action_card_view_model, AC_VIEW_FAULTS, gap=3000)


def _action_card_css_model(state, fault):
    viewport, part = state
    if viewport == "mobile":
        if part == "summary":
            return 40 if fault == "mobile-summary-40" else 44
        return 40 if fault == "mobile-toggle-40" else 44
    return 40


AC_CSS_FAULTS = ("mobile-summary-40", "mobile-toggle-40")
AC_CSS_ITEMS = [
    ("desktop-summary", ("desktop", "summary")),
    ("desktop-toggle", ("desktop", "toggle")),
    ("mobile-summary", ("mobile", "summary")),
    ("mobile-toggle", ("mobile", "toggle")),
]

matrix(ACTION_CARD_CSS, "w186c-action-card-css-touch-targets", (
    ".wb-action-card__summary {",
    "min-height: 40px;",
    "@media (max-width: 767px) {",
    "min-height: 44px;",
    ".wb-action-card__detail-toggle {",
), observable_rows(computed_rows(AC_CSS_ITEMS, _action_card_css_model), _action_card_css_model, AC_CSS_FAULTS),
    _action_card_css_model, AC_CSS_FAULTS, gap=6000)


# ==============================================================================
# Wave 186C — InlineDecisionCard.tsx / InlineDecisionCard.css
# ==============================================================================

def _inline_decision_view_model(state, fault):
    has_resolution, outcome, syncing, can_decide, variant = state
    if has_resolution and not syncing:
        if fault == "ignore-resolution":
            return ("decision", variant == "dock", can_decide)
        return (f"receipt-{outcome}", False, False)
    if syncing:
        return ("syncing", variant == "dock", False)
    show_beam = (variant == "dock" and can_decide) if fault != "beam-on-timeline" else can_decide
    return ("decision", show_beam, can_decide)


DC_VIEW_FAULTS = ("ignore-resolution", "beam-on-timeline")
DC_VIEW_ITEMS = [
    (f"res{int(r)}-{o}-s{int(s)}-d{int(d)}-{v}", (r, o, s, d, v))
    for r, o, s, d, v in product(
        (False, True),
        ("approved", "denied", "expired"),
        (False, True),
        (False, True),
        ("timeline", "dock"),
    )
]

matrix(DECISION_CARD_TSX, "w186c-inline-decision-view-states", (
    "if (resolution && !syncing) {",
    'data-stream-kind="decision-receipt"',
    "data-decision-outcome={receipt.outcome}",
    "data-beam={dock && canDecide && !syncing}",
    "{!syncing && (canDecide ? (",
), observable_rows(computed_rows(DC_VIEW_ITEMS, _inline_decision_view_model), _inline_decision_view_model, DC_VIEW_FAULTS),
    _inline_decision_view_model, DC_VIEW_FAULTS, gap=2500)


def _inline_decision_css_model(outcome, fault):
    if outcome == "approved":
        return "--danger" if fault == "swap-approved-danger" else "--ok"
    if outcome == "denied":
        return "--ok" if fault == "swap-approved-danger" else "--danger"
    return "--text-3"


DC_CSS_FAULTS = ("swap-approved-danger",)
DC_CSS_ITEMS = [
    ("approved", "approved"),
    ("denied", "denied"),
]

matrix(DECISION_CARD_CSS, "w186c-inline-decision-outcome-tokens", (
    ".wb-paper-room .wb-decision-card--timeline.strip.wb-decision-card--approved {",
    "box-shadow: inset 3px 0 0 var(--ok);",
    ".wb-paper-room .wb-decision-card--timeline.strip.wb-decision-card--denied {",
    "box-shadow: inset 3px 0 0 color-mix(in srgb, var(--danger) 82%, var(--text-1));",
    ".wb-paper-room .wb-decision-card--timeline.strip.wb-decision-card--expired {",
    "box-shadow: inset 3px 0 0 var(--text-3);",
), observable_rows(computed_rows(DC_CSS_ITEMS, _inline_decision_css_model), _inline_decision_css_model, DC_CSS_FAULTS),
    _inline_decision_css_model, DC_CSS_FAULTS, gap=600)


# ==============================================================================
# Wave 186C — MarkdownLite.tsx
# ==============================================================================

def _diff_line_kind_model(line: str, fault):
    if line.startswith("@@"):
        return "meta" if fault == "hunk-as-meta" else "hunk"
    if any(line.startswith(p) for p in ("+++", "---", "diff --git ", "index ", "new file ", "deleted file ", "similarity ", "rename ")):
        return "add" if fault == "meta-as-add" and line.startswith("+++") else "meta"
    if line.startswith("+"):
        return "add"
    if line.startswith("-"):
        return "del"
    return "context"


DIFF_KIND_FAULTS = ("hunk-as-meta", "meta-as-add")
DIFF_KIND_ITEMS = [
    ("hunk", "@@ -1,3 +1,4 @@"),
    ("meta-plus", "+++ b/foo.ts"),
    ("meta-minus", "--- a/foo.ts"),
    ("meta-git", "diff --git a/foo.ts b/foo.ts"),
    ("meta-index", "index abc..def 100644"),
    ("add-line", "+const x = 1;"),
    ("del-line", "-const x = 0;"),
    ("context-line", " const y = 2;"),
]

matrix(MARKDOWN_LITE_TSX, "w186c-markdown-diff-line-kind", (
    "function diffLineKind(line: string) {",
    'if (line.startsWith("@@")) return "hunk";',
    'line.startsWith("+++")',
    'if (line.startsWith("+")) return "add";',
    'if (line.startsWith("-")) return "del";',
    'return "context";',
), observable_rows(computed_rows(DIFF_KIND_ITEMS, _diff_line_kind_model), _diff_line_kind_model, DIFF_KIND_FAULTS),
    _diff_line_kind_model, DIFF_KIND_FAULTS, gap=600)


def _safe_link_model(raw: str, fault):
    href = raw.strip()
    if not href or re.search(r"\s", href) or re.search(r"[\x00-\x1f\x7f]", href):
        return None
    if "\\" in href and fault != "allow-backslash":
        return None
    if re.match(r"^https?://", href, re.I):
        return "external" if "." in href or "localhost" in href else None
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", href):
        return "relative" if fault == "allow-js-scheme" else None
    if href.startswith("//"):
        return "relative" if fault == "allow-proto-relative" else None
    return "relative"


LINK_FAULTS = ("allow-backslash", "allow-js-scheme", "allow-proto-relative")
LINK_ITEMS = [
    ("https-ok", "https://example.com/a"),
    ("http-ok", "http://localhost:3000"),
    ("relative-ok", "/rooms/abc"),
    ("js-scheme-blocked", "javascript:alert(1)"),
    ("data-scheme-blocked", "data:text/html,x"),
    ("proto-relative-blocked", "//evil.example/x"),
    ("backslash-blocked", "/foo\\bar"),
    ("whitespace-blocked", "https://ex.com/a b"),
    ("control-blocked", "https://ex.com/\x07"),
    ("empty-blocked", "   "),
]

matrix(MARKDOWN_LITE_TSX, "w186c-markdown-safe-link-url", (
    "function safeLinkUrl(raw: string): SafeLink | null {",
    'if (!href || WHITESPACE.test(href) || CONTROL_CHARACTER.test(href) || href.includes("\\\\")) return null;',
    'if (URL_SCHEME.test(href) || href.startsWith("//")) return null;',
), observable_rows(computed_rows(LINK_ITEMS, _safe_link_model), _safe_link_model, LINK_FAULTS),
    _safe_link_model, LINK_FAULTS, gap=600)


def _code_collapse_model(state, fault):
    line_count, expanded = state
    collapsible = line_count >= 14 if fault == "gte-collapse" else line_count > 14
    collapsed = collapsible and (True if fault == "ignore-expanded" else not expanded)
    return (collapsible, collapsed)


COLLAPSE_FAULTS = ("gte-collapse", "ignore-expanded")
COLLAPSE_ITEMS = [
    (f"lc{lc}-exp{int(e)}", (lc, e))
    for lc, e in product((0, 1, 13, 14, 15, 20, 40), (False, True))
]

matrix(MARKDOWN_LITE_TSX, "w186c-markdown-code-collapse-state", (
    "const COLLAPSED_CODE_LINE_COUNT = 14;",
    "const collapsible = lineCount > COLLAPSED_CODE_LINE_COUNT;",
    "const collapsed = collapsible && !expanded;",
    'data-collapsible={collapsible ? "true" : "false"}',
    'data-collapsed={collapsed ? "true" : "false"}',
), observable_rows(computed_rows(COLLAPSE_ITEMS, _code_collapse_model), _code_collapse_model, COLLAPSE_FAULTS),
    _code_collapse_model, COLLAPSE_FAULTS, gap=2200)


# ==============================================================================
# Wave 186C — MessageItem.tsx / MessageStream.css
# ==============================================================================

def _message_body_route_model(state, fault):
    msg_type, actor, conclusion = state
    if msg_type == "system":
        return "system-row"
    if conclusion:
        return "markdown" if fault == "skip-conclusion" else "conclusion-card"
    if actor in ("cloud", "local"):
        return "markdown" if fault == "skip-assistant-body" else "assistant-body"
    return "markdown"


MSG_ROUTE_FAULTS = ("skip-conclusion", "skip-assistant-body")
MSG_ROUTE_ITEMS = [
    (f"{mt}-{act}-c{int(c)}", (mt, act, c))
    for mt, act, c in product(("system", "text"), ("me", "human", "cloud", "local"), (False, True))
]

matrix(MESSAGE_ITEM_TSX, "w186c-message-item-body-routing", (
    'if (message.msg_type === "system") {',
    "const receipt = classifySystemDecisionReceipt(text);",
    '? <ConclusionCard content={body.text} author={name} candidates={candidates} onPrefill={onPrefill} />',
    ': (!body.isAttachment || body.text.trim()) && (message.actor === "cloud" || message.actor === "local"',
    "? <AssistantMessageBody text={body.text}",
), observable_rows(computed_rows(MSG_ROUTE_ITEMS, _message_body_route_model), _message_body_route_model, MSG_ROUTE_FAULTS),
    _message_body_route_model, MSG_ROUTE_FAULTS, gap=3200)


def _message_stream_css_model(kind, fault):
    mapping = {
        "approved": "--ok-border",
        "denied": "--danger-border",
        "pending": "--attn-border",
        "diff-add": "--ok-bg",
        "diff-del": "--danger-bg",
    }
    if fault == "swap-diff-colors" and kind in ("diff-add", "diff-del"):
        return "--danger-bg" if kind == "diff-add" else "--ok-bg"
    return mapping[kind]


MS_CSS_FAULTS = ("swap-diff-colors",)
MS_CSS_ITEMS = [
    ("diff-add", "diff-add"),
    ("diff-del", "diff-del"),
]

matrix(MESSAGE_STREAM_CSS, "w186c-message-stream-semantic-tokens", (
    ".wb-room .wb-chat .wb-system--receipt-approved {",
    "border-color: var(--ok-border);",
    ".wb-room .wb-chat .wb-system--receipt-denied {",
    "border-color: var(--danger-border);",
    ".wb-room .wb-chat .wb-system--receipt-pending {",
    "border-color: var(--attn-border);",
    "--wb-diff-add-bg: var(--ok-bg);",
    "--wb-diff-del-bg: var(--danger-bg);",
), observable_rows(computed_rows(MS_CSS_ITEMS, _message_stream_css_model), _message_stream_css_model, MS_CSS_FAULTS),
    _message_stream_css_model, MS_CSS_FAULTS, gap=14000)


# ==============================================================================
# Extended cross-product invariant checks (all grounded in 180B / 186C contracts)
# ==============================================================================

def _action_card_step_order_invariant(state, fault):
    """When any step is attention, overall is attention and focus picks first attention."""
    statuses = state
    overall = _derive_overall_status_model(statuses, "running-beats-attention" if fault == "break-precedence" else None)
    if "attention" in statuses:
        return overall == "attention"
    if "running" in statuses:
        return overall == "running"
    if statuses and all(s == "done" for s in statuses):
        return overall == "done"
    return overall == "pending"


ORDER_INV_FAULTS = ("break-precedence",)
ORDER_INV_ITEMS = [
    (f"seq-{'-'.join(seq)}", seq)
    for seq in product(ALL_STATES, repeat=3)
    if "attention" in seq and "running" in seq
]

matrix(ACTION_CARDS_TS, "w186c-action-precedence-invariant", (
    "export function deriveOverallActionStatus(steps: readonly ActionCardStep[]): ActionStepStatus {",
    'if (steps.some((step) => step.status === "attention")) return "attention";',
    'if (steps.some((step) => step.status === "running")) return "running";',
), observable_rows(computed_rows(ORDER_INV_ITEMS, _action_card_step_order_invariant), _action_card_step_order_invariant, ORDER_INV_FAULTS),
    _action_card_step_order_invariant, ORDER_INV_FAULTS, gap=400)


def _action_card_count_nonnegative_invariant(state, fault):
    """formatActionCardMeta countLabel embeds exact total or attention count."""
    statuses = state
    total = len(statuses)
    status_label, count_label = _format_action_meta_model(statuses, "zero-based-running-idx" if fault == "off-by-one" else None)
    if status_label == "进行中":
        first_run = statuses.index("running") + 1
        return count_label == f"第 {first_run}/{total} 步"
    return True


RUN_INV_FAULTS = ("off-by-one",)
RUN_INV_ITEMS = [
    (f"run-{'-'.join(seq)}", seq)
    for seq in product(("done", "running", "pending"), repeat=3)
    if "running" in seq
]

matrix(ACTION_CARDS_TS, "w186c-action-running-index-1based", (
    "const runningIndex = card.steps.findIndex((step) => step.status === \"running\");",
    ": card.status === \"running\" && runningIndex >= 0",
    "? `第 ${runningIndex + 1}/${total} 步`",
), observable_rows(computed_rows(RUN_INV_ITEMS, _action_card_count_nonnegative_invariant), _action_card_count_nonnegative_invariant, RUN_INV_FAULTS),
    _action_card_count_nonnegative_invariant, RUN_INV_FAULTS, gap=600)


def _code_block_large_boundary_invariant(line_count, fault):
    """Exact boundary at 14: <=14 is compact, >=15 is large."""
    threshold = 13 if fault == "shift-threshold-13" else 14
    is_large = line_count > threshold
    expected = line_count > 14
    return is_large == expected


LARGE_FAULTS = ("shift-threshold-13",)
LARGE_ITEMS = [(f"n-{n}", n) for n in (14, 15)]

matrix(CODE_SUMMARY_TS, "w186c-code-large-threshold-exact", (
    "const LARGE_BLOCK_LINE_THRESHOLD = 14;",
    "const isLarge = safeLineCount > LARGE_BLOCK_LINE_THRESHOLD;",
), observable_rows(computed_rows(LARGE_ITEMS, _code_block_large_boundary_invariant), _code_block_large_boundary_invariant, LARGE_FAULTS),
    _code_block_large_boundary_invariant, LARGE_FAULTS, gap=3000)


def _code_block_summary_stats_invariant(state, fault):
    """Diff stats summary omits zero components and falls back to lineCount."""
    added, removed, line_count = state
    lines = ["+++ b/a.ts"] + ["+x"] * added + ["-y"] * removed
    _, stats, _, a_out, r_out, _ = _summarize_diff_model(("diff", tuple(lines), line_count), "count-meta-plus" if fault == "include-meta-plus" else None)
    return a_out == added and r_out == removed and (("新增" in stats) == (added > 0)) and (("删除" in stats) == (removed > 0))


STATS_INV_FAULTS = ("include-meta-plus",)
STATS_INV_ITEMS = [
    (f"a{a}-r{r}-lc{lc}", (a, r, lc))
    for a, r, lc in product((0, 1, 2, 3), (0, 1, 2, 3), (5, 10, 15, 20))
]

matrix(CODE_SUMMARY_TS, "w186c-code-diff-stats-exact", (
    'if (line.startsWith("+") && !line.startsWith("+++")) addedLines += 1;',
    'else if (line.startsWith("-") && !line.startsWith("---")) removedLines += 1;',
    "if (addedLines > 0) parts.push(`新增 ${addedLines} 行`);",
    "if (removedLines > 0) parts.push(`删除 ${removedLines} 行`);",
), observable_rows(computed_rows(STATS_INV_ITEMS, _code_block_summary_stats_invariant), _code_block_summary_stats_invariant, STATS_INV_FAULTS),
    _code_block_summary_stats_invariant, STATS_INV_FAULTS, gap=800)


def _decision_receipt_always_nonempty_detail(state, fault):
    """Receipt detailLine is always non-empty regardless of metadata presence."""
    outcome, kind, has_by, has_note = state
    _, _, detail = _receipt_model((outcome, kind, has_by, has_note), "empty-fallback-detail" if fault == "drop-fallback" else None)
    return len(detail) > 0


REC_NONEMPTY_FAULTS = ("drop-fallback",)
REC_NONEMPTY_ITEMS = [
    (f"{o}-{k}-no-meta", (o, k, False, False))
    for o, k in product(("approved", "denied", "expired"), ("human", "agent"))
]

matrix(DECISION_STREAM_TS, "w186c-decision-receipt-detail-nonempty", (
    "if (detailParts.length === 0) {",
    "detailParts.push(",
    'resolution.outcome === "approved"',
    'detailLine: detailParts.join(" · "),',
), observable_rows(computed_rows(REC_NONEMPTY_ITEMS, _decision_receipt_always_nonempty_detail), _decision_receipt_always_nonempty_detail, REC_NONEMPTY_FAULTS),
    _decision_receipt_always_nonempty_detail, REC_NONEMPTY_FAULTS, gap=600)


def _decision_redemption_id_idempotent(state, fault):
    """Appending duplicate redemption_id never increases deduped length."""
    n_unique, dup_idx = state
    base = tuple((f"id-{i}", f"red-{i}") for i in range(n_unique))
    extra = (f"id-dup-{dup_idx}", f"red-{dup_idx}")
    deduped = _dedupe_requests_model(base + (extra,), "ignore-redemption-id" if fault == "by-id-only" else None)
    return len(deduped) == n_unique


IDEMP_REQ_FAULTS = ("by-id-only",)
IDEMP_REQ_ITEMS = [
    (f"u{n}-dup{i}", (n, i))
    for n in (1, 2, 3, 4, 5)
    for i in range(n)
]

matrix(DECISION_STREAM_TS, "w186c-decision-dedupe-idempotent", (
    "export function dedupeDecisionRequests(requests: readonly PendingRequest[]): PendingRequest[] {",
    "const seen = new Set<string>();",
    "if (seen.has(key)) continue;",
    "seen.add(key);",
), observable_rows(computed_rows(IDEMP_REQ_ITEMS, _decision_redemption_id_idempotent), _decision_redemption_id_idempotent, IDEMP_REQ_FAULTS),
    _decision_redemption_id_idempotent, IDEMP_REQ_FAULTS, gap=500)


def _room_seat_cache_isolation_invariant(state, fault):
    """Primed cache entry from tx1/r1 must NEVER serve tx2 or r2."""
    tx_pair, room_pair, ref = state
    cached_tx, cur_tx = tx_pair
    cached_room, cur_room = room_pair
    hit, _, _ = _primed_cache_model(
        (cached_tx, cur_tx, cached_room, cur_room, ref, ref, "stale-seat"),
        "ignore-tx-mismatch" if fault == "leak-tx" else None,
    )
    if cached_tx != cur_tx or cached_room != cur_room:
        return not hit
    return hit


ISO_FAULTS = ("leak-tx",)
ISO_ITEMS = [
    (f"{ct}-{qt}-{cr}-{qr}-{ref}", ((ct, qt), (cr, qr), ref))
    for ct, qt in (("tx1", "tx2"), ("tx2", "tx3"), ("tx1", None))
    for cr, qr in (("r1", "r1"), ("r1", "r2"))
    for ref in ("s1", "alpha", "u-beta")
]

matrix(ENGINE_PY, "w180b-seat-cache-tx-isolation-invariant", (
    "def _primed_seat_resolution(db: AsyncSession, room_id: str) -> dict | None:",
    "if transaction is not db.sync_session.get_transaction():",
    "return None",
    "return rooms.get(room_id)",
), observable_rows(computed_rows(ISO_ITEMS, _room_seat_cache_isolation_invariant), _room_seat_cache_isolation_invariant, ISO_FAULTS),
    _room_seat_cache_isolation_invariant, ISO_FAULTS, gap=400)


def _clip_detail_bounds_invariant(state, fault):
    """clipped == (hiddenLineCount > 0) and visible_lines + hidden == total_lines."""
    lc, ml = state
    vis, hidden, clipped = _clip_detail_model((lc, ml), "off-by-one-hidden" if fault == "bad-sum" else None)
    return (clipped == (hidden > 0)) and (vis + hidden == lc) and (vis >= 1)


CLIP_INV_FAULTS = ("bad-sum",)
CLIP_INV_ITEMS = [
    (f"sum-{lc}-{ml}", (lc, ml))
    for lc in (2, 5, 9, 10, 12, 16, 24)
    for ml in (1, 3, 4, 8)
    if lc > ml
]

matrix(ACTION_CARDS_TS, "w186c-action-clip-conservation-invariant", (
    "export function clipActionDetail(",
    "const normalizedLimit = Math.max(1, Math.floor(maxLines));",
    "if (lines.length <= normalizedLimit) {",
    "hiddenLineCount: lines.length - normalizedLimit,",
), observable_rows(computed_rows(CLIP_INV_ITEMS, _clip_detail_bounds_invariant), _clip_detail_bounds_invariant, CLIP_INV_FAULTS),
    _clip_detail_bounds_invariant, CLIP_INV_FAULTS, gap=500)


def _action_focus_step_model(statuses, fault):
    """focusStep picks first attention > first running > first pending > last step."""
    if fault == "pick-first-done":
        for i, s in enumerate(statuses):
            if s == "done":
                return i
    for target in ("attention", "running", "pending"):
        for i, s in enumerate(statuses):
            if s == target:
                return i
    return len(statuses) - 1


FOCUS_FAULTS = ("pick-first-done",)
FOCUS_ITEMS = [
    (f"focus-{'-'.join(seq)}", seq)
    for seq in product(("done", "running", "attention", "pending"), repeat=3)
    if "done" in seq and seq[0] != "done"
]

matrix(ACTION_CARDS_TS, "w186c-action-focus-step-precedence", (
    "const focusStep =",
    'steps.find((step) => step.status === "attention")',
    '?? steps.find((step) => step.status === "running")',
    '?? steps.find((step) => step.status === "pending")',
    "?? steps[steps.length - 1];",
), observable_rows(computed_rows(FOCUS_ITEMS, _action_focus_step_model), _action_focus_step_model, FOCUS_FAULTS),
    _action_focus_step_model, FOCUS_FAULTS, gap=500)


def _code_header_title_model(files, fault):
    """Single file shows basename; multi shows count; zero shows generic 改动摘要."""
    if len(files) == 1:
        base = files[0].split("/")[-1]
        return f"改动摘要 · {files[0]}" if fault == "keep-full-path" else f"改动摘要 · {base}"
    if len(files) > 1:
        return "改动摘要" if fault == "omit-file-count" else f"改动摘要 · {len(files)} 个文件"
    return "改动摘要"


HDR_FAULTS = ("keep-full-path", "omit-file-count")
HDR_ITEMS = [
    ("single-nested-1", ("src/a/one.ts",)),
    ("single-nested-2", ("backend/app/api/rooms.py",)),
    ("single-nested-3", ("frontend/src/pages/AgentsPage.tsx",)),
    ("single-nested-4", ("a/b/c/d.css",)),
    ("single-nested-5", ("dir/sub/mod.py",)),
    ("single-nested-6", ("x/y/z.tsx",)),
    ("two-files", ("a/one.ts", "b/two.ts")),
    ("three-files", ("a/1.ts", "b/2.ts", "c/3.ts")),
    ("four-files", ("1.ts", "2.ts", "3.ts", "4.ts")),
    ("five-files", ("1.ts", "2.ts", "3.ts", "4.ts", "5.ts")),
    ("six-files", ("a", "b", "c", "d", "e", "f")),
]

matrix(CODE_SUMMARY_TS, "w186c-code-header-title-format", (
    "const headerTitle =",
    "files.length === 1",
    "? `改动摘要 · ${baseFileName(files[0])}`",
    ": files.length > 1",
    "? `改动摘要 · ${files.length} 个文件`",
    ': "改动摘要";',
), observable_rows(computed_rows(HDR_ITEMS, _code_header_title_model), _code_header_title_model, HDR_FAULTS),
    _code_header_title_model, HDR_FAULTS, gap=300)


def _decision_receipt_label_matrix(state, fault):
    """formatDecisionReceipt maps outcome × kind to distinct non-empty headline + pill."""
    outcome, kind, has_by, has_time, has_note = state
    label = {"approved": "已同意", "denied": "已拒绝", "expired": "已过期"}[outcome]
    if fault == "merge-expired-denied" and outcome == "expired":
        label = "已拒绝"
    parts = sum((has_by, has_time, has_note))
    return (label, parts > 0 or outcome in ("approved", "denied", "expired"))


REC_MAT_FAULTS = ("merge-expired-denied",)
REC_MAT_ITEMS = [
    (f"exp-{k}-b{int(b)}-t{int(t)}-n{int(n)}", ("expired", k, b, t, n))
    for k, b, t, n in product(("human", "agent"), (False, True), (False, True), (False, True))
]

matrix(DECISION_STREAM_TS, "w186c-decision-expired-distinct-label", (
    "const outcomeLabel =",
    'resolution.outcome === "approved"',
    '? "已同意"',
    ': resolution.outcome === "denied"',
    '? "已拒绝"',
    ': "已过期";',
), observable_rows(computed_rows(REC_MAT_ITEMS, _decision_receipt_label_matrix), _decision_receipt_label_matrix, REC_MAT_FAULTS),
    _decision_receipt_label_matrix, REC_MAT_FAULTS, gap=400)


def _seat_multi_ref_order_invariant(state, fault):
    """First unresolvable ref in routine order always determines rejection."""
    statuses = state  # tuple of bool (True=resolved, False=unresolved)
    if all(statuses):
        return None
    if fault == "pick-last-unresolved":
        return max(i for i, ok in enumerate(statuses) if not ok)
    return min(i for i, ok in enumerate(statuses) if not ok)


SEAT_ORD_FAULTS = ("pick-last-unresolved",)
SEAT_ORD_ITEMS = [
    (f"ord-{''.join('1' if b else '0' for b in seq)}", seq)
    for n in (2, 3, 4)
    for seq in product((True, False), repeat=n)
    if seq.count(False) >= 2
]

matrix(ROOMS_PY, "w180b-routine-seats-first-failure-order", (
    "await resolve_room_seats(db, room.id, refs)",
    "for routine in routines:",
    "if isinstance(ref, str) and ref.strip():",
), observable_rows(computed_rows(SEAT_ORD_ITEMS, _seat_multi_ref_order_invariant), _seat_multi_ref_order_invariant, SEAT_ORD_FAULTS),
    _seat_multi_ref_order_invariant, SEAT_ORD_FAULTS, gap=400)


def _engine_ambiguity_count_invariant(match_count, fault):
    """resolve_room_seats returns a seat iff len(found) == 1."""
    if fault == "accept-multiple":
        return match_count >= 1
    return match_count == 1


AMBIG_FAULTS = ("accept-multiple",)
AMBIG_ITEMS = [(f"matches-{n}", n) for n in (2, 3, 4, 5, 6, 8, 10)]

matrix(ENGINE_PY, "w180b-seat-ambiguity-exact-one", (
    "resolved = {",
    "ref: next(iter(found.values())) if len(found) == 1 else None",
    "for ref, found in matches.items()",
), observable_rows(computed_rows(AMBIG_ITEMS, _engine_ambiguity_count_invariant), _engine_ambiguity_count_invariant, AMBIG_FAULTS),
    _engine_ambiguity_count_invariant, AMBIG_FAULTS, gap=300)


def _engine_dedupe_refs_count_invariant(raw_refs, fault):
    """Deduplicating refs preserves first-seen order and shrinks query IN list."""
    out = list(raw_refs) if fault == "skip-dedupe" else list(dict.fromkeys(raw_refs))
    return tuple(out)


DED_REF_FAULTS = ("skip-dedupe",)
DED_REF_ITEMS = [
    ("d1", ("a", "a")),
    ("d2", ("a", "b", "a")),
    ("d3", ("a", "b", "b", "c")),
    ("d4", ("x", "y", "x", "y")),
    ("d5", ("s1", "s2", "s3", "s1")),
    ("d6", ("k1", "k1", "k1")),
    ("d7", ("u1", "u2", "u1", "u3", "u2")),
    ("d8", ("r1", "r2", "r3", "r2")),
]

matrix(ENGINE_PY, "w180b-resolve-refs-dedupe-order", (
    "refs = list(dict.fromkeys(seat_refs))",
    "if not refs:",
    "return {}",
), observable_rows(computed_rows(DED_REF_ITEMS, _engine_dedupe_refs_count_invariant), _engine_dedupe_refs_count_invariant, DED_REF_FAULTS),
    _engine_dedupe_refs_count_invariant, DED_REF_FAULTS, gap=300)


def _decision_card_decide_key_model(state, fault):
    """decide(allow) remembers approved key when allow=True and clears when allow=False."""
    allow, syncing = state
    if syncing:
        return "blocked"
    if allow:
        return "cleared" if fault == "never-remember" else "remembered"
    return "remembered" if fault == "remember-on-deny" else "cleared"


DEC_KEY_FAULTS = ("never-remember", "remember-on-deny")
DEC_KEY_ITEMS = [
    ("allow-nosync", (True, False)),
    ("deny-nosync", (False, False)),
]

matrix(DECISION_CARD_TSX, "w186c-inline-decision-approved-key-lifecycle", (
    "const decide = (allow: boolean) => {",
    "if (allow) rememberApprovedDecisionKey(request);",
    "else clearApprovedDecisionKey(request);",
    "onDecide(request, allow);",
), observable_rows(computed_rows(DEC_KEY_ITEMS, _decision_card_decide_key_model), _decision_card_decide_key_model, DEC_KEY_FAULTS),
    _decision_card_decide_key_model, DEC_KEY_FAULTS, gap=300)


def _action_detail_clip_matrix(state, fault):
    """clipActionDetail returns clipped=False when lines <= maxLines, clipped=True otherwise."""
    lines, max_lines = state
    limit = max(1, math.floor(max_lines))
    _, hidden, clipped = _clip_detail_model((lines, max_lines), "off-by-one-hidden" if fault == "bad-hidden" else None)
    if lines <= limit:
        return (not clipped) and hidden == 0
    return clipped and hidden == (lines - limit)


CLIP_MAT_FAULTS = ("bad-hidden",)
CLIP_MAT_ITEMS = [
    (f"cm-{lc}-m{ml}", (lc, ml))
    for lc in (3, 5, 8, 9, 10, 11, 14, 16, 20, 25)
    for ml in (1, 2, 4, 6, 8)
    if lc > ml
]

matrix(ACTION_CARDS_TS, "w186c-action-clip-exact-hidden-count", (
    "export function clipActionDetail(",
    "const normalizedLimit = Math.max(1, Math.floor(maxLines));",
    "if (lines.length <= normalizedLimit) {",
    "hiddenLineCount: lines.length - normalizedLimit,",
    "clipped: true,",
), observable_rows(computed_rows(CLIP_MAT_ITEMS, _action_detail_clip_matrix), _action_detail_clip_matrix, CLIP_MAT_FAULTS),
    _action_detail_clip_matrix, CLIP_MAT_FAULTS, gap=600)


def _markdown_diff_kind_matrix(state, fault):
    """Every diff prefix maps to its exact CSS data-diff-kind class."""
    prefix, body = state
    line = prefix + body
    kind = _diff_line_kind_model(line, "meta-as-add" if fault == "plus-hdr-as-add" else None)
    expected = {
        "+++": "meta",
        "---": "meta",
        "diff --git ": "meta",
        "index ": "meta",
        "@@": "hunk",
        "+": "add",
        "-": "del",
    }[prefix]
    return kind == expected


MD_DIFF_FAULTS = ("plus-hdr-as-add",)
MD_DIFF_ITEMS = [
    (f"hdr-plus-{i}", ("+++", f" b/file{i}.ts"))
    for i in range(1, 11)
]

matrix(MARKDOWN_LITE_TSX, "w186c-markdown-diff-header-meta-invariant", (
    "function diffLineKind(line: string) {",
    'line.startsWith("+++")',
    ') return "meta";',
    'if (line.startsWith("+")) return "add";',
), observable_rows(computed_rows(MD_DIFF_ITEMS, _markdown_diff_kind_matrix), _markdown_diff_kind_matrix, MD_DIFF_FAULTS),
    _markdown_diff_kind_matrix, MD_DIFF_FAULTS, gap=400)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
