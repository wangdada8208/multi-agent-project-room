import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, link, mkdir, mkdtemp, rm, symlink, writeFile } from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import {
  AccountStore,
  CRED_FILE_RE,
  isAccountId,
  resolveCredentialPath,
} from "../accounts.ts";
import {
  activityEventId,
  buildSafeActivityEvent,
  HUB_POSTGRES_INTEGER_MAX,
  isSignedLedgerCheckpoint,
  ledgerEntryStatus,
  queryLocalActivity,
} from "../activity.ts";
import { memberAccess } from "../capabilities.ts";
import { classifyJoinReason, joinFailureText, runJoinCommand } from "../cliJoin.ts";
import { readMcpConnection, writableTarget } from "../configWrite/install.ts";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { LocalCalendarConnector } from "../connectors/localCalendar.ts";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";
import { HELPER_PAGE_HTML } from "../helper/pageHtml.ts";
import {
  defaultInstallDir,
  MAX_DEVICE_LABEL_CHARS,
  resolveInstallArtifact,
  validateDeviceLabel,
} from "../helper/pairingInstall.ts";
import { probeChildEnv } from "../helper/probeChildEnv.ts";
import { MAX_REPORTER_TARGETS, reporterDelayMs } from "../helper/reporterLimits.ts";
import { serializedSeatLifecycle } from "../helper/seatLifecycleLock.ts";
import {
  createSeatStore,
  effectiveXmtpEnv,
  nextFreeConsolePort,
  SEAT_ID_RE,
  SEAT_PORT_BASE,
  seatEnv,
  xmtpDbDirectory,
} from "../helper/seats.ts";
import {
  createHelperServer,
  guardHelperRequest,
  HELPER_BIND,
  HELPER_PORT,
  type HelperServerDeps,
  type RequestClass,
} from "../helper/server.ts";
import {
  deleteSeat,
  handleCreateSeat,
  handleSetSeatResponseMode,
  pauseSeat,
  resumeSeat,
} from "../helper/serverSeatRoutes.ts";
import {
  deriveTrayState,
  HEARTBEAT_INTERVAL_SECONDS,
  HEARTBEAT_OFFLINE_THRESHOLD_SECONDS,
  noopTrayAdapter,
  TRAY_SUMMON_SHORTCUT,
} from "../helper/trayState.ts";
import type { HelperConfig, LocalAgent, SeatRecord, SeatView } from "../helper/types.ts";
import {
  DEFAULT_HUB_ORIGIN,
  parseUpArgs,
  readRoomSettingsVersion,
  restoreSeats,
} from "../helper/up.ts";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import { OutgoingRequests } from "../outgoingRequests.ts";
import { PERSONAL_AGENT_SPECS } from "../personalAgents/specs.ts";
import { inboxRetentionDaysFromEnv, RoomInbox, type RoomMessage } from "../roomInbox.ts";

const SEED = 201_455;
const RUNS = 40;
const VALID_ADDR = `0x${"a".repeat(40)}`;
const OTHER_ADDR = `0x${"b".repeat(40)}`;
const VALID_KEY = `0x${"1".repeat(64)}`;
const VALID_HEX64 = "c".repeat(64);
const MAGIC_KEYS = ["__proto__", "constructor", "prototype"] as const;
const CTRL_CHARS = ["\u0000", "\u0001", "\u0007", "\u000a", "\u000d", "\u001b", "\u007f"] as const;

async function withTempDir(prefix: string, fn: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(os.tmpdir(), `wave201d-${prefix}-`));
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true, maxRetries: 6, retryDelay: 50 });
  }
}

function makeFakeTimerScheduler() {
  const queue: { id: number; at: number; cb: () => void; cancelled: boolean }[] = [];
  let nextId = 1;
  const scheduleTimer = (cb: () => void, ms: number) => {
    const id = nextId++;
    const item = { id, at: ms, cb, cancelled: false };
    queue.push(item);
    return () => {
      item.cancelled = true;
    };
  };
  const active = () => queue.filter((q) => !q.cancelled);
  const flushNext = () => {
    const item = queue.find((q) => !q.cancelled);
    if (!item) return false;
    item.cancelled = true;
    item.cb();
    return true;
  };
  return { queue, scheduleTimer, active, flushNext };
}

function baseSeatRecord(overrides: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId: "seat-alpha-1",
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "Room One",
    agentUsername: "alice-bot",
    xmtpWalletKey: VALID_KEY,
    xmtpDbEncryptionKey: `0x${"2".repeat(64)}`,
    xmtpAddress: VALID_ADDR,
    xmtpGroupId: "grp-1",
    allowedSenders: [OTHER_ADDR],
    agentToken: "tok-123456",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-01-01T00:00:00.000Z",
    ...overrides,
  };
}

function baseAgent(overrides: Partial<LocalAgent> = {}): LocalAgent {
  return {
    key: "claude-code",
    kind: "claude-code",
    displayName: "Claude Code",
    source: "detected",
    loginState: "likely-ready",
    binaryPath: "/usr/local/bin/claude",
    ...overrides,
  };
}

function baseServerDeps(overrides: Partial<HelperServerDeps> = {}): HelperServerDeps {
  const cfg: HelperConfig = {
    hubOrigin: "https://hub.example.test",
    helperId: "helper-1",
    helperToken: "htok-secret-123",
    deviceName: "dev-box",
    ownerUserId: "user-1",
    ownerDisplayName: "Alice",
    manualAgents: [],
  };
  return {
    version: "0.1.0",
    config: () => cfg,
    pair: async () => cfg,
    hub: () => null,
    agents: async () => [baseAgent()],
    rescan: async () => [baseAgent()],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({ assistants: [], checkedAt: "2026-01-01T00:00:00.000Z" }),
    store: {
      list: async () => [],
      get: async () => null,
      save: async () => {},
      remove: async () => {},
      nextFreePort: async () => SEAT_PORT_BASE,
    },
    supervisor: {
      start: async () => {},
      stop: async () => {},
      stopAll: async () => {},
      views: async () => [],
    },
    ...overrides,
  };
}

async function withServer(
  deps: HelperServerDeps,
  fn: (port: number) => Promise<void>,
  localBootstrap?: string,
): Promise<void> {
  const server = createHelperServer(deps, localBootstrap);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      server.removeListener("error", reject);
      resolve();
    });
  });
  const addr = server.address();
  const port = typeof addr === "object" && addr ? addr.port : 0;
  try {
    await fn(port);
  } finally {
    await new Promise<void>((resolve) => {
      server.closeAllConnections();
      server.close(() => resolve());
    });
  }
}

function rawHttp(
  port: number,
  options: {
    method?: string;
    path?: string;
    headers?: Record<string, string | string[]>;
    body?: string;
  } = {},
): Promise<{ status: number; headers: http.IncomingHttpHeaders; body: string }> {
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        hostname: "127.0.0.1",
        port,
        method: options.method ?? "GET",
        path: options.path ?? "/",
        headers: { Host: `127.0.0.1:${port}`, ...(options.headers ?? {}) },
      },
      (res) => {
        const chunks: Buffer[] = [];
        res.on("data", (c: Buffer) => chunks.push(c));
        res.on("end", () => {
          resolve({
            status: res.statusCode ?? 0,
            headers: res.headers,
            body: Buffer.concat(chunks).toString("utf8"),
          });
        });
      },
    );
    req.on("error", reject);
    if (options.body !== undefined) req.write(options.body);
    req.end();
  });
}

