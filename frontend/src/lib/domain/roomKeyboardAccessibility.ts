/**
 * Wave 202C: Pure deterministic domain helpers for room shell keyboard
 * accessibility, sidebar resize safety bounds, focus cycling/trapping,
 * and prototype-safe room hue/initial resolution.
 */

import { clampFiniteInt, isPrototypeKey } from "../../domain/onboardingOverlaysAndHooksGuards";

export const RAIL_MIN_WIDTH = 184;
export const RAIL_MAX_WIDTH = 360;
export const RAIL_DEFAULT_WIDTH = 272;
export const RAIL_STORAGE_KEY = "parlor-rail-w";
export const RAIL_STEP_PX = 8;
export const RAIL_FINE_STEP_PX = 1;
export const RAIL_STAGE_MIN_WIDTH = 360;
export const RAIL_HUE_BUCKETS = 7;

export interface RailWidthBounds {
  min?: number;
  max?: number;
  viewportWidth?: number;
  minStageWidth?: number;
}

export interface RailKeyModifiers {
  altKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
  isComposing?: boolean;
  keyCode?: number;
}

export interface RailKeyStepResult {
  handled: boolean;
  width: number;
}

export interface RovingFocusOptions {
  wrap?: boolean;
  orientation?: "vertical" | "horizontal" | "both";
  disabledIndices?: ReadonlySet<number>;
}

export interface RailHuePaletteEntry {
  bucket: number;
  className: string;
  label: string;
}

const RAIL_HUE_PALETTE: readonly RailHuePaletteEntry[] = Object.freeze([
  Object.freeze({ bucket: 0, className: "app-rail__avatar--h0", label: "琥珀" }),
  Object.freeze({ bucket: 1, className: "app-rail__avatar--h1", label: "翡翠" }),
  Object.freeze({ bucket: 2, className: "app-rail__avatar--h2", label: "朱砂" }),
  Object.freeze({ bucket: 3, className: "app-rail__avatar--h3", label: "陶土" }),
  Object.freeze({ bucket: 4, className: "app-rail__avatar--h4", label: "暖灰" }),
  Object.freeze({ bucket: 5, className: "app-rail__avatar--h5", label: "纸白" }),
  Object.freeze({ bucket: 6, className: "app-rail__avatar--h6", label: "米砂" }),
]);

const DECIMAL_NUMBER_RE = /^-?\d+(?:\.\d+)?$/;
const roomNameSegments = new Intl.Segmenter(undefined, { granularity: "grapheme" });
const textEncoder = new TextEncoder();

function resolveEffectiveBounds(bounds?: RailWidthBounds): { min: number; max: number } {
  const rawMin = bounds?.min ?? RAIL_MIN_WIDTH;
  const rawMax = bounds?.max ?? RAIL_MAX_WIDTH;
  const min = Number.isFinite(rawMin) ? Math.max(0, Math.round(rawMin)) : RAIL_MIN_WIDTH;
  let max = Number.isFinite(rawMax) ? Math.round(rawMax) : RAIL_MAX_WIDTH;
  if (max < min) max = min;

  if (bounds?.viewportWidth !== undefined && Number.isFinite(bounds.viewportWidth)) {
    const rawStageMin = bounds.minStageWidth ?? RAIL_STAGE_MIN_WIDTH;
    const stageMin = Number.isFinite(rawStageMin) ? Math.max(0, Math.round(rawStageMin)) : RAIL_STAGE_MIN_WIDTH;
    const viewportCap = Math.floor(bounds.viewportWidth - stageMin);
    if (viewportCap >= min) {
      max = Math.min(max, viewportCap);
    } else if (viewportCap > 0) {
      return { min: viewportCap, max: viewportCap };
    } else {
      return { min, max: min };
    }
  }
  return { min, max };
}

/**
 * Clamp a candidate sidebar width to safe integer pixel bounds.
 * Non-finite inputs (NaN, Infinity, -Infinity) fall back to RAIL_DEFAULT_WIDTH
 * clamped within the effective bounds so CSS variables never emit NaNpx or overflow.
 */
export function clampRailWidth(width: number, bounds?: RailWidthBounds): number {
  const { min, max } = resolveEffectiveBounds(bounds);
  return clampFiniteInt(width, min, max, RAIL_DEFAULT_WIDTH);
}

/**
 * Strictly parse persisted sidebar width strings. Rejects empty strings,
 * hex/octal/binary/scientific notation, NaN, Infinity, and non-string values.
 */
export function parseStoredRailWidth(raw: unknown, bounds?: RailWidthBounds): number {
  const fallback = clampRailWidth(RAIL_DEFAULT_WIDTH, bounds);
  if (typeof raw !== "string") return fallback;
  const trimmed = raw.trim();
  if (!trimmed || !DECIMAL_NUMBER_RE.test(trimmed)) return fallback;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed <= 0) return fallback;
  return clampRailWidth(parsed, bounds);
}

