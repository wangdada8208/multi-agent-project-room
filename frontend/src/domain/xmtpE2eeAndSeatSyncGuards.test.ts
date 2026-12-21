// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import {
  clampMaxExcerptLength,
  clampRoundedMs,
  clampUnitRatio,
  computeSafeTextMatchRanges,
  dedupeNormalizedAddresses,
  DEFAULT_ALLOWED_ATTACHMENT_BUCKETS,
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
  MAX_TEMPLATE_KEY_CHARS,
  MAX_WAITING_DRAFT_CHARS,
  MAX_XMTP_GROUP_ID_CHARS,
  MAX_XMTP_IDEMPOTENCY_KEY_CHARS,
  MAX_XMTP_INBOX_ID_CHARS,
  MAX_XMTP_SEARCH_QUERY_CHARS,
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
  canStartPrefetch,
} from "./xmtpE2eeAndSeatSyncGuards";
import { xmtpEnvFromVite } from "../lib/xmtpEnv";
import { assertWorkerAddress, isEthAddress } from "../lib/xmtpGroup";
import { buildInboxAddressMap, resolveXmtpSender } from "../lib/roomIdentity";
import { trustTierOf } from "../lib/seatIdentity";
import { filterVisibleInRoom, type RoomTabId } from "../lib/roomTabs";
import { excerptAroundMatch, splitTextMatches } from "../lib/textHighlight";
import { buildPersonalAgentCopyText, normalizeAgentKey, PERSONAL_AGENT_CATALOG } from "../lib/personalAgentCatalog";
import { extractXmtpMessageText, searchXmtpHistory } from "../lib/xmtpSearch";
import { hasUnclosedRevocation, sendXmtpMessage, sendXmtpReply } from "../lib/xmtpSend";
import { unclosedRevocations } from "../lib/seatGroupSync";
import {
  clearEncryptedAttachmentMessages,
  encryptedAttachmentForMessage,
  parseEncryptedAttachmentMessage,
  prepareIncomingXmtpMessage,
} from "../lib/xmtp/attachmentMessages";
import { parseXmtpAttachmentEnvelope, parseXmtpAttachmentKey } from "../lib/xmtpAttachments";
import { rememberRoomTemplate, roomTemplateKey } from "../lib/roomTemplate";
import { getThemePreference, setThemePreference } from "../lib/theme";
import { prefetchAuthenticatedRoute, type PrefetchableRoute } from "../lib/routePrefetch";
import {
  activateWaitingDraftRoom,
  clearWaitingDraftRoomSlots,
  deactivateWaitingDraftRoom,
  discardWaitingDraftForRoom,
  peekWaitingDraftForRoom,
} from "../hooks/room/waitingDraftRoomSlots";
import { openSecureText } from "../lib/secureLocalText";
import {
  decryptPrivateKey,
  inboxAddress,
  loadEncryptedVault,
  unlockOrCreateInboxKey,
  VAULT_STORAGE_KEY,
  XmtpIdentityError,
} from "../lib/xmtpLocalIdentity";
import {
  constrainedByNetwork,
  formatXmtpUnlockDiagnosticText,
  shouldStartXmtpPrewarm,
} from "../lib/xmtpModulePrewarm";
import { formatRemoteMcpError, remoteMcpUrlFor } from "../lib/remoteMcp";
import { listSeatWorkStates } from "../lib/seatWorkStates";
import { useAuthStore } from "../stores/authStore";
import { memoryStorage } from "../__properties__/propertyTestUtils";
import type { Room } from "../types/chat";
import {
  clearFirstUnlockDraft,
  currentFirstUnlockDraft,
  rememberFirstUnlockDraft,
} from "../lib/xmtpUnlockSession";

const VALID_ADDR = "0x1234567890abcdef1234567890ABCDEF12345678";
const VALID_ADDR_LOWER = VALID_ADDR.toLowerCase();
const VALID_ADDR_2 = "0xabcdef1234567890abcdef1234567890abcdef12";
const VALID_PK = `0x${"1".repeat(64)}`;
const VALID_SHA = "a".repeat(64);

describe("xmtpE2eeAndSeatSyncGuards — prototype & object safety", () => {
  it.each([
    ["empty literal", {}],
    ["nested literal", { a: 1 }],
    ["null prototype", Object.create(null)],
  ])("isPlainRecord accepts %s", (_label, value) => {
    expect(isPlainRecord(value)).toBe(true);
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
    ["set", new Set()],
    ["regexp", /a/],
    ["function", () => {}],
    ["class instance", new Error("x")],
  ])("isPlainRecord rejects %s", (_label, value) => {
    expect(isPlainRecord(value)).toBe(false);
  });

  it.each(["__proto__", "constructor", "prototype"])(
    "isPrototypePollutionKey flags %s",
    (key) => {
      expect(isPrototypePollutionKey(key)).toBe(true);
    },
  );

  it.each(["toString", "valueOf", "hasOwnProperty", "room", "", "proto", "__proto__x"])(
    "isPrototypePollutionKey allows normal key %j",
    (key) => {
      expect(isPrototypePollutionKey(key)).toBe(false);
    },
  );

  it("safeOwnValue returns own property values and blocks prototype keys", () => {
    const record: Record<string, string> = { ok: "yes" };
    expect(safeOwnValue(record, "ok")).toBe("yes");
    expect(safeOwnValue(record, "missing")).toBeUndefined();
    expect(safeOwnValue(record, "toString")).toBeUndefined();
    expect(safeOwnValue(record, "constructor")).toBeUndefined();
    expect(safeOwnValue(record, "__proto__")).toBeUndefined();
    expect(safeOwnValue(record, "prototype")).toBeUndefined();
    expect(safeOwnValue(null, "ok")).toBeUndefined();
    expect(safeOwnValue(undefined, "ok")).toBeUndefined();
  });
});

