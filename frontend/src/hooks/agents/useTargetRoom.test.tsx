// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createRoom, fetchRooms } from "../../lib/api";
import type { Room } from "../../types/chat";
import { useTargetRoom } from "./useTargetRoom";

vi.mock("../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/api")>(),
  createRoom: vi.fn(),
  fetchRooms: vi.fn(),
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
  vi.mocked(createRoom).mockResolvedValue(created);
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

  expect(queryClient.getQueryData(["rooms"])).toEqual([created]);
  expect(queryClient.getQueryState(["home-summary"])?.isInvalidated).toBe(true);
  expect(latest?.roomId).toBe("room-new");
});