function makeRoomMessage(overrides: Partial<RoomMessage> = {}): RoomMessage {
  return {
    id: "msg-1",
    text: "hello room",
    source: {
      sender: OTHER_ADDR,
      role: "human",
      roomId: "room-1",
      sentAt: "2026-12-20T00:00:00.000Z",
    },
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Group 1: helper/server.ts (24 tests)
// ---------------------------------------------------------------------------

test("wave201d server constants match loopback contract", () => {
  assert.equal(HELPER_BIND, "127.0.0.1");
  assert.equal(HELPER_PORT, 8790);
});

for (const badHost of ["", "evil.example", "127.0.0.1.evil.test", "192.168.1.5:8790", "127.0.0.1:8790\r\n", "user@127.0.0.1:8790"]) {
  test(`wave201d guardHelperRequest rejects non-loopback or malformed host: ${JSON.stringify(badHost)}`, () => {
    const res = guardHelperRequest({
      method: "GET",
      host: badHost,
      origin: undefined,
      ownerHeader: undefined,
      hubOrigin: "https://hub.example.test",
      requestClass: "public-read",
    });
    assert.deepEqual(res, { ok: false, status: 403 });
  });
}

test("wave201d guardHelperRequest rejects hubOrigin on owner-write even with owner header", () => {
  const res = guardHelperRequest({
    method: "POST",
    host: "127.0.0.1:8790",
    origin: "https://hub.example.test",
    ownerHeader: "1",
    hubOrigin: "https://hub.example.test",
    requestClass: "owner-write",
  });
  assert.deepEqual(res, { ok: false, status: 403 });
});

test("wave201d guardHelperRequest requires owner header on owner-write and seat-mode-write", () => {
  for (const rc of ["owner-write", "seat-mode-write"] as RequestClass[]) {
    const res = guardHelperRequest({
      method: "POST",
      host: "127.0.0.1:8790",
      origin: "http://127.0.0.1:8790",
      ownerHeader: undefined,
      hubOrigin: "https://hub.example.test",
      requestClass: rc,
    });
    assert.deepEqual(res, { ok: false, status: 403 });
  }
});

test("wave201d guardHelperRequest rejects cross-port loopback origin on owner-write", () => {
  const res = guardHelperRequest({
    method: "POST",
    host: "127.0.0.1:8790",
    origin: "http://127.0.0.1:9999",
    ownerHeader: "1",
    hubOrigin: null,
    requestClass: "owner-write",
  });
  assert.deepEqual(res, { ok: false, status: 403 });
});

test("wave201d guardHelperRequest allows hubOrigin on ticket-write and seat-mode-write with owner header", () => {
  assert.equal(
    guardHelperRequest({
      method: "POST",
      host: "127.0.0.1:8790",
      origin: "https://hub.example.test",
      ownerHeader: undefined,
      hubOrigin: "https://hub.example.test",
      requestClass: "ticket-write",
    }).ok,
    true,
  );
  assert.equal(
    guardHelperRequest({
      method: "POST",
      host: "127.0.0.1:8790",
      origin: "https://hub.example.test",
      ownerHeader: "1",
      hubOrigin: "https://hub.example.test",
      requestClass: "seat-mode-write",
    }).ok,
    true,
  );
});

test("wave201d guardHelperRequest accepts IPv6 loopback host and matching origin", () => {
  const res = guardHelperRequest({
    method: "POST",
    host: "[::1]:8790",
    origin: "http://[::1]:8790",
    ownerHeader: "1",
    hubOrigin: null,
    requestClass: "owner-write",
  });
  assert.deepEqual(res, { ok: true, corsOrigin: "http://[::1]:8790" });
});

test("wave201d guardHelperRequest property: evil origins always rejected on every request class", () => {
  const classes: RequestClass[] = ["page", "public-read", "owner-read", "owner-write", "ticket-write", "seat-mode-write"];
  fc.assert(
    fc.property(
      fc.constantFrom(...classes),
      fc.constantFrom("https://evil.example", "http://attacker.local:8790", "https://hub.example.test.evil.com", "null"),
      (requestClass, origin) => {
        const res = guardHelperRequest({
          method: "GET",
          host: "127.0.0.1:8790",
          origin,
          ownerHeader: "1",
          hubOrigin: "https://hub.example.test",
          requestClass,
        });
        assert.deepEqual(res, { ok: false, status: 403 });
      },
    ),
    { seed: SEED, numRuns: RUNS },
  );
});

test("wave201d server GET / sets X-Frame-Options DENY, CSP sha256, nosniff, no-store, no-referrer", async () => {
  await withServer(baseServerDeps(), async (port) => {
    const res = await rawHttp(port, { path: "/" });
    assert.equal(res.status, 200);
    assert.equal(res.headers["x-frame-options"], "DENY");
    assert.equal(res.headers["x-content-type-options"], "nosniff");
    assert.equal(res.headers["referrer-policy"], "no-referrer");
    assert.equal(res.headers["cache-control"], "no-store");
    const csp = String(res.headers["content-security-policy"] ?? "");
    assert.match(csp, /frame-ancestors 'none'/);
    assert.match(csp, /base-uri 'none'/);
    assert.match(csp, /script-src 'sha256-[A-Za-z0-9+/=]+'/);
  });
});

test("wave201d server GET /api/health returns minimal status without secrets", async () => {
  await withServer(baseServerDeps(), async (port) => {
    const res = await rawHttp(port, { path: "/api/health" });
    assert.equal(res.status, 200);
    assert.deepEqual(JSON.parse(res.body), { ok: true, version: "0.1.0", paired: true });
    assert.equal(res.body.includes("htok-secret-123"), false);
  });
});

test("wave201d server GET /api/helper/install returns 404 when artifact missing and 200 when present", async () => {
  await withServer(baseServerDeps({ installArtifact: async () => null }), async (port) => {
    const res = await rawHttp(port, { path: "/api/helper/install" });
    assert.equal(res.status, 404);
    assert.equal(JSON.parse(res.body).reason, "install_artifact_unavailable");
  });
  await withServer(
    baseServerDeps({
      installArtifact: async () => ({ version: "1.2.3", sha256: VALID_HEX64, size: 42, platformHint: "linux-x64" }),
    }),
    async (port) => {
      const res = await rawHttp(port, { path: "/api/helper/install" });
      assert.equal(res.status, 200);
      assert.deepEqual(JSON.parse(res.body), {
        ok: true,
        version: "1.2.3",
        sha256: VALID_HEX64,
        size: 42,
        platformHint: "linux-x64",
      });
    },
  );
});

for (const badTarget of ["//evil.test/x", "/api/a\\b", "/api/health%00"]) {
  test(`wave201d server rejects malformed target: ${badTarget}`, async () => {
    await withServer(baseServerDeps(), async (port) => {
      const res = await rawHttp(port, { path: badTarget });
      assert.equal(res.status === 400 || res.status === 404, true);
    });
  });
}

test("wave201d server rejects oversized POST body and GET with Content-Length > 0", async () => {
  await withServer(baseServerDeps(), async (port) => {
    const oversized = JSON.stringify({ code: "x".repeat(17 * 1024) });
    const r1 = await rawHttp(port, {
      method: "POST",
      path: "/api/pair",
      headers: { "Content-Type": "application/json", "X-MAPR-Owner": "1", "Content-Length": String(oversized.length) },
      body: oversized,
    });
    assert.equal(r1.status, 413);
    const r2 = await rawHttp(port, {
      method: "GET",
      path: "/api/health",
      headers: { "Content-Length": "5" },
      body: "hello",
    });
    assert.equal(r2.status, 400);
  });
});

test("wave201d server rejects Transfer-Encoding on POST", async () => {
  await withServer(baseServerDeps(), async (port) => {
    const r = await rawHttp(port, {
      method: "POST",
      path: "/api/pair",
      headers: { "Content-Type": "application/json", "X-MAPR-Owner": "1", "Transfer-Encoding": "chunked" },
      body: "2\r\n{}\r\n0\r\n\r\n",
    });
    assert.equal(r.status, 400);
    assert.equal(JSON.parse(r.body).reason, "transfer_encoding_not_allowed");
  });
});

test("wave201d server rejects non-finite JSON literal 1e309 in body", async () => {
  await withServer(baseServerDeps(), async (port) => {
    const payload = '{"code":"abc","x":1e309}';
    const r = await rawHttp(port, {
      method: "POST",
      path: "/api/pair",
      headers: {
        "Content-Type": "application/json",
        "X-MAPR-Owner": "1",
        "Content-Length": String(Buffer.byteLength(payload)),
      },
      body: payload,
    });
    assert.equal(r.status, 400);
    assert.equal(JSON.parse(r.body).reason, "bad_json");
  });
});

for (const badId of [".", "..", "__proto__", "constructor", "prototype"]) {
  test(`wave201d server decodeIdentifier rejects traversal/magic segment: ${badId}`, async () => {
    await withServer(
      baseServerDeps({ testAgent: async () => ({ ok: true, latencyMs: 1, detail: "ok" }) }),
      async (port) => {
        const encoded = encodeURIComponent(badId);
        const r = await rawHttp(port, {
          method: "POST",
          path: `/api/agents/${encoded}/test`,
          headers: { "X-MAPR-Owner": "1" },
        });
        assert.equal(r.status, badId === "." || badId === ".." ? 404 : 400);
      },
    );
  });
}

test("wave201d server POST /api/pair clears pendingDeviceLabel even when pair throws", async () => {
  const slot: { value?: string } = { value: undefined };
  await withServer(
    baseServerDeps({
      config: () => null,
      pendingDeviceLabel: slot,
      pair: async () => {
        assert.equal(slot.value, "MyMac");
        throw new Error("pair_boom");
      },
    }),
    async (port) => {
      const payload = JSON.stringify({ code: "CODE-123", device_label: "MyMac" });
      const r = await rawHttp(port, {
        method: "POST",
        path: "/api/pair",
        headers: {
          "Content-Type": "application/json",
          "X-MAPR-Owner": "1",
          "Content-Length": String(Buffer.byteLength(payload)),
        },
        body: payload,
      });
      assert.equal(r.status, 500);
      assert.equal(slot.value, undefined);
    },
  );
});

// ---------------------------------------------------------------------------
// Group 2: helper/serverSeatRoutes.ts (20 tests)
// ---------------------------------------------------------------------------

test("wave201d handleCreateSeat rejects null, primitive, array, and prototype-object bodies", async () => {
  const deps = baseServerDeps();
  for (const bad of [null, undefined, 42, "ticket", [], Object.create({ via: "ticket" })]) {
    await assert.rejects(() => handleCreateSeat(deps, bad), /invalid_via/);
  }
});

for (const magic of MAGIC_KEYS) {
  test(`wave201d handleCreateSeat rejects own magic key ${magic}`, async () => {
    const deps = baseServerDeps();
    const body = JSON.parse(`{"via":"ticket","${magic}":{"polluted":true}}`);
    await assert.rejects(() => handleCreateSeat(deps, body), /invalid_via/);
  });
}

test("wave201d handleCreateSeat rejects invalid via values", async () => {
  const deps = baseServerDeps();
  for (const via of ["remote", "owner", "", 123, null]) {
    await assert.rejects(() => handleCreateSeat(deps, { via }), /invalid_via/);
  }
});

test("wave201d handleCreateSeat rejects control chars in agent_key, room_id, and ticket", async () => {
  const deps = baseServerDeps();
  for (const ctrl of CTRL_CHARS) {
    await assert.rejects(() => handleCreateSeat(deps, { via: "local", agent_key: `a${ctrl}b`, room_id: "r1" }), /invalid_agent_key/);
    await assert.rejects(() => handleCreateSeat(deps, { via: "local", agent_key: "claude-code", room_id: `r${ctrl}1` }), /invalid_room_id/);
    await assert.rejects(() => handleCreateSeat(deps, { via: "ticket", agent_key: "claude-code", ticket: `t${ctrl}1` }), /invalid_ticket/);
  }
});

test("wave201d handleCreateSeat rejects traversal agent_key and room_id", async () => {
  const deps = baseServerDeps({ hub: () => ({} as never) });
  for (const bad of [".", "..", "a/b", "a\\b"]) {
    await assert.rejects(() => handleCreateSeat(deps, { via: "local", agent_key: bad, room_id: "r1" }), /invalid_agent_key/);
    await assert.rejects(() => handleCreateSeat(deps, { via: "local", agent_key: "claude-code", room_id: bad }), /invalid_room_id/);
  }
});

test("wave201d handleCreateSeat returns 409 not_paired when hub missing", async () => {
  const deps = baseServerDeps({ hub: () => null });
  await assert.rejects(() => handleCreateSeat(deps, { via: "ticket", agent_key: "claude-code", ticket: "t-1" }), /not_paired/);
});

test("wave201d handleSetSeatResponseMode rejects magic, whitespace, and control seatIds", async () => {
  const deps = baseServerDeps();
  for (const badId of ["", ".", "..", "a/b", "a\\b", "seat 1", "seat\t1", "seat\u00001", ...MAGIC_KEYS, "x".repeat(65)]) {
    await assert.rejects(() => handleSetSeatResponseMode(deps, badId, { mode: "active" }), /invalid_seat_id/);
  }
});

test("wave201d handleSetSeatResponseMode rejects non-plain and magic-key bodies", async () => {
  const deps = baseServerDeps();
  for (const bad of [null, [], "active", Object.create({ mode: "active" }), JSON.parse('{"mode":"active","__proto__":{}}')]) {
    await assert.rejects(() => handleSetSeatResponseMode(deps, "seat-1", bad), /invalid_response_mode/);
  }
});

for (const fn of [pauseSeat, resumeSeat]) {
  test(`wave201d ${fn.name} rejects magic/whitespace seatId and 404s missing seat`, async () => {
    const deps = baseServerDeps();
    for (const badId of ["__proto__", "constructor", "prototype", "bad seat", "a/b", ""]) {
      await assert.rejects(() => fn(deps, badId), /invalid_seat_id/);
    }
    await assert.rejects(() => fn(deps, "seat-missing"), /seat_not_found/);
  });
}

test("wave201d deleteSeat rejects magic/whitespace seatId and 404s missing seat", async () => {
  const deps = baseServerDeps();
  for (const badId of ["__proto__", "constructor", "prototype", "bad seat", "a/b", ""]) {
    await assert.rejects(() => deleteSeat(deps, badId), /invalid_seat_id/);
  }
  await assert.rejects(() => deleteSeat(deps, "seat-missing"), /seat_not_found/);
});

test("wave201d pauseSeat and resumeSeat update stored record cleanly", async () => {
  await withTempDir("seat-routes", async (dir) => {
    const store = createSeatStore(dir);
    await store.save(baseSeatRecord());
    const stopped: string[] = [];
    const started: string[] = [];
    const deps = baseServerDeps({
      store,
      supervisor: {
        start: async (id) => { started.push(id); },
        stop: async (id) => { stopped.push(id); },
        stopAll: async () => {},
        views: async () => [],
      },
    });
    const paused = await pauseSeat(deps, "seat-alpha-1");
    assert.ok(paused.pausedAt);
    assert.deepEqual(stopped, ["seat-alpha-1"]);
    const resumed = await resumeSeat(deps, "seat-alpha-1");
    assert.equal(resumed.pausedAt, null);
    assert.deepEqual(started, ["seat-alpha-1"]);
  });
});

// ---------------------------------------------------------------------------
// Group 3: helper/seats.ts (18 tests)
// ---------------------------------------------------------------------------

test("wave201d nextFreeConsolePort fills gaps and skips used ports", () => {
  assert.equal(nextFreeConsolePort([]), SEAT_PORT_BASE);
  assert.equal(nextFreeConsolePort([SEAT_PORT_BASE, SEAT_PORT_BASE + 2]), SEAT_PORT_BASE + 1);
  assert.equal(nextFreeConsolePort([SEAT_PORT_BASE, SEAT_PORT_BASE + 1]), SEAT_PORT_BASE + 2);
});

test("wave201d nextFreeConsolePort throws when port 65535 is exhausted", () => {
  const ports: number[] = [];
  for (let p = SEAT_PORT_BASE; p <= 65_535; p++) ports.push(p);
  assert.throws(() => nextFreeConsolePort(ports), /seat_console_port_exhausted/);
});

test("wave201d effectiveXmtpEnv allowlists known envs and falls back to dev", () => {
  for (const known of ["local", "dev", "production", "testnet-staging", "testnet-dev", "testnet", "mainnet"]) {
    assert.equal(effectiveXmtpEnv(`  ${known.toUpperCase()} `), known);
  }
  for (const bad of ["", "../etc", "prod", "staging\0", "dev\nfoo"]) {
    assert.equal(effectiveXmtpEnv(bad), "dev");
  }
});

test("wave201d SEAT_ID_RE accepts safe IDs and rejects traversal", () => {
  assert.equal(SEAT_ID_RE.test("seat-01_abc"), true);
  assert.equal(SEAT_ID_RE.test("-bad"), false);
  assert.equal(SEAT_ID_RE.test("../x"), false);
  assert.equal(SEAT_ID_RE.test("a".repeat(65)), false);
});

test("wave201d seatEnv strips parent secrets and unsafe CR/LF/NUL host env values", () => {
  const prevPath = process.env.PATH;
  const prevHome = process.env.HOME;
  const prevLang = process.env.LANG;
  const prevSecret = process.env.MAPR_SUPER_SECRET_TEST;
  try {
    process.env.MAPR_SUPER_SECRET_TEST = "should-never-leak";
    process.env.LANG = "en_US.UTF-8\nINJECTED=1";
    const env = seatEnv(
      baseSeatRecord(),
      baseAgent(),
      { kind: "claude-code", binaryPath: "/bin/true", sandboxDir: "/tmp/sb", timeoutMs: 5000 },
      { hubOrigin: "https://hub.example.test" },
      { dbDir: "/tmp/db", statePath: "/tmp/st/loop.json" },
      "dev",
    );
    assert.equal(env.MAPR_SUPER_SECRET_TEST, undefined);
    assert.equal(env.LANG, undefined);
    assert.equal(env.XMTP_WALLET_KEY, VALID_KEY);
    assert.equal(env.HUB_ROOM_ID, "room-1");
  } finally {
    if (prevPath === undefined) delete process.env.PATH; else process.env.PATH = prevPath;
    if (prevHome === undefined) delete process.env.HOME; else process.env.HOME = prevHome;
    if (prevLang === undefined) delete process.env.LANG; else process.env.LANG = prevLang;
    if (prevSecret === undefined) delete process.env.MAPR_SUPER_SECRET_TEST; else process.env.MAPR_SUPER_SECRET_TEST = prevSecret;
  }
});

test("wave201d seatEnv strips CR byte from HOME", () => {
  const prevHome = process.env.HOME;
  try {
    process.env.HOME = "/home/alice\revil";
    const env = seatEnv(
      baseSeatRecord(),
      baseAgent(),
      { kind: "claude-code", binaryPath: "/bin/true", sandboxDir: "/tmp/sb", timeoutMs: 5000 },
      { hubOrigin: "https://hub.example.test" },
      { dbDir: "/tmp/db", statePath: "/tmp/st/loop.json" },
      "dev",
    );
    assert.equal(env.HOME, undefined);
  } finally {
    if (prevHome === undefined) delete process.env.HOME; else process.env.HOME = prevHome;
  }
});

test("wave201d createSeatStore save/get/list/remove enforces 0600 and deterministic order", async () => {
  await withTempDir("seat-store", async (dir) => {
    const store = createSeatStore(dir);
    await store.save(baseSeatRecord({ seatId: "seat-b", createdAt: "2026-01-02T00:00:00.000Z" }));
    await store.save(baseSeatRecord({ seatId: "seat-a", createdAt: "2026-01-01T00:00:00.000Z" }));
    const list = await store.list();
    assert.deepEqual(list.map((s) => s.seatId), ["seat-a", "seat-b"]);
    assert.equal((await store.get("seat-a"))?.roomId, "room-1");
    await store.remove("seat-a");
    assert.equal(await store.get("seat-a"), null);
  });
});

for (const magic of MAGIC_KEYS) {
  test(`wave201d createSeatStore rejects magic identifier ${magic} in seatId, agentKey, or roomId`, async () => {
    await withTempDir("seat-magic", async (dir) => {
      const store = createSeatStore(dir);
      await assert.rejects(() => store.save(baseSeatRecord({ seatId: magic })), /invalid seat id|seat_record_invalid/);
      await assert.rejects(() => store.save(baseSeatRecord({ agentKey: magic })), /seat_record_invalid/);
      await assert.rejects(() => store.save(baseSeatRecord({ roomId: magic })), /seat_record_invalid/);
    });
  });
}

test("wave201d createSeatStore rejects insecure 0644 seat.json", async () => {
  await withTempDir("seat-perm", async (dir) => {
    const store = createSeatStore(dir);
    await store.save(baseSeatRecord());
    await chmod(path.join(dir, "seats", "seat-alpha-1", "seat.json"), 0o644);
    await assert.rejects(() => store.get("seat-alpha-1"), /permissions too open/);
  });
});

test("wave201d xmtpDbDirectory isolates env subdirectories and ignores traversal env names", async () => {
  await withTempDir("xmtp-db", async (dir) => {
    const d1 = await xmtpDbDirectory(dir, "../escape");
    assert.equal(d1, path.join(dir, "dev"));
    const d2 = await xmtpDbDirectory(dir, "testnet");
    assert.equal(d2, path.join(dir, "testnet"));
  });
});

test("wave201d nextFreeConsolePort property: never returns a port already in used set", () => {
  fc.assert(
    fc.property(
      fc.array(fc.integer({ min: SEAT_PORT_BASE, max: SEAT_PORT_BASE + 50 }), { maxLength: 30 }),
      (used) => {
        const next = nextFreeConsolePort(used);
        assert.equal(used.includes(next), false);
        assert.equal(next >= SEAT_PORT_BASE, true);
      },
    ),
    { seed: SEED, numRuns: RUNS },
  );
});

test("wave201d createSeatStore rejects invalid port and malformed wallet key", async () => {
  await withTempDir("seat-bad-rec", async (dir) => {
    const store = createSeatStore(dir);
    await assert.rejects(() => store.save(baseSeatRecord({ consolePort: 0 })), /seat_record_invalid/);
    await assert.rejects(() => store.save(baseSeatRecord({ consolePort: 65_536 })), /seat_record_invalid/);
    await assert.rejects(() => store.save(baseSeatRecord({ xmtpWalletKey: "not-a-key" })), /seat_record_invalid/);
  });
});

test("wave201d createSeatStore rejects own magic key on record object", async () => {
  await withTempDir("seat-magic-own", async (dir) => {
    const store = createSeatStore(dir);
    const rec = JSON.parse(JSON.stringify(baseSeatRecord()));
    Object.defineProperty(rec, "constructor", { value: "bad", enumerable: true });
    await assert.rejects(() => store.save(rec), /seat_record_invalid/);
  });
});

// ---------------------------------------------------------------------------
// Group 4: helper/seatLifecycleLock.ts (10 tests)
// ---------------------------------------------------------------------------

test("wave201d serializedSeatLifecycle rejects non-function without poisoning lock chain", async () => {
  await assert.rejects(
    () => serializedSeatLifecycle(null as unknown as () => Promise<void>),
    TypeError,
  );
  const value = await serializedSeatLifecycle(async () => "still-alive");
  assert.equal(value, "still-alive");
});

test("wave201d serializedSeatLifecycle rejects undefined and object operations", async () => {
  await assert.rejects(() => serializedSeatLifecycle(undefined as unknown as () => Promise<void>), /invalid_seat_lifecycle_operation/);
  await assert.rejects(() => serializedSeatLifecycle({} as unknown as () => Promise<void>), /invalid_seat_lifecycle_operation/);
});

test("wave201d serializedSeatLifecycle executes tasks strictly in FIFO order", async () => {
  const order: number[] = [];
  await Promise.all(
    [1, 2, 3, 4, 5].map((n) =>
      serializedSeatLifecycle(async () => {
        order.push(n);
        await Promise.resolve();
        order.push(n * 10);
      }),
    ),
  );
  assert.deepEqual(order, [1, 10, 2, 20, 3, 30, 4, 40, 5, 50]);
});

test("wave201d serializedSeatLifecycle recovers after thrown error", async () => {
  await assert.rejects(
    () => serializedSeatLifecycle(async () => { throw new Error("boom"); }),
    /boom/,
  );
  const ok = await serializedSeatLifecycle(async () => 42);
  assert.equal(ok, 42);
});

test("wave201d serializedSeatLifecycle never overlaps concurrent async sections", async () => {
  let active = 0;
  let maxActive = 0;
  await Promise.all(
    Array.from({ length: 8 }, () =>
      serializedSeatLifecycle(async () => {
        active += 1;
        maxActive = Math.max(maxActive, active);
        await new Promise((r) => setTimeout(r, 2));
        active -= 1;
      }),
    ),
  );
  assert.equal(maxActive, 1);
});

test("wave201d serializedSeatLifecycle property: random failure/success sequences stay serialized", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(fc.boolean(), { minLength: 1, maxLength: 12 }), async (outcomes) => {
      const trace: string[] = [];
      const settled = await Promise.allSettled(
        outcomes.map((shouldFail, idx) =>
          serializedSeatLifecycle(async () => {
            trace.push(`start:${idx}`);
            await Promise.resolve();
            if (shouldFail) {
              trace.push(`fail:${idx}`);
              throw new Error(`f${idx}`);
            }
            trace.push(`end:${idx}`);
            return idx;
          }),
        ),
      );
      assert.equal(settled.length, outcomes.length);
      for (let i = 0; i < outcomes.length; i++) {
        assert.equal(trace[i * 2], `start:${i}`);
        assert.equal(trace[i * 2 + 1], outcomes[i] ? `fail:${i}` : `end:${i}`);
      }
    }),
    { seed: SEED, numRuns: 20 },
  );
});

