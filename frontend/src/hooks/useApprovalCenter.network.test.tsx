// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApprovalsPage } from "../pages/ApprovalsPage";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";

function ownedRoom(index: number): Room & { is_active: boolean } {
  return {
    id: `room-${index}`,
    name: `审批房间 ${index}`,
    description: "",
    created_by: "user-1",
    is_active: true,
    created_at: "2026-11-28T00:00:00Z",
    transport: "xmtp",
    xmtp_group_id: null,
    settings_version: 0,
  };
}

function pendingRedemption(roomId: string, index: number) {
  return {
    id: `join-${roomId}`,
    redemption_id: `join-${roomId}`,
    token: `invite-${roomId}`,
    kind: "human",
    status: "pending",
    redeemer_user_id: `applicant-${index}`,
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-28T12:00:00Z",
    room_id: roomId,
    redeemer_display_name: `申请人 ${index}`,
    redeemer_username: `applicant_${index}`,
  };
}

function requestPath(input: RequestInfo | URL): string {
  const raw = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  const url = new URL(raw, "http://localhost");
  return `${url.pathname}${url.search}`;
}

describe("useApprovalCenter network shape", () => {
  let container: HTMLDivElement;
  let root: Root;
  let queryClient: QueryClient;
  let undoSession: ReturnType<typeof useAuthStore.getState>;
  let fetchMock: ReturnType<typeof vi.fn>;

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

  async function flushQueries(times = 10) {
    for (let index = 0; index < times; index += 1) {
      await act(async () => {
        await Promise.resolve();
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
  }

  async function renderApprovals() {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/approvals"]}>
            <ApprovalsPage />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await flushQueries();
  }

  function fetchPaths(): string[] {
    return fetchMock.mock.calls.map(([input]) => requestPath(input as RequestInfo | URL));
  }

  it("loads eight owner rooms through exactly one global approvals request", async () => {
    const rooms = Array.from({ length: 8 }, (_, index) => ownedRoom(index));
    const redemptions = rooms.map((room, index) => pendingRedemption(room.id, index));
    fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (requestPath(input) !== "/api/v1/approvals") {
        throw new Error(`unexpected legacy fanout request: ${requestPath(input)}`);
      }
      return Response.json({ rooms, redemptions, count: redemptions.length });
    });
    vi.stubGlobal("fetch", fetchMock);

    await renderApprovals();

    expect(container.textContent).toContain("审批房间 7");
    expect(container.textContent).toContain("8 条待处理");
    const paths = fetchPaths();
    expect(paths.filter((path) => path === "/api/v1/approvals")).toHaveLength(1);
    expect(paths.filter((path) => path === "/api/v1/rooms")).toHaveLength(0);
    expect(paths.filter((path) => /^\/api\/v1\/rooms\/[^/]+\/redemptions/.test(path))).toHaveLength(0);
  });

  it("uses the legacy room fanout only after the global endpoint returns 404", async () => {
    const rooms = Array.from({ length: 8 }, (_, index) => ownedRoom(index));
    const redemptionsByRoom = new Map(rooms.map((room, index) => [room.id, [pendingRedemption(room.id, index)]]));
    fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = requestPath(input);
      if (path === "/api/v1/approvals") {
        return new Response(JSON.stringify({ detail: "Not Found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (path === "/api/v1/rooms") return Response.json({ rooms });
      const match = /^\/api\/v1\/rooms\/([^/]+)\/redemptions\?status=pending$/.exec(path);
      if (match) return Response.json({ redemptions: redemptionsByRoom.get(match[1]) ?? [] });
      throw new Error(`unexpected request: ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    await renderApprovals();

    expect(container.textContent).toContain("审批房间 7");
    expect(container.textContent).toContain("8 条待处理");
    const paths = fetchPaths();
    expect(paths.filter((path) => path === "/api/v1/approvals")).toHaveLength(1);
    expect(paths.filter((path) => path === "/api/v1/rooms")).toHaveLength(1);
    expect(paths.filter((path) => /^\/api\/v1\/rooms\/[^/]+\/redemptions/.test(path))).toHaveLength(8);
  });
});
