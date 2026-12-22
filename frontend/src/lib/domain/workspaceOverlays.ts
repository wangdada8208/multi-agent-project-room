/**
 * Pure domain helpers for Approvals, Agents Fleet, PeekDrawer, ErrorBoundary,
 * Toast, Drawer, NavDrawer, EmptyState, and DockCard.
 * Zero React or DOM dependencies.
 */

import {
  INITIAL_OVERLAY_STACK,
  safeOwnGet,
  safeParseTimestampMs,
  transitionOverlayStack,
  type OverlayStackEvent,
  type OverlayStackState,
} from "../../domain/onboardingOverlaysAndHooksGuards";

export type OverlayTone = "neutral" | "jade" | "attention" | "danger";

export type ApprovalUrgency = "none" | "calm" | "soon" | "expired";

export type ApprovalTriageBand = "empty" | "calm" | "urgent" | "expired";

export type ApprovalActionKind = "approve" | "reject";

export type FleetBucketState = "blocked" | "needs_review" | "working" | "paused" | "idle";

export type FleetVisibleBucket = "blocked" | "needs_review" | "working" | "idle";

export type ToastToneKind = "info" | "ok" | "danger";

export type EmptySceneKind = "room" | "assistants" | "search";

export interface ApprovalTriageEntry {
  id: string;
  roomId: string;
  kind: "human" | "agent";
  expiresAt?: string | null;
}

export interface ApprovalTriageSummary {
  total: number;
  humanCount: number;
  agentCount: number;
  urgentCount: number;
  expiredCount: number;
  roomCount: number;
  band: ApprovalTriageBand;
}

export interface ApprovalExpiryInfo {
  urgency: Exclude<ApprovalUrgency, "none">;
  label: string;
  tone: OverlayTone;
}

export interface ApprovalShortcutHint {
  keys: readonly string[];
  label: string;
}

export interface ApprovalUndoSummary {
  title: string;
  subtitle: string;
  countdownSeconds: number;
}

export interface FleetStatusPresentation {
  rawState: FleetBucketState;
  bucket: FleetVisibleBucket;
  label: string;
  detail: string;
  actionLabel: string;
  tone: OverlayTone;
  priority: number;
}

export interface FleetRosterEntry {
  id: string;
  name: string;
  roomId: string;
  state: FleetBucketState;
  source: "local" | "cloud";
}

export interface FleetRosterSummary {
  total: number;
  localCount: number;
  cloudCount: number;
  roomCount: number;
  buckets: Record<FleetVisibleBucket, number>;
  pausedCount: number;
  attentionCount: number;
  headline: string;
}

export interface SafeErrorReport {
  code: string;
  time: string;
  path: string;
  type: string;
}

export interface PeekItemInput {
  id: string;
  who: string;
  what: string;
  when?: string | null;
  summary?: string | null;
  locked?: boolean;
  riskLabel?: string | null;
}

export interface PeekPresentation {
  mode: "locked" | "ready";
  lockedMessage: string;
  who: string;
  what: string;
  when: string;
  summary: string | null;
  riskLabel: string | null;
  hint: string;
}

export interface EmptyStateCopy {
  scene: EmptySceneKind;
  title: string;
  description: string;
}

export interface ToastSemantics {
  tone: ToastToneKind;
  semantic: OverlayTone;
  role: "status" | "alert";
  durationMs: number;
  ariaLabel: string;
}

export const PEER_LOCKED_PEEK_TEXT = "先解锁这把房间锁";
export const PEEK_DEFAULT_WHEN = "刚刚";
export const PEEK_DEFAULT_HINT = "按 Esc 关闭，回到原来那一行。刚点过的决定 5 秒内可以撤销。";
export const APPROVAL_UNDO_SECONDS = 5;
export const DEFAULT_MAX_OVERLAY_TEXT = 120;
export const DEFAULT_OVERLAY_TITLE_MAX = 48;

const HOUR_MS = 3_600_000;
const DAY_MS = 86_400_000;
const MAX_EXPIRY_DAYS = 7;

const SAFE_ERROR_TYPE_RE = /^[A-Za-z][A-Za-z0-9]{0,31}$/u;
const CONTROL_CHARS_RE = /[\u0000-\u001f\u007f-\u009f]/gu;
const JARGON_RE = /\b(?:xmtp|mcp|webhook|hub\s*api|api\s*key|token|scope|scopes|endpoint|payload|grpc|rpc|sqlite|postgres(?:ql)?|jwt|oauth|stdout|stderr|vault)\b|0x[0-9a-fA-F]{4,}|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}/iu;

