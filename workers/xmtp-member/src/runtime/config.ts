import { existsSync } from "node:fs";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { assertNoSymlinkedPathComponents } from "../secureFile.ts";
import type { OwnerNote } from "../ownerNote.ts";
import { parseAllowedSenders } from "../senderPolicy.ts";
import { HUB_REQUEST_TIMEOUT_MS, closeResponseBody, hubRequestInit, isHttpOrigin } from "../hubHttp.ts";
import { HIDDEN_IDENTIFIER_RE, isPrintableAsciiText } from "../textBoundary.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";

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

export function normalizeOwnerNotesPort(raw: string | undefined): string {
  if (raw !== undefined && typeof raw !== "string") throw new Error("invalid_owner_notes_port");
  const text = raw === undefined ? "8787" : raw;
  if (!/^\d{1,5}$/.test(text)) throw new Error("invalid_owner_notes_port");
  const port = Number(text);
  if (!Number.isSafeInteger(port) || port < 1 || port > 65_535) throw new Error("invalid_owner_notes_port");
  return String(port);
}

function validHubRoomId(value: string): boolean {
  if (typeof value !== "string") return false;
  if (value === "." || value === "..") return false;
  return value.length > 0 && value.length <= 128 && !/[\x00-\x1F\x7F\s]/u.test(value) && !HIDDEN_IDENTIFIER_RE.test(value);
}

const XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;

function validHubBindingToken(value: string): boolean {
  if (typeof value !== "string") return false;
  return isPrintableAsciiText(value);
}

function validHubBindingOrigin(value: string): boolean {
  try {
    if (
      typeof value !== "string" ||
      value.length > 2048 ||
      value !== value.trim() ||
      /\s/u.test(value) ||
      /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(value)
    ) return false;
    if (!isHttpOrigin(value)) return false;
    const url = new URL(value);
    return (
      (url.protocol === "https:" || url.protocol === "http:") &&
      !url.username &&
      !url.password &&
      (url.pathname === "/" || url.pathname === "") &&
      !url.search &&
      !url.hash
    );
  } catch {
    return false;
  }
}

function assertValidMemberEnvScalars(env: NodeJS.ProcessEnv): void {
  if (env.XMTP_ROLE !== undefined && (typeof env.XMTP_ROLE !== "string" || env.XMTP_ROLE.length > 64 || HIDDEN_IDENTIFIER_RE.test(env.XMTP_ROLE))) {
    throw new Error("invalid_member_role");
  }
  if (env.XMTP_ENV !== undefined && (typeof env.XMTP_ENV !== "string" || env.XMTP_ENV.length > 64 || HIDDEN_IDENTIFIER_RE.test(env.XMTP_ENV))) {
    throw new Error("invalid_xmtp_env");
  }
}

