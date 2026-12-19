import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  OTP_SLOT_COUNT,
  advanceStreamSlice,
  classifySharedRoomState,
  computeOnboardingPercent,
  containsBannedJargon,
  countCompletedSteps,
  countFilledOtpSlots,
  deriveOnboardingSteps,
  derivePracticeStage,
  formatOtpProgressHint,
  formatSharedSenderInitial,
  friendlySharedError,
  isOtpComplete,
  normalizeInviteRoomPath,
  resolveNextOnboardingAction,
  resolvePracticeReply,
} from "../lib/domain/onboardingFlow";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

describe("onboardingFlow properties (fixed seed)", () => {
  it("step count is always 3 and indices stay strictly [1, 2, 3]", () => {
    fc.assert(
      fc.property(fc.integer({ min: -5, max: 20 }), fc.boolean(), fc.boolean(), (roomCount, hasAgentSeat, hasInvitedMember) => {
        const steps = deriveOnboardingSteps({ roomCount, hasAgentSeat, hasInvitedMember });
        expect(steps).toHaveLength(3);
        expect(steps.map((s) => s.index)).toEqual([1, 2, 3]);
        expect(countCompletedSteps(steps)).toBeGreaterThanOrEqual(0);
        expect(countCompletedSteps(steps)).toBeLessThanOrEqual(3);
        const pct = computeOnboardingPercent(steps);
        expect(pct).toBeGreaterThanOrEqual(0);
        expect(pct).toBeLessThanOrEqual(100);
        expect(Number.isInteger(pct)).toBe(true);
      }),
      { seed: propertySeed(1901), numRuns: PROPERTY_RUNS },
    );
  });

  it("completion percentage is monotone with respect to completed flags", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (r, a, i) => {
        const base = computeOnboardingPercent(deriveOnboardingSteps({ roomCount: r ? 1 : 0, hasAgentSeat: a, hasInvitedMember: i }));
        const withRoom = computeOnboardingPercent(deriveOnboardingSteps({ roomCount: 1, hasAgentSeat: a, hasInvitedMember: i }));
        const withAgent = computeOnboardingPercent(deriveOnboardingSteps({ roomCount: r ? 1 : 0, hasAgentSeat: true, hasInvitedMember: i }));
        const withInvite = computeOnboardingPercent(deriveOnboardingSteps({ roomCount: r ? 1 : 0, hasAgentSeat: a, hasInvitedMember: true }));
        expect(withRoom).toBeGreaterThanOrEqual(base);
        expect(withAgent).toBeGreaterThanOrEqual(base);
        expect(withInvite).toBeGreaterThanOrEqual(base);
      }),
      { seed: propertySeed(1902), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveNextOnboardingAction always returns a safe local path without jargon", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -2, max: 10 }),
        fc.boolean(),
        fc.boolean(),
        fc.option(unicodeText(1, 32), { nil: null }),
        (roomCount, hasAgentSeat, hasInvitedMember, firstRoomId) => {
          const action = resolveNextOnboardingAction({ roomCount, hasAgentSeat, hasInvitedMember, firstRoomId });
          expect(action.href.startsWith("/")).toBe(true);
          expect(action.href.startsWith("//")).toBe(false);
          expect(action.label.length).toBeGreaterThan(0);
          expect(containsBannedJargon(action.label)).toBe(false);
        },
      ),
      { seed: propertySeed(1903), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeInviteRoomPath only accepts safe /rooms/:id paths and never emits dot traversal or schemes", () => {
    fc.assert(
      fc.property(unicodeText(0, 140), (raw) => {
        const result = normalizeInviteRoomPath(raw);
        if (result === null) return;
        expect(result.startsWith("/rooms/")).toBe(true);
        expect(result.startsWith("//")).toBe(false);
        expect(result).not.toMatch(/^\/rooms\/(?:\.|\.\.)(?:[/?#]|$)/u);
        expect(result).not.toMatch(/[\u0000-\u0020]/u);
      }),
      { seed: propertySeed(1904), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeInviteRoomPath is idempotent on valid normalized room paths", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-zA-Z0-9_-]{1,24}$/),
        fc.option(fc.stringMatching(/^[a-zA-Z0-9_-]{1,24}$/), { nil: null }),
        (roomId, token) => {
          const input = token ? `https://app.example/rooms/${roomId}?invite=${token}` : `/rooms/${roomId}`;
          const once = normalizeInviteRoomPath(input);
          expect(once).not.toBeNull();
          expect(normalizeInviteRoomPath(once ?? "")).toBe(once);
        },
      ),
      { seed: propertySeed(1905), numRuns: PROPERTY_RUNS },
    );
  });

  it("advanceStreamSlice always makes progress or finishes with exact prefix", () => {
    fc.assert(
      fc.property(
        unicodeText(0, 120),
        fc.integer({ min: 0, max: 140 }),
        fc.integer({ min: 1, max: 12 }),
        (reply, idx, step) => {
          const res = advanceStreamSlice(reply, idx, step);
          expect(reply.startsWith(res.text)).toBe(true);
          expect(res.nextIndex).toBe(res.text.length);
          expect(res.finished).toBe(res.nextIndex >= reply.length);
          if (idx < reply.length) {
            expect(res.nextIndex).toBeGreaterThan(idx);
          }
        },
      ),
      { seed: propertySeed(1906), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolvePracticeReply never emits banned jargon when given clean prompts", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[\u4e00-\u9fff0-9 ，。？！]{0,40}$/), (prompt) => {
        const reply = resolvePracticeReply(prompt);
        expect(reply.length).toBeGreaterThan(0);
        expect(containsBannedJargon(reply)).toBe(false);
      }),
      { seed: propertySeed(1907), numRuns: PROPERTY_RUNS },
    );
  });

  it("derivePracticeStage always returns one of the four closed states with done absorbing", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (done, isStreaming, hasQuestion) => {
        const stage = derivePracticeStage({ done, isStreaming, hasQuestion });
        expect(["pick", "replying", "confirm", "done"]).toContain(stage);
        if (done) expect(stage).toBe("done");
      }),
      { seed: propertySeed(1908), numRuns: PROPERTY_RUNS },
    );
  });

  it("OTP completion agrees with filled slot count for 6-slot arrays", () => {
    const slotArb = fc.oneof(fc.constant(""), fc.stringMatching(/^\d$/), fc.constant("a"), fc.constant("12"));
    fc.assert(
      fc.property(fc.array(slotArb, { minLength: OTP_SLOT_COUNT, maxLength: OTP_SLOT_COUNT }), (slots) => {
        const filled = countFilledOtpSlots(slots);
        expect(filled).toBeGreaterThanOrEqual(0);
        expect(filled).toBeLessThanOrEqual(OTP_SLOT_COUNT);
        expect(isOtpComplete(slots)).toBe(filled === OTP_SLOT_COUNT);
        expect(formatOtpProgressHint(slots).length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(1909), numRuns: PROPERTY_RUNS },
    );
  });

  it("friendlySharedError never leaks banned jargon or stacktrace words", () => {
    const noiseArb = fc.oneof(
      unicodeText(0, 80),
      fc.constantFrom(
        "XMTP handshake failed",
        "MCP server error",
        "Webhook timeout",
        "traceback: line 42",
        "Exception in vault",
        "expired",
        "revoked",
        "404",
      ),
    );
    fc.assert(
      fc.property(noiseArb, (raw) => {
        const msg = friendlySharedError(raw);
        expect(msg.length).toBeGreaterThan(0);
        expect(containsBannedJargon(msg)).toBe(false);
        expect(msg.toLowerCase()).not.toContain("traceback");
        expect(msg.toLowerCase()).not.toContain("exception");
      }),
      { seed: propertySeed(1910), numRuns: PROPERTY_RUNS },
    );
  });

  it("classifySharedRoomState produces non-empty room names and non-negative counts", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        unicodeText(0, 40),
        unicodeText(0, 40),
        fc.integer({ min: -10, max: 500 }),
        (loading, error, roomName, messageCount) => {
          const state = classifySharedRoomState({ loading, error, roomName, messageCount });
          if (loading) {
            expect(state.kind).toBe("loading");
            return;
          }
          if (error.trim()) {
            expect(state.kind).toBe("error");
            return;
          }
          if (state.kind === "empty") {
            expect(state.roomName.length).toBeGreaterThan(0);
          } else if (state.kind === "ready") {
            expect(state.roomName.length).toBeGreaterThan(0);
            expect(state.messageCount).toBeGreaterThan(0);
          }
        },
      ),
      { seed: propertySeed(1911), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatSharedSenderInitial always returns a single non-empty character", () => {
    fc.assert(
      fc.property(
        fc.option(unicodeText(0, 30), { nil: null }),
        unicodeText(0, 30),
        (name, id) => {
          const initial = formatSharedSenderInitial(name, id);
          expect(initial.length).toBeGreaterThan(0);
          expect(initial.length).toBeLessThanOrEqual(2);
        },
      ),
      { seed: propertySeed(1912), numRuns: PROPERTY_RUNS },
    );
  });
});
