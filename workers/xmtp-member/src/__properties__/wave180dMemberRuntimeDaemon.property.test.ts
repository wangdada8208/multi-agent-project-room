import assert from "node:assert/strict";
import { mkdir, readFile, readdir, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { checkpointFromVerification, signLedgerCheckpoint } from "../activity.ts";
import { parseBridgeArgs, readOpenedOutboxTextBounded } from "../bot-bridge.ts";
import { classifyJoinReason, runJoinCommand } from "../cliJoin.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { fetchHubGroupId, resolveGroupPlan } from "../groupPlan.ts";
import { syncSeatActivityToHub } from "../helper/activitySync.ts";
import { discoverAssistants, sanitizeAssistantDiscoveryReport } from "../helper/discoverAssistants.ts";
import { serializedSeatLifecycle } from "../helper/seatLifecycleLock.ts";
import type { SeatRecord } from "../helper/types.ts";
import { appendLedger, buildLedgerEntry, verifyLedger } from "../ledger.ts";
import type { OwnerNote } from "../ownerNote.ts";
import { allowOwnerNotesOrigin, handleOwnerNotes, readOwnerNotesFile } from "../ownerNotesHttp.ts";
import { rotatePairingToken } from "../pairingCredentials.ts";
import { bindGroupToHub, loadConfigFromEnv, normalizeOwnerNotesPort } from "../runtime/config.ts";
import { createSeatLease } from "../runtime/lease.ts";
import { createConsentLifecycleReconciler } from "../runtime/maintenance.ts";
import { ethAddress, propertySeed, stringOf, TEST_OWNER_ADDRESS, TEST_OWNER_KEY, withTmp } from "./propertyTestUtils.ts";

const runs = (id: number, numRuns = 8) => ({ seed: propertySeed(180_000 + id), numRuns });
const token = stringOf(fc.constantFrom("a", "B", "2", "_", "-"), { minLength: 1, maxLength: 24 });
const noFetch: typeof fetch = async () => assert.fail("unexpected fetch");
const temp = <T>(fn: (dir: string) => Promise<T>) => withTmp("wave180d-", fn);

test("180d bridge closes the outbox handle when a chunk read rejects", async () => {
  await fc.assert(fc.asyncProperty(token, async (message) => {
    const error = new Error(message);
    let closes = 0;
    await assert.rejects(readOpenedOutboxTextBounded({
      stat: async () => ({ isFile: () => true }),
      read: async () => { throw error; },
      close: async () => { closes += 1; },
    }, 16), (thrown) => thrown === error);
    assert.equal(closes, 1);
  }), runs(1));
});

function outboxHandle(bytes: Buffer, chunkSize: number) {
  let position = 0;
  return {
    closes: 0,
    stat: async () => ({ isFile: () => true }),
    async read(buffer: Buffer, offset: number, length: number) {
      const bytesRead = bytes.copy(buffer, offset, position, position + Math.min(chunkSize, length));
      position += bytesRead;
      return { bytesRead };
    },
    async close() { this.closes += 1; },
  };
}

test("180d bridge accepts an exact byte budget across split UTF-8 characters", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 12 }), async (count) => {
    const text = "会🙂".repeat(count);
    const bytes = Buffer.from(text);
    const handle = outboxHandle(bytes, 2);
    assert.deepEqual(await readOpenedOutboxTextBounded(handle, bytes.length), { status: "ok", text });
    assert.equal(handle.closes, 1);
  }), runs(2));
});

test("180d bridge rejects oversized text before decoding a split character", async () => {
  await fc.assert(fc.asyncProperty(token, async (prefix) => {
    const handle = outboxHandle(Buffer.from(prefix + "🙂"), 1);
    assert.deepEqual(await readOpenedOutboxTextBounded(handle, prefix.length + 2), { status: "too_large" });
    assert.equal(handle.closes, 1);
  }), runs(3));
});

test("180d bridge rejects an incomplete final UTF-8 character", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (count) => {
    const bytes = Buffer.from("🙂").subarray(0, count);
    const handle = outboxHandle(bytes, 1);
    assert.deepEqual(await readOpenedOutboxTextBounded(handle, 4), { status: "invalid_utf8" });
    assert.equal(handle.closes, 1);
  }), runs(4));
});

test("180d bridge clamps positive short polling intervals", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 49 }), (delay) => {
    assert.equal(parseBridgeArgs(["--group", "group-1", "--poll-ms", String(delay)], {}).pollMs, 50);
  }), runs(5));
});

