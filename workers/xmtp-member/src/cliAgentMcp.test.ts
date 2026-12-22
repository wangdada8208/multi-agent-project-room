import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { runCli } from "./cli.ts";

test("agent-mcp CLI writes config but never prints token, secret material or absolute config paths", async (t) => {
  const root = await mkdtemp(path.join(os.tmpdir(), "parlor-cli-root-"));
  const home = await mkdtemp(path.join(os.tmpdir(), "parlor-cli-home-"));
  t.after(() => Promise.all([rm(root, { recursive: true, force: true }), rm(home, { recursive: true, force: true })]));
  const state = path.join(root, "seats", "seat-cli", "state");
  await mkdir(state, { recursive: true, mode: 0o700 });
  const token = "a".repeat(64);
  await writeFile(path.join(state, "mcp.json"), JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token }), { mode: 0o600 });
  await chmod(path.join(state, "mcp.json"), 0o600);
  const out: string[] = []; const err: string[] = [];
  const io = { stdout: (m: string) => out.push(m), stderr: (m: string) => err.push(m) };
  const code = await runCli(["agent-mcp", "install", "--agent", "openclaw", "--seat", "seat-cli", "--dir", root, "--home", home, "--json"], io);
  assert.equal(code, 0, err.join("\n"));
  const printed = out.join("\n") + err.join("\n");
  assert.equal(printed.includes(token), false);
  assert.equal(printed.includes(home), false);
  const config = await readFile(path.join(home, ".openclaw/openclaw.json"), "utf8");
  assert.match(config, new RegExp(token));
  const statusCode = await runCli(["agent-mcp", "status", "--dir", root, "--home", home, "--json"], io);
  assert.equal(statusCode, 0);
  assert.equal((out.join("\n") + err.join("\n")).includes(token), false);
});

test("agent-mcp snippet prints placeholders and never the real token or temp home path", async (t) => {
  const root = await mkdtemp(path.join(os.tmpdir(), "parlor-cli-root-"));
  const home = await mkdtemp(path.join(os.tmpdir(), "parlor-cli-home-"));
  t.after(() => Promise.all([rm(root, { recursive: true, force: true }), rm(home, { recursive: true, force: true })]));
  const state = path.join(root, "seats", "seat-cli", "state");
  await mkdir(state, { recursive: true, mode: 0o700 });
  const token = "b".repeat(64);
  await writeFile(path.join(state, "mcp.json"), JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token }), { mode: 0o600 });
  await chmod(path.join(state, "mcp.json"), 0o600);

  const out: string[] = []; const err: string[] = [];
  const io = { stdout: (m: string) => out.push(m), stderr: (m: string) => err.push(m) };
  const code = await runCli(["agent-mcp", "snippet", "--agent", "openclaw", "--dir", root, "--home", home, "--json"], io);
  assert.equal(code, 0, err.join("\n"));
  const printed = out.join("\n") + err.join("\n");
  assert.equal(printed.includes(token), false);
  assert.equal(printed.includes(home), false);
  const payload = JSON.parse(out.at(-1)!);
  assert.deepEqual(Object.keys(payload).sort(), ["configLabel", "displayName", "format", "instructions", "key", "snippet", "triggerMode"].sort());
  assert.equal(payload.key, "openclaw");
  assert.equal(payload.format, "json");
  assert.equal(JSON.stringify(payload).includes("<PARLOR_MCP_TOKEN>"), true);
  assert.equal(JSON.stringify(payload).includes("<PARLOR_MCP_URL>"), true);
  assert.match(payload.snippet, /"parlor-personal"/);

  const humanOut: string[] = []; const humanErr: string[] = [];
  const humanCode = await runCli(["agent-mcp", "snippet", "--agent", "devin", "--dir", root, "--home", home], { stdout: (m: string) => humanOut.push(m), stderr: (m: string) => humanErr.push(m) });
  assert.equal(humanCode, 0, humanErr.join("\n"));
  const humanPrinted = humanOut.join("\n") + humanErr.join("\n");
  assert.match(humanPrinted, /1\. 把 <PARLOR_MCP_URL>/);
  assert.match(humanPrinted, /手动远程 MCP JSON/);
  assert.equal(humanPrinted.includes(token), false);
  assert.equal(humanPrinted.includes(home), false);
});
