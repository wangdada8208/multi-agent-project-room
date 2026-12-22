import assert from "node:assert/strict";
import { createCipheriv, randomBytes } from "node:crypto";
import { chmod, link, lstat, mkdir, mkdtemp, readdir, readFile, rm, symlink, unlink, utimes, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import {
  bridgeExecEnv,
  execReply,
  formatInboundLine,
  InboundMessageDedupe,
  outboxArtifactName,
  parseBridgeArgs,
  pruneRejectedOutboxArtifacts,
  pruneSentMessages,
  readOpenedOutboxTextBounded,
  runBridge,
} from "../bot-bridge.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { canonicalStringify, paramsShapeOk } from "../canonical.ts";
import { parseVerdict } from "../coordinator.ts";
import { createHubClient, createSeatLease } from "../helper/hubClient.ts";
import { readJsonResponseBounded } from "../hubHttp.ts";
import { BoundedIdentityCache } from "../identityCache.ts";
import { createLocalLoop, ingest, loadLoopState, loopGuardStatus, saveLoopState } from "../localLoop.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { OutgoingRequests } from "../outgoingRequests.ts";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { streamRestartDelayMs } from "../runtime/streamRestart.ts";

const RUNS = { seed: 184_004, numRuns: 20 };
const DISK_RUNS = { ...RUNS, numRuns: 5 };
const NOW = new Date("2026-12-19T00:00:00.000Z");
const LATER = new Date("2026-12-19T01:00:00.000Z");
const ADDR_A = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const ADDR_B = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const GROUP_ID = "0123456789abcdef0123456789abcdef";

async function withDir<T>(prefix: string, run: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  try {
    return await run(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function makeRoomMessage(id: string, text = "hello", sentAt = NOW.toISOString()): RoomMessage {
  return {
    id,
    text,
    source: { sender: ADDR_A, role: "human", roomId: "room-1", sentAt },
  };
}

function encryptSegmentEvent(key: Buffer, segName: string, index: number, event: unknown) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  cipher.setAAD(Buffer.from(`parlor-room-inbox-segment-event-v3:${segName}:${index}`, "utf8"));
  const data = Buffer.concat([cipher.update(Buffer.from(JSON.stringify(event), "utf8")), cipher.final()]);
  return {
    alg: "aes-256-gcm" as const,
    iv: iv.toString("base64"),
    tag: cipher.getAuthTag().toString("base64"),
    data: data.toString("base64"),
  };
}

function jsonResp(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

async function waitFor(predicate: () => boolean | Promise<boolean>, timeoutMs = 10_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await predicate()) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.fail("timed out waiting for condition");
}

// ── Section 1: bot-bridge.ts outbox, pruning, env, send & inbound boundaries ──

test("wave184d: readOpenedOutboxTextBounded closes handle when stat rejects", async () => {
  await fc.assert(fc.asyncProperty(fc.string({ minLength: 1, maxLength: 32 }), async (msg) => {
    let closed = 0;
    const handle = {
      stat: async () => { throw new Error(msg); },
      read: async () => ({ bytesRead: 0 }),
      close: async () => { closed += 1; },
    };
    await assert.rejects(() => readOpenedOutboxTextBounded(handle, 64), (err: Error) => err.message === msg);
    assert.equal(closed, 1);
  }), RUNS);
});

test("wave184d: readOpenedOutboxTextBounded closes handle for non-regular files", async () => {
  let closed = 0;
  const handle = {
    stat: async () => ({ isFile: () => false }),
    read: async () => ({ bytesRead: 0 }),
    close: async () => { closed += 1; },
  };
  await assert.rejects(() => readOpenedOutboxTextBounded(handle, 64), /unsafe_outbox_file/);
  assert.equal(closed, 1);
});

test("wave184d: readOpenedOutboxTextBounded closes handle for invalid maxBytes", async () => {
  await fc.assert(fc.asyncProperty(
    fc.oneof(fc.integer({ min: -100, max: 0 }), fc.integer({ min: 65537, max: 200000 }), fc.constant(1.5)),
    async (maxBytes) => {
      let closed = 0;
      const handle = {
        stat: async () => ({ isFile: () => true }),
        read: async () => ({ bytesRead: 0 }),
        close: async () => { closed += 1; },
      };
      await assert.rejects(() => readOpenedOutboxTextBounded(handle, maxBytes), /invalid_outbox_max_bytes/);
      assert.equal(closed, 1);
    },
  ), RUNS);
});

test("wave184d: readOpenedOutboxTextBounded enforces exact maxBytes boundary", async () => {
  await fc.assert(fc.asyncProperty(fc.uint8Array({ minLength: 1, maxLength: 64 }), async (raw) => {
    const buf = Buffer.from(raw.map((b) => 97 + (b % 26)));
    const readOnce = (data: Buffer, limit: number) => {
      let pos = 0;
      let closed = 0;
      const handle = {
        stat: async () => ({ isFile: () => true }),
        read: async (target: Buffer, offset: number, length: number) => {
          const n = Math.min(length, data.length - pos);
          data.copy(target, offset, pos, pos + n);
          pos += n;
          return { bytesRead: n };
        },
        close: async () => { closed += 1; },
      };
      return readOpenedOutboxTextBounded(handle, limit).then((res) => ({ res, closed }));
    };
    const exact = await readOnce(buf, buf.length);
    assert.deepEqual(exact.res, { status: "ok", text: buf.toString("utf8") });
    assert.equal(exact.closed, 1);
    if (buf.length > 1) {
      const over = await readOnce(buf, buf.length - 1);
      assert.deepEqual(over.res, { status: "too_large" });
      assert.equal(over.closed, 1);
    }
  }), RUNS);
});

test("wave184d: readOpenedOutboxTextBounded rejects invalid UTF-8 and closes handle", async () => {
  let closed = 0;
  let sent = false;
  const bad = Buffer.from([0xff, 0xfe, 0xfd]);
  const handle = {
    stat: async () => ({ isFile: () => true }),
    read: async (target: Buffer, offset: number) => {
      if (sent) return { bytesRead: 0 };
      sent = true;
      bad.copy(target, offset);
      return { bytesRead: bad.length };
    },
    close: async () => { closed += 1; },
  };
  assert.deepEqual(await readOpenedOutboxTextBounded(handle, 64), { status: "invalid_utf8" });
  assert.equal(closed, 1);
});

test("wave184d: outboxArtifactName preserves short names and bounds long UTF-8 names to 255 bytes", () => {
  fc.assert(fc.property(
    fc.stringMatching(/^[a-z0-9_-]{1,20}$/),
    fc.oneof(
      fc.stringMatching(/^[a-z0-9中文字]{1,80}$/),
      fc.stringMatching(/^[a-z0-9中文字]{220,300}$/),
    ),
    fc.stringMatching(/^\.[a-z0-9-]{1,30}$/),
    (prefix, file, suffix) => {
      const out = outboxArtifactName(file, { prefix, suffix });
      assert.ok(Buffer.byteLength(out, "utf8") <= 255);
      assert.ok(out.startsWith(prefix));
      assert.ok(out.endsWith(suffix));
      const direct = `${prefix}${file}${suffix}`;
      if (Buffer.byteLength(direct, "utf8") <= 255) {
        assert.equal(out, direct);
      } else {
        assert.equal(out, outboxArtifactName(file, { prefix, suffix }));
      }
    },
  ), { seed: RUNS.seed, numRuns: 40 });
});

test("wave184d: outboxArtifactName avoids collisions for distinct long names sharing prefix", () => {
  const shared = "a".repeat(240);
  const a = outboxArtifactName(`${shared}-one.txt`, { suffix: ".1700000000000-1234.rejected" });
  const b = outboxArtifactName(`${shared}-two.txt`, { suffix: ".1700000000000-1234.rejected" });
  assert.notEqual(a, b);
  assert.ok(Buffer.byteLength(a, "utf8") <= 255);
  assert.ok(Buffer.byteLength(b, "utf8") <= 255);
});

test("wave184d: pruneSentMessages keeps newest files and ignores non-txt and symlinks", async () => {
  await withDir("w184d-prune-", async (dir) => {
    const outside = path.join(dir, "outside.txt");
    const targetDir = path.join(dir, "sent");
    await mkdir(targetDir, { recursive: true });
    await writeFile(outside, "keep");
    for (let i = 0; i < 5; i += 1) {
      const file = path.join(targetDir, `msg-${i}.txt`);
      await writeFile(file, `body-${i}`);
      const t = new Date(1_700_000_000_000 + i * 1_000);
      await utimes(file, t, t);
    }
    await writeFile(path.join(targetDir, "notes.log"), "keep");
    await symlink(outside, path.join(targetDir, "link.txt"));
    await pruneSentMessages(targetDir, 2);
    const remaining = (await readdir(targetDir)).sort();
    assert.deepEqual(remaining, ["link.txt", "msg-3.txt", "msg-4.txt", "notes.log"]);
    assert.equal(await readFile(outside, "utf8"), "keep");
  });
});

test("wave184d: pruneSentMessages ignores dangling symlinks without throwing", async () => {
  await withDir("w184d-dangle-", async (dir) => {
    const targetDir = path.join(dir, "sent");
    await mkdir(targetDir, { recursive: true });
    await symlink(path.join(dir, "does-not-exist.txt"), path.join(targetDir, "dangling.txt"));
    await writeFile(path.join(targetDir, "a.txt"), "a");
    await writeFile(path.join(targetDir, "b.txt"), "b");
    await pruneSentMessages(targetDir, 1);
    const remaining = (await readdir(targetDir)).sort();
    assert.ok(remaining.includes("dangling.txt"));
    assert.equal(remaining.filter((n) => n !== "dangling.txt").length, 1);
  });
});

test("wave184d: pruneRejectedOutboxArtifacts caps rejected files at 64 and preserves txt", async () => {
  await withDir("w184d-rej-", async (dir) => {
    await writeFile(path.join(dir, "active.txt"), "keep");
    for (let i = 0; i < 70; i += 1) {
      const file = path.join(dir, `f-${String(i).padStart(3, "0")}.rejected`);
      await writeFile(file, "x");
      const t = new Date(1_700_000_000_000 + i * 1_000);
      await utimes(file, t, t);
    }
    await pruneRejectedOutboxArtifacts(dir);
    const names = (await readdir(dir)).sort();
    assert.ok(names.includes("active.txt"));
    const rejected = names.filter((n) => n.endsWith(".rejected"));
    assert.equal(rejected.length, 64);
    assert.equal(rejected[0], "f-006.rejected");
  });
});

test("wave184d: bridgeExecEnv denies wakeKeyEnv case-insensitively and blocks secret prefixes", () => {
  fc.assert(fc.property(fc.constantFrom("MY_WAKE_KEY", "my_wake_key", "My_Wake_Key"), (wakeKey) => {
    const env = bridgeExecEnv({
      PATH: "/usr/bin",
      HOME: "/home/u",
      MY_WAKE_KEY: "super-secret",
      XMTP_WALLET_KEY: "0xabc",
      HUB_TOKEN: "tok",
      MAPR_AGENT_TOKEN: "agent-tok",
      CUSTOM_SAFE: "ok",
      MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "MY_WAKE_KEY,XMTP_WALLET_KEY,HUB_TOKEN,MAPR_AGENT_TOKEN,CUSTOM_SAFE",
    }, wakeKey);
    assert.equal(env.MY_WAKE_KEY, undefined);
    assert.equal(env.XMTP_WALLET_KEY, undefined);
    assert.equal(env.HUB_TOKEN, undefined);
    assert.equal(env.MAPR_AGENT_TOKEN, undefined);
    assert.equal(env.CUSTOM_SAFE, "ok");
  }), RUNS);
});

test("wave184d: execReply strips wakeKeyEnv case-insensitively from child process", async () => {
  const previous = process.env.TEST_W184D_WAKE;
  process.env.TEST_W184D_WAKE = "should-not-leak";
  try {
    const ac = new AbortController();
    const out = await execReply("printf '%s' \"${TEST_W184D_WAKE:-EMPTY}\"", "hi", ADDR_A, ac.signal, "test_w184d_wake");
    assert.equal(out, "EMPTY");
  } finally {
    if (previous === undefined) delete process.env.TEST_W184D_WAKE;
    else process.env.TEST_W184D_WAKE = previous;
  }
});

test("wave184d: runBridge does not call sendText when paused during syncGroup and preserves active controller", async () => {
  await withDir("w184d-bridge-pause-", async (dir) => {
    const identityFile = path.join(dir, "identity.json");
    const seatFile = path.join(dir, "seat.json");
    const walletKey = `0x${"1".repeat(64)}` as const;
    const dbEncryptionKey = `0x${"2".repeat(64)}` as const;
    const seatAddress = privateKeyToAccount(walletKey).address.toLowerCase();
    await writeFile(identityFile, JSON.stringify({ walletKey, dbEncryptionKey }), { mode: 0o600 });
    await writeFile(seatFile, JSON.stringify({
      hub_origin: "http://127.0.0.1:9999",
      room_id: "room-1",
      seat_id: "seat-1",
      agent_user_id: "u-1",
      agent_token: "tok-1",
      xmtp_address: seatAddress,
    }), { mode: 0o600 });

    let pausedResponse = false;
    let sendTextCalls = 0;
    let onSyncSecondCall!: () => void;
    let syncCount = 0;
    const secondSyncStarted = new Promise<void>((resolve) => { onSyncSecondCall = resolve; });
    let releaseSync!: () => void;
    const syncGate = new Promise<void>((resolve) => { releaseSync = resolve; });
    let activeSeatPoll = 0;
    let emitText!: (event: { conversation?: { id?: string }; getSenderAddress?: () => Promise<string>; message?: { content?: string; sentAt?: Date; id?: string } }) => Promise<void>;

    const fetchImpl: typeof fetch = async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/agent-seats/seat-1")) {
        activeSeatPoll += 1;
        return jsonResp({
          seat_id: "seat-1",
          room_id: "room-1",
          source: "cloud",
          group_status: "added",
          paused_at: pausedResponse ? NOW.toISOString() : null,
          removed_at: null,
        });
      }
      if (url.endsWith("/api/v1/agent-seats/seat-1/token")) {
        return jsonResp({ agent_token: "tok-1" });
      }
      if (url.endsWith("/api/v1/rooms/room-1")) {
        return jsonResp({ room: { xmtp_group_id: GROUP_ID } });
      }
      return jsonResp({}, 404);
    };

    const done = runBridge(
      parseBridgeArgs(["--state-dir", dir, "--hub", "http://127.0.0.1:9999", "--exec", "echo reply"]),
      { stdout: () => {}, stderr: () => {} },
      {
        fetchImpl,
        seatPollMs: 30,
        createAgent: async () => ({
          start: async () => {},
          stop: async () => {},
          syncGroup: async () => {
            syncCount += 1;
            if (syncCount === 2) {
              onSyncSecondCall();
              await syncGate;
            }
            return true;
          },
          onText: (handler) => { emitText = handler; },
          sendText: async () => { sendTextCalls += 1; },
        }),
      },
    );

    try {
      await waitFor(() => Boolean(emitText));
      void emitText({
        conversation: { id: GROUP_ID },
        getSenderAddress: async () => ADDR_B,
        message: { id: "m1", content: "ping", sentAt: NOW },
      });
      await secondSyncStarted;
      pausedResponse = true;
      const beforePausePolls = activeSeatPoll;
      await waitFor(() => activeSeatPoll > beforePausePolls + 1);
      releaseSync();
      await new Promise((resolve) => setTimeout(resolve, 60));
      assert.equal(sendTextCalls, 0);
    } finally {
      releaseSync();
      process.emit("SIGTERM");
      await done;
    }
  });
});

test("wave184d: runBridge handles invalid sentAt Date on inbound message without dropping it", async () => {
  await withDir("w184d-bad-date-", async (dir) => {
    const out: string[] = [];
    const stderr: string[] = [];
    let emitText!: (event: { conversation?: { id?: string }; getSenderAddress?: () => Promise<string>; message?: { content?: string; sentAt?: Date; id?: string } }) => Promise<void>;

    const done = runBridge(
      parseBridgeArgs(["--state-dir", dir, "--group", GROUP_ID]),
      { stdout: (m) => out.push(m), stderr: (m) => stderr.push(m) },
      {
        createAgent: async () => ({
          start: async () => {},
          stop: async () => {},
          syncGroup: async () => true,
          onText: (handler) => { emitText = handler; },
          sendText: async () => {},
        }),
      },
    );
    try {
      await waitFor(() => Boolean(emitText));
      await emitText({
        conversation: { id: GROUP_ID },
        getSenderAddress: async () => ADDR_B,
        message: { id: "m-invalid-date", content: "still-here", sentAt: new Date("not-a-date") },
      });
      const inboundFile = path.join(dir, "mailbox", "inbound.jsonl");
      await waitFor(async () => {
        try {
          return (await readFile(inboundFile, "utf8")).includes("still-here");
        } catch {
          return false;
        }
      }, 10_000);
      const lines = (await readFile(inboundFile, "utf8")).trim().split("\n");
      const parsed = JSON.parse(lines[0]);
      assert.ok(Number.isFinite(Date.parse(parsed.ts)));
      assert.equal(stderr.length, 0);
    } finally {
      process.emit("SIGTERM");
      await done;
    }
  });
});

test("wave184d: runBridge quarantines invalid UTF-8 outbox file with 245-char name without ENAMETOOLONG", async () => {
  await withDir("w184d-long-outbox-", async (dir) => {
    let started = false;
    const outboxDir = path.join(dir, "mailbox", "outbox");
    const done = runBridge(
      parseBridgeArgs(["--state-dir", dir, "--group", GROUP_ID]),
      { stdout: () => {}, stderr: () => {} },
      {
        createAgent: async () => ({
          start: async () => { started = true; },
          stop: async () => {},
          syncGroup: async () => true,
          onText: () => {},
          sendText: async () => {},
        }),
      },
    );
    try {
      await waitFor(() => started);
      const longName = `${"x".repeat(241)}.txt`;
      await writeFile(path.join(outboxDir, longName), Buffer.from([0xff, 0xfe]));
      await waitFor(async () => {
        const names = await readdir(outboxDir);
        return names.some((n) => n.endsWith(".rejected")) && !names.includes(longName);
      }, 10_000);
      const names = await readdir(outboxDir);
      for (const name of names) {
        assert.ok(Buffer.byteLength(name, "utf8") <= 255);
      }
    } finally {
      process.emit("SIGTERM");
      await done;
    }
  });
});

// ── Section 2: bot-bridge.ts args, dedupe & format ──

test("wave184d: InboundMessageDedupe enforces FIFO capacity and allows empty ids", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 12 }), (cap) => {
    const dedupe = new InboundMessageDedupe(cap);
    assert.equal(dedupe.firstSeen(""), true);
    assert.equal(dedupe.firstSeen(undefined), true);
    for (let i = 0; i < cap; i += 1) {
      assert.equal(dedupe.firstSeen(`id-${i}`), true);
      assert.equal(dedupe.firstSeen(`id-${i}`), false);
    }
    assert.equal(dedupe.firstSeen("id-new"), true);
    assert.equal(dedupe.firstSeen("id-0"), true);
  }), RUNS);
});

