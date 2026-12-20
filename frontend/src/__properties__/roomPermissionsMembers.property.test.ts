import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  compareRoomMembers,
  containsEngineerJargon,
  countActiveInvites,
  formatRelativeExpiry,
  isForbiddenRuleScope,
  isValidEncryptionAddress,
  maskInviteToken,
  memberCategoryOf,
  plainRuleHitLabel,
  presentRoomMember,
  safeDisplayText,
  sortRoomMembers,
  summarizeHouseRules,
  summarizeInvite,
  summarizeMemberCounts,
  summarizeOwnerConsents,
  summarizeRoomKnowledge,
  summarizeRoomTasks,
  validateHouseRuleDraft,
} from "../lib/domain/roomPermissionsMembers";
import { ethAddress, isoDate, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const FIXED_NOW = Date.parse("2026-12-20T00:00:00.000Z");

const memberArb = fc.record({
  user_id: fc.string({ minLength: 1, maxLength: 24 }),
  username: fc.option(fc.string({ minLength: 0, maxLength: 45 }), { nil: null }),
  display_name: fc.option(fc.string({ minLength: 0, maxLength: 45 }), { nil: null }),
  role: fc.constantFrom("owner", "member", "viewer", "other"),
  user_type: fc.constantFrom("human", "agent"),
  xmtp_address: fc.option(fc.oneof(ethAddress(), fc.constant("bad-addr")), { nil: null }),
});

const inviteArb = fc.record({
  token: fc.option(fc.string({ minLength: 0, maxLength: 40 }), { nil: undefined }),
  max_uses: fc.option(fc.oneof(fc.integer({ min: -5, max: 50 }), fc.constant(Number.NaN), fc.constant(Number.POSITIVE_INFINITY)), { nil: undefined }),
  use_count: fc.option(fc.oneof(fc.integer({ min: -5, max: 50 }), fc.constant(Number.NaN)), { nil: undefined }),
  expires_at: fc.option(fc.oneof(isoDate(), fc.constant("invalid-date")), { nil: null }),
  is_expired: fc.option(fc.boolean(), { nil: undefined }),
  revoked_at: fc.option(isoDate(), { nil: null }),
  requires_approval: fc.option(fc.boolean(), { nil: undefined }),
  role: fc.option(fc.constantFrom("member", "viewer", "other"), { nil: undefined }),
});

describe("roomPermissionsMembers properties (fixed-seed fast-check)", () => {
  it("safeDisplayText never emits control chars or exceeds maxLen", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 160 }), fc.integer({ min: 1, max: 64 }), (text, maxLen) => {
        const out = safeDisplayText(text, maxLen);
        expect(Array.from(out).length).toBeLessThanOrEqual(maxLen);
        expect(out).not.toMatch(/[\u0000-\u001f\u007f]/u);
      }),
      { seed: propertySeed(19301), numRuns: PROPERTY_RUNS },
    );
  });

  it("maskInviteToken never leaks full tokens of length >= 8", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 8, maxLength: 60 }).filter((s) => !/[\u0000-\u001f\u007f]/u.test(s) && s.trim().length >= 8),
        (token) => {
          const masked = maskInviteToken(token);
          expect(masked).not.toContain(token.trim());
          expect(masked.startsWith("尾号 ")).toBe(true);
        },
      ),
      { seed: propertySeed(19302), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatRelativeExpiry always produces a clean non-empty Chinese string", () => {
    fc.assert(
      fc.property(fc.oneof(isoDate(), fc.string({ maxLength: 30 }), fc.constant(null)), (value) => {
        const label = formatRelativeExpiry(value, FIXED_NOW);
        expect(label.length).toBeGreaterThan(0);
        expect(label).not.toMatch(/NaN|Invalid|undefined/u);
      }),
      { seed: propertySeed(19303), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeInvite always yields finite non-negative remainingUses and coherent canRevoke", () => {
    fc.assert(
      fc.property(inviteArb, (inv) => {
        const s = summarizeInvite(inv, FIXED_NOW);
        expect(Number.isFinite(s.remainingUses)).toBe(true);
        expect(s.remainingUses).toBeGreaterThanOrEqual(0);
        expect(s.canRevoke).toBe(s.kind === "active");
        expect(["active", "exhausted", "expired", "revoked"]).toContain(s.kind);
        expect(s.detailText).not.toMatch(/NaN|Invalid|undefined/u);
      }),
      { seed: propertySeed(19304), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeInvite revocation strictly dominates expired and exhausted", () => {
    fc.assert(
      fc.property(inviteArb, isoDate(), (inv, revokedAt) => {
        const s = summarizeInvite({ ...inv, revoked_at: revokedAt }, FIXED_NOW);
        expect(s.kind).toBe("revoked");
        expect(s.canRevoke).toBe(false);
        expect(s.remainingUses).toBe(0);
      }),
      { seed: propertySeed(19305), numRuns: PROPERTY_RUNS },
    );
  });

  it("countActiveInvites partitions every invite strictly", () => {
    fc.assert(
      fc.property(fc.array(inviteArb, { maxLength: 30 }), (invites) => {
        const c = countActiveInvites(invites, FIXED_NOW);
        expect(c.active + c.exhausted + c.expired + c.revoked).toBe(c.total);
        expect(c.total).toBe(invites.length);
      }),
      { seed: propertySeed(19306), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortRoomMembers is idempotent and preserves member multiset", () => {
    fc.assert(
      fc.property(fc.array(memberArb, { maxLength: 25 }), (members) => {
        const once = sortRoomMembers(members);
        const twice = sortRoomMembers(once);
        expect(once.map((m) => m.user_id)).toEqual(twice.map((m) => m.user_id));
        expect(once).toHaveLength(members.length);
      }),
      { seed: propertySeed(19307), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortRoomMembers orders owners before humans before assistants", () => {
    const rank = { owner: 0, human: 1, assistant: 2 } as const;
    fc.assert(
      fc.property(fc.array(memberArb, { maxLength: 25 }), (members) => {
        const sorted = sortRoomMembers(members);
        for (let i = 1; i < sorted.length; i += 1) {
          expect(rank[memberCategoryOf(sorted[i])]).toBeGreaterThanOrEqual(rank[memberCategoryOf(sorted[i - 1])]);
        }
      }),
      { seed: propertySeed(19308), numRuns: PROPERTY_RUNS },
    );
  });

  it("compareRoomMembers is reflexive", () => {
    fc.assert(
      fc.property(memberArb, (member) => {
        expect(compareRoomMembers(member, member)).toBe(0);
      }),
      { seed: propertySeed(19309), numRuns: PROPERTY_RUNS },
    );
  });

  it("presentRoomMember never leaks a valid 0x address or UUID in displayName or handle", () => {
    fc.assert(
      fc.property(
        ethAddress(),
        fc.uuid(),
        fc.constantFrom("owner", "member", "viewer"),
        fc.constantFrom("human", "agent"),
        fc.boolean(),
        (addr, uuid, role, userType, isEncrypted) => {
          const view = presentRoomMember(
            { user_id: uuid, display_name: addr, username: uuid, role, user_type: userType, xmtp_address: addr },
            isEncrypted,
          );
          expect(isValidEncryptionAddress(view.displayName)).toBe(false);
          expect(view.displayName).not.toBe(uuid);
          expect(view.handle).toBeNull();
        },
      ),
      { seed: propertySeed(19310), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeMemberCounts partitions categories and encryption states strictly", () => {
    fc.assert(
      fc.property(fc.array(memberArb, { maxLength: 30 }), fc.boolean(), (members, isEncrypted) => {
        const c = summarizeMemberCounts(members, isEncrypted);
        expect(c.owners + c.humans + c.assistants).toBe(c.total);
        if (isEncrypted) {
          expect(c.readyEncrypted + c.pendingEncrypted).toBe(c.total);
        } else {
          expect(c.readyEncrypted).toBe(0);
          expect(c.pendingEncrypted).toBe(0);
        }
      }),
      { seed: propertySeed(19311), numRuns: PROPERTY_RUNS },
    );
  });

  it("isForbiddenRuleScope blocks every forbidden prefix regardless of case and whitespace", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("payment.", "banking.", "credentials.", "password.", "card.", "wallet."),
        fc.stringMatching(/^[a-z0-9_]{1,12}$/),
        fc.boolean(),
        (prefix, suffix, upper) => {
          const raw = `  ${upper ? (prefix + suffix).toUpperCase() : prefix + suffix}  `;
          expect(isForbiddenRuleScope(raw)).toBe(true);
        },
      ),
      { seed: propertySeed(19312), numRuns: PROPERTY_RUNS },
    );
  });

  it("validateHouseRuleDraft deduplicates valid scopes and strips forbidden ones", () => {
    const scopeArb = fc.constantFrom(
      "gmail.send",
      "GMAIL.SEND",
      "task.run",
      "calendar.free_busy",
      "payment.charge",
      "wallet.send",
      "data.export_all",
      "invalid scope",
      "",
    );
    fc.assert(
      fc.property(
        fc.array(fc.record({ scope: scopeArb, decision: fc.constantFrom("ask", "cannot") }), { maxLength: 20 }),
        fc.string({ maxLength: 200 }),
        (rows, notes) => {
          const result = validateHouseRuleDraft(rows, notes);
          const keys = result.validRows.map((r) => r.scope);
          expect(new Set(keys).size).toBe(keys.length);
          for (const key of keys) {
            expect(isForbiddenRuleScope(key)).toBe(false);
          }
          expect(result.noteLines.length).toBeLessThanOrEqual(50);
          expect(result.noteLines.every((line) => line.length > 0)).toBe(true);
        },
      ),
      { seed: propertySeed(19313), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeHouseRules never emits NaN or undefined", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ scope: fc.string({ maxLength: 24 }), decision: fc.constantFrom("ask", "cannot") }), { maxLength: 10 }),
        fc.string({ maxLength: 150 }),
        (rows, notes) => {
          const points = summarizeHouseRules(rows, notes);
          for (const point of points) {
            expect(point.length).toBeGreaterThan(0);
            expect(point).not.toMatch(/NaN|undefined/u);
          }
        },
      ),
      { seed: propertySeed(19314), numRuns: PROPERTY_RUNS },
    );
  });

  it("plainRuleHitLabel formats house rules consistently", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("gmail.send", "calendar.free_busy", "email.receipt", "task.run"),
        fc.constantFrom("ask", "cannot"),
        (scope, decision) => {
          const label = plainRuleHitLabel(`house:${scope}=${decision}`);
          expect(label).not.toBeNull();
          expect(label).toContain(decision === "cannot" ? "建议禁止" : "需我确认");
        },
      ),
      { seed: propertySeed(19315), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeOwnerConsents partitions every recognized status strictly", () => {
    const consentArb = fc.record({
      status: fc.constantFrom("pending", "approved", "awaiting_receipt", "uncertain", "expired", "completed", "denied"),
      expires_at: fc.option(isoDate(), { nil: undefined }),
    });
    fc.assert(
      fc.property(fc.array(consentArb, { maxLength: 30 }), (consents) => {
        const c = summarizeOwnerConsents(consents, FIXED_NOW);
        expect(c.pending + c.approved + c.awaitingReceipt + c.uncertain + c.expired + c.completed + c.denied).toBe(c.total);
        expect(c.headline.length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(19316), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeRoomTasks partitions every task strictly", () => {
    const taskArb = fc.record({
      status: fc.constantFrom("input_required", "submitted", "queued", "working", "completed", "failed", "canceled", "unknown"),
    });
    fc.assert(
      fc.property(fc.array(taskArb, { maxLength: 40 }), (tasks) => {
        const c = summarizeRoomTasks(tasks);
        expect(c.awaitingReview + c.inProgress + c.completed).toBe(c.total);
      }),
      { seed: propertySeed(19317), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeRoomKnowledge clamps negative/NaN counts and zeroes encrypted rooms", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.integer({ min: -100, max: 500 }), fc.constant(Number.NaN)),
        fc.boolean(),
        fc.boolean(),
        (count, encrypted, hasMore) => {
          const s = summarizeRoomKnowledge(count, encrypted, hasMore);
          expect(s.count).toBeGreaterThanOrEqual(0);
          expect(Number.isFinite(s.count)).toBe(true);
          if (encrypted) expect(s.count).toBe(0);
        },
      ),
      { seed: propertySeed(19318), numRuns: PROPERTY_RUNS },
    );
  });

  it("containsEngineerJargon flags generated 0x addresses and UUIDs", () => {
    fc.assert(
      fc.property(ethAddress(), fc.uuid(), (addr, uuid) => {
        expect(containsEngineerJargon(`x=${addr}`)).toBe(true);
        expect(containsEngineerJargon(`id=${uuid}`)).toBe(true);
      }),
      { seed: propertySeed(19319), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeInvite remainingUses never exceeds maxUses", () => {
    fc.assert(
      fc.property(inviteArb, (inv) => {
        const s = summarizeInvite(inv, FIXED_NOW);
        expect(s.remainingUses).toBeLessThanOrEqual(s.maxUses);
      }),
      { seed: propertySeed(19320), numRuns: PROPERTY_RUNS },
    );
  });

  it("plainRuleHitLabel returns null for blank input and never throws on arbitrary text", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 64 }), (raw) => {
        const out = plainRuleHitLabel(raw);
        if (!raw.trim()) expect(out).toBeNull();
        else expect(typeof out).toBe("string");
      }),
      { seed: propertySeed(19321), numRuns: PROPERTY_RUNS },
    );
  });

  it("validateHouseRuleDraft never throws on arbitrary non-ASCII scope strings", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ scope: fc.string({ maxLength: 40 }), decision: fc.string({ maxLength: 10 }) }), { maxLength: 12 }),
        fc.string({ maxLength: 120 }),
        (rows, notes) => {
          const out = validateHouseRuleDraft(rows, notes);
          expect(Array.isArray(out.validRows)).toBe(true);
          expect(out.validRows.every((r) => r.decision === "ask" || r.decision === "cannot")).toBe(true);
        },
      ),
      { seed: propertySeed(19322), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortRoomMembers puts encryption-ready members before pending within the same category", () => {
    fc.assert(
      fc.property(fc.array(memberArb, { maxLength: 20 }), (members) => {
        const sorted = sortRoomMembers(members);
        for (let i = 1; i < sorted.length; i += 1) {
          const prev = sorted[i - 1];
          const curr = sorted[i];
          if (memberCategoryOf(prev) === memberCategoryOf(curr)) {
            const prevReady = isValidEncryptionAddress(prev.xmtp_address) ? 0 : 1;
            const currReady = isValidEncryptionAddress(curr.xmtp_address) ? 0 : 1;
            expect(currReady).toBeGreaterThanOrEqual(prevReady);
          }
        }
      }),
      { seed: propertySeed(19323), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeMemberCounts headline is always non-empty Chinese without NaN", () => {
    fc.assert(
      fc.property(fc.array(memberArb, { maxLength: 20 }), fc.boolean(), (members, isEncrypted) => {
        const c = summarizeMemberCounts(members, isEncrypted);
        expect(c.headline.length).toBeGreaterThan(0);
        expect(c.headline).not.toMatch(/NaN|undefined/u);
      }),
      { seed: propertySeed(19324), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatRelativeExpiry agrees that timestamps strictly in the past return 已过期", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 365 * 24 * 60 * 60 * 1000 }), (deltaMs) => {
        const past = new Date(FIXED_NOW - deltaMs).toISOString();
        expect(formatRelativeExpiry(past, FIXED_NOW)).toBe("已过期");
      }),
      { seed: propertySeed(19325), numRuns: PROPERTY_RUNS },
    );
  });
});
