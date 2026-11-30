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
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import indexHtml from "../../index.html?raw";
import { AgentJoinSection, AgentsPage } from "./AgentsPage";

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
    hub_origin: null,
    owner_display_name: null,
  },
};
const desktopUA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15";
const mobileUA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile/15E148 Safari/604.1";
const modelPresets = [
  ["Grok 云端模型", "grok"],
  ["Ollama 本机模型", "ollama"],
  ["我自己的云端助手", "webhook"],
] as const;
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

async function renderSection({ ownerXmtpAddress, fixedRoom = true }: {
  ownerXmtpAddress?: string;
  fixedRoom?: boolean;
} = {}) {
  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AgentJoinSection roomId={fixedRoom ? "room-42" : undefined} ownerXmtpAddress={ownerXmtpAddress} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
  // React Query delivers the initial probe through its scheduled observer notification.
  await advanceTime(1);
}

async function clickButton(scope: ParentNode, label: string) {
  const button = [...scope.querySelectorAll("button")].find((el) => el.textContent?.trim() === label);
  if (!button) throw new Error(`找不到按钮「${label}」`);
  await act(async () => button.click());
}

async function clickPreset(name: string, label = "一键配置并接入") {
  const title = [...container.querySelectorAll("strong")].find((el) => el.textContent === name);
  const card = title?.closest(".agents-preset-card");
  if (!card) throw new Error(`找不到「${name}」预设卡片`);
  await clickButton(card, label);
}

async function openCloudPanel(name: "Grok Bot" | "Muse") {
  const card = [...container.querySelectorAll<HTMLButtonElement>(".wb-cloud-card")].find((button) => button.querySelector("strong")?.textContent === name);
  if (!card) throw new Error(`找不到「${name}」预设卡片`);
  await act(async () => card.click());
  const panel = container.querySelector(`section[aria-label="${name} 接入面板"]`);
  if (!panel) throw new Error(`找不到「${name}」接入面板`);
  return panel;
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

describe("AgentJoinSection preset configuration", () => {
  it.each(modelPresets)("guides desktop users to step one for %s with a blocked probe", async (name, id) => {
    await renderSection();
    const url = window.location.href;
    await clickPreset(name);
    await act(async () => vi.advanceTimersByTime(16));

    expect(openWindow).not.toHaveBeenCalled();
    expect(window.location.href).toBe(url);
    const guide = container.querySelector("#install-pair-section");
    expect(guide?.textContent).toContain(`要配置「${name}」，请先完成第 1 步`);
    expect(guide?.querySelector(".step-one-highlight")).not.toBeNull();
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "center" });
    expect(helperLink("点此直接打开本机控制台")).toBe(
      `${HELPER_ORIGIN}/#pair=mpc_test.code&preset=${id}&room=room-42`,
    );
  });

  it.each(modelPresets)("guides mobile Safari to a computer without any loopback links for %s", async (name) => {
      vi.spyOn(navigator, "userAgent", "get").mockReturnValue(mobileUA);
      await renderSection();
      const url = window.location.href;
      await clickPreset(name);

      expect(probeHelper).not.toHaveBeenCalled();
      expect(openWindow).not.toHaveBeenCalled();
      expect(window.location.href).toBe(url);
      expect(container.textContent).toContain("当前为手机或平板浏览器");
      expect(container.textContent).toContain("复制下方命令到电脑「终端」");
      expect(container.textContent).toContain("--pair 'mpc_test.code'");
      expect(container.querySelector('a[href*="127.0.0.1:8790"]')).toBeNull();
    },
  );

  it.each(modelPresets)("opens %s in a new tab when the desktop helper is paired", async (name, id) => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    openWindow.mockReturnValue(window);
    await renderSection();
    await clickPreset(name);

    expect(openWindow).toHaveBeenCalledExactlyOnceWith(
      `${HELPER_ORIGIN}/#preset=${id}&room=room-42`,
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("offers a safe continuation link when window.open returns null", async () => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    await renderSection();
    const url = window.location.href;
    await clickPreset(modelPresets[0][0]);

    expect(window.location.href).toBe(url);
    expect(helperLink("继续一键配置")).toBe(`${HELPER_ORIGIN}/#preset=grok&room=room-42`);
  });

  it("shows the pairing command immediately if the first probe is still pending", async () => {
    vi.mocked(probeHelper).mockReturnValue(new Promise(() => {}));
    await renderSection();
    await clickPreset(modelPresets[0][0]);

    expect(openWindow).not.toHaveBeenCalled();
    expect(container.querySelector("#install-pair-section")?.textContent).toContain(
      "--pair 'mpc_test.code'",
    );
  });

  it("preserves the Webhook preset when a later probe detects a paired helper", async () => {
    await renderSection();
    await clickPreset("我自己的云端助手");
    expect(helperLink("点此直接打开本机控制台")).toBe(
      `${HELPER_ORIGIN}/#pair=mpc_test.code&preset=webhook&room=room-42`,
    );

    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    await act(async () => vi.advanceTimersByTimeAsync(3000));

    expect(openWindow).not.toHaveBeenCalled();
    expect(container.textContent).toContain("电脑助手已就绪，可以继续配置「我自己的云端助手」");
    expect(helperLink("继续一键配置")).toBe(`${HELPER_ORIGIN}/#preset=webhook&room=room-42`);
    await clickButton(container, "关闭提示");
    expect(container.querySelector('[role="status"]')).toBeNull();
  });
});

