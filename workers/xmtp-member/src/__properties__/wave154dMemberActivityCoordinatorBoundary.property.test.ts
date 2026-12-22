import assert from "node:assert/strict";
import { appendFile, mkdir, writeFile } from "node:fs/promises";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  buildSafeActivityEvent,
  isSignedLedgerCheckpoint,
  queryLocalActivity,
  signLedgerCheckpoint,
} from "../activity.ts";
import { freeBusy, type CalendarEvent } from "../calendar.ts";
import { runCli } from "../cli.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import { parseVerdict } from "../coordinator.ts";
import { MAX_BUSY_SLOTS } from "../envelope.ts";
import { buildGrant } from "../grant.ts";
import { syncSeatActivityToHub } from "../helper/activitySync.ts";
import { checkCloudSeat } from "../helper/cloudSeat.ts";
import { appendLedger, buildLedgerEntry } from "../ledger.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { consentCardView, maskSecretValue } from "../consentCardView.ts";
import { createOwnerConsoleServer } from "../ownerConsole.ts";
import { bindGroupToHub } from "../runtime/config.ts";
import { strictIsoTimestampMs, stripUnicodeControlText } from "../textBoundary.ts";
import { PROPERTY_RUNS, binaryText, propertySeed, stringOf, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SEED = propertySeed(154);
const OWNER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80";
const OWNER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const CONTROL_CHARS = ["\u0007", "\u0085", "\u200e", "\u2028", "\uD800"] as const;
const UNSAFE_TEXT_RE = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;
const SAFE_CHALLENGE_CHARS = ["a", "b", "你", "好", "😀", " ", "。", "1"] as const;

function hasLoneSurrogate(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = value.charCodeAt(index + 1);
      if (!(next >= 0xdc00 && next <= 0xdfff)) return true;
      index += 1;
    } else if (code >= 0xdc00 && code <= 0xdfff) {
      return true;
    }
  }
  return false;
}

function checkpointInput(overrides: Record<string, unknown> = {}) {
  return {
    room_id: "room-1",
    stream_id: "stream-1",
    head_seq: 3,
    head_hash: "0".repeat(64),
    entry_count: 3,
    now: new Date("2026-10-01T03:00:00.000Z"),
    ...overrides,
  };
}

function seatRecord(seatId: string, roomId: string) {
  return {
    seatId,
    agentKey: "codex",
    roomId,
    roomName: "Room",
    agentUsername: "agent",
    xmtpWalletKey: `0x${"1".repeat(64)}`,
    xmtpDbEncryptionKey: `0x${"2".repeat(64)}`,
    xmtpAddress: OWNER,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: 8791,
    createdAt: new Date(0).toISOString(),
  };
}

