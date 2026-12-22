/**
 * Pure domain helpers for Wave 200C Direction C:
 * - Deterministic home attention triage sorting & summary counts
 * - Room card plain-language trust summary
 * - Local encryption unlock strength, progress steps & plain error mapping
 * - Shared room read-only boundary validation
 * - Desktop helper connection state triage
 * - Zero engineering jargon guard shared across these surfaces
 */

import {
  clampPositiveInt,
  stripControlCharacters,
  toSafePositiveTimestamp,
} from "../../domain/e2eeStorageAndTriageInvariants";

export type HomeTriageStatus = "decide" | "working" | "review" | "idle";
export type TrustSemanticTone = "attn" | "jade" | "danger" | "neutral";

export interface HomeTriageRoomCandidate {
  id: string;
  name: string;
  status: HomeTriageStatus;
  updatedAtMs: number;
  pendingCount: number;
  activeSeatCount: number;
  isEncrypted: boolean;
  isGroupReady: boolean;
  archived?: boolean;
}

export interface HomeTriageSummaryCounts {
  totalActive: number;
  archived: number;
  decide: number;
  working: number;
  review: number;
  idle: number;
  totalPendingApprovals: number;
  headline: string;
}

export interface RoomCardTrustSummary {
  status: HomeTriageStatus;
  tone: TrustSemanticTone;
  badgeText: string;
  encryptionLabel: string;
  encryptionState: "encrypted" | "pending" | "plain";
  ariaSummary: string;
  showBadge: boolean;
}

export type UnlockErrorCode =
  | "incorrect-password"
  | "password-too-short"
  | "password-mismatch"
  | "invalid-legacy-identity"
  | "legacy-migration-interrupted"
  | "identity-save-failed"
  | "opening-timeout"
  | "connecting-failure"
  | "connecting-timeout"
  | "syncing-failure"
  | "syncing-timeout"
  | "cancelled"
  | "unknown";

export interface UnlockPlainErrorCopy {
  code: UnlockErrorCode;
  field: "password" | "confirm" | "general";
  tone: TrustSemanticTone;
  message: string;
  retryLabel: string | null;
  preservesLocalData: boolean;
}

export interface UnlockStrengthAssessment {
  score: 0 | 1 | 2 | 3 | 4;
  tone: "empty" | "weak" | "fair" | "good" | "strong";
  label: string;
  hint: string;
  meetsMinimum: boolean;
  recommendedNextAction: string;
}

export type UnlockProgressStage = "opening" | "connecting" | "syncing" | "ready";

export interface UnlockTrustStep {
  id: UnlockProgressStage;
  index: 1 | 2 | 3 | 4;
  label: string;
  status: "done" | "current" | "pending";
}

export type SharedReadOnlyBoundaryResult =
  | {
      kind: "valid";
      token: string;
      isReadOnly: true;
      canPost: false;
      canEdit: false;
      canDelete: false;
      canInvite: false;
    }
  | {
      kind: "invalid";
      reason: "empty" | "too-short" | "invalid-chars" | "too-long";
      message: string;
      retryable: false;
      isReadOnly: true;
      canPost: false;
      canEdit: false;
      canDelete: false;
      canInvite: false;
    };

export interface SharedMessageBoundaryInput {
  id: string;
  senderName?: string | null;
  senderId?: string | null;
  senderType: "human" | "agent";
  content: string;
  createdAt?: string | null;
}

export interface SharedPreviewMessageView {
  id: string;
  senderLabel: string;
  senderInitial: string;
  roleLabel: "助手" | "成员";
  isAgent: boolean;
  content: string;
  isEmptyContent: boolean;
}

export type HelperConnectionPhase =
  | "mobile-handoff"
  | "waiting-install"
  | "ready-to-pair"
  | "connected";

export interface HelperConnectionTriage {
  phase: HelperConnectionPhase;
  tone: TrustSemanticTone;
  statusBadge: string;
  headline: string;
  nextStep: string;
  ctaLabel: string;
  ctaPath: "/helper" | "/agents";
  canDownloadHere: boolean;
  stepIndex: 1 | 2 | 3;
}

export const HOME_TRIAGE_LANE_ORDER: readonly HomeTriageStatus[] = [
  "decide",
  "working",
  "review",
  "idle",
] as const;

