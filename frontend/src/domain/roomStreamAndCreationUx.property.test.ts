import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildReassuranceCopy,
  buildRoomStatusHeadline,
  buildStalledRecoverySummary,
  buildTemplateRecommendationMeta,
  clampComposerClearancePx,
  classifyStreamUrlScheme,
  computeChecklistProgress,
  formatCalmWaitDuration,
  formatSeatGuardMessage,
  formatStreamJumpLabel,
  hasUnsafeControlOrBidiChars,
  isSafeRuleKey,
  normalizeTemplateHouseRules,
  sanitizeRoomNameInput,
  sanitizeStreamUrl,
  stripControlAndCollapseWhitespace,
  stripRoomJargon,
  summarizeHouseRuleCounts,
  truncatePinnedSummaryText,
  type RoomStatusHeadlineKind,
} from "./roomStreamAndCreationUx";

const SEED = 213_053;
const RUNS = 80;

const checklistStatusArb = fc.constantFrom("doing" as const, "needs_review" as const, "done" as const);
const controlCharArb = fc.constantFrom("\u0000", "\u0007", "\u000b", "\u001b", "\u007f", "\u0085", "\u200e", "\u200f", "\u202a", "\u202e", "\u2066", "\u2069");
const dangerousSchemeArb = fc.constantFrom("javascript:", "JAVASCRIPT:", "data:", "vbscript:", "file:", "blob:", "ftp:", "//");
const safeHostArb = fc.stringMatching(/^[a-z][a-z0-9-]{0,12}\.(com|org|app|local)$/);
const roomStatusArb = fc.constantFrom<RoomStatusHeadlineKind>(
  "connecting",
  "enableGroup",
  "waitForGroup",
  "awaitingApproval",
  "awaitingAdd",
  "notInGroup",
  "inviteError",
  "error",
);

