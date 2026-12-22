import assert from "node:assert/strict";
import { chmod, mkdir, writeFile } from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { runCli } from "../cli.ts";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";
import { createHelperServer, type HelperServerDeps } from "../helper/server.ts";
import { hexText, PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const BOOTSTRAP = "wave85b-local-bootstrap";
const CFG = {
  hubOrigin: "https://hub.example",
  helperId: "helper-wave85b",
  helperToken: "helper-token-wave85b",
  deviceName: "wave85b-device",
  ownerUserId: "owner-wave85b",
  ownerDisplayName: "Wave85B",
  manualAgents: [],
};
const noBinaries = {
  platform: "linux" as NodeJS.Platform,
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
};
const snippetCaseArb = fc.record({
  token: hexText(64),
  port: fc.integer({ min: 10000, max: 59999 }),
  agent: fc.constantFrom("openclaw", "hermes-agent", "zeroclaw", "codex", "gemini-cli", "opencode", "devin", "orca"),
  evilOrigin: fc.constantFrom("https://evil.example", "http://127.0.0.1.evil.example", "null"),
});

function deps(service: ReturnType<typeof createAgentIntegrationService>): HelperServerDeps {
  return {
    version: "wave85b-test",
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

function get(port: number, pathName: string, origin?: string): Promise<{ status: number; rawBody: string; cacheControl?: string }> {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: "127.0.0.1", port, path: pathName, method: "GET", agent: false, headers: {
      "X-MAPR-Owner": "1", ...(origin ? { Origin: origin } : {}),
    } }, (res) => {
      let rawBody = "";
      res.on("data", (chunk) => { rawBody += chunk; });
      res.on("end", () => resolve({ status: res.statusCode ?? 0, rawBody, cacheControl: res.headers["cache-control"] as string | undefined }));
    });
    req.on("error", reject);
    req.setTimeout(2500, () => req.destroy(new Error("request timeout")));
    req.end();
  });
}

test("property: seeded random tokens and home paths never appear in snippet API or CLI output", async () => {
  await fc.assert(
    fc.asyncProperty(snippetCaseArb, async (input) => {
      await withTmp("mapr-pbt-snip-root-", async (rootDir) => {
        await withTmp("mapr-pbt-snip-home-", async (homeDir) => {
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
            const helperPort = (server.address() as AddressInfo).port;
            const loopback = `http://127.0.0.1:${helperPort}`;
            const snippetUrl = `/api/agent-integrations/${input.agent}/snippet`;
            const api = await get(helperPort, snippetUrl, loopback);
            assert.equal(api.status, 200, api.rawBody);
            assert.equal(api.cacheControl, "no-store");
            const parsed = JSON.parse(api.rawBody);
            assert.deepEqual(Object.keys(parsed).sort(), ["configLabel", "displayName", "format", "instructions", "key", "snippet", "triggerMode"].sort());
            assert.equal(api.rawBody.includes(input.token), false);
            assert.equal(api.rawBody.includes(homeDir), false);
            assert.equal(api.rawBody.includes(rootDir), false);
            assert.equal(api.rawBody.includes("<PARLOR_MCP_TOKEN>"), true);
            assert.equal(api.rawBody.includes("<PARLOR_MCP_URL>"), true);

            const denied = await get(helperPort, snippetUrl, input.evilOrigin);
            assert.equal(denied.status, 403);
            assert.equal(denied.rawBody.includes(input.token), false);
            assert.equal(denied.rawBody.includes(homeDir), false);
          } finally {
            server.closeAllConnections();
            await new Promise<void>((resolve) => server.close(() => resolve()));
          }

          const out: string[] = [];
          const err: string[] = [];
          const code = await runCli(["agent-mcp", "snippet", "--agent", input.agent, "--dir", rootDir, "--home", homeDir, "--json"], {
            stdout: (message) => out.push(message),
            stderr: (message) => err.push(message),
          });
          assert.equal(code, 0, err.join("\n"));
          const printed = out.join("\n") + err.join("\n");
          assert.equal(printed.includes(input.token), false);
          assert.equal(printed.includes(homeDir), false);
          assert.equal(printed.includes(rootDir), false);
          assert.equal(printed.includes("<PARLOR_MCP_TOKEN>"), true);
          assert.equal(printed.includes("<PARLOR_MCP_URL>"), true);
        });
      });
    }),
    { seed: propertySeed(851), numRuns: Math.min(16, PROPERTY_RUNS) },
  );
});
