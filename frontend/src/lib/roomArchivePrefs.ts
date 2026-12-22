// 首页归档的本地加密读写（Wave 144C §1.3）：复用 localPrefs 的 done 记录。
// 材料解析与左栏标记（ShellSidebar.useRailRoomMarkers）同源：
// - 明文房走本机设备材料；加密房必须已解锁 XMTP 且身份一致，锁定时读不到、写失败（返回空/false），绝不落明文。
// 只存房间编号与种类，正文/房名一律不进存储。

import type { LocalPrefRecord, LocalPrefScope } from "./localPrefs";
import { currentUnlockedXmtpIdentity, currentUnlockedXmtpKey } from "./xmtpUnlockSession";
import { isValidRoomStorageKey, normalizeNonEmptyId } from "../domain/xmtpE2eeAndSeatSyncGuards";

export interface RoomArchiveRoomInput {
  id: string;
  transport?: string | null;
}

interface ResolvedScope extends LocalPrefScope {
  material: string;
}

async function resolveRoomScope(
  room: RoomArchiveRoomInput,
  userId: string,
): Promise<ResolvedScope | null> {
  if (!userId) return null;
  if (!normalizeNonEmptyId(userId, 256) || !isValidRoomStorageKey(room.id)) return null;
  if ((room.transport ?? "xmtp") !== "xmtp") {
    const { unencryptedMaterialForIdentity } = await import("./secureLocalText");
    const material = await unencryptedMaterialForIdentity(userId);
    return material ? { roomId: room.id, identityAddress: userId, material } : null;
  }
  const identity = currentUnlockedXmtpIdentity();
  const key = identity ? currentUnlockedXmtpKey() : null;
  if (!identity || !key || identity !== currentUnlockedXmtpIdentity()) return null;
  const { inboxAddress } = await import("./xmtpLocalIdentity");
  const address = await inboxAddress(key);
  if (!address || identity !== currentUnlockedXmtpIdentity()) return null;
  return { roomId: room.id, identityAddress: address, material: key };
}

function storedRoomIds(): Set<string> {
  const ids = new Set<string>();
  try {
    for (const key of Object.keys(localStorage)) {
      const match = /^mapr-draft-v1:(.+)-localprefs:/u.exec(key);
      if (match?.[1]) ids.add(match[1]);
    }
  } catch {
    // 存储不可用时返回空集，调用方按“没有已归档”渲染。
  }
  return ids;
}

/** 读取当前用户已收进已完成的房间编号集合；未解锁的加密房不在结果里。 */
export async function readDoneRoomIds(
  rooms: readonly RoomArchiveRoomInput[],
  userId: string | null | undefined,
): Promise<Set<string>> {
  const done = new Set<string>();
  if (!userId || rooms.length === 0) return done;
  const stored = storedRoomIds();
  const relevant = rooms.filter((room) => stored.has(room.id));
  if (relevant.length === 0) return done;
  const { getLocalPrefs } = await import("./localPrefs");
  let plainMaterial: string | null | undefined;
  let xmtpKey: string | null | undefined;
  let xmtpAddress: string | null | undefined;
  await Promise.all(relevant.map(async (room) => {
    try {
      const isEncrypted = (room.transport ?? "xmtp") === "xmtp";
      let scope: LocalPrefScope;
      let material: string | null;
      if (isEncrypted) {
        const identityAtStart = currentUnlockedXmtpIdentity();
        if (xmtpKey === undefined) xmtpKey = currentUnlockedXmtpKey();
        if (!xmtpKey || !identityAtStart) return;
        if (xmtpAddress === undefined) {
          const { inboxAddress } = await import("./xmtpLocalIdentity");
          xmtpAddress = await inboxAddress(xmtpKey);
        }
        if (!xmtpAddress || identityAtStart !== currentUnlockedXmtpIdentity()) return;
        scope = { roomId: room.id, identityAddress: xmtpAddress };
        material = xmtpKey;
      } else {
        if (plainMaterial === undefined) {
          const { unencryptedMaterialForIdentity } = await import("./secureLocalText");
          plainMaterial = await unencryptedMaterialForIdentity(userId);
        }
        if (!plainMaterial) return;
        scope = { roomId: room.id, identityAddress: userId };
        material = plainMaterial;
      }
      const records = await getLocalPrefs(scope, material);
      if (records.some((record) => record.roomId === room.id && record.kind === "done")) done.add(room.id);
    } catch {
      // 单房读取失败不连累其余房间。
    }
  }));
  return done;
}

/** 写入/清除单房 done 标记并保留同房其它偏好；材料不可用时返回 false（调用方回滚乐观更新）。 */
export async function writeRoomDone(
  room: RoomArchiveRoomInput,
  userId: string | null | undefined,
  done: boolean,
): Promise<boolean> {
  if (!userId) return false;
  if (!normalizeNonEmptyId(userId, 256) || !isValidRoomStorageKey(room.id)) return false;
  const resolved = await resolveRoomScope(room, userId);
  if (!resolved) return false;
  try {
    const { getLocalPrefs, putLocalPref } = await import("./localPrefs");
    const current = await getLocalPrefs(
      { roomId: resolved.roomId, identityAddress: resolved.identityAddress }, resolved.material,
    );
    const rest = current.filter((record) => !(record.kind === "done" && record.roomId === room.id));
    const doneRecord: LocalPrefRecord = { v: 1, kind: "done", roomId: room.id, at: Date.now() };
    const next: LocalPrefRecord[] = done ? [...rest, doneRecord] : rest;
    await putLocalPref(
      { roomId: resolved.roomId, identityAddress: resolved.identityAddress }, resolved.material, next,
    );
    return true;
  } catch {
    return false;
  }
}
