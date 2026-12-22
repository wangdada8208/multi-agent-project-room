import assert from "node:assert/strict";
import { chmod, mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { AccountStore } from "../accounts.ts";
import { GmailSendConnector } from "../connectors/gmailSend.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { DetectDeps } from "../helper/knownAgents.ts";
import { createSeatStore, SEAT_PORT_BASE, type SeatStore, type SeatSupervisor } from "../helper/seats.ts";
import { handleCreateSeat, type HelperServerDeps } from "../helper/server.ts";
import type { HelperConfig, LocalAgent, SeatGrant, SeatRecord, SeatView } from "../helper/types.ts";
import { createHelperRuntime } from "../helper/up.ts";
import { normalizePolicy } from "../policy.ts";
import { TriggerEngine, TriggerStore, type TriggerConfig } from "../triggers.ts";
import { propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

const HELPER_CONFIG: HelperConfig = {
  hubOrigin: "https://hub.example",
  helperId: "helper-wave124d",
  helperToken: "helper-token-wave124d",
  deviceName: "wave124d-device",
  ownerUserId: "owner-wave124d",
  ownerDisplayName: "Wave124D",
  manualAgents: [],
};

const CLAUDE: LocalAgent = {
  key: "claude-code",
  kind: "claude-code",
  displayName: "Claude Code",
  source: "detected",
  binaryPath: "/usr/bin/claude",
  loginState: "likely-ready",
};

function seatRecord(seatId: string, over: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "room",
    agentUsername: "agent",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "a".repeat(40),
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-01-01T00:00:00.000Z",
    ...over,
  };
}

function viewOf(record: SeatRecord, running: boolean): SeatView {
  return {
    seatId: record.seatId,
    agentKey: record.agentKey,
    roomId: record.roomId,
    roomName: record.roomName,
    xmtpAddress: record.xmtpAddress,
    consolePort: record.consolePort,
    status: running ? "running" : "stopped",
    lastError: null,
    error: null,
    pausedAt: record.pausedAt ?? null,
    responseMode: record.responseMode ?? "active",
    loopGuardPaused: false,
    consecutiveAgentTurns: 0,
    loopGuardLimit: 6,
  };
}

function fakeSupervisor(store: SeatStore, initiallyRunning: string[] = []) {
  const running = new Set(initiallyRunning);
  const calls = { starts: [] as string[], stops: [] as string[] };
  const supervisor: SeatSupervisor = {
    async start(seatId) { calls.starts.push(seatId); running.add(seatId); },
    async stop(seatId) { calls.stops.push(seatId); running.delete(seatId); },
    async stopAll() { running.clear(); },
    async views() { return (await store.list()).map((record) => viewOf(record, running.has(record.seatId))); },
  };
  return { calls, supervisor };
}

function grant(over: Partial<SeatGrant> = {}): SeatGrant {
  return {
    seat_id: "seat-abc",
    room_id: "room-1",
    room_name: "room",
    agent_user_id: "agent-user",
    agent_username: "agent",
    agent_token: "agent-token",
    xmtp_group_id: null,
    allowed_senders: [],
    ...over,
  };
}

function fakeHub(overrides: Partial<import("../helper/hubClient.ts").HubClient> = {}): import("../helper/hubClient.ts").HubClient {
  return {
    async pair() { throw new Error("pair not expected"); },
    async listRooms() { return []; },
    async createSeat() { return grant(); },
    async getSeat() { return { xmtp_group_id: null, group_status: "pending" }; },
    async refreshAgentToken() { return { agent_token: "next-token" }; },
    async deleteSeat() {},
    async heartbeat() { return { revoked: false, seats_to_stop: [] }; },
    async reportActivity() { return { accepted: 0, duplicates: 0 }; },
    async reportCheckpoints() { return { accepted: 0, duplicates: 0 }; },
    ...overrides,
  };
}

function helperDeps(store: SeatStore, supervisor: SeatSupervisor, over: Partial<HelperServerDeps> = {}): HelperServerDeps {
  return {
    version: "wave124d-test",
    config: () => HELPER_CONFIG,
    pair: async () => HELPER_CONFIG,
    hub: () => null,
    agents: async () => [CLAUDE],
    rescan: async () => [CLAUDE],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({ assistants: [], checkedAt: "2026-12-09T00:00:00.000Z" }),
    store,
    supervisor,
    ...over,
  };
}

test("wave124d: reusing a paused local seat must not resurrect the member process", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave124d-paused-seat-", async (dir) => {
        const store = createSeatStore(dir);
        const pausedAt = "2026-12-01T00:00:00.000Z";
        await store.save(seatRecord("seat-paused", { pausedAt, pausedSource: "local" }));
        const sup = fakeSupervisor(store);
        const hub = fakeHub();
        const deps = helperDeps(store, sup.supervisor, { hub: () => hub });

        const view = await handleCreateSeat(deps, { via: "local", room_id: "room-1", agent_key: "claude-code" }) as SeatView;

        assert.equal(view.status, "stopped");
        assert.deepEqual(sup.calls.starts, []);
        assert.equal((await store.get("seat-paused"))?.pausedAt, pausedAt);
        assert.equal((await store.get("seat-paused"))?.pausedSource, "local");
      });
    }),
    { seed: propertySeed(12401), numRuns: 1 }
  );
});

