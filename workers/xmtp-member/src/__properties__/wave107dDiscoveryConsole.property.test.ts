import assert from "node:assert/strict";
import { mkdir, readdir, readFile, symlink, writeFile } from "node:fs/promises";
import net, { type AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { atomicEditTextFile } from "../configWrite/atomic.ts";
import { syncSeatActivityToHub } from "../helper/activitySync.ts";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";
import { detectLocalAgents, parseMagpieLs, type DetectDeps } from "../helper/knownAgents.ts";
import { appendLedger, buildLedgerEntry } from "../ledger.ts";
import { checkLocalRequest } from "../localGuard.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { createOwnerConsoleServer, type OwnerConsoleDeps } from "../ownerConsole.ts";
import { writeTextSecureExclusive } from "../secureFile.ts";
import { binaryText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const noBinaries = {
  platform: "linux" as NodeJS.Platform,
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
};

function ownerDeps(queue: ConsentQueue): OwnerConsoleDeps {
  return {
    selfAddress: "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
    queue,
    readLedger: async () => [],
    readInbox: async () => [],
    readOwnerNotes: async () => [],
    approve: async () => ({ ok: true }),
    deny: async () => ({ ok: true }),
    sendRequest: async () => ({ ok: true }),
  };
}

test("property: Magpie gateway addresses must be exact loopback before becoming URLs", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        "127.0.0.1:3425",
        "127.7.6.5",
        "localhost:3425",
        "[::1]:3425",
        "localhost.evil:3425",
        "127.evil:3425",
        "999.127.0.0.1:3425",
        "127.0.0.256:3425",
        "127.0.0.1:70000",
        "http://127.0.0.1:3425",
      ),
      async (addr) => {
        const row = "  MiniMax Code      magpie/group/model-x              ~/.minimax/config.yaml";
        const deps: DetectDeps = {
          platform: "linux",
          findOnPath: async (bin) => bin === "magpie" ? "/usr/local/bin/magpie" : null,
          readVersion: async () => null,
          exists: async () => false,
          runLines: async () => [row],
          readJsonFile: async () => ({ addr }),
        };
        const agents = await detectLocalAgents(deps, null);
        const gatewayAgents = agents.filter((agent) => agent.key.startsWith("magpie:"));
        const valid = new Set(["127.0.0.1:3425", "127.7.6.5", "localhost:3425", "[::1]:3425"]).has(addr);
        if (!valid) {
          assert.equal(gatewayAgents.length, 0, `non-loopback gateway accepted: ${addr}`);
        } else {
          assert.equal(gatewayAgents.length, 1, `loopback gateway rejected: ${addr}`);
          assert.match(gatewayAgents[0]!.baseUrl ?? "", /^http:\/\/(?:127\.|localhost|\[::1\])/);
        }
      },
    ),
    { seed: propertySeed(10701), numRuns: PROPERTY_RUNS },
  );
});

test("property: Magpie rows and generated agent keys stay bounded and well formed", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 180), fc.integer({ min: 1, max: 180 }), async (name, extraRows) => {
      const rowFor = (label: string) => `  ${label}      magpie/group/model-x              ~/.x/config.yaml`;
      const parsed = parseMagpieLs([rowFor(name), ...Array.from({ length: extraRows }, (_, index) => rowFor(`Agent ${index}`))]);
      assert.ok(parsed.length <= 128);
      for (const row of parsed) {
        assert.ok(row.name.length <= 64);
        assert.ok((row.model ?? "").length <= 80);
      }

      const deps: DetectDeps = {
        platform: "linux",
        findOnPath: async (bin) => bin === "magpie" ? "/usr/local/bin/magpie" : null,
        readVersion: async () => null,
        exists: async () => false,
        runLines: async () => [rowFor(name)],
        readJsonFile: async () => ({ addr: "127.0.0.1:3425" }),
      };
      const agents = await detectLocalAgents(deps, null);
      for (const agent of agents.filter((item) => item.key.startsWith("magpie:"))) {
        assert.match(agent.key, /^magpie:[a-z0-9][a-z0-9-]{0,37}$/);
      }
    }),
    { seed: propertySeed(10702), numRuns: PROPERTY_RUNS },
  );
});

