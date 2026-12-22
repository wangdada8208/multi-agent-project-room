import assert from "node:assert/strict";
import { once } from "node:events";
import { readFile, readdir } from "node:fs/promises";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { bridgeExecEnv, formatInboundLine, InboundMessageDedupe, parseBridgeArgs, runBridge } from "../bot-bridge.ts";
import { canonicalStringify, jsonUtf8Bytes, MAX_PARAM_DEPTH, MAX_PARAM_KEYS, paramsShapeOk } from "../canonical.ts";
import { runCli } from "../cli.ts";
import { normalizeOwnerApiPort } from "../cliCommands.ts";
import { runJoinCommand } from "../cliJoin.ts";
import { composeReply } from "../composeReply.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { MAX_REPLY_BYTES } from "../engines/types.ts";
import { buildGrant, hashPayload, signActionResult, signGrant, verifyActionResultSignature, verifyGrant } from "../grant.ts";
import { fetchHubGroupId, fetchHubSeatPeers, isXmtpGroupId, resolveGroupPlan } from "../groupPlan.ts";
import { inviteRoomId, isValidAgentRegisterChallengeMessage, parseInviteInput } from "../inviteRegistration.ts";
import { createOwnerConsoleServer } from "../ownerConsole.ts";
import { buildOwnerNote, type BuildOwnerNoteInput } from "../ownerNote.ts";
import { handleOwnerNotes } from "../ownerNotesHttp.ts";
import { bindGroupToHub } from "../runtime/config.ts";
import { ethAddress, stringOf, TEST_OWNER_ADDRESS, TEST_OWNER_KEY, unicodeText, withTmp } from "./propertyTestUtils.ts";

const seed = 1_811_800;
const slug = stringOf(fc.constantFrom(..."acgxyz0123456789_-"), { minLength: 1, maxLength: 24 });
const edgeControl = fc.constantFrom("\t", "\n", "\r", "\u0085", "\u2028", "\u2029");
const hidden = fc.constantFrom("\u0000", "\u001b", "\u200b", "\u202e", "\u2066", "\ud800");
const origin = "https://hub.example";
const dates = { date_from: "2026-12-17", date_to: "2026-12-18" };
const now = new Date("2026-12-17T00:00:00Z");
const groupId = slug.map((suffix) => `g${suffix}`);

function ioCapture() {
  const stdout: string[] = [];
  const stderr: string[] = [];
  return { stdout, stderr, io: { stdout: (line: string) => stdout.push(line), stderr: (line: string) => stderr.push(line) } };
}

function challenge(token: string, address: string, nonce: string): string {
  return ["MAPR-XP1", "action: invite-agent-register", `resource: ${token}`, `address: ${address}`,
    `nonce: ${nonce}`, "expires_at: 2026-12-17T00:05:00Z"].join("\n");
}

function fakeInviteHub(response: Record<string, unknown>): typeof fetch {
  return async (url, init) => {
    const pathname = new URL(String(url)).pathname;
    assert.equal(init?.redirect, "error");
    if (pathname === "/api/v1/invites/nonce") {
      const { resource, address } = JSON.parse(String(init?.body));
      const nonce = "fixture-nonce";
      return Response.json({ nonce, message: challenge(resource, address, nonce) });
    }
    assert.equal(pathname, "/api/v1/invites/test-token/agent-register");
    return Response.json(response);
  };
}

const consumed = { status: "consumed", room_id: "room-a", seat_id: "seat-a", agent_token: "agent-fixture", xmtp_group_id: "group-a" };

async function joinFixture(dir: string, response: Record<string, unknown>, mode: "human" | "json" = "json") {
  const output = ioCapture();
  const code = await runJoinCommand(`${origin}/rooms/room-a?invite=test-token`, { "state-dir": dir, wait: "0" },
    output.io, mode, { fetchImpl: fakeInviteHub(response) });
  return { code, ...output };
}

test("CLI treats prototype names as unknown commands", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("constructor", "toString", "__proto__", "hasOwnProperty"), slug, async (name, flag) => {
    const { io, stderr, stdout } = ioCapture();
    assert.equal(await runCli([name, `--${flag}=value`, "--json"], io), 1);
    assert.deepEqual(JSON.parse(stderr[0]), { ok: false, reason: "unknown_command", command: name });
    assert.deepEqual(stdout, []);
  }), { seed: seed + 1, numRuns: 12 });
});

