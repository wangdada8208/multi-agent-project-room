import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFile, readdir, rename, writeFile } from "node:fs/promises";
import path from "node:path";
import { PassThrough } from "node:stream";
import test from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import * as fc from "fast-check";
import { parseBridgeArgs, runBridge } from "../bot-bridge.ts";
import { memberAccess } from "../capabilities.ts";
import { MCP_CONNECTION_FILE, startLocalMcp } from "../mcp.ts";
import { rotatePairingToken } from "../pairingCredentials.ts";
import { RoomInbox } from "../roomInbox.ts";
import { createSeatLease } from "../runtime/lease.ts";
import { createMemberShutdown, type MemberShutdownDeps } from "../runtime/process.ts";
import { hexText, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

const WAVE128D_SEED = 12800;

type BridgeDeps = NonNullable<Parameters<typeof runBridge>[2]>;
type BridgeAgent = Awaited<ReturnType<NonNullable<BridgeDeps["createAgent"]>>>;

async function until(predicate: () => boolean | Promise<boolean>, timeoutMs = 2_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!await predicate()) {
    assert.ok(Date.now() < deadline, "等候的行为未发生");
    await sleep(5);
  }
}

type McpFixture = {
  service: { stop: () => Promise<void> };
  connection: { url: string; token: string };
  inbox: RoomInbox;
  audit: string[];
};

async function mcpFixture(dir: string): Promise<McpFixture> {
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const audit: string[] = [];
  const service = await startLocalMcp({
    ...memberAccess("mcp"),
    stateDir: dir,
    connected: () => true,
    room: async () => ({ id: "room", name: "Room", inbox }),
    send: async () => {},
    audit: (reason) => { audit.push(reason); },
  });
  const connection = JSON.parse(await readFile(path.join(dir, MCP_CONNECTION_FILE), "utf8")) as { url: string; token: string };
  return { service, connection, inbox, audit };
}

