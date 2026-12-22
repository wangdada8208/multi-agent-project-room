/**
 * Pure domain helpers for room permissions, members, invites, house rules,
 * owner approvals, tasks, and knowledge panels (Direction C warm-white polish).
 *
 * Zero DOM dependencies, zero side effects, full runtime boundary guards.
 */

import {
  isPrototypeKey,
  safeFiniteNonNegativeInt,
  safeOwnGet,
  safeParseTimestampMs,
} from "../../domain/onboardingOverlaysAndHooksGuards";

export type InviteStatusKind = "active" | "exhausted" | "expired" | "revoked";
export type InviteTone = "ok" | "warn" | "danger" | "neutral";

export interface InviteLike {
  token?: unknown;
  max_uses?: unknown;
  use_count?: unknown;
  expires_at?: unknown;
  is_expired?: unknown;
  revoked_at?: unknown;
  requires_approval?: unknown;
  role?: unknown;
}

export interface InviteSummary {
  kind: InviteStatusKind;
  tone: InviteTone;
  badgeLabel: string;
  detailText: string;
  remainingUses: number;
  maxUses: number;
  usedCount: number;
  expiryText: string;
  canRevoke: boolean;
  roleLabel: string;
  needsApprovalLabel: string | null;
  tokenMask: string;
}

export interface InviteCounts {
  total: number;
  active: number;
  exhausted: number;
  expired: number;
  revoked: number;
  headline: string;
}

export type MemberRoleKind = "owner" | "member" | "viewer";
export type MemberCategory = "owner" | "human" | "assistant";

export interface RoomMemberLike {
  user_id?: unknown;
  username?: unknown;
  display_name?: unknown;
  role?: unknown;
  user_type?: unknown;
  xmtp_address?: unknown;
}

export interface MemberPresentation {
  userId: string;
  displayName: string;
  handle: string | null;
  avatarChar: string;
  category: MemberCategory;
  role: MemberRoleKind;
  roleLabel: string;
  isAssistant: boolean;
  hasEncryptionAddress: boolean;
  encryptionStatus: "ready" | "pending" | "none";
  encryptionLabel: string | null;
  technicalAddressPreview: string | null;
}

export interface MemberCounts {
  total: number;
  owners: number;
  humans: number;
  assistants: number;
  readyEncrypted: number;
  pendingEncrypted: number;
  headline: string;
}

export type HouseRuleDecisionKind = "ask" | "cannot";

export interface HouseRuleRowLike {
  scope?: unknown;
  decision?: unknown;
}

export interface HouseRuleValidationResult {
  validRows: Array<{ scope: string; decision: HouseRuleDecisionKind }>;
  duplicateScopes: string[];
  forbiddenScopes: string[];
  invalidScopes: string[];
  noteLines: string[];
  warningText: string | null;
}

export interface OwnerConsentLike {
  status?: unknown;
  expires_at?: unknown;
  scope?: unknown;
  rule_hit?: unknown;
}

export interface OwnerConsentCounts {
  total: number;
  pending: number;
  approved: number;
  awaitingReceipt: number;
  uncertain: number;
  expired: number;
  completed: number;
  denied: number;
  headline: string;
}

export interface TaskLike {
  status?: unknown;
}

export interface RoomTaskCounts {
  total: number;
  awaitingReview: number;
  inProgress: number;
  completed: number;
  headline: string;
  emptyTitle: string;
  emptyBody: string;
}

export interface RoomKnowledgeSummary {
  count: number;
  headline: string;
  emptyTitle: string;
  emptyBody: string;
}

export const ENCRYPTION_TRUST_COPY = {
  badge: "已加密",
  title: "端到端加密保护中",
  body: "房间内容全程端到端加密，换新成员不会泄露旧聊天记录。",
} as const;

export const OWNER_APPROVAL_EMPTY_COPY = {
  helperDown: "本机助手还没运行，暂时收不到新的审批请求。",
  noSeats: "这台电脑上还没有运行中的助手，暂无待拍板事项。",
  noConsents: "当前没有需要你拍板的事项。",
  noPendingHeadline: "暂无待拍板事项",
} as const;

