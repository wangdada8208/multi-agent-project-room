import {
  buildPaginatedUrl,
  encodePathSegment,
  formatPlainErrorMessage,
  normalizeChatMessageList,
  toSafeRecord,
} from "../../domain/roomHooksAndApiResilience";
import type { ChatMessage } from "../../types/chat";
import { apiFetch } from "./io";

export async function fetchMessages(roomId: string): Promise<ChatMessage[]> {
  const safeRoomId = encodePathSegment(roomId, "房间编号");
  const response = await apiFetch(buildPaginatedUrl(`/api/v1/rooms/${safeRoomId}/messages`, { limit: 200 }));

  if (!response.ok) {
    throw new Error(formatPlainErrorMessage(undefined, "消息暂时没能加载出来，请稍后重试。", response.status));
  }

  const raw = toSafeRecord(await response.json().catch(() => null));
  const payload = {
    data: Array.isArray(raw.data) ? normalizeChatMessageList<ChatMessage>(raw.data) : undefined,
    messages: Array.isArray(raw.messages) ? normalizeChatMessageList<ChatMessage>(raw.messages) : undefined,
  };
  return payload.data ?? payload.messages ?? [];
}
export async function searchMessages(roomId: string, query: string): Promise<ChatMessage[]> {
  if (!query.trim()) return [];
  const safeRoomId = encodePathSegment(roomId, "房间编号");
  const response = await apiFetch(`/api/v1/rooms/${safeRoomId}/messages/search?q=${encodeURIComponent(query)}`);
  if (!response.ok) {
    throw new Error(formatPlainErrorMessage(undefined, "搜索暂时没能完成，请稍后重试。", response.status));
  }
  const raw = toSafeRecord(await response.json().catch(() => null));
  const payload = {
    results: Array.isArray(raw.results) ? normalizeChatMessageList<ChatMessage>(raw.results) : undefined,
  };
  return payload.results ?? [];
}
