// @vitest-environment jsdom
/// <reference types="vite/client" />
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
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
  listDetectedAssistants,
  listLocalAgents,
  listLocalSeats,
  listMyHelpers,
  listRoomRedemptions,
  listRoomSeats,
  probeHelper,
  type HelperProbe,
  type RedemptionView,
} from "../lib/localHelper";
import { createRoom, fetchRooms, getHomeSummary, type HomeSummaryResponse } from "../lib/api";
import {
  fetchLocalAssistantDiscovery,
  LOCAL_ASSISTANT_DISCOVERY_IDS,
  type LocalAssistantDiscoveryId,
  type LocalAssistantDiscoveryReport,
} from "../components/agents/localAssistantDiscovery";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import indexHtml from "../../index.html?raw";
import { AgentsPage } from "./AgentsPage";

vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
  approveRedemption: vi.fn(),
  createJoinTicket: vi.fn(),
  createPairingCode: vi.fn(),
  createRoomInvite: vi.fn(),
  denyRedemption: vi.fn(),
  joinViaTicket: vi.fn(),
  listDetectedAssistants: vi.fn(),
  listLocalAgents: vi.fn(),
  listLocalSeats: vi.fn(),
  listMyHelpers: vi.fn(),
  listRoomRedemptions: vi.fn(),
  listRoomSeats: vi.fn(),
  probeHelper: vi.fn(),
}));
vi.mock("../components/agents/localAssistantDiscovery", async (importOriginal) => ({
  ...await importOriginal<typeof import("../components/agents/localAssistantDiscovery")>(),
  fetchLocalAssistantDiscovery: vi.fn(),
}));
vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  createRoom: vi.fn(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));
vi.mock("../components/HelperIntroDemo", () => ({ HelperIntroDemo: () => null }));

const discoveryNames: Record<LocalAssistantDiscoveryId, string> = {
  claude: "Claude Code",
  codex: "Codex",
  gemini: "Gemini CLI",
  devin: "Devin CLI",
  cursor: "Cursor CLI",
};

function discoveryReport(installed: Partial<Record<LocalAssistantDiscoveryId, string>> = {}): LocalAssistantDiscoveryReport {
  return {
    assistants: LOCAL_ASSISTANT_DISCOVERY_IDS.map((id) => {
      const version = installed[id];
      if (version === undefined) {
        return {
          id,
          displayName: discoveryNames[id],
          installed: false,
          status: "not_installed",
          statusLabel: "未安装",
        };
      }
      return {
        id,
        displayName: discoveryNames[id],
        installed: true,
        status: "ready",
        statusLabel: "已安装，可直接接入",
        ...(version ? { version } : {}),
      };
    }),
    checkedAt: "2026-12-02T00:00:00.000Z",
  };
}

