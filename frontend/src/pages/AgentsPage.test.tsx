// @vitest-environment jsdom
/// <reference types="vite/client" />
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import fc from "fast-check";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  HELPER_ORIGIN,
  approveRedemption,
  createJoinTicket,
  createPairingCode,
  createRoomInvite,
  denyRedemption,
  joinViaTicket,
  listAgentIntegrations,
  listDetectedAssistants,
  listLocalAgents,
  listLocalSeats,
  listMyHelpers,
  listRoomRedemptions,
  listRoomSeats,
  pauseRoomSeat,
  probeHelper,
  resumeRoomSeat,
  type HelperProbe,
} from "../lib/localHelper";
import { createRoom, fetchRooms, getHomeSummary, type HomeSummaryResponse } from "../lib/api";
import { listRemoteMcpTokens } from "../lib/remoteMcp";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import indexHtml from "../../index.html?raw";
import { AgentsPage, fleetRowMatchesStatusFilter, visibleFleetRows, type FleetRow } from "./AgentsPage";

vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
  approveRedemption: vi.fn(),
  createJoinTicket: vi.fn(),
  createPairingCode: vi.fn(),
  createRoomInvite: vi.fn(),
  denyRedemption: vi.fn(),
  joinViaTicket: vi.fn(),
  listAgentIntegrations: vi.fn(),
  listDetectedAssistants: vi.fn(),
  listLocalAgents: vi.fn(),
  listLocalSeats: vi.fn(),
  listMyHelpers: vi.fn(),
  listRoomRedemptions: vi.fn(),
  listRoomSeats: vi.fn(),
  pauseRoomSeat: vi.fn(),
  probeHelper: vi.fn(),
  resumeRoomSeat: vi.fn(),
}));
vi.mock("../lib/remoteMcp", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/remoteMcp")>(),
  createRemoteMcpToken: vi.fn(),
  listRemoteMcpTokens: vi.fn(),
  revokeRemoteMcpToken: vi.fn(),
}));
vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  createRoom: vi.fn(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));
vi.mock("../components/HelperIntroDemo", () => ({ HelperIntroDemo: () => null }));

const runningProbe: HelperProbe = {
  state: "running",
  hello: {
    app: "mapr-helper",
    version: "0.1.0",
    paired: true,
    hub_origin: window.location.origin,
    owner_display_name: "房主",
  },
};
const desktopUA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15";
const mobileUA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile/15E148 Safari/604.1";
const invite = {
  token: "cloud+invite&token",
  room_id: "room-42",
  created_by: "owner-1",
  proposed_scopes: [],
  used_at: null,
  redeemed_by_address: null,
  created_at: "2026-11-24T00:00:00Z",
  expires_at: "2099-01-01T00:00:00Z",
};
function homeSummaryPayload(rooms: Room[]): HomeSummaryResponse {
  const roomSummaries: HomeSummaryResponse["room_summaries"] = {};
  for (const room of rooms) {
    roomSummaries[room.id] = {
      room_id: room.id,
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
      activity_summary: { room_id: room.id, items: [], count: 0 },
    };
  }
  return {
    rooms: rooms.map((room) => ({
      id: room.id,
      name: room.name,
      description: room.description || null,
      created_by: room.created_by ?? null,
      is_active: true,
      transport: room.transport ?? "xmtp",
      xmtp_group_id: room.xmtp_group_id ?? null,
      settings_version: room.settings_version ?? 0,
      created_at: room.created_at || null,
    })),
    room_summaries: roomSummaries,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}
const scrollIntoView = vi.fn();
const openWindow = vi.fn<typeof window.open>();
Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
  configurable: true,
  value: scrollIntoView,
});

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;
let priorAuth: ReturnType<typeof useAuthStore.getState>;

beforeEach(() => {
  priorAuth = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "owner-1", username: "owner", display_name: "房主", user_type: "human" },
    token: "test-token", displayName: "房主", userType: "human", isAuthenticated: true,
  });
  vi.useFakeTimers();
  vi.clearAllMocks();
  vi.stubEnv("VITE_XMTP_ENV", "local");
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(desktopUA);
  vi.spyOn(window, "open").mockImplementation(openWindow.mockReset().mockReturnValue(null));
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) =>
    window.setTimeout(() => callback(0), 16),
  );
  scrollIntoView.mockClear();
  vi.mocked(probeHelper).mockReset().mockResolvedValue({ state: "blocked" });
  vi.mocked(createPairingCode).mockResolvedValue({
    code: "mpc_test.code",
    expires_at: new Date(Date.now() + 600_000).toISOString(),
  });
  vi.mocked(listLocalAgents).mockResolvedValue([]);
  vi.mocked(listLocalSeats).mockResolvedValue([]);
  vi.mocked(listMyHelpers).mockResolvedValue([]);
  vi.mocked(createRoomInvite).mockResolvedValue(invite);
  vi.mocked(listRoomRedemptions).mockResolvedValue([]);
  vi.mocked(listRoomSeats).mockResolvedValue([]);
  vi.mocked(pauseRoomSeat).mockResolvedValue(undefined);
  vi.mocked(resumeRoomSeat).mockResolvedValue(undefined);
  vi.mocked(fetchRooms).mockResolvedValue([]);
  vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload([]));
  vi.mocked(listDetectedAssistants).mockResolvedValue([]);
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "unsupported", reason: "helper-too-old" });
  vi.mocked(listRemoteMcpTokens).mockResolvedValue([]);
  queryClient = new QueryClient();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  useAuthStore.setState(priorAuth);
  container.remove();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

async function clickButton(scope: ParentNode, label: string) {
  const button = [...scope.querySelectorAll("button")].find((el) => el.textContent?.trim() === label);
  if (!button) throw new Error(`找不到按钮「${label}」`);
  await act(async () => button.click());
}

async function advanceTime(milliseconds: number) {
  await act(async () => vi.advanceTimersByTimeAsync(milliseconds));
}

