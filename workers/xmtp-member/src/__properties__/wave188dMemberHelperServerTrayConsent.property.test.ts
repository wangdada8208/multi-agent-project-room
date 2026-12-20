import assert from "node:assert/strict";
import { createHash, createHmac } from "node:crypto";
import { chmod, mkdir, symlink, writeFile } from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { LocalCalendarConnector } from "../connectors/localCalendar.ts";
import { approveConsent, denyConsent, expireDue, MAX_RECEIPT_RESENDS, resendReceipt, type ConsentActionDeps } from "../consentActions.ts";
import { consentCardView, maskSecretValue, PERMISSION_RECEIPT, receiptView } from "../consentCardView.ts";
import { ConsentQueue, MAX_PENDING_PER_REQUESTER, MAX_QUEUE_ITEMS, type PendingConsent } from "../consentQueue.ts";
import { syncSeatActivityToHub, type ActivitySyncProgress } from "../helper/activitySync.ts";
import {
  ASSISTANT_DISCOVERY_SPECS,
  discoverAssistants,
  extractSemanticVersion,
  formatAssistantDiscoveryReport,
  sanitizeAssistantDiscoveryReport,
} from "../helper/discoverAssistants.ts";
import { defaultInstallDir, MAX_DEVICE_LABEL_CHARS, resolveInstallArtifact, validateDeviceLabel } from "../helper/pairingInstall.ts";
import { createSeatStore, createSeatSupervisor, effectiveXmtpEnv, nextFreeConsolePort, SEAT_PORT_BASE, seatEnv, type SeatStore, type SeatSupervisor } from "../helper/seats.ts";
import { createHelperServer, guardHelperRequest, handleCreateSeat, handleSetSeatResponseMode, HelperHttpError, type HelperServerDeps } from "../helper/server.ts";
import { deleteSeat, pauseSeat, resumeSeat } from "../helper/serverSeatRoutes.ts";
import { deriveTrayState, HEARTBEAT_INTERVAL_SECONDS, HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, noopTrayAdapter } from "../helper/trayState.ts";
import { HubError } from "../helper/hubError.ts";
import type { HelperConfig, LocalAgent, SeatRecord, SeatView } from "../helper/types.ts";
import { appendLedger, buildLedgerEntry } from "../ledger.ts";
import { ethAddress, hexText, propertySeed, signedActionReceiptOutbox, stringOf, TEST_OWNER_ADDRESS, TEST_OWNER_KEY, withTmp } from "./propertyTestUtils.ts";
import { privateKeyToAccount } from "viem/accounts";

const RUNS = 30;
const SEED_BASE = propertySeed(18800);
const WAIT_TIMEOUT_MS = 10_000;

const TEST_HUB_ORIGIN = "https://hub.example.test";
const TEST_HELPER_TOKEN = "helper-tok-secret-value-123456";
const TEST_HELPER_ID = "helper-188d";
const TEST_BOOTSTRAP = "bootstrap-cap-188d-only-once";
const TEST_WALLET_KEY = TEST_OWNER_KEY;
const TEST_WALLET_ADDR = privateKeyToAccount(TEST_WALLET_KEY as `0x${string}`).address.toLowerCase();
const TEST_DB_KEY = "0x" + "ab".repeat(32);

const slugArb = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789_-"), { minLength: 1, maxLength: 16 });

function sampleConfig(overrides: Partial<HelperConfig> = {}): HelperConfig {
  return {
    hubOrigin: TEST_HUB_ORIGIN,
    helperId: TEST_HELPER_ID,
    helperToken: TEST_HELPER_TOKEN,
    ownerUserId: "owner-1",
    ownerDisplayName: "Alice",
    deviceName: "Laptop",
    manualAgents: [],
    ...overrides,
  };
}

function sampleAgent(overrides: Partial<LocalAgent> = {}): LocalAgent {
  return {
    key: "claude",
    kind: "claude-code",
    displayName: "Claude",
    source: "detected",
    loginState: "likely-ready",
    binaryPath: "/usr/local/bin/claude",
    ...overrides,
  };
}

function sampleSeatRecord(overrides: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId: "seat-1",
    agentKey: "claude",
    roomId: "room-1",
    roomName: "Room One",
    agentUsername: "claude_bot",
    xmtpWalletKey: TEST_WALLET_KEY,
    xmtpDbEncryptionKey: TEST_DB_KEY,
    xmtpAddress: TEST_WALLET_ADDR,
    xmtpGroupId: "grp-1",
    allowedSenders: [TEST_OWNER_ADDRESS],
    agentToken: "agent-token-xyz",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-10-01T00:00:00.000Z",
    ...overrides,
  };
}

function sampleSeatView(rec: SeatRecord, overrides: Partial<SeatView> = {}): SeatView {
  return {
    seatId: rec.seatId,
    agentKey: rec.agentKey,
    roomId: rec.roomId,
    roomName: rec.roomName,
    xmtpAddress: rec.xmtpAddress,
    consolePort: rec.consolePort,
    status: "stopped",
    lastError: null,
    error: null,
    pausedAt: rec.pausedAt ?? null,
    responseMode: rec.responseMode ?? "active",
    loopGuardPaused: false,
    consecutiveAgentTurns: 0,
    loopGuardLimit: 6,
    ...overrides,
  };
}

function makeMemoryStore(initial: SeatRecord[] = []): SeatStore & { records: Map<string, SeatRecord>; failSave: boolean } {
  const records = new Map(initial.map((r) => [r.seatId, structuredClone(r)]));
  const store: SeatStore & { records: Map<string, SeatRecord>; failSave: boolean } = {
    records,
    failSave: false,
    async list() {
      return [...records.values()].map((r) => structuredClone(r));
    },
    async get(seatId) {
      const r = records.get(seatId);
      return r ? structuredClone(r) : null;
    },
    async save(seat) {
      if (store.failSave) throw new Error("disk_full");
      records.set(seat.seatId, structuredClone(seat));
    },
    async remove(seatId) {
      records.delete(seatId);
    },
    async nextFreePort() {
      return nextFreeConsolePort([...records.values()].map((r) => r.consolePort));
    },
  };
  return store;
}

function makeMemorySupervisor(store: SeatStore, events: string[] = []): SeatSupervisor & { statusById: Map<string, SeatView["status"]> } {
  const statusById = new Map<string, SeatView["status"]>();
  return {
    statusById,
    async start(seatId) {
      events.push(`start:${seatId}`);
      statusById.set(seatId, "running");
    },
    async stop(seatId) {
      events.push(`stop:${seatId}`);
      statusById.set(seatId, "stopped");
    },
    async stopAll() {
      events.push("stopAll");
      for (const id of statusById.keys()) statusById.set(id, "stopped");
    },
    async views() {
      return (await store.list()).map((r) => sampleSeatView(r, { status: statusById.get(r.seatId) ?? "stopped" }));
    },
  };
}

function makeDeps(overrides: Partial<HelperServerDeps> = {}): HelperServerDeps {
  const store = overrides.store ?? makeMemoryStore();
  const supervisor = overrides.supervisor ?? makeMemorySupervisor(store);
  return {
    version: "1.0.0",
    config: () => sampleConfig(),
    pair: async () => sampleConfig(),
    hub: () => null,
    agents: async () => [sampleAgent()],
    rescan: async () => [sampleAgent()],
    detectedAssistants: async () => [{ id: "claude", label: "Claude", detected: true, commandName: "claude", engine: "claude-code", summary: "ok" }],
    discoverAssistants: async () => ({ assistants: [], checkedAt: "2026-10-01T00:00:00.000Z" }),
    store,
    supervisor,
    ...overrides,
  };
}

interface RawResponse {
  status: number;
  headers: Record<string, string>;
  body: string;
}

async function waitForServerClose(server: http.Server): Promise<void> {
  if (!server.listening) return;
  await new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, WAIT_TIMEOUT_MS);
    timer.unref();
    server.close(() => {
      clearTimeout(timer);
      resolve();
    });
  });
}

async function withHelperServer<T>(
  deps: HelperServerDeps,
  fn: (port: number) => Promise<T>,
  bootstrap?: string,
): Promise<T> {
  const server = createHelperServer(deps, bootstrap);
  try {
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("server_listen_timeout")), WAIT_TIMEOUT_MS);
      timer.unref();
      server.once("error", (err) => {
        clearTimeout(timer);
        reject(err);
      });
      server.listen(0, "127.0.0.1", () => {
        clearTimeout(timer);
        resolve();
      });
    });
    const addr = server.address() as AddressInfo;
    return await fn(addr.port);
  } finally {
    server.closeAllConnections?.();
    await waitForServerClose(server);
  }
}

async function rawHttp(
  port: number,
  options: {
    method?: string;
    path?: string;
    headers?: Record<string, string>;
    rawExtraHeaders?: string[];
    body?: string | Buffer;
  } = {},
): Promise<RawResponse> {
  const net = await import("node:net");
  const method = options.method ?? "GET";
  const reqPath = options.path ?? "/api/health";
  const bodyBuf = options.body === undefined
    ? Buffer.alloc(0)
    : Buffer.isBuffer(options.body) ? options.body : Buffer.from(options.body, "utf8");
  const hdrs: Record<string, string> = {
    Host: `127.0.0.1:${port}`,
    Connection: "close",
    ...(options.headers ?? {}),
  };
  if (bodyBuf.length > 0 && !Object.keys(hdrs).some((k) => k.toLowerCase() === "content-length") && !Object.keys(hdrs).some((k) => k.toLowerCase() === "transfer-encoding")) {
    hdrs["Content-Length"] = String(bodyBuf.length);
  }
  const lines = [`${method} ${reqPath} HTTP/1.1`];
  for (const [k, v] of Object.entries(hdrs)) lines.push(`${k}: ${v}`);
  for (const extra of options.rawExtraHeaders ?? []) lines.push(extra);
  lines.push("", "");
  const headBuf = Buffer.from(lines.join("\r\n"), "latin1");

  return new Promise<RawResponse>((resolve, reject) => {
    const socket = net.createConnection({ host: "127.0.0.1", port });
    const chunks: Buffer[] = [];
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error("raw_http_timeout"));
    }, WAIT_TIMEOUT_MS);
    timer.unref();
    socket.on("connect", () => {
      socket.write(headBuf);
      if (bodyBuf.length > 0) socket.write(bodyBuf);
    });
    socket.on("data", (chunk) => chunks.push(chunk));
    socket.on("end", () => {
      clearTimeout(timer);
      const raw = Buffer.concat(chunks).toString("utf8");
      const sep = raw.indexOf("\r\n\r\n");
      const headerBlock = sep >= 0 ? raw.slice(0, sep) : raw;
      const rawBody = sep >= 0 ? raw.slice(sep + 4) : "";
      const headerLines = headerBlock.split("\r\n");
      const statusMatch = /^HTTP\/1\.\d\s+(\d{3})/.exec(headerLines[0] ?? "");
      const headers: Record<string, string> = {};
      for (const line of headerLines.slice(1)) {
        const colon = line.indexOf(":");
        if (colon > 0) headers[line.slice(0, colon).trim().toLowerCase()] = line.slice(colon + 1).trim();
      }
      const body = headers["transfer-encoding"]?.toLowerCase().includes("chunked") ? decodeChunkedBody(rawBody) : rawBody;
      resolve({ status: statusMatch ? Number(statusMatch[1]) : 0, headers, body });
    });
    socket.on("error", (err) => {
      clearTimeout(timer);
      reject(err);
    });
  });
}

