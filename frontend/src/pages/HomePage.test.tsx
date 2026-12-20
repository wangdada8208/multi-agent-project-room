// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchHubActivity } from "../lib/activityApi";
import {
  fetchRooms,
  getHomeSummary,
  type HomePendingRedemption,
  type HomeRoomSummary,
  type HomeSummaryResponse,
  type HomeSummaryRoom,
} from "../lib/api";
import type { SeatView } from "../hubContracts.generated";
import { listRoomRedemptions, listRoomSeats } from "../lib/localHelper";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import { HomePage } from "./HomePage";

vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));
vi.mock("../lib/activityApi", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/activityApi")>(),
  fetchHubActivity: vi.fn(),
}));
vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
  listRoomRedemptions: vi.fn(),
  listRoomSeats: vi.fn(),
}));

const room: Room = {
  id: "room-1",
  name: "第一个房间",
  description: "",
  created_by: "user-1",
  created_at: "2026-11-28T00:00:00Z",
  transport: "xmtp",
  xmtp_group_id: "group-1",
  settings_version: 0,
};

function summaryRoom(input: Room): HomeSummaryRoom {
  return {
    id: input.id,
    name: input.name,
    description: input.description || null,
    created_by: input.created_by ?? null,
    is_active: true,
    transport: input.transport ?? "xmtp",
    xmtp_group_id: input.xmtp_group_id ?? null,
    settings_version: input.settings_version ?? 0,
    created_at: input.created_at,
  };
}

function seat(overrides: Partial<SeatView> = {}): SeatView {
  return {
    seat_id: "seat-1",
    room_id: "room-1",
    agent_user_id: "agent-1",
    agent_display_name: "Codex",
    owner_user_id: "user-1",
    kind: "codex",
    trust_tier: "local-cli",
    xmtp_address: "0xabc",
    group_status: "pending",
    source: "helper",
    paused_at: null,
    ...overrides,
  };
}

function pendingRedemption(overrides: Partial<HomePendingRedemption> = {}): HomePendingRedemption {
  return {
    id: "redemption-1",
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
    ...overrides,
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

function homeSummaryPayload(
  rooms: Room[],
  configure?: (summary: HomeRoomSummary, room: Room) => void,
): HomeSummaryResponse {
  const summaries: Record<string, HomeRoomSummary> = {};
  for (const input of rooms) {
    const summary = roomSummary(input.id);
    configure?.(summary, input);
    summaries[input.id] = summary;
  }
  return {
    rooms: rooms.map(summaryRoom),
    room_summaries: summaries,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function mockHome(rooms: Room[], configure?: (summary: HomeRoomSummary, room: Room) => void) {
  const payload = homeSummaryPayload(rooms, configure);
  vi.mocked(getHomeSummary).mockResolvedValue(payload);
  return payload;
}

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;
let undoSession: ReturnType<typeof useAuthStore.getState>;
const fetcher = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  sessionStorage.clear();
  undoSession = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "user-1", username: "new-user", display_name: "新用户", user_type: "human" },
    token: "test-token",
    displayName: "新用户",
    userType: "human",
    isAuthenticated: true,
  });
  vi.mocked(fetchRooms).mockReset().mockResolvedValue([]);
  vi.mocked(getHomeSummary).mockReset().mockResolvedValue(homeSummaryPayload([]));
  vi.mocked(listRoomSeats).mockReset().mockResolvedValue([]);
  vi.mocked(listRoomRedemptions).mockReset().mockResolvedValue([]);
  vi.mocked(fetchHubActivity).mockReset().mockResolvedValue({ room_id: "", items: [], checkpoints: [], count: 0 });
  fetcher.mockReset().mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.endsWith("/permissions")) {
      return Response.json({
        members: [{ user_id: "user-1", role: "owner", user_type: "human" }],
      });
    }
    return Response.json({});
  });
  vi.stubGlobal("fetch", fetcher);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  container.remove();
  delete document.body.dataset.testLocation;
  useAuthStore.setState(undoSession);
  localStorage.clear();
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function LocationProbe() {
  const location = useLocation();
  useEffect(() => {
    document.body.dataset.testLocation = `${location.pathname}${location.search}`;
  }, [location]);
  return null;
}

async function renderHome() {
  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/home"]}>
          <LocationProbe />
          <HomePage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
  await act(async () => {
    await Promise.resolve();
  });
}

async function flushQueries(times = 4) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

function setInputValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
}

describe("Q07 homepage onboarding visibility", () => {
  it("ignores the legacy mapr-onboarded click flag for an account with zero rooms", async () => {
    localStorage.setItem("mapr-onboarded", "1");
    await renderHome();
    await flushQueries();

    expect(container.textContent).toContain("开一间加密房间");
    expect(container.textContent).toContain("请助手进房间");
    expect(container.querySelector(".agent-prompt-setup")).toBeNull();
  });

  it("derives step one from a real room and keeps the later steps incomplete", async () => {
    mockHome([room]);
    await renderHome();
    await flushQueries();

    expect(container.textContent).toContain("房间开好了，下一步接助手");
    expect(container.textContent).toContain("开一间加密房间");
    expect(container.textContent).toContain("请助手进房间");
    expect(container.querySelector("details.wb-onb-collapsible")).toBeNull();
  });

  it("shows the real human applicant name and collapses the guide behind a compact row when approval work exists", async () => {
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
    });
    await renderHome();
    await flushQueries();

    const attention = container.querySelector(".wb-attention");
    expect(attention?.textContent).toContain("林小满");
    expect(attention?.textContent).not.toContain("协作者 申请加入");
    const collapsed = container.querySelector<HTMLDetailsElement>("details.wb-onb-collapsible");
    expect(collapsed).not.toBeNull();
    expect(collapsed?.open).toBe(false);
    expect(collapsed?.querySelector("summary")?.textContent).toContain("继续完成新手设置");
    expect(container.querySelector(".wb-rooms-toolbar")).not.toBeNull();
  });

  it("collapses the guide after two of three setup steps are complete even without approval work", async () => {
    mockHome([room], (summary) => {
      summary.seats = [seat()];
      summary.seat_count = 1;
      summary.total_seat_count = 1;
      summary.seat_status_counts = { pending: 1, added: 0, removed: 0 };
    });
    await renderHome();
    await flushQueries();

    const collapsed = container.querySelector<HTMLDetailsElement>("details.wb-onb-collapsible");
    expect(collapsed).not.toBeNull();
    expect(collapsed?.open).toBe(false);
    expect(collapsed?.querySelector("summary")?.textContent).toContain("2/3");
  });

  it("hides the guide only after room, agent seat, and second human member are all real", async () => {
    mockHome([room], (summary) => {
      summary.human_member_count = 2;
      summary.seats = [seat()];
      summary.seat_count = 1;
      summary.total_seat_count = 1;
      summary.seat_status_counts = { pending: 1, added: 0, removed: 0 };
    });
    await renderHome();
    await flushQueries();

    expect(container.textContent).not.toContain("继续完成新手设置");
    expect(container.textContent).not.toContain("两步开始");
    expect(container.textContent).toContain("第一个房间");
  });

  it("prefers exact human_member_count over role-based legacy inference", async () => {
    mockHome([room], (summary) => {
      summary.role = "member";
      summary.human_member_count = 1;
      summary.seats = [seat()];
      summary.seat_count = 1;
      summary.total_seat_count = 1;
      summary.seat_status_counts = { pending: 1, added: 0, removed: 0 };
    });
    await renderHome();
    await flushQueries();

    expect(container.querySelector('[aria-label="第 3 步：邀请一位同事，未完成"]')).not.toBeNull();
  });

  it("uses role-based invited-member inference only when human_member_count is absent", async () => {
    const payload = mockHome([room], (summary) => {
      summary.role = "member";
      summary.seats = [seat()];
      summary.seat_count = 1;
      summary.total_seat_count = 1;
      summary.seat_status_counts = { pending: 1, added: 0, removed: 0 };
      delete summary.human_member_count;
    });
    expect(payload.room_summaries[room.id].human_member_count).toBeUndefined();
    await renderHome();
    await flushQueries();

    expect(container.textContent).not.toContain("继续完成新手设置");
    expect(container.textContent).toContain("第一个房间");
  });

  it("hides the guide only through the explicit dismiss action", async () => {
    await renderHome();
    await flushQueries();
    const dismiss = container.querySelector<HTMLButtonElement>('button[aria-label="收起上手卡"]');
    if (!dismiss) throw new Error("missing explicit dismiss button");
    await act(async () => dismiss.click());
    await flushQueries(2);

    expect(localStorage.getItem("mapr-onboarding-dismissed")).toBe("1");
    expect(localStorage.getItem("mapr-onboarded")).toBeNull();
    expect(container.textContent).not.toContain("先做一件事就能开始");
  });
});

