import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { link, mkdir, mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { resendPendingReceipts, resendReceipt } from "../consentActions.ts";
import { ConsentQueue, type PendingConsent } from "../consentQueue.ts";
import { encodeEnvelope } from "../envelope.ts";
import { buildGrant, hashPayload, signActionResult, signGrant } from "../grant.ts";
import { cliAgentEngine, codexEngine, runCli } from "../engines/cliEngines.ts";
import { engineConfigFromEnv } from "../engines/index.ts";
import { createHubClient, HubError } from "../helper/hubClient.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import { detectOnePersonalAgent } from "../personalAgents/detect.ts";
import { removeMcpConfiguration } from "../configWrite/remove.ts";
import { upsertJsonServer } from "../configWrite/jsonConfig.ts";
import { jsonEntry, serverNameForSeat } from "../configWrite/mcpTargets.ts";
import { writeJsonSecure } from "../secureFile.ts";
import { hexText, PROPERTY_RUNS, propertySeed, signedActionReceiptOutbox, TEST_OWNER_ADDRESS, TEST_OWNER_KEY } from "../__properties__/propertyTestUtils.ts";

async function withTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

const FIXED_NOW = "2026-11-30T00:00:00.000Z";
const OWNER_KEY = `0x${"1".repeat(64)}`;
const OWNER = privateKeyToAccount(OWNER_KEY as `0x${string}`).address.toLowerCase();
const REQUESTER = `0x${"2".repeat(40)}`;

test("wave115d: engine environment parse errors never echo operator-controlled values or control characters", () => {
  fc.assert(
    fc.property(hexText(12), (secret) => {
      const hostile = `sk-${secret}\nmaster-secret`;
      for (const env of [
        { MEMBER_AGENT_TIMEOUT_MS: hostile },
        { MEMBER_AGENT_KIND: hostile },
      ]) {
        assert.throws(
          () => engineConfigFromEnv(env),
          (error: unknown) => {
            const message = error instanceof Error ? error.message : String(error);
            assert.equal(message.includes(secret), false);
            assert.equal(message.includes("master-secret"), false);
            assert.equal(/[\x00-\x1F\x7F]/.test(message), false);
            return true;
          }
        );
      }
    }),
    { seed: propertySeed(115001), numRuns: PROPERTY_RUNS }
  );
});

test("wave115d: devin cli-agent does not receive the unrelated WINDSURF_API_KEY secret", async () => {
  let childEnv: NodeJS.ProcessEnv = {};
  const engine = cliAgentEngine(
    { kind: "cli-agent", agentKey: "devin", binaryPath: "/usr/local/bin/devin", sandboxDir: "", timeoutMs: 5_000 },
    {
      env: {
        HOME: "/tmp/home",
        PATH: "/usr/bin:/bin",
        DEVIN_API_KEY: "devin-fixed-secret",
        WINDSURF_API_KEY: "windsurf-cross-provider-secret",
        XMTP_WALLET_KEY: "wallet-secret",
      },
      runCliImpl: async (run) => {
        childEnv = run.env;
        return { code: 0, stdout: "ok\n", stderr: "", truncated: false };
      },
    }
  );
  assert.equal(await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(1_000) }), "ok");
  assert.equal(childEnv.DEVIN_API_KEY, "devin-fixed-secret");
  assert.equal(childEnv.WINDSURF_API_KEY, undefined);
  assert.equal(childEnv.XMTP_WALLET_KEY, undefined);
});

test("wave115d: codex output file hardlink cannot read a host file through the output channel", async () => {
  if (process.platform === "win32") return;
  await withTmp("mapr-wave115d-codex-hardlink-", async (tmp) => {
    const hostSecret = "wave115d-host-secret-must-not-cross-codex-output";
    const hostFile = path.join(tmp, "host-secret.txt");
    await writeFile(hostFile, hostSecret, "utf8");
    const sandbox = path.join(tmp, "sandbox");
    await mkdir(sandbox, { recursive: true });

    const engine = codexEngine(
      { kind: "codex", binaryPath: process.execPath, sandboxDir: sandbox, timeoutMs: 5_000 },
      {
        platform: "linux",
        findBwrapImpl: () => "/usr/bin/bwrap",
        env: { HOME: tmp, PATH: "/usr/bin:/bin" },
        runCliImpl: async (run) => {
          const outIndex = run.argv.indexOf("-o");
          assert.ok(outIndex > 0);
          await link(hostFile, run.argv[outIndex + 1]);
          return { code: 0, stdout: "", stderr: "", truncated: false };
        },
      }
    );

    await assert.rejects(
      engine.reply({ prompt: "ping", signal: AbortSignal.timeout(1_000) }),
      (error: unknown) => {
        assert.equal((error as { info?: { errorCode?: string } }).info?.errorCode, "cli_output_missing");
        assert.equal(String(error).includes(hostSecret), false);
        return true;
      }
    );
  });
});

