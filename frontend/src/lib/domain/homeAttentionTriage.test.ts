import { describe, expect, it } from "vitest";
import type { AttentionItemVm } from "./attentionQueue";
import {
  COMPACT_BADGE_CAP,
  DEFAULT_SNOOZE_DURATION_MS,
  DEFAULT_UNDO_WINDOW_MS,
  MAX_CARD_SUMMARY_CHARS,
  MAX_SNOOZE_DURATION_MS,
  MAX_UNDO_WINDOW_MS,
  PRACTICE_STEP_DEFS,
  TRIAGE_PRIORITY_ORDER,
  attentionToneForKind,
  computePracticeProgressPercent,
  computeSnoozeWindow,
  computeUndoWindowState,
  deriveEchoVerificationState,
  derivePracticeStepStates,
  echoVerificationMeta,
  evaluateSnoozeStatus,
  formatBoundedTriageCount,
  formatPlainElapsedLabel,
  formatSnoozeRemainingLabel,
  formatUndoRemainingLabel,
  isTriageCopyPlain,
  mapAttentionKindToPriority,
  matchesAssistantEcho,
  normalizeDurationMs,
  normalizeEpochMs,
  normalizeNonNegativeCount,
  parseTimestampSafe,
  sanitizeCardSummaryText,
  sanitizeRoomStatusCopy,
  sortAttentionQueueItems,
  sortTriageQueue,
  summarizeTriageLanes,
  transitionPracticeStage,
  triagePriorityRank,
  truncateCardSummary,
  type EchoVerificationInput,
  type EchoVerificationState,
  type TriagePriorityKind,
} from "./homeAttentionTriage";

function makeApproval(id: string, createdAt: string | null, redemptionId = `r-${id}`): AttentionItemVm {
  return {
    id,
    kind: "approval",
    redemptionId,
    roomId: "room-a",
    roomName: "产品评审",
    title: "林小舟想进入「产品评审」",
    createdAt,
    priority: 0,
    href: `/rooms/room-a?panel=members&focus=approval&redemption=${redemptionId}`,
    primaryLabel: "去拍板",
  };
}

function makeBlocked(id: string, createdAt: string | null): AttentionItemVm {
  return {
    id,
    kind: "blocked",
    roomId: "room-b",
    roomName: "研发冲刺",
    title: "助手卡住了",
    createdAt,
    priority: 1,
    href: `/rooms/room-b?focus=assistant&seat=${id}`,
    primaryLabel: "看看",
  };
}

function makeReview(id: string, createdAt: string | null): AttentionItemVm {
  return {
    id,
    kind: "needsReview",
    roomId: "room-c",
    roomName: "发布准备",
    title: "有 2 项等你验收",
    createdAt,
    priority: 2,
    href: "/rooms/room-c?focus=review",
    primaryLabel: "去验收",
  };
}

