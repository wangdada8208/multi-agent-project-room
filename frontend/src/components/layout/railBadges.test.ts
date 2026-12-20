import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { HOME_STATUS_LABELS } from "../home/plainStatus";
import { railBadgeFor } from "./railBadges";

describe("side rail badges", () => {
  it.each([
    ["decide", "attention", "attention"],
    ["review", "review", "done"],
    ["working", "working", "working"],
    ["idle", "idle", "idle"],
  ] as const)("preserves the %s status across pin and unread combinations", (status, tone, dotKind) => {
    const check = (pinned: boolean, unread: number, expectedTone: string) => {
      expect(railBadgeFor(status, pinned, unread)).toEqual({
        pillLabel: HOME_STATUS_LABELS[status],
        tone: expectedTone,
        dotKind,
      });
    };
    check(false, 0, tone);
    check(true, 0, status === "decide" ? "attention" : "pinned");
    check(false, 2, status === "decide" ? "attention" : "unread");
    check(true, 2, status === "decide" ? "attention" : "pinned");
  });
  it.each([
    ["decide", "attention"],
    ["review", "done"],
    ["working", "working"],
    ["idle", "idle"],
  ] as const)("keeps the %s dot recognizable across seeded unread counts", (status, dotKind) => {
    fc.assert(fc.property(fc.boolean(), fc.nat(), (pinned, unread) => {
      expect(railBadgeFor(status, pinned, unread)).toMatchObject({ dotKind, pillLabel: HOME_STATUS_LABELS[status] });
    }), { seed: 181_203, numRuns: 40 });
  });

  it.each([false, true])("keeps a decision visibly urgent with pinned=%s", (pinned) => {
    expect(railBadgeFor("decide", pinned, 999)).toMatchObject({ tone: "attention", dotKind: "attention" });
  });

  it("treats negative unread counts as no unread badge", () => {
    expect(railBadgeFor("idle", false, -1).tone).toBe("idle");
    expect(railBadgeFor("working", false, -5).tone).toBe("working");
  });

  it("keeps pinned tone ahead of unread count for non-decision rooms", () => {
    expect(railBadgeFor("working", true, 12).tone).toBe("pinned");
    expect(railBadgeFor("review", true, 4).tone).toBe("pinned");
  });

  it("uses unread tone when unpinned room has unread messages", () => {
    expect(railBadgeFor("review", false, 1)).toMatchObject({ tone: "unread", dotKind: "done" });
    expect(railBadgeFor("working", false, 3)).toMatchObject({ tone: "unread", dotKind: "working" });
  });

  it("uses plain Chinese labels with zero engineering jargon", () => {
    for (const status of ["decide", "review", "working", "idle"] as const) {
      const badge = railBadgeFor(status, false, 0);
      expect(badge.pillLabel).not.toMatch(/XMTP|MCP|Webhook|Hub API|scope|0x|vault/iu);
    }
  });
});
