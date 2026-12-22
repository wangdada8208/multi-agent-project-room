import {
  isPrototypeKey,
  safeNumericOwnGet,
  safeOwnGet,
  safeParseTimestampMs,
} from "../../domain/onboardingOverlaysAndHooksGuards";
import type { HouseRuleDecision, HouseRules, RoomTemplateInfo } from "../api";
import type { RoutineCadence, RoutineMode } from "../api/routines";
import { isPreviewableTextFile } from "./artifacts";

export type TemplateArchetype =
  | "code_review"
  | "brainstorm"
  | "debate"
  | "dev_team"
  | "custom"
  | "blank";

export type ActivityTimeBucket = "today" | "yesterday" | "earlier" | "undated";

export interface ActivityDayGroup<T> {
  bucket: ActivityTimeBucket;
  label: string;
  items: T[];
}

export interface CleanRuleOverrideInput {
  scopes: Record<string, HouseRuleDecision>;
  notes: readonly string[];
  teamConfigMarkdown: string;
  defaultMaxRounds?: number;
}

export interface CleanRuleOverrides {
  house_rules: HouseRules;
  team_config_markdown: string;
  default_max_rounds?: number;
}

const WEEKDAY_LABELS: Record<number, string> = {
  0: "周日",
  1: "周一",
  2: "周二",
  3: "周三",
  4: "周四",
  5: "周五",
  6: "周六",
  7: "周日",
};

const ACTIVITY_BUCKET_ORDER: readonly ActivityTimeBucket[] = [
  "today",
  "yesterday",
  "earlier",
  "undated",
];

const ACTIVITY_BUCKET_LABELS: Record<ActivityTimeBucket, string> = {
  today: "今天",
  yesterday: "昨天",
  earlier: "更早",
  undated: "时间未记录",
};

export const MIN_ROOM_ROUNDS = 1;
export const MAX_ROOM_ROUNDS = 64;
export const DEFAULT_MAX_ROUTINES = 4;

/** 将模板或规则文本中的工程黑话替换为普通人易懂的说法。 */
export function plainTemplateText(value: string): string {
  return value
    .replace(/\s*\bAgents?\b\s*/giu, "助手")
    .replace(/\s*\bXMTP\b\s*/giu, "加密聊天")
    .replace(/\s*\bHub\b\s*/giu, "服务中心")
    .replace(/\s*\bscopes?\b\s*/giu, "权限")
    .replace(/\s*\bE2EE\b\s*/giu, "端到端加密")
    .replace(/\s*\bwebhooks?\b\s*/giu, "自动通知")
    .trim();
}

export function resolveTemplateArchetype(
  template: Pick<RoomTemplateInfo, "key" | "name"> | null,
): TemplateArchetype {
  if (!template) return "blank";
  const normalized = `${template.key} ${template.name}`.toLowerCase();
  if (normalized.includes("code_review") || normalized.includes("review") || normalized.includes("评审")) {
    return "code_review";
  }
  if (normalized.includes("brainstorm") || normalized.includes("头脑") || normalized.includes("创意")) {
    return "brainstorm";
  }
  if (normalized.includes("debate") || normalized.includes("辩论")) {
    return "debate";
  }
  if (normalized.includes("dev_team") || normalized.includes("开发") || normalized.includes("架构")) {
    return "dev_team";
  }
  return "custom";
}

export function templateRoomPlaceholder(
  template: Pick<RoomTemplateInfo, "key" | "name"> | null,
): string {
  switch (resolveTemplateArchetype(template)) {
    case "code_review":
      return "本周代码评审";
    case "brainstorm":
      return "新功能头脑风暴";
    case "debate":
      return "方案利弊讨论";
    case "dev_team":
      return "本周开发协作";
    case "custom":
    case "blank":
      return "给这个讨论起个名字";
  }
}

export function templatePlainDescription(
  template: Pick<RoomTemplateInfo, "key" | "name" | "description">,
): string {
  switch (resolveTemplateArchetype(template)) {
    case "code_review":
      return "几位助手一起检查代码并提出改进建议";
    case "brainstorm":
      return "几位助手从不同角度出主意，帮你打开思路";
    case "debate":
      return "几位助手分别说明利弊，帮你看清取舍";
    case "dev_team":
      return "几位助手分工协作，陪你推进开发任务";
    case "custom":
    case "blank":
      return plainTemplateText(template.description || "预置分工，适合快速开始");
  }
}

