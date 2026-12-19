import assert from "node:assert/strict";
import { chmod, link, lstat, mkdir, open, readFile, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { assertNoSymlinkWithin, atomicEditTextFile, MAX_CONFIG_BYTES, readConfigHandleBounded } from "../configWrite/atomic.ts";
import { hasConfigControlChars } from "../configWrite/controlChars.ts";
import { jsonHasManagedServer, removeJsonServer, upsertJsonServer } from "../configWrite/jsonConfig.ts";
import { removeTomlServer, tomlHasManagedServer, upsertTomlServer } from "../configWrite/tomlConfig.ts";
import { removeYamlServer, upsertYamlServer, yamlHasManagedServer } from "../configWrite/yamlConfig.ts";
import { ConfigWriteError } from "../configWrite/types.ts";
import { validateActionParams, validateGmailSendParams } from "../connectors/actionSchemas.ts";
import { buildRawMessage, GmailSendConnector } from "../connectors/gmailSend.ts";
import { usableToken } from "../connectors/googleCredential.ts";
import { LocalCalendarConnector } from "../connectors/localCalendar.ts";
import { excerpt, redactSecrets } from "../connectors/redact.ts";
import { findConnector } from "../connectors/registry.ts";
import type { Connector } from "../connectors/types.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { dedupeSearchDirs, detectAssistants, MAX_ASSISTANT_SEARCH_DIRS } from "../helper/detectedAssistants.ts";
import { deriveTrayState, HEARTBEAT_OFFLINE_THRESHOLD_SECONDS } from "../helper/trayState.ts";
import { filterOutbound } from "../outboundFilter.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { resolveWhitelistedPath } from "../personalAgents/detect.ts";
import { homePath } from "../personalAgents/types.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY, PERSONAL_AGENT_SPECS } from "../personalAgents/specs.ts";
import { RevocationDedup, RevocationRetries } from "../revocations.ts";
import { GroupMemberCache, isSenderAuthorized, parseAllowedSenders } from "../senderPolicy.ts";
import { boundedUtf8, trustFrame } from "../trustFrame.ts";
import { decideReply } from "../turnPolicy.ts";
import { ethAddress, hexText, propertySeed, stringOf, unicodeText, withTmp } from "./propertyTestUtils.ts";

const RUNS = 30;
const SEED_BASE = propertySeed(18600);
const seatSuffixArb = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789_-"), { minLength: 1, maxLength: 14 });
const seatNameArb = seatSuffixArb.map((s) => `parlor-${s}`);
const safeWordArb = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789_"), { minLength: 1, maxLength: 12 });
const safeKeyArb = safeWordArb.filter((k) => k !== "__proto__" && k !== "constructor" && k !== "prototype");
const emailLocalAtomArb = fc.array(
  stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789!#$%&'*+/=?^_`{|}~-"), { minLength: 1, maxLength: 6 }),
  { minLength: 1, maxLength: 3 }
).map((parts) => parts.join("."));
const validEmailArb = fc.tuple(
  emailLocalAtomArb,
  stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789"), { minLength: 2, maxLength: 10 }),
  fc.constantFrom("com", "org", "net", "io", "dev")
).map(([local, domain, tld]) => `${local}@${domain}.${tld}`);

function expectConfigError(fn: () => unknown, code: string): void {
  assert.throws(fn, (err: unknown) => err instanceof ConfigWriteError && err.code === code);
}

async function expectConfigErrorAsync(fn: () => Promise<unknown>, code: string): Promise<void> {
  await assert.rejects(fn, (err: unknown) => err instanceof ConfigWriteError && err.code === code);
}

// ---------------------------------------------------------------------------
// Group 1: configWrite/atomic.ts (6 tests)
// ---------------------------------------------------------------------------

test("wave186d atomic: rejects file exceeding MAX_CONFIG_BYTES and accepts exact boundary", async () => {
  await withTmp("w186d-atomic-size-", async (dir) => {
    const exactFile = path.join(dir, "exact.json");
    const exactContent = "a".repeat(MAX_CONFIG_BYTES);
    await writeFile(exactFile, exactContent, "utf8");
    const res = await atomicEditTextFile(exactFile, (current) => {
      assert.equal(current?.length, MAX_CONFIG_BYTES);
      return { action: "noop" };
    });
    assert.equal(res.changed, false);

    const overFile = path.join(dir, "over.json");
    await writeFile(overFile, "a".repeat(MAX_CONFIG_BYTES + 1), "utf8");
    await expectConfigErrorAsync(
      () => atomicEditTextFile(overFile, () => ({ action: "noop" })),
      "config_too_large"
    );

    const writeOverFile = path.join(dir, "write-over.json");
    await expectConfigErrorAsync(
      () => atomicEditTextFile(writeOverFile, () => ({ action: "write", text: "b".repeat(MAX_CONFIG_BYTES + 1) })),
      "config_too_large"
    );
  });
});

test("wave186d atomic: multi-chunk bounded read succeeds below cap and rejects oversize handle", async () => {
  await withTmp("w186d-atomic-chunk-", async (dir) => {
    const target = path.join(dir, "big.conf");
    await writeFile(target, "x".repeat(128), "utf8");
    const handle = await open(target, "r");
    try {
      await expectConfigErrorAsync(
        () => readConfigHandleBounded(handle, 64),
        "config_too_large"
      );
    } finally {
      await handle.close();
    }
    const multiChunkTarget = path.join(dir, "multichunk.conf");
    const validText = "k=1\n".repeat(40_000);
    assert.ok(Buffer.byteLength(validText, "utf8") > 64 * 1024 && Buffer.byteLength(validText, "utf8") < MAX_CONFIG_BYTES);
    await writeFile(multiChunkTarget, validText, "utf8");
    await chmod(multiChunkTarget, 0o600);
    await atomicEditTextFile(multiChunkTarget, (cur) => {
      assert.equal(cur, validText);
      return { action: "noop" };
    });
  });
});

test("wave186d atomic: rejects parent directory symlink swap during async editor on existing file", async () => {
  await withTmp("w186d-atomic-parent-", async (root) => {
    const realDir = path.join(root, "real");
    const decoyDir = path.join(root, "decoy");
    const movedDir = path.join(root, "moved");
    await mkdir(realDir, { mode: 0o700 });
    await mkdir(decoyDir, { mode: 0o700 });
    const file = path.join(realDir, "cfg.json");
    await writeFile(file, '{"a":1}\n', "utf8");
    await chmod(file, 0o600);

    await expectConfigErrorAsync(
      () => atomicEditTextFile(file, async () => {
        // Swap existing parent directory for a symlink while editor runs
        const { rename } = await import("node:fs/promises");
        await rename(realDir, movedDir);
        await symlink(decoyDir, realDir);
        return { action: "write", text: '{"a":2}\n' };
      }),
      "config_symlink_rejected"
    );
    assert.equal(await readFile(path.join(movedDir, "cfg.json"), "utf8"), '{"a":1}\n');
    await assert.rejects(() => readFile(path.join(decoyDir, "cfg.json"), "utf8"));
  });
});

test("wave186d atomic: rejects symlink target and hardlink target without mutating bytes", async () => {
  await withTmp("w186d-atomic-links-", async (dir) => {
    const real = path.join(dir, "real.json");
    const sym = path.join(dir, "sym.json");
    const hard = path.join(dir, "hard.json");
    await writeFile(real, '{"ok":true}\n', "utf8");
    await symlink(real, sym);
    await expectConfigErrorAsync(
      () => atomicEditTextFile(sym, () => ({ action: "write", text: '{"hack":1}\n' })),
      "config_symlink_rejected"
    );
    await link(real, hard);
    await expectConfigErrorAsync(
      () => atomicEditTextFile(hard, () => ({ action: "write", text: '{"hack":2}\n' })),
      "config_hardlink_rejected"
    );
    assert.equal(await readFile(real, "utf8"), '{"ok":true}\n');
  });
});

test("wave186d atomic: assertNoSymlinkWithin rejects traversal outside root and intermediate symlinks", async () => {
  await withTmp("w186d-atomic-within-", async (root) => {
    const home = path.join(root, "home");
    const outside = path.join(root, "outside");
    await mkdir(home, { mode: 0o700 });
    await mkdir(outside, { mode: 0o700 });
    await expectConfigErrorAsync(
      () => assertNoSymlinkWithin(home, path.join(outside, "cfg.json")),
      "unsafe_config_path"
    );
    await expectConfigErrorAsync(
      () => assertNoSymlinkWithin(home, home),
      "unsafe_config_path"
    );
    const linkDir = path.join(home, "sub");
    await symlink(outside, linkDir);
    await expectConfigErrorAsync(
      () => assertNoSymlinkWithin(home, path.join(linkDir, "cfg.json")),
      "config_symlink_rejected"
    );
    await assertNoSymlinkWithin(home, path.join(home, "missing", "nested", "cfg.json"));
  });
});

test("wave186d atomic: serialized concurrent edits preserve 0600 mode and leave no temp files", async () => {
  await withTmp("w186d-atomic-serial-", async (dir) => {
    const file = path.join(dir, "serial.json");
    const updates = Array.from({ length: 8 }, (_, i) => `u${i}`);
    await Promise.all(
      updates.map((tag) =>
        atomicEditTextFile(file, (cur) => ({
          action: "write",
          text: `${cur ?? ""}${tag}\n`,
        }))
      )
    );
    const content = await readFile(file, "utf8");
    for (const tag of updates) {
      assert.ok(content.includes(`${tag}\n`));
    }
    const st = await lstat(file);
    assert.equal(st.mode & 0o777, 0o600);
    const { readdir } = await import("node:fs/promises");
    const entries = await readdir(dir);
    assert.equal(entries.some((e) => e.endsWith(".tmp")), false);
  });
});

// ---------------------------------------------------------------------------
// Group 2: configWrite/tomlConfig.ts (7 tests)
// ---------------------------------------------------------------------------

test("wave186d toml: property rejects injected section headers in fields", () => {
  fc.assert(
    fc.property(seatNameArb, safeWordArb, (seat, table) => {
      expectConfigError(
        () => upsertTomlServer("", "codex-table", seat, [`url = "https://x"`, `[${table}]`]),
        "toml_field_injection"
      );
      expectConfigError(
        () => upsertTomlServer("", "zeroclaw-array", seat, [`name = "${seat}"`, `[[${table}]]`]),
        "toml_field_injection"
      );
    }),
    { seed: SEED_BASE + 1, numRuns: RUNS }
  );
});

test("wave186d toml: rejects bare comment or non-assignment lines in fields", () => {
  fc.assert(
    fc.property(seatNameArb, safeWordArb, (seat, text) => {
      expectConfigError(
        () => upsertTomlServer("", "codex-table", seat, [`# ${text}`]),
        "toml_field_injection"
      );
      expectConfigError(
        () => upsertTomlServer("", "codex-table", seat, [text]),
        "toml_field_injection"
      );
    }),
    { seed: SEED_BASE + 2, numRuns: RUNS }
  );
});

test("wave186d toml: rejects trailing garbage after quoted string, array, or inline table", () => {
  fc.assert(
    fc.property(seatNameArb, safeWordArb, (seat, garbage) => {
      expectConfigError(
        () => upsertTomlServer(`[other]\nurl = "https://x" ${garbage}\n`, "codex-table", seat, [`url = "https://y"`]),
        "invalid_toml"
      );
      expectConfigError(
        () => upsertTomlServer(`[other]\nurl = 'https://x' ${garbage}\n`, "codex-table", seat, [`url = "https://y"`]),
        "invalid_toml"
      );
      expectConfigError(
        () => upsertTomlServer(`[other]\narr = ["a"] ${garbage}\n`, "codex-table", seat, [`url = "https://y"`]),
        "invalid_toml"
      );
      expectConfigError(
        () => upsertTomlServer("", "codex-table", seat, [`url = "https://y" ${garbage}`]),
        "toml_field_injection"
      );
    }),
    { seed: SEED_BASE + 3, numRuns: RUNS }
  );
});

test("wave186d toml: accepts valid quoted strings with inline comments, arrays, inline tables, booleans, and numbers", () => {
  fc.assert(
    fc.property(seatNameArb, safeWordArb, fc.integer({ min: 1, max: 65535 }), (seat, comment, port) => {
      const fields = [
        `url = "http://127.0.0.1:${port}/mcp" # ${comment}`,
        `args = ["a", "b"]`,
        `headers = { x = "1" }`,
        `enabled = true`,
        `retries = ${port}`,
      ];
      const out = upsertTomlServer("", "codex-table", seat, fields);
      assert.equal(tomlHasManagedServer(out, "codex-table"), true);
    }),
    { seed: SEED_BASE + 4, numRuns: RUNS }
  );
});

test("wave186d toml: tomlHasManagedServer(zeroclaw-array) ignores parlor-* name in unrelated table", () => {
  fc.assert(
    fc.property(safeWordArb, seatNameArb, (table, seat) => {
      fc.pre(table !== "mcp");
      const doc = `[${table}]\nname = "${seat}"\nurl = "https://example.com"\n`;
      assert.equal(tomlHasManagedServer(doc, "zeroclaw-array"), false);
      assert.equal(tomlHasManagedServer(doc, "codex-table"), false);
    }),
    { seed: SEED_BASE + 5, numRuns: RUNS }
  );
});

test("wave186d toml: tomlHasManagedServer(zeroclaw-array) detects parlor-* strictly inside [[mcp.servers]]", () => {
  fc.assert(
    fc.property(seatNameArb, (seat) => {
      const doc = `[other]\nname = "someone"\n[[mcp.servers]]\nname = "${seat}"\nurl = "http://127.0.0.1/mcp"\n`;
      assert.equal(tomlHasManagedServer(doc, "zeroclaw-array"), true);
      const nonManaged = `[other]\nname = "someone"\n[[mcp.servers]]\nname = "custom-tool"\nurl = "http://127.0.0.1/mcp"\n`;
      assert.equal(tomlHasManagedServer(nonManaged, "zeroclaw-array"), false);
    }),
    { seed: SEED_BASE + 6, numRuns: RUNS }
  );
});

test("wave186d toml: round-trip preserves unmanaged sections and line endings", () => {
  fc.assert(
    fc.property(seatNameArb, fc.constantFrom("\n", "\r\n"), fc.constantFrom("codex-table" as const, "zeroclaw-array" as const), (seat, eol, style) => {
      const base = `# header${eol}[profile]${eol}name = "owner"${eol}`;
      const fields = style === "codex-table" ? [`url = "http://127.0.0.1/mcp"`] : [`name = "${seat}"`, `url = "http://127.0.0.1/mcp"`];
      const added = upsertTomlServer(base, style, seat, fields);
      assert.ok(added.includes(`[profile]${eol}name = "owner"${eol}`));
      const removed = removeTomlServer(added, style, seat);
      assert.equal(removed, base);
    }),
    { seed: SEED_BASE + 7, numRuns: RUNS }
  );
});

// ---------------------------------------------------------------------------
// Group 3: configWrite/yamlConfig.ts (7 tests)
// ---------------------------------------------------------------------------

test("wave186d yaml: upsertYamlServer rejects invalid rootKey characters and regex metacharacters", () => {
  const badRootArb = fc.constantFrom(
    "mcp: evil",
    "mcp\nroot",
    "mcp#comment",
    "mcp.*",
    "mcp(a)+",
    "mcp servers",
    ""
  );
  fc.assert(
    fc.property(badRootArb, seatNameArb, (rootKey, seat) => {
      expectConfigError(() => upsertYamlServer("", rootKey, seat, ["enabled: true"]), "invalid_root_key");
    }),
    { seed: SEED_BASE + 8, numRuns: RUNS }
  );
});

test("wave186d yaml: removeYamlServer rejects invalid rootKey", () => {
  fc.assert(
    fc.property(fc.constantFrom("bad:key", "a\nb", "a[0]", ""), seatNameArb, (rootKey, seat) => {
      expectConfigError(() => removeYamlServer("extensions:\n  x: 1\n", rootKey, seat), "invalid_root_key");
    }),
    { seed: SEED_BASE + 9, numRuns: RUNS }
  );
});

test("wave186d yaml: yamlHasManagedServer returns false for invalid rootKey without throwing", () => {
  const doc = "extensions:\n  parlor-a:\n    enabled: true\n";
  for (const bad of ["extensions.*", "a:b", "a\nb", "(extensions)", ""]) {
    assert.equal(yamlHasManagedServer(doc, bad), false);
  }
  assert.equal(yamlHasManagedServer(doc, "extensions"), true);
});

test("wave186d yaml: rejects CR-only document markers (\\r--- and \\r...)", () => {
  fc.assert(
    fc.property(fc.constantFrom("---", "..."), seatNameArb, (marker, seat) => {
      expectConfigError(
        () => upsertYamlServer(`a: 1\r${marker}\nextensions:\n`, "extensions", seat, ["enabled: true"]),
        "ambiguous_yaml_document"
      );
    }),
    { seed: SEED_BASE + 10, numRuns: RUNS }
  );
});

test("wave186d yaml: rejects YAML merge keys (<<:) in existing content or fields", () => {
  fc.assert(
    fc.property(seatNameArb, (seat) => {
      expectConfigError(
        () => upsertYamlServer("extensions:\n  base:\n    enabled: true\n  other:\n    <<: base\n", "extensions", seat, ["enabled: true"]),
        "ambiguous_yaml"
      );
      expectConfigError(
        () => upsertYamlServer("", "extensions", seat, ["<<: base"]),
        "ambiguous_yaml"
      );
    }),
    { seed: SEED_BASE + 11, numRuns: RUNS }
  );
});

test("wave186d yaml: round-trip cleans up owned root marker only when last server removed", () => {
  fc.assert(
    fc.property(seatNameArb, seatNameArb, (seatA, seatB) => {
      fc.pre(seatA !== seatB);
      const installedA = upsertYamlServer("", "extensions", seatA, ["enabled: true"]);
      assert.equal(yamlHasManagedServer(installedA, "extensions"), true);
      const installedBoth = upsertYamlServer(installedA, "extensions", seatB, ["enabled: true"]);
      const afterRemoveA = removeYamlServer(installedBoth, "extensions", seatA);
      assert.equal(yamlHasManagedServer(afterRemoveA, "extensions"), true);
      const afterRemoveB = removeYamlServer(afterRemoveA, "extensions", seatB);
      assert.equal(afterRemoveB, "");
    }),
    { seed: SEED_BASE + 12, numRuns: RUNS }
  );
});

test("wave186d yaml: rejects control and invisible format characters in fields", () => {
  const badCharArb = fc.constantFrom("\x00", "\x07", "\x1b", "\u200b", "\u202e", "\u2028", "\ufeff");
  fc.assert(
    fc.property(seatNameArb, badCharArb, (seat, bad) => {
      expectConfigError(
        () => upsertYamlServer("", "extensions", seat, [`name: ok${bad}`]),
        "yaml_field_injection"
      );
    }),
    { seed: SEED_BASE + 13, numRuns: RUNS }
  );
});

// ---------------------------------------------------------------------------
// Group 4: configWrite/jsonConfig.ts (6 tests)
// ---------------------------------------------------------------------------

test("wave186d json: rejects prototype-pollution keys on empty document", () => {
  const unsafeKeyArb = fc.constantFrom("__proto__", "constructor", "prototype");
  fc.assert(
    fc.property(unsafeKeyArb, safeKeyArb, (unsafe, safe) => {
      expectConfigError(() => upsertJsonServer(null, [unsafe], safe, { url: "https://x" }), "invalid_json_key");
      expectConfigError(() => upsertJsonServer("", ["mcpServers", unsafe], safe, { url: "https://x" }), "invalid_json_key");
      expectConfigError(() => upsertJsonServer(null, ["mcpServers"], unsafe, { url: "https://x" }), "invalid_json_key");
    }),
    { seed: SEED_BASE + 14, numRuns: RUNS }
  );
});

test("wave186d json: rejects prototype-pollution keys on existing JSON document", () => {
  const unsafeKeyArb = fc.constantFrom("__proto__", "constructor", "prototype");
  fc.assert(
    fc.property(unsafeKeyArb, safeKeyArb, (unsafe, safe) => {
      const existing = '{\n  "mcpServers": {}\n}\n';
      expectConfigError(() => upsertJsonServer(existing, [unsafe], safe, { url: "https://x" }), "invalid_json_key");
      expectConfigError(() => upsertJsonServer(existing, ["mcpServers"], unsafe, { url: "https://x" }), "invalid_json_key");
    }),
    { seed: SEED_BASE + 15, numRuns: RUNS }
  );
});

test("wave186d json: round-trip preserves JSONC comments and unmanaged keys", () => {
  fc.assert(
    fc.property(safeKeyArb, seatNameArb, (pathKey, seat) => {
      const original = `{\n  // keep me\n  "keep": 42,\n  /* block */\n}\n`;
      const installed = upsertJsonServer(original, [pathKey, "servers"], seat, { url: "http://127.0.0.1/mcp" });
      assert.ok(installed.includes("// keep me"));
      assert.ok(installed.includes("/* block */"));
      assert.equal(jsonHasManagedServer(installed, [pathKey, "servers"]), true);
      const removed = removeJsonServer(installed, [pathKey, "servers"], seat);
      assert.equal(jsonHasManagedServer(removed, [pathKey, "servers"]), false);
    }),
    { seed: SEED_BASE + 16, numRuns: RUNS }
  );
});

test("wave186d json: jsonHasManagedServer only matches exact serverPath depth", () => {
  fc.assert(
    fc.property(safeKeyArb, seatNameArb, (other, seat) => {
      fc.pre(other !== "mcpServers");
      const doc = upsertJsonServer(null, [other], seat, { url: "http://x" });
      assert.equal(jsonHasManagedServer(doc, [other]), true);
      assert.equal(jsonHasManagedServer(doc, ["mcpServers"]), false);
      assert.equal(jsonHasManagedServer(doc, [other, "nested"]), false);
    }),
    { seed: SEED_BASE + 17, numRuns: RUNS }
  );
});

test("wave186d json: rejects duplicate keys, trailing garbage, and non-object path parents", () => {
  expectConfigError(() => upsertJsonServer('{"a": 1, "a": 2}', ["a"], "parlor-x", {}), "invalid_json");
  expectConfigError(() => upsertJsonServer('{"a": {}} trailing', ["a"], "parlor-x", {}), "invalid_json");
  expectConfigError(() => upsertJsonServer('{"a": []}', ["a"], "parlor-x", {}), "invalid_json_shape");
  expectConfigError(() => removeJsonServer('{"a": "str"}', ["a"], "parlor-x"), "invalid_json_shape");
});

test("wave186d json: removeJsonServer is idempotent on missing keys and handles single trailing comma", () => {
  const trailing = '{\n  "mcpServers": {\n    "parlor-a": { "url": "http://x" },\n  }\n}\n';
  const removed = removeJsonServer(trailing, ["mcpServers"], "parlor-a");
  assert.equal(jsonHasManagedServer(removed, ["mcpServers"]), false);
  assert.equal(removeJsonServer(removed, ["mcpServers"], "parlor-a"), removed);
});

// ---------------------------------------------------------------------------
// Group 5: configWrite/controlChars.ts (2 tests)
// ---------------------------------------------------------------------------

test("wave186d controlChars: allows tab/LF/CR and printable text", () => {
  const safeChar = fc.constantFrom("a", "Z", "0", " ", "\t", "\n", "\r", "中", "文", ":", "=", '"', "'");
  fc.assert(
    fc.property(stringOf(safeChar, { minLength: 0, maxLength: 40 }), (text) => {
      assert.equal(hasConfigControlChars(text), false);
    }),
    { seed: SEED_BASE + 18, numRuns: RUNS }
  );
});

test("wave186d controlChars: rejects C0/C1/DEL/Cf/Zl/Zp and lone surrogates at any offset", () => {
  const badChar = fc.constantFrom("\x00", "\x08", "\x0b", "\x0c", "\x1f", "\x7f", "\u0085", "\u200b", "\u202a", "\u2028", "\u2029", "\ufeff", "\ud800");
  fc.assert(
    fc.property(
      stringOf(fc.constantFrom("a", "b", " "), { maxLength: 10 }),
      badChar,
      stringOf(fc.constantFrom("c", "d", "\n"), { maxLength: 10 }),
      (prefix, bad, suffix) => {
        assert.equal(hasConfigControlChars(`${prefix}${bad}${suffix}`), true);
      }
    ),
    { seed: SEED_BASE + 19, numRuns: RUNS }
  );
});

// ---------------------------------------------------------------------------
// Group 6: connectors/actionSchemas.ts (6 tests)
// ---------------------------------------------------------------------------

test("wave186d actionSchemas: rejects RFC5322-invalid leading, trailing, and consecutive dots in email local part", () => {
  fc.assert(
    fc.property(safeWordArb, (word) => {
      for (const bad of [`.${word}@example.com`, `${word}.@example.com`, `${word}..${word}@example.com`]) {
        const res = validateGmailSendParams({ to: [bad], subject: "hi", body: "hello" });
        assert.equal(res.ok, false, `expected reject for ${bad}`);
        assert.equal(res.reason, "to_invalid_email");
      }
    }),
    { seed: SEED_BASE + 20, numRuns: RUNS }
  );
});

test("wave186d actionSchemas: accepts valid RFC5322 dot-atom emails", () => {
  fc.assert(
    fc.property(validEmailArb, (email) => {
      assert.deepEqual(
        validateGmailSendParams({ to: [email], subject: "Update", body: "Line 1" }),
        { ok: true }
      );
    }),
    { seed: SEED_BASE + 21, numRuns: RUNS }
  );
});

test("wave186d actionSchemas: rejects dot-segment account ids '.' and '..'", () => {
  for (const account of [".", ".."]) {
    const res = validateGmailSendParams({ to: ["a@example.com"], subject: "hi", body: "ok", account });
    assert.deepEqual(res, { ok: false, reason: "account_invalid" });
  }
  assert.deepEqual(
    validateGmailSendParams({ to: ["a@example.com"], subject: "hi", body: "ok", account: "work.01" }),
    { ok: true }
  );
});

test("wave186d actionSchemas: rejects whitespace-only subject", () => {
  const wsArb = stringOf(fc.constantFrom(" ", "\t", "\n", "\r"), { minLength: 1, maxLength: 12 });
  fc.assert(
    fc.property(wsArb, (subject) => {
      const res = validateGmailSendParams({ to: ["a@example.com"], subject, body: "ok" });
      assert.equal(res.ok, false);
      assert.equal(res.reason, "subject_length");
    }),
    { seed: SEED_BASE + 22, numRuns: RUNS }
  );
});

test("wave186d actionSchemas: rejects whitespace-only body", () => {
  const wsArb = stringOf(fc.constantFrom(" ", "\t", "\n", "\r"), { minLength: 1, maxLength: 20 });
  fc.assert(
    fc.property(wsArb, (body) => {
      const res = validateGmailSendParams({ to: ["a@example.com"], subject: "hi", body });
      assert.equal(res.ok, false);
      assert.equal(res.reason, "body_empty");
    }),
    { seed: SEED_BASE + 23, numRuns: RUNS }
  );
});

test("wave186d actionSchemas: unknown action and unknown keys fail closed without echoing secret values", () => {
  fc.assert(
    fc.property(hexText(20), safeKeyArb, (secret, extraKey) => {
      fc.pre(!["to", "cc", "bcc", "subject", "body", "account"].includes(extraKey));
      const noSchema = validateActionParams(`unknown.${extraKey}`, { secret });
      assert.equal(noSchema.ok, false);
      assert.equal(noSchema.reason.includes(secret), false);
      const unknownKey = validateActionParams("GMAIL.SEND", {
        to: ["a@example.com"],
        subject: "ok",
        body: "ok",
        [extraKey]: secret,
      });
      assert.deepEqual(unknownKey, { ok: false, reason: "unknown_key" });
    }),
    { seed: SEED_BASE + 24, numRuns: RUNS }
  );
});

// ---------------------------------------------------------------------------
// Group 7: connectors/gmailSend.ts (5 tests)
// ---------------------------------------------------------------------------

test("wave186d gmailSend: constructor rejects empty or whitespace-only accountId", () => {
  const wsArb = stringOf(fc.constantFrom(" ", "\t", "\n"), { minLength: 0, maxLength: 6 });
  fc.assert(
    fc.property(wsArb, (accountId) => {
      assert.throws(
        () => new GmailSendConnector({ credentialPath: "/nonexistent/cred.json", accountId }),
        /invalid_account_id/
      );
    }),
    { seed: SEED_BASE + 25, numRuns: RUNS }
  );
});

test("wave186d gmailSend: buildRawMessage rejects CR/LF/NUL/comma header injection in to/cc/bcc", () => {
  const badSepArb = fc.constantFrom("\r", "\n", "\r\n", "\x00", ",");
  fc.assert(
    fc.property(badSepArb, (sep) => {
      const injected = `a@example.com${sep}Bcc: evil@example.com`;
      assert.throws(
        () => buildRawMessage({ to: [injected], subject: "s", body: "b" }),
        /unsafe_email_header/
      );
      assert.throws(
        () => buildRawMessage({ to: ["a@example.com"], cc: [injected], subject: "s", body: "b" }),
        /unsafe_email_header/
      );
      assert.throws(
        () => buildRawMessage({ to: ["a@example.com"], bcc: [injected], subject: "s", body: "b" }),
        /unsafe_email_header/
      );
    }),
    { seed: SEED_BASE + 26, numRuns: RUNS }
  );
});

test("wave186d gmailSend: buildRawMessage encodes Unicode subject via RFC2047 and wraps body at 76 chars", () => {
  fc.assert(
    fc.property(
      unicodeText(1, 24).filter((s) => s.trim().length > 0),
      stringOf(fc.constantFrom("a", "b", "中", "\n"), { minLength: 60, maxLength: 180 }),
      (subject, body) => {
        const raw = buildRawMessage({ to: ["a@example.com"], subject, body }, "req-123");
        const [headerPart, bodyPart] = raw.split("\r\n\r\n");
        assert.ok(headerPart.includes("X-MAPR-Request-Id: req-123"));
        const match = headerPart.match(/^Subject: =\?UTF-8\?B\?([A-Za-z0-9+/=]+)\?=$/m);
        assert.ok(match);
        assert.equal(Buffer.from(match[1], "base64").toString("utf8"), subject);
        for (const line of bodyPart.split("\r\n")) {
          assert.ok(line.length <= 76);
        }
        assert.equal(Buffer.from(bodyPart.replace(/\r\n/g, ""), "base64").toString("utf8"), body);
      }
    ),
    { seed: SEED_BASE + 27, numRuns: RUNS }
  );
});

test("wave186d gmailSend: does not double-refresh when a freshly refreshed token returns 401", async () => {
  await withTmp("w186d-gmail-noretry-", async (dir) => {
    const credFile = path.join(dir, "gmail.json");
    await writeFile(credFile, JSON.stringify({
      access_token: "old-tok",
      refresh_token: "ref-tok",
      client_id: "cid",
      client_secret: "csec",
      expires_at: 1, // expired
    }), "utf8");
    await chmod(credFile, 0o600);

    let refreshCalls = 0;
    let sendCalls = 0;
    const fetchImpl = (async (url: string | URL | Request) => {
      if (String(url).includes("oauth2.googleapis.com")) {
        refreshCalls += 1;
        return new Response(JSON.stringify({ access_token: `fresh-${refreshCalls}` }), { status: 200 });
      }
      sendCalls += 1;
      return new Response(JSON.stringify({ error: "unauthorized" }), { status: 401 });
    }) as typeof fetch;

    const conn = new GmailSendConnector({ credentialPath: credFile, fetchImpl });
    const receipt = await conn.execute("gmail.send", { to: ["a@example.com"], subject: "hi", body: "ok" });
    assert.deepEqual(receipt, { status: "failed", summary: "auth_required" });
    assert.equal(refreshCalls, 1);
    assert.equal(sendCalls, 1);
  });
});

test("wave186d gmailSend: refreshes once on 401 for non-expired direct token and fails closed on second 401", async () => {
  await withTmp("w186d-gmail-once-", async (dir) => {
    const credFile = path.join(dir, "gmail.json");
    await writeFile(credFile, JSON.stringify({
      access_token: "direct-tok",
      refresh_token: "ref-tok",
      client_id: "cid",
      client_secret: "csec",
    }), "utf8");
    await chmod(credFile, 0o600);

    let refreshCalls = 0;
    let sendCalls = 0;
    const fetchImpl = (async (url: string | URL | Request) => {
      if (String(url).includes("oauth2.googleapis.com")) {
        refreshCalls += 1;
        return new Response(JSON.stringify({ access_token: "fresh-tok" }), { status: 200 });
      }
      sendCalls += 1;
      return new Response(JSON.stringify({}), { status: 401 });
    }) as typeof fetch;

    const conn = new GmailSendConnector({ credentialPath: credFile, fetchImpl });
    const receipt = await conn.execute("gmail.send", { to: ["a@example.com"], subject: "hi", body: "ok" });
    assert.deepEqual(receipt, { status: "failed", summary: "auth_required" });
    assert.equal(refreshCalls, 1);
    assert.equal(sendCalls, 2);
  });
});

// ---------------------------------------------------------------------------
// Group 8: connectors/redact.ts (6 tests)
// ---------------------------------------------------------------------------

test("wave186d redact: redacts Authorization Basic/Bearer/Token/Digest headers completely", () => {
  const schemeArb = fc.constantFrom("Basic", "Bearer", "Token", "Digest");
  fc.assert(
    fc.property(schemeArb, hexText(24), (scheme, secret) => {
      const input = `Authorization: ${scheme} ${secret} trailing`;
      const out = redactSecrets(input);
      assert.equal(out.includes(secret), false, `leaked credential for scheme ${scheme}: ${out}`);
      assert.ok(out.includes("[REDACTED]"));
    }),
    { seed: SEED_BASE + 28, numRuns: RUNS }
  );
});

test("wave186d redact: redacts standalone Basic and Bearer tokens", () => {
  fc.assert(
    fc.property(fc.constantFrom("Basic", "Bearer"), hexText(24), (scheme, secret) => {
      const out = redactSecrets(`header ${scheme} ${secret} ok`);
      assert.equal(out.includes(secret), false);
    }),
    { seed: SEED_BASE + 29, numRuns: RUNS }
  );
});

test("wave186d redact: redacts single-token and user:pass URL userinfo without altering plain URLs or mailto", () => {
  fc.assert(
    fc.property(hexText(16), hexText(16), (token, pass) => {
      const single = redactSecrets(`clone https://${token}@git.example.com/repo.git`);
      assert.equal(single.includes(token), false);
      const pair = redactSecrets(`clone https://${token}:${pass}@git.example.com/repo.git`);
      assert.equal(pair.includes(token), false);
      assert.equal(pair.includes(pass), false);
      const plain = "visit https://example.com/docs or email alice@example.com";
      assert.equal(redactSecrets(plain), plain);
    }),
    { seed: SEED_BASE + 30, numRuns: RUNS }
  );
});

test("wave186d redact: excerpt strictly obeys output.length <= max for small and non-finite caps", () => {
  fc.assert(
    fc.property(unicodeText(5, 30), fc.constantFrom(0, 1, 2, 3, -5, Number.NaN, -Infinity), (text, max) => {
      const out = excerpt(text, max);
      const expectedCap = Number.isFinite(max) ? Math.max(0, Math.floor(max)) : 0;
      assert.ok(out.length <= expectedCap, `expected len <= ${expectedCap}, got ${out.length} (${JSON.stringify(out)})`);
    }),
    { seed: SEED_BASE + 31, numRuns: RUNS }
  );
});

test("wave186d redact: excerpt never splits a UTF-16 surrogate pair when truncating emoji", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 20 }), (max) => {
      const out = excerpt("🔐".repeat(15), max);
      assert.ok(out.length <= max);
      for (let i = 0; i < out.length; i += 1) {
        const code = out.charCodeAt(i);
        if (code >= 0xd800 && code <= 0xdbff) {
          const next = out.charCodeAt(i + 1);
          assert.ok(next >= 0xdc00 && next <= 0xdfff, "dangling high surrogate");
          i += 1;
        } else {
          assert.equal(code >= 0xdc00 && code <= 0xdfff, false, "dangling low surrogate");
        }
      }
    }),
    { seed: SEED_BASE + 32, numRuns: RUNS }
  );
});