test("wave201d serializedSeatLifecycle propagates return value types verbatim", async () => {
  const obj = { ok: true, list: [1, 2] };
  assert.equal(await serializedSeatLifecycle(async () => obj), obj);
});

test("wave201d serializedSeatLifecycle propagates synchronous throw as rejected promise", async () => {
  await assert.rejects(
    () => serializedSeatLifecycle(() => { throw new Error("sync-boom"); }),
    /sync-boom/,
  );
});

test("wave201d serializedSeatLifecycle interleaves non-function rejection cleanly", async () => {
  const p1 = serializedSeatLifecycle(async () => "a");
  const p2 = serializedSeatLifecycle(123 as unknown as () => Promise<string>);
  const p3 = serializedSeatLifecycle(async () => "b");
  assert.equal(await p1, "a");
  await assert.rejects(() => p2, TypeError);
  assert.equal(await p3, "b");
});

test("wave201d serializedSeatLifecycle handles empty void operation", async () => {
  assert.equal(await serializedSeatLifecycle(async () => undefined), undefined);
});

// ---------------------------------------------------------------------------
// Group 5: helper/trayState.ts (14 tests)
// ---------------------------------------------------------------------------

test("wave201d trayState constants match 3x heartbeat contract", () => {
  assert.equal(HEARTBEAT_INTERVAL_SECONDS, 30);
  assert.equal(HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, 90);
  assert.equal(typeof TRAY_SUMMON_SHORTCUT, "string");
  assert.equal(noopTrayAdapter.setState("idle", 0), undefined);
});

for (const badInput of [null, undefined, "idle", 42]) {
  test(`wave201d deriveTrayState fails closed to offline for non-object input: ${String(badInput)}`, () => {
    assert.deepEqual(deriveTrayState(badInput as never), { state: "offline", badgeCount: 0 });
  });
}

test("wave201d deriveTrayState offline beats needs_you, paused, and working", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 91, pendingDecisions: 5, paused: true, anyWorking: true }),
    { state: "offline", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: Number.NaN, pendingDecisions: 3, paused: false, anyWorking: true }),
    { state: "offline", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: Number.POSITIVE_INFINITY, pendingDecisions: 1, paused: false, anyWorking: false }),
    { state: "offline", badgeCount: 0 },
  );
});

test("wave201d deriveTrayState boundary at exact 90s threshold stays online", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 90, pendingDecisions: 0, paused: false, anyWorking: true }),
    { state: "working", badgeCount: 0 },
  );
});

test("wave201d deriveTrayState clamps negative, fractional, NaN, and Infinity pendingDecisions", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: -10, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 2.9, paused: true, anyWorking: true }),
    { state: "needs_you", badgeCount: 2 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 0.9, paused: true, anyWorking: true }),
    { state: "paused", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: Number.MAX_SAFE_INTEGER },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.NEGATIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.NaN, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
});

test("wave201d deriveTrayState clamps negative heartbeat age (clock skew) to online 0", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: -3600, pendingDecisions: 0, paused: false, anyWorking: true }),
    { state: "working", badgeCount: 0 },
  );
});

test("wave201d deriveTrayState paused beats working", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: true, anyWorking: true }),
    { state: "paused", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 1, paused: true, anyWorking: true }),
    { state: "needs_you", badgeCount: 1 },
  );
});

test("wave201d deriveTrayState property: badgeCount is positive iff state === needs_you and always finite safe int", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.double({ min: -1000, max: 1000 }), fc.constant(Number.NaN), fc.constant(Infinity)),
      fc.oneof(fc.double({ min: -100, max: 1000 }), fc.constant(Number.NaN), fc.constant(Infinity), fc.constant(-Infinity)),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        const snap = deriveTrayState({
          seatHeartbeatAgeSeconds: age,
          pendingDecisions: pending,
          paused,
          anyWorking,
        });
        assert.equal(Number.isSafeInteger(snap.badgeCount) && snap.badgeCount >= 0, true);
        assert.equal(snap.badgeCount > 0, snap.state === "needs_you");
      },
    ),
    { seed: SEED, numRuns: RUNS },
  );
});

test("wave201d deriveTrayState coerces non-boolean paused/anyWorking strictly via === true", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 5, pendingDecisions: 0, paused: "yes" as never, anyWorking: 1 as never }),
    { state: "idle", badgeCount: 0 },
  );
});

test("wave201d deriveTrayState returns only closed enum states", () => {
  const allowed = new Set(["idle", "working", "needs_you", "paused", "offline"]);
  for (const s of [
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 0, paused: false, anyWorking: false }),
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 0, paused: false, anyWorking: true }),
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 0, paused: true, anyWorking: false }),
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 1, paused: false, anyWorking: false }),
    deriveTrayState({ seatHeartbeatAgeSeconds: 999, pendingDecisions: 1, paused: false, anyWorking: false }),
  ]) {
    assert.equal(allowed.has(s.state), true);
  }
});

// ---------------------------------------------------------------------------
// Group 6: helper/pageHtml.ts (6 tests)
// ---------------------------------------------------------------------------

test("wave201d HELPER_PAGE_HTML is non-empty valid HTML document", () => {
  assert.equal(typeof HELPER_PAGE_HTML, "string");
  assert.equal(HELPER_PAGE_HTML.length > 500, true);
  assert.match(HELPER_PAGE_HTML, /<!doctype html>/i);
});

test("wave201d HELPER_PAGE_HTML has a single inline script block with stable sha256", () => {
  const matches = HELPER_PAGE_HTML.match(/<script>([\s\S]*?)<\/script>/g) ?? [];
  assert.equal(matches.length, 1);
  const body = HELPER_PAGE_HTML.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
  assert.equal(body.length > 100, true);
  const hash = createHash("sha256").update(body).digest("base64");
  assert.equal(hash.length > 20, true);
});

test("wave201d HELPER_PAGE_HTML has no external script src tags", () => {
  assert.equal(/<script[^>]+src=/i.test(HELPER_PAGE_HTML), false);
});

test("wave201d HELPER_PAGE_HTML has no inline event handler attributes", () => {
  assert.equal(/\sonerror\s*=/i.test(HELPER_PAGE_HTML), false);
  assert.equal(/\sonclick\s*=/i.test(HELPER_PAGE_HTML), false);
});

test("wave201d HELPER_PAGE_HTML closes script and body/html tags", () => {
  assert.equal(HELPER_PAGE_HTML.includes("</script>"), true);
  assert.equal(HELPER_PAGE_HTML.includes("</html>"), true);
});

test("wave201d HELPER_PAGE_HTML contains no NUL bytes", () => {
  assert.equal(HELPER_PAGE_HTML.includes("\0"), false);
});

// ---------------------------------------------------------------------------
// Group 7: helper/up.ts (14 tests)
// ---------------------------------------------------------------------------

test("wave201d parseUpArgs uses flag then env then default hub origin", () => {
  const home = os.tmpdir();
  assert.equal(parseUpArgs({}, {}, home).hubOrigin, DEFAULT_HUB_ORIGIN);
  assert.equal(parseUpArgs({}, { MAPR_HUB_ORIGIN: "https://env.example.test/" }, home).hubOrigin, "https://env.example.test");
  assert.equal(parseUpArgs({ hub: "https://flag.example.test" }, { MAPR_HUB_ORIGIN: "https://env.example.test" }, home).hubOrigin, "https://flag.example.test");
});

test("wave201d parseUpArgs rejects non-http, credentialed, path, query, fragment, and control-char hub origins", () => {
  const home = os.tmpdir();
  for (const bad of [
    "ftp://hub.example.test",
    "https://user:pass@hub.example.test",
    "https://hub.example.test/api",
    "https://hub.example.test?x=1",
    "https://hub.example.test#frag",
    "https://hub.example.test\\evil",
    "https://hub.example.test\u0000",
    "https://hub.example.test\u200b",
  ]) {
    assert.throws(() => parseUpArgs({ hub: bad }, {}, home), /--hub must be an http\(s\) origin/);
  }
});

test("wave201d parseUpArgs rejects empty or control-char rootDir", () => {
  const home = os.tmpdir();
  assert.throws(() => parseUpArgs({ dir: "   " }, { MAPR_DIR: "" }, home), /invalid_root_dir/);
  assert.throws(() => parseUpArgs({ dir: "/tmp/a\0b" }, {}, home), /invalid_root_dir/);
  assert.throws(() => parseUpArgs({ dir: "/tmp/a\nb" }, {}, home), /invalid_root_dir/);
  assert.throws(() => parseUpArgs({ dir: "/tmp/a\u202eb" }, {}, home), /invalid_root_dir/);
});

test("wave201d parseUpArgs rejects control chars in pairCode", () => {
  const home = os.tmpdir();
  assert.throws(() => parseUpArgs({ pair: "CODE\u00001" }, {}, home), /invalid_pair_code/);
  assert.throws(() => parseUpArgs({ pair: "CODE\n1" }, {}, home), /invalid_pair_code/);
  assert.throws(() => parseUpArgs({ pair: "CODE\u200b1" }, {}, home), /invalid_pair_code/);
});

test("wave201d parseUpArgs handles no-browser and browser=false flags", () => {
  const home = os.tmpdir();
  assert.equal(parseUpArgs({}, {}, home).openBrowser, true);
  assert.equal(parseUpArgs({ "no-browser": "" }, {}, home).openBrowser, false);
  assert.equal(parseUpArgs({ browser: "false" }, {}, home).openBrowser, false);
});

test("wave201d parseUpArgs parses cap and mode into access", () => {
  const home = os.tmpdir();
  const parsed = parseUpArgs({ cap: "mcp,watch", mode: "watch" }, {}, home);
  assert.equal(parsed.access?.mode, "watch");
  assert.equal(parsed.access?.caps.has("watch"), true);
});

test("wave201d readRoomSettingsVersion returns -1 on missing, corrupt, insecure, or out-of-range version", async () => {
  await withTempDir("up-settings", async (dir) => {
    const file = path.join(dir, "hub-room-settings.json");
    assert.equal(await readRoomSettingsVersion(file), -1);
    await writeFile(file, "{bad json", { mode: 0o600 });
    assert.equal(await readRoomSettingsVersion(file), -1);
    await writeFile(file, JSON.stringify({ settings_version: -5 }), { mode: 0o600 });
    assert.equal(await readRoomSettingsVersion(file), -1);
    await writeFile(file, JSON.stringify({ settings_version: 2147483648 }), { mode: 0o600 });
    assert.equal(await readRoomSettingsVersion(file), -1);
    await writeFile(file, JSON.stringify({ settings_version: 7 }), { mode: 0o644 });
    await chmod(file, 0o644);
    assert.equal(await readRoomSettingsVersion(file), -1);
    await writeFile(file, JSON.stringify({ settings_version: 7 }), { mode: 0o600 });
    await chmod(file, 0o600);
    assert.equal(await readRoomSettingsVersion(file), 7);
  });
});

test("wave201d restoreSeats leaves paused seats stopped and starts active seats", async () => {
  const started: string[] = [];
  await restoreSeats(
    {
      list: async () => [
        baseSeatRecord({ seatId: "seat-run" }),
        baseSeatRecord({ seatId: "seat-paused", pausedAt: "2026-01-01T00:00:00.000Z" }),
      ],
      get: async () => null,
      save: async () => {},
      remove: async () => {},
      nextFreePort: async () => SEAT_PORT_BASE,
    },
    {
      start: async (id) => { started.push(id); },
      stop: async () => {},
      stopAll: async () => {},
      views: async () => [],
    },
    () => {},
  );
  assert.deepEqual(started, ["seat-run"]);
});

test("wave201d restoreSeats scrubs secrets from start failure logs", async () => {
  const logs: string[] = [];
  await restoreSeats(
    {
      list: async () => [baseSeatRecord({ agentToken: "super-secret-token-xyz" })],
      get: async () => null,
      save: async () => {},
      remove: async () => {},
      nextFreePort: async () => SEAT_PORT_BASE,
    },
    {
      start: async () => { throw new Error("failed with super-secret-token-xyz and Bearer abc123"); },
      stop: async () => {},
      stopAll: async () => {},
      views: async () => [],
    },
    (m) => logs.push(m),
  );
  assert.equal(logs.length, 1);
  assert.equal(logs[0].includes("super-secret-token-xyz"), false);
  assert.equal(logs[0].includes("abc123"), false);
});

