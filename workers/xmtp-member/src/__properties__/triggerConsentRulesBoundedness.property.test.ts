import assert from "node:assert/strict";
import { chmod, mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { AccountStore } from "../accounts.ts";
import { ConsentQueue, MAX_PENDING_ITEMS, MAX_PENDING_PER_REQUESTER, MAX_QUEUE_ITEMS } from "../consentQueue.ts";
import { normalizePolicy } from "../policy.ts";
import { mergeHubHouseRules, normalizeHubRoomSettings, TEAM_CONFIG_MAX_CHARS } from "../rulesEngine.ts";
import { MAX_SEEN_IDS, TriggerEngine, TriggerStore, triggerRequestId, type TriggerConfig } from "../triggers.ts";
import { propertySeed, stringOf, withTmp } from "./propertyTestUtils.ts";

const triggerIdChar = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-");
const triggerIdArb = stringOf(triggerIdChar, { minLength: 1, maxLength: 64 });
const eventIdArb = stringOf(triggerIdChar, { minLength: 1, maxLength: 128 });

test("property: trigger request ids stay canonical, deterministic, and collision-free", () => {
  fc.assert(
    fc.property(fc.array(fc.tuple(triggerIdArb, eventIdArb), { minLength: 1, maxLength: 80 }), (pairs) => {
      const byRequestId = new Map<string, [string, string]>();
      for (const [triggerId, eventId] of pairs) {
        const requestId = triggerRequestId(triggerId, eventId);
        assert.ok(requestId.length <= 64);
        assert.equal(triggerRequestId(triggerId, eventId), requestId);
        const prior = byRequestId.get(requestId);
        if (prior) assert.deepEqual(prior, [triggerId, eventId]);
        else byRequestId.set(requestId, [triggerId, eventId]);
      }
    }),
    { seed: propertySeed(40), numRuns: 80 }
  );
});

function triggerConfig(maxPerHour: number): TriggerConfig {
  return {
    id: "burst-watch",
    enabled: true,
    account_id: "work-mail",
    query: "label:invoice",
    action: "gmail.send",
    action_params_template: {
      to: ["owner@example.com"],
      subject: "event {{external_event_id}}",
      body: "trigger {{trigger_id}}",
    },
    max_per_hour: maxPerHour,
    poll_interval_ms: 60_000,
  };
}

test("property: duplicate high-frequency trigger deliveries keep cursor state, seen ids, and queue bounded", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.record({
        idNumbers: fc.array(fc.integer({ min: 0, max: 17 }), { minLength: 8, maxLength: 40 }),
        maxPerHour: fc.integer({ min: 1, max: 4 }),
        polls: fc.integer({ min: 2, max: 4 }),
      }),
      async ({ idNumbers, maxPerHour, polls }) => {
        await withTmp("mapr-pbt-trigger-burst-", async (dir) => {
          const credDir = path.join(dir, "credentials");
          await mkdir(credDir, { recursive: true });
          const credPath = path.join(credDir, "work.json");
          await writeFile(credPath, JSON.stringify({ access_token: "token" }));
          await chmod(credPath, 0o600);
          const accounts = new AccountStore(path.join(dir, "accounts.json"));
          await accounts.load();
          await accounts.add({ id: "work-mail", service: "gmail", label: "work", cred_path: "work.json" });
          const queue = new ConsentQueue(path.join(dir, "consents.json"));
          const store = new TriggerStore(path.join(dir, "triggers.json"));
          await store.add(triggerConfig(maxPerHour));
          await store.updateState("burst-watch", { last_poll_at: new Date("2026-11-20T00:00:00Z").toISOString() });

          const eventIds = idNumbers.map((n) => `m${n}`);
          const fetchImpl = (async (url: any) => {
            const u = String(url);
            if (u.includes("/messages?")) {
              return new Response(JSON.stringify({ messages: eventIds.map((id) => ({ id })) }), { status: 200 });
            }
            if (u.includes("/messages/")) {
              return new Response(JSON.stringify({ id: "m0", historyId: "H-burst" }), { status: 200 });
            }
            return new Response(JSON.stringify({ history: [], historyId: "H-burst" }), { status: 200 });
          }) as typeof fetch;

          let clockMs = Date.parse("2026-11-20T00:00:00Z");
          const engine = new TriggerEngine({
            store,
            accounts,
            credDir,
            selfAddress: "0x1111111111111111111111111111111111111111",
            policy: normalizePolicy({}),
            queue,
            appendLedger: async () => {},
            approve: async () => ({ ok: false, reason: "ask-only" }),
            fetchImpl,
            now: () => new Date(clockMs),
          });

          const uniqueEvents = new Set(eventIds).size;
          let lastQueued = 0;
          for (let poll = 0; poll < polls; poll += 1) {
            await engine.pollDue();
            const state = store.get("burst-watch")!;
            const items = queue.list();
            assert.ok(items.length >= lastQueued, "queued work must never disappear during duplicate replay");
            lastQueued = items.length;
            assert.ok(items.length <= uniqueEvents, "duplicate event delivery must never duplicate queued work");
            assert.equal(new Set(items.map((item) => item.request_id)).size, items.length);
            assert.ok(state.seen_ids.length <= MAX_SEEN_IDS);
            assert.ok((state.window_count ?? 0) <= maxPerHour);
            assert.ok(queue.pendingCount() <= MAX_PENDING_ITEMS);
            assert.ok(queue.pendingCount("0x1111111111111111111111111111111111111111") <= MAX_PENDING_PER_REQUESTER);
            clockMs += 61 * 60 * 1000;
          }
        });
      }
    ),
    { seed: propertySeed(41), numRuns: 10 }
  );
});