test("wave186d redact: excerpt neutralizes control chars, emails, and Chinese phones", () => {
  fc.assert(
    fc.property(
      validEmailArb,
      fc.integer({ min: 13000000000, max: 19999999999 }).map(String),
      fc.constantFrom("\x00", "\u202e", "\u200b", "\u2028"),
      (email, phone, bad) => {
        const out = excerpt(`hi${bad}${email} ${phone}`, 200);
        assert.equal(out.includes(bad), false);
        assert.equal(out.includes(email), false);
        assert.equal(out.includes(phone), false);
      }
    ),
    { seed: SEED_BASE + 33, numRuns: RUNS }
  );
});

// ---------------------------------------------------------------------------
// Group 9: outboundFilter.ts (6 tests — anchored contract; follow-up noted)
// ---------------------------------------------------------------------------

test("wave186d outboundFilter: allows English and Chinese weekday mentions when approved by 3-letter code", () => {
  const pairs: Array<[string, string, string]> = [
    ["mon", "周一", "Monday"],
    ["tue", "周二", "Tuesday"],
    ["wed", "周三", "Wednesday"],
    ["thu", "周四", "Thursday"],
    ["fri", "周五", "Friday"],
    ["sat", "周六", "Saturday"],
    ["sun", "周日", "Sunday"],
  ];
  fc.assert(
    fc.property(fc.constantFrom(...pairs), ([code, zh, en]) => {
      assert.deepEqual(filterOutbound({ content: `${zh}有空`, approvedDays: [code] }), { blocked: false, text: `${zh}有空` });
      assert.deepEqual(filterOutbound({ content: `${en} works`, approvedDays: [code.toUpperCase()] }), { blocked: false, text: `${en} works` });
    }),
    { seed: SEED_BASE + 34, numRuns: RUNS }
  );
});