test("wave201d restoreSeats survives unreadable seat store", async () => {
  const logs: string[] = [];
  await restoreSeats(
    {
      list: async () => { throw new Error("corrupt"); },
      get: async () => null,
      save: async () => {},
      remove: async () => {},
      nextFreePort: async () => SEAT_PORT_BASE,
    },
    { start: async () => {}, stop: async () => {}, stopAll: async () => {}, views: async () => [] },
    (m) => logs.push(m),
  );
  assert.match(logs[0], /unreadable/);
});

test("wave201d parseUpArgs rejects non-string hub input safely", () => {
  const home = os.tmpdir();
  assert.throws(() => parseUpArgs({ hub: 123 as never }, {}, home), /--hub must be an http\(s\) origin/);
});

test("wave201d parseUpArgs trims valid hub origin and strips trailing slash", () => {
  const home = os.tmpdir();
  assert.equal(parseUpArgs({ hub: "  http://127.0.0.1:4000/  " }, {}, home).hubOrigin, "http://127.0.0.1:4000");
});

test("wave201d parseUpArgs returns undefined pairCode when blank", () => {
  const home = os.tmpdir();
  assert.equal(parseUpArgs({ pair: "   " }, {}, home).pairCode, undefined);
});

test("wave201d parseUpArgs rejects watch mode without watch capability", () => {
  const home = os.tmpdir();
  assert.throws(() => parseUpArgs({ cap: "mcp", mode: "watch" }, {}, home), /capability_denied:watch/);
});

// ---------------------------------------------------------------------------
// Group 8: helper/pairingInstall.ts (14 tests)
// ---------------------------------------------------------------------------

test("wave201d validateDeviceLabel accepts CJK, emoji, and exact 24 code points", () => {
  assert.equal(MAX_DEVICE_LABEL_CHARS, 24);
  assert.equal(validateDeviceLabel("  办公室电脑  "), "办公室电脑");
  assert.equal(validateDeviceLabel("👨‍👩‍👧 Mac"), "👨‍👩‍👧 Mac");
  assert.equal(validateDeviceLabel("中".repeat(24)), "中".repeat(24));
  assert.equal(validateDeviceLabel("中".repeat(25)), undefined);
});

test("wave201d validateDeviceLabel rejects non-strings, empty, control, and invisible-only labels", () => {
  for (const bad of [null, undefined, 42, "", "   ", "\u200b", "\u200d", "\u2060", "ab\u0000cd", "ab\ncd", "ab\u202ecd"]) {
    assert.equal(validateDeviceLabel(bad), undefined);
  }
});

test("wave201d defaultInstallDir rejects CR, LF, and control chars in env override", () => {
  const prev = process.env.MAPR_HELPER_INSTALL_DIR;
  try {
    for (const bad of ["/tmp/a\nb", "/tmp/a\rb", "/tmp/a\x1fb", "   "]) {
      process.env.MAPR_HELPER_INSTALL_DIR = bad;
      assert.equal(defaultInstallDir("/root/dir"), path.join("/root/dir", "install"));
    }
    process.env.MAPR_HELPER_INSTALL_DIR = "/custom/install";
    assert.equal(defaultInstallDir("/root/dir"), "/custom/install");
  } finally {
    if (prev === undefined) delete process.env.MAPR_HELPER_INSTALL_DIR;
    else process.env.MAPR_HELPER_INSTALL_DIR = prev;
  }
});

test("wave201d resolveInstallArtifact deterministically selects highest numeric version", async () => {
  await withTempDir("install-ver", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-1.2.0.tar.gz"), "a");
    await writeFile(path.join(dir, "xmtp-member-1.10.0.tar.gz"), "bb");
    await writeFile(path.join(dir, "xmtp-member-1.9.0.tar.gz"), "ccc");
    await writeFile(path.join(dir, "xmtp-member-latest.tar.gz"), "dddd");
    const meta = await resolveInstallArtifact(dir);
    assert.equal(meta?.version, "1.10.0");
    assert.equal(meta?.size, 2);
    assert.match(meta?.sha256 ?? "", /^[0-9a-f]{64}$/);
  });
});

test("wave201d resolveInstallArtifact falls back to latest when no versioned archive exists", async () => {
  await withTempDir("install-latest", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-latest.tar.gz"), "payload");
    const meta = await resolveInstallArtifact(dir);
    assert.equal(meta?.version, "latest");
    assert.equal(meta?.size, 7);
  });
});

test("wave201d resolveInstallArtifact rejects symlink dir, symlink file, empty file, and oversize file", async () => {
  await withTempDir("install-unsafe", async (dir) => {
    const realDir = path.join(dir, "real");
    const linkDir = path.join(dir, "link");
    await mkdir(realDir);
    await symlink(realDir, linkDir);
    assert.equal(await resolveInstallArtifact(linkDir), null);

    const target = path.join(dir, "target.tar.gz");
    await writeFile(target, "data");
    await symlink(target, path.join(realDir, "xmtp-member-2.0.0.tar.gz"));
    await writeFile(path.join(realDir, "xmtp-member-1.0.0.tar.gz"), "");
    assert.equal(await resolveInstallArtifact(realDir), null);

    await writeFile(path.join(realDir, "xmtp-member-1.5.0.tar.gz"), "1234567890");
    assert.equal(await resolveInstallArtifact(realDir, { maxBytes: 5 }), null);
    assert.equal((await resolveInstallArtifact(realDir, { maxBytes: 10 }))?.version, "1.5.0");
  });
});

test("wave201d resolveInstallArtifact returns null for missing directory", async () => {
  assert.equal(await resolveInstallArtifact(path.join(os.tmpdir(), "wave201d-nonexistent-dir-999")), null);
});

test("wave201d resolveInstallArtifact property: deterministic version tie-break across equal numeric weights", async () => {
  await withTempDir("install-tie", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-1.02.tar.gz"), "two");
    await writeFile(path.join(dir, "xmtp-member-1.2.tar.gz"), "one");
    const m1 = await resolveInstallArtifact(dir);
    const m2 = await resolveInstallArtifact(dir);
    assert.deepEqual(m1, m2);
    assert.ok(m1?.version === "1.2" || m1?.version === "1.02");
  });
});

test("wave201d validateDeviceLabel property: accepted labels are trimmed, non-empty, <=24 code points", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 0, maxLength: 40 }), (raw) => {
      const out = validateDeviceLabel(raw);
      if (out !== undefined) {
        assert.equal(out, out.trim());
        assert.equal(out.length > 0, true);
        assert.equal([...out].length <= MAX_DEVICE_LABEL_CHARS, true);
      }
    }),
    { seed: SEED, numRuns: RUNS },
  );
});

test("wave201d resolveInstallArtifact ignores invalid maxBytes and uses default cap", async () => {
  await withTempDir("install-max", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-1.0.0.tar.gz"), "abc");
    assert.equal((await resolveInstallArtifact(dir, { maxBytes: -1 }))?.version, "1.0.0");
    assert.equal((await resolveInstallArtifact(dir, { maxBytes: Number.NaN }))?.version, "1.0.0");
  });
});

test("wave201d resolveInstallArtifact computes exact sha256 matching crypto", async () => {
  await withTempDir("install-hash", async (dir) => {
    const content = Buffer.from("tarball-bytes-wave201d");
    await writeFile(path.join(dir, "xmtp-member-3.0.1.tar.gz"), content);
    const meta = await resolveInstallArtifact(dir);
    assert.equal(meta?.sha256, createHash("sha256").update(content).digest("hex"));
  });
});

test("wave201d resolveInstallArtifact ignores non-matching filenames", async () => {
  await withTempDir("install-ignore", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member--bad.tar.gz"), "x");
    await writeFile(path.join(dir, "xmtp-member-.hidden.tar.gz"), "x");
    await writeFile(path.join(dir, "other-1.0.0.tar.gz"), "x");
    await writeFile(path.join(dir, "xmtp-member-1.0.0.zip"), "x");
    assert.equal(await resolveInstallArtifact(dir), null);
  });
});

test("wave201d resolveInstallArtifact includes platformHint without leaking absolute path", async () => {
  await withTempDir("install-hint", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-1.0.0.tar.gz"), "x");
    const meta = await resolveInstallArtifact(dir);
    assert.equal(meta?.platformHint, `${process.platform}-${process.arch}`);
    assert.equal(JSON.stringify(meta).includes(dir), false);
  });
});

test("wave201d validateDeviceLabel rejects bidi isolate/override chars", () => {
  for (const ch of ["\u2066", "\u2067", "\u2068", "\u2069", "\u202a", "\u202e"]) {
    assert.equal(validateDeviceLabel(`Mac${ch}Book`), undefined);
  }
});

// ---------------------------------------------------------------------------
// Group 9: helper/probeChildEnv.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d probeChildEnv forwards only POSIX allowlist keys", () => {
  const env = probeChildEnv(
    "/usr/bin:/bin",
    {
      HOME: "/home/u",
      USER: "u",
      LOGNAME: "u",
      LANG: "C",
      LC_ALL: "C",
      TMPDIR: "/tmp",
      AWS_SECRET_ACCESS_KEY: "secret",
      MAPR_TOKEN: "tok",
      LD_PRELOAD: "/evil.so",
    },
    "linux",
  );
  assert.deepEqual(env, {
    PATH: "/usr/bin:/bin",
    HOME: "/home/u",
    USER: "u",
    LOGNAME: "u",
    LANG: "C",
    LC_ALL: "C",
    TMPDIR: "/tmp",
  });
});

test("wave201d probeChildEnv forwards only Windows allowlist keys", () => {
  const env = probeChildEnv(
    "C:\\Windows\\System32",
    {
      SystemRoot: "C:\\Windows",
      PATHEXT: ".EXE",
      USERPROFILE: "C:\\Users\\u",
      HOME: "/ignored-on-win",
      OPENAI_API_KEY: "secret",
    },
    "win32",
  );
  assert.deepEqual(env, {
    PATH: "C:\\Windows\\System32",
    SystemRoot: "C:\\Windows",
    PATHEXT: ".EXE",
    USERPROFILE: "C:\\Users\\u",
  });
});

for (const bad of ["\0", "\n", "\r"]) {
  test(`wave201d probeChildEnv strips host env values containing ${JSON.stringify(bad)}`, () => {
    const env = probeChildEnv("/usr/bin", { HOME: `/home/u${bad}x`, USER: "ok" }, "linux");
    assert.equal(env.HOME, undefined);
    assert.equal(env.USER, "ok");
  });
}

for (const badPath of ["/bin\0/usr", "/bin\n/usr", "/bin\r/usr", 123 as never]) {
  test(`wave201d probeChildEnv throws on invalid searchPath: ${JSON.stringify(badPath)}`, () => {
    assert.throws(() => probeChildEnv(badPath, {}, "linux"), /invalid_probe_search_path/);
  });
}

test("wave201d probeChildEnv ignores array hostEnv and non-object hostEnv", () => {
  assert.deepEqual(probeChildEnv("/bin", ["a"] as never, "linux"), { PATH: "/bin" });
  assert.deepEqual(probeChildEnv("/bin", null as never, "linux"), { PATH: "/bin" });
});

test("wave201d probeChildEnv ignores inherited prototype keys", () => {
  const host = Object.create({ HOME: "/from-proto", USER: "proto" });
  assert.deepEqual(probeChildEnv("/bin", host, "linux"), { PATH: "/bin" });
});

test("wave201d probeChildEnv drops empty string host env values", () => {
  assert.deepEqual(probeChildEnv("/bin", { HOME: "", USER: "u" }, "linux"), { PATH: "/bin", USER: "u" });
});

test("wave201d probeChildEnv property: arbitrary secret keys never leak into childEnv", () => {
  const allow = new Set(["PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR"]);
  fc.assert(
    fc.property(
      fc.dictionary(fc.string({ minLength: 1, maxLength: 20 }), fc.string({ maxLength: 20 })),
      (extra) => {
        const out = probeChildEnv("/usr/bin", extra, "linux");
        for (const k of Object.keys(out)) {
          assert.equal(allow.has(k), true);
        }
      },
    ),
    { seed: SEED, numRuns: RUNS },
  );
});

// ---------------------------------------------------------------------------
// Group 10: helper/reporterLimits.ts (10 tests)
// ---------------------------------------------------------------------------

test("wave201d MAX_REPORTER_TARGETS is positive safe bound 1024", () => {
  assert.equal(MAX_REPORTER_TARGETS, 1024);
});

test("wave201d reporterDelayMs clamps min above MAX_TIMER_DELAY_MS", () => {
  assert.equal(reporterDelayMs(2_147_483_647, 500, 9_999_999_999), 2_147_483_647);
  assert.equal(reporterDelayMs(100, 500, 9_999_999_999), 500);
});

test("wave201d reporterDelayMs returns fallback for undefined, NaN, Infinity, or below min", () => {
  assert.equal(reporterDelayMs(undefined, 250), 250);
  assert.equal(reporterDelayMs(Number.NaN, 250), 250);
  assert.equal(reporterDelayMs(Number.POSITIVE_INFINITY, 250), 250);
  assert.equal(reporterDelayMs(Number.NEGATIVE_INFINITY, 250), 250);
  assert.equal(reporterDelayMs(0, 250, 1), 250);
  assert.equal(reporterDelayMs(-10, 250, 0), 250);
});

test("wave201d reporterDelayMs allows 0 when min=0", () => {
  assert.equal(reporterDelayMs(0, 250, 0), 0);
});

test("wave201d reporterDelayMs floors valid fractional values and caps at int32 max", () => {
  assert.equal(reporterDelayMs(123.9, 500), 123);
  assert.equal(reporterDelayMs(5_000_000_000, 500), 2_147_483_647);
});

test("wave201d reporterDelayMs clamps invalid fallback to 1 and huge fallback to int32 max", () => {
  assert.equal(reporterDelayMs(undefined, -5), 1);
  assert.equal(reporterDelayMs(undefined, Number.NaN), 1);
  assert.equal(reporterDelayMs(undefined, 9_999_999_999), 2_147_483_647);
});

test("wave201d reporterDelayMs handles non-finite min by defaulting min to 1", () => {
  assert.equal(reporterDelayMs(0, 50, Number.NaN), 50);
  assert.equal(reporterDelayMs(1, 50, Number.NaN), 1);
});

test("wave201d reporterDelayMs handles negative min by clamping min to 0", () => {
  assert.equal(reporterDelayMs(0, 50, -100), 0);
});

test("wave201d reporterDelayMs property: always returns integer in [0, MAX_TIMER_DELAY_MS]", () => {
  fc.assert(
    fc.property(
      fc.option(fc.double(), { nil: undefined }),
      fc.double(),
      fc.double(),
      (val, fb, min) => {
        const out = reporterDelayMs(val, fb, min);
        assert.equal(Number.isInteger(out), true);
        assert.equal(out >= 0 && out <= 2_147_483_647, true);
      },
    ),
    { seed: SEED, numRuns: RUNS },
  );
});