it("keeps the cross-room overview out of the zero-room first-run empty state", async () => {
  await renderHome();
  await flushQueries();

  expect(container.querySelector(".wb-home-status")).toBeNull();
});

it("summarizes what needs attention beside the room creation action", async () => {
  localStorage.setItem("mapr-onboarding-dismissed", "1");
  const payload = mockHome([room], (summary) => {
    summary.pending_redemption_count = 1;
    summary.pending_redemptions = [pendingRedemption({
      id: "redemption-1",
      redeemer_user_id: null,
      redeemer_display_name: null,
      redeemer_username: null,
      created_at: null,
    })];
    summary.seats = [
      seat({
        seat_id: "seat-active",
        agent_user_id: "agent-1",
        agent_display_name: "Codex",
        xmtp_address: "address-1",
        group_status: "added",
        paused_at: null,
      }),
      seat({
        seat_id: "seat-paused",
        agent_user_id: "agent-2",
        agent_display_name: "Claude Code",
        kind: "claude-code",
        xmtp_address: "address-2",
        group_status: "added",
        paused_at: "2026-11-28T01:00:00Z",
      }),
    ];
    summary.seat_count = 2;
    summary.total_seat_count = 2;
    summary.seat_status_counts = { pending: 0, added: 2, removed: 0 };
    summary.paused_seat_count = 1;
    summary.activity_summary = {
      room_id: "room-1",
      items: [{
        id: "activity-1",
        source: "activity",
        actor_kind: "agent",
        actor_id: "agent-1",
        kind: "action_finished",
        status: "ok",
        created_at: new Date().toISOString(),
      }],
      count: 1,
    };
  });
  payload.work_state_summary = { working: 2, blocked: 1, needs_review: 2 };

  await renderHome();
  await flushQueries();

  expect(container.querySelector(".wb-rooms-head p")?.textContent).toContain("等你处理");
  expect(container.querySelector(".wb-rooms-head h1")?.textContent).toMatch(/(?:上|下)午好|晚上好/u);
  expect(container.querySelector(".wb-rooms-head button.wb-home-ask")?.textContent).toContain("新建房间");
  expect(container.querySelector('.app-rail__nav a[href="/approvals"]')).not.toBeNull();
  expect(container.querySelector('.app-rail__nav a[href="/agents"]')).not.toBeNull();
});

describe("Wave 31B attention queue and outcome-first rooms", () => {
  it("shows approval, blocked and review work in triage order while working stays out of the queue", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
      summary.seats = [
        seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" }),
        seat({ seat_id: "seat-review", agent_display_name: "Codex", group_status: "added" }),
        seat({ seat_id: "seat-working", agent_display_name: "Gemini", group_status: "added" }),
      ];
      summary.workStates = [
        { seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" },
        { seatId: "seat-review", workState: "needs_review", updatedAt: "2026-11-28T12:10:00Z" },
        { seatId: "seat-working", workState: "working", updatedAt: "2026-11-28T12:20:00Z" },
      ];
      summary.activity_summary = {
        room_id: room.id,
        count: 1,
        items: [{ id: "activity-1", source: "task_event", actor_kind: "agent", actor_id: "agent-1", kind: "task_completed", status: "completed", title: "整理好的方案", created_at: "2026-11-28T12:30:00Z" }],
      };
    });
    await renderHome();
    await flushQueries();

    const queue = container.querySelector(".wb-attention");
    expect(queue?.textContent).toContain("林小满 想加入 第一个房间");
    expect(queue?.textContent).toContain("Muse 停下来了，等你拍板 第一个房间");
    expect(queue?.textContent).toContain("等你拍板");
    expect(queue?.textContent).toContain("等你验收");
    expect(queue?.textContent).toContain("Codex 交来了 1 项成果，等你验收 第一个房间");
    const pulse = container.querySelector(".wb-attention-pulse");
    expect(pulse?.textContent).toContain("Gemini");
    expect(pulse?.querySelector(".wb-attention-triage__lane--waiting")?.textContent).toContain("等你拍板");
    expect(pulse?.querySelector(".wb-attention-triage__lane--working")?.textContent).toContain("正在处理");
    expect(pulse?.querySelector(".wb-attention-triage__lane--working")?.textContent).toContain("Gemini");
    expect(pulse?.querySelector(".wb-attention-triage__lane--done")?.textContent).toContain("近期房间动态");
    expect(pulse?.querySelector(".wb-attention-triage__lane--done")?.textContent).toContain("整理好的方案");
    expect(pulse?.querySelectorAll(".pd-card")).toHaveLength(3);
    for (const item of queue?.querySelectorAll(".wb-attention__item") ?? []) expect(item.textContent).not.toContain("Gemini");
    const triggers = queue?.querySelectorAll<HTMLButtonElement>(".wb-attention__expand");
    expect(triggers).toHaveLength(3);
    for (const [index, action] of ["进房看", "看看", "去验收"].entries()) {
      await act(async () => triggers?.[index].click());
      expect(queue?.querySelectorAll(".wb-attention__details")).toHaveLength(1);
      expect(queue?.querySelector(".wb-attention__action")?.textContent).toBe(action);
    }
  });

  it("removes the whole queue container when every room is idle", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.workStates = [{ seatId: "seat-1", workState: "idle", updatedAt: null }];
    });
    await renderHome();
    await flushQueries();

    expect(container.querySelector(".wb-attention")).toBeNull();
    expect(container.textContent).not.toContain("去拍板");
  });

  it("sorts rooms needing action before quieter recent rooms and shows the same status on the card", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    const quietRoom: Room = {
      ...room,
      id: "room-quiet",
      name: "安静房间",
      created_at: "2026-11-29T00:00:00Z",
    };
    mockHome([quietRoom, room], (summary, input) => {
      if (input.id !== room.id) {
        summary.workStates = [{ seatId: "seat-quiet", workState: "idle", updatedAt: null }];
        return;
      }
      summary.workStates = [{ seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
    });
    await renderHome();
    await flushQueries();

    const titles = [...container.querySelectorAll(".wb-room-card__title")].map((node) => node.textContent);
    expect(titles.slice(0, 2)).toEqual(["第一个房间", "安静房间"]);
    const firstCard = container.querySelector("article.wb-room-card");
    expect(firstCard?.querySelector(".wb-room-card__status")?.textContent).toBe("等你拍板");
  });
});