const runningProbe: HelperProbe = {
  state: "running",
  hello: {
    app: "mapr-helper",
    version: "0.1.0",
    paired: true,
    hub_origin: null,
    owner_display_name: null,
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
const pendingRedemption: RedemptionView = {
  id: "redemption-1",
  token: invite.token,
  kind: "agent",
  status: "pending",
  redeemer_user_id: null,
  redeemer_address: "test-cloud-address",
  agent_user_id: null,
  seat_id: null,
  approved_scopes: null,
  decided_by: null,
  decided_at: null,
  deny_reason: null,
  expires_at: null,
  created_at: null,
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

beforeEach(() => {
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
  vi.mocked(fetchRooms).mockResolvedValue([]);
  vi.mocked(getHomeSummary).mockResolvedValue(homeSummaryPayload([]));
  vi.mocked(listDetectedAssistants).mockResolvedValue([]);
  vi.mocked(fetchLocalAssistantDiscovery).mockReset().mockResolvedValue(null);
  queryClient = new QueryClient();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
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

function catalogSummary() {
  const summary = [...container.querySelectorAll("summary")].find((el) =>
    el.textContent?.includes("更多方式：手动配置与已连接助手管理"),
  );
  if (!summary) throw new Error("找不到完整目录折叠区");
  return summary;
}

function catalogDetails() {
  const details = catalogSummary().closest("details");
  if (!details) throw new Error("完整目录折叠区缺少 details 容器");
  return details;
}

it("keeps the full setup catalog collapsed by default and expands it in one action", async () => {
  await renderAgents();

  expect(container.textContent).toContain("选助手，复制一段话发给它");
  expect(catalogDetails().open).toBe(false);

  await act(async () => catalogSummary().click());
  await advanceTime(1);

  expect(catalogDetails().open).toBe(true);
  expect(container.textContent).toContain("手机和网页直接用的助手");
  expect(container.textContent).toContain("在电脑上运行的助手");
});

it("opens the catalog automatically when a paired desktop helper is detected", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  await renderAgents();

  expect(catalogDetails().open).toBe(true);
  expect(catalogSummary().textContent).toContain("检测到已配对电脑助手");
});

it("shows the pending cloud approval count and opens the catalog for a returning owner", async () => {
  await renderAgents("/agents?room=room-42", (summary) => {
    const roomSummary = summary.room_summaries["room-42"];
    roomSummary.pending_redemption_count = 1;
    roomSummary.pending_redemptions = [{
      ...pendingRedemption,
      redeemer_display_name: null,
      redeemer_username: null,
    }];
  });
  await advanceTime(2);

  expect(catalogSummary().textContent).toContain("1 个云端接入待审批");
  expect(catalogDetails().open).toBe(true);
  expect(listRoomRedemptions).not.toHaveBeenCalled();
});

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
    expect(container.textContent).toContain("先选择要接入的房间");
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
    expect(paths.some((path) => path === "/api/v1/helpers/pairing-codes")).toBe(true);
    expect(redemptionPaths).toEqual([]);
    expect(paths.filter((path) => path === "/api/v1/rooms")).toHaveLength(0);
    expect(paths.length).toBeLessThanOrEqual(2);
  } finally {
    useAuthStore.setState(undoSession);
  }
});

it("shows plain Chinese instead of Failed to fetch when the pairing code request cannot reach the server", async () => {
  vi.mocked(createPairingCode).mockRejectedValue(new TypeError("Failed to fetch"));
  await renderAgents();

  expect(container.textContent).toContain("暂时连不上服务器，检查网络连接后再试。");
  expect(container.textContent).not.toContain("Failed to fetch");
  expect(container.textContent).not.toContain("TypeError");
});

it("shows plain Chinese instead of Failed to fetch when the local helper list cannot be read", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  vi.mocked(listLocalAgents).mockRejectedValue(new TypeError("Failed to fetch"));
  await renderAgents();

  expect(container.textContent).toContain("暂时连不上本地助手，确认电脑上的连接程序已经启动后再试。");
  expect(container.textContent).not.toContain("Failed to fetch");
  expect(container.textContent).not.toContain("TypeError");
});

it("defaults to a copyable cloud prompt on iPhone and shows computer guidance only for local clients", async () => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(mobileUA);
  await renderAgents("/agents?room=room-42&agent=muse");
  const panel = container.querySelector('section[aria-label="Muse 接入面板"]');
  expect(panel?.querySelector<HTMLInputElement>('[role="switch"]')?.checked).toBe(true);
  expect(container.querySelector('[role="radio"][aria-checked="true"]')?.textContent).toContain("Grok Bot");
  const prompt = container.querySelector('[data-testid="agent-prompt-preview"]');
  expect(prompt?.textContent).toContain("目标房间：目标房间（room-42）");
  expect(prompt?.textContent).not.toContain("配对码：");
  expect(container.textContent).not.toContain("这个助手需要在电脑上运行");
  expect(container.querySelector(".wb-local")).toBeNull();
  expect(container.querySelector('a[href*="127.0.0.1:8790"]')).toBeNull();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  try {
    await clickButton(container, "复制专属提示词");
    expect(writeText).toHaveBeenCalledExactlyOnceWith(prompt?.textContent);
    await act(async () => container.querySelector<HTMLButtonElement>('[role="radio"]:nth-child(2)')?.click());
    expect(container.textContent).toContain("这个助手需要在电脑上运行");
    await advanceTime(1600);
    await clickButton(container, "复制专属提示词");
    expect(writeText).toHaveBeenLastCalledWith(prompt?.textContent);
    expect(prompt?.textContent).toContain("Claude Code");
  } finally {
    Reflect.deleteProperty(navigator, "clipboard");
  }
  expect(probeHelper).not.toHaveBeenCalled();
  expect(createPairingCode).not.toHaveBeenCalled();
  expect(openWindow).not.toHaveBeenCalled();
});

