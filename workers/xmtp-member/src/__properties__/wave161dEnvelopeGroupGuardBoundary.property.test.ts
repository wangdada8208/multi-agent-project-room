import assert from "node:assert/strict";
import { mkdtemp, mkdir, rm, truncate, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { decodeEnvelope, ENVELOPE_PREFIX } from "../envelope.ts";
import { buildResult } from "../executor.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { appendInboxOnce, readInbox, type InboxEntry } from "../inbox.ts";
import { verifyLedger } from "../ledger.ts";
import { loadLoopState } from "../localLoop.ts";
import { RevocationDedup, RevocationRetries, RevocationStore } from "../revocations.ts";
import { DEFAULT_STATE_FILE_MAX_BYTES } from "../secureFile.ts";
import { hasInvisibleUnicodeControlText } from "../textBoundary.ts";
import { TriggerStore } from "../triggers.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const TO = "0x1111111111111111111111111111111111111111";
const FROM = "0x2222222222222222222222222222222222222222";
const SENDER = "0x3333333333333333333333333333333333333333";
const INVISIBLE_CONTROLS = ["\u0085", "\u200b", "\u200e", "\u061c", "\u2060", "\ufeff", "\u2028", "\u2029", "\uD800"] as const;
const SURROGATE_RE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;

async function withWave161dTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  const base = "/var/tmp/agent-work/tmp";
  await mkdir(base, { recursive: true });
  const dir = await mkdtemp(path.join(base, `${prefix}-`));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function insertAt(value: string, insert: string, position: number): string {
  const at = Math.min(position, value.length);
  return `${value.slice(0, at)}${insert}${value.slice(at)}`;
}

function wire(value: unknown): string {
  return ENVELOPE_PREFIX + JSON.stringify(value);
}

function validRequestWire(requestId = "req-1", purpose = "check availability") {
  return {
    kind: "request",
    request_id: requestId,
    to: TO,
    scope: "calendar.free_busy",
    purpose,
    constraints: { date_from: "2026-10-05", date_to: "2026-10-09" },
  };
}

function sampleTask() {
  return {
    kind: "task" as const,
    request_id: "task-1",
    to: TO,
    goal: "answer",
    acceptance: ["complete"],
    round: 1,
  };
}

function validStoredTrigger(overrides: Record<string, unknown> = {}) {
  return {
    id: "invoice-watch",
    enabled: true,
    account_id: "work-mail",
    query: "label:invoice",
    action: "gmail.send",
    action_params_template: { to: ["owner@example.com"], subject: "s", body: "body" },
    max_per_hour: 5,
    poll_interval_ms: 60_000,
    seen_ids: [],
    ...overrides,
  };
}

function freeBusyEntry(overrides: Record<string, unknown> = {}): InboxEntry {
  return {
    received_at: "2026-10-01T08:00:00.000Z",
    from: FROM,
    request_id: "req-inbox",
    grant_id: "grant-inbox",
    payload: {
      scope: "calendar.free_busy",
      date_from: "2026-10-05",
      date_to: "2026-10-09",
      busy: [],
    },
    ...overrides,
  } as InboxEntry;
}

test("wave161d property: envelope machine identifiers reject invisible Unicode at every insertion point", async () => {
  await fc.assert(
    fc.property(fc.constantFrom(...INVISIBLE_CONTROLS), fc.integer({ min: 0, max: 5 }), (control, position) => {
      const requestId = insertAt("req-1", control, position);
      assert.equal(decodeEnvelope(wire(validRequestWire(requestId))), null);
    }),
    { seed: propertySeed(16101), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d property: envelope free text rejects hidden Unicode but keeps normal whitespace and joiners", async () => {
  await fc.assert(
    fc.property(
      fc.constantFrom(...INVISIBLE_CONTROLS),
      fc.constantFrom("request-purpose" as const, "task-goal" as const, "result-summary" as const, "verdict-challenge" as const),
      (control, field) => {
        if (field === "request-purpose") {
          assert.equal(decodeEnvelope(wire(validRequestWire("req-1", `check${control}this`))), null);
        } else if (field === "task-goal") {
          assert.equal(decodeEnvelope(wire({ ...sampleTask(), goal: `answer${control}well` })), null);
        } else if (field === "result-summary") {
          assert.equal(decodeEnvelope(wire({
            kind: "result", request_id: "task-1", to: TO, round: 1,
            summary: `done${control}well`, evidence: [],
          })), null);
        } else {
          assert.equal(decodeEnvelope(wire({
            kind: "verdict", request_id: "task-1", to: TO, round: 1,
            accepted: false, challenge: `missing${control}detail`,
          })), null);
        }
      }
    ),
    { seed: propertySeed(16102), numRuns: PROPERTY_RUNS }
  );

  const safe = decodeEnvelope(wire(validRequestWire("req-safe", "line one\nline two\t家族👨‍👩‍👧‍👦")));
  assert.equal(safe?.kind, "request");
  assert.equal(safe?.kind === "request" ? safe.purpose : "", "line one\nline two\t家族👨‍👩‍👧‍👦");
});

test("wave161d property: executor result truncation never emits a lone surrogate", async () => {
  await fc.assert(
    fc.property(fc.integer({ min: 1_995, max: 2_005 }), fc.integer({ min: 495, max: 505 }), (summaryPad, evidencePad) => {
      const modelText = JSON.stringify({
        summary: `${"s".repeat(summaryPad)}😀tail`,
        evidence: [`${"e".repeat(evidencePad)}😀tail`],
      });
      const result = buildResult(sampleTask(), modelText, TO);
      assert.ok(result.summary.length <= 2_000);
      assert.ok(result.evidence[0].length <= 500);
      assert.equal(SURROGATE_RE.test(result.summary), false);
      assert.equal(SURROGATE_RE.test(result.evidence[0]), false);
    }),
    { seed: propertySeed(16103), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d property: executor strips hidden Unicode while preserving real whitespace and emoji joiners", async () => {
  await fc.assert(
    fc.property(fc.constantFrom(...INVISIBLE_CONTROLS), unicodeText(0, 8), (control, noise) => {
      const joined = "家族👨‍👩‍👧‍👦";
      const result = buildResult(sampleTask(), `keep\n\t${noise}${joined}${control}done`, TO);
      if (control !== "\uD800") assert.equal(result.summary.includes(control), false);
      assert.equal(hasInvisibleUnicodeControlText(result.summary, { allowJoiners: true }), false);
      assert.equal(result.summary.includes("\n\t"), true);
      assert.equal(result.summary.includes(joined), true);
    }),
    { seed: propertySeed(16104), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d property: rolled-over trigger timestamps fail the whole store closed", async () => {
  const fields = ["last_poll_at", "window_start", "next_poll_at"] as const;
  const impossibleTimes = [
    "2026-02-31T00:00:00.000Z",
    "2026-01-01T24:00:00.000Z",
    "2027-02-29T00:00:00.000Z",
  ] as const;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...fields), fc.constantFrom(...impossibleTimes), async (field, value) => {
      await withWave161dTmp("mapr-w161d-trigger-time-", async (dir) => {
        const file = path.join(dir, "triggers.json");
        await writeFile(file, JSON.stringify([validStoredTrigger({ [field]: value })]));
        await assert.rejects(new TriggerStore(file).load(), /Triggers store is corrupt/);
      });
    }),
    { seed: propertySeed(16105), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d boundary: unusable malformed trigger timestamps are neutralized instead of trusted", async () => {
  await withWave161dTmp("mapr-w161d-trigger-malformed-time-", async (dir) => {
    const file = path.join(dir, "triggers.json");
    await writeFile(file, JSON.stringify([validStoredTrigger({
      last_poll_at: "not-a-time",
      window_start: "",
      next_poll_at: 0,
    })]));
    const store = new TriggerStore(file);
    await store.load();
    const loaded = store.get("invoice-watch");
    assert.equal(loaded?.last_poll_at, undefined);
    assert.equal(loaded?.window_start, undefined);
    assert.equal(loaded?.next_poll_at, undefined);
  });
});

test("wave161d boundary: strict valid trigger timestamps and legacy absent timestamps still load", async () => {
  await withWave161dTmp("mapr-w161d-trigger-valid-time-", async (dir) => {
    const file = path.join(dir, "triggers.json");
    const valid = validStoredTrigger({
      last_poll_at: "2026-11-20T12:00:00.123Z",
      window_start: "2026-11-20T10:00:00+02:00",
      next_poll_at: "2026-11-20T12:01:00.000Z",
    });
    await writeFile(file, JSON.stringify([valid, validStoredTrigger({ id: "legacy" })]));
    const store = new TriggerStore(file);
    await store.load();
    assert.equal(store.get("invoice-watch")?.next_poll_at, "2026-11-20T12:01:00.000Z");
    assert.equal(store.get("legacy")?.next_poll_at, undefined);
  });
});

test("wave161d property: persisted loop agent chains must be nonnegative safe integers", async () => {
  const cases = [
    ["infinite", "1e999"],
    ["fraction", "1.5"],
    ["negative", "-1"],
    ["unsafe", String(2 ** 53)],
  ] as const;
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: cases.length - 1 }), async (index) => {
      const [, serialized] = cases[index];
      await withWave161dTmp("mapr-w161d-loop-chain-", async (dir) => {
        const file = path.join(dir, "loop.json");
        await writeFile(file, `{"participants":["Codex"],"selfName":"Codex","turnIndex":0,"turnsSeen":0,"agentChain":${serialized},"status":"active"}`);
        await assert.rejects(loadLoopState(file), /Invalid loop state structure/);
      });
    }),
    { seed: propertySeed(16106), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d boundary: legacy loop state with no agentChain still migrates to zero", async () => {
  await withWave161dTmp("mapr-w161d-loop-legacy-", async (dir) => {
    const file = path.join(dir, "loop.json");
    await writeFile(file, JSON.stringify({
      participants: ["Codex"], selfName: "Codex", turnIndex: 2, turnsSeen: 2, status: "active",
    }));
    const state = await loadLoopState(file);
    assert.equal(state.agentChain, 0);
    assert.equal(state.turnIndex, 2);
  });
});

test("wave161d property: malformed inbox entries are rejected before they can persist", async () => {
  const mutations = [
    "bad-time" as const,
    "rolled-time" as const,
    "bad-from" as const,
    "control-request" as const,
    "long-grant" as const,
    "extra-key" as const,
    "bad-action-status" as const,
    "bad-disclosure" as const,
  ];
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: mutations.length - 1 }), async (index) => {
      await withWave161dTmp("mapr-w161d-inbox-bad-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const mutation = mutations[index];
        const entry: any = freeBusyEntry();
        if (mutation === "bad-time") entry.received_at = "not-a-time";
        if (mutation === "rolled-time") entry.received_at = "2026-02-31T00:00:00.000Z";
        if (mutation === "bad-from") entry.from = "not-an-address";
        if (mutation === "control-request") entry.request_id = "req\u200b-inbox";
        if (mutation === "long-grant") entry.grant_id = "g".repeat(257);
        if (mutation === "extra-key") entry.unexpected = true;
        if (mutation === "bad-action-status") entry.payload = { kind: "action_result", status: "bogus" };
        if (mutation === "bad-disclosure") entry.payload = { scope: "calendar.free_busy", date_from: "2026-10-09", date_to: "2026-10-05", busy: [] };
        await assert.rejects(appendInboxOnce(file, entry), /invalid_inbox_entry/);
        assert.deepEqual(await readInbox(file), []);
        await writeFile(file, JSON.stringify([entry]));
        await assert.rejects(readInbox(file), /Inbox is corrupt/);
      });
    }),
    { seed: propertySeed(16107), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d property: valid inbox disclosure and action-result shapes round-trip exactly", async () => {
  const payloads = [
    {
      scope: "calendar.free_busy" as const,
      date_from: "2026-10-05",
      date_to: "2026-10-09",
      busy: [{ start: "2026-10-05T09:00:00.000Z", end: "2026-10-05T10:00:00.000Z" }],
    },
    {
      scope: "email.receipt" as const,
      subject: "Invoice 😀",
      sent_at: "2026-10-05T09:00:00.000Z",
      attachment_name: "invoice.pdf",
      attachment_sha256: "0".repeat(64),
      body_excerpt: "line one\nline two",
    },
    { kind: "action_result" as const, status: "executed" as const, receipt: "external-1", summary: "done" },
    { kind: "action_result" as const, status: "uncertain" as const },
  ];
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: payloads.length - 1 }), async (index) => {
      await withWave161dTmp("mapr-w161d-inbox-valid-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const entry = freeBusyEntry({ grant_id: `grant-${index}`, payload: payloads[index] as any });
        assert.equal(await appendInboxOnce(file, entry), true);
        assert.deepEqual(await readInbox(file), [entry]);
      });
    }),
    { seed: propertySeed(16108), numRuns: PROPERTY_RUNS }
  );
});

