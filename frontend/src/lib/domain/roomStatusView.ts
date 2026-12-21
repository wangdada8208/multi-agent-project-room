import { stripControlAndBidi } from "../../domain/onboardingOverlaysAndHooksGuards";
import type { InviteFlow } from "./inviteFlow";
import type { XmtpErrorReason, XmtpSession } from "./xmtpSession";

export type RoomStatusView =
  | { kind: "locked" | "connecting" | "enableGroup" | "waitForGroup" | "awaitingApproval" | "awaitingAdd" | "notInGroup" | "ready" }
  | { kind: "error" | "inviteError"; message: string; reason?: XmtpErrorReason };

export function roomStatusView(
  session: XmtpSession, invite: InviteFlow, role?: string, hasMessages = false,
): RoomStatusView | null {
  switch (session.kind) {
    case "locked": return { kind: "locked" };
    case "connecting": return { kind: "connecting" };
    case "noGroup": return { kind: role === "owner" ? "enableGroup" : "waitForGroup" };
    case "error": return {
      kind: "error",
      message: stripControlAndBidi(session.message) || "连接出现异常，请稍后重试。",
      ...(session.reason ? { reason: session.reason } : {}),
    };
    case "ready": return hasMessages ? null : { kind: "ready" };
    case "notInGroup":
      switch (invite.kind) {
        case "redeeming": return { kind: "connecting" };
        case "pendingApproval": return { kind: "awaitingApproval" };
        case "redeemed": return { kind: "awaitingAdd" };
        case "redeemFailed": return {
          kind: "inviteError",
          message: stripControlAndBidi(invite.message) || "邀请暂无法完成，请稍后重试。",
        };
        default: return { kind: "notInGroup" };
      }
  }
}
