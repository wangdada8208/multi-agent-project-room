import assert from "node:assert/strict";
import { lstat, mkdir, readFile, rename, stat, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { canonicalStringify } from "../canonical.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import { appendDiagnosticEvent } from "../diagnostics.ts";
import { fetchHubGroupId, fetchHubSeatPeers, resolveGroupPlan } from "../groupPlan.ts";
import { invalidateGroupMembershipCacheUpdate, isSelfRemovalUpdate } from "../groupUpdates.ts";
import { HubResponseTooLargeError, hubRequestInit, readJsonResponseBounded } from "../hubHttp.ts";
import { BoundedIdentityCache, IDENTITY_CACHE_TTL_MS } from "../identityCache.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { allowOwnerNotesOrigin, handleOwnerNotes } from "../ownerNotesHttp.ts";
import { DEFAULT_STATE_FILE_MAX_BYTES } from "../secureFile.ts";
import { ethAddress, hexText, propertySeed, withTmp } from "./propertyTestUtils.ts";

const runs = (offset: number, numRuns = 12) => ({ seed: propertySeed(17400 + offset), numRuns });
const port = fc.integer({ min: 1024, max: 65_535 });
const roomInput = { hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "fixture-token" };

test("wave174d JSONL rollover preserves the newest record above the half-byte target", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 20, max: 80 }), async (length) => {
    await withTmp("wave174d-rollover-", async (dir) => {
      const file = path.join(dir, "events.jsonl");
      const event = { sample: "x".repeat(length) };
      const record = JSON.stringify(event) + "\n";
      await appendJsonLineBounded(file, { first: 1 });
      await appendJsonLineBounded(file, event, { maxBytes: Buffer.byteLength(record) });
      assert.equal(await readFile(file, "utf8"), record);
    });
  }), runs(1));
});

test("wave174d JSONL rollover fits the record before crossing the state read ceiling", async () => {
  await withTmp("wave174d-state-ceiling-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    const framingBytes = Buffer.byteLength('{"sample":""}\n');
    await writeFile(file, '{"sample":"' + "x".repeat(DEFAULT_STATE_FILE_MAX_BYTES - framingBytes) + '"}\n');
    await appendJsonLineBounded(file, { next: true }, { maxBytes: DEFAULT_STATE_FILE_MAX_BYTES });
    assert.equal(await readFile(file, "utf8"), '{"next":true}\n');
  });
});

test("wave174d JSONL refreshes same-size replaced state before appending", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 200 }), async (value) => {
    await withTmp("wave174d-replaced-", async (dir) => {
      const file = path.join(dir, "events.jsonl");
      await appendJsonLineBounded(file, { value });
      const bytes = (await lstat(file)).size;
      const replacement = path.join(dir, "replacement.jsonl");
      await writeFile(replacement, "x".repeat(bytes - 1) + "\n");
      await rename(replacement, file);
      await appendJsonLineBounded(file, { repaired: value });
      assert.equal(await readFile(file, "utf8"), JSON.stringify({ repaired: value }) + "\n");
    });
  }), runs(2));
});

test("wave174d JSONL rejects serialized values outside the object record format", async () => {
  await fc.assert(fc.asyncProperty(fc.oneof(fc.integer(), fc.string(), fc.constant(null), fc.array(fc.integer())), async (value) => {
    await withTmp("wave174d-record-", async (dir) => {
      const file = path.join(dir, "events.jsonl");
      await assert.rejects(appendJsonLineBounded(file, { toJSON: () => value }), /invalid_bounded_jsonl_value/);
      await assert.rejects(stat(file), { code: "ENOENT" });
    });
  }), runs(3));
});

test("wave174d JSONL rejects a byte budget incompatible with future bounded reads", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 100 }), async (extra) => {
    await withTmp("wave174d-invalid-budget-", async (dir) => {
      const file = path.join(dir, "events.jsonl");
      await assert.rejects(appendJsonLineBounded(file, {}, { maxBytes: DEFAULT_STATE_FILE_MAX_BYTES + extra }), /invalid_bounded_jsonl_max_bytes/);
      await assert.rejects(stat(file), { code: "ENOENT" });
    });
  }), runs(4));
});

