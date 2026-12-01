// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import {
  beginXmtpUnlockTiming,
  clearFirstUnlockDraft,
  currentFirstUnlockDraft,
  currentUnlockedXmtpKey,
  lockXmtpIdentity,
  markXmtpUnlockStage,
  rememberFirstUnlockDraft,
  rememberUnlockedXmtpKey,
  SESSION_UNLOCK_STORAGE_KEY,
} from "./xmtpUnlockSession";

const sampleKey = `0x${"ab".repeat(32)}`;

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  lockXmtpIdentity();
});

describe("xmtpUnlockSession waiting draft", () => {
  it("keeps the first draft only in module memory and clears it explicitly", () => {
    rememberFirstUnlockDraft("第一句话，不要丢");
    expect(currentFirstUnlockDraft()).toBe("第一句话，不要丢");
    expect(localStorage.getItem("mapr-first-unlock-draft")).toBeNull();
    expect(sessionStorage.getItem("mapr-first-unlock-draft")).toBeNull();
    clearFirstUnlockDraft();
    expect(currentFirstUnlockDraft()).toBe("");
  });

  it("clears waiting draft together with the unlocked key at the lock boundary", () => {
    rememberUnlockedXmtpKey(sampleKey, true);
    rememberFirstUnlockDraft("锁定时不能残留的明文");
    expect(currentUnlockedXmtpKey()).toBe(sampleKey);
    lockXmtpIdentity();
    expect(currentUnlockedXmtpKey()).toBeNull();
    expect(currentFirstUnlockDraft()).toBe("");
    expect(sessionStorage.getItem(SESSION_UNLOCK_STORAGE_KEY)).toBeNull();
  });
});

describe("xmtpUnlockSession timing marks", () => {
  it("records ordered stage marks without throwing when repeated", () => {
    beginXmtpUnlockTiming();
    markXmtpUnlockStage("connecting");
    markXmtpUnlockStage("syncing");
    markXmtpUnlockStage("ready");
    markXmtpUnlockStage("ready");

    expect(performance.getEntriesByName("mapr-unlock-stage:opening")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-stage:connecting")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-stage:ready")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-duration:ready")).toHaveLength(1);
  });
});