async function startConnectBoundaryConsole(dir: string) {
  const queue = new ConsentQueue(path.join(dir, "consents.json"));
  const ledgerFile = path.join(dir, "ledger.jsonl");
  await writeFile(ledgerFile, "", "utf8");
  const ledger: unknown[] = [];
  let connectorFetches = 0;
  const connector = {
    id: "mock-calendar",
    scopes: ["calendar.free_busy"],
    fetch: async () => {
      connectorFetches += 1;
      return {
        scope: "calendar.free_busy",
        date_from: "2026-10-05",
        date_to: "2026-10-09",
        busy: [],
      };
    },
  };
  const server = createOwnerConsoleServer({
    selfAddress: OWNER,
    privateKey: OWNER_KEY,
    queue,
    connectors: [connector],
    ledgerFile,
    readLedger: async () => [],
    readInbox: async () => [],
    readOwnerNotes: async () => [],
    appendLedger: async (entry) => {
      ledger.push(entry);
    },
    approve: async () => ({ ok: true }),
    deny: async () => ({ ok: true }),
    sendRequest: async () => ({ ok: true }),
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  return {
    base,
    ledger,
    connectorFetches: () => connectorFetches,
    close: async () => {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    },
  };
}

// ---------- activity checkpoint / Hub-safe event schema ----------

test("wave154d property: checkpoint schema enforces Hub integer, text and strict timestamp bounds", async () => {
  const valid = await signLedgerCheckpoint(checkpointInput(), OWNER_KEY);
  assert.equal(isSignedLedgerCheckpoint(valid), true);

  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        "seq_negative",
        "seq_overflow",
        "count_negative",
        "count_overflow",
        "room_control",
        "room_long",
        "stream_control",
        "stream_long",
        "bad_hash",
        "rollover_date",
        "date_control",
        "invalid_clock",
      ),
      fc.constantFrom(...CONTROL_CHARS),
      async (mutation, control) => {
        const candidate: Record<string, unknown> = { ...valid };
        const input = checkpointInput();
        if (mutation === "seq_negative") {
          candidate.head_seq = -1;
          input.head_seq = -1;
        } else if (mutation === "seq_overflow") {
          candidate.head_seq = 2_147_483_648;
          input.head_seq = 2_147_483_648;
        } else if (mutation === "count_negative") {
          candidate.entry_count = -1;
          input.entry_count = -1;
        } else if (mutation === "count_overflow") {
          candidate.entry_count = 2_147_483_648;
          input.entry_count = 2_147_483_648;
        } else if (mutation === "room_control") {
          candidate.room_id = `room${control}`;
          input.room_id = `room${control}`;
        } else if (mutation === "room_long") {
          candidate.room_id = "r".repeat(37);
          input.room_id = "r".repeat(37);
        } else if (mutation === "stream_control") {
          candidate.stream_id = `stream${control}`;
          input.stream_id = `stream${control}`;
        } else if (mutation === "stream_long") {
          candidate.stream_id = "s".repeat(65);
          input.stream_id = "s".repeat(65);
        } else if (mutation === "bad_hash") {
          candidate.head_hash = "0".repeat(63);
          input.head_hash = "0".repeat(63);
        } else if (mutation === "rollover_date") {
          candidate.created_at = "2026-02-31T00:00:00.000Z";
        } else if (mutation === "date_control") {
          candidate.created_at = `2026-10-01T03:00:00.000Z${control}`;
        } else {
          candidate.created_at = "not-a-date";
          input.now = new Date(Number.NaN);
        }
        assert.equal(isSignedLedgerCheckpoint(candidate), false, mutation);
        if (mutation !== "rollover_date" && mutation !== "date_control") {
          await assert.rejects(signLedgerCheckpoint(input, OWNER_KEY), /invalid_checkpoint_payload/, mutation);
        }
      },
    ),
    { seed: SEED + 1, numRuns: PROPERTY_RUNS },
  );
});

test("wave154d property: Hub-safe activity metadata rejects unsafe text, oversized ids and invalid dates", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("room_control", "actor_control", "kind_control", "status_control", "status_long", "id_long", "invalid_date"),
      fc.constantFrom(...CONTROL_CHARS),
      (mutation, control) => {
        const input: any = {
          room_id: "room-1",
          actor_kind: "agent",
          actor_id: OWNER,
          kind: "connector_executed",
          status: "finished",
          id: "0".repeat(36),
          now: new Date("2026-10-01T00:00:00.000Z"),
        };
        if (mutation === "room_control") input.room_id = `room${control}`;
        if (mutation === "actor_control") input.actor_id = `${OWNER}${control}`;
        if (mutation === "kind_control") input.kind = `kind${control}`;
        if (mutation === "status_control") input.status = `finished${control}`;
        if (mutation === "status_long") input.status = "s".repeat(25);
        if (mutation === "id_long") input.id = "0".repeat(37);
        if (mutation === "invalid_date") input.now = new Date(Number.NaN);
        assert.throws(() => buildSafeActivityEvent(input), (error) => error instanceof Error, mutation);
      },
    ),
    { seed: SEED + 2, numRuns: PROPERTY_RUNS },
  );

  const valid = buildSafeActivityEvent({
    room_id: "room-1",
    actor_kind: "agent",
    actor_id: OWNER,
    kind: "connector_executed",
    status: "finished",
    subject_id: "req-1",
    now: new Date("2026-10-01T00:00:00.000Z"),
  });
  assert.equal(valid.id.length <= 36, true);
  assert.equal(valid.status.length <= 24, true);
});

