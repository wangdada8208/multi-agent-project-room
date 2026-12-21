"""Bounded Wave 192C + Wave 193C frontend rooms, routines, permissions & panels contracts (model145).

Anchors only the 23 already-merged frontend/src/** files from:
- Wave 192C (0e30611): 11 files (activity, files, routines, room creation & templates)
- Wave 193C (b00bb14): 12 files (dialogue, knowledge, owner approvals, permissions, tasks)

Zero overlap with open PRs or sibling waves. All family IDs use ``m145_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave208a-frontend192c-193c-rooms-permissions-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

# Wave 192C (11 files)
ACTIVITY_CSS = "frontend/src/components/panels/ActivityPanel.css"
ACTIVITY_TSX = "frontend/src/components/panels/ActivityPanel.tsx"
ENCRYPTED_FILES_TSX = "frontend/src/components/panels/EncryptedFilesPanel.tsx"
FILES_TSX = "frontend/src/components/panels/FilesPanel.tsx"
ROUTINES_CSS = "frontend/src/components/panels/RoutinesPanel.css"
ROUTINES_TSX = "frontend/src/components/panels/RoutinesPanel.tsx"
CREATE_DRAWER_TSX = "frontend/src/components/rooms/CreateRoomDrawer.tsx"
ROOMS_CSS = "frontend/src/components/rooms/Rooms.css"
TEMPLATE_PICKER_TSX = "frontend/src/components/rooms/TemplatePicker.tsx"
TEMPLATE_PREVIEW_TSX = "frontend/src/components/rooms/TemplateRulesPreview.tsx"
ROOM_CREATION_DOMAIN = "frontend/src/lib/domain/roomCreationRoutines.ts"

# Wave 193C (12 files)
DIALOGUE_TSX = "frontend/src/components/panels/DialoguePanel.tsx"
KNOWLEDGE_TSX = "frontend/src/components/panels/KnowledgePanel.tsx"
OWNER_APPROVAL_TSX = "frontend/src/components/panels/OwnerApprovalPanel.tsx"
PERM_INVITE_TSX = "frontend/src/components/panels/PermissionsInviteSection.tsx"
PERM_MEMBERS_TSX = "frontend/src/components/panels/PermissionsMembersSection.tsx"
PERM_CSS = "frontend/src/components/panels/PermissionsPanel.css"
PERM_TSX = "frontend/src/components/panels/PermissionsPanel.tsx"
PERM_REDEMPTIONS_TSX = "frontend/src/components/panels/PermissionsRedemptionsSection.tsx"
PERM_RULES_TSX = "frontend/src/components/panels/PermissionsRulesSection.tsx"
ROOM_PANEL_CSS = "frontend/src/components/panels/RoomPanel.css"
TASKS_TSX = "frontend/src/components/panels/TasksPanel.tsx"
ROOM_PERM_DOMAIN = "frontend/src/lib/domain/roomPermissionsMembers.ts"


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
# Wave 192C (11 files)
# ==============================================================================

# 1. ActivityPanel.css
def _css_activity_tokens(state, fault):
    min_w_zero, surface_var, border_var, radius_var = state
    if not min_w_zero and fault != "skip-min-w":
        return "overflow_risk"
    if (not surface_var or not border_var or not radius_var) and fault != "skip-tokens":
        return "theme_drift"
    return "styled"


matrix(ACTIVITY_CSS, "m145_fe_activity_css_tokens", (
    ".room-activity {",
    "min-width: 0;",
    "color: var(--text-1);",
    ".room-activity__count {",
    "border-radius: var(--r-full);",
    "background: var(--bg-subtle);",
), observable_rows(
    computed_rows(bool_items(4), _css_activity_tokens),
    _css_activity_tokens,
    ("skip-min-w", "skip-tokens"),
), _css_activity_tokens, ("skip-min-w", "skip-tokens"))


# 2. ActivityPanel.tsx
def _fe_activity_integrity_tone(state, fault):
    has_tamper, checked_zero, unreachable, legacy_unverified = state
    if has_tamper and fault != "mask-tamper":
        return "danger"
    if (checked_zero or unreachable or legacy_unverified) and fault != "mask-warn":
        return "warn"
    return "ok"


matrix(ACTIVITY_TSX, "m145_fe_activity_integrity_tone", (
    "const hasTamper = !integrity.ok || integrity.issues.length > 0;",
    "const integrityTone = hasTamper ? \"danger\"",
    ": integrity.legacyUnverifiedCount > 0 || integrity.checkedPorts === 0 || integrity.unreachablePorts > 0",
    "? \"warn\" : \"ok\";",
), observable_rows(
    computed_rows(bool_items(4), _fe_activity_integrity_tone),
    _fe_activity_integrity_tone,
    ("mask-tamper", "mask-warn"),
), _fe_activity_integrity_tone, ("mask-tamper", "mask-warn"))


def _fe_activity_filters_and_labels(state, fault):
    has_own_app, has_own_status, has_own_kind, integrity_only = state
    if integrity_only and fault != "show-filters-when-locked":
        return "integrity_only"
    if not has_own_app and fault != "proto-app":
        return "fallback_app"
    if not has_own_status and fault != "proto-status":
        return "fallback_status"
    if not has_own_kind and fault != "proto-kind":
        return "fallback_kind"
    return "mapped"


matrix(ACTIVITY_TSX, "m145_fe_activity_has_own_label_guards", (
    "return Object.hasOwn(APP_LABEL, app) ? APP_LABEL[app] : \"其他应用\";",
    "return Object.hasOwn(STATUS_LABEL, status) ? STATUS_LABEL[status] : \"处理中\";",
    "return Object.hasOwn(KIND_LABEL, kind) ? KIND_LABEL[kind] : \"更新了房间活动\";",
), observable_rows(
    computed_rows(bool_items(4), _fe_activity_filters_and_labels),
    _fe_activity_filters_and_labels,
    ("show-filters-when-locked", "proto-app", "proto-status", "proto-kind"),
), _fe_activity_filters_and_labels, ("show-filters-when-locked", "proto-app", "proto-status", "proto-kind"))


# 3. EncryptedFilesPanel.tsx
def _fe_encrypted_files_filter(state, fault):
    same_room, has_attachment, has_sender_name = state
    if not same_room and fault != "leak-other-room":
        return "excluded"
    if not has_attachment and fault != "show-non-attachment":
        return "excluded"
    if not has_sender_name and fault != "blank-sender":
        return "fallback_member"
    return "rendered"


matrix(ENCRYPTED_FILES_TSX, "m145_fe_encrypted_files_room_isolation", (
    "const files = messages.filter((message) => message.room_id === roomId && resolveAttachment(message));",
    "const trust = encryptedFilesTrustCopy(files.length);",
    "<EncryptedAttachmentMessage message={message} senderLabel={message.sender_name || \"房间成员\"} inFileList />",
), observable_rows(
    computed_rows(bool_items(3), _fe_encrypted_files_filter),
    _fe_encrypted_files_filter,
    ("leak-other-room", "show-non-attachment", "blank-sender"),
), _fe_encrypted_files_filter, ("leak-other-room", "show-non-attachment", "blank-sender"))


# 4. FilesPanel.tsx
def _fe_files_preview_guard(state, fault):
    already_open, cached, fetch_ok, truncated, is_md = state
    if already_open and fault != "skip-collapse":
        return "collapsed"
    if cached and fault != "skip-cache":
        return "open_cached"
    if not fetch_ok and fault != "skip-error":
        return "error"
    if is_md:
        return "markdown_trunc" if truncated else "markdown_full"
    return "text_trunc" if truncated else "text_full"


matrix(FILES_TSX, "m145_fe_files_preview_lifecycle", (
    "async function togglePreview(file: RoomFile) {",
    "if (openPreviewId === file.id) {",
    "if (previews.has(file.id)) return;",
    "const truncated = full.length > ARTIFACT_PREVIEW_MAX_CHARS;",
    "text: truncated ? full.slice(0, ARTIFACT_PREVIEW_MAX_CHARS) : full,",
), observable_rows(
    computed_rows(bool_items(5), _fe_files_preview_guard),
    _fe_files_preview_guard,
    ("skip-collapse", "skip-cache", "skip-error"),
), _fe_files_preview_guard, ("skip-collapse", "skip-cache", "skip-error"))


# 5. RoutinesPanel.css
def _css_routines_card(state, fault):
    min_w_zero, border_token, full_quota_style = state
    if not min_w_zero and fault != "skip-min-w":
        return "overflow_risk"
    if not border_token and fault != "skip-border":
        return "drift"
    if full_quota_style:
        return "quota_full"
    return "quota_normal"


matrix(ROUTINES_CSS, "m145_fe_routines_css_tokens", (
    ".wb-routines {",
    "min-width: 0;",
    "border: 1px solid var(--border-2);",
    "background: var(--bg-surface);",
    ".wb-routines__quota[data-full=\"true\"] {",
), observable_rows(
    computed_rows(bool_items(3), _css_routines_card),
    _css_routines_card,
    ("skip-min-w", "skip-border"),
), _css_routines_card, ("skip-min-w", "skip-border"))


# 6. RoutinesPanel.tsx
def _fe_routines_create_guard(state, fault):
    is_owner, busy, under_quota, no_dup, has_room, has_assistant = state
    if not is_owner and fault != "allow-non-owner":
        return "readonly"
    if busy and fault != "allow-double-submit":
        return "busy_skip"
    if not under_quota and fault != "allow-over-quota":
        return "quota_err"
    if not no_dup and fault != "allow-dup-routine":
        return "dup_err"
    if (not has_room or not has_assistant) and fault != "allow-missing-target":
        return "disabled"
    return "saved"


matrix(ROUTINES_TSX, "m145_fe_routines_create_guards", (
    "if (busy) return;",
    "if (items.length >= MAX_ROUTINES_PER_ROOM) {",
    "if (existing.some((item) => item.id === definition.id)) {",
    "await persistRoutines([...existing, definition], \"已保存，助手会按安排运行。\");",
), observable_rows(
    computed_rows(bool_items(6), _fe_routines_create_guard),
    _fe_routines_create_guard,
    ("allow-non-owner", "allow-double-submit", "allow-over-quota", "allow-dup-routine", "allow-missing-target"),
), _fe_routines_create_guard, ("allow-non-owner", "allow-double-submit", "allow-over-quota", "allow-dup-routine", "allow-missing-target"))


def _fe_routines_owner_gate(state, fault):
    enabled, is_owner, confirm_delete = state
    if not enabled and fault != "render-disabled":
        return "null"
    if not is_owner and fault != "show-builder-non-owner":
        return "hint_only"
    if confirm_delete and fault != "skip-delete-confirm":
        return "confirm_delete"
    return "owner_controls"


matrix(ROUTINES_TSX, "m145_fe_routines_owner_and_delete_confirm", (
    "if (!enabled) return null;",
    "{!isOwner && (",
    "{isOwner && (",
    "disabled={busy || !roomId || assistants.length === 0}",
), observable_rows(
    computed_rows(bool_items(3), _fe_routines_owner_gate),
    _fe_routines_owner_gate,
    ("render-disabled", "show-builder-non-owner", "skip-delete-confirm"),
), _fe_routines_owner_gate, ("render-disabled", "show-builder-non-owner", "skip-delete-confirm"), gap=4800)


# 7. CreateRoomDrawer.tsx
def _fe_create_drawer_submit(state, fault):
    has_name, creating, has_template, customizing, has_draft = state
    if not has_name and fault != "allow-blank-name":
        return "validation_error"
    if creating and fault != "allow-close-while-creating":
        return "locked"
    if has_template and customizing and has_draft:
        return "create_with_overrides"
    if has_template:
        return "create_from_template"
    return "create_blank"


matrix(CREATE_DRAWER_TSX, "m145_fe_create_room_drawer_submit", (
    "const trimmedName = roomName.trim();",
    "if (!trimmedName) {",
    "selectedTplKey && customizing && overrideDraft",
    "? buildTemplateOverrides(overrideDraft)",
    "if (!creating) onClose();",
), observable_rows(
    computed_rows(bool_items(5), _fe_create_drawer_submit),
    _fe_create_drawer_submit,
    ("allow-blank-name", "allow-close-while-creating"),
), _fe_create_drawer_submit, ("allow-blank-name", "allow-close-while-creating"))


# 8. Rooms.css
def _css_rooms_accent(state, fault):
    accent_fg, shimmer_var, overflow_clip = state
    if not accent_fg and fault != "skip-accent":
        return "contrast_fail"
    if (not shimmer_var or not overflow_clip) and fault != "skip-skeleton":
        return "skeleton_drift"
    return "ok"


matrix(ROOMS_CSS, "m145_fe_rooms_css_contrast_and_skeleton", (
    ".wb-create-drawer .ui-button--primary[data-variant=\"filled\"] {",
    "color: var(--accent-fg);",
    ".wb-rooms-skeleton__line {",
    "overflow: hidden;",
    "background: var(--bg-subtle);",
), observable_rows(
    computed_rows(bool_items(3), _css_rooms_accent),
    _css_rooms_accent,
    ("skip-accent", "skip-skeleton"),
), _css_rooms_accent, ("skip-accent", "skip-skeleton"))


# 9. TemplatePicker.tsx
def _fe_template_picker_keys(state, fault):
    at_start, at_end, nav_next, nav_prev, is_home, is_end = state
    if is_home:
        return "first"
    if is_end:
        return "last"
    if nav_next:
        return "clamp_last" if (at_end and fault != "overflow-next") else "next"
    if nav_prev:
        return "clamp_first" if (at_start and fault != "underflow-prev") else "prev"
    return "noop"


matrix(TEMPLATE_PICKER_TSX, "m145_fe_template_picker_radio_roving", (
    "const bounded = Math.max(0, Math.min(options.length - 1, nextIndex));",
    "if (event.key === \"ArrowRight\" || event.key === \"ArrowDown\") {",
    "else if (event.key === \"ArrowLeft\" || event.key === \"ArrowUp\") {",
    "else if (event.key === \"Home\") {",
    "else if (event.key === \"End\") {",
), observable_rows(
    computed_rows(bool_items(6), _fe_template_picker_keys),
    _fe_template_picker_keys,
    ("overflow-next", "underflow-prev"),
), _fe_template_picker_keys, ("overflow-next", "underflow-prev"))


# 10. TemplateRulesPreview.tsx
def _fe_template_preview_state(state, fault):
    has_template, has_details, customizing, has_rounds = state
    if not has_template and fault != "skip-blank-fallback":
        return "blank_card"
    if customizing and fault != "skip-custom-editor":
        return "editor_open"
    if has_details and has_rounds:
        return "summary_with_details_rounds"
    if has_details:
        return "summary_with_details"
    return "summary_basic"


matrix(TEMPLATE_PREVIEW_TSX, "m145_fe_template_rules_preview_modes", (
    "if (!template) {",
    "const hasAdvancedDetails = roles.length > 0 || scopeEntries.length > 0 || notes.length > 0;",
    "const askCount = scopeEntries.filter(([, decision]) => decision === \"ask\").length;",
    "const cannotCount = scopeEntries.filter(([, decision]) => decision === \"cannot\").length;",
), observable_rows(
    computed_rows(bool_items(4), _fe_template_preview_state),
    _fe_template_preview_state,
    ("skip-blank-fallback", "skip-custom-editor"),
), _fe_template_preview_state, ("skip-blank-fallback", "skip-custom-editor"))


# 11. roomCreationRoutines.ts (3 rich families, ~80 cases)
def _rcr_clamp_rounds(state, fault):
    is_empty, is_finite, below_min, above_max = state
    if is_empty and fault != "skip-empty":
        return "undefined"
    if not is_finite and fault != "skip-finite":
        return "undefined"
    if below_min and fault != "skip-min":
        return "clamp_1"
    if above_max and fault != "skip-max":
        return "clamp_64"
    return "rounded"


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_clamp_room_rounds", (
    "export const MIN_ROOM_ROUNDS = 1;",
    "export const MAX_ROOM_ROUNDS = 64;",
    "export function clampRoomRounds(raw: string | number | undefined | null): number | undefined {",
    "if (!Number.isFinite(numeric)) return undefined;",
    "return Math.min(MAX_ROOM_ROUNDS, Math.max(MIN_ROOM_ROUNDS, Math.round(numeric)));",
), observable_rows(
    computed_rows(bool_items(4), _rcr_clamp_rounds),
    _rcr_clamp_rounds,
    ("skip-empty", "skip-finite", "skip-min", "skip-max"),
), _rcr_clamp_rounds, ("skip-empty", "skip-finite", "skip-min", "skip-max"), gap=6000)


def _rcr_routine_empty_state(state, fault):
    is_owner, has_assistant = state
    if not is_owner and fault != "allow-non-owner":
        return "readonly"
    if not has_assistant and fault != "allow-no-assistant":
        return "need_assistant"
    return "can_create"


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_describe_routine_empty_state", (
    "export function describeRoutineEmptyState(input: {",
    "if (!input.isOwner) {",
    "if (input.assistantCount <= 0) {",
    "canCreate: true,",
), observable_rows(
    computed_rows(bool_items(2), _rcr_routine_empty_state),
    _rcr_routine_empty_state,
    ("allow-non-owner", "allow-no-assistant"),
), _rcr_routine_empty_state, ("allow-non-owner", "allow-no-assistant"))


def _rcr_activity_bucket(state, fault):
    has_iso, finite_iso, finite_now, is_today, is_yesterday = state
    if (not has_iso or not finite_iso or not finite_now) and fault != "skip-invalid":
        return "undated"
    if is_today and fault != "skip-today":
        return "today"
    if is_yesterday and fault != "skip-yesterday":
        return "yesterday"
    return "earlier"


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_classify_activity_bucket", (
    "export function classifyActivityBucket(",
    "if (!iso) return \"undated\";",
    "if (!Number.isFinite(parsed) || !Number.isFinite(nowMs)) return \"undated\";",
    "if (itemStart >= todayStart) return \"today\";",
    "if (itemStart >= todayStart - 86_400_000) return \"yesterday\";",
), observable_rows(
    computed_rows(bool_items(5), _rcr_activity_bucket),
    _rcr_activity_bucket,
    ("skip-invalid", "skip-today", "skip-yesterday"),
), _rcr_activity_bucket, ("skip-invalid", "skip-today", "skip-yesterday"))


def _rcr_quota_summary(state, fault):
    finite_max, finite_used, used_ge_limit = state
    if not finite_max and fault != "skip-max-fallback":
        return "default_limit"
    if not finite_used and fault != "skip-used-fallback":
        return "zero_used"
    if used_ge_limit and fault != "skip-full":
        return "full"
    return "available"


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_routine_quota_summary", (
    "export function routineQuotaSummary(input: {",
    "const limit = Math.max(1, Math.round(Number.isFinite(input.maxAllowed) ? Number(input.maxAllowed) : DEFAULT_MAX_ROUTINES));",
    "const used = Math.max(0, Math.round(Number.isFinite(input.currentCount) ? input.currentCount : 0));",
    "const full = used >= limit;",
), observable_rows(
    computed_rows(bool_items(3), _rcr_quota_summary),
    _rcr_quota_summary,
    ("skip-max-fallback", "skip-used-fallback", "skip-full"),
), _rcr_quota_summary, ("skip-max-fallback", "skip-used-fallback", "skip-full"))


# ==============================================================================
# Wave 193C (12 files)
# ==============================================================================

# 12. DialoguePanel.tsx
def _fe_dialogue_start_guard(state, fault):
    loading, has_topic, two_online, res_ok, rpc_err = state
    if (loading or not has_topic or not two_online) and fault != "skip-disabled":
        return "disabled"
    if not res_ok and fault != "skip-http":
        return "connect_error"
    if rpc_err and fault != "skip-rpc-err":
        return "rpc_error"
    return "active"


matrix(DIALOGUE_TSX, "m145_fe_dialogue_rpc_and_start_guards", (
    "if (!res.ok) throw new Error(\"暂时无法连接对话服务，请稍后重试。\");",
    "if (data.error) throw new Error(data.error.message ?? \"操作未完成，请重试。\");",
    "if (!topic.trim()) return;",
    "disabled={loading || !topic.trim() || onlineAgents.length < 2}",
), observable_rows(
    computed_rows(bool_items(5), _fe_dialogue_start_guard),
    _fe_dialogue_start_guard,
    ("skip-disabled", "skip-http", "skip-rpc-err"),
), _fe_dialogue_start_guard, ("skip-disabled", "skip-http", "skip-rpc-err"), gap=7200)


# 13. KnowledgePanel.tsx
def _fe_knowledge_draft_guard(state, fault):
    has_title, title_bounded, has_content, content_bounded = state
    if (not has_title or not title_bounded) and fault != "skip-title":
        return "null"
    if (not has_content or not content_bounded) and fault != "skip-content":
        return "null"
    return "draft"


matrix(KNOWLEDGE_TSX, "m145_fe_knowledge_draft_bounds", (
    "export function knowledgeDraft(title: string, content: string) {",
    "const draft = { title: title.trim(), content: content.trim() };",
    "return draft.title && draft.title.length <= 256 && draft.content && draft.content.length <= 65536 ? draft : null;",
), observable_rows(
    computed_rows(bool_items(4), _fe_knowledge_draft_guard),
    _fe_knowledge_draft_guard,
    ("skip-title", "skip-content"),
), _fe_knowledge_draft_guard, ("skip-title", "skip-content"))


def _fe_knowledge_submit_guard(state, fault):
    encrypted, can_create, not_submitting, valid_draft = state
    if encrypted and fault != "leak-encrypted":
        return "encrypted_empty"
    if not can_create and fault != "allow-readonly":
        return "ignored"
    if not not_submitting and fault != "allow-double-submit":
        return "ignored"
    if not valid_draft and fault != "allow-invalid":
        return "input_error"
    return "mutated"


matrix(KNOWLEDGE_TSX, "m145_fe_knowledge_submit_and_encrypted_gate", (
    "if (!canCreate || submitting.current) return;",
    "const draft = knowledgeDraft(String(fields.get(\"title\") ?? \"\"), String(fields.get(\"content\") ?? \"\"));",
    "if (!draft) {",
    "if (encrypted) return <div className=\"room-panel\">",
), observable_rows(
    computed_rows(bool_items(4), _fe_knowledge_submit_guard),
    _fe_knowledge_submit_guard,
    ("leak-encrypted", "allow-readonly", "allow-double-submit", "allow-invalid"),
), _fe_knowledge_submit_guard, ("leak-encrypted", "allow-readonly", "allow-double-submit", "allow-invalid"))


# 14. OwnerApprovalPanel.tsx
def _fe_owner_approval_actions(state, fault):
    is_pending, is_expired, is_approved, is_awaiting_receipt, is_uncertain = state
    if is_pending and not is_expired:
        return "decide_and_deny"
    if is_approved and fault != "hide-deny-approved":
        return "deny_only"
    if is_awaiting_receipt and fault != "hide-resend":
        return "resend_only"
    if is_uncertain and fault != "auto-retry-uncertain":
        return "manual_only"
    return "none"


matrix(OWNER_APPROVAL_TSX, "m145_fe_owner_approval_consent_actions", (
    "const expired = isExpired(consent);",
    "const canDecide = consent.status === \"pending\" && !expired;",
    "const canDeny = canDecide || consent.status === \"approved\";",
    "const canResend = consent.status === \"awaiting_receipt\";",
    "该动作结果不明，需人工对账确认——不会自动重试。",
), observable_rows(
    computed_rows(bool_items(5), _fe_owner_approval_actions),
    _fe_owner_approval_actions,
    ("hide-deny-approved", "hide-resend", "auto-retry-uncertain"),
), _fe_owner_approval_actions, ("hide-deny-approved", "hide-resend", "auto-retry-uncertain"), gap=6000)


# 15. PermissionsInviteSection.tsx
def _fe_perm_invite_status(state, fault):
    revoked, remaining_pos, is_expired, can_direct_add = state
    if revoked and fault != "skip-revoked":
        return "revoked"
    if not remaining_pos and fault != "skip-exhausted":
        return "exhausted"
    if is_expired and fault != "skip-expired":
        return "expired"
    if can_direct_add:
        return "active_direct_ok"
    return "active_direct_locked"


matrix(PERM_INVITE_TSX, "m145_fe_perm_invite_status_and_direct_add", (
    "if (inv.revoked_at) return \"已吊销\";",
    "const remaining = (inv.max_uses ?? 1) - (inv.use_count ?? 0);",
    "if (remaining <= 0) return \"已用完\";",
    "if (inv.is_expired) return \"已过期\";",
), observable_rows(
    computed_rows(bool_items(4), _fe_perm_invite_status),
    _fe_perm_invite_status,
    ("skip-revoked", "skip-exhausted", "skip-expired"),
), _fe_perm_invite_status, ("skip-revoked", "skip-exhausted", "skip-expired"))


# 16. PermissionsMembersSection.tsx
def _fe_perm_members_revocation_banner(state, fault):
    is_owner, is_encrypted, has_active_rev, has_target_addr, busy = state
    if is_encrypted and has_active_rev and fault != "hide-rev-banner":
        if has_target_addr and not busy:
            return "banner_retry_enabled"
        return "banner_wait"
    if is_owner and fault != "hide-owner-controls":
        return "owner_manage"
    return "member_view"


matrix(PERM_MEMBERS_TSX, "m145_fe_perm_members_revocation_banner", (
    "{isEncrypted && activeRevocations.length > 0 && (",
    "const canRetry = Boolean(revocation.target_xmtp_address) && revocationBusyId !== revocation.id;",
    "disabled={!canRetry || Boolean(removingId)}",
    "disabled={removingId === m.user_id || revocationBusyId !== null}",
), observable_rows(
    computed_rows(bool_items(5), _fe_perm_members_revocation_banner),
    _fe_perm_members_revocation_banner,
    ("hide-rev-banner", "hide-owner-controls"),
), _fe_perm_members_revocation_banner, ("hide-rev-banner", "hide-owner-controls"), gap=7200)


# 17. PermissionsPanel.css
def _css_perm_trust_banner(state, fault):
    min_w_zero, jade_border, jade_bg = state
    if not min_w_zero and fault != "skip-min-w":
        return "overflow"
    if (not jade_border or not jade_bg) and fault != "skip-jade":
        return "semantic_drift"
    return "ok"


matrix(PERM_CSS, "m145_fe_perm_css_trust_banner_tokens", (
    ".permissions-panel {",
    "min-width: 0;",
    ".permissions-trust-banner {",
    "border: 1px solid var(--jade-border);",
    "background: var(--jade-bg);",
    "color: var(--jade);",
), observable_rows(
    computed_rows(bool_items(3), _css_perm_trust_banner),
    _css_perm_trust_banner,
    ("skip-min-w", "skip-jade"),
), _css_perm_trust_banner, ("skip-min-w", "skip-jade"))


# 18. PermissionsPanel.tsx
def _fe_perm_remove_member_flow(state, fault):
    needs_confirm, confirmed, delete_ok, has_revocations, settled = state
    if needs_confirm and not confirmed and fault != "skip-confirm":
        return "prompt_confirm"
    if not delete_ok and fault != "skip-delete-err":
        return "retry_error"
    if not has_revocations:
        return "done"
    if settled and fault != "skip-settle-msg":
        return "done_verified"
    return "partial_retry_banner"


matrix(PERM_TSX, "m145_fe_perm_panel_removal_settlement", (
    "if (plan === \"needs-confirm\" && confirmRemoveId !== member.user_id) {",
    "const created = (data.revocations ?? []).filter((row) => row.status === \"revoking\");",
    "if (created.length === 0) {",
    "const settled = await settleRevocations(created);",
    "if (settled) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_perm_remove_member_flow),
    _fe_perm_remove_member_flow,
    ("skip-confirm", "skip-delete-err", "skip-settle-msg"),
), _fe_perm_remove_member_flow, ("skip-confirm", "skip-delete-err", "skip-settle-msg"))


# 19. PermissionsRedemptionsSection.tsx
def _fe_perm_redemption_display(state, fault):
    is_agent, has_display_name, is_busy = state
    if is_busy and fault != "allow-double-click":
        return "disabled"
    if is_agent:
        return "agent_named" if has_display_name else "agent_fallback"
    return "human"


matrix(PERM_REDEMPTIONS_TSX, "m145_fe_perm_redemptions_decision_guard", (
    "const applicant = red.kind === \"human\" ? applicantIdentityFrom(red) : null;",
    "disabled={redemptionBusyId === red.id}",
    "onClick={() => void handleDecideRedemption(red, \"approve\")}",
    "onClick={() => void handleDecideRedemption(red, \"deny\")}",
), observable_rows(
    computed_rows(bool_items(3), _fe_perm_redemption_display),
    _fe_perm_redemption_display,
    ("allow-double-click",),
), _fe_perm_redemption_display, ("allow-double-click",))


# 20. PermissionsRulesSection.tsx
def _fe_perm_rules_section_state(state, fault):
    no_saved, has_warning, saving, has_version = state
    if saving and fault != "allow-save-while-busy":
        return "saving_disabled"
    if no_saved and fault != "hide-overwrite-warn":
        return "overwrite_warn"
    if has_warning and fault != "hide-validation-warn":
        return "validation_warn"
    if has_version:
        return "tech_version_shown"
    return "editable"


matrix(PERM_RULES_TSX, "m145_fe_perm_rules_warnings_and_lock", (
    "const validation = useMemo(() => validateHouseRuleDraft(hrScopes, hrNotes), [hrScopes, hrNotes]);",
    "{savedSettings == null && (",
    "{validation.warningText && (",
    "disabled={savingRules}",
    "{settingsVersion != null && (",
), observable_rows(
    computed_rows(bool_items(4), _fe_perm_rules_section_state),
    _fe_perm_rules_section_state,
    ("allow-save-while-busy", "hide-overwrite-warn", "hide-validation-warn"),
), _fe_perm_rules_section_state, ("allow-save-while-busy", "hide-overwrite-warn", "hide-validation-warn"), gap=6000)


# 21. RoomPanel.css
def _css_room_panel_tokens(state, fault):
    min_w_zero, border_token, surface_token = state
    if not min_w_zero and fault != "skip-min-w":
        return "overflow"
    if (not border_token or not surface_token) and fault != "skip-surface":
        return "drift"
    return "ok"


matrix(ROOM_PANEL_CSS, "m145_fe_room_panel_css_tokens", (
    ".room-panel__list {",
    "min-width: 0;",
    ".room-panel__summary-bar {",
    "border-radius: var(--r-lg);",
    "background: var(--bg-subtle);",
    "background: var(--bg-surface);",
), observable_rows(
    computed_rows(bool_items(3), _css_room_panel_tokens),
    _css_room_panel_tokens,
    ("skip-min-w", "skip-surface"),
), _css_room_panel_tokens, ("skip-min-w", "skip-surface"))


# 22. TasksPanel.tsx
def _fe_tasks_approval_guard(state, fault):
    is_rec, is_pending, valid_risk, low_risk, confirmed = state
    if (not is_rec or not is_pending or not valid_risk) and fault != "skip-parse":
        return "filtered_out"
    if not low_risk and not confirmed and fault != "skip-confirm-high":
        return "prompt_confirm"
    return "submit_approve"


matrix(TASKS_TSX, "m145_fe_tasks_approval_risk_confirmation", (
    "if (!isRecord(row) || typeof row.id !== \"string\" || typeof row.room_id !== \"string\"",
    "if (deciding.current) return;",
    "if (!lowRisk && !confirm) {",
    "setConfirm(true);",
    "decision.mutate();",
), observable_rows(
    computed_rows(bool_items(5), _fe_tasks_approval_guard),
    _fe_tasks_approval_guard,
    ("skip-parse", "skip-confirm-high"),
), _fe_tasks_approval_guard, ("skip-parse", "skip-confirm-high"))


# 23. roomPermissionsMembers.ts (5 rich families, ~150 cases)
def _rpm_summarize_invite(state, fault):
    is_revoked, remaining_pos, is_expired, is_viewer, needs_approval = state
    if is_revoked and fault != "skip-revoked":
        return "revoked"
    if not remaining_pos and fault != "skip-exhausted":
        return "exhausted"
    if is_expired and fault != "skip-expired":
        return "expired"
    if is_viewer:
        return "active_viewer_approval" if needs_approval else "active_viewer"
    return "active_member_approval" if needs_approval else "active_member"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_summarize_invite", (
    "export function summarizeInvite(invite: InviteLike | null | undefined, nowMs?: number): InviteSummary {",
    "if (isRevoked) {",
    "if (remainingUses <= 0) {",
    "if (isExpired) {",
    "canRevoke: true,",
), observable_rows(
    computed_rows(bool_items(5), _rpm_summarize_invite),
    _rpm_summarize_invite,
    ("skip-revoked", "skip-exhausted", "skip-expired"),
), _rpm_summarize_invite, ("skip-revoked", "skip-exhausted", "skip-expired"))


def _rpm_forbidden_scope(state, fault):
    is_str, non_empty, exact_match, prefix_match = state
    if not is_str and fault != "skip-type":
        return False
    if not non_empty and fault != "skip-empty":
        return False
    if exact_match and fault != "allow-exact":
        return True
    if prefix_match and fault != "allow-prefix":
        return True
    return False


matrix(ROOM_PERM_DOMAIN, "m145_rpm_is_forbidden_rule_scope", (
    "export function isForbiddenRuleScope(scope: unknown): boolean {",
    "if (typeof scope !== \"string\") return false;",
    "if (FORBIDDEN_EXACT.has(norm)) return true;",
    "return FORBIDDEN_PREFIXES.some((prefix) => norm.startsWith(prefix));",
), observable_rows(
    computed_rows(bool_items(4), _rpm_forbidden_scope),
    _rpm_forbidden_scope,
    ("skip-type", "skip-empty", "allow-exact", "allow-prefix"),
), _rpm_forbidden_scope, ("skip-type", "skip-empty", "allow-exact", "allow-prefix"))


def _rpm_validate_house_rule_draft(state, fault):
    non_empty, is_forbidden, valid_pattern, is_dup, is_cannot = state
    if not non_empty:
        return "skip"
    if is_forbidden and fault != "allow-forbidden":
        return "forbidden"
    if not valid_pattern and fault != "allow-invalid":
        return "invalid"
    if is_dup and fault != "allow-dup":
        return "duplicate"
    return "cannot" if is_cannot else "ask"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_validate_house_rule_draft", (
    "export function validateHouseRuleDraft(",
    "if (isForbiddenRuleScope(raw)) {",
    "if (!SCOPE_PATTERN.test(raw)) {",
    "if (seen.has(raw)) {",
    "decision: row.decision === \"cannot\" ? \"cannot\" : \"ask\",",
), observable_rows(
    computed_rows(bool_items(5), _rpm_validate_house_rule_draft),
    _rpm_validate_house_rule_draft,
    ("allow-forbidden", "allow-invalid", "allow-dup"),
), _rpm_validate_house_rule_draft, ("allow-forbidden", "allow-invalid", "allow-dup"))


def _rpm_present_member(state, fault):
    is_encrypted, has_eth_addr, is_owner, is_assistant = state
    if not is_encrypted:
        enc = "none"
    elif has_eth_addr and fault != "skip-addr-ready":
        enc = "ready"
    else:
        enc = "pending"
    if is_owner:
        role = "owner"
    elif is_assistant and fault != "skip-assistant-label":
        role = "assistant"
    else:
        role = "member"
    return (enc, role)


matrix(ROOM_PERM_DOMAIN, "m145_rpm_present_room_member", (
    "export function presentRoomMember(member: RoomMemberLike, isEncrypted: boolean): MemberPresentation {",
    "const encryptionStatus: MemberPresentation[\"encryptionStatus\"] = !isEncrypted",
    "roleLabel: isAssistant && role !== \"owner\" ? \"助手\" : PLAIN_ROLE_LABELS[role],",
), observable_rows(
    computed_rows(bool_items(4), _rpm_present_member),
    _rpm_present_member,
    ("skip-addr-ready", "skip-assistant-label"),
), _rpm_present_member, ("skip-addr-ready", "skip-assistant-label"))


def _rpm_owner_consent_counts(state, fault):
    is_pending, is_expired_ts, is_awaiting_receipt, is_uncertain = state
    if is_pending and is_expired_ts and fault != "ignore-expiry":
        return "expired"
    if is_pending:
        return "pending"
    if is_awaiting_receipt and fault != "ignore-receipt":
        return "awaiting_receipt"
    if is_uncertain and fault != "ignore-uncertain":
        return "uncertain"
    return "other"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_summarize_owner_consents", (
    "export function summarizeOwnerConsents(",
    "const isExp = status === \"pending\" && expTs !== null && expTs <= now;",
    "if (isExp || status === \"expired\") expired += 1;",
    "else if (status === \"pending\") pending += 1;",
    "const actionable = pending + uncertain + awaitingReceipt;",
), observable_rows(
    computed_rows(bool_items(4), _rpm_owner_consent_counts),
    _rpm_owner_consent_counts,
    ("ignore-expiry", "ignore-receipt", "ignore-uncertain"),
), _rpm_owner_consent_counts, ("ignore-expiry", "ignore-receipt", "ignore-uncertain"))


def _rpm_knowledge_summary(state, fault):
    encrypted, zero_count, has_more = state
    if encrypted and fault != "leak-encrypted-count":
        return "encrypted"
    if zero_count and fault != "skip-empty-headline":
        return "empty"
    if has_more and fault != "skip-more-label":
        return "has_more"
    return "exact_count"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_summarize_room_knowledge", (
    "export function summarizeRoomKnowledge(",
    "if (encrypted) {",
    "count: 0,",
    "headline: safeCount === 0",
    ": hasMore",
), observable_rows(
    computed_rows(bool_items(3), _rpm_knowledge_summary),
    _rpm_knowledge_summary,
    ("leak-encrypted-count", "skip-empty-headline", "skip-more-label"),
), _rpm_knowledge_summary, ("leak-encrypted-count", "skip-empty-headline", "skip-more-label"))


def _rpm_mask_invite_token(state, fault):
    is_str, non_empty, len_gt_4 = state
    if not is_str and fault != "skip-type":
        return "unknown"
    if not non_empty and fault != "skip-empty":
        return "unknown"
    if len_gt_4 and fault != "reveal-full-token":
        return "last_4"
    return "short_mask"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_mask_invite_token", (
    "export function maskInviteToken(token: unknown): string {",
    "if (typeof token !== \"string\") return \"尾号未知\";",
    "if (!cleaned) return \"尾号未知\";",
    "if (chars.length <= 4) return `尾号 ${chars.join(\"\")}`;",
    "return `尾号 ${chars.slice(-4).join(\"\")}`;",
), observable_rows(
    computed_rows(bool_items(3), _rpm_mask_invite_token),
    _rpm_mask_invite_token,
    ("skip-type", "skip-empty", "reveal-full-token"),
), _rpm_mask_invite_token, ("skip-type", "skip-empty", "reveal-full-token"))


# ==============================================================================
# Additional deep Wave 192C + Wave 193C domain & panel invariants (+~180 cases)
# ==============================================================================

def _rcr_resolve_archetype(state, fault):
    has_tpl, is_review, is_brainstorm, is_debate, is_dev = state
    if not has_tpl and fault != "skip-null":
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


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_resolve_template_archetype", (
    "export function resolveTemplateArchetype(",
    "if (!template) return \"blank\";",
    "return \"code_review\";",
    "return \"brainstorm\";",
    "return \"debate\";",
    "return \"dev_team\";",
    "return \"custom\";",
), observable_rows(
    computed_rows(bool_items(5), _rcr_resolve_archetype),
    _rcr_resolve_archetype,
    ("skip-null", "skip-review", "skip-brainstorm", "skip-debate", "skip-dev"),
), _rcr_resolve_archetype, ("skip-null", "skip-review", "skip-brainstorm", "skip-debate", "skip-dev"))


def _rcr_move_radio_index(state, fault):
    has_options, is_next, is_prev, is_home, is_end = state
    if not has_options and fault != "skip-empty":
        return "null"
    if is_next:
        return "next_clamped"
    if is_prev:
        return "prev_clamped"
    if is_home and fault != "skip-home":
        return "home"
    if is_end and fault != "skip-end":
        return "end"
    return "null"


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_move_template_radio_index", (
    "export function moveTemplateRadioIndex(",
    "if (totalOptions <= 0) return null;",
    "return Math.min(totalOptions - 1, clampedCurrent + 1);",
    "return Math.max(0, clampedCurrent - 1);",
    "case \"Home\":",
    "case \"End\":",
), observable_rows(
    computed_rows(bool_items(5), _rcr_move_radio_index),
    _rcr_move_radio_index,
    ("skip-empty", "skip-home", "skip-end"),
), _rcr_move_radio_index, ("skip-empty", "skip-home", "skip-end"))


def _rcr_summarize_room_files(state, fault):
    has_files, has_positive_size, has_previewable = state
    if not has_files and fault != "skip-empty":
        return "empty_copy"
    if has_previewable and fault != "skip-preview-count":
        return "with_preview_count"
    if has_positive_size:
        return "with_size"
    return "zero_size"


matrix(ROOM_CREATION_DOMAIN, "m145_rcr_summarize_room_files", (
    "export function summarizeRoomFiles(",
    "if (Number.isFinite(file.size) && file.size > 0) totalBytes += file.size;",
    "if (isPreviewableTextFile(file.filename, file.size)) previewableCount += 1;",
    "const summaryText = count === 0",
), observable_rows(
    computed_rows(bool_items(3), _rcr_summarize_room_files),
    _rcr_summarize_room_files,
    ("skip-empty", "skip-preview-count"),
), _rcr_summarize_room_files, ("skip-empty", "skip-preview-count"))


def _rpm_compare_members(state, fault):
    cat_diff, ready_diff, name_diff, id_diff = state
    if cat_diff and fault != "skip-cat":
        return "by_category"
    if ready_diff and fault != "skip-ready":
        return "by_encryption_ready"
    if name_diff and fault != "skip-name":
        return "by_name"
    if id_diff and fault != "skip-id":
        return "by_id"
    return "tie"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_compare_room_members_order", (
    "export function compareRoomMembers(a: RoomMemberLike, b: RoomMemberLike): number {",
    "const catDiff = CATEGORY_RANK[memberCategoryOf(a)] - CATEGORY_RANK[memberCategoryOf(b)];",
    "if (readyA !== readyB) return readyA - readyB;",
    "const nameDiff = nameA.localeCompare(nameB, \"zh-CN\");",
    "if (idA < idB) return -1;",
), observable_rows(
    computed_rows(bool_items(4), _rpm_compare_members),
    _rpm_compare_members,
    ("skip-cat", "skip-ready", "skip-name", "skip-id"),
), _rpm_compare_members, ("skip-cat", "skip-ready", "skip-name", "skip-id"))


def _rpm_relative_expiry(state, fault):
    valid_ts, future, under_min, under_hour, under_48h = state
    if not valid_ts and fault != "skip-invalid":
        return "long_lived"
    if not future and fault != "skip-expired":
        return "expired"
    if under_min and fault != "skip-soon":
        return "soon"
    if under_hour and fault != "skip-minutes":
        return "minutes"
    if under_48h and fault != "skip-hours":
        return "hours"
    return "days_or_long"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_format_relative_expiry", (
    "export function formatRelativeExpiry(expiresAt: unknown, nowMs?: number): string {",
    "if (ts === null) return \"长期有效\";",
    "if (diffMs <= 0) return \"已过期\";",
    "if (diffMs < 60_000) return \"即将失效\";",
    "if (minutes < 60) return `${minutes} 分钟后失效`;",
    "if (hours < 48) return `${hours} 小时后失效`;",
), observable_rows(
    computed_rows(bool_items(5), _rpm_relative_expiry),
    _rpm_relative_expiry,
    ("skip-invalid", "skip-expired", "skip-soon", "skip-minutes", "skip-hours"),
), _rpm_relative_expiry, ("skip-invalid", "skip-expired", "skip-soon", "skip-minutes", "skip-hours"))


def _rpm_safe_display_text(state, fault):
    is_str, non_empty, within_limit, limit_gt_1 = state
    if not is_str and fault != "skip-type":
        return "empty"
    if not non_empty and fault != "skip-blank":
        return "empty"
    if within_limit:
        return "full"
    if not limit_gt_1 and fault != "skip-min-ellipsis":
        return "ellipsis_only"
    return "truncated"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_safe_display_text", (
    "export function safeDisplayText(value: unknown, maxLen = MAX_DISPLAY_LENGTH): string {",
    "if (typeof value !== \"string\") return \"\";",
    "if (!cleaned) return \"\";",
    "if (chars.length <= limit) return cleaned;",
    "if (limit <= 1) return \"…\";",
), observable_rows(
    computed_rows(bool_items(4), _rpm_safe_display_text),
    _rpm_safe_display_text,
    ("skip-type", "skip-blank", "skip-min-ellipsis"),
), _rpm_safe_display_text, ("skip-type", "skip-blank", "skip-min-ellipsis"))


def _rpm_summarize_tasks(state, fault):
    empty, input_required, terminal = state
    if empty and fault != "skip-empty":
        return "empty_headline"
    if input_required and fault != "skip-review":
        return "awaiting_review"
    if terminal and fault != "skip-completed":
        return "completed"
    return "in_progress"


matrix(ROOM_PERM_DOMAIN, "m145_rpm_summarize_room_tasks", (
    "export function summarizeRoomTasks(tasks: ReadonlyArray<TaskLike> | null | undefined): RoomTaskCounts {",
    "if (status === \"input_required\") awaitingReview += 1;",
    "else if (status === \"completed\" || status === \"failed\" || status === \"canceled\") completed += 1;",
    "else inProgress += 1;",
), observable_rows(
    computed_rows(bool_items(3), _rpm_summarize_tasks),
    _rpm_summarize_tasks,
    ("skip-empty", "skip-review", "skip-completed"),
), _rpm_summarize_tasks, ("skip-empty", "skip-review", "skip-completed"))


def _fe_knowledge_parse_guards(state, fault):
    is_rec, has_str_fields, has_docs_arr, has_bool_more = state
    if not is_rec and fault != "skip-rec":
        return "throw"
    if not has_str_fields and fault != "skip-str":
        return "throw"
    if not has_docs_arr and fault != "skip-arr":
        return "throw"
    if not has_bool_more and fault != "skip-more":
        return "throw"
    return "page"


matrix(KNOWLEDGE_TSX, "m145_fe_knowledge_response_parsers", (
    "function documentSummary(value: unknown): DocumentSummary {",
    "if (!isRecord(value) || typeof value.id !== \"string\" || typeof value.title !== \"string\" || typeof value.updated_at !== \"string\") {",
    "function documentPage(value: unknown): DocumentPage {",
    "if (!isRecord(value) || !Array.isArray(value.docs) || typeof value.has_more !== \"boolean\") {",
    "function documentDetail(value: unknown): RoomDocument {",
), observable_rows(
    computed_rows(bool_items(4), _fe_knowledge_parse_guards),
    _fe_knowledge_parse_guards,
    ("skip-rec", "skip-str", "skip-arr", "skip-more"),
), _fe_knowledge_parse_guards, ("skip-rec", "skip-str", "skip-arr", "skip-more"))


def _fe_owner_approval_empty_states(state, fault):
    helper_down, has_sections, section_unreachable, no_consents = state
    if helper_down and fault != "skip-helper-down":
        return "helper_down_copy"
    if not has_sections and fault != "skip-no-seats":
        return "no_seats_copy"
    if section_unreachable and fault != "skip-unreachable":
        return "unreachable_link"
    if no_consents and fault != "skip-no-consents":
        return "no_consents_copy"
    return "consent_cards"


matrix(OWNER_APPROVAL_TSX, "m145_fe_owner_approval_empty_and_unreachable", (
    "{helperDown && (",
    "{!helperDown && sections.length === 0 && (",
    "{section.status === \"unreachable\" && (",
    "{section.status === \"ok\" && section.consents.length === 0 && (",
), observable_rows(
    computed_rows(bool_items(4), _fe_owner_approval_empty_states),
    _fe_owner_approval_empty_states,
    ("skip-helper-down", "skip-no-seats", "skip-unreachable", "skip-no-consents"),
), _fe_owner_approval_empty_states, ("skip-helper-down", "skip-no-seats", "skip-unreachable", "skip-no-consents"))


def _fe_perm_section_visibility(state, fault):
    is_encrypted, is_owner, has_redemptions, has_section = state
    if is_encrypted and is_owner and (not has_section) and fault != "hide-invite":
        return "all_owner_encrypted"
    if (not is_owner) and fault != "leak-owner-sections":
        return "members_only"
    if has_redemptions and is_owner and not has_section:
        return "with_redemptions"
    return "scoped"


matrix(PERM_TSX, "m145_fe_perm_panel_section_gates", (
    "{isEncrypted && (!section || section === \"invite\" || section === \"members\") && (",
    "{(!section || section === \"invite\") && isEncrypted && effectiveIsOwner && (",
    "{!section && effectiveIsOwner && redemptions.length > 0 && <PermissionsRedemptionsSection {...controller} />}",
    "{(!section || section === \"rules\") && effectiveIsOwner && <PermissionsRulesSection {...controller} />}",
), observable_rows(
    computed_rows(bool_items(4), _fe_perm_section_visibility),
    _fe_perm_section_visibility,
    ("hide-invite", "leak-owner-sections"),
), _fe_perm_section_visibility, ("hide-invite", "leak-owner-sections"))


def _fe_tasks_progress_bounds(state, fault):
    is_num, is_finite, gt_zero, lt_hundred = state
    if not is_num and fault != "skip-type":
        return "null"
    if not is_finite and fault != "skip-finite":
        return "null"
    if not gt_zero and fault != "skip-min":
        return "null"
    if not lt_hundred and fault != "skip-max":
        return "null"
    return "percent"


matrix(TASKS_TSX, "m145_fe_tasks_progress_bounds", (
    "export function taskProgress(value: unknown): number | null {",
    "return typeof value === \"number\" && Number.isFinite(value) && value > 0 && value < 100 ? value : null;",
), observable_rows(
    computed_rows(bool_items(4), _fe_tasks_progress_bounds),
    _fe_tasks_progress_bounds,
    ("skip-type", "skip-finite", "skip-min", "skip-max"),
), _fe_tasks_progress_bounds, ("skip-type", "skip-finite", "skip-min", "skip-max"))


def _fe_activity_timeline_tone(state, fault):
    has_status, is_ok, is_danger, valid_date = state
    if not has_status:
        return "no_status_date" if (valid_date and fault != "drop-date") else "no_status"
    if is_ok and fault != "skip-ok":
        return "ok"
    if is_danger and fault != "skip-danger":
        return "danger"
    return "warn"


matrix(ACTIVITY_TSX, "m145_fe_activity_timeline_row_tone", (
    "export function activityTimelineRow(item: MergedActivityEntry) {",
    "const date = Number.isFinite(timestamp) ? new Date(timestamp) : null;",
    "const tone = item.status === \"ok\" || item.status === \"completed\" || item.status === \"approved\"",
    "? \"ok\"",
    ": \"warn\";",
), observable_rows(
    computed_rows(bool_items(4), _fe_activity_timeline_tone),
    _fe_activity_timeline_tone,
    ("drop-date", "skip-ok", "skip-danger"),
), _fe_activity_timeline_tone, ("drop-date", "skip-ok", "skip-danger"))


def _fe_files_upload_and_download(state, fault):
    has_files, res_ok, has_error = state
    if not has_files and fault != "skip-empty":
        return "noop"
    if not res_ok and fault != "skip-err":
        return "set_error"
    if has_error:
        return "error_shown"
    return "completed"


matrix(FILES_TSX, "m145_fe_files_upload_error_handling", (
    "if (!fileList?.length) return;",
    "if (!res.ok) {",
    "setError(`上传失败: ${file.name}`);",
    "if (inputRef.current) inputRef.current.value = \"\";",
), observable_rows(
    computed_rows(bool_items(3), _fe_files_upload_and_download),
    _fe_files_upload_and_download,
    ("skip-empty", "skip-err"),
), _fe_files_upload_and_download, ("skip-empty", "skip-err"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