export function templateBadgeLabel(
  template: Pick<RoomTemplateInfo, "key" | "name"> | null,
): string {
  switch (resolveTemplateArchetype(template)) {
    case "code_review":
      return "代码把关";
    case "brainstorm":
      return "灵感共创";
    case "debate":
      return "取舍评估";
    case "dev_team":
      return "开发协作";
    case "custom":
      return "定制模板";
    case "blank":
      return "自由开聊";
  }
}

export function formatHumanRoleName(name: string): string {
  const cleaned = name
    .replace(/\s*\([^)]*\)/gu, "")
    .replace(/(?:\s+[A-Za-z][A-Za-z-]*)+$/u, "")
    .trim();
  return plainTemplateText(cleaned || name);
}

function ensureSentenceEnding(value: string): string {
  const cleaned = plainTemplateText(value);
  if (!cleaned) return "";
  return /[。！？.!?]$/u.test(cleaned) ? cleaned : `${cleaned}。`;
}

export function formatHumanTemplateNote(note: string): string {
  if (note.includes("gmail.send") && note.includes("cannot")) return "不会替你对外发邮件。";
  if (note.includes("gmail.send") && note.includes("ask")) return "要发邮件前，会先问你。";
  if (note.includes("默认 ask") || note.includes("默认ask")) return "助手要查看或使用你的其他账号前，都会先问你。";
  if (note.includes("三轮无法达成共识")) return "讨论三轮后仍没有结论时，会交给你决定。";
  return ensureSentenceEnding(note);
}

export function buildTemplateRuleHighlights(input: {
  description?: string | null;
  roleNames: readonly string[];
  scopeEntries: readonly (readonly [string, string])[];
  noteCount: number;
  maxRounds?: number;
}): string[] {
  const summaries: string[] = [];
  if (input.description?.trim()) {
    const cleaned = ensureSentenceEnding(input.description);
    if (cleaned) summaries.push(cleaned);
  } else {
    const names = input.roleNames.map((role) => formatHumanRoleName(role)).filter(Boolean).slice(0, 3);
    if (names.length === 1) summaries.push(`这个模板会安排${names[0]}帮你处理房间事务。`);
    if (names.length > 1) summaries.push(`这个模板会安排${names.join("、")}一起协作。`);
  }

  if (input.scopeEntries.some(([, decision]) => decision === "ask")) {
    summaries.push("助手要查看或使用你的其他账号前，都会先问你。");
  }

  const gmailDecision = input.scopeEntries.find(([scope]) => scope === "gmail.send")?.[1];
  if (gmailDecision === "cannot") summaries.push("不会替你对外发邮件。");
  if (gmailDecision === "ask") summaries.push("要发邮件前，也必须先问你。");

  if (summaries.length < 3 && input.noteCount > 0) {
    summaries.push(`还附带 ${input.noteCount} 条房间建议，可在详情中查看。`);
  }
  if (summaries.length < 3 && input.maxRounds !== undefined && Number.isFinite(input.maxRounds)) {
    summaries.push(`讨论最多进行 ${input.maxRounds} 轮，避免一直停不下来。`);
  }
  return summaries.slice(0, 3);
}

export function clampRoomRounds(raw: string | number | undefined | null): number | undefined {
  if (raw === undefined || raw === null || raw === "") return undefined;
  const numeric = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(numeric)) return undefined;
  return Math.min(MAX_ROOM_ROUNDS, Math.max(MIN_ROOM_ROUNDS, Math.round(numeric)));
}

export function buildCleanRuleOverrides(input: CleanRuleOverrideInput): CleanRuleOverrides {
  const normalizedScopes: Record<string, HouseRuleDecision> = Object.create(null) as Record<string, HouseRuleDecision>;
  for (const [rawKey, decision] of Object.entries(input.scopes)) {
    const key = rawKey.trim().toLowerCase();
    if (isPrototypeKey(key)) continue;
    if (!key) continue;
    normalizedScopes[key] = decision;
  }
  const rounds = clampRoomRounds(input.defaultMaxRounds);
  return {
    house_rules: {
      scopes: { ...normalizedScopes },
      notes: input.notes.map((note) => note.trim()).filter(Boolean),
    },
    team_config_markdown: input.teamConfigMarkdown,
    ...(rounds !== undefined ? { default_max_rounds: rounds } : {}),
  };
}

