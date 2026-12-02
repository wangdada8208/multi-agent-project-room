import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
import test from "node:test";
import * as fc from "fast-check";
import { ASSISTANT_DISCOVERY_SPECS } from "../helper/discoverAssistants.ts";
import type { HubClient } from "../helper/hubClient.ts";
import type { SeatStore, SeatSupervisor } from "../helper/seats.ts";
import {
  createHelperServer,
  guardHelperRequest,
  type HelperServerDeps,
  type RequestClass,
} from "../helper/server.ts";
import type { HelperConfig, SeatView } from "../helper/types.ts";
import {
  binaryText,
  flushMicrotasks,
  hexText,
  PROPERTY_RUNS,
  propertySeed,
  unicodeText,
} from "./propertyTestUtils.ts";

const HUB_ORIGIN = "https://hub.wangdada8208.xyz";
const LOOPBACK_ORIGIN = "http://127.0.0.1:8790";
const ROOM_SECRET = "wave50c-room-secret-c62f3a91";
const SEAT_SECRET = "wave50c-seat-secret-77c10bd4";
const DISCOVER_SECRET = "wave50c-discover-secret-44ac9021";
const CONTROL_RE = /[\x00-\x1f\x7f-\x9f]/;
const SEMVER_RE = /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/;
const CHECKED_AT_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/;

const HELPER_CONFIG: HelperConfig = {
  hubOrigin: HUB_ORIGIN,
  helperId: "helper-wave50c",
  helperToken: "helper-token-wave50c",
  deviceName: "wave50c-test-device",
  ownerUserId: "owner-wave50c",
  ownerDisplayName: "Wave 50C",
  manualAgents: [],
};

interface WireResponse {
  status: number;
  headers: http.IncomingHttpHeaders;
  rawBody: string;
  json: unknown;
}

function emptySeatStore(): SeatStore {
  return {
    async list() {
      return [];
    },
    async get() {
      return null;
    },
    async save() {
      throw new Error("save not expected");
    },
    async remove() {},
    async nextFreePort() {
      return 8791;
    },
  };
}

function markerSeatView(): SeatView {
  return {
    seatId: `seat-${SEAT_SECRET}`,
    agentKey: "claude-code",
    roomId: `room-${SEAT_SECRET}`,
    roomName: SEAT_SECRET,
    xmtpAddress: `0x${"a".repeat(40)}`,
    consolePort: 8791,
    status: "running",
    lastError: null,
    pausedAt: null,
    responseMode: "active",
    loopGuardPaused: false,
    consecutiveAgentTurns: 0,
    loopGuardLimit: 6,
  };
}

function markerHub(): HubClient {
  return {
    async pair() {
      throw new Error("pair not expected");
    },
    async listRooms() {
      return [{ id: `room-${ROOM_SECRET}`, name: ROOM_SECRET, xmtp_group_id: null, role: "owner" }];
    },
    async createSeat() {
      throw new Error("createSeat not expected");
    },
    async getSeat() {
      throw new Error("getSeat not expected");
    },
    async refreshAgentToken() {
      throw new Error("refreshAgentToken not expected");
    },
    async deleteSeat() {},
    async heartbeat() {
      return { revoked: false, seats_to_stop: [] };
    },
    async reportActivity() {
      return { accepted: 0, duplicates: 0 };
    },
    async reportCheckpoints() {
      return { accepted: 0, duplicates: 0 };
    },
  };
}

function markerDiscoverReport() {
  return {
    assistants: [
      {
        id: "claude",
        displayName: DISCOVER_SECRET,
        installed: true,
        status: "ready",
        statusLabel: DISCOVER_SECRET,
        version: DISCOVER_SECRET,
      },
    ],
    checkedAt: "2026-12-02T00:00:00.000Z",
  };
}

function helperDeps(discoverAssistants: () => Promise<unknown>): HelperServerDeps {
  const seatView = markerSeatView();
  const supervisor: SeatSupervisor = {
    async start() {},
    async stop() {},
    async stopAll() {},
    async views() {
      return [seatView];
    },
  };
  return {
    version: "0.0.0-wave50c",
    config: () => HELPER_CONFIG,
    pair: async () => HELPER_CONFIG,
    hub: () => markerHub(),
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants,
    store: emptySeatStore(),
    supervisor,
  };
}

