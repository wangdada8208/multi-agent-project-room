import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chmod, mkdir, mkdtemp, readdir, readFile, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { privateKeyToAccount } from "viem/accounts";
import { persistCrashRecoveryReceipts, resendPendingReceipts, type ConsentActionDeps } from "./consentActions.ts";
import { ConsentQueue } from "./consentQueue.ts";
import { decodeEnvelope, type ActionResultEnvelope } from "./envelope.ts";
import { createReplyEngine, engineConfigFromEnv, engineToComplete, type ReplyEngine } from "./engines/index.ts";
import { hashPayload } from "./grant.ts";
import type { Connector } from "./connectors/types.ts";
import type { LedgerEntry } from "./ledger.ts";
import { decideReply } from "./turnPolicy.ts";

const SEATS = ["SeatA", "SeatB"] as const;
type SeatName = (typeof SEATS)[number];

async function writeControlledCli(dir: string): Promise<string> {
  const file = path.join(dir, "controlled-claude.cjs");
  await writeFile(file, `#!/usr/bin/env node
const fs = require("node:fs");
const path = require("node:path");
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => { input += chunk; });
process.stdin.on("end", () => {
  const match = input.match(/^seat=([^;]+);room=([^;]+);delay=(\\d+);token=([^;]+);dir=(.*)$/);
  if (!match) {
    process.stdout.write(JSON.stringify({ is_error: true, result: "bad controlled prompt" }));
    process.exit(2);
  }
  const [, seat, room, delayRaw, token, dir] = match;
  const safe = token.replace(/[^a-zA-Z0-9_-]/g, "");
  fs.writeFileSync(path.join(dir, safe + ".start.json"), JSON.stringify({
    pid: process.pid,
    seat,
    room,
    startedAt: Date.now(),
  }));
  setTimeout(() => {
    fs.writeFileSync(path.join(dir, safe + ".end.json"), JSON.stringify({
      pid: process.pid,
      seat,
      room,
      endedAt: Date.now(),
    }));
    process.stdout.write(JSON.stringify({ result: seat + "@" + room + ":" + safe }));
  }, Number(delayRaw));
});
`, "utf8");
  await chmod(file, 0o755);
  return file;
}

async function makeEngine(root: string, seat: SeatName, binaryPath: string): Promise<ReplyEngine> {
  const sandboxDir = path.join(root, `sandbox-${seat}`);
  await mkdir(sandboxDir, { recursive: true });
  const config = engineConfigFromEnv({
    MEMBER_AGENT_KIND: "claude-code",
    MEMBER_AGENT_BIN: binaryPath,
    MEMBER_AGENT_SANDBOX_DIR: sandboxDir,
    MEMBER_AGENT_TIMEOUT_MS: "3000",
  });
  assert.ok(config, "controlled CLI engine config must be complete");
  return createReplyEngine(config);
}

function promptFor(input: { seat: SeatName; roomId: string; delayMs: number; token: string; markerDir: string }): string {
  return `seat=${input.seat};room=${input.roomId};delay=${input.delayMs};token=${input.token};dir=${input.markerDir}`;
}

async function seatFirstAnswer(input: {
  seat: SeatName;
  engine: ReplyEngine;
  text: string;
  roomId: string;
  markerDir: string;
  delayMs?: number;
  signal?: AbortSignal;
}): Promise<{ seat: SeatName; roomId: string; reply: string; reason: string } | null> {
  const decision = decideReply({
    text: input.text,
    selfName: input.seat,
    participants: [],
    peerNames: [...SEATS],
    turnIndex: 0,
  });
  if (!decision.reply) return null;
  const token = randomUUID();
  const complete = engineToComplete(input.engine, 3_000, input.signal);
  const reply = await complete(promptFor({
    seat: input.seat,
    roomId: input.roomId,
    delayMs: input.delayMs ?? 160,
    token,
    markerDir: input.markerDir,
  }));
  return { seat: input.seat, roomId: input.roomId, reply, reason: decision.reason };
}


async function waitForMarkers(dir: string, suffix: string, count: number, timeoutMs = 2_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const files = (await readdir(dir)).filter((file) => file.endsWith(suffix));
    if (files.length >= count) return;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  throw new Error(`timed out waiting for ${count} ${suffix} marker(s)`);
}