export function moveTemplateRadioIndex(
  currentIndex: number,
  totalOptions: number,
  key: string,
): number | null {
  if (totalOptions <= 0) return null;
  const clampedCurrent = Math.max(0, Math.min(totalOptions - 1, currentIndex));
  switch (key) {
    case "ArrowRight":
    case "ArrowDown":
      return Math.min(totalOptions - 1, clampedCurrent + 1);
    case "ArrowLeft":
    case "ArrowUp":
      return Math.max(0, clampedCurrent - 1);
    case "Home":
      return 0;
    case "End":
      return totalOptions - 1;
    default:
      return null;
  }
}

function formatChineseClockHour(rawHour: number): string {
  const hour = Math.max(0, Math.min(23, Math.round(Number.isFinite(rawHour) ? rawHour : 0)));
  if (hour === 0) return "凌晨 0 点";
  if (hour < 6) return `凌晨 ${hour} 点`;
  if (hour < 12) return `早上 ${hour} 点`;
  if (hour === 12) return "中午 12 点";
  if (hour < 18) return `下午 ${hour - 12} 点`;
  return `晚上 ${hour - 12} 点`;
}

export function formatRoutineCadencePlain(cadence: RoutineCadence): string {
  switch (cadence.kind) {
    case "daily":
      return `每天${formatChineseClockHour(cadence.hour)}`;
    case "weekdays":
      return `工作日${formatChineseClockHour(cadence.hour)}`;
    case "weekly": {
      if (safeNumericOwnGet(WEEKDAY_LABELS, cadence.weekday) === undefined) {
        return `每周${formatChineseClockHour(cadence.hour)}`;
      }
      const weekday = WEEKDAY_LABELS[cadence.weekday] ?? "每周";
      const prefix = weekday.startsWith("周") ? `每${weekday}` : weekday;
      return `${prefix}${formatChineseClockHour(cadence.hour)}`;
    }
    case "interval_hours": {
      const hours = Math.max(1, Math.round(Number.isFinite(cadence.interval_hours) ? cadence.interval_hours : 1));
      return `每 ${hours} 小时看看有没有新动静`;
    }
  }
}

export function formatRoutineHourHint(hourText: string, cadence: RoutineCadence): string {
  if (cadence.kind === "interval_hours") {
    return formatRoutineCadencePlain(cadence);
  }
  const trimmed = hourText.trim();
  if (!trimmed) return formatRoutineCadencePlain(cadence);
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed)) return formatRoutineCadencePlain(cadence);
  const clamped = Math.max(0, Math.min(23, Math.round(parsed)));
  return formatRoutineCadencePlain({ ...cadence, hour: clamped });
}

export function routineModeCopy(mode: RoutineMode): { title: string; hint: string } {
  if (mode === "monitor") {
    return { title: "有变化才提醒", hint: "安静巡查，只在出现新动静时叫你" };
  }
  return { title: "到点就做", hint: "按安排直接汇总结果放到房间里" };
}

export function routineQuotaSummary(input: {
  currentCount: number;
  maxAllowed?: number;
}): { used: number; remaining: number; limit: number; full: boolean; label: string } {
  const limit = Math.max(1, Math.round(Number.isFinite(input.maxAllowed) ? Number(input.maxAllowed) : DEFAULT_MAX_ROUTINES));
  const used = Math.max(0, Math.round(Number.isFinite(input.currentCount) ? input.currentCount : 0));
  const remaining = Math.max(0, limit - used);
  const full = used >= limit;
  const label = full ? `已设满 ${limit}/${limit} 条` : `已设 ${used}/${limit} 条 · 还能加 ${remaining} 条`;
  return { used, remaining, limit, full, label };
}

export function describeRoutineEmptyState(input: {
  isOwner: boolean;
  assistantCount: number;
}): { text: string; nextStep: string; canCreate: boolean } {
  if (!input.isOwner) {
    return {
      text: "房主还没有安排定时帮忙。",
      nextStep: "设好后会在这里展示每次运行状态。",
      canCreate: false,
    };
  }
  if (input.assistantCount <= 0) {
    return {
      text: "还没有安排。选一个模板，创建第一次定时帮忙。",
      nextStep: "先接入一位助手，就能把它保存为自动例程。",
      canCreate: false,
    };
  }
  return {
    text: "还没有安排。选一个模板，创建第一次定时帮忙。",
    nextStep: "选好模板与时间后点下方按钮即可生效。",
    canCreate: true,
  };
}

