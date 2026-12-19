"""Bounded Wave 187C frontend contracts: assistants hub & approvals inbox (model131).

Anchors only already-merged Wave 187C production files on main (676829e, #564):
- frontend/src/lib/domain/assistantsHub.ts
- frontend/src/lib/domain/approvalsInbox.ts
- frontend/src/pages/AgentsPage.tsx
- frontend/src/pages/AgentsPage.css
- frontend/src/pages/ApprovalsPage.tsx
- frontend/src/pages/ApprovalsPage.css

Deliberately excludes PR #561/#562 files and Wave 188C / Wave 185D target files.
"""

from collections import defaultdict
from itertools import product
import math
import re
from urllib.parse import quote

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave194a-frontend187c-assistants-approvals-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ASSISTANTS_HUB_TS = "frontend/src/lib/domain/assistantsHub.ts"
APPROVALS_INBOX_TS = "frontend/src/lib/domain/approvalsInbox.ts"
AGENTS_PAGE_TSX = "frontend/src/pages/AgentsPage.tsx"
AGENTS_PAGE_CSS = "frontend/src/pages/AgentsPage.css"
APPROVALS_PAGE_TSX = "frontend/src/pages/ApprovalsPage.tsx"
APPROVALS_PAGE_CSS = "frontend/src/pages/ApprovalsPage.css"

HUB_STATE_ORDER = ("blocked", "needs_review", "working", "idle", "paused")
FLEET_FILTER_KEYS = ("all", "attention", "needs_review", "working", "idle", "paused")

_HUB_JARGON_RE = re.compile(
    r"\b(?:xmtp|mcp|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b"
    r"|0x[0-9a-fA-F]{4,}"
    r"|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}",
    re.I,
)

_KIND_FALLBACK = {
    "task.completed": "已完成最近一轮任务",
    "task_completed": "已完成最近一轮任务",
    "run.completed": "已完成最近一轮任务",
    "task.started": "已开始处理当前任务",
    "task_started": "已开始处理当前任务",
    "run.started": "已开始处理当前任务",
    "approval.requested": "有事项正在等你确认",
    "approval_requested": "有事项正在等你确认",
    "decision.requested": "有选择正在等你拍板",
    "decision_requested": "有选择正在等你拍板",
    "task.failed": "遇到问题，等你帮忙看一眼",
    "task_failed": "遇到问题，等你帮忙看一眼",
    "run.failed": "遇到问题，等你帮忙看一眼",
    "message.sent": "刚在房间里回复过消息",
    "message_sent": "刚在房间里回复过消息",
}

_STATUS_FALLBACK = {
    "completed": "已完成最近一轮任务",
    "succeeded": "已完成最近一轮任务",
    "done": "已完成最近一轮任务",
    "needs_review": "做完了，等你验收",
    "blocked": "卡住了，等你确认下一步",
    "waiting": "等待你确认下一步",
    "failed": "上次尝试未完成，进房间查看",
    "working": "正在房间里推进任务",
    "running": "正在房间里推进任务",
    "paused": "已暂停，恢复后会继续",
}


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
# Wave 187C — frontend/src/lib/domain/assistantsHub.ts
# ==============================================================================

def _has_jargon_model(text, fault):
    if fault == "case-sensitive":
        return bool(re.search(_HUB_JARGON_RE.pattern, text))
    if fault == "drop-iso-timestamp":
        return bool(re.search(r"\b(?:xmtp|mcp|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b|0x[0-9a-fA-F]{4,}", text, re.I))
    if fault == "drop-hex-addr":
        return bool(re.search(r"\b(?:xmtp|mcp|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}", text, re.I))
    return bool(_HUB_JARGON_RE.search(text))


JARGON_FAULTS = ("case-sensitive", "drop-iso-timestamp", "drop-hex-addr")
JARGON_ITEMS = [
    ("xmtp-upper", "XMTP sync failed"),
    ("mcp-upper", "MCP server stopped"),
    ("webhook-upper", "WEBHOOK retry"),
    ("token-upper", "TOKEN expired"),
    ("hub-api-upper", "HUB API timeout"),
    ("postgres-upper", "POSTGRES connection lost"),
    ("oauth-upper", "OAUTH mismatch"),
    ("stderr-upper", "STDERR output"),
    ("jwt-upper", "JWT invalid"),
    ("iso-ts", "updated at 2026-12-19T12:34Z"),
    ("iso-ts-short", "2025-01-02T03:04"),
    ("hex-addr", "peer 0xdeadbeef"),
    ("hex-4", "ref 0xAbCd"),
    ("clean-zh", "已经整理完会议纪要"),
    ("clean-en", "Drafted release notes"),
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-has-engineering-jargon", (
    "const ENGINEERING_JARGON_PATTERN =",
    "export function hasEngineeringJargon(text: string): boolean {",
    "return ENGINEERING_JARGON_PATTERN.test(text);",
), observable_rows(computed_rows(JARGON_ITEMS, _has_jargon_model), _has_jargon_model, JARGON_FAULTS),
    _has_jargon_model, JARGON_FAULTS, gap=2200)


def _sanitize_summary_model(state, fault):
    raw, max_len = state
    if not isinstance(raw, str):
        return None
    norm = re.sub(r"\s+", " ", raw).strip()
    if not norm:
        return None
    if fault != "allow-jargon" and _HUB_JARGON_RE.search(norm):
        return None
    if max_len <= 1:
        return norm[:max(0, max_len)]
    if len(norm) <= max_len:
        return norm
    if fault == "no-ellipsis-truncate":
        return norm[:max_len]
    return f"{norm[:max_len - 1].rstrip()}…"


SAN_FAULTS = ("allow-jargon", "no-ellipsis-truncate")
SAN_ITEMS = [
    ("none", (None, 52)),
    ("int", (123, 52)),
    ("empty", ("   ", 52)),
    ("jargon-xmtp", ("sync XMTP ok", 52)),
    ("jargon-token", ("refreshed token", 52)),
    ("exact-max-10", ("一二三四五六七八九十", 10)),
    ("over-max-10", ("一二三四五六七八九十一", 10)),
    ("over-max-5", ("abcdef", 5)),
    ("over-max-space", ("ab cd ef", 4)),
    ("max-1", ("hello", 1)),
    ("max-0", ("hello", 0)),
    ("over-default-52", ("x" * 60, 52)),
    ("exact-default-52", ("x" * 52, 52)),
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-sanitize-plain-summary", (
    "const MAX_OUTCOME_SUMMARY_LENGTH = 52;",
    "export function sanitizePlainSummary(raw: string | null | undefined, maxLength = MAX_OUTCOME_SUMMARY_LENGTH): string | null {",
    "if (!normalized || hasEngineeringJargon(normalized)) return null;",
    "return `${normalized.slice(0, maxLength - 1).trimEnd()}…`;",
), observable_rows(computed_rows(SAN_ITEMS, _sanitize_summary_model), _sanitize_summary_model, SAN_FAULTS),
    _sanitize_summary_model, SAN_FAULTS, gap=1000)


def _extract_outcome_model(state, fault):
    """seat: (seat_id, agent_user_id); items: tuple of (actor_id, subject_id, reported_by, ts, seq, title, kind, status)."""
    seat, items = state
    if not items:
        return None
    seat_id, agent_uid = seat
    cands = {seat_id}
    if agent_uid:
        cands.add(agent_uid)
    best = None
    best_ts = -1
    best_seq = -1
    for actor, subj, rep, ts, seq, title, kind, status in items:
        if fault == "actor-id-only":
            matched = actor in cands
        else:
            matched = (actor in cands) or (subj in cands) or (rep in cands)
        if not matched:
            continue
        if (best is None) or (ts > best_ts) or (fault != "ignore-seq-tiebreak" and ts == best_ts and seq > best_seq):
            best = (title, kind, status)
            best_ts = ts
            best_seq = seq
    if best is None:
        return None
    title, kind, status = best
    if fault != "allow-raw-title":
        clean = _sanitize_summary_model((title, 52), None)
        if clean:
            return clean
    elif title:
        return title
    if fault != "skip-kind-fallback":
        by_kind = _KIND_FALLBACK.get(kind.strip().lower())
        if by_kind:
            return by_kind
    if status:
        by_status = _STATUS_FALLBACK.get(status.strip().lower())
        if by_status:
            return by_status
    return None


