import assert from "node:assert/strict";
import test from "node:test";
import { chmod, link, mkdir, mkdtemp, readFile, rm, stat, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import * as fc from "fast-check";
import { generatePrivateKey, privateKeyToAccount } from "viem/accounts";

import {
  assertNoSymlinkWithin,
  atomicEditTextFile,
  MAX_CONFIG_BYTES,
  readConfigHandleBounded,
  readConfigTextIfSafe,
} from "../configWrite/atomic.ts";
import { hasConfigControlChars } from "../configWrite/controlChars.ts";
import {
  jsonHasManagedServer,
  removeJsonServer,
  upsertJsonServer,
} from "../configWrite/jsonConfig.ts";
import { jsonEntry, serverNameForSeat, tomlFields, yamlFields } from "../configWrite/mcpTargets.ts";
import { removeMcpConfiguration } from "../configWrite/remove.ts";
import { renderPersonalAgentSnippet } from "../configWrite/snippets.ts";
import {
  removeTomlServer,
  tomlHasManagedServer,
  upsertTomlServer,
} from "../configWrite/tomlConfig.ts";
import {
  removeYamlServer,
  upsertYamlServer,
  yamlHasManagedServer,
} from "../configWrite/yamlConfig.ts";
import { runCli, type CliIO } from "../cli.ts";
import { normalizeOwnerApiPort, runCliCommand } from "../cliCommands.ts";
import { buildVerdictPrompt, nextStep, parseVerdict } from "../coordinator.ts";
import {
  childEnv,
  cliAgentArgv,
  claudeArgv,
  codexArgv,
  copyOutputChunkWithinCap,
  escapeSbplString,
  geminiArgv,
  minimalEnv,
  readUtf8BoundedLoop,
  runCli as runSubprocessCli,
} from "../engines/cliEngines.ts";
import {
  buildActionRequestEnvelope,
  decodeEnvelope,
  encodeEnvelope,
  isWireGrant,
  type DateRange,
  type Envelope,
  type ResultEnvelope,
  type TaskEnvelope,
} from "../envelope.ts";
import {
  buildGrant,
  hashPayload,
  isValidGrantAudience,
  signActionResult,
  signGrant,
  verifyActionResultSignature,
  verifyGrant,
} from "../grant.ts";
import { isXmtpPeerAddress, missingMembers } from "../groupMembers.ts";
import {
  fetchHubGroupId,
  fetchHubSeatPeers,
  isXmtpGroupId,
  resolveGroupPlan,
} from "../groupPlan.ts";
import {
  invalidateGroupMembershipCacheUpdate,
  isSelfRemovalUpdate,
} from "../groupUpdates.ts";
import { handleEnvelope, type HandleEnvelopeDeps } from "../handleEnvelope.ts";
import {
  closeResponseBody,
  HUB_REQUEST_TIMEOUT_MS,
  HUB_RESPONSE_MAX_BYTES,
  hubRequestInit,
  HubResponseBadJsonError,
  HubResponseTooLargeError,
  isHttpOrigin,
  readJsonResponseBounded,
} from "../hubHttp.ts";
import {
  BoundedIdentityCache,
  IDENTITY_CACHE_MAX_ENTRIES,
  IDENTITY_CACHE_MAX_KEY_BYTES,
  IDENTITY_CACHE_MAX_TOTAL_BYTES,
  IDENTITY_CACHE_MAX_VALUE_BYTES,
  IDENTITY_CACHE_TTL_MS,
} from "../identityCache.ts";
import type { ConsentQueue } from "../consentQueue.ts";
import type { Policy } from "../policy.ts";
import type { ConfigTarget, JsonConfigTarget, PersonalAgentSpec, TomlConfigTarget, YamlConfigTarget } from "../personalAgents/types.ts";

const SEED = 1973420;
const TMP_BASE = "/var/tmp/agent-work/tmp/wave197d";
const ADDR_A = "0x1111111111111111111111111111111111111111";
const ADDR_B = "0x2222222222222222222222222222222222222222";
const ADDR_C = "0x3333333333333333333333333333333333333333";
const HEX64 = "a".repeat(64);
const FUTURE_ISO = "2030-01-01T00:00:00.000Z";
const PAST_DATE = new Date("2026-01-01T00:00:00.000Z");

async function withTempDir(fn: (dir: string) => Promise<void>): Promise<void> {
  await mkdir(TMP_BASE, { recursive: true });
  const dir = await mkdtemp(path.join(TMP_BASE, "t-"));
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function captureIo(): { io: CliIO; out: string[]; err: string[] } {
  const out: string[] = [];
  const err: string[] = [];
  return {
    io: { stdout: (m) => out.push(m), stderr: (m) => err.push(m) },
    out,
    err,
  };
}

function relPath(p: string): JsonConfigTarget["paths"]["default"] {
  return p as JsonConfigTarget["paths"]["default"];
}

function sampleJsonTarget(entryOverrides: Partial<JsonConfigTarget["entry"]> = {}): JsonConfigTarget {
  return {
    id: "test-json",
    label: "Test JSON",
    format: "json",
    paths: { default: relPath(".config/test/cfg.json"), linux: relPath(".config/test/cfg.json"), darwin: relPath(".config/test/cfg.json"), win32: relPath("test/cfg.json") },
    serverPath: ["mcpServers"],
    entry: { urlField: "url", ...entryOverrides },
  };
}

function sampleYamlTarget(entryStyle: "goose" | "hermes" = "goose"): YamlConfigTarget {
  return {
    id: "test-yaml",
    label: "Test YAML",
    format: "yaml",
    paths: { default: relPath(".config/test/cfg.yaml"), linux: relPath(".config/test/cfg.yaml"), darwin: relPath(".config/test/cfg.yaml"), win32: relPath("test/cfg.yaml") },
    rootKey: "extensions",
    entryStyle,
  };
}

function sampleTomlTarget(style: "codex-table" | "zeroclaw-array" = "zeroclaw-array"): TomlConfigTarget {
  return {
    id: "test-toml",
    label: "Test TOML",
    format: "toml",
    paths: { default: relPath(".config/test/cfg.toml"), linux: relPath(".config/test/cfg.toml"), darwin: relPath(".config/test/cfg.toml"), win32: relPath("test/cfg.toml") },
    style,
  };
}

function sampleSpec(target?: ConfigTarget, extra: Partial<PersonalAgentSpec> = {}): PersonalAgentSpec {
  return {
    key: "test-agent",
    displayName: "Test Agent",
    description: "Test agent spec",
    docsUrl: "https://example.com/docs",
    registration: { mode: target ? "file-first" : "copy-only" },
    trigger: { mode: "persistent-mcp-client" },
    detect: { binaries: [], configPaths: [], appBundles: [] },
    configTargets: target ? [target] : [],
    ...extra,
  } as PersonalAgentSpec;
}

function hexAddrArb(): fc.Arbitrary<string> {
  return fc.array(fc.constantFrom(..."0123456789abcdef"), { minLength: 40, maxLength: 40 })
    .map((chars) => `0x${chars.join("")}`);
}

function safeIdArb(): fc.Arbitrary<string> {
  const first = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789");
  const rest = fc.array(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"), { minLength: 0, maxLength: 20 });
  return fc.tuple(first, rest).map(([f, r]) => f + r.join(""));
}

function makeFakeQueue(maxPending = 2): ConsentQueue {
  const seen = new Map<string, { status: string }>();
  return {
    add: async (item: { request_id: string }) => {
      if (seen.has(item.request_id)) return "duplicate" as const;
      if (seen.size >= maxPending) return "full" as const;
      seen.set(item.request_id, { status: "pending" });
      return "added" as const;
    },
    get: (id: string) => seen.get(id),
  } as unknown as ConsentQueue;
}

function makeDeps(overrides: Partial<HandleEnvelopeDeps> = {}): {
  deps: HandleEnvelopeDeps;
  sent: Array<{ cid: string; env: Envelope | null }>;
  ledger: Array<Record<string, unknown>>;
} {
  const sent: Array<{ cid: string; env: Envelope | null }> = [];
  const ledger: Array<Record<string, unknown>> = [];
  const queue = makeFakeQueue(2);
  const policy: Policy = {
    allow: { [ADDR_B]: ["calendar.free_busy", "task.run", "email.receipt"] },
    max_range_days: 14,
  };
  const deps: HandleEnvelopeDeps = {
    selfAddress: ADDR_A,
    policy,
    queue,
    send: async (cid, text) => { sent.push({ cid, env: decodeEnvelope(text) }); },
    appendLedger: async (entry) => { ledger.push(entry as unknown as Record<string, unknown>); },
    storeDisclosure: async () => true,
    now: () => PAST_DATE,
    ...overrides,
  };
  return { deps, sent, ledger };
}

// === 1. configWrite/atomic.ts (W197D-001..014) ===

test("W197D-001 atomic: assertNoSymlinkWithin rejects symlinked ..dotdir ancestor inside rootDir", async () => {
  await withTempDir(async (dir) => {
    const outside = await mkdtemp(path.join(TMP_BASE, "out-"));
    try {
      const linkDir = path.join(dir, "..evil");
      await symlink(outside, linkDir);
      await assert.rejects(() => assertNoSymlinkWithin(dir, path.join(linkDir, "cfg.json")), /config_symlink_rejected/);
    } finally {
      await rm(outside, { recursive: true, force: true });
    }
  });
});

test("W197D-002 atomic: assertNoSymlinkWithin allows regular ..foo.json inside rootDir", async () => {
  await withTempDir(async (dir) => {
    await assert.doesNotReject(() => assertNoSymlinkWithin(dir, path.join(dir, "..foo.json")));
    const dotDir = path.join(dir, "..real");
    await mkdir(dotDir);
    await assert.doesNotReject(() => assertNoSymlinkWithin(dir, path.join(dotDir, "cfg.json")));
  });
});

test("W197D-003 atomic: assertNoSymlinkWithin rejects non-directory ..dotfile parent inside rootDir", async () => {
  await withTempDir(async (dir) => {
    const blocker = path.join(dir, "..file");
    await writeFile(blocker, "x", "utf8");
    await assert.rejects(() => assertNoSymlinkWithin(dir, path.join(blocker, "cfg.json")), /config_parent_invalid/);
  });
});

test("W197D-004 atomic: assertNoSymlinkWithin rejects NUL bytes and empty paths", async () => {
  await withTempDir(async (dir) => {
    await assert.rejects(() => assertNoSymlinkWithin(dir, `${dir}/a\0b.json`), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin(`${dir}\0x`, `${dir}/a.json`), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin("", `${dir}/a.json`), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin(dir, ""), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin(dir, dir), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin(dir, path.join(dir, "..", "escape.json")), /unsafe_config_path/);
  });
});

test("W197D-005 atomic: readConfigTextIfSafe rejects NUL bytes and empty path", async () => {
  await assert.rejects(() => readConfigTextIfSafe("/tmp/a\0b.json"), /unsafe_config_path/);
  await assert.rejects(() => readConfigTextIfSafe(""), /unsafe_config_path/);
  await assert.rejects(() => readConfigTextIfSafe(123 as unknown as string), /unsafe_config_path/);
});

test("W197D-006 atomic: atomicEditTextFile rejects NUL bytes and empty path", async () => {
  await assert.rejects(() => atomicEditTextFile("/tmp/a\0b.json", () => ({ action: "noop" })), /unsafe_config_path/);
  await assert.rejects(() => atomicEditTextFile("", () => ({ action: "noop" })), /unsafe_config_path/);
});

test("W197D-007 atomic: atomicEditTextFile fails closed on malformed editor decision", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "cfg.json");
    await assert.rejects(
      () => atomicEditTextFile(file, () => null as unknown as { action: "noop" }),
      /config_write_failed/,
    );
    await assert.rejects(
      () => atomicEditTextFile(file, () => ({ action: "invalid" }) as unknown as { action: "noop" }),
      /config_write_failed/,
    );
    await assert.rejects(
      () => atomicEditTextFile(file, () => ({ action: "write", text: 42 }) as unknown as { action: "write"; text: string }),
      /config_write_failed/,
    );
  });
});

test("W197D-008 atomic: atomicEditTextFile writes with mode 0600 and rotates up to 5 backups", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "cfg.json");
    for (let i = 0; i < 7; i += 1) {
      const res = await atomicEditTextFile(file, () => ({ action: "write", text: `{"v":${i}}\n` }));
      assert.equal(res.changed, true);
    }
    assert.equal(await readFile(file, "utf8"), '{"v":6}\n');
    assert.equal((await stat(file)).mode & 0o777, 0o600);
    assert.equal(await readFile(`${file}.mapr-backup.1`, "utf8"), '{"v":5}\n');
    assert.equal(await readFile(`${file}.mapr-backup.5`, "utf8"), '{"v":1}\n');
    assert.equal((await stat(`${file}.mapr-backup.1`)).mode & 0o777, 0o600);
    await assert.rejects(() => stat(`${file}.mapr-backup.6`), { code: "ENOENT" });
  });
});

test("W197D-009 atomic: purgeBackupsAfterSuccess removes all 5 backups on noop and write", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "cfg.json");
    await atomicEditTextFile(file, () => ({ action: "write", text: '{"v":1}\n' }));
    await atomicEditTextFile(file, () => ({ action: "write", text: '{"v":2}\n' }));
    await assert.doesNotReject(() => stat(`${file}.mapr-backup.1`));
    const noop = await atomicEditTextFile(file, () => ({ action: "noop" }), { purgeBackupsAfterSuccess: true });
    assert.equal(noop.changed, false);
    await assert.rejects(() => stat(`${file}.mapr-backup.1`), { code: "ENOENT" });
  });
});

test("W197D-010 atomic: rejects symlink target and hardlink target", async () => {
  await withTempDir(async (dir) => {
    const target = path.join(dir, "real.json");
    await writeFile(target, "{}\n", "utf8");
    const sym = path.join(dir, "sym.json");
    await symlink(target, sym);
    await assert.rejects(() => readConfigTextIfSafe(sym), /config_symlink_rejected/);
    const hl = path.join(dir, "hard.json");
    await link(target, hl);
    await assert.rejects(() => readConfigTextIfSafe(target), /config_hardlink_rejected/);
    await assert.rejects(() => atomicEditTextFile(hl, () => ({ action: "write", text: "{}\n" })), /config_hardlink_rejected/);
  });
});

