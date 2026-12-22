import assert from "node:assert/strict";
import { chmod, mkdir, readFile, rename, symlink, writeFile, appendFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import type { AddressInfo } from "node:net";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { AccountStore } from "../accounts.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { TaskEnvelope, ResultEnvelope, VerdictEnvelope } from "../envelope.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { appendInboxOnce, readInbox, type InboxEntry } from "../inbox.ts";
import { appendLedger, buildLedgerEntry, computeEntryHash, readLedger, verifyLedger } from "../ledger.ts";
import { createOwnerConsoleServer } from "../ownerConsole.ts";
import { OutgoingRequests, type OutgoingRequestRecord } from "../outgoingRequests.ts";
import { normalizePolicy } from "../policy.ts";
import { decide, effectiveRules, normalizeRules } from "../rulesEngine.ts";
import { RevocationStore } from "../revocations.ts";
import { TaskStore } from "../taskStore.ts";
import { TriggerEngine, TriggerStore, validateTriggerConfig, type TriggerConfig } from "../triggers.ts";
import { PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const PEER = "0x1111111111111111111111111111111111111111";
const SENDER = "0x2222222222222222222222222222222222222222";
const NOW = new Date("2026-11-20T12:00:00.000Z");

function taskEnvelope(requestId: string): TaskEnvelope {
  return {
    kind: "task",
    request_id: requestId,
    to: PEER,
    goal: "检查一封邮件",
    acceptance: ["给出结论"],
    round: 1,
  };
}

function resultEnvelope(requestId: string): ResultEnvelope {
  return {
    kind: "result",
    request_id: requestId,
    to: PEER,
    round: 1,
    summary: "已经检查",
    evidence: ["证据一"],
  };
}

function verdictEnvelope(requestId: string): VerdictEnvelope {
  return {
    kind: "verdict",
    request_id: requestId,
    to: PEER,
    round: 1,
    accepted: false,
    challenge: "还需要补充来源",
  };
}

async function symlinkedStateFile(dir: string, name: string): Promise<string> {
  const real = path.join(dir, "real-state");
  const link = path.join(dir, "linked-state");
  await mkdir(real, { recursive: true });
  await symlink(real, link, "dir");
  return path.join(link, name);
}

function inboxEntry(requestId: string, grantId: string): InboxEntry {
  return {
    received_at: "2026-11-20T12:00:00.000Z",
    from: PEER,
    request_id: requestId,
    grant_id: grantId,
    payload: { kind: "action_result", status: "executed", summary: "done" },
  };
}

function outgoingRecord(index: number): OutgoingRequestRecord {
  return {
    request_id: `req-${index}`,
    to: PEER,
    kind: "data",
    scope: "calendar.free_busy",
    created_at: "2026-11-20T12:00:00.000Z",
    expires_at: "2026-11-20T12:05:00.000Z",
  };
}

test("wave171d property: task insertion rolls back memory when the durable write fails", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (suffix) => {
      await withTmp("mapr-w171d-task-add-", async (dir) => {
        const file = await symlinkedStateFile(dir, "tasks.json");
        const store = new TaskStore(file);
        const task = taskEnvelope(`task-add-${suffix}`);
        await assert.rejects(store.add(task), /unsafe_write_directory|symlink/i);
        assert.equal(store.get(task.request_id), null);
        assert.deepEqual(store.list(), []);
      });
    }),
    { seed: propertySeed(171001), numRuns: 8 },
  );
});

test("wave171d property: task verdict mutation rolls back status and history when persistence fails", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (suffix) => {
      await withTmp("mapr-w171d-task-verdict-", async (dir) => {
        const stateDir = path.join(dir, "state");
        await mkdir(stateDir, { recursive: true });
        const file = path.join(stateDir, "tasks.json");
        const store = new TaskStore(file);
        const task = taskEnvelope(`task-verdict-${suffix}`);
        assert.equal(await store.add(task), true);
        assert.equal(await store.recordResult(task.request_id, resultEnvelope(task.request_id)), true);

        const moved = path.join(dir, "state-real");
        await rename(stateDir, moved);
        await symlink(moved, stateDir, "dir");
        await assert.rejects(store.recordVerdict(task.request_id, verdictEnvelope(task.request_id), "retrying"), /unsafe_write_directory|symlink/i);

        const after = store.get(task.request_id);
        assert.equal(after?.status, "pending");
        assert.deepEqual(after?.verdicts, []);
        assert.equal(after?.results.length, 1);
      });
    }),
    { seed: propertySeed(171002), numRuns: 8 },
  );
});