/**
 * Serialize a rail width for localStorage persistence. Returns null when the
 * width equals the default so callers remove the redundant key.
 */
export function serializeRailWidth(width: number, bounds?: RailWidthBounds): string | null {
  const clamped = clampRailWidth(width, bounds);
  const defaultClamped = clampRailWidth(RAIL_DEFAULT_WIDTH, bounds);
  return clamped === defaultClamped ? null : String(clamped);
}

/**
 * Compute a dragged rail width safely from pointer start/current X coordinates.
 * Non-finite pointer coordinates leave the starting width unchanged.
 */
export function computeDraggedRailWidth(
  startWidth: number,
  startX: number,
  currentX: number,
  bounds?: RailWidthBounds,
): number {
  const base = clampRailWidth(startWidth, bounds);
  if (!Number.isFinite(startX) || !Number.isFinite(currentX)) return base;
  return clampRailWidth(base + (currentX - startX), bounds);
}

/**
 * Handle keyboard resizing for the vertical sidebar separator.
 * Supports ArrowLeft, ArrowRight, Home (default width), and End (max width).
 * Leaves IME composition and Ctrl/Meta navigation shortcuts untouched.
 */
export function stepRailWidthByKey(
  currentWidth: number,
  key: string,
  modifiers?: RailKeyModifiers,
  bounds?: RailWidthBounds,
): RailKeyStepResult {
  const safeCurrent = clampRailWidth(currentWidth, bounds);
  if (
    modifiers?.isComposing
    || modifiers?.keyCode === 229
    || modifiers?.ctrlKey
    || modifiers?.metaKey
  ) {
    return { handled: false, width: safeCurrent };
  }
  const { max } = resolveEffectiveBounds(bounds);
  if (key === "Home") {
    return { handled: true, width: clampRailWidth(RAIL_DEFAULT_WIDTH, bounds) };
  }
  if (key === "End") {
    return { handled: true, width: max };
  }
  if (key === "ArrowLeft" || key === "ArrowRight") {
    const step = modifiers?.altKey ? RAIL_FINE_STEP_PX : RAIL_STEP_PX;
    const delta = key === "ArrowLeft" ? -step : step;
    return { handled: true, width: clampRailWidth(safeCurrent + delta, bounds) };
  }
  return { handled: false, width: safeCurrent };
}

/**
 * Check whether a rail width preserves the minimum main stage width on a given viewport.
 */
export function isRailViewportSafe(
  railWidth: number,
  viewportWidth: number,
  minStageWidth = RAIL_STAGE_MIN_WIDTH,
): boolean {
  if (!Number.isFinite(railWidth) || !Number.isFinite(viewportWidth) || !Number.isFinite(minStageWidth)) {
    return false;
  }
  if (railWidth < 0 || viewportWidth < 0 || minStageWidth < 0) return false;
  return railWidth + minStageWidth <= viewportWidth;
}

/**
 * Wrap-around zone index calculation for F6 / Shift+F6 landmark cycling.
 * Returns -1 when count is non-finite or <= 0.
 */
export function resolveNextSectionIndex(current: number, count: number, reverse: boolean): number {
  if (!Number.isFinite(count) || count <= 0) return -1;
  const total = Math.floor(count);
  if (total <= 0) return -1;
  if (!Number.isFinite(current) || current < 0 || current >= total) {
    return reverse ? total - 1 : 0;
  }
  const idx = Math.floor(current);
  return (idx + (reverse ? -1 : 1) + total) % total;
}

function stepSkippingDisabled(
  startIndex: number,
  direction: -1 | 1,
  total: number,
  wrap: boolean,
  disabled?: ReadonlySet<number>,
): number {
  let cursor = startIndex;
  for (let steps = 0; steps < total; steps += 1) {
    let next = cursor + direction;
    if (next < 0 || next >= total) {
      if (!wrap) return -1;
      next = (next + total) % total;
    }
    if (!disabled?.has(next)) return next;
    cursor = next;
  }
  return -1;
}

function firstEnabledIndex(total: number, fromEnd: boolean, disabled?: ReadonlySet<number>): number {
  if (fromEnd) {
    for (let i = total - 1; i >= 0; i -= 1) {
      if (!disabled?.has(i)) return i;
    }
    return -1;
  }
  for (let i = 0; i < total; i += 1) {
    if (!disabled?.has(i)) return i;
  }
  return -1;
}

/**
 * Deterministic roving focus index resolver for ArrowUp/ArrowDown/ArrowLeft/
 * ArrowRight/Home/End keyboard navigation across room panels and lists.
 */
