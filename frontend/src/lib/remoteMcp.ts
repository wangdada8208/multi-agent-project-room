import { apiFetch } from "./api/io";
import {
  isPlainRecord,
  isValidRemoteMcpScopeValue,
  isValidRemoteMcpUrl,
  redactRemoteMcpSecrets,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

export const REMOTE_MCP_SCOPES = ["read", "write", "tasks", "approvals"] as const;
export type RemoteMcpScope = (typeof REMOTE_MCP_SCOPES)[number];

export interface RemoteMcpTokenView {
  id: string;
  room_id: string;
  name: string;
  token_preview: string;
  scopes: RemoteMcpScope[];
  created_at: string | null;
  expires_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
  last_client_name: string | null;
}

/** 创建响应是唯一允许携带完整 secret 的形状；它只在调用方本次内存里流动。 */
export interface CreatedRemoteMcpToken extends RemoteMcpTokenView {
  token: string;
  mcp_url: string;
}

export interface CreateRemoteMcpTokenInput {
  room_id: string;
  name: string;
  scopes: RemoteMcpScope[];
  expires_in_days: number;
}

export class RemoteMcpError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "RemoteMcpError";
    this.status = status;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return isPlainRecord(value);
}

function redactSecrets(message: string): string {
  return redactRemoteMcpSecrets(message);
}

function requiredString(record: Record<string, unknown>, key: string): string | null {
  const value = record[key];
  return typeof value === "string" && value.trim() ? value : null;
}

function nullableString(record: Record<string, unknown>, key: string): string | null {
  const value = record[key];
  return typeof value === "string" && value.trim() ? value : null;
}

function isRemoteMcpScope(value: unknown): value is RemoteMcpScope {
  return isValidRemoteMcpScopeValue(value);
}

function parseScopes(value: unknown): RemoteMcpScope[] | null {
  if (!Array.isArray(value)) return null;
  const scopes: RemoteMcpScope[] = [];
  for (const item of value) {
    if (!isRemoteMcpScope(item) || scopes.includes(item)) return null;
    scopes.push(item);
  }
  return scopes.length ? scopes : null;
}

function parseTokenMetadata(value: unknown): RemoteMcpTokenView | null {
  if (!isRecord(value)) return null;
  const id = requiredString(value, "id");
  const roomId = requiredString(value, "room_id");
  const name = requiredString(value, "name");
  const preview = requiredString(value, "token_preview");
  const expiresAt = requiredString(value, "expires_at");
  const scopes = parseScopes(value.scopes);
  if (!id || !roomId || !name || !preview || !expiresAt || !scopes) return null;
  return {
    id,
    room_id: roomId,
    name,
    token_preview: preview,
    scopes,
    created_at: nullableString(value, "created_at"),
    expires_at: expiresAt,
    revoked_at: nullableString(value, "revoked_at"),
    last_used_at: nullableString(value, "last_used_at"),
    last_client_name: nullableString(value, "last_client_name"),
  };
}

function mcpUrlIsSafe(value: string): boolean {
  if (!isValidRemoteMcpUrl(value)) return false;
  try {
    const url = new URL(value);
    return (url.protocol === "https:" || url.protocol === "http:")
      && url.pathname.includes("/api/v1/mcp/")
      && !url.searchParams.has("token")
      && !url.hash;
  } catch {
    return false;
  }
}

function parseCreatedToken(value: unknown): CreatedRemoteMcpToken | null {
  const metadata = parseTokenMetadata(value);
  if (!metadata || !isRecord(value)) return null;
  const token = requiredString(value, "token");
  const mcpUrl = requiredString(value, "mcp_url");
  if (!token || !token.startsWith("rmt_") || !mcpUrl || !mcpUrlIsSafe(mcpUrl)) return null;
  return { ...metadata, token, mcp_url: mcpUrl };
}

async function readResponseJson(response: Response, fallback: string): Promise<unknown> {
  if (!response.ok) {
    let detail = "";
    try {
      const body: unknown = await response.json();
      if (isRecord(body)) {
        const raw = body.detail ?? body.reason ?? body.error;
        if (typeof raw === "string") detail = raw;
        else if (isRecord(raw) && typeof raw.message === "string") detail = raw.message;
      }
    } catch {
      /* 非 JSON 错误用兜底文案 */
    }
    throw new RemoteMcpError(redactSecrets((detail || fallback).slice(0, 200)), response.status);
  }
  try {
    return await response.json();
  } catch {
    throw new RemoteMcpError("远端接入服务返回了无法读取的内容", response.status);
  }
}

