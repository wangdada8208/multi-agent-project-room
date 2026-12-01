// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { resetLocalXmtpIdentity, VAULT_STORAGE_KEY } from "../../lib/xmtpLocalIdentity";
import {
  currentFirstUnlockDraft,
  lockXmtpIdentity,
  rememberFirstUnlockDraft,
} from "../../lib/xmtpUnlockSession";
import { useAuthStore, type AuthUser } from "../../stores/authStore";
import {
  activateWaitingDraftRoom,
  clearWaitingDraftRoomSlots,
  deactivateWaitingDraftRoom,
  preserveWaitingDraftBeforeRelock,
  restoreWaitingDraftAfterRelock,
  peekWaitingDraftForRoom,
} from "./waitingDraftRoomSlots";

const user: AuthUser = {
  id: "user-1",
  username: "user",
  display_name: "User",
  user_type: "human",
};

describe("waitingDraftRoomSlots", () => {
  beforeEach(() => {
    useAuthStore.setState({ user, token: "token", isAuthenticated: true });
    clearWaitingDraftRoomSlots();
    localStorage.clear();
    sessionStorage.clear();
  });

  it("moves the visible draft projection instead of copying it into another room", () => {
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("房间 A 的草稿");

    activateWaitingDraftRoom("room-b");
    expect(currentFirstUnlockDraft()).toBe("");
    rememberFirstUnlockDraft("房间 B 的草稿");

    activateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("房间 A 的草稿");
    activateWaitingDraftRoom("room-b");
    expect(currentFirstUnlockDraft()).toBe("房间 B 的草稿");
  });

  it("restores a same-room draft after rollback passes through the lock boundary", () => {
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("取消后还要继续写");

    preserveWaitingDraftBeforeRelock();
    lockXmtpIdentity();
    expect(currentFirstUnlockDraft()).toBe("");
    restoreWaitingDraftAfterRelock();

    expect(currentFirstUnlockDraft()).toBe("取消后还要继续写");
    activateWaitingDraftRoom("room-b");
    expect(currentFirstUnlockDraft()).toBe("");
    activateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("取消后还要继续写");
  });

  it("survives the real room-switch ordering where the next room activates before the old rollback", () => {
    activateWaitingDraftRoom("room-b");
    rememberFirstUnlockDraft("房间 B 原有草稿");
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("切走前正在写");

    activateWaitingDraftRoom("room-b");
    expect(currentFirstUnlockDraft()).toBe("房间 B 原有草稿");
    preserveWaitingDraftBeforeRelock();
    lockXmtpIdentity();
    restoreWaitingDraftAfterRelock();

    expect(currentFirstUnlockDraft()).toBe("房间 B 原有草稿");
    activateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("切走前正在写");
    activateWaitingDraftRoom("room-b");
    expect(currentFirstUnlockDraft()).toBe("房间 B 原有草稿");
  });

  it("survives the reverse ordering where rollback completes before the next room activates", () => {
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("先回滚再切房");

    preserveWaitingDraftBeforeRelock();
    lockXmtpIdentity();
    restoreWaitingDraftAfterRelock();
    activateWaitingDraftRoom("room-b");

    expect(currentFirstUnlockDraft()).toBe("");
    activateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("先回滚再切房");
  });

  it("captures the draft when a room deactivates without leaking it outside room scope", () => {
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("离开房间时保留");

    deactivateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("");

    activateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("离开房间时保留");
  });

  it("explicit clearing destroys inactive slots and the visible plaintext projection", () => {
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("锁定后必须销毁");
    activateWaitingDraftRoom("room-b");

    clearWaitingDraftRoomSlots();
    activateWaitingDraftRoom("room-a");

    expect(currentFirstUnlockDraft()).toBe("");
  });

  it("resetting the local encrypted identity destroys inactive waiting drafts before they can be read", () => {
    localStorage.setItem(VAULT_STORAGE_KEY, JSON.stringify({
      version: 1,
      salt: "aa",
      iv: "bb",
      ciphertext: "cc",
      iterations: 1,
    }));
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("重设房间锁后不能恢复");
    activateWaitingDraftRoom("room-b");
    expect(peekWaitingDraftForRoom("room-a")).toBe("重设房间锁后不能恢复");

    resetLocalXmtpIdentity();

    expect(peekWaitingDraftForRoom("room-a")).toBe("");
    activateWaitingDraftRoom("room-a");
    expect(currentFirstUnlockDraft()).toBe("");
  });

  it("logout destroys all room-scoped waiting drafts through the auth subscription", () => {
    activateWaitingDraftRoom("room-a");
    rememberFirstUnlockDraft("退出登录后不能恢复");

    useAuthStore.getState().logout();
    activateWaitingDraftRoom("room-b");
    activateWaitingDraftRoom("room-a");

    expect(currentFirstUnlockDraft()).toBe("");
    expect(sessionStorage.getItem("mapr-xmtp-session-unlock")).toBeNull();
  });
});
