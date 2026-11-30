// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { redemptionsKey, roomPermissionsKey, roomSeatsKey, roomTasksKey, useRoomData } from "./useRoomData";
import { seatWorkStatesKey } from "./useSeatWorkStates";

type RoomData = ReturnType<typeof useRoomData>;
let latest: RoomData;
let client: QueryClient;
let host: HTMLDivElement;
let root: Root;

function Probe({ roomId = "room-1" }: { roomId?: string }) {
  latest = useRoomData(roomId, "user-1", true);
  return null;
}

async function flush(times = 8) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

function bootstrapPayload(roomId = "room-1") {
  return {
    room: {
      id: roomId,
      name: "聚合房间",
      description: null,
      created_by: "user-1",
      is_active: true,
      transport: "xmtp",
      xmtp_group_id: "group-1",
      settings_version: 0,
      created_at: "2026-01-01T00:00:00Z",
    },
    my_role: "owner",
    permissions: [{
      id: "perm-1", room_id: roomId, user_id: "user-1", role: "owner", invited_by: "user-1",
      xmtp_address: "0xabc", created_at: "2026-01-01T00:00:00Z", username: "owner",
      display_name: "主人", avatar_url: null, user_type: "human",
    }],
    seats: [{
      seat_id: "seat-1", room_id: roomId, agent_user_id: "agent-1", agent_display_name: "助手",
      owner_user_id: "user-1", kind: "claude-code", trust_tier: "local-cli", xmtp_address: "0xdef",
      group_status: "added", source: "helper", paused_at: null,
    }],
    work_states: [{ seat_id: "seat-1", work_state: "working", updated_at: "2026-01-01T00:01:00Z" }],
    pending_redemptions: [{
      id: "redemption-1", redemption_id: "redemption-1", token: "token-1", kind: "human", status: "pending",
      redeemer_user_id: "user-2", redeemer_address: null, agent_user_id: null, seat_id: null,
      approved_scopes: null, decided_by: null, decided_at: null, deny_reason: null,
      expires_at: null, created_at: "2026-01-01T00:02:00Z", redeemer_display_name: "申请者", redeemer_username: "applicant",
    }],
    tasks: [{
      id: "task-1", context_id: null, source_agent: "hub", target_agent: null, query: "整理",
      status: "completed", result: null, room_id: roomId, source_message_id: null, approval_id: null,
      event_seq: 3, created_at: "2026-01-01T00:03:00Z", completed_at: null,
    }],
  };
}

function requestedPaths(fetcher: ReturnType<typeof vi.fn>): string[] {
  return fetcher.mock.calls.map(([input]) => String(input));
}

describe("useRoomData bootstrap", () => {
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    client.clear();
    host.remove();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("uses one bootstrap request and hydrates every first-screen room cache without child fanout", async () => {
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/v1/rooms/room-1/bootstrap") return Response.json(bootstrapPayload());
      return Response.json({ detail: "unexpected" }, { status: 500 });
    });
    vi.stubGlobal("fetch", fetcher);

    act(() => root.render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>));
    await flush();

    expect(latest.roomQuery.data?.name).toBe("聚合房间");
    expect(latest.myRoomRole).toBe("owner");
    expect(requestedPaths(fetcher)).toEqual(["/api/v1/rooms/room-1/bootstrap"]);
    expect(client.getQueryData(roomPermissionsKey("room-1"))).toEqual({ members: bootstrapPayload().permissions });
    expect(client.getQueryData(roomSeatsKey("room-1"))).toEqual(bootstrapPayload().seats);
    expect(client.getQueryData(seatWorkStatesKey("room-1"))).toEqual([
      { seatId: "seat-1", workState: "working", updatedAt: "2026-01-01T00:01:00Z" },
    ]);
    expect(client.getQueryData([...redemptionsKey("room-1"), "pending"])).toEqual(bootstrapPayload().pending_redemptions);
    expect(client.getQueryData(roomTasksKey("room-1"))).toEqual([expect.objectContaining({ id: "task-1", event_seq: 3 })]);
  });

  it("waits for a stale bootstrap refresh instead of letting stale child queries fan out", async () => {
    const payload = bootstrapPayload();
    const staleTime = Date.now() - 10_000;
    client.setQueryData(["rooms", "room-1", "bootstrap"], payload, { updatedAt: staleTime });
    client.setQueryData(["rooms", "room-1"], payload.room, { updatedAt: staleTime });
    client.setQueryData(roomPermissionsKey("room-1"), { members: payload.permissions }, { updatedAt: staleTime });
    client.setQueryData(roomSeatsKey("room-1"), payload.seats, { updatedAt: staleTime });
    client.setQueryData(seatWorkStatesKey("room-1"), [], { updatedAt: staleTime });
    client.setQueryData([...redemptionsKey("room-1"), "pending"], [], { updatedAt: staleTime });
    let resolveBootstrap: ((value: Response) => void) | undefined;
    const fetcher = vi.fn((input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/v1/rooms/room-1/bootstrap") {
        return new Promise<Response>((resolve) => { resolveBootstrap = resolve; });
      }
      return Promise.resolve(Response.json({ detail: "unexpected child fanout" }, { status: 500 }));
    });
    vi.stubGlobal("fetch", fetcher);

    act(() => root.render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>));
    await flush(2);
    expect(requestedPaths(fetcher)).toEqual(["/api/v1/rooms/room-1/bootstrap"]);

    resolveBootstrap?.(Response.json(payload));
    await flush();
    expect(requestedPaths(fetcher)).toEqual(["/api/v1/rooms/room-1/bootstrap"]);
    expect(latest.roomQuery.data?.name).toBe("聚合房间");
  });

  it("falls back to the legacy room endpoints when bootstrap returns 404", async () => {
    const room = { id: "room-1", name: "旧接口房间", description: "", created_at: "2026-01-01T00:00:00Z", transport: "hub" };
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/v1/rooms/room-1/bootstrap") return Response.json({ detail: "missing" }, { status: 404 });
      if (path === "/api/v1/rooms/room-1") return Response.json({ room });
      if (path === "/api/v1/rooms/room-1/permissions") {
        return Response.json({ members: [{ user_id: "user-1", role: "owner", username: "owner", display_name: "主人", avatar_url: null, user_type: "human" }] });
      }
      if (path === "/api/v1/rooms/room-1/seats") return Response.json([]);
      return Response.json({ detail: "unexpected" }, { status: 500 });
    });
    vi.stubGlobal("fetch", fetcher);

    act(() => root.render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>));
    await flush();

    expect(latest.roomQuery.data?.name).toBe("旧接口房间");
    expect(latest.myRoomRole).toBe("owner");
    expect(requestedPaths(fetcher)).toEqual(expect.arrayContaining([
      "/api/v1/rooms/room-1/bootstrap",
      "/api/v1/rooms/room-1",
      "/api/v1/rooms/room-1/permissions",
      "/api/v1/rooms/room-1/seats",
    ]));
  });
});
