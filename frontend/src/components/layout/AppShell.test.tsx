// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HOME_SUMMARY_QUERY_KEY } from "../../hooks/useWorkspaceAttention";
import { fetchRooms, getHomeSummary, type HomeRoomSummary, type HomeSummaryResponse } from "../../lib/api";
import { listRoomRedemptions } from "../../lib/localHelper";
import { loadAgentsPage, loadApprovalsPage, loadRoomPage } from "../../lib/routeLoaders";
import { setThemePreference } from "../../lib/theme";
import { useAuthStore } from "../../stores/authStore";
import type { Room } from "../../types/chat";
import { AppShell } from "./AppShell";

const cssPaths = Object.keys(import.meta.glob("../../**/*.css", { eager: true }));

async function cssSource(path: string): Promise<string> {
  if (!cssPaths.includes(path)) throw new Error(`missing CSS source ${path}`);
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${path}`);
  return source;
}

function luminance(hex: string): number {
  const channels = [0, 2, 4].map((offset) => parseInt(hex.slice(offset + 1, offset + 3), 16) / 255);
  const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(foreground: string, background: string): number {
  const high = Math.max(luminance(foreground), luminance(background));
  const low = Math.min(luminance(foreground), luminance(background));
  return (high + 0.05) / (low + 0.05);
}

vi.mock("../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/api")>(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  listRoomRedemptions: vi.fn(),
}));

vi.mock("../../lib/routeLoaders", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/routeLoaders")>();
  return {
    loadApprovalsPage: vi.fn(() => actual.loadApprovalsPage()),
    loadAgentsPage: vi.fn(() => actual.loadAgentsPage()),
    loadRoomPage: vi.fn(() => actual.loadRoomPage()),
  };
});

const room: Room = {
  id: "room-1",
  name: "产品讨论",
  description: "",
  created_by: "user-1",
  created_at: "2026-11-28T00:00:00Z",
};

function homeSummaryPayload(pendingCount = 0, workStates: HomeRoomSummary["workStates"] = []): HomeSummaryResponse {
  const pendingRedemptions = Array.from({ length: pendingCount }, (_, index) => ({
    id: `join-${index + 1}`,
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-2",
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-28T12:00:00Z",
    redeemer_display_name: "林小满",
    redeemer_username: "joiner_lin",
  }));
  return {
    rooms: [{
      id: room.id,
      name: room.name,
      description: room.description,
      created_by: room.created_by ?? null,
      is_active: true,
      transport: "xmtp",
      xmtp_group_id: null,
      settings_version: 0,
      created_at: room.created_at,
    }],
    room_summaries: {
      [room.id]: {
        room_id: room.id,
        role: "owner",
        human_member_count: 1,
        seats: [],
        seat_count: 0,
        total_seat_count: 0,
        seat_status_counts: { pending: 0, added: 0, removed: 0 },
        paused_seat_count: 0,
        work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
        workStates,
        pending_redemption_count: pendingRedemptions.length,
        pending_redemptions: pendingRedemptions,
        activity_summary: { room_id: room.id, items: [], count: 0 },
      },
    },
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function addSummaryRoom(payload: HomeSummaryResponse, id: string, name: string, workStates: HomeRoomSummary["workStates"] = []) {
  const firstRoom = payload.rooms[0];
  const firstSummary = payload.room_summaries[room.id];
  if (!firstRoom || !firstSummary) throw new Error("missing base room summary");
  payload.rooms.push({ ...firstRoom, id, name });
  payload.room_summaries[id] = {
    ...firstSummary,
    room_id: id,
    workStates,
    pending_redemption_count: 0,
    pending_redemptions: [],
  };
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
}

describe("AppShell approvals navigation", () => {
  let host: HTMLDivElement;
  let root: Root;
  let queryClient: QueryClient;
  let undoSession: ReturnType<typeof useAuthStore.getState>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    HTMLElement.prototype.scrollIntoView ??= vi.fn();
    localStorage.clear();
    undoSession = useAuthStore.getState();
    useAuthStore.setState({
      user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
      token: "test-token",
      displayName: "房主",
      userType: "human",
      isAuthenticated: true,
    });
    vi.mocked(fetchRooms).mockReset().mockResolvedValue([room]);
    vi.mocked(getHomeSummary).mockReset().mockResolvedValue(homeSummaryPayload());
    vi.mocked(listRoomRedemptions).mockReset().mockResolvedValue([]);
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    queryClient.clear();
    host.remove();
    useAuthStore.setState(undoSession);
    localStorage.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function renderShell(path = "/home") {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={[path]}>
            <AppShell><div>内容</div></AppShell>
            <LocationProbe />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    for (let index = 0; index < 3; index += 1) {
      await act(async () => {
        await Promise.resolve();
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
  }

  function press(key: string, init: KeyboardEventInit = {}, target: EventTarget = document.body) {
    const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
    act(() => {
      target.dispatchEvent(event);
    });
    return event;
  }

  function locationText(): string {
    return host.querySelector('[data-testid="location"]')?.textContent ?? "";
  }

  function pointerEnter(element: Element) {
    act(() => {
      element.dispatchEvent(new MouseEvent("pointerover", { bubbles: true, cancelable: true }));
    });
  }

  function buttonByText(scope: ParentNode, text: string): HTMLButtonElement {
    const button = [...scope.querySelectorAll<HTMLButtonElement>("button")]
      .find((candidate) => candidate.textContent?.includes(text));
    if (!button) throw new Error(`missing button ${text}`);
    return button;
  }

  it("opens the shared navigation drawer and closes it when choosing a room", async () => {
    vi.stubGlobal("matchMedia", vi.fn((media: string) => ({
      media, matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn(),
    })));
    await renderShell();
    const trigger = host.querySelector<HTMLButtonElement>('button[aria-label="打开导航"]')!;
    await act(async () => trigger.click());
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    await vi.waitFor(() => {
      expect(document.querySelector(".pd-shell-drawer")?.querySelector('nav[aria-label="主导航"] a[aria-current="page"]')?.textContent).toBe("首页");
    });
    const drawer = document.querySelector(".pd-shell-drawer");
    expect(drawer?.querySelector(".app-rail__rooms > a")?.textContent).toContain(room.name);
    const roomLink = drawer?.querySelector<HTMLAnchorElement>(".app-rail__rooms > a");
    await act(async () => roomLink?.click());
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(locationText()).toBe(`/rooms/${room.id}`);
  });

  it("adjusts desktop rail width in keyboard steps and resets saved preferences", async () => {
    localStorage.setItem("parlor-rail-w", "bad width");
    await renderShell();
    const handle = host.querySelector<HTMLElement>('[role="separator"]')!;
    expect(handle.getAttribute("aria-valuenow")).toBe("272");
    press("ArrowRight", {}, handle);
    expect(localStorage.getItem("parlor-rail-w")).toBe("280");
    press("ArrowLeft", { altKey: true }, handle);
    expect(handle.getAttribute("aria-valuenow")).toBe("279");
    for (let i = 0; i < 20; i += 1) press("ArrowRight", {}, handle);
    expect(handle.getAttribute("aria-valuenow")).toBe("360");
    press("Home", {}, handle);
    expect(handle.getAttribute("aria-valuenow")).toBe("272");
    expect(localStorage.getItem("parlor-rail-w")).toBeNull();
  });

  it("drags rail width live, saves only on release, and restores after cancellation", async () => {
    await renderShell();
    const handle = host.querySelector<HTMLElement>('[role="separator"]')!;
    const shell = host.querySelector<HTMLElement>(".app-shell")!;
    handle.setPointerCapture = vi.fn();
    const pointer = (type: string, clientX: number) => {
      const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX, button: type === "pointerdown" ? 0 : -1 });
      Object.defineProperty(event, "pointerId", { value: 7 });
      act(() => handle.dispatchEvent(event));
    };

    pointer("pointerdown", 100);
    expect(shell.hasAttribute("data-rail-dragging")).toBe(true);
    pointer("pointermove", 132);
    expect(shell.style.getPropertyValue("--pd-rail-w")).toBe("304px");
    expect(localStorage.getItem("parlor-rail-w")).toBeNull();
    pointer("pointerup", 132);
    expect(shell.hasAttribute("data-rail-dragging")).toBe(false);
    expect(localStorage.getItem("parlor-rail-w")).toBe("304");

    pointer("pointerdown", 132);
    pointer("pointermove", 92);
    expect(shell.style.getPropertyValue("--pd-rail-w")).toBe("264px");
    pointer("pointercancel", 92);
    expect(shell.style.getPropertyValue("--pd-rail-w")).toBe("304px");
    expect(localStorage.getItem("parlor-rail-w")).toBe("304");
  });

  it.each([
    ["MacIntel", "⌘K", "Meta+K"],
    ["Win32", "Ctrl K", "Control+K"],
  ])("opens the command palette from the quick jump button on %s", async (platform, keycap, shortcut) => {
    vi.spyOn(navigator, "platform", "get").mockReturnValue(platform);
    await renderShell();

    const trigger = host.querySelector<HTMLButtonElement>(".app-rail__quick-jump");
    if (!trigger) throw new Error("missing quick jump button");
    expect(trigger.textContent).toContain("搜索");
    expect(trigger.querySelector("kbd")?.textContent).toBe(keycap);
    expect(trigger.getAttribute("aria-keyshortcuts")).toBe(shortcut);
    expect(trigger.getAttribute("aria-expanded")).toBe("false");

    trigger.focus();
    await act(async () => trigger.click());
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    await vi.waitFor(() => {
      expect(document.querySelector('[role="combobox"][aria-label="搜索房间或命令"]')).toBe(document.activeElement);
    });

    press("Escape");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(trigger);
  });

  it("returns focus to the palette trigger after a room drawer opened from the palette is closed", async () => {
    await renderShell();
    const trigger = host.querySelector<HTMLButtonElement>(".app-rail__quick-jump");
    if (!trigger) throw new Error("missing quick jump button");
    trigger.focus();
    await act(async () => trigger.click());
    await vi.waitFor(() => {
      expect(document.querySelector('[role="combobox"][aria-label="搜索房间或命令"]')).toBe(document.activeElement);
    });

    const createCommand = [...document.querySelectorAll<HTMLButtonElement>(".command-palette [role=option]")]
      .find((button) => button.textContent?.includes("新建房间"));
    if (!createCommand) throw new Error("missing create room command");
    await act(async () => createCommand.click());
    await vi.waitFor(() => expect(document.querySelector("dialog.wb-create-drawer")?.hasAttribute("open")).toBe(true));

    const close = document.querySelector<HTMLButtonElement>("dialog.wb-create-drawer button[aria-label=\"关闭\"]");
    if (!close) throw new Error("missing create room close button");
    await act(async () => close.click());
    await vi.waitFor(() => expect(document.querySelector("dialog.wb-create-drawer")?.hasAttribute("open")).not.toBe(true));

    expect(document.activeElement).toBe(trigger);
  });

  it("keeps rail and command palette room labels in the same four-state vocabulary", async () => {
    await renderShell();
    press("k", { ctrlKey: true });
    await vi.waitFor(() => {
      expect(document.querySelector(".command-palette [role=option]")).not.toBeNull();
    });
    const labels = ["等你拍板", "已完成", "正在处理", "空闲"];

    await fc.assert(fc.asyncProperty(
      fc.integer({ min: 1, max: 3 }),
      fc.array(fc.constantFrom("idle", "working", "blocked", "needs_review"), { maxLength: 5 }),
      async (pendingCount, generatedStates) => {
        const payload = homeSummaryPayload(pendingCount);
        addSummaryRoom(payload, "room-generated", "组合房间", generatedStates.map((workState, index) => ({
          seatId: `seat-${index}`,
          workState,
          updatedAt: null,
        })));
        addSummaryRoom(payload, "room-review", "验收房间", [{ seatId: "review", workState: "needs_review", updatedAt: null }]);
        addSummaryRoom(payload, "room-working", "施工房间", [{ seatId: "working", workState: "working", updatedAt: null }]);
        addSummaryRoom(payload, "room-idle", "安静房间");

        await act(async () => { queryClient.setQueryData(HOME_SUMMARY_QUERY_KEY, payload); });
        const rail = new Map([...host.querySelectorAll(".app-rail__rooms > a")].map((row) => [
          row.querySelector("strong")?.textContent,
          row.querySelector(".app-rail__status-pill")?.textContent,
        ]));
        const palette = new Map([...document.querySelectorAll(".command-palette__item--room")].map((row) => [
          row.querySelector("strong")?.textContent,
          row.querySelector(".command-palette__status")?.textContent,
        ]));
        expect(rail.size).toBe(5);
        expect(rail).toEqual(palette);
        expect(new Set(rail.values())).toEqual(new Set(labels));
      },
    ), { numRuns: 80 });
  }, 20_000);

  async function openAccountMenu() {
    const trigger = host.querySelector<HTMLButtonElement>(".app-rail__me .app-account__button");
    if (!trigger) throw new Error("missing account menu trigger");
    act(() => trigger.focus());
    await act(async () => trigger.click());
    const menu = document.querySelector<HTMLElement>(".app-account__menu");
    if (!menu) throw new Error("missing open account menu");
    return { trigger, menu };
  }

  it("marks the scrolling shell content as the glass substrate and keeps navigation accessible", async () => {
    await renderShell();

    expect(host.querySelector(".app-shell__main")?.getAttribute("data-glisse-backdrop")).toBe("");
    expect(host.querySelector(".app-rail__nav")?.getAttribute("aria-label")).toBe("主导航");
    expect(host.querySelector(".app-mobile-tabs")?.getAttribute("aria-label")).toBe("主导航");
    expect(host.querySelector("details.app-account")).toBeNull();
    const { menu } = await openAccountMenu();
    expect(menu.getAttribute("aria-label")).toBe("账号和外观");
  });

  it("warms high-frequency route chunks once only for signed-in members without new API requests", async () => {
    await renderShell();
    vi.mocked(loadApprovalsPage).mockClear();
    vi.mocked(loadAgentsPage).mockClear();
    vi.mocked(loadRoomPage).mockClear();
    vi.mocked(fetchRooms).mockClear();
    vi.mocked(getHomeSummary).mockClear();
    vi.mocked(listRoomRedemptions).mockClear();

    const approvals = host.querySelector<HTMLAnchorElement>('.app-rail__nav a[href="/approvals"]');
    const agents = host.querySelector<HTMLAnchorElement>('.app-rail__nav a[href="/agents"]');
    const roomLink = host.querySelector<HTMLAnchorElement>('.app-rail__rooms a[href="/rooms/room-1"]');
    if (!approvals || !agents || !roomLink) throw new Error("missing navigation links");

    pointerEnter(approvals);
    pointerEnter(approvals);
    act(() => agents.focus());
    act(() => agents.focus());
    pointerEnter(roomLink);
    act(() => roomLink.focus());
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(vi.mocked(loadApprovalsPage)).toHaveBeenCalledTimes(1);
    expect(vi.mocked(loadAgentsPage)).toHaveBeenCalledTimes(1);
    expect(vi.mocked(loadRoomPage)).toHaveBeenCalledTimes(1);
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(getHomeSummary)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
  });

  it("does not warm route chunks when the visitor is not signed in", async () => {
    useAuthStore.setState({ user: null, token: null, isAuthenticated: false });
    await renderShell();
    vi.mocked(loadApprovalsPage).mockClear();

    const approvals = host.querySelector<HTMLAnchorElement>('.app-rail__nav a[href="/approvals"]');
    if (!approvals) throw new Error("missing approvals link");
    pointerEnter(approvals);
    act(() => approvals.focus());
    await act(async () => { await Promise.resolve(); });

    expect(vi.mocked(loadApprovalsPage)).not.toHaveBeenCalled();
  });

  it("links desktop and mobile approvals entries directly to /approvals", async () => {
    await renderShell();

    const desktopNav = host.querySelector(".app-rail__nav");
    const desktop = [...(desktopNav?.querySelectorAll<HTMLAnchorElement>("a") ?? [])]
      .find((link) => link.textContent?.includes("等你处理"));
    expect(desktop?.getAttribute("href")).toBe("/approvals");

    const mobile = host.querySelector(".app-mobile-tabs");
    expect(mobile?.querySelectorAll(":scope > a")).toHaveLength(3);
    expect(mobile?.querySelector(".app-account--mobile")).not.toBeNull();
    const mobileLink = [...(mobile?.querySelectorAll<HTMLAnchorElement>("a") ?? [])]
      .find((link) => link.textContent?.includes("等你处理"));
    expect(mobileLink?.getAttribute("href")).toBe("/approvals");

    await act(async () => mobileLink?.click());
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
  });


  it("offers plain three-state theme choices with valid menuitemradio semantics and no nested interactive roles", async () => {
    await renderShell();

    const { menu } = await openAccountMenu();
    const items = [...menu.querySelectorAll<HTMLElement>(".app-account__item")];
    const labels = items.map((item) => item.textContent ?? "");
    expect(labels.some((label) => label.includes("浅色模式"))).toBe(true);
    expect(labels.some((label) => label.includes("深色模式"))).toBe(true);
    expect(labels.some((label) => label.includes("跟随系统"))).toBe(true);

    const radios = [...menu.querySelectorAll<HTMLElement>('[role="menuitemradio"]')];
    expect(radios).toHaveLength(3);
    for (const radio of radios) {
      expect(radio.querySelector('[role="menuitem"], [role="menuitemradio"], button, a')).toBeNull();
    }

    const dark = radios.find((item) => item.textContent?.includes("深色模式"));
    if (!dark) throw new Error("missing dark theme radio");
    expect(dark.getAttribute("aria-checked")).toBe("false");
    await act(async () => dark.click());

    expect(localStorage.getItem("mapr-theme")).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    const { menu: reopened } = await openAccountMenu();
    const darkAfter = [...reopened.querySelectorAll<HTMLElement>('[role="menuitemradio"]')]
      .find((item) => item.textContent?.includes("深色模式"));
    expect(darkAfter?.getAttribute("aria-checked")).toBe("true");
    expect(darkAfter?.querySelector(".app-account__theme-check")).not.toBeNull();
  });

  it("supports arrow, Home, End navigation and Escape focus restore in the production account menu", async () => {
    await renderShell();

    const { trigger, menu } = await openAccountMenu();
    const items = [...menu.querySelectorAll<HTMLElement>('[role="menuitemradio"], [role="menuitem"]')];
    expect(items.length).toBeGreaterThanOrEqual(6);

    const pressKey = (key: string) => {
      act(() => {
        (document.activeElement ?? document).dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      });
    };

    pressKey("End");
    await vi.waitFor(() => {
      expect(items[items.length - 1] === document.activeElement || items[items.length - 1].hasAttribute("data-highlighted")).toBe(true);
    });
    pressKey("Home");
    await vi.waitFor(() => {
      expect(items[0] === document.activeElement || items[0].hasAttribute("data-highlighted")).toBe(true);
    });
    pressKey("ArrowDown");
    await vi.waitFor(() => {
      expect(items[1] === document.activeElement || items[1].hasAttribute("data-highlighted")).toBe(true);
    });
    pressKey("ArrowUp");
    await vi.waitFor(() => {
      expect(items[0] === document.activeElement || items[0].hasAttribute("data-highlighted")).toBe(true);
    });
    pressKey("Escape");
    await vi.waitFor(() => {
      expect(document.querySelector(".app-account__menu")).toBeNull();
      expect(document.activeElement).toBe(trigger);
    });
  });

  it("syncs the account menu when another caller or tab changes the theme", async () => {
    await renderShell();
    await openAccountMenu();

    act(() => setThemePreference("dark"));
    let dark = [...document.querySelectorAll<HTMLElement>(".app-account__theme-choice")]
      .find((item) => item.textContent?.includes("深色模式"));
    expect(dark?.getAttribute("aria-checked")).toBe("true");
    expect(dark?.querySelector(".app-account__theme-check")).not.toBeNull();

    localStorage.setItem("mapr-theme", "light");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", {
        key: "mapr-theme",
        newValue: "light",
        storageArea: localStorage,
      }));
    });

    dark = [...document.querySelectorAll<HTMLElement>(".app-account__theme-choice")]
      .find((item) => item.textContent?.includes("深色模式"));
    const light = [...document.querySelectorAll<HTMLElement>(".app-account__theme-choice")]
      .find((item) => item.textContent?.includes("浅色模式"));
    expect(dark?.getAttribute("aria-checked")).toBe("false");
    expect(light?.getAttribute("aria-checked")).toBe("true");
    expect(light?.querySelector(".app-account__theme-check")).not.toBeNull();
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("opens a plain-language confirmation for signing out other browsers without sending anything", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await renderShell();

    const { menu } = await openAccountMenu();
    const menuItems = [...menu.querySelectorAll<HTMLElement>('[role="menuitem"]')];
    const menuLabels = menuItems.map((item) => item.textContent ?? "");
    expect(menuLabels.findIndex((label) => label.includes("退出其他浏览器"))).toBeGreaterThanOrEqual(0);
    expect(menuLabels.findIndex((label) => label.includes("退出其他浏览器"))).toBeLessThan(
      menuLabels.findIndex((label) => label.includes("退出登录")),
    );

    const signOutOther = menuItems.find((item) => item.textContent?.includes("退出其他浏览器"));
    await act(async () => signOutOther?.click());

    expect(fetchMock).not.toHaveBeenCalled();
    const dialog = host.querySelector("dialog.signout-other-browsers[open]");
    expect(dialog).not.toBeNull();
    expect(dialog?.textContent).toContain("退出其他浏览器？");
    expect(dialog?.textContent).toContain("让其他电脑或手机上的登录立刻失效，当前浏览器保持登录。");
    expect(dialog?.textContent).not.toMatch(/session|token|jwt|redis|http|ws|a2a|api/iu);
    await vi.waitFor(() => {
      const cancel = buttonByText(dialog!, "先不退");
      expect(document.activeElement).toBe(cancel);
    });

    await act(async () => buttonByText(dialog!, "先不退").click());
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("signs out other browsers, keeps this browser signed in, and reports the result plainly", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    await renderShell();

    const { menu } = await openAccountMenu();
    const signOutOther = [...menu.querySelectorAll<HTMLElement>('[role="menuitem"]')]
      .find((item) => item.textContent?.includes("退出其他浏览器"));
    await act(async () => signOutOther?.click());
    const dialog = host.querySelector("dialog.signout-other-browsers[open]");
    expect(dialog).not.toBeNull();
    await act(async () => buttonByText(dialog!, "确认退出其他浏览器").click());

    await vi.waitFor(() => expect(dialog?.textContent).toContain("其他浏览器已退出"));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/auth/revoke-other-sessions", expect.objectContaining({
      method: "POST",
      headers: { Authorization: "Bearer test-token" },
    }));
    expect(useAuthStore.getState().token).toBe("test-token");
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
    expect(dialog?.textContent).toContain("当前浏览器仍保持登录");
    expect(dialog?.textContent).not.toMatch(/session|token|jwt|redis|http|ws|a2a|api/iu);
    await vi.waitFor(() => expect(document.activeElement).toBe(buttonByText(dialog!, "好，知道了")));
  });

  it("offers a plain retry when signing out other browsers cannot be confirmed", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    await renderShell();

    const { menu } = await openAccountMenu();
    const signOutOther = [...menu.querySelectorAll<HTMLElement>('[role="menuitem"]')]
      .find((item) => item.textContent?.includes("退出其他浏览器"));
    await act(async () => signOutOther?.click());
    const dialog = host.querySelector("dialog.signout-other-browsers[open]");
    expect(dialog).not.toBeNull();
    await act(async () => buttonByText(dialog!, "确认退出其他浏览器").click());

    await vi.waitFor(() => expect(dialog?.textContent).toContain("没有退出成功"));
    expect(dialog?.textContent).toContain("请检查网络后重试");
    expect(dialog?.textContent).toContain("当前浏览器仍保持登录");
    expect(useAuthStore.getState().token).toBe("test-token");

    await act(async () => buttonByText(dialog!, "重试").click());
    await vi.waitFor(() => expect(dialog?.textContent).toContain("其他浏览器已退出"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
  });

  it("navigates with G sequences without fetching rooms again", async () => {
    await renderShell("/home");
    vi.mocked(getHomeSummary).mockClear();
    vi.mocked(fetchRooms).mockClear();
    vi.mocked(listRoomRedemptions).mockClear();

    press("g");
    press("h");
    expect(locationText()).toBe("/home");

    press("g");
    press("a");
    expect(locationText()).toBe("/agents");

    expect(vi.mocked(getHomeSummary)).not.toHaveBeenCalled();
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
  });

  it("uses the cached first attention item for G then U without another metadata request", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload(1));
    await renderShell("/home");
    vi.mocked(getHomeSummary).mockClear();
    vi.mocked(fetchRooms).mockClear();
    vi.mocked(listRoomRedemptions).mockClear();

    press("g");
    press("u");

    expect(locationText()).toBe("/rooms/room-1?panel=members&focus=approval&redemption=join-1");
    expect(vi.mocked(getHomeSummary)).not.toHaveBeenCalled();
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
  });

  it("moves through rooms in the same sorted order shown in the left rail", async () => {
    const payload = homeSummaryPayload(0, [
      { seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" },
    ]);
    addSummaryRoom(payload, "room-quiet", "安静房间", [
      { seatId: "seat-quiet", workState: "idle", updatedAt: null },
    ]);
    addSummaryRoom(payload, "room-review", "验收房间", [
      { seatId: "seat-review", workState: "needs_review", updatedAt: "2026-11-28T12:30:00Z" },
    ]);
    vi.mocked(getHomeSummary).mockResolvedValue(payload);
    await renderShell("/rooms/room-1");
    vi.mocked(fetchRooms).mockClear();

    const railRoomLinks = [...host.querySelectorAll(".app-rail__rooms > a")];
    expect(railRoomLinks[0]?.textContent).toContain("产品讨论");
    expect(railRoomLinks[1]?.textContent).toContain("验收房间");
    expect(railRoomLinks[2]?.textContent).toContain("安静房间");

    press("]");
    expect(locationText()).toBe("/rooms/room-review");
    press("]");
    expect(locationText()).toBe("/rooms/room-quiet");
    press("]");
    expect(locationText()).toBe("/rooms/room-1");
    press("[");
    expect(locationText()).toBe("/rooms/room-quiet");
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
  });

  it("shows the same pending count in desktop and mobile badges from home-summary metadata", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload(1));
    await renderShell();

    expect([...host.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
  });

  it("keeps large approval counts compact in the mobile tab and exposes the full count", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload(120));
    await renderShell();

    const tab = host.querySelector('.app-mobile-tabs a[href="/approvals"]');
    expect(tab?.getAttribute("aria-label")).toBe("等你处理，120 件");
    expect(tab?.querySelector(".app-nav-badge")?.textContent).toBe("99+");
    expect(tab?.querySelector(".app-nav-badge")?.closest('[aria-hidden="true"]')).not.toBeNull();
  });

  it("labels idle rail rows 空闲", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload(0, [
      { seatId: "seat-1", workState: "idle", updatedAt: null },
    ]));
    await renderShell();

    expect(host.querySelector(".app-rail__status-pill")?.textContent).toBe("空闲");
    expect(host.querySelector(".app-rail__pending-dot")).toBeNull();
  });

  it("never shows 还没有房间 while a directly-opened room defers home-summary behind the placeholder", async () => {
    // 房间直达冷进：bootstrap 已把当前房间写入 ["rooms", id] 缓存，
    // home-summary 被延后释放（summaryReady=false），期间左栏不得误报空状态。
    queryClient.setQueryData(["rooms", room.id], room);
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={[`/rooms/${room.id}`]}>
            <AppShell roomId={room.id} summaryReady={false}><div>内容</div></AppShell>
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    for (let index = 0; index < 3; index += 1) {
      await act(async () => {
        await Promise.resolve();
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
    expect(vi.mocked(getHomeSummary)).not.toHaveBeenCalled();
    expect(host.querySelector(".app-rail__rooms")?.textContent).not.toContain("还没有房间");
    expect(host.querySelector(".app-rail__empty")).toBeNull();
    expect(host.querySelector(".app-rail__rooms > a")?.textContent).toContain(room.name);
  });

  it("shows a quiet text status pill for a blocked room", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload(0, [
      { seatId: "seat-1", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" },
    ]));
    await renderShell();

    const pill = host.querySelector(".app-rail__status-pill");
    expect(pill?.textContent).toBe("等你拍板");
    expect(host.querySelector(".app-rail__pending-dot")).toBeNull();
  });

  it("sorts actionable rail rooms ahead of quiet rooms without changing their link order noise", async () => {
    const payload = homeSummaryPayload(0, [
      { seatId: "seat-1", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" },
    ]);
    const quietRoom = {
      ...payload.rooms[0],
      id: "room-quiet",
      name: "安静房间",
    };
    payload.rooms = [quietRoom, payload.rooms[0]];
    payload.room_summaries[quietRoom.id] = {
      ...payload.room_summaries[room.id],
      room_id: quietRoom.id,
      workStates: [{ seatId: "seat-quiet", workState: "idle", updatedAt: null }],
    };
    vi.mocked(getHomeSummary).mockResolvedValue(payload);
    await renderShell();

    const railRoomLinks = [...host.querySelectorAll(".app-rail__rooms > a")];
    expect(railRoomLinks[0]?.textContent).toContain("产品讨论");
    expect(railRoomLinks[1]?.textContent).toContain("安静房间");
    expect(railRoomLinks[1]?.querySelector(".app-rail__status-pill")?.textContent).toBe("空闲");
  });

  it.each(["/agents", "/rooms/room-1"])("uses home-summary metadata outside the approvals queue: %s", async (path) => {
    vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload(1));
    await renderShell(path);

    expect([...host.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);
    expect(vi.mocked(getHomeSummary)).toHaveBeenCalled();
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
  });

  it("keeps full redemption queries available on the approvals queue", async () => {
    vi.mocked(listRoomRedemptions).mockResolvedValue([{
      id: "join-1",
      token: "invite-1",
      kind: "human",
      status: "pending",
      redeemer_user_id: "user-2",
      redeemer_address: null,
      agent_user_id: null,
      seat_id: null,
      approved_scopes: null,
      decided_by: null,
      decided_at: null,
      deny_reason: null,
      expires_at: null,
      created_at: "2026-11-28T12:00:00Z",
    }]);
    await renderShell("/approvals");

    expect([...host.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);
    expect(vi.mocked(getHomeSummary)).not.toHaveBeenCalled();
    expect(vi.mocked(fetchRooms)).toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).toHaveBeenCalledWith("room-1", "pending");
  });

  it("falls back to rooms and redemptions when home-summary is malformed", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue({} as HomeSummaryResponse);
    await renderShell("/agents");

    expect(vi.mocked(fetchRooms)).toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).toHaveBeenCalledWith("room-1", "pending");
  });

  it("falls back to rooms and redemptions when home-summary is absent on an older Hub", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(null);
    vi.mocked(listRoomRedemptions).mockResolvedValue([{
      id: "join-1",
      token: "invite-1",
      kind: "human",
      status: "pending",
      redeemer_user_id: "user-2",
      redeemer_address: null,
      agent_user_id: null,
      seat_id: null,
      approved_scopes: null,
      decided_by: null,
      decided_at: null,
      deny_reason: null,
      expires_at: null,
      created_at: "2026-11-28T12:00:00Z",
    }]);
    await renderShell();

    expect([...host.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);
    expect(vi.mocked(fetchRooms)).toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).toHaveBeenCalledWith("room-1", "pending");
  });
});


describe("visual accessibility CSS guards", () => {
  it("keeps semantic color tokens in the dark-mode critical surfaces", async () => {
    const criticalFiles = [
      "./AppShell.css",
      "./CommandPalette.css",
      "../room/RoomShell.css",
      "../room/MessageStream.css",
      "../rooms/Rooms.css",
      "../../pages/LoginPage.css",
      "../../pages/ApprovalsPage.css",
    ];
    const sources = await Promise.all(criticalFiles.map(async (file) => ({ file, source: await cssSource(file) })));
    const offenders = sources.filter(({ source }) => /#[0-9a-f]{3,8}\b|rgba?\(/iu.test(source)).map(({ file }) => file);
    expect(offenders).toEqual([]);
  });

  it("keeps text-3 at WCAG AA contrast on light and dark surfaces", async () => {
    const tokens = await cssSource("../../styles/tokens.css");
    const text3 = Array.from(tokens.matchAll(/--text-3:\s*(#[0-9a-f]{6})/giu), (match) => match[1]);
    expect(text3.length).toBeGreaterThanOrEqual(2);
    for (const background of ["#ffffff", "#f7f7f6", "#f3f3f2"]) {
      expect(contrast(text3[0], background)).toBeGreaterThanOrEqual(4.5);
    }
    for (const darkText of text3.slice(1)) {
      for (const background of ["#0f0f0e", "#171716", "#1d1d1b", "#1f1f1d"]) {
        expect(contrast(darkText, background)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("keeps unopened Glisse warm-up overlays isolated across the shell", async () => {
    const appShell = await cssSource("./AppShell.css");
    const agents = await cssSource("../agents/Agents.css");
    expect(appShell).toMatch(/:is\(\.lg-sheet, \.lg-dialog\)\[data-ahead\]:not\(\[open\]\)\s*\{[^}]*display:\s*none !important/);
    expect(appShell).not.toContain("wb-agents-disable-glass-ahead");
    expect(agents).not.toContain("wb-agents-disable-glass-ahead");
  });

  it("keeps desktop rail controls at least 40px tall", async () => {
    const appShell = await cssSource("./AppShell.css");
    expect(appShell).toMatch(/\.app-rail nav a \{[^}]*min-height:\s*40px/);
    expect(appShell).toMatch(/\.app-rail__rooms h2 a \{[^}]*width:\s*40px/);
    expect(appShell).toMatch(/\.app-rail__rooms h2 a \{[^}]*height:\s*40px/);
    expect(appShell).toMatch(/\.app-account__button \{[^}]*min-height:\s*40px/);
  });

  it("keeps tablet navigation readable, touch-sized, and focusable", async () => {
    const appShell = await cssSource("./AppShell.css");
    const roomShell = await cssSource("../room/RoomShell.css");
    expect(appShell).toContain("@media (min-width: 768px) and (max-width: 1023px)");
    expect(appShell).toContain("width: 184px");
    expect(appShell).toContain("width: var(--pd-rail-w, var(--rail-w))");
    expect(appShell).toContain("min-height: 44px");
    expect(appShell).toContain('.app-rail__nav > a[aria-current="page"]:not(:focus-visible)');
    expect(appShell).toMatch(/\.app-rail__nav > a\[aria-current="page"\]:not\(:focus-visible\)[^{]*\{[^}]*background: var\(--bg-surface\)/);
    expect(roomShell).toContain("@media (min-width: 768px) and (max-width: 1023px)");
    expect(roomShell).toContain(".wb-room-head__actions .ui-icon-button { width: 44px; min-height: 44px; }");
  });

  it("keeps every used font-size token defined", async () => {
    const sources = await Promise.all(cssPaths.map((path) => cssSource(path)));
    const definitions = new Set<string>();
    const uses = new Set<string>();
    for (const source of sources) {
      for (const match of source.matchAll(/(?:^|[;{])\s*(--fs-[\w-]+)\s*:/gmu)) definitions.add(match[1]);
      for (const match of source.matchAll(/var\((--fs-[\w-]+)/gu)) uses.add(match[1]);
    }
    const undefinedUses = [...uses].filter((name) => !definitions.has(name));
    expect(undefinedUses).toEqual([]);
  });
});