test("wave115d: normally exiting CLI does not leave a detached process-group grandchild alive", async () => {
  if (process.platform === "win32") return;
  await withTmp("mapr-wave115d-process-tree-", async (tmp) => {
    const marker = path.join(tmp, "grandchild-survived");
    const childCode = `
      const { spawn } = require("node:child_process");
      const child = spawn(process.execPath, ["-e", "setTimeout(()=>require('fs').writeFileSync(process.env.MARKER,'alive'),250)"], { stdio: "ignore" });
      child.unref();
    `;
    const result = await runCli({
      argv: [process.execPath, "-e", childCode],
      stdin: "",
      cwd: tmp,
      signal: AbortSignal.timeout(5_000),
      env: { PATH: process.env.PATH, MARKER: marker },
      maxOutputBytes: 1024,
    });
    assert.equal(result.code, 0);
    await new Promise((resolve) => setTimeout(resolve, 450));
    assert.equal(existsSync(marker), false, "normal CLI exit must still close the process-group boundary");
  });
});

test("wave115d: removing personal-agent MCP configuration removes rotated backups containing the seat token", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(64), async (token) => {
      await withTmp("mapr-wave115d-config-backup-", async (home) => {
        const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("cursor");
        assert.ok(spec);
        const target = spec.configTargets[0];
        assert.equal(target.format, "json");
        const seatId = "seat-wave115d";
        const serverName = serverNameForSeat(seatId);
        const connection = { url: "http://127.0.0.1:8787/mcp", token, serverName };
        const file = path.join(home, ".cursor", "mcp.json");
        await mkdir(path.dirname(file), { recursive: true });
        const initial = upsertJsonServer(null, target.serverPath, serverName, jsonEntry(target, connection));
        await writeFile(file, initial, { encoding: "utf8", mode: 0o600 });

        const outcome = await removeMcpConfiguration({ spec, target, seatId, homeDir: home, platform: "linux" });
        assert.equal(outcome.changed, true);
        const names = await readdir(path.dirname(file));
        for (const name of names.filter((entry) => entry.includes(".mapr-backup."))) {
          const backup = await readFile(path.join(path.dirname(file), name), "utf8");
          assert.equal(backup.includes(token), false, `${name} must not retain the removed bearer token`);
        }
        const remaining = await readFile(file, "utf8");
        assert.equal(remaining.includes(token), false);
      });
    }),
    { seed: propertySeed(115002), numRuns: 6 }
  );
});


test("wave115d: personal-agent probe output is redacted and control/path safe before entering helper views", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(10), async (secret) => {
      const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("devin");
      assert.ok(spec);
      const out = await detectOnePersonalAgent(spec, {
        platform: "linux",
        findOnPath: async () => "/usr/local/bin/devin",
        exists: async () => false,
        readVersion: async () => `devin 1.0 \x1b[7m sk-ant-${secret} /home/alice/private`,
      });
      assert.equal(out.detected, true);
      assert.equal(out.version, undefined);
    }),
    { seed: propertySeed(115004), numRuns: PROPERTY_RUNS }
  );
});

test("wave115d: malformed heartbeat schema fails closed instead of becoming an empty trusted reconciliation", async () => {
  const fetchImpl = (async () => new Response(JSON.stringify({}), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  })) as typeof fetch;
  const hub = createHubClient("https://hub.example", "mhp_id.secret", fetchImpl);
  await assert.rejects(
    hub.heartbeat({ agents: [], seats: [] }),
    (error: unknown) => error instanceof HubError && error.message.includes("bad response")
  );
});

function consentItem(outbox: string, now: string): PendingConsent {
  return {
    request_id: "req-wave115d",
    requester: REQUESTER,
    conversation_id: "conversation-1",
    scope: "gmail.send",
    purpose: "fixed seed receipt regression",
    constraints: { date_from: "", date_to: "" },
    created_at: now,
    expires_at: "2026-12-01T00:00:00.000Z",
    status: "awaiting_receipt",
    kind: "action",
    params: { to: "owner@example.com" },
    params_hash: hashPayload({ to: "owner@example.com" }),
    outbox,
    outbox_at: now,
    resend_count: 0,
    result_status: "executed",
  };
}