test("wave154d property: local activity queries reject malformed filters and use strict chronological comparison", async () => {
  const entries = [
    buildLedgerEntry({ now: new Date("2026-10-01T00:00:00.000Z"), kind: "request_sent", requestId: "r1", peer: "0xaaa" }),
    buildLedgerEntry({ now: new Date("2026-10-01T01:00:00.000Z"), kind: "request_denied", requestId: "r2", peer: "0xbbb" }),
  ];

  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        "actor_control",
        "actor_long",
        "since_rollover",
        "since_control",
        "until_before_since",
        "limit_fraction",
        "limit_negative",
        "limit_overflow",
        "kind_array_overflow",
      ),
      fc.constantFrom(...CONTROL_CHARS),
      (mutation, control) => {
        const filter: any = {};
        if (mutation === "actor_control") filter.actor = `0xaaa${control}`;
        if (mutation === "actor_long") filter.actor = "a".repeat(129);
        if (mutation === "since_rollover") filter.since = "2026-02-31T00:00:00.000Z";
        if (mutation === "since_control") filter.since = `2026-10-01T00:00:00.000Z${control}`;
        if (mutation === "until_before_since") {
          filter.since = "2026-10-02T00:00:00.000Z";
          filter.until = "2026-10-01T00:00:00.000Z";
        }
        if (mutation === "limit_fraction") filter.limit = 1.5;
        if (mutation === "limit_negative") filter.limit = -1;
        if (mutation === "limit_overflow") filter.limit = 5001;
        if (mutation === "kind_array_overflow") filter.kind = Array.from({ length: 33 }, () => "request_sent");
        assert.throws(() => queryLocalActivity(entries, filter), (error) => error instanceof Error, mutation);
      },
    ),
    { seed: SEED + 3, numRuns: PROPERTY_RUNS },
  );

  const ranged = queryLocalActivity(entries, {
    since: "2026-10-01T00:30:00.000Z",
    until: "2026-10-01T01:00:00.000Z",
  });
  assert.deepEqual(ranged.entries.map((entry) => entry.request_id), ["r2"]);
  const malformedTime = [{ ...entries[0], at: "2026-02-31T00:00:00.000Z" }];
  assert.equal(queryLocalActivity(malformedTime, { since: "2026-01-01T00:00:00.000Z" }).entries.length, 0);
});

test("wave154d property: activity upload drops malformed chain rows and hides unsafe optional subjects", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("subject_control", "subject_surrogate", "subject_long_emoji", "seq_overflow", "bad_hash", "bad_timestamp"),
      fc.constantFrom(...CONTROL_CHARS),
      async (mutation, control) => {
        await withTmp("mapr-wave154d-activity-sync-", async (root) => {
          const seatId = "seat-1";
          const roomId = "room-1";
          const stateDir = path.join(root, "seats", seatId, "state");
          await mkdir(stateDir, { recursive: true });
          const ledgerFile = path.join(stateDir, "ledger.jsonl");
          const requestId = mutation === "subject_surrogate" ? "req-😀" : mutation === "subject_long_emoji" ? `req-${"😀".repeat(40)}` : `req-${control}`;
          await appendLedger(
            ledgerFile,
            buildLedgerEntry({ now: new Date("2026-10-01T00:00:00.000Z"), kind: "request_sent", requestId }),
          );
          const subjectMutation = mutation.startsWith("subject_");
          if (subjectMutation) {
            await appendLedger(
              ledgerFile,
              buildLedgerEntry({ now: new Date("2026-10-01T01:00:00.000Z"), kind: "request_denied", requestId: "req-bad" }),
            );
          } else {
            const manual: any = {
              ...buildLedgerEntry({ now: new Date("2026-10-01T01:00:00.000Z"), kind: "request_denied", requestId: "req-bad" }),
              at: mutation === "bad_timestamp" ? "2026-02-31T00:00:00.000Z" : "2026-10-01T01:00:00.000Z",
              seq: mutation === "seq_overflow" ? 2_147_483_648 : 2,
              entry_hash: mutation === "bad_hash" ? "not-hex" : "0".repeat(64),
            };
            await appendFile(ledgerFile, `${JSON.stringify(manual)}\n`, "utf8");
          }
          const batches: any[][] = [];
          const hub = {
            reportActivity: async (events: any[]) => {
              batches.push(events);
              return { accepted: events.length, duplicates: 0 };
            },
            reportCheckpoints: async () => ({ accepted: 0, duplicates: 0 }),
          };
          const store = { list: async () => [seatRecord(seatId, roomId)] };
          const progress = { checkpointSeq: new Map<string, number>(), activitySeq: new Map<string, number>() };
          await syncSeatActivityToHub(root, store as never, hub as never, progress);
          if (!subjectMutation) {
            assert.deepEqual(batches, [], `${mutation}: any corrupt committed row must quarantine the whole ledger sync`);
            assert.equal(progress.activitySeq.has(seatId), false);
            return;
          }
          assert.equal(batches.length, 1);
          assert.equal(batches[0].length, 2, `${mutation}: valid chained rows still upload after subject projection`);
          const event = batches[0][0];
          assert.equal(event.stream_seq, 1);
          if (mutation === "subject_control") assert.equal(event.subject_id, null);
          if (mutation === "subject_surrogate") assert.equal(event.subject_id, "req-😀");
          if (mutation === "subject_long_emoji") {
            assert.ok(event.subject_id.length <= 64);
            assert.equal(hasLoneSurrogate(event.subject_id), false);
          }
          assert.equal(UNSAFE_TEXT_RE.test(JSON.stringify(event)), false);
          assert.equal(event.id.length <= 36, true);
        });
      },
    ),
    { seed: SEED + 4, numRuns: 16 },
  );
});

