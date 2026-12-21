import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  classifyAttachmentKind,
  classifyStallSeverity,
  estimateCjkReadableWidth,
  formatAttachmentBytes,
  formatStallDurationZh,
  HEADER_TOUCH_TARGET_PX,
  isCompactMobileHeaderWidth,
  measureRoomTitleBudgetPx,
  MOBILE_COMMAND_PRIORITY,
  MOBILE_COMPACT_HEADER_MAX_PX,
  MOBILE_HEADER_LEFT_CHROME_PX,
  MOBILE_HEADER_RIGHT_PAD_PX,
  mobileCommandStatusLabel,
  mobileCommandTone,
  nextDeferredCommandIds,
  normalizeMobileCommandQueue,
  planRoomHeaderActions,
  sanitizeAttachmentHint,
  STALL_BRIEF_MAX_MS,
  STALL_MODERATE_MAX_MS,
  stalledRecoveryGuidance,
  truncateAttachmentFileName,
  type MobileCommandKindLike,
} from "../lib/domain/mobileDeckHeaderLayout";

const COMMAND_KIND_ARB = fc.constantFrom<MobileCommandKindLike>("unlock", "blocked", "decide", "review", "reply");
const COMMAND_ARB = fc.record({
  id: fc.string({ minLength: 1, maxLength: 12 }),
  kind: COMMAND_KIND_ARB,
  label: fc.string({ minLength: 1, maxLength: 18 }),
});