describe("triage priority ordering", () => {
  it("defines the strict total priority order from decide down to idle", () => {
    expect(TRIAGE_PRIORITY_ORDER).toEqual(["decide", "blocked", "review", "working", "idle"]);
    const ranks = TRIAGE_PRIORITY_ORDER.map((kind) => triagePriorityRank(kind));
    expect(ranks).toEqual([0, 1, 2, 3, 4]);
  });

  it("maps attention item kinds to triage priorities accurately", () => {
    expect(mapAttentionKindToPriority("approval")).toBe("decide");
    expect(mapAttentionKindToPriority("blocked")).toBe("blocked");
    expect(mapAttentionKindToPriority("needsReview")).toBe("review");
  });

  it("sorts mixed triage items by priority, then oldest finite timestamp, then id", () => {
    const input = [
      { id: "idle-1", kind: "idle" as const, createdAt: "2026-12-01T00:00:00Z" },
      { id: "rev-new", kind: "review" as const, createdAt: "2026-12-02T10:00:00Z" },
      { id: "blk-bad", kind: "blocked" as const, createdAt: "not-a-date" },
      { id: "dec-b", kind: "decide" as const, createdAt: "2026-12-02T09:00:00+08:00" },
      { id: "dec-a", kind: "decide" as const, createdAt: "2026-12-02T09:00:00+08:00" },
      { id: "dec-old", kind: "decide" as const, createdAt: "2026-12-01T09:00:00Z" },
      { id: "wrk-1", kind: "working" as const, createdAt: "2026-12-02T08:00:00Z" },
      { id: "blk-ok", kind: "blocked" as const, createdAt: "2026-12-02T05:00:00Z" },
    ];
    const sorted = sortTriageQueue(input);
    expect(sorted.map((item) => item.id)).toEqual([
      "dec-old",
      "dec-a",
      "dec-b",
      "blk-ok",
      "blk-bad",
      "rev-new",
      "wrk-1",
      "idle-1",
    ]);
    // Must not mutate input.
    expect(input[0].id).toBe("idle-1");
  });

  it("orders timezone-offset timestamps by true instant", () => {
    // 2026-12-02T02:00:00Z is earlier than 2026-12-02T10:30:00+08:00 (02:30Z).
    const sorted = sortTriageQueue([
      { id: "later-tz", kind: "decide" as const, createdAt: "2026-12-02T10:30:00+08:00" },
      { id: "earlier-utc", kind: "decide" as const, createdAt: "2026-12-02T02:00:00Z" },
    ]);
    expect(sorted.map((item) => item.id)).toEqual(["earlier-utc", "later-tz"]);
  });

  it("deduplicates approvals by id and redemptionId when sorting attention queue items", () => {
    const sorted = sortAttentionQueueItems([
      makeReview("rev-1", "2026-12-01T00:00:00Z"),
      makeApproval("app-1", "2026-12-02T00:00:00Z", "shared-redemption"),
      makeApproval("app-2", "2026-12-01T00:00:00Z", "shared-redemption"),
      makeBlocked("blk-1", "2026-12-03T00:00:00Z"),
      makeReview("rev-1", "2026-12-01T00:00:00Z"),
    ]);
    expect(sorted.map((item) => item.id)).toEqual(["app-1", "blk-1", "rev-1"]);
  });

  it("sinks items with null or malformed timestamps after valid ones of the same priority", () => {
    const sorted = sortTriageQueue([
      { id: "z-null", kind: "review" as const, createdAt: null },
      { id: "a-bad", kind: "review" as const, createdAt: "" },
      { id: "m-valid", kind: "review" as const, createdAt: "2026-12-05T00:00:00Z" },
    ]);
    expect(sorted.map((item) => item.id)).toEqual(["m-valid", "a-bad", "z-null"]);
  });

  it("assigns distinct semantic tones to approval/blocked vs review items", () => {
    expect(attentionToneForKind("approval")).toBe("attention");
    expect(attentionToneForKind("blocked")).toBe("attention");
    expect(attentionToneForKind("needsReview")).toBe("review");
  });
});

describe("triage lane summary", () => {
  it("reports empty when all lane counts are zero or negative or NaN", () => {
    expect(summarizeTriageLanes(0, 0, 0)).toEqual({
      empty: true,
      waitingCount: 0,
      workingCount: 0,
      completedCount: 0,
      waitingHasUrgency: false,
      workingHasActive: false,
      completedHasItems: false,
      activeLaneCount: 0,
    });
    expect(summarizeTriageLanes(-3, Number.NaN, Number.POSITIVE_INFINITY).empty).toBe(true);
  });

  it("tracks active lane flags independently and floors fractional counts", () => {
    const summary = summarizeTriageLanes(2.9, 0, 1.2);
    expect(summary).toEqual({
      empty: false,
      waitingCount: 2,
      workingCount: 0,
      completedCount: 1,
      waitingHasUrgency: true,
      workingHasActive: false,
      completedHasItems: true,
      activeLaneCount: 2,
    });
  });

  it("normalizes non-negative counts safely", () => {
    expect(normalizeNonNegativeCount(4.8)).toBe(4);
    expect(normalizeNonNegativeCount(-1)).toBe(0);
    expect(normalizeNonNegativeCount(Number.NaN)).toBe(0);
    expect(normalizeNonNegativeCount(Number.POSITIVE_INFINITY)).toBe(0);
  });
});

