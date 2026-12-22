// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  FORBIDDEN_OBJECT_KEYS,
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
  hasForbiddenOwnKey,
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
  safeStorageKey,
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
} from "./e2eeStorageAndTriageInvariants";
import {
  AES_GCM_IV_BYTES,
  AES_GCM_TAG_BYTES,
  CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
  MAX_CHUNKED_ATTACHMENT_CHUNKS,
  asRecord,
  bytesToBase64Url,
  chunkInitializationVector,
  expectedChunkCount,
  expectedChunkPlaintextBytes,
  parseChunkedAttachmentFrame,
  serializeChunkedAttachmentFrame,
  validateManifestRecord,
} from "../lib/encryptedAttachmentChunkFormat";
import {
  clearChunkedAttachmentTransferState,
  getChunkedAttachmentReception,
  ingestChunkedAttachmentFrames,
  registerOutboundChunkedAttachment,
} from "../lib/encryptedAttachmentChunkTransfers";
import {
  encryptChunkedXmtpAttachment,
  readChunkedAttachmentManifest,
  decryptStoredChunkedXmtpAttachment,
} from "../lib/encryptedAttachmentChunkCrypto";
import {
  isValidChunkByteSize as reexportedIsValidChunkByteSize,
  isValidChunkCiphertextLength as reexportedIsValidChunkCiphertextLength,
  isValidChunkCount as reexportedIsValidChunkCount,
  isValidChunkIndex as reexportedIsValidChunkIndex,
} from "../lib/encryptedAttachmentChunks";
import {
  openEncryptedDraft,
  purgeDraftsForIdentity,
  retireUnencryptedDraftIdentity,
} from "../lib/encryptedDrafts";
import {
  loadEncryptedRoomChecklist,
  roomChecklistStorageKey,
  saveEncryptedRoomChecklist,
} from "../lib/encryptedRoomChecklist";
import { describeEnvelope } from "../lib/envelopeView";
import { formatInviteAcceptError, pairingCountdown } from "../lib/localHelper";
import { clearLocalPref, parseLocalPrefs } from "../lib/localPrefs";
import { ownerConsoleUrl } from "../lib/ownerConsole";
import { sanitizeXmtpSessionMessage, xmtpSessionReducer } from "../lib/domain/xmtpSession";
import {
  describeEncryptionTrust,
  formatPinnedSummary,
  hasEncryptionJargon,
  roomSearchEmptyHint,
  sortDrawerAssistants,
  sortDrawerHumans,
  wrapSearchResultIndex,
} from "../lib/domain/roomHeaderTrust";
import {
  assessPassphraseStrength,
  classifyPasswordChangeError,
  formatRecoveryTimestampLabel,
  hasPrivacyJargon,
  sanitizeAccountLabel,
} from "../lib/domain/privacySettings";
import {
  assessUnlockPassphraseStrength,
  classifySharedPreviewMessage,
  hasEngineeringJargon,
  sanitizePlainTrustCopy,
  sortHomeTriageRooms,
} from "../lib/domain/homePrivacyTrust";
import { escalateRiskTier as domainEscalateRiskTier, riskTierOf, splitBatchByRisk } from "../lib/domain/riskTier";
import { pendingRequestsFrom } from "../lib/domain/pendingRequests";
import {
  toggleTriageSelection,
  triageBatchButtonLabel,
  triageUndoMessage,
} from "../lib/domain/triageActions";
import {
  buildHomeRoomPulseItems,
  buildRecentCompletionItems,
  buildRecentRoomActivityItems,
} from "../lib/domain/homeTriage";
import { dedupeDecisionRequests, scrubEngineeringJargon } from "../lib/domain/decisionStream";
import { filterMentionCandidates, mentionCandidatesFrom, parseMentionQuery } from "../lib/domain/mentions";
import {
  enqueuePendingAttachment,
  sortRailRoomEntries,
  summarizeRailBadgeCounts,
  truncateDiffLineSafe,
  wrapMenuIndex,
} from "../lib/domain/composerInteraction";
import { deriveDisplayMessages } from "../lib/domain/displayMessages";
import {
  isSafeMarkdownHref,
  parseMessageTimestamp,
  summarizeInspectorTabs,
} from "../lib/domain/messageReadingFlow";
import {
  compareRoomChecklistEvents,
  normalizeChecklistTitle,
  parseRoomChecklistEvent,
  sortRoomChecklistItems,
} from "../lib/domain/roomChecklist";
import { MAX_ENCRYPTED_ATTACHMENT_BYTES } from "../lib/xmtpAttachments";

type FullStorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem" | "key" | "length">;

function throwingStorage(): FullStorageLike {
  return {
    get length(): number {
      throw new Error("storage disabled");
    },
    key(): string | null {
      throw new Error("storage disabled");
    },
    getItem(): string | null {
      throw new Error("storage disabled");
    },
    setItem(): void {
      throw new DOMException("QuotaExceededError", "QuotaExceededError");
    },
    removeItem(): void {
      throw new Error("storage disabled");
    },
  };
}

function fakeStorage(seed: Record<string, string> = {}): FullStorageLike & { map: Map<string, string> } {
  const map = new Map(Object.entries(seed));
  return {
    map,
    get length() {
      return map.size;
    },
    key(index: number) {
      return [...map.keys()][index] ?? null;
    },
    getItem(key: string) {
      return map.get(key) ?? null;
    },
    setItem(key: string, value: string) {
      map.set(key, value);
    },
    removeItem(key: string) {
      map.delete(key);
    },
  };
}

beforeEach(() => {
  clearChunkedAttachmentTransferState();
});

afterEach(() => {
  localStorage.clear();
});

describe("prototype-pollution guards & safe JSON parsing", () => {
  it.each(["__proto__", "constructor", "prototype"])("FORBIDDEN_OBJECT_KEYS includes %s", (key) => {
    expect(FORBIDDEN_OBJECT_KEYS.has(key)).toBe(true);
  });

  it("detects own forbidden keys without tripping on clean objects", () => {
    expect(hasForbiddenOwnKey({ a: 1 })).toBe(false);
    expect(hasForbiddenOwnKey(JSON.parse('{"__proto__":{"polluted":true}}'))).toBe(true);
    expect(hasForbiddenOwnKey({ constructor: "evil" })).toBe(true);
    expect(hasForbiddenOwnKey({ prototype: {} })).toBe(true);
  });

  it.each([
    ["null", null],
    ["undefined", undefined],
    ["array", []],
    ["string", "hi"],
    ["number", 42],
    ["boolean", true],
    ["date", new Date()],
    ["map", new Map()],
    ["regexp", /abc/],
    ["proto key", JSON.parse('{"__proto__":{}}')],
    ["constructor key", JSON.parse('{"constructor":{}}')],
    ["prototype key", JSON.parse('{"prototype":{}}')],
  ])("isSafePlainRecord rejects %s", (_label, candidate) => {
    expect(isSafePlainRecord(candidate)).toBe(false);
  });

  it("isSafePlainRecord accepts plain and null-prototype objects", () => {
    expect(isSafePlainRecord({})).toBe(true);
    expect(isSafePlainRecord({ ok: true })).toBe(true);
    expect(isSafePlainRecord(Object.create(null))).toBe(true);
  });

  it("toSafeNullProtoRecord strips dangerous keys and preserves safe ones", () => {
    const raw = JSON.parse('{"ok":1,"__proto__":{"x":1},"constructor":"bad","prototype":2}');
    const safe = toSafeNullProtoRecord(raw);
    expect(Object.getPrototypeOf(safe)).toBeNull();
    expect(safe.ok).toBe(1);
    expect(Object.keys(safe)).toEqual(["ok"]);
  });

  it.each([null, undefined, [], "str", 123])("toSafeNullProtoRecord returns empty object for %p", (input) => {
    const safe = toSafeNullProtoRecord(input);
    expect(Object.keys(safe)).toEqual([]);
  });

  it.each([
    "",
    "{bad",
    '{"__proto__":{"admin":true}}',
    '{"nested":{"constructor":{"prototype":{}}}}',
    '[{"prototype":true}]',
    '{"a":{"b":{"c":1}}}',
  ])("parseSafeJsonValue rejects invalid/polluted/deep JSON: %s", (raw) => {
    const result = parseSafeJsonValue(raw, 1);
    expect(result.ok).toBe(false);
  });

  it("parseSafeJsonValue accepts valid JSON objects and arrays within depth limit", () => {
    expect(parseSafeJsonValue('{"a":[1,2,{"b":"c"}]}', 8)).toEqual({
      ok: true,
      value: { a: [1, 2, { b: "c" }] },
    });
  });

  it.each([
    "[]",
    '"str"',
    "42",
    "null",
    "true",
    '{"__proto__":{}}',
    "{broken",
  ])("parseSafeJsonObject returns null for non-object or polluted JSON: %s", (raw) => {
    expect(parseSafeJsonObject(raw)).toBeNull();
  });

  it("parseSafeJsonObject returns clean object", () => {
    expect(parseSafeJsonObject('{"v":1,"ok":true}')).toEqual({ v: 1, ok: true });
  });
});

