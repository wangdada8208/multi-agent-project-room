/**
 * Pure domain helpers for Direction C home attention triage, resilient snooze/undo
 * windows, zero-jargon room card summaries, practice room step progression, and
 * assistant echo verification state transitions.
 *
 * Strictly zero React/DOM/storage dependencies and zero side effects.
 */
import type { AttentionItemVm } from "./attentionQueue";
import { dedupeAttentionItems, isPlainHomeCopy } from "./homeWorkspace";
import { containsBannedJargon, type PracticeStage } from "./onboardingFlow";

export const TRIAGE_PRIORITY_ORDER = ["decide", "blocked", "review", "working", "idle"] as const;
export type TriagePriorityKind = (typeof TRIAGE_PRIORITY_ORDER)[number];

export const DEFAULT_SNOOZE_DURATION_MS = 30 * 60 * 1000;
export const MAX_SNOOZE_DURATION_MS = 24 * 60 * 60 * 1000;
export const DEFAULT_UNDO_WINDOW_MS = 5_000;
export const MAX_UNDO_WINDOW_MS = 60_000;
export const MAX_CARD_SUMMARY_CHARS = 72;
export const COMPACT_BADGE_CAP = 99;

export interface TriageSortableItem {
  readonly id: string;
  readonly kind: TriagePriorityKind;
  readonly createdAt?: string | null;
}

export interface TriageLaneSummary {
  readonly empty: boolean;
  readonly waitingCount: number;
  readonly workingCount: number;
  readonly completedCount: number;
  readonly waitingHasUrgency: boolean;
  readonly workingHasActive: boolean;
  readonly completedHasItems: boolean;
  readonly activeLaneCount: number;
}

export interface SnoozeWindow {
  readonly snoozedAtMs: number;
  readonly restoreAtMs: number;
  readonly durationMs: number;
}

export interface SnoozeEvaluation {
  readonly active: boolean;
  readonly expired: boolean;
  readonly remainingMs: number;
  readonly remainingMinutes: number;
  readonly skewDetected: boolean;
}

export interface UndoWindowState {
  readonly active: boolean;
  readonly expired: boolean;
  readonly remainingMs: number;
  readonly remainingSeconds: number;
  readonly progressRatio: number;
}

export type PracticeStepKey = "pick" | "replying" | "confirm";
export type PracticeStepStatus = "done" | "active" | "pending";

export interface PracticeStepState {
  readonly key: PracticeStepKey;
  readonly index: 1 | 2 | 3;
  readonly label: string;
  readonly status: PracticeStepStatus;
  readonly isCurrent: boolean;
  readonly isComplete: boolean;
}

export type PracticeEvent =
  | { readonly type: "start_reply" }
  | { readonly type: "finish_reply_stream" }
  | { readonly type: "instant_reply" }
  | { readonly type: "confirm" }
  | { readonly type: "replay" };

export type EchoVerificationState =
  | "awaiting_seat"
  | "awaiting_group"
  | "idle"
  | "connecting"
  | "locked"
  | "gate_loading"
  | "gate_error"
  | "gate_blocked"
  | "ready_to_send"
  | "sending"
  | "waiting_reply"
  | "timed_out"
  | "send_error"
  | "verified";

export interface EchoVerificationInput {
  readonly hasSeat: boolean;
  readonly hasGroup: boolean;
  readonly checking: boolean;
  readonly unlocked: boolean;
  readonly ready: boolean;
  readonly gateState: "clear" | "loading" | "error" | "blocked";
  readonly sending: boolean;
  readonly hasChallenge: boolean;
  readonly hasReply: boolean;
  readonly timedOut: boolean;
  readonly sendError: boolean;
}

export interface EchoVerificationMeta {
  readonly state: EchoVerificationState;
  readonly label: string;
  readonly isComplete: boolean;
  readonly canSend: boolean;
  readonly tone: "neutral" | "attention" | "jade" | "danger";
}

export const PRACTICE_STEP_DEFS: readonly { readonly key: PracticeStepKey; readonly index: 1 | 2 | 3; readonly label: string }[] = [
  { key: "pick", index: 1, label: "选一句试派" },
  { key: "replying", index: 2, label: "看助手回复" },
  { key: "confirm", index: 3, label: "点确认完成" },
];