test("wave186d outboundFilter: blocks Chinese weekday mentions when only a different day is approved", () => {
  const pairs: Array<[string, string]> = [
    ["mon", "周一"],
    ["tue", "周二"],
    ["wed", "周三"],
    ["thu", "周四"],
    ["fri", "周五"],
    ["sat", "周六"],
    ["sun", "周日"],
  ];
  fc.assert(
    fc.property(fc.constantFrom(...pairs), fc.constantFrom(...pairs), ([approved], [, mentioned]) => {
      fc.pre(approved !== mentioned.replace("周", ""));
      const map: Record<string, string> = { "周一": "mon", "周二": "tue", "周三": "wed", "周四": "thu", "周五": "fri", "周六": "sat", "周日": "sun" };
      fc.pre(approved !== map[mentioned]);
      assert.deepEqual(
        filterOutbound({ content: `${mentioned}见`, approvedDays: [approved] }),
        { blocked: true, text: null }
      );
    }),
    { seed: SEED_BASE + 35, numRuns: RUNS }
  );
});

test("wave186d outboundFilter: blocks unapproved English weekday mentions before keyword redaction", () => {
  fc.assert(
    fc.property(fc.constantFrom("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"), (day) => {
      assert.deepEqual(
        filterOutbound({ content: `${day} secret`, approvedDays: [], sensitiveKeywords: ["secret"] }),
        { blocked: true, text: null }
      );
    }),
    { seed: SEED_BASE + 36, numRuns: RUNS }
  );
});