const localDiscovery = {
  platform: "linux" as const,
  searchDirs: ["/mock"],
  isExecutable: async () => true,
  readVersion: async () => "v1.2.3",
};

test("180d discovery schedules overflow-sized timeouts at the timer ceiling", async (t) => {
  const realSetTimeout = globalThis.setTimeout;
  const delays: number[] = [];
  t.mock.method(globalThis, "setTimeout", (callback: () => void, delay: number) => {
    delays.push(delay);
    return realSetTimeout(callback, Math.min(delay, 100));
  });
  await fc.assert(fc.asyncProperty(fc.integer({ min: 2_147_483_648, max: 4_294_967_296 }), async (timeout) => {
    delays.length = 0;
    await discoverAssistants({ ...localDiscovery, probeTimeoutMs: timeout, totalTimeoutMs: timeout });
    assert.ok(delays.length > 1);
    assert.equal(Math.max(...delays), 2_147_483_647);
  }), runs(6));
});

test("180d discovery preserves probes with a positive fractional budget", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 999 }), async (numerator) => {
    const report = await discoverAssistants({ ...localDiscovery, probeTimeoutMs: numerator / 1000, totalTimeoutMs: 200 });
    assert.ok(report.assistants.every(({ installed }) => installed));
  }), runs(7));
});

test("180d discovery strips unrecognized installed assistants", () => {
  fc.assert(fc.property(token, (id) => {
    const report = sanitizeAssistantDiscoveryReport({ assistants: [{ id: "unknown-" + id, installed: true }] }, "");
    assert.ok(report.assistants.every(({ installed }) => !installed));
    assert.equal(report.checkedAt, new Date(0).toISOString());
  }), runs(8));
});

test("180d discovery keeps the first recognized assistant entry", () => {
  fc.assert(fc.property(fc.nat(999), (patch) => {
    const report = sanitizeAssistantDiscoveryReport({ assistants: [
      { id: "codex", installed: true, version: "v1.2." + patch },
      { id: "codex", installed: false },
    ] }, "");
    assert.equal(report.assistants.find(({ id }) => id === "codex")?.version, "1.2." + patch);
  }), runs(9));
});

test("180d discovery treats invalid match timestamps as absent", () => {
  fc.assert(fc.property(fc.integer({ min: 13, max: 99 }), (month) => {
    const fallback = "2026-01-01T00:00:00.000Z";
    assert.equal(sanitizeAssistantDiscoveryReport({ checkedAt: "2026-" + month + "-01T00:00:00.000Z" }, fallback).checkedAt, fallback);
  }), runs(10));
});

test("180d mention-only mode stays enabled with an empty parsed participant list", () => {
  fc.assert(fc.property(stringOf(fc.constantFrom(" ", ","), { maxLength: 24 }), (padding) => {
    assert.deepEqual(loadConfigFromEnv({ XMTP_MENTION_ONLY: "1", XMTP_PARTICIPANTS: "," + padding }).participants, []);
  }), runs(11));
});

test("180d explicit participants remain available in mention-only mode", () => {
  fc.assert(fc.property(fc.array(token, { minLength: 1, maxLength: 6 }), (participants) => {
    assert.deepEqual(loadConfigFromEnv({
      XMTP_MENTION_ONLY: "1", XMTP_PARTICIPANTS: participants.join(" , "),
    }).participants, participants);
  }), runs(12));
});

test("180d legacy configuration preserves default participants with separators alone", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 30 }), (count) => {
    assert.deepEqual(loadConfigFromEnv({ XMTP_PARTICIPANTS: ",".repeat(count) }).participants, ["Codex", "Claude"]);
  }), runs(13));
});

test("180d owner notes port canonicalizes valid padded decimal values", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 65_535 }), (port) => {
    assert.equal(normalizeOwnerNotesPort(String(port).padStart(5, "0")), String(port));
  }), runs(14));
});

test("180d owner notes port rejects values just outside the transport range", () => {
  fc.assert(fc.property(fc.integer({ min: 65_536, max: 99_999 }), (port) => {
    assert.throws(() => normalizeOwnerNotesPort(String(port)), /invalid_owner_notes_port/);
  }), runs(15));
});