describe("numeric, integer & timestamp invariants", () => {
  it.each([0, 1, 1024, Number.MAX_SAFE_INTEGER])("isSafeNonNegativeInteger accepts %d", (v) => {
    expect(isSafeNonNegativeInteger(v)).toBe(true);
  });

  it.each([-1, -100, 1.5, NaN, Infinity, -Infinity, "1", null, undefined, Number.MAX_SAFE_INTEGER + 1])(
    "isSafeNonNegativeInteger rejects %p",
    (v) => {
      expect(isSafeNonNegativeInteger(v)).toBe(false);
    },
  );

  it.each([
    [0, 0],
    [12.9, 12],
    [-1, null],
    [NaN, null],
    [Infinity, null],
    ["10", null],
  ])("toSafeNonNegativeIntOrNull(%p) => %p", (input, expected) => {
    expect(toSafeNonNegativeIntOrNull(input)).toBe(expected);
  });

  it.each([
    [-5, undefined, 0],
    [NaN, undefined, 0],
    [Infinity, undefined, 0],
    [3.8, undefined, 3],
    [10, 5, 5],
    [10, 0, 0],
    [4, 10, 4],
  ])("clampNonNegativeInt(%p, %p) => %d", (val, max, expected) => {
    expect(clampNonNegativeInt(val, max)).toBe(expected);
  });

  it.each([
    [NaN, 10, 1, undefined, 10],
    [0, 10, 1, undefined, 10],
    [-3, 10, 1, undefined, 10],
    [5.9, 10, 1, undefined, 5],
    [25, 10, 1, 20, 20],
    [2, 10, 5, 20, 10],
  ])("clampPositiveInt(%p, %d, %d, %p) => %d", (val, fb, min, max, expected) => {
    expect(clampPositiveInt(val, fb, min, max)).toBe(expected);
  });

  it.each([
    ["2026-12-21T00:00:00.000Z", Date.parse("2026-12-21T00:00:00.000Z")],
    [12345, 12345],
    [0, 0],
    ["", null],
    ["   ", null],
    ["not-a-date", null],
    [NaN, null],
    [Infinity, null],
    [null, null],
    [undefined, null],
  ])("parseFiniteTimestampOrNull(%p) => %p", (input, expected) => {
    expect(parseFiniteTimestampOrNull(input)).toBe(expected);
  });

  it.each(["bad", "", null, undefined, NaN, -Infinity])("parseFiniteTimestampMs(%p) falls back to 0", (input) => {
    expect(parseFiniteTimestampMs(input)).toBe(0);
  });

  it.each([
    [-1, 0],
    [0, 0],
    [NaN, 0],
    [Infinity, 0],
    ["123", 0],
    [100, 100],
  ])("toSafePositiveTimestamp(%p) => %d", (input, expected) => {
    expect(toSafePositiveTimestamp(input)).toBe(expected);
  });

  it.each([
    [0, 5, 0],
    [5, 5, 0],
    [-1, 5, 4],
    [-6, 5, 4],
    [NaN, 5, 0],
    [0, 0, -1],
    [0, -3, -1],
    [0, NaN, -1],
  ])("wrapCyclicIndex(%p, %p) => %d", (idx, len, expected) => {
    expect(wrapCyclicIndex(idx, len)).toBe(expected);
  });
});

