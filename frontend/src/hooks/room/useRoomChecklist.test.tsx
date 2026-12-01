// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { roomChecklistStorageKey, saveEncryptedRoomChecklist } from "../../lib/encryptedRoomChecklist";
import type { RoomChecklistItem } from "../../lib/domain/roomChecklist";
import { addItemToActiveRoomChecklist, useRoomChecklist, type RoomChecklistController } from "./useRoomChecklist";

const identityAddress = "0xabc00000000000000000000000000000000000aa";
const keyMaterial = "checklist-shared-key-material";
const now = "2026-11-30T00:00:00.000Z";

let host: HTMLDivElement;
let root: Root;

function item(title: string): RoomChecklistItem {
  return { id: `id-${title}`, title, assigneeLabel: "我", status: "doing", createdAt: now, updatedAt: now };
}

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

function storedValue(roomId: string): string {
  return localStorage.getItem(roomChecklistStorageKey({ roomId, identityAddress })) ?? "";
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

describe("useRoomChecklist shared scope store", () => {
  it("keeps multiple hook instances synchronized and persists ciphertext only", async () => {
    const roomId = "room-checklist-shared";
    const controllers: RoomChecklistController[] = [];
    function Probe() {
      const first = useRoomChecklist({ roomId, identityAddress, keyMaterial });
      const second = useRoomChecklist({ roomId, identityAddress, keyMaterial });
      controllers[0] = first;
      controllers[1] = second;
      return null;
    }

    act(() => root.render(<Probe />));
    await flushUntil(() => controllers[0]?.state === "ready" && controllers[1]?.state === "ready", "both checklist instances ready");

    let added: RoomChecklistItem | null = null;
    await act(async () => {
      added = controllers[0].addItem({ title: "核对价格口径", assigneeLabel: "我" });
    });
    expect(added).toMatchObject({ title: "核对价格口径" });
    expect(controllers[0].items.map((entry) => entry.title)).toContain("核对价格口径");
    expect(controllers[1].items.map((entry) => entry.title)).toContain("核对价格口径");

    await flushUntil(() => Boolean(storedValue(roomId)), "encrypted checklist write");
    const stored = storedValue(roomId);
    expect(stored).not.toContain("核对价格口径");
    expect(JSON.parse(stored)).toMatchObject({ v: 1 });
    expect(JSON.parse(stored).iv).toMatch(/^0x[0-9a-f]+$/u);
    expect(JSON.parse(stored).ct).toMatch(/^0x[0-9a-f]+$/u);
  });

  it("uses one decrypting load for two subscribers in the same scope", async () => {
    const roomId = "room-checklist-single-load";
    expect(await saveEncryptedRoomChecklist({
      roomId, identityAddress, keyMaterial, items: [item("已保存的事")],
    })).toBe(true);
    const originalDecrypt = crypto.subtle.decrypt.bind(crypto.subtle);
    const decrypts = vi.spyOn(crypto.subtle, "decrypt").mockImplementation((algorithm, key, data) => originalDecrypt(algorithm, key, data));
    const controllers: RoomChecklistController[] = [];
    function Probe() {
      controllers[0] = useRoomChecklist({ roomId, identityAddress, keyMaterial });
      controllers[1] = useRoomChecklist({ roomId, identityAddress, keyMaterial });
      return null;
    }

    act(() => root.render(<Probe />));
    await flushUntil(() => controllers[0]?.items.length === 1 && controllers[1]?.items.length === 1, "shared checklist load");
    expect(decrypts).toHaveBeenCalledTimes(1);
  });

  it("clears plaintext immediately on lock and restores it only after a later unlock", async () => {
    const roomId = "room-checklist-lock-reload";
    expect(await saveEncryptedRoomChecklist({
      roomId, identityAddress, keyMaterial, items: [item("锁定前记住的事")],
    })).toBe(true);
    let latest: RoomChecklistController | undefined;
    function Probe({ material }: { material: string | null }) {
      latest = useRoomChecklist({ roomId, identityAddress, keyMaterial: material });
      return <output>{latest.items.map((entry) => entry.title).join(",")}</output>;
    }

    act(() => root.render(<Probe material={keyMaterial} />));
    await flushUntil(() => host.textContent?.includes("锁定前记住的事") === true, "decrypted checklist item");
    expect(latest?.state).toBe("ready");

    act(() => root.render(<Probe material={null} />));
    expect(latest?.state).toBe("locked");
    expect(latest?.items).toEqual([]);
    expect(host.textContent).not.toContain("锁定前记住的事");
    await flush();
    expect(latest?.state).toBe("locked");
    expect(latest?.items).toEqual([]);

    act(() => root.render(<Probe material={keyMaterial} />));
    expect(latest?.state).not.toBe("ready");
    await flushUntil(() => host.textContent?.includes("锁定前记住的事") === true, "checklist reload after unlock");
    expect(latest?.items.map((entry) => entry.title)).toEqual(["锁定前记住的事"]);
  });

  it("deduplicates attachment entries by their stable key instead of blocking a repeated file name", async () => {
    const roomId = "room-checklist-attachment-dedupe";
    let latest: RoomChecklistController | undefined;
    function Probe() {
      latest = useRoomChecklist({ roomId, identityAddress, keyMaterial });
      return null;
    }
    act(() => root.render(<Probe />));
    await flushUntil(() => latest?.state === "ready", "checklist ready");

    const draft = { title: "验收代码变更：same.diff", assigneeLabel: "我" };
    await act(async () => {
      expect(addItemToActiveRoomChecklist(roomId, draft, { dedupeKey: "first-id" })?.kind).toBe("added");
      expect(addItemToActiveRoomChecklist(roomId, draft, { dedupeKey: "first-id" })?.kind).toBe("existing");
      expect(addItemToActiveRoomChecklist(roomId, draft, { dedupeKey: "second-id" })?.kind).toBe("added");
    });
    await flush();
    expect(latest?.items).toHaveLength(2);
    expect(new Set(latest?.items.map((entry) => entry.id))).toEqual(new Set(["attachment-first-id", "attachment-second-id"]));
  });
});
