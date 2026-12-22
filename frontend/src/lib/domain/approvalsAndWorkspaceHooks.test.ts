import { describe, expect, it } from "vitest";
import {
  APPROVAL_EXPIRY_SHOW_MS,
  APPROVAL_EXPIRY_SOON_MS,
  buildSharedRoomSummaryCopy,
  classifyApprovalExpiry,
  classifySetupStageStates,
  computeAgentOnboardingProgress,
  computeBoundedJitteredDelayMs,
  computeExponentialBackoffMs,
  computeGapOverlapTimestampIso,
  computeHelperProbeDelayMs,
  computeHelperWaitStatus,
  computeNextActionableItemId,
  computeNextTriageItemId,
  computeSetupPassphraseProgress,
  computeUnreadIdCount,
  dedupeBatchApprovalItems,
  deriveApprovalUndoProgress,
  FORBIDDEN_OBJECT_KEYS,
  formatApprovalProgressAnnouncement,
  G_SEQUENCE_TIMEOUT_MS,
  groupEntriesByBatchId,
  HELPER_RETRY_BASE_MS,
  HELPER_RETRY_MAX_MS,
  HELPER_RUNNING_INTERVAL_MS,
  isForbiddenObjectKey,
  isQuietWindowActive,
  isSafeCatchUpCursor,
  isSafeRoomRedirectId,
  isSafeSocketPayloadObject,
  isWithinGSequenceWindow,
  normalizeApprovalFilter,
  pruneSelectedApprovalIds,
  resolveApprovalTriageShortcut,
  resolveGSequenceTarget,
  safeRecordGet,
  safeRecordHas,
  sanitizePrefId,
  sanitizePrefTimestamp,
  sanitizeStoredShortcutFlag,
  SETUP_PASSPHRASE_MIN_LENGTH,
  shouldIgnoreShortcutRepeat,
  shouldReconnectAfterCloseCode,
  shouldSuppressGlobalShortcut,
  sortApprovalsByPriority,
  summarizeApprovalQueue,
  toggleRoomBatchSelection,
  WS_RECONNECT_BASE_MS,
  WS_RECONNECT_MAX_MS,
  type ApprovalRankableItem,
} from "./approvalsAndWorkspaceHooks";

const NOW = Date.parse("2026-12-21T08:00:00.000Z");

describe("prototype-safe record helpers", () => {
  it("flags all standard prototype-pollution keys", () => {
    for (const key of ["__proto__", "constructor", "prototype", "toString", "valueOf", "hasOwnProperty"]) {
      expect(isForbiddenObjectKey(key)).toBe(true);
      expect(FORBIDDEN_OBJECT_KEYS.has(key)).toBe(true);
    }
  });

  it("allows normal identifiers", () => {
    expect(isForbiddenObjectKey("room-1")).toBe(false);
    expect(isForbiddenObjectKey("approval-batch-42")).toBe(false);
    expect(isForbiddenObjectKey("中文房间")).toBe(false);
  });

  it("safeRecordHas rejects non-objects and arrays", () => {
    expect(safeRecordHas(null, "a")).toBe(false);
    expect(safeRecordHas(undefined, "a")).toBe(false);
    expect(safeRecordHas("str", "0")).toBe(false);
    expect(safeRecordHas(123, "a")).toBe(false);
    expect(safeRecordHas(["a"], "0")).toBe(false);
  });

  it("safeRecordHas blocks inherited prototype properties", () => {
    const obj = { ok: 1 };
    expect(safeRecordHas(obj, "ok")).toBe(true);
    expect(safeRecordHas(obj, "toString")).toBe(false);
    expect(safeRecordHas(obj, "constructor")).toBe(false);
    expect(safeRecordHas(obj, "__proto__")).toBe(false);
  });

  it("safeRecordGet returns own property values only", () => {
    const obj: Record<string, string> = { "room-1": "发布冲刺" };
    expect(safeRecordGet(obj, "room-1")).toBe("发布冲刺");
    expect(safeRecordGet(obj, "missing")).toBeUndefined();
    expect(safeRecordGet(obj, "constructor")).toBeUndefined();
    expect(safeRecordGet(null, "room-1")).toBeUndefined();
    expect(safeRecordGet(undefined, "room-1")).toBeUndefined();
  });

  it("safeRecordGet works on Object.create(null) maps", () => {
    const obj = Object.create(null) as Record<string, number>;
    obj["item-1"] = 9;
    expect(safeRecordHas(obj, "item-1")).toBe(true);
    expect(safeRecordGet(obj, "item-1")).toBe(9);
  });
});

describe("normalizeApprovalFilter", () => {
  it("accepts human and agent verbatim", () => {
    expect(normalizeApprovalFilter("human")).toBe("human");
    expect(normalizeApprovalFilter("agent")).toBe("agent");
    expect(normalizeApprovalFilter("all")).toBe("all");
  });

  it("collapses unknown or prototype values to all", () => {
    expect(normalizeApprovalFilter("admin")).toBe("all");
    expect(normalizeApprovalFilter("__proto__")).toBe("all");
    expect(normalizeApprovalFilter("")).toBe("all");
    expect(normalizeApprovalFilter(null)).toBe("all");
    expect(normalizeApprovalFilter(undefined)).toBe("all");
    expect(normalizeApprovalFilter(42)).toBe("all");
  });
});

describe("classifyApprovalExpiry", () => {
  it("returns null for empty, whitespace, or malformed timestamps", () => {
    expect(classifyApprovalExpiry(null, NOW)).toBeNull();
    expect(classifyApprovalExpiry(undefined, NOW)).toBeNull();
    expect(classifyApprovalExpiry("", NOW)).toBeNull();
    expect(classifyApprovalExpiry("   ", NOW)).toBeNull();
    expect(classifyApprovalExpiry("not-a-date", NOW)).toBeNull();
  });

  it("returns null when nowMs is non-finite", () => {
    const future = new Date(NOW + 3_600_000).toISOString();
    expect(classifyApprovalExpiry(future, Number.NaN)).toBeNull();
    expect(classifyApprovalExpiry(future, Number.POSITIVE_INFINITY)).toBeNull();
  });

  it("marks exact boundary and past dates as expired", () => {
    expect(classifyApprovalExpiry(new Date(NOW).toISOString(), NOW)).toEqual({
      text: "邀请已过期",
      tone: "expired",
      remainingMs: 0,
    });
    expect(classifyApprovalExpiry(new Date(NOW - 5_000).toISOString(), NOW)).toEqual({
      text: "邀请已过期",
      tone: "expired",
      remainingMs: 0,
    });
  });

  it("marks less than 24h remaining as soon with ceiling hours", () => {
    expect(classifyApprovalExpiry(new Date(NOW + 1).toISOString(), NOW)?.text).toBe("1 小时内到期");
    expect(classifyApprovalExpiry(new Date(NOW + 1).toISOString(), NOW)?.tone).toBe("soon");
    expect(classifyApprovalExpiry(new Date(NOW + 5 * 3_600_000 + 10).toISOString(), NOW)?.text).toBe("6 小时内到期");
    expect(classifyApprovalExpiry(new Date(NOW + APPROVAL_EXPIRY_SOON_MS - 3_600_000).toISOString(), NOW)?.text).toBe("23 小时内到期");
  });

  it("marks 24h to 7d as calm with ceiling days", () => {
    expect(classifyApprovalExpiry(new Date(NOW + 24 * 3_600_000).toISOString(), NOW)).toMatchObject({
      text: "1 天后到期",
      tone: "calm",
    });
    expect(classifyApprovalExpiry(new Date(NOW + 3 * 86_400_000).toISOString(), NOW)).toMatchObject({
      text: "3 天后到期",
      tone: "calm",
    });
    expect(classifyApprovalExpiry(new Date(NOW + APPROVAL_EXPIRY_SHOW_MS).toISOString(), NOW)).toMatchObject({
      text: "7 天后到期",
      tone: "calm",
    });
  });

  it("hides expiries further than 7 days out", () => {
    expect(classifyApprovalExpiry(new Date(NOW + APPROVAL_EXPIRY_SHOW_MS + 1).toISOString(), NOW)).toBeNull();
    expect(classifyApprovalExpiry(new Date(NOW + 30 * 86_400_000).toISOString(), NOW)).toBeNull();
  });
});

