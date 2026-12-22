import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  acquireDecisionLock,
  CALM_STANDARD_BEZIER,
  clampDurationMs,
  createDecisionLockSet,
  DAMPED_SPRING_GENTLE,
  decisionActionGuard,
  describeRoomLockPlainly,
  formatSearchPositionLabel,
  hasEngineeringJargon,
  isDecisionLocked,
  isPrototypeKey,
  isRestrainedSpring,
  isValidCubicBezier,
  MAX_CALM_DURATION_MS,
  rankMentionCandidates,
  rankSlashCommands,
  releaseDecisionLock,
  resolveCubicBezier,
  resolveLayoutMode,
  resolveMenuActiveIndex,
  resolveTransitionForMotion,
  safeMemberCount,
  sanitizeDecisionKey,
  sliceSearchHighlight,
  stepSearchMatchIndex,
  transitionDecisionState,
  type DecisionCardStatus,
  type DecisionTransitionEvent,
  type MentionCandidateActor,
} from "../lib/domain/roomDecisionAndMotion";
import { PROPERTY_RUNS, propertySeed, printableUnicodeText, unicodeText } from "./propertyTestUtils";

const ALL_STATUSES: DecisionCardStatus[] = ["pending", "syncing", "approved", "denied", "expired"];
const ALL_EVENTS: DecisionTransitionEvent[] = ["approve", "deny", "sync_done", "sync_failed", "expire", "reset"];
const ALL_ACTORS: MentionCandidateActor[] = ["shortcut", "local", "cloud", "human"];

