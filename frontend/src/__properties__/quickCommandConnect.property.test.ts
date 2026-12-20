import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildDecisionConsequenceSummary,
  buildSafeCommandPreview,
  classifyDecisionRisk,
  deriveCloudConnectSteps,
  deriveInstinctConnectSteps,
  deriveSetupPassphraseChecklist,
  formatLatestConnectionLabel,
  formatPaletteShortcutHint,
  formatPlainConnectError,
  normalizeQuickQuery,
  paletteEntryCategorySummary,
  rankPaletteSearchMatches,
  redactSensitivePreviewLine,
  sanitizeDisplayCopy,
  summarizeActionCardProgress,
  summarizeDecisionTimelineStep,
  summarizePaletteSelection,
  type ActionProgressStepState,
  type CommandPaletteGroupKind,
  type DecisionTimelineStatus,
} from "../lib/domain/quickCommandConnect";

const SEED = 1982026;
const NUM_RUNS = 80;

const groupArb = fc.constantFrom<CommandPaletteGroupKind>("rooms", "attention", "assistants", "actions");
const stepStateArb = fc.constantFrom<ActionProgressStepState>("done", "running", "attention", "pending");
const decisionStatusArb = fc.constantFrom<DecisionTimelineStatus>("pending", "syncing", "approved", "denied", "expired");
const flowKindArb = fc.constantFrom<"idle" | "waiting" | "pending" | "approved" | "denied" | "expired">(
  "idle",
  "waiting",
  "pending",
  "approved",
  "denied",
  "expired",
);

const paletteItemArb = fc.record({
  id: fc.string({ minLength: 1, maxLength: 16 }),
  label: fc.string({ minLength: 1, maxLength: 24 }),
  hint: fc.option(fc.string({ maxLength: 24 }), { nil: undefined }),
  keywords: fc.option(fc.string({ maxLength: 24 }), { nil: undefined }),
  group: groupArb,
  priority: fc.integer({ min: 0, max: 10 }),
});

