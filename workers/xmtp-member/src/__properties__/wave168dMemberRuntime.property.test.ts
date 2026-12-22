import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { startCloudSeatPolling } from "../helper/cloudSeat.ts";
import { joinHubCall, parseInviteInput, isValidAgentRegisterChallengeMessage } from "../inviteRegistration.ts";
import { completeWithFetch } from "../modelComplete.ts";
import { rotatePairingToken } from "../pairingCredentials.ts";
import { checkScopeConstraints, normalizePolicy } from "../policy.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { RoomInbox } from "../roomInbox.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { bindGroupToHub, loadConfigFromEnv } from "../runtime/config.ts";
import { createSeatLease } from "../runtime/lease.ts";
import { readStateFileNoFollow } from "../secureFile.ts";
import { GroupMemberCache, isSenderAuthorized } from "../senderPolicy.ts";
import { decideReply } from "../turnPolicy.ts";

const runs = (seed: number) => ({ seed: 168_400 + seed, numRuns: 12 });
const invisible = fc.constantFrom("\u200b", "\u2060", "\u202e", "\ufeff", "\u034f");
const address = "0x" + "ab".repeat(20);
const origin = "https://hub.example";
const unexpectedFetch: typeof fetch = async () => { assert.fail("unexpected network call"); };

async function inTemp(run: (root: string) => Promise<void>): Promise<void> {
  const root = await mkdtemp(path.join(os.tmpdir(), "mapr-wave168d-"));
  try { await run(root); }
  finally { await rm(root, { recursive: true, force: true }); }
}

test("168d config rejects invisible identity characters before trimming", () => {
  fc.assert(fc.property(invisible, fc.constantFrom("XMTP_SELF_NAME", "XMTP_PARTICIPANTS"), (hidden, key) => {
    assert.throws(() => loadConfigFromEnv({ [key]: hidden + "Codex" }), /invalid_member_identity/);
  }), runs(1));
});

test("168d config rejects an explicitly invalid Hub token", () => {
  fc.assert(fc.property(fc.constantFrom(" ", "a b", "x\r\n", "\u200bx"), (token) => {
    assert.throws(() => loadConfigFromEnv({ HUB_TOKEN: token, MAPR_AGENT_TOKEN: "fallback" }), /invalid_hub_token/);
  }), runs(2));
});

test("168d optional blank Hub configuration retains local-only startup", () => {
  const config = loadConfigFromEnv({ HUB_BASE_URL: "", HUB_TOKEN: "" });
  assert.equal(config.hubBaseUrl, undefined);
  assert.equal(config.hubToken, undefined);
});

test("168d binding rejects URL parser normalization before fetch", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("/.", "/%2e", "/a/..", "/?", "/#", "\\", "@hub.example"), async (suffix) => {
    await assert.rejects(bindGroupToHub(origin + suffix, "room", "token", "group", { fetchImpl: unexpectedFetch }), /invalid_hub_base_url/);
  }), runs(3));
});

test("168d binding rejects dot segment room IDs before fetch", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(".", ".."), async (room) => {
    await assert.rejects(bindGroupToHub(origin, room, "token", "group", { fetchImpl: unexpectedFetch }), /invalid_hub_room_id/);
  }), runs(4));
});

test("168d invite rejects hidden characters and ambiguous query tokens", () => {
  fc.assert(fc.property(fc.oneof(
    invisible.map((hidden) => `https://hub.example/${hidden}?invite=token`),
    fc.constantFrom("?invite=a&invite=b", "?invite=a&token=b", "?invite=%20a", "?invite=a%0A")
      .map((query) => origin + query)
  ), (invite) => assert.throws(() => parseInviteInput(invite), /invalid_invite_url/)), runs(5));
});

