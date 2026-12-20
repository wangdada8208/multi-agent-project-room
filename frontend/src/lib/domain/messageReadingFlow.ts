import type { DisplayMessage } from "./displayMessages";
import { conclusionKindLabel } from "./artifacts";
import type { AssistantStatusRow, ChecklistSummary } from "./streamItems";

export const MESSAGE_GROUP_WINDOW_MS = 5 * 60 * 1000;
export const LONG_CODE_FOLD_THRESHOLD = 14;
export const INSPECTOR_BADGE_CAP = 99;

const DAY_MS = 24 * 60 * 60 * 1000;
const CONTROL_CHAR_PATTERN = /[\u0000-\u001f\u007f]/u;
const WHITESPACE_PATTERN = /\s/u;
const URL_SCHEME_PATTERN = /^[A-Za-z][A-Za-z0-9+.-]*:/u;
const CONSENSUS_PREFIX_PATTERN = /^\s*\[CONSENSUS\]\s*/iu;
const MARKDOWN_HEADING_PATTERN = /^#{1,3}\s+(.+)$/u;

export type ConclusionStatus = "needs_review" | "needs_decision" | "completed";
export type ConclusionBadgeTone = "warn" | "ok";
export type InspectorTabKey = "members" | "invite" | "rules" | "activity" | "tasks" | "knowledge";
export type InspectorHealthTone = "quiet" | "working" | "attn";

export interface ReadingMessageGroupMeta {
  id: string;
  continued: boolean;
  nextContinued: boolean;
  groupIndex: number;
  dayKey: string;
  dateLabel: string;
  showDateDivider: boolean;
}

export interface CodeBlockFoldHint {
  shouldFold: boolean;
  lineCount: number;
  summaryLabel: string;
  toggleLabel: string;
  copyLabel: string;
  copiedLabel: string;
  retryCopyLabel: string;
}

export interface DistilledConclusion {
  status: ConclusionStatus;
  statusLabel: string;
  shortConfirmLabel: string;
  statusTone: ConclusionBadgeTone;
  artifactLabel: string;
  heading: string | null;
  summary: string;
  body: string;
  rawText: string;
}

export interface InspectorTabHealthInput {
  pendingCount: number;
  assistantRows: readonly AssistantStatusRow[];
  checklist: ChecklistSummary | null;
  counts?: Readonly<Partial<Record<InspectorTabKey, number | string>>>;
}

export interface InspectorTabHealthSummary {
  totalAttention: number;
  pendingCount: number;
  needsReviewCount: number;
  blockedCount: number;
  workingCount: number;
  hasAttention: boolean;
  headline: string;
  tone: InspectorHealthTone;
  badges: Readonly<Partial<Record<InspectorTabKey, string>>>;
}

const CODE_LANGUAGE_LABELS: Readonly<Record<string, string>> = {
  bash: "命令",
  c: "C",
  cc: "C++",
  cpp: "C++",
  css: "CSS 样式",
  cxx: "C++",
  diff: "改动摘要",
  go: "Go",
  html: "HTML",
  java: "Java",
  javascript: "JavaScript",
  js: "JavaScript",
  json: "JSON 数据",
  jsx: "React JSX",
  markdown: "Markdown",
  md: "Markdown",
  mjs: "JavaScript",
  patch: "改动摘要",
  plaintext: "纯文本",
  py: "Python",
  python: "Python",
  rs: "Rust",
  rust: "Rust",
  scss: "SCSS 样式",
  sh: "命令",
  shell: "命令",
  sql: "SQL 查询",
  text: "纯文本",
  toml: "TOML 配置",
  ts: "TypeScript",
  tsx: "React TSX",
  txt: "纯文本",
  typescript: "TypeScript",
  yaml: "YAML 配置",
  yml: "YAML 配置",
  zsh: "命令",
};

const CONCLUSION_STATUS_META: Readonly<Record<ConclusionStatus, { label: string; shortConfirmLabel: string; tone: ConclusionBadgeTone }>> = {
  needs_review: { label: "已做好，等你验收", shortConfirmLabel: "待你确认", tone: "warn" },
  needs_decision: { label: "需要你拍板", shortConfirmLabel: "等你拍板", tone: "warn" },
  completed: { label: "已按计划完成", shortConfirmLabel: "已完成", tone: "ok" },
};

