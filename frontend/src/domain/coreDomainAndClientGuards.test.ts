import { describe, expect, it, vi } from "vitest";
import {
  DANGEROUS_PROTOTYPE_KEYS,
  MAX_ACTION_CARD_INPUT_CHARS,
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
  isPlainRecord,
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
import { fetchHubActivity, mergeActivityFeeds, type LocalActivityResult } from "../lib/activityApi";
import { cloudAgentConnectCommand, findAgentPreset } from "../lib/agentPresets";
import * as apiBarrel from "../lib/api";
import { sanitizeScopes, updateRoomSettings } from "../lib/api/permissions";
import { fetchTasks } from "../lib/api/rooms";
import { buildRoutineDefinition, formatRoutineTime, routinesSettings } from "../lib/api/routines";
import { createRoomFromTemplate, fetchTemplates } from "../lib/api/templates";
import { buildConnectUrl, parseConnectCallback } from "../lib/connectClient";
import { parseDetectedAssistants } from "../lib/detectedAssistants";
import { clipActionDetail, extractAssistantActionCard } from "../lib/domain/actionCards";
import {
  approvalRoomOptions,
  approvalsClearStateCopy,
  dedupeApprovalGroups,
  normalizeApprovalRoomFilter,
} from "../lib/domain/approvalsInbox";
import { artifactSourceLabel, fileExtension } from "../lib/domain/artifacts";
import { assistantQuickCommandText, assistantQuickEntries } from "../lib/domain/assistantQuickStart";
import {
  formatWorkstreamRelativeTime,
  parseAssistantWorkstream,
  sortAssistantWorkstreams,
  workstreamOverviewText,
  type AssistantWorkstream,
} from "../lib/domain/assistantWorkstream";
import {
  buildAssistantOnboardingSteps,
  extractLatestOutcomeSummary,
  sanitizePlainSummary,
  summarizeAssistantHubCounts,
  type AssistantHubState,
} from "../lib/domain/assistantsHub";
import {
  buildCodeChangeTour,
  formatAttachmentBytes,
  summarizeCodePatch,
  type CodePatchFile,
} from "../lib/domain/attachmentReview";
import {
  parseAttentionSnoozeRecords,
  removeApprovalFromHomeSummary,
  restoreApprovalToHomeSummary,
  splitAttentionItems,
  type AttentionItemVm,
} from "../lib/domain/attentionQueue";
import { cloudInviteName, cloudInviteReducer, rememberCloudInviteName } from "../lib/domain/cloudInvite";
import { isDiffBlockContent, plainLanguageLabel, summarizeCodeBlock } from "../lib/domain/codeBlockSummary";
import {
  commandPaletteFooterModel,
  summarizeCommandPaletteBatches,
  undoableCommandPaletteBatchIds,
} from "../lib/domain/commandPaletteActions";
import {
  cleanRoomId,
  commandPaletteEmptyStateModel,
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
import {
  filterComposerCommandActions,
  parseComposerActionQuery,
  serializeComposerSubmission,
} from "../lib/domain/composerCommands";
import type { HomePendingRedemption, HomeSummaryResponse } from "../lib/api";

const PROTO_KEYS = ["__proto__", "constructor", "prototype"] as const;

describe("coreDomainAndClientGuards: prototype & object safety", () => {
  it.each(PROTO_KEYS)("flags %s as a dangerous prototype key", (key) => {
    expect(isDangerousPrototypeKey(key)).toBe(true);
    expect(DANGEROUS_PROTOTYPE_KEYS.has(key)).toBe(true);
  });

  it.each(["room", "room_id", "toString", "valueOf", "settings", "kind", ""])(
    "does not flag ordinary key %j as a prototype key",
    (key) => {
      expect(isDangerousPrototypeKey(key)).toBe(false);
    },
  );

  it("identifies plain records accurately", () => {
    expect(isPlainRecord({})).toBe(true);
    expect(isPlainRecord(Object.create(null))).toBe(true);
    expect(isPlainRecord([])).toBe(false);
    expect(isPlainRecord(null)).toBe(false);
    expect(isPlainRecord(undefined)).toBe(false);
    expect(isPlainRecord("text")).toBe(false);
    expect(isPlainRecord(42)).toBe(false);
    expect(isPlainRecord(new Date())).toBe(false);
    expect(isPlainRecord(new Map())).toBe(false);
    expect(isPlainRecord(new RegExp("a"))).toBe(false);
  });

  it("safeRecordLookup returns only own non-prototype entries", () => {
    const record: Record<string, string> = { ok: "yes", empty: "" };
    expect(safeRecordLookup(record, "ok")).toBe("yes");
    expect(safeRecordLookup(record, "empty")).toBe("");
    expect(safeRecordLookup(record, "missing")).toBeUndefined();
    expect(safeRecordLookup(record, "toString")).toBeUndefined();
    expect(safeRecordLookup(record, "hasOwnProperty")).toBeUndefined();
    expect(safeRecordLookup(record, "__proto__")).toBeUndefined();
    expect(safeRecordLookup(record, "constructor")).toBeUndefined();
    expect(safeRecordLookup(record, "prototype")).toBeUndefined();
    expect(safeRecordLookup(null, "ok")).toBeUndefined();
    expect(safeRecordLookup(undefined, "ok")).toBeUndefined();
  });

  it("stripPrototypeKeys removes own dangerous keys from JSON-parsed payloads", () => {
    const parsed = JSON.parse('{"__proto__":{"polluted":true},"constructor":"bad","prototype":"bad","safe":1}') as Record<string, unknown>;
    const clean = stripPrototypeKeys(parsed);
    expect(Object.keys(clean)).toEqual(["safe"]);
    expect(clean.safe).toBe(1);
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
  });

  it("stripPrototypeKeys handles null and undefined safely", () => {
    expect(stripPrototypeKeys(null)).toEqual({});
    expect(stripPrototypeKeys(undefined)).toEqual({});
  });

  it("pruneDangerousPrototypeKeysInPlace deletes own dangerous keys only", () => {
    const obj = JSON.parse('{"__proto__":{"x":1},"constructor":"evil","prototype":"evil","routines":[]}') as Record<string, unknown>;
    pruneDangerousPrototypeKeysInPlace(obj);
    expect(Object.prototype.hasOwnProperty.call(obj, "__proto__")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(obj, "constructor")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(obj, "prototype")).toBe(false);
    expect(obj.routines).toEqual([]);
  });

  it.each([
    '{"__proto__":{"a":1}}',
    '{"nested":{"constructor":{"prototype":{"a":1}}}}',
    '[{"ok":1},{"prototype":{}}]',
    '{"deep":{"list":[1,{"__proto__":{}}]}}',
  ])("containsDangerousPrototypeKeyDeep detects %s", (raw) => {
    expect(containsDangerousPrototypeKeyDeep(JSON.parse(raw))).toBe(true);
  });

  it("containsDangerousPrototypeKeyDeep accepts clean nested structures and respects maxDepth", () => {
    expect(containsDangerousPrototypeKeyDeep({ a: [1, { b: "ok", c: null }], d: true })).toBe(false);
    expect(containsDangerousPrototypeKeyDeep(null)).toBe(false);
    expect(containsDangerousPrototypeKeyDeep("constructor")).toBe(false);
    const deep = { a: { b: { c: JSON.parse('{"__proto__":{}}') } } };
    expect(containsDangerousPrototypeKeyDeep(deep, 1)).toBe(false);
    expect(containsDangerousPrototypeKeyDeep(deep, 5)).toBe(true);
  });
});

describe("coreDomainAndClientGuards: text normalization & capping", () => {
  it.each([
    ["abc\u0000def", "abcdef"],
    ["hi\u0007\u001f!", "hi!"],
    ["a\u007f\u009fb", "ab"],
    ["zero\u200b\u200c\u200dwidth", "zerowidth"],
    ["bidi\u202e\u202a\u2066\u2069ok", "bidiok"],
    ["\ufeffleading", "leading"],
    ["normal 中文 123", "normal 中文 123"],
  ])("stripControlAndZeroWidthChars cleans %j", (input, expected) => {
    expect(stripControlAndZeroWidthChars(input)).toBe(expected);
  });

  it("capInputLength respects Unicode code points without splitting surrogate pairs", () => {
    expect(capInputLength("😀😁😂🤣", 2)).toBe("😀😁");
    expect(capInputLength("你好世界", 3)).toBe("你好世");
    expect(capInputLength("abc", 10)).toBe("abc");
    expect(capInputLength("abc", 0)).toBe("");
    expect(capInputLength("abc", -5)).toBe("");
    expect(capInputLength("abc", Number.NaN)).toBe("");
  });

  it("sanitizeSingleLineText collapses whitespace and strips invisible chars", () => {
    expect(sanitizeSingleLineText("  hello\t\r\nworld\u200b\u202e!  ")).toBe("hello world!");
    expect(sanitizeSingleLineText("  a  b  c  ", 3)).toBe("a b");
    expect(sanitizeSingleLineText("\u0000\u200b\n\t")).toBe("");
  });

  it("safeStringField trims, strips invisibles, and rejects non-strings or blanks", () => {
    expect(safeStringField("  小林\u200b ")).toBe("小林");
    expect(safeStringField("  \u0000\u202e  ")).toBeNull();
    expect(safeStringField("")).toBeNull();
    expect(safeStringField(123)).toBeNull();
    expect(safeStringField(null)).toBeNull();
    expect(safeStringField("abcdef", 4)).toBe("abcd");
  });

  it("normalizeBoundedQuery normalizes NFKC, removes whitespace/invisibles, and caps length", () => {
    expect(normalizeBoundedQuery(" ＡＢＣ \u200b Ｄｅｆ ")).toBe("abcdef");
    expect(normalizeBoundedQuery("a".repeat(1000)).length).toBe(MAX_PALETTE_QUERY_CHARS);
    expect(normalizeBoundedQuery("x".repeat(50), 10).length).toBe(10);
    expect(normalizeBoundedQuery("")).toBe("");
  });

  it("normalizeTokenKey turns aliases into bounded kebab-case tokens", () => {
    expect(normalizeTokenKey("  Claude_Code.\u200bCLI  ")).toBe("claude-code-cli");
    expect(normalizeTokenKey("Open   Code")).toBe("open-code");
    expect(normalizeTokenKey("a".repeat(300), 16).length).toBe(16);
  });
});

describe("coreDomainAndClientGuards: URL & path safety", () => {
  it.each([
    "https://example.com",
    "https://hub.example.com/rooms/r1?invite=abc",
    "http://127.0.0.1:8000/api/v1",
  ])("isSafeAbsoluteHttpUrl accepts %s", (url) => {
    expect(isSafeAbsoluteHttpUrl(url)).toBe(true);
  });

  it.each([
    "",
    "   ",
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    "ja\tva\nscript:alert(1)",
    "java\u200bscript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "blob:https://example.com/uuid",
    "https://example.com/\u0000evil",
    "https://example.com/\u202eevil",
    "/relative/path",
    "//evil.example/path",
    "not-a-url",
  ])("isSafeAbsoluteHttpUrl rejects %j", (url) => {
    expect(isSafeAbsoluteHttpUrl(url)).toBe(false);
  });

  it("isSafeAbsoluteHttpUrl does not alternate results across repeated calls", () => {
    expect(isSafeAbsoluteHttpUrl("https://a.example/\u0000x")).toBe(false);
    expect(isSafeAbsoluteHttpUrl("https://a.example/\u0000x")).toBe(false);
    expect(isSafeAbsoluteHttpUrl("https://a.example/ok")).toBe(true);
    expect(isSafeAbsoluteHttpUrl("https://a.example/ok")).toBe(true);
  });

  it.each([
    "/rooms/room-1",
    "/rooms/r1?panel=members&focus=approval",
    "#section-1",
    "https://example.com/cb",
    "http://localhost:5173/cb",
  ])("isSafeNavigationUrl accepts %s", (url) => {
    expect(isSafeNavigationUrl(url)).toBe(true);
  });

  it.each([
    "",
    "//evil.example/x",
    "/\\evil.example/x",
    "javascript:alert(1)",
    "  DATA:text/html,hi",
    "vbscript:run",
    "ja\r\nvascript:alert(1)",
    "ftp://example.com/file",
    "/ok\u0000bad",
    "relative-no-slash",
  ])("isSafeNavigationUrl rejects %j", (url) => {
    expect(isSafeNavigationUrl(url)).toBe(false);
  });

  it.each(["room-1", "abc_123", "房间-1"])("isSafePathSegment accepts %s", (segment) => {
    expect(isSafePathSegment(segment)).toBe(true);
  });

  it.each(["", "  ", ".", "..", "a/b", "a\\b", "a\u0000b", "a\u200bb"])(
    "isSafePathSegment rejects %j",
    (segment) => {
      expect(isSafePathSegment(segment)).toBe(false);
    },
  );

  it("encodeSafePathSegment encodes special characters and rejects empty or traversal", () => {
    expect(encodeSafePathSegment("room-1")).toBe("room-1");
    expect(encodeSafePathSegment("a/b?c#d")).toBe("a%2Fb%3Fc%23d");
    expect(encodeSafePathSegment("  r1\u200b ")).toBe("r1");
    expect(() => encodeSafePathSegment("")).toThrow();
    expect(() => encodeSafePathSegment("   ")).toThrow();
    expect(() => encodeSafePathSegment(".")).toThrow();
    expect(() => encodeSafePathSegment("..")).toThrow();
    expect(() => encodeSafePathSegment("\u0000\u200b")).toThrow();
  });
});

describe("coreDomainAndClientGuards: numbers, timestamps, sorting, dedupe", () => {
  it("clampSafeInt clamps finite numbers and uses fallback on non-finite values", () => {
    expect(clampSafeInt(5, 0, 10, 3)).toBe(5);
    expect(clampSafeInt(-2, 0, 10, 3)).toBe(0);
    expect(clampSafeInt(99, 0, 10, 3)).toBe(10);
    expect(clampSafeInt(4.6, 0, 10, 3)).toBe(5);
    expect(clampSafeInt(Number.NaN, 0, 10, 3)).toBe(3);
    expect(clampSafeInt(Infinity, 0, 10, 3)).toBe(3);
    expect(clampSafeInt(-Infinity, 0, 10, 3)).toBe(3);
    expect(clampSafeInt(5, 10, 0, 7)).toBe(5);
    expect(clampSafeInt(Number.NaN, 2, 8, 99)).toBe(8);
  });

  it("clampNonNegativeInt handles NaN, Infinity, negatives, floats, and max ceilings", () => {
    expect(clampNonNegativeInt(-10)).toBe(0);
    expect(clampNonNegativeInt(Number.NaN)).toBe(0);
    expect(clampNonNegativeInt(Infinity)).toBe(0);
    expect(clampNonNegativeInt(-Infinity)).toBe(0);
    expect(clampNonNegativeInt(12.9)).toBe(12);
    expect(clampNonNegativeInt(999, 50)).toBe(50);
    expect(clampNonNegativeInt(10, Number.NaN)).toBe(10);
  });

  it("normalizeSafeTimestampMs parses valid ISO and rejects junk", () => {
    expect(normalizeSafeTimestampMs("2026-12-21T00:00:00Z")).toBe(Date.parse("2026-12-21T00:00:00Z"));
    expect(normalizeSafeTimestampMs("  2026-12-21T00:00:00Z\u200b ")).toBe(Date.parse("2026-12-21T00:00:00Z"));
    expect(normalizeSafeTimestampMs("not-a-date")).toBeNull();
    expect(normalizeSafeTimestampMs("")).toBeNull();
    expect(normalizeSafeTimestampMs(null)).toBeNull();
    expect(normalizeSafeTimestampMs(undefined)).toBeNull();
  });

  it("compareTextStable is antisymmetric and breaks locale ties consistently", () => {
    expect(compareTextStable("a", "b", "en")).toBeLessThan(0);
    expect(compareTextStable("b", "a", "en")).toBeGreaterThan(0);
    expect(compareTextStable("a", "a", "en")).toBe(0);
    expect(compareTextStable("alpha", "Alpha", "en")).not.toBe(0);
  });

  it("dedupeByKey keeps first-seen order and skips empty or null keys", () => {
    const items = [
      { k: "a", v: 1 },
      { k: "", v: 2 },
      { k: "b", v: 3 },
      { k: "a", v: 4 },
      { k: null, v: 5 },
    ];
    expect(dedupeByKey(items, (i) => i.k)).toEqual([
      { k: "a", v: 1 },
      { k: "b", v: 3 },
    ]);
  });
});

describe("API client module hardening", () => {
  it("api barrel re-exports shared guard functions", () => {
    expect(apiBarrel.isDangerousPrototypeKey).toBe(isDangerousPrototypeKey);
    expect(apiBarrel.safeRecordLookup).toBe(safeRecordLookup);
    expect(apiBarrel.isSafeNavigationUrl).toBe(isSafeNavigationUrl);
    expect(apiBarrel.encodeSafePathSegment).toBe(encodeSafePathSegment);
  });

  it("activityApi strips control chars from query, ignores prototype kind, clamps counts, and sorts stably", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ room_id: "r1", items: [], checkpoints: [], count: 0 })));
    await fetchHubActivity("r/1", { actor: "  u1\u200b\u0000 ", kind: "ok" }, fetchMock);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/rooms/r%2F1/activity?actor=u1&kind=ok");

    const local: LocalActivityResult = {
      available: true,
      port: 7777,
      data: {
        ok: true,
        total: 2,
        entries: [
          { at: "2026-12-21T01:00:00Z", kind: "constructor", request_id: null, peer: "p1", scope: null, reason: null, payload_hash: null, seq: 1 },
          { at: "2026-12-21T01:00:00Z", kind: "request_sent", request_id: null, peer: "p2", scope: null, reason: null, payload_hash: null, seq: 2 },
        ],
        integrity: {
          ok: true,
          total_lines: 2,
          chained_entries: -5,
          legacy_unverified_entries: Number.NaN,
          malformed_lines: 0,
          head: null,
          issues: [],
        },
      },
    };
    const merged = mergeActivityFeeds(null, [local]);
    expect(merged.integrity.chainedCount).toBe(0);
    expect(merged.integrity.legacyUnverifiedCount).toBe(0);
    expect(merged.items[0].stream_seq).toBe(1);
    expect(merged.items[0].status).toBeNull();
    expect(merged.items[1].status).toBe("ok");
  });

  it("agentPresets rejects prototype preset ids and dangerous command URLs", () => {
    expect(findAgentPreset("__proto__")).toBeUndefined();
    expect(findAgentPreset("constructor")).toBeUndefined();
    expect(findAgentPreset("  grok\u200b ")?.id).toBe("grok");
    expect(() => cloudAgentConnectCommand({
      hubOrigin: "javascript:alert(1)",
      inviteUrl: "https://hub.example/i",
      title: "Muse",
      env: "local",
    })).toThrow();
    expect(() => cloudAgentConnectCommand({
      hubOrigin: "https://hub.example",
      inviteUrl: "data:text/html,hi",
      title: "Muse",
      env: "local",
    })).toThrow();
    const cmd = cloudAgentConnectCommand({
      hubOrigin: "https://hub.example",
      inviteUrl: "https://hub.example/i?t=1",
      title: "Muse",
      env: "local",
    });
    expect(cmd).toContain("https://hub.example/downloads/xmtp-member-latest.tar.gz");
  });

  it("api/permissions drops prototype keys in sanitizeScopes and updateRoomSettings", async () => {
    expect(sanitizeScopes(["constructor", "prototype", "__proto__", "data.export_all", "payment.send", "docs.read", "DOCS.READ"]))
      .toEqual({
        kept: ["docs.read"],
        dropped: ["constructor", "prototype", "__proto__", "data.export_all", "payment.send"],
      });

    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ room_id: "r1", settings_version: 2, settings_json: {} }), { status: 200 }),
    );
    const settings = JSON.parse('{"__proto__":{"evil":1},"constructor":"x","default_max_rounds":3}') as Record<string, unknown>;
    await expect(updateRoomSettings("r1", settings)).rejects.toThrow("房间设置包含不安全的字段");
    expect(spy).not.toHaveBeenCalled();
    await updateRoomSettings("r1", { default_max_rounds: 3 });
    const body = String(spy.mock.calls[0]?.[1]?.body ?? "");
    expect(body).toContain("default_max_rounds");
    spy.mockRestore();
  });

  it("api/rooms encodes roomId and degrades malformed task payloads", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ tasks: "oops" }), { status: 200 }),
    );
    const tasks = await fetchTasks("room/1?x=2");
    expect(String(spy.mock.calls[0]?.[0])).toContain("/api/v1/rooms/room%2F1%3Fx%3D2/tasks");
    expect(tasks).toEqual([]);
    await expect(fetchTasks("..")).rejects.toThrow();
    spy.mockRestore();
  });

  it("api/routines clamps NaN overrides, strips prototype keys from settings, and handles NaN now", () => {
    const def = buildRoutineDefinition({
      uiPresetId: "morning-brief",
      seatRef: "seat-1",
      hourOverride: Number.NaN,
      maxRunsPerDay: Infinity,
    });
    expect(def.cadence).toEqual({ kind: "daily", hour: 9 });
    expect(def.max_runs_per_day).toBe(1);

    const base = JSON.parse('{"__proto__":{"bad":1},"constructor":"bad","keep":true}') as Record<string, unknown>;
    const merged = routinesSettings(base, [def]);
    expect(Object.prototype.hasOwnProperty.call(merged, "__proto__")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(merged, "constructor")).toBe(false);
    expect(merged.keep).toBe(true);
    expect(formatRoutineTime("2026-12-21T00:00:00Z", Number.NaN)).toBe("还没有");
  });

  it("api/templates handles malformed list, strips controls/prototype keys, and validates room shape", async () => {
    const spy = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ templates: null }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ room: "not-an-object" }), { status: 200 }));
    expect(await fetchTemplates()).toEqual([]);
    await expect(createRoomFromTemplate("tpl\u200b", "我的房间\u0000", JSON.parse('{"__proto__":{"p":1},"default_max_rounds":2}'))).rejects.toThrow();
    const sent = String(spy.mock.calls[1]?.[1]?.body ?? "");
    expect(sent).not.toContain("__proto__");
    expect(sent).toContain('"template_key":"tpl"');
    expect(sent).toContain('"name":"我的房间"');
    spy.mockRestore();
  });

  it("connectClient blocks unsafe URLs and deep prototype payloads", () => {
    expect(() => buildConnectUrl("javascript:alert(1)", { appId: "a", scope: "s", purpose: "p" })).toThrow();
    expect(() => buildConnectUrl("https://hub.example", { appId: "a", scope: "s", purpose: "p", redirectUri: "javascript:alert(1)" })).toThrow();
    expect(() => buildConnectUrl("https://hub.example", { appId: "a", scope: "s", purpose: "p", redirectUri: "//evil.example" })).toThrow();

    const url = buildConnectUrl("https://hub.example/", {
      appId: " app\u200b ",
      scope: "read\u0000",
      purpose: "demo",
      redirectUri: "/callback",
      constraints: JSON.parse('{"__proto__":{"x":1},"max":5}') as Record<string, unknown>,
    });
    expect(url).toContain("app_id=app");
    expect(url).toContain("scope=read");
    expect(url).not.toContain("__proto__");

    expect(parseConnectCallback("#grant=%7B%22__proto__%22%3A%7B%7D%7D&data=%7B%7D&signature=sig")).toEqual({
      ok: false,
      error: "invalid_json_payload",
    });
    expect(parseConnectCallback("#grant=%7B%7D&data=%7B%22nested%22%3A%7B%22constructor%22%3A1%7D%7D&signature=sig")).toEqual({
      ok: false,
      error: "invalid_json_payload",
    });
    expect(parseConnectCallback("#error=denied\u200b\u0000")).toEqual({ ok: false, error: "denied" });
  });

  it("detectedAssistants ignores prototype keys and deduplicates alias variations", () => {
    const payload = JSON.parse('{"assistants":{"__proto__":{"key":"claude"},"constructor":{"key":"codex"},"claude_code":true,"CLAUDE CODE":true,"devin\u200b":true}}') as unknown;
    expect(parseDetectedAssistants(payload).map((a) => a.key)).toEqual(["claude-code", "devin"]);
  });
});

