import { randomBytes } from "node:crypto";
import { HelperHttpError } from "./helperHttpError.ts";
import { HIDDEN_IDENTIFIER_RE as CONTROL_CHARS } from "../textBoundary.ts";
import { HubError } from "./hubError.ts";
import { serializedSeatLifecycle } from "./seatLifecycleLock.ts";
import type { HelperServerDeps } from "./server.ts";
import { structuredErrorInfo, type StructuredErrorInfo } from "../structuredError.ts";
import type {
  CreateSeatRequest,
  SeatRecord,
  SeatResponseMode,
  SeatStatus,
  SeatView,
} from "./types.ts";

function httpError(status: number, reason: string): never {
  throw new HelperHttpError(status, reason);
}

function boundedWireText(value: string, maxChars: number): boolean {
  return value.length <= maxChars && !CONTROL_CHARS.test(value);
}

function isSafePathToken(value: string): boolean {
  return value !== "." && value !== ".." && !value.includes("/") && !value.includes("\\");
}

const MAGIC_SEAT_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function isPlainSeatBody(body: unknown): body is Record<string, unknown> {
  if (!body || typeof body !== "object" || Array.isArray(body)) return false;
  const proto = Object.getPrototypeOf(body);
  if (proto !== Object.prototype && proto !== null) return false;
  for (const key of MAGIC_SEAT_KEYS) {
    if (Object.hasOwn(body, key)) return false;
  }
  return true;
}

function assertValidSeatId(seatId: string): void {
  if (
    typeof seatId !== "string" ||
    seatId.length === 0 ||
    seatId.length > 64 ||
    MAGIC_SEAT_KEYS.has(seatId) ||
    !isSafePathToken(seatId) ||
    /[\s\x00-\x1f\x7f]/.test(seatId) ||
    CONTROL_CHARS.test(seatId)
  ) {
    httpError(400, "invalid_seat_id");
  }
}

function responseModeOf(deps: HelperServerDeps, rec: SeatRecord): SeatResponseMode {
  return rec.responseMode ?? deps.defaultResponseMode ?? "active";
}

function viewOfRecord(deps: HelperServerDeps, rec: SeatRecord, status: SeatStatus, error: StructuredErrorInfo | null): SeatView {
  return {
    seatId: rec.seatId,
    agentKey: rec.agentKey,
    roomId: rec.roomId,
    roomName: rec.roomName,
    xmtpAddress: rec.xmtpAddress,
    consolePort: rec.consolePort,
    status,
    lastError: error?.message ?? null,
    error,
    pausedAt: rec.pausedAt ?? null,
    responseMode: responseModeOf(deps, rec),
    loopGuardPaused: false,
    consecutiveAgentTurns: 0,
    loopGuardLimit: 6,
  };
}

async function seatViewOf(deps: HelperServerDeps, seatId: string): Promise<SeatView> {
  const found = (await deps.supervisor.views()).find((v) => v.seatId === seatId);
  if (found) return found;
  const rec = await deps.store.get(seatId);
  if (!rec) throw new HelperHttpError(404, "seat_not_found");
  return viewOfRecord(deps, rec, "stopped", null);
}

/**
 * POST /api/seats 的完整流程（重复运行也不会出问题：同一 agentKey + roomId 已有席位时直接返回它）：
 * 1. 生成新的 XMTP 私钥与本地库密钥，推出地址。
 * 2. 调 hub.createSeat（ticket 或 local 两种来源），拿到 SeatGrant。
 * 3. 分配端口；同席重入先停旧进程，再把新密钥整体写入 seat.json 并启动新成员进程。
 * 4. 返回 SeatView。之后由房主的浏览器（或同一房间里本机的其他席位）把新地址加入加密群。
 * 第 2 步失败时不写任何文件；第 3 步失败时保留 seat.json 并把状态记为 crashed，如实返回错误。
 *
 * 幂等细节：via=local 时 roomId 已知，先查本地，有席位直接返回（顺手清掉 Hub 侧已移除的）。
 * via=ticket 时 roomId 只有 Hub 知道，必须先核销票据；Hub 按 (helper, agent_key, room)
 * 上行更新成我们刚发的新地址，所以本地旧席位记录要用新密钥覆盖并重启成员进程，
 * 否则运行中的进程还拿着 Hub 已不认识的旧地址。
 */
