// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { Link } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Room } from "../../types/chat";
import { ShellSidebar, type ShellRoom } from "./ShellSidebar";

const room: Room = {
  id: "room-1",
  name: "产品讨论",
  description: "",
  created_by: "user-1",
  created_at: "2026-11-28T00:00:00Z",
};

function shellRoom(overrides: Partial<ShellRoom> = {}): ShellRoom {
  return { room, status: "idle", pinned: false, unread: 0, ...overrides };
}

describe("ShellSidebar", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.body.appendChild(document.createElement("div"));
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  function render({
    rooms = [shellRoom()],
    roomsReady,
    onNavigate,
    onOpenPalette = vi.fn(),
    paletteOpen = false,
    usesCommandKey = true,
  }: {
    rooms?: ShellRoom[];
    roomsReady?: boolean;
    onNavigate?: () => void;
    onOpenPalette?: (button: HTMLButtonElement) => void;
    paletteOpen?: boolean;
    usesCommandKey?: boolean;
  } = {}) {
    act(() => root.render(
      <MemoryRouter>
        <ShellSidebar
          rooms={rooms}
          roomsReady={roomsReady}
          paletteOpen={paletteOpen}
          usesCommandKey={usesCommandKey}
          onOpenPalette={onOpenPalette}
          onNavigate={onNavigate}
          navigation={<Link to="/home">首页</Link>}
          renderRoomLink={(linkedRoom, children) => <Link to={`/rooms/${linkedRoom.id}`}>{children}</Link>}
          account={<button type="button">账户</button>}
        />
      </MemoryRouter>,
    ));
    return onOpenPalette;
  }

  it("renders brand, navigation, room rows, account, and the palette trigger contract", () => {
    const onOpenPalette = render({ paletteOpen: true });
    expect(host.querySelector(".app-rail")?.getAttribute("data-section")).toBe("nav");
    expect(host.querySelector(".app-rail__brand")?.textContent).toContain("Parlor");
    expect(host.querySelector(".app-rail__nav")?.getAttribute("aria-label")).toBe("主导航");
    expect(host.querySelector(".app-rail__rooms")?.getAttribute("aria-label")).toBe("房间");
    const quickJump = host.querySelector<HTMLButtonElement>(".app-rail__quick-jump");
    expect(quickJump?.getAttribute("aria-haspopup")).toBe("dialog");
    expect(quickJump?.getAttribute("aria-expanded")).toBe("true");
    expect(quickJump?.getAttribute("aria-keyshortcuts")).toBe("Meta+K");
    expect(quickJump?.textContent).toContain("⌘K");
    act(() => quickJump?.click());
    expect(onOpenPalette).toHaveBeenCalledWith(quickJump);
    const row = host.querySelector(".app-rail__rooms > a");
    expect(row?.getAttribute("href")).toBe("/rooms/room-1");
    expect(row?.querySelector("strong")?.textContent).toBe(room.name);
    expect(row?.querySelector(".app-rail__avatar")?.textContent).toBe("产");
    expect(row?.querySelector(".app-rail__status-pill")?.textContent).toBe("空闲待命");
    expect(host.querySelector(".app-rail__me")?.textContent).toContain("账户");
  });

  it("uses the control-key keycap outside Apple platforms", () => {
    render({ usesCommandKey: false });
    const quickJump = host.querySelector(".app-rail__quick-jump");
    expect(quickJump?.getAttribute("aria-keyshortcuts")).toBe("Control+K");
    expect(quickJump?.textContent).toContain("Ctrl K");
  });

  it("renders pinned and unread markers without hiding the room status text", () => {
    render({ rooms: [shellRoom({ pinned: true, unread: 128 })] });
    const pill = host.querySelector(".app-rail__status-pill");
    expect(host.querySelector("svg.lucide-pin")).not.toBeNull();
    expect(pill?.getAttribute("title")).toBe("已置顶");
    expect(pill?.getAttribute("data-tone")).toBe("pinned");
    expect(pill?.textContent).toContain("空闲待命");
    expect(pill?.textContent).toContain("99+");
  });

  it("renders the existing empty state when there are no rooms", () => {
    render({ rooms: [] });
    expect(host.querySelector(".app-rail__empty")?.textContent).toContain("还没有房间");
  });

  it("stays silent instead of claiming no rooms while the room list is not ready", () => {
    render({ rooms: [], roomsReady: false });
    expect(host.querySelector(".app-rail__rooms")?.textContent).not.toContain("还没有房间");
    expect(host.querySelector(".app-rail__empty")).toBeNull();
  });

  it("closes its container for plain room navigation but not modified clicks", () => {
    const onNavigate = vi.fn();
    render({ onNavigate });
    const row = host.querySelector<HTMLAnchorElement>(".app-rail__rooms > a");
    act(() => row?.click());
    expect(onNavigate).toHaveBeenCalledTimes(1);
    act(() => row?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey: true })));
    expect(onNavigate).toHaveBeenCalledTimes(1);
  });
});
