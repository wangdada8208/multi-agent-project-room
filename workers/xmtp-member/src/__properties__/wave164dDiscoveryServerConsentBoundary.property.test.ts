import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import http from "node:http";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { expireDue } from "../consentActions.ts";
import { ConsentQueue, type ConsentStatus } from "../consentQueue.ts";
import { fetchHubGroupId, fetchHubSeatPeers, resolveGroupPlan } from "../groupPlan.ts";
import { detectLocalAgents, type DetectDeps } from "../helper/knownAgents.ts";
import { resolveInstallArtifact, validateDeviceLabel, MAX_DEVICE_LABEL_CHARS } from "../helper/pairingInstall.ts";
import { sanitizeAssistantDiscoveryReport } from "../helper/discoverAssistants.ts";
import { createHelperServer, type HelperServerDeps } from "../helper/server.ts";
import type { SeatStore, SeatSupervisor } from "../helper/seats.ts";
import type { HelperConfig } from "../helper/types.ts";
import { propertySeed } from "./propertyTestUtils.ts";

const TMP_ROOT = "/var/tmp/agent-work/tmp";

async function withWave164dTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(TMP_ROOT, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(TMP_ROOT, prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

async function writeArtifact(dir: string, version: string, content: string): Promise<void> {
  await writeFile(path.join(dir, `xmtp-member-${version}.tar.gz`), content);
}

function sha256Text(text: string): string {
  return createHash("sha256").update(text).digest("hex");
}

test("wave164d property: device labels reject generated invisible Unicode at interior positions", async () => {
  await fc.assert(
    fc.property(
      fc.constantFrom(
        "\u00ad", "\u061c", "\u200b", "\u200e", "\u200f", "\u202a", "\u202e",
        "\u2060", "\u2066", "\u2069", "\ufeff", "\u2028", "\u2029", "\ud800",
      ),
      fc.integer({ min: 1, max: 5 }),
      (control, position) => {
        const base = "Laptop";
        const label = `${base.slice(0, position)}${control}${base.slice(position)}`;
        assert.equal(validateDeviceLabel(label), undefined, `invisible U+${control.codePointAt(0)?.toString(16)} survived`);
      },
    ),
    { seed: propertySeed(16401), numRuns: 32 },
  );
});

test("wave164d boundary: meaningful joiners remain usable but invisible-only labels are rejected", () => {
  assert.equal(validateDeviceLabel("👨‍👩‍👧 的电脑"), "👨‍👩‍👧 的电脑");
  assert.equal(validateDeviceLabel("हिन्दी लेबल"), "हिन्दी लेबल");
  assert.equal(validateDeviceLabel("‍"), undefined);
  assert.equal(validateDeviceLabel("‌"), undefined);
  assert.equal(validateDeviceLabel("⁠"), undefined);
  assert.equal(validateDeviceLabel("界".repeat(MAX_DEVICE_LABEL_CHARS)), "界".repeat(MAX_DEVICE_LABEL_CHARS));
  assert.equal(validateDeviceLabel("界".repeat(MAX_DEVICE_LABEL_CHARS + 1)), undefined);
});

test("wave164d boundary: latest install artifact is used only when no versioned artifact exists", async () => {
  await withWave164dTmp("wave164d-artifact-only-latest-", async (dir) => {
    await writeArtifact(dir, "latest", "latest artifact");
    const artifact = await resolveInstallArtifact(dir);
    assert.equal(artifact?.version, "latest");
    assert.equal(artifact?.sha256, sha256Text("latest artifact"));
  });
});

test("wave164d property: newest numeric versioned install artifact beats latest", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.uniqueArray(
        fc.tuple(
          fc.integer({ min: 0, max: 20 }),
          fc.integer({ min: 0, max: 20 }),
          fc.integer({ min: 0, max: 20 }),
        ),
        { minLength: 1, maxLength: 4, selector: (parts) => parts.join(".") },
      ),
      async (versions) => {
        await withWave164dTmp("wave164d-artifact-order-", async (dir) => {
          for (const parts of versions) {
            await writeArtifact(dir, parts.join("."), `artifact ${parts.join(".")}`);
          }
          await writeArtifact(dir, "latest", "latest artifact");
          const artifact = await resolveInstallArtifact(dir);
          const expected = versions
            .map((parts) => parts.join("."))
            .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }))[0];
          assert.equal(artifact?.version, expected);
        });
      },
    ),
    { seed: propertySeed(16402), numRuns: 10 },
  );
});

