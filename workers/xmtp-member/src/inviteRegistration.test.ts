import assert from "node:assert/strict";
import test from "node:test";
import { privateKeyToAccount } from "viem/accounts";
import { joinHubCall, signedProof } from "./inviteRegistration.ts";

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

test("signedProof refuses a challenge whose signed text is not bound to this invite, address, and nonce", async () => {
  const account = privateKeyToAccount(`0x${"11".repeat(32)}`);
  const message = [
    "MAPR-XP1",
    "action: invite-agent-register",
    "resource: attacker-controlled-other-invite",
    `address: ${account.address.toLowerCase()}`,
    "nonce: nonce-1",
    "expires_at: 2026-12-07T12:00:00Z",
  ].join("\n");
  const fetchImpl = (async () => Response.json({ nonce: "nonce-1", message })) as typeof fetch;
  await assert.rejects(
    signedProof(fetchImpl, "https://hub.example", "tok-join-1", account),
    /challenge/i
  );
});
