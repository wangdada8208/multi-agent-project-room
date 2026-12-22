import type { ActivityItem } from "../../hubContracts.generated";
import { clampSafeInt, compareTextStable, normalizeSafeTimestampMs, safeRecordLookup, safeStringField, stripControlAndZeroWidthChars } from "../../domain/coreDomainAndClientGuards";

export type AssistantHubState = "working" | "blocked" | "needs_review" | "paused" | "idle";

export interface AssistantHubCounts {
  total: number;
  working: number;
  blocked: number;
  needs_review: number;
  idle: number;
  paused: number;
  attention: number;
  uniqueRoomCount: number;
}

export interface AssistantOnboardingStep {
  id: "download" | "pair" | "mention";
  number: 1 | 2 | 3;
  title: string;
  description: string;
  state: "done" | "current" | "upcoming";
}

export interface FleetPauseActionCopy {
  action: "pause" | "resume";
  label: "暂停" | "恢复";
  pendingLabel: "暂停中…" | "恢复中…";
  ariaVerb: "暂停" | "恢复";
  errorMessage: string;
}

export const ASSISTANT_HUB_STATE_ORDER: readonly AssistantHubState[] = [
  "blocked",
  "needs_review",
  "working",
  "idle",
  "paused",
];

const ENGINEERING_JARGON_PATTERN = /\b(?:xmtp|mcp|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b|0x[0-9a-fA-F]{4,}|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}/i;

const ACTIVITY_KIND_FALLBACK_COPY: Readonly<Record<string, string>> = {
  "task.completed": "已完成最近一轮任务","task_completed": "已完成最近一轮任务","run.completed": "已完成最近一轮任务",
  "task.started": "已开始处理当前任务","task_started": "已开始处理当前任务","run.started": "已开始处理当前任务",
  "approval.requested": "有事项正在等你确认","approval_requested": "有事项正在等你确认",
  "decision.requested": "有选择正在等你拍板","decision_requested": "有选择正在等你拍板",
  "task.failed": "遇到问题，等你帮忙看一眼","task_failed": "遇到问题，等你帮忙看一眼","run.failed": "遇到问题，等你帮忙看一眼",
  "message.sent": "刚在房间里回复过消息","message_sent": "刚在房间里回复过消息",
};
const ACTIVITY_STATUS_FALLBACK_COPY: Readonly<Record<string, string>> = {
  completed: "已完成最近一轮任务",succeeded: "已完成最近一轮任务",done: "已完成最近一轮任务",
  needs_review: "做完了，等你验收",blocked: "卡住了，等你确认下一步",waiting: "等待你确认下一步",
  failed: "上次尝试未完成，进房间查看",working: "正在房间里推进任务",running: "正在房间里推进任务",paused: "已暂停，恢复后会继续",
};

const MAX_OUTCOME_SUMMARY_LENGTH = 52;
export function hasEngineeringJargon(text: string): boolean {
  return ENGINEERING_JARGON_PATTERN.test(text);
}
export function sanitizePlainSummary(raw: string | null | undefined, maxLength = MAX_OUTCOME_SUMMARY_LENGTH): string | null {
  if (typeof raw !== "string") return null;
  maxLength = clampSafeInt(maxLength, 0, 500, MAX_OUTCOME_SUMMARY_LENGTH);
  const normalized = stripControlAndZeroWidthChars(raw).replace(/\s+/g, " ").trim();
  if (!normalized || hasEngineeringJargon(normalized)) return null;
  if (normalized.length <= maxLength) return normalized;
  if (maxLength <= 1) return normalized.slice(0, Math.max(0, maxLength));
  return `${normalized.slice(0, maxLength - 1).trimEnd()}…`;
}
const parseTimestamp = (v: string | null | undefined) => normalizeSafeTimestampMs(v) ?? -1;
function activityMatchesSeat(item: ActivityItem, seat: { seat_id: string; agent_user_id?: string | null }): boolean {
  const candidates = new Set([seat.seat_id, seat.agent_user_id].filter(Boolean));
  return Boolean((item.actor_id && candidates.has(item.actor_id)) || (item.subject_id && candidates.has(item.subject_id)) || (item.reported_by && candidates.has(item.reported_by)),);
}
export function extractLatestOutcomeSummary(seat: { seat_id: string; agent_user_id?: string | null }, items: readonly ActivityItem[] | null | undefined): string | null {
  if (!items || items.length === 0) return null;
  let best: ActivityItem | null = null; let bestTime = -1; let bestSeq = -1;
  for (const item of items) {
    if (!activityMatchesSeat(item, seat)) continue;
    const itemTime = parseTimestamp(item.created_at);
    const itemSeq = typeof item.stream_seq === "number" && Number.isFinite(item.stream_seq) ? item.stream_seq : -1;
    if (!best || itemTime > bestTime || (itemTime === bestTime && itemSeq > bestSeq)) { best = item; bestTime = itemTime; bestSeq = itemSeq; }
    else if (itemTime === bestTime && itemSeq === bestSeq && tb(item, best)) best = item;
  }
  if (!best) return null;
  const sanitizedTitle = sanitizePlainSummary(best.title); if (sanitizedTitle) return sanitizedTitle;
  const byKind = ACTIVITY_KIND_FALLBACK_COPY[best.kind.trim().toLowerCase()]; if (ok(ACTIVITY_KIND_FALLBACK_COPY, best.kind)) return byKind;
  if (best.status) { const byStatus = ACTIVITY_STATUS_FALLBACK_COPY[best.status.trim().toLowerCase()]; if (ok(ACTIVITY_STATUS_FALLBACK_COPY, best.status)) return byStatus; }
  return null;
}
export function summarizeAssistantHubCounts(rows: readonly { state: AssistantHubState; roomId: string }[]): AssistantHubCounts {
  const counts: AssistantHubCounts = { total: rows.length, working: 0, blocked: 0, needs_review: 0, idle: 0, paused: 0, attention: 0, uniqueRoomCount: 0 };
  const roomIds = new Set<string>();
  for (const row of rows) { if (!isHubState(row.state)) continue; counts[row.state] += 1; addRoom(roomIds, row.roomId); }
  counts.total = sumCounts(counts); counts.attention = counts.blocked + counts.needs_review; counts.uniqueRoomCount = roomIds.size; return counts;
}

