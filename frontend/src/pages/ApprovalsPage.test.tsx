// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import fc from "fast-check";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { approvalExpiryLabel } from "./ApprovalsPage";
import type { RedemptionWithApplicantIdentity } from "../hooks/useApprovalCenter";
import { fetchRooms, getGlobalApprovals, getHomeSummary, type HomeRoomSummary, type HomeSummaryResponse } from "../lib/api";
import {
  approveRedemption,
  denyRedemption,
  listRoomRedemptions,
  type RedemptionView,
} from "../lib/localHelper";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";

vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  fetchRooms: vi.fn(),
  getGlobalApprovals: vi.fn(),
  getHomeSummary: vi.fn(),
}));

vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
  approveRedemption: vi.fn(),
  denyRedemption: vi.fn(),
  listRoomRedemptions: vi.fn(),
}));

const rooms: Room[] = [
  {
    id: "room-a",
    name: "产品讨论",
    description: "",
    created_by: "user-1",
    created_at: "2026-11-28T00:00:00Z",
    transport: "xmtp",
  },
  {
    id: "room-b",
    name: "发布准备",
    description: "",
    created_by: "user-1",
    created_at: "2026-11-28T00:00:00Z",
    transport: "xmtp",
  },
];

function redemption(overrides: Partial<RedemptionWithApplicantIdentity> = {}): RedemptionWithApplicantIdentity {
  return {
    id: "redemption-1",
    token: "invite-1",
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-2",
    redeemer_address: "0x1234567890abcdef1234567890abcdef12345678",
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-28T12:00:00Z",
    ...overrides,
  };
}

function summaryRoom(room: Room, pendingRedemptions: RedemptionWithApplicantIdentity[]): HomeRoomSummary {
  return {
    room_id: room.id,
    role: "owner",
    human_member_count: 1,
    seats: [],
    seat_count: 0,
    total_seat_count: 0,
    seat_status_counts: { pending: 0, added: 0, removed: 0 },
    paused_seat_count: 0,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
    workStates: [],
    pending_redemption_count: pendingRedemptions.length,
    pending_redemptions: pendingRedemptions.map((row) => ({
      id: row.id,
      kind: row.kind,
      status: row.status,
      redeemer_user_id: row.redeemer_user_id,
      redeemer_address: row.redeemer_address,
      agent_user_id: row.agent_user_id,
      seat_id: row.seat_id,
      approved_scopes: row.approved_scopes,
      decided_by: row.decided_by,
      decided_at: row.decided_at,
      deny_reason: row.deny_reason,
      expires_at: row.expires_at,
      created_at: row.created_at,
      redeemer_display_name: row.redeemer_display_name ?? null,
      redeemer_username: row.redeemer_username ?? null,
    })),
    activity_summary: { room_id: room.id, items: [], count: 0 },
  };
}