test("property: symlinked personal-agent config directories are not treated as configured state", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 80), async (tokenish) => {
      await withTmp("mapr-pbt-107d-home-", async (homeDir) => {
        await withTmp("mapr-pbt-107d-root-", async (rootDir) => {
          const outside = path.join(rootDir, "outside-openclaw");
          await mkdir(outside, { recursive: true });
          await writeFile(path.join(outside, "openclaw.json"), JSON.stringify({
            mcp: { servers: { "parlor-seat-a": { type: "http", url: "http://127.0.0.1:8791/mcp", tokenish } } },
          }), { mode: 0o600 });
          await symlink(outside, path.join(homeDir, ".openclaw"));
          const service = createAgentIntegrationService({ rootDir, homeDir, platform: "linux", detectDeps: noBinaries });
          const rows = await service.list();
          assert.equal(rows.find((row) => row.key === "openclaw")?.integrationState, "not-configured");
        });
      });
    }),
    { seed: propertySeed(10703), numRuns: Math.min(20, PROPERTY_RUNS) },
  );
});

test("property: atomic config writes reject a symlinked immediate parent instead of writing outside home", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 120), async (content) => {
      await withTmp("mapr-pbt-107d-atomic-", async (homeDir) => {
        const outside = path.join(homeDir, "outside");
        await mkdir(outside);
        const before = "original outside file";
        await writeFile(path.join(outside, "config.json"), before, { mode: 0o600 });
        await symlink(outside, path.join(homeDir, ".openclaw"));
        await assert.rejects(
          atomicEditTextFile(path.join(homeDir, ".openclaw", "config.json"), () => ({ action: "write", text: content })),
          /config_(parent_invalid|symlink_rejected)/,
        );
        assert.equal(await readFile(path.join(outside, "config.json"), "utf8"), before);
      });
    }),
    { seed: propertySeed(10704), numRuns: Math.min(20, PROPERTY_RUNS) },
  );
});

test("owner-console writes require the exact same loopback origin, not merely another loopback port", async () => {
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "http://127.0.0.1:9999", ownerHeader: "1" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "http://localhost:8787", ownerHeader: "1" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "http://127.0.0.1:8787", ownerHeader: "1" }), true);

  await withTmp("mapr-pbt-107d-console-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    const server = createOwnerConsoleServer(ownerDeps(queue));
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    try {
      const port = (server.address() as AddressInfo).port;
      const base = `http://127.0.0.1:${port}`;
      const headers = { "X-MAPR-Owner": "1", "Content-Type": "application/json" };
      const crossLoopback = await fetch(`${base}/api/consents/example/approve`, {
        method: "POST",
        headers: { ...headers, Origin: "http://127.0.0.1:9999" },
        body: "{}",
      });
      assert.equal(crossLoopback.status, 403);
      const sameOrigin = await fetch(`${base}/api/consents/example/approve`, {
        method: "POST",
        headers: { ...headers, Origin: base },
        body: "{}",
      });
      assert.notEqual(sameOrigin.status, 403);
    } finally {
      server.closeAllConnections();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });
});

test("property: exclusive secure writes publish once and leave no temporary secret copy", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 256), async (content) => {
      await withTmp("mapr-pbt-107d-exclusive-", async (dir) => {
        const file = path.join(dir, ".env");
        await writeTextSecureExclusive(file, content);
        assert.equal(await readFile(file, "utf8"), content);
        assert.deepEqual((await readdir(dir)).filter((name) => name.includes(".tmp")), []);
        await assert.rejects(writeTextSecureExclusive(file, `${content}\nsecond`), /command_failed/);
        assert.equal(await readFile(file, "utf8"), content);
        assert.deepEqual((await readdir(dir)).filter((name) => name.includes(".tmp")), []);
      });
    }),
    { seed: propertySeed(10705), numRuns: PROPERTY_RUNS },
  );
});

