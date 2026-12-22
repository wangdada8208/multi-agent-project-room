import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  COMMAND_GROUP_ORDER,
  acquireSubmitLock,
  auditPermissionPosture,
  buildEmptyStateSuggestions,
  canFirePaletteTriageHotkey,
  clampUnreadCount,
  classifyActionCardRisk,
  classifyInviteHealth,
  computeRemainingInviteUses,
  containsForbiddenJargon,
  createSubmitLockState,
  describeMemberAccessInPlainLanguage,
  describeRailBadgeAria,
  describeRedemptionRequest,
  describeUnlockSecurityState,
  detectHouseRuleConflicts,
  explainRoleCapabilities,
  formatGroupCountLabel,
  formatInviteCountdownPlain,
  formatInviteQuotaPlain,
  formatUnreadBadgeText,
  isRoleEscalation,
  isSubmitLockActive,
  matchPaletteCandidate,
  movePaletteSelection,
  normalizeAccessRole,
  normalizeSearchInput,
  pruneExpiredSubmitLocks,
  rankAndGroupPaletteEntries,
  recommendLeastPrivilegeRole,
  releaseSubmitLock,
  resolveSafeSelection,
  resolveStrictestDecision,
  sanitizePaletteLabel,
  summarizeActionCardProgress,
  summarizeConflictMarkers,
  type AccessRole,
  type CommandGroupId,
  type RankablePaletteCandidate,
  type RuleDecision,
} from "../lib/domain/commandPaletteAndPermissions";
import { PROPERTY_RUNS, ethAddress, isoDate, propertySeed, unicodeText } from "./propertyTestUtils";

const groupIdArb = fc.constantFrom<CommandGroupId>(...COMMAND_GROUP_ORDER);
const roleArb = fc.constantFrom<AccessRole>("owner", "member", "viewer");
const decisionArb = fc.constantFrom<RuleDecision>("ask", "cannot");
const safeScopeArb = fc.constantFrom(
  "gmail.send",
  "calendar.free_busy",
  "email.receipt",
  "task.run",
  "file.share",
  "external.link",
  "auto.continue",
  "data.read_own",
);
const forbiddenScopeArb = fc.constantFrom(
  "payment.charge",
  "banking.transfer",
  "credentials.read",
  "password.reset",
  "card.cvv",
  "wallet.export",
  "data.export_all",
);
const candidateArb = fc.record<RankablePaletteCandidate>({
  key: fc.string({ minLength: 1, maxLength: 18 }),
  label: fc.string({ minLength: 1, maxLength: 24 }),
  hint: fc.option(fc.string({ minLength: 0, maxLength: 20 }), { nil: undefined }),
  group: groupIdArb,
  aliases: fc.array(fc.string({ minLength: 1, maxLength: 12 }), { maxLength: 3 }),
  pinyinInitials: fc.array(fc.string({ minLength: 1, maxLength: 8 }), { maxLength: 3 }),
  priority: fc.integer({ min: 0, max: 20 }),
  recentRank: fc.option(fc.integer({ min: 0, max: 10 }), { nil: undefined }),
});