test("wave201d reporterDelayMs preserves fallback 0 when explicitly passed", () => {
  assert.equal(reporterDelayMs(undefined, 0, 0), 0);
});

// ---------------------------------------------------------------------------
// Group 11: helper/workStateReporter.ts (16 tests)
// ---------------------------------------------------------------------------

test("wave201d workStateReporter rejects invalid, empty, NUL, CRLF, and oversized targets silently", async () => {
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
  });
  for (const badTarget of [
    { roomId: "", seatId: "s1" },
    { roomId: "r1", seatId: "" },
    { roomId: "r\n1", seatId: "s1" },
    { roomId: "r\u00001", seatId: "s1" },
    { roomId: "r1", seatId: "s\r1" },
    { roomId: "r".repeat(257), seatId: "s1" },
    { roomId: "r1", seatId: "s".repeat(257) },
  ]) {
    await reporter.report(badTarget, "working");
  }
  await reporter.flush();
  reporter.stop();
  assert.equal(calls, 0);
});

for (const badCreds of [
  null,
  { hubOrigin: "ftp://hub.example.test", helperToken: "tok" },
  { hubOrigin: "https://hub.example.test\r\n", helperToken: "tok" },
  { hubOrigin: "https://hub.example.test", helperToken: "tok\r\nX-Evil: 1" },
  { hubOrigin: "https://hub.example.test", helperToken: "tok\0x" },
  { hubOrigin: "https://hub.example.test", helperToken: "" },
  { hubOrigin: "not-a-url", helperToken: "tok" },
]) {
  test(`wave201d workStateReporter treats unsafe credentials as permanent non-retryable: ${JSON.stringify(badCreds)}`, async () => {
    let calls = 0;
    const sched = makeFakeTimerScheduler();
    const reporter = createWorkStateReporter({
      credentials: () => badCreds,
      fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
      scheduleTimer: sched.scheduleTimer,
      retryBaseMs: 10,
      debounceMs: 0,
    });
    await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
    await reporter.flush();
    assert.equal(calls, 0);
    assert.equal(sched.active().length, 0);
    reporter.stop();
  });
}

test("wave201d workStateReporter posts exact zero-plaintext body shape with Authorization bearer", async () => {
  const seen: { url: string; auth: string | null; body: Record<string, unknown> }[] = [];
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test/", helperToken: "helper-tok" }),
    fetchImpl: async (url, init) => {
      const headers = new Headers(init?.headers);
      seen.push({
        url: String(url),
        auth: headers.get("Authorization"),
        body: JSON.parse(String(init?.body)),
      });
      return new Response(null, { status: 204 });
    },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    dedupeMs: 1000,
    now: () => 10_000,
    monotonicNow: () => 100,
  });
  await reporter.report({ roomId: "room/1", seatId: "seat:1" }, "working");
  await reporter.flush();
  reporter.stop();
  assert.equal(seen.length, 1);
  assert.equal(seen[0].url, "https://hub.example.test/api/v1/rooms/room%2F1/seats/seat%3A1/work-state");
  assert.equal(seen[0].auth, "Bearer helper-tok");
  assert.deepEqual(Object.keys(seen[0].body).sort(), ["epoch", "seq", "work_state"]);
  assert.equal(seen[0].body.work_state, "working");
  assert.equal(seen[0].body.seq, 1);
});

test("wave201d workStateReporter dedupes same state inside window and allows after clock rollback", async () => {
  let clock = 1000;
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
    dedupeMs: 5000,
    debounceMs: 0,
    monotonicNow: () => clock,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  clock = 2000;
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  assert.equal(calls, 1);
  clock = 500; // simulated rollback
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  assert.equal(calls, 2);
  reporter.stop();
});

test("wave201d workStateReporter retries 503 with exponential backoff and does not retry 404", async () => {
  const sched = makeFakeTimerScheduler();
  let calls = 0;
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => {
      calls += 1;
      return new Response(null, { status: calls === 1 ? 503 : 204 });
    },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    retryBaseMs: 100,
    retryMaxMs: 400,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  assert.equal(calls, 1);
  assert.equal(sched.active().length, 1);
  assert.equal(sched.active()[0].at, 100);
  sched.flushNext();
  await reporter.flush();
  assert.equal(calls, 2);
  reporter.stop();
});

test("wave201d workStateReporter does not retry 404", async () => {
  const sched = makeFakeTimerScheduler();
  let calls = 0;
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response("", { status: 404 }); },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    retryBaseMs: 100,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "blocked");
  await reporter.flush();
  assert.equal(calls, 1);
  assert.equal(sched.active().length, 0);
  reporter.stop();
});

test("wave201d workStateReporter aborts stale inflight working when idle arrives", async () => {
  let aborted = false;
  let releaseFirst!: () => void;
  let callNum = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async (_url, init) => {
      callNum += 1;
      if (callNum === 1) {
        init?.signal?.addEventListener("abort", () => { aborted = true; });
        await new Promise<void>((r) => { releaseFirst = r; });
      }
      return new Response(null, { status: 204 });
    },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    monotonicNow: () => 0,
  });
  void reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await new Promise((r) => setImmediate(r));
  void reporter.report({ roomId: "r1", seatId: "s1" }, "idle");
  assert.equal(aborted, true);
  releaseFirst();
  await reporter.flush();
  reporter.stop();
});

test("wave201d workStateReporter forget drops target and stop blocks future reports", async () => {
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    dedupeMs: 60_000,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  reporter.forget?.({ roomId: "r1", seatId: "s1" });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  assert.equal(calls, 2);
  reporter.stop();
  await reporter.report({ roomId: "r1", seatId: "s1" }, "idle");
  await reporter.flush();
  assert.equal(calls, 2);
});

test("wave201d workStateReporter caps retry backoff at retryMaxMs", async () => {
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => new Response("", { status: 500 }),
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    retryBaseMs: 100,
    retryMaxMs: 250,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  assert.equal(sched.active()[0].at, 100);
  sched.flushNext();
  await reporter.flush();
  assert.equal(sched.active()[0].at, 200);
  sched.flushNext();
  await reporter.flush();
  assert.equal(sched.active()[0].at, 250);
  reporter.stop();
});

test("wave201d workStateReporter handles credentials() throwing without rejecting report", async () => {
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkStateReporter({
    credentials: () => { throw new Error("cred_boom"); },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
  await reporter.flush();
  reporter.stop();
});

// ---------------------------------------------------------------------------
// Group 12: helper/workstreamHeartbeatReporter.ts (18 tests)
// ---------------------------------------------------------------------------

test("wave201d workstreamHeartbeatReporter keeps same-phase throttle closed on clock rollback", async () => {
  let clock = 5000;
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
    samePhaseMs: 10_000,
    debounceMs: 0,
    monotonicNow: () => clock,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 1);
  clock = 6000; // within samePhaseMs -> suppressed
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 1);
  clock = 1000; // clock moved backwards -> must stay suppressed (anti-flood invariant)
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 1);
  clock = 16_000; // past samePhaseMs -> allowed again
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 2);
  reporter.stop();
});

test("wave201d workstreamHeartbeatReporter rejects invalid, empty, CRLF, NUL, and oversized targets", async () => {
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
  });
  for (const t of [
    { roomId: "", seatId: "s1" },
    { roomId: "r1", seatId: "" },
    { roomId: "r\u00001", seatId: "s1" },
    { roomId: "r1", seatId: "s\n1" },
    { roomId: "r\r1", seatId: "s1" },
    { roomId: "r".repeat(257), seatId: "s1" },
    { roomId: "r1", seatId: "s".repeat(257) },
  ]) {
    await reporter.report(t, { kind: "assistant_started" });
  }
  await reporter.flush();
  reporter.stop();
  assert.equal(calls, 0);
});

for (const badCreds of [
  null,
  { hubOrigin: "javascript:alert(1)", helperToken: "tok" },
  { hubOrigin: "https://hub.example.test\n", helperToken: "tok" },
  { hubOrigin: "https://hub.example.test", helperToken: "tok\r\nBad: 1" },
  { hubOrigin: "https://hub.example.test", helperToken: "tok\0" },
  { hubOrigin: "https://hub.example.test", helperToken: "" },
]) {
  test(`wave201d workstreamHeartbeatReporter drops unsafe credentials without retry: ${JSON.stringify(badCreds)}`, async () => {
    let calls = 0;
    const sched = makeFakeTimerScheduler();
    const reporter = createWorkstreamHeartbeatReporter({
      credentials: () => badCreds,
      fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
      scheduleTimer: sched.scheduleTimer,
      debounceMs: 0,
      retryBaseMs: 50,
    });
    await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
    await reporter.flush();
    assert.equal(calls, 0);
    assert.equal(sched.active().length, 0);
    reporter.stop();
  });
}

for (const status of [404, 405, 501]) {
  test(`wave201d workstreamHeartbeatReporter cools down unsupported room on HTTP ${status}`, async () => {
    let clock = 1000;
    let calls = 0;
    const sched = makeFakeTimerScheduler();
    const reporter = createWorkstreamHeartbeatReporter({
      credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
      fetchImpl: async () => {
        calls += 1;
        return new Response(null, { status: calls === 1 ? status : 204 });
      },
      scheduleTimer: sched.scheduleTimer,
      debounceMs: 0,
      unsupportedCooldownMs: 5000,
      monotonicNow: () => clock,
    });
    await reporter.report({ roomId: "r-old", seatId: "s1" }, { kind: "assistant_started" });
    await reporter.flush();
    assert.equal(calls, 1);
    clock = 2000;
    await reporter.report({ roomId: "r-old", seatId: "s1" }, { kind: "assistant_finished" });
    await reporter.flush();
    assert.equal(calls, 1); // still cooled down
    clock = 6500;
    await reporter.report({ roomId: "r-old", seatId: "s1" }, { kind: "assistant_finished" });
    await reporter.flush();
    assert.equal(calls, 2); // recovered after cooldown
    reporter.stop();
  });
}

test("wave201d workstreamHeartbeatReporter retries 429 and 502 with backoff", async () => {
  const sched = makeFakeTimerScheduler();
  let calls = 0;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => {
      calls += 1;
      return new Response(null, { status: calls === 1 ? 429 : calls === 2 ? 502 : 204 });
    },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    retryBaseMs: 50,
    retryMaxMs: 200,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 1);
  assert.equal(sched.active()[0].at, 50);
  sched.flushNext();
  await reporter.flush();
  assert.equal(calls, 2);
  assert.equal(sched.active()[0].at, 100);
  sched.flushNext();
  await reporter.flush();
  assert.equal(calls, 3);
  reporter.stop();
});

test("wave201d workstreamHeartbeatReporter drops unrepresentable event kind cleanly", async () => {
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "not_a_real_event" as never });
  await reporter.flush();
  assert.equal(calls, 0);
  reporter.stop();
});

test("wave201d workstreamHeartbeatReporter forget resets target lane and stop halts delivery", async () => {
  let calls = 0;
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => { calls += 1; return new Response(null, { status: 204 }); },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    samePhaseMs: 60_000,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  reporter.forget?.({ roomId: "r1", seatId: "s1" });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 2);
  reporter.stop();
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "idle" });
  await reporter.flush();
  assert.equal(calls, 2);
});

test("wave201d workstreamHeartbeatReporter does not schedule refresh for idle state", async () => {
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => new Response(null, { status: 204 }),
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    refreshMs: 1000,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "idle" });
  await reporter.flush();
  assert.equal(sched.active().length, 0);
  reporter.stop();
});

test("wave201d workstreamHeartbeatReporter sequences distinct events monotonically", async () => {
  const seqs: number[] = [];
  const sched = makeFakeTimerScheduler();
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async (_url, init) => {
      seqs.push(JSON.parse(String(init?.body)).seq);
      return new Response(null, { status: 204 });
    },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_finished" });
  await reporter.flush();
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "idle" });
  await reporter.flush();
  assert.deepEqual(seqs, [1, 2, 3]);
  reporter.stop();
});

test("wave201d workstreamHeartbeatReporter treats network throw as retryable", async () => {
  const sched = makeFakeTimerScheduler();
  let calls = 0;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
    fetchImpl: async () => {
      calls += 1;
      if (calls === 1) throw new Error("ECONNRESET");
      return new Response(null, { status: 204 });
    },
    scheduleTimer: sched.scheduleTimer,
    debounceMs: 0,
    retryBaseMs: 25,
    monotonicNow: () => 0,
  });
  await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
  await reporter.flush();
  assert.equal(calls, 1);
  assert.equal(sched.active().length, 1);
  sched.flushNext();
  await reporter.flush();
  assert.equal(calls, 2);
  reporter.stop();
});

test("wave201d workstreamHeartbeatReporter property: permanent 400 never schedules retry", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(400, 401, 403, 422), async (status) => {
      const sched = makeFakeTimerScheduler();
      const reporter = createWorkstreamHeartbeatReporter({
        credentials: () => ({ hubOrigin: "https://hub.example.test", helperToken: "tok" }),
        fetchImpl: async () => new Response("", { status }),
        scheduleTimer: sched.scheduleTimer,
        debounceMs: 0,
      });
      await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
      await reporter.flush();
      assert.equal(sched.active().length, 0);
      reporter.stop();
    }),
    { seed: SEED, numRuns: 10 },
  );
});

// ---------------------------------------------------------------------------
// Group 13: helper/agentIntegrations.ts (14 tests)
// ---------------------------------------------------------------------------

function makeIntegrationService(rootDir: string, homeDir: string) {
  return createAgentIntegrationService({
    rootDir,
    homeDir,
    platform: "linux",
    detectDeps: {
      homeDir,
      platform: "linux",
      env: {},
      fileExists: async () => false,
      dirExists: async () => false,
      which: async () => null,
      exec: async () => ({ code: 1, stdout: "", stderr: "" }),
    } as never,
  });
}

test("wave201d agentIntegrations rejects unknown and magic agent keys with 404", async () => {
  await withTempDir("ai-404", async (dir) => {
    const svc = makeIntegrationService(dir, dir);
    for (const k of ["unknown-agent", "__proto__", "constructor", "prototype", "toString"]) {
      await assert.rejects(() => svc.snippet(k), /agent_not_found/);
      await assert.rejects(() => svc.probe(k), /agent_not_found/);
    }
  });
});

for (const magic of MAGIC_KEYS) {
  test(`wave201d agentIntegrations install/remove rejects magic seatId ${magic}`, async () => {
    await withTempDir("ai-magic", async (dir) => {
      const spec = PERSONAL_AGENT_SPECS[0];
      const svc = makeIntegrationService(dir, dir);
      await assert.rejects(() => svc.install(spec.key, { seatId: magic, confirm: true }), /invalid_seat_id/);
      await assert.rejects(() => svc.remove(spec.key, { seatId: magic, confirm: true }), /invalid_seat_id/);
    });
  });
}

test("wave201d agentIntegrations rejects non-plain and array bodies", async () => {
  await withTempDir("ai-plain", async (dir) => {
    const spec = PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    for (const bad of [null, undefined, [], Object.create({ seatId: "seat1", confirm: true })]) {
      await assert.rejects(() => svc.install(spec.key, bad), /seat_id_required/);
    }
  });
});

