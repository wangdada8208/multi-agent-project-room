// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  parseRoomChecklistEventEnvelope,
  eventForChecklistItem,
  type RoomChecklistItem,
} from "../../lib/domain/roomChecklist";
import {
  loadEncryptedRoomChecklist,
  receiveRoomChecklistEvent,
  registerRoomChecklistTransport,
  roomChecklistStorageKey,
  saveEncryptedRoomChecklist,
} from "../../lib/encryptedRoomChecklist";
import { useRoomChecklist, type RoomChecklistController } from "./useRoomChecklist";

const identityAddress = "0xabc00000000000000000000000000000000000aa";
const keyMaterial = "checklist-sync-test-key";
const allowPublishGate = { check: async () => ({ canPublish: true }) };
const now = "2026-12-01T00:00:00.000Z";
let host: HTMLDivElement;
let root: Root;

async function flush(times = 5) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

async function flushUntil(check: () => boolean, description: string) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 2000) throw new Error(`Timed out waiting for ${description}`);
    await flush(1);
  }
}

function legacyItem(title: string): RoomChecklistItem {
  return { id: `legacy-${title}`, title, assigneeLabel: "我", status: "doing", createdAt: now, updatedAt: now };
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("useRoomChecklist encrypted room synchronization", () => {
  it("publishes structured events and applies a higher-version remote acceptance", async () => {
    const roomId = "room-checklist-sync-live";
    const sent: string[] = [];
    const unregister = registerRoomChecklistTransport("group-live", {
      sendText: vi.fn(async (content: string) => {
        sent.push(content);
        return "wire-id";
      }),
    });
    let latest: RoomChecklistController | undefined;
    function Probe() {
      latest = useRoomChecklist({ roomId, identityAddress, keyMaterial, xmtpGroupId: "group-live", publishGate: allowPublishGate });
      return null;
    }
    act(() => root.render(<Probe />));
    await flushUntil(() => latest?.state === "ready", "checklist ready");

    await act(async () => {
      expect(latest?.addItem({ title: "核对双端同步", assigneeLabel: "我", sourceMessageId: "source-1" })).toBeTruthy();
    });
    await flushUntil(() => sent.length === 1, "wire event sent");
    const outgoing = parseRoomChecklistEventEnvelope(sent[0]);
    expect(outgoing).toMatchObject({
      roomId,
      itemId: latest?.items[0]?.id,
      sourceMessageId: "source-1",
      title: "核对双端同步",
      assignee: "我",
      status: "open",
      actor: identityAddress,
      version: 1,
      deleted: false,
    });
    expect(sent[0]).not.toContain("普通聊天");

    const forged = eventForChecklistItem({
      item: { ...latest!.items[0], status: "done" },
      roomId,
      eventId: "forged-cross-group-1",
      actor: "forged-actor",
      updatedAt: "2026-12-01T00:02:00.000Z",
      version: 3,
    });
    act(() => receiveRoomChecklistEvent(forged, {
      physicalGroupId: "another-physical-group",
      senderInboxId: "inbox-remote-authenticated-1",
    }));
    await flush(2);
    expect(latest?.items[0]?.status).toBe("doing");

    const accepted = eventForChecklistItem({
      item: { ...latest!.items[0], status: "done" },
      roomId,
      eventId: "remote-accept-1",
      actor: "0xdef00000000000000000000000000000000000bb",
      updatedAt: "2026-12-01T00:01:00.000Z",
      version: 2,
    });
    act(() => receiveRoomChecklistEvent(accepted, {
      physicalGroupId: "group-live",
      senderInboxId: "inbox-remote-authenticated-1",
    }));
    await flushUntil(() => latest?.items[0]?.status === "done", "remote acceptance applied");
    expect(latest!.items[0]!.actor).toBe("inbox-remote-authenticated-1");
    unregister();
  });

  it("migrates legacy local items only when the user confirms and keeps them out of plaintext storage", async () => {
    const roomId = "room-checklist-sync-migrate";
    expect(await saveEncryptedRoomChecklist({ roomId, identityAddress, keyMaterial, items: [legacyItem("旧设备待办")] })).toBe(true);
    const sent: string[] = [];
    const unregister = registerRoomChecklistTransport("group-migrate", {
      sendText: vi.fn(async (content: string) => {
        sent.push(content);
        return "wire-id";
      }),
    });
    let latest: RoomChecklistController | undefined;
    function Probe() {
      latest = useRoomChecklist({ roomId, identityAddress, keyMaterial, xmtpGroupId: "group-migrate", publishGate: allowPublishGate });
      return null;
    }
    act(() => root.render(<Probe />));
    await flushUntil(() => latest?.state === "ready", "legacy checklist ready");
    expect(latest!.legacyCount).toBe(1);
    expect(sent).toEqual([]);

    await act(async () => {
      expect(await latest!.syncLegacyItems()).toBe(true);
    });
    await flushUntil(() => latest?.legacyCount === 0 && latest?.syncState === "idle", "legacy migration synced");
    expect(sent).toHaveLength(1);
    expect(parseRoomChecklistEventEnvelope(sent[0])).toMatchObject({ title: "旧设备待办", status: "open" });
    const stored = Object.keys(localStorage).map((key) => localStorage.getItem(key) ?? "").join("\n");
    expect(stored).not.toContain("旧设备待办");
    unregister();
  });


  it("fail-closes encrypted checklist publishing when no revocation gate is wired", async () => {
    const roomId = "room-checklist-missing-gate";
    const sendText = vi.fn(async (_content: string) => "wire-id");
    const unregister = registerRoomChecklistTransport("group-missing-gate", { sendText });
    let latest: RoomChecklistController | undefined;
    function Probe() {
      latest = useRoomChecklist({ roomId, identityAddress, keyMaterial, xmtpGroupId: "group-missing-gate" });
      return null;
    }
    act(() => root.render(<Probe />));
    await flushUntil(() => latest?.state === "ready", "unguarded checklist ready");
    await act(async () => {
      expect(latest?.addItem({ title: "没有门禁就不能发出", assigneeLabel: "我" })).toBeTruthy();
    });
    await flushUntil(() => latest?.syncState === "failed", "unguarded checklist blocked");
    expect(sendText).not.toHaveBeenCalled();
    expect(latest?.syncBlockReason).toContain("安全核对");
    unregister();
  });

  it("encrypts the offline outbox, clears it on lock, replays after unlock and online recovery, and converges duplicates", async () => {
    const roomId = "room-checklist-offline-outbox";
    const groupId = "group-offline-outbox";
    const sent: string[] = [];
    let offline = true;
    const sendText = vi.fn(async (content: string) => {
      if (offline) throw new Error("offline");
      sent.push(content);
      return "wire-id";
    });
    const unregister = registerRoomChecklistTransport(groupId, { sendText });
    let latest: RoomChecklistController | undefined;
    function Probe({ material }: { material: string | null }) {
      latest = useRoomChecklist({ roomId, identityAddress, keyMaterial: material, xmtpGroupId: groupId, publishGate: allowPublishGate });
      return null;
    }

    act(() => root.render(<Probe material={keyMaterial} />));
    await flushUntil(() => latest?.state === "ready", "offline checklist ready");
    await act(async () => {
      expect(latest?.addItem({ title: "离线也要续发的事项", assigneeLabel: "我" })).toBeTruthy();
    });
    await flushUntil(() => latest?.syncState === "failed", "offline publish failure");
    expect(sendText).toHaveBeenCalled();
    expect(localStorage.getItem(roomChecklistStorageKey({ roomId, identityAddress })) ?? "").not.toContain("离线也要续发的事项");

    act(() => root.render(<Probe material={null} />));
    expect(latest?.state).toBe("locked");
    expect(latest?.items).toEqual([]);

    act(() => root.render(<Probe material={keyMaterial} />));
    await flushUntil(() => latest?.state === "ready" && latest.items.some((item) => item.title === "离线也要续发的事项"), "pending outbox restored");
    await flushUntil(() => latest?.syncState === "failed", "restored outbox still offline");
    expect(sent).toEqual([]);

    offline = false;
    act(() => window.dispatchEvent(new Event("online")));
    await flushUntil(() => sent.length === 1, "offline outbox replayed once online");
    const replayed = parseRoomChecklistEventEnvelope(sent[0]);
    expect(replayed).toMatchObject({ roomId, title: "离线也要续发的事项" });
    await flushUntil(() => latest?.syncState === "idle", "outbox confirmed by transport");

    for (let index = 0; index < 2; index += 1) {
      act(() => receiveRoomChecklistEvent(replayed!, {
        physicalGroupId: groupId,
        senderInboxId: "inbox-own-authenticated",
      }));
    }
    await flush(2);
    expect(latest?.items.filter((item) => item.title === "离线也要续发的事项")).toHaveLength(1);
    const snapshot = await loadEncryptedRoomChecklist({ roomId, identityAddress, keyMaterial });
    expect(snapshot?.pendingEvents).toEqual([]);
    unregister();
  });
});
