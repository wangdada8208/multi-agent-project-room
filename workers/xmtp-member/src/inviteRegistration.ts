import type { LocalAccount } from "viem/accounts";
import { hubRequestInit, isHttpOrigin, readJsonResponseBounded } from "./hubHttp.ts";
import { HIDDEN_IDENTIFIER_RE, strictIsoTimestampMs } from "./textBoundary.ts";

const JOIN_REQUEST_TIMEOUT_MS = 15_000;
const INVITE_TOKEN_RE = /^[A-Za-z0-9_+-]{1,128}$/;

function validInviteToken(token: string): string {
  if (!INVITE_TOKEN_RE.test(token)) throw new Error("invalid_invite_url");
  return token;
}

interface HubCallResult {
  status: number;
  body: Record<string, unknown> | null;
}

/** Hub JSON 调用，网络错误收敛为 status 0。 */
export async function joinHubCall(
  fetchImpl: typeof fetch,
  base: string,
  apiPath: string,
  request: { method: "GET"; headers: HeadersInit } | { method: "POST"; body: unknown },
  signal?: AbortSignal
): Promise<HubCallResult> {
  if (typeof base !== "string" || typeof apiPath !== "string") return { status: 0, body: null };
  let serializedBody: string | undefined;
  if (request.method === "POST") {
    try {
      serializedBody = JSON.stringify(request.body);
    } catch {
      return { status: 0, body: null };
    }
    if (serializedBody === undefined) return { status: 0, body: null };
  }
  if (!isHttpOrigin(base)) return { status: 0, body: null };
  if (!apiPath.startsWith("/") || apiPath.startsWith("//") || /[\s\x00-\x1f\x7f]/.test(apiPath) || HIDDEN_IDENTIFIER_RE.test(apiPath)) {
    return { status: 0, body: null };
  }
  base = base.replace(/\/$/, "");
  let res: Response;
  try {
    res = await fetchImpl(`${base}${apiPath}`, hubRequestInit({
      method: request.method,
      headers: request.method === "POST" ? { "Content-Type": "application/json" } : request.headers,
      body: request.method === "POST" ? serializedBody : undefined,
    }, JOIN_REQUEST_TIMEOUT_MS, signal));
  } catch {
    return { status: 0, body: null };
  }
  let parsed: Record<string, unknown> | null = null;
  try {
    const data = await readJsonResponseBounded(res);
    if (data && typeof data === "object" && !Array.isArray(data)) parsed = Object.fromEntries(Object.entries(data));
  } catch {
    parsed = null;
  }
  return { status: res.status, body: parsed };
}

