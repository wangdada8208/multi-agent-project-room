import type { RoomTask } from "../../types/chat";
import { apiFetch } from "./io";
export async function fetchTasks(roomId: string): Promise<RoomTask[]> {
  const response = await apiFetch(`/api/v1/rooms/${roomId}/tasks`);
  if (!response.ok) throw new Error("Failed to load tasks");
  const payload = (await response.json()) as { tasks?: RoomTask[] };
  return payload.tasks ?? [];
}