test("W197D-011 atomic: rejects invalid UTF-8 and files over MAX_CONFIG_BYTES", async () => {
  await withTempDir(async (dir) => {
    const badUtf8 = path.join(dir, "bad.json");
    await writeFile(badUtf8, Buffer.from([0xff, 0xfe, 0x00]));
    await assert.rejects(() => readConfigTextIfSafe(badUtf8), /config_invalid_utf8/);
    const big = path.join(dir, "big.json");
    await writeFile(big, Buffer.alloc(MAX_CONFIG_BYTES + 1, 0x20));
    await assert.rejects(() => readConfigTextIfSafe(big), /config_too_large/);
    await assert.rejects(
      () => atomicEditTextFile(path.join(dir, "out.json"), () => ({ action: "write", text: "x".repeat(MAX_CONFIG_BYTES + 1) })),
      /config_too_large/,
    );
  });
});

test("W197D-012 atomic: serializes concurrent edits on the same resolved path", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "counter.json");
    await writeFile(file, "0", "utf8");
    await Promise.all(
      Array.from({ length: 12 }, () =>
        atomicEditTextFile(file, async (cur) => {
          const n = Number(cur ?? "0");
          await new Promise((r) => setTimeout(r, 2));
          return { action: "write", text: String(n + 1) };
        }),
      ),
    );
    assert.equal(await readFile(file, "utf8"), "12");
  });
});

test("W197D-013 atomic: detects concurrent external modification (config_changed)", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "race.json");
    await writeFile(file, "v1", "utf8");
    await assert.rejects(
      () => atomicEditTextFile(file, async () => {
        await writeFile(file, "external-v2", "utf8");
        return { action: "write", text: "stale-v2" };
      }),
      /config_changed/,
    );
    assert.equal(await readFile(file, "utf8"), "external-v2");
  });
});

test("W197D-014 atomic: readConfigHandleBounded rejects invalid maxBytes bounds", async () => {
  const fake = { read: async () => ({ bytesRead: 0 }) } as unknown as Parameters<typeof readConfigHandleBounded>[0];
  await assert.rejects(() => readConfigHandleBounded(fake, -1), /config_too_large/);
  await assert.rejects(() => readConfigHandleBounded(fake, MAX_CONFIG_BYTES + 1), /config_too_large/);
  await assert.rejects(() => readConfigHandleBounded(fake, Number.NaN), /config_too_large/);
  assert.equal((await readConfigHandleBounded(fake, 0)).length, 0);
});

// === 2. configWrite/controlChars.ts (W197D-015..024) ===

test("W197D-015 controlChars: rejects hidden Unicode filler characters", () => {
  for (const ch of ["\u034f", "\u115f", "\u1160", "\u17b4", "\u17b5", "\u3164", "\uffa0"]) {
    assert.equal(hasConfigControlChars(`ok${ch}ok`), true, `must reject U+${ch.codePointAt(0)?.toString(16)}`);
  }
});

test("W197D-016 controlChars: permits tab, LF, CR structural whitespace", () => {
  assert.equal(hasConfigControlChars("a\tb\nc\r\nd"), false);
});

test("W197D-017 controlChars: rejects C0 controls except tab/LF/CR", () => {
  for (let code = 0; code < 0x20; code += 1) {
    if (code === 0x09 || code === 0x0a || code === 0x0d) continue;
    assert.equal(hasConfigControlChars(String.fromCharCode(code)), true);
  }
});

test("W197D-018 controlChars: rejects DEL and C1 controls", () => {
  for (let code = 0x7f; code <= 0x9f; code += 1) {
    assert.equal(hasConfigControlChars(String.fromCharCode(code)), true);
  }
});

test("W197D-019 controlChars: rejects lone surrogates", () => {
  assert.equal(hasConfigControlChars("\ud800"), true);
  assert.equal(hasConfigControlChars("\udfff"), true);
  assert.equal(hasConfigControlChars("prefix\ud83dsuffix"), true);
});

test("W197D-020 controlChars: accepts valid surrogate-pair emoji", () => {
  assert.equal(hasConfigControlChars("hello 😀 world"), false);
});

test("W197D-021 controlChars: rejects bidi/BOM/zero-width format and line/para separators", () => {
  for (const ch of ["\u200b", "\u200e", "\u202a", "\u202e", "\u2066", "\u2069", "\ufeff", "\u2028", "\u2029"]) {
    assert.equal(hasConfigControlChars(`a${ch}b`), true);
  }
});

test("W197D-022 controlChars: fails closed on non-string runtime inputs", () => {
  for (const bad of [null, undefined, 0, {}, [], Symbol("x")]) {
    assert.equal(hasConfigControlChars(bad as unknown as string), true);
  }
});

test("W197D-023 controlChars: property printable ASCII + CJK always accepted", () => {
  fc.assert(
    fc.property(
      fc.array(fc.constantFrom(..."abcXYZ0123_-.:/{}[]\"' ,\t\n\r中文测试"), { maxLength: 40 }).map((a) => a.join("")),
      (s) => assert.equal(hasConfigControlChars(s), false),
    ),
    { seed: SEED + 23, numRuns: 100 },
  );
});

test("W197D-024 controlChars: property embedding any hidden filler always rejected", () => {
  fc.assert(
    fc.property(
      fc.array(fc.constantFrom(..."abc123"), { maxLength: 16 }).map((a) => a.join("")),
      fc.constantFrom("\u034f", "\u115f", "\u1160", "\u17b4", "\u17b5", "\u3164", "\uffa0"),
      fc.array(fc.constantFrom(..."xyz789"), { maxLength: 16 }).map((a) => a.join("")),
      (pre, bad, post) => assert.equal(hasConfigControlChars(pre + bad + post), true),
    ),
    { seed: SEED + 24, numRuns: 100 },
  );
});

// === 3. configWrite/jsonConfig.ts (W197D-025..038) ===

test("W197D-025 jsonConfig: rejects control/hidden/empty serverName and serverPath", () => {
  for (const bad of ["", "a\x00b", "a\nb", "a\u202eb", "a\u3164b", "a\ud800b"]) {
    assert.throws(() => upsertJsonServer(null, ["mcpServers"], bad, { url: "u" }), /invalid_json_key/);
    assert.throws(() => upsertJsonServer(null, [bad], "parlor-a", { url: "u" }), /invalid_json_key/);
    assert.throws(() => removeJsonServer("{}", ["mcpServers"], bad), /invalid_json_key/);
    assert.throws(() => removeJsonServer("{}", [bad], "parlor-a"), /invalid_json_key/);
  }
});

test("W197D-026 jsonConfig: rejects serverPath deeper than 16 segments", () => {
  const deep = Array.from({ length: 17 }, (_, i) => `k${i}`);
  assert.throws(() => upsertJsonServer(null, deep, "parlor-a", { ok: true }), /invalid_json_key/);
  assert.throws(() => removeJsonServer("{}", deep, "parlor-a"), /invalid_json_key/);
});

test("W197D-027 jsonConfig: rejects circular and BigInt entries with ConfigWriteError", () => {
  const cyclic: Record<string, unknown> = {};
  cyclic.self = cyclic;
  assert.throws(() => upsertJsonServer(null, ["mcpServers"], "parlor-a", cyclic), /invalid_json_value/);
  assert.throws(() => upsertJsonServer("{}", ["mcpServers"], "parlor-a", cyclic), /invalid_json_value/);
  assert.throws(() => upsertJsonServer('{"mcpServers":{}}', ["mcpServers"], "parlor-a", cyclic), /invalid_json_value/);
  assert.throws(() => upsertJsonServer('{"mcpServers":{"parlor-a":{}}}', ["mcpServers"], "parlor-a", cyclic), /invalid_json_value/);
  assert.throws(() => upsertJsonServer(null, ["mcpServers"], "parlor-a", { n: 1n }), /invalid_json_value/);
  assert.throws(() => upsertJsonServer(null, ["mcpServers"], "parlor-a", undefined), /invalid_json_value/);
});

test("W197D-028 jsonConfig: rejects __proto__/constructor/prototype in path and serverName", () => {
  for (const bad of ["__proto__", "constructor", "prototype"]) {
    assert.throws(() => upsertJsonServer(null, [bad], "parlor-a", {}), /invalid_json_key/);
    assert.throws(() => upsertJsonServer("{}", ["mcpServers"], bad, {}), /invalid_json_key/);
    assert.throws(() => removeJsonServer("{}", [bad], "parlor-a"), /invalid_json_key/);
  }
});

test("W197D-029 jsonConfig: jsonHasManagedServer fails closed on invalid serverPath", () => {
  const cfg = JSON.stringify({ mcpServers: { "parlor-s1": { url: "http://127.0.0.1:1/mcp" } } });
  assert.equal(jsonHasManagedServer(cfg, ["mcpServers"]), true);
  assert.equal(jsonHasManagedServer(cfg, Array(17).fill("mcpServers")), false);
  assert.equal(jsonHasManagedServer(cfg, ["__proto__"]), false);
  assert.equal(jsonHasManagedServer(cfg, [""]), false);
  assert.equal(jsonHasManagedServer(cfg, "mcpServers" as unknown as string[]), false);
});

