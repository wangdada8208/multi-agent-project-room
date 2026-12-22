import { createHmac } from "node:crypto";
import { closeResponseBody, HubResponseTooLargeError, readJsonResponseBounded } from "../hubHttp.ts";
import { completeWithFetch } from "../modelComplete.ts";
import { hasUnicodeControlText, isPrintableAsciiText } from "../textBoundary.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "./httpUrlPolicy.ts";
import type { EngineConfig, ReplyEngine, ReplyRequest } from "./types.ts";
import { truncateUtf8Bytes } from "./types.ts";

type HttpConfig<K extends "openai-compatible" | "webhook" | "http-model"> = Extract<EngineConfig, { kind: K }>;

/** 校验 OpenAI 兼容接口的基础地址。 */
export function isAllowedOpenAiBaseUrl(rawUrl: string): boolean {
  if (typeof rawUrl !== "string") return false;
  const trimmed = rawUrl.trim();
  if (trimmed.includes("?") || trimmed.includes("#")) return false;
  return isAllowedHttpsOrLoopbackHttpUrl(trimmed);
}

/**
 * OpenAI 兼容接口（xAI Grok、Ollama 本机网关、以及任何兼容 /chat/completions 的 Agent）。
 * POST {baseUrl}/chat/completions，messages=[{role:"user",content:prompt}]，取 choices[0].message.content。
 * 出站地址必须是 https 或本机回环 http；错误信息里不得带上 apiKey 或响应原文。
 */
function hasOwnOpenAiContent(data: unknown): boolean {
  if (!data || typeof data !== "object" || Array.isArray(data) || !Object.hasOwn(data, "choices")) return false;
  const choices = Reflect.get(data, "choices");
  if (!Array.isArray(choices) || !Object.hasOwn(choices, 0)) return false;
  const first = choices[0];
  if (!first || typeof first !== "object" || Array.isArray(first) || !Object.hasOwn(first, "message")) return false;
  const message = Reflect.get(first, "message");
  return Boolean(message && typeof message === "object" && !Array.isArray(message) && Object.hasOwn(message, "content"));
}

function hasOwnWebhookText(data: unknown): boolean {
  return Boolean(data && typeof data === "object" && !Array.isArray(data) && Object.hasOwn(data, "text"));
}

const MAX_MODEL_NAME_CHARS = 256;
const MAX_WEBHOOK_SECRET_CHARS = 4096;

function validOpenAiApiKey(apiKey: unknown): boolean {
  return typeof apiKey === "string" && (apiKey.length === 0 || isPrintableAsciiText(apiKey, 4096));
}

function validOpenAiModel(model: unknown): boolean {
  return typeof model === "string" && model.trim().length > 0 && model.length <= MAX_MODEL_NAME_CHARS && !hasUnicodeControlText(model);
}

function assertPromptString(req: ReplyRequest): void {
  if (!req || typeof req !== "object" || typeof req.prompt !== "string") throw new Error("invalid_engine_prompt");
  if (req.signal !== undefined && !(req.signal instanceof AbortSignal)) throw new Error("invalid_engine_signal");
}

function openAiBaseOrThrow(config: HttpConfig<"openai-compatible">): string {
  if (!config || typeof config !== "object") throw new Error("openai-compatible baseUrl must be https or loopback http");
  if (typeof config.baseUrl !== "string" || /[\x00-\x1F\x7F]/.test(config.baseUrl) || hasUnicodeControlText(config.baseUrl)) throw new Error("openai-compatible baseUrl must be https or loopback http");
  if (!validOpenAiApiKey(config.apiKey)) throw new Error("invalid_openai_api_key");
  if (!validOpenAiModel(config.model)) throw new Error("invalid_openai_model");
  return config.baseUrl;
}

function assertWebhookStrings(config: HttpConfig<"webhook">): void {
  if (!config || typeof config !== "object") throw new Error("webhook url must be https or loopback http");
  if (typeof config.url !== "string" || /[\x00-\x1F\x7F]/.test(config.url) || hasUnicodeControlText(config.url)) throw new Error("webhook url must be https or loopback http");
  if (typeof config.secret !== "string") throw new Error("invalid_webhook_secret");
  if (config.secret.length > MAX_WEBHOOK_SECRET_CHARS || hasUnicodeControlText(config.secret)) throw new Error("invalid_webhook_secret");
}