test("wave171d property: task result mutation rolls back history when persistence fails", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (suffix) => {
      await withTmp("mapr-w171d-task-result-", async (dir) => {
        const stateDir = path.join(dir, "state");
        await mkdir(stateDir, { recursive: true });
        const file = path.join(stateDir, "tasks.json");
        const store = new TaskStore(file);
        const task = taskEnvelope(`task-result-${suffix}`);
        assert.equal(await store.add(task), true);

        const moved = path.join(dir, "state-real");
        await rename(stateDir, moved);
        await symlink(moved, stateDir, "dir");
        await assert.rejects(store.recordResult(task.request_id, resultEnvelope(task.request_id)), /unsafe_write_directory|symlink/i);

        const after = store.get(task.request_id);
        assert.equal(after?.status, "pending");
        assert.deepEqual(after?.results, []);
        assert.deepEqual(after?.verdicts, []);
      });
    }),
    { seed: propertySeed(171014), numRuns: 8 },
  );
});

test("wave171d property: revocation insertion rolls back memory when the durable write fails", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (suffix) => {
      await withTmp("mapr-w171d-revocation-add-", async (dir) => {
        const file = await symlinkedStateFile(dir, "revocations.json");
        const store = new RevocationStore(file);
        const entry = {
          address: PEER,
          at: "2026-11-20T12:00:00.000Z",
          sender: SENDER,
          conversation_id: `group-${suffix}`,
        };
        await assert.rejects(store.add(entry), /unsafe_write_directory|symlink/i);
        assert.equal(store.has(PEER, entry.conversation_id), false);
        assert.deepEqual(store.list(), []);
      });
    }),
    { seed: propertySeed(171003), numRuns: 8 },
  );
});

test("wave171d property: outbound registry refuses persisted files above the active-request ceiling", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (extra) => {
      await withTmp("mapr-w171d-outgoing-cap-", async (dir) => {
        const file = path.join(dir, "outgoing.json");
        const records = Array.from({ length: 1000 + extra }, (_, index) => outgoingRecord(index));
        await writeFile(file, JSON.stringify(records));
        await assert.rejects(new OutgoingRequests(file).load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(171004), numRuns: 3 },
  );
});

test("wave171d property: inbox refuses duplicate durable grant ids", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (suffix) => {
      await withTmp("mapr-w171d-inbox-dupe-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const grant = `grant-${suffix}`;
        await writeFile(file, JSON.stringify([
          inboxEntry(`request-a-${suffix}`, grant),
          inboxEntry(`request-b-${suffix}`, grant),
        ]));
        await assert.rejects(readInbox(file), /corrupt/i);
      });
    }),
    { seed: propertySeed(171005), numRuns: 6 },
  );
});


test("wave171d property: inbox append trims persisted files above the hard retention ceiling", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (extra) => {
      await withTmp("mapr-w171d-inbox-persisted-cap-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const entries = Array.from({ length: 1000 + extra }, (_, index) => inboxEntry(`request-${index}`, `grant-${index}`));
        await writeFile(file, JSON.stringify(entries));
        assert.equal(await appendInboxOnce(file, inboxEntry("request-new", "grant-new")), true);
        const retained = await readInbox(file);
        assert.equal(retained.length, 1000);
        assert.equal(retained.at(-1)?.grant_id, "grant-new");
      });
    }),
    { seed: propertySeed(171018), numRuns: 3 },
  );
});

test("wave171d property: inbox retention cannot be configured above the hard ceiling", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(1001, 4096, Number.MAX_SAFE_INTEGER), async (maxEntries) => {
      await withTmp("mapr-w171d-inbox-cap-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        await assert.rejects(
          appendInboxOnce(file, inboxEntry("request-cap", "grant-cap"), { maxEntries }),
          /invalid_inbox_max_entries/,
        );
      });
    }),
    { seed: propertySeed(171006), numRuns: 3 },
  );
});


