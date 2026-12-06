import assert from "node:assert/strict";
import { chmod, link, mkdir, readFile, readdir, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { installMcpConfiguration, readMcpConnection, writableTarget } from "../configWrite/install.ts";
import { removeMcpConfiguration } from "../configWrite/remove.ts";
import { MAX_CONFIG_BYTES } from "../configWrite/atomic.ts";
import { removeYamlServer } from "../configWrite/yamlConfig.ts";
import { removeTomlServer } from "../configWrite/tomlConfig.ts";
import { serverNameForSeat } from "../configWrite/mcpTargets.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import { targetPathFor } from "../personalAgents/types.ts";
import { hexText, PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const seatArb = fc.constantFrom("a", "b", "c", "seat-1", "seat_2", "Z9");
const installSeatArb = fc.uniqueArray(
  fc.record({ seatId: seatArb, token: hexText(64), port: fc.integer({ min: 10000, max: 59999 }) }),
  { minLength: 2, maxLength: 4, selector: (entry) => entry.seatId },
);
const concurrentCaseArb = fc.record({
  key: fc.constantFrom("openclaw", "goose", "codex"),
  seats: installSeatArb,
  removeCount: fc.integer({ min: 1, max: 2 }),
});

function specFor(key: string) {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get(key);
  assert.ok(spec, `missing test spec ${key}`);
  return spec;
}

async function writeConnection(rootDir: string, seatId: string, token: string, port: number): Promise<void> {
  const state = path.join(rootDir, "seats", seatId, "state");
  await mkdir(state, { recursive: true, mode: 0o700 });
  const file = path.join(state, "mcp.json");
  await writeFile(file, JSON.stringify({ url: `http://127.0.0.1:${port}/mcp`, token }), { mode: 0o600 });
  await chmod(file, 0o600);
}

function targetFile(homeDir: string, key: string): string {
  const spec = specFor(key);
  const target = writableTarget(spec, "linux");
  return path.join(homeDir, targetPathFor(target, "linux"));
}

async function backupCount(file: string): Promise<number> {
  const base = path.basename(file) + ".mapr-backup.";
  try {
    return (await readdir(path.dirname(file))).filter((name) => name.startsWith(base)).length;
  } catch {
    return 0;
  }
}

function countOccurrences(text: string, needle: string): number {
  return text.split(needle).length - 1;
}

async function assertConfigStillValid(file: string, key: string): Promise<void> {
  const spec = specFor(key);
  const target = writableTarget(spec, "linux");
  const text = await readFile(file, "utf8");
  if (target.format === "json") JSON.parse(text);
  else if (target.format === "yaml") removeYamlServer(text, target.rootKey, "parlor-probe");
  else removeTomlServer(text, target.style, "parlor-probe");
}

test("property: concurrent same-file install/remove serialization preserves every distinct seat write", async () => {
  await fc.assert(
    fc.asyncProperty(concurrentCaseArb, async (input) => {
      await withTmp("mapr-pbt-atomic-root-", async (rootDir) => {
        await withTmp("mapr-pbt-atomic-home-", async (homeDir) => {
          const spec = specFor(input.key);
          const target = writableTarget(spec, "linux");
          for (const seat of input.seats) await writeConnection(rootDir, seat.seatId, seat.token, seat.port);
          const connections = await Promise.all(input.seats.map((seat) => readMcpConnection(path.join(rootDir, "seats", seat.seatId, "state"), seat.seatId)));
          await Promise.all(connections.map((connection) => installMcpConfiguration({ spec, target, connection, homeDir, platform: "linux" })));

          const file = targetFile(homeDir, input.key);
          let text = await readFile(file, "utf8");
          for (const seat of input.seats) {
            assert.equal(countOccurrences(text, seat.token), 1, `lost or duplicated token for ${seat.seatId}`);
            assert.equal(text.includes(serverNameForSeat(seat.seatId)), true, `lost server for ${seat.seatId}`);
          }
          await assertConfigStillValid(file, input.key);

          const removals = input.seats.slice(0, Math.min(input.removeCount, input.seats.length - 1));
          await Promise.all(removals.map((seat) => removeMcpConfiguration({ spec, target, seatId: seat.seatId, homeDir, platform: "linux" })));
          text = await readFile(file, "utf8");
          for (const seat of removals) assert.equal(text.includes(seat.token), false, `removed token remained for ${seat.seatId}`);
          for (const seat of input.seats.filter((item) => !removals.includes(item))) {
            assert.equal(countOccurrences(text, seat.token), 1, `concurrent remove lost survivor ${seat.seatId}`);
          }
          await assertConfigStillValid(file, input.key);
          assert.ok(await backupCount(file) <= 5, "more than five rolling backups remained");
        });
      });
    }),
    { seed: propertySeed(847), numRuns: Math.min(16, PROPERTY_RUNS) },
  );
});

const hazardCaseArb = fc.record({
  key: fc.constantFrom("openclaw", "opencode", "goose", "codex", "zeroclaw"),
  hazard: fc.constantFrom("ancestor-symlink", "file-symlink", "hardlink", "oversize", "invalid-utf8", "malformed-config"),
  seatId: seatArb,
  token: hexText(64),
  port: fc.integer({ min: 10000, max: 59999 }),
  filler: hexText(24),
});

function malformedConfig(format: string): string {
  if (format === "json") return '{"mcpServers":';
  if (format === "yaml") return "extensions:\n\tother:\n";
  return "[mcp]\nx = 1\n[mcp]\nx = 2\n";
}

test("property: symlink escape, hardlink, oversize, bad UTF-8 and malformed input never mutate bytes", async () => {
  await fc.assert(
    fc.asyncProperty(hazardCaseArb, async (input) => {
      await withTmp("mapr-pbt-hazard-root-", async (rootDir) => {
        await withTmp("mapr-pbt-hazard-home-", async (homeDir) => {
          const spec = specFor(input.key);
          const target = writableTarget(spec, "linux");
          const file = targetFile(homeDir, input.key);
          const outside = path.join(rootDir, "outside-target");
          const original = `original-${input.filler}\n`;
          await writeConnection(rootDir, input.seatId, input.token, input.port);
          let observedFile = file;
          if (input.hazard === "ancestor-symlink") {
            const first = path.join(homeDir, targetPathFor(target, "linux").split(/[\\/]/)[0]);
            await mkdir(path.dirname(outside), { recursive: true });
            await writeFile(outside, original);
            await symlink(rootDir, first, "dir");
            observedFile = path.join(rootDir, path.relative(first, file));
          } else {
            await mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
            if (input.hazard === "file-symlink") {
              await writeFile(outside, original);
              await symlink(outside, file);
              observedFile = outside;
            } else if (input.hazard === "hardlink") {
              await writeFile(outside, original);
              await link(outside, file);
            } else if (input.hazard === "oversize") {
              await writeFile(file, "x".repeat(MAX_CONFIG_BYTES + 1));
            } else if (input.hazard === "invalid-utf8") {
              await writeFile(file, Buffer.from([0xff, 0xfe, 0x41]));
            } else {
              await writeFile(file, malformedConfig(target.format));
            }
          }
          const before = input.hazard === "oversize" || input.hazard === "invalid-utf8" || input.hazard === "malformed-config" || input.hazard === "hardlink"
            ? await readFile(file)
            : await readFile(observedFile).catch(() => null);
          const connection = await readMcpConnection(path.join(rootDir, "seats", input.seatId, "state"), input.seatId);
          await assert.rejects(
            installMcpConfiguration({ spec, target, connection, homeDir, platform: "linux" }),
            (error: unknown) => error instanceof Error && error.name === "ConfigWriteError",
            `hazard ${input.hazard} was not rejected`,
          );
          const afterFile = input.hazard === "ancestor-symlink" || input.hazard === "file-symlink" ? observedFile : file;
          const after = await readFile(afterFile).catch(() => null);
          if (before !== null) assert.deepEqual(after, before, `hazard ${input.hazard} mutated bytes`);
          assert.equal(await backupCount(file) <= 5, true, "hazard left too many backups");
        });
      });
    }),
    { seed: propertySeed(848), numRuns: Math.min(16, PROPERTY_RUNS) },
  );
});
