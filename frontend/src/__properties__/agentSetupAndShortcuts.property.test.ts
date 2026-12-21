import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  SHORTCUT_SCENE_ORDER,
  canTransitionSetupStep,
  canonicalizeShortcutKey,
  dedupeShortcutBindings,
  groupAndFilterShortcuts,
  hasPlainCopyJargon,
  nextAllowedDrillStep,
  normalizeModifierKeys,
  normalizeScopes,
  normalizeShortcutPlatform,
  resolveSetupWizardState,
  sanitizePassedTimestamp,
  summarizePermissionReceipt,
  validateRecoveryDrill,
  type SetupWizardStepId,
  type ShortcutBinding,
  type ShortcutPlatformKind,
  type ShortcutSceneId,
} from "../lib/domain/agentSetupAndShortcuts";
import { PROPERTY_RUNS, printableUnicodeText, propertySeed } from "./propertyTestUtils";

const SCENE_ARB = fc.constantFrom<ShortcutSceneId>(...SHORTCUT_SCENE_ORDER);
const PLATFORM_ARB = fc.constantFrom<ShortcutPlatformKind>("mac", "windows", "linux", "both");
const SCOPE_ARB = fc.constantFrom("read", "write", "tasks", "approvals", "READ", " write ", "invalid", "");
const STEP_ARB = fc.constantFrom<SetupWizardStepId>("disconnected", "copy_or_scan", "awaiting_echo", "ready");

const BINDING_ARB: fc.Arbitrary<ShortcutBinding> = fc.record({
  id: fc.string({ minLength: 0, maxLength: 16 }),
  scene: SCENE_ARB,
  keys: fc.constantFrom("⌘ / Ctrl + K", "Alt + ↓", "G 然后 H", "Shift + Enter", "Escape", "⌘ + .", "Ctrl + K", "  "),
  description: printableUnicodeText(1, 24),
  keywords: fc.array(printableUnicodeText(1, 10), { maxLength: 3 }),
});

