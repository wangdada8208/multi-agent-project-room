import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { appendDiagnosticEvent, redactSensitiveText } from "./diagnostics.ts";

test("redactSensitiveText removes common tokens, private keys, environment values, and home paths", () => {
  const env = {
    HOME: "/home/alice",
    OPENAI_API_KEY: "sk-live-abcdef123456",
    XMTP_WALLET_KEY: "0x" + "ab".repeat(32),
  };
  const input = [
    "Bearer abcdef123456789",
    "sk-live-abcdef123456",
    "eyJaaa.bbb.ccc",
    env.XMTP_WALLET_KEY,
    "HUB_TOKEN=secret-value",
    "/home/alice/.mapr/seats",
  ].join(" ");
  const out = redactSensitiveText(input, env);
  for (const forbidden of ["abcdef123456789", "sk-live-abcdef123456", "eyJaaa.bbb.ccc", env.XMTP_WALLET_KEY!, "secret-value", "/home/alice/.mapr"]) {
    assert.equal(out.includes(forbidden), false, `${forbidden} leaked in ${out}`);
  }
});

test("diagnostic log is private jsonl and never keeps a sensitive sentinel", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-diag-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "diag.jsonl");
  const sentinel = "SECRET_SENTINEL_STDERR_99182";
  await appendDiagnosticEvent(file, {
    source: "cli-engine",
    event: "cli_exited",
    occurredAt: new Date().toISOString(),
    outputTail: `stderr ${sentinel} Bearer abcdef123456`,
    detail: { token: "raw-token", nested: { text: sentinel } },
  }, { HOME: dir, SECRET_TOKEN: sentinel });
  const text = await readFile(file, "utf8");
  assert.equal(text.includes(sentinel), false);
  assert.equal(text.includes("raw-token"), false);
  assert.equal((await stat(file)).mode & 0o777, 0o600);
  const parsed = JSON.parse(text.trim());
  assert.equal(parsed.source, "cli-engine");
});