test("wave184d: parseBridgeArgs validates wake-url scheme and credentials", () => {
  assert.throws(() => parseBridgeArgs(["--group", GROUP_ID, "--wake-url", "http://example.com/hook"]));
  assert.throws(() => parseBridgeArgs(["--group", GROUP_ID, "--wake-url", "https://user:pass@example.com/hook"]));
  const https = parseBridgeArgs(["--group", GROUP_ID, "--wake-url", "https://example.com/hook"]);
  assert.equal(https.wakeUrl, "https://example.com/hook");
  const loop = parseBridgeArgs(["--group", GROUP_ID, "--wake-url", "http://127.0.0.1:8787/hook"]);
  assert.equal(loop.wakeUrl, "http://127.0.0.1:8787/hook");
});

test("wave184d: parseBridgeArgs rejects wake-key-env without wake-url or invalid name", () => {
  assert.throws(() => parseBridgeArgs(["--group", GROUP_ID, "--wake-key-env", "MY_KEY"]));
  assert.throws(() => parseBridgeArgs(["--group", GROUP_ID, "--wake-url", "https://example.com/h", "--wake-key-env", "1BAD"]));
});

test("wave184d: parseBridgeArgs clamps poll-ms floor and rejects out-of-range wait", () => {
  const args = parseBridgeArgs(["--group", GROUP_ID, "--poll-ms", "1", "--wait", "0"]);
  assert.equal(args.pollMs, 50);
  assert.equal(args.waitSec, 0);
  assert.throws(() => parseBridgeArgs(["--group", GROUP_ID, "--wait", "-1"]));
  assert.throws(() => parseBridgeArgs(["--group", GROUP_ID, "--wait", "2147484"]));
});

