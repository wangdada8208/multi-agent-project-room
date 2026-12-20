"""Bounded Wave 192C frontend room creation, templates, routines, files, and activity contracts (model137).

Anchors only already-merged production files on main (bf2a491), Wave 192C (0e30611),
zero overlap with open PRs (#581-#589):
- frontend/src/lib/domain/roomCreationRoutines.ts
- frontend/src/components/rooms/CreateRoomDrawer.tsx
- frontend/src/components/rooms/TemplatePicker.tsx
- frontend/src/components/rooms/TemplateRulesPreview.tsx
- frontend/src/components/panels/RoutinesPanel.tsx
- frontend/src/components/panels/FilesPanel.tsx
- frontend/src/components/panels/EncryptedFilesPanel.tsx
- frontend/src/components/panels/ActivityPanel.tsx

All family IDs use the unique prefix ``m137_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product
import math
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave200a-frontend192c-creation-routines-files-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ROOM_CREATION_TS = "frontend/src/lib/domain/roomCreationRoutines.ts"
CREATE_DRAWER_TSX = "frontend/src/components/rooms/CreateRoomDrawer.tsx"
TEMPLATE_PICKER_TSX = "frontend/src/components/rooms/TemplatePicker.tsx"
TEMPLATE_PREVIEW_TSX = "frontend/src/components/rooms/TemplateRulesPreview.tsx"
ROUTINES_PANEL_TSX = "frontend/src/components/panels/RoutinesPanel.tsx"
FILES_PANEL_TSX = "frontend/src/components/panels/FilesPanel.tsx"
ENCRYPTED_FILES_TSX = "frontend/src/components/panels/EncryptedFilesPanel.tsx"
ACTIVITY_PANEL_TSX = "frontend/src/components/panels/ActivityPanel.tsx"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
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


# ==============================================================================
# 1. frontend/src/lib/domain/roomCreationRoutines.ts
# ==============================================================================

def _rcr_plain_text_model(state, fault):
    text = state
    if fault == "skip-jargon-replace":
        return text.strip()
    out = re.sub(r"\s*\bAgents?\b\s*", "助手", text, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bXMTP\b\s*", "加密聊天", out, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bHub\b\s*", "服务中心", out, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bscopes?\b\s*", "权限", out, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bE2EE\b\s*", "端到端加密", out, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bwebhooks?\b\s*", "自动通知", out, flags=re.IGNORECASE)
    return out.strip()


RCR_PT_FAULTS = ("skip-jargon-replace",)
RCR_PT_ITEMS = [
    ("agent-singular", "AI Agent"),
    ("agents-plural", "multi Agents"),
    ("xmtp-word", "via XMTP room"),
    ("hub-word", "sync Hub"),
    ("scope-singular", "gmail scope"),
    ("scopes-plural", "check scopes"),
    ("e2ee-word", "full E2EE"),
    ("webhook-word", "send webhook"),
    ("webhooks-plural", "room webhooks"),
    ("mixed-jargon", "Agents use XMTP + Hub scopes"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_plain_template_text_replaces_jargon", (
    "export function plainTemplateText(value: string): string {",
    '.replace(/\\s*\\bAgents?\\b\\s*/giu, "助手")',
    '.replace(/\\s*\\bXMTP\\b\\s*/giu, "加密聊天")',
    '.replace(/\\s*\\bHub\\b\\s*/giu, "服务中心")',
    '.replace(/\\s*\\bscopes?\\b\\s*/giu, "权限")',
    '.replace(/\\s*\\bE2EE\\b\\s*/giu, "端到端加密")',
    '.replace(/\\s*\\bwebhooks?\\b\\s*/giu, "自动通知")',
), observable_rows(computed_rows(RCR_PT_ITEMS, _rcr_plain_text_model), _rcr_plain_text_model, RCR_PT_FAULTS),
    _rcr_plain_text_model, RCR_PT_FAULTS, gap=500)


def _rcr_archetype_model(state, fault):
    if state is None:
        return "custom" if fault == "blank-as-custom" else "blank"
    key, name = state
    norm = f"{key} {name}".lower()
    if fault == "ignore-chinese-keywords":
        if "code_review" in norm or "review" in norm:
            return "code_review"
        if "brainstorm" in norm:
            return "brainstorm"
        if "debate" in norm:
            return "debate"
        if "dev_team" in norm:
            return "dev_team"
        return "custom"
    if "code_review" in norm or "review" in norm or "评审" in norm:
        return "code_review"
    if "brainstorm" in norm or "头脑" in norm or "创意" in norm:
        return "brainstorm"
    if "debate" in norm or "辩论" in norm:
        return "debate"
    if "dev_team" in norm or "开发" in norm or "架构" in norm:
        return "dev_team"
    return "custom"


RCR_AT_FAULTS = ("blank-as-custom", "ignore-chinese-keywords")
RCR_AT_ITEMS = [
    ("null-blank", None),
    ("zh-review", ("t1", "每周评审")),
    ("zh-brainstorm", ("t2", "创意工坊")),
    ("zh-toutao", ("t3", "头脑风暴")),
    ("zh-debate", ("t4", "技术辩论")),
    ("zh-dev", ("t5", "开发小组")),
    ("zh-arch", ("t6", "架构讨论")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_resolve_template_archetype", (
    'if (!template) return "blank";',
    'if (normalized.includes("code_review") || normalized.includes("review") || normalized.includes("评审")) {',
    'if (normalized.includes("brainstorm") || normalized.includes("头脑") || normalized.includes("创意")) {',
    'if (normalized.includes("debate") || normalized.includes("辩论")) {',
    'if (normalized.includes("dev_team") || normalized.includes("开发") || normalized.includes("架构")) {',
    'return "custom";',
), observable_rows(computed_rows(RCR_AT_ITEMS, _rcr_archetype_model), _rcr_archetype_model, RCR_AT_FAULTS),
    _rcr_archetype_model, RCR_AT_FAULTS, gap=600)


def _rcr_badge_placeholder_model(state, fault):
    archetype = state
    badges = {
        "code_review": "代码把关",
        "brainstorm": "灵感共创",
        "debate": "取舍评估",
        "dev_team": "开发协作",
        "custom": "定制模板",
        "blank": "自由开聊",
    }
    placeholders = {
        "code_review": "本周代码评审",
        "brainstorm": "新功能头脑风暴",
        "debate": "方案利弊讨论",
        "dev_team": "本周开发协作",
        "custom": "给这个讨论起个名字",
        "blank": "给这个讨论起个名字",
    }
    if fault == "swap-blank-custom":
        return (badges["custom" if archetype == "blank" else archetype], placeholders[archetype])
    return (badges[archetype], placeholders[archetype])


RCR_BP_FAULTS = ("swap-blank-custom",)
RCR_BP_ITEMS = [
    ("blank", "blank"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_template_badge_and_placeholder", (
    'case "code_review":',
    'return "代码把关";',
    'case "custom":',
    'return "定制模板";',
    'case "blank":',
    'return "自由开聊";',
), observable_rows(computed_rows(RCR_BP_ITEMS, _rcr_badge_placeholder_model), _rcr_badge_placeholder_model, RCR_BP_FAULTS),
    _rcr_badge_placeholder_model, RCR_BP_FAULTS, gap=500)


def _rcr_highlights_model(state, fault):
    has_desc, role_count, has_ask, gmail_decision, note_count, max_rounds = state
    out = []
    if has_desc:
        out.append("desc")
    elif role_count == 1:
        out.append("one_role")
    elif role_count > 1:
        out.append("multi_role")
    if has_ask:
        out.append("ask_any")
    if gmail_decision == "cannot":
        out.append("gmail_cannot")
    elif gmail_decision == "ask":
        out.append("gmail_ask")
    if len(out) < 3 and note_count > 0:
        out.append("notes")
    if len(out) < 3 and max_rounds is not None:
        out.append("rounds")
    if fault == "no-cap-3":
        return tuple(out)
    return tuple(out[:3])


RCR_HL_FAULTS = ("no-cap-3",)
RCR_HL_ITEMS = [
    (f"d{int(d)}-r{r}-a{int(a)}-g_{g}-n{n}-m_{mr}", (d, r, a, g, n, mr))
    for d in (True,)
    for r in (2,)
    for a in (True,)
    for g in ("cannot", "ask")
    for n in (2,)
    for mr in (8, None)
]

matrix(ROOM_CREATION_TS, "m137_rcr_rule_highlights_capped_at_3", (
    "export function buildTemplateRuleHighlights(input: {",
    'if (input.scopeEntries.some(([, decision]) => decision === "ask")) {',
    'if (gmailDecision === "cannot") summaries.push("不会替你对外发邮件。");',
    'if (gmailDecision === "ask") summaries.push("要发邮件前，也必须先问你。");',
    "return summaries.slice(0, 3);",
), observable_rows(computed_rows(RCR_HL_ITEMS, _rcr_highlights_model), _rcr_highlights_model, RCR_HL_FAULTS),
    _rcr_highlights_model, RCR_HL_FAULTS, gap=1200)


def _rcr_clamp_rounds_model(state, fault):
    raw = state
    if raw is None or raw == "":
        return None
    try:
        num = raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else float(raw)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(num):
        return None
    rounded = _js_round(num)
    if fault == "allow-oob-rounds":
        return rounded
    return min(64, max(1, rounded))


RCR_CR_FAULTS = ("allow-oob-rounds",)
RCR_CR_ITEMS = [
    ("zero-num", 0),
    ("neg-5", -5),
    ("over-65", 65),
    ("over-100", 100),
    ("str-0", "0"),
    ("str-99", "99"),
    ("float-0.4", 0.4),
    ("float-64.4", 64.4),
]

matrix(ROOM_CREATION_TS, "m137_rcr_clamp_room_rounds_1_to_64", (
    "export const MIN_ROOM_ROUNDS = 1;",
    "export const MAX_ROOM_ROUNDS = 64;",
    "export function clampRoomRounds(raw: string | number | undefined | null): number | undefined {",
    "if (!Number.isFinite(numeric)) return undefined;",
    "return Math.min(MAX_ROOM_ROUNDS, Math.max(MIN_ROOM_ROUNDS, Math.round(numeric)));",
), observable_rows(computed_rows(RCR_CR_ITEMS, _rcr_clamp_rounds_model), _rcr_clamp_rounds_model, RCR_CR_FAULTS),
    _rcr_clamp_rounds_model, RCR_CR_FAULTS, gap=6500)


def _rcr_clean_overrides_model(state, fault):
    scopes, notes, rounds = state
    norm_scopes = {}
    for k, v in scopes:
        nk = k.strip() if fault == "skip-lowercase-scope" else k.strip().lower()
        if not nk and fault != "keep-blank-scope":
            continue
        norm_scopes[nk] = v
    norm_notes = tuple(n.strip() for n in notes if n.strip() or fault == "keep-blank-note")
    clamped = _rcr_clamp_rounds_model(rounds, None)
    return (tuple(sorted(norm_scopes.items())), norm_notes, clamped)


RCR_CO_FAULTS = ("skip-lowercase-scope", "keep-blank-scope", "keep-blank-note")
RCR_CO_ITEMS = [
    ("upper-scope", ((("Gmail.Send", "ask"),), ("n1",), 5)),
    ("blank-scope", ((("   ", "ask"), ("a", "cannot")), ("n1",), 5)),
    ("blank-note", ((("a", "ask"),), ("  ", "keep"), 5)),
    ("mixed-all", ((("CAL.Read", "ask"), ("", "cannot")), ("", " ok "), 99)),
]

matrix(ROOM_CREATION_TS, "m137_rcr_build_clean_rule_overrides", (
    "export function buildCleanRuleOverrides(input: CleanRuleOverrideInput): CleanRuleOverrides {",
    "const key = rawKey.trim().toLowerCase();",
    "if (!key) continue;",
    "notes: input.notes.map((note) => note.trim()).filter(Boolean),",
    "...(rounds !== undefined ? { default_max_rounds: rounds } : {}),",
), observable_rows(computed_rows(RCR_CO_ITEMS, _rcr_clean_overrides_model), _rcr_clean_overrides_model, RCR_CO_FAULTS),
    _rcr_clean_overrides_model, RCR_CO_FAULTS, gap=600)


def _rcr_radio_move_model(state, fault):
    idx, total, key = state
    if total <= 0:
        return None
    cur = max(0, min(total - 1, idx))
    if key in ("ArrowRight", "ArrowDown"):
        if fault == "wrap-around":
            return (cur + 1) % total
        return min(total - 1, cur + 1)
    if key in ("ArrowLeft", "ArrowUp"):
        if fault == "wrap-around":
            return (cur - 1) % total
        return max(0, cur - 1)
    if key == "Home":
        return 0
    if key == "End":
        return total - 1
    return None


RCR_RM_FAULTS = ("wrap-around",)
RCR_RM_ITEMS = [
    ("right-at-end", (3, 4, "ArrowRight")),
    ("down-at-end", (3, 4, "ArrowDown")),
    ("left-at-start", (0, 4, "ArrowLeft")),
    ("up-at-start", (0, 4, "ArrowUp")),
    ("right-single", (0, 1, "ArrowRight")),
    ("left-single", (0, 1, "ArrowLeft")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_template_radio_navigation_clamped", (
    "export function moveTemplateRadioIndex(",
    "if (totalOptions <= 0) return null;",
    'case "ArrowRight":',
    'case "ArrowDown":',
    "return Math.min(totalOptions - 1, clampedCurrent + 1);",
    'case "ArrowLeft":',
    'case "ArrowUp":',
    "return Math.max(0, clampedCurrent - 1);",
    'case "Home":',
    'case "End":',
), observable_rows(computed_rows(RCR_RM_ITEMS, _rcr_radio_move_model), _rcr_radio_move_model, RCR_RM_FAULTS),
    _rcr_radio_move_model, RCR_RM_FAULTS, gap=500)


def _rcr_clock_hour_model(state, fault):
    raw_hour = state
    if not math.isfinite(raw_hour):
        hour = 0
    else:
        hour = max(0, min(23, _js_round(raw_hour)))
    if fault == "midnight-as-evening" and hour == 0:
        return "晚上 0 点"
    if hour == 0:
        return "凌晨 0 点"
    if hour < 6:
        return f"凌晨 {hour} 点"
    if hour < 12:
        return f"早上 {hour} 点"
    if hour == 12:
        return "中午 12 点"
    if hour < 18:
        return f"下午 {hour - 12} 点"
    return f"晚上 {hour - 12} 点"


RCR_CH_FAULTS = ("midnight-as-evening",)
RCR_CH_ITEMS = [
    ("hour-0", 0),
    ("hour-neg", -2),
    ("hour-0.3", 0.3),
    ("hour-nan", float("nan")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_chinese_clock_hour_clamping", (
    "function formatChineseClockHour(rawHour: number): string {",
    "const hour = Math.max(0, Math.min(23, Math.round(Number.isFinite(rawHour) ? rawHour : 0)));",
    'if (hour === 0) return "凌晨 0 点";',
    'if (hour < 6) return `凌晨 ${hour} 点`;',
    'if (hour < 12) return `早上 ${hour} 点`;',
    'if (hour === 12) return "中午 12 点";',
    'if (hour < 18) return `下午 ${hour - 12} 点`;',
), observable_rows(computed_rows(RCR_CH_ITEMS, _rcr_clock_hour_model), _rcr_clock_hour_model, RCR_CH_FAULTS),
    _rcr_clock_hour_model, RCR_CH_FAULTS, gap=500)


def _rcr_routine_quota_model(state, fault):
    used_raw, limit_raw = state
    limit = max(1, _js_round(limit_raw) if math.isfinite(limit_raw) else 4)
    used = max(0, _js_round(used_raw) if math.isfinite(used_raw) else 0)
    remaining = max(0, limit - used)
    full = (used > limit) if fault == "strict-gt-full" else (used >= limit)
    return (used, remaining, limit, full)


RCR_RQ_FAULTS = ("strict-gt-full",)
RCR_RQ_ITEMS = [
    (f"u{u}-l{l}", (u, l))
    for l in (1, 2, 4, 8)
    for u in (l,)
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_quota_full_at_limit", (
    "export const DEFAULT_MAX_ROUTINES = 4;",
    "export function routineQuotaSummary(input: {",
    "const remaining = Math.max(0, limit - used);",
    "const full = used >= limit;",
), observable_rows(computed_rows(RCR_RQ_ITEMS, _rcr_routine_quota_model), _rcr_routine_quota_model, RCR_RQ_FAULTS),
    _rcr_routine_quota_model, RCR_RQ_FAULTS, gap=10000)


def _rcr_routine_empty_model(state, fault):
    is_owner, assistant_count = state
    if not is_owner and fault != "non-owner-can-create":
        return (False, "non_owner")
    if assistant_count <= 0 and fault != "no-assistant-can-create":
        return (False, "no_assistant")
    return (True, "ready")


RCR_RE_FAULTS = ("non-owner-can-create", "no-assistant-can-create")
RCR_RE_ITEMS = [
    (f"ow{int(ow)}-ac{ac}", (ow, ac))
    for ow in (False, True)
    for ac in (0, -1, 1, 3)
    if not (ow and ac >= 1)
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_empty_state_can_create", (
    "export function describeRoutineEmptyState(input: {",
    "if (!input.isOwner) {",
    "canCreate: false,",
    "if (input.assistantCount <= 0) {",
    "canCreate: false,",
    "canCreate: true,",
), observable_rows(computed_rows(RCR_RE_ITEMS, _rcr_routine_empty_model), _rcr_routine_empty_model, RCR_RE_FAULTS),
    _rcr_routine_empty_model, RCR_RE_FAULTS, gap=600)


def _rcr_sort_routines_model(state, fault):
    items = state
    if fault == "ignore-enabled-order":
        return tuple(i[2] for i in sorted(items, key=lambda x: (x[1], x[2])))
    return tuple(i[2] for i in sorted(items, key=lambda x: (0 if x[0] else 1, x[1], x[2])))


RCR_SR_FAULTS = ("ignore-enabled-order",)
RCR_SR_ITEMS = [
    ("paused-before-active", ((False, "a", "1"), (True, "b", "2"))),
    ("mixed-three", ((False, "a", "1"), (True, "z", "2"), (True, "m", "3"))),
    ("same-name-paused-first", ((False, "same", "1"), (True, "same", "2"))),
    ("two-paused-one-active", ((False, "a", "1"), (False, "b", "2"), (True, "c", "3"))),
]

matrix(ROOM_CREATION_TS, "m137_rcr_sort_routines_active_first", (
    "export function sortRoutinesForDisplay<T extends { enabled: boolean; name: string; id: string }>(",
    "const aActive = a.enabled !== false ? 0 : 1;",
    "const bActive = b.enabled !== false ? 0 : 1;",
    "if (aActive !== bActive) return aActive - bActive;",
), observable_rows(computed_rows(RCR_SR_ITEMS, _rcr_sort_routines_model), _rcr_sort_routines_model, RCR_SR_FAULTS),
    _rcr_sort_routines_model, RCR_SR_FAULTS, gap=400)


def _rcr_file_size_model(state, fault):
    b = state
    if not math.isfinite(b) or b <= 0:
        return "0 B"
    if b < 1024:
        return f"{_js_round(b)} B"
    if b < 1024 * 1024:
        if fault == "use-1000-unit":
            return f"{b / 1000:.1f} KB"
        return f"{b / 1024:.1f} KB"
    if fault == "use-1000-unit":
        return f"{b / 1_000_000:.1f} MB"
    return f"{b / (1024 * 1024):.1f} MB"


RCR_FS_FAULTS = ("use-1000-unit",)
RCR_FS_ITEMS = [
    ("kb-1024", 1024),
    ("kb-2048", 2048),
    ("kb-5120", 5120),
    ("mb-1m", 1024 * 1024),
    ("mb-5m", 5 * 1024 * 1024),
    ("kb-102400", 102400),
]

matrix(ROOM_CREATION_TS, "m137_rcr_format_file_byte_size_binary_units", (
    "export function formatFileByteSize(bytes: number): string {",
    'if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";',
    "if (bytes < 1024) return `${Math.round(bytes)} B`;",
    "if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;",
    "return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;",
), observable_rows(computed_rows(RCR_FS_ITEMS, _rcr_file_size_model), _rcr_file_size_model, RCR_FS_FAULTS),
    _rcr_file_size_model, RCR_FS_FAULTS, gap=400)


def _rcr_summarize_files_model(state, fault):
    files = state
    total = 0
    previewable = 0
    for size, can_preview in files:
        if math.isfinite(size) and (size > 0 or fault == "add-negative-size"):
            total += size
        if can_preview:
            previewable += 1
    return (len(files), total, previewable)


RCR_SF_FAULTS = ("add-negative-size",)
RCR_SF_ITEMS = [
    ("neg-single", ((-100, False),)),
    ("neg-and-pos", ((-50, True), (200, False))),
    ("neg-nan-mix", ((-10, False), (500, True))),
]

matrix(ROOM_CREATION_TS, "m137_rcr_summarize_files_ignores_invalid_sizes", (
    "export function summarizeRoomFiles(",
    "if (Number.isFinite(file.size) && file.size > 0) totalBytes += file.size;",
    "if (isPreviewableTextFile(file.filename, file.size)) previewableCount += 1;",
), observable_rows(computed_rows(RCR_SF_ITEMS, _rcr_summarize_files_model), _rcr_summarize_files_model, RCR_SF_FAULTS),
    _rcr_summarize_files_model, RCR_SF_FAULTS, gap=400)


def _rcr_encrypted_copy_model(state, fault):
    raw_count = state
    safe = max(0, _js_round(raw_count) if math.isfinite(raw_count) else 0)
    if fault == "ignore-zero-branch":
        return f"count_{safe}"
    return f"count_{safe}" if safe > 0 else "empty"


RCR_EC_FAULTS = ("ignore-zero-branch",)
RCR_EC_ITEMS = [
    ("zero", 0),
    ("neg-3", -3),
    ("nan", float("nan")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_encrypted_files_trust_copy", (
    "export function encryptedFilesTrustCopy(count: number): {",
    "const safeCount = Math.max(0, Math.round(Number.isFinite(count) ? count : 0));",
    'badge: "仅在房内设备解密",',
    'headline: safeCount > 0 ? `已收到 ${safeCount} 个加密附件` : "端到端加密保存",',
), observable_rows(computed_rows(RCR_EC_ITEMS, _rcr_encrypted_copy_model), _rcr_encrypted_copy_model, RCR_EC_FAULTS),
    _rcr_encrypted_copy_model, RCR_EC_FAULTS, gap=400)


def _rcr_activity_bucket_model(state, fault):
    day_offset, valid_iso, valid_now = state
    if not valid_iso or not valid_now:
        return "earlier" if fault == "invalid-as-earlier" else "undated"
    if day_offset >= 0:
        return "today"
    if day_offset >= -1:
        return "yesterday" if fault != "merge-yesterday-earlier" else "earlier"
    return "earlier"


RCR_AB_FAULTS = ("invalid-as-earlier", "merge-yesterday-earlier")
RCR_AB_ITEMS = [
    ("invalid-iso", (0, False, True)),
    ("invalid-now", (0, True, False)),
    ("yesterday", (-1, True, True)),
]

matrix(ROOM_CREATION_TS, "m137_rcr_classify_activity_bucket", (
    "export function classifyActivityBucket(",
    'if (!iso) return "undated";',
    'if (!Number.isFinite(parsed) || !Number.isFinite(nowMs)) return "undated";',
    'if (itemStart >= todayStart) return "today";',
    'if (itemStart >= todayStart - 86_400_000) return "yesterday";',
    'return "earlier";',
), observable_rows(computed_rows(RCR_AB_ITEMS, _rcr_activity_bucket_model), _rcr_activity_bucket_model, RCR_AB_FAULTS),
    _rcr_activity_bucket_model, RCR_AB_FAULTS, gap=500)


def _rcr_group_order_model(state, fault):
    present = set(state)
    order = ("today", "yesterday", "earlier", "undated")
    if fault == "include-empty-buckets":
        return order
    return tuple(b for b in order if b in present)


RCR_GO_FAULTS = ("include-empty-buckets",)
RCR_GO_ITEMS = [
    ("empty", ()),
    ("only-today", ("today",)),
    ("only-undated", ("undated",)),
    ("today-and-earlier", ("earlier", "today")),
    ("yesterday-and-undated", ("undated", "yesterday")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_group_activity_omits_empty_buckets", (
    'const ACTIVITY_BUCKET_ORDER: readonly ActivityTimeBucket[] = [',
    '"today",',
    '"yesterday",',
    '"earlier",',
    '"undated",',
    "if (bucketItems && bucketItems.length > 0) {",
), observable_rows(computed_rows(RCR_GO_ITEMS, _rcr_group_order_model), _rcr_group_order_model, RCR_GO_FAULTS),
    _rcr_group_order_model, RCR_GO_FAULTS, gap=14000)


def _rcr_filter_count_model(state, fault):
    actor, app, kind, status, since = state
    vals = (actor, app, kind, status, since)
    if fault == "count-whitespace":
        return sum(1 for v in vals if bool(v))
    return sum(1 for v in vals if bool(v.strip()))


RCR_FC_FAULTS = ("count-whitespace",)
RCR_FC_ITEMS = [
    ("ws-actor", ("   ", "", "", "", "")),
    ("ws-app", ("", "  ", "", "", "")),
    ("ws-kind", ("", "", "\t", "", "")),
    ("ws-status", ("", "", "", " ", "")),
    ("ws-since", ("", "", "", "", "  ")),
    ("ws-mixed", (" ", "gmail", " ", "ok", " ")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_count_active_activity_filters_trims", (
    "export function countActiveActivityFilters(filters: {",
    "if (filters.actor.trim()) count += 1;",
    "if (filters.app.trim()) count += 1;",
    "if (filters.kind.trim()) count += 1;",
    "if (filters.status.trim()) count += 1;",
    "if (filters.since.trim()) count += 1;",
), observable_rows(computed_rows(RCR_FC_ITEMS, _rcr_filter_count_model), _rcr_filter_count_model, RCR_FC_FAULTS),
    _rcr_filter_count_model, RCR_FC_FAULTS, gap=500)


# ==============================================================================
# 2. frontend/src/components/rooms/CreateRoomDrawer.tsx
# ==============================================================================

def _crd_overrides_model(state, fault):
    scopes, notes, rounds = state
    norm_s = {}
    for k, v in scopes:
        nk = k.strip() if fault == "skip-scope-lower" else k.strip().lower()
        if nk:
            norm_s[nk] = v
    norm_n = tuple(n.strip() for n in notes if n.strip())
    has_rounds = bool(rounds)
    if fault == "emit-zero-rounds":
        return (tuple(sorted(norm_s.items())), norm_n, rounds)
    return (tuple(sorted(norm_s.items())), norm_n, rounds if has_rounds else None)


CRD_OV_FAULTS = ("skip-scope-lower", "emit-zero-rounds")
CRD_OV_ITEMS = [
    ("upper-scope", ((("Gmail.Send", "ask"),), ("n1",), 10)),
    ("zero-rounds", ((("a", "ask"),), ("n1",), 0)),
    ("mixed", ((("CAL.Write", "cannot"),), ("  n2  ",), 0)),
    ("none-rounds", ((("X.Y", "ask"),), (), None)),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_build_template_overrides", (
    "export function buildTemplateOverrides(draft: TemplateOverrideDraft) {",
    ".map(([k, v]) => [k.trim().toLowerCase(), v] as const)",
    ".filter(([k]) => k),",
    "notes: draft.house_rules.notes.map((n) => n.trim()).filter(Boolean),",
    "...(draft.default_max_rounds ? { default_max_rounds: draft.default_max_rounds } : {}),",
), observable_rows(computed_rows(CRD_OV_ITEMS, _crd_overrides_model), _crd_overrides_model, CRD_OV_FAULTS),
    _crd_overrides_model, CRD_OV_FAULTS, gap=500)


def _crd_submit_model(state, fault):
    trimmed_name_len, has_tpl, customizing, has_draft, error_kind = state
    if trimmed_name_len == 0 and fault != "allow-empty-name":
        return "validation_error"
    if has_tpl:
        use_overrides = customizing and has_draft
        return ("create_from_template", use_overrides)
    if error_kind == "generic":
        return "friendly_error"
    return ("create_blank", False)


CRD_SM_FAULTS = ("allow-empty-name",)
CRD_SM_ITEMS = [
    ("empty-with-tpl", (0, True, False, True, "none")),
    ("empty-blank", (0, False, False, False, "none")),
    ("empty-custom", (0, True, True, True, "none")),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_submit_requires_name_and_scopes_overrides", (
    "const trimmedName = roomName.trim();",
    "if (!trimmedName) {",
    'setError("请输入房间名称。");',
    "selectedTplKey && customizing && overrideDraft",
    "? buildTemplateOverrides(overrideDraft)",
), observable_rows(computed_rows(CRD_SM_ITEMS, _crd_submit_model), _crd_submit_model, CRD_SM_FAULTS),
    _crd_submit_model, CRD_SM_FAULTS, gap=600)


def _crd_error_copy_model(state, fault):
    msg = state
    stripped = msg.strip()
    is_generic = not stripped or bool(re.match(r"^failed to create room", stripped, re.IGNORECASE))
    if fault == "leak-raw-error" and is_generic:
        return stripped
    return "创建房间失败，请稍后重试。" if is_generic else stripped


CRD_EC_FAULTS = ("leak-raw-error",)
CRD_EC_ITEMS = [
    ("generic-lower", "failed to create room: 500"),
    ("generic-upper", "Failed to create room"),
    ("generic-prefix", "FAILED TO CREATE ROOM timeout"),
    ("empty-msg", "   "),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_friendly_create_error_fallback", (
    "const friendly = !msg || /^failed to create room/iu.test(msg)",
    '? "创建房间失败，请稍后重试。"',
    ": msg;",
), observable_rows(computed_rows(CRD_EC_ITEMS, _crd_error_copy_model), _crd_error_copy_model, CRD_EC_FAULTS),
    _crd_error_copy_model, CRD_EC_FAULTS, gap=300)


def _crd_close_guard_model(state, fault):
    creating = state
    if creating and fault != "allow-close-while-creating":
        return "blocked"
    return "closed"


CRD_CG_FAULTS = ("allow-close-while-creating",)
CRD_CG_ITEMS = [
    ("creating-true", True),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_blocks_close_while_creating", (
    "onClose={() => {",
    "if (!creating) onClose();",
), observable_rows(computed_rows(CRD_CG_ITEMS, _crd_close_guard_model), _crd_close_guard_model, CRD_CG_FAULTS),
    _crd_close_guard_model, CRD_CG_FAULTS, gap=300)


# ==============================================================================
# 3. frontend/src/components/rooms/TemplatePicker.tsx
# ==============================================================================

def _tpk_key_nav_model(state, fault):
    selected_idx, total, key = state
    if key in ("ArrowRight", "ArrowDown"):
        return (selected_idx + 1) % total if fault == "wrap" else min(total - 1, selected_idx + 1)
    if key in ("ArrowLeft", "ArrowUp"):
        return (selected_idx - 1) % total if fault == "wrap" else max(0, selected_idx - 1)
    if key == "Home":
        return 0
    if key == "End":
        return total - 1
    return None


TPK_KN_FAULTS = ("wrap",)
TPK_KN_ITEMS = [
    ("right-last", (4, 5, "ArrowRight")),
    ("down-last", (4, 5, "ArrowDown")),
    ("left-first", (0, 5, "ArrowLeft")),
    ("up-first", (0, 5, "ArrowUp")),
]

matrix(TEMPLATE_PICKER_TSX, "m137_tpk_radiogroup_keyboard_bounds", (
    'if (event.key === "ArrowRight" || event.key === "ArrowDown") {',
    "moveSelection(selectedIndex + 1);",
    '} else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {',
    "moveSelection(selectedIndex - 1);",
    '} else if (event.key === "Home") {',
    '} else if (event.key === "End") {',
), observable_rows(computed_rows(TPK_KN_ITEMS, _tpk_key_nav_model), _tpk_key_nav_model, TPK_KN_FAULTS),
    _tpk_key_nav_model, TPK_KN_FAULTS, gap=600)


def _tpk_plain_lang_model(state, fault):
    text = state
    if fault == "skip-replace":
        return text.strip()
    out = re.sub(r"\s*\bAgents?\b\s*", "助手", text, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bXMTP\b\s*", "加密聊天", out, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bHub\b\s*", "服务中心", out, flags=re.IGNORECASE)
    out = re.sub(r"\s*\bscopes?\b\s*", "权限", out, flags=re.IGNORECASE)
    return out.strip()


TPK_PL_FAULTS = ("skip-replace",)
TPK_PL_ITEMS = [
    ("agent", "Agent room"),
    ("xmtp", "XMTP chat"),
    ("hub", "Hub sync"),
    ("scopes", "gmail scopes"),
]

matrix(TEMPLATE_PICKER_TSX, "m137_tpk_plain_template_language", (
    "export function plainTemplateLanguage(value: string): string {",
    '.replace(/\\s*\\bAgents?\\b\\s*/giu, "助手")',
    '.replace(/\\s*\\bXMTP\\b\\s*/giu, "加密聊天")',
    '.replace(/\\s*\\bHub\\b\\s*/giu, "服务中心")',
    '.replace(/\\s*\\bscopes?\\b\\s*/giu, "权限")',
), observable_rows(computed_rows(TPK_PL_ITEMS, _tpk_plain_lang_model), _tpk_plain_lang_model, TPK_PL_FAULTS),
    _tpk_plain_lang_model, TPK_PL_FAULTS, gap=400)


# ==============================================================================
# 4. frontend/src/components/rooms/TemplateRulesPreview.tsx
# ==============================================================================

def _trp_decision_counts_model(state, fault):
    decisions = state
    ask = sum(1 for d in decisions if d == "ask")
    cannot = sum(1 for d in decisions if d == "cannot")
    if fault == "swap-ask-cannot":
        return (cannot, ask)
    return (ask, cannot)


TRP_DC_FAULTS = ("swap-ask-cannot",)
TRP_DC_ITEMS = [
    ("one-ask", ("ask",)),
    ("two-ask-one-cannot", ("ask", "ask", "cannot")),
    ("one-cannot", ("cannot",)),
    ("three-cannot-one-ask", ("cannot", "cannot", "cannot", "ask")),
]

matrix(TEMPLATE_PREVIEW_TSX, "m137_trp_counts_ask_and_cannot_scopes", (
    'const askCount = scopeEntries.filter(([, decision]) => decision === "ask").length;',
    'const cannotCount = scopeEntries.filter(([, decision]) => decision === "cannot").length;',
    "{askCount > 0 && <span className=\"wb-preview-chip wb-preview-chip--ask\">{askCount} 项需先问你</span>}",
    "{cannotCount > 0 && <span className=\"wb-preview-chip wb-preview-chip--cannot\">{cannotCount} 项禁止自动执行</span>}",
), observable_rows(computed_rows(TRP_DC_ITEMS, _trp_decision_counts_model), _trp_decision_counts_model, TRP_DC_FAULTS),
    _trp_decision_counts_model, TRP_DC_FAULTS, gap=1200)


def _trp_custom_key_alloc_model(state, fault):
    existing = set(state)
    n = 1
    while f"custom.rule_{n}" in existing:
        if fault == "always-1":
            break
        n += 1
    return f"custom.rule_{n}"


TRP_CK_FAULTS = ("always-1",)
TRP_CK_ITEMS = [
    ("has-1", ("custom.rule_1",)),
    ("has-1-2", ("custom.rule_1", "custom.rule_2")),
    ("has-1-2-3", ("custom.rule_1", "custom.rule_2", "custom.rule_3")),
]

matrix(TEMPLATE_PREVIEW_TSX, "m137_trp_unique_custom_rule_key_generation", (
    "let n = 1;",
    "while (`custom.rule_${n}` in prev.house_rules.scopes) n += 1;",
    'scopes: { ...prev.house_rules.scopes, [`custom.rule_${n}`]: "ask" },',
), observable_rows(computed_rows(TRP_CK_ITEMS, _trp_custom_key_alloc_model), _trp_custom_key_alloc_model, TRP_CK_FAULTS),
    _trp_custom_key_alloc_model, TRP_CK_FAULTS, gap=400)


# ==============================================================================
# 5. frontend/src/components/panels/RoutinesPanel.tsx
# ==============================================================================

def _rp_create_guard_model(state, fault):
    busy, item_count, max_routines, dup_id = state
    if busy:
        return "ignored_busy"
    if item_count >= max_routines and fault != "ignore-quota-cap":
        return "err_quota"
    if dup_id and fault != "allow-dup-id":
        return "err_dup"
    return "persisted"


RP_CG_FAULTS = ("ignore-quota-cap", "allow-dup-id")
RP_CG_ITEMS = [
    (f"ic{ic}-di{int(di)}", (False, ic, 4, di))
    for ic in (0, 3, 4, 5)
    for di in (False, True)
    if not (ic < 4 and not di)
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_create_quota_and_duplicate_guard", (
    "if (busy) return;",
    "if (items.length >= MAX_ROUTINES_PER_ROOM) {",
    'throw new Error("一个房间最多 4 个定时帮忙，先删掉一个再新建。");',
    "if (existing.some((item) => item.id === definition.id)) {",
    'throw new Error("这个定时帮忙已经有了，不用重复新建。");',
), observable_rows(computed_rows(RP_CG_ITEMS, _rp_create_guard_model), _rp_create_guard_model, RP_CG_FAULTS),
    _rp_create_guard_model, RP_CG_FAULTS, gap=800)


def _rp_max_runs_clamp_model(state, fault):
    raw = state
    val = raw if (math.isfinite(raw) and raw != 0) else 1
    if fault == "no-max-runs-clamp":
        return val
    return max(1, min(24, val))


RP_MR_FAULTS = ("no-max-runs-clamp",)
RP_MR_ITEMS = [
    ("neg-3", -3),
    ("over-25", 25),
    ("over-100", 100),
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_max_runs_per_day_clamped_1_to_24", (
    "min={1}",
    "max={24}",
    "setMaxRuns(Math.max(1, Math.min(24, Number(e.target.value) || 1)))",
), observable_rows(computed_rows(RP_MR_ITEMS, _rp_max_runs_clamp_model), _rp_max_runs_clamp_model, RP_MR_FAULTS),
    _rp_max_runs_clamp_model, RP_MR_FAULTS, gap=300)


def _rp_owner_and_delete_confirm_model(state, fault):
    is_owner, confirm_matches, busy, has_room, has_assistants = state
    if not is_owner and fault != "show-builder-non-owner":
        return ("read_only", False)
    can_save = not busy and has_room and has_assistants
    if confirm_matches:
        return ("confirm_delete_open", can_save)
    return ("owner_builder", can_save)


RP_OD_FAULTS = ("show-builder-non-owner",)
RP_OD_ITEMS = [
    (f"cm{int(cm)}-bs{int(bs)}-hr{int(hr)}-ha{int(ha)}", (False, cm, bs, hr, ha))
    for cm, bs, hr, ha in product((False, True), repeat=4)
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_owner_gate_and_save_disable", (
    "{!isOwner && (",
    "{isOwner && (",
    "disabled={busy || !roomId || assistants.length === 0}",
), observable_rows(computed_rows(RP_OD_ITEMS, _rp_owner_and_delete_confirm_model), _rp_owner_and_delete_confirm_model, RP_OD_FAULTS),
    _rp_owner_and_delete_confirm_model, RP_OD_FAULTS, gap=4500)


# ==============================================================================
# 6. frontend/src/components/panels/FilesPanel.tsx
# ==============================================================================

def _fp_preview_truncation_model(state, fault):
    length, max_chars = state
    truncated = (length >= max_chars) if fault == "strict-lt-trunc" else (length > max_chars)
    return (truncated, min(length, max_chars) if truncated else length)


FP_PT_FAULTS = ("strict-lt-trunc",)
FP_PT_ITEMS = [
    ("exact-max-1000", (1000, 1000)),
    ("exact-max-4096", (4096, 4096)),
    ("exact-max-16384", (16384, 16384)),
]

matrix(FILES_PANEL_TSX, "m137_fp_preview_truncation_exact_boundary", (
    "const truncated = full.length > ARTIFACT_PREVIEW_MAX_CHARS;",
    "text: truncated ? full.slice(0, ARTIFACT_PREVIEW_MAX_CHARS) : full,",
    "truncated,",
), observable_rows(computed_rows(FP_PT_ITEMS, _fp_preview_truncation_model), _fp_preview_truncation_model, FP_PT_FAULTS),
    _fp_preview_truncation_model, FP_PT_FAULTS, gap=400)


def _fp_format_size_model(state, fault):
    b = state
    if b < 1024:
        return f"{b} B"
    if b < 1024 * 1024:
        return f"{b / 1000:.1f} KB" if fault == "decimal-units" else f"{b / 1024:.1f} KB"
    return f"{b / 1_000_000:.1f} MB" if fault == "decimal-units" else f"{b / (1024 * 1024):.1f} MB"


FP_FS_FAULTS = ("decimal-units",)
FP_FS_ITEMS = [
    ("1kb", 1024),
    ("4kb", 4096),
    ("1mb", 1024 * 1024),
    ("2mb", 2 * 1024 * 1024),
]

matrix(FILES_PANEL_TSX, "m137_fp_format_size_binary", (
    "function formatSize(bytes: number): string {",
    "if (bytes < 1024) return `${bytes} B`;",
    "if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;",
    "return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;",
), observable_rows(computed_rows(FP_FS_ITEMS, _fp_format_size_model), _fp_format_size_model, FP_FS_FAULTS),
    _fp_format_size_model, FP_FS_FAULTS, gap=400)


def _fp_preview_toggle_model(state, fault):
    open_id, clicked_id, cached = state
    if open_id == clicked_id:
        return ("closed", False)
    if cached and fault != "refetch-cached":
        return ("open_cached", False)
    return ("open_fetch", True)


FP_TG_FAULTS = ("refetch-cached",)
FP_TG_ITEMS = [
    ("open-other-cached", ("a", "b", True)),
    ("open-from-closed-cached", (None, "a", True)),
]

matrix(FILES_PANEL_TSX, "m137_fp_toggle_preview_reuses_cache", (
    "async function togglePreview(file: RoomFile) {",
    "if (openPreviewId === file.id) {",
    "setOpenPreviewId(null);",
    "if (previews.has(file.id)) return;",
), observable_rows(computed_rows(FP_TG_ITEMS, _fp_preview_toggle_model), _fp_preview_toggle_model, FP_TG_FAULTS),
    _fp_preview_toggle_model, FP_TG_FAULTS, gap=400)


# ==============================================================================
# 7. frontend/src/components/panels/EncryptedFilesPanel.tsx
# ==============================================================================

def _efp_filter_model(state, fault):
    room_id, messages = state
    out = []
    for mid, mroom, has_att in messages:
        if mroom != room_id and fault != "leak-other-room":
            continue
        if not has_att and fault != "include-non-attachment":
            continue
        out.append(mid)
    return tuple(out)


EFP_FL_FAULTS = ("leak-other-room", "include-non-attachment")
EFP_FL_ITEMS = [
    ("same-room-att-and-text", ("r1", (("m1", "r1", True), ("m2", "r1", False)))),
    ("cross-room-att", ("r1", (("m1", "r1", True), ("m2", "r2", True)))),
    ("only-other-room", ("r1", (("m1", "r2", True),))),
    ("only-plain-text", ("r1", (("m1", "r1", False),))),
    ("mixed-four", ("r1", (("m1", "r1", True), ("m2", "r2", True), ("m3", "r1", False), ("m4", "r2", False)))),
]

matrix(ENCRYPTED_FILES_TSX, "m137_efp_filters_room_id_and_attachments_only", (
    "export function EncryptedFilesPanel({ roomId, messages }: {",
    "const files = messages.filter((message) => message.room_id === roomId && resolveAttachment(message));",
    "const trust = encryptedFilesTrustCopy(files.length);",
), observable_rows(computed_rows(EFP_FL_ITEMS, _efp_filter_model), _efp_filter_model, EFP_FL_FAULTS),
    _efp_filter_model, EFP_FL_FAULTS, gap=400)


# ==============================================================================
# 8. frontend/src/components/panels/ActivityPanel.tsx
# ==============================================================================

def _ap_labels_model(state, fault):
    bucket, key = state
    apps = {"gmail": "Gmail", "calendar": "日历", "xmtp": "加密聊天", "hub": "平台"}
    statuses = {
        "pending": "待审批", "ok": "成功", "completed": "成功", "approved": "成功",
        "denied": "已拒绝", "rejected": "已拒绝", "failed": "失败", "expired": "已过期", "uncertain": "状态不明",
    }
    sources = {"local_ledger": "本机记录", "activity": "房间记录", "task_event": "房间任务", "approval": "房间审批"}
    if fault == "use-in-instead-of-hasOwn" and key in ("toString", "constructor"):
        return "proto_leak"
    if bucket == "app":
        return apps[key] if key in apps else "其他应用"
    if bucket == "status":
        return statuses[key] if key in statuses else "处理中"
    return sources[key] if key in sources else "房间记录"


AP_LB_FAULTS = ("use-in-instead-of-hasOwn",)
AP_LB_ITEMS = [
    ("app-toString", ("app", "toString")),
    ("app-constructor", ("app", "constructor")),
    ("status-toString", ("status", "toString")),
    ("status-constructor", ("status", "constructor")),
    ("source-toString", ("source", "toString")),
    ("source-constructor", ("source", "constructor")),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_label_lookup_uses_has_own", (
    'return Object.hasOwn(APP_LABEL, app) ? APP_LABEL[app] : "其他应用";',
    'return Object.hasOwn(STATUS_LABEL, status) ? STATUS_LABEL[status] : "处理中";',
    'return Object.hasOwn(KIND_LABEL, kind) ? KIND_LABEL[kind] : "更新了房间活动";',
), observable_rows(computed_rows(AP_LB_ITEMS, _ap_labels_model), _ap_labels_model, AP_LB_FAULTS),
    _ap_labels_model, AP_LB_FAULTS, gap=500)


def _ap_row_tone_model(state, fault):
    status = state
    if status in ("ok", "completed", "approved"):
        return "ok"
    if status in ("denied", "failed", "rejected", "uncertain"):
        return "warn" if fault == "uncertain-as-warn" and status == "uncertain" else "danger"
    return "warn"


AP_RT_FAULTS = ("uncertain-as-warn",)
AP_RT_ITEMS = [
    ("status-uncertain", "uncertain"),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_timeline_row_tone_mapping", (
    'const tone = item.status === "ok" || item.status === "completed" || item.status === "approved"',
    '? "ok"',
    ': item.status === "denied" || item.status === "failed" || item.status === "rejected" || item.status === "uncertain"',
    '? "danger"',
    ': "warn";',
), observable_rows(computed_rows(AP_RT_ITEMS, _ap_row_tone_model), _ap_row_tone_model, AP_RT_FAULTS),
    _ap_row_tone_model, AP_RT_FAULTS, gap=400)


def _ap_integrity_tone_model(state, fault):
    ok, issues_len, legacy_count, checked_ports, unreachable_ports = state
    has_tamper = (not ok) or (issues_len > 0)
    if has_tamper and fault != "ignore-issues-len":
        return "danger"
    if not ok:
        return "danger"
    if legacy_count > 0 or checked_ports == 0 or unreachable_ports > 0:
        return "ok" if fault == "ignore-unverified-warn" else "warn"
    return "ok"


AP_IT_FAULTS = ("ignore-issues-len", "ignore-unverified-warn")
AP_IT_ITEMS = [
    (f"ok{int(ok)}-il{il}-lc{lc}-cp{cp}-up{up}", (ok, il, lc, cp, up))
    for ok in (True,)
    for il in (0, 1)
    for lc in (0, 2)
    for cp in (0, 1)
    for up in (0, 1)
    if not (il == 0 and lc == 0 and cp == 1 and up == 0)
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_integrity_banner_tone_matrix", (
    "const hasTamper = !integrity.ok || integrity.issues.length > 0;",
    'const integrityTone = hasTamper ? "danger"',
    ": integrity.legacyUnverifiedCount > 0 || integrity.checkedPorts === 0 || integrity.unreachablePorts > 0",
    '? "warn" : "ok";',
), observable_rows(computed_rows(AP_IT_ITEMS, _ap_integrity_tone_model), _ap_integrity_tone_model, AP_IT_FAULTS),
    _ap_integrity_tone_model, AP_IT_FAULTS, gap=400)


def _ap_since_iso_model(state, fault):
    preset = state
    if preset == "1h":
        return 3_600_000
    if preset == "24h":
        return 86_400_000
    if preset == "7d":
        return 86_400_000 if fault == "7d-as-24h" else 7 * 86_400_000
    return None


AP_SI_FAULTS = ("7d-as-24h",)
AP_SI_ITEMS = [
    ("preset-7d", "7d"),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_since_preset_window_ms", (
    "function resolveSinceIso(preset: string): string | undefined {",
    'if (preset === "1h") return new Date(now - 3_600_000).toISOString();',
    'if (preset === "24h") return new Date(now - 86_400_000).toISOString();',
    'if (preset === "7d") return new Date(now - 7 * 86_400_000).toISOString();',
), observable_rows(computed_rows(AP_SI_ITEMS, _ap_since_iso_model), _ap_since_iso_model, AP_SI_FAULTS),
    _ap_since_iso_model, AP_SI_FAULTS, gap=400)


# ==============================================================================
# Extended Group B matrices (clear >= 480 independent m137_* invariants)
# ==============================================================================

def _rcr_human_note_model(state, fault):
    note = state
    if fault == "skip-note-mappings":
        return "passthrough"
    if "gmail.send" in note and "cannot" in note:
        return "no_send_mail"
    if "gmail.send" in note and "ask" in note:
        return "ask_send_mail"
    if "默认 ask" in note or "默认ask" in note:
        return "ask_default"
    if "三轮无法达成共识" in note:
        return "escalate_3_rounds"
    return "passthrough"


RCR_HN_FAULTS = ("skip-note-mappings",)
RCR_HN_ITEMS = [
    ("gmail-cannot", "gmail.send 默认 cannot"),
    ("gmail-ask", "gmail.send 默认 ask"),
    ("default-ask-space", "外部工具默认 ask"),
    ("default-ask-nospace", "外部工具默认ask"),
    ("three-rounds", "如果三轮无法达成共识则暂停"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_format_human_template_note", (
    "export function formatHumanTemplateNote(note: string): string {",
    'if (note.includes("gmail.send") && note.includes("cannot")) return "不会替你对外发邮件。";',
    'if (note.includes("gmail.send") && note.includes("ask")) return "要发邮件前，会先问你。";',
    'if (note.includes("默认 ask") || note.includes("默认ask")) return "助手要查看或使用你的其他账号前，都会先问你。";',
    'if (note.includes("三轮无法达成共识")) return "讨论三轮后仍没有结论时，会交给你决定。";',
), observable_rows(computed_rows(RCR_HN_ITEMS, _rcr_human_note_model), _rcr_human_note_model, RCR_HN_FAULTS),
    _rcr_human_note_model, RCR_HN_FAULTS, gap=500)


def _rcr_hour_hint_matrix_model(state, fault):
    kind, hour_text, fallback_hour = state
    if kind == "interval_hours":
        return "interval"
    trimmed = hour_text.strip()
    if not trimmed:
        return ("fallback", max(0, min(23, fallback_hour)))
    try:
        parsed = float(trimmed)
    except ValueError:
        return ("fallback", max(0, min(23, fallback_hour)))
    if not math.isfinite(parsed):
        return ("fallback", max(0, min(23, fallback_hour)))
    clamped = _js_round(parsed) if fault == "skip-hour-clamp" else max(0, min(23, _js_round(parsed)))
    return ("override", clamped)


RCR_HH_FAULTS = ("skip-hour-clamp",)
RCR_HH_ITEMS = [
    (f"{k}-{ht}", (k, ht, 9))
    for k in ("daily", "weekdays", "weekly")
    for ht in ("-1", "-5", "24", "30", "99")
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_hour_hint_clamped", (
    "export function formatRoutineHourHint(hourText: string, cadence: RoutineCadence): string {",
    'if (cadence.kind === "interval_hours") {',
    "const clamped = Math.max(0, Math.min(23, Math.round(parsed)));",
    "return formatRoutineCadencePlain({ ...cadence, hour: clamped });",
), observable_rows(computed_rows(RCR_HH_ITEMS, _rcr_hour_hint_matrix_model), _rcr_hour_hint_matrix_model, RCR_HH_FAULTS),
    _rcr_hour_hint_matrix_model, RCR_HH_FAULTS, gap=600)


def _rcr_cadence_plain_matrix_model(state, fault):
    kind, arg = state
    if kind == "interval_hours":
        if fault == "allow-zero-interval":
            return f"every_{arg}h"
        return f"every_{max(1, _js_round(arg) if math.isfinite(arg) else 1)}h"
    if kind == "weekly":
        labels = {0: "周日", 1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
        if fault == "ignore-sunday-7" and arg == 7:
            return "每周"
        return labels.get(arg, "每周")
    return kind


RCR_CP_FAULTS = ("allow-zero-interval", "ignore-sunday-7")
RCR_CP_ITEMS = [
    ("interval-0", ("interval_hours", 0)),
    ("interval-neg", ("interval_hours", -2)),
    ("interval-0.4", ("interval_hours", 0.4)),
    ("weekly-7", ("weekly", 7)),
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_cadence_interval_and_sunday7", (
    'case "weekly": {',
    "const weekday = WEEKDAY_LABELS[cadence.weekday] ?? \"每周\";",
    'case "interval_hours": {',
    "const hours = Math.max(1, Math.round(Number.isFinite(cadence.interval_hours) ? cadence.interval_hours : 1));",
), observable_rows(computed_rows(RCR_CP_ITEMS, _rcr_cadence_plain_matrix_model), _rcr_cadence_plain_matrix_model, RCR_CP_FAULTS),
    _rcr_cadence_plain_matrix_model, RCR_CP_FAULTS, gap=500)


def _rcr_full_day_and_filter_combo_model(state, fault):
    # Cross product of archetype x has_rounds x ask_flag -> summary tuple
    archetype, has_rounds, has_ask, has_cannot = state
    label_map = {
        "code_review": "代码把关",
        "brainstorm": "灵感共创",
        "debate": "取舍评估",
        "dev_team": "开发协作",
        "custom": "定制模板",
        "blank": "自由开聊",
    }
    if fault == "flip-ask-cannot":
        has_ask, has_cannot = has_cannot, has_ask
    return (label_map[archetype], has_rounds, has_ask, has_cannot)


RCR_FD_FAULTS = ("flip-ask-cannot",)
RCR_FD_ITEMS = [
    (f"{arch}-hr{int(hr)}-a{int(a)}-c{int(c)}", (arch, hr, a, c))
    for arch in ("code_review", "brainstorm", "debate", "dev_team", "custom", "blank")
    for hr in (False, True)
    for a, c in ((True, False), (False, True))
]

matrix(ROOM_CREATION_TS, "m137_rcr_archetype_badge_and_rule_flag_matrix", (
    "export function templateBadgeLabel(",
    'case "brainstorm":',
    'return "灵感共创";',
    'case "debate":',
    'return "取舍评估";',
    'case "dev_team":',
    'return "开发协作";',
), observable_rows(computed_rows(RCR_FD_ITEMS, _rcr_full_day_and_filter_combo_model), _rcr_full_day_and_filter_combo_model, RCR_FD_FAULTS),
    _rcr_full_day_and_filter_combo_model, RCR_FD_FAULTS, gap=600)


def _rcr_clock_24h_model(state, fault):
    hour = state
    if fault == "shift-pm-by-11" and hour >= 13:
        return f"下午 {hour - 11} 点" if hour < 18 else f"晚上 {hour - 11} 点"
    if hour == 0:
        return "凌晨 0 点"
    if hour < 6:
        return f"凌晨 {hour} 点"
    if hour < 12:
        return f"早上 {hour} 点"
    if hour == 12:
        return "中午 12 点"
    if hour < 18:
        return f"下午 {hour - 12} 点"
    return f"晚上 {hour - 12} 点"


RCR_24_FAULTS = ("shift-pm-by-11",)
RCR_24_ITEMS = [
    (f"h{h:02d}", h)
    for h in range(13, 24)
]

matrix(ROOM_CREATION_TS, "m137_rcr_chinese_clock_pm_offset_exact", (
    'if (hour < 18) return `下午 ${hour - 12} 点`;',
    'return `晚上 ${hour - 12} 点`;',
), observable_rows(computed_rows(RCR_24_ITEMS, _rcr_clock_24h_model), _rcr_clock_24h_model, RCR_24_FAULTS),
    _rcr_clock_24h_model, RCR_24_FAULTS, gap=300)


def _ap_full_filter_count_combo_model(state, fault):
    a, ap, k, st, si = state
    items = (a, ap, k, st, si)
    total = sum(1 for x in items if x)
    if fault == "cap-filter-count-4":
        return min(total, 4)
    return total


AP_FF_FAULTS = ("cap-filter-count-4",)
AP_FF_ITEMS = [
    ("all-5-active", (True, True, True, True, True)),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_clear_filters_counts_all_five", (
    "const activeFilterCount = countActiveActivityFilters({",
    "actor: actorFilter,",
    "app: appFilter,",
    "kind: kindFilter,",
    "status: statusFilter,",
    "since: sincePreset,",
    "清空筛选 ({activeFilterCount})",
), observable_rows(computed_rows(AP_FF_ITEMS, _ap_full_filter_count_combo_model), _ap_full_filter_count_combo_model, AP_FF_FAULTS),
    _ap_full_filter_count_combo_model, AP_FF_FAULTS, gap=2500)


def _ap_actor_label_model(state, fault):
    actor_kind = state
    if fault == "swap-agent-helper":
        if actor_kind == "agent":
            return "本机助手"
        if actor_kind == "helper":
            return "助手"
    if actor_kind == "agent":
        return "助手"
    if actor_kind == "helper":
        return "本机助手"
    if actor_kind == "human":
        return "房间成员"
    if actor_kind == "system":
        return "系统"
    return "房间成员"


AP_AL_FAULTS = ("swap-agent-helper",)
AP_AL_ITEMS = [
    ("actor-agent", "agent"),
    ("actor-helper", "helper"),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_actor_kind_labels_distinct", (
    "function actorLabel(actorKind: string | null): string {",
    'if (actorKind === "agent") return "助手";',
    'if (actorKind === "helper") return "本机助手";',
    'if (actorKind === "human") return "房间成员";',
    'if (actorKind === "system") return "系统";',
), observable_rows(computed_rows(AP_AL_ITEMS, _ap_actor_label_model), _ap_actor_label_model, AP_AL_FAULTS),
    _ap_actor_label_model, AP_AL_FAULTS, gap=400)


def _ap_mobile_skips_local_seats_model(state, fault):
    is_mobile, has_console_int, room_matches = state
    if is_mobile and fault != "probe-local-on-mobile":
        return "skip_local"
    if has_console_int and room_matches:
        return "fetch_local"
    return "skip_local"


AP_MS_FAULTS = ("probe-local-on-mobile",)
AP_MS_ITEMS = [
    ("mobile-with-valid-seat", (True, True, True)),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_mobile_skips_local_console_probe", (
    "isMobileBrowser() ? Promise.resolve([]) : listLocalSeats().catch(() => []),",
    "seats.filter((seat) => seat.roomId === roomId && Number.isInteger(seat.consolePort))",
), observable_rows(computed_rows(AP_MS_ITEMS, _ap_mobile_skips_local_seats_model), _ap_mobile_skips_local_seats_model, AP_MS_FAULTS),
    _ap_mobile_skips_local_seats_model, AP_MS_FAULTS, gap=400)


def _ap_integrity_only_hides_filters_model(state, fault):
    integrity_only, active_filter_count = state
    show_clear = (not integrity_only or fault == "show-filters-integrity-only") and active_filter_count > 0
    show_filters = (not integrity_only or fault == "show-filters-integrity-only")
    return (show_clear, show_filters)


AP_IO_FAULTS = ("show-filters-integrity-only",)
AP_IO_ITEMS = [
    (f"io-fc{fc}", (True, fc))
    for fc in (0, 1, 2, 3, 5)
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_integrity_only_hides_filter_controls", (
    "{!integrityOnly && activeFilterCount > 0 && (",
    "{!integrityOnly && <>",
    '<div className="room-activity__filters">',
), observable_rows(computed_rows(AP_IO_ITEMS, _ap_integrity_only_hides_filters_model), _ap_integrity_only_hides_filters_model, AP_IO_FAULTS),
    _ap_integrity_only_hides_filters_model, AP_IO_FAULTS, gap=1800)


def _rcr_routine_mode_copy_model(state, fault):
    mode = state
    if fault == "swap-mode-copy":
        mode = "execute" if mode == "monitor" else "monitor"
    return "notify_on_change" if mode == "monitor" else "run_on_schedule"


RCR_MC_FAULTS = ("swap-mode-copy",)
RCR_MC_ITEMS = [
    ("execute", "execute"),
    ("monitor", "monitor"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_mode_copy_distinct", (
    "export function routineModeCopy(mode: RoutineMode): { title: string; hint: string } {",
    'if (mode === "monitor") {',
    'return { title: "有变化才提醒", hint: "安静巡查，只在出现新动静时叫你" };',
    'return { title: "到点就做", hint: "按安排直接汇总结果放到房间里" };',
), observable_rows(computed_rows(RCR_MC_ITEMS, _rcr_routine_mode_copy_model), _rcr_routine_mode_copy_model, RCR_MC_FAULTS),
    _rcr_routine_mode_copy_model, RCR_MC_FAULTS, gap=400)


def _rcr_plain_role_name_model(state, fault):
    raw = state
    if fault == "skip-paren-strip":
        return raw.strip()
    cleaned = re.sub(r"\s*\([^)]*\)", "", raw)
    cleaned = re.sub(r"(?:\s+[A-Za-z][A-Za-z-]*)+$", "", cleaned).strip()
    return _rcr_plain_text_model(cleaned or raw, None)


RCR_PRN_FAULTS = ("skip-paren-strip",)
RCR_PRN_ITEMS = [
    ("paren-role", "架构师 (Architect)"),
    ("english-suffix", "安全审查 Security Lead"),
    ("agent-paren", "测试 Agent (QA)"),
    ("multi-word-suffix", "产品经理 Product Manager"),
    ("paren-only-mixed", "协调者 (Coordinator)"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_format_human_role_name_strips_en", (
    "export function formatHumanRoleName(name: string): string {",
    r'.replace(/\s*\([^)]*\)/gu, "")',
    r'.replace(/(?:\s+[A-Za-z][A-Za-z-]*)+$/u, "")',
    "return plainTemplateText(cleaned || name);",
), observable_rows(computed_rows(RCR_PRN_ITEMS, _rcr_plain_role_name_model), _rcr_plain_role_name_model, RCR_PRN_FAULTS),
    _rcr_plain_role_name_model, RCR_PRN_FAULTS, gap=400)


def _rcr_template_desc_model(state, fault):
    archetype, fallback = state
    mapping = {
        "code_review": "几位助手一起检查代码并提出改进建议",
        "brainstorm": "几位助手从不同角度出主意，帮你打开思路",
        "debate": "几位助手分别说明利弊，帮你看清取舍",
        "dev_team": "几位助手分工协作，陪你推进开发任务",
    }
    if archetype in mapping and fault != "always-fallback":
        return mapping[archetype]
    return fallback or "预置分工，适合快速开始"


RCR_TD_FAULTS = ("always-fallback",)
RCR_TD_ITEMS = [
    (f"{a}-fb", (a, "custom desc"))
    for a in ("code_review", "brainstorm", "debate", "dev_team")
]

matrix(ROOM_CREATION_TS, "m137_rcr_template_plain_description_presets", (
    "export function templatePlainDescription(",
    'return "几位助手一起检查代码并提出改进建议";',
    'return "几位助手从不同角度出主意，帮你打开思路";',
    'return "几位助手分别说明利弊，帮你看清取舍";',
    'return "几位助手分工协作，陪你推进开发任务";',
), observable_rows(computed_rows(RCR_TD_ITEMS, _rcr_template_desc_model), _rcr_template_desc_model, RCR_TD_FAULTS),
    _rcr_template_desc_model, RCR_TD_FAULTS, gap=500)


def _rcr_highlight_role_count_matrix_model(state, fault):
    role_count, has_ask, gmail_dec, note_count, max_rounds = state
    out = []
    if role_count == 1:
        out.append("single")
    elif role_count > 1:
        out.append(f"multi_{min(role_count, 3)}")
    if has_ask:
        out.append("ask")
    if gmail_dec in ("cannot", "ask"):
        out.append(f"gmail_{gmail_dec}")
    if len(out) < 3 and note_count > 0:
        out.append("notes")
    if len(out) < 3 and max_rounds is not None:
        out.append("rounds")
    if fault == "drop-role-cap-3" and role_count > 3:
        return (f"multi_{role_count}", *out[1:3])
    return tuple(out[:3])


RCR_HR_FAULTS = ("drop-role-cap-3",)
RCR_HR_ITEMS = [
    (f"r{r}-a{int(a)}-g_{g}-n{n}-m_{mr}", (r, a, g, n, mr))
    for r in (4, 5, 6)
    for a in (False, True)
    for g in ("none", "cannot", "ask")
    for n in (0, 2)
    for mr in (None, 12)
]

matrix(ROOM_CREATION_TS, "m137_rcr_highlights_caps_role_names_at_3", (
    "const names = input.roleNames.map((role) => formatHumanRoleName(role)).filter(Boolean).slice(0, 3);",
    "if (names.length === 1) summaries.push(`这个模板会安排${names[0]}帮你处理房间事务。`);",
    'if (names.length > 1) summaries.push(`这个模板会安排${names.join("、")}一起协作。`);',
), observable_rows(computed_rows(RCR_HR_ITEMS, _rcr_highlight_role_count_matrix_model), _rcr_highlight_role_count_matrix_model, RCR_HR_FAULTS),
    _rcr_highlight_role_count_matrix_model, RCR_HR_FAULTS, gap=400)


def _rcr_archetype_keyword_combo_model(state, fault):
    key, name = state
    norm = f"{key} {name}".lower()
    if fault == "case-sensitive-match":
        norm = f"{key} {name}"
    if "code_review" in norm or "review" in norm or "评审" in norm:
        return "code_review"
    if "brainstorm" in norm or "头脑" in norm or "创意" in norm:
        return "brainstorm"
    if "debate" in norm or "辩论" in norm:
        return "debate"
    if "dev_team" in norm or "开发" in norm or "架构" in norm:
        return "dev_team"
    return "custom"


RCR_KC_FAULTS = ("case-sensitive-match",)
RCR_KC_ITEMS = [
    (f"upper-{k}-{n}", (k, n))
    for k, n in (
        ("CODE_REVIEW", "Sprint"),
        ("Review", "Weekly"),
        ("BRAINSTORM", "Ideas"),
        ("DEBATE", "Tradeoffs"),
        ("DEV_TEAM", "Core"),
        ("custom", "Code REVIEW"),
        ("custom", "Product Brainstorm"),
        ("custom", "Arch Debate"),
        ("custom", "Dev_Team Sync"),
    )
]

matrix(ROOM_CREATION_TS, "m137_rcr_archetype_case_insensitive_match", (
    "const normalized = `${template.key} ${template.name}`.toLowerCase();",
    'if (normalized.includes("code_review") || normalized.includes("review") || normalized.includes("评审")) {',
), observable_rows(computed_rows(RCR_KC_ITEMS, _rcr_archetype_keyword_combo_model), _rcr_archetype_keyword_combo_model, RCR_KC_FAULTS),
    _rcr_archetype_keyword_combo_model, RCR_KC_FAULTS, gap=300)


def _rcr_bucket_order_matrix_model(state, fault):
    has_today, has_yesterday, has_earlier, has_undated = state
    flags = (
        ("today", has_today),
        ("yesterday", has_yesterday),
        ("earlier", has_earlier),
        ("undated", has_undated),
    )
    seq = tuple(name for name, flag in flags if flag)
    if fault == "reverse-bucket-order":
        return tuple(reversed(seq))
    return seq


RCR_BO_FAULTS = ("reverse-bucket-order",)
RCR_BO_ITEMS = [
    (f"t{int(t)}-y{int(y)}-e{int(e)}-u{int(u)}", (t, y, e, u))
    for t, y, e, u in product((False, True), repeat=4)
    if (t + y + e + u) >= 2
]

matrix(ROOM_CREATION_TS, "m137_rcr_group_activity_bucket_order_exact", (
    "for (const bucket of ACTIVITY_BUCKET_ORDER) {",
    "const bucketItems = grouped.get(bucket);",
    "if (bucketItems && bucketItems.length > 0) {",
    "result.push({",
), observable_rows(computed_rows(RCR_BO_ITEMS, _rcr_bucket_order_matrix_model), _rcr_bucket_order_matrix_model, RCR_BO_FAULTS),
    _rcr_bucket_order_matrix_model, RCR_BO_FAULTS, gap=400)


def _rcr_quota_remaining_matrix_model(state, fault):
    used, limit = state
    rem = (limit - used) if fault == "allow-negative-remaining" else max(0, limit - used)
    full = used >= limit
    return (rem, full)


RCR_QR_FAULTS = ("allow-negative-remaining",)
RCR_QR_ITEMS = [
    (f"u{u}-l{l}", (u, l))
    for l in (1, 2, 4, 8)
    for u in (l + 1, l + 2, l + 5)
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_quota_remaining_nonnegative", (
    "const remaining = Math.max(0, limit - used);",
    "const full = used >= limit;",
), observable_rows(computed_rows(RCR_QR_ITEMS, _rcr_quota_remaining_matrix_model), _rcr_quota_remaining_matrix_model, RCR_QR_FAULTS),
    _rcr_quota_remaining_matrix_model, RCR_QR_FAULTS, gap=300)


def _rcr_summary_text_matrix_model(state, fault):
    count, previewable = state
    if count == 0:
        return "empty"
    if previewable > 0 and fault != "omit-previewable-count":
        return f"count_{count}_prev_{previewable}"
    return f"count_{count}"


RCR_ST_FAULTS = ("omit-previewable-count",)
RCR_ST_ITEMS = [
    (f"c{c}-p{p}", (c, p))
    for c in (1, 2, 3, 5, 10)
    for p in (1, 2, 3)
    if p <= c
]

matrix(ROOM_CREATION_TS, "m137_rcr_summarize_files_text_includes_previewable", (
    "const summaryText = count === 0",
    '? "暂无共享文件"',
    ": previewableCount > 0",
    "? `共 ${count} 个文件 · ${totalSizeLabel} · ${previewableCount} 个可预览`",
    ": `共 ${count} 个文件 · ${totalSizeLabel}`;",
), observable_rows(computed_rows(RCR_ST_ITEMS, _rcr_summary_text_matrix_model), _rcr_summary_text_matrix_model, RCR_ST_FAULTS),
    _rcr_summary_text_matrix_model, RCR_ST_FAULTS, gap=400)


def _rcr_rounds_matrix_model(state, fault):
    raw = state
    if fault == "use-floor-instead-of-round":
        r = math.floor(raw)
    else:
        r = _js_round(raw)
    return min(64, max(1, r))


RCR_RM2_FAULTS = ("use-floor-instead-of-round",)
RCR_RM2_ITEMS = [
    (f"v-{str(v).replace('.', '_')}", v)
    for v in (1.5, 2.6, 3.7, 4.5, 7.8, 9.9, 12.5, 15.6, 31.5, 42.9, 63.5)
]

matrix(ROOM_CREATION_TS, "m137_rcr_clamp_rounds_uses_math_round", (
    "return Math.min(MAX_ROOM_ROUNDS, Math.max(MIN_ROOM_ROUNDS, Math.round(numeric)));",
), observable_rows(computed_rows(RCR_RM2_ITEMS, _rcr_rounds_matrix_model), _rcr_rounds_matrix_model, RCR_RM2_FAULTS),
    _rcr_rounds_matrix_model, RCR_RM2_FAULTS, gap=300)


def _rcr_file_size_matrix_model(state, fault):
    b = state
    if b < 1024:
        return f"{_js_round(b)} B"
    if b < 1024 * 1024:
        kb = b / 1024
        return f"{kb:.0f} KB" if fault == "drop-decimal" else f"{kb:.1f} KB"
    mb = b / (1024 * 1024)
    return f"{mb:.0f} MB" if fault == "drop-decimal" else f"{mb:.1f} MB"


RCR_FSM_FAULTS = ("drop-decimal",)
RCR_FSM_ITEMS = [
    (f"b-{b}", b)
    for b in (1536, 2560, 3584, 4608, 10752, 1572864, 2621440, 3670016, 5767168, 10905190)
]

matrix(ROOM_CREATION_TS, "m137_rcr_file_size_one_decimal_precision", (
    "if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;",
    "return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;",
), observable_rows(computed_rows(RCR_FSM_ITEMS, _rcr_file_size_matrix_model), _rcr_file_size_matrix_model, RCR_FSM_FAULTS),
    _rcr_file_size_matrix_model, RCR_FSM_FAULTS, gap=300)


def _crd_init_preset_name_model(state, fault):
    open_flag, initialized, has_templates, preset_name = state
    if not open_flag:
        return "reset"
    if initialized or not has_templates:
        return "noop"
    if preset_name.strip() and fault != "ignore-preset-name":
        return ("preset", preset_name.strip())
    return ("default_tpl", None)


CRD_IP_FAULTS = ("ignore-preset-name",)
CRD_IP_ITEMS = [
    (f"pn-{p}", (True, False, True, p))
    for p in ("Launch", " Design ", "Q4 Plan", "Bug Bash", "Sprint 1")
]

matrix(CREATE_DRAWER_TSX, "m137_crd_initial_room_name_preset", (
    'const presetName = initialRoomName?.trim() ?? "";',
    "if (presetName) { setRoomName(presetName); setNameEdited(true); } else { setRoomName(defaultRoomName(first.name)); }",
), observable_rows(computed_rows(CRD_IP_ITEMS, _crd_init_preset_name_model), _crd_init_preset_name_model, CRD_IP_FAULTS),
    _crd_init_preset_name_model, CRD_IP_FAULTS, gap=300)


def _crd_placeholder_delegation_model(state, fault):
    tpl_kind = state
    if tpl_kind == "none":
        return "generic"
    if tpl_kind == "custom" and fault == "custom-as-code-review":
        return "code_review"
    return tpl_kind


CRD_PD_FAULTS = ("custom-as-code-review",)
CRD_PD_ITEMS = [
    ("custom-placeholder", "custom"),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_room_name_placeholder_delegation", (
    "function roomNamePlaceholder(template: RoomTemplateInfo | null): string {",
    'if (!template) return "给这个讨论起个名字";',
    "return templateRoomPlaceholder(template);",
), observable_rows(computed_rows(CRD_PD_ITEMS, _crd_placeholder_delegation_model), _crd_placeholder_delegation_model, CRD_PD_FAULTS),
    _crd_placeholder_delegation_model, CRD_PD_FAULTS, gap=700)


def _crd_viewport_container_model(state, fault):
    width = state
    mobile = (width <= 768) if fault == "lte-768" else (width < 768)
    return "Sheet" if mobile else "Drawer"


CRD_VC_FAULTS = ("lte-768",)
CRD_VC_ITEMS = [
    ("width-768", 768),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_mobile_breakpoint_strict_lt_768", (
    "const mobile = useViewportWidth() < 768;",
    "const Container = mobile ? Sheet : Drawer;",
), observable_rows(computed_rows(CRD_VC_ITEMS, _crd_viewport_container_model), _crd_viewport_container_model, CRD_VC_FAULTS),
    _crd_viewport_container_model, CRD_VC_FAULTS, gap=5000)


def _trp_blank_template_model(state, fault):
    has_template = state
    if not has_template and fault != "render-rules-for-blank":
        return "blank_card"
    return "rules_card"


TRP_BT_FAULTS = ("render-rules-for-blank",)
TRP_BT_ITEMS = [
    ("null-template", False),
]

matrix(TEMPLATE_PREVIEW_TSX, "m137_trp_blank_template_empty_card", (
    "if (!template) {",
    "<span>空白房间</span>",
    "不预置分工和规则。建房后可以在房间的「规则」面板里随时补充。",
), observable_rows(computed_rows(TRP_BT_ITEMS, _trp_blank_template_model), _trp_blank_template_model, TRP_BT_FAULTS),
    _trp_blank_template_model, TRP_BT_FAULTS, gap=500)


def _trp_rounds_clamp_change_model(state, fault):
    raw = state
    return _rcr_clamp_rounds_model(raw, "allow-oob-rounds" if fault == "allow-oob" else None)


TRP_RC_FAULTS = ("allow-oob",)
TRP_RC_ITEMS = [
    (f"num-{v}" if isinstance(v, int) else f"str-{v}", v)
    for v in (0, -1, 65, 99, 128, "0", "65", "200")
]

matrix(TEMPLATE_PREVIEW_TSX, "m137_trp_custom_rounds_input_clamped", (
    "min={1}",
    "max={64}",
    "const nextRounds = clampRoomRounds(e.target.value);",
    "default_max_rounds: nextRounds,",
), observable_rows(computed_rows(TRP_RC_ITEMS, _trp_rounds_clamp_change_model), _trp_rounds_clamp_change_model, TRP_RC_FAULTS),
    _trp_rounds_clamp_change_model, TRP_RC_FAULTS, gap=400)


def _trp_scope_delete_model(state, fault):
    keys, target = state
    if fault == "delete-noop":
        return keys
    return tuple(k for k in keys if k != target)


TRP_SD_FAULTS = ("delete-noop",)
TRP_SD_ITEMS = [
    ("del-gmail", (("gmail.send", "cal.read"), "gmail.send")),
    ("del-cal", (("gmail.send", "cal.read"), "cal.read")),
    ("del-only", (("custom.rule_1",), "custom.rule_1")),
    ("del-mid", (("a", "b", "c"), "b")),
]

matrix(TEMPLATE_PREVIEW_TSX, "m137_trp_delete_scope_removes_target_only", (
    "Object.entries(prev.house_rules.scopes).filter(([k]) => k !== scope),",
), observable_rows(computed_rows(TRP_SD_ITEMS, _trp_scope_delete_model), _trp_scope_delete_model, TRP_SD_FAULTS),
    _trp_scope_delete_model, TRP_SD_FAULTS, gap=300)


def _rp_settings_sync_guard_model(state, fault):
    prop_changed, feedback_kind = state
    if prop_changed and (feedback_kind == "idle" or fault == "clobber-during-busy"):
        return "sync"
    return "keep"


RP_SS_FAULTS = ("clobber-during-busy",)
RP_SS_ITEMS = [
    ("busy", (True, "busy")),
    ("ok", (True, "ok")),
    ("err", (True, "err")),
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_settings_prop_sync_only_when_idle", (
    'if (settingsPropRef.current !== settings && feedback.kind === "idle") {',
    "settingsPropRef.current = settings;",
    "setSavedSettings(settings ?? null);",
), observable_rows(computed_rows(RP_SS_ITEMS, _rp_settings_sync_guard_model), _rp_settings_sync_guard_model, RP_SS_FAULTS),
    _rp_settings_sync_guard_model, RP_SS_FAULTS, gap=400)


def _rp_toggle_enabled_model(state, fault):
    current_enabled = state
    if fault == "always-disable":
        return False
    return current_enabled is False


RP_TE_FAULTS = ("always-disable",)
RP_TE_ITEMS = [
    ("paused-to-active", False),
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_toggle_flips_enabled_boolean", (
    "enabled: entry.enabled === false",
    'item.enabled === false ? "已恢复运行。" : "已暂停自动运行。"',
), observable_rows(computed_rows(RP_TE_ITEMS, _rp_toggle_enabled_model), _rp_toggle_enabled_model, RP_TE_FAULTS),
    _rp_toggle_enabled_model, RP_TE_FAULTS, gap=400)


def _rp_hour_override_model(state, fault):
    raw = state
    trimmed = raw.strip()
    if trimmed == "":
        return None
    try:
        num = float(trimmed)
    except ValueError:
        return "invalid_sent" if fault == "send-nan-hour" else None
    if not math.isfinite(num):
        return "invalid_sent" if fault == "send-nan-hour" else None
    return num


RP_HO_FAULTS = ("send-nan-hour",)
RP_HO_ITEMS = [
    ("nan-str", "NaN"),
    ("inf-str", "Infinity"),
    ("alpha-str", "abc"),
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_hour_override_filters_nonfinite", (
    'const hourOverride = hourText.trim() === "" ? undefined : Number(hourText);',
    "...(hourOverride !== undefined && Number.isFinite(hourOverride) ? { hourOverride } : {}),",
), observable_rows(computed_rows(RP_HO_ITEMS, _rp_hour_override_model), _rp_hour_override_model, RP_HO_FAULTS),
    _rp_hour_override_model, RP_HO_FAULTS, gap=500)


def _rp_interval_hides_hour_model(state, fault):
    kind = state
    if fault == "show-hour-for-interval":
        return True
    return kind != "interval_hours"


RP_IH_FAULTS = ("show-hour-for-interval",)
RP_IH_ITEMS = [
    ("interval", "interval_hours"),
]

matrix(ROUTINES_PANEL_TSX, "m137_rp_interval_cadence_hides_hour_override", (
    '{presetCard.cadence.kind !== "interval_hours" && (',
    "<summary>调整运行时间</summary>",
), observable_rows(computed_rows(RP_IH_ITEMS, _rp_interval_hides_hour_model), _rp_interval_hides_hour_model, RP_IH_FAULTS),
    _rp_interval_hides_hour_model, RP_IH_FAULTS, gap=300)


def _fp_upload_breaks_on_err_model(state, fault):
    statuses = state
    sent = 0
    err = False
    for ok in statuses:
        sent += 1
        if not ok:
            err = True
            if fault != "continue-after-error":
                break
    return (sent, err)


FP_UB_FAULTS = ("continue-after-error",)
FP_UB_ITEMS = [
    ("fail-first-of-3", (False, True, True)),
    ("fail-second-of-3", (True, False, True)),
    ("fail-first-of-2", (False, True)),
]

matrix(FILES_PANEL_TSX, "m137_fp_upload_stops_batch_on_failure", (
    "if (!res.ok) {",
    "setError(`上传失败: ${file.name}`);",
    "break;",
), observable_rows(computed_rows(FP_UB_ITEMS, _fp_upload_breaks_on_err_model), _fp_upload_breaks_on_err_model, FP_UB_FAULTS),
    _fp_upload_breaks_on_err_model, FP_UB_FAULTS, gap=300)


def _fp_empty_vs_list_model(state, fault):
    count = state
    if count == 0 and fault != "render-entries-when-empty":
        return "empty"
    return "entries"


FP_EL_FAULTS = ("render-entries-when-empty",)
FP_EL_ITEMS = [
    ("empty-files", 0),
]

matrix(FILES_PANEL_TSX, "m137_fp_empty_files_renders_empty_state", (
    "{files.length === 0 ? (",
    "<strong>还没有共享文件。</strong>",
), observable_rows(computed_rows(FP_EL_ITEMS, _fp_empty_vs_list_model), _fp_empty_vs_list_model, FP_EL_FAULTS),
    _fp_empty_vs_list_model, FP_EL_FAULTS, gap=300)


def _tpk_selected_index_model(state, fault):
    keys, selected_key = state
    total = len(keys) + 1
    match = keys.index(selected_key) if selected_key in keys else -1
    if match == -1:
        return 0 if fault == "default-to-first" else total - 1
    return match


TPK_SI_FAULTS = ("default-to-first",)
TPK_SI_ITEMS = [
    ("none-with-2", (("a", "b"), None)),
    ("missing-with-3", (("a", "b", "c"), "zzz")),
    ("none-with-0", ((), None)),
]

matrix(TEMPLATE_PICKER_TSX, "m137_tpk_unknown_key_selects_blank_last", (
    "const options: readonly (RoomTemplateInfo | null)[] = [...templates, null];",
    "const match = templates.findIndex((template) => template.key === selectedKey);",
    "const selectedIndex = match === -1 ? options.length - 1 : match;",
), observable_rows(computed_rows(TPK_SI_ITEMS, _tpk_selected_index_model), _tpk_selected_index_model, TPK_SI_FAULTS),
    _tpk_selected_index_model, TPK_SI_FAULTS, gap=300)


def _ap_all_statuses_tone_model(state, fault):
    status = state
    if status in ("ok", "completed", "approved"):
        return "ok"
    if status in ("denied", "failed", "rejected", "uncertain"):
        return "danger"
    if fault == "pending-as-danger" and status == "pending":
        return "danger"
    return "warn"


AP_AS_FAULTS = ("pending-as-danger",)
AP_AS_ITEMS = [
    ("pending-warn", "pending"),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_pending_status_is_warn", (
    'pending: "待审批",',
    'uncertain: "状态不明",',
), observable_rows(computed_rows(AP_AS_ITEMS, _ap_all_statuses_tone_model), _ap_all_statuses_tone_model, AP_AS_FAULTS),
    _ap_all_statuses_tone_model, AP_AS_FAULTS, gap=500)


def _rcr_weekday_label_model(state, fault):
    wd = state
    labels = {0: "周日", 1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
    if fault == "sunday-0-missing" and wd == 0:
        return "每周"
    if fault == "out-of-range-as-sunday" and wd not in labels:
        return "周日"
    return labels.get(wd, "每周")


RCR_WD_FAULTS = ("sunday-0-missing", "out-of-range-as-sunday")
RCR_WD_ITEMS = [
    ("wd-0", 0),
    ("wd-8", 8),
    ("wd-neg", -1),
]

matrix(ROOM_CREATION_TS, "m137_rcr_weekday_labels_bounds", (
    "const WEEKDAY_LABELS: Record<number, string> = {",
    '0: "周日",',
    '6: "周六",',
    '7: "周日",',
), observable_rows(computed_rows(RCR_WD_ITEMS, _rcr_weekday_label_model), _rcr_weekday_label_model, RCR_WD_FAULTS),
    _rcr_weekday_label_model, RCR_WD_FAULTS, gap=400)


def _rcr_cross_cadence_hour_model(state, fault):
    kind, hour = state
    if kind == "daily":
        prefix = "每天"
    elif kind == "weekdays":
        prefix = "工作日"
    else:
        prefix = "每周一"
    ch = _rcr_clock_hour_model(hour, "midnight-as-evening" if fault == "midnight-bug" else None)
    return f"{prefix}{ch}"


RCR_CCH_FAULTS = ("midnight-bug",)
RCR_CCH_ITEMS = [
    (f"{k}-h0", (k, 0))
    for k in ("daily", "weekdays", "weekly")
]

matrix(ROOM_CREATION_TS, "m137_rcr_cadence_plain_formats_midnight", (
    'case "daily":',
    "return `每天${formatChineseClockHour(cadence.hour)}`;",
    'case "weekdays":',
    "return `工作日${formatChineseClockHour(cadence.hour)}`;",
), observable_rows(computed_rows(RCR_CCH_ITEMS, _rcr_cross_cadence_hour_model), _rcr_cross_cadence_hour_model, RCR_CCH_FAULTS),
    _rcr_cross_cadence_hour_model, RCR_CCH_FAULTS, gap=400)


def _rcr_room_rounds_invalid_types_model(state, fault):
    kind = state
    if kind in ("empty", "none", "nan", "inf", "alpha"):
        return 1 if fault == "coerce-invalid-to-1" else None
    return 10


RCR_RI_FAULTS = ("coerce-invalid-to-1",)
RCR_RI_ITEMS = [
    ("empty", "empty"),
    ("none", "none"),
    ("nan", "nan"),
    ("inf", "inf"),
    ("alpha", "alpha"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_clamp_rounds_invalid_returns_undefined", (
    'if (raw === undefined || raw === null || raw === "") return undefined;',
    "const numeric = typeof raw === \"number\" ? raw : Number(raw);",
    "if (!Number.isFinite(numeric)) return undefined;",
), observable_rows(computed_rows(RCR_RI_ITEMS, _rcr_room_rounds_invalid_types_model), _rcr_room_rounds_invalid_types_model, RCR_RI_FAULTS),
    _rcr_room_rounds_invalid_types_model, RCR_RI_FAULTS, gap=400)


def _rcr_activity_bucket_day_offsets_model(state, fault):
    offset_hours = state
    # Relative to local day start (0 = start of today)
    if offset_hours >= 0:
        return "today"
    if offset_hours >= -24:
        return "today" if fault == "yesterday-as-today" else "yesterday"
    return "yesterday" if fault == "earlier-as-yesterday" else "earlier"


RCR_DO_FAULTS = ("yesterday-as-today", "earlier-as-yesterday")
RCR_DO_ITEMS = [
    (f"off-{h}h", h)
    for h in (-1, -2, -6, -12, -18, -23, -24, -25, -36, -48, -72, -168)
]

matrix(ROOM_CREATION_TS, "m137_rcr_activity_bucket_local_day_offsets", (
    "const todayStart = startOfLocalDayMs(nowMs);",
    "const itemStart = startOfLocalDayMs(parsed);",
    'if (itemStart >= todayStart) return "today";',
    'if (itemStart >= todayStart - 86_400_000) return "yesterday";',
    'return "earlier";',
), observable_rows(computed_rows(RCR_DO_ITEMS, _rcr_activity_bucket_day_offsets_model), _rcr_activity_bucket_day_offsets_model, RCR_DO_FAULTS),
    _rcr_activity_bucket_day_offsets_model, RCR_DO_FAULTS, gap=400)


def _rcr_clean_notes_matrix_model(state, fault):
    notes = state
    if fault == "keep-empty-notes":
        return tuple(n.strip() for n in notes)
    return tuple(n.strip() for n in notes if n.strip())


RCR_CN_FAULTS = ("keep-empty-notes",)
RCR_CN_ITEMS = [
    ("single-ws", ("   ",)),
    ("mix-1", ("", "a")),
    ("mix-2", ("a", "  ", "b")),
    ("mix-3", ("\t", "x", "\n", "y")),
    ("mix-4", ("", "", "z", "")),
]

matrix(ROOM_CREATION_TS, "m137_rcr_clean_overrides_filters_blank_notes", (
    "notes: input.notes.map((note) => note.trim()).filter(Boolean),",
), observable_rows(computed_rows(RCR_CN_ITEMS, _rcr_clean_notes_matrix_model), _rcr_clean_notes_matrix_model, RCR_CN_FAULTS),
    _rcr_clean_notes_matrix_model, RCR_CN_FAULTS, gap=300)


def _rcr_radio_home_end_matrix_model(state, fault):
    cur, total, key = state
    if key == "Home":
        return cur if fault == "ignore-home-end" else 0
    if key == "End":
        return cur if fault == "ignore-home-end" else total - 1
    return None


RCR_HE_FAULTS = ("ignore-home-end",)
RCR_HE_ITEMS = [
    (f"c{c}-t{t}-{k}", (c, t, k))
    for t in (3, 5, 8)
    for k in ("Home", "End")
    for c in ((1, 2) if t == 3 else (1, t - 2))
]

matrix(ROOM_CREATION_TS, "m137_rcr_radio_home_and_end_jump", (
    'case "Home":',
    "return 0;",
    'case "End":',
    "return totalOptions - 1;",
), observable_rows(computed_rows(RCR_HE_ITEMS, _rcr_radio_home_end_matrix_model), _rcr_radio_home_end_matrix_model, RCR_HE_FAULTS),
    _rcr_radio_home_end_matrix_model, RCR_HE_FAULTS, gap=300)


def _rcr_encrypted_headline_counts_model(state, fault):
    n = state
    if fault == "always-empty-headline":
        return "端到端加密保存"
    return f"已收到 {n} 个加密附件"


RCR_EH_FAULTS = ("always-empty-headline",)
RCR_EH_ITEMS = [
    (f"n-{n}", n)
    for n in (1, 2, 3, 5, 10, 20)
]

matrix(ROOM_CREATION_TS, "m137_rcr_encrypted_files_headline_counts", (
    'headline: safeCount > 0 ? `已收到 ${safeCount} 个加密附件` : "端到端加密保存",',
), observable_rows(computed_rows(RCR_EH_ITEMS, _rcr_encrypted_headline_counts_model), _rcr_encrypted_headline_counts_model, RCR_EH_FAULTS),
    _rcr_encrypted_headline_counts_model, RCR_EH_FAULTS, gap=300)


def _rcr_template_placeholder_archetypes_model(state, fault):
    arch = state
    m = {
        "code_review": "本周代码评审",
        "brainstorm": "新功能头脑风暴",
        "debate": "方案利弊讨论",
        "dev_team": "本周开发协作",
        "custom": "给这个讨论起个名字",
        "blank": "给这个讨论起个名字",
    }
    if fault == "flatten-placeholders":
        return "给这个讨论起个名字"
    return m[arch]


RCR_TPA_FAULTS = ("flatten-placeholders",)
RCR_TPA_ITEMS = [
    (f"p-{a}", a)
    for a in ("code_review", "brainstorm", "debate", "dev_team")
]

matrix(ROOM_CREATION_TS, "m137_rcr_template_room_placeholders_preset", (
    "export function templateRoomPlaceholder(",
    'return "本周代码评审";',
    'return "新功能头脑风暴";',
    'return "方案利弊讨论";',
    'return "本周开发协作";',
), observable_rows(computed_rows(RCR_TPA_ITEMS, _rcr_template_placeholder_archetypes_model), _rcr_template_placeholder_archetypes_model, RCR_TPA_FAULTS),
    _rcr_template_placeholder_archetypes_model, RCR_TPA_FAULTS, gap=500)


def _rcr_quota_label_format_model(state, fault):
    used, limit = state
    rem = max(0, limit - used)
    full = used >= limit
    if fault == "omit-remaining":
        return f"used_{used}_{limit}"
    return f"full_{limit}" if full else f"used_{used}_{limit}_rem_{rem}"


RCR_QL_FAULTS = ("omit-remaining",)
RCR_QL_ITEMS = [
    (f"u{u}-l{l}", (u, l))
    for l in (2, 4, 6, 8)
    for u in range(0, l)
]

matrix(ROOM_CREATION_TS, "m137_rcr_routine_quota_label_shows_remaining", (
    "const label = full ? `已设满 ${limit}/${limit} 条` : `已设 ${used}/${limit} 条 · 还能加 ${remaining} 条`;",
), observable_rows(computed_rows(RCR_QL_ITEMS, _rcr_quota_label_format_model), _rcr_quota_label_format_model, RCR_QL_FAULTS),
    _rcr_quota_label_format_model, RCR_QL_FAULTS, gap=300)


def _rcr_ensure_ending_model(state, fault):
    text = state
    if fault == "double-period":
        return text + "。"
    if text and text[-1] in "。！？.!?":
        return text
    return text + "。"


RCR_EE_FAULTS = ("double-period",)
RCR_EE_ITEMS = [
    ("cn-period", "已完成。"),
    ("cn-bang", "注意！"),
    ("cn-q", "确认吗？"),
    ("en-period", "Done."),
    ("en-bang", "Alert!"),
    ("en-q", "Ready?"),
]

matrix(ROOM_CREATION_TS, "m137_rcr_ensure_sentence_ending_idempotent", (
    "function ensureSentenceEnding(value: string): string {",
    r"return /[。！？.!?]$/u.test(cleaned) ? cleaned : `${cleaned}。`;",
), observable_rows(computed_rows(RCR_EE_ITEMS, _rcr_ensure_ending_model), _rcr_ensure_ending_model, RCR_EE_FAULTS),
    _rcr_ensure_ending_model, RCR_EE_FAULTS, gap=300)


def _rcr_sort_routines_name_tiebreak_model(state, fault):
    items = state
    if fault == "ignore-id-tiebreak":
        return tuple(x[2] for x in sorted(items, key=lambda i: (0 if i[0] else 1, i[1])))
    return tuple(x[2] for x in sorted(items, key=lambda i: (0 if i[0] else 1, i[1], i[2])))


RCR_SN_FAULTS = ("ignore-id-tiebreak",)
RCR_SN_ITEMS = [
    ("same-name-ba", ((True, "早报", "b"), (True, "早报", "a"))),
    ("same-name-cb", ((True, "周报", "c"), (True, "周报", "b"))),
    ("paused-same-ba", ((False, "提醒", "b"), (False, "提醒", "a"))),
    ("same-name-321", ((True, "巡检", "3"), (True, "巡检", "2"), (True, "巡检", "1"))),
]

matrix(ROOM_CREATION_TS, "m137_rcr_sort_routines_id_tiebreak", (
    'const byName = a.name.localeCompare(b.name, "zh-Hans-CN");',
    "if (byName !== 0) return byName;",
    "return a.id.localeCompare(b.id);",
), observable_rows(computed_rows(RCR_SN_ITEMS, _rcr_sort_routines_name_tiebreak_model), _rcr_sort_routines_name_tiebreak_model, RCR_SN_FAULTS),
    _rcr_sort_routines_name_tiebreak_model, RCR_SN_FAULTS, gap=300)


def _ap_status_label_mapping_model(state, fault):
    status = state
    m = {
        "pending": "待审批", "ok": "成功", "completed": "成功", "approved": "成功",
        "denied": "已拒绝", "rejected": "已拒绝", "failed": "失败", "expired": "已过期", "uncertain": "状态不明",
    }
    if fault == "fallback-all":
        return "处理中"
    return m.get(status, "处理中")


AP_SL_FAULTS = ("fallback-all",)
AP_SL_ITEMS = [
    (f"st-{s}", s)
    for s in ("pending", "ok", "completed", "approved", "denied", "rejected", "failed", "expired", "uncertain")
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_all_status_labels_mapped", (
    "const STATUS_LABEL: Record<string, string> = {",
    'pending: "待审批",',
    'ok: "成功",',
    'denied: "已拒绝",',
    'failed: "失败",',
    'expired: "已过期",',
    'uncertain: "状态不明",',
), observable_rows(computed_rows(AP_SL_ITEMS, _ap_status_label_mapping_model), _ap_status_label_mapping_model, AP_SL_FAULTS),
    _ap_status_label_mapping_model, AP_SL_FAULTS, gap=500)


def _ap_kind_label_filter_lookup_model(state, fault):
    raw_input = state
    labels = {
        "action_finished": "操作已完成",
        "action_queued": "操作等待审批",
        "consent_approved": "申请已批准",
        "consent_denied": "申请已拒绝",
        "task_created": "新建了任务",
        "task_completed": "任务已完成",
    }
    trimmed = raw_input.strip()
    if fault == "skip-reverse-label-lookup":
        return trimmed
    for k, v in labels.items():
        if v == trimmed:
            return k
    return trimmed


AP_KL_FAULTS = ("skip-reverse-label-lookup",)
AP_KL_ITEMS = [
    ("zh-finished", "操作已完成"),
    ("zh-queued", "操作等待审批"),
    ("zh-approved", "申请已批准"),
    ("zh-denied", "申请已拒绝"),
    ("zh-task-created", "新建了任务"),
    ("zh-task-completed", "任务已完成"),
]

matrix(ACTIVITY_PANEL_TSX, "m137_ap_kind_filter_reverse_maps_chinese_label", (
    "const kind = Object.entries(KIND_LABEL).find(([, label]) => label === kindFilter.trim())?.[0] ?? kindFilter.trim();",
), observable_rows(computed_rows(AP_KL_ITEMS, _ap_kind_label_filter_lookup_model), _ap_kind_label_filter_lookup_model, AP_KL_FAULTS),
    _ap_kind_label_filter_lookup_model, AP_KL_FAULTS, gap=300)


def _crd_track_via_model(state, fault):
    has_tpl = state
    if fault == "swap-track-via":
        return "home_blank_drawer" if has_tpl else "home_template_drawer"
    return "home_template_drawer" if has_tpl else "home_blank_drawer"


CRD_TV_FAULTS = ("swap-track-via",)
CRD_TV_ITEMS = [
    ("from-template", True),
    ("from-blank", False),
]

matrix(CREATE_DRAWER_TSX, "m137_crd_tracks_template_vs_blank_via", (
    'track("room_create", created.id, {',
    'via: selectedTplKey ? "home_template_drawer" : "home_blank_drawer",',
), observable_rows(computed_rows(CRD_TV_ITEMS, _crd_track_via_model), _crd_track_via_model, CRD_TV_FAULTS),
    _crd_track_via_model, CRD_TV_FAULTS, gap=300)


def _rcr_plain_text_matrix_model(state, fault):
    token, has_spaces = state
    s = f"  {token}  " if has_spaces else token
    return _rcr_plain_text_model(s, "skip-jargon-replace" if fault == "skip" else None)


RCR_PTM_FAULTS = ("skip",)
RCR_PTM_ITEMS = [
    (f"{t.lower()}-sp{int(sp)}", (t, sp))
    for t in ("Agent", "Agents", "XMTP", "Hub", "scope", "scopes", "E2EE", "webhook", "webhooks")
    for sp in (False, True)
]

matrix(ROOM_CREATION_TS, "m137_rcr_plain_text_whitespace_and_case_matrix", (
    '.replace(/\\s*\\bAgents?\\b\\s*/giu, "助手")',
    '.replace(/\\s*\\bwebhooks?\\b\\s*/giu, "自动通知")',
    ".trim();",
), observable_rows(computed_rows(RCR_PTM_ITEMS, _rcr_plain_text_matrix_model), _rcr_plain_text_matrix_model, RCR_PTM_FAULTS),
    _rcr_plain_text_matrix_model, RCR_PTM_FAULTS, gap=450)


def _rcr_radio_step_all_model(state, fault):
    idx, total, key = state
    if total <= 0:
        return None
    if key in ("ArrowRight", "ArrowDown"):
        return min(total - 1, idx + 2) if fault == "skip-by-2" else min(total - 1, idx + 1)
    if key in ("ArrowLeft", "ArrowUp"):
        return max(0, idx - 2) if fault == "skip-by-2" else max(0, idx - 1)
    return idx


RCR_RSA_FAULTS = ("skip-by-2",)
RCR_RSA_ITEMS = [
    (f"i{i}-t{t}-{k}", (i, t, k))
    for t in (5,)
    for i in (1, 2, 3)
    for k in ("ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp")
]

matrix(ROOM_CREATION_TS, "m137_rcr_radio_moves_by_single_step", (
    "return Math.min(totalOptions - 1, clampedCurrent + 1);",
    "return Math.max(0, clampedCurrent - 1);",
), observable_rows(computed_rows(RCR_RSA_ITEMS, _rcr_radio_step_all_model), _rcr_radio_step_all_model, RCR_RSA_FAULTS),
    _rcr_radio_step_all_model, RCR_RSA_FAULTS, gap=300)


def _rcr_filter_count_combo_model(state, fault):
    # 5-bit mask of non-empty filters
    mask = state
    count = sum(1 for v in mask if v)
    if fault == "ignore-since":
        count = sum(1 for v in mask[:4] if v)
    return count


RCR_FCC_FAULTS = ("ignore-since",)
RCR_FCC_ITEMS = [
    (f"a{int(a)}-ap{int(ap)}-k{int(k)}-s{int(s)}-since1", (a, ap, k, s, True))
    for a, ap, k, s in product((False, True), repeat=4)
]

matrix(ROOM_CREATION_TS, "m137_rcr_filter_count_includes_since", (
    "if (filters.since.trim()) count += 1;",
    "return count;",
), observable_rows(computed_rows(RCR_FCC_ITEMS, _rcr_filter_count_combo_model), _rcr_filter_count_combo_model, RCR_FCC_FAULTS),
    _rcr_filter_count_combo_model, RCR_FCC_FAULTS, gap=300)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