test("168d invite challenge rejects overflowed UTC dates and hidden nonce characters", () => {
  fc.assert(fc.property(fc.oneof(
    fc.integer({ min: 29, max: 31 }).map((day) => ({ nonce: "nonce", expiry: `2026-02-${day}T00:00:00Z` })),
    invisible.map((hidden) => ({ nonce: `nonce${hidden}`, expiry: "2026-12-31T00:00:00Z" })),
  ), ({ nonce, expiry }) => {
    const message = ["MAPR-XP1", "action: invite-agent-register", "resource: token",
      `address: ${address}`, `nonce: ${nonce}`, `expires_at: ${expiry}`].join("\n");
    assert.equal(isValidAgentRegisterChallengeMessage(message, { token: "token", address, nonce }), false);
  }), runs(6));
});

test("168d invite POST validates its Hub origin before network access", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("file:///local", origin + "/app", "https://user@hub.example"), async (base) => {
    let calls = 0;
    const fetchImpl: typeof fetch = async () => { calls++; return new Response("{}", { status: 200 }); };
    const response = await joinHubCall(fetchImpl, base, "/api/v1/invites/nonce", { method: "POST", body: {} });
    assert.equal(calls, 0);
    assert.equal(response.status, 0);
  }), runs(7));
});

test("168d model request rejects invalid credentials before invoking fetch", async () => {
  await fc.assert(fc.asyncProperty(invisible, async (hidden) => {
    await assert.rejects(completeWithFetch({
      apiKey: `key${hidden}`, url: origin, prompt: "", fetchImpl: unexpectedFetch,
    }), /invalid_model_api_key/);
  }), runs(8));
});

test("168d lease does not discard the cancellation carried by a Request", async () => {
  await fc.assert(fc.asyncProperty(fc.boolean(), async (withInit) => {
    const lease = createSeatLease("");
    const controller = new AbortController();
    controller.abort(new Error("caller_cancelled"));
    const request = new Request("http://127.0.0.1:1", { signal: controller.signal });
    const init = withInit ? { signal: new AbortController().signal } : undefined;
    if (init) init.signal = controller.signal;
    await assert.rejects(lease.guardedFetch(request, init), /caller_cancelled/);
  }), runs(9));
});

test("168d shutdown fences an operation that captured a managed seat signal", async () => {
  await fc.assert(fc.asyncProperty(fc.string(), async (reason) => {
    const lease = createSeatLease("managed");
    await lease.operation.run(new AbortController().signal, async () => {
      lease.markStopping();
      assert.equal(lease.operationSignal().aborted, true, reason);
    });
  }), runs(10));
});

test("168d shutdown prevents a previously authorized operation from invoking fetch", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", unexpectedFetch);
  await fc.assert(fc.asyncProperty(fc.string(), async (suffix) => {
    const lease = createSeatLease("managed");
    await lease.operation.run(new AbortController().signal, async () => {
      lease.markStopping();
      assert.throws(() => lease.guardedFetch(`${origin}/${suffix}`), { name: "AbortError" });
    });
  }), runs(30));
  assert.equal(fetchMock.mock.callCount(), 0);
});

test("168d cloud poller clamps invalid delays away from Node's 1 ms fallback", (t) => {
  fc.assert(fc.property(fc.constantFrom(-3, 0, 0.5, NaN, Infinity, 2 ** 31), (intervalMs) => {
    const setIntervalMock = t.mock.method(globalThis, "setInterval", (_callback: () => void, delay?: number) => {
      assert.ok(delay !== undefined && delay >= 1_000 && delay <= 2_147_483_647);
      return setTimeout(() => {}, 0);
    });
    try {
      const poller = startCloudSeatPolling({ hubOrigin: origin, seatId: "bad", agentToken: "token", intervalMs });
      assert.equal(setIntervalMock.mock.callCount(), 1);
      poller.stop();
    } finally { setIntervalMock.mock.restore(); }
  }), runs(11));
});

test("168d secure reads reject malformed UTF-8 instead of replacing bytes", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 128, max: 191 }), async (byte) => {
    await inTemp(async (root) => {
      const file = path.join(root, "state");
      await writeFile(file, Buffer.from([0x22, byte, 0x22]));
      await assert.rejects(readStateFileNoFollow(file, "State", 1024), /invalid UTF-8/);
    });
  }), runs(12));
});

