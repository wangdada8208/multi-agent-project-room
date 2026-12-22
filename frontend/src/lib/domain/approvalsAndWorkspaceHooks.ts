/**
 * Pure domain helpers for Wave 209C:
 * - Approval center triage, expiry ranking, batch deduplication, and prototype-safe lookups
 * - Global & approval keyboard shortcut guards (editable, modal, IME, repeat, g-sequence)
 * - WebSocket & local helper exponential backoff, bounded jitter, catch-up cursor/gap guards
 * - Room local preferences safe parsing & quiet/unread/undo-window helpers
 * - Plain-language setup, helper wait, agent onboarding, and shared-room status helpers
 *
 * Zero React/DOM dependencies; safe to import from hooks, pages, and property tests.
 */

export type ApprovalFilterKind = "all" | "human" | "agent";
export type ApprovalExpiryLevel = "calm" | "soon" | "expired";
export type ApprovalTriageMode = "browse" | "confirm-reject";
export type GSequenceDestination = "home" | "approvals" | "agents" | "attention";
export type SetupStageValue = "idle" | "running" | "done" | "failed";

export interface ApprovalExpiryBadge {
  text: string;
  tone: ApprovalExpiryLevel;
  remainingMs: number;
}

export interface ApprovalRankableItem {
  id: string;
  roomId: string;
  kind: "human" | "agent";
  createdAt: string | null;
  expiresAt?: string | null;
}

export interface BatchDedupeResult<T extends { id: string }> {
  fresh: T[];
  skippedDuplicates: number;
  skippedAlreadyQueued: number;
  skippedForbidden: number;
}

export interface ApprovalQueueSummary {
  total: number;
  actionable: number;
  selected: number;
  expired: number;
  expiringSoon: number;
  humans: number;
  agents: number;
  uniqueRooms: number;
}

export interface ShortcutGuardInput {
  defaultPrevented?: boolean;
  isComposing?: boolean;
  keyCode?: number;
  metaKey?: boolean;
  ctrlKey?: boolean;
  altKey?: boolean;
  isEditable?: boolean;
  hasOpenModal?: boolean;
  isInteractiveTarget?: boolean;
}

export interface ShortcutGuardDecision {
  suppress: boolean;
  reason:
    | "none"
    | "default-prevented"
    | "ime-composing"
    | "modifier"
    | "editable-target"
    | "open-modal"
    | "interactive-target";
}

export type ApprovalShortcutOutcome =
  | { action: "ignore" }
  | { action: "swallow" }
  | { action: "move"; delta: 1 | -1 }
  | { action: "approve" }
  | { action: "request-reject" }
  | { action: "direct-reject" }
  | { action: "cancel-reject" }
  | { action: "peek" };

export interface ApprovalShortcutOptions {
  repeat?: boolean;
  spaceAllowed?: boolean;
  hasCurrentItem?: boolean;
}

export interface ExponentialBackoffOptions {
  baseMs: number;
  maxMs: number;
  factor?: number;
}

export interface JitteredBackoffOptions extends ExponentialBackoffOptions {
  jitterRatio?: number;
  jitterSample?: number;
}

export interface UndoProgressState {
  remainingMs: number;
  elapsedRatio: number;
  expired: boolean;
}

export interface SetupPassphraseProgress {
  ready: boolean;
  currentLength: number;
  requiredLength: number;
  remainingChars: number;
  percent: number;
  hint: string;
}

export interface SetupStageSummary {
  activeIndex: number;
  completedCount: number;
  failedCount: number;
  total: number;
  allDone: boolean;
  hasError: boolean;
  summaryLabel: string;
}

export interface HelperWaitStatus {
  tone: "probing" | "waiting" | "slow";
  label: string;
  hint: string;
  clampedSeconds: number;
}

export interface OnboardingProgressSummary {
  completed: number;
  total: number;
  currentIndex: number;
  percent: number;
  label: string;
}

