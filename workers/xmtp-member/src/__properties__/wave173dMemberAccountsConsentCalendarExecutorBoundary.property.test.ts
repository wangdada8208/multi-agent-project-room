import assert from "node:assert/strict";
import { mkdir, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { AccountStore } from "../accounts.ts";
import { buildSafeActivityEvent, queryLocalActivity } from "../activity.ts";
import { freeBusy, loadCalendar } from "../calendar.ts";
import { composeReply } from "../composeReply.ts";
import { approveConsent, type ConsentActionDeps } from "../consentActions.ts";
import { consentCardView } from "../consentCardView.ts";
import { ConsentQueue, type PendingConsent } from "../consentQueue.ts";
import { decodeEnvelope, type TaskEnvelope } from "../envelope.ts";
import { buildResult } from "../executor.ts";
import { hashPayload } from "../grant.ts";
import { buildLedgerEntry } from "../ledger.ts";
import { completeWithFetch } from "../modelComplete.ts";
import { buildOwnerNote } from "../ownerNote.ts";
import { buildPointerBeacon, PointerBeaconReducer } from "../pointerBeacon.ts";
import { checkScopeConstraints, normalizePolicy } from "../policy.ts";
import { PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const OWNER = "0x1111111111111111111111111111111111111111";
const REQUESTER = "0x2222222222222222222222222222222222222222";
const SELF = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const OWNER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
const NOW = new Date("2026-12-01T12:00:00.000Z");
const CONTROLS = ["\u0007", "\u0085", "\u200b", "\u200e", "\u2028", "\u2060", "\ufeff"] as const;
const CONTROL_RE = /(?![\t\r\n])[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;
const PARAMS = { to: ["boss@example.com"], subject: "周报", body: "本周进展。" };

function consentItem(overrides: Record<string, unknown> = {}): Omit<PendingConsent, "status" | "kind" | "expires_at"> & { kind?: "data" | "action"; expires_at?: string } {
  return {
    request_id: "req-173d",
    requester: REQUESTER,
    conversation_id: "group-173d",
    scope: "gmail.send",
    purpose: "代发一封周报",
    constraints: { date_from: "", date_to: "" },
    created_at: NOW.toISOString(),
    kind: "action",
    params: PARAMS,
    params_hash: hashPayload(PARAMS),
    expires_at: new Date(NOW.getTime() + 60 * 60_000).toISOString(),
    ...overrides,
  } as Omit<PendingConsent, "status" | "kind" | "expires_at"> & { kind?: "data" | "action"; expires_at?: string };
}

function persistedConsent(overrides: Record<string, unknown> = {}) {
  return {
    ...consentItem(overrides),
    status: "pending",
  };
}

async function writePersistedQueue(file: string, rows: unknown[]): Promise<void> {
  await writeFile(file, `${JSON.stringify(rows)}\n`, { encoding: "utf8", mode: 0o600 });
}

function actionDeps(queue: ConsentQueue, execute: () => Promise<any>, sent: string[]): ConsentActionDeps {
  return {
    selfAddress: SELF,
    privateKey: OWNER_KEY,
    queue,
    connectors: [{
      id: "fake-gmail",
      scopes: ["gmail.send"],
      fetch: async () => ({}),
      execute: async () => execute(),
    }],
    send: async (_conversation, text) => { sent.push(text); },
    appendLedger: async () => {},
    now: () => new Date(NOW.getTime() + 1000),
  };
}

function sampleTask(): TaskEnvelope {
  return {
    kind: "task",
    request_id: "task-173d",
    to: SELF,
    goal: "给出一句结果",
    acceptance: ["结果清楚"],
    round: 1,
  };
}

test("wave173d property: account labels reject invisible Unicode controls before memory and disk use", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROLS), async (control) => {
      await withTmp("wave173d-account-label-", async (dir) => {
        const file = path.join(dir, "accounts.json");
        const entry = {
          id: "work-mail",
          service: "gmail" as const,
          label: `work${control}mail`,
          cred_path: "work.json",
        };
        const store = new AccountStore(file);
        assert.equal(await store.add(entry), "invalid");
        assert.deepEqual(store.list(), []);
        await writeFile(file, JSON.stringify([entry]), { encoding: "utf8", mode: 0o600 });
        await assert.rejects(new AccountStore(file).load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(173001), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: email receipt policy queries reject invisible Unicode controls", async () => {
  await fc.assert(
    fc.property(fc.constantFrom(...CONTROLS), (control) => {
      const policy = normalizePolicy({ max_range_days: 7 });
      const result = checkScopeConstraints(policy, {
        scope: "email.receipt",
        constraints: {
          query: `receipt${control}search`,
          date_from: "2026-12-01",
          date_to: "2026-12-02",
        },
      });
      assert.deepEqual(result, { ok: false, reason: "out_of_scope" });
    }),
    { seed: propertySeed(173002), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: durable account state rejects symlinked ancestor directories", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("read", "write"), async (mode) => {
      await withTmp("wave173d-account-ancestor-", async (dir) => {
        const real = path.join(dir, "real");
        await mkdir(path.join(real, "nested"), { recursive: true });
        const link = path.join(dir, "linked");
        await symlink(real, link, "dir");
        const file = path.join(link, "nested", "accounts.json");
        const entry = {
          id: "work-mail",
          service: "gmail" as const,
          label: "work mail",
          cred_path: "work.json",
        };
        if (mode === "read") {
          await writeFile(file, JSON.stringify([entry]), { encoding: "utf8", mode: 0o600 });
          await assert.rejects(new AccountStore(file).load(), /symlink/i);
        } else {
          const store = new AccountStore(file);
          await assert.rejects(store.add(entry), /symlink|unsafe_write_directory/i);
          assert.deepEqual(store.list(), []);
        }
      });
    }),
    { seed: propertySeed(173003), numRuns: 8 },
  );
});

test("wave173d property: persisted consent rows reject unknown keys that could bypass redaction", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("payload", "content", "extra_secret"), async (key) => {
      await withTmp("wave173d-consent-extra-", async (dir) => {
        const file = path.join(dir, "consents.json");
        const row = { ...persistedConsent(), [key]: { secret: "must-not-roundtrip" } };
        await writePersistedQueue(file, [row]);
        await assert.rejects(new ConsentQueue(file).load(), /corrupt/i, key);
      });
    }),
    { seed: propertySeed(173004), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: persisted consent rows reject malformed core fields instead of normalizing toward replay", async () => {
  const mutations = [
    "invalid_kind",
    "requester_control",
    "conversation_control",
    "scope_control",
    "purpose_control",
    "constraints_bad",
    "params_hash_bad",
  ] as const;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...mutations), fc.constantFrom(...CONTROLS), async (mutation, control) => {
      await withTmp("wave173d-consent-core-", async (dir) => {
        const file = path.join(dir, "consents.json");
        const row = persistedConsent() as Record<string, unknown>;
        if (mutation === "invalid_kind") row.kind = "ACTION";
        if (mutation === "requester_control") row.requester = `${REQUESTER}${control}`;
        if (mutation === "conversation_control") row.conversation_id = `group${control}173d`;
        if (mutation === "scope_control") row.scope = `gmail${control}.send`;
        if (mutation === "purpose_control") row.purpose = `代发${control}周报`;
        if (mutation === "constraints_bad") row.constraints = { date_from: "2026-02-31", date_to: "2026-12-01" };
        if (mutation === "params_hash_bad") row.params_hash = "not-a-sha256";
        await writePersistedQueue(file, [row]);
        await assert.rejects(new ConsentQueue(file).load(), /corrupt/i, mutation);
      });
    }),
    { seed: propertySeed(173005), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: consent insertion rejects malformed items before any durable write", async () => {
  const mutations = ["request_id_control", "purpose_control", "constraints_bad", "params_too_deep", "extra_key"] as const;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...mutations), fc.constantFrom(...CONTROLS), async (mutation, control) => {
      await withTmp("wave173d-consent-add-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const item = consentItem() as Record<string, unknown>;
        if (mutation === "request_id_control") item.request_id = `req${control}173d`;
        if (mutation === "purpose_control") item.purpose = `代发${control}周报`;
        if (mutation === "constraints_bad") item.constraints = { date_from: "2026-12-02", date_to: "2026-12-01" };
        if (mutation === "params_too_deep") {
          let deep: Record<string, unknown> = { leaf: true };
          for (let depth = 0; depth < 10; depth += 1) deep = { next: deep };
          item.params = deep;
          item.params_hash = hashPayload(deep);
        }
        if (mutation === "extra_key") item.payload = { secret: true };
        await assert.rejects(queue.add(item as never), /invalid_consent_item/i, mutation);
        assert.deepEqual(queue.list(), []);
      });
    }),
    { seed: propertySeed(173006), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: consent receipt patches reject malformed fields without changing state", async () => {
  const mutations = ["attempt_control", "outbox_control", "resend_negative", "resend_over_cap", "result_status_bad", "receipt_control", "summary_control"] as const;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...mutations), fc.constantFrom(...CONTROLS), async (mutation, control) => {
      await withTmp("wave173d-consent-patch-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        assert.equal(await queue.add(consentItem()), "added");
        assert.notEqual(await queue.claim("req-173d", "approved", NOW), null);
        const patch: Record<string, unknown> = {};
        if (mutation === "attempt_control") patch.attempt_at = `2026-12-01T12:00:00.000Z${control}`;
        if (mutation === "outbox_control") patch.outbox = `MAPR1 ${control}{}`;
        if (mutation === "resend_negative") patch.resend_count = -1;
        if (mutation === "resend_over_cap") patch.resend_count = 11;
        if (mutation === "result_status_bad") patch.result_status = `executed${control}`;
        if (mutation === "receipt_control") patch.result_receipt = `receipt${control}`;
        if (mutation === "summary_control") patch.result_summary = `sent${control}`;
        await assert.rejects(
          queue.transition("req-173d", "executing", NOW, patch as never),
          /invalid_consent_patch/i,
          mutation,
        );
        assert.equal(queue.get("req-173d")?.status, "approved");
      });
    }),
    { seed: propertySeed(173007), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: malformed connector disclosure payloads are never signed or sent", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("busy_not_array", "extra_secret", "bad_slot"), async (mutation) => {
      await withTmp("wave173d-disclosure-shape-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        assert.equal(await queue.add(consentItem({
          request_id: `data-${mutation}`,
          scope: "calendar.free_busy",
          constraints: { date_from: "2026-12-01", date_to: "2026-12-02" },
          kind: "data",
          params: undefined,
          params_hash: undefined,
        })), "added");
        const payload: Record<string, unknown> = {
          scope: "calendar.free_busy",
          date_from: "2026-12-01",
          date_to: "2026-12-02",
          busy: [],
        };
        if (mutation === "busy_not_array") payload.busy = "not-an-array";
        if (mutation === "extra_secret") payload.secret = "connector-private";
        if (mutation === "bad_slot") payload.busy = [{ start: "not-a-date", end: "2026-12-01T01:00:00.000Z" }];
        const sent: string[] = [];
        const result = await approveConsent(`data-${mutation}`, {
          selfAddress: SELF,
          privateKey: OWNER_KEY,
          queue,
          connectors: [{
            id: "fake-calendar",
            scopes: ["calendar.free_busy"],
            fetch: async () => payload,
          }],
          send: async (_conversation, text) => { sent.push(text); },
          appendLedger: async () => {},
          now: () => new Date(NOW.getTime() + 1000),
        });
        assert.deepEqual(result, { ok: false, reason: "no_connector" });
        assert.equal(queue.get(`data-${mutation}`)?.status, "pending");
        assert.deepEqual(sent, []);
      });
    }),
    { seed: propertySeed(173008), numRuns: 12 },
  );
});

