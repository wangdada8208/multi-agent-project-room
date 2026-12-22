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

  it("handles empty, prototype-like, and Unicode room ids deterministically", () => {
    for (const id of ["", "__proto__", "constructor", "toString", "hasOwnProperty", "房间-测试-🚀"]) {
      const first = railHue(id);
      expect(first).toBeGreaterThanOrEqual(0);
      expect(first).toBeLessThan(7);
      expect(railHue(id)).toBe(first);
    }
  });

  it("covers all 7 buckets across 200 rooms with stable variance", () => {
    const counts = new Array(7).fill(0);
    for (let i = 0; i < 200; i += 1) {
      counts[railHue(`parlor-room-${i}`)] += 1;
    }
    for (const count of counts) {
      expect(count).toBeGreaterThan(10);
    }
  });

  it("handles combining accents, leading newlines, and numeric titles", () => {
    expect(railInitial("\t\n  e\u0301clair")).toBe("E\u0301");
    expect(railInitial("42号发布室")).toBe("4");
    expect(railInitial("x")).toBe("X");
    expect(railInitial("")).toBe("");
  });
});