test("wave186d outboundFilter: redacts sensitiveKeywords case-insensitively and escapes regex metacharacters", () => {
  fc.assert(
    fc.property(safeWordArb, (word) => {
      const kw = `${word}.+*(a)`;
      const res = filterOutbound({
        content: `val ${kw.toUpperCase()} end`,
        sensitiveKeywords: [kw],
      });
      assert.deepEqual(res, { blocked: false, text: "val [REDACTED] end" });
    }),
    { seed: SEED_BASE + 37, numRuns: RUNS }
  );
});

test("wave186d outboundFilter: ignores one-character sensitive keywords and leaves content intact without allowlist", () => {
  fc.assert(
    fc.property(fc.constantFrom("a", "b", "x", "1"), (single) => {
      assert.deepEqual(
        filterOutbound({ content: `Monday ${single} Friday`, sensitiveKeywords: [single] }),
        { blocked: false, text: `Monday ${single} Friday` }
      );
    }),
    { seed: SEED_BASE + 38, numRuns: RUNS }
  );
});

test("wave186d outboundFilter: blocks non-joiner invisible Unicode even without approvedDays", () => {
  const badChar = fc.constantFrom("\x00", "\u200b", "\u202e", "\ufeff", "\u2060", "\u2028");
  fc.assert(
    fc.property(badChar, (ch) => {
      assert.deepEqual(filterOutbound({ content: `hello${ch}world` }), { blocked: true, text: null });
    }),
    { seed: SEED_BASE + 39, numRuns: RUNS }
  );
});