export const FORBIDDEN_OBJECT_KEYS: ReadonlySet<string> = new Set([
  "__proto__",
  "constructor",
  "prototype",
  "toString",
  "valueOf",
  "hasOwnProperty",
]);

export const APPROVAL_EXPIRY_SOON_MS = 24 * 3_600_000;
export const APPROVAL_EXPIRY_SHOW_MS = 7 * 86_400_000;
export const WS_RECONNECT_BASE_MS = 1_000;
export const WS_RECONNECT_MAX_MS = 10_000;
export const HELPER_RUNNING_INTERVAL_MS = 25_000;
export const HELPER_RETRY_BASE_MS = 3_000;
export const HELPER_RETRY_MAX_MS = 30_000;
export const G_SEQUENCE_TIMEOUT_MS = 800;
export const SETUP_PASSPHRASE_MIN_LENGTH = 10;

const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f]/u;

// ---------------------------------------------------------------------------
// Prototype-safe record helpers
// ---------------------------------------------------------------------------

export function isForbiddenObjectKey(key: string): boolean {
  return FORBIDDEN_OBJECT_KEYS.has(key);
}

export function safeRecordHas(record: unknown, key: string): boolean {
  if (typeof record !== "object" || record === null || Array.isArray(record)) return false;
  if (isForbiddenObjectKey(key)) return false;
  return Object.prototype.hasOwnProperty.call(record, key);
}

export function safeRecordGet<T>(record: Record<string, T> | null | undefined, key: string): T | undefined {
  if (!safeRecordHas(record, key)) return undefined;
  return (record as Record<string, T>)[key];
}

// ---------------------------------------------------------------------------
// Approval center pure domain helpers
// ---------------------------------------------------------------------------

export function normalizeApprovalFilter(value: unknown): ApprovalFilterKind {
  if (value === "human" || value === "agent") return value;
  return "all";
}

export function classifyApprovalExpiry(
  expiresAt: string | null | undefined,
  nowMs: number = Date.now(),
): ApprovalExpiryBadge | null {
  if (typeof expiresAt !== "string" || !expiresAt.trim()) return null;
  if (!Number.isFinite(nowMs)) return null;
  const parsed = Date.parse(expiresAt);
  if (!Number.isFinite(parsed)) return null;
  const remainingMs = parsed - nowMs;
  if (remainingMs <= 0) {
    return { text: "邀请已过期", tone: "expired", remainingMs: 0 };
  }
  if (remainingMs < APPROVAL_EXPIRY_SOON_MS) {
    const hours = Math.min(24, Math.ceil(remainingMs / 3_600_000));
    return { text: `${hours} 小时内到期`, tone: "soon", remainingMs };
  }
  const days = Math.ceil(remainingMs / 86_400_000);
  if (days > 7) return null;
  return { text: `${days} 天后到期`, tone: "calm", remainingMs };
}

function approvalExpiryRank(item: ApprovalRankableItem, nowMs: number): number {
  const badge = classifyApprovalExpiry(item.expiresAt, nowMs);
  if (!badge) return 3;
  if (badge.tone === "expired") return 0;
  if (badge.tone === "soon") return 1;
  return 2;
}

function parseTimestampOrInfinity(value: string | null | undefined): number {
  if (typeof value !== "string" || !value.trim()) return Number.POSITIVE_INFINITY;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : Number.POSITIVE_INFINITY;
}

export function sortApprovalsByPriority<T extends ApprovalRankableItem>(
  items: readonly T[],
  nowMs: number = Date.now(),
): T[] {
  const copy = [...items];
  copy.sort((left, right) => {
    const rankDiff = approvalExpiryRank(left, nowMs) - approvalExpiryRank(right, nowMs);
    if (rankDiff !== 0) return rankDiff;
    const leftCreated = parseTimestampOrInfinity(left.createdAt);
    const rightCreated = parseTimestampOrInfinity(right.createdAt);
    if (leftCreated !== rightCreated) return leftCreated - rightCreated;
    return left.id.localeCompare(right.id, "en");
  });
  return copy;
}