test("168d secure reads reject a symlinked containing directory", async () => {
  await fc.assert(fc.asyncProperty(fc.integer(), async (nonce) => {
    await inTemp(async (root) => {
      const real = path.join(root, "real");
      const alias = path.join(root, "alias");
      await mkdir(real);
      await symlink(real, alias, "dir");
      const name = `state-${nonce}`;
      await writeFile(path.join(real, name), "{}");
      await assert.rejects(readStateFileNoFollow(path.join(alias, name), "State", 1024), /symlink/);
    });
  }), runs(25));
});

test("168d bounded JSONL recovers an incomplete UTF-8 record at EOF", async () => {
  await fc.assert(fc.asyncProperty(fc.integer(), async (value) => {
    await inTemp(async (root) => {
      const file = path.join(root, "events.jsonl");
      await writeFile(file, Buffer.concat([Buffer.from('{"old":true}\n{"tail":"'), Buffer.from([0xe2])]));
      await appendJsonLineBounded(file, { value });
      assert.deepEqual((await readFile(file, "utf8")).trim().split("\n").map((line) => JSON.parse(line)), [{ old: true }, { value }]);
    });
  }), runs(27));
});

test("168d pairing rotation preserves malformed files byte for byte", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 128, max: 191 }), async (byte) => {
    await inTemp(async (root) => {
      const envFile = path.join(root, "seat.env");
      const raw = Buffer.concat([Buffer.from("MAPR_SEAT_ID=seat\nHUB_TOKEN=before\n#"), Buffer.from([byte])]);
      await writeFile(envFile, raw, { mode: 0o600 });
      await assert.rejects(rotatePairingToken({ envFile, seatId: "seat", previousToken: "before", nextToken: "after" }));
      assert.deepEqual(await readFile(envFile), raw);
    });
  }), runs(13));
});

test("168d pairing does not write dotenv metacharacters as naked tokens", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("#", "'", '"', "`"), async (meta) => {
    await assert.rejects(rotatePairingToken({
      envFile: "/nonexistent-wave168d-parent/seat.env", seatId: "seat", previousToken: "before", nextToken: `${meta}after`,
    }), /invalid_pairing_token_rotation/);
  }), runs(14));
});

const now = Date.UTC(2026, 11, 15);
const messageAt = (id: string, ms: number): HistoryMessageLike => ({
  id, senderInboxId: "peer", content: "body", sentAt: new Date(ms), sentAtNs: BigInt(ms) * 1_000_000n,
});
const historyDeps = (inbox: RoomInbox) => ({
  inbox, selfInboxId: "self", isEnvelope: () => false, now: () => now, resolveSender: async () => address,
  sourceFor: (sender: string, item: HistoryMessageLike) => ({
    sender, role: "unknown" as const, roomId: "room", sentAt: item.sentAt.toISOString(),
  }),
});

test("168d inbox compaction keeps dedupe entries for retained message bodies", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 5 }), async (dedupeLimit) => {
    await inTemp(async (root) => {
      const file = path.join(root, "inbox.json");
      const options = { dedupeLimit, compactionSegments: 1, now: () => now };
      const inbox = await RoomInbox.open(file, options);
      const body = { id: "body", text: "kept", source: historyDeps(inbox).sourceFor(address, messageAt("body", now)) };
      assert.equal(await inbox.claim(body.id, body), true);
      for (let i = 0; i < dedupeLimit; i++) await inbox.claim(`empty-${i}`);
      const reopened = await RoomInbox.open(file, options);
      assert.equal(await reopened.claim(body.id, body), false);
      assert.deepEqual(reopened.summary().map(({ id }) => id), [body.id]);
    });
  }), runs(26));
});

test("168d inbox compaction bounds the retained body window by dedupe capacity", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 5 }), async (dedupeLimit) => {
    await inTemp(async (root) => {
      const file = path.join(root, "inbox.json");
      const options = { dedupeLimit, compactionSegments: 1, now: () => now };
      const inbox = await RoomInbox.open(file, options);
      const source = historyDeps(inbox).sourceFor(address, messageAt("body", now));
      for (let i = 0; i <= dedupeLimit; i++) await inbox.claim(`body-${i}`, { id: `body-${i}`, text: "body", source });
      const reopened = await RoomInbox.open(file, options);
      assert.deepEqual(reopened.summary().map(({ id }) => id),
        Array.from({ length: dedupeLimit }, (_, i) => `body-${i + 1}`));
    });
  }), runs(28));
});

