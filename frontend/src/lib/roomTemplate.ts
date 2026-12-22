import type { Room } from "../types/chat";
import { isValidTemplateKey, normalizeNonEmptyId } from "../domain/xmtpE2eeAndSeatSyncGuards";

const storageKey = (id: string) => `mapr-room-template:${id}`;

export function rememberRoomTemplate(room: Room, templateKey: string) {
  const safeRoomId = normalizeNonEmptyId(room.id, 256);
  if (!safeRoomId || !isValidTemplateKey(templateKey)) return;
  try {
    sessionStorage.setItem(storageKey(safeRoomId), templateKey);
  } catch {
    // A template label is optional when storage is unavailable.
  }
}

export function roomTemplateKey(room: Room | undefined): string | undefined {
  if (!room) return undefined;
  const serverKey = room.settings_json?.template_key;
  if (serverKey !== undefined && !isValidTemplateKey(serverKey)) return undefined;
  if (typeof serverKey === "string" && serverKey.length) return serverKey;
  if (!normalizeNonEmptyId(room.id, 256)) return undefined;
  try {
    const stored = sessionStorage.getItem(storageKey(room.id));
    if (!isValidTemplateKey(stored)) return undefined;
    return sessionStorage.getItem(storageKey(room.id)) ?? undefined;
  } catch {
    return undefined;
  }
}