export function dedupeBatchApprovalItems<T extends { id: string }>(
  items: readonly T[],
  existingDecisionIds: ReadonlySet<string> | Record<string, unknown>,
): BatchDedupeResult<T> {
  const seen = new Set<string>();
  const fresh: T[] = [];
  let skippedDuplicates = 0;
  let skippedAlreadyQueued = 0;
  let skippedForbidden = 0;

  for (const item of items) {
    if (!item || typeof item.id !== "string" || !item.id.trim()) {
      skippedForbidden += 1;
      continue;
    }
    if (isForbiddenObjectKey(item.id)) {
      skippedForbidden += 1;
      continue;
    }
    const alreadyQueued = existingDecisionIds instanceof Set
      ? existingDecisionIds.has(item.id)
      : safeRecordHas(existingDecisionIds, item.id);
    if (alreadyQueued) {
      skippedAlreadyQueued += 1;
      continue;
    }
    if (seen.has(item.id)) {
      skippedDuplicates += 1;
      continue;
    }
    seen.add(item.id);
    fresh.push(item);
  }

  return { fresh, skippedDuplicates, skippedAlreadyQueued, skippedForbidden };
}

export function computeNextTriageItemId(
  orderedIds: readonly string[],
  activeId: string | null,
  delta: number,
): string | null {
  if (orderedIds.length === 0) return null;
  const step = Number.isFinite(delta) ? Math.trunc(delta) : 0;
  if (step === 0) {
    return activeId && orderedIds.includes(activeId) ? activeId : orderedIds[0];
  }
  const currentIndex = activeId ? orderedIds.indexOf(activeId) : -1;
  if (currentIndex < 0) {
    return step > 0 ? orderedIds[0] : orderedIds[orderedIds.length - 1];
  }
  const len = orderedIds.length;
  const nextIndex = (((currentIndex + step) % len) + len) % len;
  return orderedIds[nextIndex];
}

export function computeNextActionableItemId(
  orderedIds: readonly string[],
  activeId: string,
  queuedIds: ReadonlySet<string>,
): string | null {
  if (orderedIds.length === 0) return null;
  const currentIndex = orderedIds.indexOf(activeId);
  if (currentIndex < 0) {
    return orderedIds.find((id) => !queuedIds.has(id)) ?? orderedIds[0];
  }
  for (let offset = 1; offset < orderedIds.length; offset += 1) {
    const candidate = orderedIds[(currentIndex + offset) % orderedIds.length];
    if (!queuedIds.has(candidate)) return candidate;
  }
  return activeId;
}

export function summarizeApprovalQueue(
  items: readonly ApprovalRankableItem[],
  selectedIds: ReadonlySet<string>,
  queuedIds: ReadonlySet<string>,
  nowMs: number = Date.now(),
): ApprovalQueueSummary {
  const rooms = new Set<string>();
  let actionable = 0;
  let selected = 0;
  let expired = 0;
  let expiringSoon = 0;
  let humans = 0;
  let agents = 0;

  for (const item of items) {
    rooms.add(item.roomId);
    if (item.kind === "agent") agents += 1;
    else humans += 1;
    const isQueued = queuedIds.has(item.id);
    if (!isQueued) {
      actionable += 1;
      if (selectedIds.has(item.id)) selected += 1;
    }
    const badge = classifyApprovalExpiry(item.expiresAt, nowMs);
    if (badge?.tone === "expired") expired += 1;
    else if (badge?.tone === "soon") expiringSoon += 1;
  }

  return {
    total: items.length,
    actionable,
    selected,
    expired,
    expiringSoon,
    humans,
    agents,
    uniqueRooms: rooms.size,
  };
}

export function formatApprovalProgressAnnouncement(
  activeIndex: number,
  total: number,
  filterLabel?: string,
): string {
  if (!Number.isFinite(total) || total <= 0) return "当前没有待处理事项";
  const safeTotal = Math.max(1, Math.trunc(total));
  const safeIndex = Number.isFinite(activeIndex)
    ? Math.min(safeTotal - 1, Math.max(0, Math.trunc(activeIndex)))
    : 0;
  const suffix = filterLabel?.trim() ? ` · ${filterLabel.trim()}` : "";
  return `第 ${safeIndex + 1} / ${safeTotal} 条${suffix}`;
}

