import assert from "node:assert/strict";
import { mkdir, readdir, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { parseBridgeArgs } from "../bot-bridge.ts";
import { runCli } from "../cli.ts";
import { redactSensitiveText } from "../diagnostics.ts";
import { createStreamRestartSupervisor } from "../runtime/streamRestart.ts";
import { writeJsonSecure } from "../secureFile.ts";
import { hexText, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

test("wave122d: approval-sensitive CLI flags cannot arrive valueless or duplicated", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("missing-values", "duplicate-room"), async (hazard) => {
      await withTmp("mapr-wave122d-cli-flags-", async (dir) => {
        const args = hazard === "missing-values"
          ? ["mcp-approve-send", "--seat", "seat-122d", "--room", "--text", "--dir", dir]
          : ["mcp-approve-send", "--seat", "seat-122d", "--room", "room-a", "--room", "room-b", "--text", "fixed seed", "--dir", dir];
        const stdout: string[] = [];
        const stderr: string[] = [];
        const code = await runCli(args, {
          stdout: (line) => stdout.push(line),
          stderr: (line) => stderr.push(line),
        });
        assert.notEqual(code, 0, `${hazard} was accepted as a send approval`);
        const entries = await readdir(dir);
        assert.equal(entries.includes("mcp-approvals"), false, `${hazard} created an approval: ${stdout.join("\n")}`);
      });
    }),
    { seed: propertySeed(12201), numRuns: 2 }
  );
});

test("wave122d: diagnostic redaction removes URL userinfo as well as query secrets", () => {
  fc.assert(
    fc.property(hexText(12), hexText(12), (password, querySecret) => {
      const input = `fatal https://owner:${password}@hub.example/callback?code=${querySecret}&state=fixed`;
      const out = redactSensitiveText(input, { HOME: "/home/fixed" });
      assert.equal(out.includes(password), false, `userinfo password leaked: ${out}`);
      assert.equal(out.includes(querySecret), false, `query secret leaked: ${out}`);
      assert.match(out, /redacted-userinfo/);
      assert.match(out, /redacted-query/);
    }),
    { seed: propertySeed(12202), numRuns: 4 }
  );
});

test("wave122d: a successful stream restart triggers exactly one recovery synchronization", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      let starts = 0;
      let stops = 0;
      const recovery: string[] = [];
      const supervisor = createStreamRestartSupervisor({
        start: async () => {
          starts += 1;
          if (starts === 1) throw new Error("fixed seed network down");
        },
        stop: async () => { stops += 1; },
        isStopped: () => false,
        random: () => 0.5,
        sleep: async () => {},
        onStarted: () => { recovery.push(`sync-after-start-${starts}`); },
      });
      await supervisor.noteStreamError();
      assert.equal(starts, 2);
      assert.equal(stops, 2);
      assert.deepEqual(recovery, ["sync-after-start-2"]);
      supervisor.stop();
    }),
    { seed: propertySeed(12203), numRuns: 1 }
  );
});

test("wave122d: join never trusts a symlinked .env identity file", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave122d-env-symlink-", async (dir) => {
        const outside = path.join(dir, "outside.env");
        await writeFile(outside, `XMTP_WALLET_KEY=0x${"ab".repeat(32)}\nXMTP_ENV=dev\n`, { mode: 0o600 });
        await symlink(outside, path.join(dir, ".env"));
        const stderr: string[] = [];
        const code = await runCli(
          ["join", "tok-join-1", "--hub", "http://127.0.0.1:1", "--state-dir", dir, "--wait", "0", "--json"],
          { stdout: () => {}, stderr: (line) => stderr.push(line) }
        );
        assert.equal(code, 1);
        assert.deepEqual(JSON.parse(stderr.join("")), { ok: false, reason: "unsafe_join_env_file" });
      });
    }),
    { seed: propertySeed(12204), numRuns: 1 }
  );
});

test("wave122d: bridge numeric flags use strict decimal grammar", () => {
  fc.assert(
    fc.property(fc.constantFrom("0x32", "1e2", " 50", "50.0", "+50"), (raw) => {
      assert.throws(() => parseBridgeArgs(["--group", "group-fixed", "--poll-ms", raw], {}), /--poll-ms/);
      assert.throws(() => parseBridgeArgs(["--group", "group-fixed", "--wait", raw], {}), /--wait/);
    }),
    { seed: propertySeed(12205), numRuns: 5 }
  );
});

test("wave122d: secure state writes reject a symlinked final state directory", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave122d-state-link-", async (dir) => {
        const real = path.join(dir, "real-state");
        const linked = path.join(dir, "linked-state");
        await mkdir(real, { mode: 0o700 });
        await symlink(real, linked, "dir");
        await assert.rejects(writeJsonSecure(path.join(linked, "state.json"), { ok: true }), /unsafe_write_directory/);
      });
    }),
    { seed: propertySeed(12206), numRuns: 1 }
  );
});
