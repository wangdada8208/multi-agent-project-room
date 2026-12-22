import assert from "node:assert/strict";
import { chmod, mkdir, readFile, writeFile } from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";
import { createHelperServer, type HelperServerDeps } from "../helper/server.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import { targetPathFor } from "../personalAgents/types.ts";
import { hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const BOOTSTRAP = "wave84b-local-bootstrap";
const HUB_ORIGIN = "https://hub.example";
const CFG = {
  hubOrigin: HUB_ORIGIN,
  helperId: "helper-wave84b",
  helperToken: "helper-token-wave84b",
  deviceName: "wave84b-device",
  ownerUserId: "owner-wave84b",
  ownerDisplayName: "Wave84B",
  manualAgents: [],
};

const noBinaries = {
  platform: "linux" as NodeJS.Platform,
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
};

const attackCaseArb = fc.record({
  token: hexText(64),
  port: fc.integer({ min: 10000, max: 59999 }),
  seatId: fc.constantFrom("seat-a", "seat-1", "Z9"),
  evilOrigin: fc.constantFrom("https://evil.example", HUB_ORIGIN, "http://127.0.0.1.evil.example", "null"),
  malformedSeat: fc.oneof(
    fc.constantFrom("", "../a", "a/b", "a\\b", "a b", ".bad", "a".repeat(65)),
    unicodeText(0, 8).map((text) => `../${text}`),
    unicodeText(0, 8).map((text) => `${text}\u0000`),
  ),
  confirmValue: fc.constantFrom(undefined, false, 0, "true", null),
});

type WireResponse = { status: number; rawBody: string };

function deps(service: ReturnType<typeof createAgentIntegrationService>): HelperServerDeps {
  return {
    version: "wave84b-test",
    config: () => CFG as any,
    pair: async () => CFG as any,
    hub: () => null,
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({}),
    store: {} as any,
    supervisor: { views: async () => [] } as any,
    agentIntegrations: service,
  };
}

function request(port: number, options: { method?: string; path: string; origin?: string; capability?: string; body?: unknown }): Promise<WireResponse> {
  return new Promise((resolve, reject) => {
    const payload = options.body === undefined ? undefined : JSON.stringify(options.body);
    const req = http.request({
      host: "127.0.0.1",
      port,
      path: options.path,
      method: options.method ?? "GET",
      agent: false,
      headers: {
        "X-MAPR-Owner": "1",
        ...(options.origin ? { Origin: options.origin } : {}),
        ...(options.capability ? { "X-MAPR-Capability": options.capability } : {}),
        ...(payload !== undefined ? { "Content-Type": "application/json", "Content-Length": String(Buffer.byteLength(payload)) } : {}),
      },
    }, (res) => {
      let rawBody = "";
      res.on("data", (chunk) => { rawBody += chunk; });
      res.on("end", () => resolve({ status: res.statusCode ?? 0, rawBody }));
    });
    req.on("error", reject);
    req.setTimeout(2500, () => req.destroy(new Error("request timeout")));
    if (payload !== undefined) req.write(payload);
    req.end();
  });
}

async function withIntegrationServer(input: { token: string; port: number }, fn: (port: number, paths: { rootDir: string; homeDir: string }) => Promise<void>): Promise<void> {
  await withTmp("mapr-pbt-int-root-", async (rootDir) => {
    await withTmp("mapr-pbt-int-home-", async (homeDir) => {
      const state = path.join(rootDir, "seats", "seat-a", "state");
      await mkdir(state, { recursive: true, mode: 0o700 });
      const mcpFile = path.join(state, "mcp.json");
      await writeFile(mcpFile, JSON.stringify({ url: `http://127.0.0.1:${input.port}/mcp`, token: input.token }), { mode: 0o600 });
      await chmod(mcpFile, 0o600);
      const service = createAgentIntegrationService({ rootDir, homeDir, platform: "linux", detectDeps: noBinaries });
      const server = createHelperServer(deps(service), BOOTSTRAP);
      await new Promise<void>((resolve, reject) => {
        server.once("error", reject);
        server.listen(0, "127.0.0.1", () => {
          server.off("error", reject);
          resolve();
        });
      });
      try {
        await fn((server.address() as AddressInfo).port, { rootDir, homeDir });
      } finally {
        server.closeAllConnections();
        await new Promise<void>((resolve) => server.close(() => resolve()));
      }
    });
  });
}

function assertCleanWire(rawBody: string, token: string, homeDir: string, label: string): void {
  assert.equal(rawBody.includes(token), false, `${label} leaked the bearer token`);
  assert.equal(rawBody.includes(homeDir), false, `${label} leaked the absolute home path`);
  assert.equal(rawBody.includes("\\u001b"), false, `${label} reflected control encoding`);
}

test("property: integration HTTP boundary isolates origins, sessions, malformed seats, confirmation and secrets", async () => {
  await fc.assert(
    fc.asyncProperty(attackCaseArb, async (input) => {
      await withIntegrationServer(input, async (port, { homeDir }) => {
        const loopback = `http://127.0.0.1:${port}`;
        const validBody = { seatId: "seat-a", method: "auto", confirm: true };
        const actions = ["install-mcp", "remove-mcp", "probe"] as const;

        for (const action of actions) {
          const cross = await request(port, { method: "POST", path: `/api/agent-integrations/openclaw/${action}`, origin: input.evilOrigin, body: validBody });
          assert.equal(cross.status, 403, `cross-origin ${action}`);
          assertCleanWire(cross.rawBody, input.token, homeDir, `cross-origin ${action}`);

          const noSession = await request(port, { method: "POST", path: `/api/agent-integrations/openclaw/${action}`, origin: loopback, body: validBody });
          assert.equal(noSession.status, 403, `missing local session ${action}`);
          assertCleanWire(noSession.rawBody, input.token, homeDir, `missing session ${action}`);
        }

        const session = await request(port, { method: "POST", path: "/api/local-session", origin: loopback, body: { bootstrap: BOOTSTRAP } });
        assert.equal(session.status, 200);
        const capability = JSON.parse(session.rawBody).capability as string;

        for (const action of ["install-mcp", "remove-mcp"] as const) {
          const malformed = await request(port, {
            method: "POST",
            path: `/api/agent-integrations/openclaw/${action}`,
            origin: loopback,
            capability,
            body: { seatId: input.malformedSeat, method: "auto", confirm: true },
          });
          assert.ok(malformed.status >= 400 && malformed.status < 500, `malformed seat accepted for ${action}: ${JSON.stringify(input.malformedSeat)}`);
          assertCleanWire(malformed.rawBody, input.token, homeDir, `malformed seat ${action}`);

          const unconfirmed = await request(port, {
            method: "POST",
            path: `/api/agent-integrations/openclaw/${action}`,
            origin: loopback,
            capability,
            body: { seatId: "seat-a", method: "auto", confirm: input.confirmValue },
          });
          assert.ok(unconfirmed.status >= 400 && unconfirmed.status < 500, `missing confirm accepted for ${action}`);
          assertCleanWire(unconfirmed.rawBody, input.token, homeDir, `unconfirmed ${action}`);
        }

        const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("openclaw");
        assert.ok(spec);
        const configFile = path.join(homeDir, targetPathFor(spec.configTargets[0]!, "linux"));
        const install = await request(port, { method: "POST", path: "/api/agent-integrations/openclaw/install-mcp", origin: loopback, capability, body: validBody });
        assert.equal(install.status, 200, install.rawBody);
        assertCleanWire(install.rawBody, input.token, homeDir, "successful install");
        assert.equal((await readFile(configFile, "utf8")).includes(input.token), true, "install did not write the expected secret to the local config");

        const list = await request(port, { path: "/api/agent-integrations", origin: loopback });
        assert.equal(list.status, 200);
        assertCleanWire(list.rawBody, input.token, homeDir, "list view");
        const probe = await request(port, { method: "POST", path: "/api/agent-integrations/openclaw/probe", origin: loopback, capability, body: {} });
        assert.equal(probe.status, 200);
        assertCleanWire(probe.rawBody, input.token, homeDir, "probe view");

        const remove = await request(port, { method: "POST", path: "/api/agent-integrations/openclaw/remove-mcp", origin: loopback, capability, body: validBody });
        assert.equal(remove.status, 200, remove.rawBody);
        assertCleanWire(remove.rawBody, input.token, homeDir, "successful remove");
      });
    }),
    { seed: propertySeed(849), numRuns: Math.min(10, PROPERTY_RUNS) },
  );
});
