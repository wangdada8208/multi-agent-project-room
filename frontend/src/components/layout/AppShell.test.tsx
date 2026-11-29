// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchRooms } from "../../lib/api";
import { listRoomRedemptions } from "../../lib/localHelper";
import { useAuthStore } from "../../stores/authStore";
import type { Room } from "../../types/chat";
import { AppShell } from "./AppShell";

vi.mock("../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/api")>(),
  fetchRooms: vi.fn(),
}));

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  listRoomRedemptions: vi.fn(),
}));

const room: Room = {
  id: "room-1",
  name: "产品讨论",
  description: "",
  created_by: "user-1",
  created_at: "2026-11-28T00:00:00Z",
};

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
}

describe("AppShell approvals navigation", () => {
  let host: HTMLDivElement;
  let root: Root;
  let queryClient: QueryClient;
  let undoSession: ReturnType<typeof useAuthStore.getState>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    undoSession = useAuthStore.getState();
    useAuthStore.setState({
      user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
      token: "test-token",
      displayName: "房主",
      userType: "human",
      isAuthenticated: true,
    });
    vi.mocked(fetchRooms).mockReset().mockResolvedValue([room]);
    vi.mocked(listRoomRedemptions).mockReset().mockResolvedValue([]);
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    queryClient.clear();
    host.remove();
    useAuthStore.setState(undoSession);
    localStorage.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function renderShell() {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/home"]}>
            <AppShell><div>内容</div></AppShell>
            <LocationProbe />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    for (let index = 0; index < 3; index += 1) {
      await act(async () => {
        await Promise.resolve();
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
  }

  it("links desktop and mobile approvals entries directly to /approvals", async () => {
    await renderShell();

    const desktopNav = host.querySelector(".app-rail__nav");
    const desktop = [...(desktopNav?.querySelectorAll<HTMLAnchorElement>("a") ?? [])]
      .find((link) => link.textContent?.includes("待审批"));
    expect(desktop?.getAttribute("href")).toBe("/approvals");

    const mobile = host.querySelector(".app-mobile-tabs");
    expect(mobile?.children).toHaveLength(4);
    const mobileLink = [...(mobile?.querySelectorAll<HTMLAnchorElement>("a") ?? [])]
      .find((link) => link.textContent?.includes("待审批"));
    expect(mobileLink?.getAttribute("href")).toBe("/approvals");

    await act(async () => mobileLink?.click());
    expect(host.querySelector('[data-testid="location"]')?.textContent).toBe("/approvals");
  });

  it("shows the same pending count in desktop and mobile badges", async () => {
    vi.mocked(listRoomRedemptions).mockResolvedValue([{
      id: "join-1",
      token: "invite-1",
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
    }]);
    await renderShell();

    expect([...host.querySelectorAll(".app-nav-badge")].map((badge) => badge.textContent)).toEqual(["1", "1"]);
  });
});
