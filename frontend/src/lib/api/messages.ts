import type { ChatMessage } from "../../types/chat";
import { apiFetch } from "./io";

export async function fetchMessages(roomId: string): Promise<ChatMessage[]> {
  const response = await apiFetch(`/api/v1/rooms/${roomId}/messages?limit=200`);

  if (!response.ok) {
    throw new Error("Failed to load messages");
  }

  const payload = (await response.json()) as {
    messages?: ChatMessage[];
    data?: ChatMessage[];
  };
  return payload.data ?? payload.messages ?? [];
}
export async function searchMessages(roomId: string, query: string): Promise<ChatMessage[]> {
  if (!query.trim()) return [];
  const response = await apiFetch(`/api/v1/rooms/${roomId}/messages/search?q=${encodeURIComponent(query)}`);
  if (!response.ok) throw new Error("Failed to search messages");
  const payload = (await response.json()) as { results?: ChatMessage[] };
  return payload.results ?? [];
}