describe("sortApprovalsByPriority", () => {
  function item(id: string, createdAt: string | null, expiresAt?: string | null, kind: "human" | "agent" = "human"): ApprovalRankableItem {
    return { id, roomId: "r1", kind, createdAt, expiresAt };
  }

  it("ranks expired before soon before calm before no-expiry", () => {
    const sorted = sortApprovalsByPriority([
      item("none", "2026-12-20T00:00:00Z", null),
      item("calm", "2026-12-20T00:00:00Z", new Date(NOW + 3 * 86_400_000).toISOString()),
      item("soon", "2026-12-20T00:00:00Z", new Date(NOW + 2 * 3_600_000).toISOString()),
      item("expired", "2026-12-20T00:00:00Z", new Date(NOW - 1_000).toISOString()),
    ], NOW);
    expect(sorted.map((x) => x.id)).toEqual(["expired", "soon", "calm", "none"]);
  });

  it("breaks ties by oldest createdAt first, invalid dates last", () => {
    const sorted = sortApprovalsByPriority([
      item("bad", "invalid", null),
      item("new", "2026-12-21T07:00:00Z", null),
      item("old", "2026-12-19T07:00:00Z", null),
      item("null-date", null, null),
    ], NOW);
    expect(sorted.map((x) => x.id).slice(0, 2)).toEqual(["old", "new"]);
  });

  it("breaks identical timestamps deterministically by id", () => {
    const sorted = sortApprovalsByPriority([
      item("b", "2026-12-20T00:00:00Z", null),
      item("a", "2026-12-20T00:00:00Z", null),
      item("c", "2026-12-20T00:00:00Z", null),
    ], NOW);
    expect(sorted.map((x) => x.id)).toEqual(["a", "b", "c"]);
  });

  it("does not mutate the input array", () => {
    const input = [item("b", null), item("a", null)];
    const out = sortApprovalsByPriority(input, NOW);
    expect(input.map((x) => x.id)).toEqual(["b", "a"]);
    expect(out.map((x) => x.id)).toEqual(["a", "b"]);
  });

  it("handles empty list", () => {
    expect(sortApprovalsByPriority([], NOW)).toEqual([]);
  });
});

describe("dedupeBatchApprovalItems", () => {
  it("deduplicates repeated items inside one batch", () => {
    const res = dedupeBatchApprovalItems([{ id: "a" }, { id: "b" }, { id: "a" }], new Set());
    expect(res.fresh.map((x) => x.id)).toEqual(["a", "b"]);
    expect(res.skippedDuplicates).toBe(1);
    expect(res.skippedAlreadyQueued).toBe(0);
    expect(res.skippedForbidden).toBe(0);
  });

  it("skips items already present in a Set", () => {
    const res = dedupeBatchApprovalItems([{ id: "a" }, { id: "b" }], new Set(["a"]));
    expect(res.fresh.map((x) => x.id)).toEqual(["b"]);
    expect(res.skippedAlreadyQueued).toBe(1);
  });

  it("skips items already present in a plain record without hitting prototype keys", () => {
    const res = dedupeBatchApprovalItems(
      [{ id: "a" }, { id: "toString" }, { id: "__proto__" }, { id: "b" }],
      { a: { status: "undo" } },
    );
    expect(res.fresh.map((x) => x.id)).toEqual(["b"]);
    expect(res.skippedAlreadyQueued).toBe(1);
    expect(res.skippedForbidden).toBe(2);
  });

  it("skips empty or whitespace IDs", () => {
    const res = dedupeBatchApprovalItems([{ id: "" }, { id: "   " }, { id: "ok" }], {});
    expect(res.fresh.map((x) => x.id)).toEqual(["ok"]);
    expect(res.skippedForbidden).toBe(2);
  });

  it("returns empty fresh array when everything is already queued", () => {
    const res = dedupeBatchApprovalItems([{ id: "x" }], new Set(["x"]));
    expect(res.fresh).toEqual([]);
    expect(res.skippedAlreadyQueued).toBe(1);
  });
});

describe("computeNextTriageItemId & computeNextActionableItemId", () => {
  const ids = ["a", "b", "c"];

  it("returns null on empty lists", () => {
    expect(computeNextTriageItemId([], "a", 1)).toBeNull();
    expect(computeNextActionableItemId([], "a", new Set())).toBeNull();
  });

  it("wraps forward and backward cleanly", () => {
    expect(computeNextTriageItemId(ids, "a", 1)).toBe("b");
    expect(computeNextTriageItemId(ids, "c", 1)).toBe("a");
    expect(computeNextTriageItemId(ids, "a", -1)).toBe("c");
    expect(computeNextTriageItemId(ids, "b", -1)).toBe("a");
  });

  it("selects first on positive delta and last on negative delta when no activeId", () => {
    expect(computeNextTriageItemId(ids, null, 1)).toBe("a");
    expect(computeNextTriageItemId(ids, null, -1)).toBe("c");
    expect(computeNextTriageItemId(ids, "missing", 1)).toBe("a");
    expect(computeNextTriageItemId(ids, "missing", -1)).toBe("c");
  });

  it("handles zero, NaN, and Infinity deltas safely", () => {
    expect(computeNextTriageItemId(ids, "b", 0)).toBe("b");
    expect(computeNextTriageItemId(ids, "b", Number.NaN)).toBe("b");
    expect(computeNextTriageItemId(ids, null, Number.POSITIVE_INFINITY)).toBe("a");
  });

  it("handles large multi-wrap negative deltas", () => {
    expect(computeNextTriageItemId(ids, "a", -100)).toBe("c");
    expect(computeNextTriageItemId(ids, "a", 100)).toBe("b");
  });

  it("computeNextActionableItemId skips queued items and wraps around", () => {
    expect(computeNextActionableItemId(ids, "a", new Set(["b"]))).toBe("c");
    expect(computeNextActionableItemId(ids, "c", new Set(["a"]))).toBe("b");
  });

  it("computeNextActionableItemId falls back to activeId when all queued", () => {
    expect(computeNextActionableItemId(ids, "b", new Set(["a", "b", "c"]))).toBe("b");
  });

  it("computeNextActionableItemId picks first unqueued when activeId not found", () => {
    expect(computeNextActionableItemId(ids, "zzz", new Set(["a"]))).toBe("b");
  });
});