function helperLink(label: string) {
  const link = [...container.querySelectorAll("a")].find((el) => el.textContent?.includes(label));
  expect(link?.target).toBe("_blank");
  expect(link?.rel).toBe("noopener noreferrer");
  return link?.href;
}

async function renderAgents(path = "/agents?room=room-42", configureSummary?: (payload: HomeSummaryResponse) => void) {
  const rooms = [{ id: "room-42", name: "目标房间", description: "", created_at: "" }];
  const summary = homeSummaryPayload(rooms);
  configureSummary?.(summary);
  vi.mocked(fetchRooms).mockResolvedValue(rooms);
  vi.mocked(getHomeSummary).mockResolvedValue(summary);
  await act(async () => root.render(<QueryClientProvider client={queryClient}>
    <MemoryRouter initialEntries={[path]}><AgentsPage /></MemoryRouter>
  </QueryClientProvider>));
  await advanceTime(2);
}

it("keeps backend requests constant when AgentsPage renders 50 rooms inside AppShell", async () => {
  const rooms: Room[] = Array.from({ length: 50 }, (_, index) => ({
    id: `room-${index}`,
    name: `速度房间 ${index}`,
    description: `fixture ${index}`,
    created_by: "user-1",
    created_at: new Date(Date.UTC(2026, 10, 29, 0, 0, index)).toISOString(),
    transport: "xmtp",
    xmtp_group_id: `group-${index}`,
    settings_version: 0,
  }));
  const payload = homeSummaryPayload(rooms);
  const actualApi = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  const actualLocal = await vi.importActual<typeof import("../lib/localHelper")>("../lib/localHelper");
  vi.mocked(fetchRooms).mockImplementation(actualApi.fetchRooms);
  vi.mocked(getHomeSummary).mockImplementation(actualApi.getHomeSummary);
  vi.mocked(createPairingCode).mockImplementation(actualLocal.createPairingCode);

  const unexpectedPaths: string[] = [];
  const fetcher = vi.fn<typeof fetch>(async (input, init) => {
    const raw = typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const url = new URL(raw, window.location.href);
    if (url.pathname === "/api/v1/home-summary") return Response.json(payload);
    if (url.pathname === "/api/v1/rooms") return Response.json({ rooms });
    if (url.pathname === "/api/v1/helpers/pairing-codes" && init?.method === "POST") {
      return Response.json({
        code: "mpc_test.code",
        expires_at: new Date(Date.now() + 600_000).toISOString(),
      }, { status: 201 });
    }
    if (/^\/api\/v1\/rooms\/[^/]+\/redemptions$/u.test(url.pathname)) {
      return Response.json({ redemptions: [] });
    }
    unexpectedPaths.push(`${url.pathname}${url.search}`);
    return Response.json({ detail: "unexpected request" }, { status: 500 });
  });
  vi.stubGlobal("fetch", fetcher);
  const undoSession = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
    token: "test-token",
    displayName: "房主",
    userType: "human",
    isAuthenticated: true,
  });

  try {
    await act(async () => root.render(<QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/agents"]}><AgentsPage /></MemoryRouter>
    </QueryClientProvider>));
    await advanceTime(4);

    expect(container.querySelector('select[aria-label="目标房间"]')?.querySelectorAll("option")).toHaveLength(51);
    expect(container.textContent).toContain("请选择房间");
    expect(container.querySelectorAll('.app-rail__rooms a[href^="/rooms/"]')).toHaveLength(50);

    const backendCalls = fetcher.mock.calls.map(([input, init]) => {
      const raw = typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
      const url = new URL(raw, window.location.href);
      return { path: `${url.pathname}${url.search}`, method: init?.method ?? "GET" };
    }).filter(({ path }) => path.startsWith("/api/"));
    const paths = backendCalls.map(({ path }) => path);
    const redemptionPaths = paths.filter((path) => path.includes("/redemptions"));

    expect(unexpectedPaths).toEqual([]);
    expect(paths.filter((path) => path === "/api/v1/home-summary")).toHaveLength(1);
    expect(paths.some((path) => path === "/api/v1/helpers/pairing-codes")).toBe(false);
    expect(redemptionPaths).toEqual([]);
    expect(paths.filter((path) => path === "/api/v1/rooms")).toHaveLength(0);
    expect(paths.length).toBeLessThanOrEqual(2);
  } finally {
    useAuthStore.setState(undoSession);
  }
});

function computerSteps() {
  return [...container.querySelectorAll<HTMLLIElement>(".wb-setup-steps > li")];
}

it("shows one four-step path and keeps installation commands in advanced details", async () => {
  await renderAgents();
  expect(computerSteps().map((step) => step.querySelector("h3")?.textContent)).toEqual([
    "电脑在线", "已绑定此账号", "助手已入房", "收到首条真实回复",
  ]);
  expect(computerSteps()[0].querySelector("a[download]")?.textContent).toBe("下载电脑助手");
  expect(computerSteps()[1].querySelector("details")?.open).toBe(false);
  expect(listDetectedAssistants).not.toHaveBeenCalled();
  expect(createPairingCode).not.toHaveBeenCalled();
});

it("exposes the computer rescan action to the command palette and runs it", async () => {
  await renderAgents();
  const control = computerSteps()[0].querySelector<HTMLButtonElement>("[data-command-rescan-assistants]");
  expect(control).not.toBeNull();
  const before = vi.mocked(probeHelper).mock.calls.length;
  await act(async () => control?.click());
  await advanceTime(10);
  expect(vi.mocked(probeHelper).mock.calls.length).toBeGreaterThan(before);
});

it("makes one-click pairing the primary action when the device is already running", async () => {
  if (runningProbe.state !== "running") throw new Error("missing helper fixture");
  vi.mocked(probeHelper).mockResolvedValue({ state: "running", hello: { ...runningProbe.hello, paired: false } });
  await renderAgents();
  await advanceTime(10);
  expect(computerSteps()[0].textContent).toContain("已检测到这台电脑");
  expect(computerSteps()[0].querySelector("a[download]")?.textContent).toBe("下载电脑助手");
  expect(helperLink("完成配对")).toBe(`${HELPER_ORIGIN}/#pair=mpc_test.code`);
  expect(computerSteps()[1].querySelector("details")?.open).toBe(false);
  expect(computerSteps()[1].querySelector("a.ui-button--primary")).toBeTruthy();
});

