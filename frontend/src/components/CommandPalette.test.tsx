// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { BrowserRouter, MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HomePendingRedemption, HomeRoomSummary, HomeSummaryResponse, HomeSummaryRoom } from "../lib/api";
import type { SeatView } from "../hubContracts.generated";
import type { Room } from "../types/chat";
import { CommandPalette } from "./CommandPalette";

const fallbackRooms: Room[] = [
  { id: "legacy-room", name: "旧入口房间", description: "只在没有缓存时兜底", created_at: "2026-11-28T00:00:00Z" },
];

function summaryRoom(id: string, name: string, transport = "xmtp"): HomeSummaryRoom {
  return {
    id,
    name,
    description: `${name}说明`,
    created_by: "owner-1",
    is_active: true,
    transport,
    xmtp_group_id: transport === "xmtp" ? `group-${id}` : null,
    settings_version: 0,
    created_at: "2026-11-28T00:00:00Z",
  };
}

function redemption(id: string, overrides: Partial<HomePendingRedemption> = {}): HomePendingRedemption {
  return {
    id,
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
    created_at: "2026-11-30T11:00:00Z",
    redeemer_display_name: "林小满",
    redeemer_username: "lin",
    ...overrides,
  };
}

function seat(seatId: string, roomId: string, displayName = "Muse"): SeatView {
  return {
    seat_id: seatId,
    room_id: roomId,
    agent_user_id: `agent-${seatId}`,
    agent_display_name: displayName,
    owner_user_id: "owner-1",
    kind: "cloud-agent",
    trust_tier: "cloud-api",
    xmtp_address: `address-${seatId}`,
    group_status: "added",
    source: "helper",
    paused_at: null,
  };
}

function roomSummary(roomId: string, overrides: Partial<HomeRoomSummary> = {}): HomeRoomSummary {
  return {
    room_id: roomId,
    role: "owner",
    human_member_count: 1,
    seats: [],
    seat_count: 0,
    total_seat_count: 0,
    seat_status_counts: { pending: 0, added: 0, removed: 0 },
    paused_seat_count: 0,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
    pending_redemption_count: 0,
    pending_redemptions: [],
    activity_summary: { room_id: roomId, items: [], count: 0 },
    ...overrides,
  };
}

