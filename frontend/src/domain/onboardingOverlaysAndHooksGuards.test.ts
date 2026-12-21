import { describe, expect, it } from "vitest";
import {
  buildSafeNotificationPayload,
  clampFiniteInt,
  clampViewportHeight,
  clampViewportWidth,
  compareStableTimestampAndId,
  computeKeyboardOverlapPx,
  containsEngineerJargonCopy,
  dedupeByStableId,
  DEFAULT_NOTIFICATION_TITLE,
  DEFAULT_VIEWPORT_WIDTH_PX,
  ENCRYPTED_NOTIFICATION_PLACEHOLDER,
  FALLBACK_DOCUMENT_TITLE,
  hasSingleActiveOverlayInvariant,
  INITIAL_OVERLAY_STACK,
  isPrototypeKey,
  isQuietTimestampValidFuture,
  isSafeEntityId,
  isSafeRecordKey,
  isSafeRelativeRoomPath,
  MAX_DOCUMENT_TITLE_LENGTH,
  MAX_KEYBOARD_OVERLAP_PX,
  MAX_NOTIFICATION_BODY_LENGTH,
  MAX_NOTIFICATION_TAG_LENGTH,
  MAX_NOTIFICATION_TITLE_LENGTH,
  MAX_QUIET_TIMESTAMP_MS,
  MAX_VIEWPORT_HEIGHT_PX,
  MAX_VIEWPORT_WIDTH_PX,
  mergeUniqueSortedByCreatedAt,
  MIN_VIEWPORT_WIDTH_PX,
  normalizePlainSystemNotice,
  normalizeQuietTimestamp,
  safeFiniteNonNegativeInt,
  safeNumericOwnGet,
  safeOwnGet,
  safeParseTimestampMs,
  sanitizeDiscoveredAgentKey,
  sanitizeDocumentTitle,
  sanitizeEntityId,
  sanitizeHelperDisplayLabel,
  sanitizeHttpOrigin,
  sanitizeInviteToken,
  sanitizeNotificationTag,
  sanitizeNotificationTitle,
  scrubNotificationSecrets,
  stripControlAndBidi,
  transitionOverlayStack,
  truncateCodePoints,
} from "./onboardingOverlaysAndHooksGuards";
import {
  formatHelperOriginLabel,
  getHelperPlatformMeta,
  hasHelperJargon,
} from "../lib/domain/helperSetup";
import { partitionRoomsByDone, withRoomDone } from "../lib/domain/homeArchive";
import { summarizeHomeStatus } from "../lib/domain/homeStatus";
import {
  dedupeAttentionItems,
  formatCompactCount,
  safeTimestampMs,
  summarizeHomeWorkspace,
  summarizeSidebarRooms,
} from "../lib/domain/homeWorkspace";
import { applySafeInviteEvent, idleInviteFlow, inviteFlowReducer } from "../lib/domain/inviteFlow";
import {
  normalizePresencePhase,
  sanitizePresenceText,
  summarizeAssistantPresence,
  translatePresencePhase,
} from "../lib/domain/messageStreamPresence";
import {
  normalizeMobileCommandQueue,
  sanitizeAttachmentHint,
  sanitizeFiniteWidth,
} from "../lib/domain/mobileDeckHeaderLayout";
import {
  classifySharedRoomState,
  formatSharedTimestamp,
  normalizeInviteRoomPath,
} from "../lib/domain/onboardingFlow";
import {
  formatLatestConnectionLabel,
  summarizePaletteSelection,
} from "../lib/domain/quickCommandConnect";
import {
  activityBucketLabel,
  buildCleanRuleOverrides,
  classifyActivityBucket,
  formatRoutineCadencePlain,
} from "../lib/domain/roomCreationRoutines";
import { clampRailWidth, computeRailHueBucket } from "../lib/domain/roomKeyboardAccessibility";
import {
  compareRoomMembers,
  presentRoomMember,
  validateHouseRuleDraft,
} from "../lib/domain/roomPermissionsMembers";
import {
  isRoomQuietActiveSafe,
  normalizeRoomQuietUntil,
  ROOM_QUIET_UNTIL_OPEN_SENTINEL,
} from "../lib/domain/roomQuiet";
import { roomShortcut } from "../lib/domain/roomShortcuts";
import { roomStatusView } from "../lib/domain/roomStatusView";
import {
  countActiveAssistantStates,
  mergeMessagesByCreatedAt,
  mergeMessagesByCreatedAtSafe,
  safeStreamTimestampMs,
  streamItemsWithDecisions,
} from "../lib/domain/streamItems";
import { localizeSystemMessageText } from "../lib/domain/systemMessageText";
import {
  fleetPriorityRank,
  initialOverlayStack,
  presentFleetStatus,
  resolveEmptyStateCopy,
  summarizeFleetRoster,
  transitionOverlayStack as overlayTransition,
} from "../lib/domain/workspaceOverlays";
import {
  createNotificationTrackerState,
  evaluateNotificationPayloads,
} from "../hooks/useNotification";
import type { ChatMessage } from "../types/chat";
import type { DisplayMessage } from "../lib/domain/displayMessages";

function makeChatMsg(overrides: Partial<ChatMessage> & { id: string }): ChatMessage {
  return {
    id: overrides.id,
    room_id: overrides.room_id ?? "room-1",
    sender_id: overrides.sender_id ?? "agent-1",
    sender_name: overrides.sender_name ?? "Codex",
    sender_type: overrides.sender_type ?? "agent",
    content: overrides.content ?? "任务已完成",
    msg_type: overrides.msg_type ?? "text",
    created_at: overrides.created_at ?? "2026-12-21T00:00:00Z",
  };
}

function makeDisplayMsg(overrides: Partial<DisplayMessage> & { id: string }): DisplayMessage {
  return {
    ...makeChatMsg(overrides),
    actor: overrides.actor ?? "cloud",
    sourceSubtitle: overrides.sourceSubtitle ?? "云端助手",
    ...(overrides.xmtpSenderInboxId ? { xmtpSenderInboxId: overrides.xmtpSenderInboxId } : {}),
  };
}

