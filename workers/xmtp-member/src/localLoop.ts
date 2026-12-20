import { readStateFileNoFollow, writeJsonSecure } from "./secureFile.ts";
import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";
import { decideReply } from "./turnPolicy.ts";

/** 连续只看 Agent 发言达到此数后暂停接话（借鉴 agentchattr 的 loop guard；人类发言随时重置）。 */
export const DEFAULT_GUARD_LIMIT = 6;

export function parseLoopGuardLimit(raw: string | undefined): number | undefined {
  if (raw === undefined || raw === "") return undefined;
  if (!/^\d+$/.test(raw)) return undefined;
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < 0 || value > 1_000) return undefined;
  return value;
}

export interface LoopGuardStatus {
  /** 连续助手发言达到上限后，自动接话暂停。 */
  loopGuardPaused: boolean;
  /** 当前连续助手发言轮数；人类发言清零。 */
  consecutiveAgentTurns: number;
  /** 生效的防刷屏上限。 */
  guardLimit: number;
}

function normalizeNonNegSafeInt(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) && raw >= 0
    ? Math.min(Math.floor(raw), Number.MAX_SAFE_INTEGER)
    : 0;
}

function normalizeGuardLimit(raw: number | undefined): number {
  return raw !== undefined && Number.isFinite(raw) && raw >= 0
    ? Math.min(Math.floor(raw), Number.MAX_SAFE_INTEGER)
    : DEFAULT_GUARD_LIMIT;
}

export function loopGuardStatus(state: Pick<LocalLoopState, "agentChain">, guardLimit = DEFAULT_GUARD_LIMIT): LoopGuardStatus {
  state = { agentChain: normalizeNonNegSafeInt(state.agentChain) };
  guardLimit = normalizeGuardLimit(guardLimit);
  const consecutiveAgentTurns = Number.isFinite(state.agentChain) ? Math.max(0, Number(state.agentChain)) : 0;
  return {
    loopGuardPaused: guardLimit > 0 && consecutiveAgentTurns >= guardLimit,
    consecutiveAgentTurns,
    guardLimit,
  };
}

export interface LocalLoopState {
  participants: string[];
  selfName: string;
  turnIndex: number;
  turnsSeen: number;
  /** 连续 Agent 发言轮数；人类发言清零。旧状态文件没有此字段时按 0 处理。 */
  agentChain: number;
  status: "active";
}

function copyLoopParticipants(input: { participants: string[]; selfName: string; turnIndex?: number }) {
  return {
    ...input,
    participants: Array.isArray(input.participants) ? [...input.participants] : [],
    turnIndex: normalizeNonNegSafeInt(input.turnIndex ?? 0),
  };
}

export function createLocalLoop(input: {
  participants: string[];
  selfName: string;
  turnIndex?: number;
}): LocalLoopState {
  input = copyLoopParticipants(input);
  return {
    participants: input.participants,
    selfName: input.selfName,
    turnIndex: input.turnIndex ?? 0,
    turnsSeen: 0,
    agentChain: 0,
    status: "active",
  };
}

export function ingest(
  state: LocalLoopState,
  text: string,
  opts?: { senderIsAgent?: boolean; guardLimit?: number; peerNames?: string[] }
): {
  state: LocalLoopState;
  outbound: string | null;
  reason: "mentioned" | "turn" | "not_this_turn" | "loop_guard";
} {
  if (typeof text !== "string") text = "";
  state = {
    ...state,
    agentChain: normalizeNonNegSafeInt(state.agentChain),
    turnIndex: normalizeNonNegSafeInt(state.turnIndex),
    turnsSeen: normalizeNonNegSafeInt(state.turnsSeen),
  };
  const senderIsAgent = opts?.senderIsAgent ?? false;
  const guardLimit = normalizeGuardLimit(opts?.guardLimit);
  const prevChain = state.agentChain;
  const agentChain = senderIsAgent ? prevChain + 1 : 0;
  const guardActive = guardLimit > 0 && agentChain >= guardLimit;

  const decision = decideReply({
    text,
    selfName: state.selfName,
    participants: state.participants,
    peerNames: opts?.peerNames,
    turnIndex: state.turnIndex,
  });

  let outbound: string | null = null;
  let reason: "mentioned" | "turn" | "not_this_turn" | "loop_guard" = decision.reason;
  if (guardActive) {
    if (decision.reply) {
      reason = "loop_guard";
      // 只在踏入暂停的当口、且本轮本来要接话时通告一次，之后沉默。
      if (prevChain < guardLimit) {
        outbound = `连续 ${guardLimit} 轮只有 Agent 在说话，我先停一下；人类发任意消息即恢复。`;
      }
    } else {
      reason = "not_this_turn";
    }
  } else if (decision.reply) {
    outbound = `收到，本轮由 ${state.selfName} 处理。`;
  }

  const next: LocalLoopState = {
    participants: state.participants,
    selfName: state.selfName,
    turnIndex: state.turnIndex + 1,
    turnsSeen: state.turnsSeen + 1,
    agentChain,
    status: "active",
  };
  // A persisted safe-integer maximum can be read and advanced without making the next state unreadable.
  if (!Number.isSafeInteger(next.turnIndex)) next.turnIndex %= Math.max(1, state.participants.length);
  next.turnsSeen = Math.min(next.turnsSeen, Number.MAX_SAFE_INTEGER);
  next.agentChain = Math.min(next.agentChain, Number.MAX_SAFE_INTEGER);
  return { state: next, reason, outbound };
}