it("keeps one source for the available assistants and unlocks only on join", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  vi.mocked(listMyHelpers).mockResolvedValue([{
    id: "helper-1", device_name: "电脑", platform: "linux", last_seen_at: null, created_at: "", revoked: false,
  }]);
  vi.mocked(listLocalAgents).mockResolvedValue([
    { key: "codex", kind: "codex", displayName: "Codex", source: "detected", loginState: "likely-ready" },
    { key: "gemini-cli", kind: "gemini-cli", displayName: "Gemini", source: "detected", loginState: "needs-login" },
  ]);
  await renderAgents();
  await advanceTime(10);
  expect(computerSteps()[2].querySelector("select")?.options).toHaveLength(2);
  expect(computerSteps()[1].textContent).toContain("加入房间时将核验");
  expect(listDetectedAssistants).not.toHaveBeenCalled();
  await clickButton(computerSteps()[2], "加入房间");
  expect(computerSteps()[2].querySelector("#xmtp-unlock-password")).toBeTruthy();
  expect(createJoinTicket).not.toHaveBeenCalled();
});

it("treats a local process as joined only after Hub confirms its encrypted group membership", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  vi.mocked(listLocalAgents).mockResolvedValue([
    { key: "codex", kind: "codex", displayName: "Codex", source: "detected", loginState: "likely-ready" },
  ]);
  vi.mocked(listLocalSeats).mockResolvedValue([
    { seatId: "seat-1", agentKey: "codex", roomId: "room-42", roomName: "目标房间",
      xmtpAddress: "0x123", consolePort: 8791, status: "running", lastError: null },
  ]);
  const seat = {
    seat_id: "seat-1", agent_display_name: "Codex", room_id: "room-42", agent_user_id: "codex-1",
    owner_user_id: "owner-1", kind: "codex", xmtp_address: "0x123", group_status: "pending",
  } satisfies Awaited<ReturnType<typeof listRoomSeats>>[number];
  vi.mocked(listRoomSeats).mockResolvedValue([seat]);
  await renderAgents();
  await advanceTime(10);
  expect(computerSteps()[1].textContent).toContain("已通过此账号的房间席位核验");
  expect(computerSteps()[2].textContent).toContain("等待完成加密加入");
  expect(computerSteps()[3].textContent).toContain("等助手进入加密聊天");
  vi.mocked(listRoomSeats).mockResolvedValue([{ ...seat, group_status: "added" }]);
  await advanceTime(5_010);
  expect(computerSteps()[2].textContent).toContain("已加入「目标房间」的加密聊天");
  expect(computerSteps()[3].textContent).toContain("等待这位助手在加密聊天中回复");
});

it("keeps the cloud bridge flow available on mobile and does not probe its loopback", async () => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(mobileUA);
  await renderAgents();
  const paths = container.querySelector(".wb-setup-paths");
  expect(paths?.firstElementChild?.classList.contains("wb-cloud")).toBe(true);
  expect(paths?.lastElementChild?.classList.contains("wb-remote-advanced")).toBe(true);
  expect((paths?.lastElementChild as HTMLDetailsElement | undefined)?.open).toBe(false);
  await clickButton(container, "生成一次性接入指令");
  await advanceTime(10);
  expect(container.textContent).toContain("复制给 Grok Bot");
  expect(container.textContent).toContain("审批与加密加入");
  expect(probeHelper).not.toHaveBeenCalled();
  expect(createPairingCode).not.toHaveBeenCalled();
});

