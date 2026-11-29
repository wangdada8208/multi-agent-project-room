import type { RedemptionView } from "../localHelper";

export type PendingRequest = RedemptionView & { displayName: string };

export function pendingRequestsFrom(redemptions: readonly RedemptionView[], lookupName: (token: string) => string | null): PendingRequest[] {
  return redemptions
    .filter((row) => row.status === "pending" && (row.kind === "human" || row.kind === "agent"))
    .map((row) => {
      return {
        ...row,
        displayName: row.kind === "agent" ? lookupName(row.token) || "云端助手" : "协作者",
      };
    });
}
