import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";

const noBinaries = { platform: "linux" as NodeJS.Platform, findOnPath: async () => null, readVersion: async () => null, exists: async () => false };

test("property: random bearer tokens never appear in integration API payloads", async () => {
  await fc.assert(fc.asyncProperty(fc.array(fc.constantFrom(..."0123456789abcdef".split("")), { minLength: 64, maxLength: 64 }).map((chars) => chars.join("")), async (token) => {
    const root = await mkdtemp(path.join(os.tmpdir(), "parlor-prop-root-"));
    const home = await mkdtemp(path.join(os.tmpdir(), "parlor-prop-home-"));
    try {
      const state = path.join(root, "seats", "seat-p", "state");
      await mkdir(state, { recursive: true, mode: 0o700 });
      await writeFile(path.join(state, "mcp.json"), JSON.stringify({ url: "http://127.0.0.1:9999/mcp", token }), { mode: 0o600 });
      await chmod(path.join(state, "mcp.json"), 0o600);
      const service = createAgentIntegrationService({ rootDir: root, homeDir: home, platform: "linux", detectDeps: noBinaries });
      const install = await service.install("openclaw", { seatId: "seat-p", method: "auto", confirm: true });
      const remove = await service.remove("openclaw", { seatId: "seat-p", method: "auto", confirm: true });
      const payload = JSON.stringify({ install, remove, list: await service.list() });
      assert.equal(payload.includes(token), false);
      assert.equal(payload.includes(home), false);
    } finally {
      await Promise.all([rm(root, { recursive: true, force: true }), rm(home, { recursive: true, force: true })]);
    }
  }), { numRuns: 8 });
});