test("wave173d property: malformed connector action receipts collapse to a safe uncertain receipt", async () => {
  const mutations = ["invalid_status", "receipt_control", "summary_control", "summary_long"] as const;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...mutations), fc.constantFrom(...CONTROLS), async (mutation, control) => {
      await withTmp("wave173d-action-receipt-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        assert.equal(await queue.add(consentItem()), "added");
        const receipt: Record<string, unknown> = { status: "executed", external_id: "g-1", summary: "sent" };
        if (mutation === "invalid_status") receipt.status = `executed${control}`;
        if (mutation === "receipt_control") receipt.external_id = `g-1${control}`;
        if (mutation === "summary_control") receipt.summary = `sent${control}`;
        if (mutation === "summary_long") receipt.summary = "x".repeat(501);
        const sent: string[] = [];
        const result = await approveConsent("req-173d", actionDeps(queue, async () => receipt, sent));
        assert.deepEqual(result, { ok: true });
        assert.equal(queue.get("req-173d")?.status, "uncertain");
        assert.equal(queue.get("req-173d")?.result_status, "uncertain");
        assert.equal(sent.length, 1);
        const decoded = decodeEnvelope(sent[0]);
        assert.equal(decoded?.kind, "action_result");
        if (decoded?.kind === "action_result") {
          assert.equal(decoded.status, "uncertain");
          assert.equal(CONTROL_RE.test(decoded.receipt ?? ""), false);
          assert.equal(CONTROL_RE.test(decoded.summary ?? ""), false);
          assert.ok((decoded.summary ?? "").length <= 500);
        }
      });
    }),
    { seed: propertySeed(173009), numRuns: 16 },
  );
});