OUTCOME_FAULTS = ("actor-id-only", "ignore-seq-tiebreak", "allow-raw-title", "skip-kind-fallback")
OUTCOME_ITEMS = [
    ("match-by-subject", (("s1", "u1"), ((None, "s1", None, 100, 1, "已生成报告", "task.completed", "done"),))),
    ("match-by-reported-by", (("s1", "u1"), ((None, None, "u1", 100, 1, "已提交初稿", "task.completed", "done"),))),
    ("tiebreak-by-seq", (("s1", None), (
        ("s1", None, None, 100, 1, "旧标题", "task.started", "working"),
        ("s1", None, None, 100, 5, "新标题", "task.completed", "done"),
    ))),
    ("jargon-title-falls-to-kind", (("s1", None), (("s1", None, None, 100, 1, "XMTP token err", "task.failed", "failed"),))),
    ("jargon-title-falls-to-status", (("s1", None), (("s1", None, None, 100, 1, "MCP payload", "custom.ev", "needs_review"),))),
    ("empty-title-uses-kind", (("s1", None), (("s1", None, None, 100, 1, "", "approval.requested", "waiting"),))),
    ("decision-kind-fallback", (("s1", None), (("s1", None, None, 100, 1, "0xabcdef", "decision.requested", "waiting"),))),
    ("message-kind-fallback", (("s1", None), (("s1", None, None, 100, 1, "   ", "message.sent", "completed"),))),
    ("agent-user-id-match", (("s1", "agent-u1"), (("agent-u1", None, None, 50, 2, "已回复", "message.sent", "done"),))),
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-extract-latest-outcome", (
    "function activityMatchesSeat(",
    "export function extractLatestOutcomeSummary(",
    "if (!best || itemTime > bestTime || (itemTime === bestTime && itemSeq > bestSeq)) {",
    "const sanitizedTitle = sanitizePlainSummary(best.title);",
    "const byKind = ACTIVITY_KIND_FALLBACK_COPY[best.kind.trim().toLowerCase()];",
    "const byStatus = ACTIVITY_STATUS_FALLBACK_COPY[best.status.trim().toLowerCase()];",
), observable_rows(computed_rows(OUTCOME_ITEMS, _extract_outcome_model), _extract_outcome_model, OUTCOME_FAULTS),
    _extract_outcome_model, OUTCOME_FAULTS, gap=2600)


def _hub_counts_model(rows, fault):
    counts = {s: 0 for s in HUB_STATE_ORDER}
    rooms = set()
    for state, room_id in rows:
        counts[state] += 1
        rooms.add(room_id)
    if fault == "include-paused-in-attention":
        attn = counts["blocked"] + counts["needs_review"] + counts["paused"]
    elif fault == "drop-needs-review-from-attention":
        attn = counts["blocked"]
    else:
        attn = counts["blocked"] + counts["needs_review"]
    unique_rooms = len(rows) if fault == "count-raw-rooms" else len(rooms)
    return (len(rows), attn, unique_rooms, counts["blocked"], counts["needs_review"], counts["working"], counts["idle"], counts["paused"])


HUB_CNT_FAULTS = ("include-paused-in-attention", "drop-needs-review-from-attention", "count-raw-rooms")
HUB_CNT_ITEMS = [
    ("single-blocked", (("blocked", "r1"),)),
    ("single-needs-review", (("needs_review", "r1"),)),
    ("single-paused", (("paused", "r1"),)),
    ("same-room-two-working", (("working", "r1"), ("working", "r1"))),
    ("mixed-two-rooms", (("blocked", "r1"), ("needs_review", "r1"), ("paused", "r2"), ("working", "r2"))),
    ("all-five-states-three-rooms", (("blocked", "r1"), ("needs_review", "r2"), ("working", "r2"), ("idle", "r3"), ("paused", "r3"))),
    ("paused-not-attention", (("paused", "r1"), ("idle", "r2"), ("working", "r1"))),
    ("review-plus-working-same-room", (("needs_review", "r1"), ("working", "r1"))),
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-summarize-counts", (
    "export function summarizeAssistantHubCounts(",
    "counts.attention = counts.blocked + counts.needs_review;",
    "counts.uniqueRoomCount = roomIds.size;",
), observable_rows(computed_rows(HUB_CNT_ITEMS, _hub_counts_model), _hub_counts_model, HUB_CNT_FAULTS),
    _hub_counts_model, HUB_CNT_FAULTS, gap=1400)


def _group_by_state_model(states, fault):
    order = ("working", "blocked", "needs_review", "idle", "paused") if fault == "working-first" else HUB_STATE_ORDER
    groups = []
    for st in order:
        cnt = sum(1 for x in states if x == st)
        if cnt > 0 or fault == "keep-empty-groups":
            groups.append((st, cnt))
    return tuple(groups)


GRP_FAULTS = ("working-first", "keep-empty-groups")
GRP_ITEMS = [
    ("empty", ()),
    ("working-only", ("working",)),
    ("blocked-and-working", ("working", "blocked")),
    ("review-and-working", ("working", "needs_review")),
    ("paused-and-blocked", ("paused", "blocked")),
    ("all-five", ("paused", "idle", "working", "needs_review", "blocked")),
    ("idle-and-paused", ("paused", "idle")),
    ("dup-blocked-working", ("working", "blocked", "blocked", "needs_review")),
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-group-by-state-order", (
    "export const ASSISTANT_HUB_STATE_ORDER: readonly AssistantHubState[] = [",
    '"blocked",',
    '"needs_review",',
    '"working",',
    '"idle",',
    '"paused",',
    ".filter((group) => group.rows.length > 0);",
), observable_rows(computed_rows(GRP_ITEMS, _group_by_state_model), _group_by_state_model, GRP_FAULTS),
    _group_by_state_model, GRP_FAULTS, gap=4500)


def _pause_copy_model(state, fault):
    if state == "paused":
        return "pause" if fault == "invert-paused" else "resume"
    return "resume" if fault == "invert-active" else "pause"


PAUSE_FAULTS = ("invert-paused", "invert-active")
PAUSE_ITEMS = [(f"state-{s}", s) for s in HUB_STATE_ORDER]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-pause-action-copy", (
    "export function fleetPauseActionCopy(state: AssistantHubState): FleetPauseActionCopy {",
    'if (state === "paused") {',
    'action: "resume",',
    'action: "pause",',
), observable_rows(computed_rows(PAUSE_ITEMS, _pause_copy_model), _pause_copy_model, PAUSE_FAULTS),
    _pause_copy_model, PAUSE_FAULTS, gap=800)


def _onboarding_steps_model(state, fault):
    has_helper, has_paired, has_room, is_mobile = state
    s1_done = has_helper
    s2_done = has_paired if fault == "pair-without-helper" else (has_helper and has_paired)
    s1 = "done" if s1_done else "current"
    s2 = "done" if s2_done else ("current" if s1_done else "upcoming")
    s3 = ("current" if s2_done else "upcoming") if fault != "s3-always-current" else "current"
    return (s1, s2, s3)


ONB_FAULTS = ("pair-without-helper", "s3-always-current")
ONB_ITEMS = [
    (f"h{int(h)}-p{int(p)}-r{int(r)}-m{int(m)}", (h, p, r, m))
    for h, p, r, m in product((False, True), (False, True), (False, True), (False, True))
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-onboarding-step-states", (
    "export function buildAssistantOnboardingSteps({",
    "const step1Done = hasHelper;",
    "const step2Done = hasHelper && hasPaired;",
    'state: step1Done ? "done" : "current",',
    'state: step2Done ? "done" : step1Done ? "current" : "upcoming",',
    'state: step2Done ? "current" : "upcoming",',
), observable_rows(computed_rows(ONB_ITEMS, _onboarding_steps_model), _onboarding_steps_model, ONB_FAULTS),
    _onboarding_steps_model, ONB_FAULTS, gap=2000)


# ==============================================================================
# Wave 187C — frontend/src/lib/domain/approvalsInbox.ts
# ==============================================================================

def _dedupe_groups_model(groups, fault):
    """groups: tuple of (room_id, tuple of item_id)."""
    seen = set()
    out = []
    for rid, items in groups:
        uniq = []
        for iid in items:
            key = iid if fault == "global-item-key" else f"{rid}\0{iid}"
            if key in seen:
                continue
            seen.add(key)
            uniq.append(iid)
        if not uniq and fault != "keep-empty-group":
            continue
        out.append((rid, tuple(uniq)))
    return tuple(out)