async function handleCreateSeatUnlocked(deps: HelperServerDeps, body: unknown): Promise<unknown> {
  if (!isPlainSeatBody(body)) httpError(400, "invalid_via");
  const b = body;
  const via = b.via;
  if (via !== "ticket" && via !== "local") httpError(400, "invalid_via");
  if (typeof b.agent_key === "string" && CONTROL_CHARS.test(b.agent_key)) httpError(400, "invalid_agent_key");
  if (via === "local" && typeof b.room_id === "string" && CONTROL_CHARS.test(b.room_id)) httpError(400, "invalid_room_id");
  if (via === "ticket" && typeof b.ticket === "string" && CONTROL_CHARS.test(b.ticket)) httpError(400, "invalid_ticket");
  const agentKey = typeof b.agent_key === "string" ? b.agent_key.trim() : "";
  if (!agentKey) httpError(400, "agent_key_required");
  if (!boundedWireText(agentKey, 256)) httpError(400, "invalid_agent_key");
  if (!isSafePathToken(agentKey)) httpError(400, "invalid_agent_key");
  const hub = deps.hub();
  if (!hub) httpError(409, "not_paired");
  const agent = (await deps.agents()).find((a) => a.key === agentKey);
  if (!agent) httpError(404, "agent_not_found");
  const roomId = via === "local" && typeof b.room_id === "string" ? b.room_id.trim() : "";

  if (via === "local") {
    if (!roomId) httpError(400, "room_id_required");
    if (!boundedWireText(roomId, 128)) httpError(400, "invalid_room_id");
    if (!isSafePathToken(roomId)) httpError(400, "invalid_room_id");
    const existing = (await deps.store.list()).find((s) => s.agentKey === agentKey && s.roomId === roomId);
    if (existing) {
      let gone = false;
      try {
        const st = await hub.getSeat(existing.seatId);
        if (st.group_status === "removed") {
          gone = true;
        } else if (!existing.xmtpGroupId && st.xmtp_group_id) {
          // 房主晚于入座才建群：把新群号写回记录，下次重启成员进程时生效。
          existing.xmtpGroupId = st.xmtp_group_id;
          await deps.store.save(existing);
        }
      } catch (err) {
        gone = err instanceof HubError && err.status === 404;
      }
      if (gone) {
        await deps.supervisor.stop(existing.seatId);
        await deps.store.remove(existing.seatId);
      } else {
        if (!existing.pausedAt) await deps.supervisor.start(existing.seatId);
        return await seatViewOf(deps, existing.seatId);
      }
    }
  }

  const ticket = via === "ticket" && typeof b.ticket === "string" ? b.ticket.trim() : "";
  if (via === "ticket" && !ticket) httpError(400, "ticket_required");
  if (via === "ticket" && !boundedWireText(ticket, 4096)) httpError(400, "invalid_ticket");

  const { generatePrivateKey, privateKeyToAccount } = await import("viem/accounts");
  const walletKey = generatePrivateKey();
  const xmtpAddress = privateKeyToAccount(walletKey).address.toLowerCase();
  const xmtpDbEncryptionKey = "0x" + randomBytes(32).toString("hex");

  const reqBody: CreateSeatRequest =
    via === "ticket"
      ? {
          via: "ticket",
          ticket,
          agent_key: agentKey,
          kind: agent.kind,
          display_name: agent.displayName,
          xmtp_address: xmtpAddress,
        }
      : {
          via: "local",
          room_id: roomId,
          agent_key: agentKey,
          kind: agent.kind,
          display_name: agent.displayName,
          xmtp_address: xmtpAddress,
        };
  // Hub 失败直接向上抛：此时本地还没有任何落盘。
  const grant = await hub.createSeat(reqBody);

  const prev = await deps.store.get(grant.seat_id);
  // seatId 相同 = Hub 同一行的重新加入：Hub 已把地址换成新的，旧进程拿旧地址会失联，
  // 必须先停掉；停不下来就不切换本地密钥，避免新旧进程同时活着。
  if (prev) await deps.supervisor.stop(grant.seat_id);

  const record: SeatRecord = {
    seatId: grant.seat_id,
    agentKey,
    roomId: grant.room_id,
    roomName: grant.room_name,
    agentUsername: grant.agent_username,
    xmtpWalletKey: walletKey,
    xmtpDbEncryptionKey,
    xmtpAddress,
    xmtpGroupId: grant.xmtp_group_id,
    allowedSenders: grant.allowed_senders ?? [],
    ...(via === "ticket" && grant.allowed_senders?.length === 1
      ? { ownerXmtpAddress: grant.allowed_senders[0] } : {}),
    responseMode: prev?.responseMode ?? deps.defaultResponseMode ?? "active",
    agentToken: grant.agent_token,
    consolePort: prev?.consolePort ?? (await deps.store.nextFreePort()),
    createdAt: prev?.createdAt ?? new Date().toISOString(),
  };
  try {
    await deps.store.save(record);
  } catch (error) {
    // 只有全新席位才适合补偿删除；重入座会覆盖 Hub 上的既有行，
    // 本地落盘失败时删除它会把可恢复的密钥切换故障扩大成席位丢失。
    if (!prev) await hub.deleteSeat(grant.seat_id).catch(() => {});
    throw error;
  }

  // 新密钥已经原子落盘，之后才清理无关陈旧副本；它们的失败不能反过来
  // 让本次密钥切换丢失 durable record。清掉前同样先停进程。
  for (const s of await deps.store.list()) {
    if (s.seatId !== grant.seat_id && s.agentKey === agentKey && s.roomId === grant.room_id) {
      await deps.supervisor.stop(s.seatId);
      await deps.store.remove(s.seatId);
    }
  }

  try {
    await deps.supervisor.start(grant.seat_id);
  } catch {
    // 进程起不来不能假报成功：seat.json 保留（下次 start 可重试），状态如实记 crashed。
    return viewOfRecord(deps, record, "crashed", structuredErrorInfo("member_spawn_failed"));
  }
  return await seatViewOf(deps, grant.seat_id);
}

