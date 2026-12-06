import { existsSync } from "node:fs";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import type { OwnerNote } from "../ownerNote.ts";
import { parseAllowedSenders } from "../senderPolicy.ts";
import { HUB_REQUEST_TIMEOUT_MS, closeResponseBody, hubRequestInit } from "../hubHttp.ts";

export interface MemberConfig {
  selfName?: string;
  participants?: string[];
  xmtpWalletKey?: string;
  xmtpDbEncryptionKey?: string;
  xmtpEnv?: string;
  xmtpPeerAddresses?: string[];
  xmtpGroupId?: string;
  allowedSenders: string[];
  hubBaseUrl?: string;
  hubToken?: string;
  hubRoomId?: string;
  loopStatePath?: string;
  memberModelApiKey?: string;
  memberModelUrl?: string;
  approvedDays?: string[];
  sensitiveKeywords?: string[];
  ownerNotesPort?: string;
  calendarFile?: string;
  role?: string;
}

function splitList(raw: string | undefined): string[] {
  return (raw || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function loadConfigFromEnv(env: NodeJS.ProcessEnv = process.env): MemberConfig {
  const rawParticipants = (env.XMTP_PARTICIPANTS || "").trim();
  const participants = splitList(rawParticipants);
  const mentionOnly = env.XMTP_MENTION_ONLY === "1" && !rawParticipants;
  const approvedDays = splitList(env.XMTP_APPROVED_DAYS);
  const sensitiveKeywords = splitList(env.XMTP_SENSITIVE_KEYWORDS);

  const defaultStatePath = existsSync("workers/xmtp-member")
    ? path.resolve("workers/xmtp-member/.state/loop.json")
    : path.resolve(".state/loop.json");

  return {
    selfName: env.XMTP_SELF_NAME || "Codex",
    participants: participants.length > 0 ? participants : mentionOnly ? [] : ["Codex", "Claude"],
    xmtpWalletKey: env.XMTP_WALLET_KEY,
    xmtpDbEncryptionKey: env.XMTP_DB_ENCRYPTION_KEY,
    xmtpEnv: env.XMTP_ENV || "dev",
    xmtpPeerAddresses: splitList(env.XMTP_PEER_ADDRESSES).map((s) => s.toLowerCase()),
    xmtpGroupId: env.XMTP_GROUP_ID || undefined,
    allowedSenders: parseAllowedSenders(env.XMTP_ALLOWED_SENDERS),
    hubBaseUrl: env.HUB_BASE_URL || env.MAPR_HUB_URL || undefined,
    hubToken: env.HUB_TOKEN || env.MAPR_AGENT_TOKEN || undefined,
    hubRoomId: env.HUB_ROOM_ID,
    loopStatePath: env.XMTP_LOOP_STATE_PATH || defaultStatePath,
    memberModelApiKey: env.MEMBER_MODEL_API_KEY,
    memberModelUrl: env.MEMBER_MODEL_URL,
    approvedDays: approvedDays.length > 0 ? approvedDays : undefined,
    sensitiveKeywords: sensitiveKeywords.length > 0 ? sensitiveKeywords : undefined,
    ownerNotesPort: env.OWNER_NOTES_PORT,
    calendarFile: env.MAPR_CALENDAR_FILE || undefined,
    role: env.XMTP_ROLE || "member",
  };
}

export async function appendOwnerNote(
  filePath: string,
  note: OwnerNote
): Promise<void> {
  await mkdir(path.dirname(filePath), { recursive: true, mode: 0o700 });
  await appendJsonLineBounded(filePath, note);
}

export async function bindGroupToHub(
  hubBaseUrl: string,
  hubRoomId: string,
  hubToken: string,
  groupId: string,
  options: { fetchImpl?: typeof fetch; timeoutMs?: number; signal?: AbortSignal } = {}
): Promise<void> {
  const url = `${hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${hubRoomId}/xmtp-binding`;
  const fetchImpl = options.fetchImpl ?? fetch;

  const resp = await fetchImpl(url, hubRequestInit({
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${hubToken}`,
    },
    body: JSON.stringify({ xmtp_group_id: groupId }),
  }, options.timeoutMs ?? HUB_REQUEST_TIMEOUT_MS, options.signal));

  void closeResponseBody(resp);
  if (!resp.ok) {
    throw new Error(`Failed to bind group to hub: HTTP status ${resp.status}`);
  }
}