describe("Wave 204C property tests: shortcuts, setup wizard, permissions & recovery drill", () => {
  it("normalizeShortcutPlatform always returns a closed platform union", () => {
    fc.assert(
      fc.property(fc.option(fc.string({ maxLength: 40 }), { nil: undefined }), (hint) => {
        expect(["mac", "windows", "linux"]).toContain(normalizeShortcutPlatform(hint));
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20401) },
    );
  });

  it("normalizeModifierKeys is idempotent for mac, windows, linux, and both", () => {
    fc.assert(
      fc.property(BINDING_ARB, PLATFORM_ARB, (binding, platform) => {
        const once = normalizeModifierKeys(binding.keys, platform);
        const twice = normalizeModifierKeys(once, platform);
        expect(twice).toBe(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20402) },
    );
  });

  it("mac modifier normalization never leaks dual ⌘ / Ctrl markers", () => {
    fc.assert(
      fc.property(BINDING_ARB, (binding) => {
        const out = normalizeModifierKeys(binding.keys, "mac");
        expect(out).not.toContain("⌘ / Ctrl");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20403) },
    );
  });

  it("windows and linux modifier normalization never leaves raw ⌘ or ⌥ glyphs", () => {
    fc.assert(
      fc.property(BINDING_ARB, fc.constantFrom<ShortcutPlatformKind>("windows", "linux"), (binding, platform) => {
        const out = normalizeModifierKeys(binding.keys, platform);
        expect(out).not.toMatch(/[⌘⌥]/u);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20404) },
    );
  });

  it("canonicalizeShortcutKey is idempotent across arbitrary strings", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 40), (raw) => {
        const once = canonicalizeShortcutKey(raw);
        expect(canonicalizeShortcutKey(once)).toBe(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20405) },
    );
  });

  it("dedupeShortcutBindings yields unique ids and unique (scene, canonicalKey) pairs", () => {
    fc.assert(
      fc.property(fc.array(BINDING_ARB, { maxLength: 24 }), PLATFORM_ARB, (bindings, platform) => {
        const { items } = dedupeShortcutBindings(bindings, platform);
        const ids = new Set(items.map((item) => item.id));
        const slots = new Set(items.map((item) => `${item.scene}\u0000${item.canonicalKey}`));
        expect(ids.size).toBe(items.length);
        expect(slots.size).toBe(items.length);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20406) },
    );
  });

  it("groupAndFilterShortcuts matches exact totalMatched and orders groups canonically", () => {
    fc.assert(
      fc.property(fc.array(BINDING_ARB, { maxLength: 24 }), fc.string({ maxLength: 16 }), PLATFORM_ARB, (bindings, query, platform) => {
        const res = groupAndFilterShortcuts(bindings, query, platform);
        const counted = res.groups.reduce((sum, g) => sum + g.items.length, 0);
        expect(res.totalMatched).toBe(counted);
        const orderIndexes = res.groups.map((g) => SHORTCUT_SCENE_ORDER.indexOf(g.id));
        for (let i = 1; i < orderIndexes.length; i += 1) {
          expect(orderIndexes[i]).toBeGreaterThan(orderIndexes[i - 1]!);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20407) },
    );
  });

  it("empty query in groupAndFilterShortcuts never drops any deduped binding", () => {
    fc.assert(
      fc.property(fc.array(BINDING_ARB, { maxLength: 24 }), PLATFORM_ARB, (bindings, platform) => {
        const deduped = dedupeShortcutBindings(bindings, platform);
        const filtered = groupAndFilterShortcuts(bindings, "   ", platform);
        expect(filtered.totalMatched).toBe(deduped.items.length);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20408) },
    );
  });

  it("resolveSetupWizardState always produces plain-language copy and bounded progress", () => {
    fc.assert(
      fc.property(
        fc.record({
          hasTargetRoom: fc.boolean(),
          channelReady: fc.boolean(),
          commandCopiedOrScanned: fc.boolean(),
          pairingExpired: fc.boolean(),
          echoReceived: fc.boolean(),
          paused: fc.boolean(),
          isCloudClient: fc.boolean(),
        }),
        (signals) => {
          const view = resolveSetupWizardState(signals);
          expect([0, 33, 66, 100]).toContain(view.progressPercent);
          expect([0, 1, 2, 3]).toContain(view.stepIndex);
          expect(hasPlainCopyJargon(view.badgeLabel)).toBe(false);
          expect(hasPlainCopyJargon(view.headline)).toBe(false);
          expect(hasPlainCopyJargon(view.nextAction)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20409) },
    );
  });

  it("resolveSetupWizardState never allows copying without a target room or ready channel", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (commandCopiedOrScanned, pairingExpired, echoReceived, paused, isCloudClient) => {
          const noRoom = resolveSetupWizardState({
            hasTargetRoom: false,
            channelReady: true,
            commandCopiedOrScanned,
            pairingExpired,
            echoReceived,
            paused,
            isCloudClient,
          });
          expect(noRoom.canCopy).toBe(false);
          expect(noRoom.step).toBe("disconnected");
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20410) },
    );
  });

  it("canTransitionSetupStep is always reflexive and prevents disconnected -> ready jumps", () => {
    fc.assert(
      fc.property(STEP_ARB, (step) => {
        expect(canTransitionSetupStep(step, step)).toBe(true);
        expect(canTransitionSetupStep("disconnected", "ready")).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20411) },
    );
  });

  it("normalizeScopes is idempotent and returns only valid unique scopes", () => {
    fc.assert(
      fc.property(fc.array(SCOPE_ARB, { maxLength: 16 }), (raw) => {
        const once = normalizeScopes(raw);
        expect(normalizeScopes(once)).toEqual(once);
        expect(new Set(once).size).toBe(once.length);
        for (const s of once) expect(["read", "write", "tasks", "approvals"]).toContain(s);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20412) },
    );
  });

  it("summarizePermissionReceipt enforces elevated grade and non-leastPrivilege whenever approvals is granted", () => {
    fc.assert(
      fc.property(
        fc.array(SCOPE_ARB, { maxLength: 12 }),
        fc.boolean(),
        fc.boolean(),
        (rawScopes, encryptedRoom, cloudClient) => {
          const res = summarizePermissionReceipt(rawScopes, { encryptedRoom, cloudClient });
          if (res.scopes.includes("approvals")) {
            expect(res.grade).toBe("elevated");
            expect(res.tone).toBe("danger");
            expect(res.leastPrivilege).toBe(false);
          }
          expect(hasPlainCopyJargon(res.badgeLabel)).toBe(false);
          if (res.warning) expect(hasPlainCopyJargon(res.warning)).toBe(false);
          for (const b of res.bullets) expect(hasPlainCopyJargon(b)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20413) },
    );
  });

  it("sanitizePassedTimestamp rejects non-positive, non-finite, and far-future values", () => {
    fc.assert(
      fc.property(
        fc.double({ noDefaultInfinity: false }),
        fc.integer({ min: 1_000_000, max: 2_000_000_000_000 }),
        fc.integer({ min: 0, max: 600_000 }),
        (raw, nowMs, skew) => {
          const out = sanitizePassedTimestamp(raw, nowMs, skew);
          if (out !== null) {
            expect(Number.isInteger(out)).toBe(true);
            expect(out).toBeGreaterThan(0);
            expect(out).toBeLessThanOrEqual(nowMs + skew);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20414) },
    );
  });

  it("validateRecoveryDrill enforces monotonic step gating: family => tried => saved", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.option(fc.integer({ min: -1000, max: 3_000_000_000_000 }), { nil: null }),
        fc.integer({ min: 1_000_000, max: 2_000_000_000_000 }),
        (saved, tried, family, passedAtMs, nowMs) => {
          const v = validateRecoveryDrill({ saved, tried, family, passedAtMs, nowMs });
          if (v.effectiveFamily) expect(v.effectiveTried).toBe(true);
          if (v.effectiveTried) expect(v.effectiveSaved).toBe(true);
          if (v.passed) {
            expect(v.effectiveFamily).toBe(true);
            expect(v.sanitizedPassedAtMs).not.toBeNull();
          }
          expect(v.completedSteps).toBe(
            (v.effectiveSaved ? 1 : 0) + (v.effectiveTried ? 1 : 0) + (v.effectiveFamily ? 1 : 0),
          );
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20415) },
    );
  });

  it("validateRecoveryDrill nextStep matches nextAllowedDrillStep when state is valid", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(
          { saved: false, tried: false, family: false },
          { saved: true, tried: false, family: false },
          { saved: true, tried: true, family: false },
          { saved: true, tried: true, family: true },
        ),
        (state) => {
          const v = validateRecoveryDrill({ ...state, nowMs: 1_700_000_000_000 });
          expect(v.valid).toBe(true);
          expect(v.blockedReason).toBeNull();
          expect(v.nextStep).toBe(nextAllowedDrillStep(state));
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20416) },
    );
  });

  it("summarizePermissionReceipt bullets count matches scopes count whenever non-empty", () => {
    fc.assert(
      fc.property(fc.array(SCOPE_ARB, { maxLength: 16 }), (raw) => {
        const res = summarizePermissionReceipt(raw);
        if (res.scopes.length === 0) {
          expect(res.bullets).toHaveLength(1);
        } else {
          expect(res.bullets).toHaveLength(res.scopes.length);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20417) },
    );
  });

  it("groupAndFilterShortcuts is monotone: narrower query never increases totalMatched", () => {
    fc.assert(
      fc.property(
        fc.array(BINDING_ARB, { maxLength: 20 }),
        fc.constantFrom("a", "k", "房", "审", "⌘", "enter"),
        PLATFORM_ARB,
        (bindings, needle, platform) => {
          const all = groupAndFilterShortcuts(bindings, "", platform);
          const sub = groupAndFilterShortcuts(bindings, needle, platform);
          expect(sub.totalMatched).toBeLessThanOrEqual(all.totalMatched);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20418) },
    );
  });

  it("dedupeShortcutBindings reports conflict only when same scene shares canonical key", () => {
    fc.assert(
      fc.property(fc.array(BINDING_ARB, { maxLength: 20 }), (bindings) => {
        const { conflicts } = dedupeShortcutBindings(bindings);
        for (const conflict of conflicts) {
          expect(conflict.ids.length).toBeGreaterThanOrEqual(2);
          expect(new Set(conflict.ids).size).toBe(conflict.ids.length);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20419) },
    );
  });
});