test("wave173d property: composeReply isolates completion failures and bounds unsafe model text", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROLS), async (control) => {
      const fallback = await composeReply({
        shouldReply: true,
        selfName: "Codex",
        inbound: "hello",
        complete: async () => { throw new Error(`model ${control} failed`); },
      });
      assert.equal(fallback, "收到，本轮由 Codex 处理。");

      const noisy = `ok${control}${"x".repeat(70_000)}`;
      const outbound = await composeReply({
        shouldReply: true,
        selfName: "Codex",
        inbound: "hello",
        complete: async () => noisy,
      });
      assert.ok(outbound !== null);
      assert.ok(Buffer.byteLength(outbound ?? "", "utf8") <= 64 * 1024);
      assert.equal(CONTROL_RE.test(outbound ?? ""), false);
    }),
    { seed: propertySeed(173010), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d boundary: composeReply times out a hung completion instead of blocking the turn", async () => {
  const started = Date.now();
  const outbound = await composeReply({
    shouldReply: true,
    selfName: "Codex",
    inbound: "hello",
    timeoutMs: 5,
    complete: () => new Promise<string>(() => {}),
  });
  assert.equal(outbound, "收到，本轮由 Codex 处理。");
  assert.ok(Date.now() - started < 1000);
});

test("wave173d property: model prompts reject oversized or invisibly controlled input before network", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("control", "oversize", "empty"), fc.constantFrom(...CONTROLS), async (mutation, control) => {
      let calls = 0;
      let prompt = "answer briefly";
      if (mutation === "control") prompt = `answer${control}briefly`;
      if (mutation === "oversize") prompt = "x".repeat(64 * 1024 + 1);
      if (mutation === "empty") prompt = "";
      await assert.rejects(
        completeWithFetch({
          apiKey: "test-token",
          url: "https://model.example/complete",
          prompt,
          fetchImpl: async () => {
            calls += 1;
            return Response.json({ text: "unreachable" });
          },
        }),
        /invalid_model_prompt/i,
        mutation,
      );
      assert.equal(calls, 0);
    }),
    { seed: propertySeed(173011), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: model responses strip invisible controls while preserving ordinary whitespace", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROLS), async (control) => {
      const text = await completeWithFetch({
        apiKey: "test-token",
        url: "https://model.example/complete",
        prompt: "answer briefly",
        fetchImpl: async () => Response.json({ text: `done${control}\n\tok` }),
      });
      assert.equal(text, "done\n\tok");
      assert.equal(CONTROL_RE.test(text), false);
    }),
    { seed: propertySeed(173012), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d boundary: model requests carry a bounded abort signal even without an engine wrapper", async () => {
  let sawAbortSignal = false;
  const text = await completeWithFetch({
    apiKey: "test-token",
    url: "https://model.example/complete",
    prompt: "answer briefly",
    fetchImpl: async (_url, init) => {
      sawAbortSignal = init?.signal instanceof AbortSignal;
      return Response.json({ text: "ok" });
    },
  });
  assert.equal(text, "ok");
  assert.equal(sawAbortSignal, true);
});

