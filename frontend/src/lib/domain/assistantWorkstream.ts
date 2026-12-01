import { apiFetch } from "../api";

export const ASSISTANT_WORKSTREAM_STATES = ["blocked", "review", "working", "idle"] as const;
export type AssistantWorkstreamState = typeof ASSISTANT_WORKSTREAM_STATES[number];

export const ASSISTANT_WORKSTREAM_PHASES = [
  "analyzing",
  "editing",
  "testing",
  "awaiting_review",
  "blocked_input",
  "idle",
] as const;
export type AssistantWorkstreamPhase = typeof ASSISTANT_WORKSTREAM_PHASES[number];

export const ASSISTANT_WORKSTREAM_ARTIFACT_KINDS = [
  "checklist_item",
  "encrypted_attachment",
  "link_meta",
] as const;
export type AssistantWorkstreamArtifactKind = typeof ASSISTANT_WORKSTREAM_ARTIFACT_KINDS[number];

export interface AssistantWorkstreamArtifact {
  kind: AssistantWorkstreamArtifactKind;
  id: string;
  label: string;
}

export interface AssistantWorkstreamTask {
  id: string;
  status: string;
  title: null;
}

export interface AssistantWorkstream {
  seatId: string;
  seatName: string;
  workState: AssistantWorkstreamState;
  phaseCode: AssistantWorkstreamPhase | null;
  currentAction: string | null;
  nextStep: string | null;
  blockerHint: string | null;
  artifactRef: AssistantWorkstreamArtifact | null;
  activeTask: AssistantWorkstreamTask | null;
  updatedAt: string | null;
  collapsedHeartbeats: number;
}

export interface AssistantWorkstreamFeed {
  roomId: string;
  workstreams: AssistantWorkstream[];
  count: number;
}

export type AssistantWorkstreamImportance = "needs_you" | "in_motion" | "resting";

export interface AssistantWorkstreamGroups {
  needsYou: AssistantWorkstream[];
  inMotion: AssistantWorkstream[];
  resting: AssistantWorkstream[];
}

export interface AssistantWorkstreamLaneView {
  seatId: string;
  seatName: string;
  workState: AssistantWorkstreamState;
  importance: AssistantWorkstreamImportance;
  stateLabel: string;
  phaseLabel: string;
  currentActionText: string;
  nextStepText: string;
  blockedHelpText: string | null;
  collapsedText: string | null;
  relativeUpdatedAt: string;
  ctaLabel: string;
  artifactLabel: string | null;
  updatedAt: string | null;
}

const METADATA_ERROR = "invalid assistant workstream metadata";
const MAX_ROOM_ID_CHARS = 96;
const MAX_SEAT_NAME_CHARS = 128;
const MAX_ARTIFACT_LABEL_CHARS = 80;
const MAX_TEXT_CHARS = 120;
const MAX_STATUS_CHARS = 40;
const SAFE_IDENTIFIER = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/u;
const CONTROL_OR_BIDI = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const JWT_LIKE = /eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/u;
const BEARER_LIKE = /\bbearer\s+[A-Za-z0-9_\-.]{8,}/iu;
const API_KEY_LIKE = /\b(?:sk|pk|token|api|key)[-_][A-Za-z0-9_\-]{8,}\b/iu;
const HELPER_SECRET_LIKE = /\b(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/iu;
const PRIVATE_KEY_LIKE = /-----BEGIN [A-Z0-9_ \-]*PRIVATE KEY-----/iu;
const CAPABILITY_TOKEN_LIKE = /\b[A-Za-z0-9_-]{40,128}\b/u;

function invalid(): never {
  throw new Error(METADATA_ERROR);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function rejectUnknownKeys(record: Record<string, unknown>, allowed: readonly string[]): void {
  for (const key of Object.keys(record)) {
    if (!allowed.includes(key)) invalid();
  }
}

function looksSecretLike(text: string): boolean {
  if (
    JWT_LIKE.test(text)
    || BEARER_LIKE.test(text)
    || API_KEY_LIKE.test(text)
    || HELPER_SECRET_LIKE.test(text)
    || PRIVATE_KEY_LIKE.test(text)
  ) return true;
  for (const match of text.matchAll(new RegExp(CAPABILITY_TOKEN_LIKE, "gu"))) {
    const candidate = match[0];
    const upper = /[A-Z]/u.test(candidate);
    const lower = /[a-z]/u.test(candidate);
    const digit = /\d/u.test(candidate);
    if ([upper, lower, digit].filter(Boolean).length >= 2) return true;
  }
  return false;
}

function cleanVisibleText(value: unknown, maxLength: number): string {
  if (typeof value !== "string") invalid();
  if (CONTROL_OR_BIDI.test(value)) invalid();
  const cleaned = value.replace(/\s+/gu, " ").trim();
  if (!cleaned || [...cleaned].length > maxLength || looksSecretLike(cleaned)) invalid();
  return cleaned;
}

function cleanOptionalText(value: unknown, maxLength: number): string | null {
  if (value === null || value === undefined) return null;
  return cleanVisibleText(value, maxLength);
}

function cleanIdentifier(value: unknown): string {
  if (typeof value !== "string" || !SAFE_IDENTIFIER.test(value)) invalid();
  return value;
}

function cleanRoomId(value: unknown): string {
  return cleanVisibleText(value, MAX_ROOM_ID_CHARS);
}

function cleanEnum<T extends string>(value: unknown, allowed: readonly T[]): T {
  const match = allowed.find((candidate) => candidate === value);
  if (match === undefined) invalid();
  return match;
}

function cleanTimestamp(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value !== "string" || !Number.isFinite(Date.parse(value))) invalid();
  return value;
}

function cleanNonNegativeInteger(value: unknown): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 0) invalid();
  return value;
}