describe("prototype key & safe record guards", () => {
  const protoKeys = [
    "__proto__",
    "constructor",
    "prototype",
    "toString",
    "valueOf",
    "hasOwnProperty",
    "isPrototypeOf",
    "propertyIsEnumerable",
    "toLocaleString",
  ];

  it.each(protoKeys)("isPrototypeKey rejects %s", (key) => {
    expect(isPrototypeKey(key)).toBe(true);
    expect(isSafeRecordKey(key)).toBe(false);
    expect(isSafeEntityId(key)).toBe(false);
    expect(sanitizeEntityId(key)).toBeNull();
  });

  it.each([null, undefined, 0, 123, {}, [], true, ""])("isSafeRecordKey rejects non-safe value %j", (val) => {
    expect(isSafeRecordKey(val)).toBe(false);
    expect(isSafeEntityId(val)).toBe(false);
  });

  it("safeOwnGet returns own keys and blocks inherited prototype properties", () => {
    const map = { alpha: 1, beta: 2 };
    expect(safeOwnGet(map, "alpha")).toBe(1);
    expect(safeOwnGet(map, "beta")).toBe(2);
    expect(safeOwnGet(map, "missing")).toBeUndefined();
    for (const key of protoKeys) {
      expect(safeOwnGet(map, key)).toBeUndefined();
    }
  });

  it("safeOwnGet rejects non-string keys", () => {
    expect(safeOwnGet({ a: "ok" }, 1)).toBeUndefined();
    expect(safeOwnGet({ a: "ok" }, null)).toBeUndefined();
    expect(safeOwnGet({ a: "ok" }, undefined)).toBeUndefined();
  });

  it("safeNumericOwnGet returns only finite own integer keys", () => {
    const labels: Record<number, string> = { 0: "周日", 1: "周一", 7: "周日" };
    expect(safeNumericOwnGet(labels, 0)).toBe("周日");
    expect(safeNumericOwnGet(labels, 1)).toBe("周一");
    expect(safeNumericOwnGet(labels, 7)).toBe("周日");
    expect(safeNumericOwnGet(labels, 2)).toBeUndefined();
    expect(safeNumericOwnGet(labels, NaN)).toBeUndefined();
    expect(safeNumericOwnGet(labels, Infinity)).toBeUndefined();
    expect(safeNumericOwnGet(labels, 1.5)).toBeUndefined();
    expect(safeNumericOwnGet(labels, "1")).toBeUndefined();
  });
});

describe("viewport width/height & keyboard overlap guards", () => {
  it.each([
    [NaN, DEFAULT_VIEWPORT_WIDTH_PX],
    [Infinity, DEFAULT_VIEWPORT_WIDTH_PX],
    [-Infinity, DEFAULT_VIEWPORT_WIDTH_PX],
    [0, DEFAULT_VIEWPORT_WIDTH_PX],
    [-390, DEFAULT_VIEWPORT_WIDTH_PX],
    [1, MIN_VIEWPORT_WIDTH_PX],
    [390.4, 390],
    [390.6, 391],
    [1440, 1440],
    [999_999, MAX_VIEWPORT_WIDTH_PX],
  ])("clampViewportWidth(%j) -> %j", (input, expected) => {
    expect(clampViewportWidth(input)).toBe(expected);
  });

  it("clampViewportWidth handles non-number inputs and invalid fallback", () => {
    expect(clampViewportWidth("390", 800)).toBe(800);
    expect(clampViewportWidth(null, NaN)).toBe(DEFAULT_VIEWPORT_WIDTH_PX);
    expect(clampViewportWidth(undefined, -5)).toBe(MIN_VIEWPORT_WIDTH_PX);
    expect(clampViewportWidth(0, 999_999)).toBe(MAX_VIEWPORT_WIDTH_PX);
  });

  it.each([
    [NaN, 0],
    [-100, 0],
    [0, 0],
    [768.4, 768],
    [999_999, MAX_VIEWPORT_HEIGHT_PX],
  ])("clampViewportHeight(%j) -> %j", (input, expected) => {
    expect(clampViewportHeight(input)).toBe(expected);
  });

  it("computeKeyboardOverlapPx calculates exact overlap at scale=1", () => {
    expect(computeKeyboardOverlapPx({ innerHeight: 844, visualHeight: 500, offsetTop: 20, scale: 1 })).toBe(324);
    expect(computeKeyboardOverlapPx({ innerHeight: 800, visualHeight: 800, offsetTop: 0, scale: 1 })).toBe(0);
    expect(computeKeyboardOverlapPx({ innerHeight: 800, visualHeight: 900, offsetTop: 0, scale: 1 })).toBe(0);
  });

  it("computeKeyboardOverlapPx returns 0 during pinch zoom or invalid scale", () => {
    expect(computeKeyboardOverlapPx({ innerHeight: 844, visualHeight: 400, offsetTop: 0, scale: 2 })).toBe(0);
    expect(computeKeyboardOverlapPx({ innerHeight: 844, visualHeight: 400, offsetTop: 0, scale: NaN })).toBe(0);
    expect(computeKeyboardOverlapPx({ innerHeight: 844, visualHeight: 400, offsetTop: 0, scale: 0.99 })).toBe(0);
    expect(computeKeyboardOverlapPx({ innerHeight: 844, visualHeight: 400, offsetTop: 0, scale: Infinity })).toBe(0);
  });

  it("computeKeyboardOverlapPx clamps negative/NaN/huge metrics safely", () => {
    expect(computeKeyboardOverlapPx({ innerHeight: NaN, visualHeight: 400, offsetTop: 0, scale: 1 })).toBe(0);
    expect(computeKeyboardOverlapPx({ innerHeight: 800, visualHeight: NaN, offsetTop: 0, scale: 1 })).toBe(0);
    expect(computeKeyboardOverlapPx({ innerHeight: 800, visualHeight: 500, offsetTop: -100, scale: 1 })).toBe(300);
    expect(computeKeyboardOverlapPx({ innerHeight: 16_000, visualHeight: 0, offsetTop: 0, scale: 1 })).toBe(MAX_KEYBOARD_OVERLAP_PX);
    expect(computeKeyboardOverlapPx({ innerHeight: 800, visualHeight: -20, offsetTop: 0, scale: 1 })).toBe(0);
  });
});