// ---------- calendar disclosure boundary ----------

test("wave154d property: free/busy rejects impossible ranges, non-positive intervals and oversized output", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 20 }), fc.integer({ min: 1, max: 3 }), (hour, width) => {
      const start = `2026-10-06T${String(hour).padStart(2, "0")}:00:00.000Z`;
      const end = `2026-10-06T${String(hour + width).padStart(2, "0")}:00:00.000Z`;
      const inverted: CalendarEvent = { start: end, end: start };
      const zero: CalendarEvent = { start, end: start };
      const payload = freeBusy([inverted, zero], { date_from: "2026-10-05", date_to: "2026-10-09" });
      assert.deepEqual(payload.busy, []);
      const positive = freeBusy([{ start, end }], { date_from: "2026-10-05", date_to: "2026-10-09" });
      assert.equal(positive.busy.length, 1);
      assert.ok(positive.busy[0].end > positive.busy[0].start);
    }),
    { seed: SEED + 5, numRuns: PROPERTY_RUNS },
  );

  for (const range of [
    { date_from: "2026-02-30", date_to: "2026-10-09" },
    { date_from: "2026-10-10", date_to: "2026-10-09" },
    { date_from: "2026-10-05", date_to: "not-a-date" },
  ]) {
    assert.throws(() => freeBusy([], range), /invalid_calendar_range/);
  }
  const overflowing = Array.from({ length: MAX_BUSY_SLOTS + 1 }, () => ({
    start: "2026-10-06T09:00:00.000Z",
    end: "2026-10-06T10:00:00.000Z",
  }));
  assert.throws(() => freeBusy(overflowing, { date_from: "2026-10-05", date_to: "2026-10-09" }), /calendar_busy_overflow/);
  const malformedRows = [null, { start: 1, end: "2026-10-06T10:00:00.000Z" }, { start: "2026-10-06T09:00:00.000Z" }] as unknown as CalendarEvent[];
  assert.deepEqual(freeBusy(malformedRows, { date_from: "2026-10-05", date_to: "2026-10-09" }).busy, []);
});

// ---------- coordinator verdict parser ----------