function invalidResponse(): RemoteMcpError {
  return new RemoteMcpError("远端接入服务返回格式不正确", 0);
}

export function validateCreateInput(input: CreateRemoteMcpTokenInput): CreateRemoteMcpTokenInput {
  const name = input.name.trim();
  if (!input.room_id.trim()) throw new RemoteMcpError("请先选择房间", 0);
  if (!name || name.length > 80) throw new RemoteMcpError("连接名称需要是 1 到 80 个字符", 0);
  if (!input.scopes.length) throw new RemoteMcpError("请至少选择一项权限", 0);
  if (!Number.isInteger(input.expires_in_days) || input.expires_in_days < 1 || input.expires_in_days > 30) {
    throw new RemoteMcpError("有效期需要在 1 到 30 天之间", 0);
  }
  return { ...input, name, expires_in_days: input.expires_in_days };
}

/** POST /api/v1/remote-mcp/tokens。完整 token 只作为本次返回值存在，调用方不得写入缓存或存储。 */
export async function createRemoteMcpToken(input: CreateRemoteMcpTokenInput): Promise<CreatedRemoteMcpToken> {
  const valid = validateCreateInput(input);
  const response = await apiFetch("/api/v1/remote-mcp/tokens", {
    method: "POST",
    cache: "no-store",
    body: JSON.stringify(valid),
  });
  const body = await readResponseJson(response, "生成接入密钥失败，请重试");
  const created = parseCreatedToken(body);
  if (!created) throw invalidResponse();
  return created;
}

/** GET /api/v1/remote-mcp/tokens?room_id=...；返回值显式重建，丢弃任何意外出现的 secret 字段。 */
export async function listRemoteMcpTokens(roomId: string): Promise<RemoteMcpTokenView[]> {
  if (!roomId.trim()) return [];
  const response = await apiFetch(`/api/v1/remote-mcp/tokens?room_id=${encodeURIComponent(roomId)}`, {
    cache: "no-store",
  });
  const body = await readResponseJson(response, "读取接入密钥失败，请重试");
  const rows = Array.isArray(body) ? body
    : isRecord(body) && Array.isArray(body.tokens) ? body.tokens
    : isRecord(body) && Array.isArray(body.data) ? body.data
    : null;
  if (!rows) throw invalidResponse();
  const tokens: RemoteMcpTokenView[] = [];
  for (const row of rows) {
    const parsed = parseTokenMetadata(row);
    if (!parsed) throw invalidResponse();
    tokens.push(parsed);
  }
  return tokens;
}

/** DELETE /api/v1/remote-mcp/tokens/{id}。 */
export async function revokeRemoteMcpToken(tokenId: string): Promise<void> {
  const response = await apiFetch(`/api/v1/remote-mcp/tokens/${encodeURIComponent(tokenId)}`, {
    method: "DELETE",
    cache: "no-store",
  });
  if (!response.ok) await readResponseJson(response, "吊销接入密钥失败，请重试");
}

export function remoteMcpTokenMetadata(created: CreatedRemoteMcpToken): RemoteMcpTokenView {
  return {
    id: created.id,
    room_id: created.room_id,
    name: created.name,
    token_preview: created.token_preview,
    scopes: [...created.scopes],
    created_at: created.created_at,
    expires_at: created.expires_at,
    revoked_at: created.revoked_at,
    last_used_at: created.last_used_at,
    last_client_name: created.last_client_name,
  };
}

export function remoteMcpUrlFor(hubOrigin: string, roomId: string): string {
  if (!hubOrigin.trim() || !roomId.trim()) return "";
  return `${hubOrigin.trim().replace(/\/+$/u, "")}/api/v1/mcp/${encodeURIComponent(roomId)}`;
}

export function isRemoteMcpUnavailable(error: unknown): boolean {
  if (!(typeof error === "object" && error !== null) || !("status" in error)) return false;
  const status = error.status;
  return status === 404 || status === 501;
}

export function formatRemoteMcpError(error: unknown, fallback = "操作失败，请重试"): string {
  if (isRemoteMcpUnavailable(error)) return "云端远程接入通道准备中，服务开放后再生成接入密钥。";
  if (error instanceof Error && error.message.trim()) return redactSecrets(error.message);
  return fallback;
}