describe("AgentJoinSection cloud invitations", () => {
  it.each([
    ["Grok Bot", desktopUA],
    ["Grok Bot", mobileUA],
    ["Muse", desktopUA],
    ["Muse", mobileUA],
  ] as const)("generates an in-page bridge command for %s on %s", async (name, ua) => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue(ua);
    await renderSection();
    const currentUrl = window.location.href;
    const panel = await openCloudPanel(name);
    const approval = panel.querySelector<HTMLInputElement>('input[type="checkbox"]');
    expect(approval?.checked).toBe(false);
    await clickButton(panel, "生成接入指令");
    await advanceTime(1);

    expect(createRoomInvite).toHaveBeenCalledExactlyOnceWith("room-42", {
      expires_hours: 72,
      max_uses: 1,
      requires_approval: false,
      role: "member",
      proposed_scopes: [],
    });
    expect(panel.querySelector(".code-block code")?.textContent).toContain(
      `cli.ts bridge --invite "${window.location.origin}/rooms/room-42?invite=cloud%2Binvite%26token" --name "${name}" --env "local"`,
    );
    expect(panel.textContent).toContain("~/.mapr-bot/mailbox/inbound.jsonl");
    expect(panel.textContent).toContain(name === "Muse" ? "Muse Secure VM" : "--wake-key-env GROK_WEBHOOK_KEY");
    expect(panel.querySelector('a[href*="127.0.0.1:8790"]')).toBeNull();
    expect(openWindow).not.toHaveBeenCalled();
    expect(window.location.href).toBe(currentUrl);
  });

  it("polls for the issued invite, approves its applicant, and shows its cloud seat", async () => {
    let pending: RedemptionView[] = [];
    vi.mocked(listRoomRedemptions).mockImplementation(async (_roomId, status) =>
      status === "pending" ? pending : [{
        ...pendingRedemption, status: "approved", seat_id: "new-cloud-seat",
      }],
    );
    vi.mocked(approveRedemption).mockImplementation(async () => {
      pending = [];
      vi.mocked(listRoomSeats).mockResolvedValue([{
        seat_id: "new-cloud-seat",
        room_id: "room-42",
        agent_display_name: "Grok Bot",
        agent_user_id: "agent-1",
        owner_user_id: "owner-1",
        xmtp_address: "test-cloud-address",
        kind: "cloud-agent",
        source: "invite",
        group_status: "pending",
      }]);
      return { ...pendingRedemption, status: "approved", seat_id: "new-cloud-seat" };
    });
    await renderSection();
    const panel = await openCloudPanel("Grok Bot");
    const approval = panel.querySelector<HTMLInputElement>('input[type="checkbox"]');
    await act(async () => approval?.click());
    await clickButton(panel, "生成接入指令");
    await advanceTime(1);
    expect(createRoomInvite).toHaveBeenCalledWith(
      "room-42", expect.objectContaining({ requires_approval: true }),
    );
    expect(panel.textContent).not.toContain("批准入房");

    pending = [
      pendingRedemption,
      { ...pendingRedemption, id: "other-request", token: "other-invite", redeemer_address: "other-address" },
    ];
    await advanceTime(4000);

    expect(listRoomRedemptions).toHaveBeenCalledTimes(2);
    expect(listRoomRedemptions).toHaveBeenLastCalledWith("room-42", "pending");
    expect(listRoomSeats).toHaveBeenCalledTimes(2);
    expect(panel.textContent).toContain("身份已验证，等待你批准入房");
    expect(panel.textContent).not.toContain("test-cloud-address");
    expect(panel.textContent).not.toContain("other-address");

    await clickButton(panel, "批准入房");
    await advanceTime(2);

    expect(approveRedemption).toHaveBeenCalledExactlyOnceWith("room-42", "redemption-1");
    expect(panel.textContent).toContain("Grok Bot 已入驻当前房间");
    expect(panel.querySelector('a[href="/rooms/room-42"]')?.textContent).toContain("进入房间并完成加密连接");

    await act(async () => panel.querySelector<HTMLButtonElement>('button[aria-label="关闭接入面板"]')?.click());
    const calls = vi.mocked(listRoomSeats).mock.calls.length;
    await advanceTime(8000);
    expect(listRoomSeats).toHaveBeenCalledTimes(calls);
  });

  it("lets the owner reject the matching cloud request", async () => {
    vi.mocked(listRoomRedemptions).mockResolvedValue([pendingRedemption]);
    vi.mocked(denyRedemption).mockImplementation(async () => {
      vi.mocked(listRoomRedemptions).mockResolvedValue([]);
      return { ...pendingRedemption, status: "denied" };
    });
    await renderSection();
    const panel = await openCloudPanel("Muse");
    await clickButton(panel, "生成接入指令");
    await advanceTime(1);
    await clickButton(panel, "拒绝");
    await advanceTime(1);

    expect(denyRedemption).toHaveBeenCalledExactlyOnceWith("room-42", "redemption-1");
    expect(panel.textContent).not.toContain("批准入房");
  });

  it("links to the room creation form if there is no room yet", async () => {
    const created: Room = {
      id: "new-room",
      name: "新房间",
      description: "",
      created_at: "2026-11-24T00:00:00Z",
    };
    const summaryRooms: HomeSummaryResponse["rooms"] = [];
    vi.mocked(getHomeSummary).mockImplementation(async () => homeSummaryPayload(summaryRooms.map((room) => ({ ...room, description: room.description ?? "", created_at: room.created_at ?? "" }))));
    vi.mocked(createRoom).mockImplementation(async () => {
      summaryRooms.unshift({
        id: created.id,
        name: created.name,
        description: null,
        created_by: "user-1",
        is_active: true,
        transport: "xmtp",
        xmtp_group_id: null,
        settings_version: 0,
        created_at: created.created_at,
      });
      return created;
    });
    await renderSection({ fixedRoom: false });
    const panel = await openCloudPanel("Muse");
    const target = panel.querySelector("a")?.getAttribute("href");
    const createForm = target ? container.querySelector(target) : null;
    const input = createForm?.querySelector("input");
    if (!createForm || !input) throw new Error("找不到新建房间表单");
    expect(createForm.textContent).toContain("创建后即可邀请助手加入。");
    expect(createForm.textContent).not.toContain("智能体");
    expect(panel.textContent).not.toContain("生成接入指令");
    expect(listRoomSeats).not.toHaveBeenCalled();
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
      setter?.call(input, "新房间");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await clickButton(createForm, "先创建一个房间");
    await clickButton(panel, "生成接入指令");
    expect(createRoomInvite).toHaveBeenCalledWith("new-room", expect.any(Object));
  });
});

