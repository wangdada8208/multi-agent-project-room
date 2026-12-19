import { describe, expect, it } from "vitest";
import {
  BANNED_USER_FACING_JARGON,
  ONBOARDING_SCENARIOS,
  ONBOARDING_SCENARIO_ORDER,
  OTP_SLOT_COUNT,
  PRACTICE_CHIP_OPTIONS,
  advanceStreamSlice,
  classifySharedRoomState,
  computeOnboardingPercent,
  containsBannedJargon,
  countCompletedSteps,
  countFilledOtpSlots,
  deriveOnboardingSteps,
  derivePracticeStage,
  formatOtpProgressHint,
  formatSharedSenderInitial,
  formatSharedTimestamp,
  friendlySharedError,
  isOtpComplete,
  normalizeInviteRoomPath,
  resolveNextOnboardingAction,
  resolvePracticeConfirmText,
  resolvePracticeReply,
} from "./onboardingFlow";

describe("onboarding scenarios and step derivation", () => {
  it("exposes solo and team scenarios in stable order with zero banned jargon", () => {
    expect(ONBOARDING_SCENARIO_ORDER).toEqual(["solo", "team"]);
    for (const key of ONBOARDING_SCENARIO_ORDER) {
      const meta = ONBOARDING_SCENARIOS[key];
      expect(meta.key).toBe(key);
      expect(containsBannedJargon(`${meta.title} ${meta.detail} ${meta.heading} ${meta.lead} ${meta.hint}`)).toBe(false);
    }
  });

  it("derives 3 ordered steps with room, agent, and invite milestones", () => {
    const empty = deriveOnboardingSteps({ roomCount: 0, hasAgentSeat: false, hasInvitedMember: false });
    expect(empty.map((s) => [s.key, s.index, s.done])).toEqual([
      ["room", 1, false],
      ["agent", 2, false],
      ["invite", 3, false],
    ]);
    expect(countCompletedSteps(empty)).toBe(0);
    expect(computeOnboardingPercent(empty)).toBe(0);
  });

  it("computes completion counts and percentages accurately for partial progress", () => {
    const oneDone = deriveOnboardingSteps({ roomCount: 1, hasAgentSeat: false, hasInvitedMember: false });
    expect(countCompletedSteps(oneDone)).toBe(1);
    expect(computeOnboardingPercent(oneDone)).toBe(33);

    const twoDone = deriveOnboardingSteps({ roomCount: 2, hasAgentSeat: true, hasInvitedMember: false });
    expect(countCompletedSteps(twoDone)).toBe(2);
    expect(computeOnboardingPercent(twoDone)).toBe(67);

    const allDone = deriveOnboardingSteps({ roomCount: 3, hasAgentSeat: true, hasInvitedMember: true });
    expect(countCompletedSteps(allDone)).toBe(3);
    expect(computeOnboardingPercent(allDone)).toBe(100);
  });

  it("returns 0 percent for an empty step list", () => {
    expect(computeOnboardingPercent([])).toBe(0);
  });

  it("resolves next onboarding action to room creation when no room exists", () => {
    expect(resolveNextOnboardingAction({
      roomCount: 0,
      hasAgentSeat: false,
      hasInvitedMember: false,
      firstRoomId: null,
    })).toEqual({
      href: "/home?create=1",
      label: "用模板开第一个房间",
      stepKey: "room",
    });
  });

  it("resolves next onboarding action to agents page when room exists without agent seat", () => {
    expect(resolveNextOnboardingAction({
      roomCount: 1,
      hasAgentSeat: false,
      hasInvitedMember: false,
      firstRoomId: "room-abc",
    })).toEqual({
      href: "/agents",
      label: "去接入助手",
      stepKey: "agent",
    });
  });

  it("encodes firstRoomId when guiding user to invite a colleague", () => {
    expect(resolveNextOnboardingAction({
      roomCount: 1,
      hasAgentSeat: true,
      hasInvitedMember: false,
      firstRoomId: "room / special",
    })).toEqual({
      href: "/rooms/room%20%2F%20special?panel=invite",
      label: "去邀请一位同事",
      stepKey: "invite",
    });
  });

  it("falls back to /home when room exists with agent but firstRoomId is null", () => {
    expect(resolveNextOnboardingAction({
      roomCount: 1,
      hasAgentSeat: true,
      hasInvitedMember: false,
      firstRoomId: null,
    })).toEqual({
      href: "/home",
      label: "查看房间",
      stepKey: "invite",
    });
  });

  it("returns done action when all milestones are satisfied", () => {
    expect(resolveNextOnboardingAction({
      roomCount: 2,
      hasAgentSeat: true,
      hasInvitedMember: true,
      firstRoomId: "room-1",
    })).toEqual({
      href: "/home",
      label: "返回房间",
      stepKey: "done",
    });
  });
});