function homeSummary(configure: Record<string, Partial<HomeRoomSummary> & { name?: string; transport?: string }>): HomeSummaryResponse {
  const rooms = Object.entries(configure).map(([roomId, row]) => summaryRoom(roomId, row.name ?? `房间 ${roomId}`, row.transport ?? "xmtp"));
  const roomSummaries: Record<string, HomeRoomSummary> = {};
  for (const room of rooms) {
    const { name: _name, transport: _transport, ...summaryOverride } = configure[room.id];
    roomSummaries[room.id] = roomSummary(room.id, summaryOverride);
  }
  return {
    rooms,
    room_summaries: roomSummaries,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
}

function setNativeValue(input: HTMLInputElement, value: string) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function key(input: HTMLInputElement, keyName: string) {
  input.dispatchEvent(new KeyboardEvent("keydown", { key: keyName, bubbles: true, cancelable: true }));
}

describe("CommandPalette", () => {
  let host: HTMLDivElement;
  let root: Root;
  let queryClient: QueryClient;
  let onCreateRoom: ReturnType<typeof vi.fn<() => void>>;
  let onShowShortcuts: ReturnType<typeof vi.fn<() => void>>;
  let onClose: ReturnType<typeof vi.fn<() => void>>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      callback(0);
      return 1;
    });
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    onCreateRoom = vi.fn<() => void>();
    onShowShortcuts = vi.fn<() => void>();
    onClose = vi.fn<() => void>();
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    queryClient.clear();
    host.remove();
    document.body.innerHTML = "";
    document.documentElement.dataset.theme = "";
    localStorage.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  function renderPalette(initialPath = "/home", open = true, before?: React.ReactNode, browserHistory = false) {
    const Router = browserHistory ? BrowserRouter : MemoryRouter;
    if (browserHistory) window.history.replaceState(null, "", initialPath);
    act(() => root.render(
      <QueryClientProvider client={queryClient}>
        <Router initialEntries={[initialPath]}>
          {before}
          <CommandPalette open={open} rooms={fallbackRooms} onClose={onClose}
            onCreateRoom={onCreateRoom} onShowShortcuts={onShowShortcuts} />
          <LocationProbe />
        </Router>
      </QueryClientProvider>,
    ));
  }

  function input(): HTMLInputElement {
    const field = host.querySelector<HTMLInputElement>('input[aria-label="搜索房间或命令"]');
    if (!field) throw new Error("missing command palette input");
    return field;
  }

  async function type(value: string) {
    await act(async () => {
      setNativeValue(input(), value);
      await Promise.resolve();
    });
  }

  async function press(keyName: string) {
    await act(async () => {
      key(input(), keyName);
      await Promise.resolve();
    });
  }

  function roomOptions(): HTMLElement[] {
    return [...host.querySelectorAll<HTMLElement>(".command-palette__item--room")];
  }

  it("puts urgent rooms first, renders all four plain statuses, and follows cache updates without moving a keyboard selection", async () => {
    const queryKey = ["home-summary"];
    const workState = { seatId: "seat-1", updatedAt: null };
    const summary = homeSummary({
      idle: { name: "空白画板" },
      working: { name: "方案草稿", workStates: [{ ...workState, workState: "working" }] },
      viewer: { name: "旁观房间", role: "viewer", workStates: [{ ...workState, workState: "blocked" }] },
      review: { name: "设计稿", workStates: [{ ...workState, workState: "needs_review" }] },
      decide: { name: "发版前检查", workStates: [{ ...workState, workState: "blocked" }] },
    });
    queryClient.setQueryData(queryKey, summary);
    renderPalette();

    expect(roomOptions().map((node) => node.querySelector(".command-palette__status")?.textContent))
      .toEqual(["等你拍板", "等你验收", "干活中", "空闲", "空闲"]);
    expect(host.querySelector('[role="option"]')).toBe(roomOptions()[0]);
    await type("deng ni yan shou");
    expect(roomOptions().map((node) => node.querySelector("strong")?.textContent)).toEqual(["设计稿"]);
    await type("");
    await press("ArrowDown");
    expect(roomOptions()[1].getAttribute("aria-selected")).toBe("true");

    await act(async () => {
      queryClient.setQueryData(queryKey, {
        ...summary,
        room_summaries: {
          ...summary.room_summaries,
          decide: { ...summary.room_summaries.decide, workStates: [] },
        },
      });
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(roomOptions()[0].getAttribute("aria-label")).toContain("设计稿");
    expect(roomOptions()[0].getAttribute("aria-selected")).toBe("true");
    await press("Enter");
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/review");
  });

  it("can reach every room via the keyboard, even after the first twelve rows", async () => {
    queryClient.setQueryData(["home-summary"], homeSummary(Object.fromEntries(
      Array.from({ length: 24 }, (_, index) => [`room-${index}`, { name: `房间 ${String(index).padStart(2, "0")}` }]),
    )));
    renderPalette();
    await type("房间");
    expect(roomOptions()).toHaveLength(24);
    const index = [...host.querySelectorAll('[role="option"]')].indexOf(roomOptions()[23]);
    for (let step = 0; step < index; step += 1) await press("ArrowDown");
    expect(roomOptions()[23].getAttribute("aria-selected")).toBe("true");
    await press("Enter");
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-23");
  });

  it("opens the existing rescan control once it is ready and leaves IME confirmation in the search field", async () => {
    vi.useFakeTimers();
    const rescan = vi.fn();
    renderPalette("/home", true,
      <section className="wb-local-discovery">
        <button type="button">重新扫描本电脑</button>
      </section>,
      true,
    );
    const button = host.querySelector<HTMLButtonElement>(".wb-local-discovery > button")!;
    button.addEventListener("click", rescan);
    button.disabled = true;
    await type("ｑｊｒｙｃｓｄｎｚｓ");
    expect(host.querySelector('[aria-selected="true"]')?.textContent).toContain("去接入页重扫电脑助手");
    await act(async () => {
      input().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: true }));
    });
    expect(onClose).not.toHaveBeenCalled();
    await press("Enter");
    expect(window.location.pathname).toBe("/agents");
    await act(async () => vi.advanceTimersByTime(50));
    expect(rescan).not.toHaveBeenCalled();
    button.disabled = false;
    await act(async () => vi.advanceTimersByTime(250));
    expect(rescan).toHaveBeenCalledTimes(1);
  });

  it("keeps arbitrary Unicode search stable and shows plain interface copy", async () => {
    const engineeringCopy = /\/agents|\b(?:xmtp|redemption|scope|webhook|token|rpc|api)\b/iu;
    renderPalette("/rooms/legacy-room");
    await fc.assert(fc.asyncProperty(fc.string({ unit: "binary", maxLength: 120 }), async (query) => {
      await type(query);
      const options = [...host.querySelectorAll('[role="option"]')];
      expect(options.filter((option) => option.getAttribute("aria-selected") === "true"))
        .toHaveLength(options.length ? 1 : 0);
      expect(host.querySelector(".command-palette")?.textContent).not.toMatch(engineeringCopy);
    }), { numRuns: 100 });
  });

  it("keeps canonical pinyin and initials usable with arbitrary casing and syllable separators", async () => {
    renderPalette();
    const actions = [
      { full: ["dai", "wo", "pai", "ban"], initials: "dwpb", label: "待我拍板" },
      { full: ["qie", "huan", "dao", "shen", "se", "wai", "guan"], initials: "qhdsswg", label: "切换到深色外观" },
      { full: ["qu", "jie", "ru", "ye", "chong", "sao", "dian", "nao", "zhu", "shou"], initials: "qjrycsdnzs", label: "去接入页重扫电脑助手" },
      { full: ["cha", "kan", "kuai", "jie", "jian", "shuo", "ming"], initials: "ckkjjsm", label: "查看快捷键说明" },
    ];
    await fc.assert(fc.asyncProperty(
      fc.constantFrom(...actions),
      fc.boolean(),
      fc.boolean(),
      fc.constantFrom("", " ", "  ", "\t"),
      async ({ full, initials, label }, short, uppercase, separator) => {
        const query = (short ? [...initials] : full).join(separator);
        await type(uppercase ? query.toUpperCase() : query);
        expect(host.querySelector('[aria-selected="true"]')?.textContent).toContain(label);
      },
    ), { numRuns: 60 });
  });

  it("reads cached home-summary rooms without fetching and enters a room after two keystrokes", async () => {
    const fetcher = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetcher);
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": { name: "发布冲刺" },
      "room-2": { name: "官网文案" },
    }));
    renderPalette();

    expect(host.textContent).toContain("发布冲刺");
    expect(host.textContent).not.toContain("旧入口房间");
    expect(fetcher).not.toHaveBeenCalled();

    await type("发冲");
    expect(host.textContent).toContain("发布冲刺");
    expect(host.textContent).not.toContain("官网文案");

    await press("Enter");
    expect(onClose).toHaveBeenCalled();
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-1");
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("never opens a legacy rooms fanout when the cache is empty", async () => {
    const fetcher = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetcher);
    renderPalette();

    expect(fetcher).not.toHaveBeenCalled();
    expect(host.textContent).toContain("旧入口房间");
    expect(host.textContent).not.toContain("/api/v1/rooms");
  });

  it("loads one shared room summary when opened directly from approvals", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json(homeSummary({
      "room-1": { name: "发布冲刺", pending_redemption_count: 1, pending_redemptions: [redemption("join-1")] },
    })));
    vi.stubGlobal("fetch", fetcher);
    renderPalette("/approvals", false);
    expect(fetcher).not.toHaveBeenCalled();

    renderPalette("/approvals");
    await act(async () => {
      await vi.waitFor(() => expect(queryClient.getQueryState(["home-summary"])?.status).toBe("success"));
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(fetcher).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("/api/v1/home-summary"), expect.any(Object));
    expect(roomOptions()[0]?.getAttribute("aria-label")).toContain("等你拍板");
  });

  it("shows live decision and working-assistant counts without fetching", async () => {
    const fetcher = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetcher);
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 2,
        pending_redemptions: [
          redemption("join-1"),
          redemption("join-2", { redeemer_display_name: "阿澄", redeemer_username: "acheng" }),
        ],
        seats: [seat("seat-1", "room-1", "Muse"), seat("seat-2", "room-1", "Gemini")],
        workStates: [
          { seatId: "seat-1", workState: "working", updatedAt: "2026-11-30T11:20:00Z" },
          { seatId: "seat-2", workState: "working", updatedAt: "2026-11-30T11:21:00Z" },
        ],
      },
    }));
    renderPalette();

    expect(host.textContent).toContain("待我拍板 2 条");
    expect(host.textContent).toContain("正在干活的助手 2 位");
    expect(fetcher).not.toHaveBeenCalled();

    const working = [...host.querySelectorAll("button")]
      .find((button) => button.textContent?.includes("正在干活的助手 2 位"));
    expect(working).toBeDefined();
    await act(async () => working?.click());
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-1");
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("finds high-frequency intents by plain Chinese, pinyin, and initials", async () => {
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-1")],
      },
    }));
    renderPalette();

    await type("拍板");
    expect(host.textContent).toContain("待我拍板 1 条");

    await type("shenpi");
    expect(host.textContent).toContain("待我拍板 1 条");

    await type("dwpb");
    expect(host.textContent).toContain("待我拍板 1 条");

    await type("xjjmfj");
    expect(host.textContent).toContain("新建加密房间");

    await type("zzghdzs");
    expect(host.textContent).toContain("正在干活的助手");

    await type("ckjj");
    expect(host.textContent).toContain("查看快捷键说明");
  });

  it("surfaces pending approvals for 审批 and focuses the matching decision card after Enter", async () => {
    vi.useFakeTimers();
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-1")],
      },
    }));
    renderPalette();
    const card = document.createElement("section");
    card.setAttribute("data-stream-kind", "decision");
    card.setAttribute("aria-label", "林小满的加入申请");
    card.innerHTML = "<button type=\"button\">同意</button>";
    document.body.appendChild(card);

    await type("审批");
    expect(host.textContent).toContain("林小满想进入「发布冲刺」");
    expect(host.textContent).toContain("去拍板");
    const activeOption = [...host.querySelectorAll('[role="option"]')]
      .find((item) => item.getAttribute("aria-selected") === "true");
    expect(activeOption?.textContent).toContain("林小满想进入");

    await press("Enter");
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-1?panel=members");
    await act(async () => {
      vi.advanceTimersByTime(180);
      await Promise.resolve();
    });
    expect(document.activeElement).toBe(card);
    expect(card.classList.contains("parlor-command-focus")).toBe(true);
  });

  it("surfaces blocked assistants for 卡住 with a readable aria label", async () => {
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        seats: [seat("seat-1", "room-1", "Muse")],
        workStates: [{ seatId: "seat-1", workState: "blocked", updatedAt: "2026-11-30T11:20:00Z" }],
      },
    }));
    renderPalette();

    await type("卡住");
    const option = [...host.querySelectorAll('[role="option"]')]
      .find((item) => item.textContent?.includes("Muse卡住了"));
    expect(option).toBeDefined();
    expect(option?.getAttribute("aria-label")).toContain("看看");
    expect(option?.getAttribute("aria-label")).toContain("Muse卡住了");
  });

  it("dispatches lock, search, and invite intent inside a room instead of knowing room internals", async () => {
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": { name: "发布冲刺", transport: "xmtp" },
    }));
    renderPalette("/rooms/room-1");
    const events: unknown[] = [];
    const listener = (event: Event) => events.push((event as CustomEvent<unknown>).detail);
    window.addEventListener("parlor:room-command", listener);

    for (const label of ["锁上这个房间", "搜索这个房间", "邀请进这个房间"]) {
      const action = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes(label));
      expect(action, label).toBeDefined();
      await act(async () => action?.click());
    }

    expect(events).toEqual([
      { type: "room.lock" },
      { type: "room.search" },
      { type: "room.invite" },
    ]);
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-1");
    window.removeEventListener("parlor:room-command", listener);
  });

  it("switches theme instantly from the palette", async () => {
    renderPalette();

    await type("深色");
    const dark = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("切换到深色外观"));
    expect(dark).toBeDefined();
    await act(async () => dark?.click());

    expect(localStorage.getItem("mapr-theme")).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("restores focus to the control that opened the palette", async () => {
    const opener = document.createElement("button");
    opener.type = "button";
    opener.textContent = "打开命令面板";
    document.body.appendChild(opener);
    opener.focus();
    renderPalette();
    expect(document.activeElement).toBe(input());

    act(() => root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/home"]}>
          <CommandPalette open={false} rooms={fallbackRooms} onClose={onClose}
            onCreateRoom={onCreateRoom} onShowShortcuts={onShowShortcuts} />
          <LocationProbe />
        </MemoryRouter>
      </QueryClientProvider>,
    ));

    expect(document.activeElement).toBe(opener);
  });

  it("keeps keyboard selection, empty state, create-room, navigation, and shortcut help behavior", async () => {
    renderPalette();
    const selected = () => [...host.querySelectorAll('[role="option"]')]
      .find((option) => option.getAttribute("aria-selected") === "true");
    expect(document.activeElement).toBe(input());
    expect(host.textContent).toContain("新建加密房间");
    expect(host.textContent).toContain("↑↓ 选择 · Enter 打开 · Esc 关闭");

    await press("ArrowDown");
    expect(selected()).toBeDefined();
    await press("ArrowUp");
    expect(selected()).toBeDefined();

    const create = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("新建加密房间"));
    await act(async () => create?.click());
    expect(onCreateRoom).toHaveBeenCalledTimes(1);

    const shortcuts = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("查看快捷键"));
    await act(async () => shortcuts?.click());
    expect(onShowShortcuts).toHaveBeenCalledTimes(1);

    await type("不存在的操作");
    expect(host.textContent).toContain("没有找到匹配操作");
    await press("Escape");
    expect(onClose).toHaveBeenCalled();
  });
});