export const PLAIN_ROLE_LABELS: Record<MemberRoleKind, string> = {
  owner: "房主",
  member: "成员",
  viewer: "观察者",
};

const SCOPE_LABELS = new Map<string, string>([
  ["gmail.send", "发邮件"],
  ["calendar.free_busy", "查空闲时段"],
  ["email.receipt", "发邮件回执"],
  ["task.run", "运行任务"],
  ["external.link", "打开外部链接"],
  ["auto.continue", "自动续跑"],
  ["file.share", "分享文件"],
  ["data.read_own", "读取个人数据"],
]);

const FORBIDDEN_PREFIXES = [
  "payment.",
  "banking.",
  "credentials.",
  "password.",
  "card.",
  "wallet.",
] as const;

const FORBIDDEN_EXACT = new Set<string>(["data.export_all"]);
const SCOPE_PATTERN = /^[a-z][a-z0-9_.-]{1,63}$/u;
const ETH_ADDRESS_PATTERN = /^0x[0-9a-fA-F]{40}$/u;
const UUID_PATTERN = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/iu;
const ENGINEER_JARGON_PATTERN =
  /\b(?:0x[0-9a-f]{40}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|RBAC|xmtp|token|scope|jsonrpc|http\s*\d{3})\b/iu;

const CONTROL_CHARS_RE = /[\u0000-\u001f\u007f]+/gu;
const MAX_DISPLAY_LENGTH = 64;
const MAX_NOTE_LINES = 50;
const MAX_NOTE_LINE_LENGTH = 200;

function nonNegativeInt(value: unknown, fallback: number): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  if (value < 0) return 0;
  return safeFiniteNonNegativeInt(value, fallback);
}

function positiveInt(value: unknown, fallback: number): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  const floored = Math.floor(value);
  return floored < 1 ? fallback : floored;
}

function safeTimestamp(value: unknown): number | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const ts = safeParseTimestampMs(trimmed) ?? NaN;
  return Number.isFinite(ts) ? ts : null;
}

function resolvedNow(nowMs?: number): number {
  if (typeof nowMs === "number" && Number.isFinite(nowMs)) return nowMs;
  return Date.now();
}

export function safeDisplayText(value: unknown, maxLen = MAX_DISPLAY_LENGTH): string {
  if (typeof value !== "string") return "";
  const limit = Number.isFinite(maxLen) && maxLen > 0 ? Math.floor(maxLen) : MAX_DISPLAY_LENGTH;
  const cleaned = value.replace(CONTROL_CHARS_RE, " ").replace(/\s+/gu, " ").trim();
  if (!cleaned) return "";
  const chars = Array.from(cleaned);
  if (chars.length <= limit) return cleaned;
  if (limit <= 1) return "…";
  return `${chars.slice(0, limit - 1).join("")}…`;
}

export function isValidEncryptionAddress(value: unknown): boolean {
  return typeof value === "string" && ETH_ADDRESS_PATTERN.test(value.trim());
}

export function formatTechnicalAddressPreview(value: unknown): string | null {
  if (typeof value !== "string" || !isValidEncryptionAddress(value)) return null;
  const trimmed = value.trim();
  return `${trimmed.slice(0, 6)}…${trimmed.slice(-4)}`;
}

export function containsEngineerJargon(value: unknown): boolean {
  if (typeof value !== "string") return false;
  return ENGINEER_JARGON_PATTERN.test(value);
}

export function maskInviteToken(token: unknown): string {
  if (typeof token !== "string") return "尾号未知";
  const cleaned = token.replace(CONTROL_CHARS_RE, "").trim();
  if (!cleaned) return "尾号未知";
  const chars = Array.from(cleaned);
  if (chars.length <= 4) return `尾号 ${chars.join("")}`;
  return `尾号 ${chars.slice(-4).join("")}`;
}

export function formatRelativeExpiry(expiresAt: unknown, nowMs?: number): string {
  const ts = safeTimestamp(expiresAt);
  if (ts === null) return "长期有效";
  const diffMs = ts - resolvedNow(nowMs);
  if (diffMs <= 0) return "已过期";
  if (diffMs < 60_000) return "即将失效";
  const minutes = Math.ceil(diffMs / 60_000);
  if (minutes < 60) return `${minutes} 分钟后失效`;
  const hours = Math.ceil(diffMs / 3_600_000);
  if (hours < 48) return `${hours} 小时后失效`;
  const days = Math.ceil(diffMs / 86_400_000);
  if (days <= 3650) return `${days} 天后失效`;
  return "长期有效";
}

