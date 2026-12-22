import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { AttentionItemVm } from "../lib/domain/attentionQueue";
import type { PracticeStage } from "../lib/domain/onboardingFlow";
import {
  DEFAULT_SNOOZE_DURATION_MS,
  DEFAULT_UNDO_WINDOW_MS,
  MAX_SNOOZE_DURATION_MS,
  MAX_UNDO_WINDOW_MS,
  TRIAGE_PRIORITY_ORDER,
  computePracticeProgressPercent,
  computeSnoozeWindow,
  computeUndoWindowState,
  deriveEchoVerificationState,
  derivePracticeStepStates,
  echoVerificationMeta,
  evaluateSnoozeStatus,
  formatBoundedTriageCount,
  formatPlainElapsedLabel,
  formatSnoozeRemainingLabel,
  formatUndoRemainingLabel,
  isTriageCopyPlain,
  matchesAssistantEcho,
  normalizeDurationMs,
  normalizeEpochMs,
  parseTimestampSafe,
  sanitizeCardSummaryText,
  sanitizeRoomStatusCopy,
  sortAttentionQueueItems,
  sortTriageQueue,
  summarizeTriageLanes,
  transitionPracticeStage,
  triagePriorityRank,
  truncateCardSummary,
  type EchoVerificationInput,
  type PracticeEvent,
  type TriagePriorityKind,
} from "../lib/domain/homeAttentionTriage";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

const priorityKindArb = fc.constantFrom<TriagePriorityKind>(...TRIAGE_PRIORITY_ORDER);
const practiceStageArb = fc.constantFrom<PracticeStage>("pick", "replying", "confirm", "done");
const practiceEventArb = fc.constantFrom<PracticeEvent>(
  { type: "start_reply" },
  { type: "finish_reply_stream" },
  { type: "instant_reply" },
  { type: "confirm" },
  { type: "replay" },
);

const isoOrInvalidArb = fc.oneof(
  fc.date({ min: new Date("2020-01-01T00:00:00Z"), max: new Date("2030-12-31T23:59:59Z"), noInvalidDate: true })
    .map((date) => date.toISOString()),
  fc.constant(null),
  fc.constant(""),
  fc.constant("not-a-timestamp"),
);

const sortableItemArb = fc.record({
  id: fc.string({ minLength: 1, maxLength: 24 }),
  kind: priorityKindArb,
  createdAt: isoOrInvalidArb,
});

const attentionItemArb: fc.Arbitrary<AttentionItemVm> = fc.oneof(
  fc.record({
    id: fc.string({ minLength: 1, maxLength: 16 }),
    redemptionId: fc.string({ minLength: 1, maxLength: 16 }),
    createdAt: isoOrInvalidArb,
  }).map(({ id, redemptionId, createdAt }) => ({
    id: `app-${id}`,
    kind: "approval" as const,
    redemptionId,
    roomId: "room-1",
    roomName: "产品评审",
    title: "林小舟想进入「产品评审」",
    createdAt,
    priority: 0,
    href: `/rooms/room-1?panel=members&focus=approval&redemption=${redemptionId}`,
    primaryLabel: "去拍板" as const,
  })),
  fc.record({
    id: fc.string({ minLength: 1, maxLength: 16 }),
    createdAt: isoOrInvalidArb,
  }).map(({ id, createdAt }) => ({
    id: `blk-${id}`,
    kind: "blocked" as const,
    roomId: "room-2",
    roomName: "研发",
    title: "助手需要确认",
    createdAt,
    priority: 1,
    href: "/rooms/room-2",
    primaryLabel: "看看" as const,
  })),
  fc.record({
    id: fc.string({ minLength: 1, maxLength: 16 }),
    createdAt: isoOrInvalidArb,
  }).map(({ id, createdAt }) => ({
    id: `rev-${id}`,
    kind: "needsReview" as const,
    roomId: "room-3",
    roomName: "发布",
    title: "已完成等你验收",
    createdAt,
    priority: 2,
    href: "/rooms/room-3",
    primaryLabel: "去验收" as const,
  })),
);