it("puts plain-language fleet status before setup and hides advanced remote setup by default", async () => {
  await renderAgents("/agents?room=room-42", (summary) => {
    const roomSummary = summary.room_summaries["room-42"];
    roomSummary.seats = [
      { seat_id: "seat-idle", room_id: "room-42", agent_user_id: "agent-idle", agent_display_name: "Grok Bot", owner_user_id: "owner-1", kind: "cloud-agent", trust_tier: "cloud-api", xmtp_address: "0x4", group_status: "added", source: "invite", paused_at: null },
      { seat_id: "seat-paused", room_id: "room-42", agent_user_id: "agent-paused", agent_display_name: "Kimi", owner_user_id: "owner-1", kind: "cloud-agent", trust_tier: "cloud-api", xmtp_address: "0x5", group_status: "added", source: "invite", paused_at: "2026-12-08T10:00:00Z" },
      { seat_id: "seat-review", room_id: "room-42", agent_user_id: "agent-review", agent_display_name: "Codex", owner_user_id: "owner-1", kind: "codex", trust_tier: "local-cli", xmtp_address: "0x2", group_status: "added", source: "helper", paused_at: null },
      { seat_id: "seat-blocked", room_id: "room-42", agent_user_id: "agent-blocked", agent_display_name: "Claude Code", owner_user_id: "owner-1", kind: "claude-code", trust_tier: "local-cli", xmtp_address: "0x1", group_status: "added", source: "helper", paused_at: null },
      { seat_id: "seat-working", room_id: "room-42", agent_user_id: "agent-working", agent_display_name: "Gemini", owner_user_id: "owner-1", kind: "gemini-cli", trust_tier: "local-cli", xmtp_address: "0x6", group_status: "added", source: "helper", paused_at: null },
    ];
    roomSummary.seat_count = 5;
    roomSummary.total_seat_count = 5;
    roomSummary.workStates = [
      { seatId: "seat-review", workState: "needs_review", updatedAt: null },
      { seatId: "seat-blocked", workState: "blocked", updatedAt: null },
      { seatId: "seat-working", workState: "working", updatedAt: null },
      { seatId: "seat-paused", workState: "working", updatedAt: null },
    ];
  });
  await advanceTime(10);
  const fleet = container.querySelector(".agent-fleet");
  expect(fleet?.textContent).toContain("助手现在怎么样");
  expect(container.textContent).toContain("一个人带多位助手");
  expect(container.textContent).toContain("和团队一起用");
  expect(fleet?.textContent).toContain("卡住了等你");
  expect(fleet?.textContent).toContain("做完了等你验收");
  expect(fleet?.textContent).toContain("正在干活");
  expect(fleet?.textContent).toContain("空闲");
  expect(fleet?.textContent).toContain("已暂停");
  expect(fleet?.textContent).toContain("做完了，等你验收");
  expect(fleet?.textContent).toContain("已暂停，恢复后才会继续");
  expect([...(fleet?.querySelectorAll(".agent-fleet__count") ?? [])].map((el) => el.textContent))
    .toEqual(["卡住了等你 1", "做完了等你验收 1", "正在干活 1", "空闲 2"]);
  expect(fleet?.textContent).toContain("在你自己的电脑上运行");
  expect(fleet?.textContent).toContain("由云端服务接入房间");
  const groupNames = [...(fleet?.querySelectorAll(".agent-fleet-group__head h3") ?? [])].map((el) => el.textContent);
  expect(groupNames).toEqual(["电脑端助手", "云端助手"]);
  const names = [...(fleet?.querySelectorAll(".agent-fleet-card__identity strong") ?? [])].map((el) => el.textContent);
  expect(names).toEqual(["Claude Code", "Codex", "Gemini", "Kimi", "Grok Bot"]);
  const cards = [...(fleet?.querySelectorAll<HTMLElement>("[data-agent-fleet-link]") ?? [])];
  expect(cards).toHaveLength(5);
  expect(cards[0].querySelector(".agent-fleet-card__secondary .agent-fleet-card__room")?.textContent).toContain("目标房间");
  expect(cards[0].querySelector(".agent-fleet-card__secondary .agent-fleet-card__detail")?.textContent).toBe("先去看它需要你决定什么");
  expect(cards[0].querySelector(".agent-fleet-card__state small")).toBeNull();
  expect(cards[0].getAttribute("href")).toBe("/rooms/room-42?focus=assistant&seat=seat-blocked");
  expect(cards[1].getAttribute("href")).toBe("/rooms/room-42?focus=review");
  expect(cards[2].getAttribute("href")).toBe("/rooms/room-42?focus=assistant&seat=seat-working");
  expect(cards[3].getAttribute("href")).toBe("/rooms/room-42");
  cards[0].focus();
  await act(async () => {
    cards[0].dispatchEvent(new window.KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true }));
  });
  expect(document.activeElement).toBe(cards[1]);
  await act(async () => cards[0].click());
  expect(sessionStorage.getItem("parlor-agent-fleet-return-v1")).toBe("seat-blocked");
  const paths = container.querySelector(".wb-setup-paths");
  expect(paths?.firstElementChild?.classList.contains("wb-cloud")).toBe(true);
  const advanced = paths?.querySelector("details.wb-remote-advanced");
  expect(advanced).toBeTruthy();
  expect((advanced as HTMLDetailsElement).open).toBe(false);
  expect(advanced?.querySelector(".remote-mcp")).toBeTruthy();
  const developer = container.querySelector("details.wb-developer-advanced");
  expect(developer).toBeTruthy();
  expect((developer as HTMLDetailsElement).open).toBe(false);
  expect(developer?.querySelector(".agent-catalog")).toBeTruthy();
});

it("shows a plain health line for active fleet rows from existing timestamps", async () => {
  await renderAgents("/agents?room=room-42", (summary) => {
    const roomSummary = summary.room_summaries["room-42"];
    roomSummary.seats = [
      { seat_id: "seat-working", room_id: "room-42", agent_user_id: "agent-working", agent_display_name: "Gemini", owner_user_id: "owner-1", kind: "gemini-cli", trust_tier: "local-cli", xmtp_address: "0x6", group_status: "added", source: "helper", paused_at: null },
      { seat_id: "seat-blocked", room_id: "room-42", agent_user_id: "agent-blocked", agent_display_name: "Claude Code", owner_user_id: "owner-1", kind: "claude-code", trust_tier: "local-cli", xmtp_address: "0x1", group_status: "added", source: "helper", paused_at: null },
    ];
    roomSummary.seat_count = 2;
    roomSummary.total_seat_count = 2;
    roomSummary.workStates = [
      { seatId: "seat-working", workState: "working", updatedAt: new Date(Date.now() - 30_000).toISOString() },
      { seatId: "seat-blocked", workState: "blocked", updatedAt: new Date(Date.now() - 10 * 60_000).toISOString() },
    ];
  });
  await advanceTime(10);
  const health = [...container.querySelectorAll(".agent-fleet-card__health")].map((el) => el.textContent);
  expect(health).toContain("刚刚汇报过");
  expect(health).toContain("超过 3 分钟未响应");
  // 键盘提示条真实存在且可关闭入口在场。
  expect(container.querySelector(".pd-kbd-hint")).not.toBeNull();
});

const fleetStatuses = [
  ["blocked", "卡住了等你"],
  ["needs_review", "做完了等你验收"],
  ["working", "正在干活"],
  ["paused", "已暂停"],
  ["idle", "空闲"],
] as const;

async function renderSearchableFleet() {
  await renderAgents("/agents?room=room-42", (summary) => {
    const room = summary.room_summaries["room-42"];
    room.seats = fleetStatuses.map(([state], index) => ({
      seat_id: state,
      room_id: "room-42",
      agent_user_id: state,
      agent_display_name: `测试助手 ${index + 1}`,
      owner_user_id: "owner-1",
      kind: "codex",
      trust_tier: "local-cli",
      xmtp_address: `0x${index}`,
      group_status: "added",
      source: "helper",
      paused_at: state === "paused" ? "2026-12-08T10:00:00Z" : null,
    }));
    room.workStates = fleetStatuses.map(([state]) => ({
      seatId: state,
      workState: state === "paused" ? "working" : state,
      updatedAt: null,
    }));
  });
  const search = container.querySelector('input[aria-label="搜索助手"]');
  if (!(search instanceof HTMLInputElement)) throw new Error("助手搜索框没有显示");
  return search;
}