describe("xmtpE2eeAndSeatSyncGuards — UTF-8 byte limits & control-char sanitization", () => {
  const enc = new TextEncoder();

  it.each([
    ["empty", ""],
    ["ascii", "hello world"],
    ["latin-2byte", "café naïve"],
    ["cjk-3byte", "端到端加密聊天"],
    ["emoji-4byte", "🚀😀🧑‍💻"],
    ["mixed", "aé中🚀\n\t!"],
    ["unpaired high surrogate", "\ud800"],
    ["unpaired low surrogate", "\udc00"],
    ["high followed by non-surrogate", "\ud800a"],
  ])("utf8ByteLength matches TextEncoder for %s", (_label, text) => {
    expect(utf8ByteLength(text)).toBe(enc.encode(text).byteLength);
  });

  it("isWithinUtf8ByteLimit handles exact boundaries and invalid limits", () => {
    expect(isWithinUtf8ByteLimit("abc", 3)).toBe(true);
    expect(isWithinUtf8ByteLimit("abc", 2)).toBe(false);
    expect(isWithinUtf8ByteLimit("中", 3)).toBe(true);
    expect(isWithinUtf8ByteLimit("中", 2)).toBe(false);
    expect(isWithinUtf8ByteLimit("🚀", 4)).toBe(true);
    expect(isWithinUtf8ByteLimit("🚀", 3)).toBe(false);
    expect(isWithinUtf8ByteLimit("", 0)).toBe(true);
    expect(isWithinUtf8ByteLimit("a", 0)).toBe(false);
    expect(isWithinUtf8ByteLimit("a", -1)).toBe(false);
    expect(isWithinUtf8ByteLimit("a", Number.NaN)).toBe(false);
    expect(isWithinUtf8ByteLimit("a", Number.POSITIVE_INFINITY)).toBe(false);
  });

  it.each([
    ["preserves newline and tab", "a\u0000b\nc\td\u0007\u007f", true, "ab\nc\td"],
    ["strips newline and tab", "a\u0000b\nc\td\u0007\u007f", false, "abcd"],
    ["keeps normal unicode", "你好🚀", true, "你好🚀"],
  ])("stripControlChars %s", (_label, input, keepNl, expected) => {
    expect(stripControlChars(input, keepNl)).toBe(expected);
  });

  it.each([
    ["valid id", "room-1", "room-1"],
    ["trims whitespace", "  room-2  ", "room-2"],
    ["strips control chars", "room\u0000-3", "room-3"],
    ["rejects blank", "   ", null],
    ["rejects empty", "", null],
    ["rejects non-string", 123, null],
    ["rejects __proto__", "__proto__", null],
    ["rejects constructor", "constructor", null],
    ["rejects prototype", "prototype", null],
    ["rejects oversized", "x".repeat(161), null],
  ])("normalizeNonEmptyId handles %s", (_label, input, expected) => {
    expect(normalizeNonEmptyId(input)).toBe(expected);
  });

  it("normalizeSearchQuery trims, strips control chars, and bounds length", () => {
    expect(normalizeSearchQuery("  hello\u0000\nworld  ")).toBe("helloworld");
    expect(normalizeSearchQuery("   ")).toBe("");
    expect(normalizeSearchQuery(null)).toBe("");
    expect(normalizeSearchQuery("a".repeat(MAX_XMTP_SEARCH_QUERY_CHARS + 50)).length).toBe(MAX_XMTP_SEARCH_QUERY_CHARS);
    expect(normalizeSearchQuery("abcdef", 3)).toBe("abc");
    expect(normalizeSearchQuery("abcdef", 0)).toBe("abcdef");
  });

  it("isValidIdempotencyKey is stateless across repeated calls", () => {
    const key = "mapr-abc123";
    for (let i = 0; i < 6; i += 1) {
      expect(isValidIdempotencyKey(key)).toBe(true);
    }
    expect(isValidIdempotencyKey("")).toBe(false);
    expect(isValidIdempotencyKey("   ")).toBe(false);
    expect(isValidIdempotencyKey("bad\nkey")).toBe(false);
    expect(isValidIdempotencyKey("bad\u0000key")).toBe(false);
    expect(isValidIdempotencyKey("k".repeat(MAX_XMTP_IDEMPOTENCY_KEY_CHARS + 1))).toBe(false);
    expect(isValidIdempotencyKey(42)).toBe(false);
  });
});

describe("xmtpE2eeAndSeatSyncGuards — safe highlight ranges & excerpt length", () => {
  it.each([
    ["empty text", "", "abc", 1],
    ["empty query", "hello", "", 1],
    ["no match", "hello", "xyz", 1],
    ["single match", "hello world", "world", 2],
    ["case insensitive", "HeLLo hello", "HELLO", 3],
    ["regex metacharacters", "a.*+?^${}()|[]\\b", ".*+?^${}()|[]\\", 3],
    ["non-overlapping repeat", "aaaa", "aa", 2],
    ["cjk match", "端到端加密聊天", "加密", 3],
  ])("computeSafeTextMatchRanges handles %s", (_label, text, query, expectedCount) => {
    const ranges = computeSafeTextMatchRanges(text, query);
    expect(ranges.length).toBe(expectedCount);
    expect(ranges.map((r) => text.slice(r.start, r.end)).join("")).toBe(text);
  });

  it.each([
    [132, 132],
    [1, 1],
    [0, 132],
    [-10, 132],
    [Number.NaN, 132],
    [99_999, 2_000],
    [40.9, 40],
  ])("clampMaxExcerptLength(%s) => %s", (input, expected) => {
    expect(clampMaxExcerptLength(input)).toBe(expected);
  });
});

