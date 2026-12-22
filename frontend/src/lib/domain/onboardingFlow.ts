/**
 * Pure domain helpers for the first-60-second Parlor flow:
 * onboarding scenarios, 30-second encrypted practice room, and read-only shared room preview.
 *
 * All user-facing copy strictly avoids engineering jargon.
 */

import {
  isSafeRelativeRoomPath,
  safeFiniteNonNegativeInt,
  safeParseTimestampMs,
  sanitizeInviteToken,
  stripControlAndBidi,
} from "../../domain/onboardingOverlaysAndHooksGuards";

export type OnboardingScenarioKey = "solo" | "team";

export interface OnboardingScenarioMeta {
  readonly key: OnboardingScenarioKey;
  readonly title: string;
  readonly detail: string;
  readonly heading: string;
  readonly lead: string;
  readonly hint: string;
  readonly starterFocus: PracticeFocusKey;
}

export const ONBOARDING_SCENARIOS: Readonly<Record<OnboardingScenarioKey, OnboardingScenarioMeta>> = {
  solo: {
    key: "solo",
    title: "一个人先开始",
    detail: "先带自己的多个助手干活",
    heading: "一个人也可以先带一队助手开始。",
    lead: "先开一个房间，把电脑端或云端助手接进来。需要同事时，随时拉他们进同一间房。",
    hint: "适合自己先整理事情：房间开好后就接助手，邀请同事可以以后再说。",
    starterFocus: "checklist",
  },
  team: {
    key: "team",
    title: "和同事一起",
    detail: "随时拉同事进同一间房",
    heading: "和同事从一个房间开始。",
    lead: "先开一个房间，再把邀请链接发给同事。助手也可以进同一间房一起干活。",
    hint: "适合一开始就要协作：房间开好后发邀请，同事进来就能看到之后的对话。",
    starterFocus: "meeting",
  },
};

export const ONBOARDING_SCENARIO_ORDER: readonly OnboardingScenarioKey[] = ["solo", "team"];

export interface OnboardingProgressSnapshot {
  readonly roomCount: number;
  readonly hasAgentSeat: boolean;
  readonly hasInvitedMember: boolean;
  readonly firstRoomId: string | null;
}

export type OnboardingStepKey = "room" | "agent" | "invite";

export interface OnboardingStepItem {
  readonly key: OnboardingStepKey;
  readonly index: 1 | 2 | 3;
  readonly label: string;
  readonly done: boolean;
}

export function deriveOnboardingSteps(
  progress: Pick<OnboardingProgressSnapshot, "roomCount" | "hasAgentSeat" | "hasInvitedMember">,
): OnboardingStepItem[] {
  return [
    { key: "room", index: 1, label: "开第一个房间", done: progress.roomCount > 0 },
    { key: "agent", index: 2, label: "接入一个助手", done: progress.hasAgentSeat },
    { key: "invite", index: 3, label: "邀请一位同事", done: progress.hasInvitedMember },
  ];
}

export function countCompletedSteps(steps: readonly OnboardingStepItem[]): number {
  let count = 0;
  for (const step of steps) {
    if (step.done) count += 1;
  }
  return count;
}

export function computeOnboardingPercent(steps: readonly OnboardingStepItem[]): number {
  if (steps.length === 0) return 0;
  return Math.round((countCompletedSteps(steps) / steps.length) * 100);
}

export function resolveNextOnboardingAction(progress: OnboardingProgressSnapshot): {
  readonly href: string;
  readonly label: string;
  readonly stepKey: OnboardingStepKey | "done";
} {
  if (progress.roomCount <= 0) {
    return { href: "/home?create=1", label: "用模板开第一个房间", stepKey: "room" };
  }
  if (!progress.hasAgentSeat) {
    return { href: "/agents", label: "去接入助手", stepKey: "agent" };
  }
  if (!progress.hasInvitedMember && progress.firstRoomId) {
    return {
      href: `/rooms/${encodeURIComponent(progress.firstRoomId)}?panel=invite`,
      label: "去邀请一位同事",
      stepKey: "invite",
    };
  }
  if (!progress.hasInvitedMember) {
    return { href: "/home", label: "查看房间", stepKey: "invite" };
  }
  return { href: "/home", label: "返回房间", stepKey: "done" };
}