function decodeChunkedBody(raw: string): string {
  let out = "";
  let pos = 0;
  while (pos < raw.length) {
    const crlf = raw.indexOf("\r\n", pos);
    if (crlf === -1) break;
    const size = parseInt(raw.slice(pos, crlf).trim().split(";")[0], 16);
    if (!Number.isFinite(size) || size <= 0) break;
    const start = crlf + 2;
    out += raw.slice(start, start + size);
    pos = start + size + 2;
  }
  return out;
}

function makePendingConsent(overrides: Partial<PendingConsent> = {}): Omit<PendingConsent, "status" | "kind" | "expires_at"> & { kind?: "data" | "action"; expires_at?: string } {
  return {
    request_id: "req-1",
    requester: TEST_OWNER_ADDRESS,
    conversation_id: "conv-1",
    scope: "calendar.free_busy",
    purpose: "Check free/busy slots",
    constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
    created_at: "2026-10-01T00:00:00.000Z",
    ...overrides,
  };
}

function makeActionDeps(queue: ConsentQueue, overrides: Partial<ConsentActionDeps> = {}): ConsentActionDeps {
  return {
    selfAddress: TEST_OWNER_ADDRESS,
    privateKey: TEST_OWNER_KEY,
    queue,
    send: async () => {},
    appendLedger: async () => {},
    now: () => new Date("2026-10-01T00:01:00.000Z"),
    ...overrides,
  };
}

// ===========================================================================
// Group 1: helper/server.ts (12 tests)
// ===========================================================================

test("wave188d server: guardHelperRequest rejects non-loopback hosts", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("evil.com", "127.0.0.1.evil.com", "10.0.0.1:8790", "192.168.1.1:8790", "user@127.0.0.1:8790", "127.0.0.1\r\n", ""),
      fc.constantFrom("page", "public-read", "owner-read", "owner-write", "ticket-write", "seat-mode-write") as fc.Arbitrary<"page" | "public-read" | "owner-read" | "owner-write" | "ticket-write" | "seat-mode-write">,
      (host, requestClass) => {
        const result = guardHelperRequest({
          method: "GET",
          host: host || undefined,
          origin: undefined,
          ownerHeader: "1",
          hubOrigin: TEST_HUB_ORIGIN,
          requestClass,
        });
        assert.deepEqual(result, { ok: false, status: 403 });
      },
    ),
    { seed: SEED_BASE + 1, numRuns: RUNS },
  );
});

test("wave188d server: guardHelperRequest accepts loopback hosts on public-read and page", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("127.0.0.1:8790", "127.5.6.7:8790", "localhost:8790", "localhost.:8790", "[::1]:8790"),
      fc.constantFrom("page", "public-read", "owner-read") as fc.Arbitrary<"page" | "public-read" | "owner-read">,
      (host, requestClass) => {
        const result = guardHelperRequest({
          method: "GET",
          host,
          origin: undefined,
          ownerHeader: undefined,
          hubOrigin: TEST_HUB_ORIGIN,
          requestClass,
        });
        assert.equal(result.ok, true);
      },
    ),
    { seed: SEED_BASE + 2, numRuns: RUNS },
  );
});

test("wave188d server: guardHelperRequest owner-write requires exact same loopback origin and owner header", () => {
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: "http://127.0.0.1:8790", ownerHeader: "1", hubOrigin: TEST_HUB_ORIGIN, requestClass: "owner-write",
  }).ok, true);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: "http://127.0.0.1:9999", ownerHeader: "1", hubOrigin: TEST_HUB_ORIGIN, requestClass: "owner-write",
  }).ok, false);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: TEST_HUB_ORIGIN, ownerHeader: "1", hubOrigin: TEST_HUB_ORIGIN, requestClass: "owner-write",
  }).ok, false);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: "http://127.0.0.1:8790", ownerHeader: undefined, hubOrigin: TEST_HUB_ORIGIN, requestClass: "owner-write",
  }).ok, false);
});

test("wave188d server: guardHelperRequest seat-mode-write allows hub or loopback only with owner header", () => {
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: TEST_HUB_ORIGIN, ownerHeader: "1", hubOrigin: TEST_HUB_ORIGIN, requestClass: "seat-mode-write",
  }).ok, true);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: TEST_HUB_ORIGIN, ownerHeader: "0", hubOrigin: TEST_HUB_ORIGIN, requestClass: "seat-mode-write",
  }).ok, false);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: "https://attacker.example", ownerHeader: "1", hubOrigin: TEST_HUB_ORIGIN, requestClass: "seat-mode-write",
  }).ok, false);
});

test("wave188d server: guardHelperRequest ticket-write allows hub/loopback/none and rejects foreign origin", () => {
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: TEST_HUB_ORIGIN, ownerHeader: undefined, hubOrigin: TEST_HUB_ORIGIN, requestClass: "ticket-write",
  }).ok, true);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: "http://localhost:3000", ownerHeader: undefined, hubOrigin: TEST_HUB_ORIGIN, requestClass: "ticket-write",
  }).ok, true);
  assert.equal(guardHelperRequest({
    method: "POST", host: "127.0.0.1:8790", origin: "https://evil.example", ownerHeader: undefined, hubOrigin: TEST_HUB_ORIGIN, requestClass: "ticket-write",
  }).ok, false);
});

test("wave188d server: rejects backslash request targets to prevent WHATWG URL host bypass", async () => {
  await withHelperServer(makeDeps(), async (port) => {
    for (const target of ["/\\evil.com", "/api\\health", "/api/seats/a\\b"]) {
      const res = await rawHttp(port, { path: target });
      assert.equal(res.status, 400, `expected 400 for ${target}`);
      assert.equal(JSON.parse(res.body).reason, "bad_request_target");
    }
  });
});

test("wave188d server: rejects double-slash, non-slash, and control-char targets", async () => {
  await withHelperServer(makeDeps(), async (port) => {
    for (const target of ["//127.0.0.1/api/health", "http://127.0.0.1/api/health"]) {
      const res = await rawHttp(port, { path: target });
      assert.equal(res.status, 400, `expected 400 for ${JSON.stringify(target)}`);
      assert.equal(JSON.parse(res.body).reason, "bad_request_target");
    }
    // Control byte in request-target is rejected by Node's HTTP parser with 400.
    const ctrlRes = await rawHttp(port, { path: "/api/health\x01" });
    assert.equal(ctrlRes.status, 400);
  });
});

test("wave188d server: decodeIdentifier rejects encoded slashes, backslashes, invalid UTF-8, and control chars", async () => {
  const deps = makeDeps({
    testAgent: async () => ({ ok: true, latencyMs: 1, detail: "ok" }),
    removeManualAgent: async () => {},
    agentIntegrations: {
      list: async () => [],
      snippet: async () => ({ key: "claude", snippet: "" }) as never,
      install: async () => ({}) as never,
      remove: async () => ({}) as never,
      probe: async () => ({}) as never,
    },
  });
  await withHelperServer(deps, async (port) => {
    for (const seg of ["a%2Fb", "a%5Cb", "%00", "%0a", "%E2%80%8B", "%C0%AF"]) {
      const res = await rawHttp(port, {
        method: "GET",
        path: `/api/agent-integrations/${seg}/snippet`,
        headers: { Origin: `http://127.0.0.1:${port}` },
      });
      assert.equal(res.status, 400, `expected 400 for segment ${seg}, got ${res.status} ${res.body}`);
      assert.equal(JSON.parse(res.body).reason, "bad_uri_segment");
    }
    // Raw/encoded dot segments are normalized by WHATWG URL before routing and fail closed as 404.
    for (const dotPath of ["/api/agent-integrations/%2e/snippet", "/api/agents/manual/..", "/api/agents/./test"]) {
      const dotRes = await rawHttp(port, {
        method: dotPath.includes("manual") ? "DELETE" : dotPath.includes("test") ? "POST" : "GET",
        path: dotPath,
        headers: { "X-MAPR-Owner": "1" },
      });
      assert.equal(dotRes.status, 404, `expected 404 for ${dotPath}`);
    }
  });
});

test("wave188d server: POST /api/pair rejects oversized and control-char pairing codes", async () => {
  let pairCalls = 0;
  const deps = makeDeps({
    config: () => null,
    pair: async () => {
      pairCalls += 1;
      return sampleConfig();
    },
  });
  await withHelperServer(deps, async (port) => {
    for (const badCode of ["x".repeat(257), "abc\x00def", "abc\u202edef", "abc\ndef"]) {
      const res = await rawHttp(port, {
        method: "POST",
        path: "/api/pair",
        headers: { "X-MAPR-Owner": "1", "Content-Type": "application/json" },
        body: JSON.stringify({ code: badCode }),
      });
      assert.equal(res.status, 400, `expected 400 for bad code len=${badCode.length}`);
      assert.equal(JSON.parse(res.body).reason, "code_invalid");
    }
    assert.equal(pairCalls, 0);
  });
});

