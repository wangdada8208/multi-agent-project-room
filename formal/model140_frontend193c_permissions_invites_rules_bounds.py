"""Bounded Wave 193C frontend permissions, members, invites, house rules, and room panel contracts (model140).

Anchors only already-merged production files from Wave 193C (b00bb14) on origin/main,
zero overlap with all open PRs (#585/#588/#591/#593):

- frontend/src/lib/domain/roomPermissionsMembers.ts
- frontend/src/components/panels/PermissionsPanel.tsx
- frontend/src/components/panels/PermissionsMembersSection.tsx
- frontend/src/components/panels/PermissionsInviteSection.tsx
- frontend/src/components/panels/PermissionsRedemptionsSection.tsx
- frontend/src/components/panels/PermissionsRulesSection.tsx
- frontend/src/components/panels/OwnerApprovalPanel.tsx
- frontend/src/components/panels/TasksPanel.tsx
- frontend/src/components/panels/KnowledgePanel.tsx
- frontend/src/components/panels/DialoguePanel.tsx

All family IDs use the unique prefix ``m140_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave203a-frontend193c-permissions-invites-rules-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

DOMAIN_TS = "frontend/src/lib/domain/roomPermissionsMembers.ts"
PERM_PANEL_TSX = "frontend/src/components/panels/PermissionsPanel.tsx"
PERM_MEMBERS_TSX = "frontend/src/components/panels/PermissionsMembersSection.tsx"
PERM_INVITE_TSX = "frontend/src/components/panels/PermissionsInviteSection.tsx"
PERM_REDEMPTIONS_TSX = "frontend/src/components/panels/PermissionsRedemptionsSection.tsx"
PERM_RULES_TSX = "frontend/src/components/panels/PermissionsRulesSection.tsx"
OWNER_APPROVAL_TSX = "frontend/src/components/panels/OwnerApprovalPanel.tsx"
TASKS_PANEL_TSX = "frontend/src/components/panels/TasksPanel.tsx"
KNOWLEDGE_PANEL_TSX = "frontend/src/components/panels/KnowledgePanel.tsx"
DIALOGUE_PANEL_TSX = "frontend/src/components/panels/DialoguePanel.tsx"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. frontend/src/lib/domain/roomPermissionsMembers.ts
# ==============================================================================

def _rpm_summarize_invite_model(state, fault):
    revoked, remaining_zero, time_expired, flag_expired, role_viewer, requires_approval = state
    if revoked and fault != "skip-revoked":
        return "revoked:no_revoke"
    if remaining_zero and fault != "skip-exhausted":
        return "exhausted:no_revoke"
    if (time_expired or flag_expired) and fault != "skip-expired":
        return "expired:no_revoke"
    role = "viewer" if (role_viewer and fault != "force-member-role") else "member"
    approval = "approval" if (requires_approval and fault != "drop-approval-label") else "plain"
    return f"active:revoke:{role}:{approval}"


RPM_SI_FAULTS = ("skip-revoked", "skip-exhausted", "skip-expired", "force-member-role", "drop-approval-label")
RPM_SI_ITEMS = [
    (f"rv{int(rv)}-ex{int(ex)}-te{int(te)}-fe{int(fe)}-vw{int(vw)}-ap{int(ap)}", (rv, ex, te, fe, vw, ap))
    for rv, ex, te, fe, vw, ap in product((False, True), repeat=6)
    if (not rv or (not vw and not ap))
    and (not ex or (not rv and not vw and not ap))
    and (not (te or fe) or (not rv and not ex and not vw and not ap))
]

matrix(DOMAIN_TS, "m140_rpm_summarize_invite_precedence", (
    "export function summarizeInvite(invite: InviteLike | null | undefined, nowMs?: number): InviteSummary {",
    "if (isRevoked) {",
    "if (remainingUses <= 0) {",
    "if (isExpired) {",
    "canRevoke: true,",
), observable_rows(computed_rows(RPM_SI_ITEMS, _rpm_summarize_invite_model), _rpm_summarize_invite_model, RPM_SI_FAULTS),
    _rpm_summarize_invite_model, RPM_SI_FAULTS, gap=2500)


def _rpm_expiry_format_model(state, fault):
    has_ts, diff_bucket = state
    if not has_ts and fault != "skip-null-ts":
        return "long_term"
    if diff_bucket == "le0" and fault != "skip-expired":
        return "expired"
    if diff_bucket == "lt60s" and fault != "skip-submin":
        return "soon"
    if diff_bucket == "lt60m" and fault != "skip-minutes":
        return "minutes"
    if diff_bucket == "lt48h" and fault != "skip-hours":
        return "hours"
    if diff_bucket == "le3650d" and fault != "skip-days":
        return "days"
    return "long_term"


RPM_EF_FAULTS = ("skip-null-ts", "skip-expired", "skip-submin", "skip-minutes", "skip-hours", "skip-days")
RPM_EF_ITEMS = [
    (f"ts{int(ts)}-{b}", (ts, b))
    for ts in (False, True)
    for b in ("le0", "lt60s", "lt60m", "lt48h", "le3650d", "gt3650d")
    if ts or b == "le0"
]

matrix(DOMAIN_TS, "m140_rpm_format_relative_expiry", (
    "export function formatRelativeExpiry(expiresAt: unknown, nowMs?: number): string {",
    'if (ts === null) return "长期有效";',
    'if (diffMs <= 0) return "已过期";',
    'if (diffMs < 60_000) return "即将失效";',
    'if (days <= 3650) return `${days} 天后失效`;',
), observable_rows(computed_rows(RPM_EF_ITEMS, _rpm_expiry_format_model), _rpm_expiry_format_model, RPM_EF_FAULTS),
    _rpm_expiry_format_model, RPM_EF_FAULTS, gap=500)


def _rpm_safe_display_text_model(state, fault):
    is_str, non_empty_after_clean, within_limit, limit_le_1 = state
    if not is_str and fault != "skip-str-guard":
        return "empty"
    if not non_empty_after_clean and fault != "skip-empty-guard":
        return "empty"
    if within_limit:
        return "verbatim"
    if limit_le_1 and fault != "skip-limit-1":
        return "ellipsis_only"
    return "truncated_ellipsis"


RPM_SD_FAULTS = ("skip-str-guard", "skip-empty-guard", "skip-limit-1")
RPM_SD_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-wl{int(wl)}-l1{int(l1)}", (s, ne, wl, l1))
    for s, ne, wl, l1 in product((False, True), repeat=4)
]

matrix(DOMAIN_TS, "m140_rpm_safe_display_text", (
    "export function safeDisplayText(value: unknown, maxLen = MAX_DISPLAY_LENGTH): string {",
    'if (typeof value !== "string") return "";',
    'if (!cleaned) return "";',
    "if (chars.length <= limit) return cleaned;",
    'if (limit <= 1) return "…";',
), observable_rows(computed_rows(RPM_SD_ITEMS, _rpm_safe_display_text_model), _rpm_safe_display_text_model, RPM_SD_FAULTS),
    _rpm_safe_display_text_model, RPM_SD_FAULTS, gap=400)


def _rpm_mask_token_model(state, fault):
    is_str, non_empty, len_le_4 = state
    if (not is_str or not non_empty) and fault != "skip-empty-token":
        return "unknown"
    if len_le_4 and fault != "always-slice":
        return "full_suffix"
    return "last_four"


RPM_MT_FAULTS = ("skip-empty-token", "always-slice")
RPM_MT_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-l4{int(l4)}", (s, ne, l4))
    for s, ne, l4 in product((False, True), repeat=3)
]

matrix(DOMAIN_TS, "m140_rpm_mask_invite_token", (
    "export function maskInviteToken(token: unknown): string {",
    'if (typeof token !== "string") return "尾号未知";',
    'if (!cleaned) return "尾号未知";',
    "if (chars.length <= 4) return `尾号 ${chars.join(\"\")}`;",
), observable_rows(computed_rows(RPM_MT_ITEMS, _rpm_mask_token_model), _rpm_mask_token_model, RPM_MT_FAULTS),
    _rpm_mask_token_model, RPM_MT_FAULTS, gap=300)


def _rpm_member_category_role_model(state, fault):
    is_obj, role, user_type = state
    if not is_obj:
        return "human"
    if role == "owner" and fault != "skip-owner-cat":
        return "owner"
    if user_type == "agent" and fault != "skip-agent-cat":
        return "assistant"
    return "human"


RPM_MC_FAULTS = ("skip-owner-cat", "skip-agent-cat")
RPM_MC_ITEMS = [
    (f"o{int(o)}-r_{r}-u_{u}", (o, r, u))
    for o in (True,)
    for r in ("owner", "member", "viewer", "other")
    for u in ("human", "agent")
]

matrix(DOMAIN_TS, "m140_rpm_member_category_of", (
    "export function memberCategoryOf(member: RoomMemberLike | null | undefined): MemberCategory {",
    'if (!member || typeof member !== "object") return "human";',
    'if (member.role === "owner") return "owner";',
    'if (member.user_type === "agent") return "assistant";',
), observable_rows(computed_rows(RPM_MC_ITEMS, _rpm_member_category_role_model), _rpm_member_category_role_model, RPM_MC_FAULTS),
    _rpm_member_category_role_model, RPM_MC_FAULTS, gap=300)


def _rpm_compare_members_model(state, fault):
    cat_cmp, ready_cmp, name_cmp, id_cmp = state
    if cat_cmp != 0 and fault != "skip-cat-sort":
        return f"cat_{cat_cmp}"
    if ready_cmp != 0 and fault != "skip-ready-sort":
        return f"ready_{ready_cmp}"
    if name_cmp != 0 and fault != "skip-name-sort":
        return f"name_{name_cmp}"
    return f"id_{id_cmp}"


RPM_CM_FAULTS = ("skip-cat-sort", "skip-ready-sort", "skip-name-sort")
RPM_CM_ITEMS = [
    (f"c{c}-r{r}-n{n}-i{i}", (c, r, n, i))
    for c in (-1, 0, 1)
    for r in (-1, 0, 1)
    for n in (-1, 0, 1)
    for i in (-1, 0, 1)
    if (c == 0 or (r == 0 and n == 0)) and (r == 0 or n == 0)
]

matrix(DOMAIN_TS, "m140_rpm_compare_room_members", (
    "export function compareRoomMembers(a: RoomMemberLike, b: RoomMemberLike): number {",
    "const catDiff = CATEGORY_RANK[memberCategoryOf(a)] - CATEGORY_RANK[memberCategoryOf(b)];",
    "const readyA = isValidEncryptionAddress(a.xmtp_address) ? 0 : 1;",
    'const nameDiff = nameA.localeCompare(nameB, "zh-CN");',
), observable_rows(computed_rows(RPM_CM_ITEMS, _rpm_compare_members_model), _rpm_compare_members_model, RPM_CM_FAULTS),
    _rpm_compare_members_model, RPM_CM_FAULTS, gap=450)


def _rpm_present_member_model(state, fault):
    is_encrypted, has_addr, role, is_agent, handle_safe = state
    if not is_encrypted and fault != "ignore-unencrypted":
        enc = "none"
    elif has_addr and fault != "skip-ready-status":
        enc = "ready"
    else:
        enc = "pending"
    label = "assistant" if (is_agent and role != "owner" and fault != "skip-assistant-label") else role
    handle = "shown" if (handle_safe and fault != "drop-handle") else "hidden"
    return f"{enc}:{label}:{handle}"


RPM_PM_FAULTS = ("ignore-unencrypted", "skip-ready-status", "skip-assistant-label", "drop-handle")
RPM_PM_ITEMS = [
    (f"e{int(e)}-a{int(a)}-r_{r}-ag{int(ag)}-hs{int(hs)}", (e, a, r, ag, hs))
    for e, a, ag, hs in product((False, True), repeat=4)
    for r in ("owner", "member")
    if (not e or a or not hs) and (r == "member" or (e and not ag))
]

matrix(DOMAIN_TS, "m140_rpm_present_room_member", (
    "export function presentRoomMember(member: RoomMemberLike, isEncrypted: boolean): MemberPresentation {",
    "const encryptionStatus: MemberPresentation[\"encryptionStatus\"] = !isEncrypted",
    'roleLabel: isAssistant && role !== "owner" ? "助手" : PLAIN_ROLE_LABELS[role],',
    "technicalAddressPreview: formatTechnicalAddressPreview(safe.xmtp_address),",
), observable_rows(computed_rows(RPM_PM_ITEMS, _rpm_present_member_model), _rpm_present_member_model, RPM_PM_FAULTS),
    _rpm_present_member_model, RPM_PM_FAULTS, gap=900)


def _rpm_forbidden_scope_model(state, fault):
    is_str, non_empty, is_exact, has_prefix = state
    if (not is_str or not non_empty) and fault != "skip-type-guard":
        return False
    if is_exact and fault != "skip-exact":
        return True
    if has_prefix and fault != "skip-prefix":
        return True
    return False


RPM_FS_FAULTS = ("skip-exact", "skip-prefix")
RPM_FS_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-ex{int(ex)}-px{int(px)}", (s, ne, ex, px))
    for s, ne, ex, px in product((False, True), repeat=4)
    if s and ne
]

matrix(DOMAIN_TS, "m140_rpm_is_forbidden_rule_scope", (
    "export function isForbiddenRuleScope(scope: unknown): boolean {",
    "if (FORBIDDEN_EXACT.has(norm)) return true;",
    "return FORBIDDEN_PREFIXES.some((prefix) => norm.startsWith(prefix));",
), observable_rows(computed_rows(RPM_FS_ITEMS, _rpm_forbidden_scope_model), _rpm_forbidden_scope_model, RPM_FS_FAULTS),
    _rpm_forbidden_scope_model, RPM_FS_FAULTS, gap=300)


def _rpm_validate_house_rule_model(state, fault):
    is_obj, non_empty, forbidden, pattern_ok, duplicate, decision_cannot = state
    if not is_obj or not non_empty:
        return "skip"
    if forbidden and fault != "allow-forbidden":
        return "reject_forbidden"
    if not pattern_ok and fault != "allow-bad-pattern":
        return "reject_invalid"
    if duplicate and fault != "allow-duplicate":
        return "reject_duplicate"
    if decision_cannot and fault != "force-ask":
        return "valid_cannot"
    return "valid_ask"


RPM_VH_FAULTS = ("allow-forbidden", "allow-bad-pattern", "allow-duplicate", "force-ask")
RPM_VH_ITEMS = [
    (f"f{int(f)}-p{int(p)}-d{int(d)}-c{int(c)}", (True, True, f, p, d, c))
    for f, p, d, c in product((False, True), repeat=4)
]

matrix(DOMAIN_TS, "m140_rpm_validate_house_rule_draft", (
    "export function validateHouseRuleDraft(",
    "if (isForbiddenRuleScope(raw)) {",
    "if (!SCOPE_PATTERN.test(raw)) {",
    "if (seen.has(raw)) {",
    'decision: row.decision === "cannot" ? "cannot" : "ask",',
), observable_rows(computed_rows(RPM_VH_ITEMS, _rpm_validate_house_rule_model), _rpm_validate_house_rule_model, RPM_VH_FAULTS),
    _rpm_validate_house_rule_model, RPM_VH_FAULTS, gap=900)


def _rpm_rule_hit_model(state, fault):
    is_str, non_empty, matches_house, is_cannot = state
    if (not is_str or not non_empty) and fault != "skip-empty":
        return "null"
    if matches_house:
        if is_cannot and fault != "force-ask-hit":
            return "house_cannot"
        return "house_ask"
    return "generic_hit"


RPM_RH_FAULTS = ("skip-empty", "force-ask-hit")
RPM_RH_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-m{int(m)}-c{int(c)}", (s, ne, m, c))
    for s, ne, m, c in product((False, True), repeat=4)
    if (s and ne) or (not m and not c)
]

matrix(DOMAIN_TS, "m140_rpm_plain_rule_hit_label", (
    "export function plainRuleHitLabel(ruleHit: unknown): string | null {",
    "const match = /^house:([a-z0-9_.-]+)=(ask|cannot)$/iu.exec(trimmed);",
    'const decision = match[2].toLowerCase() === "cannot" ? "建议禁止" : "需我确认";',
    'return "命中本机规则";',
), observable_rows(computed_rows(RPM_RH_ITEMS, _rpm_rule_hit_model), _rpm_rule_hit_model, RPM_RH_FAULTS),
    _rpm_rule_hit_model, RPM_RH_FAULTS, gap=400)


def _rpm_owner_consents_model(state, fault):
    status, exp_past = state
    if status == "pending" and exp_past and fault != "skip-pending-expiry":
        return "expired"
    if status in ("pending", "awaiting_receipt", "uncertain"):
        return f"actionable:{status}"
    if status == "expired":
        return "expired"
    return f"other:{status}"


RPM_OC_FAULTS = ("skip-pending-expiry",)
RPM_OC_ITEMS = [
    (f"{s}-e{int(e)}", (s, e))
    for s in ("pending", "approved", "awaiting_receipt", "uncertain", "expired", "completed", "denied")
    for e in (False, True)
]

matrix(DOMAIN_TS, "m140_rpm_summarize_owner_consents", (
    "export function summarizeOwnerConsents(",
    'const isExp = status === "pending" && expTs !== null && expTs <= now;',
    'if (isExp || status === "expired") expired += 1;',
    "const actionable = pending + uncertain + awaitingReceipt;",
), observable_rows(computed_rows(RPM_OC_ITEMS, _rpm_owner_consents_model), _rpm_owner_consents_model, RPM_OC_FAULTS),
    _rpm_owner_consents_model, RPM_OC_FAULTS, gap=600)


def _rpm_room_tasks_model(state, fault):
    status = state[0]
    if status == "input_required" and fault != "skip-review":
        return "awaiting_review"
    if status in ("completed", "failed", "canceled") and fault != "skip-completed":
        return "completed"
    return "in_progress"


RPM_RT_FAULTS = ("skip-review", "skip-completed")
RPM_RT_ITEMS = [
    (f"st_{s}", (s,))
    for s in ("input_required", "submitted", "queued", "working", "completed", "failed", "canceled", "unknown")
]

matrix(DOMAIN_TS, "m140_rpm_summarize_room_tasks", (
    "export function summarizeRoomTasks(tasks: ReadonlyArray<TaskLike> | null | undefined): RoomTaskCounts {",
    'if (status === "input_required") awaitingReview += 1;',
    'else if (status === "completed" || status === "failed" || status === "canceled") completed += 1;',
    "else inProgress += 1;",
), observable_rows(computed_rows(RPM_RT_ITEMS, _rpm_room_tasks_model), _rpm_room_tasks_model, RPM_RT_FAULTS),
    _rpm_room_tasks_model, RPM_RT_FAULTS, gap=400)


def _rpm_room_knowledge_model(state, fault):
    encrypted, count_zero, has_more = state
    if encrypted and fault != "skip-encrypted":
        return "encrypted_hidden"
    if count_zero and fault != "skip-empty":
        return "empty"
    if has_more and fault != "skip-has-more":
        return "loaded_more"
    return "exact_total"


RPM_RK_FAULTS = ("skip-encrypted", "skip-empty", "skip-has-more")
RPM_RK_ITEMS = [
    (f"e{int(e)}-z{int(z)}-m{int(m)}", (e, z, m))
    for e, z, m in product((False, True), repeat=3)
]

matrix(DOMAIN_TS, "m140_rpm_summarize_room_knowledge", (
    "export function summarizeRoomKnowledge(",
    "if (encrypted) {",
    'headline: "内容受端到端加密保护",',
    "headline: safeCount === 0",
    "? `已加载 ${safeCount} 份资料 · 还有更多`",
), observable_rows(computed_rows(RPM_RK_ITEMS, _rpm_room_knowledge_model), _rpm_room_knowledge_model, RPM_RK_FAULTS),
    _rpm_room_knowledge_model, RPM_RK_FAULTS, gap=500)


def _rpm_member_counts_model(state, fault):
    total_zero, is_encrypted, has_addr = state
    if total_zero and fault != "skip-empty":
        return "empty"
    if not is_encrypted and fault != "count-unencrypted":
        return "no_enc_count"
    if has_addr and fault != "skip-ready-inc":
        return "ready_inc"
    return "pending_inc"


RPM_MCT_FAULTS = ("skip-empty", "count-unencrypted", "skip-ready-inc")
RPM_MCT_ITEMS = [
    (f"z{int(z)}-e{int(e)}-a{int(a)}", (z, e, a))
    for z, e, a in product((False, True), repeat=3)
]

matrix(DOMAIN_TS, "m140_rpm_summarize_member_counts", (
    "export function summarizeMemberCounts(",
    "if (isEncrypted) {",
    "if (isValidEncryptionAddress(m.xmtp_address)) readyEncrypted += 1;",
    "else pendingEncrypted += 1;",
    'if (total === 0) {',
), observable_rows(computed_rows(RPM_MCT_ITEMS, _rpm_member_counts_model), _rpm_member_counts_model, RPM_MCT_FAULTS),
    _rpm_member_counts_model, RPM_MCT_FAULTS, gap=700)


def _rpm_count_active_invites_model(state, fault):
    total_zero, has_active = state
    if total_zero and fault != "skip-empty-headline":
        return "none_headline"
    if has_active and fault != "skip-active-headline":
        return "active_headline"
    return "no_active_headline"


RPM_AI_FAULTS = ("skip-empty-headline", "skip-active-headline")
RPM_AI_ITEMS = [
    (f"z{int(z)}-a{int(a)}", (z, a))
    for z, a in product((False, True), repeat=2)
]

matrix(DOMAIN_TS, "m140_rpm_count_active_invites_headline", (
    "export function countActiveInvites(",
    "const headline = total === 0",
    '? "暂无邀请链接"',
    "? `${active} 个可用 · 共 ${total} 个`",
    ": `共 ${total} 个（暂无可用）`;",
), observable_rows(computed_rows(RPM_AI_ITEMS, _rpm_count_active_invites_model), _rpm_count_active_invites_model, RPM_AI_FAULTS),
    _rpm_count_active_invites_model, RPM_AI_FAULTS, gap=750)


# ==============================================================================
# 2. frontend/src/components/panels/PermissionsPanel.tsx
# ==============================================================================

def _pp_visibility_model(state, fault):
    section, is_encrypted, is_owner, has_redemptions = state
    trust = is_encrypted and section in ("all", "invite", "members") and fault != "skip-trust"
    invite = section in ("all", "invite") and is_encrypted and is_owner and fault != "skip-invite"
    red = section == "all" and is_owner and has_redemptions and fault != "skip-redemptions"
    members = section in ("all", "members") and fault != "skip-members"
    rules = section in ("all", "rules") and is_owner and fault != "skip-rules"
    return f"t{int(trust)}-i{int(invite)}-rd{int(red)}-m{int(members)}-ru{int(rules)}"


PP_VS_FAULTS = ("skip-trust", "skip-invite", "skip-redemptions", "skip-members", "skip-rules")
PP_VS_ITEMS = [
    (f"{sec}-e{int(e)}-o{int(o)}-r{int(r)}", (sec, e, o, r))
    for sec in ("all", "invite", "members", "rules")
    for e, o, r in product((False, True), repeat=3)
]

matrix(PERM_PANEL_TSX, "m140_pp_section_visibility_gates", (
    '{isEncrypted && (!section || section === "invite" || section === "members") && (',
    '{(!section || section === "invite") && isEncrypted && effectiveIsOwner && (',
    "{!section && effectiveIsOwner && redemptions.length > 0 && <PermissionsRedemptionsSection {...controller} />}",
    '{(!section || section === "members") && <PermissionsMembersSection {...controller} />}',
    '{(!section || section === "rules") && effectiveIsOwner && <PermissionsRulesSection {...controller} />}',
), observable_rows(computed_rows(PP_VS_ITEMS, _pp_visibility_model), _pp_visibility_model, PP_VS_FAULTS),
    _pp_visibility_model, PP_VS_FAULTS, gap=1200)


# ==============================================================================
# 3. frontend/src/components/panels/PermissionsMembersSection.tsx
# ==============================================================================

def _pm_section_guards_model(state, fault):
    is_encrypted, has_revocations, has_target_addr, busy_same, removing_any, username_nonempty, loading = state
    show_banner = is_encrypted and has_revocations and fault != "skip-revocation-banner"
    can_retry = show_banner and has_target_addr and not busy_same and not removing_any and fault != "skip-retry-guard"
    can_add = username_nonempty and not loading and fault != "skip-add-guard"
    return f"b{int(show_banner)}-r{int(can_retry)}-a{int(can_add)}"


PM_SG_FAULTS = ("skip-revocation-banner", "skip-retry-guard", "skip-add-guard")
PM_SG_ITEMS = [
    (f"e{int(e)}-rv{int(rv)}-ta{int(ta)}-bs{int(bs)}-rm{int(rm)}-u{int(u)}-l{int(l)}", (e, rv, ta, bs, rm, u, l))
    for e, rv, ta, bs, rm, u, l in product((False, True), repeat=7)
    if (rv == e) and (ta or not rv) and (not (bs and rm)) and (u == l)
]

matrix(PERM_MEMBERS_TSX, "m140_pm_revocation_and_add_guards", (
    "disabled={!inviteUsername.trim() || loading}",
    "{isEncrypted && activeRevocations.length > 0 && (",
    "const canRetry = Boolean(revocation.target_xmtp_address) && revocationBusyId !== revocation.id;",
    "disabled={!canRetry || Boolean(removingId)}",
), observable_rows(computed_rows(PM_SG_ITEMS, _pm_section_guards_model), _pm_section_guards_model, PM_SG_FAULTS),
    _pm_section_guards_model, PM_SG_FAULTS, gap=1400)


# ==============================================================================
# 4. frontend/src/components/panels/PermissionsInviteSection.tsx
# ==============================================================================

def _pi_direct_and_revoke_model(state, fault):
    adding_direct, has_addr, has_client, has_group, can_revoke, is_revoking = state
    direct_disabled = (adding_direct or not has_addr or not has_client or not has_group) and fault != "skip-direct-disable"
    revoke_visible = can_revoke and fault != "skip-revoke-gate"
    revoke_disabled = revoke_visible and is_revoking and fault != "skip-revoke-busy"
    return f"dd{int(direct_disabled)}-rv{int(revoke_visible)}-rd{int(revoke_disabled)}"


PI_DR_FAULTS = ("skip-direct-disable", "skip-revoke-gate", "skip-revoke-busy")
PI_DR_ITEMS = [
    (f"ad{int(ad)}-ha{int(ha)}-hc{int(hc)}-hg{int(hg)}-cr{int(cr)}-ir{int(ir)}", (ad, ha, hc, hg, cr, ir))
    for ad, ha, hc, hg, cr, ir in product((False, True), repeat=6)
    if (not ad or (ha and hc and hg)) and (cr or not ir)
]

matrix(PERM_INVITE_TSX, "m140_pi_direct_add_and_revoke_guards", (
    "{summary.canRevoke && (",
    "disabled={revokingToken === inv.token}",
    "disabled={addingDirect || !directAddress.trim() || !xmtpClient || !xmtpGroupId}",
    "{!xmtpClient && (",
), observable_rows(computed_rows(PI_DR_ITEMS, _pi_direct_and_revoke_model), _pi_direct_and_revoke_model, PI_DR_FAULTS),
    _pi_direct_and_revoke_model, PI_DR_FAULTS, gap=4000)


# ==============================================================================
# 5. frontend/src/components/panels/PermissionsRedemptionsSection.tsx
# ==============================================================================

def _prd_applicant_and_busy_model(state, fault):
    kind, has_display_name, has_applicant_name, is_busy = state
    if kind == "agent":
        label = "agent_named" if (has_display_name and fault != "skip-agent-name") else "agent_default"
    else:
        label = "human_named" if (has_applicant_name and fault != "skip-human-name") else "human_default"
    disabled = is_busy and fault != "skip-busy-disable"
    return f"{label}:d{int(disabled)}"


PRD_AB_FAULTS = ("skip-agent-name", "skip-human-name", "skip-busy-disable")
PRD_AB_ITEMS = [
    (f"{k}-dn{int(dn)}-an{int(an)}-b{int(b)}", (k, dn, an, b))
    for k in ("agent", "human")
    for dn, an, b in product((False, True), repeat=3)
    if (k == "agent" and not an) or (k == "human" and not dn)
]

matrix(PERM_REDEMPTIONS_TSX, "m140_prd_applicant_label_and_busy", (
    'red.kind === "agent" && "displayName" in red && typeof red.displayName === "string"',
    '? "云端助手"',
    ': (applicant?.name ?? "协作者");',
    "disabled={redemptionBusyId === red.id}",
), observable_rows(computed_rows(PRD_AB_ITEMS, _prd_applicant_and_busy_model), _prd_applicant_and_busy_model, PRD_AB_FAULTS),
    _prd_applicant_and_busy_model, PRD_AB_FAULTS, gap=1400)


# ==============================================================================
# 6. frontend/src/components/panels/PermissionsRulesSection.tsx
# ==============================================================================

def _prl_section_gates_model(state, fault):
    saved_null, has_summary, has_warning, saving, feedback_ok, has_version = state
    warn_prefill = saved_null and fault != "skip-prefill-warn"
    show_sum = has_summary and fault != "skip-summary"
    show_warn = has_warning and fault != "skip-warning"
    save_disabled = saving and fault != "skip-save-busy"
    tone = "ok" if (feedback_ok and fault != "force-error-tone") else "err"
    show_ver = has_version and fault != "skip-version"
    return f"pw{int(warn_prefill)}-s{int(show_sum)}-w{int(show_warn)}-d{int(save_disabled)}-{tone}-v{int(show_ver)}"


PRL_SG_FAULTS = ("skip-prefill-warn", "skip-summary", "skip-warning", "skip-save-busy", "force-error-tone", "skip-version")
PRL_SG_ITEMS = [
    (f"sn{int(sn)}-hs{int(hs)}-hw{int(hw)}-sv{int(sv)}-fo{int(fo)}-hv{int(hv)}", (sn, hs, hw, sv, fo, hv))
    for sn, hs, hw, sv, fo, hv in product((False, True), repeat=6)
    if (sn + hs + hw + sv + fo + hv) <= 2 or (sn and hs and hw and sv and fo and hv)
]

matrix(PERM_RULES_TSX, "m140_prl_rules_section_gates", (
    "{savedSettings == null && (",
    "{summaryPoints.length > 0 && (",
    "{validation.warningText && (",
    "disabled={savingRules}",
    '{rulesFeedback.kind === "ok" ? "ok-text" : "panel-error"}',
    "{settingsVersion != null && (",
), observable_rows(computed_rows(PRL_SG_ITEMS, _prl_section_gates_model), _prl_section_gates_model, PRL_SG_FAULTS),
    _prl_section_gates_model, PRL_SG_FAULTS, gap=3500)


# ==============================================================================
# 7. frontend/src/components/panels/OwnerApprovalPanel.tsx
# ==============================================================================

def _oap_consent_card_model(state, fault):
    status, expired = state
    can_decide = status == "pending" and not expired and fault != "skip-decide-expiry"
    can_deny = can_decide or (status == "approved" and fault != "skip-approved-deny")
    can_resend = status == "awaiting_receipt" and fault != "skip-resend"
    if status == "completed" and fault != "force-warn-tone":
        tone = "ok"
    elif status in ("denied", "uncertain") or expired:
        tone = "danger"
    else:
        tone = "warn"
    return f"dc{int(can_decide)}-dn{int(can_deny)}-rs{int(can_resend)}-{tone}"


OAP_CC_FAULTS = ("skip-decide-expiry", "skip-approved-deny", "skip-resend", "force-warn-tone")
OAP_CC_ITEMS = [
    (f"{st}-e{int(e)}", (st, e))
    for st in ("pending", "approved", "awaiting_receipt", "uncertain", "denied", "completed")
    for e in (False, True)
    if st == "pending" or not e
]

matrix(OWNER_APPROVAL_TSX, "m140_oap_consent_card_actions_tone", (
    "const expired = isExpired(consent);",
    'const canDecide = consent.status === "pending" && !expired;',
    'const canDeny = canDecide || consent.status === "approved";',
    'const canResend = consent.status === "awaiting_receipt";',
    'consent.status === "completed"',
), observable_rows(computed_rows(OAP_CC_ITEMS, _oap_consent_card_model), _oap_consent_card_model, OAP_CC_FAULTS),
    _oap_consent_card_model, OAP_CC_FAULTS, gap=600)


def _oap_panel_empty_states_model(state, fault):
    helper_down, has_sections, section_status, has_consents = state
    if helper_down and fault != "skip-helper-down":
        return "helper_down"
    if not has_sections and fault != "skip-no-seats":
        return "no_seats"
    if section_status == "unreachable" and fault != "skip-unreachable":
        return "unreachable"
    if not has_consents and fault != "skip-no-consents":
        return "no_consents"
    return "render_cards"


OAP_ES_FAULTS = ("skip-helper-down", "skip-no-seats", "skip-unreachable", "skip-no-consents")
OAP_ES_ITEMS = [
    (f"hd{int(hd)}-hs{int(hs)}-{ss}-hc{int(hc)}", (hd, hs, ss, hc))
    for hd, hs, hc in product((False, True), repeat=3)
    for ss in ("ok", "unreachable")
    if (not hd or (not hs and ss == "ok" and not hc)) and (hs or (ss == "ok" and not hc))
]

matrix(OWNER_APPROVAL_TSX, "m140_oap_panel_empty_and_unreachable", (
    "{helperDown && (",
    "{!helperDown && sections.length === 0 && (",
    '{section.status === "unreachable" && (',
    '{section.status === "ok" && section.consents.length === 0 && (',
), observable_rows(computed_rows(OAP_ES_ITEMS, _oap_panel_empty_states_model), _oap_panel_empty_states_model, OAP_ES_FAULTS),
    _oap_panel_empty_states_model, OAP_ES_FAULTS, gap=1400)


def _oap_is_expired_model(state, fault):
    is_pending, has_expires, finite_ts, ts_le_now = state
    if not is_pending and fault != "expire-non-pending":
        return False
    if not has_expires:
        return False
    if not finite_ts and fault != "skip-finite-ts":
        return False
    return ts_le_now or fault == "always-expire"


OAP_IE_FAULTS = ("expire-non-pending", "skip-finite-ts", "always-expire")
OAP_IE_ITEMS = [
    (f"p{int(p)}-h{int(h)}-f{int(f)}-l{int(l)}", (p, h, f, l))
    for p, h, f, l in product((False, True), repeat=4)
    if h
]

matrix(OWNER_APPROVAL_TSX, "m140_oap_is_expired_guard", (
    "function isExpired(consent: { status: string; expires_at?: string }): boolean {",
    'if (consent.status !== "pending" || !consent.expires_at) return false;',
    "return Number.isFinite(ts) && ts <= Date.now();",
), observable_rows(computed_rows(OAP_IE_ITEMS, _oap_is_expired_model), _oap_is_expired_model, OAP_IE_FAULTS),
    _oap_is_expired_model, OAP_IE_FAULTS, gap=300)


# ==============================================================================
# 8. frontend/src/components/panels/TasksPanel.tsx
# ==============================================================================

def _tp_approval_action_model(state, fault):
    deciding, low_risk, confirmed = state
    if deciding and fault != "allow-double-click":
        return "noop"
    if not low_risk and not confirmed and fault != "skip-confirm-step":
        return "show_confirm"
    return "mutate_approve"


TP_AA_FAULTS = ("allow-double-click", "skip-confirm-step")
TP_AA_ITEMS = [
    (f"d{int(d)}-lr{int(lr)}-cf{int(cf)}", (d, lr, cf))
    for d, lr, cf in product((False, True), repeat=3)
]

matrix(TASKS_PANEL_TSX, "m140_tp_approval_confirm_guard", (
    "const lowRisk = approval.risk_level === \"low\";",
    "if (deciding.current) return;",
    "if (!lowRisk && !confirm) {",
    "deciding.current = true;",
), observable_rows(computed_rows(TP_AA_ITEMS, _tp_approval_action_model), _tp_approval_action_model, TP_AA_FAULTS),
    _tp_approval_action_model, TP_AA_FAULTS, gap=600)


def _tp_pending_approvals_row_model(state, fault):
    is_record, is_pending, has_task_id, valid_risk = state
    if not is_record and fault != "skip-record":
        return "drop"
    if not is_pending and fault != "allow-non-pending":
        return "drop"
    if not has_task_id and fault != "skip-task-id":
        return "drop"
    if not valid_risk and fault != "allow-bad-risk":
        return "drop"
    return "keep"


TP_PA_FAULTS = ("skip-record", "allow-non-pending", "skip-task-id", "allow-bad-risk")
TP_PA_ITEMS = [
    (f"r{int(r)}-p{int(p)}-t{int(t)}-k{int(k)}", (r, p, t, k))
    for r, p, t, k in product((False, True), repeat=4)
]

matrix(TASKS_PANEL_TSX, "m140_tp_pending_approvals_filter", (
    "function pendingApprovals(value: unknown): Approval[] {",
    'row.status !== "pending"',
    "typeof row.metadata.task_id !== \"string\"",
    'row.risk_level !== "low" && row.risk_level !== "medium" && row.risk_level !== "high"',
), observable_rows(computed_rows(TP_PA_ITEMS, _tp_pending_approvals_row_model), _tp_pending_approvals_row_model, TP_PA_FAULTS),
    _tp_pending_approvals_row_model, TP_PA_FAULTS, gap=450)


def _tp_query_enabled_model(state, fault):
    has_room, has_user, can_approve, has_input_req_approval = state
    return (
        (has_room or fault == "skip-room")
        and (has_user or fault == "skip-user")
        and (can_approve or fault == "skip-can-approve")
        and (has_input_req_approval or fault == "skip-task-need")
    )


TP_QE_FAULTS = ("skip-room", "skip-user", "skip-can-approve", "skip-task-need")
TP_QE_ITEMS = [
    (f"r{int(r)}-u{int(u)}-c{int(c)}-t{int(t)}", (r, u, c, t))
    for r, u, c, t in product((False, True), repeat=4)
]

matrix(TASKS_PANEL_TSX, "m140_tp_approvals_query_enabled", (
    'queryKey: ["room-task-approvals", roomId, userId],',
    'enabled: Boolean(roomId && userId && canApprove && tasks.some((task) => task.status === "input_required" && task.approval_id)),',
), observable_rows(computed_rows(TP_QE_ITEMS, _tp_query_enabled_model), _tp_query_enabled_model, TP_QE_FAULTS),
    _tp_query_enabled_model, TP_QE_FAULTS, gap=300)


def _tp_progress_bound_model(state, fault):
    is_num, is_finite, gt_0, lt_100 = state
    if not is_num or not is_finite:
        return "null"
    if not gt_0 and fault != "allow-zero-neg":
        return "null"
    if not lt_100 and fault != "allow-ge-100":
        return "null"
    return "percent"


TP_PB_FAULTS = ("allow-zero-neg", "allow-ge-100")
TP_PB_ITEMS = [
    (f"n{int(n)}-f{int(f)}-g{int(g)}-l{int(l)}", (n, f, g, l))
    for n, f, g, l in product((False, True), repeat=4)
    if n and f
]

matrix(TASKS_PANEL_TSX, "m140_tp_task_progress_bounds", (
    "export function taskProgress(value: unknown): number | null {",
    'return typeof value === "number" && Number.isFinite(value) && value > 0 && value < 100 ? value : null;',
), observable_rows(computed_rows(TP_PB_ITEMS, _tp_progress_bound_model), _tp_progress_bound_model, TP_PB_FAULTS),
    _tp_progress_bound_model, TP_PB_FAULTS, gap=250)


# ==============================================================================
# 9. frontend/src/components/panels/KnowledgePanel.tsx
# ==============================================================================

def _kp_guards_model(state, fault):
    encrypted, can_create, submitting, has_draft, editing = state
    if encrypted and fault != "skip-encrypted-return":
        return "encrypted_empty"
    if editing:
        if (not can_create or submitting) and fault != "skip-submit-guard":
            return "submit_blocked"
        if not has_draft and fault != "skip-draft-check":
            return "input_error"
        return "submit_ok"
    return "show_create_btn" if (can_create and fault != "skip-create-gate") else "read_only"


KP_GD_FAULTS = ("skip-encrypted-return", "skip-submit-guard", "skip-draft-check", "skip-create-gate")
KP_GD_ITEMS = [
    (f"e{int(e)}-c{int(c)}-s{int(s)}-d{int(d)}-ed{int(ed)}", (e, c, s, d, ed))
    for e, c, s, d, ed in product((False, True), repeat=5)
]

matrix(KNOWLEDGE_PANEL_TSX, "m140_kp_encrypted_and_submit_guards", (
    "if (!canCreate || submitting.current) return;",
    'setInputError("请填写标题和正文。");',
    "if (encrypted) return <div className=\"room-panel\">",
    "{canCreate && !editing && <button type=\"button\" ref={createTrigger} className=\"room-panel__primary\"",
    "{canCreate && editing && <form className=\"room-panel__card room-panel__form\" onSubmit={submit}>",
), observable_rows(computed_rows(KP_GD_ITEMS, _kp_guards_model), _kp_guards_model, KP_GD_FAULTS),
    _kp_guards_model, KP_GD_FAULTS, gap=2000)


# ==============================================================================
# 10. frontend/src/components/panels/DialoguePanel.tsx
# ==============================================================================

def _dp_rpc_and_guards_model(state, fault):
    res_ok, has_data_err, has_loop, text_nonempty, poll_status_active = state
    if not res_ok and fault != "skip-res-ok":
        return "throw_service"
    if has_data_err and fault != "skip-data-err":
        return "throw_rpc"
    if not has_loop and fault != "skip-loop-guard":
        return "noop"
    if not text_nonempty and fault != "skip-text-guard":
        return "noop"
    if not poll_status_active and fault != "keep-polling":
        return "stop_poll"
    return "continue"


DP_RG_FAULTS = ("skip-res-ok", "skip-data-err", "skip-loop-guard", "skip-text-guard", "keep-polling")
DP_RG_ITEMS = [
    (f"ro{int(ro)}-de{int(de)}-hl{int(hl)}-tn{int(tn)}-pa{int(pa)}", (ro, de, hl, tn, pa))
    for ro, de, hl, tn, pa in product((False, True), repeat=5)
]

matrix(DIALOGUE_PANEL_TSX, "m140_dp_rpc_and_loop_guards", (
    'if (!res.ok) throw new Error("暂时无法连接对话服务，请稍后重试。");',
    'if (data.error) throw new Error(data.error.message ?? "操作未完成，请重试。");',
    "if (!topic.trim()) return;",
    'if (status.status !== "active") stopPolling();',
    "if (!loop || !injectText.trim()) return;",
), observable_rows(computed_rows(DP_RG_ITEMS, _dp_rpc_and_guards_model), _dp_rpc_and_guards_model, DP_RG_FAULTS),
    _dp_rpc_and_guards_model, DP_RG_FAULTS, gap=3000)


# ==============================================================================
# 11. Extended Wave 193C domain helpers (roomPermissionsMembers.ts)
# ==============================================================================

def _rpm_eth_addr_preview_model(state, fault):
    is_str, valid_eth = state
    if not is_str and fault != "skip-str":
        return "null"
    if not valid_eth and fault != "skip-regex":
        return "null"
    return "masked_preview"


RPM_EA_FAULTS = ("skip-str", "skip-regex")
RPM_EA_ITEMS = [
    (f"s{int(s)}-v{int(v)}", (s, v))
    for s, v in product((False, True), repeat=2)
]

matrix(DOMAIN_TS, "m140_rpm_format_eth_address_preview", (
    "export function formatTechnicalAddressPreview(value: unknown): string | null {",
    'if (typeof value !== "string" || !isValidEncryptionAddress(value)) return null;',
    "return `${trimmed.slice(0, 6)}…${trimmed.slice(-4)}`;",
), observable_rows(computed_rows(RPM_EA_ITEMS, _rpm_eth_addr_preview_model), _rpm_eth_addr_preview_model, RPM_EA_FAULTS),
    _rpm_eth_addr_preview_model, RPM_EA_FAULTS, gap=300)


def _rpm_nonneg_pos_int_model(state, fault):
    fn, is_num, is_finite, sign = state
    if (not is_num or not is_finite) and fault != "skip-finite":
        return "fallback"
    if fn == "nonneg":
        if sign == "neg" and fault != "allow-neg":
            return "zero"
        return "floored"
    if sign in ("neg", "zero") and fault != "allow-non-pos":
        return "fallback"
    return "floored"


RPM_NP_FAULTS = ("skip-finite", "allow-neg", "allow-non-pos")
RPM_NP_ITEMS = [
    (f"{fn}-n{int(n)}-f{int(f)}-{sg}", (fn, n, f, sg))
    for fn in ("nonneg", "pos")
    for n, f in product((False, True), repeat=2)
    for sg in ("neg", "zero", "pos")
    if (n and f) or sg == "pos"
]

matrix(DOMAIN_TS, "m140_rpm_int_boundary_helpers", (
    "function nonNegativeInt(value: unknown, fallback: number): number {",
    'if (typeof value !== "number" || !Number.isFinite(value)) return fallback;',
    "if (value < 0) return 0;",
    "function positiveInt(value: unknown, fallback: number): number {",
    "return floored < 1 ? fallback : floored;",
), observable_rows(computed_rows(RPM_NP_ITEMS, _rpm_nonneg_pos_int_model), _rpm_nonneg_pos_int_model, RPM_NP_FAULTS),
    _rpm_nonneg_pos_int_model, RPM_NP_FAULTS, gap=450)


def _rpm_summarize_house_rules_model(state, fault):
    has_cannot, has_ask, has_notes = state
    parts = []
    if has_cannot and fault != "skip-cannot-item":
        parts.append("c")
    if has_ask and fault != "skip-ask-item":
        parts.append("a")
    if has_notes and fault != "skip-notes-item":
        parts.append("n")
    return "_".join(parts) or "empty"


RPM_HR_FAULTS = ("skip-cannot-item", "skip-ask-item", "skip-notes-item")
RPM_HR_ITEMS = [
    (f"c{int(c)}-a{int(a)}-n{int(n)}", (c, a, n))
    for c, a, n in product((False, True), repeat=3)
]

matrix(DOMAIN_TS, "m140_rpm_summarize_house_rules", (
    "export function summarizeHouseRules(",
    'if (row.decision === "cannot") items.push(`建议禁止：${label}`);',
    "else items.push(`${label}前必须我确认`);",
    "if (noteLines.length > 0) {",
), observable_rows(computed_rows(RPM_HR_ITEMS, _rpm_summarize_house_rules_model), _rpm_summarize_house_rules_model, RPM_HR_FAULTS),
    _rpm_summarize_house_rules_model, RPM_HR_FAULTS, gap=500)


def _rpm_plain_scope_label_model(state, fault):
    is_str, non_empty, in_map, cleaned_nonempty = state
    if (not is_str or not non_empty) and fault != "skip-empty":
        return "unnamed"
    if in_map and fault != "skip-map":
        return "mapped_label"
    if cleaned_nonempty and fault != "skip-fallback-clean":
        return "cleaned_label"
    return "unnamed"


RPM_SL_FAULTS = ("skip-empty", "skip-map", "skip-fallback-clean")
RPM_SL_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-m{int(m)}-c{int(c)}", (s, ne, m, c))
    for s, ne, m, c in product((False, True), repeat=4)
    if (s and ne) or (not m and not c)
]

matrix(DOMAIN_TS, "m140_rpm_plain_scope_label", (
    "export function plainScopeLabel(scope: unknown): string {",
    'if (typeof scope !== "string") return "未命名操作";',
    "const mapped = SCOPE_LABELS.get(norm);",
    "if (mapped) return mapped;",
    'return safeDisplayText(norm.replace(/[._-]+/gu, " "), 32) || "未命名操作";',
), observable_rows(computed_rows(RPM_SL_ITEMS, _rpm_plain_scope_label_model), _rpm_plain_scope_label_model, RPM_SL_FAULTS),
    _rpm_plain_scope_label_model, RPM_SL_FAULTS, gap=400)


def _pp_member_removal_handler_model(state, fault):
    needs_confirm, confirmed, fetch_throws, is_abort, res_ok, has_revocations, settled = state
    if needs_confirm and not confirmed and fault != "skip-confirm-step":
        return "await_confirm"
    if fetch_throws:
        if is_abort and fault != "skip-abort-msg":
            return "timeout_error"
        return "network_error"
    if not res_ok and fault != "skip-http-error":
        return "retry_http_error"
    if not has_revocations and fault != "skip-no-revocations":
        return "done_direct"
    if settled and fault != "skip-settled-done":
        return "done_verified"
    return "partial_retry_banner"


PP_MR_FAULTS = ("skip-confirm-step", "skip-abort-msg", "skip-http-error", "skip-no-revocations", "skip-settled-done")
PP_MR_ITEMS = [
    (f"nc{int(nc)}-cf{int(cf)}-ft{int(ft)}-ab{int(ab)}-ok{int(ok)}-rv{int(rv)}-st{int(st)}", (nc, cf, ft, ab, ok, rv, st))
    for nc, cf, ft, ab, ok, rv, st in product((False, True), repeat=7)
    if (not nc or not ft)
    and (not ft or (ok and not rv and not st))
    and (ab == ft)
    and (ok or (not rv and not st))
    and (rv or not st)
]

matrix(PERM_PANEL_TSX, "m140_pp_member_removal_handler_flow", (
    'if (plan === "needs-confirm" && confirmRemoveId !== member.user_id) {',
    "if (!res.ok) {",
    "if (created.length === 0) {",
    "if (settled) {",
    'error instanceof DOMException && error.name === "AbortError"',
), observable_rows(computed_rows(PP_MR_ITEMS, _pp_member_removal_handler_model), _pp_member_removal_handler_model, PP_MR_FAULTS),
    _pp_member_removal_handler_model, PP_MR_FAULTS, gap=2500)


def _pm_binding_and_controls_model(state, fault):
    is_encrypted, has_my_member, mismatch, binding, has_key, is_owner, member_is_owner, role_busy = state
    show_card = is_encrypted and has_my_member and fault != "skip-binding-card"
    show_bind_btn = show_card and mismatch and fault != "skip-mismatch-btn"
    bind_disabled = show_bind_btn and (binding or not has_key) and fault != "skip-bind-disable"
    select_disabled = (not is_owner or role_busy) and fault != "skip-role-disable"
    show_remove = is_owner and not member_is_owner and fault != "skip-owner-remove-guard"
    return f"c{int(show_card)}-b{int(show_bind_btn)}-bd{int(bind_disabled)}-sd{int(select_disabled)}-rm{int(show_remove)}"


PM_BC_FAULTS = ("skip-binding-card", "skip-mismatch-btn", "skip-bind-disable", "skip-role-disable", "skip-owner-remove-guard")
PM_BC_ITEMS = [
    (f"e{int(e)}-m{int(m)}-mm{int(mm)}-bg{int(bg)}-hk{int(hk)}-o{int(o)}-mo{int(mo)}-rb{int(rb)}", (e, m, mm, bg, hk, o, mo, rb))
    for e, m, mm, bg, hk, o, mo, rb in product((False, True), repeat=8)
    if (e and m and (not bg or not hk)) and (mm == hk) and (not rb or o) and (mo == (not o))
]

matrix(PERM_MEMBERS_TSX, "m140_pm_binding_and_role_controls", (
    "{isEncrypted && myMember && (",
    "{addressMismatch && (",
    "disabled={bindingAddress || !hasUnlockedXmtpKey()}",
    "disabled={!effectiveIsOwner || roleChangeBusy}",
    '{effectiveIsOwner && m.role !== "owner" && (',
), observable_rows(computed_rows(PM_BC_ITEMS, _pm_binding_and_controls_model), _pm_binding_and_controls_model, PM_BC_FAULTS),
    _pm_binding_and_controls_model, PM_BC_FAULTS, gap=3800)


def _pm_empty_states_model(state, fault):
    loading, count_zero, has_load_error = state
    if loading and count_zero and fault != "skip-loading":
        return "loading"
    if not loading and count_zero and not has_load_error and fault != "skip-empty":
        return "empty"
    return "list_or_error"


PM_ES_FAULTS = ("skip-loading", "skip-empty")
PM_ES_ITEMS = [
    (f"l{int(l)}-z{int(z)}-e{int(e)}", (l, z, e))
    for l, z, e in product((False, True), repeat=3)
]

matrix(PERM_MEMBERS_TSX, "m140_pm_empty_loading_states", (
    '{loading && members.length === 0 && <p className="panel-empty">加载中…</p>}',
    '{!loading && members.length === 0 && !loadError && <p className="panel-empty">暂无成员</p>}',
), observable_rows(computed_rows(PM_ES_ITEMS, _pm_empty_states_model), _pm_empty_states_model, PM_ES_FAULTS),
    _pm_empty_states_model, PM_ES_FAULTS, gap=300)


def _pi_status_and_generated_model(state, fault):
    revoked, remaining_zero, expired, copy_copied, show_full = state
    if revoked and fault != "skip-revoked-label":
        status = "revoked"
    elif remaining_zero and fault != "skip-exhausted-label":
        status = "exhausted"
    elif expired and fault != "skip-expired-label":
        status = "expired"
    else:
        status = "remaining"
    copy_state = "copied" if (copy_copied and fault != "skip-copied-ui") else "pending"
    full_url = "shown" if (show_full and fault != "skip-full-url") else "hidden"
    return f"{status}:{copy_state}:{full_url}"


PI_SG_FAULTS = ("skip-revoked-label", "skip-exhausted-label", "skip-expired-label", "skip-copied-ui", "skip-full-url")
PI_SG_ITEMS = [
    (f"rv{int(rv)}-rz{int(rz)}-ex{int(ex)}-cp{int(cp)}-sf{int(sf)}", (rv, rz, ex, cp, sf))
    for rv, rz, ex, cp, sf in product((False, True), repeat=5)
    if (not rv or (not rz and not ex)) and (not rz or not ex)
]

matrix(PERM_INVITE_TSX, "m140_pi_status_label_and_generated_url", (
    'if (inv.revoked_at) return "已吊销";',
    'if (remaining <= 0) return "已用完";',
    'if (inv.is_expired) return "已过期";',
    '{generatedInvite.copyState === "copied" ? "邀请链接已复制，可直接发给对方" : "复制后可直接发给对方"}',
    "{showGeneratedInviteUrl && (",
), observable_rows(computed_rows(PI_SG_ITEMS, _pi_status_and_generated_model), _pi_status_and_generated_model, PI_SG_FAULTS),
    _pi_status_and_generated_model, PI_SG_FAULTS, gap=3500)


def _kp_document_parsers_model(state, fault):
    is_rec, has_str_id, has_str_title, has_str_updated, is_arr_docs, is_bool_more = state
    if (not is_rec or not has_str_id or not has_str_title or not has_str_updated) and fault != "skip-summary-guard":
        return "throw_invalid_doc"
    if (not is_arr_docs or not is_bool_more) and fault != "skip-page-guard":
        return "throw_invalid_page"
    return "parsed_ok"


KP_DP_FAULTS = ("skip-summary-guard", "skip-page-guard")
KP_DP_ITEMS = [
    (f"r{int(r)}-i{int(i)}-t{int(t)}-u{int(u)}-d{int(d)}-m{int(m)}", (r, i, t, u, d, m))
    for r, i, t, u, d, m in product((False, True), repeat=6)
    if (r + i + t + u >= 3)
]

matrix(KNOWLEDGE_PANEL_TSX, "m140_kp_document_runtime_parsers", (
    "function documentSummary(value: unknown): DocumentSummary {",
    'throw new Error("Invalid room document");',
    "function documentPage(value: unknown): DocumentPage {",
    'throw new Error("Invalid room document page");',
), observable_rows(computed_rows(KP_DP_ITEMS, _kp_document_parsers_model), _kp_document_parsers_model, KP_DP_FAULTS),
    _kp_document_parsers_model, KP_DP_FAULTS, gap=600)


def _kp_draft_and_perform_model(state, fault):
    title_ok, content_ok, in_flight, mounted, action = state
    if (not title_ok or not content_ok) and fault != "skip-draft-bounds":
        return "null_draft"
    if in_flight and fault != "allow-concurrent-perform":
        return "noop"
    if not mounted and fault != "ignore-unmount":
        return "drop_after_unmount"
    return f"do_{action}"


KP_PF_FAULTS = ("skip-draft-bounds", "allow-concurrent-perform", "ignore-unmount")
KP_PF_ITEMS = [
    (f"t{int(t)}-c{int(c)}-if{int(inf)}-m{int(m)}-{act}", (t, c, inf, m, act))
    for t, c, inf, m in product((False, True), repeat=4)
    for act in ("open", "copy", "quote")
    if (t and c) or act == "open"
]

matrix(KNOWLEDGE_PANEL_TSX, "m140_kp_draft_bounds_and_perform", (
    "return draft.title && draft.title.length <= 256 && draft.content && draft.content.length <= 65536 ? draft : null;",
    "if (inFlight.current) return;",
    "if (!mounted.current) return;",
    'if (action === "open") setExpanded(true);',
    'if (action === "quote") onQuote?.(`引用《${title}》\\n${detail.content}`);',
), observable_rows(computed_rows(KP_PF_ITEMS, _kp_draft_and_perform_model), _kp_draft_and_perform_model, KP_PF_FAULTS),
    _kp_draft_and_perform_model, KP_PF_FAULTS, gap=2500)


def _tp_task_status_map_model(state, fault):
    raw_status = state[0]
    mapping = {
        "input_required": "g0_warn",
        "submitted": "g1_info",
        "queued": "g1_info",
        "working": "g1_info",
        "completed": "g2_ok",
        "failed": "g2_danger",
        "canceled": "g2_neutral",
    }
    if raw_status == "input_required" and fault == "skip-input-required":
        return "g1_neutral"
    if raw_status in ("completed", "failed", "canceled") and fault == "skip-terminal":
        return "g1_neutral"
    return mapping.get(raw_status, "g1_neutral")


TP_SM_FAULTS = ("skip-input-required", "skip-terminal")
TP_SM_ITEMS = [
    (f"st_{s}", (s,))
    for s in ("input_required", "submitted", "queued", "working", "completed", "failed", "canceled", "other")
]

matrix(TASKS_PANEL_TSX, "m140_tp_task_status_mapping", (
    '["input_required", { group: 0, label: "待确认", tone: "warn" }],',
    '["completed", { group: 2, label: "已完成", tone: "ok" }],',
    '["failed", { group: 2, label: "未完成", tone: "danger" }],',
    '["canceled", { group: 2, label: "已取消", tone: "neutral" }],',
    "return status.get(value) ?? unknownStatus;",
), observable_rows(computed_rows(TP_SM_ITEMS, _tp_task_status_map_model), _tp_task_status_map_model, TP_SM_FAULTS),
    _tp_task_status_map_model, TP_SM_FAULTS, gap=600)


def _oap_decide_and_detail_model(state, fault):
    result_ok, action, threw, already_expanded, has_cached_detail = state
    if already_expanded and fault != "skip-collapse":
        detail = "collapse"
    elif has_cached_detail and fault != "refetch-cached":
        detail = "reuse_cache"
    else:
        detail = "fetch_detail"
    if threw and fault != "skip-catch":
        outcome = "err_thrown"
    elif not result_ok and fault != "skip-not-ok":
        outcome = "err_reason"
    else:
        outcome = f"ok_{action}"
    return f"{detail}:{outcome}"


OAP_DD_FAULTS = ("skip-collapse", "refetch-cached", "skip-catch", "skip-not-ok")
OAP_DD_ITEMS = [
    (f"ro{int(ro)}-{act}-th{int(th)}-ex{int(ex)}-cd{int(cd)}", (ro, act, th, ex, cd))
    for ro, th, ex, cd in product((False, True), repeat=4)
    for act in ("approve", "deny", "resend")
    if (act == "approve" or (ro and not th and not ex and not cd))
]

matrix(OWNER_APPROVAL_TSX, "m140_oap_toggle_detail_and_decide", (
    "if (expandedId === requestId) {",
    'setDetails((prev) => (prev[requestId] ? prev : { ...prev, [requestId]: "loading" }));',
    "if (result.ok) {",
    'action === "approve" ? "已批准" : action === "deny" ? "已拒绝" : "已请求重发回执",',
    'setActionFeedback({ kind: "err", text: result.reason ?? "操作未完成" });',
), observable_rows(computed_rows(OAP_DD_ITEMS, _oap_decide_and_detail_model), _oap_decide_and_detail_model, OAP_DD_FAULTS),
    _oap_decide_and_detail_model, OAP_DD_FAULTS, gap=1400)


def _rpm_draft_warnings_model(state, fault):
    has_forbidden, has_dup, has_invalid = state
    parts = []
    if has_forbidden and fault != "skip-forbidden-warn":
        parts.append("f")
    if has_dup and fault != "skip-dup-warn":
        parts.append("d")
    if has_invalid and fault != "skip-invalid-warn":
        parts.append("i")
    return "_".join(parts) or "none"


RPM_DW_FAULTS = ("skip-forbidden-warn", "skip-dup-warn", "skip-invalid-warn")
RPM_DW_ITEMS = [
    (f"f{int(f)}-d{int(d)}-i{int(i)}", (f, d, i))
    for f, d, i in product((False, True), repeat=3)
]

matrix(DOMAIN_TS, "m140_rpm_house_rule_warning_text", (
    "if (forbiddenScopes.length > 0) {",
    "if (duplicateScopes.length > 0) {",
    "if (invalidScopes.length > 0) {",
    'warningText: warnings.length > 0 ? warnings.join(" ") : null,',
), observable_rows(computed_rows(RPM_DW_ITEMS, _rpm_draft_warnings_model), _rpm_draft_warnings_model, RPM_DW_FAULTS),
    _rpm_draft_warnings_model, RPM_DW_FAULTS, gap=500)


def _rpm_normalize_role_and_jargon_model(state, fault):
    raw_role, is_str, has_jargon = state
    if raw_role == "owner" and fault != "skip-owner-role":
        role = "owner"
    elif raw_role == "viewer" and fault != "skip-viewer-role":
        role = "viewer"
    else:
        role = "member"
    jargon = is_str and has_jargon and fault != "skip-jargon-detect"
    return f"{role}:j{int(jargon)}"


RPM_NR_FAULTS = ("skip-owner-role", "skip-viewer-role", "skip-jargon-detect")
RPM_NR_ITEMS = [
    (f"r_{r}-s{int(s)}-j{int(j)}", (r, s, j))
    for r in ("owner", "viewer", "member", "unknown")
    for s, j in product((False, True), repeat=2)
]

matrix(DOMAIN_TS, "m140_rpm_normalize_role_and_jargon", (
    "export function containsEngineerJargon(value: unknown): boolean {",
    "return ENGINEER_JARGON_PATTERN.test(value);",
    "export function normalizeMemberRole(role: unknown): MemberRoleKind {",
    'if (role === "owner") return "owner";',
    'if (role === "viewer") return "viewer";',
), observable_rows(computed_rows(RPM_NR_ITEMS, _rpm_normalize_role_and_jargon_model), _rpm_normalize_role_and_jargon_model, RPM_NR_FAULTS),
    _rpm_normalize_role_and_jargon_model, RPM_NR_FAULTS, gap=6500)


def _dp_ui_controls_model(state, fault):
    has_loop, status, loading, topic_nonempty, enough_agents, inject_nonempty = state
    if not has_loop:
        start_disabled = (loading or not topic_nonempty or not enough_agents) and fault != "skip-start-disable"
        hint = (not enough_agents) and fault != "skip-agents-hint"
        return f"setup:sd{int(start_disabled)}:h{int(hint)}"
    if status == "active":
        send_disabled = (not inject_nonempty or loading) and fault != "skip-inject-disable"
        ctrl_disabled = loading and fault != "skip-ctrl-disable"
        return f"active:in{int(send_disabled)}:ct{int(ctrl_disabled)}"
    if status == "consensus" and fault != "skip-consensus-badge":
        return "consensus:restart"
    return "ended:restart"


DP_UC_FAULTS = ("skip-start-disable", "skip-agents-hint", "skip-inject-disable", "skip-ctrl-disable", "skip-consensus-badge")
DP_UC_ITEMS = [
    (f"hl{int(hl)}-{st}-ld{int(ld)}-tp{int(tp)}-ea{int(ea)}-ij{int(ij)}", (hl, st, ld, tp, ea, ij))
    for hl in (False, True)
    for st in ("active", "consensus", "canceled")
    for ld, tp, ea, ij in product((False, True), repeat=4)
    if (not hl and st == "active" and not ij)
    or (hl and st == "active" and not tp and not ea)
    or (hl and st in ("consensus", "canceled") and not ld and not tp and not ea and not ij)
]

matrix(DIALOGUE_PANEL_TSX, "m140_dp_panel_ui_control_gates", (
    'const isActive = loop?.status === "active";',
    "disabled={loading || !topic.trim() || onlineAgents.length < 2}",
    "{onlineAgents.length < 2 && (",
    "disabled={!injectText.trim() || loading}",
    "{!isActive && (",
), observable_rows(computed_rows(DP_UC_ITEMS, _dp_ui_controls_model), _dp_ui_controls_model, DP_UC_FAULTS),
    _dp_ui_controls_model, DP_UC_FAULTS, gap=3000)


def _kp_panel_render_states_model(state, fault):
    is_pending, is_error, docs_zero, has_next, fetching_next = state
    show_empty = (not is_pending and not is_error and docs_zero) and fault != "skip-empty-gate"
    show_pending = is_pending and fault != "skip-pending-gate"
    show_error = is_error and fault != "skip-error-gate"
    show_more = has_next and fault != "skip-more-gate"
    more_disabled = show_more and fetching_next and fault != "skip-more-disable"
    return f"e{int(show_empty)}-p{int(show_pending)}-er{int(show_error)}-m{int(show_more)}-md{int(more_disabled)}"


KP_RS_FAULTS = ("skip-empty-gate", "skip-pending-gate", "skip-error-gate", "skip-more-gate", "skip-more-disable")
KP_RS_ITEMS = [
    (f"p{int(p)}-er{int(er)}-dz{int(dz)}-hn{int(hn)}-fn{int(fn)}", (p, er, dz, hn, fn))
    for p, er, dz, hn, fn in product((False, True), repeat=5)
    if hn or not fn
]

matrix(KNOWLEDGE_PANEL_TSX, "m140_kp_list_and_pagination_gates", (
    "{!knowledge.isPending && !knowledge.isError && documents.length === 0 && <section className=\"room-panel__empty\">",
    '{knowledge.isPending && <p role="status" className="room-panel__intro">正在查看资料…</p>}',
    "{knowledge.isError && <div className=\"room-panel__actions\">",
    "{knowledge.hasNextPage && <div className=\"room-panel__actions\">",
    "disabled={knowledge.isFetchingNextPage}",
), observable_rows(computed_rows(KP_RS_ITEMS, _kp_panel_render_states_model), _kp_panel_render_states_model, KP_RS_FAULTS),
    _kp_panel_render_states_model, KP_RS_FAULTS, gap=1600)


def _kp_document_detail_model(state, fault):
    is_rec, doc_rec, has_content, author_valid, summary_ok = state
    if (not is_rec or not doc_rec) and fault != "skip-doc-rec":
        return "throw_invalid_detail"
    if not has_content and fault != "skip-content-str":
        return "throw_invalid_detail"
    if not author_valid and fault != "skip-author-type":
        return "throw_invalid_detail"
    if not summary_ok and fault != "skip-summary-check":
        return "throw_invalid_doc"
    return "detail_ok"


KP_DT_FAULTS = ("skip-doc-rec", "skip-content-str", "skip-author-type", "skip-summary-check")
KP_DT_ITEMS = [
    (f"r{int(r)}-d{int(d)}-c{int(c)}-a{int(a)}-s{int(s)}", (r, d, c, a, s))
    for r, d, c, a, s in product((False, True), repeat=5)
]

matrix(KNOWLEDGE_PANEL_TSX, "m140_kp_document_detail_parser", (
    "function documentDetail(value: unknown): RoomDocument {",
    'if (!isRecord(value) || !isRecord(value.doc) || typeof value.doc.content !== "string"',
    '|| (value.doc.author_id !== null && typeof value.doc.author_id !== "string")) {',
    'throw new Error("Invalid room document detail");',
    "return { ...documentSummary(value.doc), content: value.doc.content, author_id: value.doc.author_id };",
), observable_rows(computed_rows(KP_DT_ITEMS, _kp_document_detail_model), _kp_document_detail_model, KP_DT_FAULTS),
    _kp_document_detail_model, KP_DT_FAULTS, gap=350)


def _tp_approval_render_model(state, fault):
    has_title, is_high_risk, is_success, confirm, is_pending, is_error = state
    if not has_title and fault != "skip-title-guard":
        return "null"
    badge = "high" if (is_high_risk and fault != "skip-high-badge") else "normal"
    if is_success and fault != "skip-success-state":
        return f"{badge}:approved"
    btn = "pending" if is_pending else ("confirm" if (confirm and fault != "skip-confirm-label") else "approve")
    err = ":err" if (is_error and fault != "skip-error-alert") else ""
    return f"{badge}:{btn}{err}"


TP_AR_FAULTS = ("skip-title-guard", "skip-high-badge", "skip-success-state", "skip-confirm-label", "skip-error-alert")
TP_AR_ITEMS = [
    (f"t{int(t)}-h{int(h)}-s{int(s)}-c{int(c)}-p{int(p)}-e{int(e)}", (t, h, s, c, p, e))
    for t, h, s, c, p, e in product((False, True), repeat=6)
    if (t or (not h and not s and not c and not p and not e)) and (not s or (not c and not p and not e))
]

matrix(TASKS_PANEL_TSX, "m140_tp_approval_action_render_states", (
    "if (!title) return null;",
    '{approval.risk_level === "high" && <span className="room-panel__badge room-panel__badge--danger">高风险</span>}',
    '{decision.isSuccess ? <span role="status">已通过</span> : <div className="room-panel__actions">',
    '{decision.isPending ? "正在通过" : confirm ? "确认通过" : "通过"}',
    '{decision.isError && <p role="alert" className="room-panel__error">未能通过，请稍后再试。</p>}',
), observable_rows(computed_rows(TP_AR_ITEMS, _tp_approval_render_model), _tp_approval_render_model, TP_AR_FAULTS),
    _tp_approval_render_model, TP_AR_FAULTS, gap=550)


def _rpm_safe_ts_and_decision_model(state, fault):
    is_str, non_empty, finite_ts, decision_cannot = state
    if (not is_str or not non_empty or not finite_ts) and fault != "skip-ts-guard":
        ts = "null"
    else:
        ts = "ms"
    label = "cannot" if (decision_cannot and fault != "force-ask-decision") else "ask"
    return f"{ts}:{label}"


RPM_TD_FAULTS = ("skip-ts-guard", "force-ask-decision")
RPM_TD_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-f{int(f)}-c{int(c)}", (s, ne, f, c))
    for s, ne, f, c in product((False, True), repeat=4)
]

matrix(DOMAIN_TS, "m140_rpm_safe_timestamp_and_decision_label", (
    "function safeTimestamp(value: unknown): number | null {",
    'if (typeof value !== "string") return null;',
    "return Number.isFinite(ts) ? ts : null;",
    "export function plainScopeDecisionLabel(decision: unknown): string {",
    'return decision === "cannot" ? "禁止执行" : "需我确认";',
), observable_rows(computed_rows(RPM_TD_ITEMS, _rpm_safe_ts_and_decision_model), _rpm_safe_ts_and_decision_model, RPM_TD_FAULTS),
    _rpm_safe_ts_and_decision_model, RPM_TD_FAULTS, gap=14500)


def _prl_scope_hint_and_row_edit_model(state, fault):
    has_scope, friendly_differs, row_count_nonzero = state
    hint = has_scope and friendly_differs and fault != "skip-scope-hint"
    list_shown = row_count_nonzero and fault != "skip-list-gate"
    return f"h{int(hint)}-l{int(list_shown)}"


PRL_SH_FAULTS = ("skip-scope-hint", "skip-list-gate")
PRL_SH_ITEMS = [
    (f"s{int(s)}-f{int(f)}-r{int(r)}", (s, f, r))
    for s, f, r in product((False, True), repeat=3)
]

matrix(PERM_RULES_TSX, "m140_prl_scope_hint_and_list_gate", (
    "{hrScopes.length > 0 && (",
    'const friendly = row.scope.trim() ? plainScopeLabel(row.scope) : "";',
    "{friendly && friendly !== row.scope.trim().toLowerCase() && (",
), observable_rows(computed_rows(PRL_SH_ITEMS, _prl_scope_hint_and_row_edit_model), _prl_scope_hint_and_row_edit_model, PRL_SH_FAULTS),
    _prl_scope_hint_and_row_edit_model, PRL_SH_FAULTS, gap=600)


def _oap_seat_filter_and_poll_model(state, fault):
    same_room, port_gt_0, list_throws, poll_gt_0 = state
    if list_throws and fault != "skip-helper-catch":
        return "helper_down"
    seat_ok = same_room and port_gt_0 and fault != "skip-seat-filter"
    poll_on = poll_gt_0 and fault != "skip-poll-gate"
    return f"s{int(seat_ok)}-p{int(poll_on)}"


OAP_SF_FAULTS = ("skip-helper-catch", "skip-seat-filter", "skip-poll-gate")
OAP_SF_ITEMS = [
    (f"sr{int(sr)}-pg{int(pg)}-lt{int(lt)}-pl{int(pl)}", (sr, pg, lt, pl))
    for sr, pg, lt, pl in product((False, True), repeat=4)
]

matrix(OWNER_APPROVAL_TSX, "m140_oap_seat_filter_and_poll_gate", (
    "const roomSeats = seats.filter((s) => s.roomId === roomId && s.consolePort > 0);",
    "const unique = new Map<number, SeatViewLocal>();",
    "if (pollMs <= 0) return;",
    "const timer = setInterval(() => void refresh(), pollMs);",
), observable_rows(computed_rows(OAP_SF_ITEMS, _oap_seat_filter_and_poll_model), _oap_seat_filter_and_poll_model, OAP_SF_FAULTS),
    _oap_seat_filter_and_poll_model, OAP_SF_FAULTS, gap=1400)


def _tp_card_actions_model(state, fault):
    has_on_follow, has_summary, approval_room_match, approvals_err = state
    show_follow = has_on_follow and fault != "skip-follow-btn"
    show_copy = has_summary and fault != "skip-copy-btn"
    show_approval = approval_room_match and fault != "skip-room-match"
    show_err = approvals_err and fault != "skip-approvals-err"
    return f"f{int(show_follow)}-c{int(show_copy)}-a{int(show_approval)}-e{int(show_err)}"


TP_CA_FAULTS = ("skip-follow-btn", "skip-copy-btn", "skip-room-match", "skip-approvals-err")
TP_CA_ITEMS = [
    (f"f{int(f)}-s{int(s)}-r{int(r)}-e{int(e)}", (f, s, r, e))
    for f, s, r, e in product((False, True), repeat=4)
]

matrix(TASKS_PANEL_TSX, "m140_tp_card_actions_and_room_match", (
    "{approval?.taskId === task.id && <ApprovalAction key={approval.id} approval={approval} />}",
    "{onFollow || summary ? <div className=\"room-panel__actions\">",
    "{summary && <button type=\"button\" onClick={() => void copy(summary)}><Copy size={15} aria-hidden=\"true\" />复制要点</button>}",
    "{approvals.isError && <p role=\"status\" className=\"room-panel__error\">暂时无法查看待确认的请求。</p>}",
), observable_rows(computed_rows(TP_CA_ITEMS, _tp_card_actions_model), _tp_card_actions_model, TP_CA_FAULTS),
    _tp_card_actions_model, TP_CA_FAULTS, gap=900)


def _pi_role_and_generate_model(state, fault):
    invite_role, creating_link, has_link_error, has_invites = state
    meta_shown = has_invites and fault != "skip-meta-headline"
    role_member = invite_role == "member" and fault != "skip-member-role"
    btn_disabled = creating_link and fault != "skip-create-disable"
    err_shown = has_link_error and fault != "skip-link-err"
    return f"m{int(meta_shown)}-r{int(role_member)}-d{int(btn_disabled)}-e{int(err_shown)}"


PI_RG_FAULTS = ("skip-meta-headline", "skip-member-role", "skip-create-disable", "skip-link-err")
PI_RG_ITEMS = [
    (f"{r}-c{int(c)}-e{int(e)}-i{int(i)}", (r, c, e, i))
    for r in ("member", "viewer")
    for c, e, i in product((False, True), repeat=3)
]

matrix(PERM_INVITE_TSX, "m140_pi_role_choice_and_generate_btn", (
    "{invites.length > 0 && (",
    'checked={inviteRole === "member"}',
    'checked={inviteRole === "viewer"}',
    "disabled={creatingLink}",
    "{linkError && <p className=\"panel-error permissions-feedback-text\">{linkError}</p>}",
), observable_rows(computed_rows(PI_RG_ITEMS, _pi_role_and_generate_model), _pi_role_and_generate_model, PI_RG_FAULTS),
    _pi_role_and_generate_model, PI_RG_FAULTS, gap=1400)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