export function sortRoutinesForDisplay<T extends { enabled: boolean; name: string; id: string }>(
  items: readonly T[],
): T[] {
  return [...items].sort((a, b) => {
    const aActive = a.enabled !== false ? 0 : 1;
    const bActive = b.enabled !== false ? 0 : 1;
    if (aActive !== bActive) return aActive - bActive;
    const byName = a.name.localeCompare(b.name, "zh-Hans-CN");
    if (byName !== 0) return byName;
    return a.id.localeCompare(b.id);
  });
}

export function formatFileByteSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function summarizeRoomFiles(
  files: readonly { filename: string; size: number }[],
): { count: number; totalSizeLabel: string; previewableCount: number; summaryText: string } {
  let totalBytes = 0;
  let previewableCount = 0;
  for (const file of files) {
    if (Number.isFinite(file.size) && file.size > 0) totalBytes += file.size;
    if (isPreviewableTextFile(file.filename, file.size)) previewableCount += 1;
  }
  const count = files.length;
  const totalSizeLabel = formatFileByteSize(totalBytes);
  const summaryText = count === 0
    ? "暂无共享文件"
    : previewableCount > 0
      ? `共 ${count} 个文件 · ${totalSizeLabel} · ${previewableCount} 个可预览`
      : `共 ${count} 个文件 · ${totalSizeLabel}`;
  return { count, totalSizeLabel, previewableCount, summaryText };
}

export function encryptedFilesTrustCopy(count: number): {
  badge: string;
  headline: string;
  detail: string;
} {
  const safeCount = Math.max(0, Math.round(Number.isFinite(count) ? count : 0));
  return {
    badge: "仅在房内设备解密",
    headline: safeCount > 0 ? `已收到 ${safeCount} 个加密附件` : "端到端加密保存",
    detail: "文件仅在房内设备解密，平台不会保存明文内容。",
  };
}

function startOfLocalDayMs(timestampMs: number): number {
  const date = new Date(timestampMs);
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

export function classifyActivityBucket(
  iso: string | null | undefined,
  nowMs: number = Date.now(),
): ActivityTimeBucket {
  if (!iso) return "undated";
  const parsed = safeParseTimestampMs(iso) ?? NaN;
  if (!Number.isFinite(parsed) || !Number.isFinite(nowMs)) return "undated";
  const todayStart = startOfLocalDayMs(nowMs);
  const itemStart = startOfLocalDayMs(parsed);
  if (itemStart >= todayStart) return "today";
  if (itemStart >= todayStart - 86_400_000) return "yesterday";
  return "earlier";
}

export function activityBucketLabel(bucket: ActivityTimeBucket): string {
  return safeOwnGet(ACTIVITY_BUCKET_LABELS, bucket) ?? ACTIVITY_BUCKET_LABELS.undated;
}

export function groupActivityByDay<T extends { created_at: string | null }>(
  items: readonly T[],
  nowMs: number = Date.now(),
): ActivityDayGroup<T>[] {
  const grouped = new Map<ActivityTimeBucket, T[]>();
  for (const item of items) {
    const bucket = classifyActivityBucket(item.created_at, nowMs);
    const list = grouped.get(bucket);
    if (list) {
      list.push(item);
    } else {
      grouped.set(bucket, [item]);
    }
  }
  const result: ActivityDayGroup<T>[] = [];
  for (const bucket of ACTIVITY_BUCKET_ORDER) {
    const bucketItems = grouped.get(bucket);
    if (bucketItems && bucketItems.length > 0) {
      result.push({
        bucket,
        label: activityBucketLabel(bucket),
        items: bucketItems,
      });
    }
  }
  return result;
}

export function countActiveActivityFilters(filters: {
  actor: string;
  app: string;
  kind: string;
  status: string;
  since: string;
}): number {
  let count = 0;
  if (filters.actor.trim()) count += 1;
  if (filters.app.trim()) count += 1;
  if (filters.kind.trim()) count += 1;
  if (filters.status.trim()) count += 1;
  if (filters.since.trim()) count += 1;
  return count;
}
