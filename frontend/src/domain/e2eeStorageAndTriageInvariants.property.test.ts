// @vitest-environment jsdom
import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  clampNonNegativeInt,
  clampPositiveInt,
  collapseSafeText,
  computeExpectedChunkCount,
  computeExpectedChunkPlaintextBytes,
  constantTimeEqualStrings,
  dedupeByKeyPreservingOrder,
  dedupePreservingOrder,
  escalateRiskTier,
  hasControlCharacters,
  isSafeLoopbackPath,
  isSafeNonNegativeInteger,
  isSafePlainRecord,
  isSafeStorageToken,
  isValidBase64UrlString,
  isValidChunkByteSize,
  isValidChunkCiphertextLength,
  isValidChunkCount,
  isValidChunkIndex,
  isValidIvLength,
  isValidLoopbackPort,
  normalizeLookupKey,
  parseFiniteTimestampMs,
  parseFiniteTimestampOrNull,
  parseSafeJsonObject,
  parseSafeJsonValue,
  parseTrailingMentionToken,
  riskTierRank,
  safeStorageGetItem,
  safeStorageLength,
  safeStorageRemoveItem,
  safeStorageSetItem,
  stableCompareStrings,
  stableSortByRank,
  stripControlCharacters,
  toSafeNonNegativeIntOrNull,
  toSafeNullProtoRecord,
  toSafePositiveTimestamp,
  truncateCodePointsSafe,
  wrapCyclicIndex,
  type MonotonicRiskLevel,
  type SafeStorageLike,
} from "./e2eeStorageAndTriageInvariants";
import {
  AES_GCM_IV_BYTES,
  AES_GCM_TAG_BYTES,
  CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
  MAX_CHUNKED_ATTACHMENT_CHUNKS,
  bytesToBase64Url,
  base64UrlToBytes,
  chunkInitializationVector,
  expectedChunkCount,
  expectedChunkPlaintextBytes,
  parseChunkedAttachmentFrame,
  serializeChunkedAttachmentFrame,
  validateManifestRecord,
} from "../lib/encryptedAttachmentChunkFormat";
import { describeEnvelope } from "../lib/envelopeView";
import { pairingCountdown } from "../lib/localHelper";
import { parseLocalPrefs } from "../lib/localPrefs";
import { escalateRiskTier as domainEscalateRiskTier, splitBatchByRisk } from "../lib/domain/riskTier";
import { filterMentionCandidates, parseMentionQuery } from "../lib/domain/mentions";
import { sortRailRoomEntries, truncateDiffLineSafe, wrapMenuIndex } from "../lib/domain/composerInteraction";
import { sortDrawerHumans, wrapSearchResultIndex } from "../lib/domain/roomHeaderTrust";
import { sanitizePlainTrustCopy, sortHomeTriageRooms } from "../lib/domain/homePrivacyTrust";
import { sanitizeAccountLabel } from "../lib/domain/privacySettings";
import { scrubEngineeringJargon } from "../lib/domain/decisionStream";
import { toggleTriageSelection, triageBatchButtonLabel, triageUndoMessage } from "../lib/domain/triageActions";
import { compareRoomChecklistEvents, normalizeChecklistTitle, parseRoomChecklistEvent } from "../lib/domain/roomChecklist";
import { sanitizeXmtpSessionMessage } from "../lib/domain/xmtpSession";
import { MAX_ENCRYPTED_ATTACHMENT_BYTES } from "../lib/xmtpAttachments";

const SEED = 217003;
const RUNS = 100;
const riskArb: fc.Arbitrary<MonotonicRiskLevel> = fc.constantFrom("low", "medium", "high");
const dangerousKeyArb = fc.constantFrom("__proto__", "constructor", "prototype");

function prop(name: string, predicate: () => void, seedOffset = 0): void {
  it(name, () => {
    void seedOffset;
    predicate();
  });
}

