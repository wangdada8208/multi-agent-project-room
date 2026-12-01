export const ROOM_COMPOSER_WRITE_EVENT = "parlor:room-composer-write";

export function writeToRoomComposer(roomId: string, text: string): void {
  window.dispatchEvent(new CustomEvent(ROOM_COMPOSER_WRITE_EVENT, {
    detail: { roomId, text },
  }));
}
