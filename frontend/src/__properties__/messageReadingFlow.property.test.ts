import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  canMergeMessageGroup,
  describeCodeBlockFoldHint,
  distillConclusionCard,
  formatCodeLanguageLabel,
  formatInspectorBadgeCount,
  formatMessageClockTime,
  formatReadingDayLabel,
  groupMessagesForReading,
  isSafeMarkdownHref,
  MESSAGE_GROUP_WINDOW_MS,
  parseMessageTimestamp,
  sanitizeCodeCopyText,
  summarizeInspectorTabs,
} from "../lib/domain/messageReadingFlow";
import { isoDate, printableUnicodeText, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const actorArb = fc.constantFrom<"me" | "human" | "cloud" | "local">("me", "human", "cloud", "local");
const msgTypeArb = fc.constantFrom<"text" | "system" | "consensus" | "report">("text", "system", "consensus", "report");

describe("messageReadingFlow property tests", () => {
  it("round-trips valid ISO timestamps into finite epoch milliseconds", () => {
    fc.assert(
      fc.property(isoDate(), (iso) => {
        const parsed = parseMessageTimestamp(iso);
        expect(parsed).not.toBeNull();
        expect(Number.isFinite(parsed)).toBe(true);
        expect(new Date(parsed!).toISOString()).toBe(iso);
      }),
      { seed: propertySeed(19601), numRuns: PROPERTY_RUNS },
    );
  });

  it("formats valid timestamps as 今天 when on the same calendar day as now", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 2024, max: 2028 }),
        fc.integer({ min: 0, max: 11 }),
        fc.integer({ min: 1, max: 28 }),
        fc.integer({ min: 0, max: 23 }),
        fc.integer({ min: 0, max: 59 }),
        (year, month, day, hour, minute) => {
          const base = new Date(year, month, day, 12, 0).getTime();
          const sample = new Date(year, month, day, hour, minute).getTime();
          expect(formatReadingDayLabel(sample, base)).toBe("今天");
        },
      ),
      { seed: propertySeed(19602), numRuns: PROPERTY_RUNS },
    );
  });

  it("formats clock time strictly as HH:mm for all valid timestamps", () => {
    fc.assert(
      fc.property(isoDate(), (iso) => {
        expect(formatMessageClockTime(iso)).toMatch(/^(?:[01]\d|2[0-3]):[0-5]\d$/u);
      }),
      { seed: propertySeed(19603), numRuns: PROPERTY_RUNS },
    );
  });

  it("never merges system messages or mismatched sender/actor pairs", () => {
    fc.assert(
      fc.property(
        isoDate(),
        fc.integer({ min: 0, max: MESSAGE_GROUP_WINDOW_MS }),
        fc.string({ minLength: 1, maxLength: 12 }),
        fc.string({ minLength: 1, maxLength: 12 }),
        actorArb,
        actorArb,
        msgTypeArb,
        msgTypeArb,
        (baseIso, delta, senderA, senderB, actorA, actorB, typeA, typeB) => {
          const prev = { sender_id: senderA, actor: actorA, msg_type: typeA, created_at: baseIso };
          const curr = {
            sender_id: senderB,
            actor: actorB,
            msg_type: typeB,
            created_at: new Date(Date.parse(baseIso) + delta).toISOString(),
          };
          const merged = canMergeMessageGroup(curr, prev);
          if (typeA === "system" || typeB === "system" || senderA !== senderB || actorA !== actorB) {
            expect(merged).toBe(false);
          }
        },
      ),
      { seed: propertySeed(19604), numRuns: PROPERTY_RUNS },
    );
  });

  it("never merges messages with negative elapsed time or elapsed exceeding window", () => {
    fc.assert(
      fc.property(
        isoDate(),
        fc.integer({ min: -10 * MESSAGE_GROUP_WINDOW_MS, max: 10 * MESSAGE_GROUP_WINDOW_MS }),
        (baseIso, delta) => {
          const prev = { sender_id: "s1", actor: "cloud" as const, msg_type: "text" as const, created_at: baseIso };
          const curr = {
            sender_id: "s1",
            actor: "cloud" as const,
            msg_type: "text" as const,
            created_at: new Date(Date.parse(baseIso) + delta).toISOString(),
          };
          const merged = canMergeMessageGroup(curr, prev);
          if (delta < 0 || delta > MESSAGE_GROUP_WINDOW_MS) {
            expect(merged).toBe(false);
          }
        },
      ),
      { seed: propertySeed(19605), numRuns: PROPERTY_RUNS },
    );
  });

  it("preserves length, ids, monotonic groupIndex, and nextContinued invariant", () => {
    const itemArb = fc.record({
      id: fc.uuid(),
      sender_id: fc.constantFrom("s1", "s2", "sys"),
      actor: actorArb,
      msg_type: msgTypeArb,
      created_at: fc.integer({
        min: Date.parse("2026-12-19T00:00:00.000Z"),
        max: Date.parse("2026-12-21T00:00:00.000Z"),
      }).map((ms) => new Date(ms).toISOString()),
    });
    fc.assert(
      fc.property(fc.array(itemArb, { minLength: 1, maxLength: 30 }), (items) => {
        const meta = groupMessagesForReading(items, { nowMs: Date.parse("2026-12-20T12:00:00.000Z") });
        expect(meta).toHaveLength(items.length);
        expect(meta[0].continued).toBe(false);
        expect(meta[0].showDateDivider).toBe(true);
        for (let index = 0; index < meta.length; index += 1) {
          expect(meta[index].id).toBe(items[index].id);
          if (index < meta.length - 1) {
            expect(meta[index].nextContinued).toBe(meta[index + 1].continued);
            expect(meta[index + 1].groupIndex).toBeGreaterThanOrEqual(meta[index].groupIndex);
          } else {
            expect(meta[index].nextContinued).toBe(false);
          }
        }
      }),
      { seed: propertySeed(19606), numRuns: PROPERTY_RUNS },
    );
  });

  it("never returns an empty code language label", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 24), (raw) => {
        expect(formatCodeLanguageLabel(raw).trim().length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(19607), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizes code copy text idempotently without carriage returns or null bytes", () => {
    fc.assert(
      fc.property(fc.string({ minLength: 0, maxLength: 120 }), (raw) => {
        const once = sanitizeCodeCopyText(raw);
        const twice = sanitizeCodeCopyText(once);
        expect(twice).toBe(once);
        expect(once).not.toContain("\u0000");
        expect(once).not.toContain("\r");
      }),
      { seed: propertySeed(19608), numRuns: PROPERTY_RUNS },
    );
  });

  it("computes fold hint totals monotonically for arbitrary line counts", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -50, max: 200 }),
        fc.boolean(),
        fc.integer({ min: 1, max: 40 }),
        (lineCount, expanded, threshold) => {
          const hint = describeCodeBlockFoldHint(lineCount, expanded, threshold);
          const expected = Math.max(0, Math.floor(lineCount));
          expect(hint.lineCount).toBe(expected);
          expect(hint.shouldFold).toBe(expected > threshold);
          if (hint.shouldFold) expect(hint.toggleLabel.length).toBeGreaterThan(0);
          else expect(hint.toggleLabel).toBe("");
        },
      ),
      { seed: propertySeed(19609), numRuns: PROPERTY_RUNS },
    );
  });

  it("always rejects dangerous URL schemes with arbitrary casing and payload", () => {
    const schemeArb = fc.constantFrom("javascript:", "JAVASCRIPT:", "JaVaScRiPt:", "vbscript:", "data:", "file:", "blob:", "//");
    fc.assert(
      fc.property(schemeArb, fc.string({ minLength: 0, maxLength: 40 }), (scheme, rest) => {
        expect(isSafeMarkdownHref(`${scheme}${rest}`)).toBe(false);
      }),
      { seed: propertySeed(19610), numRuns: PROPERTY_RUNS },
    );
  });

  it("always strips leading CONSENSUS marker and emits valid status metadata", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 80), (body) => {
        const distilled = distillConclusionCard(`[CONSENSUS] ${body}`);
        expect(distilled.rawText).not.toMatch(/^\s*\[CONSENSUS\]/iu);
        expect(["needs_review", "needs_decision", "completed"]).toContain(distilled.status);
        expect(["warn", "ok"]).toContain(distilled.statusTone);
        expect(distilled.statusLabel.length).toBeGreaterThan(0);
        expect(distilled.artifactLabel.length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(19611), numRuns: PROPERTY_RUNS },
    );
  });

  it("never emits zero, negative, or uncapped >99 inspector badges", () => {
    fc.assert(
      fc.property(fc.integer({ min: -100, max: 500 }), (count) => {
        const badge = formatInspectorBadgeCount(count);
        if (count <= 0) {
          expect(badge).toBeNull();
        } else if (count > 99) {
          expect(badge).toBe("99+");
        } else {
          expect(badge).toBe(String(count));
        }
      }),
      { seed: propertySeed(19612), numRuns: PROPERTY_RUNS },
    );
  });

  it("keeps summarizeInspectorTabs attention invariants consistent", () => {
    const rowArb = fc.record({
      seatId: fc.uuid(),
      label: fc.string({ minLength: 1, maxLength: 10 }),
      workState: fc.constantFrom<"working" | "blocked" | "needs_review">("working", "blocked", "needs_review"),
      updatedAt: fc.constant(null),
    });
    fc.assert(
      fc.property(
        fc.integer({ min: -5, max: 20 }),
        fc.array(rowArb, { minLength: 0, maxLength: 8 }),
        fc.integer({ min: -2, max: 10 }),
        (pendingCount, assistantRows, checklistReview) => {
          const summary = summarizeInspectorTabs({
            pendingCount,
            assistantRows,
            checklist: { total: Math.max(0, checklistReview), doing: 0, needsReview: checklistReview, done: 0 },
          });
          expect(summary.totalAttention).toBeGreaterThanOrEqual(0);
          expect(summary.hasAttention).toBe(summary.totalAttention > 0);
          expect(summary.headline.length).toBeGreaterThan(0);
        },
      ),
      { seed: propertySeed(19613), numRuns: PROPERTY_RUNS },
    );
  });

  it("preserves exact status when distillConclusionCard receives an explicit status", () => {
    fc.assert(
      fc.property(
        printableUnicodeText(0, 60),
        fc.constantFrom<"needs_review" | "needs_decision" | "completed">("needs_review", "needs_decision", "completed"),
        (content, status) => {
          const distilled = distillConclusionCard(content, status);
          expect(distilled.status).toBe(status);
        },
      ),
      { seed: propertySeed(19614), numRuns: PROPERTY_RUNS },
    );
  });
});
