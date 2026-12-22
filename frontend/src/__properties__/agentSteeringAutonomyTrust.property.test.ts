import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildEncryptionReassurance,
  buildKeyRotationHealingSteps,
  buildLivingBreadcrumbs,
  buildMidTaskSteeringDraft,
  classifyAutonomyDecision,
  deriveTrustLockState,
  evaluateRoutineAutonomy,
  formatElapsedPlain,
  isPlainLanguageSafe,
  LOCKED_BREADCRUMB_PLACEHOLDER,
  normalizeBreadcrumbState,
  redactTechnicalIdentifier,
  sanitizeSteeringLabel,
  shouldOfferMidTaskSteering,
  sortDecisionsByApprovalUrgency,
  steeringAriaLabel,
  stripControlAndBidiChars,
  truncateGraphemes,
  type ActionImpactScope,
  type ActionReversibility,
  type AutonomyTier,
  type BreadcrumbInput,
  type SteeringActionKind,
  type TrustLockState,
} from "../lib/domain/agentSteeringAutonomyTrust";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

const impactArb: fc.Arbitrary<ActionImpactScope> = fc.constantFrom(
  "local_readonly",
  "room_internal",
  "external_shared",
  "account_billing",
);

const reversibilityArb: fc.Arbitrary<ActionReversibility> = fc.constantFrom(
  "reversible",
  "hard_to_undo",
  "irreversible",
);

const steeringActionArb: fc.Arbitrary<SteeringActionKind> = fc.constantFrom(
  "steer",
  "pause",
  "continue",
  "retry",
  "review",
);

const tierArb: fc.Arbitrary<AutonomyTier> = fc.constantFrom(
  "auto_quiet",
  "auto_notify",
  "ask_first",
  "strict_confirm",
);

const trustStateArb: fc.Arbitrary<TrustLockState> = fc.constantFrom(
  "verified",
  "connecting",
  "locked",
  "key_changed",
  "recovery_needed",
);

const breadcrumbInputArb: fc.Arbitrary<BreadcrumbInput> = fc.record({
  seatId: fc.oneof(fc.string({ minLength: 0, maxLength: 24 }), fc.constantFrom("", "__proto__", "constructor", "seat-a", "seat-b")),
  seatName: fc.option(unicodeText(0, 32), { nil: undefined }),
  workState: fc.oneof(fc.constantFrom("working", "blocked", "needs_review", "review", "running", "idle", "other"), fc.constant(null)),
  stepSummary: fc.option(unicodeText(0, 120), { nil: undefined }),
  updatedAt: fc.oneof(
    fc.integer({ min: -5_000, max: 2_000_000_000_000 }),
    fc.constantFrom(null, undefined, "invalid-date", "2026-12-21T08:00:00.000Z"),
  ),
});

const TIER_ORDER: Readonly<Record<AutonomyTier, number>> = {
  strict_confirm: 0,
  ask_first: 1,
  auto_notify: 2,
  auto_quiet: 3,
};

