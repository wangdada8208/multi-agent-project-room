import { isValidFocusIdentifier } from "../../domain/streamingMarkdownAndComposerUx";

export const ROOM_ATTACHMENT_FOCUS_EVENT = "parlor:room-attachment-focus";

export function focusRoomEncryptedAttachment(roomId: string, attachmentId: string): void {
  if (typeof window === "undefined") return;
  if (!isValidFocusIdentifier(roomId) || !isValidFocusIdentifier(attachmentId)) return;
  window.dispatchEvent(new CustomEvent(ROOM_ATTACHMENT_FOCUS_EVENT, {
    detail: { roomId, attachmentId },
  }));
}
