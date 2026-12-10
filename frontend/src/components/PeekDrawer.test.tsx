// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PeekDrawer, isSpacePeekKey, type PeekItem } from "./PeekDrawer";

let host: HTMLDivElement;
let root: Root;

const ITEM: PeekItem = { id: "a1", who: "小王，想加入「项目房」", what: "加入房间一起协作", when: "2 分钟前", summary: "同意后能看到之后的对话，看不到以前的。" };

function keyDown(target: HTMLElement, key = " ") {
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
  Object.defineProperty(event, "target", { value: target });
  return event;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("isSpacePeekKey", () => {
  it("accepts Space on a plain row but never steals it from buttons or inputs", () => {
    const row = document.createElement("article");
    document.body.append(row);
    expect(isSpacePeekKey(new KeyboardEvent("keydown", { key: " " }), row)).toBe(true);
    const button = document.createElement("button");
    row.append(button);
    expect(isSpacePeekKey(new KeyboardEvent("keydown", { key: " " }), button)).toBe(false);
    const input = document.createElement("input");
    document.body.append(input);
    expect(isSpacePeekKey(new KeyboardEvent("keydown", { key: " " }), input)).toBe(false);
    const composing = new KeyboardEvent("keydown", { key: " " });
    Object.defineProperty(composing, "isComposing", { value: true });
    expect(isSpacePeekKey(composing, row)).toBe(false);
    row.remove();
    input.remove();
  });
});

describe("PeekDrawer", () => {
  it("renders who/what/when and routes decisions, restoring focus to the trigger row on close", () => {
    const onApprove = vi.fn();
    const onClose = vi.fn();
    const trigger = document.createElement("button");
    trigger.textContent = "原行";
    document.body.append(trigger);
    trigger.focus();
    act(() => root.render(<PeekDrawer open item={ITEM} onClose={onClose} onApprove={onApprove} />));
    expect(document.body.textContent).toContain("小王");
    expect(document.body.textContent).toContain("Esc");

    const approve = [...document.querySelectorAll("button")].find((b) => b.textContent === "同意");
    act(() => { approve?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    expect(onApprove).toHaveBeenCalledWith(ITEM);

    act(() => root.render(<PeekDrawer open={false} item={ITEM} onClose={onClose} onApprove={onApprove} />));
    expect(document.activeElement).toBe(trigger);
    trigger.remove();
  });

  it("locked rooms peek shows only the unlock hint with no content", () => {
    act(() => root.render(<PeekDrawer open item={{ ...ITEM, locked: true }} onClose={vi.fn()} />));
    expect(document.body.textContent).toContain("先解锁这把房间锁");
    expect(document.body.textContent).not.toContain("同意后能看到");
  });
});