describe("document title sanitization", () => {
  it("strips control characters, newlines, and bidi overrides", () => {
    expect(sanitizeDocumentTitle("项目室\r\n\t · \u202eParlor\u0000")).toBe("项目室 · Parlor");
    expect(sanitizeDocumentTitle("\u2066\u2067安全房间\u2069")).toBe("安全房间");
  });

  it.each(["", "   ", "\n\t\r", "\u0000\u001f", null, undefined, 42])(
    "falls back to Parlor for blank or invalid title %j",
    (raw) => {
      expect(sanitizeDocumentTitle(raw)).toBe(FALLBACK_DOCUMENT_TITLE);
    },
  );

  it("truncates overly long titles by Unicode code points without splitting surrogate pairs", () => {
    const longEmojiTitle = "🚀".repeat(120);
    const result = sanitizeDocumentTitle(longEmojiTitle);
    expect(Array.from(result).length).toBeLessThanOrEqual(MAX_DOCUMENT_TITLE_LENGTH);
    expect(result.endsWith("…")).toBe(true);
    expect(result).not.toContain("\uFFFD");
  });

  it("uses custom fallback safely when non-empty", () => {
    expect(sanitizeDocumentTitle("", "我的工作台\n")).toBe("我的工作台");
    expect(sanitizeDocumentTitle("", "   ")).toBe(FALLBACK_DOCUMENT_TITLE);
  });
});

describe("zero-plaintext OS notification guards", () => {
  it("ALWAYS redacts decrypted chat content when encrypted=true", () => {
    const secretChat = "这是高度机密的合同金额 5000 万元";
    const payload = buildSafeNotificationPayload({
      senderName: "Codex",
      content: secretChat,
      id: "msg-enc-1",
      encrypted: true,
    });
    expect(payload.title).toBe("Codex 回复了");
    expect(payload.body).toBe(ENCRYPTED_NOTIFICATION_PLACEHOLDER);
    expect(payload.body).not.toContain(secretChat);
    expect(payload.redacted).toBe(true);
    expect(payload.tag).toBe("msg-enc-1");
  });

  it("ALWAYS redacts when hasXmtpSender=true even if encrypted flag omitted", () => {
    const payload = buildSafeNotificationPayload({
      senderName: "Claude",
      content: "私密财务报表已解密",
      id: "xmtp-msg-1",
      hasXmtpSender: true,
    });
    expect(payload.body).toBe(ENCRYPTED_NOTIFICATION_PLACEHOLDER);
    expect(payload.body).not.toContain("财务报表");
    expect(payload.redacted).toBe(true);
  });

  it("scrubs secrets from non-encrypted notification bodies", () => {
    const awsKeyFixture = "AKIA" + "IOSFODNN7EXAMPLE";
    const openAiKeyFixture = "sk-" + "1234567890abcdefghijklmnop";
    const pemBeginFixture = "-----BEGIN RSA " + "PRIVATE KEY-----";
    const pemEndFixture = "-----END RSA " + "PRIVATE KEY-----";
    const cases = [
      `token ghp_${"A1b2".repeat(8)}`,
      `aws ${awsKeyFixture}`,
      `openai ${openAiKeyFixture}`,
      "Authorization: Bearer abcdefghijklmnopqrstuvwxyz",
      "https://example.com?token=supersecret123",
      `${pemBeginFixture}\nabc\n${pemEndFixture}`,
    ];
    for (const raw of cases) {
      const scrubbed = scrubNotificationSecrets(raw);
      expect(scrubbed.redacted).toBe(true);
      expect(scrubbed.text).not.toContain("supersecret123");
      expect(scrubbed.text).not.toContain(awsKeyFixture);
      expect(scrubbed.text).not.toContain("ghp_");
      expect(scrubbed.text).not.toContain("sk-1234567890");
    }
  });

  it("strips emojis, control chars, and newlines from notification title", () => {
    const title = sanitizeNotificationTitle("🤖\n\u202eCodex\t回复了\r\n");
    expect(title).toBe("Codex 回复了");
    expect(/\p{Extended_Pictographic}/u.test(title)).toBe(false);
    expect(sanitizeNotificationTitle("🎉🚀")).toBe(DEFAULT_NOTIFICATION_TITLE);
    expect(sanitizeNotificationTitle("x".repeat(200)).length).toBeLessThanOrEqual(MAX_NOTIFICATION_TITLE_LENGTH);
  });

  it("sanitizes notification tag and caps length", () => {
    expect(sanitizeNotificationTag("room 1\nmsg\t2")).toBe("room-1-msg-2");
    expect(sanitizeNotificationTag("   ")).toBe("parlor-notification");
    expect(sanitizeNotificationTag("a".repeat(300)).length).toBe(MAX_NOTIFICATION_TAG_LENGTH);
  });

  it("replaces empty non-encrypted body with safe placeholder", () => {
    const payload = buildSafeNotificationPayload({ senderName: "Helper", content: "   \n  ", id: "m1" });
    expect(payload.body).toBe(ENCRYPTED_NOTIFICATION_PLACEHOLDER);
    expect(payload.redacted).toBe(true);
  });

  it("truncates long non-encrypted body cleanly", () => {
    const payload = buildSafeNotificationPayload({ senderName: "Helper", content: "你".repeat(200), id: "m2" });
    expect(Array.from(payload.body).length).toBeLessThanOrEqual(MAX_NOTIFICATION_BODY_LENGTH);
  });

  it("useNotification evaluateNotificationPayloads redacts XMTP messages end-to-end", () => {
    const tracker = createNotificationTrackerState();
    evaluateNotificationPayloads(tracker, {
      messages: [],
      scopeKey: "enc-room",
      ready: true,
      enabled: true,
      currentUserId: "me",
    });

    const xmtpMsg = makeDisplayMsg({
      id: "xmtp-live-1",
      sender_name: "Codex",
      content: "超级私密内容 12345",
      xmtpSenderInboxId: "inbox-abc",
    });
    const payloads = evaluateNotificationPayloads(tracker, {
      messages: [xmtpMsg],
      scopeKey: "enc-room",
      ready: true,
      enabled: true,
      currentUserId: "me",
    });
    expect(payloads).toEqual([
      {
        title: "Codex 回复了",
        body: ENCRYPTED_NOTIFICATION_PLACEHOLDER,
        tag: "xmtp-live-1",
      },
    ]);
  });

  it("useNotification evaluateNotificationPayloads redacts when encrypted=true even without inbox id", () => {
    const tracker = createNotificationTrackerState();
    evaluateNotificationPayloads(tracker, {
      messages: [],
      scopeKey: "enc-room-2",
      ready: true,
      enabled: true,
      encrypted: true,
    });
    const payloads = evaluateNotificationPayloads(tracker, {
      messages: [makeChatMsg({ id: "m-secret", content: "绝密会议纪要" })],
      scopeKey: "enc-room-2",
      ready: true,
      enabled: true,
      encrypted: true,
    });
    expect(payloads[0]?.body).toBe(ENCRYPTED_NOTIFICATION_PLACEHOLDER);
    expect(payloads[0]?.body).not.toContain("绝密会议纪要");
  });

  it("useNotification ignores invalid/prototype message IDs", () => {
    const tracker = createNotificationTrackerState();
    evaluateNotificationPayloads(tracker, {
      messages: [],
      scopeKey: "r1",
      ready: true,
      enabled: true,
    });
    const payloads = evaluateNotificationPayloads(tracker, {
      messages: [
        makeChatMsg({ id: "__proto__" }),
        makeChatMsg({ id: "" }),
        makeChatMsg({ id: "   " }),
      ],
      scopeKey: "r1",
      ready: true,
      enabled: true,
    });
    expect(payloads).toEqual([]);
  });
});