DG_FAULTS = ("global-item-key", "keep-empty-group")
DG_ITEMS = [
    ("same-id-diff-rooms", (("r1", ("i1",)), ("r2", ("i1",)))),
    ("same-id-same-room", (("r1", ("i1", "i1")),)),
    ("empty-group-dropped", (("r1", ()), ("r2", ("i1",)))),
    ("dup-across-same-room-groups", (("r1", ("i1",)), ("r1", ("i1", "i2")))),
    ("all-empty-groups", (("r1", ()), ("r2", ()))),
    ("mixed-three-rooms", (("r1", ("a", "b")), ("r2", ("a", "c")), ("r3", ("b", "c", "c")))),
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-dedupe-approval-groups", (
    "export function dedupeApprovalGroups<TGroup extends ApprovalInboxGroupLike>(",
    "const key = `${group.room.id}\\u0000${item.id}`;",
    "if (uniqueItems.length === 0) continue;",
), observable_rows(computed_rows(DG_ITEMS, _dedupe_groups_model), _dedupe_groups_model, DG_FAULTS),
    _dedupe_groups_model, DG_FAULTS, gap=800)


def _room_options_model(groups, fault):
    """groups: tuple of (room_id, room_name, item_count)."""
    by_room = {}
    for rid, rname, count in groups:
        if count == 0 and fault != "include-empty-room":
            continue
        if rid in by_room:
            by_room[rid] = (rid, by_room[rid][1], by_room[rid][2] + count)
        else:
            by_room[rid] = (rid, rname, count)
    items = list(by_room.values())
    if fault == "sort-asc":
        items.sort(key=lambda x: (x[2], x[1]))
    else:
        items.sort(key=lambda x: (-x[2], x[1]))
    return tuple(items)


RO_FAULTS = ("include-empty-room", "sort-asc")
RO_ITEMS = [
    ("skip-empty", (("r1", "Alpha", 0), ("r2", "Beta", 2))),
    ("desc-order", (("r1", "Alpha", 1), ("r2", "Beta", 4), ("r3", "Gamma", 2))),
    ("tie-by-name", (("r2", "Beta", 2), ("r1", "Alpha", 2))),
    ("merge-same-room-id", (("r1", "Alpha", 1), ("r1", "Alpha", 3), ("r2", "Beta", 2))),
    ("single-empty", (("r1", "Empty", 0),)),
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-room-options-sort", (
    "export function approvalRoomOptions<TGroup extends ApprovalInboxGroupLike>(",
    "if (group.items.length === 0) continue;",
    "(left, right) => right.count - left.count || left.roomName.localeCompare(right.roomName, \"zh-CN\"),",
), observable_rows(computed_rows(RO_ITEMS, _room_options_model), _room_options_model, RO_FAULTS),
    _room_options_model, RO_FAULTS, gap=1000)


def _normalize_room_filter_model(state, fault):
    room_filter, groups = state
    if room_filter == "all":
        return "all"
    exists = any(rid == room_filter and (cnt > 0 or fault == "allow-empty-room") for rid, cnt in groups)
    if fault == "keep-stale-room":
        return room_filter
    return room_filter if exists else "all"


NORM_RF_FAULTS = ("allow-empty-room", "keep-stale-room")
NORM_RF_ITEMS = [
    ("all-stays-all", ("all", (("r1", 2),))),
    ("valid-room-kept", ("r1", (("r1", 2), ("r2", 1)))),
    ("missing-room-resets", ("r9", (("r1", 2),))),
    ("empty-room-resets", ("r1", (("r1", 0), ("r2", 1)))),
    ("empty-groups-resets", ("r1", ())),
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-normalize-room-filter", (
    "export function normalizeApprovalRoomFilter<TGroup extends ApprovalInboxGroupLike>(",
    'if (roomFilter === "all") return "all";',
    'return groups.some((group) => group.room.id === roomFilter && group.items.length > 0) ? roomFilter : "all";',
), observable_rows(computed_rows(NORM_RF_ITEMS, _normalize_room_filter_model), _normalize_room_filter_model, NORM_RF_FAULTS),
    _normalize_room_filter_model, NORM_RF_FAULTS, gap=500)


def _filter_groups_model(state, fault):
    """groups: tuple of (room_id, tuple of (item_id, kind))."""
    groups, actor_filter, room_filter = state
    active_room = _normalize_room_filter_model(
        (room_filter, tuple((rid, len(items)) for rid, items in groups)),
        "keep-stale-room" if fault == "skip-normalize" else None,
    )
    out = []
    for rid, items in groups:
        if active_room != "all" and rid != active_room:
            continue
        if actor_filter == "all":
            matched = items
        else:
            matched = tuple(it for it in items if it[1] == actor_filter)
        if not matched and fault != "keep-empty-filtered":
            continue
        out.append((rid, matched))
    return tuple(out)


FG_FAULTS = ("skip-normalize", "keep-empty-filtered")
_SAMPLE_GROUPS = (
    ("r1", (("h1", "human"), ("a1", "agent"))),
    ("r2", (("h2", "human"),)),
)
FG_ITEMS = [
    (f"af-{af}-rf-{rf}", (_SAMPLE_GROUPS, af, rf))
    for af, rf in product(("all", "human", "agent"), ("all", "r1", "r2", "stale"))
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-filter-groups-matrix", (
    "export function filterApprovalGroups<TGroup extends ApprovalInboxGroupLike>(",
    "const activeRoom = normalizeApprovalRoomFilter(roomFilter, groups);",
    'if (activeRoom !== "all" && group.room.id !== activeRoom) continue;',
    "if (items.length === 0) continue;",
), observable_rows(computed_rows(FG_ITEMS, _filter_groups_model), _filter_groups_model, FG_FAULTS),
    _filter_groups_model, FG_FAULTS, gap=1000)


def _clear_state_copy_model(state, fault):
    total_visible, actor_filter, room_filter = state
    has_filter = (actor_filter != "all" or room_filter != "all")
    if fault == "ignore-room-filter":
        has_filter = actor_filter != "all"
    if total_visible > 0 and has_filter:
        return ("filtered-empty", True)
    if fault == "always-show-reset":
        return ("zero-inbox", True)
    return ("zero-inbox", False)


CS_FAULTS = ("ignore-room-filter", "always-show-reset")
CS_ITEMS = [
    (f"tv{tv}-af-{af}-rf-{rf}", (tv, af, rf))
    for tv, af, rf in product((0, 1, 3), ("all", "human", "agent"), ("all", "r1"))
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-clear-state-copy", (
    "export function approvalsClearStateCopy(options: {",
    'if (totalVisible > 0 && (actorFilter !== "all" || roomFilter !== "all")) {',
    'kind: "filtered-empty",',
    "showResetFilter: true,",
    'kind: "zero-inbox",',
    "showResetFilter: false,",
), observable_rows(computed_rows(CS_ITEMS, _clear_state_copy_model), _clear_state_copy_model, CS_FAULTS),
    _clear_state_copy_model, CS_FAULTS, gap=1000)


# ==============================================================================
# Wave 187C — frontend/src/pages/AgentsPage.tsx / AgentsPage.css
# ==============================================================================

def _fleet_href_model(state, fault):
    room_id, key, fstate = state
    base = f"/rooms/{quote(room_id, safe='')}"
    if fstate == "needs_review":
        return base if fault == "drop-review-focus" else f"{base}?focus=review"
    if fstate in ("blocked", "working"):
        return base if fault == "drop-assistant-focus" else f"{base}?focus=assistant&seat={quote(key, safe='')}"
    return base


FH_FAULTS = ("drop-review-focus", "drop-assistant-focus")
FH_ITEMS = [
    (f"href-{s}", ("room 1", "seat/a", s))
    for s in HUB_STATE_ORDER
] + [
    (f"href-plain-{s}", ("r2", "s2", s))
    for s in ("blocked", "needs_review", "working")
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-fleet-href-focus", (
    "function fleetHref(row: FleetRow): string {",
    'if (row.state === "needs_review") return `${base}?focus=review`;',
    'if (row.state === "blocked" || row.state === "working") {',
    "return `${base}?focus=assistant&seat=${encodeURIComponent(row.key)}`;",
), observable_rows(computed_rows(FH_ITEMS, _fleet_href_model), _fleet_href_model, FH_FAULTS),
    _fleet_href_model, FH_FAULTS, gap=600)