describe("summarizeApprovalQueue & formatApprovalProgressAnnouncement", () => {
  it("computes counts across rooms, kinds, selection, and expiry", () => {
    const items: ApprovalRankableItem[] = [
      { id: "1", roomId: "r1", kind: "human", createdAt: null, expiresAt: new Date(NOW - 100).toISOString() },
      { id: "2", roomId: "r1", kind: "agent", createdAt: null, expiresAt: new Date(NOW + 3_600_000).toISOString() },
      { id: "3", roomId: "r2", kind: "agent", createdAt: null, expiresAt: null },
    ];
    const summary = summarizeApprovalQueue(items, new Set(["1", "3"]), new Set(["3"]), NOW);
    expect(summary).toEqual({
      total: 3,
      actionable: 2,
      selected: 1,
      expired: 1,
      expiringSoon: 1,
      humans: 1,
      agents: 2,
      uniqueRooms: 2,
    });
  });

  it("returns zeroes for empty queue", () => {
    expect(summarizeApprovalQueue([], new Set(), new Set(), NOW)).toEqual({
      total: 0,
      actionable: 0,
      selected: 0,
      expired: 0,
      expiringSoon: 0,
      humans: 0,
      agents: 0,
      uniqueRooms: 0,
    });
  });

  it("formats plain Chinese triage announcements with safe clamping", () => {
    expect(formatApprovalProgressAnnouncement(0, 5)).toBe("第 1 / 5 条");
    expect(formatApprovalProgressAnnouncement(2, 5, "云端助手")).toBe("第 3 / 5 条 · 云端助手");
    expect(formatApprovalProgressAnnouncement(99, 3)).toBe("第 3 / 3 条");
    expect(formatApprovalProgressAnnouncement(-5, 3)).toBe("第 1 / 3 条");
    expect(formatApprovalProgressAnnouncement(0, 0)).toBe("当前没有待处理事项");
    expect(formatApprovalProgressAnnouncement(Number.NaN, 2)).toBe("第 1 / 2 条");
  });
});

describe("groupEntriesByBatchId, pruneSelectedApprovalIds & toggleRoomBatchSelection", () => {
  it("groups entries safely and ignores forbidden batchIds", () => {
    const map = groupEntriesByBatchId([
      { batchId: "b1", id: "1" },
      { batchId: "__proto__", id: "bad" },
      { batchId: "b1", id: "2" },
      { batchId: "constructor", id: "bad2" },
      { batchId: "b2", id: "3" },
    ]);
    expect(map.get("b1")?.map((x) => x.id)).toEqual(["1", "2"]);
    expect(map.get("b2")?.map((x) => x.id)).toEqual(["3"]);
    expect(map.has("__proto__")).toBe(false);
    expect(map.has("constructor")).toBe(false);
  });

  it("pruneSelectedApprovalIds keeps same reference when nothing pruned", () => {
    const selected = new Set(["a", "b"]);
    expect(pruneSelectedApprovalIds(selected, new Set(["a", "b", "c"]))).toBe(selected);
  });

  it("pruneSelectedApprovalIds removes stale and forbidden ids", () => {
    const selected = new Set(["a", "stale", "__proto__"]);
    const pruned = pruneSelectedApprovalIds(selected, new Set(["a", "__proto__"]));
    expect([...pruned]).toEqual(["a"]);
  });

  it("toggleRoomBatchSelection selects all then clears all for a room", () => {
    const s1 = toggleRoomBatchSelection(new Set(["other"]), ["r1", "r2"]);
    expect([...s1].sort()).toEqual(["other", "r1", "r2"]);
    const s2 = toggleRoomBatchSelection(s1, ["r1", "r2"]);
    expect([...s2]).toEqual(["other"]);
  });

  it("toggleRoomBatchSelection completes partial selection first", () => {
    const s1 = toggleRoomBatchSelection(new Set(["r1"]), ["r1", "r2"]);
    expect([...s1].sort()).toEqual(["r1", "r2"]);
  });

  it("toggleRoomBatchSelection ignores forbidden keys", () => {
    const s1 = toggleRoomBatchSelection(new Set(), ["__proto__", "r1"]);
    expect([...s1]).toEqual(["r1"]);
  });
});

describe("deriveApprovalUndoProgress", () => {
  it("reports start, midpoint, and expiry accurately", () => {
    expect(deriveApprovalUndoProgress(1000, 1000, 5000)).toEqual({ remainingMs: 5000, elapsedRatio: 0, expired: false });
    expect(deriveApprovalUndoProgress(1000, 3500, 5000)).toEqual({ remainingMs: 2500, elapsedRatio: 0.5, expired: false });
    expect(deriveApprovalUndoProgress(1000, 6000, 5000)).toEqual({ remainingMs: 0, elapsedRatio: 1, expired: true });
    expect(deriveApprovalUndoProgress(1000, 9999, 5000)).toEqual({ remainingMs: 0, elapsedRatio: 1, expired: true });
  });

  it("handles clock skew backwards and NaN safely", () => {
    expect(deriveApprovalUndoProgress(2000, 1000, 5000)).toEqual({ remainingMs: 5000, elapsedRatio: 0, expired: false });
    expect(deriveApprovalUndoProgress(Number.NaN, 1000, 5000)).toEqual({ remainingMs: 0, elapsedRatio: 1, expired: true });
  });
});

