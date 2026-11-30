// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { RedemptionWithApplicantIdentity } from "../hooks/useApprovalCenter";
import { fetchRooms } from "../lib/api";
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

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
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
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
  }

  async function flushDecisionExit() {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 470));
    });
  }

  async function renderApp(initialPath = "/approvals") {
    await act(async () => {
      await import("./ApprovalsPage");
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

  it("renders the real /approvals route instead of falling back to Landing", async () => {
    await renderApp();

    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
    await vi.waitFor(() => expect(document.title).toBe("待审批 · Parlor"), { timeout: 1000, interval: 20 });
    expect(container.textContent).toContain("这里集中展示需要你同意的事情");
    expect(container.textContent).toContain("目前没有需要你处理的审批");
  });

  it("shows the human applicant display name and username instead of a blind fallback", async () => {
    rowsByRoom.set("room-a", [redemption({
      id: "join-real-person",
      token: "invite-real-person",
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    })]);
    await renderApp();

    const card = cardContaining("林小满");
    expect(card.textContent).toContain("@joiner_lin");
    expect(card.textContent).toContain("想加入房间");
    expect(card.textContent).not.toContain("协作者");
    expect(card.querySelector(".ui-avatar")?.getAttribute("aria-label")).toContain("林小满");
  });

  it("groups requests from two rooms and approves or rejects them in place", async () => {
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
    expect(container.textContent).toContain("想加入房间");
    expect(container.textContent).toContain("申请接入助手");
    expect(container.textContent).toContain("Muse");
    expect([...container.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["2", "2"]);

    const roomLink = cardContaining("想加入房间").querySelector<HTMLAnchorElement>("a");
    expect(roomLink?.getAttribute("href")).toBe("/rooms/room-a?panel=members");

    await act(async () => buttonIn(cardContaining("想加入房间"), "同意").click());
    await flushQueries();
    expect(approveRedemption).toHaveBeenCalledWith("room-a", "join-1");
    expect(container.textContent).toContain("已同意加入");
    await flushDecisionExit();
    expect(container.textContent).not.toContain("想加入房间");
    expect([...container.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);

    await act(async () => buttonIn(cardContaining("申请接入助手"), "拒绝").click());
    await flushQueries();
    expect(denyRedemption).toHaveBeenCalledWith("room-b", "join-2");
    expect(container.textContent).toContain("已拒绝申请");
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有需要你处理的审批");
  });

  it("shows approve loading immediately and ignores repeated clicks on the same request", async () => {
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
    const approve = buttonIn(card, "同意");
    await act(async () => {
      approve.click();
      approve.click();
      approve.click();
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(approveRedemption).toHaveBeenCalledTimes(1);
    expect(buttonIn(card, "同意").disabled).toBe(true);
    expect(buttonIn(card, "同意").getAttribute("aria-busy")).toBe("true");
    expect(card.querySelector(".ui-spinner")).not.toBeNull();

    releaseDecision();
    await flushQueries();
    expect(container.textContent).toContain("已同意加入");
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有需要你处理的审批");
  });

  it("shows reject loading and a plain-language rejection result", async () => {
    rowsByRoom.set("room-a", [redemption({ id: "reject-slow", token: "invite-reject" })]);
    let releaseDecision!: () => void;
    const decisionGate = new Promise<void>((resolve) => {
      releaseDecision = resolve;
    });
    vi.mocked(denyRedemption).mockImplementationOnce(async (roomId, redemptionId) => {
      await decisionGate;
      const rows = rowsByRoom.get(roomId) ?? [];
      const row = rows.find((item) => item.id === redemptionId);
      rowsByRoom.set(roomId, rows.filter((item) => item.id !== redemptionId));
      return { ...redemption(), ...row, id: redemptionId, status: "denied" };
    });
    await renderApp();

    const card = cardContaining("想加入房间");
    const reject = buttonIn(card, "拒绝");
    await act(async () => {
      reject.click();
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(denyRedemption).toHaveBeenCalledTimes(1);
    expect(buttonIn(card, "拒绝").disabled).toBe(true);
    expect(buttonIn(card, "拒绝").getAttribute("aria-busy")).toBe("true");
    expect(card.querySelector(".ui-spinner")).not.toBeNull();

    releaseDecision();
    await flushQueries();
    expect(container.textContent).toContain("已拒绝申请");
    await flushDecisionExit();
    expect(container.textContent).toContain("目前没有需要你处理的审批");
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
  });

  it("keeps the empty state on /approvals with a clear way back to rooms", async () => {
    await renderApp();

    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
    expect(container.textContent).toContain("目前没有需要你处理的审批");
    const back = [...container.querySelectorAll<HTMLAnchorElement>("a")]
      .find((link) => link.textContent?.trim() === "回到房间");
    expect(back?.getAttribute("href")).toBe("/home");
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
    vi.mocked(fetchRooms).mockRejectedValue(new Error("network failed"));
    await renderApp();

    expect(container.textContent).toContain("暂时没能读取审批列表");
    expect(container.textContent).toContain("检查网络连接后再试");
    const reload = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "重新加载");
    expect(reload).toBeDefined();
    vi.mocked(fetchRooms).mockResolvedValue(rooms);
    await act(async () => reload?.click());
    await flushQueries(3);
    expect(container.textContent).toContain("目前没有需要你处理的审批");
  });
});
