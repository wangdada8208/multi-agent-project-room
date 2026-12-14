import { redactSensitiveText } from "../diagnostics.ts";

const MAX_ERROR_MESSAGE_CHARS = 240;

export function boundedHttpErrorStatus(status: unknown, options: { allowZero?: boolean } = {}): number {
  if (options.allowZero) {
    return Number.isSafeInteger(status) && (status as number) >= 0 && (status as number) <= 599 ? status as number : 0;
  }
  return Number.isSafeInteger(status) && (status as number) >= 400 && (status as number) <= 599 ? status as number : 500;
}

export function boundedHttpErrorMessage(message: unknown, fallback: string): string {
  const raw = typeof message === "string" && message.trim() ? message : fallback;
  const cleaned = redactSensitiveText(raw).replace(/[\p{C}\p{Zl}\p{Zp}]+/gu, " ").replace(/\s+/gu, " ").trim();
  const bounded = [...cleaned].slice(0, MAX_ERROR_MESSAGE_CHARS).join("");
  return bounded || fallback;
}