describe("global & approval keyboard shortcut guards", () => {
  it("allows clean shortcut invocations", () => {
    expect(shouldSuppressGlobalShortcut({})).toEqual({ suppress: false, reason: "none" });
  });

  it("suppresses defaultPrevented events first", () => {
    expect(shouldSuppressGlobalShortcut({ defaultPrevented: true, isComposing: true })).toEqual({
      suppress: true,
      reason: "default-prevented",
    });
  });

  it("suppresses IME composition via isComposing or keyCode 229", () => {
    expect(shouldSuppressGlobalShortcut({ isComposing: true })).toEqual({ suppress: true, reason: "ime-composing" });
    expect(shouldSuppressGlobalShortcut({ keyCode: 229 })).toEqual({ suppress: true, reason: "ime-composing" });
  });

  it("suppresses modifier keys, editable targets, open modals, and interactive targets", () => {
    expect(shouldSuppressGlobalShortcut({ metaKey: true }).reason).toBe("modifier");
    expect(shouldSuppressGlobalShortcut({ ctrlKey: true }).reason).toBe("modifier");
    expect(shouldSuppressGlobalShortcut({ altKey: true }).reason).toBe("modifier");
    expect(shouldSuppressGlobalShortcut({ isEditable: true }).reason).toBe("editable-target");
    expect(shouldSuppressGlobalShortcut({ hasOpenModal: true }).reason).toBe("open-modal");
    expect(shouldSuppressGlobalShortcut({ isInteractiveTarget: true }).reason).toBe("interactive-target");
  });

  it("validates g-sequence window boundaries", () => {
    expect(isWithinGSequenceWindow(null, 1000)).toBe(false);
    expect(isWithinGSequenceWindow(1000, 1000)).toBe(true);
    expect(isWithinGSequenceWindow(1000, 1000 + G_SEQUENCE_TIMEOUT_MS)).toBe(true);
    expect(isWithinGSequenceWindow(1000, 1000 + G_SEQUENCE_TIMEOUT_MS + 1)).toBe(false);
    expect(isWithinGSequenceWindow(1000, 999)).toBe(false);
    expect(isWithinGSequenceWindow(Number.NaN, 1000)).toBe(false);
  });

  it("maps g-sequence destinations case-insensitively and rejects junk", () => {
    expect(resolveGSequenceTarget("h")).toBe("home");
    expect(resolveGSequenceTarget("H")).toBe("home");
    expect(resolveGSequenceTarget("p")).toBe("approvals");
    expect(resolveGSequenceTarget("a")).toBe("agents");
    expect(resolveGSequenceTarget("u")).toBe("attention");
    expect(resolveGSequenceTarget("x")).toBeNull();
    expect(resolveGSequenceTarget("toString")).toBeNull();
    expect(resolveGSequenceTarget("")).toBeNull();
  });

  it("blocks key repeat only on decision keys", () => {
    for (const k of ["a", "A", "r", "R", "1", "2"]) {
      expect(shouldIgnoreShortcutRepeat(k, true)).toBe(true);
      expect(shouldIgnoreShortcutRepeat(k, false)).toBe(false);
    }
    expect(shouldIgnoreShortcutRepeat("j", true)).toBe(false);
    expect(shouldIgnoreShortcutRepeat("k", true)).toBe(false);
  });

  it("resolves browse-mode approval shortcuts", () => {
    expect(resolveApprovalTriageShortcut("j", "browse")).toEqual({ action: "move", delta: 1 });
    expect(resolveApprovalTriageShortcut("ArrowDown", "browse")).toEqual({ action: "move", delta: 1 });
    expect(resolveApprovalTriageShortcut("k", "browse")).toEqual({ action: "move", delta: -1 });
    expect(resolveApprovalTriageShortcut("ArrowUp", "browse")).toEqual({ action: "move", delta: -1 });
    expect(resolveApprovalTriageShortcut("a", "browse")).toEqual({ action: "approve" });
    expect(resolveApprovalTriageShortcut("1", "browse")).toEqual({ action: "approve" });
    expect(resolveApprovalTriageShortcut("r", "browse")).toEqual({ action: "request-reject" });
    expect(resolveApprovalTriageShortcut("2", "browse")).toEqual({ action: "direct-reject" });
    expect(resolveApprovalTriageShortcut(" ", "browse", { spaceAllowed: true, hasCurrentItem: true })).toEqual({ action: "peek" });
    expect(resolveApprovalTriageShortcut(" ", "browse", { spaceAllowed: false, hasCurrentItem: true })).toEqual({ action: "ignore" });
    expect(resolveApprovalTriageShortcut("Escape", "browse")).toEqual({ action: "ignore" });
  });

  it("swallows navigation and approve shortcuts during confirm-reject", () => {
    for (const k of ["j", "k", "ArrowDown", "ArrowUp", "a", "1", "2"]) {
      expect(resolveApprovalTriageShortcut(k, "confirm-reject")).toEqual({ action: "swallow" });
    }
    expect(resolveApprovalTriageShortcut("r", "confirm-reject")).toEqual({ action: "request-reject" });
    expect(resolveApprovalTriageShortcut("Escape", "confirm-reject")).toEqual({ action: "cancel-reject" });
  });

  it("swallows repeat on destructive keys and ignores oversized keys", () => {
    expect(resolveApprovalTriageShortcut("a", "browse", { repeat: true })).toEqual({ action: "swallow" });
    expect(resolveApprovalTriageShortcut("2", "browse", { repeat: true })).toEqual({ action: "swallow" });
    expect(resolveApprovalTriageShortcut("", "browse")).toEqual({ action: "ignore" });
    expect(resolveApprovalTriageShortcut("x".repeat(20), "browse")).toEqual({ action: "ignore" });
  });
});