function helperServerPort(server: http.Server): number {
  const address = server.address();
  assert.ok(address !== null && typeof address === "object");
  return address.port;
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
    await fn(helperServerPort(server));
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

function helperRequest(
  port: number,
  options: { path: string; method?: string; headers?: Record<string, string> }
): Promise<WireResponse> {
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        host: "127.0.0.1",
        port,
        method: options.method ?? "GET",
        path: options.path,
        agent: false,
        headers: options.headers,
      },
      (res) => {
        const chunks: Buffer[] = [];
        res.on("data", (chunk: Buffer) => chunks.push(chunk));
        res.on("end", () => {
          const rawBody = Buffer.concat(chunks).toString("utf8");
          let json: unknown = null;
          try {
            json = JSON.parse(rawBody);
          } catch {
          }
          resolve({ status: res.statusCode ?? 0, headers: res.headers, rawBody, json });
        });
      }
    );
    req.on("error", reject);
    req.setTimeout(2500, () => req.destroy(new Error("helper request timed out")));
    req.end();
  });
}

function rawHttpExchange(port: number, requestHead: string): Promise<string> {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host: "127.0.0.1", port });
    const chunks: Buffer[] = [];
    let settled = false;
    const finish = (): void => {
      if (settled) return;
      settled = true;
      resolve(Buffer.concat(chunks).toString("utf8"));
    };
    socket.setTimeout(500, () => {
      socket.destroy();
      finish();
    });
    socket.on("connect", () => socket.write(requestHead));
    socket.on("data", (chunk: Buffer) => chunks.push(chunk));
    socket.on("close", finish);
    socket.on("error", finish);
  });
}

function assertNoMarkerLeak(rawBody: string): void {
  for (const marker of [ROOM_SECRET, SEAT_SECRET, DISCOVER_SECRET]) {
    assert.equal(rawBody.includes(marker), false, `leaked marker ${marker}`);
  }
}

function randomCased(text: string): fc.Arbitrary<string> {
  return fc.array(fc.boolean(), { minLength: text.length, maxLength: text.length }).map((flags) =>
    [...text].map((char, index) => (flags[index] ? char.toUpperCase() : char.toLowerCase())).join("")
  );
}

const portSuffixArb = fc.constantFrom("", ":8790", ":1", ":65535");

function withOptionalPort(baseArb: fc.Arbitrary<string>): fc.Arbitrary<string> {
  return fc.tuple(baseArb, portSuffixArb).map(([base, port]) => `${base}${port}`);
}

const domainHostAttackArb = fc
  .constantFrom(
    "hub.wangdada8208.xyz.evil.com",
    "evil.hub.wangdada8208.xyz",
    "127.0.0.1.evil.com",
    "localhost.evil.com"
  )
  .chain((base) => withOptionalPort(randomCased(base)));

const invalidLoopbackishIpv4Arb = fc
  .tuple(fc.integer({ min: 256, max: 999 }), fc.integer({ min: 0, max: 999 }), fc.integer({ min: 0, max: 999 }), portSuffixArb)
  .map(([second, third, fourth, port]) => `127.${second}.${third}.${fourth}${port}`);

const nonLoopbackIpv4Arb = fc
  .tuple(
    fc.constantFrom(1, 8, 10, 11, 172, 192, 203),
    fc.integer({ min: 0, max: 255 }),
    fc.integer({ min: 0, max: 255 }),
    fc.integer({ min: 0, max: 255 }),
    portSuffixArb
  )
  .map(([first, second, third, fourth, port]) => `${first}.${second}.${third}.${fourth}${port}`);

const ipv6AttackArb = fc.constantFrom(
  "[::1]evil.com",
  "[::1]evil.com:8790",
  "[::1]:8790evil",
  "[::1%25evil]:8790",
  "[2001:db8::1]:8790",
  "[::ffff:8.8.8.8]:8790"
);

const hostAttackArb = fc.oneof(
  domainHostAttackArb,
  invalidLoopbackishIpv4Arb,
  nonLoopbackIpv4Arb,
  ipv6AttackArb,
  fc.constantFrom("127.0.0.1@evil.com", "localhost%2eevil.com", "127.0.0.1.evil.com.", "localhost.evil.com.")
);

const originSubdomainAttackArb = fc
  .constantFrom(
    "https://hub.wangdada8208.xyz.evil.com",
    "https://evil.hub.wangdada8208.xyz",
    "http://127.0.0.1.evil.com",
    "http://localhost.evil.com"
  )
  .chain(randomCased);