describe("homeAttentionTriage properties (fixed seed)", () => {
  it("sortTriageQueue preserves multiset length, never mutates input, and maintains non-decreasing priority rank", () => {
    fc.assert(
      fc.property(fc.array(sortableItemArb, { maxLength: 40 }), (items) => {
        const snapshot = items.map((item) => ({ ...item }));
        const sorted = sortTriageQueue(items);
        expect(items).toEqual(snapshot);
        expect(sorted).toHaveLength(items.length);
        for (let i = 1; i < sorted.length; i += 1) {
          const prevRank = triagePriorityRank(sorted[i - 1].kind);
          const currRank = triagePriorityRank(sorted[i].kind);
          expect(currRank).toBeGreaterThanOrEqual(prevRank);
        }
      }),
      { seed: propertySeed(20501), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortTriageQueue is idempotent", () => {
    fc.assert(
      fc.property(fc.array(sortableItemArb, { maxLength: 30 }), (items) => {
        const once = sortTriageQueue(items);
        const twice = sortTriageQueue(once);
        expect(twice).toEqual(once);
      }),
      { seed: propertySeed(20502), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortTriageQueue orders valid timestamps oldest-first within equal priority and sinks invalid timestamps", () => {
    fc.assert(
      fc.property(fc.array(sortableItemArb, { maxLength: 30 }), (items) => {
        const sorted = sortTriageQueue(items);
        for (let i = 1; i < sorted.length; i += 1) {
          const prev = sorted[i - 1];
          const curr = sorted[i];
          if (prev.kind !== curr.kind) continue;
          const prevMs = parseTimestampSafe(prev.createdAt);
          const currMs = parseTimestampSafe(curr.createdAt);
          if (prevMs !== null && currMs !== null) {
            expect(currMs).toBeGreaterThanOrEqual(prevMs);
          } else {
            expect(prevMs !== null || currMs === null).toBe(true);
          }
        }
      }),
      { seed: propertySeed(20503), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortAttentionQueueItems emits unique ids and unique approval redemptionIds", () => {
    fc.assert(
      fc.property(fc.array(attentionItemArb, { maxLength: 35 }), (items) => {
        const sorted = sortAttentionQueueItems(items);
        const ids = new Set(sorted.map((item) => item.id));
        expect(ids.size).toBe(sorted.length);
        const redemptions = sorted
          .filter((item): item is Extract<AttentionItemVm, { kind: "approval" }> => item.kind === "approval")
          .map((item) => item.redemptionId);
        expect(new Set(redemptions).size).toBe(redemptions.length);
      }),
      { seed: propertySeed(20504), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeTriageLanes agrees with empty flag and lane count bounds for arbitrary numbers", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.double({ min: -100, max: 100 }), fc.constant(Number.NaN), fc.constant(Number.POSITIVE_INFINITY)),
        fc.oneof(fc.double({ min: -100, max: 100 }), fc.constant(Number.NaN), fc.constant(Number.NEGATIVE_INFINITY)),
        fc.oneof(fc.double({ min: -100, max: 100 }), fc.constant(Number.NaN)),
        (waiting, working, completed) => {
          const summary = summarizeTriageLanes(waiting, working, completed);
          expect(summary.waitingCount).toBeGreaterThanOrEqual(0);
          expect(summary.workingCount).toBeGreaterThanOrEqual(0);
          expect(summary.completedCount).toBeGreaterThanOrEqual(0);
          expect(summary.activeLaneCount).toBeGreaterThanOrEqual(0);
          expect(summary.activeLaneCount).toBeLessThanOrEqual(3);
          expect(summary.empty).toBe(summary.activeLaneCount === 0);
        },
      ),
      { seed: propertySeed(20505), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeEpochMs and normalizeDurationMs always yield finite bounded non-negative integers", () => {
    fc.assert(
      fc.property(
        fc.double({ noDefaultInfinity: false, noNaN: false }),
        fc.double({ noDefaultInfinity: false, noNaN: false }),
        (epoch, duration) => {
          const safeEpoch = normalizeEpochMs(epoch, 0);
          expect(Number.isFinite(safeEpoch)).toBe(true);
          expect(safeEpoch).toBeGreaterThanOrEqual(0);
          expect(Number.isInteger(safeEpoch)).toBe(true);

          const safeSnooze = normalizeDurationMs(duration, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS);
          expect(safeSnooze).toBeGreaterThanOrEqual(1);
          expect(safeSnooze).toBeLessThanOrEqual(MAX_SNOOZE_DURATION_MS);

          const safeUndo = normalizeDurationMs(duration, DEFAULT_UNDO_WINDOW_MS, MAX_UNDO_WINDOW_MS);
          expect(safeUndo).toBeGreaterThanOrEqual(1);
          expect(safeUndo).toBeLessThanOrEqual(MAX_UNDO_WINDOW_MS);
        },
      ),
      { seed: propertySeed(20506), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeSnoozeWindow always creates restoreAtMs strictly greater than snoozedAtMs", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -1e12, max: 1e14, noNaN: false }),
        fc.double({ min: -1000, max: MAX_SNOOZE_DURATION_MS * 3, noNaN: false }),
        (nowMs, durationMs) => {
          const win = computeSnoozeWindow(nowMs, durationMs);
          expect(win.restoreAtMs).toBeGreaterThan(win.snoozedAtMs);
          expect(win.restoreAtMs - win.snoozedAtMs).toBe(win.durationMs);
          expect(win.durationMs).toBeLessThanOrEqual(MAX_SNOOZE_DURATION_MS);
        },
      ),
      { seed: propertySeed(20507), numRuns: PROPERTY_RUNS },
    );
  });

  it("evaluateSnoozeStatus never reports remainingMs above the configured window even on clock skew", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_900_000_000_000 }),
        fc.integer({ min: 1_000, max: MAX_SNOOZE_DURATION_MS }),
        fc.integer({ min: -5_000_000, max: MAX_SNOOZE_DURATION_MS + 5_000_000 }),
        (snoozedAtMs, durationMs, offsetMs) => {
          const win = computeSnoozeWindow(snoozedAtMs, durationMs);
          const evalNow = snoozedAtMs + offsetMs;
          const result = evaluateSnoozeStatus(win, evalNow);
          expect(result.remainingMs).toBeGreaterThanOrEqual(0);
          expect(result.remainingMs).toBeLessThanOrEqual(win.durationMs);
          expect(result.active).toBe(!result.expired);
          if (evalNow < snoozedAtMs && evalNow >= 0) {
            expect(result.skewDetected).toBe(true);
          }
        },
      ),
      { seed: propertySeed(20508), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeUndoWindowState bounds progressRatio strictly within [0, 1]", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_900_000_000_000 }),
        fc.integer({ min: -100_000, max: 100_000 }),
        fc.integer({ min: 500, max: MAX_UNDO_WINDOW_MS }),
        (startedAtMs, deltaMs, windowMs) => {
          const state = computeUndoWindowState(startedAtMs, startedAtMs + deltaMs, windowMs);
          expect(state.progressRatio).toBeGreaterThanOrEqual(0);
          expect(state.progressRatio).toBeLessThanOrEqual(1);
          expect(state.remainingMs).toBeGreaterThanOrEqual(0);
          expect(state.remainingMs).toBeLessThanOrEqual(windowMs);
          expect(state.active).toBe(!state.expired);
        },
      ),
      { seed: propertySeed(20509), numRuns: PROPERTY_RUNS },
    );
  });

  it("snooze, undo, and elapsed labels are always non-empty plain-language copy", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -1e9, max: 1e9, noNaN: false }),
        fc.double({ min: -60, max: 600, noNaN: false }),
        isoOrInvalidArb,
        fc.integer({ min: 0, max: 2_000_000_000_000 }),
        (remainingMs, remainingSeconds, iso, nowMs) => {
          const sLabel = formatSnoozeRemainingLabel(remainingMs);
          const uLabel = formatUndoRemainingLabel(remainingSeconds);
          const eLabel = formatPlainElapsedLabel(iso, nowMs);
          for (const label of [sLabel, uLabel, eLabel]) {
            expect(label.length).toBeGreaterThan(0);
            expect(isTriageCopyPlain(label)).toBe(true);
          }
        },
      ),
      { seed: propertySeed(20510), numRuns: PROPERTY_RUNS },
    );
  });

  it("truncateCardSummary never exceeds maxChars code points and collapses control characters", () => {
    fc.assert(
      fc.property(unicodeText(0, 180), fc.integer({ min: 1, max: 100 }), (text, maxChars) => {
        const result = truncateCardSummary(text, maxChars);
        expect(Array.from(result).length).toBeLessThanOrEqual(maxChars);
        expect(result).not.toMatch(/[\u0000-\u001f\u007f]/u);
      }),
      { seed: propertySeed(20511), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizeCardSummaryText guarantees plain-language output free of banned jargon", () => {
    const jargonArb = fc.constantFrom("XMTP", "Webhook", "Hub API", "E2EE", "WASM", "JSON", "RPC", "API", "vault");
    fc.assert(
      fc.property(
        fc.oneof(unicodeText(0, 100), jargonArb.map((term) => `错误 ${term} 状态`)),
        fc.integer({ min: 8, max: 80 }),
        (raw, maxChars) => {
          const sanitized = sanitizeCardSummaryText(raw, "加密对话已就绪，点击进入。", maxChars);
          expect(sanitized.length).toBeGreaterThan(0);
          expect(Array.from(sanitized).length).toBeLessThanOrEqual(maxChars);
          expect(isTriageCopyPlain(sanitized)).toBe(true);
        },
      ),
      { seed: propertySeed(20512), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizeRoomStatusCopy and formatBoundedTriageCount respect caps and stay jargon-free", () => {
    fc.assert(
      fc.property(priorityKindArb, fc.integer({ min: -50, max: 10_000 }), (kind, count) => {
        const badge = formatBoundedTriageCount(count, 99);
        expect(badge).toMatch(/^(?:\d{1,2}|99\+)$/u);
        const label = sanitizeRoomStatusCopy(kind, count);
        expect(label.length).toBeGreaterThan(0);
        expect(isTriageCopyPlain(label)).toBe(true);
      }),
      { seed: propertySeed(20513), numRuns: PROPERTY_RUNS },
    );
  });

  it("practice step states always emit 3 ordered steps with bounded progress percent", () => {
    fc.assert(
      fc.property(practiceStageArb, (stage) => {
        const steps = derivePracticeStepStates(stage);
        expect(steps).toHaveLength(3);
        expect(steps.map((step) => step.index)).toEqual([1, 2, 3]);
        const currentCount = steps.filter((step) => step.isCurrent).length;
        expect(currentCount).toBe(stage === "done" ? 0 : 1);
        const percent = computePracticeProgressPercent(stage);
        expect(percent).toBeGreaterThanOrEqual(0);
        expect(percent).toBeLessThanOrEqual(100);
        if (stage === "done") expect(percent).toBe(100);
      }),
      { seed: propertySeed(20514), numRuns: PROPERTY_RUNS },
    );
  });

  it("practice transitions remain closed over valid stages and replay always resets to pick", () => {
    fc.assert(
      fc.property(practiceStageArb, fc.array(practiceEventArb, { maxLength: 15 }), (initial, events) => {
        let stage = initial;
        for (const event of events) {
          stage = transitionPracticeStage(stage, event);
          expect(["pick", "replying", "confirm", "done"]).toContain(stage);
          if (event.type === "replay") expect(stage).toBe("pick");
        }
      }),
      { seed: propertySeed(20515), numRuns: PROPERTY_RUNS },
    );
  });

  it("echo verification never allows sending when locked, unready, or gated by revocation state", () => {
    const echoInputArb: fc.Arbitrary<EchoVerificationInput> = fc.record({
      hasSeat: fc.boolean(),
      hasGroup: fc.boolean(),
      checking: fc.boolean(),
      unlocked: fc.boolean(),
      ready: fc.boolean(),
      gateState: fc.constantFrom<"clear" | "loading" | "error" | "blocked">("clear", "loading", "error", "blocked"),
      sending: fc.boolean(),
      hasChallenge: fc.boolean(),
      hasReply: fc.boolean(),
      timedOut: fc.boolean(),
      sendError: fc.boolean(),
    });
    fc.assert(
      fc.property(echoInputArb, unicodeText(0, 24), (input, name) => {
        const state = deriveEchoVerificationState(input);
        const meta = echoVerificationMeta(state, name);
        expect(isTriageCopyPlain(meta.label)).toBe(true);
        if (!input.hasSeat || !input.hasGroup || !input.checking || !input.unlocked || !input.ready || input.gateState !== "clear" || input.hasReply || input.sending) {
          expect(meta.canSend).toBe(false);
        }
      }),
      { seed: propertySeed(20516), numRuns: PROPERTY_RUNS },
    );
  });

  it("matchesAssistantEcho is case-insensitive on addresses and rejects mismatched challenges", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^0x[0-9a-f]{8}$/u),
        fc.stringMatching(/^PARLOR-[0-9a-f]{6}$/u),
        fc.stringMatching(/^PARLOR-[0-9a-f]{6}$/u),
        (addr, codeA, codeB) => {
          expect(matchesAssistantEcho(addr.toUpperCase(), addr.toLowerCase(), `  ${codeA}\n`, codeA)).toBe(true);
          expect(matchesAssistantEcho(addr, `${addr}f`, codeA, codeA)).toBe(false);
          if (codeA !== codeB) {
            expect(matchesAssistantEcho(addr, addr, codeB, codeA)).toBe(false);
          }
        },
      ),
      { seed: propertySeed(20517), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortTriageQueue preserves exact id multiset even with duplicate ids", () => {
    fc.assert(
      fc.property(fc.array(sortableItemArb, { maxLength: 35 }), (items) => {
        const sortedIds = sortTriageQueue(items).map((item) => item.id).sort();
        const originalIds = items.map((item) => item.id).sort();
        expect(sortedIds).toEqual(originalIds);
      }),
      { seed: propertySeed(20518), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortTriageQueue produces identical ordering regardless of input permutation when ids are unique", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(sortableItemArb, { selector: (item) => item.id, maxLength: 20 }),
        (items) => {
          const reversed = [...items].reverse();
          expect(sortTriageQueue(items)).toEqual(sortTriageQueue(reversed));
        },
      ),
      { seed: propertySeed(20519), numRuns: PROPERTY_RUNS },
    );
  });

  it("evaluateSnoozeStatus remainingMs decreases monotonically as time moves forward within the window", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_800_000_000_000 }),
        fc.integer({ min: 10_000, max: MAX_SNOOZE_DURATION_MS }),
        fc.integer({ min: 0, max: 10_000 }),
        fc.integer({ min: 0, max: 10_000 }),
        (startMs, durationMs, stepA, stepB) => {
          const win = computeSnoozeWindow(startMs, durationMs);
          const t1 = startMs + Math.min(stepA, stepB);
          const t2 = startMs + Math.max(stepA, stepB);
          expect(evaluateSnoozeStatus(win, t2).remainingMs).toBeLessThanOrEqual(
            evaluateSnoozeStatus(win, t1).remainingMs,
          );
        },
      ),
      { seed: propertySeed(20520), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeUndoWindowState remainingMs and progressRatio decrease monotonically over elapsed time", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_800_000_000_000 }),
        fc.integer({ min: 1_000, max: MAX_UNDO_WINDOW_MS }),
        fc.integer({ min: 0, max: MAX_UNDO_WINDOW_MS }),
        fc.integer({ min: 0, max: MAX_UNDO_WINDOW_MS }),
        (startedAtMs, windowMs, d1, d2) => {
          const first = computeUndoWindowState(startedAtMs, startedAtMs + Math.min(d1, d2), windowMs);
          const second = computeUndoWindowState(startedAtMs, startedAtMs + Math.max(d1, d2), windowMs);
          expect(second.remainingMs).toBeLessThanOrEqual(first.remainingMs);
          expect(second.progressRatio).toBeLessThanOrEqual(first.progressRatio);
        },
      ),
      { seed: propertySeed(20521), numRuns: PROPERTY_RUNS },
    );
  });

  it("truncateCardSummary is idempotent for any valid maxChars", () => {
    fc.assert(
      fc.property(unicodeText(0, 140), fc.integer({ min: 1, max: 90 }), (text, maxChars) => {
        const once = truncateCardSummary(text, maxChars);
        expect(truncateCardSummary(once, maxChars)).toBe(once);
      }),
      { seed: propertySeed(20522), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizeCardSummaryText is idempotent when fallback is plain Chinese", () => {
    fc.assert(
      fc.property(unicodeText(0, 140), fc.integer({ min: 12, max: 80 }), (text, maxChars) => {
        const fallback = "加密对话已就绪，点击进入。";
        const once = sanitizeCardSummaryText(text, fallback, maxChars);
        expect(sanitizeCardSummaryText(once, fallback, maxChars)).toBe(once);
      }),
      { seed: propertySeed(20523), numRuns: PROPERTY_RUNS },
    );
  });

  it("practice transition replay is idempotent from every stage", () => {
    fc.assert(
      fc.property(practiceStageArb, (stage) => {
        const once = transitionPracticeStage(stage, { type: "replay" });
        const twice = transitionPracticeStage(once, { type: "replay" });
        expect(once).toBe("pick");
        expect(twice).toBe("pick");
      }),
      { seed: propertySeed(20524), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatBoundedTriageCount preserves numeric value up to cap and appends plus strictly above cap", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 500 }), fc.integer({ min: 1, max: 200 }), (count, cap) => {
        const label = formatBoundedTriageCount(count, cap);
        if (count <= cap) expect(label).toBe(String(count));
        else expect(label).toBe(`${cap}+`);
      }),
      { seed: propertySeed(20525), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeTriageLanes never treats negative counts as active lanes", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -100, max: 0 }),
        fc.integer({ min: -100, max: 0 }),
        fc.integer({ min: -100, max: 0 }),
        (a, b, c) => {
          const summary = summarizeTriageLanes(a, b, c);
          expect(summary.empty).toBe(true);
          expect(summary.activeLaneCount).toBe(0);
        },
      ),
      { seed: propertySeed(20526), numRuns: PROPERTY_RUNS },
    );
  });

  it("parseTimestampSafe agrees with Date.parse on valid ISO timestamps and rejects whitespace-padded garbage", () => {
    fc.assert(
      fc.property(
        fc.date({ min: new Date("2020-01-01T00:00:00Z"), max: new Date("2035-01-01T00:00:00Z"), noInvalidDate: true }),
        (date) => {
          const iso = date.toISOString();
          expect(parseTimestampSafe(`  ${iso}  `)).toBe(Date.parse(iso));
          expect(parseTimestampSafe("   invalid-date   ")).toBeNull();
        },
      ),
      { seed: propertySeed(20527), numRuns: PROPERTY_RUNS },
    );
  });
});