function typeSearch(input: HTMLInputElement, value: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

function pressFleetKey(key: string, options: KeyboardEventInit = {}) {
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...options });
  act(() => { (document.activeElement ?? document.body).dispatchEvent(event); });
  return event.defaultPrevented;
}

it("uses slash for fleet search and keeps plain statuses searchable", async () => {
  const search = await renderSearchableFleet();
  expect(pressFleetKey("/")).toBe(true);
  expect(document.activeElement).toBe(search);
  for (const [state, copy] of fleetStatuses) {
    typeSearch(search, `  ${copy}  `);
    const links = container.querySelectorAll<HTMLAnchorElement>("[data-agent-fleet-link]");
    expect(links).toHaveLength(1);
    expect(links[0].dataset.agentFleetKey).toBe(state);
    expect(links[0].getAttribute("aria-label")).toContain(copy);
  }
});

it("keeps keyboard focus in visible results across filters and clamps both ends", async () => {
  const search = await renderSearchableFleet();
  fc.assert(fc.property(
    fc.constantFrom("", "目标房间", "测试助手 2", "已暂停", "没有结果"),
    fc.array(fc.constantFrom("J", "k"), { minLength: 1, maxLength: 8 }),
    (term, keys) => {
      typeSearch(search, term);
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
      const visible = [...container.querySelectorAll<HTMLAnchorElement>("[data-agent-fleet-link]")];
      let position: number | undefined;
      for (const key of keys) {
        const handled = pressFleetKey(key);
        if (!visible.length) {
          expect(handled).toBe(false);
          expect(document.activeElement).toBe(document.body);
          continue;
        }
        if (position === undefined) position = key === "J" ? 0 : visible.length - 1;
        else if (key === "J" && position < visible.length - 1) position += 1;
        else if (key === "k" && position > 0) position -= 1;
        expect(handled).toBe(true);
        expect(document.activeElement).toBe(visible[position]);
      }
    },
  ), { seed: 172_301, numRuns: 30 });
}, 15_000);

it("leaves typing, IME and dialogs alone even when shortcuts have matching results", async () => {
  const search = await renderSearchableFleet();
  const editable = document.createElement("div");
  editable.setAttribute("contenteditable", "true");
  const editorChild = document.createElement("span");
  editorChild.tabIndex = 0;
  editable.append(editorChild);
  const modal = document.createElement("dialog");
  modal.append(document.createElement("button"));
  container.append(editable, modal);
  try {
    fc.assert(fc.property(
      fc.constantFrom("/", "J", "K", "Enter"),
      fc.constantFrom("search", "editor", "IME", "legacy IME", "dialog"),
      (key, mode) => {
        modal.open = mode === "dialog";
        const card = container.querySelector<HTMLAnchorElement>("[data-agent-fleet-link]");
        const target = mode === "search" ? search : mode === "editor" ? editorChild
          : mode === "dialog" ? modal.querySelector("button") : card;
        target?.focus();
        expect(pressFleetKey(key, { isComposing: mode === "IME", keyCode: mode === "legacy IME" ? 229 : 0 })).toBe(false);
        expect(document.activeElement).toBe(target);
      },
    ), { seed: 172_302, numRuns: 60 });
  } finally {
    modal.remove();
    editable.remove();
  }
});

it("lets users turn off single-key shortcuts without blocking the search field", async () => {
  const search = await renderSearchableFleet();
  try {
    await clickButton(container, "单键快捷键");
    expect(search.hasAttribute("aria-keyshortcuts")).toBe(false);
    expect(pressFleetKey("/")).toBe(false);
    expect(pressFleetKey("J")).toBe(false);
    search.focus();
    typeSearch(search, "空闲");
    expect(container.querySelectorAll("[data-agent-fleet-link]")).toHaveLength(1);
  } finally {
    localStorage.removeItem("parlor:agent-shortcuts-off");
  }
});

function fleetFilterButton(label: string): HTMLButtonElement {
  const button = [...container.querySelectorAll<HTMLButtonElement>(".agent-fleet__filters button")]
    .find((item) => item.textContent?.startsWith(label));
  if (!button) throw new Error(`missing fleet filter ${label}`);
  return button;
}

async function chooseFleetFilter(label: string) {
  await act(async () => fleetFilterButton(label).click());
}

function visibleFleetKeys(): string[] {
  return [...container.querySelectorAll<HTMLElement>("[data-agent-fleet-link]")]
    .map((item) => item.dataset.agentFleetKey ?? "");
}

