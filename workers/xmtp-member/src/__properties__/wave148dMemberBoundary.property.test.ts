import assert from "node:assert/strict";
import { createServer, type Server } from "node:http";
import { readFile, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { PassThrough } from "node:stream";
import test from "node:test";
import * as fc from "fast-check";
import { AccountStore } from "../accounts.ts";
import { InboundMessageDedupe, loadOrCreateIdentity, parseBridgeArgs, runBridge } from "../bot-bridge.ts";
import { runCliCommand } from "../cliCommands.ts";
import { runJoinCommand } from "../cliJoin.ts";
import { ConsentQueue, MAX_CONSENT_QUEUE_BYTES } from "../consentQueue.ts";
import { PROPERTY_RUNS, binaryText, flushMicrotasks, hexText, propertySeed, withTmp } from "./propertyTestUtils.ts";

const SEED = 14800;
const OWNER = "0x1111111111111111111111111111111111111111";

// ── 1. 入站消息有界去重（流重连重投幂等） ──

test("固定种子属性：重复 id 幂等，容量有界且先进先出淘汰，无 id 恒放行", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 8 }),
      fc.array(fc.integer({ min: 0, max: 15 }), { minLength: 1, maxLength: 60 }),
      async (capacity, sequence) => {
        const dedupe = new InboundMessageDedupe(capacity);
        const reference = new Set<string>();
        const order: string[] = [];
        for (const n of sequence) {
          const id = `msg-${n}`;
          const expectedNew = !reference.has(id);
          assert.equal(dedupe.firstSeen(id), expectedNew, `id=${id} 第几次见必须与参考模型一致`);
          if (expectedNew) {
            reference.add(id);
            order.push(id);
            if (order.length > capacity) {
              const oldest = order.shift();
              if (oldest !== undefined) reference.delete(oldest);
            }
          }
        }
        // 无 id / 非字符串 id 无法判重——保持原行为一律放行
        assert.equal(dedupe.firstSeen(undefined), true);
        assert.equal(dedupe.firstSeen(""), true);
        assert.equal(dedupe.firstSeen(null), true);
        assert.equal(dedupe.firstSeen(42), true);
      }
    ),
    { seed: propertySeed(SEED), numRuns: PROPERTY_RUNS }
  );
});

test("固定种子属性：容量之外最早的 id 被遗忘，最新的仍判重", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 6 }), async (capacity) => {
      const dedupe = new InboundMessageDedupe(capacity);
      const total = capacity * 2;
      for (let i = 0; i < total; i += 1) {
        assert.equal(dedupe.firstSeen(`m${i}`), true);
      }
      // 仍在窗口内的后半段先查（判重，无突变）；已被淘汰的前半段后查——再见当新消息
      for (let i = capacity; i < total; i += 1) {
        assert.equal(dedupe.firstSeen(`m${i}`), false, `m${i} 应仍判重`);
      }
      for (let i = 0; i < capacity; i += 1) {
        assert.equal(dedupe.firstSeen(`m${i}`), true, `m${i} 应已被淘汰`);
      }
    }),
    { seed: propertySeed(SEED + 1), numRuns: 12 }
  );
});

type BridgeDeps = NonNullable<Parameters<typeof runBridge>[2]>;
type BridgeAgent = Awaited<ReturnType<NonNullable<BridgeDeps["createAgent"]>>>;

