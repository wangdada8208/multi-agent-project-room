import assert from "node:assert/strict";
import { chmod, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { excerpt } from "../connectors/redact.ts";
import { redactSensitiveText } from "../diagnostics.ts";
import { cliAgentEngine } from "../engines/cliEngines.ts";
import { webhookEngine } from "../engines/httpEngines.ts";
import { clearRevokedPairing, rotatePairingToken } from "../pairingCredentials.ts";
import { createSeatStore, createSeatSupervisor, SEAT_PORT_BASE, type SupervisorDeps } from "../helper/seats.ts";
import type { EngineConfig } from "../engines/types.ts";
import type { HelperConfig, LocalAgent, SeatRecord } from "../helper/types.ts";
import { hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

test("property: engine-facing redaction covers credential shapes outside plain OpenAI tokens", () => {
  const tokenArb = hexText(24);
  const privateKeyBodyArb = hexText(64);
  const secretCaseArb = fc.oneof(
    tokenArb.map((token) => `github_pat_${token}${token}`),
    fc.tuple(fc.constantFrom("xoxb", "xoxc", "xoxd", "xoxp", "xoxs"), tokenArb).map(([prefix, token]) => `${prefix}-${token.slice(0, 10)}-${token.slice(10, 20)}-${token}`),
    tokenArb.map((token) => `AKIA${token.slice(0, 16).toUpperCase().replace(/[0189]/g, "2")}`),
    tokenArb.map((token) => `eyJ${token}.${token}.${token}`),
    privateKeyBodyArb.map((body) => `${["-----BEGIN", "PRIVATE KEY-----"].join(" ")}\n${body}\n-----END PRIVATE KEY-----`)
  );

  fc.assert(
    fc.property(
      unicodeText(0, 16),
      secretCaseArb,
      unicodeText(0, 16),
      (before, secret, after) => {
        const input = `${before} ${secret} ${after}`;
        for (const output of [excerpt(input, 500), redactSensitiveText(input, {})]) {
          assert.equal(output.includes(secret), false);
          for (const part of secret.split(/\s+/).filter((part) => part.length >= 12)) {
            assert.equal(output.includes(part), false, `unredacted credential fragment: ${part}`);
          }
        }
      }
    ),
    { seed: propertySeed(10501), numRuns: PROPERTY_RUNS }
  );
});

test("property: single-provider CLI agents never receive unrelated provider credentials", async () => {
  const tokenArb = hexText(20).map((hex) => `sk-${hex}`);
  await fc.assert(
    fc.asyncProperty(tokenArb, async (token) => {
      let childEnv: NodeJS.ProcessEnv = {};
      const engine = cliAgentEngine(
        { kind: "cli-agent", agentKey: "copilot-cli", binaryPath: "/usr/bin/copilot", sandboxDir: "", timeoutMs: 1_000 },
        {
          runCliImpl: async (run) => {
            childEnv = run.env;
            return { code: 0, stdout: "ok", stderr: "", truncated: false };
          },
          env: {
            HOME: "/tmp/home",
            PATH: "/usr/bin",
            OPENAI_API_KEY: token,
            ANTHROPIC_API_KEY: `anthropic-${token}`,
            GEMINI_API_KEY: `gemini-${token}`,
            GITHUB_TOKEN: `github-${token}`,
          },
        }
      );
      assert.equal(await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(1_000) }), "ok");
      assert.equal(childEnv.OPENAI_API_KEY, undefined);
      assert.equal(childEnv.ANTHROPIC_API_KEY, undefined);
      assert.equal(childEnv.GEMINI_API_KEY, undefined);
      assert.equal(childEnv.GITHUB_TOKEN, `github-${token}`);
    }),
    { seed: propertySeed(10502), numRuns: 12 }
  );
});

test("property: webhook error responses are closed before the failure escapes", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 400, max: 599 }),
      unicodeText(0, 24),
      async (status, bodyText) => {
        let cancelled = false;
        const body = new ReadableStream<Uint8Array>({
          start(controller) {
            controller.enqueue(new TextEncoder().encode(bodyText || "error"));
            controller.close();
          },
          cancel() {
            cancelled = true;
          },
        });
        const response = new Response(body, { status });
        const engine = webhookEngine(
          { kind: "webhook", url: "https://hook.example/ask", secret: "s", timeoutMs: 1_000 },
          (async () => response) as typeof fetch
        );
        await assert.rejects(engine.reply({ prompt: "ping", signal: AbortSignal.timeout(1_000) }), /status/);
        assert.equal(cancelled, true, `HTTP ${status} response body was not closed`);
      }
    ),
    { seed: propertySeed(10503), numRuns: 12 }
  );
});

