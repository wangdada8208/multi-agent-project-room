import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  bindRoomChecklistEvent,
  materializeRoomChecklistItems,
  mergeRoomChecklistEvents,
  parseRoomChecklistEventEnvelope,
  serializeRoomChecklistEvent,
  upsertRoomChecklistEvent,
  type RoomChecklistEvent,
} from "./roomChecklist";

function event(overrides: Partial<RoomChecklistEvent>): RoomChecklistEvent {
  return {
    v: 1,
    kind: "room-checklist-item",
    roomId: "room-1",
    eventId: "event-1",
    itemId: "item-1",
    sourceMessageId: "message-1",
    title: "核对上线",
    assignee: "小助手",
    status: "open",
    actor: "0xabc",
    version: 1,
    createdAt: "2026-12-01T00:00:00.000Z",
    updatedAt: "2026-12-01T00:00:00.000Z",
    deleted: false,
    ...overrides,
  };
}

function materializeEvents(events: readonly RoomChecklistEvent[]): Map<string, RoomChecklistEvent> {
  return mergeRoomChecklistEvents(events);
}

describe("shared room checklist events", () => {
  it("serializes only the closed wire envelope and parses it back", () => {
    const wire = event({ status: "review", version: 3 });
    expect(parseRoomChecklistEventEnvelope(serializeRoomChecklistEvent(wire))).toEqual(wire);
    expect(parseRoomChecklistEventEnvelope("ordinary chat")).toBeNull();
  });

  it("is idempotent, order independent, and keeps the highest version", () => {
    const older = event({ eventId: "a", status: "open", version: 2, updatedAt: "2026-12-01T00:00:00.000Z" });
    const newer = event({ eventId: "b", status: "done", version: 3, updatedAt: "2026-12-01T00:00:00.000Z" });
    for (const events of [[older, newer, newer], [newer, older], [older, newer]] as const) {
      const winners = mergeRoomChecklistEvents(events);
      expect(winners.get("item-1")).toEqual(newer);
      expect(materializeRoomChecklistItems(winners)[0]?.status).toBe("done");
    }
  });

  it("keeps deletion tombstones until a strictly newer update resurrects the item", () => {
    const deleted = event({ eventId: "z", version: 4, deleted: true });
    const stale = event({ eventId: "a", version: 3, status: "done" });
    let merged = mergeRoomChecklistEvents([deleted, stale]);
    expect(materializeRoomChecklistItems(merged)).toEqual([]);
    const resurrected = event({ eventId: "y", version: 5, status: "review", deleted: false });
    merged = mergeRoomChecklistEvents([deleted, resurrected]);
    expect(materializeRoomChecklistItems(merged)[0]?.status).toBe("needs_review");
  });

  it("converges to the same winner for arbitrary event order and duplication", () => {
    const eventArb = fc.record({
      itemId: fc.constantFrom("a", "b", "c"),
      version: fc.integer({ min: 1, max: 8 }),
      status: fc.constantFrom("open", "review", "done"),
      deleted: fc.boolean(),
      eventSuffix: fc.integer({ min: 0, max: 20 }),
    }).map((entry) => event({
      itemId: entry.itemId,
      version: entry.version,
      status: entry.status,
      deleted: entry.deleted,
      eventId: `event-${entry.eventSuffix}-${entry.itemId}-${entry.version}-${entry.status}-${entry.deleted}`,
      updatedAt: new Date(Date.UTC(2026, 11, 1, 0, entry.eventSuffix)).toISOString(),
    }));
    fc.assert(fc.property(fc.array(eventArb, { minLength: 1, maxLength: 16 }), (events) => {
      const reversed = [...events].reverse();
      const duplicated = [...events, ...events];
      const ordered = (input: readonly RoomChecklistEvent[]) => [...materializeEvents(input).entries()].sort(([left], [right]) => left.localeCompare(right));
      const first = ordered(events);
      expect(ordered(reversed)).toEqual(first);
      expect(ordered(duplicated)).toEqual(first);
    }));
  });


  it("binds attribution to authenticated senders and rejects wrong rooms or physical groups", () => {
    const wireId = fc.stringMatching(/^[A-Za-z0-9_-]{1,24}$/u);
    fc.assert(fc.property(
      wireId, wireId, wireId, wireId, wireId, fc.boolean(), fc.boolean(),
      (sender, expectedRoom, otherRoom, expectedGroup, otherGroup, sameRoom, sameGroup) => {
        const eventRoom = sameRoom ? expectedRoom : otherRoom;
        const physicalGroup = sameGroup ? expectedGroup : otherGroup;
        const forged = event({ roomId: eventRoom, actor: "forged-self-reported-actor" });
        const bound = bindRoomChecklistEvent(forged, {
          physicalGroupId: physicalGroup,
          senderInboxId: sender,
        }, { roomId: expectedRoom, xmtpGroupId: expectedGroup });
        if (eventRoom === expectedRoom && physicalGroup === expectedGroup) {
          expect(bound?.actor).toBe(sender);
          expect(bound?.actor).not.toBe("forged-self-reported-actor");
        } else {
          expect(bound).toBeNull();
        }
      },
    ));
  });

  it("rejects missing or whitespace sender metadata even when room and group match", () => {
    const forged = event({ actor: "forged-self-reported-actor" });
    for (const senderInboxId of ["", "   ", "inbox with spaces"]) {
      expect(bindRoomChecklistEvent(forged, {
        physicalGroupId: "group-1",
        senderInboxId,
      }, { roomId: "room-1", xmtpGroupId: "group-1" })).toBeNull();
    }
  });

  it("ties deterministically instead of depending on arrival order", () => {
    const left = event({ eventId: "event-a", status: "open", version: 7 });
    const right = event({ eventId: "event-b", status: "done", version: 7 });
    const first = upsertRoomChecklistEvent(new Map(), left).winners;
    const second = upsertRoomChecklistEvent(first, right).winners;
    const reverseFirst = upsertRoomChecklistEvent(new Map(), right).winners;
    const reverseSecond = upsertRoomChecklistEvent(reverseFirst, left).winners;
    expect(second.get("item-1")).toEqual(reverseSecond.get("item-1"));
  });
});