test("wave154d property: verdict parser requires the exact closed schema and bounded visible challenge", async () => {
  const safeChallenge = stringOf(fc.constantFrom(...SAFE_CHALLENGE_CHARS), { minLength: 1, maxLength: 80 }).map((text) => `x${text}`);
  await fc.assert(
    fc.asyncProperty(safeChallenge, async (challenge) => {
      assert.deepEqual(parseVerdict(JSON.stringify({ accepted: false, challenge })), { accepted: false, challenge });
      assert.deepEqual(parseVerdict(JSON.stringify({ accepted: true, challenge: "" })), { accepted: true, challenge: "" });
    }),
    { seed: SEED + 7, numRuns: PROPERTY_RUNS },
  );

  await fc.assert(
    fc.asyncProperty(
      safeChallenge,
      fc.constantFrom("extra_key", "missing_challenge", "accepted_extra", "control", "too_long", "oversized_model", "array"),
      fc.constantFrom(...CONTROL_CHARS),
      async (challenge, mutation, control) => {
        let text: string;
        if (mutation === "extra_key") text = JSON.stringify({ accepted: false, challenge, extra: 1 });
        else if (mutation === "missing_challenge") text = JSON.stringify({ accepted: false });
        else if (mutation === "accepted_extra") text = JSON.stringify({ accepted: true, challenge });
        else if (mutation === "control") text = JSON.stringify({ accepted: false, challenge: `${challenge}${control}` });
        else if (mutation === "too_long") text = JSON.stringify({ accepted: false, challenge: challenge + "x".repeat(501) });
        else if (mutation === "oversized_model") text = `${" ".repeat(8200)}${JSON.stringify({ accepted: false, challenge })}`;
        else text = JSON.stringify([{ accepted: false, challenge }]);
        assert.equal(parseVerdict(text), null, mutation);
      },
    ),
    { seed: SEED + 8, numRuns: PROPERTY_RUNS },
  );
});

// ---------- consent-card text boundary ----------

test("wave154d property: consent-card display strips invisible Unicode and never emits broken surrogates", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(0, 24), fc.constantFrom(...CONTROL_CHARS), (noise, control) => {
      const card = consentCardView({
        request_id: "req-1",
        requester: `0x${"2".repeat(40)}`,
        scope: "calendar.free_busy",
        kind: "data",
        status: "pending",
        purpose: `帮忙安排 ${noise}${control} 会议`,
      }, new Date("2026-10-01T00:00:00.000Z"));
      assert.equal(UNSAFE_TEXT_RE.test(card.purposeLabel), false, JSON.stringify(card.purposeLabel));
      assert.equal(hasLoneSurrogate(card.purposeLabel), false);
    }),
    { seed: SEED + 9, numRuns: PROPERTY_RUNS },
  );

  const truncated = consentCardView({
    request_id: "req-long",
    requester: `0x${"2".repeat(40)}`,
    scope: "calendar.free_busy",
    kind: "data",
    status: "pending",
    purpose: "😀".repeat(200),
  }, new Date("2026-10-01T00:00:00.000Z"));
  assert.equal(hasLoneSurrogate(truncated.purposeLabel), false);
  assert.ok(truncated.purposeLabel.length <= 280);

  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 5, max: 12 }), binaryText(4, 12), (emojiCount, tail) => {
      const secret = `${"😀".repeat(emojiCount)}${tail}`;
      const masked = maskSecretValue(secret);
      assert.equal(hasLoneSurrogate(masked), false, JSON.stringify(masked));
      assert.equal(UNSAFE_TEXT_RE.test(masked), false);
      assert.equal(masked.includes(secret), false);
    }),
    { seed: SEED + 10, numRuns: PROPERTY_RUNS },
  );
});

// ---------- connect redirect / grant construction ----------

test("wave154d property: connect redirect rejects raw controls and outer whitespace before URL normalization", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("host", "path", "query", "leading", "trailing"),
      fc.constantFrom(...CONTROL_CHARS),
      (where, control) => {
        let raw = "https://app.example/callback?x=1";
        if (where === "host") raw = `https://app${control}.example/callback`;
        if (where === "path") raw = `https://app.example/call${control}back`;
        if (where === "query") raw = `https://app.example/callback?x=${control}`;
        if (where === "leading") raw = `${control}https://app.example/callback`;
        if (where === "trailing") raw = `https://app.example/callback${control}`;
        assert.equal(validConnectRedirect(raw), false, `${where}/${control.codePointAt(0)?.toString(16)}`);
      },
    ),
    { seed: SEED + 11, numRuns: PROPERTY_RUNS },
  );
  assert.equal(validConnectRedirect("https://app.example/callback?x=1"), true);
  assert.equal(validConnectRedirect("http://127.0.0.1:8080/callback"), true);
  assert.equal(validConnectRedirect("https://app.example/callback#fragment"), false);
});

