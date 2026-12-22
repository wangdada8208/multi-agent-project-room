/**
 * Pure domain helpers for assistant stream presence, encrypted attachment metadata,
 * calm stall-recovery guidance, checklist progress, and mobile command deck visibility.
 *
 * Zero DOM access, zero side effects, defensive against untrusted/boundary inputs.
 */

import {
  safeOwnGet,
  stripControlAndBidi,
  truncateCodePoints,
} from "../../domain/onboardingOverlaysAndHooksGuards";

export const PRESENCE_PHASES = [
  "waiting_approval",
  "stalled",
  "completed",
  "running",
  "idle",
] as const;

export type PresencePhase = typeof PRESENCE_PHASES[number];

export const PRESENCE_PHASE_LABELS: Record<PresencePhase, string> = {
  waiting_approval: "等你拍板",
  stalled: "卡住了",
  completed: "刚做好，等你验收",
  running: "正在干活",
  idle: "待命",
};

const PRESENCE_PHASE_PRIORITY: Record<PresencePhase, number> = {
  waiting_approval: 0,
  stalled: 1,
  completed: 2,
  running: 3,
  idle: 4,
};

const CONTROL_AND_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu;
const INTERNAL_CODE_TOKENS_RE = /\b(?:blocked_input|awaiting_review|needs_review|heartbeat|workstream|analyzing|editing|testing)\b/giu;
const INTERNAL_CODE_ALIAS_MAP: Record<string, PresencePhase> = {
  running: "running",
  working: "running",
  editing: "running",
  analyzing: "running",
  testing: "running",
  planning: "running",
  in_progress: "running",
  waiting_approval: "waiting_approval",
  blocked: "waiting_approval",
  blocked_input: "waiting_approval",
  needs_approval: "waiting_approval",
  pending_approval: "waiting_approval",
  stalled: "stalled",
  stuck: "stalled",
  timeout: "stalled",
  paused_stuck: "stalled",
  completed: "completed",
  review: "completed",
  needs_review: "completed",
  awaiting_review: "completed",
  done: "completed",
  idle: "idle",
  resting: "idle",
};

export interface AssistantPresenceEntry {
  seatId: string;
  label: string;
  phase: PresencePhase | string;
  summary?: string | null;
  updatedAtMs?: number | null;
}

export interface NormalizedPresenceEntry {
  seatId: string;
  label: string;
  phase: PresencePhase;
  phaseLabel: string;
  summary: string;
  updatedAtMs: number;
}

export interface AssistantPresenceSummary {
  active: NormalizedPresenceEntry[];
  visible: NormalizedPresenceEntry[];
  overflowCount: number;
  counts: Record<PresencePhase, number>;
  summaryText: string;
}

export function sanitizePresenceText(input: unknown, fallback = "", maxLength = 120): string {
  if (typeof input !== "string") return fallback;
  const limit = Number.isFinite(maxLength) && maxLength > 0 ? Math.floor(maxLength) : 120;
  const cleaned = stripControlAndBidi(input)
    .replace(INTERNAL_CODE_TOKENS_RE, " ")
    .replace(/\s+/gu, " ")
    .trim();
  if (!cleaned) return fallback;
  const codePoints = Array.from(cleaned);
  return codePoints.length > limit ? codePoints.slice(0, limit).join("").trim() : truncateCodePoints(cleaned, limit);
}

export function normalizePresencePhase(raw: unknown): PresencePhase {
  if (typeof raw !== "string") return "idle";
  const key = raw.trim().toLowerCase();
  if (Object.prototype.hasOwnProperty.call(INTERNAL_CODE_ALIAS_MAP, key)) {
    return safeOwnGet(INTERNAL_CODE_ALIAS_MAP, key) ?? "idle";
  }
  return "idle";
}

export function translatePresencePhase(raw: unknown): string {
  const phase = normalizePresencePhase(raw);
  return safeOwnGet(PRESENCE_PHASE_LABELS, phase) ?? PRESENCE_PHASE_LABELS.idle;
}

export function mapWorkstreamStateToPresencePhase(workState: string, stalled = false): PresencePhase {
  if (stalled) return "stalled";
  return normalizePresencePhase(workState);
}

function safeTimestamp(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return 0;
  return Math.floor(value);
}

function comparePresenceEntries(a: NormalizedPresenceEntry, b: NormalizedPresenceEntry): number {
  const priorityDiff = (safeOwnGet(PRESENCE_PHASE_PRIORITY, a.phase) ?? 4)
    - (safeOwnGet(PRESENCE_PHASE_PRIORITY, b.phase) ?? 4);
  if (priorityDiff !== 0) return priorityDiff;
  const timeDiff = b.updatedAtMs - a.updatedAtMs;
  if (timeDiff !== 0) return timeDiff;
  if (a.seatId < b.seatId) return -1;
  if (a.seatId > b.seatId) return 1;
  return 0;
}