describe("Wave 180C fleet status filters", () => {
  it("shows counts on every filter and marks the full roster selected by default", async () => {
    await renderSearchableFleet();
    const group = container.querySelector('.agent-fleet__filters[role="group"]');
    expect(group?.getAttribute("aria-label")).toBe("按状态筛选助手");
    expect(fleetFilterButton("全部").textContent).toBe("全部5");
    expect(fleetFilterButton("等你处理").textContent).toBe("等你处理2");
    expect(fleetFilterButton("正在干活").textContent).toBe("正在干活1");
    expect(fleetFilterButton("空闲").textContent).toBe("空闲2");
    expect(fleetFilterButton("全部").getAttribute("aria-pressed")).toBe("true");
    expect(fleetFilterButton("等你处理").getAttribute("aria-pressed")).toBe("false");
  });

  it("filters the roster to blocked and finished assistants that need the user", async () => {
    await renderSearchableFleet();
    await chooseFleetFilter("等你处理");
    expect(visibleFleetKeys()).toEqual(["blocked", "needs_review"]);
    expect(fleetFilterButton("等你处理").getAttribute("aria-pressed")).toBe("true");
    expect(container.textContent).toContain("卡住了等你");
    expect(container.textContent).toContain("做完了等你验收");
  });

  it("filters the roster to assistants that are still working", async () => {
    await renderSearchableFleet();
    await chooseFleetFilter("正在干活");
    expect(visibleFleetKeys()).toEqual(["working"]);
    expect(container.querySelector('[data-agent-fleet-key="working"]')?.textContent).toContain("看进度");
  });

  it("folds paused seats into the idle filter while keeping their paused label", async () => {
    await renderSearchableFleet();
    await chooseFleetFilter("空闲");
    expect(visibleFleetKeys()).toEqual(["paused", "idle"]);
    expect(container.querySelector('[data-agent-fleet-key="paused"]')?.textContent).toContain("已暂停");
    expect(container.querySelector('[data-agent-fleet-key="idle"]')?.textContent).toContain("空闲");
  });

  it("composes the status filter with a trimmed text search", async () => {
    const search = await renderSearchableFleet();
    await chooseFleetFilter("等你处理");
    typeSearch(search, "  测试助手 2  ");
    expect(visibleFleetKeys()).toEqual(["needs_review"]);
    typeSearch(search, "测试助手 1");
    expect(visibleFleetKeys()).toEqual(["blocked"]);
  });

  it("offers a clear control after filters match nobody and restores the full roster", async () => {
    const search = await renderSearchableFleet();
    await chooseFleetFilter("正在干活");
    typeSearch(search, "没有结果");
    expect(container.querySelectorAll("[data-agent-fleet-link]")).toHaveLength(0);
    expect(container.textContent).toContain("没有找到符合条件的助手。");
    await clickButton(container, "清空筛选");
    expect(visibleFleetKeys()).toEqual(["blocked", "needs_review", "working", "paused", "idle"]);
    expect((container.querySelector('input[aria-label="搜索助手"]') as HTMLInputElement).value).toBe("");
    expect(fleetFilterButton("全部").getAttribute("aria-pressed")).toBe("true");
  });

  it("keeps filter membership exact for blocked review working idle and paused states", () => {
    const row = (state: FleetRow["state"]): Pick<FleetRow, "state"> => ({ state });
    expect(fleetRowMatchesStatusFilter(row("blocked"), "attention")).toBe(true);
    expect(fleetRowMatchesStatusFilter(row("needs_review"), "attention")).toBe(true);
    expect(fleetRowMatchesStatusFilter(row("working"), "attention")).toBe(false);
    expect(fleetRowMatchesStatusFilter(row("working"), "working")).toBe(true);
    expect(fleetRowMatchesStatusFilter(row("paused"), "idle")).toBe(true);
    expect(fleetRowMatchesStatusFilter(row("idle"), "idle")).toBe(true);
    expect(fleetRowMatchesStatusFilter(row("blocked"), "idle")).toBe(false);
  });

  it("keeps fixed-seed filter and search combinations deterministic and order preserving", () => {
    const states: FleetRow["state"][] = ["blocked", "needs_review", "working", "paused", "idle"];
    const copyByState: Record<FleetRow["state"], string> = {
      blocked: "卡住了等你",
      needs_review: "做完了等你验收",
      working: "正在干活",
      paused: "已暂停",
      idle: "空闲",
    };
    const rows: FleetRow[] = states.map((state, index) => ({
      key: state,
      roomId: "room-42",
      roomName: "目标房间",
      name: `固定助手 ${index + 1}`,
      state,
      source: "local",
    }));
    fc.assert(fc.property(
      fc.constantFrom("", "固定助手 2", "目标房间", "空闲", "没有结果"),
      fc.constantFrom("all", "attention", "working", "idle") as fc.Arbitrary<Parameters<typeof visibleFleetRows>[2]>,
      (term, filter) => {
        const visible = visibleFleetRows(rows, term, filter);
        expect(visible.every((row) => fleetRowMatchesStatusFilter(row, filter))).toBe(true);
        const query = term.trim().toLocaleLowerCase();
        expect(visible.every((row) => !query || [row.name, row.roomName, copyByState[row.state]]
          .some((value) => value.toLocaleLowerCase().includes(query)))).toBe(true);
        expect(rows.map((row) => row.key).filter((key) => visible.some((row) => row.key === key)))
          .toEqual(visible.map((row) => row.key));
      },
    ), { seed: 180_301, numRuns: 40 });
  });
});

it("keeps browser title and sharing metadata free of the multi-Agent jargon", () => {
  expect(indexHtml).not.toContain("多 Agent");
  expect(indexHtml).toContain("Parlor — 一个人的多助手房间，也能随时变成团队房");
  expect(indexHtml).toContain("他们的助手进房");
});

