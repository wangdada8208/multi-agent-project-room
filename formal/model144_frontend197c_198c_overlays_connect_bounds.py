"""Bounded Wave 197C + Wave 198C frontend Direction C contracts (model144).

Anchors only the 23 already-merged frontend/src/** files from:
- Wave 197C (bc32d64): 12 files (overlays, approvals, agents, UI primitives)
- Wave 198C (700a426): 11 files (command palette, decision cards, connect flow)

Zero overlap with open PRs or sibling waves. All family IDs use ``m144_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave207a-frontend197c-198c-overlays-connect-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

# Group 2: Wave 197C (12 files)
AGENT_PROMPT_CSS = "frontend/src/components/AgentPromptSetupPicker.css"
ERROR_BOUNDARY_CSS = "frontend/src/components/ErrorBoundary.css"
HELPER_INTRO_CSS = "frontend/src/components/HelperIntroDemo.css"
PEEK_DRAWER_CSS = "frontend/src/components/PeekDrawer.css"
DOCK_CARD_CSS = "frontend/src/components/ui/DockCard.css"
DRAWER_CSS = "frontend/src/components/ui/Drawer.css"
EMPTY_STATE_CSS = "frontend/src/components/ui/EmptyState.css"
NAV_DRAWER_CSS = "frontend/src/components/ui/NavDrawer.css"
TOAST_CSS = "frontend/src/components/ui/Toast.css"
WORKSPACE_OVERLAYS = "frontend/src/lib/domain/workspaceOverlays.ts"
AGENTS_PAGE_CSS = "frontend/src/pages/AgentsPage.css"
APPROVALS_PAGE_CSS = "frontend/src/pages/ApprovalsPage.css"

# Group 3: Wave 198C (11 files)
CONNECT_BUTTON = "frontend/src/components/ConnectButton.tsx"
CLOUD_CONNECT_PANEL = "frontend/src/components/agents/CloudConnectPanel.tsx"
COMMAND_BLOCK = "frontend/src/components/agents/CommandBlock.tsx"
INSTINCT_CONNECT_CARD = "frontend/src/components/agents/remote/InstinctConnectCard.tsx"
COMMAND_PALETTE_CSS = "frontend/src/components/layout/CommandPalette.css"
ASSISTANT_ACTION_CSS = "frontend/src/components/room/AssistantActionCard.css"
INLINE_DECISION_CSS = "frontend/src/components/room/InlineDecisionCard.css"
QUICK_COMMAND_CONNECT = "frontend/src/lib/domain/quickCommandConnect.ts"
CONNECT_DEMO_CSS = "frontend/src/pages/ConnectDemoPage.css"
SETUP_PAGE_CSS = "frontend/src/pages/SetupPage.css"
SETUP_PAGE = "frontend/src/pages/SetupPage.tsx"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2000):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# Group 2: Wave 197C (12 frontend/src/** files)
# ==============================================================================

# 1. workspaceOverlays.ts
def _wo_sanitize_model(state, fault):
    is_str, has_content, has_jargon, fits_max, max_is_one = state
    if not is_str and fault != "skip-type":
        return "fallback"
    if not has_content and fault != "skip-empty":
        return "fallback"
    if has_jargon and fault != "allow-jargon":
        return "fallback"
    if fits_max:
        return "cleaned"
    if max_is_one and fault != "append-ellipsis-at-one":
        return "single_char"
    return "truncated_ellipsis"


WO_SAN_FAULTS = ("skip-type", "skip-empty", "allow-jargon", "append-ellipsis-at-one")
WO_SAN_ITEMS = [
    (f"s{int(s)}-c{int(c)}-j{int(j)}-f{int(f)}-m{int(m)}", (s, c, j, f, m))
    for s, c, j, f, m in product((False, True), repeat=5)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_sanitize_overlay_text", (
    "export function sanitizeOverlayText(",
    "if (typeof raw !== \"string\") return fallback;",
    "if (!cleaned || hasJargonTerm(cleaned)) return fallback;",
    "if (cleaned.length <= limit) return cleaned;",
    "if (limit === 1) return cleaned.slice(0, 1);",
), observable_rows(computed_rows(WO_SAN_ITEMS, _wo_sanitize_model), _wo_sanitize_model, WO_SAN_FAULTS),
    _wo_sanitize_model, WO_SAN_FAULTS, gap=1000)


def _wo_urgency_model(state, fault):
    has_expiry, now_finite, parsed_finite, rem_kind = state
    if (not has_expiry or not now_finite) and fault != "skip-input":
        return "none"
    if not parsed_finite and fault != "skip-parsed":
        return "none"
    if rem_kind == "le0":
        return "expired" if fault != "drop-expired" else "soon"
    if rem_kind == "lt24h":
        return "soon" if fault != "drop-soon" else "calm"
    if rem_kind == "gt7d":
        return "none" if fault != "keep-far-future" else "calm"
    return "calm"


WO_URG_FAULTS = ("skip-input", "skip-parsed", "drop-expired", "drop-soon", "keep-far-future")
WO_URG_ITEMS = [
    (f"he{int(he)}-nf{int(nf)}-pf{int(pf)}-{rk}", (he, nf, pf, rk))
    for he, nf, pf, rk in product((False, True), (False, True), (False, True), ("le0", "lt24h", "mid", "gt7d"))
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_classify_approval_urgency", (
    "export function classifyApprovalUrgency(",
    "if (!expiresAt || !Number.isFinite(nowMs)) return \"none\";",
    "if (!Number.isFinite(parsed)) return \"none\";",
    "if (remaining <= 0) return \"expired\";",
    "if (hours < 24) return \"soon\";",
    "if (days > MAX_EXPIRY_DAYS) return \"none\";",
), observable_rows(computed_rows(WO_URG_ITEMS, _wo_urgency_model), _wo_urgency_model, WO_URG_FAULTS),
    _wo_urgency_model, WO_URG_FAULTS, gap=1000)


def _wo_triage_band_model(state, fault):
    has_items, has_expired, has_urgent, is_dup = state
    if is_dup and fault != "double-count-dup":
        return ("deduped", "empty" if not has_items else ("expired" if has_expired else ("urgent" if has_urgent else "calm")))
    if not has_items:
        return ("count", "empty")
    if has_expired and fault != "skip-expired-band":
        return ("count", "expired")
    if has_urgent and fault != "skip-urgent-band":
        return ("count", "urgent")
    return ("count", "calm")


WO_TB_FAULTS = ("double-count-dup", "skip-expired-band", "skip-urgent-band")
WO_TB_ITEMS = [
    (f"hi{int(hi)}-he{int(he)}-hu{int(hu)}-dup{int(dup)}", (hi, he, hu, dup))
    for hi, he, hu, dup in product((False, True), repeat=4)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_triage_dedupe_and_band_order", (
    "export function summarizeApprovalTriage(",
    "const key = `${item.roomId}\\u0000${item.id}`;",
    "if (seen.has(key)) continue;",
    "if (expiredCount > 0) band = \"expired\";",
    "else if (urgentCount > 0) band = \"urgent\";",
), observable_rows(computed_rows(WO_TB_ITEMS, _wo_triage_band_model), _wo_triage_band_model, WO_TB_FAULTS),
    _wo_triage_band_model, WO_TB_FAULTS, gap=1000)


def _wo_fleet_headline_model(state, fault):
    total_pos, has_attention, has_working, all_paused = state
    if not total_pos:
        return "empty"
    if has_attention and fault != "skip-attention":
        return "attention"
    if has_working and fault != "skip-working":
        return "working"
    if all_paused and fault != "skip-paused":
        return "all_paused"
    return "idle"


WO_FH_FAULTS = ("skip-attention", "skip-working", "skip-paused")
WO_FH_ITEMS = [
    (f"tp{int(tp)}-ha{int(ha)}-hw{int(hw)}-ap{int(ap)}", (tp, ha, hw, ap))
    for tp, ha, hw, ap in product((False, True), repeat=4)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_fleet_roster_headline_priority", (
    "if (total === 0) {",
    "} else if (attentionCount > 0) {",
    "} else if (buckets.working > 0) {",
    "} else if (pausedCount === total) {",
), observable_rows(computed_rows(WO_FH_ITEMS, _wo_fleet_headline_model), _wo_fleet_headline_model, WO_FH_FAULTS),
    _wo_fleet_headline_model, WO_FH_FAULTS, gap=800)


def _wo_error_redact_model(state, fault):
    is_str, is_shared_path, has_query, type_safe = state
    if not is_str:
        path_out = "root"
    elif is_shared_path and fault != "leak-shared-token":
        path_out = "redacted_shared"
    elif has_query and fault != "leak-query":
        path_out = "stripped_path"
    else:
        path_out = "clean_path"
    type_out = "safe_name" if (type_safe or fault == "keep-unsafe-type") else "Error"
    return (path_out, type_out)


WO_ER_FAULTS = ("leak-shared-token", "leak-query", "keep-unsafe-type")
WO_ER_ITEMS = [
    (f"s{int(s)}-sh{int(sh)}-q{int(q)}-ts{int(ts)}", (s, sh, q, ts))
    for s, sh, q, ts in product((False, True), repeat=4)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_redact_shared_path_and_error_type", (
    "export function redactSharedPathname(",
    "const withoutQueryOrHash = rawPathname.trim().split(/[?#]/u, 1)[0] ?? \"/\";",
    "return normalized.replace(/^\\/shared\\/.*/u, \"/shared/<已隐藏>\") || \"/\";",
    "export function normalizeSafeErrorType(",
    "return SAFE_ERROR_TYPE_RE.test(rawName) ? rawName : \"Error\";",
), observable_rows(computed_rows(WO_ER_ITEMS, _wo_error_redact_model), _wo_error_redact_model, WO_ER_FAULTS),
    _wo_error_redact_model, WO_ER_FAULTS, gap=1000)


def _wo_toast_peek_model(state, fault):
    tone, locked = state
    if tone == "danger":
        toast = ("danger", "alert", 8000) if fault != "danger-as-status" else ("danger", "status", 5000)
    elif tone == "ok":
        toast = ("jade", "status", 5000) if fault != "ok-as-danger" else ("danger", "alert", 8000)
    else:
        toast = ("neutral", "status", 5000)
    peek = "locked" if (locked and fault != "leak-locked-peek") else "ready"
    return (toast, peek)


WO_TP_FAULTS = ("danger-as-status", "ok-as-danger", "leak-locked-peek")
WO_TP_ITEMS = [
    (f"{t}-l{int(l)}", (t, l))
    for t, l in product(("info", "ok", "danger"), (False, True))
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_toast_semantics_and_peek_lock", (
    "export function resolveToastSemantics(tone: ToastToneKind): ToastSemantics {",
    "if (tone === \"danger\") {",
    "role: \"alert\",",
    "durationMs: 8_000,",
    "export function resolvePeekPresentation(item: PeekItemInput): PeekPresentation {",
    "if (item.locked) {",
), observable_rows(computed_rows(WO_TP_ITEMS, _wo_toast_peek_model), _wo_toast_peek_model, WO_TP_FAULTS),
    _wo_toast_peek_model, WO_TP_FAULTS, gap=1500)


def _wo_pos_undo_model(state, fault):
    idx_int, total_pos, idx_in_bounds, action_approve = state
    pos_ok = idx_int and total_pos and idx_in_bounds
    pos_out = "formatted" if (pos_ok or fault == "allow-oob-pos") else "null"
    undo_verb = "approve" if action_approve else "reject"
    if not action_approve and fault == "invert-undo-verb":
        undo_verb = "approve"
    return (pos_out, undo_verb)


WO_PU_FAULTS = ("allow-oob-pos", "invert-undo-verb")
WO_PU_ITEMS = [
    (f"ii{int(ii)}-tp{int(tp)}-ib{int(ib)}-aa{int(aa)}", (ii, tp, ib, aa))
    for ii, tp, ib, aa in product((False, True), repeat=4)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_position_bounds_and_undo_verb", (
    "export function formatApprovalUndoSummary(",
    "const verb = action === \"approve\" ? \"同意\" : \"拒绝\";",
    "export function formatApprovalPositionText(index: number, total: number): string | null {",
    "if (!Number.isInteger(index) || !Number.isInteger(total) || total <= 0) return null;",
    "if (index < 0 || index >= total) return null;",
), observable_rows(computed_rows(WO_PU_ITEMS, _wo_pos_undo_model), _wo_pos_undo_model, WO_PU_FAULTS),
    _wo_pos_undo_model, WO_PU_FAULTS, gap=1800)


def _wo_triage_headline_model(state, fault):
    total_pos, band, multi_room = state
    if not total_pos:
        return "all_clear"
    if band == "expired" and fault != "skip-expired-headline":
        return "expired_headline"
    if band == "urgent" and fault != "skip-urgent-headline":
        return "urgent_headline"
    if multi_room and fault != "skip-multi-room":
        return "multi_room_headline"
    return "single_room_headline"


WO_TH_FAULTS = ("skip-expired-headline", "skip-urgent-headline", "skip-multi-room")
WO_TH_ITEMS = [
    (f"tp{int(tp)}-{b}-mr{int(mr)}", (tp, b, mr))
    for tp, b, mr in product((False, True), ("calm", "urgent", "expired"), (False, True))
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_format_triage_headline", (
    "export function formatApprovalTriageHeadline(summary: ApprovalTriageSummary): string {",
    "if (summary.total === 0) return \"全部清零，暂无待处理申请\";",
    "if (summary.band === \"expired\") {",
    "if (summary.band === \"urgent\") {",
    "if (summary.roomCount > 1) {",
), observable_rows(computed_rows(WO_TH_ITEMS, _wo_triage_headline_model), _wo_triage_headline_model, WO_TH_FAULTS),
    _wo_triage_headline_model, WO_TH_FAULTS, gap=800)


def _wo_fleet_meta_model(state, fault):
    fleet_state = state[0]
    mapping = {
        "blocked": ("blocked", "attention", 0),
        "needs_review": ("needs_review", "attention", 1),
        "working": ("working", "jade", 2),
        "paused": ("idle", "neutral", 3),
        "idle": ("idle", "neutral", 4),
    }
    bucket, tone, prio = mapping[fleet_state]
    if fault == "collapse-paused-working" and fleet_state == "paused":
        bucket = "working"
    elif fault == "wrong-attention-tone" and fleet_state in ("blocked", "needs_review"):
        tone = "jade"
    elif fault == "invert-working-prio" and fleet_state == "working":
        prio = 4
    return (bucket, tone, prio)


WO_FM_FAULTS = ("collapse-paused-working", "wrong-attention-tone", "invert-working-prio")
WO_FM_ITEMS = [(fs, (fs,)) for fs in ("blocked", "needs_review", "working", "paused", "idle")]
matrix(WORKSPACE_OVERLAYS, "m144_wo_fleet_bucket_tone_priority", (
    "const FLEET_PRIORITY: Record<FleetBucketState, number> = {",
    "blocked: 0,",
    "needs_review: 1,",
    "working: 2,",
    "paused: 3,",
    "idle: 4,",
), observable_rows(computed_rows(WO_FM_ITEMS, _wo_fleet_meta_model), _wo_fleet_meta_model, WO_FM_FAULTS),
    _wo_fleet_meta_model, WO_FM_FAULTS, gap=500)


def _wo_empty_copy_model(state, fault):
    scene, has_title, title_jargon, has_desc, desc_jargon = state
    t_out = "custom" if (has_title and (not title_jargon or fault == "allow-title-jargon")) else "default"
    d_out = "custom" if (has_desc and (not desc_jargon or fault == "allow-desc-jargon")) else "default"
    return (scene, t_out, d_out)


WO_EC_FAULTS = ("allow-title-jargon", "allow-desc-jargon")
WO_EC_ITEMS = [
    (f"{sc}-t{int(ht)}-tj{int(tj)}-d{int(hd)}-dj{int(dj)}", (sc, ht, tj, hd, dj))
    for sc, ht, tj, hd, dj in product(("room", "assistants", "search"), (False, True), (False, True), (False, True), (False, True))
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_empty_state_copy_sanitized", (
    "export function resolveEmptyStateCopy(",
    "title: sanitizeOverlayText(customTitle, defaults.title, 48),",
    "description: sanitizeOverlayText(customDescription, defaults.description, 120),",
), observable_rows(computed_rows(WO_EC_ITEMS, _wo_empty_copy_model), _wo_empty_copy_model, WO_EC_FAULTS),
    _wo_empty_copy_model, WO_EC_FAULTS, gap=500)


def _wo_expiry_info_model(state, fault):
    urgency, has_expiry = state
    if (urgency == "none" or not has_expiry) and fault != "skip-none-null":
        return "null"
    if urgency == "expired":
        return "danger_expired" if fault != "expired-as-neutral" else "neutral_calm"
    if urgency == "soon":
        return "attention_hours" if fault != "soon-as-days" else "neutral_calm"
    return "neutral_days"


WO_EI_FAULTS = ("skip-none-null", "expired-as-neutral", "soon-as-days")
WO_EI_ITEMS = [
    (f"{u}-he{int(he)}", (u, he))
    for u, he in product(("none", "expired", "soon", "calm"), (False, True))
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_format_approval_expiry_info", (
    "export function formatApprovalExpiryInfo(",
    "if (urgency === \"none\" || !expiresAt) return null;",
    "if (urgency === \"expired\") {",
    "if (urgency === \"soon\") {",
    "return { urgency: \"calm\", label: `${days} 天后到期`, tone: \"neutral\" };",
), observable_rows(computed_rows(WO_EI_ITEMS, _wo_expiry_info_model), _wo_expiry_info_model, WO_EI_FAULTS),
    _wo_expiry_info_model, WO_EI_FAULTS, gap=800)


def _wo_normalize_name_model(state, fault):
    is_str, is_blank, has_jargon, is_legacy_label = state
    if not is_str and fault != "skip-str":
        return "fallback_cloud"
    if is_blank and fault != "skip-blank":
        return "fallback_cloud"
    if has_jargon and fault != "allow-jargon":
        return "fallback_cloud"
    if is_legacy_label and fault != "keep-legacy-label":
        return "cloud_assistant"
    return "cleaned_name"


WO_NN_FAULTS = ("skip-str", "skip-blank", "allow-jargon", "keep-legacy-label")
WO_NN_ITEMS = [
    (f"s{int(s)}-b{int(b)}-j{int(j)}-l{int(l)}", (s, b, j, l))
    for s, b, j, l in product((False, True), repeat=4)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_normalize_display_name", (
    "export function normalizeDisplayName(raw: string | null | undefined, fallback = \"云端助手\"): string {",
    "const cleaned = sanitizeOverlayText(raw, fallback, 48);",
    "return cleaned === \"智能助手\" ? \"云端助手\" : cleaned;",
), observable_rows(computed_rows(WO_NN_ITEMS, _wo_normalize_name_model), _wo_normalize_name_model, WO_NN_FAULTS),
    _wo_normalize_name_model, WO_NN_FAULTS, gap=500)


def _wo_create_safe_report_model(state, fault):
    now_finite, now_nonneg, shared_path, safe_type = state
    ts = "valid_ts" if ((now_finite and now_nonneg) or fault == "allow-neg-ts") else "epoch_zero"
    path = "redacted" if (shared_path and fault != "leak-shared") else "normal"
    err_t = "kept" if (safe_type or fault == "keep-unsafe-err") else "Error"
    return (ts, path, err_t)


WO_CR_FAULTS = ("allow-neg-ts", "leak-shared", "keep-unsafe-err")
WO_CR_ITEMS = [
    (f"nf{int(nf)}-nn{int(nn)}-sp{int(sp)}-st{int(st)}", (nf, nn, sp, st))
    for nf, nn, sp, st in product((False, True), repeat=4)
]
matrix(WORKSPACE_OVERLAYS, "m144_wo_create_safe_error_report", (
    "export function createSafeErrorReport(",
    "const safeNow = Number.isFinite(nowMs) && nowMs >= 0 ? Math.floor(nowMs) : 0;",
    "path: redactSharedPathname(rawPathname),",
    "type: normalizeSafeErrorType(errorName),",
), observable_rows(computed_rows(WO_CR_ITEMS, _wo_create_safe_report_model), _wo_create_safe_report_model, WO_CR_FAULTS),
    _wo_create_safe_report_model, WO_CR_FAULTS, gap=800)


# 2. Group 2 CSS surface contracts (11 files)
def _css_a11y_model(state, fault):
    mobile, reduced_motion, focused = state
    min_h = 44 if (mobile and fault != "skip-mobile-target") else 40
    anim = "none" if (reduced_motion and fault != "keep-motion") else "active"
    ring = "visible" if (focused and fault != "drop-focus-ring") else "off"
    return (min_h, anim, ring)


CSS_A11Y_FAULTS = ("skip-mobile-target", "keep-motion", "drop-focus-ring")
CSS_A11Y_ITEMS = [
    (f"m{int(m)}-rm{int(rm)}-f{int(f)}", (m, rm, f))
    for m, rm, f in product((False, True), repeat=3)
]

matrix(AGENT_PROMPT_CSS, "m144_css_agent_prompt_picker_a11y", (
    "@media (prefers-reduced-motion: reduce) {",
    ".agent-prompt-setup .copy-btn {",
    "min-height: 40px;",
    "@media (max-width: 1023px) {",
    "min-height: 44px;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1000)

matrix(ERROR_BOUNDARY_CSS, "m144_css_error_boundary_a11y", (
    ".error-boundary__details summary:focus-visible {",
    "box-shadow: var(--focus-ring);",
    "overflow-wrap: anywhere;",
    "@media (max-width: 767px) {",
    "min-height: 44px;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1200)

matrix(HELPER_INTRO_CSS, "m144_css_helper_intro_demo_a11y", (
    "@media (max-width: 1023px) {",
    ".helper-intro__step, .helper-intro__play { min-height: 44px; }",
    "@media (prefers-reduced-motion: reduce) {",
    "animation-duration: 1ms !important;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1200)

matrix(PEEK_DRAWER_CSS, "m144_css_peek_drawer_a11y", (
    ".wb-peek .ui-button:focus-visible {",
    "box-shadow: var(--focus-ring);",
    "@media (max-width: 1023px) {",
    "min-height: 44px;",
    "@media (prefers-reduced-motion: reduce) {",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1000)

matrix(DOCK_CARD_CSS, "m144_css_dock_card_attention_motion", (
    ".pd-dock--attention { box-shadow: inset 0 0 0 1px var(--attn-border), var(--sh-card); }",
    ".pd-dock[data-beam=\"true\"]::before {",
    "@media (prefers-reduced-motion: reduce) {",
    ".pd-dock[data-beam=\"true\"]::before { animation: none; opacity: 0.75; }",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1800)

matrix(DRAWER_CSS, "m144_css_drawer_sheet_motion", (
    ".ui-drawer--right { inset: 0 0 0 auto; width: min(100vw, var(--inspector-w)); max-height: 100dvh; }",
    ".ui-drawer--bottom { inset: auto 0 0;",
    "@media (prefers-reduced-motion: reduce) {",
    "animation: none;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1500)

matrix(EMPTY_STATE_CSS, "m144_css_empty_state_motion", (
    ".pd-empty {",
    ".pd-empty__accent { fill: var(--attn-dot); animation: pd-empty-breath 2.2s ease-in-out infinite; }",
    "@media (prefers-reduced-motion: reduce) { .pd-empty__accent { animation: none; } }",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1200)


def _nav_drawer_model(state, fault):
    narrow_viewport, safe_top_inset = state
    width_mode = "clamped_86vw" if (narrow_viewport and fault != "overflow-viewport") else "desktop_320"
    top_pad = "safe_top" if (safe_top_inset and fault != "ignore-safe-top") else "zero"
    return (width_mode, top_pad)


ND_FAULTS = ("overflow-viewport", "ignore-safe-top")
ND_ITEMS = [
    (f"nv{int(nv)}-st{int(st)}", (nv, st))
    for nv, st in product((False, True), repeat=2)
]
matrix(NAV_DRAWER_CSS, "m144_css_nav_drawer_safe_bounds", (
    ".pd-navdrawer__content { position: fixed; inset-block: 0; inset-inline-start: 0; box-sizing: border-box; width: min(320px, 86vw); max-width: 86vw; }",
    "padding-top: var(--safe-top);",
    "background: var(--bg-surface);",
), observable_rows(computed_rows(ND_ITEMS, _nav_drawer_model), _nav_drawer_model, ND_FAULTS),
    _nav_drawer_model, ND_FAULTS, gap=800)

matrix(TOAST_CSS, "m144_css_toast_semantics_and_target", (
    ".ui-toast--ok .ui-toast__mark { background: var(--ok); }",
    ".ui-toast--danger .ui-toast__mark { background: var(--danger); }",
    ".ui-toast-list .ui-toast__close:focus-visible {",
    "@media (max-width: 767px) {",
    "height: 44px;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1500)

matrix(AGENTS_PAGE_CSS, "m144_css_agents_page_touch_targets", (
    ".wb-agents-page button,",
    "min-height: 40px;",
    "@media (max-width: 1023px) {",
    "min-height: 44px;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=800)

matrix(APPROVALS_PAGE_CSS, "m144_css_approvals_page_motion_and_targets", (
    "@media (prefers-reduced-motion: reduce) {",
    "animation: none;",
    "@media (min-width: 768px) and (max-width: 1023px) {",
    "min-height: 44px;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1800)


# ==============================================================================
# Group 3: Wave 198C (11 frontend/src/** files)
# ==============================================================================

# 1. quickCommandConnect.ts
def _qcc_rank_score_model(state, fault):
    empty_query, exact_match, prefix_match, substr_match, subseq_match = state
    if empty_query and fault != "skip-empty":
        return 0
    if exact_match and fault != "skip-exact":
        return -1
    if prefix_match and fault != "skip-prefix":
        return 0
    if substr_match and fault != "skip-substr":
        return 1
    if subseq_match and fault != "skip-subseq":
        return 4
    return None


QCC_RK_FAULTS = ("skip-empty", "skip-exact", "skip-prefix", "skip-substr", "skip-subseq")
QCC_RK_ITEMS = [
    (f"eq{int(eq)}-ex{int(ex)}-pr{int(pr)}-sb{int(sb)}-sq{int(sq)}", (eq, ex, pr, sb, sq))
    for eq, ex, pr, sb, sq in product((False, True), repeat=5)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_score_single_field_order", (
    "function scoreSingleField(field: string, normalizedQuery: string): number | null {",
    "if (!normalizedQuery) return 0;",
    "if (haystack === normalizedQuery) return -1;",
    "if (idx === 0) return 0;",
    "if (idx > 0) return 1;",
    "return 4;",
), observable_rows(computed_rows(QCC_RK_ITEMS, _qcc_rank_score_model), _qcc_rank_score_model, QCC_RK_FAULTS),
    _qcc_rank_score_model, QCC_RK_FAULTS, gap=800)


def _qcc_decision_risk_model(state, fault):
    kind, encrypted, has_external, batch_gt1 = state
    if (has_external or (kind == "agent" and encrypted)) and fault != "skip-high":
        return "high"
    if (batch_gt1 or kind == "agent" or encrypted) and fault != "skip-medium":
        return "medium"
    return "low"


QCC_DR_FAULTS = ("skip-high", "skip-medium")
QCC_DR_ITEMS = [
    (f"{k}-e{int(e)}-x{int(x)}-b{int(b)}", (k, e, x, b))
    for k, e, x, b in product(("human", "agent"), (False, True), (False, True), (False, True))
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_classify_decision_risk", (
    "export function classifyDecisionRisk(input: DecisionRiskInput): DecisionRiskLevel {",
    "if (input.hasExternalAccess || (input.kind === \"agent\" && input.encrypted)) {",
    "return \"high\";",
    "if (batchSize > 1 || input.kind === \"agent\" || input.encrypted) {",
    "return \"medium\";",
    "return \"low\";",
), observable_rows(computed_rows(QCC_DR_ITEMS, _qcc_decision_risk_model), _qcc_decision_risk_model, QCC_DR_FAULTS),
    _qcc_decision_risk_model, QCC_DR_FAULTS, gap=800)


def _qcc_timeline_action_model(state, fault):
    status, total_pos, has_attention, all_done, has_running = state
    show_actions = (status == "pending") if fault != "show-actions-nonpending" else True
    if not total_pos:
        headline = "empty"
    elif has_attention and fault != "skip-attention":
        headline = "attention"
    elif all_done and fault != "skip-done":
        headline = "done"
    elif has_running and fault != "skip-running":
        headline = "running"
    else:
        headline = "pending"
    return (show_actions, headline)


QCC_TA_FAULTS = ("show-actions-nonpending", "skip-attention", "skip-done", "skip-running")
QCC_TA_ITEMS = [
    (f"{st}-tp{int(tp)}-ha{int(ha)}-ad{int(ad)}-hr{int(hr)}", (st, tp, ha, ad, hr))
    for st, tp, ha, ad, hr in product(("pending", "syncing", "approved", "denied", "expired"), (False, True), (False, True), (False, True), (False, True))
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_decision_timeline_and_progress", (
    "export function summarizeDecisionTimelineStep(status: DecisionTimelineStatus): DecisionTimelineMeta {",
    "showActions: true,",
    "export function summarizeActionCardProgress(steps: readonly ActionProgressStep[]): ActionProgressSummary {",
    "if (total === 0) headline = \"暂无执行步骤\";",
    "else if (attention > 0) headline = `${attention} 项需要你留意`;",
    "else if (done === total) headline = `全部完成 · ${done}/${total} 步`;",
), observable_rows(computed_rows(QCC_TA_ITEMS, _qcc_timeline_action_model), _qcc_timeline_action_model, QCC_TA_FAULTS),
    _qcc_timeline_action_model, QCC_TA_FAULTS, gap=2500)


# Abstract secret-redaction model: boolean flags only, zero secret literals!
def _qcc_preview_redact_model(state, fault):
    trimmed_empty, detected_secret, has_bridge, lines_over_max = state
    if trimmed_empty and fault != "skip-empty":
        return ("empty", False, False)
    sensitive = detected_secret if fault != "drop-secret-flag" else False
    shape = "bridge_summarized" if (has_bridge and fault != "expose-bridge-url") else "plain"
    truncated = lines_over_max if fault != "skip-trunc" else False
    return (shape, sensitive, truncated)


QCC_PR_FAULTS = ("skip-empty", "drop-secret-flag", "expose-bridge-url", "skip-trunc")
QCC_PR_ITEMS = [
    (f"em{int(em)}-ds{int(ds)}-hb{int(hb)}-lo{int(lo)}", (em, ds, hb, lo))
    for em, ds, hb, lo in product((False, True), repeat=4)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_safe_command_preview_redaction", (
    "export function buildSafeCommandPreview(command: string, maxLines = 4): SafeCommandPreview {",
    "const hasSensitiveMaterial = containsSecretPattern(trimmed);",
    "const bridgeParts = trimmed.split(\" && node \");",
    "const redacted = redactSensitivePreviewLine(baseText);",
    "const truncated = lines.length > safeMaxLines;",
), observable_rows(computed_rows(QCC_PR_ITEMS, _qcc_preview_redact_model), _qcc_preview_redact_model, QCC_PR_FAULTS),
    _qcc_preview_redact_model, QCC_PR_FAULTS, gap=1000)


def _qcc_cloud_steps_model(state, fault):
    has_cmd, has_pending, seat_ready, flow_kind = state
    s1 = "done" if (has_cmd or fault == "skip-s1") else "current"
    if not has_cmd:
        s2 = "upcoming" if fault != "premature-s2" else "current"
    elif seat_ready or has_pending or flow_kind in ("pending", "approved"):
        s2 = "done"
    elif flow_kind == "expired":
        s2 = "error" if fault != "skip-s2-error" else "current"
    else:
        s2 = "current"
    if seat_ready or flow_kind == "approved":
        s3 = "done"
    elif flow_kind in ("denied", "expired"):
        s3 = "error" if fault != "skip-s3-error" else "upcoming"
    elif has_pending or flow_kind == "pending":
        s3 = "current"
    else:
        s3 = "upcoming"
    return (s1, s2, s3)


QCC_CS_FAULTS = ("skip-s1", "premature-s2", "skip-s2-error", "skip-s3-error")
QCC_CS_ITEMS = [
    (f"hc{int(hc)}-hp{int(hp)}-sr{int(sr)}-{fk}", (hc, hp, sr, fk))
    for hc, hp, sr, fk in product((False, True), (False, True), (False, True), ("idle", "ready", "pending", "approved", "denied", "expired"))
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_derive_cloud_connect_steps", (
    "export function deriveCloudConnectSteps(input: CloudConnectStepInput): ConnectStepItem[] {",
    "const step1State: ConnectStepState = input.hasCommand ? \"done\" : \"current\";",
    "const step2State: ConnectStepState = !input.hasCommand",
    "const step3State: ConnectStepState = input.seatReady || input.flowKind === \"approved\"",
), observable_rows(computed_rows(QCC_CS_ITEMS, _qcc_cloud_steps_model), _qcc_cloud_steps_model, QCC_CS_FAULTS),
    _qcc_cloud_steps_model, QCC_CS_FAULTS, gap=1000)


def _qcc_passphrase_instinct_model(state, fault):
    is_new, len_ge1, len_ge10, room_sel, has_token, has_used = state
    eff_min_ok = len_ge10 if (is_new and fault != "relax-new-min") else len_ge1
    i1 = "done" if has_token else ("current" if room_sel else "upcoming")
    i3 = "done" if (has_used and fault != "skip-used-done") else ("current" if has_token else "upcoming")
    return (eff_min_ok, i1, i3)


QCC_PI_FAULTS = ("relax-new-min", "skip-used-done")
QCC_PI_ITEMS = [
    (f"nw{int(nw)}-l1{int(l1)}-l10{int(l10)}-rs{int(rs)}-ht{int(ht)}-hu{int(hu)}", (nw, l1, l10, rs, ht, hu))
    for nw, l1, l10, rs, ht, hu in product((False, True), repeat=6)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_passphrase_and_instinct_steps", (
    "export function deriveSetupPassphraseChecklist({",
    "const effectiveMin = isNewPassphrase ? Math.max(1, Math.floor(minLength)) : 1;",
    "export function deriveInstinctConnectSteps(input: InstinctConnectStepInput): ConnectStepItem[] {",
    "const step1State: ConnectStepState = input.hasIssuedToken ? \"done\" : input.roomSelected ? \"current\" : \"upcoming\";",
    "const step3State: ConnectStepState = input.hasLastUsed",
), observable_rows(computed_rows(QCC_PI_ITEMS, _qcc_passphrase_instinct_model), _qcc_passphrase_instinct_model, QCC_PI_FAULTS),
    _qcc_passphrase_instinct_model, QCC_PI_FAULTS, gap=2500)


def _qcc_error_date_model(state, fault):
    err_kind, has_last_used, parsed_finite = state
    if err_kind == "denied":
        err_out = "auth_denied"
    elif err_kind == "popup":
        err_out = "popup_blocked" if fault != "drop-popup" else "generic"
    elif err_kind == "timeout":
        err_out = "timeout"
    elif err_kind == "auth":
        err_out = "forbidden" if fault != "drop-auth" else "generic"
    else:
        err_out = "generic"
    date_out = "formatted" if (has_last_used and parsed_finite) else "never"
    if not parsed_finite and has_last_used and fault == "emit-invalid-date":
        date_out = "invalid_date"
    return (err_out, date_out)


QCC_ED_FAULTS = ("drop-popup", "drop-auth", "emit-invalid-date")
QCC_ED_ITEMS = [
    (f"{ek}-hl{int(hl)}-pf{int(pf)}", (ek, hl, pf))
    for ek, hl, pf in product(("denied", "popup", "timeout", "auth", "other"), (False, True), (False, True))
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_plain_error_and_safe_date", (
    "export function formatPlainConnectError(rawReason: string | null | undefined): string {",
    "if (lowered.includes(\"popup\") || lowered.includes(\"blocked\")) {",
    "if (lowered.includes(\"401\") || lowered.includes(\"403\") || lowered.includes(\"unauthorized\") || lowered.includes(\"forbidden\")) {",
    "export function formatLatestConnectionLabel(",
    "if (!Number.isFinite(parsed)) return \"尚未连接\";",
), observable_rows(computed_rows(QCC_ED_ITEMS, _qcc_error_date_model), _qcc_error_date_model, QCC_ED_FAULTS),
    _qcc_error_date_model, QCC_ED_FAULTS, gap=2500)


def _qcc_selection_clamp_model(state, fault):
    total_finite, total_pos, sel_finite, sel_neg, sel_over_total = state
    eff_total = 0 if (not total_finite or not total_pos) else "pos"
    if eff_total == 0:
        return "none_selected"
    if not sel_finite and fault != "keep-nan-sel":
        return "none_selected"
    if sel_neg and fault != "keep-neg-sel":
        return "none_selected"
    if sel_over_total and fault != "allow-sel-gt-total":
        return "clamped_to_total"
    return "in_range"


QCC_SC_FAULTS = ("keep-nan-sel", "keep-neg-sel", "allow-sel-gt-total")
QCC_SC_ITEMS = [
    (f"tf{int(tf)}-tp{int(tp)}-sf{int(sf)}-sn{int(sn)}-so{int(so)}", (tf, tp, sf, sn, so))
    for tf, tp, sf, sn, so in product((False, True), repeat=5)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_palette_selection_clamped", (
    "export function summarizePaletteSelection(selectedCount: number, totalVisible: number): string {",
    "const total = Math.max(0, Math.floor(Number.isFinite(totalVisible) ? totalVisible : 0));",
    "const raw = Math.max(0, Math.floor(Number.isFinite(selectedCount) ? selectedCount : 0));",
    "const selected = Math.min(raw, total);",
    "if (selected === 0) return \"尚未选中事项\";",
), observable_rows(computed_rows(QCC_SC_ITEMS, _qcc_selection_clamp_model), _qcc_selection_clamp_model, QCC_SC_FAULTS),
    _qcc_selection_clamp_model, QCC_SC_FAULTS, gap=800)


def _qcc_consequence_model(state, fault):
    kind, encrypted, can_decide, has_external, batch_gt1 = state
    risk = "high" if (has_external or (kind == "agent" and encrypted)) else ("medium" if (batch_gt1 or kind == "agent" or encrypted) else "low")
    individual = (risk == "high") if fault != "skip-individual-high" else False
    eyebrow = "decide" if (can_decide or fault == "always-decide-eyebrow") else "wait_owner"
    seat_effect = (kind == "agent") if fault != "drop-seat-effect" else False
    return (risk, individual, eyebrow, seat_effect)


QCC_DC_FAULTS = ("skip-individual-high", "always-decide-eyebrow", "drop-seat-effect")
QCC_DC_ITEMS = [
    (f"{k}-e{int(e)}-c{int(c)}-x{int(x)}-b{int(b)}", (k, e, c, x, b))
    for k, e, c, x, b in product(("human", "agent"), (False, True), (False, True), (False, True), (False, True))
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_decision_consequence_summary", (
    "export function buildDecisionConsequenceSummary({",
    "const riskLevel = classifyDecisionRisk({ kind, encrypted, hasExternalAccess, batchSize });",
    "const eyebrow = canDecide ? \"等你拍板\" : \"等待房主处理\";",
    "const approveEffect = kind === \"agent\"",
    "requiresIndividualReview: riskLevel === \"high\",",
), observable_rows(computed_rows(QCC_DC_ITEMS, _qcc_consequence_model), _qcc_consequence_model, QCC_DC_FAULTS),
    _qcc_consequence_model, QCC_DC_FAULTS, gap=2000)


def _qcc_shortcut_platform_model(state, fault):
    empty, has_mod, has_enter, is_mac = state
    if empty and fault != "skip-empty":
        return "empty"
    mod = ("cmd_glyph" if is_mac else "ctrl_plus") if has_mod else "none"
    if has_mod and not is_mac and fault == "always-mac-glyph":
        mod = "cmd_glyph"
    enter = "localized" if (has_enter and fault != "raw-enter") else "none"
    return (mod, enter)


QCC_SP_FAULTS = ("skip-empty", "always-mac-glyph", "raw-enter")
QCC_SP_ITEMS = [
    (f"em{int(em)}-hm{int(hm)}-he{int(he)}-mc{int(mc)}", (em, hm, he, mc))
    for em, hm, he, mc in product((False, True), repeat=4)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_format_palette_shortcut_hint", (
    "export function formatPaletteShortcutHint(shortcut: string, isMac = true): string {",
    "if (!cleaned) return \"\";",
    ".replace(/\\bMod\\+/giu, isMac ? \"⌘\" : \"Ctrl+\")",
    ".replace(/\\bEnter\\b/giu, \"回车\")",
), observable_rows(computed_rows(QCC_SP_ITEMS, _qcc_shortcut_platform_model), _qcc_shortcut_platform_model, QCC_SP_FAULTS),
    _qcc_shortcut_platform_model, QCC_SP_FAULTS, gap=600)


def _qcc_cat_summary_model(state, fault):
    has_rooms, has_attention, has_assistants, has_actions = state
    groups = []
    if has_rooms:
        groups.append("rooms")
    if has_attention and fault != "drop-attention":
        groups.append("attention")
    if has_assistants:
        groups.append("assistants")
    if has_actions:
        groups.append("actions")
    if not has_rooms and fault == "keep-empty-rooms":
        groups.insert(0, "rooms")
    return tuple(groups)


QCC_CSUM_FAULTS = ("drop-attention", "keep-empty-rooms")
QCC_CSUM_ITEMS = [
    (f"r{int(r)}-at{int(at)}-as{int(as_)}-ac{int(ac)}", (r, at, as_, ac))
    for r, at, as_, ac in product((False, True), repeat=4)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_palette_category_order_skip_empty", (
    "export function paletteEntryCategorySummary(",
    "const groups = QUICK_PALETTE_GROUP_ORDER",
    ".filter((entry) => entry.count > 0);",
    "attentionCount: counts.get(\"attention\") ?? 0,",
), observable_rows(computed_rows(QCC_CSUM_ITEMS, _qcc_cat_summary_model), _qcc_cat_summary_model, QCC_CSUM_FAULTS),
    _qcc_cat_summary_model, QCC_CSUM_FAULTS, gap=800)


def _qcc_action_labels_model(state, fault):
    name_clean, is_agent = state
    if name_clean:
        subject = "named"
    else:
        subject = "agent_fallback" if is_agent else "human_fallback"
    if not name_clean and is_agent and fault == "wrong-fallback-kind":
        subject = "human_fallback"
    aria_ok = True if fault != "drop-aria-verb" else False
    return (subject, aria_ok)


QCC_AL_FAULTS = ("wrong-fallback-kind", "drop-aria-verb")
QCC_AL_ITEMS = [
    (f"nc{int(nc)}-ag{int(ag)}", (nc, ag))
    for nc, ag in product((False, True), repeat=2)
]
matrix(QUICK_COMMAND_CONNECT, "m144_qcc_decision_action_button_labels", (
    "export function formatDecisionActionButtonLabels({",
    "const safeName = sanitizeDisplayCopy(applicantName) || (kind === \"agent\" ? \"助手\" : \"新成员\");",
    "approveAriaLabel: `同意${safeName}加入`,",
    "denyAriaLabel: `拒绝${safeName}加入`,",
), observable_rows(computed_rows(QCC_AL_ITEMS, _qcc_action_labels_model), _qcc_action_labels_model, QCC_AL_FAULTS),
    _qcc_action_labels_model, QCC_AL_FAULTS, gap=600)


# 2. ConnectButton.tsx
def _cb_guard_model(state, fault):
    has_popup, same_source, same_origin, msg_type_ok, is_mobile_local = state
    if not has_popup and fault != "skip-popup-ref":
        msg_out = "ignore"
    elif not same_source and fault != "skip-source":
        msg_out = "ignore"
    elif not same_origin and fault != "skip-origin":
        msg_out = "ignore"
    elif not msg_type_ok and fault != "skip-type":
        msg_out = "ignore"
    else:
        msg_out = "accept"
    click_out = "block_mobile_local" if (is_mobile_local and fault != "allow-mobile-local") else "open_popup"
    return (msg_out, click_out)


CB_FAULTS = ("skip-popup-ref", "skip-source", "skip-origin", "skip-type", "allow-mobile-local")
CB_ITEMS = [
    (f"hp{int(hp)}-ss{int(ss)}-so{int(so)}-mt{int(mt)}-ml{int(ml)}", (hp, ss, so, mt, ml))
    for hp, ss, so, mt, ml in product((False, True), repeat=5)
]
matrix(CONNECT_BUTTON, "m144_cb_postmessage_origin_and_mobile_guard", (
    "if (!popupRef.current || event.source !== popupRef.current ||",
    "event.origin !== new URL(gatewayUrl).origin) return;",
    "if (event.data?.type === \"MAPR_CONNECT_RESPONSE\") {",
    "if (isMobileBrowser() && new URL(authUrl).hostname === \"127.0.0.1\") {",
), observable_rows(computed_rows(CB_ITEMS, _cb_guard_model), _cb_guard_model, CB_FAULTS),
    _cb_guard_model, CB_FAULTS, gap=2500)


# 3. CloudConnectPanel.tsx
def _ccp_state_model(state, fault):
    wizard, has_room, pending_create, has_req, has_seat = state
    show_head = (not wizard) if fault != "always-header" else True
    lock = (pending_create or has_req or has_seat) if fault != "skip-lock" else False
    step_view = "steps" if (has_room or fault == "show-steps-no-room") else "empty"
    return (show_head, lock, step_view)


CCP_FAULTS = ("always-header", "skip-lock", "show-steps-no-room")
CCP_ITEMS = [
    (f"w{int(w)}-hr{int(hr)}-pc{int(pc)}-rq{int(rq)}-hs{int(hs)}", (w, hr, pc, rq, hs))
    for w, hr, pc, rq, hs in product((False, True), repeat=5)
]
matrix(CLOUD_CONNECT_PANEL, "m144_ccp_wizard_and_lock_settings", (
    "{!wizard && <header className=\"wb-connect-head\">",
    "{roomId ? <CloudSteps key={`${roomId}:${preset.id}`}",
    "const lockSettings = invite.createInvite.isPending || Boolean(invite.requests.length) || Boolean(seat);",
    "const connectSteps = deriveCloudConnectSteps({",
), observable_rows(computed_rows(CCP_ITEMS, _ccp_state_model), _ccp_state_model, CCP_FAULTS),
    _ccp_state_model, CCP_FAULTS, gap=2000)


# 4. CommandBlock.tsx
def _cmdblk_model(state, fault):
    show_full = state[0]
    rendered = "full_command" if show_full else "safe_summary"
    if not show_full and fault == "render-full-by-default":
        rendered = "full_command"
    copied = "full_command" if fault != "copy-truncated-summary" else rendered
    return (rendered, copied)


CMDBLK_FAULTS = ("render-full-by-default", "copy-truncated-summary")
CMDBLK_ITEMS = [(f"full{int(f)}", (f,)) for f in (False, True)]
matrix(COMMAND_BLOCK, "m144_cmdblk_summary_default_copy_full", (
    "const [full, setFull] = useState(false);",
    "const preview = buildSafeCommandPreview(command);",
    "<CopyButton text={command} label=\"复制\" onCopied={onCopied} />",
    "<pre><code>{full ? command : preview.summary}</code></pre>",
), observable_rows(computed_rows(CMDBLK_ITEMS, _cmdblk_model), _cmdblk_model, CMDBLK_FAULTS),
    _cmdblk_model, CMDBLK_FAULTS, gap=600)


# 5. InstinctConnectCard.tsx
def _icc_model(state, fault):
    has_issued, step2_error, encrypted = state
    show_once = has_issued if fault != "drop-onetime-notice" else False
    step2_state = "upcoming" if (step2_error and fault != "pass-error-state") else "derived"
    local_note = encrypted if fault != "drop-encrypted-note" else False
    return (show_once, step2_state, local_note)


ICC_FAULTS = ("drop-onetime-notice", "pass-error-state", "drop-encrypted-note")
ICC_ITEMS = [
    (f"hi{int(hi)}-se{int(se)}-en{int(en)}", (hi, se, en))
    for hi, se, en in product((False, True), repeat=3)
]
matrix(INSTINCT_CONNECT_CARD, "m144_icc_onetime_secret_and_step_clamp", (
    "state: steps[1].state === \"error\" ? \"upcoming\" as const : steps[1].state,",
    "<strong>接入密钥只显示这一次</strong>",
    "{encrypted ? <p className=\"remote-mcp-local-note\">",
), observable_rows(computed_rows(ICC_ITEMS, _icc_model), _icc_model, ICC_FAULTS),
    _icc_model, ICC_FAULTS, gap=2000)


# 6. Group 3 CSS contracts (5 files)
matrix(COMMAND_PALETTE_CSS, "m144_css_command_palette_a11y", (
    ".command-palette button:focus-visible { outline: none; box-shadow: var(--focus-ring); }",
    "@media (max-width: 1023px) {",
    ".command-palette__item { min-height: 44px; }",
    "@media (prefers-reduced-motion: reduce) {",
    ".command-palette__item { transition: none; }",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1000)

matrix(ASSISTANT_ACTION_CSS, "m144_css_assistant_action_card_a11y", (
    "@media (max-width: 1023px) {",
    "min-height: 44px;",
    "@media (max-width: 767px) {",
    "@media (prefers-reduced-motion: reduce) {",
    "transition: none;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1500)

matrix(INLINE_DECISION_CSS, "m144_css_inline_decision_card_a11y", (
    ".wb-paper-room .strip .wb-decision-card__details-toggle { min-height: 44px; }",
    ".wb-paper-room .strip .wb-decision-card__actions .ui-glisse-button:focus-visible { box-shadow: var(--focus-ring); }",
    "@media (prefers-reduced-motion: reduce) {",
    "transition: none;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=2000)

matrix(CONNECT_DEMO_CSS, "m144_css_connect_demo_page_a11y", (
    "@media (max-width: 1023px) {",
    "min-height: 44px;",
    "@media (max-width: 767px) {",
    "@media (prefers-reduced-motion: reduce) {",
    "transition: none;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1500)

matrix(SETUP_PAGE_CSS, "m144_css_setup_page_a11y", (
    "@media (max-width: 1023px) {",
    "min-height: 44px;",
    "@media (max-width: 767px) {",
    "@media (prefers-reduced-motion: reduce) {",
    "transition: none;",
), observable_rows(computed_rows(CSS_A11Y_ITEMS, _css_a11y_model), _css_a11y_model, CSS_A11Y_FAULTS),
    _css_a11y_model, CSS_A11Y_FAULTS, gap=1500)


# 7. SetupPage.tsx
def _sp_activate_model(state, fault):
    has_room, busy, has_pw, setting_new, pw_ge10, has_group = state
    if (not has_room or busy or not has_pw) and fault != "skip-base-guard":
        return "noop"
    if setting_new and not pw_ge10 and fault != "skip-new-min-len":
        return "noop"
    if has_group and fault != "rebind-existing-group":
        return "skip_create_bind"
    return "create_and_bind"


SP_FAULTS = ("skip-base-guard", "skip-new-min-len", "rebind-existing-group")
SP_ITEMS = [
    (f"hr{int(hr)}-b{int(b)}-hp{int(hp)}-sn{int(sn)}-l{int(l)}-hg{int(hg)}", (hr, b, hp, sn, l, hg))
    for hr, b, hp, sn, l, hg in product((False, True), repeat=6)
]
matrix(SETUP_PAGE, "m144_sp_activate_passphrase_and_bind_guard", (
    "if (!room || busy || !password || (settingPassphrase && password.length < 10)) return;",
    "const key = await unlockOrCreateInboxKey(password);",
    "if (!room.xmtp_group_id) {",
    "await bindXmtpGroup(room.id, group.id);",
), observable_rows(computed_rows(SP_ITEMS, _sp_activate_model), _sp_activate_model, SP_FAULTS),
    _sp_activate_model, SP_FAULTS, gap=1200)


def _sp_error_cleanup_model(state, fault):
    is_identity_err, is_wrong_pw, stage_running = state
    if is_identity_err and is_wrong_pw and fault != "collapse-pw-error":
        msg = "incorrect_password"
    else:
        msg = "generic_error"
    stage_out = "failed" if (stage_running and fault != "leave-running") else "unchanged"
    closed = True if fault != "skip-finally-close" else False
    return (msg, stage_out, closed)


SP_EC_FAULTS = ("collapse-pw-error", "leave-running", "skip-finally-close")
SP_EC_ITEMS = [
    (f"ie{int(ie)}-wp{int(wp)}-sr{int(sr)}", (ie, wp, sr))
    for ie, wp, sr in product((False, True), repeat=3)
]
matrix(SETUP_PAGE, "m144_sp_error_mapping_and_cleanup", (
    "err instanceof XmtpIdentityError && err.code === \"incorrect-password\"",
    "prev.map((item) => (item.state === \"running\" ? { ...item, state: \"failed\" } : item)),",
    "} finally {",
    "client?.close();",
    "setBusy(false);",
), observable_rows(computed_rows(SP_EC_ITEMS, _sp_error_cleanup_model), _sp_error_cleanup_model, SP_EC_FAULTS),
    _sp_error_cleanup_model, SP_EC_FAULTS, gap=800)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
