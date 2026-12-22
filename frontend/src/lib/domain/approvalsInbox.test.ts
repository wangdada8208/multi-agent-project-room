import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { hasEngineeringJargon } from "./assistantsHub";
import {
  approvalRoomOptions,
  approvalsClearStateCopy,
  dedupeApprovalGroups,
  filterApprovalGroups,
  normalizeApprovalRoomFilter,
  type ApprovalInboxGroupLike,
  type ApprovalInboxItemLike,
} from "./approvalsInbox";

function item(id: string, roomId: string, kind: "human" | "agent" = "human"): ApprovalInboxItemLike {
  return { id, roomId, kind };
}

function group(id: string, name: string, items: ApprovalInboxItemLike[]): ApprovalInboxGroupLike {
  return { room: { id, name }, items };
}

describe("dedupeApprovalGroups", () => {
  it("collapses 3x duplicate items within the same room group", () => {
    const deduped = dedupeApprovalGroups([
      group("room-a", "产品讨论", [
        item("req-1", "room-a", "human"),
        item("req-1", "room-a", "human"),
        item("req-1", "room-a", "human"),
        item("req-2", "room-a", "agent"),
      ]),
    ]);
    expect(deduped).toHaveLength(1);
    expect(deduped[0].items.map((x) => x.id)).toEqual(["req-1", "req-2"]);
  });

  it("drops duplicates across repeated room groups and removes emptied groups", () => {
    const deduped = dedupeApprovalGroups([
      group("room-a", "产品讨论", [item("req-1", "room-a")]),
      group("room-a", "产品讨论", [item("req-1", "room-a")]),
      group("room-empty", "空房间", []),
    ]);
    expect(deduped).toHaveLength(1);
    expect(deduped[0].room.id).toBe("room-a");
    expect(deduped[0].items).toHaveLength(1);
  });

  it("keeps same item id distinct when belonging to different rooms", () => {
    const deduped = dedupeApprovalGroups([
      group("room-a", "产品讨论", [item("req-1", "room-a")]),
      group("room-b", "发布准备", [item("req-1", "room-b")]),
    ]);
    expect(deduped).toHaveLength(2);
  });

  it("is idempotent and eliminates duplicate (roomId, itemId) keys across fixed-seed inputs", () => {
    const roomArb = fc.constantFrom("r1", "r2", "r3");
    const idArb = fc.constantFrom("a", "b", "c", "d");
    const kindArb = fc.constantFrom<"human" | "agent">("human", "agent");
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            roomId: roomArb,
            items: fc.array(fc.record({ id: idArb, kind: kindArb }), { maxLength: 6 }),
          }),
          { maxLength: 6 },
        ),
        (rawGroups) => {
          const input = rawGroups.map((g) => group(g.roomId, g.roomId, g.items.map((x) => item(x.id, g.roomId, x.kind))));
          const once = dedupeApprovalGroups(input);
          const twice = dedupeApprovalGroups(once);
          expect(twice).toEqual(once);
          const keys = once.flatMap((g) => g.items.map((x) => `${g.room.id}:${x.id}`));
          expect(new Set(keys).size).toBe(keys.length);
          expect(once.every((g) => g.items.length > 0)).toBe(true);
        },
      ),
      { seed: 187_101, numRuns: 60 },
    );
  });
});

describe("approvalRoomOptions", () => {
  it("sorts room options by descending count and then zh-CN name", () => {
    const options = approvalRoomOptions([
      group("r-b", "设计评审", [item("1", "r-b")]),
      group("r-a", "产品讨论", [item("2", "r-a"), item("3", "r-a")]),
      group("r-c", "发布准备", [item("4", "r-c")]),
      group("r-empty", "空房", []),
    ]);
    expect(options).toEqual([
      { roomId: "r-a", roomName: "产品讨论", count: 2 },
      { roomId: "r-c", roomName: "发布准备", count: 1 },
      { roomId: "r-b", roomName: "设计评审", count: 1 },
    ]);
  });

  it("merges counts if the same room appears in multiple groups", () => {
    const options = approvalRoomOptions([
      group("r-a", "产品讨论", [item("1", "r-a")]),
      group("r-a", "产品讨论", [item("2", "r-a")]),
    ]);
    expect(options).toEqual([{ roomId: "r-a", roomName: "产品讨论", count: 2 }]);
  });
});