test("wave171d property: bounded JSONL rejects a single record above the byte budget before writing", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 40, max: 160 }), async (maxBytes) => {
      await withTmp("mapr-w171d-jsonl-oversize-", async (dir) => {
        const file = path.join(dir, "events.jsonl");
        await assert.rejects(
          appendJsonLineBounded(file, { pad: "x".repeat(maxBytes * 2) }, { maxLines: 10, maxBytes }),
          /bounded_jsonl_record_too_large/,
        );
        assert.equal(await readFile(file, "utf8").catch(() => null), null);
      });
    }),
    { seed: propertySeed(171017), numRuns: 5 },
  );
});

test("wave171d property: ledger append fails closed on a committed malformed line and preserves bytes", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("{broken\n", "null\n", "[1]\n", "\"text\"\n"), async (corruptLine) => {
      await withTmp("mapr-w171d-ledger-corrupt-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        await appendLedger(file, buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "ledger-corrupt" }));
        await appendFile(file, corruptLine, "utf8");
        const before = await readFile(file, "utf8");
        await assert.rejects(
          appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:01:00.000Z"), kind: "request_sent", requestId: "after-corrupt" })),
          /corrupt|refus/i,
        );
        assert.equal(await readFile(file, "utf8"), before);
      });
    }),
    { seed: propertySeed(171007), numRuns: 4 },
  );
});

test("wave171d property: ledger verification rejects impossible chained timestamps even when hashes are recomputed", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        "2026-02-31T00:00:00.000Z",
        "2026-04-31T00:00:00.000Z",
        "2026-11-20T24:00:00.000Z",
        "2026-11-20T12:00:60.000Z",
      ),
      async (badTimestamp) => {
        await withTmp("mapr-w171d-ledger-bad-time-", async (dir) => {
          const file = path.join(dir, "ledger.jsonl");
          await appendLedger(file, buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "time-1" }));
          await appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:01:00.000Z"), kind: "request_sent", requestId: "time-2" }));
          const entries = await readLedger(file);
          entries[1].at = badTimestamp;
          entries[1].entry_hash = computeEntryHash(entries[1].prev_hash as string, entries[1]);
          await writeFile(file, `${entries.map((entry) => JSON.stringify(entry)).join("\n")}\n`);
          const result = await verifyLedger(file);
          assert.equal(result.ok, false);
          assert.equal(result.issues.some((issue) => issue.code === "invalid_timestamp"), true);
        });
      },
    ),
    { seed: propertySeed(171008), numRuns: 4 },
  );
});

test("wave171d property: ledger verification rejects nondecreasing-chain timestamp violations", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 60_000 }), async (regressionMs) => {
      await withTmp("mapr-w171d-ledger-time-regression-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        const first = new Date("2026-11-20T12:00:00.000Z");
        const second = new Date("2026-11-20T12:01:00.000Z");
        await appendLedger(file, buildLedgerEntry({ now: first, kind: "request_sent", requestId: "reg-1" }));
        await appendLedger(file, buildLedgerEntry({ now: second, kind: "request_sent", requestId: "reg-2" }));
        const entries = await readLedger(file);
        entries[1].at = new Date(first.getTime() - regressionMs).toISOString();
        entries[1].entry_hash = computeEntryHash(entries[1].prev_hash as string, entries[1]);
        await writeFile(file, `${entries.map((entry) => JSON.stringify(entry)).join("\n")}\n`);
        const result = await verifyLedger(file);
        assert.equal(result.ok, false);
        assert.equal(result.issues.some((issue) => issue.code === "timestamp_regression"), true);
      });
    }),
    { seed: propertySeed(171009), numRuns: 6 },
  );
});