export function summarizeInvite(invite: InviteLike | null | undefined, nowMs?: number): InviteSummary {
  const safe = invite && typeof invite === "object" ? invite : {};
  const maxUses = positiveInt(safe.max_uses, 1);
  const usedCount = nonNegativeInt(safe.use_count, 0);
  const remainingUses = Math.max(0, maxUses - usedCount);
  const isRevoked = typeof safe.revoked_at === "string" && safe.revoked_at.trim().length > 0;
  const expiresTs = safeTimestamp(safe.expires_at);
  const now = resolvedNow(nowMs);
  const timeExpired = expiresTs !== null && expiresTs <= now;
  const isExpired = safe.is_expired === true || timeExpired;
  const roleLabel = safe.role === "viewer" ? "观察者" : "成员";
  const needsApprovalLabel = safe.requires_approval === true ? "需批准" : null;
  const tokenMask = maskInviteToken(safe.token);

  if (isRevoked) {
    return {
      kind: "revoked",
      tone: "neutral",
      badgeLabel: "已撤销",
      detailText: "已撤销",
      remainingUses: 0,
      maxUses,
      usedCount,
      expiryText: "已失效",
      canRevoke: false,
      roleLabel,
      needsApprovalLabel,
      tokenMask,
    };
  }

  if (remainingUses <= 0) {
    return {
      kind: "exhausted",
      tone: "neutral",
      badgeLabel: "已用完",
      detailText: "已用完",
      remainingUses: 0,
      maxUses,
      usedCount,
      expiryText: "已达上限",
      canRevoke: false,
      roleLabel,
      needsApprovalLabel,
      tokenMask,
    };
  }

  if (isExpired) {
    return {
      kind: "expired",
      tone: "warn",
      badgeLabel: "已过期",
      detailText: "已过期",
      remainingUses: 0,
      maxUses,
      usedCount,
      expiryText: "已过期",
      canRevoke: false,
      roleLabel,
      needsApprovalLabel,
      tokenMask,
    };
  }

  const expiryText = formatRelativeExpiry(safe.expires_at, now);
  return {
    kind: "active",
    tone: "ok",
    badgeLabel: "可用",
    detailText: `可用 · 剩 ${remainingUses} 次 · ${expiryText}`,
    remainingUses,
    maxUses,
    usedCount,
    expiryText,
    canRevoke: true,
    roleLabel,
    needsApprovalLabel,
    tokenMask,
  };
}

export function countActiveInvites(
  invites: ReadonlyArray<InviteLike> | null | undefined,
  nowMs?: number,
): InviteCounts {
  const list = Array.isArray(invites) ? invites : [];
  let active = 0;
  let exhausted = 0;
  let expired = 0;
  let revoked = 0;
  for (const inv of list) {
    const summary = summarizeInvite(inv, nowMs);
    if (summary.kind === "active") active += 1;
    else if (summary.kind === "exhausted") exhausted += 1;
    else if (summary.kind === "expired") expired += 1;
    else revoked += 1;
  }
  const total = list.length;
  const headline = total === 0
    ? "暂无邀请链接"
    : active > 0
      ? `${active} 个可用 · 共 ${total} 个`
      : `共 ${total} 个（暂无可用）`;
  return { total, active, exhausted, expired, revoked, headline };
}

export function normalizeMemberRole(role: unknown): MemberRoleKind {
  if (role === "owner") return "owner";
  if (role === "viewer") return "viewer";
  return "member";
}

function normalizeMemberName(member: RoomMemberLike): string {
  const candidates = [member.display_name, member.username];
  for (const candidate of candidates) {
    const cleaned = safeDisplayText(candidate, MAX_DISPLAY_LENGTH);
    if (!cleaned) continue;
    if (isValidEncryptionAddress(cleaned) || UUID_PATTERN.test(cleaned)) continue;
    return cleaned;
  }
  if (member.user_type === "agent") return "房间助手";
  return member.role === "owner" ? "房主" : "房间成员";
}