describe("Wave 10B home search and loading states", () => {
  it("shows soft skeleton cards instead of a plain loading line", async () => {
    let resolveHome: (payload: HomeSummaryResponse) => void = () => {};
    vi.mocked(getHomeSummary).mockImplementation(
      () => new Promise<HomeSummaryResponse>((resolve) => {
        resolveHome = resolve;
      }),
    );

    await renderHome();

    expect(container.querySelector(".wb-rooms-skeleton")).not.toBeNull();
    expect(container.querySelector(".wb-rooms-skeleton__card")).not.toBeNull();
    expect(container.textContent).not.toContain("正在加载房间…");

    await act(async () => resolveHome(homeSummaryPayload([])));
    await flushQueries(2);
    expect(container.querySelector(".wb-rooms-skeleton")).toBeNull();
  });

  it("shows a 44px clear button while searching and clears the query in one click", async () => {
    mockHome([room]);
    await renderHome();
    await flushQueries();

    const input = container.querySelector<HTMLInputElement>('input[aria-label="搜索房间"]');
    if (!input) throw new Error("missing room search input");
    expect(container.querySelector('button[aria-label="清空搜索"]')).toBeNull();

    await act(async () => setInputValue(input, "第一"));
    const clear = container.querySelector<HTMLButtonElement>('button[aria-label="清空搜索"]');
    expect(clear).not.toBeNull();
    expect(clear?.className).toContain("wb-rooms-search__clear");

    await act(async () => clear?.click());
    expect(input.value).toBe("");
    expect(container.querySelector('button[aria-label="清空搜索"]')).toBeNull();
    expect(document.activeElement).toBe(input);
  });

  it("restores the full room list from the restrained empty-filter card", async () => {
    mockHome([room]);
    await renderHome();
    await flushQueries();

    const input = container.querySelector<HTMLInputElement>('input[aria-label="搜索房间"]');
    if (!input) throw new Error("missing room search input");
    await act(async () => setInputValue(input, "不存在的房间"));

    expect(container.textContent).toContain("没有找到匹配的房间");
    const clearFilters = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "清空筛选");
    if (!clearFilters) throw new Error("missing clear filters button");

    await act(async () => clearFilters.click());
    expect(input.value).toBe("");
    expect(container.querySelector(".wb-rooms-grid")).not.toBeNull();
    expect(container.textContent).toContain("第一个房间");
  });
});

describe("home-summary migration", () => {
  it("maps a 404 from the batched endpoint to the legacy fallback signal", async () => {
    const actualApi = await vi.importActual<typeof import("../lib/api")>("../lib/api");
    fetcher.mockImplementation(async () => new Response("not found", { status: 404 }));

    await expect(actualApi.getHomeSummary()).resolves.toBeNull();
  });

  it("parses additive snake_case work state rows into the frontend domain shape", async () => {
    const actualApi = await vi.importActual<typeof import("../lib/api")>("../lib/api");
    const wirePayload = JSON.parse(JSON.stringify(homeSummaryPayload([room])));
    wirePayload.room_summaries[room.id].work_states = [{
      seat_id: "seat-1",
      work_state: "blocked",
      updated_at: "2026-11-28T12:00:00Z",
    }];
    fetcher.mockImplementation(async () => Response.json(wirePayload));

    const parsed = await actualApi.getHomeSummary();

    expect(parsed?.room_summaries[room.id].workStates).toEqual([{
      seatId: "seat-1",
      workState: "blocked",
      updatedAt: "2026-11-28T12:00:00Z",
    }]);
    expect(parsed?.room_summaries[room.id]).not.toHaveProperty("work_states");
  });

  it("deletes a room through the batched home view and refreshes the summary", async () => {
    vi.mocked(getHomeSummary)
      .mockResolvedValueOnce(homeSummaryPayload([room]))
      .mockResolvedValue(homeSummaryPayload([]));
    await renderHome();
    await flushQueries();
    expect(container.textContent).toContain("第一个房间");

    const requestDelete = container.querySelector<HTMLButtonElement>(`button[aria-label="删除房间 ${room.name}"]`);
    if (!requestDelete) throw new Error("missing room delete button");
    await act(async () => requestDelete.click());
    const confirm = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "删除房间");
    if (!confirm) throw new Error("missing delete confirmation button");
    await act(async () => confirm.click());
    await flushQueries(6);

    const deleteCalls = fetcher.mock.calls.filter(([input, init]) => {
      const url = typeof input === "string" ? input : input.toString();
      return url === `/api/v1/rooms/${room.id}` && init?.method === "DELETE";
    });
    expect(deleteCalls).toHaveLength(1);
    expect(vi.mocked(getHomeSummary)).toHaveBeenCalledTimes(2);
    expect([...container.querySelectorAll(".wb-room-card__title")].map((node) => node.textContent)).not.toContain("第一个房间");
  });

  it("uses the legacy per-room reads only when the batched endpoint is absent", async () => {
    vi.mocked(getHomeSummary).mockResolvedValue(null);
    vi.mocked(fetchRooms).mockResolvedValue([room]);
    vi.mocked(listRoomSeats).mockResolvedValue([seat({
      group_status: "added",
      xmtp_address: "address-1",
    })]);
    await renderHome();
    await flushQueries();

    expect(container.textContent).toContain("第一个房间");
    expect(vi.mocked(fetchRooms)).toHaveBeenCalled();
    expect(vi.mocked(listRoomSeats)).toHaveBeenCalledWith("room-1");
    expect(vi.mocked(fetchHubActivity)).toHaveBeenCalledWith("room-1", { limit: 5 });
  });

  it("renders 50 rooms inside AppShell from one home-summary request without fanout", async () => {
    const rooms = Array.from({ length: 50 }, (_, index) => ({
      id: `room-${index}`,
      name: `速度房间 ${index}`,
      description: `fixture ${index}`,
      created_by: "user-1",
      created_at: new Date(Date.UTC(2026, 10, 29, 0, 0, index)).toISOString(),
      transport: "xmtp",
      xmtp_group_id: `group-${index}`,
      settings_version: 0,
    }));
    const payload = homeSummaryPayload(rooms, (summary, input) => {
      if (input.id !== "room-0") return;
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption({ id: "redemption-speed" })];
      summary.seats = [seat({ room_id: input.id, group_status: "added" })];
      summary.seat_count = 1;
      summary.total_seat_count = 1;
      summary.seat_status_counts = { pending: 0, added: 1, removed: 0 };
      summary.activity_summary = {
        room_id: input.id,
        items: [{
          id: "activity-speed",
          source: "activity",
          actor_kind: "agent",
          actor_id: "agent-1",
          kind: "action_finished",
          status: "ok",
          created_at: new Date().toISOString(),
        }],
        count: 1,
      };
    });
    payload.work_state_summary = { working: 7, blocked: 2, needs_review: 3 };
    const actualApi = await vi.importActual<typeof import("../lib/api")>("../lib/api");
    vi.mocked(getHomeSummary).mockImplementation(actualApi.getHomeSummary);
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/home-summary") return Response.json(payload);
      return new Response("unexpected request", { status: 500 });
    });

    await renderHome();
    await flushQueries(6);

    const urls = fetcher.mock.calls.map(([input]) => (
      typeof input === "string" ? input : input.toString()
    ));
    expect(urls).toEqual(["/api/v1/home-summary"]);
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomSeats)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
    expect(vi.mocked(fetchHubActivity)).not.toHaveBeenCalled();

    expect(container.querySelectorAll("article.wb-room-card")).toHaveLength(50);
    expect(container.textContent).toContain("速度房间 0");
    expect(container.textContent).toContain("速度房间 49");
    expect(container.querySelector(".wb-attention")?.textContent).toContain("林小满");
    expect(container.querySelector(".wb-rooms-head p")?.textContent).toMatch(/有 [1-9] 件事等你处理/u);
    expect(container.querySelector("details.wb-onb-collapsible")).not.toBeNull();
  });
});


