import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { writeFile } from "node:fs/promises";
import path from "node:path";
import { runCli } from "../cli.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { engineConfigFromEnv } from "../engines/index.ts";
import { isAllowedOpenAiBaseUrl, openAiCompatibleEngine } from "../engines/httpEngines.ts";
import type { TaskEnvelope } from "../envelope.ts";
import { handleEnvelope, inboundTaskRoundClaimKey, type HandleEnvelopeDeps } from "../handleEnvelope.ts";
import { OutgoingRequests } from "../outgoingRequests.ts";
import { normalizePolicy } from "../policy.ts";
import { RoomInbox } from "../roomInbox.ts";
import { propertySeed, withTmp } from "./propertyTestUtils.ts";

const SELF = "0x2222222222222222222222222222222222222222";
const REQUESTER = "0x1111111111111111111111111111111111111111";
const PEER = "0x3333333333333333333333333333333333333333";

function taskEnvelope(requestId: string, round: number): TaskEnvelope {
  return {
    kind: "task",
    request_id: requestId,
    to: SELF,
    goal: "finish the bounded task",
    acceptance: ["done"],
    round,
  };
}

async function taskHarness(dir: string) {
  const inbox = await RoomInbox.open(path.join(dir, "room-inbox.json"));
  const executions: { requestId: string; round: number }[] = [];
  const deps: HandleEnvelopeDeps = {
    selfAddress: SELF,
    policy: normalizePolicy({ allow: { [REQUESTER]: ["task.run"] } }),
    queue: new ConsentQueue(path.join(dir, "consents.json")),
    completeModel: async () => {
      executions.push({ requestId: currentRequestId, round: currentRound });
      return "done";
    },
    send: async () => {},
    appendLedger: async () => {},
    storeDisclosure: async () => true,
    claimInboundTask: (task) => inbox.claim(`inbound-task:${task.request_id}`),
    claimInboundTaskRound: (task) => inbox.claim(inboundTaskRoundClaimKey(task)),
    now: () => new Date("2026-12-14T00:00:00.000Z"),
  };
  let currentRequestId = "";
  let currentRound = 0;
  const runTask = (requestId: string, round: number) => {
    currentRequestId = requestId;
    currentRound = round;
    return handleEnvelope({ envelope: taskEnvelope(requestId, round), sender: REQUESTER, conversationId: "group-1" }, deps);
  };
  return { runTask, executions };
}

function outboundRecord(overrides: Record<string, unknown> = {}) {
  return {
    request_id: "request-1",
    to: PEER,
    kind: "data",
    scope: "calendar.free_busy",
    created_at: "2026-11-19T12:00:00.000Z",
    expires_at: "2099-01-01T00:00:00.000Z",
    ...overrides,
  };
}

function cliEngineEnv(overrides: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  return {
    MEMBER_AGENT_KIND: "claude-code",
    MEMBER_AGENT_BIN: "/usr/bin/claude",
    MEMBER_AGENT_SANDBOX_DIR: "/tmp/mapr-wave163d-sandbox",
    MEMBER_AGENT_MODEL: "sonnet",
    ...overrides,
  };
}

function openAiEngineEnv(overrides: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  return {
    MEMBER_AGENT_KIND: "openai-compatible",
    MEMBER_AGENT_BASE_URL: "https://api.example/v1",
    MEMBER_AGENT_API_KEY: "api-key",
    MEMBER_AGENT_MODEL: "model-1",
    ...overrides,
  };
}

async function runJsonCli(args: string[]): Promise<{ code: number; stdout: string; stderr: string }> {
  const stdout: string[] = [];
  const stderr: string[] = [];
  const code = await runCli([...args, "--json"], {
    stdout: (message) => stdout.push(message),
    stderr: (message) => stderr.push(message),
  });
  return { code, stdout: stdout.join(""), stderr: stderr.join("") };
}

