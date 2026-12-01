export const ROOM_ATTACHMENT_FOCUS_EVENT = "parlor:room-attachment-focus";

export function focusRoomEncryptedAttachment(roomId: string, attachmentId: string): void {
  window.dispatchEvent(new CustomEvent(ROOM_ATTACHMENT_FOCUS_EVENT, {
    detail: { roomId, attachmentId },
  }));
}