function homeSummaryPayload(pendingByRoom: Record<string, RedemptionWithApplicantIdentity[]>): HomeSummaryResponse {
  return {
    rooms: rooms.map((room) => ({
      id: room.id,
      name: room.name,
      description: room.description,
      created_by: room.created_by ?? null,
      is_active: true,
      transport: room.transport ?? "xmtp",
      xmtp_group_id: null,
      settings_version: 0,
      created_at: room.created_at,
    })),
    room_summaries: {
      "room-a": summaryRoom(rooms[0], pendingByRoom["room-a"] ?? []),
      "room-b": summaryRoom(rooms[1], pendingByRoom["room-b"] ?? []),
    },
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function globalApprovalsPayload(pendingByRoom: Record<string, RedemptionWithApplicantIdentity[]>) {
  const roomsWithPending = rooms.filter((room) => (pendingByRoom[room.id] ?? []).length > 0);
  const redemptions = roomsWithPending.flatMap((room) => (pendingByRoom[room.id] ?? []).map((row) => ({
    ...row,
    redemption_id: row.id,
    room_id: room.id,
    redeemer_display_name: row.redeemer_display_name ?? null,
    redeemer_username: row.redeemer_username ?? null,
  })));
  return {
    rooms: roomsWithPending.map((room) => ({
      id: room.id,
      name: room.name,
      description: room.description,
      created_by: room.created_by ?? null,
      is_active: true,
      transport: room.transport ?? "xmtp",
      xmtp_group_id: null,
      settings_version: 0,
      created_at: room.created_at,
    })),
    redemptions,
    count: redemptions.length,
  };
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
}

async function wave180cCssSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${path}`);
  return source;
}

describe("ApprovalsPage", () => {
  let container: HTMLDivElement;
  let root: Root;
  let queryClient: QueryClient;
  let undoSession: ReturnType<typeof useAuthStore.getState>;
  let rowsByRoom: Map<string, RedemptionView[]>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    sessionStorage.clear();
    undoSession = useAuthStore.getState();
    useAuthStore.setState({
      user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
      token: "test-token",
      displayName: "房主",
      userType: "human",
      isAuthenticated: true,
    });
    rowsByRoom = new Map();
    vi.mocked(fetchRooms).mockReset().mockResolvedValue(rooms);
    vi.mocked(getGlobalApprovals).mockReset().mockImplementation(async () => (
      globalApprovalsPayload(Object.fromEntries(rowsByRoom) as Record<string, RedemptionWithApplicantIdentity[]>)
    ));
    vi.mocked(getHomeSummary).mockReset().mockImplementation(async () => (
      homeSummaryPayload(Object.fromEntries(rowsByRoom) as Record<string, RedemptionWithApplicantIdentity[]>)
    ));
    vi.mocked(listRoomRedemptions).mockReset().mockImplementation(async (roomId, status) => {
      const rows = rowsByRoom.get(roomId) ?? [];
      return status ? rows.filter((row) => row.status === status) : rows;
    });
    vi.mocked(approveRedemption).mockReset().mockImplementation(async (roomId, redemptionId) => {
      const rows = rowsByRoom.get(roomId) ?? [];
      const row = rows.find((item) => item.id === redemptionId);
      rowsByRoom.set(roomId, rows.filter((item) => item.id !== redemptionId));
      return { ...redemption(), ...row, id: redemptionId, status: row?.kind === "human" ? "consumed" : "approved" };
    });
    vi.mocked(denyRedemption).mockReset().mockImplementation(async (roomId, redemptionId) => {
      const rows = rowsByRoom.get(roomId) ?? [];
      const row = rows.find((item) => item.id === redemptionId);
      rowsByRoom.set(roomId, rows.filter((item) => item.id !== redemptionId));
      return { ...redemption(), ...row, id: redemptionId, status: "denied" };
    });
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });

  afterEach(() => {
    vi.useRealTimers();
    act(() => root.unmount());
    queryClient.clear();
    container.remove();
    useAuthStore.setState(undoSession);
    localStorage.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function flushQueries(times = 5) {
    for (let index = 0; index < times; index += 1) {
      await act(async () => {
        await Promise.resolve();
        if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
        else await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
  }

  async function flushDecisionExit() {
    await act(async () => {
      if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(470);
      else await new Promise((resolve) => setTimeout(resolve, 470));
    });
  }

  async function renderApp(initialPath = "/approvals") {
    await act(async () => {
      await Promise.all([
        import("../components/motion/WorkspaceMotion"),
        import("../components/ui/base/TooltipProvider"),
        import("../AuthenticatedRoutes"),
        import("../components/layout/AppShell"),
        import("./ApprovalsPage"),
      ]);
    });
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={[initialPath]}>
            <App />
            <LocationProbe />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await flushQueries(12);
  }

  function cardContaining(text: string): HTMLElement {
    const card = [...container.querySelectorAll<HTMLElement>("article")]
      .find((item) => item.textContent?.includes(text));
    if (!card) throw new Error(`missing approval card containing ${text}`);
    return card;
  }

  function buttonIn(card: HTMLElement, label: string): HTMLButtonElement {
    const button = [...card.querySelectorAll<HTMLButtonElement>("button")]
      .find((item) => item.textContent?.trim() === label);
    if (!button) throw new Error(`missing button ${label}`);
    return button;
  }

  function buttonByText(label: string): HTMLButtonElement {
    const button = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((item) => item.textContent?.trim() === label);
    if (!button) throw new Error(`missing button ${label}`);
    return button;
  }

  async function pressKey(keyName: string, target: EventTarget = document.body, init: KeyboardEventInit = {}) {
    await act(async () => {
      target.dispatchEvent(new KeyboardEvent("keydown", {
        key: keyName,
        bubbles: true,
        cancelable: true,
        ...init,
      }));
      await Promise.resolve();
    });
  }

  it("renders the real /approvals route instead of falling back to Landing", async () => {
    await renderApp();

    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
    await vi.waitFor(() => {
      expect(document.title).toBe("待你拍板 · Parlor");
      expect(container.textContent).toContain("先看清楚谁想进哪个房间、同意后会发生什么");
      expect(container.textContent).toContain("目前没有等你拍板的事项");
    }, { timeout: 1000, interval: 20 });
  });

  it("answers who is coming, what approval means, and what rejection means in plain language", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "join-real-person",
      token: "invite-real-person",
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    })]);
    rowsByRoom.set("room-b", [redemption({
      id: "join-agent",
      token: "invite-agent",
      kind: "agent",
      redeemer_user_id: null,
    })]);
    sessionStorage.setItem("mapr-cloud-invite:invite-agent", "Muse");
    await renderApp();

    const humanCard = cardContaining("林小满");
    expect(humanCard.textContent).toContain("谁要来");
    expect(humanCard.textContent).toContain("林小满 · 通过邀请链接");
    expect(humanCard.textContent).toContain("想加入房间 · 在「产品讨论」");
    expect(humanCard.textContent).toContain("同意后");
    expect(humanCard.textContent).toContain("加密房间需要房主在电脑上确认同步后，对方才能看到加密聊天");
    expect(humanCard.textContent).toContain("拒绝后");
    expect(humanCard.textContent).toContain("拒绝后，对方不会进入房间");
    expect(humanCard.textContent).toContain("做决定前看一眼");

    const agentCard = cardContaining("云端助手");
    expect(agentCard.textContent).toContain("Muse · 通过邀请链接");
    expect(agentCard.textContent).toContain("申请接入助手 · 在「发布准备」");
    expect(agentCard.textContent).toContain("按你允许的权限读取和发言；它不能进入其他房间");
    expect(agentCard.textContent).toContain("拒绝后，这位云端助手不会进入房间");
  });

  it("groups requests from two rooms and completes immediate approve or reject actions", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-1", token: "invite-human" })]);
    rowsByRoom.set("room-b", [redemption({
      id: "join-2",
      token: "invite-agent",
      kind: "agent",
      redeemer_user_id: null,
    })]);
    sessionStorage.setItem("mapr-cloud-invite:invite-agent", "Muse");
    await renderApp();

    expect(container.textContent).toContain("产品讨论");
    expect(container.textContent).toContain("发布准备");
    expect(container.textContent).toContain("云端助手");
    expect([...container.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["2", "2"]);

    const roomLink = cardContaining("想加入房间").querySelector<HTMLAnchorElement>("a");
    expect(roomLink?.getAttribute("href")).toBe("/rooms/room-a?panel=members");

    await act(async () => buttonIn(cardContaining("想加入房间"), "同意").click());
    expect(approveRedemption).not.toHaveBeenCalled();
    await act(async () => buttonIn(cardContaining("想加入房间"), "立即执行").click());
    await flushQueries();
    expect(approveRedemption).toHaveBeenCalledWith("room-a", "join-1");
    expect(cardContaining("想加入房间").textContent).toContain("已同意");
    await flushDecisionExit();
    expect(container.textContent).not.toContain("想加入房间");
    expect([...container.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);

    await act(async () => buttonIn(cardContaining("申请接入助手"), "拒绝").click());
    await act(async () => buttonIn(cardContaining("申请接入助手"), "立即执行").click());
    await flushQueries();
    expect(denyRedemption).toHaveBeenCalledWith("room-b", "join-2");
    expect(cardContaining("申请接入助手").textContent).toContain("已拒绝");
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有等你拍板的事项");
  });

  it("cancelling the five-second undo sends no request and restores the row", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-undo", token: "invite-undo" })]);
    await renderApp();
    vi.useFakeTimers();

    const card = cardContaining("想加入房间");
    await act(async () => buttonIn(card, "同意").click());
    expect(card.textContent).toContain("即将同意");
    expect(card.textContent).toContain("5 秒内可撤销");
    await act(async () => {
      vi.advanceTimersByTime(4999);
      await Promise.resolve();
    });
    expect(approveRedemption).not.toHaveBeenCalled();

    await act(async () => buttonIn(card, "撤销").click());
    expect(container.textContent).toContain("已撤销，未处理这条申请");
    expect(buttonIn(card, "同意").disabled).toBe(false);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    await flushQueries();
    expect(approveRedemption).not.toHaveBeenCalled();
    expect(denyRedemption).not.toHaveBeenCalled();
  });

  it("restores focus to the restored card after cancelling an undo", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-undo-focus", token: "invite-undo-focus", redeemer_display_name: "林小满" })]);
    await renderApp();

    const card = cardContaining("林小满");
    await act(async () => buttonIn(card, "同意").click());
    expect(card.textContent).toContain("即将同意");
    const undo = buttonIn(card, "撤销");
    undo.focus();
    expect(document.activeElement).toBe(undo);
    await act(async () => undo.click());

    expect(buttonIn(card, "同意").disabled).toBe(false);
    expect(document.activeElement).toBe(card);
    expect(document.activeElement).not.toBe(document.body);
  });

  it("submits after five seconds and updates cached home summary immediately", async () => {
    const row = redemption({ id: "join-fast", token: "invite-fast" });
    rowsByRoom.set("room-a", [row]);
    queryClient.setQueryData(["home-summary"], homeSummaryPayload({ "room-a": [row] }));
    await renderApp();
    vi.useFakeTimers();

    await act(async () => buttonIn(cardContaining("想加入房间"), "同意").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4999);
    });
    expect(approveRedemption).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    await flushQueries(8);
    expect(approveRedemption).toHaveBeenCalledWith("room-a", "join-fast");

    const cached = queryClient.getQueryData<HomeSummaryResponse>(["home-summary"]);
    expect(cached?.room_summaries["room-a"].pending_redemption_count).toBe(0);
    expect(cached?.room_summaries["room-a"].pending_redemptions).toEqual([]);
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有等你拍板的事项");
  });

  it("rolls a failed submission back into place with a plain-language error", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-fails", token: "invite-fails" })]);
    vi.mocked(approveRedemption).mockRejectedValueOnce(new Error("network failed"));
    await renderApp();
    vi.useFakeTimers();

    const card = cardContaining("想加入房间");
    await act(async () => buttonIn(card, "同意").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await flushQueries(8);

    expect(approveRedemption).toHaveBeenCalledWith("room-a", "join-fails");
    expect(card.textContent).toContain("刚才的处理没有成功，这条申请已放回列表。请检查网络后重试。");
    expect(buttonIn(card, "同意").disabled).toBe(false);
    expect(buttonIn(card, "拒绝").disabled).toBe(false);
  });

  it("batch-selects two requests, protects them with one undo bar, and submits both", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "batch-1", token: "invite-batch-1", redeemer_display_name: "林小满" }),
      redemption({ id: "batch-2", token: "invite-batch-2", redeemer_display_name: "阿澄", redeemer_username: "acheng" }),
    ]);
    await renderApp();

    expect(container.querySelector(".approvals-batch")).not.toBeNull();
    expect(container.querySelector(".approvals-batch [aria-live=polite]")?.textContent).toContain("已选 0 条");
    expect(buttonByText("同意所选（0 条）").disabled).toBe(true);
    await act(async () => buttonByText("全选 2 条").click());
    expect(buttonByText("同意所选（2 条）").disabled).toBe(false);

    await act(async () => buttonByText("同意所选（2 条）").click());
    expect(document.activeElement).toBe(cardContaining("林小满"));
    expect(document.activeElement).not.toBe(document.body);
    expect(container.textContent).toContain("即将同意 2 条申请");
    expect(container.textContent).toContain("已加入批量处理 · 将同意");
    expect(approveRedemption).not.toHaveBeenCalled();

    await act(async () => buttonByText("立即执行").click());
    await flushQueries(8);
    expect(approveRedemption).toHaveBeenCalledWith("room-a", "batch-1");
    expect(approveRedemption).toHaveBeenCalledWith("room-a", "batch-2");
    expect(approveRedemption).toHaveBeenCalledTimes(2);
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有等你拍板的事项");
  });

  it("moves focus to the next approval card after deciding one request", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "focus-first", token: "invite-focus-first", redeemer_display_name: "第一位" }),
      redemption({ id: "focus-second", token: "invite-focus-second", redeemer_display_name: "第二位" }),
    ]);
    await renderApp();

    const firstCard = cardContaining("第一位");
    const approve = buttonIn(firstCard, "同意");
    approve.focus();
    await act(async () => approve.click());
    await flushQueries(3);

    const secondCard = container.querySelector<HTMLElement>('[data-approval-item-id="focus-second"]');
    expect(secondCard).not.toBeNull();
    expect(document.activeElement).toBe(secondCard);
    expect(document.activeElement).not.toBe(document.body);
  });

  it("hides batch controls for a single request", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "single", token: "invite-single" })]);
    await renderApp();

    expect(container.querySelector(".approvals-batch")).toBeNull();
    expect(container.querySelector('input[aria-label="选择协作者的申请"]')).toBeNull();
  });

  it("shows a submitting state after execute-now and cannot double-submit", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-slow", token: "invite-slow" })]);
    let releaseDecision!: () => void;
    const decisionGate = new Promise<void>((resolve) => {
      releaseDecision = resolve;
    });
    vi.mocked(approveRedemption).mockImplementationOnce(async (roomId, redemptionId) => {
      await decisionGate;
      const rows = rowsByRoom.get(roomId) ?? [];
      const row = rows.find((item) => item.id === redemptionId);
      rowsByRoom.set(roomId, rows.filter((item) => item.id !== redemptionId));
      return { ...redemption(), ...row, id: redemptionId, status: "consumed" };
    });
    await renderApp();

    const card = cardContaining("想加入房间");
    await act(async () => buttonIn(card, "同意").click());
    await act(async () => buttonIn(card, "立即执行").click());
    await flushQueries(2);

    expect(approveRedemption).toHaveBeenCalledTimes(1);
    expect(card.textContent).toContain("正在提交…");
    expect([...card.querySelectorAll("button")].map((button) => button.textContent?.trim())).not.toContain("立即执行");

    releaseDecision();
    await flushQueries();
    expect(card.textContent).toContain("已同意");
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有等你拍板的事项");
  });

  it("names the applicant in approve and reject controls for fast accessible triage", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "join-accessible",
      token: "invite-accessible",
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    })]);
    await renderApp();

    const card = cardContaining("林小满");
    expect(buttonIn(card, "同意").getAttribute("aria-label")).toBe("同意林小满加入");
    expect(buttonIn(card, "拒绝").getAttribute("aria-label")).toBe("拒绝林小满加入");
    expect(buttonIn(card, "同意").getAttribute("aria-keyshortcuts")).toBe("a 1");
    expect(buttonIn(card, "拒绝").getAttribute("aria-keyshortcuts")).toBe("r 2");
    expect(card.querySelector('[data-triage-level="status"]')).not.toBeNull();
    expect(card.querySelector('[data-triage-level="scan"]')?.textContent).toContain("速览");
    expect(card.querySelector('[data-triage-level="focus"]')).not.toBeNull();
    expect(card.querySelector('[data-triage-level="decision"]')?.textContent).toContain("专注处理");
    expect(card.getAttribute("aria-describedby")).toBe("approval-join-accessible-facts");
  });

  it("moves with J/K or arrows and approves the current card with A without leaving approvals", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "kbd-1", token: "invite-kbd-1", redeemer_display_name: "林小满" }),
      redemption({ id: "kbd-2", token: "invite-kbd-2", redeemer_display_name: "阿澄", redeemer_username: "acheng" }),
    ]);
    await renderApp();

    expect(container.textContent).toContain("J / K 切换");
    expect(container.textContent).toContain("1 同意");
    expect(container.textContent).toContain("2 拒绝");
    const firstCard = cardContaining("林小满");
    const secondCard = cardContaining("阿澄");
    expect(firstCard.getAttribute("data-triage-active")).toBe("true");
    expect(secondCard.hasAttribute("data-triage-active")).toBe(false);
    expect(container.querySelector(".approvals-kbd-hints__position")?.textContent).toContain("第 1 / 2 条");

    await pressKey("j");
    expect(document.activeElement).toBe(secondCard);
    expect(container.querySelector(".approvals-kbd-hints__position")?.textContent).toContain("第 2 / 2 条");
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");

    await pressKey("ArrowUp");
    expect(document.activeElement).toBe(firstCard);

    await pressKey("ArrowDown");
    expect(document.activeElement).toBe(secondCard);
    await pressKey("a");

    expect(secondCard.textContent).toContain("即将同意");
    expect(approveRedemption).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(firstCard);
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
  });

  it("queues 1 and 2 once per keypress, advances focus, and clears the receipt after 3.5 seconds", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "rapid-1", token: "invite-rapid-1", redeemer_display_name: "第一位" }),
      redemption({ id: "rapid-2", token: "invite-rapid-2", redeemer_display_name: "第二位" }),
    ]);
    await renderApp();
    vi.useFakeTimers();

    const firstCard = cardContaining("第一位");
    const secondCard = cardContaining("第二位");
    const notice = container.querySelector(".approvals-notice");
    await pressKey("1");
    expect(document.activeElement).toBe(secondCard);
    expect(firstCard.textContent).toContain("即将同意");
    expect(notice?.textContent).toBe("已选择同意，5 秒内可撤销");

    await pressKey("1", secondCard, { repeat: true });
    expect(buttonIn(secondCard, "同意")).toBeTruthy();
    await pressKey("k", secondCard);
    expect(document.activeElement).toBe(secondCard);
    await pressKey("2", secondCard);
    expect(secondCard.textContent).toContain("即将拒绝");
    expect(notice?.textContent).toBe("已选择拒绝，5 秒内可撤销");
    expect(container.querySelectorAll("[data-approval-item-id]")).toHaveLength(2);

    await act(async () => vi.advanceTimersByTimeAsync(3499));
    expect(notice?.textContent).toContain("已选择拒绝");
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(notice?.textContent).toBe("");
    expect(approveRedemption).not.toHaveBeenCalled();
    expect(denyRedemption).not.toHaveBeenCalled();

    await act(async () => vi.advanceTimersByTimeAsync(1500));
    await flushQueries();
    expect(approveRedemption).toHaveBeenCalledExactlyOnceWith("room-a", "rapid-1");
    expect(denyRedemption).toHaveBeenCalledExactlyOnceWith("room-a", "rapid-2");
    await flushDecisionExit();
    expect(container.querySelectorAll("[data-approval-item-id]")).toHaveLength(0);
    expect(document.activeElement).toBe(container.querySelector(".approvals-empty"));
    expect(container.querySelector(".approvals-empty h2")?.textContent).toBe("目前没有等你拍板的事项");
  });

  it("focuses the rejection consequence with R and confirms rejection with Enter", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "kbd-reject",
      token: "invite-kbd-reject",
      redeemer_display_name: "林小满",
    })]);
    await renderApp();

    await pressKey("r");
    const confirmation = container.querySelector<HTMLElement>('[data-reject-confirm-for="kbd-reject"]');
    expect(confirmation).not.toBeNull();
    expect(confirmation?.textContent).toContain("拒绝后，对方不会进入房间");
    expect(confirmation?.textContent).toContain("Enter 确认");
    expect(document.activeElement).toBe(confirmation);
    expect(denyRedemption).not.toHaveBeenCalled();

    await pressKey("Enter", confirmation as HTMLElement);
    expect(cardContaining("林小满").textContent).toContain("即将拒绝");
    expect(denyRedemption).not.toHaveBeenCalled();
  });

  it("keeps J/K/A from changing or deciding another card while rejection is being confirmed", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "kbd-guard-1", token: "invite-kbd-guard-1", redeemer_display_name: "林小满" }),
      redemption({ id: "kbd-guard-2", token: "invite-kbd-guard-2", redeemer_display_name: "阿澄", redeemer_username: "acheng" }),
    ]);
    await renderApp();

    await pressKey("r");
    expect(document.activeElement).toBe(container.querySelector('[data-reject-confirm-for="kbd-guard-1"]'));

    await pressKey("j");
    expect(document.activeElement).toBe(container.querySelector('[data-reject-confirm-for="kbd-guard-1"]'));
    expect(container.querySelector('[data-reject-confirm-for="kbd-guard-1"]')).not.toBeNull();

    await pressKey("k");
    expect(document.activeElement).toBe(container.querySelector('[data-reject-confirm-for="kbd-guard-1"]'));
    expect(container.querySelector('[data-reject-confirm-for="kbd-guard-1"]')).not.toBeNull();

    await pressKey("a");
    expect(cardContaining("林小满").textContent).not.toContain("即将同意");
    expect(cardContaining("阿澄").textContent).not.toContain("即将同意");
    expect(approveRedemption).not.toHaveBeenCalled();
    expect(denyRedemption).not.toHaveBeenCalled();
  });

  it("does not turn Enter on the cancel button into a rejection", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "kbd-reject-cancel-button",
      token: "invite-kbd-reject-cancel-button",
      redeemer_display_name: "林小满",
    })]);
    await renderApp();

    await pressKey("r");
    const confirmation = container.querySelector<HTMLElement>('[data-reject-confirm-for="kbd-reject-cancel-button"]');
    expect(confirmation).not.toBeNull();
    const cancel = buttonIn(confirmation as HTMLElement, "取消");

    await pressKey("Enter", cancel);
    expect(cardContaining("林小满").textContent).not.toContain("即将拒绝");
    expect(denyRedemption).not.toHaveBeenCalled();

    await act(async () => cancel.click());
    expect(container.querySelector('[data-reject-confirm-for="kbd-reject-cancel-button"]')).toBeNull();
    expect(cardContaining("林小满").textContent).not.toContain("即将拒绝");
    expect(denyRedemption).not.toHaveBeenCalled();
  });

  it("does not hijack J/K/A/R while focus is on a button or link inside a card", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "kbd-control",
      token: "invite-kbd-control",
      redeemer_display_name: "林小满",
    })]);
    await renderApp();

    const card = cardContaining("林小满");
    const approve = buttonIn(card, "同意");
    approve.focus();
    await pressKey("a", approve);
    await pressKey("j", approve);

    expect(document.activeElement).toBe(approve);
    expect(card.textContent).not.toContain("即将同意");
    expect(approveRedemption).not.toHaveBeenCalled();
  });

  it("ignores approval shortcuts when an input-method key event only carries keyCode 229", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "kbd-ime",
      token: "invite-kbd-ime",
      redeemer_display_name: "林小满",
    })]);
    await renderApp();

    const event = new KeyboardEvent("keydown", { key: "a", bubbles: true, cancelable: true });
    Object.defineProperty(event, "keyCode", { value: 229 });
    await act(async () => {
      document.body.dispatchEvent(event);
      await Promise.resolve();
    });

    expect(cardContaining("林小满").textContent).not.toContain("即将同意");
    expect(approveRedemption).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it("cancels the keyboard rejection preview with Escape", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "kbd-reject-cancel",
      token: "invite-kbd-reject-cancel",
      redeemer_display_name: "林小满",
    })]);
    await renderApp();

    await pressKey("r");
    expect(container.querySelector('[data-reject-confirm-for="kbd-reject-cancel"]')).not.toBeNull();
    await pressKey("Escape");

    expect(container.querySelector('[data-reject-confirm-for="kbd-reject-cancel"]')).toBeNull();
    expect(cardContaining("林小满").textContent).not.toContain("即将拒绝");
    expect(denyRedemption).not.toHaveBeenCalled();
  });

  it("keeps focus and never queues decisions while typing shortcut keys in an input", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "kbd-input", token: "invite-kbd-input", redeemer_display_name: "林小满" }),
      redemption({ id: "kbd-next", token: "invite-kbd-next", redeemer_display_name: "阿澄" }),
    ]);
    await renderApp();

    const input = document.createElement("input");
    input.setAttribute("aria-label", "测试输入框");
    document.body.appendChild(input);
    input.focus();
    try {
      for (const keyName of ["j", "k", "ArrowDown", "ArrowUp", "a", "r", "1", "2"]) {
        await pressKey(keyName, input);
        expect(document.activeElement).toBe(input);
      }
    } finally {
      input.remove();
    }

    const card = cardContaining("林小满");
    expect(card.getAttribute("data-triage-active")).toBe("true");
    expect(card.textContent).not.toContain("即将同意");
    expect(card.textContent).not.toContain("即将拒绝");
    expect(container.querySelector('[data-reject-confirm-for="kbd-input"]')).toBeNull();
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
    expect(approveRedemption).not.toHaveBeenCalled();
    expect(denyRedemption).not.toHaveBeenCalled();
  });

  it("keeps the empty state on /approvals with a clear way back to rooms", async () => {
    await renderApp();

    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
    expect(container.textContent).toContain("目前没有等你拍板的事项");
    const back = [...container.querySelectorAll<HTMLAnchorElement>("a")]
      .find((link) => link.textContent?.trim() === "回到首页看房间");
    expect(back?.getAttribute("href")).toBe("/home");
    const connect = [...container.querySelectorAll<HTMLAnchorElement>("a")]
      .find((link) => link.textContent?.trim() === "去接助手");
    expect(connect?.getAttribute("href")).toBe("/agents");
  });

  it("shows a soon-expiring invitation as a visible triage risk", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "join-expiring",
      token: "invite-expiring",
      redeemer_display_name: "林小满",
      expires_at: new Date(Date.now() + 6 * 3_600_000).toISOString(),
    })]);
    await renderApp();

    const expiry = cardContaining("林小满").querySelector(".approval-item__expiry");
    expect(expiry?.textContent).toBe("6 小时内到期");
    expect(expiry?.className).toContain("approval-item__expiry--soon");
  });

  it("marks an expired invitation in danger copy without exposing the raw timestamp", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "join-expired",
      token: "invite-expired",
      redeemer_display_name: "阿澄",
      expires_at: new Date(Date.now() - 1_000).toISOString(),
    })]);
    await renderApp();

    const card = cardContaining("阿澄");
    const expiry = card.querySelector(".approval-item__expiry");
    expect(expiry?.textContent).toBe("邀请已过期");
    expect(expiry?.className).toContain("approval-item__expiry--expired");
    expect(card.textContent).not.toMatch(/20\d\d-\d\d-\d\dT/);
  });

  it("does not spend triage space on invitations far from expiry or without expiry", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "join-far-expiry",
      token: "invite-far-expiry",
      redeemer_display_name: "周周",
      expires_at: new Date(Date.now() + 8 * 86_400_000).toISOString(),
    })]);
    rowsByRoom.set("room-b", [redemption({
      id: "join-no-expiry",
      token: "invite-no-expiry",
      kind: "agent",
      redeemer_user_id: null,
    })]);
    await renderApp();

    expect(cardContaining("周周").querySelector(".approval-item__expiry")).toBeNull();
    expect(cardContaining("云端助手").querySelector(".approval-item__expiry")).toBeNull();
  });

  it("keeps fixed-seed expiry boundaries stable across the seven-day triage window", () => {
    const now = Date.UTC(2026, 11, 13, 12, 0, 0);
    fc.assert(fc.property(
      fc.integer({ min: -3_600_000, max: 9 * 86_400_000 }),
      (offset) => {
        const result = approvalExpiryLabel(new Date(now + offset).toISOString(), now);
        if (offset <= 0) expect(result).toEqual({ text: "邀请已过期", tone: "expired" });
        else if (Math.ceil(offset / 3_600_000) < 24) expect(result?.tone).toBe("soon");
        else if (Math.ceil(offset / 86_400_000) <= 7) expect(result?.tone).toBe("calm");
        else expect(result).toBeNull();
      },
    ), { seed: 180_302, numRuns: 80 });
  });

  it("uses exact expiry labels at the minute hour day and week boundaries", () => {
    const now = Date.UTC(2026, 11, 13, 12, 0, 0);
    const at = (offset: number) => new Date(now + offset).toISOString();
    expect(approvalExpiryLabel(at(30_000), now)?.text).toBe("1 小时内到期");
    expect(approvalExpiryLabel(at(23 * 3_600_000), now)?.text).toBe("23 小时内到期");
    expect(approvalExpiryLabel(at(24 * 3_600_000), now)?.text).toBe("1 天后到期");
    expect(approvalExpiryLabel(at(7 * 86_400_000), now)?.text).toBe("7 天后到期");
    expect(approvalExpiryLabel(at(7 * 86_400_000 + 1), now)).toBeNull();
    expect(approvalExpiryLabel("not-a-date", now)).toBeNull();
  });

  it("keeps scan facts before focus context and decision controls in the card structure", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-structure", token: "invite-structure", redeemer_display_name: "林小满" })]);
    await renderApp();

    const card = cardContaining("林小满");
    const scan = card.querySelector('[data-triage-level="scan"]');
    const focus = card.querySelector('[data-triage-level="focus"]');
    const decision = card.querySelector('[data-triage-level="decision"]');
    expect(scan).toBeTruthy();
    expect(focus).toBeTruthy();
    expect(decision).toBeTruthy();
    expect(scan!.compareDocumentPosition(focus!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(focus!.compareDocumentPosition(decision!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("connects the card description to the facts inside the full-width scan region", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-aria-structure", token: "invite-aria-structure", redeemer_display_name: "林小满" })]);
    await renderApp();

    const card = cardContaining("林小满");
    const describedBy = card.getAttribute("aria-describedby");
    expect(describedBy).toBe("approval-join-aria-structure-facts");
    const facts = document.getElementById(describedBy ?? "");
    expect(facts?.className).toBe("approval-facts");
    expect(facts?.closest('[data-triage-level="scan"]')).toBe(card.querySelector('[data-triage-level="scan"]'));
    expect(facts?.textContent).toContain("谁要来");
    expect(facts?.textContent).toContain("同意后");
    expect(facts?.textContent).toContain("拒绝后");
  });

  it("keeps desktop scan facts in three solid columns with the action column anchored", async () => {
    const css = await wave180cCssSource("./ApprovalsPage.css");
    expect(css).toContain('"identity copy actions"');
    expect(css).toContain('"scan scan scan"');
    expect(css).toMatch(/\.approval-facts\s*\{[^}]*grid-template-columns:\s*repeat\(3, minmax\(0, 1fr\)\)/u);
    expect(css).toMatch(/\.approval-item__actions\s*\{[^}]*grid-area:\s*actions/u);
  });

  it("uses the attention color system for the keyboard-selected card instead of a harsh black rail", async () => {
    const css = await wave180cCssSource("./ApprovalsPage.css");
    expect(css).toContain(".approval-item:is(.approval-item--keyboard-active, :focus-visible)");
    expect(css).toContain("inset 3px 0 0 var(--attn-dot)");
    expect(css).toContain("inset 0 0 0 1px var(--attn-border)");
    expect(css).not.toContain("inset 2px 0 var(--text-2)");
  });

  it("collapses mobile scan facts to one readable column while keeping actions at the touch floor", async () => {
    const css = await wave180cCssSource("./ApprovalsPage.css");
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.approval-facts\s*\{\s*grid-template-columns:\s*minmax\(0, 1fr\);/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.approval-item__actions \.ui-button\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toContain("min-height: 48px");
  });

  it("keeps approval cards free of glass blur and decorative gradients", async () => {
    const css = await wave180cCssSource("./ApprovalsPage.css");
    const itemBlocks = css.match(/\.approval-item[^{]*\{[^}]*\}/gu) ?? [];
    expect(itemBlocks.length).toBeGreaterThan(0);
    for (const block of itemBlocks) {
      expect(block).not.toContain("backdrop-filter");
      expect(block).not.toContain("linear-gradient");
    }
  });

  it("uses plain-language copy without engineering terms or raw addresses", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "join-1", token: "invite-human" })]);
    rowsByRoom.set("room-b", [redemption({
      id: "join-2",
      token: "invite-agent",
      kind: "agent",
      redeemer_user_id: null,
    })]);
    await renderApp();

    const visibleText = container.textContent ?? "";
    expect(visibleText).not.toMatch(/XMTP|Hub|0x|scope|pending|Agent/i);
    expect(visibleText).not.toContain("0x1234567890abcdef1234567890abcdef12345678");
  });

  it("shows a plain-language error state with a reload action", async () => {
    vi.mocked(getGlobalApprovals).mockRejectedValueOnce(new Error("network failed"));
    await renderApp();

    expect(container.textContent).toContain("暂时没能读取审批列表");
    expect(container.textContent).toContain("检查网络连接后再试");
    const reload = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "重新加载");
    expect(reload).toBeDefined();
    vi.mocked(getGlobalApprovals).mockImplementation(async () => (
      globalApprovalsPayload(Object.fromEntries(rowsByRoom) as Record<string, RedemptionWithApplicantIdentity[]>)
    ));
    await act(async () => reload?.click());
    await flushQueries(3);
    expect(container.textContent).toContain("目前没有等你拍板的事项");
    expect(fetchRooms).not.toHaveBeenCalled();
    expect(listRoomRedemptions).not.toHaveBeenCalled();
  });

  it("renders warm zero-inbox clear state with checkmark when no requests remain", async () => {
    await renderApp();
    const empty = container.querySelector(".approvals-empty--clear");
    expect(empty).not.toBeNull();
    expect(empty?.querySelector(".approvals-empty__check")).not.toBeNull();
    expect(empty?.querySelector("h2")?.textContent).toBe("目前没有等你拍板的事项");
    expect(empty?.querySelector(".approvals-empty__desc")?.textContent).toContain("全部清零");
  });

  it("shows quiet room filter chips only when pending requests span multiple rooms", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "only-room", token: "invite-1", redeemer_display_name: "林小满" })]);
    await renderApp();
    expect(container.querySelector(".approvals-room-filters")).toBeNull();
  });

  it("filters pending approvals by room and composes with actor filter", async () => {
    rowsByRoom.set("room-a", [
      redemption({ id: "r-a-human", token: "inv-1", kind: "human", redeemer_display_name: "林小满" }),
      redemption({ id: "r-a-agent", token: "inv-2", kind: "agent", redeemer_user_id: null }),
    ]);
    rowsByRoom.set("room-b", [
      redemption({ id: "r-b-human", token: "inv-3", kind: "human", redeemer_display_name: "阿澄" }),
    ]);
    sessionStorage.setItem("mapr-cloud-invite:inv-2", "Muse");
    await renderApp();

    const roomGroup = container.querySelector('.approvals-room-filters[role="group"]');
    expect(roomGroup?.getAttribute("aria-label")).toBe("按房间筛选审批");
    const roomBChip = [...(roomGroup?.querySelectorAll("button") ?? [])].find((btn) => btn.textContent?.includes("发布准备"));
    expect(roomBChip).toBeDefined();
    await act(async () => roomBChip?.click());
    expect(roomBChip?.getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelectorAll("[data-approval-item-id]")).toHaveLength(1);
    expect(container.textContent).toContain("阿澄");
    expect(container.textContent).not.toContain("林小满");

    const agentTab = [...container.querySelectorAll<HTMLButtonElement>(".approvals-filter-row .lg-segmented [role='radio']")]
      .find((btn) => btn.textContent?.includes("云端助手"));
    expect(agentTab).toBeDefined();
    await act(async () => {
      agentTab?.click();
      await Promise.resolve();
    });
    expect(container.querySelectorAll("[data-approval-item-id]")).toHaveLength(0);
    expect(container.textContent).toContain("当前筛选下没有待处理事项");

    await act(async () => buttonByText("清空筛选").click());
    expect(container.querySelectorAll("[data-approval-item-id]")).toHaveLength(3);
  });

  it("prevents 3x duplicate approval cards when the API returns repeated entries", async () => {
    const dup = redemption({ id: "dup-1", token: "invite-dup", redeemer_display_name: "林小满" });
    rowsByRoom.set("room-a", [dup, { ...dup }, { ...dup }]);
    await renderApp();
    expect(container.querySelectorAll('[data-approval-item-id="dup-1"]')).toHaveLength(1);
    expect(container.querySelectorAll("[data-approval-item-id]")).toHaveLength(1);
  });

  it("keeps room filter chips and empty state styled with warm hairline tokens and touch floor", async () => {
    const css = await wave180cCssSource("./ApprovalsPage.css");
    expect(css).toContain("--inbox-hairline: var(--border-2);");
    expect(css).toContain("--inbox-hairline-hover: var(--border-3);");
    expect(css).toMatch(/\.approvals-room-chip\s*\{[^}]*min-height:\s*40px/u);
    expect(css).toMatch(/@media \(min-width: 768px\) and \(max-width: 1023px\)[\s\S]*\.approvals-room-chip[\s\S]*min-height:\s*44px/u);
    expect(css).toMatch(/@media \(max-width: 767px\)[\s\S]*\.approvals-room-chip\s*\{[^}]*min-height:\s*44px/u);
    expect(css).not.toContain("linear-gradient");
  });

  it("keeps filtered-empty and zero-inbox copy free of engineering terms", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "clean-1", token: "inv-clean", redeemer_display_name: "林小满" })]);
    rowsByRoom.set("room-b", [redemption({ id: "clean-2", token: "inv-clean-2", kind: "agent", redeemer_user_id: null })]);
    await renderApp();

    const roomAChip = [...container.querySelectorAll<HTMLButtonElement>(".approvals-room-chip")]
      .find((btn) => btn.textContent?.includes("产品讨论"));
    await act(async () => roomAChip?.click());
    const agentTab = [...container.querySelectorAll<HTMLButtonElement>(".approvals-filter-row .lg-segmented [role='radio']")]
      .find((btn) => btn.textContent?.includes("云端助手"));
    await act(async () => {
      agentTab?.click();
      await Promise.resolve();
    });

    const emptyText = container.querySelector(".approvals-empty")?.textContent ?? "";
    expect(emptyText).toContain("当前筛选下没有待处理事项");
    expect(emptyText).not.toMatch(/XMTP|MCP|Hub|0x|token|webhook|scope|pending|Agent/i);
  });

  it("keeps room filter chips keyboard selectable with aria-pressed state", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "k-a", token: "inv-ka", redeemer_display_name: "林小满" })]);
    rowsByRoom.set("room-b", [redemption({ id: "k-b", token: "inv-kb", redeemer_display_name: "阿澄" })]);
    await renderApp();

    const chips = [...container.querySelectorAll<HTMLButtonElement>(".approvals-room-chip")];
    expect(chips).toHaveLength(3);
    expect(chips[0].getAttribute("aria-pressed")).toBe("true");
    expect(chips[1].getAttribute("aria-pressed")).toBe("false");
    expect(chips[2].getAttribute("aria-pressed")).toBe("false");
    expect(chips[0].textContent).toBe("全部房间2");
    expect(chips[1].textContent).toBe("产品讨论1");
    expect(chips[2].textContent).toBe("发布准备1");
  });
});