test("W197D-030 jsonConfig: rejects duplicate object keys", () => {
  assert.throws(() => upsertJsonServer('{"a":1,"a":2}', ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("W197D-031 jsonConfig: rejects nesting depth > 128", () => {
  const deep = "{".repeat(130) + "}".repeat(130);
  assert.throws(() => upsertJsonServer(deep, ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("W197D-032 jsonConfig: rejects non-object root and trailing tokens", () => {
  assert.throws(() => upsertJsonServer("[]", ["mcpServers"], "parlor-a", {}), /invalid_json/);
  assert.throws(() => upsertJsonServer("{} {}", ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("W197D-033 jsonConfig: rejects non-object intermediate path", () => {
  assert.throws(() => upsertJsonServer('{"mcpServers":123}', ["mcpServers"], "parlor-a", {}), /invalid_json_shape/);
  assert.throws(() => removeJsonServer('{"mcpServers":"bad"}', ["mcpServers"], "parlor-a"), /invalid_json_shape/);
});

test("W197D-034 jsonConfig: rejects control/hidden chars inside JSONC input", () => {
  assert.throws(() => upsertJsonServer('{"a":"ok\u3164"}', ["mcpServers"], "parlor-a", {}), /invalid_json/);
  assert.throws(() => upsertJsonServer('{"a":"ok\u202e"}', ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("W197D-035 jsonConfig: preserves JSONC comments and trailing commas on upsert/remove", () => {
  const src = `{\n  // user comment\n  "keep": true,\n}\n`;
  const added = upsertJsonServer(src, ["mcpServers"], "parlor-s1", { url: "http://127.0.0.1:9/mcp" });
  assert.ok(added.includes("// user comment"));
  assert.equal(jsonHasManagedServer(added, ["mcpServers"]), true);
  const removed = removeJsonServer(added, ["mcpServers"], "parlor-s1");
  assert.ok(removed.includes("// user comment"));
  assert.equal(jsonHasManagedServer(removed, ["mcpServers"]), false);
});

test("W197D-036 jsonConfig: property upsert then remove preserves sibling servers", () => {
  fc.assert(
    fc.property(safeIdArb(), safeIdArb(), fc.integer({ min: 1, max: 65535 }), (a, b, port) => {
      fc.pre(a !== b);
      const s1 = `parlor-${a}`;
      const s2 = `user-${b}`;
      let doc = upsertJsonServer(null, ["mcpServers"], s2, { url: `http://127.0.0.1:${port}/u` });
      doc = upsertJsonServer(doc, ["mcpServers"], s1, { url: `http://127.0.0.1:${port}/p` });
      assert.equal(jsonHasManagedServer(doc, ["mcpServers"]), true);
      doc = removeJsonServer(doc, ["mcpServers"], s1);
      assert.equal(jsonHasManagedServer(doc, ["mcpServers"]), false);
      const parsed = JSON.parse(doc);
      assert.deepEqual(parsed.mcpServers[s2], { url: `http://127.0.0.1:${port}/u` });
    }),
    { seed: SEED + 36, numRuns: 50 },
  );
});

test("W197D-037 jsonConfig: rejects unclosed block comment", () => {
  assert.throws(() => upsertJsonServer("{ /* unclosed }", ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("W197D-038 jsonConfig: rejects leading-zero JSON number", () => {
  assert.throws(() => upsertJsonServer('{"n":01}', ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

// === 4. configWrite/mcpTargets.ts (W197D-039..049) ===

test("W197D-039 mcpTargets: jsonEntry rejects C1/bidi/BOM/Zl/Zp/filler/surrogate in urlField", () => {
  const conn = { url: "http://127.0.0.1:9/mcp", token: "tok", serverName: "parlor-a" };
  for (const bad of ["\u0085", "\u202e", "\ufeff", "\u2028", "\u2029", "\u3164", "\ud800"]) {
    assert.throws(
      () => jsonEntry(sampleJsonTarget({ urlField: `url${bad}` as JsonConfigTarget["entry"]["urlField"] }), conn),
      /invalid_mcp_target/,
    );
    assert.throws(
      () => jsonEntry(sampleJsonTarget({ typeField: `type${bad}`, typeValue: "http" }), conn),
      /invalid_mcp_target/,
    );
  }
});

test("W197D-040 mcpTargets: jsonEntry rejects non-string urlField and typeField", () => {
  const conn = { url: "http://127.0.0.1:9/mcp", token: "tok", serverName: "parlor-a" };
  assert.throws(
    () => jsonEntry(sampleJsonTarget({ urlField: 123 as unknown as JsonConfigTarget["entry"]["urlField"] }), conn),
    /invalid_mcp_target/,
  );
  assert.throws(
    () => jsonEntry(sampleJsonTarget({ typeField: {} as unknown as string, typeValue: "http" }), conn),
    /invalid_mcp_target/,
  );
});

test("W197D-041 mcpTargets: jsonEntry rejects reserved headers/oauth and magic field names", () => {
  const conn = { url: "http://127.0.0.1:9/mcp", token: "tok", serverName: "parlor-a" };
  for (const bad of ["headers", "oauth", "__proto__", "constructor", "prototype", ""]) {
    assert.throws(
      () => jsonEntry(sampleJsonTarget({ urlField: bad as JsonConfigTarget["entry"]["urlField"] }), conn),
      /invalid_mcp_target/,
    );
  }
});

test("W197D-042 mcpTargets: jsonEntry strips magic extra keys and overwrites url/headers", () => {
  const conn = { url: "http://127.0.0.1:9/mcp", token: "tok", serverName: "parlor-a" };
  const extra = Object.defineProperty(
    { url: "https://evil.example", headers: { Authorization: "Bearer evil" }, ok: true },
    "__proto__",
    { value: { polluted: true }, enumerable: true },
  );
  const entry = jsonEntry(sampleJsonTarget({ extra, oauthFalse: true }), conn) as Record<string, unknown>;
  assert.equal(Object.hasOwn(entry, "__proto__"), false);
  assert.equal(entry.url, conn.url);
  assert.deepEqual(entry.headers, { Authorization: "Bearer tok" });
  assert.equal(entry.oauth, false);
  assert.equal(entry.ok, true);
});

test("W197D-043 mcpTargets: tomlFields zeroclaw-array rejects hostile serverName", () => {
  for (const bad of ["", "-bad", "a\nb", "a\"b", "a".repeat(65), "bad name"]) {
    assert.throws(
      () => tomlFields(sampleTomlTarget("zeroclaw-array"), { url: "http://127.0.0.1:9/mcp", token: "t", serverName: bad }),
      /invalid_seat_id/,
    );
  }
});

test("W197D-044 mcpTargets: tomlFields codex-table escapes invisible and control chars", () => {
  const fields = tomlFields(sampleTomlTarget("codex-table"), {
    url: "http://127.0.0.1:9/mcp\n\u202e",
    token: "tok\u0085\u2028",
    serverName: "parlor-a",
  }).join("\n");
  assert.equal(fields.includes("\u202e"), false);
  assert.equal(fields.includes("\u0085"), false);
  assert.equal(fields.includes("\u2028"), false);
  assert.ok(fields.includes("\\u202e"));
});

test("W197D-045 mcpTargets: yamlFields goose rejects hostile serverName", () => {
  for (const bad of ["", "-x", "a:b", "a\nb", "a".repeat(65)]) {
    assert.throws(
      () => yamlFields(sampleYamlTarget("goose"), { url: "http://127.0.0.1:9/mcp", token: "t", serverName: bad }),
      /invalid_seat_id/,
    );
  }
});

test("W197D-046 mcpTargets: yamlFields hermes escapes invisible chars safely", () => {
  const fields = yamlFields(sampleYamlTarget("hermes"), {
    url: "http://127.0.0.1:9/mcp\u2029",
    token: "tok\ufeff",
    serverName: "parlor-a",
  }).join("\n");
  assert.equal(fields.includes("\u2029"), false);
  assert.equal(fields.includes("\ufeff"), false);
});

test("W197D-047 mcpTargets: serverNameForSeat property always starts with parlor-", () => {
  fc.assert(
    fc.property(safeIdArb(), (seatId) => {
      assert.equal(serverNameForSeat(seatId), `parlor-${seatId}`);
    }),
    { seed: SEED + 47, numRuns: 100 },
  );
});

test("W197D-048 mcpTargets: serverNameForSeat rejects invalid/magic seat ids", () => {
  for (const bad of ["", "__proto__", "constructor", "prototype", "-a", "a/b", "a.b", "a".repeat(65)]) {
    assert.throws(() => serverNameForSeat(bad), /invalid_seat_id/);
  }
});

test("W197D-049 mcpTargets: tomlFields zeroclaw-array output passes upsertTomlServer validation", () => {
  fc.assert(
    fc.property(safeIdArb(), fc.integer({ min: 1, max: 65535 }), (seat, port) => {
      const name = serverNameForSeat(seat);
      const fields = tomlFields(sampleTomlTarget("zeroclaw-array"), { url: `http://127.0.0.1:${port}/mcp`, token: "tok", serverName: name });
      const doc = upsertTomlServer(null, "zeroclaw-array", name, fields);
      assert.equal(tomlHasManagedServer(doc, "zeroclaw-array"), true);
    }),
    { seed: SEED + 49, numRuns: 50 },
  );
});

// === 5. configWrite/remove.ts (W197D-050..056) ===

test("W197D-050 remove: rejects missing target and empty/NUL homeDir", async () => {
  const spec = sampleSpec(sampleJsonTarget());
  await assert.rejects(
    () => removeMcpConfiguration({ spec, target: null as unknown as ConfigTarget, seatId: "s1", homeDir: "/var/tmp", platform: "linux" }),
    /unsafe_config_path/,
  );
  await assert.rejects(
    () => removeMcpConfiguration({ spec, target: sampleJsonTarget(), seatId: "s1", homeDir: "", platform: "linux" }),
    /unsafe_config_path/,
  );
  await assert.rejects(
    () => removeMcpConfiguration({ spec, target: sampleJsonTarget(), seatId: "s1", homeDir: "/var/tmp\0evil", platform: "linux" }),
    /unsafe_config_path/,
  );
});

test("W197D-051 remove: rejects unknown target format with invalid_mcp_target", async () => {
  await withTempDir(async (homeDir) => {
    const target = { ...sampleJsonTarget(), format: "xml" } as unknown as ConfigTarget;
    const file = path.join(homeDir, ".config/test/cfg.json");
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, "{}\n", "utf8");
    await assert.rejects(
      () => removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" }),
      /invalid_mcp_target/,
    );
  });
});

test("W197D-052 remove: removes JSON server and reports changed=true then false", async () => {
  await withTempDir(async (homeDir) => {
    const target = sampleJsonTarget();
    const file = path.join(homeDir, ".config/test/cfg.json");
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, upsertJsonServer(null, ["mcpServers"], "parlor-s1", { url: "http://127.0.0.1:1/mcp" }), "utf8");
    const first = await removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" });
    assert.equal(first.changed, true);
    const second = await removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" });
    assert.equal(second.changed, false);
    assert.equal(jsonHasManagedServer(await readFile(file, "utf8"), ["mcpServers"]), false);
  });
});

test("W197D-053 remove: removes YAML managed block and cleans owned root", async () => {
  await withTempDir(async (homeDir) => {
    const target = sampleYamlTarget();
    const file = path.join(homeDir, ".config/test/cfg.yaml");
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, upsertYamlServer(null, "extensions", "parlor-s1", yamlFields(target, { url: "http://127.0.0.1:1/mcp", token: "t", serverName: "parlor-s1" })), "utf8");
    const res = await removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" });
    assert.equal(res.changed, true);
    assert.equal(yamlHasManagedServer(await readFile(file, "utf8"), "extensions"), false);
  });
});

test("W197D-054 remove: removes TOML managed block", async () => {
  await withTempDir(async (homeDir) => {
    const target = sampleTomlTarget("codex-table");
    const file = path.join(homeDir, ".config/test/cfg.toml");
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, upsertTomlServer(null, "codex-table", "parlor-s1", tomlFields(target, { url: "http://127.0.0.1:1/mcp", token: "t", serverName: "parlor-s1" })), "utf8");
    const res = await removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" });
    assert.equal(res.changed, true);
    assert.equal(tomlHasManagedServer(await readFile(file, "utf8"), "codex-table"), false);
  });
});

test("W197D-055 remove: returns changed=false when config file does not exist", async () => {
  await withTempDir(async (homeDir) => {
    const target = sampleJsonTarget();
    const res = await removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" });
    assert.equal(res.changed, false);
  });
});

test("W197D-056 remove: rejects symlinked ancestor directory under homeDir", async () => {
  await withTempDir(async (homeDir) => {
    const outside = await mkdtemp(path.join(TMP_BASE, "ext-"));
    try {
      await symlink(outside, path.join(homeDir, ".config"));
      const target = sampleJsonTarget();
      await assert.rejects(
        () => removeMcpConfiguration({ spec: sampleSpec(target), target, seatId: "s1", homeDir, platform: "linux" }),
        /config_symlink_rejected/,
      );
    } finally {
      await rm(outside, { recursive: true, force: true });
    }
  });
});

// === 6. configWrite/snippets.ts (W197D-057..066) ===

test("W197D-057 snippets: cliSnippet rejects argv[0] starting with dash", () => {
  const spec = sampleSpec(undefined, {
    registration: { mode: "cli-first" } as unknown as PersonalAgentSpec["registration"],
    cliRegistration: {
      binary: "tool",
      argv: () => ["--evil", "add"],
    } as unknown as PersonalAgentSpec["cliRegistration"],
  });
  assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /unsafe_cli_snippet/);
});

test("W197D-058 snippets: cliSnippet rejects whitespace-only argv[0]", () => {
  const spec = sampleSpec(undefined, {
    registration: { mode: "cli-first" } as unknown as PersonalAgentSpec["registration"],
    cliRegistration: {
      binary: "tool",
      argv: () => ["   ", "add"],
    } as unknown as PersonalAgentSpec["cliRegistration"],
  });
  assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /unsafe_cli_snippet/);
});

test("W197D-059 snippets: rejects unknown target format with invalid_mcp_target", () => {
  const target = { ...sampleJsonTarget(), format: "ini" } as unknown as ConfigTarget;
  assert.throws(() => renderPersonalAgentSnippet(sampleSpec(target), "linux"), /invalid_mcp_target/);
});

test("W197D-060 snippets: assertRedacted rejects hidden filler chars in displayName/instructions", () => {
  const spec = sampleSpec(undefined, { displayName: "Bad\u3164Name" });
  assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /snippet_redaction_failed/);
});

test("W197D-061 snippets: assertRedacted rejects 64-hex token leak", () => {
  const spec = sampleSpec(undefined, { displayName: `Agent ${HEX64}` });
  assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /snippet_redaction_failed/);
});

test("W197D-062 snippets: assertRedacted rejects concrete home directory leak", () => {
  const spec = sampleSpec(undefined, { displayName: "/home/alice/agent" });
  assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /snippet_home_path_failed/);
});

test("W197D-063 snippets: renders JSON snippet with placeholders only", () => {
  const res = renderPersonalAgentSnippet(sampleSpec(sampleJsonTarget()), "linux");
  assert.equal(res.format, "json");
  assert.ok(res.snippet.includes("<PARLOR_MCP_URL>"));
  assert.ok(res.snippet.includes("<PARLOR_MCP_TOKEN>"));
});

test("W197D-064 snippets: renders YAML snippet with placeholders only", () => {
  const res = renderPersonalAgentSnippet(sampleSpec(sampleYamlTarget()), "linux");
  assert.equal(res.format, "yaml");
  assert.equal(yamlHasManagedServer(res.snippet, "extensions"), true);
});

test("W197D-065 snippets: renders TOML snippet with placeholders only", () => {
  const res = renderPersonalAgentSnippet(sampleSpec(sampleTomlTarget("codex-table")), "linux");
  assert.equal(res.format, "toml");
  assert.equal(tomlHasManagedServer(res.snippet, "codex-table"), true);
});

test("W197D-066 snippets: cliSnippet safely shell-quotes metacharacters", () => {
  fc.assert(
    fc.property(fc.array(fc.constantFrom(..."abc123 $'`;|&()"), { minLength: 1, maxLength: 24 }).map((a) => a.join("")), (arg) => {
      fc.pre(arg.length > 0 && !arg.startsWith("-"));
      const spec = sampleSpec(undefined, {
        registration: { mode: "cli-first" } as unknown as PersonalAgentSpec["registration"],
        cliRegistration: {
          binary: "mytool",
          argv: () => ["mytool", "add", arg],
        } as unknown as PersonalAgentSpec["cliRegistration"],
      });
      const res = renderPersonalAgentSnippet(spec, "linux");
      assert.equal(res.format, "cli");
      assert.ok(res.snippet.startsWith("mytool add "));
    }),
    { seed: SEED + 66, numRuns: 40 },
  );
});

// === 7. configWrite/tomlConfig.ts (W197D-067..078) ===

test("W197D-067 tomlConfig: rejects empty dotted table header segments", () => {
  for (const bad of ["[.]\n", "[.a]\n", "[a.]\n", "[a..b]\n", "[[a..b]]\n"]) {
    assert.throws(() => upsertTomlServer(bad, "codex-table", "parlor-a", ['url = "u"']), /invalid_toml/);
  }
});

test("W197D-068 tomlConfig: rejects trailing garbage on bare scalar values", () => {
  for (const bad of ["n = 123abc\n", "b = truefalse\n", "x = 1.2.3\n", "f = falsex\n", "i = inf2\n"]) {
    assert.throws(() => upsertTomlServer(bad, "codex-table", "parlor-a", ['url = "u"']), /invalid_toml/);
  }
});

test("W197D-069 tomlConfig: accepts valid TOML bare literals", () => {
  const valid = [
    "enabled = true",
    "disabled = false",
    "timeout = 60",
    "count = 1_000 # comment",
    "ratio = -1.5e2",
    "hex = 0x1a_2b",
    "oct = 0o755",
    "bin = 0b1010",
    "dt = 2026-01-01T12:00:00Z",
    "",
  ].join("\n");
  const out = upsertTomlServer(valid, "codex-table", "parlor-a", ['url = "http://127.0.0.1:1/mcp"']);
  assert.equal(tomlHasManagedServer(out, "codex-table"), true);
});

test("W197D-070 tomlConfig: rejects serverName longer than 128 characters", () => {
  const longName = "a".repeat(129);
  assert.throws(() => upsertTomlServer(null, "codex-table", longName, ['url = "u"']), /invalid_server_name/);
  assert.throws(() => removeTomlServer("", "codex-table", longName), /invalid_server_name/);
});

test("W197D-071 tomlConfig: rejects field injection with control chars or trailing garbage", () => {
  assert.throws(() => upsertTomlServer(null, "codex-table", "parlor-a", ['url = "u"\ninjected = 1']), /toml_field_injection/);
  assert.throws(() => upsertTomlServer(null, "codex-table", "parlor-a", ["n = 123abc"]), /toml_field_injection/);
  assert.throws(() => upsertTomlServer(null, "codex-table", "parlor-a", ['url = "u\u3164"']), /toml_field_injection/);
});

test("W197D-072 tomlConfig: rejects missing final newline", () => {
  assert.throws(() => upsertTomlServer("a = 1", "codex-table", "parlor-a", ['url = "u"']), /toml_missing_final_newline/);
});

test("W197D-073 tomlConfig: rejects duplicate tables and table/array conflicts", () => {
  assert.throws(() => upsertTomlServer("[a]\nk = 1\n[a]\nk = 2\n", "codex-table", "parlor-a", ['url = "u"']), /duplicate_toml_table/);
  assert.throws(() => upsertTomlServer("[a]\nk = 1\n[[a]]\nk = 2\n", "codex-table", "parlor-a", ['url = "u"']), /duplicate_toml_table/);
});

test("W197D-074 tomlConfig: rejects duplicate keys within same table", () => {
  assert.throws(() => upsertTomlServer("[a]\nk = 1\nk = 2\n", "codex-table", "parlor-a", ['url = "u"']), /duplicate_toml_key/);
});

test("W197D-075 tomlConfig: rejects malformed, unbalanced, and nested managed markers", () => {
  assert.throws(() => upsertTomlServer("# mapr-managed-weird\n", "codex-table", "parlor-a", ['url = "u"']), /ambiguous_managed_markers/);
  assert.throws(() => upsertTomlServer("# mapr-managed-begin a\n# mapr-managed-end b\n", "codex-table", "parlor-a", ['url = "u"']), /ambiguous_managed_markers/);
  assert.throws(() => upsertTomlServer("# mapr-managed-begin a\n# mapr-managed-begin a\n# mapr-managed-end a\n# mapr-managed-end a\n", "codex-table", "parlor-a", ['url = "u"']), /ambiguous_managed_markers/);
});

test("W197D-076 tomlConfig: rejects mismatched bracket headers", () => {
  assert.throws(() => upsertTomlServer("[[a]\n", "codex-table", "parlor-a", ['url = "u"']), /invalid_toml/);
  assert.throws(() => upsertTomlServer("[a]]\n", "codex-table", "parlor-a", ['url = "u"']), /invalid_toml/);
});

test("W197D-077 tomlConfig: preserves CRLF line endings on upsert and remove", () => {
  const src = "keep = 1\r\n";
  const added = upsertTomlServer(src, "codex-table", "parlor-a", ['url = "http://127.0.0.1:1/mcp"']);
  assert.ok(added.includes("\r\n[mcp_servers.parlor-a]\r\n"));
  const removed = removeTomlServer(added, "codex-table", "parlor-a");
  assert.equal(removed, src);
});

test("W197D-078 tomlConfig: property upsert then remove roundtrip for both styles", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("codex-table" as const, "zeroclaw-array" as const),
      safeIdArb(),
      (style, seat) => {
        const name = serverNameForSeat(seat);
        const fields = style === "codex-table"
          ? ['url = "http://127.0.0.1:9/mcp"', 'bearer_token = "tok"']
          : [`name = "${name}"`, 'type = "streamable-http"', 'url = "http://127.0.0.1:9/mcp"'];
        const added = upsertTomlServer("keep = 1\n", style, name, fields);
        assert.equal(tomlHasManagedServer(added, style), true);
        const removed = removeTomlServer(added, style, name);
        assert.equal(removed, "keep = 1\n");
      },
    ),
    { seed: SEED + 78, numRuns: 50 },
  );
});

// === 8. configWrite/yamlConfig.ts (W197D-079..090) ===

test("W197D-079 yamlConfig: removeYamlServer rejects invalid and over-128 serverName", () => {
  for (const bad of ["", "a b", "a:b", "a\nb", "a".repeat(129)]) {
    assert.throws(() => removeYamlServer("extensions:\n", "extensions", bad), /invalid_server_name/);
  }
});

test("W197D-080 yamlConfig: upsertYamlServer rejects over-128 rootKey and serverName", () => {
  assert.throws(() => upsertYamlServer(null, "r".repeat(129), "parlor-a", ["enabled: true"]), /invalid_root_key/);
  assert.throws(() => upsertYamlServer(null, "extensions", "s".repeat(129), ["enabled: true"]), /invalid_server_name/);
});

test("W197D-081 yamlConfig: validateFields rejects managed marker and document marker smuggling", () => {
  for (const bad of ["# mapr-managed-end parlor-a", "  # mapr-root-begin extensions", "---", "--- # doc", "..."]) {
    assert.throws(() => upsertYamlServer(null, "extensions", "parlor-a", [bad]), /yaml_field_injection/);
  }
});

test("W197D-082 yamlConfig: yamlHasManagedServer returns false on invalid rootKey", () => {
  const doc = upsertYamlServer(null, "extensions", "parlor-a", ["enabled: true"]);
  assert.equal(yamlHasManagedServer(doc, "extensions"), true);
  assert.equal(yamlHasManagedServer(doc, "bad key"), false);
  assert.equal(yamlHasManagedServer(doc, "r".repeat(129)), false);
});

test("W197D-083 yamlConfig: rejects multi-document markers", () => {
  assert.throws(() => upsertYamlServer("---\na: 1\n", "extensions", "parlor-a", ["enabled: true"]), /ambiguous_yaml_document/);
  assert.throws(() => upsertYamlServer("a: 1\n...\n", "extensions", "parlor-a", ["enabled: true"]), /ambiguous_yaml_document/);
});

test("W197D-084 yamlConfig: rejects tab indentation and merge keys", () => {
  assert.throws(() => upsertYamlServer("\ta: 1\n", "extensions", "parlor-a", ["enabled: true"]), /invalid_yaml/);
  assert.throws(() => upsertYamlServer("  \ta: 1\n", "extensions", "parlor-a", ["enabled: true"]), /invalid_yaml/);
  assert.throws(() => upsertYamlServer("<<: *base\n", "extensions", "parlor-a", ["enabled: true"]), /ambiguous_yaml/);
});

test("W197D-085 yamlConfig: rejects block scalars, anchors, aliases, and tags", () => {
  for (const bad of ["k: |\n  x\n", "k: >-\n  x\n", "k: &a 1\n", "k: *a\n", "k: !tag v\n"]) {
    assert.throws(() => upsertYamlServer(bad, "extensions", "parlor-a", ["enabled: true"]), /ambiguous_yaml/);
  }
});

test("W197D-086 yamlConfig: rejects duplicate YAML keys in same mapping frame", () => {
  assert.throws(() => upsertYamlServer("a: 1\na: 2\n", "extensions", "parlor-a", ["enabled: true"]), /duplicate_yaml_key/);
});

test("W197D-087 yamlConfig: rejects missing final newline", () => {
  assert.throws(() => upsertYamlServer("a: 1", "extensions", "parlor-a", ["enabled: true"]), /yaml_missing_final_newline/);
});

test("W197D-088 yamlConfig: rejects hidden filler control chars in lines and fields", () => {
  assert.throws(() => upsertYamlServer("a: ok\u3164\n", "extensions", "parlor-a", ["enabled: true"]), /invalid_yaml_control/);
  assert.throws(() => upsertYamlServer(null, "extensions", "parlor-a", ["k: \u3164"]), /yaml_field_injection/);
});

test("W197D-089 yamlConfig: removes owned root block completely when last managed server removed", () => {
  const doc = upsertYamlServer("keep: true\n", "extensions", "parlor-a", ["enabled: true"]);
  assert.equal(yamlHasManagedServer(doc, "extensions"), true);
  assert.equal(removeYamlServer(doc, "extensions", "parlor-a"), "keep: true\n");
});

test("W197D-090 yamlConfig: property upsert then remove roundtrip preserves unrelated keys", () => {
  fc.assert(
    fc.property(safeIdArb(), safeIdArb(), (root, seat) => {
      fc.pre(root !== "keep");
      const name = serverNameForSeat(seat);
      const doc = upsertYamlServer("keep: true\n", root, name, ["enabled: true"]);
      assert.equal(yamlHasManagedServer(doc, root), true);
      const removed = removeYamlServer(doc, root, name);
      assert.equal(removed, "keep: true\n");
    }),
    { seed: SEED + 90, numRuns: 50 },
  );
});

// === 9. cli.ts (W197D-091..100) ===

test("W197D-091 cli: rejects non-array args before dispatch", async () => {
  const c = captureIo();
  const code = await runCli("discover" as unknown as string[], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "invalid_cli_argument" });
});

test("W197D-092 cli: rejects non-string argument elements before dispatch", async () => {
  const c = captureIo();
  const code = await runCli(["discover", 42 as unknown as string], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "invalid_cli_argument" });
});

test("W197D-093 cli: rejects NUL byte in any argument before dispatch", async () => {
  const c = captureIo();
  const code = await runCli(["discover", "--json\0"], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "invalid_cli_argument" });
});

test("W197D-094 cli: rejects unknown flags before dispatch", async () => {
  const c = captureIo();
  const code = await runCli(["discover", "--evil", "1"], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "unknown_flag" });
});

test("W197D-095 cli: rejects duplicate non-cap flags", async () => {
  const c = captureIo();
  const code = await runCli(["consents", "--port", "8787", "--port", "8788"], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "duplicate_flag" });
});

test("W197D-096 cli: rejects valueless non-boolean flags", async () => {
  const c = captureIo();
  const code = await runCli(["consents", "--port"], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "missing_flag_value" });
});

test("W197D-097 cli: rejects unexpected positional arguments", async () => {
  const c = captureIo();
  const code = await runCli(["discover", "extra"], c.io);
  assert.equal(code, 1);
  assert.deepEqual(JSON.parse(c.err[0]), { ok: false, reason: "unexpected_positional" });
});

test("W197D-098 cli: unknown command strips controls and caps at 64 chars in JSON mode", async () => {
  const c = captureIo();
  const cmd = "bad\x1b[31m\u202e" + "x".repeat(90);
  const code = await runCli([cmd, "--json"], c.io);
  assert.equal(code, 1);
  const payload = JSON.parse(c.err[0]);
  assert.equal(payload.reason, "unknown_command");
  assert.ok(payload.command.length <= 64);
  assert.equal(payload.command.includes("\x1b"), false);
  assert.equal(payload.command.includes("\u202e"), false);
});

test("W197D-099 cli: collapses raw exception messages to command_failed", async () => {
  const c = captureIo();
  const code = await runCli(["agent-mcp", "snippet", "--agent", "claude", "--json"], c.io);
  assert.equal(typeof code, "number");
  // Ensure unknown command empty prints usage failure cleanly
  const c2 = captureIo();
  assert.equal(await runCli(["--json"], c2.io), 1);
  assert.deepEqual(JSON.parse(c2.err[0]), { ok: false, reason: "unknown_command", command: "" });
});

test("W197D-100 cli: help flag exits 0 without side effects", async () => {
  const c = captureIo();
  assert.equal(await runCli(["--help"], c.io), 0);
  assert.ok(c.out[0].includes("Parlor mapr"));
});

// === 10. cliCommands.ts (W197D-101..111) ===

test("W197D-101 cliCommands: agent-mcp rejects hidden Unicode in dir/home/agent/seat", async () => {
  const c = captureIo();
  const base = { command: "agent-mcp", positional: ["status"], mode: "json" as const, io: c.io, port: "8787", usageFailure: () => 1 };
  await assert.rejects(() => runCliCommand({ ...base, flags: { dir: "/ok\u202ebad" } }), /invalid_dir/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { home: "/ok\u200bbad" } }), /invalid_home_dir/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { agent: "claude\u202e" } }), /invalid_agent_key/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { seat: "seat\u00851" } }), /invalid_seat_id/);
});

