import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { privateKeyToAccount } from "viem/accounts";
import { AccountStore } from "./accounts.ts";
import { pruneSentMessages } from "./bot-bridge.ts";
import { appendJsonLineBounded } from "./boundedJsonl.ts";
import { appendInboxOnce, readInbox, type InboxEntry } from "./inbox.ts";
import { authorizeMcpSend, MAX_MCP_APPROVAL_FILES } from "./mcp.ts";
import {
  LEDGER_GENESIS_PREV_HASH,
  appendLedger,
  buildLedgerEntry,
  computeEntryHash,
  readLedger,
  verifyLedger,
  type LedgerEntry,
} from "./ledger.ts";
import { RevocationDedup, RevocationStore } from "./revocations.ts";
import { GroupMemberCache } from "./senderPolicy.ts";
import { TaskStore, MAX_TASK_ROUND_HISTORY } from "./taskStore.ts";
import { TriggerStore, type TriggerConfig, type TriggerState } from "./triggers.ts";

const STRESS_EVENTS = 10_000;
const LEDGER_TEST_KEY = `0x${"11".repeat(32)}` as const;
const LEDGER_TEST_SIGNER = privateKeyToAccount(LEDGER_TEST_KEY).address.toLowerCase();

function address(i: number): string {
  return `0x${i.toString(16).padStart(40, "0")}`;
}

async function tmpDir(prefix: string): Promise<string> {
  return mkdtemp(path.join(os.tmpdir(), prefix));
}

function group(id: string, members: string[]) {
  return {
    id,
    members: async () => members.map((member) => ({ accountIdentifiers: [{ identifier: member }] })),
  };
}

function inboxEntry(i: number): InboxEntry {
  return {
    received_at: new Date(i).toISOString(),
    from: address(1),
    request_id: `request-${i}`,
    grant_id: `grant-${i}`,
    payload: { scope: "calendar.free_busy", date_from: "2026-01-01", date_to: "2026-01-02", busy: [] },
  };
}

test("stress: revocation verification windows and persisted revocations stay bounded", async () => {
  const dedup = new RevocationDedup({ maxVerifyAddresses: 32, verifyIntervalMs: 60_000, globalVerifyIntervalMs: 0 });
  for (let i = 0; i < STRESS_EVENTS; i += 1) dedup.markVerify(address(i + 1), i);
  assert.ok(dedup.verificationWindowSize() <= 32);
  assert.ok(dedup.verificationWindowSize() > 0);

  const dir = await tmpDir("bounded-revocations-");
  const file = path.join(dir, "revoked.json");
  const entries = Array.from({ length: STRESS_EVENTS }, (_, i) => ({
    address: address(i + 1),
    at: new Date(i).toISOString(),
    sender: address(999999),
    conversation_id: "group-1",
  }));
  await writeFile(file, JSON.stringify(entries), "utf8");
  const store = new RevocationStore(file, { maxEntries: 32 });
  await store.load();
  assert.ok(store.list().length <= 32);
  await store.add({ address: address(STRESS_EVENTS + 1), at: new Date(STRESS_EVENTS).toISOString(), sender: address(999999), conversation_id: "group-1" });
  assert.ok(store.list().length <= 32);
  assert.equal(store.has(address(STRESS_EVENTS + 1), "group-1"), true);
  const persisted = JSON.parse(await readFile(file, "utf8"));
  const exact = persisted.filter((entry: { revocation_overflow?: boolean }) => entry.revocation_overflow !== true);
  const overflowMarkers = persisted.filter((entry: { revocation_overflow?: boolean }) => entry.revocation_overflow === true);
  assert.ok(exact.length <= 32);
  assert.ok(overflowMarkers.length <= 1);
  assert.equal(store.has(address(1), "group-1"), true);
});

test("stress: group member cache evicts cold groups instead of growing per conversation", async () => {
  const cache = new GroupMemberCache(60_000, 24);
  for (let i = 0; i < STRESS_EVENTS; i += 1) {
    assert.equal(await cache.allows(address(1), group(`group-${i}`, [address(1)])), true);
  }
  assert.ok(cache.size() <= 24);
});