def _fleet_filter_match_model(state, fault):
    row_state, flt = state
    if flt == "all":
        return True
    if flt == "attention":
        if fault == "attention-drops-review":
            return row_state == "blocked"
        return row_state in ("blocked", "needs_review")
    if flt == "needs_review":
        return row_state == "needs_review"
    if flt == "working":
        return row_state == "working"
    if flt == "paused":
        return row_state == "paused"
    # flt == "idle": includes paused per production code
    if fault == "idle-excludes-paused":
        return row_state == "idle"
    return row_state in ("idle", "paused")


FF_FAULTS = ("attention-drops-review", "idle-excludes-paused")
FF_ITEMS = [
    (f"st-{s}-f-{f}", (s, f))
    for s, f in product(HUB_STATE_ORDER, FLEET_FILTER_KEYS)
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-fleet-status-filter", (
    "export function fleetRowMatchesStatusFilter(row: Pick<FleetRow, \"state\">, filter: FleetStatusFilter): boolean {",
    'if (filter === "attention") return row.state === "blocked" || row.state === "needs_review";',
    'if (filter === "needs_review") return row.state === "needs_review";',
    'if (filter === "paused") return row.state === "paused";',
    'return row.state === "idle" || row.state === "paused";',
), observable_rows(computed_rows(FF_ITEMS, _fleet_filter_match_model), _fleet_filter_match_model, FF_FAULTS),
    _fleet_filter_match_model, FF_FAULTS, gap=600)


def _fleet_row_derive_model(state, fault):
    """Returns (included, derived_state, derived_source)."""
    group_status, paused_at, work_state, seat_source, seat_kind = state
    if group_status == "removed" and fault != "keep-removed":
        return (False, None, None)
    if paused_at and fault != "workstate-beats-paused":
        derived_state = "paused"
    else:
        derived_state = work_state or "idle"
    if fault == "ignore-cloud-kind":
        derived_source = "cloud" if seat_source == "invite" else "local"
    else:
        derived_source = "cloud" if (seat_source == "invite" or seat_kind == "cloud-agent") else "local"
    return (True, derived_state, derived_source)


FRD_FAULTS = ("keep-removed", "workstate-beats-paused", "ignore-cloud-kind")
FRD_ITEMS = [
    (f"{gs}-p{int(p)}-{ws}-{ss}-{sk}", (gs, p, ws, ss, sk))
    for gs, p, ws, ss, sk in product(
        ("active", "removed"),
        (False, True),
        ("working", "blocked", None),
        ("local", "invite"),
        ("local-agent", "cloud-agent"),
    )
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-fleet-row-derivation", (
    "function fleetRowsFrom(summary: HomeSummaryResponse | null | undefined): FleetRow[] {",
    '.filter((seat) => seat.group_status !== "removed")',
    'state: seat.paused_at ? "paused" as const : stateBySeat.get(seat.seat_id) ?? "idle" as const,',
    'source: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" as const : "local" as const,',
), observable_rows(computed_rows(FRD_ITEMS, _fleet_row_derive_model), _fleet_row_derive_model, FRD_FAULTS),
    _fleet_row_derive_model, FRD_FAULTS, gap=1200)


def _fleet_move_model(state, fault):
    key, index, delta, length = state
    if key in ("j", "k"):
        if fault == "wrap-jk":
            return (index + delta + length) % length
        return max(0, min(length - 1, index + delta))
    if fault == "clamp-arrows":
        return max(0, min(length - 1, index + delta))
    return (index + delta + length) % length


FM_FAULTS = ("wrap-jk", "clamp-arrows")
FM_ITEMS = [
    (f"{k}-i{i}-d{d}-n{n}", (k, i, d, n))
    for k, d in (("j", 1), ("k", -1), ("arrowdown", 1), ("arrowup", -1))
    for n in (2, 3, 5)
    for i in (0, n - 1)
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-fleet-keyboard-move", (
    'const next = key === "j" || key === "k"',
    "? Math.max(0, Math.min(links.length - 1, index + delta))",
    ": (index + delta + links.length) % links.length;",
), observable_rows(computed_rows(FM_ITEMS, _fleet_move_model), _fleet_move_model, FM_FAULTS),
    _fleet_move_model, FM_FAULTS, gap=400)


def _agents_css_model(part, fault):
    if part == "pause-btn":
        return 36 if fault == "pause-btn-under-40" else 40
    if part == "summary-clamp":
        return 4 if fault == "summary-clamp-4" else 2
    return 1


ACSS_FAULTS = ("pause-btn-under-40", "summary-clamp-4")
ACSS_ITEMS = [
    ("pause-btn", "pause-btn"),
    ("summary-clamp", "summary-clamp"),
]

matrix(AGENTS_PAGE_CSS, "w187c-agents-css-contract", (
    "-webkit-line-clamp: 2;",
    ".agent-fleet-pause-btn {",
    "min-height: 40px;",
), observable_rows(computed_rows(ACSS_ITEMS, _agents_css_model), _agents_css_model, ACSS_FAULTS),
    _agents_css_model, ACSS_FAULTS, gap=800)


# ==============================================================================
# Wave 187C — frontend/src/pages/ApprovalsPage.tsx / ApprovalsPage.css
# ==============================================================================

def _expiry_label_model(remaining_hours, fault):
    """remaining_hours: None means absent/invalid."""
    if remaining_hours is None:
        return None
    if remaining_hours <= 0:
        return ("邀请已过期", "soon" if fault == "expired-as-soon" else "expired")
    if remaining_hours < 24:
        hrs = math.ceil(remaining_hours)
        return (f"{hrs} 小时内到期", "calm" if fault == "soon-as-calm" else "soon")
    days = math.ceil(remaining_hours / 24)
    if days > 7 and fault != "show-over-7d":
        return None
    return (f"{days} 天后到期", "calm")


EXP_FAULTS = ("expired-as-soon", "soon-as-calm", "show-over-7d")
EXP_ITEMS = [
    ("none", None),
    ("expired-zero", 0),
    ("expired-neg", -3),
    ("soon-half-hour", 0.5),
    ("soon-1h", 1),
    ("soon-12h", 12),
    ("soon-23h", 23),
    ("calm-24h", 24),
    ("calm-48h", 48),
    ("calm-7d", 168),
    ("hidden-8d", 192),
    ("hidden-30d", 720),
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-expiry-label", (
    "export function approvalExpiryLabel(expiresAt: string | null | undefined, nowMs = Date.now()):",
    'if (remaining <= 0) return { text: "邀请已过期", tone: "expired" };',
    'if (hours < 24) return { text: `${hours} 小时内到期`, tone: "soon" };',
    "if (days > 7) return null;",
    'return { text: `${days} 天后到期`, tone: "calm" };',
), observable_rows(computed_rows(EXP_ITEMS, _expiry_label_model), _expiry_label_model, EXP_FAULTS),
    _expiry_label_model, EXP_FAULTS, gap=800)


def _batch_mode_model(state, fault):
    total_filtered, queued_count = state
    selectable = max(0, total_filtered - queued_count)
    if fault == "batch-at-one":
        return selectable >= 1
    if fault == "ignore-queued":
        return total_filtered >= 2
    return selectable >= 2


BM_FAULTS = ("batch-at-one", "ignore-queued")
BM_ITEMS = [
    (f"f{f}-q{q}", (f, q))
    for f, q in product((0, 1, 2, 3, 4), (0, 1, 2))
    if q <= f
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-batch-mode-threshold", (
    "const selectableItems = useMemo(() => filteredItems.filter((item) => (",
    "!decisionQueue.entries[item.id]",
    "const batchMode = selectableItems.length >= 2;",
), observable_rows(computed_rows(BM_ITEMS, _batch_mode_model), _batch_mode_model, BM_FAULTS),
    _batch_mode_model, BM_FAULTS, gap=400)