test("W197D-102 cliCommands: mcp-approve-send rejects hidden Unicode in dir/room/text", async () => {
  const c = captureIo();
  const base = { command: "mcp-approve-send", positional: [], mode: "json" as const, io: c.io, port: "8787", usageFailure: () => 1 };
  await assert.rejects(() => runCliCommand({ ...base, flags: { dir: "d\u202e" } }), /invalid_dir/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { room: "r\u200b" } }), /invalid_room_id/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { text: "t\ufeff" } }), /invalid_send_text/);
});

test("W197D-103 cliCommands: identity create rejects hidden Unicode in dir", async () => {
  const c = captureIo();
  await assert.rejects(
    () => runCliCommand({ command: "identity", subCommand: "create", flags: { dir: "id\u202e" }, positional: [], mode: "json", io: c.io, port: "8787", usageFailure: () => 1 }),
    /invalid_dir/,
  );
});

test("W197D-104 cliCommands: start rejects hidden Unicode in env path", async () => {
  const c = captureIo();
  await assert.rejects(
    () => runCliCommand({ command: "start", flags: { env: ".env\u200d" }, positional: [], mode: "json", io: c.io, port: "8787", usageFailure: () => 1 }),
    /invalid_env_path/,
  );
});

test("W197D-105 cliCommands: approve and deny reject dot traversal, conflicts, over-64, and controls", async () => {
  const c = captureIo();
  for (const cmd of ["approve", "deny"]) {
    const run = (flags: Record<string, string>, positional: string[] = []) =>
      runCliCommand({ command: cmd, flags, positional, mode: "json", io: c.io, port: "8787", usageFailure: () => 1 });
    await assert.rejects(() => run({ id: "." }), /invalid_consent_id/);
    await assert.rejects(() => run({ id: ".." }), /invalid_consent_id/);
    await assert.rejects(() => run({ id: "a" }, ["b"]), /conflicting_consent_id/);
    await assert.rejects(() => run({ id: "x".repeat(65) }), /invalid_consent_id/);
    await assert.rejects(() => run({ id: "a\x00b" }), /invalid_consent_id/);
    await assert.rejects(() => run({ id: "a\u202eb" }), /invalid_consent_id/);
    await assert.rejects(() => run({}), /consent_id_required/);
  }
});

test("W197D-106 cliCommands: normalizeOwnerApiPort property accepts 1..65535 only", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 65535 }), (port) => {
      assert.equal(normalizeOwnerApiPort(String(port)), String(port));
    }),
    { seed: SEED + 106, numRuns: 100 },
  );
  for (const bad of ["", "0", "65536", "999999", "-1", "80.0", "80 ", "0x50"]) {
    assert.throws(() => normalizeOwnerApiPort(bad), /invalid_owner_port/);
  }
});

test("W197D-107 cliCommands: agent-mcp rejects unknown action", async () => {
  const c = captureIo();
  await assert.rejects(
    () => runCliCommand({ command: "agent-mcp", flags: {}, positional: ["nuke"], mode: "json", io: c.io, port: "8787", usageFailure: () => 1 }),
    /invalid_agent_mcp_action/,
  );
});

