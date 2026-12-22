import { apiFetch } from "./io";
import {
  normalizeSafeTimestampMs,
  pruneDangerousPrototypeKeysInPlace,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

/**
 * 房间例行（Wave 128B 后端）前端客户端：
 * - GET  /api/v1/rooms/{room_id}/routines/state —— 定义 + 上次/下次运行 + 今日次数
 * - POST /api/v1/rooms/{room_id}/routines/{routine_id}/run-now —— 房主立即试跑
 * 例行的新建/暂停/恢复/删除走既有房间设置 PATCH（definitions 存在 settings_json.routines，
 * 见 updateRoomSettings）；这里的构造器严格对齐后端封闭字段集：
 * 短指令模板 ≤240 字，绝不携带任何聊天正文。
 */

export type RoutineCadence =
  | { kind: "daily" | "weekdays"; hour: number }
  | { kind: "weekly"; hour: number; weekday: number }
  | { kind: "interval_hours"; interval_hours: number };

export type RoutineMode = "execute" | "monitor";

export interface RoutineDefinition {
  id: string;
  name: string;
  seat_ref: string;
  preset_id?: string;
  prompt_template?: string;
  cadence: RoutineCadence;
  mode: RoutineMode;
  enabled: boolean;
  max_runs_per_day: number;
  output_kind: "conclusion" | "checklist";
}

/** GET state 的单条：定义 + 服务端派生的运行记录（写回设置时必须剥掉派生字段）。 */
export interface RoutineStateItem extends RoutineDefinition {
  last_run_at: string | null;
  last_status: string | null;
  next_run_at: string | null;
  runs_today: number;
}

export interface RoutineStateResponse {
  room_id: string;
  routines: RoutineStateItem[];
}

export interface RoutineRunNowResult {
  routine_id: string;
  status: string;
  task_id: string | null;
}

export const MAX_ROUTINES_PER_ROOM = 4;
export const MAX_ROUTINE_PROMPT_CHARS = 240;

/** 面板四张预置卡（UI id）→ 后端定义的映射；关键词卡后端无预置，改用短模板 + 监控模式。 */
export interface RoutinePresetCard {
  uiId: string;
  name: string;
  desc: string;
  backendPresetId?: string;
  promptTemplate?: string;
  defaultMode: RoutineMode;
  cadence: RoutineCadence;
  cadenceLabel: string;
}

export const ROUTINE_PRESET_CARDS: readonly RoutinePresetCard[] = [
  {
    uiId: "morning-brief",
    name: "每日晨间摘要",
    desc: "每天早上把昨天的进展汇成一页，先给你看再决定要不要继续。",
    backendPresetId: "morning_digest",
    defaultMode: "execute",
    cadence: { kind: "daily", hour: 9 },
    cadenceLabel: "每天早上 9 点",
  },
  {
    uiId: "stalled-nudge",
    name: "停滞清单提醒",
    desc: "助手停下来超过一会儿时，提醒你去看一眼，不替你做决定。",
    backendPresetId: "stall_reminder",
    defaultMode: "execute",
    cadence: { kind: "weekdays", hour: 10 },
    cadenceLabel: "工作日早上 10 点",
  },
  {
    uiId: "friday-review",
    name: "周五复盘",
    desc: "周五下午把这周的成果和待办整理成一份清单。",
    backendPresetId: "friday_review",
    defaultMode: "execute",
    cadence: { kind: "weekly", weekday: 5, hour: 17 },
    cadenceLabel: "每周五下午 5 点",
  },
  {
    uiId: "keyword-watch",
    name: "新消息关键词触发",
    desc: "房间出现你关心的词时，提醒你去看那条消息。",
    promptTemplate: "请留意本房间的新消息里有没有我关心的关键词，有新线索时提醒我去看那条消息（{date}）。",
    defaultMode: "monitor",
    cadence: { kind: "interval_hours", interval_hours: 2 },
    cadenceLabel: "每 2 小时看看有没有新动静",
  },
] as const;

export function routinePresetCard(uiId: string): RoutinePresetCard | undefined {
  return ROUTINE_PRESET_CARDS.find((card) => card.uiId === uiId);
}

function clampInt(value: number, min: number, max: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.max(min, Math.min(max, Math.round(value)));
}

/**
 * 由预置卡 + 帮手 + 方式 + 每日上限构造一条合法定义。
 * 校验与后端 schemas.py 一致（长度上限、封闭字段）；违规抛白话错误供面板提示。
 */
export function buildRoutineDefinition(input: {
  uiPresetId: string;
  seatRef: string;
  mode?: RoutineMode;
  maxRunsPerDay?: number;
  id?: string;
  hourOverride?: number;
}): RoutineDefinition {
  const card = routinePresetCard(input.uiPresetId);
  if (!card) throw new Error("没有找到这张预置卡，请重新选一次。");
  const seatRef = input.seatRef.trim();
  if (!seatRef) throw new Error("先选一位帮手，才能把定时帮忙交给它。");
  if (seatRef.length > 64) throw new Error("这位帮手的编号太长，换一位再试。");
  const template = card.promptTemplate?.trim();
  if (template && template.length > MAX_ROUTINE_PROMPT_CHARS) {
    throw new Error("这条短指令太长了，请缩短后再保存。");
  }
  const cadence: RoutineCadence = { ...card.cadence };
  if (input.hourOverride !== undefined && cadence.kind !== "interval_hours") {
    cadence.hour = clampInt(input.hourOverride, 0, 23, cadence.hour);
  }
  const definition: RoutineDefinition = {
    id: input.id?.trim() || `routine-${card.uiId}`,
    name: card.name.slice(0, 40),
    seat_ref: seatRef,
    cadence,
    mode: input.mode ?? card.defaultMode,
    enabled: true,
    max_runs_per_day: clampInt(input.maxRunsPerDay ?? 1, 1, 24, 1),
    output_kind: "conclusion",
  };
  if (card.backendPresetId) definition.preset_id = card.backendPresetId;
  if (template) definition.prompt_template = template;
  return definition;
}

/** 把 state 条目投影回纯定义（写回 settings 时绝不能带 last_run_at 等派生字段）。 */
export function toRoutineDefinition(item: RoutineDefinition): RoutineDefinition {
  const definition: RoutineDefinition = {
    id: item.id,
    name: item.name,
    seat_ref: item.seat_ref,
    cadence: item.cadence,
    mode: item.mode,
    enabled: item.enabled !== false,
    max_runs_per_day: item.max_runs_per_day ?? 3,
    output_kind: item.output_kind ?? "conclusion",
  };
  if (item.preset_id) definition.preset_id = item.preset_id;
  if (item.prompt_template) definition.prompt_template = item.prompt_template;
  return definition;
}

/** 合并写回：保留设置里已有的其他键（规则建议、模板键等），只替换 routines。 */
export function routinesSettings(base: Record<string, unknown> | null | undefined, routines: readonly RoutineDefinition[]): Record<string, unknown> {
  const next: Record<string, unknown> = { ...(base ?? {}) };
  pruneDangerousPrototypeKeysInPlace(next);
  next.routines = routines.map(toRoutineDefinition);
  return next;
}

export function routineRunStatusLabel(status: string | null | undefined): string {
  switch (status) {
    case "dispatched": return "已交给助手，正在干活";
    case "quiet": return "没发现变化，这次不用你看";
    case "capped": return "今天次数已满，到此为止";
    case "skipped": return "这次没跑成，助手可能不在房间里";
    case "duplicate": return "刚刚已经跑过一次了";
    default: return "还没有运行结果";
  }
}

/** 把 ISO 时间说成人话：刚刚 / X 分钟前 / 今天 HH:mm / 日期。 */
export function formatRoutineTime(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso || !Number.isFinite(now)) return "还没有";
  const at = normalizeSafeTimestampMs(iso) ?? Number.NaN;
  if (!Number.isFinite(at)) return "还没有";
  const diffMs = now - at;
  if (diffMs >= 0 && diffMs < 60_000) return "刚刚";
  if (diffMs >= 0 && diffMs < 3_600_000) return `${Math.max(1, Math.floor(diffMs / 60_000))} 分钟前`;
  const date = new Date(at);
  const today = new Date(now);
  const sameDay = date.getFullYear() === today.getFullYear() && date.getMonth() === today.getMonth() && date.getDate() === today.getDate();
  const hh = String(date.getHours()).padStart(2, "0");
  const mm = String(date.getMinutes()).padStart(2, "0");
  return sameDay ? `今天 ${hh}:${mm}` : `${date.getMonth() + 1} 月 ${date.getDate()} 日 ${hh}:${mm}`;
}

