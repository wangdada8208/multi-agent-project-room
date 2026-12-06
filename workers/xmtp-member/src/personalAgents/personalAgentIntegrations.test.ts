import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test, { type TestContext } from "node:test";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { memberAccess } from "../capabilities.ts";
import { startLocalMcp } from "../mcp.ts";
import { RoomInbox } from "../roomInbox.ts";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "./specs.ts";
import { targetPathFor } from "./types.ts";

const noBinaries = {
  platform: "linux" as NodeJS.Platform,
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
};

async function fixture(t: TestContext) {
  const root = await mkdtemp(path.join(os.tmpdir(), "parlor-int-root-"));
  const home = await mkdtemp(path.join(os.tmpdir(), "parlor-int-home-"));
  t.after(() => Promise.all([rm(root, { recursive: true, force: true }), rm(home, { recursive: true, force: true })]));
  const seatId = "seat-a";
  const stateDir = path.join(root, "seats", seatId, "state");
  const inbox = await RoomInbox.open(path.join(stateDir, "inbox.json"));
  const serviceMcp = await startLocalMcp({
    ...memberAccess("mcp"),
    stateDir,
    connected: () => true,
    room: async () => ({ id: "room", name: "Room", inbox }),
    send: async () => {},
    audit: () => {},
  });
  t.after(() => serviceMcp.stop());
  const conn = JSON.parse(await readFile(path.join(stateDir, "mcp.json"), "utf8"));
  const service = createAgentIntegrationService({ rootDir: root, homeDir: home, platform: "linux", detectDeps: noBinaries });
  return { root, home, seatId, conn, service };
}

function targetFile(home: string, key: string): string {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get(key)!;
  return path.join(home, targetPathFor(spec.configTargets[0]!, "linux"));
}

test("eight required products complete install/remove round-trip in temp HOME", async (t) => {
  const f = await fixture(t);
  const keys = ["openclaw", "hermes-agent", "picoclaw", "zeroclaw", "gemini-cli", "opencode", "goose", "claude-desktop"];
  for (const key of keys) {
    const result = await f.service.install(key, { seatId: f.seatId, method: "auto", confirm: true });
    assert.equal(result.configured, true, key);
    const file = targetFile(f.home, key);
    const text = await readFile(file, "utf8");
    assert.match(text, new RegExp(f.conn.url.replace(/[/.]/g, "\\$&")), key);
    assert.match(text, new RegExp(f.conn.token), key);
    assert.equal((await stat(file)).mode & 0o777, 0o600, key);
    const removed = await f.service.remove(key, { seatId: f.seatId, method: "auto", confirm: true });
    assert.equal(removed.configured, false, key);
    const after = await readFile(file, "utf8");
    assert.doesNotMatch(after, new RegExp(f.conn.token), key);
    assert.doesNotMatch(after, /parlor-seat-a/, key);
  }
});

test("real MCP client can initialize and list tools using the exact local connection written to configs", async (t) => {
  const f = await fixture(t);
  await f.service.install("openclaw", { seatId: f.seatId, method: "auto", confirm: true });
  const client = new Client({ name: "wave83b-test", version: "0.0.1" });
  await client.connect(new StreamableHTTPClientTransport(new URL(f.conn.url), {
    requestInit: { headers: { Authorization: `Bearer ${f.conn.token}` } },
  }));
  t.after(() => client.close());
  const tools = await client.listTools();
  assert.ok(tools.tools.some((tool) => tool.name === "parlor_status"));
});

test("repeat install is idempotent and removal of one seat preserves another seat", async (t) => {
  const f = await fixture(t);
  const key = "openclaw";
  await f.service.install(key, { seatId: f.seatId, method: "auto", confirm: true });
  await f.service.install(key, { seatId: f.seatId, method: "auto", confirm: true });
  const file = targetFile(f.home, key);
  const once = await readFile(file, "utf8");
  assert.equal((once.match(/parlor-seat-a/g) ?? []).length, 1);
  const otherState = path.join(f.root, "seats", "seat-b", "state");
  const inbox = await RoomInbox.open(path.join(otherState, "inbox.json"));
  const mcpB = await startLocalMcp({ ...memberAccess("mcp"), stateDir: otherState, connected: () => true, room: async () => ({ id: "room", name: "Room", inbox }), send: async () => {}, audit: () => {} });
  t.after(() => mcpB.stop());
  await f.service.install(key, { seatId: "seat-b", method: "auto", confirm: true });
  await f.service.remove(key, { seatId: "seat-a", method: "auto", confirm: true });
  const text = await readFile(file, "utf8");
  assert.doesNotMatch(text, /parlor-seat-a/);
  assert.match(text, /parlor-seat-b/);
});

test("API payloads and errors never contain token or absolute config path", async (t) => {
  const f = await fixture(t);
  const install = await f.service.install("openclaw", { seatId: f.seatId, method: "auto", confirm: true });
  const list = await f.service.list();
  const serialized = JSON.stringify({ install, list });
  assert.equal(serialized.includes(f.conn.token), false);
  assert.equal(serialized.includes(f.home), false);
  assert.equal(serialized.includes("mcpServers"), false);
  await assert.rejects(f.service.install("openclaw", { seatId: f.seatId, method: "auto" }), /confirmation_required/);
});

test("service snippets expose exact redacted contract for file-first and copy-only agents", async (t) => {
  const f = await fixture(t);
  for (const key of ["openclaw", "hermes-agent", "zeroclaw", "devin"]) {
    const snippet = await f.service.snippet(key);
    assert.deepEqual(Object.keys(snippet).sort(), ["configLabel", "displayName", "format", "instructions", "key", "snippet", "triggerMode"].sort(), key);
    assert.equal(snippet.key, key);
    assert.equal(JSON.stringify(snippet).includes(f.conn.token), false, key);
    assert.equal(JSON.stringify(snippet).includes(f.home), false, key);
    assert.equal(JSON.stringify(snippet).includes("<PARLOR_MCP_TOKEN>"), true, key);
    assert.equal(JSON.stringify(snippet).includes("<PARLOR_MCP_URL>"), true, key);
    assert.equal(typeof snippet.instructions, "string", key);
    assert.ok(snippet.instructions.length > 20, key);
  }
  assert.equal((await f.service.snippet("devin")).format, "copy-only");
  assert.equal((await f.service.snippet("openclaw")).format, "json");
  await assert.rejects(f.service.snippet("not-a-real-agent"), /agent_not_found/);
});