it("shares pairing, refresh and expiry between the desktop prompt, both commands and helper handoff", async () => {
  vi.mocked(createPairingCode).mockResolvedValueOnce({
    code: "mpc_first.code", expires_at: new Date(Date.now() + 2000).toISOString(),
  }).mockResolvedValueOnce({
    code: "mpc_second.code", expires_at: new Date(Date.now() + 600_000).toISOString(),
  });
  await renderAgents();
  await act(async () => catalogSummary().click());
  await advanceTime(1);
  const preview = () => container.querySelector('[data-testid="agent-prompt-preview"]')?.textContent;
  const fallback = () => container.querySelector(".agent-prompt-setup__fallback pre")?.textContent;
  const guide = container.querySelector("#install-pair-section");
  if (!guide) throw new Error("missing pairing guide");
  const command = () => guide.querySelector(".wb-pairing__command")?.textContent;
  const handoff = () => helperLink("点此直接打开本机控制台");
  expect(createPairingCode).toHaveBeenCalledTimes(1);
  expect(preview()).toContain("目标房间：目标房间（room-42）");
  expect(preview()).toContain("配对码：mpc_first.code");
  expect(fallback()).toContain("mpc_first.code");
  expect(command()).toContain("mpc_first.code");
  expect(handoff()).toContain("#pair=mpc_first.code");
  expect([...container.querySelectorAll('[role="timer"]')].map((el) => el.textContent))
    .toEqual(["有效期剩余 00:02", "有效期剩余 00:02"]);

  await advanceTime(2000);
  expect(container.textContent?.match(/当前配对码已过期，请重新生成/gu)).toHaveLength(2);
  expect(handoff()).toBe(`${HELPER_ORIGIN}/`);
  const disabled = [...container.querySelectorAll("button:disabled")].map((el) => el.textContent?.trim());
  expect(disabled).toEqual(expect.arrayContaining(["复制专属提示词", "复制备用命令", "一键复制终端配对命令"]));

  await clickButton(guide, "重新生成配对码");
  expect(createPairingCode).toHaveBeenCalledTimes(2);
  expect(preview()).toContain("配对码：mpc_second.code");
  expect(fallback()).toContain("mpc_second.code");
  expect(command()).toContain("mpc_second.code");
  expect(handoff()).toContain("#pair=mpc_second.code");
  expect(container.textContent).not.toContain("mpc_first.code");
});

it("explains that a paired desktop helper can join directly", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  await renderAgents();
  const prompt = container.querySelector('[data-testid="agent-prompt-preview"]')?.textContent;
  expect(prompt).toContain("本机助手已配对，可直接加入目标房间");
  expect(prompt).not.toContain("<未提供");
  expect(createPairingCode).not.toHaveBeenCalled();
});

it("refreshes local helper data once when the owner clicks rescan, then stays calm", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  await renderAgents();
  await advanceTime(5);
  vi.clearAllMocks();

  await clickButton(container, "重新扫描");
  await advanceTime(1);

  expect(probeHelper).toHaveBeenCalledTimes(1);
  expect(listLocalAgents).toHaveBeenCalledTimes(1);
  expect(listLocalSeats).toHaveBeenCalledTimes(1);

  await advanceTime(7000);

  expect(probeHelper).toHaveBeenCalledTimes(1);
  expect(listLocalAgents).toHaveBeenCalledTimes(1);
  expect(listLocalSeats).toHaveBeenCalledTimes(1);
});


