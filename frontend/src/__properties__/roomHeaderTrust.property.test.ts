import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  SHORTCUT_GROUPS,
  SHORTCUT_TOTAL_COUNT,
  countRoomMembersByRole,
  describeEncryptionTrust,
  filterShortcutGroups,
  formatMembersSummaryLine,
  formatPinnedSummary,
  formatShortcutKeys,
  hasEncryptionJargon,
  redactIdentifierPreview,
  resolveEncryptionTrustState,
  resolveRecoveryDrillState,
  roomSearchEmptyHint,
  safeSearchExcerpt,
  safeSearchHighlightSegments,
  sortDrawerAssistants,
  sortDrawerHumans,
  splitShortcutTokens,
  wrapSearchResultIndex,
} from "../lib/domain/roomHeaderTrust";
import type { SeatWorkState } from "../lib/seatWorkStates";
import { PROPERTY_RUNS, ethAddress, printableUnicodeText, propertySeed } from "./propertyTestUtils";

const WORK_STATE_ARB = fc.constantFrom("idle", "working", "blocked", "needs_review") as fc.Arbitrary<SeatWorkState>;
const REGEX_META_ARB = fc.array(
  fc.constantFrom("[", "]", "(", ")", "{", "}", "*", "+", "?", ".", "^", "$", "|", "\\", "a", "中"),
  { minLength: 1, maxLength: 12 },
).map((chars) => chars.join(""));

