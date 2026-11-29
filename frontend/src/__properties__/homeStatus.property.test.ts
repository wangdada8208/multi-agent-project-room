import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { HubActivityFeed } from "../lib/activityApi";
import { summarizeHomeStatus } from "../lib/domain/homeStatus";
import type { HubSeatView } from "../lib/localHelper";
import type { ActivityItem } from "../hubContracts.generated";
import type { Room } from "../types/chat";
import { isoDate, PROPERTY_RUNS, propertySeed, printableUnicodeText } from "./propertyTestUtils";

const NOW = Date.parse("2026-11-30T12:00:00.000Z");
const ACTIVE_WINDOW_MS = 24 * 60 * 60 * 1000;

const roomArb = fc.record({
  id: printableUnicodeText(1, 16),
  name: printableUnicodeText(1, 30),
  description: printableUnicodeText(0, 40),
  created_at: isoDate(),
}) as fc.Arbitrary<Room>;

const seatArb = fc.record({
  seat_id: printableUnicodeText(1, 12),
  room_id: fc.constant("room-1"),
  agent_user_id: printableUnicodeText(1, 12),
  agent_display_name: printableUnicodeText(1, 16),
  owner_user_id: fc.constant("owner-1"),
  kind: fc.constantFrom("claude-code", "codex", "gemini-cli", "cli-agent", "openai-compatible", "webhook", "http-model", "cloud-agent") as fc.Arbitrary<HubSeatView["kind"]>,
  trust_tier: fc.constantFrom("local-cli", "cloud-api", "custom-webhook") as fc.Arbitrary<NonNullable<HubSeatView["trust_tier"]>>,
  xmtp_address: printableUnicodeText(1, 16),
  group_status: fc.constantFrom("pending", "added", "removed") as fc.Arbitrary<HubSeatView["group_status"]>,
  source: fc.constantFrom("helper", "invite") as fc.Arbitrary<NonNullable<HubSeatView["source"]>>,
  paused_at: fc.oneof(fc.constant(null), isoDate()),
}) as fc.Arbitrary<HubSeatView>;

const activityItemArb = fc.record({
  id: printableUnicodeText(1, 12),
  source: fc.constant("activity"),
  actor_kind: fc.constant("agent"),
  actor_id: printableUnicodeText(1, 12),
  kind: fc.constant("action_finished"),
  status: fc.constantFrom("failed", "uncertain", "ok", "running"),
  created_at: isoDate(),
});

const workSummaryArb = fc.oneof(
  fc.constant(undefined),
  fc.record({
    working: fc.integer({ min: 0, max: 8 }),
    blocked: fc.integer({ min: 0, max: 8 }),
    needsReview: fc.integer({ min: 0, max: 8 }),
  }),
);

const scenarioArb = fc.integer({ min: 0, max: 4 }).chain((roomCount) => fc.record({
  rooms: fc.array(roomArb, { minLength: roomCount, maxLength: roomCount }).map((rooms) => rooms.map((room, index) => ({
    ...room,
    id: `${room.id}-${index}`,
  }))),
  seats: fc.array(fc.array(seatArb, { minLength: 0, maxLength: 4 }), { minLength: roomCount, maxLength: roomCount }),
  activities: fc.array(fc.array(activityItemArb, { minLength: 0, maxLength: 4 }), { minLength: roomCount, maxLength: roomCount }),
  pendingApprovals: fc.integer({ min: 0, max: 8 }),
  workSummary: workSummaryArb,
}));

function feed(roomId: string, items: ActivityItem[]): HubActivityFeed {
  return { room_id: roomId, items, checkpoints: [], count: items.length };
}

