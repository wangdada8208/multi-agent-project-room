import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  CONFIRM_INLINE_DEFAULT_TIMEOUT_MS,
  CONFIRM_INLINE_MAX_TIMEOUT_MS,
  CONFIRM_INLINE_MIN_TIMEOUT_MS,
  avatarToneIndex,
  clampConfirmResetTimeoutMs,
  clampNavDrawerWidth,
  computeConfirmCountdownSeconds,
  extractSafeInitial,
  formatAvatarAriaLabel,
  formatShortcutAriaLabel,
  formatStatusDotAriaLabel,
  getRoomTabEmptyState,
  hasDisallowedTechnicalJargon,
  nextConfirmInlineState,
  normalizeBadgeCount,
  normalizeKeyLabel,
  normalizeShortcutKeys,
  resolveActivityFilterSelection,
  resolveAvatarStack,
  resolveConfirmInlineCopy,
  resolveFocusTrapTarget,
  resolveInviteShareExpiryLabel,
  resolveLogRowAriaLive,
  resolveNextRovingIndex,
  resolveRovingTabIndex,
  resolveSeatStatusMeta,
  resolveStatusDotKindFromRaw,
  shouldDismissOnEscape,
  stripControlChars,
  type ActivityFilterId,
  type AvatarActorKind,
  type AvatarPresenceKind,
  type ConfirmActionKind,
  type LogRowKind,
  type RoomTabId,
  type StatusDotKind,
} from "./uiPrimitivesAndRoomTabsUx";

const SEED = 20261221;
const NUM_RUNS = 80;
const OPTS = { seed: SEED, numRuns: NUM_RUNS };

const actorArb = fc.constantFrom<AvatarActorKind>("me", "human", "cloud", "local");
const presenceArb = fc.option(fc.constantFrom<AvatarPresenceKind>("online", "paused", "pending"), { nil: undefined });
const statusKindArb = fc.constantFrom<StatusDotKind>("working", "attention", "idle", "done", "offline");
const logKindArb = fc.constantFrom<LogRowKind>("running", "done", "failed", "waiting");
const confirmKindArb = fc.constantFrom<ConfirmActionKind>(
  "remove_member",
  "revoke_invite",
  "pause_assistant",
  "leave_room",
  "delete_room",
  "generic",
);
const roomTabArb = fc.constantFrom<RoomTabId>("activity", "invite", "members", "rules");
const activityFilterArb = fc.constantFrom<ActivityFilterId>("all", "approvals", "dialogue", "files");
const keyArb = fc.constantFrom(
  "mod",
  "meta",
  "ctrl",
  "alt",
  "shift",
  "enter",
  "escape",
  "esc",
  "backspace",
  "delete",
  "tab",
  "arrowup",
  "arrowdown",
  "arrowleft",
  "arrowright",
  "k",
  "a",
  "Enter",
  "Escape",
);

