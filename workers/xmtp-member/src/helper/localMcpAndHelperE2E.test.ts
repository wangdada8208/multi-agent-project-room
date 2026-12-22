import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
import type { AddressInfo } from "node:net";
import { chmod, mkdir, mkdtemp, readdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test, { type TestContext } from "node:test";
import { memberAccess } from "../capabilities.ts";
import { authorizeMcpSend, MCP_CONNECTION_FILE, startLocalMcp } from "../mcp.ts";
import { RoomInbox } from "../roomInbox.ts";
import { createAgentIntegrationService, type AgentIntegrationService } from "./agentIntegrations.ts";
import type { HubClient } from "./hubClient.ts";
import { createSeatStore, SEAT_PORT_BASE, type SeatStore, type SeatSupervisor } from "./seats.ts";
import { createHelperServer, handleCreateSeat, handleSetSeatResponseMode, type HelperServerDeps } from "./server.ts";
import { pauseSeat, resumeSeat } from "./serverSeatRoutes.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import { targetPathFor } from "../personalAgents/types.ts";
import type { HelperConfig, LocalAgent, SeatGrant, SeatRecord, SeatView } from "./types.ts";

const BOOTSTRAP = "wave86c-bootstrap";
const CFG: HelperConfig = {
  hubOrigin: "https://hub.example",
  helperId: "helper-e2e",
  helperToken: "helper-token",
  deviceName: "dev",
  ownerUserId: "owner",
  ownerDisplayName: "Owner",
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

function deferred<T = void>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

async function tmpdir(t: TestContext, prefix: string): Promise<string> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  t.after(() => rm(dir, { recursive: true, force: true }));
  return dir;
}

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
  return { calls, supervisor, running };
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

function fakeHub(overrides: Partial<HubClient> = {}): HubClient {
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
    version: "wave86c-test",
    config: () => CFG,
    pair: async () => CFG,
    hub: () => null,
    agents: async () => [CLAUDE],
    rescan: async () => [CLAUDE],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({ assistants: [], checkedAt: new Date(0).toISOString() }),
    store,
    supervisor,
    ...over,
  };
}

type RawResponse = { status: number; headers: http.IncomingHttpHeaders; bodyText: string; body: any };

function rawRequest(port: number, options: {
  method?: string;
  path: string;
  headers?: Record<string, string>;
  body?: unknown;
}): Promise<RawResponse> {
  return new Promise((resolve, reject) => {
    const payload = options.body === undefined
      ? undefined
      : typeof options.body === "string" || Buffer.isBuffer(options.body)
        ? options.body
        : JSON.stringify(options.body);
    const req = http.request({
      host: "127.0.0.1",
      port,
      method: options.method ?? "GET",
      path: options.path,
      agent: false,
      headers: {
        ...(payload !== undefined ? { "Content-Type": "application/json", "Content-Length": String(Buffer.byteLength(payload)) } : {}),
        ...(options.headers ?? {}),
      },
    }, (res) => {
      let data = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => { data += chunk; });
      res.on("end", () => {
        let body: any = data;
        try { body = data ? JSON.parse(data) : null; } catch {}
        resolve({ status: res.statusCode ?? 0, headers: res.headers, bodyText: data, body });
      });
    });
    req.on("error", reject);
    if (payload !== undefined) req.write(payload);
    req.end();
  });
}