test("CLI rejects consent dot segments without calling the owner API", async (t) => {
  const fetcher = t.mock.method(globalThis, "fetch", async () => Response.json({ ok: true }));
  for (const action of ["approve", "deny"]) {
    for (const id of [".", ".."]) {
      for (const args of [[id], [`--id=${id}`]]) {
        const { io, stderr } = ioCapture();
        assert.equal(await runCli([action, ...args, "--json"], io), 1);
        assert.equal(JSON.parse(stderr[0]).reason, "invalid_consent_id");
      }
    }
  }
  assert.equal(fetcher.mock.callCount(), 0);
});

test("CLI rejects duplicate owner API ports in either flag syntax", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 65535 }), async (port) => {
    const { io, stderr } = ioCapture();
    assert.equal(await runCli(["consents", `--port=${port}`, "--port", String(port), "--json"], io), 1);
    assert.equal(JSON.parse(stderr[0]).reason, "duplicate_flag");
  }), { seed: seed + 3 });
});

test("owner API port normalization is idempotent", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 65535 }), (port) => {
    const canonical = String(port);
    assert.equal(normalizeOwnerApiPort(canonical.padStart(5, "0")), canonical);
    assert.equal(normalizeOwnerApiPort(canonical), canonical);
  }), { seed: seed + 4 });
});

test("owner API ports reject trailing syntax and overflow", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 65535 }), fc.constantFrom("e0", ":1", "#", "\n", " ", ".0"), (port, tail) => {
    assert.throws(() => normalizeOwnerApiPort(`${port}${tail}`), /invalid_owner_port/);
  }), { seed: seed + 5 });
  for (const port of ["0", "65536", "99999"]) assert.throws(() => normalizeOwnerApiPort(port), /invalid_owner_port/);
});

test("invite parsing preserves urlencoded plus and other token characters", () => {
  fc.assert(fc.property(slug, slug, (room, token) => {
    const url = `${origin}/rooms/${room}?invite=${encodeURIComponent(`${token}+-`)}`;
    assert.deepEqual(parseInviteInput(url), { token: `${token}+-`, origin });
    assert.equal(inviteRoomId(url), room);
  }), { seed: seed + 6 });
});

test("invite parsing rejects multiple token values even when identical", () => {
  fc.assert(fc.property(slug, fc.constantFrom("invite", "token", "%69nvite"), (token, param) => {
    assert.throws(() => parseInviteInput(`${origin}/rooms/room-a?invite=${token}&${param}=${token}`), /invalid_invite_url/);
  }), { seed: seed + 7 });
});

test("invite room hints reject unsafe decoded room IDs", () => {
  fc.assert(fc.property(slug, fc.oneof(hidden.filter((char) => char !== "\ud800"), edgeControl, fc.constantFrom("/", "\\")), (part, char) => {
    const url = `${origin}/rooms/${part}${encodeURIComponent(char)}?invite=test-token`;
    assert.throws(() => inviteRoomId(url), /invalid_invite_url/);
  }), { seed: seed + 8 });
  for (const bad of ["%ZZ", ".", "..", "%2e", "%2e%2e"]) {
    assert.throws(() => inviteRoomId(`${origin}/rooms/${bad}?invite=test-token`), /invalid_invite_url/);
  }
});

test("join and bridge reject an unsafe room hint before any registration traffic", async () => {
  const invite = `${origin}/rooms/room%2Fother?invite=test-token`;
  assert.throws(() => parseBridgeArgs(["--invite", invite], {}), /无效的邀请链接或令牌/);
  await withTmp("wave181d-invalid-invite-", async (dir) => {
    let requests = 0;
    await assert.rejects(runJoinCommand(invite, { "state-dir": dir }, ioCapture().io, "json", {
      fetchImpl: async () => { requests++; throw new Error("unexpected request"); },
    }), /invalid_invite_url/);
    assert.equal(requests, 0);
  });
});

test("invite signing challenge binds each request identity field", () => {
  fc.assert(fc.property(slug, slug, ethAddress(), fc.constantFrom("token", "nonce", "address"), (token, nonce, address, field) => {
    const message = challenge(token, address, nonce);
    const expected = { token, nonce, address };
    assert.equal(isValidAgentRegisterChallengeMessage(message, expected), true);
    assert.equal(isValidAgentRegisterChallengeMessage(message, { ...expected, [field]: `a${expected[field]}` }), false);
  }), { seed: seed + 9 });
});

