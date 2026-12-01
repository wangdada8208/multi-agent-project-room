// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createRoom, fetchRooms, getHomeSummary, type HomeSummaryRoom } from "../../lib/api";
import type { Room } from "../../types/chat";
import { resolveTargetRoomSelection, useTargetRoom } from "./useTargetRoom";

vi.mock("../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/api")>(),
  createRoom: vi.fn(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;
let latest: ReturnType<typeof useTargetRoom> | undefined;

function Harness() {
  latest = useTargetRoom({});
  return null;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.mocked(fetchRooms).mockResolvedValue([]);
  vi.mocked(getHomeSummary).mockResolvedValue({ rooms: [], room_summaries: {}, work_state_summary: { working: 0, blocked: 0, needs_review: 0 } });
  queryClient = new QueryClient();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  container.remove();
  latest = undefined;
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("invalidates home-summary after creating a target room", async () => {
  const created: Room = { id: "room-new", name: "新房间", description: "", created_at: "" };
  const summaryRows: HomeSummaryRoom[] = [];
  vi.mocked(getHomeSummary).mockImplementation(async () => ({
    rooms: summaryRows,
    room_summaries: {},
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  }));
  vi.mocked(createRoom).mockImplementation(async () => {
    summaryRows.unshift({
      id: created.id,
      name: created.name,
      description: null,
      created_by: null,
      is_active: true,
      transport: "xmtp",
      xmtp_group_id: null,
      settings_version: 0,
      created_at: null,
    });
    return created;
  });
  queryClient.setQueryData(["home-summary"], { rooms: [], room_summaries: {} });
  await act(async () => root.render(
    <QueryClientProvider client={queryClient}>
      <Harness />
    </QueryClientProvider>,
  ));
  await act(async () => vi.advanceTimersByTimeAsync(1));

  await act(async () => {
    await latest?.create.mutateAsync("新房间");
  });
  await act(async () => vi.advanceTimersByTimeAsync(1));

  expect(queryClient.getQueryData(["rooms"])).toEqual([created]);
  expect((queryClient.getQueryData(["home-summary"]) as { rooms: Array<{ id: string }> }).rooms[0]?.id).toBe("room-new");
  expect(vi.mocked(getHomeSummary).mock.calls.length).toBeGreaterThan(0);
  expect(latest?.roomId).toBe("room-new");
});


it("reuses cached home-summary rooms instead of fetching the rooms list again", async () => {
  const cached: Room = { id: "room-cached", name: "缓存房间", description: "", created_at: "" };
  const summary = {
    rooms: [{
      id: cached.id,
      name: cached.name,
      description: null,
      created_by: null,
      is_active: true,
      transport: "xmtp",
      xmtp_group_id: null,
      settings_version: 0,
      created_at: null,
    }],
    room_summaries: {},
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
  vi.mocked(getHomeSummary).mockResolvedValue(summary);
  queryClient.setQueryData(["home-summary"], summary);
  await act(async () => root.render(
    <QueryClientProvider client={queryClient}>
      <Harness />
    </QueryClientProvider>,
  ));
  await act(async () => vi.advanceTimersByTimeAsync(1));

  expect(latest?.rooms.map((room) => room.id)).toEqual(["room-cached"]);
  expect(latest?.roomId).toBe("room-cached");
  expect(latest?.roomsLoaded).toBe(true);
  expect(fetchRooms).not.toHaveBeenCalled();
});

it("falls back to the rooms list when home-summary is absent on an older Hub", async () => {
  const legacy: Room = { id: "room-legacy", name: "旧服务房间", description: "", created_at: "" };
  vi.mocked(getHomeSummary).mockResolvedValue(null);
  vi.mocked(fetchRooms).mockResolvedValue([legacy]);
  await act(async () => root.render(
    <QueryClientProvider client={queryClient}>
      <Harness />
    </QueryClientProvider>,
  ));
  await act(async () => vi.advanceTimersByTimeAsync(1));

  expect(fetchRooms).toHaveBeenCalledTimes(1);
  expect(latest?.rooms).toEqual([legacy]);
  expect(latest?.roomId).toBe("room-legacy");
  expect(latest?.roomsLoaded).toBe(true);
});

it("locks the target-room branch matrix: loading, empty, explicit selection, exactly-one auto-selection and multi-room choice", () => {
  const one = [{ id: "room-one" }];
  const many = [{ id: "room-one" }, { id: "room-two" }];

  expect(resolveTargetRoomSelection({ requestedRoomId: "room-one", rooms: many, roomsLoaded: true }))
    .toEqual({ kind: "selected", roomId: "room-one", automatic: false });
  expect(resolveTargetRoomSelection({ rooms: many, roomsLoaded: false })).toEqual({ kind: "loading" });
  expect(resolveTargetRoomSelection({ rooms: [], roomsLoaded: true })).toEqual({ kind: "empty" });
  expect(resolveTargetRoomSelection({ rooms: one, roomsLoaded: true }))
    .toEqual({ kind: "selected", roomId: "room-one", automatic: true });
  expect(resolveTargetRoomSelection({ rooms: many, roomsLoaded: true })).toEqual({ kind: "needs-selection" });
  expect(resolveTargetRoomSelection({ requestedRoomId: "missing", rooms: many, roomsLoaded: true })).toEqual({ kind: "needs-selection" });
});
