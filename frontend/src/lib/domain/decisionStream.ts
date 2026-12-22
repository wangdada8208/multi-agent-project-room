import type { PendingRequest } from "./pendingRequests";
import {
  dedupeByKeyPreservingOrder,
  parseFiniteTimestampOrNull,
  stripControlCharacters,
} from "../../domain/e2eeStorageAndTriageInvariants";

export type DecisionOutcome = "approved" | "denied" | "expired";

export interface DecisionResolution {
  outcome: DecisionOutcome;
  resolvedAt?: string | null;
  resolvedBy?: string | null;
  note?: string | null;
}

export interface DecisionImpactSummary {
  applicantName: string;
  applicantKind: string;
  actionTitle: string;
  impactLine: string;
  eyebrow: string;
  facts: Array<[string, string]>;
}

export interface DecisionReceiptView {
  outcome: DecisionOutcome;
  outcomeLabel: string;
  headline: string;
  detailLine: string;
  timeLabel: string;
}

export interface SystemDecisionReceiptMeta {
  kind: "pending" | "approved" | "denied";
  label: string;
}

const JARGON_PATTERNS: ReadonlyArray<readonly [RegExp, string]> = [
  [/\bXMTP\b/giu, "加密消息"],
  [/\bMCP\b/giu, "本地工具"],
  [/\bwebhook(?:s)?\b/giu, "回调通知"],
  [/\bpayload(?:s)?\b/giu, "内容"],
  [/\bscope(?:s)?\b/giu, "权限范围"],
  [/\bvault\b/giu, "密钥库"],
  [/\b0x[0-9a-f]{4,}\b/giu, "编号"],
];

export function scrubEngineeringJargon(text: string): string {
  let result = stripControlCharacters(text, false);
  for (const [pattern, replacement] of JARGON_PATTERNS) {
    result = result.replace(pattern, replacement);
  }
  return result.replace(/\s{2,}/gu, " ").trim();
}

function requestIdentityKey(request: PendingRequest): string {
  const candidate = "redemption_id" in request ? request.redemption_id : null;
  if (typeof candidate === "string" && candidate.trim()) return candidate.trim();
  return request.id;
}

/** Deduplicate decision requests by stable redemption key while preserving first-seen order. */
export function dedupeDecisionRequests(requests: readonly PendingRequest[]): PendingRequest[] {
  const seen = new Set<string>();
  const deduped: PendingRequest[] = [];
  for (const request of dedupeByKeyPreservingOrder(requests, requestIdentityKey)) {
    const key = requestIdentityKey(request);
    if (seen.has(key)) continue;
    seen.add(key);
    deduped.push(request);
  }
  return deduped;
}

export function decisionImpactSummary(
  request: PendingRequest,
  encrypted: boolean,
  canDecide: boolean,
): DecisionImpactSummary {
  const applicantName = scrubEngineeringJargon(request.displayName) || "新成员";
  const isAgent = request.kind === "agent";
  const applicantKind = isAgent ? "云端助手" : "协作者";
  const actionTitle = isAgent ? `${applicantName} 想使用助手席位` : `${applicantName} 想加入房间`;
  const impactLine = isAgent
    ? "同意后会占用一个助手席位；拒绝后不会进入。"
    : encrypted
      ? "同意后可以进房；加密内容要等你这边确认后才可见。拒绝后不会进入。"
      : "同意后可以进房一起协作；拒绝后不会进入。";
  const eyebrow = canDecide ? "等你拍板" : "加入申请";
  const facts: Array<[string, string]> = isAgent
    ? [
        ["谁能进来", `${applicantName} 会使用这个房间的一个助手席位。`],
        ["能做什么", "按你允许的范围在这个房间读取和发言；不能进入其他房间。"],
        ["之后怎么改", "你随时能在成员里暂停或移出这位助手。"],
      ]
    : [
        ["谁能进来", `${applicantName} 可以加入这个房间一起协作。`],
        [
          "能看到什么",
          encrypted
            ? "房主设备完成确认前，对方看不到加密聊天；确认后只能看到这个房间的内容。"
            : "对方可以看到这个房间里的协作内容。",
        ],
        ["之后怎么改", "你随时能在成员里调整角色或移出。"],
      ];
  return { applicantName, applicantKind, actionTitle, impactLine, eyebrow, facts };
}

function formatReceiptTime(value: string | null | undefined): string {
  const parsed = parseFiniteTimestampOrNull(value);
  if (parsed === null) return "";
  return new Date(parsed).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

export function formatDecisionReceipt(
  resolution: DecisionResolution,
  request: PendingRequest,
): DecisionReceiptView {
  const applicantName = scrubEngineeringJargon(request.displayName) || "新成员";
  const isAgent = request.kind === "agent";
  const resolvedBy = resolution.resolvedBy ? scrubEngineeringJargon(resolution.resolvedBy) : "";
  const note = resolution.note ? scrubEngineeringJargon(resolution.note) : "";
  const timeLabel = formatReceiptTime(resolution.resolvedAt);

  const outcomeLabel =
    resolution.outcome === "approved"
      ? "已同意"
      : resolution.outcome === "denied"
        ? "已拒绝"
        : "已过期";

  const headline =
    resolution.outcome === "approved"
      ? isAgent
        ? `${applicantName} 已获得助手席位`
        : `${applicantName} 已获准加入房间`
      : resolution.outcome === "denied"
        ? `${applicantName} 的申请已拒绝，未进入房间`
        : `${applicantName} 的申请已过期`;

  const detailParts: string[] = [];
  if (resolvedBy) detailParts.push(`${resolvedBy} 处理`);
  if (timeLabel) detailParts.push(timeLabel);
  if (note) detailParts.push(note);
  if (detailParts.length === 0) {
    detailParts.push(
      resolution.outcome === "approved"
        ? "已保留记录，方便之后随时核对。"
        : resolution.outcome === "denied"
          ? "对方不会进入这个房间。"
          : "如需加入，请重新发送邀请链接。",
    );
  }

  return {
    outcome: resolution.outcome,
    outcomeLabel,
    headline,
    detailLine: detailParts.join(" · "),
    timeLabel,
  };
}

export function classifySystemDecisionReceipt(text: string): SystemDecisionReceiptMeta | null {
  const normalized = text.trim();
  if (!normalized) return null;
  if (normalized.includes("审批已批准") || normalized.includes("已同意加入")) {
    return { kind: "approved", label: "已同意" };
  }
  if (normalized.includes("审批已拒绝") || normalized.includes("已拒绝加入")) {
    return { kind: "denied", label: "已拒绝" };
  }
  if (normalized.includes("审批请求") || normalized.includes("申请加入")) {
    return { kind: "pending", label: "待处理" };
  }
  return null;
}
