import { describe, expect, it, vi } from "vitest";
import { listDetectedAssistants } from "../../lib/localHelper";

describe("detected assistant cold-scan join entries", () => {
  it("waits long enough for a cold first scan instead of losing the one-click entries", async () => {
    vi.useFakeTimers();
    try {
      const fetcher = vi.fn<typeof fetch>().mockImplementation((_input, init) => new Promise<Response>((resolve, reject) => {
        const timer = setTimeout(() => resolve(Response.json({
          detected_assistants: [{ key: "codex", detected: true }],
        })), 2200);
        init?.signal?.addEventListener("abort", () => {
          clearTimeout(timer);
          reject(new DOMException("aborted", "AbortError"));
        });
      }));

      const promise = listDetectedAssistants(fetcher);
      await vi.advanceTimersByTimeAsync(2200);

      await expect(promise).resolves.toEqual([expect.objectContaining({ key: "codex" })]);
    } finally {
      vi.useRealTimers();
    }
  });
});
