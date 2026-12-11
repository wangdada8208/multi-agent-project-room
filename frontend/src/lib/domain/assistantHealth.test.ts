import { describe, expect, it } from "vitest";
import { assistantHealthLabel, onlineDurationLabel } from "./streamItems";

const NOW = Date.parse("2026-12-11T12:00:00Z");
const minutesAgo = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();

describe("assistantHealthLabel", () => {
  it("reports a fresh heartbeat in plain words", () => {
    expect(assistantHealthLabel({ lastActivityAt: minutesAgo(1), nowMs: NOW })).toBe("刚刚汇报过");
  });

  it("reports silence past three minutes", () => {
    expect(assistantHealthLabel({ lastActivityAt: minutesAgo(3), nowMs: NOW })).toBe("超过 3 分钟未响应");
    expect(assistantHealthLabel({ lastActivityAt: minutesAgo(42), nowMs: NOW })).toBe("超过 3 分钟未响应");
  });

  it("combines online duration with the last report", () => {
    expect(assistantHealthLabel({
      onlineSinceAt: minutesAgo(125),
      lastActivityAt: minutesAgo(0),
      nowMs: NOW,
    })).toBe("已在线 2 小时 · 刚刚汇报过");
  });

  it("returns empty when there is no trustworthy timestamp", () => {
    expect(assistantHealthLabel({ nowMs: NOW })).toBe("");
    expect(assistantHealthLabel({ lastActivityAt: "不是时间", onlineSinceAt: "", nowMs: NOW })).toBe("");
    expect(assistantHealthLabel({ lastActivityAt: minutesAgo(-5), nowMs: NOW })).toBe("");
  });

  it("formats online duration without jargon", () => {
    expect(onlineDurationLabel(minutesAgo(30), NOW)).toBe("已在线 30 分钟");
    expect(onlineDurationLabel(minutesAgo(60 * 5), NOW)).toBe("已在线 5 小时");
    expect(onlineDurationLabel(minutesAgo(60 * 24 * 3), NOW)).toBe("已在线 3 天");
    expect(onlineDurationLabel(null, NOW)).toBe("");
  });
});
