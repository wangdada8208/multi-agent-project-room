// 首页「收进已完成」（Wave 144C §1.3，WhatsApp 归档借鉴）：纯分区逻辑。
// 与删除完全分离——归档只影响本机加密偏好里的 done 标记，随时可恢复，不发任何请求。
import { isSafeEntityId } from "../../domain/onboardingOverlaysAndHooksGuards";

export function partitionRoomsByDone<T extends { id: string }>(
  rooms: readonly T[],
  doneRoomIds: ReadonlySet<string>,
): { activeRooms: T[]; archivedRooms: T[] } {
  const activeRooms: T[] = [];
  const archivedRooms: T[] = [];
  for (const room of rooms) {
    if (!room || !isSafeEntityId(room.id)) continue;
    (doneRoomIds.has(room.id) ? archivedRooms : activeRooms).push(room);
  }
  return { activeRooms, archivedRooms };
}

export function withRoomDone(doneRoomIds: ReadonlySet<string>, roomId: string, done: boolean): Set<string> {
  const next = new Set(doneRoomIds);
  if (!isSafeEntityId(roomId)) return next;
  if (done) next.add(roomId);
  else next.delete(roomId);
  return next;
}