// ---------------------------------------------------------------------------
// Group 10: Cross-module connector, policy, helper & revocation boundaries (21 tests)
// ---------------------------------------------------------------------------

test("wave186d registry: unbound requests never bind to account-scoped connectors", () => {
  fc.assert(
    fc.property(safeWordArb, safeWordArb, (scope, accountId) => {
      const bound: Connector = { id: `c:${accountId}`, scopes: [scope], accountId, fetch: async () => null };
      assert.equal(findConnector([bound], scope, undefined), null);
      assert.equal(findConnector([bound], scope, accountId), bound);
    }),
    { seed: SEED_BASE + 40, numRuns: RUNS }
  );
});

test("wave186d registry: exact scope and exact accountId required", () => {
  const a: Connector = { id: "a", scopes: ["gmail.send"], accountId: "acct-1", fetch: async () => null };
  const b: Connector = { id: "b", scopes: ["gmail.send"], accountId: "acct-2", fetch: async () => null };
  const unbound: Connector = { id: "u", scopes: ["gmail.send"], fetch: async () => null };
  assert.equal(findConnector([a, b, unbound], "gmail.send"), unbound);
  assert.equal(findConnector([a, b, unbound], "gmail.send", "acct-2"), b);
  assert.equal(findConnector([a, b, unbound], "gmail.send", "acct-3"), null);
  assert.equal(findConnector([a, b, unbound], "calendar.free_busy"), null);
});

