import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  PEER_LOCKED_PEEK_TEXT,
  approvalShortcutLegend,
  classifyApprovalUrgency,
  createSafeErrorReport,
  formatApprovalExpiryInfo,
  formatApprovalPositionText,
  formatApprovalTriageHeadline,
  formatApprovalUndoSummary,
  formatSafeErrorReportText,
  hasJargonTerm,
  normalizeDisplayName,
  normalizeSafeErrorType,
  presentFleetStatus,
  redactSharedPathname,
  resolveEmptyStateCopy,
  resolveOverlayTitle,
  resolvePeekPresentation,
  resolveToastSemantics,
  sanitizeOverlayText,
  sortFleetRosterStable,
  summarizeApprovalTriage,
  summarizeFleetRoster,
  toastDurationMs,
  type ApprovalTriageEntry,
  type EmptySceneKind,
  type FleetBucketState,
  type FleetRosterEntry,
  type ToastToneKind,
} from "../lib/domain/workspaceOverlays";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const seed = (offset: number) => propertySeed(9700 + offset);
const BASE_NOW = Date.parse("2026-12-20T12:00:00.000Z");

const fleetStateArb = fc.constantFrom<FleetBucketState>("blocked", "needs_review", "working", "paused", "idle");
const sourceArb = fc.constantFrom<"local" | "cloud">("local", "cloud");
const actorKindArb = fc.constantFrom<"human" | "agent">("human", "agent");
const toastToneArb = fc.constantFrom<ToastToneKind>("info", "ok", "danger");
const emptySceneArb = fc.constantFrom<EmptySceneKind>("room", "assistants", "search");

const approvalEntryArb: fc.Arbitrary<ApprovalTriageEntry> = fc.record({
  id: fc.stringMatching(/^[a-z0-9]{1,8}$/),
  roomId: fc.stringMatching(/^r[0-5]$/),
  kind: actorKindArb,
  expiresAt: fc.option(
    fc.integer({ min: -3 * 86_400_000, max: 12 * 86_400_000 }).map((delta) => new Date(BASE_NOW + delta).toISOString()),
    { nil: null },
  ),
});

const fleetEntryArb: fc.Arbitrary<FleetRosterEntry> = fc.record({
  id: fc.stringMatching(/^s[a-z0-9]{1,6}$/),
  name: fc.constantFrom("Claude Code", "Codex", "Gemini CLI", "Grok Bot", "甲助手", "乙助手", "丙助手"),
  roomId: fc.stringMatching(/^room-[0-4]$/),
  state: fleetStateArb,
  source: sourceArb,
});