test("wave173d property: executor results reject malformed recipient addresses before encoding", async () => {
  await fc.assert(
    fc.property(fc.constantFrom("", "not-an-address", `0x${"1".repeat(39)}`, `${OWNER}\u200b`), (recipient) => {
      assert.throws(() => buildResult(sampleTask(), "plain result", recipient), /invalid_result_recipient/i);
    }),
    { seed: propertySeed(173013), numRuns: PROPERTY_RUNS },
  );
  const valid = buildResult(sampleTask(), "plain result", OWNER.toUpperCase());
  assert.equal(valid.to, OWNER);
});

test("wave173d property: local activity filters reject unknown enum values instead of silently emptying results", async () => {
  const entries = [buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "r1", peer: REQUESTER })];
  await fc.assert(
    fc.property(
      fc.constantFrom("kind_string", "kind_array", "status_string", "status_array"),
      fc.constantFrom(...CONTROLS),
      (mutation, control) => {
        const filter: Record<string, unknown> = {};
        if (mutation === "kind_string") filter.kind = `request_sent${control}`;
        if (mutation === "kind_array") filter.kind = ["request_sent", `request_sent${control}`];
        if (mutation === "status_string") filter.status = `ok${control}`;
        if (mutation === "status_array") filter.status = ["ok", `ok${control}`];
        assert.throws(() => queryLocalActivity(entries, filter as never), /invalid_activity_filter/i, mutation);
      },
    ),
    { seed: propertySeed(173014), numRuns: PROPERTY_RUNS },
  );
  assert.equal(queryLocalActivity(entries, { kind: "request_sent" }).entries.length, 1);
  assert.throws(() => buildSafeActivityEvent({
    room_id: "room", actor_kind: "agent", actor_id: SELF, kind: "k", status: "s", payload: {},
  } as never), /forbidden/);
});