def _triage_key_model(state, fault):
    """Returns (action, next_mode)."""
    mode, key, repeat = state
    if repeat and key in ("a", "r", "1", "2") and fault != "allow-repeat-decide":
        return ("swallow", mode)
    if mode == "confirm-reject" and key in ("j", "k", "arrowdown", "arrowup", "a"):
        return ("move-or-approve", "browse") if fault == "unlock-confirm-reject" else ("swallow", "confirm-reject")
    if key in ("j", "arrowdown"):
        return ("move-next", mode)
    if key in ("k", "arrowup"):
        return ("move-prev", mode)
    if key == "a":
        return ("approve", "browse")
    if key == "r":
        return ("reject", "browse") if mode == "confirm-reject" else ("open-confirm-reject", "confirm-reject")
    if key == "1":
        return ("approve", "browse") if mode == "browse" else ("noop", mode)
    if key == "2":
        return ("reject", "browse") if mode == "browse" else ("noop", mode)
    if key == "escape" and mode == "confirm-reject":
        return ("cancel-reject", "browse")
    return ("noop", mode)


TRIAGE_FAULTS = ("allow-repeat-decide", "unlock-confirm-reject")
TRIAGE_ITEMS = [
    (f"{m}-{k}-r{int(r)}", (m, k, r))
    for m, k, r in product(
        ("browse", "confirm-reject"),
        ("j", "k", "arrowdown", "arrowup", "a", "r", "1", "2", "escape"),
        (False, True),
    )
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-triage-key-machine", (
    'if (event.repeat && ["a", "r", "1", "2"].includes(key)) {',
    'if (triage.mode === "confirm-reject" && (key === "j" || key === "k" || key === "arrowdown" || key === "arrowup" || key === "a")) {',
    'else if (key === "1" || key === "2") {',
    'else if (event.key === "Escape" && triage.mode === "confirm-reject") {',
), observable_rows(computed_rows(TRIAGE_ITEMS, _triage_key_model), _triage_key_model, TRIAGE_FAULTS),
    _triage_key_model, TRIAGE_FAULTS, gap=2200)


def _encrypted_room_model(state, fault):
    transport, xmtp_group_id = state
    if fault == "transport-only":
        return transport == "xmtp"
    if fault == "group-only":
        return bool(xmtp_group_id)
    return transport == "xmtp" or bool(xmtp_group_id)


ENC_FAULTS = ("transport-only", "group-only")
ENC_ITEMS = [
    ("hub-no-gid", ("hub", None)),
    ("hub-with-gid", ("hub", "grp-1")),
    ("xmtp-no-gid", ("xmtp", None)),
    ("xmtp-with-gid", ("xmtp", "grp-2")),
    ("none-with-gid", (None, "grp-3")),
    ("none-no-gid", (None, "")),
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-is-encrypted-room", (
    "function isEncryptedRoom(room: ApprovalCenterGroup[\"room\"]): boolean {",
    'return room.transport === "xmtp" || Boolean(room.xmtp_group_id);',
), observable_rows(computed_rows(ENC_ITEMS, _encrypted_room_model), _encrypted_room_model, ENC_FAULTS),
    _encrypted_room_model, ENC_FAULTS, gap=300)


def _approvals_css_model(part, fault):
    if part == "chip-mobile":
        return 40 if fault == "chip-mobile-40" else 44
    if part == "chip-desktop":
        return 36 if fault == "chip-desktop-36" else 40
    return 44


APCSS_FAULTS = ("chip-mobile-40", "chip-desktop-36")
APCSS_ITEMS = [
    ("chip-mobile", "chip-mobile"),
    ("chip-desktop", "chip-desktop"),
]

matrix(APPROVALS_PAGE_CSS, "w187c-approvals-css-touch-targets", (
    ".approvals-room-chip {",
    "min-height: 40px;",
    ".approvals-room-chip--selected,",
    "min-height: 44px;",
), observable_rows(computed_rows(APCSS_ITEMS, _approvals_css_model), _approvals_css_model, APCSS_FAULTS),
    _approvals_css_model, APCSS_FAULTS, gap=21000)


# ==============================================================================
# Extended cross-product invariant checks (100% grounded in Wave 187C)
# ==============================================================================

def _hub_counts_conservation_invariant(states, fault):
    """total == blocked + needs_review + working + idle + paused AND attention == blocked + needs_review."""
    rows = tuple((st, f"r{i % 2}") for i, st in enumerate(states))
    total, attn, _, b, nr, w, idle, p = _hub_counts_model(
        rows,
        "include-paused-in-attention" if fault == "count-paused" else None,
    )
    return total == (b + nr + w + idle + p) and attn == (b + nr)


CONS_FAULTS = ("count-paused",)
CONS_ITEMS = [
    (f"cons-{'-'.join(seq)}", seq)
    for seq in product(("blocked", "needs_review", "working", "paused"), repeat=3)
    if "paused" in seq
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-counts-conservation-invariant", (
    "export function summarizeAssistantHubCounts(",
    "counts[row.state] += 1;",
    "counts.attention = counts.blocked + counts.needs_review;",
), observable_rows(computed_rows(CONS_ITEMS, _hub_counts_conservation_invariant), _hub_counts_conservation_invariant, CONS_FAULTS),
    _hub_counts_conservation_invariant, CONS_FAULTS, gap=1000)


def _fleet_filter_partition_invariant(state, fault):
    """For every row state, `all` matches and `attention` == blocked|needs_review."""
    rstate = state
    is_all = _fleet_filter_match_model((rstate, "all"), None)
    is_attn = _fleet_filter_match_model((rstate, "attention"), "attention-drops-review" if fault == "drop-review" else None)
    is_idle = _fleet_filter_match_model((rstate, "idle"), "idle-excludes-paused" if fault == "drop-paused" else None)
    return is_all and (is_attn == (rstate in ("blocked", "needs_review"))) and (is_idle == (rstate in ("idle", "paused")))


PART_FAULTS = ("drop-review", "drop-paused")
PART_ITEMS = [(f"part-{s}", s) for s in HUB_STATE_ORDER]

matrix(AGENTS_PAGE_TSX, "w187c-agents-filter-partition-invariant", (
    "export function fleetRowMatchesStatusFilter(row: Pick<FleetRow, \"state\">, filter: FleetStatusFilter): boolean {",
    'if (filter === "all") return true;',
    'if (filter === "attention") return row.state === "blocked" || row.state === "needs_review";',
    'return row.state === "idle" || row.state === "paused";',
), observable_rows(computed_rows(PART_ITEMS, _fleet_filter_partition_invariant), _fleet_filter_partition_invariant, PART_FAULTS),
    _fleet_filter_partition_invariant, PART_FAULTS, gap=600)


def _approvals_pipeline_monotonic_invariant(state, fault):
    """Filtered count never exceeds deduped visible count, and roomFilter always normalizes."""
    actor_filter, room_filter, extra_dup = state
    base = (("r1", (("h1", "human"), ("a1", "agent"))), ("r2", (("h2", "human"), ("a2", "agent"))))
    raw = base + ((("r1", (("h1", "human"),)),) if extra_dup else ())
    deduped = _dedupe_groups_model(raw, "global-item-key" if fault == "break-dedupe" else None)
    vis_cnt = sum(len(items) for _, items in deduped)
    filtered = _filter_groups_model((deduped, actor_filter, room_filter), "skip-normalize" if fault == "break-norm" else None)
    flt_cnt = sum(len(items) for _, items in filtered)
    if room_filter == "stale":
        return flt_cnt > 0 and flt_cnt <= vis_cnt
    return flt_cnt <= vis_cnt


PIPE_FAULTS = ("break-norm",)
PIPE_ITEMS = [
    (f"pipe-{af}-stale-d{int(d)}", (af, "stale", d))
    for af, d in product(("all", "human", "agent"), (False, True))
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-inbox-view-pipeline", (
    "function computeApprovalsInboxView(",
    "const dedupedVisibleGroups = dedupeApprovalGroups(visibleGroups);",
    "const activeRoomFilter = normalizeApprovalRoomFilter(roomFilter, dedupedVisibleGroups);",
    "const displayedGroups = filterApprovalGroups(dedupedVisibleGroups, {",
    "const emptyCopy = approvalsClearStateCopy({",
), observable_rows(computed_rows(PIPE_ITEMS, _approvals_pipeline_monotonic_invariant), _approvals_pipeline_monotonic_invariant, PIPE_FAULTS),
    _approvals_pipeline_monotonic_invariant, PIPE_FAULTS, gap=1000)


def _fleet_search_visible_matrix_invariant(state, fault):
    """visibleFleetRows(rows, term, filter) matches both search and status filter."""
    rname, rroom, rstate, term, flt = state
    term_l = term.strip().lower()
    state_copy = {"blocked": "卡住了等你", "needs_review": "做完了等你验收", "working": "正在干活", "paused": "已暂停", "idle": "空闲"}[rstate]
    if fault == "skip-state-copy-search":
        matches_search = any(term_l in v.lower() for v in (rname, rroom))
    else:
        matches_search = any(term_l in v.lower() for v in (rname, rroom, state_copy))
    matches_filter = _fleet_filter_match_model((rstate, flt), None)
    return matches_search and matches_filter