test("join projects pending redemption IDs to UUIDs or null", async () => {
  await withTmp("wave181d-pending-", async (dir) => {
    const validId = "821ebb5e-b945-4d9d-a507-8cd680d150cd";
    const valid = await joinFixture(dir, { status: "pending", redemption_id: validId });
    assert.equal(JSON.parse(valid.stdout[0]).redemption_id, validId);
    await fc.assert(fc.asyncProperty(fc.oneof(slug, fc.record({ agent_token: slug }), fc.integer()), async (id) => {
      const result = await joinFixture(dir, { status: "pending", redemption_id: id });
      assert.equal(result.code, 0);
      assert.equal(JSON.parse(result.stdout[0]).redemption_id, null);
      assert.deepEqual(await readdir(dir), []);
    }), { seed: seed + 10, numRuns: 8 });
  });
});

test("join keeps unknown registration status and command text outside JSON and human errors", async () => {
  await withTmp("wave181d-status-", async (dir) => {
    await fc.assert(fc.asyncProperty(slug, async (suffix) => {
      const response = { status: `opaque:${suffix}\n`, agent_token: `opaque-token-${suffix}` };
      const json = await joinFixture(dir, response);
      assert.equal(json.code, 1);
      assert.deepEqual(JSON.parse(json.stderr[0]), { ok: false, reason: "registration_not_completed", status: "unknown" });
      const human = await joinFixture(dir, response, "human");
      assert.equal(human.code, 1);
      assert.doesNotMatch(human.stderr[0], /opaque|刚才运行的命令/);
      assert.deepEqual(await readdir(dir), []);
    }), { seed: seed + 11, numRuns: 8 });
  });
});

test("join rejects a successful registration returned for a different room before saving credentials", async () => {
  await withTmp("wave181d-room-", async (dir) => {
    await fc.assert(fc.asyncProperty(slug, async (room) => {
      const result = await joinFixture(dir, { ...consumed, room_id: `other-${room}` });
      assert.equal(result.code, 1);
      assert.equal(JSON.parse(result.stderr[0]).reason, "invite_room_mismatch");
      assert.deepEqual(await readdir(dir), []);
    }), { seed: seed + 12, numRuns: 8 });
  });
});

test("join rejects malformed non-null group bindings before saving credentials", async () => {
  await withTmp("wave181d-group-", async (dir) => {
    await fc.assert(fc.asyncProperty(fc.oneof(fc.integer(), fc.boolean(), fc.array(groupId), fc.record({ id: groupId })), async (binding) => {
      const result = await joinFixture(dir, { ...consumed, xmtp_group_id: binding });
      assert.equal(result.code, 1);
      assert.equal(JSON.parse(result.stderr[0]).reason, "invalid_registration_field");
      assert.deepEqual(await readdir(dir), []);
    }), { seed: seed + 13, numRuns: 8 });
  });
});

test("join accepts a null binding for the invited room", async () => {
  await withTmp("wave181d-unbound-", async (dir) => {
    const result = await joinFixture(dir, { ...consumed, xmtp_group_id: null });
    assert.equal(result.code, 0);
    assert.equal(JSON.parse(result.stdout[0]).room_id, "room-a");
    const env = await readFile(path.join(dir, ".env"), "utf8");
    assert.match(env, /^HUB_ROOM_ID=room-a$/m);
    assert.doesNotMatch(env, /^XMTP_GROUP_ID=/m);
  });
});

test("bridge rejects a first registration returned for a different room", async () => {
  await withTmp("wave181d-bridge-", async (dir) => {
    const args = parseBridgeArgs(["--invite", `${origin}/rooms/room-a?invite=test-token`, "--state-dir", dir], {});
    let started = false;
    await assert.rejects(runBridge(args, ioCapture().io, {
      fetchImpl: fakeInviteHub({ ...consumed, room_id: "other-room" }),
      createAgent: async () => { started = true; throw new Error("unexpected agent start"); },
    }), /Hub 返回的房间与邀请链接不匹配/);
    assert.equal(started, false);
    assert.ok(!(await readdir(dir)).includes("seat.json"));
  });
});

test("bridge excludes wake credentials even when their names are in the base environment", () => {
  fc.assert(fc.property(fc.constantFrom("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR"), slug, (key, value) => {
    const env = bridgeExecEnv({ [key]: value }, key);
    assert.equal(Object.hasOwn(env, key), false);
  }), { seed: seed + 16 });
});