const FLEET_PRIORITY: Record<FleetBucketState, number> = {
  blocked: 0,
  needs_review: 1,
  working: 2,
  paused: 3,
  idle: 4,
};

const FLEET_META: Record<FleetBucketState, Omit<FleetStatusPresentation, "rawState" | "priority">> = {
  blocked: {
    bucket: "blocked",
    label: "卡住了等你",
    detail: "先去看它需要你决定什么",
    actionLabel: "去处理",
    tone: "attention",
  },
  needs_review: {
    bucket: "needs_review",
    label: "做完了等你验收",
    detail: "做完了，等你验收",
    actionLabel: "去验收",
    tone: "attention",
  },
  working: {
    bucket: "working",
    label: "正在干活",
    detail: "可以进去看进度",
    actionLabel: "看进度",
    tone: "jade",
  },
  paused: {
    bucket: "idle",
    label: "已暂停",
    detail: "已暂停，恢复后才会继续",
    actionLabel: "进房间",
    tone: "neutral",
  },
  idle: {
    bucket: "idle",
    label: "空闲",
    detail: "可以派新活",
    actionLabel: "进房间",
    tone: "neutral",
  },
};

const DEFAULT_EMPTY_COPY: Record<EmptySceneKind, { title: string; description: string }> = {
  room: {
    title: "还没有房间",
    description: "建一个房间，就可以拉同事或助手进来一起讨论。",
  },
  assistants: {
    title: "还没有接入助手",
    description: "按指引连接一位助手，就能在房间里直接 @ 它干活。",
  },
  search: {
    title: "没有找到匹配内容",
    description: "换个关键词试试，或清空筛选查看全部。",
  },
};

export function hasJargonTerm(text: string): boolean {
  return JARGON_RE.test(text);
}

export function sanitizeOverlayText(
  raw: string | null | undefined,
  fallback = "",
  maxLength = DEFAULT_MAX_OVERLAY_TEXT,
): string {
  if (typeof raw !== "string") return fallback;
  const cleaned = raw.replace(CONTROL_CHARS_RE, " ").replace(/\s+/gu, " ").trim();
  if (!cleaned || hasJargonTerm(cleaned)) return fallback;
  const limit = Math.max(1, Math.floor(maxLength));
  if (cleaned.length <= limit) return cleaned;
  if (limit === 1) return cleaned.slice(0, 1);
  return `${cleaned.slice(0, limit - 1).trimEnd()}…`;
}

export function normalizeDisplayName(raw: string | null | undefined, fallback = "云端助手"): string {
  const cleaned = sanitizeOverlayText(raw, fallback, 48);
  return cleaned === "智能助手" ? "云端助手" : cleaned;
}

export function resolveOverlayTitle(
  title: string | null | undefined,
  fallback = "详情",
): string {
  return sanitizeOverlayText(title, fallback, DEFAULT_OVERLAY_TITLE_MAX);
}

export function classifyApprovalUrgency(
  expiresAt: string | null | undefined,
  nowMs = Date.now(),
): ApprovalUrgency {
  if (!expiresAt || !Number.isFinite(nowMs)) return "none";
  const parsed = safeParseTimestampMs(expiresAt) ?? NaN;
  if (!Number.isFinite(parsed)) return "none";
  const remaining = parsed - nowMs;
  if (remaining <= 0) return "expired";
  const hours = Math.ceil(remaining / HOUR_MS);
  if (hours < 24) return "soon";
  const days = Math.ceil(remaining / DAY_MS);
  if (days > MAX_EXPIRY_DAYS) return "none";
  return "calm";
}

export function formatApprovalExpiryInfo(
  expiresAt: string | null | undefined,
  nowMs = Date.now(),
): ApprovalExpiryInfo | null {
  const urgency = classifyApprovalUrgency(expiresAt, nowMs);
  if (urgency === "none" || !expiresAt) return null;
  if (urgency === "expired") {
    return { urgency: "expired", label: "邀请已过期", tone: "danger" };
  }
  const remaining = Date.parse(expiresAt) - nowMs;
  if (urgency === "soon") {
    const hours = Math.max(1, Math.ceil(remaining / HOUR_MS));
    return { urgency: "soon", label: `${hours} 小时内到期`, tone: "attention" };
  }
  const days = Math.max(1, Math.ceil(remaining / DAY_MS));
  return { urgency: "calm", label: `${days} 天后到期`, tone: "neutral" };
}