export function groupEntriesByBatchId<T extends { batchId: string }>(
  entries: readonly T[],
): Map<string, T[]> {
  const map = new Map<string, T[]>();
  for (const entry of entries) {
    if (!entry || typeof entry.batchId !== "string" || isForbiddenObjectKey(entry.batchId)) continue;
    const bucket = map.get(entry.batchId);
    if (bucket) bucket.push(entry);
    else map.set(entry.batchId, [entry]);
  }
  return map;
}

export function pruneSelectedApprovalIds(
  selectedIds: ReadonlySet<string>,
  selectableIds: ReadonlySet<string>,
): ReadonlySet<string> {
  if (selectedIds.size === 0) return selectedIds;
  let changed = false;
  const next = new Set<string>();
  for (const id of selectedIds) {
    if (selectableIds.has(id) && !isForbiddenObjectKey(id)) {
      next.add(id);
    } else {
      changed = true;
    }
  }
  return changed ? next : selectedIds;
}

export function toggleRoomBatchSelection(
  selectedIds: ReadonlySet<string>,
  roomSelectableIds: readonly string[],
): Set<string> {
  const cleanRoomIds = roomSelectableIds.filter((id) => typeof id === "string" && id.trim() && !isForbiddenObjectKey(id));
  const next = new Set(selectedIds);
  if (cleanRoomIds.length === 0) return next;
  const allSelected = cleanRoomIds.every((id) => next.has(id));
  for (const id of cleanRoomIds) {
    if (allSelected) next.delete(id);
    else next.add(id);
  }
  return next;
}

export function deriveApprovalUndoProgress(
  startedAtMs: number,
  nowMs: number,
  windowMs: number = 5_000,
): UndoProgressState {
  const safeWindow = Number.isFinite(windowMs) && windowMs > 0 ? windowMs : 5_000;
  if (!Number.isFinite(startedAtMs) || !Number.isFinite(nowMs)) {
    return { remainingMs: 0, elapsedRatio: 1, expired: true };
  }
  const elapsed = Math.max(0, nowMs - startedAtMs);
  const remainingMs = Math.max(0, safeWindow - elapsed);
  const elapsedRatio = Math.min(1, Math.max(0, elapsed / safeWindow));
  return {
    remainingMs,
    elapsedRatio,
    expired: remainingMs <= 0,
  };
}

// ---------------------------------------------------------------------------
// Global & approval keyboard shortcut guards
// ---------------------------------------------------------------------------

export function shouldSuppressGlobalShortcut(input: ShortcutGuardInput): ShortcutGuardDecision {
  if (input.defaultPrevented) return { suppress: true, reason: "default-prevented" };
  if (input.isComposing || input.keyCode === 229) return { suppress: true, reason: "ime-composing" };
  if (input.metaKey || input.ctrlKey || input.altKey) return { suppress: true, reason: "modifier" };
  if (input.isEditable) return { suppress: true, reason: "editable-target" };
  if (input.hasOpenModal) return { suppress: true, reason: "open-modal" };
  if (input.isInteractiveTarget) return { suppress: true, reason: "interactive-target" };
  return { suppress: false, reason: "none" };
}

export function isWithinGSequenceWindow(
  startedAtMs: number | null,
  nowMs: number,
  windowMs: number = G_SEQUENCE_TIMEOUT_MS,
): boolean {
  if (startedAtMs === null || !Number.isFinite(startedAtMs) || !Number.isFinite(nowMs)) return false;
  if (!Number.isFinite(windowMs) || windowMs <= 0) return false;
  const elapsed = nowMs - startedAtMs;
  return elapsed >= 0 && elapsed <= windowMs;
}