describe("xmtpE2eeAndSeatSyncGuards — numeric, crypto, deadline & attachment bounds", () => {
  it.each([0, 1, 42, Number.MAX_SAFE_INTEGER])("isSafeNonNegativeInt accepts %s", (v) => {
    expect(isSafeNonNegativeInt(v)).toBe(true);
  });

  it.each([-1, 0.5, Number.NaN, Number.POSITIVE_INFINITY, Number.MAX_SAFE_INTEGER + 1, "0", null])(
    "isSafeNonNegativeInt rejects %s",
    (v) => {
      expect(isSafeNonNegativeInt(v)).toBe(false);
    },
  );

  it.each([1, 1000, 310_000, MAX_PBKDF2_ITERATIONS])("isValidPbkdf2Iterations accepts %s", (v) => {
    expect(isValidPbkdf2Iterations(v)).toBe(true);
  });

  it.each([0, -100, MAX_PBKDF2_ITERATIONS + 1, 1.5, Number.NaN, "310000"])(
    "isValidPbkdf2Iterations rejects %s",
    (v) => {
      expect(isValidPbkdf2Iterations(v)).toBe(false);
    },
  );

  it.each([1, 2])("isValidDraftRecordVersion accepts %s", (v) => {
    expect(isValidDraftRecordVersion(v)).toBe(true);
  });

  it.each([0, 3, "1", null, undefined])("isValidDraftRecordVersion rejects %s", (v) => {
    expect(isValidDraftRecordVersion(v)).toBe(false);
  });

  it.each(["0x00", "0xabcdef", "0xABCDEF12"])("isValidHexPrefixed accepts %s", (v) => {
    expect(isValidHexPrefixed(v)).toBe(true);
  });

  it.each(["", "0x", "0x1", "0x123", "abcdef", "0xgg", 123])("isValidHexPrefixed rejects %s", (v) => {
    expect(isValidHexPrefixed(v)).toBe(false);
  });

  it("validates private keys, sha256 hex, base64url, and buckets", () => {
    expect(isValidPrivateKeyHex(VALID_PK)).toBe(true);
    expect(isValidPrivateKeyHex("0x1234")).toBe(false);
    expect(isValidPrivateKeyHex(`0x${"g".repeat(64)}`)).toBe(false);
    expect(isValidSha256Hex(VALID_SHA)).toBe(true);
    expect(isValidSha256Hex(VALID_SHA.toUpperCase())).toBe(true);
    expect(isValidSha256Hex("a".repeat(63))).toBe(false);
    expect(isValidSha256Hex("z".repeat(64))).toBe(false);
    expect(isValidBase64UrlToken("")).toBe(true);
    expect(isValidBase64UrlToken("abcd")).toBe(true);
    expect(isValidBase64UrlToken("abc")).toBe(true);
    expect(isValidBase64UrlToken("ab")).toBe(true);
    expect(isValidBase64UrlToken("a")).toBe(false);
    expect(isValidBase64UrlToken("ab+c")).toBe(false);
    expect(isValidBase64UrlToken("ab/c")).toBe(false);
    expect(isValidBase64UrlToken("ab==")).toBe(false);
    for (const bucket of DEFAULT_ALLOWED_ATTACHMENT_BUCKETS) {
      expect(isAllowedBucketSize(bucket)).toBe(true);
    }
    expect(isAllowedBucketSize(1234)).toBe(false);
    expect(isAllowedBucketSize("4096")).toBe(false);
  });

  it("clamps ratios and rounded durations safely", () => {
    expect(clampUnitRatio(-0.5)).toBe(0);
    expect(clampUnitRatio(0.42)).toBe(0.42);
    expect(clampUnitRatio(1.9)).toBe(1);
    expect(clampUnitRatio(Number.NaN)).toBe(0);
    expect(clampUnitRatio(Number.POSITIVE_INFINITY)).toBe(0);
    expect(clampRoundedMs(-5)).toBe(0);
    expect(clampRoundedMs(12.34)).toBe(12.3);
    expect(clampRoundedMs(12.36)).toBe(12.4);
    expect(clampRoundedMs(Number.NaN)).toBe(0);
  });

  it("validates timestamps, monotonic deadlines, generation tokens, and attachment fields", () => {
    expect(isValidIsoTimestamp("2026-01-01T00:00:00.000Z")).toBe(true);
    expect(isValidIsoTimestamp("not-a-date")).toBe(false);
    expect(isValidIsoTimestamp("")).toBe(false);
    expect(isValidIsoTimestamp(123)).toBe(false);
    expect(isValidMonotonicDeadline(1000, 900)).toBe(true);
    expect(isValidMonotonicDeadline(900, 900)).toBe(false);
    expect(isValidMonotonicDeadline(800, 900)).toBe(false);
    expect(isValidMonotonicDeadline(Number.NaN, 900)).toBe(false);
    expect(remainingDeadlineMs(1000, 750)).toBe(250);
    expect(remainingDeadlineMs(700, 750)).toBe(0);
    expect(remainingDeadlineMs(Number.NaN, 750)).toBe(0);
    expect(isValidSessionGenerationToken("123-456-789-0")).toBe(true);
    expect(isValidSessionGenerationToken("")).toBe(false);
    expect(isValidSessionGenerationToken("bad token")).toBe(false);
    expect(isValidSessionGenerationToken("x".repeat(129))).toBe(false);
    expect(isValidRoomStorageKey("room-1")).toBe(true);
    expect(isValidRoomStorageKey("room\n1")).toBe(false);
    expect(isValidRoomStorageKey("")).toBe(false);
    expect(isValidRoomStorageKey("x".repeat(257))).toBe(false);
    expect(isSafeAttachmentId("att-1")).toBe(true);
    expect(isSafeAttachmentId("att\u00001")).toBe(false);
    expect(isSafeAttachmentId("a".repeat(97))).toBe(false);
    expect(isSafeAttachmentFileName("report.pdf")).toBe(true);
    expect(isSafeAttachmentFileName("report\n.pdf")).toBe(false);
    expect(isSafeAttachmentFileName("a".repeat(513))).toBe(false);
    expect(isSafeMimeType("application/pdf")).toBe(true);
    expect(isSafeMimeType("")).toBe(true);
    expect(isSafeMimeType("text/plain\r\n")).toBe(false);
    expect(isSafeMimeType("a".repeat(201))).toBe(false);
  });
});

