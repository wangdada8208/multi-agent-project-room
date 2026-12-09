import assert from "node:assert/strict";
import { chmod, mkdtemp, mkdir, rm, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { AccountStore } from "../accounts.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { InboxEntry } from "../inbox.ts";
import type { LedgerEntry } from "../ledger.ts";
import { loadLoopState } from "../localLoop.ts";
import { loadPolicy, normalizePolicy } from "../policy.ts";
import { RevocationRetries } from "../revocations.ts";
import { decideReply } from "../turnPolicy.ts";
import { TriggerEngine, TriggerStore, triggerRequestId, type TriggerConfig } from "../triggers.ts";
import { hexText, PROPERTY_RUNS, propertySeed } from "../__properties__/propertyTestUtils.ts";

const OWNER_KEY = `0x${"4".repeat(64)}`;
const SELF = privateKeyToAccount(OWNER_KEY as `0x${string}`).address.toLowerCase();
const VICTIM = `0x${"2".repeat(40)}`;
const SENDER = `0x${"3".repeat(40)}`;
const GROUP = "wave116d-group";
const NOW = new Date("2026-12-01T00:00:00.000Z");

async function withTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

test("wave116d: policy state is read through the no-follow bounded state boundary", async () => {
  if (process.platform === "win32") return;
  await withTmp("mapr-wave116d-policy-", async (dir) => {
    const outside = path.join(dir, "outside-policy.json");
    const linked = path.join(dir, "policy.json");
    await writeFile(outside, JSON.stringify({ max_range_days: 1 }), "utf8");
    await symlink(outside, linked);
    await assert.rejects(loadPolicy(linked), /symlink|refusing/i);

    const oversized = path.join(dir, "oversized-policy.json");
    await writeFile(oversized, `{"max_range_days":1}${" ".repeat(64 * 1024)}`, "utf8");
    await assert.rejects(loadPolicy(oversized), /too large|refusing/i);
  });
});

test("wave116d: an out-of-range low max_range_days never widens to the default span", () => {
  fc.assert(
    fc.property(
      fc.oneof(
        fc.integer({ min: -10_000, max: 0 }),
        fc.double({ min: -10_000, max: 0.999, noNaN: true, noDefaultInfinity: true })
      ),
      (days) => {
        assert.equal(normalizePolicy({ max_range_days: days }).max_range_days, 1);
      }
    ),
    { seed: propertySeed(116001), numRuns: PROPERTY_RUNS }
  );
});


test("wave116d: persisted loop indexes are strict safe nonnegative integers", async () => {
  await withTmp("mapr-wave116d-loop-", async (dir) => {
    for (const turnIndex of [-1, 1.5]) {
      const file = path.join(dir, `loop-${turnIndex}.json`);
      await writeFile(file, JSON.stringify({
        participants: ["Codex", "Claude"],
        selfName: "Codex",
        turnIndex,
        turnsSeen: 0,
        agentChain: 0,
        status: "active",
      }), "utf8");
      await assert.rejects(loadLoopState(file), /Invalid loop state structure/);
    }
  });
});

test("wave116d: Unicode names and broadcast suffixes are not falsely treated as mention boundaries", () => {
  fc.assert(
    fc.property(fc.constantFrom("三", "王", "李"), (suffix) => {
      assert.equal(decideReply({
        text: `@张${suffix} 请看一下`,
        selfName: "张",
        participants: ["张", "Claude"],
        turnIndex: 1,
      }).reply, false);
      assert.equal(decideReply({
        text: `@全体${suffix} 请看一下`,
        selfName: "Codex",
        participants: [],
        turnIndex: 0,
      }).reply, false);
    }),
    { seed: propertySeed(116004), numRuns: PROPERTY_RUNS }
  );
});

test("wave116d: malformed persisted turn indexes cannot crash mention scheduling", () => {
  fc.assert(
    fc.property(
      fc.oneof(
        fc.integer({ min: -1_000, max: -1 }),
        fc.double({ min: -1000, max: 1000, noNaN: true, noDefaultInfinity: true }).filter((n) => !Number.isInteger(n)),
        fc.constant(Number.MAX_SAFE_INTEGER + 1)
      ),
      (turnIndex) => {
        assert.doesNotThrow(() => decideReply({
          text: "继续讨论",
          selfName: "Codex",
          participants: ["Codex", "Claude"],
          turnIndex,
        }));
      }
    ),
    { seed: propertySeed(116002), numRuns: PROPERTY_RUNS }
  );
});

const BASE_TRIGGER: TriggerConfig = {
  id: "invoice-watch",
  enabled: true,
  account_id: "work-mail",
  query: "label:invoice",
  action: "gmail.send",
  action_params_template: {
    to: ["owner@example.com"],
    subject: "event {{external_event_id}}",
    body: "fixed seed trigger regression",
  },
  max_per_hour: 20,
  poll_interval_ms: 60_000,
};

async function triggerSetup(input: {
  historyPages?: Record<string, { history: unknown[]; historyId: string; nextPageToken?: string }>;
  messageIds?: string[];
  removeDuringFetch?: boolean;
  disableDuringFetch?: boolean;
}) {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-wave116d-trigger-"));
  const credDir = path.join(dir, "credentials");
  await mkdir(credDir, { recursive: true });
  const accounts = new AccountStore(path.join(dir, "accounts.json"));
  await accounts.load();
  await accounts.add({ id: "work-mail", service: "gmail", label: "work", cred_path: "work.json" });
  await writeFile(path.join(credDir, "work.json"), JSON.stringify({ access_token: "token-wave116d" }));
  await chmod(path.join(credDir, "work.json"), 0o600);

  const queue = new ConsentQueue(path.join(dir, "consents.json"));
  const triggers = new TriggerStore(path.join(dir, "triggers.json"));
  const ledger: LedgerEntry[] = [];
  const inbox: InboxEntry[] = [];
  const calls: string[] = [];
  const fetchImpl = (async (url: unknown) => {
    const u = String(url);
    calls.push(u);
    if (input.removeDuringFetch) {
      input.removeDuringFetch = false;
      await triggers.remove(BASE_TRIGGER.id);
    }
    if (input.disableDuringFetch) {
      input.disableDuringFetch = false;
      await triggers.setEnabled(BASE_TRIGGER.id, false);
    }
    if (u.includes("/history?")) {
      const params = new URL(u).searchParams;
      const token = params.get("pageToken") ?? (params.get("startHistoryId") === "H3" ? "p4" : "first");
      const page = input.historyPages?.[token] ?? { history: [], historyId: "H-final" };
      return Response.json(page);
    }
    if (u.includes("/messages?")) {
      return Response.json({ messages: (input.messageIds ?? []).map((id) => ({ id })) });
    }
    if (u.includes("format=metadata")) return Response.json({ historyId: "H-meta" });
    return Response.json({});
  }) as typeof fetch;

  const engine = new TriggerEngine({
    store: triggers,
    accounts,
    credDir,
    selfAddress: SELF,
    policy: normalizePolicy({}),
    queue,
    appendLedger: async (entry) => {
      ledger.push(entry);
    },
    approve: async () => ({ ok: true }),
    appendInbox: async (entry) => {
      inbox.push(entry);
      return true;
    },
    fetchImpl,
    now: () => NOW,
  });
  return { dir, queue, triggers, ledger, inbox, calls, engine };
}

test("wave116d: a truncated history page run advances only to the last processed record", async () => {
  const s = await triggerSetup({
    messageIds: ["h1", "h2", "h3", "h4"],
    historyPages: {
      first: { history: [{ id: "H1", messagesAdded: [{ message: { id: "h1" } }] }], historyId: "H-final", nextPageToken: "p2" },
      p2: { history: [{ id: "H2", messagesAdded: [{ message: { id: "h2" } }] }], historyId: "H-final", nextPageToken: "p3" },
      p3: { history: [{ id: "H3", messagesAdded: [{ message: { id: "h3" } }] }], historyId: "H-final", nextPageToken: "p4" },
      p4: { history: [{ id: "H4", messagesAdded: [{ message: { id: "h4" } }] }], historyId: "H-final" },
    },
  });
  try {
    await s.triggers.add(BASE_TRIGGER);
    await s.triggers.updateState(BASE_TRIGGER.id, { last_history_id: "H0", last_poll_at: NOW.toISOString() });
    await s.engine.pollDue();
    assert.equal(s.triggers.get(BASE_TRIGGER.id)?.last_history_id, "H3");
    await s.triggers.updateState(BASE_TRIGGER.id, { next_poll_at: undefined });
    await s.engine.pollDue();
    assert.equal(s.queue.get(triggerRequestId(BASE_TRIGGER.id, "h4"))?.status, "pending");
    assert.ok(s.calls.some((url) => url.includes("startHistoryId=H3")));
  } finally {
    await rm(s.dir, { recursive: true, force: true });
  }
});

test("wave116d: incremental history candidates are filtered by the configured Gmail query", async () => {
  const s = await triggerSetup({
    messageIds: ["matching"],
    historyPages: {
      first: {
        history: [
          { id: "H1", messagesAdded: [{ message: { id: "matching" } }] },
          { id: "H2", messagesAdded: [{ message: { id: "unrelated" } }] },
        ],
        historyId: "H2",
      },
    },
  });
  try {
    await s.triggers.add(BASE_TRIGGER);
    await s.triggers.updateState(BASE_TRIGGER.id, { last_history_id: "H0", last_poll_at: NOW.toISOString() });
    const summary = await s.engine.pollDue();
    assert.equal(summary.enqueued, 1);
    assert.equal(s.queue.get(triggerRequestId(BASE_TRIGGER.id, "matching"))?.status, "pending");
    assert.equal(s.queue.get(triggerRequestId(BASE_TRIGGER.id, "unrelated")), null);
  } finally {
    await rm(s.dir, { recursive: true, force: true });
  }
});

test("wave116d: removing a trigger while its network fetch is in flight cannot queue new work", async () => {
  const s = await triggerSetup({ messageIds: ["late-event"], removeDuringFetch: true });
  try {
    await s.triggers.add(BASE_TRIGGER);
    await s.triggers.updateState(BASE_TRIGGER.id, { last_poll_at: NOW.toISOString() });
    await s.engine.pollDue();
    assert.equal(s.queue.list().length, 0);
  } finally {
    await rm(s.dir, { recursive: true, force: true });
  }
});

test("wave116d: duplicate pending revocation keys make the durable retry store fail closed", async () => {
  await withTmp("mapr-wave116d-revocation-", async (dir) => {
    const file = path.join(dir, "pending.json");
    const entry = {
      address: VICTIM,
      conversationId: GROUP,
      sender: SENDER,
      requestId: "mr-wave116d",
      attempts: 0,
      nextAttemptAt: 1,
    };
    await writeFile(file, JSON.stringify([entry, entry]), "utf8");
    await assert.rejects(new RevocationRetries({ file }).load(), /corrupt/i);
  });
});

test("wave116d: fixed-seed query filtering never queues ids outside the server-side result window", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(8), async (suffix) => {
      const matching = `match-${suffix}`;
      const unrelated = `other-${suffix}`;
      const s = await triggerSetup({
        messageIds: [matching],
        historyPages: {
          first: {
            history: [
              { id: "H1", messagesAdded: [{ message: { id: matching } }] },
              { id: "H2", messagesAdded: [{ message: { id: unrelated } }] },
            ],
            historyId: "H2",
          },
        },
      });
      try {
        await s.triggers.add({ ...BASE_TRIGGER, id: `t-${suffix}`.slice(0, 64) });
        const id = `t-${suffix}`.slice(0, 64);
        await s.triggers.updateState(id, { last_history_id: "H0", last_poll_at: NOW.toISOString() });
        await s.engine.pollDue();
        assert.equal(s.queue.get(triggerRequestId(id, unrelated)), null);
      } finally {
        await rm(s.dir, { recursive: true, force: true });
      }
    }),
    { seed: propertySeed(116003), numRuns: 8 }
  );
});