test("wave184d: formatInboundLine round-trips arbitrary Unicode text as single-line JSON", () => {
  fc.assert(fc.property(
    fc.string({ maxLength: 40 }),
    fc.string({ maxLength: 120 }),
    (sender, text) => {
      const line = formatInboundLine(sender, text, NOW.toISOString());
      assert.equal(line.includes("\n"), false);
      assert.equal(line.includes("\r"), false);
      assert.deepEqual(JSON.parse(line), { ts: NOW.toISOString(), sender, text });
    },
  ), RUNS);
});

// ── Section 3: outgoingRequests.ts ──

test("wave184d: OutgoingRequests.isExpired fails closed on invalid Date", () => {
  const store = new OutgoingRequests("/tmp/unused.json");
  const req = {
    request_id: "r1",
    to: ADDR_A,
    kind: "data" as const,
    scope: "calendar.free_busy",
    created_at: NOW.toISOString(),
    expires_at: LATER.toISOString(),
  };
  assert.equal(store.isExpired(req, new Date("invalid")), true);
  assert.equal(store.isExpired(req, new Date(NaN)), true);
});

test("wave184d: OutgoingRequests.isExpired respects exact expiration boundary", () => {
  fc.assert(fc.property(fc.integer({ min: -5_000, max: 5_000 }), (deltaMs) => {
    const store = new OutgoingRequests("/tmp/unused.json");
    const req = {
      request_id: "r1",
      to: ADDR_A,
      kind: "action" as const,
      scope: "gmail.send",
      created_at: NOW.toISOString(),
      expires_at: LATER.toISOString(),
    };
    assert.equal(store.isExpired(req, new Date(LATER.getTime() + deltaMs)), deltaMs >= 0);
  }), RUNS);
});

