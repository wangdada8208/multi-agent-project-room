// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { BrowserRouter, MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HomePendingRedemption, HomeRoomSummary, HomeSummaryResponse, HomeSummaryRoom } from "../../lib/api";
import type { SeatView } from "../../hubContracts.generated";
import type { ApprovalCenterItem, ApprovalDecisionEntry } from "../../hooks/useApprovalCenter";
import type { ApprovalDecisionAction } from "../../lib/domain/pendingRequests";
import type { Room } from "../../types/chat";
import { PROPERTY_RUNS, propertySeed } from "../../__properties__/propertyTestUtils";
import { CommandPalette } from "./CommandPalette";

const routerProbe = vi.hoisted(() => ({ navigateCalls: 0 }));
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return {
    ...actual,
    useNavigate: () => {
      const useActualNavigate = actual.useNavigate as unknown as () => (...args: unknown[]) => void;
      const navigate = useActualNavigate();
      return (...args: unknown[]) => {
        routerProbe.navigateCalls += 1;
        return navigate(...args);
      };
    },
  };
});

const fallbackRooms: Room[] = [
  { id: "legacy-room", name: "旧入口房间", description: "只在没有缓存时兜底", created_at: "2026-11-28T00:00:00Z" },
];
const searchCharacters = [..."abcdefgzxyz0123456789房间助手审批等你处理深色快捷键"];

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