export function resolveGSequenceTarget(key: string): GSequenceDestination | null {
  if (typeof key !== "string" || key.length !== 1) return null;
  const lower = key.toLowerCase();
  switch (lower) {
    case "h":
      return "home";
    case "p":
      return "approvals";
    case "a":
      return "agents";
    case "u":
      return "attention";
    default:
      return null;
  }
}

export function shouldIgnoreShortcutRepeat(key: string, repeat: boolean): boolean {
  if (!repeat || typeof key !== "string") return false;
  const lower = key.toLowerCase();
  return lower === "a" || lower === "r" || lower === "1" || lower === "2";
}

export function resolveApprovalTriageShortcut(
  rawKey: string,
  mode: ApprovalTriageMode,
  options: ApprovalShortcutOptions = {},
): ApprovalShortcutOutcome {
  if (typeof rawKey !== "string" || rawKey.length === 0 || rawKey.length > 16) {
    return { action: "ignore" };
  }
  const key = rawKey.toLowerCase();
  if (shouldIgnoreShortcutRepeat(key, Boolean(options.repeat))) {
    return { action: "swallow" };
  }
  if (mode === "confirm-reject" && (key === "j" || key === "k" || key === "arrowdown" || key === "arrowup" || key === "a")) {
    return { action: "swallow" };
  }
  if (rawKey === " " && mode === "browse" && options.spaceAllowed && options.hasCurrentItem) {
    return { action: "peek" };
  }
  if (key === "j" || key === "arrowdown") return { action: "move", delta: 1 };
  if (key === "k" || key === "arrowup") return { action: "move", delta: -1 };
  if (key === "a") return { action: "approve" };
  if (key === "r") return { action: "request-reject" };
  if (key === "1") return mode === "browse" ? { action: "approve" } : { action: "swallow" };
  if (key === "2") return mode === "browse" ? { action: "direct-reject" } : { action: "swallow" };
  if (rawKey === "Escape" && mode === "confirm-reject") return { action: "cancel-reject" };
  return { action: "ignore" };
}

// ---------------------------------------------------------------------------
// WebSocket & local helper exponential backoff and catch-up guards
// ---------------------------------------------------------------------------

export function computeExponentialBackoffMs(
  attempt: number,
  options: ExponentialBackoffOptions,
): number {
  const baseMs = Number.isFinite(options.baseMs) && options.baseMs > 0 ? options.baseMs : 1_000;
  const maxMs = Number.isFinite(options.maxMs) && options.maxMs >= baseMs ? options.maxMs : baseMs;
  const factor = Number.isFinite(options.factor) && (options.factor ?? 2) > 1 ? (options.factor ?? 2) : 2;
  if (!Number.isFinite(attempt) || attempt <= 1) return Math.max(1, Math.round(baseMs));
  const clampedExp = Math.min(attempt - 1, 60);
  const raw = baseMs * factor ** clampedExp;
  if (!Number.isFinite(raw)) return Math.max(1, Math.round(maxMs));
  return Math.max(1, Math.round(Math.min(Math.max(raw, baseMs), maxMs)));
}

export function computeBoundedJitteredDelayMs(
  attempt: number,
  options: JitteredBackoffOptions,
): number {
  const baseDelay = computeExponentialBackoffMs(attempt, options);
  const maxMs = Number.isFinite(options.maxMs) && options.maxMs > 0 ? Math.round(options.maxMs) : baseDelay;
  const baseMs = Number.isFinite(options.baseMs) && options.baseMs > 0 ? Math.round(options.baseMs) : baseDelay;
  const ratio = Number.isFinite(options.jitterRatio)
    ? Math.min(1, Math.max(0, options.jitterRatio ?? 0.2))
    : 0.2;
  const sample = Number.isFinite(options.jitterSample)
    ? Math.min(1, Math.max(0, options.jitterSample ?? 0))
    : 0;
  const jitter = Math.round(baseDelay * ratio * sample);
  return Math.min(Math.max(baseDelay + jitter, baseMs), Math.max(baseMs, maxMs));
}