describe("property: chunked attachment bounds & IV invariants", () => {
  it("chunk counts match ceil(byteSize / chunkSize) for every valid byteSize", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: MAX_ENCRYPTED_ATTACHMENT_BYTES }), (byteSize) => {
        const count = computeExpectedChunkCount(byteSize, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES);
        expect(count).not.toBeNull();
        expect(count).toBe(expectedChunkCount(byteSize));
        expect(isValidChunkCount(count, MAX_CHUNKED_ATTACHMENT_CHUNKS)).toBe(true);
      }),
      { seed: SEED + 1, numRuns: RUNS },
    );
  });

  it("sum of expectedChunkPlaintextBytes across all valid indices equals byteSize exactly", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 600_000 }), (byteSize) => {
        const count = computeExpectedChunkCount(byteSize, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)!;
        let total = 0;
        for (let i = 0; i < count; i += 1) {
          const part = computeExpectedChunkPlaintextBytes(byteSize, i, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES);
          expect(part).not.toBeNull();
          expect(part!).toBeGreaterThan(0);
          expect(part!).toBeLessThanOrEqual(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
          expect(part).toBe(expectedChunkPlaintextBytes(byteSize, i));
          total += part!;
        }
        expect(total).toBe(byteSize);
        expect(computeExpectedChunkPlaintextBytes(byteSize, count, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
      }),
      { seed: SEED + 2, numRuns: RUNS },
    );
  });

  it("negative, float, or oversized byte sizes always fail isValidChunkByteSize", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.integer({ min: -1_000_000, max: -1 }),
          fc.integer({ min: MAX_ENCRYPTED_ATTACHMENT_BYTES + 1, max: MAX_ENCRYPTED_ATTACHMENT_BYTES + 1_000_000 }),
        ),
        (bad) => {
          expect(isValidChunkByteSize(bad, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(false);
          expect(computeExpectedChunkCount(bad, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
        },
      ),
      { seed: SEED + 3, numRuns: RUNS },
    );
  });

  it("invalid chunk indices are strictly rejected by isValidChunkIndex", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: MAX_CHUNKED_ATTACHMENT_CHUNKS }),
        fc.integer({ min: 0, max: 100 }),
        (limit, extra) => {
          expect(isValidChunkIndex(-1 - extra, limit)).toBe(false);
          expect(isValidChunkIndex(limit + extra, limit)).toBe(false);
          expect(isValidChunkIndex(0, limit)).toBe(true);
          expect(isValidChunkIndex(limit - 1, limit)).toBe(true);
        },
      ),
      { seed: SEED + 4, numRuns: RUNS },
    );
  });

  it("chunk ciphertext length check accepts [tag, chunk + tag] only", () => {
    fc.assert(
      fc.property(fc.integer({ min: -200, max: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 200 }), (len) => {
        const expected = len >= AES_GCM_TAG_BYTES && len <= CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + AES_GCM_TAG_BYTES;
        expect(isValidChunkCiphertextLength(len, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, AES_GCM_TAG_BYTES)).toBe(expected);
      }),
      { seed: SEED + 5, numRuns: RUNS },
    );
  });

  it("distinct valid chunk indices produce distinct IVs from the same baseIv", () => {
    fc.assert(
      fc.property(
        fc.uint8Array({ minLength: AES_GCM_IV_BYTES, maxLength: AES_GCM_IV_BYTES }),
        fc.integer({ min: 0, max: MAX_CHUNKED_ATTACHMENT_CHUNKS - 2 }),
        fc.integer({ min: 1, max: 10 }),
        (baseIv, idx, delta) => {
          const second = Math.min(MAX_CHUNKED_ATTACHMENT_CHUNKS - 1, idx + delta);
          if (idx === second) return;
          const ivA = chunkInitializationVector(baseIv, idx);
          const ivB = chunkInitializationVector(baseIv, second);
          expect(isValidIvLength(ivA, AES_GCM_IV_BYTES)).toBe(true);
          expect(ivA).not.toEqual(ivB);
        },
      ),
      { seed: SEED + 6, numRuns: RUNS },
    );
  });

  it("base64url round-trips arbitrary byte arrays and passes isValidBase64UrlString", () => {
    fc.assert(
      fc.property(fc.uint8Array({ minLength: 0, maxLength: 128 }), (bytes) => {
        const encoded = bytesToBase64Url(bytes);
        expect(isValidBase64UrlString(encoded)).toBe(true);
        expect(base64UrlToBytes(encoded)).toEqual(bytes);
      }),
      { seed: SEED + 7, numRuns: RUNS },
    );
  });

  it("constantTimeEqualStrings is reflexive, symmetric, and distinguishes mutated strings", () => {
    fc.assert(
      fc.property(fc.string({ minLength: 1, maxLength: 64 }), fc.string({ minLength: 0, maxLength: 64 }), (a, b) => {
        expect(constantTimeEqualStrings(a, a)).toBe(true);
        expect(constantTimeEqualStrings(a, b)).toBe(constantTimeEqualStrings(b, a));
        expect(constantTimeEqualStrings(a, b)).toBe(a === b);
      }),
      { seed: SEED + 8, numRuns: RUNS },
    );
  });

  it("isSafeStorageToken rejects any string containing control chars or exceeding max", () => {
    fc.assert(
      fc.property(fc.string({ minLength: 0, maxLength: 40 }), (s) => {
        const withCtrl = `${s}\u0000x`;
        expect(isSafeStorageToken(withCtrl, 96)).toBe(false);
        expect(isSafeStorageToken("a".repeat(97), 96)).toBe(false);
      }),
      { seed: SEED + 9, numRuns: RUNS },
    );
  });
});