async function readPaletteCss(): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const source: unknown = fs.readFileSync(`${processLike.cwd()}/src/components/layout/CommandPalette.css`, "utf8");
  if (typeof source !== "string") throw new Error("could not read command palette css");
  return source;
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
  let onCreateRoom: ReturnType<typeof vi.fn<(initialRoomName?: string) => void>>;
  let onShowShortcuts: ReturnType<typeof vi.fn<() => void>>;
  let onClose: ReturnType<typeof vi.fn<() => void>>;
  let onScheduleApprovalDecisions: ReturnType<typeof vi.fn<(items: readonly ApprovalCenterItem[], action: ApprovalDecisionAction) => string | null>>;
  let onUndoApprovalDecisionBatch: ReturnType<typeof vi.fn<(batchId: string) => void>>;
  let approvalDecisionEntries: Record<string, ApprovalDecisionEntry>;
  let approvalDecisionErrors: Record<string, string>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    if (!HTMLElement.prototype.scrollIntoView) {
      HTMLElement.prototype.scrollIntoView = vi.fn();
    }
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      callback(0);
      return 1;
    });
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    onCreateRoom = vi.fn<(initialRoomName?: string) => void>();
    onShowShortcuts = vi.fn<() => void>();
    onClose = vi.fn<() => void>();
    onScheduleApprovalDecisions = vi.fn<(items: readonly ApprovalCenterItem[], action: ApprovalDecisionAction) => string | null>(() => null);
    onUndoApprovalDecisionBatch = vi.fn<(batchId: string) => void>();
    approvalDecisionEntries = {};
    approvalDecisionErrors = {};
    routerProbe.navigateCalls = 0;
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
            onCreateRoom={onCreateRoom} onShowShortcuts={onShowShortcuts}
            approvalDecisionEntries={approvalDecisionEntries}
            approvalDecisionErrors={approvalDecisionErrors}
            approvalUndoWindowMs={5000}
            onScheduleApprovalDecisions={onScheduleApprovalDecisions}
            onUndoApprovalDecisionBatch={onUndoApprovalDecisionBatch} />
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

  function attentionOptions(): HTMLElement[] {
    return [...host.querySelectorAll<HTMLElement>(".command-palette__item--attention")];
  }

  function activeOption(): HTMLElement {
    const option = host.querySelector<HTMLElement>('[role="option"][aria-selected="true"]');
    if (!option) throw new Error("missing active option");
    return option;
  }

  async function armSelectionMode() {
    await press("ArrowDown");
    await press("ArrowUp");
  }

  async function selectFirstAttention() {
    await press("ArrowDown");
    for (let step = 0; step < 40; step += 1) {
      if (activeOption().className.includes("command-palette__item--attention")) return;
      await press("ArrowDown");
    }
    throw new Error("no attention option found");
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
      .toEqual(["等你拍板", "已完成", "正在处理", "空闲", "空闲"]);
    expect([...host.querySelectorAll(".command-palette__group-heading > span")].map((node) => node.textContent))
      .toEqual(["快速切房", "等你处理", "助手总览", "常用操作"]);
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
      <section>
        <button type="button" data-command-rescan-assistants>重新扫描本电脑</button>
      </section>,
      true,
    );
    const button = host.querySelector<HTMLButtonElement>("[data-command-rescan-assistants]")!;
    button.addEventListener("click", rescan);
    button.disabled = true;
    await type("ｑｊｒｙｃｓｄｎｚｓ");
    expect(host.querySelector('[aria-selected="true"]')?.textContent).toContain("重扫电脑助手");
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
    }), { seed: propertySeed(93), numRuns: 100 });
  });

  it("fixed-seed search filtering never widens as the query grows", async () => {
    renderPalette();
    const searchText = fc.array(fc.constantFrom(...searchCharacters), { maxLength: 12 }).map((characters) => characters.join(""));
    await fc.assert(fc.asyncProperty(searchText, searchText, async (prefix, suffix) => {
      await type(prefix);
      const before = host.querySelectorAll('[role="option"]').length;
      await type(`${prefix}${suffix}`);
      const after = host.querySelectorAll('[role="option"]').length;
      expect(after).toBeLessThanOrEqual(before);
    }), { seed: propertySeed(95), numRuns: PROPERTY_RUNS });
  });

  it("fixed-seed arrow-key sequences cycle safely and empty results stay inert", async () => {
    const step = fc.constantFrom("ArrowDown", "ArrowUp");
    renderPalette();
    const typeAfterReset = async (value: string) => {
      await act(async () => {
        setNativeValue(input(), "＃reset");
        setNativeValue(input(), value);
        await Promise.resolve();
      });
    };
    const expectSelected = async (expectedRow: HTMLElement) => {
      await vi.waitFor(() => {
        expect(expectedRow.getAttribute("aria-selected")).toBe("true");
        expect(input().getAttribute("aria-activedescendant")).toBe(expectedRow.id);
      }, { timeout: 250, interval: 5 });
    };
    await fc.assert(fc.asyncProperty(
      fc.array(step, { minLength: 1, maxLength: 8 }),
      fc.boolean(),
      async (steps, useEmptyResult) => {
        onClose.mockClear();
        await typeAfterReset(useEmptyResult ? "∅∅∅" : "");
        const options = () => [...host.querySelectorAll<HTMLElement>('[role="option"]')];
        if (useEmptyResult) {
          expect(options()).toHaveLength(0);
          for (const keyName of steps) {
            await press(keyName);
            expect(host.querySelector('[aria-selected="true"]')).toBeNull();
            expect(input().getAttribute("aria-activedescendant")).toBeNull();
          }
          const navigationsBefore = routerProbe.navigateCalls;
          await press("Enter");
          expect(routerProbe.navigateCalls).toBe(navigationsBefore);
          expect(onClose).not.toHaveBeenCalled();
          return;
        }

        const rowCount = options().length;
        expect(rowCount).toBeGreaterThan(1);
        let expectedIndex = 0;
        for (const keyName of steps) {
          await press(keyName);
          expectedIndex = (expectedIndex + (keyName === "ArrowDown" ? 1 : -1) + rowCount) % rowCount;
          await expectSelected(options()[expectedIndex]);
        }
      },
    ), { seed: propertySeed(96), numRuns: 40 });
  });

  it("keeps canonical pinyin and initials usable with arbitrary casing and syllable separators", async () => {
    renderPalette();
    const actions = [
      { full: ["dai", "wo", "pai", "ban"], initials: "dwpb", label: "待我拍板" },
      { full: ["qie", "huan", "dao", "shen", "se", "wai", "guan"], initials: "qhdsswg", label: "切换到深色外观" },
      { full: ["qu", "jie", "ru", "ye", "chong", "sao", "dian", "nao", "zhu", "shou"], initials: "qjrycsdnzs", label: "重扫电脑助手" },
      { full: ["da", "kai", "kuai", "jie", "jian", "shuo", "ming"], initials: "dkkjjsm", label: "打开快捷键说明" },
      { full: ["she", "zhi"], initials: "sz", label: "打开设置" },
      { full: ["pei", "dui"], initials: "pd", label: "去电脑助手接入" },
    ];
    await fc.assert(fc.asyncProperty(
      fc.constantFrom(...actions),
      fc.boolean(),
      fc.boolean(),
      fc.constantFrom("", " ", "  ", "\t"),
      async ({ full, initials, label }, short, uppercase, separator) => {
        const query = (short ? [...initials] : full).join(separator);
        await type(uppercase ? query.toUpperCase() : query);
        await vi.waitFor(() => {
          expect(host.querySelector('[aria-selected="true"]')?.textContent).toContain(label);
        }, { timeout: 250, interval: 5 });
      },
    ), { seed: propertySeed(94), numRuns: 60 });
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

  it("keeps the plain common actions visible and reaches home with one Enter", async () => {
    renderPalette("/rooms/legacy-room");

    for (const label of ["新建房间", "去首页", "去等你处理", "去助手页", "去电脑助手接入", "打开设置", "打开快捷键说明"]) {
      expect(host.textContent).toContain(label);
    }
    expect(host.querySelector(".command-palette")?.textContent).not.toMatch(/\b(?:xmtp|redemption|scope|webhook|token|rpc|api)\b/iu);

    await type("去首页");
    await press("Enter");
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/home");
  });

  it("keeps the palette surface opaque, bordered, and free of backdrop blur", async () => {
    const css = await readPaletteCss();
    expect(css).toMatch(/\.command-palette\.lg-dialog > \.lg-dialog-card\.lg-glass\s*\{[^}]*border:\s*1px solid var\(--border-2\);[^}]*background:\s*var\(--bg-surface\);[^}]*box-shadow:\s*var\(--sh-lift\);[^}]*backdrop-filter:\s*none;/u);
    expect(css).not.toMatch(/\.command-palette\.lg-dialog > \.lg-dialog-card\.lg-glass\s*\{[^}]*color-mix/u);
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
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-1?focus=assistant&seat=seat-2");
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("cancels a pending agents rescan retry when the palette unmounts", async () => {
    vi.useFakeTimers();
    const discovery = document.createElement("section");
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("data-command-rescan-assistants", "");
    button.disabled = true;
    button.textContent = "重新扫描本电脑";
    discovery.appendChild(button);
    document.body.appendChild(discovery);
    const rescan = vi.fn();
    button.addEventListener("click", rescan);
    renderPalette("/home", true, undefined, true);

    await type("ｑｊｒｙｃｓｄｎｚｓ");
    await press("Enter");
    expect(window.location.pathname).toBe("/agents");
    act(() => root.render(null));
    button.disabled = false;

    await act(async () => {
      vi.advanceTimersByTime(3000);
      await Promise.resolve();
    });
    expect(rescan).not.toHaveBeenCalled();
    discovery.remove();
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
    expect(host.textContent).toContain("新建房间");

    await type("zzghdzs");
    expect(host.textContent).toContain("正在干活的助手");

    await type("dkkj");
    expect(host.textContent).toContain("打开快捷键说明");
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
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/rooms/room-1?panel=members&focus=approval&redemption=join-1");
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
    vi.restoreAllMocks();
    const opener = document.createElement("button");
    opener.type = "button";
    opener.textContent = "打开命令面板";
    document.body.appendChild(opener);
    opener.focus();
    renderPalette();
    await vi.waitFor(() => expect(document.activeElement).toBe(input()));

    renderPalette("/home", false);

    await vi.waitFor(() => expect(document.activeElement).toBe(opener));
    opener.remove();
  });

  it("processes five pending items inline without navigating and advances to the next item", async () => {
    let batchCounter = 0;
    onScheduleApprovalDecisions.mockImplementation(() => `batch-${++batchCounter}`);
    const approvals = Array.from({ length: 4 }, (_, index) => redemption(`join-${index + 1}`, {
      created_at: `2026-11-30T11:0${index}:00Z`,
      redeemer_display_name: `申请人${index + 1}`,
    }));
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: approvals.length,
        pending_redemptions: approvals,
        seats: [seat("seat-1", "room-1", "Muse")],
        workStates: [{ seatId: "seat-1", workState: "blocked", updatedAt: "2026-11-30T11:20:00Z" }],
      },
    }));
    renderPalette();

    expect(activeOption().textContent).not.toContain("申请人1");
    await selectFirstAttention();
    expect(activeOption().textContent).toContain("Muse卡住了");
    expect(host.querySelector(".command-palette__footer")?.textContent).toContain("稍后");

    for (const keyName of ["s", "a", "r", "a", "r"]) {
      const navigationsBefore = routerProbe.navigateCalls;
      await press(keyName);
      expect(routerProbe.navigateCalls).toBe(navigationsBefore);
      expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/home");
      expect(onClose).not.toHaveBeenCalled();
    }

    expect(onScheduleApprovalDecisions.mock.calls.map(([items]) => items.map((item) => item.id))).toEqual([
      ["join-1"],
      ["join-2"],
      ["join-3"],
      ["join-4"],
    ]);
    expect(host.textContent).not.toContain("Muse卡住了");
    expect(host.querySelector(".command-palette__result")?.textContent).toContain("可撤销");
    expect(routerProbe.navigateCalls).toBe(0);
  });

  it("uses initial letters as search text until arrow keys enter selection mode", async () => {
    onScheduleApprovalDecisions.mockImplementation(() => "batch-search");
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-1")],
      },
    }));
    renderPalette();

    await press("a");
    expect(onScheduleApprovalDecisions).not.toHaveBeenCalled();
    await selectFirstAttention();
    await press("a");
    expect(onScheduleApprovalDecisions).toHaveBeenCalledTimes(1);
  });

  it("multi-selects attention rows and sends one exact batch", async () => {
    onScheduleApprovalDecisions.mockImplementation(() => "batch-multi");
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 3,
        pending_redemptions: [
          redemption("join-1", { created_at: "2026-11-30T11:00:00Z", redeemer_display_name: "申请人1" }),
          redemption("join-2", { created_at: "2026-11-30T11:01:00Z", redeemer_display_name: "申请人2" }),
          redemption("join-3", { created_at: "2026-11-30T11:02:00Z", redeemer_display_name: "申请人3" }),
        ],
      },
    }));
    renderPalette();
    await selectFirstAttention();

    await press("*");
    expect(activeOption().getAttribute("aria-label")).toContain("已选中");
    await press("ArrowDown");
    await press("*");
    expect(host.querySelector(".command-palette__footer")?.textContent).toContain("同意 2 条");
    await press("r");

    expect(onScheduleApprovalDecisions).toHaveBeenCalledTimes(1);
    const [items, action] = onScheduleApprovalDecisions.mock.calls[0];
    expect(items.map((item) => item.id)).toEqual(["join-1", "join-2"]);
    expect(action).toBe("reject");
    expect(host.textContent).toContain("申请人3");
    expect(routerProbe.navigateCalls).toBe(0);
  });

  it("shows exact success and failure counts for a partially failed batch", async () => {
    onScheduleApprovalDecisions.mockImplementation(() => "batch-partial");
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 2,
        pending_redemptions: [
          redemption("join-1", { created_at: "2026-11-30T11:00:00Z" }),
          redemption("join-2", { created_at: "2026-11-30T11:01:00Z" }),
        ],
      },
    }));
    renderPalette();
    await selectFirstAttention();
    await press("*");
    await press("ArrowDown");
    await press("*");
    await press("a");

    const [items] = onScheduleApprovalDecisions.mock.calls[0];
    approvalDecisionEntries = {
      [items[0].id]: { item: items[0], action: "approve", batchId: "batch-partial", status: "succeeded" },
    };
    approvalDecisionErrors = { [items[1].id]: "网络异常" };
    renderPalette();

    const result = host.querySelector(".command-palette__result");
    expect(result?.textContent).toContain("已处理 1");
    expect(result?.textContent).toContain("失败 1");
    expect(result?.textContent).toContain("可撤销 0");
    expect(result?.textContent).not.toContain("已处理 2");
  });

  it("sends the visible undo action back to the existing approval queue", async () => {
    onScheduleApprovalDecisions.mockImplementation(() => "batch-undo");
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-1")],
      },
    }));
    renderPalette();
    await selectFirstAttention();
    await press("a");

    const [items] = onScheduleApprovalDecisions.mock.calls[0];
    approvalDecisionEntries = {
      [items[0].id]: { item: items[0], action: "approve", batchId: "batch-undo", status: "undo" },
    };
    renderPalette();
    const undo = host.querySelector<HTMLButtonElement>(".command-palette__undo");
    expect(undo?.textContent).toContain("撤销可撤销的 1 条");
    await act(async () => undo?.click());

    expect(onUndoApprovalDecisionBatch).toHaveBeenCalledExactlyOnceWith("batch-undo");
  });

  it("never executes letters or Enter during IME composition", async () => {
    onScheduleApprovalDecisions.mockImplementation(() => "batch-ime");
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": {
        name: "发布冲刺",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-1")],
      },
    }));
    renderPalette();
    await selectFirstAttention();

    await act(async () => {
      input().dispatchEvent(new KeyboardEvent("keydown", { key: "a", bubbles: true, cancelable: true, isComposing: true }));
      input().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true, isComposing: true }));
      await Promise.resolve();
    });
    expect(onScheduleApprovalDecisions).not.toHaveBeenCalled();
    expect(routerProbe.navigateCalls).toBe(0);
    await press("a");
    expect(onScheduleApprovalDecisions).toHaveBeenCalledTimes(1);
  });

  it("keeps the cmdk highlight and the input's active descendant in sync when wrapping", async () => {
    renderPalette();
    const list = host.querySelector("#command-palette-list");
    const options = [...(list?.querySelectorAll('[role="option"]') ?? [])];
    expect(list?.hasAttribute("cmdk-list")).toBe(true);
    expect(options.length).toBeGreaterThan(1);
    const expectActive = (option: Element) => {
      expect([...list!.querySelectorAll('[aria-selected="true"]')]).toEqual([option]);
      expect(option.getAttribute("data-selected")).toBe("true");
      expect(input().getAttribute("aria-activedescendant")).toBe(option.id);
    };
    expectActive(options[0]);
    await press("ArrowUp");
    expectActive(options.at(-1)!);
    await press("ArrowDown");
    expectActive(options[0]);
    await act(async () => options[1].dispatchEvent(new MouseEvent("pointermove", { bubbles: true })));
    expectActive(options[1]);
  });

  it("keeps keyboard selection, empty state, create-room, navigation, and shortcut help behavior", async () => {
    renderPalette();
    const selected = () => [...host.querySelectorAll('[role="option"]')]
      .find((option) => option.getAttribute("aria-selected") === "true");
    expect(document.activeElement).toBe(input());
    expect(host.textContent).toContain("新建房间");
    expect(host.textContent).toContain("选择");
    expect(host.textContent).toContain("打开");
    expect(host.textContent).toContain("关闭");
    expect(host.querySelector(".command-palette__footer")?.textContent).toBe("↑↓ 选择 · Enter 打开 · Esc 关闭");

    await press("ArrowDown");
    expect(selected()).toBeDefined();
    await press("ArrowUp");
    expect(selected()).toBeDefined();

    const create = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("新建房间"));
    await act(async () => create?.click());
    expect(onCreateRoom).not.toHaveBeenCalled();
    renderPalette("/home", false);
    await vi.waitFor(() => expect(onCreateRoom).toHaveBeenCalledTimes(1));

    renderPalette();
    const shortcuts = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("打开快捷键"));
    await act(async () => shortcuts?.click());
    expect(onShowShortcuts).not.toHaveBeenCalled();
    renderPalette("/home", false);
    await vi.waitFor(() => expect(onShowShortcuts).toHaveBeenCalledTimes(1));
    renderPalette();

    await type("不存在的操作");
    expect(host.textContent).toContain("没有找到匹配操作");
    await press("Escape");
    expect(onClose).toHaveBeenCalled();
  });

  it("shows the local-only privacy note in plain words in the zero state", () => {
    renderPalette();
    const note = host.querySelector(".command-palette__privacy");
    expect(note?.textContent).toContain("只在这台电脑已解锁的消息里查找，平台看不到聊天内容");
    expect(host.querySelector(".command-palette")?.textContent)
      .not.toMatch(/xmtp|vault|e2ee|payload/iu);
  });

  it("shows quiet shortcut capsules at the row end in the zero state", () => {
    renderPalette();
    const createRow = [...host.querySelectorAll<HTMLButtonElement>(".command-palette__item--command")]
      .find((row) => row.textContent?.includes("新建房间"));
    expect(createRow?.querySelector(".command-palette__shortcut")?.textContent).toBe("N");
    const roomRow = host.querySelector('.command-palette__item--room .command-palette__shortcut');
    expect(roomRow?.textContent).toBe("↵");
    expect(host.querySelector(".command-palette__footer")?.textContent).toContain("Esc");
  });

  it("puts recently visited rooms first in the zero state with a recent badge", () => {
    localStorage.setItem("mapr-command-palette-recents", JSON.stringify(["room-c"]));
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-a": { name: "甲房" },
      "room-b": { name: "乙房" },
      "room-c": { name: "丙房" },
    }));
    renderPalette();
    expect(roomOptions().map((row) => row.querySelector("strong")?.textContent).slice(0, 3))
      .toEqual(["丙房", "甲房", "乙房"]);
    expect(roomOptions()[0].querySelector(".command-palette__recent")?.textContent).toBe("最近");
    expect(roomOptions()[1].querySelector(".command-palette__recent")).toBeNull();
  });

  it("ignores stored recents that no longer name an existing room", () => {
    localStorage.setItem("mapr-command-palette-recents", JSON.stringify(["gone-room", "room-b"]));
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-a": { name: "甲房" },
      "room-b": { name: "乙房" },
    }));
    renderPalette();
    expect([...host.querySelectorAll(".command-palette__item--room .command-palette__recent")]).toHaveLength(1);
    expect(roomOptions()[0].querySelector("strong")?.textContent).toBe("乙房");
  });

  it("records a visited room so the next zero state surfaces it first", async () => {
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-a": { name: "甲房" },
      "room-b": { name: "乙房" },
    }));
    renderPalette();
    const target = roomOptions().find((row) => row.textContent?.includes("乙房"));
    await act(async () => target?.click());
    expect(JSON.parse(localStorage.getItem("mapr-command-palette-recents") ?? "[]")).toEqual(["room-b"]);
    await act(async () => Promise.resolve());
    expect(roomOptions()[0].querySelector("strong")?.textContent).toBe("乙房");
    expect(roomOptions()[0].querySelector(".command-palette__recent")?.textContent).toBe("最近");
  });

  it("offers clearing the search text from the no-match state and restores every option", async () => {
    renderPalette();
    await type("∅∅不存在xyz");
    expect(roomOptions()).toHaveLength(0);
    const clear = [...host.querySelectorAll<HTMLButtonElement>(".command-palette__empty-action")]
      .find((button) => button.textContent?.includes("清空搜索词"));
    expect(clear).toBeDefined();
    await act(async () => clear?.click());
    expect(input().value).toBe("");
    expect(document.activeElement).toBe(input());
    expect(host.querySelectorAll('[role="option"]').length).toBeGreaterThan(0);
  });

  it("creates a room carrying the searched name from the no-match state", async () => {
    renderPalette();
    await type("周末计划室");
    const create = [...host.querySelectorAll<HTMLButtonElement>(".command-palette__empty-action")]
      .find((button) => button.textContent?.includes("周末计划室"));
    expect(create?.textContent).toContain("新建房间");
    await act(async () => create?.click());
    expect(onClose).toHaveBeenCalled();
    expect(onCreateRoom).not.toHaveBeenCalled();
    renderPalette("/home", false);
    await vi.waitFor(() => expect(onCreateRoom).toHaveBeenCalledTimes(1));
    expect(onCreateRoom).toHaveBeenCalledWith("周末计划室");
  });

  it("shows the searched name in the no-match state without leaving a dead end", async () => {
    renderPalette();
    await type("不存在的操作zzz");
    expect(host.querySelector(".command-palette__empty-title")?.textContent).toBe("没有找到匹配操作");
    expect(host.querySelector(".command-palette__empty")?.textContent).toContain("不存在的操作zzz");
    expect(host.querySelectorAll(".command-palette__empty-action")).toHaveLength(2);
  });

  it("jumps to the first and last rows with Home and End", async () => {
    renderPalette();
    const options = () => [...host.querySelectorAll<HTMLElement>('[role="option"]')];
    const initialCount = options().length;
    expect(initialCount).toBeGreaterThan(1);
    await press("End");
    expect(options()[initialCount - 1].getAttribute("aria-selected")).toBe("true");
    expect(input().getAttribute("aria-activedescendant")).toBe(options()[initialCount - 1].id);
    await press("Home");
    expect(options()[0].getAttribute("aria-selected")).toBe("true");
    expect(input().getAttribute("aria-activedescendant")).toBe(options()[0].id);
  });

  it("keeps the combobox contract wired to the highlighted option", async () => {
    renderPalette();
    const field = input();
    expect(field.getAttribute("role")).toBe("combobox");
    expect(field.getAttribute("aria-expanded")).toBe("true");
    expect(field.getAttribute("aria-controls")).toBe("command-palette-list");
    expect(field.getAttribute("aria-autocomplete")).toBe("list");
    await press("ArrowDown");
    const highlighted = host.querySelector('[role="option"][aria-selected="true"]');
    expect(highlighted).not.toBeNull();
    expect(field.getAttribute("aria-activedescendant")).toBe(highlighted?.id);
  });

  it("closes from the visible close button", async () => {
    renderPalette();
    const close = host.querySelector<HTMLButtonElement>('button[aria-label="关闭命令面板"]');
    expect(close).not.toBeNull();
    await act(async () => close?.click());
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps skeleton rows at the full row height so loading cannot shift layout", async () => {
    const css = await readPaletteCss();
    expect(css).toMatch(/\.command-palette__skeleton-row\s*\{[^}]*min-height:\s*40px;/u);
    expect(css).toMatch(/\.command-palette__skeleton-row \{ min-height: 44px; \}/u);
    expect(css).toMatch(/\.command-palette__skeleton-row \{ min-height: 52px; \}/u);
  });

  it("keeps no-match actions at the 40px desktop and 44px small-screen floors", async () => {
    const css = await readPaletteCss();
    expect(css).toMatch(/\.command-palette__empty-action \{[^}]*min-height:\s*40px;/u);
    expect(css).toMatch(/\.command-palette__empty-action \{ min-height: 44px; \}/u);
  });

  it("groups typed results under the plain room and assistant headings", async () => {
    queryClient.setQueryData(["home-summary"], homeSummary({
      "room-1": { name: "发布冲刺", seats: [seat("seat-1", "room-1", "Muse")] },
    }));
    renderPalette();
    await type("发布");
    const headings = () => [...host.querySelectorAll(".command-palette__group-heading > span")].map((node) => node.textContent);
    expect(headings()).toContain("快速切房");
    expect(roomOptions().map((row) => row.querySelector("strong")?.textContent)).toEqual(["发布冲刺"]);
    await type("助手");
    expect(headings()).toContain("助手总览");
  });

  it("renders the same plain zero state under the dark theme", () => {
    document.documentElement.dataset.theme = "dark";
    renderPalette();
    expect(host.querySelector(".command-palette__privacy")?.textContent)
      .toContain("平台看不到聊天内容");
    expect(host.querySelectorAll(".command-palette__shortcut").length).toBeGreaterThan(2);
  });

  it("fixed-seed arbitrary queries always keep exactly one highlight or a productive empty state", async () => {
    renderPalette();
    await fc.assert(fc.asyncProperty(
      fc.string({ unit: "binary", maxLength: 30 }),
      async (value) => {
        await type(value);
        const options = host.querySelectorAll('[role="option"]');
        if (options.length === 0) {
          expect(host.querySelectorAll(".command-palette__empty-action").length).toBe(2);
        } else {
          expect(host.querySelectorAll('[aria-selected="true"]')).toHaveLength(1);
        }
      },
    ), { seed: propertySeed(18507), numRuns: 40 });
  });
});