describe("normalizeInviteRoomPath", () => {
  it("accepts relative room path with invite token", () => {
    expect(normalizeInviteRoomPath("/rooms/room-42?invite=tok_123")).toBe("/rooms/room-42?invite=tok_123");
  });

  it("accepts full https invite link and strips external origin", () => {
    expect(normalizeInviteRoomPath("https://parlor.example/rooms/team-1?invite=abc+def")).toBe("/rooms/team-1?invite=abc%20def");
  });

  it("re-encodes encoded room ids cleanly without trailing slashes", () => {
    expect(normalizeInviteRoomPath("/rooms/my%20room/?invite=x")).toBe("/rooms/my%20room?invite=x");
  });

  it("rejects dot segments, non-room paths, javascript URLs, and malformed encodings", () => {
    expect(normalizeInviteRoomPath("")).toBeNull();
    expect(normalizeInviteRoomPath("   ")).toBeNull();
    expect(normalizeInviteRoomPath("/rooms/.")).toBeNull();
    expect(normalizeInviteRoomPath("/rooms/..")).toBeNull();
    expect(normalizeInviteRoomPath("/rooms/%2e%2e")).toBeNull();
    expect(normalizeInviteRoomPath("/rooms/%E0%A4%A")).toBeNull();
    expect(normalizeInviteRoomPath("/login?next=/home")).toBeNull();
    expect(normalizeInviteRoomPath("javascript:alert(1)")).toBeNull();
    expect(normalizeInviteRoomPath("https://evil.example/rooms/a/b")).toBeNull();
  });

  it("keeps room path without invite query when token is blank", () => {
    expect(normalizeInviteRoomPath("/rooms/room-9?invite=%20%20")).toBe("/rooms/room-9");
  });
});

describe("practice room helpers", () => {
  it("ships 3 distinct jargon-free prompt chips", () => {
    expect(PRACTICE_CHIP_OPTIONS).toHaveLength(3);
    const focuses = new Set(PRACTICE_CHIP_OPTIONS.map((c) => c.focus));
    expect(focuses.size).toBe(3);
    for (const chip of PRACTICE_CHIP_OPTIONS) {
      expect(containsBannedJargon(`${chip.label} ${chip.prompt} ${chip.confirmLabel}`)).toBe(false);
    }
  });

  it("derives practice stage with done taking precedence over streaming and confirm", () => {
    expect(derivePracticeStage({ done: true, isStreaming: true, hasQuestion: true })).toBe("done");
    expect(derivePracticeStage({ done: false, isStreaming: true, hasQuestion: true })).toBe("replying");
    expect(derivePracticeStage({ done: false, isStreaming: false, hasQuestion: true })).toBe("confirm");
    expect(derivePracticeStage({ done: false, isStreaming: false, hasQuestion: false })).toBe("pick");
  });

  it("resolves tailored demo replies for checklist, meeting, summary, and custom input", () => {
    expect(resolvePracticeReply("帮我把这周待办理成一张清单")).toContain("清单");
    expect(resolvePracticeReply("开会前帮我准备三句开场白")).toContain("开场白");
    expect(resolvePracticeReply("总结一下刚才聊的重点")).toContain("摘要卡");
    expect(resolvePracticeReply("帮我安排明天的日程")).toContain("明天的日程");
    expect(resolvePracticeReply("a".repeat(120))).toContain("a".repeat(60));
    expect(resolvePracticeReply("a".repeat(120))).not.toContain("a".repeat(61));
  });

  it("returns stable confirmation text", () => {
    expect(resolvePracticeConfirmText("清单")).toBe("就按这三件办");
    expect(resolvePracticeConfirmText("任意问题")).toBe("就按这三件办");
  });

  it("advances stream slice monotonically and clamps invalid step sizes", () => {
    expect(advanceStreamSlice("abcdef", 0, 2)).toEqual({ nextIndex: 2, text: "ab", finished: false });
    expect(advanceStreamSlice("abcdef", 4, 5)).toEqual({ nextIndex: 6, text: "abcdef", finished: true });
    expect(advanceStreamSlice("abcdef", -3, 0)).toEqual({ nextIndex: 2, text: "ab", finished: false });
    expect(advanceStreamSlice("", 0, 2)).toEqual({ nextIndex: 0, text: "", finished: true });
  });
});