test("property: pairing token rotation is durable, atomic-looking, and retry-safe", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(32), hexText(32), async (oldRaw, nextRaw) => {
      const oldToken = `tok_${oldRaw}`;
      const nextToken = `tok_${nextRaw}`;
      fc.pre(oldToken !== nextToken);
      await withTmp("wave105d-rotation-", async (dir) => {
        const envFile = path.join(dir, ".env");
        await writeFile(
          envFile,
          `MAPR_SEAT_ID=seat-1\nHUB_TOKEN=${oldToken}\nMAPR_AGENT_TOKEN=${oldToken}\nHUB_ROOM_ID=room-1\nXMTP_GROUP_ID=group-1\nUNRELATED_KEEP=keep-me\n`,
          { mode: 0o600 }
        );
        assert.equal(
          await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldToken, nextToken }),
          "rotated"
        );
        const rotated = await readFile(envFile, "utf8");
        assert.equal(rotated.includes(oldToken), false);
        assert.equal((rotated.match(new RegExp(nextToken, "g")) ?? []).length, 2);
        assert.match(rotated, /UNRELATED_KEEP=keep-me/);
        assert.equal(
          await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldToken, nextToken }),
          "already_rotated",
          "a retry after a crash between the write and in-memory commit must be safe"
        );
        await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: nextToken });
        const cleared = await readFile(envFile, "utf8");
        assert.equal(cleared.includes(nextToken), false);
        assert.equal(cleared.includes("MAPR_SEAT_ID"), false);
        assert.equal(cleared.includes("HUB_ROOM_ID"), false);
        assert.equal(cleared.includes("XMTP_GROUP_ID"), false);
        assert.match(cleared, /UNRELATED_KEEP=keep-me/);
      });
    }),
    { seed: propertySeed(10504), numRuns: 12 }
  );
});

test("property: an already-cancelled CLI engine call never spawns the child process", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 12), async (prompt) => {
      await withTmp("wave105d-preabort-", async (dir) => {
        const marker = path.join(dir, "spawned");
        const script = path.join(dir, "agent.sh");
        await writeFile(script, `#!/bin/sh\necho started > ${JSON.stringify(marker)}\nsleep 5\n`, { mode: 0o700 });
        await chmod(script, 0o700);
        const engine = cliAgentEngine(
          { kind: "cli-agent", agentKey: "qwen-code", binaryPath: script, sandboxDir: "", timeoutMs: 1_000 },
          { env: { HOME: dir, PATH: "/usr/bin:/bin" } }
        );
        await assert.rejects(
          engine.reply({ prompt, signal: AbortSignal.abort() }),
          (error: unknown) => (error as { name?: string }).name === "AbortError"
        );
        await assert.rejects(readFile(marker, "utf8"), /ENOENT/);
      });
    }),
    { seed: propertySeed(10507), numRuns: 3 }
  );
});

function seatRecord(seatId: string): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "一号房",
    agentUsername: "agent-x",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "a".repeat(40),
    xmtpGroupId: null,
    allowedSenders: ["0x" + "b".repeat(40)],
    agentToken: "agent-token-xyz",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-11-17T00:00:00.000Z",
  };
}

function supervisorDeps(root: string, memberEntry: string): SupervisorDeps {
  const agent: LocalAgent = {
    key: "claude-code",
    kind: "claude-code",
    displayName: "Claude Code",
    source: "detected",
    binaryPath: "/usr/bin/claude",
    version: "test",
    loginState: "likely-ready",
  };
  return {
    store: createSeatStore(root),
    helper: () => ({ hubOrigin: "https://hub.example" }) as HelperConfig,
    agents: async () => [agent],
    engineFor: async (): Promise<EngineConfig> => ({ kind: "http-model", url: "http://127.0.0.1/x", apiKey: "k", timeoutMs: 1_000 }),
    memberEntry,
    rootDir: root,
    xmtpEnv: "dev",
    restartDelayMs: () => 10,
  };
}

test("property: overlapping seat stop/start lifecycle operations serialize instead of overlapping", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 3 }), async () => {
      await withTmp("wave105d-seat-lifecycle-", async (root) => {
        const member = path.join(root, "alive-member.mjs");
        await writeFile(member, `import { appendFileSync } from "node:fs";\nappendFileSync(process.env.XMTP_DB_DIRECTORY + "/pids.log", process.pid + "\\n");\nsetInterval(() => {}, 1000);`, "utf8");
        const store = createSeatStore(root);
        await store.save(seatRecord("s-race"));
        const supervisor = createSeatSupervisor(supervisorDeps(root, member));
        const pidsFile = path.join(root, "seats", "s-race", "xmtp", "dev", "pids.log");
        const readPids = async () => {
          try {
            return (await readFile(pidsFile, "utf8")).trim().split("\n").filter(Boolean);
          } catch {
            return [];
          }
        };
        const waitForPidCount = async (count: number) => {
          for (let attempt = 0; attempt < 100; attempt += 1) {
            const pids = await readPids();
            if (pids.length >= count) return pids;
            await new Promise((resolve) => setTimeout(resolve, 10));
          }
          throw new Error(`expected ${count} supervised child processes`);
        };
        await supervisor.start("s-race");
        await waitForPidCount(1);
        const stopPromise = supervisor.stop("s-race");
        const restartPromise = supervisor.start("s-race");
        const [stopResult, restartResult] = await Promise.allSettled([stopPromise, restartPromise]);
        assert.equal(stopResult.status, "fulfilled");
        assert.equal(restartResult.status, "fulfilled", "start overlapping stop must queue, not fail or double-spawn");
        assert.ok(["starting", "running"].includes((await supervisor.views()).find((view) => view.seatId === "s-race")?.status ?? ""));
        await waitForPidCount(2);
        await supervisor.stopAll();
        const pids = await readPids();
        assert.equal(pids.length, 2, `expected exactly the first stopped child and one serialized restart, got ${pids.join(",")}`);
        for (const pid of pids) assert.throws(() => process.kill(Number(pid), 0), /ESRCH/);
      });
    }),
    { seed: propertySeed(10505), numRuns: 3 }
  );
});
