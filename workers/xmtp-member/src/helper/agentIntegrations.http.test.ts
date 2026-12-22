import assert from "node:assert/strict";
import http from "node:http";
import type { AddressInfo } from "node:net";
import test from "node:test";
import { createHelperServer, type HelperServerDeps } from "./server.ts";

const BOOTSTRAP = "integration-bootstrap";
const CFG = {
  hubOrigin: "https://hub.example", helperId: "helper", helperToken: "token", deviceName: "dev",
  ownerUserId: "owner", ownerDisplayName: "Owner", manualAgents: [],
};

function deps(calls: string[]): HelperServerDeps {
  return {
    version: "test", config: () => CFG as any, pair: async () => CFG as any, hub: () => null,
    agents: async () => [], rescan: async () => [], detectedAssistants: async () => [], discoverAssistants: async () => ({}),
    store: {} as any, supervisor: { views: async () => [] } as any,
    agentIntegrations: {
      list: async () => [],
      install: async (key, body) => { calls.push(`install:${key}:${JSON.stringify(body)}`); return { key, seatId: "seat", configured: true, method: "file", probeState: "unavailable", detail: "ok" }; },
      remove: async (key) => ({ key, seatId: "seat", configured: false, method: "file", probeState: "unavailable", detail: "ok" }),
      probe: async (key) => ({ key, detected: false, probeState: "unavailable", detail: "ok" }),
      snippet: async (key) => ({ key, displayName: "OpenClaw", format: "json", configLabel: "OpenClaw MCP 配置", snippet: "{\n  \"mcp\": {}\n}\n", instructions: "把 <PARLOR_MCP_TOKEN> 放进请求头", triggerMode: "persistent-mcp-client" }),
    },
  };
}
async function request(port: number, options: { method?: string; path: string; origin?: string; capability?: string; body?: unknown }) {
  return new Promise<{ status: number; body: any; headers: http.IncomingHttpHeaders }>((resolve, reject) => {
    const req = http.request({ host: "127.0.0.1", port, path: options.path, method: options.method ?? "GET", agent: false, headers: {
      "X-MAPR-Owner": "1", ...(options.origin ? { Origin: options.origin } : {}), ...(options.capability ? { "X-MAPR-Capability": options.capability } : {}), ...(options.body ? { "Content-Type": "application/json" } : {}),
    } }, (res) => {
      let data = ""; res.on("data", (c) => data += c); res.on("end", () => resolve({ status: res.statusCode ?? 0, body: data ? JSON.parse(data) : null, headers: res.headers }));
    });
    req.on("error", reject);
    if (options.body) {
      const payload = JSON.stringify(options.body);
      req.setHeader("Content-Length", String(Buffer.byteLength(payload)));
      req.write(payload);
    }
    req.end();
  });
}
async function withServer(fn: (port: number, calls: string[]) => Promise<void>) {
  const calls: string[] = [];
  const server = createHelperServer(deps(calls), BOOTSTRAP);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try { await fn((server.address() as AddressInfo).port, calls); }
  finally { await new Promise<void>((resolve) => server.close(() => resolve())); }
}

test("cross-origin website cannot install or remove personal-agent MCP config", async () => {
  await withServer(async (port, calls) => {
    for (const action of ["install-mcp", "remove-mcp", "probe"]) {
      const res = await request(port, { method: "POST", path: `/api/agent-integrations/openclaw/${action}`, origin: "https://hub.example", body: { seatId: "seat", confirm: true } });
      assert.equal(res.status, 403, action);
    }
    assert.deepEqual(calls, []);
  });
});

test("loopback owner-write still requires local-session capability before dispatch", async () => {
  await withServer(async (port, calls) => {
    const origin = `http://127.0.0.1:${port}`;
    const denied = await request(port, { method: "POST", path: "/api/agent-integrations/openclaw/install-mcp", origin, body: { seatId: "seat", confirm: true, method: "auto" } });
    assert.equal(denied.status, 403);
    assert.equal(denied.body.reason, "local_session_required");
    const session = await request(port, { method: "POST", path: "/api/local-session", origin, body: { bootstrap: BOOTSTRAP } });
    assert.equal(session.status, 200);
    const ok = await request(port, { method: "POST", path: "/api/agent-integrations/openclaw/install-mcp", origin, capability: session.body.capability, body: { seatId: "seat", confirm: true, method: "auto" } });
    assert.equal(ok.status, 200);
    assert.equal(calls.length, 1);
    assert.equal(JSON.stringify(ok.body).includes("token"), false);
  });
});

test("snippet endpoint is owner-read, private, redacted and rejects foreign browser origins", async () => {
  await withServer(async (port) => {
    const origin = `http://127.0.0.1:${port}`;
    const ok = await request(port, { path: "/api/agent-integrations/openclaw/snippet", origin });
    assert.equal(ok.status, 200);
    assert.deepEqual(Object.keys(ok.body).sort(), ["configLabel", "displayName", "format", "instructions", "key", "snippet", "triggerMode"].sort());
    assert.equal(/[a-f0-9]{64}/i.test(JSON.stringify(ok.body)), false);
    assert.equal(JSON.stringify(ok.body).includes("<PARLOR_MCP_TOKEN>"), true);
    assert.equal(ok.headers["cache-control"], "no-store");
    const evil = await request(port, { path: "/api/agent-integrations/openclaw/snippet", origin: "https://evil.example" });
    assert.equal(evil.status, 403);
  });
});

test("snippet endpoint does not require write session capability", async () => {
  await withServer(async (port) => {
    const res = await request(port, { path: "/api/agent-integrations/openclaw/snippet" });
    assert.equal(res.status, 200);
  });
});