test("wave115d: failed receipt resend gets bounded exponential backoff instead of retrying every maintenance tick", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 29_999 }), async (elapsedMs) => {
      await withTmp("mapr-wave115d-receipt-backoff-", async (tmp) => {
        const file = path.join(tmp, "state", "consent-queue.json");
        const startMs = Date.parse(FIXED_NOW);
        const start = new Date(startMs);
        const outbox = await signedActionReceiptOutbox({
          requestId: "req-wave115d",
          requester: REQUESTER,
          params: { to: "owner@example.com" },
          now: start,
        });
        await writeJsonSecure(file, [consentItem(outbox, start.toISOString())]);
        const queue = new ConsentQueue(file);
        await queue.load();
        let nowMs = startMs;
        let sends = 0;
        const deps = {
          selfAddress: TEST_OWNER_ADDRESS,
          privateKey: TEST_OWNER_KEY,
          queue,
          send: async () => {
            sends += 1;
            throw new Error("fixed offline transport");
          },
          appendLedger: async () => {},
          now: () => new Date(nowMs),
        };

        await resendPendingReceipts(deps);
        assert.equal(sends, 1);
        nowMs = startMs + elapsedMs;
        await resendPendingReceipts(deps);
        assert.equal(sends, 1, `retry at +${elapsedMs}ms must still be inside the first backoff window`);
        nowMs = startMs + 30_001;
        await resendPendingReceipts(deps);
        assert.equal(sends, 2, "retry must become due after the first fixed backoff window");
      });
    }),
    { seed: propertySeed(115003), numRuns: 8 }
  );
});


test("wave115d: receipt backoff is capped at ten minutes even after many failed resends", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (beforeCapMs) => {
      await withTmp("mapr-wave115d-receipt-cap-", async (tmp) => {
        const file = path.join(tmp, "state", "consent-queue.json");
        const startMs = Date.parse(FIXED_NOW);
        const start = new Date(startMs);
        const outbox = await signedActionReceiptOutbox({
          requestId: "req-wave115d",
          requester: REQUESTER,
          params: { to: "owner@example.com" },
          now: start,
        });
        const item = {
          ...consentItem(outbox, start.toISOString()),
          resend_count: 8,
          receipt_retry_at: start.toISOString(),
        };
        await writeJsonSecure(file, [item]);
        const queue = new ConsentQueue(file);
        await queue.load();
        let nowMs = startMs + 9 * 60_000 + beforeCapMs;
        let sends = 0;
        const deps = {
          selfAddress: TEST_OWNER_ADDRESS,
          privateKey: TEST_OWNER_KEY,
          queue,
          send: async () => {
            sends += 1;
            throw new Error("fixed offline transport");
          },
          appendLedger: async () => {},
          now: () => new Date(nowMs),
        };
        await resendPendingReceipts(deps);
        assert.equal(sends, 0, "eighth retry must still wait for the capped backoff boundary");
        nowMs = startMs + 10 * 60_000;
        await resendPendingReceipts(deps);
        assert.equal(sends, 1, "eighth retry becomes due at the ten-minute cap");
      });
    }),
    { seed: propertySeed(115005), numRuns: 8 }
  );
});

test("wave115d: refreshed receipt grant is never sent unless the refreshed outbox was durably persisted", async () => {
  const builtAt = new Date("2026-01-01T00:00:00.000Z");
  const params = { to: "owner@example.com" };
  const base = buildGrant({
    owner: OWNER,
    audience: REQUESTER,
    requestId: "req-wave115d-refresh",
    scope: "gmail.send",
    constraints: { date_from: "", date_to: "" },
    payload: params,
    now: builtAt,
  });
  const signature = await signGrant(base, OWNER_KEY);
  const resultSignature = await signActionResult(
    {
      grant_id: base.grant_id,
      request_id: "req-wave115d-refresh",
      params_hash: base.payload_hash,
      status: "executed",
      summary: "fixed seed",
    },
    OWNER_KEY
  );
  const outbox = encodeEnvelope({
    kind: "action_result",
    request_id: "req-wave115d-refresh",
    to: REQUESTER,
    grant: base,
    signature,
    params_hash: base.payload_hash,
    status: "executed",
    summary: "fixed seed",
    result_signature: resultSignature,
  });
  const item = { ...consentItem(outbox, builtAt.toISOString()), request_id: "req-wave115d-refresh", params };
  let sends = 0;
  const unpersistedQueue = {
    get: () => item,
    transition: async () => null,
    patchUncertainReceipt: async () => null,
  } as unknown as ConsentQueue;

  await assert.rejects(
    resendReceipt(item.request_id, {
      selfAddress: OWNER,
      privateKey: OWNER_KEY,
      queue: unpersistedQueue,
      send: async () => {
        sends += 1;
      },
      appendLedger: async () => {},
      now: () => new Date(FIXED_NOW),
    }),
    /receipt_outbox_not_persisted/
  );
  assert.equal(sends, 0, "a refreshed grant must not cross the network before queue persistence succeeds");
});