describe("Wave 207C commandPaletteAndPermissions properties", () => {
  it("normalizeSearchInput is idempotent and whitespace-free", () => {
    fc.assert(
      fc.property(unicodeText(0, 60), (raw) => {
        const once = normalizeSearchInput(raw);
        expect(normalizeSearchInput(once)).toBe(once);
        expect(/\s/u.test(once)).toBe(false);
      }),
      { seed: propertySeed(20701), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizePaletteLabel always respects maxChars and returns non-empty for non-empty fallback", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), fc.integer({ min: 1, max: 40 }), (raw, limit) => {
        const out = sanitizePaletteLabel(raw, "默认", limit);
        expect(Array.from(out).length).toBeLessThanOrEqual(Math.max(limit, 2));
        expect(out.length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(20702), numRuns: PROPERTY_RUNS },
    );
  });

  it("rankAndGroupPaletteEntries is deterministic and never duplicates keys", () => {
    fc.assert(
      fc.property(fc.array(candidateArb, { maxLength: 25 }), fc.string({ maxLength: 10 }), (items, query) => {
        const first = rankAndGroupPaletteEntries(items, query);
        const second = rankAndGroupPaletteEntries(items, query);
        expect(first).toEqual(second);
        const keys = first.flatMap((section) => section.items.map((item) => item.key));
        expect(new Set(keys).size).toBe(keys.length);
      }),
      { seed: propertySeed(20703), numRuns: PROPERTY_RUNS },
    );
  });

  it("rankAndGroupPaletteEntries preserves total count across sections and never mutates input", () => {
    fc.assert(
      fc.property(fc.array(candidateArb, { maxLength: 20 }), (items) => {
        const snapshot = structuredClone(items);
        const sections = rankAndGroupPaletteEntries(items, "");
        expect(items).toEqual(snapshot);
        const uniqueKeys = new Set(items.map((item) => item.key));
        const groupedCount = sections.reduce((sum, s) => sum + s.count, 0);
        expect(groupedCount).toBe(uniqueKeys.size);
        for (const section of sections) {
          expect(section.items).toHaveLength(section.count);
          expect(section.countLabel).toBe(formatGroupCountLabel(section.count));
        }
      }),
      { seed: propertySeed(20704), numRuns: PROPERTY_RUNS },
    );
  });

  it("rankAndGroupPaletteEntries orders empty-query groups canonically", () => {
    fc.assert(
      fc.property(fc.array(candidateArb, { maxLength: 25 }), (items) => {
        const sections = rankAndGroupPaletteEntries(items, "");
        const indices = sections.map((s) => COMMAND_GROUP_ORDER.indexOf(s.id));
        for (let i = 1; i < indices.length; i += 1) {
          expect(indices[i]).toBeGreaterThan(indices[i - 1]);
        }
      }),
      { seed: propertySeed(20705), numRuns: PROPERTY_RUNS },
    );
  });

  it("exact label match scores <= prefix match <= substring match", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-z]{4,12}$/), (word) => {
        const candidate: RankablePaletteCandidate = { key: "k", label: word, group: "actions" };
        const exact = matchPaletteCandidate(candidate, word);
        const prefix = matchPaletteCandidate(candidate, word.slice(0, 2));
        const substr = matchPaletteCandidate(candidate, word.slice(1, 3));
        expect(exact).not.toBeNull();
        expect(prefix).not.toBeNull();
        expect(substr).not.toBeNull();
        expect(exact!.score).toBeLessThanOrEqual(prefix!.score);
        expect(prefix!.score).toBeLessThanOrEqual(substr!.score);
      }),
      { seed: propertySeed(20706), numRuns: PROPERTY_RUNS },
    );
  });

  it("movePaletteSelection always stays inside [0, count-1] when count > 0", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -50, max: 50 }),
        fc.integer({ min: -50, max: 50 }),
        fc.integer({ min: 1, max: 50 }),
        (cur, delta, count) => {
          const next = movePaletteSelection(cur, delta, count);
          expect(next).toBeGreaterThanOrEqual(0);
          expect(next).toBeLessThan(count);
        },
      ),
      { seed: propertySeed(20707), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveSafeSelection always returns -1 for non-positive counts and valid index otherwise", () => {
    fc.assert(
      fc.property(fc.integer({ min: -20, max: 100 }), fc.integer({ min: -10, max: 50 }), (cur, count) => {
        const out = resolveSafeSelection(cur, count);
        if (count <= 0) expect(out).toBe(-1);
        else {
          expect(out).toBeGreaterThanOrEqual(0);
          expect(out).toBeLessThan(count);
        }
      }),
      { seed: propertySeed(20708), numRuns: PROPERTY_RUNS },
    );
  });

  it("buildEmptyStateSuggestions never exceeds requested maxItems", () => {
    fc.assert(
      fc.property(unicodeText(0, 20), fc.integer({ min: 1, max: 10 }), (query, maxItems) => {
        const suggestions = buildEmptyStateSuggestions(query, maxItems);
        expect(suggestions.length).toBeLessThanOrEqual(maxItems);
        for (const s of suggestions) {
          expect(containsForbiddenJargon(s.label)).toBe(false);
        }
      }),
      { seed: propertySeed(20709), numRuns: PROPERTY_RUNS },
    );
  });

  it("canFirePaletteTriageHotkey is false whenever composing or disarmed", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), fc.boolean(), (c, a, h, b) => {
        const result = canFirePaletteTriageHotkey({
          isComposing: c,
          hotkeysArmed: a,
          hasActiveOrSelectedAttention: h,
          allSelectedBusy: b,
        });
        expect(result).toBe(!c && a && h && !b);
      }),
      { seed: propertySeed(20710), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveStrictestDecision is commutative, associative, and idempotent", () => {
    fc.assert(
      fc.property(decisionArb, decisionArb, decisionArb, (a, b, c) => {
        expect(resolveStrictestDecision(a, b)).toBe(resolveStrictestDecision(b, a));
        expect(resolveStrictestDecision(resolveStrictestDecision(a, b), c)).toBe(
          resolveStrictestDecision(a, resolveStrictestDecision(b, c)),
        );
        expect(resolveStrictestDecision(a, a)).toBe(a);
      }),
      { seed: propertySeed(20711), numRuns: PROPERTY_RUNS },
    );
  });

  it("detectHouseRuleConflicts never emits forbidden scopes in effectiveRules", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            scope: fc.oneof(safeScopeArb, forbiddenScopeArb),
            decision: decisionArb,
          }),
          { maxLength: 20 },
        ),
        (rows) => {
          const report = detectHouseRuleConflicts(rows);
          const forbidden = new Set(report.forbiddenScopes);
          for (const rule of report.effectiveRules) {
            expect(forbidden.has(rule.scope)).toBe(false);
          }
          for (const conflict of report.conflicts) {
            expect(conflict.resolvedDecision).toBe("cannot");
            expect(containsForbiddenJargon(conflict.reason)).toBe(false);
          }
        },
      ),
      { seed: propertySeed(20712), numRuns: PROPERTY_RUNS },
    );
  });

  it("detectHouseRuleConflicts is order-independent", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ scope: safeScopeArb, decision: decisionArb }), { maxLength: 15 }),
        (rows) => {
          const forward = detectHouseRuleConflicts(rows);
          const reversed = detectHouseRuleConflicts([...rows].reverse());
          expect(forward.effectiveRules).toEqual(reversed.effectiveRules);
          expect(forward.conflicts.map((c) => c.scope).sort()).toEqual(
            reversed.conflicts.map((c) => c.scope).sort(),
          );
        },
      ),
      { seed: propertySeed(20713), numRuns: PROPERTY_RUNS },
    );
  });

  it("isRoleEscalation forms a strict partial order (irreflexive and asymmetric)", () => {
    fc.assert(
      fc.property(roleArb, roleArb, (a, b) => {
        expect(isRoleEscalation(a, a)).toBe(false);
        if (isRoleEscalation(a, b)) expect(isRoleEscalation(b, a)).toBe(false);
      }),
      { seed: propertySeed(20714), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeAccessRole always returns a valid role and explainRoleCapabilities has no jargon", () => {
    fc.assert(
      fc.property(unicodeText(0, 20), (raw) => {
        const role = normalizeAccessRole(raw);
        expect(["owner", "member", "viewer"]).toContain(role);
        expect(containsForbiddenJargon(explainRoleCapabilities(role))).toBe(false);
      }),
      { seed: propertySeed(20715), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeMemberAccessInPlainLanguage never leaks jargon", () => {
    fc.assert(
      fc.property(roleArb, fc.boolean(), fc.boolean(), fc.boolean(), (role, isAsst, isEnc, hasAddr) => {
        const text = describeMemberAccessInPlainLanguage({
          role,
          isAssistant: isAsst,
          isEncrypted: isEnc,
          hasEncryptionAddress: hasAddr,
        });
        expect(text.length).toBeGreaterThan(0);
        expect(containsForbiddenJargon(text)).toBe(false);
      }),
      { seed: propertySeed(20716), numRuns: PROPERTY_RUNS },
    );
  });

  it("recommendLeastPrivilegeRole never grants owner unless needsAdmin is true", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (chat, asst, admin) => {
        const rec = recommendLeastPrivilegeRole({ needsChat: chat, needsAssistant: asst, needsAdmin: admin });
        if (!admin) expect(rec.role).not.toBe("owner");
        if (!chat && !asst && !admin) expect(rec.role).toBe("viewer");
        expect(containsForbiddenJargon(rec.reason)).toBe(false);
      }),
      { seed: propertySeed(20717), numRuns: PROPERTY_RUNS },
    );
  });

  it("auditPermissionPosture always flags pending redemptions or conflicts as attention", () => {
    fc.assert(
      fc.property(
        fc.nat({ max: 20 }),
        fc.nat({ max: 20 }),
        fc.nat({ max: 10 }),
        fc.nat({ max: 10 }),
        fc.nat({ max: 10 }),
        fc.boolean(),
        (m, o, ai, ui, pr, conflicts) => {
          const out = auditPermissionPosture({
            memberCount: m,
            ownerCount: o,
            activeInviteCount: ai,
            unapprovedInviteCount: ui,
            pendingRedemptionCount: pr,
            hasRuleConflicts: conflicts,
          });
          if (pr > 0 || conflicts) expect(out.level).toBe("attention");
          expect(containsForbiddenJargon(out.advice)).toBe(false);
        },
      ),
      { seed: propertySeed(20718), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeRemainingInviteUses satisfies 0 <= remaining <= max", () => {
    fc.assert(
      fc.property(fc.integer({ min: -50, max: 100 }), fc.integer({ min: -50, max: 150 }), (maxUses, used) => {
        const out = computeRemainingInviteUses(maxUses, used);
        expect(out.max).toBeGreaterThanOrEqual(1);
        expect(out.used).toBeGreaterThanOrEqual(0);
        expect(out.remaining).toBeGreaterThanOrEqual(0);
        expect(out.remaining).toBeLessThanOrEqual(out.max);
      }),
      { seed: propertySeed(20719), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatInviteQuotaPlain never contains engineering jargon", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 64 }), fc.integer({ min: 0, max: 80 }), (maxUses, used) => {
        const text = formatInviteQuotaPlain(maxUses, used);
        expect(containsForbiddenJargon(text)).toBe(false);
      }),
      { seed: propertySeed(20720), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatInviteCountdownPlain transitions cleanly to 已过期 once now >= expiresAt", () => {
    fc.assert(
      fc.property(isoDate(), fc.integer({ min: 0, max: 1_000_000 }), (expiresAt, extraMs) => {
        const ts = Date.parse(expiresAt);
        expect(formatInviteCountdownPlain(expiresAt, ts + extraMs)).toBe("已过期");
      }),
      { seed: propertySeed(20721), numRuns: PROPERTY_RUNS },
    );
  });

  it("classifyInviteHealth never allows revoking revoked, exhausted, or expired invites", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 16 }),
        fc.integer({ min: 0, max: 20 }),
        fc.boolean(),
        fc.option(isoDate(), { nil: null }),
        (maxUses, useCount, isExpired, revokedAt) => {
          const out = classifyInviteHealth({ maxUses, useCount, isExpired, revokedAt });
          if (out.kind === "revoked" || out.kind === "exhausted" || out.kind === "expired") {
            expect(out.canRevoke).toBe(false);
          } else {
            expect(out.canRevoke).toBe(true);
          }
          expect(containsForbiddenJargon(out.detail)).toBe(false);
        },
      ),
      { seed: propertySeed(20722), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeRedemptionRequest never leaks raw ethereum addresses", () => {
    fc.assert(
      fc.property(fc.constantFrom("agent", "human"), unicodeText(0, 24), ethAddress(), (kind, name, addr) => {
        const out = describeRedemptionRequest({ kind, name, username: addr });
        expect(out.plainSummary.includes(addr)).toBe(false);
        expect(containsForbiddenJargon(out.plainSummary)).toBe(false);
      }),
      { seed: propertySeed(20723), numRuns: PROPERTY_RUNS },
    );
  });

  it("classifyActionCardRisk never drops below medium when any step needs attention", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 16 }),
        fc.array(fc.constantFrom<"pending" | "running" | "done" | "attention">("pending", "running", "done", "attention"), { minLength: 1, maxLength: 8 }),
        (title, statuses) => {
          const steps = statuses.map((status, idx) => ({ id: String(idx), label: `步骤${idx}`, status }));
          const risk = classifyActionCardRisk({
            title,
            summary: "",
            status: statuses.includes("attention") ? "attention" : "running",
            steps,
          });
          if (statuses.includes("attention")) {
            expect(["medium", "high"]).toContain(risk.level);
          }
          expect(containsForbiddenJargon(risk.confirmationHint)).toBe(false);
        },
      ),
      { seed: propertySeed(20724), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeActionCardProgress counts always sum to total and percent is in [0, 100]", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            status: fc.constantFrom<"pending" | "running" | "done" | "attention">("pending", "running", "done", "attention"),
          }),
          { maxLength: 20 },
        ),
        (steps) => {
          const p = summarizeActionCardProgress(steps);
          expect(p.done + p.running + p.attention + p.pending).toBe(p.total);
          expect(p.percent).toBeGreaterThanOrEqual(0);
          expect(p.percent).toBeLessThanOrEqual(100);
        },
      ),
      { seed: propertySeed(20725), numRuns: PROPERTY_RUNS },
    );
  });

  it("submit lock guarantees single-flight exclusivity within TTL and releases cleanly", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-z0-9:_-]{1,20}$/),
        fc.integer({ min: 0, max: 1_000_000 }),
        fc.integer({ min: 1, max: 60_000 }),
        (key, nowMs, ttlMs) => {
          const base = createSubmitLockState();
          const first = acquireSubmitLock(base, key, nowMs, ttlMs);
          expect(first.acquired).toBe(true);
          expect(isSubmitLockActive(first.state, key, nowMs)).toBe(true);
          const second = acquireSubmitLock(first.state, key, nowMs + Math.floor(ttlMs / 2), ttlMs);
          expect(second.acquired).toBe(false);
          const expired = pruneExpiredSubmitLocks(first.state, nowMs + ttlMs);
          expect(isSubmitLockActive(expired, key, nowMs + ttlMs)).toBe(false);
          const released = releaseSubmitLock(first.state, key);
          expect(isSubmitLockActive(released, key, nowMs)).toBe(false);
        },
      ),
      { seed: propertySeed(20726), numRuns: PROPERTY_RUNS },
    );
  });

  it("distinct submit lock keys never block each other", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-z]{1,8}$/),
        fc.stringMatching(/^[0-9]{1,8}$/),
        fc.integer({ min: 1000, max: 100_000 }),
        (alphaKey, numKey, nowMs) => {
          const first = acquireSubmitLock(createSubmitLockState(), alphaKey, nowMs, 5000);
          const second = acquireSubmitLock(first.state, numKey, nowMs, 5000);
          expect(first.acquired).toBe(true);
          expect(second.acquired).toBe(true);
        },
      ),
      { seed: propertySeed(20727), numRuns: PROPERTY_RUNS },
    );
  });

  it("unread count clamping and formatting obey bounds for arbitrary numbers", () => {
    fc.assert(
      fc.property(fc.integer({ min: -500, max: 500 }), (count) => {
        const clamped = clampUnreadCount(count);
        expect(clamped).toBeGreaterThanOrEqual(0);
        const text = formatUnreadBadgeText(count);
        if (clamped === 0) expect(text).toBeNull();
        else if (clamped > 99) expect(text).toBe("99+");
        else expect(text).toBe(String(clamped));
      }),
      { seed: propertySeed(20728), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeRailBadgeAria and describeUnlockSecurityState stay jargon-free", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("等你拍板", "已完成", "正在处理", "空闲"),
        fc.boolean(),
        fc.integer({ min: -5, max: 200 }),
        fc.boolean(),
        fc.boolean(),
        (label, pinned, unread, creating, hasDraft) => {
          expect(containsForbiddenJargon(describeRailBadgeAria(label, pinned, unread))).toBe(false);
          expect(containsForbiddenJargon(describeUnlockSecurityState(creating, hasDraft))).toBe(false);
        },
      ),
      { seed: propertySeed(20729), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeConflictMarkers caps reported count at 3 and deduplicates", () => {
    fc.assert(
      fc.property(fc.array(unicodeText(0, 20), { maxLength: 10 }), (markers) => {
        const summary = summarizeConflictMarkers(markers);
        if (summary !== null) {
          expect(summary.startsWith("有 ")).toBe(true);
          expect(summary).toMatch(/有 [123] 处待对齐的分歧/u);
        }
      }),
      { seed: propertySeed(20730), numRuns: PROPERTY_RUNS },
    );
  });

  it("rankAndGroupPaletteEntries with non-empty query sorts groups by bestScore ascending", () => {
    fc.assert(
      fc.property(fc.array(candidateArb, { minLength: 1, maxLength: 20 }), fc.string({ minLength: 1, maxLength: 6 }), (items, q) => {
        const needle = normalizeSearchInput(q);
        if (!needle) return;
        const sections = rankAndGroupPaletteEntries(items, needle);
        for (let i = 1; i < sections.length; i += 1) {
          expect(sections[i].bestScore).toBeGreaterThanOrEqual(sections[i - 1].bestScore);
        }
      }),
      { seed: propertySeed(20731), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeRemainingInviteUses returns 0 remaining whenever used >= max", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 50 }), fc.integer({ min: 0, max: 50 }), (maxUses, extra) => {
        expect(computeRemainingInviteUses(maxUses, maxUses + extra).remaining).toBe(0);
      }),
      { seed: propertySeed(20732), numRuns: PROPERTY_RUNS },
    );
  });

  it("acquireSubmitLock rejects empty/whitespace keys without altering existing locks", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[ \t\n]{0,6}$/), fc.integer({ min: 0, max: 5000 }), (blank, now) => {
        const seeded = acquireSubmitLock(createSubmitLockState(), "valid", now, 10_000).state;
        const attempt = acquireSubmitLock(seeded, blank, now + 10);
        expect(attempt.acquired).toBe(false);
        expect(isSubmitLockActive(attempt.state, "valid", now + 10)).toBe(true);
      }),
      { seed: propertySeed(20733), numRuns: PROPERTY_RUNS },
    );
  });

  it("detectHouseRuleConflicts handles arbitrary invalid/blank rows gracefully", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            scope: fc.oneof(fc.constant(""), fc.constant("   "), fc.constant("INVALID!"), safeScopeArb),
            decision: fc.oneof(decisionArb, fc.constant("allow"), fc.constant(null)),
          }),
          { maxLength: 15 },
        ),
        (rows) => {
          const report = detectHouseRuleConflicts(rows);
          for (const rule of report.effectiveRules) {
            expect(["ask", "cannot"]).toContain(rule.decision);
          }
          expect(report.hasConflicts).toBe(report.conflicts.length > 0);
        },
      ),
      { seed: propertySeed(20734), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatInviteCountdownPlain returns 长期有效 for non-date strings", () => {
    fc.assert(
      fc.property(fc.constantFrom("", "   ", "invalid", "foo-bar", "never"), (val) => {
        expect(formatInviteCountdownPlain(val, 1_700_000_000_000)).toBe("长期有效");
      }),
      { seed: propertySeed(20735), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizePaletteLabel strips ASCII control characters", () => {
    fc.assert(
      fc.property(unicodeText(1, 50), (raw) => {
        const cleaned = sanitizePaletteLabel(raw, "备选", 50);
        expect(/[\u0000-\u001f\u007f]/u.test(cleaned)).toBe(false);
      }),
      { seed: propertySeed(20736), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatGroupCountLabel always ends with 项", () => {
    fc.assert(
      fc.property(fc.integer({ min: -100, max: 1000 }), (count) => {
        expect(formatGroupCountLabel(count).endsWith(" 项")).toBe(true);
      }),
      { seed: propertySeed(20737), numRuns: PROPERTY_RUNS },
    );
  });

  it("movePaletteSelection by +count or -count is a fixed point for valid indices", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 40 }), fc.nat({ max: 39 }), (count, rawIdx) => {
        const idx = rawIdx % count;
        expect(movePaletteSelection(idx, count, count)).toBe(idx);
        expect(movePaletteSelection(idx, -count, count)).toBe(idx);
      }),
      { seed: propertySeed(20738), numRuns: PROPERTY_RUNS },
    );
  });

  it("classifyInviteHealth marks future > 6h and remaining > 1 as active", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 2, max: 20 }),
        fc.integer({ min: 7, max: 200 }),
        (maxUses, hoursAhead) => {
          const now = Date.parse("2026-12-21T00:00:00.000Z");
          const out = classifyInviteHealth({
            maxUses,
            useCount: 0,
            expiresAt: new Date(now + hoursAhead * 3_600_000).toISOString(),
            nowMs: now,
          });
          expect(out.kind).toBe("active");
          expect(out.tone).toBe("ok");
        },
      ),
      { seed: propertySeed(20739), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeRedemptionRequest always returns plain role badge", () => {
    fc.assert(
      fc.property(fc.oneof(fc.constant("agent"), fc.constant("human"), fc.constant("other")), unicodeText(0, 16), (kind, name) => {
        const res = describeRedemptionRequest({ kind, name });
        expect(["云端助手", "真人"]).toContain(res.roleBadge);
        expect(res.applicantName.length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(20740), numRuns: PROPERTY_RUNS },
    );
  });

  it("classifyActionCardRisk is high whenever a high-risk keyword appears in title", () => {
    fc.assert(
      fc.property(fc.constantFrom("删除", "清空", "覆盖", "重设", "移除", "转账", "付款", "吊销"), (kw) => {
        const res = classifyActionCardRisk({
          title: `准备${kw}内容`,
          summary: "",
          status: "pending",
          steps: [],
        });
        expect(res.level).toBe("high");
        expect(res.requiresDoubleCheck).toBe(true);
      }),
      { seed: propertySeed(20741), numRuns: PROPERTY_RUNS },
    );
  });

  it("pruneExpiredSubmitLocks retains only locks strictly after nowMs", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1000, max: 50_000 }),
        fc.integer({ min: 100, max: 20_000 }),
        (nowMs, ttlMs) => {
          const seeded = acquireSubmitLock(createSubmitLockState(), "job-a", nowMs, ttlMs).state;
          expect(Object.keys(pruneExpiredSubmitLocks(seeded, nowMs + ttlMs - 1).activeUntilMs)).toEqual(["job-a"]);
          expect(Object.keys(pruneExpiredSubmitLocks(seeded, nowMs + ttlMs).activeUntilMs)).toEqual([]);
        },
      ),
      { seed: propertySeed(20742), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveSafeSelection is idempotent", () => {
    fc.assert(
      fc.property(fc.integer({ min: -5, max: 50 }), fc.integer({ min: 0, max: 20 }), (cur, count) => {
        const once = resolveSafeSelection(cur, count);
        expect(resolveSafeSelection(once, count)).toBe(once);
      }),
      { seed: propertySeed(20743), numRuns: PROPERTY_RUNS },
    );
  });

  it("isRoleEscalation matches role rank comparison across all pairs", () => {
    const rank: Record<AccessRole, number> = { viewer: 0, member: 1, owner: 2 };
    fc.assert(
      fc.property(roleArb, roleArb, (from, to) => {
        expect(isRoleEscalation(from, to)).toBe(rank[to] > rank[from]);
      }),
      { seed: propertySeed(20744), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatInviteCountdownPlain returns 还有 N 小时失效 strictly inside [1h, 48h)", () => {
    fc.assert(
      fc.property(fc.integer({ min: 61, max: 47 * 60 }), (minutes) => {
        const now = Date.parse("2026-12-21T00:00:00.000Z");
        const out = formatInviteCountdownPlain(new Date(now + minutes * 60_000).toISOString(), now);
        expect(out).toMatch(/^还有 \d+ 小时失效$/u);
      }),
      { seed: propertySeed(20745), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeActionCardProgress percent is 100 iff every step is done when non-empty", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom<"pending" | "running" | "done" | "attention">("pending", "running", "done", "attention"), { minLength: 1, maxLength: 12 }),
        (statuses) => {
          const steps = statuses.map((status) => ({ status }));
          const p = summarizeActionCardProgress(steps);
          const allDone = statuses.every((s) => s === "done");
          if (allDone) expect(p.percent).toBe(100);
          else expect(p.percent).toBeLessThan(100);
        },
      ),
      { seed: propertySeed(20746), numRuns: PROPERTY_RUNS },
    );
  });
});