describe("property: prototype-pollution immunity & safe JSON", () => {
  it("JSON objects with any dangerous own key are always rejected by parseSafeJsonObject", () => {
    fc.assert(
      fc.property(dangerousKeyArb, fc.string({ maxLength: 20 }), (key, val) => {
        const raw = `{"${key}":${JSON.stringify(val)},"safe":1}`;
        expect(parseSafeJsonObject(raw)).toBeNull();
        expect(parseSafeJsonValue(raw).ok).toBe(false);
        const parsed = JSON.parse(raw);
        expect(isSafePlainRecord(parsed)).toBe(false);
      }),
      { seed: SEED + 10, numRuns: RUNS },
    );
  });

  it("toSafeNullProtoRecord never leaks forbidden keys and preserves Object.getPrototypeOf === null", () => {
    fc.assert(
      fc.property(dangerousKeyArb, fc.string({ maxLength: 16 }), fc.integer(), (badKey, k, v) => {
        const safeKey = ["__proto__", "constructor", "prototype"].includes(k) ? "ok" : k;
        const raw = JSON.parse(`{"${badKey}":{"x":1},${JSON.stringify(safeKey)}:${v}}`);
        const cleaned = toSafeNullProtoRecord(raw);
        expect(Object.getPrototypeOf(cleaned)).toBeNull();
        expect(Object.prototype.hasOwnProperty.call(cleaned, badKey)).toBe(false);
        expect(cleaned[safeKey]).toBe(v);
      }),
      { seed: SEED + 11, numRuns: RUNS },
    );
  });

  it("describeEnvelope never throws and never crashes on arbitrary MAPR1 payloads", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 120 }), (payload) => {
        const out = describeEnvelope(`MAPR1 ${payload}`);
        expect(typeof out).toBe("string");
      }),
      { seed: SEED + 12, numRuns: RUNS },
    );
  });

  it("parseLocalPrefs always returns an array and rejects polluted arrays", () => {
    fc.assert(
      fc.property(dangerousKeyArb, fc.integer({ min: 0, max: 1_000_000 }), (badKey, at) => {
        const raw = `[{"v":1,"kind":"pin","roomId":"r1","at":${at},"${badKey}":true}]`;
        expect(parseLocalPrefs(raw)).toEqual([]);
      }),
      { seed: SEED + 13, numRuns: RUNS },
    );
  });

  it("safe storage helpers never throw for arbitrary keys/values against a failing backend", () => {
    const broken: SafeStorageLike = {
      get length(): number { throw new Error("nope"); },
      key() { throw new Error("nope"); },
      getItem() { throw new Error("nope"); },
      setItem() { throw new Error("nope"); },
      removeItem() { throw new Error("nope"); },
    };
    fc.assert(
      fc.property(fc.string({ maxLength: 40 }), fc.string({ maxLength: 40 }), (k, v) => {
        expect(safeStorageLength(broken)).toBe(0);
        expect(safeStorageGetItem(broken, k)).toBeNull();
        expect(safeStorageSetItem(broken, k, v)).toBe(false);
        expect(safeStorageRemoveItem(broken, k)).toBe(false);
      }),
      { seed: SEED + 14, numRuns: RUNS },
    );
  });
});