test("wave188d server: rejects oversized body, bad content-length, transfer-encoding, and GET body", async () => {
  await withHelperServer(makeDeps(), async (port) => {
    const tooLarge = await rawHttp(port, {
      method: "POST",
      path: "/api/pair",
      headers: { "X-MAPR-Owner": "1", "Content-Length": String(20 * 1024) },
      body: JSON.stringify({ code: "1" }),
    });
    assert.equal(tooLarge.status, 413);
    assert.equal(JSON.parse(tooLarge.body).reason, "body_too_large");

    const badLen = await rawHttp(port, {
      method: "POST",
      path: "/api/pair",
      headers: { "X-MAPR-Owner": "1", "Content-Length": "12abc" },
    });
    assert.equal(badLen.status, 400);
    if (badLen.body.trim()) assert.equal(JSON.parse(badLen.body).reason, "bad_content_length");

    const te = await rawHttp(port, {
      method: "POST",
      path: "/api/pair",
      headers: { "X-MAPR-Owner": "1", "Transfer-Encoding": "chunked" },
    });
    assert.equal(te.status, 400);
    assert.equal(JSON.parse(te.body).reason, "transfer_encoding_not_allowed");

    const getBody = await rawHttp(port, {
      method: "GET",
      path: "/api/health",
      headers: { "Content-Length": "2" },
      body: "{}",
    });
    assert.equal(getBody.status, 400);
    assert.equal(JSON.parse(getBody.body).reason, "body_not_allowed");
  });
});

test("wave188d server: rejects malformed JSON, array JSON, non-finite literal, and invalid UTF-8", async () => {
  await withHelperServer(makeDeps({ config: () => null }), async (port) => {
    const payloads: Array<string | Buffer> = [
      "{bad",
      "[1,2,3]",
      '{"x": 1e309}',
      Buffer.from([0x7b, 0xff, 0x7d]),
    ];
    for (const payload of payloads) {
      const res = await rawHttp(port, {
        method: "POST",
        path: "/api/pair",
        headers: { "X-MAPR-Owner": "1", "Content-Type": "application/json" },
        body: payload,
      });
      assert.equal(res.status, 400);
      assert.equal(JSON.parse(res.body).reason, "bad_json");
    }
  });
});

test("wave188d server: redacts unexpected internal and hub errors without leaking secrets", async () => {
  const deps = makeDeps({
    agents: async () => {
      throw new Error(`boom token=${TEST_HELPER_TOKEN} /Users/secret/file`);
    },
    hub: () => ({ listRooms: async () => { throw new HubError(502, `secret=${TEST_HELPER_TOKEN}`); } }) as never,
  });
  await withHelperServer(deps, async (port) => {
    const res1 = await rawHttp(port, { path: "/api/agents" });
    assert.equal(res1.status, 500);
    assert.equal(JSON.parse(res1.body).reason, "internal_error");
    assert.equal(res1.body.includes(TEST_HELPER_TOKEN), false);

    const res2 = await rawHttp(port, { path: "/api/rooms" });
    assert.equal(res2.status, 502);
    assert.equal(JSON.parse(res2.body).reason, "hub_request_failed");
    assert.equal(res2.body.includes(TEST_HELPER_TOKEN), false);
  });
});

// ===========================================================================
// Group 2: helper/server.ts session/headers/projection (4 tests)
// ===========================================================================

test("wave188d server: rejects duplicate ambiguous security headers with 403", async () => {
  await withHelperServer(makeDeps(), async (port) => {
    const dupHost = await rawHttp(port, { path: "/api/health", rawExtraHeaders: [`Host: 127.0.0.1:${port}`] });
    assert.equal(dupHost.status, 403);
    const dupOrigin = await rawHttp(port, {
      path: "/api/health",
      headers: { Origin: `http://127.0.0.1:${port}` },
      rawExtraHeaders: [`Origin: http://127.0.0.1:${port}`],
    });
    assert.equal(dupOrigin.status, 403);
    const dupCap = await rawHttp(port, {
      path: "/api/health",
      headers: { "X-MAPR-Capability": "a" },
      rawExtraHeaders: ["X-MAPR-Capability: b"],
    });
    assert.equal(dupCap.status, 403);
  });
});

test("wave188d server: always attaches security response headers", async () => {
  await withHelperServer(makeDeps(), async (port) => {
    for (const p of ["/api/health", "/api/hello", "/api/nonexistent"]) {
      const res = await rawHttp(port, { path: p });
      assert.equal(res.headers["x-content-type-options"], "nosniff");
      assert.equal(res.headers["referrer-policy"], "no-referrer");
      assert.equal(res.headers["cache-control"], "no-store");
    }
  });
});

test("wave188d server: /api/agents strips binaryPath and /api/helper/install fails closed with 404", async () => {
  await withHelperServer(makeDeps({ installArtifact: async () => null }), async (port) => {
    const agentsRes = await rawHttp(port, { path: "/api/agents" });
    assert.equal(agentsRes.status, 200);
    const agents = JSON.parse(agentsRes.body);
    assert.equal("binaryPath" in agents[0], false);
    assert.equal(agentsRes.body.includes("/usr/local/bin/claude"), false);

    const installRes = await rawHttp(port, { path: "/api/helper/install" });
    assert.equal(installRes.status, 404);
    assert.equal(JSON.parse(installRes.body).reason, "install_artifact_unavailable");
  });
});

test("wave188d server: local-session bootstrap is single-use and /api/session issues seat-scoped mode capability", async () => {
  const seat = sampleSeatRecord();
  const store = makeMemoryStore([seat]);
  const deps = makeDeps({ store, unpair: async () => {} });
  await withHelperServer(deps, async (port) => {
    const hello = JSON.parse((await rawHttp(port, { path: "/api/hello" })).body);
    const instance = hello.local_session.instance as string;
    const origin = `http://127.0.0.1:${port}`;

    const first = await rawHttp(port, {
      method: "POST",
      path: "/api/local-session",
      headers: { Origin: origin, "X-MAPR-Owner": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ bootstrap: TEST_BOOTSTRAP }),
    });
    assert.equal(first.status, 200);
    const cap = JSON.parse(first.body).capability as string;
    assert.ok(cap.length > 16);

    // Bootstrap replay fails closed
    const replay = await rawHttp(port, {
      method: "POST",
      path: "/api/local-session",
      headers: { Origin: origin, "X-MAPR-Owner": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ bootstrap: TEST_BOOTSTRAP }),
    });
    assert.equal(replay.status, 403);

    // Seat-scoped mode capability via Hub HMAC proof
    const expiry = Math.floor(Date.now() / 1000) + 15;
    const salt = "a".repeat(32);
    const deviceKey = createHash("sha256").update(`${salt}:${TEST_HELPER_TOKEN}`).digest();
    const sig = createHmac("sha256", deviceKey).update(`mapr-helper-mode-v1:${TEST_HELPER_ID}:${instance}:${seat.seatId}:${expiry}`).digest("hex");
    const sess = await rawHttp(port, {
      method: "POST",
      path: "/api/session",
      headers: { Origin: TEST_HUB_ORIGIN, "X-MAPR-Owner": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ seat_id: seat.seatId, proof: `${expiry}.${salt}.${sig}` }),
    });
    assert.equal(sess.status, 200);
    const modeCap = JSON.parse(sess.body).capability as string;

    // Cross-seat replay fails closed
    const wrongSeat = await rawHttp(port, {
      method: "POST",
      path: "/api/seats/other-seat/mode",
      headers: { Origin: TEST_HUB_ORIGIN, "X-MAPR-Owner": "1", "X-MAPR-Capability": modeCap, "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "watch" }),
    });
    assert.equal(wrongSeat.status, 403);

    // Unpair clears local session
    const unpair = await rawHttp(port, {
      method: "POST",
      path: "/api/unpair",
      headers: { Origin: origin, "X-MAPR-Owner": "1", "X-MAPR-Capability": cap },
    });
    assert.equal(unpair.status, 200);
    const afterUnpair = await rawHttp(port, {
      method: "POST",
      path: `/api/seats/${seat.seatId}/pause`,
      headers: { Origin: origin, "X-MAPR-Owner": "1", "X-MAPR-Capability": cap },
    });
    assert.equal(afterUnpair.status, 403);
  }, TEST_BOOTSTRAP);
});

// ===========================================================================
// Group 3: helper/serverSeatRoutes.ts (8 tests)
// ===========================================================================

