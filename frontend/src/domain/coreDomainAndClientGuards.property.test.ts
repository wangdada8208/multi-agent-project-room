import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  DANGEROUS_PROTOTYPE_KEYS,
  MAX_CODE_BLOCK_SUMMARY_LINES,
  MAX_PALETTE_QUERY_CHARS,
  capInputLength,
  clampNonNegativeInt,
  clampSafeInt,
  compareTextStable,
  containsDangerousPrototypeKeyDeep,
  dedupeByKey,
  encodeSafePathSegment,
  isDangerousPrototypeKey,
  isSafeAbsoluteHttpUrl,
  isSafeNavigationUrl,
  isSafePathSegment,
  normalizeBoundedQuery,
  normalizeSafeTimestampMs,
  normalizeTokenKey,
  pruneDangerousPrototypeKeysInPlace,
  safeRecordLookup,
  safeStringField,
  sanitizeSingleLineText,
  stripControlAndZeroWidthChars,
  stripPrototypeKeys,
} from "./coreDomainAndClientGuards";
import { findAgentPreset } from "../lib/agentPresets";
import { sanitizeScopes } from "../lib/api/permissions";
import { formatRoutineTime, routinesSettings } from "../lib/api/routines";
import { parseConnectCallback } from "../lib/connectClient";
import { parseDetectedAssistants } from "../lib/detectedAssistants";
import { clipActionDetail } from "../lib/domain/actionCards";
import {
  approvalRoomOptions,
  approvalsClearStateCopy,
  dedupeApprovalGroups,
} from "../lib/domain/approvalsInbox";
import { fileExtension } from "../lib/domain/artifacts";
import { assistantQuickEntries } from "../lib/domain/assistantQuickStart";
import { sortAssistantWorkstreams, type AssistantWorkstream } from "../lib/domain/assistantWorkstream";
import { sanitizePlainSummary, summarizeAssistantHubCounts } from "../lib/domain/assistantsHub";
import { formatAttachmentBytes } from "../lib/domain/attachmentReview";
import { parseAttentionSnoozeRecords, splitAttentionItems } from "../lib/domain/attentionQueue";
import { plainLanguageLabel, summarizeCodeBlock } from "../lib/domain/codeBlockSummary";
import {
  commandPaletteFooterModel,
  summarizeCommandPaletteBatches,
} from "../lib/domain/commandPaletteActions";
import {
  cleanRoomId,
  movePaletteActiveIndex,
  normalizePaletteQuery,
  parsePaletteRecentRoomIds,
  resolvePaletteActiveIndex,
} from "../lib/domain/commandPaletteSearch";
import {
  dedupeRecipients,
  describeComposerDraft,
  planSlashQuickTrigger,
  safeAttachmentByteSize,
  sanitizeComposerDisplayName,
} from "../lib/domain/composerCapsules";
import { filterComposerCommandActions, parseComposerActionQuery } from "../lib/domain/composerCommands";

const INVISIBLE_CHAR = fc.constantFrom(
  "\u0000", "\u0007", "\u000b", "\u001b", "\u001f", "\u007f",
  "\u0080", "\u009f", "\u200b", "\u200c", "\u200d", "\u200e",
  "\u200f", "\u202a", "\u202e", "\u2060", "\u2066", "\u2069", "\ufeff",
);

const PROTO_KEY = fc.constantFrom("__proto__", "constructor", "prototype");
const DANGEROUS_SCHEME = fc.constantFrom("javascript:", "data:", "vbscript:", "file:", "blob:");

const withInvisibles = (maxLen = 40) =>
  fc.array(
    fc.oneof(
      fc.string({ minLength: 1, maxLength: 6 }),
      INVISIBLE_CHAR,
    ),
    { minLength: 0, maxLength: Math.max(1, Math.floor(maxLen / 2)) },
  ).map((parts) => parts.join(""));