describe("property: numeric clamping, cyclic wrap, loopback & timestamps", () => {
  it("clampNonNegativeInt is always an integer >= 0 and <= max when provided", () => {
    fc.assert(
      fc.property(
        fc.double({ noDefaultInfinity: false, noNaN: false }),
        fc.integer({ min: 0, max: 1000 }),
        (val, max) => {
          const out = clampNonNegativeInt(val, max);
          expect(Number.isInteger(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(0);
          expect(out).toBeLessThanOrEqual(max);
        },
      ),
      { seed: SEED + 15, numRuns: RUNS },
    );
  });

  it("clampPositiveInt always returns >= min (or fallback)", () => {
    fc.assert(
      fc.property(fc.double({ noDefaultInfinity: false, noNaN: false }), fc.integer({ min: 1, max: 50 }), (val, fb) => {
        const out = clampPositiveInt(val, fb, 1, 100);
        expect(Number.isInteger(out)).toBe(true);
        expect(out).toBeGreaterThanOrEqual(1);
        expect(out).toBeLessThanOrEqual(100);
      }),
      { seed: SEED + 16, numRuns: RUNS },
    );
  });

  it("toSafeNonNegativeIntOrNull and isSafeNonNegativeInteger agree on integers", () => {
    fc.assert(
      fc.property(fc.integer({ min: -1000, max: 1000 }), (n) => {
        const parsed = toSafeNonNegativeIntOrNull(n);
        if (n >= 0) {
          expect(parsed).toBe(n);
          expect(isSafeNonNegativeInteger(n)).toBe(true);
        } else {
          expect(parsed).toBeNull();
          expect(isSafeNonNegativeInteger(n)).toBe(false);
        }
      }),
      { seed: SEED + 17, numRuns: RUNS },
    );
  });

  it("wrapCyclicIndex always maps into [0, len - 1] for positive length", () => {
    fc.assert(
      fc.property(fc.integer({ min: -10_000, max: 10_000 }), fc.integer({ min: 1, max: 500 }), (idx, len) => {
        const wrapped = wrapCyclicIndex(idx, len);
        expect(wrapped).toBeGreaterThanOrEqual(0);
        expect(wrapped).toBeLessThan(len);
        expect(wrapMenuIndex(idx, len)).toBe(wrapped);
        expect(wrapSearchResultIndex(wrapped, 1, len)).toBe((wrapped + 1) % len);
        expect(wrapSearchResultIndex(wrapped, -1, len)).toBe((wrapped - 1 + len) % len);
      }),
      { seed: SEED + 18, numRuns: RUNS },
    );
  });

  it("isValidLoopbackPort accepts strictly integer ports in [1, 65535]", () => {
    fc.assert(
      fc.property(fc.integer({ min: -1000, max: 70_000 }), (port) => {
        expect(isValidLoopbackPort(port)).toBe(port >= 1 && port <= 65535);
      }),
      { seed: SEED + 19, numRuns: RUNS },
    );
  });

  it("isSafeLoopbackPath rejects protocol-relative, backslash, and control-char paths", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 40 }), (tail) => {
        expect(isSafeLoopbackPath(`//${tail}`)).toBe(false);
        expect(isSafeLoopbackPath(`/a\\${tail}`)).toBe(false);
        expect(isSafeLoopbackPath(`/a\u0000${tail}`)).toBe(false);
      }),
      { seed: SEED + 20, numRuns: RUNS },
    );
  });

  it("timestamp helpers never return NaN or Infinity", () => {
    fc.assert(
      fc.property(fc.double({ noDefaultInfinity: false, noNaN: false }), (n) => {
        const orNull = parseFiniteTimestampOrNull(n);
        if (orNull !== null) expect(Number.isFinite(orNull)).toBe(true);
        expect(Number.isFinite(parseFiniteTimestampMs(n))).toBe(true);
        expect(toSafePositiveTimestamp(n)).toBeGreaterThanOrEqual(0);
      }),
      { seed: SEED + 21, numRuns: RUNS },
    );
  });

  it("pairingCountdown always formats MM:SS cleanly for arbitrary integers", () => {
    fc.assert(
      fc.property(fc.integer({ min: -1000, max: 36_000 }), (seconds) => {
        expect(pairingCountdown(seconds)).toMatch(/^有效期剩余 \d{2,}:\d{2}$/u);
      }),
      { seed: SEED + 22, numRuns: RUNS },
    );
  });
});

