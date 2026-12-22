import { isTabAllowedInRoom, type GuardedRoomTabId } from "../domain/xmtpE2eeAndSeatSyncGuards";

/**
 * 房间侧栏的页签可见性规则（纯函数，供 RoomPage 与测试共用）。
 */

export type RoomTabId = GuardedRoomTabId;

/**
 * 加密房间的文件正文不能落到 Hub：files 页签在端到端房间里隐藏。
 * 其余页签与传输通道无关，恒可见。
 */
export function filterVisibleInRoom(filter: RoomTabId | "all", isEncrypted: boolean): boolean {
  if (!isTabAllowedInRoom(filter, isEncrypted)) return false;
  return filter === "all" || !(isEncrypted && filter === "files");
}