describe("Wave 35C home keyboard triage", () => {
  function triageFixture(options: { cleared?: boolean; includeApproval?: boolean } = {}) {
    return homeSummaryPayload([room], (summary) => {
      if (options.includeApproval !== false && !options.cleared) {
        summary.pending_redemption_count = 1;
        summary.pending_redemptions = [pendingRedemption()];
      }
      summary.seats = [
        seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" }),
        seat({ seat_id: "seat-review", agent_display_name: "Codex", group_status: "added" }),
      ];
      if (!options.cleared) {
        summary.workStates = [
          { seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" },
          { seatId: "seat-review", workState: "needs_review", updatedAt: "2026-11-28T12:10:00Z" },
        ];
      }
    });
  }

  async function pressKey(key: string, target: EventTarget = document.body, init: KeyboardEventInit = {}) {
    await act(async () => {
      target.dispatchEvent(new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...init,
      }));
    });
  }

  function activeRowId(): string | null {
    return container.querySelector<HTMLElement>(".wb-attention__item--active")?.dataset.attentionItemId ?? null;
  }

  it("moves with j/k, snoozes a non-approval locally, restores it with u, and never activates inside text input", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
      summary.seats = [seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" })];
      summary.workStates = [{ seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
    });
    await renderHome();
    await flushQueries();

    expect(activeRowId()).toBe("approval:redemption-1");
    await pressKey("j");
    expect(activeRowId()).toBe("blocked:seat-blocked");

    const input = container.querySelector<HTMLInputElement>('input[aria-label="搜索房间"]');
    if (!input) throw new Error("missing room search input");
    input.focus();
    await pressKey("k", input);
    expect(activeRowId()).toBe("blocked:seat-blocked");
    (document.activeElement as HTMLElement | null)?.blur();

    await pressKey("s");
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).toBeNull();
    expect(container.textContent).toContain("已暂缓 1 项");
    expect(sessionStorage.getItem("mapr-home-attention-snoozes-v1")).toContain("blocked:seat-blocked");
    expect(sessionStorage.getItem("mapr-home-attention-snoozes-v1")).not.toContain("第一个房间");

    await pressKey("u");
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).not.toBeNull();
  });

  it("opens the highlighted room action with Enter", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
    });
    await renderHome();
    await flushQueries();

    expect(document.body.dataset.testLocation).toBe("/home");
    await pressKey("Enter");
    expect(document.body.dataset.testLocation).toBe("/rooms/room-1?panel=members&focus=approval&redemption=redemption-1");
  });

  it("ignores triage keys while composing text or while a dialog is open", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
      summary.seats = [seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" })];
      summary.workStates = [{ seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
    });
    await renderHome();
    await flushQueries();
    expect(activeRowId()).toBe("approval:redemption-1");

    await pressKey("j", document.body, { isComposing: true });
    expect(activeRowId()).toBe("approval:redemption-1");

    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    document.body.append(dialog);
    await pressKey("j");
    expect(activeRowId()).toBe("approval:redemption-1");
    dialog.remove();

    await pressKey("j");
    expect(activeRowId()).toBe("blocked:seat-blocked");
  });

  it("restores multiple snoozed rows in reverse order with repeated u presses", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
      summary.seats = [
        seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" }),
        seat({ seat_id: "seat-review", agent_display_name: "Codex", group_status: "added" }),
      ];
      summary.workStates = [
        { seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" },
        { seatId: "seat-review", workState: "needs_review", updatedAt: "2026-11-28T12:10:00Z" },
      ];
    });
    await renderHome();
    await flushQueries();

    await pressKey("j");
    expect(activeRowId()).toBe("blocked:seat-blocked");
    await pressKey("s");
    await pressKey("j");
    expect(activeRowId()).toBe("review:room-1");
    await pressKey("s");
    expect(container.querySelector(".wb-attention")).not.toBeNull();
    expect(container.querySelectorAll(".wb-attention__item")).toHaveLength(1);

    await pressKey("u");
    expect(container.querySelector('[data-attention-item-id="review:room-1"]')).not.toBeNull();
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).toBeNull();
    await pressKey("u");
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).not.toBeNull();
  });

  it("keeps an approval unsubmitted when u is pressed inside the five-second buffer", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
    });
    await renderHome();
    await flushQueries();

    await pressKey("a");
    expect(container.textContent).toContain("已选好「同意」· 5 秒内可撤销");
    await pressKey("u");

    expect(container.textContent).not.toContain("正在提交「同意」");
    await act(async () => container.querySelector<HTMLButtonElement>(".wb-attention__expand")?.click());
    expect(container.textContent).toContain("进房看");
    expect(fetcher.mock.calls.some(([input]) => String(input).includes("/redemptions/redemption-1/approve"))).toBe(false);
  });

  it("submits approval after the buffer, refreshes home-summary, and clears the row without legacy fanout", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary)
      .mockResolvedValueOnce(triageFixture())
      .mockResolvedValue(triageFixture({ cleared: true }));
    fetcher.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/redemptions/redemption-1/approve")) {
        return Response.json({ redemption: { id: "redemption-1", status: "consumed" } });
      }
      return Response.json({});
    });
    await renderHome();
    await flushQueries();
    vi.useFakeTimers();
    try {
      await pressKey("a");
      await act(async () => {
        vi.advanceTimersByTime(5000);
        await Promise.resolve();
      });
    } finally {
      vi.useRealTimers();
    }
    await flushQueries(8);

    const approvalPosts = fetcher.mock.calls.filter(([input, init]) =>
      String(input).endsWith("/redemptions/redemption-1/approve") && init?.method === "POST",
    );
    expect(approvalPosts).toHaveLength(1);
    expect(vi.mocked(getHomeSummary).mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(container.querySelector('[data-attention-item-id="approval:redemption-1"]')).toBeNull();
    expect(vi.mocked(fetchRooms)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomSeats)).not.toHaveBeenCalled();
    expect(vi.mocked(listRoomRedemptions)).not.toHaveBeenCalled();
  });

  it("rolls back the optimistic row and shows a plain in-place error when the decision fails", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    const payload = triageFixture({ includeApproval: true });
    vi.mocked(getHomeSummary).mockResolvedValue(payload);
    fetcher.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/redemptions/redemption-1/approve")) {
        return Response.json({ detail: "加入申请已处理，请刷新后查看" }, { status: 409 });
      }
      return Response.json({});
    });
    await renderHome();
    await flushQueries();
    vi.useFakeTimers();
    try {
      await pressKey("a");
      await act(async () => {
        vi.advanceTimersByTime(5000);
        await Promise.resolve();
      });
    } finally {
      vi.useRealTimers();
    }
    await flushQueries(8);

    const row = container.querySelector('[data-attention-item-id="approval:redemption-1"]');
    expect(row).not.toBeNull();
    expect(row?.textContent).toContain("加入申请已处理，请刷新后查看");
    await act(async () => row?.querySelector<HTMLButtonElement>(".wb-attention__expand")?.click());
    expect(row?.textContent).toContain("同意");
    expect(row?.textContent).toContain("拒绝");
  });
});

describe("Wave 44B home snooze undo and recovery", () => {
  function blockedFixture() {
    return homeSummaryPayload([room], (summary) => {
      summary.seats = [seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" })];
      summary.workStates = [{ seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
    });
  }

  async function clickButton(button: HTMLElement | null | undefined) {
    if (!button) throw new Error("missing expected button");
    await act(async () => button.click());
  }

  function snoozeButton(): HTMLButtonElement | null {
    return container.querySelector<HTMLButtonElement>('button[aria-label="「第一个房间」里的 Muse 需要你拍板，稍后提醒"]');
  }

  it("shows a bottom undo bar after snoozing and restores the reminder from it", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room], (summary) => {
      summary.seats = [seat({ seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" })];
      summary.workStates = [{ seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
    });
    await renderHome();
    await flushQueries();

    await clickButton(container.querySelector<HTMLButtonElement>(".wb-attention__expand[aria-expanded=false]"));
    await clickButton(snoozeButton());

    const undoBar = container.querySelector(".wb-home-snooze-undo");
    expect(undoBar?.textContent).toContain("已暂缓这项提醒");
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).toBeNull();
    expect(container.textContent).toContain("已暂缓 1 项");

    const undo = [...container.querySelectorAll<HTMLButtonElement>(".wb-home-snooze-undo button")]
      .find((button) => button.textContent?.trim() === "撤销");
    await clickButton(undo);

    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).not.toBeNull();
    expect(container.querySelector(".wb-home-snooze-undo")).toBeNull();
  });

  it("hides the undo bar after five seconds, then restores every snoozed reminder from the capsule", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary).mockResolvedValue(blockedFixture());
    await renderHome();
    await flushQueries();

    vi.useFakeTimers();
    try {
      await clickButton(container.querySelector<HTMLButtonElement>(".wb-attention__expand[aria-expanded=false]"));
    await clickButton(snoozeButton());
      expect(container.querySelector(".wb-home-snooze-undo")).not.toBeNull();
      await act(async () => {
        vi.advanceTimersByTime(5000);
        await Promise.resolve();
      });
    } finally {
      vi.useRealTimers();
    }

    expect(container.querySelector(".wb-home-snooze-undo")).toBeNull();
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).toBeNull();

    const capsule = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.includes("已暂缓 1 项"));
    await clickButton(capsule);
    const restoreAll = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "恢复全部");
    await clickButton(restoreAll);

    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked"]')).not.toBeNull();
    expect(container.textContent).not.toContain("已暂缓 1 项");
  });
});