test("wave188d seatRoutes: handleCreateSeat rejects invalid via values", async () => {
  const deps = makeDeps();
  await fc.assert(
    fc.asyncProperty(
      fc.oneof(fc.string().filter((s) => s !== "local" && s !== "ticket"), fc.integer(), fc.constant(null), fc.constant(undefined)),
      async (via) => {
        await assert.rejects(
          () => handleCreateSeat(deps, { via }),
          (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_via",
        );
      },
    ),
    { seed: SEED_BASE + 17, numRuns: RUNS },
  );
});

test("wave188d seatRoutes: handleCreateSeat rejects dot segments, slashes, backslashes, and control chars in agent_key", async () => {
  const deps = makeDeps();
  for (const agent_key of [".", "..", "a/b", "a\\b", "claude\n", "claude\u200b", "x".repeat(257)]) {
    await assert.rejects(
      () => handleCreateSeat(deps, { via: "local", agent_key, room_id: "room-1" }),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_agent_key",
      `expected invalid_agent_key for ${JSON.stringify(agent_key)}`,
    );
  }
});

test("wave188d seatRoutes: handleCreateSeat rejects dot segments, slashes, backslashes, and control chars in room_id", async () => {
  const deps = makeDeps({ hub: () => ({}) as never });
  for (const room_id of [".", "..", "room/1", "room\\1", "room\x001", "r".repeat(129)]) {
    await assert.rejects(
      () => handleCreateSeat(deps, { via: "local", agent_key: "claude", room_id }),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_room_id",
      `expected invalid_room_id for ${JSON.stringify(room_id)}`,
    );
  }
});

test("wave188d seatRoutes: handleCreateSeat rejects missing, control-char, and oversized ticket", async () => {
  const deps = makeDeps({ hub: () => ({}) as never });
  await assert.rejects(
    () => handleCreateSeat(deps, { via: "ticket", agent_key: "claude", ticket: "   " }),
    (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "ticket_required",
  );
  for (const ticket of ["t\n1", "t\u202e1", "t".repeat(4097)]) {
    await assert.rejects(
      () => handleCreateSeat(deps, { via: "ticket", agent_key: "claude", ticket }),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_ticket",
    );
  }
});

test("wave188d seatRoutes: seat mutation wrappers reject invalid seatId directly", async () => {
  const deps = makeDeps();
  for (const badId of ["", ".", "..", "a/b", "a\\b", "seat\n1", "s".repeat(65)]) {
    await assert.rejects(
      () => handleSetSeatResponseMode(deps, badId, { mode: "active" }),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_seat_id",
    );
    await assert.rejects(
      () => pauseSeat(deps, badId),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_seat_id",
    );
    await assert.rejects(
      () => resumeSeat(deps, badId),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_seat_id",
    );
    await assert.rejects(
      () => deleteSeat(deps, badId),
      (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_seat_id",
    );
  }
});

test("wave188d seatRoutes: handleSetSeatResponseMode rejects invalid mode and skips restart when unchanged", async () => {
  const events: string[] = [];
  const rec = sampleSeatRecord({ responseMode: "active" });
  const store = makeMemoryStore([rec]);
  const supervisor = makeMemorySupervisor(store, events);
  supervisor.statusById.set(rec.seatId, "running");
  const deps = makeDeps({ store, supervisor });

  await assert.rejects(
    () => handleSetSeatResponseMode(deps, rec.seatId, { mode: "loud" }),
    (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_response_mode",
  );
  const same = await handleSetSeatResponseMode(deps, rec.seatId, { mode: "active" });
  assert.equal(same.responseMode, "active");
  assert.deepEqual(events, []);

  const changed = await handleSetSeatResponseMode(deps, rec.seatId, { mode: "watch" });
  assert.equal(changed.responseMode, "watch");
  assert.deepEqual(events, [`stop:${rec.seatId}`, `start:${rec.seatId}`]);
});

test("wave188d seatRoutes: pauseSeat persists before stop and resumeSeat clears before start", async () => {
  const events: string[] = [];
  const rec = sampleSeatRecord();
  const baseStore = makeMemoryStore([rec]);
  const store: SeatStore = {
    ...baseStore,
    async save(seat) {
      events.push(`save:paused=${Boolean(seat.pausedAt)}`);
      await baseStore.save(seat);
    },
  };
  const supervisor = makeMemorySupervisor(baseStore, events);
  const deps = makeDeps({ store, supervisor });

  await pauseSeat(deps, rec.seatId);
  assert.deepEqual(events, ["save:paused=true", `stop:${rec.seatId}`]);
  const afterPause = await baseStore.get(rec.seatId);
  assert.equal(afterPause?.pausedSource, "local");
  assert.ok(afterPause?.pausedAt);

  // Repeat pause is idempotent (no duplicate save)
  events.length = 0;
  await pauseSeat(deps, rec.seatId);
  assert.deepEqual(events, [`stop:${rec.seatId}`]);

  events.length = 0;
  await resumeSeat(deps, rec.seatId);
  assert.deepEqual(events, ["save:paused=false", `start:${rec.seatId}`]);
  const afterResume = await baseStore.get(rec.seatId);
  assert.equal(afterResume?.pausedAt, null);
  assert.equal(afterResume?.pausedSource, null);
});

test("wave188d seatRoutes: deleteSeat keeps local record on Hub 500 and deletes on Hub 404", async () => {
  const rec = sampleSeatRecord();
  const store = makeMemoryStore([rec]);
  const deps500 = makeDeps({
    store,
    hub: () => ({ deleteSeat: async () => { throw new HubError(500, "hub_down"); } }) as never,
  });
  await assert.rejects(
    () => deleteSeat(deps500, rec.seatId),
    (err: unknown) => err instanceof HelperHttpError && err.status === 502 && err.message === "hub_delete_failed",
  );
  assert.ok(await store.get(rec.seatId));

  const deps404 = makeDeps({
    store,
    hub: () => ({ deleteSeat: async () => { throw new HubError(404, "gone"); } }) as never,
  });
  await deleteSeat(deps404, rec.seatId);
  assert.equal(await store.get(rec.seatId), null);
});

// ===========================================================================
// Group 4: helper/seats.ts (8 tests)
// ===========================================================================

test("wave188d seats: nextFreeConsolePort finds lowest gap >= SEAT_PORT_BASE", () => {
  fc.assert(
    fc.property(
      fc.array(fc.integer({ min: SEAT_PORT_BASE - 5, max: SEAT_PORT_BASE + 40 }), { maxLength: 30 }),
      (ports) => {
        const chosen = nextFreeConsolePort(ports);
        const set = new Set(ports);
        assert.ok(chosen >= SEAT_PORT_BASE);
        assert.equal(set.has(chosen), false);
        for (let p = SEAT_PORT_BASE; p < chosen; p += 1) {
          assert.equal(set.has(p), true);
        }
      },
    ),
    { seed: SEED_BASE + 25, numRuns: RUNS },
  );
});

test("wave188d seats: nextFreeConsolePort throws when range to 65535 is exhausted", () => {
  const used: number[] = [];
  for (let p = SEAT_PORT_BASE; p <= 65_535; p += 1) used.push(p);
  assert.throws(() => nextFreeConsolePort(used), /seat_console_port_exhausted/);
});

test("wave188d seats: effectiveXmtpEnv normalizes whitelist and defaults unknown inputs to dev", () => {
  const known = ["local", "dev", "production", "testnet-staging", "testnet-dev", "testnet", "mainnet"];
  fc.assert(
    fc.property(fc.constantFrom(...known), (env) => {
      assert.equal(effectiveXmtpEnv(`  ${env.toUpperCase()}  `), env);
    }),
    { seed: SEED_BASE + 27, numRuns: RUNS },
  );
  fc.assert(
    fc.property(
      fc.string().filter((s) => !known.includes(s.trim().toLowerCase())),
      (unknown) => {
        assert.equal(effectiveXmtpEnv(unknown), "dev");
      },
    ),
    { seed: SEED_BASE + 28, numRuns: RUNS },
  );
});

test("wave188d seats: createSeatStore.save rejects invalid seatId, magic keys, and path-like agentKey/roomId", async () => {
  await withTmp("w188d-store-", async (root) => {
    const store = createSeatStore(root);
    await assert.rejects(() => store.save(sampleSeatRecord({ seatId: "../bad" })), /invalid seat id/);
    for (const badToken of [".", "..", "a/b", "a\\b"]) {
      await assert.rejects(() => store.save(sampleSeatRecord({ agentKey: badToken })), /seat_record_invalid/);
      await assert.rejects(() => store.save(sampleSeatRecord({ roomId: badToken })), /seat_record_invalid/);
    }
    const polluted = JSON.parse(`{"__proto__":{"polluted":true}}`);
    await assert.rejects(() => store.save({ ...sampleSeatRecord(), ...polluted }), /seat_record_invalid/);
  });
});

test("wave188d seats: createSeatStore.list sorts stably and rejects symlink or open-mode record", async () => {
  await withTmp("w188d-store-sort-", async (root) => {
    const store = createSeatStore(root);
    await store.save(sampleSeatRecord({ seatId: "seat-b", createdAt: "2026-10-01T00:00:00.000Z" }));
    await store.save(sampleSeatRecord({ seatId: "seat-a", createdAt: "2026-10-01T00:00:00.000Z" }));
    await store.save(sampleSeatRecord({ seatId: "seat-0", createdAt: "2026-09-30T00:00:00.000Z" }));
    const listed = await store.list();
    assert.deepEqual(listed.map((r) => r.seatId), ["seat-0", "seat-a", "seat-b"]);

    const symDir = path.join(root, "seats", "seat-sym");
    await mkdir(symDir, { recursive: true, mode: 0o700 });
    await chmod(symDir, 0o700);
    await symlink(path.join(root, "seats", "seat-a", "seat.json"), path.join(symDir, "seat.json"));
    await assert.rejects(() => store.get("seat-sym"), /symlink/);

    const openFile = path.join(root, "seats", "seat-a", "seat.json");
    await chmod(openFile, 0o644);
    await assert.rejects(() => store.get("seat-a"), /permissions too open/);
  });
});

test("wave188d seats: seatEnv allowlists only PATH/HOME/LANG and never leaks parent secrets", () => {
  const prevSecret = process.env.MAPR_SECRET_LEAK_TEST_188D;
  process.env.MAPR_SECRET_LEAK_TEST_188D = "super-secret-value";
  try {
    const env = seatEnv(
      sampleSeatRecord(),
      sampleAgent(),
      { kind: "claude-code", binaryPath: "/bin/claude", sandboxDir: "/tmp/sb", timeoutMs: 30_000 },
      { hubOrigin: TEST_HUB_ORIGIN },
      { dbDir: "/db", statePath: "/state/loop.json" },
      "dev",
    );
    assert.equal(env.MAPR_SECRET_LEAK_TEST_188D, undefined);
    assert.equal(env.HUB_BASE_URL, TEST_HUB_ORIGIN);
    assert.equal(env.XMTP_MENTION_ONLY, "1");
    assert.equal(env.XMTP_ALLOW_GROUP_MEMBERS, "1");
  } finally {
    if (prevSecret === undefined) delete process.env.MAPR_SECRET_LEAK_TEST_188D;
    else process.env.MAPR_SECRET_LEAK_TEST_188D = prevSecret;
  }
});

test("wave188d seats: supervisor handles non-finite restartDelayMs without crashing or busy-looping", async () => {
  await withTmp("w188d-sup-", async (root) => {
    const rec = sampleSeatRecord();
    const store = createSeatStore(root);
    await store.save(rec);
    const entry = path.join(root, "exit-one.mjs");
    await writeFile(entry, "process.exit(1);\n", "utf8");
    const observed: number[] = [];
    const supervisor = createSeatSupervisor({
      store,
      helper: () => sampleConfig(),
      agents: async () => [sampleAgent()],
      engineFor: async () => ({ kind: "claude-code", binaryPath: process.execPath, sandboxDir: root, timeoutMs: 1000 }),
      memberEntry: entry,
      rootDir: root,
      xmtpEnv: "dev",
      markRunningMs: 5000,
      restartDelayMs: (failures) => {
        observed.push(failures);
        return Number.NaN;
      },
    });
    try {
      await supervisor.start(rec.seatId);
      const deadline = Date.now() + WAIT_TIMEOUT_MS;
      while (observed.length === 0 && Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 20));
      }
      assert.ok(observed.length >= 1, "expected child exit to invoke restartDelayMs");
      // With NaN clamped to 2000ms fallback, it must NOT immediately spin to 5 exhausted restarts inside 150ms.
      await new Promise((r) => setTimeout(r, 150));
      assert.equal(observed.length, 1, `NaN delay must fall back to 2000ms, got ${observed.length} restarts`);
    } finally {
      await supervisor.forget?.(rec.seatId);
    }
  });
});

test("wave188d seats: supervisor stop, forget, and stopAll are idempotent on missing seats", async () => {
  await withTmp("w188d-sup-idem-", async (root) => {
    const store = createSeatStore(root);
    const supervisor = createSeatSupervisor({
      store,
      helper: () => sampleConfig(),
      agents: async () => [],
      engineFor: async () => { throw new Error("unused"); },
      memberEntry: path.join(root, "missing.mjs"),
      rootDir: root,
      xmtpEnv: "dev",
    });
    try {
      await supervisor.stop("unknown-seat");
      await supervisor.stop("unknown-seat");
      await supervisor.forget?.("unknown-seat");
      await supervisor.stopAll();
      assert.deepEqual(await supervisor.views(), []);
    } finally {
      await supervisor.stopAll();
    }
  });
});

// ===========================================================================
// Group 5: helper/trayState.ts (6 tests)
// ===========================================================================

test("wave188d trayState: closed enum and finite badgeCount invariant over arbitrary floats", () => {
  const validStates = new Set(["idle", "working", "needs_you", "paused", "offline"]);
  fc.assert(
    fc.property(
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        const snap = deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking });
        assert.ok(validStates.has(snap.state));
        assert.ok(Number.isSafeInteger(snap.badgeCount) && snap.badgeCount >= 0);
        if (snap.state === "needs_you") assert.ok(snap.badgeCount > 0);
        else assert.equal(snap.badgeCount, 0);
      },
    ),
    { seed: SEED_BASE + 33, numRuns: RUNS },
  );
});