describe("xmtpE2eeAndSeatSyncGuards — env, network, seat sync, theme & prefetch", () => {
  it.each([
    ["production", "production"],
    ["  local  ", "local"],
    ["dev", "dev"],
    ["staging", "dev"],
    [undefined, "dev"],
    ["", "dev"],
  ])("parseXmtpEnvValue(%s) => %s", (raw, expected) => {
    expect(parseXmtpEnvValue(raw)).toBe(expected);
  });

  it("classifies network types and unlock stages strictly", () => {
    expect(isSlowEffectiveNetworkType("slow-2g")).toBe(true);
    expect(isSlowEffectiveNetworkType("2G")).toBe(true);
    expect(isSlowEffectiveNetworkType("3g")).toBe(true);
    expect(isSlowEffectiveNetworkType("4g")).toBe(false);
    expect(isSlowEffectiveNetworkType(null)).toBe(false);
    expect(isSafePrewarmNetworkType("4G")).toBe(true);
    expect(isSafePrewarmNetworkType("slow-2g")).toBe(true);
    expect(isSafePrewarmNetworkType("5g-secret")).toBe(false);
    expect(isSafePrewarmNetworkType(undefined)).toBe(false);
    for (const s of ["opening", "connecting", "syncing", "ready"]) {
      expect(isValidUnlockProgressStage(s)).toBe(true);
    }
    expect(isValidUnlockProgressStage("done")).toBe(false);
    expect(isValidUnlockProgressStage("__proto__")).toBe(false);
  });

  it("validates eth addresses, inboxIds, groupIds, and dedupes idempotently", () => {
    expect(isValidEthAddressFormat(VALID_ADDR)).toBe(true);
    expect(isValidEthAddressFormat(`  ${VALID_ADDR}  `)).toBe(true);
    expect(isValidEthAddressFormat("0x123")).toBe(false);
    expect(isValidEthAddressFormat(null)).toBe(false);
    expect(normalizeEthAddress(VALID_ADDR)).toBe(VALID_ADDR_LOWER);
    expect(normalizeEthAddress("not-an-address")).toBeNull();
    expect(normalizeInboxId("inbox-abc")).toBe("inbox-abc");
    expect(normalizeInboxId("  inbox\u0000abc  ")).toBe("inboxabc");
    expect(normalizeInboxId("__proto__")).toBeNull();
    expect(normalizeInboxId("x".repeat(MAX_XMTP_INBOX_ID_CHARS + 1))).toBeNull();
    expect(isValidInboxId("inbox-1")).toBe(true);
    expect(isValidInboxId("")).toBe(false);
    expect(isValidGroupId("grp-1")).toBe(true);
    expect(isValidGroupId("grp\n1")).toBe(false);
    expect(isValidGroupId("g".repeat(MAX_XMTP_GROUP_ID_CHARS + 1))).toBe(false);

    const once = dedupeNormalizedAddresses(
      [VALID_ADDR, null, "bad", VALID_ADDR_LOWER, VALID_ADDR_2, undefined, `  ${VALID_ADDR_2.toUpperCase()}  `],
      new Set([VALID_ADDR_2]),
    );
    expect(once).toEqual([VALID_ADDR_LOWER]);
    expect(dedupeNormalizedAddresses(once)).toEqual(once);
  });

  it("validates agent keys, trust tiers, work states, revocations, and remote MCP helpers", () => {
    expect(normalizeAgentCatalogKey("  Claude_Code CLI ")).toBe("claude-code-cli");
    expect(normalizeAgentCatalogKey("open\u0000claw")).toBe("openclaw");
    expect(resolveTrustTierFromKind("codex")).toBe("local-cli");
    expect(resolveTrustTierFromKind("cloud-agent")).toBe("cloud-api");
    expect(resolveTrustTierFromKind("webhook")).toBe("custom-webhook");
    expect(resolveTrustTierFromKind("constructor")).toBe("custom-webhook");
    expect(resolveTrustTierFromKind("__proto__")).toBe("custom-webhook");
    expect(resolveTrustTierFromKind("toString")).toBe("custom-webhook");
    for (const s of ["idle", "working", "blocked", "needs_review"]) {
      expect(isValidSeatWorkStateValue(s)).toBe(true);
    }
    expect(isValidSeatWorkStateValue("crashed")).toBe(false);
    expect(isAllowedRevocationStatus("revoking")).toBe(true);
    expect(isAllowedRevocationStatus("revoked")).toBe(true);
    expect(isAllowedRevocationStatus("pending")).toBe(false);
    for (const scope of ["read", "write", "tasks", "approvals"]) {
      expect(isValidRemoteMcpScopeValue(scope)).toBe(true);
    }
    expect(isValidRemoteMcpScopeValue("admin")).toBe(false);
    expect(isValidRemoteMcpUrl("https://hub.example.com/api/v1/mcp/room-1")).toBe(true);
    expect(isValidRemoteMcpUrl("https://hub.example.com/api/v1/mcp/room-1?token=secret")).toBe(false);
    expect(isValidRemoteMcpUrl("https://hub.example.com/api/v1/mcp/room-1#frag")).toBe(false);
    expect(isValidRemoteMcpUrl("ftp://hub.example.com/api/v1/mcp/room-1")).toBe(false);
    expect(isValidRemoteMcpUrl("not-a-url")).toBe(false);
    expect(redactRemoteMcpSecrets("leaked rmt_1234567890abcdef token")).toBe("leaked rmt_… token");
  });

  it.each([
    ["system", "system"],
    ["light", "light"],
    ["dark", "dark"],
    ["__proto__", "system"],
    ["constructor", "system"],
    ["prototype", "system"],
    ["neon", "system"],
    [null, "system"],
    [123, "system"],
  ])("parseThemePreferenceValue(%j) => %j", (input, expected) => {
    expect(parseThemePreferenceValue(input)).toBe(expected);
  });

  it("enforces route prefetch whitelist, dedupe, and cache cap", () => {
    expect(isPrefetchableRoute("approvals")).toBe(true);
    expect(isPrefetchableRoute("agents")).toBe(true);
    expect(isPrefetchableRoute("room")).toBe(true);
    expect(isPrefetchableRoute("__proto__")).toBe(false);
    expect(isPrefetchableRoute("constructor")).toBe(false);
    expect(isPrefetchableRoute("settings")).toBe(false);
    expect(canStartPrefetch(0, false)).toBe(true);
    expect(canStartPrefetch(0, true)).toBe(false);
    expect(canStartPrefetch(MAX_PREFETCH_CACHE_SIZE, false)).toBe(false);
    expect(canStartPrefetch(MAX_PREFETCH_CACHE_SIZE - 1, false)).toBe(true);
    expect(canStartPrefetch(Number.NaN, false)).toBe(false);
  });

  it("enforces room tab, template key, and waiting-draft boundaries", () => {
    expect(isValidRoomTabId("members")).toBe(true);
    expect(isValidRoomTabId("files")).toBe(true);
    expect(isValidRoomTabId("constructor")).toBe(false);
    expect(isTabAllowedInRoom("all", true)).toBe(true);
    expect(isTabAllowedInRoom("files", true)).toBe(false);
    expect(isTabAllowedInRoom("files", false)).toBe(true);
    expect(isTabAllowedInRoom("members", true)).toBe(true);
    expect(isTabAllowedInRoom("evil" as RoomTabId, false)).toBe(false);
    expect(isValidTemplateKey("code-review:v1")).toBe(true);
    expect(isValidTemplateKey("constructor")).toBe(false);
    expect(isValidTemplateKey("bad key")).toBe(false);
    expect(isValidTemplateKey("a".repeat(MAX_TEMPLATE_KEY_CHARS + 1))).toBe(false);
    expect(normalizeWaitingDraftKey("  room-1  ")).toBe("room-1");
    expect(normalizeWaitingDraftKey("   ")).toBeNull();
    expect(normalizeWaitingDraftKey("__proto__")).toBeNull();
    expect(sanitizeWaitingDraftText("hello")).toBe("hello");
    expect(sanitizeWaitingDraftText(null)).toBe("");
    expect(sanitizeWaitingDraftText("x".repeat(MAX_WAITING_DRAFT_CHARS + 100)).length).toBe(MAX_WAITING_DRAFT_CHARS);
  });
});