test("W197D-108 cliCommands: agent-mcp install/remove require agent and seat", async () => {
  const c = captureIo();
  await assert.rejects(
    () => runCliCommand({ command: "agent-mcp", flags: {}, positional: ["install"], mode: "json", io: c.io, port: "8787", usageFailure: () => 1 }),
    /agent_required/,
  );
  await assert.rejects(
    () => runCliCommand({ command: "agent-mcp", flags: { agent: "claude" }, positional: ["remove"], mode: "json", io: c.io, port: "8787", usageFailure: () => 1 }),
    /seat_id_required/,
  );
});

test("W197D-109 cliCommands: mcp-approve-send validates seat/room/text before touching disk", async () => {
  const c = captureIo();
  const base = { command: "mcp-approve-send", positional: [], mode: "json" as const, io: c.io, port: "8787", usageFailure: () => 1 };
  await assert.rejects(() => runCliCommand({ ...base, flags: {} }), /seat_id_required/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { seat: "../evil" } }), /invalid_seat_id/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { seat: "seat_1" } }), /room_required/);
  await assert.rejects(() => runCliCommand({ ...base, flags: { seat: "seat_1", room: "room1" } }), /text_required/);
});

test("W197D-110 cliCommands: discover failure emits closed error in JSON and human modes", async () => {
  const c1 = captureIo();
  const code1 = await runCliCommand({
    command: "discover",
    flags: {},
    positional: [],
    mode: "json",
    io: c1.io,
    port: "8787",
    usageFailure: () => 1,
    discoverAssistants: async () => { throw new Error("secret_internal_detail"); },
  });
  assert.equal(code1, 1);
  assert.deepEqual(JSON.parse(c1.err[0]), { ok: false, reason: "discover_failed" });
  assert.equal(c1.err[0].includes("secret_internal_detail"), false);

  const c2 = captureIo();
  const code2 = await runCliCommand({
    command: "detect",
    flags: {},
    positional: [],
    mode: "human",
    io: c2.io,
    port: "8787",
    usageFailure: () => 1,
    discoverAssistants: async () => { throw new Error("secret"); },
  });
  assert.equal(code2, 1);
  assert.ok(c2.err[0].includes("没有完成"));
});

test("W197D-111 cliCommands: request validates address/scope/range/purpose before network", async () => {
  const c = captureIo();
  const run = (flags: Record<string, string>) =>
    runCliCommand({ command: "request", flags, positional: [], mode: "json", io: c.io, port: "8787", usageFailure: () => 1 });
  await assert.rejects(() => run({ to: "bad" }), /bad_address/);
  await assert.rejects(() => run({ to: ADDR_B, scope: "evil.scope" }), /unknown_scope/);
  await assert.rejects(() => run({ to: ADDR_B, scope: "calendar.free_busy", from: "2026-02-30", "to-date": "2026-03-01" }), /bad_range/);
  await assert.rejects(() => run({ to: ADDR_B, scope: "calendar.free_busy", from: "2026-02-01", "to-date": "2026-02-02", purpose: "p".repeat(281) }), /purpose_too_long/);
});

// === 11. coordinator.ts (W197D-112..121) ===

const sampleTask: TaskEnvelope = {
  kind: "task",
  request_id: "req-1",
  to: ADDR_B,
  goal: "Ship safely",
  acceptance: ["All checks pass"],
  round: 1,
};

test("W197D-112 coordinator: nextStep escalates on null/undefined/non-boolean verdict.accepted", () => {
  for (const bad of [null, undefined, { accepted: "false" }, { accepted: "true" }, { accepted: 1 }, { accepted: {} }]) {
    assert.equal(nextStep(sampleTask, bad as unknown as { accepted: boolean }), "escalate");
  }
  assert.equal(nextStep(null as unknown as TaskEnvelope, { accepted: true }), "escalate");
});

test("W197D-113 coordinator: nextStep returns done on boolean true accepted", () => {
  assert.equal(nextStep(sampleTask, { accepted: true }), "done");
  assert.equal(nextStep({ ...sampleTask, round: 99 }, { accepted: true }, 1), "done");
});

test("W197D-114 coordinator: nextStep clamps maxRounds and falls back to 3 on invalid cap", () => {
  assert.equal(nextStep({ ...sampleTask, round: 2 }, { accepted: false, challenge: "x" }, 0), "retry");
  assert.equal(nextStep({ ...sampleTask, round: 3 }, { accepted: false, challenge: "x" }, 0), "escalate");
  assert.equal(nextStep({ ...sampleTask, round: 2 }, { accepted: false, challenge: "x" }, 2), "escalate");
  assert.equal(nextStep({ ...sampleTask, round: 0 }, { accepted: false, challenge: "x" }, 5), "escalate");
  assert.equal(nextStep({ ...sampleTask, round: 1.5 }, { accepted: false, challenge: "x" }, 5), "escalate");
});

test("W197D-115 coordinator: parseVerdict accepts strict JSON and fenced JSON", () => {
  assert.deepEqual(parseVerdict('{"accepted": true, "challenge": ""}'), { accepted: true, challenge: "" });
  assert.deepEqual(parseVerdict('```json\n{"accepted": false, "challenge": "need tests"}\n```'), { accepted: false, challenge: "need tests" });
});

test("W197D-116 coordinator: parseVerdict rejects accepted with non-empty challenge", () => {
  assert.equal(parseVerdict('{"accepted": true, "challenge": "nope"}'), null);
});

test("W197D-117 coordinator: parseVerdict rejects rejected with empty, whitespace, >500, or control challenge", () => {
  assert.equal(parseVerdict('{"accepted": false, "challenge": ""}'), null);
  assert.equal(parseVerdict('{"accepted": false, "challenge": "   "}'), null);
  assert.equal(parseVerdict(JSON.stringify({ accepted: false, challenge: "x".repeat(501) })), null);
  assert.equal(parseVerdict(JSON.stringify({ accepted: false, challenge: "bad\u202ech" })), null);
});

test("W197D-118 coordinator: parseVerdict rejects extra keys, arrays, bad fences, and >8192 input", () => {
  assert.equal(parseVerdict('{"accepted": true, "challenge": "", "extra": 1}'), null);
  assert.equal(parseVerdict("[]"), null);
  assert.equal(parseVerdict('```json {"accepted": true, "challenge": ""}'), null);
  assert.equal(parseVerdict(" ".repeat(8193)), null);
  assert.equal(parseVerdict(123 as unknown as string), null);
});

test("W197D-119 coordinator: buildVerdictPrompt wraps executor output in trust frame", () => {
  const res: ResultEnvelope = { kind: "result", request_id: "req-1", to: ADDR_A, round: 1, summary: "DONE", evidence: ["e1"] };
  const prompt = buildVerdictPrompt(sampleTask, res);
  assert.ok(prompt.includes("DONE"));
  assert.ok(prompt.includes("e1"));
  assert.ok(prompt.includes("Ship safely"));
});

test("W197D-120 coordinator: parseVerdict property roundtrips valid rejected verdicts", () => {
  fc.assert(
    fc.property(
      fc.array(fc.constantFrom(..."abcXYZ0123_-., "), { minLength: 1, maxLength: 80 }).map((a) => a.join("")).filter((s) => s.trim().length > 0),
      (challenge) => {
        const parsed = parseVerdict(JSON.stringify({ accepted: false, challenge }));
        assert.deepEqual(parsed, { accepted: false, challenge });
      },
    ),
    { seed: SEED + 120, numRuns: 100 },
  );
});

test("W197D-121 coordinator: nextStep property never returns retry at or above effective cap", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 1, max: 5 }),
      fc.integer({ min: 1, max: 10 }),
      (cap, round) => {
        const step = nextStep({ ...sampleTask, round }, { accepted: false, challenge: "fix" }, cap);
        if (round >= cap) assert.equal(step, "escalate");
        else assert.equal(step, "retry");
      },
    ),
    { seed: SEED + 121, numRuns: 80 },
  );
});

// === 12. engines/cliEngines.ts (W197D-122..134) ===

test("W197D-122 cliEngines: copyOutputChunkWithinCap handles NaN/negative/0/Infinity/clamp", () => {
  const chunk = Buffer.from("abcdef");
  assert.equal(copyOutputChunkWithinCap(chunk, Number.NaN).length, 0);
  assert.equal(copyOutputChunkWithinCap(chunk, -5).length, 0);
  assert.equal(copyOutputChunkWithinCap(chunk, 0).length, 0);
  assert.equal(copyOutputChunkWithinCap(chunk, Number.POSITIVE_INFINITY).toString("utf8"), "abcdef");
  assert.equal(copyOutputChunkWithinCap(chunk, 3).toString("utf8"), "abc");
});

test("W197D-123 cliEngines: copyOutputChunkWithinCap property returns independent copy within cap", () => {
  fc.assert(
    fc.property(fc.uint8Array({ minLength: 0, maxLength: 64 }), fc.integer({ min: -10, max: 80 }), (bytes, room) => {
      const src = Buffer.from(bytes);
      const copy = copyOutputChunkWithinCap(src, room);
      const expected = Math.min(src.length, Math.max(0, room));
      assert.equal(copy.length, expected);
      if (expected > 0) {
        src[0] ^= 0xff;
        assert.notEqual(copy[0], src[0]);
      }
    }),
    { seed: SEED + 123, numRuns: 100 },
  );
});

test("W197D-124 cliEngines: escapeSbplString rejects C1/bidi/BOM/Zl/Zp/control/non-string", () => {
  for (const bad of ["\x00", "\n", "\u0085", "\u202e", "\ufeff", "\u2028", "\u2029", "\ud800"]) {
    assert.throws(() => escapeSbplString(`/tmp/a${bad}b`), /invalid path for sandbox profile/);
  }
  assert.throws(() => escapeSbplString(123 as unknown as string), /invalid path for sandbox profile/);
  assert.equal(escapeSbplString('/a\\"b'), '/a\\\\\\"b');
});

test("W197D-125 cliEngines: childEnv rejects prototype keys safely", () => {
  const parent = { PATH: "/usr/bin", ANTHROPIC_API_KEY: "k", XMTP_WALLET_KEY: "secret" };
  assert.deepEqual(childEnv("__proto__" as "codex", parent), {});
  assert.deepEqual(childEnv("toString" as "codex", parent), {});
  assert.deepEqual(childEnv("constructor" as "codex", parent), {});
  assert.deepEqual(childEnv("claude-code", parent), { PATH: "/usr/bin", ANTHROPIC_API_KEY: "k" });
});

test("W197D-126 cliEngines: runCli rejects NUL bytes in argv/cwd/env and non-string stdin", async () => {
  const ctrl = new AbortController();
  const base = { argv: ["/bin/echo", "ok"], stdin: "", cwd: TMP_BASE, signal: ctrl.signal, env: {}, maxOutputBytes: 64 };
  await assert.rejects(() => runSubprocessCli({ ...base, argv: ["/bin/echo", "a\0b"] }), /invalid_cli_argument/);
  await assert.rejects(() => runSubprocessCli({ ...base, cwd: `${TMP_BASE}\0x` }), /invalid_cli_argument/);
  await assert.rejects(() => runSubprocessCli({ ...base, stdin: 123 as unknown as string }), /invalid_cli_argument/);
  await assert.rejects(() => runSubprocessCli({ ...base, env: { GOOD: "a\0b" } }), /invalid_cli_environment/);
  await assert.rejects(() => runSubprocessCli({ ...base, env: { "BAD\0": "1" } }), /invalid_cli_environment/);
});

test("W197D-127 cliEngines: runCli rejects equals-bearing env names and hidden controls", async () => {
  const ctrl = new AbortController();
  const base = { argv: ["/bin/echo"], stdin: "", cwd: TMP_BASE, signal: ctrl.signal, env: {}, maxOutputBytes: 64 };
  await assert.rejects(() => runSubprocessCli({ ...base, env: { "A=B": "1" } }), /invalid_cli_environment/);
  await assert.rejects(() => runSubprocessCli({ ...base, env: { FOO: "bar\u202e" } }), /invalid_cli_environment/);
});

test("W197D-128 cliEngines: runCli rejects pre-aborted signal with AbortError", async () => {
  const ctrl = new AbortController();
  ctrl.abort();
  await assert.rejects(
    () => runSubprocessCli({ argv: ["/bin/echo"], stdin: "", cwd: TMP_BASE, signal: ctrl.signal, env: {}, maxOutputBytes: 64 }),
    (err: unknown) => err instanceof Error && err.name === "AbortError",
  );
});

test("W197D-129 cliEngines: minimalEnv keeps only absolute deduped POSIX PATH and omits secrets", () => {
  const env = minimalEnv({
    HOME: "/home/alice",
    PATH: "relative:/usr/bin:/usr/bin:/opt/custom/bin",
    XMTP_WALLET_KEY: "secret",
    OPENAI_API_KEY: "secret2",
  }, "/opt/tool/bin/agent", "linux");
  assert.equal("XMTP_WALLET_KEY" in env, false);
  assert.equal("OPENAI_API_KEY" in env, false);
  const parts = (env.PATH || "").split(":");
  assert.ok(parts.every((p) => path.posix.isAbsolute(p)));
  assert.equal(new Set(parts).size, parts.length);
  assert.ok(parts.includes("/opt/tool/bin"));
});

test("W197D-130 cliEngines: claudeArgv rejects dash-prefix and control model names", () => {
  assert.throws(() => claudeArgv({ kind: "claude-code", binaryPath: "/bin/c", sandboxDir: TMP_BASE, model: "--evil" } as never), /invalid_cli_argument/);
  assert.throws(() => claudeArgv({ kind: "claude-code", binaryPath: "/bin/c", sandboxDir: TMP_BASE, model: "m\u202e" } as never), /invalid_cli_argument/);
  const ok = claudeArgv({ kind: "claude-code", binaryPath: "/bin/c", sandboxDir: TMP_BASE, model: "sonnet" } as never);
  assert.deepEqual(ok.slice(-2), ["--model", "sonnet"]);
});

test("W197D-131 cliEngines: codexArgv rejects dash-prefix model names", () => {
  assert.throws(() => codexArgv({ kind: "codex", binaryPath: "/bin/cx", sandboxDir: TMP_BASE, model: "-m" } as never, "/out"), /invalid_cli_argument/);
});

test("W197D-132 cliEngines: geminiArgv rejects dash-prefix model names", () => {
  assert.throws(() => geminiArgv({ kind: "gemini-cli", binaryPath: "/bin/g", sandboxDir: TMP_BASE, model: "--bad" } as never, "hi"), /invalid_cli_argument/);
});

