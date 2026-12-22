import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  ATTACHMENT_PREVIEW_LIMITS,
  UNLOCK_MILESTONE_IDS,
  advanceUnlockMilestoneMonotonic,
  buildAttachmentSummaryCard,
  canSafelyPreviewAttachment,
  classifyAttachmentCategory,
  classifyWorkstreamReversibility,
  describeEncryptedAttachmentTrust,
  describeRecoveryDrillRhythm,
  describeUnlockMilestone,
  formatSafeByteSize,
  formatWorkstreamDurationPlain,
  isSafeOwnKey,
  normalizeHelperIntroSteps,
  normalizePeekSummary,
  normalizeQuickStartSuggestions,
  normalizeRecoveryDrillFlags,
  normalizeUnlockMilestone,
  sanitizeDisplayFileName,
  sanitizePlainUxText,
  summarizeWorkstreamBreadcrumb,
} from "./roomWorkstreamAndAttachmentUx";

const SEED = 211_301;
const CONTROL_RE = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const BAD_SCHEME_RE = /\b(?:javascript|vbscript|data|file)\s*:/iu;
const RAW_HEX_ID_RE = /\b0x[0-9a-f]{8,}\b/iu;

const workStateArb = fc.constantFrom("blocked", "review", "working", "idle");
const phaseArb = fc.constantFrom(
  "analyzing",
  "editing",
  "testing",
  "awaiting_review",
  "blocked_input",
  "idle",
  null,
);
const unlockStageArb = fc.constantFrom(...UNLOCK_MILESTONE_IDS);