test("wave173d property: pointer beacons reject malformed runtime variants before state changes", async () => {
  await fc.assert(
    fc.property(fc.constantFrom("bad_kind", "pin_with_glyph"), fc.constantFrom("bogus", "room-pin"), (mutation, badKind) => {
      if (mutation === "bad_kind") {
        assert.throws(() => buildPointerBeacon(
          { kind: badKind as never, messageId: "m-1", convSeq: 1 },
          { requestId: "beacon-1", to: "*" },
        ), /pointer_beacon_bad_kind/i);
        return;
      }
      const reducer = new PointerBeaconReducer();
      const outcome = reducer.apply({
        sender: OWNER,
        beacon: { kind: "room_pin", message_id: "m-1", glyph: "👍", conv_seq: 1 },
      });
      assert.equal(outcome, "invalid");
      assert.equal(reducer.pinnedMessageId(), null);
    }),
    { seed: propertySeed(173015), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: calendar events use strict timestamps and bounded metadata at both boundaries", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("us_date", "space_date", "rollover", "control_suffix"),
      fc.constantFrom(...CONTROLS),
      async (mutation, control) => {
        let start = "2026-12-01T09:00:00.000Z";
        if (mutation === "us_date") start = "12/01/2026";
        if (mutation === "space_date") start = "2026-12-01 09:00:00Z";
        if (mutation === "rollover") start = "2026-02-31T09:00:00.000Z";
        if (mutation === "control_suffix") start = `2026-12-01T09:00:00.000Z${control}`;
        const end = mutation === "rollover" ? "2026-03-01T10:00:00.000Z" : "2026-12-01T10:00:00.000Z";
        const payload = freeBusy([{ start, end }], { date_from: "2026-12-01", date_to: "2026-12-02" });
        assert.deepEqual(payload.busy, [], mutation);

        await withTmp("wave173d-calendar-", async (dir) => {
          const file = path.join(dir, "calendar.json");
          const valid = { start: "2026-12-01T09:00:00.000Z", end: "2026-12-01T10:00:00.000Z", title: "门诊" };
          const rows = [
            valid,
            { ...valid, title: `bad${control}title` },
            { ...valid, title: "x".repeat(201) },
            { start, end },
          ];
          await writeFile(file, JSON.stringify(rows), { encoding: "utf8", mode: 0o600 });
          assert.deepEqual(await loadCalendar(file), [valid], mutation);
        });
      },
    ),
    { seed: propertySeed(173016), numRuns: 16 },
  );
  const offset = freeBusy([
    { start: "2026-12-01T09:00:00+08:00", end: "2026-12-01T10:00:00+08:00" },
  ], { date_from: "2026-12-01", date_to: "2026-12-02" });
  assert.equal(offset.busy.length, 1);
});

