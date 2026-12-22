import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  canStartPrefetch,
  clampMaxExcerptLength,
  clampRoundedMs,
  clampUnitRatio,
  computeSafeTextMatchRanges,
  dedupeNormalizedAddresses,
  isAllowedBucketSize,
  isAllowedRevocationStatus,
  isPlainRecord,
  isPrefetchableRoute,
  isPrototypePollutionKey,
  isSafeAttachmentFileName,
  isSafeAttachmentId,
  isSafeMimeType,
  isSafeNonNegativeInt,
  isSafePrewarmNetworkType,
  isSlowEffectiveNetworkType,
  isTabAllowedInRoom,
  isValidBase64UrlToken,
  isValidDraftRecordVersion,
  isValidEthAddressFormat,
  isValidGroupId,
  isValidHexPrefixed,
  isValidIdempotencyKey,
  isValidInboxId,
  isValidIsoTimestamp,
  isValidMonotonicDeadline,
  isValidPbkdf2Iterations,
  isValidPrivateKeyHex,
  isValidRemoteMcpScopeValue,
  isValidRemoteMcpUrl,
  isValidRoomStorageKey,
  isValidRoomTabId,
  isValidSeatWorkStateValue,
  isValidSessionGenerationToken,
  isValidSha256Hex,
  isValidTemplateKey,
  isValidUnlockProgressStage,
  isWithinUtf8ByteLimit,
  MAX_PBKDF2_ITERATIONS,
  MAX_PREFETCH_CACHE_SIZE,
  MAX_WAITING_DRAFT_CHARS,
  normalizeAgentCatalogKey,
  normalizeEthAddress,
  normalizeInboxId,
  normalizeNonEmptyId,
  normalizeSearchQuery,
  normalizeWaitingDraftKey,
  parseThemePreferenceValue,
  parseXmtpEnvValue,
  redactRemoteMcpSecrets,
  remainingDeadlineMs,
  resolveTrustTierFromKind,
  safeOwnValue,
  sanitizeWaitingDraftText,
  stripControlChars,
  utf8ByteLength,
} from "./xmtpE2eeAndSeatSyncGuards";
import { buildInboxAddressMap } from "../lib/roomIdentity";
import { excerptAroundMatch, splitTextMatches } from "../lib/textHighlight";
import { searchXmtpHistory } from "../lib/xmtpSearch";
import {
  ethAddress,
  isoDate,
  printableUnicodeText,
  PROPERTY_RUNS,
  propertySeed,
  unicodeText,
} from "../__properties__/propertyTestUtils";

const encoder = new TextEncoder();
const regexMetaNoise = fc.string({
  unit: fc.constantFrom(".", "*", "+", "?", "^", "$", "{", "}", "(", ")", "|", "[", "]", "\\", "a", "A", "中", " "),
  minLength: 0,
  maxLength: 18,
});
const protoNoise = fc.oneof(
  fc.constantFrom("__proto__", "constructor", "prototype", "toString", "valueOf", "hasOwnProperty"),
  printableUnicodeText(0, 24),
);
const anyText = fc.oneof(printableUnicodeText(0, 60), unicodeText(0, 60));