test("property: randomized consent bursts never exceed global or per-requester pending bounds", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.array(fc.record({
        id: fc.integer({ min: 0, max: 29 }),
        requester: fc.integer({ min: 0, max: 5 }),
      }), { minLength: 30, maxLength: 110 }),
      async (operations) => {
        await withTmp("mapr-pbt-consent-burst-", async (dir) => {
          const queue = new ConsentQueue(path.join(dir, "consents.json"));
          for (const [index, op] of operations.entries()) {
            const requester = `0x${String(op.requester).padStart(40, "0")}`;
            await queue.add({
              request_id: `burst-${op.id}`,
              requester,
              conversation_id: "conv",
              scope: "calendar.free_busy",
              purpose: "bounded burst",
              constraints: { date_from: "2026-11-01", date_to: "2026-11-02" },
              created_at: new Date(Date.parse("2026-11-01T00:00:00Z") + index).toISOString(),
            });
            assert.ok(queue.pendingCount() <= MAX_PENDING_ITEMS);
            assert.ok(queue.pendingCount(requester) <= MAX_PENDING_PER_REQUESTER);
            assert.ok(queue.list().length <= MAX_QUEUE_ITEMS);
            assert.equal(new Set(queue.list().map((item) => item.request_id)).size, queue.list().length);
          }
        });
      }
    ),
    { seed: propertySeed(42), numRuns: 8 }
  );
});

test("property: hub rule suggestions stay count-bounded and can never widen local authority", () => {
  fc.assert(
    fc.property(
      fc.record({
        scopes: fc.array(fc.tuple(
          stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789._"), { minLength: 1, maxLength: 80 }),
          fc.constantFrom("allow", "ask", "cannot", "bogus")
        ), { minLength: 0, maxLength: 100 }),
        notes: fc.array(fc.string({ maxLength: 400 }), { minLength: 0, maxLength: 50 }),
        markdown: fc.string({ maxLength: TEAM_CONFIG_MAX_CHARS + 400 }),
      }),
      ({ scopes, notes, markdown }) => {
        const normalized = normalizeHubRoomSettings({
          settings_version: 1,
          settings_json: {
            house_rules: { scopes: Object.fromEntries(scopes), notes },
            team_config_markdown: markdown,
          },
        });
        assert.ok(normalized);
        assert.ok(Object.keys(normalized.houseRules.scopes).length <= 64);
        assert.ok(normalized.houseRules.notes.length <= 32);
        assert.ok(normalized.houseRules.notes.every((note) => note.length <= 280));
        assert.ok(Object.values(normalized.houseRules.scopes).every((decision) => decision !== "allow"));
        assert.ok((normalized.teamConfigMarkdown ?? "").length <= TEAM_CONFIG_MAX_CHARS);
        const merged = mergeHubHouseRules({ allow: {}, max_range_days: 1, rules: { house: { "*": "cannot" }, actors: {} } }, normalized);
        assert.equal(merged.house["*"], "cannot", "hub suggestions must never loosen a local cannot floor");
      }
    ),
    { seed: propertySeed(43), numRuns: 60 }
  );
});