test("wave124d: a seat persistence failure after Hub admission compensates the Hub seat", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      const deleted: string[] = [];
      const failingStore: SeatStore = {
        async list() { return []; },
        async get() { return null; },
        async save() { throw new Error("disk_full_fixed_seed"); },
        async remove() {},
        async nextFreePort() { return SEAT_PORT_BASE; },
      };
      const sup = fakeSupervisor(failingStore);
      const hub = fakeHub({
        async deleteSeat(seatId) { deleted.push(seatId); },
      });
      const deps = helperDeps(failingStore, sup.supervisor, { hub: () => hub });

      await assert.rejects(
        handleCreateSeat(deps, { via: "local", room_id: "room-1", agent_key: "claude-code" }),
        /disk_full_fixed_seed/
      );
      assert.deepEqual(deleted, ["seat-abc"]);
    }),
    { seed: propertySeed(12402), numRuns: 1 }
  );
});

const EMPTY_DETECT: DetectDeps = {
  platform: "linux",
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
  hasBwrap: async () => false,
  hasDarwinSandbox: async () => false,
};

function idleSupervisor(): SeatSupervisor {
  return {
    async start() {},
    async stop() {},
    async stopAll() {},
    async views() { return []; },
  };
}

async function writePairedConfig(rootDir: string): Promise<void> {
  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);
  const file = path.join(rootDir, "helper.json");
  await writeFile(file, JSON.stringify(HELPER_CONFIG, null, 2), { encoding: "utf8", mode: 0o600 });
  await chmod(file, 0o600);
}

test("wave124d: manual agent config and secret materialize atomically when the secret directory is unusable", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave124d-manual-agent-", async (rootDir) => {
        await writePairedConfig(rootDir);
        await writeFile(path.join(rootDir, "agents"), "fixed seed blocker", { mode: 0o600 });
        const runtime = await createHelperRuntime({
          hubOrigin: "https://hub.example",
          rootDir,
          detectDeps: EMPTY_DETECT,
          supervisor: idleSupervisor(),
        });

        await assert.rejects(
          runtime.deps.addManualAgent!({
            kind: "openai-compatible",
            displayName: "Atomic Fixed Seed",
            baseUrl: "https://api.example.com/v1",
            model: "fixed-model",
            apiKey: "sk-fixed-seed",
          })
        );

        const persisted = JSON.parse(await readFile(path.join(rootDir, "helper.json"), "utf8")) as HelperConfig;
        assert.equal(persisted.manualAgents.length, 0);
        assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      });
    }),
    { seed: propertySeed(12403), numRuns: 1 }
  );
});

function cancellableJsonResponse(status: number, label: string, cancelled: string[]): Response {
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(JSON.stringify({ detail: `${label} fixed seed error` })));
      controller.close();
    },
    cancel() {
      cancelled.push(label);
    },
  });
  return new Response(stream, {
    status,
    headers: { "content-type": "application/json" },
  });
}

