import { describe, expect, it } from "vitest";
import { excerptAroundMatch, splitTextMatches } from "./textHighlight";

describe("textHighlight fixed-seed matching", () => {
  it("splits repeated case-insensitive matches without regex semantics", () => {
    expect(splitTextMatches("Alpha needle beta NEEDLE alpha needle", "needle")).toEqual([
      { text: "Alpha ", match: false },
      { text: "needle", match: true },
      { text: " beta ", match: false },
      { text: "NEEDLE", match: true },
      { text: " alpha ", match: false },
      { text: "needle", match: true },
    ]);
    expect(splitTextMatches("a+b a+b", "a+b").filter((part) => part.match)).toHaveLength(2);
  });

  it("keeps unmatched and blank-query text unchanged", () => {
    expect(splitTextMatches("plain message", "missing")).toEqual([{ text: "plain message", match: false }]);
    expect(splitTextMatches("plain message", "  ")).toEqual([{ text: "plain message", match: false }]);
  });

  it("centers a deterministic excerpt on the first match and collapses whitespace", () => {
    const text = `${"前".repeat(80)}\n目标词${"后".repeat(100)}`;
    const excerpt = excerptAroundMatch(text, "目标词", 80);
    expect(excerpt).toContain("目标词");
    expect(excerpt.startsWith("…")).toBe(true);
    expect(excerpt.endsWith("…")).toBe(true);
    expect(excerpt).not.toContain("\n");
  });
});
