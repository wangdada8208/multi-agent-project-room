import { isValidFocusIdentifier } from "../../domain/streamingMarkdownAndComposerUx";

export const ROOM_CHECKLIST_FOCUS_EVENT = "parlor:room-checklist-focus";

export function focusRoomChecklistItem(roomId: string, itemId: string): void {
  if (typeof window === "undefined") return;
  if (!isValidFocusIdentifier(roomId) || !isValidFocusIdentifier(itemId)) return;
  window.dispatchEvent(new CustomEvent(ROOM_CHECKLIST_FOCUS_EVENT, {
    detail: { roomId, itemId },
  }));
}

export function openRoomChecklist(roomId: string): void {
  if (typeof window === "undefined") return;
  if (!isValidFocusIdentifier(roomId)) return;
  window.dispatchEvent(new CustomEvent(ROOM_CHECKLIST_FOCUS_EVENT, {
    detail: { roomId },
  }));
}
