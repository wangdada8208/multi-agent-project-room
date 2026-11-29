// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchRooms } from "../lib/api";
import { fetchHubActivity } from "../lib/activityApi";
import { listRoomRedemptions, listRoomSeats } from "../lib/localHelper";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import { HomePage } from "./HomePage";

vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  fetchRooms: vi.fn(),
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

const room = {
  id: "room-1",
  name: "第一个房间",
  description: "",
  created_by: "user-1",
  created_at: "2026-11-28T00:00:00Z",
  transport: "xmtp",
};

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;
let undoSession: ReturnType<typeof useAuthStore.getState>;
const fetcher = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  undoSession = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "user-1", username: "new-user", display_name: "新用户", user_type: "human" },
    token: "test-token",
    displayName: "新用户",
    userType: "human",
    isAuthenticated: true,
  });
  vi.mocked(fetchRooms).mockReset().mockResolvedValue([]);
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
  useAuthStore.setState(undoSession);
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function renderHome() {
  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/home"]}>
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

    expect(container.textContent).toContain("用模板开第一个房间");
    expect(container.querySelector(".agent-prompt-setup")).toBeNull();
  });

  it("derives step one from a real room and keeps the later steps incomplete", async () => {
    vi.mocked(fetchRooms).mockResolvedValue([room]);
    await renderHome();
    await flushQueries();

    expect(container.querySelector('[aria-label="第 1 步：开第一个房间，已完成"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="第 2 步：接入一个智能助手，未完成"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="第 3 步：邀请一位同事，未完成"]')).not.toBeNull();
    expect(container.textContent).toContain("去接入智能助手");
    expect(container.querySelector("details.wb-onb-collapsible")).toBeNull();
  });

  it("shows the real human applicant name and collapses the guide behind a compact row when approval work exists", async () => {
    const pendingHuman = {
      id: "redemption-real-human",
      token: "invite-token",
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
    };
    vi.mocked(fetchRooms).mockResolvedValue([room]);
    vi.mocked(listRoomRedemptions).mockResolvedValue([pendingHuman]);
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
    vi.mocked(fetchRooms).mockResolvedValue([room]);
    vi.mocked(listRoomSeats).mockResolvedValue([{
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
    }]);
    await renderHome();
    await flushQueries();

    const collapsed = container.querySelector<HTMLDetailsElement>("details.wb-onb-collapsible");
    expect(collapsed).not.toBeNull();
    expect(collapsed?.open).toBe(false);
    expect(collapsed?.querySelector("summary")?.textContent).toContain("2/3");
  });

  it("hides the guide only after room, agent seat, and second human member are all real", async () => {
    vi.mocked(fetchRooms).mockResolvedValue([room]);
    vi.mocked(listRoomSeats).mockResolvedValue([{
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
    }]);
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/permissions")) {
        return Response.json({
          members: [
            { user_id: "user-1", role: "owner", user_type: "human" },
            { user_id: "user-2", role: "member", user_type: "human" },
          ],
        });
      }
      return Response.json({});
    });
    await renderHome();
    await flushQueries();

    expect(container.textContent).not.toContain("继续完成新手设置");
    expect(container.textContent).not.toContain("用模板开第一个房间");
    expect(container.textContent).toContain("第一个房间");
  });

  it("hides the guide only through the explicit dismiss action", async () => {
    await renderHome();
    await flushQueries();
    const dismiss = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "我知道了，收起引导");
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

  it("summarizes waiting work, active rooms and assistants across rooms", async () => {
    localStorage.setItem("mapr-onboarding-dismissed", "1");
    vi.mocked(fetchRooms).mockResolvedValue([room]);
    vi.mocked(listRoomRedemptions).mockResolvedValue([{
      id: "redemption-1",
      token: "invite-token",
      kind: "human",
      status: "pending",
      redeemer_user_id: null,
      redeemer_address: null,
      agent_user_id: null,
      seat_id: null,
      approved_scopes: null,
      decided_by: null,
      decided_at: null,
      deny_reason: null,
      expires_at: null,
      created_at: null,
    }]);
    vi.mocked(listRoomSeats).mockResolvedValue([
      {
        seat_id: "seat-active",
        room_id: "room-1",
        agent_user_id: "agent-1",
        agent_display_name: "Codex",
        owner_user_id: "user-1",
        kind: "codex",
        trust_tier: "local-cli",
        xmtp_address: "address-1",
        group_status: "added",
        source: "helper",
        paused_at: null,
      },
      {
        seat_id: "seat-paused",
        room_id: "room-1",
        agent_user_id: "agent-2",
        agent_display_name: "Claude Code",
        owner_user_id: "user-1",
        kind: "claude-code",
        trust_tier: "local-cli",
        xmtp_address: "address-2",
        group_status: "added",
        source: "helper",
        paused_at: "2026-11-28T01:00:00Z",
      },
    ]);
    vi.mocked(fetchHubActivity).mockResolvedValue({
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
      checkpoints: [],
      count: 1,
    });
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/seat-work-states/summary")) {
        return Response.json({ working: 2, blocked: 1, needs_review: 2 });
      }
      if (url.endsWith("/permissions")) {
        return Response.json({ members: [{ user_id: "user-1", role: "owner", user_type: "human" }] });
      }
      return Response.json({});
    });

    await renderHome();
    await flushQueries();

    const strip = container.querySelector('[aria-label="协作状态总览"]');
    expect(strip).not.toBeNull();
    expect(strip?.textContent).toContain("等你处理");
    expect(strip?.textContent).toContain("1 条审批 · 1 位卡住 · 2 项待验收 · 1 位暂停");
    expect(strip?.textContent).toContain("活跃房间");
    expect(strip?.textContent).toContain("协作助手");
    expect(strip?.textContent).toContain("1 位在协作 · 2 位正在干活 · 1 位已暂停");
    expect(strip?.querySelector('a[href="/approvals"]')).not.toBeNull();
    expect(strip?.querySelector('a[href="/agents"]')).not.toBeNull();
  });

describe("Wave 10B home search and loading states", () => {
  it("shows soft skeleton cards instead of a plain loading line", async () => {
    let resolveRooms: (rooms: Room[]) => void = () => {};
    vi.mocked(fetchRooms).mockImplementation(
      () => new Promise<Room[]>((resolve) => {
        resolveRooms = resolve;
      }),
    );

    await renderHome();

    expect(container.querySelector(".wb-rooms-skeleton")).not.toBeNull();
    expect(container.querySelector(".wb-rooms-skeleton__card")).not.toBeNull();
    expect(container.textContent).not.toContain("正在加载房间…");

    await act(async () => resolveRooms([]));
    await flushQueries(2);
    expect(container.querySelector(".wb-rooms-skeleton")).toBeNull();
  });

  it("shows a 44px clear button while searching and clears the query in one click", async () => {
    vi.mocked(fetchRooms).mockResolvedValue([room]);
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
    vi.mocked(fetchRooms).mockResolvedValue([room]);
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