export function memberCategoryOf(member: RoomMemberLike | null | undefined): MemberCategory {
  if (!member || typeof member !== "object") return "human";
  if (member.role === "owner") return "owner";
  if (member.user_type === "agent") return "assistant";
  return "human";
}

const CATEGORY_RANK: Record<MemberCategory, number> = {
  owner: 0,
  human: 1,
  assistant: 2,
};

export function compareRoomMembers(a: RoomMemberLike, b: RoomMemberLike): number {
  const catDiff = CATEGORY_RANK[memberCategoryOf(a)] - CATEGORY_RANK[memberCategoryOf(b)];
  if (catDiff !== 0) return catDiff;

  const readyA = isValidEncryptionAddress(a.xmtp_address) ? 0 : 1;
  const readyB = isValidEncryptionAddress(b.xmtp_address) ? 0 : 1;
  if (readyA !== readyB) return readyA - readyB;

  const nameA = normalizeMemberName(a);
  const nameB = normalizeMemberName(b);
  const nameDiff = nameA.localeCompare(nameB, "zh-CN");
  if (nameDiff !== 0) return nameDiff;

  const idA = typeof a.user_id === "string" ? a.user_id : "";
  const idB = typeof b.user_id === "string" ? b.user_id : "";
  if (idA < idB) return -1;
  if (idA > idB) return 1;
  return 0;
}

export function sortRoomMembers<T extends RoomMemberLike>(members: ReadonlyArray<T> | null | undefined): T[] {
  if (!Array.isArray(members)) return [];
  return [...members].sort(compareRoomMembers);
}

export function presentRoomMember(member: RoomMemberLike, isEncrypted: boolean): MemberPresentation {
  const safe = member && typeof member === "object" ? member : {};
  const role = normalizeMemberRole(safe.role);
  const category = memberCategoryOf(safe);
  const isAssistant = safe.user_type === "agent";
  const displayName = normalizeMemberName(safe);
  const rawUsername = safeDisplayText(safe.username, 40);
  const handle = rawUsername && !isValidEncryptionAddress(rawUsername) && !UUID_PATTERN.test(rawUsername)
    ? `@${rawUsername.replace(/^@+/u, "")}`
    : null;
  const hasEncryptionAddress = isValidEncryptionAddress(safe.xmtp_address);
  const encryptionStatus: MemberPresentation["encryptionStatus"] = !isEncrypted
    ? "none"
    : hasEncryptionAddress
      ? "ready"
      : "pending";
  const encryptionLabel = encryptionStatus === "ready"
    ? "加密已就绪"
    : encryptionStatus === "pending"
      ? "待绑定"
      : null;
  const firstChar = Array.from(displayName)[0] ?? "成";
  return {
    userId: typeof safe.user_id === "string" ? safe.user_id : "",
    displayName,
    handle,
    avatarChar: firstChar.toUpperCase(),
    category,
    role,
    roleLabel: isAssistant && role !== "owner" ? "助手" : PLAIN_ROLE_LABELS[role],
    isAssistant,
    hasEncryptionAddress,
    encryptionStatus,
    encryptionLabel,
    technicalAddressPreview: formatTechnicalAddressPreview(safe.xmtp_address),
  };
}

export function summarizeMemberCounts(
  members: ReadonlyArray<RoomMemberLike> | null | undefined,
  isEncrypted: boolean,
): MemberCounts {
  const list = Array.isArray(members) ? members : [];
  let owners = 0;
  let humans = 0;
  let assistants = 0;
  let readyEncrypted = 0;
  let pendingEncrypted = 0;
  for (const m of list) {
    const cat = memberCategoryOf(m);
    if (cat === "owner") owners += 1;
    else if (cat === "assistant") assistants += 1;
    else humans += 1;
    if (isEncrypted) {
      if (isValidEncryptionAddress(m.xmtp_address)) readyEncrypted += 1;
      else pendingEncrypted += 1;
    }
  }
  const total = list.length;
  const parts: string[] = [];
  if (total === 0) {
    return {
      total: 0,
      owners: 0,
      humans: 0,
      assistants: 0,
      readyEncrypted: 0,
      pendingEncrypted: 0,
      headline: "暂无成员",
    };
  }
  parts.push(`共 ${total} 位`);
  if (owners > 0) parts.push(`${owners} 位房主`);
  if (humans > 0) parts.push(`${humans} 位成员`);
  if (assistants > 0) parts.push(`${assistants} 位助手`);
  return {
    total,
    owners,
    humans,
    assistants,
    readyEncrypted,
    pendingEncrypted,
    headline: parts.join(" · "),
  };
}