async function startOwnerApi(): Promise<{ server: Server; port: number; hits: string[] }> {
  const hits: string[] = [];
  const server = createServer((req, res) => {
    hits.push(req.url || "");
    res.statusCode = 200;
    res.setHeader("content-type", "application/json");
    res.end("{}");
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  return { server, port: (server.address() as AddressInfo).port, hits };
}

async function closeServer(server: Server): Promise<void> {
  server.closeAllConnections();
  await new Promise<void>((resolve) => server.close(() => resolve()));
}

test("wave163d property: distinct retry rounds each execute once and same-round redelivery stays duplicate", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.stringMatching(/^[a-z][a-z0-9:._-]{4,24}$/),
      fc.uniqueArray(fc.integer({ min: 1, max: 6 }), { minLength: 2, maxLength: 4 }),
      async (requestId, rounds) => {
        await withTmp("mapr-w163d-retry-rounds-", async (dir) => {
          const harness = await taskHarness(dir);
          for (const round of rounds) {
            assert.equal(await harness.runTask(requestId, round), "task_executed");
          }
          assert.equal(harness.executions.length, rounds.length);
          assert.deepEqual(harness.executions.map((item) => item.round), rounds);
          for (const round of rounds) {
            assert.equal(await harness.runTask(requestId, round), "duplicate");
          }
          assert.equal(harness.executions.length, rounds.length);
        });
      }
    ),
    { seed: propertySeed(16301), numRuns: 8 }
  );
});

test("wave163d property: retry-round dedupe survives a durable inbox restart", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.stringMatching(/^[a-z][a-z0-9._-]{4,20}$/),
      fc.integer({ min: 2, max: 6 }),
      async (requestId, round) => {
        await withTmp("mapr-w163d-retry-restart-", async (dir) => {
          const first = await taskHarness(dir);
          assert.equal(await first.runTask(requestId, round), "task_executed");
          const reopened = await taskHarness(dir);
          assert.equal(await reopened.runTask(requestId, round), "duplicate");
          assert.equal(reopened.executions.length, 0);
          const nextRound = round === 6 ? 5 : round + 1;
          assert.equal(await reopened.runTask(requestId, nextRound), "task_executed");
          assert.deepEqual(reopened.executions, [{ requestId, round: nextRound }]);
        });
      }
    ),
    { seed: propertySeed(16302), numRuns: 8 }
  );
});

test("wave163d boundary: retry claim keys cannot collide with first-round request-id claims", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.stringMatching(/^[a-z][a-z0-9._-]{3,16}$/),
      fc.integer({ min: 2, max: 6 }),
      async (baseId, round) => {
        await withTmp("mapr-w163d-claim-collision-", async (dir) => {
          const collidingFirstRoundId = JSON.stringify([baseId, round]);
          const harness = await taskHarness(dir);
          assert.equal(await harness.runTask(collidingFirstRoundId, 1), "task_executed");
          assert.equal(await harness.runTask(baseId, round), "task_executed");
          assert.deepEqual(
            harness.executions,
            [
              { requestId: collidingFirstRoundId, round: 1 },
              { requestId: baseId, round },
            ]
          );
        });
      }
    ),
    { seed: propertySeed(16303), numRuns: 8 }
  );
});

test("wave163d property: outbound registry rejects impossible persisted timestamps", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        { created_at: "2026-02-31T00:00:00.000Z" },
        { expires_at: "2026-01-01T24:00:00.000Z" },
        { responded_at: "2026-04-31T00:00:00.000Z" },
        { created_at: "2026-11-19T12:60:00.000Z" }
      ),
      async (override) => {
        await withTmp("mapr-w163d-outgoing-time-", async (dir) => {
          const file = path.join(dir, "outgoing.json");
          await writeFile(file, JSON.stringify([outboundRecord(override)]));
          await assert.rejects(new OutgoingRequests(file).load(), /corrupt/i);
        });
      }
    ),
    { seed: propertySeed(16304), numRuns: 4 }
  );
});

