import assert from "node:assert/strict";
import { chmod, mkdir, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { runCli } from "../engines/cliEngines.ts";
import { ASSISTANT_CATALOG } from "../helper/detectedAssistants.ts";
import { KNOWN_CLI_AGENTS, type DetectDeps } from "../helper/knownAgents.ts";
import { createHelperRuntime } from "../helper/up.ts";
import type { HelperConfig } from "../helper/types.ts";
import { PROPERTY_RUNS, propertySeed, stringOf, unicodeText, withTmp } from "./propertyTestUtils.ts";

const shellChars = [
  "a", "b", "X", "0", " ", "\t", ";", "|", "$", "(", ")", "`", "'", "\"", "\\", "&", "<", ">", "*", "?", "[", "]", "{", "}",
];
const shellFragmentArb = stringOf(fc.constantFrom(...shellChars), { minLength: 1, maxLength: 18 });

test("property: shell metacharacters in executable paths and argv are passed literally without shell expansion", async () => {
  await withTmp("mapr-pbt-spawn-", async (root) => {
    let caseIndex = 0;
    await fc.assert(
      fc.asyncProperty(shellFragmentArb, async (fragment) => {
        caseIndex += 1;
        const dir = path.join(root, `case-${caseIndex}`);
        await mkdir(dir, { recursive: true });
        const binaryPath = path.join(dir, `bin-${fragment}`);
        const payload = `${fragment};touch injected`;
        await writeFile(
          binaryPath,
          "#!/bin/sh\nprintf 'literal:%s\\n' \"$1\"\ncat >/dev/null\n",
          { mode: 0o755 }
        );
        await chmod(binaryPath, 0o755);

        const controller = new AbortController();
        const result = await runCli({
          argv: [binaryPath, payload],
          stdin: "stdin must be data, not a command",
          cwd: dir,
          signal: controller.signal,
          env: { PATH: process.env.PATH ?? "" },
          maxOutputBytes: 4096,
        });

        assert.equal(result.code, 0);
        assert.equal(result.stdout, `literal:${payload}\n`);
        assert.equal(result.stderr, "");
        await assert.rejects(stat(path.join(dir, "injected")));
      }),
      { seed: propertySeed(9), numRuns: 15 }
    );
  });
});


const invisibleChars = [" ", "\t", "\n", "\r", "\u200b", "\u200c", "\u200d", "\ufeff", "\x00", "\x1b"];
const invisibleNameArb = stringOf(fc.constantFrom(...invisibleChars), { minLength: 0, maxLength: 14 });
const mixedNameArb = stringOf(
  fc.constantFrom(..."abzAZ09中云🙂 ", "\t", "\n", "\u200b", "\ufeff", "\x00", "\x1b"),
  { minLength: 1, maxLength: 32 }
);
const displayNameArb = fc.oneof(invisibleNameArb, mixedNameArb, unicodeText(0, 32));

const EMPTY_DETECT: DetectDeps = {
  platform: "linux",
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
  hasBwrap: async () => false,
  hasDarwinSandbox: async () => false,
};

async function writePairedConfig(rootDir: string): Promise<void> {
  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);
  const config: HelperConfig = {
    hubOrigin: "https://hub.example",
    helperId: "helper-1",
    helperToken: "mhp_1.secret",
    deviceName: "dev-box",
    ownerUserId: "u-1",
    ownerDisplayName: "Alice",
    manualAgents: [],
  };
  await writeFile(path.join(rootDir, "helper.json"), JSON.stringify(config), { encoding: "utf8", mode: 0o600 });
}

test("property: arbitrary manual cloud-agent display names never become blank or invisible", async () => {
  await fc.assert(
    fc.asyncProperty(displayNameArb, async (displayName) => {
      await withTmp("mapr-pbt-name-", async (rootDir) => {
        await writePairedConfig(rootDir);
        const runtime = await createHelperRuntime({
          hubOrigin: "https://hub.example",
          rootDir,
          detectDeps: EMPTY_DETECT,
        });
        const added = await runtime.deps.addManualAgent!({
          kind: "openai-compatible",
          displayName,
          baseUrl: "https://api.example.com/v1",
          model: "model-1",
          apiKey: "test-api-key",
        });

        assert.ok(added.displayName.length > 0);
        assert.equal(added.displayName.trim(), added.displayName);
        assert.doesNotMatch(added.displayName, /[\p{Cc}\p{Cf}\p{Cs}]/u);
        assert.ok([...added.displayName].some((char) => char.trim().length > 0));
      });
    }),
    { seed: propertySeed(10), numRuns: 25 }
  );
});

test("property: built-in known agents and detected assistant labels are always visible", () => {
  const catalogEntryArb = fc.oneof(
    fc.integer({ min: 0, max: KNOWN_CLI_AGENTS.length - 1 }).map((index) => KNOWN_CLI_AGENTS[index].displayName),
    fc.integer({ min: 0, max: ASSISTANT_CATALOG.length - 1 }).map((index) => ASSISTANT_CATALOG[index].label)
  );

  fc.assert(
    fc.property(catalogEntryArb, (label) => {
      assert.ok(label.length > 0);
      assert.equal(label.trim(), label);
      assert.doesNotMatch(label, /[\p{Cc}\p{Cf}\p{Cs}]/u);
      assert.ok([...label].some((char) => char.trim().length > 0));
    }),
    { seed: propertySeed(11), numRuns: PROPERTY_RUNS }
  );
});