test("wave188d trayState: exact offline threshold and non-finite/negative heartbeat age", () => {
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: -10, pendingDecisions: 0, paused: false, anyWorking: true }).state, "working");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 89.999, pendingDecisions: 0, paused: false, anyWorking: false }).state, "idle");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 90, pendingDecisions: 2, paused: false, anyWorking: false }).state, "needs_you");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 90.001, pendingDecisions: 2, paused: false, anyWorking: false }).state, "offline");
  for (const age of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    assert.deepEqual(
      deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: 5, paused: false, anyWorking: true }),
      { state: "offline", badgeCount: 0 },
    );
  }
});

test("wave188d trayState: pendingDecisions normalization handles Infinity, NaN, negative, and fractions", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 1, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: Number.MAX_SAFE_INTEGER },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 1, pendingDecisions: Number.NEGATIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 1, pendingDecisions: Number.NaN, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 1, pendingDecisions: 2.9, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: 2 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 1, pendingDecisions: 0.9, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
});

test("wave188d trayState: strict precedence offline > needs_you > paused > working > idle", () => {
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 100, pendingDecisions: 1, paused: true, anyWorking: true }).state, "offline");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 1, paused: true, anyWorking: true }).state, "needs_you");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: true, anyWorking: true }).state, "paused");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: false, anyWorking: true }).state, "working");
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: false, anyWorking: false }).state, "idle");
});

test("wave188d trayState: does not mutate input signal object", () => {
  const input = Object.freeze({ seatHeartbeatAgeSeconds: -5, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: true });
  const snap = deriveTrayState(input);
  assert.equal(snap.state, "needs_you");
  assert.equal(snap.badgeCount, Number.MAX_SAFE_INTEGER);
});

test("wave188d trayState: constants aligned and noopTrayAdapter callable", () => {
  assert.equal(HEARTBEAT_INTERVAL_SECONDS, 30);
  assert.equal(HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, HEARTBEAT_INTERVAL_SECONDS * 3);
  assert.equal(noopTrayAdapter.setState("idle", 0), undefined);
});

// ===========================================================================
// Group 6: helper/pairingInstall.ts (6 tests)
// ===========================================================================

test("wave188d pairingInstall: validateDeviceLabel rejects non-string, empty, oversize, and control chars", () => {
  assert.equal(validateDeviceLabel(null), undefined);
  assert.equal(validateDeviceLabel(123), undefined);
  assert.equal(validateDeviceLabel("   "), undefined);
  assert.equal(validateDeviceLabel("a".repeat(MAX_DEVICE_LABEL_CHARS + 1)), undefined);
  fc.assert(
    fc.property(fc.constantFrom("\x00", "\n", "\r", "\t", "\x7f", "\u200b", "\u202e", "\ufeff"), (ch) => {
      assert.equal(validateDeviceLabel(`Mac${ch}Pro`), undefined);
    }),
    { seed: SEED_BASE + 39, numRuns: RUNS },
  );
});

test("wave188d pairingInstall: validateDeviceLabel rejects all-invisible Default_Ignorable labels", () => {
  for (const invisible of ["\u3164", "\u3164\u3164", "\u115f\u1160", "\u034f", " \u3164 \u200d \ufe0f "]) {
    assert.equal(validateDeviceLabel(invisible), undefined, `expected undefined for ${JSON.stringify(invisible)}`);
  }
});

test("wave188d pairingInstall: validateDeviceLabel accepts 24-codepoint CJK and emoji ZWJ sequences", () => {
  assert.equal(validateDeviceLabel(`  ${"中".repeat(24)}  `), "中".repeat(24));
  assert.equal(validateDeviceLabel("中".repeat(25)), undefined);
  assert.equal(validateDeviceLabel("Mac 👩‍💻"), "Mac 👩‍💻");
  assert.equal(validateDeviceLabel("工作机 ❤️"), "工作机 ❤️");
});

test("wave188d pairingInstall: resolveInstallArtifact returns null when installDir itself is a symlink", async () => {
  await withTmp("w188d-inst-symdir-", async (root) => {
    const realDir = path.join(root, "real");
    const linkDir = path.join(root, "link");
    await mkdir(realDir, { recursive: true });
    await writeFile(path.join(realDir, "xmtp-member-1.0.0.tar.gz"), "hello-archive");
    await symlink(realDir, linkDir);
    assert.equal(await resolveInstallArtifact(linkDir), null);
    assert.equal((await resolveInstallArtifact(realDir))?.version, "1.0.0");
  });
});

test("wave188d pairingInstall: resolveInstallArtifact skips empty/symlink files and sorts versions numerically", async () => {
  await withTmp("w188d-inst-", async (dir) => {
    const payload = Buffer.from("tarball-v10-content");
    await writeFile(path.join(dir, "xmtp-member-2.0.0.tar.gz"), "v2");
    await writeFile(path.join(dir, "xmtp-member-10.0.0.tar.gz"), payload);
    await writeFile(path.join(dir, "xmtp-member-99.0.0.tar.gz"), Buffer.alloc(0)); // empty -> skipped
    await writeFile(path.join(dir, "xmtp-member-latest.tar.gz"), "latest");
    await symlink(path.join(dir, "xmtp-member-2.0.0.tar.gz"), path.join(dir, "xmtp-member-100.0.0.tar.gz"));

    const meta = await resolveInstallArtifact(dir);
    assert.ok(meta);
    assert.equal(meta.version, "10.0.0");
    assert.equal(meta.size, payload.length);
    assert.equal(meta.sha256, createHash("sha256").update(payload).digest("hex"));
  });
});

test("wave188d pairingInstall: resolveInstallArtifact enforces maxBytes and defaultInstallDir respects env", async () => {
  await withTmp("w188d-inst-cap-", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-1.2.3.tar.gz"), Buffer.alloc(64, 1));
    assert.equal(await resolveInstallArtifact(dir, { maxBytes: 32 }), null);
    assert.equal(await resolveInstallArtifact(path.join(dir, "missing")), null);

    const prev = process.env.MAPR_HELPER_INSTALL_DIR;
    process.env.MAPR_HELPER_INSTALL_DIR = "/custom/install";
    try {
      assert.equal(defaultInstallDir("/root"), "/custom/install");
      delete process.env.MAPR_HELPER_INSTALL_DIR;
      assert.equal(defaultInstallDir("/root"), path.join("/root", "install"));
    } finally {
      if (prev === undefined) delete process.env.MAPR_HELPER_INSTALL_DIR;
      else process.env.MAPR_HELPER_INSTALL_DIR = prev;
    }
  });
});

// ===========================================================================
// Group 7: helper/discoverAssistants.ts (6 tests)
// ===========================================================================

test("wave188d discover: extractSemanticVersion accepts strict semver and rejects malformed/oversized", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 99 }),
      fc.integer({ min: 0, max: 99 }),
      fc.integer({ min: 0, max: 99 }),
      (maj, min, pat) => {
        const v = `${maj}.${min}.${pat}`;
        assert.equal(extractSemanticVersion(`tool v${v} (build)`), v);
      },
    ),
    { seed: SEED_BASE + 45, numRuns: RUNS },
  );
  assert.equal(extractSemanticVersion("01.2.3"), undefined);
  assert.equal(extractSemanticVersion("1.2.3-" + "a".repeat(30)), undefined);
  assert.equal(extractSemanticVersion(null), undefined);
  assert.equal(extractSemanticVersion("x".repeat(5000) + "1.2.3"), undefined);
});

test("wave188d discover: sanitizeAssistantDiscoveryReport deduplicates first-wins and drops unknown ids", () => {
  const report = sanitizeAssistantDiscoveryReport({
    checkedAt: "2026-10-01T00:00:00.000Z",
    assistants: [
      { id: "unknown", installed: true, version: "9.9.9" },
      { id: "codex", installed: false },
      { id: "codex", installed: true, version: "1.2.3" },
      { id: "claude", installed: true, version: "v2.0.1", extraPath: "/secret" },
    ],
  }, "2026-10-01T00:00:00.000Z");
  assert.deepEqual(report.assistants.map((a) => a.id), ASSISTANT_DISCOVERY_SPECS.map((s) => s.id));
  assert.equal(report.assistants.find((a) => a.id === "codex")?.installed, false);
  const claude = report.assistants.find((a) => a.id === "claude");
  assert.equal(claude?.installed, true);
  assert.equal(claude?.version, "2.0.1");
  assert.equal("extraPath" in (claude ?? {}), false);
});

test("wave188d discover: sanitizeAssistantDiscoveryReport rejects impossible checkedAt timestamps", () => {
  const r1 = sanitizeAssistantDiscoveryReport({ checkedAt: "2026-02-31T00:00:00.000Z", assistants: [] }, "2026-10-01T00:00:00.000Z");
  assert.equal(r1.checkedAt, "2026-10-01T00:00:00.000Z");
  const r2 = sanitizeAssistantDiscoveryReport({ checkedAt: "bad", assistants: [] }, "also-bad");
  assert.equal(r2.checkedAt, "1970-01-01T00:00:00.000Z");
});