test("wave173d property: consent card advanced fields stay exact when safe and bounded visible text when unsafe", async () => {
  await fc.assert(
    fc.property(fc.constantFrom(...CONTROLS), (control) => {
      const safe = consentCardView({
        request_id: "req-1",
        requester: REQUESTER,
        scope: "bank.transfer",
        kind: "action",
        status: "pending",
      }, NOW);
      assert.equal(safe.advancedScope, "bank.transfer");
      assert.equal(safe.advancedRequester, REQUESTER);

      const unsafe = consentCardView({
        request_id: "req-1",
        requester: `${REQUESTER}${control}`,
        scope: `bank${control}.transfer`,
        kind: "action",
        status: "pending",
        rule_hit: `house${control}:${"x".repeat(300)}`,
      }, NOW);
      for (const value of [unsafe.advancedScope, unsafe.advancedRequester, unsafe.advancedRuleHit ?? ""]) {
        assert.equal(CONTROL_RE.test(value), false, JSON.stringify(value));
      }
      assert.ok(unsafe.advancedScope.length <= 128);
      assert.ok(unsafe.advancedRequester.length <= 128);
      assert.ok((unsafe.advancedRuleHit ?? "").length <= 256);
    }),
    { seed: propertySeed(173017), numRuns: PROPERTY_RUNS },
  );
});

test("wave173d property: owner note actions use the closed string enum even for runtime type confusion", async () => {
  await fc.assert(
    fc.property(fc.constantFrom("object", "wrapper", "bad"), (mutation) => {
      const action = mutation === "object"
        ? { toString: () => "blocked" }
        : mutation === "wrapper"
          ? new String("blocked")
          : "bogus";
      const note = buildOwnerNote({
        selfName: "Codex",
        turnsSeen: 1,
        action: action as never,
        blockReason: "unapproved_day",
      });
      assert.equal(note.action, "silent");
      assert.equal(note.block_reason, null);
    }),
    { seed: propertySeed(173018), numRuns: PROPERTY_RUNS },
  );
  const valid = buildOwnerNote({ selfName: "Codex", turnsSeen: 1, action: "blocked", blockReason: "unapproved_day" });
  assert.equal(valid.action, "blocked");
  assert.equal(valid.block_reason, "unapproved_day");
});