async function until(predicate: () => boolean | Promise<boolean>): Promise<void> {
  const deadline = Date.now() + 4000;
  while (!await predicate()) {
    assert.ok(Date.now() < deadline, "等候的桥接行为未发生");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

test("桥接集成：同 id 群消息重投只落盘一次，异 id 与无 id 各自处理", async () => {
  await withTmp("mapr-wave148d-dedupe-", async (stateDir) => {
    const log: string[] = [];
    const input = new PassThrough();
    let handler: ((ctx: any) => Promise<void>) | undefined;
    const createAgent = async (): Promise<BridgeAgent> => ({
      start: async () => {},
      stop: async () => {},
      syncGroup: async () => true,
      onText: (listen) => { handler = listen as never; },
      sendText: async () => {},
    });
    const options = parseBridgeArgs(["--state-dir", stateDir, "--poll-ms", "50", "--group", "group-1"], {});
    const run = runBridge(options, { stdout: (line) => log.push(line), stderr: (line) => log.push(line) }, {
      createAgent,
      input,
    });
    void run.catch(() => {});
    try {
      await until(() => log.some((line) => line.includes("开始收发")));
      const emit = async (id: unknown, text: string) => {
        assert.ok(handler);
        await handler({
          conversation: { id: "group-1" },
          getSenderAddress: async () => OWNER,
          message: { content: text, id, sentAt: new Date("2026-12-01T00:00:00Z") },
        });
      };
      const inboundFile = path.join(stateDir, "mailbox", "inbound.jsonl");
      const lines = async () => {
        const raw = await readFile(inboundFile, "utf8").catch(() => "");
        return raw.trim().split("\n").filter(Boolean);
      };
      await emit("msg-a", "第一次");
      await until(async () => (await lines()).length === 1);
      // 流重连式重投：同 id 同内容再投两次——幂等，不重复落盘
      await emit("msg-a", "第一次");
      await emit("msg-a", "第一次");
      await flushMicrotasks(10);
      assert.equal((await lines()).length, 1, "同 id 重投不得重复落盘");
      // 新 id ——正常处理
      await emit("msg-b", "第二次");
      await until(async () => (await lines()).length === 2);
      // 无 id（测试替身形状）——维持原行为，永远处理
      await emit(undefined, "无id一");
      await emit(undefined, "无id二");
      await until(async () => (await lines()).length === 4);
    } finally {
      if (process.listenerCount("SIGTERM")) process.emit("SIGTERM");
      await run.catch(() => {});
      input.destroy();
    }
  });
});

// ── 2. 桥接状态文件有界读取 ──

const KEY_A = `0x${"a".repeat(64)}`;
const KEY_B = `0x${"b".repeat(64)}`;

test("固定种子属性：桥接状态文件超界拒载、界内原样读取，增长不得绕过上限", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 4096 }), async (padding) => {
      await withTmp("mapr-wave148d-state-", async (stateDir) => {
        const file = path.join(stateDir, "identity.json");
        const base = JSON.stringify({ walletKey: KEY_A, dbEncryptionKey: KEY_B });
        const padded = JSON.stringify({ walletKey: KEY_A, dbEncryptionKey: KEY_B, pad: "x".repeat(padding) });
        await writeFile(file, padded, { mode: 0o600 });
        const withinCap = Buffer.byteLength(padded, "utf8") <= 64 * 1024;
        if (withinCap) {
          const id = await loadOrCreateIdentity(stateDir);
          assert.equal(id.walletKey, KEY_A, "界内合法身份必须原样加载");
          assert.equal(id.dbEncryptionKey, KEY_B);
        } else {
          await assert.rejects(loadOrCreateIdentity(stateDir), /状态过大|无法读取本机桥接状态/);
          // 拒载后不得覆盖原文件（零破坏）
          assert.equal((await stat(file)).size, Buffer.byteLength(padded, "utf8"));
        }
        void base;
      });
    }),
    { seed: propertySeed(SEED + 2), numRuns: 16 }
  );
});

// ── 3. 账号存储：有界读取 + load/mutation 串行化 ──

test("账号存储超界文件拒载，且不截断原文件", async () => {
  await withTmp("mapr-wave148d-acct-", async (dir) => {
    const file = path.join(dir, "accounts.json");
    await writeFile(file, "x".repeat(8 * 1024 * 1024 + 1));
    const store = new AccountStore(file);
    await assert.rejects(store.load(), /too large/);
    assert.equal((await stat(file)).size, 8 * 1024 * 1024 + 1, "拒载不得改写原文件");
  });
});

test("固定种子属性：load 与 add 并发交错时，成功落盘的账号绝不丢失", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(6), fc.integer({ min: 1, max: 4 }), async (suffix, extraCount) => {
      await withTmp("mapr-wave148d-acct-race-", async (dir) => {
        const file = path.join(dir, "accounts.json");
        const first = { id: `seed-${suffix}`, service: "gmail" as const, label: "种子", cred_path: "seed.json" };
        const store = new AccountStore(file);
        await store.load();
        assert.equal(await store.add(first), "added");
        // 重新 load 与新一轮 add 并发交错——串行化保证两条路都完整
        const extra = Array.from({ length: extraCount }, (_, i) => ({
          id: `extra-${suffix}-${i}`, service: "gmail" as const, label: "并发", cred_path: `e${i}.json`,
        }));
        const reloaded = new AccountStore(file);
        await Promise.all([
          reloaded.load(),
          ...extra.map((entry) => reloaded.add(entry)),
        ]);
        const ids = reloaded.list().map((item) => item.id);
        assert.ok(ids.includes(first.id), "种子账号不得在 load/add 交错中丢失");
        for (const entry of extra) {
          assert.ok(ids.includes(entry.id), `并发加入的 ${entry.id} 不得丢失`);
        }
        // 持久化内容与内存一致
        const persisted = JSON.parse(await readFile(file, "utf8")) as { id: string }[];
        assert.deepEqual(persisted.map((item) => item.id).sort(), [...ids].sort());
      });
    }),
    { seed: propertySeed(SEED + 3), numRuns: 12 }
  );
});