describe("workspaceOverlays property tests", () => {
  it("sanitizeOverlayText never exceeds maxLength", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 180 }), fc.integer({ min: 1, max: 120 }), (raw, maxLen) => {
        const out = sanitizeOverlayText(raw, "", maxLen);
        expect(out.length).toBeLessThanOrEqual(maxLen);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(1) },
    );
  });

  it("sanitizeOverlayText never returns control characters", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 100 }), (raw) => {
        const out = sanitizeOverlayText(raw, "安全", 100);
        expect(out).not.toMatch(/[\u0000-\u001f\u007f-\u009f]/u);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(2) },
    );
  });

  it("sanitizeOverlayText always drops engineering jargon tokens", () => {
    const jargonArb = fc.constantFrom("XMTP", "MCP", "Webhook", "token", "scope", "payload", "vault", "0xdeadbeef");
    fc.assert(
      fc.property(jargonArb, fc.string({ maxLength: 20 }), (term, noise) => {
        expect(sanitizeOverlayText(`${noise} ${term} ${noise}`, "默认")).toBe("默认");
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(3) },
    );
  });

  it("sanitizeOverlayText is idempotent for clean fallback", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), (raw) => {
        const once = sanitizeOverlayText(raw, "默认", 60);
        const twice = sanitizeOverlayText(once, "默认", 60);
        expect(twice).toBe(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(4) },
    );
  });

  it("normalizeDisplayName never yields 智能助手", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 40 }), (raw) => {
        expect(normalizeDisplayName(raw)).not.toBe("智能助手");
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(5) },
    );
  });

  it("resolveOverlayTitle is never empty when fallback is non-empty", () => {
    fc.assert(
      fc.property(fc.option(fc.string({ maxLength: 60 }), { nil: null }), (raw) => {
        expect(resolveOverlayTitle(raw, "详情").length).toBeGreaterThan(0);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(6) },
    );
  });

  it("classifyApprovalUrgency is monotonic with remaining time", () => {
    const rank = { expired: 0, soon: 1, calm: 2, none: 3 } as const;
    fc.assert(
      fc.property(
        fc.integer({ min: -5 * 86_400_000, max: 14 * 86_400_000 }),
        fc.integer({ min: 0, max: 14 * 86_400_000 }),
        (d1, step) => {
          const u1 = classifyApprovalUrgency(new Date(BASE_NOW + d1).toISOString(), BASE_NOW);
          const u2 = classifyApprovalUrgency(new Date(BASE_NOW + d1 + step).toISOString(), BASE_NOW);
          expect(rank[u1]).toBeLessThanOrEqual(rank[u2]);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: seed(7) },
    );
  });

  it("formatApprovalExpiryInfo returns null iff classifyApprovalUrgency is none", () => {
    fc.assert(
      fc.property(
        fc.option(
          fc.integer({ min: -5 * 86_400_000, max: 14 * 86_400_000 }).map((d) => new Date(BASE_NOW + d).toISOString()),
          { nil: null },
        ),
        (expiresAt) => {
          const urgency = classifyApprovalUrgency(expiresAt, BASE_NOW);
          const info = formatApprovalExpiryInfo(expiresAt, BASE_NOW);
          if (urgency === "none") expect(info).toBeNull();
          else expect(info?.urgency).toBe(urgency);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: seed(8) },
    );
  });

  it("summarizeApprovalTriage conserves human + agent == total", () => {
    fc.assert(
      fc.property(fc.array(approvalEntryArb, { maxLength: 30 }), (items) => {
        const s = summarizeApprovalTriage(items, BASE_NOW);
        expect(s.humanCount + s.agentCount).toBe(s.total);
        expect(s.urgentCount + s.expiredCount).toBeLessThanOrEqual(s.total);
        expect(s.roomCount).toBeLessThanOrEqual(s.total);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(9) },
    );
  });

  it("summarizeApprovalTriage is idempotent under duplication", () => {
    fc.assert(
      fc.property(fc.array(approvalEntryArb, { maxLength: 20 }), (items) => {
        const once = summarizeApprovalTriage(items, BASE_NOW);
        const twice = summarizeApprovalTriage([...items, ...items], BASE_NOW);
        expect(twice).toEqual(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(10) },
    );
  });

  it("summarizeApprovalTriage band is strictly ordered (expired > urgent > calm > empty)", () => {
    fc.assert(
      fc.property(fc.array(approvalEntryArb, { maxLength: 25 }), (items) => {
        const s = summarizeApprovalTriage(items, BASE_NOW);
        if (s.total === 0) expect(s.band).toBe("empty");
        else if (s.expiredCount > 0) expect(s.band).toBe("expired");
        else if (s.urgentCount > 0) expect(s.band).toBe("urgent");
        else expect(s.band).toBe("calm");
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(11) },
    );
  });

  it("formatApprovalTriageHeadline never emits engineering jargon", () => {
    fc.assert(
      fc.property(fc.array(approvalEntryArb, { maxLength: 20 }), (items) => {
        const headline = formatApprovalTriageHeadline(summarizeApprovalTriage(items, BASE_NOW));
        expect(hasJargonTerm(headline)).toBe(false);
        expect(headline.length).toBeGreaterThan(0);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(12) },
    );
  });

  it("formatApprovalUndoSummary always uses 5-second countdown and plain Chinese", () => {
    fc.assert(
      fc.property(fc.constantFrom<"approve" | "reject">("approve", "reject"), fc.integer({ min: -5, max: 50 }), (action, count) => {
        const out = formatApprovalUndoSummary(action, count);
        expect(out.countdownSeconds).toBe(5);
        expect(out.subtitle).toContain("5 秒");
        expect(hasJargonTerm(out.title)).toBe(false);
        expect(hasJargonTerm(out.subtitle)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(13) },
    );
  });

  it("approvalShortcutLegend always has unique labels and non-empty keys", () => {
    for (const compact of [false, true]) {
      const legend = approvalShortcutLegend(compact);
      expect(legend.length).toBeGreaterThanOrEqual(4);
      expect(new Set(legend.map((h) => h.label)).size).toBe(legend.length);
      for (const item of legend) expect(item.keys.length).toBeGreaterThan(0);
    }
  });

  it("formatApprovalPositionText matches bounds exactly", () => {
    fc.assert(
      fc.property(fc.integer({ min: -5, max: 30 }), fc.integer({ min: -5, max: 30 }), (idx, total) => {
        const text = formatApprovalPositionText(idx, total);
        if (total > 0 && idx >= 0 && idx < total) {
          expect(text).toBe(`第 ${idx + 1} / ${total} 条`);
        } else {
          expect(text).toBeNull();
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(14) },
    );
  });

  it("presentFleetStatus always folds paused into idle bucket", () => {
    fc.assert(
      fc.property(fleetStateArb, (state) => {
        const p = presentFleetStatus(state);
        if (state === "paused") expect(p.bucket).toBe("idle");
        else expect(p.bucket).toBe(state);
        expect(hasJargonTerm(p.label)).toBe(false);
        expect(hasJargonTerm(p.detail)).toBe(false);
        expect(hasJargonTerm(p.actionLabel)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(15) },
    );
  });

  it("sortFleetRosterStable preserves length and keeps priorities non-decreasing", () => {
    fc.assert(
      fc.property(fc.array(fleetEntryArb, { maxLength: 30 }), (rows) => {
        const sorted = sortFleetRosterStable(rows);
        expect(sorted).toHaveLength(rows.length);
        for (let i = 1; i < sorted.length; i += 1) {
          expect(presentFleetStatus(sorted[i - 1].state).priority)
            .toBeLessThanOrEqual(presentFleetStatus(sorted[i].state).priority);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(16) },
    );
  });

  it("sortFleetRosterStable is idempotent", () => {
    fc.assert(
      fc.property(fc.array(fleetEntryArb, { maxLength: 25 }), (rows) => {
        const once = sortFleetRosterStable(rows);
        const twice = sortFleetRosterStable(once);
        expect(twice).toEqual(once);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(17) },
    );
  });

  it("summarizeFleetRoster conserves totals across sources and buckets", () => {
    fc.assert(
      fc.property(fc.array(fleetEntryArb, { maxLength: 30 }), (rows) => {
        const s = summarizeFleetRoster(rows);
        expect(s.localCount + s.cloudCount).toBe(s.total);
        expect(s.buckets.blocked + s.buckets.needs_review + s.buckets.working + s.buckets.idle).toBe(s.total);
        expect(s.attentionCount).toBe(s.buckets.blocked + s.buckets.needs_review);
        expect(s.pausedCount).toBeLessThanOrEqual(s.buckets.idle);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(18) },
    );
  });

  it("summarizeFleetRoster is permutation-invariant", () => {
    fc.assert(
      fc.property(fc.array(fleetEntryArb, { maxLength: 20 }), (rows) => {
        const forward = summarizeFleetRoster(rows);
        const reversed = summarizeFleetRoster([...rows].reverse());
        expect(reversed).toEqual(forward);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(19) },
    );
  });

  it("summarizeFleetRoster headline never emits jargon", () => {
    fc.assert(
      fc.property(fc.array(fleetEntryArb, { maxLength: 25 }), (rows) => {
        const headline = summarizeFleetRoster(rows).headline;
        expect(hasJargonTerm(headline)).toBe(false);
        expect(headline.length).toBeGreaterThan(0);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(20) },
    );
  });

  it("redactSharedPathname never leaks /shared suffixes or query/hash", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9_-]{1,30}$/), fc.stringMatching(/^[A-Za-z0-9=&]{1,20}$/), (secret, q) => {
        const out = redactSharedPathname(`/shared/${secret}?${q}#frag`);
        expect(out).toBe("/shared/<已隐藏>");
        expect(out).not.toContain(secret);
        expect(out).not.toContain("?");
        expect(out).not.toContain("#");
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(21) },
    );
  });

  it("redactSharedPathname always starts with slash", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (raw) => {
        expect(redactSharedPathname(raw).startsWith("/")).toBe(true);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(22) },
    );
  });

  it("normalizeSafeErrorType always returns closed alphanumeric shape", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (raw) => {
        expect(normalizeSafeErrorType(raw)).toMatch(/^[A-Za-z][A-Za-z0-9]{0,31}$/u);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(23) },
    );
  });

  it("createSafeErrorReport + formatSafeErrorReportText always produces exactly 4 safe lines", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 40 }),
        fc.string({ maxLength: 60 }),
        fc.integer({ min: 0, max: BASE_NOW + 86_400_000 }),
        (name, path, nowMs) => {
          const report = createSafeErrorReport(name, path, nowMs);
          const text = formatSafeErrorReportText(report);
          const lines = text.split("\n");
          expect(lines).toHaveLength(4);
          expect(lines[0]).toMatch(/^短码：P-[0-9A-Z]{6}$/u);
          expect(lines[2]).not.toContain("?");
          expect(lines[2]).not.toContain("#");
          expect(lines[3]).toMatch(/^错误类型：[A-Za-z][A-Za-z0-9]{0,31}$/u);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: seed(24) },
    );
  });

  it("formatSafeErrorReportText never leaks shared secret paths", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-zA-Z0-9]{8,24}$/), (secret) => {
        const text = formatSafeErrorReportText({
          code: "P-123456",
          time: "2026-12-20T12:00:00.000Z",
          path: `/shared/${secret}`,
          type: "TypeError",
        });
        expect(text).toContain("页面：/shared/<已隐藏>");
        expect(text).not.toContain(secret);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(25) },
    );
  });

  it("resolveToastSemantics maps distinct tones to distinct semantics and alert only for danger", () => {
    const info = resolveToastSemantics("info");
    const ok = resolveToastSemantics("ok");
    const danger = resolveToastSemantics("danger");
    expect(new Set([info.semantic, ok.semantic, danger.semantic]).size).toBe(3);

    fc.assert(
      fc.property(toastToneArb, (tone) => {
        const sem = resolveToastSemantics(tone);
        expect(sem.durationMs).toBe(toastDurationMs(tone));
        expect(sem.role).toBe(tone === "danger" ? "alert" : "status");
        expect(sem.durationMs).toBeGreaterThanOrEqual(5_000);
        expect(hasJargonTerm(sem.ariaLabel)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(26) },
    );
  });

  it("resolvePeekPresentation never leaks content when locked", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 1, maxLength: 40 }),
        fc.string({ minLength: 1, maxLength: 40 }),
        fc.string({ minLength: 1, maxLength: 80 }),
        fc.string({ minLength: 1, maxLength: 20 }),
        (who, what, summary, riskLabel) => {
          const out = resolvePeekPresentation({
            id: "locked-id",
            who,
            what,
            summary,
            riskLabel,
            locked: true,
          });
          expect(out.mode).toBe("locked");
          expect(out.lockedMessage).toBe(PEER_LOCKED_PEEK_TEXT);
          expect(out.who).toBe("");
          expect(out.what).toBe("");
          expect(out.when).toBe("");
          expect(out.summary).toBeNull();
          expect(out.riskLabel).toBeNull();
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: seed(27) },
    );
  });

  it("resolvePeekPresentation always provides non-empty who, what, when when unlocked", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 50 }),
        fc.string({ maxLength: 50 }),
        fc.option(fc.string({ maxLength: 30 }), { nil: null }),
        (who, what, when) => {
          const out = resolvePeekPresentation({ id: "open-id", who, what, when, locked: false });
          expect(out.mode).toBe("ready");
          expect(out.who.length).toBeGreaterThan(0);
          expect(out.what.length).toBeGreaterThan(0);
          expect(out.when.length).toBeGreaterThan(0);
          expect(hasJargonTerm(out.hint)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: seed(28) },
    );
  });

  it("resolveEmptyStateCopy never emits jargon or blank title/description", () => {
    fc.assert(
      fc.property(
        emptySceneArb,
        fc.option(fc.string({ maxLength: 60 }), { nil: null }),
        fc.option(fc.string({ maxLength: 120 }), { nil: null }),
        (scene, title, description) => {
          const out = resolveEmptyStateCopy(scene, title, description);
          expect(out.scene).toBe(scene);
          expect(out.title.length).toBeGreaterThan(0);
          expect(out.description.length).toBeGreaterThan(0);
          expect(hasJargonTerm(out.title)).toBe(false);
          expect(hasJargonTerm(out.description)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: seed(29) },
    );
  });

  it("resolveToastSemantics duration is strictly higher for danger than info/ok", () => {
    expect(toastDurationMs("danger")).toBeGreaterThan(toastDurationMs("info"));
    expect(toastDurationMs("danger")).toBeGreaterThan(toastDurationMs("ok"));
    expect(toastDurationMs("info")).toBe(toastDurationMs("ok"));
  });

  it("formatApprovalExpiryInfo never returns jargon in its label", () => {
    fc.assert(
      fc.property(fc.integer({ min: -5 * 86_400_000, max: 14 * 86_400_000 }), (delta) => {
        const info = formatApprovalExpiryInfo(new Date(BASE_NOW + delta).toISOString(), BASE_NOW);
        if (info) {
          expect(hasJargonTerm(info.label)).toBe(false);
          expect(info.label.length).toBeGreaterThan(0);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: seed(30) },
    );
  });
});
