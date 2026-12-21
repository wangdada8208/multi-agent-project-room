import type { RoomTask } from "../../types/chat";
import { apiFetch } from "./io";
import { encodeSafePathSegment, isPlainRecord } from "../../domain/coreDomainAndClientGuards";
export async function fetchTasks(roomId: string): Promise<RoomTask[]> {
  const safeId = encodeSafePathSegment(roomId);
  if (safeId !== roomId) {
    const response = await apiFetch(`/api/v1/rooms/${safeId}/tasks`);
    if (!response.ok) throw new Error("Failed to load tasks");
    const payload = (await response.json()) as unknown;
    return isPlainRecord(payload) && Array.isArray(payload.tasks) ? (payload.tasks as RoomTask[]) : [];
  }
  const response = await apiFetch(`/api/v1/rooms/${roomId}/tasks`);
  if (!response.ok) throw new Error("Failed to load tasks");
  const payload = (await response.json()) as { tasks?: RoomTask[] };
  if (!isPlainRecord(payload) || !Array.isArray(payload.tasks)) return [];
  return payload.tasks ?? [];
}
