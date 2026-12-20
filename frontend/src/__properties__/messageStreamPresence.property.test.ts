import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  ATTACHMENT_CARD_TRUST_LABEL,
  ATTACHMENT_TRUST_LABEL,
  classifyStallRecovery,
  computeChecklistProgress,
  formatAttachmentMetaLine,
  formatReassuranceSummary,
  formatSafeAttachmentSize,
  formatStallDurationLabel,
  normalizePresencePhase,
  PRESENCE_PHASE_LABELS,
  PRESENCE_PHASES,
  sanitizePresenceText,
  sanitizeSafeFileName,
  selectVisibleMobileCommands,
  summarizeAssistantPresence,
  translatePresencePhase,
} from "../lib/domain/messageStreamPresence";
import { propertySeed } from "./propertyTestUtils";

const RUNS = 80;
const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const INTERNAL_CODE_RE = /\b(?:blocked_input|awaiting_review|needs_review|heartbeat|workstream|analyzing|editing|testing)\b/iu;

const presencePhaseArb = fc.oneof(
  fc.constantFrom(...PRESENCE_PHASES),
  fc.constantFrom("working", "editing", "analyzing", "blocked", "blocked_input", "awaiting_review", "timeout", "unknown"),
  fc.string({ maxLength: 24 }),
);

const presenceEntryArb = fc.record({
  seatId: fc.string({ maxLength: 20 }),
  label: fc.string({ maxLength: 40 }),
  phase: presencePhaseArb,
  summary: fc.option(fc.string({ maxLength: 80 }), { nil: null }),
  updatedAtMs: fc.option(fc.oneof(fc.integer({ min: -100, max: 1_000_000 }), fc.constant(Number.NaN)), { nil: null }),
});