const CONTROL_CHARS_RE = /[\u0000-\u001f\u007f]+/gu;
const MULTI_SPACE_RE = /\s+/gu;

/* ---- Priority ordering & triage lane hierarchy ---- */

export function triagePriorityRank(kind: TriagePriorityKind): number {
  switch (kind) {
    case "decide":
      return 0;
    case "blocked":
      return 1;
    case "review":
      return 2;
    case "working":
      return 3;
    case "idle":
      return 4;
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}

export function mapAttentionKindToPriority(kind: AttentionItemVm["kind"]): TriagePriorityKind {
  switch (kind) {
    case "approval":
      return "decide";
    case "blocked":
      return "blocked";
    case "needsReview":
      return "review";
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}

export function parseTimestampSafe(iso: string | null | undefined): number | null {
  if (typeof iso !== "string") return null;
  const trimmed = iso.trim();
  if (!trimmed) return null;
  const parsed = Date.parse(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export function sortTriageQueue<T extends TriageSortableItem>(items: readonly T[]): T[] {
  return [...items].sort((left, right) => {
    const rankDiff = triagePriorityRank(left.kind) - triagePriorityRank(right.kind);
    if (rankDiff !== 0) return rankDiff;

    const leftMs = parseTimestampSafe(left.createdAt);
    const rightMs = parseTimestampSafe(right.createdAt);
    if (leftMs !== null && rightMs !== null && leftMs !== rightMs) {
      return leftMs - rightMs;
    }
    if (leftMs === null && rightMs !== null) return 1;
    if (leftMs !== null && rightMs === null) return -1;

    return left.id.localeCompare(right.id);
  });
}

export function sortAttentionQueueItems(items: readonly AttentionItemVm[]): AttentionItemVm[] {
  const deduped = dedupeAttentionItems(items);
  return [...deduped].sort((left, right) => {
    const rankDiff =
      triagePriorityRank(mapAttentionKindToPriority(left.kind))
      - triagePriorityRank(mapAttentionKindToPriority(right.kind));
    if (rankDiff !== 0) return rankDiff;

    const leftMs = parseTimestampSafe(left.createdAt);
    const rightMs = parseTimestampSafe(right.createdAt);
    if (leftMs !== null && rightMs !== null && leftMs !== rightMs) {
      return leftMs - rightMs;
    }
    if (leftMs === null && rightMs !== null) return 1;
    if (leftMs !== null && rightMs === null) return -1;

    return left.id.localeCompare(right.id);
  });
}

export function normalizeNonNegativeCount(value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  return Math.floor(value);
}

export function summarizeTriageLanes(
  waitingCount: number,
  workingCount: number,
  completedCount: number,
): TriageLaneSummary {
  const waiting = normalizeNonNegativeCount(waitingCount);
  const working = normalizeNonNegativeCount(workingCount);
  const completed = normalizeNonNegativeCount(completedCount);
  const waitingHasUrgency = waiting > 0;
  const workingHasActive = working > 0;
  const completedHasItems = completed > 0;
  const activeLaneCount = (waitingHasUrgency ? 1 : 0) + (workingHasActive ? 1 : 0) + (completedHasItems ? 1 : 0);
  return {
    empty: activeLaneCount === 0,
    waitingCount: waiting,
    workingCount: working,
    completedCount: completed,
    waitingHasUrgency,
    workingHasActive,
    completedHasItems,
    activeLaneCount,
  };
}

export function attentionToneForKind(kind: AttentionItemVm["kind"]): "attention" | "review" {
  return kind === "needsReview" ? "review" : "attention";
}

/* ---- Resilient snooze deadline & undo window calculations ---- */

export function normalizeEpochMs(value: number, fallback = 0): number {
  const safeFallback = Number.isFinite(fallback) && fallback >= 0 ? Math.floor(fallback) : 0;
  if (!Number.isFinite(value) || value < 0) return safeFallback;
  return Math.floor(value);
}

export function normalizeDurationMs(
  durationMs: number | undefined,
  defaultMs: number,
  maxMs: number,
): number {
  if (typeof durationMs !== "number" || !Number.isFinite(durationMs) || durationMs <= 0) {
    return defaultMs;
  }
  return Math.min(maxMs, Math.max(1, Math.floor(durationMs)));
}

export function computeSnoozeWindow(
  nowMs: number,
  durationMs: number = DEFAULT_SNOOZE_DURATION_MS,
): SnoozeWindow {
  const safeNow = normalizeEpochMs(nowMs, 0);
  const safeDuration = normalizeDurationMs(durationMs, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS);
  return {
    snoozedAtMs: safeNow,
    restoreAtMs: safeNow + safeDuration,
    durationMs: safeDuration,
  };
}

export function evaluateSnoozeStatus(
  record: { readonly snoozedAtMs: number; readonly restoreAtMs: number } | null | undefined,
  nowMs: number,
): SnoozeEvaluation {
  if (!record || !Number.isFinite(record.snoozedAtMs) || !Number.isFinite(record.restoreAtMs)) {
    return { active: false, expired: true, remainingMs: 0, remainingMinutes: 0, skewDetected: true };
  }
  if (record.restoreAtMs < record.snoozedAtMs || record.snoozedAtMs < 0) {
    return { active: false, expired: true, remainingMs: 0, remainingMinutes: 0, skewDetected: true };
  }
  if (!Number.isFinite(nowMs) || nowMs < 0) {
    return { active: false, expired: true, remainingMs: 0, remainingMinutes: 0, skewDetected: true };
  }
  const safeNow = Math.floor(nowMs);
  const skewDetected = safeNow < record.snoozedAtMs;
  const maxSpan = record.restoreAtMs - record.snoozedAtMs;
  const rawRemaining = record.restoreAtMs - safeNow;
  if (rawRemaining <= 0) {
    return { active: false, expired: true, remainingMs: 0, remainingMinutes: 0, skewDetected: false };
  }
  // Clamp against backward clock jumps so remaining time never exceeds the configured window.
  const remainingMs = Math.min(rawRemaining, maxSpan);
  return {
    active: remainingMs > 0,
    expired: remainingMs <= 0,
    remainingMs,
    remainingMinutes: Math.max(1, Math.ceil(remainingMs / 60_000)),
    skewDetected,
  };
}

export function computeUndoWindowState(
  startedAtMs: number,
  nowMs: number,
  windowMs: number = DEFAULT_UNDO_WINDOW_MS,
): UndoWindowState {
  const safeWindow = normalizeDurationMs(windowMs, DEFAULT_UNDO_WINDOW_MS, MAX_UNDO_WINDOW_MS);
  if (!Number.isFinite(startedAtMs) || !Number.isFinite(nowMs) || startedAtMs < 0 || nowMs < 0) {
    return { active: false, expired: true, remainingMs: 0, remainingSeconds: 0, progressRatio: 0 };
  }
  const elapsed = Math.max(0, Math.floor(nowMs) - Math.floor(startedAtMs));
  const remainingMs = Math.max(0, safeWindow - elapsed);
  const active = remainingMs > 0;
  return {
    active,
    expired: !active,
    remainingMs,
    remainingSeconds: active ? Math.max(1, Math.ceil(remainingMs / 1000)) : 0,
    progressRatio: remainingMs / safeWindow,
  };
}

export function formatSnoozeRemainingLabel(remainingMs: number): string {
  if (!Number.isFinite(remainingMs) || remainingMs <= 0) return "即将恢复";
  if (remainingMs < 60_000) return "不到 1 分钟后回来";
  const minutes = Math.ceil(remainingMs / 60_000);
  if (minutes < 60) return `约 ${minutes} 分钟后回来`;
  const hours = Math.round(minutes / 60);
  return `约 ${Math.max(1, hours)} 小时后回来`;
}

export function formatUndoRemainingLabel(remainingSeconds: number): string {
  if (!Number.isFinite(remainingSeconds) || remainingSeconds <= 0) return "即将提交";
  const safeSeconds = Math.max(1, Math.ceil(remainingSeconds));
  return `${safeSeconds} 秒内可撤销`;
}

export function formatPlainElapsedLabel(
  iso: string | null | undefined,
  nowMs: number,
): string {
  const atMs = parseTimestampSafe(iso);
  if (atMs === null) return "从未用过";
  const safeNow = Number.isFinite(nowMs) ? nowMs : Date.now();
  const diffMs = safeNow - atMs;
  if (diffMs < 60_000) return "刚刚用过";
  if (diffMs < 3_600_000) return `${Math.max(1, Math.floor(diffMs / 60_000))} 分钟前用过`;
  if (diffMs < 86_400_000) return `${Math.max(1, Math.floor(diffMs / 3_600_000))} 小时前用过`;
  const date = new Date(atMs);
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日用过`;
}

/* ---- Room card summary truncation & zero-jargon copy ---- */

export function isTriageCopyPlain(text: string): boolean {
  return isPlainHomeCopy(text) && !containsBannedJargon(text);
}

export function truncateCardSummary(
  text: string | null | undefined,
  maxChars: number = MAX_CARD_SUMMARY_CHARS,
): string {
  if (typeof text !== "string") return "";
  const cleaned = text.replace(CONTROL_CHARS_RE, " ").replace(MULTI_SPACE_RE, " ").trim();
  if (!cleaned) return "";
  const safeMax = Number.isFinite(maxChars) && maxChars > 0
    ? Math.floor(maxChars)
    : MAX_CARD_SUMMARY_CHARS;
  const chars = Array.from(cleaned);
  if (chars.length <= safeMax) return cleaned;
  if (safeMax === 1) return "…";
  return `${chars.slice(0, safeMax - 1).join("").trimEnd()}…`;
}

export function sanitizeCardSummaryText(
  text: string | null | undefined,
  fallback = "加密对话已就绪，点击进入。",
  maxChars: number = MAX_CARD_SUMMARY_CHARS,
): string {
  const candidate = truncateCardSummary(text, maxChars);
  if (!candidate) return truncateCardSummary(fallback, maxChars);
  if (!isTriageCopyPlain(candidate)) return truncateCardSummary(fallback, maxChars);
  return candidate;
}

export function formatBoundedTriageCount(count: number, cap = COMPACT_BADGE_CAP): string {
  const safeCount = normalizeNonNegativeCount(count);
  const safeCap = Number.isFinite(cap) && cap >= 1 ? Math.floor(cap) : COMPACT_BADGE_CAP;
  return safeCount > safeCap ? `${safeCap}+` : String(safeCount);
}

export function sanitizeRoomStatusCopy(kind: TriagePriorityKind, count = 0): string {
  const safeCount = normalizeNonNegativeCount(count);
  const suffix = safeCount > 1 && kind !== "idle" ? ` ${formatBoundedTriageCount(safeCount)}` : "";
  switch (kind) {
    case "decide":
      return `等你拍板${suffix}`;
    case "blocked":
      return `需要你确认${suffix}`;
    case "review":
      return `已完成${suffix}`;
    case "working":
      return `正在处理${suffix}`;
    case "idle":
      return "空闲";
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}

/* ---- Practice room progress steps & echo verification state machine ---- */

export function derivePracticeStepStates(stage: PracticeStage): PracticeStepState[] {
  const stageOrder: readonly PracticeStage[] = ["pick", "replying", "confirm", "done"];
  const activeIndex = stageOrder.indexOf(stage);
  return PRACTICE_STEP_DEFS.map((def, idx) => {
    const isComplete = stage === "done" || idx < activeIndex;
    const isCurrent = def.key === stage;
    const status: PracticeStepStatus = isComplete ? "done" : isCurrent ? "active" : "pending";
    return {
      key: def.key,
      index: def.index,
      label: def.label,
      status,
      isCurrent,
      isComplete,
    };
  });
}

export function computePracticeProgressPercent(stage: PracticeStage): number {
  switch (stage) {
    case "pick":
      return 0;
    case "replying":
      return 33;
    case "confirm":
      return 67;
    case "done":
      return 100;
    default: {
      const _exhaustive: never = stage;
      return _exhaustive;
    }
  }
}

export function transitionPracticeStage(current: PracticeStage, event: PracticeEvent): PracticeStage {
  if (event.type === "replay") return "pick";
  if (current === "done") return "done";
  switch (event.type) {
    case "start_reply":
      return "replying";
    case "finish_reply_stream":
    case "instant_reply":
      return "confirm";
    case "confirm":
      return current === "confirm" ? "done" : current;
    default: {
      const _exhaustive: never = event;
      return _exhaustive;
    }
  }
}

export function deriveEchoVerificationState(input: EchoVerificationInput): EchoVerificationState {
  if (!input.hasSeat) return "awaiting_seat";
  if (!input.hasGroup) return "awaiting_group";
  if (!input.checking) return "idle";
  if (input.hasReply) return "verified";
  if (!input.unlocked) return "locked";
  if (!input.ready) return "connecting";
  if (input.gateState === "loading") return "gate_loading";
  if (input.gateState === "error") return "gate_error";
  if (input.gateState === "blocked") return "gate_blocked";
  if (input.sending) return "sending";
  if (input.sendError) return "send_error";
  if (input.timedOut) return "timed_out";
  if (input.hasChallenge) return "waiting_reply";
  return "ready_to_send";
}

export function echoVerificationMeta(
  state: EchoVerificationState,
  assistantName: string,
): EchoVerificationMeta {
  const safeName = assistantName.trim() || "助手";
  switch (state) {
    case "awaiting_seat":
      return { state, label: "等助手进房", isComplete: false, canSend: false, tone: "neutral" };
    case "awaiting_group":
      return { state, label: "待开启加密房间", isComplete: false, canSend: false, tone: "neutral" };
    case "idle":
      return { state, label: "可随时发送测试", isComplete: false, canSend: false, tone: "neutral" };
    case "locked":
      return { state, label: "需先解锁房间", isComplete: false, canSend: false, tone: "attention" };
    case "connecting":
      return { state, label: "正在连接加密聊天", isComplete: false, canSend: false, tone: "neutral" };
    case "gate_loading":
      return { state, label: "正在核对成员权限", isComplete: false, canSend: false, tone: "neutral" };
    case "gate_error":
      return { state, label: "暂时无法核对权限", isComplete: false, canSend: false, tone: "danger" };
    case "gate_blocked":
      return { state, label: "权限变动，暂不能发送", isComplete: false, canSend: false, tone: "attention" };
    case "ready_to_send":
      return { state, label: `可向 ${safeName} 发送测试`, isComplete: false, canSend: true, tone: "neutral" };
    case "sending":
      return { state, label: "正在发送测试消息", isComplete: false, canSend: false, tone: "neutral" };
    case "waiting_reply":
      return { state, label: `等待 ${safeName} 回复`, isComplete: false, canSend: false, tone: "attention" };
    case "timed_out":
      return { state, label: "暂未收到匹配回复", isComplete: false, canSend: true, tone: "attention" };
    case "send_error":
      return { state, label: "未确认发送成功", isComplete: false, canSend: true, tone: "danger" };
    case "verified":
      return { state, label: `已收到 ${safeName} 回复`, isComplete: true, canSend: false, tone: "jade" };
    default: {
      const _exhaustive: never = state;
      return _exhaustive;
    }
  }
}

export function matchesAssistantEcho(
  senderAddress: string | null | undefined,
  expectedSeatAddress: string | null | undefined,
  messageContent: string | null | undefined,
  challengeCode: string | null | undefined,
): boolean {
  if (!senderAddress || !expectedSeatAddress || !challengeCode || typeof messageContent !== "string") {
    return false;
  }
  const normalizedSender = senderAddress.trim().toLowerCase();
  const normalizedExpected = expectedSeatAddress.trim().toLowerCase();
  const normalizedChallenge = challengeCode.trim();
  if (!normalizedSender || !normalizedExpected || !normalizedChallenge) return false;
  if (normalizedSender !== normalizedExpected) return false;
  return messageContent.trim() === normalizedChallenge;
}