test("wave171d property: ledger append refuses a tampered hash chain without rewriting it", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("entry_hash", "reason"), async (mutation) => {
      await withTmp("mapr-w171d-ledger-chain-tamper-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        await appendLedger(file, buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "chain-1" }));
        await appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:01:00.000Z"), kind: "request_sent", requestId: "chain-2" }));
        const lines = (await readFile(file, "utf8")).split("\n").filter(Boolean);
        const tampered = JSON.parse(lines[0]);
        if (mutation === "entry_hash") tampered.entry_hash = "0".repeat(64);
        else tampered.reason = "forged";
        lines[0] = JSON.stringify(tampered);
        await writeFile(file, `${lines.join("\n")}\n`);
        const before = await readFile(file, "utf8");
        await assert.rejects(
          appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:02:00.000Z"), kind: "request_sent", requestId: "chain-3" })),
          /corrupt committed line/,
        );
        assert.equal(await readFile(file, "utf8"), before);
      });
    }),
    { seed: propertySeed(171015), numRuns: 2 },
  );
});

test("wave171d property: a signed ledger base closes the legacy-row insertion loophole", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (insertAt) => {
      await withTmp("mapr-w171d-ledger-base-legacy-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        const key = `0x${"22".repeat(32)}` as const;
        const signer = privateKeyToAccount(key).address.toLowerCase();
        const options = { maxEntries: 2, keepEntries: 1, baseSignerKey: key };
        await appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:00:00.000Z"), kind: "request_sent", requestId: "base-1" }), options);
        await appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:01:00.000Z"), kind: "request_sent", requestId: "base-2" }), options);
        await appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:02:00.000Z"), kind: "request_sent", requestId: "base-3" }), options);
        assert.equal((await verifyLedger(file, { baseSigner: signer })).ok, true);

        const lines = (await readFile(file, "utf8")).split("\n").filter(Boolean);
        lines.splice(insertAt, 0, JSON.stringify({
          at: "2026-11-20T12:03:00.000Z",
          kind: "request_sent",
          request_id: "inserted-legacy",
          peer: null,
          sender: null,
          scope: null,
          reason: null,
          payload_hash: null,
        }));
        await writeFile(file, `${lines.join("\n")}\n`);
        const before = await readFile(file, "utf8");
        const verified = await verifyLedger(file, { baseSigner: signer });
        assert.equal(verified.ok, false);
        assert.equal(verified.issues.some((issue) => issue.code === "unchained_after_chain"), true);
        await assert.rejects(
          appendLedger(file, buildLedgerEntry({ now: new Date("2026-11-20T12:04:00.000Z"), kind: "request_sent", requestId: "base-4" }), options),
          /corrupt committed line/,
        );
        assert.equal(await readFile(file, "utf8"), before);
      });
    }),
    { seed: propertySeed(171021), numRuns: 3 },
  );
});

test("wave171d property: concurrent ledger appends clamp captured times into a nondecreasing chain", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 10, max: 60_000 }), async (regressionMs) => {
      await withTmp("mapr-w171d-ledger-clamp-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        const late = new Date("2026-11-20T12:10:00.000Z");
        const early = new Date(late.getTime() - regressionMs);
        await Promise.all([
          appendLedger(file, buildLedgerEntry({ now: late, kind: "request_sent", requestId: "late" })),
          appendLedger(file, buildLedgerEntry({ now: early, kind: "request_sent", requestId: "early" })),
        ]);
        const entries = await readLedger(file);
        assert.equal(entries.length, 2);
        const times = entries.map((entry) => Date.parse(entry.at));
        assert.equal(times[1] >= times[0], true);
        assert.equal((await verifyLedger(file)).ok, true);
      });
    }),
    { seed: propertySeed(171016), numRuns: 5 },
  );
});

const TRIGGER_BASE: TriggerConfig = {
  id: "invoice-watch",
  enabled: true,
  account_id: "work-mail",
  query: "label:invoice",
  action: "gmail.send",
  action_params_template: {
    to: ["owner@example.com"],
    subject: "固定主题",
    body: "固定正文",
  },
  max_per_hour: 5,
  poll_interval_ms: 60_000,
};

test("wave171d property: trigger Gmail queries reject invisible Unicode controls", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("\u200b", "\u200e", "\u2028", "\ufeff", "\ud800"),
      async (hidden) => {
        const result = validateTriggerConfig({ ...TRIGGER_BASE, query: `label:invoice${hidden}` });
        assert.equal(result.ok, false);
        if (!result.ok) assert.equal(result.reason, "invalid_query");
      },
    ),
    { seed: propertySeed(171010), numRuns: 5 },
  );
});