describe("timestamp parsing & snooze/undo windows", () => {
  it("parses valid ISO strings and rejects empty or malformed values", () => {
    expect(parseTimestampSafe("2026-12-20T10:00:00Z")).toBe(Date.parse("2026-12-20T10:00:00Z"));
    expect(parseTimestampSafe("  2026-12-20T18:00:00+08:00  ")).toBe(Date.parse("2026-12-20T10:00:00Z"));
    expect(parseTimestampSafe("")).toBeNull();
    expect(parseTimestampSafe("   ")).toBeNull();
    expect(parseTimestampSafe(null)).toBeNull();
    expect(parseTimestampSafe(undefined)).toBeNull();
    expect(parseTimestampSafe("garbage")).toBeNull();
  });

  it("normalizes epoch milliseconds and durations against NaN, negative, and huge values", () => {
    expect(normalizeEpochMs(1000.9)).toBe(1000);
    expect(normalizeEpochMs(-50, 123)).toBe(123);
    expect(normalizeEpochMs(Number.NaN, 456)).toBe(456);
    expect(normalizeEpochMs(Number.POSITIVE_INFINITY, -10)).toBe(0);

    expect(normalizeDurationMs(undefined, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS)).toBe(DEFAULT_SNOOZE_DURATION_MS);
    expect(normalizeDurationMs(Number.NaN, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS)).toBe(DEFAULT_SNOOZE_DURATION_MS);
    expect(normalizeDurationMs(-500, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS)).toBe(DEFAULT_SNOOZE_DURATION_MS);
    expect(normalizeDurationMs(0, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS)).toBe(DEFAULT_SNOOZE_DURATION_MS);
    expect(normalizeDurationMs(MAX_SNOOZE_DURATION_MS * 10, DEFAULT_SNOOZE_DURATION_MS, MAX_SNOOZE_DURATION_MS)).toBe(MAX_SNOOZE_DURATION_MS);
    expect(normalizeDurationMs(12_345.7, DEFAULT_UNDO_WINDOW_MS, MAX_UNDO_WINDOW_MS)).toBe(12_345);
  });

  it("computes deterministic snooze windows with default and custom durations", () => {
    const win = computeSnoozeWindow(1_000_000);
    expect(win).toEqual({
      snoozedAtMs: 1_000_000,
      restoreAtMs: 1_000_000 + DEFAULT_SNOOZE_DURATION_MS,
      durationMs: DEFAULT_SNOOZE_DURATION_MS,
    });
    const custom = computeSnoozeWindow(Number.NaN, 60_000);
    expect(custom).toEqual({ snoozedAtMs: 0, restoreAtMs: 60_000, durationMs: 60_000 });
  });

  it("evaluates active, expired, malformed, and backward-skewed snooze records", () => {
    const record = computeSnoozeWindow(100_000, 10 * 60_000);
    expect(evaluateSnoozeStatus(record, 100_000)).toEqual({
      active: true,
      expired: false,
      remainingMs: 600_000,
      remainingMinutes: 10,
      skewDetected: false,
    });
    expect(evaluateSnoozeStatus(record, 100_000 + 600_000)).toEqual({
      active: false,
      expired: true,
      remainingMs: 0,
      remainingMinutes: 0,
      skewDetected: false,
    });
    // Backward clock jump must clamp remainingMs to the configured span and flag skewDetected.
    expect(evaluateSnoozeStatus(record, 50_000)).toEqual({
      active: true,
      expired: false,
      remainingMs: 600_000,
      remainingMinutes: 10,
      skewDetected: true,
    });
    expect(evaluateSnoozeStatus(null, 100_000).expired).toBe(true);
    expect(evaluateSnoozeStatus({ snoozedAtMs: 200, restoreAtMs: 100 }, 150).skewDetected).toBe(true);
    expect(evaluateSnoozeStatus({ snoozedAtMs: Number.NaN, restoreAtMs: 100 }, 150).expired).toBe(true);
    expect(evaluateSnoozeStatus(record, Number.NaN).skewDetected).toBe(true);
  });

  it("computes undo window countdown state cleanly", () => {
    expect(computeUndoWindowState(10_000, 10_000)).toEqual({
      active: true,
      expired: false,
      remainingMs: 5_000,
      remainingSeconds: 5,
      progressRatio: 1,
    });
    expect(computeUndoWindowState(10_000, 12_100)).toEqual({
      active: true,
      expired: false,
      remainingMs: 2_900,
      remainingSeconds: 3,
      progressRatio: 2_900 / 5_000,
    });
    expect(computeUndoWindowState(10_000, 15_000)).toEqual({
      active: false,
      expired: true,
      remainingMs: 0,
      remainingSeconds: 0,
      progressRatio: 0,
    });
    // Clock moving backward keeps undo window at full 5s rather than exceeding it.
    expect(computeUndoWindowState(10_000, 9_000).remainingMs).toBe(5_000);
    expect(computeUndoWindowState(Number.NaN, 10_000).expired).toBe(true);
    expect(computeUndoWindowState(10_000, -1).expired).toBe(true);
  });

  it("formats snooze and undo remaining labels in plain Chinese", () => {
    expect(formatSnoozeRemainingLabel(0)).toBe("即将恢复");
    expect(formatSnoozeRemainingLabel(-100)).toBe("即将恢复");
    expect(formatSnoozeRemainingLabel(Number.NaN)).toBe("即将恢复");
    expect(formatSnoozeRemainingLabel(20_000)).toBe("不到 1 分钟后回来");
    expect(formatSnoozeRemainingLabel(5 * 60_000)).toBe("约 5 分钟后回来");
    expect(formatSnoozeRemainingLabel(90 * 60_000)).toBe("约 2 小时后回来");

    expect(formatUndoRemainingLabel(0)).toBe("即将提交");
    expect(formatUndoRemainingLabel(-2)).toBe("即将提交");
    expect(formatUndoRemainingLabel(Number.NaN)).toBe("即将提交");
    expect(formatUndoRemainingLabel(4.2)).toBe("5 秒内可撤销");
    expect(formatUndoRemainingLabel(1)).toBe("1 秒内可撤销");
  });

  it("formats device elapsed labels consistently even under future clock skew", () => {
    const now = new Date(2026, 11, 20, 12, 0, 0).getTime();
    expect(formatPlainElapsedLabel(null, now)).toBe("从未用过");
    expect(formatPlainElapsedLabel("invalid", now)).toBe("从未用过");
    expect(formatPlainElapsedLabel(new Date(now + 60_000).toISOString(), now)).toBe("刚刚用过");
    expect(formatPlainElapsedLabel(new Date(now - 30_000).toISOString(), now)).toBe("刚刚用过");
    expect(formatPlainElapsedLabel(new Date(now - 12 * 60_000).toISOString(), now)).toBe("12 分钟前用过");
    expect(formatPlainElapsedLabel(new Date(now - 5 * 3_600_000).toISOString(), now)).toBe("5 小时前用过");
    expect(formatPlainElapsedLabel(new Date(2026, 11, 18, 8, 0, 0).toISOString(), now)).toBe("12 月 18 日用过");
  });
});