describe("Wave 210C agentSteeringAutonomyTrust property invariants", () => {
  it("stripControlAndBidiChars never emits C0/C1 control or bidi override characters", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), (raw) => {
        const cleaned = stripControlAndBidiChars(raw);
        expect(cleaned).not.toMatch(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/u);
        expect(cleaned).toBe(cleaned.trim());
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21001) },
    );
  });

  it("stripControlAndBidiChars is idempotent", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), (raw) => {
        const once = stripControlAndBidiChars(raw);
        expect(stripControlAndBidiChars(once)).toBe(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21002) },
    );
  });

  it("truncateGraphemes never exceeds positive maxLen", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), fc.integer({ min: 1, max: 64 }), (text, maxLen) => {
        const out = truncateGraphemes(text, maxLen);
        expect(Array.from(out).length).toBeLessThanOrEqual(maxLen);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21003) },
    );
  });

  it("truncateGraphemes is idempotent for any valid maxLen", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), fc.integer({ min: 1, max: 64 }), (text, maxLen) => {
        const once = truncateGraphemes(text, maxLen);
        expect(truncateGraphemes(once, maxLen)).toBe(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21004) },
    );
  });

  it("redactTechnicalIdentifier never exposes raw 0x hex or long hex fingerprints", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.uint8Array({ minLength: 20, maxLength: 32 }).map((b) => `0x${[...b].map((x) => x.toString(16).padStart(2, "0")).join("")}`),
          fc.uint8Array({ minLength: 16, maxLength: 32 }).map((b) => [...b].map((x) => x.toString(16).padStart(2, "0")).join("")),
          unicodeText(0, 50),
        ),
        (raw) => {
          const out = redactTechnicalIdentifier(raw);
          expect(out).not.toMatch(/0x[0-9a-f]{8,}|\b[0-9a-f]{24,}\b/iu);
          expect(out.length).toBeGreaterThan(0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21005) },
    );
  });

  it("sanitizeSteeringLabel never exceeds maxLen and never returns empty when fallback exists", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), fc.integer({ min: 1, max: 48 }), (raw, maxLen) => {
        const out = sanitizeSteeringLabel(raw, "默认助手", maxLen);
        expect(Array.from(out).length).toBeLessThanOrEqual(maxLen);
        expect(out.length).toBeGreaterThan(0);
        expect(out).not.toMatch(/0x[0-9a-f]{8,}|\b[0-9a-f]{24,}\b/iu);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21006) },
    );
  });

  it("normalizeBreadcrumbState always returns one of the 4 canonical states", () => {
    fc.assert(
      fc.property(fc.anything(), (value) => {
        expect(["working", "blocked", "needs_review", "idle"]).toContain(normalizeBreadcrumbState(value));
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21007) },
    );
  });

  it("formatElapsedPlain never returns negative numbers or NaN", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -1_000_000, max: 3_000_000_000_000 }),
        fc.integer({ min: 0, max: 3_000_000_000_000 }),
        (ts, nowMs) => {
          const out = formatElapsedPlain(ts, nowMs);
          expect(out).not.toContain("-");
          expect(out).not.toContain("NaN");
          expect(out).not.toContain("Infinity");
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21008) },
    );
  });

  it("buildLivingBreadcrumbs always satisfies totalCount === visible.length + hiddenCount", () => {
    fc.assert(
      fc.property(
        fc.array(breadcrumbInputArb, { maxLength: 30 }),
        fc.integer({ min: -5, max: 15 }),
        fc.boolean(),
        (inputs, maxVisible, locked) => {
          const summary = buildLivingBreadcrumbs(inputs, { maxVisible, locked, nowMs: 1_800_000_000_000 });
          expect(summary.totalCount).toBe(summary.visible.length + summary.hiddenCount);
          expect(summary.visible.length).toBeLessThanOrEqual(6);
          if (summary.totalCount > 0) expect(summary.visible.length).toBeGreaterThanOrEqual(1);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21009) },
    );
  });

  it("buildLivingBreadcrumbs never emits duplicate seatIds", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { maxLength: 30 }), (inputs) => {
        const summary = buildLivingBreadcrumbs(inputs, { maxVisible: 6, nowMs: 1_800_000_000_000 });
        const ids = summary.visible.map((item) => item.seatId);
        expect(new Set(ids).size).toBe(ids.length);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21010) },
    );
  });

  it("buildLivingBreadcrumbs never emits prototype keys", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { maxLength: 20 }), (inputs) => {
        const summary = buildLivingBreadcrumbs(inputs, { maxVisible: 6, nowMs: 1_800_000_000_000 });
        for (const item of summary.visible) {
          expect(["__proto__", "constructor", "prototype"]).not.toContain(item.seatId.toLowerCase());
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21011) },
    );
  });

  it("buildLivingBreadcrumbs visible list is monotonically ordered by priority", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { maxLength: 25 }), (inputs) => {
        const summary = buildLivingBreadcrumbs(inputs, { maxVisible: 6, nowMs: 1_800_000_000_000 });
        for (let i = 1; i < summary.visible.length; i += 1) {
          expect(summary.visible[i].priority).toBeGreaterThanOrEqual(summary.visible[i - 1].priority);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21012) },
    );
  });

  it("buildLivingBreadcrumbs is fail-closed when locked (no summaries, no elapsed, no steer)", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { maxLength: 20 }), (inputs) => {
        const summary = buildLivingBreadcrumbs(inputs, { locked: true, maxVisible: 6, nowMs: 1_800_000_000_000 });
        expect(summary.locked).toBe(true);
        for (const item of summary.visible) {
          expect(item.summary).toBe(LOCKED_BREADCRUMB_PLACEHOLDER);
          expect(item.elapsedLabel).toBe("");
          expect(item.updatedAtMs).toBe(0);
          expect(item.canSteer).toBe(false);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21013) },
    );
  });

  it("buildLivingBreadcrumbs countsByState always sum to totalCount", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { maxLength: 30 }), (inputs) => {
        const summary = buildLivingBreadcrumbs(inputs, { nowMs: 1_800_000_000_000 });
        const sum = summary.countsByState.working
          + summary.countsByState.blocked
          + summary.countsByState.needs_review
          + summary.countsByState.idle;
        expect(sum).toBe(summary.totalCount);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21014) },
    );
  });

  it("buildLivingBreadcrumbs is invariant to input permutation", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { maxLength: 20 }), (inputs) => {
        const forward = buildLivingBreadcrumbs(inputs, { maxVisible: 6, nowMs: 1_800_000_000_000 });
        const backward = buildLivingBreadcrumbs([...inputs].reverse(), { maxVisible: 6, nowMs: 1_800_000_000_000 });
        expect(backward.visible.map((i) => i.seatId)).toEqual(forward.visible.map((i) => i.seatId));
        expect(backward.totalCount).toBe(forward.totalCount);
        expect(backward.countsByState).toEqual(forward.countsByState);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21015) },
    );
  });

  it("steeringAriaLabel always includes seatName and stateLabel", () => {
    fc.assert(
      fc.property(fc.array(breadcrumbInputArb, { minLength: 1, maxLength: 10 }), (inputs) => {
        const summary = buildLivingBreadcrumbs(inputs, { nowMs: 1_800_000_000_000 });
        for (const item of summary.visible) {
          const aria = steeringAriaLabel(item);
          expect(aria).toContain(item.seatName);
          expect(aria).toContain(item.stateLabel);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21016) },
    );
  });

  it("shouldOfferMidTaskSteering matches non-idle states exactly", () => {
    fc.assert(
      fc.property(fc.constantFrom("working", "blocked", "needs_review", "idle" as const), (state) => {
        expect(shouldOfferMidTaskSteering(state)).toBe(state !== "idle");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21017) },
    );
  });

  it("buildMidTaskSteeringDraft is idempotent when applied repeatedly", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 1, maxLength: 20 }).filter((s) => /[a-z0-9\u4e00-\u9fff]/iu.test(s)),
        steeringActionArb,
        unicodeText(0, 40),
        (name, action, draft) => {
          const once = buildMidTaskSteeringDraft({ assistantName: name, action, existingDraft: draft });
          const twice = buildMidTaskSteeringDraft({ assistantName: name, action, existingDraft: once });
          expect(twice).toBe(once);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21018) },
    );
  });

  it("buildMidTaskSteeringDraft never emits double @@ prefix for alphanumeric assistant names", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[A-Za-z0-9_-]{1,16}$/),
        steeringActionArb,
        unicodeText(0, 30),
        (name, action, draft) => {
          const out = buildMidTaskSteeringDraft({ assistantName: `@@${name}`, action, existingDraft: draft });
          expect(out.startsWith(`@${name}`)).toBe(true);
          expect(out.startsWith("@@")).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21019) },
    );
  });

  it("buildMidTaskSteeringDraft never outputs control or bidi override chars", () => {
    fc.assert(
      fc.property(unicodeText(0, 30), steeringActionArb, unicodeText(0, 40), unicodeText(0, 30), (name, action, draft, hint) => {
        const out = buildMidTaskSteeringDraft({ assistantName: name, action, existingDraft: draft, hint });
        expect(out).not.toMatch(/[\u0000-\u0009\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21020) },
    );
  });

  it("classifyAutonomyDecision always requires human approval for irreversible or account_billing actions", () => {
    fc.assert(
      fc.property(
        impactArb,
        reversibilityArb,
        fc.double({ min: -1, max: 2, noNaN: false }),
        fc.boolean(),
        fc.boolean(),
        (impact, reversibility, confidence, affectsOtherPeople, explicitSensitive) => {
          const out = classifyAutonomyDecision({ impact, reversibility, confidence, affectsOtherPeople, explicitSensitive });
          if (reversibility === "irreversible" || impact === "account_billing" || explicitSensitive) {
            expect(out.tier).toBe("strict_confirm");
            expect(out.requiresHumanApproval).toBe(true);
            expect(out.requiresSoloConfirmation).toBe(true);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21021) },
    );
  });

  it("classifyAutonomyDecision always requires human approval for external_shared, hard_to_undo, or affectsOtherPeople", () => {
    fc.assert(
      fc.property(
        impactArb,
        reversibilityArb,
        fc.double({ min: 0, max: 1, noNaN: true }),
        fc.boolean(),
        (impact, reversibility, confidence, affectsOtherPeople) => {
          const out = classifyAutonomyDecision({ impact, reversibility, confidence, affectsOtherPeople });
          if (impact === "external_shared" || reversibility === "hard_to_undo" || affectsOtherPeople || confidence < 0.5) {
            expect(out.requiresHumanApproval).toBe(true);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21022) },
    );
  });

  it("classifyAutonomyDecision fails closed to human approval for any unknown impact or reversibility", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 1, maxLength: 16 }).filter((s) => !["local_readonly", "room_internal", "external_shared", "account_billing"].includes(s)),
        fc.string({ minLength: 1, maxLength: 16 }).filter((s) => !["reversible", "hard_to_undo", "irreversible"].includes(s)),
        (impact, reversibility) => {
          expect(classifyAutonomyDecision({ impact, reversibility, confidence: 1 }).requiresHumanApproval).toBe(true);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21023) },
    );
  });

  it("classifyAutonomyDecision outputs plain language without jargon across all combinations", () => {
    fc.assert(
      fc.property(impactArb, reversibilityArb, fc.double({ min: 0, max: 1 }), fc.boolean(), fc.boolean(), (impact, reversibility, confidence, others, sensitive) => {
        const out = classifyAutonomyDecision({ impact, reversibility, confidence, affectsOtherPeople: others, explicitSensitive: sensitive });
        expect(isPlainLanguageSafe(out.badgeLabel)).toBe(true);
        expect(isPlainLanguageSafe(out.title)).toBe(true);
        expect(isPlainLanguageSafe(out.explanation)).toBe(true);
        expect(isPlainLanguageSafe(out.consequenceHint)).toBe(true);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21024) },
    );
  });

  it("evaluateRoutineAutonomy monitor mode never requires human approval", () => {
    fc.assert(
      fc.property(fc.integer({ min: -5, max: 100 }), (runs) => {
        const out = evaluateRoutineAutonomy("monitor", runs);
        expect(out.requiresHumanApproval).toBe(false);
        expect(out.tier).toBe("auto_quiet");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21025) },
    );
  });

  it("evaluateRoutineAutonomy execute mode is monotone in frequency risk", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 5 }), fc.integer({ min: 6, max: 24 }), (lowRuns, highRuns) => {
        const low = evaluateRoutineAutonomy("execute", lowRuns);
        const high = evaluateRoutineAutonomy("execute", highRuns);
        expect(TIER_ORDER[high.tier]).toBeLessThanOrEqual(TIER_ORDER[low.tier]);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21026) },
    );
  });

  it("sortDecisionsByApprovalUrgency preserves length and orders most urgent first", () => {
    fc.assert(
      fc.property(fc.array(fc.record({ id: fc.string(), tier: tierArb }), { maxLength: 30 }), (items) => {
        const sorted = sortDecisionsByApprovalUrgency(items);
        expect(sorted).toHaveLength(items.length);
        for (let i = 1; i < sorted.length; i += 1) {
          expect(TIER_ORDER[sorted[i].tier]).toBeGreaterThanOrEqual(TIER_ORDER[sorted[i - 1].tier]);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21027) },
    );
  });

  it("deriveTrustLockState always yields key_changed when encrypted && keyChanged", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), fc.boolean(), (ready, connecting, vaultMissing, hasBackupDrill) => {
        expect(deriveTrustLockState({ encrypted: true, ready, connecting, keyChanged: true, vaultMissing, hasBackupDrill }))
          .toBe("key_changed");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21028) },
    );
  });

  it("buildEncryptionReassurance never leaks hex fingerprints or engineering jargon even with adversarial member names", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.integer({ min: -10, max: 100 }),
        unicodeText(0, 60),
        (encrypted, ready, connecting, keyChanged, vaultMissing, memberCount, changedMemberName) => {
          const out = buildEncryptionReassurance({
            encrypted,
            ready,
            connecting,
            keyChanged,
            vaultMissing,
            memberCount,
            changedMemberName,
          });
          expect(isPlainLanguageSafe(out.headline)).toBe(true);
          expect(isPlainLanguageSafe(out.metaphor)).toBe(true);
          expect(isPlainLanguageSafe(out.detail)).toBe(true);
          expect(isPlainLanguageSafe(out.memberNote)).toBe(true);
          expect(isPlainLanguageSafe(out.calmFooter)).toBe(true);
          expect(out.recoverySteps).toHaveLength(3);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21029) },
    );
  });

  it("buildKeyRotationHealingSteps always produces 3 ordered jargon-free steps", () => {
    fc.assert(
      fc.property(trustStateArb, (state) => {
        const steps = buildKeyRotationHealingSteps(state);
        expect(steps).toHaveLength(3);
        expect(steps.map((s) => s.step)).toEqual([1, 2, 3]);
        for (const step of steps) {
          expect(isPlainLanguageSafe(step.title)).toBe(true);
          expect(isPlainLanguageSafe(step.detail)).toBe(true);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(21030) },
    );
  });
});