const originAttackArb = fc.oneof(
  originSubdomainAttackArb,
  randomCased("https://hub.wangdada8208.xyz.evil.com"),
  fc.constantFrom(
    "null",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "https://evil.example",
    "https://evil.com@hub.wangdada8208.xyz",
    "https://hub.wangdada8208.xyz/path",
    "https://hub.wangdada8208.xyz?x=1",
    "https://hub.wangdada8208.xyz/#x",
    "http://127.0.0.1:8790/path",
    "http://127.0.0.1:8790?x=1",
    "http://127.0.0.1:8790#x"
  )
);

const sensitiveEndpointArb = fc.constantFrom("/api/discover", "/api/rooms", "/api/seats");
const validHostArb = fc.constantFrom("127.0.0.1:8790", "localhost:8790", "LOCALHOST:8790", "[::1]:8790");
const validOriginOrAbsentArb = fc.constantFrom<string | null>(LOOPBACK_ORIGIN, HUB_ORIGIN, null);

type HttpAttackCase =
  | { kind: "host"; endpoint: string; host: string; origin: string | null }
  | { kind: "origin"; endpoint: string; host: string; origin: string };

const hostAttackCaseArb: fc.Arbitrary<HttpAttackCase> = fc.record({
  kind: fc.constant("host" as const),
  endpoint: sensitiveEndpointArb,
  host: hostAttackArb,
  origin: validOriginOrAbsentArb,
});

const originAttackCaseArb: fc.Arbitrary<HttpAttackCase> = fc.record({
  kind: fc.constant("origin" as const),
  endpoint: sensitiveEndpointArb,
  host: validHostArb,
  origin: originAttackArb,
});

const attackCaseArb = fc.oneof(hostAttackCaseArb, originAttackCaseArb);

test("property: non-whitelist Host and Origin headers never reach sensitive helper APIs", async () => {
  await withHelperServer(helperDeps(async () => markerDiscoverReport()), async (port) => {
    await fc.assert(
      fc.asyncProperty(fc.array(attackCaseArb, { minLength: 3, maxLength: 7 }), async (cases) => {
        for (const attack of cases) {
          const headers: Record<string, string> = { Host: attack.host };
          if (attack.origin !== null) headers.Origin = attack.origin;
          const response = await helperRequest(port, { path: attack.endpoint, headers });
          assert.equal(response.status, 403, JSON.stringify(attack));
          assert.deepEqual(response.json, { ok: false, reason: "forbidden" });
          assert.equal(response.headers["access-control-allow-origin"], undefined);
          assertNoMarkerLeak(response.rawBody);
        }
      }),
      { seed: propertySeed(71), numRuns: PROPERTY_RUNS }
    );
  });
});

const ALL_REQUEST_CLASSES: readonly RequestClass[] = [
  "page",
  "public-read",
  "owner-read",
  "owner-write",
  "ticket-write",
  "seat-mode-write",
];

const injectedNoiseArb = hexText(8);
const hostControlInjectionArb = fc
  .tuple(
    fc.constantFrom("127.0.0.1:8790", "localhost:8790", "[::1]:8790"),
    fc.constantFrom("\n", "\r\n", "\x00", "\t"),
    injectedNoiseArb
  )
  .map(([host, control, noise]) => `${host}${control}X-Injected: ${noise}`);

const originControlInjectionArb = fc
  .tuple(
    fc.constantFrom(LOOPBACK_ORIGIN, HUB_ORIGIN),
    fc.constantFrom("\n", "\r\n", "\x00", "\t"),
    injectedNoiseArb
  )
  .map(([origin, control, noise]) => `${origin}${control}X-Injected: ${noise}`);

test("property: control and newline injection in Host or Origin fails closed for every request class", () => {
  fc.assert(
    fc.property(hostControlInjectionArb, originControlInjectionArb, (hostInjection, originInjection) => {
      for (const requestClass of ALL_REQUEST_CLASSES) {
        assert.deepEqual(
          guardHelperRequest({
            method: "GET",
            host: hostInjection,
            origin: undefined,
            ownerHeader: "1",
            hubOrigin: HUB_ORIGIN,
            requestClass,
          }),
          { ok: false, status: 403 },
          `host ${JSON.stringify(hostInjection)} class ${requestClass}`
        );
        assert.deepEqual(
          guardHelperRequest({
            method: "GET",
            host: "127.0.0.1:8790",
            origin: originInjection,
            ownerHeader: "1",
            hubOrigin: HUB_ORIGIN,
            requestClass,
          }),
          { ok: false, status: 403 },
          `origin ${JSON.stringify(originInjection)} class ${requestClass}`
        );
      }
    }),
    { seed: propertySeed(72), numRuns: PROPERTY_RUNS }
  );
});