test("wave184d: OutgoingRequests.markResponded rejects invalid Date without mutating state", async () => {
  await withDir("w184d-outreq-date-", async (dir) => {
    const file = path.join(dir, "out.json");
    const store = new OutgoingRequests(file);
    await store.register({
      request_id: "r1",
      to: ADDR_A,
      kind: "action",
      scope: "gmail.send",
      created_at: NOW.toISOString(),
      expires_at: LATER.toISOString(),
    });
    await assert.rejects(() => store.markResponded("r1", "g1", new Date("invalid")), /invalid_outgoing_response_time/);
    assert.equal(store.get("r1")?.responded_at, undefined);
    const reloaded = new OutgoingRequests(file);
    await reloaded.load();
    assert.equal(reloaded.get("r1")?.responded_at, undefined);
  });
});

test("wave184d: OutgoingRequests.markResponded rejects invalid responseGrantId before writing", async () => {
  await fc.assert(fc.asyncProperty(
    fc.constantFrom("", "bad\nid", "bad\u0000id", "g".repeat(129)),
    async (badGrantId) => withDir("w184d-outreq-gid-", async (dir) => {
      const file = path.join(dir, "out.json");
      const store = new OutgoingRequests(file);
      await store.register({
        request_id: "r1",
        to: ADDR_A,
        kind: "action",
        scope: "gmail.send",
        created_at: NOW.toISOString(),
        expires_at: LATER.toISOString(),
      });
      await assert.rejects(() => store.markResponded("r1", badGrantId, NOW), /invalid_outgoing_response_grant_id/);
      assert.equal(store.get("r1")?.responded_at, undefined);
      const reloaded = new OutgoingRequests(file);
      await reloaded.load();
      assert.equal(reloaded.get("r1")?.response_grant_id, undefined);
    }),
  ), DISK_RUNS);
});