test("wave163d property: outbound registry accepts strict RFC3339 timestamps", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 12 }),
      fc.integer({ min: 1, max: 28 }),
      fc.integer({ min: 0, max: 23 }),
      fc.integer({ min: 0, max: 59 }),
      fc.integer({ min: 0, max: 59 }),
      fc.integer({ min: 0, max: 999 }),
      fc.constantFrom("Z", "+05:30", "-08:00"),
      async (month, day, hour, minute, second, millisecond, zone) => {
        const pad = (value: number, width = 2) => String(value).padStart(width, "0");
        const stamp = `2026-${pad(month)}-${pad(day)}T${pad(hour)}:${pad(minute)}:${pad(second)}.${pad(millisecond, 3)}${zone}`;
        await withTmp("mapr-w163d-outgoing-valid-time-", async (dir) => {
          const file = path.join(dir, "outgoing.json");
          await writeFile(file, JSON.stringify([outboundRecord({ created_at: stamp, expires_at: stamp })]));
          const registry = new OutgoingRequests(file);
          await registry.load();
          assert.equal(registry.get("request-1")?.created_at, stamp);
        });
      }
    ),
    { seed: propertySeed(16305), numRuns: 12 }
  );
});

test("wave163d property: outbound registry rejects hidden or control text in persisted identifiers", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("\u200b", "\u200e", "\u2028", "\ufeff", "\u0007"),
      fc.constantFrom("request_id", "scope", "params_hash", "response_grant_id"),
      async (hidden, field) => {
        const visibleBase = field === "scope" ? "calendar.free_busy" : field === "params_hash" ? "0".repeat(64) : "visible-id";
        const poisoned = `${visibleBase.slice(0, 4)}${hidden}${visibleBase.slice(4)}`;
        await withTmp("mapr-w163d-outgoing-hidden-id-", async (dir) => {
          const file = path.join(dir, "outgoing.json");
          await writeFile(file, JSON.stringify([outboundRecord({
            params_hash: "0".repeat(64),
            responded_at: "2026-11-19T12:01:00.000Z",
            response_grant_id: "grant-1",
            [field]: poisoned,
          })]));
          await assert.rejects(new OutgoingRequests(file).load(), /corrupt/i);
        });
      }
    ),
    { seed: propertySeed(16306), numRuns: 20 }
  );
});

test("wave163d boundary: outbound registry still accepts ordinary visible Unicode identifiers", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("request-任务-1", "REQ_Ab.123", "请求-42"), async (requestId) => {
      await withTmp("mapr-w163d-outgoing-visible-id-", async (dir) => {
        const file = path.join(dir, "outgoing.json");
        await writeFile(file, JSON.stringify([outboundRecord({ request_id: requestId })]));
        const registry = new OutgoingRequests(file);
        await registry.load();
        assert.equal(registry.get(requestId)?.request_id, requestId);
      });
    }),
    { seed: propertySeed(16307), numRuns: 3 }
  );
});

test("wave163d property: engine timeout accepts only bounded decimal integer text", () => {
  fc.assert(
    fc.property(fc.constantFrom("1", "000100", "120000", "900000", "01", "0x10", "1e5", "+10", "1.0", "900001"), (raw) => {
      const env = {
        MEMBER_AGENT_KIND: "webhook",
        MEMBER_AGENT_WEBHOOK_URL: "https://hooks.example/ask",
        MEMBER_AGENT_WEBHOOK_SECRET: "secret",
        MEMBER_AGENT_TIMEOUT_MS: raw,
      };
      const valid = /^\d+$/.test(raw) && Number(raw) >= 1 && Number(raw) <= 900_000;
      if (valid) {
        assert.equal(engineConfigFromEnv(env)?.timeoutMs, Number(raw));
      } else {
        assert.throws(() => engineConfigFromEnv(env), /MEMBER_AGENT_TIMEOUT_MS/);
      }
    }),
    { seed: propertySeed(16308), numRuns: 10 }
  );
});

test("wave163d property: engine configuration rejects invisible Unicode before spawning or connecting", () => {
  const cases = [
    { name: "MEMBER_AGENT_MODEL", good: "sonnet", env: cliEngineEnv() },
    { name: "MEMBER_AGENT_BIN", good: "/usr/bin/claude", env: cliEngineEnv() },
    { name: "MEMBER_AGENT_SANDBOX_DIR", good: "/tmp/mapr-wave163d-sandbox", env: cliEngineEnv() },
    { name: "MEMBER_AGENT_API_KEY", good: "api-key", env: openAiEngineEnv() },
    { name: "MEMBER_AGENT_BASE_URL", good: "https://api.example/v1", env: openAiEngineEnv() },
  ] as const;
  fc.assert(
    fc.property(
      fc.constantFrom(...cases),
      fc.constantFrom("\u200b", "\u200e", "\u2028", "\ufeff"),
      (testCase, hidden) => {
        assert.doesNotThrow(() => engineConfigFromEnv({ ...testCase.env, [testCase.name]: testCase.good }));
        const poisoned = `${testCase.good.slice(0, 3)}${hidden}${testCase.good.slice(3)}`;
        assert.throws(
          () => engineConfigFromEnv({ ...testCase.env, [testCase.name]: poisoned }),
          new RegExp(`invalid ${testCase.name}`)
        );
      }
    ),
    { seed: propertySeed(16309), numRuns: 20 }
  );
});

