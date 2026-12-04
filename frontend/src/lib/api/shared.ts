import type { ChatMessage } from "../../types/chat";
import { apiFetch } from "./io";

/**
 * 只读分享的数据接口。
 * 地址以后端 `backend/app/api/rooms.py` 的路由为准：前缀 `/api/v1/rooms` 加 `/shared/{凭据}/messages`。
 * 注意：地址栏上的 `/shared/{凭据}` 是前端页面路由，不是数据接口，两者不要混用。
 */
export function sharedMessagesPath(token: string): string {
  return `/api/v1/rooms/shared/${encodeURIComponent(token)}/messages`;
}

export class SharedLinkError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "SharedLinkError";
    this.status = status;
  }
}

export interface SharedRoomView {
  roomName: string;
  messages: ChatMessage[];
}

export async function fetchSharedRoomMessages(token: string): Promise<SharedRoomView> {
  const response = await apiFetch(sharedMessagesPath(token));
  if (response.status === 404) {
    throw new SharedLinkError("链接已过期或不存在", 404);
  }
  if (!response.ok) {
    throw new SharedLinkError("加载失败", response.status);
  }
  const payload = (await response.json()) as { room_name?: string; messages?: ChatMessage[] };
  return {
    roomName: payload.room_name ?? "只读分享",
    messages: payload.messages ?? [],
  };
}