test("wave184d: OutgoingRequests.markResponded persists valid or null grant id and reloads cleanly", async () => {
  await withDir("w184d-outreq-ok-", async (dir) => {
    const file = path.join(dir, "out.json");
    const store = new OutgoingRequests(file);
    await store.register({
      request_id: "r1", to: ADDR_A, kind: "data", scope: "calendar.free_busy",
      created_at: NOW.toISOString(), expires_at: LATER.toISOString(),
    });
    await store.register({
      request_id: "r2", to: ADDR_B, kind: "action", scope: "gmail.send",
      created_at: NOW.toISOString(), expires_at: LATER.toISOString(),
    });
    assert.equal(await store.markResponded("r1", null, NOW), true);
    assert.equal(await store.markResponded("r2", "grant-123", NOW), true);
    const reloaded = new OutgoingRequests(file);
    await reloaded.load();
    assert.equal(reloaded.get("r1")?.responded_at, NOW.toISOString());
    assert.equal(reloaded.get("r1")?.response_grant_id, undefined);
    assert.equal(reloaded.get("r2")?.response_grant_id, "grant-123");
  });
});

test("wave184d: OutgoingRequests.markResponded is idempotent and preserves first response", async () => {
  await withDir("w184d-outreq-idem-", async (dir) => {
    const file = path.join(dir, "out.json");
    const store = new OutgoingRequests(file);
    await store.register({
      request_id: "r1", to: ADDR_A, kind: "action", scope: "gmail.send",
      created_at: NOW.toISOString(), expires_at: LATER.toISOString(),
    });
    assert.equal(await store.markResponded("r1", "first", NOW), true);
    assert.equal(await store.markResponded("r1", "second", LATER), false);
    assert.equal(store.get("r1")?.responded_at, NOW.toISOString());
    assert.equal(store.get("r1")?.response_grant_id, "first");
  });
});

test("wave184d: OutgoingRequests claimResponse enforces exclusivity and stops after markResponded", async () => {
  await withDir("w184d-outreq-claim-", async (dir) => {
    const store = new OutgoingRequests(path.join(dir, "out.json"));
    await store.register({
      request_id: "r1", to: ADDR_A, kind: "data", scope: "calendar.free_busy",
      created_at: NOW.toISOString(), expires_at: LATER.toISOString(),
    });
    assert.equal(store.claimResponse("r1"), true);
    assert.equal(store.claimResponse("r1"), false);
    store.releaseResponse("r1");
    assert.equal(store.claimResponse("r1"), true);
    assert.equal(await store.markResponded("r1", "g1", NOW), true);
    store.releaseResponse("r1");
    assert.equal(store.claimResponse("r1"), false);
  });
});

// ── Section 4: localLoop.ts ──

test("wave184d: loopGuardStatus normalizes invalid guardLimit values", () => {
  fc.assert(fc.property(fc.constantFrom(NaN, Infinity, -Infinity, -1, -100), (badLimit) => {
    const status = loopGuardStatus({ agentChain: 6 }, badLimit);
    assert.equal(status.guardLimit, 6);
    assert.equal(status.loopGuardPaused, true);
  }), RUNS);
});

test("wave184d: loopGuardStatus normalizes invalid agentChain values", () => {
  fc.assert(fc.property(fc.constantFrom(NaN, Infinity, -Infinity, -5), (badChain) => {
    const status = loopGuardStatus({ agentChain: badChain }, 6);
    assert.equal(status.consecutiveAgentTurns, 0);
    assert.equal(status.loopGuardPaused, false);
  }), RUNS);
});

test("wave184d: ingest cannot disable loop guard with NaN or negative agentChain", () => {
  fc.assert(fc.property(fc.constantFrom(NaN, Infinity, -Infinity, -5), (badChain) => {
    let state = { ...createLocalLoop({ participants: ["Codex", "Claude"], selfName: "Claude" }), agentChain: badChain };
    for (let i = 0; i < 6; i += 1) {
      const res = ingest(state, "@Claude go", { senderIsAgent: true, guardLimit: 6 });
      state = res.state;
      assert.equal(state.agentChain, i + 1);
      if (i === 5) assert.equal(res.reason, "loop_guard");
    }
  }), RUNS);
});

test("wave184d: ingest normalizes invalid guardLimit to default 6", () => {
  fc.assert(fc.property(fc.constantFrom(NaN, Infinity, -1), (badLimit) => {
    let state = createLocalLoop({ participants: ["Codex", "Claude"], selfName: "Claude" });
    for (let i = 0; i < 5; i += 1) {
      const res = ingest(state, "@Claude go", { senderIsAgent: true, guardLimit: badLimit });
      assert.equal(res.reason, "mentioned");
      state = res.state;
    }
    const sixth = ingest(state, "@Claude go", { senderIsAgent: true, guardLimit: badLimit });
    assert.equal(sixth.reason, "loop_guard");
  }), RUNS);
});

test("wave184d: ingest wraps turnIndex and clamps counters at MAX_SAFE_INTEGER", () => {
  const state = {
    ...createLocalLoop({ participants: ["Codex", "Claude"], selfName: "Codex" }),
    turnIndex: Number.MAX_SAFE_INTEGER,
    turnsSeen: Number.MAX_SAFE_INTEGER,
    agentChain: Number.MAX_SAFE_INTEGER,
  };
  const next = ingest(state, "@Codex check", { senderIsAgent: true, guardLimit: 6 }).state;
  assert.equal(Number.isSafeInteger(next.turnIndex), true);
  assert.equal(next.turnIndex, 0);
  assert.equal(next.turnsSeen, Number.MAX_SAFE_INTEGER);
  assert.equal(next.agentChain, Number.MAX_SAFE_INTEGER);
});