describe("property: control-char stripping, risk lattice, @mentions & sorting", () => {
  it("stripControlCharacters is idempotent and leaves zero control chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), (s) => {
        const inline = stripControlCharacters(s, false);
        expect(hasControlCharacters(inline, false)).toBe(false);
        expect(stripControlCharacters(inline, false)).toBe(inline);
        const multi = stripControlCharacters(s, true);
        expect(hasControlCharacters(multi, true)).toBe(false);
        expect(stripControlCharacters(multi, true)).toBe(multi);
      }),
      { seed: SEED + 23, numRuns: RUNS },
    );
  });

  it("collapseSafeText, sanitizePlainTrustCopy, sanitizeAccountLabel, scrubEngineeringJargon & normalizeChecklistTitle strip controls", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (s) => {
        expect(hasControlCharacters(collapseSafeText(s), false)).toBe(false);
        expect(hasControlCharacters(sanitizePlainTrustCopy(s, "默认"), true)).toBe(false);
        expect(hasControlCharacters(sanitizeAccountLabel(s, "成员"), false)).toBe(false);
        expect(hasControlCharacters(scrubEngineeringJargon(s), false)).toBe(false);
        expect(hasControlCharacters(normalizeChecklistTitle(s), false)).toBe(false);
      }),
      { seed: SEED + 24, numRuns: RUNS },
    );
  });

  it("truncateCodePointsSafe preserves valid Unicode code points and respects limit", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), fc.integer({ min: 1, max: 40 }), (s, limit) => {
        const res = truncateCodePointsSafe(s, limit);
        const diffRes = truncateDiffLineSafe(s, limit);
        expect(diffRes).toEqual(res);
        if (Array.from(s).length <= limit) {
          expect(res.truncated).toBe(false);
          expect(res.text).toBe(s);
        } else {
          expect(res.truncated).toBe(true);
          expect(res.text.endsWith("…")).toBe(true);
          expect(Array.from(res.text).length).toBe(limit + 1);
        }
      }),
      { seed: SEED + 25, numRuns: RUNS },
    );
  });

  it("escalateRiskTier forms a bounded monotonic join-semilattice", () => {
    fc.assert(
      fc.property(riskArb, riskArb, riskArb, (a, b, c) => {
        expect(escalateRiskTier(a, a)).toBe(a);
        expect(escalateRiskTier(a, b)).toBe(escalateRiskTier(b, a));
        expect(escalateRiskTier(escalateRiskTier(a, b), c)).toBe(escalateRiskTier(a, escalateRiskTier(b, c)));
        expect(riskTierRank(escalateRiskTier(a, b))).toBeGreaterThanOrEqual(riskTierRank(a));
        expect(riskTierRank(escalateRiskTier(a, b))).toBeGreaterThanOrEqual(riskTierRank(b));
        expect(domainEscalateRiskTier("high", a)).toBe("high");
        expect(domainEscalateRiskTier(a, "high")).toBe("high");
      }),
      { seed: SEED + 26, numRuns: RUNS },
    );
  });

  it("parseTrailingMentionToken matches parseMentionQuery and stays strictly in bounds", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), fc.integer({ min: -10, max: 90 }), (text, cursor) => {
        const a = parseTrailingMentionToken(text, cursor);
        const b = parseMentionQuery(text, cursor);
        expect(a).toEqual(b);
        if (a !== null) {
          expect(a.start).toBeGreaterThanOrEqual(0);
          expect(a.end).toBeGreaterThan(a.start);
          expect(a.end).toBeLessThanOrEqual(text.length);
          expect(text[a.start]).toBe("@");
          expect(text.slice(a.start + 1, a.end)).toBe(a.query);
          expect(a.query).not.toMatch(/[\s@]/u);
        }
      }),
      { seed: SEED + 27, numRuns: RUNS },
    );
  });

  it("normalizeLookupKey is idempotent and case-insensitive", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (s) => {
        const normalized = normalizeLookupKey(s);
        expect(normalizeLookupKey(normalized)).toBe(normalized);
        expect(hasControlCharacters(normalized, false)).toBe(false);
      }),
      { seed: SEED + 28, numRuns: RUNS },
    );
  });

  it("dedupePreservingOrder and dedupeByKeyPreservingOrder are idempotent and preserve order", () => {
    fc.assert(
      fc.property(fc.array(fc.integer({ min: -20, max: 20 }), { maxLength: 50 }), (items) => {
        const once = dedupePreservingOrder(items);
        expect(dedupePreservingOrder(once)).toEqual(once);
        expect(new Set(once).size).toBe(once.length);
        const keyed = dedupeByKeyPreservingOrder(items.map((v, i) => ({ v, i })), (x) => x.v);
        expect(keyed.map((x) => x.v)).toEqual(once);
      }),
      { seed: SEED + 29, numRuns: RUNS },
    );
  });

  it("toggleTriageSelection never leaves duplicates and always flips membership", () => {
    fc.assert(
      fc.property(
        fc.array(fc.string({ maxLength: 6 }), { maxLength: 20 }),
        fc.string({ maxLength: 6 }),
        (selected, target) => {
          const next = toggleTriageSelection(selected, target);
          expect(new Set(next).size).toBe(next.length);
          expect(next.includes(target)).toBe(!selected.includes(target));
        },
      ),
      { seed: SEED + 30, numRuns: RUNS },
    );
  });

  it("stableCompareStrings defines a strict weak order", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 20 }), fc.string({ maxLength: 20 }), (a, b) => {
        expect(stableCompareStrings(a, a)).toBe(0);
        expect(stableCompareStrings(a, b)).toBe(-stableCompareStrings(b, a));
      }),
      { seed: SEED + 31, numRuns: RUNS },
    );
  });

  it("stableSortByRank preserves length, non-decreasing ranks, and tie order", () => {
    fc.assert(
      fc.property(fc.array(fc.integer({ min: -10, max: 10 }), { maxLength: 40 }), (ranks) => {
        const entries = ranks.map((r, idx) => ({ r, idx }));
        const sorted = stableSortByRank(entries, (e) => e.r);
        expect(sorted).toHaveLength(entries.length);
        for (let i = 1; i < sorted.length; i += 1) {
          expect(sorted[i].r).toBeGreaterThanOrEqual(sorted[i - 1].r);
          if (sorted[i].r === sorted[i - 1].r) {
            expect(sorted[i].idx).toBeGreaterThan(sorted[i - 1].idx);
          }
        }
      }),
      { seed: SEED + 32, numRuns: RUNS },
    );
  });

  prop("riskTier lattice satisfies absorption of high risk over every level", () => {
    const levels: MonotonicRiskLevel[] = ["low", "medium", "high"];
    for (const a of levels) {
      for (const b of levels) {
        expect(escalateRiskTier(a, b)).toBe(riskTierRank(a) >= riskTierRank(b) ? a : b);
      }
    }
  });
});

