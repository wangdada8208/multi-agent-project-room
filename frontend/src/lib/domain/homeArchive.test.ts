import { describe, expect, it } from "vitest";
import { partitionRoomsByDone, withRoomDone } from "./homeArchive";

describe("homeArchive", () => {
  it("partitions rooms into active and archived without losing order", () => {
    const rooms = [{ id: "a" }, { id: "b" }, { id: "c" }];
    const { activeRooms, archivedRooms } = partitionRoomsByDone(rooms, new Set(["b"]));
    expect(activeRooms.map((r) => r.id)).toEqual(["a", "c"]);
    expect(archivedRooms.map((r) => r.id)).toEqual(["b"]);
  });

  it("toggles done ids immutably", () => {
    const before = new Set(["a"]);
    expect([...withRoomDone(before, "b", true)]).toEqual(["a", "b"]);
    expect([...withRoomDone(before, "a", false)]).toEqual([]);
    expect([...before]).toEqual(["a"]);
  });
});
