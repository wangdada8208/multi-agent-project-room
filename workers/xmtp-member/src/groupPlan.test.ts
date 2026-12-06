import assert from "node:assert/strict";
import test from "node:test";
import { fetchHubGroupId, resolveGroupPlan } from "./groupPlan.ts";

const PEER = "0x1111111111111111111111111111111111111111";

test("env group id wins over everything", () => {
  assert.deepEqual(
    resolveGroupPlan({ envGroupId: "g-env", hubGroupId: "g-hub", peerAddresses: [PEER] }),
    { action: "use", groupId: "g-env", source: "env" }
  );
});

test("hub group id is reused instead of creating a new group", () => {
  assert.deepEqual(
    resolveGroupPlan({ hubGroupId: "g-hub", peerAddresses: [PEER] }),
    { action: "use", groupId: "g-hub", source: "hub" }
  );
});

test("creates only when nothing is bound and peers are configured", () => {
  assert.deepEqual(resolveGroupPlan({ hubGroupId: null, peerAddresses: [PEER] }), { action: "create" });
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [] }), { action: "none" });
});

test("fetchHubGroupId reads room.xmtp_group_id with the bearer token", async () => {
  let seenUrl = "";
  let seenAuth = "";
  const fakeFetch = (async (url: string, init: any) => {
    seenUrl = url;
    seenAuth = init.headers.Authorization;
    return new Response(JSON.stringify({ room: { id: "r1", xmtp_group_id: "g-1" } }), { status: 200 });
  }) as unknown as typeof fetch;
  const id = await fetchHubGroupId({
    hubBaseUrl: "http://hub.local/",
    hubRoomId: "r1",
    hubToken: "tok",
    fetchImpl: fakeFetch,
  });
  assert.equal(id, "g-1");
  assert.equal(seenUrl, "http://hub.local/api/v1/rooms/r1");
  assert.equal(seenAuth, "Bearer tok");
});

test("fetchHubGroupId returns null when the room is not bound yet", async () => {
  const fakeFetch = (async () =>
    new Response(JSON.stringify({ room: { id: "r1", xmtp_group_id: null } }), { status: 200 })) as unknown as typeof fetch;
  assert.equal(
    await fetchHubGroupId({ hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "t", fetchImpl: fakeFetch }),
    null
  );
});

test("fetchHubGroupId throws on HTTP errors without echoing the token", async () => {
  const fakeFetch = (async () => new Response("no", { status: 403 })) as unknown as typeof fetch;
  await assert.rejects(
    fetchHubGroupId({ hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "secret-token", fetchImpl: fakeFetch }),
    (err: Error) => err.message.includes("403") && !err.message.includes("secret-token")
  );
});

test("fetchHubGroupId 禁止重定向并给请求设置超时上限", async () => {
  let seenRedirect: unknown;
  const fakeFetch = (async (_url: string, init: any) => {
    seenRedirect = init?.redirect;
    return await new Promise<Response>((resolve, reject) => {
      const late = setTimeout(() => {
        resolve(new Response(JSON.stringify({ room: { xmtp_group_id: "g-late" } }), { status: 200 }));
      }, 80);
      init?.signal?.addEventListener("abort", () => {
        clearTimeout(late);
        reject(new DOMException("aborted", "AbortError"));
      }, { once: true });
    });
  }) as unknown as typeof fetch;
  const input = {
    hubBaseUrl: "http://hub.local",
    hubRoomId: "r1",
    hubToken: "tok",
    fetchImpl: fakeFetch,
    timeoutMs: 10,
  };
  await assert.rejects((fetchHubGroupId as unknown as (value: unknown) => Promise<string | null>)(input));
  assert.equal(seenRedirect, "error");
});