test("wave164d property: impossible checkedAt calendar values fall back instead of rolling over", async () => {
  const fallback = "2026-01-02T03:04:05.000Z";
  await fc.assert(
    fc.property(
      fc.constantFrom(
        "2025-02-29T00:00:00Z",
        "2026-02-29T00:00:00Z",
        "2026-04-31T00:00:00Z",
        "2026-00-10T00:00:00Z",
        "2026-13-10T00:00:00Z",
        "2026-01-00T00:00:00Z",
        "2026-01-32T00:00:00Z",
        "2026-12-14T24:00:00Z",
        "2026-12-14T23:60:00Z",
        "2026-12-14T23:59:60Z",
      ),
      (checkedAt) => {
        const report = sanitizeAssistantDiscoveryReport({ schemaVersion: 1, checkedAt, assistants: [] }, fallback);
        assert.equal(report.checkedAt, fallback, `${checkedAt} was accepted or rolled over`);
      },
    ),
    { seed: propertySeed(16403), numRuns: 20 },
  );
});

test("wave164d property: valid checkedAt ISO timestamps survive unchanged", async () => {
  await fc.assert(
    fc.property(
      fc.date({ min: new Date("2024-01-01T00:00:00.000Z"), max: new Date("2028-12-31T23:59:59.999Z") }),
      (date) => {
        const checkedAt = date.toISOString();
        const report = sanitizeAssistantDiscoveryReport({ schemaVersion: 1, checkedAt, assistants: [] }, "2024-01-01T00:00:00.000Z");
        assert.equal(report.checkedAt, checkedAt);
      },
    ),
    { seed: propertySeed(16404), numRuns: 16 },
  );
});

test("wave164d property: expireDue counts expired pending and approved consents", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("pending" as const, "approved" as const), async (initialStatus) => {
      await withWave164dTmp("wave164d-consent-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "queue.json"));
        const baseItem = {
          request_id: "wave164d-expiry",
          requester: "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          conversation_id: "conversation-1",
          scope: "gmail.send",
          purpose: "send mail",
          constraints: { date_from: "", date_to: "" },
          created_at: "2026-01-01T00:00:00.000Z",
          kind: "action" as const,
          params: {},
          params_hash: "0".repeat(64),
          expires_at: "2026-01-01T00:01:00.000Z",
        };
        assert.equal(await queue.add(baseItem), "added");
        if (initialStatus === "approved") {
          assert.equal((await queue.claim(baseItem.request_id, "approved", new Date("2026-01-01T00:00:30.000Z")))?.status, "approved");
        }
        const count = await expireDue({
          selfAddress: "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
          privateKey: `0x${"1".repeat(64)}`,
          queue,
          send: async () => {},
          appendLedger: async () => {},
          now: () => new Date("2026-01-01T00:02:00.000Z"),
        });
        assert.equal(count, 1, `${initialStatus} expiry changed state but was not counted`);
        assert.equal(queue.get(baseItem.request_id)?.status, "expired" satisfies ConsentStatus);
      });
    }),
    { seed: propertySeed(16405), numRuns: 4 },
  );
});

function magpieDeps(rows: string[]): DetectDeps {
  return {
    platform: "linux",
    findOnPath: async (binary) => binary === "magpie" ? "/fake/bin/magpie" : null,
    readVersion: async () => null,
    exists: async () => true,
    runLines: async () => rows,
    readJsonFile: async () => ({ addr: "127.0.0.1:17890" }),
  };
}

function magpieRow(name: string, configPath: string): string {
  return `${name}  magpie/server/model  ${configPath}`;
}

test("wave164d boundary: duplicate and colliding Magpie rows never emit duplicate agent keys", async () => {
  const agents = await detectLocalAgents(magpieDeps([
    magpieRow("Foo Agent", "~/foo.json"),
    magpieRow("Foo Agent", "~/foo-copy.json"),
    magpieRow("foo-agent", "~/foo-colliding.json"),
  ]), null);
  const magpieAgents = agents.filter((agent) => agent.key.startsWith("magpie:"));
  assert.equal(magpieAgents.length, 1);
  assert.equal(new Set(magpieAgents.map((agent) => agent.key)).size, magpieAgents.length);
});

