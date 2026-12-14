import { closeResponseBody, HubResponseTooLargeError, readJsonResponseBounded } from "./hubHttp.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "./engines/httpUrlPolicy.ts";
import { truncateUtf8Bytes } from "./engines/types.ts";
import { isPrintableAsciiText } from "./textBoundary.ts";

export interface CompleteWithFetchInput {
  apiKey: string;
  url: string;
  prompt: string;
  fetchImpl?: typeof fetch;
}

export async function completeWithFetch(input: CompleteWithFetchInput): Promise<string> {
  if (!isPrintableAsciiText(input.apiKey, 4096)) throw new Error("invalid_model_api_key");
  if (!isAllowedHttpsOrLoopbackHttpUrl(input.url)) {
    throw new Error("model url must be https or loopback http");
  }
  const fetchFn = input.fetchImpl ?? fetch;
  const res = await fetchFn(input.url, {
    redirect: "error",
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

  if (!data || typeof data.text !== "string") {
    throw new Error(`Model response missing text field with status: ${res.status}`);
  }

  return truncateUtf8Bytes(data.text);
}