async function withHelperServer(deps: HelperServerDeps, fn: (port: number) => Promise<void>): Promise<void> {
  const server = createHelperServer(deps, BOOTSTRAP);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    await fn((server.address() as AddressInfo).port);
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

async function startMcp(t: TestContext, input: {
  stateDir: string;
  send?: (roomId: string, text: string) => Promise<void>;
  room?: () => Promise<{ id: string; name: string; inbox: RoomInbox } | null>;
}) {
  const inbox = await RoomInbox.open(path.join(input.stateDir, "inbox.json"));
  const sends: { roomId: string; text: string }[] = [];
  const service = await startLocalMcp({
    ...memberAccess("mcp,send"),
    stateDir: input.stateDir,
    connected: () => true,
    room: input.room ?? (async () => ({ id: "room", name: "Room", inbox })),
    send: input.send ?? (async (roomId, text) => { sends.push({ roomId, text }); }),
    audit: () => {},
  });
  t.after(() => service.stop());
  const connection = JSON.parse(await readFile(path.join(input.stateDir, MCP_CONNECTION_FILE), "utf8")) as { url: string; token: string };
  return { inbox, sends, service, connection };
}

function mcpRpc(connection: { url: string; token: string }, method: string, params: unknown, id: number, headers: Record<string, string> = {}): Promise<RawResponse> {
  const url = new URL(connection.url);
  return rawRequest(Number(url.port), {
    method: "POST",
    path: url.pathname,
    headers: {
      Authorization: `Bearer ${connection.token}`,
      Accept: "application/json, text/event-stream",
      ...headers,
    },
    body: { jsonrpc: "2.0", id, method, params },
  });
}

async function assertRealMcpChain(connection: { url: string; token: string }): Promise<void> {
  const initialize = await mcpRpc(connection, "initialize", {
    protocolVersion: "2025-11-25",
    capabilities: {},
    clientInfo: { name: "wave86c-e2e", version: "1" },
  }, 1);
  assert.equal(initialize.status, 200);
  assert.equal(initialize.body.result.serverInfo.name, "parlor");

  const tools = await mcpRpc(connection, "tools/list", {}, 2);
  assert.equal(tools.status, 200);
  assert.ok(tools.body.result.tools.some((tool: { name: string }) => tool.name === "parlor_status"));
  assert.ok(tools.body.result.tools.some((tool: { name: string }) => tool.name === "parlor_inbox"));

  const status = await mcpRpc(connection, "tools/call", { name: "parlor_status", arguments: {} }, 3);
  assert.equal(status.status, 200);
  assert.equal(status.body.result.isError, false);
  const statusPayload = JSON.parse(status.body.result.content[0].text);
  assert.equal(statusPayload.connected, true);

  const inbox = await mcpRpc(connection, "tools/call", { name: "parlor_inbox", arguments: {} }, 4);
  assert.equal(inbox.status, 200);
  assert.equal(inbox.body.result.isError, false);
}

function targetFile(home: string, key: string): string {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get(key);
  assert.ok(spec, key);
  const target = spec.configTargets[0];
  assert.ok(target, key);
  return path.join(home, targetPathFor(target, "linux"));
}

function jsonConnection(configText: string, serverPath: readonly string[], serverName: string, urlField: string): { url: string; token: string } {
  let node: any = JSON.parse(configText);
  for (const key of serverPath) node = node[key];
  const entry = node[serverName];
  const match = /^Bearer ([a-f0-9]{64})$/.exec(entry?.headers?.Authorization ?? "");
  assert.ok(match, "managed JSON config must contain a bearer token");
  assert.equal(typeof entry?.[urlField], "string");
  return { url: entry[urlField], token: match[1] };
}

function hermesConnection(configText: string, serverName: string): { url: string; token: string } {
  const block = new RegExp(`${serverName}:\\n(?:    [^\\n]+\\n)+`).exec(configText)?.[0] ?? "";
  const url = /url: "(http:\/\/127\.0\.0\.1:\d+\/mcp)"/.exec(block)?.[1];
  const token = /Authorization: "Bearer ([a-f0-9]{64})"/.exec(block)?.[1];
  assert.ok(url, "Hermes config must contain the MCP URL");
  assert.ok(token, "Hermes config must contain the bearer token");
  return { url, token };
}

test("local MCP adversarial boundaries: rebinding, origin, bearer, body and connection cap fail closed", async (t) => {
  const root = await tmpdir(t, "wave86c-mcp-adversarial-");
  const stateDir = path.join(root, "state");
  const { connection } = await startMcp(t, { stateDir });
  const port = Number(new URL(connection.url).port);

  for (const host of ["evil.com", "127.0.0.1.evil.com", "localhost.evil.com"]) {
    const res = await mcpRpc(connection, "tools/list", {}, 10, { Host: host });
    assert.equal(res.status, 403, host);
  }
  const evilOrigin = await mcpRpc(connection, "tools/list", {}, 11, { Origin: "https://evil.example" });
  assert.equal(evilOrigin.status, 403);
  const wrongToken = await mcpRpc({ ...connection, token: "0".repeat(64) }, "tools/list", {}, 12);
  assert.equal(wrongToken.status, 401);
  const missingToken = await rawRequest(port, {
    method: "POST",
    path: "/mcp",
    headers: { Accept: "application/json, text/event-stream" },
    body: { jsonrpc: "2.0", id: 13, method: "tools/list", params: {} },
  });
  assert.equal(missingToken.status, 401);

  const oversized = await rawRequest(port, {
    method: "POST",
    path: "/mcp",
    headers: {
      Authorization: `Bearer ${connection.token}`,
      Accept: "application/json, text/event-stream",
    },
    body: `{"jsonrpc":"2.0","id":14,"method":"tools/list","params":{"pad":"${"x".repeat(40_000)}"}}`,
  });
  assert.ok(oversized.status >= 400 && oversized.status < 500, `oversized body must be rejected, got ${oversized.status}`);
  assert.equal(oversized.bodyText.includes(connection.token), false);

  const idleSockets: net.Socket[] = [];
  const openIdle = (index: number) => new Promise<net.Socket>((resolve, reject) => {
    const socket = net.connect(port, "127.0.0.1");
    socket.once("connect", () => {
      socket.removeListener("error", reject);
      socket.on("error", () => {});
      resolve(socket);
    });
    socket.once("error", reject);
    socket.setNoDelay(true);
    socket.setKeepAlive(false);
    socket.unref();
    socket.setTimeout(2_000, () => socket.destroy(new Error(`idle test socket ${index} timed out`)));
  });
  try {
    for (let index = 0; index < 16; index++) idleSockets.push(await openIdle(index));
    const outcome = await new Promise<"response" | "closed" | "timeout">((resolve) => {
      const probe = net.connect(port, "127.0.0.1");
      let sawResponse = false;
      let done = false;
      const finish = (kind: "response" | "closed" | "timeout") => {
        if (done) return;
        done = true;
        probe.destroy();
        resolve(kind);
      };
      probe.on("data", (chunk) => { if (chunk.length) sawResponse = true; });
      probe.once("error", () => {});
      probe.once("close", () => finish(sawResponse ? "response" : "closed"));
      probe.setTimeout(1_000, () => finish(sawResponse ? "response" : "timeout"));
      probe.once("connect", () => {
        probe.write("POST /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}");
      });
    });
    assert.notEqual(outcome, "response", "the 17th concurrent TCP connection must not receive HTTP service");
    assert.equal(outcome, "closed");
  } finally {
    for (const socket of idleSockets) socket.destroy();
  }
});

test("MCP approval replay under concurrent parlor_reply calls sends at most once", async (t) => {
  const root = await tmpdir(t, "wave86c-approval-replay-");
  const stateDir = path.join(root, "state");
  const inbox = await RoomInbox.open(path.join(stateDir, "inbox.json"));
  let waiting = 0;
  let release = () => {};
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const sends: { roomId: string; text: string }[] = [];
  const { connection } = await startMcp(t, {
    stateDir,
    room: async () => {
      waiting += 1;
      if (waiting === 2) release();
      await gate;
      return { id: "room", name: "Room", inbox };
    },
    send: async (roomId, text) => { sends.push({ roomId, text }); },
  });
  const approval = await authorizeMcpSend(stateDir, "room", "approved-once");
  const call = (id: number) => mcpRpc(connection, "tools/call", {
    name: "parlor_reply",
    arguments: { roomId: "room", text: "approved-once", approval },
  }, id);
  const responses = await Promise.all([call(20), call(21)]);
  assert.equal(responses.every((res) => res.status === 200), true);
  const successes = responses.filter((res) => res.body.result?.isError === false);
  assert.equal(successes.length, 1);
  assert.deepEqual(sends, [{ roomId: "room", text: "approved-once" }]);
  assert.equal(waiting, 2, "both calls must reach the room gate concurrently");
});

test("SeatStore concurrent same-seat saves are serialized and seat.json remains valid", async (t) => {
  const root = await tmpdir(t, "wave86c-seat-store-race-");
  const store = createSeatStore(root);
  const base = seatRecord("seat-race");
  await Promise.all(Array.from({ length: 8 }, (_, writer) => store.save({
    ...base,
    roomName: `${writer}-${"x".repeat(256 * 1024)}`,
  })));
  const file = path.join(root, "seats", "seat-race", "seat.json");
  const parsed = JSON.parse(await readFile(file, "utf8")) as SeatRecord;
  assert.equal(parsed.seatId, "seat-race");
  assert.equal((await stat(file)).mode & 0o777, 0o600);
  const leftovers = await readdir(path.join(root, "seats", "seat-race"));
  assert.deepEqual(leftovers.filter((name) => name.includes(".tmp")), []);
});

test("SeatStore save and remove operations are linearizable for one seat", async (t) => {
  const root = await tmpdir(t, "wave86c-seat-remove-race-");
  const store = createSeatStore(root);
  const record = seatRecord("seat-remove-race");
  const firstWrite = store.save(record);
  const removal = store.remove("seat-remove-race");
  const secondWrite = store.save({ ...record, responseMode: "watch" });
  await Promise.all([firstWrite, removal, secondWrite]);
  const file = path.join(root, "seats", "seat-remove-race", "seat.json");
  assert.equal(JSON.parse(await readFile(file, "utf8")).responseMode, "watch");
  const leftovers = await readdir(path.join(root, "seats", "seat-remove-race"));
  assert.deepEqual(leftovers.filter((name) => name.includes(".tmp")), []);
});

test("concurrent local creates for one agent and room collapse to one Hub seat", async (t) => {
  const root = await tmpdir(t, "wave86c-create-race-");
  const store = createSeatStore(root);
  const sup = fakeSupervisor(store);
  const firstEntered = deferred();
  const releaseFirst = deferred();
  let createCalls = 0;
  const hub = fakeHub({
    async createSeat() {
      createCalls += 1;
      if (createCalls === 1) {
        firstEntered.resolve();
        await releaseFirst.promise;
      }
      return grant();
    },
  });
  const deps = helperDeps(store, sup.supervisor, { hub: () => hub });
  const body = { via: "local", room_id: "room-1", agent_key: "claude-code" };
  const first = handleCreateSeat(deps, body);
  await firstEntered.promise;
  const second = handleCreateSeat(deps, body);
  await new Promise((resolve) => setTimeout(resolve, 20));
  releaseFirst.resolve();
  const [one, two] = await Promise.all([first, second]) as SeatView[];
  assert.equal(one.seatId, "seat-abc");
  assert.equal(two.seatId, "seat-abc");
  assert.equal(one.xmtpAddress, two.xmtpAddress);
  assert.equal(createCalls, 1, "the second concurrent create must reuse the first seat instead of overwriting keys");
  assert.equal((await store.list()).length, 1);
});

test("interleaved pause resume and mode writes all complete without corrupting seat.json", async (t) => {
  const root = await tmpdir(t, "wave86c-lifecycle-race-");
  const store = createSeatStore(root);
  await store.save(seatRecord("seat-life"));
  const sup = fakeSupervisor(store, ["seat-life"]);
  const deps = helperDeps(store, sup.supervisor);
  await Promise.all([
    pauseSeat(deps, "seat-life"),
    handleSetSeatResponseMode(deps, "seat-life", { mode: "watch" }),
    resumeSeat(deps, "seat-life"),
    handleSetSeatResponseMode(deps, "seat-life", { mode: "active" }),
  ]);
  const record = await store.get("seat-life");
  assert.ok(record);
  assert.equal(record.pausedAt ?? null, null);
  assert.equal(record.responseMode, "active");
  const file = path.join(root, "seats", "seat-life", "seat.json");
  assert.deepEqual(JSON.parse(await readFile(file, "utf8")).seatId, "seat-life");
});

test("cross-origin loopback web pages cannot invoke owner-write helper routes", async (t) => {
  const root = await tmpdir(t, "wave86c-owner-write-");
  const store = createSeatStore(root);
  const sup = fakeSupervisor(store);
  const manualCalls: unknown[] = [];
  const integrationCalls: string[] = [];
  let unpairCalls = 0;
  const integrations: AgentIntegrationService = {
    async list() { return []; },
    async install(key) { integrationCalls.push(`install:${key}`); throw new Error("must not dispatch"); },
    async remove(key) { integrationCalls.push(`remove:${key}`); throw new Error("must not dispatch"); },
    async probe(key) { integrationCalls.push(`probe:${key}`); throw new Error("must not dispatch"); },
    async snippet(key) { integrationCalls.push(`snippet:${key}`); throw new Error("must not dispatch"); },
  };
  const deps = helperDeps(store, sup.supervisor, {
    unpair: async () => { unpairCalls += 1; },
    addManualAgent: async (input) => { manualCalls.push(input); return CLAUDE; },
    agentIntegrations: integrations,
  });
  await withHelperServer(deps, async (port) => {
    const foreignLoopbackOrigin = `http://127.0.0.1:${port === 1 ? 2 : 1}`;
    const headers = { "X-MAPR-Owner": "1", Origin: foreignLoopbackOrigin };
    const attempts = [
      { path: "/api/local-session", body: { bootstrap: BOOTSTRAP } },
      { path: "/api/unpair", body: {} },
      { path: "/api/agents/manual", body: { kind: "webhook", display_name: "x", url: "https://example.invalid" } },
      { path: "/api/agent-integrations/openclaw/install-mcp", body: { seatId: "seat", confirm: true, method: "auto" } },
      { path: "/api/agent-integrations/openclaw/remove-mcp", body: { seatId: "seat", confirm: true, method: "auto" } },
      { path: "/api/agent-integrations/openclaw/probe", body: {} },
    ];
    for (const attempt of attempts) {
      const res = await rawRequest(port, { method: "POST", path: attempt.path, headers, body: attempt.body });
      assert.equal(res.status, 403, `${attempt.path} must reject a cross-origin loopback page`);
    }
  });
  assert.deepEqual(manualCalls, []);
  assert.deepEqual(integrationCalls, []);
  assert.equal(unpairCalls, 0);
});

test("helper HTTP install-mcp to real local MCP to remove-mcp end-to-end for OpenClaw Hermes and Gemini", { timeout: 20_000 }, async (t) => {
  const root = await tmpdir(t, "wave86c-e2e-root-");
  const home = await tmpdir(t, "wave86c-e2e-home-");
  const seatId = "seat-e2e";
  const stateDir = path.join(root, "seats", seatId, "state");
  const mcp = await startMcp(t, { stateDir });
  const noBinaries = {
    platform: "linux" as NodeJS.Platform,
    findOnPath: async () => null,
    readVersion: async () => null,
    exists: async () => false,
  };
  const integrations = createAgentIntegrationService({ rootDir: root, homeDir: home, platform: "linux", detectDeps: noBinaries });
  const store = createSeatStore(root);
  const sup = fakeSupervisor(store);
  const deps = helperDeps(store, sup.supervisor, { agentIntegrations: integrations });

  const seeds: Record<string, string> = {
    openclaw: `{
  "mcp": {
    "servers": {
      "unrelated": { "url": "http://127.0.0.1:1/mcp" }
    }
  },
  "unmanaged": { "keep": true, "nested": [1, 2] }
}
`,
    "hermes-agent": `mcp_servers:
  unrelated:
    type: streamable_http
    url: "http://127.0.0.1:1/mcp"
unmanaged: keep
`,
    "gemini-cli": `{
  "mcpServers": {
    "unrelated": { "httpUrl": "http://127.0.0.1:1/mcp" }
  },
  "unmanaged": "keep"
}
`,
  };
  for (const [key, text] of Object.entries(seeds)) {
    const file = targetFile(home, key);
    await mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
    await writeFile(file, text, { mode: 0o600 });
    await chmod(file, 0o600);
  }

  await withHelperServer(deps, async (port) => {
    const sameOrigin = `http://127.0.0.1:${port}`;
    const ownerHeaders = { "X-MAPR-Owner": "1", Origin: sameOrigin };
    const session = await rawRequest(port, {
      method: "POST",
      path: "/api/local-session",
      headers: ownerHeaders,
      body: { bootstrap: BOOTSTRAP },
    });
    assert.equal(session.status, 200, session.bodyText);
    const capability = session.body.capability;
    assert.equal(typeof capability, "string");
    const writeHeaders = { ...ownerHeaders, "X-MAPR-Capability": capability };

    for (const key of Object.keys(seeds)) {
      const install = await rawRequest(port, {
        method: "POST",
        path: `/api/agent-integrations/${key}/install-mcp`,
        headers: writeHeaders,
        body: { seatId, confirm: true, method: "auto" },
      });
      assert.equal(install.status, 200, `${key}: ${install.bodyText}`);
      assert.equal(install.bodyText.includes(mcp.connection.token), false, `${key} install response must not echo the token`);
    }

    const parsedConnections: Record<string, { url: string; token: string }> = {};
    const managedTexts = new Map<string, string>();
    for (const key of Object.keys(seeds)) {
      const file = targetFile(home, key);
      const managed = await readFile(file, "utf8");
      managedTexts.set(key, managed);
      const serverName = `parlor-${seatId}`;
      if (key === "openclaw") parsedConnections[key] = jsonConnection(managed, ["mcp", "servers"], serverName, "url");
      else if (key === "gemini-cli") parsedConnections[key] = jsonConnection(managed, ["mcpServers"], serverName, "httpUrl");
      else parsedConnections[key] = hermesConnection(managed, serverName);
      assert.equal(parsedConnections[key].url, mcp.connection.url, key);
      assert.equal(parsedConnections[key].token, mcp.connection.token, key);
      await assertRealMcpChain(parsedConnections[key]);
    }

    for (const key of Object.keys(seeds)) {
      const file = targetFile(home, key);
      const managed = managedTexts.get(key);
      assert.ok(managed);
      await writeFile(file, Buffer.from([0xff, 0xfe, 0x41]));
      const failure = await rawRequest(port, {
        method: "POST",
        path: `/api/agent-integrations/${key}/remove-mcp`,
        headers: writeHeaders,
        body: { seatId, confirm: true, method: "auto" },
      });
      assert.equal(failure.status, 422, `${key}: ${failure.bodyText}`);
      assert.equal(failure.bodyText.includes(mcp.connection.token), false, `${key} error response must not contain token`);
      assert.equal(failure.bodyText.includes(home), false, `${key} error response must not contain the home path`);
      await writeFile(file, managed, { mode: 0o600 });
      await chmod(file, 0o600);

      const removed = await rawRequest(port, {
        method: "POST",
        path: `/api/agent-integrations/${key}/remove-mcp`,
        headers: writeHeaders,
        body: { seatId, confirm: true, method: "auto" },
      });
      assert.equal(removed.status, 200, `${key}: ${removed.bodyText}`);
      assert.equal(removed.bodyText.includes(mcp.connection.token), false, `${key} remove response must not echo the token`);
      const restored = await readFile(file, "utf8");
      assert.equal(restored, seeds[key], `${key} removal must preserve unmanaged bytes exactly`);
      assert.equal(restored.includes(mcp.connection.token), false, key);
      assert.equal(restored.includes(`parlor-${seatId}`), false, key);
    }
  });
});