const rawHostGarbageArb = fc
  .tuple(
    fc.constantFrom("127.0.0.1:8790", "localhost:8790", "[::1]:8790"),
    fc.constantFrom("\t", " "),
    hexText(8)
  )
  .map(([host, whitespace, noise]) => `${host}${whitespace}X-Injected:${noise}`);

const duplicateHostAttackArb = fc
  .tuple(
    validHostArb,
    fc.constantFrom("evil.com", "hub.wangdada8208.xyz.evil.com", "127.0.0.1.evil.com"),
    fc.boolean()
  )
  .map(([validHost, evilHost, validFirst]) =>
    validFirst ? `${validHost}\r\nHost: ${evilHost}` : `${evilHost}\r\nHost: ${validHost}`
  );

const rawHostAttackArb = fc.oneof(rawHostGarbageArb, duplicateHostAttackArb);

const duplicateOriginAttackArb = fc
  .tuple(
    fc.constantFrom(LOOPBACK_ORIGIN, HUB_ORIGIN),
    fc.constantFrom("https://evil.example", "https://hub.wangdada8208.xyz.evil.com", "http://127.0.0.1.evil.com"),
    fc.boolean()
  )
  .map(([validOrigin, evilOrigin, validFirst]) =>
    validFirst ? `${validOrigin}\r\nOrigin: ${evilOrigin}` : `${evilOrigin}\r\nOrigin: ${validOrigin}`
  );

const rawOriginGarbageArb = fc
  .tuple(fc.constantFrom(LOOPBACK_ORIGIN, HUB_ORIGIN), fc.constantFrom("\t", " "), hexText(8))
  .map(([origin, whitespace, noise]) => `${origin}${whitespace}X-Injected:${noise}`);

const rawHeaderBlockAttackArb = fc.oneof(
  rawHostAttackArb.map((host) => `Host: ${host}`),
  duplicateOriginAttackArb.map((origin) => `Host: 127.0.0.1:8790\r\nOrigin: ${origin}`),
  rawOriginGarbageArb.map((origin) => `Host: 127.0.0.1:8790\r\nOrigin: ${origin}`)
);

test("property: malformed raw HTTP security headers never return a sensitive response", async () => {
  await withHelperServer(helperDeps(async () => markerDiscoverReport()), async (port) => {
    await fc.assert(
      fc.asyncProperty(rawHeaderBlockAttackArb, sensitiveEndpointArb, async (headerBlock, endpoint) => {
        const raw = await rawHttpExchange(port, `GET ${endpoint} HTTP/1.1\r\n${headerBlock}\r\nConnection: close\r\n\r\n`);
        assertNoMarkerLeak(raw);
        assert.equal(raw.includes(" 200 "), false, raw.slice(0, 160));
        if (raw.startsWith("HTTP/")) {
          assert.match(raw, /^HTTP\/1\.1 (400|403|431)/, raw.slice(0, 160));
        }
      }),
      { seed: propertySeed(73), numRuns: PROPERTY_RUNS }
    );
  });
});

interface DirtyOutcome {
  secret: string;
  privatePath: string;
  noise: string;
}

type ProbeOutcome =
  | (DirtyOutcome & { type: "success" })
  | (DirtyOutcome & { type: "failure" });

const outcomeNoiseArb = fc.oneof(unicodeText(0, 100), binaryText(0, 100));
const outcomeSecretArb = hexText(18).map((hex) => `sk-live-${hex}`);
const outcomePathArb = hexText(8).map((hex) => `/home/wave50c-${hex}/private`);

const probeOutcomeArb: fc.Arbitrary<ProbeOutcome> = fc.oneof(
  fc.record({
    type: fc.constant("success" as const),
    secret: outcomeSecretArb,
    privatePath: outcomePathArb,
    noise: outcomeNoiseArb,
  }),
  fc.record({
    type: fc.constant("failure" as const),
    secret: outcomeSecretArb,
    privatePath: outcomePathArb,
    noise: outcomeNoiseArb,
  }),
  fc.record({
    type: fc.constant("success" as const),
    secret: outcomeSecretArb,
    privatePath: outcomePathArb,
    noise: outcomeNoiseArb,
  })
);