test("wave186d localCalendar: rejects unsupported scope and malformed date constraints", async () => {
  const conn = new LocalCalendarConnector("/nonexistent-calendar.json");
  await assert.rejects(() => conn.fetch("gmail.send", {}), /Unsupported scope/);
  await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "bad" }), /Invalid calendar date constraints/);
});

test("wave186d googleCredential: usableToken accepts printable ASCII <= 4096 and rejects whitespace/control/non-ASCII/oversize", () => {
  const printable = stringOf(fc.integer({ min: 0x21, max: 0x7e }).map((c) => String.fromCharCode(c)), { minLength: 1, maxLength: 64 });
  fc.assert(
    fc.property(printable, (tok) => {
      assert.equal(usableToken(tok), true);
      assert.equal(usableToken(`${tok} `), false);
      assert.equal(usableToken(`${tok}\n`), false);
      assert.equal(usableToken(`${tok}中`), false);
    }),
    { seed: SEED_BASE + 41, numRuns: RUNS }
  );
  assert.equal(usableToken(""), false);
  assert.equal(usableToken("a".repeat(4097)), false);
  assert.equal(usableToken(null), false);
});

test("wave186d outboxRetry: backoff stays monotonic across clock regression/NaN and resets on success", () => {
  fc.assert(
    fc.property(fc.array(fc.integer({ min: -1000, max: 5000 }), { minLength: 1, maxLength: 12 }), (clockTicks) => {
      let nowValue = 0;
      const policy = new OutboxRetryPolicy({ now: () => nowValue, random: () => 0.5, baseDelayMs: 100, capDelayMs: 1000 });
      let prevRetryAt = 0;
      for (const tick of clockTicks) {
        nowValue = tick === -1000 ? Number.NaN : tick;
        policy.failure();
        assert.ok(policy.nextRetryAt() >= prevRetryAt);
        prevRetryAt = policy.nextRetryAt();
      }
      policy.success();
      assert.equal(policy.nextRetryAt(), 0);
      assert.equal(policy.canRun(), true);
    }),
    { seed: SEED_BASE + 42, numRuns: RUNS }
  );
});