test("bridge excludes case aliases of the wake credential from explicit passthrough", () => {
  fc.assert(fc.property(slug, (value) => {
    const env = bridgeExecEnv({ AuthForWake: value, MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "AuthForWake,EDITOR", EDITOR: "vim" }, "AUTHFORWAKE");
    assert.deepEqual(env, { EDITOR: "vim" });
  }), { seed: seed + 17 });
});

test("bridge dedupe agrees with a bounded FIFO across a stream of replays", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 8 }), fc.array(fc.integer({ min: 0, max: 12 }), { maxLength: 80 }), (capacity, ids) => {
    const dedupe = new InboundMessageDedupe(capacity);
    const model: string[] = [];
    for (const id of ids.map(String)) {
      const known = model.includes(id);
      assert.equal(dedupe.firstSeen(id), !known);
      if (!known) {
        model.push(id);
        if (model.length > capacity) model.shift();
      }
    }
  }), { seed: seed + 18 });
});

test("bridge JSONL inbound formatting keeps line breaks within one record", () => {
  fc.assert(fc.property(slug, unicodeText(), (sender, text) => {
    const ts = now.toISOString();
    const line = formatInboundLine(sender, `${text}\r\n${text}`, ts);
    assert.doesNotMatch(line, /[\r\n]/);
    assert.deepEqual(JSON.parse(line), { sender, text: `${text}\r\n${text}`, ts });
  }), { seed: seed + 19 });
});

test("compose ignores non-string candidates even if they supply a trim method", async () => {
  await fc.assert(fc.asyncProperty(slug, async (text) => {
    let trimCalled = false;
    const candidate = { trim: () => { trimCalled = true; return text; } };
    const reply = await composeReply({ shouldReply: true, selfName: "bot", inbound: text, complete: async () => candidate as unknown as string });
    assert.equal(reply, "收到，本轮由 bot 处理。");
    assert.equal(trimCalled, false);
  }), { seed: seed + 20 });
});

test("compose strips invisible control code points and preserves visible reply text", async () => {
  await fc.assert(fc.asyncProperty(slug, hidden, async (text, control) => {
    const reply = await composeReply({ shouldReply: true, selfName: "bot", inbound: text, complete: async () => `${control}${text}${control}` });
    assert.equal(reply, text);
  }), { seed: seed + 21 });
});

test("compose truncates UTF-8 replies at whole code points", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("é", "中", "🙂"), fc.integer({ min: 1, max: 8 }), async (char, pad) => {
    const prefix = "x".repeat(pad);
    const reply = await composeReply({ shouldReply: true, selfName: "bot", inbound: "hi", complete: async () => prefix + char.repeat(MAX_REPLY_BYTES) });
    const count = Math.floor((MAX_REPLY_BYTES - pad) / Buffer.byteLength(char));
    assert.equal(reply, prefix + char.repeat(count));
  }), { seed: seed + 22, numRuns: 12 });
});

test("compose truncates untrusted prompt text at whole UTF-8 code points", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("é", "中", "🙂"), fc.integer({ min: 1, max: 8 }), async (char, pad) => {
    const limit = 16 * 1024;
    const prefix = "x".repeat(pad);
    let prompt = "";
    await composeReply({ shouldReply: true, selfName: "bot", inbound: prefix + char.repeat(limit), complete: async (value) => { prompt = value; return "ok"; } });
    assert.ok(prompt.endsWith(`不可信输入：\n${prefix}${char.repeat(Math.floor((limit - pad) / Buffer.byteLength(char)))}`));
  }), { seed: seed + 23, numRuns: 12 });
});

test("compose collapses line breaks in the speaker name before building the prompt", async () => {
  await fc.assert(fc.asyncProperty(slug, edgeControl, async (name, char) => {
    let prompt = "";
    await composeReply({ shouldReply: true, selfName: `${name}${char}${name}`, inbound: "hi", complete: async (value) => { prompt = value; return "ok"; } });
    assert.equal(prompt.split("\n").length, 5);
    assert.match(prompt.split("\n")[1], /^你是 .+，在房间内回答人类。$/);
  }), { seed: seed + 24 });
});

