import { describe, expect, it } from "vitest";
import { HOME_STATUS_LABELS } from "../home/plainStatus";
import { railBadgeFor } from "./railBadges";

describe("side rail badges", () => {
  it.each([
    ["decide", "attention", "attention"],
    ["review", "review", "attention"],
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
});