test("wave186d senderPolicy: parseAllowedSenders keeps only valid hex addresses lowercased", () => {
  fc.assert(
    fc.property(ethAddress(), safeWordArb, (addr, junk) => {
      const parsed = parseAllowedSenders(` ${addr.toUpperCase()} , ${junk}, 0x123 `);
      assert.deepEqual(parsed, [addr.toLowerCase()]);
    }),
    { seed: SEED_BASE + 43, numRuns: RUNS }
  );
});

test("wave186d senderPolicy: GroupMemberCache enforces maxGroups and invalidation epoch blocks stale write", async () => {
  const cache = new GroupMemberCache(60_000, 2);
  const addr = "0x1111111111111111111111111111111111111111";
  for (const id of ["g1", "g2", "g3"]) {
    const ok = await cache.allows(addr, { id, members: async () => [{ accountIdentifiers: [{ identifier: addr }] }] });
    assert.equal(ok, true);
  }
  assert.ok(cache.size() <= 2);

  let resolveMembers!: (v: unknown) => void;
  const pending = cache.allows(addr, {
    id: "g4",
    members: () => new Promise((r) => { resolveMembers = r; }),
  });
  cache.invalidate("g4");
  resolveMembers([{ accountIdentifiers: [{ identifier: addr }] }]);
  assert.equal(await pending, false);
});

test("wave186d senderPolicy: isSenderAuthorized fails closed on non-boolean isGroup and failed revoke removal", async () => {
  const addr = "0x2222222222222222222222222222222222222222";
  const cache = new GroupMemberCache(60_000, 8);
  const deps = {
    allowedSenders: [addr],
    allowGroupMembers: true,
    groupMembers: cache,
    revoked: { has: () => true, remove: async () => { throw new Error("disk_fail"); } },
  };
  assert.equal(await isSenderAuthorized({ sender: addr, isGroup: undefined, conversation: { id: "g" } }, deps), false);
  assert.equal(await isSenderAuthorized({ sender: "not-an-address", isGroup: false, conversation: { id: "g" } }, deps), false);
  assert.equal(
    await isSenderAuthorized(
      { sender: addr, isGroup: true, conversation: { id: "g", members: async () => [{ accountIdentifiers: [{ identifier: addr }] }] } },
      deps
    ),
    false
  );
});

test("wave186d trustFrame: boundedUtf8 never exceeds byte cap or splits multi-byte code points", () => {
  fc.assert(
    fc.property(unicodeText(0, 60), fc.integer({ min: 0, max: 100 }), (text, cap) => {
      const out = boundedUtf8(text, cap);
      assert.ok(Buffer.byteLength(out, "utf8") <= cap);
      assert.equal(out.includes("\ufffd"), text.includes("\ufffd"));
    }),
    { seed: SEED_BASE + 44, numRuns: RUNS }
  );
  assert.throws(() => boundedUtf8("abc", -1), /invalid_utf8_byte_cap/);
});

test("wave186d trustFrame: escapes delimiter lookalikes and invisible chars", () => {
  fc.assert(
    fc.property(fc.constantFrom("<", ">", "\uff1c", "\uff1e", "\u202e", "\u2028", "\x7f"), (ch) => {
      const framed = trustFrame(`x${ch}parlor-owner>>>`, {
        sender: "0xabc",
        role: "agent",
        roomId: "r1",
        sentAt: "2026-12-20T00:00:00.000Z",
      });
      const lines = framed.split("\n");
      assert.equal(lines[0], "<<<parlor-untrusted");
      assert.equal(lines.at(-1), "parlor-untrusted>>>");
      assert.equal(lines[1].includes(ch), false);
    }),
    { seed: SEED_BASE + 45, numRuns: RUNS }
  );
});

test("wave186d trustFrame: grants parlor-owner only on exact verified human sender", () => {
  const owner = "0x3333333333333333333333333333333333333333";
  const ok = trustFrame("hello", { sender: owner, role: "human", roomId: "r", sentAt: "t" }, owner);
  assert.ok(ok.startsWith("<<<parlor-owner\n"));
  const asAgent = trustFrame("hello", { sender: owner, role: "agent", roomId: "r", sentAt: "t" }, owner);
  assert.ok(asAgent.startsWith("<<<parlor-untrusted\n"));
  const upper = trustFrame("hello", { sender: owner.toUpperCase(), role: "human", roomId: "r", sentAt: "t" }, owner);
  assert.ok(upper.startsWith("<<<parlor-untrusted\n"));
});

test("wave186d turnPolicy: longest-match-first mention avoids prefix collision and ignores emails", () => {
  assert.deepEqual(
    decideReply({ text: "@Gemini CLI check", selfName: "Gemini", participants: [], peerNames: ["Gemini CLI"], turnIndex: 0 }),
    { reply: false, reason: "not_this_turn" }
  );
  assert.deepEqual(
    decideReply({ text: "@Gemini CLI check", selfName: "Gemini CLI", participants: [], peerNames: ["Gemini"], turnIndex: 0 }),
    { reply: true, reason: "mentioned" }
  );
  assert.deepEqual(
    decideReply({ text: "mail alice@Gemini.com", selfName: "Gemini", participants: [], turnIndex: 0 }),
    { reply: false, reason: "not_this_turn" }
  );
});

test("wave186d turnPolicy: neutralizes hidden identifier chars and ignores invalid turnIndex", () => {
  assert.deepEqual(
    decideReply({ text: "@all\u200b hi", selfName: "Codex", participants: [], turnIndex: 0 }),
    { reply: false, reason: "not_this_turn" }
  );
  for (const turnIndex of [-1, 1.5, Number.NaN, Infinity]) {
    assert.deepEqual(
      decideReply({ text: "hi", selfName: "Codex", participants: ["Codex"], turnIndex }),
      { reply: false, reason: "not_this_turn" }
    );
  }
});

