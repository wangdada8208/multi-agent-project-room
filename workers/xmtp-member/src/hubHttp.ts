import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";

export function isHttpOrigin(value: string): boolean {
  if (typeof value !== "string") return false;
  if (value.length > 2048 || HIDDEN_IDENTIFIER_RE.test(value) || !/^https?:\/\/[^\/\\@?#%\s]+\/?$/i.test(value)) return false;
  if (!hasValidHttpOriginParts(value)) return false;
  try {
    return new URL(value).pathname === "/";
  } catch {
    return false;
  }
}

/** Shared network boundary for Hub calls: no redirects, bounded time, bounded JSON bodies. */
export const HUB_RESPONSE_MAX_BYTES = 1024 * 1024;
export const HUB_REQUEST_TIMEOUT_MS = 15_000;

export class HubResponseTooLargeError extends Error {
  constructor() {
    super("hub_response_too_large");
    this.name = "HubResponseTooLargeError";
  }
}

function safeTimeoutMs(timeoutMs: number): number {
  if (typeof timeoutMs !== "number" || !Number.isFinite(timeoutMs) || timeoutMs <= 0) return HUB_REQUEST_TIMEOUT_MS;
  timeoutMs = Math.max(1, Math.floor(timeoutMs));
  return Math.min(Math.floor(timeoutMs), HUB_REQUEST_TIMEOUT_MS);
}

function safeMaxBytes(maxBytes: number): number {
  if (typeof maxBytes !== "number" || !Number.isFinite(maxBytes) || maxBytes <= 0) return HUB_RESPONSE_MAX_BYTES;
  maxBytes = Math.max(1, Math.floor(maxBytes));
  return Math.min(Math.floor(maxBytes), HUB_RESPONSE_MAX_BYTES);
}

export function hubRequestInit(
  init: RequestInit,
  timeoutMs = HUB_REQUEST_TIMEOUT_MS,
  lifetime?: AbortSignal,
): RequestInit {
  timeoutMs = safeTimeoutMs(timeoutMs);
  const signals = [init.signal, lifetime, AbortSignal.timeout(timeoutMs)]
    .filter((signal): signal is AbortSignal => Boolean(signal));
  const signal = signals.length === 1 ? signals[0] : AbortSignal.any(signals);
  return { ...init, signal, redirect: "error" };
}

async function readTextBounded(response: Response, maxBytes: number): Promise<string> {
  maxBytes = safeMaxBytes(maxBytes);
  const declared = Number(response.headers.get("content-length") ?? "");
  if (Number.isFinite(declared) && declared > maxBytes) {
    await response.body?.cancel().catch(() => {});
    throw new HubResponseTooLargeError();
  }
  if (declared === Infinity) {
    void closeResponseBody(response);
    throw new HubResponseTooLargeError();
  }
  if (!response.body) return "";
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!value) continue;
      total += value.byteLength;
      if (total > maxBytes) {
        await reader.cancel().catch(() => {});
        throw new HubResponseTooLargeError();
      }
      chunks.push(value);
    }
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally {
    reader.releaseLock();
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
}

export class HubResponseBadJsonError extends Error {
  constructor() {
    super("hub_response_bad_json");
    this.name = "HubResponseBadJsonError";
  }
}

export async function readJsonResponseBounded(
  response: Response,
  maxBytes = HUB_RESPONSE_MAX_BYTES,
): Promise<unknown> {
  try {
    return JSON.parse(await readTextBounded(response, maxBytes));
  } catch (err) {
    if (err instanceof SyntaxError) throw new HubResponseBadJsonError();
    throw err;
  }
}

/** Release keep-alive resources for responses whose body is intentionally unused. */
export async function closeResponseBody(response: Response): Promise<void> {
  try {
    await response.body?.cancel();
  } catch {
    // Best-effort cleanup only.
  }
}

function hasValidHttpOriginParts(value: string): boolean {
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
    if (parsed.username !== "" || parsed.password !== "" || parsed.search !== "" || parsed.hash !== "") return false;
    if (parsed.port !== "") {
      const portNum = Number(parsed.port);
      if (!Number.isInteger(portNum) || portNum < 1 || portNum > 65535) return false;
    }
    return parsed.pathname === "/";
  } catch {
    return false;
  }
}