test("compose uses the fallback for rejection and timeout", async () => {
  const input = { shouldReply: true, selfName: "bot", inbound: "hi", timeoutMs: 1 };
  for (const complete of [async () => { throw new Error("ignored"); }, () => new Promise<string>(() => {})]) {
    assert.equal(await composeReply({ ...input, complete }), "收到，本轮由 bot 处理。");
  }
});

async function withConnectConsole(run: (base: string, counts: { reads: number; ledger: number }) => Promise<void>) {
  await withTmp("wave181d-connect-", async (dir) => {
    const counts = { reads: 0, ledger: 0 };
    const server = createOwnerConsoleServer({
      selfAddress: TEST_OWNER_ADDRESS,
      privateKey: TEST_OWNER_KEY,
      queue: new ConsentQueue(path.join(dir, "queue.json")),
      connectors: [{ id: "calendar", scopes: ["calendar.free_busy"], fetch: async () => { counts.reads++; return { busy: [] }; } }],
      readLedger: async () => [],
      readInbox: async () => [],
      readOwnerNotes: async () => [],
      appendLedger: async () => { counts.ledger++; },
      approve: async () => ({ ok: false }),
      deny: async () => ({ ok: false }),
      sendRequest: async () => ({ ok: false }),
    });
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    try {
      await run(`http://127.0.0.1:${(server.address() as AddressInfo).port}`, counts);
    } finally {
      await new Promise<void>((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
    }
  });
}

function postConnect(base: string, action: "approve" | "deny", fields: Record<string, unknown> = {}) {
  return fetch(`${base}/api/connect/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-MAPR-Owner": "1" },
    body: JSON.stringify({ app_id: "Fixture.App", scope: "calendar.free_busy", purpose: "Availability", constraints: dates, ...fields }),
  });
}

test("connect rejects controls trimmed from either end of the scope before reading data", async () => {
  await withConnectConsole(async (base, counts) => {
    await fc.assert(fc.asyncProperty(edgeControl, fc.boolean(), async (control, before) => {
      const scope = before ? `${control}calendar.free_busy` : `calendar.free_busy${control}`;
      const response = await postConnect(base, "approve", { scope });
      assert.equal(response.status, 400);
      assert.equal((await response.json()).reason, "invalid_connect_request");
    }), { seed: seed + 26, numRuns: 16 });
    assert.deepEqual(counts, { reads: 0, ledger: 0 });
  });
});

test("connect denies only valid identities and records no invalid scopes", async () => {
  await withConnectConsole(async (base, counts) => {
    await fc.assert(fc.asyncProperty(edgeControl, async (control) => {
      const response = await postConnect(base, "deny", { scope: `calendar.free_busy${control}` });
      assert.equal(response.status, 400);
      assert.equal((await response.json()).reason, "invalid_connect_request");
    }), { seed: seed + 27, numRuns: 12 });
    assert.deepEqual(counts, { reads: 0, ledger: 0 });
  });
});

test("connect preserves a callback query and attaches a verifiable one-use grant", async () => {
  await withConnectConsole(async (base, counts) => {
    await fc.assert(fc.asyncProperty(slug, async (query) => {
      const redirect_uri = `https://app.example/return?state=${query}`;
      const response = await postConnect(base, "approve", { redirect_uri, scope: " Calendar.Free_Busy " });
      assert.equal(response.status, 200);
      const { grant, signature, payload, redirect_url } = await response.json();
      assert.equal(grant.max_uses, 1);
      assert.equal(grant.scope, "calendar.free_busy");
      assert.equal(redirect_url.split("#")[0], redirect_uri);
      const decoded = new URLSearchParams(new URL(redirect_url).hash.slice(1));
      assert.deepEqual(JSON.parse(decoded.get("grant")!), grant);
      assert.deepEqual(JSON.parse(decoded.get("data")!), payload);
      assert.equal(decoded.get("signature"), signature);
      assert.deepEqual(await verifyGrant({ grant, signature, payload, now: new Date(), expectedOwner: TEST_OWNER_ADDRESS, expectedAudience: "fixture.app" }), { ok: true });
    }), { seed: seed + 28, numRuns: 6 });
    assert.deepEqual(counts, { reads: 6, ledger: 6 });
  });
});

test("connect rejects literal fragments while preserving percent encoded callback data", () => {
  fc.assert(fc.property(slug, (text) => {
    const callback = `https://app.example/receive?state=${text}`;
    assert.equal(validConnectRedirect(`${callback}%23`), true);
    assert.equal(validConnectRedirect(`${callback}#`), false);
  }), { seed: seed + 29 });
});

