// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HomeSummaryResponse } from "../lib/api";
import { useWorkspaceAttention } from "./useWorkspaceAttention";

function payload(workState: "idle" | "working" | "blocked" | "needs_review"): HomeSummaryResponse {
  return {
    rooms: [{
      id: "room-1",
      name: "产品发布",
      description: null,
      created_by: "owner-1",
      is_active: true,
      transport: "xmtp",
      xmtp_group_id: "group-1",
      settings_version: 0,
      created_at: "2026-11-30T10:00:00Z",
    }],
    room_summaries: {
      "room-1": {
        room_id: "room-1",
        role: "owner",
        human_member_count: 1,
        seats: [],
        seat_count: 0,
        total_seat_count: 0,
        seat_status_counts: { pending: 0, added: 0, removed: 0 },
        paused_seat_count: 0,
        work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
        workStates: [{ seatId: "seat-1", workState, updatedAt: "2026-11-30T11:00:00Z" }],
        pending_redemption_count: 0,
        pending_redemptions: [],
        activity_summary: { room_id: "room-1", items: [], count: 0 },
      },
    },
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function Probe() {
  const attention = useWorkspaceAttention();
  const status = attention.byRoomId.get("room-1");
  return <output data-testid="probe">{`${attention.items.length}:${status?.kind ?? "missing"}:${status?.label ?? "clean"}`}</output>;
}

describe("useWorkspaceAttention", () => {
  let host: HTMLDivElement;
  let root: Root;
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    queryClient.clear();
    host.remove();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  async function renderProbe() {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <Probe />
        </QueryClientProvider>,
      );
    });
  }

  it("reads only the existing home-summary cache and never starts a fetch", async () => {
    const fetcher = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetcher);

    await renderProbe();

    expect(host.querySelector('[data-testid="probe"]')?.textContent).toBe("0:missing:clean");
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("subscribes to cache updates without another request", async () => {
    queryClient.setQueryData(["home-summary"], payload("blocked"));
    await renderProbe();
    expect(host.querySelector('[data-testid="probe"]')?.textContent).toBe("1:blocked:卡住了");

    await act(async () => {
      queryClient.setQueryData(["home-summary"], payload("idle"));
    });

    expect(host.querySelector('[data-testid="probe"]')?.textContent).toBe("0:idle:clean");
  });

  it("treats malformed cache data as no attention instead of throwing", async () => {
    queryClient.setQueryData(["home-summary"], {});
    await renderProbe();

    expect(host.querySelector('[data-testid="probe"]')?.textContent).toBe("0:missing:clean");
  });
});