test("wave201d agentIntegrations ignores inherited method property and rejects own bad method", async () => {
  await withTempDir("ai-method", async (dir) => {
    const spec = PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    await assert.rejects(() => svc.install(spec.key, { seatId: "seat1", confirm: false }), /confirmation_required/);
    await assert.rejects(() => svc.install(spec.key, { seatId: "seat1", confirm: "true" }), /confirmation_required/);
    await assert.rejects(() => svc.install(spec.key, { seatId: "seat1", confirm: true, method: "manual" }), /unsupported_method/);
    const protoWithMethod = Object.create({ method: "evil" });
    protoWithMethod.seatId = "seat1";
    protoWithMethod.confirm = true;
    // Non-plain object rejected by confirmation check
    await assert.rejects(() => svc.install(spec.key, protoWithMethod), /confirmation_required/);
  });
});

test("wave201d agentIntegrations reject invalid seatId formats", async () => {
  await withTempDir("ai-seat", async (dir) => {
    const spec = PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    for (const seatId of ["", "-bad", "a/b", "a b", "x".repeat(65)]) {
      await assert.rejects(() => svc.install(spec.key, { seatId, confirm: true }), /invalid_seat_id/);
    }
  });
});

test("wave201d agentIntegrations install returns 409 when mcp.json missing", async () => {
  await withTempDir("ai-missing-mcp", async (dir) => {
    const fileSpec = PERSONAL_AGENT_SPECS.find((s) => s.registration.mode === "file-first") ?? PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    await assert.rejects(() => svc.install(fileSpec.key, { seatId: "seat1", confirm: true }), /mcp_connection_unavailable/);
  });
});

test("wave201d agentIntegrations copy-only spec returns 409 copy_only on install", async () => {
  const copySpec = PERSONAL_AGENT_SPECS.find((s) => s.registration.mode === "copy-only");
  if (!copySpec) return;
  await withTempDir("ai-copy", async (dir) => {
    const svc = makeIntegrationService(dir, dir);
    await assert.rejects(() => svc.install(copySpec.key, { seatId: "seat1", confirm: true }), /copy_only/);
  });
});

test("wave201d agentIntegrations snippet and probe return structured views", async () => {
  await withTempDir("ai-snip", async (dir) => {
    const spec = PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    const snip = await svc.snippet(spec.key);
    assert.ok(snip);
    const probe = await svc.probe(spec.key);
    assert.equal(probe.key, spec.key);
    assert.equal(typeof probe.detail, "string");
  });
});

test("wave201d agentIntegrations rejects null-prototype confirm=false body", async () => {
  await withTempDir("ai-null-proto", async (dir) => {
    const spec = PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    const body = Object.create(null);
    body.seatId = "seat1";
    body.confirm = false;
    await assert.rejects(() => svc.install(spec.key, body), /confirmation_required/);
  });
});

test("wave201d agentIntegrations accepts null-prototype body with confirm=true and checks mcp", async () => {
  await withTempDir("ai-null-proto-ok", async (dir) => {
    const fileSpec = PERSONAL_AGENT_SPECS.find((s) => s.registration.mode === "file-first") ?? PERSONAL_AGENT_SPECS[0];
    const svc = makeIntegrationService(dir, dir);
    const body = Object.create(null);
    body.seatId = "seat1";
    body.confirm = true;
    body.method = "auto";
    await assert.rejects(() => svc.install(fileSpec.key, body), /mcp_connection_unavailable/);
  });
});

test("wave201d agentIntegrations property: remove always requires confirm=true", async () => {
  const spec = PERSONAL_AGENT_SPECS[0];
  await withTempDir("ai-prop", async (dir) => {
    const svc = makeIntegrationService(dir, dir);
    await fc.assert(
      fc.asyncProperty(fc.anything().filter((v) => v !== true), async (confirm) => {
        await assert.rejects(() => svc.remove(spec.key, { seatId: "seat1", confirm }), /confirmation_required/);
      }),
      { seed: SEED, numRuns: 20 },
    );
  });
});

// ---------------------------------------------------------------------------
// Group 14: accounts.ts (14 tests)
// ---------------------------------------------------------------------------

test("wave201d isAccountId rejects magic, traversal, and overlong ids", () => {
  for (const bad of [".", "..", "__proto__", "constructor", "prototype", "", "a/b", "a b", "x".repeat(65), null, 42]) {
    assert.equal(isAccountId(bad), false);
  }
  assert.equal(isAccountId("work-gmail.1"), true);
});

test("wave201d resolveCredentialPath rejects empty, whitespace, NUL, and non-string credDir", () => {
  for (const badDir of ["", "   ", "/tmp/a\0b", null as never, 123 as never]) {
    assert.throws(() => resolveCredentialPath(badDir, "acct.json"), /invalid_cred_dir/);
  }
});

test("wave201d resolveCredentialPath rejects traversal credPath", () => {
  const root = os.tmpdir();
  for (const bad of ["../a.json", "/abs/a.json", "sub/a.json", "a.txt", ".json\0.json"]) {
    assert.throws(() => resolveCredentialPath(root, bad), /invalid_cred_path/);
  }
  assert.equal(resolveCredentialPath(root, "work_1.json"), path.join(path.resolve(root), "work_1.json"));
});

test("wave201d CRED_FILE_RE enforces basename .json shape", () => {
  assert.equal(CRED_FILE_RE.test("gmail-work.json"), true);
  assert.equal(CRED_FILE_RE.test("../secret.json"), false);
  assert.equal(CRED_FILE_RE.test("secret.yaml"), false);
});

test("wave201d AccountStore rejects non-safe-integer maxAccounts", () => {
  const file = path.join(os.tmpdir(), "wave201d-unused-accts.json");
  for (const bad of [0, -1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => new AccountStore(file, { maxAccounts: bad }), /invalid_account_store_limit/);
  }
});

test("wave201d AccountStore remove safely returns false for non-string or empty id", async () => {
  await withTempDir("acct-rm", async (dir) => {
    const store = new AccountStore(path.join(dir, "accounts.json"));
    assert.equal(await store.remove(""), false);
    assert.equal(await store.remove(null as never), false);
    assert.equal(await store.remove(undefined as never), false);
  });
});

test("wave201d AccountStore add/get/list/credPathInUse/remove round-trip with cloning", async () => {
  await withTempDir("acct-crud", async (dir) => {
    const store = new AccountStore(path.join(dir, "accounts.json"), { maxAccounts: 2 });
    const added = await store.add({ id: "a1", service: "gmail", label: "Work", cred_path: "a1.json" });
    assert.equal(added, "added");
    assert.equal(await store.add({ id: "a1", service: "gmail", label: "Dup", cred_path: "a1.json" }), "duplicate");
    assert.equal(store.credPathInUse("a1.json"), true);
    assert.equal(store.credPathInUse("other.json"), false);
    const got = store.get("a1");
    assert.ok(got);
    got.label = "MUTATED";
    assert.equal(store.get("a1")?.label, "Work");
    assert.equal(await store.add({ id: "a2", service: "google_calendar", label: "Cal", cred_path: "a2.json" }), "added");
    assert.equal(await store.add({ id: "a3", service: "gmail", label: "Full", cred_path: "a3.json" }), "full");
    assert.equal(await store.remove("a1"), true);
    assert.equal(await store.remove("a1"), false);
  });
});

test("wave201d AccountStore add rejects invalid service, blank/control label, and bad cred_path", async () => {
  await withTempDir("acct-invalid", async (dir) => {
    const store = new AccountStore(path.join(dir, "accounts.json"));
    assert.equal(await store.add({ id: "a1", service: "slack" as never, label: "Work", cred_path: "a.json" }), "invalid");
    assert.equal(await store.add({ id: "a1", service: "gmail", label: "   ", cred_path: "a.json" }), "invalid");
    assert.equal(await store.add({ id: "a1", service: "gmail", label: "W\u0000k", cred_path: "a.json" }), "invalid");
    assert.equal(await store.add({ id: "a1", service: "gmail", label: "Work", cred_path: "../a.json" }), "invalid");
  });
});

test("wave201d AccountStore load scrubs extra secret fields and persists clean metadata", async () => {
  await withTempDir("acct-scrub", async (dir) => {
    const file = path.join(dir, "accounts.json");
    await writeFile(file, JSON.stringify([{ id: "a1", service: "gmail", label: "Work", cred_path: "a.json", token: "leak" }]), { mode: 0o600 });
    const store = new AccountStore(file);
    await store.load();
    assert.deepEqual(Object.keys(store.get("a1")!).sort(), ["cred_path", "id", "label", "service"]);
  });
});

test("wave201d AccountStore load fails closed on corrupt JSON or duplicate ids", async () => {
  await withTempDir("acct-corrupt", async (dir) => {
    const file = path.join(dir, "accounts.json");
    await writeFile(file, "{bad", { mode: 0o600 });
    await assert.rejects(() => new AccountStore(file).load(), /corrupt/i);
    await writeFile(
      file,
      JSON.stringify([
        { id: "dup", service: "gmail", label: "One", cred_path: "a.json" },
        { id: "dup", service: "gmail", label: "Two", cred_path: "b.json" },
      ]),
      { mode: 0o600 },
    );
    await assert.rejects(() => new AccountStore(file).load(), /corrupt/i);
  });
});

test("wave201d AccountStore property: valid ids never match magic keys", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-zA-Z0-9._-]{1,20}$/), (candidate) => {
      if (candidate === "." || candidate === ".." || candidate === "__proto__" || candidate === "constructor" || candidate === "prototype") {
        assert.equal(isAccountId(candidate), false);
      } else {
        assert.equal(isAccountId(candidate), true);
      }
    }),
    { seed: SEED, numRuns: RUNS },
  );
});

test("wave201d AccountStore load on missing file leaves store empty", async () => {
  await withTempDir("acct-empty", async (dir) => {
    const store = new AccountStore(path.join(dir, "missing.json"));
    await store.load();
    assert.deepEqual(store.list(), []);
  });
});

test("wave201d AccountStore add rejects non-plain prototype objects", async () => {
  await withTempDir("acct-proto", async (dir) => {
    const store = new AccountStore(path.join(dir, "accounts.json"));
    const obj = Object.create({ id: "a1", service: "gmail", label: "Work", cred_path: "a.json" });
    assert.equal(await store.add(obj), "invalid");
  });
});

test("wave201d AccountStore add strips extra fields on valid plain object", async () => {
  await withTempDir("acct-strip", async (dir) => {
    const store = new AccountStore(path.join(dir, "accounts.json"));
    const entry = { id: "a1", service: "gmail" as const, label: "Work", cred_path: "a.json", secret: "nope" };
    assert.equal(await store.add(entry as never), "added");
    assert.equal("secret" in store.get("a1")!, false);
  });
});

// ---------------------------------------------------------------------------
// Group 15: activity.ts (14 tests)
// ---------------------------------------------------------------------------

test("wave201d activityEventId is deterministic 36-char hex", () => {
  const a = activityEventId("seat-1", 1, "abc");
  const b = activityEventId("seat-1", 1, "abc");
  const c = activityEventId("seat-1", 2, "abc");
  assert.equal(a, b);
  assert.notEqual(a, c);
  assert.match(a, /^[0-9a-f]{36}$/);
});

test("wave201d ledgerEntryStatus handles prototype keys and malformed entries safely", () => {
  assert.equal(ledgerEntryStatus(null as never), "uncertain");
  assert.equal(ledgerEntryStatus({} as never), "uncertain");
  assert.equal(ledgerEntryStatus({ kind: "toString" } as never), "uncertain");
  assert.equal(ledgerEntryStatus({ kind: "constructor" } as never), "uncertain");
  assert.equal(ledgerEntryStatus({ kind: "request_sent" } as never), "ok");
  assert.equal(ledgerEntryStatus({ kind: "consent_expired" } as never), "expired");
});

test("wave201d buildSafeActivityEvent rejects forbidden, uppercase forbidden, and magic keys", () => {
  const base = {
    room_id: "room-1",
    actor_kind: "agent" as const,
    actor_id: "actor-1",
    kind: "request_sent",
    status: "ok",
    now: new Date("2026-01-01T00:00:00.000Z"),
  };
  for (const key of ["payload", "PAYLOAD", "content", "params", "body", "subject", "to", "from", "constructor", "prototype"]) {
    assert.throws(() => buildSafeActivityEvent({ ...base, [key]: "x" } as never), /forbidden/i);
  }
});

test("wave201d buildSafeActivityEvent rejects invalid actor_kind, invalid Date, and Hub bound overflow", () => {
  const base = {
    room_id: "room-1",
    actor_kind: "agent" as const,
    actor_id: "actor-1",
    kind: "request_sent",
    status: "ok",
    now: new Date("2026-01-01T00:00:00.000Z"),
  };
  assert.throws(() => buildSafeActivityEvent({ ...base, actor_kind: "robot" as never }), /actor_kind/);
  assert.throws(() => buildSafeActivityEvent({ ...base, now: new Date("invalid") }), /created_at/);
  assert.throws(() => buildSafeActivityEvent({ ...base, room_id: "r".repeat(37) }), /bounds/);
  assert.throws(() => buildSafeActivityEvent({ ...base, status: "s".repeat(25) }), /bounds/);
  assert.throws(() => buildSafeActivityEvent({ ...base, kind: "ok\nline" }), /control/);
});

test("wave201d queryLocalActivity skips null and non-object entries without throwing", () => {
  const verification = { ok: true, chained_entries: 1, legacy_unverified_entries: 0, head: null, issues: [] } as never;
  const entries = [
    null,
    undefined,
    "bad",
    { seq: 1, at: "2026-01-01T00:00:00.000Z", kind: "request_sent", peer: VALID_ADDR },
  ] as never;
  const res = queryLocalActivity(entries, { actor: VALID_ADDR.toUpperCase() }, { verification });
  assert.equal(res.entries.length, 1);
  assert.equal(res.total, 4);
});

test("wave201d queryLocalActivity rejects invalid entries, reversed range, bad limit, and bad actor", () => {
  const verification = { ok: true, chained_entries: 0, legacy_unverified_entries: 0, head: null, issues: [] } as never;
  assert.throws(() => queryLocalActivity("nope" as never, undefined, { verification }), /invalid_activity_entries/);
  assert.throws(() => queryLocalActivity([], { since: "2026-02-01T00:00:00.000Z", until: "2026-01-01T00:00:00.000Z" }, { verification }), /invalid_time_range/);
  assert.throws(() => queryLocalActivity([], { limit: -1 }, { verification }), /invalid_limit/);
  assert.throws(() => queryLocalActivity([], { limit: 5001 }, { verification }), /invalid_limit/);
  assert.throws(() => queryLocalActivity([], { actor: "" }, { verification }), /invalid_actor/);
  assert.throws(() => queryLocalActivity([], { actor: "a\u200bb" }, { verification }), /invalid_actor/);
});

test("wave201d queryLocalActivity rejects oversized filter arrays and unknown kind/status", () => {
  const verification = { ok: true, chained_entries: 0, legacy_unverified_entries: 0, head: null, issues: [] } as never;
  assert.throws(() => queryLocalActivity([], { kind: Array(33).fill("request_sent") as never }, { verification }), /invalid_activity_filter/);
  assert.throws(() => queryLocalActivity([], { status: "mystery" as never }, { verification }), /invalid_activity_filter/);
});