async function markerJson(dir: string, suffix: string): Promise<any[]> {
  const files = (await readdir(dir)).filter((file) => file.endsWith(suffix)).sort();
  return Promise.all(files.map(async (file) => JSON.parse(await readFile(path.join(dir, file), "utf8"))));
}

test("双席位首答归属：两个真实并行子进程各自认领自己的 @mention，0 串答、0 串群", async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), "dual-seat-attrib-"));
  const markerDir = path.join(root, "markers");
  const binary = await writeControlledCli(root);
  await mkdir(markerDir, { recursive: true });
  const engineA = await makeEngine(root, "SeatA", binary);
  const engineB = await makeEngine(root, "SeatB", binary);
  const engines: Record<SeatName, ReplyEngine> = { SeatA: engineA, SeatB: engineB };

  const inbound = [
    { roomId: "room-shared", text: "@SeatA 请给出同房间的第一答案" },
    { roomId: "room-shared", text: "@SeatB 请给出同房间的第一答案" },
    { roomId: "room-beta", text: "@SeatA 请给出隔壁房间的第一答案" },
  ];
  const perRoom = await Promise.all(inbound.map(async (message) => {
    const answers = await Promise.all(SEATS.map((seat) => seatFirstAnswer({
      seat,
      engine: engines[seat],
      text: message.text,
      roomId: message.roomId,
      markerDir,
    })));
    return answers.filter((answer) => answer !== null);
  }));

  const answers = perRoom.flat();
  assert.deepEqual(
    answers.map((answer) => `${answer.seat}:${answer.roomId}`).sort(),
    ["SeatA:room-beta", "SeatA:room-shared", "SeatB:room-shared"]
  );
  assert.ok(answers.every((answer) => answer.reason === "mentioned"));
  assert.ok(answers.every((answer) => answer.reply.startsWith(`${answer.seat}@${answer.roomId}:`)));

  const starts = await markerJson(markerDir, ".start.json");
  const ends = await markerJson(markerDir, ".end.json");
  assert.equal(starts.length, 3, "错误席位不得启动子进程；正确席位每个房间各启动一次");
  assert.equal(ends.length, 3);
  assert.equal(new Set(starts.map((marker) => marker.pid)).size, 3, "必须是三个真实子进程");
  assert.ok(
    Math.max(...starts.map((marker) => marker.startedAt)) < Math.min(...ends.map((marker) => marker.endedAt)),
    "两个子进程必须有真实时间重叠，证明并行而不是串行"
  );
});

test("席位租约中止：SeatA 子进程被取消时 SeatB 的真实子进程继续完成", async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), "dual-seat-pause-"));
  const markerDir = path.join(root, "markers");
  await mkdir(markerDir, { recursive: true });
  const binary = await writeControlledCli(root);
  const engines: Record<SeatName, ReplyEngine> = {
    SeatA: await makeEngine(root, "SeatA", binary),
    SeatB: await makeEngine(root, "SeatB", binary),
  };
  const leaseA = new AbortController();
  const text = "@all 请两个席位同时回答";

  const answerA = seatFirstAnswer({
    seat: "SeatA",
    engine: engines.SeatA,
    text,
    roomId: "room-shared",
    markerDir,
    delayMs: 2_000,
    signal: leaseA.signal,
  });
  const answerB = seatFirstAnswer({
    seat: "SeatB",
    engine: engines.SeatB,
    text,
    roomId: "room-shared",
    markerDir,
    delayMs: 180,
  });
  await waitForMarkers(markerDir, ".start.json", 2);
  leaseA.abort();
  const [settledA, settledB] = await Promise.allSettled([answerA, answerB]);

  assert.equal(settledA.status, "rejected");
  assert.equal((settledA.reason as Error).name, "AbortError");
  assert.equal(settledB.status, "fulfilled");
  assert.ok(settledB.value);
  assert.equal(settledB.value.seat, "SeatB");
  assert.equal(settledB.value.roomId, "room-shared");

  const starts = await markerJson(markerDir, ".start.json");
  const ends = await markerJson(markerDir, ".end.json");
  assert.equal(starts.length, 2, "中止前两个席位都已真实启动");
  assert.deepEqual(ends.map((marker) => marker.seat), ["SeatB"], "只有未中止的 SeatB 完成");
});