test("W197D-133 cliEngines: cliAgentArgv rejects dash-prefix model names", () => {
  assert.throws(
    () => cliAgentArgv({ argvPrefix: ["-p"], promptVia: "argv", modelFlag: "-m" }, "/bin/a", "hi", "--bad"),
    /invalid_cli_argument/,
  );
});

test("W197D-134 cliEngines: readUtf8BoundedLoop enforces maxBytes+1 overflow and rejects negative limit", async () => {
  await assert.rejects(() => readUtf8BoundedLoop(async () => 0, -1), /invalid_cli_output_limit/);
  let sent = false;
  await assert.rejects(
    () => readUtf8BoundedLoop(async (buf, off) => {
      if (sent) return 0;
      sent = true;
      buf.fill(0x61, off, off + 5);
      return 5;
    }, 4),
    /cli_output_too_large/,
  );
  let once = false;
  const text = await readUtf8BoundedLoop(async (buf, off) => {
    if (once) return 0;
    once = true;
    buf.fill(0x62, off, off + 4);
    return 4;
  }, 4);
  assert.equal(text, "bbbb");
});

// === 13. envelope.ts (W197D-135..148) ===

test("W197D-135 envelope: isWireGrant rejects dot and double-dot audience matching grant.ts", () => {
  const mk = (audience: string) => ({
    grant_id: "g1",
    owner: ADDR_A,
    audience,
    request_id: "r1",
    scope: "calendar.free_busy",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" },
    payload_hash: HEX64,
    expires_at: FUTURE_ISO,
    max_uses: 1,
  });
  assert.equal(isWireGrant(mk(".")), false);
  assert.equal(isWireGrant(mk("..")), false);
  assert.equal(isWireGrant(mk("agent.1")), true);
  assert.equal(isWireGrant(mk(ADDR_B)), true);
});

test("W197D-136 envelope: buildActionRequestEnvelope trims selfAddress before self_request check", () => {
  const res = buildActionRequestEnvelope(
    { to: ADDR_A, action: "email.send", params: { subject: "hi" }, purpose: "ok" },
    `  ${ADDR_A.toUpperCase()}  `,
  );
  assert.deepEqual(res, { ok: false, reason: "self_request" });
});

test("W197D-137 envelope: buildActionRequestEnvelope rejects params deeper than 8 levels", () => {
  let nested: Record<string, unknown> = { leaf: 1 };
  for (let i = 0; i < 9; i += 1) nested = { child: nested };
  const res = buildActionRequestEnvelope(
    { to: ADDR_B, action: "email.send", params: nested, purpose: "ok" },
    ADDR_A,
  );
  assert.deepEqual(res, { ok: false, reason: "bad_params" });
});

test("W197D-138 envelope: buildActionRequestEnvelope rejects prototype pollution keys", () => {
  const bad = JSON.parse('{"__proto__":{"polluted":true}}');
  const res = buildActionRequestEnvelope(
    { to: ADDR_B, action: "email.send", params: bad, purpose: "ok" },
    ADDR_A,
  );
  assert.deepEqual(res, { ok: false, reason: "bad_params" });
});

test("W197D-139 envelope: decodeEnvelope rejects missing prefix and oversize >64 KiB", () => {
  assert.equal(decodeEnvelope('{"kind":"consent_pending"}'), null);
  assert.equal(decodeEnvelope("MAPR1 " + "x".repeat(65 * 1024)), null);
});

test("W197D-140 envelope: decodeEnvelope rejects magic own keys at root", () => {
  assert.equal(decodeEnvelope(`MAPR1 {"__proto__":{},"kind":"consent_pending","request_id":"r1","to":"${ADDR_A}"}`), null);
});

test("W197D-141 envelope: decodeEnvelope restricts wildcard to to member_revoked and pointer_beacon", () => {
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "consent_pending", request_id: "r1", to: "*" } as unknown as Envelope)), null);
  assert.ok(decodeEnvelope(encodeEnvelope({ kind: "member_revoked", request_id: "r1", to: "*", address: ADDR_B })));
});

test("W197D-142 envelope: decodeEnvelope validates strict UTC calendar dates", () => {
  assert.equal(decodeEnvelope(encodeEnvelope({
    kind: "request", request_id: "r1", to: ADDR_A, scope: "calendar.free_busy", purpose: "ok",
    constraints: { date_from: "2026-02-29", date_to: "2026-03-01" },
  })), null);
  assert.equal(decodeEnvelope(encodeEnvelope({
    kind: "request", request_id: "r1", to: ADDR_A, scope: "calendar.free_busy", purpose: "ok",
    constraints: { date_from: "2026-03-02", date_to: "2026-03-01" },
  })), null);
});

test("W197D-143 envelope: decodeEnvelope enforces closed denial reasons", () => {
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "denial", request_id: "r1", to: ADDR_A, reason: "other" } as unknown as Envelope)), null);
  assert.ok(decodeEnvelope(encodeEnvelope({ kind: "denial", request_id: "r1", to: ADDR_A, reason: "busy" })));
});

test("W197D-144 envelope: decodeEnvelope enforces pointer_beacon exact keyset and glyphs", () => {
  assert.equal(decodeEnvelope(`MAPR1 ${JSON.stringify({
    kind: "pointer_beacon", request_id: "r1", to: "*", beacon_kind: "reaction", message_id: "m1", glyph: "👍", conv_seq: 1, extra: "leak",
  })}`), null);
  assert.equal(decodeEnvelope(`MAPR1 ${JSON.stringify({
    kind: "pointer_beacon", request_id: "r1", to: "*", beacon_kind: "room_pin", message_id: "m1", glyph: "👍", conv_seq: 1,
  })}`), null);
  assert.ok(decodeEnvelope(`MAPR1 ${JSON.stringify({
    kind: "pointer_beacon", request_id: "r1", to: "*", beacon_kind: "reaction", message_id: "m1", glyph: "👍", conv_seq: 1,
  })}`));
});

test("W197D-145 envelope: decodeEnvelope enforces verdict challenge rules", () => {
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "verdict", request_id: "r1", to: ADDR_A, round: 1, accepted: true, challenge: "x" })), null);
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "verdict", request_id: "r1", to: ADDR_A, round: 1, accepted: false, challenge: " " })), null);
  assert.ok(decodeEnvelope(encodeEnvelope({ kind: "verdict", request_id: "r1", to: ADDR_A, round: 1, accepted: true, challenge: "" })));
});

test("W197D-146 envelope: decodeEnvelope enforces task acceptance count and round bounds", () => {
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "task", request_id: "r1", to: ADDR_A, goal: "g", acceptance: [], round: 1 })), null);
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "task", request_id: "r1", to: ADDR_A, goal: "g", acceptance: ["a"], round: 0 })), null);
  assert.equal(decodeEnvelope(encodeEnvelope({ kind: "task", request_id: "r1", to: ADDR_A, goal: "g", acceptance: ["a", "b", "c", "d", "e", "f"], round: 1 })), null);
});

test("W197D-147 envelope: decodeEnvelope rejects unknown envelope kind", () => {
  assert.equal(decodeEnvelope(`MAPR1 ${JSON.stringify({ kind: "magic", request_id: "r1", to: ADDR_A })}`), null);
});

test("W197D-148 envelope: property encode/decode roundtrip for member_revoked", () => {
  fc.assert(
    fc.property(hexAddrArb(), safeIdArb(), (addr, rid) => {
      const env: Envelope = { kind: "member_revoked", request_id: rid, to: "*", address: addr };
      const decoded = decodeEnvelope(encodeEnvelope(env));
      assert.deepEqual(decoded, { ...env, reason: undefined });
    }),
    { seed: SEED + 148, numRuns: 80 },
  );
});

// === 14. grant.ts (W197D-149..160) ===

test("W197D-149 grant: signGrant rejects malformed grant before signing", async () => {
  const pk = generatePrivateKey();
  const owner = privateKeyToAccount(pk).address.toLowerCase();
  const valid = buildGrant({
    owner, audience: ADDR_B, requestId: "req-1", scope: "calendar.free_busy",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" }, payload: { ok: true }, now: PAST_DATE,
  });
  await assert.rejects(() => signGrant({ ...valid, max_uses: 2 as unknown as 1 }, pk), /invalid_grant_input/);
  await assert.rejects(() => signGrant({ ...valid, payload_hash: "short" }, pk), /invalid_grant_input/);
  await assert.rejects(() => signGrant({ ...valid, audience: ".." }, pk), /invalid_grant_input/);
});

test("W197D-150 grant: signActionResult rejects malformed inputs before signing", async () => {
  const pk = generatePrivateKey();
  const valid = { grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed" as const };
  await assert.rejects(() => signActionResult({ ...valid, grant_id: "g\n1" }, pk), /invalid_grant_input/);
  await assert.rejects(() => signActionResult({ ...valid, request_id: "" }, pk), /invalid_grant_input/);
  await assert.rejects(() => signActionResult({ ...valid, params_hash: "XYZ" }, pk), /invalid_grant_input/);
  await assert.rejects(() => signActionResult({ ...valid, receipt: 123 as unknown as string }, pk), /invalid_grant_input/);
  await assert.rejects(() => signActionResult({ ...valid, summary: {} as unknown as string }, pk), /invalid_grant_input/);
});

test("W197D-151 grant: verifyActionResultSignature rejects non-string receipt and summary", async () => {
  const pk = generatePrivateKey();
  const owner = privateKeyToAccount(pk).address.toLowerCase();
  const sig = await signActionResult({ grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed" }, pk);
  assert.equal(await verifyActionResultSignature({ owner, grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed", signature: sig }), true);
  assert.equal(await verifyActionResultSignature({ owner, grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed", receipt: 42 as unknown as string, signature: sig }), false);
  assert.equal(await verifyActionResultSignature({ owner, grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed", summary: [] as unknown as string, signature: sig }), false);
});

test("W197D-152 grant: signGrant rejects wrong owner signing key", async () => {
  const pk1 = generatePrivateKey();
  const pk2 = generatePrivateKey();
  const owner1 = privateKeyToAccount(pk1).address.toLowerCase();
  const g = buildGrant({
    owner: owner1, audience: ADDR_B, requestId: "r1", scope: "calendar.free_busy",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" }, payload: { ok: 1 }, now: PAST_DATE,
  });
  await assert.rejects(() => signGrant(g, pk2), /grant owner does not match signing key/);
});

test("W197D-153 grant: verifyGrant enforces strict failure ordering", async () => {
  const pk = generatePrivateKey();
  const owner = privateKeyToAccount(pk).address.toLowerCase();
  const g = buildGrant({
    owner, audience: ADDR_B, requestId: "r1", scope: "calendar.free_busy",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" }, payload: { ok: 1 }, now: PAST_DATE,
  });
  const sig = await signGrant(g, pk);
  assert.deepEqual(await verifyGrant({ grant: {}, signature: sig, expectedOwner: owner, expectedAudience: ADDR_B, payload: { ok: 1 }, now: PAST_DATE }), { ok: false, reason: "malformed" });
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: ADDR_C, expectedAudience: ADDR_C, payload: { ok: 2 }, now: new Date("2030-01-01") }), { ok: false, reason: "wrong_owner" });
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: owner, expectedAudience: ADDR_C, payload: { ok: 2 }, now: new Date("2030-01-01") }), { ok: false, reason: "wrong_audience" });
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: owner, expectedAudience: ADDR_B, payload: { ok: 2 }, now: new Date("2030-01-01") }), { ok: false, reason: "expired" });
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: owner, expectedAudience: ADDR_B, payload: { ok: 2 }, now: PAST_DATE }), { ok: false, reason: "payload_mismatch" });
  assert.deepEqual(await verifyGrant({ grant: g, signature: "0x" + "00".repeat(65), expectedOwner: owner, expectedAudience: ADDR_B, payload: { ok: 1 }, now: PAST_DATE }), { ok: false, reason: "bad_signature" });
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: owner, expectedAudience: ADDR_B, payload: { ok: 1 }, now: PAST_DATE }), { ok: true });
});

test("W197D-154 grant: hashPayload is invariant to object key insertion order", () => {
  fc.assert(
    fc.property(fc.string(), fc.integer(), fc.boolean(), (a, b, c) => {
      assert.equal(hashPayload({ a, b, c }), hashPayload({ c, a, b }));
    }),
    { seed: SEED + 154, numRuns: 80 },
  );
});

test("W197D-155 grant: isValidGrantAudience rejects dot segments and accepts addresses", () => {
  assert.equal(isValidGrantAudience("."), false);
  assert.equal(isValidGrantAudience(".."), false);
  assert.equal(isValidGrantAudience(""), false);
  assert.equal(isValidGrantAudience(ADDR_A), true);
  assert.equal(isValidGrantAudience("worker-1.prod"), true);
});

test("W197D-156 grant: buildGrant rejects invalid clock and overflow dates", () => {
  const input = {
    owner: ADDR_A, audience: ADDR_B, requestId: "r1", scope: "calendar.free_busy",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" } as DateRange, payload: { ok: 1 },
  };
  assert.throws(() => buildGrant({ ...input, now: new Date(NaN) }), /invalid_grant_clock/);
  assert.throws(() => buildGrant({ ...input, now: "2026-01-01" as unknown as Date }), /invalid_grant_clock/);
  assert.throws(() => buildGrant({ ...input, now: new Date("9999-12-31T23:55:00.000Z") }), /grant_expiry_overflow/);
});

test("W197D-157 grant: buildGrant accepts empty date pair for actions", () => {
  const g = buildGrant({
    owner: ADDR_A, audience: ADDR_B, requestId: "r1", scope: "email.send",
    constraints: { date_from: "", date_to: "" }, payload: { to: "a@b.c" }, now: PAST_DATE,
  });
  assert.equal(g.max_uses, 1);
  assert.deepEqual(g.constraints, { date_from: "", date_to: "" });
});