test("wave174d JSONL writes concurrent records in invocation order with private permissions", async () => {
  await fc.assert(fc.asyncProperty(fc.array(fc.integer(), { minLength: 2, maxLength: 12 }), async (values) => {
    await withTmp("wave174d-concurrent-", async (dir) => {
      const state = path.join(dir, "state");
      const file = path.join(state, "events.jsonl");
      await mkdir(state, { mode: 0o755 });
      await writeFile(file, "", { mode: 0o644 });
      await Promise.all(values.map((value) => appendJsonLineBounded(file, { value })));
      assert.equal(await readFile(file, "utf8"), values.map((value) => JSON.stringify({ value })).join("\n") + "\n");
      assert.equal((await stat(file)).mode & 0o777, 0o600);
      assert.equal((await stat(state)).mode & 0o777, 0o700);
    });
  }), runs(5));
});

test("wave174d JSONL checks parent paths before creating state directories", async () => {
  await withTmp("wave174d-parent-", async (dir) => {
    const existing = path.join(dir, "existing");
    const alias = path.join(dir, "alias");
    await mkdir(existing);
    await symlink(existing, alias, "dir");
    await assert.rejects(appendJsonLineBounded(path.join(alias, "new-state", "events.jsonl"), {}), /unsafe_bounded_jsonl_directory/);
    await assert.rejects(stat(path.join(existing, "new-state")), { code: "ENOENT" });
  });
});

test("wave174d repeated outbox failures cannot shorten an outstanding delay", () => {
  fc.assert(fc.property(fc.integer({ min: 10, max: 10_000 }), (delay) => {
    const random = [0.99, 0];
    const policy = new OutboxRetryPolicy({ now: () => 0, baseDelayMs: delay, capDelayMs: delay, random: () => random.shift() ?? 0 });
    policy.failure();
    const first = policy.nextRetryAt();
    policy.failure();
    assert.ok(policy.nextRetryAt() >= first);
    assert.equal(policy.canRun(), false);
  }), runs(6));
});

test("wave174d outbox retry opens at the exact deadline and resets on success", () => {
  fc.assert(fc.property(fc.integer({ min: 4, max: 1000 }), (delay) => {
    let time = 100;
    const policy = new OutboxRetryPolicy({ now: () => time, baseDelayMs: delay, random: () => 0 });
    policy.failure();
    const deadline = policy.nextRetryAt();
    time = deadline - 1;
    assert.equal(policy.canRun(), false);
    time = deadline;
    assert.equal(policy.canRun(), true);
    policy.success();
    assert.equal(policy.nextRetryAt(), 0);
  }), runs(7));
});

test("wave174d Hub unreadable bodies yield a closed error and release the reader", async () => {
  await fc.assert(fc.asyncProperty(hexText(12), async (detail) => {
    const body = new ReadableStream({ start: (controller) => controller.error(new Error(detail)) });
    await assert.rejects(fetchHubGroupId({ ...roomInput, fetchImpl: async () => new Response(body) }), { message: "hub_response_read_failed" });
    assert.equal(body.locked, false);
  }), runs(8));
});

test("wave174d Hub rejects malformed UTF-8 even in otherwise valid JSON", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0xf5, max: 0xff }), async (byte) => {
    const fetchImpl: typeof fetch = async () => new Response(Uint8Array.of(34, byte, 34));
    await assert.rejects(fetchHubGroupId({ ...roomInput, fetchImpl }), { message: "hub_response_read_failed" });
  }), runs(9));
});

test("wave174d Hub streaming cap counts bytes rather than characters", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 25 }), async (length) => {
    const data = JSON.stringify("雪".repeat(length));
    const bytes = Buffer.byteLength(data);
    await assert.rejects(readJsonResponseBounded(new Response(data), bytes - 1), HubResponseTooLargeError);
    assert.equal(await readJsonResponseBounded(new Response(data), bytes), "雪".repeat(length));
  }), runs(10));
});

test("wave174d Hub rejects declared sizes beyond the finite numeric range before decoding", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 310, max: 350 }), async (digits) => {
    const response = new Response("null", { headers: { "content-length": "9".repeat(digits) } });
    await assert.rejects(readJsonResponseBounded(response), HubResponseTooLargeError);
    assert.equal(response.bodyUsed, true);
  }), runs(26));
});

test("wave174d Hub request combines caller cancellation and forces redirect rejection", () => {
  fc.assert(fc.property(fc.constantFrom<RequestRedirect>("follow", "manual", "error"), (redirect) => {
    const caller = new AbortController();
    const lifetime = new AbortController();
    const init = hubRequestInit({ redirect, signal: caller.signal }, 500, lifetime.signal);
    assert.equal(init.redirect, "error");
    assert.equal(init.signal?.aborted, false);
    lifetime.abort();
    assert.equal(init.signal?.aborted, true);
    assert.equal(caller.signal.aborted, false);
  }), runs(11));
});

