import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchSeatWorkStateSummary,
  listSeatWorkStates,
  setSeatWorkState,
} from "./seatWorkStates";

const fetcher = vi.fn<typeof fetch>();

afterEach(() => {
  fetcher.mockReset();
  vi.unstubAllGlobals();
});

describe("seat work-state API boundary", () => {
  it("reads the cross-room summary and converts wire names to the frontend model", async () => {
    fetcher.mockResolvedValue(Response.json({ working: 2, blocked: 1, needs_review: 3 }));
    vi.stubGlobal("fetch", fetcher);

    await expect(fetchSeatWorkStateSummary()).resolves.toEqual({ working: 2, blocked: 1, needsReview: 3 });
    expect(fetcher).toHaveBeenCalledWith("/api/v1/seat-work-states/summary", expect.objectContaining({ cache: "no-store" }));
  });

  it("quietly degrades summary and room states to zero when the API is absent or malformed", async () => {
    fetcher.mockResolvedValueOnce(new Response("not found", { status: 404 }));
    vi.stubGlobal("fetch", fetcher);
    await expect(fetchSeatWorkStateSummary()).resolves.toEqual({ working: 0, blocked: 0, needsReview: 0 });

    fetcher.mockReset();
    fetcher.mockResolvedValueOnce(Response.json({ unexpected: true }));
    vi.stubGlobal("fetch", fetcher);
    await expect(listSeatWorkStates("room 1")).resolves.toEqual([]);
  });

  it("reads room seat states and posts exactly the four-state enum body", async () => {
    fetcher
      .mockResolvedValueOnce(Response.json([
        { seat_id: "seat-1", work_state: "needs_review", updated_at: "2026-11-29T10:00:00Z" },
        { seat_id: "seat-2", work_state: "idle", updated_at: null },
      ]))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetcher);

    await expect(listSeatWorkStates("room 1")).resolves.toEqual([
      { seatId: "seat-1", workState: "needs_review", updatedAt: "2026-11-29T10:00:00Z" },
      { seatId: "seat-2", workState: "idle", updatedAt: null },
    ]);
    await setSeatWorkState("room 1", "seat 1", "idle");

    expect(fetcher).toHaveBeenNthCalledWith(1, "/api/v1/rooms/room%201/seat-work-states", expect.objectContaining({ cache: "no-store" }));
    expect(fetcher).toHaveBeenNthCalledWith(2, "/api/v1/rooms/room%201/seats/seat%201/work-state", expect.objectContaining({ method: "POST" }));
    const body = fetcher.mock.calls[1][1]?.body;
    expect(JSON.parse(String(body))).toEqual({ work_state: "idle" });
    expect(Object.keys(JSON.parse(String(body)))).toEqual(["work_state"]);
  });
});
