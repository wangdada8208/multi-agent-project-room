// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useRoomWorkstreams } from "./useRoomWorkstreams";

const fetcher = vi.fn<typeof fetch>();
let host: HTMLDivElement;
let root: Root;
let client: QueryClient;

function payload(count = 1) {
  return {
    room_id: "room-1",
    count,
    workstreams: Array.from({ length: count }, (_, index) => ({
      seat_id: `seat-${index + 1}`,
      seat_name: `助手${index + 1}`,
      work_state: index === 0 ? "blocked" : "working",
      phase_code: index === 0 ? "blocked_input" : "editing",
      current_action: "正在整理验收清单",
      next_step: "改完先自己检查",
      blocker_hint: index === 0 ? "等你补一句范围" : null,
      artifact_ref: null,
      active_task: null,
      updated_at: "2026-12-01T11:58:00.000Z",
      collapsed_heartbeats: 1,
    })),
  };
}

function Probe({ enabled }: { enabled: boolean }) {
  const { query, workstreams } = useRoomWorkstreams("room-1", enabled);
  return <output>{`${workstreams.length}:${query.fetchStatus}:${query.data?.roomId ?? "none"}`}</output>;
}

async function flush(times = 5) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
      else await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

function render(enabled: boolean) {
  act(() => root.render(<QueryClientProvider client={client}><Probe enabled={enabled} /></QueryClientProvider>));
}

function rerender(enabled: boolean) {
  act(() => root.render(<QueryClientProvider client={client}><Probe enabled={enabled} /></QueryClientProvider>));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  fetcher.mockReset();
  vi.stubGlobal("fetch", fetcher);
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  if (vi.isFakeTimers()) vi.useRealTimers();
  act(() => root.unmount());
  client.clear();
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("does not request workstreams while the access gate is closed", async () => {
  render(false);
  await flush();

  expect(fetcher).not.toHaveBeenCalled();
  expect(host.querySelector("output")?.textContent).toBe("0:idle:none");
});

it("loads metadata once when enabled and reuses the fresh cache across gate reopening", async () => {
  fetcher.mockImplementation(async () => Response.json(payload(2)));
  render(true);
  await flush();

  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(String(fetcher.mock.calls[0]?.[0])).toBe("/api/v1/rooms/room-1/workstreams");
  expect(host.querySelector("output")?.textContent).toBe("2:idle:room-1");

  rerender(false);
  await flush();
  rerender(true);
  await flush();

  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(host.querySelector("output")?.textContent).toBe("2:idle:room-1");
});

it("polls only while enabled and stops when the gate closes", async () => {
  vi.useFakeTimers();
  fetcher.mockImplementation(async () => Response.json(payload(1)));
  render(true);
  await flush();
  expect(fetcher).toHaveBeenCalledTimes(1);

  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000);
  });
  await flush(2);
  expect(fetcher).toHaveBeenCalledTimes(2);

  rerender(false);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000);
  });
  await flush(2);
  expect(fetcher).toHaveBeenCalledTimes(2);
});
