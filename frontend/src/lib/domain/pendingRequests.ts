import type { RedemptionView } from "../localHelper";
import {
  dedupeByKeyPreservingOrder,
  stripControlCharacters,
} from "../../domain/e2eeStorageAndTriageInvariants";

export type PendingRequest = RedemptionView & { displayName: string };
export type ApprovalActorKind = "human" | "agent";
export type ApprovalDecisionAction = "approve" | "reject";

export const APPROVAL_UNDO_WINDOW_MS = 5000;

export interface ApprovalDecisionAnswers {
  who: string;
  approve: string;
  reject: string;
  detail: string;
}

function cleanIdentityText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const sanitized: string = stripControlCharacters(value, false);
  return cleanTrimmed(sanitized);
}

function cleanTrimmed(value: string): string | null {
  const cleaned = value.trim();
  return cleaned || null;
}

function humanApplicantName(redemption: RedemptionView): string | null {
  const displayName = cleanIdentityText(
    "redeemer_display_name" in redemption ? redemption.redeemer_display_name : null,
  );
  const username = cleanIdentityText(
    "redeemer_username" in redemption ? redemption.redeemer_username : null,
  );
  return displayName ?? username;
}

export function approvalDecisionAnswers({ kind, displayName, encrypted }: {
  kind: ApprovalActorKind;
  displayName: string;
  encrypted: boolean;
}): ApprovalDecisionAnswers {
  if (kind === "agent") {
    return {
      who: `${displayName} · 通过邀请链接`,
      approve: `同意后，${displayName}可以进入这个房间，按你允许的权限读取和发言；它不能进入其他房间。`,
      reject: "拒绝后，这位云端助手不会进入房间。",
      detail: "云端助手会占用一个助手席位；你之后可以在成员里暂停或移出它。",
    };
  }
  return {
    who: `${displayName} · 通过邀请链接`,
    approve: encrypted
      ? `同意后，${displayName}可以进入这个房间；加密房间需要房主在电脑上确认同步后，对方才能看到加密聊天。`
      : `同意后，${displayName}可以进入这个房间一起协作。`,
    reject: "拒绝后，对方不会进入房间。",
    detail: "请确认你认识对方，或认得出对方使用的用户名。拿不准时可以先拒绝。",
  };
}

export function approvalDecisionActionLabel(action: ApprovalDecisionAction): string {
  return action === "approve" ? "同意" : "拒绝";
}

export function pendingRequestsFrom(redemptions: readonly RedemptionView[], rawLookupName: (token: string) => string | null): PendingRequest[] {
  const lookupName = (token: string) => cleanIdentityText(rawLookupName(token));
  return dedupeByKeyPreservingOrder(
    redemptions.filter((row) => row.status === "pending" && (row.kind === "human" || row.kind === "agent")),
    (row) => row.id,
  ).map((row) => {
    return {
      ...row,
      displayName: row.kind === "agent" ? lookupName(row.token) || "云端助手" : humanApplicantName(row) || "协作者",
    };
  });
}