export function isForbiddenRuleScope(scope: unknown): boolean {
  if (typeof scope !== "string") return false;
  const norm = scope.trim().toLowerCase();
  if (!norm) return false;
  if (FORBIDDEN_EXACT.has(norm)) return true;
  return FORBIDDEN_PREFIXES.some((prefix) => norm.startsWith(prefix));
}

export function plainScopeLabel(scope: unknown): string {
  if (typeof scope !== "string") return "未命名操作";
  const norm = scope.trim().toLowerCase();
  if (!norm) return "未命名操作";
  const mapped = SCOPE_LABELS.get(norm);
  if (mapped) return mapped;
  return safeDisplayText(norm.replace(/[._-]+/gu, " "), 32) || "未命名操作";
}

export function plainScopeDecisionLabel(decision: unknown): string {
  return decision === "cannot" ? "禁止执行" : "需我确认";
}

export function validateHouseRuleDraft(
  rows: ReadonlyArray<HouseRuleRowLike> | null | undefined,
  notes: unknown,
): HouseRuleValidationResult {
  const safeRows = Array.isArray(rows) ? rows : [];
  const seen = new Set<string>();
  const validRows: Array<{ scope: string; decision: HouseRuleDecisionKind }> = [];
  const duplicateScopes: string[] = [];
  const forbiddenScopes: string[] = [];
  const invalidScopes: string[] = [];

  for (const row of safeRows) {
    if (!row || typeof row !== "object") continue;
    const raw = typeof row.scope === "string" ? row.scope.trim().toLowerCase() : "";
    if (!raw || isPrototypeKey(raw)) continue;
    if (isForbiddenRuleScope(raw)) {
      if (!forbiddenScopes.includes(raw)) forbiddenScopes.push(raw);
      continue;
    }
    if (!SCOPE_PATTERN.test(raw)) {
      if (!invalidScopes.includes(raw)) invalidScopes.push(safeDisplayText(raw, 32));
      continue;
    }
    if (seen.has(raw)) {
      if (!duplicateScopes.includes(raw)) duplicateScopes.push(raw);
      continue;
    }
    seen.add(raw);
    validRows.push({
      scope: raw,
      decision: row.decision === "cannot" ? "cannot" : "ask",
    });
  }

  const rawNotes = typeof notes === "string" ? notes : "";
  const noteLines = rawNotes
    .split(/\r?\n/u)
    .map((line) => safeDisplayText(line, MAX_NOTE_LINE_LENGTH))
    .filter(Boolean)
    .slice(0, MAX_NOTE_LINES);

  const warnings: string[] = [];
  if (forbiddenScopes.length > 0) {
    warnings.push("支付、银行、密码或全量导出类操作平台不会放行，已忽略。");
  }
  if (duplicateScopes.length > 0) {
    warnings.push(`有 ${duplicateScopes.length} 条重复规则，保存时只保留第一条。`);
  }
  if (invalidScopes.length > 0) {
    warnings.push(`有 ${invalidScopes.length} 条范围格式无法识别，保存前请检查。`);
  }

  return {
    validRows,
    duplicateScopes,
    forbiddenScopes,
    invalidScopes,
    noteLines,
    warningText: warnings.length > 0 ? warnings.join(" ") : null,
  };
}

export function summarizeHouseRules(
  rows: ReadonlyArray<HouseRuleRowLike> | null | undefined,
  notes: unknown,
): string[] {
  const { validRows, noteLines } = validateHouseRuleDraft(rows, notes);
  const items: string[] = [];
  for (const row of validRows) {
    const label = plainScopeLabel(row.scope);
    if (row.decision === "cannot") items.push(`建议禁止：${label}`);
    else items.push(`${label}前必须我确认`);
  }
  if (noteLines.length > 0) {
    items.push(`附加说明 ${noteLines.length} 条`);
  }
  return items;
}