describe("pure domain module hardening", () => {
  it("actionCards handles oversized inputs and non-finite clip limits", () => {
    const huge = `${"a".repeat(MAX_ACTION_CARD_INPUT_CHARS + 500)}\n\`\`\`steps\n- [x] one\n- [ ] two\n\`\`\``;
    expect(extractAssistantActionCard(huge)).toBeNull();
    expect(extractAssistantActionCard("执行步骤\u200b\n- [x] 第一步\u202e\n- [ ] 第二步")?.card.title).toBe("执行步骤");
    expect(clipActionDetail("l1\nl2\nl3\nl4\nl5\nl6\nl7\nl8\nl9", Number.NaN)).toMatchObject({
      hiddenLineCount: 1,
      clipped: true,
    });
    expect(clipActionDetail("a\nb", -3)).toMatchObject({ hiddenLineCount: 1, clipped: true });
  });

  it("approvalsInbox dedupes cleanly, breaks ties by roomId, and guards non-finite totals", () => {
    const deduped = dedupeApprovalGroups([
      { room: { id: "", name: "空" }, items: [{ id: "1", roomId: "", kind: "human" }] },
      { room: { id: "r2", name: "同名" }, items: [{ id: "a", roomId: "r2", kind: "human" }, { id: " ", roomId: "r2", kind: "human" }] },
      { room: { id: "r1", name: "同名" }, items: [{ id: "a", roomId: "r1", kind: "agent" }] },
    ]);
    expect(deduped.map((g) => g.room.id)).toEqual(["r2", "r1"]);
    expect(approvalRoomOptions(deduped).map((o) => o.roomId)).toEqual(["r1", "r2"]);
    expect(normalizeApprovalRoomFilter("  r1\u200b ", deduped)).toBe("r1");
    expect(normalizeApprovalRoomFilter("\u0000", deduped)).toBe("all");
    expect(approvalsClearStateCopy({ totalVisible: Number.NaN, actorFilter: "human", roomFilter: "all" }).kind).toBe("zero-inbox");
  });

  it("artifacts ignores directory dots and sanitizes source names", () => {
    expect(fileExtension("folder.v1/readme")).toBe("");
    expect(fileExtension("folder.v1/notes.MD\u200b")).toBe("md");
    expect(artifactSourceLabel({ actorName: " \u200b\u0000 ", uploadedAt: "invalid" })).toBe("一位成员 · 放入本房");
    expect(artifactSourceLabel({ actorName: "小林\u202e", fromTask: true })).toBe("小林 · 这次任务的产出");
  });

  it("assistantQuickStart dedupes seats and strips control chars from mentions", () => {
    const entries = assistantQuickEntries([
      { seat_id: "s1", agent_display_name: "Codex\u200b", kind: "codex", group_status: "added" },
      { seat_id: "s1", agent_display_name: "Codex dup", kind: "codex", group_status: "added" },
      { seat_id: "  ", agent_display_name: "Devin", kind: "cli-agent", group_status: "added" },
    ]);
    expect(entries).toHaveLength(1);
    expect(entries[0].displayName).toBe("Codex");
    expect(assistantQuickCommandText({ displayName: "小助手\u202e\u0000" }, entries[0].role.commands[0])).toMatch(/^@小助手 /u);
  });

  it("assistantWorkstream rejects prototype keys, sorts stably, and guards rogue states", () => {
    const rogue = JSON.parse('{"__proto__":{"p":1},"seat_id":"s1","seat_name":"A","work_state":"idle","phase_code":null,"current_action":null,"next_step":null,"blocker_hint":null,"artifact_ref":null,"active_task":null,"updated_at":null,"collapsed_heartbeats":0}') as unknown;
    expect(() => parseAssistantWorkstream(rogue)).toThrow();

    const row = (id: string, workState: AssistantWorkstream["workState"]): AssistantWorkstream => ({
      seatId: id,
      seatName: "同名",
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
    expect(sortAssistantWorkstreams([row("b", "idle"), row("a", "idle")]).map((r) => r.seatId)).toEqual(["a", "b"]);
    expect(workstreamOverviewText([row("x", "constructor" as AssistantWorkstream["workState"])])).toBe("还没有助手工作");
    expect(formatWorkstreamRelativeTime("2026-12-21T00:00:00Z", Number.NaN)).toBe("时间待同步");
  });

  it("assistantsHub prevents prototype lookup leaks and rogue hub counts", () => {
    expect(extractLatestOutcomeSummary(
      { seat_id: "s1" },
      [{ id: "e1", source: "activity", actor_kind: "agent", actor_id: "s1", kind: "constructor", status: "toString", title: null, app: null, subject_id: null, stream_seq: 1, created_at: "2026-12-21T00:00:00Z" }],
    )).toBeNull();
    expect(sanitizePlainSummary("完成\u200b了任务", Number.NaN)).toBe("完成了任务");
    const counts = summarizeAssistantHubCounts([
      { state: "working", roomId: "r1" },
      { state: "__proto__" as AssistantHubState, roomId: "r2" },
      { state: "idle", roomId: "  \u200b " },
    ]);
    expect(counts.total).toBe(2);
    expect(counts.uniqueRoomCount).toBe(1);
    const steps = buildAssistantOnboardingSteps({ hasHelper: true, hasPaired: true, hasRoom: true, roomName: " \u200b ", isMobile: false });
    expect(steps[2].description).toContain("回到房间里");
  });

  it("attachmentReview clamps negative/NaN counts and guards tour kind label lookup", () => {
    const file: CodePatchFile = {
      kind: "constructor" as CodePatchFile["kind"],
      oldPath: "a.ts",
      newPath: "b.ts",
      displayPath: "b.ts",
      addedCount: -3,
      deletedCount: Number.NaN,
      hunks: [],
      isBinary: false,
      truncated: false,
      omittedLineCount: 0,
    };
    expect(summarizeCodePatch([file])).toMatchObject({ addedCount: 0, deletedCount: 0 });
    expect(buildCodeChangeTour([file])[0].kindLabel).toBe("有修改");
    expect(formatAttachmentBytes(Number.NaN)).toBe("0 字节");
    expect(formatAttachmentBytes(-100)).toBe("0 字节");
    expect(formatAttachmentBytes(Infinity)).toBe("0 字节");
  });

  it("attentionQueue blocks prototype keys in snoozes and room summaries", () => {
    const parsed = parseAttentionSnoozeRecords({
      v: 1,
      items: [
        { itemId: "__proto__", roomId: "r1", snoozedAtMs: 1, restoreAtMs: 99999 },
        { itemId: "constructor", roomId: "r1", snoozedAtMs: 1, restoreAtMs: 99999 },
        { itemId: "blocked:s1", roomId: "r1", snoozedAtMs: 1, restoreAtMs: 99999 },
      ],
    }, 10);
    expect(Object.keys(parsed)).toEqual(["blocked:s1"]);

    const item: AttentionItemVm = {
      id: "toString",
      kind: "blocked",
      roomId: "r1",
      roomName: "房间",
      title: "卡住了",
      priority: 1,
      href: "/rooms/r1",
      primaryLabel: "看看",
    };
    expect(splitAttentionItems([item], {}, 10).activeItems).toEqual([item]);

    const summary: HomeSummaryResponse = {
      rooms: [],
      room_summaries: {},
      work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
    };
    const redemption: HomePendingRedemption = {
      id: "red-1",
      kind: "human",
      status: "pending",
      redeemer_user_id: "u1",
      redeemer_address: null,
      agent_user_id: null,
      seat_id: null,
      approved_scopes: null,
      decided_by: null,
      decided_at: null,
      deny_reason: null,
      expires_at: null,
      created_at: "2026-12-21T00:00:00Z",
      redeemer_display_name: "A",
      redeemer_username: "a",
    };
    expect(removeApprovalFromHomeSummary(summary, "constructor", "red-1")).toBe(summary);
    expect(restoreApprovalToHomeSummary(summary, "__proto__", redemption)).toBe(summary);
  });

  it("cloudInvite rejects invalid/prototype tokens and sanitizes stored titles", () => {
    const cmd = { hubOrigin: "https://hub.example", inviteUrl: "https://hub.example/i", title: "Muse" as const, env: "local" as const };
    const gen = { kind: "generating" as const };
    expect(cloudInviteReducer(gen, { type: "generated", token: "  \u200b ", command: cmd })).toBe(gen);
    expect(cloudInviteReducer(gen, { type: "generated", token: "__proto__", command: cmd })).toBe(gen);

    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); } };
    rememberCloudInviteName("constructor", "Muse", storage);
    expect(store.size).toBe(0);
    rememberCloudInviteName("tok-1", "Muse\u200b\u0000", storage);
    expect(cloudInviteName("tok-1", storage)).toBe("Muse");
  });

  it("codeBlockSummary blocks prototype languages and clamps huge/NaN line counts", () => {
    expect(plainLanguageLabel("constructor")).toBe("constructor");
    expect(plainLanguageLabel("__proto__")).toBe("__proto__");
    expect(plainLanguageLabel("toString")).toBe("toString");
    expect(isDiffBlockContent("diff\u200b", ["+a"])).toBe(true);
    expect(summarizeCodeBlock("ts", "", Number.NaN).lineCountLabel).toBe("0 行");
    expect(summarizeCodeBlock("ts", "", -99).lineCountLabel).toBe("0 行");
    expect(summarizeCodeBlock("ts", "", 999_999_999).lineCountLabel).toBe(`${MAX_CODE_BLOCK_SUMMARY_LINES} 行`);
  });

  it("commandPaletteActions blocks prototype lookups and clamps negative counts", () => {
    const counts = summarizeCommandPaletteBatches(
      [{ id: "b1", action: "approve", itemIds: ["toString", "constructor"], undoableUntilMs: 100 }],
      {},
      {},
      Number.NaN,
    );
    expect(counts).toEqual({ processed: 0, failed: 0, undoable: 2, inProgress: 0 });
    expect(undoableCommandPaletteBatchIds(
      [{ id: "b1", action: "approve", itemIds: ["constructor"], undoableUntilMs: 100 }],
      {},
      Number.NaN,
    )).toEqual(["b1"]);
    const footer = commandPaletteFooterModel({
      subject: { kind: "approval" },
      selectedCount: -3,
      selectedApprovalCount: Number.NaN,
      selectedLaterCount: -1,
      quickKeysAvailable: true,
    });
    expect(footer.hints).toContainEqual({ key: "A", label: "同意" });
  });

  it("commandPaletteSearch caps queries, blocks prototype roomIds, and guards NaN indices", () => {
    expect(normalizePaletteQuery("A".repeat(1000)).length).toBe(MAX_PALETTE_QUERY_CHARS);
    expect(cleanRoomId("__proto__")).toBeNull();
    expect(cleanRoomId("  \u200b\u0000 ")).toBeNull();
    expect(parsePaletteRecentRoomIds(["r1", "constructor", "r2"], -5)).toEqual([]);
    expect(parsePaletteRecentRoomIds(["r1", "r2", "r3"], Number.NaN)).toEqual(["r1", "r2", "r3"]);
    expect(movePaletteActiveIndex(Number.NaN, 1, 3)).toBe(0);
    expect(movePaletteActiveIndex(1, Number.NaN, 3)).toBe(1);
    expect(movePaletteActiveIndex(0, 1, Number.NaN)).toBe(-1);
    expect(resolvePaletteActiveIndex(Number.NaN, 4)).toBe(0);
    expect(resolvePaletteActiveIndex(1, Number.NaN)).toBe(-1);
    expect(commandPaletteEmptyStateModel("test\u200b\u202e\u0000").queryLabel).toBe("test");
  });

  it("composerCapsules strips invisibles, clamps bytes/thresholds/cursors, and dedupes", () => {
    expect(sanitizeComposerDisplayName("file\u200b\u202e.txt")).toBe("file.txt");
    expect(safeAttachmentByteSize(Number.NaN)).toBe(0);
    expect(safeAttachmentByteSize(-10)).toBe(0);
    expect(dedupeRecipients([
      { key: "k1", label: "小\u200b林", kind: "assistant" },
      { key: "k1", label: "重复", kind: "assistant" },
      { key: "", label: "空键", kind: "human" },
    ])).toEqual([{ key: "k1", label: "小林", kind: "assistant" }]);
    expect(describeComposerDraft({ text: "hello", hasAttachment: false, longThreshold: Number.NaN }).isLong).toBe(false);
    expect(planSlashQuickTrigger("abc", Number.NaN)).toMatchObject({ kind: "open", nextText: "abc\n/" });
    expect(planSlashQuickTrigger("/x", 999)).toMatchObject({ kind: "focus-existing", nextCursor: 2 });
  });

  it("composerCommands bounds cursors/queries and strips invisibles from mentions", () => {
    expect(parseComposerActionQuery("/待办", -10)).toBeNull();
    expect(parseComposerActionQuery("/待", Number.NaN)?.query).toBe("待");
    expect(filterComposerCommandActions("  待\u200b办 ").map((a) => a.id)).toEqual(["checklist"]);
    expect(filterComposerCommandActions("x".repeat(600))).toEqual([]);
    expect(serializeComposerSubmission({
      text: "你好",
      intent: "chat",
      recipients: [
        { key: "s1", label: "小明\u200b", kind: "assistant" },
        { key: "s1", label: "小明dup", kind: "assistant" },
      ],
    })).toBe("@小明 你好");
  });
});