describe("Wave 44B home keyboard room navigation", () => {
  const secondRoom: Room = {
    ...room,
    id: "room-2",
    name: "第二个房间",
    created_at: "2026-11-27T00:00:00Z",
  };

  async function pressKey(key: string, target: EventTarget = document.body, init: KeyboardEventInit = {}) {
    await act(async () => {
      target.dispatchEvent(new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...init,
      }));
    });
  }

  function keyboardActiveRoomId(): string | null {
    return container.querySelector<HTMLElement>(".wb-room-card-shell--keyboard-active")?.dataset.roomCardShell ?? null;
  }

  beforeEach(() => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room, secondRoom]);
  });

  it("focuses search with slash and Escape clears then leaves the search field", async () => {
    await renderHome();
    await flushQueries();

    await pressKey("/");
    const input = container.querySelector<HTMLInputElement>('input[aria-label="搜索房间"]');
    expect(document.activeElement).toBe(input);
    if (!input) throw new Error("missing room search input");

    await act(async () => setInputValue(input, "第一"));
    expect(input.value).toBe("第一");
    await pressKey("Escape", input);
    expect(input.value).toBe("");
    expect(document.activeElement).not.toBe(input);
  });

  it("moves the room highlight with j/k and arrows, then Enter opens that room", async () => {
    await renderHome();
    await flushQueries();

    expect(keyboardActiveRoomId()).toBeNull();
    expect(document.body.dataset.testLocation).toBe("/home");
    await pressKey("j");
    expect(keyboardActiveRoomId()).toBe("room-1");
    expect(document.activeElement).toBe(container.querySelector('[data-room-card-shell="room-1"] .wb-room-card__row'));
    expect(document.body.dataset.testLocation).toBe("/home");
    await pressKey("j");
    expect(keyboardActiveRoomId()).toBe("room-2");
    await pressKey("k");
    expect(keyboardActiveRoomId()).toBe("room-1");
    await pressKey("ArrowDown");
    expect(keyboardActiveRoomId()).toBe("room-2");
    await pressKey("Enter");
    expect(document.body.dataset.testLocation).toBe("/rooms/room-2");
  });

  it("does not fire home shortcuts while typing in the search field", async () => {
    await renderHome();
    await flushQueries();
    const input = container.querySelector<HTMLInputElement>('input[aria-label="搜索房间"]');
    if (!input) throw new Error("missing room search input");
    input.focus();

    await act(async () => setInputValue(input, "jk"));
    await pressKey("j", input);
    await pressKey("k", input);
    await pressKey("Enter", input);
    await pressKey("n", input);
    await pressKey("/", input);

    expect(keyboardActiveRoomId()).toBeNull();
    expect(input.value).toBe("jk");
    expect(document.activeElement).toBe(input);
    expect(container.querySelector(".wb-create-drawer [open], .wb-create-drawer[open]")).toBeNull();
    expect(document.body.dataset.testLocation).toBe("/home");
  });

  it("moves relative to the focused room even when a request is waiting, then opens it", async () => {
    mockHome([room, secondRoom], (summary, input) => {
      if (input.id !== room.id) return;
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption()];
    });
    await renderHome();
    await flushQueries();

    const firstLink = container.querySelector<HTMLAnchorElement>('[data-room-card-shell="room-1"] .wb-room-card__row');
    const secondLink = container.querySelector<HTMLAnchorElement>('[data-room-card-shell="room-2"] .wb-room-card__row');
    if (!firstLink || !secondLink) throw new Error("missing room links");
    firstLink.focus();
    await pressKey("j", firstLink, { isComposing: true });
    expect(document.activeElement).toBe(firstLink);
    await pressKey("j", firstLink);
    expect(document.activeElement).toBe(secondLink);
    await pressKey("k", secondLink);
    expect(document.activeElement).toBe(firstLink);
    await pressKey("j", firstLink);
    expect(document.activeElement).toBe(secondLink);
    await act(async () => secondLink.click());
    expect(document.body.dataset.testLocation).toBe("/rooms/room-2");
  });
});

describe("Wave 44B assistant and status room search", () => {
  const secondRoom: Room = {
    ...room,
    id: "room-2",
    name: "设计讨论",
    created_at: "2026-11-29T00:00:00Z",
  };

  async function searchFor(value: string) {
    const input = container.querySelector<HTMLInputElement>('input[aria-label="搜索房间"]');
    if (!input) throw new Error("missing room search input");
    await act(async () => setInputValue(input, value));
  }

  function visibleRoomNames(): string[] {
    return [...container.querySelectorAll(".wb-room-card__title")].map((node) => node.textContent ?? "");
  }

  it("matches assistant names and plain status words from the loaded home summary", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room, secondRoom], (summary, input) => {
      if (input.id === room.id) {
        summary.seats = [seat({ seat_id: "seat-codex", agent_display_name: "Codex", group_status: "added" })];
        summary.workStates = [{ seatId: "seat-codex", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
      } else {
        summary.seats = [seat({ seat_id: "seat-claude", agent_display_name: "Claude", kind: "claude-code", group_status: "added" })];
        summary.workStates = [{ seatId: "seat-claude", workState: "needs_review", updatedAt: "2026-11-28T12:10:00Z" }];
      }
    });
    await renderHome();
    await flushQueries();
    expect(visibleRoomNames()).toEqual(["第一个房间", "设计讨论"]);

    await searchFor("codex");
    expect(visibleRoomNames()).toEqual(["第一个房间"]);
    await searchFor("claude");
    expect(visibleRoomNames()).toEqual(["设计讨论"]);
    await searchFor("卡住");
    expect(visibleRoomNames()).toEqual(["第一个房间"]);
    await searchFor("验收");
    expect(visibleRoomNames()).toEqual(["设计讨论"]);
    await searchFor("待处理");
    expect(visibleRoomNames()).toEqual(["第一个房间", "设计讨论"]);
  });

  it("matches approval status words without another network request", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    mockHome([room, secondRoom], (summary, input) => {
      if (input.id === room.id) {
        summary.pending_redemption_count = 1;
        summary.pending_redemptions = [pendingRedemption()];
        summary.seats = [seat({ seat_id: "seat-codex", agent_display_name: "Codex", group_status: "added" })];
        summary.workStates = [{ seatId: "seat-codex", workState: "blocked", updatedAt: "2026-11-28T12:00:00Z" }];
      }
    });
    await renderHome();
    await flushQueries();
    const homeCallsBefore = vi.mocked(getHomeSummary).mock.calls.length;

    await searchFor("审批");
    expect(visibleRoomNames()).toEqual(["第一个房间"]);
    await searchFor("卡住");
    expect(visibleRoomNames()).toEqual(["第一个房间"]);
    await searchFor("待处理");
    expect(visibleRoomNames()).toEqual(["第一个房间"]);
    expect(vi.mocked(getHomeSummary).mock.calls.length).toBe(homeCallsBefore);
  });
});