test("168d history does not persist a future poison timestamp", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 300_001, max: 90_000_000 }), async (skew) => {
    await inTemp(async (root) => {
      const inbox = await RoomInbox.open(path.join(root, "inbox.json"), { now: () => now });
      const good = messageAt("good", now);
      const bad = messageAt("bad", now + skew);
      await syncRoomHistory({ ...historyDeps(inbox), conversation: { messages: async () => [good, bad] } });
      assert.deepEqual(inbox.syncCursor, { sentAtNs: String(good.sentAtNs), messageId: good.id });
    });
  }), runs(15));
});

test("168d history does not request a position behind its durable cursor", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 100 }), async (lag) => {
    await inTemp(async (root) => {
      const inbox = await RoomInbox.open(path.join(root, "inbox.json"), { now: () => now });
      const storedNs = BigInt(now) * 1_000_000n;
      await inbox.restore([], { syncCursor: { sentAtNs: String(storedNs), messageId: "stored" } });
      const requested: Array<bigint | undefined> = [];
      await syncRoomHistory({ ...historyDeps(inbox), pageLimit: 1, maxPages: 2, conversation: {
        messages: async (options) => {
          requested.push(options?.sentAfterNs);
          return requested.length === 1 ? [messageAt("old", now - lag)] : [];
        },
      } });
      assert.ok(requested.every((ns) => ns !== undefined && ns >= storedNs - 1n));
      assert.equal(inbox.status.unread, 0);
    });
  }), runs(16));
});

test("168d history rejects responses exceeding the requested page bound", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 8 }), async (limit) => {
    await inTemp(async (root) => {
      const inbox = await RoomInbox.open(path.join(root, "inbox.json"), { now: () => now });
      const rows = Array.from({ length: limit + 1 }, (_, i) => messageAt(String(i), now + i));
      await assert.rejects(syncRoomHistory({ ...historyDeps(inbox), pageLimit: limit,
        conversation: { messages: async () => rows },
      }), /invalid_history_batch_size/);
      assert.equal(inbox.syncCursor, null);
    });
  }), runs(17));
});

test("168d stale roster responses cannot authorize after a newer refresh", async () => {
  await fc.assert(fc.asyncProperty(fc.string(), async (suffix) => {
    const cache = new GroupMemberCache();
    let resolveOld: (roster: unknown) => void = () => {};
    const old = new Promise<unknown>((resolve) => { resolveOld = resolve; });
    const group = { id: `group${suffix}`, members: () => old };
    const pending = cache.allows(address, group, { forceRefresh: true });
    assert.equal(await cache.allows(address, { ...group, members: async () => [] }, { forceRefresh: true }), false);
    resolveOld([{ accountIdentifiers: [{ identifier: address }] }]);
    assert.equal(await pending, false);
  }), runs(18));
});

test("168d roster TTL expires when monotonic time advances despite a wall-clock rollback", async (t) => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 100 }), async (advance) => {
    const wall = t.mock.method(Date, "now", () => now);
    const monotonic = t.mock.method(performance, "now", () => 100);
    try {
      const cache = new GroupMemberCache(100);
      let members: unknown[] = [{ accountIdentifiers: [{ identifier: address }] }];
      const group = { id: "group", members: async () => members };
      assert.equal(await cache.allows(address, group), true);
      members = [];
      wall.mock.mockImplementation(() => now - 10_000);
      monotonic.mock.mockImplementation(() => 200 + advance);
      assert.equal(await cache.allows(address, group), false);
    } finally {
      monotonic.mock.restore();
      wall.mock.restore();
    }
  }), runs(29));
});