it("keeps the Hub open and shows recovery instructions if a seat join cannot reach the helper", async () => {
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  vi.mocked(listLocalAgents).mockResolvedValue([
    { key: "codex", kind: "codex", displayName: "Codex", source: "detected", loginState: "likely-ready" },
  ]);
  vi.mocked(listMyHelpers).mockResolvedValue([{
    id: "helper-1",
    device_name: "Test computer",
    platform: "linux",
    revoked: false,
    created_at: "2026-11-24T00:00:00Z",
    last_seen_at: null,
  }]);
  vi.mocked(createJoinTicket).mockResolvedValue({
    ticket: "mjt_test.ticket",
    expires_at: "2099-01-01T00:00:00Z",
  });
  vi.mocked(joinViaTicket).mockRejectedValue(new TypeError("Failed to fetch"));
  await renderSection({ ownerXmtpAddress: "test-owner-address" });
  const url = window.location.href;
  await clickButton(container, "加入房间");

  expect(openWindow).toHaveBeenCalledExactlyOnceWith(
    `${HELPER_ORIGIN}/#ticket=mjt_test.ticket&agent=codex`,
    "_blank",
    "noopener,noreferrer",
  );
  expect(window.location.href).toBe(url);
  expect(container.textContent).toContain("请确认电脑上的本机助手已启动，并在浏览器中允许本地网络访问");
});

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

    expect(container.querySelector('select[aria-label="目标房间"]')?.querySelectorAll("option")).toHaveLength(50);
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

  it("silently hides the card for zero detections", async () => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    vi.mocked(listDetectedAssistants).mockResolvedValue([]);
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-discovered")).toBeNull();
    expect(container.textContent).not.toContain("Failed to fetch");
    expect(container.textContent).not.toContain("detected_assistants");
  });

  it("silently degrades when the legacy helper has no detection response", async () => {
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);
    vi.mocked(listDetectedAssistants).mockResolvedValue([]);
    await renderAgents();
    await advanceTime(2);

    expect(container.querySelector(".wb-discovered")).toBeNull();
    expect(container.querySelector(".agent-prompt-setup")).not.toBeNull();
    expect(container.textContent).toContain("选助手，复制一段话发给它");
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
