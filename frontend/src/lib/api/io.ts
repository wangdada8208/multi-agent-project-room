import { useAuthStore } from "../../stores/authStore";
import type { Room } from "../../types/chat";
import { nextRoomCursor, roomPageUrl } from "./pagination";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export function apiUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  return `${API_BASE_URL}${path}`;
}

export function websocketUrl(path: string): string {
  const explicitWsBase = (import.meta.env.VITE_WS_BASE_URL ?? "").replace(/\/$/, "");
  if (explicitWsBase) return `${explicitWsBase}${path}`;
  if (API_BASE_URL) {
    return `${API_BASE_URL.replace(/^http/, "ws")}${path}`;
  }
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${window.location.host}${path}`;
}
/**
 * 请求编号头。H4 要求：服务端排查问题时只看编号，不看网址。
 * 编号由浏览器生成，只放请求头，绝不写进网址或请求体。
 */
export const API_REQUEST_ID_HEADER = "X-Request-ID";

/** 生成一个只含十六进制和短横线的编号，服务端可以直接记进日志。 */
export function newRequestId(): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    return cryptoApi.randomUUID();
  }
  // 老浏览器没有 randomUUID 时的退路。
  const random = () => Math.random().toString(16).slice(2, 10).padEnd(8, "0");
  return `${random()}-${random()}-${random()}-${random()}`;
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}) {
  const token = useAuthStore.getState().token;
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!headers.has(API_REQUEST_ID_HEADER)) {
    headers.set(API_REQUEST_ID_HEADER, newRequestId());
  }
  const request = typeof input === "string" ? apiUrl(input) : input;
  const response = await fetch(request, { ...init, headers });

  // Auto-logout on expired/invalid token
  if (response.status === 401 && token) {
    useAuthStore.getState().logout();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
      window.location.href = `/login?next=${encodeURIComponent(current)}`;
    }
  }

  return response;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export async function fetchRooms(): Promise<Room[]> {
  const rooms: Room[] = [];
  const seen = new Set<string>();
  let cursor: string | undefined;
  do {
    const response = await apiFetch(roomPageUrl("/api/v1/rooms", cursor));
    if (!response.ok) throw new Error("Failed to load rooms");
    const payload = await response.json();
    rooms.push(...(payload.data ?? payload.rooms ?? []));
    cursor = nextRoomCursor(payload, seen);
  } while (cursor);
  return rooms;
}

export async function createRoom(name: string, description?: string): Promise<Room> {
  const response = await apiFetch("/api/v1/rooms", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });

  if (!response.ok) {
    throw new Error("Failed to create room");
  }

  const payload = (await response.json()) as { room: Room };
  return payload.room;
}

export async function bindXmtpGroup(roomId: string, groupId: string): Promise<void> {
  const response = await apiFetch(`/api/v1/rooms/${roomId}/xmtp-binding`, {
    method: "POST",
    body: JSON.stringify({ xmtp_group_id: groupId }),
  });
  if (response.status === 403) throw new Error("只有房主可以绑定加密群");
  if (response.status === 409) return; // 已绑定，幂等成功
  if (!response.ok) throw new Error("加密群绑定失败，请重试");
}