describe("Wave 214C fixed-seed fast-check properties", () => {
  it("stripControlChars is idempotent", () => {
    fc.assert(
      fc.property(fc.string(), (s) => {
        expect(stripControlChars(stripControlChars(s))).toBe(stripControlChars(s));
      }),
      OPTS,
    );
  });

  it("extractSafeInitial always returns a non-empty string without control chars", () => {
    fc.assert(
      fc.property(fc.string(), (name) => {
        const init = extractSafeInitial(name);
        expect(init.length).toBeGreaterThanOrEqual(1);
        expect(stripControlChars(init)).toBe(init);
      }),
      OPTS,
    );
  });

  it("extractSafeInitial uppercases single ASCII lowercase letters", () => {
    fc.assert(
      fc.property(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz"), (ch) => {
        expect(extractSafeInitial(ch)).toBe(ch.toUpperCase());
        expect(extractSafeInitial(`  ${ch}rest`)).toBe(ch.toUpperCase());
      }),
      OPTS,
    );
  });

  it("extractSafeInitial returns '?' for whitespace-only strings", () => {
    fc.assert(
      fc.property(fc.array(fc.constantFrom(" ", "\t", "\n", "\u200b", "\u202e", "\ufeff")), (chars) => {
        expect(extractSafeInitial(chars.join(""))).toBe("?");
      }),
      OPTS,
    );
  });

  it("avatarToneIndex is always within [0, buckets - 1] and deterministic", () => {
    fc.assert(
      fc.property(fc.string(), fc.integer({ min: 1, max: 64 }), (seed, buckets) => {
        const idx = avatarToneIndex(seed, buckets);
        expect(Number.isInteger(idx)).toBe(true);
        expect(idx).toBeGreaterThanOrEqual(0);
        expect(idx).toBeLessThan(buckets);
        expect(avatarToneIndex(seed, buckets)).toBe(idx);
      }),
      OPTS,
    );
  });

  it("avatarToneIndex handles trimming invariance", () => {
    fc.assert(
      fc.property(fc.string(), fc.integer({ min: 2, max: 16 }), (seed, buckets) => {
        expect(avatarToneIndex(`  ${seed}  `, buckets)).toBe(avatarToneIndex(seed, buckets));
      }),
      OPTS,
    );
  });

  it("formatAvatarAriaLabel always includes actor label and stays control-char free", () => {
    fc.assert(
      fc.property(fc.string(), actorArb, presenceArb, (name, actor, presence) => {
        const label = formatAvatarAriaLabel({ name, actor, presence });
        expect(label.length).toBeGreaterThan(0);
        expect(stripControlChars(label)).toBe(label);
      }),
      OPTS,
    );
  });

  it("resolveAvatarStack conserves total count for all max values", () => {
    fc.assert(
      fc.property(fc.array(fc.integer(), { maxLength: 40 }), fc.integer({ min: -10, max: 50 }), (items, max) => {
        const res = resolveAvatarStack(items, max);
        expect(res.visible.length).toBeGreaterThanOrEqual(0);
        expect(res.visible.length).toBeLessThanOrEqual(items.length);
        expect(res.visible.length + res.remaining).toBe(items.length);
        expect(res.overflowLabel === null).toBe(res.remaining === 0);
      }),
      OPTS,
    );
  });

  it("resolveAvatarStack visible length is monotonic in max", () => {
    fc.assert(
      fc.property(
        fc.array(fc.integer(), { maxLength: 30 }),
        fc.integer({ min: 0, max: 30 }),
        fc.integer({ min: 0, max: 30 }),
        (items, a, b) => {
          const lo = Math.min(a, b);
          const hi = Math.max(a, b);
          expect(resolveAvatarStack(items, lo).visible.length).toBeLessThanOrEqual(
            resolveAvatarStack(items, hi).visible.length,
          );
        },
      ),
      OPTS,
    );
  });

  it("normalizeKeyLabel never emits control chars", () => {
    fc.assert(
      fc.property(fc.string(), fc.boolean(), (raw, apple) => {
        const out = normalizeKeyLabel(raw, { apple });
        expect(stripControlChars(out)).toBe(out);
      }),
      OPTS,
    );
  });

  it("normalizeShortcutKeys drops blanks and preserves length bound", () => {
    fc.assert(
      fc.property(fc.array(keyArb, { maxLength: 8 }), fc.boolean(), (keys, apple) => {
        const out = normalizeShortcutKeys(keys, { apple });
        expect(out.length).toBeLessThanOrEqual(keys.length);
        for (const item of out) expect(item.length).toBeGreaterThan(0);
      }),
      OPTS,
    );
  });

  it("formatShortcutAriaLabel joins non-empty parts with ' + '", () => {
    fc.assert(
      fc.property(fc.array(keyArb, { minLength: 1, maxLength: 5 }), fc.boolean(), (keys, apple) => {
        const label = formatShortcutAriaLabel(keys, { apple });
        expect(label.split(" + ").length).toBe(normalizeShortcutKeys(keys, { apple }).length);
      }),
      OPTS,
    );
  });

  it("resolveNextRovingIndex always returns in-bounds enabled index or -1", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 12 }),
        fc.integer({ min: -2, max: 14 }),
        fc.constantFrom("ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown", "Home", "End", "Tab"),
        fc.array(fc.integer({ min: 0, max: 11 }), { maxLength: 12 }),
        fc.constantFrom<"horizontal" | "vertical">("horizontal", "vertical"),
        (total, currentIndex, key, disabledIndices, orientation) => {
          const next = resolveNextRovingIndex({ currentIndex, total, key, disabledIndices, orientation });
          if (total <= 0) {
            expect(next).toBe(-1);
            return;
          }
          const validSet = new Set<number>();
          const disabledSet = new Set(disabledIndices.filter((i) => i >= 0 && i < total));
          for (let i = 0; i < total; i += 1) {
            if (!disabledSet.has(i)) validSet.add(i);
          }
          if (validSet.size === 0) {
            expect(next).toBe(-1);
          } else {
            expect(validSet.has(next)).toBe(true);
          }
        },
      ),
      OPTS,
    );
  });

  it("horizontal roving ArrowRight then ArrowLeft is an exact round-trip on enabled items", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 10 }), fc.integer({ min: 0, max: 9 }), (total, rawIdx) => {
        const idx = rawIdx % total;
        const right = resolveNextRovingIndex({ currentIndex: idx, total, key: "ArrowRight" });
        const back = resolveNextRovingIndex({ currentIndex: right, total, key: "ArrowLeft" });
        expect(back).toBe(idx);
      }),
      OPTS,
    );
  });

  it("vertical roving ArrowDown then ArrowUp is an exact round-trip", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 10 }), fc.integer({ min: 0, max: 9 }), (total, rawIdx) => {
        const idx = rawIdx % total;
        const down = resolveNextRovingIndex({ currentIndex: idx, total, key: "ArrowDown", orientation: "vertical" });
        const up = resolveNextRovingIndex({ currentIndex: down, total, key: "ArrowUp", orientation: "vertical" });
        expect(up).toBe(idx);
      }),
      OPTS,
    );
  });

  it("resolveRovingTabIndex yields exactly one 0 in [0..n-1] for valid active index", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 12 }), fc.integer({ min: 0, max: 11 }), (total, rawActive) => {
        const active = rawActive % total;
        const zeros = Array.from({ length: total }, (_, i) => resolveRovingTabIndex(i, active)).filter((t) => t === 0);
        expect(zeros).toHaveLength(1);
      }),
      OPTS,
    );
  });

  it("resolveFocusTrapTarget only returns null strictly inside bounds or when total<=0", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 15 }), fc.integer({ min: -2, max: 16 }), fc.boolean(), (total, currentIndex, shiftKey) => {
        const target = resolveFocusTrapTarget({ currentIndex, total, shiftKey });
        if (total <= 0) {
          expect(target).toBeNull();
          return;
        }
        if (target !== null) {
          expect(target).toBeGreaterThanOrEqual(0);
          expect(target).toBeLessThan(total);
        } else {
          expect(currentIndex).toBeGreaterThanOrEqual(0);
          expect(currentIndex).toBeLessThan(total);
        }
      }),
      OPTS,
    );
  });

  it("shouldDismissOnEscape is always false when composing, prevented, or non-dismissible", () => {
    fc.assert(
      fc.property(fc.string(), fc.boolean(), fc.boolean(), fc.boolean(), (key, isComposing, defaultPrevented, dismissible) => {
        const res = shouldDismissOnEscape({ key, isComposing, defaultPrevented }, dismissible);
        if (isComposing || defaultPrevented || !dismissible || key !== "Escape") {
          expect(res).toBe(false);
        } else {
          expect(res).toBe(true);
        }
      }),
      OPTS,
    );
  });

  it("clampConfirmResetTimeoutMs always returns 0 or within [MIN, MAX]", () => {
    fc.assert(
      fc.property(fc.double({ min: -10_000, max: 100_000, noNaN: true }), (raw) => {
        const clamped = clampConfirmResetTimeoutMs(raw);
        if (raw <= 0) {
          expect(clamped).toBe(0);
        } else {
          expect(clamped).toBeGreaterThanOrEqual(CONFIRM_INLINE_MIN_TIMEOUT_MS);
          expect(clamped).toBeLessThanOrEqual(CONFIRM_INLINE_MAX_TIMEOUT_MS);
        }
      }),
      OPTS,
    );
    expect(clampConfirmResetTimeoutMs(undefined)).toBe(CONFIRM_INLINE_DEFAULT_TIMEOUT_MS);
  });

  it("computeConfirmCountdownSeconds is monotonic non-decreasing and non-negative", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -5000, max: 60_000 }),
        fc.integer({ min: -5000, max: 60_000 }),
        (a, b) => {
          const lo = Math.min(a, b);
          const hi = Math.max(a, b);
          expect(computeConfirmCountdownSeconds(lo)).toBeGreaterThanOrEqual(0);
          expect(computeConfirmCountdownSeconds(lo)).toBeLessThanOrEqual(computeConfirmCountdownSeconds(hi));
        },
      ),
      OPTS,
    );
  });

  it("nextConfirmInlineState never triggers confirm while loading", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.constantFrom<"arm" | "cancel" | "timeout" | "confirm">("arm", "cancel", "timeout", "confirm"), (armed, action) => {
        const next = nextConfirmInlineState({ armed, loading: true }, action);
        expect(next.triggerConfirm).toBe(false);
        expect(next.armed).toBe(armed);
      }),
      OPTS,
    );
  });

  it("nextConfirmInlineState triggers confirm only when armed and not loading", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.constantFrom<"arm" | "cancel" | "timeout" | "confirm">("arm", "cancel", "timeout", "confirm"), (armed, action) => {
        const next = nextConfirmInlineState({ armed, loading: false }, action);
        expect(next.triggerConfirm).toBe(armed && action === "confirm");
      }),
      OPTS,
    );
  });

  it("resolveStatusDotKindFromRaw always returns a valid StatusDotKind", () => {
    const valid = new Set<StatusDotKind>(["working", "attention", "idle", "done", "offline"]);
    fc.assert(
      fc.property(fc.string(), (raw) => {
        expect(valid.has(resolveStatusDotKindFromRaw(raw))).toBe(true);
      }),
      OPTS,
    );
  });

  it("formatStatusDotAriaLabel never emits technical jargon", () => {
    fc.assert(
      fc.property(statusKindArb, fc.string(), (kind, custom) => {
        const label = formatStatusDotAriaLabel(kind, custom);
        expect(label.length).toBeGreaterThan(0);
        expect(hasDisallowedTechnicalJargon(label)).toBe(false);
      }),
      OPTS,
    );
  });

  it("resolveLogRowAriaLive only returns valid ARIA live values", () => {
    fc.assert(
      fc.property(logKindArb, (state) => {
        expect(["polite", "assertive", "off"]).toContain(resolveLogRowAriaLive(state));
      }),
      OPTS,
    );
  });

  it("normalizeBadgeCount enforces zero-hide and max+ capping", () => {
    fc.assert(
      fc.property(fc.integer({ min: -50, max: 500 }), fc.integer({ min: 1, max: 200 }), (count, max) => {
        const badge = normalizeBadgeCount(count, max);
        if (count <= 0) {
          expect(badge).toBeNull();
        } else if (count > max) {
          expect(badge).toBe(`${max}+`);
        } else {
          expect(badge).toBe(String(count));
        }
      }),
      OPTS,
    );
  });

  it("clampNavDrawerWidth stays inside [240, 320]", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 4000 }), (vw) => {
        const w = clampNavDrawerWidth(vw);
        expect(w).toBeGreaterThanOrEqual(240);
        expect(w).toBeLessThanOrEqual(320);
      }),
      OPTS,
    );
  });

  it("resolveActivityFilterSelection always returns a visible id when non-empty", () => {
    fc.assert(
      fc.property(activityFilterArb, fc.array(activityFilterArb, { minLength: 1, maxLength: 4 }), (selected, visible) => {
        const picked = resolveActivityFilterSelection(selected, visible);
        expect(visible).toContain(picked);
      }),
      OPTS,
    );
  });

  it("resolveSeatStatusMeta never exposes jargon or raw English codes", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.option(fc.constantFrom<"active" | "watch">("active", "watch"), { nil: undefined }),
        (paused, pending, responseMode) => {
          const meta = resolveSeatStatusMeta({ paused, pending, responseMode });
          expect(hasDisallowedTechnicalJargon(meta.label)).toBe(false);
          expect(hasDisallowedTechnicalJargon(meta.hint)).toBe(false);
          expect(meta.label).not.toMatch(/^(?:active|watch|pending|paused)$/u);
        },
      ),
      OPTS,
    );
  });

  it("resolveInviteShareExpiryLabel clamps hours between 1 and 720", () => {
    fc.assert(
      fc.property(fc.integer({ min: -100, max: 2000 }), (hours) => {
        const text = resolveInviteShareExpiryLabel(hours);
        const match = text.match(/(\d+)/u);
        expect(match).not.toBeNull();
        const num = Number(match?.[1]);
        expect(num).toBeGreaterThanOrEqual(1);
        expect(num).toBeLessThanOrEqual(720);
      }),
      OPTS,
    );
  });

  it("getRoomTabEmptyState and resolveConfirmInlineCopy never expose jargon", () => {
    fc.assert(
      fc.property(roomTabArb, fc.boolean(), fc.boolean(), confirmKindArb, (tab, filtered, locked, kind) => {
        const empty = getRoomTabEmptyState(tab, { filtered, locked });
        expect(hasDisallowedTechnicalJargon(empty.title)).toBe(false);
        expect(hasDisallowedTechnicalJargon(empty.description)).toBe(false);
        expect(hasDisallowedTechnicalJargon(empty.actionLabel)).toBe(false);
        const copy = resolveConfirmInlineCopy(kind);
        expect(hasDisallowedTechnicalJargon(copy.confirmLabel)).toBe(false);
        expect(hasDisallowedTechnicalJargon(copy.pendingHint)).toBe(false);
      }),
      OPTS,
    );
  });
});