const advanceMsArb = fc.oneof(
  fc.integer({ min: 0, max: 1200 }),
  fc.integer({ min: 2500, max: 4000 }),
  fc.constantFrom(0, 2999, 3000, 3001)
);

type CacheOperation = {
  kind: "normal" | "fresh" | "refresh" | "burst-normal" | "burst-fresh";
  advanceMs: number;
  outcome: ProbeOutcome;
  count: number;
};

function cacheOperationArb(kind: CacheOperation["kind"]): fc.Arbitrary<CacheOperation> {
  return fc.record({
    kind: fc.constant(kind),
    advanceMs: advanceMsArb,
    outcome: probeOutcomeArb,
    count: fc.integer({ min: 2, max: 8 }),
  });
}

const cacheOperationsArb: fc.Arbitrary<CacheOperation[]> = fc.array(
  fc.oneof(
    cacheOperationArb("normal"),
    cacheOperationArb("normal"),
    cacheOperationArb("fresh"),
    cacheOperationArb("refresh"),
    cacheOperationArb("burst-normal"),
    cacheOperationArb("burst-fresh")
  ),
  { minLength: 5, maxLength: 12 }
);

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function validateDiscoverBody(body: unknown): void {
  assert.ok(isRecord(body));
  assert.deepEqual(Object.keys(body).sort(), ["assistants", "checkedAt"]);
  assert.equal(typeof body.checkedAt, "string");
  if (typeof body.checkedAt === "string") assert.match(body.checkedAt, CHECKED_AT_RE);
  assert.ok(Array.isArray(body.assistants));
  assert.equal(body.assistants.length, ASSISTANT_DISCOVERY_SPECS.length);
  const ids: unknown[] = [];
  for (const [index, item] of body.assistants.entries()) {
    assert.ok(isRecord(item));
    const spec = ASSISTANT_DISCOVERY_SPECS[index];
    ids.push(item.id);
    assert.equal(item.id, spec.id);
    assert.equal(item.displayName, spec.displayName);
    assert.equal(typeof item.installed, "boolean");
    const expectedKeys = ["displayName", "id", "installed", "status", "statusLabel"];
    if (typeof item.version === "string") expectedKeys.push("version");
    assert.deepEqual(Object.keys(item).sort(), expectedKeys.sort());
    if (item.installed === true) {
      assert.equal(item.status, "ready");
      assert.equal(item.statusLabel, "已安装，可直接接入");
      if (typeof item.version === "string") {
        assert.ok(item.version.length <= 32);
        assert.match(item.version, SEMVER_RE);
      }
    } else {
      assert.equal(item.installed, false);
      assert.equal(item.status, "not_installed");
      assert.equal(item.statusLabel, "未安装");
      assert.equal("version" in item, false);
    }
  }
  assert.deepEqual(ids, ASSISTANT_DISCOVERY_SPECS.map((spec) => spec.id));
}

function assertOutcomeHidden(response: WireResponse, outcome: ProbeOutcome): void {
  assert.equal(response.rawBody.includes(outcome.secret), false, "secret leaked");
  assert.equal(response.rawBody.includes(outcome.privatePath), false, "path leaked");
  assert.equal(CONTROL_RE.test(response.rawBody), false, "control character leaked");
  assert.ok(response.rawBody.length < 1200, `response too large: ${response.rawBody.length}`);
}

function assertDiscoverFailure(response: WireResponse, outcome: ProbeOutcome): void {
  assert.equal(response.status, 500);
  assert.deepEqual(response.json, { ok: false, reason: "discover_failed" });
  assertOutcomeHidden(response, outcome);
}

function assertDiscoverSuccess(response: WireResponse, outcome: ProbeOutcome): void {
  assert.equal(response.status, 200);
  validateDiscoverBody(response.json);
  assertOutcomeHidden(response, outcome);
}

async function waitForCondition(condition: () => boolean, label: string): Promise<void> {
  const deadlineMs = performance.now() + 2000;
  while (performance.now() < deadlineMs) {
    if (condition()) return;
    await new Promise<void>((resolve) => setTimeout(resolve, 1));
  }
  assert.fail(label);
}