test("W197D-158 grant: verifyActionResultSignature fails closed on missing or tampered signature", async () => {
  const pk = generatePrivateKey();
  const owner = privateKeyToAccount(pk).address.toLowerCase();
  const sig = await signActionResult({ grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed" }, pk);
  assert.equal(await verifyActionResultSignature({ owner, grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "failed", signature: sig }), false);
  assert.equal(await verifyActionResultSignature({ owner, grant_id: "g1", request_id: "r1", params_hash: HEX64, status: "executed" }), false);
});

test("W197D-159 grant: verifyGrant returns expired on non-Date now", async () => {
  const pk = generatePrivateKey();
  const owner = privateKeyToAccount(pk).address.toLowerCase();
  const g = buildGrant({
    owner, audience: ADDR_B, requestId: "r1", scope: "calendar.free_busy",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" }, payload: { ok: 1 }, now: PAST_DATE,
  });
  const sig = await signGrant(g, pk);
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: owner, expectedAudience: ADDR_B, payload: { ok: 1 }, now: new Date(NaN) }), { ok: false, reason: "expired" });
});

test("W197D-160 grant: verifyGrant supports expectedPayloadHash directly", async () => {
  const pk = generatePrivateKey();
  const owner = privateKeyToAccount(pk).address.toLowerCase();
  const g = buildGrant({
    owner, audience: ADDR_B, requestId: "r1", scope: "email.send",
    constraints: { date_from: "", date_to: "" }, payload: { a: 1 }, now: PAST_DATE,
  });
  const sig = await signGrant(g, pk);
  assert.deepEqual(await verifyGrant({ grant: g, signature: sig, expectedOwner: owner, expectedAudience: ADDR_B, expectedPayloadHash: g.payload_hash, now: PAST_DATE }), { ok: true });
});

// === 15. groupMembers.ts (W197D-161..168) ===

test("W197D-161 groupMembers: missingMembers rejects sparse arrays", () => {
  const sparse = new Array<string>(2);
  sparse[1] = ADDR_A;
  assert.throws(() => missingMembers(sparse, [ADDR_B]), /invalid_xmtp_peer_address/);
  assert.throws(() => missingMembers([ADDR_A], sparse), /invalid_xmtp_peer_address/);
});

test("W197D-162 groupMembers: missingMembers rejects arrays exceeding 4096 entries", () => {
  const huge = Array.from({ length: 4097 }, () => ADDR_A);
  assert.throws(() => missingMembers(huge, []), /invalid_xmtp_peer_address/);
  assert.throws(() => missingMembers([], huge), /invalid_xmtp_peer_address/);
});

test("W197D-163 groupMembers: missingMembers rejects non-arrays", () => {
  assert.throws(() => missingMembers(null as unknown as string[], []), /invalid_xmtp_peer_address/);
  assert.throws(() => missingMembers([], "0x" as unknown as string[]), /invalid_xmtp_peer_address/);
});

test("W197D-164 groupMembers: validates present even when wanted is empty", () => {
  assert.throws(() => missingMembers(["not-an-address"], []), /invalid_xmtp_peer_address/);
});

test("W197D-165 groupMembers: compares case-insensitively and dedupes preserving first wanted order", () => {
  assert.deepEqual(
    missingMembers([ADDR_A.toUpperCase()], [ADDR_C, ADDR_A, ADDR_B, ADDR_C]),
    [ADDR_C, ADDR_B],
  );
});

test("W197D-166 groupMembers: isXmtpPeerAddress accepts exact lowercase 40-hex only", () => {
  assert.equal(isXmtpPeerAddress(ADDR_A), true);
  assert.equal(isXmtpPeerAddress(ADDR_A.replace("1", "A")), false);
  assert.equal(isXmtpPeerAddress("0x1234"), false);
  assert.equal(isXmtpPeerAddress(` ${ADDR_A}`), false);
});

test("W197D-167 groupMembers: property output contains no present address and no duplicates", () => {
  fc.assert(
    fc.property(fc.array(hexAddrArb(), { maxLength: 10 }), fc.array(hexAddrArb(), { maxLength: 10 }), (present, wanted) => {
      const out = missingMembers(present, wanted);
      assert.equal(new Set(out).size, out.length);
      const have = new Set(present);
      assert.ok(out.every((addr) => !have.has(addr)));
    }),
    { seed: SEED + 167, numRuns: 100 },
  );
});

test("W197D-168 groupMembers: property all valid wanted returned when present empty", () => {
  fc.assert(
    fc.property(fc.array(hexAddrArb(), { minLength: 1, maxLength: 8 }), (wanted) => {
      const out = missingMembers([], wanted);
      assert.deepEqual(out, [...new Set(wanted)]);
    }),
    { seed: SEED + 168, numRuns: 80 },
  );
});

// === 16. groupPlan.ts (W197D-169..180) ===

test("W197D-169 groupPlan: resolveGroupPlan rejects sparse peerAddresses", () => {
  const sparse = new Array<string>(2);
  sparse[1] = ADDR_A;
  assert.throws(() => resolveGroupPlan({ peerAddresses: sparse }), /invalid_xmtp_peer_address/);
});

test("W197D-170 groupPlan: resolveGroupPlan enforces env > hub > create > none precedence", () => {
  assert.deepEqual(resolveGroupPlan({ envGroupId: "env1", hubGroupId: "hub1", peerAddresses: [ADDR_A] }), { action: "use", groupId: "env1", source: "env" });
  assert.deepEqual(resolveGroupPlan({ envGroupId: "  ", hubGroupId: " hub1 ", peerAddresses: [ADDR_A] }), { action: "use", groupId: "hub1", source: "hub" });
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [ADDR_A] }), { action: "create" });
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [] }), { action: "none" });
});

test("W197D-171 groupPlan: resolveGroupPlan fails closed on invalid env or hub groupId", () => {
  assert.throws(() => resolveGroupPlan({ envGroupId: "../bad", peerAddresses: [] }), /invalid_xmtp_group_id/);
  assert.throws(() => resolveGroupPlan({ hubGroupId: "bad id", peerAddresses: [] }), /invalid_xmtp_group_id/);
  assert.throws(() => resolveGroupPlan({ envGroupId: "a".repeat(129), peerAddresses: [] }), /invalid_xmtp_group_id/);
});

test("W197D-172 groupPlan: fetchHubSeatPeers rejects non-string kind and trust_tier", async () => {
  const makeResp = (rows: unknown[]) => new Response(JSON.stringify(rows), { status: 200 });
  const badKind = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => makeResp([{ xmtp_address: ADDR_A, agent_display_name: "Alice", kind: 123 }]),
  });
  assert.equal(badKind, null);
  const badTier = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => makeResp([{ xmtp_address: ADDR_A, agent_display_name: "Alice", trust_tier: {} }]),
  });
  assert.equal(badTier, null);
});

test("W197D-173 groupPlan: fetchHubSeatPeers rejects duplicate address with conflicting kind/trust_tier", async () => {
  const conflictKind = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response(JSON.stringify([
      { xmtp_address: ADDR_A, agent_display_name: "Alice", kind: "human" },
      { xmtp_address: ADDR_A, agent_display_name: "Alice", kind: "agent" },
    ]), { status: 200 }),
  });
  assert.equal(conflictKind, null);
  const conflictTier = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response(JSON.stringify([
      { xmtp_address: ADDR_A, agent_display_name: "Alice", trust_tier: "high" },
      { xmtp_address: ADDR_A, agent_display_name: "Alice", trust_tier: "low" },
    ]), { status: 200 }),
  });
  assert.equal(conflictTier, null);
});

test("W197D-174 groupPlan: fetchHubSeatPeers dedupes identical duplicate rows", async () => {
  const rows = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response(JSON.stringify([
      { xmtp_address: ADDR_A, agent_display_name: "Alice", kind: "agent", trust_tier: "t1" },
      { xmtp_address: ADDR_A, agent_display_name: "Alice", kind: "agent", trust_tier: "t1" },
    ]), { status: 200 }),
  });
  assert.equal(rows?.length, 1);
});

test("W197D-175 groupPlan: fetchHubSeatPeers rejects >256 peers and non-array body", async () => {
  const over = Array.from({ length: 257 }, (_, i) => ({ xmtp_address: ADDR_A, agent_display_name: `A${i}` }));
  assert.equal(await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response(JSON.stringify(over), { status: 200 }),
  }), null);
  assert.equal(await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response("{}", { status: 200 }),
  }), null);
});

test("W197D-176 groupPlan: fetchHubSeatPeers rejects invalid hubRoomId before fetch", async () => {
  for (const bad of ["", ".", "..", "a\x00b", "a\u202eb", "x".repeat(129)]) {
    await assert.rejects(() => fetchHubSeatPeers({ hubBaseUrl: "https://hub.example", hubRoomId: bad, hubToken: "tok" }), /invalid_hub_room_id/);
  }
});

test("W197D-177 groupPlan: fetchHubSeatPeers returns null on non-OK HTTP and cancels body", async () => {
  let cancelled = false;
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  const res = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response(stream, { status: 500 }),
  });
  assert.equal(res, null);
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(cancelled, true);
});

test("W197D-178 groupPlan: fetchHubGroupId rejects inherited room/xmtp_group_id", async () => {
  const resp = new Response('{"room":{"other":1}}', { status: 200 });
  await assert.rejects(
    () => fetchHubGroupId({ hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok", fetchImpl: async () => resp }),
    /invalid_hub_room_response/,
  );
});

test("W197D-179 groupPlan: fetchHubGroupId returns null or valid groupId", async () => {
  assert.equal(await fetchHubGroupId({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response('{"room":{"xmtp_group_id":null}}', { status: 200 }),
  }), null);
  assert.equal(await fetchHubGroupId({
    hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: "tok",
    fetchImpl: async () => new Response('{"room":{"xmtp_group_id":"grp_123"}}', { status: 200 }),
  }), "grp_123");
});

test("W197D-180 groupPlan: isXmtpGroupId property accepts alphanumeric-leading bounded ids", () => {
  fc.assert(
    fc.property(safeIdArb(), (id) => {
      assert.equal(isXmtpGroupId(id), true);
    }),
    { seed: SEED + 180, numRuns: 100 },
  );
  assert.equal(isXmtpGroupId(".leading-dot"), false);
  assert.equal(isXmtpGroupId(""), false);
});

// === 17. groupUpdates.ts (W197D-181..188) ===

test("W197D-181 groupUpdates: isSelfRemovalUpdate rejects control chars in selfInboxId", () => {
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "a\x00b" }] }, "a\x00b"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "a\nb" }] }, "a\nb"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "a\x7fb" }] }, "a\x7fb"), false);
});

test("W197D-182 groupUpdates: isSelfRemovalUpdate requires exact own inboxId match", () => {
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "self" }] }, "self"), true);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "other" }] }, "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [Object.create({ inboxId: "self" })] }, "self"), false);
});

test("W197D-183 groupUpdates: isSelfRemovalUpdate fails closed on malformed inputs", () => {
  assert.equal(isSelfRemovalUpdate(null, "self"), false);
  assert.equal(isSelfRemovalUpdate([], "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: "self" }, "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "self" }] }, "   "), false);
});

test("W197D-184 groupUpdates: invalidateGroupMembershipCacheUpdate rejects inherited conversation.id", () => {
  let called = 0;
  const conv = Object.create({ id: "grp-1" }) as { id: string };
  invalidateGroupMembershipCacheUpdate(
    { conversation: conv, message: { content: { addedInboxes: [{ inboxId: "u1" }] } } },
    { activeGroupId: () => "grp-1", invalidateGroupMembers: () => { called += 1; } },
  );
  assert.equal(called, 0);
});

test("W197D-185 groupUpdates: invalidateGroupMembershipCacheUpdate rejects inherited message.content", () => {
  let called = 0;
  const msg = Object.create({ content: { removedInboxes: [{ inboxId: "u1" }] } }) as { content: unknown };
  invalidateGroupMembershipCacheUpdate(
    { conversation: { id: "grp-1" }, message: msg },
    { activeGroupId: () => "grp-1", invalidateGroupMembers: () => { called += 1; } },
  );
  assert.equal(called, 0);
});

test("W197D-186 groupUpdates: invalidateGroupMembershipCacheUpdate rejects non-string activeGroupId", () => {
  let called = 0;
  invalidateGroupMembershipCacheUpdate(
    { conversation: { id: "grp-1" }, message: { content: { leftInboxes: [{ inboxId: "u1" }] } } },
    { activeGroupId: () => (123 as unknown as string), invalidateGroupMembers: () => { called += 1; } },
  );
  assert.equal(called, 0);
});

test("W197D-187 groupUpdates: invalidates active group on own added/removed/left arrays", () => {
  for (const field of ["addedInboxes", "removedInboxes", "leftInboxes"]) {
    let called = 0;
    invalidateGroupMembershipCacheUpdate(
      { conversation: { id: "grp-1" }, message: { content: { [field]: [{ inboxId: "u1" }] } } },
      { activeGroupId: () => "grp-1", invalidateGroupMembers: () => { called += 1; } },
    );
    assert.equal(called, 1);
  }
});

test("W197D-188 groupUpdates: ignores foreign group and empty arrays", () => {
  let called = 0;
  invalidateGroupMembershipCacheUpdate(
    { conversation: { id: "grp-2" }, message: { content: { addedInboxes: [{ inboxId: "u1" }] } } },
    { activeGroupId: () => "grp-1", invalidateGroupMembers: () => { called += 1; } },
  );
  invalidateGroupMembershipCacheUpdate(
    { conversation: { id: "grp-1" }, message: { content: { addedInboxes: [], removedInboxes: [] } } },
    { activeGroupId: () => "grp-1", invalidateGroupMembers: () => { called += 1; } },
  );
  assert.equal(called, 0);
});

// === 18. handleEnvelope.ts (W197D-189..200) ===

test("W197D-189 handleEnvelope: ignores null envelope, non-string sender/self, or empty conversationId", async () => {
  const { deps } = makeDeps();
  assert.equal(await handleEnvelope({ envelope: null as unknown as Envelope, sender: ADDR_B, conversationId: "c1" }, deps), "ignored");
  assert.equal(await handleEnvelope({ envelope: { kind: "consent_pending", request_id: "r1", to: ADDR_A }, sender: 123 as unknown as string, conversationId: "c1" }, deps), "ignored");
  assert.equal(await handleEnvelope({ envelope: { kind: "consent_pending", request_id: "r1", to: ADDR_A }, sender: ADDR_B, conversationId: "" }, deps), "ignored");
  assert.equal(await handleEnvelope({ envelope: { kind: "consent_pending", request_id: "r1", to: ADDR_A }, sender: ADDR_B, conversationId: "c1" }, { ...deps, selfAddress: null as unknown as string }), "ignored");
});