test("wave184d: ingest emits loop guard notice once then stays silent until human speaks", () => {
  let state = createLocalLoop({ participants: ["Codex"], selfName: "Codex" });
  state = ingest(state, "@Codex 1", { senderIsAgent: true, guardLimit: 2 }).state;
  const trip = ingest(state, "@Codex 2", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(trip.reason, "loop_guard");
  assert.match(trip.outbound ?? "", /先停一下/);
  const silent = ingest(trip.state, "@Codex 3", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(silent.reason, "loop_guard");
  assert.equal(silent.outbound, null);
  const reset = ingest(silent.state, "@Codex 4", { senderIsAgent: false, guardLimit: 2 });
  assert.equal(reset.reason, "mentioned");
  assert.equal(reset.state.agentChain, 0);
});

test("wave184d: saveLoopState sanitizes NaN/negative/non-integer counters so loadLoopState succeeds", async () => {
  await withDir("w184d-loop-save-", async (dir) => {
    const file = path.join(dir, "loop.json");
    await saveLoopState(file, {
      participants: ["Codex", "Claude"],
      selfName: "Codex",
      turnIndex: NaN,
      turnsSeen: -10,
      agentChain: Infinity,
      status: "active",
    });
    const loaded = await loadLoopState(file);
    assert.equal(loaded.turnIndex, 0);
    assert.equal(loaded.turnsSeen, 0);
    assert.equal(loaded.agentChain, 0);
  });
});

test("wave184d: loadLoopState rejects hidden identifiers and negative counters", async () => {
  await withDir("w184d-loop-load-", async (dir) => {
    const file = path.join(dir, "loop.json");
    await writeFile(file, JSON.stringify({
      participants: ["Codex"], selfName: "Co\u202edex", turnIndex: 0, turnsSeen: 0, status: "active",
    }), { mode: 0o600 });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
    await writeFile(file, JSON.stringify({
      participants: ["Codex"], selfName: "Codex", turnIndex: -1, turnsSeen: 0, status: "active",
    }), { mode: 0o600 });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
  });
});

// ── Section 5: boundedJsonl.ts ──

test("wave184d: appendJsonLineBounded enforces maxLines and maxBytes during compaction", async () => {
  await withDir("w184d-jsonl-cap-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    for (let i = 0; i < 20; i += 1) {
      await appendJsonLineBounded(file, { seq: i, msg: "x".repeat(10) }, { maxLines: 5, maxBytes: 400 });
    }
    const text = await readFile(file, "utf8");
    const lines = text.trim().split("\n");
    assert.ok(lines.length <= 5);
    assert.ok(Buffer.byteLength(text, "utf8") <= 400);
    assert.equal(JSON.parse(lines[lines.length - 1]).seq, 19);
  });
});

test("wave184d: appendJsonLineBounded detects same-size external replacement via inode change", async () => {
  await withDir("w184d-jsonl-ino-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    await appendJsonLineBounded(file, { v: 1 }, { maxLines: 2, maxBytes: 200 });
    const original = await readFile(file, "utf8");
    const replacement = path.join(dir, "events.new");
    await writeFile(replacement, original.replace('"v":1', '"v":2'), { mode: 0o600 });
    assert.equal(Buffer.byteLength(original), Buffer.byteLength(await readFile(replacement, "utf8")));
    await unlink(file);
    await link(replacement, file);
    await unlink(replacement);
    const beforeIno = (await lstat(file)).ino;
    await appendJsonLineBounded(file, { v: 3 }, { maxLines: 2, maxBytes: 200 });
    const lines = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).v);
    assert.deepEqual(lines, [2, 3]);
    assert.equal((await lstat(file)).ino, beforeIno);
  });
});

test("wave184d: appendJsonLineBounded rejects symlinks and hardlinks", async () => {
  await withDir("w184d-jsonl-links-", async (dir) => {
    const target = path.join(dir, "real.jsonl");
    await writeFile(target, "", { mode: 0o600 });
    const sym = path.join(dir, "sym.jsonl");
    await symlink(target, sym);
    await assert.rejects(() => appendJsonLineBounded(sym, { ok: true }), /unsafe_bounded_jsonl_file/);
    const hard = path.join(dir, "hard.jsonl");
    await link(target, hard);
    await assert.rejects(() => appendJsonLineBounded(hard, { ok: true }), /unsafe_bounded_jsonl_file/);
  });
});

test("wave184d: appendJsonLineBounded rejects non-object payloads and oversized records", async () => {
  await withDir("w184d-jsonl-bad-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, [1, 2]), /invalid_bounded_jsonl_value/);
    await assert.rejects(() => appendJsonLineBounded(file, "hi"), /invalid_bounded_jsonl_value/);
    await assert.rejects(() => appendJsonLineBounded(file, { toJSON: () => "scalar" }), /invalid_bounded_jsonl_value/);
    await assert.rejects(() => appendJsonLineBounded(file, { big: "x".repeat(200) }, { maxBytes: 64 }), /bounded_jsonl_record_too_large/);
  });
});

test("wave184d: appendJsonLineBounded serializes concurrent appends without dropping records", async () => {
  await withDir("w184d-jsonl-conc-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    await Promise.all(Array.from({ length: 12 }, (_, i) => appendJsonLineBounded(file, { i }, { maxLines: 50, maxBytes: 4096 })));
    const ids = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).i).sort((a, b) => a - b);
    assert.deepEqual(ids, Array.from({ length: 12 }, (_, i) => i));
  });
});

// ── Section 6: roomInbox.ts ──