// ── 4. 审批队列有界读取 ──

test("审批队列超界文件按损坏拒载", async () => {
  await withTmp("mapr-wave148d-queue-", async (dir) => {
    const file = path.join(dir, "consents.json");
    await writeFile(file, "x".repeat(MAX_CONSENT_QUEUE_BYTES + 1));
    const queue = new ConsentQueue(file);
    await assert.rejects(queue.load(), /too large|corrupt/i);
    assert.equal((await stat(file)).size, MAX_CONSENT_QUEUE_BYTES + 1, "拒载不得改写原文件");
    // 合法小文件照常加载
    await writeFile(file, JSON.stringify([]));
    await queue.load();
    assert.equal(queue.list().length, 0);
  });
});

// ── 5. join 注册字段边界（本地 mock Hub 集成） ──

interface HubControl {
  registration: Record<string, unknown>;
  requests: string[];
}

async function withMockHub<T>(fn: (origin: string, control: HubControl) => Promise<T>): Promise<T> {
  const control: HubControl = { registration: {}, requests: [] };
  const server: Server = createServer((req, res) => {
    let body = "";
    req.on("data", (chunk) => { body += chunk; });
    req.on("end", () => {
      control.requests.push(`${req.method} ${req.url}`);
      if (req.method === "POST" && req.url === "/api/v1/invites/nonce") {
        let address = OWNER;
        try {
          const parsed = JSON.parse(body);
          if (typeof parsed.address === "string") address = parsed.address;
        } catch { /* 保持默认 */ }
        const nonce = "nonce-1";
        const message = [
          "MAPR-XP1",
          "action: invite-agent-register",
          `resource: jointoken`,
          `address: ${address}`,
          `nonce: ${nonce}`,
          "expires_at: 2027-01-01T00:00:00Z",
        ].join("\n");
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ nonce, message }));
        return;
      }
      if (req.method === "POST" && req.url?.startsWith("/api/v1/invites/") && req.url.endsWith("/agent-register")) {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify(control.registration));
        return;
      }
      res.writeHead(404, { "content-type": "application/json" });
      res.end(JSON.stringify({ error: "not_found" }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address === "object");
  try {
    return await fn(`http://127.0.0.1:${address.port}`, control);
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

function validRegistration(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    status: "consumed",
    agent_token: "agenttoken123",
    seat_id: "seat-abc",
    room_id: "room-abc",
    xmtp_group_id: "0123abcd",
    approved_scopes: ["calendar.free_busy"],
    ...overrides,
  };
}

function silentIO(): { io: { stdout: (m: string) => void; stderr: (m: string) => void }; out: string[]; err: string[] } {
  const out: string[] = [];
  const err: string[] = [];
  return { io: { stdout: (m) => out.push(m), stderr: (m) => err.push(m) }, out, err };
}

test("固定种子属性：join 对超界/控制字符/跨层形状不符的注册字段 fail-closed，合法字段照常落盘", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.record({
        tokenLen: fc.integer({ min: 1, max: 2400 }),
        seatSuffix: binaryText(0, 12),
        roomSuffix: binaryText(0, 12),
        groupLen: fc.integer({ min: 0, max: 2400 }),
      }),
      async ({ tokenLen, seatSuffix, roomSuffix, groupLen }) => {
        await withTmp("mapr-wave148d-join-", async (dir) => {
          await withMockHub(async (origin, control) => {
            const agentToken = "t".repeat(tokenLen);
            const seatId = `seat-${seatSuffix}`;
            const roomId = `room-${roomSuffix}`;
            const groupId = "g".repeat(groupLen);
            control.registration = validRegistration({
              agent_token: agentToken,
              seat_id: seatId,
              room_id: roomId,
              xmtp_group_id: groupId,
            });
            const { io } = silentIO();
            const code = await runJoinCommand("jointoken", { hub: origin, "state-dir": dir }, io, "json");
            const printable = (v: string) => v.length <= 2048 && !/[^\x21-\x7E]/.test(v);
            const envFile = path.join(dir, ".env");
            const envText = await readFile(envFile, "utf8").catch(() => "");
            const validSeat = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(seatId);
            const validRoom = roomId !== "." && roomId !== ".." && roomId.length > 0 && roomId.length <= 128 &&
              !/\s/u.test(roomId) && !/[\x00-\x1F\x7F\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(roomId);
            const validGroup = groupId === "" || /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/.test(groupId);
            const fieldsOk = [agentToken, seatId, roomId, groupId].every((v) => printable(v) && !/[\r\n\0]/.test(v)) &&
              validSeat && validRoom && validGroup;
            if (!fieldsOk) {
              assert.equal(code, 1, "超界/控制字符字段必须失败");
              assert.equal(envText.includes(`HUB_TOKEN=${agentToken}\n`), false, "恶意 token 绝不可落盘");
              assert.equal(envText.includes(`MAPR_AGENT_TOKEN=${agentToken}\n`), false);
            } else {
              assert.equal(code, 0, `合法字段必须成功：${JSON.stringify({ tokenLen, seatSuffix, roomSuffix, groupLen })}`);
              assert.ok(envText.includes(`MAPR_SEAT_ID=${seatId}\n`), "合法 seat 必须落盘");
            }
          });
        });
      }
    ),
    { seed: propertySeed(SEED + 4), numRuns: 24 }
  );
});