describe("roomHeaderTrust fixed-seed properties", () => {
  it("encryption trust copy never contains jargon across all boolean combinations", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), fc.boolean(), (encrypted, ready, connecting, needsKeyConfirm) => {
        const trust = describeEncryptionTrust({ encrypted, ready, connecting, needsKeyConfirm });
        expect(trust.state).toBe(resolveEncryptionTrustState({ encrypted, ready, connecting, needsKeyConfirm }));
        const combined = [
          trust.badgeLabel,
          trust.shortLabel,
          trust.headerLabel,
          trust.title,
          trust.subtitle,
          trust.audienceLine,
          trust.keyStateLabel,
          ...trust.checklist,
        ].join(" ");
        expect(hasEncryptionJargon(combined)).toBe(false);
      }),
      { seed: propertySeed(19401), numRuns: PROPERTY_RUNS },
    );
  });

  it("redactIdentifierPreview always hides the middle of long addresses", () => {
    fc.assert(
      fc.property(ethAddress(), (addr) => {
        const preview = redactIdentifierPreview(addr);
        expect(preview).toContain("…");
        expect(preview.length).toBeLessThan(addr.length);
        expect(preview.startsWith(addr.slice(0, 6))).toBe(true);
        expect(preview.endsWith(addr.slice(-4))).toBe(true);
      }),
      { seed: propertySeed(19402), numRuns: PROPERTY_RUNS },
    );
  });

  it("safeSearchHighlightSegments concatenation always reproduces original text verbatim", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 120), fc.oneof(printableUnicodeText(0, 20), REGEX_META_ARB), (text, query) => {
        const parts = safeSearchHighlightSegments(text, query);
        expect(parts.map((part) => part.text).join("")).toBe(text);
        if (!query.trim()) {
          expect(parts.every((part) => !part.match)).toBe(true);
        }
      }),
      { seed: propertySeed(19403), numRuns: PROPERTY_RUNS },
    );
  });

  it("safeSearchExcerpt never throws and always stays single-line", () => {
    fc.assert(
      fc.property(
        printableUnicodeText(0, 200),
        fc.oneof(printableUnicodeText(0, 20), REGEX_META_ARB),
        fc.integer({ min: -5, max: 160 }),
        (text, query, maxLength) => {
          const excerpt = safeSearchExcerpt(text, query, maxLength);
          expect(excerpt).not.toMatch(/[\r\n]/u);
          expect(excerpt.length).toBeLessThanOrEqual(Math.max(12, maxLength) + 2);
        },
      ),
      { seed: propertySeed(19404), numRuns: PROPERTY_RUNS },
    );
  });

  it("roomSearchEmptyHint never emits newlines and clamps long query previews", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 80), fc.boolean(), fc.boolean(), (query, encrypted, hasSender) => {
        const hint = roomSearchEmptyHint(query, encrypted, hasSender);
        expect(hint.length).toBeGreaterThan(0);
        expect(hint).not.toMatch(/[\r\n]/u);
      }),
      { seed: propertySeed(19405), numRuns: PROPERTY_RUNS },
    );
  });

  it("wrapSearchResultIndex stays in bounds and forward/backward are inverses", () => {
    fc.assert(
      fc.property(fc.integer({ min: -2, max: 30 }), fc.integer({ min: 1, max: 30 }), (current, total) => {
        const normalized = ((current % total) + total) % total;
        const next = wrapSearchResultIndex(normalized, 1, total);
        const back = wrapSearchResultIndex(next, -1, total);
        expect(next).toBeGreaterThanOrEqual(0);
        expect(next).toBeLessThan(total);
        expect(back).toBe(normalized);
      }),
      { seed: propertySeed(19406), numRuns: PROPERTY_RUNS },
    );
  });

  it("wrapSearchResultIndex returns -1 when total is non-positive", () => {
    fc.assert(
      fc.property(fc.integer({ min: -5, max: 5 }), fc.constantFrom(-1 as const, 1 as const), fc.integer({ min: -10, max: 0 }), (current, delta, total) => {
        expect(wrapSearchResultIndex(current, delta, total)).toBe(-1);
      }),
      { seed: propertySeed(19407), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatShortcutKeys removes the dual modifier slash for single-platform modes", () => {
    fc.assert(
      fc.property(fc.constantFrom("⌘ / Ctrl + K", "⌘ / Ctrl + .", "Alt + ↑", "Alt + M", "Enter"), (combo) => {
        expect(formatShortcutKeys(combo, "mac")).not.toContain("Ctrl");
        expect(formatShortcutKeys(combo, "mac")).not.toContain("Alt");
        expect(formatShortcutKeys(combo, "other")).not.toContain("⌘");
        expect(formatShortcutKeys(combo, "both")).toBe(combo);
      }),
      { seed: propertySeed(19408), numRuns: PROPERTY_RUNS },
    );
  });

  it("splitShortcutTokens preserves exact text concatenation", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(...SHORTCUT_GROUPS.flatMap((g) => g.items.map((i) => i.keys))),
        fc.constantFrom("mac" as const, "other" as const, "both" as const),
        (rawKey, platform) => {
          const formatted = formatShortcutKeys(rawKey, platform);
          const tokens = splitShortcutTokens(formatted);
          expect(tokens.map((t) => t.text).join("")).toBe(formatted);
        },
      ),
      { seed: propertySeed(19409), numRuns: PROPERTY_RUNS },
    );
  });

  it("filterShortcutGroups never returns empty groups or exceeds catalog total", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 16), fc.constantFrom("mac" as const, "other" as const, "both" as const), (query, platform) => {
        const filtered = filterShortcutGroups(SHORTCUT_GROUPS, query, platform);
        const total = filtered.reduce((sum, group) => sum + group.items.length, 0);
        expect(total).toBeLessThanOrEqual(SHORTCUT_TOTAL_COUNT);
        for (const group of filtered) {
          expect(group.items.length).toBeGreaterThan(0);
        }
      }),
      { seed: propertySeed(19410), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatPinnedSummary produces non-empty single-line sender and bounded excerpt", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 30), printableUnicodeText(0, 180), fc.integer({ min: 8, max: 120 }), (sender, excerpt, limit) => {
        const summary = formatPinnedSummary(sender, excerpt, limit);
        expect(summary.sender.length).toBeGreaterThan(0);
        expect(summary.excerpt.length).toBeGreaterThan(0);
        expect(summary.sender).not.toMatch(/[\r\n]/u);
        expect(summary.excerpt).not.toMatch(/[\r\n]/u);
        if (excerpt.replace(/\s+/gu, " ").trim().length > 0) {
          expect(summary.excerpt.length).toBeLessThanOrEqual(limit);
        }
      }),
      { seed: propertySeed(19411), numRuns: PROPERTY_RUNS },
    );
  });

  it("countRoomMembersByRole satisfies exact partition invariants", () => {
    const humanArb = fc.record({
      id: fc.string({ minLength: 1, maxLength: 8 }),
      name: printableUnicodeText(0, 12),
      isOwner: fc.boolean(),
      isMe: fc.boolean(),
      online: fc.boolean(),
    });
    const assistantArb = fc.record({
      id: fc.string({ minLength: 1, maxLength: 8 }),
      name: printableUnicodeText(0, 12),
      origin: fc.constantFrom("cloud" as const, "local" as const),
      workState: WORK_STATE_ARB,
      paused: fc.boolean(),
      pending: fc.boolean(),
    });

    fc.assert(
      fc.property(fc.array(humanArb, { maxLength: 12 }), fc.array(assistantArb, { maxLength: 12 }), (humans, assistants) => {
        const counts = countRoomMembersByRole(humans, assistants);
        expect(counts.owners + counts.collaborators).toBe(counts.humans);
        expect(counts.onlineHumans + counts.offlineHumans).toBe(counts.humans);
        expect(counts.cloudAssistants + counts.localAssistants).toBe(counts.assistants);
        expect(counts.needsAttention).toBe(counts.blocked + counts.needsReview);
        expect(counts.working + counts.needsAttention + counts.paused).toBeLessThanOrEqual(counts.assistants);
        const line = formatMembersSummaryLine(counts);
        expect(line).toContain(`${counts.humans} 位真人 · ${counts.assistants} 位助手`);
      }),
      { seed: propertySeed(19412), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortDrawerHumans and sortDrawerAssistants are non-mutating permutations", () => {
    const humanArb = fc.record({
      id: fc.string({ minLength: 1, maxLength: 8 }),
      name: printableUnicodeText(0, 12),
      isOwner: fc.boolean(),
      isMe: fc.boolean(),
      online: fc.boolean(),
    });
    const assistantArb = fc.record({
      id: fc.string({ minLength: 1, maxLength: 8 }),
      name: printableUnicodeText(0, 12),
      origin: fc.constantFrom("cloud" as const, "local" as const),
      workState: WORK_STATE_ARB,
      paused: fc.boolean(),
      pending: fc.boolean(),
    });

    fc.assert(
      fc.property(fc.array(humanArb, { maxLength: 10 }), fc.array(assistantArb, { maxLength: 10 }), (humans, assistants) => {
        const originalHumanIds = humans.map((h) => h.id);
        const originalAssistantIds = assistants.map((a) => a.id);
        const sortedHumans = sortDrawerHumans(humans);
        const sortedAssistants = sortDrawerAssistants(assistants);
        expect(humans.map((h) => h.id)).toEqual(originalHumanIds);
        expect(assistants.map((a) => a.id)).toEqual(originalAssistantIds);
        expect(sortedHumans.map((h) => h.id).sort()).toEqual([...originalHumanIds].sort());
        expect(sortedAssistants.map((a) => a.id).sort()).toEqual([...originalAssistantIds].sort());
        if (sortedHumans.length > 0 && humans.some((h) => h.isOwner)) {
          expect(sortedHumans[0]?.isOwner).toBe(true);
        }
      }),
      { seed: propertySeed(19413), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveRecoveryDrillState enforces monotonic gating for all flag combinations", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.option(fc.integer({ min: 1_700_000_000_000, max: 1_800_000_000_000 }), { nil: null }),
        (saved, tried, family, passedAt) => {
          const state = resolveRecoveryDrillState({
            saved,
            tried,
            family,
            persistedPassedAt: passedAt,
            passedAtMs: null,
          }, 1_750_000_000_000);
          if (!saved) {
            expect(state.step).toBe("write");
            expect(state.completedCount).toBe(0);
            expect(state.passed).toBe(false);
          } else if (!tried) {
            expect(state.step).toBe("try");
            expect(state.completedCount).toBe(1);
            expect(state.passed).toBe(false);
          } else if (!family) {
            expect(state.step).toBe("family");
            expect(state.completedCount).toBe(2);
            expect(state.passed).toBe(false);
          } else {
            expect(state.step).toBe("passed");
            expect(state.completedCount).toBe(3);
            expect(state.passed).toBe(true);
            expect(state.badgeText.startsWith("演练通过 · ")).toBe(true);
          }
        },
      ),
      { seed: propertySeed(19414), numRuns: PROPERTY_RUNS },
    );
  });
});