function parseArtifact(value: unknown): AssistantWorkstreamArtifact | null {
  if (value === null || value === undefined) return null;
  if (!isRecord(value)) invalid();
  rejectUnknownKeys(value, ["kind", "id", "label"]);
  return {
    kind: cleanEnum(value.kind, ASSISTANT_WORKSTREAM_ARTIFACT_KINDS),
    id: cleanIdentifier(value.id),
    label: cleanVisibleText(value.label, MAX_ARTIFACT_LABEL_CHARS),
  };
}

function parseActiveTask(value: unknown): AssistantWorkstreamTask | null {
  if (value === null || value === undefined) return null;
  if (!isRecord(value)) invalid();
  rejectUnknownKeys(value, ["id", "status", "title"]);
  if (value.title !== null) invalid();
  return {
    id: cleanIdentifier(value.id),
    status: cleanVisibleText(value.status, MAX_STATUS_CHARS),
    title: null,
  };
}

export function parseAssistantWorkstream(value: unknown): AssistantWorkstream {
  if (!isRecord(value)) invalid();
  rejectUnknownKeys(value, [
    "seat_id",
    "seat_name",
    "work_state",
    "phase_code",
    "current_action",
    "next_step",
    "blocker_hint",
    "artifact_ref",
    "active_task",
    "updated_at",
    "collapsed_heartbeats",
  ]);
  const phase = value.phase_code === null || value.phase_code === undefined
    ? null
    : cleanEnum(value.phase_code, ASSISTANT_WORKSTREAM_PHASES);
  return {
    seatId: cleanIdentifier(value.seat_id),
    seatName: cleanVisibleText(value.seat_name, MAX_SEAT_NAME_CHARS),
    workState: cleanEnum(value.work_state, ASSISTANT_WORKSTREAM_STATES),
    phaseCode: phase,
    currentAction: cleanOptionalText(value.current_action, MAX_TEXT_CHARS),
    nextStep: cleanOptionalText(value.next_step, MAX_TEXT_CHARS),
    blockerHint: cleanOptionalText(value.blocker_hint, MAX_TEXT_CHARS),
    artifactRef: parseArtifact(value.artifact_ref),
    activeTask: parseActiveTask(value.active_task),
    updatedAt: cleanTimestamp(value.updated_at),
    collapsedHeartbeats: cleanNonNegativeInteger(value.collapsed_heartbeats),
  };
}

export function parseAssistantWorkstreamFeed(value: unknown): AssistantWorkstreamFeed {
  if (!isRecord(value)) invalid();
  rejectUnknownKeys(value, ["room_id", "workstreams", "count"]);
  if (!Array.isArray(value.workstreams)) invalid();
  const workstreams = value.workstreams.map((row) => parseAssistantWorkstream(row));
  const count = cleanNonNegativeInteger(value.count);
  if (count !== workstreams.length) invalid();
  return {
    roomId: cleanRoomId(value.room_id),
    workstreams,
    count,
  };
}