test("stress: task store and nested round histories remain bounded", async () => {
  const dir = await tmpDir("bounded-tasks-");
  const file = path.join(dir, "tasks.json");
  const records = Array.from({ length: STRESS_EVENTS }, (_, i) => ({
    request_id: `task-${i}`,
    task: { kind: "task", request_id: `task-${i}`, to: address(1), goal: "x", acceptance: ["x"], round: 1 },
    results: i === STRESS_EVENTS - 1
      ? Array.from({ length: STRESS_EVENTS }, (_, j) => ({ kind: "result", request_id: `task-${i}`, to: address(1), round: (j % MAX_TASK_ROUND_HISTORY) + 1, summary: "x", evidence: [] }))
      : [],
    verdicts: [],
    status: i % 2 === 0 ? "completed" : "pending",
    created_at: new Date(i).toISOString(),
    updated_at: new Date(i).toISOString(),
  }));
  await writeFile(file, JSON.stringify(records), "utf8");
  const store = new TaskStore(file, { maxTasks: 32 });
  await store.load();
  assert.ok(store.list().length <= 32);
  assert.ok(store.list().every((record) => record.results.length <= MAX_TASK_ROUND_HISTORY));
  await store.add({ kind: "task", request_id: "task-new", to: address(1), goal: "x", acceptance: ["x"], round: 1 });
  assert.ok(store.list().length <= 32);
  const persisted = JSON.parse(await readFile(file, "utf8"));
  assert.ok(persisted.length <= 32);
});

test("stress: trigger definitions remain bounded", async () => {
  const dir = await tmpDir("bounded-triggers-");
  const file = path.join(dir, "triggers.json");
  const base: TriggerConfig = {
    id: "trigger-0",
    enabled: false,
    account_id: "acct",
    query: "",
    action: "gmail.send",
    action_params_template: {},
    max_per_hour: 1,
    poll_interval_ms: 60_000,
  };
  const states: TriggerState[] = Array.from({ length: STRESS_EVENTS }, (_, i) => ({ ...base, id: `trigger-${i}`, seen_ids: [] }));
  await writeFile(file, JSON.stringify(states), "utf8");
  const store = new TriggerStore(file, { maxTriggers: 32 });
  await store.load();
  assert.ok(store.list().length <= 32);
  assert.equal(await store.add({ ...base, id: "trigger-new" }), "full");
  const persisted = JSON.parse(await readFile(file, "utf8"));
  assert.ok(persisted.length <= 32);
});

test("stress: response inbox retains only the newest bounded window", async () => {
  const dir = await tmpDir("bounded-inbox-");
  const file = path.join(dir, "inbox.json");
  await writeFile(file, JSON.stringify(Array.from({ length: STRESS_EVENTS }, (_, i) => inboxEntry(i))), "utf8");
  await appendInboxOnce(file, inboxEntry(STRESS_EVENTS), { maxEntries: 64 });
  const all = await readInbox(file);
  assert.ok(all.length <= 64);
  assert.equal(all.at(-1)?.grant_id, `grant-${STRESS_EVENTS}`);
});

test("stress: bounded JSONL files converge under line and byte caps", async () => {
  const dir = await tmpDir("bounded-jsonl-");
  const file = path.join(dir, "events.jsonl");
  const seed = Array.from({ length: STRESS_EVENTS }, (_, i) => JSON.stringify({ seq: i, event: "probe" })).join("\n") + "\n";
  await writeFile(file, seed, "utf8");
  await appendJsonLineBounded(file, { seq: STRESS_EVENTS, event: "probe" }, { maxLines: 64, maxBytes: 4096 });
  const text = await readFile(file, "utf8");
  const lines = text.trim().split("\n");
  assert.ok(lines.length <= 64);
  assert.ok(Buffer.byteLength(text, "utf8") <= 4096);
  assert.equal(JSON.parse(lines.at(-1)!).seq, STRESS_EVENTS);
});