describe("roomDecisionAndMotion property tests", () => {
  it("sanitizeDecisionKey never returns empty, control chars, or prototype keys", () => {
    fc.assert(
      fc.property(unicodeText(0, 160), (raw) => {
        const key = sanitizeDecisionKey(raw);
        expect(key.length).toBeGreaterThan(0);
        expect(isPrototypeKey(key)).toBe(false);
        expect(key).not.toMatch(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u);
      }),
      { seed: propertySeed(20801), numRuns: PROPERTY_RUNS },
    );
  });

  it("acquireDecisionLock then acquire again always rejects duplicate while release frees it", () => {
    fc.assert(
      fc.property(printableUnicodeText(1, 32), (raw) => {
        const trimmed = raw.trim();
        if (!trimmed || isPrototypeKey(trimmed)) return;
        const set0 = createDecisionLockSet();
        const r1 = acquireDecisionLock(set0, raw);
        if (!r1.acquired) return;
        expect(isDecisionLocked(r1.next, raw)).toBe(true);
        const r2 = acquireDecisionLock(r1.next, raw);
        expect(r2.acquired).toBe(false);
        const released = releaseDecisionLock(r1.next, raw);
        expect(isDecisionLocked(released, raw)).toBe(false);
      }),
      { seed: propertySeed(20802), numRuns: PROPERTY_RUNS },
    );
  });

  it("decision state machine is deterministic and terminal approved/denied states are absorbing", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(...ALL_STATUSES),
        fc.constantFrom(...ALL_EVENTS),
        printableUnicodeText(0, 24),
        (status, event, name) => {
          const r1 = transitionDecisionState(status, event, name);
          const r2 = transitionDecisionState(status, event, name);
          expect(r1).toEqual(r2);
          expect(hasEngineeringJargon(r1.announcement)).toBe(false);
          if (status === "approved" || status === "denied") {
            expect(r1.accepted).toBe(false);
            expect(r1.status).toBe(status);
            expect(r1.locked).toBe(true);
          }
        },
      ),
      { seed: propertySeed(20803), numRuns: PROPERTY_RUNS },
    );
  });

  it("decisionActionGuard allows actions iff pending, !busy, !locked, and canDecide", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(...ALL_STATUSES),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (status, busy, canDecide, locked) => {
          const guard = decisionActionGuard({ status, busy, canDecide, locked });
          const expected = status === "pending" && !busy && !locked && canDecide;
          expect(guard.canApprove).toBe(expected);
          expect(guard.canDeny).toBe(expected);
          expect(guard.disabledReason === null).toBe(expected);
          if (guard.disabledReason) expect(hasEngineeringJargon(guard.disabledReason)).toBe(false);
        },
      ),
      { seed: propertySeed(20804), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveMenuActiveIndex always stays in [0, count - 1] for positive count", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -500, max: 500 }),
        fc.integer({ min: -500, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        (current, delta, count) => {
          const idx = resolveMenuActiveIndex(current, delta, count);
          expect(idx).toBeGreaterThanOrEqual(0);
          expect(idx).toBeLessThan(count);
        },
      ),
      { seed: propertySeed(20805), numRuns: PROPERTY_RUNS },
    );
  });

  it("rankMentionCandidates is deterministic and never increases list length", () => {
    const candidateArb = fc.record({
      id: printableUnicodeText(1, 12),
      name: unicodeText(0, 24),
      actor: fc.constantFrom(...ALL_ACTORS),
      disabled: fc.boolean(),
    });
    fc.assert(
      fc.property(
        fc.array(candidateArb, { maxLength: 16 }),
        unicodeText(0, 16),
        fc.boolean(),
        (items, query, excludeDisabled) => {
          const r1 = rankMentionCandidates(items, query, undefined, { excludeDisabled });
          const r2 = rankMentionCandidates(items, query, undefined, { excludeDisabled });
          expect(r1).toEqual(r2);
          expect(r1.length).toBeLessThanOrEqual(items.length);
          if (excludeDisabled) expect(r1.every((i) => !i.disabled)).toBe(true);
        },
      ),
      { seed: propertySeed(20806), numRuns: PROPERTY_RUNS },
    );
  });

  it("rankSlashCommands never increases list length and is deterministic", () => {
    const commandArb = fc.record({
      id: printableUnicodeText(1, 12),
      label: printableUnicodeText(1, 20),
      hint: printableUnicodeText(0, 30),
      keywords: fc.array(printableUnicodeText(1, 10), { maxLength: 4 }),
    });
    fc.assert(
      fc.property(fc.array(commandArb, { maxLength: 12 }), unicodeText(0, 16), (commands, query) => {
        const r1 = rankSlashCommands(commands, query);
        const r2 = rankSlashCommands(commands, query);
        expect(r1).toEqual(r2);
        expect(r1.length).toBeLessThanOrEqual(commands.length);
      }),
      { seed: propertySeed(20807), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeRoomLockPlainly never leaks engineering jargon for any combination of states", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.oneof(fc.integer({ min: -10, max: 500 }), fc.constant(Number.NaN)),
        (ready, connecting, hasNewUnverifiedMember, offline, memberCount) => {
          const summary = describeRoomLockPlainly({ ready, connecting, hasNewUnverifiedMember, offline, memberCount });
          expect(hasEngineeringJargon(summary.badgeLabel)).toBe(false);
          expect(hasEngineeringJargon(summary.shortLabel)).toBe(false);
          expect(hasEngineeringJargon(summary.detailLine)).toBe(false);
          expect(hasEngineeringJargon(summary.ariaLabel)).toBe(false);
          expect(safeMemberCount(memberCount)).toBeGreaterThanOrEqual(0);
        },
      ),
      { seed: propertySeed(20808), numRuns: PROPERTY_RUNS },
    );
  });

  it("sliceSearchHighlight reconstructs text exactly when untruncated", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 0, maxLength: 80 }),
        fc.string({ minLength: 0, maxLength: 12 }),
        (text, query) => {
          const res = sliceSearchHighlight(text, query, { maxSegments: 200 });
          expect(res.matchCount).toBeGreaterThanOrEqual(0);
          if (!res.truncated) {
            expect(res.segments.map((s) => s.text).join("")).toBe(text);
          }
          for (const seg of res.segments) {
            if (seg.match) {
              expect(seg.text.toLocaleLowerCase()).toBe(query.trim().toLocaleLowerCase());
            }
          }
        },
      ),
      { seed: propertySeed(20809), numRuns: PROPERTY_RUNS },
    );
  });

  it("stepSearchMatchIndex cycles bijectively across valid totals", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 50 }),
        fc.integer({ min: 0, max: 49 }),
        fc.constantFrom(-1 as const, 1 as const),
        (total, rawStart, delta) => {
          const start = rawStart % total;
          const next = stepSearchMatchIndex(start, total, delta);
          const back = stepSearchMatchIndex(next, total, (delta * -1) as -1 | 1);
          expect(next).toBeGreaterThanOrEqual(0);
          expect(next).toBeLessThan(total);
          expect(back).toBe(start);
        },
      ),
      { seed: propertySeed(20810), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatSearchPositionLabel always avoids engineering jargon", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -5, max: 50 }),
        fc.integer({ min: -5, max: 50 }),
        fc.integer({ min: -5, max: 50 }),
        (active, total, displayed) => {
          const label = formatSearchPositionLabel(active, total, displayed);
          expect(label.length).toBeGreaterThan(0);
          expect(hasEngineeringJargon(label)).toBe(false);
        },
      ),
      { seed: propertySeed(20811), numRuns: PROPERTY_RUNS },
    );
  });

  it("clampDurationMs and reducedMotion degradation always enforce zero-motion safety", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -1000, max: 5000, noNaN: false }),
        fc.boolean(),
        fc.constantFrom(true as const, false as const, "position" as const, "size" as const, "preserve-aspect" as const),
        (ms, reduced, layout) => {
          const clamped = clampDurationMs(ms);
          expect(clamped).toBeGreaterThanOrEqual(0);
          expect(clamped).toBeLessThanOrEqual(MAX_CALM_DURATION_MS);
          if (reduced) {
            expect(resolveTransitionForMotion(DAMPED_SPRING_GENTLE, true)).toEqual({ duration: 0 });
            expect(resolveLayoutMode(layout, true)).toBe(false);
          } else {
            expect(resolveTransitionForMotion(DAMPED_SPRING_GENTLE, false)).toBe(DAMPED_SPRING_GENTLE);
            expect(resolveLayoutMode(layout, false)).toBe(layout);
          }
        },
      ),
      { seed: propertySeed(20812), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveCubicBezier always yields a valid curve and rejects out-of-range x coords", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -5, max: 5, noNaN: false }),
        fc.double({ min: -5, max: 5, noNaN: false }),
        fc.double({ min: -5, max: 5, noNaN: false }),
        fc.double({ min: -5, max: 5, noNaN: false }),
        (x1, y1, x2, y2) => {
          const resolved = resolveCubicBezier([x1, y1, x2, y2]);
          expect(isValidCubicBezier(resolved)).toBe(true);
          if (!isValidCubicBezier([x1, y1, x2, y2])) {
            expect(resolved).toEqual(CALM_STANDARD_BEZIER);
          }
        },
      ),
      { seed: propertySeed(20813), numRuns: PROPERTY_RUNS },
    );
  });

  it("critically damped springs generated from mass/stiffness stay within restrained bounds", () => {
    fc.assert(
      fc.property(
        fc.double({ min: 50, max: 600, noNaN: true }),
        fc.double({ min: 0.4, max: 2.0, noNaN: true }),
        fc.double({ min: 0.85, max: 1.25, noNaN: true }),
        (stiffness, mass, zeta) => {
          const damping = zeta * 2 * Math.sqrt(stiffness * mass);
          expect(isRestrainedSpring({ stiffness, damping, mass })).toBe(true);
        },
      ),
      { seed: propertySeed(20814), numRuns: PROPERTY_RUNS },
    );
  });
});
