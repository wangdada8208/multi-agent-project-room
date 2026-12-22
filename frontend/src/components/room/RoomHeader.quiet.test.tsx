// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ROOM_QUIET_UNTIL_OPEN_SENTINEL } from "../../lib/domain/roomQuiet";
import { RoomHeader } from "./RoomHeader";

let container: HTMLDivElement;
let root: Root;

function renderHeader(quietUntil: number | null, onQuietUntilChange = vi.fn()) {
  act(() => root.render(<MemoryRouter><RoomHeader
    name="产品讨论"
    avatars={[]}
    pending={2}
    inspector={false}
    notifications={false}
    searchOpen={false}
    quietUntil={quietUntil}
    onQuietUntilChange={onQuietUntilChange}
    onSearch={vi.fn()}
    onNotify={vi.fn()}
    onInvite={vi.fn()}
    onMembers={vi.fn()}
    onInspector={vi.fn()}
  /></MemoryRouter>));
  return onQuietUntilChange;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe("RoomHeader room quiet menu", () => {
  it("offers quiet for one hour or until the room is opened again", () => {
    const onChange = renderHeader(null);
    const trigger = container.querySelector<HTMLButtonElement>("button[aria-label='房间安静设置']");
    expect(trigger).not.toBeNull();
    act(() => trigger?.click());
    const menu = document.body.querySelector(".wb-room-quiet__menu");
    expect(menu?.parentElement).toBe(document.body);
    expect(container.querySelector(".wb-room-quiet__menu")).toBeNull();
    const items = [...document.body.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")];
    expect(items.map((item) => item.textContent?.trim())).toEqual(["安静 1 小时", "安静到我打开它"]);
    const before = Date.now();
    act(() => items[0].click());
    expect(onChange).toHaveBeenCalledTimes(1);
    const until = (onChange as ReturnType<typeof vi.fn>).mock.calls[0][0] as number;
    expect(until).toBeGreaterThanOrEqual(before + 3_600_000 - 1000);
    expect(until).toBeLessThanOrEqual(Date.now() + 3_600_000 + 1000);
  });

  it("sends the until-open sentinel and keeps the pending-approval dot visible", () => {
    const onChange = renderHeader(ROOM_QUIET_UNTIL_OPEN_SENTINEL);
    // 高风险待拍板红点在安静时仍然显示。
    expect(container.querySelector(".wb-room-more__dot")).not.toBeNull();
    const trigger = container.querySelector<HTMLButtonElement>("button[aria-label^='房间安静设置']");
    act(() => trigger?.click());
    expect(document.body.textContent).toContain("等你拍板的高风险事项仍会提醒");
    const untilOpen = [...document.body.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")]
      .find((item) => item.textContent?.trim() === "安静到我打开它");
    act(() => untilOpen?.click());
    expect(onChange).toHaveBeenCalledWith(ROOM_QUIET_UNTIL_OPEN_SENTINEL);
  });

  it("hides the quiet entry entirely when no change handler is wired (locked room)", () => {
    act(() => root.render(<MemoryRouter><RoomHeader
      name="产品讨论" avatars={[]} pending={0} inspector={false} notifications={false} searchOpen={false}
      onSearch={vi.fn()} onNotify={vi.fn()} onInvite={vi.fn()} onMembers={vi.fn()} onInspector={vi.fn()}
    /></MemoryRouter>));
    expect(container.querySelector(".wb-room-quiet")).toBeNull();
  });

  it("collapses secondary actions into overflow menu on <= 480px compact mobile viewport", () => {
    const listeners = new Set<() => void>();
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("480px"),
      media: query,
      addEventListener: (_event: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_event: string, listener: () => void) => listeners.delete(listener),
    }));
    const onMembers = vi.fn();
    const onInvite = vi.fn();
    const onChecklist = vi.fn();
    const onQuietChange = vi.fn();

    act(() => root.render(<MemoryRouter><RoomHeader
      name="发布冲刺 · 登录修复"
      avatars={[{ id: "user-1", name: "王达", actor: "me" }]}
      pending={1}
      inspector={false}
      notifications={false}
      searchOpen={false}
      quietUntil={null}
      checklist={{ open: false, id: "cl-1", done: 1, total: 3, onToggle: onChecklist }}
      onQuietUntilChange={onQuietChange}
      onSearch={vi.fn()}
      onNotify={vi.fn()}
      onInvite={onInvite}
      onMembers={onMembers}
      onInspector={vi.fn()}
    /></MemoryRouter>));

    expect(container.querySelector(".wb-head-members")).toBeNull();
    expect(container.querySelector(".wb-checklist-toggle")).toBeNull();
    expect(container.querySelector("[data-room-search-trigger]")).not.toBeNull();
    expect(container.querySelector(".wb-room-more__dot")).not.toBeNull();

    const overflow = container.querySelector<HTMLButtonElement>("button[aria-label='更多房间功能']");
    expect(overflow).not.toBeNull();
    act(() => overflow?.click());
    expect(document.body.querySelector(".wb-room-quiet__menu")?.parentElement).toBe(document.body);
    const items = [...document.body.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")];
    const labels = items.map((item) => item.textContent?.trim());
    expect(labels).toContain("打开成员（1）");
    expect(labels).toContain("邀请成员或助手");
    expect(labels).toContain("清单（1/3）");
    expect(labels).toContain("安静 1 小时");
    expect(labels).toContain("安静到我打开它");

    act(() => items.find((item) => item.textContent?.includes("打开成员"))?.click());
    expect(onMembers).toHaveBeenCalledTimes(1);
    expect(document.body.querySelector(".wb-room-quiet__menu")).toBeNull();

    act(() => overflow?.click());
    act(() => [...document.body.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")]
      .find((item) => item.textContent?.includes("邀请成员或助手"))?.click());
    expect(onInvite).toHaveBeenCalledTimes(1);

    act(() => overflow?.click());
    act(() => [...document.body.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")]
      .find((item) => item.textContent?.includes("清单"))?.click());
    expect(onChecklist).toHaveBeenCalledTimes(1);
  });

  it("closes the compact overflow menu on Escape while ignoring IME composition", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("480px"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    act(() => root.render(<MemoryRouter><RoomHeader
      name="发布冲刺 · 登录修复"
      avatars={[]}
      pending={0}
      inspector={false}
      notifications={false}
      searchOpen={false}
      onSearch={vi.fn()}
      onNotify={vi.fn()}
      onInvite={vi.fn()}
      onMembers={vi.fn()}
      onInspector={vi.fn()}
    /></MemoryRouter>));

    const overflow = container.querySelector<HTMLButtonElement>("button[aria-label='更多房间功能']");
    act(() => overflow?.click());
    expect(document.body.querySelector(".wb-room-quiet__menu")).not.toBeNull();

    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", isComposing: true }));
    });
    expect(document.body.querySelector(".wb-room-quiet__menu")).not.toBeNull();

    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(document.body.querySelector(".wb-room-quiet__menu")).toBeNull();
    expect(document.activeElement).toBe(overflow);
  });

  it("closes the compact overflow menu on outside pointerdown and stays open on inside click", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("480px"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    act(() => root.render(<MemoryRouter><RoomHeader
      name="发布冲刺 · 登录修复"
      avatars={[]}
      pending={0}
      inspector={false}
      notifications={false}
      searchOpen={false}
      onSearch={vi.fn()}
      onNotify={vi.fn()}
      onInvite={vi.fn()}
      onMembers={vi.fn()}
      onInspector={vi.fn()}
    /></MemoryRouter>));

    const overflow = container.querySelector<HTMLButtonElement>("button[aria-label='更多房间功能']");
    act(() => overflow?.click());
    const menu = document.body.querySelector(".wb-room-quiet__menu");
    expect(menu).not.toBeNull();

    act(() => {
      menu?.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    });
    expect(document.body.querySelector(".wb-room-quiet__menu")).not.toBeNull();

    act(() => {
      document.body.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    });
    expect(document.body.querySelector(".wb-room-quiet__menu")).toBeNull();
  });

  it("reacts to matchMedia change events when resizing between 390px and 768px", () => {
    let matches = true;
    const listeners = new Set<() => void>();
    vi.stubGlobal("matchMedia", (query: string) => ({
      get matches() { return query.includes("480px") ? matches : false; },
      media: query,
      addEventListener: (_event: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_event: string, listener: () => void) => listeners.delete(listener),
    }));
    act(() => root.render(<MemoryRouter><RoomHeader
      name="发布冲刺 · 登录修复"
      avatars={[]}
      pending={0}
      inspector={false}
      notifications={false}
      searchOpen={false}
      onSearch={vi.fn()}
      onNotify={vi.fn()}
      onInvite={vi.fn()}
      onMembers={vi.fn()}
      onInspector={vi.fn()}
    /></MemoryRouter>));

    expect(container.querySelector("button[aria-label='更多房间功能']")).not.toBeNull();
    matches = false;
    act(() => {
      for (const listener of listeners) listener();
    });
    expect(container.querySelector("button[aria-label='更多房间功能']")).toBeNull();
    expect(container.querySelector(".wb-head-members")).not.toBeNull();
  });

  it("uses semantic --z-popover and mobile bar + safe-top offset for .wb-room-quiet__menu", async () => {
    const fsSpecifier = ["node", "fs"].join(":");
    const fs = await import(fsSpecifier);
    const proc = (globalThis as { process?: { cwd(): string } }).process;
    if (!proc) throw new Error("missing node process");
    const css: unknown = fs.readFileSync(`${proc.cwd()}/src/components/room/RoomShell.css`, "utf8");
    if (typeof css !== "string") throw new Error("could not read RoomShell.css");
    expect(css).toMatch(/\.wb-room-quiet__menu\s*\{[^}]*z-index:\s*var\(--z-popover\)/);
    expect(css).not.toMatch(/\.wb-room-quiet__menu\s*\{[^}]*z-index:\s*60\b/);
    expect(css).toContain("calc(var(--mobile-bar-h) + var(--safe-top) + 6px)");
  });
});
