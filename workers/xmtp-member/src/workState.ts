/** 席位实时干活状态。Hub 只允许这四个枚举值，绝不允许任务正文或错误原文。 */
export type SeatWorkState = "idle" | "working" | "blocked" | "needs_review";

export const SEAT_WORK_STATES: readonly SeatWorkState[] = ["idle", "working", "blocked", "needs_review"];

const IPC_TYPE = "mapr-seat-work-state" as const;

/** 成员进程传给 helper 父进程的本地 IPC 事件；父进程只取其中的 state 枚举。 */
export interface SeatWorkStateIpcMessage {
  type: typeof IPC_TYPE;
  state: SeatWorkState;
}

export function isSeatWorkState(value: unknown): value is SeatWorkState {
  return typeof value === "string" && (SEAT_WORK_STATES as readonly string[]).includes(value);
}

export function encodeSeatWorkStateIpc(state: SeatWorkState): SeatWorkStateIpcMessage {
  return { type: IPC_TYPE, state };
}

/** IPC 是边界：只接受类型标记与四态枚举，其他字段即使存在也不会进入返回值。 */
export function parseSeatWorkStateIpc(message: unknown): SeatWorkState | null {
  if (!message || typeof message !== "object") return null;
  if (!("type" in message) || message.type !== IPC_TYPE) return null;
  if (!("state" in message)) return null;
  return isSeatWorkState(message.state) ? message.state : null;
}

type IpcSend = (message: SeatWorkStateIpcMessage) => void;

function defaultIpcSend(): IpcSend | undefined {
  if (typeof process.send !== "function") return undefined;
  return (message) => {
    process.send?.(message);
  };
}

/** 尽力发本地 IPC。没有 IPC 通道或通道已断开都不影响加密消息主流程。 */
export function emitSeatWorkState(state: SeatWorkState, send: IpcSend | undefined = defaultIpcSend()): void {
  if (!send) return;
  try {
    send(encodeSeatWorkStateIpc(state));
  } catch {
    // 状态上报是附属能力，绝不能反过来打断成员进程。
  }
}

/** 在真正的 Agent/CLI 执行轮次外包一层状态事件；错误原文留在本地，不上报。 */
export function completeWithWorkState(
  complete: (prompt: string) => Promise<string>,
  emit: (state: SeatWorkState) => void = emitSeatWorkState
): (prompt: string) => Promise<string> {
  return async (prompt: string) => {
    emit("working");
    try {
      return await complete(prompt);
    } catch (err) {
      emit("blocked");
      throw err;
    }
  };
}