describe("messageStreamPresence property tests (fixed seed)", () => {
  it("always maps any raw phase string to a canonical phase with plain Chinese label", () => {
    fc.assert(
      fc.property(fc.anything(), (raw) => {
        const phase = normalizePresencePhase(raw);
        expect(PRESENCE_PHASES).toContain(phase);
        expect(translatePresencePhase(raw)).toBe(PRESENCE_PHASE_LABELS[phase]);
        expect(translatePresencePhase(raw)).not.toMatch(INTERNAL_CODE_RE);
      }),
      { seed: propertySeed(19501), numRuns: RUNS },
    );
  });

  it("strips control characters, bidi overrides, and internal codes from presence text", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 160 }), fc.integer({ min: 1, max: 120 }), (raw, maxLen) => {
        const out = sanitizePresenceText(raw, "", maxLen);
        expect(out).not.toMatch(CONTROL_CHAR_RE);
        expect(out).not.toMatch(INTERNAL_CODE_RE);
        expect(Array.from(out).length).toBeLessThanOrEqual(maxLen);
      }),
      { seed: propertySeed(19502), numRuns: RUNS },
    );
  });

  it("deduplicates assistant seatIds and preserves active count invariants", () => {
    fc.assert(
      fc.property(fc.array(presenceEntryArb, { maxLength: 25 }), fc.integer({ min: 0, max: 10 }), (entries, maxVisible) => {
        const result = summarizeAssistantPresence(entries, { maxVisible });
        const uniqueIds = new Set(result.active.map((row) => row.seatId));
        expect(uniqueIds.size).toBe(result.active.length);
        expect(result.visible.length).toBeLessThanOrEqual(maxVisible);
        expect(result.visible.length + result.overflowCount).toBe(result.active.length);
        const nonIdleSum = result.counts.waiting_approval
          + result.counts.stalled
          + result.counts.completed
          + result.counts.running;
        expect(nonIdleSum).toBe(result.active.length);
        expect(result.summaryText).not.toMatch(INTERNAL_CODE_RE);
        expect(result.summaryText).not.toMatch(CONTROL_CHAR_RE);
      }),
      { seed: propertySeed(19503), numRuns: RUNS },
    );
  });

  it("keeps active assistant ordering deterministic under input permutation", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            seatId: fc.constantFrom("s1", "s2", "s3", "s4", "s5", "s6"),
            label: fc.constantFrom("小林", "阿澈", "Muse", "审核"),
            phase: fc.constantFrom(...PRESENCE_PHASES),
            updatedAtMs: fc.integer({ min: 0, max: 10_000 }),
          }),
          { minLength: 1, maxLength: 12 },
        ),
        (entries) => {
          const forward = summarizeAssistantPresence(entries, { maxVisible: 6 });
          const reversed = summarizeAssistantPresence([...entries].reverse(), { maxVisible: 6 });
          expect(forward.counts).toEqual(reversed.counts);
          expect(forward.active.map((row) => `${row.seatId}:${row.phase}`)).toEqual(
            reversed.active.map((row) => `${row.seatId}:${row.phase}`),
          );
        },
      ),
      { seed: propertySeed(19504), numRuns: RUNS },
    );
  });

  it("formats any numeric or invalid attachment size without NaN, Infinity, or negatives", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.double({ min: -1e6, max: 1e13, noNaN: false, noDefaultInfinity: false }),
          fc.integer({ min: 0, max: 50_000_000 }),
          fc.string({ maxLength: 10 }),
        ),
        (byteSize) => {
          const label = formatSafeAttachmentSize(byteSize);
          expect(label.length).toBeGreaterThan(0);
          expect(label).not.toMatch(/NaN|Infinity|-/u);
        },
      ),
      { seed: propertySeed(19505), numRuns: RUNS },
    );
  });

  it("never leaves path separators, control chars, or empty strings in safe filenames", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 180 }), (name) => {
        const safe = sanitizeSafeFileName(name, "附件", 120);
        expect(safe.length).toBeGreaterThan(0);
        expect(Array.from(safe).length).toBeLessThanOrEqual(120);
        expect(safe).not.toMatch(/[\\/]/u);
        expect(safe).not.toMatch(CONTROL_CHAR_RE);
        expect(safe).not.toBe(".");
        expect(safe).not.toBe("..");
      }),
      { seed: propertySeed(19506), numRuns: RUNS },
    );
  });

  it("always attaches local-only trust labels and clean meta lines for attachments", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 80 }),
        fc.string({ maxLength: 40 }),
        fc.integer({ min: -10, max: 20 * 1024 * 1024 }),
        (fileName, mimeType, byteSize) => {
          const meta = formatAttachmentMetaLine({ fileName, mimeType, byteSize });
          expect(meta.trustLabel).toBe(ATTACHMENT_TRUST_LABEL);
          expect(meta.cardTrustLabel).toBe(ATTACHMENT_CARD_TRUST_LABEL);
          expect(meta.metaLine).toBe(`${meta.typeLabel} · ${meta.sizeLabel}`);
          expect(meta.metaLine).not.toMatch(/NaN|Infinity|application\/|text\//u);
        },
      ),
      { seed: propertySeed(19507), numRuns: RUNS },
    );
  });

  it("returns monotonic stall severity and calm wording for any elapsed duration", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -5_000, max: 10_000_000 }),
        fc.integer({ min: 0, max: 10_000_000 }),
        fc.option(fc.string({ maxLength: 60 }), { nil: undefined }),
        (a, delta, hint) => {
          const rank = { brief: 0, moderate: 1, extended: 2 } as const;
          const base = Math.max(0, a);
          const first = classifyStallRecovery(base, hint);
          const second = classifyStallRecovery(base + delta, hint);
          expect(rank[second.severity]).toBeGreaterThanOrEqual(rank[first.severity]);
          expect(formatStallDurationLabel(a)).not.toMatch(/NaN|Infinity|-/u);
          expect(`${first.headline}${first.suggestion}`).not.toMatch(/崩溃|致命|错误码|stack|crash|fatal/iu);
          expect(`${first.headline}${first.suggestion}`).not.toMatch(CONTROL_CHAR_RE);
        },
      ),
      { seed: propertySeed(19508), numRuns: RUNS },
    );
  });

  it("always keeps reassurance summary counts non-negative integers", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.oneof(fc.double({ min: -50, max: 500, noNaN: false, noDefaultInfinity: false }), fc.constant(null)),
        (ready, count) => {
          const summary = formatReassuranceSummary(ready, count);
          expect(summary.countLabel).not.toMatch(/NaN|Infinity|-\d/u);
          expect(summary.ariaLabel).toContain(summary.title);
          expect(summary.ariaLabel).toContain(summary.countLabel);
        },
      ),
      { seed: propertySeed(19509), numRuns: RUNS },
    );
  });

  it("maintains exact checklist sum and bounded percent invariants", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({ status: fc.constantFrom("doing", "needs_review", "done", "unknown") }),
          { maxLength: 40 },
        ),
        (items) => {
          const stats = computeChecklistProgress(items);
          expect(stats.doing + stats.needsReview + stats.done).toBe(stats.total);
          expect(stats.total).toBe(items.length);
          expect(stats.percent).toBeGreaterThanOrEqual(0);
          expect(stats.percent).toBeLessThanOrEqual(100);
          if (stats.total === 0) expect(stats.label).toBe("0 项");
          else expect(stats.label).toBe(`${stats.done}/${stats.total} · ${stats.percent}%`);
        },
      ),
      { seed: propertySeed(19510), numRuns: RUNS },
    );
  });

  it("keeps mobile command selection deduplicated, active-consistent, and cycle-safe", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.constantFrom("a", "b", "c", "d", "e", ""),
            kind: fc.constantFrom("unlock", "decide", "review", "blocked", "reply"),
          }),
          { maxLength: 10 },
        ),
        fc.array(fc.constantFrom("a", "b", "c", "x"), { maxLength: 5 }),
        fc.array(fc.constantFrom("a", "b", "c", "d", "stale"), { maxLength: 5 }),
        (actions, completedIds, deferredIds) => {
          const sel = selectVisibleMobileCommands(actions, completedIds, deferredIds);
          const ids = sel.visible.map((x) => x.id);
          expect(new Set(ids).size).toBe(ids.length);
          expect(sel.total).toBe(sel.visible.length);
          if (sel.total === 0) {
            expect(sel.active).toBeNull();
            expect(sel.remainingCount).toBe(0);
            expect(sel.hasQueue).toBe(false);
          } else {
            expect(sel.active).not.toBeNull();
            expect(ids).toContain(sel.active?.id);
            expect(sel.remainingCount).toBe(sel.total - 1);
            expect(sel.hasQueue).toBe(sel.total > 1);
            expect(sel.nextDeferredIds.length).toBeLessThan(sel.total);
          }
        },
      ),
      { seed: propertySeed(19511), numRuns: RUNS },
    );
  });
});