test("wave171d property: rule decisions reject control-text keys without echoing them", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("\u200b", "\u200e", "\u2028", "\ufeff", "\ud800"),
      fc.constantFrom("scope", "actor"),
      async (hidden, field) => {
        const policy = normalizePolicy({});
        const hit = decide(effectiveRules(policy), policy, {
          actor: field === "actor" ? `${PEER.slice(0, 20)}${hidden}` : PEER,
          kind: "data",
          scope: field === "scope" ? `calendar.free_busy${hidden}` : "calendar.free_busy",
        });
        assert.equal(hit.decision, "cannot");
        assert.equal(hit.rule, "invalid_rule_key:control_text");
        assert.equal(hit.rule.includes(hidden), false);
      },
    ),
    { seed: propertySeed(171019), numRuns: 10 },
  );
});

test("wave171d property: rule config rejects control-text scope keys instead of canonicalizing them", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      for (const hidden of ["\u200b", "\u200e", "\u2028", "\ufeff", "\ud800"]) {
        const normalized = normalizeRules({
          house: { [`calendar.free_busy${hidden}`]: "allow" },
          actors: {},
        });
        assert.deepEqual(normalized.house, {});
      }
    }),
    { seed: propertySeed(171022), numRuns: 2 },
  );
});

test("wave171d property: store reloads cannot overwrite a mutation queued behind them", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 999 }), async (suffix) => {
      await withTmp("mapr-w171d-load-race-", async (dir) => {
        const taskFile = path.join(dir, "tasks.json");
        await writeFile(taskFile, "[]");
        const tasks = new TaskStore(taskFile);
        const task = taskEnvelope(`task-load-${suffix}`);
        const taskLoad = tasks.load();
        const taskAdd = tasks.add(task);
        await Promise.all([taskLoad, taskAdd]);
        assert.notEqual(tasks.get(task.request_id), null);

        const revocationFile = path.join(dir, "revocations.json");
        await writeFile(revocationFile, "[]");
        const revocations = new RevocationStore(revocationFile);
        const revocation = {
          address: PEER,
          at: "2026-11-20T12:00:00.000Z",
          sender: SENDER,
          conversation_id: `group-load-${suffix}`,
        };
        const revocationLoad = revocations.load();
        const revocationAdd = revocations.add(revocation);
        await Promise.all([revocationLoad, revocationAdd]);
        assert.equal(revocations.has(PEER, revocation.conversation_id), true);

        const outgoingFile = path.join(dir, "outgoing.json");
        await writeFile(outgoingFile, "[]");
        const outgoing = new OutgoingRequests(outgoingFile);
        const outgoingRecordValue = outgoingRecord(suffix);
        const outgoingLoad = outgoing.load();
        const outgoingRegister = outgoing.register(outgoingRecordValue);
        await Promise.all([outgoingLoad, outgoingRegister]);
        assert.notEqual(outgoing.get(outgoingRecordValue.request_id), null);

        const triggerFile = path.join(dir, "triggers.json");
        await writeFile(triggerFile, "[]");
        const triggers = new TriggerStore(triggerFile);
        const triggerLoad = triggers.load();
        const triggerAdd = triggers.add(TRIGGER_BASE);
        await Promise.all([triggerLoad, triggerAdd]);
        assert.equal(await triggerAdd, "added");
        assert.notEqual(triggers.get(TRIGGER_BASE.id), null);
      });
    }),
    { seed: propertySeed(171020), numRuns: 6 },
  );
});

test("wave171d property: trigger engine timer configuration fails back inside the Node timer range", async (t) => {
  const delays: unknown[] = [];
  t.mock.method(globalThis, "setInterval", ((_callback: unknown, delay: unknown) => {
    delays.push(delay);
    return setTimeout(() => {}, 0);
  }) as typeof setInterval);
  fc.assert(
    fc.property(
      fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, -1, 0, 0.5, 2 ** 31, 1, 2_147_483_647),
      (tickMs) => {
        delays.length = 0;
        const store = { anyEnabled: () => true };
        const engine = new TriggerEngine({
          store: store as never,
          accounts: null as never,
          credDir: "",
          selfAddress: PEER,
          policy: normalizePolicy({}),
          queue: null as never,
          appendLedger: async () => {},
          approve: async () => ({ ok: false }),
          tickMs,
        });
        engine.start();
        engine.stop();
        assert.equal(delays[0], Number.isSafeInteger(tickMs) && tickMs >= 1 && tickMs <= 2_147_483_647 ? tickMs : 15_000);
      },
    ),
    { seed: propertySeed(171011), numRuns: 8 },
  );
});