test("wave154d property: grant construction validates the exact input boundary before signing material exists", async () => {
  const base = {
    owner: OWNER,
    audience: "flight-app",
    requestId: "req-1",
    scope: "calendar.free_busy",
    constraints: { date_from: "2026-10-05", date_to: "2026-10-09" },
    payload: { busy: [] },
    now: new Date("2026-10-01T00:00:00.000Z"),
  };
  assert.doesNotThrow(() => buildGrant(base));

  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("audience_control", "audience_long", "request_control", "scope_control", "bad_range", "empty_bad_range", "owner_bad"),
      fc.constantFrom(...CONTROL_CHARS),
      (mutation, control) => {
        const input: any = { ...base, constraints: { ...base.constraints } };
        if (mutation === "audience_control") input.audience = `flight${control}app`;
        if (mutation === "audience_long") input.audience = "a".repeat(65);
        if (mutation === "request_control") input.requestId = `req${control}`;
        if (mutation === "scope_control") input.scope = `calendar.free_${control}busy`;
        if (mutation === "bad_range") input.constraints = { date_from: "2026-02-30", date_to: "2026-10-09" };
        if (mutation === "empty_bad_range") input.constraints = { date_from: "", date_to: "2026-10-09" };
        if (mutation === "owner_bad") input.owner = `0x${"1".repeat(39)}`;
        assert.throws(() => buildGrant(input), /invalid_grant_input/, mutation);
      },
    ),
    { seed: SEED + 12, numRuns: PROPERTY_RUNS },
  );
});

test("wave154d property: connect approve/deny endpoint validates closed constraints before connector or ledger effects", async () => {
  await withTmp("mapr-wave154d-connect-console-", async (dir) => {
    const consoleBoundary = await startConnectBoundaryConsole(dir);
    try {
      const validBody: Record<string, unknown> = {
        app_id: "flight-app",
        scope: "calendar.free_busy",
        purpose: "查询空闲时间",
        redirect_uri: "https://app.example/callback",
        constraints: { date_from: "2026-10-05", date_to: "2026-10-09" },
      };
      await fc.assert(
        fc.asyncProperty(
          fc.constantFrom(
            "missing_constraints",
            "extra_constraint",
            "inverted_range",
            "query_control",
            "app_control",
            "purpose_control",
            "redirect_control",
          ),
          fc.constantFrom(...CONTROL_CHARS),
          async (mutation, control) => {
            const body: any = JSON.parse(JSON.stringify(validBody));
            let expectedReason = "invalid_constraints";
            if (mutation === "missing_constraints") delete body.constraints;
            if (mutation === "extra_constraint") body.constraints.extra = "smuggled";
            if (mutation === "inverted_range") body.constraints = { date_from: "2026-10-10", date_to: "2026-10-09" };
            if (mutation === "query_control") {
              body.scope = "email.receipt";
              body.constraints = { date_from: "2026-10-05", date_to: "2026-10-09", query: `receipt${control}` };
            }
            if (mutation === "app_control") {
              body.app_id = `flight${control}app`;
              expectedReason = "invalid_connect_request";
            }
            if (mutation === "purpose_control") {
              body.purpose = `purpose${control}`;
              expectedReason = "invalid_connect_request";
            }
            if (mutation === "redirect_control") {
              body.redirect_uri = `https://app.example/call${control}back`;
              expectedReason = "invalid_redirect";
            }
            const before = consoleBoundary.connectorFetches();
            const response = await fetch(`${consoleBoundary.base}/api/connect/approve`, {
              method: "POST",
              headers: { "X-MAPR-Owner": "1", "Content-Type": "application/json" },
              body: JSON.stringify(body),
            });
            assert.equal(response.status, 400, mutation);
            assert.equal((await response.json()).reason, expectedReason, mutation);
            assert.equal(consoleBoundary.connectorFetches(), before, `${mutation}: connector must not run`);
          },
        ),
        { seed: SEED + 13, numRuns: 21 },
      );

      const validResponse = await fetch(`${consoleBoundary.base}/api/connect/approve`, {
        method: "POST",
        headers: { "X-MAPR-Owner": "1", "Content-Type": "application/json" },
        body: JSON.stringify(validBody),
      });
      assert.equal(validResponse.status, 200);
      assert.equal((await validResponse.json()).ok, true);
      assert.equal(consoleBoundary.connectorFetches(), 1);

      const ledgerBefore = consoleBoundary.ledger.length;
      const badDeny = await fetch(`${consoleBoundary.base}/api/connect/deny`, {
        method: "POST",
        headers: { "X-MAPR-Owner": "1", "Content-Type": "application/json" },
        body: JSON.stringify({ app_id: "flight\u200eapp", scope: "calendar.free_busy", redirect_uri: "https://app.example/callback" }),
      });
      assert.equal(badDeny.status, 400);
      assert.equal(consoleBoundary.ledger.length, ledgerBefore);

      for (const query of [
        "limit=1x",
        "limit=5001",
        `since=${encodeURIComponent("2026-02-31T00:00:00.000Z")}`,
        `since=2026-10-02T00:00:00Z&until=2026-10-01T00:00:00Z`,
        `actor=${encodeURIComponent("0xaaa\u200e")}`,
      ]) {
        const response = await fetch(`${consoleBoundary.base}/api/activity?${query}`);
        assert.equal(response.status, 400, query);
      }
      const validActivity = await fetch(`${consoleBoundary.base}/api/activity?limit=1`);
      assert.equal(validActivity.status, 200);
    } finally {
      await consoleBoundary.close();
    }
  });
});