describe("AgentsPage detected assistant card", () => {
  it("shows multiple detected assistants in the main view and starts the join flow from one click", async () => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    vi.mocked(listDetectedAssistants).mockResolvedValue([
      { key: "claude-code", displayName: "Claude Code", description: "适合修改、审查和解释代码" },
      { key: "cursor-agent", displayName: "Cursor", description: "适合边看项目边改代码" },
      { key: "opencode", displayName: "OpenCode", description: "适合在终端里完成开发任务" },
    ]);
    await renderAgents();
    await advanceTime(2);

    const card = container.querySelector(".wb-discovered");
    expect(card).not.toBeNull();
    expect(card?.textContent).toContain("已在这台电脑发现以下助手");
    expect(card?.textContent).toContain("Claude Code");
    expect(card?.textContent).toContain("Cursor");
    expect(card?.textContent).toContain("OpenCode");
    expect(card?.textContent).not.toContain("detected_assistants");
    expect(catalogDetails().open).toBe(true);

    const rows = [...card?.querySelectorAll(".wb-discovered__row") ?? []];
    const cursorRow = rows.find((row) => row.textContent?.includes("Cursor"));
    if (!cursorRow) throw new Error("找不到 Cursor 自动发现入口");
    await clickButton(cursorRow, "加入房间");
    await advanceTime(1);

    expect(container.querySelector(".wb-discovered")).not.toBeNull();
    expect(catalogDetails().open).toBe(true);
    expect(container.textContent).toContain("给你的私密房间上把锁");
  });


  it("opens pairing guidance instead of the encryption lock when the helper is not paired yet", async () => {
    vi.mocked(probeHelper).mockResolvedValue({
      state: "running",
      hello: { ...runningProbe.hello, paired: false },
    });
    vi.mocked(listDetectedAssistants).mockResolvedValue([
      { key: "codex", displayName: "Codex", description: "适合实现任务、修复问题和解释改动" },
    ]);
    await renderAgents();
    await advanceTime(2);

    const card = container.querySelector(".wb-discovered");
    expect(card?.textContent).toContain("先完成电脑配对");
    await clickButton(card ?? container, "先完成配对");
    await advanceTime(1);

    expect(catalogDetails().open).toBe(true);
    expect(container.querySelector("#install-pair-section")).not.toBeNull();
    expect(container.textContent).not.toContain("给你的私密房间上把锁");
  });

  it("uses the embedded forward-compatible field without an extra detection request", async () => {
    vi.mocked(probeHelper).mockResolvedValue({
      state: "running",
      hello: {
        ...runningProbe.hello,
        detected_assistants: [{ key: "devin", detected: true }],
      },
    });
    await renderAgents();
    await advanceTime(2);

    expect(listDetectedAssistants).not.toHaveBeenCalled();
    expect(container.querySelector(".wb-discovered")?.textContent).toContain("Devin");
  });

  it("keeps a calm next step in place for zero detections", async () => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    vi.mocked(listDetectedAssistants).mockResolvedValue([]);
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-discovered")?.textContent).toContain("还没有看到可一键加入的助手");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("重新扫描本电脑");
    expect(container.textContent).not.toContain("Failed to fetch");
    expect(container.textContent).not.toContain("detected_assistants");
  });

  it("silently degrades when the legacy helper has no detection response", async () => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    vi.mocked(listDetectedAssistants).mockResolvedValue([]);
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-discovered")?.textContent).toContain("还没有看到可一键加入的助手");
    expect(container.querySelector(".agent-prompt-setup")).not.toBeNull();
    expect(container.textContent).toContain("选助手，复制一段话发给它");
  });

  it("shows a pairing next step instead of a blank local path when the helper is absent", async () => {
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-discovered")?.textContent).toContain("先打开电脑连接程序");
    await clickButton(container, "查看配对方法");
    await advanceTime(1);
    expect(catalogDetails().open).toBe(true);
    expect(container.querySelector("#install-pair-section")).not.toBeNull();
  });
});