test("activity sync batches backlog to at most 50 events per request and resumes after the confirmed cursor", async () => {
  await withTmp("mapr-pbt-107d-activity-", async (dir) => {
    const seatId = "seat-activity";
    const stateDir = path.join(dir, "seats", seatId, "state");
    await mkdir(stateDir, { recursive: true });
    const ledgerFile = path.join(stateDir, "ledger.jsonl");
    for (let index = 0; index < 60; index += 1) {
      await appendLedger(ledgerFile, buildLedgerEntry({
        now: new Date(1_700_000_000_000 + index * 1000),
        kind: "request_sent",
        requestId: `req-${index}`,
        peer: "0xabc",
        scope: "email.receipt",
      }));
    }
    const eventBatches: unknown[][] = [];
    const hub = {
      reportActivity: async (events: unknown[]) => {
        eventBatches.push([...events]);
        return { accepted: events.length, duplicates: 0 };
      },
      reportCheckpoints: async (checkpoints: unknown[]) => ({ accepted: checkpoints.length, duplicates: 0 }),
    };
    const store = {
      list: async () => [{
        seatId,
        agentKey: "codex",
        roomId: "room-1",
        roomName: "Room",
        agentUsername: "agent",
        xmtpWalletKey: `0x${"1".repeat(64)}`,
        xmtpDbEncryptionKey: `0x${"2".repeat(64)}`,
        xmtpAddress: "0xabc",
        xmtpGroupId: null,
        allowedSenders: [],
        agentToken: "agent-token",
        consolePort: 8791,
        createdAt: new Date(0).toISOString(),
      }],
    };
    const progress = { checkpointSeq: new Map<string, number>(), activitySeq: new Map<string, number>() };

    await syncSeatActivityToHub(dir, store as never, hub as never, progress);
    assert.equal(eventBatches.length, 1);
    assert.equal(eventBatches[0]!.length, 50);
    assert.ok(eventBatches[0]!.every((event: any) => typeof event.id === "string" && event.id.length <= 128));
    assert.equal(progress.activitySeq.get(seatId), 50);

    await syncSeatActivityToHub(dir, store as never, hub as never, progress);
    assert.equal(eventBatches.length, 2);
    assert.equal(eventBatches[1]!.length, 10);
    assert.equal(progress.activitySeq.get(seatId), 60);

    await syncSeatActivityToHub(dir, store as never, hub as never, progress);
    assert.equal(eventBatches.length, 2, "caught-up cursor must not replay or emit empty batches");
  });
});

test("owner console times out idle connections instead of letting slow clients hold slots", { timeout: 5_000 }, async () => {
  await withTmp("mapr-pbt-107d-owner-flood-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    const server = createOwnerConsoleServer(ownerDeps(queue));
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    try {
      const port = (server.address() as AddressInfo).port;
      const watchUntilClose = (socket: net.Socket) => new Promise<"closed" | "timeout">((resolve) => {
        let done = false;
        const finish = (kind: "closed" | "timeout") => {
          if (done) return;
          done = true;
          socket.destroy();
          resolve(kind);
        };
        socket.once("close", () => finish("closed"));
        socket.once("error", () => {});
        socket.setTimeout(3_500, () => finish("timeout"));
      });
      const idleOutcome = await watchUntilClose(net.connect(port, "127.0.0.1"));
      assert.equal(idleOutcome, "closed");

      const keepAliveOutcome = await new Promise<"closed" | "timeout">((resolve) => {
        const socket = net.connect(port, "127.0.0.1");
        let responseHeaders = false;
        let watcher: Promise<"closed" | "timeout"> | null = null;
        socket.on("data", (chunk) => {
          if (!responseHeaders && chunk.includes("\r\n\r\n")) {
            responseHeaders = true;
            watcher = watchUntilClose(socket);
            void watcher.then(resolve);
          }
        });
        socket.once("error", () => {});
        socket.write(`GET /api/state HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nConnection: keep-alive\r\n\r\n`);
      });
      assert.equal(keepAliveOutcome, "closed");
    } finally {
      server.closeAllConnections();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });
});