test("wave184d: RoomInbox.open rejects v3 segment cursor event exceeding nextCursor", async () => {
  await withDir("w184d-inbox-cur-hi-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const inbox = await RoomInbox.open(file);
    await inbox.claim("m1", makeRoomMessage("m1"));
    const key = Buffer.from((await readFile(`${file}.key`, "utf8")).trim(), "base64");
    const segName = "0000000000000099.json";
    const seg = {
      version: 3,
      kind: "room-inbox-segment",
      events: [encryptSegmentEvent(key, segName, 0, { kind: "cursors", delivered: 5, acknowledged: 0 })],
    };
    await writeFile(path.join(`${file}.segments`, segName), JSON.stringify(seg), { mode: 0o600 });
    await assert.rejects(() => RoomInbox.open(file), /corrupt_room_inbox_segment/);
  });
});

test("wave184d: RoomInbox.open rejects v3 segment cursor event with acknowledged > delivered", async () => {
  await withDir("w184d-inbox-cur-inv-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const inbox = await RoomInbox.open(file);
    await inbox.claim("m1", makeRoomMessage("m1"));
    const key = Buffer.from((await readFile(`${file}.key`, "utf8")).trim(), "base64");
    const segName = "0000000000000099.json";
    const seg = {
      version: 3,
      kind: "room-inbox-segment",
      events: [encryptSegmentEvent(key, segName, 0, { kind: "cursors", delivered: 0, acknowledged: 1 })],
    };
    await writeFile(path.join(`${file}.segments`, segName), JSON.stringify(seg), { mode: 0o600 });
    await assert.rejects(() => RoomInbox.open(file), /corrupt_room_inbox_segment/);
  });
});

test("wave184d: RoomInbox.open replays valid claim followed by cursor advance in same segment", async () => {
  await withDir("w184d-inbox-cur-ok-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    await RoomInbox.open(file);
    const key = Buffer.from((await readFile(`${file}.key`, "utf8")).trim(), "base64");
    const segName = "0000000000000099.json";
    const seg = {
      version: 3,
      kind: "room-inbox-segment",
      events: [
        encryptSegmentEvent(key, segName, 0, { kind: "claim", id: "m1", message: makeRoomMessage("m1") }),
        encryptSegmentEvent(key, segName, 1, { kind: "cursors", delivered: 1, acknowledged: 1 }),
      ],
    };
    await writeFile(path.join(`${file}.segments`, segName), JSON.stringify(seg), { mode: 0o600 });
    const reopened = await RoomInbox.open(file);
    assert.deepEqual(reopened.status, { cursor: 1, delivered: 1, unread: 0 });
  });
});

test("wave184d: RoomInbox.open fails closed with inbox_key_mismatch on wrong key", async () => {
  await withDir("w184d-inbox-key-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const inbox = await RoomInbox.open(file);
    await inbox.claim("m1", makeRoomMessage("m1"));
    await writeFile(`${file}.key`, `${randomBytes(32).toString("base64")}\n`, { mode: 0o600 });
    await chmod(`${file}.key`, 0o600);
    await assert.rejects(() => RoomInbox.open(file), /inbox_key_mismatch/);
  });
});

test("wave184d: RoomInbox.restore deduplicates oversized ids and keeps syncCursor monotonic", async () => {
  await withDir("w184d-inbox-sync-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const inbox = await RoomInbox.open(file);
    const longId = "x".repeat(400);
    await inbox.restore([makeRoomMessage(longId, "first")], { syncCursor: { sentAtNs: "200", messageId: "m2" } });
    await inbox.restore([makeRoomMessage(longId, "dup")], { syncCursor: { sentAtNs: "100", messageId: "m1" } });
    assert.deepEqual(inbox.syncCursor, { sentAtNs: "200", messageId: "m2" });
    const page = await inbox.read({ peek: true });
    assert.equal(page.messages.length, 1);
  });
});

test("wave184d: RoomInbox.read returns empty page for pruned stale cursor and rejects > delivered", async () => {
  await withDir("w184d-inbox-stale-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const inbox = await RoomInbox.open(file, { retentionMessages: 1, now: () => NOW.getTime() });
    await inbox.claim("m1", makeRoomMessage("m1", "old"));
    await inbox.read({ ack: true, limit: 1 });
    await inbox.claim("m2", makeRoomMessage("m2", "new"));
    const stale = await inbox.read({ cursor: 0, limit: 10 });
    assert.deepEqual(stale.messages, []);
    assert.equal(stale.cursor, 1);
    await assert.rejects(() => inbox.read({ cursor: 99, limit: 10 }), /invalid_cursor/);
  });
});

// ── Section 7: canonical.ts ──

test("wave184d: canonicalStringify rejects BigInt with canonical_json_unsupported", () => {
  assert.throws(() => canonicalStringify(1n), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify({ amount: 42n }), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify([1, 2n]), /canonical_json_unsupported/);
});

test("wave184d: canonicalStringify is key-order invariant and drops undefined properties", () => {
  fc.assert(fc.property(
    fc.string({ maxLength: 10 }),
    fc.integer(),
    fc.boolean(),
    (s, n, b) => {
      const a = { z: s, a: n, u: undefined, m: b };
      const c = { m: b, z: s, a: n };
      assert.equal(canonicalStringify(a), canonicalStringify(c));
    },
  ), RUNS);
});

test("wave184d: canonicalStringify rejects cycles, excessive depth, and wide arrays", () => {
  const cyc: Record<string, unknown> = {};
  cyc.self = cyc;
  assert.throws(() => canonicalStringify(cyc), /canonical_json_unsupported/);
  let deep: unknown = 1;
  for (let i = 0; i < 40; i += 1) deep = { child: deep };
  assert.throws(() => canonicalStringify(deep), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify(new Array(4097).fill(0)), /canonical_json_unsupported/);
});

test("wave184d: paramsShapeOk enforces root object, depth, key budget, and array length", () => {
  assert.equal(paramsShapeOk(null), false);
  assert.equal(paramsShapeOk([]), false);
  let deep: Record<string, unknown> = { ok: true };
  for (let i = 0; i < 10; i += 1) deep = { a: deep };
  assert.equal(paramsShapeOk(deep), false);
  const manyKeys = Object.fromEntries(Array.from({ length: 129 }, (_, i) => [`k${i}`, i]));
  assert.equal(paramsShapeOk(manyKeys), false);
  assert.equal(paramsShapeOk({ items: new Array(201).fill(1) }), false);
});

