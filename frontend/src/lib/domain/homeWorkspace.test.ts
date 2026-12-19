import { describe, expect, it } from "vitest";
import type { AttentionItemVm } from "./attentionQueue";
import {
  buildHomeFilterOptions,
  classifyRoomBucket,
  countHomeFilterRooms,
  dedupeAttentionItems,
  formatCompactCount,
  formatRoomStatusBadge,
  homeBucketMeta,
  homeEmptyStateCopy,
  isPlainHomeCopy,
  matchesHomeFilter,
  partitionHomeRooms,
  safeTimestampMs,
  sortHomeRooms,
  summarizeHomeWorkspace,
  summarizeSidebarRooms,
  type HomeWorkspaceFilter,
} from "./homeWorkspace";
import type { HomeRoomStatusVm } from "../../components/home/plainStatus";
import type { Room } from "../../types/chat";

function makeRoom(id: string, overrides: Partial<Room> = {}): Room {
  return {
    id,
    name: `房间 ${id}`,
    description: "",
    created_by: "user-1",
    created_at: "2026-12-19T10:00:00Z",
    transport: "xmtp",
    xmtp_group_id: `group-${id}`,
    ...overrides,
  };
}

function makeStatus(roomId: string, kind: HomeRoomStatusVm["kind"], count = 1): HomeRoomStatusVm {
  const labels = {
    decide: "等你拍板",
    review: "已完成",
    working: "正在处理",
    idle: "空闲",
  } as const;
  return {
    roomId,
    kind,
    sourceKind: kind,
    label: labels[kind],
    count: kind === "idle" ? 0 : count,
  };
}

function makeApproval(id: string, redemptionId: string, roomId = "r1"): AttentionItemVm {
  return {
    id,
    kind: "approval",
    redemptionId,
    roomId,
    roomName: "产品房间",
    title: `成员想进入「产品房间」`,
    priority: 0,
    href: `/rooms/${roomId}`,
    primaryLabel: "去拍板",
    createdAt: "2026-12-19T10:00:00Z",
  };
}

function makeBlocked(id: string, roomId = "r1"): AttentionItemVm {
  return {
    id,
    kind: "blocked",
    roomId,
    roomName: "产品房间",
    title: "助手停下来了",
    priority: 1,
    href: `/rooms/${roomId}`,
    primaryLabel: "看看",
    createdAt: "2026-12-19T10:05:00Z",
  };
}

function makeReview(id: string, roomId = "r2"): AttentionItemVm {
  return {
    id,
    kind: "needsReview",
    roomId,
    roomName: "评审房间",
    title: "1 项等你验收",
    priority: 2,
    href: `/rooms/${roomId}`,
    primaryLabel: "去验收",
    createdAt: "2026-12-19T10:10:00Z",
  };
}

