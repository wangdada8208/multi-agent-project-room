import { stripControlCharacters } from "../../domain/e2eeStorageAndTriageInvariants";

export type XmtpErrorReason = "connect" | "bind" | "stream";

export type XmtpSession =
  | { kind: "locked" | "connecting" | "noGroup" }
  | { kind: "notInGroup" | "ready"; groupId: string }
  | { kind: "error"; message: string; reason?: XmtpErrorReason };

export type XmtpSessionEvent =
  | { type: "lock" | "connect" | "groupMissing" }
  | { type: "notInGroup" | "ready"; groupId: string }
  | { type: "failed"; message: string; reason?: XmtpErrorReason };

export const lockedXmtpSession: XmtpSession = { kind: "locked" };

export function sanitizeXmtpSessionMessage(message: unknown, fallback = "加密连接遇到问题，请重试。"): string {
  if (typeof message !== "string") return fallback;
  const cleaned = stripControlCharacters(message, false).trim();
  return cleaned || fallback;
}

export function xmtpSessionReducer(state: XmtpSession, event: XmtpSessionEvent): XmtpSession {
  if (event.type === "lock") return lockedXmtpSession;
  if (event.type === "connect") return { kind: "connecting" };
  if (state.kind === "locked") return state;
  switch (event.type) {
    case "groupMissing": return { kind: "noGroup" };
    case "notInGroup": return { kind: "notInGroup", groupId: event.groupId };
    case "ready": return { kind: "ready", groupId: event.groupId };
    case "failed": return {
      kind: "error",
      message: event.message,
      ...(event.reason ? { reason: event.reason } : {}),
    };
  }
  return state;
}