test("180d binding encodes a room as one path segment and disables redirects", async () => {
  await fc.assert(fc.asyncProperty(token, async (name) => {
    await bindGroupToHub("https://hub.example/", "会/" + name, "fixture-token", "group-1", {
      fetchImpl: async (url, init) => {
        assert.equal(String(url), "https://hub.example/api/v1/rooms/%E4%BC%9A%2F" + name + "/xmtp-binding");
        assert.equal(init?.redirect, "error");
        assert.deepEqual(JSON.parse(String(init?.body)), { xmtp_group_id: "group-1" });
        return new Response(null, { status: 204 });
      },
    });
  }), runs(16));
});

async function writePairingAtLimit(dir: string, remaining: number) {
  const envFile = path.join(dir, ".env");
  const assignments = "MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=old\n";
  const budget = 64 * 1024 - remaining - Buffer.byteLength(assignments) - 2;
  const contents = assignments + "#" + "会".repeat(Math.floor(budget / 3)) + "x".repeat(budget % 3) + "\n";
  await writeFile(envFile, contents, { mode: 0o600 });
  return { envFile, contents };
}

function rotate(envFile: string, nextToken: string, seatId = "seat-1") {
  return rotatePairingToken({ envFile, seatId, previousToken: "old", nextToken });
}

test("180d pairing refuses a rotation that would exceed the UTF-8 file budget", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 16 }), async (remaining) => temp(async (dir) => {
    const { envFile, contents } = await writePairingAtLimit(dir, remaining);
    await assert.rejects(rotate(envFile, "n".repeat(remaining + 4)), /pairing_file_too_large/);
    assert.equal(await readFile(envFile, "utf8"), contents);
    assert.deepEqual(await readdir(dir), [".env"]);
  })), runs(17));
});

test("180d pairing can rotate to the exact byte cap and read it back", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 16 }), async (remaining) => temp(async (dir) => {
    const { envFile } = await writePairingAtLimit(dir, remaining);
    const next = "n".repeat(remaining + 3);
    assert.equal(await rotate(envFile, next), "rotated");
    assert.equal((await readFile(envFile)).length, 64 * 1024);
    assert.equal(await rotate(envFile, next), "already_rotated");
  })), runs(18));
});

test("180d pairing does not rotate an env file belonging to another seat", async () => {
  await fc.assert(fc.asyncProperty(token, async (id) => temp(async (dir) => {
    const { envFile, contents } = await writePairingAtLimit(dir, 32);
    assert.equal(await rotate(envFile, "fresh", "other-" + id), "not_applicable");
    assert.equal(await readFile(envFile, "utf8"), contents);
  })), runs(19));
});

test("180d pairing removes its lock after an insecure file fails validation", async () => {
  await fc.assert(fc.asyncProperty(token, async (next) => temp(async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, "MAPR_SEAT_ID=seat-1\n", { mode: 0o644 });
    await assert.rejects(rotate(envFile, next), /insecure_pairing_file/);
    assert.deepEqual(await readdir(dir), [".env"]);
  })), runs(20));
});

test("180d pairing rejects unsupported dotenv token delimiters without writing", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("'", '"', "#", "\u0060"), async (delimiter) => temp(async (dir) => {
    const envFile = path.join(dir, ".env");
    await assert.rejects(rotate(envFile, "fresh" + delimiter), /invalid_pairing_token_rotation/);
    assert.deepEqual(await readdir(dir), []);
  })), runs(21));
});

const sent = (turns_seen: number): OwnerNote => ({ self_name: "Codex", turns_seen, action: "sent", block_reason: null });

test("180d owner notes never return note data for a non-loopback host", async () => {
  await fc.assert(fc.asyncProperty(fc.nat(), async (turns) => {
    assert.deepEqual(await handleOwnerNotes({ host: "external.example", notes: [sent(turns)] }), {
      status: 403, body: { notes: [] },
    });
  }), runs(22));
});

test("180d owner notes accept canonical bracketed IPv6 origins", () => {
  fc.assert(fc.property(fc.integer({ min: 1024, max: 65_535 }), (port) => {
    const origin = "http://[::1]:" + port;
    assert.equal(allowOwnerNotesOrigin(origin), origin);
  }), runs(23));
});

test("180d owner notes reject origins carrying a path", () => {
  fc.assert(fc.property(token, (segment) => {
    assert.equal(allowOwnerNotesOrigin("http://localhost/" + segment), null);
  }), runs(24));
});