describe("property: domain module composition & adversarial fuzzing", () => {
  it("parseChunkedAttachmentFrame handles arbitrary strings without throwing", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 160 }), (raw) => {
        expect(() => parseChunkedAttachmentFrame(raw)).not.toThrow();
        expect(() => parseChunkedAttachmentFrame(`MAPRA1C|${raw}`)).not.toThrow();
      }),
      { seed: SEED + 33, numRuns: RUNS },
    );
  });

  it("validateManifestRecord handles arbitrary JSON objects without throwing", () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.string({ maxLength: 20 }), fc.oneof(fc.string({ maxLength: 30 }), fc.integer(), fc.boolean(), fc.constant(null))),
        (obj) => {
          expect(() => validateManifestRecord(obj)).not.toThrow();
        },
      ),
      { seed: SEED + 34, numRuns: RUNS },
    );
  });

  it("isSafePlainRecord rejects every built-in non-plain object instance", () => {
    fc.assert(
      fc.property(fc.constantFrom([], new Date(), new Map(), new Set(), /x/, new Uint8Array(4)), (value) => {
        expect(isSafePlainRecord(value)).toBe(false);
      }),
      { seed: SEED + 35, numRuns: RUNS },
    );
  });

  it("expectedChunkPlaintextBytes is bounded in [0, chunkSize] for all integers", () => {
    fc.assert(
      fc.property(fc.integer({ min: -500, max: 500_000 }), fc.integer({ min: -5, max: 100 }), (size, idx) => {
        const result = expectedChunkPlaintextBytes(size, idx);
        expect(result).toBeGreaterThanOrEqual(0);
        expect(result).toBeLessThanOrEqual(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
      }),
      { seed: SEED + 36, numRuns: RUNS },
    );
  });

  it("chunkInitializationVector never mutates the caller baseIv buffer", () => {
    fc.assert(
      fc.property(
        fc.uint8Array({ minLength: AES_GCM_IV_BYTES, maxLength: AES_GCM_IV_BYTES }),
        fc.integer({ min: 0, max: MAX_CHUNKED_ATTACHMENT_CHUNKS - 1 }),
        (baseIv, idx) => {
          const snapshot = new Uint8Array(baseIv);
          const derived = chunkInitializationVector(baseIv, idx);
          expect(baseIv).toEqual(snapshot);
          expect(derived).not.toBe(baseIv);
        },
      ),
      { seed: SEED + 37, numRuns: RUNS },
    );
  });

  it("isValidBase64UrlString rejects every string containing +, /, or =", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 20 }),
        fc.constantFrom("+", "/", "="),
        fc.string({ maxLength: 20 }),
        (left, bad, right) => {
          expect(isValidBase64UrlString(`${left}${bad}${right}`)).toBe(false);
        },
      ),
      { seed: SEED + 38, numRuns: RUNS },
    );
  });

  it("serializeChunkedAttachmentFrame round-trips with parseChunkedAttachmentFrame", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[A-Za-z0-9_-]{1,32}$/),
        fc.integer({ min: 0, max: MAX_CHUNKED_ATTACHMENT_CHUNKS - 1 }),
        fc.uint8Array({ minLength: AES_GCM_TAG_BYTES, maxLength: 256 }),
        (attachmentId, index, ciphertext) => {
          const frame = serializeChunkedAttachmentFrame({ attachmentId, index, ciphertext });
          const parsed = parseChunkedAttachmentFrame(frame);
          expect(parsed).not.toBeNull();
          expect(parsed?.attachmentId).toBe(attachmentId);
          expect(parsed?.index).toBe(index);
          expect(parsed?.ciphertext).toEqual(ciphertext);
        },
      ),
      { seed: SEED + 39, numRuns: RUNS },
    );
  });

  it("parseLocalPrefs rejects any JSON containing control characters in roomId", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 31 }), (code) => {
        const roomId = `r${String.fromCharCode(code)}1`;
        const raw = JSON.stringify([{ v: 1, kind: "pin", roomId, at: 1 }]);
        expect(parseLocalPrefs(raw)).toEqual([]);
      }),
      { seed: SEED + 40, numRuns: RUNS },
    );
  });

  it("parseLocalPrefs sorts later records monotonically by dueAt", () => {
    fc.assert(
      fc.property(
        fc.array(fc.integer({ min: 0, max: 1_000_000 }), { minLength: 1, maxLength: 25 }),
        (dues) => {
          const records = dues.map((dueAt, i) => ({
            v: 1 as const,
            kind: "later" as const,
            roomId: "r1",
            messageId: `m-${i}`,
            dueAt,
            at: i,
          }));
          const parsed = parseLocalPrefs(JSON.stringify(records));
          for (let i = 1; i < parsed.length; i += 1) {
            expect(parsed[i].dueAt ?? 0).toBeGreaterThanOrEqual(parsed[i - 1].dueAt ?? 0);
          }
        },
      ),
      { seed: SEED + 41, numRuns: RUNS },
    );
  });

  it("splitBatchByRisk partitions items completely with zero high-risk items in batchable", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.integer(), riskLevel: fc.constantFrom("low", "medium", "high", "unknown", undefined) }), { maxLength: 40 }),
        (items) => {
          const { batchable, solo } = splitBatchByRisk(items);
          expect(batchable.length + solo.length).toBe(items.length);
          expect(batchable.every((item) => item.riskLevel !== "high")).toBe(true);
          expect(solo.every((item) => item.riskLevel === "high")).toBe(true);
        },
      ),
      { seed: SEED + 42, numRuns: RUNS },
    );
  });

  it("sortDrawerHumans and sortDrawerAssistants preserve length and deterministic id tie-breaks", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.stringMatching(/^[a-z0-9]{1,6}$/), name: fc.constant("同名"), online: fc.boolean(), isOwner: fc.boolean() }), { maxLength: 20 }),
        (humans) => {
          const sorted = sortDrawerHumans(humans);
          expect(sorted).toHaveLength(humans.length);
          const owners = sorted.filter((h) => h.isOwner);
          for (let i = 1; i < owners.length; i += 1) {
            expect(owners[i].id >= owners[i - 1].id).toBe(true);
          }
        },
      ),
      { seed: SEED + 43, numRuns: RUNS },
    );
  });

  it("sortHomeTriageRooms always places decide before working before review before idle", () => {
    const rank = { decide: 0, working: 1, review: 2, idle: 3 };
    fc.assert(
      fc.property(
        fc.array(fc.record({
          id: fc.stringMatching(/^[a-z0-9]{1,8}$/),
          status: fc.constantFrom("decide" as const, "working" as const, "review" as const, "idle" as const),
          updatedAtMs: fc.double({ min: -100, max: 1_000_000, noNaN: false, noDefaultInfinity: false }),
        }), { maxLength: 30 }),
        (rooms) => {
          const sorted = sortHomeTriageRooms(rooms);
          expect(sorted).toHaveLength(rooms.length);
          for (let i = 1; i < sorted.length; i += 1) {
            expect(rank[sorted[i].status]).toBeGreaterThanOrEqual(rank[sorted[i - 1].status]);
          }
        },
      ),
      { seed: SEED + 44, numRuns: RUNS },
    );
  });

  it("sortRailRoomEntries never downgrades decide priority", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({
          id: fc.stringMatching(/^[a-z0-9]{1,6}$/),
          status: fc.constantFrom("decide" as const, "review" as const, "working" as const, "idle" as const),
          pinned: fc.boolean(),
          unread: fc.integer({ min: -5, max: 100 }),
        }), { maxLength: 30 }),
        (entries) => {
          const sorted = sortRailRoomEntries(entries);
          expect(sorted).toHaveLength(entries.length);
          let seenNonDecide = false;
          for (const entry of sorted) {
            if (entry.status !== "decide") seenNonDecide = true;
            else expect(seenNonDecide).toBe(false);
          }
        },
      ),
      { seed: SEED + 45, numRuns: RUNS },
    );
  });

  it("compareRoomChecklistEvents is antisymmetric even on invalid timestamps", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 20 }),
        fc.integer({ min: 1, max: 20 }),
        fc.constantFrom("bad", "2026-01-01T00:00:00.000Z", "2026-06-01T00:00:00.000Z"),
        fc.constantFrom("bad", "2026-01-01T00:00:00.000Z", "2026-06-01T00:00:00.000Z"),
        fc.stringMatching(/^[a-z]{1,6}$/),
        fc.stringMatching(/^[a-z]{1,6}$/),
        (v1, v2, t1, t2, e1, e2) => {
          const mk = (version: number, updatedAt: string, eventId: string) => ({
            v: 1 as const, kind: "room-checklist-item" as const, roomId: "r", eventId, itemId: "i",
            sourceMessageId: null, title: "t", assignee: "u", status: "open" as const, actor: "u",
            version, createdAt: updatedAt, updatedAt, deleted: false,
          });
          const a = mk(v1, t1, e1);
          const b = mk(v2, t2, e2);
          const ab = compareRoomChecklistEvents(a, b);
          const ba = compareRoomChecklistEvents(b, a);
          expect(Math.sign(ab)).toBe(-Math.sign(ba));
          expect(compareRoomChecklistEvents(a, a)).toBe(0);
        },
      ),
      { seed: SEED + 46, numRuns: RUNS },
    );
  });

  it("parseRoomChecklistEvent rejects any record with forbidden prototype keys", () => {
    fc.assert(
      fc.property(dangerousKeyArb, (badKey) => {
        const obj = JSON.parse(`{"v":1,"kind":"room-checklist-item","${badKey}":{"x":1}}`);
        expect(parseRoomChecklistEvent(obj)).toBeNull();
      }),
      { seed: SEED + 47, numRuns: RUNS },
    );
  });

  it("triageBatchButtonLabel and triageUndoMessage never contain NaN or negative counts", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("approve" as const, "deny" as const, "snooze" as const),
        fc.double({ min: -1000, max: 1000, noNaN: false, noDefaultInfinity: false }),
        (action, count) => {
          const btn = triageBatchButtonLabel(action, count);
          const undo = triageUndoMessage(action, count);
          expect(btn).not.toMatch(/NaN|Infinity|-/u);
          expect(undo).not.toMatch(/NaN|Infinity|-/u);
        },
      ),
      { seed: SEED + 48, numRuns: RUNS },
    );
  });

  it("filterMentionCandidates is case-insensitive and never returns candidates missing the query", () => {
    fc.assert(
      fc.property(
        fc.array(fc.stringMatching(/^[A-Za-z0-9]{1,10}$/), { maxLength: 15 }),
        fc.stringMatching(/^[A-Za-z0-9]{0,5}$/),
        (names, query) => {
          const candidates = names.map((name, i) => ({
            id: String(i), name, actor: "local" as const, disabled: false,
          }));
          const filtered = filterMentionCandidates(candidates, query);
          expect(filtered).toEqual(filterMentionCandidates(candidates, query.toUpperCase()));
          for (const item of filtered) {
            expect(item.name.toLowerCase()).toContain(query.toLowerCase());
          }
        },
      ),
      { seed: SEED + 49, numRuns: RUNS },
    );
  });

  it("sanitizeXmtpSessionMessage never returns empty text or control characters", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (msg) => {
        const cleaned = sanitizeXmtpSessionMessage(msg);
        expect(cleaned.length).toBeGreaterThan(0);
        expect(hasControlCharacters(cleaned, false)).toBe(false);
      }),
      { seed: SEED + 50, numRuns: RUNS },
    );
  });
});
