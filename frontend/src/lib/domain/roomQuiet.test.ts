import { describe, expect, it } from "vitest";
import {
  isRoomQuietActive,
  ROOM_QUIET_UNTIL_OPEN_SENTINEL,
  roomQuietModeLabel,
  shouldClearRoomQuietOnOpen,
} from "./roomQuiet";

const NOW = 1_700_000_000_000;

describe("roomQuiet", () => {
  it("keeps a one-hour quiet active until it expires", () => {
    expect(isRoomQuietActive(NOW + 60_000, NOW)).toBe(true);
    expect(isRoomQuietActive(NOW - 1, NOW)).toBe(false);
    expect(isRoomQuietActive(null, NOW)).toBe(false);
  });

  it("labels the two quiet modes in plain words", () => {
    expect(roomQuietModeLabel(NOW + 3_600_000)).toBe("安静 1 小时");
    expect(roomQuietModeLabel(ROOM_QUIET_UNTIL_OPEN_SENTINEL)).toBe("安静到我打开它");
    expect(roomQuietModeLabel(null)).toBe("");
  });

  it("clears until-open quiet only when reopening an older record", () => {
    expect(shouldClearRoomQuietOnOpen({
      quietUntil: ROOM_QUIET_UNTIL_OPEN_SENTINEL, quietRecordAt: NOW - 1000, mountedAtMs: NOW,
    })).toBe(true);
    // 刚在本页设置的记录不自己清自己。
    expect(shouldClearRoomQuietOnOpen({
      quietUntil: ROOM_QUIET_UNTIL_OPEN_SENTINEL, quietRecordAt: NOW + 1000, mountedAtMs: NOW,
    })).toBe(false);
    // 1 小时模式不走“打开即清”。
    expect(shouldClearRoomQuietOnOpen({
      quietUntil: NOW + 60_000, quietRecordAt: NOW - 1000, mountedAtMs: NOW,
    })).toBe(false);
    expect(shouldClearRoomQuietOnOpen({
      quietUntil: ROOM_QUIET_UNTIL_OPEN_SENTINEL, quietRecordAt: null, mountedAtMs: NOW,
    })).toBe(false);
  });
});