export function resolveRovingFocusIndex(
  current: number,
  count: number,
  key: string,
  options?: RovingFocusOptions,
): number {
  if (!Number.isFinite(count) || count <= 0) return -1;
  const total = Math.floor(count);
  if (total <= 0) return -1;
  const wrap = options?.wrap ?? true;
  const orientation = options?.orientation ?? "both";
  const disabled = options?.disabledIndices;

  if (key === "Home") return firstEnabledIndex(total, false, disabled);
  if (key === "End") return firstEnabledIndex(total, true, disabled);

  const isNext =
    (orientation !== "horizontal" && key === "ArrowDown")
    || (orientation !== "vertical" && key === "ArrowRight");
  const isPrev =
    (orientation !== "horizontal" && key === "ArrowUp")
    || (orientation !== "vertical" && key === "ArrowLeft");

  if (!isNext && !isPrev) return -1;

  const hasValidCurrent = Number.isFinite(current) && current >= 0 && current < total;
  if (!hasValidCurrent) {
    return firstEnabledIndex(total, isPrev, disabled);
  }
  const idx = Math.floor(current);
  const next = stepSkippingDisabled(idx, isNext ? 1 : -1, total, wrap, disabled);
  if (next === -1) {
    return disabled?.has(idx) ? -1 : idx;
  }
  return next;
}

/**
 * Safe Tab / Shift+Tab index resolver for modal/drawer focus trapping.
 * Always wraps within enabled elements and returns -1 when no enabled item exists.
 */
export function resolveTabTrapIndex(
  current: number,
  count: number,
  shiftKey: boolean,
  disabledIndices?: ReadonlySet<number>,
): number {
  if (!Number.isFinite(count) || count <= 0) return -1;
  const total = Math.floor(count);
  if (total <= 0) return -1;
  const hasValidCurrent = Number.isFinite(current) && current >= 0 && current < total;
  if (!hasValidCurrent) {
    return firstEnabledIndex(total, shiftKey, disabledIndices);
  }
  return stepSkippingDisabled(Math.floor(current), shiftKey ? -1 : 1, total, true, disabledIndices);
}

/**
 * Select the first viable focus target from a preferred candidate followed by fallbacks.
 */
export function resolveFocusFallback<T>(
  preferred: T | null | undefined,
  fallbacks: readonly (T | null | undefined)[],
  isFocusable: (candidate: T) => boolean,
): T | null {
  if (preferred !== null && preferred !== undefined && isFocusable(preferred)) {
    return preferred;
  }
  for (const candidate of fallbacks) {
    if (candidate !== null && candidate !== undefined && isFocusable(candidate)) {
      return candidate;
    }
  }
  return null;
}

/**
 * Deterministic 32-bit FNV-1a room avatar hue bucket in [0, 6].
 * Safe against empty strings, arbitrary Unicode, and prototype key names.
 */
export function computeRailHueBucket(roomId: string): number {
  const input = typeof roomId === "string" && !isPrototypeKey(roomId) ? roomId : "";
  let hash = 2166136261;
  for (const byte of textEncoder.encode(input)) {
    hash = Math.imul(hash ^ byte, 16777619);
  }
  return (hash >>> 0) % RAIL_HUE_BUCKETS;
}

/**
 * Prototype-safe lookup for the Direction C semantic room avatar palette.
 */
export function getRailHuePaletteEntry(bucket: number): RailHuePaletteEntry {
  const safeIndex = Number.isFinite(bucket)
    ? ((Math.floor(bucket) % RAIL_HUE_BUCKETS) + RAIL_HUE_BUCKETS) % RAIL_HUE_BUCKETS
    : 0;
  return RAIL_HUE_PALETTE[safeIndex];
}

/**
 * Extract the first complete Unicode grapheme cluster, uppercased, for room avatars.
 * Preserves ZWJ emoji sequences and CJK characters; returns "" for blank/non-string inputs.
 */
export function extractRailInitial(name: string): string {
  if (typeof name !== "string") return "";
  const trimmed = name.trim();
  if (!trimmed) return "";
  const first = roomNameSegments.segment(trimmed)[Symbol.iterator]().next().value?.segment;
  if (!first) return "";
  const upper = first.toUpperCase();
  return roomNameSegments.segment(upper)[Symbol.iterator]().next().value?.segment ?? upper;
}

/**
 * Format an aria-label summary for room rail keyboard focus announcements.
 */
export function formatRailResizeAnnouncement(width: number, bounds?: RailWidthBounds): string {
  const clamped = clampRailWidth(width, bounds);
  const { min, max } = resolveEffectiveBounds(bounds);
  if (clamped <= min) return `侧栏已收至最窄（${clamped} 像素）`;
  if (clamped >= max) return `侧栏已拉至最宽（${clamped} 像素）`;
  return `侧栏宽度 ${clamped} 像素`;
}

/**
 * Validate whether an element tag / role should yield keyboard shortcuts to native text editing.
 */
export function isRoomShortcutBlockedByModal(hasOpenDialog: boolean, navOpen: boolean): boolean {
  return Boolean(hasOpenDialog || navOpen);
}