test("stress: account metadata remains bounded", async () => {
  const dir = await tmpDir("bounded-accounts-");
  const file = path.join(dir, "accounts.json");
  const entries = Array.from({ length: STRESS_EVENTS }, (_, i) => ({
    id: `acct-${i}`,
    service: "gmail",
    label: `account ${i}`,
    cred_path: `cred-${i}.json`,
  }));
  await writeFile(file, JSON.stringify(entries), "utf8");
  const store = new AccountStore(file, { maxAccounts: 32 });
  await store.load();
  assert.ok(store.list().length <= 32);
  assert.equal(await store.add({ id: "acct-new", service: "gmail", label: "new", cred_path: "new.json" }), "full");
  const persisted = JSON.parse(await readFile(file, "utf8"));
  assert.ok(persisted.length <= 32);
});

test("stress: bot-bridge sent archive prunes 10000 files without retaining the directory listing", async () => {
  const dir = await tmpDir("bounded-sent-");
  const sent = path.join(dir, "sent");
  await mkdir(sent, { recursive: true });
  for (let i = 0; i < STRESS_EVENTS; i += 1) {
    await writeFile(path.join(sent, `${String(i).padStart(8, "0")}-message.txt`), "x", "utf8");
  }
  await pruneSentMessages(sent, 32);
  assert.equal((await readdir(sent)).length, 32);
});

function chainEntry(seq: number, prevHash: string): LedgerEntry {
  const entry: LedgerEntry = {
    ...buildLedgerEntry({ now: new Date(seq), kind: "request_sent", requestId: `stress-${seq}` }),
    seq,
    prev_hash: prevHash,
  };
  entry.entry_hash = computeEntryHash(prevHash, entry);
  return entry;
}


test("stress: local MCP approval files converge instead of accumulating", async () => {
  const dir = await tmpDir("bounded-mcp-approvals-");
  const approvalDir = path.join(dir, "mcp-approvals");
  await mkdir(approvalDir, { recursive: true });
  const expiresAt = Date.now() + 60_000;
  for (let i = 0; i < STRESS_EVENTS; i += 1) {
    await writeFile(path.join(approvalDir, `${String(i).padStart(8, "0")}.json`), JSON.stringify({ roomId: "room", text: "x", expiresAt }), "utf8");
  }
  await authorizeMcpSend(dir, "room", "x");
  const remaining = await readdir(approvalDir);
  assert.ok(remaining.length <= MAX_MCP_APPROVAL_FILES);
});

test("stress: ledger replay compacts to a verified bounded hash-chain tail", async () => {
  const dir = await tmpDir("bounded-ledger-");
  const file = path.join(dir, "ledger.jsonl");
  const entries: LedgerEntry[] = [];
  let prevHash = LEDGER_GENESIS_PREV_HASH;
  for (let seq = 1; seq < STRESS_EVENTS; seq += 1) {
    const entry = chainEntry(seq, prevHash);
    entries.push(entry);
    prevHash = entry.entry_hash!;
  }
  await writeFile(file, entries.map((entry) => JSON.stringify(entry)).join("\n") + "\n", "utf8");
  await appendLedger(file, buildLedgerEntry({
    now: new Date(STRESS_EVENTS),
    kind: "request_sent",
    requestId: `stress-${STRESS_EVENTS}`,
  }), { maxEntries: 128, keepEntries: 64, baseSignerKey: LEDGER_TEST_KEY });
  const retained = await readLedger(file);
  assert.ok(retained.length <= 128);
  assert.ok(retained.length > 0);
  assert.equal(retained.at(-1)?.seq, STRESS_EVENTS);
  const verification = await verifyLedger(file, { baseSigner: LEDGER_TEST_SIGNER });
  assert.equal(verification.ok, true);
  assert.equal(verification.head?.seq, STRESS_EVENTS);
  for (let extra = 1; extra <= 200; extra += 1) {
    await appendLedger(file, buildLedgerEntry({
      now: new Date(STRESS_EVENTS + extra),
      kind: "request_sent",
      requestId: `stress-${STRESS_EVENTS + extra}`,
    }), { maxEntries: 128, keepEntries: 64, baseSignerKey: LEDGER_TEST_KEY });
  }
  const afterCompactedBase = await verifyLedger(file, { baseSigner: LEDGER_TEST_SIGNER });
  assert.equal(afterCompactedBase.ok, true);
  assert.equal(afterCompactedBase.head?.seq, STRESS_EVENTS + 200);
  assert.ok((await readLedger(file)).length <= 128);
});