describe("integration across all hardened modules", () => {
  beforeEach(() => {
    clearEncryptedAttachmentMessages();
    clearWaitingDraftRoomSlots();
    clearFirstUnlockDraft();
    localStorage.clear();
    sessionStorage.clear();
    useAuthStore.setState({ isAuthenticated: false, user: null });
  });

  it("xmtpEnvFromVite & xmtpGroup delegate to domain guards", () => {
    expect(xmtpEnvFromVite("production")).toBe("production");
    expect(xmtpEnvFromVite("local")).toBe("local");
    expect(xmtpEnvFromVite("unknown")).toBe("dev");
    expect(isEthAddress(VALID_ADDR)).toBe(true);
    expect(isEthAddress("invalid")).toBe(false);
    expect(assertWorkerAddress(` ${VALID_ADDR} `)).toBe(VALID_ADDR);
    expect(() => assertWorkerAddress("invalid")).toThrow("worker address required");
  });

  it("roomIdentity & seatIdentity reject prototype pollution keys", () => {
    const map = buildInboxAddressMap([
      { inboxId: "__proto__", accountIdentifiers: [{ identifier: VALID_ADDR }] },
      { inboxId: "constructor", accountIdentifiers: [{ identifier: VALID_ADDR }] },
      { inboxId: "inbox-ok", accountIdentifiers: [{ identifier: VALID_ADDR }] },
    ]);
    expect(Object.prototype.hasOwnProperty.call(map, "inbox-ok")).toBe(true);
    expect(Object.prototype.hasOwnProperty.call(map, "constructor")).toBe(false);
    expect(map["inbox-ok"]).toBe(VALID_ADDR_LOWER);

    const resolved = resolveXmtpSender({
      senderInboxId: "toString",
      myInboxId: "me",
      myUsername: "Alice",
      inboxAddresses: map,
      seats: [],
    });
    expect(resolved.senderType).toBe("human");
    expect(resolved.senderName).toContain("协作者");

    expect(trustTierOf("constructor")).toBe("custom-webhook");
    expect(trustTierOf("__proto__")).toBe("custom-webhook");
    expect(trustTierOf("claude-code")).toBe("local-cli");
    expect(trustTierOf("cloud-agent")).toBe("cloud-api");
  });

  it("roomTabs, textHighlight, and personalAgentCatalog use domain guards", () => {
    expect(filterVisibleInRoom("files", true)).toBe(false);
    expect(filterVisibleInRoom("files", false)).toBe(true);
    expect(filterVisibleInRoom("all", true)).toBe(true);
    const parts = splitTextMatches("a(b)+c A(B)+C", "(b)+");
    expect(parts.map((p) => p.text).join("")).toBe("a(b)+c A(B)+C");
    expect(parts.filter((p) => p.match)).toHaveLength(2);
    expect(excerptAroundMatch("hello world", "world", 0)).toBe("hello world");
    expect(normalizeAgentKey("  Open_Claw ")).toBe("open-claw");
    const sample = PERSONAL_AGENT_CATALOG[0];
    expect(buildPersonalAgentCopyText({ ...sample, displayName: "Open\u0000Claw" })).toContain("OpenClaw");
  });

  it("xmtpSearch excludes invalid inbox IDs and non-plain reply objects", () => {
    const res = searchXmtpHistory([
      { id: "1", senderInboxId: "inbox-ok", content: "hello world", createdAt: "2026-01-01T00:00:00.000Z" },
      { id: "2", senderInboxId: "__proto__", content: "hello proto", createdAt: "2026-01-01T00:00:00.000Z" },
      { id: "3", senderInboxId: "inbox-ok", content: "hello bad date", createdAt: "invalid" },
    ], "hello\u0000", "");
    expect(res.matches.map((m) => m.id)).toEqual(["1"]);
    expect(extractXmtpMessageText({ content: Object.assign(new Date(), { referenceId: "r1", content: "hi" }) })).toBeNull();
    expect(extractXmtpMessageText({ content: { referenceId: "r1", content: "hi" } })).toEqual({ text: "hi", replyToId: "r1" });
  });

  it("xmtpSend & seatGroupSync reject invalid groupIds, oversized payloads, and unknown statuses", async () => {
    expect(hasUnclosedRevocation([{ status: "revoking" }])).toBe(true);
    expect(hasUnclosedRevocation([{ status: "revoked" }])).toBe(false);
    expect(hasUnclosedRevocation([{ status: "bogus" }])).toBe(false);
    expect(unclosedRevocations([
      { id: "1", room_id: "r", target_type: "member", generation: 1, status: "revoking" },
      { id: "2", room_id: "r", target_type: "member", generation: 1, status: "revoked" },
      { id: "3", room_id: "r", target_type: "member", generation: 1, status: "weird" as "revoking" },
    ]).map((r) => r.id)).toEqual(["1"]);

    await expect(sendXmtpMessage({ groupId: "", content: "hi" })).rejects.toThrow("暂时无法定位这个加密房间");
    await expect(sendXmtpMessage({ groupId: "grp-1", content: "a".repeat(512 * 1024 + 1) })).rejects.toThrow("太长");
    await expect(sendXmtpReply({ groupId: "grp\n1", content: "hi", referenceId: "r1" })).rejects.toThrow("暂时无法定位这个加密房间");
    await expect(sendXmtpReply({ groupId: "grp-1", content: "a".repeat(512 * 1024 + 1), referenceId: "r1" })).rejects.toThrow("太长");
  });

  it("xmtp/attachmentMessages & xmtpAttachments reject malformed IDs, buckets, and prototype envelopes", () => {
    expect(prepareIncomingXmtpMessage("__proto__", "plain")).toBe("plain");
    expect(encryptedAttachmentForMessage("__proto__")).toBeNull();
    expect(parseEncryptedAttachmentMessage("MAPRA1|{bad")).toEqual({ kind: "invalid" });
    expect(() => parseXmtpAttachmentEnvelope(Object.assign(new Date(), { version: 1 }))).toThrow();
    expect(() => parseXmtpAttachmentKey("ab+c")).toThrow();
    expect(() => parseXmtpAttachmentEnvelope({
      version: 1,
      ciphertextSizeBucket: 9999,
      ciphertextSha256: VALID_SHA,
      encryptedMetadata: { iv: "aaaaaaaaaaaaaaaa", ciphertext: "aaaa" },
    })).toThrow();
  });

  it("roomTemplate, theme, routePrefetch, and waitingDraftRoomSlots reject invalid/prototype inputs", () => {
    const room = { id: "room-1", settings_json: { template_key: "__proto__" } } as unknown as Room;
    rememberRoomTemplate(room, "__proto__");
    expect(roomTemplateKey(room)).toBeUndefined();
    rememberRoomTemplate(room, "incident-room");
    expect(roomTemplateKey({ ...room, settings_json: {} })).toBe("incident-room");

    setThemePreference("__proto__" as "system");
    expect(getThemePreference()).toBe("system");
    setThemePreference("dark");
    expect(getThemePreference()).toBe("dark");

    expect(prefetchAuthenticatedRoute("__proto__" as PrefetchableRoute)).toBeNull();
    useAuthStore.setState({ isAuthenticated: true, user: null });
    expect(prefetchAuthenticatedRoute("constructor" as PrefetchableRoute)).toBeNull();

    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("draft-a");
    activateWaitingDraftRoom("__proto__");
    expect(currentFirstUnlockDraft()).toBe("draft-a");
    expect(peekWaitingDraftForRoom("__proto__")).toBe("");
    discardWaitingDraftForRoom("__proto__");
    deactivateWaitingDraftRoom("room-a");
    expect(peekWaitingDraftForRoom("room-a")).toBe("draft-a");
  });

  it("secureLocalText & xmtpLocalIdentity enforce storage key, vault shape, and PBKDF2 guards", async () => {
    const storage = memoryStorage();
    expect(openSecureText({ roomId: "r\n1", identityAddress: VALID_ADDR_LOWER }, "secret", {
      keyPrefix: "mapr",
      generation: 0,
      storage,
    })).toBeNull();
    expect(openSecureText({ roomId: "r1", identityAddress: VALID_ADDR_LOWER }, "secret", {
      keyPrefix: "mapr",
      generation: -1,
      storage,
    })).toBeNull();

    const badVault = {
      version: 1 as const,
      salt: "not-hex",
      iv: "0x00",
      ciphertext: "0x00",
      iterations: 310000,
    };
    await expect(decryptPrivateKey(badVault, "long-enough-pw")).rejects.toBeInstanceOf(XmtpIdentityError);

    storage.setItem(VAULT_STORAGE_KEY, JSON.stringify({
      version: 1,
      salt: "0x00",
      iv: "0x00",
      ciphertext: "0x00",
      iterations: 0,
    }));
    expect(loadEncryptedVault(storage)).toBeNull();

    await expect(unlockOrCreateInboxKey("long-enough-pw", memoryStorage(), 0)).rejects.toBeInstanceOf(XmtpIdentityError);
    expect(() => inboxAddress("bad-key")).toThrow(XmtpIdentityError);
    expect(inboxAddress(VALID_PK)).toMatch(/^0x[0-9a-f]{40}$/u);
  });

  it("xmtpModulePrewarm, remoteMcp, and seatWorkStates apply guards safely", async () => {
    expect(constrainedByNetwork({
      online: true,
      saveData: false,
      effectiveType: " 3G ",
      narrowScreen: false,
      downlinkMbps: 10,
    })).toBe(true);
    expect(shouldStartXmtpPrewarm("none", {
      online: true,
      saveData: false,
      effectiveType: "4g",
      narrowScreen: false,
      downlinkMbps: 10,
    })).toBe(false);
    const diag = formatXmtpUnlockDiagnosticText(
      { outcome: "ready", totalElapsedMs: 12.3, stages: [{ stage: "opening", state: "completed", durationMs: 12.3 }] },
      { online: true, saveData: false, effectiveType: " 4g " },
    );
    expect(diag).toContain("4G");
    expect(remoteMcpUrlFor("https://hub.example.com/", "room 1")).toBe("https://hub.example.com/api/v1/mcp/room%201");
    expect(formatRemoteMcpError(new Error("bad rmt_1234567890abcdef"))).toBe("bad rmt_…");
    expect(await listSeatWorkStates("__proto__")).toEqual([]);
  });
});

