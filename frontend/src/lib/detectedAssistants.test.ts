import { describe, expect, it, vi } from "vitest";
import { HELPER_ORIGIN, listDetectedAssistants } from "./localHelper";
import { parseDetectedAssistants } from "./detectedAssistants";

describe("parseDetectedAssistants", () => {
  it("normalizes multiple detected products into canonical join entries", () => {
    const parsed = parseDetectedAssistants({
      detected_assistants: [
        { key: "claude_code", display_name: "Claude Code", detected: true },
        { key: "cursor", detected: true },
        { key: "opencode", detected: true },
        { key: "gemini-cli", detected: false },
      ],
    });

    expect(parsed.map((item) => item.key)).toEqual(["claude-code", "cursor-agent", "opencode"]);
    expect(parsed.map((item) => item.displayName)).toEqual(["Claude Code", "Cursor", "OpenCode"]);
    expect(parsed.every((item) => item.description.length > 0)).toBe(true);
  });


  it("accepts the Wave 17A fixed public shape and only renders detected entries", () => {
    const parsed = parseDetectedAssistants({
      detected_count: 2,
      detected_assistants: [
        { id: "claude-code", label: "Claude Code", detected: true, commandName: "claude", engine: "claude-code", summary: "已在这台电脑找到 Claude Code，可以一键加入房间。" },
        { id: "codex", label: "Codex", detected: false, commandName: null, engine: "codex", summary: "没有在这台电脑找到 Codex。" },
        { id: "cursor-agent", label: "Cursor", detected: true, commandName: "cursor-agent", engine: "cli-agent", summary: "已在这台电脑找到 Cursor，可以一键加入房间。" },
      ],
    });

    expect(parsed.map((item) => item.key)).toEqual(["claude-code", "cursor-agent"]);
    expect(parsed.map((item) => item.displayName)).toEqual(["Claude Code", "Cursor"]);
  });

  it("supports object-map responses and deduplicates aliases", () => {
    const parsed = parseDetectedAssistants({
      detected_assistants: {
        "Claude Code": { detected: true },
        codex: true,
        devin: { installed: true },
        cursor: false,
      },
    });

    expect(parsed.map((item) => item.key)).toEqual(["claude-code", "codex", "devin"]);
  });

  it("returns an empty list for zero detections", () => {
    expect(parseDetectedAssistants({ detected_assistants: [] })).toEqual([]);
    expect(parseDetectedAssistants({ detected_assistants: [{ key: "codex", detected: false }] })).toEqual([]);
  });

  it("returns an empty list for legacy responses without the field", () => {
    expect(parseDetectedAssistants({ app: "mapr-helper", version: "0.1.0", paired: true })).toEqual([]);
    expect(parseDetectedAssistants(null)).toEqual([]);
  });
});

describe("listDetectedAssistants", () => {
  it("reads the status field first and keeps the result dependency-free", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({
      detected_assistants: [{ key: "codex", detected: true }],
    }));

    await expect(listDetectedAssistants(fetcher)).resolves.toEqual([
      expect.objectContaining({ key: "codex", displayName: "Codex" }),
    ]);
    expect(fetcher).toHaveBeenCalledExactlyOnceWith(`${HELPER_ORIGIN}/api/detected-assistants`, expect.any(Object));
  });

  it("falls back to the status response when the dedicated endpoint has no field", async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ app: "mapr-helper" }))
      .mockResolvedValueOnce(Response.json({ detected_assistants: [{ key: "devin", detected: true }] }));

    await expect(listDetectedAssistants(fetcher)).resolves.toEqual([
      expect.objectContaining({ key: "devin", displayName: "Devin" }),
    ]);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });


  it("treats an all-false dedicated response as a valid zero-detection result", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({
      detected_count: 0,
      detected_assistants: [{ id: "codex", label: "Codex", detected: false, commandName: null }],
    }));

    await expect(listDetectedAssistants(fetcher)).resolves.toEqual([]);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("silently degrades for legacy 404s and network failures", async () => {
    const notFound = vi.fn<typeof fetch>().mockResolvedValue(new Response("not found", { status: 404 }));
    await expect(listDetectedAssistants(notFound)).resolves.toEqual([]);

    const offline = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(listDetectedAssistants(offline)).resolves.toEqual([]);
  });
});