test("wave188d discover: discoverAssistants handles throwing probes and respects totalTimeoutMs", async () => {
  const r = await discoverAssistants({
    searchDirs: ["/bin"],
    isExecutable: async () => { throw new Error("eacces"); },
    probeTimeoutMs: 500,
    totalTimeoutMs: 500,
    nowIso: () => "2026-10-01T00:00:00.000Z",
  });
  assert.equal(r.assistants.length, ASSISTANT_DISCOVERY_SPECS.length);
  assert.ok(r.assistants.every((a) => !a.installed));

  const started = Date.now();
  const slow = await discoverAssistants({
    searchDirs: ["/bin"],
    isExecutable: async () => {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      return false;
    },
    probeTimeoutMs: 200,
    totalTimeoutMs: 80,
    nowIso: () => "2026-10-01T00:00:00.000Z",
  });
  assert.ok(Date.now() - started < 1500);
  assert.ok(slow.assistants.every((a) => !a.installed));
});

test("wave188d discover: childEnvPath excludes entries containing PATH delimiter or control chars", async () => {
  await withTmp("w188d-disc-env-", async (dir) => {
    const outFile = path.join(dir, "captured-path.txt");
    const script = path.join(dir, "claude");
    await writeFile(script, `#!/bin/sh\nprintf '%s' "$PATH" > ${JSON.stringify(outFile)}\necho "claude 1.2.3"\n`, "utf8");
    await chmod(script, 0o755);
    const badDirWithColon = `${dir}:/evil/injected`;
    const badDirWithCtrl = `${dir}\n/evil`;
    const report = await discoverAssistants({
      platform: "linux",
      searchDirs: [badDirWithColon, badDirWithCtrl, dir],
      probeTimeoutMs: 3000,
      totalTimeoutMs: 3000,
      nowIso: () => "2026-10-01T00:00:00.000Z",
    });
    const claude = report.assistants.find((a) => a.id === "claude");
    assert.equal(claude?.installed, true);
    const { readFile } = await import("node:fs/promises");
    const capturedPath = await readFile(outFile, "utf8");
    const entries = capturedPath.split(":");
    assert.equal(entries.includes("/evil/injected"), false);
    assert.equal(entries.some((e) => e.includes("\n")), false);
    assert.equal(entries.includes(dir), true);
  });
});

test("wave188d discover: formatAssistantDiscoveryReport emits readable Chinese lines without paths", () => {
  const report = sanitizeAssistantDiscoveryReport({
    checkedAt: "2026-10-01T00:00:00.000Z",
    assistants: [{ id: "claude", installed: true, version: "1.2.3" }],
  }, "2026-10-01T00:00:00.000Z");
  const text = formatAssistantDiscoveryReport(report);
  assert.ok(text.includes("Claude Code"));
  assert.ok(text.includes("1.2.3"));
  assert.equal(text.includes("/usr/"), false);
});

// ===========================================================================
// Group 8: helper/activitySync.ts (6 tests)
// ===========================================================================

async function writeSignedLedger(rootDir: string, seat: SeatRecord, count: number): Promise<void> {
  const stateDir = path.join(rootDir, "seats", seat.seatId, "state");
  await mkdir(stateDir, { recursive: true, mode: 0o700 });
  const file = path.join(stateDir, "ledger.jsonl");
  for (let i = 0; i < count; i += 1) {
    const entry = buildLedgerEntry({
      now: new Date(Date.parse("2026-10-01T00:00:00.000Z") + i * 1000),
      kind: "consent_approved",
      requestId: `req-${i + 1}`,
      peer: TEST_OWNER_ADDRESS,
      scope: "calendar.free_busy",
    });
    await appendLedger(file, entry, { baseSignerKey: TEST_WALLET_KEY });
  }
}

test("wave188d activitySync: prunes retired seat cursors and keeps live seat cursors", async () => {
  await withTmp("w188d-act-prune-", async (root) => {
    const seat = sampleSeatRecord();
    const store = makeMemoryStore([seat]);
    const progress: ActivitySyncProgress = {
      checkpointSeq: new Map([["seat-1", 2], ["retired-seat", 9]]),
      activitySeq: new Map([["seat-1", 3], ["retired-seat", 12]]),
    };
    await syncSeatActivityToHub(root, store, { reportCheckpoints: async () => {}, reportActivity: async () => {} } as never, progress);
    assert.equal(progress.checkpointSeq.has("retired-seat"), false);
    assert.equal(progress.activitySeq.has("retired-seat"), false);
    assert.equal(progress.checkpointSeq.get("seat-1"), 2);
    assert.equal(progress.activitySeq.get("seat-1"), 3);
  });
});

test("wave188d activitySync: resets corrupted NaN/Infinity/negative/float cursors so sync recovers", async () => {
  await withTmp("w188d-act-corrupt-", async (root) => {
    const seat = sampleSeatRecord();
    await writeSignedLedger(root, seat, 2);
    const store = makeMemoryStore([seat]);
    for (const badCursor of [Number.NaN, Number.POSITIVE_INFINITY, -5, 1.5]) {
      const uploaded: unknown[] = [];
      const progress: ActivitySyncProgress = {
        checkpointSeq: new Map([[seat.seatId, badCursor]]),
        activitySeq: new Map([[seat.seatId, badCursor]]),
      };
      await syncSeatActivityToHub(root, store, {
        reportCheckpoints: async () => {},
        reportActivity: async (batch: unknown[]) => { uploaded.push(...batch); },
      } as never, progress);
      assert.equal(uploaded.length, 2, `expected recovery for bad cursor ${badCursor}`);
      assert.equal(progress.activitySeq.get(seat.seatId), 2);
      assert.equal(progress.checkpointSeq.has(seat.seatId), false);
    }
  });
});

test("wave188d activitySync: skips seats with unsafe roomId, seatId, or wallet key", async () => {
  await withTmp("w188d-act-skip-", async (root) => {
    const seats = [
      sampleSeatRecord({ seatId: "s1", roomId: "." }),
      sampleSeatRecord({ seatId: "s2", roomId: ".." }),
      sampleSeatRecord({ seatId: "s3", roomId: "bad room" }),
      sampleSeatRecord({ seatId: "s4", roomId: "r\u200b1" }),
      sampleSeatRecord({ seatId: "s5", roomId: "x".repeat(37) }),
      sampleSeatRecord({ seatId: "s6", xmtpWalletKey: "not-a-key" }),
    ];
    let calls = 0;
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(root, makeMemoryStore(seats), {
      reportCheckpoints: async () => { calls += 1; },
      reportActivity: async () => { calls += 1; },
    } as never, progress);
    assert.equal(calls, 0);
  });
});

test("wave188d activitySync: does not advance activitySeq when reportActivity fails", async () => {
  await withTmp("w188d-act-fail-", async (root) => {
    const seat = sampleSeatRecord();
    await writeSignedLedger(root, seat, 2);
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(root, makeMemoryStore([seat]), {
      reportCheckpoints: async () => {},
      reportActivity: async () => { throw new Error("network_down"); },
    } as never, progress);
    assert.equal(progress.activitySeq.get(seat.seatId), undefined);
  });
});

test("wave188d activitySync: caps uploaded activity batch at 50 events sorted ascending by seq", async () => {
  await withTmp("w188d-act-cap-", async (root) => {
    const seat = sampleSeatRecord();
    await writeSignedLedger(root, seat, 55);
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    const batches: Array<Array<{ stream_seq: number }>> = [];
    await syncSeatActivityToHub(root, makeMemoryStore([seat]), {
      reportCheckpoints: async () => {},
      reportActivity: async (batch: Array<{ stream_seq: number }>) => { batches.push(batch); },
    } as never, progress);
    assert.equal(batches.length, 1);
    assert.equal(batches[0].length, 50);
    assert.equal(batches[0][0].stream_seq, 1);
    assert.equal(batches[0][49].stream_seq, 50);
    assert.equal(progress.activitySeq.get(seat.seatId), 50);
  });
});

test("wave188d activitySync: does not advance checkpointSeq when ledger verification fails", async () => {
  await withTmp("w188d-act-cp-", async (root) => {
    const seat = sampleSeatRecord();
    const stateDir = path.join(root, "seats", seat.seatId, "state");
    await mkdir(stateDir, { recursive: true, mode: 0o700 });
    await writeFile(path.join(stateDir, "ledger-checkpoint.json"), "{not-json");
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    let cpCalls = 0;
    await syncSeatActivityToHub(root, makeMemoryStore([seat]), {
      reportCheckpoints: async () => { cpCalls += 1; },
      reportActivity: async () => {},
    } as never, progress);
    assert.equal(cpCalls, 0);
    assert.equal(progress.checkpointSeq.has(seat.seatId), false);
  });
});

// ===========================================================================
// Group 9: connectors/localCalendar.ts (5 tests)
// ===========================================================================

test("wave188d localCalendar: constructor rejects empty, whitespace, non-string, and control-char paths", () => {
  for (const badPath of ["", "   ", "/tmp/cal\x00.json", "/tmp/cal\n.json", null as unknown as string]) {
    assert.throws(() => new LocalCalendarConnector(badPath), /Invalid calendar file path/);
  }
});

test("wave188d localCalendar: fetch rejects unsupported scopes", async () => {
  const conn = new LocalCalendarConnector("/nonexistent-calendar-188d.json");
  await assert.rejects(() => conn.fetch("gmail.send", { date_from: "2026-10-01", date_to: "2026-10-02" }), /Unsupported scope/);
});

test("wave188d localCalendar: fetch rejects reversed, impossible, array, and non-object constraints", async () => {
  const conn = new LocalCalendarConnector("/nonexistent-calendar-188d.json");
  const bad = [
    null,
    [],
    { date_from: "2026-10-05", date_to: "2026-10-01" },
    { date_from: "2026-02-30", date_to: "2026-03-01" },
    { date_from: "not-a-date", date_to: "2026-10-01" },
  ];
  for (const constraints of bad) {
    await assert.rejects(() => conn.fetch("calendar.free_busy", constraints), /Invalid calendar date constraints/);
  }
});

