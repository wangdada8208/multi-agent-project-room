import {
  clampComposerWritePayload,
  isValidFocusIdentifier,
} from "../../domain/streamingMarkdownAndComposerUx";

export const ROOM_COMPOSER_WRITE_EVENT = "parlor:room-composer-write";

export function writeToRoomComposer(roomId: string, text: string): void {
  if (typeof window === "undefined") return;
  if (!isValidFocusIdentifier(roomId)) return;
  const safeText = clampComposerWritePayload(text);
  window.dispatchEvent(new CustomEvent(ROOM_COMPOSER_WRITE_EVENT, {
    detail: { roomId, text: safeText },
  }));
}