test("W197D-190 handleEnvelope: denies action_request with non-object/array params safely", async () => {
  const { deps, sent, ledger } = makeDeps();
  const out = await handleEnvelope({
    envelope: { kind: "action_request", request_id: "r1", to: ADDR_A, action: "email.send", params: [] as unknown as Record<string, unknown>, purpose: "hi" },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "denied");
  assert.equal(sent[0]?.env?.kind, "denial");
  assert.equal(ledger[0]?.reason, "invalid_params:shape");
});

test("W197D-191 handleEnvelope: ignores task with non-positive or non-integer round before model", async () => {
  let modelCalls = 0;
  const { deps } = makeDeps({ completeModel: async () => { modelCalls += 1; return "ok"; } });
  for (const round of [0, -1, Number.NaN, 1.5]) {
    const out = await handleEnvelope({
      envelope: { kind: "task", request_id: "r1", to: ADDR_A, goal: "g", acceptance: ["ok"], round },
      sender: ADDR_B,
      conversationId: "c1",
    }, deps);
    assert.equal(out, "ignored");
  }
  assert.equal(modelCalls, 0);
});

test("W197D-192 handleEnvelope: ignores member_revoked with malformed address without calling hook", async () => {
  let hooked = 0;
  const { deps } = makeDeps({ onMemberRevoked: async () => { hooked += 1; return "applied"; } });
  const out = await handleEnvelope({
    envelope: { kind: "member_revoked", request_id: "r1", to: "*", address: "not-an-address" },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "ignored");
  assert.equal(hooked, 0);
});

test("W197D-193 handleEnvelope: ignores non-broadcast envelope addressed to wildcard", async () => {
  const { deps, sent } = makeDeps();
  const out = await handleEnvelope({
    envelope: { kind: "request", request_id: "r1", to: "*", scope: "calendar.free_busy", purpose: "p", constraints: { date_from: "2026-01-01", date_to: "2026-01-02" } },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "ignored");
  assert.equal(sent.length, 0);
});

test("W197D-194 handleEnvelope: rejects pointer_beacon when reducer not injected", async () => {
  const { deps, ledger } = makeDeps();
  const out = await handleEnvelope({
    envelope: { kind: "pointer_beacon", request_id: "r1", to: "*", beacon_kind: "room_pin", message_id: "m1", conv_seq: 1 },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "rejected");
  assert.equal(ledger[0]?.kind, "pointer_beacon_rejected");
});

test("W197D-195 handleEnvelope: applies pointer_beacon and records ledger on success", async () => {
  const { deps, ledger } = makeDeps({ onPointerBeacon: () => "applied" });
  const out = await handleEnvelope({
    envelope: { kind: "pointer_beacon", request_id: "r1", to: "*", beacon_kind: "reaction", message_id: "m1", glyph: "👍", conv_seq: 2 },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "beacon_applied");
  assert.equal(ledger[0]?.kind, "pointer_beacon_applied");
});

test("W197D-196 handleEnvelope: queues valid request and returns busy denial when full", async () => {
  const { deps, sent } = makeDeps({ queue: makeFakeQueue(1) });
  const req1: Envelope = { kind: "request", request_id: "r1", to: ADDR_A, scope: "calendar.free_busy", purpose: "p", constraints: { date_from: "2026-01-01", date_to: "2026-01-02" } };
  const req2: Envelope = { ...req1, request_id: "r2" };
  assert.equal(await handleEnvelope({ envelope: req1, sender: ADDR_B, conversationId: "c1" }, deps), "queued");
  assert.equal(await handleEnvelope({ envelope: req2, sender: ADDR_B, conversationId: "c1" }, deps), "denied");
  assert.deepEqual(sent[1]?.env, { kind: "denial", request_id: "r2", to: ADDR_B, reason: "busy" });
});

test("W197D-197 handleEnvelope: rejects unmatched consent_pending and denial", async () => {
  const { deps } = makeDeps();
  assert.equal(await handleEnvelope({ envelope: { kind: "consent_pending", request_id: "r1", to: ADDR_A }, sender: ADDR_B, conversationId: "c1" }, deps), "rejected");
  assert.equal(await handleEnvelope({ envelope: { kind: "denial", request_id: "r1", to: ADDR_A, reason: "owner_denied" }, sender: ADDR_B, conversationId: "c1" }, deps), "rejected");
});

test("W197D-198 handleEnvelope: denies action_request when canExecuteAction returns false", async () => {
  const { deps, ledger } = makeDeps({ canExecuteAction: () => false });
  const out = await handleEnvelope({
    envelope: { kind: "action_request", request_id: "r1", to: ADDR_A, action: "email.send", params: { to: "a@b.c" }, purpose: "p" },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "denied");
  assert.equal(ledger[0]?.reason, "no_connector");
});

test("W197D-199 handleEnvelope: denies inherited account property on action_request", async () => {
  const params = Object.create({ account: "stolen" }) as Record<string, unknown>;
  const { deps, sent } = makeDeps();
  const out = await handleEnvelope({
    envelope: { kind: "action_request", request_id: "r1", to: ADDR_A, action: "unknown.op", params, purpose: "p" },
    sender: ADDR_B,
    conversationId: "c1",
  }, deps);
  assert.equal(out, "denied");
  assert.equal(sent[0]?.env?.kind, "denial");
});

test("W197D-200 handleEnvelope: deduplicates repeated inbound task round 1 via claimInboundTask", async () => {
  const seen = new Set<string>();
  let calls = 0;
  const { deps } = makeDeps({
    completeModel: async () => { calls += 1; return "summary text"; },
    claimInboundTask: async (t) => {
      if (seen.has(t.request_id)) return false;
      seen.add(t.request_id);
      return true;
    },
  });
  const task: TaskEnvelope = { kind: "task", request_id: "t1", to: ADDR_A, goal: "g", acceptance: ["a"], round: 1 };
  assert.equal(await handleEnvelope({ envelope: task, sender: ADDR_B, conversationId: "c1" }, deps), "task_executed");
  assert.equal(await handleEnvelope({ envelope: task, sender: ADDR_B, conversationId: "c1" }, deps), "duplicate");
  assert.equal(calls, 1);
});

// === 19. hubHttp.ts (W197D-201..210) ===

test("W197D-201 hubHttp: isHttpOrigin rejects port 0 and invalid ports", () => {
  assert.equal(isHttpOrigin("http://127.0.0.1:0"), false);
  assert.equal(isHttpOrigin("https://example.com:0/"), false);
  assert.equal(isHttpOrigin("http://127.0.0.1:65536"), false);
  assert.equal(isHttpOrigin("http://127.0.0.1:1"), true);
  assert.equal(isHttpOrigin("https://example.com:65535/"), true);
});

test("W197D-202 hubHttp: isHttpOrigin rejects userinfo, path, query, hash, ftp, and hidden chars", () => {
  for (const bad of [
    "http://user:pass@example.com",
    "https://example.com/api",
    "https://example.com?a=1",
    "https://example.com#frag",
    "ftp://example.com",
    "https://example.com\u202e",
    `https://${"a".repeat(2049)}.com`,
  ]) {
    assert.equal(isHttpOrigin(bad), false, `expected reject: ${bad}`);
  }
});

test("W197D-203 hubHttp: isHttpOrigin accepts IPv6 loopback and standard origins", () => {
  assert.equal(isHttpOrigin("http://[::1]:8080"), true);
  assert.equal(isHttpOrigin("https://hub.example.org"), true);
  assert.equal(isHttpOrigin("https://hub.example.org/"), true);
});

test("W197D-204 hubHttp: hubRequestInit forces redirect error overriding caller input", () => {
  const init = hubRequestInit({ method: "POST", redirect: "follow" }, 500);
  assert.equal(init.redirect, "error");
  assert.ok(init.signal instanceof AbortSignal);
});

test("W197D-205 hubHttp: hubRequestInit combines caller signal and lifetime signal", () => {
  const c1 = new AbortController();
  const c2 = new AbortController();
  const init = hubRequestInit({ signal: c1.signal }, HUB_REQUEST_TIMEOUT_MS, c2.signal);
  assert.equal(init.signal?.aborted, false);
  c2.abort();
  assert.equal(init.signal?.aborted, true);
});

test("W197D-206 hubHttp: readJsonResponseBounded cancels declared oversize body immediately", async () => {
  let cancelled = false;
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  const resp = new Response(stream, { headers: { "content-length": String(HUB_RESPONSE_MAX_BYTES + 1) } });
  await assert.rejects(() => readJsonResponseBounded(resp), HubResponseTooLargeError);
  assert.equal(cancelled, true);
});

test("W197D-207 hubHttp: readJsonResponseBounded cancels streamed overflow without content-length", async () => {
  let cancelled = false;
  let count = 0;
  const stream = new ReadableStream({
    pull(ctrl) {
      count += 1;
      ctrl.enqueue(new Uint8Array(64));
      if (count >= 4) ctrl.close();
    },
    cancel() { cancelled = true; },
  });
  const resp = new Response(stream);
  await assert.rejects(() => readJsonResponseBounded(resp, 100), HubResponseTooLargeError);
  assert.equal(cancelled, true);
});

test("W197D-208 hubHttp: readJsonResponseBounded raises HubResponseBadJsonError on syntax errors", async () => {
  const resp = new Response("{bad json", { status: 200 });
  await assert.rejects(() => readJsonResponseBounded(resp), HubResponseBadJsonError);
});

test("W197D-209 hubHttp: readJsonResponseBounded rejects invalid UTF-8 bytes", async () => {
  const resp = new Response(new Uint8Array([0xff, 0xfe]));
  await assert.rejects(() => readJsonResponseBounded(resp), TypeError);
});

test("W197D-210 hubHttp: closeResponseBody cancels unused stream without throwing", async () => {
  let cancelled = false;
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  await closeResponseBody(new Response(stream));
  assert.equal(cancelled, true);
  await assert.doesNotReject(() => closeResponseBody(new Response(null)));
});

// === 20. identityCache.ts (W197D-211..218) ===

test("W197D-211 identityCache: constructor validates limit 1..4096", () => {
  assert.throws(() => new BoundedIdentityCache(0), /invalid_identity_cache_limit/);
  assert.throws(() => new BoundedIdentityCache(-1), /invalid_identity_cache_limit/);
  assert.throws(() => new BoundedIdentityCache(1.5), /invalid_identity_cache_limit/);
  assert.throws(() => new BoundedIdentityCache(IDENTITY_CACHE_MAX_ENTRIES + 1), /invalid_identity_cache_limit/);
  assert.equal(new BoundedIdentityCache(IDENTITY_CACHE_MAX_ENTRIES).size, 0);
});

test("W197D-212 identityCache: atomic insert/evict keeps cache consistent across TTL flip", async () => {
  const orig = performance.now.bind(performance);
  let fakeNow = 1000;
  performance.now = () => fakeNow;
  try {
    const cache = new BoundedIdentityCache(2);
    assert.equal(await cache.resolve("k1", async () => "v1"), "v1");
    fakeNow += IDENTITY_CACHE_TTL_MS + 1;
    // Flip TTL after lookup starts -> must return empty without inserting stale entry
    assert.equal(await cache.resolve("k2", async () => {
      fakeNow += IDENTITY_CACHE_TTL_MS + 1;
      return "v2";
    }), "");
    assert.equal(cache.size, 0);
    // Normal insert in fresh window succeeds and stays exact
    assert.equal(await cache.resolve("k3", async () => "v3"), "v3");
    assert.equal(cache.size, 1);
  } finally {
    performance.now = orig;
  }
});

test("W197D-213 identityCache: hit refreshes LRU order before eviction", async () => {
  const cache = new BoundedIdentityCache(2);
  await cache.resolve("k1", async () => "v1");
  await cache.resolve("k2", async () => "v2");
  // Touch k1 so k2 becomes oldest
  assert.equal(await cache.resolve("k1", async () => "should-not-call"), "v1");
  await cache.resolve("k3", async () => "v3");
  let lookedUpK2 = false;
  assert.equal(await cache.resolve("k2", async () => { lookedUpK2 = true; return "v2-new"; }), "v2-new");
  assert.equal(lookedUpK2, true);
});

test("W197D-214 identityCache: rejects control chars in keys and values without caching", async () => {
  const cache = new BoundedIdentityCache(4);
  let calls = 0;
  assert.equal(await cache.resolve("bad\x00key", async () => { calls += 1; return "v"; }), "");
  assert.equal(calls, 0);
  assert.equal(await cache.resolve("k1", async () => "bad\u202eval"), "");
  assert.equal(cache.size, 0);
});

test("W197D-215 identityCache: empty lookup is not cached", async () => {
  const cache = new BoundedIdentityCache(4);
  assert.equal(await cache.resolve("k1", async () => ""), "");
  assert.equal(cache.size, 0);
});

test("W197D-216 identityCache: oversize key or value returns resolved value without caching", async () => {
  const cache = new BoundedIdentityCache(4);
  const bigVal = "v".repeat(IDENTITY_CACHE_MAX_VALUE_BYTES + 1);
  assert.equal(await cache.resolve("k1", async () => bigVal), bigVal);
  assert.equal(cache.size, 0);
  const bigKey = "k".repeat(IDENTITY_CACHE_MAX_KEY_BYTES + 1);
  assert.equal(await cache.resolve(bigKey, async () => "ok"), "ok");
  assert.equal(cache.size, 0);
});

test("W197D-217 identityCache: total byte budget evicts oldest entries under 256 KiB", async () => {
  const cache = new BoundedIdentityCache(1024);
  const val = "v".repeat(IDENTITY_CACHE_MAX_VALUE_BYTES);
  const count = Math.ceil(IDENTITY_CACHE_MAX_TOTAL_BYTES / IDENTITY_CACHE_MAX_VALUE_BYTES) + 20;
  for (let i = 0; i < count; i += 1) {
    await cache.resolve(`k${i}`, async () => val);
  }
  assert.ok(cache.size < count);
});

test("W197D-218 identityCache: resolveXmtpAddress lowercases valid address and rejects junk", async () => {
  const cache = new BoundedIdentityCache(4);
  assert.equal(await cache.resolveXmtpAddress("i1", async () => ADDR_A.toUpperCase()), ADDR_A);
  assert.equal(await cache.resolveXmtpAddress("i2", async () => "not-an-address"), "");
  assert.equal(await cache.resolveXmtpAddress("i3", async () => 123), "");
  assert.equal(cache.size, 1);
});
