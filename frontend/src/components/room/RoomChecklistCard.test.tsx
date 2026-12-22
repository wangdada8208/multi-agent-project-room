// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useRoomChecklist } from "../../hooks/room/useRoomChecklist";
import { saveEncryptedRoomChecklist } from "../../lib/encryptedRoomChecklist";
import type { RoomChecklistItem } from "../../lib/domain/roomChecklist";
import { RoomChecklistCard, useRoomChecklistEditorState } from "./RoomChecklistCard";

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
  const editor = useRoomChecklistEditorState(roomId);
  return <RoomChecklistCard roomId={roomId} checklist={checklist} currentUserLabel="房主" editor={editor} />;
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
    await flushUntil(() => host.textContent?.includes("核对明天上线前") === true, "decrypted checklist item");
    expect(host.textContent).toContain("进行中");
    const firstItem = host.querySelector<HTMLElement>("[data-checklist-item-id='item-1']");
    expect(firstItem?.dataset.checklistAssignee).toBe("小助手");
    expect(firstItem?.querySelector<HTMLButtonElement>(".wb-checklist-item__action")?.dataset.checklistAction).toBe("advance");

    const sendReview = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.getAttribute("aria-label")?.startsWith("送去验收："));
    await act(async () => sendReview?.click());
    await flushUntil(() => host.textContent?.includes("等你验收") === true, "needs-review state");

    const accept = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.getAttribute("aria-label")?.startsWith("通过验收："));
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

  it("keeps an unsubmitted manual note when the responsive shell swaps containers", async () => {
    function ResponsiveProbe({ drawer }: { drawer: boolean }) {
      const checklist = useRoomChecklist({ roomId, identityAddress, keyMaterial });
      const editor = useRoomChecklistEditorState(roomId);
      const card = <RoomChecklistCard roomId={roomId} checklist={checklist} currentUserLabel="房主" editor={editor} />;
      return drawer ? <dialog open>{card}</dialog> : <aside>{card}</aside>;
    }

    act(() => root.render(<ResponsiveProbe drawer />));
    await flushUntil(() => Boolean(host.querySelector(".wb-checklist-card__add")), "manual entry");
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-checklist-card__add")?.click());
    const input = host.querySelector<HTMLInputElement>('input[aria-label="新待办内容"]');
    if (!input) throw new Error("Missing manual checklist input");
    setInput(input, "换窗口宽度前还没写完");

    act(() => root.render(<ResponsiveProbe drawer={false} />));
    const movedInput = host.querySelector<HTMLInputElement>('input[aria-label="新待办内容"]');
    expect(movedInput?.value).toBe("换窗口宽度前还没写完");
    const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "记下");
    expect(save?.disabled).toBe(false);
    await act(async () => save?.click());
    await flushUntil(() => host.textContent?.includes("换窗口宽度前还没写完") === true, "manual checklist item after container swap");
  });

  it("does not submit a manual or edited note while IME composition is being confirmed", async () => {
    act(() => root.render(<Probe />));
    await flushUntil(() => Boolean(host.querySelector(".wb-checklist-card__add")), "manual entry");
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-checklist-card__add")?.click());
    const input = host.querySelector<HTMLInputElement>('input[aria-label="新待办内容"]');
    const form = input?.closest("form");
    if (!input || !form) throw new Error("Missing manual checklist editor");
    setInput(input, "中文输入确认");

    await act(async () => {
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: true }));
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(host.querySelector('input[aria-label="新待办内容"]')).not.toBeNull();
    expect(host.textContent).not.toContain("中文输入确认");

    await act(async () => {
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: false }));
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await flushUntil(() => host.textContent?.includes("中文输入确认") === true, "manual item after composition ended");

    const edit = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.getAttribute("aria-label")?.startsWith("编辑这条待办：中文输入确认"));
    await act(async () => edit?.click());
    const editInput = host.querySelector<HTMLInputElement>('input[aria-label="编辑待办内容"]');
    const editForm = editInput?.closest("form");
    if (!editInput || !editForm) throw new Error("Missing checklist edit editor");
    setInput(editInput, "中文输入确认后收尾");
    await act(async () => {
      editInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: true }));
      editForm.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(host.querySelector('input[aria-label="编辑待办内容"]')).not.toBeNull();
    expect(host.textContent).not.toContain("中文输入确认后收尾");
  });


  it("shows a deterministic completion percentage beside the fixed-seed progress count", async () => {
    expect(await saveEncryptedRoomChecklist({
      roomId,
      identityAddress,
      keyMaterial,
      items: [
        storedItem({ id: "fixed-doing", title: "固定种子待办", status: "doing" }),
        storedItem({ id: "fixed-done", title: "固定种子已完成", status: "done" }),
      ],
    })).toBe(true);

    act(() => root.render(<Probe />));
    await flushUntil(() => host.textContent?.includes("固定种子待办") === true, "fixed-seed checklist items");

    expect(host.querySelector(".wb-checklist-card__count")?.textContent).toBe("1/2 · 50%");
    const progress = host.querySelector<HTMLProgressElement>('progress[aria-label="清单完成进度"]');
    expect(progress?.value).toBe(1);
    expect(progress?.max).toBe(2);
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

  it("shows 0 项 when checklist is empty and ready", async () => {
    act(() => root.render(<Probe />));
    await flushUntil(() => host.querySelector(".wb-checklist-card__count") !== null, "empty checklist count");
    expect(host.querySelector(".wb-checklist-card__count")?.textContent).toBe("0 项");
    expect(host.querySelector(".wb-checklist-card__count")?.getAttribute("data-complete")).toBeNull();
  });

  it("marks count data-complete=true when all items are done", async () => {
    expect(await saveEncryptedRoomChecklist({
      roomId,
      identityAddress,
      keyMaterial,
      items: [storedItem({ id: "done-only", title: "已全部完成", status: "done" })],
    })).toBe(true);
    act(() => root.render(<Probe />));
    await flushUntil(() => host.textContent?.includes("已全部完成") === true, "all-done checklist");
    const count = host.querySelector(".wb-checklist-card__count");
    expect(count?.textContent).toBe("1/1 · 100%");
    expect(host.querySelector(".wb-checklist-card__head")?.getAttribute("data-complete")).toBe("true");
  });

  it("deletes a checklist item and updates progress count immediately", async () => {
    expect(await saveEncryptedRoomChecklist({
      roomId,
      identityAddress,
      keyMaterial,
      items: [storedItem({ id: "del-1", title: "待移除条目", status: "doing" })],
    })).toBe(true);
    act(() => root.render(<Probe />));
    await flushUntil(() => host.textContent?.includes("待移除条目") === true, "item before remove");
    const del = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.getAttribute("aria-label")?.startsWith("删除这条待办：待移除条目"));
    await act(async () => del?.click());
    await flushUntil(() => host.querySelector(".wb-checklist-card__count")?.textContent === "0 项", "count after delete");
  });

  it("keeps RoomChecklistCard CSS free of raw hex and gradients", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/RoomChecklistCard.css`, "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
    expect(css).toContain("var(--jade)");
    expect(css).toContain("prefers-reduced-motion: reduce");
  });

  it("keeps checklist editor focus ring, sync hairline, and AA item meta text", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/RoomChecklistCard.css`, "utf8");
    expect(css).toMatch(/\.wb-checklist-card__editor input:focus-visible\s*\{[^}]*box-shadow:\s*var\(--focus-field\)/u);
    expect(css).toMatch(/\.wb-checklist-card__sync\s*\{[^}]*border:\s*1px solid var\(--border-1\)/u);
    expect(css).toMatch(/\.wb-checklist-item__main small\s*\{[^}]*color:\s*var\(--text-2\)/u);
  });
});
