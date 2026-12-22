/**
 * Pure domain helpers for Wave 207C (Direction C):
 * - Raycast/Linear command palette deterministic ranking, pinyin/alias matching, grouping & keyboard safety
 * - 1Password/Linear room permission rule conflict detection, strictest-wins resolution & least-privilege advice
 * - Invite quota, expiry countdown & redemption applicant plain-language formatting
 * - Cursor assistant action card risk classification, progress rollup & duplicate-submit lock state machine
 * - Calm E2EE unlock state copy, rail badge accessibility & explicit conflict marker summaries
 *
 * Zero DOM dependencies, zero side effects, zero credential literals, full runtime boundary guards.
 */

import type { ActionCardData, ActionStepStatus } from "./actionCards";
import { isForbiddenRuleScope, plainScopeLabel, safeDisplayText } from "./roomPermissionsMembers";

// ============================================================================
// 1. Plain-language & safety guards
// ============================================================================

const ENGINEERING_JARGON_TERMS: readonly string[] = [
  "xmtp",
  "vault",
  "e2ee",
  "webhook",
  "jsonrpc",
  "payload",
  "token",
  "scope",
  "redemption",
  "rbac",
  "/api/",
];

const CONTROL_CHARS_RE = /[\u0000-\u001f\u007f]+/gu;
const ETH_ADDRESS_RE = /^0x[0-9a-fA-F]{40}$/u;
const SAFE_SCOPE_RE = /^[a-z][a-z0-9_.-]{1,63}$/u;

export function containsForbiddenJargon(value: unknown): boolean {
  if (typeof value !== "string") return false;
  const lowered = value.toLowerCase();
  if (ENGINEERING_JARGON_TERMS.some((term) => lowered.includes(term))) return true;
  if (/0x[0-9a-f]{20,}/iu.test(value)) return true;
  return false;
}

export function sanitizePaletteLabel(value: unknown, fallback = "未命名项目", maxChars = 48): string {
  if (typeof value !== "string") return fallback;
  const limit = Number.isFinite(maxChars) && maxChars > 0 ? Math.floor(maxChars) : 48;
  const cleaned = value.normalize("NFKC").replace(CONTROL_CHARS_RE, " ").replace(/\s+/gu, " ").trim();
  if (!cleaned) return fallback;
  const chars = Array.from(cleaned);
  if (chars.length <= limit) return cleaned;
  return limit <= 1 ? "…" : `${chars.slice(0, limit - 1).join("")}…`;
}

// ============================================================================
// 2. Raycast / Linear Command Palette ranking, pinyin/alias & grouping
// ============================================================================

export type CommandGroupId = "rooms" | "attention" | "assistants" | "actions";

export interface CommandGroupMeta {
  readonly id: CommandGroupId;
  readonly title: string;
  readonly emptyHint: string;
}

export const COMMAND_GROUP_ORDER: readonly CommandGroupId[] = [
  "rooms",
  "attention",
  "assistants",
  "actions",
] as const;

export const COMMAND_GROUP_META: Readonly<Record<CommandGroupId, CommandGroupMeta>> = {
  rooms: { id: "rooms", title: "快速切房", emptyHint: "还没有可切换的房间" },
  attention: { id: "attention", title: "等你处理", emptyHint: "当前没有待你处理的事项" },
  assistants: { id: "assistants", title: "助手总览", emptyHint: "暂时没有助手状态更新" },
  actions: { id: "actions", title: "常用操作", emptyHint: "试试输入「新建」或「外观」" },
};

export interface RankablePaletteCandidate {
  readonly key: string;
  readonly label: string;
  readonly hint?: string;
  readonly group: CommandGroupId;
  readonly aliases?: readonly string[];
  readonly pinyinInitials?: readonly string[];
  readonly priority?: number;
  readonly recentRank?: number;
}

export interface ScoredPaletteCandidate<T extends RankablePaletteCandidate = RankablePaletteCandidate> {
  readonly item: T;
  readonly score: number;
  readonly matchKind: "none" | "exact" | "prefix" | "alias" | "substring" | "subsequence";
}

export interface GroupedPaletteSection<T extends RankablePaletteCandidate = RankablePaletteCandidate> {
  readonly id: CommandGroupId;
  readonly title: string;
  readonly count: number;
  readonly countLabel: string;
  readonly bestScore: number;
  readonly items: readonly T[];
}