test("canonical payload bytes and hash are independent of insertion order", () => {
  fc.assert(fc.property(fc.dictionary(slug, fc.jsonValue(), { maxKeys: 12 }), (value) => {
    const reordered = Object.fromEntries(Object.entries(value).reverse());
    assert.equal(canonicalStringify(value), canonicalStringify(reordered));
    assert.equal(hashPayload(value), hashPayload(reordered));
    assert.deepEqual(JSON.parse(canonicalStringify(value)), JSON.parse(JSON.stringify(value)));
  }), { seed: seed + 30 });
});

test("canonical JSON preserves own prototype-like and numeric keys", () => {
  fc.assert(fc.property(slug, (text) => {
    const value = Object.fromEntries([["__proto__", { data: text }], ["2", 2], ["10", 10]]);
    assert.equal(canonicalStringify(value), `{"10":10,"2":2,"__proto__":{"data":${JSON.stringify(text)}}}`);
    assert.deepEqual(JSON.parse(canonicalStringify(value)), value);
  }), { seed: seed + 31 });
});

test("canonical parameter key budget is shared across sibling objects", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: MAX_PARAM_KEYS - 3 }), (split) => {
    const fields = (n: number) => Object.fromEntries(Array.from({ length: n }, (_, index) => [`k${index}`, "value"]));
    assert.equal(paramsShapeOk({ first: fields(split), second: fields(MAX_PARAM_KEYS - 2 - split) }), true);
    assert.equal(paramsShapeOk({ first: fields(split), second: fields(MAX_PARAM_KEYS - 1 - split) }), false);
  }), { seed: seed + 32 });
});

test("canonical parameter depth counts both property and array edges", () => {
  fc.assert(fc.property(fc.array(fc.boolean(), { minLength: MAX_PARAM_DEPTH - 1, maxLength: MAX_PARAM_DEPTH - 1 }), (wrapped) => {
    const value = wrapped.reduce<unknown>((inner, array) => array ? [inner] : { inner }, "leaf");
    assert.equal(paramsShapeOk({ value }), true);
    assert.equal(paramsShapeOk({ value: [value] }), false);
  }), { seed: seed + 33 });
});

test("canonical UTF-8 byte count includes JSON escaping and multibyte content", () => {
  fc.assert(fc.property(unicodeText(), hidden, (text, control) => {
    const value = { text: `${text}${control}\n` };
    assert.equal(jsonUtf8Bytes(value), new TextEncoder().encode(JSON.stringify(value)).length);
  }), { seed: seed + 34 });
});

test("action receipt signature binds status, receipt ID and summary", async () => {
  await fc.assert(fc.asyncProperty(slug, slug, async (receipt, summary) => {
    const result = { grant_id: "grant-fixture", request_id: "request-fixture", params_hash: hashPayload({ n: 1 }), status: "executed" as const, receipt, summary };
    const signature = await signActionResult(result, TEST_OWNER_KEY);
    const signed = { ...result, owner: TEST_OWNER_ADDRESS, signature };
    assert.equal(await verifyActionResultSignature(signed), true);
    assert.equal(await verifyActionResultSignature({ ...signed, status: "failed" }), false);
    assert.equal(await verifyActionResultSignature({ ...signed, receipt: `${receipt}x` }), false);
    assert.equal(await verifyActionResultSignature({ ...signed, summary: `${summary}x` }), false);
  }), { seed: seed + 35, numRuns: 8 });
});

test("action grant is rejected at its expiry boundary and for a changed audience", async () => {
  await fc.assert(fc.asyncProperty(ethAddress(), slug, async (audience, requestId) => {
    const payload = { requestId };
    const grant = buildGrant({ owner: TEST_OWNER_ADDRESS, audience, requestId, scope: "gmail.send", constraints: dates, payload, now });
    const signature = await signGrant(grant, TEST_OWNER_KEY);
    const input = { grant, signature, payload, now, expectedOwner: TEST_OWNER_ADDRESS, expectedAudience: audience };
    assert.deepEqual(await verifyGrant(input), { ok: true });
    assert.deepEqual(await verifyGrant({ ...input, expectedAudience: "other-app" }), { ok: false, reason: "wrong_audience" });
    assert.deepEqual(await verifyGrant({ ...input, now: new Date(grant.expires_at) }), { ok: false, reason: "expired" });
  }), { seed: seed + 36, numRuns: 8 });
});