export async function handleCreateSeat(deps: HelperServerDeps, body: unknown): Promise<unknown> {
  return serializedSeatLifecycle(() => handleCreateSeatUnlocked(deps, body));
}

async function handleSetSeatResponseModeUnlocked(deps: HelperServerDeps, seatId: string, body: unknown): Promise<SeatView> {
  assertValidSeatId(seatId);
  if (!isPlainSeatBody(body)) throw new HelperHttpError(400, "invalid_response_mode");
  const b = body;
  const mode = b.mode;
  if (mode !== "active" && mode !== "watch") throw new HelperHttpError(400, "invalid_response_mode");
  const rec = await deps.store.get(seatId);
  if (!rec) throw new HelperHttpError(404, "seat_not_found");

  if (rec.responseMode !== mode) {
    rec.responseMode = mode;
    await deps.store.save(rec);
    const current = (await deps.supervisor.views()).find((view) => view.seatId === seatId);
    const shouldRestart = !rec.pausedAt && current && current.status !== "stopped";
    if (shouldRestart) {
      await deps.supervisor.stop(seatId);
      try {
        await deps.supervisor.start(seatId);
      } catch {
        // 起不来不假报成功：下面的视图会如实呈现 crashed/stopped。
      }
    }
  }
  return seatViewOf(deps, seatId);
}

export async function handleSetSeatResponseMode(deps: HelperServerDeps, seatId: string, body: unknown): Promise<SeatView> {
  return serializedSeatLifecycle(() => handleSetSeatResponseModeUnlocked(deps, seatId, body));
}

async function pauseSeatUnlocked(deps: HelperServerDeps, seatId: string): Promise<SeatView> {
  assertValidSeatId(seatId);
  const rec = await deps.store.get(seatId);
  if (!rec) throw new HelperHttpError(404, "seat_not_found");
  if (!rec.pausedAt) {
    rec.pausedAt = new Date().toISOString();
    rec.pausedSource = "local";
    await deps.store.save(rec);
  }
  await deps.supervisor.stop(seatId);
  return seatViewOf(deps, seatId);
}

export async function pauseSeat(deps: HelperServerDeps, seatId: string): Promise<SeatView> {
  return serializedSeatLifecycle(() => pauseSeatUnlocked(deps, seatId));
}

async function resumeSeatUnlocked(deps: HelperServerDeps, seatId: string): Promise<SeatView> {
  assertValidSeatId(seatId);
  const rec = await deps.store.get(seatId);
  if (!rec) throw new HelperHttpError(404, "seat_not_found");
  if (rec.pausedAt || rec.pausedSource) {
    rec.pausedAt = null;
    rec.pausedSource = null;
    await deps.store.save(rec);
  }
  try {
    await deps.supervisor.start(seatId);
  } catch {
    // 起不来不假报成功：seatViewOf 会如实返回 crashed/stopped 视图。
  }
  return seatViewOf(deps, seatId);
}

export async function resumeSeat(deps: HelperServerDeps, seatId: string): Promise<SeatView> {
  return serializedSeatLifecycle(() => resumeSeatUnlocked(deps, seatId));
}

async function deleteSeatUnlocked(deps: HelperServerDeps, seatId: string): Promise<void> {
  assertValidSeatId(seatId);
  const rec = await deps.store.get(seatId);
  if (!rec) throw new HelperHttpError(404, "seat_not_found");
  await deps.supervisor.stop(seatId);
  const hub = deps.hub();
  if (hub) {
    try {
      await hub.deleteSeat(seatId);
    } catch (err) {
      if (!(err instanceof HubError && err.status === 404)) {
        // Hub 侧没删掉就保留本地记录，主人可以重试；直接删会留下 Hub 侧孤儿席位。
        throw new HelperHttpError(502, "hub_delete_failed");
      }
    }
  }
  if (deps.removeSeat) {
    await deps.removeSeat(seatId);
  } else {
    await deps.store.remove(seatId);
  }
}

export async function deleteSeat(deps: HelperServerDeps, seatId: string): Promise<void> {
  return serializedSeatLifecycle(() => deleteSeatUnlocked(deps, seatId));
}
