// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { readDoneRoomIds, writeRoomDone } from "./roomArchivePrefs";

const USER_ID = "user-archive-test";
const PLAIN_ROOM = { id: "room-plain-archive", transport: "plain" };

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  localStorage.clear();
});

describe("roomArchivePrefs", () => {
  it("round-trips the done marker through encrypted local prefs for a plain room", async () => {
    expect(await writeRoomDone(PLAIN_ROOM, USER_ID, true)).toBe(true);
    expect([...await readDoneRoomIds([PLAIN_ROOM], USER_ID)]).toEqual([PLAIN_ROOM.id]);

    expect(await writeRoomDone(PLAIN_ROOM, USER_ID, false)).toBe(true);
    expect([...await readDoneRoomIds([PLAIN_ROOM], USER_ID)]).toEqual([]);
  });

  it("stores no plaintext room marker that reveals the room id text", async () => {
    await writeRoomDone(PLAIN_ROOM, USER_ID, true);
    const stored = JSON.stringify(localStorage);
    // 密文可以含编号派生的键名结构，但不得出现明文 JSON 数组载荷。
    expect(stored).not.toContain("\"kind\":\"done\"");
    expect(stored).not.toContain("\"kind\": \"done\"");
  });

  it("refuses to write for an encrypted room while locked", async () => {
    const encrypted = { id: "room-encrypted-archive", transport: "xmtp" };
    expect(await writeRoomDone(encrypted, USER_ID, true)).toBe(false);
    expect([...await readDoneRoomIds([encrypted], USER_ID)]).toEqual([]);
  });

  it("returns empty without a user", async () => {
    expect(await writeRoomDone(PLAIN_ROOM, null, true)).toBe(false);
    expect([...await readDoneRoomIds([PLAIN_ROOM], undefined)]).toEqual([]);
  });
});