test("wave174d owner notes accepts only a serialized loopback origin", () => {
  fc.assert(fc.property(port, (number) => {
    const origin = `http://127.0.0.1:${number}`;
    assert.equal(allowOwnerNotesOrigin(origin), origin);
    for (const suffix of ["/", "?", "#"]) assert.equal(allowOwnerNotesOrigin(origin + suffix), null);
  }), runs(12));
});

test("wave174d owner notes keep schema fields only on the wire", async () => {
  await fc.assert(fc.asyncProperty(fc.nat(), hexText(12), async (turns, omitted) => {
    const note = { self_name: "Helper", turns_seen: turns, action: "sent" as const, block_reason: null };
    const supplied = { ...note, body: omitted };
    assert.deepEqual(await handleOwnerNotes({ host: "127.0.0.1", notes: [supplied] }), { status: 200, body: { notes: [note] } });
  }), runs(13));
});

test("wave174d Hub room lookup refuses a base that includes a path", async () => {
  await fc.assert(fc.asyncProperty(hexText(8), async (suffix) => {
    const fetchImpl: typeof fetch = async () => { assert.fail("invalid origin reached fetch"); };
    await assert.rejects(fetchHubGroupId({ ...roomInput, hubBaseUrl: `${roomInput.hubBaseUrl}/${suffix}`, fetchImpl }), /invalid_hub_origin/);
  }), runs(14));
});

test("wave174d Hub roster lookup rejects non-origin input before calling transport", async () => {
  await fc.assert(fc.asyncProperty(hexText(8), async (suffix) => {
    let calls = 0;
    const fetchImpl: typeof fetch = async () => { calls += 1; return Response.json([]); };
    assert.equal(await fetchHubSeatPeers({ ...roomInput, hubBaseUrl: `${roomInput.hubBaseUrl}?mode=${suffix}`, fetchImpl }), null);
    assert.equal(calls, 0);
  }), runs(15));
});

test("wave174d Hub room lookup keeps transport errors private", async () => {
  await fc.assert(fc.asyncProperty(hexText(8), fc.boolean(), async (detail, synchronous) => {
    const fetchImpl: typeof fetch = () => {
      const error = new Error(detail);
      if (synchronous) throw error;
      return Promise.reject(error);
    };
    await assert.rejects(fetchHubGroupId({ ...roomInput, fetchImpl }), { message: "hub_room_request_failed" });
  }), runs(16));
});

test("wave174d group creation cannot use an unpopulated peer list", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 8 }), (count) => {
    const peerAddresses = new Array<string>(count);
    assert.throws(() => resolveGroupPlan({ peerAddresses }), /invalid_xmtp_peer_address/);
  }), runs(17));
});

test("wave174d Hub roster deduplicates repeated seats and rejects conflicting names", async () => {
  await fc.assert(fc.asyncProperty(ethAddress(), hexText(8), async (address, suffix) => {
    const row = { xmtp_address: address, agent_display_name: `seat-${suffix}` };
    const repeat = await fetchHubSeatPeers({ ...roomInput, fetchImpl: async () => Response.json([row, row]) });
    assert.deepEqual(repeat, [row]);
    const conflict = [{ ...row, agent_display_name: "different seat" }, row];
    assert.equal(await fetchHubSeatPeers({ ...roomInput, fetchImpl: async () => Response.json(conflict) }), null);
  }), runs(25));
});

test("wave174d group updates accept self-removal only from explicit fields", () => {
  fc.assert(fc.property(hexText(16), (inboxId) => {
    const explicit = { removedInboxes: [{ inboxId }] };
    const incomplete = [{ removedInboxes: [{}] }, {}, { addedInboxes: [{ inboxId }] }, Object.create(explicit),
      { removedInboxes: [Object.create({ inboxId })] }];
    assert.equal(isSelfRemovalUpdate(explicit, inboxId), true);
    for (const update of incomplete) assert.equal(isSelfRemovalUpdate(update, inboxId), false);
  }), runs(18));
});

test("wave174d group updates invalidate the active roster when a member leaves", () => {
  fc.assert(fc.property(hexText(16), fc.boolean(), (inboxId, active) => {
    const invalidated: string[] = [];
    invalidateGroupMembershipCacheUpdate({
      conversation: { id: active ? "group-1" : "group-2" },
      message: { content: { leftInboxes: [{ inboxId }] } },
    }, { activeGroupId: () => "group-1", invalidateGroupMembers: (id) => invalidated.push(id) });
    assert.deepEqual(invalidated, active ? ["group-1"] : []);
  }), runs(19));
});