const MAX_LOOP_PARTICIPANTS = 1_000;
const MAX_LOOP_NAME_CHARS = 256;
const LOOP_MAGIC_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function isValidLoopStateShape(parsed: unknown): boolean {
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return false;
  if (Object.keys(parsed).some((key) => LOOP_MAGIC_KEYS.has(key))) return false;
  const participants = Reflect.get(parsed, "participants");
  const selfName = Reflect.get(parsed, "selfName");
  return Array.isArray(participants)
    && participants.length <= MAX_LOOP_PARTICIPANTS
    && participants.every((p: unknown) => typeof p === "string" && p.length <= MAX_LOOP_NAME_CHARS)
    && typeof selfName === "string"
    && selfName.length <= MAX_LOOP_NAME_CHARS;
}

function assertValidLoopStateForSave(file: string, state: LocalLoopState): void {
  if (typeof file !== "string" || !file || file.includes("\0")) {
    throw new Error("invalid_loop_state_path");
  }
  if (!state || typeof state !== "object" || typeof state.selfName !== "string" || state.selfName.length > MAX_LOOP_NAME_CHARS) {
    throw new Error("invalid_loop_state");
  }
  if (Array.isArray(state.participants) && (state.participants.length > MAX_LOOP_PARTICIPANTS || state.participants.some((p) => typeof p === "string" && p.length > MAX_LOOP_NAME_CHARS))) {
    throw new Error("invalid_loop_state");
  }
}

export async function saveLoopState(file: string, state: LocalLoopState): Promise<void> {
  assertValidLoopStateForSave(file, state);
  state = {
    ...state,
    turnIndex: normalizeNonNegSafeInt(state.turnIndex),
    turnsSeen: normalizeNonNegSafeInt(state.turnsSeen),
    agentChain: normalizeNonNegSafeInt(state.agentChain),
  };
  const cleanState: LocalLoopState = {
    participants: Array.isArray(state.participants) ? [...state.participants] : [],
    selfName: String(state.selfName), turnIndex: Number(state.turnIndex), turnsSeen: Number(state.turnsSeen),
    agentChain: Number.isFinite(state.agentChain) ? Number(state.agentChain) : 0, status: "active",
  };
  await writeJsonSecure(file, cleanState);
}

export async function loadLoopState(file: string): Promise<LocalLoopState> {
  let raw: string;
  try {
    const text = await readStateFileNoFollow(file, "Loop state", 64 * 1024);
    if (text === null) throw new Error("missing");
    raw = text;
  } catch (err: any) {
    if (err?.message === "missing" || err?.code === "ENOENT") {
      throw new Error(`Loop state file not found: ${file}`);
    }
    throw new Error(`Failed to read loop state file: ${file}`);
  }

  let parsed: any;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error(`Failed to parse loop state JSON from ${file}`);
  }

  if (!isValidLoopStateShape(parsed)) throw new Error(`Invalid loop state structure in ${file}`);
  if (
    !Array.isArray(parsed.participants) || !parsed.participants.every((p: unknown) => typeof p === "string") ||
    typeof parsed.selfName !== "string" || HIDDEN_IDENTIFIER_RE.test(parsed.selfName) ||
    parsed.participants.some((name: string) => HIDDEN_IDENTIFIER_RE.test(name)) ||
    !Number.isSafeInteger(parsed.turnIndex) || parsed.turnIndex < 0 ||
    !Number.isSafeInteger(parsed.turnsSeen) || parsed.turnsSeen < 0 ||
    parsed.status !== "active" ||
    (parsed.agentChain !== undefined && (!Number.isSafeInteger(parsed.agentChain) || parsed.agentChain < 0))
  ) {
    throw new Error(`Invalid loop state structure in ${file}`);
  }

  return {
    participants: parsed.participants,
    selfName: parsed.selfName,
    turnIndex: parsed.turnIndex,
    turnsSeen: parsed.turnsSeen,
    agentChain: typeof parsed.agentChain === "number" && parsed.agentChain >= 0 ? parsed.agentChain : 0,
    status: "active",
  };
}
