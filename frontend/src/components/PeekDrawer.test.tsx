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

  it("returns null when item is null and omits risk row when riskLabel is absent", () => {
    act(() => root.render(<PeekDrawer open item={null} onClose={vi.fn()} />));
    expect(document.querySelector(".wb-peek-drawer")).toBeNull();
    act(() => root.render(<PeekDrawer open item={ITEM} onClose={vi.fn()} />));
    expect(document.body.textContent).not.toContain("风险提示");
  });

  it("renders risk label and routes reject/later actions", () => {
    const onReject = vi.fn();
    const onLater = vi.fn();
    const risky: PeekItem = { ...ITEM, riskLabel: "需房主确认" };
    act(() => root.render(<PeekDrawer open item={risky} onClose={vi.fn()} onReject={onReject} onLater={onLater} />));
    expect(document.body.textContent).toContain("风险提示");
    expect(document.body.textContent).toContain("需房主确认");
    const buttons = [...document.querySelectorAll("button")];
    act(() => {
      buttons.find((b) => b.textContent === "拒绝")?.click();
      buttons.find((b) => b.textContent === "稍后")?.click();
    });
    expect(onReject).toHaveBeenCalledWith(risky);
    expect(onLater).toHaveBeenCalledWith(risky);
  });

  it("ignores Space key inside contenteditable or links", () => {
    const editable = document.createElement("div");
    editable.setAttribute("contenteditable", "true");
    document.body.append(editable);
    const link = document.createElement("a");
    link.href = "#";
    document.body.append(link);
    expect(isSpacePeekKey(keyDown(editable), editable)).toBe(false);
    expect(isSpacePeekKey(keyDown(link), link)).toBe(false);
    editable.remove();
    link.remove();
  });

  it("ignores IME keyCode 229, select, textarea, and role=button targets", () => {
    const row = document.createElement("article");
    const select = document.createElement("select");
    const textarea = document.createElement("textarea");
    const roleBtn = document.createElement("div");
    roleBtn.setAttribute("role", "button");
    document.body.append(row, select, textarea, roleBtn);

    const ime = new KeyboardEvent("keydown", { key: " " });
    Object.defineProperty(ime, "keyCode", { value: 229 });
    expect(isSpacePeekKey(ime, row)).toBe(false);
    expect(isSpacePeekKey(keyDown(select), select)).toBe(false);
    expect(isSpacePeekKey(keyDown(textarea), textarea)).toBe(false);
    expect(isSpacePeekKey(keyDown(roleBtn), roleBtn)).toBe(false);
    expect(isSpacePeekKey(keyDown(row, "Spacebar"), row)).toBe(true);
    expect(isSpacePeekKey(keyDown(row, "Enter"), row)).toBe(false);
    expect(isSpacePeekKey(new KeyboardEvent("keydown", { key: " " }), null)).toBe(false);

    row.remove();
    select.remove();
    textarea.remove();
    roleBtn.remove();
  });
});

describe("PeekDrawer Direction C contracts", () => {
  it("omits summary paragraph when summary is absent", () => {
    const minimal: PeekItem = { id: "m1", who: "林蔚", what: "查看进度", when: "刚刚" };
    act(() => root.render(<PeekDrawer open item={minimal} onClose={vi.fn()} />));
    expect(document.querySelector(".wb-peek__summary")).toBeNull();
  });

  it("does not leak summary, risk label, or action buttons when locked", () => {
    const locked: PeekItem = { ...ITEM, locked: true, riskLabel: "高风险" };
    act(() => root.render(<PeekDrawer open item={locked} onClose={vi.fn()} />));
    expect(document.querySelector(".wb-peek__locked")).not.toBeNull();
    expect(document.querySelector(".wb-peek__actions")).toBeNull();
    expect(document.body.textContent).not.toContain("高风险");
  });

  it("uses role=status for the locked banner and plain language without jargon", () => {
    act(() => root.render(<PeekDrawer open item={{ ...ITEM, locked: true }} onClose={vi.fn()} />));
    expect(document.querySelector('.wb-peek__locked[role="status"]')).not.toBeNull();
    expect(document.body.textContent).not.toMatch(/XMTP|MCP|token|vault|ciphertext/iu);
  });

  it("keeps PeekDrawer.css free of bare hex colors and gradients with crisp 1px borders", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const css: unknown = fs.readFileSync("src/components/PeekDrawer.css", "utf8");
    if (typeof css !== "string") throw new Error("could not read PeekDrawer.css");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/i);
    expect(css).toContain("border-left: 1px solid var(--border-2);");
    expect(css).toMatch(/\.wb-peek__facts\s*\{[^}]*border:\s*1px solid var\(--border-1\)/u);
    expect(css).toContain("min-height: 44px;");
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  });
});