describe("AgentsPage local assistant discovery", () => {
  it.each([1440, 390])("puts the only discovery banner and rescan in the paired join card at %ipx", async (width) => {
    vi.stubGlobal("innerWidth", width);
    vi.mocked(probeHelper).mockResolvedValue({
      state: "running",
      hello: { ...runningProbe.hello, detected_assistants: [{ key: "claude-code", detected: true }, { key: "codex", detected: true }] },
    });
    const report = discoveryReport({ claude: "2.1.332", codex: "0.172.0" });
    const discover = vi.fn<typeof fetch>().mockImplementation(async () => Response.json(report));
    vi.stubGlobal("fetch", discover);
    const actual = await vi.importActual<typeof import("../components/agents/localAssistantDiscovery")>("../components/agents/localAssistantDiscovery");
    vi.mocked(fetchLocalAssistantDiscovery).mockImplementation(actual.fetchLocalAssistantDiscovery);
    await renderAgents();

    const [card] = container.querySelectorAll(".wb-discovered, .wb-local-discovery");
    expect(container.querySelectorAll(".wb-discovered, .wb-local-discovery")).toHaveLength(1);
    expect(card?.querySelector("h2")?.textContent).toBe("已在这台电脑发现以下助手");
    expect(card?.querySelectorAll(".wb-discovered__row")).toHaveLength(2);
    expect(container.querySelectorAll(".wb-rescan-computer")).toHaveLength(1);
    expect(card?.querySelector(".wb-rescan-computer")?.textContent).toBe("重新扫描本电脑");

    await clickButton(container, "重新扫描本电脑");
    await advanceTime(2);

    const requests = discover.mock.calls.filter(([url]) => String(url).includes("/api/discover"));
    expect(requests.map(([url, options]) => [String(url), options?.method ?? "GET"])).toEqual([
      [`${HELPER_ORIGIN}/api/discover`, "GET"],
      [`${HELPER_ORIGIN}/api/discover?fresh=1`, "GET"],
    ]);
    expect(container.querySelector(".wb-discovered")).toBe(card);
    expect(container.querySelector(".wb-local-discovery")).toBeNull();
  });

  it("lights installed preset data and selects the first installed prompt card", async () => {
    vi.mocked(fetchLocalAssistantDiscovery).mockResolvedValue(discoveryReport({ codex: "0.172.0" }));
    await renderAgents();
    await advanceTime(2);

    const scope = container.querySelector(".wb-local-assistant-scope");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("已在这台电脑发现 1 个装好的助手");
    expect(scope?.getAttribute("data-discovered-codex")).toBe("true");
    expect(scope?.getAttribute("data-discovered-claude")).toBeNull();
    if (!(scope instanceof HTMLElement)) throw new Error("missing discovery scope");
    expect(scope.style.getPropertyValue("--wb-discovery-label-codex")).toBe(JSON.stringify("已安装 · 0.172"));
    expect(container.querySelector('[role="radio"][aria-checked="true"]')?.textContent).toContain("Codex");
  });

  it("shows the quiet banner and both badges for Claude Code and Codex", async () => {
    vi.mocked(probeHelper).mockResolvedValue({
      state: "running",
      hello: { ...runningProbe.hello, paired: false, detected_assistants: [{ key: "codex", detected: true }] },
    });
    vi.mocked(fetchLocalAssistantDiscovery).mockResolvedValue(discoveryReport({ claude: "2.1.332", codex: "0.172.0" }));
    await renderAgents();
    await advanceTime(2);

    const scope = container.querySelector(".wb-local-assistant-scope");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("已在这台电脑发现 2 个装好的助手");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("点一张助手卡片");
    expect(container.querySelectorAll(".wb-local-discovery")).toHaveLength(1);
    expect(container.querySelectorAll(".wb-rescan-computer")).toHaveLength(1);
    expect(container.querySelector(".wb-local-discovery .wb-rescan-computer")?.textContent).toBe("重新扫描本电脑");
    expect(scope?.getAttribute("data-discovered-claude")).toBe("true");
    expect(scope?.getAttribute("data-discovered-codex")).toBe("true");
    expect(container.querySelector('[role="radio"][aria-checked="true"]')?.textContent).toContain("Claude Code");
  });

  it("keeps a quiet zero-install state with a manual rescan when every whitelisted assistant is absent", async () => {
    vi.mocked(fetchLocalAssistantDiscovery).mockResolvedValue(discoveryReport());
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("这台电脑暂时没发现装好的常见助手");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("重新扫描本电脑");
    expect(container.querySelector("[data-discovered-claude]")).toBeNull();
    expect(container.querySelector(".agent-prompt-setup")).not.toBeNull();
  });

  it("stops the first automatic selection once the person has picked a preset", async () => {
    let resolveDiscovery: (value: LocalAssistantDiscoveryReport | null) => void = () => {};
    vi.mocked(fetchLocalAssistantDiscovery).mockImplementation(() => new Promise((resolve) => {
      resolveDiscovery = resolve;
    }));
    await renderAgents();

    const gemini = [...container.querySelectorAll('[role="radio"]')].find((el) => el.textContent?.includes("Gemini CLI"));
    await act(async () => gemini?.dispatchEvent(new MouseEvent("click", { bubbles: true })));
    resolveDiscovery(discoveryReport({ codex: "0.172.0" }));
    await act(async () => {});
    await advanceTime(2);

    expect(container.querySelector('[role="radio"][aria-checked="true"]')?.textContent).toContain("Gemini CLI");
  });

  it("uses the normal quick scan first and fresh=1 for the manual rescan", async () => {
    vi.mocked(fetchLocalAssistantDiscovery)
      .mockResolvedValueOnce(discoveryReport({ claude: "2.1.332" }))
      .mockResolvedValueOnce(discoveryReport({ claude: "2.1.332", codex: "0.172.0" }));
    await renderAgents();
    await advanceTime(2);
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("发现 1 个装好的助手");
    expect(vi.mocked(fetchLocalAssistantDiscovery).mock.calls[0]?.[1]).toEqual({ fresh: false });

    await clickButton(container, "重新扫描本电脑");
    await advanceTime(2);

    expect(fetchLocalAssistantDiscovery).toHaveBeenCalledTimes(2);
    expect(vi.mocked(fetchLocalAssistantDiscovery).mock.calls[1]?.[1]).toEqual({ fresh: true });
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("发现 2 个装好的助手");
    expect(container.querySelector(".agent-prompt-setup")).not.toBeNull();
  });

  it("shows the soft scanning state while fresh=1 is in flight", async () => {
    let finishFresh: (value: LocalAssistantDiscoveryReport | null) => void = () => {};
    vi.mocked(fetchLocalAssistantDiscovery)
      .mockResolvedValueOnce(discoveryReport({ claude: "2.1.332" }))
      .mockImplementationOnce(() => new Promise((resolve) => {
        finishFresh = resolve;
      }));
    await renderAgents();
    await advanceTime(2);

    await clickButton(container, "重新扫描本电脑");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("正在重新扫描这台电脑");
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("正在扫描…");

    finishFresh(discoveryReport({ claude: "2.1.332", codex: "0.172.0" }));
    await act(async () => {});
    await advanceTime(2);
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("发现 2 个装好的助手");
  });

  it("keeps the page quiet and usable when discovery is unavailable", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    vi.mocked(fetchLocalAssistantDiscovery).mockResolvedValue(null);
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("还没有连上电脑连接程序");
    expect(container.textContent).not.toContain("Failed to fetch");
    expect(container.querySelector(".agent-prompt-setup")).not.toBeNull();
    expect(consoleError).not.toHaveBeenCalled();

    await clickButton(container, "重新扫描本电脑");
    await advanceTime(2);
    expect(container.querySelector(".wb-local-discovery")?.textContent).toContain("请先打开电脑上的连接程序，再点重新扫描");
    expect(container.querySelector(".wb-local-discovery__advanced")?.textContent).not.toContain("127.0.0.1");
    expect(consoleError).not.toHaveBeenCalled();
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
  });
});