test("wave188d localCalendar: fetch rejects unexpected extra keys in constraints", async () => {
  const conn = new LocalCalendarConnector("/nonexistent-calendar-188d.json");
  await assert.rejects(
    () => conn.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02", evil: true }),
    /Invalid calendar date constraints/,
  );
  const withProto = JSON.parse('{"date_from":"2026-10-01","date_to":"2026-10-02","__proto__":{"x":1}}');
  await assert.rejects(
    () => conn.fetch("calendar.free_busy", withProto),
    /Invalid calendar date constraints/,
  );
});

test("wave188d localCalendar: returns clamped sorted free/busy slots without titles/notes/attendees", async () => {
  await withTmp("w188d-cal-", async (dir) => {
    const file = path.join(dir, "calendar.json");
    await writeFile(file, JSON.stringify([
      { start: "2026-10-02T12:00:00Z", end: "2026-10-03T12:00:00Z", title: "SECRET-TITLE", notes: "SECRET-NOTE", attendees: ["a@b.com"] },
      { start: "2026-09-30T22:00:00Z", end: "2026-10-01T02:00:00Z", title: "EARLY" },
      { start: "2026-10-01T09:00:00Z", end: "2026-10-01T08:00:00Z", title: "REVERSED" },
    ]));
    const conn = new LocalCalendarConnector(file);
    const out = await conn.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02" }) as {
      scope: string;
      busy: Array<{ start: string; end: string }>;
    };
    assert.equal(out.scope, "calendar.free_busy");
    assert.equal(out.busy.length, 2);
    assert.equal(out.busy[0].start, "2026-10-01T00:00:00.000Z");
    assert.equal(out.busy[1].end, "2026-10-03T00:00:00.000Z");
    const serialized = JSON.stringify(out);
    assert.equal(serialized.includes("SECRET"), false);
    assert.equal(serialized.includes("a@b.com"), false);
  });
});

// ===========================================================================
// Group 10: consentQueue.ts (7 tests)
// ===========================================================================

test("wave188d consentQueue: pendingCount('') returns 0 instead of counting all pending", async () => {
  await withTmp("w188d-cq-empty-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    await queue.add(makePendingConsent({ request_id: "r1" }));
    assert.equal(queue.pendingCount(), 1);
    assert.equal(queue.pendingCount(TEST_OWNER_ADDRESS), 1);
    assert.equal(queue.pendingCount(""), 0);
  });
});

test("wave188d consentQueue: add rejects whitespace-only request_id, requester, and scope", async () => {
  await withTmp("w188d-cq-ws-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    await assert.rejects(() => queue.add(makePendingConsent({ request_id: "   " })), /invalid_consent_item/);
    await assert.rejects(() => queue.add(makePendingConsent({ requester: "   " })), /invalid_consent_item/);
    await assert.rejects(() => queue.add(makePendingConsent({ scope: "   " })), /invalid_consent_item/);
  });
});

test("wave188d consentQueue: add deduplicates and enforces per-requester pending cap", async () => {
  await withTmp("w188d-cq-cap-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    assert.equal(await queue.add(makePendingConsent({ request_id: "dup-1" })), "added");
    assert.equal(await queue.add(makePendingConsent({ request_id: "dup-1" })), "duplicate");
    for (let i = 1; i < MAX_PENDING_PER_REQUESTER; i += 1) {
      assert.equal(await queue.add(makePendingConsent({ request_id: `cap-${i}` })), "added");
    }
    assert.equal(await queue.add(makePendingConsent({ request_id: "cap-overflow" })), "full");
    assert.equal(queue.pendingCount(TEST_OWNER_ADDRESS), MAX_PENDING_PER_REQUESTER);
  });
});

test("wave188d consentQueue: load fails closed on corrupt JSON, duplicates, unknown keys, and > MAX_QUEUE_ITEMS", async () => {
  await withTmp("w188d-cq-load-", async (dir) => {
    const file = path.join(dir, "q.json");
    const q = new ConsentQueue(file);
    await writeFile(file, "{bad");
    await assert.rejects(() => q.load(), /corrupt/);

    const item = { ...makePendingConsent(), status: "pending", kind: "data", expires_at: "2026-10-01T00:10:00.000Z" };
    await writeFile(file, JSON.stringify([item, item]));
    await assert.rejects(() => q.load(), /corrupt/);

    await writeFile(file, `[{"request_id":"r1","__proto__":{"x":1}}]`);
    await assert.rejects(() => q.load(), /corrupt/);

    const overflow = Array.from({ length: MAX_QUEUE_ITEMS + 1 }, (_, i) => ({
      ...item,
      request_id: `r-${i}`,
      status: "completed",
    }));
    await writeFile(file, JSON.stringify(overflow));
    await assert.rejects(() => q.load(), /corrupt/);
  });
});

test("wave188d consentQueue: terminal states have no outgoing transitions", async () => {
  const terminals = ["completed", "denied", "expired", "uncertain"] as const;
  const targets = ["pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain"] as const;
  await withTmp("w188d-cq-term-", async (dir) => {
    await fc.assert(
      fc.asyncProperty(
        fc.constantFrom(...terminals),
        fc.constantFrom(...targets),
        slugArb,
        async (terminal, target, suffix) => {
          const queue = new ConsentQueue(path.join(dir, `q-${suffix}.json`));
          const id = `t-${suffix}`;
          await queue.add(makePendingConsent({ request_id: id, kind: "action" }));
          if (terminal === "denied" || terminal === "expired") {
            await queue.claim(id, terminal);
          } else {
            await queue.claim(id, "approved");
            await queue.transition(id, "executing");
            await queue.transition(id, terminal);
          }
          assert.equal(await queue.transition(id, target), null);
        },
      ),
      { seed: SEED_BASE + 66, numRuns: 16 },
    );
  });
});

test("wave188d consentQueue: recoverAfterLoad moves executing to uncertain and patchUncertainReceipt preserves status", async () => {
  await withTmp("w188d-cq-rec-", async (dir) => {
    const file = path.join(dir, "q.json");
    const q1 = new ConsentQueue(file);
    await q1.add(makePendingConsent({ request_id: "ex-1", kind: "action" }));
    await q1.claim("ex-1", "approved");
    await q1.transition("ex-1", "executing", new Date("2026-10-01T00:01:00.000Z"), { attempt_at: "2026-10-01T00:01:00.000Z" });
    await q1.add(makePendingConsent({ request_id: "aw-1", kind: "action" }));
    await q1.claim("aw-1", "approved");
    await q1.transition("aw-1", "awaiting_receipt");

    const q2 = new ConsentQueue(file);
    await q2.load();
    const changed = await q2.recoverAfterLoad();
    assert.deepEqual(changed.map((i) => i.request_id), ["ex-1"]);
    assert.equal(q2.get("ex-1")?.status, "uncertain");
    assert.equal(q2.get("aw-1")?.status, "awaiting_receipt");

    const patched = await q2.patchUncertainReceipt("ex-1", { result_summary: "verified" }, new Date("2026-10-01T00:02:00.000Z"));
    assert.equal(patched?.status, "uncertain");
    assert.equal(patched?.result_summary, "verified");
    assert.equal(await q2.patchUncertainReceipt("aw-1", { result_summary: "nope" }), null);
  });
});

test("wave188d consentQueue: denyAllPendingForRequester cancels only matching pending/approved", async () => {
  await withTmp("w188d-cq-denyall-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    const otherAddr = "0x" + "1".repeat(40);
    await queue.add(makePendingConsent({ request_id: "p1" }));
    await queue.add(makePendingConsent({ request_id: "a1" }));
    await queue.claim("a1", "approved");
    await queue.add(makePendingConsent({ request_id: "e1", kind: "action" }));
    await queue.claim("e1", "approved");
    await queue.transition("e1", "executing");
    await queue.add(makePendingConsent({ request_id: "other-peer", requester: otherAddr }));

    const denied = await queue.denyAllPendingForRequester(TEST_OWNER_ADDRESS, "conv-1", new Date("2026-10-01T00:02:00.000Z"));
    assert.deepEqual(denied.sort(), ["a1", "p1"]);
    assert.equal(queue.get("e1")?.status, "executing");
    assert.equal(queue.get("other-peer")?.status, "pending");
  });
});

// ===========================================================================
// Group 11: consentActions.ts (6 tests)
// ===========================================================================

test("wave188d consentActions: approveConsent fails closed as expired when expires_at and created_at are unparseable", async () => {
  await withTmp("w188d-ca-exp-", async (dir) => {
    const file = path.join(dir, "q.json");
    const corruptQueue = {
      get: () => ({
        ...makePendingConsent({ request_id: "bad-ts", created_at: "not-a-date" }),
        status: "pending" as const,
        kind: "data" as const,
        expires_at: "also-not-a-date",
      }),
      claim: async () => null,
    } as unknown as ConsentQueue;
    let denied = false;
    const realQueue = new ConsentQueue(file);
    await realQueue.add(makePendingConsent({ request_id: "bad-ts" }));
    const wrapper = new Proxy(realQueue, {
      get(target, prop) {
        if (prop === "get") return corruptQueue.get;
        if (prop === "claim") {
          return async (id: string, status: "approved" | "denied" | "expired", now?: Date) => {
            if (status === "expired") denied = true;
            return target.claim(id, status, now);
          };
        }
        return (target as any)[prop];
      },
    });
    const res = await approveConsent("bad-ts", makeActionDeps(wrapper));
    assert.deepEqual(res, { ok: false, reason: "expired" });
    assert.equal(denied, true);
  });
});

test("wave188d consentActions: concurrent approveConsent succeeds at most once", async () => {
  await withTmp("w188d-ca-double-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    await queue.add(makePendingConsent({ request_id: "race-1" }));
    const sent: string[] = [];
    const deps = makeActionDeps(queue, {
      loadCalendar: async () => [],
      send: async (_conv, text) => { sent.push(text); },
    });
    const results = await Promise.all([approveConsent("race-1", deps), approveConsent("race-1", deps)]);
    assert.equal(results.filter((r) => r.ok).length, 1);
    assert.equal(results.filter((r) => !r.ok && r.reason === "not_pending").length, 1);
    assert.equal(sent.length, 1);
  });
});

test("wave188d consentActions: denyConsent is idempotent on repeated calls", async () => {
  await withTmp("w188d-ca-deny-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    await queue.add(makePendingConsent({ request_id: "deny-1" }));
    const sent: string[] = [];
    const deps = makeActionDeps(queue, { send: async (_c, t) => { sent.push(t); } });
    assert.deepEqual(await denyConsent("deny-1", "owner_denied", deps), { ok: true });
    assert.deepEqual(await denyConsent("deny-1", "owner_denied", deps), { ok: false, reason: "not_pending" });
    assert.equal(sent.length, 1);
  });
});