describe("OTP helpers", () => {
  it("counts only single ASCII digits up to completion", () => {
    expect(OTP_SLOT_COUNT).toBe(6);
    expect(countFilledOtpSlots(["1", "2", "", "a", "9", " "])).toBe(3);
    expect(isOtpComplete(["1", "2", "3", "4", "5", "6"])).toBe(true);
    expect(isOtpComplete(["1", "2", "3", "4", "5", ""])).toBe(false);
    expect(isOtpComplete(["1", "2", "3", "4", "5"])).toBe(false);
  });

  it("formats crisp Chinese progress hints", () => {
    expect(formatOtpProgressHint(["", "", "", "", "", ""])).toBe("请输入 6 位数字");
    expect(formatOtpProgressHint(["1", "2", "", "", "", ""])).toBe("已输入 2/6 位");
    expect(formatOtpProgressHint(["1", "2", "3", "4", "5", "6"])).toBe("已填满 6 位");
  });
});

describe("shared room preview helpers", () => {
  it("classifies loading, error, empty, and ready states strictly", () => {
    expect(classifySharedRoomState({ loading: true, error: "err", roomName: "R", messageCount: 3 })).toEqual({ kind: "loading" });

    expect(classifySharedRoomState({ loading: false, error: "Link expired", roomName: "", messageCount: 0 })).toEqual({
      kind: "error",
      message: "这个分享链接已过期，请联系房主重新发送。",
      retryable: false,
    });

    expect(classifySharedRoomState({ loading: false, error: "Failed to fetch", roomName: "", messageCount: 0 })).toEqual({
      kind: "error",
      message: "网络连接暂时中断，请检查网络后重试。",
      retryable: true,
    });

    expect(classifySharedRoomState({ loading: false, error: "", roomName: "  ", messageCount: 0 })).toEqual({
      kind: "empty",
      roomName: "受邀分享的房间",
    });

    expect(classifySharedRoomState({ loading: false, error: "", roomName: "发布冲刺", messageCount: 12 })).toEqual({
      kind: "ready",
      roomName: "发布冲刺",
      messageCount: 12,
    });
  });

  it("sanitizes technical error text and preserves safe Chinese server errors", () => {
    expect(friendlySharedError("")).toContain("暂时无法打开");
    expect(friendlySharedError("share revoked by owner")).toContain("已被房主收回");
    expect(friendlySharedError("404 Not Found")).toContain("没有找到");
    expect(friendlySharedError("该房间仅允许受邀成员浏览")).toBe("该房间仅允许受邀成员浏览");
    expect(friendlySharedError("XMTP traceback 崩溃了")).toBe("这个分享链接已失效或暂无权限查看。");
  });

  it("derives readable sender initials and safe timestamps", () => {
    expect(formatSharedSenderInitial("alice", "u1")).toBe("A");
    expect(formatSharedSenderInitial("王达", "u1")).toBe("王");
    expect(formatSharedSenderInitial("   ", "bob")).toBe("B");
    expect(formatSharedSenderInitial(null, "   ")).toBe("成");
    expect(formatSharedTimestamp("not-a-date")).toBe("时间未知");
    expect(formatSharedTimestamp("2026-12-19T08:30:00.000Z")).not.toBe("时间未知");
  });

  it("detects banned user-facing jargon case-insensitively", () => {
    for (const term of BANNED_USER_FACING_JARGON) {
      expect(containsBannedJargon(`prefix ${term.toLowerCase()} suffix`)).toBe(true);
    }
    expect(containsBannedJargon("端到端加密 · 房间内容只给成员看")).toBe(false);
  });
});