function routineError(response: Response, fallback: string): Error {
  return new Error(fallback);
}

async function readDetail(response: Response): Promise<string | null> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body?.detail === "string" && body.detail.trim()) {
      return stripControlAndZeroWidthChars(body.detail).slice(0, 200);
    }
    return null;
  } catch {
    return null;
  }
}

export async function fetchRoutineState(roomId: string): Promise<RoutineStateItem[]> {
  const response = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/routines/state`, { cache: "no-store" });
  if (response.status === 404) throw routineError(response, "房间不存在或已关闭");
  if (!response.ok) throw new Error((await readDetail(response)) ?? "读取定时帮忙失败，请稍后重试");
  const body = (await response.json()) as Partial<RoutineStateResponse>;
  return Array.isArray(body.routines) ? body.routines : [];
}

export async function runRoutineNow(roomId: string, routineId: string): Promise<RoutineRunNowResult> {
  const response = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/routines/${encodeURIComponent(routineId)}/run-now`,
    { method: "POST" },
  );
  if (response.status === 403) throw new Error("只有房主可以立即试跑");
  if (response.status === 404) throw new Error("这一项定时帮忙不存在了");
  if (!response.ok) throw new Error((await readDetail(response)) ?? "试跑没有成功，请稍后再试");
  return response.json() as Promise<RoutineRunNowResult>;
}