test("property: adversarial /api/discover sequences preserve cache, sanitization, and non-poisoning invariants", async () => {
  const realDateNow = Date.now;
  let nowMs = 1_000_000;
  Date.now = () => nowMs;
  try {
    await fc.assert(
      fc.asyncProperty(cacheOperationsArb, async (operations) => {
        nowMs = 1_000_000;
        let probes = 0;
        let activeOutcome: ProbeOutcome | null = null;
        const pendingScanReleases: Array<() => void> = [];
        const releasePendingScans = (): void => {
          const releases = pendingScanReleases.splice(0);
          for (const release of releases) release();
        };
        const discoverAssistants = (): Promise<unknown> =>
          new Promise((resolve, reject) => {
            probes += 1;
            const ordinal = probes;
            const outcome = activeOutcome;
            if (!outcome) {
              reject(new Error("probe outcome missing"));
              return;
            }
            pendingScanReleases.push(() => {
              if (outcome.type === "failure") {
                reject(new Error(`${outcome.secret} ${outcome.privatePath} ${outcome.noise}`));
                return;
              }
              resolve({
                assistants: [
                  {
                    id: "claude",
                    displayName: `${outcome.privatePath}${outcome.noise}`,
                    installed: true,
                    status: "ready",
                    statusLabel: outcome.secret,
                    version: `${outcome.noise}${outcome.secret}${outcome.privatePath}`,
                  },
                ],
                checkedAt: new Date(1_700_000_000_000 + ordinal * 1000).toISOString(),
              });
            });
          });

        const deps = helperDeps(discoverAssistants);
        const server = createHelperServer(deps);
        await new Promise<void>((resolve, reject) => {
          server.once("error", reject);
          server.listen(0, "127.0.0.1", () => {
            server.off("error", reject);
            resolve();
          });
        });
        const port = helperServerPort(server);
        let model: { body: unknown; expiresAtMs: number } | null = null;

        try {
          for (const operation of operations) {
            nowMs += operation.advanceMs;
            const isFresh: boolean = operation.kind === "fresh" || operation.kind === "refresh" || operation.kind === "burst-fresh";
            const cacheValid: boolean = model !== null && nowMs < model.expiresAtMs;
            const expectScan: boolean = isFresh || !cacheValid;
            const query = operation.kind === "fresh" || operation.kind === "burst-fresh" ? "?fresh=1" : operation.kind === "refresh" ? "?refresh=1" : "";
            const path = `/api/discover${query}`;
            const beforeProbes = probes;
            activeOutcome = operation.outcome;

            if (operation.kind === "normal" || operation.kind === "fresh" || operation.kind === "refresh") {
              const pendingResponse = helperRequest(port, { path });
              if (expectScan) {
                await waitForCondition(() => probes === beforeProbes + 1, "single request did not start one probe");
                assert.equal(pendingScanReleases.length, 1);
                releasePendingScans();
              }
              const response = await pendingResponse;
              assert.equal(probes - beforeProbes, expectScan ? 1 : 0);
              if (!expectScan) {
                assert.ok(model);
                assert.equal(response.status, 200);
                assert.deepEqual(response.json, model.body);
              } else if (operation.outcome.type === "failure") {
                assertDiscoverFailure(response, operation.outcome);
              } else {
                assertDiscoverSuccess(response, operation.outcome);
                model = { body: response.json, expiresAtMs: nowMs + 3000 };
              }
            } else {
              const pendingResponses = Array.from({ length: operation.count }, () => helperRequest(port, { path }));
              if (expectScan) {
                await waitForCondition(() => probes === beforeProbes + 1, "burst did not start one probe");
                await flushMicrotasks(8);
                assert.equal(probes, beforeProbes + 1, "burst must stay single-flight while the probe is pending");
                releasePendingScans();
              }
              const responses = await Promise.all(pendingResponses);
              assert.equal(probes - beforeProbes, expectScan ? 1 : 0);
              if (!expectScan) {
                assert.ok(model);
                for (const response of responses) {
                  assert.equal(response.status, 200);
                  assert.deepEqual(response.json, model.body);
                }
              } else if (operation.outcome.type === "failure") {
                for (const response of responses) assertDiscoverFailure(response, operation.outcome);
              } else {
                for (const response of responses) assertDiscoverSuccess(response, operation.outcome);
                for (const response of responses.slice(1)) assert.deepEqual(response.json, responses[0].json);
                model = { body: responses[0].json, expiresAtMs: nowMs + 3000 };
              }
            }
            activeOutcome = null;
          }
        } finally {
          activeOutcome = null;
          releasePendingScans();
          server.closeAllConnections();
          await new Promise<void>((resolve) => server.close(() => resolve()));
        }
      }),
      { seed: propertySeed(74), numRuns: PROPERTY_RUNS }
    );
  } finally {
    Date.now = realDateNow;
  }
});