export function groupAssistantsByState<T extends { state: AssistantHubState }>(
  rows: readonly T[],
): Array<{ state: AssistantHubState; rows: T[] }> {
  return ASSISTANT_HUB_STATE_ORDER
    .map((state) => ({
      state,
      rows: rows.filter((row) => row.state === state),
    }))
    .filter((group) => group.rows.length > 0);
}

export function fleetPauseActionCopy(state: AssistantHubState): FleetPauseActionCopy {
  if (state === "paused") {
    return {
      action: "resume",
      label: "恢复",
      pendingLabel: "恢复中…",
      ariaVerb: "恢复",
      errorMessage: "暂时没能恢复这位助手，请稍后再试。",
    };
  }
  return {
    action: "pause",
    label: "暂停",
    pendingLabel: "暂停中…",
    ariaVerb: "暂停",
    errorMessage: "暂时没能暂停这位助手，请稍后再试。",
  };
}

export function buildAssistantOnboardingSteps({
  hasHelper,
  hasPaired,
  hasRoom,
  roomName,
  isMobile,
}: {
  hasHelper: boolean;
  hasPaired: boolean;
  hasRoom: boolean;
  roomName?: string | null;
  isMobile: boolean;
}): [AssistantOnboardingStep, AssistantOnboardingStep, AssistantOnboardingStep] {
  const step1Done = hasHelper;
  const step2Done = hasHelper && hasPaired;
  roomName = safeStringField(roomName);
  const targetRoomLabel = roomName ? `「${roomName}」` : "房间";

  return [
    {
      id: "download",
      number: 1,
      title: "下载小助手",
      description: isMobile
        ? "把本页链接发到电脑打开，几秒钟装好桌面小助手。"
        : "点一下下载并安装桌面小助手，全程无需命令行。",
      state: step1Done ? "done" : "current",
    },
    {
      id: "pair",
      number: 2,
      title: "电脑上打开连一下",
      description: isMobile
        ? "在电脑上启动小助手后点一下配对，手机也能随时看进度。"
        : "打开小助手并完成绑定，它就会安全地连上你的账号。",
      state: step2Done ? "done" : step1Done ? "current" : "upcoming",
    },
    {
      id: "mention",
      number: 3,
      title: "在房间里 @ 它干活",
      description: hasRoom
        ? `回到${targetRoomLabel}里 @ 助手名字，直接交代任务即可。`
        : "先选一个或新建房间，在消息里 @ 助手就能开始协作。",
      state: step2Done ? "current" : "upcoming",
    },
  ];
}

function ok(map: Readonly<Record<string, string>>, key: string): boolean {
  return safeRecordLookup(map, key.trim().toLowerCase()) !== undefined;
}
const tb = (a: ActivityItem, b: ActivityItem) => compareTextStable(a.id ?? "", b.id ?? "", "en") > 0;
const isHubState = (s: AssistantHubState) => ASSISTANT_HUB_STATE_ORDER.includes(s);
const addRoom = (set: Set<string>, id: string) => { const c = safeStringField(id); if (c) set.add(c); };
const sumCounts = (c: AssistantHubCounts) => c.working + c.blocked + c.needs_review + c.idle + c.paused;