describe("roomStreamAndCreationUx property invariants", () => {
  it("always accepts well-formed https URLs without whitespace or control chars", () => {
    fc.assert(
      fc.property(safeHostArb, fc.stringMatching(/^[a-z0-9/_-]{0,24}$/), (host, path) => {
        const url = `https://${host}/${path}`;
        const parsed = sanitizeStreamUrl(url);
        expect(parsed).toEqual({ href: url, external: true, scheme: "https" });
        expect(classifyStreamUrlScheme(url)).toBe("https");
      }),
      { seed: SEED, numRuns: RUNS },
    );
  });

  it("always accepts well-formed http URLs", () => {
    fc.assert(
      fc.property(safeHostArb, fc.stringMatching(/^[a-z0-9/_-]{0,24}$/), (host, path) => {
        const url = `http://${host}/${path}`;
        expect(sanitizeStreamUrl(url)).toEqual({ href: url, external: true, scheme: "http" });
      }),
      { seed: SEED + 1, numRuns: RUNS },
    );
  });

  it("always blocks dangerous schemes regardless of payload", () => {
    fc.assert(
      fc.property(dangerousSchemeArb, fc.string({ maxLength: 40 }), (scheme, payload) => {
        expect(sanitizeStreamUrl(`${scheme}${payload}`)).toBeNull();
        expect(classifyStreamUrlScheme(`${scheme}${payload}`)).toBe("blocked");
      }),
      { seed: SEED + 2, numRuns: RUNS },
    );
  });

  it("always blocks URLs containing any control or bidi override character", () => {
    fc.assert(
      fc.property(safeHostArb, controlCharArb, fc.stringMatching(/^[a-z0-9]{0,12}$/), (host, ctrl, suffix) => {
        expect(sanitizeStreamUrl(`https://${host}/${ctrl}${suffix}`)).toBeNull();
      }),
      { seed: SEED + 3, numRuns: RUNS },
    );
  });

  it("always blocks URLs containing backslashes", () => {
    fc.assert(
      fc.property(safeHostArb, fc.stringMatching(/^[a-z0-9]{0,10}$/), (host, part) => {
        expect(sanitizeStreamUrl(`https://${host}\\${part}`)).toBeNull();
      }),
      { seed: SEED + 4, numRuns: RUNS },
    );
  });

  it("always accepts valid mailto addresses", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-z0-9._+-]{1,12}$/),
        safeHostArb,
        (local, host) => {
          const url = `mailto:${local}@${host}`;
          const parsed = sanitizeStreamUrl(url);
          expect(parsed?.scheme).toBe("mailto");
          expect(parsed?.external).toBe(false);
        },
      ),
      { seed: SEED + 5, numRuns: RUNS },
    );
  });

  it("stripControlAndCollapseWhitespace is idempotent and leaves zero control/bidi chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), (raw) => {
        const once = stripControlAndCollapseWhitespace(raw);
        const twice = stripControlAndCollapseWhitespace(once);
        expect(twice).toBe(once);
        expect(hasUnsafeControlOrBidiChars(once)).toBe(false);
        expect(once).not.toMatch(/ {2,}/u);
        expect(once).toBe(once.trim());
      }),
      { seed: SEED + 6, numRuns: RUNS },
    );
  });

  it("truncatePinnedSummaryText never exceeds maxChars+1 code points and preserves no control chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 120 }), fc.integer({ min: 1, max: 60 }), (raw, limit) => {
        const out = truncatePinnedSummaryText(raw, limit);
        expect([...out].length).toBeLessThanOrEqual(limit + 1);
        expect(hasUnsafeControlOrBidiChars(out)).toBe(false);
      }),
      { seed: SEED + 7, numRuns: RUNS },
    );
  });

  it("truncatePinnedSummaryText is idempotent when applied with the same limit plus ellipsis room", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), fc.integer({ min: 2, max: 40 }), (raw, limit) => {
        const once = truncatePinnedSummaryText(raw, limit);
        expect(truncatePinnedSummaryText(once, limit + 1)).toBe(once);
      }),
      { seed: SEED + 8, numRuns: RUNS },
    );
  });

  it("stripRoomJargon never leaves standalone forbidden English engineering terms", () => {
    const jargonArb = fc.array(
      fc.constantFrom("XMTP", "MCP", "Webhook", "Hub API", "Hub", "Agent", "Agents", "scope", "scopes", "vault", "房间", "协作", "设置"),
      { minLength: 1, maxLength: 8 },
    );
    fc.assert(
      fc.property(jargonArb, (tokens) => {
        const cleaned = stripRoomJargon(tokens.join(" "));
        expect(cleaned).not.toMatch(/\b(XMTP|MCP|Webhook|Hub|Agents?|scopes?|vault)\b/iu);
        expect(hasUnsafeControlOrBidiChars(cleaned)).toBe(false);
      }),
      { seed: SEED + 9, numRuns: RUNS },
    );
  });

  it("computeChecklistProgress keeps percent bounded 0..100 and counts exact", () => {
    fc.assert(
      fc.property(fc.array(checklistStatusArb, { maxLength: 60 }), (statuses) => {
        const progress = computeChecklistProgress(statuses.map((status) => ({ status })));
        expect(progress.total).toBe(statuses.length);
        expect(progress.done + progress.review + progress.doing).toBe(statuses.length);
        expect(progress.percent).toBeGreaterThanOrEqual(0);
        expect(progress.percent).toBeLessThanOrEqual(100);
        expect(progress.isComplete).toBe(statuses.length > 0 && progress.done === statuses.length);
      }),
      { seed: SEED + 10, numRuns: RUNS },
    );
  });

  it("computeChecklistProgress is monotonic when marking one additional item done", () => {
    fc.assert(
      fc.property(fc.array(checklistStatusArb, { minLength: 1, maxLength: 40 }), (statuses) => {
        const before = computeChecklistProgress(statuses.map((status) => ({ status })));
        const idx = statuses.findIndex((s) => s !== "done");
        if (idx === -1) return;
        const nextStatuses = statuses.map((s, i) => (i === idx ? "done" as const : s));
        const after = computeChecklistProgress(nextStatuses.map((status) => ({ status })));
        expect(after.done).toBe(before.done + 1);
        expect(after.percent).toBeGreaterThanOrEqual(before.percent);
      }),
      { seed: SEED + 11, numRuns: RUNS },
    );
  });

  it("formatStreamJumpLabel never produces negative numbers or NaN", () => {
    fc.assert(
      fc.property(fc.double({ min: -500, max: 500 }), fc.double({ min: -500, max: 500 }), (unread, decisions) => {
        const label = formatStreamJumpLabel(unread, decisions);
        expect(label).not.toMatch(/NaN|Infinity|-\d/u);
        expect(label.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 12, numRuns: RUNS },
    );
  });

  it("formatCalmWaitDuration never emits NaN, negative values, or raw milliseconds", () => {
    fc.assert(
      fc.property(fc.double({ min: -100_000, max: 100_000_000 }), (ms) => {
        const label = formatCalmWaitDuration(ms);
        expect(label).not.toMatch(/NaN|Infinity|-|ms/u);
        expect(label.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 13, numRuns: RUNS },
    );
  });

  it("buildStalledRecoverySummary always assigns a valid severity and calm next hint", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -10_000, max: 2_000_000 }),
        fc.option(fc.string({ maxLength: 60 }), { nil: null }),
        fc.boolean(),
        (ms, hint, hasError) => {
          const summary = buildStalledRecoverySummary(ms, hint, hasError);
          expect(["brief", "moderate", "extended"]).toContain(summary.severity);
          expect(summary.reassurance.length).toBeGreaterThan(0);
          expect(summary.nextHint.length).toBeGreaterThan(0);
          expect(hasUnsafeControlOrBidiChars(summary.nextHint)).toBe(false);
        },
      ),
      { seed: SEED + 14, numRuns: RUNS },
    );
  });

  it("formatSeatGuardMessage deduplicates repeated assistant names and strips jargon", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom("小明", "Agent甲", "XMTP乙", "阿澈", "   "), { maxLength: 10 }),
        fc.integer({ min: -5, max: 20 }),
        (names, limit) => {
          const copy = formatSeatGuardMessage(names, limit);
          const parts = copy.namesText ? copy.namesText.split("、") : [];
          expect(new Set(parts).size).toBe(parts.length);
          expect(copy.namesText).not.toMatch(/\b(XMTP|Agent)\b/iu);
          expect(copy.headline).toContain("已自动暂停发言");
        },
      ),
      { seed: SEED + 15, numRuns: RUNS },
    );
  });

  it("buildReassuranceCopy never exposes hex fingerprints or protocol errors", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.integer({ min: -10, max: 50 }), fc.option(fc.string({ maxLength: 24 }), { nil: null }), (ready, count, checked) => {
        const copy = buildReassuranceCopy(ready, count, checked);
        expect(copy.statusNote.length).toBeGreaterThan(0);
        expect(copy.statusNote).not.toMatch(/0x|XMTP|hex|NaN/iu);
      }),
      { seed: SEED + 16, numRuns: RUNS },
    );
  });

  it("buildRoomStatusHeadline always returns non-empty plain Chinese for every variant", () => {
    fc.assert(
      fc.property(roomStatusArb, fc.boolean(), fc.boolean(), fc.boolean(), (kind, binding, isOwner, bindFailed) => {
        const headline = buildRoomStatusHeadline(kind, { binding, isOwner, bindFailed });
        expect(headline.length).toBeGreaterThan(0);
        expect(headline).not.toMatch(/XMTP|MCP|Webhook|0x|undefined|null/iu);
      }),
      { seed: SEED + 17, numRuns: RUNS },
    );
  });

  it("clampComposerClearancePx is monotonic and strictly zero for non-positive heights", () => {
    fc.assert(
      fc.property(fc.integer({ min: -100, max: 1000 }), fc.integer({ min: -20, max: 40 }), (h, gap) => {
        const value = clampComposerClearancePx(h, gap);
        expect(Number.isInteger(value)).toBe(true);
        if (h <= 0) {
          expect(value).toBe(0);
        } else {
          expect(value).toBeGreaterThanOrEqual(h);
          expect(clampComposerClearancePx(h + 1, gap)).toBeGreaterThanOrEqual(value);
        }
      }),
      { seed: SEED + 18, numRuns: RUNS },
    );
  });

  it("sanitizeRoomNameInput is idempotent, bounded, and strips all control/bidi chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 160 }), fc.integer({ min: 1, max: 80 }), (raw, maxLen) => {
        const once = sanitizeRoomNameInput(raw, maxLen);
        expect(sanitizeRoomNameInput(once, maxLen)).toBe(once);
        expect([...once].length).toBeLessThanOrEqual(maxLen);
        expect(hasUnsafeControlOrBidiChars(once)).toBe(false);
      }),
      { seed: SEED + 19, numRuns: RUNS },
    );
  });

  it("normalizeTemplateHouseRules never accepts prototype-pollution keys or invalid decisions", () => {
    const keyArb = fc.constantFrom(
      "__proto__",
      "constructor",
      "prototype",
      "calendar.free_busy",
      "gmail.send",
      "task.run",
      "bad key",
      "a\u0000b",
      "",
    );
    const valArb = fc.constantFrom("ask", "cannot", "allow", "admin", "");
    fc.assert(
      fc.property(
        fc.array(fc.tuple(keyArb, valArb), { maxLength: 12 }),
        fc.array(fc.string({ maxLength: 40 }), { maxLength: 8 }),
        (pairs, notes) => {
          const scopes = Object.create(null) as Record<string, string>;
          for (const [k, v] of pairs) scopes[k] = v;
          const res = normalizeTemplateHouseRules(scopes, notes);
          for (const [k, v] of Object.entries(res.scopes)) {
            expect(isSafeRuleKey(k)).toBe(true);
            expect(["ask", "cannot"]).toContain(v);
          }
          expect(Object.prototype.hasOwnProperty.call(res.scopes, "__proto__")).toBe(false);
          expect(Object.prototype.hasOwnProperty.call(res.scopes, "constructor")).toBe(false);
          expect(Object.prototype.hasOwnProperty.call(res.scopes, "prototype")).toBe(false);
          expect(new Set(res.notes).size).toBe(res.notes.length);
          for (const note of res.notes) expect(hasUnsafeControlOrBidiChars(note)).toBe(false);
        },
      ),
      { seed: SEED + 20, numRuns: RUNS },
    );
  });

  it("buildTemplateRecommendationMeta and summarizeHouseRuleCounts stay total and jargon-free", () => {
    fc.assert(
      fc.property(
        fc.option(
          fc.record({
            key: fc.string({ maxLength: 24 }),
            name: fc.string({ maxLength: 24 }),
          }),
          { nil: null },
        ),
        fc.array(fc.tuple(fc.string({ maxLength: 16 }), fc.constantFrom("ask", "cannot", "other")), { maxLength: 20 }),
        (template, entries) => {
          const meta = buildTemplateRecommendationMeta(template);
          expect(meta.tag.length).toBeGreaterThan(0);
          expect(meta.audienceHint.length).toBeGreaterThan(0);
          const counts = summarizeHouseRuleCounts(entries);
          expect(counts.total).toBe(counts.ask + counts.cannot);
          expect(counts.riskSummary.length).toBeGreaterThan(0);
        },
      ),
      { seed: SEED + 21, numRuns: RUNS },
    );
  });

  it("isSafeRuleKey rejects every prototype key across casing and padding", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("__proto__", "constructor", "prototype", "__PROTO__", "Constructor", "PROTOTYPE"),
        fc.stringMatching(/^[ \t]{0,3}$/),
        fc.stringMatching(/^[ \t]{0,3}$/),
        (key, pre, post) => {
          expect(isSafeRuleKey(`${pre}${key}${post}`)).toBe(false);
        },
      ),
      { seed: SEED + 22, numRuns: RUNS },
    );
  });

  it("sanitizeStreamUrl rejects every URL with internal ASCII whitespace", () => {
    fc.assert(
      fc.property(
        safeHostArb,
        fc.constantFrom(" ", "\t", "\n", "\r"),
        fc.stringMatching(/^[a-z0-9]{1,8}$/),
        (host, ws, tail) => {
          expect(sanitizeStreamUrl(`https://${host}/a${ws}${tail}`)).toBeNull();
        },
      ),
      { seed: SEED + 23, numRuns: RUNS },
    );
  });

  it("formatStreamJumpLabel strictly embeds unread and decision counts when positive", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 99 }), fc.integer({ min: 1, max: 99 }), (unread, decisions) => {
        const label = formatStreamJumpLabel(unread, decisions);
        expect(label).toContain(`${unread} 条新消息`);
        expect(label).toContain(`${decisions} 件等你拍板`);
      }),
      { seed: SEED + 24, numRuns: RUNS },
    );
  });

  it("truncatePinnedSummaryText never leaves a dangling lone surrogate on emoji strings", () => {
    const emojiArb = fc.array(fc.constantFrom("😀", "🎉", "🚀", "🔥", "中", "文", "A", " "), { minLength: 1, maxLength: 30 });
    fc.assert(
      fc.property(emojiArb, fc.integer({ min: 1, max: 20 }), (parts, limit) => {
        const out = truncatePinnedSummaryText(parts.join(""), limit);
        expect(out).not.toMatch(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/u);
      }),
      { seed: SEED + 25, numRuns: RUNS },
    );
  });
});