describe("Wave 63C home batch triage", () => {
  const batchSecondRoom: Room = {
    ...room,
    id: "room-batch-2",
    name: "批量第二房间",
    created_at: "2026-11-29T00:00:00Z",
  };

  function mixedBatchFixture(options: { includeApprovals?: boolean } = {}) {
    const includeApprovals = options.includeApprovals !== false;
    return homeSummaryPayload([room, batchSecondRoom], (summary, input) => {
      const first = input.id === room.id;
      const approvalIds = first ? [1, 2, 3, 4, 5, 6] : [7, 8, 9, 10];
      const blockedIds = first ? [1, 2, 3, 4, 5] : [6, 7, 8];
      const reviewSeatId = first ? "seat-review-1" : "seat-review-2";
      if (includeApprovals) {
        summary.pending_redemptions = approvalIds.map((index) => pendingRedemption({
          id: `redemption-batch-${index}`,
          redeemer_display_name: `同事 ${index}`,
          created_at: `2026-11-28T12:${String(index).padStart(2, "0")}:00Z`,
        }));
        summary.pending_redemption_count = approvalIds.length;
      }
      const blockedSeats = blockedIds.map((index) => seat({
        seat_id: `seat-blocked-${index}`,
        room_id: input.id,
        agent_display_name: `助手 ${index}`,
        group_status: "added",
      }));
      const reviewSeat = seat({
        seat_id: reviewSeatId,
        room_id: input.id,
        agent_display_name: first ? "验收助手一" : "验收助手二",
        group_status: "added",
      });
      summary.seats = [...blockedSeats, reviewSeat];
      summary.seat_count = summary.seats.length;
      summary.total_seat_count = summary.seats.length;
      summary.seat_status_counts = { pending: 0, added: summary.seats.length, removed: 0 };
      summary.workStates = [
        ...blockedIds.map((index) => ({
          seatId: `seat-blocked-${index}`,
          workState: "blocked" as const,
          updatedAt: `2026-11-28T13:${String(index).padStart(2, "0")}:00Z`,
        })),
        {
          seatId: reviewSeatId,
          workState: "needs_review" as const,
          updatedAt: first ? "2026-11-28T14:00:00Z" : "2026-11-28T14:10:00Z",
        },
      ];
    });
  }

  async function pressKey(key: string, target: EventTarget = document.body, init: KeyboardEventInit = {}) {
    await act(async () => {
      target.dispatchEvent(new KeyboardEvent("keydown", {
        key,
        bubbles: true,
        cancelable: true,
        ...init,
      }));
    });
  }

  async function clickElement(element: HTMLElement | null | undefined, message = "missing expected control") {
    if (!element) throw new Error(message);
    await act(async () => element.click());
  }

  function buttonByText(text: string): HTMLButtonElement | undefined {
    return [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === text);
  }

  function checkboxFor(itemId: string): HTMLInputElement | null {
    return container.querySelector<HTMLInputElement>(`[data-attention-item-id="${itemId}"] input[type="checkbox"]`);
  }

  async function enterBatchMode() {
    await clickElement(buttonByText("批量处理"), "missing batch mode button");
  }

  it("shows exact batch counts and consequences for two approvals inside a twenty-item mixed queue", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary).mockResolvedValue(mixedBatchFixture());
    await renderHome();
    await flushQueries();

    expect(container.querySelectorAll(".wb-attention__item")).toHaveLength(20);
    expect(container.querySelectorAll(".wb-attention__item--approval")).toHaveLength(10);
    expect(container.querySelectorAll(".wb-attention__item--blocked")).toHaveLength(8);
    expect(container.querySelectorAll(".wb-attention__item--needsReview")).toHaveLength(2);

    await enterBatchMode();
    await clickElement(checkboxFor("approval:redemption-batch-1"), "missing first approval checkbox");
    await clickElement(checkboxFor("approval:redemption-batch-2"), "missing second approval checkbox");

    const dock = container.querySelector(".wb-home-triage-dock");
    expect(dock?.textContent).toContain("已选 2 条");
    expect(dock?.textContent).toContain("2 条可拍板");
    expect(dock?.textContent).toContain("同意后对方才能进房；拒绝后这次申请不会通过。5 秒内可撤销。");
    expect(buttonByText("同意 2 条")).not.toBeNull();
    expect(buttonByText("拒绝 2 条")).not.toBeNull();
    expect(container.querySelector(".wb-attention--selection")).not.toBeNull();
  });

  it("completes select, batch approve and undo in five keyboard actions with IME safety and no focus loss", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary).mockResolvedValue(mixedBatchFixture());
    await renderHome();
    await flushQueries();
    const initialFocus = document.activeElement;

    await pressKey("x", document.body, { isComposing: true });
    expect(container.querySelector(".wb-attention--selection")).toBeNull();

    let keyActions = 0;
    await pressKey("x"); keyActions += 1;
    await pressKey("j"); keyActions += 1;
    await pressKey("x"); keyActions += 1;
    expect(container.textContent).toContain("已选 2 条");
    expect(document.activeElement).toBe(initialFocus);

    await pressKey("a"); keyActions += 1;
    expect(container.textContent).toContain("已选好「同意」· 将处理 2 条 · 5 秒内可撤销");
    expect(container.querySelector('[data-attention-item-id="approval:redemption-batch-1"]')?.textContent)
      .toContain("已加入批量处理 · 将同意");

    await pressKey("u"); keyActions += 1;
    expect(keyActions).toBeLessThanOrEqual(8);
    expect(document.activeElement).toBe(initialFocus);
    expect(fetcher.mock.calls.filter(([input]) => String(input).includes("/approve"))).toHaveLength(0);
    expect(container.querySelector('[data-attention-item-id="approval:redemption-batch-1"]')).not.toBeNull();
    expect(container.querySelector('[data-attention-item-id="approval:redemption-batch-1"]')?.textContent).not.toContain("已加入批量处理");
  });

  it("submits two batch approvals together after five seconds and keeps the home cache consistent", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary)
      .mockResolvedValueOnce(mixedBatchFixture())
      .mockResolvedValue(mixedBatchFixture({ includeApprovals: false }));
    fetcher.mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/redemptions/redemption-batch-") && url.endsWith("/approve")) {
        return Response.json({ redemption: { id: url.split("/").at(-2), status: "consumed" } });
      }
      if (url.endsWith("/permissions")) {
        return Response.json({ members: [{ user_id: "user-1", role: "owner", user_type: "human" }] });
      }
      return Response.json({});
    });
    await renderHome();
    await flushQueries();
    await enterBatchMode();
    await clickElement(checkboxFor("approval:redemption-batch-1"));
    await clickElement(checkboxFor("approval:redemption-batch-2"));

    vi.useFakeTimers();
    try {
      await clickElement(buttonByText("同意 2 条"));
      await act(async () => {
        vi.advanceTimersByTime(5000);
        await Promise.resolve();
      });
    } finally {
      vi.useRealTimers();
    }
    await flushQueries(10);

    const approvalPosts = fetcher.mock.calls.filter(([input, init]) =>
      String(input).includes("/approve") && init?.method === "POST",
    );
    expect(approvalPosts).toHaveLength(2);
    expect(container.querySelector('[data-attention-item-id="approval:redemption-batch-1"]')).toBeNull();
    expect(container.querySelector('[data-attention-item-id="approval:redemption-batch-2"]')).toBeNull();
    const summary = queryClient.getQueryData<HomeSummaryResponse>(["home-summary"]);
    expect(summary?.room_summaries[room.id].pending_redemption_count).toBe(0);
    expect(container.querySelector(".wb-attention__error")).toBeNull();
  });

  it("batch-rejects two requests and can undo the queued decision before any network write", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary).mockResolvedValue(mixedBatchFixture());
    await renderHome();
    await flushQueries();
    await enterBatchMode();
    await clickElement(checkboxFor("approval:redemption-batch-1"));
    await clickElement(checkboxFor("approval:redemption-batch-2"));
    await clickElement(buttonByText("拒绝 2 条"));

    expect(container.textContent).toContain("已选好「拒绝」· 将处理 2 条 · 5 秒内可撤销");
    await clickElement(buttonByText("撤销"));
    expect(fetcher.mock.calls.filter(([input]) => String(input).includes("/deny"))).toHaveLength(0);
    expect(container.querySelector('[data-attention-item-id="approval:redemption-batch-1"]')).not.toBeNull();
  });

  it("batch-snoozes two non-approval reminders and restores both through the unified undo bar", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(getHomeSummary).mockResolvedValue(mixedBatchFixture());
    await renderHome();
    await flushQueries();
    await enterBatchMode();
    await clickElement(checkboxFor("blocked:seat-blocked-1"));
    await clickElement(checkboxFor("blocked:seat-blocked-2"));

    expect(container.textContent).toContain("2 条可稍后");
    await clickElement(buttonByText("稍后 2 条"));
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked-1"]')).toBeNull();
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked-2"]')).toBeNull();
    expect(container.textContent).toContain("已暂缓 2 条提醒 · 5 秒内可撤销");
    expect(container.textContent).toContain("已暂缓 2 项");

    await clickElement(buttonByText("撤销"));
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked-1"]')).not.toBeNull();
    expect(container.querySelector('[data-attention-item-id="blocked:seat-blocked-2"]')).not.toBeNull();
    expect(sessionStorage.getItem("mapr-home-attention-snoozes-v1")).not.toContain("blocked:seat-blocked-1");
  });
});