describe("quickCommandConnect property invariants", () => {
  it("normalizeQuickQuery is idempotent and removes all whitespace", () => {
    fc.assert(
      fc.property(fc.string(), (raw) => {
        const once = normalizeQuickQuery(raw);
        expect(normalizeQuickQuery(once)).toBe(once);
        expect(/\s/u.test(once)).toBe(false);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("rankPaletteSearchMatches returns non-decreasing scores and never exceeds input length", () => {
    fc.assert(
      fc.property(fc.array(paletteItemArb, { maxLength: 25 }), fc.string({ maxLength: 12 }), (items, query) => {
        const ranked = rankPaletteSearchMatches(items, query);
        expect(ranked.length).toBeLessThanOrEqual(items.length);
        for (let i = 1; i < ranked.length; i += 1) {
          expect(ranked[i].score).toBeGreaterThanOrEqual(ranked[i - 1].score);
        }
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("rankPaletteSearchMatches preserves all items for empty or whitespace queries", () => {
    fc.assert(
      fc.property(
        fc.array(paletteItemArb, { maxLength: 20 }),
        fc.stringMatching(/^\s*$/u),
        (items, whitespace) => {
          const ranked = rankPaletteSearchMatches(items, whitespace);
          expect(ranked.length).toBe(items.length);
          expect(ranked.every((r) => r.score === 0)).toBe(true);
        },
      ),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("rankPaletteSearchMatches does not mutate input array", () => {
    fc.assert(
      fc.property(fc.array(paletteItemArb, { maxLength: 15 }), fc.string({ maxLength: 8 }), (items, query) => {
        const before = items.map((x) => `${x.id}:${x.label}`);
        rankPaletteSearchMatches(items, query);
        expect(items.map((x) => `${x.id}:${x.label}`)).toEqual(before);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("paletteEntryCategorySummary sums to total and contains no zero-count groups", () => {
    fc.assert(
      fc.property(fc.array(fc.record({ group: groupArb }), { maxLength: 40 }), (items) => {
        const summary = paletteEntryCategorySummary(items);
        expect(summary.total).toBe(items.length);
        expect(summary.groups.every((g) => g.count > 0)).toBe(true);
        const sum = summary.groups.reduce((acc, g) => acc + g.count, 0);
        expect(sum).toBe(items.length);
        expect(summary.attentionCount).toBe(items.filter((i) => i.group === "attention").length);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("summarizePaletteSelection never produces negative counts or exceeds totalVisible", () => {
    fc.assert(
      fc.property(fc.integer({ min: -50, max: 100 }), fc.integer({ min: -50, max: 100 }), (selected, total) => {
        const label = summarizePaletteSelection(selected, total);
        if (total <= 0 || selected <= 0) {
          expect(label).toBe("尚未选中事项");
        } else {
          const match = /^已选 (\d+) \/ (\d+) 项$/u.exec(label);
          expect(match).not.toBeNull();
          const s = Number(match![1]);
          const t = Number(match![2]);
          expect(t).toBe(total);
          expect(s).toBeGreaterThanOrEqual(1);
          expect(s).toBeLessThanOrEqual(t);
        }
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("formatPaletteShortcutHint never leaks raw Mod+ prefix", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 20 }), fc.boolean(), (raw, isMac) => {
        const out = formatPaletteShortcutHint(`Mod+${raw}`, isMac);
        expect(out.includes("Mod+")).toBe(false);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("classifyDecisionRisk is monotonic with respect to encryption and external access", () => {
    const rank = { low: 0, medium: 1, high: 2 } as const;
    fc.assert(
      fc.property(fc.constantFrom<"human" | "agent">("human", "agent"), fc.integer({ min: 1, max: 10 }), (kind, batchSize) => {
        const plain = rank[classifyDecisionRisk({ kind, encrypted: false, hasExternalAccess: false, batchSize })];
        const enc = rank[classifyDecisionRisk({ kind, encrypted: true, hasExternalAccess: false, batchSize })];
        const ext = rank[classifyDecisionRisk({ kind, encrypted: true, hasExternalAccess: true, batchSize })];
        expect(enc).toBeGreaterThanOrEqual(plain);
        expect(ext).toBeGreaterThanOrEqual(enc);
        expect(ext).toBe(2);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("buildDecisionConsequenceSummary never exposes forbidden engineering jargon in generated copy", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 30 }),
        fc.constantFrom<"human" | "agent">("human", "agent"),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (name, kind, encrypted, canDecide, hasExternalAccess) => {
          const summary = buildDecisionConsequenceSummary({
            applicantName: name,
            kind,
            encrypted,
            canDecide,
            hasExternalAccess,
          });
          const combined = [summary.eyebrow, summary.headline, summary.approveEffect, summary.denyEffect, summary.riskLabel].join(" ");
          expect(combined).not.toMatch(/\b(?:XMTP|Remote MCP|Bearer token|Webhook|Vault|RPC|WebSocket)\b/iu);
          expect(summary.requiresIndividualReview).toBe(summary.riskLevel === "high");
        },
      ),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("summarizeDecisionTimelineStep allows actions exclusively when pending", () => {
    fc.assert(
      fc.property(decisionStatusArb, (status) => {
        const meta = summarizeDecisionTimelineStep(status);
        expect(meta.showActions).toBe(status === "pending");
        expect(meta.badgeLabel.length).toBeGreaterThan(0);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("summarizeActionCardProgress counts sum to total and percent stays within 0..100", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.string(), label: fc.string(), status: stepStateArb }), { maxLength: 40 }),
        (steps) => {
          const summary = summarizeActionCardProgress(steps);
          expect(summary.done + summary.running + summary.attention + summary.pending).toBe(summary.total);
          expect(summary.percent).toBeGreaterThanOrEqual(0);
          expect(summary.percent).toBeLessThanOrEqual(100);
          expect(summary.needsAttention).toBe(summary.attention > 0);
        },
      ),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("redactSensitivePreviewLine always strips synthetic ghp secrets", () => {
    const tokenChars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
    const ghpSecretArb = fc
      .array(fc.constantFrom(...Array.from(tokenChars)), { minLength: 20, maxLength: 32 })
      .map((chars) => chars.join(""));
    fc.assert(
      fc.property(ghpSecretArb, (body) => {
        const token = `ghp_${body}`;
        const out = redactSensitivePreviewLine(`token=${token}`);
        expect(out.text).not.toContain(body);
        expect(out.redactedCount).toBeGreaterThanOrEqual(1);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("redactSensitivePreviewLine always strips synthetic invite query parameters", () => {
    const slugArb = fc.stringMatching(/^[A-Za-z0-9]{8,24}$/u);
    fc.assert(
      fc.property(slugArb, (secret) => {
        const out = redactSensitivePreviewLine(`https://parlor.local/join?invite=${secret}`);
        expect(out.text).not.toContain(secret);
        expect(out.redactedCount).toBeGreaterThanOrEqual(1);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("buildSafeCommandPreview always caps visible line count at maxLines", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 200 }), fc.integer({ min: 1, max: 12 }), (cmd, maxLines) => {
        const preview = buildSafeCommandPreview(cmd, maxLines);
        if (preview.summary) {
          expect(preview.summary.split(/\r?\n/u).length).toBeLessThanOrEqual(maxLines);
        }
        expect(preview.hiddenLineCount).toBeGreaterThanOrEqual(0);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("deriveCloudConnectSteps always returns 3 numbered steps without jargon", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 24 }), fc.boolean(), fc.boolean(), fc.boolean(), flowKindArb, (title, hasCommand, hasPendingRequest, seatReady, flowKind) => {
        const steps = deriveCloudConnectSteps({ presetTitle: title, hasCommand, hasPendingRequest, seatReady, flowKind });
        expect(steps).toHaveLength(3);
        expect(steps.map((s) => s.stepNumber)).toEqual([1, 2, 3]);
        const text = steps.map((s) => `${s.title} ${s.description}`).join(" ");
        expect(text).not.toMatch(/\b(?:XMTP|Webhook|Vault|Bearer token)\b/iu);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("deriveSetupPassphraseChecklist enforces length monotonically", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 24 }), fc.boolean(), fc.integer({ min: 1, max: 16 }), (password, isNew, minLen) => {
        const check = deriveSetupPassphraseChecklist({ password, isNewPassphrase: isNew, minLength: minLen });
        expect(check.canSubmit).toBe(check.lengthOk);
        expect(check.remainingChars).toBeGreaterThanOrEqual(0);
        if (check.lengthOk) expect(check.remainingChars).toBe(0);
        else expect(check.remainingChars).toBe(check.minLength - password.length);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("deriveInstinctConnectSteps always returns 3 ordered steps without forbidden jargon", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), fc.boolean(), (roomSelected, hasIssuedToken, hasLastUsed, encrypted) => {
        const steps = deriveInstinctConnectSteps({ roomSelected, hasIssuedToken, hasLastUsed, encrypted });
        expect(steps).toHaveLength(3);
        expect(steps.map((s) => s.stepNumber)).toEqual([1, 2, 3]);
        const text = steps.map((s) => `${s.title} ${s.description}`).join(" ");
        expect(text).not.toMatch(/Remote MCP|Bearer token|query string|Connected Apps \/ Vault/iu);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("formatPlainConnectError always returns non-empty plain Chinese copy", () => {
    fc.assert(
      fc.property(fc.option(fc.string({ maxLength: 60 }), { nil: null }), (raw) => {
        const msg = formatPlainConnectError(raw);
        expect(msg.trim().length).toBeGreaterThan(0);
        expect(msg).not.toMatch(/\b(?:XMTP|Remote MCP|Bearer token|Webhook|Vault)\b/iu);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("formatLatestConnectionLabel never throws or outputs Invalid Date", () => {
    fc.assert(
      fc.property(fc.option(fc.string({ maxLength: 40 }), { nil: null }), fc.option(fc.string({ maxLength: 20 }), { nil: null }), (ts, name) => {
        const label = formatLatestConnectionLabel(ts, name);
        expect(label).not.toContain("Invalid Date");
        expect(label.length).toBeGreaterThan(0);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });

  it("sanitizeDisplayCopy is idempotent", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), (raw) => {
        const once = sanitizeDisplayCopy(raw);
        expect(sanitizeDisplayCopy(once)).toBe(once);
      }),
      { seed: SEED, numRuns: NUM_RUNS },
    );
  });
});