test("wave161d boundary: undefined optional action-result fields are not persisted as schema keys", async () => {
  await withWave161dTmp("mapr-w161d-inbox-optional-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const entry = freeBusyEntry({
      payload: { kind: "action_result", status: "executed", receipt: undefined, summary: undefined } as any,
    });
    assert.equal(await appendInboxOnce(file, entry), true);
    assert.deepEqual(await readInbox(file), [
      freeBusyEntry({ payload: { kind: "action_result", status: "executed" } as any }),
    ]);
  });
});

test("wave161d property: revocation retry options, entries, clocks, and delays reject non-finite boundaries", async () => {
  const badOptions = [
    { maxPending: Number.NaN },
    { maxPending: 0 },
    { maxAttempts: Number.POSITIVE_INFINITY },
    { baseDelayMs: -1 },
    { stalledDelayMs: Number.NaN },
  ];
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: badOptions.length - 1 }), async (index) => {
      assert.throws(() => new RevocationRetries(badOptions[index]), /invalid_revocation_retry_options/);
    }),
    { seed: propertySeed(16109), numRuns: PROPERTY_RUNS }
  );

  const retries = new RevocationRetries({ stalledDelayMs: 0 });
  const entry = { address: SENDER, conversationId: "room-1", sender: SENDER, requestId: "mr-1" };
  await assert.rejects(retries.schedule(entry, Number.NaN), /invalid_revocation_clock/);
  assert.equal(await retries.schedule(entry, 1_000), true);
  const [pending] = retries.list();
  assert.throws(() => retries.due(Number.POSITIVE_INFINITY), /invalid_revocation_clock/);
  await assert.rejects(retries.fail(pending, Number.NaN), /invalid_revocation_clock/);
  await assert.rejects(retries.defer(pending, 1_000, Number.NaN), /invalid_revocation_retry_delay/);
  await assert.rejects(retries.schedule({ ...entry, requestId: "bad\u200b-id" }, 1_000), /invalid_revocation_retry_entry/);
});