// Additional targeted property suites covering edge cases and algebraic laws.
describe("Wave 210C algebraic & boundary property matrix", () => {
  const states: readonly TrustLockState[] = ["verified", "connecting", "locked", "key_changed", "recovery_needed"];
  it.each(states)("reassurance state %s maps deterministically from canonical inputs", (state) => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 50 }), (memberCount) => {
        const input = state === "verified" ? { encrypted: true, ready: true, memberCount }
          : state === "connecting" ? { encrypted: true, connecting: true, memberCount }
            : state === "locked" ? { encrypted: true, ready: false, memberCount }
              : state === "key_changed" ? { encrypted: true, keyChanged: true, memberCount }
                : { encrypted: true, ready: true, hasBackupDrill: false, memberCount };
        const a = buildEncryptionReassurance(input);
        const b = buildEncryptionReassurance(input);
        expect(a).toEqual(b);
        expect(a.state).toBe(state);
      }),
      { numRuns: 50, seed: propertySeed(21040) },
    );
  });

  const impacts: readonly ActionImpactScope[] = ["local_readonly", "room_internal", "external_shared", "account_billing"];
  const revs: readonly ActionReversibility[] = ["reversible", "hard_to_undo", "irreversible"];
  for (const impact of impacts) {
    for (const reversibility of revs) {
      it(`autonomy decision for (${impact}, ${reversibility}) satisfies monotonicity on explicitSensitive`, () => {
        fc.assert(
          fc.property(fc.double({ min: 0, max: 1, noNaN: true }), (confidence) => {
            const normal = classifyAutonomyDecision({ impact, reversibility, confidence, explicitSensitive: false });
            const sensitive = classifyAutonomyDecision({ impact, reversibility, confidence, explicitSensitive: true });
            expect(TIER_ORDER[sensitive.tier]).toBeLessThanOrEqual(TIER_ORDER[normal.tier]);
          }),
          { numRuns: 40, seed: propertySeed(21050) },
        );
      });
    }
  }
});