test("wave163d property: OpenAI-compatible base URLs reject query strings and fragments before endpoint concatenation", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("?", "#"),
      fc.stringMatching(/^[a-z0-9]{1,12}$/),
      async (marker, suffix) => {
        const baseUrl = `https://api.example/v1${marker}token=${suffix}`;
        assert.equal(isAllowedOpenAiBaseUrl(baseUrl), false);
        let fetched = false;
        const engine = openAiCompatibleEngine(
          { kind: "openai-compatible", baseUrl, apiKey: "key", model: "model", timeoutMs: 1_000 },
          (async () => {
            fetched = true;
            return Response.json({ choices: [{ message: { content: "unexpected" } }] });
          }) as typeof fetch
        );
        await assert.rejects(engine.reply({ prompt: "ping", signal: AbortSignal.timeout(100) }), /baseUrl/);
        assert.equal(fetched, false);
      }
    ),
    { seed: propertySeed(16310), numRuns: 10 }
  );
});

test("wave163d property: allowed OpenAI-compatible base URLs concatenate exactly one chat completions endpoint", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("", "/v1", "/proxy/v1"),
      fc.integer({ min: 0, max: 2 }),
      async (basePath, trailingSlashes) => {
        const baseUrl = `https://api.example${basePath}${"/".repeat(trailingSlashes)}`;
        assert.equal(isAllowedOpenAiBaseUrl(baseUrl), true);
        let seen = "";
        const engine = openAiCompatibleEngine(
          { kind: "openai-compatible", baseUrl, apiKey: "key", model: "model", timeoutMs: 1_000 },
          (async (input) => {
            seen = String(input);
            return Response.json({ choices: [{ message: { content: "ok" } }] });
          }) as typeof fetch
        );
        assert.equal(await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(100) }), "ok");
        assert.equal(seen, `https://api.example${basePath}/chat/completions`);
      }
    ),
    { seed: propertySeed(16311), numRuns: 9 }
  );
});

test("wave163d property: CLI approval ids reject invisible Unicode before any owner API call", async () => {
  const { server, port, hits } = await startOwnerApi();
  try {
    await fc.assert(
      fc.asyncProperty(
        fc.constantFrom("approve", "deny"),
        fc.constantFrom("\u200b", "\u200e", "\u2028", "\ufeff"),
        async (action, hidden) => {
          hits.length = 0;
          const id = `consent-${hidden}-1`;
          const result = await runJsonCli([action, id, "--port", String(port)]);
          assert.equal(result.code, 1);
          assert.deepEqual(JSON.parse(result.stderr), { ok: false, reason: "invalid_consent_id" });
          assert.deepEqual(hits, []);
        }
      ),
      { seed: propertySeed(16312), numRuns: 8 }
    );
  } finally {
    await closeServer(server);
  }
});

test("wave163d property: CLI approval ids with ordinary visible Unicode still reach the local owner API", async () => {
  const { server, port, hits } = await startOwnerApi();
  try {
    await fc.assert(
      fc.asyncProperty(
        fc.constantFrom("approve", "deny"),
        fc.constantFrom("任务-1", "REQ_Ab.123", "请求-42"),
        async (action, id) => {
          hits.length = 0;
          const result = await runJsonCli([action, id, "--port", String(port)]);
          assert.equal(result.code, 0);
          assert.deepEqual(hits, [`/api/consents/${encodeURIComponent(id)}/${action}`]);
        }
      ),
      { seed: propertySeed(16313), numRuns: 6 }
    );
  } finally {
    await closeServer(server);
  }
});