function shouldReplaceDuplicate(existing: NormalizedPresenceEntry, candidate: NormalizedPresenceEntry): boolean {
  const priorityDiff = PRESENCE_PHASE_PRIORITY[candidate.phase] - PRESENCE_PHASE_PRIORITY[existing.phase];
  if (priorityDiff < 0) return true;
  if (priorityDiff > 0) return false;
  return candidate.updatedAtMs > existing.updatedAtMs;
}

export function summarizeAssistantPresence(
  entries: readonly AssistantPresenceEntry[],
  options: { maxVisible?: number } = {},
): AssistantPresenceSummary {
  const maxVisible = typeof options.maxVisible === "number" && Number.isFinite(options.maxVisible) && options.maxVisible >= 0
    ? Math.floor(options.maxVisible)
    : 2;

  const deduped = new Map<string, NormalizedPresenceEntry>();
  for (const entry of entries) {
    if (!entry || typeof entry !== "object") continue;
    const seatId = sanitizePresenceText(entry.seatId, "", 96);
    if (!seatId) continue;
    const phase = normalizePresencePhase(entry.phase);
    const normalized: NormalizedPresenceEntry = {
      seatId,
      label: sanitizePresenceText(entry.label, "未命名助手", 48),
      phase,
      phaseLabel: PRESENCE_PHASE_LABELS[phase],
      summary: sanitizePresenceText(entry.summary, "", 96),
      updatedAtMs: safeTimestamp(entry.updatedAtMs),
    };
    const existing = deduped.get(seatId);
    if (!existing || shouldReplaceDuplicate(existing, normalized)) {
      deduped.set(seatId, normalized);
    }
  }

  const counts: Record<PresencePhase, number> = {
    waiting_approval: 0,
    stalled: 0,
    completed: 0,
    running: 0,
    idle: 0,
  };

  const active: NormalizedPresenceEntry[] = [];
  for (const entry of deduped.values()) {
    counts[entry.phase] += 1;
    if (entry.phase !== "idle") active.push(entry);
  }
  active.sort(comparePresenceEntries);

  const visible = active.slice(0, maxVisible);
  const overflowCount = Math.max(0, active.length - visible.length);

  const parts: string[] = [];
  if (counts.waiting_approval > 0) parts.push(`${counts.waiting_approval} 位等你拍板`);
  if (counts.stalled > 0) parts.push(`${counts.stalled} 位卡住了`);
  if (counts.completed > 0) parts.push(`${counts.completed} 位刚做好，等你验收`);
  if (counts.running > 0) parts.push(`${counts.running} 位正在干活`);

  return {
    active,
    visible,
    overflowCount,
    counts,
    summaryText: parts.join(" · "),
  };
}

export const CHUNKED_ATTACHMENT_HINT_THRESHOLD_BYTES = 2 * 1024 * 1024;
export const ATTACHMENT_TRUST_LABEL = "仅在本机解密查看";
export const ATTACHMENT_CARD_TRUST_LABEL = "已加密 · 仅本房间成员可见 · 点按打开";
export const ATTACHMENT_CHUNKED_HINT = "大文件自动分块加密，收齐后仅在本机解开";

export type SafeAttachmentTypeKind = "code_patch" | "image" | "pdf" | "document" | "file";

export interface AttachmentMetaView {
  kind: SafeAttachmentTypeKind;
  typeLabel: string;
  sizeLabel: string;
  safeFileName: string;
  metaLine: string;
  chunkHint: string | null;
  trustLabel: string;
  cardTrustLabel: string;
}

const MAX_DISPLAY_BYTES = 1024 * 1024 * 1024 * 1024;

export function formatSafeAttachmentSize(byteSize: unknown): string {
  if (typeof byteSize !== "number" || !Number.isFinite(byteSize) || byteSize < 0) {
    return "大小未知";
  }
  const bytes = Math.min(Math.floor(byteSize), MAX_DISPLAY_BYTES);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) {
    const kb = bytes / 1024;
    return `${kb >= 100 ? Math.round(kb) : Math.round(kb * 10) / 10} KB`;
  }
  if (bytes < 1024 * 1024 * 1024) {
    const mb = bytes / (1024 * 1024);
    return `${mb >= 100 ? Math.round(mb) : Math.round(mb * 10) / 10} MB`;
  }
  const gb = bytes / (1024 * 1024 * 1024);
  return `${Math.round(gb * 10) / 10} GB`;
}

