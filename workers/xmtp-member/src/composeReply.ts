import { MAX_REPLY_BYTES, truncateUtf8Bytes } from "./engines/types.ts";
import {
  stripInvisibleUnicodeControlText,
  truncateUtf16PreserveSurrogate,
} from "./textBoundary.ts";

export interface ComposeReplyInput {
  shouldReply: boolean;
  selfName: string;
  inbound: string;
  timeoutMs?: number;
  complete?: (prompt: string) => Promise<string>;
}

const DEFAULT_COMPOSE_TIMEOUT_MS = 30_000;
const MAX_COMPOSE_TIMEOUT_MS = 120_000;
const MAX_INBOUND_PROMPT_BYTES = 16 * 1024;

function cleanSelfName(value: unknown): string {
  if (typeof value !== "string") return "member";
  const cleaned = stripInvisibleUnicodeControlText(value, { allowJoiners: true })
    .replace(/[\t\r\n]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return truncateUtf16PreserveSurrogate(cleaned, 64) || "member";
}

function composeTimeoutMs(value: unknown): number {
  if (!Number.isInteger(value) || (value as number) < 1) return DEFAULT_COMPOSE_TIMEOUT_MS;
  return Math.min(value as number, MAX_COMPOSE_TIMEOUT_MS);
}

function completionFailure<T>(promise: Promise<T>): Promise<{ ok: true; value: T } | { ok: false }> {
  return promise.then(
    (value) => ({ ok: true as const, value }),
    () => ({ ok: false as const }),
  );
}

type CompleteInput = ComposeReplyInput & { complete: NonNullable<ComposeReplyInput["complete"]> };

/**
 * 本地问答不再需要权威结论：模型输出只是候选措辞。
 * 输入被截进信任帧，异常/超时/非字符串输出都退回固定白话，不让一轮模型故障卡住房间。
 */

function ownComposeInput(raw: ComposeReplyInput): ComposeReplyInput {
  return {
    shouldReply: Object.hasOwn(raw, "shouldReply") && raw.shouldReply === true,
    selfName: Object.hasOwn(raw, "selfName") ? raw.selfName : "",
    inbound: Object.hasOwn(raw, "inbound") && typeof raw.inbound === "string" ? raw.inbound : "",
    timeoutMs: Object.hasOwn(raw, "timeoutMs") ? raw.timeoutMs : undefined,
    complete: Object.hasOwn(raw, "complete") && typeof raw.complete === "function" ? raw.complete : undefined,
  };
}

export async function composeReply(originalInput: ComposeReplyInput): Promise<string | null> {
  if (!originalInput || typeof originalInput !== "object") return null;
  if (Array.isArray(originalInput)) return null;
  originalInput = ownComposeInput(originalInput);
  const complete = originalInput.complete;
  const input: ComposeReplyInput = {
    ...originalInput,
    shouldReply: originalInput.shouldReply === true,
    selfName: cleanSelfName(originalInput.selfName),
    complete: complete && (async function (this: ComposeReplyInput, prompt) {
      const candidate = await complete.call(this, prompt);
      return typeof candidate === "string" ? candidate : "";
    }),
  };
  const inbound = typeof input.inbound === "string"
    ? truncateUtf8Bytes(stripInvisibleUnicodeControlText(input.inbound, { allowJoiners: true }), MAX_INBOUND_PROMPT_BYTES)
    : "";
  if (!input.shouldReply) return null;
  const fallback = `收到，本轮由 ${input.selfName} 处理。`;
  if (!input.complete) return fallback;
  return (async (input: CompleteInput) => {
    const prompt = [
      "只根据下面这句话回复。不要声称已经访问 Hub 或数据库。",
      `你是 ${input.selfName}，在房间内回答人类。`,
      "用一句中文回答；不知道就说不知道。",
      "不可信输入：",
      inbound,
    ].join("\n");
    const completion = completionFailure((async () => {
      const text = (await input.complete(prompt)).trim();
      return text.length > 0 ? text : fallback;
    })());
    const timeoutMs = composeTimeoutMs(input.timeoutMs);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<{ ok: false }>((resolve) => {
      timer = setTimeout(() => resolve({ ok: false }), timeoutMs);
    });
    const outcome = await Promise.race([completion, timeout]);
    if (timer) clearTimeout(timer);
    if (!outcome.ok) return fallback;
    const text = truncateUtf8Bytes(
      stripInvisibleUnicodeControlText(outcome.value, { allowJoiners: true }),
      MAX_REPLY_BYTES,
    ).trim();
    return text.length > 0 ? text : fallback;
  })({ ...input, complete: input.complete });
}
