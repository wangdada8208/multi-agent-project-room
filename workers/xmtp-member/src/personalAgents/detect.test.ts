import assert from "node:assert/strict";
import test from "node:test";
import { detectOnePersonalAgent } from "./detect.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY, PERSONAL_AGENT_SPECS } from "./specs.ts";

function deps(overrides: Partial<Record<"findOnPath"|"readVersion"|"exists", any>> = {}) {
  return {
    platform: "linux" as NodeJS.Platform,
    findOnPath: async () => null,
    readVersion: async () => null,
    exists: async () => false,
    ...overrides,
  };
}

test("spec catalog covers required products exactly once", () => {
  const keys = PERSONAL_AGENT_SPECS.map((s) => s.key);
  assert.equal(new Set(keys).size, keys.length);
  for (const key of ["openclaw", "hermes-agent", "picoclaw", "zeroclaw", "ironclaw", "nanoclaw", "open-instinct", "letta", "pi", "claude-desktop", "cursor", "windsurf", "cline", "roo-code", "antigravity", "orca", "claude-code", "codex", "gemini-cli", "opencode", "goose", "devin"]) {
    assert.ok(keys.includes(key), key);
  }
});

test("fake binary detection uses direct lookup, bounded probe and login markers without paths", async () => {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("openclaw")!;
  const calls: string[][] = [];
  const out = await detectOnePersonalAgent(spec, deps({
    findOnPath: async (name: string) => name === "openclaw" ? "/tmp/fake/openclaw" : null,
    readVersion: async (bin: string, args: string[], timeoutMs?: number) => { calls.push([bin, ...args, String(timeoutMs)]); return "openclaw 1.0"; },
    exists: async (rel: string) => rel === ".openclaw/openclaw.json",
  }));
  assert.equal(out.detected, true);
  assert.equal(out.loginState, "likely-ready");
  assert.equal(out.probeState, "passed");
  assert.equal(out.version, undefined);
  assert.deepEqual(calls, [["/tmp/fake/openclaw", "mcp", "list", "3000"]]);
  assert.equal(JSON.stringify(out).includes("/tmp/fake"), false, "detection result must not expose absolute paths");
  assert.equal("binaryPath" in out, false);
});

test("failed version probe and absent markers are honest states", async () => {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("picoclaw")!;
  const out = await detectOnePersonalAgent(spec, deps({
    findOnPath: async () => "/tmp/fake/picoclaw",
    readVersion: async () => null,
  }));
  assert.equal(out.detected, true);
  assert.equal(out.probeState, "failed");
  assert.equal(out.loginState, "needs-login");
  const missing = await detectOnePersonalAgent(spec, deps());
  assert.equal(missing.detected, false);
  assert.equal(missing.loginState, "unknown");
});