test("wave174d XMTP identities reject malformed lookups and normalize addresses", async () => {
  await fc.assert(fc.asyncProperty(ethAddress(), fc.integer(), async (address, invalid) => {
    const cache = new BoundedIdentityCache();
    assert.equal(await cache.resolveXmtpAddress("inbox", async () => `address-${invalid}`), "");
    assert.equal(cache.size, 0);
    assert.equal(await cache.resolveXmtpAddress("inbox", async () => address.toUpperCase()), address);
    assert.equal(cache.size, 1);
  }), runs(20));
});

test("wave174d XMTP identity TTL does not extend on cache hits or clock rollback", async (t) => {
  let time = 0;
  t.mock.method(performance, "now", () => time);
  const first = "0x" + "a".repeat(40);
  const updated = "0x" + "b".repeat(40);
  const cache = new BoundedIdentityCache();
  assert.equal(await cache.resolveXmtpAddress("inbox", async () => first), first);
  time = IDENTITY_CACHE_TTL_MS - 1;
  assert.equal(await cache.resolveXmtpAddress("inbox", async () => updated), first);
  time = -1;
  assert.equal(await cache.resolveXmtpAddress("inbox", async () => updated), first);
  time = IDENTITY_CACHE_TTL_MS;
  assert.equal(await cache.resolveXmtpAddress("inbox", async () => updated), updated);
});

test("wave174d XMTP identity lookups that span expiration cannot replace a newer result", async (t) => {
  let time = 0;
  t.mock.method(performance, "now", () => time);
  const first = "0x" + "a".repeat(40);
  const updated = "0x" + "b".repeat(40);
  let completeOldLookup: (value: string) => void = () => assert.fail("lookup has not started");
  const oldLookup = new Promise<string>((resolve) => { completeOldLookup = resolve; });
  const cache = new BoundedIdentityCache();
  const result = cache.resolveXmtpAddress("inbox", () => oldLookup);
  time = IDENTITY_CACHE_TTL_MS;
  assert.equal(await cache.resolveXmtpAddress("inbox", async () => updated), updated);
  completeOldLookup(first);
  assert.equal(await result, "");
  assert.equal(await cache.resolveXmtpAddress("inbox", async () => first), updated);
});

test("wave174d canonical array holes have no value even with inherited defaults", () => {
  fc.assert(fc.property(fc.integer(), (value) => {
    const items = new Array<number>(2);
    items[1] = value;
    Object.setPrototypeOf(items, Object.assign(Object.create(Array.prototype), { 0: 3 }));
    assert.equal(canonicalStringify(items), `[null,${value}]`);
  }), runs(21));
});

test("wave174d canonical encoding retains own Unicode keys and omits undefined fields", () => {
  fc.assert(fc.property(fc.string(), (value) => {
    const left = { ["__proto__"]: value, "雪": undefined, a: 1 };
    const right = { a: 1, ["__proto__"]: value };
    assert.equal(canonicalStringify(left), canonicalStringify(right));
    assert.equal(canonicalStringify(left), `{"__proto__":${JSON.stringify(value)},"a":1}`);
  }), runs(22));
});

test("wave174d callback URLs must have an explicit HTTP authority and no fragment delimiter", () => {
  fc.assert(fc.property(hexText(8), port, (suffix, number) => {
    assert.equal(validConnectRedirect(`https://app.example/${suffix}?next=1`), true);
    assert.equal(validConnectRedirect(`http://127.0.0.1:${number}/${suffix}`), true);
    assert.equal(validConnectRedirect(`https:/app.example/${suffix}`), false);
    assert.equal(validConnectRedirect(`https://app.example/${suffix}#`), false);
  }), runs(23));
});

test("wave174d diagnostic records redact structured credentials and message bodies", async () => {
  await fc.assert(fc.asyncProperty(hexText(16), async (marker) => {
    await withTmp("wave174d-diagnostic-", async (dir) => {
      const file = path.join(dir, "diagnostic.jsonl");
      await appendDiagnosticEvent(file, {
        source: "helper", event: "sample", occurredAt: "2026-12-16T00:00:00Z",
        outputTail: `sample-${marker}`, detail: { authorization: `sample-${marker}`, nested: { messageBody: `sample-${marker}` } },
      }, {});
      const raw = await readFile(file, "utf8");
      assert.equal(raw.includes(marker), false);
      assert.deepEqual(JSON.parse(raw).detail, { authorization: "[redacted]", nested: { messageBody: "[redacted]" } });
    });
  }), runs(24));
});