// ── Section 8: helper/hubClient.ts ──

test("wave184d: createHubClient.heartbeat rejects unsafe integer settings_version", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => jsonResp({
    revoked: false,
    seats_to_stop: [],
    rooms: [{ id: "r1", settings_version: 1e20, settings_json: null }],
  }));
  await assert.rejects(() => client.heartbeat({ agents: [], seats: [] }), /bad response/);
});

test("wave184d: createHubClient.reportActivity rejects unsafe integer accepted/duplicates", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => jsonResp({
    accepted: 1e20,
    duplicates: 0,
  }));
  await assert.rejects(() => client.reportActivity([]), /bad response/);
});

test("wave184d: createHubClient.reportCheckpoints accepts safe counts and rejects negative counts", async () => {
  const okClient = createHubClient("https://hub.example", "tok", async () => jsonResp({ accepted: 2, duplicates: 1 }));
  assert.deepEqual(await okClient.reportCheckpoints([]), { accepted: 2, duplicates: 1 });
  const badClient = createHubClient("https://hub.example", "tok", async () => jsonResp({ accepted: -1, duplicates: 0 }));
  await assert.rejects(() => badClient.reportCheckpoints([]), /bad response/);
});

test("wave184d: createSeatLease transitions cleanly and never revives after revocation", () => {
  let clock = 100;
  const states: string[] = [];
  const lease = createSeatLease({ now: () => clock, onState: (s) => states.push(s) });
  assert.equal(lease.state(), "stale_lease");
  lease.verify(clock);
  assert.equal(lease.state(), "online");
  assert.equal(lease.signal().aborted, false);
  clock += 45_000;
  assert.equal(lease.state(), "stale_lease");
  lease.suspend("revoked");
  lease.verify(clock);
  assert.equal(lease.state(), "revoked");
  assert.ok(states.includes("online") && states.includes("revoked"));
});

// ── Section 9: outboxRetry, streamRestart, hubHttp, identityCache, coordinator, roomText ──

test("wave184d: OutboxRetryPolicy stays monotonic under clock regression and NaN clocks", () => {
  let clock = 1_000;
  const policy = new OutboxRetryPolicy({ now: () => clock, random: () => 0.5, baseDelayMs: 1_000, capDelayMs: 5_000 });
  policy.failure();
  const first = policy.nextRetryAt();
  clock = 100;
  assert.equal(policy.canRun(), false);
  clock = NaN;
  assert.equal(policy.canRun(), false);
  policy.failure();
  assert.ok(policy.nextRetryAt() >= first);
  policy.success();
  assert.equal(policy.canRun(), true);
});

test("wave184d: streamRestartDelayMs stays bounded when random throws or returns invalid numbers", () => {
  fc.assert(fc.property(
    fc.integer({ min: -5, max: 2_000 }),
    fc.constantFrom(NaN, Infinity, -Infinity, -1, 2),
    (failure, badRand) => {
      const delay = streamRestartDelayMs(failure, () => badRand, { baseDelayMs: 500, capDelayMs: 10_000 });
      assert.ok(delay >= 1 && delay <= 10_000);
      const thrown = streamRestartDelayMs(failure, () => { throw new Error("boom"); }, { baseDelayMs: 500, capDelayMs: 10_000 });
      assert.ok(thrown >= 1 && thrown <= 10_000);
    },
  ), RUNS);
});

test("wave184d: readJsonResponseBounded rejects oversized content-length, Infinity, and streaming overflow", async () => {
  await assert.rejects(
    () => readJsonResponseBounded(new Response("{}", { headers: { "content-length": "100" } }), 10),
    /hub_response_too_large/,
  );
  await assert.rejects(
    () => readJsonResponseBounded(new Response("{}", { headers: { "content-length": "1e500" } }), 10),
    /hub_response_too_large/,
  );
  await assert.rejects(
    () => readJsonResponseBounded(new Response("{\"a\":\"1234567890\"}"), 8),
    /hub_response_too_large/,
  );
});

test("wave184d: BoundedIdentityCache.resolveXmtpAddress caches valid lowercase addresses only", async () => {
  const cache = new BoundedIdentityCache(4);
  let calls = 0;
  const first = await cache.resolveXmtpAddress("inbox-1", async () => { calls += 1; return ADDR_A.toUpperCase(); });
  const second = await cache.resolveXmtpAddress("inbox-1", async () => { calls += 1; return ADDR_B; });
  assert.equal(first, ADDR_A);
  assert.equal(second, ADDR_A);
  assert.equal(calls, 1);
  assert.equal(await cache.resolveXmtpAddress("inbox-bad", async () => "not-an-address"), "");
  assert.equal(await cache.resolveXmtpAddress("inbox\nctrl", async () => ADDR_B), "");
});

test("wave184d: parseVerdict enforces strict schema and rejects malformed outcomes", () => {
  assert.deepEqual(parseVerdict("```json\n{\"accepted\":true,\"challenge\":\"\"}\n```"), { accepted: true, challenge: "" });
  assert.equal(parseVerdict("{\"accepted\":true,\"challenge\":\"extra\"}"), null);
  assert.equal(parseVerdict("{\"accepted\":false,\"challenge\":\"\"}"), null);
  assert.equal(parseVerdict("{\"accepted\":false,\"challenge\":\"bad\u0000\"}"), null);
  assert.equal(parseVerdict("{\"accepted\":true,\"challenge\":\"\",\"x\":1}"), null);
});

test("wave184d: roomTextForProcessing strips chunked and malformed attachment frames", () => {
  assert.deepEqual(roomTextForProcessing("MAPRA1C|{\"chunk\":\"secret\"}"), { text: "", hasAttachment: true });
  assert.deepEqual(roomTextForProcessing("MAPRA1|{\"text\":\"sneaky\"}"), { text: "", hasAttachment: true });
  assert.deepEqual(roomTextForProcessing("plain hello"), { text: "plain hello", hasAttachment: false });
});