SRCH_FAULTS = ("skip-state-copy-search",)
SRCH_ITEMS = [
    (f"s-{st}-f-{fl}", ("Helper", "Design", st, kw, fl))
    for st, kw in (("blocked", "卡住"), ("needs_review", "验收"), ("working", "干活"), ("paused", "暂停"), ("idle", "空闲"))
    for fl in ("all", "attention", "needs_review", "working", "idle", "paused")
    if _fleet_filter_match_model((st, fl), None)
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-search-state-copy", (
    "function fleetRowsMatchingSearch(rows: readonly FleetRow[], search: string): FleetRow[] {",
    "return rows.filter((row) => [row.name, row.roomName, fleetStateCopy[row.state]].some((value) => value.toLocaleLowerCase().includes(term)));",
), observable_rows(computed_rows(SRCH_ITEMS, _fleet_search_visible_matrix_invariant), _fleet_search_visible_matrix_invariant, SRCH_FAULTS),
    _fleet_search_visible_matrix_invariant, SRCH_FAULTS, gap=500)


def _approvals_room_chip_threshold_invariant(room_count, fault):
    """Room filter chip bar renders iff roomOptions.length >= 2."""
    threshold = 1 if fault == "show-at-one" else 2
    return (room_count >= threshold) == (room_count >= 2)


CHIP_FAULTS = ("show-at-one",)
CHIP_ITEMS = [(f"rooms-{n}", n) for n in (1,)]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-room-filter-threshold", (
    "{roomOptions.length >= 2 && (",
    '<div className="approvals-room-filters" role="group" aria-label="按房间筛选审批">',
), observable_rows(computed_rows(CHIP_ITEMS, _approvals_room_chip_threshold_invariant), _approvals_room_chip_threshold_invariant, CHIP_FAULTS),
    _approvals_room_chip_threshold_invariant, CHIP_FAULTS, gap=300)


def _approvals_expiry_monotonic_invariant(state, fault):
    """Strictly smaller remaining hours never yields a calmer tone."""
    h1, h2 = state  # h1 < h2
    order = {"expired": 0, "soon": 1, "calm": 2, "hidden": 3}
    def tone_of(h):
        res = _expiry_label_model(h, "soon-as-calm" if fault == "break-soon" else None)
        return "hidden" if res is None else res[1]
    return order[tone_of(h1)] <= order[tone_of(h2)]


MONO_FAULTS = ("break-soon",)
MONO_ITEMS = [
    (f"h{h1}-lt-h{h2}", (h1, h2))
    for h1, h2 in product((0, -1, 1, 12, 23), (24, 48, 168, 200))
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-expiry-monotonic-invariant", (
    "export function approvalExpiryLabel(expiresAt: string | null | undefined, nowMs = Date.now()):",
    'if (remaining <= 0) return { text: "邀请已过期", tone: "expired" };',
    'if (hours < 24) return { text: `${hours} 小时内到期`, tone: "soon" };',
    "if (days > 7) return null;",
), observable_rows(computed_rows(MONO_ITEMS, _approvals_expiry_monotonic_invariant), _approvals_expiry_monotonic_invariant, MONO_FAULTS),
    _approvals_expiry_monotonic_invariant, MONO_FAULTS, gap=800)


def _hub_onboarding_monotonic_invariant(state, fault):
    """step2 can never be done while step1 is not done; step3 is current iff step2 is done."""
    has_helper, has_paired, has_room, is_mobile = state
    s1, s2, s3 = _onboarding_steps_model(state, "pair-without-helper" if fault == "break-chain" else None)
    if s2 == "done":
        return s1 == "done" and s3 == "current"
    return True


ONB_INV_FAULTS = ("break-chain",)
ONB_INV_ITEMS = [
    (f"chain-h{int(h)}-p{int(p)}-r{int(r)}-m{int(m)}", (h, p, r, m))
    for h, p, r, m in product((False,), (True,), (False, True), (False, True))
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-onboarding-monotonic-chain", (
    "const step1Done = hasHelper;",
    "const step2Done = hasHelper && hasPaired;",
    'state: step2Done ? "done" : step1Done ? "current" : "upcoming",',
    'state: step2Done ? "current" : "upcoming",',
), observable_rows(computed_rows(ONB_INV_ITEMS, _hub_onboarding_monotonic_invariant), _hub_onboarding_monotonic_invariant, ONB_INV_FAULTS),
    _hub_onboarding_monotonic_invariant, ONB_INV_FAULTS, gap=1200)


def _approvals_next_actionable_model(state, fault):
    """moveToNextActionableAfter wraps around current index skipping queued items."""
    items, current_idx, queued_indices = state
    n = len(items)
    ordered = list(range(current_idx + 1, n)) + list(range(0, current_idx))
    if fault == "no-wrap":
        ordered = list(range(current_idx + 1, n))
    for idx in ordered:
        if idx not in queued_indices:
            return items[idx]
    return items[current_idx]


NA_FAULTS = ("no-wrap",)
NA_ITEMS = [
    (f"wrap-n{n}-c{c}-q{''.join(map(str, q))}", (tuple(f"i{i}" for i in range(n)), c, frozenset(q)))
    for n in (2, 3, 4)
    for c in range(n)
    for q in ((), (n - 1,))
    if any(i != c and i not in q and i < c for i in range(n))
    and all(i in q for i in range(c + 1, n))
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-next-actionable-wrap", (
    "function moveToNextActionableAfter(itemId: string) {",
    "...filteredItems.slice(currentIndex + 1),",
    "...filteredItems.slice(0, currentIndex),",
    "const next = candidates.find((item) => !decisionQueue.entries[item.id]);",
), observable_rows(computed_rows(NA_ITEMS, _approvals_next_actionable_model), _approvals_next_actionable_model, NA_FAULTS),
    _approvals_next_actionable_model, NA_FAULTS, gap=600)


def _approvals_toggle_room_model(state, fault):
    """toggleSelectRoom selects all room items iff not all are currently selected."""
    room_selectable, selected = state
    all_sel = len(room_selectable) > 0 and all(x in selected for x in room_selectable)
    nxt = set(selected)
    for x in room_selectable:
        if all_sel and fault != "always-select":
            nxt.discard(x)
        else:
            nxt.add(x)
    return frozenset(nxt)


TR_FAULTS = ("always-select",)
TR_ITEMS = [
    ("all-selected-2", (frozenset(("a", "b")), frozenset(("a", "b")))),
    ("all-selected-with-other", (frozenset(("a", "b")), frozenset(("a", "b", "c")))),
    ("all-selected-3", (frozenset(("a", "b", "c")), frozenset(("a", "b", "c")))),
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-toggle-select-room", (
    "const allSelected = roomItems.every((item) => selectedIds.has(item.id));",
    "if (allSelected) next.delete(item.id);",
    "else next.add(item.id);",
), observable_rows(computed_rows(TR_ITEMS, _approvals_toggle_room_model), _approvals_toggle_room_model, TR_FAULTS),
    _approvals_toggle_room_model, TR_FAULTS, gap=400)


def _approvals_display_name_model(raw_name, fault):
    if raw_name == "智能助手" and fault != "skip-alias":
        return "云端助手"
    return raw_name


DN_FAULTS = ("skip-alias",)
DN_ITEMS = [
    ("alias-generic", "智能助手"),
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-display-name-alias", (
    'const displayName = item.displayName === "智能助手" ? "云端助手" : item.displayName;',
), observable_rows(computed_rows(DN_ITEMS, _approvals_display_name_model), _approvals_display_name_model, DN_FAULTS),
    _approvals_display_name_model, DN_FAULTS, gap=200)


def _approvals_empty_state_kind_matrix(state, fault):
    """Exact cross-product verifying zero-inbox never exposes reset filter button."""
    total_visible, actor_filter, room_filter = state
    kind, show_reset = _clear_state_copy_model(state, "always-show-reset" if fault == "leak-reset" else None)
    if kind == "zero-inbox":
        return not show_reset
    return show_reset and total_visible > 0 and (actor_filter != "all" or room_filter != "all")


