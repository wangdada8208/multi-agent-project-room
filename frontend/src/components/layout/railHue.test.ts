import { describe, expect, it } from "vitest";
import { railHue, railInitial } from "./railHue";

describe("room avatars", () => {
  it("assigns a stable FNV-1a bucket to each room id", () => {
    const ids = Array.from({ length: 80 }, (_, index) => `room-${index}`);
    const buckets = ids.map(railHue);
    expect(new Set(buckets)).toEqual(new Set([0, 1, 2, 3, 4, 5, 6]));
    expect(ids.map(railHue)).toEqual(buckets);
    expect(railHue("hello")).toBe(2);
  });

  it("keeps a complete first grapheme", () => {
    expect(railInitial(" 项目")).toBe("项");
    expect(railInitial("room")).toBe("R");
    expect(railInitial("👩🏽‍💻协作")).toBe("👩🏽‍💻");
    expect(railInitial(" ")).toBe("");
  });
});