function splitList(raw: string | undefined): string[] {
  return (raw || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function loadConfigFromEnv(env: NodeJS.ProcessEnv = process.env): MemberConfig {
  assertValidMemberEnvScalars(env);
  for (const value of [env.XMTP_SELF_NAME, env.XMTP_PARTICIPANTS]) {
    if (value !== undefined && HIDDEN_IDENTIFIER_RE.test(value)) throw new Error("invalid_member_identity");
  }
  const participants = splitList(env.XMTP_PARTICIPANTS);
  const mentionOnly = env.XMTP_MENTION_ONLY === "1";
  const approvedDays = splitList(env.XMTP_APPROVED_DAYS);
  const sensitiveKeywords = splitList(env.XMTP_SENSITIVE_KEYWORDS);

  const defaultStatePath = existsSync("workers/xmtp-member")
    ? path.resolve("workers/xmtp-member/.state/loop.json")
    : path.resolve(".state/loop.json");

  const hubBaseUrl = env.HUB_BASE_URL || env.MAPR_HUB_URL || undefined;
  const hubToken = env.HUB_TOKEN || env.MAPR_AGENT_TOKEN || undefined;
  if (hubBaseUrl !== undefined && !validHubBindingOrigin(hubBaseUrl)) throw new Error("invalid_hub_base_url");
  if (hubToken !== undefined && !validHubBindingToken(hubToken)) throw new Error("invalid_hub_token");
  if (env.HUB_ROOM_ID && !validHubRoomId(env.HUB_ROOM_ID)) throw new Error("invalid_hub_room_id");
  if (env.XMTP_GROUP_ID && !XMTP_GROUP_ID_RE.test(env.XMTP_GROUP_ID)) throw new Error("invalid_xmtp_group_id");
  if (env.MEMBER_MODEL_URL && env.MEMBER_MODEL_URL.trim() !== env.MEMBER_MODEL_URL.replace(/^ +| +$/g, "")) {
    throw new Error("invalid_member_model_url");
  }
  const memberModelUrl = env.MEMBER_MODEL_URL?.trim();
  if (memberModelUrl && (
    memberModelUrl.length > 2048 || /[\s\\]/u.test(memberModelUrl) ||
    HIDDEN_IDENTIFIER_RE.test(env.MEMBER_MODEL_URL ?? "") ||
    !isAllowedHttpsOrLoopbackHttpUrl(memberModelUrl)
  )) throw new Error("invalid_member_model_url");

  return {
    selfName: env.XMTP_SELF_NAME || "Codex",
    participants: participants.length > 0 ? participants : mentionOnly ? [] : ["Codex", "Claude"],
    xmtpWalletKey: env.XMTP_WALLET_KEY,
    xmtpDbEncryptionKey: env.XMTP_DB_ENCRYPTION_KEY,
    xmtpEnv: env.XMTP_ENV || "dev",
    xmtpPeerAddresses: splitList(env.XMTP_PEER_ADDRESSES).map((s) => s.toLowerCase()),
    xmtpGroupId: env.XMTP_GROUP_ID || undefined,
    allowedSenders: parseAllowedSenders(env.XMTP_ALLOWED_SENDERS),
    hubBaseUrl,
    hubToken,
    hubRoomId: env.HUB_ROOM_ID || undefined,
    loopStatePath: env.XMTP_LOOP_STATE_PATH || defaultStatePath,
    memberModelApiKey: env.MEMBER_MODEL_API_KEY,
    memberModelUrl,
    approvedDays: approvedDays.length > 0 ? approvedDays : undefined,
    sensitiveKeywords: sensitiveKeywords.length > 0 ? sensitiveKeywords : undefined,
    ownerNotesPort: env.OWNER_NOTES_PORT === undefined ? undefined : normalizeOwnerNotesPort(env.OWNER_NOTES_PORT),
    calendarFile: env.MAPR_CALENDAR_FILE || undefined,
    role: env.XMTP_ROLE || "member",
  };
}

export async function appendOwnerNote(
  filePath: string,
  note: OwnerNote
): Promise<void> {
  if (typeof filePath !== "string" || !filePath.trim() || filePath.includes("\0")) {
    throw new Error("unsafe_owner_note_directory");
  }
  if (!note || typeof note !== "object" || Array.isArray(note)) {
    throw new Error("invalid_owner_note");
  }
  await assertNoSymlinkedPathComponents(path.dirname(filePath), () => new Error("unsafe_owner_note_directory"));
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
  if (typeof groupId !== "string") throw new Error("invalid_xmtp_group_id");
  if (!validHubRoomId(hubRoomId)) throw new Error("invalid_hub_room_id");
  if (!XMTP_GROUP_ID_RE.test(groupId)) throw new Error("invalid_xmtp_group_id");
  if (!validHubBindingToken(hubToken)) throw new Error("invalid_hub_token");
  if (!validHubBindingOrigin(hubBaseUrl)) throw new Error("invalid_hub_base_url");
  const url = `${hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${encodeURIComponent(hubRoomId)}/xmtp-binding`;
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