test("wave161d property: revocation verification windows reject invalid limits and non-finite clocks", async () => {
  const badOptions = [
    { maxSeen: 0 },
    { maxSeen: Number.NaN },
    { verifyIntervalMs: Number.POSITIVE_INFINITY },
    { globalVerifyIntervalMs: -1 },
    { maxVerifyAddresses: 0 },
  ];
  await fc.assert(
    fc.property(fc.integer({ min: 0, max: badOptions.length - 1 }), (index) => {
      assert.throws(() => new RevocationDedup(badOptions[index]), /invalid_revocation_verify_window_limit/);
    }),
    { seed: propertySeed(16110), numRuns: PROPERTY_RUNS }
  );

  const dedup = new RevocationDedup({ verifyIntervalMs: 0, globalVerifyIntervalMs: 0 });
  assert.throws(() => dedup.verifyAllowed(SENDER, Number.NaN), /invalid_revocation_clock/);
  assert.throws(() => dedup.markVerify(SENDER, Number.POSITIVE_INFINITY), /invalid_revocation_clock/);
  dedup.markVerify(SENDER, 1_000);
  assert.equal(dedup.verifyAllowed(SENDER, 1_000), true, "zero test windows must remain usable");
});

test("wave161d boundary: local JSON stores without a format-specific cap still fail closed at the default byte ceiling", async () => {
  await withWave161dTmp("mapr-w161d-state-cap-", async (dir) => {
    const inboxFile = path.join(dir, "inbox.json");
    const triggerFile = path.join(dir, "triggers.json");
    const revocationFile = path.join(dir, "revocations.json");
    const ledgerFile = path.join(dir, "ledger.jsonl");
    const jsonlFile = path.join(dir, "events.jsonl");
    for (const file of [inboxFile, triggerFile, revocationFile, ledgerFile, jsonlFile]) {
      await writeFile(file, "", { mode: 0o600 });
      await truncate(file, DEFAULT_STATE_FILE_MAX_BYTES + 1);
    }
    await assert.rejects(readInbox(inboxFile), /too large/);
    await assert.rejects(new TriggerStore(triggerFile).load(), /too large/);
    await assert.rejects(new RevocationStore(revocationFile).load(), /too large/);
    await assert.rejects(verifyLedger(ledgerFile), /too large/);
    await assert.rejects(appendJsonLineBounded(jsonlFile, { probe: true }), /too large/);
  });
});