export function computeHelperProbeDelayMs(
  state: string | null | undefined,
  failures: number | null | undefined,
): number {
  if (state === "running") return HELPER_RUNNING_INTERVAL_MS;
  const safeFailures = typeof failures === "number" && Number.isFinite(failures) ? Math.max(1, Math.trunc(failures)) : 1;
  return computeExponentialBackoffMs(safeFailures, {
    baseMs: HELPER_RETRY_BASE_MS,
    maxMs: HELPER_RETRY_MAX_MS,
    factor: 2,
  });
}

export function shouldReconnectAfterCloseCode(closeCode: number): boolean {
  if (!Number.isFinite(closeCode)) return false;
  return closeCode !== 4001;
}

export function isSafeCatchUpCursor(nextCursor: unknown, currentCursor: number): nextCursor is number {
  return (
    typeof nextCursor === "number"
    && Number.isSafeInteger(nextCursor)
    && Number.isSafeInteger(currentCursor)
    && nextCursor > currentCursor
  );
}

export function computeGapOverlapTimestampIso(
  timestampsMs: readonly number[],
  overlapMs: number = 1,
): string | null {
  let maxMs = Number.NEGATIVE_INFINITY;
  for (const value of timestampsMs) {
    if (typeof value === "number" && Number.isFinite(value) && value > maxMs) {
      maxMs = value;
    }
  }
  if (!Number.isFinite(maxMs)) return null;
  const safeOverlap = Number.isFinite(overlapMs) && overlapMs >= 0 ? overlapMs : 0;
  const target = Math.max(0, maxMs - safeOverlap);
  try {
    return new Date(target).toISOString();
  } catch {
    return null;
  }
}

export function isSafeSocketPayloadObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// ---------------------------------------------------------------------------
// Room preferences safe parsing & validation
// ---------------------------------------------------------------------------

export function sanitizePrefTimestamp(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) return null;
  return value;
}

export function sanitizePrefId(value: unknown, maxLength: number = 160): string | null {
  if (typeof value !== "string") return null;
  if (CONTROL_CHAR_RE.test(value)) return null;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > maxLength) return null;
  if (isForbiddenObjectKey(trimmed)) return null;
  return trimmed;
}

export function isQuietWindowActive(quietUntilMs: number | null | undefined, nowMs: number = Date.now()): boolean {
  if (typeof quietUntilMs !== "number" || !Number.isFinite(quietUntilMs)) return false;
  if (!Number.isFinite(nowMs)) return false;
  return quietUntilMs > nowMs;
}

export function computeUnreadIdCount(unreadIds: ReadonlySet<string> | readonly string[]): number {
  const unique = new Set<string>();
  for (const id of unreadIds) {
    const clean = sanitizePrefId(id);
    if (clean) unique.add(clean);
  }
  return unique.size;
}

export function sanitizeStoredShortcutFlag(raw: string | null | undefined): boolean {
  if (raw === "1") return false;
  return true;
}

export function isSafeRoomRedirectId(roomId: string | null | undefined): boolean {
  if (typeof roomId !== "string") return false;
  if (CONTROL_CHAR_RE.test(roomId)) return false;
  const trimmed = roomId.trim();
  if (!trimmed || trimmed.length > 160) return false;
  if (isForbiddenObjectKey(trimmed)) return false;
  if (trimmed.includes("/") || trimmed.includes("\\") || trimmed.includes("..")) return false;
  return true;
}

// ---------------------------------------------------------------------------
// Plain-language setup, helper wait, onboarding & shared-room copy helpers
// ---------------------------------------------------------------------------