export function plainConsentScopeLabel(scope: unknown): string {
  return plainScopeLabel(scope);
}

export function plainRuleHitLabel(ruleHit: unknown): string | null {
  if (typeof ruleHit !== "string") return null;
  const trimmed = ruleHit.trim();
  if (!trimmed) return null;
  const match = /^house:([a-z0-9_.-]+)=(ask|cannot)$/iu.exec(trimmed);
  if (match) {
    const label = plainScopeLabel(match[1]);
    const decision = match[2].toLowerCase() === "cannot" ? "建议禁止" : "需我确认";
    return `房规：${label}（${decision}）`;
  }
  return "命中本机规则";
}

export function summarizeOwnerConsents(
  consents: ReadonlyArray<OwnerConsentLike> | null | undefined,
  nowMs?: number,
): OwnerConsentCounts {
  const list = Array.isArray(consents) ? consents : [];
  const now = resolvedNow(nowMs);
  let pending = 0;
  let approved = 0;
  let awaitingReceipt = 0;
  let uncertain = 0;
  let expired = 0;
  let completed = 0;
  let denied = 0;

  for (const consent of list) {
    if (!consent || typeof consent !== "object") continue;
    const status = typeof consent.status === "string" ? consent.status : "";
    const expTs = safeTimestamp(consent.expires_at);
    const isExp = status === "pending" && expTs !== null && expTs <= now;
    if (isExp || status === "expired") expired += 1;
    else if (status === "pending") pending += 1;
    else if (status === "approved") approved += 1;
    else if (status === "awaiting_receipt") awaitingReceipt += 1;
    else if (status === "uncertain") uncertain += 1;
    else if (status === "completed") completed += 1;
    else if (status === "denied") denied += 1;
  }

  const actionable = pending + uncertain + awaitingReceipt;
  const headline = actionable > 0
    ? `${actionable} 项待你处理`
    : list.length === 0
      ? OWNER_APPROVAL_EMPTY_COPY.noPendingHeadline
      : "暂无待拍板事项";

  return {
    total: list.length,
    pending,
    approved,
    awaitingReceipt,
    uncertain,
    expired,
    completed,
    denied,
    headline,
  };
}

export function summarizeRoomTasks(tasks: ReadonlyArray<TaskLike> | null | undefined): RoomTaskCounts {
  const list = Array.isArray(tasks) ? tasks : [];
  let awaitingReview = 0;
  let inProgress = 0;
  let completed = 0;
  for (const task of list) {
    const status = task && typeof task === "object" && typeof task.status === "string" ? task.status : "";
    if (status === "input_required") awaitingReview += 1;
    else if (status === "completed" || status === "failed" || status === "canceled") completed += 1;
    else inProgress += 1;
  }
  const total = list.length;
  const parts: string[] = [];
  if (awaitingReview > 0) parts.push(`${awaitingReview} 项等你验收`);
  if (inProgress > 0) parts.push(`${inProgress} 项进行中`);
  if (completed > 0) parts.push(`${completed} 项已结束`);
  return {
    total,
    awaitingReview,
    inProgress,
    completed,
    headline: total === 0 ? "还没有任务" : parts.join(" · "),
    emptyTitle: "还没有任务",
    emptyBody: "在对话中请助手做一件事，就能在这里跟进。",
  };
}

export function summarizeRoomKnowledge(
  count: number,
  encrypted: boolean,
  hasMore: boolean,
): RoomKnowledgeSummary {
  const safeCount = nonNegativeInt(count, 0);
  if (encrypted) {
    return {
      count: 0,
      headline: "内容受端到端加密保护",
      emptyTitle: "加密房间的资料",
      emptyBody: "要共享背景或规范，可以写在加密对话里。",
    };
  }
  return {
    count: safeCount,
    headline: safeCount === 0
      ? "还没有资料"
      : hasMore
        ? `已加载 ${safeCount} 份资料 · 还有更多`
        : `共 ${safeCount} 份资料`,
    emptyTitle: "还没有资料",
    emptyBody: "把常用背景、要求或规范写在这里，需要时可以引用给房间里的助手。",
  };
}
