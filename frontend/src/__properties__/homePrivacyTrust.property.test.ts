import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  assessUnlockPassphraseStrength,
  classifySharedPreviewMessage,
  evaluateUnlockTrustSteps,
  hasEngineeringJargon,
  HOME_TRIAGE_LANE_ORDER,
  mapUnlockErrorToPlainCopy,
  MAX_SHARED_TOKEN_CHARS,
  MIN_SHARED_TOKEN_CHARS,
  MIN_UNLOCK_PASSPHRASE_CHARS,
  sanitizePlainTrustCopy,
  sortHomeTriageRooms,
  summarizeHomeTriageCounts,
  summarizeRoomCardTrust,
  triageHelperConnectionState,
  triagePriorityRank,
  validateSharedReadOnlyBoundary,
  type HomeTriageRoomCandidate,
  type HomeTriageStatus,
  type UnlockProgressStage,
} from "../lib/domain/homePrivacyTrust";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

const statusArb: fc.Arbitrary<HomeTriageStatus> = fc.constantFrom(...HOME_TRIAGE_LANE_ORDER);

const roomCandidateArb: fc.Arbitrary<HomeTriageRoomCandidate> = fc.record({
  id: fc.string({ minLength: 1, maxLength: 16 }),
  name: unicodeText(0, 24),
  status: statusArb,
  updatedAtMs: fc.oneof(
    fc.integer({ min: -1_000, max: 2_000_000_000_000 }),
    fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY),
  ),
  pendingCount: fc.oneof(fc.integer({ min: -5, max: 20 }), fc.constant(Number.NaN)),
  activeSeatCount: fc.oneof(fc.integer({ min: -2, max: 12 }), fc.constant(Number.NaN)),
  isEncrypted: fc.boolean(),
  isGroupReady: fc.boolean(),
  archived: fc.boolean(),
});