test("168d a failed refresh cannot restore a roster that expired while awaiting it", async (t) => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 100 }), async (advance) => {
    const wall = t.mock.method(Date, "now", () => now);
    const monotonic = t.mock.method(performance, "now", () => 100);
    try {
      const cache = new GroupMemberCache(100);
      const group = { id: "group", members: async () => [{ accountIdentifiers: [{ identifier: address }] }] };
      assert.equal(await cache.allows(address, group), true);
      let fail: (error: Error) => void = () => {};
      const roster = new Promise<unknown>((_, reject) => { fail = reject; });
      const refresh = cache.allows("0x" + "ff".repeat(20), { ...group, members: () => roster });
      monotonic.mock.mockImplementation(() => 200 + advance);
      fail(new Error("network"));
      assert.equal(await refresh, false);
      assert.equal(cache.size(), 0);
    } finally {
      monotonic.mock.restore();
      wall.mock.restore();
    }
  }), runs(31));
});

test("168d sender authorization rechecks membership epoch after revocation removal", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 100 }), async (suffix) => {
    const groupMembers = new GroupMemberCache();
    const id = `group-${suffix}`;
    const allowed = await isSenderAuthorized({
      sender: address, isGroup: true, conversation: { id, members: async () => [{ accountIdentifiers: [{ identifier: address }] }] },
    }, {
      groupMembers, allowGroupMembers: true, allowedSenders: [],
      revoked: { has: () => true, remove: async () => { groupMembers.invalidate(id); } },
    });
    assert.equal(allowed, false);
  }), runs(19));
});

test("168d round robin fails closed for invalid turn state", () => {
  fc.assert(fc.property(fc.constantFrom(-1, -0.5, 0.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1), (turnIndex) => {
    assert.equal(decideReply({ text: "plain", turnIndex, selfName: "Codex", participants: ["Codex", "Claude"] }).reply, false);
  }), runs(20));
});

test("168d mentions adjacent to invisible characters do not acquire a false boundary", () => {
  fc.assert(fc.property(invisible, fc.constantFrom("Codex", "all", "全体"), (hidden, target) => {
    assert.equal(decideReply({ text: `@${target}${hidden}else`, turnIndex: 0, selfName: "Codex", participants: [] }).reply, false);
  }), runs(21));
});

test("168d ordinary line breaks and tabs still delimit mentions", () => {
  for (const whitespace of ["\t", "\r", "\n", "\r\n"]) {
    assert.equal(decideReply({ text: `plain${whitespace}@Codex${whitespace}hello`, turnIndex: 0,
      selfName: "Codex", participants: [] }).reason, "mentioned");
  }
});

test("168d policy normalization denies ambiguous case aliases", () => {
  fc.assert(fc.property(fc.boolean(), (flip) => {
    const entries = [[address, []], [address.toUpperCase(), ["email.receipt"]]];
    const policy = normalizePolicy({ allow: Object.fromEntries(flip ? entries.reverse() : entries) });
    assert.deepEqual(policy.allow[address] ?? [], []);
  }), runs(22));
});

test("168d invalid runtime policy ceilings cannot approve a date range", () => {
  fc.assert(fc.property(fc.constantFrom(NaN, Infinity, 1.5, 32), (max_range_days) => {
    assert.equal(checkScopeConstraints({ allow: {}, max_range_days }, {
      scope: "calendar.free_busy", constraints: { date_from: "2026-12-15", date_to: "2026-12-15" },
    }).ok, false);
  }), runs(23));
});

test("168d inline attachment metadata rejects invisible IDs before forwarding its text", () => {
  fc.assert(fc.property(invisible, (hidden) => {
    const bytes = Buffer.alloc(4096, 1);
    const frame = {
      v: 1, kind: "encrypted-attachment", text: "@Codex", attachment: {
        id: `attachment${hidden}`, fileName: "test.pdf", mimeType: "application/pdf",
        byteSize: 1, key: Buffer.alloc(32).toString("base64url"),
        envelope: { version: 1, ciphertextSha256: createHash("sha256").update(bytes).digest("hex"),
          ciphertextSizeBucket: bytes.length,
          encryptedMetadata: { iv: Buffer.alloc(12).toString("base64url"), ciphertext: bytes.toString("base64url") },
        },
      },
    };
    assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
  }), runs(24));
});