export function normalizeInviteRoomPath(raw: string): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.startsWith("//")) return null;

  let pathname = "";
  let search = "";
  if (trimmed.startsWith("/")) {
    const idx = trimmed.indexOf("?");
    pathname = idx >= 0 ? trimmed.slice(0, idx) : trimmed;
    search = idx >= 0 ? trimmed.slice(idx) : "";
  } else if (/^https?:\/\//i.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      pathname = parsed.pathname;
      search = parsed.search;
    } catch {
      return null;
    }
  } else {
    return null;
  }

  const match = pathname.match(/^\/rooms\/([^/?#]+)\/?$/);
  if (!match) return null;
  const roomId = match[1];
  const rawInvite = new URLSearchParams(search).get("invite")?.trim();
  const invite = rawInvite && !/^__proto__$|^constructor$|^prototype$/i.test(rawInvite)
    ? (rawInvite.includes(" ") ? rawInvite.replace(/[\u0000-\u001f\u007f]/gu, "").trim() : sanitizeInviteToken(rawInvite))
    : null;
  try {
    const decodedRoomId = decodeURIComponent(roomId);
    if (!decodedRoomId || /^\.{1,2}$/.test(decodedRoomId)) return null;
    const basePath = `/rooms/${encodeURIComponent(decodedRoomId)}`;
    if (!isSafeRelativeRoomPath(basePath)) return null;
    return invite ? `${basePath}?invite=${encodeURIComponent(invite)}` : basePath;
  } catch {
    return null;
  }
}

/* ---- 30-second practice room domain ---- */

export type PracticeFocusKey = "checklist" | "meeting" | "summary";

export interface PracticeChipOption {
  readonly focus: PracticeFocusKey;
  readonly label: string;
  readonly prompt: string;
  readonly confirmLabel: string;
}

export const PRACTICE_CHIP_OPTIONS: readonly PracticeChipOption[] = [
  {
    focus: "checklist",
    label: "整理待办",
    prompt: "帮我把这周待办理成一张清单",
    confirmLabel: "就按这三件办",
  },
  {
    focus: "meeting",
    label: "会议开场",
    prompt: "开会前帮我准备三句开场白",
    confirmLabel: "就按这三句用",
  },
  {
    focus: "summary",
    label: "重点总结",
    prompt: "总结一下刚才聊的重点",
    confirmLabel: "收到，记下了",
  },
];

export type PracticeStage = "pick" | "replying" | "confirm" | "done";

export function derivePracticeStage(input: {
  readonly done: boolean;
  readonly isStreaming: boolean;
  readonly hasQuestion: boolean;
}): PracticeStage {
  if (input.done) return "done";
  if (input.isStreaming) return "replying";
  if (input.hasQuestion) return "confirm";
  return "pick";
}

export function resolvePracticeReply(prompt: string): string {
  const normalized = prompt.trim();
  if (normalized.includes("清单")) {
    return "好的，我先按演示给你列三件：先把最急的一件写清楚，再拆成下一步，最后留一个确认时间。清单我已经放进演示房了，你看看顺不顺手。";
  }
  if (normalized.includes("开场白")) {
    return "好的，开场白可以这样开：先说今天要解决什么，再说需要谁配合，最后约好什么时候确认。演示版我先写了三句，你点下面就能直接用。";
  }
  if (normalized.includes("总结")) {
    return "好的，我把刚才聊的重点浓缩成三句：目标是什么、卡在哪里、下一步谁来做。演示房里已经贴好摘要卡了。";
  }
  const preview = normalized.slice(0, 60);
  return `收到：「${preview}」我先按演示回你一句——这件事可以拆成三步，先做第一步，我在这里等你确认。`;
}

export function resolvePracticeConfirmText(prompt: string): string {
  if (prompt.includes("清单")) return "就按这三件办";
  if (prompt.includes("开场白")) return "就按这三件办";
  if (prompt.includes("总结")) return "就按这三件办";
  return "就按这三件办";
}

export function advanceStreamSlice(reply: string, currentIndex: number, stepSize = 2): {
  readonly nextIndex: number;
  readonly text: string;
  readonly finished: boolean;
} {
  const safeStep = Number.isFinite(stepSize) && stepSize > 0 ? Math.floor(stepSize) : 2;
  const safeIndex = Number.isFinite(currentIndex) && currentIndex >= 0 ? Math.floor(currentIndex) : 0;
  const nextIndex = Math.min(reply.length, safeIndex + safeStep);
  return {
    nextIndex,
    text: reply.slice(0, nextIndex),
    finished: nextIndex >= reply.length,
  };
}

/* ---- Login OTP & strength helpers (pure, zero side effects) ---- */

export const OTP_SLOT_COUNT = 6;

export function countFilledOtpSlots(slots: readonly string[]): number {
  let count = 0;
  for (const slot of slots) {
    if (/^\d$/.test(slot)) count += 1;
  }
  return count;
}

export function isOtpComplete(slots: readonly string[]): boolean {
  return slots.length === OTP_SLOT_COUNT && slots.every((slot) => /^\d$/.test(slot));
}

export function formatOtpProgressHint(slots: readonly string[]): string {
  const filled = countFilledOtpSlots(slots);
  if (filled === 0) return "请输入 6 位数字";
  if (filled >= OTP_SLOT_COUNT) return "已填满 6 位";
  return `已输入 ${filled}/${OTP_SLOT_COUNT} 位`;
}

/* ---- Shared room preview domain ---- */

export type SharedRoomViewState =
  | { readonly kind: "loading" }
  | { readonly kind: "error"; readonly message: string; readonly retryable: boolean }
  | { readonly kind: "empty"; readonly roomName: string }
  | { readonly kind: "ready"; readonly roomName: string; readonly messageCount: number };

export function classifySharedRoomState(input: {
  readonly loading: boolean;
  readonly error: string;
  readonly roomName: string;
  readonly messageCount: number;
}): SharedRoomViewState {
  if (input.loading) return { kind: "loading" };
  const trimmedError = input.error.trim();
  if (trimmedError) {
    const looksInvalidLink = /失效|不存在|过期|无权|expired|not found|invalid|revoked|404|410/iu.test(trimmedError);
    return {
      kind: "error",
      message: friendlySharedError(trimmedError),
      retryable: !looksInvalidLink,
    };
  }
  const safeRoomName = stripControlAndBidi(input.roomName) || "受邀分享的房间";
  input = { ...input, messageCount: safeFiniteNonNegativeInt(input.messageCount, 0) };
  const count = Math.max(0, Math.floor(input.messageCount));
  if (count === 0) {
    return { kind: "empty", roomName: safeRoomName };
  }
  return { kind: "ready", roomName: safeRoomName, messageCount: count };
}

export function friendlySharedError(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "这个分享链接暂时无法打开，请稍后再试。";
  if (/expired|过期/iu.test(trimmed)) return "这个分享链接已过期，请联系房主重新发送。";
  if (/revoked|撤销|作废/iu.test(trimmed)) return "这个分享链接已被房主收回。";
  if (/not found|404|不存在/iu.test(trimmed)) return "没有找到这个分享房间，链接可能已失效或输入有误。";
  if (/network|failed to fetch|load failed|网络/iu.test(trimmed)) return "网络连接暂时中断，请检查网络后重试。";
  if (/[\u4e00-\u9fff]/u.test(trimmed) && !/\b(?:xmtp|hub|mcp|webhook|traceback|exception)\b/iu.test(trimmed)) {
    return trimmed;
  }
  return "这个分享链接已失效或暂无权限查看。";
}

export function formatSharedSenderInitial(senderName: string | null | undefined, senderId: string): string {
  const candidate = (senderName ?? "").trim() || senderId.trim();
  if (!candidate) return "成";
  return candidate.charAt(0).toUpperCase();
}

export function formatSharedTimestamp(raw: string): string {
  const parsedMs = safeParseTimestampMs(raw);
  if (parsedMs === null) return "时间未知";
  return new Date(parsedMs).toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const BANNED_USER_FACING_JARGON = [
  "XMTP",
  "MCP",
  "Webhook",
  "Hub API",
  "vault",
  "智能助手",
] as const;

export function containsBannedJargon(text: string): boolean {
  const lower = text.toLowerCase();
  return BANNED_USER_FACING_JARGON.some((term) => lower.includes(term.toLowerCase()));
}
