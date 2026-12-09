import assert from "node:assert/strict";
import test from "node:test";
import { bindGroupToHub } from "./runtime/config.ts";

test("binding sends only the group ID as room metadata", async (t) => {
  const fetcher = t.mock.method(globalThis, "fetch", async () => Response.json({}));

  await bindGroupToHub("https://hub.example/", "r1", "fixture-token", "group-dev-4");

  assert.equal(fetcher.mock.callCount(), 1);
  const [url, init] = fetcher.mock.calls[0].arguments;
  assert.equal(url, "https://hub.example/api/v1/rooms/r1/xmtp-binding");
  assert.equal(init?.method, "POST");
  const headers = new Headers(init?.headers);
  assert.equal(headers.get("Authorization"), "Bearer fixture-token");
  assert.equal(headers.get("Content-Type"), "application/json");
  assert.equal(init?.body, JSON.stringify({ xmtp_group_id: "group-dev-4" }));
});

test("bindGroupToHub 禁止重定向并给请求设置超时上限", async () => {
  let seenRedirect: unknown;
  const fetchImpl = (async (_input: unknown, init: any) => {
    seenRedirect = init?.redirect;
    return await new Promise<Response>((resolve, reject) => {
      const late = setTimeout(() => resolve(new Response(null, { status: 204 })), 80);
      init?.signal?.addEventListener("abort", () => {
        clearTimeout(late);
        reject(new DOMException("aborted", "AbortError"));
      }, { once: true });
    });
  }) as typeof fetch;
  const call = (bindGroupToHub as unknown as (...args: unknown[]) => Promise<void>)(
    "https://hub.example/",
    "r1",
    "fixture-token",
    "group-dev-4",
    { fetchImpl, timeoutMs: 10 }
  );
  await assert.rejects(call);
  assert.equal(seenRedirect, "error");
});