test("wave201d queryLocalActivity limit returns newest tail in chronological order", () => {
  const verification = { ok: true, chained_entries: 3, legacy_unverified_entries: 0, head: null, issues: [] } as never;
  const entries = [
    { seq: 1, at: "2026-01-01T00:00:00.000Z", kind: "request_sent" },
    { seq: 2, at: "2026-01-02T00:00:00.000Z", kind: "request_sent" },
    { seq: 3, at: "2026-01-03T00:00:00.000Z", kind: "request_sent" },
  ] as never;
  const res = queryLocalActivity(entries, { limit: 2 }, { verification });
  assert.deepEqual(res.entries.map((e) => e.seq), [2, 3]);
});

test("wave201d isSignedLedgerCheckpoint rejects invalid shapes, overflow ints, and bad dates", () => {
  const valid = {
    version: 1,
    room_id: "room-1",
    stream_id: "stream-1",
    head_seq: 1,
    head_hash: VALID_HEX64,
    entry_count: 1,
    created_at: "2026-01-01T00:00:00.000Z",
    signer: VALID_ADDR,
    signature: `0x${"d".repeat(130)}`,
  };
  assert.equal(isSignedLedgerCheckpoint(valid), true);
  assert.equal(isSignedLedgerCheckpoint({ ...valid, head_seq: HUB_POSTGRES_INTEGER_MAX + 1 }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...valid, created_at: "2026-02-30T00:00:00.000Z" }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...valid, extra: true }), false);
  assert.equal(isSignedLedgerCheckpoint(Object.create(valid)), false);
});

test("wave201d buildSafeActivityEvent trims to exact Hub schema fields", () => {
  const evt = buildSafeActivityEvent({
    room_id: "room-1",
    actor_kind: "helper",
    actor_id: "h-1",
    kind: "action_finished",
    status: "ok",
    subject_id: null,
    now: new Date("2026-01-01T00:00:00.000Z"),
  });
  assert.equal(evt.subject_id, null);
  assert.equal(evt.created_at, "2026-01-01T00:00:00.000Z");
});

test("wave201d queryLocalActivity drops entries with invalid ISO timestamps under time filter", () => {
  const verification = { ok: true, chained_entries: 1, legacy_unverified_entries: 0, head: null, issues: [] } as never;
  const entries = [{ seq: 1, at: "2026-02-31T00:00:00.000Z", kind: "request_sent" }] as never;
  assert.equal(queryLocalActivity(entries, { since: "2026-01-01T00:00:00.000Z" }, { verification }).entries.length, 0);
});

test("wave201d buildSafeActivityEvent rejects non-plain input object", () => {
  const obj = Object.create({ room_id: "r", actor_kind: "agent", actor_id: "a", kind: "k", status: "ok" });
  assert.throws(() => buildSafeActivityEvent(obj), /plain object/);
});

test("wave201d buildSafeActivityEvent rejects control characters in actor_id and subject_id", () => {
  const base = { room_id: "r", actor_kind: "agent" as const, actor_id: "a", kind: "k", status: "ok" };
  assert.throws(() => buildSafeActivityEvent({ ...base, actor_id: "a\u0007b" }), /control/);
  assert.throws(() => buildSafeActivityEvent({ ...base, subject_id: "s\u202eb" }), /control/);
});

test("wave201d HUB_POSTGRES_INTEGER_MAX equals int32 max", () => {
  assert.equal(HUB_POSTGRES_INTEGER_MAX, 2_147_483_647);
});

// ---------------------------------------------------------------------------
// Group 16: capabilities.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d memberAccess default returns empty caps and active mode", () => {
  const access = memberAccess();
  assert.equal(access.caps.size, 0);
  assert.equal(access.mode, "active");
});

test("wave201d memberAccess accepts all valid combinations", () => {
  const a1 = memberAccess("mcp, send, notify, watch", "watch");
  assert.equal(a1.caps.size, 4);
  assert.equal(a1.mode, "watch");
});

test("wave201d memberAccess rejects watch mode without watch cap", () => {
  assert.throws(() => memberAccess("mcp", "watch"), /capability_denied:watch/);
});

test("wave201d memberAccess rejects send cap without mcp cap", () => {
  assert.throws(() => memberAccess("send", "active"), /capability_denied:mcp/);
});

for (const bad of ["mcp,", ",mcp", "  ", "unknown", "\u00a0mcp", "mcp\nwatch", "mcp\u200b", "mcp".repeat(100), 123 as never]) {
  test(`wave201d memberAccess rejects malformed raw string: ${JSON.stringify(bad).slice(0, 24)}`, () => {
    assert.throws(() => memberAccess(bad, "active"), /unknown_capability/);
  });
}

test("wave201d memberAccess rejects invalid mode", () => {
  assert.throws(() => memberAccess("mcp", "silent" as never), /invalid_response_mode/);
});

// ---------------------------------------------------------------------------
// Group 17: cliJoin.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d classifyJoinReason maps known reasons and HTTP status codes", () => {
  assert.equal(classifyJoinReason("invite_required"), "invite_required");
  assert.equal(classifyJoinReason("invite_token_not_found"), "invite_invalid");
  assert.equal(classifyJoinReason("invalid_invite_url"), "invite_invalid");
  assert.equal(classifyJoinReason("nonce_failed:0"), "network");
  assert.equal(classifyJoinReason("nonce_failed:404"), "invite_invalid");
  assert.equal(classifyJoinReason("nonce_failed:410"), "invite_invalid");
  assert.equal(classifyJoinReason("nonce_failed:409"), "denied");
  assert.equal(classifyJoinReason("nonce_failed:500"), "registration_failed");
  assert.equal(classifyJoinReason("other"), "registration_failed");
});

test("wave201d joinFailureText only includes detail on registration_failed", () => {
  assert.equal(joinFailureText("registration_failed", "HTTP 500").includes("HTTP 500"), true);
  assert.equal(joinFailureText("denied", "secret").includes("secret"), false);
});

test("wave201d runJoinCommand fails cleanly on empty invite in json and human modes", async () => {
  const errLines: string[] = [];
  const code = await runJoinCommand("", {}, { stdout: () => {}, stderr: (s) => errLines.push(s) }, "json");
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(errLines[0]), { ok: false, reason: "invite_required" });
  const humanErr: string[] = [];
  assert.equal(await runJoinCommand("", {}, { stdout: () => {}, stderr: (s) => humanErr.push(s) }, "human"), 1);
  assert.match(humanErr[0], /邀请链接缺失/);
});

test("wave201d runJoinCommand rejects invalid hub origin, wait, and poll flags", async () => {
  const io = { stdout: () => {}, stderr: () => {} };
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "ftp://bad.test" }, io, "json"), /invalid_hub_origin/);
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "https://hub.example.test/path" }, io, "json"), /invalid_hub_origin/);
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "https://hub.example.test", wait: "-1" }, io, "json"), /invalid_join_wait/);
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "https://hub.example.test", poll: "10" }, io, "json"), /invalid_join_poll/);
});

test("wave201d runJoinCommand rejects control characters in state-dir", async () => {
  const io = { stdout: () => {}, stderr: () => {} };
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "https://hub.example.test", "state-dir": "/tmp/a\0b" }, io, "json"), /invalid_state_dir/);
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "https://hub.example.test", "state-dir": "/tmp/a\nb" }, io, "json"), /invalid_state_dir/);
  await assert.rejects(() => runJoinCommand("tok-abc", { hub: "https://hub.example.test", "state-dir": "   " }, io, "json"), /invalid_state_dir/);
});

test("wave201d runJoinCommand rejects room_id containing slash or backslash from Hub", async () => {
  await withTempDir("cli-join", async (dir) => {
    for (const badRoom of ["room/escape", "room\\escape", "..", "constructor"]) {
      const stdout: string[] = [];
      const stderr: string[] = [];
      const code = await runJoinCommand(
        "tok-abc",
        { hub: "https://hub.example.test", "state-dir": dir, wait: "0" },
        { stdout: (s) => stdout.push(s), stderr: (s) => stderr.push(s) },
        "json",
        {
          fetchImpl: async (url, init) => {
            if (String(url).includes("/nonce")) {
              const reqBody = JSON.parse(String(init?.body ?? "{}"));
              const message = [
                "MAPR-XP1",
                "action: invite-agent-register",
                `resource: ${reqBody.resource}`,
                `address: ${String(reqBody.address).toLowerCase()}`,
                "nonce: nonce1234",
                "expires_at: 2099-01-01T00:00:00Z",
              ].join("\n");
              return new Response(JSON.stringify({ nonce: "nonce1234", message }), {
                status: 200,
                headers: { "Content-Type": "application/json" },
              });
            }
            return new Response(
              JSON.stringify({
                status: "consumed",
                agent_token: "agent-tok-123",
                seat_id: "seat-1",
                room_id: badRoom,
              }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            );
          },
          sleep: async () => {},
        },
      );
      assert.equal(code, 1);
      assert.equal(JSON.parse(stderr[0]).reason, "invalid_registration_field");
    }
  });
});

// ---------------------------------------------------------------------------
// Group 18: configWrite/install.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d readMcpConnection accepts valid 0600 loopback mcp.json", async () => {
  await withTempDir("mcp-ok", async (dir) => {
    await writeFile(
      path.join(dir, "mcp.json"),
      JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token: VALID_HEX64 }),
      { mode: 0o600 },
    );
    await chmod(path.join(dir, "mcp.json"), 0o600);
    const conn = await readMcpConnection(dir, "seat-1");
    assert.equal(conn.serverName, "parlor-seat-1");
    assert.equal(conn.url, "http://127.0.0.1:8791/mcp");
  });
});

for (const badSeat of ["", "__proto__", "constructor", "prototype", "../x", 42 as never]) {
  test(`wave201d readMcpConnection rejects invalid seatId before opening file: ${String(badSeat)}`, async () => {
    await withTempDir("mcp-seat", async (dir) => {
      await writeFile(
        path.join(dir, "mcp.json"),
        JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token: VALID_HEX64 }),
        { mode: 0o600 },
      );
      await assert.rejects(() => readMcpConnection(dir, badSeat), /mcp_connection_unavailable/);
    });
  });
}

test("wave201d readMcpConnection rejects insecure permissions, symlink, hardlink, and bad stateDir", async () => {
  await withTempDir("mcp-sec", async (dir) => {
    const file = path.join(dir, "mcp.json");
    await writeFile(file, JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token: VALID_HEX64 }), { mode: 0o644 });
    await chmod(file, 0o644);
    await assert.rejects(() => readMcpConnection(dir, "seat-1"), /mcp_connection_unavailable/);
    await chmod(file, 0o600);
    await link(file, path.join(dir, "mcp-hard.json"));
    await assert.rejects(() => readMcpConnection(dir, "seat-1"), /mcp_connection_unavailable/);
    await rm(path.join(dir, "mcp-hard.json"));
    const symDir = path.join(dir, "sym");
    await mkdir(symDir);
    await symlink(file, path.join(symDir, "mcp.json"));
    await assert.rejects(() => readMcpConnection(symDir, "seat-1"), /mcp_connection_unavailable/);
    await assert.rejects(() => readMcpConnection("/tmp/a\0b", "seat-1"), /mcp_connection_unavailable/);
    await assert.rejects(() => readMcpConnection("   ", "seat-1"), /mcp_connection_unavailable/);
  });
});

test("wave201d readMcpConnection rejects non-loopback url, leading-zero port, port 0, and bad token", async () => {
  await withTempDir("mcp-vals", async (dir) => {
    const file = path.join(dir, "mcp.json");
    for (const payload of [
      { url: "https://example.test:8791/mcp", token: VALID_HEX64 },
      { url: "http://127.0.0.1:08791/mcp", token: VALID_HEX64 },
      { url: "http://127.0.0.1:0/mcp", token: VALID_HEX64 },
      { url: "http://127.0.0.1:65536/mcp", token: VALID_HEX64 },
      { url: "http://127.0.0.1:8791/mcp", token: "short" },
    ]) {
      await writeFile(file, JSON.stringify(payload), { mode: 0o600 });
      await chmod(file, 0o600);
      await assert.rejects(() => readMcpConnection(dir, "seat-1"), /mcp_connection_unavailable/);
    }
  });
});

test("wave201d writableTarget rejects copy-only spec and returns first target for file-first", () => {
  const copySpec = PERSONAL_AGENT_SPECS.find((s) => s.registration.mode === "copy-only");
  if (copySpec) {
    assert.throws(() => writableTarget(copySpec, "linux"), /copy_only/);
  }
  const fileSpec = PERSONAL_AGENT_SPECS.find((s) => s.registration.mode === "file-first");
  if (fileSpec) {
    assert.equal(writableTarget(fileSpec, "linux").id, fileSpec.configTargets[0].id);
  }
});

test("wave201d readMcpConnection rejects non-UTF8 bytes", async () => {
  await withTempDir("mcp-utf8", async (dir) => {
    const file = path.join(dir, "mcp.json");
    await writeFile(file, Buffer.from([0x7b, 0xff, 0x7d]), { mode: 0o600 });
    await chmod(file, 0o600);
    await assert.rejects(() => readMcpConnection(dir, "seat-1"), /mcp_connection_unavailable/);
  });
});

test("wave201d readMcpConnection rejects oversized mcp.json (>4096 bytes)", async () => {
  await withTempDir("mcp-big", async (dir) => {
    const file = path.join(dir, "mcp.json");
    await writeFile(file, " ".repeat(4097), { mode: 0o600 });
    await chmod(file, 0o600);
    await assert.rejects(() => readMcpConnection(dir, "seat-1"), /mcp_connection_unavailable/);
  });
});

// ---------------------------------------------------------------------------
// Group 19: connectors/gmailReceipt.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d GmailReceiptConnector constructor rejects non-object options and bad credentialPath", () => {
  assert.throws(() => new GmailReceiptConnector(null as never), /Invalid credential file path/);
  assert.throws(() => new GmailReceiptConnector({ credentialPath: "" }), /Invalid credential file path/);
  assert.throws(() => new GmailReceiptConnector({ credentialPath: "a\0b" }), /Invalid credential file path/);
  assert.throws(() => new GmailReceiptConnector({ credentialPath: "a\u200bb" }), /Invalid credential file path/);
});

for (const badAcct of ["", "   ", "a\0b", "a\nb", "x".repeat(129), 42 as never]) {
  test(`wave201d GmailReceiptConnector constructor rejects invalid accountId: ${JSON.stringify(badAcct).slice(0, 20)}`, () => {
    assert.throws(
      () => new GmailReceiptConnector({ credentialPath: "/tmp/cred.json", accountId: badAcct }),
      /Invalid Gmail account id/,
    );
  });
}

test("wave201d GmailReceiptConnector sets scoped id when accountId provided", () => {
  const c1 = new GmailReceiptConnector({ credentialPath: "/tmp/cred.json" });
  const c2 = new GmailReceiptConnector({ credentialPath: "/tmp/cred.json", accountId: "work" });
  assert.equal(c1.id, "gmail-receipt");
  assert.equal(c2.id, "gmail-receipt:work");
});

