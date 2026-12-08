import assert from "node:assert/strict";
import { chmod, copyFile, mkdir, readdir, readFile, stat, symlink, writeFile } from "node:fs/promises";
import crypto from "node:crypto";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { pruneRejectedOutboxArtifacts, readOutboxTextBounded } from "../bot-bridge.ts";
import { xmtpDbDirectory } from "../helper/seats.ts";
import { appendLedger, verifyLedger, type LedgerEntry } from "../ledger.ts";
import { normalizeRules } from "../rulesEngine.ts";
import { RoomInbox } from "../roomInbox.ts";
import { writeJsonSecure } from "../secureFile.ts";
import { TriggerStore } from "../triggers.ts";
import { binaryText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

function modeOf(info: { mode: number }): number {
  return info.mode & 0o777;
}

function ledgerEntry(index: number): LedgerEntry {
  return {
    at: new Date(index).toISOString(),
    kind: "request_sent",
    request_id: `req-${index}`,
    peer: "0xabc",
    scope: "email.receipt",
    reason: null,
    payload_hash: null,
  };
}

test("property: XMTP database directories are repaired to private real directories and legacy copies stay byte-exact", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 384), async (content) => {
      await withTmp("mapr-pbt-106d-xmtp-", async (dir) => {
        const base = path.join(dir, "xmtp");
        await mkdir(base, { recursive: true, mode: 0o755 });
        await chmod(base, 0o755);
        const legacyName = "xmtp-legacy.db3";
        const legacy = path.join(base, legacyName);
        const bytes = Buffer.from(content, "utf8");
        await writeFile(legacy, bytes, { mode: 0o600 });

        const staleCopy = path.join(base, `.copy-99999999-${crypto.randomUUID()}`);
        await mkdir(staleCopy);
        await writeFile(path.join(staleCopy, "partial"), "partial");
        const devDir = await xmtpDbDirectory(base, "dev");
        assert.equal(path.basename(devDir), "dev");
        assert.equal(modeOf(await stat(base)), 0o700);
        assert.equal(modeOf(await stat(devDir)), 0o700);
        assert.deepEqual(await readFile(path.join(devDir, legacyName)), bytes);
        assert.deepEqual(await readFile(legacy), bytes, "legacy source is retained");
        assert.equal(modeOf(await stat(path.join(devDir, legacyName))), 0o600);
        assert.equal((await readdir(base)).includes(path.basename(staleCopy)), false);
      });
    }),
    { seed: propertySeed(10601), numRuns: PROPERTY_RUNS },
  );
});

test("property: symlinked XMTP database directories fail closed before chmod or copying", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("dev", "local"), unicodeText(1, 64), async (env, content) => {
      await withTmp("mapr-pbt-106d-xmtp-link-", async (dir) => {
        const base = path.join(dir, "xmtp");
        const outside = path.join(dir, "outside");
        await mkdir(base, { recursive: true });
        await mkdir(outside, { recursive: true, mode: 0o755 });
        await chmod(outside, 0o755);
        await writeFile(path.join(base, "xmtp-legacy.db3"), content, { mode: 0o600 });
        await symlink(outside, path.join(base, env));
        await assert.rejects(xmtpDbDirectory(base, env), /insecure_xmtp_db_directory/);
        assert.equal(modeOf(await stat(outside)), 0o755, "the symlink target must not be chmodded");
        assert.deepEqual(await readdir(outside), []);
      });
    }),
    { seed: propertySeed(10602), numRuns: 18 },
  );
});

test("property: outbox bounded reads accept exact regular-file bytes and reject symlink indirection", async () => {
  await fc.assert(
    fc.asyncProperty(fc.uint8Array({ minLength: 1, maxLength: 256 }), fc.boolean(), async (bytesInput, exact) => {
      await withTmp("mapr-pbt-106d-outbox-", async (dir) => {
        const bytes = Buffer.from(bytesInput);
        const maxBytes = Math.max(1, bytes.length - (exact ? 0 : 1));
        const file = path.join(dir, "reply.txt");
        await writeFile(file, bytes, { mode: 0o600 });
        const result = await readOutboxTextBounded(file, maxBytes);
        if (bytes.length > maxBytes) {
          assert.equal(result.status, "too_large");
        } else {
          assert.deepEqual(result, { status: "ok", text: bytes.toString("utf8") });
        }

        const target = path.join(dir, "target.txt");
        const link = path.join(dir, "linked.txt");
        await writeFile(target, bytes, { mode: 0o600 });
        await symlink(target, link);
        await assert.rejects(readOutboxTextBounded(link, maxBytes));
        assert.deepEqual(await readFile(target), bytes);
      });
    }),
    { seed: propertySeed(10603), numRuns: PROPERTY_RUNS },
  );
});

test("property: dead-process ledger compaction artifacts are recovered without touching the verified chain or a live temp file", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 4 }), fc.integer({ min: 1, max: 5 }), async (staleCount, entryCount) => {
      await withTmp("mapr-pbt-106d-ledger-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        for (let index = 0; index < entryCount; index += 1) {
          await appendLedger(file, ledgerEntry(index), { maxEntries: 40, keepEntries: 5 });
        }
        const before = await readFile(file, "utf8");
        for (let index = 0; index < staleCount; index += 1) {
          await writeFile(`${file}.compact-99999999-${Date.now() - 120_000 - index}`, "partial");
        }
        const liveTemp = `${file}.compact-${process.pid}-${Date.now()}`;
        await writeFile(liveTemp, "active compaction candidate");

        await appendLedger(file, ledgerEntry(entryCount), { maxEntries: 40, keepEntries: 5 });
        const names = await readdir(dir);
        assert.equal(names.filter((name) => name.includes(".compact-99999999-")).length, 0);
        assert.equal(names.includes(path.basename(liveTemp)), true, "a fresh live-process temp file is not racingly deleted");
        assert.equal((await verifyLedger(file)).ok, true);
        assert.ok((await readFile(file, "utf8")).startsWith(before.slice(0, 20)));
      });
    }),
    { seed: propertySeed(10604), numRuns: 24 },
  );
});