describe("WebSocket & helper backoff and catch-up guards", () => {
  it("computes exact exponential WS reconnect delays capped at 10s", () => {
    expect(computeExponentialBackoffMs(0, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(1000);
    expect(computeExponentialBackoffMs(1, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(1000);
    expect(computeExponentialBackoffMs(2, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(2000);
    expect(computeExponentialBackoffMs(3, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(4000);
    expect(computeExponentialBackoffMs(4, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(8000);
    expect(computeExponentialBackoffMs(5, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(10000);
    expect(computeExponentialBackoffMs(10_000, { baseMs: WS_RECONNECT_BASE_MS, maxMs: WS_RECONNECT_MAX_MS })).toBe(10000);
  });

  it("guards NaN, negative, and Infinity attempts", () => {
    expect(computeExponentialBackoffMs(Number.NaN, { baseMs: 1000, maxMs: 10000 })).toBe(1000);
    expect(computeExponentialBackoffMs(-5, { baseMs: 1000, maxMs: 10000 })).toBe(1000);
    expect(computeExponentialBackoffMs(Number.POSITIVE_INFINITY, { baseMs: 1000, maxMs: 10000 })).toBe(1000);
  });

  it("keeps bounded jitter strictly within [baseMs, maxMs]", () => {
    expect(computeBoundedJitteredDelayMs(1, { baseMs: 1000, maxMs: 10000, jitterRatio: 0.25, jitterSample: 0 })).toBe(1000);
    expect(computeBoundedJitteredDelayMs(1, { baseMs: 1000, maxMs: 10000, jitterRatio: 0.25, jitterSample: 1 })).toBe(1250);
    expect(computeBoundedJitteredDelayMs(10, { baseMs: 1000, maxMs: 10000, jitterRatio: 0.5, jitterSample: 1 })).toBe(10000);
    expect(computeBoundedJitteredDelayMs(2, { baseMs: 1000, maxMs: 10000, jitterRatio: 5, jitterSample: 5 })).toBe(4000);
  });

  it("computes local helper probe delays cleanly", () => {
    expect(computeHelperProbeDelayMs("running", 0)).toBe(HELPER_RUNNING_INTERVAL_MS);
    expect(computeHelperProbeDelayMs("running", 10)).toBe(HELPER_RUNNING_INTERVAL_MS);
    expect(computeHelperProbeDelayMs("not_running", 1)).toBe(HELPER_RETRY_BASE_MS);
    expect(computeHelperProbeDelayMs("not_running", 2)).toBe(6_000);
    expect(computeHelperProbeDelayMs("not_running", 3)).toBe(12_000);
    expect(computeHelperProbeDelayMs("not_running", 4)).toBe(24_000);
    expect(computeHelperProbeDelayMs("not_running", 5)).toBe(HELPER_RETRY_MAX_MS);
    expect(computeHelperProbeDelayMs(null, Number.NaN)).toBe(HELPER_RETRY_BASE_MS);
  });

  it("stops reconnect only on auth close code 4001 or non-finite codes", () => {
    expect(shouldReconnectAfterCloseCode(4001)).toBe(false);
    expect(shouldReconnectAfterCloseCode(Number.NaN)).toBe(false);
    expect(shouldReconnectAfterCloseCode(1006)).toBe(true);
    expect(shouldReconnectAfterCloseCode(1000)).toBe(true);
    expect(shouldReconnectAfterCloseCode(1011)).toBe(true);
  });

  it("validates catch-up cursor strictly monotonic safe integers", () => {
    expect(isSafeCatchUpCursor(5, 4)).toBe(true);
    expect(isSafeCatchUpCursor(4, 4)).toBe(false);
    expect(isSafeCatchUpCursor(3, 4)).toBe(false);
    expect(isSafeCatchUpCursor("5", 4)).toBe(false);
    expect(isSafeCatchUpCursor(4.5, 4)).toBe(false);
    expect(isSafeCatchUpCursor(Number.MAX_SAFE_INTEGER + 1, 0)).toBe(false);
  });

  it("computes gap overlap timestamp ignoring invalid entries", () => {
    expect(computeGapOverlapTimestampIso([])).toBeNull();
    expect(computeGapOverlapTimestampIso([Number.NaN, Number.POSITIVE_INFINITY])).toBeNull();
    expect(computeGapOverlapTimestampIso([1_000, 5_000, Number.NaN], 1)).toBe(new Date(4_999).toISOString());
    expect(computeGapOverlapTimestampIso([0], 10)).toBe(new Date(0).toISOString());
  });

  it("validates socket payload objects strictly", () => {
    expect(isSafeSocketPayloadObject({})).toBe(true);
    expect(isSafeSocketPayloadObject({ type: "task_update" })).toBe(true);
    expect(isSafeSocketPayloadObject(null)).toBe(false);
    expect(isSafeSocketPayloadObject([])).toBe(false);
    expect(isSafeSocketPayloadObject("json")).toBe(false);
    expect(isSafeSocketPayloadObject(123)).toBe(false);
  });
});

describe("room preferences & redirect safety helpers", () => {
  it("sanitizes timestamps safely", () => {
    expect(sanitizePrefTimestamp(0)).toBe(0);
    expect(sanitizePrefTimestamp(NOW)).toBe(NOW);
    expect(sanitizePrefTimestamp(-1)).toBeNull();
    expect(sanitizePrefTimestamp(1.5)).toBeNull();
    expect(sanitizePrefTimestamp(Number.NaN)).toBeNull();
    expect(sanitizePrefTimestamp("1000")).toBeNull();
    expect(sanitizePrefTimestamp(null)).toBeNull();
  });

  it("sanitizes preference IDs rejecting control chars and forbidden keys", () => {
    expect(sanitizePrefId("  msg-1  ")).toBe("msg-1");
    expect(sanitizePrefId("")).toBeNull();
    expect(sanitizePrefId("   ")).toBeNull();
    expect(sanitizePrefId("a\u0000b")).toBeNull();
    expect(sanitizePrefId("__proto__")).toBeNull();
    expect(sanitizePrefId("constructor")).toBeNull();
    expect(sanitizePrefId("x".repeat(161))).toBeNull();
    expect(sanitizePrefId(123)).toBeNull();
  });

  it("checks quiet window expiration accurately", () => {
    expect(isQuietWindowActive(NOW + 1000, NOW)).toBe(true);
    expect(isQuietWindowActive(NOW, NOW)).toBe(false);
    expect(isQuietWindowActive(NOW - 1000, NOW)).toBe(false);
    expect(isQuietWindowActive(null, NOW)).toBe(false);
    expect(isQuietWindowActive(Number.NaN, NOW)).toBe(false);
  });

  it("counts unique valid unread IDs", () => {
    expect(computeUnreadIdCount(["m1", "m1", " ", "__proto__", "m2"])).toBe(2);
    expect(computeUnreadIdCount(new Set(["m1", "m2"]))).toBe(2);
    expect(computeUnreadIdCount([])).toBe(0);
  });

  it("parses stored shortcut toggle flag safely", () => {
    expect(sanitizeStoredShortcutFlag("1")).toBe(false);
    expect(sanitizeStoredShortcutFlag("0")).toBe(true);
    expect(sanitizeStoredShortcutFlag(null)).toBe(true);
    expect(sanitizeStoredShortcutFlag(undefined)).toBe(true);
    expect(sanitizeStoredShortcutFlag("garbage")).toBe(true);
  });

  it("blocks unsafe room redirect IDs", () => {
    expect(isSafeRoomRedirectId("room-abc-123")).toBe(true);
    expect(isSafeRoomRedirectId("../admin")).toBe(false);
    expect(isSafeRoomRedirectId("a/b")).toBe(false);
    expect(isSafeRoomRedirectId("a\\b")).toBe(false);
    expect(isSafeRoomRedirectId("__proto__")).toBe(false);
    expect(isSafeRoomRedirectId("")).toBe(false);
    expect(isSafeRoomRedirectId("a\nb")).toBe(false);
    expect(isSafeRoomRedirectId(null)).toBe(false);
  });
});

describe("plain-language setup, helper wait, onboarding & shared-room helpers", () => {
  it("computes new passphrase progress and remaining chars", () => {
    expect(computeSetupPassphraseProgress("", true)).toMatchObject({
      ready: false,
      currentLength: 0,
      requiredLength: SETUP_PASSPHRASE_MIN_LENGTH,
      remainingChars: 10,
      percent: 0,
    });
    expect(computeSetupPassphraseProgress("123456", true)).toMatchObject({
      ready: false,
      currentLength: 6,
      remainingChars: 4,
      percent: 60,
      hint: "还差 4 个字符即可保存。",
    });
    expect(computeSetupPassphraseProgress("1234567890", true)).toMatchObject({
      ready: true,
      currentLength: 10,
      remainingChars: 0,
      percent: 100,
    });
  });

  it("computes existing device unlock progress", () => {
    expect(computeSetupPassphraseProgress("", false).ready).toBe(false);
    expect(computeSetupPassphraseProgress("x", false)).toMatchObject({
      ready: true,
      percent: 100,
      hint: "已输入口令，可以解锁进入。",
    });
  });

  it("classifies setup stage states cleanly", () => {
    expect(classifySetupStageStates([{ state: "idle" }, { state: "idle" }, { state: "idle" }])).toMatchObject({
      activeIndex: -1,
      completedCount: 0,
      failedCount: 0,
      allDone: false,
      hasError: false,
      summaryLabel: "准备就绪",
    });
    expect(classifySetupStageStates([{ state: "done" }, { state: "running" }, { state: "idle" }])).toMatchObject({
      activeIndex: 1,
      completedCount: 1,
      summaryLabel: "正在进行第 2 / 3 步",
    });
    expect(classifySetupStageStates([{ state: "done" }, { state: "failed" }, { state: "idle" }])).toMatchObject({
      hasError: true,
      failedCount: 1,
      summaryLabel: "有一步未完成，请检查后重试",
    });
    expect(classifySetupStageStates([{ state: "done" }, { state: "done" }])).toMatchObject({
      allDone: true,
      summaryLabel: "全部完成，正在进入房间",
    });
  });

  it("formats helper wait status calmly across probing, waiting, and slow phases", () => {
    expect(computeHelperWaitStatus(0).tone).toBe("probing");
    expect(computeHelperWaitStatus(-10).clampedSeconds).toBe(0);
    expect(computeHelperWaitStatus(Number.NaN).tone).toBe("probing");
    expect(computeHelperWaitStatus(12)).toMatchObject({
      tone: "waiting",
      label: "已等待 12 秒，仍在检测",
      clampedSeconds: 12,
    });
    expect(computeHelperWaitStatus(40)).toMatchObject({
      tone: "slow",
      label: "已等待 40 秒，还没连上",
      clampedSeconds: 40,
    });
  });

  it("builds shared room summary copy without engineering jargon", () => {
    expect(buildSharedRoomSummaryCopy(false, "", 5)).toBe("当前展示 5 条公开工作记录；登录后即可参与协作。");
    expect(buildSharedRoomSummaryCopy(true, "", 5)).toBe("端到端加密分享预览 · 登录后可开启或加入自己的房间。");
    expect(buildSharedRoomSummaryCopy(false, "err", 5)).toBe("端到端加密分享预览 · 登录后可开启或加入自己的房间。");
    expect(buildSharedRoomSummaryCopy(false, "", 0)).toBe("端到端加密分享预览 · 登录后可开启或加入自己的房间。");
    expect(buildSharedRoomSummaryCopy(false, "", Number.NaN)).toBe("端到端加密分享预览 · 登录后可开启或加入自己的房间。");
  });

  it("computes onboarding progress accurately", () => {
    expect(computeAgentOnboardingProgress([])).toMatchObject({ completed: 0, total: 0, percent: 0, currentIndex: -1 });
    expect(computeAgentOnboardingProgress([
      { state: "done" },
      { state: "current" },
      { state: "upcoming" },
    ])).toEqual({
      completed: 1,
      total: 3,
      currentIndex: 1,
      percent: 33,
      label: "已完成 1 / 3 步",
    });
    expect(computeAgentOnboardingProgress([
      { state: "done" },
      { state: "done" },
      { state: "done" },
    ])).toEqual({
      completed: 3,
      total: 3,
      currentIndex: -1,
      percent: 100,
      label: "3 步已完成，可以进房协作",
    });
  });
});

describe("additional edge cases for Wave 209C domain invariants", () => {
  it("sortApprovalsByPriority keeps multiple expired items oldest-first", () => {
    const out = sortApprovalsByPriority([
      { id: "e2", roomId: "r1", kind: "human", createdAt: "2026-12-19T00:00:00Z", expiresAt: new Date(NOW - 500).toISOString() },
      { id: "e1", roomId: "r1", kind: "agent", createdAt: "2026-12-18T00:00:00Z", expiresAt: new Date(NOW - 100).toISOString() },
    ], NOW);
    expect(out.map((x) => x.id)).toEqual(["e1", "e2"]);
  });

  it("dedupeBatchApprovalItems preserves original order of first occurrence", () => {
    const res = dedupeBatchApprovalItems([{ id: "c" }, { id: "a" }, { id: "c" }, { id: "b" }, { id: "a" }], new Set());
    expect(res.fresh.map((x) => x.id)).toEqual(["c", "a", "b"]);
    expect(res.skippedDuplicates).toBe(2);
  });

  it("computeNextTriageItemId handles single-element arrays", () => {
    expect(computeNextTriageItemId(["only"], "only", 1)).toBe("only");
    expect(computeNextTriageItemId(["only"], "only", -1)).toBe("only");
    expect(computeNextTriageItemId(["only"], null, 1)).toBe("only");
  });

  it("computeNextActionableItemId handles single-element arrays", () => {
    expect(computeNextActionableItemId(["only"], "only", new Set())).toBe("only");
    expect(computeNextActionableItemId(["only"], "only", new Set(["only"]))).toBe("only");
  });

  it("resolveApprovalTriageShortcut ignores Space when no current item", () => {
    expect(resolveApprovalTriageShortcut(" ", "browse", { spaceAllowed: true, hasCurrentItem: false })).toEqual({
      action: "ignore",
    });
  });

  it("resolveApprovalTriageShortcut supports uppercase J/K/A/R", () => {
    expect(resolveApprovalTriageShortcut("J", "browse")).toEqual({ action: "move", delta: 1 });
    expect(resolveApprovalTriageShortcut("K", "browse")).toEqual({ action: "move", delta: -1 });
    expect(resolveApprovalTriageShortcut("A", "browse")).toEqual({ action: "approve" });
    expect(resolveApprovalTriageShortcut("R", "browse")).toEqual({ action: "request-reject" });
  });

  it("computeBoundedJitteredDelayMs handles NaN jitterSample and ratio", () => {
    expect(computeBoundedJitteredDelayMs(2, {
      baseMs: 1000,
      maxMs: 10000,
      jitterRatio: Number.NaN,
      jitterSample: Number.NaN,
    })).toBe(2000);
  });

  it("computeExponentialBackoffMs handles inverted maxMs < baseMs", () => {
    expect(computeExponentialBackoffMs(3, { baseMs: 5000, maxMs: 1000 })).toBe(5000);
  });

  it("classifySetupStageStates handles empty stage list", () => {
    expect(classifySetupStageStates([])).toEqual({
      activeIndex: -1,
      completedCount: 0,
      failedCount: 0,
      total: 0,
      allDone: false,
      hasError: false,
      summaryLabel: "准备就绪",
    });
  });

  it("computeSetupPassphraseProgress clamps percent at 100 for long passwords", () => {
    expect(computeSetupPassphraseProgress("a".repeat(64), true)).toMatchObject({
      ready: true,
      remainingChars: 0,
      percent: 100,
    });
  });

  it("sanitizePrefId respects custom maxLength", () => {
    expect(sanitizePrefId("12345", 5)).toBe("12345");
    expect(sanitizePrefId("123456", 5)).toBeNull();
  });

  it("isSafeRoomRedirectId accepts unicode room IDs without separators", () => {
    expect(isSafeRoomRedirectId("room_2026-12")).toBe(true);
    expect(isSafeRoomRedirectId("房间-01")).toBe(true);
  });

  it("deriveApprovalUndoProgress guards zero and negative windowMs", () => {
    expect(deriveApprovalUndoProgress(0, 1000, 0).remainingMs).toBe(4000);
    expect(deriveApprovalUndoProgress(0, 1000, -500).remainingMs).toBe(4000);
  });

  it("computeAgentOnboardingProgress uses dynamic total in completion copy", () => {
    expect(computeAgentOnboardingProgress([{ state: "done" }, { state: "done" }]).label).toBe("2 步已完成，可以进房协作");
  });

  it("computeHelperProbeDelayMs caps non-running error states cleanly", () => {
    expect(computeHelperProbeDelayMs("unreachable", 0)).toBe(HELPER_RETRY_BASE_MS);
    expect(computeHelperProbeDelayMs("unreachable", -3)).toBe(HELPER_RETRY_BASE_MS);
    expect(computeHelperProbeDelayMs("unreachable", 100)).toBe(HELPER_RETRY_MAX_MS);
  });

  it("computeGapOverlapTimestampIso handles negative overlapMs safely", () => {
    expect(computeGapOverlapTimestampIso([10_000], -50)).toBe(new Date(10_000).toISOString());
  });

  it("formatApprovalProgressAnnouncement omits blank filterLabel", () => {
    expect(formatApprovalProgressAnnouncement(0, 2, "   ")).toBe("第 1 / 2 条");
  });

  it("pruneSelectedApprovalIds handles empty selected set", () => {
    const empty = new Set<string>();
    expect(pruneSelectedApprovalIds(empty, new Set(["a"]))).toBe(empty);
  });

  it("toggleRoomBatchSelection handles empty room list", () => {
    const s = toggleRoomBatchSelection(new Set(["a"]), []);
    expect([...s]).toEqual(["a"]);
  });

  it("groupEntriesByBatchId handles empty list", () => {
    expect(groupEntriesByBatchId([]).size).toBe(0);
  });

  it("isWithinGSequenceWindow rejects zero or negative windowMs", () => {
    expect(isWithinGSequenceWindow(1000, 1000, 0)).toBe(false);
    expect(isWithinGSequenceWindow(1000, 1000, -10)).toBe(false);
  });

  it("isQuietWindowActive rejects non-finite nowMs", () => {
    expect(isQuietWindowActive(NOW + 1000, Number.NaN)).toBe(false);
  });

  it("shouldSuppressGlobalShortcut allows normal keypress with all flags false", () => {
    expect(shouldSuppressGlobalShortcut({
      defaultPrevented: false,
      isComposing: false,
      keyCode: 74,
      metaKey: false,
      ctrlKey: false,
      altKey: false,
      isEditable: false,
      hasOpenModal: false,
      isInteractiveTarget: false,
    }).suppress).toBe(false);
  });

  it("classifyApprovalExpiry returns exact remainingMs for future dates", () => {
    const badge = classifyApprovalExpiry(new Date(NOW + 2 * 3_600_000).toISOString(), NOW);
    expect(badge?.remainingMs).toBe(2 * 3_600_000);
  });
});

// Additional granular invariant tests across all Wave 209C helpers
describe("Wave 209C granular contract coverage", () => {
  it("FORBIDDEN_OBJECT_KEYS excludes empty string and normal words", () => {
    expect(FORBIDDEN_OBJECT_KEYS.has("")).toBe(false);
    expect(FORBIDDEN_OBJECT_KEYS.has("approval")).toBe(false);
  });

  it("safeRecordHas rejects symbols coerced or standard prototype chains", () => {
    expect(safeRecordHas({}, "hasOwnProperty")).toBe(false);
    expect(safeRecordHas({}, "valueOf")).toBe(false);
    expect(safeRecordHas({}, "prototype")).toBe(false);
  });

  it("classifyApprovalExpiry treats negative epoch dates as expired", () => {
    expect(classifyApprovalExpiry("1969-12-31T23:59:59Z", NOW)?.tone).toBe("expired");
  });

  it("classifyApprovalExpiry treats 23h59m as soon", () => {
    expect(classifyApprovalExpiry(new Date(NOW + 23 * 3_600_000 + 59 * 60_000).toISOString(), NOW)?.tone).toBe("soon");
  });

  it("classifyApprovalExpiry treats 6d23h as calm 7 days", () => {
    const badge = classifyApprovalExpiry(new Date(NOW + 6 * 86_400_000 + 23 * 3_600_000).toISOString(), NOW);
    expect(badge).toMatchObject({ tone: "calm", text: "7 天后到期" });
  });

  it("sortApprovalsByPriority orders soon before calm even if calm is older", () => {
    const sorted = sortApprovalsByPriority([
      { id: "calm-old", roomId: "r", kind: "human", createdAt: "2026-01-01T00:00:00Z", expiresAt: new Date(NOW + 5 * 86_400_000).toISOString() },
      { id: "soon-new", roomId: "r", kind: "human", createdAt: "2026-12-21T07:59:00Z", expiresAt: new Date(NOW + 60_000).toISOString() },
    ], NOW);
    expect(sorted.map((i) => i.id)).toEqual(["soon-new", "calm-old"]);
  });

  it("sortApprovalsByPriority handles mixed agent and human identically by expiry", () => {
    const sorted = sortApprovalsByPriority([
      { id: "h", roomId: "r", kind: "human", createdAt: "2026-12-20T00:00:00Z", expiresAt: null },
      { id: "a", roomId: "r", kind: "agent", createdAt: "2026-12-19T00:00:00Z", expiresAt: null },
    ], NOW);
    expect(sorted.map((i) => i.id)).toEqual(["a", "h"]);
  });

  it("dedupeBatchApprovalItems skips prototype key from plain object even if not own property", () => {
    const queued = Object.create({ inherited: true }) as Record<string, unknown>;
    const res = dedupeBatchApprovalItems([{ id: "inherited" }, { id: "real" }], queued);
    expect(res.fresh.map((i) => i.id)).toEqual(["inherited", "real"]);
  });

  it("computeNextTriageItemId truncates fractional deltas", () => {
    expect(computeNextTriageItemId(["a", "b", "c"], "a", 1.9)).toBe("b");
    expect(computeNextTriageItemId(["a", "b", "c"], "b", -1.9)).toBe("a");
  });

  it("computeNextActionableItemId wraps to earlier unqueued items", () => {
    expect(computeNextActionableItemId(["a", "b", "c", "d"], "c", new Set(["d", "b"]))).toBe("a");
  });

  it("summarizeApprovalQueue ignores queued items when counting selected", () => {
    const items: ApprovalRankableItem[] = [{ id: "1", roomId: "r1", kind: "human", createdAt: null }];
    const s = summarizeApprovalQueue(items, new Set(["1"]), new Set(["1"]), NOW);
    expect(s.selected).toBe(0);
    expect(s.actionable).toBe(0);
  });

  it("summarizeApprovalQueue counts unique rooms accurately across duplicate rooms", () => {
    const items: ApprovalRankableItem[] = [
      { id: "1", roomId: "r1", kind: "human", createdAt: null },
      { id: "2", roomId: "r1", kind: "human", createdAt: null },
      { id: "3", roomId: "r1", kind: "agent", createdAt: null },
    ];
    expect(summarizeApprovalQueue(items, new Set(), new Set(), NOW).uniqueRooms).toBe(1);
  });

  it("formatApprovalProgressAnnouncement never outputs NaN or Infinity", () => {
    for (const [idx, tot] of [[Number.NaN, Number.NaN], [Infinity, 3], [-Infinity, 3], [0, -5]] as const) {
      const msg = formatApprovalProgressAnnouncement(idx, tot);
      expect(msg).not.toMatch(/NaN|Infinity/u);
    }
  });

  it("groupEntriesByBatchId preserves insertion order inside each batch", () => {
    const map = groupEntriesByBatchId([
      { batchId: "b", id: "first" },
      { batchId: "b", id: "second" },
      { batchId: "b", id: "third" },
    ]);
    expect(map.get("b")?.map((e) => e.id)).toEqual(["first", "second", "third"]);
  });

  it("groupEntriesByBatchId skips valueOf and toString", () => {
    const map = groupEntriesByBatchId([{ batchId: "valueOf", id: "1" }, { batchId: "toString", id: "2" }]);
    expect(map.size).toBe(0);
  });

  it("pruneSelectedApprovalIds produces empty set when no overlap exists", () => {
    const out = pruneSelectedApprovalIds(new Set(["x", "y"]), new Set(["a", "b"]));
    expect(out.size).toBe(0);
  });

  it("toggleRoomBatchSelection keeps unrelated room selections intact", () => {
    const base = new Set(["other-1", "other-2", "r1-a"]);
    const afterSelect = toggleRoomBatchSelection(base, ["r1-a", "r1-b"]);
    expect(afterSelect.has("other-1")).toBe(true);
    expect(afterSelect.has("other-2")).toBe(true);
    expect(afterSelect.has("r1-a")).toBe(true);
    expect(afterSelect.has("r1-b")).toBe(true);
  });

  it("deriveApprovalUndoProgress handles Infinity nowMs", () => {
    expect(deriveApprovalUndoProgress(1000, Number.POSITIVE_INFINITY, 5000).expired).toBe(true);
  });

  it("shouldSuppressGlobalShortcut prioritizes IME over modifier", () => {
    expect(shouldSuppressGlobalShortcut({ isComposing: true, ctrlKey: true }).reason).toBe("ime-composing");
  });

  it("shouldSuppressGlobalShortcut prioritizes editable over modal", () => {
    expect(shouldSuppressGlobalShortcut({ isEditable: true, hasOpenModal: true }).reason).toBe("editable-target");
  });

  it("isWithinGSequenceWindow returns false for negative elapsed time", () => {
    expect(isWithinGSequenceWindow(5000, 4999, 800)).toBe(false);
  });

  it("resolveGSequenceTarget returns null for multi-char strings", () => {
    expect(resolveGSequenceTarget("hp")).toBeNull();
    expect(resolveGSequenceTarget("gh")).toBeNull();
  });

  it("shouldIgnoreShortcutRepeat allows arrow keys and Escape when held", () => {
    expect(shouldIgnoreShortcutRepeat("ArrowDown", true)).toBe(false);
    expect(shouldIgnoreShortcutRepeat("ArrowUp", true)).toBe(false);
    expect(shouldIgnoreShortcutRepeat("Escape", true)).toBe(false);
  });

  it("resolveApprovalTriageShortcut ignores Space in confirm-reject mode", () => {
    expect(resolveApprovalTriageShortcut(" ", "confirm-reject", { spaceAllowed: true, hasCurrentItem: true })).toEqual({
      action: "ignore",
    });
  });

  it("resolveApprovalTriageShortcut ignores unrelated keys in both modes", () => {
    expect(resolveApprovalTriageShortcut("z", "browse")).toEqual({ action: "ignore" });
    expect(resolveApprovalTriageShortcut("z", "confirm-reject")).toEqual({ action: "ignore" });
  });

  it("computeExponentialBackoffMs handles custom factor 3", () => {
    expect(computeExponentialBackoffMs(1, { baseMs: 500, maxMs: 10000, factor: 3 })).toBe(500);
    expect(computeExponentialBackoffMs(2, { baseMs: 500, maxMs: 10000, factor: 3 })).toBe(1500);
    expect(computeExponentialBackoffMs(3, { baseMs: 500, maxMs: 10000, factor: 3 })).toBe(4500);
    expect(computeExponentialBackoffMs(4, { baseMs: 500, maxMs: 10000, factor: 3 })).toBe(10000);
  });

  it("computeExponentialBackoffMs falls back to factor 2 for factor <= 1", () => {
    expect(computeExponentialBackoffMs(2, { baseMs: 1000, maxMs: 10000, factor: 1 })).toBe(2000);
    expect(computeExponentialBackoffMs(2, { baseMs: 1000, maxMs: 10000, factor: 0.5 })).toBe(2000);
  });

  it("computeBoundedJitteredDelayMs handles zero jitterRatio", () => {
    expect(computeBoundedJitteredDelayMs(3, { baseMs: 1000, maxMs: 10000, jitterRatio: 0, jitterSample: 1 })).toBe(4000);
  });

  it("computeHelperProbeDelayMs treats unknown state with exponential retry", () => {
    expect(computeHelperProbeDelayMs("unknown", 2)).toBe(6000);
  });

  it("shouldReconnectAfterCloseCode returns false for Infinity", () => {
    expect(shouldReconnectAfterCloseCode(Number.POSITIVE_INFINITY)).toBe(false);
    expect(shouldReconnectAfterCloseCode(Number.NEGATIVE_INFINITY)).toBe(false);
  });

  it("isSafeCatchUpCursor rejects negative and unsafe currentCursor", () => {
    expect(isSafeCatchUpCursor(1, Number.NaN)).toBe(false);
    expect(isSafeCatchUpCursor(0, 0)).toBe(false);
    expect(isSafeCatchUpCursor(1, 0)).toBe(true);
  });

  it("computeGapOverlapTimestampIso handles single valid timestamp", () => {
    expect(computeGapOverlapTimestampIso([1_700_000_000_000], 1)).toBe(new Date(1_699_999_999_999).toISOString());
  });

  it("isSafeSocketPayloadObject rejects booleans and undefined", () => {
    expect(isSafeSocketPayloadObject(true)).toBe(false);
    expect(isSafeSocketPayloadObject(false)).toBe(false);
    expect(isSafeSocketPayloadObject(undefined)).toBe(false);
  });

  it("sanitizePrefTimestamp rejects MAX_SAFE_INTEGER + 1 and Infinity", () => {
    expect(sanitizePrefTimestamp(Number.MAX_SAFE_INTEGER + 1)).toBeNull();
    expect(sanitizePrefTimestamp(Number.POSITIVE_INFINITY)).toBeNull();
  });

  it("sanitizePrefId rejects DEL character 0x7f", () => {
    expect(sanitizePrefId("abc\u007fdef")).toBeNull();
  });

  it("computeUnreadIdCount deduplicates whitespace-padded duplicates", () => {
    expect(computeUnreadIdCount([" id-1 ", "id-1", "id-2"])).toBe(2);
  });

  it("sanitizeStoredShortcutFlag treats whitespace ' 1' as enabled", () => {
    expect(sanitizeStoredShortcutFlag(" 1")).toBe(true);
  });

  it("isSafeRoomRedirectId rejects double dots and trailing slash", () => {
    expect(isSafeRoomRedirectId("room..1")).toBe(false);
    expect(isSafeRoomRedirectId("room/")).toBe(false);
    expect(isSafeRoomRedirectId("x".repeat(161))).toBe(false);
  });

  it("computeSetupPassphraseProgress handles custom minLength", () => {
    const p = computeSetupPassphraseProgress("1234", true, 8);
    expect(p.remainingChars).toBe(4);
    expect(p.percent).toBe(50);
  });

  it("classifySetupStageStates reports partial completion with idle remainder", () => {
    const s = classifySetupStageStates([{ state: "done" }, { state: "idle" }]);
    expect(s.summaryLabel).toBe("已完成 1 / 2 步");
  });

  it("computeHelperWaitStatus handles exact boundary at 5s and 25s", () => {
    expect(computeHelperWaitStatus(4).tone).toBe("probing");
    expect(computeHelperWaitStatus(5).tone).toBe("waiting");
    expect(computeHelperWaitStatus(24).tone).toBe("waiting");
    expect(computeHelperWaitStatus(25).tone).toBe("slow");
  });

  it("buildSharedRoomSummaryCopy truncates fractional message counts", () => {
    expect(buildSharedRoomSummaryCopy(false, "", 3.9)).toBe("当前展示 3 条公开工作记录；登录后即可参与协作。");
  });

  it("computeAgentOnboardingProgress handles all upcoming steps", () => {
    expect(computeAgentOnboardingProgress([{ state: "upcoming" }, { state: "upcoming" }])).toEqual({
      completed: 0,
      total: 2,
      currentIndex: -1,
      percent: 0,
      label: "已完成 0 / 2 步",
    });
  });

  it("plain-language copy outputs contain zero banned engineering terms", () => {
    const samples = [
      computeSetupPassphraseProgress("", true).hint,
      computeSetupPassphraseProgress("abc", true).hint,
      computeSetupPassphraseProgress("1234567890", true).hint,
      computeHelperWaitStatus(2).label,
      computeHelperWaitStatus(12).label,
      computeHelperWaitStatus(30).label,
      buildSharedRoomSummaryCopy(false, "", 2),
      classifySetupStageStates([{ state: "failed" }]).summaryLabel,
    ];
    for (const line of samples) {
      expect(line).not.toMatch(/XMTP|MLS|JSON-RPC|OAuth|MCP|WebSocket|智能体/u);
    }
  });
});