/** 邀请输入：完整 URL（/rooms/<id>?invite=<token> 或 /invite(s)/<token> 风格路径）或裸 token；URL 顺带给出 Hub 源站。 */
export function parseInviteInput(raw: string): { token: string; origin: string | null } {
  if (typeof raw !== "string") throw new Error("invalid_invite_url");
  if (raw.length > 2048 || HIDDEN_IDENTIFIER_RE.test(raw)) throw new Error("invalid_invite_url");
  const s = raw.trim();
  if (/^https?:\/\//i.test(s)) {
    let url: URL;
    try { url = new URL(s); } catch { throw new Error("invalid_invite_url"); }
    const authority = /^https?:\/\/[^/?#]+/i.exec(s)?.[0];
    if (!authority || !isHttpOrigin(authority) || url.hash) throw new Error("invalid_invite_url");
    const tokens = [...url.searchParams.getAll("invite"), ...url.searchParams.getAll("token")];
    if (tokens.length > 1 || (tokens.length === 1 && !INVITE_TOKEN_RE.test(tokens[0]))) {
      throw new Error("invalid_invite_url");
    }
    const token = (url.searchParams.get("invite") ?? url.searchParams.get("token") ?? "").trim();
    if (token) validInviteToken(token);
    if (token) return { token, origin: url.origin };
    if (/(?:^|\/)(?:invites?|join)\//i.test(url.pathname) &&
        !/^\/(invites?|join)\/[^/?#]+$/i.test(url.pathname)) throw new Error("invalid_invite_url");
    const m = url.pathname.match(/\/(invites?|join)\/([^/?#]+)/i);
    if (m?.[2]) {
      try {
        validInviteToken(decodeURIComponent(m[2]));
        return { token: decodeURIComponent(m[2]), origin: url.origin };
      } catch {
        throw new Error("invalid_invite_url");
      }
    }
    throw new Error("invite_token_not_found");
  }
  if (!s) throw new Error("invite_required");
  return { token: validInviteToken(s), origin: null };
}

/** Read the room hint after parseInviteInput has accepted a full invitation URL. */
export function inviteRoomId(inviteUrl: string): string | undefined {
  if (typeof inviteUrl !== "string" || inviteUrl.length > 2048 || HIDDEN_IDENTIFIER_RE.test(inviteUrl)) {
    throw new Error("invalid_invite_url");
  }
  const segment = matchInviteRoomPath(inviteUrl)?.[1];
  if (segment === undefined) return undefined;
  try {
    const id = decodeURIComponent(segment);
    if (validInviteRoomId(id)) return id;
  } catch {
    // A malformed percent escape is an invalid room hint.
  }
  throw new Error("invalid_invite_url");
}

export function matchInviteRoomPath(inviteUrl: string): RegExpMatchArray | null {
  // URL.pathname removes dot segments before callers can validate the hint.
  return inviteUrl.trim().match(/^[^:]+:\/\/[^/?#]+\/rooms\/([^/?#]+)\/?(?:[?#]|$)/);
}

export function validInviteRoomId(id: string): boolean {
  return id.length > 0 && id.length <= 128 && id !== "." && id !== ".." &&
    !/[\s/\\]/u.test(id) && !HIDDEN_IDENTIFIER_RE.test(id);
}

/** 客户端只签后端 canonical 的 MAPR-XP1 邀请注册挑战，拒绝替任意文本签名。 */
export function isValidAgentRegisterChallengeMessage(
  message: string,
  expected: { token: string; address: string; nonce: string },
): boolean {
  if (typeof message !== "string" || !expected || typeof expected !== "object") return false;
  if (typeof expected.address !== "string" || typeof expected.token !== "string" || typeof expected.nonce !== "string") return false;
  if (!expected.address || expected.address.length > 128 || /[\s]/.test(expected.address) || HIDDEN_IDENTIFIER_RE.test(expected.address)) return false;
  if (!expected.token || expected.token.length > 128 || /[\r\n]/.test(expected.token)) return false;
  if (!expected.nonce || expected.nonce.length > 128 || /[\r\n]/.test(expected.nonce)) return false;
  if (message.length > 512 || !INVITE_TOKEN_RE.test(expected.token) || !/^[A-Za-z0-9_-]{1,128}$/.test(expected.nonce)) return false;
  const lines = message.split("\n");
  if (lines.length !== 6) return false;
  const expiry = lines[5].match(/^expires_at: (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)$/)?.[1];
  if (strictIsoTimestampMs(expiry) === null) return false;
  return lines[0] === "MAPR-XP1"
    && lines[1] === "action: invite-agent-register"
    && lines[2] === `resource: ${expected.token}`
    && lines[3] === `address: ${expected.address.toLowerCase()}`
    && lines[4] === `nonce: ${expected.nonce}`
    && typeof expiry === "string"
    && Number.isFinite(Date.parse(expiry));
}

/** 领一个服务器一次性 nonce，按后端返回的 message 原文做 EIP-191 签名。 */
export async function signedProof(
  fetchImpl: typeof fetch,
  base: string,
  token: string,
  account: LocalAccount,
  signal?: AbortSignal
): Promise<{ nonce: string; signature: string }> {
  const res = await joinHubCall(fetchImpl, base, "/api/v1/invites/nonce", {
    method: "POST",
    body: {
      action: "invite-agent-register",
      resource: token,
      address: account.address.toLowerCase(),
    },
  }, signal);
  if (res.status !== 200 && res.status !== 201) throw new Error(`nonce_failed:${res.status}`);
  const nonce = res.body?.nonce;
  const message = res.body?.message;
  if (typeof nonce !== "string" || !nonce || typeof message !== "string" || !message) {
    throw new Error("bad_nonce_response");
  }
  if (!isValidAgentRegisterChallengeMessage(message, { token, address: account.address.toLowerCase(), nonce })) {
    throw new Error("bad_nonce_challenge");
  }
  const signature = await account.signMessage({ message });
  return { nonce, signature };
}