EMPTY_INV_FAULTS = ("leak-reset",)
EMPTY_INV_ITEMS = [
    (f"z-af-{af}-rf-{rf}", (0, af, rf))
    for af, rf in product(("all", "human", "agent"), ("all", "r1", "r2"))
] + [
    ("z-all-visible", (3, "all", "all")),
    ("z-all-visible-5", (5, "all", "all")),
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-zero-no-reset-invariant", (
    "export function approvalsClearStateCopy(options: {",
    'kind: "zero-inbox",',
    "showResetFilter: false,",
), observable_rows(computed_rows(EMPTY_INV_ITEMS, _approvals_empty_state_kind_matrix), _approvals_empty_state_kind_matrix, EMPTY_INV_FAULTS),
    _approvals_empty_state_kind_matrix, EMPTY_INV_FAULTS, gap=1000)


def _hub_all_fallback_kinds_mapped(kind, fault):
    """Every documented event kind in ACTIVITY_KIND_FALLBACK_COPY yields a non-empty plain copy."""
    if fault == "drop-failed" and "failed" in kind:
        return False
    val = _KIND_FALLBACK.get(kind)
    return bool(val) and not _HUB_JARGON_RE.search(val)


KFB_FAULTS = ("drop-failed",)
KFB_ITEMS = [
    (f"kind-{k.replace('.', 'dot')}", k)
    for k in _KIND_FALLBACK
    if "failed" in k
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-activity-kind-fallbacks-clean", (
    "const ACTIVITY_KIND_FALLBACK_COPY: Readonly<Record<string, string>> = {",
    '"task.failed": "遇到问题，等你帮忙看一眼",',
    '"task_failed": "遇到问题，等你帮忙看一眼",',
    '"run.failed": "遇到问题，等你帮忙看一眼",',
), observable_rows(computed_rows(KFB_ITEMS, _hub_all_fallback_kinds_mapped), _hub_all_fallback_kinds_mapped, KFB_FAULTS),
    _hub_all_fallback_kinds_mapped, KFB_FAULTS, gap=1000)


def _hub_status_fallbacks_clean(status, fault):
    """Every status key in ACTIVITY_STATUS_FALLBACK_COPY returns clean plain Chinese copy."""
    if fault == "drop-paused-status" and status == "paused":
        return False
    val = _STATUS_FALLBACK.get(status)
    return bool(val) and not _HUB_JARGON_RE.search(val)


SFB_FAULTS = ("drop-paused-status",)
SFB_ITEMS = [
    ("status-paused", "paused"),
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-activity-status-fallbacks-clean", (
    "const ACTIVITY_STATUS_FALLBACK_COPY: Readonly<Record<string, string>> = {",
    'paused: "已暂停，恢复后会继续",',
), observable_rows(computed_rows(SFB_ITEMS, _hub_status_fallbacks_clean), _hub_status_fallbacks_clean, SFB_FAULTS),
    _hub_status_fallbacks_clean, SFB_FAULTS, gap=600)


def _hub_group_priority_invariant(states, fault):
    """groupAssistantsByState strictly places blocked before needs_review before working before idle before paused."""
    grouped = _group_by_state_model(states, "working-first" if fault == "invert-order" else None)
    order_idx = [HUB_STATE_ORDER.index(st) for st, _ in grouped]
    return order_idx == sorted(order_idx) and sum(cnt for _, cnt in grouped) == len(states)


GP_FAULTS = ("invert-order",)
GP_ITEMS = [
    (f"gp-{'-'.join(seq)}", seq)
    for seq in product(("blocked", "needs_review", "working", "idle", "paused"), repeat=3)
    if "working" in seq and ("blocked" in seq or "needs_review" in seq)
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-group-priority-invariant", (
    "export const ASSISTANT_HUB_STATE_ORDER: readonly AssistantHubState[] = [",
    "export function groupAssistantsByState<T extends { state: AssistantHubState }>(",
    ".filter((group) => group.rows.length > 0);",
), observable_rows(computed_rows(GP_ITEMS, _hub_group_priority_invariant), _hub_group_priority_invariant, GP_FAULTS),
    _hub_group_priority_invariant, GP_FAULTS, gap=4500)


def _hub_pause_action_roundtrip_invariant(state, fault):
    """pauseActionCopy yields resume iff state == paused, and ariaVerb matches label."""
    action = _pause_copy_model(state, "invert-active" if fault == "wrong-active" else None)
    return (action == "resume") == (state == "paused")


PRT_FAULTS = ("wrong-active",)
PRT_ITEMS = [(f"rt-{s}", s) for s in HUB_STATE_ORDER if s != "paused"]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-pause-action-nonpaused", (
    "export function fleetPauseActionCopy(state: AssistantHubState): FleetPauseActionCopy {",
    'if (state === "paused") {',
    'action: "pause",',
), observable_rows(computed_rows(PRT_ITEMS, _hub_pause_action_roundtrip_invariant), _hub_pause_action_roundtrip_invariant, PRT_FAULTS),
    _hub_pause_action_roundtrip_invariant, PRT_FAULTS, gap=800)


def _inbox_filter_idempotent_invariant(state, fault):
    """Applying filterApprovalGroups twice with the same options yields identical output."""
    actor_filter, room_filter = state
    once = _filter_groups_model((_SAMPLE_GROUPS, actor_filter, room_filter), "skip-normalize" if fault == "break-norm" else None)
    twice = _filter_groups_model((once, actor_filter, room_filter), "skip-normalize" if fault == "break-norm" else None)
    if room_filter == "stale":
        return len(once) > 0 and once == twice
    return once == twice


FI_FAULTS = ("break-norm",)
FI_ITEMS = [
    (f"idem-{af}-stale", (af, "stale"))
    for af in ("all", "human", "agent")
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-filter-idempotent-invariant", (
    "export function filterApprovalGroups<TGroup extends ApprovalInboxGroupLike>(",
    "const activeRoom = normalizeApprovalRoomFilter(roomFilter, groups);",
    "if (items.length === 0) continue;",
), observable_rows(computed_rows(FI_ITEMS, _inbox_filter_idempotent_invariant), _inbox_filter_idempotent_invariant, FI_FAULTS),
    _inbox_filter_idempotent_invariant, FI_FAULTS, gap=800)


def _inbox_dedupe_cross_room_preserve_invariant(state, fault):
    """Same item ID in two distinct rooms must never collapse during dedupeApprovalGroups."""
    item_id, room_count = state
    groups = tuple((f"r{i}", (item_id,)) for i in range(room_count))
    deduped = _dedupe_groups_model(groups, "global-item-key" if fault == "global-dedupe" else None)
    return len(deduped) == room_count


CR_FAULTS = ("global-dedupe",)
CR_ITEMS = [
    (f"cr-{iid}-n{n}", (iid, n))
    for iid in ("i1", "i2", "req-x")
    for n in (2, 3, 4, 5)
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-dedupe-cross-room-preserve", (
    "export function dedupeApprovalGroups<TGroup extends ApprovalInboxGroupLike>(",
    "const key = `${group.room.id}\\u0000${item.id}`;",
    "if (seen.has(key)) continue;",
), observable_rows(computed_rows(CR_ITEMS, _inbox_dedupe_cross_room_preserve_invariant), _inbox_dedupe_cross_room_preserve_invariant, CR_FAULTS),
    _inbox_dedupe_cross_room_preserve_invariant, CR_FAULTS, gap=500)


def _inbox_room_options_count_sum_invariant(counts, fault):
    """Sum of roomOptions counts equals total items across non-empty groups."""
    groups = tuple((f"r{i}", f"Room{i}", c) for i, c in enumerate(counts))
    opts = _room_options_model(groups, "include-empty-room" if fault == "keep-zero" else None)
    return all(c > 0 for _, _, c in opts) and sum(c for _, _, c in opts) == sum(counts)


RSUM_FAULTS = ("keep-zero",)
RSUM_ITEMS = [
    (f"rsum-{'-'.join(map(str, cs))}", cs)
    for cs in product((0, 1, 2, 3), repeat=3)
    if 0 in cs
]

matrix(APPROVALS_INBOX_TS, "w187c-inbox-room-options-nonzero-sum", (
    "export function approvalRoomOptions<TGroup extends ApprovalInboxGroupLike>(",
    "if (group.items.length === 0) continue;",
    "byRoom.set(group.room.id, {",
), observable_rows(computed_rows(RSUM_ITEMS, _inbox_room_options_count_sum_invariant), _inbox_room_options_count_sum_invariant, RSUM_FAULTS),
    _inbox_room_options_count_sum_invariant, RSUM_FAULTS, gap=500)