describe("batch boundary coverage matrix", () => {
  it.each([
    ["http://localhost:3000", true],
    ["https://a.b.c/d?e=f#g", true],
    ["javascript:void(0)", false],
    ["JAVASCRIPT:alert(1)", false],
    ["data:image/svg+xml,<svg/>", false],
    ["vbscript:msgbox", false],
    ["file:///tmp/x", false],
    ["blob:null/1", false],
    ["\u0001https://a.com", false],
    ["https://a.com\u007f", false],
    ["https://a.com\u200b", false],
    ["https://a.com\u202e", false],
  ])("isSafeAbsoluteHttpUrl matrix %j -> %s", (url, expected) => {
    expect(isSafeAbsoluteHttpUrl(url)).toBe(expected);
  });

  it.each([
    ["/", true],
    ["/home?tab=1", true],
    ["/rooms/r1#top", true],
    ["#anchor", true],
    ["https://ok.example/path", true],
    ["//evil.example", false],
    ["///evil.example", false],
    ["/\\evil.example", false],
    ["javascript://%0aalert(1)", false],
    ["java\tscript:alert(1)", false],
    ["data:text/plain,x", false],
    ["mailto:a@b.com", false],
    ["/bad\u0000path", false],
    ["/bad\u2066path", false],
  ])("isSafeNavigationUrl matrix %j -> %s", (url, expected) => {
    expect(isSafeNavigationUrl(url)).toBe(expected);
  });

  it.each([
    ["bash", "终端命令"],
    ["sh", "终端命令"],
    ["shell", "终端命令"],
    ["ts", "TypeScript"],
    ["tsx", "React TSX"],
    ["js", "JavaScript"],
    ["py", "Python"],
    ["go", "Go"],
    ["rs", "Rust"],
    ["json", "JSON 数据"],
    ["yaml", "YAML 配置"],
    ["yml", "YAML 配置"],
    ["md", "Markdown 文本"],
    ["diff", "改动摘要"],
    ["patch", "改动摘要"],
    ["sql", "SQL 查询"],
    ["__proto__", "__proto__"],
    ["constructor", "constructor"],
    ["prototype", "prototype"],
    ["toString", "toString"],
    ["valueOf", "valueOf"],
    ["hasOwnProperty", "hasOwnProperty"],
    ["  \u200b  ", "代码"],
  ])("plainLanguageLabel matrix %j -> %s", (lang, expected) => {
    expect(plainLanguageLabel(lang)).toBe(expected);
  });

  it.each([
    ["room-1", true],
    ["abc_def-99", true],
    ["room.1", true],
    ["", false],
    ["   ", false],
    [".", false],
    ["..", false],
    ["a/b", false],
    ["a\\b", false],
    ["a\nb", false],
    ["a\rb", false],
    ["a\tb", false],
    ["a\u0000b", false],
    ["a\u200bb", false],
    ["a\u202eb", false],
  ])("isSafePathSegment matrix %j -> %s", (seg, expected) => {
    expect(isSafePathSegment(seg)).toBe(expected);
  });

  it.each([
    ["a.md", "md"],
    ["a/b.ts", "ts"],
    ["a.dir/file", ""],
    ["a\\b.dir\\file", ""],
    ["a\\b.json", "json"],
    [".hidden", ""],
    ["trailing.", ""],
    ["plain", ""],
    ["file.PY\u200b\u0000", "py"],
    ["a.b.c.csv", "csv"],
  ])("fileExtension matrix %j -> %s", (name, expected) => {
    expect(fileExtension(name)).toBe(expected);
  });

  it.each([
    ["__proto__"],
    ["constructor"],
    ["prototype"],
    ["payment.charge"],
    ["banking.transfer"],
    ["credentials.read"],
    ["password.reset"],
    ["card.token"],
    ["wallet.sign"],
    ["data.export_all"],
    ["123bad"],
    ["has space"],
    ["bad-dash"],
    ["Upper!Bang"],
    ["a".repeat(65)],
  ])("sanitizeScopes drops %s", (scope) => {
    expect(sanitizeScopes([scope]).kept).toEqual([]);
    expect(sanitizeScopes([scope]).dropped).toHaveLength(1);
  });

  it.each([
    ["a"],
    ["docs.read"],
    ["calendar.list_events"],
    ["a1_b2.c3"],
    ["a".repeat(64)],
  ])("sanitizeScopes keeps valid scope %s", (scope) => {
    expect(sanitizeScopes([scope]).kept).toEqual([scope]);
    expect(sanitizeScopes([scope]).dropped).toEqual([]);
  });

  it.each([
    [0, "0 字节"],
    [512, "512 字节"],
    [1024, "1 KB"],
    [1024 * 1024, "1 MB"],
    [1024 * 1024 * 1024, "1 GB"],
    [-1, "0 字节"],
    [-99999, "0 字节"],
    [Number.NaN, "0 字节"],
    [Infinity, "0 字节"],
    [-Infinity, "0 字节"],
  ])("formatAttachmentBytes matrix %s -> %s", (bytes, expected) => {
    expect(formatAttachmentBytes(bytes)).toBe(expected);
  });

  it.each([
    ["2026-12-21T00:00:00Z", true],
    ["2026-01-01T12:30:45.000Z", true],
    ["2026-12-21T08:00:00+08:00", true],
    ["not-a-timestamp", false],
    ["2026-99-99", false],
    ["", false],
    ["   ", false],
    ["\u0000\u200b", false],
    [null, false],
    [undefined, false],
  ] as const)("normalizeSafeTimestampMs matrix %j valid=%s", (input, shouldBeFinite) => {
    const result = normalizeSafeTimestampMs(input);
    expect(result !== null).toBe(shouldBeFinite);
    if (result !== null) expect(Number.isFinite(result)).toBe(true);
  });

  it.each([
    ["  hello  ", "hello"],
    ["hello\u200bworld", "helloworld"],
    ["line1\nline2", "line1 line2"],
    ["a\tb\rc", "a b c"],
    ["bidi\u202eoverride", "bidioverride"],
    ["\ufeffbom", "bom"],
    ["  multiple   spaces  ", "multiple spaces"],
    ["\u0000\u0001\u0002", ""],
    ["中文 英文 123", "中文 英文 123"],
    ["a\u2066b\u2069c", "abc"],
  ])("sanitizeSingleLineText matrix %j -> %j", (input, expected) => {
    expect(sanitizeSingleLineText(input)).toBe(expected);
  });
});