describe("home attention and work-state aggregation properties", () => {
  it("arbitrary rooms, seats, issues, approvals, and four-state work counts satisfy exact aggregation invariants", () => {
    fc.assert(
      fc.property(scenarioArb, ({ rooms, seats, activities, pendingApprovals, workSummary }) => {
        const seatsByRoom = new Map(rooms.map((room, index) => [room.id, seats[index] ?? []]));
        const activityByRoom = new Map(rooms.map((room, index) => [room.id, feed(room.id, activities[index] ?? [])]));
        const summary = summarizeHomeStatus({
          rooms,
          seatsByRoom,
          activityByRoom,
          pendingApprovals,
          workStateSummary: workSummary,
          nowMs: NOW,
        });

        let assistantCount = 0;
        let activeAssistantCount = 0;
        let pendingAssistantCount = 0;
        let pausedAssistantCount = 0;
        let issueEventCount = 0;
        let activeRooms = 0;
        let firstAttentionRoomId: string | null = null;

        rooms.forEach((room, index) => {
          const items = activities[index] ?? [];
          const latestAt = items[0]?.created_at ?? room.created_at;
          const latestMs = Date.parse(latestAt);
          if (Number.isFinite(latestMs) && NOW - latestMs <= ACTIVE_WINDOW_MS) activeRooms += 1;

          const roomIssues = items.filter((item) => item.status === "failed" || item.status === "uncertain").length;
          issueEventCount += roomIssues;
          let roomNeedsAttention = roomIssues > 0;
          for (const seat of seats[index] ?? []) {
            if (seat.group_status === "removed") continue;
            assistantCount += 1;
            if (seat.paused_at) {
              pausedAssistantCount += 1;
              roomNeedsAttention = true;
            } else if (seat.group_status === "added") {
              activeAssistantCount += 1;
            } else if (seat.group_status === "pending") {
              pendingAssistantCount += 1;
            }
          }
          if (!firstAttentionRoomId && roomNeedsAttention) firstAttentionRoomId = room.id;
        });

        const working = workSummary?.working ?? 0;
        const blocked = workSummary?.blocked ?? 0;
        const needsReview = workSummary?.needsReview ?? 0;
        const waitingCount = pendingApprovals + pausedAssistantCount + issueEventCount + blocked + needsReview;

        expect(summary.totalRooms).toBe(rooms.length);
        expect(summary.activeRooms).toBe(activeRooms);
        expect(summary.assistantCount).toBe(assistantCount);
        expect(summary.activeAssistantCount).toBe(activeAssistantCount);
        expect(summary.pendingAssistantCount).toBe(pendingAssistantCount);
        expect(summary.pausedAssistantCount).toBe(pausedAssistantCount);
        expect(summary.issueEventCount).toBe(issueEventCount);
        expect(summary.workingAssistantCount).toBe(working);
        expect(summary.blockedAssistantCount).toBe(blocked);
        expect(summary.needsReviewCount).toBe(needsReview);
        expect(summary.pendingApprovals).toBe(pendingApprovals);
        expect(summary.waitingCount).toBe(waitingCount);
        expect(summary.firstAttentionRoomId).toBe(firstAttentionRoomId);

        for (const count of [
          summary.totalRooms,
          summary.activeRooms,
          summary.assistantCount,
          summary.activeAssistantCount,
          summary.pendingAssistantCount,
          summary.pausedAssistantCount,
          summary.workingAssistantCount,
          summary.blockedAssistantCount,
          summary.needsReviewCount,
          summary.pendingApprovals,
          summary.issueEventCount,
          summary.waitingCount,
        ]) {
          expect(Number.isInteger(count)).toBe(true);
          expect(count).toBeGreaterThanOrEqual(0);
        }
        expect(summary.activeRooms).toBeLessThanOrEqual(summary.totalRooms);
        expect(summary.activeAssistantCount + summary.pendingAssistantCount + summary.pausedAssistantCount)
          .toBeLessThanOrEqual(summary.assistantCount);
        if (summary.waitingCount === 0) expect(summary.waitingDetail).toBe("现在没有等你处理的事");
      }),
      { seed: propertySeed(41), numRuns: PROPERTY_RUNS },
    );
  });
});
