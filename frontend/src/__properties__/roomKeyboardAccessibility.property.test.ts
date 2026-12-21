import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  clampRailWidth,
  computeDraggedRailWidth,
  computeRailHueBucket,
  extractRailInitial,
  formatRailResizeAnnouncement,
  getRailHuePaletteEntry,
  isRailViewportSafe,
  parseStoredRailWidth,
  RAIL_DEFAULT_WIDTH,
  RAIL_HUE_BUCKETS,
  RAIL_MAX_WIDTH,
  RAIL_MIN_WIDTH,
  resolveNextSectionIndex,
  resolveRovingFocusIndex,
  resolveTabTrapIndex,
  serializeRailWidth,
  stepRailWidthByKey,
} from "../lib/domain/roomKeyboardAccessibility";
import { printableUnicodeText, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

describe("Wave 202C room keyboard accessibility properties", () => {
  it("clampRailWidth always yields an integer within [min, max]", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.double({ noNaN: false, noDefaultInfinity: false }),
          fc.integer({ min: -10000, max: 10000 }),
        ),
        (raw) => {
          const out = clampRailWidth(raw);
          expect(Number.isInteger(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(RAIL_MIN_WIDTH);
          expect(out).toBeLessThanOrEqual(RAIL_MAX_WIDTH);
          expect(clampRailWidth(out)).toBe(out);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20201) },
    );
  });

  it("clampRailWidth preserves viewport safety when viewport fits min + stage", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -500, max: 2500, noNaN: false }),
        fc.integer({ min: 544, max: 2560 }),
        (rawWidth, viewportWidth) => {
          const clamped = clampRailWidth(rawWidth, { viewportWidth });
          expect(isRailViewportSafe(clamped, viewportWidth)).toBe(true);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20202) },
    );
  });

  it("parseStoredRailWidth always returns a safe clamped integer", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.string(), fc.constant(null), fc.constant(undefined), fc.integer()),
        (raw) => {
          const parsed = parseStoredRailWidth(raw);
          expect(Number.isInteger(parsed)).toBe(true);
          expect(parsed).toBeGreaterThanOrEqual(RAIL_MIN_WIDTH);
          expect(parsed).toBeLessThanOrEqual(RAIL_MAX_WIDTH);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20203) },
    );
  });

  it("serializeRailWidth and parseStoredRailWidth round-trip cleanly", () => {
    fc.assert(
      fc.property(fc.integer({ min: RAIL_MIN_WIDTH, max: RAIL_MAX_WIDTH }), (width) => {
        const serialized = serializeRailWidth(width);
        if (width === RAIL_DEFAULT_WIDTH) {
          expect(serialized).toBeNull();
          expect(parseStoredRailWidth(serialized)).toBe(RAIL_DEFAULT_WIDTH);
        } else {
          expect(serialized).toBe(String(width));
          expect(parseStoredRailWidth(serialized)).toBe(width);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20204) },
    );
  });

  it("computeDraggedRailWidth is bounded and invariant under zero delta", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: RAIL_MIN_WIDTH, max: RAIL_MAX_WIDTH }),
        fc.integer({ min: -2000, max: 4000 }),
        fc.integer({ min: -2000, max: 4000 }),
        (startWidth, startX, currentX) => {
          const out = computeDraggedRailWidth(startWidth, startX, currentX);
          expect(out).toBeGreaterThanOrEqual(RAIL_MIN_WIDTH);
          expect(out).toBeLessThanOrEqual(RAIL_MAX_WIDTH);
          expect(computeDraggedRailWidth(startWidth, startX, startX)).toBe(startWidth);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20205) },
    );
  });

  it("stepRailWidthByKey is monotone for ArrowLeft/ArrowRight and bounded", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -100, max: 1000 }),
        fc.boolean(),
        (width, altKey) => {
          const clamped = clampRailWidth(width);
          const left = stepRailWidthByKey(width, "ArrowLeft", { altKey });
          const right = stepRailWidthByKey(width, "ArrowRight", { altKey });
          expect(left.handled).toBe(true);
          expect(right.handled).toBe(true);
          expect(left.width).toBeLessThanOrEqual(clamped);
          expect(right.width).toBeGreaterThanOrEqual(clamped);
          expect(left.width).toBeGreaterThanOrEqual(RAIL_MIN_WIDTH);
          expect(right.width).toBeLessThanOrEqual(RAIL_MAX_WIDTH);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20206) },
    );
  });

  it("stepRailWidthByKey ignores composing and modifier-hijacked events", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: RAIL_MIN_WIDTH, max: RAIL_MAX_WIDTH }),
        fc.constantFrom("ArrowLeft", "ArrowRight", "Home", "End"),
        fc.constantFrom(
          { isComposing: true },
          { keyCode: 229 },
          { ctrlKey: true },
          { metaKey: true },
        ),
        (width, key, modifiers) => {
          const result = stepRailWidthByKey(width, key, modifiers);
          expect(result.handled).toBe(false);
          expect(result.width).toBe(width);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20207) },
    );
  });

  it("resolveNextSectionIndex forward then reverse returns the original valid index", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 50 }),
        fc.integer({ min: 0, max: 49 }),
        (count, rawCurrent) => {
          const current = rawCurrent % count;
          const forward = resolveNextSectionIndex(current, count, false);
          expect(forward).toBeGreaterThanOrEqual(0);
          expect(forward).toBeLessThan(count);
          expect(resolveNextSectionIndex(forward, count, true)).toBe(current);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20208) },
    );
  });

  it("resolveNextSectionIndex always returns -1 for non-positive or non-finite count", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -20, max: 20 }),
        fc.constantFrom(0, -1, -100, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY),
        fc.boolean(),
        (current, count, reverse) => {
          expect(resolveNextSectionIndex(current, count, reverse)).toBe(-1);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20209) },
    );
  });

  it("resolveRovingFocusIndex never lands on a disabled index", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 24 }),
        fc.integer({ min: -2, max: 25 }),
        fc.constantFrom("ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"),
        fc.array(fc.integer({ min: 0, max: 23 }), { maxLength: 10 }),
        fc.boolean(),
        (count, current, key, disabledList, wrap) => {
          const disabledIndices = new Set(disabledList.filter((i) => i < count));
          const next = resolveRovingFocusIndex(current, count, key, { disabledIndices, wrap });
          if (next !== -1) {
            expect(next).toBeGreaterThanOrEqual(0);
            expect(next).toBeLessThan(count);
            expect(disabledIndices.has(next)).toBe(false);
          } else {
            expect(disabledIndices.size).toBe(count);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20210) },
    );
  });

  it("resolveTabTrapIndex always wraps cleanly onto an enabled element", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 20 }),
        fc.integer({ min: -2, max: 22 }),
        fc.boolean(),
        fc.array(fc.integer({ min: 0, max: 19 }), { maxLength: 8 }),
        (count, current, shiftKey, disabledList) => {
          const disabledIndices = new Set(disabledList.filter((i) => i < count));
          const next = resolveTabTrapIndex(current, count, shiftKey, disabledIndices);
          if (disabledIndices.size === count) {
            expect(next).toBe(-1);
          } else {
            expect(next).toBeGreaterThanOrEqual(0);
            expect(next).toBeLessThan(count);
            expect(disabledIndices.has(next)).toBe(false);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20211) },
    );
  });

  it("computeRailHueBucket is deterministic, bounded, and safe on arbitrary unicode", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 80), (roomId) => {
        const bucket = computeRailHueBucket(roomId);
        expect(Number.isInteger(bucket)).toBe(true);
        expect(bucket).toBeGreaterThanOrEqual(0);
        expect(bucket).toBeLessThan(RAIL_HUE_BUCKETS);
        expect(computeRailHueBucket(roomId)).toBe(bucket);
        expect(getRailHuePaletteEntry(bucket).bucket).toBe(bucket);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20212) },
    );
  });

  it("extractRailInitial is idempotent and empty iff trimmed input is empty", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 40), (name) => {
        const initial = extractRailInitial(name);
        if (!name.trim()) {
          expect(initial).toBe("");
        } else {
          expect(initial.length).toBeGreaterThan(0);
          expect(extractRailInitial(initial)).toBe(initial);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20213) },
    );
  });

  it("formatRailResizeAnnouncement always produces plain Chinese with pixel count", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false }), (raw) => {
        const msg = formatRailResizeAnnouncement(raw);
        expect(msg).toContain("侧栏");
        expect(msg).toContain("像素");
        expect(msg).not.toMatch(/NaN|Infinity|undefined/);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20214) },
    );
  });

  it("stepRailWidthByKey Home and End are idempotent", () => {
    fc.assert(
      fc.property(fc.integer({ min: -200, max: 1200 }), (raw) => {
        const home1 = stepRailWidthByKey(raw, "Home").width;
        const home2 = stepRailWidthByKey(home1, "Home").width;
        const end1 = stepRailWidthByKey(raw, "End").width;
        const end2 = stepRailWidthByKey(end1, "End").width;
        expect(home1).toBe(home2);
        expect(home1).toBe(RAIL_DEFAULT_WIDTH);
        expect(end1).toBe(end2);
        expect(end1).toBe(RAIL_MAX_WIDTH);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20215) },
    );
  });

  it("stepRailWidthByKey ArrowRight then ArrowLeft restores interior width", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: RAIL_MIN_WIDTH + 8, max: RAIL_MAX_WIDTH - 8 }),
        fc.boolean(),
        (width, altKey) => {
          const right = stepRailWidthByKey(width, "ArrowRight", { altKey }).width;
          const back = stepRailWidthByKey(right, "ArrowLeft", { altKey }).width;
          expect(back).toBe(width);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20216) },
    );
  });

  it("computeDraggedRailWidth is invariant under equal coordinate shift", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: RAIL_MIN_WIDTH, max: RAIL_MAX_WIDTH }),
        fc.integer({ min: -500, max: 500 }),
        fc.integer({ min: -500, max: 500 }),
        fc.integer({ min: -500, max: 500 }),
        (startWidth, startX, currentX, shift) => {
          expect(computeDraggedRailWidth(startWidth, startX, currentX)).toBe(
            computeDraggedRailWidth(startWidth, startX + shift, currentX + shift),
          );
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20217) },
    );
  });

  it("resolveRovingFocusIndex Home is always <= End when any item is enabled", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 20 }),
        fc.array(fc.integer({ min: 0, max: 19 }), { maxLength: 10 }),
        (count, disabledList) => {
          const disabledIndices = new Set(disabledList.filter((i) => i < count));
          const home = resolveRovingFocusIndex(-1, count, "Home", { disabledIndices });
          const end = resolveRovingFocusIndex(-1, count, "End", { disabledIndices });
          if (disabledIndices.size === count) {
            expect(home).toBe(-1);
            expect(end).toBe(-1);
          } else {
            expect(home).toBeGreaterThanOrEqual(0);
            expect(end).toBeGreaterThanOrEqual(home);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20218) },
    );
  });

  it("resolveTabTrapIndex forward then reverse restores enabled index", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 16 }),
        fc.integer({ min: 0, max: 15 }),
        fc.array(fc.integer({ min: 0, max: 15 }), { maxLength: 8 }),
        (count, rawCurrent, disabledList) => {
          const disabledIndices = new Set(disabledList.filter((i) => i < count));
          const current = rawCurrent % count;
          if (disabledIndices.has(current)) return;
          const next = resolveTabTrapIndex(current, count, false, disabledIndices);
          expect(resolveTabTrapIndex(next, count, true, disabledIndices)).toBe(current);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20219) },
    );
  });

  it("getRailHuePaletteEntry never returns undefined for arbitrary numeric inputs", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false, noDefaultInfinity: false }), (raw) => {
        const entry = getRailHuePaletteEntry(raw);
        expect(entry).toBeDefined();
        expect(entry.bucket).toBeGreaterThanOrEqual(0);
        expect(entry.bucket).toBeLessThan(RAIL_HUE_BUCKETS);
        expect(entry.className).toBe(`app-rail__avatar--h${entry.bucket}`);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20220) },
    );
  });
});