async function wave29bCssSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${path}`);
  return source;
}

describe("Wave 29B agents touch-target contracts", () => {
  it("keeps the target selector, disclosure rows, and helper steps at the shared floor", async () => {
    const agents = await wave29bCssSource("../components/agents/Agents.css");
    const helper = await wave29bCssSource("../components/HelperIntroDemo.css");
    expect(agents).toContain("height: 40px; min-width: 0; max-width: 220px;");
    expect(agents).toContain(".wb-agents-page details > summary");
    expect(agents).toContain("min-height: 44px;");
    expect(helper).toContain("min-height: 40px");
    expect(helper).toContain(".helper-intro__step, .helper-intro__play { min-height: 44px; }");

    const pageCss = await wave29bCssSource("./AgentsPage.css");
    expect(pageCss).toContain('.wb-agents-page a[href]:not(.agent-fleet-card)');
    expect(pageCss).toMatch(/\.agent-fleet-card\s*\{[^}]*grid-template-columns:\s*auto minmax\(0, 1fr\) auto auto/u);
    expect(pageCss).toMatch(/\.agent-fleet-card\s*\{[^}]*"avatar identity state action"[^}]*"avatar secondary secondary secondary"/u);
    expect(pageCss).not.toContain('"avatar copy"');
    expect(pageCss).not.toContain('"action action"');
    expect(pageCss).toMatch(/\.agent-fleet-card__action\s*\{[^}]*white-space:\s*nowrap/u);
    expect(pageCss).toMatch(/\.agent-fleet-card__room,\s*\.agent-fleet-card__detail\s*\{[^}]*overflow-wrap:\s*anywhere/u);
  });
});

describe("Wave 180C roster visual contracts", () => {
  it("keeps fleet filters visibly selectable and touch sized", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).toMatch(/\.agent-fleet__filter\s*\{[^}]*min-height:\s*40px/u);
    expect(css).toContain(".agent-fleet__filter--selected");
    expect(css).toContain('.agent-fleet__filter[aria-pressed="true"]');
    expect(css).toContain("inset 0 0 0 1.5px var(--key-bg)");
  });

  it("keeps roster cards solid with semantic status rails instead of glass", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).toMatch(/\.agent-fleet-card\s*\{[^}]*background:\s*var\(--bg-surface\)/u);
    expect(css).toContain(".agent-fleet-card--blocked::before");
    expect(css).toContain(".agent-fleet-card--needs_review::before");
    expect(css).toContain("background: var(--attn-dot);");
    expect(css).toContain(".agent-fleet-card--working::before");
    expect(css).not.toContain("backdrop-filter");
  });

  it("keeps the next action visible instead of hiding it until hover", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).not.toContain("agent-fleet-card:not(:hover, :focus-within) .agent-fleet-card__action");
    expect(css).toContain(".agent-fleet-card--blocked .agent-fleet-card__action");
    expect(css).toContain("background: var(--key-bg);");
  });

  it("keeps mobile filters, search, and clear controls at the 44px floor", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-fleet__search\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-fleet__filter\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-fleet__clear\s*\{[^}]*min-height:\s*44px/u);
  });

  it("gives long assistant names more mobile width by moving the action below the status row", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-fleet-card\s*\{[^}]*"avatar identity state"[^}]*"avatar secondary action"/u);
  });

});

describe("Wave 180C shell adaptation", () => {
  it("hides hardware-keyboard hints on phone-sized touch layouts", async () => {
    const css = await wave29bCssSource("../components/layout/AppShell.css");
    expect(css).toMatch(/@media \(max-width: 767px\)\s*\{\s*\.pd-kbd-hint\s*\{\s*display:\s*none;/u);
  });

  it("keeps decorative rail initials on readable ink even over the pink hue", async () => {
    const css = await wave29bCssSource("../components/layout/AppShell.css");
    expect(css).toContain(".app-rail__avatar--h2 { background: var(--danger-bg); color: var(--text-1); }");
  });
});

describe("Wave 187C assistants hub overview, onboarding, and pause/resume", () => {
  it("renders the 3-step zero-jargon onboarding card when no assistants are connected", async () => {
    await renderAgents();
    const onboarding = container.querySelector(".agent-onboarding");
    expect(onboarding).not.toBeNull();
    const titles = [...(onboarding?.querySelectorAll(".agent-onboarding__body strong") ?? [])].map((el) => el.textContent);
    expect(titles).toEqual(["下载小助手", "电脑上打开连一下", "在房间里 @ 它干活"]);
    const download = onboarding?.querySelector<HTMLAnchorElement>("a[download]");
    expect(download?.textContent).toBe("下载小助手");
    expect(onboarding?.textContent).not.toMatch(/XMTP|MCP|Hub API|0x|token|webhook|scope/i);
  });

  it("shows mobile copy-link onboarding CTA when no assistants exist on phone", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue(mobileUA);
    await renderAgents();
    const onboarding = container.querySelector(".agent-onboarding");
    expect(onboarding).not.toBeNull();
    expect(onboarding?.querySelector("a[download]")).toBeNull();
    expect(onboarding?.textContent).toContain("复制电脑链接");
  });

  it("filters precisely to needs_review and paused assistants without breaking idle fold", async () => {
    await renderSearchableFleet();
    expect(fleetFilterButton("等你验收").textContent).toBe("等你验收1");
    expect(fleetFilterButton("已暂停").textContent).toBe("已暂停1");
    await chooseFleetFilter("等你验收");
    expect(visibleFleetKeys()).toEqual(["needs_review"]);
    await chooseFleetFilter("已暂停");
    expect(visibleFleetKeys()).toEqual(["paused"]);
    await chooseFleetFilter("空闲");
    expect(visibleFleetKeys()).toEqual(["paused", "idle"]);
  });

  it("shows cross-room summary header when assistants span multiple rooms", async () => {
    const rooms: Room[] = [
      { id: "r1", name: "产品讨论", description: "", created_at: "" },
      { id: "r2", name: "发布准备", description: "", created_at: "" },
    ];
    const summary = homeSummaryPayload(rooms);
    summary.room_summaries.r1.seats = [
      { seat_id: "seat-1", room_id: "r1", agent_user_id: "a1", agent_display_name: "Claude Code", owner_user_id: "owner-1", kind: "claude-code", trust_tier: "local-cli", xmtp_address: "0x1", group_status: "added", source: "helper", paused_at: null },
    ];
    summary.room_summaries.r2.seats = [
      { seat_id: "seat-2", room_id: "r2", agent_user_id: "a2", agent_display_name: "Codex", owner_user_id: "owner-1", kind: "codex", trust_tier: "local-cli", xmtp_address: "0x2", group_status: "added", source: "helper", paused_at: null },
    ];
    vi.mocked(fetchRooms).mockResolvedValue(rooms);
    vi.mocked(getHomeSummary).mockResolvedValue(summary);
    await act(async () => root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/agents?room=r1"]}><AgentsPage /></MemoryRouter>
      </QueryClientProvider>,
    ));
    await advanceTime(10);
    expect(container.querySelector(".agent-fleet__head p")?.textContent).toContain("跨 2 个房间 · 共 2 位助手");
  });

  it("renders sanitized latest outcome summaries and hides engineering jargon titles", async () => {
    await renderAgents("/agents?room=room-42", (summary) => {
      const room = summary.room_summaries["room-42"];
      room.seats = [
        { seat_id: "seat-clean", room_id: "room-42", agent_user_id: "a-clean", agent_display_name: "Claude Code", owner_user_id: "owner-1", kind: "claude-code", trust_tier: "local-cli", xmtp_address: "0x1", group_status: "added", source: "helper", paused_at: null },
        { seat_id: "seat-dirty", room_id: "room-42", agent_user_id: "a-dirty", agent_display_name: "Codex", owner_user_id: "owner-1", kind: "codex", trust_tier: "local-cli", xmtp_address: "0x2", group_status: "added", source: "helper", paused_at: null },
      ];
      room.activity_summary = {
        room_id: "room-42",
        count: 2,
        items: [
          { id: "act-1", source: "room", actor_kind: "agent", actor_id: "a-clean", kind: "task.completed", status: "completed", title: "已完成首页暖白版式精修", created_at: "2026-12-19T10:00:00Z" },
          { id: "act-2", source: "room", actor_kind: "agent", actor_id: "a-dirty", kind: "approval.requested", status: "waiting", title: "Missing XMTP token scope 0xdeadbeef", created_at: "2026-12-19T10:05:00Z" },
        ],
      };
    });
    await advanceTime(10);
    const summaries = [...container.querySelectorAll(".agent-fleet-card__summary")].map((el) => el.textContent);
    expect(summaries).toContain("已完成首页暖白版式精修");
    expect(summaries).toContain("有事项正在等你确认");
    expect(container.querySelector(".agent-fleet")?.textContent).not.toMatch(/XMTP|token|scope|0xdeadbeef/i);
  });

  it("pauses an active assistant via pauseRoomSeat and invalidates home summary", async () => {
    await renderAgents("/agents?room=room-42", (summary) => {
      summary.room_summaries["room-42"].seats = [
        { seat_id: "seat-active", room_id: "room-42", agent_user_id: "a1", agent_display_name: "Claude Code", owner_user_id: "owner-1", kind: "claude-code", trust_tier: "local-cli", xmtp_address: "0x1", group_status: "added", source: "helper", paused_at: null },
      ];
    });
    await advanceTime(10);
    const pauseBtn = container.querySelector<HTMLButtonElement>('button[aria-label="暂停Claude Code"]');
    expect(pauseBtn).not.toBeNull();
    const beforeCalls = vi.mocked(getHomeSummary).mock.calls.length;
    await act(async () => pauseBtn?.click());
    await advanceTime(20);
    expect(pauseRoomSeat).toHaveBeenCalledExactlyOnceWith("room-42", "seat-active");
    expect(vi.mocked(getHomeSummary).mock.calls.length).toBeGreaterThan(beforeCalls);
  });

  it("resumes a paused assistant via resumeRoomSeat", async () => {
    await renderAgents("/agents?room=room-42", (summary) => {
      summary.room_summaries["room-42"].seats = [
        { seat_id: "seat-paused", room_id: "room-42", agent_user_id: "a1", agent_display_name: "Kimi", owner_user_id: "owner-1", kind: "cloud-agent", trust_tier: "cloud-api", xmtp_address: "0x2", group_status: "added", source: "invite", paused_at: "2026-12-19T08:00:00Z" },
      ];
    });
    await advanceTime(10);
    const resumeBtn = container.querySelector<HTMLButtonElement>('button[aria-label="恢复Kimi"]');
    expect(resumeBtn).not.toBeNull();
    expect(resumeBtn?.className).toContain("agent-fleet-pause-btn--resume");
    await act(async () => resumeBtn?.click());
    await advanceTime(20);
    expect(resumeRoomSeat).toHaveBeenCalledExactlyOnceWith("room-42", "seat-paused");
  });

  it("shows a plain-language inline error when pausing fails", async () => {
    vi.mocked(pauseRoomSeat).mockRejectedValueOnce(new Error("network down"));
    await renderAgents("/agents?room=room-42", (summary) => {
      summary.room_summaries["room-42"].seats = [
        { seat_id: "seat-err", room_id: "room-42", agent_user_id: "a1", agent_display_name: "Codex", owner_user_id: "owner-1", kind: "codex", trust_tier: "local-cli", xmtp_address: "0x1", group_status: "added", source: "helper", paused_at: null },
      ];
    });
    await advanceTime(10);
    await act(async () => container.querySelector<HTMLButtonElement>('button[aria-label="暂停Codex"]')?.click());
    await advanceTime(20);
    const err = container.querySelector(".agent-fleet-card__error");
    expect(err?.textContent).toBe("暂时没能暂停这位助手，请稍后再试。");
    expect(err?.textContent).not.toMatch(/network|error|500/i);
  });

  it("keeps pause controls and onboarding buttons at 40px desktop / 44px mobile with warm hairline borders", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).toContain("--fleet-hairline: var(--border-2);");
    expect(css).toMatch(/\.agent-fleet-pause-btn\s*\{[^}]*min-height:\s*40px/u);
    expect(css).toMatch(/\.agent-onboarding__btn\s*\{[^}]*min-height:\s*40px/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-fleet-pause-btn\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-onboarding__btn\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.agent-onboarding__steps\s*\{\s*grid-template-columns:\s*minmax\(0, 1fr\);/u);
    expect(css).not.toContain("backdrop-filter");
  });

  it("keeps assistant hub hairline derived from centralized theme tokens", async () => {
    const css = await wave29bCssSource("./AgentsPage.css");
    expect(css).toContain("--fleet-hairline: var(--border-2);");
    expect(css).toContain("--fleet-hairline-hover: var(--border-3);");
  });

  it("keeps assistant hub page free of nested interactive controls inside fleet card links", async () => {
    await renderSearchableFleet();
    for (const link of container.querySelectorAll<HTMLAnchorElement>("[data-agent-fleet-link]")) {
      expect(link.querySelector("button, a, input, select")).toBeNull();
    }
  });
});
