import {
  parseWorkstreamEvent,
  parseWorkstreamEventStrict,
  type WorkstreamEventInput,
  type WorkstreamEventKind,
} from "./workstreamHeartbeat.ts";

/** 席位实时干活状态。Hub 只允许这四个枚举值，绝不允许任务正文或错误原文。 */
export type SeatWorkState = "idle" | "working" | "blocked" | "needs_review";

export const SEAT_WORK_STATES: readonly SeatWorkState[] = ["idle", "working", "blocked", "needs_review"];

const IPC_TYPE = "mapr-seat-work-state" as const;

/** 成员进程传给 helper 父进程的本地 IPC 事件；父进程只取其中的 state 枚举与白名单工作流事件。 */
export interface SeatWorkStateIpcMessage {
  type: typeof IPC_TYPE;
  state: SeatWorkState;
  workstream: WorkstreamEventInput;
}

export type SeatWorkStateEmit = (state: SeatWorkState, event?: WorkstreamEventKind | WorkstreamEventInput) => void;

function isSeatWorkState(value: unknown): value is SeatWorkState {
  return typeof value === "string" && (SEAT_WORK_STATES as readonly string[]).includes(value);
}

export function fallbackWorkstreamEventForState(state: SeatWorkState): WorkstreamEventKind {
  if (state === "working") return "assistant_started";
  if (state === "needs_review") return "assistant_finished";
  if (state === "blocked") return "processing_failed";
  return "idle";
}

function normalizeWorkstreamEvent(
  state: SeatWorkState,
  event?: WorkstreamEventKind | WorkstreamEventInput
): WorkstreamEventInput {
  if (!event) return { kind: fallbackWorkstreamEventForState(state) };
  if (typeof event === "string") {
    if (!parseWorkstreamEvent({ kind: event })) return { kind: fallbackWorkstreamEventForState(state) };
    return { kind: event };
  }
  const normalizedEvent = parseWorkstreamEvent(event);
  if (!normalizedEvent) return { kind: fallbackWorkstreamEventForState(state) };
  event = normalizedEvent;
  if (event.artifact === undefined) return { kind: event.kind };
  return { kind: event.kind, artifact: event.artifact };
}

export function encodeSeatWorkStateIpc(
  state: SeatWorkState,
  event?: WorkstreamEventKind | WorkstreamEventInput
): SeatWorkStateIpcMessage {
  if (!isSeatWorkState(state)) throw new Error("invalid_seat_work_state");
  return { type: IPC_TYPE, state, workstream: normalizeWorkstreamEvent(state, event) };
}

/** IPC 是边界：只接受类型标记与四态枚举，其他字段即使存在也不会进入返回值。 */
/** IPC 是边界：只接受类型标记与四态枚举，其他字段即使存在也不会进入返回值。 */
export function parseSeatWorkStateIpc(message: unknown): SeatWorkState | null {
  if (!message || typeof message !== "object") return null;
  if (!("type" in message) || message.type !== IPC_TYPE) return null;
  if (!("state" in message)) return null;
  return isSeatWorkState(message.state) ? message.state : null;
}

export function parseSeatWorkstreamEventIpc(message: unknown): WorkstreamEventInput | null {
  const state = parseSeatWorkStateIpc(message);
  if (!state || !message || typeof message !== "object") return null;
  if ("workstream" in message) {
    const parsed = parseWorkstreamEvent(message.workstream);
    if (parsed) return parsed;
  }
  return { kind: fallbackWorkstreamEventForState(state) };
}

function hasOwnIpcKeys(message: unknown, keys: readonly string[]): boolean {
  if (!message || typeof message !== "object" || Array.isArray(message)) return false;
  return keys.every((key) => Object.hasOwn(message, key));
}

export function parseSeatWorkStateIpcStrict(message: unknown): SeatWorkState | null {
  if (!hasOwnIpcKeys(message, ["type", "state"])) return null;
  return parseSeatWorkStateIpc(message);
}

export function parseSeatWorkstreamEventIpcStrict(message: unknown): WorkstreamEventInput | null {
  if (!hasOwnIpcKeys(message, ["type", "state"])) return null;
  const state = parseSeatWorkStateIpc(message);
  if (!state || !message || typeof message !== "object") return null;
  if (Object.hasOwn(message, "workstream")) {
    const parsed = parseWorkstreamEventStrict((message as Record<string, unknown>).workstream);
    if (parsed) return parsed;
  }
  return { kind: fallbackWorkstreamEventForState(state) };
}

type IpcSend = (message: SeatWorkStateIpcMessage) => void;

function defaultIpcSend(): IpcSend | undefined {
  if (typeof process.send !== "function") return undefined;
  return (message) => {
    process.send?.(message);
  };
}

/** 尽力发本地 IPC。没有 IPC 通道或通道已断开都不影响加密消息主流程。 */
export function emitSeatWorkState(
  state: SeatWorkState,
  send: IpcSend | undefined = defaultIpcSend(),
  event?: WorkstreamEventKind | WorkstreamEventInput
): void {
  if (!send) return;
  try {
    send(encodeSeatWorkStateIpc(state, event));
  } catch {
    // 状态上报是附属能力，绝不能反过来打断成员进程。
  }
}

/** 在真正的 Agent/CLI 执行轮次外包一层状态事件；错误原文留在本地，不上报。 */
export function completeWithWorkState(
  complete: (prompt: string) => Promise<string>,
  emit: SeatWorkStateEmit = (state, event) => emitSeatWorkState(state, undefined, event)
): (prompt: string) => Promise<string> {
  return async (prompt: string) => {
    try {
      emit("working", "assistant_started");
    } catch {}
    try {
      return await complete(prompt);
    } catch (err) {
      try {
        emit("blocked", "processing_failed");
      } catch {}
      throw err;
    }
  };
}