describe("overlay stack mutual exclusion state machine", () => {
  it("never leaves two modal overlays active simultaneously", () => {
    let state = INITIAL_OVERLAY_STACK;
    state = transitionOverlayStack(state, { type: "open", id: "members" });
    expect(state.activeModal).toBe("members");
    expect(hasSingleActiveOverlayInvariant(state)).toBe(true);

    state = transitionOverlayStack(state, { type: "open", id: "invite" });
    expect(state.activeModal).toBe("invite");
    expect(state.history).toEqual(["members"]);
    expect(hasSingleActiveOverlayInvariant(state)).toBe(true);

    state = transitionOverlayStack(state, { type: "escape" });
    expect(state.activeModal).toBe("members");
    expect(state.history).toEqual([]);
    expect(hasSingleActiveOverlayInvariant(state)).toBe(true);
  });

  it("toggle opens when closed, closes when active, switches when another is active", () => {
    let state = transitionOverlayStack(INITIAL_OVERLAY_STACK, { type: "toggle", id: "search" });
    expect(state.activeModal).toBe("search");
    state = transitionOverlayStack(state, { type: "toggle", id: "settings" });
    expect(state.activeModal).toBe("settings");
    state = transitionOverlayStack(state, { type: "toggle", id: "settings" });
    expect(state.activeModal).toBe("search");
  });

  it("open is idempotent for the already active modal", () => {
    const first = transitionOverlayStack(INITIAL_OVERLAY_STACK, { type: "open", id: "inspector" });
    const second = transitionOverlayStack(first, { type: "open", id: "inspector" });
    expect(second).toEqual(first);
  });

  it("rejects prototype keys and blank IDs", () => {
    let state = transitionOverlayStack(INITIAL_OVERLAY_STACK, { type: "open", id: "__proto__" });
    expect(state.activeModal).toBeNull();
    state = transitionOverlayStack(state, { type: "open", id: "constructor" });
    expect(state.activeModal).toBeNull();
    state = transitionOverlayStack(state, { type: "open", id: "   " });
    expect(state.activeModal).toBeNull();
  });

  it("caps history length to prevent unbounded growth", () => {
    let state = INITIAL_OVERLAY_STACK;
    for (let i = 0; i < 25; i += 1) {
      state = transitionOverlayStack(state, { type: "open", id: `modal-${i}` });
    }
    expect(state.activeModal).toBe("modal-24");
    expect(state.history.length).toBeLessThanOrEqual(8);
    expect(hasSingleActiveOverlayInvariant(state)).toBe(true);
  });

  it("close with non-active id removes it from history without closing active modal", () => {
    let state = transitionOverlayStack(INITIAL_OVERLAY_STACK, { type: "open", id: "a" });
    state = transitionOverlayStack(state, { type: "open", id: "b" });
    state = transitionOverlayStack(state, { type: "close", id: "a" });
    expect(state.activeModal).toBe("b");
    expect(state.history).toEqual([]);
  });

  it("reset always clears active modal and history", () => {
    const opened = transitionOverlayStack(INITIAL_OVERLAY_STACK, { type: "open", id: "a" });
    expect(transitionOverlayStack(opened, { type: "reset" })).toEqual(INITIAL_OVERLAY_STACK);
  });

  it("workspaceOverlays re-exports overlay stack helpers", () => {
    expect(initialOverlayStack.activeModal).toBeNull();
    expect(overlayTransition(initialOverlayStack, { type: "open", id: "peek" }).activeModal).toBe("peek");
  });
});

describe("quiet timestamp boundary guards", () => {
  it.each([NaN, Infinity, -Infinity, 0, -100, "123", null, undefined])(
    "normalizeQuietTimestamp rejects invalid value %j",
    (val) => {
      expect(normalizeQuietTimestamp(val)).toBeNull();
      expect(isQuietTimestampValidFuture(val, 1000)).toBe(false);
    },
  );

  it("preserves sentinel and rejects past/equal timestamps", () => {
    expect(normalizeQuietTimestamp(MAX_QUIET_TIMESTAMP_MS)).toBe(MAX_QUIET_TIMESTAMP_MS);
    expect(normalizeQuietTimestamp(1234.9)).toBe(1234);
    expect(isQuietTimestampValidFuture(2000, 1000)).toBe(true);
    expect(isQuietTimestampValidFuture(1000, 1000)).toBe(false);
    expect(isQuietTimestampValidFuture(999, 1000)).toBe(false);
    expect(isQuietTimestampValidFuture(2000, NaN)).toBe(false);
    expect(normalizeRoomQuietUntil(ROOM_QUIET_UNTIL_OPEN_SENTINEL)).toBe(ROOM_QUIET_UNTIL_OPEN_SENTINEL);
    expect(isRoomQuietActiveSafe(ROOM_QUIET_UNTIL_OPEN_SENTINEL, 1_700_000_000_000)).toBe(true);
    expect(isRoomQuietActiveSafe(NaN, 1_700_000_000_000)).toBe(false);
  });
});

