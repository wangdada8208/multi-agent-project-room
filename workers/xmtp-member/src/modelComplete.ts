import { closeResponseBody, HubResponseTooLargeError, hubRequestInit, readJsonResponseBounded } from "./hubHttp.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "./engines/httpUrlPolicy.ts";
import { truncateUtf8Bytes } from "./engines/types.ts";
import { hasInvisibleUnicodeControlText, isPrintableAsciiText, stripInvisibleUnicodeControlText } from "./textBoundary.ts";

const MAX_MODEL_PROMPT_BYTES = 64 * 1024;

function validModelPrompt(prompt: unknown): prompt is string {
  return (
    typeof prompt === "string" &&
    prompt.length > 0 &&
    Buffer.byteLength(prompt, "utf8") <= MAX_MODEL_PROMPT_BYTES &&
    !hasInvisibleUnicodeControlText(prompt, { allowJoiners: true })
  );
}

export interface CompleteWithFetchInput {
  apiKey: string;
  url: string;
  prompt: string;
  fetchImpl?: typeof fetch;
}

function assertOwnModelText(data: unknown, status: number): void {
  if (!data || typeof data !== "object" || Array.isArray(data) || !Object.hasOwn(data, "text")) {
    throw new Error(`Model response missing text field with status: ${status}`);
  }
}

export async function completeWithFetch(input: CompleteWithFetchInput): Promise<string> {
  assertModelInput(input);
  if (!isPrintableAsciiText(input.apiKey, 4096)) throw new Error("invalid_model_api_key");
  if (!validModelPrompt(input.prompt)) throw new Error("invalid_model_prompt");
  if (!isAllowedHttpsOrLoopbackHttpUrl(input.url)) {
    throw new Error("model url must be https or loopback http");
  }
  const fetchFn = input.fetchImpl ?? fetch;
  const res = await fetchFn(input.url, {
    redirect: "error",
    ...hubRequestInit({}),
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${input.apiKey}`,
    },
    body: JSON.stringify({ prompt: input.prompt }),
  });

  if (!res.ok) {
    await closeResponseBody(res);
    throw new Error(`Model request failed with status: ${res.status}`);
  }

  let data: any;
  try {
    data = await readJsonResponseBounded(res);
  } catch (err) {
    if (err instanceof HubResponseTooLargeError) throw err;
    throw new Error(`Model response parse failed with status: ${res.status}`);
  }

  assertOwnModelText(data, res.status);
  if (!data || typeof data.text !== "string") {
    throw new Error(`Model response missing text field with status: ${res.status}`);
  }

  data.text = stripInvisibleUnicodeControlText(data.text, { allowJoiners: true });
  return truncateUtf8Bytes(data.text);
}

function assertModelInput(input: unknown): asserts input is CompleteWithFetchInput {
  if (!input || typeof input !== "object") throw new Error("invalid_model_input");
  const url = (input as CompleteWithFetchInput).url;
  if (typeof url !== "string" || url.length > 2048 || /[\s\\]/u.test(url)) {
    throw new Error("model url must be https or loopback http");
  }
}