test("180d owner notes skip damaged JSONL records without dropping valid neighbors", async () => {
  await fc.assert(fc.asyncProperty(fc.nat(), async (turns) => temp(async (dir) => {
    const file = path.join(dir, "notes.jsonl");
    const first = sent(turns);
    const second = sent(turns + 1);
    await writeFile(file, JSON.stringify(first) + "\n{\n" + JSON.stringify({ ...second, private: "fixture" }) + "\n");
    assert.deepEqual(await readOwnerNotesFile(file), [first, second]);
  })), runs(25));
});

test("180d owner notes refuse to read a symlink", async () => {
  await fc.assert(fc.asyncProperty(fc.nat(), async (turns) => temp(async (dir) => {
    const file = path.join(dir, "notes.jsonl");
    await writeFile(file, JSON.stringify(sent(turns)) + "\n");
    const link = path.join(dir, "link.jsonl");
    await symlink(file, link);
    assert.deepEqual(await readOwnerNotesFile(link), []);
  })), runs(26));
});

test("180d group plans prefer an explicit environment group to a Hub group", () => {
  fc.assert(fc.property(token, token, (env, hub) => {
    assert.deepEqual(resolveGroupPlan({ envGroupId: "g" + env, hubGroupId: "h" + hub, peerAddresses: [] }), {
      action: "use", groupId: "g" + env, source: "env",
    });
  }), runs(27));
});

test("180d group plans create with valid peers and no bound group", () => {
  fc.assert(fc.property(ethAddress(), (address) => {
    assert.deepEqual(resolveGroupPlan({ hubGroupId: null, peerAddresses: [address] }), { action: "create" });
  }), runs(28));
});

test("180d group plans reject malformed peers even with a bound group", () => {
  fc.assert(fc.property(token, (id) => {
    assert.throws(() => resolveGroupPlan({ hubGroupId: "grp", peerAddresses: [id] }), /invalid_xmtp_peer_address/);
  }), runs(29));
});

test("180d group lookup rejects invalid room path segments locally", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(".", "..", "\u202e", "\ud800"), async (room) => {
    await assert.rejects(fetchHubGroupId({
      hubBaseUrl: "https://hub.example", hubRoomId: room, hubToken: "fixture-token", fetchImpl: noFetch,
    }), /invalid_hub_room_id/);
  }), runs(30));
});

test("180d group lookup rejects IDs exceeding the Hub transport bound", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 129, max: 256 }), async (length) => {
    await assert.rejects(fetchHubGroupId({
      hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "fixture-token",
      fetchImpl: async () => Response.json({ room: { xmtp_group_id: "x".repeat(length) } }),
    }), /invalid_xmtp_group_id/);
  }), runs(31));
});

test("180d a managed lease remains unavailable until its first verification", () => {
  fc.assert(fc.property(token, (id) => {
    const lease = createSeatLease(id);
    assert.equal(lease.seatUnavailable(), true);
    assert.throws(() => lease.guardedFetch("https://hub.example"), /stale_lease/);
  }), runs(32));
});

test("180d stopping overrides an active operation scope", () => {
  fc.assert(fc.property(fc.boolean(), (managed) => {
    const lease = createSeatLease(managed ? "seat-1" : "");
    lease.operation.run(new AbortController().signal, () => {
      lease.markStopping();
      assert.equal(lease.operationSignal(), lease.lifetime.signal);
      assert.equal(lease.seatUnavailable(), true);
      assert.throws(() => lease.guardedFetch("https://hub.example"), { name: "AbortError" });
    });
  }), runs(33));
});

test("180d serialized daemon lifecycle resumes in order after a failed operation", async () => {
  await fc.assert(fc.asyncProperty(fc.array(fc.nat(), { minLength: 1, maxLength: 8 }), async (values) => {
    const seen: number[] = [];
    const failed = serializedSeatLifecycle(async () => { throw new Error("fixture failure"); });
    const following = values.map((value) => serializedSeatLifecycle(async () => { seen.push(value); }));
    await assert.rejects(failed, /fixture failure/);
    await Promise.all(following);
    assert.deepEqual(seen, values);
  }), runs(34));
});

test("180d CLI join reports known unavailable invite statuses", () => {
  fc.assert(fc.property(fc.constantFrom(404, 410), (status) => {
    assert.equal(classifyJoinReason("nonce_failed:" + status), "invite_invalid");
  }), runs(35));
});

test("180d CLI join uses a generic failure for other HTTP status codes", () => {
  fc.assert(fc.property(fc.integer({ min: 500, max: 599 }), (status) => {
    assert.equal(classifyJoinReason("nonce_failed:" + status), "registration_failed");
  }), runs(36));
});

