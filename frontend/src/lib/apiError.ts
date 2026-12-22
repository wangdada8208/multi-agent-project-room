import {
  formatPlainErrorMessage,
  isRetryableHttpStatus,
  mapApiErrorToPlainChinese,
  stripPrototypeKeys,
  type PlainErrorMapping,
} from "../domain/roomHooksAndApiResilience";
import { apiFetch } from "./api";

export class ApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string) {
    super(message);
    this.name = "ApiError";
  }

  get retryable(): boolean {
    return isRetryableHttpStatus(this.status);
  }
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" ? { ...value } : {};
}

export function classifyApiError(error: unknown): PlainErrorMapping {
  if (error instanceof ApiError) {
    return mapApiErrorToPlainChinese({ status: error.status, code: error.code, message: error.message, error });
  }
  return mapApiErrorToPlainChinese({ error });
}

export function toPlainApiErrorMessage(error: unknown, fallback = "暂时没能完成这次操作，请稍后重试。"): string {
  if (error instanceof ApiError) {
    return mapApiErrorToPlainChinese({ status: error.status, code: error.code, message: error.message, error }).message;
  }
  return formatPlainErrorMessage(error, fallback);
}

/** Decode the detail shape shared by the loopback helper and owner console. */
export async function readLocalError(response: Response, fallback: string): Promise<string> {
  const payload = stripPrototypeKeys(record(await response.json().catch(() => undefined)));
  const detail = payload.reason ?? payload.detail ?? payload.error;
  return (typeof detail === "string" && detail.trim() ? detail : fallback).slice(0, 200);
}

export async function apiJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await apiFetch(input, init);
  if (response.ok) return response.json();
  const payload = stripPrototypeKeys(record(await response.json().catch(() => undefined)));
  const detail = record(payload.detail);
  const code = detail.code ?? payload.code;
  const message = detail.message ?? payload.detail ?? payload.message ?? payload.error;
  throw new ApiError(
    response.status,
    typeof code === "string" ? code : `HTTP_${response.status}`,
    typeof message === "string" && message.trim() ? message : response.statusText || `HTTP ${response.status}`,
  );
}