test("wave164d property: generated repeated Magpie rows keep emitted agent keys unique", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 4 }),
      fc.constantFrom("Foo Agent", "foo-agent", "Foo   Agent"),
      async (repetitions, collidingName) => {
        const rows = [
          magpieRow("Foo Agent", "~/foo.json"),
          ...Array.from({ length: repetitions }, (_, index) => magpieRow(collidingName, `~/collision-${index}.json`)),
        ];
        const agents = await detectLocalAgents(magpieDeps(rows), null);
        const keys = agents.filter((agent) => agent.key.startsWith("magpie:")).map((agent) => agent.key);
        assert.equal(new Set(keys).size, keys.length, `duplicate keys: ${keys.join(",")}`);
      },
    ),
    { seed: propertySeed(16406), numRuns: 12 },
  );
});

test("wave164d property: discovered text drops repeated-slash POSIX paths and UNC paths", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("path=", "at:", "at '", "x "),
      fc.integer({ min: 1, max: 4 }),
      fc.constantFrom("posix" as const, "unc" as const),
      async (prefix, slashCount, kind) => {
        const pathText = kind === "posix"
          ? `${"/".repeat(slashCount)}home/alice/private`
          : `${"\\".repeat(Math.max(2, slashCount))}server\\share\\alice`;
        const deps: DetectDeps = {
          platform: "linux",
          findOnPath: async (binary) => binary === "claude" ? "/fake/bin/claude" : null,
          readVersion: async () => `2.1.0 ${prefix}${pathText}`,
          exists: async () => true,
        };
        const agents = await detectLocalAgents(deps, null);
        assert.equal(agents.find((agent) => agent.key === "claude-code")?.version, undefined, `${kind} path survived`);

        const relativeDeps: DetectDeps = {
          ...deps,
          readVersion: async () => "custom group/model 2.1.0",
        };
        const relative = await detectLocalAgents(relativeDeps, null);
        assert.equal(relative.find((agent) => agent.key === "claude-code")?.version, "custom group/model 2.1.0");
      },
    ),
    { seed: propertySeed(16407), numRuns: 16 },
  );
});

test("wave164d property: malformed XMTP group ids fail closed in group planning", async () => {
  await fc.assert(
    fc.property(
      fc.constantFrom(
        "bad group", "bad\u202egroup", "bad\tgroup", `x${"x".repeat(128)}`,
        "-leading", "trailing?", "bad/group?", "bad\\group", "bad group ",
      ),
      fc.constantFrom("env" as const, "hub" as const),
      (badId, source) => {
        assert.throws(
          () => resolveGroupPlan({
            envGroupId: source === "env" ? badId : undefined,
            hubGroupId: source === "hub" ? badId : null,
            peerAddresses: [],
          }),
          /invalid_xmtp_group_id/,
        );
      },
    ),
    { seed: propertySeed(16408), numRuns: 18 },
  );
});

test("wave164d property: valid XMTP group ids preserve env-then-hub priority", async () => {
  const first = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789".split(""));
  const rest = fc.array(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:/+=_-".split("")), { maxLength: 24 });
  const idArb = fc.tuple(first, rest).map(([head, tail]) => `${head}${tail.join("")}`);
  await fc.assert(
    fc.property(idArb, idArb, (envId, hubId) => {
      assert.deepEqual(
        resolveGroupPlan({ envGroupId: ` ${envId} `, hubGroupId: hubId, peerAddresses: [] }),
        { action: "use", groupId: envId, source: "env" },
      );
      assert.deepEqual(
        resolveGroupPlan({ hubGroupId: ` ${hubId} `, peerAddresses: [] }),
        { action: "use", groupId: hubId, source: "hub" },
      );
    }),
    { seed: propertySeed(16409), numRuns: 16 },
  );
});

test("wave164d property: invisible Unicode in Hub room ids is rejected before any network fetch", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("\u200b", "\u202e", "\u2060", "\ufeff"), async (control) => {
      let fetches = 0;
      const fetchImpl = (async () => {
        fetches += 1;
        return Response.json({});
      }) as typeof fetch;
      const input = { hubBaseUrl: "http://hub.test", hubRoomId: `room${control}1`, hubToken: "token", fetchImpl };
      await assert.rejects(fetchHubGroupId(input), /invalid_hub_room_id/);
      await assert.rejects(fetchHubSeatPeers(input), /invalid_hub_room_id/);
      assert.equal(fetches, 0);
    }),
    { seed: propertySeed(16413), numRuns: 8 },
  );
});