test("180d CLI join reports missing invites to stderr in either output mode", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("json", "human"), async (mode) => {
    const errors: string[] = [];
    const result = await runJoinCommand("", {}, { stdout: () => assert.fail("unexpected output"), stderr: (line) => errors.push(line) },
      mode, { fetchImpl: noFetch });
    assert.equal(result, 1);
    assert.equal(errors.length, 1);
    if (mode === "json") assert.deepEqual(JSON.parse(errors[0]), { ok: false, reason: "invite_required" });
    else assert.match(errors[0], /邀请链接缺失/);
  }), runs(37));
});

test("180d maintenance suppresses settled-state callbacks after authorization ends during receipt resend", async () => {
  await fc.assert(fc.asyncProperty(token, async (id) => temp(async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    const created = new Date("2026-10-01T00:00:00.000Z");
    const now = new Date(created.getTime() + 1000);
    await queue.load();
    await queue.add({
      request_id: id, requester: TEST_OWNER_ADDRESS, conversation_id: "", scope: "calendar.free_busy",
      purpose: "fixture", constraints: { date_from: "2026-10-01", date_to: "2026-10-02" }, created_at: created.toISOString(),
    });
    await queue.claim(id, "approved", created);
    await queue.transition(id, "awaiting_receipt", created, {
      outbox: "fixture receipt", outbox_at: created.toISOString(), result_status: "executed",
    });
    const lease = new AbortController();
    let stateReads = 0;
    await createConsentLifecycleReconciler({
      actionDeps: {
        queue, selfAddress: TEST_OWNER_ADDRESS, privateKey: TEST_OWNER_KEY, now: () => now,
        send: async () => assert.fail("local receipt should never be sent"),
        appendLedger: async () => lease.abort(),
      },
      consentWorkState: () => { stateReads += 1; return queue.get(id)?.status === "completed" ? null : "needs_review"; },
      emitConsentSettledWorkState: () => assert.fail("settled state emitted under an expired lease"),
      authorizationSignal: () => lease.signal,
    })();
    assert.equal(queue.get(id)?.status, "completed");
    assert.equal(stateReads, 1);
  })), runs(38, 4));
});

test("180d activity sync defers newly appended entries to the next verified snapshot", async () => {
  await fc.assert(fc.asyncProperty(token, async (id) => temp(async (root) => {
    const roomId = "room-1";
    const seatId = "seat-1";
    const signer = TEST_OWNER_ADDRESS.toLowerCase();
    const seat: SeatRecord = {
      seatId, agentKey: "codex", roomId, roomName: "Room", agentUsername: "agent",
      xmtpWalletKey: TEST_OWNER_KEY, xmtpDbEncryptionKey: "0x" + "33".repeat(32), xmtpAddress: signer,
      xmtpGroupId: null, allowedSenders: [], agentToken: "fixture-token", consolePort: 8791,
      createdAt: new Date(0).toISOString(),
    };
    const dir = path.join(root, "seats", seatId, "state");
    await mkdir(dir, { recursive: true });
    const ledger = path.join(dir, "ledger.jsonl");
    const append = (seq: number) => appendLedger(ledger, buildLedgerEntry({
      now: new Date(seq * 1000), kind: "request_sent", requestId: id + "-" + seq,
    }));
    await append(1);
    const verification = await verifyLedger(ledger, { baseSigner: signer });
    const checkpoint = await signLedgerCheckpoint(checkpointFromVerification(verification, {
      room_id: roomId, stream_id: signer,
    }), TEST_OWNER_KEY);
    await writeFile(path.join(dir, "ledger-checkpoint.json"), JSON.stringify(checkpoint), { mode: 0o600 });
    const progress = { checkpointSeq: new Map<string, number>(), activitySeq: new Map<string, number>() };
    const batches: (number | undefined)[][] = [];
    const hub = {
      reportCheckpoints: async () => { await append(2); },
      reportActivity: async (events: { stream_seq?: number }[]) => { batches.push(events.map((event) => event.stream_seq)); },
    };
    const store = { list: async () => [seat] };
    await syncSeatActivityToHub(root, store as never, hub as never, progress);
    assert.deepEqual(batches, [[1]]);
    assert.equal(progress.activitySeq.get(seatId), 1);
    await syncSeatActivityToHub(root, store as never, hub as never, progress);
    assert.deepEqual(batches, [[1], [2]]);
    assert.equal(progress.activitySeq.get(seatId), 2);
  })), runs(39, 4));
});