test("wave188d consentActions: approveConsent blocks revoked requester before claim and before send", async () => {
  await withTmp("w188d-ca-rev-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    await queue.add(makePendingConsent({ request_id: "rev-1" }));
    let sent = 0;
    const r1 = await approveConsent("rev-1", makeActionDeps(queue, {
      isRequesterRevoked: () => true,
      send: async () => { sent += 1; },
    }));
    assert.deepEqual(r1, { ok: false, reason: "requester_revoked" });
    assert.equal(queue.get("rev-1")?.status, "pending");

    let checks = 0;
    const r2 = await approveConsent("rev-1", makeActionDeps(queue, {
      loadCalendar: async () => [],
      isRequesterRevoked: () => {
        checks += 1;
        return checks >= 2;
      },
      send: async () => { sent += 1; },
    }));
    assert.deepEqual(r2, { ok: false, reason: "requester_revoked" });
    assert.equal(sent, 0);
  });
});

test("wave188d consentActions: resendReceipt dedupes in-flight, enforces resend cap, and blocks revoked requester", async () => {
  await withTmp("w188d-ca-resend-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    const now = new Date("2026-10-01T00:01:00.000Z");
    const outbox = await signedActionReceiptOutbox({ requestId: "rs-1", requester: TEST_OWNER_ADDRESS, now });
    await queue.add(makePendingConsent({ request_id: "rs-1", kind: "action", scope: "gmail.send", constraints: { date_from: "", date_to: "" } }));
    await queue.claim("rs-1", "approved", now);
    await queue.transition("rs-1", "awaiting_receipt", now, { outbox, outbox_at: now.toISOString(), result_status: "executed", resend_count: 0 });

    let release!: () => void;
    let sendCalls = 0;
    const deps = makeActionDeps(queue, {
      now: () => now,
      send: async () => {
        sendCalls += 1;
        await new Promise<void>((resolve) => { release = resolve; });
      },
    });
    const p1 = resendReceipt("rs-1", deps);
    const p2 = resendReceipt("rs-1", deps);
    const deadline = Date.now() + WAIT_TIMEOUT_MS;
    while (!release && Date.now() < deadline) await new Promise((r) => setTimeout(r, 10));
    assert.ok(release, "send should have started");
    release();
    const [r1, r2] = await Promise.all([p1, p2]);
    assert.deepEqual(r1, { ok: true });
    assert.deepEqual(r2, { ok: true });
    assert.equal(sendCalls, 1);

    // Resend cap and revocation
    const outbox2 = await signedActionReceiptOutbox({ requestId: "rs-2", requester: TEST_OWNER_ADDRESS, now });
    await queue.add(makePendingConsent({ request_id: "rs-2", kind: "action", scope: "gmail.send", constraints: { date_from: "", date_to: "" } }));
    await queue.claim("rs-2", "approved", now);
    await queue.transition("rs-2", "awaiting_receipt", now, { outbox: outbox2, outbox_at: now.toISOString(), result_status: "executed", resend_count: MAX_RECEIPT_RESENDS });
    assert.deepEqual(await resendReceipt("rs-2", makeActionDeps(queue, { now: () => now })), { ok: false, reason: "resend_cap" });
    assert.deepEqual(await resendReceipt("rs-2", makeActionDeps(queue, { now: () => now, isRequesterRevoked: () => true })), { ok: false, reason: "requester_revoked" });
  });
});

test("wave188d consentActions: expireDue transitions pending/approved, isolates send failures, skips executing", async () => {
  await withTmp("w188d-ca-expdue-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "q.json"));
    const created = "2026-10-01T00:00:00.000Z";
    await queue.add(makePendingConsent({ request_id: "exp-p", created_at: created }));
    await queue.add(makePendingConsent({ request_id: "exp-a", created_at: created }));
    await queue.claim("exp-a", "approved");
    await queue.add(makePendingConsent({ request_id: "keep-e", kind: "action", created_at: created }));
    await queue.claim("keep-e", "approved");
    await queue.transition("keep-e", "executing");

    const count = await expireDue(makeActionDeps(queue, {
      now: () => new Date("2026-10-01T01:00:00.000Z"),
      send: async () => { throw new Error("send_boom"); },
    }));
    assert.equal(count, 2);
    assert.equal(queue.get("exp-p")?.status, "expired");
    assert.equal(queue.get("exp-a")?.status, "expired");
    assert.equal(queue.get("keep-e")?.status, "executing");
  });
});

// ===========================================================================
// Group 12: consentCardView.ts (6 tests)
// ===========================================================================

test("wave188d consentCardView: masks both 40-hex addresses and 64-hex private keys in purposeLabel", () => {
  const now = new Date("2026-10-01T00:00:00.000Z");
  fc.assert(
    fc.property(ethAddress(), hexText(64), (addr, pkHex) => {
      const card = consentCardView({
        request_id: "r1",
        requester: addr,
        scope: "gmail.send",
        kind: "action",
        status: "pending",
        purpose: `send from ${addr} key=0x${pkHex}`,
      }, now);
      assert.equal(card.purposeLabel.includes(addr), false);
      assert.equal(card.purposeLabel.includes(pkHex.slice(-16)), false);
      assert.ok(card.purposeLabel.includes("（已隐藏地址）"));
    }),
    { seed: SEED_BASE + 75, numRuns: RUNS },
  );
});

test("wave188d consentCardView: redacts scope case-insensitively and with regex metacharacters", () => {
  const now = new Date("2026-10-01T00:00:00.000Z");
  const c1 = consentCardView({
    request_id: "r1",
    requester: TEST_OWNER_ADDRESS,
    scope: "gmail.send",
    kind: "action",
    status: "pending",
    purpose: "allow GMAIL.SEND and Gmail.Send now",
  }, now);
  assert.equal(/gmail\.send/i.test(c1.purposeLabel), false);
  assert.ok(c1.purposeLabel.includes("（已隐藏范围）"));

  const c2 = consentCardView({
    request_id: "r2",
    requester: TEST_OWNER_ADDRESS,
    scope: "a.b+c(1)",
    kind: "action",
    status: "pending",
    purpose: "run A.B+C(1) please",
  }, now);
  assert.equal(/a\.b\+c\(1\)/i.test(c2.purposeLabel), false);
});

test("wave188d consentCardView: unknown scope falls back to high risk, allowBulk=false, canRevoke=approved only", () => {
  const now = new Date("2026-10-01T00:00:00.000Z");
  for (const magicScope of ["valueOf", "toString", "constructor", "__proto__", "hasOwnProperty"]) {
    const card = consentCardView({ request_id: "r", requester: TEST_OWNER_ADDRESS, scope: magicScope, kind: "action", status: "pending" }, now);
    assert.equal(card.riskLevel, "high", `expected high risk for magic scope ${magicScope}`);
    assert.equal(card.allowBulk, false, `expected allowBulk=false for magic scope ${magicScope}`);
  }
  fc.assert(
    fc.property(
      fc.constantFrom("pending", "approved", "denied", "expired", "completed", "uncertain"),
      fc.string({ minLength: 4, maxLength: 20 }).filter((s) => !["calendar.free_busy", "task.run", "gmail.send", "email.receipt"].includes(s)),
      (status, scope) => {
        const card = consentCardView({ request_id: "r", requester: TEST_OWNER_ADDRESS, scope, kind: "data", status }, now);
        assert.equal(card.riskLevel, "high");
        assert.equal(card.allowBulk, false);
        assert.equal(card.canRevoke, status === "approved");
      },
    ),
    { seed: SEED_BASE + 77, numRuns: RUNS },
  );
});

test("wave188d consentCardView: strips control chars and truncates purpose without splitting surrogate pairs", () => {
  const now = new Date("2026-10-01T00:00:00.000Z");
  const purpose = "a".repeat(278) + "😀" + "tail";
  const card = consentCardView({
    request_id: "r",
    requester: TEST_OWNER_ADDRESS,
    scope: "calendar.free_busy",
    kind: "data",
    status: "pending",
    purpose: `hi\x00\u202e${purpose}`,
  }, now);
  assert.ok(card.purposeLabel.length <= 280);
  assert.equal(/[\x00\u202e]/.test(card.purposeLabel), false);
  assert.equal(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/u.test(card.purposeLabel), false);
  assert.ok(card.purposeLabel.endsWith("…"));
});

test("wave188d consentCardView: humanizeExpiry handles all time windows and invalid dates", () => {
  const now = new Date("2026-10-01T00:00:00.000Z");
  const base = { request_id: "r", requester: TEST_OWNER_ADDRESS, scope: "calendar.free_busy", kind: "data", status: "pending" };
  assert.equal(consentCardView(base, now).expiresLabel, "只用这一次");
  assert.equal(consentCardView({ ...base, expires_at: "bad" }, now).expiresLabel, "只用这一次");
  assert.equal(consentCardView({ ...base, expires_at: "2026-09-30T23:59:59.000Z" }, now).expiresLabel, "已经过期了");
  assert.equal(consentCardView({ ...base, expires_at: "2026-10-01T00:00:30.000Z" }, now).expiresLabel, "只用这一次");
  assert.equal(consentCardView({ ...base, expires_at: "2026-10-01T00:05:00.000Z" }, now).expiresLabel, "5 分钟内有效");
  assert.equal(consentCardView({ ...base, expires_at: "2026-10-01T03:00:00.000Z" }, now).expiresLabel, "3 小时内有效");
  assert.equal(consentCardView({ ...base, expires_at: "2026-10-01T03:00:00.000Z" }, new Date(Number.NaN)).expiresLabel, "只用这一次");
});

test("wave188d consentCardView: maskSecretValue redacts short/control-padded secrets and receiptView returns copies", () => {
  assert.equal(maskSecretValue("short"), "••••••");
  assert.equal(maskSecretValue("12345678"), "••••••");
  assert.equal(maskSecretValue("ab\x00\x01\x02cd\x03ef"), "••••••");
  assert.equal(maskSecretValue(null as unknown as string), "••••••");
  assert.equal(maskSecretValue("sk-live-secret-99"), "sk••••••99（17 字符，已掩码）");

  const copy = receiptView();
  copy.will.push("mutated");
  assert.equal(PERMISSION_RECEIPT.will.includes("mutated"), false);
});
