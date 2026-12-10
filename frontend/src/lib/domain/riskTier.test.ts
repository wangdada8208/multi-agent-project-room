import { describe, expect, it } from "vitest";
import { riskTierLabel, riskTierOf, splitBatchByRisk } from "./riskTier";

describe("riskTier", () => {
  it("maps backend levels to plain words with icon+text ready labels", () => {
    expect(riskTierOf("high")).toBe("high");
    expect(riskTierOf(undefined)).toBe("low");
    expect(riskTierLabel("high")).toContain("单独看");
    expect(riskTierLabel("low")).toContain("可批量");
    expect(riskTierLabel("medium")).toContain("等你看");
  });

  it("splits high-risk items out of a batch", () => {
    const { batchable, solo } = splitBatchByRisk([
      { id: "a", riskLevel: "low" },
      { id: "b", riskLevel: "high" },
      { id: "c", riskLevel: "medium" },
    ]);
    expect(batchable.map((i) => i.id)).toEqual(["a", "c"]);
    expect(solo.map((i) => i.id)).toEqual(["b"]);
  });
});