describe("chunked attachment boundary & crypto invariants", () => {
  it("re-exports invariant helpers from barrel module", () => {
    expect(reexportedIsValidChunkByteSize).toBe(isValidChunkByteSize);
    expect(reexportedIsValidChunkCiphertextLength).toBe(isValidChunkCiphertextLength);
    expect(reexportedIsValidChunkCount).toBe(isValidChunkCount);
    expect(reexportedIsValidChunkIndex).toBe(isValidChunkIndex);
  });

  it.each([
    [0, true],
    [1, true],
    [MAX_ENCRYPTED_ATTACHMENT_BYTES, true],
    [MAX_ENCRYPTED_ATTACHMENT_BYTES + 1, false],
    [-1, false],
    [1.5, false],
    [NaN, false],
    [Infinity, false],
  ])("isValidChunkByteSize(%p) => %s", (size, expected) => {
    expect(isValidChunkByteSize(size, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(expected);
  });

  it.each([
    [0, true],
    [1, true],
    [MAX_CHUNKED_ATTACHMENT_CHUNKS, true],
    [MAX_CHUNKED_ATTACHMENT_CHUNKS + 1, false],
    [-1, false],
    [2.2, false],
    [NaN, false],
  ])("isValidChunkCount(%p) => %s", (count, expected) => {
    expect(isValidChunkCount(count, MAX_CHUNKED_ATTACHMENT_CHUNKS)).toBe(expected);
  });

  it.each([
    [0, 4, true],
    [3, 4, true],
    [4, 4, false],
    [-1, 4, false],
    [0, 0, false],
    [1.1, 4, false],
    [NaN, 4, false],
  ])("isValidChunkIndex(%p, %p) => %s", (idx, limit, expected) => {
    expect(isValidChunkIndex(idx, limit)).toBe(expected);
  });

  it("computeExpectedChunkCount rejects bad sizes and zero chunk size", () => {
    expect(computeExpectedChunkCount(0, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(0);
    expect(computeExpectedChunkCount(1, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(1);
    expect(computeExpectedChunkCount(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 1, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(2);
    expect(computeExpectedChunkCount(-1, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
    expect(computeExpectedChunkCount(MAX_ENCRYPTED_ATTACHMENT_BYTES + 1, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
    expect(computeExpectedChunkCount(100, 0, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
  });

  it("computeExpectedChunkPlaintextBytes handles exact boundaries and rejects OOB indices", () => {
    const size = CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 17;
    expect(computeExpectedChunkPlaintextBytes(size, 0, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
    expect(computeExpectedChunkPlaintextBytes(size, 1, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBe(17);
    expect(computeExpectedChunkPlaintextBytes(size, 2, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
    expect(computeExpectedChunkPlaintextBytes(size, -1, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
    expect(computeExpectedChunkPlaintextBytes(0, 0, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES)).toBeNull();
  });

  it.each([
    [AES_GCM_TAG_BYTES - 1, false],
    [AES_GCM_TAG_BYTES, true],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + AES_GCM_TAG_BYTES, true],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + AES_GCM_TAG_BYTES + 1, false],
    [-1, false],
    [NaN, false],
  ])("isValidChunkCiphertextLength(%p) => %s", (len, expected) => {
    expect(isValidChunkCiphertextLength(len, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, AES_GCM_TAG_BYTES)).toBe(expected);
  });

  it("isValidIvLength accepts only exact Uint8Array length", () => {
    expect(isValidIvLength(new Uint8Array(AES_GCM_IV_BYTES), AES_GCM_IV_BYTES)).toBe(true);
    expect(isValidIvLength(new Uint8Array(AES_GCM_IV_BYTES - 1), AES_GCM_IV_BYTES)).toBe(false);
    expect(isValidIvLength(new Uint8Array(AES_GCM_IV_BYTES + 1), AES_GCM_IV_BYTES)).toBe(false);
    expect(isValidIvLength(null, AES_GCM_IV_BYTES)).toBe(false);
    expect(isValidIvLength(new Uint8Array(12), 0)).toBe(false);
  });

  it.each(["", "ab", "abcd", "ABC_-09", "a-b_cd"])("isValidBase64UrlString accepts %s", (s) => {
    expect(isValidBase64UrlString(s)).toBe(true);
  });

  it.each(["a", "abcde", "ab+c", "ab/c", "ab=c", "ab cd", null, 123])("isValidBase64UrlString rejects %p", (s) => {
    expect(isValidBase64UrlString(s)).toBe(false);
  });

  it("constantTimeEqualStrings matches exact strings only", () => {
    expect(constantTimeEqualStrings("abc", "abc")).toBe(true);
    expect(constantTimeEqualStrings("abc", "abd")).toBe(false);
    expect(constantTimeEqualStrings("abc", "ab")).toBe(false);
    expect(constantTimeEqualStrings("", "")).toBe(true);
  });

  it.each([
    ["ok-id-1", 96, true],
    ["", 96, false],
    ["   ", 96, false],
    ["a\u0000b", 96, false],
    ["a\nb", 96, false],
    ["x".repeat(97), 96, false],
    [null, 96, false],
  ])("isSafeStorageToken(%p, %d) => %s", (token, max, expected) => {
    expect(isSafeStorageToken(token, max)).toBe(expected);
  });

  it("chunk format rejects prototype pollution, bad IVs, control chars, and OOB chunk indices", () => {
    expect(asRecord(JSON.parse('{"__proto__":{"pwn":true}}'))).toBeNull();
    expect(() => chunkInitializationVector(new Uint8Array(8), 0)).toThrow();
    expect(() => chunkInitializationVector(new Uint8Array(AES_GCM_IV_BYTES), -1)).toThrow();
    expect(() => chunkInitializationVector(new Uint8Array(AES_GCM_IV_BYTES), MAX_CHUNKED_ATTACHMENT_CHUNKS)).toThrow();
    expect(expectedChunkCount(0)).toBe(0);
    expect(expectedChunkPlaintextBytes(100, -1)).toBe(0);
    expect(expectedChunkPlaintextBytes(100, 1)).toBe(0);
    expect(() => serializeChunkedAttachmentFrame({
      attachmentId: "bad\u0000id",
      index: 0,
      ciphertext: new Uint8Array(AES_GCM_TAG_BYTES),
    })).toThrow();
    expect(() => serializeChunkedAttachmentFrame({
      attachmentId: "ok-id",
      index: 0,
      ciphertext: new Uint8Array(AES_GCM_TAG_BYTES - 1),
    })).toThrow();
    const pollutedFrame = 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"id","index":0,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA","__proto__":{"bad":1}}';
    expect(parseChunkedAttachmentFrame(pollutedFrame)).toBeNull();
    const shortCtFrame = `MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"id","index":0,"ciphertext":"${bytesToBase64Url(new Uint8Array(4))}"}`;
    expect(parseChunkedAttachmentFrame(shortCtFrame)).toBeNull();
    expect(validateManifestRecord(JSON.parse('{"v":1,"kind":"encrypted-attachment-manifest","__proto__":{"x":1}}'))).toBeNull();
  });

  it("chunk transfers reject invalid attachmentId, OOB byteSize, and clamp send progress", () => {
    expect(() => registerOutboundChunkedAttachment({
      attachmentId: "bad\nid",
      fileName: "a.bin",
      byteSize: 16,
      chunks: [new Uint8Array(32)],
    })).toThrow();
    expect(() => registerOutboundChunkedAttachment({
      attachmentId: "valid-id",
      fileName: "a.bin",
      byteSize: MAX_ENCRYPTED_ATTACHMENT_BYTES + 1,
      chunks: [new Uint8Array(32)],
    })).toThrow();
    expect(ingestChunkedAttachmentFrames([
      { content: `MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"bad\\u0000id","index":0,"ciphertext":"${bytesToBase64Url(new Uint8Array(32))}"}` },
    ]).ingestedCount).toBe(0);
    expect(getChunkedAttachmentReception("bad\u0000id").seen).toBe(false);
  });

  it("encryptChunkedXmtpAttachment round-trips after hardening and rejects control-char ids", async () => {
    const payload = new Uint8Array(256).fill(0x5a);
    await expect(encryptChunkedXmtpAttachment({
      attachmentId: "bad\u0000id",
      fileName: "doc.bin",
      bytes: payload,
    })).rejects.toThrow();

    const encrypted = await encryptChunkedXmtpAttachment({
      attachmentId: "wave217c-ok",
      fileName: "report.bin",
      mimeType: "application/octet-stream",
      bytes: payload,
    });
    const manifest = await readChunkedAttachmentManifest({
      envelope: encrypted.envelope,
      key: encrypted.key,
    });
    expect(manifest?.attachmentId).toBe("wave217c-ok");
    registerOutboundChunkedAttachment({
      attachmentId: encrypted.manifest.attachmentId,
      fileName: encrypted.manifest.fileName,
      byteSize: encrypted.manifest.byteSize,
      chunks: encrypted.chunks,
    });
    const decrypted = await decryptStoredChunkedXmtpAttachment({
      manifest: encrypted.manifest,
      key: encrypted.key,
    });
    expect(decrypted.bytes).toEqual(payload);
  });
});

describe("fault-tolerant localStorage & loopback clients", () => {
  it("safe storage helpers never throw on quota-exceeded or disabled storage", () => {
    const broken = throwingStorage();
    expect(safeStorageLength(broken)).toBe(0);
    expect(safeStorageKey(broken, 0)).toBeNull();
    expect(safeStorageGetItem(broken, "k")).toBeNull();
    expect(safeStorageSetItem(broken, "k", "v")).toBe(false);
    expect(safeStorageRemoveItem(broken, "k")).toBe(false);
    expect(safeStorageLength(undefined)).toBe(0);
    expect(safeStorageKey(fakeStorage({ a: "1" }), -1)).toBeNull();
  });

  it("encryptedDrafts handles throwing storage gracefully without leaking plaintext", () => {
    const broken = throwingStorage();
    expect(purgeDraftsForIdentity("0xabc", broken)).toBe(0);
    expect(retireUnencryptedDraftIdentity("0xabc", broken)).toBe(0);
    const storage = fakeStorage({
      "mapr-draft-v1:r1:0xabc": '{"__proto__":{"polluted":true},"v":2,"g":0}',
    });
    const draft = openEncryptedDraft({ roomId: "r1", identityAddress: "0xabc" }, "secret-mat", storage);
    expect(draft?.text).toBe("");
    draft?.close();
  });

  it("encryptedRoomChecklist rejects polluted JSON records and saves safely on broken storage", async () => {
    const scope = { roomId: "rc-1", identityAddress: "0x0001" };
    localStorage.setItem(roomChecklistStorageKey(scope), '{"v":1,"iv":"0x01","ct":"0x02","__proto__":{"x":1}}');
    expect(await loadEncryptedRoomChecklist({ ...scope, keyMaterial: "mat" })).toBeNull();
    expect(localStorage.getItem(roomChecklistStorageKey(scope))).toBeNull();
    expect(await saveEncryptedRoomChecklist({
      ...scope,
      keyMaterial: "mat",
      items: [{
        id: "i1",
        title: "核对",
        assigneeLabel: "我",
        status: "doing",
        createdAt: "2026-12-21T00:00:00.000Z",
        updatedAt: "2026-12-21T00:00:00.000Z",
      }],
      storage: throwingStorage(),
    })).toBe(false);
  });

  it("envelopeView drops prototype keys and strips control characters", () => {
    const polluted = 'MAPR1 {"kind":"denial","reason":"owner_denied","__proto__":{"evil":true}}';
    expect(describeEnvelope(polluted)).toBe("【无法识别的结构化消息】");
    const ctrl = 'MAPR1 {"kind":"task","to":"0x1234567890abcdef","goal":"检查\\u0000清单","round":2}';
    expect(describeEnvelope(ctrl)).toBe("【派单】向 0x1234…cdef 派发任务：检查清单（第 2 轮）");
    const nanRound = 'MAPR1 {"kind":"task","to":"0x1234567890abcdef","goal":"任务","round":null}';
    expect(describeEnvelope(nanRound)).toContain("第  轮");
  });

  it("localPrefs rejects control chars in IDs and polluted JSON arrays", () => {
    expect(parseLocalPrefs('[{"v":1,"kind":"pin","roomId":"r\\u00001","at":1}]')).toEqual([]);
    expect(parseLocalPrefs('[{"v":1,"kind":"pin","roomId":"r1","at":1,"__proto__":{"x":1}}]')).toEqual([]);
    expect(parseLocalPrefs('[{"v":1,"kind":"pin","roomId":"r1","messageId":"m\\n1","at":1}]')).toEqual([]);
    const storage = throwingStorage();
    expect(() => clearLocalPref({ roomId: "r1", identityAddress: "0x1" }, storage)).not.toThrow();
  });

  it("localHelper clamps invalid countdown values and strips control chars from errors", () => {
    expect(pairingCountdown(-10)).toBe("有效期剩余 00:00");
    expect(pairingCountdown(NaN)).toBe("有效期剩余 00:00");
    expect(pairingCountdown(125.9)).toBe("有效期剩余 02:05");
    expect(formatInviteAcceptError(new Error("链接\u0000已失效"))).toBe("链接已失效");
  });

  it.each([0, -1, 65536, 8791.5, NaN, Infinity, "8791"])("isValidLoopbackPort rejects %p", (port) => {
    expect(isValidLoopbackPort(port)).toBe(false);
    expect(() => ownerConsoleUrl(port as number, "/api/state")).toThrow();
  });

  it.each([1, 8791, 65535])("isValidLoopbackPort accepts %d", (port) => {
    expect(isValidLoopbackPort(port)).toBe(true);
    expect(ownerConsoleUrl(port, "/api/state")).toBe(`http://127.0.0.1:${port}/api/state`);
  });

  it.each(["api/state", "//evil.com/x", "/a\\b", "/a\u0000b", "/a\nb", ""])("isSafeLoopbackPath rejects %p", (p) => {
    expect(isSafeLoopbackPath(p)).toBe(false);
    expect(() => ownerConsoleUrl(8791, p)).toThrow();
  });
});

describe("privacy, trust, risk, @mentions, triage & reading invariants", () => {
  it("strips control characters while honoring preserveWhitespace flag", () => {
    expect(hasControlCharacters("a\u0000b", true)).toBe(true);
    expect(hasControlCharacters("a\nb", true)).toBe(false);
    expect(hasControlCharacters("a\nb", false)).toBe(true);
    expect(stripControlCharacters("hi\u0000\n\tthere\u007f", true)).toBe("hi\n\tthere");
    expect(stripControlCharacters("hi\u0000\n\tthere\u007f", false)).toBe("hithere");
    expect(collapseSafeText("  a\u0000\nb   c  ", 5)).toBe("ab c");
  });

  it("truncates by Unicode code points without breaking surrogate pairs", () => {
    expect(truncateCodePointsSafe("a😀b😀c", 3)).toEqual({ text: "a😀b…", truncated: true });
    expect(truncateCodePointsSafe("a😀b", 3)).toEqual({ text: "a😀b", truncated: false });
    expect(truncateDiffLineSafe("x🚀y🚀z", 3)).toEqual({ text: "x🚀y…", truncated: true });
  });

  it("monotonic risk lattice never downgrades high risk", () => {
    expect(riskTierRank("low")).toBe(0);
    expect(riskTierRank("medium")).toBe(1);
    expect(riskTierRank("high")).toBe(2);
    expect(escalateRiskTier("high", "low")).toBe("high");
    expect(escalateRiskTier("high", "medium")).toBe("high");
    expect(escalateRiskTier("low", "high")).toBe("high");
    expect(escalateRiskTier("medium", "low")).toBe("medium");
    expect(domainEscalateRiskTier("high", "low")).toBe("high");
    expect(domainEscalateRiskTier("unknown", "medium")).toBe("medium");
    expect(riskTierOf("high")).toBe("high");
    const split = splitBatchByRisk([
      { id: "1", riskLevel: "low" },
      { id: "2", riskLevel: "high" },
      { id: "3", riskLevel: "medium" },
    ]);
    expect(split.solo.map((i) => i.id)).toEqual(["2"]);
    expect(split.batchable.map((i) => i.id)).toEqual(["1", "3"]);
  });

  it("parseTrailingMentionToken is linear-time and clamps cursors safely", () => {
    const huge = `${"a".repeat(20_000)} @Codex`;
    expect(parseTrailingMentionToken(huge)).toEqual({ query: "Codex", start: 20_001, end: huge.length });
    expect(parseMentionQuery("请 @Codex 继续", 6)).toEqual({ query: "Cod", start: 2, end: 6 });
    expect(parseMentionQuery("me@example.com")).toBeNull();
    expect(parseMentionQuery("@a", NaN)).toEqual({ query: "a", start: 0, end: 2 });
    expect(parseMentionQuery("@a", -5)).toBeNull();
    expect(parseMentionQuery("@a", 999)).toEqual({ query: "a", start: 0, end: 2 });
    const noisy = `${"@".repeat(50_000)}foo`;
    expect(parseMentionQuery(noisy)).toBeNull();
  });

  it("mentions filter case-insensitively and parse safely", () => {
    const candidates = mentionCandidatesFrom([
      { seat_id: "s1", room_id: "r", agent_user_id: "a1", owner_user_id: "o", agent_display_name: "Codex", kind: "codex", xmtp_address: "", group_status: "added" },
      { seat_id: "s2", room_id: "r", agent_user_id: "a2", owner_user_id: "o", agent_display_name: "Codex", kind: "codex", xmtp_address: "", group_status: "added" },
    ], []);
    expect(candidates.map((c) => c.name)).toEqual(["全体", "Codex"]);
    expect(filterMentionCandidates(candidates, "COD\u0000")).toHaveLength(1);
    expect(normalizeLookupKey("  Ab\u0000C  ")).toBe("abc");
  });

  it("dedupe helpers preserve first-seen order", () => {
    expect(dedupePreservingOrder(["a", "b", "a", "c", "b"])).toEqual(["a", "b", "c"]);
    expect(dedupeByKeyPreservingOrder([{ k: 1, v: "a" }, { k: 1, v: "b" }, { k: 2, v: "c" }], (x) => x.k))
      .toEqual([{ k: 1, v: "a" }, { k: 2, v: "c" }]);
  });

  it("stable sorting handles NaN ranks and deterministic string tie-breaks", () => {
    expect(stableCompareStrings("a", "b")).toBe(-1);
    expect(stableCompareStrings("a", "a")).toBe(0);
    expect(stableCompareStrings("b", "a")).toBe(1);
    const sorted = stableSortByRank([{ id: "x", r: NaN }, { id: "a", r: 1 }, { id: "b", r: 1 }, { id: "c", r: 0 }], (i) => i.r);
    expect(sorted.map((i) => i.id)).toEqual(["c", "a", "b", "x"]);
  });

  it("xmtpSession sanitizes control chars in error messages and keeps reducer semantics", () => {
    expect(sanitizeXmtpSessionMessage("连不上\u0000房间")).toBe("连不上房间");
    expect(sanitizeXmtpSessionMessage("\u0000\n")).toBe("加密连接遇到问题，请重试。");
    expect(xmtpSessionReducer({ kind: "locked" }, { type: "ready", groupId: "g1" })).toEqual({ kind: "locked" });
    expect(xmtpSessionReducer({ kind: "connecting" }, { type: "ready", groupId: "g1" })).toEqual({ kind: "ready", groupId: "g1" });
  });

  it("roomHeaderTrust has zero jargon, wraps indices, strips control chars, and tie-breaks deterministically", () => {
    for (const input of [
      { encrypted: true, ready: true },
      { encrypted: true, ready: false, connecting: true },
      { encrypted: true, ready: false, needsKeyConfirm: true },
      { encrypted: true, ready: false },
      { encrypted: false, ready: true },
    ]) {
      const summary = describeEncryptionTrust(input);
      expect(hasEncryptionJargon(summary.title)).toBe(false);
      expect(hasEncryptionJargon(summary.subtitle)).toBe(false);
      expect(hasEncryptionJargon(summary.audienceLine)).toBe(false);
    }
    expect(roomSearchEmptyHint("a\u0000b", true)).toContain("ab");
    expect(formatPinnedSummary("张\u0000三", "内\u0007容")).toEqual({ sender: "张三", excerpt: "内容", truncated: false });
    expect(wrapSearchResultIndex(0, -1, 3)).toBe(2);
    expect(wrapSearchResultIndex(2, 1, 3)).toBe(0);
    expect(sortDrawerHumans([
      { id: "h2", name: "小明", online: true },
      { id: "h1", name: "小明", online: true },
    ]).map((h) => h.id)).toEqual(["h1", "h2"]);
    expect(sortDrawerAssistants([
      { id: "a2", name: "助手", origin: "cloud", workState: "idle", paused: false },
      { id: "a1", name: "助手", origin: "cloud", workState: "idle", paused: false },
    ]).map((a) => a.id)).toEqual(["a1", "a2"]);
  });

  it("privacySettings and homePrivacyTrust guard minLength, timestamps, and control chars", () => {
    expect(assessPassphraseStrength("12345", -10).meetsMinimum).toBe(false);
    expect(assessPassphraseStrength("12345", NaN).meetsMinimum).toBe(false);
    expect(assessUnlockPassphraseStrength("12345", 0).meetsMinimum).toBe(false);
    expect(formatRecoveryTimestampLabel(-1)).toBe("尚未完成演练");
    expect(formatRecoveryTimestampLabel(NaN)).toBe("尚未完成演练");
    expect(sanitizeAccountLabel("王\u0000达", "成员")).toBe("王达");
    expect(hasPrivacyJargon("XMTP")).toBe(true);
    expect(classifyPasswordChangeError("当前密码\u0000不正确").field).toBe("current");
    expect(hasEngineeringJargon("webhook")).toBe(true);
    expect(sanitizePlainTrustCopy("  正常\u0000标题  ", "默认")).toBe("正常标题");
    expect(classifySharedPreviewMessage({
      id: "m1",
      senderType: "agent",
      senderName: "小助\u0000手",
      content: "你好\u0007世界",
    })).toMatchObject({ senderLabel: "小助手", content: "你好世界" });
    expect(sortHomeTriageRooms([
      { id: "r2", status: "idle", updatedAtMs: NaN },
      { id: "r1", status: "decide", updatedAtMs: 10 },
    ]).map((r) => r.id)).toEqual(["r1", "r2"]);
  });

  it("pendingRequests, triageActions, homeTriage & decisionStream handle dupes, negative limits & control chars", () => {
    const reqs = pendingRequestsFrom([
      {
        id: "dup", token: "t1", kind: "agent", status: "pending", redeemer_address: "0x1",
        redeemer_user_id: null, agent_user_id: null, seat_id: null, approved_scopes: null,
        decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
      },
      {
        id: "dup", token: "t1", kind: "agent", status: "pending", redeemer_address: "0x1",
        redeemer_user_id: null, agent_user_id: null, seat_id: null, approved_scopes: null,
        decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
      },
    ], () => "助手\u0000甲");
    expect(reqs).toHaveLength(1);
    expect(reqs[0].displayName).toBe("助手甲");

    expect(toggleTriageSelection(["a", "a", "b"], "a")).toEqual(["b"]);
    expect(triageBatchButtonLabel("approve", -5)).toBe("同意");
    expect(triageUndoMessage("snooze", NaN)).toContain("0 条");

    const fakeSummary = {
      rooms: [{ id: "r1", name: "测试房" }],
      room_summaries: {
        r1: {
          role: "owner",
          seats: [],
          activity_summary: {
            items: [
              { id: "a1", kind: "task_completed", status: "completed", title: "完成 1", created_at: "2026-12-21T01:00:00Z" },
              { id: "a2", kind: "task_completed", status: "completed", title: "完成 2", created_at: "2026-12-21T02:00:00Z" },
            ],
          },
        },
      },
    } as unknown as Parameters<typeof buildRecentCompletionItems>[0];
    expect(buildRecentCompletionItems(fakeSummary, -1)).toEqual([]);
    expect(buildRecentRoomActivityItems(fakeSummary, NaN)).toEqual([]);
    expect(buildHomeRoomPulseItems(fakeSummary, -3)).toEqual([]);

    expect(scrubEngineeringJargon("XMTP\u0000消息 via webhook")).toBe("加密消息消息 via 回调通知");
    expect(dedupeDecisionRequests([reqs[0], reqs[0]])).toHaveLength(1);
  });

  it("composerInteraction, displayMessages, messageReadingFlow & roomChecklist enforce invariants", () => {
    expect(wrapMenuIndex(-1, 4)).toBe(3);
    expect(wrapMenuIndex(0, 0)).toBe(-1);
    expect(enqueuePendingAttachment([], { id: "1", fileName: "a.txt", byteSize: NaN }).kind).toBe("invalid");
    expect(sortRailRoomEntries([
      { id: "idle", status: "idle", pinned: false, unread: 0 },
      { id: "decide", status: "decide", pinned: false, unread: 0 },
    ]).map((e) => e.id)).toEqual(["decide", "idle"]);
    expect(summarizeRailBadgeCounts([
      { id: "r1", status: "idle", pinned: false, unread: -5 },
      { id: "r2", status: "idle", pinned: false, unread: NaN },
    ]).totalUnreadMessages).toBe(0);

    const msgs = deriveDisplayMessages({
      transport: "xmtp",
      messages: [{ id: "m1", senderInboxId: "in1", content: "hi", createdAt: "2026-12-21T00:00:00Z" }],
      inboxAddresses: { in1: "0xabc" },
      seats: [],
      roomId: "r1",
      myInboxId: "me",
      myUsername: "我",
      humanNames: new Map([["0xabc", "林\u0000小满"]]),
    });
    expect(msgs[0].sender_name).toBe("林小满");

    expect(parseMessageTimestamp("not-a-date")).toBeNull();
    expect(isSafeMarkdownHref("https://example.com\u0000/a")).toBe(false);
    expect(summarizeInspectorTabs({
      pendingCount: -2,
      assistantRows: [],
      checklist: { total: 0, doing: 0, needsReview: NaN, done: 0 } as unknown as Parameters<typeof summarizeInspectorTabs>[0]["checklist"],
    }).totalAttention).toBe(0);

    expect(normalizeChecklistTitle("标题\u0000测试")).toBe("标题测试");
    expect(parseRoomChecklistEvent(JSON.parse('{"v":1,"kind":"room-checklist-item","__proto__":{"x":1}}'))).toBeNull();
    expect(compareRoomChecklistEvents(
      { v: 1, kind: "room-checklist-item", roomId: "r", eventId: "a", itemId: "i", sourceMessageId: null, title: "t", assignee: "u", status: "open", actor: "u", version: 1, createdAt: "bad", updatedAt: "bad", deleted: false },
      { v: 1, kind: "room-checklist-item", roomId: "r", eventId: "b", itemId: "i", sourceMessageId: null, title: "t", assignee: "u", status: "open", actor: "u", version: 1, createdAt: "bad", updatedAt: "bad", deleted: false },
    )).toBe(-1);
    expect(sortRoomChecklistItems([
      { id: "b", title: "b", assigneeLabel: "u", status: "doing", createdAt: "bad", updatedAt: "bad" },
      { id: "a", title: "a", assigneeLabel: "u", status: "doing", createdAt: "bad", updatedAt: "bad" },
    ]).map((i) => i.id)).toEqual(["a", "b"]);
  });
});

describe("exhaustive deterministic matrix: chunked attachment format & transfers", () => {
  it.each([
    [0, 0],
    [1, 1],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES - 1, 1],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, 1],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 1, 2],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES * 2, 2],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES * 2 + 1, 3],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES * 10, 10],
    [MAX_ENCRYPTED_ATTACHMENT_BYTES - 1, Math.ceil((MAX_ENCRYPTED_ATTACHMENT_BYTES - 1) / CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES)],
    [MAX_ENCRYPTED_ATTACHMENT_BYTES, MAX_CHUNKED_ATTACHMENT_CHUNKS],
  ])("expectedChunkCount(%d) === %d", (byteSize, expected) => {
    expect(expectedChunkCount(byteSize)).toBe(expected);
  });

  it.each([
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, 0, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 1, 0, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 1, 1, 1],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES * 2 + 5, 2, 5],
    [CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES * 2 + 5, 3, 0],
    [1, 0, 1],
    [1, 1, 0],
    [0, 0, 0],
    [500, -1, 0],
    [500, -100, 0],
    [500, NaN, 0],
    [500, Infinity, 0],
    [500, 0.5, 0],
  ])("expectedChunkPlaintextBytes(%p, %p) === %d", (size, idx, expected) => {
    expect(expectedChunkPlaintextBytes(size, idx)).toBe(expected);
  });

  it.each([0, 1, 2, 5, 10, MAX_CHUNKED_ATTACHMENT_CHUNKS - 1])(
    "chunkInitializationVector wraps counter cleanly for index %d",
    (index) => {
      const base = new Uint8Array(AES_GCM_IV_BYTES);
      base.fill(0xff);
      base[0] &= 0x7f;
      const derived = chunkInitializationVector(base, index);
      expect(derived.byteLength).toBe(AES_GCM_IV_BYTES);
      const view = new DataView(derived.buffer);
      expect(view.getUint32(8)).toBe((0xffffffff + index) >>> 0);
      expect(derived.subarray(0, 8)).toEqual(base.subarray(0, 8));
    },
  );

  it.each([
    ["empty frame", ""],
    ["wrong prefix", "MAPRC1|{}"],
    ["invalid json", "MAPRA1C|{not-json"],
    ["array json", "MAPRA1C|[]"],
    ["wrong version", 'MAPRA1C|{"v":2,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":0,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}'],
    ["wrong kind", 'MAPRA1C|{"v":1,"kind":"other","attachmentId":"a","index":0,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}'],
    ["blank id", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"   ","index":0,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}'],
    ["long id", `MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"${"a".repeat(97)}","index":0,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}`],
    ["ctrl id", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a\\u0007b","index":0,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}'],
    ["negative index", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":-1,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}'],
    ["float index", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":0.5,"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}'],
    ["oob index", `MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":${MAX_CHUNKED_ATTACHMENT_CHUNKS},"ciphertext":"AAAAAAAAAAAAAAAAAAAAAA"}`],
    ["non-string ct", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":0,"ciphertext":123}'],
    ["invalid b64 ct", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":0,"ciphertext":"a"}'],
    ["short ct", 'MAPRA1C|{"v":1,"kind":"encrypted-attachment-chunk","attachmentId":"a","index":0,"ciphertext":"AQID"}'],
  ])("parseChunkedAttachmentFrame rejects %s", (_label, frame) => {
    expect(parseChunkedAttachmentFrame(frame)).toBeNull();
  });

  it("parseChunkedAttachmentFrame accepts exact minimum AES-GCM tag ciphertext and ignores duplicates", () => {
    const ct = new Uint8Array(AES_GCM_TAG_BYTES).fill(0x2a);
    const frame = serializeChunkedAttachmentFrame({ attachmentId: "att-min", index: 0, ciphertext: ct });
    const parsed = parseChunkedAttachmentFrame(frame);
    expect(parsed).toEqual({ attachmentId: "att-min", index: 0, ciphertext: ct });
    expect(ingestChunkedAttachmentFrames([{ content: frame }, { content: frame }]).ingestedCount).toBe(1);
    expect(getChunkedAttachmentReception("att-min")).toEqual({ seen: true, receivedCount: 1, conflicted: false });
  });

  it("chunk transfer marks conflict when different ciphertext arrives for same index", () => {
    const ctA = new Uint8Array(AES_GCM_TAG_BYTES).fill(0x11);
    const ctB = new Uint8Array(AES_GCM_TAG_BYTES).fill(0x22);
    const fA = serializeChunkedAttachmentFrame({ attachmentId: "att-conf", index: 0, ciphertext: ctA });
    const fB = serializeChunkedAttachmentFrame({ attachmentId: "att-conf", index: 0, ciphertext: ctB });
    ingestChunkedAttachmentFrames([{ content: fA }]);
    ingestChunkedAttachmentFrames([{ content: fB }]);
    expect(getChunkedAttachmentReception("att-conf").conflicted).toBe(true);
  });

  it.each([
    ["missing v", { kind: "encrypted-attachment-manifest" }],
    ["wrong v", { v: 2, kind: "encrypted-attachment-manifest" }],
    ["wrong kind", { v: 1, kind: "wrong" }],
    ["blank attachmentId", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "  ", fileName: "a", mimeType: "", byteSize: 0, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
    ["ctrl attachmentId", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a\u001fb", fileName: "a", mimeType: "", byteSize: 0, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
    ["bad sha256", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a", fileName: "a", mimeType: "", byteSize: 0, plaintextSha256: "xyz", chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
    ["mismatched chunkCount", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a", fileName: "a", mimeType: "", byteSize: 100, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
    ["wrong chunkPlaintextBytes", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a", fileName: "a", mimeType: "", byteSize: 0, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: 1024, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
    ["bad baseIv length", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a", fileName: "a", mimeType: "", byteSize: 0, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(8)) }],
    ["oversize byteSize", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a", fileName: "a", mimeType: "", byteSize: MAX_ENCRYPTED_ATTACHMENT_BYTES + 1, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
    ["negative byteSize", { v: 1, kind: "encrypted-attachment-manifest", attachmentId: "a", fileName: "a", mimeType: "", byteSize: -1, plaintextSha256: "0".repeat(64), chunkCount: 0, chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, chunkCiphertextDigests: "", baseIv: bytesToBase64Url(new Uint8Array(12)) }],
  ])("validateManifestRecord rejects %s", (_label, candidate) => {
    expect(validateManifestRecord(candidate)).toBeNull();
  });

  it("validateManifestRecord accepts valid zero-byte manifest", () => {
    const manifest = validateManifestRecord({
      v: 1,
      kind: "encrypted-attachment-manifest",
      attachmentId: "empty-1",
      fileName: "empty.txt",
      mimeType: "text/plain",
      byteSize: 0,
      plaintextSha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      chunkCount: 0,
      chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
      chunkCiphertextDigests: "",
      baseIv: bytesToBase64Url(new Uint8Array(12)),
    });
    expect(manifest).not.toBeNull();
    expect(manifest?.chunkCount).toBe(0);
  });
});

describe("exhaustive deterministic matrix: envelopeView, localPrefs & localHelper", () => {
  it.each([
    ["plain message", "hello", null],
    ["invalid json", "MAPR1 {bad", "【无法识别的结构化消息】"],
    ["unknown kind", 'MAPR1 {"kind":"mystery"}', "【无法识别的结构化消息】"],
    ["request", 'MAPR1 {"kind":"request","to":"0x1234567890abcdef","scope":"calendar.busy","constraints":{"date_from":"2026-01-01","date_to":"2026-01-02"}}', "【请求】向 0x1234…cdef 申请 calendar.busy（2026-01-01 到 2026-01-02）"],
    ["consent_pending", 'MAPR1 {"kind":"consent_pending","to":"0x1234567890abcdef"}', "【等待批准】0x1234…cdef 的请求正在等对方主人批准"],
    ["denial known", 'MAPR1 {"kind":"denial","reason":"out_of_scope"}', "【拒绝】超出授权范围"],
    ["denial expired", 'MAPR1 {"kind":"denial","reason":"expired"}', "【拒绝】超时未批准"],
    ["denial cannot", 'MAPR1 {"kind":"denial","reason":"cannot"}', "【拒绝】规则禁止"],
    ["denial busy", 'MAPR1 {"kind":"denial","reason":"busy"}', "【拒绝】对方待批队列已满，请稍后重试"],
    ["denial constructor", 'MAPR1 {"kind":"denial","reason":"constructor"}', "【拒绝】constructor"],
    ["disclosure receipt", 'MAPR1 {"kind":"disclosure","to":"0x1234567890abcdef","payload":{"scope":"email.receipt","subject":"车票\\u0000"}}', "【已披露收据】发给 0x1234…cdef：车票"],
    ["disclosure busy", 'MAPR1 {"kind":"disclosure","to":"0x1234567890abcdef","payload":{"date_from":"a","date_to":"b","busy":[1,2]}}', "【已披露】发给 0x1234…cdef：a 到 b 共 2 个忙碌时段"],
    ["result", 'MAPR1 {"kind":"result","to":"0x1234567890abcdef","round":3,"summary":"完成\\u0007"}', "【成果】向 0x1234…cdef 提交第 3 轮成果：完成"],
    ["verdict accepted", 'MAPR1 {"kind":"verdict","to":"0x1234567890abcdef","accepted":true}', "【裁决】向 0x1234…cdef 裁决：验收通过"],
    ["verdict challenge", 'MAPR1 {"kind":"verdict","to":"0x1234567890abcdef","accepted":false,"challenge":"缺测试"}', "【裁决】向 0x1234…cdef 裁决：质疑 - 缺测试"],
    ["action_request", 'MAPR1 {"kind":"action_request","to":"0x1234567890abcdef","action":"send"}', "【动作请示】请 0x1234…cdef 执行 send"],
    ["action_result executed", 'MAPR1 {"kind":"action_result","status":"executed","summary":"ok"}', "【动作回执】已执行：ok"],
    ["action_result failed", 'MAPR1 {"kind":"action_result","status":"failed"}', "【动作回执】执行失败"],
    ["action_result uncertain", 'MAPR1 {"kind":"action_result","status":"uncertain"}', "【动作回执】结果不明（未自动重试）"],
    ["member_revoked", 'MAPR1 {"kind":"member_revoked","address":"0x1234567890abcdef"}', "【成员移出】0x1234…cdef 已被移出加密群"],
  ])("describeEnvelope(%s)", (_label, input, expected) => {
    expect(describeEnvelope(input)).toBe(expected);
  });

  it.each(["pin", "later", "unread", "quiet", "recovery", "checked", "homePin", "done"] as const)(
    "parseLocalPrefs accepts valid %s record",
    (kind) => {
      const parsed = parseLocalPrefs(JSON.stringify([{ v: 1, kind, roomId: "r1", at: 100 }]));
      expect(parsed).toHaveLength(1);
      expect(parsed[0].kind).toBe(kind);
    },
  );

  it.each(["body", "text", "excerpt", "content", "roomName", "name", "title"])(
    "parseLocalPrefs drops record carrying forbidden plaintext field %s",
    (forbidden) => {
      const parsed = parseLocalPrefs(JSON.stringify([{ v: 1, kind: "pin", roomId: "r1", at: 1, [forbidden]: "secret" }]));
      expect(parsed).toEqual([]);
    },
  );

  it.each([
    [-100, "有效期剩余 00:00"],
    [0, "有效期剩余 00:00"],
    [5, "有效期剩余 00:05"],
    [59, "有效期剩余 00:59"],
    [60, "有效期剩余 01:00"],
    [600, "有效期剩余 10:00"],
    [Infinity, "有效期剩余 00:00"],
    [-Infinity, "有效期剩余 00:00"],
  ])("pairingCountdown(%p) === %s", (seconds, expected) => {
    expect(pairingCountdown(seconds)).toBe(expected);
  });

  it.each([
    ["low", "low", "low"],
    ["low", "medium", "medium"],
    ["low", "high", "high"],
    ["medium", "low", "medium"],
    ["medium", "medium", "medium"],
    ["medium", "high", "high"],
    ["high", "low", "high"],
    ["high", "medium", "high"],
    ["high", "high", "high"],
  ] as const)("risk lattice join(%s, %s) === %s", (a, b, expected) => {
    expect(escalateRiskTier(a, b)).toBe(expected);
    expect(domainEscalateRiskTier(a, b)).toBe(expected);
  });

  it.each([
    ["https://example.com/a", true],
    ["http://localhost:3000/test", true],
    ["/relative/path", true],
    ["./local", true],
    ["javascript:alert(1)", false],
    ["data:text/html,<script>", false],
    ["vbscript:msgbox(1)", false],
    ["//evil.example/x", false],
    ["https://example.com/a\\b", false],
    ["https://example.com/a b", false],
    ["https://example.com/\u0000", false],
    ["", false],
    [null, false],
    [undefined, false],
  ])("isSafeMarkdownHref(%p) === %s", (href, expected) => {
    expect(isSafeMarkdownHref(href)).toBe(expected);
  });

  it.each([
    ["XMTP", true],
    ["MCP", true],
    ["webhook", true],
    ["vault", true],
    ["scope", true],
    ["0x12345678", true],
    ["这是一句干净的中文说明。", false],
  ])("hasEngineeringJargon(%s) === %s", (text, expected) => {
    expect(hasEngineeringJargon(text)).toBe(expected);
  });

  it.each([
    ["XMTP", true],
    ["MLS", true],
    ["AES", true],
    ["EIP-191", true],
    ["ciphertext", true],
    ["webhook", true],
    ["0xabcdef12", true],
    ["只有房间里的人能看到。", false],
  ])("hasEncryptionJargon(%s) === %s", (text, expected) => {
    expect(hasEncryptionJargon(text)).toBe(expected);
  });

  it.each([
    ["xmtp", true],
    ["vault", true],
    ["mcp", true],
    ["hub api", true],
    ["webhook", true],
    ["oauth", true],
    ["口令只留在这台设备。", false],
  ])("hasPrivacyJargon(%s) === %s", (text, expected) => {
    expect(hasPrivacyJargon(text)).toBe(expected);
  });
});

describe("exhaustive deterministic matrix: xmtpSession, storage tokens & mention edge cases", () => {
  it.each([
    [{ kind: "locked" as const }, { type: "connect" as const }, { kind: "connecting" }],
    [{ kind: "locked" as const }, { type: "groupMissing" as const }, { kind: "locked" }],
    [{ kind: "locked" as const }, { type: "notInGroup" as const, groupId: "g" }, { kind: "locked" }],
    [{ kind: "locked" as const }, { type: "ready" as const, groupId: "g" }, { kind: "locked" }],
    [{ kind: "locked" as const }, { type: "failed" as const, message: "boom" }, { kind: "locked" }],
    [{ kind: "connecting" as const }, { type: "lock" as const }, { kind: "locked" }],
    [{ kind: "connecting" as const }, { type: "groupMissing" as const }, { kind: "noGroup" }],
    [{ kind: "connecting" as const }, { type: "notInGroup" as const, groupId: "g1" }, { kind: "notInGroup", groupId: "g1" }],
    [{ kind: "connecting" as const }, { type: "ready" as const, groupId: "g1" }, { kind: "ready", groupId: "g1" }],
    [{ kind: "ready" as const, groupId: "g1" }, { type: "lock" as const }, { kind: "locked" }],
    [{ kind: "ready" as const, groupId: "g1" }, { type: "failed" as const, message: "err", reason: "stream" as const }, { kind: "error", message: "err", reason: "stream" }],
    [{ kind: "error" as const, message: "old" }, { type: "connect" as const }, { kind: "connecting" }],
  ])("xmtpSessionReducer transition %#", (state, event, expected) => {
    expect(xmtpSessionReducer(state, event)).toEqual(expected);
  });

  it.each([
    ["@", 1, { query: "", start: 0, end: 1 }],
    ["@a", 2, { query: "a", start: 0, end: 2 }],
    ["hi @bot", 7, { query: "bot", start: 3, end: 7 }],
    ["hi\t@bot", 7, { query: "bot", start: 3, end: 7 }],
    ["hi\n@bot", 7, { query: "bot", start: 3, end: 7 }],
    ["hi @bot more", 7, { query: "bot", start: 3, end: 7 }],
    ["email@host", 10, null],
    ["@@double", 8, null],
    ["hi @bot ", 8, null],
    ["", 0, null],
    ["no mention", 10, null],
  ])("parseMentionQuery(%j, %d)", (text, cursor, expected) => {
    expect(parseMentionQuery(text, cursor)).toEqual(expected);
  });

  it.each([
    ["approve", 0, "同意"],
    ["approve", 1, "同意 1 条"],
    ["approve", 3, "同意 3 条"],
    ["deny", 0, "拒绝"],
    ["deny", 2, "拒绝 2 条"],
    ["snooze", 0, "稍后"],
    ["snooze", 4, "稍后 4 条"],
    ["approve", -99, "同意"],
    ["deny", NaN, "拒绝"],
    ["snooze", 2.9, "稍后 2 条"],
  ] as const)("triageBatchButtonLabel(%s, %p) === %s", (action, count, expected) => {
    expect(triageBatchButtonLabel(action, count)).toBe(expected);
  });

  it.each([
    ["approve", 1, "已选好「同意」· 5 秒内可撤销"],
    ["approve", 3, "已选好「同意」· 将处理 3 条 · 5 秒内可撤销"],
    ["deny", 1, "已选好「拒绝」· 5 秒内可撤销"],
    ["deny", 2, "已选好「拒绝」· 将处理 2 条 · 5 秒内可撤销"],
    ["snooze", 1, "已暂缓这项提醒 · 5 秒内可撤销"],
    ["snooze", 5, "已暂缓 5 条提醒 · 5 秒内可撤销"],
  ] as const)("triageUndoMessage(%s, %d)", (action, count, expected) => {
    expect(triageUndoMessage(action, count)).toBe(expected);
  });

  it.each([
    ["a\u0000b", "ab"],
    ["a\u0001b", "ab"],
    ["a\u0008b", "ab"],
    ["a\u000bb", "ab"],
    ["a\u000cb", "ab"],
    ["a\u001fb", "ab"],
    ["a\u007fb", "ab"],
    ["正常中文", "正常中文"],
  ])("stripControlCharacters(%j, true) === %j", (input, expected) => {
    expect(stripControlCharacters(input, true)).toBe(expected);
  });

  it.each([
    ["room-1", 128, true],
    ["a".repeat(128), 128, true],
    ["a".repeat(129), 128, false],
    ["\t", 128, false],
    ["a\rb", 128, false],
    ["a\u007fb", 128, false],
    ["", 128, false],
    [123, 128, false],
  ])("isSafeStorageToken(%p, %d) === %s", (val, max, expected) => {
    expect(isSafeStorageToken(val, max)).toBe(expected);
  });

  it.each([
    ["/api/state", true],
    ["/api/consents/req-1/approve", true],
    ["/", true],
    ["/a?b=1&c=2", true],
    ["//127.0.0.1/x", false],
    ["/foo\\bar", false],
    ["/foo\rbar", false],
    ["/foo\nbar", false],
    ["/foo\u0000bar", false],
    ["http://evil.com", false],
  ])("isSafeLoopbackPath(%j) === %s", (p, expected) => {
    expect(isSafeLoopbackPath(p)).toBe(expected);
  });

  it.each([
    [1, 5, 1],
    [0, 5, 0],
    [4, 5, 4],
    [5, 5, 0],
    [10, 5, 0],
    [11, 5, 1],
    [-1, 5, 4],
    [-2, 5, 3],
    [-5, 5, 0],
    [-6, 5, 4],
  ])("wrapMenuIndex(%d, %d) === %d", (idx, len, expected) => {
    expect(wrapMenuIndex(idx, len)).toBe(expected);
  });
});
