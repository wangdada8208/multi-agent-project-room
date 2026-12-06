import assert from "node:assert/strict";
import { chmod, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { defaultDetectDeps } from "../helper/knownAgents.ts";
import { detectOnePersonalAgent } from "./detect.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "./specs.ts";

const EXPECTED_MCP_PROBES: Record<string, readonly string[]> = {
  openclaw: ["mcp", "list"],
  "hermes-agent": ["mcp"],
  picoclaw: ["mcp", "list"],
  "gemini-cli": ["mcp"],
  "claude-code": ["mcp", "list"],
  codex: ["mcp", "list"],
  opencode: ["mcp", "list"],
};

test("official MCP probe argv is exact, bounded and token-free", () => {
  for (const [key, argv] of Object.entries(EXPECTED_MCP_PROBES)) {
    const probe = PERSONAL_AGENT_SPEC_BY_KEY.get(key)?.verificationProbe;
    assert.deepEqual(probe?.argv, argv, key);
    assert.equal(probe?.timeoutMs, 3000, key);
    assert.equal(/authorization|bearer|token/i.test(argv.join(" ")), false, key);
    assert.equal(/[a-f0-9]{64}/i.test(argv.join(" ")), false, key);
  }
});

test("personal-agent detection passes exact argv and timeout without exposing paths", async () => {
  const calls: unknown[][] = [];
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("hermes-agent")!;
  const result = await detectOnePersonalAgent(spec, {
    platform: "linux",
    findOnPath: async () => "/tmp/space dir/hermes",
    readVersion: async (bin, args, timeoutMs) => { calls.push([bin, args, timeoutMs]); return "mcp-ok"; },
    exists: async () => false,
  });
  assert.deepEqual(calls, [["/tmp/space dir/hermes", ["mcp"], 3000]]);
  assert.equal(result.probeState, "passed");
  assert.equal(JSON.stringify(result).includes("/tmp/space dir"), false);
});

test("runtime probe implementation is direct-spawn, not shell string evaluation", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-probe-contract-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const binary = path.join(dir, "probe with space");
  await writeFile(binary, "#!/bin/sh\nprintf 'probe-ok\\n'\n", { mode: 0o700 });
  await chmod(binary, 0o700);
  const deps = defaultDetectDeps(dir);
  assert.equal(await deps.readVersion(binary, ["mcp", "list"], 3000), "probe-ok");

  const source = await readFile(new URL("../helper/knownAgents.ts", import.meta.url), "utf8");
  assert.match(source, /spawn\(binaryPath, args, \{/);
  assert.match(source, /stdio: \["ignore", "pipe", "ignore"\]/);
  assert.match(source, /shell: false/);
  assert.match(source, /setTimeout\(\(\) => \{\n      killTree\(\);\n      finish\(null\);\n    \}, Math\.max\(1, timeoutMs\)\)/);
});

test("probe timeout is strict enough to terminate a hanging CLI", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-probe-timeout-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const binary = path.join(dir, "hanging-probe");
  await writeFile(binary, "#!/bin/sh\nsleep 5\nprintf 'too-late\\n'\n", { mode: 0o700 });
  await chmod(binary, 0o700);
  const deps = defaultDetectDeps(dir);
  const started = Date.now();
  const out = await deps.readVersion(binary, ["mcp"], 150);
  assert.equal(out, null);
  assert.ok(Date.now() - started < 2500, "probe must not wait for the hanging child");
});
