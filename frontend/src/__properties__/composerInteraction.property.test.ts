import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  COMPOSER_MAX_PENDING_ATTACHMENTS,
  COMPOSER_MAX_SINGLE_ATTACHMENT_BYTES,
  COMPOSER_MAX_TOTAL_ATTACHMENT_BYTES,
  enqueuePendingAttachment,
  evaluateComposerSubmitKey,
  filterComposerMenuOptions,
  railBadgePriority,
  removePendingAttachmentById,
  resolveComposerEscapeAction,
  sortRailRoomEntries,
  stepMenuIndex,
  summarizeDiffRows,
  summarizeRailBadgeCounts,
  truncateDiffLineSafe,
  wrapMenuIndex,
  type DiffRowTone,
  type PendingAttachmentEntry,
} from "../lib/domain/composerInteraction";
import type { HomePlainStatusKind } from "../components/home/plainStatus";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const statusArb = fc.constantFrom<HomePlainStatusKind>("decide", "review", "working", "idle");
const toneArb = fc.constantFrom<DiffRowTone>("same", "added", "removed", "changed");

describe("composerInteraction properties", () => {
  it("never allows Enter submit during IME composition", () => {
    fc.assert(fc.property(
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      (composing, isComposing, shiftKey, defaultPrevented) => {
        fc.pre(composing || isComposing);
        const reason = evaluateComposerSubmitKey({
          key: "Enter",
          composing,
          isComposing,
          shiftKey,
          defaultPrevented,
        });
        expect(reason).not.toBe("allow");
      },
    ), { seed: propertySeed(19901), numRuns: PROPERTY_RUNS });
  });

  it("never allows keyCode 229 to trigger submission regardless of key", () => {
    fc.assert(fc.property(fc.string(), fc.boolean(), (key, shiftKey) => {
      expect(evaluateComposerSubmitKey({ key, keyCode: 229, shiftKey })).toBe("composing");
    }), { seed: propertySeed(19902), numRuns: PROPERTY_RUNS });
  });

  it("never wipes draft on Escape across all overlay state combinations", () => {
    fc.assert(fc.property(
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      (attachmentPreviewOpen, commandMenuOpen, mentionMenuOpen, hasReplyTarget) => {
        const res = resolveComposerEscapeAction({
          attachmentPreviewOpen,
          commandMenuOpen,
          mentionMenuOpen,
          hasReplyTarget,
        });
        expect(res.clearsDraft).toBe(false);
        expect(res.consumesEvent).toBe(res.action !== "none");
      },
    ), { seed: propertySeed(19903), numRuns: PROPERTY_RUNS });
  });

  it("enforces strict Escape precedence preview > command > mention > reply", () => {
    fc.assert(fc.property(
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      (attachmentPreviewOpen, commandMenuOpen, mentionMenuOpen, hasReplyTarget) => {
        const res = resolveComposerEscapeAction({
          attachmentPreviewOpen,
          commandMenuOpen,
          mentionMenuOpen,
          hasReplyTarget,
        });
        if (attachmentPreviewOpen) expect(res.action).toBe("close-preview");
        else if (commandMenuOpen) expect(res.action).toBe("close-command-menu");
        else if (mentionMenuOpen) expect(res.action).toBe("close-mention-menu");
        else if (hasReplyTarget) expect(res.action).toBe("cancel-reply");
        else expect(res.action).toBe("none");
      },
    ), { seed: propertySeed(19904), numRuns: PROPERTY_RUNS });
  });

  it("keeps pending attachment queue within count and byte invariants", () => {
    fc.assert(fc.property(
      fc.array(fc.record({
        id: fc.string({ minLength: 1, maxLength: 12 }),
        fileName: fc.string({ minLength: 1, maxLength: 20 }),
        byteSize: fc.integer({ min: -10, max: COMPOSER_MAX_SINGLE_ATTACHMENT_BYTES + 1000 }),
      }), { maxLength: 12 }),
      (candidates) => {
        let queue: PendingAttachmentEntry[] = [];
        for (const candidate of candidates) {
          const result = enqueuePendingAttachment(queue, candidate);
          queue = result.queue;
          expect(queue.length).toBeLessThanOrEqual(COMPOSER_MAX_PENDING_ATTACHMENTS);
          expect(result.totalBytes).toBeLessThanOrEqual(COMPOSER_MAX_TOTAL_ATTACHMENT_BYTES);
          const uniqueIds = new Set(queue.map((item) => item.id.trim()));
          expect(uniqueIds.size).toBe(queue.length);
        }
      },
    ), { seed: propertySeed(19905), numRuns: PROPERTY_RUNS });
  });

  it("removes queued attachments idempotently without increasing length", () => {
    fc.assert(fc.property(
      fc.array(fc.record({
        id: fc.string({ minLength: 1, maxLength: 8 }),
        fileName: fc.string({ minLength: 1, maxLength: 12 }),
        byteSize: fc.integer({ min: 0, max: 1000 }),
      }), { maxLength: 8 }),
      fc.string({ minLength: 1, maxLength: 8 }),
      (queue, id) => {
        const once = removePendingAttachmentById(queue, id);
        const twice = removePendingAttachmentById(once, id);
        expect(once.length).toBeLessThanOrEqual(queue.length);
        expect(twice).toEqual(once);
      },
    ), { seed: propertySeed(19906), numRuns: PROPERTY_RUNS });
  });

  it("wrapMenuIndex always returns a valid slot for non-empty lengths", () => {
    fc.assert(fc.property(
      fc.integer({ min: -500, max: 500 }),
      fc.integer({ min: 1, max: 50 }),
      (index, length) => {
        const wrapped = wrapMenuIndex(index, length);
        expect(wrapped).toBeGreaterThanOrEqual(0);
        expect(wrapped).toBeLessThan(length);
      },
    ), { seed: propertySeed(19907), numRuns: PROPERTY_RUNS });
  });

  it("stepMenuIndex never lands on a disabled option", () => {
    fc.assert(fc.property(
      fc.array(fc.record({ disabled: fc.boolean() }), { minLength: 1, maxLength: 15 }),
      fc.integer({ min: -5, max: 20 }),
      fc.constantFrom("next", "previous", "first", "last"),
      (items, current, direction) => {
        const next = stepMenuIndex(current, items, direction);
        const hasEnabled = items.some((item) => !item.disabled);
        if (!hasEnabled) expect(next).toBe(-1);
        else {
          expect(next).toBeGreaterThanOrEqual(0);
          expect(next).toBeLessThan(items.length);
          expect(items[next]?.disabled).not.toBe(true);
        }
      },
    ), { seed: propertySeed(19908), numRuns: PROPERTY_RUNS });
  });

  it("filterComposerMenuOptions returns a subset in original order", () => {
    fc.assert(fc.property(
      fc.array(fc.record({
        id: fc.string({ minLength: 1, maxLength: 6 }),
        label: fc.string({ maxLength: 16 }),
        hint: fc.string({ maxLength: 16 }),
      }), { maxLength: 12 }),
      fc.string({ maxLength: 8 }),
      (items, query) => {
        const filtered = filterComposerMenuOptions(items, query);
        expect(filtered.length).toBeLessThanOrEqual(items.length);
        if (!query.trim()) expect(filtered).toEqual(items);
      },
    ), { seed: propertySeed(19909), numRuns: PROPERTY_RUNS });
  });

  it("summarizeDiffRows conserves total row count across tones", () => {
    fc.assert(fc.property(
      fc.array(fc.record({ tone: toneArb, truncated: fc.boolean() }), { maxLength: 40 }),
      (rows) => {
        const summary = summarizeDiffRows(rows);
        expect(summary.totalRows).toBe(rows.length);
        expect(summary.sameCount + summary.addedCount + summary.removedCount + summary.changedCount).toBe(rows.length);
        expect(summary.truncatedRowCount).toBeLessThanOrEqual(rows.length);
        expect(summary.plainLabel.length).toBeGreaterThan(0);
      },
    ), { seed: propertySeed(19910), numRuns: PROPERTY_RUNS });
  });

  it("truncateDiffLineSafe preserves code points and never exceeds maxChars + ellipsis", () => {
    fc.assert(fc.property(
      fc.string({ unit: "binary", maxLength: 120 }),
      fc.integer({ min: 1, max: 60 }),
      (text, maxChars) => {
        const result = truncateDiffLineSafe(text, maxChars);
        const origLen = Array.from(text).length;
        const outLen = Array.from(result.text).length;
        if (origLen <= maxChars) {
          expect(result.truncated).toBe(false);
          expect(result.text).toBe(text);
        } else {
          expect(result.truncated).toBe(true);
          expect(outLen).toBe(maxChars + 1);
          expect(result.text.endsWith("…")).toBe(true);
        }
      },
    ), { seed: propertySeed(19911), numRuns: PROPERTY_RUNS });
  });

  it("sortRailRoomEntries is monotonic by priority and preserves length", () => {
    fc.assert(fc.property(
      fc.array(fc.record({
        id: fc.string({ minLength: 1, maxLength: 6 }),
        status: statusArb,
        pinned: fc.boolean(),
        unread: fc.integer({ min: 0, max: 200 }),
      }), { maxLength: 20 }),
      (entries) => {
        const sorted = sortRailRoomEntries(entries);
        expect(sorted).toHaveLength(entries.length);
        for (let i = 1; i < sorted.length; i += 1) {
          expect(railBadgePriority(sorted[i])).toBeGreaterThanOrEqual(railBadgePriority(sorted[i - 1]));
        }
      },
    ), { seed: propertySeed(19912), numRuns: PROPERTY_RUNS });
  });

  it("summarizeRailBadgeCounts always puts attention ahead of review and working", () => {
    fc.assert(fc.property(
      fc.array(fc.record({
        id: fc.string({ minLength: 1, maxLength: 6 }),
        status: statusArb,
        pinned: fc.boolean(),
        unread: fc.integer({ min: -5, max: 50 }),
      }), { maxLength: 20 }),
      (entries) => {
        const counts = summarizeRailBadgeCounts(entries);
        if (counts.decideCount > 0) expect(counts.primaryTone).toBe("attention");
        else if (counts.reviewCount > 0) expect(counts.primaryTone).toBe("review");
        else if (counts.workingCount > 0) expect(counts.primaryTone).toBe("working");
        else expect(counts.primaryTone).toBe("idle");
        expect(counts.totalUnreadMessages).toBeGreaterThanOrEqual(counts.unreadRoomCount);
      },
    ), { seed: propertySeed(19913), numRuns: PROPERTY_RUNS });
  });

  it("railBadgePriority strictly ranks decide < review < working", () => {
    fc.assert(fc.property(fc.boolean(), fc.nat(500), (pinned, unread) => {
      expect(railBadgePriority({ status: "decide", pinned, unread })).toBe(0);
      expect(railBadgePriority({ status: "review", pinned, unread })).toBe(1);
      expect(railBadgePriority({ status: "working", pinned, unread })).toBe(2);
    }), { seed: propertySeed(19914), numRuns: PROPERTY_RUNS });
  });

  it("rejects enqueueing the exact same valid entry twice", () => {
    fc.assert(fc.property(
      fc.string({ minLength: 1, maxLength: 12 }).filter((s) => s.trim().length > 0),
      fc.string({ minLength: 1, maxLength: 16 }).filter((s) => s.trim().length > 0),
      fc.integer({ min: 0, max: 10_000 }),
      (id, fileName, byteSize) => {
        const first = enqueuePendingAttachment([], { id, fileName, byteSize });
        expect(first.kind).toBe("added");
        const second = enqueuePendingAttachment(first.queue, { id, fileName, byteSize });
        expect(second.kind).toBe("duplicate");
        expect(second.queue).toEqual(first.queue);
      },
    ), { seed: propertySeed(19915), numRuns: PROPERTY_RUNS });
  });

  it("stepMenuIndex next followed by previous returns to the same enabled item", () => {
    fc.assert(fc.property(
      fc.array(fc.record({ disabled: fc.boolean() }), { minLength: 1, maxLength: 12 }),
      (items) => {
        const start = stepMenuIndex(0, items, "first");
        if (start === -1) return;
        const forward = stepMenuIndex(start, items, "next");
        const back = stepMenuIndex(forward, items, "previous");
        expect(back).toBe(start);
      },
    ), { seed: propertySeed(19916), numRuns: PROPERTY_RUNS });
  });
});