export function computeSetupPassphraseProgress(
  password: string,
  isNewPassphrase: boolean,
  minLength: number = SETUP_PASSPHRASE_MIN_LENGTH,
): SetupPassphraseProgress {
  const safePassword = typeof password === "string" ? password : "";
  const requiredLength = isNewPassphrase
    ? Math.max(1, Number.isFinite(minLength) ? Math.trunc(minLength) : SETUP_PASSPHRASE_MIN_LENGTH)
    : 1;
  const currentLength = safePassword.length;
  const remainingChars = Math.max(0, requiredLength - currentLength);
  const ready = currentLength >= requiredLength;
  const percent = Math.min(100, Math.round((currentLength / requiredLength) * 100));

  let hint: string;
  if (!isNewPassphrase) {
    hint = currentLength > 0 ? "已输入口令，可以解锁进入。" : "输入这台设备之前设置的房间口令。";
  } else if (currentLength === 0) {
    hint = `至少 ${requiredLength} 个字符，只在这台设备使用。`;
  } else if (!ready) {
    hint = `还差 ${remainingChars} 个字符即可保存。`;
  } else {
    hint = "口令长度足够，记牢后就能保存并进入。";
  }

  return { ready, currentLength, requiredLength, remainingChars, percent, hint };
}

export function classifySetupStageStates(
  stages: readonly { state: SetupStageValue }[],
): SetupStageSummary {
  const total = stages.length;
  let activeIndex = -1;
  let completedCount = 0;
  let failedCount = 0;

  stages.forEach((stage, index) => {
    if (stage.state === "done") completedCount += 1;
    else if (stage.state === "failed") failedCount += 1;
    else if (stage.state === "running" && activeIndex === -1) activeIndex = index;
  });

  const allDone = total > 0 && completedCount === total;
  const hasError = failedCount > 0;
  let summaryLabel = "准备就绪";
  if (hasError) summaryLabel = "有一步未完成，请检查后重试";
  else if (allDone) summaryLabel = "全部完成，正在进入房间";
  else if (activeIndex >= 0) summaryLabel = `正在进行第 ${activeIndex + 1} / ${total} 步`;
  else if (completedCount > 0) summaryLabel = `已完成 ${completedCount} / ${total} 步`;

  return { activeIndex, completedCount, failedCount, total, allDone, hasError, summaryLabel };
}

export function computeHelperWaitStatus(waitingSeconds: number): HelperWaitStatus {
  const clampedSeconds = Number.isFinite(waitingSeconds) ? Math.max(0, Math.trunc(waitingSeconds)) : 0;
  if (clampedSeconds < 5) {
    return {
      tone: "probing",
      label: "正在联系这台电脑上的小助手…",
      hint: "刚打开小助手时，通常几秒内就能连上。",
      clampedSeconds,
    };
  }
  if (clampedSeconds < 25) {
    return {
      tone: "waiting",
      label: `已等待 ${clampedSeconds} 秒，仍在检测`,
      hint: "确认小助手已在电脑上打开，会自动完成连接。",
      clampedSeconds,
    };
  }
  return {
    tone: "slow",
    label: `已等待 ${clampedSeconds} 秒，还没连上`,
    hint: "可以点「重新检测」，或展开下方手动步骤核对。",
    clampedSeconds,
  };
}

export function buildSharedRoomSummaryCopy(
  loading: boolean,
  error: string,
  messageCount: number,
): string {
  const safeCount = Number.isFinite(messageCount) && messageCount > 0 ? Math.trunc(messageCount) : 0;
  if (!loading && !error && safeCount > 0) {
    return `当前展示 ${safeCount} 条公开工作记录；登录后即可参与协作。`;
  }
  return "端到端加密分享预览 · 登录后可开启或加入自己的房间。";
}

export function computeAgentOnboardingProgress(
  steps: readonly { state: "done" | "current" | "upcoming" | string }[],
): OnboardingProgressSummary {
  const total = steps.length;
  if (total === 0) {
    return { completed: 0, total: 0, currentIndex: -1, percent: 0, label: "准备开始接入" };
  }
  let completed = 0;
  let currentIndex = -1;
  steps.forEach((step, index) => {
    if (step.state === "done") completed += 1;
    if (step.state === "current" && currentIndex === -1) currentIndex = index;
  });
  const percent = Math.min(100, Math.round((completed / total) * 100));
  const label = completed === total
    ? `${total} 步已完成，可以进房协作`
    : `已完成 ${completed} / ${total} 步`;
  return { completed, total, currentIndex, percent, label };
}