describe("Wave 200C home, privacy unlock, share & helper properties", () => {
  it("sortHomeTriageRooms is a permutation preserving element count", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 25 }), (rooms) => {
        const sorted = sortHomeTriageRooms(rooms);
        expect(sorted).toHaveLength(rooms.length);
        const origIds = rooms.map((r) => r.id).sort();
        const sortedIds = sorted.map((r) => r.id).sort();
        expect(sortedIds).toEqual(origIds);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20001) },
    );
  });

  it("sortHomeTriageRooms is strictly monotone by priority rank", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 30 }), (rooms) => {
        const sorted = sortHomeTriageRooms(rooms);
        for (let i = 1; i < sorted.length; i += 1) {
          expect(triagePriorityRank(sorted[i].status)).toBeGreaterThanOrEqual(
            triagePriorityRank(sorted[i - 1].status),
          );
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20002) },
    );
  });

  it("sortHomeTriageRooms is idempotent", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 25 }), (rooms) => {
        const once = sortHomeTriageRooms(rooms);
        const twice = sortHomeTriageRooms(once);
        expect(twice).toEqual(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20003) },
    );
  });

  it("sortHomeTriageRooms orders equal-priority rooms by non-increasing finite timestamp", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 25 }), (rooms) => {
        const sorted = sortHomeTriageRooms(rooms);
        const safeTs = (n: number) => (Number.isFinite(n) && n > 0 ? n : 0);
        for (let i = 1; i < sorted.length; i += 1) {
          if (sorted[i].status === sorted[i - 1].status) {
            expect(safeTs(sorted[i - 1].updatedAtMs)).toBeGreaterThanOrEqual(
              safeTs(sorted[i].updatedAtMs),
            );
          }
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20004) },
    );
  });

  it("sortHomeTriageRooms is invariant to reversing input when ids are unique", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(roomCandidateArb, { selector: (r) => r.id, maxLength: 20 }),
        (rooms) => {
          const forward = sortHomeTriageRooms(rooms).map((r) => r.id);
          const reversed = sortHomeTriageRooms([...rooms].reverse()).map((r) => r.id);
          expect(reversed).toEqual(forward);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20005) },
    );
  });

  it("summarizeHomeTriageCounts partitions rooms into active and archived with jargon-free headline", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 30 }), (rooms) => {
        const summary = summarizeHomeTriageCounts(rooms);
        expect(summary.totalActive + summary.archived).toBe(rooms.length);
        expect(summary.decide + summary.working + summary.review + summary.idle).toBe(summary.totalActive);
        expect(summary.totalPendingApprovals).toBeGreaterThanOrEqual(0);
        expect(summary.headline.length).toBeGreaterThan(0);
        expect(hasEngineeringJargon(summary.headline)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20006) },
    );
  });

  it("summarizeHomeTriageCounts ignores pending approvals from archived rooms", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 20 }), (rooms) => {
        const allArchived = rooms.map((r) => ({ ...r, archived: true }));
        const summary = summarizeHomeTriageCounts(allArchived);
        expect(summary.totalActive).toBe(0);
        expect(summary.decide).toBe(0);
        expect(summary.totalPendingApprovals).toBe(0);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20007) },
    );
  });

  it("summarizeRoomCardTrust never leaks engineering jargon in labels or aria summary", () => {
    fc.assert(
      fc.property(
        fc.record({
          name: fc.oneof(
            unicodeText(0, 32),
            fc.constantFrom("XMTP hub", "MCP webhook", "vault scope 0xdeadbeef"),
          ),
          status: statusArb,
          pendingCount: fc.integer({ min: -3, max: 15 }),
          activeSeatCount: fc.integer({ min: -2, max: 10 }),
          isEncrypted: fc.boolean(),
          isGroupReady: fc.boolean(),
        }),
        (input) => {
          const view = summarizeRoomCardTrust(input);
          expect(hasEngineeringJargon(view.badgeText)).toBe(false);
          expect(hasEngineeringJargon(view.encryptionLabel)).toBe(false);
          expect(hasEngineeringJargon(view.ariaSummary)).toBe(false);
          expect(view.encryptionLabel.length).toBeGreaterThan(0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20008) },
    );
  });

  it("summarizeRoomCardTrust enforces semantic tone isolation", () => {
    fc.assert(
      fc.property(roomCandidateArb, (room) => {
        const view = summarizeRoomCardTrust(room);
        if (room.status === "decide") expect(view.tone).toBe("attn");
        else if (room.status === "working" || room.status === "review") expect(view.tone).toBe("jade");
        else expect(view.tone).toBe("neutral");
        if (!room.isEncrypted) expect(view.encryptionState).toBe("plain");
        else if (room.isGroupReady) expect(view.encryptionState).toBe("encrypted");
        else expect(view.encryptionState).toBe("pending");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20009) },
    );
  });

  it("sanitizePlainTrustCopy is idempotent and never emits jargon", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          unicodeText(0, 60),
          fc.constantFrom("XMTP error", "webhook failed", "scope missing", "vault locked", "0xabcdef12"),
        ),
        (raw) => {
          const first = sanitizePlainTrustCopy(raw, "默认文案");
          const second = sanitizePlainTrustCopy(first, "默认文案");
          expect(second).toBe(first);
          expect(first.length).toBeGreaterThan(0);
          expect(hasEngineeringJargon(first)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20010) },
    );
  });

  it("assessUnlockPassphraseStrength score is bounded [0,4] and meetsMinimum matches length >= 10", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 48 }), (value) => {
        const res = assessUnlockPassphraseStrength(value);
        expect(res.score).toBeGreaterThanOrEqual(0);
        expect(res.score).toBeLessThanOrEqual(4);
        expect(res.meetsMinimum).toBe(value.length >= MIN_UNLOCK_PASSPHRASE_CHARS);
        expect(res.score === 0).toBe(value.length === 0);
        expect(hasEngineeringJargon(`${res.label} ${res.hint} ${res.recommendedNextAction}`)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20011) },
    );
  });

  it("assessUnlockPassphraseStrength is monotone non-decreasing under string append", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 24 }), fc.string({ maxLength: 20 }), (base, extra) => {
        expect(assessUnlockPassphraseStrength(base + extra).score).toBeGreaterThanOrEqual(
          assessUnlockPassphraseStrength(base).score,
        );
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20012) },
    );
  });

  it("mapUnlockErrorToPlainCopy always preserves local data and emits zero jargon", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          unicodeText(0, 64),
          fc.constantFrom(
            "incorrect-password",
            "password-too-short",
            "password-mismatch",
            "invalid-legacy-identity",
            "legacy-migration-interrupted",
            "identity-save-failed",
            "opening-timeout",
            "connecting-failure",
            "connecting-timeout",
            "syncing-failure",
            "syncing-timeout",
            "cancelled",
            "XMTP_VAULT_FAIL",
          ),
        ),
        (rawCode) => {
          const copy = mapUnlockErrorToPlainCopy(rawCode);
          expect(copy.preservesLocalData).toBe(true);
          expect(hasEngineeringJargon(copy.message)).toBe(false);
          if (copy.retryLabel !== null) expect(hasEngineeringJargon(copy.retryLabel)).toBe(false);
          expect(["password", "confirm", "general"]).toContain(copy.field);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20013) },
    );
  });

  it("evaluateUnlockTrustSteps has exactly four ordered steps and at most one current step", () => {
    const stageArb: fc.Arbitrary<UnlockProgressStage | null> = fc.constantFrom(
      null,
      "opening",
      "connecting",
      "syncing",
      "ready",
    );
    fc.assert(
      fc.property(stageArb, (stage) => {
        const steps = evaluateUnlockTrustSteps(stage);
        expect(steps).toHaveLength(4);
        expect(steps.map((s) => s.index)).toEqual([1, 2, 3, 4]);
        const currentCount = steps.filter((s) => s.status === "current").length;
        expect(currentCount).toBe(stage === null ? 0 : 1);
        for (const step of steps) {
          expect(hasEngineeringJargon(step.label)).toBe(false);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20014) },
    );
  });

  it("validateSharedReadOnlyBoundary enforces read-only invariant for every possible input", () => {
    fc.assert(
      fc.property(
        fc.oneof(unicodeText(0, 300), fc.constantFrom(null, undefined, 123, {})),
        (raw) => {
          const res = validateSharedReadOnlyBoundary(raw);
          expect(res.isReadOnly).toBe(true);
          expect(res.canPost).toBe(false);
          expect(res.canEdit).toBe(false);
          expect(res.canDelete).toBe(false);
          expect(res.canInvite).toBe(false);
          if (res.kind === "valid") {
            expect(res.token.length).toBeGreaterThanOrEqual(MIN_SHARED_TOKEN_CHARS);
            expect(res.token.length).toBeLessThanOrEqual(MAX_SHARED_TOKEN_CHARS);
            expect(/^[A-Za-z0-9._~-]+$/.test(res.token)).toBe(true);
          } else {
            expect(res.retryable).toBe(false);
            expect(hasEngineeringJargon(res.message)).toBe(false);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20015) },
    );
  });

  it("validateSharedReadOnlyBoundary accepts every URL-safe token within length bounds", () => {
    const safeChar = fc.constantFrom(
      ..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~-".split(""),
    );
    fc.assert(
      fc.property(
        fc.string({ unit: safeChar, minLength: MIN_SHARED_TOKEN_CHARS, maxLength: 64 }),
        (token) => {
          const res = validateSharedReadOnlyBoundary(token);
          expect(res.kind).toBe("valid");
          if (res.kind === "valid") expect(res.token).toBe(token);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20016) },
    );
  });

  it("classifySharedPreviewMessage always emits non-empty senderLabel and strips control chars", () => {
    fc.assert(
      fc.property(
        fc.record({
          id: fc.string({ minLength: 1, maxLength: 12 }),
          senderName: fc.option(unicodeText(0, 24), { nil: null }),
          senderId: fc.option(unicodeText(0, 24), { nil: null }),
          senderType: fc.constantFrom("human" as const, "agent" as const),
          content: unicodeText(0, 80),
        }),
        (msg) => {
          const view = classifySharedPreviewMessage(msg);
          expect(view.senderLabel.length).toBeGreaterThan(0);
          expect(view.senderInitial.length).toBeGreaterThan(0);
          expect(hasEngineeringJargon(view.senderLabel)).toBe(false);
          expect(view.content).not.toMatch(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/);
          expect(view.isEmptyContent).toBe(view.content.length === 0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20017) },
    );
  });

  it("triageHelperConnectionState never enters connected unless desktop and running and paired", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (mobile, running, paired) => {
        const state = triageHelperConnectionState({ mobile, running, paired });
        expect(state.phase === "connected").toBe(!mobile && running && paired);
        expect(state.canDownloadHere).toBe(!mobile && !running);
        expect([1, 2, 3]).toContain(state.stepIndex);
        expect(hasEngineeringJargon(`${state.statusBadge} ${state.headline} ${state.nextStep} ${state.ctaLabel}`)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20018) },
    );
  });

  it("triageHelperConnectionState routes mobile users strictly to /helper handoff", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), (running, paired) => {
        const state = triageHelperConnectionState({ mobile: true, running, paired });
        expect(state.phase).toBe("mobile-handoff");
        expect(state.ctaPath).toBe("/helper");
        expect(state.canDownloadHere).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20019) },
    );
  });

  it("assessUnlockPassphraseStrength treats invalid minLength identically to default 10", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 30 }),
        fc.constantFrom(0, -1, Number.NaN, Number.NEGATIVE_INFINITY),
        (value, badMin) => {
          expect(assessUnlockPassphraseStrength(value, badMin)).toEqual(
            assessUnlockPassphraseStrength(value, MIN_UNLOCK_PASSPHRASE_CHARS),
          );
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20020) },
    );
  });

  it("triagePriorityRank always maps valid lane order to contiguous indices 0..3", () => {
    fc.assert(
      fc.property(statusArb, (status) => {
        expect(HOME_TRIAGE_LANE_ORDER[triagePriorityRank(status)]).toBe(status);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20021) },
    );
  });

  it("sortHomeTriageRooms is invariant to adding archived flags", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 20 }), (rooms) => {
        const a = sortHomeTriageRooms(rooms).map((r) => r.id);
        const b = sortHomeTriageRooms(rooms.map((r) => ({ ...r, archived: !r.archived }))).map((r) => r.id);
        expect(b).toEqual(a);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20022) },
    );
  });

  it("summarizeHomeTriageCounts is invariant to input permutation", () => {
    fc.assert(
      fc.property(fc.array(roomCandidateArb, { maxLength: 20 }), (rooms) => {
        expect(summarizeHomeTriageCounts([...rooms].reverse())).toEqual(
          summarizeHomeTriageCounts(rooms),
        );
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20023) },
    );
  });

  it("summarizeRoomCardTrust never exposes an empty encryption label or negative counts", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -50, max: 50 }),
        fc.integer({ min: -50, max: 50 }),
        fc.boolean(),
        fc.boolean(),
        (pendingCount, activeSeatCount, isEncrypted, isGroupReady) => {
          const view = summarizeRoomCardTrust({
            name: "测试房间",
            status: "decide",
            pendingCount,
            activeSeatCount,
            isEncrypted,
            isGroupReady,
          });
          expect(view.encryptionLabel.length).toBeGreaterThan(0);
          expect(view.badgeText).not.toMatch(/-\d/);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20024) },
    );
  });

  it("validateSharedReadOnlyBoundary rejects every whitespace-only string", () => {
    fc.assert(
      fc.property(fc.string({ unit: fc.constantFrom(" ", "\t", "\n", "\r"), maxLength: 20 }), (ws) => {
        const res = validateSharedReadOnlyBoundary(ws);
        expect(res.kind).toBe("invalid");
        if (res.kind === "invalid") expect(res.reason).toBe("empty");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20025) },
    );
  });

  it("validateSharedReadOnlyBoundary trims whitespace cleanly around valid tokens", () => {
    const safeChar = fc.constantFrom(
      ..."abcdefghijklmnopqrstuvwxyz0123456789-_".split(""),
    );
    fc.assert(
      fc.property(
        fc.string({ unit: fc.constantFrom(" ", "\t"), maxLength: 4 }),
        fc.string({ unit: safeChar, minLength: MIN_SHARED_TOKEN_CHARS, maxLength: 24 }),
        fc.string({ unit: fc.constantFrom(" ", "\t"), maxLength: 4 }),
        (pre, token, post) => {
          const res = validateSharedReadOnlyBoundary(`${pre}${token}${post}`);
          expect(res.kind).toBe("valid");
          if (res.kind === "valid") expect(res.token).toBe(token);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20026) },
    );
  });

  it("evaluateUnlockTrustSteps marks strictly all earlier indices done", () => {
    const stageArb: fc.Arbitrary<UnlockProgressStage> = fc.constantFrom("opening", "connecting", "syncing", "ready");
    fc.assert(
      fc.property(stageArb, (stage) => {
        const steps = evaluateUnlockTrustSteps(stage);
        const currentIdx = steps.findIndex((s) => s.status === "current");
        expect(currentIdx).toBeGreaterThanOrEqual(0);
        steps.forEach((step, idx) => {
          if (idx < currentIdx) expect(step.status).toBe("done");
          else if (idx > currentIdx) expect(step.status).toBe("pending");
        });
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20027) },
    );
  });

  it("classifySharedPreviewMessage always maps senderType deterministically to roleLabel", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("human" as const, "agent" as const),
        unicodeText(0, 40),
        (senderType, content) => {
          const msg = classifySharedPreviewMessage({ id: "x", senderType, content });
          expect(msg.isAgent).toBe(senderType === "agent");
          expect(msg.roleLabel).toBe(senderType === "agent" ? "助手" : "成员");
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20028) },
    );
  });

  it("triageHelperConnectionState sets jade tone strictly for connected desktop helper", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (mobile, running, paired) => {
        const state = triageHelperConnectionState({ mobile, running, paired });
        expect(state.tone === "jade").toBe(!mobile && running && paired);
        expect(state.tone === "attn").toBe(!mobile && running && !paired);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20029) },
    );
  });

  it("hasEngineeringJargon detects any injected forbidden protocol token", () => {
    const jargonToken = fc.constantFrom("XMTP", "MCP", "Webhook", "Hub API", "vault", "scope", "0xdeadbeef");
    fc.assert(
      fc.property(
        fc.string({ unit: fc.constantFrom(" ", "中", "文"), maxLength: 10 }),
        jargonToken,
        fc.string({ unit: fc.constantFrom(" ", "房", "间"), maxLength: 10 }),
        (prefix, token, suffix) => {
          expect(hasEngineeringJargon(`${prefix} ${token} ${suffix}`)).toBe(true);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20030) },
    );
  });
});