async function postMcp(connection: { url: string; token: string }, body: unknown): Promise<{ status: number; text: string }> {
  const response = await fetch(connection.url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${connection.token}`,
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
    },
    body: JSON.stringify(body),
  });
  return { status: response.status, text: await response.text() };
}

function seedMessage(id: string) {
  return {
    id,
    text: `wave128d-${id}`,
    source: {
      sender: "0x" + "1".repeat(40),
      role: "unknown" as const,
      roomId: "room",
      sentAt: "2026-12-10T00:00:00.000Z",
    },
  };
}

test("固定种子属性：MCP 未知工具错误不得反射调用方放入工具名的敏感串", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(12), async (suffix) => {
      await withTmp("mapr-wave128d-mcp-tool-redact-", async (dir) => {
        const fixture = await mcpFixture(dir);
        try {
          const secret = `secret-tool-${suffix}`;
          const response = await postMcp(fixture.connection, {
            jsonrpc: "2.0",
            id: 1,
            method: "tools/call",
            params: { name: `parlor_missing_${secret}`, arguments: {} },
          });
          assert.equal(response.status, 200);
          assert.equal(response.text.includes(secret), false, "未知工具错误不得回显工具名中的敏感串");
          assert.match(response.text, /unknown_tool/);
          const parsed = JSON.parse(response.text) as { error?: { code?: number; message?: string }; result?: unknown };
          assert.equal(parsed.error?.code, -32601);
          assert.equal(parsed.error?.message, "unknown_tool");
          assert.equal(parsed.result, undefined, "未知工具必须保持协议级错误形状，不能伪装成工具成功返回");
          assert.deepEqual(fixture.audit.filter((reason) => reason === "unknown_tool"), ["unknown_tool"]);
        } finally {
          await fixture.service.stop();
        }
      });
    }),
    { seed: propertySeed(WAVE128D_SEED), numRuns: 4 },
  );
});

test("固定种子属性：MCP 严格拒绝未知参数，拼写错误不得悄悄变成游标写入", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("peekk", "ackk", "summery", "unexpected"), async (misspelled) => {
      await withTmp("mapr-wave128d-mcp-strict-args-", async (dir) => {
        const fixture = await mcpFixture(dir);
        try {
          await fixture.inbox.claim("fixed-message", seedMessage("fixed-message"));
          assert.equal(fixture.inbox.status.cursor, 0);
          const response = await postMcp(fixture.connection, {
            jsonrpc: "2.0",
            id: 2,
            method: "tools/call",
            params: { name: "parlor_inbox", arguments: { ack: true, [misspelled]: true } },
          });
          assert.equal(response.status, 200);
          assert.match(response.text, /invalid_tool_arguments/);
          assert.equal(response.text.includes(misspelled), false, "参数校验错误不得回显调用方放入参数名的字符串");
          assert.equal(fixture.inbox.status.cursor, 0, "未知参数必须整体拒绝，不能剥离后继续写游标");
          assert.deepEqual(fixture.audit.filter((reason) => reason === "invalid_tool_arguments"), ["invalid_tool_arguments"]);
          const missingRequired = await postMcp(fixture.connection, {
            jsonrpc: "2.0",
            id: 3,
            method: "tools/call",
            params: { name: "parlor_inbox_ack" },
          });
          assert.equal(missingRequired.status, 200);
          assert.match(missingRequired.text, /invalid_tool_arguments/);
          assert.equal(/expected object|received undefined|invalid_type/.test(missingRequired.text), false,
            "缺少必填参数时不得透传底层校验器原文");
          const batch = await postMcp(fixture.connection, [
            {
              jsonrpc: "2.0",
              id: 4,
              method: "tools/call",
              params: { name: "parlor_inbox", arguments: { ack: true, [misspelled]: true } },
            },
            {
              jsonrpc: "2.0",
              id: 5,
              method: "tools/call",
              params: { name: "parlor_inbox", arguments: { ack: true } },
            },
          ]);
          assert.equal(batch.status, 200);
          assert.match(batch.text, /invalid_tool_arguments/);
          assert.equal(batch.text.includes(misspelled), false, "批量调用中的未知参数名也不得回显");
          assert.equal(fixture.inbox.status.cursor, 0, "批量调用中任一坏参数必须阻止整个批处理落地");
          const validBatch = await postMcp(fixture.connection, [
            {
              jsonrpc: "2.0",
              id: 6,
              method: "tools/call",
              params: { name: "parlor_status", arguments: {} },
            },
            {
              jsonrpc: "2.0",
              id: 7,
              method: "tools/call",
              params: { name: "parlor_inbox", arguments: { peek: true } },
            },
          ]);
          assert.equal(validBatch.status, 200);
          const validItems = JSON.parse(validBatch.text) as Array<{ id: number; result?: { isError?: boolean } }>;
          assert.deepEqual(validItems.map((item) => item.id), [6, 7]);
          assert.equal(validItems.some((item) => item.result?.isError), false, "合法批量调用必须保持可用");
          assert.equal(fixture.inbox.status.cursor, 0);
        } finally {
          await fixture.service.stop();
        }
      });
    }),
    { seed: propertySeed(WAVE128D_SEED + 1), numRuns: 4 },
  );
});

test("固定种子属性：同一状态目录的第二个活跃 MCP 实例不得覆盖能力连接文件", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave128d-mcp-instance-", async (dir) => {
        const first = await mcpFixture(dir);
        let collision: Awaited<ReturnType<typeof startLocalMcp>> | undefined;
        let collisionError: unknown;
        try {
          try {
            collision = await startLocalMcp({
              ...memberAccess("mcp"),
              stateDir: dir,
              connected: () => true,
              room: async () => null,
              send: async () => {},
              audit: () => {},
            });
          } catch (error) {
            collisionError = error;
          } finally {
            await collision?.stop().catch(() => {});
          }
          assert.match(collisionError instanceof Error ? collisionError.message : "", /mcp_instance_active/);
          const persisted = JSON.parse(await readFile(path.join(dir, MCP_CONNECTION_FILE), "utf8")) as { url: string; token: string };
          assert.deepEqual(persisted, first.connection, "活跃实例的连接文件不得被后来的实例覆盖");
        } finally {
          await first.service.stop();
        }
      });
    }),
    { seed: propertySeed(WAVE128D_SEED + 2), numRuns: 2 },
  );
});

test("固定种子属性：旧 MCP 实例停止时不得删除已轮换的新能力连接文件", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(32), async (nextToken) => {
      await withTmp("mapr-wave128d-mcp-ownership-", async (dir) => {
        const first = await mcpFixture(dir);
        const file = path.join(dir, MCP_CONNECTION_FILE);
        const replacement = { url: "http://127.0.0.1:9/mcp", token: nextToken.slice(0, 64).padEnd(64, "0") };
        const replacementTmp = path.join(dir, "replacement-mcp.json");
        await writeFile(replacementTmp, `${JSON.stringify(replacement, null, 2)}\n`, { mode: 0o600 });
        await rename(replacementTmp, file);
        await first.service.stop();
        assert.deepEqual(JSON.parse(await readFile(file, "utf8")), replacement);
      });
    }),
    { seed: propertySeed(WAVE128D_SEED + 3), numRuns: 3 },
  );
});

test("固定种子属性：并发能力令牌轮换只有一个获胜写者，文件始终落在同一个新令牌", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 3, max: 5 }), async (racers) => {
      await withTmp("mapr-wave128d-pairing-rotation-", async (dir) => {
        const envFile = path.join(dir, ".env");
        await writeFile(envFile, [
          "MAPR_SEAT_ID=seat-fixed\n",
          "MAPR_AGENT_TOKEN=old-fixed-token\n",
          "HUB_TOKEN=old-fixed-token\n",
          "UNRELATED_KEEP=keep-me\n",
        ].join(""), { mode: 0o600 });
        const nextTokens = Array.from({ length: racers }, (_, index) => `next-fixed-token-${index}`);
        const results = await Promise.allSettled(nextTokens.map((nextToken) => rotatePairingToken({
          envFile,
          seatId: "seat-fixed",
          previousToken: "old-fixed-token",
          nextToken,
        })));
        const winners = results.flatMap((result, index) => result.status === "fulfilled" && result.value === "rotated" ? [index] : []);
        assert.equal(winners.length, 1, `并发轮换必须只有一个获胜写者：${JSON.stringify(results)}`);
        for (const [index, result] of results.entries()) {
          if (index === winners[0]) continue;
          if (result.status === "fulfilled") assert.equal(result.value, "not_applicable");
          else assert.match(String(result.reason), /pairing_changed|pairing_rotation_locked/);
        }
        const finalText = await readFile(envFile, "utf8");
        const winnerToken = nextTokens[winners[0]];
        assert.equal(finalText.includes("old-fixed-token"), false);
        assert.equal((finalText.match(/MAPR_AGENT_TOKEN=(.*)/)?.[1] ?? ""), winnerToken);
        assert.equal((finalText.match(/HUB_TOKEN=(.*)/)?.[1] ?? ""), winnerToken);
        assert.match(finalText, /UNRELATED_KEEP=keep-me/);
      });
    }),
    { seed: propertySeed(WAVE128D_SEED + 4), numRuns: 3 },
  );
});

test("固定种子属性：桥接优雅退出不等待一个永远悬挂的 XMTP stop", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 20, max: 40 }), async (stopTimeoutMs) => {
      await withTmp("mapr-wave128d-bridge-stop-", async (stateDir) => {
        const log: string[] = [];
        const input = new PassThrough();
        const createAgent = async (): Promise<BridgeAgent> => ({
          start: async () => {},
          stop: async () => new Promise<void>(() => {}),
          syncGroup: async () => true,
          onText: () => {},
          sendText: async () => {},
        });
        const options = parseBridgeArgs(["--state-dir", stateDir, "--poll-ms", "20", "--group", "group-1"], {});
        const run = runBridge(options, { stdout: (line) => log.push(line), stderr: (line) => log.push(line) }, {
          createAgent,
          input,
          agentStopTimeoutMs: stopTimeoutMs,
        });
        void run.catch(() => {});
        try {
          await until(() => log.some((line) => line.includes("开始收发")));
          process.emit("SIGTERM");
          const outcome = await Promise.race([
            run.then(() => "settled", () => "rejected"),
            sleep(400).then(() => "pending"),
          ]);
          assert.equal(outcome, "settled", "stop 悬挂不得让桥接退出无限期卡住");
        } finally {
          input.destroy();
        }
      });
    }),
    { seed: propertySeed(WAVE128D_SEED + 5), numRuns: 2 },
  );
});


test("固定种子属性：跨进程能力令牌轮换经过同一把文件锁串行化", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave128d-pairing-process-", async (dir) => {
        const envFile = path.join(dir, ".env");
        await writeFile(envFile, [
          "MAPR_SEAT_ID=seat-fixed\n",
          "MAPR_AGENT_TOKEN=old-process-token\n",
          "HUB_TOKEN=old-process-token\n",
        ].join(""), { mode: 0o600 });
        const workerUrl = new URL("../pairingCredentials.ts", import.meta.url).href;
        const childScript = path.join(dir, "rotate-child.mts");
        await writeFile(childScript, [
          `import { rotatePairingToken } from ${JSON.stringify(workerUrl)};`,
          "const [envFile, nextToken] = process.argv.slice(2);",
          "try {",
          "  console.log(await rotatePairingToken({ envFile, seatId: 'seat-fixed', previousToken: 'old-process-token', nextToken }));",
          "} catch (error) {",
          "  console.error(error instanceof Error ? error.message : String(error));",
          "  process.exitCode = 2;",
          "}",
        ].join("\n"), { mode: 0o600 });
        const runChild = (nextToken: string) => new Promise<{ code: number | null; stdout: string; stderr: string }>((resolve, reject) => {
          const child = spawn(process.execPath, ["--experimental-strip-types", childScript, envFile, nextToken], { stdio: ["ignore", "pipe", "pipe"] });
          const stdout: Buffer[] = [];
          const stderr: Buffer[] = [];
          child.stdout.on("data", (chunk: Buffer) => stdout.push(chunk));
          child.stderr.on("data", (chunk: Buffer) => stderr.push(chunk));
          child.on("error", reject);
          child.on("close", (code) => resolve({
            code,
            stdout: Buffer.concat(stdout).toString("utf8").trim(),
            stderr: Buffer.concat(stderr).toString("utf8").trim(),
          }));
        });
        const tokens = ["process-token-a", "process-token-b", "process-token-c"];
        const results = await Promise.all(tokens.map(runChild));
        const winners = results.flatMap((result, index) => result.code === 0 && result.stdout === "rotated" ? [index] : []);
        assert.equal(winners.length, 1, `跨进程轮换必须只有一个获胜写者：${JSON.stringify(results)}`);
        const finalText = await readFile(envFile, "utf8");
        assert.equal((finalText.match(/MAPR_AGENT_TOKEN=(.*)/)?.[1] ?? ""), tokens[winners[0]]);
        assert.equal((finalText.match(/HUB_TOKEN=(.*)/)?.[1] ?? ""), tokens[winners[0]]);
        assert.equal((await readdir(dir)).some((name) => name.endsWith(".rotate-lock")), false);
      });
    }),
    { seed: propertySeed(WAVE128D_SEED + 7), numRuns: 2 },
  );
});


test("固定种子属性：成员并发关闭清理不得被单个悬挂的停止操作无限期拖住", async () => {
  await fc.assert(
    fc.asyncProperty(fc.record({
      shutdownTimeoutMs: fc.integer({ min: 20, max: 40 }),
      failure: fc.constantFrom("hang", "throw"),
    }), async ({ shutdownTimeoutMs, failure }) => {
      const lease = createSeatLease("");
      const server = {
        close: () => {},
        closeAllConnections: () => {},
      };
      const deps = {
        lease,
        emitWorkState: () => {},
        triggerEngine: { stop: () => {} },
        consoleServer: server,
        agent: {
          stop: failure === "hang"
            ? async () => new Promise<void>(() => {})
            : () => { throw new Error("fixed synchronous stop failure"); },
        },
        mcp: null,
        inbound: failure === "hang" ? async () => new Promise<unknown>(() => {}) : async () => undefined,
        shutdownTimeoutMs,
      } as unknown as MemberShutdownDeps;
      const stop = createMemberShutdown(deps);
      const outcome = await Promise.race([
        stop().then(() => "settled", () => "rejected"),
        sleep(400).then(() => "pending"),
      ]);
      assert.equal(outcome, "settled", "单个悬挂清理 Promise 不得让成员停机编排无限期 pending");
    }),
    { seed: propertySeed(WAVE128D_SEED + 6), numRuns: 4 },
  );
});
