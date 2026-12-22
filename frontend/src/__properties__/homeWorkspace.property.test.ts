import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { AttentionItemVm } from "../lib/domain/attentionQueue";
import {
  BANNED_HOME_JARGON,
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
  HOME_WORKSPACE_FILTERS,
  type HomeWorkspaceFilter,
} from "../lib/domain/homeWorkspace";
import { HOME_STATUS_LABELS, homePlainStatusRank, type HomePlainStatusKind, type HomeRoomStatusVm } from "../components/home/plainStatus";
import type { Room } from "../types/chat";
import { isoDate, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const statusKindArb = fc.constantFrom<HomePlainStatusKind>("decide", "review", "working", "idle");
const filterArb = fc.constantFrom<HomeWorkspaceFilter>(...HOME_WORKSPACE_FILTERS);

const roomArb = fc.record({
  id: fc.stringMatching(/^[a-z0-9-]{1,12}$/),
  name: fc.string({ minLength: 1, maxLength: 24 }),
  description: fc.string({ maxLength: 32 }),
  created_by: fc.constantFrom("me", "alice", "bob"),
  created_at: isoDate(),
}).map((row): Room => ({ ...row, transport: "xmtp", xmtp_group_id: `g-${row.id}` }));

const uniqueRoomsArb = fc.uniqueArray(roomArb, {
  selector: (room) => room.id,
  maxLength: 24,
});

const attentionItemArb: fc.Arbitrary<AttentionItemVm> = fc.oneof(
  fc.record({
    id: fc.stringMatching(/^approval:[a-z0-9]{1,6}$/),
    redemptionId: fc.stringMatching(/^red-[a-z0-9]{1,4}$/),
    roomId: fc.stringMatching(/^r[0-9]{1,2}$/),
    createdAt: fc.option(isoDate(), { nil: null }),
  }).map((row): AttentionItemVm => ({
    ...row,
    kind: "approval",
    roomName: "协作房间",
    title: "有人想加入",
    priority: 0,
    href: `/rooms/${row.roomId}`,
    primaryLabel: "去拍板",
  })),
  fc.record({
    id: fc.stringMatching(/^blocked:[a-z0-9]{1,6}$/),
    roomId: fc.stringMatching(/^r[0-9]{1,2}$/),
    createdAt: fc.option(isoDate(), { nil: null }),
  }).map((row): AttentionItemVm => ({
    ...row,
    kind: "blocked",
    roomName: "协作房间",
    title: "助手停下来了",
    priority: 1,
    href: `/rooms/${row.roomId}`,
    primaryLabel: "看看",
  })),
  fc.record({
    id: fc.stringMatching(/^review:[a-z0-9]{1,6}$/),
    roomId: fc.stringMatching(/^r[0-9]{1,2}$/),
    createdAt: fc.option(isoDate(), { nil: null }),
  }).map((row): AttentionItemVm => ({
    ...row,
    kind: "needsReview",
    roomName: "协作房间",
    title: "有成果待验收",
    priority: 2,
    href: `/rooms/${row.roomId}`,
    primaryLabel: "去验收",
  })),
);

function buildStatusMap(
  rooms: readonly Room[],
  kinds: readonly HomePlainStatusKind[],
): Map<string, HomeRoomStatusVm> {
  const map = new Map<string, HomeRoomStatusVm>();
  rooms.forEach((room, index) => {
    const kind = kinds[index % Math.max(1, kinds.length)] ?? "idle";
    map.set(room.id, {
      roomId: room.id,
      kind,
      sourceKind: kind,
      label: HOME_STATUS_LABELS[kind],
      count: kind === "idle" ? 0 : 1 + (index % 4),
    });
  });
  return map;
}

describe("homeWorkspace properties", () => {
  it("dedupeAttentionItems is idempotent and yields unique ids and approval redemptionIds", () => {
    fc.assert(
      fc.property(fc.array(attentionItemArb, { maxLength: 30 }), (items) => {
        const once = dedupeAttentionItems(items);
        const twice = dedupeAttentionItems(once);
        expect(twice).toEqual(once);
        expect(new Set(once.map((item) => item.id)).size).toBe(once.length);
        const redemptions = once
          .filter((item): item is Extract<AttentionItemVm, { kind: "approval" }> => item.kind === "approval")
          .map((item) => item.redemptionId);
        expect(new Set(redemptions).size).toBe(redemptions.length);
        expect(once.length).toBeLessThanOrEqual(items.length);
      }),
      { seed: propertySeed(19101), numRuns: PROPERTY_RUNS },
    );
  });

  it("partitionHomeRooms is disjoint, exhaustive, and preserves input relative order", () => {
    fc.assert(
      fc.property(
        uniqueRoomsArb,
        fc.array(statusKindArb, { minLength: 1, maxLength: 24 }),
        fc.array(fc.boolean(), { maxLength: 24 }),
        (rooms, kinds, flags) => {
          const statusByRoomId = buildStatusMap(rooms, kinds);
          const activeAttentionRoomIds = new Set(
            rooms.filter((_, index) => flags[index % Math.max(1, flags.length)]).map((room) => room.id),
          );
          const buckets = partitionHomeRooms(rooms, { statusByRoomId, activeAttentionRoomIds });
          const allIds = [...buckets.attention, ...buckets.working, ...buckets.steady].map((room) => room.id);
          expect(allIds.length).toBe(rooms.length);
          expect(new Set(allIds).size).toBe(rooms.length);

          const indexById = new Map(rooms.map((room, index) => [room.id, index]));
          for (const list of [buckets.attention, buckets.working, buckets.steady]) {
            const positions = list.map((room) => indexById.get(room.id) ?? -1);
            for (let i = 1; i < positions.length; i += 1) {
              expect(positions[i]).toBeGreaterThan(positions[i - 1]);
            }
          }
          for (const room of buckets.attention) {
            expect(classifyRoomBucket(statusByRoomId.get(room.id), activeAttentionRoomIds.has(room.id))).toBe("attention");
          }
        },
      ),
      { seed: propertySeed(19102), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortHomeRooms produces a non-decreasing urgency order without mutating input", () => {
    fc.assert(
      fc.property(
        uniqueRoomsArb,
        fc.array(statusKindArb, { minLength: 1, maxLength: 24 }),
        fc.array(fc.option(isoDate(), { nil: "invalid-date" }), { maxLength: 24 }),
        (rooms, kinds, activityDates) => {
          const snapshot = rooms.map((room) => room.id);
          const statusByRoomId = buildStatusMap(rooms, kinds);
          const activityAtByRoomId = new Map(
            rooms.map((room, index) => [
              room.id,
              activityDates.length > 0 ? activityDates[index % activityDates.length] : room.created_at,
            ]),
          );
          const sorted = sortHomeRooms(rooms, { statusByRoomId, activityAtByRoomId });
          expect(rooms.map((room) => room.id)).toEqual(snapshot);
          expect(sorted.length).toBe(rooms.length);
          expect(sortHomeRooms(sorted, { statusByRoomId, activityAtByRoomId }).map((r) => r.id))
            .toEqual(sorted.map((r) => r.id));

          for (let i = 1; i < sorted.length; i += 1) {
            const prevRank = homePlainStatusRank(statusByRoomId.get(sorted[i - 1].id)?.kind ?? "idle");
            const currRank = homePlainStatusRank(statusByRoomId.get(sorted[i].id)?.kind ?? "idle");
            expect(currRank).toBeGreaterThanOrEqual(prevRank);
            if (currRank === prevRank) {
              const prevMs = safeTimestampMs(activityAtByRoomId.get(sorted[i - 1].id) ?? sorted[i - 1].created_at);
              const currMs = safeTimestampMs(activityAtByRoomId.get(sorted[i].id) ?? sorted[i].created_at);
              expect(prevMs).toBeGreaterThanOrEqual(currMs);
            }
          }
        },
      ),
      { seed: propertySeed(19103), numRuns: PROPERTY_RUNS },
    );
  });

  it("countHomeFilterRooms always matches matchesHomeFilter for every primary filter", () => {
    fc.assert(
      fc.property(
        uniqueRoomsArb,
        fc.array(statusKindArb, { minLength: 1, maxLength: 24 }),
        fc.array(fc.boolean(), { maxLength: 24 }),
        fc.array(fc.boolean(), { maxLength: 24 }),
        (rooms, kinds, attnFlags, mentionFlags) => {
          const statusByRoomId = buildStatusMap(rooms, kinds);
          const activeAttentionRoomIds = new Set(
            rooms.filter((_, i) => attnFlags[i % Math.max(1, attnFlags.length)]).map((r) => r.id),
          );
          const mentionRoomIds = new Set(
            rooms.filter((_, i) => mentionFlags[i % Math.max(1, mentionFlags.length)]).map((r) => r.id),
          );
          const unreadRoomIds = new Set<string>();
          const counts = countHomeFilterRooms(rooms, { statusByRoomId, activeAttentionRoomIds, mentionRoomIds });

          for (const filter of ["all", "pending", "working", "review", "mentions"] as const) {
            const matched = rooms.filter((room) => matchesHomeFilter(room, {
              filter,
              currentUserId: "me",
              status: statusByRoomId.get(room.id),
              activeAttentionRoomIds,
              unreadRoomIds,
              mentionRoomIds,
            }));
            expect(counts[filter]).toBe(matched.length);
          }

          const options = buildHomeFilterOptions(counts);
          expect(options[0].value).toBe("all");
          expect(options[0].count).toBe(rooms.length);
          expect(options.some((option) => option.value === "mentions")).toBe(counts.mentions > 0);
        },
      ),
      { seed: propertySeed(19104), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeHomeWorkspace conserves totalActive and always emits plain-language headlines", () => {
    fc.assert(
      fc.property(
        uniqueRoomsArb,
        fc.array(statusKindArb, { minLength: 1, maxLength: 24 }),
        fc.array(attentionItemArb, { maxLength: 20 }),
        fc.integer({ min: -10, max: 50 }),
        (rooms, kinds, items, archivedCount) => {
          const statusByRoomId = buildStatusMap(rooms, kinds);
          const summary = summarizeHomeWorkspace({
            rooms,
            statusByRoomId,
            activeAttentionItems: items,
            archivedCount,
          });
          expect(summary.totalActive).toBe(rooms.length);
          expect(summary.decideRooms + summary.reviewRooms + summary.workingRooms + summary.idleRooms).toBe(rooms.length);
          expect(summary.archivedCount).toBe(Math.max(0, archivedCount));
          const deduped = dedupeAttentionItems(items);
          expect(summary.waitingItems + summary.reviewItems).toBe(deduped.length);
          expect(summary.isAllClear).toBe(deduped.length === 0);
          expect(isPlainHomeCopy(summary.headline)).toBe(true);
        },
      ),
      { seed: propertySeed(19105), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeSidebarRooms conserves counts across arbitrary statuses and unread values", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({
          status: statusKindArb,
          pinned: fc.boolean(),
          unread: fc.integer({ min: -5, max: 200 }),
        }), { maxLength: 30 }),
        (rows) => {
          const summary = summarizeSidebarRooms(rows);
          expect(summary.totalRooms).toBe(rows.length);
          expect(summary.attentionTotal).toBe(summary.decideCount + summary.reviewCount);
          expect(summary.attentionTotal + summary.workingCount).toBeLessThanOrEqual(rows.length);
          expect(summary.pinnedCount).toBe(rows.filter((row) => row.pinned).length);
          expect(summary.unreadCount).toBe(rows.reduce((sum, row) => sum + Math.max(0, row.unread), 0));
        },
      ),
      { seed: propertySeed(19106), numRuns: PROPERTY_RUNS },
    );
  });

  it("homeEmptyStateCopy and bucket metadata always stay jargon-free and actionable", () => {
    fc.assert(
      fc.property(filterArb, fc.boolean(), (filter, hasSearch) => {
        const copy = homeEmptyStateCopy(filter, hasSearch);
        expect(isPlainHomeCopy(copy.title)).toBe(true);
        expect(isPlainHomeCopy(copy.description)).toBe(true);
        expect(copy.showClearFilter || copy.showCreateRoom).toBe(true);
      }),
      { seed: propertySeed(19107), numRuns: PROPERTY_RUNS },
    );

    for (const bucket of ["attention", "working", "steady"] as const) {
      const meta = homeBucketMeta(bucket);
      expect(isPlainHomeCopy(meta.title)).toBe(true);
      expect(isPlainHomeCopy(meta.hint)).toBe(true);
    }
  });

  it("formatCompactCount and formatRoomStatusBadge respect caps and non-negativity", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -50, max: 500 }),
        fc.integer({ min: 1, max: 120 }),
        statusKindArb,
        (count, cap, kind) => {
          const formatted = formatCompactCount(count, cap);
          if (count <= 0) expect(formatted).toBe("0");
          else if (count > cap) expect(formatted).toBe(`${cap}+`);
          else expect(formatted).toBe(String(count));

          const badge = formatRoomStatusBadge({
            roomId: "r1",
            kind,
            sourceKind: kind,
            label: HOME_STATUS_LABELS[kind],
            count: Math.max(0, count),
          });
          expect(isPlainHomeCopy(badge)).toBe(true);
          if (kind === "idle" || count <= 1) {
            expect(badge).toBe(HOME_STATUS_LABELS[kind]);
          }
        },
      ),
      { seed: propertySeed(19108), numRuns: PROPERTY_RUNS },
    );
  });

  it("isPlainHomeCopy rejects every banned engineering jargon term", () => {
    fc.assert(
      fc.property(fc.constantFrom(...BANNED_HOME_JARGON), (term) => {
        expect(isPlainHomeCopy(`测试 ${term} 文案`)).toBe(false);
        expect(isPlainHomeCopy(`测试 ${term.toLowerCase()} 文案`)).toBe(false);
      }),
      { seed: propertySeed(19109), numRuns: PROPERTY_RUNS },
    );
  });

  it("safeTimestampMs never returns NaN for arbitrary strings", () => {
    fc.assert(
      fc.property(fc.option(fc.string({ maxLength: 40 }), { nil: null }), (value) => {
        const ms = safeTimestampMs(value);
        expect(Number.isNaN(ms)).toBe(false);
        expect(Number.isFinite(ms)).toBe(true);
      }),
      { seed: propertySeed(19110), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortHomeRooms breaks equal rank and equal timestamp ties strictly by ascending room id", () => {
    fc.assert(
      fc.property(uniqueRoomsArb, (rooms) => {
        const fixedTime = "2026-12-19T12:00:00Z";
        const normalized = rooms.map((room) => ({ ...room, created_at: fixedTime }));
        const sorted = sortHomeRooms(normalized, {
          statusByRoomId: new Map(),
          activityAtByRoomId: new Map(normalized.map((room) => [room.id, fixedTime])),
        });
        for (let i = 1; i < sorted.length; i += 1) {
          expect(sorted[i - 1].id.localeCompare(sorted[i].id)).toBeLessThanOrEqual(0);
        }
      }),
      { seed: propertySeed(19111), numRuns: PROPERTY_RUNS },
    );
  });

  it("dedupeAttentionItems keeps the first occurrence order of surviving ids", () => {
    fc.assert(
      fc.property(fc.array(attentionItemArb, { maxLength: 25 }), (items) => {
        const deduped = dedupeAttentionItems(items);
        const firstIndexes = deduped.map((entry) => items.findIndex((item) => item.id === entry.id));
        for (let i = 1; i < firstIndexes.length; i += 1) {
          expect(firstIndexes[i]).toBeGreaterThan(firstIndexes[i - 1]);
        }
      }),
      { seed: propertySeed(19112), numRuns: PROPERTY_RUNS },
    );
  });

  it("homeEmptyStateCopy always prefers search empty state when hasSearch is true", () => {
    fc.assert(
      fc.property(filterArb, (filter) => {
        const copy = homeEmptyStateCopy(filter, true);
        expect(copy.title).toBe("没有找到匹配的房间");
        expect(copy.showClearFilter).toBe(true);
        expect(copy.showCreateRoom).toBe(false);
      }),
      { seed: propertySeed(19113), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeHomeWorkspace keeps attentionRooms bounded by totalActive", () => {
    fc.assert(
      fc.property(
        uniqueRoomsArb,
        fc.array(statusKindArb, { minLength: 1, maxLength: 24 }),
        fc.array(attentionItemArb, { maxLength: 20 }),
        (rooms, kinds, items) => {
          const statusByRoomId = buildStatusMap(rooms, kinds);
          const summary = summarizeHomeWorkspace({
            rooms,
            statusByRoomId,
            activeAttentionItems: items,
          });
          expect(summary.attentionRooms).toBeGreaterThanOrEqual(0);
          expect(summary.attentionRooms).toBeLessThanOrEqual(summary.totalActive);
        },
      ),
      { seed: propertySeed(19114), numRuns: PROPERTY_RUNS },
    );
  });

  it("matchesHomeFilter all always accepts every room regardless of status or ownership", () => {
    fc.assert(
      fc.property(roomArb, statusKindArb, fc.boolean(), (room, kind, flag) => {
        const accepted = matchesHomeFilter(room, {
          filter: "all",
          currentUserId: flag ? room.created_by : null,
          status: { kind },
          activeAttentionRoomIds: flag ? new Set([room.id]) : new Set(),
          unreadRoomIds: flag ? new Set([room.id]) : new Set(),
          mentionRoomIds: flag ? new Set([room.id]) : new Set(),
        });
        expect(accepted).toBe(true);
      }),
      { seed: propertySeed(19115), numRuns: PROPERTY_RUNS },
    );
  });
});