describe("room card summary truncation & zero-jargon copy", () => {
  it("truncates long summaries safely by Unicode code points without splitting surrogate pairs", () => {
    expect(truncateCardSummary("短摘要")).toBe("短摘要");
    expect(truncateCardSummary("   hello   \n\t  world  ")).toBe("hello world");
    expect(truncateCardSummary("a\u0000b\u0007c")).toBe("a b c");
    expect(truncateCardSummary("😀😁😂🤣", 3)).toBe("😀😁…");
    expect(truncateCardSummary("你好世界", 1)).toBe("…");
    expect(truncateCardSummary("", 10)).toBe("");
    expect(truncateCardSummary(null, 10)).toBe("");
    expect(truncateCardSummary("x".repeat(120)).length).toBe(MAX_CARD_SUMMARY_CHARS);
    expect(truncateCardSummary("x".repeat(120)).endsWith("…")).toBe(true);
    expect(truncateCardSummary("abc", Number.NaN)).toBe("abc");
  });

  it("replaces leaked engineering jargon with calm plain-language fallback copy", () => {
    expect(isTriageCopyPlain("助手整理好了今天的清单")).toBe(true);
    expect(isTriageCopyPlain("XMTP sync failed")).toBe(false);
    expect(isTriageCopyPlain("请检查 Webhook 配置")).toBe(false);
    expect(isTriageCopyPlain("正在调用 Hub API")).toBe(false);
    expect(sanitizeCardSummaryText("XMTP handshake error")).toBe("加密对话已就绪，点击进入。");
    expect(sanitizeCardSummaryText("  已完成首页排版核查  ")).toBe("已完成首页排版核查");
    expect(sanitizeCardSummaryText("   ", "还没有消息。")).toBe("还没有消息。");
  });

  it("formats bounded compact badge counts and room status labels without jargon", () => {
    expect(formatBoundedTriageCount(0)).toBe("0");
    expect(formatBoundedTriageCount(42)).toBe("42");
    expect(formatBoundedTriageCount(COMPACT_BADGE_CAP)).toBe("99");
    expect(formatBoundedTriageCount(100)).toBe("99+");
    expect(formatBoundedTriageCount(-5)).toBe("0");
    expect(formatBoundedTriageCount(15, 10)).toBe("10+");

    const kinds: TriagePriorityKind[] = ["decide", "blocked", "review", "working", "idle"];
    for (const kind of kinds) {
      expect(isTriageCopyPlain(sanitizeRoomStatusCopy(kind, 0))).toBe(true);
      expect(isTriageCopyPlain(sanitizeRoomStatusCopy(kind, 12))).toBe(true);
    }
    expect(sanitizeRoomStatusCopy("decide", 1)).toBe("等你拍板");
    expect(sanitizeRoomStatusCopy("decide", 4)).toBe("等你拍板 4");
    expect(sanitizeRoomStatusCopy("decide", 120)).toBe("等你拍板 99+");
    expect(sanitizeRoomStatusCopy("blocked", 2)).toBe("需要你确认 2");
    expect(sanitizeRoomStatusCopy("review", 3)).toBe("已完成 3");
    expect(sanitizeRoomStatusCopy("working", 2)).toBe("正在处理 2");
    expect(sanitizeRoomStatusCopy("idle", 8)).toBe("空闲");
  });
});

