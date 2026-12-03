import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchRooms, getHomeSummary } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("room pagination", () => {
  it("keeps all rooms visible to existing room list callers", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ rooms: [{ id: "r1" }], has_more: true, next_cursor: "a/b" }))
      .mockResolvedValueOnce(Response.json({ rooms: [{ id: "r2" }], has_more: false }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchRooms()).resolves.toEqual([{ id: "r1" }, { id: "r2" }]);
    expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/rooms?cursor=a%2Fb", expect.anything());
  });

  it("combines room summaries and counts across pages", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({
        rooms: [{ id: "r1" }],
        room_summaries: { r1: { room_id: "r1" } },
        work_state_summary: { working: 2, blocked: 0, needs_review: 1 },
        has_more: true,
        next_cursor: "page-two",
      }))
      .mockResolvedValueOnce(Response.json({
        rooms: [{ id: "r2" }],
        room_summaries: { r2: { room_id: "r2" } },
        work_state_summary: { working: 3, blocked: 1, needs_review: 0 },
      }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(getHomeSummary()).resolves.toEqual({
      rooms: [{ id: "r1" }, { id: "r2" }],
      room_summaries: { r1: { room_id: "r1" }, r2: { room_id: "r2" } },
      work_state_summary: { working: 5, blocked: 1, needs_review: 1 },
    });
    expect(fetchMock).toHaveBeenLastCalledWith("/api/v1/home-summary?cursor=page-two", expect.anything());
  });
});
