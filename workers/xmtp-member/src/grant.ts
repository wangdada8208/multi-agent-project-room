import { createHash, randomUUID } from "node:crypto";
import { verifyMessage } from "viem";
import { privateKeyToAccount } from "viem/accounts";
import { canonicalStringify, normalizeScope } from "./canonical.ts";
import { isAddress, isDateRange, isWireGrant, type DateRange, type Grant } from "./envelope.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";

export const GRANT_TTL_MS = 10 * 60 * 1000;

/** canonical JSON 哈希：键序稳定，跨实现可复现。 */
export function hashPayload(payload: unknown): string {
  return createHash("sha256").update(canonicalStringify(payload)).digest("hex");
}

const MAX_DATE_UNIX_MS = 8.64e15;

function grantExpiry(now: Date): string {
  if (!(now instanceof Date)) throw new Error("invalid_grant_clock");
  const start = now.getTime();
  if (!Number.isFinite(start)) throw new Error("invalid_grant_clock");
  const expiry = start + GRANT_TTL_MS;
  if (!Number.isFinite(expiry) || expiry > MAX_DATE_UNIX_MS || expiry < -MAX_DATE_UNIX_MS) {
    throw new Error("grant_expiry_overflow");
  }
  if (expiry > MAX_GRANT_TIMESTAMP_MS || expiry < MIN_GRANT_TIMESTAMP_MS) throw new Error("grant_expiry_overflow");
  return new Date(expiry).toISOString();
}

const MIN_GRANT_TIMESTAMP_MS = Date.parse("0000-01-01T00:00:00.000Z");
const MAX_GRANT_TIMESTAMP_MS = Date.parse("9999-12-31T23:59:59.999Z");

export function buildGrant(input: {
  owner: string;
  audience: string;
  requestId: string;
  scope: string;
  constraints: DateRange;
  payload: unknown;
  now: Date;
}): Grant {
  const owner = typeof input.owner === "string" ? input.owner.toLowerCase() : "";
  const audience = typeof input.audience === "string" ? input.audience.toLowerCase() : "";
  const scope = typeof input.scope === "string" ? normalizeScope(input.scope) : "";
  if (
    !isAddress(owner) ||
    !isValidAudience(audience) ||
    !isBoundedGrantText(input.requestId, 64) ||
    input.requestId.trim().length === 0 ||
    !isBoundedGrantText(scope, 64) ||
    !(isDateRange(input.constraints) || isEmptyRange(input.constraints))
  ) {
    throw new Error("invalid_grant_input");
  }
  return {
    grant_id: randomUUID(),
    owner: input.owner.toLowerCase(),
    audience: input.audience.toLowerCase(),
    request_id: input.requestId,
    scope: normalizeScope(input.scope),
    constraints: {
      date_from: input.constraints.date_from,
      date_to: input.constraints.date_to,
    },
    payload_hash: hashPayload(input.payload),
    expires_at: grantExpiry(input.now),
    max_uses: 1,
  };
}

function grantMessage(grant: Grant): string {
  return (
    "MAPR1-GRANT " +
    JSON.stringify([
      grant.grant_id,
      grant.owner,
      grant.audience,
      grant.request_id,
      grant.scope,
      grant.constraints.date_from,
      grant.constraints.date_to,
      grant.payload_hash,
      grant.expires_at,
      grant.max_uses,
    ])
  );
}

export async function signGrant(grant: Grant, privateKey: string): Promise<string> {
  if (!okSignGrant(grant)) throw new Error("invalid_grant_input");
  const account = privateKeyToAccount(privateKey as `0x${string}`);
  if (account.address.toLowerCase() !== grant.owner) {
    throw new Error("grant owner does not match signing key");
  }
  return account.signMessage({ message: grantMessage(grant) });
}

/**
 * action_result 的结果签名消息：grant 本身只绑 params_hash，
 * status/receipt/summary 必须由 owner 单独签名，否则转发路径上任何一环
 * 都能把 executed 改成 failed/uncertain 或换掉外部回执号而不被发现。
 */
function actionResultMessage(input: {
  grant_id: string;
  request_id: string;
  params_hash: string;
  status: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
}): string {
  return (
    "MAPR1-RESULT " +
    JSON.stringify([
      input.grant_id,
      input.request_id,
      input.params_hash,
      input.status,
      input.receipt ?? "",
      input.summary ?? "",
    ])
  );
}