describe("Wave 63C bounded legacy home", () => {
  it("shows the degraded mode notice and caps per-room fanout at eight rooms", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    const legacyRooms = Array.from({ length: 12 }, (_, index) => ({
      ...room,
      id: `legacy-room-${index}`,
      name: `旧版房间 ${index}`,
      created_at: new Date(Date.UTC(2026, 10, 28, 0, 0, index)).toISOString(),
    }));
    vi.mocked(getHomeSummary).mockResolvedValue(null);
    vi.mocked(fetchRooms).mockResolvedValue(legacyRooms);

    await renderHome();
    await flushQueries(8);

    expect(container.querySelector(".wb-home-legacy-notice")?.textContent).toBe("这里只显示部分房间动态。打开房间即可查看详情。");
    expect(vi.mocked(listRoomSeats)).toHaveBeenCalledTimes(8);
    expect(vi.mocked(fetchHubActivity)).toHaveBeenCalledTimes(8);
    const permissionRoomIds = new Set(fetcher.mock.calls.map(([input]) => String(input))
      .filter((url) => url.endsWith("/permissions"))
      .map((url) => url.split("/")[4]));
    expect(permissionRoomIds.size).toBeLessThanOrEqual(8);
    expect(container.querySelectorAll("article.wb-room-card")).toHaveLength(12);
  });
});