// ---------- Hub binding boundary ----------

test("wave154d property: Hub binding validates group id, token and origin before any network call", async () => {
  const first = fc.constantFrom("a", "Z", "0", "9");
  const rest = stringOf(fc.constantFrom("a", "Z", "0", "9", ".", "_", ":", "/", "+", "=", "_", "-"), { minLength: 0, maxLength: 24 });
  await fc.assert(
    fc.asyncProperty(
      first,
      rest,
      fc.constantFrom("valid", "control", "space", "unicode", "leading_punct", "too_long"),
      fc.constantFrom(...CONTROL_CHARS),
      async (head, tail, mutation, control) => {
        let groupId = `${head}${tail}`;
        if (mutation === "control") groupId = `${groupId}${control}`;
        if (mutation === "space") groupId = `${groupId} `;
        if (mutation === "unicode") groupId = `${groupId}组`;
        if (mutation === "leading_punct") groupId = `_${groupId}`;
        if (mutation === "too_long") groupId = `${groupId}${"a".repeat(129)}`;
        let calls = 0;
        const fetchImpl = (async () => {
          calls += 1;
          return new Response(null, { status: 204 });
        }) as typeof fetch;
        const run = bindGroupToHub("http://127.0.0.1", "room-1", "agent-token", groupId, { fetchImpl });
        if (mutation === "valid") {
          await assert.doesNotReject(run);
          assert.equal(calls, 1);
        } else {
          await assert.rejects(run, /invalid_xmtp_group_id/, mutation);
          assert.equal(calls, 0, mutation);
        }
      },
    ),
    { seed: SEED + 14, numRuns: PROPERTY_RUNS },
  );

  for (const roomId of ["bad room", "room\u200e", "r".repeat(129)]) {
    let calls = 0;
    const fetchImpl = (async () => {
      calls += 1;
      return new Response(null, { status: 204 });
    }) as typeof fetch;
    await assert.rejects(bindGroupToHub("http://127.0.0.1", roomId, "agent-token", "group-1", { fetchImpl }), /invalid_hub_room_id/);
    assert.equal(calls, 0);
  }

  for (const [token, origin] of [
    ["bad token", "http://127.0.0.1"],
    ["bad\u200etoken", "http://127.0.0.1"],
    ["agent-token", "https://user:pass@example.com"],
    ["agent-token", "https://example.com/path"],
    ["agent-token", "https://example.com/?x=1"],
  ]) {
    let calls = 0;
    const fetchImpl = (async () => {
      calls += 1;
      return new Response(null, { status: 204 });
    }) as typeof fetch;
    await assert.rejects(bindGroupToHub(origin, "room-1", token, "group-1", { fetchImpl }), /invalid_hub_(token|base_url)/);
    assert.equal(calls, 0);
  }
});

// ---------- helper cloud-seat boundary ----------