export function sanitizeSafeFileName(fileName: unknown, fallback = "附件", maxLength = 120): string {
  if (typeof fileName !== "string") return fallback;
  const limit = Number.isFinite(maxLength) && maxLength > 0 ? Math.floor(maxLength) : 120;
  const cleaned = fileName
    .replace(CONTROL_AND_BIDI_RE, "-")
    .replace(/[\\/]/gu, "-")
    .replace(/\.{2,}/gu, ".")
    .replace(/^[.\-\s]+/gu, "")
    .trim();
  const truncated = Array.from(cleaned).slice(0, limit).join("").trim();
  return truncated && truncated !== "." && truncated !== ".." ? truncated : fallback;
}

export function classifySafeAttachmentType(fileName: unknown, mimeType: unknown): {
  kind: SafeAttachmentTypeKind;
  label: string;
} {
  const safeName = typeof fileName === "string"
    ? fileName.replace(CONTROL_AND_BIDI_RE, "").trim().toLowerCase()
    : "";
  const safeMime = typeof mimeType === "string"
    ? mimeType.replace(CONTROL_AND_BIDI_RE, "").trim().toLowerCase()
    : "";
  if (safeName.endsWith(".diff") || safeName.endsWith(".patch")) {
    return { kind: "code_patch", label: "代码变更" };
  }
  if (safeMime.startsWith("image/") || /\.(?:png|jpe?g|gif|webp|avif)$/u.test(safeName)) {
    return { kind: "image", label: "图片" };
  }
  if (safeMime === "application/pdf" || safeName.endsWith(".pdf")) {
    return { kind: "pdf", label: "PDF 文档" };
  }
  if (safeMime.startsWith("text/") || /\.(?:md|txt|json|csv|log)$/u.test(safeName)) {
    return { kind: "document", label: "文档" };
  }
  return { kind: "file", label: "附件" };
}

export function formatChunkedAttachmentHint(
  byteSize: unknown,
  chunkThresholdBytes: number = CHUNKED_ATTACHMENT_HINT_THRESHOLD_BYTES,
): string | null {
  if (typeof byteSize !== "number" || !Number.isFinite(byteSize) || byteSize < 0) return null;
  const threshold = Number.isFinite(chunkThresholdBytes) && chunkThresholdBytes > 0
    ? chunkThresholdBytes
    : CHUNKED_ATTACHMENT_HINT_THRESHOLD_BYTES;
  return byteSize >= threshold ? ATTACHMENT_CHUNKED_HINT : null;
}

export function formatAttachmentMetaLine(input: {
  fileName: unknown;
  mimeType: unknown;
  byteSize: unknown;
  chunkThresholdBytes?: number;
}): AttachmentMetaView {
  const { kind, label } = classifySafeAttachmentType(input.fileName, input.mimeType);
  const sizeLabel = formatSafeAttachmentSize(input.byteSize);
  const safeFileName = sanitizeSafeFileName(input.fileName, "未命名附件");
  return {
    kind,
    typeLabel: label,
    sizeLabel,
    safeFileName,
    metaLine: `${label} · ${sizeLabel}`,
    chunkHint: formatChunkedAttachmentHint(input.byteSize, input.chunkThresholdBytes),
    trustLabel: ATTACHMENT_TRUST_LABEL,
    cardTrustLabel: ATTACHMENT_CARD_TRUST_LABEL,
  };
}

export const STALL_RECOVERY_THRESHOLDS_MS = {
  brief: 30_000,
  moderate: 120_000,
  extended: 300_000,
} as const;

export type StallSeverity = "brief" | "moderate" | "extended";

export interface StallRecoveryAdvice {
  severity: StallSeverity;
  durationLabel: string;
  headline: string;
  suggestion: string;
  primaryAction: "continue" | "retry" | "switch";
  tone: "neutral" | "attn";
}

export function formatStallDurationLabel(elapsedMs: unknown): string {
  if (typeof elapsedMs !== "number" || !Number.isFinite(elapsedMs) || elapsedMs < 0) {
    return "刚刚";
  }
  const seconds = Math.floor(elapsedMs / 1000);
  if (seconds < 10) return "刚刚";
  if (seconds < 60) return `已停 ${seconds} 秒`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `已停 ${minutes} 分钟`;
  const hours = Math.floor(minutes / 60);
  return hours >= 24 ? "已停 1 天以上" : `已停 ${hours} 小时`;
}