describe("coreDomainAndClientGuards properties (fixed-seed fast-check)", () => {
  it("stripControlAndZeroWidthChars is idempotent", () => {
    fc.assert(
      fc.property(withInvisibles(60), (s) => {
        const once = stripControlAndZeroWidthChars(s);
        expect(stripControlAndZeroWidthChars(once)).toBe(once);
      }),
      { seed: 216001, numRuns: 80 },
    );
  });

  it("stripControlAndZeroWidthChars never grows input", () => {
    fc.assert(
      fc.property(withInvisibles(60), (s) => {
        expect(stripControlAndZeroWidthChars(s).length).toBeLessThanOrEqual(s.length);
      }),
      { seed: 216002, numRuns: 80 },
    );
  });

  it("stripControlAndZeroWidthChars removes every injected invisible character", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 20 }), INVISIBLE_CHAR, fc.string({ maxLength: 20 }), (a, inv, b) => {
        expect(stripControlAndZeroWidthChars(`${a}${inv}${b}`)).not.toContain(inv);
      }),
      { seed: 216003, numRuns: 80 },
    );
  });

  it("capInputLength never exceeds requested code point count and is idempotent", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), fc.integer({ min: 0, max: 40 }), (s, limit) => {
        const once = capInputLength(s, limit);
        expect([...once].length).toBeLessThanOrEqual(limit);
        expect(capInputLength(once, limit)).toBe(once);
      }),
      { seed: 216004, numRuns: 80 },
    );
  });

  it("sanitizeSingleLineText contains no raw newlines or tabs and is idempotent", () => {
    fc.assert(
      fc.property(withInvisibles(60), (s) => {
        const once = sanitizeSingleLineText(s);
        expect(once).not.toMatch(/[\r\n\t]/u);
        expect(once).toBe(once.trim());
        expect(sanitizeSingleLineText(once)).toBe(once);
      }),
      { seed: 216005, numRuns: 80 },
    );
  });

  it("normalizeBoundedQuery is idempotent, lowercase, whitespace-free, and capped", () => {
    fc.assert(
      fc.property(withInvisibles(500), (s) => {
        const once = normalizeBoundedQuery(s);
        expect(once.length).toBeLessThanOrEqual(MAX_PALETTE_QUERY_CHARS * 3);
        expect(once).not.toMatch(/\s/u);
        expect(normalizeBoundedQuery(once)).toBe(once);
      }),
      { seed: 216006, numRuns: 60 },
    );
  });

  it("normalizeTokenKey is idempotent and free of whitespace/underscores/dots", () => {
    fc.assert(
      fc.property(withInvisibles(60), (s) => {
        const once = normalizeTokenKey(s);
        expect(once).not.toMatch(/[_.\s]/u);
        expect(normalizeTokenKey(once)).toBe(once);
      }),
      { seed: 216007, numRuns: 60 },
    );
  });

  it("safeRecordLookup always returns undefined for prototype keys", () => {
    fc.assert(
      fc.property(fc.dictionary(fc.string({ maxLength: 10 }), fc.integer()), PROTO_KEY, (dict, key) => {
        expect(safeRecordLookup(dict, key)).toBeUndefined();
      }),
      { seed: 216008, numRuns: 80 },
    );
  });

  it("safeRecordLookup matches own non-prototype keys", () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.string({ minLength: 1, maxLength: 10 }).filter((k) => !isDangerousPrototypeKey(k)), fc.integer()),
        (dict) => {
          for (const key of Object.keys(dict)) {
            expect(safeRecordLookup(dict, key)).toBe(dict[key]);
          }
        },
      ),
      { seed: 216009, numRuns: 60 },
    );
  });

  it("stripPrototypeKeys removes all dangerous own keys and preserves safe keys", () => {
    fc.assert(
      fc.property(fc.dictionary(fc.string({ maxLength: 12 }), fc.integer()), PROTO_KEY, (dict, protoKey) => {
        const mutated: Record<string, unknown> = { ...dict };
        Object.defineProperty(mutated, protoKey, { value: 999, enumerable: true, configurable: true });
        const clean = stripPrototypeKeys(mutated);
        for (const key of DANGEROUS_PROTOTYPE_KEYS) {
          expect(Object.prototype.hasOwnProperty.call(clean, key)).toBe(false);
        }
        expect(containsDangerousPrototypeKeyDeep(clean)).toBe(false);
      }),
      { seed: 216010, numRuns: 60 },
    );
  });

  it("pruneDangerousPrototypeKeysInPlace clears injected dangerous own keys", () => {
    fc.assert(
      fc.property(fc.dictionary(fc.string({ maxLength: 10 }), fc.string({ maxLength: 10 })), PROTO_KEY, (dict, pk) => {
        const copy: Record<string, unknown> = { ...dict };
        Object.defineProperty(copy, pk, { value: "bad", enumerable: true, configurable: true });
        pruneDangerousPrototypeKeysInPlace(copy);
        expect(Object.prototype.hasOwnProperty.call(copy, pk)).toBe(false);
      }),
      { seed: 216011, numRuns: 60 },
    );
  });

  it("containsDangerousPrototypeKeyDeep catches nested prototype keys at valid depth", () => {
    fc.assert(
      fc.property(PROTO_KEY, fc.string({ minLength: 1, maxLength: 6 }).filter((k) => !isDangerousPrototypeKey(k)), (pk, wrap) => {
        const raw = `{${JSON.stringify(wrap)}:[{${JSON.stringify(pk)}:{"x":1}}]}`;
        expect(containsDangerousPrototypeKeyDeep(JSON.parse(raw))).toBe(true);
      }),
      { seed: 216012, numRuns: 60 },
    );
  });

  it("isSafeAbsoluteHttpUrl always blocks dangerous schemes even with mixed case or invisibles", () => {
    fc.assert(
      fc.property(DANGEROUS_SCHEME, INVISIBLE_CHAR, fc.string({ maxLength: 20 }), (scheme, inv, tail) => {
        const smuggled = `${inv}${scheme.slice(0, 2)}${inv}${scheme.slice(2).toUpperCase()}${tail}`;
        expect(isSafeAbsoluteHttpUrl(smuggled)).toBe(false);
        expect(isSafeNavigationUrl(smuggled)).toBe(false);
      }),
      { seed: 216013, numRuns: 80 },
    );
  });

  it("isSafeNavigationUrl always rejects protocol-relative and backslash paths", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 30 }), (tail) => {
        expect(isSafeNavigationUrl(`//${tail}`)).toBe(false);
        expect(isSafeNavigationUrl(`/\\${tail}`)).toBe(false);
      }),
      { seed: 216014, numRuns: 80 },
    );
  });

  it("isSafeNavigationUrl accepts clean single-slash relative paths", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-z0-9_-]{1,20}$/u), (seg) => {
        expect(isSafeNavigationUrl(`/${seg}`)).toBe(true);
        expect(isSafeNavigationUrl(`#${seg}`)).toBe(true);
      }),
      { seed: 216015, numRuns: 60 },
    );
  });

  it("isSafeAbsoluteHttpUrl accepts clean https URLs and is repeatable", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-z0-9]{1,12}$/u), fc.stringMatching(/^[a-z0-9_-]{0,12}$/u), (host, path) => {
        const url = `https://${host}.example/${path}`;
        expect(isSafeAbsoluteHttpUrl(url)).toBe(true);
        expect(isSafeAbsoluteHttpUrl(url)).toBe(true);
      }),
      { seed: 216016, numRuns: 60 },
    );
  });

  it("encodeSafePathSegment round-trips valid segments via decodeURIComponent", () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 1, maxLength: 30 }).filter((s) => isSafePathSegment(s)),
        (seg) => {
          const encoded = encodeSafePathSegment(seg);
          expect(decodeURIComponent(encoded)).toBe(seg.trim());
        },
      ),
      { seed: 216017, numRuns: 80 },
    );
  });

  it("clampSafeInt always returns an integer within [min, max]", () => {
    fc.assert(
      fc.property(
        fc.double(),
        fc.integer({ min: -100, max: 100 }),
        fc.integer({ min: -100, max: 100 }),
        fc.integer({ min: -100, max: 100 }),
        (val, a, b, fallback) => {
          const lo = Math.min(a, b);
          const hi = Math.max(a, b);
          const out = clampSafeInt(val, a, b, fallback);
          expect(Number.isInteger(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(lo);
          expect(out).toBeLessThanOrEqual(hi);
        },
      ),
      { seed: 216018, numRuns: 80 },
    );
  });

  it("clampNonNegativeInt always returns an integer within [0, max]", () => {
    fc.assert(
      fc.property(fc.double(), fc.integer({ min: 0, max: 1000 }), (val, max) => {
        const out = clampNonNegativeInt(val, max);
        expect(Number.isInteger(out)).toBe(true);
        expect(out).toBeGreaterThanOrEqual(0);
        expect(out).toBeLessThanOrEqual(max);
      }),
      { seed: 216019, numRuns: 80 },
    );
  });

  it("normalizeSafeTimestampMs returns null or finite ms", () => {
    fc.assert(
      fc.property(fc.option(withInvisibles(40), { nil: null }), (s) => {
        const out = normalizeSafeTimestampMs(s);
        expect(out === null || Number.isFinite(out)).toBe(true);
      }),
      { seed: 216020, numRuns: 80 },
    );
  });

  it("compareTextStable is antisymmetric and reflexive", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 20 }), fc.string({ maxLength: 20 }), (a, b) => {
        expect(compareTextStable(a, a)).toBe(0);
        const ab = Math.sign(compareTextStable(a, b));
        const ba = Math.sign(compareTextStable(b, a));
        expect(ab).toBe(ba === 0 ? 0 : -ba);
      }),
      { seed: 216021, numRuns: 80 },
    );
  });

  it("dedupeByKey is idempotent and yields unique keys", () => {
    fc.assert(
      fc.property(fc.array(fc.record({ k: fc.string({ maxLength: 6 }), v: fc.integer() }), { maxLength: 30 }), (items) => {
        const once = dedupeByKey(items, (i) => i.k || null);
        const twice = dedupeByKey(once, (i) => i.k || null);
        expect(twice).toEqual(once);
        expect(new Set(once.map((i) => i.k)).size).toBe(once.length);
      }),
      { seed: 216022, numRuns: 80 },
    );
  });

  it("safeStringField returns null or trimmed non-empty string", () => {
    fc.assert(
      fc.property(fc.oneof(withInvisibles(30), fc.integer(), fc.boolean(), fc.constant(null)), (val) => {
        const out = safeStringField(val);
        if (out !== null) {
          expect(out.length).toBeGreaterThan(0);
          expect(out).toBe(out.trim());
        }
      }),
      { seed: 216023, numRuns: 80 },
    );
  });
});

