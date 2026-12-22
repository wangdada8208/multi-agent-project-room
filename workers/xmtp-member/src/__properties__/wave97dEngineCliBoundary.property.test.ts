import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { normalizeOwnerApiPort } from "../cliCommands.ts";
import { cliAgentEngine } from "../engines/cliEngines.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";
import { probeChildEnv } from "../helper/probeChildEnv.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const POSIX_PROBE_KEYS = new Set(["PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR"]);
const WINDOWS_PROBE_KEYS = new Set([
  "PATH",
  "SystemRoot",
  "windir",
  "ComSpec",
  "PATHEXT",
  "USERPROFILE",
  "APPDATA",
  "LOCALAPPDATA",
  "HOMEDRIVE",
  "HOMEPATH",
]);
const sensitiveKeyArb = fc.constantFrom(
  "XMTP_WALLET_KEY",
  "XMTP_DB_ENCRYPTION_KEY",
  "HUB_TOKEN",
  "MAPR_HELPER_TOKEN",
  "OPENAI_API_KEY",
  "ANTHROPIC_API_KEY"
);
const envKeyArb = fc.oneof(sensitiveKeyArb, unicodeText(1, 24));
const envArb = fc.dictionary(envKeyArb, unicodeText(0, 32));

test("property: discovery probe environments contain only the boundary whitelist and never host secret keys", () => {
  fc.assert(
    fc.property(
      envArb,
      unicodeText(0, 80),
      fc.constantFrom("linux", "darwin", "win32") as fc.Arbitrary<NodeJS.Platform>,
      (hostEnv, searchPath, platform) => {
        const childEnv = probeChildEnv(searchPath, hostEnv, platform);
        const allowed = platform === "win32" ? WINDOWS_PROBE_KEYS : POSIX_PROBE_KEYS;
        assert.equal(childEnv.PATH, searchPath);
        for (const key of Object.keys(childEnv)) assert.ok(allowed.has(key), `unexpected probe env key ${key}`);
        for (const key of ["XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY", "HUB_TOKEN", "MAPR_HELPER_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"]) {
          assert.equal(childEnv[key], undefined);
        }
      }
    ),
    { seed: propertySeed(97), numRuns: PROPERTY_RUNS }
  );
});



test("property: accepted outbound model URLs are always credential-free HTTPS or exact loopback HTTP", () => {
  const candidateArb = fc.oneof(
    unicodeText(0, 160),
    fc.record({
      scheme: fc.constantFrom("http", "https", "ftp"),
      userinfo: fc.option(unicodeText(1, 12), { nil: undefined }),
      host: fc.constantFrom("127.0.0.1", "localhost", "LOCALHOST", "[::1]", "example.com", "127.0.0.1.evil.com", ""),
      port: fc.option(fc.integer({ min: 1, max: 65535 }), { nil: undefined }),
      path: unicodeText(0, 12),
    }).map(({ scheme, userinfo, host, port, path }) => (
      `${scheme}://${userinfo ? `${userinfo}@` : ""}${host}${port ? `:${port}` : ""}/${path}`
    ))
  );
  fc.assert(
    fc.property(candidateArb, (input) => {
      if (!isAllowedHttpsOrLoopbackHttpUrl(input)) return;
      const parsed = new URL(input.trim());
      assert.equal(parsed.username, "");
      assert.equal(parsed.password, "");
      if (parsed.protocol === "https:") return;
      assert.equal(parsed.protocol, "http:");
      assert.ok(["127.0.0.1", "localhost", "[::1]"].includes(parsed.hostname));
    }),
    { seed: propertySeed(100), numRuns: PROPERTY_RUNS }
  );
});

test("property: owner API ports are canonical decimal ports or fail closed before URL construction", () => {
  fc.assert(
    fc.property(fc.oneof(unicodeText(0, 24), fc.integer({ min: -100, max: 70000 }).map(String)), (input) => {
      const decimal = /^\d{1,5}$/.test(input) ? Number(input) : NaN;
      const acceptable = Number.isInteger(decimal) && decimal >= 1 && decimal <= 65535;
      if (!acceptable) {
        assert.throws(() => normalizeOwnerApiPort(input), /^Error: invalid_owner_port$/);
        return;
      }
      assert.equal(normalizeOwnerApiPort(input), String(decimal));
    }),
    { seed: propertySeed(98), numRuns: PROPERTY_RUNS }
  );
});

test("property: truncated cli-agent stdout is never accepted or reflected, regardless of content", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(0, 120), unicodeText(0, 120), async (prompt, stdout) => {
      const engine = cliAgentEngine(
        { kind: "cli-agent", agentKey: "qwen-code", binaryPath: "/usr/bin/qwen", sandboxDir: "", timeoutMs: 5_000 },
        {
          env: {},
          runCliImpl: async () => ({ code: 0, stdout, stderr: "", truncated: true }),
        }
      );
      await assert.rejects(
        engine.reply({ prompt, signal: AbortSignal.timeout(100) }),
        (err: unknown) => {
          assert.equal((err as { info?: { errorCode?: string } }).info?.errorCode, "cli_output_missing");
          if (prompt) assert.equal(String(err).includes(prompt), false);
          if (stdout) assert.equal(String(err).includes(stdout), false);
          return true;
        }
      );
    }),
    { seed: propertySeed(99), numRuns: 25 }
  );
});