async function wave29bCssSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${path}`);
  return source;
}

function wave29bLuminance(hex: string): number {
  const channels = [0, 2, 4].map((offset) => parseInt(hex.slice(offset + 1, offset + 3), 16) / 255);
  const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function wave29bContrast(foreground: string, background: string): number {
  const high = Math.max(wave29bLuminance(foreground), wave29bLuminance(background));
  const low = Math.min(wave29bLuminance(foreground), wave29bLuminance(background));
  return (high + 0.05) / (low + 0.05);
}

describe("Wave 29B home touch and contrast contracts", () => {
  it("keeps shared controls at 40px by default and 44px through the tablet touch boundary", async () => {
    const primitives = await wave29bCssSource("../styles/primitives.css");
    const legacy = await wave29bCssSource("../components/layout/AppShell.css");
    expect(primitives).toContain(".ui-button--sm { min-height: 40px;");
    expect(legacy).toContain(".input { min-height: 40px;");
    expect(primitives).toContain("@media (max-width: 1023px)");
    expect(primitives).toContain(".ui-button, .ui-button--sm, .ui-button--lg { min-height: 44px; }");
    expect(legacy).toContain(".input { min-height: 44px;");
  });

  it("keeps inactive onboarding numbers at least 5:1 and pins the mobile create footer", async () => {
    const rooms = await wave29bCssSource("../components/rooms/Rooms.css");
    expect(rooms).toContain("color: color-mix(in srgb, var(--text-2) 80%, var(--text-1));");
    expect(rooms).toContain("[data-theme=\"dark\"] .wb-onb-progress__step");
    expect(wave29bContrast("#5d5d5d", "#eaeae9")).toBeGreaterThanOrEqual(5);
    expect(wave29bContrast("#a9a9a1", "#2a2a27")).toBeGreaterThanOrEqual(5);
    expect(rooms).toContain("height: calc(100dvh - max(24px, var(--safe-top)) - var(--kb));");
    expect(rooms).toContain("position: sticky;");
    expect(rooms).toContain(".wb-onb-invite__input,");
  });
});

describe("Wave 191C outcome-oriented home triage and filters", () => {
  it("renders the four Direction C filter tabs with live counts", async () => {
    const rDecide: Room = { ...room, id: "r-decide", name: "拍板房间" };
    const rWorking: Room = { ...room, id: "r-working", name: "干活房间" };
    const rReview: Room = { ...room, id: "r-review", name: "验收房间" };
    const rIdle: Room = { ...room, id: "r-idle", name: "安静房间" };
    mockHome([rDecide, rWorking, rReview, rIdle], (summary, input) => {
      if (input.id === rDecide.id) {
        summary.pending_redemption_count = 1;
        summary.pending_redemptions = [pendingRedemption({ id: "red-1" })];
      }
      if (input.id === rWorking.id) {
        summary.seats = [seat({ seat_id: "seat-w", room_id: rWorking.id, group_status: "added" })];
        summary.work_state_summary = { working: 1, blocked: 0, needs_review: 0 };
        summary.workStates = [{
          seatId: "seat-w",
          workState: "working",
          updatedAt: "2026-12-19T10:00:00Z",
        }];
      }
      if (input.id === rReview.id) {
        summary.seats = [seat({ seat_id: "seat-r", room_id: rReview.id, group_status: "added" })];
        summary.work_state_summary = { working: 0, blocked: 0, needs_review: 1 };
        summary.workStates = [{
          seatId: "seat-r",
          workState: "needs_review",
          updatedAt: "2026-12-19T10:05:00Z",
        }];
      }
    });
    await renderHome();

    const tabs = [...container.querySelectorAll(".wb-rooms-toolbar .lg-tab")].map((el) => el.textContent?.trim());
    expect(tabs).toEqual(["全部", "等你处理 2", "助手干活中 1", "刚完成 1"]);
  });

  it("groups mixed rooms into 需要你处理, 正在干活, and 全部房间 buckets", async () => {
    const rDecide: Room = { ...room, id: "r-decide", name: "需要拍板" };
    const rWorking: Room = { ...room, id: "r-working", name: "助手施工" };
    const rIdle: Room = { ...room, id: "r-idle", name: "日常讨论" };
    mockHome([rDecide, rWorking, rIdle], (summary, input) => {
      if (input.id === rDecide.id) {
        summary.pending_redemption_count = 1;
        summary.pending_redemptions = [pendingRedemption({ id: "red-2" })];
      }
      if (input.id === rWorking.id) {
        summary.seats = [seat({ seat_id: "seat-w2", room_id: rWorking.id, group_status: "added" })];
        summary.workStates = [{
          seatId: "seat-w2",
          workState: "working",
          updatedAt: "2026-12-19T10:00:00Z",
        }];
      }
    });
    await renderHome();

    const groups = [...container.querySelectorAll(".wb-rooms-group__head h3")].map((el) => el.textContent?.trim());
    expect(groups).toEqual(["需要你处理", "正在干活", "全部房间"]);
  });

  it("filters rooms down to 助手干活中 and shows a single flat grid", async () => {
    const rWorking: Room = { ...room, id: "r-working", name: "正在研发" };
    const rIdle: Room = { ...room, id: "r-idle", name: "备用房间" };
    mockHome([rWorking, rIdle], (summary, input) => {
      if (input.id === rWorking.id) {
        summary.seats = [seat({ seat_id: "seat-w3", room_id: rWorking.id, group_status: "added" })];
        summary.workStates = [{
          seatId: "seat-w3",
          workState: "working",
          updatedAt: "2026-12-19T10:00:00Z",
        }];
      }
    });
    await renderHome();

    const workingTab = [...container.querySelectorAll<HTMLButtonElement>(".wb-rooms-toolbar .lg-tab")]
      .find((el) => el.textContent?.includes("助手干活中"));
    expect(workingTab).toBeDefined();
    await act(async () => workingTab?.click());

    expect(container.querySelectorAll(".wb-rooms-group").length).toBe(0);
    const titles = [...container.querySelectorAll(".wb-room-card__title")].map((el) => el.textContent?.trim());
    expect(titles).toEqual(["正在研发"]);
  });

  it("filters rooms down to 刚完成 when selected", async () => {
    const rReview: Room = { ...room, id: "r-review", name: "待验收房间" };
    const rIdle: Room = { ...room, id: "r-idle", name: "安静房间" };
    mockHome([rReview, rIdle], (summary, input) => {
      if (input.id === rReview.id) {
        summary.seats = [seat({ seat_id: "seat-r2", room_id: rReview.id, group_status: "added" })];
        summary.workStates = [{
          seatId: "seat-r2",
          workState: "needs_review",
          updatedAt: "2026-12-19T10:05:00Z",
        }];
      }
    });
    await renderHome();

    const reviewTab = [...container.querySelectorAll<HTMLButtonElement>(".wb-rooms-toolbar .lg-tab")]
      .find((el) => el.textContent?.includes("刚完成"));
    await act(async () => reviewTab?.click());

    const titles = [...container.querySelectorAll(".wb-room-card__title")].map((el) => el.textContent?.trim());
    expect(titles).toEqual(["待验收房间"]);
  });

  it("shows a plain-language empty state with clear-filter recovery when no room matches a status filter", async () => {
    mockHome([{ ...room, id: "r-idle", name: "闲置房间" }]);
    await renderHome();

    const pendingTab = [...container.querySelectorAll<HTMLButtonElement>(".wb-rooms-toolbar .lg-tab")]
      .find((el) => el.textContent?.includes("等你处理"));
    await act(async () => pendingTab?.click());

    expect(container.querySelector(".pd-empty__title")?.textContent).toBe("暂时没有等你处理的房间");
    const clearBtn = [...container.querySelectorAll<HTMLButtonElement>(".pd-empty__action button")]
      .find((el) => el.textContent?.includes("清空筛选"));
    expect(clearBtn).toBeDefined();
    await act(async () => clearBtn?.click());
    expect(container.querySelectorAll(".wb-room-card").length).toBe(1);
  });

  it("deduplicates repeated approval redemptions so zero duplicate approval cards render", async () => {
    const rDup: Room = { ...room, id: "r-dup", name: "审批去重" };
    mockHome([rDup], (summary) => {
      summary.pending_redemption_count = 2;
      summary.pending_redemptions = [
        pendingRedemption({ id: "same-red" }),
        pendingRedemption({ id: "same-red" }),
      ];
    });
    await renderHome();

    const approvalItems = container.querySelectorAll(".wb-attention__item--approval");
    expect(approvalItems.length).toBe(1);
    expect(container.querySelector(".wb-rooms-head p")?.textContent).toBe("有 1 件事等你处理。");
  });

  it("renders semantic kind chip tone inside attention rows", async () => {
    const rDecide: Room = { ...room, id: "r-decide", name: "审批房间" };
    mockHome([rDecide], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption({ id: "red-chip" })];
    });
    await renderHome();

    const chip = container.querySelector(".wb-attention__kind-chip");
    expect(chip?.getAttribute("data-tone")).toBe("attention");
    expect(chip?.textContent).toBe("等你拍板");
  });

  it("shows a calm working summary headline when no items wait on the user but an assistant is active", async () => {
    const rWorking: Room = { ...room, id: "r-working", name: "运行中房间" };
    mockHome([rWorking], (summary) => {
      summary.seats = [seat({ seat_id: "seat-run", room_id: rWorking.id, group_status: "added" })];
      summary.workStates = [{
        seatId: "seat-run",
        workState: "working",
        updatedAt: "2026-12-19T10:00:00Z",
      }];
    });
    await renderHome();

    expect(container.querySelector(".wb-rooms-head p")?.textContent).toBe("1 个房间里有助手正在干活，目前不用你操心。");
  });

  it("keeps HomePage CSS free of hardcoded hex colors and uses Direction C tokens", async () => {
    const nodeFs = await import(["node", "fs"].join(":"));
    const css: string = nodeFs.readFileSync("src/pages/HomePage.css", "utf8");
    expect(css).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(css).toContain("var(--attn-border)");
    expect(css).toContain("var(--jade-border)");
    expect(css).toContain("border-top: 1px solid var(--border-1);");
  });

  it("places mobile room actions cleanly below the room row at <= 767px to prevent overlap", async () => {
    const nodeFs = await import(["node", "fs"].join(":"));
    const css: string = nodeFs.readFileSync("src/pages/HomePage.css", "utf8");
    const mobileStart = css.indexOf("@media (max-width: 767px)");
    expect(mobileStart).toBeGreaterThanOrEqual(0);
    const mobileSlice = css.slice(mobileStart);
    expect(mobileSlice).toContain(".wb-room-card__main");
    expect(mobileSlice).toContain("grid-template-columns: minmax(0, 1fr);");
    expect(mobileSlice).toContain(".wb-room-card__actions");
  });

  it("keeps room cards displaying encryption lock labels cleanly without engineering jargon", async () => {
    const rEncrypted: Room = { ...room, id: "r-enc", name: "隐私协作室", xmtp_group_id: "group-1" };
    mockHome([rEncrypted]);
    await renderHome();
    expect(container.querySelector(".wb-room-card__lock")?.getAttribute("aria-label")).toBe("已端到端加密");
    expect(container.textContent).not.toMatch(/\b(?:XMTP|vault|MCP|Webhook|Hub API)\b/i);
  });

  it("renders decide room card with attention status modifier and amber border contract", async () => {
    const rDecide: Room = { ...room, id: "r-dec-mod", name: "待拍板房间" };
    mockHome([rDecide], (summary) => {
      summary.pending_redemption_count = 1;
      summary.pending_redemptions = [pendingRedemption({ id: "red-mod" })];
    });
    await renderHome();
    const card = container.querySelector(".wb-room-card");
    expect(card?.classList.contains("wb-room-card--decide")).toBe(true);
    expect(card?.getAttribute("data-room-status")).toBe("decide");
  });

  it("renders calm working room modifier without leaking attention tone", async () => {
    const rWork: Room = { ...room, id: "r-work-mod", name: "干活房间" };
    mockHome([rWork], (summary) => {
      summary.seats = [seat({ seat_id: "seat-w", room_id: rWork.id, group_status: "added" })];
      summary.workStates = [{
        seatId: "seat-w",
        workState: "working",
        updatedAt: "2026-12-19T10:00:00Z",
      }];
    });
    await renderHome();
    const card = container.querySelector(".wb-room-card");
    expect(card?.classList.contains("wb-room-card--working")).toBe(true);
    expect(card?.classList.contains("wb-room-card--decide")).toBe(false);
  });

  it("exposes keyboard focus ring rule on the home create-room button and room rows", async () => {
    const nodeFs = await import(["node", "fs"].join(":"));
    const css: string = nodeFs.readFileSync("src/pages/HomePage.css", "utf8");
    expect(css).toContain(".wb-home-ask:focus-visible");
    expect(css).toContain(".wb-room-card__row:focus-visible");
  });
});