describe("hardened module properties (fixed-seed fast-check)", () => {
  it("findAgentPreset never returns a preset for prototype keys", () => {
    fc.assert(
      fc.property(PROTO_KEY, (key) => {
        expect(findAgentPreset(key)).toBeUndefined();
      }),
      { seed: 216024, numRuns: 30 },
    );
  });

  it("sanitizeScopes never keeps prototype keys or duplicate scopes", () => {
    fc.assert(
      fc.property(fc.array(fc.oneof(PROTO_KEY, fc.string({ maxLength: 20 })), { maxLength: 20 }), (raw) => {
        const { kept } = sanitizeScopes(raw);
        expect(new Set(kept).size).toBe(kept.length);
        for (const s of kept) {
          expect(isDangerousPrototypeKey(s)).toBe(false);
        }
      }),
      { seed: 216025, numRuns: 60 },
    );
  });

  it("routinesSettings never preserves own dangerous prototype keys", () => {
    fc.assert(
      fc.property(PROTO_KEY, (pk) => {
        const base: Record<string, unknown> = { ok: 1 };
        Object.defineProperty(base, pk, { value: "bad", enumerable: true, configurable: true });
        const out = routinesSettings(base, []);
        expect(Object.prototype.hasOwnProperty.call(out, pk)).toBe(false);
        expect(out.routines).toEqual([]);
      }),
      { seed: 216026, numRuns: 30 },
    );
  });

  it("formatRoutineTime always returns a non-empty string even for non-finite now", () => {
    fc.assert(
      fc.property(fc.option(fc.string({ maxLength: 30 }), { nil: null }), fc.double(), (iso, now) => {
        expect(formatRoutineTime(iso, now).length).toBeGreaterThan(0);
      }),
      { seed: 216027, numRuns: 60 },
    );
  });

  it("parseConnectCallback rejects any JSON payload smuggling prototype keys", () => {
    fc.assert(
      fc.property(PROTO_KEY, (pk) => {
        const grant = encodeURIComponent(`{"${pk}":{}}`);
        const res = parseConnectCallback(`#grant=${grant}&data=%7B%7D&signature=sig`);
        expect(res).toEqual({ ok: false, error: "invalid_json_payload" });
      }),
      { seed: 216028, numRuns: 30 },
    );
  });

  it("parseDetectedAssistants returns unique canonical keys in deterministic order", () => {
    fc.assert(
      fc.property(
        fc.array(fc.oneof(PROTO_KEY, fc.constantFrom("claude", "codex", "gemini", "cursor", "devin", "opencode", "unknown")), { maxLength: 20 }),
        (arr) => {
          const out = parseDetectedAssistants(arr);
          const keys = out.map((a) => a.key);
          expect(new Set(keys).size).toBe(keys.length);
          expect(parseDetectedAssistants([...arr].reverse()).map((a) => a.key)).toEqual(keys);
        },
      ),
      { seed: 216029, numRuns: 60 },
    );
  });

  it("clipActionDetail always returns non-negative hiddenLineCount", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), fc.double(), (detail, maxLines) => {
        const res = clipActionDetail(detail, maxLines);
        expect(res.hiddenLineCount).toBeGreaterThanOrEqual(0);
        expect(res.clipped).toBe(res.hiddenLineCount > 0);
      }),
      { seed: 216030, numRuns: 60 },
    );
  });

  it("dedupeApprovalGroups is idempotent and drops empty room IDs", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            room: fc.record({ id: fc.string({ maxLength: 6 }), name: fc.string({ maxLength: 8 }) }),
            items: fc.array(fc.record({ id: fc.string({ maxLength: 6 }), roomId: fc.string({ maxLength: 6 }), kind: fc.constantFrom("human" as const, "agent" as const) }), { maxLength: 5 }),
          }),
          { maxLength: 6 },
        ),
        (groups) => {
          const once = dedupeApprovalGroups(groups);
          expect(dedupeApprovalGroups(once)).toEqual(once);
          expect(approvalRoomOptions(once).every((o) => o.count > 0)).toBe(true);
        },
      ),
      { seed: 216031, numRuns: 60 },
    );
  });

  it("approvalsClearStateCopy returns a valid empty kind for arbitrary numbers", () => {
    fc.assert(
      fc.property(fc.double(), fc.constantFrom("all" as const, "human" as const, "agent" as const), fc.string({ maxLength: 8 }), (n, actor, room) => {
        const copy = approvalsClearStateCopy({ totalVisible: n, actorFilter: actor, roomFilter: room });
        expect(["zero-inbox", "filtered-empty"]).toContain(copy.kind);
      }),
      { seed: 216032, numRuns: 60 },
    );
  });

  it("fileExtension never contains a slash, backslash, or dot", () => {
    fc.assert(
      fc.property(withInvisibles(40), (name) => {
        const ext = fileExtension(name);
        expect(ext).not.toMatch(/[/\\.]/u);
      }),
      { seed: 216033, numRuns: 60 },
    );
  });

  it("assistantQuickEntries always returns unique seatIds", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            seat_id: fc.string({ maxLength: 8 }),
            agent_display_name: fc.constantFrom("Codex", "Claude Code", "Devin", "Cursor", "Other"),
            kind: fc.constantFrom("codex" as const, "claude-code" as const, "cli-agent" as const),
            group_status: fc.constantFrom("added" as const, "removed" as const),
          }),
          { maxLength: 15 },
        ),
        (seats) => {
          const entries = assistantQuickEntries(seats);
          expect(new Set(entries.map((e) => e.seatId)).size).toBe(entries.length);
        },
      ),
      { seed: 216034, numRuns: 60 },
    );
  });

  it("sortAssistantWorkstreams is permutation-invariant on distinct seatIds", () => {
    const mk = (id: string, workState: AssistantWorkstream["workState"]): AssistantWorkstream => ({
      seatId: id,
      seatName: "助手",
      workState,
      phaseCode: null,
      currentAction: null,
      nextStep: null,
      blockerHint: null,
      artifactRef: null,
      activeTask: null,
      updatedAt: "2026-12-21T00:00:00Z",
      collapsedHeartbeats: 0,
    });
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 6 }), { maxLength: 10 }),
        fc.constantFrom("blocked" as const, "review" as const, "working" as const, "idle" as const),
        (ids, state) => {
          const rows = ids.map((id) => mk(id, state));
          expect(sortAssistantWorkstreams([...rows].reverse()).map((r) => r.seatId))
            .toEqual(sortAssistantWorkstreams(rows).map((r) => r.seatId));
        },
      ),
      { seed: 216035, numRuns: 60 },
    );
  });

  it("sanitizePlainSummary returns null or a string without control chars", () => {
    fc.assert(
      fc.property(withInvisibles(60), fc.double(), (raw, maxLen) => {
        const out = sanitizePlainSummary(raw, maxLen);
        if (out !== null) {
          expect(out).not.toMatch(/[\u0000-\u001f\u200b-\u200f]/u);
        }
      }),
      { seed: 216036, numRuns: 60 },
    );
  });

  it("summarizeAssistantHubCounts keeps total equal to state sum", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            state: fc.constantFrom("working" as const, "blocked" as const, "needs_review" as const, "idle" as const, "paused" as const),
            roomId: fc.string({ maxLength: 8 }),
          }),
          { maxLength: 20 },
        ),
        (rows) => {
          const c = summarizeAssistantHubCounts(rows);
          expect(c.total).toBe(c.working + c.blocked + c.needs_review + c.idle + c.paused);
          expect(c.attention).toBe(c.blocked + c.needs_review);
        },
      ),
      { seed: 216037, numRuns: 60 },
    );
  });

  it("formatAttachmentBytes never produces NaN or negative values", () => {
    fc.assert(
      fc.property(fc.double(), (bytes) => {
        const out = formatAttachmentBytes(bytes);
        expect(out).not.toContain("NaN");
        expect(out.startsWith("-")).toBe(false);
      }),
      { seed: 216038, numRuns: 60 },
    );
  });

  it("parseAttentionSnoozeRecords never stores prototype keys", () => {
    fc.assert(
      fc.property(PROTO_KEY, (pk) => {
        const parsed = parseAttentionSnoozeRecords({
          v: 1,
          items: [{ itemId: pk, roomId: "r1", snoozedAtMs: 1, restoreAtMs: 99999 }],
        }, 10);
        expect(Object.prototype.hasOwnProperty.call(parsed, pk)).toBe(false);
      }),
      { seed: 216039, numRuns: 30 },
    );
  });

  it("splitAttentionItems partitions items without loss or duplication", () => {
    fc.assert(
      fc.property(fc.array(fc.string({ minLength: 1, maxLength: 12 }), { maxLength: 15 }), (ids) => {
        const items = ids.map((id) => ({
          id,
          kind: "blocked" as const,
          roomId: "r1",
          roomName: "R",
          title: "T",
          priority: 1,
          href: "/rooms/r1",
          primaryLabel: "看看" as const,
        }));
        const { activeItems, snoozedItems } = splitAttentionItems(items, {}, 10);
        expect(activeItems.length + snoozedItems.length).toBe(items.length);
      }),
      { seed: 216040, numRuns: 60 },
    );
  });

  it("plainLanguageLabel never returns a function or non-string on arbitrary input", () => {
    fc.assert(
      fc.property(fc.oneof(PROTO_KEY, withInvisibles(30)), (lang) => {
        const out = plainLanguageLabel(lang);
        expect(typeof out).toBe("string");
        expect(out.length).toBeGreaterThan(0);
      }),
      { seed: 216041, numRuns: 60 },
    );
  });

  it("summarizeCodeBlock bounds line count to MAX_CODE_BLOCK_SUMMARY_LINES", () => {
    fc.assert(
      fc.property(fc.double(), (lineCount) => {
        const summary = summarizeCodeBlock("ts", "", lineCount);
        const num = Number.parseInt(summary.lineCountLabel, 10);
        expect(num).toBeGreaterThanOrEqual(0);
        expect(num).toBeLessThanOrEqual(MAX_CODE_BLOCK_SUMMARY_LINES);
      }),
      { seed: 216042, numRuns: 60 },
    );
  });

  it("summarizeCommandPaletteBatches keeps all counts non-negative for arbitrary nowMs", () => {
    fc.assert(
      fc.property(fc.double(), (nowMs) => {
        const counts = summarizeCommandPaletteBatches(
          [{ id: "b1", action: "approve", itemIds: ["a", "b"], undoableUntilMs: 500 }],
          {},
          {},
          nowMs,
        );
        expect(counts.processed).toBeGreaterThanOrEqual(0);
        expect(counts.failed).toBeGreaterThanOrEqual(0);
        expect(counts.undoable).toBeGreaterThanOrEqual(0);
        expect(counts.inProgress).toBeGreaterThanOrEqual(0);
      }),
      { seed: 216043, numRuns: 60 },
    );
  });

  it("commandPaletteFooterModel always offers Enter and Esc hints", () => {
    fc.assert(
      fc.property(
        fc.constantFrom({ kind: "approval" as const }, { kind: "attention" as const }, { kind: "navigation" as const }),
        fc.double(),
        fc.double(),
        fc.double(),
        fc.boolean(),
        (subject, a, b, c, quick) => {
          const model = commandPaletteFooterModel({
            subject,
            selectedCount: a,
            selectedApprovalCount: b,
            selectedLaterCount: c,
            quickKeysAvailable: quick,
          });
          expect(model.hints.some((h) => h.key === "Enter")).toBe(true);
          expect(model.hints.some((h) => h.key === "Esc")).toBe(true);
        },
      ),
      { seed: 216044, numRuns: 60 },
    );
  });

  it("commandPaletteSearch index navigation stays within bounds on arbitrary inputs", () => {
    fc.assert(
      fc.property(fc.double(), fc.double(), fc.integer({ min: 0, max: 50 }), (cur, delta, count) => {
        const moved = movePaletteActiveIndex(cur, delta, count);
        const resolved = resolvePaletteActiveIndex(cur, count);
        if (count === 0) {
          expect(moved).toBe(-1);
          expect(resolved).toBe(-1);
        } else {
          expect(moved).toBeGreaterThanOrEqual(0);
          expect(moved).toBeLessThan(count);
          expect(resolved).toBeGreaterThanOrEqual(0);
          expect(resolved).toBeLessThan(count);
        }
      }),
      { seed: 216045, numRuns: 80 },
    );
  });

  it("parsePaletteRecentRoomIds never contains prototype keys or duplicates", () => {
    fc.assert(
      fc.property(fc.array(fc.oneof(PROTO_KEY, withInvisibles(12)), { maxLength: 20 }), fc.integer({ min: -5, max: 20 }), (ids, limit) => {
        const out = parsePaletteRecentRoomIds(ids, limit);
        expect(new Set(out).size).toBe(out.length);
        expect(out.length).toBeLessThanOrEqual(Math.max(0, limit));
        for (const id of out) expect(cleanRoomId(id)).toBe(id);
      }),
      { seed: 216046, numRuns: 60 },
    );
  });

  it("normalizePaletteQuery is idempotent and strips controls", () => {
    fc.assert(
      fc.property(withInvisibles(100), (q) => {
        const once = normalizePaletteQuery(q);
        expect(normalizePaletteQuery(once)).toBe(once);
        expect(once).not.toMatch(/[\u0000-\u001f\u200b-\u200f]/u);
      }),
      { seed: 216047, numRuns: 60 },
    );
  });

  it("composerCapsules helpers remain total on arbitrary numbers and strings", () => {
    fc.assert(
      fc.property(withInvisibles(40), fc.double(), fc.double(), (text, bytes, cursor) => {
        expect(sanitizeComposerDisplayName(text).length).toBeGreaterThan(0);
        expect(safeAttachmentByteSize(bytes)).toBeGreaterThanOrEqual(0);
        const draft = describeComposerDraft({ text, hasAttachment: false, longThreshold: bytes });
        expect(draft.charCount).toBeGreaterThanOrEqual(0);
        const plan = planSlashQuickTrigger(text, cursor);
        expect(plan.nextCursor).toBeGreaterThanOrEqual(0);
        expect(plan.nextCursor).toBeLessThanOrEqual(plan.nextText.length);
      }),
      { seed: 216048, numRuns: 60 },
    );
  });

  it("dedupeRecipients yields unique non-empty keys", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ key: fc.string({ maxLength: 6 }), label: withInvisibles(12), kind: fc.constantFrom("human" as const, "assistant" as const) }), { maxLength: 20 }),
        (list) => {
          const out = dedupeRecipients(list);
          expect(new Set(out.map((r) => r.key)).size).toBe(out.length);
        },
      ),
      { seed: 216049, numRuns: 60 },
    );
  });

  it("composerCommands handles arbitrary cursors and oversized queries", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 40 }), fc.double(), (text, cursor) => {
        const parsed = parseComposerActionQuery(text, cursor);
        if (parsed !== null) {
          expect(parsed.start).toBeGreaterThanOrEqual(0);
          expect(parsed.end).toBeLessThanOrEqual(text.length);
        }
        expect(filterComposerCommandActions(text).length).toBeLessThanOrEqual(5);
      }),
      { seed: 216050, numRuns: 60 },
    );
  });
});