describe("roomWorkstreamAndAttachmentUx fixed-seed property invariants", () => {
  it("sanitizePlainUxText is idempotent", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 180 }), fc.integer({ min: 4, max: 120 }), (raw, maxLen) => {
        const once = sanitizePlainUxText(raw, "默认", maxLen);
        const twice = sanitizePlainUxText(once, "默认", maxLen);
        expect(twice).toBe(once);
      }),
      { seed: SEED + 1, numRuns: 100 },
    );
  });

  it("sanitizePlainUxText never emits control or bidi chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 120 }), (raw) => {
        const out = sanitizePlainUxText(raw, "备用", 100);
        expect(CONTROL_RE.test(out)).toBe(false);
      }),
      { seed: SEED + 2, numRuns: 100 },
    );
  });

  it("sanitizePlainUxText always respects maxLength bound", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 300 }), fc.integer({ min: 1, max: 240 }), (raw, maxLen) => {
        expect(sanitizePlainUxText(raw, "", maxLen).length).toBeLessThanOrEqual(maxLen);
      }),
      { seed: SEED + 3, numRuns: 100 },
    );
  });

  it("sanitizePlainUxText strips dangerous URL schemes", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("javascript:", "vbscript:", "data:", "file:"),
        fc.string({ maxLength: 40 }),
        (scheme, tail) => {
          expect(BAD_SCHEME_RE.test(sanitizePlainUxText(`${scheme}${tail}`, "空", 80))).toBe(false);
        },
      ),
      { seed: SEED + 4, numRuns: 80 },
    );
  });

  it("sanitizePlainUxText hides raw 0x hex identifiers", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom(..."0123456789abcdef"), { minLength: 8, maxLength: 32 }),
        (digits) => {
          const out = sanitizePlainUxText(`id 0x${digits.join("")}`, "默认", 80);
          expect(RAW_HEX_ID_RE.test(out)).toBe(false);
        },
      ),
      { seed: SEED + 5, numRuns: 80 },
    );
  });

  it("isSafeOwnKey always rejects prototype chain keys", () => {
    fc.assert(
      fc.property(fc.constantFrom("__proto__", "constructor", "prototype", ""), (k) => {
        expect(isSafeOwnKey(k)).toBe(false);
      }),
      { seed: SEED + 6, numRuns: 20 },
    );
  });

  it("formatWorkstreamDurationPlain is empty for negative numbers and non-empty for >=0", () => {
    fc.assert(
      fc.property(fc.integer({ min: -1_000_000, max: 100_000_000 }), (ms) => {
        const out = formatWorkstreamDurationPlain(ms);
        if (ms < 0) expect(out).toBe("");
        else expect(out.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 7, numRuns: 100 },
    );
  });

  it("formatWorkstreamDurationPlain contains no negative signs", () => {
    fc.assert(
      fc.property(fc.double({ min: -1e9, max: 1e9, noNaN: false }), (ms) => {
        expect(formatWorkstreamDurationPlain(ms)).not.toContain("-");
      }),
      { seed: SEED + 8, numRuns: 100 },
    );
  });

  it("classifyWorkstreamReversibility always requires approval when hasExternalAction is true", () => {
    fc.assert(
      fc.property(workStateArb, phaseArb, fc.string({ maxLength: 40 }), (workState, phaseCode, hint) => {
        const res = classifyWorkstreamReversibility({
          workState,
          phaseCode,
          blockerHint: hint,
          hasExternalAction: true,
        });
        expect(res.level).toBe("external_impact");
        expect(res.requiresApproval).toBe(true);
      }),
      { seed: SEED + 9, numRuns: 80 },
    );
  });

  it("summarizeWorkstreamBreadcrumb sets canSteerMidTask iff blocked or working", () => {
    fc.assert(
      fc.property(workStateArb, phaseArb, fc.string({ maxLength: 60 }), (workState, phaseCode, name) => {
        const view = summarizeWorkstreamBreadcrumb({
          seatName: name,
          workState,
          phaseCode,
          currentAction: name,
        });
        expect(view.canSteerMidTask).toBe(workState === "blocked" || workState === "working");
        expect(view.safeSeatName.length).toBeGreaterThan(0);
        expect(view.singleLinePill.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 10, numRuns: 80 },
    );
  });

  it("summarizeWorkstreamBreadcrumb never leaks raw control chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), fc.string({ maxLength: 80 }), (name, action) => {
        const view = summarizeWorkstreamBreadcrumb({
          seatName: name,
          workState: "working",
          currentAction: action,
        });
        expect(CONTROL_RE.test(view.safeSeatName)).toBe(false);
        expect(CONTROL_RE.test(view.actionSummary)).toBe(false);
      }),
      { seed: SEED + 11, numRuns: 80 },
    );
  });

  it("formatSafeByteSize always ends with a valid unit", () => {
    fc.assert(
      fc.property(fc.double({ min: -1e6, max: 1e12, noNaN: false }), (n) => {
        expect(formatSafeByteSize(n)).toMatch(/^\d+(?:\.\d+)? (?:B|KB|MB|GB)$/u);
      }),
      { seed: SEED + 12, numRuns: 100 },
    );
  });

  it("formatSafeByteSize returns '0 B' for all non-positive values", () => {
    fc.assert(
      fc.property(fc.integer({ min: -1_000_000, max: 0 }), (n) => {
        expect(formatSafeByteSize(n)).toBe("0 B");
      }),
      { seed: SEED + 13, numRuns: 60 },
    );
  });

  it("sanitizeDisplayFileName never returns empty, slashes, backslashes, or traversal prefixes", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 160 }), (raw) => {
        const out = sanitizeDisplayFileName(raw, "未命名附件", 80);
        expect(out.length).toBeGreaterThan(0);
        expect(out.length).toBeLessThanOrEqual(80);
        expect(out).not.toContain("/");
        expect(out).not.toContain("\\");
        expect(out.startsWith("..")).toBe(false);
        expect(CONTROL_RE.test(out)).toBe(false);
      }),
      { seed: SEED + 14, numRuns: 120 },
    );
  });

  it("sanitizeDisplayFileName is idempotent", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 160 }), (raw) => {
        const once = sanitizeDisplayFileName(raw, "附件", 80);
        const twice = sanitizeDisplayFileName(once, "附件", 80);
        expect(twice).toBe(once);
      }),
      { seed: SEED + 15, numRuns: 100 },
    );
  });

  it("sanitizeDisplayFileName never returns prototype keys", () => {
    fc.assert(
      fc.property(fc.constantFrom("__proto__", "constructor", "prototype", "CONSTRUCTOR"), (raw) => {
        expect(sanitizeDisplayFileName(raw, "附件")).toBe("附件");
      }),
      { seed: SEED + 16, numRuns: 20 },
    );
  });

  it("classifyAttachmentCategory always returns a known category and non-empty label", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), fc.string({ maxLength: 40 }), (name, mime) => {
        const res = classifyAttachmentCategory(name, mime);
        expect(["image", "document", "spreadsheet", "archive", "code_change", "other"]).toContain(res.category);
        expect(res.label.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 17, numRuns: 100 },
    );
  });

  it("canSafelyPreviewAttachment never allows dangerous executable/HTML/SVG extensions inline", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 1, maxLength: 20 }).filter((s) => !s.includes("\0")),
        fc.constantFrom(".html", ".htm", ".svg", ".exe", ".bat", ".cmd", ".sh", ".js", ".mjs"),
        fc.integer({ min: 0, max: 10000 }),
        (stem, ext, byteSize) => {
          const res = canSafelyPreviewAttachment({ fileName: `${stem}${ext}`, mimeType: "", byteSize });
          expect(res.allowed).toBe(false);
          expect(res.mode).toBe("download_only");
        },
      ),
      { seed: SEED + 18, numRuns: 80 },
    );
  });

  it("describeEncryptedAttachmentTrust sets chunkNote whenever byteSize >= threshold", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: ATTACHMENT_PREVIEW_LIMITS.chunkedThresholdBytes, max: 20 * 1024 * 1024 }),
        (size) => {
          expect(describeEncryptedAttachmentTrust({ byteSize: size }).chunkNote).not.toBeNull();
        },
      ),
      { seed: SEED + 19, numRuns: 60 },
    );
  });

  it("buildAttachmentSummaryCard always produces coherent metaLine and non-empty displayName", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), fc.string({ maxLength: 30 }), fc.integer({ min: 0, max: 10_000_000 }), (name, mime, size) => {
        const card = buildAttachmentSummaryCard({ fileName: name, mimeType: mime, byteSize: size });
        expect(card.displayName.length).toBeGreaterThan(0);
        expect(card.metaLine).toBe(`${card.category.label} · ${card.sizeLabel}`);
      }),
      { seed: SEED + 20, numRuns: 80 },
    );
  });

  it("advanceUnlockMilestoneMonotonic never moves backward", () => {
    fc.assert(
      fc.property(unlockStageArb, unlockStageArb, (cur, nxt) => {
        const out = advanceUnlockMilestoneMonotonic(cur, nxt);
        expect(UNLOCK_MILESTONE_IDS.indexOf(out)).toBeGreaterThanOrEqual(UNLOCK_MILESTONE_IDS.indexOf(cur));
      }),
      { seed: SEED + 21, numRuns: 80 },
    );
  });

  it("advanceUnlockMilestoneMonotonic is idempotent", () => {
    fc.assert(
      fc.property(unlockStageArb, unlockStageArb, (cur, nxt) => {
        const once = advanceUnlockMilestoneMonotonic(cur, nxt);
        expect(advanceUnlockMilestoneMonotonic(once, nxt)).toBe(once);
      }),
      { seed: SEED + 22, numRuns: 80 },
    );
  });

  it("normalizeUnlockMilestone always returns a canonical stage id", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 30 }), (raw) => {
        expect(UNLOCK_MILESTONE_IDS).toContain(normalizeUnlockMilestone(raw));
      }),
      { seed: SEED + 23, numRuns: 60 },
    );
  });

  it("describeUnlockMilestone percent strictly tracks stepNumber * 25", () => {
    fc.assert(
      fc.property(unlockStageArb, fc.boolean(), (stage, slow) => {
        const d = describeUnlockMilestone(stage, { slow });
        expect(d.percent).toBe(d.stepNumber * 25);
        expect(d.calmNote.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 24, numRuns: 60 },
    );
  });

  it("normalizeRecoveryDrillFlags enforces saved >= tried >= family implication", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (saved, tried, family) => {
        const norm = normalizeRecoveryDrillFlags({ saved, tried, family });
        if (norm.tried) expect(norm.saved).toBe(true);
        if (norm.family) expect(norm.tried).toBe(true);
      }),
      { seed: SEED + 25, numRuns: 80 },
    );
  });

  it("describeRecoveryDrillRhythm completedCount matches step and percent monotonically", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (saved, tried, family) => {
        const r = describeRecoveryDrillRhythm({ saved, tried, family });
        expect(r.percent).toBeGreaterThanOrEqual(0);
        expect(r.percent).toBeLessThanOrEqual(100);
        if (r.step === "passed") expect(r.completedCount).toBe(3);
        if (r.step === "write") expect(r.completedCount).toBe(0);
      }),
      { seed: SEED + 26, numRuns: 80 },
    );
  });

  it("normalizeQuickStartSuggestions deduplicates case-insensitively and respects maxItems", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ label: fc.string({ maxLength: 40 }), prompt: fc.string({ maxLength: 80 }) }), { maxLength: 20 }),
        fc.integer({ min: 1, max: 10 }),
        (items, maxItems) => {
          const out = normalizeQuickStartSuggestions(items, { maxItems, maxLabelLength: 28, maxPromptLength: 100 });
          expect(out.length).toBeLessThanOrEqual(maxItems);
          const keys = out.map((x) => x.label.toLowerCase());
          expect(new Set(keys).size).toBe(keys.length);
          for (const item of out) {
            expect(item.label.length).toBeLessThanOrEqual(28);
            expect(item.prompt.length).toBeLessThanOrEqual(100);
          }
        },
      ),
      { seed: SEED + 27, numRuns: 80 },
    );
  });

  it("normalizePeekSummary never leaks content when locked is true", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 60 }),
        fc.string({ maxLength: 60 }),
        fc.string({ maxLength: 120 }),
        fc.string({ maxLength: 40 }),
        (who, what, summary, riskLabel) => {
          const view = normalizePeekSummary({ who, what, when: "now", summary, riskLabel, locked: true });
          expect(view.safeWho).toBe("");
          expect(view.safeWhat).toBe("");
          expect(view.safeSummary).toBeNull();
          expect(view.safeRiskLabel).toBeNull();
          expect(view.canDecide).toBe(false);
        },
      ),
      { seed: SEED + 28, numRuns: 80 },
    );
  });

  it("normalizePeekSummary enables decisions and provides fallbacks when unlocked", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), fc.string({ maxLength: 60 }), (who, what) => {
        const view = normalizePeekSummary({ who, what, when: "", locked: false });
        expect(view.canDecide).toBe(true);
        expect(view.safeWho.length).toBeGreaterThan(0);
        expect(view.safeWhat.length).toBeGreaterThan(0);
        expect(view.safeWhen.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 29, numRuns: 80 },
    );
  });

  it("normalizeHelperIntroSteps always emits unique safe ids and clamped durationMs", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.string({ maxLength: 16 }),
            label: fc.string({ maxLength: 30 }),
            title: fc.string({ maxLength: 50 }),
            body: fc.string({ maxLength: 120 }),
            durationMs: fc.double({ min: -5000, max: 50000, noNaN: false }),
          }),
          { maxLength: 12 },
        ),
        (steps) => {
          const out = normalizeHelperIntroSteps(steps);
          const ids = out.map((s) => s.id);
          expect(new Set(ids).size).toBe(ids.length);
          for (const s of out) {
            expect(isSafeOwnKey(s.id)).toBe(true);
            expect(s.durationMs).toBeGreaterThanOrEqual(1500);
            expect(s.durationMs).toBeLessThanOrEqual(15000);
          }
        },
      ),
      { seed: SEED + 30, numRuns: 80 },
    );
  });

  it("describeUnlockMilestone is deterministic across repeated calls", () => {
    fc.assert(
      fc.property(unlockStageArb, fc.boolean(), (stage, slow) => {
        expect(describeUnlockMilestone(stage, { slow })).toEqual(describeUnlockMilestone(stage, { slow }));
      }),
      { seed: SEED + 31, numRuns: 60 },
    );
  });

  it("classifyAttachmentCategory is case-insensitive on extension and MIME", () => {
    fc.assert(
      fc.property(fc.constantFrom("png", "pdf", "csv", "zip", "diff", "md"), (ext) => {
        expect(classifyAttachmentCategory(`file.${ext}`, "")).toEqual(
          classifyAttachmentCategory(`file.${ext.toUpperCase()}`, ""),
        );
      }),
      { seed: SEED + 32, numRuns: 40 },
    );
  });

  it("describeEncryptedAttachmentTrust omits chunkNote for small files with chunkCount <= 1", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: ATTACHMENT_PREVIEW_LIMITS.chunkedThresholdBytes - 1 }),
        fc.integer({ min: 0, max: 1 }),
        (size, chunks) => {
          expect(describeEncryptedAttachmentTrust({ byteSize: size, chunkCount: chunks }).chunkNote).toBeNull();
        },
      ),
      { seed: SEED + 33, numRuns: 60 },
    );
  });

  it("buildAttachmentSummaryCard never leaks dangerous inline preview mode", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("x.html", "y.svg", "z.exe"),
        fc.integer({ min: 0, max: 5000 }),
        (name, size) => {
          const card = buildAttachmentSummaryCard({ fileName: name, mimeType: "", byteSize: size });
          expect(card.preview.allowed).toBe(false);
          expect(card.preview.mode).toBe("download_only");
        },
      ),
      { seed: SEED + 34, numRuns: 40 },
    );
  });

  it("sanitizePlainUxText removes zero-width characters deterministically", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 30 }), fc.string({ maxLength: 30 }), (a, b) => {
        const out = sanitizePlainUxText(`${a}\u200b\u200c\u200d\ufeff${b}`, "空", 80);
        expect(out).not.toMatch(/[\u200b-\u200d\ufeff]/u);
      }),
      { seed: SEED + 35, numRuns: 60 },
    );
  });

  it("classifyWorkstreamReversibility never sets requiresApproval for read_only or reversible", () => {
    fc.assert(
      fc.property(fc.constantFrom("analyzing", "testing", "editing", "awaiting_review"), (phase) => {
        const res = classifyWorkstreamReversibility({ workState: "working", phaseCode: phase });
        expect(res.requiresApproval).toBe(false);
      }),
      { seed: SEED + 36, numRuns: 40 },
    );
  });

  it("describeRecoveryDrillRhythm never skips to family before tried", () => {
    fc.assert(
      fc.property(fc.boolean(), (saved) => {
        const r = describeRecoveryDrillRhythm({ saved, tried: false, family: true });
        expect(r.canAdvanceToFamily).toBe(false);
        expect(r.step === "family" || r.step === "passed").toBe(false);
      }),
      { seed: SEED + 37, numRuns: 30 },
    );
  });

  it("normalizePeekSummary never emits control characters in unlocked fields", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 50 }),
        fc.string({ maxLength: 50 }),
        fc.string({ maxLength: 50 }),
        fc.string({ maxLength: 80 }),
        (who, what, when, summary) => {
          const view = normalizePeekSummary({ who, what, when, summary, locked: false });
          expect(CONTROL_RE.test(view.safeWho)).toBe(false);
          expect(CONTROL_RE.test(view.safeWhat)).toBe(false);
          expect(CONTROL_RE.test(view.safeWhen)).toBe(false);
          if (view.safeSummary) expect(CONTROL_RE.test(view.safeSummary)).toBe(false);
        },
      ),
      { seed: SEED + 38, numRuns: 60 },
    );
  });

  it("sanitizeDisplayFileName keeps extensions when truncating long names", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 40, max: 140 }),
        fc.constantFrom(".pdf", ".png", ".diff", ".md", ".zip"),
        (len, ext) => {
          const out = sanitizeDisplayFileName(`${"文".repeat(len)}${ext}`, "附件", 28);
          expect(out.length).toBeLessThanOrEqual(28);
          expect(out.endsWith(ext)).toBe(true);
        },
      ),
      { seed: SEED + 39, numRuns: 50 },
    );
  });
});
