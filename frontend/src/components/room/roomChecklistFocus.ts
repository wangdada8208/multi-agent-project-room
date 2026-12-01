export const ROOM_CHECKLIST_FOCUS_EVENT = "parlor:room-checklist-focus";

export function focusRoomChecklistItem(roomId: string, itemId: string): void {
  window.dispatchEvent(new CustomEvent(ROOM_CHECKLIST_FOCUS_EVENT, {
    detail: { roomId, itemId },
  }));
}

export function openRoomChecklist(roomId: string): void {
  window.dispatchEvent(new CustomEvent(ROOM_CHECKLIST_FOCUS_EVENT, {
    detail: { roomId },
  }));
}