describe("additional targeted branch checks for domain guards", () => {
  it.each([
    ["0x" + "0".repeat(40), true],
    ["0x" + "F".repeat(40), true],
    ["0x" + "a".repeat(39), false],
    ["0x" + "a".repeat(41), false],
    ["0x" + "g".repeat(40), false],
    ["", false],
    [undefined, false],
    [12345, false],
  ])("isValidEthAddressFormat(%j) => %s", (addr, expected) => {
    expect(isValidEthAddressFormat(addr)).toBe(expected);
  });

  it.each([
    ["0x" + "a".repeat(64), true],
    ["0x" + "A".repeat(64), true],
    ["0x" + "a".repeat(62), false],
    ["0x" + "a".repeat(66), false],
    ["a".repeat(64), false],
    [null, false],
  ])("isValidPrivateKeyHex(%j) => %s", (pk, expected) => {
    expect(isValidPrivateKeyHex(pk)).toBe(expected);
  });

  it.each([
    ["a", true],
    ["A-Z_0.9:test", true],
    ["a b", false],
    ["a/b", false],
    ["__proto__", false],
    ["prototype", false],
    ["", false],
    ["x".repeat(97), false],
  ])("isValidTemplateKey(%j) => %s", (key, expected) => {
    expect(isValidTemplateKey(key)).toBe(expected);
  });

  it.each([
    ["http://localhost:8000/api/v1/mcp/abc", true],
    ["https://example.org/api/v1/mcp/abc", true],
    ["https://example.org/other/path", false],
    ["https://example.org/api/v1/mcp/abc?token=x", false],
    ["https://example.org/api/v1/mcp/abc#x", false],
    ["javascript:alert(1)", false],
    ["", false],
  ])("isValidRemoteMcpUrl(%j) => %s", (url, expected) => {
    expect(isValidRemoteMcpUrl(url)).toBe(expected);
  });

  it.each([
    ["members", false, true],
    ["tasks", true, true],
    ["dialogue", true, true],
    ["files", false, true],
    ["files", true, false],
    ["permissions", true, true],
    ["approvals", true, true],
    ["activity", true, true],
    ["all", true, true],
    ["all", false, true],
    ["__proto__", false, false],
    ["unknown", true, false],
  ])("isTabAllowedInRoom(%j, %s) => %s", (tab, enc, expected) => {
    expect(isTabAllowedInRoom(tab, enc)).toBe(expected);
  });

  it.each([
    ["claude-code", "local-cli"],
    ["codex", "local-cli"],
    ["gemini-cli", "local-cli"],
    ["cli-agent", "local-cli"],
    ["openai-compatible", "cloud-api"],
    ["http-model", "cloud-api"],
    ["cloud-agent", "cloud-api"],
    ["webhook", "custom-webhook"],
    ["unknown", "custom-webhook"],
    ["valueOf", "custom-webhook"],
    ["hasOwnProperty", "custom-webhook"],
  ])("resolveTrustTierFromKind(%j) => %j", (kind, expected) => {
    expect(resolveTrustTierFromKind(kind)).toBe(expected);
  });

  it.each([
    ["", ""],
    ["   ", ""],
    ["Open_Claw", "open-claw"],
    ["Claude  Desktop", "claude-desktop"],
    ["GEMINI_CLI", "gemini-cli"],
    ["a\u0007b_c", "ab-c"],
    ["__init__", "-init-"],
  ])("normalizeAgentCatalogKey(%j) => %j", (raw, expected) => {
    expect(normalizeAgentCatalogKey(raw)).toBe(expected);
  });

  it.each([
    ["1", true],
    ["a-b-c", true],
    ["gen_1.0:tab", true],
    ["", false],
    ["has space", false],
    ["has\nline", false],
    ["has/slash", false],
    [null, false],
  ])("isValidSessionGenerationToken(%j) => %s", (tok, expected) => {
    expect(isValidSessionGenerationToken(tok)).toBe(expected);
  });

  it.each([
    ["", true],
    ["ab", true],
    ["abc", true],
    ["abcd", true],
    ["A-Z_09", true],
    ["a", false],
    ["abcde", false],
    ["ab=c", false],
    ["ab+c", false],
    ["ab/c", false],
    [null, false],
  ])("isValidBase64UrlToken(%j) => %s", (tok, expected) => {
    expect(isValidBase64UrlToken(tok)).toBe(expected);
  });

  it.each([
    [1, 0, 1],
    [100, 100, 0],
    [50, 100, 0],
    [Number.POSITIVE_INFINITY, 0, 0],
    [100, Number.NEGATIVE_INFINITY, 0],
  ])("remainingDeadlineMs(%s, %s) => %s", (end, now, expected) => {
    expect(remainingDeadlineMs(end, now)).toBe(expected);
  });

  it.each([
    ["2025-05-01T12:00:00Z", true],
    ["2025-05-01T12:00:00.123+08:00", true],
    ["2025-05-01", true],
    ["", false],
    ["   ", false],
    ["garbage", false],
    ["2025-99-99", false],
    [undefined, false],
  ])("isValidIsoTimestamp(%j) => %s", (ts, expected) => {
    expect(isValidIsoTimestamp(ts)).toBe(expected);
  });

  it.each([
    ["", false],
    ["   ", false],
    ["inbox-1", true],
    ["0123456789abcdef", true],
    ["__proto__", false],
    ["constructor", false],
    ["prototype", false],
    ["x".repeat(MAX_XMTP_INBOX_ID_CHARS + 1), false],
  ])("isValidInboxId(%j) => %s", (id, expected) => {
    expect(isValidInboxId(id)).toBe(expected);
  });

  it.each([
    ["", false],
    ["   ", false],
    ["grp-123", true],
    ["grp\u0000123", false],
    ["grp\t123", false],
    ["x".repeat(MAX_XMTP_GROUP_ID_CHARS + 1), false],
    [123, false],
  ])("isValidGroupId(%j) => %s", (id, expected) => {
    expect(isValidGroupId(id)).toBe(expected);
  });

  it.each([
    ["read", true],
    ["write", true],
    ["tasks", true],
    ["approvals", true],
    ["delete", false],
    ["__proto__", false],
    ["", false],
    [null, false],
  ])("isValidRemoteMcpScopeValue(%j) => %s", (scope, expected) => {
    expect(isValidRemoteMcpScopeValue(scope)).toBe(expected);
  });

  it.each([
    ["idle", true],
    ["working", true],
    ["blocked", true],
    ["needs_review", true],
    ["done", false],
    ["__proto__", false],
    [null, false],
  ])("isValidSeatWorkStateValue(%j) => %s", (state, expected) => {
    expect(isValidSeatWorkStateValue(state)).toBe(expected);
  });

  it.each([
    ["revoking", true],
    ["revoked", true],
    ["active", false],
    ["__proto__", false],
    [undefined, false],
  ])("isAllowedRevocationStatus(%j) => %s", (status, expected) => {
    expect(isAllowedRevocationStatus(status)).toBe(expected);
  });

  it.each([
    ["opening", true],
    ["connecting", true],
    ["syncing", true],
    ["ready", true],
    ["failed", false],
    ["constructor", false],
    [null, false],
  ])("isValidUnlockProgressStage(%j) => %s", (stage, expected) => {
    expect(isValidUnlockProgressStage(stage)).toBe(expected);
  });

  it.each([
    ["slow-2g", true],
    ["2g", true],
    ["3g", true],
    ["4g", true],
    ["SLOW-2G", true],
    ["wifi", false],
    ["5g", false],
    ["", false],
    [null, false],
  ])("isSafePrewarmNetworkType(%j) => %s", (net, expected) => {
    expect(isSafePrewarmNetworkType(net)).toBe(expected);
  });

  it.each([
    ["slow-2g", true],
    ["2g", true],
    ["3g", true],
    ["4g", false],
    ["wifi", false],
    ["", false],
    [undefined, false],
  ])("isSlowEffectiveNetworkType(%j) => %s", (net, expected) => {
    expect(isSlowEffectiveNetworkType(net)).toBe(expected);
  });

  it.each([
    [4096, true],
    [16384, true],
    [65536, true],
    [262144, true],
    [1048576, true],
    [4194304, true],
    [10485760, true],
    [0, false],
    [-4096, false],
    [8192, false],
    [4096.5, false],
  ])("isAllowedBucketSize(%s) => %s", (size, expected) => {
    expect(isAllowedBucketSize(size)).toBe(expected);
  });

  it.each([
    ["a".repeat(64), true],
    ["0123456789abcdef".repeat(4), true],
    ["0123456789ABCDEF".repeat(4), true],
    ["0".repeat(63), false],
    ["0".repeat(65), false],
    ["g".repeat(64), false],
    [null, false],
  ])("isValidSha256Hex(%j) => %s", (hex, expected) => {
    expect(isValidSha256Hex(hex)).toBe(expected);
  });

  it.each([
    ["approvals", true],
    ["agents", true],
    ["room", true],
    ["login", false],
    ["landing", false],
    ["__proto__", false],
    ["constructor", false],
    ["prototype", false],
    [123, false],
  ])("isPrefetchableRoute(%j) => %s", (route, expected) => {
    expect(isPrefetchableRoute(route)).toBe(expected);
  });

  it.each([
    [0, false, 16, true],
    [15, false, 16, true],
    [16, false, 16, false],
    [0, true, 16, false],
    [0, false, 0, false],
    [-1, false, 1, true],
    [0, false, Number.NaN, false],
  ])("canStartPrefetch(%s, %s, %s) => %s", (count, cached, max, expected) => {
    expect(canStartPrefetch(count, cached, max)).toBe(expected);
  });

  it.each([
    ["a", true],
    ["a".repeat(96), true],
    ["a".repeat(97), false],
    ["", false],
    ["   ", false],
    ["a\nb", false],
    [null, false],
  ])("isSafeAttachmentId(%j) => %s", (id, expected) => {
    expect(isSafeAttachmentId(id)).toBe(expected);
  });

  it.each([
    ["file.txt", true],
    ["a".repeat(512), true],
    ["a".repeat(513), false],
    ["", false],
    ["   ", false],
    ["file\u0000.txt", false],
    [42, false],
  ])("isSafeAttachmentFileName(%j) => %s", (name, expected) => {
    expect(isSafeAttachmentFileName(name)).toBe(expected);
  });

  it.each([
    ["", true],
    ["image/png", true],
    ["a".repeat(200), true],
    ["a".repeat(201), false],
    ["image/png\r\n", false],
    [null, false],
  ])("isSafeMimeType(%j) => %s", (mime, expected) => {
    expect(isSafeMimeType(mime)).toBe(expected);
  });

  it.each([
    ["room-1", true],
    ["a".repeat(256), true],
    ["a".repeat(257), false],
    ["", false],
    ["   ", false],
    ["room\n1", false],
    [null, false],
  ])("isValidRoomStorageKey(%j) => %s", (key, expected) => {
    expect(isValidRoomStorageKey(key)).toBe(expected);
  });

  it.each([
    ["rmt_12345678", "rmt_…"],
    ["rmt_1234567", "rmt_1234567"],
    ["a rmt_abcdef12 b rmt_99999999 c", "a rmt_… b rmt_… c"],
    ["clean text", "clean text"],
  ])("redactRemoteMcpSecrets(%j) => %j", (input, expected) => {
    expect(redactRemoteMcpSecrets(input)).toBe(expected);
  });

  it.each([
    [0, 0],
    [-1, 0],
    [0.5, 0.5],
    [1, 1],
    [2, 1],
    [Number.NEGATIVE_INFINITY, 0],
    [Number.NaN, 0],
  ])("clampUnitRatio(%s) => %s", (ratio, expected) => {
    expect(clampUnitRatio(ratio)).toBe(expected);
  });

  it.each([
    [0, 0],
    [-100, 0],
    [1.04, 1],
    [1.05, 1.1],
    [99.96, 100],
    [Number.POSITIVE_INFINITY, 0],
    [Number.NaN, 0],
  ])("clampRoundedMs(%s) => %s", (ms, expected) => {
    expect(clampRoundedMs(ms)).toBe(expected);
  });
});