export function summarizeApprovalTriage(
  items: readonly ApprovalTriageEntry[],
  nowMs = Date.now(),
): ApprovalTriageSummary {
  const seen = new Set<string>();
  const rooms = new Set<string>();
  let total = 0;
  let humanCount = 0;
  let agentCount = 0;
  let urgentCount = 0;
  let expiredCount = 0;

  for (const item of items) {
    const key = `${item.roomId}\u0000${item.id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    total += 1;
    rooms.add(item.roomId);
    if (item.kind === "agent") agentCount += 1;
    else humanCount += 1;
    const urgency = classifyApprovalUrgency(item.expiresAt, nowMs);
    if (urgency === "soon") urgentCount += 1;
    else if (urgency === "expired") expiredCount += 1;
  }

  let band: ApprovalTriageBand = "empty";
  if (total > 0) {
    if (expiredCount > 0) band = "expired";
    else if (urgentCount > 0) band = "urgent";
    else band = "calm";
  }

  return {
    total,
    humanCount,
    agentCount,
    urgentCount,
    expiredCount,
    roomCount: rooms.size,
    band,
  };
}

export function formatApprovalTriageHeadline(summary: ApprovalTriageSummary): string {
  if (summary.total === 0) return "全部清零，暂无待处理申请";
  if (summary.band === "expired") {
    return `${summary.total} 条待处理，其中 ${summary.expiredCount} 条邀请已过期`;
  }
  if (summary.band === "urgent") {
    return `${summary.total} 条待处理，其中 ${summary.urgentCount} 条即将到期`;
  }
  if (summary.roomCount > 1) {
    return `跨 ${summary.roomCount} 个房间，共 ${summary.total} 条等你拍板`;
  }
  return `共 ${summary.total} 条等你拍板`;
}

export function formatApprovalUndoSummary(
  action: ApprovalActionKind,
  count: number,
): ApprovalUndoSummary {
  const safeCount = Math.max(1, Math.floor(Number.isFinite(count) ? count : 1));
  const verb = action === "approve" ? "同意" : "拒绝";
  const title = safeCount === 1
    ? `即将${verb}`
    : `即将${verb} ${safeCount} 条申请`;
  return {
    title,
    subtitle: `${APPROVAL_UNDO_SECONDS} 秒内可撤销；现在离开会立即提交。`,
    countdownSeconds: APPROVAL_UNDO_SECONDS,
  };
}

export function approvalShortcutLegend(compact = false): ApprovalShortcutHint[] {
  if (compact) {
    return [
      { keys: ["J", "K"], label: "切换" },
      { keys: ["A"], label: "同意" },
      { keys: ["R"], label: "拒绝" },
      { keys: ["Esc"], label: "取消" },
    ];
  }
  return [
    { keys: ["J", "K"], label: "切换" },
    { keys: ["A"], label: "同意" },
    { keys: ["R"], label: "拒绝" },
    { keys: ["Space"], label: "速览" },
    { keys: ["Esc"], label: "取消" },
  ];
}

export function formatApprovalPositionText(index: number, total: number): string | null {
  if (!Number.isInteger(index) || !Number.isInteger(total) || total <= 0) return null;
  if (index < 0 || index >= total) return null;
  return `第 ${index + 1} / ${total} 条`;
}

export function fleetPriorityRank(state: FleetBucketState): number {
  return safeOwnGet(FLEET_PRIORITY, state) ?? FLEET_PRIORITY.idle;
}

export function presentFleetStatus(state: FleetBucketState): FleetStatusPresentation {
  const safeState: FleetBucketState = safeOwnGet(FLEET_META, state) ? state : "idle";
  const meta = FLEET_META[safeState];
  return {
    rawState: safeState,
    priority: FLEET_PRIORITY[safeState],
    ...meta,
  };
}

export function sortFleetRosterStable<T extends FleetRosterEntry>(rows: readonly T[]): T[] {
  return [...rows].sort((left, right) => (
    fleetPriorityRank(left.state) - fleetPriorityRank(right.state)
    || left.name.localeCompare(right.name, "zh-CN")
    || left.id.localeCompare(right.id)
  ));
}

export function summarizeFleetRoster(rows: readonly FleetRosterEntry[]): FleetRosterSummary {
  const rooms = new Set<string>();
  const buckets: Record<FleetVisibleBucket, number> = {
    blocked: 0,
    needs_review: 0,
    working: 0,
    idle: 0,
  };
  let localCount = 0;
  let cloudCount = 0;
  let pausedCount = 0;

  for (const row of rows) {
    rooms.add(row.roomId);
    if (row.source === "cloud") cloudCount += 1;
    else localCount += 1;
    if (row.state === "paused") pausedCount += 1;
    const meta = safeOwnGet(FLEET_META, row.state) ?? FLEET_META.idle;
    buckets[meta.bucket] += 1;
  }

  const attentionCount = buckets.blocked + buckets.needs_review;
  const total = rows.length;
  let headline: string;
  if (total === 0) {
    headline = "还没有接入助手";
  } else if (attentionCount > 0) {
    headline = `${attentionCount} 位助手等你处理，先看需要拍板的`;
  } else if (buckets.working > 0) {
    headline = `${buckets.working} 位助手正在干活`;
  } else if (pausedCount === total) {
    headline = `${total} 位助手都已暂停，可随时恢复`;
  } else {
    headline = `${total} 位助手空闲中，随时可以派活`;
  }

  return {
    total,
    localCount,
    cloudCount,
    roomCount: rooms.size,
    buckets,
    pausedCount,
    attentionCount,
    headline,
  };
}

export function redactSharedPathname(rawPathname: string | null | undefined): string {
  if (typeof rawPathname !== "string" || !rawPathname.trim()) return "/";
  const withoutQueryOrHash = rawPathname.trim().split(/[?#]/u, 1)[0] ?? "/";
  const normalized = withoutQueryOrHash.startsWith("/") ? withoutQueryOrHash : `/${withoutQueryOrHash}`;
  return normalized.replace(/^\/shared\/.*/u, "/shared/<已隐藏>") || "/";
}

export function normalizeSafeErrorType(rawName: string | null | undefined): string {
  if (typeof rawName !== "string") return "Error";
  return SAFE_ERROR_TYPE_RE.test(rawName) ? rawName : "Error";
}

export function createSafeErrorReport(
  errorName: string | null | undefined,
  rawPathname: string | null | undefined,
  nowMs = Date.now(),
): SafeErrorReport {
  const safeNow = Number.isFinite(nowMs) && nowMs >= 0 ? Math.floor(nowMs) : 0;
  const code = `P-${safeNow.toString(36).slice(-6).toUpperCase().padStart(6, "0")}`;
  return {
    code,
    time: new Date(safeNow).toISOString(),
    path: redactSharedPathname(rawPathname),
    type: normalizeSafeErrorType(errorName),
  };
}

export function formatSafeErrorReportText(report: SafeErrorReport): string {
  const path = redactSharedPathname(report.path);
  const type = normalizeSafeErrorType(report.type);
  return `短码：${report.code}\n时间：${report.time}\n页面：${path}\n错误类型：${type}`;
}

export function toastDurationMs(tone: ToastToneKind): number {
  return tone === "danger" ? 8_000 : 5_000;
}

export function resolveToastSemantics(tone: ToastToneKind): ToastSemantics {
  if (tone === "danger") {
    return {
      tone,
      semantic: "danger",
      role: "alert",
      durationMs: 8_000,
      ariaLabel: "错误通知",
    };
  }
  if (tone === "ok") {
    return {
      tone,
      semantic: "jade",
      role: "status",
      durationMs: 5_000,
      ariaLabel: "完成通知",
    };
  }
  return {
    tone: "info",
    semantic: "neutral",
    role: "status",
    durationMs: 5_000,
    ariaLabel: "提示通知",
  };
}

export function resolvePeekPresentation(item: PeekItemInput): PeekPresentation {
  if (item.locked) {
    return {
      mode: "locked",
      lockedMessage: PEER_LOCKED_PEEK_TEXT,
      who: "",
      what: "",
      when: "",
      summary: null,
      riskLabel: null,
      hint: PEEK_DEFAULT_HINT,
    };
  }
  const summary = sanitizeOverlayText(item.summary, "", 200);
  const riskLabel = sanitizeOverlayText(item.riskLabel, "", 48);
  return {
    mode: "ready",
    lockedMessage: PEER_LOCKED_PEEK_TEXT,
    who: normalizeDisplayName(item.who, "未知成员"),
    what: sanitizeOverlayText(item.what, "等待确认", 96),
    when: sanitizeOverlayText(item.when, PEEK_DEFAULT_WHEN, 32),
    summary: summary || null,
    riskLabel: riskLabel || null,
    hint: PEEK_DEFAULT_HINT,
  };
}

export function resolveEmptyStateCopy(
  scene: EmptySceneKind,
  customTitle?: string | null,
  customDescription?: string | null,
): EmptyStateCopy {
  const safeScene: EmptySceneKind = safeOwnGet(DEFAULT_EMPTY_COPY, scene) ? scene : "room";
  const defaults = DEFAULT_EMPTY_COPY[safeScene];
  return {
    scene: safeScene,
    title: sanitizeOverlayText(customTitle, defaults.title, 48),
    description: sanitizeOverlayText(customDescription, defaults.description, 120),
  };
}

export { INITIAL_OVERLAY_STACK as initialOverlayStack, transitionOverlayStack };
export type { OverlayStackEvent, OverlayStackState };