test("网络中断恢复：uncertain 动作只对账补发持久化回执，不重复盲执行", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "dual-seat-uncertain-"));
  const queueFile = path.join(dir, "consents.json");
  const ownerKey = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
  const requesterKey = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80";
  const owner = privateKeyToAccount(ownerKey).address.toLowerCase();
  const requester = privateKeyToAccount(requesterKey).address.toLowerCase();
  const startMs = Date.parse("2026-11-19T12:00:00Z");
  let nowMs = startMs;
  const now = new Date(startMs);
  const params = { to: ["owner@example.com"], subject: "对账", body: "网络中断恢复" };
  const executeCalls: unknown[] = [];
  const connector: Connector = {
    id: "controlled-write",
    scopes: ["gmail.send"],
    fetch: async () => ({}),
    execute: async () => {
      executeCalls.push(params);
      return { status: "executed", external_id: "controlled-1", summary: "sent" };
    },
  };

  const beforeCrash = new ConsentQueue(queueFile);
  await beforeCrash.add({
    request_id: "dual-seat-action-1",
    requester,
    conversation_id: "room-shared",
    scope: "gmail.send",
    purpose: "验证网络中断后的 uncertain 对账",
    constraints: { date_from: "", date_to: "" },
    created_at: now.toISOString(),
    kind: "action",
    params,
    params_hash: hashPayload(params),
  });
  assert.ok(await beforeCrash.claim("dual-seat-action-1", "approved", now));
  assert.ok(await beforeCrash.transition("dual-seat-action-1", "executing", now, { attempt_at: now.toISOString() }));

  const afterRestart = new ConsentQueue(queueFile);
  await afterRestart.load();
  const recovered = await afterRestart.recoverAfterLoad();
  assert.equal(recovered.length, 1);
  assert.equal(afterRestart.get("dual-seat-action-1")?.status, "uncertain");
  assert.equal(await afterRestart.transition("dual-seat-action-1", "executing"), null, "uncertain 终态不得回到执行轨道");

  let networkDown = true;
  const sent: string[] = [];
  const deps: ConsentActionDeps = {
    selfAddress: owner,
    privateKey: ownerKey,
    queue: afterRestart,
    connectors: [connector],
    send: async (_conversationId, text) => {
      if (networkDown) throw new Error("controlled_network_down");
      sent.push(text);
    },
    appendLedger: async (_entry: LedgerEntry) => {},
    now: () => new Date(nowMs),
  };

  assert.equal(await persistCrashRecoveryReceipts(recovered, deps), 1);
  assert.equal(executeCalls.length, 0, "补签 uncertain 回执不得重新执行 connector");
  assert.equal(await resendPendingReceipts(deps), 0, "网络中断时不能确认送达");
  assert.equal(sent.length, 0);
  assert.ok(afterRestart.get("dual-seat-action-1")?.outbox, "发送失败必须保留持久化回执");
  assert.equal(afterRestart.get("dual-seat-action-1")?.resend_count, 1);

  networkDown = false;
  assert.equal(await resendPendingReceipts(deps), 0, "网络刚恢复但仍处于首次退避窗口");
  nowMs += 30_001;
  assert.equal(await resendPendingReceipts(deps), 1, "退避窗口结束后补发同一份持久化回执");
  assert.equal(sent.length, 1);
  assert.equal(executeCalls.length, 0, "网络恢复对账不得重新执行 connector");
  assert.equal(afterRestart.get("dual-seat-action-1")?.status, "uncertain");
  assert.equal(afterRestart.get("dual-seat-action-1")?.outbox, undefined);

  assert.equal(await resendPendingReceipts(deps), 0, "已送达回执不得重复补发");
  assert.equal(sent.length, 1);
  const delivered = decodeEnvelope(sent[0]) as ActionResultEnvelope;
  assert.equal(delivered.kind, "action_result");
  assert.equal(delivered.status, "uncertain");
  assert.equal(delivered.summary, "execution_interrupted_verify_manually");
  assert.equal(delivered.request_id, "dual-seat-action-1");
});