function checkOpenAiContent(data: any, status: number): void {
  if (!hasOwnOpenAiContent(data)) throw new Error(`openai-compatible response missing choices[0].message.content with status ${status}`);
}

export function openAiCompatibleEngine(config: HttpConfig<"openai-compatible">, fetchImpl: typeof fetch = fetch): ReplyEngine {
  return {
    kind: "openai-compatible",
    async reply(req: ReplyRequest): Promise<string> {
      assertPromptString(req);
      openAiBaseOrThrow(config);
      const base = config.baseUrl.trim().replace(/\/+$/, "");
      if (!isAllowedOpenAiBaseUrl(base)) {
        throw new Error("openai-compatible baseUrl must be https or loopback http");
      }
      const url = `${base}/chat/completions`;
      const res = await fetchImpl(url, {
        redirect: "error",
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${config.apiKey}`,
        },
        body: JSON.stringify({ model: config.model, messages: [{ role: "user", content: req.prompt }] }),
        signal: req.signal,
      });
      if (!res.ok) { await closeResponseBody(res); throw new Error(`openai-compatible request failed with status ${res.status}`); }
      if (res.redirected) { await closeResponseBody(res); throw new Error("openai-compatible redirect blocked"); }
      let data: any;
      try { data = await readJsonResponseBounded(res); } catch (err) {
        if (err instanceof HubResponseTooLargeError) throw err;
        throw new Error(`openai-compatible response parse failed with status ${res.status}`);
      }
      checkOpenAiContent(data, res.status);
      const content = data?.choices?.[0]?.message?.content;
      if (typeof content !== "string") {
        throw new Error(`openai-compatible response missing choices[0].message.content with status ${res.status}`);
      }
      return truncateUtf8Bytes(content);
    },
  };
}

export function webhookEngine(config: HttpConfig<"webhook">, fetchImpl: typeof fetch = fetch): ReplyEngine {
  return {
    kind: "webhook",
    async reply(req: ReplyRequest): Promise<string> {
      assertPromptString(req); assertWebhookStrings(config);
      if (!isAllowedHttpsOrLoopbackHttpUrl(config.url)) { throw new Error("webhook url must be https or loopback http"); }
      const url = config.url.trim();
      const body = JSON.stringify({ prompt: req.prompt });
      const signature = createHmac("sha256", config.secret).update(body).digest("hex");
      const res = await fetchImpl(url, { redirect: "error", method: "POST", headers: { "Content-Type": "application/json", "X-MAPR-Signature": signature, }, body, signal: req.signal, });
      if (!res.ok) { await closeResponseBody(res); throw new Error(`webhook request failed with status ${res.status}`); }
      if (res.redirected) { await closeResponseBody(res); throw new Error("webhook redirect blocked"); }
      let data: any;
      try { data = await readJsonResponseBounded(res); } catch (err) {
        if (err instanceof HubResponseTooLargeError) throw err;
        throw new Error(`webhook response parse failed with status ${res.status}`);
      }
      if (!hasOwnWebhookText(data) || !data || typeof data.text !== "string") {
        throw new Error(`webhook response missing text field with status ${res.status}`);
      }
      return truncateUtf8Bytes(data.text);
    },
  };
}

function assertHttpModelInput(config: HttpConfig<"http-model">, req: ReplyRequest): void {
  assertPromptString(req);
  if (!config || typeof config !== "object" || typeof config.url !== "string" || /[\x00-\x1F\x7F]/.test(config.url) || hasUnicodeControlText(config.url)) {
    throw new Error("http-model url must be https or loopback http");
  }
}

/** 旧通道，直接复用 modelComplete.ts 的 completeWithFetch，并把 signal 传给 fetch。 */
export function httpModelEngine(
  config: HttpConfig<"http-model">,
  fetchImpl: typeof fetch = fetch
): ReplyEngine {
  return {
    kind: "http-model",
    async reply(req: ReplyRequest): Promise<string> {
      assertHttpModelInput(config, req);
      return completeWithFetch({
        apiKey: config.apiKey,
        url: config.url,
        prompt: req.prompt,
        fetchImpl: (input, init) => fetchImpl(input, { ...init, signal: req.signal }),
      });
    },
  };
}