describe("invite, origin, path & local agent discovery sanitization", () => {
  it.each([
    "javascript:alert(1)",
    "data:text/html,<h1>x</h1>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "ftp://example.com",
    "https://user:pass@example.com",
    "",
    "not-a-url",
  ])("sanitizeHttpOrigin rejects unsafe origin %s", (origin) => {
    expect(sanitizeHttpOrigin(origin)).toBeNull();
  });

  it("sanitizeHttpOrigin accepts clean http/https origins", () => {
    expect(sanitizeHttpOrigin("https://parlor.app/rooms/1?a=2")).toBe("https://parlor.app");
    expect(sanitizeHttpOrigin("http://127.0.0.1:5173")).toBe("http://127.0.0.1:5173");
  });

  it.each([
    "//evil.com/rooms/1",
    "javascript:alert(1)",
    "/rooms/../admin",
    "/rooms/1\\evil",
    "/other/path",
    "/rooms/",
    "/rooms/1\nX-Inject: 1",
  ])("isSafeRelativeRoomPath rejects %s", (path) => {
    expect(isSafeRelativeRoomPath(path)).toBe(false);
  });

  it("isSafeRelativeRoomPath accepts valid room paths", () => {
    expect(isSafeRelativeRoomPath("/rooms/room-1")).toBe(true);
    expect(isSafeRelativeRoomPath("/rooms/room-1?invite=tok123")).toBe(true);
  });

  it("sanitizeInviteToken rejects whitespace, control chars, proto keys, and oversized tokens", () => {
    expect(sanitizeInviteToken("abc-123_XYZ")).toBe("abc-123_XYZ");
    expect(sanitizeInviteToken("tok with space")).toBeNull();
    expect(sanitizeInviteToken("__proto__")).toBeNull();
    expect(sanitizeInviteToken("a".repeat(1200))).toBeNull();
    expect(sanitizeInviteToken("tok\u202e\n123")).toBe("tok123");
  });

  it("sanitizeDiscoveredAgentKey validates format and blocks injection/prototype keys", () => {
    expect(sanitizeDiscoveredAgentKey("claude-code:local")).toBe("claude-code:local");
    expect(sanitizeDiscoveredAgentKey("codex_v2.0")).toBe("codex_v2.0");
    expect(sanitizeDiscoveredAgentKey("__proto__")).toBeNull();
    expect(sanitizeDiscoveredAgentKey("bad key")).toBeNull();
    expect(sanitizeDiscoveredAgentKey("../evil")).toBeNull();
    expect(sanitizeDiscoveredAgentKey("a".repeat(200))).toBeNull();
  });

  it("sanitizeHelperDisplayLabel strips control chars and truncates", () => {
    expect(sanitizeHelperDisplayLabel("  助手\n\u202eA  ")).toBe("助手 A");
    expect(sanitizeHelperDisplayLabel("", "默认助手")).toBe("默认助手");
    expect(Array.from(sanitizeHelperDisplayLabel("字".repeat(100), "助手", 12)).length).toBeLessThanOrEqual(12);
  });
});

describe("stream deduplication, stable merge & plain system notice", () => {
  it("dedupeByStableId removes duplicates, nulls, blank IDs, and prototype IDs", () => {
    const out = dedupeByStableId(
      [
        { id: "a", v: 1 },
        { id: "a", v: 2 },
        { id: "__proto__", v: 3 },
        { id: "", v: 4 },
        { id: "b", v: 5 },
      ],
      (item) => item.id,
    );
    expect(out).toEqual([
      { id: "a", v: 1 },
      { id: "b", v: 5 },
    ]);
  });

  it("mergeUniqueSortedByCreatedAt is idempotent and stably sorted", () => {
    const m1 = { id: "m1", created_at: "2026-12-21T00:00:01Z" };
    const m2 = { id: "m2", created_at: "2026-12-21T00:00:01Z" };
    const m3 = { id: "m3", created_at: "2026-12-21T00:00:02Z" };
    const once = mergeUniqueSortedByCreatedAt([m3, m2], [m1, m2]);
    const twice = mergeUniqueSortedByCreatedAt(once, [m1, m2, m3]);
    expect(once).toEqual([m1, m2, m3]);
    expect(twice).toEqual(once);
  });

  it("compareStableTimestampAndId handles invalid timestamps deterministically", () => {
    expect(compareStableTimestampAndId("invalid", "a", "invalid", "b")).toBeLessThan(0);
    expect(compareStableTimestampAndId("invalid", "b", "2026-01-01T00:00:00Z", "a")).toBeLessThan(0);
  });

  it("normalizePlainSystemNotice defends against prototype keys", () => {
    const dict = { "Connection error": "连接出现异常，请稍后重试。" };
    expect(normalizePlainSystemNotice("Connection error", dict)).toBe("连接出现异常，请稍后重试。");
    expect(normalizePlainSystemNotice("__proto__", dict)).toBe("__proto__");
    expect(normalizePlainSystemNotice("toString", dict)).toBe("toString");
    expect(normalizePlainSystemNotice("constructor", dict)).toBe("constructor");
  });

  it("containsEngineerJargonCopy detects leaked technical tokens", () => {
    expect(containsEngineerJargonCopy("XMTP payload failed")).toBe(true);
    expect(containsEngineerJargonCopy("0x" + "a".repeat(40))).toBe(true);
    expect(containsEngineerJargonCopy("有新成员加入了房间。")).toBe(false);
  });

  it("clampFiniteInt, safeFiniteNonNegativeInt, safeParseTimestampMs handle boundaries", () => {
    expect(clampFiniteInt(NaN, 10, 20, 15)).toBe(15);
    expect(clampFiniteInt(99, 10, 20, 15)).toBe(20);
    expect(clampFiniteInt(-5, 10, 20, 15)).toBe(10);
    expect(safeFiniteNonNegativeInt(-1, 3)).toBe(3);
    expect(safeFiniteNonNegativeInt(Infinity, 0)).toBe(0);
    expect(safeFiniteNonNegativeInt(4.9, 0)).toBe(4);
    expect(safeParseTimestampMs("bad")).toBeNull();
    expect(safeParseTimestampMs("2026-12-21T00:00:00Z")).toBe(Date.parse("2026-12-21T00:00:00Z"));
  });

  it("stripControlAndBidi and truncateCodePoints work on Unicode strings", () => {
    expect(stripControlAndBidi("a\u0000\u202eb\tc\nd")).toBe("a b c d");
    expect(truncateCodePoints("一二三四五六", 4)).toBe("一二三…");
    expect(truncateCodePoints("短", 4)).toBe("短");
    expect(truncateCodePoints("🚀🎉🔥", 1)).toBe("🚀");
  });
});