describe("homeWorkspace domain", () => {
  it("detects leaked engineering jargon with case-insensitive token boundaries", () => {
    expect(isPlainHomeCopy("目前没有等你处理的事。")).toBe(true);
    expect(isPlainHomeCopy("Rapid response room")).toBe(true);
    expect(isPlainHomeCopy("XMTP 群组还没同步")).toBe(false);
    expect(isPlainHomeCopy("调用 api 失败")).toBe(false);
    expect(isPlainHomeCopy("正在加载 wasm")).toBe(false);
    expect(isPlainHomeCopy("missing redemption_id")).toBe(false);
    expect(isPlainHomeCopy("")).toBe(true);
  });

  it("deduplicates attention items by id and approval redemptionId keeping the first occurrence", () => {
    const first = makeApproval("approval:1", "red-1", "r1");
    const duplicateById = makeApproval("approval:1", "red-other", "r1");
    const duplicateByRedemption = makeApproval("approval:1-copy", "red-1", "r1");
    const blocked = makeBlocked("blocked:s1", "r2");
    const blockedDup = makeBlocked("blocked:s1", "r2");
    const review = makeReview("review:r3", "r3");

    const out = dedupeAttentionItems([first, duplicateById, duplicateByRedemption, blocked, blockedDup, review]);
    expect(out).toEqual([first, blocked, review]);
  });

  it("classifies room buckets prioritizing active attention and decide/review over working and steady", () => {
    expect(classifyRoomBucket(undefined, false)).toBe("steady");
    expect(classifyRoomBucket(makeStatus("r1", "idle"), true)).toBe("attention");
    expect(classifyRoomBucket(makeStatus("r1", "decide"), false)).toBe("attention");
    expect(classifyRoomBucket(makeStatus("r1", "review"), false)).toBe("attention");
    expect(classifyRoomBucket(makeStatus("r1", "working"), false)).toBe("working");
    expect(classifyRoomBucket(makeStatus("r1", "working"), true)).toBe("attention");
    expect(classifyRoomBucket(makeStatus("r1", "idle"), false)).toBe("steady");
  });

  it("partitions rooms into disjoint ordered buckets", () => {
    const r1 = makeRoom("r1");
    const r2 = makeRoom("r2");
    const r3 = makeRoom("r3");
    const r4 = makeRoom("r4");
    const statusByRoomId = new Map([
      ["r1", makeStatus("r1", "idle")],
      ["r2", makeStatus("r2", "working")],
      ["r3", makeStatus("r3", "decide")],
      ["r4", makeStatus("r4", "review")],
    ]);
    const buckets = partitionHomeRooms([r1, r2, r3, r4], {
      statusByRoomId,
      activeAttentionRoomIds: new Set(["r3"]),
    });
    expect(buckets.attention.map((r) => r.id)).toEqual(["r3", "r4"]);
    expect(buckets.working.map((r) => r.id)).toEqual(["r2"]);
    expect(buckets.steady.map((r) => r.id)).toEqual(["r1"]);
  });

  it("matches every workspace filter accurately", () => {
    const owned = makeRoom("owned", { created_by: "me" });
    const other = makeRoom("other", { created_by: "someone" });
    const ctx = (overrides: Partial<Parameters<typeof matchesHomeFilter>[1]> = {}) => ({
      filter: "all" as HomeWorkspaceFilter,
      currentUserId: "me",
      activeAttentionRoomIds: new Set<string>(),
      unreadRoomIds: new Set<string>(),
      mentionRoomIds: new Set<string>(),
      ...overrides,
    });

    expect(matchesHomeFilter(owned, ctx({ filter: "all" }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "mine" }))).toBe(true);
    expect(matchesHomeFilter(other, ctx({ filter: "mine" }))).toBe(false);
    expect(matchesHomeFilter(owned, ctx({ filter: "mine", currentUserId: null }))).toBe(false);
    expect(matchesHomeFilter(owned, ctx({ filter: "pending", activeAttentionRoomIds: new Set(["owned"]) }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "pending", status: makeStatus("owned", "decide") }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "pending", status: makeStatus("owned", "working") }))).toBe(false);
    expect(matchesHomeFilter(owned, ctx({ filter: "working", status: makeStatus("owned", "working") }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "working", status: makeStatus("owned", "review") }))).toBe(false);
    expect(matchesHomeFilter(owned, ctx({ filter: "review", status: makeStatus("owned", "review") }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "new", unreadRoomIds: new Set(["owned"]) }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "new", activeAttentionRoomIds: new Set(["owned"]) }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "new" }))).toBe(false);
    expect(matchesHomeFilter(owned, ctx({ filter: "mentions", mentionRoomIds: new Set(["owned"]) }))).toBe(true);
    expect(matchesHomeFilter(owned, ctx({ filter: "mentions" }))).toBe(false);
  });

  it("parses timestamps safely without propagating NaN", () => {
    expect(safeTimestampMs(null)).toBe(0);
    expect(safeTimestampMs(undefined)).toBe(0);
    expect(safeTimestampMs("not-a-date")).toBe(0);
    expect(safeTimestampMs("2026-12-19T12:00:00Z")).toBe(Date.parse("2026-12-19T12:00:00Z"));
  });

  it("sorts rooms by status urgency, newest activity, and id without mutating input", () => {
    const a = makeRoom("b-idle", { created_at: "2026-12-19T09:00:00Z" });
    const b = makeRoom("a-idle", { created_at: "2026-12-19T09:00:00Z" });
    const c = makeRoom("working", { created_at: "2026-12-18T09:00:00Z" });
    const d = makeRoom("review", { created_at: "2026-12-17T09:00:00Z" });
    const e = makeRoom("decide-old", { created_at: "2026-12-16T09:00:00Z" });
    const f = makeRoom("decide-new", { created_at: "2026-12-19T12:00:00Z" });
    const input = [a, b, c, d, e, f];
    const statusByRoomId = new Map([
      [c.id, makeStatus(c.id, "working")],
      [d.id, makeStatus(d.id, "review")],
      [e.id, makeStatus(e.id, "decide")],
      [f.id, makeStatus(f.id, "decide")],
    ]);
    const sorted = sortHomeRooms(input, {
      statusByRoomId,
      activityAtByRoomId: new Map(),
    });
    expect(sorted.map((r) => r.id)).toEqual(["decide-new", "decide-old", "review", "working", "a-idle", "b-idle"]);
    expect(input.map((r) => r.id)).toEqual(["b-idle", "a-idle", "working", "review", "decide-old", "decide-new"]);
  });

  it("counts rooms per filter and hides mentions option when empty", () => {
    const rooms = [makeRoom("r1"), makeRoom("r2"), makeRoom("r3"), makeRoom("r4")];
    const counts = countHomeFilterRooms(rooms, {
      statusByRoomId: new Map([
        ["r1", makeStatus("r1", "decide")],
        ["r2", makeStatus("r2", "working")],
        ["r3", makeStatus("r3", "review")],
      ]),
      activeAttentionRoomIds: new Set(["r1", "r3"]),
      mentionRoomIds: new Set(["r2"]),
    });
    expect(counts).toEqual({ all: 4, pending: 2, working: 1, review: 1, mentions: 1 });
    expect(buildHomeFilterOptions({ ...counts, mentions: 0 }).map((o) => o.value)).toEqual([
      "all",
      "pending",
      "working",
      "review",
    ]);
    expect(buildHomeFilterOptions(counts).map((o) => o.label)).toEqual([
      "全部",
      "等你处理",
      "助手干活中",
      "刚完成",
      "只看@我的",
    ]);
  });

  it("summarizes workspace headline cleanly for attention, working, empty, and all-clear states", () => {
    const empty = summarizeHomeWorkspace({
      rooms: [],
      statusByRoomId: new Map(),
      activeAttentionItems: [],
    });
    expect(empty.isAllClear).toBe(true);
    expect(empty.headline).toContain("还没有房间");
    expect(isPlainHomeCopy(empty.headline)).toBe(true);

    const working = summarizeHomeWorkspace({
      rooms: [makeRoom("r1")],
      statusByRoomId: new Map([["r1", makeStatus("r1", "working")]]),
      activeAttentionItems: [],
      archivedCount: -2,
    });
    expect(working.workingRooms).toBe(1);
    expect(working.archivedCount).toBe(0);
    expect(working.headline).toContain("正在干活");

    const allClear = summarizeHomeWorkspace({
      rooms: [makeRoom("r1")],
      statusByRoomId: new Map([["r1", makeStatus("r1", "idle")]]),
      activeAttentionItems: [],
    });
    expect(allClear.headline).toBe("目前没有等你处理的事。");

    const busy = summarizeHomeWorkspace({
      rooms: [makeRoom("r1"), makeRoom("r2")],
      statusByRoomId: new Map([["r1", makeStatus("r1", "decide")]]),
      activeAttentionItems: [
        makeApproval("approval:1", "red-1", "r1"),
        makeApproval("approval:dup", "red-1", "r1"),
        makeReview("review:r2", "r2"),
      ],
    });
    expect(busy.isAllClear).toBe(false);
    expect(busy.waitingItems).toBe(1);
    expect(busy.reviewItems).toBe(1);
    expect(busy.headline).toBe("有 2 件事等你处理。");
  });

  it("summarizes sidebar rooms into outcome-oriented counts", () => {
    const summary = summarizeSidebarRooms([
      { status: "decide", pinned: true, unread: 3 },
      { status: "working", pinned: false, unread: 0 },
      { status: "review", pinned: true, unread: 2 },
      { status: "idle", pinned: false, unread: -1 },
    ]);
    expect(summary).toEqual({
      totalRooms: 4,
      decideCount: 1,
      reviewCount: 1,
      workingCount: 1,
      unreadCount: 5,
      pinnedCount: 2,
      attentionTotal: 2,
    });
  });

  it("provides plain-language empty states with recovery actions for every filter", () => {
    const filters: HomeWorkspaceFilter[] = ["all", "pending", "working", "review", "mine", "new", "mentions"];
    for (const filter of filters) {
      const copy = homeEmptyStateCopy(filter, false);
      expect(isPlainHomeCopy(copy.title)).toBe(true);
      expect(isPlainHomeCopy(copy.description)).toBe(true);
      expect(copy.showClearFilter || copy.showCreateRoom).toBe(true);
    }
    expect(homeEmptyStateCopy("working", true)).toMatchObject({
      title: "没有找到匹配的房间",
      showClearFilter: true,
      showCreateRoom: false,
    });
  });

  it("formats compact counts, room status badges, and bucket metadata", () => {
    expect(formatCompactCount(-3)).toBe("0");
    expect(formatCompactCount(42.9)).toBe("42");
    expect(formatCompactCount(120)).toBe("99+");
    expect(formatCompactCount(12, 9)).toBe("9+");

    expect(formatRoomStatusBadge(makeStatus("r1", "decide", 1))).toBe("等你拍板");
    expect(formatRoomStatusBadge(makeStatus("r1", "decide", 3))).toBe("等你拍板 3");
    expect(formatRoomStatusBadge(makeStatus("r1", "decide", 150))).toBe("等你拍板 99+");
    expect(formatRoomStatusBadge(makeStatus("r1", "idle", 5))).toBe("空闲");

    expect(homeBucketMeta("attention").title).toBe("需要你处理");
    expect(homeBucketMeta("working").title).toBe("正在干活");
    expect(homeBucketMeta("steady").title).toBe("全部房间");
  });

  it("handles empty room arrays cleanly across partition, sort, count, and sidebar summary", () => {
    const emptyStatus = new Map<string, HomeRoomStatusVm>();
    const emptySet = new Set<string>();
    expect(partitionHomeRooms([], { statusByRoomId: emptyStatus, activeAttentionRoomIds: emptySet })).toEqual({
      attention: [],
      working: [],
      steady: [],
    });
    expect(sortHomeRooms([], { statusByRoomId: emptyStatus, activityAtByRoomId: new Map() })).toEqual([]);
    expect(countHomeFilterRooms([], { statusByRoomId: emptyStatus, activeAttentionRoomIds: emptySet, mentionRoomIds: emptySet })).toEqual({
      all: 0,
      pending: 0,
      working: 0,
      review: 0,
      mentions: 0,
    });
    expect(summarizeSidebarRooms([])).toEqual({
      totalRooms: 0,
      decideCount: 0,
      reviewCount: 0,
      workingCount: 0,
      unreadCount: 0,
      pinnedCount: 0,
      attentionTotal: 0,
    });
  });

  it("preserves non-approval items with distinct ids even when sharing the same room", () => {
    const blocked1 = makeBlocked("blocked:a", "r1");
    const blocked2 = makeBlocked("blocked:b", "r1");
    const review1 = makeReview("review:r1", "r1");
    expect(dedupeAttentionItems([blocked1, blocked2, review1])).toEqual([blocked1, blocked2, review1]);
  });

  it("keeps rooms with active attention in the pending count even when status map says working", () => {
    const rooms = [makeRoom("r1")];
    const counts = countHomeFilterRooms(rooms, {
      statusByRoomId: new Map([["r1", makeStatus("r1", "working")]]),
      activeAttentionRoomIds: new Set(["r1"]),
      mentionRoomIds: new Set(),
    });
    expect(counts.pending).toBe(1);
    expect(counts.working).toBe(1);
  });

  it("breaks sort ties deterministically by room id when rank and activity timestamps match", () => {
    const rC = makeRoom("room-c", { created_at: "2026-12-19T12:00:00Z" });
    const rA = makeRoom("room-a", { created_at: "2026-12-19T12:00:00Z" });
    const rB = makeRoom("room-b", { created_at: "2026-12-19T12:00:00Z" });
    const sorted = sortHomeRooms([rC, rA, rB], {
      statusByRoomId: new Map(),
      activityAtByRoomId: new Map(),
    });
    expect(sorted.map((r) => r.id)).toEqual(["room-a", "room-b", "room-c"]);
  });

  it("prefers activityAtByRoomId over room.created_at when sorting rooms of equal urgency", () => {
    const olderCreatedNewerActive = makeRoom("old", { created_at: "2026-01-01T00:00:00Z" });
    const newerCreatedQuiet = makeRoom("new", { created_at: "2026-12-19T00:00:00Z" });
    const sorted = sortHomeRooms([newerCreatedQuiet, olderCreatedNewerActive], {
      statusByRoomId: new Map(),
      activityAtByRoomId: new Map([
        ["old", "2026-12-19T15:00:00Z"],
        ["new", "2026-12-19T10:00:00Z"],
      ]),
    });
    expect(sorted.map((r) => r.id)).toEqual(["old", "new"]);
  });

  it("treats invalid activity timestamps as older than valid timestamps", () => {
    const invalid = makeRoom("bad", { created_at: "2026-12-19T12:00:00Z" });
    const valid = makeRoom("good", { created_at: "2026-12-19T10:00:00Z" });
    const sorted = sortHomeRooms([invalid, valid], {
      statusByRoomId: new Map(),
      activityAtByRoomId: new Map([
        ["bad", "invalid-iso"],
        ["good", "2026-12-19T10:00:00Z"],
      ]),
    });
    expect(sorted.map((r) => r.id)).toEqual(["good", "bad"]);
  });

  it("includes mentions tab when includeMentions flag is forced even with zero count", () => {
    const options = buildHomeFilterOptions(
      { all: 2, pending: 0, working: 1, review: 0, mentions: 0 },
      { includeMentions: true },
    );
    expect(options.map((o) => o.value)).toContain("mentions");
  });

  it("ignores fractional unread counts and clamps negative unread counts in sidebar summary", () => {
    const summary = summarizeSidebarRooms([
      { status: "idle", pinned: false, unread: 3.9 },
      { status: "idle", pinned: false, unread: -4 },
      { status: "idle", pinned: false, unread: 0 },
    ]);
    expect(summary.unreadCount).toBe(3);
  });

  it("formats working and review room badges cleanly for singular and plural counts", () => {
    expect(formatRoomStatusBadge(makeStatus("r1", "working", 1))).toBe("正在处理");
    expect(formatRoomStatusBadge(makeStatus("r1", "working", 4))).toBe("正在处理 4");
    expect(formatRoomStatusBadge(makeStatus("r1", "review", 1))).toBe("已完成");
    expect(formatRoomStatusBadge(makeStatus("r1", "review", 2))).toBe("已完成 2");
  });

  it("caps compact count cleanly when cap is less than 1", () => {
    expect(formatCompactCount(5, 0)).toBe("1+");
    expect(formatCompactCount(1, 0)).toBe("1");
  });

  it("does not flag ordinary words that merely contain short jargon substrings", () => {
    expect(isPlainHomeCopy("capital letters")).toBe(true);
    expect(isPlainHomeCopy("therapeutic review")).toBe(true);
    expect(isPlainHomeCopy("jsondoc")).toBe(true);
  });

  it("truncates fractional archivedCount to non-negative integers in workspace summary", () => {
    const summary = summarizeHomeWorkspace({
      rooms: [makeRoom("r1")],
      statusByRoomId: new Map(),
      activeAttentionItems: [],
      archivedCount: 2.8,
    });
    expect(summary.archivedCount).toBe(2);
  });

  it("keeps review-only rooms counted under reviewRooms and attentionRooms without inflating waitingItems", () => {
    const summary = summarizeHomeWorkspace({
      rooms: [makeRoom("r1")],
      statusByRoomId: new Map([["r1", makeStatus("r1", "review")]]),
      activeAttentionItems: [makeReview("review:r1", "r1")],
    });
    expect(summary.reviewRooms).toBe(1);
    expect(summary.attentionRooms).toBe(1);
    expect(summary.waitingItems).toBe(0);
    expect(summary.reviewItems).toBe(1);
    expect(summary.headline).toBe("有 1 件事等你处理。");
  });

  it("keeps bucket metadata concise and jargon-free across all three buckets", () => {
    const buckets = ["attention", "working", "steady"] as const;
    for (const bucket of buckets) {
      const meta = homeBucketMeta(bucket);
      expect(meta.title.length).toBeGreaterThan(0);
      expect(meta.hint.length).toBeGreaterThan(0);
      expect(isPlainHomeCopy(meta.title)).toBe(true);
      expect(isPlainHomeCopy(meta.hint)).toBe(true);
    }
  });
});