export async function signActionResult(
  input: {
    grant_id: string;
    request_id: string;
    params_hash: string;
    status: "executed" | "failed" | "uncertain";
    receipt?: string;
    summary?: string;
  },
  privateKey: string
): Promise<string> {
  chkRes(input);
  const account = privateKeyToAccount(privateKey as `0x${string}`);
  return account.signMessage({ message: actionResultMessage(input) });
}

function validResultSigInput(input: { owner: string; status: string; signature?: string }): boolean {
  return isAddress(input.owner) &&
    (input.status === "executed" || input.status === "failed" || input.status === "uncertain") &&
    typeof input.signature === "string" &&
    /^0x[0-9a-fA-F]{130,}$/.test(input.signature);
}

/** 验证 action_result 的结果签名确实是 grant.owner 对「收到的这组值」签的。 */
export async function verifyActionResultSignature(input: {
  owner: string;
  grant_id: string;
  request_id: string;
  params_hash: string;
  status: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
  signature?: string;
}): Promise<boolean> {
  if (!validResultSigShape(input) || !validResultSigInput(input) || !optS(input)) return false;
  if (typeof input.signature !== "string" || input.signature.length === 0) return false;
  try {
    return await verifyMessage({
      address: input.owner as `0x${string}`,
      message: actionResultMessage(input),
      signature: input.signature as `0x${string}`,
    });
  } catch {
    return false;
  }
}

function isValidAudience(value: unknown): value is string {
  if (value === "." || value === "..") return false;
  return typeof value === "string" && (isAddress(value) || /^[a-zA-Z0-9_.-]{1,64}$/.test(value));
}

export function isValidGrantAudience(value: unknown): value is string {
  return isValidAudience(value);
}

function isEmptyRange(value: any): boolean {
  // 写动作的批准没有时间范围语义，统一用空对占位；数据披露仍是真实 DateRange。
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  if (Object.keys(value).length !== 2 || !Object.hasOwn(value, "date_from") || !Object.hasOwn(value, "date_to")) return false;
  return !!value && typeof value === "object" && value.date_from === "" && value.date_to === "";
}

function isBoundedGrantText(value: unknown, max: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= max && !/[\x00-\x1F\x7F]/.test(value) && !hasUnicodeControlText(value);
}

const GRANT_TIMESTAMP_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?Z$/;

function isGrantTimestamp(value: unknown): value is string {
  if (typeof value !== "string") return false;
  const match = GRANT_TIMESTAMP_RE.exec(value);
  if (!match) return false;
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  const millisecond = Number((match[7] ?? "0").padEnd(3, "0"));
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59) return false;
  const date = new Date(Date.UTC(year, month - 1, day, hour, minute, second, millisecond));
  date.setUTCFullYear(year);
  date.setUTCMonth(month - 1, day);
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day &&
    date.getUTCHours() === hour &&
    date.getUTCMinutes() === minute &&
    date.getUTCSeconds() === second &&
    date.getUTCMilliseconds() === millisecond
  );
}

function isGrant(value: any): value is Grant {
  return (
    isWireGrant(value) &&
    !!value &&
    typeof value === "object" &&
    isBoundedGrantText(value.grant_id, 64) &&
    isAddress(value.owner) &&
    isValidAudience(value.audience) &&
    isBoundedGrantText(value.request_id, 64) &&
    isBoundedGrantText(value.scope, 64) &&
    (isDateRange(value.constraints) || isEmptyRange(value.constraints)) &&
    typeof value.payload_hash === "string" &&
    /^[0-9a-f]{64}$/.test(value.payload_hash) &&
    isGrantTimestamp(value.expires_at) &&
    value.max_uses === 1
  );
}

export type VerifyResult =
  | { ok: true }
  | {
      ok: false;
      reason:
        | "malformed"
        | "wrong_owner"
        | "wrong_audience"
        | "expired"
        | "payload_mismatch"
        | "bad_signature";
    };