export function normalizeSearchInput(value: unknown): string {
  if (typeof value !== "string") return "";
  return value.normalize("NFKC").toLowerCase().replace(CONTROL_CHARS_RE, "").replace(/\s+/gu, "");
}

function isSubsequence(needle: string, haystack: string): boolean {
  if (!needle) return true;
  let pos = 0;
  for (const ch of Array.from(needle)) {
    const found = haystack.indexOf(ch, pos);
    if (found < 0) return false;
    pos = found + ch.length;
  }
  return true;
}

function scoreSingleField(field: string, needle: string): { score: number; kind: ScoredPaletteCandidate["matchKind"] } | null {
  const hay = normalizeSearchInput(field);
  if (!hay) return null;
  if (hay === needle) return { score: -2, kind: "exact" };
  if (hay.startsWith(needle)) return { score: 0, kind: "prefix" };
  if (hay.includes(needle)) return { score: 2, kind: "substring" };
  if (isSubsequence(needle, hay)) return { score: 5, kind: "subsequence" };
  return null;
}

/**
 * Match Chinese label, English/plain aliases, and pinyin initials deterministically.
 * Lower score ranks higher: exact (-2) < prefix (0) < alias/pinyin exact-or-prefix (1) < substring (2) < subsequence (5).
 */
export function matchPaletteCandidate<T extends RankablePaletteCandidate>(
  candidate: T,
  rawQuery: unknown,
): ScoredPaletteCandidate<T> | null {
  const needle = normalizeSearchInput(rawQuery);
  if (!needle) {
    return { item: candidate, score: 0, matchKind: "none" };
  }

  let bestScore = Number.POSITIVE_INFINITY;
  let bestKind: ScoredPaletteCandidate["matchKind"] = "none";

  const consider = (result: { score: number; kind: ScoredPaletteCandidate["matchKind"] } | null, boost = 0, forceAlias = false) => {
    if (!result) return;
    const adjusted = result.score + boost;
    if (adjusted < bestScore) {
      bestScore = adjusted;
      bestKind = forceAlias ? "alias" : result.kind;
    }
  };

  consider(scoreSingleField(candidate.label, needle), 0);

  if (Array.isArray(candidate.pinyinInitials)) {
    for (const py of candidate.pinyinInitials) {
      const hay = normalizeSearchInput(py);
      if (!hay) continue;
      if (hay === needle) consider({ score: -1, kind: "alias" });
      else if (hay.startsWith(needle)) consider({ score: 1, kind: "alias" });
      else if (hay.includes(needle)) consider({ score: 3, kind: "substring" });
    }
  }

  if (Array.isArray(candidate.aliases)) {
    for (const alias of candidate.aliases) {
      const res = scoreSingleField(alias, needle);
      consider(res, res && res.score <= 0 ? 1 : 1, true);
    }
  }

  if (candidate.hint) {
    const res = scoreSingleField(candidate.hint, needle);
    if (res) consider({ score: res.score + 2, kind: res.kind });
  }

  if (!Number.isFinite(bestScore)) return null;
  return { item: candidate, score: bestScore, matchKind: bestKind };
}