export const MIN_UNLOCK_PASSPHRASE_CHARS = 10;
export const MIN_SHARED_TOKEN_CHARS = 6;
export const MAX_SHARED_TOKEN_CHARS = 256;

const ENGINEERING_JARGON_RE =
  /\b(?:xmtp|mcp|webhook|hub\s*api|scope|scopes|vault|token|api\s*key|cli|jwt|oauth|endpoint|payload|rpc|grpc|sqlite|postgres(?:ql)?|stdout|stderr)\b|0x[0-9a-fA-F]{4,}|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}/i;

const SHARED_TOKEN_SAFE_RE = /^[A-Za-z0-9._~-]+$/;

export function hasEngineeringJargon(text: string): boolean {
  return ENGINEERING_JARGON_RE.test(text);
}

export function sanitizePlainTrustCopy(raw: unknown, fallback: string): string {
  if (typeof raw !== "string") return fallback;
  const cleaned = stripControlCharacters(raw, true).replace(/\s+/g, " ").trim();
  if (!cleaned || hasEngineeringJargon(cleaned)) return fallback;
  return cleaned;
}

export function triagePriorityRank(status: HomeTriageStatus): number {
  switch (status) {
    case "decide":
      return 0;
    case "working":
      return 1;
    case "review":
      return 2;
    case "idle":
      return 3;
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function safeTimestamp(value: number): number {
  return toSafePositiveTimestamp(value);
}

export function sortHomeTriageRooms<T extends Pick<HomeTriageRoomCandidate, "id" | "status" | "updatedAtMs">>(
  rooms: readonly T[],
): T[] {
  return rooms
    .map((room, originalIndex) => ({ room, originalIndex }))
    .sort((left, right) => {
      const rankDiff = triagePriorityRank(left.room.status) - triagePriorityRank(right.room.status);
      if (rankDiff !== 0) return rankDiff;
      const timeDiff = safeTimestamp(right.room.updatedAtMs) - safeTimestamp(left.room.updatedAtMs);
      if (timeDiff !== 0) return timeDiff;
      const idDiff = left.room.id.localeCompare(right.room.id);
      if (idDiff !== 0) return idDiff;
      return left.originalIndex - right.originalIndex;
    })
    .map((entry) => entry.room);
}

export function summarizeHomeTriageCounts(
  rooms: readonly HomeTriageRoomCandidate[],
): HomeTriageSummaryCounts {
  let archived = 0;
  let decide = 0;
  let working = 0;
  let review = 0;
  let idle = 0;
  let totalPendingApprovals = 0;

  for (const room of rooms) {
    if (room.archived) {
      archived += 1;
      continue;
    }
    const safePending = Number.isFinite(room.pendingCount) && room.pendingCount > 0
      ? Math.floor(room.pendingCount)
      : 0;
    totalPendingApprovals += safePending;
    switch (room.status) {
      case "decide":
        decide += 1;
        break;
      case "working":
        working += 1;
        break;
      case "review":
        review += 1;
        break;
      case "idle":
        idle += 1;
        break;
      default: {
        const _exhaustive: never = room.status;
        void _exhaustive;
      }
    }
  }

  const totalActive = decide + working + review + idle;
  let headline: string;
  if (totalActive === 0) {
    headline = archived > 0
      ? "活跃房间都已收起，可以随时从已完成恢复。"
      : "还没有房间，说一句话就能开第一个房间。";
  } else if (decide > 0) {
    const detailCount = Math.max(decide, totalPendingApprovals);
    headline = `${detailCount} 件事等你拍板，其余房间保持安静。`;
  } else if (working > 0) {
    headline = `${working} 个房间里助手正在干活，暂时不用你动手。`;
  } else if (review > 0) {
    headline = `${review} 个房间做好了，等你有空看一眼。`;
  } else {
    headline = "一切都安安静静，想做点什么随时开口。";
  }

  return {
    totalActive,
    archived,
    decide,
    working,
    review,
    idle,
    totalPendingApprovals,
    headline,
  };
}

export function summarizeRoomCardTrust(input: {
  name: string;
  status: HomeTriageStatus;
  pendingCount: number;
  activeSeatCount: number;
  isEncrypted: boolean;
  isGroupReady: boolean;
}): RoomCardTrustSummary {
  const safeName = sanitizePlainTrustCopy(input.name, "未命名房间");
  const safePending = Number.isFinite(input.pendingCount) && input.pendingCount > 0
    ? Math.floor(input.pendingCount)
    : 0;
  const safeSeats = Number.isFinite(input.activeSeatCount) && input.activeSeatCount > 0
    ? Math.floor(input.activeSeatCount)
    : 0;

  let tone: TrustSemanticTone;
  let badgeText: string;
  let showBadge = true;
  switch (input.status) {
    case "decide":
      tone = "attn";
      badgeText = safePending > 0 ? `${safePending} 件待拍板` : "等你拍板";
      break;
    case "working":
      tone = "jade";
      badgeText = safeSeats > 1 ? `${safeSeats} 位干活中` : "正在干活";
      break;
    case "review":
      tone = "jade";
      badgeText = "待验收";
      break;
    case "idle":
      tone = "neutral";
      badgeText = safeSeats > 0 ? `${safeSeats} 位在线` : "空闲";
      showBadge = safeSeats > 0;
      break;
    default: {
      const _exhaustive: never = input.status;
      tone = _exhaustive;
      badgeText = "";
    }
  }

  const encryptionState: RoomCardTrustSummary["encryptionState"] = input.isEncrypted
    ? (input.isGroupReady ? "encrypted" : "pending")
    : "plain";
  const encryptionLabel = encryptionState === "encrypted"
    ? "已端到端加密"
    : encryptionState === "pending"
      ? "进入后开启加密"
      : "普通协作房间";

  return {
    status: input.status,
    tone,
    badgeText,
    encryptionLabel,
    encryptionState,
    ariaSummary: `${safeName}，${badgeText}，${encryptionLabel}`,
    showBadge,
  };
}

export function assessUnlockPassphraseStrength(
  value: string,
  minLength = MIN_UNLOCK_PASSPHRASE_CHARS,
): UnlockStrengthAssessment {
  const safeMin = clampPositiveInt(minLength, MIN_UNLOCK_PASSPHRASE_CHARS, 1);
  if (value.length === 0) {
    return {
      score: 0,
      tone: "empty",
      label: "尚未输入",
      hint: `至少 ${safeMin} 个字符，建议用一段容易记住的短语。`,
      meetsMinimum: false,
      recommendedNextAction: `输入至少 ${safeMin} 个字符的口令`,
    };
  }
  if (value.length < safeMin) {
    const remaining = safeMin - value.length;
    return {
      score: 1,
      tone: "weak",
      label: "长度不足",
      hint: `还差 ${remaining} 个字符才能开启本机加密锁。`,
      meetsMinimum: false,
      recommendedNextAction: `再补充 ${remaining} 个字符`,
    };
  }

  let variety = 0;
  if (/[a-z]/.test(value)) variety += 1;
  if (/[A-Z]/.test(value)) variety += 1;
  if (/[0-9]/.test(value)) variety += 1;
  if (/[^a-zA-Z0-9\s]/.test(value)) variety += 1;
  if (/\s/.test(value.trim())) variety += 1;

  if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {
    return {
      score: 4,
      tone: "strong",
      label: "很安心",
      hint: "长度和组合都很充分，请把口令备份在自己安全的地方。",
      meetsMinimum: true,
      recommendedNextAction: "可以保存并进入房间",
    };
  }
  if (value.length >= 14 || variety >= 3) {
    return {
      score: 3,
      tone: "good",
      label: "较强",
      hint: "再加几个字或混合符号会更难被猜到。",
      meetsMinimum: true,
      recommendedNextAction: "可以保存，也可以继续加长",
    };
  }
  return {
    score: 2,
    tone: "fair",
    label: "可用",
    hint: "已达到最低长度，建议换成更长的日常短语。",
    meetsMinimum: true,
    recommendedNextAction: "建议再加几个字提升安全性",
  };
}

export function mapUnlockErrorToPlainCopy(code: UnlockErrorCode | string): UnlockPlainErrorCopy {
  switch (code) {
    case "incorrect-password":
      return {
        code: "incorrect-password",
        field: "password",
        tone: "danger",
        message: "口令不对，请检查大小写和输入法后再试。",
        retryLabel: "重新输入",
        preservesLocalData: true,
      };
    case "password-too-short":
      return {
        code: "password-too-short",
        field: "password",
        tone: "attn",
        message: `新口令至少需要 ${MIN_UNLOCK_PASSPHRASE_CHARS} 个字符。`,
        retryLabel: null,
        preservesLocalData: true,
      };
    case "password-mismatch":
      return {
        code: "password-mismatch",
        field: "confirm",
        tone: "attn",
        message: "两次输入的口令不一致，请再核对一次。",
        retryLabel: null,
        preservesLocalData: true,
      };
    case "invalid-legacy-identity":
      return {
        code: "invalid-legacy-identity",
        field: "general",
        tone: "danger",
        message: "这台设备上的旧记录格式异常，已停下避免覆盖。你可以重新检查或重设房间锁。",
        retryLabel: "重新尝试",
        preservesLocalData: true,
      };
    case "legacy-migration-interrupted":
      return {
        code: "legacy-migration-interrupted",
        field: "general",
        tone: "attn",
        message: "上次切换房间锁没有完成，旧身份暂时无法自动恢复。请重设这把房间锁后再进入。",
        retryLabel: null,
        preservesLocalData: true,
      };
    case "identity-save-failed":
      return {
        code: "identity-save-failed",
        field: "general",
        tone: "danger",
        message: "浏览器暂时没能保存房间锁。请确认没有开启无痕限制或存储空间已满。",
        retryLabel: "重新尝试",
        preservesLocalData: true,
      };
    case "opening-timeout":
      return {
        code: "opening-timeout",
        field: "general",
        tone: "attn",
        message: "这台浏览器处理口令超时。已保存的加密内容还在，请重新尝试或先取消。",
        retryLabel: "重新尝试",
        preservesLocalData: true,
      };
    case "connecting-failure":
      return {
        code: "connecting-failure",
        field: "general",
        tone: "attn",
        message: "还没有连上私密房间；你的口令和已加密的草稿还在。检查网络后可以重新尝试连接。",
        retryLabel: "重新尝试连接",
        preservesLocalData: true,
      };
    case "connecting-timeout":
      return {
        code: "connecting-timeout",
        field: "general",
        tone: "attn",
        message: "连接私密房间超时。你的口令和已加密的草稿还在，可以重新尝试连接。",
        retryLabel: "重新尝试连接",
        preservesLocalData: true,
      };
    case "syncing-failure":
      return {
        code: "syncing-failure",
        field: "general",
        tone: "attn",
        message: "已经连上私密房间，但历史消息还没同步完。你的口令和草稿还在，可以重试同步。",
        retryLabel: "重新尝试同步",
        preservesLocalData: true,
      };
    case "syncing-timeout":
      return {
        code: "syncing-timeout",
        field: "general",
        tone: "attn",
        message: "同步历史消息超时。你的口令和草稿还在，可以重新尝试同步。",
        retryLabel: "重新尝试同步",
        preservesLocalData: true,
      };
    case "cancelled":
      return {
        code: "cancelled",
        field: "general",
        tone: "neutral",
        message: "已取消解锁。口令仍只留在这台设备，随时可以再打开。",
        retryLabel: "重新解锁",
        preservesLocalData: true,
      };
    default:
      return {
        code: "unknown",
        field: "general",
        tone: "attn",
        message: "暂时没能打开房间锁。你的本机内容没有丢，请稍后再试。",
        retryLabel: "重新尝试",
        preservesLocalData: true,
      };
  }
}

export function evaluateUnlockTrustSteps(activeStage: UnlockProgressStage | null): readonly UnlockTrustStep[] {
  const order: readonly { id: UnlockProgressStage; label: string }[] = [
    { id: "opening", label: "本机解开锁" },
    { id: "connecting", label: "连接私密房" },
    { id: "syncing", label: "同步历史" },
    { id: "ready", label: "可以聊天" },
  ];
  const activeIdx = activeStage ? order.findIndex((item) => item.id === activeStage) : -1;
  return order.map((item, idx) => {
    const status: UnlockTrustStep["status"] = activeIdx === -1
      ? "pending"
      : idx < activeIdx
        ? "done"
        : idx === activeIdx
          ? "current"
          : "pending";
    return {
      id: item.id,
      index: (idx + 1) as 1 | 2 | 3 | 4,
      label: item.label,
      status,
    };
  });
}

export function validateSharedReadOnlyBoundary(rawToken: unknown): SharedReadOnlyBoundaryResult {
  const basePermissions = {
    isReadOnly: true as const,
    canPost: false as const,
    canEdit: false as const,
    canDelete: false as const,
    canInvite: false as const,
  };
  if (typeof rawToken !== "string") {
    return {
      kind: "invalid",
      reason: "empty",
      message: "分享链接不完整，请让对方重新复制完整链接。",
      retryable: false,
      ...basePermissions,
    };
  }
  const token = rawToken.trim();
  if (!token) {
    return {
      kind: "invalid",
      reason: "empty",
      message: "分享链接不完整，请让对方重新复制完整链接。",
      retryable: false,
      ...basePermissions,
    };
  }
  if (token.length < MIN_SHARED_TOKEN_CHARS) {
    return {
      kind: "invalid",
      reason: "too-short",
      message: "这个分享链接已损坏或被截断，无法打开预览。",
      retryable: false,
      ...basePermissions,
    };
  }
  if (token.length > MAX_SHARED_TOKEN_CHARS) {
    return {
      kind: "invalid",
      reason: "too-long",
      message: "这个分享链接格式不正确，请核对后重试。",
      retryable: false,
      ...basePermissions,
    };
  }
  if (!SHARED_TOKEN_SAFE_RE.test(token)) {
    return {
      kind: "invalid",
      reason: "invalid-chars",
      message: "分享链接包含无法识别的字符，请让对方重新发送。",
      retryable: false,
      ...basePermissions,
    };
  }
  return {
    kind: "valid",
    token,
    ...basePermissions,
  };
}

export function classifySharedPreviewMessage(
  input: SharedMessageBoundaryInput,
): SharedPreviewMessageView {
  const isAgent = input.senderType === "agent";
  const fallbackName = isAgent ? "助手" : "成员";
  const senderLabel = sanitizePlainTrustCopy(input.senderName, "")
    || sanitizePlainTrustCopy(input.senderId, "")
    || fallbackName;
  const firstChar = Array.from(senderLabel)[0] ?? (isAgent ? "助" : "成");
  const content = stripControlCharacters(input.content, true).trim();
  return {
    id: input.id,
    senderLabel,
    senderInitial: firstChar.toUpperCase(),
    roleLabel: isAgent ? "助手" : "成员",
    isAgent,
    content,
    isEmptyContent: content.length === 0,
  };
}

export function triageHelperConnectionState(input: {
  mobile: boolean;
  running: boolean;
  paired: boolean;
}): HelperConnectionTriage {
  if (input.mobile) {
    return {
      phase: "mobile-handoff",
      tone: "neutral",
      statusBadge: "请在电脑继续",
      headline: "把这一页发到电脑浏览器就能接入助手",
      nextStep: "在电脑上下载并打开小助手，配对后回到任意房间 @ 它即可。",
      ctaLabel: "复制接入链接",
      ctaPath: "/helper",
      canDownloadHere: false,
      stepIndex: 1,
    };
  }
  if (input.running && input.paired) {
    return {
      phase: "connected",
      tone: "jade",
      statusBadge: "已就绪",
      headline: "这台电脑已经接好了，随时可以帮忙",
      nextStep: "去选一个房间，在对话里 @ 助手就能直接派活。",
      ctaLabel: "去选择房间",
      ctaPath: "/agents",
      canDownloadHere: false,
      stepIndex: 3,
    };
  }
  if (input.running) {
    return {
      phase: "ready-to-pair",
      tone: "attn",
      statusBadge: "等待配对",
      headline: "已检测到电脑助手在运行，差最后一步确认",
      nextStep: "复制下方一次性配对码，粘进电脑助手窗口即可完成绑定。",
      ctaLabel: "复制配对码",
      ctaPath: "/helper",
      canDownloadHere: false,
      stepIndex: 2,
    };
  }
  return {
    phase: "waiting-install",
    tone: "neutral",
    statusBadge: "待安装",
    headline: "先下载并打开电脑助手",
    nextStep: "安装完成后页面会自动发现它，不用重启浏览器。",
    ctaLabel: "下载电脑助手",
    ctaPath: "/helper",
    canDownloadHere: true,
    stepIndex: 1,
  };
}