describe("xmtpE2eeAndSeatSyncGuards — fixed-seed fast-check properties", () => {
  it("utf8ByteLength matches TextEncoder for arbitrary unicode/binary strings", () => {
    fc.assert(
      fc.property(anyText, (text) => {
        expect(utf8ByteLength(text)).toBe(encoder.encode(text).byteLength);
      }),
      { seed: propertySeed(21801), numRuns: PROPERTY_RUNS },
    );
  });

  it("utf8ByteLength matches TextEncoder for grapheme clusters", () => {
    fc.assert(
      fc.property(fc.string({ unit: "grapheme", minLength: 0, maxLength: 40 }), (text) => {
        expect(utf8ByteLength(text)).toBe(encoder.encode(text).byteLength);
      }),
      { seed: propertySeed(21802), numRuns: PROPERTY_RUNS },
    );
  });

  it("isWithinUtf8ByteLimit agrees with utf8ByteLength <= maxBytes", () => {
    fc.assert(
      fc.property(anyText, fc.integer({ min: 0, max: 300 }), (text, maxBytes) => {
        expect(isWithinUtf8ByteLimit(text, maxBytes)).toBe(utf8ByteLength(text) <= maxBytes);
      }),
      { seed: propertySeed(21803), numRuns: PROPERTY_RUNS },
    );
  });

  it("isWithinUtf8ByteLimit rejects negative byte limits", () => {
    fc.assert(
      fc.property(anyText, fc.integer({ min: -1000, max: -1 }), (text, maxBytes) => {
        expect(isWithinUtf8ByteLimit(text, maxBytes)).toBe(false);
      }),
      { seed: propertySeed(21804), numRuns: PROPERTY_RUNS },
    );
  });

  it("stripControlChars is idempotent with newlines preserved", () => {
    fc.assert(
      fc.property(anyText, (text) => {
        const once = stripControlChars(text, true);
        expect(stripControlChars(once, true)).toBe(once);
        expect(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/u.test(once)).toBe(false);
      }),
      { seed: propertySeed(21805), numRuns: PROPERTY_RUNS },
    );
  });

  it("stripControlChars is idempotent with all control chars stripped", () => {
    fc.assert(
      fc.property(anyText, (text) => {
        const once = stripControlChars(text, false);
        expect(stripControlChars(once, false)).toBe(once);
        expect(/[\u0000-\u001F\u007F]/u.test(once)).toBe(false);
      }),
      { seed: propertySeed(21806), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeNonEmptyId is idempotent and never returns prototype keys", () => {
    fc.assert(
      fc.property(protoNoise, fc.integer({ min: 1, max: 160 }), (raw, maxLen) => {
        const first = normalizeNonEmptyId(raw, maxLen);
        if (first === null) return;
        expect(first.length).toBeGreaterThan(0);
        expect(first.length).toBeLessThanOrEqual(maxLen);
        expect(isPrototypePollutionKey(first)).toBe(false);
        expect(normalizeNonEmptyId(first, maxLen)).toBe(first);
      }),
      { seed: propertySeed(21807), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeSearchQuery is idempotent and respects maxLength", () => {
    fc.assert(
      fc.property(anyText, fc.integer({ min: 1, max: 128 }), (raw, maxLen) => {
        const first = normalizeSearchQuery(raw, maxLen);
        expect(first.length).toBeLessThanOrEqual(maxLen);
        expect(normalizeSearchQuery(first, maxLen)).toBe(first);
        expect(/[\u0000-\u001F\u007F]/u.test(first)).toBe(false);
      }),
      { seed: propertySeed(21808), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidIdempotencyKey is deterministic across consecutive calls", () => {
    fc.assert(
      fc.property(anyText, (raw) => {
        const first = isValidIdempotencyKey(raw);
        expect(isValidIdempotencyKey(raw)).toBe(first);
        expect(isValidIdempotencyKey(raw)).toBe(first);
      }),
      { seed: propertySeed(21809), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeSafeTextMatchRanges concatenation strictly equals original text", () => {
    fc.assert(
      fc.property(anyText, fc.oneof(anyText, regexMetaNoise), (text, query) => {
        const ranges = computeSafeTextMatchRanges(text, query);
        expect(ranges.length).toBeGreaterThanOrEqual(1);
        let cursor = 0;
        for (const r of ranges) {
          expect(r.start).toBe(cursor);
          expect(r.end).toBeGreaterThanOrEqual(r.start);
          expect(r.end).toBeLessThanOrEqual(text.length);
          cursor = r.end;
        }
        expect(cursor).toBe(text.length);
        expect(ranges.map((r) => text.slice(r.start, r.end)).join("")).toBe(text);
      }),
      { seed: propertySeed(21810), numRuns: PROPERTY_RUNS },
    );
  });

  it("computeSafeTextMatchRanges resists regex metacharacter injection", () => {
    fc.assert(
      fc.property(regexMetaNoise, regexMetaNoise, (text, query) => {
        const ranges = computeSafeTextMatchRanges(text, query);
        expect(ranges.map((r) => text.slice(r.start, r.end)).join("")).toBe(text);
      }),
      { seed: propertySeed(21811), numRuns: PROPERTY_RUNS },
    );
  });

  it("splitTextMatches concatenation strictly equals input text", () => {
    fc.assert(
      fc.property(anyText, regexMetaNoise, (text, query) => {
        const parts = splitTextMatches(text, query);
        expect(parts.map((p) => p.text).join("")).toBe(text);
      }),
      { seed: propertySeed(21812), numRuns: PROPERTY_RUNS },
    );
  });

  it("excerptAroundMatch is deterministic and respects maxLength bounds", () => {
    fc.assert(
      fc.property(anyText, anyText, fc.integer({ min: 1, max: 300 }), (text, query, maxLen) => {
        const out = excerptAroundMatch(text, query, maxLen);
        expect(excerptAroundMatch(text, query, maxLen)).toBe(out);
        expect(out.length).toBeLessThanOrEqual(clampMaxExcerptLength(maxLen) + 2);
      }),
      { seed: propertySeed(21813), numRuns: PROPERTY_RUNS },
    );
  });

  it("clampMaxExcerptLength is always a positive integer <= 2000", () => {
    fc.assert(
      fc.property(fc.double({ noDefaultInfinity: false, noNaN: false }), (n) => {
        const out = clampMaxExcerptLength(n);
        expect(Number.isInteger(out)).toBe(true);
        expect(out).toBeGreaterThanOrEqual(1);
        expect(out).toBeLessThanOrEqual(2_000);
      }),
      { seed: propertySeed(21814), numRuns: PROPERTY_RUNS },
    );
  });

  it("clampUnitRatio always lands in [0, 1] and is idempotent", () => {
    fc.assert(
      fc.property(fc.double({ noDefaultInfinity: false, noNaN: false }), (n) => {
        const once = clampUnitRatio(n);
        expect(once).toBeGreaterThanOrEqual(0);
        expect(once).toBeLessThanOrEqual(1);
        expect(clampUnitRatio(once)).toBe(once);
      }),
      { seed: propertySeed(21815), numRuns: PROPERTY_RUNS },
    );
  });

  it("clampRoundedMs is finite, non-negative, and idempotent", () => {
    fc.assert(
      fc.property(fc.double({ min: -1e9, max: 1e9, noNaN: false }), (n) => {
        const once = clampRoundedMs(n);
        expect(Number.isFinite(once)).toBe(true);
        expect(once).toBeGreaterThanOrEqual(0);
        expect(clampRoundedMs(once)).toBe(once);
      }),
      { seed: propertySeed(21816), numRuns: PROPERTY_RUNS },
    );
  });

  it("remainingDeadlineMs is non-negative and monotonically non-increasing in nowMs", () => {
    fc.assert(
      fc.property(
        fc.double({ min: 0, max: 1e12, noNaN: true, noDefaultInfinity: true }),
        fc.double({ min: 0, max: 1e12, noNaN: true, noDefaultInfinity: true }),
        fc.double({ min: 0, max: 1e6, noNaN: true, noDefaultInfinity: true }),
        (endMs, nowMs, delta) => {
          const r1 = remainingDeadlineMs(endMs, nowMs);
          const r2 = remainingDeadlineMs(endMs, nowMs + delta);
          expect(r1).toBeGreaterThanOrEqual(0);
          expect(r2).toBeGreaterThanOrEqual(0);
          expect(r2).toBeLessThanOrEqual(r1);
        },
      ),
      { seed: propertySeed(21817), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidMonotonicDeadline agrees with remainingDeadlineMs > 0", () => {
    fc.assert(
      fc.property(
        fc.double({ min: -1e9, max: 1e9, noNaN: true, noDefaultInfinity: true }),
        fc.double({ min: -1e9, max: 1e9, noNaN: true, noDefaultInfinity: true }),
        (endMs, nowMs) => {
          expect(isValidMonotonicDeadline(endMs, nowMs)).toBe(remainingDeadlineMs(endMs, nowMs) > 0);
        },
      ),
      { seed: propertySeed(21818), numRuns: PROPERTY_RUNS },
    );
  });

  it("isSafeNonNegativeInt accepts all safe non-negative integers", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: Number.MAX_SAFE_INTEGER }), (n) => {
        expect(isSafeNonNegativeInt(n)).toBe(true);
      }),
      { seed: propertySeed(21819), numRuns: PROPERTY_RUNS },
    );
  });

  it("isSafeNonNegativeInt rejects all negative integers", () => {
    fc.assert(
      fc.property(fc.integer({ min: Number.MIN_SAFE_INTEGER, max: -1 }), (n) => {
        expect(isSafeNonNegativeInt(n)).toBe(false);
      }),
      { seed: propertySeed(21820), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidPbkdf2Iterations accepts [1, MAX_PBKDF2_ITERATIONS]", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: MAX_PBKDF2_ITERATIONS }), (n) => {
        expect(isValidPbkdf2Iterations(n)).toBe(true);
      }),
      { seed: propertySeed(21821), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidPbkdf2Iterations rejects values outside range", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.integer({ min: -10000, max: 0 }),
          fc.integer({ min: MAX_PBKDF2_ITERATIONS + 1, max: MAX_PBKDF2_ITERATIONS + 10000 }),
        ),
        (n) => {
          expect(isValidPbkdf2Iterations(n)).toBe(false);
        },
      ),
      { seed: propertySeed(21822), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidEthAddressFormat and normalizeEthAddress agree on generated eth addresses", () => {
    fc.assert(
      fc.property(ethAddress(), fc.boolean(), (addr, upper) => {
        const variant = upper ? `  0x${addr.slice(2).toUpperCase()}  ` : addr;
        expect(isValidEthAddressFormat(variant)).toBe(true);
        expect(normalizeEthAddress(variant)).toBe(addr.toLowerCase());
      }),
      { seed: propertySeed(21823), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidPrivateKeyHex accepts any 32-byte hex key", () => {
    fc.assert(
      fc.property(fc.uint8Array({ minLength: 32, maxLength: 32 }), (bytes) => {
        const key = `0x${[...bytes].map((b) => b.toString(16).padStart(2, "0")).join("")}`;
        expect(isValidPrivateKeyHex(key)).toBe(true);
        expect(isValidHexPrefixed(key)).toBe(true);
      }),
      { seed: propertySeed(21824), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidHexPrefixed accepts any non-empty even-length hex string", () => {
    fc.assert(
      fc.property(fc.uint8Array({ minLength: 1, maxLength: 48 }), (bytes) => {
        const hex = `0x${[...bytes].map((b) => b.toString(16).padStart(2, "0")).join("")}`;
        expect(isValidHexPrefixed(hex)).toBe(true);
      }),
      { seed: propertySeed(21825), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidSha256Hex accepts any 32-byte digest in lower or upper hex", () => {
    fc.assert(
      fc.property(fc.uint8Array({ minLength: 32, maxLength: 32 }), fc.boolean(), (bytes, upper) => {
        const raw = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
        expect(isValidSha256Hex(upper ? raw.toUpperCase() : raw)).toBe(true);
      }),
      { seed: propertySeed(21826), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidBase64UrlToken accepts generated base64url strings of non-(4k+1) length", () => {
    fc.assert(
      fc.property(
        fc.string({
          unit: fc.constantFrom(..."ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"),
          minLength: 0,
          maxLength: 64,
        }),
        (token) => {
          expect(isValidBase64UrlToken(token)).toBe(token.length % 4 !== 1);
        },
      ),
      { seed: propertySeed(21827), numRuns: PROPERTY_RUNS },
    );
  });

  it("dedupeNormalizedAddresses is idempotent, unique, lowercase, and respects exclusions", () => {
    fc.assert(
      fc.property(
        fc.array(fc.oneof(ethAddress(), ethAddress().map((a) => a.toUpperCase()), fc.constant(null), fc.constant("bad")), {
          minLength: 0,
          maxLength: 20,
        }),
        fc.array(ethAddress(), { minLength: 0, maxLength: 5 }),
        (inputs, excluded) => {
          const excludeSet = new Set(excluded.map((a) => a.toLowerCase()));
          const once = dedupeNormalizedAddresses(inputs, excludeSet);
          expect(dedupeNormalizedAddresses(once, excludeSet)).toEqual(once);
          expect(new Set(once).size).toBe(once.length);
          for (const addr of once) {
            expect(addr).toBe(addr.toLowerCase());
            expect(isValidEthAddressFormat(addr)).toBe(true);
            expect(excludeSet.has(addr)).toBe(false);
          }
        },
      ),
      { seed: propertySeed(21828), numRuns: PROPERTY_RUNS },
    );
  });

  it("dedupeNormalizedAddresses preserves first-seen order", () => {
    fc.assert(
      fc.property(fc.array(ethAddress(), { minLength: 0, maxLength: 15 }), (addrs) => {
        const expected: string[] = [];
        for (const a of addrs) {
          const lower = a.toLowerCase();
          if (!expected.includes(lower)) expected.push(lower);
        }
        expect(dedupeNormalizedAddresses(addrs)).toEqual(expected);
      }),
      { seed: propertySeed(21829), numRuns: PROPERTY_RUNS },
    );
  });

  it("parseThemePreferenceValue always returns valid theme and is idempotent", () => {
    fc.assert(
      fc.property(protoNoise, (raw) => {
        const out = parseThemePreferenceValue(raw);
        expect(["system", "light", "dark"]).toContain(out);
        expect(parseThemePreferenceValue(out)).toBe(out);
      }),
      { seed: propertySeed(21830), numRuns: PROPERTY_RUNS },
    );
  });

  it("parseXmtpEnvValue always returns valid env and is idempotent", () => {
    fc.assert(
      fc.property(fc.option(printableUnicodeText(0, 20), { nil: undefined }), (raw) => {
        const out = parseXmtpEnvValue(raw);
        expect(["dev", "production", "local"]).toContain(out);
        expect(parseXmtpEnvValue(out)).toBe(out);
      }),
      { seed: propertySeed(21831), numRuns: PROPERTY_RUNS },
    );
  });

  it("isPrefetchableRoute only accepts closed whitelist", () => {
    fc.assert(
      fc.property(protoNoise, (raw) => {
        const allowed = raw === "approvals" || raw === "agents" || raw === "room";
        expect(isPrefetchableRoute(raw)).toBe(allowed);
      }),
      { seed: propertySeed(21832), numRuns: PROPERTY_RUNS },
    );
  });

  it("canStartPrefetch strictly enforces dedupe and cache cap", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: MAX_PREFETCH_CACHE_SIZE + 10 }),
        fc.boolean(),
        (count, cached) => {
          const expected = !cached && count < MAX_PREFETCH_CACHE_SIZE;
          expect(canStartPrefetch(count, cached)).toBe(expected);
        },
      ),
      { seed: propertySeed(21833), numRuns: PROPERTY_RUNS },
    );
  });

  it("isTabAllowedInRoom never leaks files tab in encrypted rooms", () => {
    fc.assert(
      fc.property(protoNoise, fc.boolean(), (tab, isEncrypted) => {
        const allowed = isTabAllowedInRoom(tab, isEncrypted);
        if (isEncrypted && tab === "files") expect(allowed).toBe(false);
        if (tab !== "all" && !isValidRoomTabId(tab)) expect(allowed).toBe(false);
      }),
      { seed: propertySeed(21834), numRuns: PROPERTY_RUNS },
    );
  });

  it("resolveTrustTierFromKind always returns closed TrustTier enum", () => {
    fc.assert(
      fc.property(protoNoise, (kind) => {
        expect(["local-cli", "cloud-api", "custom-webhook"]).toContain(resolveTrustTierFromKind(kind));
      }),
      { seed: propertySeed(21835), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeAgentCatalogKey is idempotent and free of whitespace/underscores/control chars", () => {
    fc.assert(
      fc.property(anyText, (raw) => {
        const once = normalizeAgentCatalogKey(raw);
        expect(normalizeAgentCatalogKey(once)).toBe(once);
        expect(once).toBe(once.toLowerCase());
        expect(/[\s_\u0000-\u001F\u007F]/u.test(once)).toBe(false);
      }),
      { seed: propertySeed(21836), numRuns: PROPERTY_RUNS },
    );
  });

  it("redactRemoteMcpSecrets strips all rmt_ secrets and is idempotent", () => {
    fc.assert(
      fc.property(
        fc.string({
          unit: fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"),
          minLength: 8,
          maxLength: 32,
        }),
        printableUnicodeText(0, 20),
        printableUnicodeText(0, 20),
        (suffix, prefix, tail) => {
          const secret = `rmt_${suffix}`;
          const redacted = redactRemoteMcpSecrets(`${prefix} ${secret} ${tail}`);
          expect(redacted).not.toContain(secret);
          expect(redactRemoteMcpSecrets(redacted)).toBe(redacted);
        },
      ),
      { seed: propertySeed(21837), numRuns: PROPERTY_RUNS },
    );
  });

  it("sanitizeWaitingDraftText never exceeds maxLength and preserves shorter strings", () => {
    fc.assert(
      fc.property(anyText, fc.integer({ min: 1, max: 120 }), (text, maxLen) => {
        const out = sanitizeWaitingDraftText(text, maxLen);
        expect(out.length).toBeLessThanOrEqual(Math.min(maxLen, MAX_WAITING_DRAFT_CHARS));
        if (text.length <= maxLen) expect(out).toBe(text);
      }),
      { seed: propertySeed(21838), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeWaitingDraftKey rejects prototype keys and blank strings", () => {
    fc.assert(
      fc.property(protoNoise, (raw) => {
        const out = normalizeWaitingDraftKey(raw);
        if (out !== null) {
          expect(isPrototypePollutionKey(out)).toBe(false);
          expect(out.length).toBeGreaterThan(0);
        }
      }),
      { seed: propertySeed(21839), numRuns: PROPERTY_RUNS },
    );
  });

  it("safeOwnValue never returns inherited Object.prototype properties", () => {
    fc.assert(
      fc.property(fc.constantFrom("__proto__", "constructor", "prototype", "toString", "valueOf", "hasOwnProperty"), (key) => {
        const clean: Record<string, number> = {};
        expect(safeOwnValue(clean, key)).toBeUndefined();
      }),
      { seed: propertySeed(21840), numRuns: PROPERTY_RUNS },
    );
  });

  it("buildInboxAddressMap never stores prototype keys and lowercases all addresses", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            inboxId: fc.oneof(protoNoise, fc.constant("")),
            addr: fc.oneof(ethAddress(), ethAddress().map((a) => a.toUpperCase()), fc.constant("bad")),
          }),
          { minLength: 0, maxLength: 15 },
        ),
        (rows) => {
          const map = buildInboxAddressMap(
            rows.map((r) => ({ inboxId: r.inboxId, accountIdentifiers: [{ identifier: r.addr }] })),
          );
          for (const key of Object.keys(map)) {
            expect(isPrototypePollutionKey(key)).toBe(false);
            expect(isValidInboxId(key)).toBe(true);
            expect(isValidEthAddressFormat(map[key])).toBe(true);
            expect(map[key]).toBe(map[key].toLowerCase());
          }
        },
      ),
      { seed: propertySeed(21841), numRuns: PROPERTY_RUNS },
    );
  });

  it("searchXmtpHistory excludes invalid inboxIds/timestamps and sorts descending", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.stringMatching(/^[a-z0-9-]{1,12}$/u),
            senderInboxId: fc.oneof(fc.constantFrom("inbox-1", "inbox-2", "__proto__", "constructor", "")),
            content: fc.string({ minLength: 1, maxLength: 24 }).map((s) => `hit ${s}`),
            createdAt: fc.oneof(isoDate(), fc.constant("not-a-date")),
          }),
          { minLength: 0, maxLength: 20 },
        ),
        (entries) => {
          const res = searchXmtpHistory(entries, "hit");
          for (const match of res.matches) {
            expect(isValidInboxId(match.senderInboxId)).toBe(true);
            expect(isValidIsoTimestamp(match.createdAt)).toBe(true);
          }
          for (let i = 1; i < res.matches.length; i += 1) {
            const prev = Date.parse(res.matches[i - 1].createdAt);
            const curr = Date.parse(res.matches[i].createdAt);
            expect(prev).toBeGreaterThanOrEqual(curr);
          }
        },
      ),
      { seed: propertySeed(21842), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidIsoTimestamp accepts all generated ISO dates", () => {
    fc.assert(
      fc.property(isoDate(), (ts) => {
        expect(isValidIsoTimestamp(ts)).toBe(true);
      }),
      { seed: propertySeed(21843), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidDraftRecordVersion only accepts 1 or 2", () => {
    fc.assert(
      fc.property(fc.integer({ min: -50, max: 50 }), (v) => {
        expect(isValidDraftRecordVersion(v)).toBe(v === 1 || v === 2);
      }),
      { seed: propertySeed(21844), numRuns: PROPERTY_RUNS },
    );
  });

  it("isAllowedBucketSize accepts only exact 7 buckets", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 12 * 1024 * 1024 }), (n) => {
        const expected = [4096, 16384, 65536, 262144, 1048576, 4194304, 10485760].includes(n);
        expect(isAllowedBucketSize(n)).toBe(expected);
      }),
      { seed: propertySeed(21845), numRuns: PROPERTY_RUNS },
    );
  });

  it("isPlainRecord always returns false for arrays and primitives", () => {
    fc.assert(
      fc.property(fc.oneof(fc.array(fc.anything()), fc.string(), fc.integer(), fc.boolean(), fc.constant(null)), (val) => {
        expect(isPlainRecord(val)).toBe(false);
      }),
      { seed: propertySeed(21846), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidTemplateKey matches closed safe pattern", () => {
    fc.assert(
      fc.property(protoNoise, (raw) => {
        if (isValidTemplateKey(raw)) {
          expect(isPrototypePollutionKey(raw)).toBe(false);
          expect(raw.length).toBeGreaterThanOrEqual(1);
          expect(raw.length).toBeLessThanOrEqual(96);
        }
      }),
      { seed: propertySeed(21847), numRuns: PROPERTY_RUNS },
    );
  });

  it("isValidRoomStorageKey/attachment/mime/group/generation guards reject control characters", () => {
    fc.assert(
      fc.property(
        printableUnicodeText(0, 20),
        fc.constantFrom("\u0000", "\n", "\r", "\t", "\u007f"),
        (base, ctrl) => {
          const poisoned = `${base}${ctrl}x`;
          expect(isValidRoomStorageKey(poisoned)).toBe(false);
          expect(isSafeAttachmentId(poisoned)).toBe(false);
          expect(isSafeAttachmentFileName(poisoned)).toBe(false);
          expect(isSafeMimeType(poisoned)).toBe(false);
          expect(isValidGroupId(poisoned)).toBe(false);
          expect(isValidSessionGenerationToken(poisoned)).toBe(false);
        },
      ),
      { seed: propertySeed(21848), numRuns: PROPERTY_RUNS },
    );
  });

  it("normalizeInboxId rejects control-char-only inputs", () => {
    fc.assert(
      fc.property(fc.string({ unit: fc.constantFrom("\u0000", "\n", "\r", "\t", " "), minLength: 0, maxLength: 16 }), (raw) => {
        expect(normalizeInboxId(raw)).toBeNull();
        expect(isValidInboxId(raw)).toBe(false);
      }),
      { seed: propertySeed(21849), numRuns: PROPERTY_RUNS },
    );
  });

  it("enum guards reject arbitrary non-member strings", () => {
    fc.assert(
      fc.property(protoNoise, (raw) => {
        expect(isValidSeatWorkStateValue(raw)).toBe(["idle", "working", "blocked", "needs_review"].includes(raw));
        expect(isAllowedRevocationStatus(raw)).toBe(["revoking", "revoked"].includes(raw));
        expect(isValidRemoteMcpScopeValue(raw)).toBe(["read", "write", "tasks", "approvals"].includes(raw));
        expect(isValidUnlockProgressStage(raw)).toBe(["opening", "connecting", "syncing", "ready"].includes(raw));
        expect(isSlowEffectiveNetworkType(raw)).toBe(/^(?:slow-2g|2g|3g)$/iu.test(raw.trim()));
        expect(isSafePrewarmNetworkType(raw)).toBe(/^(?:slow-2g|2g|3g|4g)$/iu.test(raw.trim()));
        expect(isValidRemoteMcpUrl(`https://example.com/api/v1/mcp/r?token=${encodeURIComponent(raw)}`)).toBe(false);
      }),
      { seed: propertySeed(21850), numRuns: PROPERTY_RUNS },
    );
  });
});