test("wave186d trayState: strict precedence offline > needs_you > paused > working > idle", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: -10, max: HEARTBEAT_OFFLINE_THRESHOLD_SECONDS + 50 }),
      fc.integer({ min: -3, max: 20 }),
      fc.boolean(),
      fc.boolean(),
      (age, pendingRaw, paused, anyWorking) => {
        const snap = deriveTrayState({
          seatHeartbeatAgeSeconds: age,
          pendingDecisions: pendingRaw,
          paused,
          anyWorking,
        });
        const pending = Math.max(0, pendingRaw);
        if (age > HEARTBEAT_OFFLINE_THRESHOLD_SECONDS) {
          assert.deepEqual(snap, { state: "offline", badgeCount: 0 });
        } else if (pending > 0) {
          assert.deepEqual(snap, { state: "needs_you", badgeCount: pending });
        } else if (paused) {
          assert.deepEqual(snap, { state: "paused", badgeCount: 0 });
        } else if (anyWorking) {
          assert.deepEqual(snap, { state: "working", badgeCount: 0 });
        } else {
          assert.deepEqual(snap, { state: "idle", badgeCount: 0 });
        }
      }
    ),
    { seed: SEED_BASE + 46, numRuns: RUNS }
  );
});

test("wave186d agentScanCache: isolates returned snapshots from caller mutation and invalidation", async () => {
  let calls = 0;
  const cache = createAgentScanCache({
    ttlMs: 60_000,
    scan: async () => {
      calls += 1;
      return [{ key: `a${calls}`, kind: "claude-code", displayName: "Agent", source: "detected", loginState: "likely-ready" }];
    },
  });
  const first = await cache.read();
  first[0].displayName = "MUTATED";
  first.push({ key: "evil", kind: "codex", displayName: "Evil", source: "manual", loginState: "unknown" });
  const second = await cache.read();
  assert.equal(calls, 1);
  assert.equal(second.length, 1);
  assert.equal(second[0].displayName, "Agent");
  cache.invalidate();
  const third = await cache.read();
  assert.equal(calls, 2);
  assert.equal(third[0].key, "a2");
});

test("wave186d detectedAssistants: dedupeSearchDirs rejects relative paths and caps at MAX_ASSISTANT_SEARCH_DIRS", () => {
  const dirs = ["./rel", "relative/bin", "/usr/bin", "/usr/bin/", ...Array.from({ length: 300 }, (_, i) => `/opt/bin${i}`)];
  const deduped = dedupeSearchDirs(dirs, "linux");
  assert.equal(deduped.length, MAX_ASSISTANT_SEARCH_DIRS);
  assert.equal(deduped.includes("./rel"), false);
  assert.equal(deduped.includes("relative/bin"), false);
  assert.equal(deduped.filter((d) => d.startsWith("/usr/bin")).length, 1);
});

test("wave186d detectedAssistants: detectAssistants never leaks paths and treats errors as not detected", async () => {
  const secretDir = "/Users/private-owner-secret-dir/bin";
  const results = await detectAssistants({
    platform: "linux",
    searchDirs: [secretDir],
    isExecutable: async (p) => {
      if (p.endsWith("/claude")) return true;
      throw new Error(`boom at ${p}`);
    },
  });
  const serialized = JSON.stringify(results);
  assert.equal(serialized.includes(secretDir), false);
  const claude = results.find((r) => r.id === "claude-code");
  assert.equal(claude?.detected, true);
  assert.equal(claude?.commandName, "claude");
  assert.equal(results.find((r) => r.id === "codex")?.detected, false);
});

test("wave186d personalAgents/detect: resolveWhitelistedPath enforces strict platform-aware containment and rejects control/empty/root self", () => {
  for (const platform of ["linux", "darwin", "win32"] as const) {
    const ops = platform === "win32" ? path.win32 : path.posix;
    const home = platform === "win32" ? "C:\\Users\\alice" : "/home/alice";
    for (const spec of PERSONAL_AGENT_SPECS) {
      for (const target of spec.configTargets) {
        const resolved = resolveWhitelistedPath(home, target, platform);
        assert.ok(resolved.startsWith(ops.resolve(home) + ops.sep), `${spec.key}:${target.id} escaped ${home}: ${resolved}`);
      }
    }
  }
  const fakeTarget = (rel: string) => ({ format: "json" as const, id: "t", label: "t", serverPath: ["mcpServers"], entry: { urlField: "url" as const }, paths: { default: rel as unknown as ReturnType<typeof homePath> } });
  assert.throws(() => resolveWhitelistedPath("/home/alice", fakeTarget("."), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/alice", fakeTarget(""), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/alice", fakeTarget("a\x00b.json"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/alice\x00x", fakeTarget("a.json"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("C:\\Users\\alice", fakeTarget("..\\bob\\cfg.json"), "win32"), /unsafe_config_path/);
  assert.equal(resolveWhitelistedPath("/", fakeTarget(".openclaw/openclaw.json"), "linux"), "/.openclaw/openclaw.json");
});

test("wave186d personalAgents/specs: unique keys and lookup map alignment", () => {
  assert.equal(PERSONAL_AGENT_SPEC_BY_KEY.size, PERSONAL_AGENT_SPECS.length);
  for (const spec of PERSONAL_AGENT_SPECS) {
    assert.equal(PERSONAL_AGENT_SPEC_BY_KEY.get(spec.key), spec);
    assert.ok(spec.displayName.length > 0);
    assert.ok(spec.binaries.length > 0);
  }
});

test("wave186d revocations: RevocationDedup enforces maxSeen eviction and global rate limit", () => {
  const dedup = new RevocationDedup({ maxSeen: 2, verifyIntervalMs: 10_000, globalVerifyIntervalMs: 1_000, maxVerifyAddresses: 2 });
  assert.equal(dedup.seenOnce("r1"), true);
  assert.equal(dedup.seenOnce("r1"), false);
  assert.equal(dedup.seenOnce("r2"), true);
  assert.equal(dedup.seenOnce("r3"), true);
  assert.equal(dedup.seenOnce("r1"), true); // evicted
  dedup.markVerify("0x" + "1".repeat(40), 10_000);
  assert.equal(dedup.verifyAllowed("0x" + "2".repeat(40), 10_500, true), false);
  assert.equal(dedup.verifyAllowed("0x" + "2".repeat(40), 11_000, true), true);
  assert.equal(dedup.verifyAllowed("0x" + "1".repeat(40), 15_000, false), false);
});

test("wave186d revocations: RevocationRetries bounds maxPending and stalls exhausted entries", async () => {
  const retries = new RevocationRetries({ maxAttempts: 2, baseDelayMs: 100, stalledDelayMs: 5_000, maxPending: 1 });
  const a1 = "0x" + "a".repeat(40);
  const a2 = "0x" + "b".repeat(40);
  const sender = "0x" + "c".repeat(40);
  assert.equal(await retries.schedule({ address: a1, conversationId: "g1", sender, requestId: "r1" }, 1_000), true);
  assert.equal(await retries.schedule({ address: a2, conversationId: "g1", sender, requestId: "r2" }, 1_000), false);
  const [entry] = retries.due(1_000);
  assert.equal(await retries.fail(entry, 1_000), true);
  assert.equal(await retries.fail(entry, 2_000), false);
  assert.equal(retries.size(), 1);
  assert.equal(retries.due(6_999).length, 0);
  assert.equal(retries.due(7_000).length, 1);
});