describe("practice room steps & echo verification state machine", () => {
  it("derives exact step completion states across every practice stage", () => {
    expect(PRACTICE_STEP_DEFS).toHaveLength(3);
    expect(derivePracticeStepStates("pick").map((s) => s.status)).toEqual(["active", "pending", "pending"]);
    expect(derivePracticeStepStates("replying").map((s) => s.status)).toEqual(["done", "active", "pending"]);
    expect(derivePracticeStepStates("confirm").map((s) => s.status)).toEqual(["done", "done", "active"]);
    expect(derivePracticeStepStates("done").map((s) => s.status)).toEqual(["done", "done", "done"]);

    expect(computePracticeProgressPercent("pick")).toBe(0);
    expect(computePracticeProgressPercent("replying")).toBe(33);
    expect(computePracticeProgressPercent("confirm")).toBe(67);
    expect(computePracticeProgressPercent("done")).toBe(100);
  });

  it("enforces deterministic practice stage transitions and replay reset", () => {
    expect(transitionPracticeStage("pick", { type: "start_reply" })).toBe("replying");
    expect(transitionPracticeStage("pick", { type: "instant_reply" })).toBe("confirm");
    expect(transitionPracticeStage("pick", { type: "confirm" })).toBe("pick");
    expect(transitionPracticeStage("replying", { type: "finish_reply_stream" })).toBe("confirm");
    expect(transitionPracticeStage("confirm", { type: "confirm" })).toBe("done");
    expect(transitionPracticeStage("done", { type: "start_reply" })).toBe("done");
    expect(transitionPracticeStage("done", { type: "replay" })).toBe("pick");
    expect(transitionPracticeStage("confirm", { type: "replay" })).toBe("pick");
  });

  const baseEcho: EchoVerificationInput = {
    hasSeat: true,
    hasGroup: true,
    checking: true,
    unlocked: true,
    ready: true,
    gateState: "clear",
    sending: false,
    hasChallenge: false,
    hasReply: false,
    timedOut: false,
    sendError: false,
  };

  it("derives every echo verification state in strict safety precedence", () => {
    expect(deriveEchoVerificationState({ ...baseEcho, hasSeat: false })).toBe("awaiting_seat");
    expect(deriveEchoVerificationState({ ...baseEcho, hasGroup: false })).toBe("awaiting_group");
    expect(deriveEchoVerificationState({ ...baseEcho, checking: false })).toBe("idle");
    expect(deriveEchoVerificationState({ ...baseEcho, hasReply: true, sendError: true, gateState: "blocked" })).toBe("verified");
    expect(deriveEchoVerificationState({ ...baseEcho, unlocked: false })).toBe("locked");
    expect(deriveEchoVerificationState({ ...baseEcho, ready: false })).toBe("connecting");
    expect(deriveEchoVerificationState({ ...baseEcho, gateState: "loading" })).toBe("gate_loading");
    expect(deriveEchoVerificationState({ ...baseEcho, gateState: "error" })).toBe("gate_error");
    expect(deriveEchoVerificationState({ ...baseEcho, gateState: "blocked" })).toBe("gate_blocked");
    expect(deriveEchoVerificationState({ ...baseEcho, sending: true })).toBe("sending");
    expect(deriveEchoVerificationState({ ...baseEcho, sendError: true })).toBe("send_error");
    expect(deriveEchoVerificationState({ ...baseEcho, timedOut: true })).toBe("timed_out");
    expect(deriveEchoVerificationState({ ...baseEcho, hasChallenge: true })).toBe("waiting_reply");
    expect(deriveEchoVerificationState(baseEcho)).toBe("ready_to_send");
  });

  it("provides plain-language echo metadata for every state without leaking jargon", () => {
    const states: EchoVerificationState[] = [
      "awaiting_seat",
      "awaiting_group",
      "idle",
      "connecting",
      "locked",
      "gate_loading",
      "gate_error",
      "gate_blocked",
      "ready_to_send",
      "sending",
      "waiting_reply",
      "timed_out",
      "send_error",
      "verified",
    ];
    for (const state of states) {
      const meta = echoVerificationMeta(state, "Codex");
      expect(meta.state).toBe(state);
      expect(isTriageCopyPlain(meta.label)).toBe(true);
    }
    expect(echoVerificationMeta("verified", "").label).toBe("已收到 助手 回复");
    expect(echoVerificationMeta("ready_to_send", "Codex").canSend).toBe(true);
    expect(echoVerificationMeta("gate_blocked", "Codex").canSend).toBe(false);
    expect(echoVerificationMeta("verified", "Codex").tone).toBe("jade");
    expect(echoVerificationMeta("send_error", "Codex").tone).toBe("danger");
  });

  it("matches assistant echo strictly on sender address and exact trimmed challenge code", () => {
    expect(matchesAssistantEcho("0xABC", "0xabc", "  PARLOR-123  ", "PARLOR-123")).toBe(true);
    expect(matchesAssistantEcho("0xother", "0xabc", "PARLOR-123", "PARLOR-123")).toBe(false);
    expect(matchesAssistantEcho("0xabc", "0xabc", "PARLOR-123 extra", "PARLOR-123")).toBe(false);
    expect(matchesAssistantEcho("0xabc", "0xabc", "PARLOR-123", "PARLOR-456")).toBe(false);
    expect(matchesAssistantEcho("", "0xabc", "PARLOR-123", "PARLOR-123")).toBe(false);
    expect(matchesAssistantEcho("0xabc", "0xabc", "PARLOR-123", "")).toBe(false);
    expect(matchesAssistantEcho(null, "0xabc", "PARLOR-123", "PARLOR-123")).toBe(false);
    expect(matchesAssistantEcho("0xabc", "0xabc", null, "PARLOR-123")).toBe(false);
  });

  it("handles multiline CRLF and tabs around echoed challenge code", () => {
    expect(matchesAssistantEcho("0xabc", "0xABC", "\r\n\tPARLOR-999\t\r\n", " PARLOR-999 ")).toBe(true);
  });

  it("rejects echo when expectedSeatAddress is whitespace-only", () => {
    expect(matchesAssistantEcho("0xabc", "   ", "PARLOR-999", "PARLOR-999")).toBe(false);
  });

  it("returns neutral tone for awaiting_seat and awaiting_group echo states", () => {
    expect(echoVerificationMeta("awaiting_seat", "Claude").tone).toBe("neutral");
    expect(echoVerificationMeta("awaiting_group", "Claude").tone).toBe("neutral");
    expect(echoVerificationMeta("awaiting_seat", "Claude").isComplete).toBe(false);
  });

  it("returns attention tone for locked, gate_blocked, waiting_reply, and timed_out echo states", () => {
    for (const s of ["locked", "gate_blocked", "waiting_reply", "timed_out"] as const) {
      expect(echoVerificationMeta(s, "Gemini").tone).toBe("attention");
    }
  });

  it("handles exact millisecond boundary on snooze expiration", () => {
    const win = computeSnoozeWindow(50_000, 10_000);
    expect(evaluateSnoozeStatus(win, 59_999).active).toBe(true);
    expect(evaluateSnoozeStatus(win, 59_999).remainingMs).toBe(1);
    expect(evaluateSnoozeStatus(win, 60_000).expired).toBe(true);
    expect(evaluateSnoozeStatus(win, 60_000).remainingMs).toBe(0);
  });

  it("handles exact millisecond boundary on undo window expiration", () => {
    expect(computeUndoWindowState(1_000, 5_999, 5_000).active).toBe(true);
    expect(computeUndoWindowState(1_000, 5_999, 5_000).remainingSeconds).toBe(1);
    expect(computeUndoWindowState(1_000, 6_000, 5_000).expired).toBe(true);
    expect(computeUndoWindowState(1_000, 6_000, 5_000).remainingSeconds).toBe(0);
  });

  it("treats Infinity durationMs gracefully and falls back to default window", () => {
    expect(normalizeDurationMs(Number.POSITIVE_INFINITY, 30_000, 60_000)).toBe(30_000);
    expect(normalizeDurationMs(Number.NEGATIVE_INFINITY, 30_000, 60_000)).toBe(30_000);
  });

  it("truncates mixed CJK and ASCII text cleanly with trailing ellipsis", () => {
    expect(truncateCardSummary("今天完成了 Parlor 首页注意力分诊优化与验收", 12)).toBe("今天完成了 Parlo…");
  });

  it("keeps fallback text plain even when primary text contains mixed-case API jargon", () => {
    expect(sanitizeCardSummaryText("failed to call api gateway", "请进房查看最新动态。")).toBe("请进房查看最新动态。");
    expect(sanitizeCardSummaryText("vault locked", "请先解锁房间。")).toBe("请先解锁房间。");
  });

  it("allows benign English words containing jargon substrings like capital or rapid", () => {
    expect(isTriageCopyPlain("capital review")).toBe(true);
    expect(isTriageCopyPlain("rapid progress")).toBe(true);
  });

  it("keeps empty attention queue sort returning a new empty array", () => {
    const empty: AttentionItemVm[] = [];
    const sorted = sortAttentionQueueItems(empty);
    expect(sorted).toEqual([]);
    expect(sorted).not.toBe(empty);
  });

  it("formats compact badge counts cleanly for cap boundary 1", () => {
    expect(formatBoundedTriageCount(1, 1)).toBe("1");
    expect(formatBoundedTriageCount(2, 1)).toBe("1+");
  });

  it("keeps waitingCount zero lane not urgent even when other lanes are active", () => {
    const summary = summarizeTriageLanes(0, 3, 2);
    expect(summary.empty).toBe(false);
    expect(summary.waitingHasUrgency).toBe(false);
    expect(summary.workingHasActive).toBe(true);
    expect(summary.completedHasItems).toBe(true);
    expect(summary.activeLaneCount).toBe(2);
  });

  it("treats negative epoch fallback safely in normalizeEpochMs", () => {
    expect(normalizeEpochMs(Number.NaN, -500)).toBe(0);
    expect(normalizeEpochMs(-1, Number.NaN)).toBe(0);
  });

  it("reports zero remainingMinutes when snooze record is corrupted with negative snoozedAtMs", () => {
    expect(evaluateSnoozeStatus({ snoozedAtMs: -10, restoreAtMs: 1000 }, 100)).toEqual({
      active: false,
      expired: true,
      remainingMs: 0,
      remainingMinutes: 0,
      skewDetected: true,
    });
  });

  it("formats 59 minutes vs 60 minutes snooze remaining labels cleanly", () => {
    expect(formatSnoozeRemainingLabel(59 * 60_000)).toBe("约 59 分钟后回来");
    expect(formatSnoozeRemainingLabel(60 * 60_000)).toBe("约 1 小时后回来");
    expect(formatSnoozeRemainingLabel(180 * 60_000)).toBe("约 3 小时后回来");
  });

  it("keeps all three practice steps marked complete only when stage is done", () => {
    expect(derivePracticeStepStates("pick").filter((s) => s.isComplete)).toHaveLength(0);
    expect(derivePracticeStepStates("replying").filter((s) => s.isComplete)).toHaveLength(1);
    expect(derivePracticeStepStates("confirm").filter((s) => s.isComplete)).toHaveLength(2);
    expect(derivePracticeStepStates("done").filter((s) => s.isComplete)).toHaveLength(3);
  });

  it("treats confirm event during replying as no-op until stream completes", () => {
    expect(transitionPracticeStage("replying", { type: "confirm" })).toBe("replying");
    expect(transitionPracticeStage("replying", { type: "finish_reply_stream" })).toBe("confirm");
  });

  it("prioritizes send_error over timed_out and waiting_reply in echo verification state", () => {
    expect(deriveEchoVerificationState({
      ...baseEcho,
      sendError: true,
      timedOut: true,
      hasChallenge: true,
    })).toBe("send_error");
  });

  it("prioritizes gate_error over gate_blocked and sending when checking revocation", () => {
    expect(deriveEchoVerificationState({
      ...baseEcho,
      gateState: "error",
      sending: true,
    })).toBe("gate_error");
  });

  it("rejects empty challenge or sender strings in matchesAssistantEcho", () => {
    expect(matchesAssistantEcho("  ", "0xabc", "PARLOR-1", "PARLOR-1")).toBe(false);
    expect(matchesAssistantEcho("0xabc", "0xabc", "   ", "   ")).toBe(false);
  });
});