export async function verifyGrant(input: {
  grant: unknown;
  signature: string;
  expectedOwner: string;
  expectedAudience: string;
  /** 与 payload 二选一：已知期望哈希时直接比对（如 action_result 只带 params_hash）。 */
  payload?: unknown;
  expectedPayloadHash?: string;
  now: Date;
}): Promise<VerifyResult> {
  if (!isGrant(input.grant)) return { ok: false, reason: "malformed" };
  const grant = input.grant;
  if (typeof input.expectedOwner !== "string") return { ok: false, reason: "wrong_owner" };
  if (grant.owner !== input.expectedOwner.toLowerCase()) return { ok: false, reason: "wrong_owner" };
  if (typeof input.expectedAudience !== "string") return { ok: false, reason: "wrong_audience" };
  if (grant.audience !== input.expectedAudience.toLowerCase()) {
    return { ok: false, reason: "wrong_audience" };
  }
  if (!(input.now instanceof Date)) return { ok: false, reason: "expired" };
  const nowMs = input.now.getTime();
  if (!Number.isFinite(nowMs) || Date.parse(grant.expires_at) <= nowMs) return { ok: false, reason: "expired" };
  let expectedHash = input.expectedPayloadHash;
  if (expectedHash === undefined && input.payload !== undefined) {
    try {
      expectedHash = hashPayload(input.payload);
    } catch {
      return { ok: false, reason: "payload_mismatch" };
    }
  }
  if (expectedHash === undefined || grant.payload_hash !== expectedHash) {
    return { ok: false, reason: "payload_mismatch" };
  }
  if (typeof input.signature !== "string" || input.signature.length === 0) {
    return { ok: false, reason: "bad_signature" };
  }
  let valid = false;
  try {
    valid = await verifyMessage({
      address: grant.owner as `0x${string}`,
      message: grantMessage(grant),
      signature: assertSig(input.signature),
    });
  } catch {
    valid = false;
  }
  return valid ? { ok: true } : { ok: false, reason: "bad_signature" };
}

function validResultSigShape(i: { grant_id: string; request_id: string; params_hash: string; signature?: string }): boolean {
  return isBoundedGrantText(i.grant_id, 64) && isBoundedGrantText(i.request_id, 64) &&
    typeof i.params_hash === "string" && /^[0-9a-f]{64}$/.test(i.params_hash) && sigOk(i.signature);
}

/** Verify only the owner's grant signature. Expiry and audience policy remain the caller's decision. */
export async function verifyGrantSignature(grant: unknown, signature: unknown): Promise<boolean> {
  if (!isGrant(grant) || typeof signature !== "string" || signature.length === 0) return false;
  if (!sigOk(signature)) return false;
  try {
    return await verifyMessage({
      address: grant.owner as `0x${string}`,
      message: grantMessage(grant),
      signature: signature as `0x${string}`,
    });
  } catch {
    return false;
  }
}

const MAX_SIG_HEX = 4096;
function sigOk(v: unknown): v is string {
  return typeof v === "string" && v.length >= 132 && v.length <= MAX_SIG_HEX && v.length % 2 === 0 && /^0x[0-9a-fA-F]+$/.test(v);
}
function assertSig(v: string): `0x${string}` {
  if (!sigOk(v)) throw new Error("bad_signature");
  return v as `0x${string}`;
}

function optS(i: { receipt?: unknown; summary?: unknown }): boolean {
  return (i.receipt === undefined || typeof i.receipt === "string") && (i.summary === undefined || typeof i.summary === "string");
}
function okSignGrant(grant: unknown): grant is Grant {
  if (!grant || typeof grant !== "object") return false;
  const g = grant as Grant;
  return isBoundedGrantText(g.grant_id, 64) && isAddress(g.owner) && isValidAudience(g.audience) &&
    isBoundedGrantText(g.request_id, 64) && isBoundedGrantText(g.scope, 64) &&
    typeof g.payload_hash === "string" && /^[0-9a-f]{64}$/.test(g.payload_hash) &&
    typeof g.expires_at === "string" && g.max_uses === 1 &&
    (isDateRange(g.constraints) || isEmptyRange(g.constraints));
}
function chkRes(input: {
  grant_id: string;
  request_id: string;
  params_hash: string;
  status: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
}): void {
  if (
    !isBoundedGrantText(input.grant_id, 64) ||
    !isBoundedGrantText(input.request_id, 64) ||
    typeof input.params_hash !== "string" ||
    !/^[0-9a-f]{64}$/.test(input.params_hash) ||
    (input.receipt !== undefined && typeof input.receipt !== "string") ||
    (input.summary !== undefined && typeof input.summary !== "string")
  ) {
    throw new Error("invalid_grant_input");
  }
}