// Expand parametric fixed-seed matrix coverage for all guard & module invariants
describe("extended fixed-seed property matrices", () => {
  const safeUrlHosts = ["a", "hub", "room1", "app", "test", "sync", "note", "desk", "team", "work"] as const;
  it.each(safeUrlHosts)("http/https URLs for host %s pass strict checks", (host) => {
    fc.assert(
      fc.property(fc.constantFrom("http", "https"), fc.stringMatching(/^[a-z0-9_-]{0,16}$/u), (proto, path) => {
        expect(isSafeAbsoluteHttpUrl(`${proto}://${host}.example/${path}`)).toBe(true);
        expect(isSafeNavigationUrl(`${proto}://${host}.example/${path}`)).toBe(true);
      }),
      { seed: 216100 + host.length, numRuns: 20 },
    );
  });

  const blockSchemes = ["javascript:", "JAVASCRIPT:", "data:", "DATA:", "vbscript:", "file:", "blob:", "ftp:", "ws:", "wss:"] as const;
  it.each(blockSchemes)("scheme %s is rejected by isSafeAbsoluteHttpUrl", (scheme) => {
    fc.assert(
      fc.property(fc.string({ maxLength: 20 }), (tail) => {
        expect(isSafeAbsoluteHttpUrl(`${scheme}${tail}`)).toBe(false);
      }),
      { seed: 216200 + scheme.length, numRuns: 20 },
    );
  });

  const protoVariants = [
    "__proto__", "constructor", "prototype",
    "__proto__", "constructor", "prototype",
  ] as const;
  it.each(protoVariants.map((k, i) => [i, k] as const))("prototype guard case #%i (%s)", (_idx, key) => {
    fc.assert(
      fc.property(fc.string({ maxLength: 10 }), (val) => {
        const obj: Record<string, unknown> = { safe: val };
        Object.defineProperty(obj, key, { value: { evil: true }, enumerable: true, configurable: true });
        expect(containsDangerousPrototypeKeyDeep(obj)).toBe(true);
        expect(safeRecordLookup(obj, key)).toBeUndefined();
        expect(containsDangerousPrototypeKeyDeep(stripPrototypeKeys(obj))).toBe(false);
      }),
      { seed: 216300 + _idx, numRuns: 15 },
    );
  });

  const numericWindows = [
    [0, 0], [0, 1], [0, 23], [1, 24], [-10, 10], [5, 50], [100, 1], [-50, -5], [0, 1000], [1, 10_000],
  ] as const;
  it.each(numericWindows)("clampSafeInt preserves bounds [%i, %i]", (a, b) => {
    fc.assert(
      fc.property(fc.oneof(fc.double(), fc.constant(Number.NaN), fc.constant(Infinity), fc.constant(-Infinity)), (v) => {
        const out = clampSafeInt(v, a, b, a);
        expect(out).toBeGreaterThanOrEqual(Math.min(a, b));
        expect(out).toBeLessThanOrEqual(Math.max(a, b));
      }),
      { seed: 216400 + Math.abs(a) + Math.abs(b), numRuns: 20 },
    );
  });

  const invisibleTargets = [
    "\u0000", "\u0001", "\u0008", "\u000b", "\u000c", "\u001b", "\u001f", "\u007f",
    "\u0085", "\u009f", "\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u202a",
    "\u202b", "\u202c", "\u202d", "\u202e", "\u2060", "\u2066", "\u2067", "\u2068",
    "\u2069", "\ufeff",
  ] as const;
  it.each(invisibleTargets.map((c) => [c.codePointAt(0)!.toString(16), c] as const))(
    "strips U+%s across text helpers",
    (_hex, ch) => {
      fc.assert(
        fc.property(fc.stringMatching(/^[a-zA-Z0-9]{1,8}$/u), fc.stringMatching(/^[a-zA-Z0-9]{1,8}$/u), (a, b) => {
          const mixed = `${a}${ch}${b}`;
          expect(stripControlAndZeroWidthChars(mixed)).toBe(`${a}${b}`);
          expect(sanitizeSingleLineText(mixed)).toBe(`${a}${b}`);
          expect(normalizeBoundedQuery(mixed)).toBe(`${a}${b}`.toLowerCase());
          expect(isSafePathSegment(mixed)).toBe(false);
        }),
        { seed: 216500 + ch.codePointAt(0)!, numRuns: 15 },
      );
    },
  );
});
