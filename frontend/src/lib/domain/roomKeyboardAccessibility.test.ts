import { describe, expect, it } from "vitest";
import {
  clampRailWidth,
  computeDraggedRailWidth,
  computeRailHueBucket,
  extractRailInitial,
  formatRailResizeAnnouncement,
  getRailHuePaletteEntry,
  isRailViewportSafe,
  isRoomShortcutBlockedByModal,
  parseStoredRailWidth,
  RAIL_DEFAULT_WIDTH,
  RAIL_FINE_STEP_PX,
  RAIL_HUE_BUCKETS,
  RAIL_MAX_WIDTH,
  RAIL_MIN_WIDTH,
  RAIL_STAGE_MIN_WIDTH,
  RAIL_STEP_PX,
  resolveFocusFallback,
  resolveNextSectionIndex,
  resolveRovingFocusIndex,
  resolveTabTrapIndex,
  serializeRailWidth,
  stepRailWidthByKey,
} from "./roomKeyboardAccessibility";

async function readCss(relPath: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(relPath, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${relPath}`);
  return source;
}

describe("clampRailWidth", () => {
  it("preserves widths inside the default bounds", () => {
    expect(clampRailWidth(RAIL_MIN_WIDTH)).toBe(RAIL_MIN_WIDTH);
    expect(clampRailWidth(RAIL_DEFAULT_WIDTH)).toBe(RAIL_DEFAULT_WIDTH);
    expect(clampRailWidth(RAIL_MAX_WIDTH)).toBe(RAIL_MAX_WIDTH);
  });

  it("clamps negative and oversized widths", () => {
    expect(clampRailWidth(-50)).toBe(RAIL_MIN_WIDTH);
    expect(clampRailWidth(0)).toBe(RAIL_MIN_WIDTH);
    expect(clampRailWidth(9999)).toBe(RAIL_MAX_WIDTH);
  });

  it("rounds fractional pixel values", () => {
    expect(clampRailWidth(250.4)).toBe(250);
    expect(clampRailWidth(250.6)).toBe(251);
  });

  it("falls back to default width on NaN and infinities", () => {
    expect(clampRailWidth(Number.NaN)).toBe(RAIL_DEFAULT_WIDTH);
    expect(clampRailWidth(Number.POSITIVE_INFINITY)).toBe(RAIL_DEFAULT_WIDTH);
    expect(clampRailWidth(Number.NEGATIVE_INFINITY)).toBe(RAIL_DEFAULT_WIDTH);
  });

  it("caps width against a tight viewportWidth so the main stage stays usable", () => {
    expect(clampRailWidth(360, { viewportWidth: 640, minStageWidth: 360 })).toBe(280);
    expect(clampRailWidth(360, { viewportWidth: 500, minStageWidth: 360 })).toBe(140);
    expect(clampRailWidth(360, { viewportWidth: 1440, minStageWidth: 360 })).toBe(360);
  });

  it("guards invalid custom min/max bounds", () => {
    expect(clampRailWidth(250, { min: 300, max: 200 })).toBe(300);
    expect(clampRailWidth(250, { min: Number.NaN, max: Number.POSITIVE_INFINITY })).toBe(250);
    expect(clampRailWidth(100, { min: -20, max: 200 })).toBe(100);
  });
});

describe("parseStoredRailWidth & serializeRailWidth", () => {
  it("parses valid decimal integers and floats", () => {
    expect(parseStoredRailWidth("240")).toBe(240);
    expect(parseStoredRailWidth("  312.6  ")).toBe(313);
    expect(parseStoredRailWidth("120")).toBe(RAIL_MIN_WIDTH);
    expect(parseStoredRailWidth("999")).toBe(RAIL_MAX_WIDTH);
  });

  it.each([
    ["null", null],
    ["undefined", undefined],
    ["number", 240],
    ["object", {}],
    ["empty string", ""],
    ["whitespace only", "   "],
    ["negative", "-240"],
    ["zero", "0"],
    ["hex literal", "0x100"],
    ["octal literal", "0o400"],
    ["binary literal", "0b100000000"],
    ["scientific notation", "1e2"],
    ["NaN string", "NaN"],
    ["Infinity string", "Infinity"],
    ["negative Infinity string", "-Infinity"],
    ["css px suffix", "240px"],
  ])("rejects invalid stored width (%s)", (_label, bad) => {
    expect(parseStoredRailWidth(bad)).toBe(RAIL_DEFAULT_WIDTH);
  });

  it("omits serialization when matching default width", () => {
    expect(serializeRailWidth(RAIL_DEFAULT_WIDTH)).toBeNull();
    expect(serializeRailWidth(Number.NaN)).toBeNull();
    expect(serializeRailWidth(290)).toBe("290");
    expect(serializeRailWidth(50)).toBe(String(RAIL_MIN_WIDTH));
    expect(serializeRailWidth(900)).toBe(String(RAIL_MAX_WIDTH));
  });

  it("serializes widths consistently across custom bounds", () => {
    expect(serializeRailWidth(272, { min: 200, max: 320 })).toBeNull();
    expect(serializeRailWidth(180, { min: 200, max: 320 })).toBe("200");
    expect(serializeRailWidth(400, { min: 200, max: 320 })).toBe("320");
    expect(serializeRailWidth(260, { min: 200, max: 240 })).toBeNull();
  });
});

describe("computeDraggedRailWidth", () => {
  it("applies positive and negative deltas within bounds", () => {
    expect(computeDraggedRailWidth(272, 272, 300)).toBe(300);
    expect(computeDraggedRailWidth(272, 272, 200)).toBe(200);
    expect(computeDraggedRailWidth(272, 272, 1000)).toBe(RAIL_MAX_WIDTH);
    expect(computeDraggedRailWidth(272, 272, -1000)).toBe(RAIL_MIN_WIDTH);
  });

  it("leaves start width unchanged when pointer coordinates are non-finite", () => {
    expect(computeDraggedRailWidth(260, Number.NaN, 300)).toBe(260);
    expect(computeDraggedRailWidth(260, 260, Number.POSITIVE_INFINITY)).toBe(260);
    expect(computeDraggedRailWidth(Number.NaN, 260, 270)).toBe(RAIL_DEFAULT_WIDTH + 10);
  });

  it("honors tight viewport caps during drag", () => {
    expect(computeDraggedRailWidth(200, 200, 400, { viewportWidth: 640, minStageWidth: 360 })).toBe(280);
    expect(computeDraggedRailWidth(200, 200, 50, { viewportWidth: 640, minStageWidth: 360 })).toBe(RAIL_MIN_WIDTH);
  });
});

describe("stepRailWidthByKey", () => {
  it("steps by 8px on ArrowLeft and ArrowRight", () => {
    expect(stepRailWidthByKey(272, "ArrowRight")).toEqual({ handled: true, width: 272 + RAIL_STEP_PX });
    expect(stepRailWidthByKey(272, "ArrowLeft")).toEqual({ handled: true, width: 272 - RAIL_STEP_PX });
  });

  it("clamps repeated ArrowLeft and ArrowRight steps at exact bounds", () => {
    expect(stepRailWidthByKey(RAIL_MIN_WIDTH, "ArrowLeft")).toEqual({ handled: true, width: RAIL_MIN_WIDTH });
    expect(stepRailWidthByKey(RAIL_MIN_WIDTH + 3, "ArrowLeft")).toEqual({ handled: true, width: RAIL_MIN_WIDTH });
    expect(stepRailWidthByKey(RAIL_MAX_WIDTH, "ArrowRight")).toEqual({ handled: true, width: RAIL_MAX_WIDTH });
    expect(stepRailWidthByKey(RAIL_MAX_WIDTH - 2, "ArrowRight")).toEqual({ handled: true, width: RAIL_MAX_WIDTH });
  });

  it("steps by 1px when Alt is held", () => {
    expect(stepRailWidthByKey(272, "ArrowRight", { altKey: true })).toEqual({ handled: true, width: 272 + RAIL_FINE_STEP_PX });
    expect(stepRailWidthByKey(272, "ArrowLeft", { altKey: true })).toEqual({ handled: true, width: 272 - RAIL_FINE_STEP_PX });
    expect(stepRailWidthByKey(RAIL_MIN_WIDTH, "ArrowLeft", { altKey: true })).toEqual({ handled: true, width: RAIL_MIN_WIDTH });
    expect(stepRailWidthByKey(RAIL_MAX_WIDTH, "ArrowRight", { altKey: true })).toEqual({ handled: true, width: RAIL_MAX_WIDTH });
  });

  it("jumps to default on Home and max on End", () => {
    expect(stepRailWidthByKey(200, "Home")).toEqual({ handled: true, width: RAIL_DEFAULT_WIDTH });
    expect(stepRailWidthByKey(200, "End")).toEqual({ handled: true, width: RAIL_MAX_WIDTH });
    expect(stepRailWidthByKey(200, "End", {}, { viewportWidth: 640, minStageWidth: 360 })).toEqual({ handled: true, width: 280 });
  });

  it.each([
    ["IME composing", "ArrowRight", { isComposing: true }],
    ["IME keyCode 229", "ArrowRight", { keyCode: 229 }],
    ["Ctrl modifier", "ArrowRight", { ctrlKey: true }],
    ["Meta modifier", "ArrowLeft", { metaKey: true }],
    ["Enter key", "Enter", {}],
    ["Escape key", "Escape", {}],
    ["Tab key", "Tab", {}],
  ])("ignores %s", (_label, key, modifiers) => {
    expect(stepRailWidthByKey(272, key, modifiers)).toEqual({ handled: false, width: 272 });
  });
});

describe("isRailViewportSafe", () => {
  it("verifies combined rail and stage width against viewport", () => {
    expect(isRailViewportSafe(272, 1440)).toBe(true);
    expect(isRailViewportSafe(360, 720, RAIL_STAGE_MIN_WIDTH)).toBe(true);
    expect(isRailViewportSafe(361, 720, RAIL_STAGE_MIN_WIDTH)).toBe(false);
  });

  it("rejects negative or non-finite values", () => {
    expect(isRailViewportSafe(-1, 1440)).toBe(false);
    expect(isRailViewportSafe(272, Number.NaN)).toBe(false);
    expect(isRailViewportSafe(Number.POSITIVE_INFINITY, 1440)).toBe(false);
    expect(isRailViewportSafe(272, 1440, -10)).toBe(false);
  });
});

describe("resolveNextSectionIndex", () => {
  it("wraps forward and backward cleanly", () => {
    expect(resolveNextSectionIndex(0, 3, false)).toBe(1);
    expect(resolveNextSectionIndex(2, 3, false)).toBe(0);
    expect(resolveNextSectionIndex(0, 3, true)).toBe(2);
    expect(resolveNextSectionIndex(1, 3, true)).toBe(0);
  });

  it("handles fractional count and current indices deterministically", () => {
    expect(resolveNextSectionIndex(1.9, 3.9, false)).toBe(2);
    expect(resolveNextSectionIndex(1.9, 3.9, true)).toBe(0);
    expect(resolveNextSectionIndex(0, 0.5, false)).toBe(-1);
  });

  it("handles uninitialized, negative, out-of-range, and non-finite inputs", () => {
    expect(resolveNextSectionIndex(-1, 3, false)).toBe(0);
    expect(resolveNextSectionIndex(-1, 3, true)).toBe(2);
    expect(resolveNextSectionIndex(99, 3, false)).toBe(0);
    expect(resolveNextSectionIndex(99, 3, true)).toBe(2);
    expect(resolveNextSectionIndex(Number.NaN, 3, false)).toBe(0);
    expect(resolveNextSectionIndex(Number.NaN, 3, true)).toBe(2);
    expect(resolveNextSectionIndex(0, 0, false)).toBe(-1);
    expect(resolveNextSectionIndex(0, -4, false)).toBe(-1);
    expect(resolveNextSectionIndex(0, Number.NaN, false)).toBe(-1);
  });
});

describe("resolveRovingFocusIndex", () => {
  it.each([
    [0, 4, "ArrowDown", 1],
    [3, 4, "ArrowDown", 0],
    [0, 4, "ArrowUp", 3],
    [1, 4, "ArrowRight", 2],
    [0, 4, "ArrowLeft", 3],
    [2, 4, "Home", 0],
    [1, 4, "End", 3],
    [-1, 4, "ArrowDown", 0],
    [-1, 4, "ArrowUp", 3],
    [99, 4, "ArrowRight", 0],
    [99, 4, "ArrowLeft", 3],
  ])("moves from %i of %i on %s to %i", (current, count, key, expected) => {
    expect(resolveRovingFocusIndex(current, count, key)).toBe(expected);
  });

  it("respects orientation filtering", () => {
    expect(resolveRovingFocusIndex(0, 4, "ArrowRight", { orientation: "vertical" })).toBe(-1);
    expect(resolveRovingFocusIndex(0, 4, "ArrowLeft", { orientation: "vertical" })).toBe(-1);
    expect(resolveRovingFocusIndex(0, 4, "ArrowDown", { orientation: "horizontal" })).toBe(-1);
    expect(resolveRovingFocusIndex(0, 4, "ArrowUp", { orientation: "horizontal" })).toBe(-1);
    expect(resolveRovingFocusIndex(0, 4, "ArrowDown", { orientation: "vertical" })).toBe(1);
    expect(resolveRovingFocusIndex(0, 4, "ArrowRight", { orientation: "horizontal" })).toBe(1);
  });

  it("returns -1 for non-navigation keys and invalid counts", () => {
    expect(resolveRovingFocusIndex(0, 4, "Space")).toBe(-1);
    expect(resolveRovingFocusIndex(0, 0, "ArrowDown")).toBe(-1);
    expect(resolveRovingFocusIndex(0, -1, "Home")).toBe(-1);
    expect(resolveRovingFocusIndex(0, Number.NaN, "End")).toBe(-1);
  });

  it("skips disabled indices and terminates when all are disabled", () => {
    const disabled = new Set([1, 2]);
    expect(resolveRovingFocusIndex(0, 4, "ArrowDown", { disabledIndices: disabled })).toBe(3);
    expect(resolveRovingFocusIndex(3, 4, "ArrowUp", { disabledIndices: disabled })).toBe(0);
    expect(resolveRovingFocusIndex(-1, 4, "Home", { disabledIndices: new Set([0, 1]) })).toBe(2);
    expect(resolveRovingFocusIndex(-1, 4, "End", { disabledIndices: new Set([3]) })).toBe(2);
    const allDisabled = new Set([0, 1, 2]);
    expect(resolveRovingFocusIndex(0, 3, "ArrowDown", { disabledIndices: allDisabled })).toBe(-1);
    expect(resolveRovingFocusIndex(0, 3, "Home", { disabledIndices: allDisabled })).toBe(-1);
  });

  it("clamps at edges when wrap is false", () => {
    expect(resolveRovingFocusIndex(3, 4, "ArrowDown", { wrap: false })).toBe(3);
    expect(resolveRovingFocusIndex(0, 4, "ArrowUp", { wrap: false })).toBe(0);
    expect(resolveRovingFocusIndex(2, 4, "ArrowDown", { wrap: false, disabledIndices: new Set([3]) })).toBe(2);
    expect(resolveRovingFocusIndex(1, 4, "ArrowUp", { wrap: false, disabledIndices: new Set([0]) })).toBe(1);
  });
});

describe("resolveTabTrapIndex & resolveFocusFallback", () => {
  it.each([
    [0, 3, false, undefined, 1],
    [2, 3, false, undefined, 0],
    [0, 3, true, undefined, 2],
    [0, 4, false, new Set([1]), 2],
    [0, 4, true, new Set([3]), 2],
    [-1, 3, false, undefined, 0],
    [-1, 3, true, undefined, 2],
    [0, 1, false, undefined, 0],
    [0, 1, true, undefined, 0],
    [0, 0, false, undefined, -1],
    [0, 2, false, new Set([0, 1]), -1],
  ])("traps focus from %i of %i (shift=%s)", (current, count, shiftKey, disabled, expected) => {
    expect(resolveTabTrapIndex(current, count, shiftKey, disabled)).toBe(expected);
  });

  it("selects preferred focusable target or first viable fallback", () => {
    const ok = (id: string) => id.startsWith("ok:");
    expect(resolveFocusFallback("ok:primary", ["ok:b"], ok)).toBe("ok:primary");
    expect(resolveFocusFallback("gone", ["hidden", "ok:b", "ok:c"], ok)).toBe("ok:b");
    expect(resolveFocusFallback(null, [undefined, "dead"], ok)).toBeNull();
  });
});

describe("railHue / palette / initial / announcement", () => {
  it.each([
    "",
    "__proto__",
    "constructor",
    "toString",
    "hasOwnProperty",
    "valueOf",
    "prototype",
    "发布冲刺 · 登录修复",
  ])("produces stable bucket in [0, 6] for %j", (key) => {
    const bucket = computeRailHueBucket(key);
    expect(bucket).toBeGreaterThanOrEqual(0);
    expect(bucket).toBeLessThan(RAIL_HUE_BUCKETS);
    expect(computeRailHueBucket(key)).toBe(bucket);
    expect(getRailHuePaletteEntry(bucket).className).toMatch(/^app-rail__avatar--h[0-6]$/);
  });

  it("matches baseline FNV-1a bucket for hello and guards non-string inputs", () => {
    expect(computeRailHueBucket("hello")).toBe(2);
    expect(computeRailHueBucket(null as unknown as string)).toBe(computeRailHueBucket(""));
    expect(computeRailHueBucket(undefined as unknown as string)).toBe(computeRailHueBucket(""));
  });

  it("handles out-of-range and non-finite palette indices safely", () => {
    expect(getRailHuePaletteEntry(Number.NaN).bucket).toBe(0);
    expect(getRailHuePaletteEntry(Number.POSITIVE_INFINITY).bucket).toBe(0);
    expect(getRailHuePaletteEntry(-1).bucket).toBe(6);
    expect(getRailHuePaletteEntry(7).bucket).toBe(0);
    expect(getRailHuePaletteEntry(15).bucket).toBe(1);
  });

  it.each([
    ["  项目冲刺 ", "项"],
    ["alpha", "A"],
    ["👩🏽‍💻协作", "👩🏽‍💻"],
    [" \t\n ", ""],
    ["", ""],
    ["привет", "П"],
    ["안녕하세요", "안"],
    ["e\u0301tude", "E\u0301"],
    ["ᾀ", "Ἀ"],
    ["ßtraße", "S"],
    ["ﬁle", "F"],
  ])("extracts safe grapheme initial from %j -> %j", (name, expected) => {
    expect(extractRailInitial(name)).toBe(expected);
  });

  it("returns empty initial for non-string runtime values", () => {
    expect(extractRailInitial(null as unknown as string)).toBe("");
    expect(extractRailInitial(123 as unknown as string)).toBe("");
  });

  it("formats plain-language Chinese resize announcements", () => {
    expect(formatRailResizeAnnouncement(RAIL_MIN_WIDTH)).toContain("最窄");
    expect(formatRailResizeAnnouncement(RAIL_MAX_WIDTH)).toContain("最宽");
    expect(formatRailResizeAnnouncement(272)).toBe("侧栏宽度 272 像素");
    expect(formatRailResizeAnnouncement(Number.NaN)).toBe("侧栏宽度 272 像素");
  });

  it("blocks room shortcuts when a modal or mobile nav drawer is open", () => {
    expect(isRoomShortcutBlockedByModal(false, false)).toBe(false);
    expect(isRoomShortcutBlockedByModal(true, false)).toBe(true);
    expect(isRoomShortcutBlockedByModal(false, true)).toBe(true);
    expect(isRoomShortcutBlockedByModal(true, true)).toBe(true);
  });
});

describe("Wave 202C Direction C CSS contracts", () => {
  it("keeps RoomPaper pure tokenized with focus rings and responsive checklist pane", async () => {
    const paper = await readCss("../../components/room/RoomPaper.css");
    expect(paper).toContain("border-top: 1px solid var(--border-2);");
    expect(paper).toContain(".wb-paper-room .wb-room-head__actions .wb-room-info:focus-visible");
    expect(paper).toContain(".wb-checklist-pane[data-open=\"true\"] { width: 352px; }");
    expect(paper).toContain(".wb-checklist-pane[data-open=\"true\"] { max-width: 42vw; }");
    expect(paper).not.toMatch(/#[0-9a-f]{3,8}/iu);
  });

  it("keeps RoomShell pure tokenized with 44px mobile touch floors and clean inspector border", async () => {
    const shell = await readCss("../../components/room/RoomShell.css");
    expect(shell).toContain(".wb-conclusion > footer button { min-height: 44px; flex: 1; }");
    expect(shell).toContain(".wb-seat-mode button{min-height:40px;");
    expect(shell).toContain(".wb-seat-mode button{flex:1;min-height:44px}");
    expect(shell).toContain("border-left: 1px solid var(--border-1);");
    expect(shell).toContain(".wb-search-hit {\n    animation: none;");
    expect(shell).not.toMatch(/#[0-9a-f]{3,8}/iu);
  });

  it("keeps ActivityPanel tokenized with field focus ring and narrow mobile grid", async () => {
    const activity = await readCss("../../components/panels/ActivityPanel.css");
    expect(activity).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(activity).toContain("box-shadow: var(--focus-field);");
    expect(activity).toContain("@media (max-width: 420px)");
    expect(activity).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("keeps PermissionsPanel tokenized with disclosure focus rings and long-title wrapping", async () => {
    const perms = await readCss("../../components/panels/PermissionsPanel.css");
    expect(perms).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(perms).toContain(".permissions-advanced-summary:focus-visible");
    expect(perms).toContain(".owner-approval-card__title");
    expect(perms).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("keeps RoomPanel tokenized with separated button/field focus rings", async () => {
    const roomPanel = await readCss("../../components/panels/RoomPanel.css");
    expect(roomPanel).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(roomPanel).toContain(".dialogue-panel .input:focus-visible");
    expect(roomPanel).toContain("font-variant-numeric: tabular-nums;");
    expect(roomPanel).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("keeps RoutinesPanel tokenized with warm-charcoal raised active cards and focus rings", async () => {
    const routines = await readCss("../../components/panels/RoutinesPanel.css");
    expect(routines).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(routines).toContain(".wb-routines__preset:has(input:focus-visible)");
    expect(routines).toContain("background: var(--bg-raised);");
    expect(routines).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("keeps Rooms drawer tokenized without dark-mode white glow above footer", async () => {
    const rooms = await readCss("../../components/rooms/Rooms.css");
    expect(rooms).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(rooms).not.toContain("color-mix(in srgb, var(--bg-inverse) 7%, transparent)");
    expect(rooms).toContain(".wb-create-drawer__foot .ui-button {\n    min-height: 44px;");
    expect(rooms).toContain("@media (prefers-reduced-motion: reduce)");
  });
});
