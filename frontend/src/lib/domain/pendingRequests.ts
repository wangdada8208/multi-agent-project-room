import type { RedemptionView } from "../localHelper";

export type PendingRequest = RedemptionView & { displayName: string };

function cleanIdentityText(value: unknown): string | null {
  if (typeof value !== "string") return null;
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

export function pendingRequestsFrom(redemptions: readonly RedemptionView[], lookupName: (token: string) => string | null): PendingRequest[] {
  return redemptions
    .filter((row) => row.status === "pending" && (row.kind === "human" || row.kind === "agent"))
    .map((row) => {
      return {
        ...row,
        displayName: row.kind === "agent" ? lookupName(row.token) || "云端助手" : humanApplicantName(row) || "协作者",
      };
    });
}
