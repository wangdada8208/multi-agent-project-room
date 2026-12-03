// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import {
  loadEncryptedRoomChecklist,
  roomChecklistStorageKey,
  saveEncryptedRoomChecklist,
} from "./encryptedRoomChecklist";
import { eventForChecklistItem, type RoomChecklistItem } from "./domain/roomChecklist";

const scope = { roomId: "room-checklist", identityAddress: "0xABC0000000000000000000000000000000000001" };
const keyMaterial = "checklist-test-key-material";

function item(title: string, id = title): RoomChecklistItem {
  const now = "2026-11-29T12:00:00.000Z";
  return { id, title, assigneeLabel: "小助手", status: "doing", createdAt: now, updatedAt: now };
}

afterEach(() => {
  localStorage.clear();
});

describe("encrypted room checklist storage", () => {
  it("stores only ciphertext and restores the exact checklist items", async () => {
    const items = [item("核对邀请链接"), item("验收上线说明", "验收上线说明-id")];
    expect(await saveEncryptedRoomChecklist({ ...scope, keyMaterial, items })).toBe(true);

    const storageKey = roomChecklistStorageKey(scope);
    const raw = localStorage.getItem(storageKey) ?? "";
    expect(raw).toBeTruthy();
    expect(raw).not.toContain("核对邀请链接");
    expect(raw).not.toContain("验收上线说明");
    expect(JSON.parse(raw)).toMatchObject({ v: 1 });

    const snapshot = await loadEncryptedRoomChecklist({ ...scope, keyMaterial });
    expect(snapshot?.items.map((entry) => ({ ...entry, version: undefined, actor: undefined, sourceMessageId: undefined, origin: undefined }))).toEqual(items);
  });

  it("keeps rooms isolated and cannot decrypt with another key", async () => {
    const items = [item("房间一事项")];
    expect(await saveEncryptedRoomChecklist({ ...scope, keyMaterial, items })).toBe(true);
    expect(await loadEncryptedRoomChecklist({ ...scope, roomId: "room-two", keyMaterial })).toBeNull();
    const otherIdentity = { ...scope, identityAddress: "0xabc0000000000000000000000000000000000002" };
    localStorage.setItem(roomChecklistStorageKey(otherIdentity), localStorage.getItem(roomChecklistStorageKey(scope)) ?? "");
    expect(await loadEncryptedRoomChecklist({ ...otherIdentity, keyMaterial })).toBeNull();
    expect(localStorage.getItem(roomChecklistStorageKey(otherIdentity))).toBeNull();
    expect(await loadEncryptedRoomChecklist({ ...scope, keyMaterial: "wrong-material" })).toBeNull();
    expect(localStorage.getItem(roomChecklistStorageKey(scope))).toBeNull();
  });

  it("serializes rapid writes so a stale ciphertext cannot resurrect a deleted item", async () => {
    const first = saveEncryptedRoomChecklist({ ...scope, keyMaterial, items: [item("先记一件")] });
    const second = saveEncryptedRoomChecklist({ ...scope, keyMaterial, items: [] });
    expect(await Promise.all([first, second])).toEqual([true, true]);
    expect(localStorage.getItem(roomChecklistStorageKey(scope))).toBeNull();
    expect(await loadEncryptedRoomChecklist({ ...scope, keyMaterial })).toBeNull();
  });


  it("persists pending shared events only inside ciphertext and restores them for replay", async () => {
    const pendingItem = item("离线待发事项", "pending-item-1");
    const pendingEvent = eventForChecklistItem({
      item: { ...pendingItem, origin: "shared" },
      roomId: scope.roomId,
      eventId: "pending-event-1",
      actor: scope.identityAddress,
      version: 1,
    });
    expect(await saveEncryptedRoomChecklist({
      ...scope,
      keyMaterial,
      items: [pendingItem],
      sharedEvents: [pendingEvent],
      pendingEvents: [pendingEvent],
    })).toBe(true);
    const raw = localStorage.getItem(roomChecklistStorageKey(scope)) ?? "";
    expect(raw).not.toContain("离线待发事项");
    expect(raw).not.toContain("pending-event-1");
    const snapshot = await loadEncryptedRoomChecklist({ ...scope, keyMaterial });
    expect(snapshot?.pendingEvents).toEqual([pendingEvent]);
  });

  it("drops malformed ciphertext instead of exposing partial data", async () => {
    localStorage.setItem(roomChecklistStorageKey(scope), JSON.stringify({ v: 1, iv: "bad", ct: "bad" }));
    expect(await loadEncryptedRoomChecklist({ ...scope, keyMaterial })).toBeNull();
    expect(localStorage.getItem(roomChecklistStorageKey(scope))).toBeNull();
  });
});