test("wave164d property: malformed Hub room binding JSON is rejected instead of treated as unbound", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        {},
        { room: {} },
        { room: { id: "room-1" } },
        { room: { id: "room-1", xmtp_group_id: 42 } },
        { room: { id: "room-1", xmtp_group_id: "bad group" } },
        { room: { id: "room-1", xmtp_group_id: "bad\u202egroup" } },
      ),
      async (body) => {
        await assert.rejects(
          fetchHubGroupId({
            hubBaseUrl: "http://hub.test",
            hubRoomId: "room-1",
            hubToken: "token",
            fetchImpl: (async () => Response.json(body)) as typeof fetch,
          }),
          /invalid_hub_room_response|invalid_xmtp_group_id/,
        );
      },
    ),
    { seed: propertySeed(16410), numRuns: 12 },
  );

  const unbound = await fetchHubGroupId({
    hubBaseUrl: "http://hub.test",
    hubRoomId: "room-1",
    hubToken: "token",
    fetchImpl: (async () => Response.json({ room: { id: "room-1", xmtp_group_id: null } })) as typeof fetch,
  });
  assert.equal(unbound, null);
});

const HELPER_CONFIG: HelperConfig = {
  hubOrigin: "https://hub.example",
  helperId: "helper-wave164d",
  helperToken: "helper-token-wave164d",
  deviceName: "wave164d-device",
  ownerUserId: "owner-wave164d",
  ownerDisplayName: "Wave164D",
  manualAgents: [],
};

function emptySeatStore(): SeatStore {
  return {
    async list() { return []; },
    async get() { return null; },
    async save() { throw new Error("save not expected"); },
    async remove() {},
    async nextFreePort() { return 8791; },
  };
}

function emptySupervisor(): SeatSupervisor {
  return {
    async start() {},
    async stop() {},
    async stopAll() {},
    async views() { return []; },
  };
}

function serverDeps(input: {
  discoverAssistants: () => Promise<unknown>;
  config?: HelperConfig | null;
  pair?: (code: string) => Promise<HelperConfig>;
}): HelperServerDeps {
  return {
    version: "0.0.0-wave164d",
    config: () => input.config === undefined ? HELPER_CONFIG : input.config,
    pair: input.pair ?? (async () => HELPER_CONFIG),
    hub: () => null,
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants: input.discoverAssistants,
    store: emptySeatStore(),
    supervisor: emptySupervisor(),
  };
}

async function withHelperServer(deps: HelperServerDeps, fn: (port: number) => Promise<void>): Promise<void> {
  const server = createHelperServer(deps);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      server.off("error", reject);
      resolve();
    });
  });
  try {
    const address = server.address();
    assert.ok(address && typeof address === "object");
    await fn(address.port);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

function rawPostBytes(port: number, requestPath: string, body: Buffer): Promise<{ status: number; response: string }> {
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: "127.0.0.1",
      port,
      path: requestPath,
      method: "POST",
      headers: { "content-type": "application/json", "x-mapr-owner": "1" },
      agent: false,
    }, (res) => {
      let response = "";
      res.on("data", (chunk) => { response += chunk; });
      res.on("end", () => resolve({ status: res.statusCode ?? 0, response }));
    });
    req.on("error", reject);
    req.end(body);
  });
}

test("wave164d boundary: invalid UTF-8 JSON is rejected before the pairing handler", async () => {
  let pairCalls = 0;
  const deps = serverDeps({
    config: null,
    pair: async () => {
      pairCalls += 1;
      return HELPER_CONFIG;
    },
    discoverAssistants: async () => ({ schemaVersion: 1, checkedAt: "2026-12-14T00:00:00.000Z", assistants: [] }),
  });
  await withHelperServer(deps, async (port) => {
    const body = Buffer.concat([
      Buffer.from('{"code":"', "utf8"),
      Buffer.from([0xff, 0xfe]),
      Buffer.from('"}', "utf8"),
    ]);
    const response = await rawPostBytes(port, "/api/pair", body);
    assert.equal(response.status, 400);
    assert.match(response.response, /bad_json/);
    assert.equal(pairCalls, 0, "lossy UTF-8 replacement text reached the pairing handler");

    const valid = await rawPostBytes(port, "/api/pair", Buffer.from('{"code":"pair-code"}', "utf8"));
    assert.equal(valid.status, 200);
    assert.equal(pairCalls, 1, "strict UTF-8 decoding rejected a valid pairing body");
  });
});
