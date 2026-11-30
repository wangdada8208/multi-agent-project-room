// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAnalytics } from "./useAnalytics";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("../lib/api", () => ({
  apiFetch: mocks.apiFetch,
}));

type Track = (eventType: string, roomId?: string, metadata?: Record<string, unknown>) => Promise<void>;

function mountTrack() {
  let track!: Track;
  function Probe() {
    track = useAnalytics().track;
    return null;
  }
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root: Root = createRoot(host);
  act(() => root.render(<Probe />));
  return {
    track: () => track,
    unmount: () => {
      act(() => root.unmount());
      host.remove();
    },
  };
}

describe("useAnalytics", () => {
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    mocks.apiFetch.mockReset();
    mocks.apiFetch.mockResolvedValue(Response.json({ ok: true }));
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("sends an identical event only once inside the StrictMode remount window", async () => {
    const { track, unmount } = mountTrack();
    try {
      await act(async () => {
        await Promise.all([
          track()("room_enter", "room-strict"),
          track()("room_enter", "room-strict"),
        ]);
      });

      expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
      expect(mocks.apiFetch).toHaveBeenCalledWith("/api/v1/analytics/track", expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ event_type: "room_enter", room_id: "room-strict", metadata: undefined }),
      }));
    } finally {
      unmount();
    }
  });

  it("does not drop different events or different metadata in the same window", async () => {
    const { track, unmount } = mountTrack();
    try {
      await act(async () => {
        await Promise.all([
          track()("room_enter", "room-different"),
          track()("message_send", "room-different"),
          track()("room_enter", "room-different", { source: "keyboard" }),
        ]);
      });

      expect(mocks.apiFetch).toHaveBeenCalledTimes(3);
    } finally {
      unmount();
    }
  });

  it("accepts the same event again after the short dedupe window", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
    const { track, unmount } = mountTrack();
    try {
      await act(async () => track()("room_enter", "room-repeat"));
      await act(async () => {
        vi.advanceTimersByTime(499);
        await track()("room_enter", "room-repeat");
      });
      expect(mocks.apiFetch).toHaveBeenCalledTimes(1);

      await act(async () => {
        vi.advanceTimersByTime(2);
        await track()("room_enter", "room-repeat");
      });
      expect(mocks.apiFetch).toHaveBeenCalledTimes(2);
    } finally {
      unmount();
    }
  });
});
