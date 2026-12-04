// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useRoomChecklist } from "../../hooks/room/useRoomChecklist";
import { saveEncryptedRoomChecklist } from "../../lib/encryptedRoomChecklist";
import type { RoomChecklistItem } from "../../lib/domain/roomChecklist";
import { RoomChecklistCard } from "./RoomChecklistCard";

const roomId = "room-checklist-ui";
const identityAddress = "0xabc0000000000000000000000000000000000009";
const keyMaterial = "checklist-ui-key-material";
const now = "2026-11-29T12:00:00.000Z";

let host: HTMLDivElement;
let root: Root;

function storedItem(overrides?: Partial<RoomChecklistItem>): RoomChecklistItem {
  return {
    id: "item-1",
    title: "核对明天上线前的最后两件事",
    assigneeLabel: "小助手",
    status: "doing",
    createdAt: now,
    updatedAt: now,
    ...overrides,
  };
}

function Probe({ locked = false }: { locked?: boolean }) {
  const checklist = useRoomChecklist({ roomId, identityAddress, keyMaterial: locked ? null : keyMaterial });
  return <RoomChecklistCard roomId={roomId} checklist={checklist} currentUserLabel="房主" />;
}

async function flushUntil(check: () => boolean, description: string) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 2000) throw new Error(`Timed out waiting for ${description}`);
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

function setInput(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  if (!setter) throw new Error("Missing input setter");
  act(() => {
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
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
  vi.unstubAllGlobals();
});

describe("RoomChecklistCard", () => {
  it("decrypts items locally, advances the review loop, and keeps plaintext out of storage", async () => {
    expect(await saveEncryptedRoomChecklist({
      roomId, identityAddress, keyMaterial, items: [storedItem()],
    })).toBe(true);
    act(() => root.render(<Probe />));
    await flushUntil(() => Boolean(host.querySelector(".wb-checklist-card--open")), "expanded checklist panel");
    const summaryToggle = host.querySelector<HTMLButtonElement>(".wb-checklist-card__summary");
    expect(summaryToggle?.getAttribute("aria-expanded")).toBe("true");
    await act(async () => summaryToggle?.click());
    expect(summaryToggle?.getAttribute("aria-expanded")).toBe("false");
    expect(host.querySelector(".wb-checklist-card--closed")).not.toBeNull();
    expect(host.querySelector(".wb-checklist-card__body")).toBeNull();
    await act(async () => summaryToggle?.click());
    expect(summaryToggle?.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelector(".wb-checklist-card--open")).not.toBeNull();
    await flushUntil(() => host.textContent?.includes("核对明天上线前") === true, "decrypted checklist item");
    expect(host.textContent).toContain("进行中");
    expect(host.querySelector('[role="checkbox"]')).not.toBeNull();

    const sendReview = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "送去验收");
    await act(async () => sendReview?.click());
    await flushUntil(() => host.textContent?.includes("等你验收") === true, "needs-review state");

    const accept = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "通过验收");
    await act(async () => accept?.click());
    await flushUntil(() => host.textContent?.includes("已通过") === true, "done state");

    const stored = Object.keys(localStorage).filter((key) => key.startsWith("mapr-room-checklist-v1"))
      .map((key) => localStorage.getItem(key)).join("\n");
    expect(stored).not.toContain("核对明天上线前");
    expect(host.textContent).not.toMatch(/XMTP|MCP|Webhook|Hub|scope|0x|vault|Agent/iu);
  });

  it("adds a manual note through the quiet entry", async () => {
    act(() => root.render(<Probe />));
    await flushUntil(() => Boolean(host.querySelector(".wb-checklist-card__add")), "manual entry");
    const add = host.querySelector<HTMLButtonElement>(".wb-checklist-card__add");
    await act(async () => add?.click());
    const input = host.querySelector<HTMLInputElement>('input[aria-label="新待办内容"]');
    if (!input) throw new Error("Missing manual checklist input");
    setInput(input, "周五前确认同事反馈");
    const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "记下");
    await act(async () => save?.click());
    await flushUntil(() => host.textContent?.includes("周五前确认同事反馈") === true, "manual checklist item");
    expect(host.textContent).toContain("交给 房主");

    const edit = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.getAttribute("aria-label")?.startsWith("编辑这条待办：周五前确认同事反馈"));
    await act(async () => edit?.click());
    const editInput = host.querySelector<HTMLInputElement>('input[aria-label="编辑待办内容"]');
    if (!editInput) throw new Error("Missing checklist edit input");
    setInput(editInput, "周五前确认同事反馈并收尾");
    const saveEdit = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "保存");
    await act(async () => saveEdit?.click());
    await flushUntil(() => host.textContent?.includes("周五前确认同事反馈并收尾") === true, "edited checklist item");
  });

  it("shows only a locked quiet card without exposing stored plaintext", async () => {
    expect(await saveEncryptedRoomChecklist({
      roomId, identityAddress, keyMaterial, items: [storedItem({ title: "锁住以后不能显示" })],
    })).toBe(true);
    act(() => root.render(<Probe locked />));
    await flushUntil(() => host.textContent?.includes("解锁后可见") === true, "locked checklist state");
    expect(host.textContent).not.toContain("锁住以后不能显示");
    expect(host.querySelector(".wb-checklist-card__add")).toBeNull();
  });
});