async function pollTriggerWithMessageId(eventId: string) {
  return withTmp("mapr-w171d-trigger-id-", async (dir) => {
    const credDir = path.join(dir, "credentials");
    await mkdir(credDir, { recursive: true });
    const accounts = new AccountStore(path.join(dir, "accounts.json"));
    await accounts.load();
    await accounts.add({ id: "work-mail", service: "gmail", label: "工作邮箱", cred_path: "work.json" });
    const credentialFile = path.join(credDir, "work.json");
    await writeFile(credentialFile, JSON.stringify({ access_token: "tok-work" }));
    await chmod(credentialFile, 0o600);

    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    const triggers = new TriggerStore(path.join(dir, "triggers.json"));
    await triggers.add(TRIGGER_BASE);
    await triggers.updateState(TRIGGER_BASE.id, { last_poll_at: "2026-11-20T11:59:00.000Z" });
    const fetchImpl = (async (url: unknown) => {
      const text = String(url);
      if (text.includes("/messages?")) {
        return new Response(JSON.stringify({ messages: [{ id: eventId }], historyId: "hist-next" }), { status: 200 });
      }
      return new Response("{}", { status: 200 });
    }) as typeof fetch;
    const engine = new TriggerEngine({
      store: triggers,
      accounts,
      credDir,
      selfAddress: PEER,
      policy: normalizePolicy({}),
      queue,
      appendLedger: async () => {},
      approve: async () => ({ ok: false, reason: "not_allowed" }),
      fetchImpl,
      now: () => NOW,
    });
    const summary = await engine.pollDue();
    return { summary, queued: queue.list().length, state: triggers.get(TRIGGER_BASE.id) };
  });
}

test("wave171d property: malformed Gmail event ids fail the poll closed before consent queueing", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("msg\u200b1", "msg\u2028", "\ufeffmsg", "msg\ud800"),
      async (eventId) => {
        const result = await pollTriggerWithMessageId(eventId);
        assert.equal(result.summary.failures, 1);
        assert.equal(result.summary.enqueued, 0);
        assert.equal(result.summary.candidates, 0);
        assert.equal(result.queued, 0);
        assert.equal((result.state?.consecutive_failures ?? 0) >= 1, true);
      },
    ),
    { seed: propertySeed(171012), numRuns: 4 },
  );
});

test("wave171d property: owner console rejects invalid UTF-8 JSON bytes before dispatch", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(0x80, 0xff, 0xc0, 0xf5), async (badByte) => {
      await withTmp("mapr-w171d-console-utf8-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const calls: unknown[] = [];
        const server = createOwnerConsoleServer({
          selfAddress: PEER,
          queue,
          readLedger: async () => [],
          readInbox: async () => [],
          readOwnerNotes: async () => [],
          approve: async () => ({ ok: true }),
          deny: async () => ({ ok: true }),
          sendRequest: async () => ({ ok: true }),
          sendTask: async (body) => {
            calls.push(body);
            return { ok: true, request_id: "task-utf8" };
          },
        });
        await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
        try {
          const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
          const prefix = new TextEncoder().encode('{"goal":"abc');
          const suffix = new TextEncoder().encode('","to":"0x1111111111111111111111111111111111111111"}');
          const body = new Uint8Array(prefix.length + 1 + suffix.length);
          body.set(prefix, 0);
          body[prefix.length] = badByte;
          body.set(suffix, prefix.length + 1);
          const response = await fetch(`${base}/api/tasks`, {
            method: "POST",
            headers: { "X-MAPR-Owner": "1", "Content-Type": "application/json" },
            body,
          });
          assert.equal(response.status, 400);
          assert.deepEqual(calls, []);
        } finally {
          server.closeAllConnections?.();
          await new Promise<void>((resolve) => server.close(() => resolve()));
        }
      });
    }),
    { seed: propertySeed(171013), numRuns: 4 },
  );
});