test("wave124d: gmail send closes the second 401 response body after token rotation", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave124d-gmail-cancel-", async (dir) => {
        const credentialPath = path.join(dir, "token.json");
        await writeFile(credentialPath, JSON.stringify({
          access_token: "old-fixed-token",
          refresh_token: "refresh-fixed-token",
          client_id: "fixed-client",
          client_secret: "fixed-secret",
        }), { mode: 0o600 });
        await chmod(credentialPath, 0o600);
        const cancelled: string[] = [];
        let sendPosts = 0;
        const fetchImpl = (async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url === "https://oauth2.googleapis.com/token") {
            return Response.json({ access_token: "new-fixed-token" });
          }
          if (url === "https://gmail.googleapis.com/gmail/v1/users/me/messages/send") {
            sendPosts += 1;
            return cancellableJsonResponse(401, sendPosts === 1 ? "first" : "second", cancelled);
          }
          throw new Error(`unexpected fetch ${url}`);
        }) as typeof fetch;

        const connector = new GmailSendConnector({ credentialPath, fetchImpl });
        const receipt = await connector.execute("gmail.send", {
          to: ["owner@example.com"],
          subject: "fixed",
          body: "fixed seed",
        });

        assert.equal(receipt.status, "failed");
        assert.equal(receipt.summary, "auth_required");
        assert.equal(sendPosts, 2);
        assert.deepEqual(cancelled, ["first", "second"]);
      });
    }),
    { seed: propertySeed(12404), numRuns: 1 }
  );
});

const TRIGGER_NOW = new Date("2026-12-01T00:00:00.000Z");
const TRIGGER_CONFIG: TriggerConfig = {
  id: "invoice-watch",
  enabled: true,
  account_id: "work-mail",
  query: "label:invoice",
  action: "gmail.send",
  action_params_template: {
    to: ["owner@example.com"],
    subject: "fixed {{external_event_id}}",
    body: "fixed seed {{trigger_id}}",
  },
  max_per_hour: 5,
  poll_interval_ms: 60_000,
};

test("wave124d: truncated Gmail query pagination fails closed instead of advancing the trigger cursor", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 4, max: 5 }), async (totalPages) => {
      await withTmp("mapr-wave124d-trigger-page-", async (dir) => {
        const credDir = path.join(dir, "credentials");
        await mkdir(credDir, { recursive: true, mode: 0o700 });
        const credentialFile = path.join(credDir, "work.json");
        await writeFile(credentialFile, JSON.stringify({ access_token: "tok-work-fixed" }), { mode: 0o600 });
        await chmod(credentialFile, 0o600);

        const accounts = new AccountStore(path.join(dir, "accounts.json"));
        await accounts.load();
        await accounts.add({ id: "work-mail", service: "gmail", label: "工作邮箱", cred_path: "work.json" });
        const triggers = new TriggerStore(path.join(dir, "triggers.json"));
        await triggers.add(TRIGGER_CONFIG);
        await triggers.updateState(TRIGGER_CONFIG.id, {
          last_poll_at: TRIGGER_NOW.toISOString(),
          last_history_id: "H0",
        });
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        let queryCalls = 0;
        const fetchImpl = (async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url.includes("/history?")) {
            return Response.json({
              historyId: "H-next",
              history: [{ id: "H1", messagesAdded: [{ message: { id: "m-overflow" } }] }],
            });
          }
          if (url.includes("/messages?") && url.includes("maxResults=500")) {
            queryCalls += 1;
            const pageToken = new URL(url).searchParams.get("pageToken");
            const page = pageToken ? Number(pageToken) : 1;
            return Response.json({
              messages: [{ id: `filter-page-${page}` }],
              ...(page < totalPages ? { nextPageToken: String(page + 1) } : {}),
            });
          }
          return Response.json({});
        }) as typeof fetch;
        const engine = new TriggerEngine({
          store: triggers,
          accounts,
          credDir,
          selfAddress: "0x" + "a".repeat(40),
          policy: normalizePolicy({}),
          queue,
          appendLedger: async () => {},
          approve: async () => ({ ok: false, reason: "not_expected" }),
          fetchImpl,
          now: () => TRIGGER_NOW,
        });

        const summary = await engine.pollDue();
        const state = triggers.get(TRIGGER_CONFIG.id);

        assert.equal(summary.failures, 1);
        assert.equal(queryCalls, 3);
        assert.equal(state?.last_history_id, "H0");
      });
    }),
    { seed: propertySeed(12405), numRuns: 2 }
  );
});