/** Parse ISO string or numeric epoch ms into a finite epoch timestamp, or null when invalid. */
export function parseMessageTimestamp(value: string | number | null | undefined): number | null {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Date.parse(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

function startOfLocalDay(timestampMs: number): number {
  const date = new Date(timestampMs);
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

export function isSameCalendarDay(firstMs: number, secondMs: number): boolean {
  if (!Number.isFinite(firstMs) || !Number.isFinite(secondMs)) return false;
  const first = new Date(firstMs);
  const second = new Date(secondMs);
  return first.getFullYear() === second.getFullYear()
    && first.getMonth() === second.getMonth()
    && first.getDate() === second.getDate();
}

export function readingDayKey(value: string | number | null | undefined): string {
  const parsed = parseMessageTimestamp(value);
  if (parsed === null) return "";
  const date = new Date(parsed);
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

/** Plain-language Chinese date divider label: 今天 / 昨天 / 12 月 20 日 / 2025 年 12 月 20 日. */
export function formatReadingDayLabel(
  value: string | number | null | undefined,
  nowMs?: number,
): string {
  const parsed = parseMessageTimestamp(value);
  if (parsed === null) return "";
  const date = new Date(parsed);
  const month = date.getMonth() + 1;
  const day = date.getDate();
  const safeNow = typeof nowMs === "number" && Number.isFinite(nowMs) ? nowMs : Date.now();
  const targetDayStart = startOfLocalDay(parsed);
  const todayStart = startOfLocalDay(safeNow);
  const dayDelta = Math.round((todayStart - targetDayStart) / DAY_MS);

  if (dayDelta === 0) return "今天";
  if (dayDelta === 1) return "昨天";
  const nowYear = new Date(safeNow).getFullYear();
  if (date.getFullYear() === nowYear) {
    return `${month} 月 ${day} 日`;
  }
  return `${date.getFullYear()} 年 ${month} 月 ${day} 日`;
}

export function formatMessageClockTime(value: string | number | null | undefined): string {
  const parsed = parseMessageTimestamp(value);
  if (parsed === null) return "";
  const date = new Date(parsed);
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

export function canMergeMessageGroup(
  message: Pick<DisplayMessage, "msg_type" | "sender_id" | "actor" | "created_at">,
  previous: Pick<DisplayMessage, "msg_type" | "sender_id" | "actor" | "created_at"> | undefined,
  windowMs = MESSAGE_GROUP_WINDOW_MS,
): boolean {
  if (!previous) return false;
  if (message.msg_type === "system" || previous.msg_type === "system") return false;
  if (!message.sender_id || !previous.sender_id) return false;
  if (message.sender_id !== previous.sender_id || message.actor !== previous.actor) return false;
  if (!Number.isFinite(windowMs) || windowMs < 0) return false;
  const currentTime = parseMessageTimestamp(message.created_at);
  const previousTime = parseMessageTimestamp(previous.created_at);
  if (currentTime === null || previousTime === null) return false;
  if (!isSameCalendarDay(currentTime, previousTime)) return false;
  const elapsed = currentTime - previousTime;
  return elapsed >= 0 && elapsed <= windowMs;
}

export function groupMessagesForReading(
  messages: readonly Pick<DisplayMessage, "id" | "msg_type" | "sender_id" | "actor" | "created_at">[],
  options: { windowMs?: number; nowMs?: number } = {},
): ReadingMessageGroupMeta[] {
  const windowMs = options.windowMs ?? MESSAGE_GROUP_WINDOW_MS;
  const result: ReadingMessageGroupMeta[] = [];
  let previousDayKey = "";
  let groupIndex = -1;

  for (let index = 0; index < messages.length; index += 1) {
    const message = messages[index];
    const previous = index > 0 ? messages[index - 1] : undefined;
    const dayKey = readingDayKey(message.created_at);
    const showDateDivider = Boolean(dayKey && dayKey !== previousDayKey);
    if (dayKey) previousDayKey = dayKey;
    const dateLabel = showDateDivider ? formatReadingDayLabel(message.created_at, options.nowMs) : "";
    const continued = !showDateDivider && canMergeMessageGroup(message, previous, windowMs);
    if (!continued) groupIndex += 1;

    result.push({
      id: message.id,
      continued,
      nextContinued: false,
      groupIndex,
      dayKey,
      dateLabel,
      showDateDivider,
    });
  }

  for (let index = 0; index < result.length - 1; index += 1) {
    result[index].nextContinued = result[index + 1].continued;
  }

  return result;
}

export function formatCodeLanguageLabel(language: string | null | undefined): string {
  const normalized = (language ?? "").trim().toLowerCase();
  if (!normalized) return "代码";
  return CODE_LANGUAGE_LABELS[normalized] ?? (language ?? "").trim();
}

export function sanitizeCodeCopyText(code: string): string {
  return code.replaceAll("\u0000", "").replace(/\r\n?/gu, "\n");
}

export function describeCodeBlockFoldHint(
  lineCount: number,
  expanded: boolean,
  threshold = LONG_CODE_FOLD_THRESHOLD,
): CodeBlockFoldHint {
  const safeLineCount = Number.isFinite(lineCount) ? Math.max(0, Math.floor(lineCount)) : 0;
  const safeThreshold = Number.isFinite(threshold) && threshold >= 1 ? Math.floor(threshold) : LONG_CODE_FOLD_THRESHOLD;
  const shouldFold = safeLineCount > safeThreshold;
  const summaryLabel = safeLineCount === 0
    ? "空代码块"
    : shouldFold
      ? `${safeLineCount} 行 · 较长已${expanded ? "展开" : "折叠"}`
      : `${safeLineCount} 行`;
  const toggleLabel = shouldFold
    ? expanded ? "收起代码" : `展开全部 ${safeLineCount} 行`
    : "";

  return {
    shouldFold,
    lineCount: safeLineCount,
    summaryLabel,
    toggleLabel,
    copyLabel: "复制代码",
    copiedLabel: "已复制",
    retryCopyLabel: "重试复制",
  };
}

export function isSafeMarkdownHref(raw: string | null | undefined): boolean {
  if (typeof raw !== "string") return false;
  const href = raw.trim();
  if (!href || WHITESPACE_PATTERN.test(href) || CONTROL_CHAR_PATTERN.test(href) || href.includes("\\")) {
    return false;
  }
  if (/^https?:\/\//iu.test(href)) {
    try {
      const url = new URL(href);
      return (url.protocol === "http:" || url.protocol === "https:") && Boolean(url.hostname);
    } catch {
      return false;
    }
  }
  if (URL_SCHEME_PATTERN.test(href) || href.startsWith("//")) return false;
  try {
    const url = new URL(href, "https://parlor.local");
    return url.protocol === "https:";
  } catch {
    return false;
  }
}

export function stripConsensusPrefix(content: string): string {
  return content.replace(CONSENSUS_PREFIX_PATTERN, "");
}

export function inferConclusionStatus(content: string): ConclusionStatus {
  const text = stripConsensusPrefix(content);
  if (/(?:已按计划完成|已通过验收|已完成并确认|任务已全部完成)/u.test(text)) {
    return "completed";
  }
  if (/(?:需要你拍板|等你拍板|请拍板|需要你决定|请你二选一)/u.test(text)) {
    return "needs_decision";
  }
  return "needs_review";
}

function summarizeFirstSentence(markdownBody: string, maxChars = 72): string {
  const candidate = markdownBody
    .split(/\r?\n/u)
    .map((line) => line.trim())
    .find((line) => line && !line.startsWith("```") && !/^[-*+]\s*$/u.test(line) && !/^\|[\s:|-]+\|$/u.test(line)) ?? "";
  const plain = candidate
    .replace(/^(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s*)/u, "")
    .replace(/`([^`]*)`/gu, "$1")
    .replace(/\*\*([^*]+)\*\*/gu, "$1")
    .replace(/\s+/gu, " ")
    .trim();
  if (!plain) return "";
  const sentenceEnd = plain.search(/[。！？!?]/u);
  const sentence = sentenceEnd >= 0 ? plain.slice(0, sentenceEnd + 1) : plain;
  const chars = [...sentence];
  return chars.length > maxChars ? `${chars.slice(0, maxChars).join("")}…` : sentence;
}

export function distillConclusionCard(
  content: string,
  explicitStatus?: ConclusionStatus,
): DistilledConclusion {
  const rawText = stripConsensusPrefix(content);
  const lines = rawText.split(/\r?\n/u);
  const headingMatch = lines[0]?.match(MARKDOWN_HEADING_PATTERN);
  const heading = headingMatch ? headingMatch[1].trim() : null;
  const body = headingMatch ? lines.slice(1).join("\n") : rawText;
  const status = explicitStatus ?? inferConclusionStatus(rawText);
  const meta = CONCLUSION_STATUS_META[status];

  return {
    status,
    statusLabel: meta.label,
    shortConfirmLabel: meta.shortConfirmLabel,
    statusTone: meta.tone,
    artifactLabel: conclusionKindLabel(rawText),
    heading,
    summary: summarizeFirstSentence(body || rawText),
    body,
    rawText,
  };
}

export function formatInspectorBadgeCount(value: number | string | null | undefined): string | null {
  if (typeof value === "number") {
    if (!Number.isFinite(value) || value <= 0) return null;
    const rounded = Math.floor(value);
    if (rounded <= 0) return null;
    return rounded > INSPECTOR_BADGE_CAP ? `${INSPECTOR_BADGE_CAP}+` : String(rounded);
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) return null;
    if (/^\d+$/u.test(trimmed)) {
      const numeric = Number(trimmed);
      if (!Number.isFinite(numeric) || numeric <= 0) return null;
      return numeric > INSPECTOR_BADGE_CAP ? `${INSPECTOR_BADGE_CAP}+` : String(numeric);
    }
    return trimmed;
  }
  return null;
}

export function summarizeInspectorTabs(input: InspectorTabHealthInput): InspectorTabHealthSummary {
  const pendingCount = Number.isFinite(input.pendingCount) ? Math.max(0, Math.floor(input.pendingCount)) : 0;
  let needsReviewCount = 0;
  let blockedCount = 0;
  let workingCount = 0;
  for (const row of input.assistantRows) {
    switch (row.workState) {
      case "needs_review":
        needsReviewCount += 1;
        break;
      case "blocked":
        blockedCount += 1;
        break;
      case "working":
        workingCount += 1;
        break;
      default: {
        const exhaustive: never = row.workState;
        void exhaustive;
      }
    }
  }
  const checklistReview = input.checklist && Number.isFinite(input.checklist.needsReview)
    ? Math.max(0, Math.floor(input.checklist.needsReview))
    : 0;
  const totalAttention = pendingCount + Math.max(needsReviewCount, checklistReview) + blockedCount;

  let tone: InspectorHealthTone = "quiet";
  let headline = "目前没有待处理事项";
  if (pendingCount > 0) {
    tone = "attn";
    headline = `${pendingCount} 件入房申请等你拍板`;
  } else if (needsReviewCount > 0) {
    tone = "attn";
    headline = `${needsReviewCount} 位助手等你验收`;
  } else if (blockedCount > 0) {
    tone = "attn";
    headline = `${blockedCount} 位助手需要你拍板`;
  } else if (checklistReview > 0) {
    tone = "attn";
    headline = `${checklistReview} 项核对内容等你验收`;
  } else if (workingCount > 0) {
    tone = "working";
    headline = `${workingCount} 位助手正在推进中`;
  }

  const badges: Partial<Record<InspectorTabKey, string>> = {};
  const rawCounts = input.counts ?? {};
  const tabKeys: readonly InspectorTabKey[] = ["members", "invite", "rules", "activity", "tasks", "knowledge"];
  for (const key of tabKeys) {
    const formatted = formatInspectorBadgeCount(rawCounts[key]);
    if (formatted !== null) badges[key] = formatted;
  }

  return {
    totalAttention,
    pendingCount,
    needsReviewCount,
    blockedCount,
    workingCount,
    hasAttention: totalAttention > 0,
    headline,
    tone,
    badges,
  };
}