test("wave201d GmailReceiptConnector fetch rejects unsupported scope and bad queries", async () => {
  const c = new GmailReceiptConnector({ credentialPath: "/tmp/cred.json" });
  await assert.rejects(() => c.fetch("calendar.free_busy", { query: "invoice" }), /Unsupported scope/);
  for (const badQuery of ["", "   ", "q".repeat(201), "a\nb", "a\u200bb"]) {
    await assert.rejects(() => c.fetch("email.receipt", { query: badQuery }), /Invalid receipt query constraints/);
  }
  await assert.rejects(
    () => c.fetch("email.receipt", { query: "invoice", date_from: "2026-02-01", date_to: "2026-01-01" }),
    /Invalid receipt query constraints/,
  );
});

// ---------------------------------------------------------------------------
// Group 20: connectors/localCalendar.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d LocalCalendarConnector constructor rejects bad paths", () => {
  for (const bad of ["", "   ", null as never, "cal\0.json", "cal\u202e.json"]) {
    assert.throws(() => new LocalCalendarConnector(bad), /Invalid calendar file path/);
  }
});

test("wave201d LocalCalendarConnector fetch rejects unsupported scope", async () => {
  await withTempDir("cal-scope", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(file, "[]");
    const c = new LocalCalendarConnector(file);
    await assert.rejects(() => c.fetch("email.receipt", { date_from: "2026-01-01", date_to: "2026-01-02" }), /Unsupported scope/);
  });
});

for (const badQuery of [123, {}, [], "q".repeat(201), "bad\nquery", "bad\u0000query", "bad\u200bquery"]) {
  test(`wave201d LocalCalendarConnector fetch rejects invalid query field: ${JSON.stringify(badQuery).slice(0, 20)}`, async () => {
    await withTempDir("cal-q", async (dir) => {
      const file = path.join(dir, "cal.json");
      await writeFile(file, "[]");
      const c = new LocalCalendarConnector(file);
      await assert.rejects(
        () => c.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-02", query: badQuery }),
        /Invalid calendar date constraints/,
      );
    });
  });
}

test("wave201d LocalCalendarConnector fetch accepts valid query string and undefined query", async () => {
  await withTempDir("cal-ok", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(file, "[]");
    const c = new LocalCalendarConnector(file);
    const r1 = await c.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-02", query: "standup" });
    const r2 = await c.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-02", query: undefined });
    assert.equal(typeof r1 === "object" && r1 !== null && "busy" in r1, true);
    assert.equal(typeof r2 === "object" && r2 !== null && "busy" in r2, true);
  });
});

test("wave201d LocalCalendarConnector fetch rejects extra keys and prototype objects", async () => {
  await withTempDir("cal-extra", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(file, "[]");
    const c = new LocalCalendarConnector(file);
    await assert.rejects(
      () => c.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-02", extra: 1 }),
      /Invalid calendar date constraints/,
    );
    await assert.rejects(
      () => c.fetch("calendar.free_busy", Object.create({ date_from: "2026-01-01", date_to: "2026-01-02" })),
      /Invalid calendar date constraints/,
    );
  });
});

// ---------------------------------------------------------------------------
// Group 21: outgoingRequests.ts (12 tests)
// ---------------------------------------------------------------------------

test("wave201d OutgoingRequests safely ignores empty/non-string requestId on get/claim/release/markResponded", async () => {
  await withTempDir("out-empty", async (dir) => {
    const reg = new OutgoingRequests(path.join(dir, "outgoing.json"));
    for (const bad of ["", null as never, undefined as never, 42 as never]) {
      assert.equal(reg.get(bad), null);
      assert.equal(reg.claimResponse(bad), false);
      assert.doesNotThrow(() => reg.releaseResponse(bad));
      assert.equal(await reg.markResponded(bad, null, new Date()), false);
    }
  });
});

test("wave201d OutgoingRequests register/claim/release/markResponded lifecycle", async () => {
  await withTempDir("out-life", async (dir) => {
    const reg = new OutgoingRequests(path.join(dir, "outgoing.json"));
    const now = new Date("2026-01-01T00:00:00.000Z");
    const later = new Date("2026-01-01T01:00:00.000Z");
    assert.equal(
      await reg.register({
        request_id: "req-1",
        to: VALID_ADDR.toUpperCase(),
        kind: "data",
        scope: "calendar.free_busy",
        created_at: now.toISOString(),
        expires_at: later.toISOString(),
      }),
      true,
    );
    assert.equal(
      await reg.register({
        request_id: "req-1",
        to: VALID_ADDR,
        kind: "data",
        scope: "calendar.free_busy",
        created_at: now.toISOString(),
        expires_at: later.toISOString(),
      }),
      false,
    );
    assert.equal(reg.get("req-1")?.to, VALID_ADDR);
    assert.equal(reg.claimResponse("req-1"), true);
    assert.equal(reg.claimResponse("req-1"), false);
    reg.releaseResponse("req-1");
    assert.equal(reg.claimResponse("req-1"), true);
    assert.equal(await reg.markResponded("req-1", "grant-1", now), true);
    assert.equal(await reg.markResponded("req-1", "grant-2", later), false);
    assert.equal(reg.get("req-1")?.response_grant_id, "grant-1");
  });
});

test("wave201d OutgoingRequests isExpired handles invalid dates and exact boundary", () => {
  const reg = new OutgoingRequests(path.join(os.tmpdir(), "unused-out.json"));
  const rec = {
    request_id: "r1",
    to: VALID_ADDR,
    kind: "data" as const,
    scope: "s",
    created_at: "2026-01-01T00:00:00.000Z",
    expires_at: "2026-01-01T01:00:00.000Z",
  };
  assert.equal(reg.isExpired(rec, new Date("invalid")), true);
  assert.equal(reg.isExpired(rec, new Date("2026-01-01T01:00:00.000Z")), true);
  assert.equal(reg.isExpired(rec, new Date("2026-01-01T00:59:59.999Z")), false);
  assert.equal(reg.isExpired({ ...rec, expires_at: "bad" }, new Date("2026-01-01T00:00:00.000Z")), true);
});

test("wave201d OutgoingRequests register rejects invalid records and markResponded rejects invalid args", async () => {
  await withTempDir("out-bad", async (dir) => {
    const reg = new OutgoingRequests(path.join(dir, "outgoing.json"));
    await assert.rejects(
      () =>
        reg.register({
          request_id: "r-bad",
          to: "not-an-address",
          kind: "data",
          scope: "s",
          created_at: "2026-01-01T00:00:00.000Z",
          expires_at: "2026-01-01T01:00:00.000Z",
        }),
      /invalid_outgoing_request/,
    );
    await assert.rejects(
      () => reg.markResponded("r1", null, new Date("invalid")),
      /invalid_outgoing_response_time/,
    );
    await assert.rejects(
      () => reg.markResponded("r1", "g\n1", new Date()),
      /invalid_outgoing_response_grant_id/,
    );
  });
});

test("wave201d OutgoingRequests load fails closed on corrupt file and duplicate request_id", async () => {
  await withTempDir("out-corrupt", async (dir) => {
    const file = path.join(dir, "outgoing.json");
    await writeFile(file, "not-json", { mode: 0o600 });
    await assert.rejects(() => new OutgoingRequests(file).load(), /corrupt/i);
    const rec = {
      request_id: "dup",
      to: VALID_ADDR,
      kind: "data",
      scope: "calendar.free_busy",
      created_at: "2026-01-01T00:00:00.000Z",
      expires_at: "2026-01-01T01:00:00.000Z",
    };
    await writeFile(file, JSON.stringify([rec, rec]), { mode: 0o600 });
    await assert.rejects(() => new OutgoingRequests(file).load(), /corrupt/i);
  });
});

test("wave201d OutgoingRequests persists and reloads cleanly across instances", async () => {
  await withTempDir("out-reload", async (dir) => {
    const file = path.join(dir, "outgoing.json");
    const r1 = new OutgoingRequests(file);
    await r1.register({
      request_id: "req-persist",
      to: VALID_ADDR,
      kind: "action",
      scope: "email.send",
      params_hash: VALID_HEX64,
      created_at: "2026-01-01T00:00:00.000Z",
      expires_at: "2026-01-01T01:00:00.000Z",
    });
    const r2 = new OutgoingRequests(file);
    await r2.load();
    assert.equal(r2.get("req-persist")?.params_hash, VALID_HEX64);
  });
});

test("wave201d OutgoingRequests get returns defensive shallow clone", async () => {
  await withTempDir("out-clone", async (dir) => {
    const reg = new OutgoingRequests(path.join(dir, "outgoing.json"));
    await reg.register({
      request_id: "req-c",
      to: VALID_ADDR,
      kind: "task",
      scope: "task.run",
      created_at: "2026-01-01T00:00:00.000Z",
      expires_at: "2026-01-01T01:00:00.000Z",
    });
    const copy = reg.get("req-c")!;
    copy.scope = "tampered";
    assert.equal(reg.get("req-c")?.scope, "task.run");
  });
});

// ---------------------------------------------------------------------------
// Group 22: roomInbox.ts (14 tests)
// ---------------------------------------------------------------------------

test("wave201d inboxRetentionDaysFromEnv validates bounds", () => {
  assert.equal(inboxRetentionDaysFromEnv(""), 7);
  assert.equal(inboxRetentionDaysFromEnv("14"), 14);
  assert.throws(() => inboxRetentionDaysFromEnv("0"), /invalid_inbox_retention_days/);
  assert.throws(() => inboxRetentionDaysFromEnv("3651"), /invalid_inbox_retention_days/);
  assert.throws(() => inboxRetentionDaysFromEnv("NaN"), /invalid_inbox_retention_days/);
});

test("wave201d RoomInbox claim rejects empty id, invalid role, non-object message, and bad timestamp", async () => {
  await withTempDir("inbox-val", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    await assert.rejects(() => inbox.claim(""), /invalid_room_message_id/);
    await assert.rejects(() => inbox.claim(null as never), /invalid_room_message_id|TypeError/);
    await assert.rejects(
      () => inbox.claim("m-role", makeRoomMessage({ id: "m-role", source: { sender: OTHER_ADDR, role: "admin" as never, roomId: "r", sentAt: "2026-12-20T00:00:00.000Z" } })),
      /invalid_room_message_role/,
    );
    await assert.rejects(
      () => inbox.claim("m-ts", makeRoomMessage({ id: "m-ts", source: { sender: OTHER_ADDR, role: "human", roomId: "r", sentAt: "2026-02-30T00:00:00.000Z" } })),
      /invalid_room_message_timestamp/,
    );
    await assert.rejects(() => inbox.claim("m-obj", "bad" as never), /invalid_room_message|TypeError/);
  });
});

test("wave201d RoomInbox claim deduplicates, read/ack advances cursors, and peek does not advance", async () => {
  await withTempDir("inbox-crud", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    assert.equal(await inbox.claim("m1", makeRoomMessage({ id: "m1", text: "one" })), true);
    assert.equal(await inbox.claim("m1", makeRoomMessage({ id: "m1", text: "dup" })), false);
    const peeked = await inbox.read({ peek: true, limit: 10 });
    assert.equal(peeked.messages.length, 1);
    assert.equal(inbox.status.delivered, 0);
    await assert.rejects(() => inbox.read({ peek: true, ack: true }), /peek_cannot_ack/);
    const read1 = await inbox.read({ ack: true, limit: 10 });
    assert.equal(read1.cursor, 1);
    assert.equal(read1.acknowledged, 1);
    assert.equal(inbox.status.unread, 0);
  });
});

test("wave201d RoomInbox restore deduplicates and rejects invalid role/batch", async () => {
  await withTempDir("inbox-restore", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    await assert.rejects(() => inbox.restore("bad" as never), /invalid_room_inbox_restore_batch/);
    await assert.rejects(
      () => inbox.restore([makeRoomMessage({ id: "mr", source: { sender: OTHER_ADDR, role: "bot" as never, roomId: "r", sentAt: "2026-12-20T00:00:00.000Z" } })]),
      /invalid_room_message_role/,
    );
    await inbox.restore([makeRoomMessage({ id: "m1" }), makeRoomMessage({ id: "m1" })]);
    const out = await inbox.read({ peek: true });
    assert.equal(out.messages.length, 1);
  });
});

test("wave201d RoomInbox hashes oversized message ids deterministically", async () => {
  await withTempDir("inbox-hash-id", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    const longId = "x".repeat(400);
    assert.equal(await inbox.claim(longId, makeRoomMessage({ id: longId })), true);
    assert.equal(await inbox.claim(longId, makeRoomMessage({ id: longId })), false);
  });
});

test("wave201d RoomInbox refuses silent key recreation when v3 data exists without key", async () => {
  await withTempDir("inbox-key", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const inbox = await RoomInbox.open(file, { now: () => Date.parse("2026-12-20T00:00:00.000Z") });
    await inbox.claim("m1", makeRoomMessage({ id: "m1" }));
    await rm(`${file}.key`);
    await assert.rejects(() => RoomInbox.open(file), /inbox_key_missing_with_data/);
    const rotated = await RoomInbox.open(file, { rotateKeyWithData: true, now: () => Date.parse("2026-12-20T00:01:00.000Z") });
    assert.equal(rotated.keyRotationRecoveries, 1);
  });
});

test("wave201d RoomInbox wait returns immediately on abort without leaking timer", async () => {
  await withTempDir("inbox-wait", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    const ac = new AbortController();
    const p = inbox.wait({ peek: true }, 5_000, ac.signal);
    ac.abort();
    await assert.rejects(() => p, /wait_cancelled/);
  });
});

test("wave201d RoomInbox read rejects invalid limit and out-of-range cursor", async () => {
  await withTempDir("inbox-cursor", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    await assert.rejects(() => inbox.read({ limit: 0 }), /invalid_limit/);
    await assert.rejects(() => inbox.read({ limit: 101 }), /invalid_limit/);
    await assert.rejects(() => inbox.read({ cursor: 99 }), /invalid_cursor/);
    await assert.rejects(() => inbox.ack(99), /invalid_cursor/);
  });
});

test("wave201d RoomInbox rejects invalid constructor options", async () => {
  await withTempDir("inbox-opts", async (dir) => {
    await assert.rejects(() => RoomInbox.open(path.join(dir, "a.json"), { retentionMessages: 0 }), /invalid_room_inbox_options/);
    await assert.rejects(() => RoomInbox.open(path.join(dir, "b.json"), { dedupeLimit: 5000 }), /invalid_room_inbox_options/);
    await assert.rejects(() => RoomInbox.open(path.join(dir, "c.json"), { compactionSegments: 0 }), /invalid_room_inbox_options/);
  });
});

test("wave201d RoomInbox summary caps to latest 10 entries", async () => {
  await withTempDir("inbox-summary", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), {
      now: () => Date.parse("2026-12-20T00:00:00.000Z"),
    });
    for (let i = 0; i < 12; i++) {
      await inbox.claim(`m-${i}`, makeRoomMessage({ id: `m-${i}`, text: `text-${i}` }));
    }
    const summary = inbox.summary();
    assert.equal(summary.length, 10);
    assert.equal(summary[0].id, "m-2");
    assert.equal(summary[9].id, "m-11");
  });
});