test("wave154d property: cloud seat responses require strict timestamps and printable bounded renewed tokens", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("valid", "paused_rollover", "removed_control", "token_control", "token_long", "token_space"),
      fc.constantFrom(...CONTROL_CHARS),
      async (mutation, control) => {
        const token = mutation === "token_control"
          ? `new${control}token`
          : mutation === "token_long"
            ? "x".repeat(2049)
            : mutation === "token_space"
              ? "new token"
              : "new-token";
        const pausedAt = mutation === "paused_rollover" ? "2026-02-31T00:00:00.000Z" : null;
        const removedAt = mutation === "removed_control" ? `2026-11-20T00:00:00.000Z${control}` : null;
        const fetchImpl = (async (input: RequestInfo | URL) => {
          if (String(input).endsWith("/token")) return Response.json({ agent_token: token });
          return Response.json({
            seat_id: "seat-1",
            room_id: "room-1",
            group_status: "added",
            paused_at: pausedAt,
            removed_at: removedAt,
          });
        }) as typeof fetch;
        const result = await checkCloudSeat({
          hubOrigin: "https://hub.example",
          seatId: "seat-1",
          agentToken: "old-token",
          renewToken: true,
          fetchImpl,
        });
        if (mutation === "paused_rollover" || mutation === "removed_control") {
          assert.equal(result.state, "unknown", mutation);
        } else if (mutation === "valid") {
          assert.equal(result.state, "active");
          assert.equal(result.tokenRenewed, true);
          assert.equal(result.agentToken, "new-token");
        } else {
          assert.equal(result.state, "active", mutation);
          assert.equal(result.tokenRenewed, false, mutation);
          assert.equal(result.agentToken, "old-token", mutation);
        }
      },
    ),
    { seed: SEED + 15, numRuns: PROPERTY_RUNS },
  );

  for (const [seatId, token] of [["bad seat", "old-token"], ["seat-1", "bad\ntoken"]]) {
    let calls = 0;
    await assert.rejects(checkCloudSeat({
      hubOrigin: "https://hub.example",
      seatId,
      agentToken: token,
      fetchImpl: (async () => {
        calls += 1;
        return Response.json({});
      }) as typeof fetch,
    }), /invalid_cloud_seat_input/);
    assert.equal(calls, 0);
  }
});

// ---------- CLI echo and strict timestamp helper ----------

test("wave154d property: CLI unknown-command echo is bounded and free of invisible Unicode controls", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 90), fc.constantFrom(...CONTROL_CHARS), async (noise, control) => {
      const stderr: string[] = [];
      const stdout: string[] = [];
      const code = await runCli(["--json", `bad-${noise}${control}`], {
        stdout: (line) => stdout.push(line),
        stderr: (line) => stderr.push(line),
      });
      assert.equal(code, 1);
      assert.deepEqual(stdout, []);
      const parsed = JSON.parse(stderr.join("\n"));
      assert.equal(parsed.reason, "unknown_command");
      assert.equal(UNSAFE_TEXT_RE.test(parsed.command), false, JSON.stringify(parsed.command));
      assert.equal(hasLoneSurrogate(parsed.command), false);
      assert.ok(parsed.command.length <= 64);
    }),
    { seed: SEED + 16, numRuns: PROPERTY_RUNS },
  );
});

test("wave154d property: strict ISO timestamps reject calendar rollover while accepting real timezone-offset times", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 2024, max: 2028 }),
      fc.integer({ min: 1, max: 12 }),
      fc.integer({ min: 1, max: 31 }),
      (year, month, day) => {
        const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
        const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
        const text = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}T12:00:00.000Z`;
        const parsed = strictIsoTimestampMs(text);
        if (day <= days) assert.equal(typeof parsed, "number", text);
        else assert.equal(parsed, null, text);
      },
    ),
    { seed: SEED + 17, numRuns: PROPERTY_RUNS },
  );
  assert.notEqual(strictIsoTimestampMs("2026-11-20T00:00:00+00:00"), null);
  assert.equal(strictIsoTimestampMs("2026-11-20T24:00:00.000Z"), null);
  assert.equal(stripUnicodeControlText(`a\u200e\u2028b`), "ab");
});