function finiteOrDefault(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function formatGroupCountLabel(count: number): string {
  const safe = Number.isFinite(count) && count > 0 ? Math.floor(count) : 0;
  return `${safe} 项`;
}

/**
 * Deterministically rank, deduplicate by key, and group command palette entries.
 * Never mutates input array.
 */
export function rankAndGroupPaletteEntries<T extends RankablePaletteCandidate>(
  candidates: readonly T[],
  rawQuery: unknown,
): GroupedPaletteSection<T>[] {
  if (!Array.isArray(candidates) || candidates.length === 0) return [];
  const needle = normalizeSearchInput(rawQuery);
  const seenKeys = new Set<string>();
  const buckets = new Map<CommandGroupId, ScoredPaletteCandidate<T>[]>();

  for (const candidate of candidates) {
    if (!candidate || typeof candidate.key !== "string" || seenKeys.has(candidate.key)) continue;
    seenKeys.add(candidate.key);
    const scored = matchPaletteCandidate(candidate, needle);
    if (!scored) continue;
    const list = buckets.get(candidate.group) ?? [];
    list.push(scored);
    buckets.set(candidate.group, list);
  }

  const sections: GroupedPaletteSection<T>[] = [];
  for (const groupId of COMMAND_GROUP_ORDER) {
    const list = buckets.get(groupId);
    if (!list || list.length === 0) continue;
    list.sort((a, b) => {
      if (!needle) {
        const recentA = finiteOrDefault(a.item.recentRank, Number.POSITIVE_INFINITY);
        const recentB = finiteOrDefault(b.item.recentRank, Number.POSITIVE_INFINITY);
        if (recentA !== recentB) return recentA - recentB;
      } else if (a.score !== b.score) {
        return a.score - b.score;
      }
      const prioA = finiteOrDefault(a.item.priority, 100);
      const prioB = finiteOrDefault(b.item.priority, 100);
      if (prioA !== prioB) return prioA - prioB;
      const byLabel = a.item.label.localeCompare(b.item.label, "zh-CN");
      if (byLabel !== 0) return byLabel;
      return a.item.key < b.item.key ? -1 : a.item.key > b.item.key ? 1 : 0;
    });
    const bestScore = list.reduce((min, row) => Math.min(min, row.score), Number.POSITIVE_INFINITY);
    sections.push({
      id: groupId,
      title: COMMAND_GROUP_META[groupId].title,
      count: list.length,
      countLabel: formatGroupCountLabel(list.length),
      bestScore,
      items: list.map((row) => row.item),
    });
  }

  if (needle) {
    sections.sort((a, b) => (
      a.bestScore - b.bestScore
      || COMMAND_GROUP_ORDER.indexOf(a.id) - COMMAND_GROUP_ORDER.indexOf(b.id)
    ));
  }
  return sections;
}

export interface PaletteEmptySuggestion {
  readonly id: string;
  readonly label: string;
  readonly query: string;
}

export const DEFAULT_EMPTY_PALETTE_SUGGESTIONS: readonly PaletteEmptySuggestion[] = [
  { id: "new-room", label: "新建房间", query: "新建" },
  { id: "needs-you", label: "等你处理", query: "处理" },
  { id: "assistants", label: "助手总览", query: "助手" },
  { id: "theme", label: "切换外观", query: "外观" },
] as const;

export function buildEmptyStateSuggestions(rawQuery: unknown, maxItems = 3): PaletteEmptySuggestion[] {
  const limit = Number.isFinite(maxItems) && maxItems > 0 ? Math.min(Math.floor(maxItems), DEFAULT_EMPTY_PALETTE_SUGGESTIONS.length) : 3;
  const normalized = normalizeSearchInput(rawQuery);
  return DEFAULT_EMPTY_PALETTE_SUGGESTIONS
    .filter((item) => !normalized || normalizeSearchInput(item.query) !== normalized)
    .slice(0, limit);
}

export function movePaletteSelection(currentIndex: number, delta: number, count: number): number {
  if (!Number.isFinite(count) || count <= 0) return -1;
  const total = Math.floor(count);
  const step = Number.isFinite(delta) ? Math.trunc(delta) : 0;
  const base = Number.isFinite(currentIndex) && currentIndex >= 0 && currentIndex < total
    ? Math.floor(currentIndex)
    : step < 0 ? 0 : -1;
  return ((base + step) % total + total) % total;
}

export function resolveSafeSelection(currentIndex: number, count: number): number {
  if (!Number.isFinite(count) || count <= 0) return -1;
  const total = Math.floor(count);
  if (!Number.isFinite(currentIndex) || currentIndex < 0) return 0;
  return Math.min(Math.floor(currentIndex), total - 1);
}

export function canFirePaletteTriageHotkey({
  isComposing,
  hotkeysArmed,
  hasActiveOrSelectedAttention,
  allSelectedBusy,
}: {
  isComposing: boolean;
  hotkeysArmed: boolean;
  hasActiveOrSelectedAttention: boolean;
  allSelectedBusy: boolean;
}): boolean {
  return !isComposing && hotkeysArmed && hasActiveOrSelectedAttention && !allSelectedBusy;
}

// ============================================================================
// 3. Permission rule conflict detection & least-privilege recommendations
// ============================================================================

export type RuleDecision = "ask" | "cannot";
export type AccessRole = "owner" | "member" | "viewer";

export interface RawRuleEntry {
  readonly scope?: unknown;
  readonly decision?: unknown;
}

export interface RuleConflictItem {
  readonly scope: string;
  readonly plainLabel: string;
  readonly decisions: readonly RuleDecision[];
  readonly resolvedDecision: RuleDecision;
  readonly reason: string;
}

export interface RuleConflictReport {
  readonly conflicts: readonly RuleConflictItem[];
  readonly forbiddenScopes: readonly string[];
  readonly invalidScopes: readonly string[];
  readonly effectiveRules: readonly { readonly scope: string; readonly decision: RuleDecision }[];
  readonly hasConflicts: boolean;
  readonly summaryText: string | null;
}

/** Strictest-wins lattice: "cannot" always dominates "ask". */
export function resolveStrictestDecision(a: RuleDecision, b: RuleDecision): RuleDecision {
  return a === "cannot" || b === "cannot" ? "cannot" : "ask";
}

function normalizeRuleDecision(value: unknown): RuleDecision {
  return value === "cannot" ? "cannot" : "ask";
}

/**
 * Detect conflicting, duplicate, forbidden, and malformed house rule entries.
 * Resolution is always least-privilege (strictest-wins: "cannot" over "ask").
 */
export function detectHouseRuleConflicts(rows: ReadonlyArray<RawRuleEntry> | null | undefined): RuleConflictReport {
  const safeRows = Array.isArray(rows) ? rows : [];
  const decisionsByScope = new Map<string, Set<RuleDecision>>();
  const forbiddenSet = new Set<string>();
  const invalidSet = new Set<string>();

  for (const row of safeRows) {
    if (!row || typeof row !== "object") continue;
    const scope = typeof row.scope === "string" ? row.scope.trim().toLowerCase() : "";
    if (!scope) continue;
    if (isForbiddenRuleScope(scope)) {
      forbiddenSet.add(scope);
      continue;
    }
    if (!SAFE_SCOPE_RE.test(scope)) {
      invalidSet.add(safeDisplayText(scope, 32));
      continue;
    }
    const decision = normalizeRuleDecision(row.decision);
    const seen = decisionsByScope.get(scope) ?? new Set<RuleDecision>();
    seen.add(decision);
    decisionsByScope.set(scope, seen);
  }

  const conflicts: RuleConflictItem[] = [];
  const effectiveRules: Array<{ scope: string; decision: RuleDecision }> = [];

  for (const [scope, decisionSet] of decisionsByScope.entries()) {
    const decisions = [...decisionSet].sort();
    const resolvedDecision = decisions.reduce<RuleDecision>(
      (acc, cur) => resolveStrictestDecision(acc, cur),
      "ask",
    );
    effectiveRules.push({ scope, decision: resolvedDecision });
    if (decisions.length > 1) {
      const label = plainScopeLabel(scope);
      conflicts.push({
        scope,
        plainLabel: label,
        decisions,
        resolvedDecision,
        reason: `「${label}」同时设置了「每次询问」和「建议禁止」，将按更严格的方式（建议禁止）处理。`,
      });
    }
  }

  effectiveRules.sort((a, b) => a.scope.localeCompare(b.scope, "en"));
  const forbiddenScopes = [...forbiddenSet].sort();
  const invalidScopes = [...invalidSet].sort();
  const hasConflicts = conflicts.length > 0;

  let summaryText: string | null = null;
  if (hasConflicts) {
    summaryText = conflicts.length === 1
      ? conflicts[0].reason
      : `有 ${conflicts.length} 项操作存在不同规则，保存时均按更严格的方式（建议禁止）处理。`;
  }

  return {
    conflicts,
    forbiddenScopes,
    invalidScopes,
    effectiveRules,
    hasConflicts,
    summaryText,
  };
}

const ROLE_RANK: Readonly<Record<AccessRole, number>> = {
  viewer: 0,
  member: 1,
  owner: 2,
};

export function normalizeAccessRole(value: unknown): AccessRole {
  if (value === "owner") return "owner";
  if (value === "member") return "member";
  return "viewer";
}

export function isRoleEscalation(currentRole: unknown, nextRole: unknown): boolean {
  return ROLE_RANK[normalizeAccessRole(nextRole)] > ROLE_RANK[normalizeAccessRole(currentRole)];
}

export function explainRoleCapabilities(role: unknown): string {
  const normalized = normalizeAccessRole(role);
  if (normalized === "owner") return "可管理成员、邀请链接、房间规则和审批请求";
  if (normalized === "member") return "可参与对话并带入自己的助手，不能管理房间权限";
  return "仅可阅读房间内容，不能发言或带入助手";
}

export function describeMemberAccessInPlainLanguage({
  role,
  isAssistant,
  isEncrypted,
  hasEncryptionAddress,
}: {
  role: unknown;
  isAssistant: boolean;
  isEncrypted: boolean;
  hasEncryptionAddress: boolean;
}): string {
  const capability = isAssistant
    ? normalizeAccessRole(role) === "viewer"
      ? "只读旁听，不能修改房间设置"
      : "可按主人授权协助做事，敏感操作会先问你"
    : explainRoleCapabilities(role);
  if (!isEncrypted) return capability;
  return hasEncryptionAddress
    ? `${capability}；本机加密身份已就绪`
    : `${capability}；尚未绑定加密身份`;
}

export function recommendLeastPrivilegeRole({
  needsChat,
  needsAssistant,
  needsAdmin,
}: {
  needsChat: boolean;
  needsAssistant: boolean;
  needsAdmin: boolean;
}): { role: AccessRole; label: string; reason: string } {
  if (needsAdmin) {
    return { role: "owner", label: "房主", reason: "需要管理成员或房间规则时才建议授予房主权限" };
  }
  if (needsChat || needsAssistant) {
    return { role: "member", label: "成员", reason: "日常协作与带助手使用「成员」即可，无需交出管理权" };
  }
  return { role: "viewer", label: "观察者", reason: "仅需查看进度时建议用最小权限「观察者」" };
}

export function auditPermissionPosture({
  memberCount,
  ownerCount,
  activeInviteCount,
  unapprovedInviteCount,
  pendingRedemptionCount,
  hasRuleConflicts,
}: {
  memberCount: number;
  ownerCount: number;
  activeInviteCount: number;
  unapprovedInviteCount: number;
  pendingRedemptionCount: number;
  hasRuleConflicts: boolean;
}): { level: "calm" | "notice" | "attention"; label: string; advice: string } {
  const safeOwners = Math.max(0, Math.floor(finiteOrDefault(ownerCount, 0)));
  const safeMembers = Math.max(0, Math.floor(finiteOrDefault(memberCount, 0)));
  const safeUnapproved = Math.max(0, Math.floor(finiteOrDefault(unapprovedInviteCount, 0)));
  const safePending = Math.max(0, Math.floor(finiteOrDefault(pendingRedemptionCount, 0)));
  const safeActiveInvites = Math.max(0, Math.floor(finiteOrDefault(activeInviteCount, 0)));

  if (safePending > 0 || hasRuleConflicts) {
    return {
      level: "attention",
      label: "需你留意",
      advice: safePending > 0
        ? `有 ${safePending} 条入群申请等你拍板`
        : "存在相互冲突的房间规则，建议先核对再保存",
    };
  }
  if (safeUnapproved > 0 || (safeMembers > 1 && safeOwners === safeMembers)) {
    return {
      level: "notice",
      label: "可再收紧",
      advice: safeUnapproved > 0
        ? `有 ${safeUnapproved} 条免批邀请链接，用完后建议及时撤销`
        : "房间内所有成员都是房主，可考虑只保留必要的管理权限",
    };
  }
  return {
    level: "calm",
    label: "权限清晰",
    advice: safeActiveInvites > 0
      ? `当前有 ${safeActiveInvites} 条有效邀请链接，其余权限均按最小范围配置`
      : "没有多余的免批链接或冲突规则",
  };
}

// ============================================================================
// 4. Invite quota, countdown & redemption plain-language formatting
// ============================================================================

export type InviteHealthKind = "active" | "expiring-soon" | "low-quota" | "exhausted" | "expired" | "revoked";

export interface InviteQuotaInput {
  readonly maxUses?: unknown;
  readonly useCount?: unknown;
  readonly expiresAt?: unknown;
  readonly isExpired?: unknown;
  readonly revokedAt?: unknown;
  readonly nowMs?: number;
}

export function computeRemainingInviteUses(maxUses: unknown, useCount: unknown): {
  max: number;
  used: number;
  remaining: number;
} {
  const maxRaw = finiteOrDefault(maxUses, 1);
  const max = maxRaw >= 1 ? Math.floor(maxRaw) : 1;
  const usedRaw = finiteOrDefault(useCount, 0);
  const used = usedRaw > 0 ? Math.floor(usedRaw) : 0;
  return {
    max,
    used,
    remaining: Math.max(0, max - used),
  };
}

export function formatInviteQuotaPlain(maxUses: unknown, useCount: unknown): string {
  const { max, remaining } = computeRemainingInviteUses(maxUses, useCount);
  if (remaining <= 0) return `已用完（共 ${max} 次）`;
  if (remaining === max) return `可用 ${max} 次`;
  return `还能用 ${remaining} 次（共 ${max} 次）`;
}

export function formatInviteCountdownPlain(expiresAt: unknown, nowMs?: number): string {
  if (typeof expiresAt !== "string") return "长期有效";
  const trimmed = expiresAt.trim();
  if (!trimmed) return "长期有效";
  const target = Date.parse(trimmed);
  if (!Number.isFinite(target)) return "长期有效";
  const now = typeof nowMs === "number" && Number.isFinite(nowMs) ? nowMs : Date.now();
  const diffMs = target - now;
  if (diffMs <= 0) return "已过期";
  if (diffMs < 60_000) return "不到 1 分钟后失效";
  const minutes = Math.ceil(diffMs / 60_000);
  if (minutes < 60) return `还有 ${minutes} 分钟失效`;
  const hours = Math.ceil(diffMs / 3_600_000);
  if (hours < 48) return `还有 ${hours} 小时失效`;
  const days = Math.ceil(diffMs / 86_400_000);
  if (days <= 3650) return `还有 ${days} 天失效`;
  return "长期有效";
}

export function classifyInviteHealth(input: InviteQuotaInput): {
  kind: InviteHealthKind;
  label: string;
  detail: string;
  tone: "ok" | "warn" | "neutral";
  canRevoke: boolean;
} {
  const isRevoked = typeof input.revokedAt === "string" && input.revokedAt.trim().length > 0;
  const { max, remaining } = computeRemainingInviteUses(input.maxUses, input.useCount);
  const now = typeof input.nowMs === "number" && Number.isFinite(input.nowMs) ? input.nowMs : Date.now();
  const target = typeof input.expiresAt === "string" ? Date.parse(input.expiresAt.trim()) : Number.NaN;
  const timeExpired = Number.isFinite(target) && target <= now;
  const isExpired = input.isExpired === true || timeExpired;

  if (isRevoked) {
    return { kind: "revoked", label: "已撤销", detail: "这条链接已失效，不能再加入", tone: "neutral", canRevoke: false };
  }
  if (remaining <= 0) {
    return { kind: "exhausted", label: "已用完", detail: `全部 ${max} 个名额已用完`, tone: "neutral", canRevoke: false };
  }
  if (isExpired) {
    return { kind: "expired", label: "已过期", detail: "链接已超过有效期", tone: "warn", canRevoke: false };
  }
  const countdown = formatInviteCountdownPlain(input.expiresAt, now);
  if (Number.isFinite(target) && target - now <= 6 * 3_600_000) {
    return {
      kind: "expiring-soon",
      label: "即将过期",
      detail: `${formatInviteQuotaPlain(max, input.useCount)} · ${countdown}`,
      tone: "warn",
      canRevoke: true,
    };
  }
  if (remaining === 1) {
    return {
      kind: "low-quota",
      label: "最后 1 次",
      detail: `${formatInviteQuotaPlain(max, input.useCount)} · ${countdown}`,
      tone: "ok",
      canRevoke: true,
    };
  }
  return {
    kind: "active",
    label: "可用",
    detail: `${formatInviteQuotaPlain(max, input.useCount)} · ${countdown}`,
    tone: "ok",
    canRevoke: true,
  };
}

export function describeRedemptionRequest({
  kind,
  name,
  username,
}: {
  kind: unknown;
  name?: unknown;
  username?: unknown;
}): { roleBadge: string; applicantName: string; plainSummary: string } {
  const isAgent = kind === "agent";
  const roleBadge = isAgent ? "云端助手" : "真人";
  const safeName = sanitizePaletteLabel(name, isAgent ? "云端助手" : "协作者", 32);
  const cleanUser = typeof username === "string" ? username.trim().replace(/^@+/u, "") : "";
  const handle = !isAgent && cleanUser && !ETH_ADDRESS_RE.test(cleanUser) ? `（@${cleanUser.slice(0, 24)}）` : "";
  const plainSummary = isAgent
    ? `${safeName} 申请加入房间作为助手，批准前它看不到消息。`
    : `${safeName}${handle} 申请加入房间，批准后可按所选角色参与。`;
  return { roleBadge, applicantName: safeName, plainSummary };
}

// ============================================================================
// 5. Cursor Assistant Action Card risk tiering & duplicate-submit lock
// ============================================================================

export type ActionRiskLevel = "low" | "medium" | "high";

export interface ActionRiskAssessment {
  readonly level: ActionRiskLevel;
  readonly badgeLabel: string;
  readonly confirmationHint: string;
  readonly requiresDoubleCheck: boolean;
}

const HIGH_RISK_KEYWORDS = ["删除", "清空", "覆盖", "重设", "移除", "转账", "付款", "密码", "吊销", "发布到线上", "上线"];
const MEDIUM_RISK_KEYWORDS = ["修改", "发送", "邀请", "邮件", "批准", "外部", "写入", "更新", "权限"];

function containsAnyKeyword(text: string, keywords: readonly string[]): boolean {
  return keywords.some((kw) => text.includes(kw));
}

export function classifyActionCardRisk(card: Pick<ActionCardData, "title" | "summary" | "status" | "steps">): ActionRiskAssessment {
  const text = [
    card.title ?? "",
    card.summary ?? "",
    ...(Array.isArray(card.steps) ? card.steps.map((s) => `${s.label ?? ""} ${s.detail ?? ""}`) : []),
  ].join(" ");

  const hasAttention = card.status === "attention"
    || (Array.isArray(card.steps) && card.steps.some((s) => s.status === "attention"));

  if (containsAnyKeyword(text, HIGH_RISK_KEYWORDS)) {
    return {
      level: "high",
      badgeLabel: "需谨慎确认",
      confirmationHint: "包含可能难以撤回的操作，建议展开看清每一步后再继续。",
      requiresDoubleCheck: true,
    };
  }
  if (hasAttention || containsAnyKeyword(text, MEDIUM_RISK_KEYWORDS)) {
    return {
      level: "medium",
      badgeLabel: "改动提醒",
      confirmationHint: "会对房间内容或外部状态产生变化，请留意标黄步骤。",
      requiresDoubleCheck: false,
    };
  }
  return {
    level: "low",
    badgeLabel: "常规步骤",
    confirmationHint: "仅包含常规读取或整理动作。",
    requiresDoubleCheck: false,
  };
}

export function summarizeActionCardProgress(steps: readonly { status: ActionStepStatus }[] | null | undefined): {
  total: number;
  done: number;
  running: number;
  attention: number;
  pending: number;
  percent: number;
  plainLabel: string;
} {
  const list = Array.isArray(steps) ? steps : [];
  let done = 0;
  let running = 0;
  let attention = 0;
  let pending = 0;
  for (const step of list) {
    if (step.status === "done") done += 1;
    else if (step.status === "running") running += 1;
    else if (step.status === "attention") attention += 1;
    else pending += 1;
  }
  const total = list.length;
  const percent = total === 0 ? 0 : Math.min(100, Math.round((done / total) * 100));
  const plainLabel = total === 0
    ? "暂无步骤"
    : attention > 0
      ? `已完成 ${done}/${total}，${attention} 步需确认`
      : done === total
        ? `全部 ${total} 步已完成`
        : `已完成 ${done}/${total} 步`;
  return { total, done, running, attention, pending, percent, plainLabel };
}

/** Pure single-flight duplicate-submit lock with deterministic TTL expiry. */
export interface SubmitLockState {
  readonly activeUntilMs: Readonly<Record<string, number>>;
}

export const DEFAULT_SUBMIT_LOCK_TTL_MS = 10_000;

export function createSubmitLockState(): SubmitLockState {
  return { activeUntilMs: Object.create(null) as Record<string, number> };
}

export function pruneExpiredSubmitLocks(state: SubmitLockState, nowMs: number): SubmitLockState {
  const now = finiteOrDefault(nowMs, 0);
  const next = Object.create(null) as Record<string, number>;
  for (const key of Object.keys(state.activeUntilMs)) {
    const until = state.activeUntilMs[key];
    if (typeof until === "number" && Number.isFinite(until) && until > now) {
      next[key] = until;
    }
  }
  return { activeUntilMs: next };
}

export function isSubmitLockActive(state: SubmitLockState, key: string, nowMs: number): boolean {
  const cleanKey = typeof key === "string" ? key.trim() : "";
  if (!cleanKey || !Object.hasOwn(state.activeUntilMs, cleanKey)) return false;
  const until = state.activeUntilMs[cleanKey];
  if (typeof until !== "number" || !Number.isFinite(until)) return false;
  return until > finiteOrDefault(nowMs, 0);
}

export function acquireSubmitLock(
  state: SubmitLockState,
  key: string,
  nowMs: number,
  ttlMs = DEFAULT_SUBMIT_LOCK_TTL_MS,
): { acquired: boolean; state: SubmitLockState } {
  const cleanKey = typeof key === "string" ? key.trim() : "";
  const now = finiteOrDefault(nowMs, 0);
  const pruned = pruneExpiredSubmitLocks(state, now);
  if (!cleanKey) return { acquired: false, state: pruned };
  if (isSubmitLockActive(pruned, cleanKey, now)) {
    return { acquired: false, state: pruned };
  }
  const safeTtl = finiteOrDefault(ttlMs, DEFAULT_SUBMIT_LOCK_TTL_MS);
  const duration = safeTtl > 0 ? safeTtl : DEFAULT_SUBMIT_LOCK_TTL_MS;
  const next = Object.create(null) as Record<string, number>;
  for (const existingKey of Object.keys(pruned.activeUntilMs)) {
    next[existingKey] = pruned.activeUntilMs[existingKey];
  }
  next[cleanKey] = now + duration;
  return {
    acquired: true,
    state: {
      activeUntilMs: next,
    },
  };
}

export function releaseSubmitLock(state: SubmitLockState, key: string): SubmitLockState {
  const cleanKey = typeof key === "string" ? key.trim() : "";
  if (!cleanKey || !Object.hasOwn(state.activeUntilMs, cleanKey)) return state;
  const next = Object.create(null) as Record<string, number>;
  for (const existingKey of Object.keys(state.activeUntilMs)) {
    if (existingKey !== cleanKey) next[existingKey] = state.activeUntilMs[existingKey];
  }
  return { activeUntilMs: next };
}

// ============================================================================
// 6. Calm rail badge aria, unlock reassurance & explicit conflict summary
// ============================================================================

export function clampUnreadCount(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return 0;
  return Math.floor(value);
}

export function formatUnreadBadgeText(value: unknown): string | null {
  const safe = clampUnreadCount(value);
  if (safe === 0) return null;
  return safe > 99 ? "99+" : String(safe);
}

export function describeRailBadgeAria(statusLabel: string, pinned: boolean, unread: unknown): string {
  const parts = [statusLabel];
  if (pinned) parts.push("已置顶");
  const safeUnread = clampUnreadCount(unread);
  if (safeUnread > 0) parts.push(safeUnread > 99 ? "超过 99 条未读" : `${safeUnread} 条未读`);
  return parts.join("，");
}

export function describeUnlockSecurityState(creating: boolean, hasDraft: boolean): string {
  if (creating) return "设置的新口令只保存在这台设备，用于保护房间聊天记录";
  return hasDraft
    ? "输入口令后将只在这台设备解开，你写下的草稿也会安全保留"
    : "输入口令后只在这台设备解开，平台看不到任何聊天内容";
}

export function summarizeConflictMarkers(markers: readonly string[] | null | undefined): string | null {
  if (!Array.isArray(markers)) return null;
  const cleaned = [...new Set(
    markers
      .map((item) => sanitizePaletteLabel(item, "", 60))
      .filter(Boolean),
  )].slice(0, 3);
  if (cleaned.length === 0) return null;
  return cleaned.length === 1
    ? `有 1 处待对齐的分歧：${cleaned[0]}`
    : `有 ${cleaned.length} 处待对齐的分歧`;
}