describe("normalizeApprovalRoomFilter", () => {
  it("resets stale room filters back to all", () => {
    const groups = [group("r-a", "产品讨论", [item("1", "r-a")])];
    expect(normalizeApprovalRoomFilter("all", groups)).toBe("all");
    expect(normalizeApprovalRoomFilter("r-a", groups)).toBe("r-a");
    expect(normalizeApprovalRoomFilter("r-removed", groups)).toBe("all");
  });
});

describe("filterApprovalGroups", () => {
  const sample = [
    group("r-a", "产品讨论", [item("1", "r-a", "human"), item("2", "r-a", "agent")]),
    group("r-b", "发布准备", [item("3", "r-b", "agent")]),
  ];

  it("returns everything when both filters are all", () => {
    expect(filterApprovalGroups(sample, { actorFilter: "all", roomFilter: "all" })).toEqual(sample);
  });

  it("filters by actor type while dropping empty rooms", () => {
    expect(filterApprovalGroups(sample, { actorFilter: "human", roomFilter: "all" })).toEqual([
      group("r-a", "产品讨论", [item("1", "r-a", "human")]),
    ]);
  });

  it("filters by room id", () => {
    expect(filterApprovalGroups(sample, { actorFilter: "all", roomFilter: "r-b" })).toEqual([
      group("r-b", "发布准备", [item("3", "r-b", "agent")]),
    ]);
  });

  it("composes actor and room filters and returns empty when nothing matches", () => {
    expect(filterApprovalGroups(sample, { actorFilter: "human", roomFilter: "r-b" })).toEqual([]);
  });

  it("satisfies exact membership invariants across fixed-seed filter combinations", () => {
    const actorArb = fc.constantFrom<"all" | "human" | "agent">("all", "human", "agent");
    const roomArb = fc.constantFrom("all", "r-a", "r-b", "r-missing");
    fc.assert(
      fc.property(actorArb, roomArb, (actorFilter, roomFilter) => {
        const result = filterApprovalGroups(sample, { actorFilter, roomFilter });
        expect(result.every((g) => g.items.length > 0)).toBe(true);
        const normalizedRoom = normalizeApprovalRoomFilter(roomFilter, sample);
        for (const g of result) {
          if (normalizedRoom !== "all") expect(g.room.id).toBe(normalizedRoom);
          for (const x of g.items) {
            if (actorFilter !== "all") expect(x.kind).toBe(actorFilter);
          }
        }
      }),
      { seed: 187_102, numRuns: 40 },
    );
  });
});

describe("approvalsClearStateCopy", () => {
  it("returns warm zero-inbox copy when nothing is pending", () => {
    const copy = approvalsClearStateCopy({ totalVisible: 0, actorFilter: "all", roomFilter: "all" });
    expect(copy.kind).toBe("zero-inbox");
    expect(copy.title).toBe("目前没有等你拍板的事项");
    expect(copy.description).toContain("全部清零");
    expect(copy.showResetFilter).toBe(false);
    expect(hasEngineeringJargon(copy.title)).toBe(false);
    expect(hasEngineeringJargon(copy.description)).toBe(false);
  });

  it("returns filtered-empty copy with reset CTA when items exist in other filters", () => {
    const byActor = approvalsClearStateCopy({ totalVisible: 3, actorFilter: "human", roomFilter: "all" });
    expect(byActor.kind).toBe("filtered-empty");
    expect(byActor.showResetFilter).toBe(true);

    const byRoom = approvalsClearStateCopy({ totalVisible: 3, actorFilter: "all", roomFilter: "room-b" });
    expect(byRoom.kind).toBe("filtered-empty");
    expect(byRoom.showResetFilter).toBe(true);
  });
});