export async function listAssistantWorkstreams(roomId: string): Promise<AssistantWorkstreamFeed | null> {
  const response = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/workstreams`, { cache: "no-store" });
  if (response.status === 403 || response.status === 404) return null;
  if (!response.ok) throw new Error("assistant workstreams unavailable");
  return parseAssistantWorkstreamFeed(await response.json());
}

const stateCopy = {
  blocked: {
    label: "卡住了",
    cta: "去帮忙",
    fallbackAction: "正在等你补一句",
    fallbackNext: "补一句关键信息，它就能继续",
  },
  review: {
    label: "待验收",
    cta: "去验收",
    fallbackAction: "结果已经放好",
    fallbackNext: "点这里去验收",
  },
  working: {
    label: "正在干活",
    cta: "看进展",
    fallbackAction: "正在推进手头任务",
    fallbackNext: "有新进展会及时更新",
  },
  idle: {
    label: "在休息",
    cta: "知道了",
    fallbackAction: "暂时没有任务",
    fallbackNext: "有新任务会出现在这里",
  },
} satisfies Record<AssistantWorkstreamState, {
  label: string;
  cta: string;
  fallbackAction: string;
  fallbackNext: string;
}>;

const phaseCopy = {
  analyzing: { label: "在想清楚", fallbackAction: "正在理清要做什么", fallbackNext: "想清楚后继续" },
  editing: { label: "在改东西", fallbackAction: "正在修改内容", fallbackNext: "改完先自己检查" },
  testing: { label: "在检查", fallbackAction: "正在检查结果", fallbackNext: "检查完告诉你" },
  awaiting_review: { label: "等你验收", fallbackAction: "结果已经放好", fallbackNext: "点这里去验收" },
  blocked_input: { label: "需要你补一句", fallbackAction: "差一句关键说明", fallbackNext: "补一句关键信息，它就能继续" },
  idle: { label: "在休息", fallbackAction: "暂时没有任务", fallbackNext: "有新任务会出现在这里" },
} satisfies Record<AssistantWorkstreamPhase, {
  label: string;
  fallbackAction: string;
  fallbackNext: string;
}>;

export function workstreamImportance(workState: AssistantWorkstreamState): AssistantWorkstreamImportance {
  if (workState === "blocked" || workState === "review") return "needs_you";
  if (workState === "working") return "in_motion";
  return "resting";
}

const statePriority: Record<AssistantWorkstreamState, number> = {
  blocked: 0,
  review: 1,
  working: 2,
  idle: 3,
};

function updatedMs(row: Pick<AssistantWorkstream, "updatedAt">): number {
  if (!row.updatedAt) return 0;
  const parsed = Date.parse(row.updatedAt);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function sortAssistantWorkstreams(rows: readonly AssistantWorkstream[]): AssistantWorkstream[] {
  return [...rows].sort((left, right) =>
    statePriority[left.workState] - statePriority[right.workState]
    || updatedMs(right) - updatedMs(left)
    || left.seatName.localeCompare(right.seatName, "zh-CN")
    || left.seatId.localeCompare(right.seatId));
}

export function groupAssistantWorkstreams(rows: readonly AssistantWorkstream[]): AssistantWorkstreamGroups {
  const groups: AssistantWorkstreamGroups = { needsYou: [], inMotion: [], resting: [] };
  for (const row of sortAssistantWorkstreams(rows)) {
    const importance = workstreamImportance(row.workState);
    if (importance === "needs_you") groups.needsYou.push(row);
    else if (importance === "in_motion") groups.inMotion.push(row);
    else groups.resting.push(row);
  }
  return groups;
}

export function workstreamOverviewText(rows: readonly AssistantWorkstream[]): string {
  const counts: Record<AssistantWorkstreamState, number> = { blocked: 0, review: 0, working: 0, idle: 0 };
  for (const row of rows) counts[row.workState] += 1;
  const parts = [
    counts.blocked ? `${counts.blocked} 位卡住` : "",
    counts.review ? `${counts.review} 项待验收` : "",
    counts.working ? `${counts.working} 位正在干活` : "",
  ].filter(Boolean);
  if (parts.length) return parts.join(" · ");
  return counts.idle ? `${counts.idle} 位在休息` : "还没有助手工作";
}

export function formatWorkstreamRelativeTime(updatedAt: string | null, nowMs = Date.now()): string {
  if (!updatedAt) return "时间待同步";
  const updated = Date.parse(updatedAt);
  if (!Number.isFinite(updated) || !Number.isFinite(nowMs)) return "时间待同步";
  const diff = nowMs - updated;
  if (diff < 45_000) return "刚刚";
  const minutes = Math.floor(diff / 60_000);
  if (minutes < 60) return `${Math.max(1, minutes)} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days} 天前`;
  const date = new Date(updated);
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

export function assistantWorkstreamLaneView(row: AssistantWorkstream, nowMs = Date.now()): AssistantWorkstreamLaneView {
  const state = stateCopy[row.workState];
  const phase = row.phaseCode ? phaseCopy[row.phaseCode] : null;
  const reviewArtifactTarget = row.workState === "review" && row.artifactRef
    ? `验收「${row.artifactRef.label}」`
    : null;
  const blockedHelpText = row.workState === "blocked"
    ? `怎么处理：${row.blockerHint ?? row.nextStep ?? phase?.fallbackNext ?? state.fallbackNext}`
    : null;
  return {
    seatId: row.seatId,
    seatName: row.seatName,
    workState: row.workState,
    importance: workstreamImportance(row.workState),
    stateLabel: state.label,
    phaseLabel: phase?.label ?? state.label,
    currentActionText: row.currentAction ?? phase?.fallbackAction ?? state.fallbackAction,
    nextStepText: row.nextStep ?? reviewArtifactTarget ?? phase?.fallbackNext ?? state.fallbackNext,
    blockedHelpText,
    collapsedText: row.collapsedHeartbeats > 1 ? `已合并 ${row.collapsedHeartbeats} 条同类进度` : null,
    relativeUpdatedAt: formatWorkstreamRelativeTime(row.updatedAt, nowMs),
    ctaLabel: state.cta,
    artifactLabel: row.artifactRef?.label ?? null,
    updatedAt: row.updatedAt,
  };
}

export function rhythmStripLanes(rows: readonly AssistantWorkstream[]): AssistantWorkstream[] {
  return sortAssistantWorkstreams(rows).filter((row) => row.workState !== "idle");
}