describe("mobileDeckHeaderLayout property invariants (fixed seed)", () => {
  it("header plan always accounts for the exact viewport width across 320..1440px", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 320, max: 1440 }),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (viewportWidth, hasChecklist, hasQuietControl, hasMembers, hasInvite, hasNotify) => {
          const plan = planRoomHeaderActions({
            viewportWidth,
            hasChecklist,
            hasQuietControl,
            hasMembers,
            hasInvite,
            hasNotify,
          });
          const leftPad = viewportWidth <= 767 ? MOBILE_HEADER_LEFT_CHROME_PX : 28;
          const rightPad = viewportWidth <= 767 ? MOBILE_HEADER_RIGHT_PAD_PX : 16;
          expect(plan.reservedRightPx).toBeGreaterThanOrEqual(0);
          expect(plan.titleBudgetPx).toBeGreaterThanOrEqual(0);
          expect(leftPad + rightPad + plan.reservedRightPx + plan.titleBudgetPx).toBe(viewportWidth);
        },
      ),
      { seed: 203_001, numRuns: 80 },
    );
  });

  it("compact mode activates iff viewport width is within 1..480px", () => {
    fc.assert(
      fc.property(fc.integer({ min: -500, max: 2000 }), (width) => {
        const expected = width > 0 && width <= MOBILE_COMPACT_HEADER_MAX_PX;
        expect(isCompactMobileHeaderWidth(width)).toBe(expected);
      }),
      { seed: 203_002, numRuns: 60 },
    );
  });

  it("compact mobile headers never show more than 3 icon controls and keep search + inspector", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 320, max: MOBILE_COMPACT_HEADER_MAX_PX }),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (viewportWidth, hasChecklist, hasQuietControl, hasMembers, hasInvite) => {
          const plan = planRoomHeaderActions({
            viewportWidth,
            hasChecklist,
            hasQuietControl,
            hasMembers,
            hasInvite,
          });
          expect(plan.compact).toBe(true);
          expect(plan.visibleIds.length).toBeLessThanOrEqual(3);
          expect(plan.visibleIds).toContain("search");
          expect(plan.visibleIds).toContain("inspector");
          expect(plan.reservedRightPx).toBe(plan.visibleIds.length * HEADER_TOUCH_TARGET_PX);
        },
      ),
      { seed: 203_003, numRuns: 60 },
    );
  });

  it("visibleIds and overflowIds are always disjoint with no duplicates", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 320, max: 1440 }),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (viewportWidth, hasChecklist, hasQuietControl, hasMembers, hasInvite) => {
          const plan = planRoomHeaderActions({
            viewportWidth,
            hasChecklist,
            hasQuietControl,
            hasMembers,
            hasInvite,
          });
          const visibleSet = new Set(plan.visibleIds);
          const overflowSet = new Set(plan.overflowIds);
          expect(visibleSet.size).toBe(plan.visibleIds.length);
          expect(overflowSet.size).toBe(plan.overflowIds.length);
          for (const id of overflowSet) {
            expect(visibleSet.has(id)).toBe(false);
          }
        },
      ),
      { seed: 203_004, numRuns: 60 },
    );
  });

  it("390px compact header reserves strictly less chrome than uncollapsed tablet mode", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        (hasChecklist, hasQuietControl) => {
          const compact = planRoomHeaderActions({
            viewportWidth: 390,
            hasChecklist,
            hasQuietControl,
            hasMembers: true,
            hasInvite: true,
          });
          const uncollapsed = planRoomHeaderActions({
            viewportWidth: 500,
            hasChecklist,
            hasQuietControl,
            hasMembers: true,
            hasInvite: true,
          });
          expect(compact.reservedRightPx).toBeLessThan(uncollapsed.reservedRightPx);
        },
      ),
      { seed: 203_005, numRuns: 20 },
    );
  });

  it("title budget is monotonically non-decreasing in viewport width", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1200 }),
        fc.integer({ min: 0, max: 400 }),
        fc.array(fc.integer({ min: 0, max: 120 }), { maxLength: 6 }),
        (baseWidth, delta, widths) => {
          expect(measureRoomTitleBudgetPx(baseWidth + delta, widths))
            .toBeGreaterThanOrEqual(measureRoomTitleBudgetPx(baseWidth, widths));
        },
      ),
      { seed: 203_006, numRuns: 60 },
    );
  });

  it("estimateCjkReadableWidth is always non-negative and zero for whitespace", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), fc.integer({ min: 10, max: 32 }), (text, fontSize) => {
        const w = estimateCjkReadableWidth(text, fontSize);
        expect(w).toBeGreaterThanOrEqual(0);
        if (sanitizeAttachmentHint(text) === "") {
          expect(w).toBe(0);
        }
      }),
      { seed: 203_007, numRuns: 60 },
    );
  });

  it("normalizeMobileCommandQueue always deduplicates IDs and sorts non-decreasing priority", () => {
    fc.assert(
      fc.property(
        fc.array(COMMAND_ARB, { maxLength: 20 }),
        fc.array(fc.string({ maxLength: 12 }), { maxLength: 10 }),
        fc.array(fc.string({ maxLength: 12 }), { maxLength: 10 }),
        (actions, completedIds, deferredIds) => {
          const result = normalizeMobileCommandQueue(actions, completedIds, deferredIds);
          const ids = result.uniqueVisible.map((item) => item.id);
          expect(new Set(ids).size).toBe(ids.length);
          expect(result.total).toBe(ids.length);
          expect(result.queued).toBe(result.total > 1);
          expect(result.remaining).toBe(Math.max(0, result.total - 1));
          const completedSet = new Set(completedIds.filter((id) => id.length > 0));
          for (const item of result.uniqueVisible) {
            expect(completedSet.has(item.id)).toBe(false);
          }
          for (let i = 1; i < result.uniqueVisible.length; i += 1) {
            expect(MOBILE_COMMAND_PRIORITY[result.uniqueVisible[i].kind])
              .toBeGreaterThanOrEqual(MOBILE_COMMAND_PRIORITY[result.uniqueVisible[i - 1].kind]);
          }
          if (result.total === 0) {
            expect(result.active).toBeNull();
          } else {
            expect(result.active).not.toBeNull();
            expect(ids).toContain(result.active?.id);
          }
        },
      ),
      { seed: 203_008, numRuns: 80 },
    );
  });

  it("nextDeferredCommandIds always returns a strict subset of unique visible IDs", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 0, maxLength: 8 }),
        fc.array(fc.string({ minLength: 1, maxLength: 8 }), { maxLength: 10 }),
        fc.integer({ min: 0, max: 10 }),
        (visibleIds, deferredIds, activeIndex) => {
          const activeId = visibleIds.length > 0 ? visibleIds[activeIndex % visibleIds.length] : "none";
          const next = nextDeferredCommandIds(visibleIds, deferredIds, activeId);
          expect(new Set(next).size).toBe(next.length);
          if (visibleIds.length <= 1) {
            expect(next).toEqual([]);
          } else {
            expect(next.length).toBeLessThan(visibleIds.length);
            for (const id of next) {
              expect(visibleIds).toContain(id);
            }
          }
        },
      ),
      { seed: 203_009, numRuns: 80 },
    );
  });

  it("cycling through a multi-item command queue visits every item exactly once before resetting", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 2, maxLength: 7 }),
        (ids) => {
          let deferred: readonly string[] = [];
          const visited: string[] = [];
          for (let step = 0; step < ids.length; step += 1) {
            const active = ids.find((id) => !deferred.includes(id));
            expect(active).toBeDefined();
            if (!active) break;
            visited.push(active);
            deferred = nextDeferredCommandIds(ids, deferred, active);
          }
          expect(visited).toEqual(ids);
          expect(deferred).toEqual([]);
        },
      ),
      { seed: 203_010, numRuns: 60 },
    );
  });

  it("mobileCommandTone and mobileCommandStatusLabel never throw or emit jargon", () => {
    fc.assert(
      fc.property(COMMAND_KIND_ARB, (kind) => {
        expect(["jade", "attn", "neutral"]).toContain(mobileCommandTone(kind));
        const label = mobileCommandStatusLabel(kind);
        expect(label.length).toBeGreaterThan(0);
        expect(label).not.toMatch(/XMTP|AES|SHA|blob|http|stack/iu);
      }),
      { seed: 203_011, numRuns: 30 },
    );
  });

  it("stall severity is monotone non-decreasing across elapsedMs", () => {
    const rank = { brief: 0, moderate: 1, extended: 2 } as const;
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_000_000 }),
        fc.integer({ min: 0, max: 1_000_000 }),
        (base, delta) => {
          expect(rank[classifyStallSeverity(base + delta)]).toBeGreaterThanOrEqual(rank[classifyStallSeverity(base)]);
        },
      ),
      { seed: 203_012, numRuns: 80 },
    );
  });

  it("stalledRecoveryGuidance tone matches severity and stays free of crash jargon", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -10_000, max: 10_000_000 }),
        fc.string({ maxLength: 24 }),
        (elapsedMs, name) => {
          const g = stalledRecoveryGuidance(elapsedMs, name);
          if (elapsedMs < STALL_BRIEF_MAX_MS) {
            expect(g.severity).toBe("brief");
            expect(g.tone).toBe("neutral");
          } else if (elapsedMs < STALL_MODERATE_MAX_MS) {
            expect(g.severity).toBe("moderate");
            expect(g.tone).toBe("attn");
          } else {
            expect(g.severity).toBe("extended");
            expect(g.tone).toBe("attn");
          }
          expect(`${g.headline} ${g.detail}`).not.toMatch(/崩溃|致命|crash|fatal|HTTP 500|stack/iu);
          expect(g.headline).not.toMatch(/[\u0000-\u001F\u202A-\u202E]/u);
        },
      ),
      { seed: 203_013, numRuns: 80 },
    );
  });

  it("formatStallDurationZh always yields non-empty text for any number", () => {
    fc.assert(
      fc.property(fc.double({ noDefaultInfinity: false, noNaN: false }), (ms) => {
        const text = formatStallDurationZh(ms);
        expect(text.length).toBeGreaterThan(0);
      }),
      { seed: 203_014, numRuns: 60 },
    );
  });

  it("formatAttachmentBytes always yields a valid unit suffix and never NaN/Infinity", () => {
    fc.assert(
      fc.property(fc.double({ noDefaultInfinity: false, noNaN: false }), (bytes) => {
        const formatted = formatAttachmentBytes(bytes);
        expect(formatted).toMatch(/^\d+(?:\.\d)? (?:B|KB|MB|GB)$/u);
        expect(formatted).not.toMatch(/NaN|Infinity|-/u);
      }),
      { seed: 203_015, numRuns: 80 },
    );
  });

  it("classifyAttachmentKind always returns one of the five supported kinds", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 40 }), fc.string({ maxLength: 40 }), (mime, fileName) => {
        const kind = classifyAttachmentKind(mime, fileName);
        expect(["image", "pdf", "code_patch", "document", "file"]).toContain(kind);
      }),
      { seed: 203_016, numRuns: 80 },
    );
  });

  it("truncateAttachmentFileName strips slashes, control, and bidi chars and respects maxChars", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 100 }),
        fc.integer({ min: 8, max: 60 }),
        (fileName, maxChars) => {
          const out = truncateAttachmentFileName(fileName, maxChars);
          expect(out.length).toBeGreaterThan(0);
          expect(Array.from(out).length).toBeLessThanOrEqual(maxChars);
          expect(out).not.toMatch(/[\\/]/u);
          expect(out).not.toMatch(/[\u0000-\u001F\u007F-\u009F\u200E\u200F\u202A-\u202E\u2066-\u2069]/u);
        },
      ),
      { seed: 203_017, numRuns: 100 },
    );
  });

  it("sanitizeAttachmentHint is idempotent", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), (input) => {
        const once = sanitizeAttachmentHint(input);
        expect(sanitizeAttachmentHint(once)).toBe(once);
      }),
      { seed: 203_018, numRuns: 80 },
    );
  });

  it("truncateAttachmentFileName preserves safe short extensions when truncating", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 20, maxLength: 80 }).filter((s) => !s.includes("/") && !s.includes("\\") && !s.includes(".")),
        fc.constantFrom(".pdf", ".png", ".patch", ".md", ".txt"),
        fc.integer({ min: 14, max: 30 }),
        (stem, ext, maxChars) => {
          const cleanStem = sanitizeAttachmentHint(stem);
          if (cleanStem.length < maxChars) return;
          const out = truncateAttachmentFileName(`${cleanStem}${ext}`, maxChars);
          expect(out.endsWith(ext)).toBe(true);
          expect(out).toContain("…");
        },
      ),
      { seed: 203_019, numRuns: 60 },
    );
  });

  it("image MIME always classifies as image regardless of filename", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("image/png", "image/jpeg", "image/webp", "image/gif", "IMAGE/AVIF"),
        fc.string({ maxLength: 24 }),
        (mime, fileName) => {
          expect(classifyAttachmentKind(mime, fileName)).toBe("image");
        },
      ),
      { seed: 203_020, numRuns: 40 },
    );
  });
});