test("property: retained room-inbox segments after a compaction crash replay idempotently", async () => {
  const messageArb = fc.array(
    fc.record({ id: unicodeText(1, 12), text: unicodeText(0, 80) }),
    { minLength: 3, maxLength: 7 },
  );
  await fc.assert(
    fc.asyncProperty(messageArb, async (messages) => {
      await withTmp("mapr-pbt-106d-inbox-crash-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const opts = { retentionMessages: 20, dedupeLimit: 32, compactionSegments: 2 };
        let inbox = await RoomInbox.open(file, opts);
        for (const [index, item] of messages.entries()) {
          await inbox.claim(`m-${index}`, {
            id: `m-${index}`,
            text: item.text,
            source: { roomId: "room", sender: "0xabc", role: "agent", sentAt: new Date(Date.now() + index).toISOString() },
          });
          if (index === 0) {
            const backup = path.join(dir, "segment-backup");
            await mkdir(backup);
            for (const name of await readdir(`${file}.segments`)) {
              await copyFile(path.join(`${file}.segments`, name), path.join(backup, name));
            }
          }
        }
        const backup = path.join(dir, "segment-backup");
        for (const name of await readdir(backup).catch(() => [])) {
          await copyFile(path.join(backup, name), path.join(`${file}.segments`, name));
        }
        inbox = await RoomInbox.open(file, opts);
        assert.equal(inbox.summary().length, Math.min(messages.length, opts.retentionMessages));
        assert.equal(await inbox.claim("m-0", {
          id: "m-0",
          text: messages[0].text,
          source: { roomId: "room", sender: "0xabc", role: "agent", sentAt: new Date(Date.now()).toISOString() },
        }), false, "replayed incorporated segments must not resurrect duplicates");
      });
    }),
    { seed: propertySeed(10605), numRuns: 12 },
  );
});


test("property: rejected outbox artifacts are lifecycle-bounded while ordinary replies stay untouched", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 65, max: 110 }), async (count) => {
      await withTmp("mapr-pbt-106d-rejected-", async (dir) => {
        for (let index = 0; index < count; index += 1) {
          const name = `reply-${String(index).padStart(4, "0")}.txt.${index}.rejected`;
          await writeFile(path.join(dir, name), `rejected-${index}`);
        }
        await writeFile(path.join(dir, "ready.txt"), "send me");
        await pruneRejectedOutboxArtifacts(dir);
        const names = await readdir(dir);
        assert.equal(names.filter((name) => name.endsWith(".rejected")).length, 64);
        assert.equal(names.includes("ready.txt"), true);
      });
    }),
    { seed: propertySeed(10608), numRuns: 20 },
  );
});

test("property: trigger state and rules input remain bounded for hostile persisted shapes", async () => {
  const seenArb = fc.array(fc.string({ minLength: 0, maxLength: 600 }), { minLength: 0, maxLength: 620 });
  await fc.assert(
    fc.asyncProperty(seenArb, unicodeText(257, 600), async (seenIds, tooLong) => {
      await withTmp("mapr-pbt-106d-trigger-", async (dir) => {
        const file = path.join(dir, "triggers.json");
        const config = {
          id: "trigger-1",
          enabled: true,
          account_id: "gmail-main",
          query: "",
          action: "gmail.send",
          action_params_template: {},
          max_per_hour: 10,
          poll_interval_ms: 5000,
        };
        await writeJsonSecure(file, [{
          ...config,
          seen_ids: [...seenIds, tooLong],
          last_history_id: tooLong,
          last_poll_at: tooLong,
          window_start: tooLong,
          window_count: 999999999,
          consecutive_failures: 999999999,
          next_poll_at: tooLong,
        }]);
        const store = new TriggerStore(file);
        await store.load();
        const [loaded] = store.list();
        assert.ok(loaded);
        assert.ok(loaded.seen_ids.length <= 500);
        assert.ok(loaded.seen_ids.every((id) => id.length <= 256));
        assert.equal(loaded.last_history_id, undefined);
        assert.equal(loaded.last_poll_at, undefined);
        assert.equal(loaded.window_start, undefined);
        assert.equal(loaded.next_poll_at, undefined);
        assert.ok((loaded.window_count ?? 0) <= 1000);
        assert.ok((loaded.consecutive_failures ?? 0) <= 1024);
      });
    }),
    { seed: propertySeed(10606), numRuns: 24 },
  );

  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 260, max: 520 }), unicodeText(129, 220), async (ruleCount, longText) => {
      const house: Record<string, string> = {};
      for (let index = 0; index < ruleCount; index += 1) house[`scope.${index}`] = "allow";
      house[longText] = "cannot";
      const actors: Record<string, Record<string, string>> = {};
      for (let index = 0; index < ruleCount; index += 1) actors[`0x${index}`] = { "mail.read": "ask" };
      actors[longText] = { "mail.read": "allow" };
      const normalized = normalizeRules({ house, actors });
      assert.ok(Object.keys(normalized.house).length <= 256);
      assert.ok(Object.keys(normalized.actors).length <= 128);
      assert.equal(normalized.house[longText], undefined);
      assert.equal(normalized.actors[longText.toLowerCase()], undefined);
      assert.ok(Object.values(normalized.actors).every((rules) => Object.keys(rules).length <= 256));
    }),
    { seed: propertySeed(10607), numRuns: 20 },
  );
});