test("固定种子属性：approved_scopes 超量/超界/控制字符被裁剪到 128 条有界集合", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.array(
        fc.oneof(
          hexText(8).map((h) => `scope.${h}`),
          binaryText(1, 90),
          hexText(8).map((h) => `x`.repeat(60) + h)
        ),
        { minLength: 0, maxLength: 300 }
      ),
      async (scopes) => {
        await withTmp("mapr-wave148d-scopes-", async (dir) => {
          await withMockHub(async (origin, control) => {
            control.registration = validRegistration({ approved_scopes: scopes });
            const { io } = silentIO();
            const code = await runJoinCommand("jointoken", { hub: origin, "state-dir": dir }, io, "json");
            assert.equal(code, 0);
            const policy = JSON.parse(await readFile(path.join(dir, ".state", "policy.json"), "utf8"));
            const actors = policy?.rules?.actors ?? {};
            const allKeys = Object.values(actors).flatMap((rules) => Object.keys(rules as object));
            assert.ok(allKeys.length <= 128, `写入策略的 scope 不得超过 128 条，实际 ${allKeys.length}`);
            for (const key of allKeys) {
              assert.ok(key.length <= 64, `scope 长度有界：${key.length}`);
              assert.ok(!/[\x00-\x1F\x7F]/.test(key), "scope 不得含控制字符");
            }
          });
        });
      }
    ),
    { seed: propertySeed(SEED + 5), numRuns: 12 }
  );
});

// ── 6. consent id 网络前边界 ──

async function closedLoopbackPort(): Promise<string> {
  const server = createServer();
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address === "object");
  const port = String(address.port);
  await new Promise<void>((resolve) => server.close(() => resolve()));
  return port;
}

test("固定种子属性：approve/deny 的 consent id 超界或带控制字符在网络前拒绝", async () => {
  const port = await closedLoopbackPort();
  await fc.assert(
    fc.asyncProperty(binaryText(0, 80), async (rawId) => {
      for (const command of ["approve", "deny"] as const) {
        const { io } = silentIO();
        const input = {
          command,
          flags: {},
          positional: [rawId],
          mode: "json" as const,
          io,
          port,
          usageFailure: () => 2,
        };
        const wireValid = rawId.length > 0 && rawId.length <= 64 && !/[\x00-\x1F\x7F]/.test(rawId);
        if (!wireValid) {
          await assert.rejects(
            runCliCommand(input),
            rawId.length === 0 ? /consent_id_required/ : /invalid_consent_id/,
            `id=${JSON.stringify(rawId)} 必须在网络前被拒`
          );
        } else {
          // 合法形状：走到网络层——闭环端口不可达 ⇒ owner_api_unavailable
          await assert.rejects(runCliCommand(input), /owner_api_unavailable/);
        }
      }
    }),
    { seed: propertySeed(SEED + 6), numRuns: PROPERTY_RUNS }
  );
});
