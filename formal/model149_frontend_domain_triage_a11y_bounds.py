"""Bounded Wave 212A frontend pure-domain triage, trust & a11y invariants (model149).

Anchors only the 20 zero-overlap already-merged frontend/src/lib/domain/** files:
- homeStatus.ts, homeTriage.ts, homeWorkspace.ts, inviteFlow.ts, mentions.ts,
  messageReadingFlow.ts, messageStreamPresence.ts, onboardingFlow.ts,
  pendingRequests.ts, privacySettings.ts, quickCommandConnect.ts, riskTier.ts,
  roomChecklist.ts, roomCreationRoutines.ts, roomHeaderTrust.ts,
  roomKeyboardAccessibility.ts, roomPermissionsMembers.ts, roomQuiet.ts,
  roomShortcuts.ts, workstreamOnboardingFlow.ts

Zero overlap with open PRs or sibling waves. All family IDs use ``m149_dom_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave212a-frontend-domain-triage-a11y-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

HOME_STATUS = "frontend/src/lib/domain/homeStatus.ts"
HOME_TRIAGE = "frontend/src/lib/domain/homeTriage.ts"
HOME_WORKSPACE = "frontend/src/lib/domain/homeWorkspace.ts"
INVITE_FLOW = "frontend/src/lib/domain/inviteFlow.ts"
MENTIONS = "frontend/src/lib/domain/mentions.ts"
MSG_READING_FLOW = "frontend/src/lib/domain/messageReadingFlow.ts"
MSG_STREAM_PRESENCE = "frontend/src/lib/domain/messageStreamPresence.ts"
ONBOARDING_FLOW = "frontend/src/lib/domain/onboardingFlow.ts"
PENDING_REQUESTS = "frontend/src/lib/domain/pendingRequests.ts"
PRIVACY_SETTINGS = "frontend/src/lib/domain/privacySettings.ts"
QUICK_CMD_CONNECT = "frontend/src/lib/domain/quickCommandConnect.ts"
RISK_TIER = "frontend/src/lib/domain/riskTier.ts"
ROOM_CHECKLIST = "frontend/src/lib/domain/roomChecklist.ts"
ROOM_CREATION_ROUTINES = "frontend/src/lib/domain/roomCreationRoutines.ts"
ROOM_HEADER_TRUST = "frontend/src/lib/domain/roomHeaderTrust.ts"
ROOM_KBD_A11Y = "frontend/src/lib/domain/roomKeyboardAccessibility.ts"
ROOM_PERMS_MEMBERS = "frontend/src/lib/domain/roomPermissionsMembers.ts"
ROOM_QUIET = "frontend/src/lib/domain/roomQuiet.ts"
ROOM_SHORTCUTS = "frontend/src/lib/domain/roomShortcuts.ts"
WORKSTREAM_ONBOARDING = "frontend/src/lib/domain/workstreamOnboardingFlow.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2400):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def bool_items(bits):
    labels = tuple(f"b{i}" for i in range(bits))
    for vals in product((False, True), repeat=bits):
        yield "-".join(f"{lbl}{int(v)}" for lbl, v in zip(labels, vals)), vals


# ==============================================================================
# 1. frontend/src/lib/domain/homeStatus.ts
# ==============================================================================

def _dom_home_status_seat_bucket(state, fault):
    live, paused, status_added, status_pending = state
    if not live and fault != "count-removed":
        return "skip"
    if paused and fault != "ignore-paused":
        return "paused"
    if status_added and fault != "skip-added":
        return "active"
    if status_pending and fault != "skip-pending":
        return "pending"
    return "other"


matrix(HOME_STATUS, "m149_dom_home_status_seat_bucket", (
    "if (!isLiveSeat(seat)) continue;",
    "assistantCount += 1;",
    "if (isPaused(seat)) {",
    "pausedAssistantCount += 1;",
    'else if (seat.group_status === "added") {',
    'else if (seat.group_status === "pending") {',
), observable_rows(
    computed_rows(bool_items(4), _dom_home_status_seat_bucket),
    _dom_home_status_seat_bucket,
    ("count-removed", "ignore-paused", "skip-added", "skip-pending"),
), _dom_home_status_seat_bucket, ("count-removed", "ignore-paused", "skip-added", "skip-pending"))


def _dom_home_status_waiting_count(state, fault):
    pending_app, paused_cnt, issue_cnt, blocked_cnt, review_cnt = state
    total = (
        (pending_app if fault != "drop-approval" else 0)
        + (paused_cnt if fault != "drop-paused" else 0)
        + (issue_cnt if fault != "drop-issue" else 0)
        + (blocked_cnt if fault != "drop-blocked" else 0)
        + (review_cnt if fault != "drop-review" else 0)
    )
    return total > 0, total


matrix(HOME_STATUS, "m149_dom_home_status_waiting_count", (
    "const workingAssistantCount = workStateSummary?.working ?? 0;",
    "const blockedAssistantCount = workStateSummary?.blocked ?? 0;",
    "const needsReviewCount = workStateSummary?.needsReview ?? 0;",
    "const waitingCount = pendingApprovals + pausedAssistantCount + issueEventCount + blockedAssistantCount + needsReviewCount;",
), observable_rows(
    computed_rows(bool_items(5), _dom_home_status_waiting_count),
    _dom_home_status_waiting_count,
    ("drop-approval", "drop-paused", "drop-issue", "drop-blocked", "drop-review"),
), _dom_home_status_waiting_count, ("drop-approval", "drop-paused", "drop-issue", "drop-blocked", "drop-review"))


def _dom_home_status_first_attn(state, fault):
    already_set, has_issues, has_paused = state
    if already_set and fault != "overwrite-attn":
        return "keep_existing"
    if has_issues and fault != "skip-issue-room":
        return "issue_room"
    if has_paused and fault != "skip-paused-room":
        return "paused_room"
    return "none"


matrix(HOME_STATUS, "m149_dom_home_status_first_attn", (
    "if (!firstAttentionRoomId && roomIssues > 0) firstAttentionRoomId = room.id;",
    "if (isPaused(seat)) {",
    "if (!firstAttentionRoomId) firstAttentionRoomId = room.id;",
), observable_rows(
    computed_rows(bool_items(3), _dom_home_status_first_attn),
    _dom_home_status_first_attn,
    ("overwrite-attn", "skip-issue-room", "skip-paused-room"),
), _dom_home_status_first_attn, ("overwrite-attn", "skip-issue-room", "skip-paused-room"))


# ==============================================================================
# 2. frontend/src/lib/domain/homeTriage.ts
# ==============================================================================

def _dom_triage_working_filter(state, fault):
    has_summary, has_room_summary, is_viewer, is_working = state
    if not has_summary and fault != "null-crash":
        return "empty"
    if not has_room_summary:
        return "skip"
    if is_viewer and fault != "include-viewer":
        return "skip"
    if not is_working and fault != "include-idle":
        return "skip"
    return "emit_working"


matrix(HOME_TRIAGE, "m149_dom_triage_working_filter", (
    "if (!summary) return [];",
    'if (!roomSummary || roomSummary.role === "viewer") continue;',
    'if (state.workState !== "working") continue;',
    "href: assistantFocusHref(room.id, state.seatId),",
), observable_rows(
    computed_rows(bool_items(4), _dom_triage_working_filter),
    _dom_triage_working_filter,
    ("null-crash", "include-viewer", "include-idle"),
), _dom_triage_working_filter, ("null-crash", "include-viewer", "include-idle"))


def _dom_triage_completion_gate(state, fault):
    is_viewer, kind_ok, has_status, status_ok, is_agent = state
    if is_viewer and fault != "allow-viewer":
        return "skip"
    if not kind_ok and fault != "allow-any-kind":
        return "skip"
    if has_status and not status_ok and fault != "ignore-bad-status":
        return "skip"
    return "emit_agent" if is_agent else "emit_member"


matrix(HOME_TRIAGE, "m149_dom_triage_completion_gate", (
    'const COMPLETION_KINDS = new Set(["action_finished", "task_completed", "verdict_sent"]);',
    'const COMPLETION_STATUSES = new Set(["ok", "completed", "approved"]);',
    'if (!roomSummary || roomSummary.role === "viewer") continue;',
    "if (!COMPLETION_KINDS.has(item.kind) || (item.status && !COMPLETION_STATUSES.has(item.status))) continue;",
), observable_rows(
    computed_rows(bool_items(5), _dom_triage_completion_gate),
    _dom_triage_completion_gate,
    ("allow-viewer", "allow-any-kind", "ignore-bad-status"),
), _dom_triage_completion_gate, ("allow-viewer", "allow-any-kind", "ignore-bad-status"))


def _dom_triage_pulse_dedupe(state, fault):
    same_room, same_time, same_text = state
    dup = (same_room and same_time and same_text) if fault != "partial-dedupe" else same_room
    if fault == "no-dedupe":
        dup = False
    return "skip_dup" if dup else "append"


matrix(HOME_TRIAGE, "m149_dom_triage_pulse_dedupe", (
    "const rows = [...buildRecentRoomActivityItems(summary, limit)];",
    "const duplicate = rows.some((row) => row.roomId === completion.roomId && row.createdAt === completion.createdAt && row.text === completion.text);",
    "if (!duplicate) rows.push(completion);",
), observable_rows(
    computed_rows(bool_items(3), _dom_triage_pulse_dedupe),
    _dom_triage_pulse_dedupe,
    ("partial-dedupe", "no-dedupe"),
), _dom_triage_pulse_dedupe, ("partial-dedupe", "no-dedupe"))


# ==============================================================================
# 3. frontend/src/lib/domain/homeWorkspace.ts
# ==============================================================================

def _dom_ws_classify_bucket(state, fault):
    has_attn, is_decide, is_review, is_working = state
    if (has_attn or is_decide or is_review) and fault != "skip-attn":
        if fault == "drop-review" and not has_attn and not is_decide and is_review:
            return "working" if is_working else "steady"
        return "attention"
    if is_working and fault != "skip-working":
        return "working"
    return "steady"


matrix(HOME_WORKSPACE, "m149_dom_ws_classify_bucket", (
    'if (hasActiveAttention || status?.kind === "decide" || status?.kind === "review") {',
    'return "attention";',
    'if (status?.kind === "working") {',
    'return "working";',
    'return "steady";',
), observable_rows(
    computed_rows(bool_items(4), _dom_ws_classify_bucket),
    _dom_ws_classify_bucket,
    ("skip-attn", "drop-review", "skip-working"),
), _dom_ws_classify_bucket, ("skip-attn", "drop-review", "skip-working"))


def _dom_ws_dedupe_attention(state, fault):
    dup_id, is_approval, dup_redemption = state
    if dup_id and fault != "keep-dup-id":
        return "drop"
    if is_approval and dup_redemption and fault != "keep-dup-redemption":
        return "drop"
    return "keep"


matrix(HOME_WORKSPACE, "m149_dom_ws_dedupe_attention", (
    "if (seenIds.has(item.id)) continue;",
    'if (item.kind === "approval") {',
    "if (seenRedemptions.has(item.redemptionId)) continue;",
    "seenRedemptions.add(item.redemptionId);",
    "seenIds.add(item.id);",
), observable_rows(
    computed_rows(bool_items(3), _dom_ws_dedupe_attention),
    _dom_ws_dedupe_attention,
    ("keep-dup-id", "keep-dup-redemption"),
), _dom_ws_dedupe_attention, ("keep-dup-id", "keep-dup-redemption"))


def _dom_ws_matches_filter(state, fault):
    flt, has_attn, is_decide, is_working, is_review, is_mine, is_unread, is_mention = state
    if flt == "all":
        return True if fault != "bad-all" else False
    if flt == "pending":
        return (has_attn or is_decide) if fault != "bad-pending" else is_decide
    if flt == "working":
        return is_working if fault != "bad-working" else False
    if flt == "review":
        return is_review if fault != "bad-review" else False
    if flt == "mine":
        return is_mine if fault != "bad-mine" else True
    if flt == "new":
        return (is_unread or has_attn) if fault != "bad-new" else is_unread
    return is_mention if fault != "bad-mentions" else False


matrix(HOME_WORKSPACE, "m149_dom_ws_matches_filter", (
    'case "all":',
    'case "pending":',
    'return hasAttention || status?.kind === "decide";',
    'case "working":',
    'case "review":',
    'case "mine":',
    'case "new":',
    'return unreadRoomIds.has(room.id) || hasAttention;',
    'case "mentions":',
), observable_rows(
    computed_rows(
        (
            (f"{flt}-a{int(a)}-d{int(d)}-w{int(w)}-r{int(r)}-m{int(m)}-u{int(u)}-t{int(t)}",
             (flt, a, d, w, r, m, u, t))
            for flt in ("all", "pending", "working", "review", "mine", "new", "mentions")
            for a, d, w, r, m, u, t in (
                (False, False, False, False, False, False, False),
                (True, False, False, False, False, False, False),
                (False, True, False, False, False, False, False),
                (False, False, True, False, False, False, False),
                (False, False, False, True, False, False, False),
                (False, False, False, False, True, False, False),
                (False, False, False, False, False, True, False),
                (False, False, False, False, False, False, True),
            )
        ),
        _dom_ws_matches_filter,
    ),
    _dom_ws_matches_filter,
    ("bad-all", "bad-pending", "bad-working", "bad-review", "bad-mine", "bad-new", "bad-mentions"),
), _dom_ws_matches_filter, ("bad-all", "bad-pending", "bad-working", "bad-review", "bad-mine", "bad-new", "bad-mentions"))


def _dom_ws_summary_headline(state, fault):
    has_attn, has_working, has_rooms = state
    if has_attn and fault != "skip-attn-head":
        return "attn_count"
    if has_working and fault != "skip-working-head":
        return "working_rooms"
    if not has_rooms and fault != "skip-empty-head":
        return "no_rooms"
    return "all_clear"


matrix(HOME_WORKSPACE, "m149_dom_ws_summary_headline", (
    "if (totalAttention > 0) {",
    "} else if (workingRooms > 0) {",
    "} else if (rooms.length === 0) {",
    'headline = "目前没有等你处理的事。";',
), observable_rows(
    computed_rows(bool_items(3), _dom_ws_summary_headline),
    _dom_ws_summary_headline,
    ("skip-attn-head", "skip-working-head", "skip-empty-head"),
), _dom_ws_summary_headline, ("skip-attn-head", "skip-working-head", "skip-empty-head"))


def _dom_ws_grouped_and_badge(state, fault):
    is_all, has_search, multi_buckets, is_idle, count_gt_1 = state
    grouped = is_all and (not has_search) and multi_buckets
    if fault == "group-while-search" and has_search:
        grouped = is_all and multi_buckets
    badge = "with_count" if (count_gt_1 and not is_idle) else "plain"
    if fault == "count-on-idle" and is_idle and count_gt_1:
        badge = "with_count"
    return f"{int(grouped)}:{badge}"


matrix(HOME_WORKSPACE, "m149_dom_ws_grouped_and_badge", (
    'if (status.count > 1 && status.kind !== "idle") {',
    "return `${base} ${formatCompactCount(status.count)}`;",
    'showGroupedRooms: filter === "all" && !trimmedSearch && populatedBuckets.length > 1,',
), observable_rows(
    computed_rows(bool_items(5), _dom_ws_grouped_and_badge),
    _dom_ws_grouped_and_badge,
    ("group-while-search", "count-on-idle"),
), _dom_ws_grouped_and_badge, ("group-while-search", "count-on-idle"), gap=4000)


# ==============================================================================
# 4. frontend/src/lib/domain/inviteFlow.ts
# ==============================================================================

_INVITE_STATES = ("idle", "accepting", "accepted", "acceptFailed", "redeeming", "pendingApproval", "redeemed", "redeemFailed_r", "redeemFailed_nr")
_INVITE_EVENTS = ("accept", "accepted", "acceptFailed", "redeem", "pendingApproval", "redeemed", "redeemFailed")


def _dom_invite_flow_step(state, fault):
    kind, event, token_match = state
    if event == "accept":
        return "accepting" if fault != "ignore-accept" else kind
    if kind == "idle" or (not token_match and fault != "ignore-token"):
        return kind
    if event == "accepted":
        return "accepted" if (kind == "accepting" or fault == "loose-accepted") else kind
    if event == "acceptFailed":
        return "acceptFailed" if (kind == "accepting" or fault == "loose-accept-fail") else kind
    if event == "redeem":
        can = kind in ("accepted", "acceptFailed", "redeemFailed_r")
        if fault == "retry-non-retryable" and kind == "redeemFailed_nr":
            can = True
        return "redeeming" if can else kind
    if event == "pendingApproval":
        return "pendingApproval" if (kind == "redeeming" or fault == "loose-pending") else kind
    if event == "redeemed":
        return "redeemed" if (kind == "redeeming" or fault == "loose-redeemed") else kind
    return "redeemFailed" if (kind == "redeeming" or fault == "loose-redeem-fail") else kind


matrix(INVITE_FLOW, "m149_dom_invite_flow_reducer", (
    'if (event.type === "accept") return { kind: "accepting", token: event.token };',
    'if (state.kind === "idle" || state.token !== event.token) return state;',
    'case "accepted":',
    'case "acceptFailed":',
    'case "redeem":',
    'return state.kind === "accepted" || state.kind === "acceptFailed" || (state.kind === "redeemFailed" && state.retryable)',
    'case "pendingApproval":',
    'case "redeemed":',
    'case "redeemFailed":',
), observable_rows(
    computed_rows(
        (
            (f"{k}-{e}-t{int(t)}", (k, e, t))
            for k in _INVITE_STATES
            for e in _INVITE_EVENTS
            for t in (False, True)
            if t or e in ("accept", "redeem", "redeemed")
        ),
        _dom_invite_flow_step,
    ),
    _dom_invite_flow_step,
    ("ignore-accept", "ignore-token", "loose-accepted", "loose-accept-fail", "retry-non-retryable", "loose-pending", "loose-redeemed", "loose-redeem-fail"),
), _dom_invite_flow_step, ("ignore-accept", "ignore-token", "loose-accepted", "loose-accept-fail", "retry-non-retryable", "loose-pending", "loose-redeemed", "loose-redeem-fail"))


# ==============================================================================
# 5. frontend/src/lib/domain/mentions.ts
# ==============================================================================

def _dom_mentions_candidates(state, fault):
    is_removed, has_name, is_dup, is_cloud, is_paused = state
    if is_removed and fault != "keep-removed":
        return "drop"
    if (not has_name or is_dup) and fault != "keep-dup":
        return "drop"
    actor = "cloud" if is_cloud else "local"
    shortcut = (not is_paused) if fault != "shortcut-paused" else True
    return f"{actor}:{'all' if shortcut else 'no_all'}"


matrix(MENTIONS, "m149_dom_mentions_candidates", (
    "if (!candidate.name || seen.has(candidate.name)) return;",
    'if (seat.group_status === "removed") continue;',
    'actor: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" : "local",',
    "disabled: Boolean(seat.paused_at),",
    'if (candidates.some(({ actor, disabled }) => !disabled && (actor === "local" || actor === "cloud"))) {',
), observable_rows(
    computed_rows(bool_items(5), _dom_mentions_candidates),
    _dom_mentions_candidates,
    ("keep-removed", "keep-dup", "shortcut-paused"),
), _dom_mentions_candidates, ("keep-removed", "keep-dup", "shortcut-paused"))


def _dom_mentions_participant(state, fault):
    is_system, is_agent, has_name = state
    if is_system and fault != "keep-system":
        return "drop"
    actor = "local" if is_agent else "human"
    label = "name" if has_name else "sender_id"
    if fault == "blank-label" and not has_name:
        label = "empty"
    return f"{actor}:{label}"


matrix(MENTIONS, "m149_dom_mentions_participant", (
    'if (participant.sender_type === "system") continue;',
    "id: participant.sender_id, name: (participant.sender_name?.trim() || participant.sender_id).trim(),",
    'actor: participant.sender_type === "agent" ? "local" : "human", disabled: false,',
), observable_rows(
    computed_rows(bool_items(3), _dom_mentions_participant),
    _dom_mentions_participant,
    ("keep-system", "blank-label"),
), _dom_mentions_participant, ("keep-system", "blank-label"))


# ==============================================================================
# 6. frontend/src/lib/domain/messageReadingFlow.ts
# ==============================================================================

def _dom_read_merge_group(state, fault):
    has_prev, any_sys, same_sender, same_actor, same_day, in_window = state
    if not has_prev and fault != "merge-first":
        return False
    if any_sys and fault != "merge-system":
        return False
    if (not same_sender or not same_actor) and fault != "merge-diff-sender":
        return False
    if not same_day and fault != "merge-cross-day":
        return False
    return in_window if fault != "merge-late" else True


matrix(MSG_READING_FLOW, "m149_dom_read_merge_group", (
    "if (!previous) return false;",
    'if (message.msg_type === "system" || previous.msg_type === "system") return false;',
    "if (message.sender_id !== previous.sender_id || message.actor !== previous.actor) return false;",
    "if (!isSameCalendarDay(currentTime, previousTime)) return false;",
    "return elapsed >= 0 && elapsed <= windowMs;",
), observable_rows(
    computed_rows(bool_items(6), _dom_read_merge_group),
    _dom_read_merge_group,
    ("merge-first", "merge-system", "merge-diff-sender", "merge-cross-day", "merge-late"),
), _dom_read_merge_group, ("merge-first", "merge-system", "merge-diff-sender", "merge-cross-day", "merge-late"))


def _dom_read_safe_href(state, fault):
    empty, has_ws_ctrl_bs, is_http, valid_http_url, other_scheme_or_proto_rel = state
    if empty and fault != "allow-empty":
        return False
    if has_ws_ctrl_bs and fault != "allow-ctrl":
        return False
    if is_http:
        return valid_http_url if fault != "allow-bad-http" else True
    if other_scheme_or_proto_rel and fault != "allow-scheme":
        return False
    return True


matrix(MSG_READING_FLOW, "m149_dom_read_safe_href", (
    'if (!href || WHITESPACE_PATTERN.test(href) || CONTROL_CHAR_PATTERN.test(href) || href.includes("\\\\")) {',
    "if (/^https?:\\/\\//iu.test(href)) {",
    'return (url.protocol === "http:" || url.protocol === "https:") && Boolean(url.hostname);',
    'if (URL_SCHEME_PATTERN.test(href) || href.startsWith("//")) return false;',
), observable_rows(
    computed_rows(bool_items(5), _dom_read_safe_href),
    _dom_read_safe_href,
    ("allow-empty", "allow-ctrl", "allow-bad-http", "allow-scheme"),
), _dom_read_safe_href, ("allow-empty", "allow-ctrl", "allow-bad-http", "allow-scheme"))


def _dom_read_inspector_tone(state, fault):
    has_pending, has_review, has_blocked, has_checklist_review, has_working = state
    if has_pending and fault != "skip-pending":
        return "attn:pending"
    if has_review and fault != "skip-review":
        return "attn:review"
    if has_blocked and fault != "skip-blocked":
        return "attn:blocked"
    if has_checklist_review and fault != "skip-check-rev":
        return "attn:checklist"
    if has_working and fault != "skip-working":
        return "working"
    return "quiet"


matrix(MSG_READING_FLOW, "m149_dom_read_inspector_tone", (
    "if (pendingCount > 0) {",
    "} else if (needsReviewCount > 0) {",
    "} else if (blockedCount > 0) {",
    "} else if (checklistReview > 0) {",
    "} else if (workingCount > 0) {",
), observable_rows(
    computed_rows(bool_items(5), _dom_read_inspector_tone),
    _dom_read_inspector_tone,
    ("skip-pending", "skip-review", "skip-blocked", "skip-check-rev", "skip-working"),
), _dom_read_inspector_tone, ("skip-pending", "skip-review", "skip-blocked", "skip-check-rev", "skip-working"))


def _dom_read_code_fold(state, fault):
    line_zero, over_threshold, expanded = state
    if line_zero:
        return "empty" if fault != "bad-empty" else "short"
    if over_threshold and fault != "never-fold":
        return "long_expanded" if expanded else "long_collapsed"
    return "short"


matrix(MSG_READING_FLOW, "m149_dom_read_code_fold", (
    "const shouldFold = safeLineCount > safeThreshold;",
    "const summaryLabel = safeLineCount === 0",
    "? \"空代码块\"",
    "? `${safeLineCount} 行 · 较长已${expanded ? \"展开\" : \"折叠\"}`",
    ": `${safeLineCount} 行`;",
), observable_rows(
    computed_rows(bool_items(3), _dom_read_code_fold),
    _dom_read_code_fold,
    ("bad-empty", "never-fold"),
), _dom_read_code_fold, ("bad-empty", "never-fold"))


# ==============================================================================
# 7. frontend/src/lib/domain/messageStreamPresence.ts
# ==============================================================================

_PRESENCE_PRIORITIES = {"waiting_approval": 0, "stalled": 1, "completed": 2, "running": 3, "idle": 4}


def _dom_presence_replace_dup(state, fault):
    existing, candidate, newer = state
    ep = _PRESENCE_PRIORITIES[existing]
    cp = _PRESENCE_PRIORITIES[candidate]
    if fault == "always-replace":
        return True
    if cp < ep:
        return True if fault != "ignore-priority" else newer
    if cp > ep:
        return False if fault != "allow-downgrade" else newer
    return newer


matrix(MSG_STREAM_PRESENCE, "m149_dom_presence_replace_dup", (
    "const priorityDiff = PRESENCE_PHASE_PRIORITY[candidate.phase] - PRESENCE_PHASE_PRIORITY[existing.phase];",
    "if (priorityDiff < 0) return true;",
    "if (priorityDiff > 0) return false;",
    "return candidate.updatedAtMs > existing.updatedAtMs;",
), observable_rows(
    computed_rows(
        (
            (f"{e}-{c}-n{int(n)}", (e, c, n))
            for e in ("waiting_approval", "stalled", "completed", "running", "idle")
            for c in ("waiting_approval", "stalled", "completed", "running", "idle")
            for n in (False, True)
        ),
        _dom_presence_replace_dup,
    ),
    _dom_presence_replace_dup,
    ("always-replace", "ignore-priority", "allow-downgrade"),
), _dom_presence_replace_dup, ("always-replace", "ignore-priority", "allow-downgrade"))


def _dom_presence_attachment_type(state, fault):
    is_patch, is_image, is_pdf, is_text = state
    if is_patch and fault != "skip-patch":
        return "code_patch"
    if is_image and fault != "skip-image":
        return "image"
    if is_pdf and fault != "skip-pdf":
        return "pdf"
    if is_text and fault != "skip-text":
        return "document"
    return "file"


matrix(MSG_STREAM_PRESENCE, "m149_dom_presence_attachment_type", (
    'if (safeName.endsWith(".diff") || safeName.endsWith(".patch")) {',
    'return { kind: "code_patch", label: "代码变更" };',
    'if (safeMime.startsWith("image/") || /\\.(?:png|jpe?g|gif|webp|avif)$/u.test(safeName)) {',
    'if (safeMime === "application/pdf" || safeName.endsWith(".pdf")) {',
    'if (safeMime.startsWith("text/") || /\\.(?:md|txt|json|csv|log)$/u.test(safeName)) {',
), observable_rows(
    computed_rows(bool_items(4), _dom_presence_attachment_type),
    _dom_presence_attachment_type,
    ("skip-patch", "skip-image", "skip-pdf", "skip-text"),
), _dom_presence_attachment_type, ("skip-patch", "skip-image", "skip-pdf", "skip-text"))


def _dom_presence_stall_recovery(state, fault):
    bucket, has_hint = state
    if bucket == "extended":
        return ("switch" if fault != "bad-ext" else "retry", "attn", has_hint)
    if bucket == "moderate":
        return ("retry" if fault != "bad-mod" else "continue", "attn", has_hint)
    return ("continue" if fault != "bad-brief" else "switch", "neutral", has_hint)


matrix(MSG_STREAM_PRESENCE, "m149_dom_presence_stall_recovery", (
    "if (duration >= STALL_RECOVERY_THRESHOLDS_MS.extended) {",
    'primaryAction: "switch",',
    "if (duration >= STALL_RECOVERY_THRESHOLDS_MS.moderate) {",
    'primaryAction: "retry",',
    'primaryAction: "continue",',
), observable_rows(
    computed_rows(
        ((f"{b}-h{int(h)}", (b, h)) for b in ("brief", "moderate", "extended") for h in (False, True)),
        _dom_presence_stall_recovery,
    ),
    _dom_presence_stall_recovery,
    ("bad-ext", "bad-mod", "bad-brief"),
), _dom_presence_stall_recovery, ("bad-ext", "bad-mod", "bad-brief"))


def _dom_presence_mobile_cmd(state, fault):
    has_visible, all_deferred, has_more_than_one = state
    if not has_visible and fault != "non-empty-empty":
        return "none"
    if all_deferred and fault != "skip-cycle-reset":
        return "reset_first"
    return "first_open_queue" if has_more_than_one else "first_open_single"


matrix(MSG_STREAM_PRESENCE, "m149_dom_presence_mobile_cmd", (
    "if (visible.length === 0) {",
    "const firstOpen = visible.find((action) => !deferredSet.has(action.id));",
    "const cycleResetNeeded = !firstOpen;",
    "const active = firstOpen ?? visible[0];",
    "hasQueue: visible.length > 1,",
), observable_rows(
    computed_rows(bool_items(3), _dom_presence_mobile_cmd),
    _dom_presence_mobile_cmd,
    ("non-empty-empty", "skip-cycle-reset"),
), _dom_presence_mobile_cmd, ("non-empty-empty", "skip-cycle-reset"))


# ==============================================================================
# 8. frontend/src/lib/domain/onboardingFlow.ts
# ==============================================================================

def _dom_onboard_next_action(state, fault):
    has_room, has_agent, has_invite, has_first_room_id = state
    if not has_room and fault != "skip-room":
        return "room"
    if not has_agent and fault != "skip-agent":
        return "agent"
    if not has_invite:
        if has_first_room_id and fault != "skip-room-invite":
            return "invite_panel"
        return "invite_home" if fault != "bad-invite-home" else "done"
    return "done"


matrix(ONBOARDING_FLOW, "m149_dom_onboard_next_action", (
    "if (progress.roomCount <= 0) {",
    "if (!progress.hasAgentSeat) {",
    "if (!progress.hasInvitedMember && progress.firstRoomId) {",
    "if (!progress.hasInvitedMember) {",
    'return { href: "/home", label: "返回房间", stepKey: "done" };',
), observable_rows(
    computed_rows(bool_items(4), _dom_onboard_next_action),
    _dom_onboard_next_action,
    ("skip-room", "skip-agent", "skip-room-invite", "bad-invite-home"),
), _dom_onboard_next_action, ("skip-room", "skip-agent", "skip-room-invite", "bad-invite-home"))


def _dom_onboard_practice_stage(state, fault):
    done, streaming, has_q = state
    if done and fault != "skip-done":
        return "done"
    if streaming and fault != "skip-streaming":
        return "replying"
    if has_q and fault != "skip-confirm":
        return "confirm"
    return "pick"


matrix(ONBOARDING_FLOW, "m149_dom_onboard_practice_stage", (
    'if (input.done) return "done";',
    'if (input.isStreaming) return "replying";',
    'if (input.hasQuestion) return "confirm";',
    'return "pick";',
), observable_rows(
    computed_rows(bool_items(3), _dom_onboard_practice_stage),
    _dom_onboard_practice_stage,
    ("skip-done", "skip-streaming", "skip-confirm"),
), _dom_onboard_practice_stage, ("skip-done", "skip-streaming", "skip-confirm"))


def _dom_onboard_shared_state(state, fault):
    loading, has_error, invalid_link, msg_gt_0 = state
    if loading and fault != "skip-loading":
        return "loading"
    if has_error and fault != "skip-error":
        retryable = (not invalid_link) if fault != "always-retry" else True
        return "error_retry" if retryable else "error_fatal"
    return "ready" if (msg_gt_0 or fault == "empty-ready") else "empty"


matrix(ONBOARDING_FLOW, "m149_dom_onboard_shared_state", (
    'if (input.loading) return { kind: "loading" };',
    "const looksInvalidLink = /失效|不存在|过期|无权|expired|not found|invalid|revoked|404|410/iu.test(trimmedError);",
    "retryable: !looksInvalidLink,",
    "if (count === 0) {",
    'return { kind: "ready", roomName: safeRoomName, messageCount: count };',
), observable_rows(
    computed_rows(bool_items(4), _dom_onboard_shared_state),
    _dom_onboard_shared_state,
    ("skip-loading", "skip-error", "always-retry", "empty-ready"),
), _dom_onboard_shared_state, ("skip-loading", "skip-error", "always-retry", "empty-ready"))


def _dom_onboard_friendly_error(state, fault):
    empty, expired, revoked, not_found, network = state
    if empty and fault != "bad-empty":
        return "default"
    if expired and fault != "bad-expired":
        return "expired"
    if revoked and fault != "bad-revoked":
        return "revoked"
    if not_found and fault != "bad-404":
        return "not_found"
    if network and fault != "bad-net":
        return "network"
    return "generic_invalid"


matrix(ONBOARDING_FLOW, "m149_dom_onboard_friendly_error", (
    "if (!trimmed) return \"这个分享链接暂时无法打开，请稍后再试。\";",
    "if (/expired|过期/iu.test(trimmed)) return \"这个分享链接已过期，请联系房主重新发送。\";",
    "if (/revoked|撤销|作废/iu.test(trimmed)) return \"这个分享链接已被房主收回。\";",
    "if (/not found|404|不存在/iu.test(trimmed)) return \"没有找到这个分享房间，链接可能已失效或输入有误。\";",
    "if (/network|failed to fetch|load failed|网络/iu.test(trimmed)) return \"网络连接暂时中断，请检查网络后重试。\";",
), observable_rows(
    computed_rows(bool_items(5), _dom_onboard_friendly_error),
    _dom_onboard_friendly_error,
    ("bad-empty", "bad-expired", "bad-revoked", "bad-404", "bad-net"),
), _dom_onboard_friendly_error, ("bad-empty", "bad-expired", "bad-revoked", "bad-404", "bad-net"))


# ==============================================================================
# 9. frontend/src/lib/domain/pendingRequests.ts
# ==============================================================================

def _dom_pending_filter(state, fault):
    is_pending, is_agent, is_human, has_lookup, has_display, has_username = state
    if not is_pending and fault != "allow-non-pending":
        return "drop"
    if not (is_agent or is_human) and fault != "allow-unknown-kind":
        return "drop"
    if is_agent:
        return "agent_lookup" if (has_lookup and fault != "skip-lookup") else "agent_fallback"
    if has_display and fault != "skip-display":
        return "human_display"
    if has_username and fault != "skip-username":
        return "human_username"
    return "human_fallback"


matrix(PENDING_REQUESTS, "m149_dom_pending_filter", (
    "return displayName ?? username;",
    'filter((row) => row.status === "pending" && (row.kind === "human" || row.kind === "agent"))',
    'displayName: row.kind === "agent" ? lookupName(row.token) || "云端助手" : humanApplicantName(row) || "协作者",',
), observable_rows(
    computed_rows(bool_items(6), _dom_pending_filter),
    _dom_pending_filter,
    ("allow-non-pending", "allow-unknown-kind", "skip-lookup", "skip-display", "skip-username"),
), _dom_pending_filter, ("allow-non-pending", "allow-unknown-kind", "skip-lookup", "skip-display", "skip-username"), gap=3500)


# ==============================================================================
# 10. frontend/src/lib/domain/privacySettings.ts
# ==============================================================================

def _dom_privacy_posture(state, fault):
    vault_exists, unlocked = state
    if vault_exists and unlocked and fault != "skip-unlocked":
        return ("unlocked", "ok")
    if vault_exists and fault != "skip-locked":
        return ("locked", "attn")
    return ("unset", "neutral")


matrix(PRIVACY_SETTINGS, "m149_dom_privacy_posture", (
    "if (input.vaultExists && input.unlocked) {",
    'level: "unlocked",',
    "if (input.vaultExists) {",
    'level: "locked",',
    'level: "unset",',
), observable_rows(
    computed_rows(bool_items(2), _dom_privacy_posture),
    _dom_privacy_posture,
    ("skip-unlocked", "skip-locked"),
), _dom_privacy_posture, ("skip-unlocked", "skip-locked"))


def _dom_privacy_password_valid(state, fault):
    has_cur, has_new, new_long, has_conf, conf_match = state
    errs = []
    if not has_cur and fault != "skip-cur":
        errs.append("current")
    if not has_new and fault != "skip-new":
        errs.append("next")
    elif has_new and not new_long and fault != "skip-len":
        errs.append("next")
    if not has_conf and fault != "skip-conf":
        errs.append("confirm")
    elif has_new and not conf_match and fault != "skip-match":
        errs.append("confirm")
    return (len(errs) == 0, errs[0] if errs else None)


matrix(PRIVACY_SETTINGS, "m149_dom_privacy_password_valid", (
    'if (!input.currentPassword) errors.current = "请输入当前密码。";',
    'if (!input.newPassword) errors.next = "请输入新密码。";',
    "else if (!isValidNewAccountPassword(input.newPassword)) {",
    'if (!input.confirmPassword) errors.confirm = "请再输入一次新密码。";',
    'else if (input.newPassword && input.newPassword !== input.confirmPassword) {',
), observable_rows(
    computed_rows(bool_items(5), _dom_privacy_password_valid),
    _dom_privacy_password_valid,
    ("skip-cur", "skip-new", "skip-len", "skip-conf", "skip-match"),
), _dom_privacy_password_valid, ("skip-cur", "skip-new", "skip-len", "skip-conf", "skip-match"))


def _dom_privacy_passphrase_strength(state, fault):
    empty, lt_min, ge_18, ge_14, variety_ge_3 = state
    if empty and fault != "bad-empty":
        return (0, False)
    if lt_min and fault != "allow-short":
        return (1, False)
    if (ge_18 or (ge_14 and variety_ge_3)) and fault != "downgrade-strong":
        return (4, True)
    if (ge_14 or variety_ge_3) and fault != "downgrade-good":
        return (3, True)
    return (2, True)


matrix(PRIVACY_SETTINGS, "m149_dom_privacy_passphrase_strength", (
    "if (value.length === 0) {",
    "if (value.length < minLength) {",
    "if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {",
    "if (value.length >= 14 || variety >= 3) {",
    'label: "可用",',
), observable_rows(
    computed_rows(bool_items(5), _dom_privacy_passphrase_strength),
    _dom_privacy_passphrase_strength,
    ("bad-empty", "allow-short", "downgrade-strong", "downgrade-good"),
), _dom_privacy_passphrase_strength, ("bad-empty", "allow-short", "downgrade-strong", "downgrade-good"))


# ==============================================================================
# 11. frontend/src/lib/domain/quickCommandConnect.ts
# ==============================================================================

def _dom_qcc_decision_risk(state, fault):
    is_agent, encrypted, external_access, batch_gt_1 = state
    if (external_access or (is_agent and encrypted)) and fault != "skip-high":
        if fault == "ignore-ext" and external_access and not (is_agent and encrypted):
            return "medium" if (batch_gt_1 or is_agent or encrypted) else "low"
        return "high"
    if (batch_gt_1 or is_agent or encrypted) and fault != "skip-med":
        return "medium"
    return "low"


matrix(QUICK_CMD_CONNECT, "m149_dom_qcc_decision_risk", (
    'if (input.hasExternalAccess || (input.kind === "agent" && input.encrypted)) {',
    'return "high";',
    'if (batchSize > 1 || input.kind === "agent" || input.encrypted) {',
    'return "medium";',
    'return "low";',
), observable_rows(
    computed_rows(bool_items(4), _dom_qcc_decision_risk),
    _dom_qcc_decision_risk,
    ("skip-high", "ignore-ext", "skip-med"),
), _dom_qcc_decision_risk, ("skip-high", "ignore-ext", "skip-med"))


def _dom_qcc_cloud_connect_steps(state, fault):
    has_cmd, seat_ready, has_pending, flow_kind = state
    s1 = "done" if (has_cmd and fault != "s1-always-cur") else "current"
    if not has_cmd:
        s2 = "upcoming"
    elif seat_ready or has_pending or flow_kind in ("pending", "approved"):
        s2 = "done"
    elif flow_kind == "expired" and fault != "s2-ignore-exp":
        s2 = "error"
    else:
        s2 = "current"
    if seat_ready or flow_kind == "approved":
        s3 = "done" if fault != "s3-ignore-ready" else "current"
    elif flow_kind in ("denied", "expired") and fault != "s3-ignore-err":
        s3 = "error"
    elif has_pending or flow_kind == "pending":
        s3 = "current"
    else:
        s3 = "upcoming"
    return (s1, s2, s3)


matrix(QUICK_CMD_CONNECT, "m149_dom_qcc_cloud_connect_steps", (
    'const step1State: ConnectStepState = input.hasCommand ? "done" : "current";',
    "const step2State: ConnectStepState = !input.hasCommand",
    ': input.seatReady || input.hasPendingRequest || input.flowKind === "pending" || input.flowKind === "approved"',
    'const step3State: ConnectStepState = input.seatReady || input.flowKind === "approved"',
    ': input.flowKind === "denied" || input.flowKind === "expired"',
), observable_rows(
    computed_rows(
        (
            (f"c{int(c)}-r{int(r)}-p{int(p)}-{fk}", (c, r, p, fk))
            for c, r, p in product((False, True), repeat=3)
            for fk in ("idle", "pending", "approved", "denied", "expired")
        ),
        _dom_qcc_cloud_connect_steps,
    ),
    _dom_qcc_cloud_connect_steps,
    ("s1-always-cur", "s2-ignore-exp", "s3-ignore-ready", "s3-ignore-err"),
), _dom_qcc_cloud_connect_steps, ("s1-always-cur", "s2-ignore-exp", "s3-ignore-ready", "s3-ignore-err"))


def _dom_qcc_instinct_steps(state, fault):
    room_sel, has_tok, has_used = state
    s1 = "done" if has_tok else ("current" if (room_sel or fault == "s1-no-room") else "upcoming")
    s2 = "current" if (has_tok and fault != "s2-skip") else "upcoming"
    s3 = "done" if has_used else ("current" if (has_tok and fault != "s3-skip") else "upcoming")
    return (s1, s2, s3)


matrix(QUICK_CMD_CONNECT, "m149_dom_qcc_instinct_steps", (
    'const step1State: ConnectStepState = input.hasIssuedToken ? "done" : input.roomSelected ? "current" : "upcoming";',
    'const step2State: ConnectStepState = input.hasIssuedToken ? "current" : "upcoming";',
    "const step3State: ConnectStepState = input.hasLastUsed",
), observable_rows(
    computed_rows(bool_items(3), _dom_qcc_instinct_steps),
    _dom_qcc_instinct_steps,
    ("s1-no-room", "s2-skip", "s3-skip"),
), _dom_qcc_instinct_steps, ("s1-no-room", "s2-skip", "s3-skip"))


def _dom_qcc_action_progress(state, fault):
    non_empty, has_attn, all_done, has_run = state
    if not non_empty and fault != "bad-empty":
        return ("none", False)
    if has_attn and fault != "skip-attn":
        return ("attention", True)
    if all_done and fault != "skip-done":
        return ("done", False)
    if has_run and fault != "skip-run":
        return ("running", False)
    return ("pending", False)


matrix(QUICK_CMD_CONNECT, "m149_dom_qcc_action_progress", (
    'if (total === 0) headline = "暂无执行步骤";',
    "else if (attention > 0) headline = `${attention} 项需要你留意`;",
    "else if (done === total) headline = `全部完成 · ${done}/${total} 步`;",
    "else if (running > 0) headline = `进行中 · 已完成 ${done}/${total} 步`;",
    "needsAttention: attention > 0,",
), observable_rows(
    computed_rows(bool_items(4), _dom_qcc_action_progress),
    _dom_qcc_action_progress,
    ("bad-empty", "skip-attn", "skip-done", "skip-run"),
), _dom_qcc_action_progress, ("bad-empty", "skip-attn", "skip-done", "skip-run"))


def _dom_qcc_connect_error(state, fault):
    denied, popup, timeout, net, auth, server = state
    if denied and fault != "skip-denied":
        return "denied"
    if popup and fault != "skip-popup":
        return "popup"
    if timeout and fault != "skip-timeout":
        return "timeout"
    if net and fault != "skip-net":
        return "network"
    if auth and fault != "skip-auth":
        return "auth"
    if server and fault != "skip-5xx":
        return "server"
    return "fallback"


matrix(QUICK_CMD_CONNECT, "m149_dom_qcc_connect_error", (
    'if (!reason || lowered.includes("authorization denied") || lowered.includes("access_denied") || lowered.includes("cancelled")) {',
    'if (lowered.includes("popup") || lowered.includes("blocked")) {',
    'if (lowered.includes("timeout") || lowered.includes("timed out")) {',
    'if (lowered.includes("network") || lowered.includes("failed to fetch") || lowered.includes("offline")) {',
    'if (lowered.includes("401") || lowered.includes("403") || lowered.includes("unauthorized") || lowered.includes("forbidden")) {',
    'if (lowered.includes("500") || lowered.includes("502") || lowered.includes("503")) {',
), observable_rows(
    computed_rows(
        (
            (f"d{int(d)}-p{int(p)}-t{int(t)}-n{int(n)}-a{int(a)}-s{int(s)}", (d, p, t, n, a, s))
            for d, p, t, n, a, s in product((False, True), repeat=6)
        ),
        _dom_qcc_connect_error,
    ),
    _dom_qcc_connect_error,
    ("skip-denied", "skip-popup", "skip-timeout", "skip-net", "skip-auth", "skip-5xx"),
), _dom_qcc_connect_error, ("skip-denied", "skip-popup", "skip-timeout", "skip-net", "skip-auth", "skip-5xx"))


# ==============================================================================
# 12. frontend/src/lib/domain/riskTier.ts
# ==============================================================================

def _dom_risk_tier_split(state, fault):
    raw_tier = state[0]
    if raw_tier == "high":
        tier = "high" if fault != "demote-high" else "low"
    elif raw_tier == "medium":
        tier = "medium" if fault != "demote-med" else "low"
    else:
        tier = "low" if fault != "promote-unknown" else "high"
    dest = "solo" if (tier == "high" and fault != "batch-high") else "batchable"
    return (tier, dest)


matrix(RISK_TIER, "m149_dom_risk_tier_split", (
    'return value === "high" || value === "medium" ? value : "low";',
    'if (tier === "high") return "发送/发布类 · 请单独看";',
    'if (riskTierOf(item.riskLevel) === "high") solo.push(item);',
    "else batchable.push(item);",
), observable_rows(
    computed_rows(
        ((str(t), (t,)) for t in ("high", "medium", "low", "unknown", None, "")),
        _dom_risk_tier_split,
    ),
    _dom_risk_tier_split,
    ("demote-high", "demote-med", "promote-unknown", "batch-high"),
), _dom_risk_tier_split, ("demote-high", "demote-med", "promote-unknown", "batch-high"))


# ==============================================================================
# 13. frontend/src/lib/domain/roomChecklist.ts
# ==============================================================================

def _dom_checklist_status_cycle(state, fault):
    status = state[0]
    if status == "doing":
        return ("needs_review" if fault != "bad-doing" else "done", "open")
    if status == "needs_review":
        return ("done" if fault != "bad-review" else "doing", "review")
    return ("doing" if fault != "bad-done" else "needs_review", "done")


matrix(ROOM_CHECKLIST, "m149_dom_checklist_status_cycle", (
    'case "doing": return "needs_review";',
    'case "needs_review": return "done";',
    'case "done": return "doing";',
    'case "doing": return "open";',
    'case "needs_review": return "review";',
), observable_rows(
    computed_rows(
        ((s, (s,)) for s in ("doing", "needs_review", "done")),
        _dom_checklist_status_cycle,
    ),
    _dom_checklist_status_cycle,
    ("bad-doing", "bad-review", "bad-done"),
), _dom_checklist_status_cycle, ("bad-doing", "bad-review", "bad-done"))


def _dom_checklist_bind_event(state, fault):
    has_exp_room, room_match, has_phys, has_exp_group, group_match, sender_ok = state
    if (not has_exp_room or not room_match) and fault != "skip-room":
        return "reject"
    if (not has_phys or not has_exp_group or not group_match) and fault != "skip-group":
        return "reject"
    if not sender_ok and fault != "skip-sender":
        return "reject"
    return "accept_bound"


matrix(ROOM_CHECKLIST, "m149_dom_checklist_bind_event", (
    "if (!expected.roomId || event.roomId !== expected.roomId) return null;",
    "if (!physicalGroupId || !expectedGroupId || physicalGroupId !== expectedGroupId) return null;",
    "if (!senderInboxId || senderInboxId.length > 80 || /\\s/u.test(senderInboxId)) return null;",
    "return { ...event, actor: checklistActor(senderInboxId) };",
), observable_rows(
    computed_rows(bool_items(6), _dom_checklist_bind_event),
    _dom_checklist_bind_event,
    ("skip-room", "skip-group", "skip-sender"),
), _dom_checklist_bind_event, ("skip-room", "skip-group", "skip-sender"))


def _dom_checklist_upsert_event(state, fault):
    has_prev, same_event_id, higher_ver = state
    if has_prev and same_event_id and fault != "allow-dup-event":
        return False
    if not has_prev or higher_ver or fault == "always-overwrite":
        return True
    return False


matrix(ROOM_CHECKLIST, "m149_dom_checklist_upsert_event", (
    "if (previous?.eventId === event.eventId) return { winners: next, changed: false };",
    "if (!previous || compareRoomChecklistEvents(previous, event) < 0) {",
    "next.set(event.itemId, event);",
    "return { winners: next, changed: true };",
    "return { winners: next, changed: false };",
), observable_rows(
    computed_rows(bool_items(3), _dom_checklist_upsert_event),
    _dom_checklist_upsert_event,
    ("allow-dup-event", "always-overwrite"),
), _dom_checklist_upsert_event, ("allow-dup-event", "always-overwrite"))


# ==============================================================================
# 14. frontend/src/lib/domain/roomCreationRoutines.ts
# ==============================================================================

def _dom_routines_radio_move(state, fault):
    total_gt_0, key, cur = state
    if not total_gt_0:
        return None if fault != "bad-empty" else 0
    if key in ("ArrowRight", "ArrowDown"):
        return min(2, cur + 1) if fault != "wrap-right" else ((cur + 1) % 3)
    if key in ("ArrowLeft", "ArrowUp"):
        return max(0, cur - 1) if fault != "wrap-left" else ((cur - 1) % 3)
    if key == "Home":
        return 0 if fault != "bad-home" else cur
    if key == "End":
        return 2 if fault != "bad-end" else cur
    return None


matrix(ROOM_CREATION_ROUTINES, "m149_dom_routines_radio_move", (
    "if (totalOptions <= 0) return null;",
    'case "ArrowRight":',
    'case "ArrowDown":',
    'case "ArrowLeft":',
    'case "ArrowUp":',
    'case "Home":',
    'case "End":',
), observable_rows(
    computed_rows(
        (
            (f"t{int(t)}-{k}-i{i}", (t, k, i))
            for t in (False, True)
            for k in ("ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp", "Home", "End", "Enter")
            for i in (0, 1, 2)
            if t or i == 0
        ),
        _dom_routines_radio_move,
    ),
    _dom_routines_radio_move,
    ("bad-empty", "wrap-right", "wrap-left", "bad-home", "bad-end"),
), _dom_routines_radio_move, ("bad-empty", "wrap-right", "wrap-left", "bad-home", "bad-end"))


def _dom_routines_empty_state(state, fault):
    is_owner, has_assistants = state
    if not is_owner and fault != "allow-member":
        return False
    if not has_assistants and fault != "allow-no-assistant":
        return False
    return True


matrix(ROOM_CREATION_ROUTINES, "m149_dom_routines_empty_state", (
    "if (!input.isOwner) {",
    "canCreate: false,",
    "if (input.assistantCount <= 0) {",
    "canCreate: false,",
    "canCreate: true,",
), observable_rows(
    computed_rows(bool_items(2), _dom_routines_empty_state),
    _dom_routines_empty_state,
    ("allow-member", "allow-no-assistant"),
), _dom_routines_empty_state, ("allow-member", "allow-no-assistant"))


def _dom_routines_activity_bucket(state, fault):
    has_iso, finite, is_today, is_yesterday = state
    if (not has_iso or not finite) and fault != "bad-undated":
        return "undated"
    if is_today and fault != "skip-today":
        return "today"
    if is_yesterday and fault != "skip-yesterday":
        return "yesterday"
    return "earlier"


matrix(ROOM_CREATION_ROUTINES, "m149_dom_routines_activity_bucket", (
    'if (!iso) return "undated";',
    'if (!Number.isFinite(parsed) || !Number.isFinite(nowMs)) return "undated";',
    'if (itemStart >= todayStart) return "today";',
    'if (itemStart >= todayStart - 86_400_000) return "yesterday";',
    'return "earlier";',
), observable_rows(
    computed_rows(bool_items(4), _dom_routines_activity_bucket),
    _dom_routines_activity_bucket,
    ("bad-undated", "skip-today", "skip-yesterday"),
), _dom_routines_activity_bucket, ("bad-undated", "skip-today", "skip-yesterday"))


# ==============================================================================
# 15. frontend/src/lib/domain/roomHeaderTrust.ts
# ==============================================================================

def _dom_trust_state(state, fault):
    encrypted, needs_confirm, ready, connecting = state
    if not encrypted and fault != "skip-plain":
        return ("plain", "neutral")
    if needs_confirm and fault != "skip-unverified":
        return ("unverified", "amber")
    if ready and fault != "skip-ready":
        return ("ready", "jade")
    if connecting and fault != "skip-connecting":
        return ("connecting", "info")
    return ("locked", "amber")


matrix(ROOM_HEADER_TRUST, "m149_dom_trust_state", (
    'if (input.encrypted === false) return "plain";',
    'if (input.needsKeyConfirm) return "unverified";',
    'if (input.ready) return "ready";',
    'if (input.connecting) return "connecting";',
    'return "locked";',
), observable_rows(
    computed_rows(bool_items(4), _dom_trust_state),
    _dom_trust_state,
    ("skip-plain", "skip-unverified", "skip-ready", "skip-connecting"),
), _dom_trust_state, ("skip-plain", "skip-unverified", "skip-ready", "skip-connecting"))


def _dom_trust_recovery_drill(state, fault):
    saved, tried, family = state
    eff_saved = saved
    eff_tried = (eff_saved and tried) if fault != "skip-saved-gate" else tried
    eff_family = (eff_tried and family) if fault != "skip-tried-gate" else family
    if eff_family:
        return ("passed", 3)
    if eff_tried:
        return ("family", 2)
    if eff_saved:
        return ("try", 1)
    return ("write", 0)


matrix(ROOM_HEADER_TRUST, "m149_dom_trust_recovery_drill", (
    "const effectiveSaved = Boolean(flags.saved);",
    "const effectiveTried = effectiveSaved && Boolean(flags.tried);",
    "const effectiveFamily = effectiveTried && Boolean(flags.family);",
    "const step: RecoveryDrillStep = effectiveFamily",
    "const passed = step === \"passed\";",
), observable_rows(
    computed_rows(bool_items(3), _dom_trust_recovery_drill),
    _dom_trust_recovery_drill,
    ("skip-saved-gate", "skip-tried-gate"),
), _dom_trust_recovery_drill, ("skip-saved-gate", "skip-tried-gate"))


def _dom_trust_member_sort(state, fault):
    paused, pending, work_state = state
    if paused and fault != "skip-paused":
        return 5
    if pending and fault != "skip-pending":
        return 4
    if work_state == "blocked":
        return 0 if fault != "bad-blocked" else 3
    if work_state == "needs_review":
        return 1 if fault != "bad-review" else 2
    if work_state == "working":
        return 2
    return 3


matrix(ROOM_HEADER_TRUST, "m149_dom_trust_member_sort", (
    "if (a.paused) return 5;",
    "if (a.pending) return 4;",
    'case "blocked": return 0;',
    'case "needs_review": return 1;',
    'case "working": return 2;',
), observable_rows(
    computed_rows(
        (
            (f"p{int(p)}-d{int(d)}-{ws}", (p, d, ws))
            for p, d in product((False, True), repeat=2)
            for ws in ("blocked", "needs_review", "working", "idle")
        ),
        _dom_trust_member_sort,
    ),
    _dom_trust_member_sort,
    ("skip-paused", "skip-pending", "bad-blocked", "bad-review"),
), _dom_trust_member_sort, ("skip-paused", "skip-pending", "bad-blocked", "bad-review"))


def _dom_trust_search_wrap(state, fault):
    total_pos, current, delta = state
    if not total_pos:
        return -1 if fault != "bad-empty" else 0
    count = 3
    base = current if 0 <= current < count else (-1 if delta > 0 else 0)
    if fault == "no-wrap":
        return max(0, min(count - 1, base + delta))
    return (base + delta + count) % count


matrix(ROOM_HEADER_TRUST, "m149_dom_trust_search_wrap", (
    "if (!Number.isFinite(total) || total <= 0) return -1;",
    "const base = currentIndex >= 0 && currentIndex < count",
    "return (base + delta + count) % count;",
), observable_rows(
    computed_rows(
        (
            (f"t{int(t)}-i{i}-d{d}", (t, i, d))
            for t in (False, True)
            for i in (-1, 0, 1, 2, 5)
            for d in (-1, 1)
            if t or i == 0
        ),
        _dom_trust_search_wrap,
    ),
    _dom_trust_search_wrap,
    ("bad-empty", "no-wrap"),
), _dom_trust_search_wrap, ("bad-empty", "no-wrap"))


# ==============================================================================
# 16. frontend/src/lib/domain/roomKeyboardAccessibility.ts
# ==============================================================================

def _dom_a11y_rail_key_step(state, fault):
    composing, ctrl_or_meta, key, alt = state
    if (composing or ctrl_or_meta) and fault != "steal-key":
        return ("ignored", 272)
    if key == "Home":
        return ("handled", 272 if fault != "bad-home" else 184)
    if key == "End":
        return ("handled", 360 if fault != "bad-end" else 272)
    if key == "ArrowLeft":
        step = 1 if (alt and fault != "ignore-fine") else 8
        return ("handled", 272 - step)
    if key == "ArrowRight":
        step = 1 if (alt and fault != "ignore-fine") else 8
        return ("handled", 272 + step)
    return ("ignored", 272)


matrix(ROOM_KBD_A11Y, "m149_dom_a11y_rail_key_step", (
    "modifiers?.isComposing",
    "|| modifiers?.keyCode === 229",
    "|| modifiers?.ctrlKey",
    "|| modifiers?.metaKey",
    'if (key === "Home") {',
    'if (key === "End") {',
    'if (key === "ArrowLeft" || key === "ArrowRight") {',
    "const step = modifiers?.altKey ? RAIL_FINE_STEP_PX : RAIL_STEP_PX;",
), observable_rows(
    computed_rows(
        (
            (f"c{int(c)}-m{int(m)}-{k}-a{int(a)}", (c, m, k, a))
            for c, m, a in product((False, True), repeat=3)
            for k in ("Home", "End", "ArrowLeft", "ArrowRight", "Space")
        ),
        _dom_a11y_rail_key_step,
    ),
    _dom_a11y_rail_key_step,
    ("steal-key", "bad-home", "bad-end", "ignore-fine"),
), _dom_a11y_rail_key_step, ("steal-key", "bad-home", "bad-end", "ignore-fine"))


def _dom_a11y_rail_viewport_safe(state, fault):
    finite, non_neg, fits = state
    if not finite and fault != "allow-nan":
        return False
    if not non_neg and fault != "allow-neg":
        return False
    return fits if fault != "allow-overflow" else True


matrix(ROOM_KBD_A11Y, "m149_dom_a11y_rail_viewport_safe", (
    "if (!Number.isFinite(railWidth) || !Number.isFinite(viewportWidth) || !Number.isFinite(minStageWidth)) {",
    "if (railWidth < 0 || viewportWidth < 0 || minStageWidth < 0) return false;",
    "return railWidth + minStageWidth <= viewportWidth;",
), observable_rows(
    computed_rows(bool_items(3), _dom_a11y_rail_viewport_safe),
    _dom_a11y_rail_viewport_safe,
    ("allow-nan", "allow-neg", "allow-overflow"),
), _dom_a11y_rail_viewport_safe, ("allow-nan", "allow-neg", "allow-overflow"))


def _dom_a11y_tab_trap(state, fault):
    count_pos, valid_cur, shift, d0, d1, d2 = state
    if not count_pos:
        return -1 if fault != "bad-empty" else 0
    disabled = {i for i, flag in enumerate((d0, d1, d2)) if flag}
    if not valid_cur:
        order = (2, 1, 0) if shift else (0, 1, 2)
        if fault == "ignore-shift":
            order = (0, 1, 2)
        return next((i for i in order if i not in disabled), -1)
    direction = -1 if shift else 1
    if fault == "ignore-disabled":
        return (1 + direction) % 3
    cur = 1
    for _ in range(3):
        nxt = (cur + direction) % 3
        if nxt not in disabled:
            return nxt
        cur = nxt
    return -1


matrix(ROOM_KBD_A11Y, "m149_dom_a11y_tab_trap", (
    "if (!Number.isFinite(count) || count <= 0) return -1;",
    "if (!hasValidCurrent) {",
    "return firstEnabledIndex(total, shiftKey, disabledIndices);",
    "return stepSkippingDisabled(Math.floor(current), shiftKey ? -1 : 1, total, true, disabledIndices);",
), observable_rows(
    computed_rows(bool_items(6), _dom_a11y_tab_trap),
    _dom_a11y_tab_trap,
    ("bad-empty", "ignore-shift", "ignore-disabled"),
), _dom_a11y_tab_trap, ("bad-empty", "ignore-shift", "ignore-disabled"))


def _dom_a11y_shortcut_blocked(state, fault):
    has_dialog, nav_open = state
    if fault == "ignore-nav":
        return has_dialog
    if fault == "ignore-dialog":
        return nav_open
    return has_dialog or nav_open


matrix(ROOM_KBD_A11Y, "m149_dom_a11y_shortcut_blocked", (
    "export function isRoomShortcutBlockedByModal(hasOpenDialog: boolean, navOpen: boolean): boolean {",
    "return Boolean(hasOpenDialog || navOpen);",
), observable_rows(
    computed_rows(bool_items(2), _dom_a11y_shortcut_blocked),
    _dom_a11y_shortcut_blocked,
    ("ignore-nav", "ignore-dialog"),
), _dom_a11y_shortcut_blocked, ("ignore-nav", "ignore-dialog"))


# ==============================================================================
# 17. frontend/src/lib/domain/roomPermissionsMembers.ts
# ==============================================================================

def _dom_perm_summarize_invite(state, fault):
    revoked, remaining_pos, is_expired = state
    if revoked and fault != "skip-revoked":
        return ("revoked", False)
    if not remaining_pos and fault != "skip-exhausted":
        return ("exhausted", False)
    if is_expired and fault != "skip-expired":
        return ("expired", False)
    return ("active", True)


matrix(ROOM_PERMS_MEMBERS, "m149_dom_perm_summarize_invite", (
    "if (isRevoked) {",
    'kind: "revoked",',
    "if (remainingUses <= 0) {",
    'kind: "exhausted",',
    "if (isExpired) {",
    'kind: "expired",',
    'kind: "active",',
), observable_rows(
    computed_rows(bool_items(3), _dom_perm_summarize_invite),
    _dom_perm_summarize_invite,
    ("skip-revoked", "skip-exhausted", "skip-expired"),
), _dom_perm_summarize_invite, ("skip-revoked", "skip-exhausted", "skip-expired"))


def _dom_perm_validate_house_rule(state, fault):
    non_empty, forbidden, valid_pattern, duplicate, cannot = state
    if not non_empty:
        return "skip"
    if forbidden and fault != "allow-forbidden":
        return "forbidden"
    if not valid_pattern and fault != "allow-invalid":
        return "invalid"
    if duplicate and fault != "allow-duplicate":
        return "duplicate"
    return "cannot" if cannot else "ask"


matrix(ROOM_PERMS_MEMBERS, "m149_dom_perm_validate_house_rule", (
    "if (isForbiddenRuleScope(raw)) {",
    "if (!forbiddenScopes.includes(raw)) forbiddenScopes.push(raw);",
    "if (!SCOPE_PATTERN.test(raw)) {",
    "if (seen.has(raw)) {",
    'decision: row.decision === "cannot" ? "cannot" : "ask",',
), observable_rows(
    computed_rows(bool_items(5), _dom_perm_validate_house_rule),
    _dom_perm_validate_house_rule,
    ("allow-forbidden", "allow-invalid", "allow-duplicate"),
), _dom_perm_validate_house_rule, ("allow-forbidden", "allow-invalid", "allow-duplicate"))


def _dom_perm_owner_consents(state, fault):
    status, exp_past = state
    if ((status == "pending" and exp_past) or status == "expired") and fault != "skip-exp":
        return ("expired", False)
    if status == "pending":
        return ("pending", True)
    if status == "approved":
        return ("approved", False)
    if status == "awaiting_receipt":
        return ("awaiting_receipt", True)
    if status == "uncertain":
        return ("uncertain", True)
    if status == "completed":
        return ("completed", False)
    return ("denied", False)


matrix(ROOM_PERMS_MEMBERS, "m149_dom_perm_owner_consents", (
    'const isExp = status === "pending" && expTs !== null && expTs <= now;',
    'if (isExp || status === "expired") expired += 1;',
    'else if (status === "pending") pending += 1;',
    'else if (status === "approved") approved += 1;',
    'else if (status === "awaiting_receipt") awaitingReceipt += 1;',
    'else if (status === "uncertain") uncertain += 1;',
    "const actionable = pending + uncertain + awaitingReceipt;",
), observable_rows(
    computed_rows(
        (
            (f"{s}-e{int(e)}", (s, e))
            for s in ("pending", "approved", "awaiting_receipt", "uncertain", "expired", "completed", "denied")
            for e in (False, True)
        ),
        _dom_perm_owner_consents,
    ),
    _dom_perm_owner_consents,
    ("skip-exp",),
), _dom_perm_owner_consents, ("skip-exp",))


def _dom_perm_member_present(state, fault):
    is_owner, is_agent, is_encrypted, has_addr = state
    if is_owner:
        cat = "owner"
    elif is_agent:
        cat = "assistant"
    else:
        cat = "human"
    if not is_encrypted and fault != "enc-on-plain":
        enc = "none"
    else:
        enc = "ready" if (has_addr or fault == "always-ready") else "pending"
    return (cat, enc)


matrix(ROOM_PERMS_MEMBERS, "m149_dom_perm_member_present", (
    'if (member.role === "owner") return "owner";',
    'if (member.user_type === "agent") return "assistant";',
    'return "human";',
    'const encryptionStatus: MemberPresentation["encryptionStatus"] = !isEncrypted',
    '? "none"',
    ': hasEncryptionAddress',
), observable_rows(
    computed_rows(bool_items(4), _dom_perm_member_present),
    _dom_perm_member_present,
    ("enc-on-plain", "always-ready"),
), _dom_perm_member_present, ("enc-on-plain", "always-ready"), gap=3500)


# ==============================================================================
# 18. frontend/src/lib/domain/roomQuiet.ts
# ==============================================================================

def _dom_quiet_state(state, fault):
    is_null, is_sentinel, future, record_non_null, record_before_mount = state
    if is_null:
        return (False, "none", False)
    active = future if fault != "always-active" else True
    label = "until_open" if (is_sentinel and fault != "bad-label") else "one_hour"
    clear = (is_sentinel and record_non_null and record_before_mount) if fault != "clear-self-set" else (is_sentinel and record_non_null)
    return (active, label, clear)


matrix(ROOM_QUIET, "m149_dom_quiet_state", (
    "return quietUntil !== null && quietUntil > nowMs;",
    'if (quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL) return "安静到我打开它";',
    'if (quietUntil !== null) return "安静 1 小时";',
    "return input.quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL",
    "&& input.quietRecordAt !== null",
    "&& input.quietRecordAt < input.mountedAtMs;",
), observable_rows(
    computed_rows(bool_items(5), _dom_quiet_state),
    _dom_quiet_state,
    ("always-active", "bad-label", "clear-self-set"),
), _dom_quiet_state, ("always-active", "bad-label", "clear-self-set"))


# ==============================================================================
# 19. frontend/src/lib/domain/roomShortcuts.ts
# ==============================================================================

def _dom_shortcut_dispatch(state, fault):
    blocked, ctrl, meta, shift, can_compose, key = state
    if blocked and fault != "ignore-blocked":
        return None
    if ctrl or meta:
        ok = (key == ".") and (not shift) and (ctrl != meta)
        if fault == "allow-both-mod" and key == "." and not shift:
            ok = True
        return "inspector" if ok else None
    if not can_compose and fault != "ignore-compose":
        return None
    if key == "/" and not shift:
        return "slash"
    if key == "@":
        return "mention"
    return None


matrix(ROOM_SHORTCUTS, "m149_dom_shortcut_dispatch", (
    "if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat",
    "|| event.altKey || context.editing || context.overlayOpen) return null;",
    "if (event.ctrlKey || event.metaKey) {",
    'return event.key === "." && !event.shiftKey && event.ctrlKey !== event.metaKey ? "inspector" : null;',
    "if (!context.canCompose) return null;",
    'if (event.key === "/" && !event.shiftKey) return "slash";',
    'if (event.key === "@") return "mention";',
), observable_rows(
    computed_rows(
        (
            (f"b{int(b)}-c{int(c)}-m{int(m)}-s{int(s)}-p{int(p)}-{k}", (b, c, m, s, p, k))
            for b, c, m, s, p in product((False, True), repeat=5)
            for k in (".", "/", "@")
        ),
        _dom_shortcut_dispatch,
    ),
    _dom_shortcut_dispatch,
    ("ignore-blocked", "allow-both-mod", "ignore-compose"),
), _dom_shortcut_dispatch, ("ignore-blocked", "allow-both-mod", "ignore-compose"))


# ==============================================================================
# 20. frontend/src/lib/domain/workstreamOnboardingFlow.ts
# ==============================================================================

_UNLOCK_ORDER = {"opening": 0, "connecting": 1, "syncing": 2, "ready": 3}


def _dom_ws_onboard_unlock_mono(state, fault):
    cur, cand = state
    if cand not in _UNLOCK_ORDER:
        return cur if fault != "bad-unknown" else "opening"
    if fault == "allow-regress":
        return cand
    return cand if _UNLOCK_ORDER[cand] >= _UNLOCK_ORDER[cur] else cur


matrix(WORKSTREAM_ONBOARDING, "m149_dom_ws_onboard_unlock_mono", (
    "export function advanceFirstUnlockStageMonotonic(",
    "if (!isFirstUnlockStage(candidate)) return current;",
    "return firstUnlockStageOrder(candidate) >= firstUnlockStageOrder(current)",
    "? candidate",
    ": current;",
), observable_rows(
    computed_rows(
        (
            (f"{cur}-{cand}", (cur, cand))
            for cur in ("opening", "connecting", "syncing", "ready")
            for cand in ("opening", "connecting", "syncing", "ready", "invalid")
        ),
        _dom_ws_onboard_unlock_mono,
    ),
    _dom_ws_onboard_unlock_mono,
    ("bad-unknown", "allow-regress"),
), _dom_ws_onboard_unlock_mono, ("bad-unknown", "allow-regress"))


def _dom_ws_onboard_step_visual(state, fault):
    done, active, skipped = state
    if done and fault != "skip-done":
        return "done"
    if active and fault != "skip-active":
        return "active"
    if skipped and fault != "skip-skipped":
        return "skipped"
    return "upcoming"


matrix(WORKSTREAM_ONBOARDING, "m149_dom_ws_onboard_step_visual", (
    'if (input.done) return "done";',
    'if (input.active) return "active";',
    'if (input.skipped) return "skipped";',
    'return "upcoming";',
), observable_rows(
    computed_rows(bool_items(3), _dom_ws_onboard_step_visual),
    _dom_ws_onboard_step_visual,
    ("skip-done", "skip-active", "skip-skipped"),
), _dom_ws_onboard_step_visual, ("skip-done", "skip-active", "skip-skipped"))


def _dom_ws_onboard_md_url(state, fault):
    empty, control, ws, backslash, proto_rel, is_http, bad_http, other_scheme = state
    if empty and fault != "skip-empty":
        return "empty"
    if control and fault != "skip-ctrl":
        return "control"
    if ws and fault != "skip-ws":
        return "whitespace"
    if backslash and fault != "skip-bs":
        return "backslash"
    if proto_rel and fault != "skip-proto-rel":
        return "protocol_relative"
    if is_http:
        return "invalid_url" if (bad_http and fault != "skip-bad-http") else "safe_external"
    if other_scheme and fault != "skip-scheme":
        return "blocked_scheme"
    return "safe_relative"


matrix(WORKSTREAM_ONBOARDING, "m149_dom_ws_onboard_md_url", (
    'if (!href) return { safe: false, reason: "empty" };',
    'if (URL_CONTROL.test(href)) return { safe: false, reason: "control" };',
    'if (URL_WHITESPACE.test(href)) return { safe: false, reason: "whitespace" };',
    'if (href.includes("\\\\")) return { safe: false, reason: "backslash" };',
    'if (href.startsWith("//")) return { safe: false, reason: "protocol_relative" };',
    "if (/^https?:\\/\\//iu.test(href)) {",
    'return { safe: false, reason: "blocked_scheme" };',
), observable_rows(
    computed_rows(
        (
            (f"e{int(e)}-c{int(c)}-w{int(w)}-b{int(b)}-p{int(p)}-h{int(h)}-x{int(x)}-s{int(s)}",
             (e, c, w, b, p, h, x, s))
            for e, c, w, b, p, h, x, s in product((False, True), repeat=8)
            if sum((e, c, w, b, p, h, x, s)) <= 2
        ),
        _dom_ws_onboard_md_url,
    ),
    _dom_ws_onboard_md_url,
    ("skip-empty", "skip-ctrl", "skip-ws", "skip-bs", "skip-proto-rel", "skip-bad-http", "skip-scheme"),
), _dom_ws_onboard_md_url, ("skip-empty", "skip-ctrl", "skip-ws", "skip-bs", "skip-proto-rel", "skip-bad-http", "skip-scheme"))


def _dom_ws_onboard_clipboard(state, fault):
    cur, event = state
    if event == "start":
        return "copying"
    if event == "reset":
        return "idle"
    if cur != "copying":
        return cur if fault != "allow-non-copying" else "copied"
    if event == "clipboard_ok":
        return "copied"
    if event == "clipboard_error":
        return "copying" if fault != "fail-on-primary" else "failed"
    if event == "fallback_ok":
        return "fallback_copied"
    return "failed"


matrix(WORKSTREAM_ONBOARDING, "m149_dom_ws_onboard_clipboard", (
    'case "start":',
    'return "copying";',
    'case "clipboard_ok":',
    'return state === "copying" ? "copied" : state;',
    'case "clipboard_error":',
    'return state === "copying" ? "copying" : state;',
    'case "fallback_ok":',
    'return state === "copying" ? "fallback_copied" : state;',
    'case "fallback_error":',
    'return state === "copying" ? "failed" : state;',
), observable_rows(
    computed_rows(
        (
            (f"{cur}-{ev}", (cur, ev))
            for cur in ("idle", "copying", "copied", "fallback_copied", "failed")
            for ev in ("start", "clipboard_ok", "clipboard_error", "fallback_ok", "fallback_error", "reset")
        ),
        _dom_ws_onboard_clipboard,
    ),
    _dom_ws_onboard_clipboard,
    ("allow-non-copying", "fail-on-primary"),
), _dom_ws_onboard_clipboard, ("allow-non-copying", "fail-on-primary"))


def _dom_ws_onboard_wizard(state, fault):
    step, event, dismissed = state
    if event == "dismiss":
        return (step, True if fault != "bad-dismiss" else False)
    if event == "restore":
        return (step, False if fault != "bad-restore" else True)
    if event == "next":
        return (min(2, step + 1) if fault != "unclamped-next" else step + 1, dismissed)
    if event == "prev":
        return (max(0, step - 1) if fault != "unclamped-prev" else step - 1, dismissed)
    if event == "skip_step":
        return (min(2, step + 1) if (step < 2 and fault != "skip-no-advance") else step, dismissed)
    return (step, dismissed)


matrix(WORKSTREAM_ONBOARDING, "m149_dom_ws_onboard_wizard", (
    'case "next":',
    "return { ...state, step: clampWizardIndex(state.step + 1) };",
    'case "prev":',
    "return { ...state, step: clampWizardIndex(state.step - 1) };",
    'case "skip_step": {',
    'case "dismiss":',
    'case "restore":',
), observable_rows(
    computed_rows(
        (
            (f"s{s}-{ev}-d{int(d)}", (s, ev, d))
            for s in (0, 1, 2)
            for ev in ("next", "prev", "skip_step", "dismiss", "restore")
            for d in (False, True)
        ),
        _dom_ws_onboard_wizard,
    ),
    _dom_ws_onboard_wizard,
    ("bad-dismiss", "bad-restore", "unclamped-next", "unclamped-prev", "skip-no-advance"),
), _dom_ws_onboard_wizard, ("bad-dismiss", "bad-restore", "unclamped-next", "unclamped-prev", "skip-no-advance"))


# ==============================================================================
# Additional deep Group 1 domain matrices (reaching >= 1,000 unique m149_dom_*)
# ==============================================================================

def _dom_ws_empty_copy(state, fault):
    flt, has_search = state
    if has_search and fault != "skip-search":
        return ("search", True, False)
    if flt == "all":
        return ("all", False if fault != "bad-all-clear" else True, True)
    if flt == "mine":
        return ("mine", True, True if fault != "bad-mine-create" else False)
    return (flt, True, False)


matrix(HOME_WORKSPACE, "m149_dom_ws_empty_copy", (
    "if (hasSearch) {",
    'case "pending":',
    'case "working":',
    'case "review":',
    'case "mentions":',
    'case "mine":',
    'case "new":',
    'case "all":',
), observable_rows(
    computed_rows(
        (
            (f"{f}-s{int(s)}", (f, s))
            for f in ("all", "pending", "working", "review", "mentions", "mine", "new")
            for s in (False, True)
        ),
        _dom_ws_empty_copy,
    ),
    _dom_ws_empty_copy,
    ("skip-search", "bad-all-clear", "bad-mine-create"),
), _dom_ws_empty_copy, ("skip-search", "bad-all-clear", "bad-mine-create"))


def _dom_routines_archetype(state, fault):
    has_tpl, is_review, is_brainstorm, is_debate, is_dev = state
    if not has_tpl and fault != "bad-blank":
        return "blank"
    if is_review and fault != "skip-review":
        return "code_review"
    if is_brainstorm and fault != "skip-brainstorm":
        return "brainstorm"
    if is_debate and fault != "skip-debate":
        return "debate"
    if is_dev and fault != "skip-dev":
        return "dev_team"
    return "custom"


matrix(ROOM_CREATION_ROUTINES, "m149_dom_routines_archetype", (
    'if (!template) return "blank";',
    'if (normalized.includes("code_review") || normalized.includes("review") || normalized.includes("评审")) {',
    'if (normalized.includes("brainstorm") || normalized.includes("头脑") || normalized.includes("创意")) {',
    'if (normalized.includes("debate") || normalized.includes("辩论")) {',
    'if (normalized.includes("dev_team") || normalized.includes("开发") || normalized.includes("架构")) {',
    'return "custom";',
), observable_rows(
    computed_rows(bool_items(5), _dom_routines_archetype),
    _dom_routines_archetype,
    ("bad-blank", "skip-review", "skip-brainstorm", "skip-debate", "skip-dev"),
), _dom_routines_archetype, ("bad-blank", "skip-review", "skip-brainstorm", "skip-debate", "skip-dev"))


def _dom_a11y_roving_focus(state, fault):
    count_pos, valid_cur, orient, key, wrap = state
    if not count_pos:
        return -1 if fault != "bad-empty" else 0
    total = 3
    if key == "Home":
        return 0
    if key == "End":
        return total - 1
    is_next = (orient != "horizontal" and key == "ArrowDown") or (orient != "vertical" and key == "ArrowRight")
    is_prev = (orient != "horizontal" and key == "ArrowUp") or (orient != "vertical" and key == "ArrowLeft")
    if fault == "ignore-orient":
        is_next = key in ("ArrowDown", "ArrowRight")
        is_prev = key in ("ArrowUp", "ArrowLeft")
    if not is_next and not is_prev:
        return -1
    if not valid_cur:
        return total - 1 if is_prev else 0
    cur = total - 1 if is_next else 0
    nxt = cur + (1 if is_next else -1)
    if nxt < 0 or nxt >= total:
        if not wrap and fault != "always-wrap":
            return cur
        return (nxt + total) % total
    return nxt


matrix(ROOM_KBD_A11Y, "m149_dom_a11y_roving_focus", (
    'if (key === "Home") return firstEnabledIndex(total, false, disabled);',
    'if (key === "End") return firstEnabledIndex(total, true, disabled);',
    '(orientation !== "horizontal" && key === "ArrowDown")',
    '|| (orientation !== "vertical" && key === "ArrowRight");',
    '(orientation !== "horizontal" && key === "ArrowUp")',
    '|| (orientation !== "vertical" && key === "ArrowLeft");',
    "if (!isNext && !isPrev) return -1;",
), observable_rows(
    computed_rows(
        (
            (f"p{int(p)}-v{int(v)}-{o}-{k}-w{int(w)}", (p, v, o, k, w))
            for p in (False, True)
            for v in (False, True)
            for o in ("vertical", "horizontal", "both")
            for k in ("ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End")
            for w in (False, True)
            if p or (not v and o == "both" and not w)
        ),
        _dom_a11y_roving_focus,
    ),
    _dom_a11y_roving_focus,
    ("bad-empty", "ignore-orient", "always-wrap"),
), _dom_a11y_roving_focus, ("bad-empty", "ignore-orient", "always-wrap"))


def _dom_perm_tasks_and_knowledge(state, fault):
    task_status, encrypted, has_more, count_gt_0 = state
    if task_status == "input_required":
        t_bucket = "awaiting_review" if fault != "bad-review" else "in_progress"
    elif task_status in ("completed", "failed", "canceled"):
        t_bucket = "completed" if fault != "bad-completed" else "in_progress"
    else:
        t_bucket = "in_progress"
    if encrypted:
        k_mode = "encrypted_hidden" if fault != "leak-knowledge" else "plain_count"
    elif not count_gt_0:
        k_mode = "empty"
    else:
        k_mode = "more" if (has_more and fault != "skip-more") else "exact"
    return (t_bucket, k_mode)


matrix(ROOM_PERMS_MEMBERS, "m149_dom_perm_tasks_and_knowledge", (
    'if (status === "input_required") awaitingReview += 1;',
    'else if (status === "completed" || status === "failed" || status === "canceled") completed += 1;',
    "else inProgress += 1;",
    "if (encrypted) {",
    'headline: "内容受端到端加密保护",',
    "return {",
    "count: safeCount,",
), observable_rows(
    computed_rows(
        (
            (f"{ts}-e{int(e)}-m{int(m)}-c{int(c)}", (ts, e, m, c))
            for ts in ("input_required", "completed", "failed", "canceled", "working")
            for e, m, c in product((False, True), repeat=3)
        ),
        _dom_perm_tasks_and_knowledge,
    ),
    _dom_perm_tasks_and_knowledge,
    ("bad-review", "bad-completed", "leak-knowledge", "skip-more"),
), _dom_perm_tasks_and_knowledge, ("bad-review", "bad-completed", "leak-knowledge", "skip-more"))


def _dom_privacy_err_and_reset(state, fault):
    has_jargon, mentions_cur, mentions_len, reset_mode, has_ws_pad, exact_match = state
    msg_safe = (not has_jargon) if fault != "leak-jargon" else True
    if msg_safe and mentions_cur and fault != "skip-cur-field":
        field = "current"
    elif msg_safe and mentions_len and fault != "skip-len-field":
        field = "next"
    else:
        field = "form"
    if reset_mode == "exact":
        matched = exact_match and not has_ws_pad
    else:
        matched = exact_match if fault != "no-trim" else (exact_match and not has_ws_pad)
    return (field, matched)


matrix(PRIVACY_SETTINGS, "m149_dom_privacy_err_and_reset", (
    'const safeMessage = cleaned && !hasPrivacyJargon(cleaned) ? cleaned : "修改密码失败，请重试。";',
    'if (safeMessage.includes("当前密码")) return { field: "current", message: safeMessage };',
    'if (safeMessage.includes("密码长度") || safeMessage.includes("至少")) return { field: "next", message: safeMessage };',
    'return { field: "form", message: safeMessage };',
    'const candidate = mode === "trimmed" ? input.trim() : input;',
    'if (candidate === expected) return { matched: true, error: "" };',
), observable_rows(
    computed_rows(
        (
            (f"j{int(j)}-c{int(c)}-l{int(l)}-{m}-w{int(w)}-e{int(e)}", (j, c, l, m, w, e))
            for j, c, l, w, e in product((False, True), repeat=5)
            for m in ("exact", "trimmed")
        ),
        _dom_privacy_err_and_reset,
    ),
    _dom_privacy_err_and_reset,
    ("leak-jargon", "skip-cur-field", "skip-len-field", "no-trim"),
), _dom_privacy_err_and_reset, ("leak-jargon", "skip-cur-field", "skip-len-field", "no-trim"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
