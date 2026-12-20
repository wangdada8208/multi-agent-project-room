import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";
import {
  FIRST_UNLOCK_STAGES,
  ONBOARDING_STEP_KEYS,
  WORKSTREAM_STEP_STAGES,
  advanceFirstUnlockStageMonotonic,
  clampDurationMs,
  classifySafeMarkdownUrl,
  copyTextWithFallback,
  createInitialOnboardingWizardState,
  describeFirstUnlockStage,
  findBannedJargon,
  firstUnlockProgressPercent,
  firstUnlockStageOrder,
  formatElapsedDurationMs,
  formatTabularElapsedClock,
  hasBannedJargon,
  normalizeWorkstreamStepStage,
  resolveOnboardingStepVisualState,
  summarizeWorkstreamStages,
  transitionClipboardCopyState,
  transitionOnboardingWizard,
  workstreamStageMeta,
  type FirstUnlockStage,
  type OnboardingWizardEvent,
} from "../lib/domain/workstreamOnboardingFlow";

const MAX_DURATION_MS = 99 * 24 * 60 * 60 * 1000;

describe("workstreamOnboardingFlow property checks (fixed seed)", () => {
  it("normalizes arbitrary workState/phaseCode pairs into the four closed stages without jargon", () => {
    fc.assert(
      fc.property(
        fc.option(unicodeText(0, 24), { nil: undefined }),
        fc.option(unicodeText(0, 24), { nil: undefined }),
        (workState, phaseCode) => {
          const stage = normalizeWorkstreamStepStage({ workState, phaseCode });
          expect(WORKSTREAM_STEP_STAGES).toContain(stage);
          const meta = workstreamStageMeta(stage);
          expect(hasBannedJargon(meta.label)).toBe(false);
          expect(hasBannedJargon(meta.detail)).toBe(false);
        },
      ),
      { seed: propertySeed(20101), numRuns: PROPERTY_RUNS },
    );
  });

  it("keeps summarizeWorkstreamStages total equal to the sum of all stage buckets", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom(...WORKSTREAM_STEP_STAGES), { minLength: 0, maxLength: 40 }),
        (stages) => {
          const summary = summarizeWorkstreamStages(stages);
          expect(summary.total).toBe(stages.length);
          expect(summary.needsDecision + summary.done + summary.working + summary.understanding).toBe(stages.length);
          expect(hasBannedJargon(summary.overviewText)).toBe(false);
        },
      ),
      { seed: propertySeed(20102), numRuns: PROPERTY_RUNS },
    );
  });

  it("clamps every numeric duration into [0, 99 days] as a finite integer", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false, noDefaultInfinity: false }), (raw) => {
        const clamped = clampDurationMs(raw);
        expect(Number.isFinite(clamped)).toBe(true);
        expect(Number.isInteger(clamped)).toBe(true);
        expect(clamped).toBeGreaterThanOrEqual(0);
        expect(clamped).toBeLessThanOrEqual(MAX_DURATION_MS);
      }),
      { seed: propertySeed(20103), numRuns: PROPERTY_RUNS },
    );
  });

  it("never emits NaN, Infinity, or empty strings from formatElapsedDurationMs", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false, noDefaultInfinity: false }), (raw) => {
        const formatted = formatElapsedDurationMs(raw);
        expect(formatted.length).toBeGreaterThan(0);
        expect(formatted).not.toMatch(/NaN|Infinity|undefined|null/u);
        expect(hasBannedJargon(formatted)).toBe(false);
      }),
      { seed: propertySeed(20104), numRuns: PROPERTY_RUNS },
    );
  });

  it("always formats tabular clocks as HH:MM:SS or MM:SS", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false, noDefaultInfinity: false }), (raw) => {
        const clock = formatTabularElapsedClock(raw);
        expect(clock).toMatch(/^\d{2}:\d{2}(:\d{2})?$/u);
      }),
      { seed: propertySeed(20105), numRuns: PROPERTY_RUNS },
    );
  });

  it("enforces strictly monotonic first-unlock progress across arbitrary stage sequences", () => {
    fc.assert(
      fc.property(
        fc.array(fc.oneof(fc.constantFrom(...FIRST_UNLOCK_STAGES), unicodeText(0, 12)), { maxLength: 30 }),
        (candidates) => {
          let current: FirstUnlockStage = FIRST_UNLOCK_STAGES[0];
          let prevOrder = firstUnlockStageOrder(current);
          let prevPercent = firstUnlockProgressPercent(current);
          for (const candidate of candidates) {
            current = advanceFirstUnlockStageMonotonic(current, candidate);
            const nextOrder = firstUnlockStageOrder(current);
            const nextPercent = firstUnlockProgressPercent(current);
            expect(nextOrder).toBeGreaterThanOrEqual(prevOrder);
            expect(nextPercent).toBeGreaterThanOrEqual(prevPercent);
            prevOrder = nextOrder;
            prevPercent = nextPercent;
          }
        },
      ),
      { seed: propertySeed(20106), numRuns: PROPERTY_RUNS },
    );
  });

  it("keeps describeFirstUnlockStage jargon-free with percent == stepNumber * 25", () => {
    fc.assert(
      fc.property(fc.constantFrom(...FIRST_UNLOCK_STAGES), fc.boolean(), (stage, slow) => {
        const desc = describeFirstUnlockStage(stage, slow);
        expect(desc.percent).toBe(desc.stepNumber * 25);
        expect(hasBannedJargon(desc.headline)).toBe(false);
        expect(hasBannedJargon(desc.guidance)).toBe(false);
      }),
      { seed: propertySeed(20107), numRuns: PROPERTY_RUNS },
    );
  });

  it("preserves wizard invariants across arbitrary onboarding event sequences", () => {
    const eventArb: fc.Arbitrary<OnboardingWizardEvent> = fc.oneof(
      fc.constantFrom("solo" as const, "team" as const).map((scenario) => ({ type: "select_scenario" as const, scenario })),
      fc.constant({ type: "next" as const }),
      fc.constant({ type: "prev" as const }),
      fc.integer({ min: -50, max: 50 }).map((step) => ({ type: "jump" as const, step })),
      fc.constantFrom(...ONBOARDING_STEP_KEYS).map((key) => ({ type: "skip_step" as const, key })),
      fc.constantFrom(...ONBOARDING_STEP_KEYS).map((key) => ({ type: "unskip_step" as const, key })),
      fc.constant({ type: "dismiss" as const }),
      fc.constant({ type: "restore" as const }),
    );

    fc.assert(
      fc.property(fc.array(eventArb, { maxLength: 40 }), (events) => {
        let state = createInitialOnboardingWizardState();
        for (const event of events) {
          state = transitionOnboardingWizard(state, event);
          expect([0, 1, 2]).toContain(state.step);
          expect(new Set(state.skippedSteps).size).toBe(state.skippedSteps.length);
          expect(["solo", "team"]).toContain(state.scenario);
        }
        const dismissed = transitionOnboardingWizard(state, { type: "dismiss" });
        expect(dismissed.dismissed).toBe(true);
        const restored = transitionOnboardingWizard(dismissed, { type: "restore" });
        expect(restored.dismissed).toBe(false);
        expect(restored.step).toBe(state.step);
      }),
      { seed: propertySeed(20108), numRuns: PROPERTY_RUNS },
    );
  });

  it("rejects every obfuscated javascript/data/vbscript/file URL in classifySafeMarkdownUrl", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("javascript:", "JavaScript:", "DATA:", "vbscript:", "file:", "blob:", "mailto:", "ftp:"),
        unicodeText(0, 60),
        (scheme, rest) => {
          const result = classifySafeMarkdownUrl(`${scheme}${rest}`);
          expect(result.safe).toBe(false);
        },
      ),
      { seed: propertySeed(20109), numRuns: PROPERTY_RUNS },
    );
  });

  it("never marks protocol-relative, backslash, or control-containing URLs safe", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          unicodeText(0, 40).map((s) => `//${s}`),
          unicodeText(0, 40).map((s) => `/a\\${s}`),
          unicodeText(0, 40).map((s) => `/a\u0000${s}`),
        ),
        (raw) => {
          expect(classifySafeMarkdownUrl(raw).safe).toBe(false);
        },
      ),
      { seed: propertySeed(20110), numRuns: PROPERTY_RUNS },
    );
  });

  it("accepts generated safe https URLs with external=true", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-z0-9]{2,12}$/),
        fc.stringMatching(/^[a-z0-9-]{0,16}$/),
        (host, slug) => {
          const url = `https://${host}.example.com/${slug}`;
          expect(classifySafeMarkdownUrl(url)).toEqual({ safe: true, href: url, external: true });
        },
      ),
      { seed: propertySeed(20111), numRuns: PROPERTY_RUNS },
    );
  });

  it("accepts generated relative /rooms/ paths with external=false", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9_-]{1,24}$/), (roomId) => {
        const path = `/rooms/${roomId}`;
        expect(classifySafeMarkdownUrl(path)).toEqual({ safe: true, href: path, external: false });
      }),
      { seed: propertySeed(20112), numRuns: PROPERTY_RUNS },
    );
  });

  it("never throws from copyTextWithFallback and maintains coherent result flags", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.string({ minLength: 0, maxLength: 30 }),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        async (text, hasClipboard, clipboardOk, execOk) => {
          const clipboardWrite = hasClipboard
            ? async () => {
                if (!clipboardOk) throw new Error("blocked");
              }
            : undefined;
          const execCopy = () => execOk;
          const result = await copyTextWithFallback(text, { clipboardWrite, execCopy });
          if (!text) {
            expect(result.ok).toBe(false);
            expect(result.state).toBe("failed");
            return;
          }
          if (hasClipboard && clipboardOk) {
            expect(result).toEqual({ ok: true, method: "clipboard", state: "copied" });
          } else if (execOk) {
            expect(result).toEqual({ ok: true, method: "exec_command", state: "fallback_copied" });
          } else {
            expect(result).toEqual({ ok: false, method: "none", state: "failed" });
          }
        },
      ),
      { seed: propertySeed(20113), numRuns: PROPERTY_RUNS },
    );
  });

  it("always resets clipboard state machine back to idle", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("idle" as const, "copying" as const, "copied" as const, "fallback_copied" as const, "failed" as const),
        (state) => {
          expect(transitionClipboardCopyState(state, { type: "reset" })).toBe("idle");
        },
      ),
      { seed: propertySeed(20114), numRuns: PROPERTY_RUNS },
    );
  });

  it("keeps findBannedJargon empty iff hasBannedJargon is false", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), (text) => {
        expect(findBannedJargon(text).length === 0).toBe(!hasBannedJargon(text));
      }),
      { seed: propertySeed(20115), numRuns: PROPERTY_RUNS },
    );
  });

  it("preserves onboarding step visual state priority for all boolean combinations", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (done, active, skipped) => {
        const result = resolveOnboardingStepVisualState({ done, active, skipped });
        if (done) expect(result).toBe("done");
        else if (active) expect(result).toBe("active");
        else if (skipped) expect(result).toBe("skipped");
        else expect(result).toBe("upcoming");
      }),
      { seed: propertySeed(20116), numRuns: PROPERTY_RUNS },
    );
  });

  it("assigns strictly unique orders 0..3 across the four workstream stages", () => {
    const orders = WORKSTREAM_STEP_STAGES.map((stage) => workstreamStageMeta(stage).order).sort((a, b) => a - b);
    expect(orders).toEqual([0, 1, 2, 3]);
  });

  it("keeps arbitrary markdown link classification total and never throws", () => {
    fc.assert(
      fc.property(unicodeText(0, 120), (raw) => {
        const result = classifySafeMarkdownUrl(raw);
        expect(typeof result.safe).toBe("boolean");
        if (result.safe) {
          expect(result.href.length).toBeGreaterThan(0);
          expect(typeof result.external).toBe("boolean");
        } else {
          expect(result.reason.length).toBeGreaterThan(0);
        }
      }),
      { seed: propertySeed(20117), numRuns: PROPERTY_RUNS },
    );
  });
});