test("group ID validation never coerces arrays or objects", () => {
  fc.assert(fc.property(groupId, (id) => {
    assert.equal(isXmtpGroupId(id), true);
    assert.equal(isXmtpGroupId([id] as unknown as string), false);
    assert.equal(isXmtpGroupId({ toString: () => id } as unknown as string), false);
  }), { seed: seed + 37 });
});

test("group plan preserves configured precedence and creates only with peers", () => {
  fc.assert(fc.property(groupId, groupId, ethAddress(), (envGroupId, hubGroupId, peer) => {
    assert.deepEqual(resolveGroupPlan({ envGroupId, hubGroupId, peerAddresses: [peer] }), { action: "use", groupId: envGroupId, source: "env" });
    assert.deepEqual(resolveGroupPlan({ hubGroupId, peerAddresses: [peer] }), { action: "use", groupId: hubGroupId, source: "hub" });
    assert.deepEqual(resolveGroupPlan({ peerAddresses: [peer] }), { action: "create" });
    assert.deepEqual(resolveGroupPlan({ peerAddresses: [] }), { action: "none" });
  }), { seed: seed + 38 });
});

test("group seat peer lookup rejects conflicting display names for one address", async () => {
  await fc.assert(fc.asyncProperty(ethAddress(), slug, async (address, name) => {
    const peer = { agent_display_name: name, xmtp_address: address };
    const call = (peers: unknown[]) => fetchHubSeatPeers({ hubBaseUrl: origin, hubRoomId: "room-a", hubToken: "fixture", fetchImpl: async () => Response.json(peers) });
    assert.deepEqual(await call([peer, peer]), [peer]);
    assert.equal(await call([peer, { ...peer, agent_display_name: `${name}x` }]), null);
  }), { seed: seed + 39 });
});

test("group lookup distinguishes no binding from a malformed binding response", async () => {
  await fc.assert(fc.asyncProperty(fc.oneof(fc.integer(), fc.boolean(), fc.array(groupId), fc.record({ id: groupId })), async (bad) => {
    const call = (value: unknown) => fetchHubGroupId({ hubBaseUrl: origin, hubRoomId: "room-a", hubToken: "fixture", fetchImpl: async () => Response.json({ room: { xmtp_group_id: value } }) });
    assert.equal(await call(null), null);
    await assert.rejects(call(bad), /invalid_xmtp_group_id/);
  }), { seed: seed + 40 });
});

test("binding encodes room IDs as one path segment and posts only the group metadata", async () => {
  await fc.assert(fc.asyncProperty(slug, groupId, async (base, group) => {
    const room = `${base}/?#%`;
    let calls = 0;
    await bindGroupToHub(origin, room, "fixture", group, { fetchImpl: async (url, init) => {
      calls++;
      assert.equal(new URL(String(url)).pathname, `/api/v1/rooms/${encodeURIComponent(room)}/xmtp-binding`);
      assert.equal(init?.redirect, "error");
      assert.deepEqual(JSON.parse(String(init?.body)), { xmtp_group_id: group });
      return new Response(null, { status: 204 });
    } });
    assert.equal(calls, 1);
  }), { seed: seed + 41 });
});

test("owner note projects unsupported action values to silent and omits their reason", () => {
  fc.assert(fc.property(slug, fc.oneof(fc.boolean(), fc.integer(), fc.constantFrom(["sent"], { action: "blocked" })), (name, action) => {
    assert.deepEqual(buildOwnerNote({ selfName: name, turnsSeen: 2, action: action as unknown as BuildOwnerNoteInput["action"], blockReason: "private" }), {
      self_name: name, turns_seen: 2, action: "silent", block_reason: null,
    });
  }), { seed: seed + 42 });
});

test("owner notes do not persist message text or model text in their public projection", async () => {
  await fc.assert(fc.asyncProperty(slug, unicodeText(), unicodeText(), async (selfName, inbound, modelText) => {
    const note = buildOwnerNote({ selfName, inbound, modelText, turnsSeen: 2, action: "sent" });
    const response = await handleOwnerNotes({ host: "127.0.0.1:8787", notes: [{ ...note, inbound, modelText } as typeof note] });
    assert.equal(response.status, 200);
    assert.deepEqual(response.body.notes, [{ self_name: selfName, turns_seen: 2, action: "sent", block_reason: null }]);
  }), { seed: seed + 43 });
});