export function classifyStallRecovery(elapsedMs: unknown, blockerHint?: unknown): StallRecoveryAdvice {
  const duration = typeof elapsedMs === "number" && Number.isFinite(elapsedMs) && elapsedMs >= 0
    ? elapsedMs
    : 0;
  const durationLabel = formatStallDurationLabel(duration);
  const hint = sanitizePresenceText(blockerHint, "", 80);

  if (duration >= STALL_RECOVERY_THRESHOLDS_MS.extended) {
    return {
      severity: "extended",
      durationLabel,
      headline: `已经等了一会儿（${durationLabel}）`,
      suggestion: hint
        ? `${hint}。可以直接点「换一位助手」接手，或「在这回答」补充一句。`
        : "可以点「换一位助手」接手，或先「重试这一步」，原有进度不会丢失。",
      primaryAction: "switch",
      tone: "attn",
    };
  }
  if (duration >= STALL_RECOVERY_THRESHOLDS_MS.moderate) {
    return {
      severity: "moderate",
      durationLabel,
      headline: `进度暂时停住了（${durationLabel}）`,
      suggestion: hint
        ? `${hint}。补一句就能接着跑，也可以点「重试这一步」。`
        : "网络波动或等待确认时会出现这种情况，点「重试这一步」即可继续。",
      primaryAction: "retry",
      tone: "attn",
    };
  }
  return {
    severity: "brief",
    durationLabel,
    headline: "暂时停在这里等你确认",
    suggestion: hint
      ? `${hint}。确认后点「继续」，不需要重头再来。`
      : "点「继续」或「在这回答」，助手会接着当前进度往下做。",
    primaryAction: "continue",
    tone: "neutral",
  };
}

export interface ReassuranceSummary {
  title: string;
  countLabel: string;
  badgeLabel: string;
  ariaLabel: string;
}

export function formatReassuranceSummary(ready: boolean, memberCount: unknown): ReassuranceSummary {
  const count = typeof memberCount === "number" && Number.isFinite(memberCount) && memberCount > 0
    ? Math.floor(memberCount)
    : 0;
  const title = ready ? "已加密核对通过" : "还没核对完";
  const countLabel = `这间房只有 ${count} ${count === 1 ? "个人" : "个人/助手"}能解开。`;
  const badgeLabel = ready ? "本机已核对" : "核对中";
  return {
    title,
    countLabel,
    badgeLabel,
    ariaLabel: `${title}，${countLabel}`,
  };
}

export interface ChecklistProgressStats {
  total: number;
  doing: number;
  needsReview: number;
  done: number;
  percent: number;
  label: string;
}

export function computeChecklistProgress(items: readonly { status: unknown }[]): ChecklistProgressStats {
  let doing = 0;
  let needsReview = 0;
  let done = 0;
  let total = 0;
  for (const item of items) {
    if (!item || typeof item !== "object") continue;
    total += 1;
    if (item.status === "done") done += 1;
    else if (item.status === "needs_review") needsReview += 1;
    else doing += 1;
  }
  const percent = total === 0 ? 0 : Math.min(100, Math.max(0, Math.round((done / total) * 100)));
  return {
    total,
    doing,
    needsReview,
    done,
    percent,
    label: total === 0 ? "0 项" : `${done}/${total} · ${percent}%`,
  };
}

export interface MobileCommandSelection<T extends { id: string; kind: string }> {
  visible: T[];
  active: T | null;
  remainingCount: number;
  total: number;
  hasQueue: boolean;
  cycleResetNeeded: boolean;
  nextDeferredIds: string[];
}

export function selectVisibleMobileCommands<T extends { id: string; kind: string }>(
  actions: readonly T[],
  completedIds: readonly string[],
  deferredIds: readonly string[],
): MobileCommandSelection<T> {
  const completedSet = new Set(completedIds);
  const seen = new Set<string>();
  const visible: T[] = [];
  for (const action of actions) {
    if (!action || typeof action.id !== "string" || !action.id) continue;
    if (completedSet.has(action.id) || seen.has(action.id)) continue;
    seen.add(action.id);
    visible.push(action);
  }

  if (visible.length === 0) {
    return {
      visible,
      active: null,
      remainingCount: 0,
      total: 0,
      hasQueue: false,
      cycleResetNeeded: deferredIds.length > 0,
      nextDeferredIds: [],
    };
  }

  const deferredSet = new Set(deferredIds.filter((id) => seen.has(id)));
  const firstOpen = visible.find((action) => !deferredSet.has(action.id));
  const cycleResetNeeded = !firstOpen;
  const active = firstOpen ?? visible[0];
  const nextDeferredIds = cycleResetNeeded
    ? [active.id]
    : [...deferredSet, active.id];

  return {
    visible,
    active,
    remainingCount: Math.max(0, visible.length - 1),
    total: visible.length,
    hasQueue: visible.length > 1,
    cycleResetNeeded,
    nextDeferredIds: nextDeferredIds.length >= visible.length ? [] : nextDeferredIds,
  };
}
