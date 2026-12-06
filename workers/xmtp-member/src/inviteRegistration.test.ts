import assert from "node:assert/strict";
import test from "node:test";
import { joinHubCall } from "./inviteRegistration.ts";

test("joinHubCall：超过 1 MiB 的 Hub JSON 响应按无 body 处理", async () => {
  const padding = "x".repeat(1024 * 1024);
  const fetchImpl = (async () => new Response(JSON.stringify({ ok: true, padding }), { status: 200 })) as typeof fetch;
  const res = await joinHubCall(fetchImpl, "https://hub.example", "/api/v1/invites/nonce", {
    method: "POST",
    body: { action: "invite-agent-register" },
  });
  assert.equal(res.status, 200);
  assert.equal(res.body, null);
});