describe("hardened behavior across all whitelisted domain modules", () => {
  it("systemMessageText does not leak prototype properties", () => {
    expect(localizeSystemMessageText("__proto__")).toBe("__proto__");
    expect(localizeSystemMessageText("constructor")).toBe("constructor");
    expect(localizeSystemMessageText("toString")).toBe("toString");
    expect(localizeSystemMessageText("valueOf")).toBe("valueOf");
    expect(localizeSystemMessageText("hasOwnProperty")).toBe("hasOwnProperty");
    expect(localizeSystemMessageText("Connection error")).toBe("连接出现异常，请稍后重试。");
  });

  it("helperSetup blocks prototype platform lookups and unsafe origins", () => {
    const meta = getHelperPlatformMeta("__proto__" as never);
    expect(meta.id).toBe("linux");
    expect(formatHelperOriginLabel("javascript:alert(1)")).toBe("当前站点");
    expect(formatHelperOriginLabel("https://parlor.local/helper")).toBe("parlor.local");
    expect(hasHelperJargon("连接已就绪")).toBe(false);
  });

  it("homeArchive ignores blank and prototype room IDs", () => {
    const done = withRoomDone(new Set(["r1"]), "__proto__", true);
    expect(done.has("__proto__")).toBe(false);
    expect(done.has("r1")).toBe(true);
    const { activeRooms, archivedRooms } = partitionRoomsByDone(
      [{ id: "r1" }, { id: "r2" }, { id: "__proto__" }, { id: "" }],
      done,
    );
    expect(activeRooms.map((r) => r.id)).toEqual(["r2"]);
    expect(archivedRooms.map((r) => r.id)).toEqual(["r1"]);
  });

  it("homeStatus clamps NaN and negative counts safely", () => {
    const summary = summarizeHomeStatus({
      rooms: [{ id: "r1", name: "R1", description: "", created_at: "invalid" }],
      seatsByRoom: new Map(),
      activityByRoom: new Map(),
      pendingApprovals: -5,
      workStateSummary: { working: NaN, blocked: -2, needsReview: Infinity },
      nowMs: NaN,
    });
    expect(summary.pendingApprovals).toBe(0);
    expect(summary.workingAssistantCount).toBe(0);
    expect(summary.blockedAssistantCount).toBe(0);
    expect(summary.needsReviewCount).toBe(0);
    expect(Number.isFinite(summary.waitingCount)).toBe(true);
  });

  it("homeWorkspace dedupes safely and clamps NaN counts", () => {
    expect(formatCompactCount(NaN)).toBe("0");
    expect(formatCompactCount(-9)).toBe("0");
    expect(formatCompactCount(120, 99)).toBe("99+");
    expect(safeTimestampMs("bad-date")).toBe(0);
    expect(dedupeAttentionItems([
      { id: "__proto__", kind: "blocked", roomId: "r1" } as never,
      { id: "ok-1", kind: "blocked", roomId: "r1" } as never,
      { id: "ok-1", kind: "blocked", roomId: "r1" } as never,
    ])).toHaveLength(1);
    const sidebar = summarizeSidebarRooms([
      { status: "decide", pinned: true, unread: NaN },
      { status: "working", pinned: false, unread: -3 },
    ]);
    expect(sidebar.unreadCount).toBe(0);
    expect(summarizeHomeWorkspace({
      rooms: [],
      statusByRoomId: new Map(),
      activeAttentionItems: [],
      archivedCount: NaN,
    }).archivedCount).toBe(0);
  });

  it("inviteFlow applySafeInviteEvent blocks invalid tokens and strips control chars", () => {
    expect(applySafeInviteEvent(idleInviteFlow, { type: "accept", token: "bad token" })).toEqual(idleInviteFlow);
    expect(applySafeInviteEvent(idleInviteFlow, { type: "accept", token: "__proto__" })).toEqual(idleInviteFlow);
    const accepting = applySafeInviteEvent(idleInviteFlow, { type: "accept", token: "tok_12345" });
    const failed = applySafeInviteEvent(accepting, { type: "acceptFailed", token: "tok_12345", message: "失败\r\n\u202e详情" });
    expect(failed).toEqual({ kind: "acceptFailed", token: "tok_12345", message: "失败 详情" });
    expect(inviteFlowReducer(accepting, { type: "accepted", token: "tok_other" })).toEqual(accepting);
  });

  it("messageStreamPresence guards prototype phases and strips bidi chars", () => {
    expect(normalizePresencePhase("__proto__")).toBe("idle");
    expect(normalizePresencePhase("constructor")).toBe("idle");
    expect(translatePresencePhase("toString")).toBe("待命");
    expect(sanitizePresenceText("\u202e正在整理\n")).toBe("正在整理");
    const summary = summarizeAssistantPresence([
      { seatId: "s1", label: "助手A", phase: "__proto__" },
    ]);
    expect(summary.counts.idle).toBe(1);
  });

  it("mobileDeckHeaderLayout clamps widths and strips attachment hint control chars", () => {
    expect(sanitizeFiniteWidth(NaN)).toBe(0);
    expect(sanitizeFiniteWidth(-10)).toBe(0);
    expect(sanitizeFiniteWidth(999_999)).toBe(MAX_VIEWPORT_WIDTH_PX);
    expect(sanitizeAttachmentHint("file\r\n\u202ename.pdf")).toBe("file name.pdf");
    const queue = normalizeMobileCommandQueue(
      [
        { id: "c1", kind: "reply", label: "回复" },
        { id: "c2", kind: "unlock", label: "解锁" },
      ],
      [],
      [],
    );
    expect(queue.active?.id).toBe("c2");
  });

  it("onboardingFlow rejects protocol-relative paths and invalid timestamps", () => {
    expect(normalizeInviteRoomPath("//evil.com/rooms/1")).toBeNull();
    expect(normalizeInviteRoomPath("/rooms/room-1?invite=tok_ok")).toBe("/rooms/room-1?invite=tok_ok");
    expect(formatSharedTimestamp("not-a-date")).toBe("时间未知");
    const state = classifySharedRoomState({
      loading: false,
      error: "",
      roomName: "房间\n\u202e一",
      messageCount: NaN,
    });
    expect(state).toEqual({ kind: "empty", roomName: "房间 一" });
  });

  it("quickCommandConnect clamps palette counts and strips control chars in connection label", () => {
    expect(summarizePaletteSelection(NaN, 5)).toBe("尚未选中事项");
    expect(summarizePaletteSelection(99, 3)).toBe("已选 3 / 3 项");
    expect(formatLatestConnectionLabel("invalid")).toBe("尚未连接");
    expect(formatLatestConnectionLabel("2026-12-21T00:00:00Z", "Codex\n\u202eApp")).not.toContain("\u202e");
  });

  it("roomCreationRoutines defends against prototype scope keys and non-integer weekdays", () => {
    const cleaned = buildCleanRuleOverrides({
      scopes: Object.fromEntries([
        ["__proto__", "cannot"],
        ["constructor", "ask"],
        ["gmail.send", "ask"],
      ]) as Record<string, "ask" | "cannot">,
      notes: ["  保留备注  ", ""],
      teamConfigMarkdown: "# team",
    });
    expect(Object.prototype.hasOwnProperty.call(cleaned.house_rules.scopes, "gmail.send")).toBe(true);
    expect(Object.prototype.hasOwnProperty.call(cleaned.house_rules.scopes, "constructor")).toBe(false);
    expect(formatRoutineCadencePlain({ kind: "weekly", weekday: 99, hour: 9 })).toContain("每周");
    expect(classifyActivityBucket("invalid")).toBe("undated");
    expect(activityBucketLabel("__proto__" as never)).toBe("时间未记录");
  });

  it("roomKeyboardAccessibility clamps NaN widths and hashes prototype room IDs safely", () => {
    expect(clampRailWidth(NaN)).toBe(272);
    expect(clampRailWidth(-50)).toBe(184);
    expect(clampRailWidth(9999)).toBe(360);
    expect(computeRailHueBucket("__proto__")).toBe(computeRailHueBucket(""));
  });

  it("roomPermissionsMembers rejects prototype rule scopes and handles unknown roles", () => {
    const draft = validateHouseRuleDraft(
      [{ scope: "__proto__", decision: "cannot" }, { scope: "gmail.send", decision: "ask" }],
      "备注",
    );
    expect(draft.validRows).toEqual([{ scope: "gmail.send", decision: "ask" }]);
    const member = presentRoomMember({ role: "__proto__", username: "alice" }, false);
    expect(member.roleLabel).toBe("成员");
    expect(compareRoomMembers({ role: "owner", username: "a" }, { role: "member", username: "b" })).toBeLessThan(0);
  });

  it("roomShortcuts ignores prototype keys and invalid events", () => {
    const base = { altKey: false, ctrlKey: false, metaKey: false, shiftKey: false, isComposing: false, keyCode: 0, defaultPrevented: false, repeat: false };
    expect(roomShortcut({ ...base, key: "__proto__" }, { editing: false, overlayOpen: false, canCompose: true })).toBeNull();
    expect(roomShortcut({ ...base, key: "/" }, { editing: false, overlayOpen: false, canCompose: true })).toBe("slash");
    expect(roomShortcut(null as never, { editing: false, overlayOpen: false, canCompose: true })).toBeNull();
  });

  it("roomStatusView strips control chars from error messages", () => {
    const view = roomStatusView(
      { kind: "error", message: "出错了\r\n\u202e请重试" },
      idleInviteFlow,
    );
    expect(view).toEqual({ kind: "error", message: "出错了 请重试" });
    const emptyErr = roomStatusView({ kind: "error", message: "   \n  " }, idleInviteFlow);
    expect(emptyErr).toEqual({ kind: "error", message: "连接出现异常，请稍后重试。" });
  });

  it("streamItems deduplicates messages and ignores invalid assistant states", () => {
    const a = makeDisplayMsg({ id: "m1", created_at: "2026-12-21T00:00:01Z" });
    const b = makeDisplayMsg({ id: "m2", created_at: "2026-12-21T00:00:02Z" });
    expect(mergeMessagesByCreatedAt([b], [a])).toEqual([a, b]);
    expect(mergeMessagesByCreatedAtSafe([b, a], [a])).toEqual([a, b]);
    const items = streamItemsWithDecisions({
      messages: [a, a, makeDisplayMsg({ id: "__proto__" })],
      requests: [],
      canDecide: true,
    });
    expect(items).toHaveLength(1);
    expect(countActiveAssistantStates([
      { seatId: "s1", label: "A", workState: "working", updatedAt: null },
      { seatId: "s2", label: "B", workState: "__proto__" as never, updatedAt: null },
    ])).toEqual({ working: 1, blocked: 0, needs_review: 0 });
    expect(safeStreamTimestampMs("invalid")).toBe(0);
  });

  it("workspaceOverlays guards fleet status and empty state prototype lookups", () => {
    expect(fleetPriorityRank("__proto__" as never)).toBe(4);
    expect(presentFleetStatus("constructor" as never).rawState).toBe("idle");
    expect(resolveEmptyStateCopy("__proto__" as never).scene).toBe("room");
    const summary = summarizeFleetRoster([
      { id: "a1", name: "助手", roomId: "r1", state: "toString" as never, source: "cloud" },
    ]);
    expect(summary.buckets.idle).toBe(1);
  });

  describe("expanded boundary & matrix checks across all 26 modules", () => {
    it.each([
      ["mac", "mac"],
      ["windows", "windows"],
      ["linux", "linux"],
      ["mobile", "mobile"],
      ["toString", "linux"],
      ["valueOf", "linux"],
      ["constructor", "linux"],
      ["prototype", "linux"],
    ])("helperSetup getHelperPlatformMeta(%s) -> %s", (input, expected) => {
      expect(getHelperPlatformMeta(input as never).id).toBe(expected);
    });

    it.each([
      ["http://localhost:3000", "localhost:3000"],
      ["https://example.com:8443/path", "example.com:8443"],
      ["data:text/html,hi", "当前站点"],
      ["vbscript:foo", "当前站点"],
      ["file:///tmp/x", "当前站点"],
      ["https://u:p@example.com", "当前站点"],
      ["   ", "当前站点"],
    ])("helperSetup formatHelperOriginLabel(%s) -> %s", (origin, expected) => {
      expect(formatHelperOriginLabel(origin)).toBe(expected);
    });

    it.each([
      ["A participant joined the room.", "有新成员加入了房间。可以发消息欢迎他。"],
      ["A participant left the room.", "有成员离开了房间。"],
      ["  Connection error  ", "连接出现异常，请稍后重试。"],
      ["prototype", "prototype"],
      ["isPrototypeOf", "isPrototypeOf"],
      ["propertyIsEnumerable", "propertyIsEnumerable"],
      ["toLocaleString", "toLocaleString"],
      ["普通消息", "普通消息"],
    ])("systemMessageText(%s) -> %s", (raw, expected) => {
      expect(localizeSystemMessageText(raw)).toBe(expected);
    });

    it.each([
      ["", false],
      ["   ", false],
      ["\n", false],
      ["a\u0000b", false],
      ["__proto__", false],
      ["constructor", false],
      ["valid-room-id", true],
      ["room_123:abc", true],
    ])("homeArchive withRoomDone respects isSafeEntityId(%j) -> %s", (roomId, added) => {
      const result = withRoomDone(new Set(), roomId, true);
      expect(result.has(roomId)).toBe(added);
    });

    it.each([
      [0, "0"],
      [1, "1"],
      [99, "99"],
      [100, "99+"],
      [NaN, "0"],
      [Infinity, "0"],
      [-Infinity, "0"],
      [-42, "0"],
    ])("homeWorkspace formatCompactCount(%j) -> %s", (val, expected) => {
      expect(formatCompactCount(val)).toBe(expected);
    });

    it.each([
      ["running", "running"],
      ["working", "running"],
      ["blocked_input", "waiting_approval"],
      ["stalled", "stalled"],
      ["needs_review", "completed"],
      ["idle", "idle"],
      ["__proto__", "idle"],
      ["toString", "idle"],
      ["hasOwnProperty", "idle"],
      ["unknown_phase", "idle"],
    ])("messageStreamPresence normalizePresencePhase(%s) -> %s", (raw, expected) => {
      expect(normalizePresencePhase(raw)).toBe(expected);
    });

    it.each([
      [0, 0],
      [-1, 0],
      [NaN, 0],
      [Infinity, 0],
      [-Infinity, 0],
      [390, 390],
      [1920.2, 1920],
      [50000, MAX_VIEWPORT_WIDTH_PX],
    ])("mobileDeckHeaderLayout sanitizeFiniteWidth(%j) -> %j", (raw, expected) => {
      expect(sanitizeFiniteWidth(raw)).toBe(expected);
    });

    it.each([
      ["/rooms/r1", "/rooms/r1"],
      ["/rooms/r1/", "/rooms/r1"],
      ["/rooms/r1?invite=tok-1", "/rooms/r1?invite=tok-1"],
      ["https://parlor.app/rooms/r1?invite=tok-2", "/rooms/r1?invite=tok-2"],
      ["//evil.com/rooms/r1", null],
      ["javascript:alert(1)", null],
      ["/rooms/..", null],
      ["/rooms/.", null],
      ["/settings", null],
      ["", null],
    ])("onboardingFlow normalizeInviteRoomPath(%s) -> %j", (raw, expected) => {
      expect(normalizeInviteRoomPath(raw)).toBe(expected);
    });

    it.each([
      [0, 10, "尚未选中事项"],
      [2, 10, "已选 2 / 10 项"],
      [15, 10, "已选 10 / 10 项"],
      [-5, 10, "尚未选中事项"],
      [NaN, 10, "尚未选中事项"],
      [5, NaN, "尚未选中事项"],
      [5, -3, "尚未选中事项"],
    ])("quickCommandConnect summarizePaletteSelection(%j, %j) -> %s", (sel, tot, expected) => {
      expect(summarizePaletteSelection(sel, tot)).toBe(expected);
    });

    it.each([
      [0, "周日"],
      [1, "周一"],
      [6, "周六"],
      [7, "周日"],
      [-1, "每周"],
      [8, "每周"],
      [NaN, "每周"],
      [1.5, "每周"],
    ])("roomCreationRoutines weekly weekday(%j) includes %s", (weekday, expected) => {
      expect(formatRoutineCadencePlain({ kind: "weekly", weekday, hour: 9 })).toContain(expected);
    });

    it.each([
      [NaN, 272],
      [Infinity, 272],
      [-Infinity, 272],
      [0, 184],
      [184, 184],
      [250, 250],
      [360, 360],
      [999, 360],
    ])("roomKeyboardAccessibility clampRailWidth(%j) -> %j", (raw, expected) => {
      expect(clampRailWidth(raw)).toBe(expected);
    });

    it.each([
      ["today", "今天"],
      ["yesterday", "昨天"],
      ["earlier", "更早"],
      ["undated", "时间未记录"],
      ["__proto__", "时间未记录"],
      ["constructor", "时间未记录"],
    ])("roomCreationRoutines activityBucketLabel(%s) -> %s", (bucket, expected) => {
      expect(activityBucketLabel(bucket as never)).toBe(expected);
    });

    it.each([
      ["blocked", 0],
      ["needs_review", 1],
      ["working", 2],
      ["paused", 3],
      ["idle", 4],
      ["__proto__", 4],
      ["constructor", 4],
      ["toString", 4],
    ])("workspaceOverlays fleetPriorityRank(%s) -> %j", (state, expected) => {
      expect(fleetPriorityRank(state as never)).toBe(expected);
    });

    it.each([
      ["room", "room"],
      ["assistants", "assistants"],
      ["search", "search"],
      ["__proto__", "room"],
      ["constructor", "room"],
      ["valueOf", "room"],
    ])("workspaceOverlays resolveEmptyStateCopy(%s).scene -> %s", (scene, expected) => {
      expect(resolveEmptyStateCopy(scene as never).scene).toBe(expected);
    });

    it.each([
      ["/", false, false, true, "slash"],
      ["@", false, false, true, "mention"],
      [".", true, false, true, "inspector"],
      ["/", false, true, true, null],
      ["/", true, false, true, null],
      ["/", false, false, false, null],
      ["constructor", false, false, true, null],
      ["toString", false, false, true, null],
    ])("roomShortcuts key=%s ctrl=%s overlay=%s compose=%s -> %j", (key, ctrlKey, overlayOpen, canCompose, expected) => {
      expect(
        roomShortcut(
          { key, altKey: false, ctrlKey, metaKey: false, shiftKey: false, isComposing: false, keyCode: 0, defaultPrevented: false, repeat: false },
          { editing: false, overlayOpen, canCompose },
        ),
      ).toBe(expected);
    });

    it.each([
      ["", "parlor-notification"],
      ["a b c", "a-b-c"],
      ["msg\r\n1", "msg-1"],
      ["\u202etag", "tag"],
    ])("sanitizeNotificationTag(%j) -> %s", (raw, expected) => {
      expect(sanitizeNotificationTag(raw)).toBe(expected);
    });

    it.each([
      [1_000, 500, true],
      [500, 500, false],
      [400, 500, false],
      [ROOM_QUIET_UNTIL_OPEN_SENTINEL, 1_900_000_000_000, true],
      [0, 500, false],
      [-500, 500, false],
      [NaN, 500, false],
      [Infinity, 500, false],
    ])("roomQuiet isRoomQuietActiveSafe(%j, %j) -> %s", (until, now, expected) => {
      expect(isRoomQuietActiveSafe(until, now)).toBe(expected);
    });
  });
});