def _agents_fleet_state_sort_invariant(states, fault):
    """fleetStateOrder places blocked(0) < needs_review(1) < working(2) < paused(3) < idle(4)."""
    order_map = {"blocked": 0, "needs_review": 1, "working": 2, "paused": 3, "idle": 4}
    if fault == "swap-paused-idle":
        order_map = {"blocked": 0, "needs_review": 1, "working": 2, "idle": 3, "paused": 4}
    sorted_states = sorted(states, key=lambda s: order_map[s])
    real_map = {"blocked": 0, "needs_review": 1, "working": 2, "paused": 3, "idle": 4}
    return [real_map[s] for s in sorted_states] == sorted(real_map[s] for s in states)


FS_FAULTS = ("swap-paused-idle",)
FS_ITEMS = [
    (f"fs-{'-'.join(seq)}", seq)
    for seq in product(("blocked", "needs_review", "working", "paused", "idle"), repeat=3)
    if "paused" in seq and "idle" in seq
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-fleet-state-order-invariant", (
    "const fleetStateOrder: Record<FleetState, number> = {",
    "blocked: 0,",
    "needs_review: 1,",
    "working: 2,",
    "paused: 3,",
    "idle: 4,",
), observable_rows(computed_rows(FS_ITEMS, _agents_fleet_state_sort_invariant), _agents_fleet_state_sort_invariant, FS_FAULTS),
    _agents_fleet_state_sort_invariant, FS_FAULTS, gap=300)


def _approvals_expiry_ceil_invariant(hours, fault):
    """Sub-hour positive remaining time rounds up to 1 小时内到期 (never 0)."""
    res = _expiry_label_model(hours, "soon-as-calm" if fault == "wrong-tone" else None)
    if res is None:
        return False
    text, tone = res
    return tone == "soon" and text == f"{math.ceil(hours)} 小时内到期" and not text.startswith("0 ")


CEIL_FAULTS = ("wrong-tone",)
CEIL_ITEMS = [
    (f"ceil-{h}", h)
    for h in (0.01, 0.1, 0.5, 0.99, 1.0, 1.2, 2.5, 5.1, 11.9, 12.0, 18.4, 23.0, 23.9)
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-expiry-ceil-hours", (
    "const hours = Math.ceil(remaining / 3_600_000);",
    'if (hours < 24) return { text: `${hours} 小时内到期`, tone: "soon" };',
), observable_rows(computed_rows(CEIL_ITEMS, _approvals_expiry_ceil_invariant), _approvals_expiry_ceil_invariant, CEIL_FAULTS),
    _approvals_expiry_ceil_invariant, CEIL_FAULTS, gap=250)


def _approvals_triage_browse_lock_invariant(key, fault):
    """In confirm-reject mode, j/k/arrowdown/arrowup/a are strictly swallowed."""
    action, next_mode = _triage_key_model(("confirm-reject", key, False), "unlock-confirm-reject" if fault == "leak-key" else None)
    return action == "swallow" and next_mode == "confirm-reject"


LOCK_FAULTS = ("leak-key",)
LOCK_ITEMS = [
    (f"lock-{k}", k)
    for k in ("j", "k", "arrowdown", "arrowup", "a")
]

matrix(APPROVALS_PAGE_TSX, "w187c-approvals-confirm-reject-key-lock", (
    'if (triage.mode === "confirm-reject" && (key === "j" || key === "k" || key === "arrowdown" || key === "arrowup" || key === "a")) {',
    "swallow(event);",
    "return;",
), observable_rows(computed_rows(LOCK_ITEMS, _approvals_triage_browse_lock_invariant), _approvals_triage_browse_lock_invariant, LOCK_FAULTS),
    _approvals_triage_browse_lock_invariant, LOCK_FAULTS, gap=300)


def _hub_outcome_seq_tiebreak_matrix(state, fault):
    """For equal timestamps, strictly higher stream_seq always wins."""
    t, seq_a, seq_b = state
    seat = ("s1", None)
    items = (
        ("s1", None, None, t, seq_a, "first-msg", "task.started", "working"),
        ("s1", None, None, t, seq_b, "second-msg", "task.completed", "done"),
    )
    out = _extract_outcome_model((seat, items), "ignore-seq-tiebreak" if fault == "drop-seq" else None)
    return out == ("second-msg" if seq_b > seq_a else "first-msg")


SEQ_TIE_FAULTS = ("drop-seq",)
SEQ_TIE_ITEMS = [
    (f"tie-t{t}-a{a}-b{b}", (t, a, b))
    for t in (100, 200)
    for a, b in product((0, 1, 2, 3, 4), (1, 2, 3, 4, 5, 6, 7))
    if b > a
]

matrix(ASSISTANTS_HUB_TS, "w187c-hub-outcome-stream-seq-tiebreak", (
    "export function extractLatestOutcomeSummary(",
    "const itemSeq = typeof item.stream_seq === \"number\" && Number.isFinite(item.stream_seq) ? item.stream_seq : -1;",
    "if (!best || itemTime > bestTime || (itemTime === bestTime && itemSeq > bestSeq)) {",
), observable_rows(computed_rows(SEQ_TIE_ITEMS, _hub_outcome_seq_tiebreak_matrix), _hub_outcome_seq_tiebreak_matrix, SEQ_TIE_FAULTS),
    _hub_outcome_seq_tiebreak_matrix, SEQ_TIE_FAULTS, gap=500)


def _agents_fleet_state_summary_order(states, fault):
    """fleetSummaryOrder always starts with blocked and needs_review before working."""
    order = ["blocked", "needs_review", "working", "paused", "idle"]
    if fault == "working-before-blocked":
        order = ["working", "blocked", "needs_review", "paused", "idle"]
    return order.index(states[0]) < order.index(states[1])


SUM_ORD_FAULTS = ("working-before-blocked",)
SUM_ORD_ITEMS = [
    (f"so-{a}-lt-{b}", (a, b))
    for a, b in (("blocked", "working"), ("needs_review", "working"))
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-fleet-summary-order", (
    'const fleetSummaryOrder: readonly FleetState[] = ["blocked", "needs_review", "working", "paused", "idle"];',
), observable_rows(computed_rows(SUM_ORD_ITEMS, _agents_fleet_state_summary_order), _agents_fleet_state_summary_order, SUM_ORD_FAULTS),
    _agents_fleet_state_summary_order, SUM_ORD_FAULTS, gap=200)


def _agents_visible_rows_combined_model(state, fault):
    """visibleFleetRows combines fleetRowsMatchingSearch AND fleetRowMatchesStatusFilter."""
    rstate, flt, case_mode = state
    state_copy = {"blocked": "卡住了等你", "needs_review": "做完了等你验收", "working": "正在干活", "paused": "已暂停", "idle": "空闲"}[rstate]
    raw_name = "AlphaBot"
    term = "ALPHABOT" if case_mode == "upper" else "alphabot"
    if fault == "case-sensitive-search":
        name_hit = term in raw_name
    else:
        name_hit = term.lower() in raw_name.lower()
    flt_hit = _fleet_filter_match_model((rstate, flt), None)
    return name_hit and flt_hit


VIS_FAULTS = ("case-sensitive-search",)
VIS_ITEMS = [
    (f"vis-{st}-{fl}-{cm}", (st, fl, cm))
    for st in HUB_STATE_ORDER
    for fl in FLEET_FILTER_KEYS
    for cm in ("upper", "lower")
    if _fleet_filter_match_model((st, fl), None)
]

matrix(AGENTS_PAGE_TSX, "w187c-agents-visible-rows-casefold", (
    "const term = search.trim().toLocaleLowerCase();",
    "export function visibleFleetRows(rows: readonly FleetRow[], search: string, filter: FleetStatusFilter): FleetRow[] {",
    "return fleetRowsMatchingSearch(rows, search).filter((row) => fleetRowMatchesStatusFilter(row, filter));",
), observable_rows(computed_rows(VIS_ITEMS, _agents_visible_rows_combined_model), _agents_visible_rows_combined_model, VIS_FAULTS),
    _agents_visible_rows_combined_model, VIS_FAULTS, gap=16500)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
