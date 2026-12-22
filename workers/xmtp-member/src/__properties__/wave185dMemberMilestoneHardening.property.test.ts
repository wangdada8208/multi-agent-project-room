import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { jsonEntry, serverNameForSeat, tomlFields, yamlFields } from "../configWrite/mcpTargets.ts";
import { ConfigWriteError } from "../configWrite/types.ts";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { isAllowedOpenAiBaseUrl, webhookEngine } from "../engines/httpEngines.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";
import { MAX_BUSY_SLOTS } from "../envelope.ts";
import { createAgentIntegrationService } from "../helper/agentIntegrations.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { checkCloudSeat } from "../helper/cloudSeat.ts";
import { HelperHttpError } from "../helper/helperHttpError.ts";
import { MAX_DEVICE_LABEL_CHARS, validateDeviceLabel } from "../helper/pairingInstall.ts";
import { deriveTrayState, HEARTBEAT_OFFLINE_THRESHOLD_SECONDS } from "../helper/trayState.ts";
import type { LocalAgent } from "../helper/types.ts";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import { homePath } from "../personalAgents/types.ts";
import {
  buildWorkstreamHeartbeat,
  WORKSTREAM_EVENT_KINDS,
  workstreamHeartbeatFingerprint,
} from "../workstreamHeartbeat.ts";
import { propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SEED = 185000;
const HUB = "https://hub.example";
const HELPER_TOKEN = "mhp_wave185d.secret";
const SEAT_ID = "seat-185d";
const AGENT_TOKEN = "mjt_wave185d.agent_token_value";
const TARGET = { roomId: "room-185d", seatId: SEAT_ID };

interface TimerRecord {
  callback: () => void;
  ms: number;
  cancelled: boolean;
  fired: boolean;
}

function makeHeartbeatHarness(options: {
  outcomes?: (number | Error)[];
  samePhaseMs?: number;
  unsupportedCooldownMs?: number;
  retryBaseMs?: number;
  retryMaxMs?: number;
} = {}) {
  const calls: { url: string; body: Record<string, unknown>; auth: string }[] = [];
  const timers: TimerRecord[] = [];
  const outcomes = [...(options.outcomes ?? [])];
  let currentTime = 10_000;
  const fetchImpl = (async (input: any, init: any) => {
    const body = JSON.parse(String(init.body));
    calls.push({ url: String(input), body, auth: String(init.headers.Authorization) });
    const next = outcomes.length > 0 ? outcomes.shift()! : 204;
    if (next instanceof Error) throw next;
    return new Response(null, { status: next });
  }) as typeof fetch;

  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: HELPER_TOKEN }),
    fetchImpl,
    now: () => currentTime,
    samePhaseMs: options.samePhaseMs,
    debounceMs: 0,
    refreshMs: 600_000,
    timeoutMs: 5_000,
    retryBaseMs: options.retryBaseMs ?? 1_000,
    retryMaxMs: options.retryMaxMs ?? 8_000,
    unsupportedCooldownMs: options.unsupportedCooldownMs,
    scheduleTimer: (callback, ms) => {
      const timer: TimerRecord = {
        callback: () => {
          if (timer.cancelled || timer.fired) return;
          timer.fired = true;
          callback();
        },
        ms,
        cancelled: false,
        fired: false,
      };
      timers.push(timer);
      return () => {
        timer.cancelled = true;
      };
    },
  });

  return {
    calls,
    timers,
    reporter,
    setTime(ms: number) {
      currentTime = ms;
    },
    advance(ms: number) {
      currentTime += ms;
    },
    fireNext(ms: number) {
      const timer = timers.find((entry) => !entry.cancelled && !entry.fired && entry.ms === ms);
      assert.ok(timer, `expected timer for ${ms}ms`);
      timer.callback();
    },
  };
}

function makeWorkStateHarness(options: {
  outcomes?: (number | Error)[];
  dedupeMs?: number;
  debounceMs?: number;
} = {}) {
  const calls: { url: string; rawBody: string; body: Record<string, unknown>; auth: string }[] = [];
  const outcomes = [...(options.outcomes ?? [])];
  let currentTime = 10_000;
  const fetchImpl = (async (input: any, init: any) => {
    const rawBody = String(init.body);
    calls.push({ url: String(input), rawBody, body: JSON.parse(rawBody), auth: String(init.headers.Authorization) });
    const next = outcomes.length > 0 ? outcomes.shift()! : 204;
    if (next instanceof Error) throw next;
    return new Response(null, { status: next });
  }) as typeof fetch;

  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: HELPER_TOKEN }),
    fetchImpl,
    now: () => currentTime,
    dedupeMs: options.dedupeMs,
    debounceMs: options.debounceMs ?? 0,
    refreshMs: 600_000,
    timeoutMs: 5_000,
    retryBaseMs: 1_000,
    retryMaxMs: 8_000,
    scheduleTimer: () => () => {},
  });

  return {
    calls,
    reporter,
    setTime(ms: number) {
      currentTime = ms;
    },
    advance(ms: number) {
      currentTime += ms;
    },
  };
}

async function withGoogleCred<T>(fn: (credFile: string) => Promise<T>): Promise<T> {
  return withTmp("wave185d-gcred-", async (dir) => {
    const credFile = path.join(dir, "token.json");
    await writeFile(credFile, JSON.stringify({ access_token: "synthetic-access-token" }), { mode: 0o600 });
    return fn(credFile);
  });
}

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function makeIntegrationService(homeDir: string, rootDir: string) {
  return createAgentIntegrationService({
    rootDir,
    homeDir,
    platform: "linux",
    detectDeps: {
      findOnPath: async () => null,
      readVersion: async () => null,
      exists: async () => false,
    },
  });
}

function makeLocalAgent(key: string): LocalAgent {
  return {
    key,
    kind: "cli-agent",
    displayName: `Agent ${key}`,
    source: "manual",
    loginState: "unknown",
  };
}

// --- 1..9: helper/workstreamHeartbeatReporter.ts ---

test("wave185d property: heartbeat reporter sanitizes invalid samePhaseMs instead of permanent suppression", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(Number.NaN, -1, -1000, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY),
      async (badWindow) => {
        const h = makeHeartbeatHarness({ samePhaseMs: badWindow });
        await h.reporter.report(TARGET, { kind: "assistant_started" });
        assert.equal(h.calls.length, 1);
        h.advance(11_999);
        await h.reporter.report(TARGET, { kind: "assistant_started" });
        assert.equal(h.calls.length, 1);
        h.advance(1);
        await h.reporter.report(TARGET, { kind: "assistant_started" });
        assert.equal(h.calls.length, 2);
      },
    ),
    { seed: propertySeed(SEED + 1), numRuns: 10 },
  );
});

test("wave185d property: heartbeat reporter sanitizes invalid unsupportedCooldownMs instead of permanent blacklist", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(Number.NaN, -1, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY),
      fc.constantFrom(404, 405, 501),
      async (badCooldown, status) => {
        const h = makeHeartbeatHarness({ outcomes: [status], unsupportedCooldownMs: badCooldown });
        await h.reporter.report(TARGET, { kind: "assistant_started" });
        assert.equal(h.calls.length, 1);
        h.advance(10 * 60_000 - 1);
        await h.reporter.report(TARGET, { kind: "assistant_finished" });
        assert.equal(h.calls.length, 1);
        h.advance(2);
        await h.reporter.report(TARGET, { kind: "assistant_finished" });
        assert.equal(h.calls.length, 2);
      },
    ),
    { seed: propertySeed(SEED + 2), numRuns: 12 },
  );
});

test("wave185d property: heartbeat reporter clock rollback preserves same-phase throttle without stalling phase change", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5_000 }), async (rollbackMs) => {
      const h = makeHeartbeatHarness({ samePhaseMs: 12_000 });
      await h.reporter.report(TARGET, { kind: "assistant_started" });
      assert.equal(h.calls.length, 1);
      h.advance(-rollbackMs);
      // Wave 130D contract: clock rollback must not bypass same-phase throttling.
      await h.reporter.report(TARGET, { kind: "assistant_started" });
      assert.equal(h.calls.length, 1);
      // A genuinely new phase must still flush immediately instead of stalling on nextPostAt rollback.
      await h.reporter.report(TARGET, { kind: "assistant_finished" });
      assert.equal(h.calls.length, 2);
    }),
    { seed: propertySeed(SEED + 3), numRuns: 12 },
  );
});

test("wave185d property: heartbeat reporter clock rollback evicts unsupported room cooldown", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5_000 }), async (rollbackMs) => {
      const h = makeHeartbeatHarness({ outcomes: [404, 204], unsupportedCooldownMs: 60_000 });
      await h.reporter.report(TARGET, { kind: "assistant_started" });
      assert.equal(h.calls.length, 1);
      h.advance(-rollbackMs);
      await h.reporter.report(TARGET, { kind: "assistant_finished" });
      assert.equal(h.calls.length, 2);
    }),
    { seed: propertySeed(SEED + 4), numRuns: 10 },
  );
});

test("wave185d boundary: heartbeat reporter samePhaseMs=0 disables same-phase dedupe", async () => {
  const h = makeHeartbeatHarness({ samePhaseMs: 0 });
  await h.reporter.report(TARGET, { kind: "assistant_started" });
  await h.reporter.report(TARGET, { kind: "assistant_started" });
  await h.reporter.report(TARGET, { kind: "assistant_started" });
  assert.deepEqual(h.calls.map((c) => c.body.seq), [1, 2, 3]);
});

test("wave185d boundary: heartbeat reporter unsupportedCooldownMs=0 disables cooldown", async () => {
  const h = makeHeartbeatHarness({ outcomes: [404, 204], unsupportedCooldownMs: 0 });
  await h.reporter.report(TARGET, { kind: "assistant_started" });
  await h.reporter.report(TARGET, { kind: "assistant_finished" });
  assert.equal(h.calls.length, 2);
});

test("wave185d boundary: heartbeat reporter caps unsupported room cooldown map at 512", async () => {
  const h = makeHeartbeatHarness({ outcomes: Array.from({ length: 520 }, () => 404), unsupportedCooldownMs: 60_000 });
  for (let i = 0; i < 520; i += 1) {
    await h.reporter.report({ roomId: `room-${i}`, seatId: SEAT_ID }, { kind: "assistant_started" });
  }
  assert.equal(h.calls.length, 520);
  // Oldest room (room-0) was evicted from the 512-entry cooldown cache, so it attempts again.
  await h.reporter.report({ roomId: "room-0", seatId: SEAT_ID }, { kind: "assistant_finished" });
  assert.equal(h.calls.length, 521);
  // Most recent room (room-519) is still cooled down.
  await h.reporter.report({ roomId: "room-519", seatId: SEAT_ID }, { kind: "assistant_finished" });
  assert.equal(h.calls.length, 521);
});

test("wave185d property: heartbeat reporter exponential backoff caps at retryMaxMs", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 4, max: 7 }), async (failures) => {
      const h = makeHeartbeatHarness({
        outcomes: Array.from({ length: failures }, () => 500),
        retryBaseMs: 1_000,
        retryMaxMs: 4_000,
      });
      await h.reporter.report(TARGET, { kind: "assistant_started" });
      for (let i = 1; i < failures; i += 1) {
        const expectedDelay = Math.min(1_000 * 2 ** (i - 1), 4_000);
        h.fireNext(expectedDelay);
        await h.reporter.flush();
      }
      assert.ok(h.timers.every((timer) => timer.ms <= 4_000));
    }),
    { seed: propertySeed(SEED + 8), numRuns: 6 },
  );
});

test("wave185d boundary: heartbeat reporter forget stops only the target lane", async () => {
  const h = makeHeartbeatHarness({ outcomes: [500, 204], retryBaseMs: 1_000 });
  const sibling = { roomId: "room-sibling", seatId: "seat-sibling" };
  await h.reporter.report(TARGET, { kind: "assistant_started" });
  h.reporter.forget?.(TARGET);
  for (const timer of h.timers) timer.callback();
  await h.reporter.flush();
  assert.equal(h.calls.length, 1);
  await h.reporter.report(sibling, { kind: "assistant_started" });
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[1].body.seat_id, "seat-sibling");
});

// --- 10..15: helper/workStateReporter.ts ---

test("wave185d property: work-state reporter sanitizes invalid dedupeMs to default window", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(Number.NaN, -1, -500, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY),
      async (badDedupe) => {
        const h = makeWorkStateHarness({ dedupeMs: badDedupe });
        await h.reporter.report(TARGET, "working");
        assert.equal(h.calls.length, 1);
        h.advance(59_999);
        await h.reporter.report(TARGET, "working");
        assert.equal(h.calls.length, 1);
        h.advance(1);
        await h.reporter.report(TARGET, "working");
        assert.equal(h.calls.length, 2);
      },
    ),
    { seed: propertySeed(SEED + 10), numRuns: 10 },
  );
});

test("wave185d boundary: work-state reporter dedupeMs=0 sends every repeat", async () => {
  const h = makeWorkStateHarness({ dedupeMs: 0 });
  await h.reporter.report(TARGET, "working");
  await h.reporter.report(TARGET, "working");
  assert.deepEqual(h.calls.map((c) => c.body.seq), [1, 2]);
});

test("wave185d property: work-state reporter body emits only enum and ordering integers", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.array(fc.constantFrom("idle", "working", "blocked", "review"), { minLength: 1, maxLength: 8 }),
      async (states) => {
        const h = makeWorkStateHarness({ dedupeMs: 0 });
        for (const state of states) {
          await h.reporter.report(TARGET, state as any);
        }
        for (const call of h.calls) {
          assert.deepEqual(Object.keys(call.body).sort(), ["epoch", "seq", "work_state"]);
          assert.equal(call.rawBody.includes(HELPER_TOKEN), false);
          assert.equal(call.rawBody.includes(TARGET.roomId), false);
          assert.equal(call.rawBody.includes(TARGET.seatId), false);
        }
      },
    ),
    { seed: propertySeed(SEED + 12), numRuns: 10 },
  );
});

test("wave185d property: work-state reporter seq is strictly monotonic", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.array(fc.constantFrom("idle", "working", "blocked", "review"), { minLength: 2, maxLength: 10 }),
      async (states) => {
        const h = makeWorkStateHarness({ dedupeMs: 0 });
        for (const state of states) {
          await h.reporter.report(TARGET, state as any);
        }
        const seqs = h.calls.map((c) => Number(c.body.seq));
        for (let i = 1; i < seqs.length; i += 1) {
          assert.ok(seqs[i] > seqs[i - 1]);
        }
      },
    ),
    { seed: propertySeed(SEED + 13), numRuns: 10 },
  );
});

test("wave185d property: work-state reporter clock rollback breaks dedupe suppression", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5_000 }), async (rollbackMs) => {
      const h = makeWorkStateHarness({ dedupeMs: 60_000 });
      await h.reporter.report(TARGET, "working");
      h.advance(-rollbackMs);
      await h.reporter.report(TARGET, "working");
      assert.equal(h.calls.length, 2);
    }),
    { seed: propertySeed(SEED + 14), numRuns: 8 },
  );
});

test("wave185d boundary: work-state reporter stop is idempotent and drops future reports", async () => {
  const h = makeWorkStateHarness({ dedupeMs: 0 });
  h.reporter.stop();
  h.reporter.stop();
  await h.reporter.report(TARGET, "working");
  assert.equal(h.calls.length, 0);
});

// --- 16..24: connectors/gmailReceipt.ts ---

test("wave185d property: GmailReceiptConnector rejects dot-segment msgId before fetching message", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(".", ".."), async (msgId) => {
      await withGoogleCred(async (credFile) => {
        const seen: string[] = [];
        const connector = new GmailReceiptConnector({
          credentialPath: credFile,
          fetchImpl: (async (url: any) => {
            seen.push(String(url));
            return jsonResponse({ messages: [{ id: msgId }] });
          }) as typeof fetch,
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
          /No matching receipt email found/,
        );
        assert.equal(seen.length, 1);
      });
    }),
    { seed: propertySeed(SEED + 16), numRuns: 6 },
  );
});

test("wave185d property: GmailReceiptConnector rejects dot-segment attachmentId before fetching attachment", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(".", ".."), async (attachmentId) => {
      await withGoogleCred(async (credFile) => {
        const seen: string[] = [];
        const connector = new GmailReceiptConnector({
          credentialPath: credFile,
          fetchImpl: (async (url: any) => {
            const urlStr = String(url);
            seen.push(urlStr);
            if (urlStr.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
            return jsonResponse({
              id: "msg-185",
              internalDate: "1790851200000",
              payload: {
                headers: [{ name: "Subject", value: "receipt" }],
                parts: [{ filename: "r.pdf", body: { attachmentId, size: 2 } }],
              },
            });
          }) as typeof fetch,
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
          /attachment id is malformed/i,
        );
        assert.equal(seen.some((u) => u.includes("/attachments/")), false);
      });
    }),
    { seed: propertySeed(SEED + 17), numRuns: 6 },
  );
});

test("wave185d property: GmailReceiptConnector rejects coerced non-decimal internalDate values", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("", "   ", null, false, true, [], "0x10", "-1", "1e5", "123.4", "123ms"),
      async (badDate) => {
        await withGoogleCred(async (credFile) => {
          const connector = new GmailReceiptConnector({
            credentialPath: credFile,
            fetchImpl: (async (url: any) => {
              if (String(url).includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
              return jsonResponse({
                id: "msg-185",
                internalDate: badDate,
                payload: { headers: [{ name: "Subject", value: "receipt" }] },
              });
            }) as typeof fetch,
          });
          await assert.rejects(
            connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
            /timestamp is malformed/i,
          );
        });
      },
    ),
    { seed: propertySeed(SEED + 18), numRuns: 14 },
  );
});

test("wave185d property: GmailReceiptConnector accepts decimal string and safe integer internalDate", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 2_000_000_000_000 }), fc.boolean(), async (ms, asString) => {
      await withGoogleCred(async (credFile) => {
        const connector = new GmailReceiptConnector({
          credentialPath: credFile,
          fetchImpl: (async (url: any) => {
            if (String(url).includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
            return jsonResponse({
              id: "msg-185",
              internalDate: asString ? String(ms) : ms,
              payload: { headers: [{ name: "Subject", value: "receipt" }] },
            });
          }) as typeof fetch,
        });
        const out = await connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" });
        assert.equal(out.sent_at, new Date(ms).toISOString());
      });
    }),
    { seed: propertySeed(SEED + 19), numRuns: 10 },
  );
});

test("wave185d property: GmailReceiptConnector rejects non-string body.data cleanly", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(123, true, {}, ["abc"]), async (badBodyData) => {
      await withGoogleCred(async (credFile) => {
        const connector = new GmailReceiptConnector({
          credentialPath: credFile,
          fetchImpl: (async (url: any) => {
            if (String(url).includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
            return jsonResponse({
              id: "msg-185",
              internalDate: "1790851200000",
              payload: {
                headers: [{ name: "Subject", value: "receipt" }],
                body: { data: badBodyData },
              },
            });
          }) as typeof fetch,
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
          /body encoding is invalid/i,
        );
      });
    }),
    { seed: propertySeed(SEED + 20), numRuns: 8 },
  );
});

test("wave185d property: GmailReceiptConnector ignores non-string attachment filename objects", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom({ length: 1 }, 123, true, ["file.pdf"]), async (badFilename) => {
      await withGoogleCred(async (credFile) => {
        const connector = new GmailReceiptConnector({
          credentialPath: credFile,
          fetchImpl: (async (url: any) => {
            if (String(url).includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
            return jsonResponse({
              id: "msg-185",
              internalDate: "1790851200000",
              payload: {
                headers: [{ name: "Subject", value: "receipt" }],
                parts: [{ filename: badFilename, body: { size: 4, data: Buffer.from("abcd").toString("base64url") } }],
              },
            });
          }) as typeof fetch,
        });
        const out = await connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" });
        assert.equal(out.attachment_name, null);
        assert.equal(out.attachment_sha256, null);
      });
    }),
    { seed: propertySeed(SEED + 21), numRuns: 8 },
  );
});

test("wave185d property: GmailReceiptConnector rejects non-canonical base64url body encoding", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("a", "ab=", "ab===", "ab+c", "ab/c", "AB="), async (badB64) => {
      await withGoogleCred(async (credFile) => {
        const connector = new GmailReceiptConnector({
          credentialPath: credFile,
          fetchImpl: (async (url: any) => {
            if (String(url).includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
            return jsonResponse({
              id: "msg-185",
              internalDate: "1790851200000",
              payload: {
                headers: [{ name: "Subject", value: "receipt" }],
                body: { data: badB64 },
              },
            });
          }) as typeof fetch,
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
          /body encoding is invalid/i,
        );
      });
    }),
    { seed: propertySeed(SEED + 22), numRuns: 10 },
  );
});

test("wave185d boundary: GmailReceiptConnector rejects oversized declared attachment before download", async () => {
  await withGoogleCred(async (credFile) => {
    let attachmentFetched = false;
    const connector = new GmailReceiptConnector({
      credentialPath: credFile,
      fetchImpl: (async (url: any) => {
        const urlStr = String(url);
        if (urlStr.includes("/attachments/")) {
          attachmentFetched = true;
          return jsonResponse({});
        }
        if (urlStr.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
        return jsonResponse({
          id: "msg-185",
          internalDate: "1790851200000",
          payload: {
            headers: [{ name: "Subject", value: "receipt" }],
            parts: [{ filename: "huge.pdf", body: { attachmentId: "att-1", size: 5 * 1024 * 1024 + 1 } }],
          },
        });
      }) as typeof fetch,
    });
    await assert.rejects(
      connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
      /too large/i,
    );
    assert.equal(attachmentFetched, false);
  });
});

test("wave185d boundary: GmailReceiptConnector rejects response size mismatch on attachment", async () => {
  await withGoogleCred(async (credFile) => {
    const connector = new GmailReceiptConnector({
      credentialPath: credFile,
      fetchImpl: (async (url: any) => {
        const urlStr = String(url);
        if (urlStr.includes("/attachments/")) {
          return jsonResponse({ data: Buffer.from("abcd").toString("base64url"), size: 5 });
        }
        if (urlStr.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-185" }] });
        return jsonResponse({
          id: "msg-185",
          internalDate: "1790851200000",
          payload: {
            headers: [{ name: "Subject", value: "receipt" }],
            parts: [{ filename: "r.pdf", body: { attachmentId: "att-1", size: 4 } }],
          },
        });
      }) as typeof fetch,
    });
    await assert.rejects(
      connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" }),
      /size mismatch/i,
    );
  });
});

// --- 25..29: connectors/googleCalendar.ts ---

test("wave185d property: GoogleCalendarConnector rejects non-array truthy errors field", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom({ reason: "quota" }, "error", true, 500), async (errors) => {
      await withGoogleCred(async (credFile) => {
        const connector = new GoogleCalendarConnector({
          credentialPath: credFile,
          fetchImpl: (async () => jsonResponse({ calendars: { primary: { errors, busy: [] } } })) as typeof fetch,
        });
        await assert.rejects(
          connector.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02" }),
          /query failed/i,
        );
      });
    }),
    { seed: propertySeed(SEED + 25), numRuns: 8 },
  );
});

test("wave185d property: GoogleCalendarConnector rejects missing primary or non-array busy", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom({}, { calendars: {} }, { calendars: { primary: { busy: "bad" } } }, { calendars: { primary: {} } }),
      async (body) => {
        await withGoogleCred(async (credFile) => {
          const connector = new GoogleCalendarConnector({
            credentialPath: credFile,
            fetchImpl: (async () => jsonResponse(body)) as typeof fetch,
          });
          await assert.rejects(
            connector.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02" }),
            /query failed/i,
          );
        });
      },
    ),
    { seed: propertySeed(SEED + 26), numRuns: 8 },
  );
});

test("wave185d property: GoogleCalendarConnector rejects reversed or invalid busy slots", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        { start: "2026-10-01T10:00:00Z", end: "2026-10-01T10:00:00Z" },
        { start: "2026-10-01T11:00:00Z", end: "2026-10-01T10:00:00Z" },
        { start: "2026-10-01 09:00:00Z", end: "2026-10-01T10:00:00Z" },
        { start: "2026-02-30T09:00:00Z", end: "2026-03-01T10:00:00Z" },
      ),
      async (slot) => {
        await withGoogleCred(async (credFile) => {
          const connector = new GoogleCalendarConnector({
            credentialPath: credFile,
            fetchImpl: (async () => jsonResponse({ calendars: { primary: { busy: [slot] } } })) as typeof fetch,
          });
          await assert.rejects(
            connector.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02" }),
            /malformed/i,
          );
        });
      },
    ),
    { seed: propertySeed(SEED + 27), numRuns: 8 },
  );
});

test("wave185d boundary: GoogleCalendarConnector rejects busy arrays exceeding MAX_BUSY_SLOTS", async () => {
  await withGoogleCred(async (credFile) => {
    const busy = Array.from({ length: MAX_BUSY_SLOTS + 1 }, () => ({
      start: "2026-10-01T09:00:00Z",
      end: "2026-10-01T09:30:00Z",
    }));
    const connector = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: (async () => jsonResponse({ calendars: { primary: { busy } } })) as typeof fetch,
    });
    await assert.rejects(
      connector.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02" }),
      /too large/i,
    );
  });
});

test("wave185d boundary: GoogleCalendarConnector canonicalizes offsets to sorted UTC slots without extra keys", async () => {
  await withGoogleCred(async (credFile) => {
    const connector = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: (async () => jsonResponse({
        calendars: {
          primary: {
            busy: [
              { start: "2026-10-01T14:00:00+02:00", end: "2026-10-01T15:00:00+02:00", summary: "private" },
              { start: "2026-10-01T10:00:00+00:00", end: "2026-10-01T11:00:00+00:00", organizer: "secret@example.com" },
            ],
          },
        },
      })) as typeof fetch,
    });
    const out = await connector.fetch("calendar.free_busy", { date_from: "2026-10-01", date_to: "2026-10-02" });
    assert.deepEqual(out.busy, [
      { start: "2026-10-01T10:00:00.000Z", end: "2026-10-01T11:00:00.000Z" },
      { start: "2026-10-01T12:00:00.000Z", end: "2026-10-01T13:00:00.000Z" },
    ]);
    assert.equal(JSON.stringify(out).includes("private"), false);
    assert.equal(JSON.stringify(out).includes("secret@example.com"), false);
  });
});

// --- 30..36: engines/httpUrlPolicy.ts & engines/httpEngines.ts ---

test("wave185d property: httpUrlPolicy rejects ASCII control chars in URL authority", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("\n", "\r", "\t", "\u0000", "\u0007", "\u001b", "\u007f"),
      fc.constantFrom(["https://api.exam", "ple.com"], ["http://127.0.0.1", ":8080/a"]),
      (ctrl, [prefix, suffix]) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`${prefix}${ctrl}${suffix}`), false);
      },
    ),
    { seed: propertySeed(SEED + 30), numRuns: 20 },
  );
});

test("wave185d property: httpUrlPolicy rejects userinfo including empty userinfo", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(
        "https://:@example.com/v1",
        "http://:@127.0.0.1:8080/v1",
        "https://user@example.com/v1",
        "https://user:pass@example.com/v1",
        "http://user:pass@localhost:11434",
        "https://@example.com",
      ),
      (url) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false);
      },
    ),
    { seed: propertySeed(SEED + 31), numRuns: 12 },
  );
});

test("wave185d property: httpUrlPolicy allows https and loopback http hosts", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(
        "https://api.example.com",
        "https://api.example.com/v1/chat",
        "https://api.example.com:8443/v1",
        "http://127.0.0.1",
        "http://127.0.0.1:11434/v1",
        "http://localhost:8080/hook",
        "http://[::1]:3000/v1",
      ),
      (url) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), true);
      },
    ),
    { seed: propertySeed(SEED + 32), numRuns: 14 },
  );
});

test("wave185d property: httpUrlPolicy rejects non-loopback http and loopback lookalikes", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(
        "http://example.com",
        "http://127.0.0.1.evil.com",
        "http://localhost.evil.com",
        "http://127.0.0.2:8080",
        "http://192.168.1.1",
        "http://[::1].evil.com",
      ),
      (url) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false);
      },
    ),
    { seed: propertySeed(SEED + 33), numRuns: 12 },
  );
});

test("wave185d property: httpUrlPolicy rejects non-http schemes", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("ftp://example.com", "file:///etc/passwd", "ws://127.0.0.1:8080", "wss://example.com", "javascript:alert(1)", "data:text/plain,hi"),
      (url) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false);
      },
    ),
    { seed: propertySeed(SEED + 34), numRuns: 12 },
  );
});

test("wave185d property: isAllowedOpenAiBaseUrl rejects query and fragment", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(
        "https://api.example.com/v1?key=1",
        "https://api.example.com/v1#frag",
        "http://127.0.0.1:11434/v1?x=1",
        "http://localhost:11434/v1#top",
      ),
      (url) => {
        assert.equal(isAllowedOpenAiBaseUrl(url), false);
      },
    ),
    { seed: propertySeed(SEED + 35), numRuns: 8 },
  );
});

test("wave185d property: webhookEngine signs exact JSON body and blocks unsafe url before fetch", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 24), unicodeText(1, 24), async (secret, prompt) => {
      let called = false;
      const bad = webhookEngine({ kind: "webhook", url: "https://:@example.com/hook", secret, timeoutMs: 5_000 }, (async () => {
        called = true;
        return jsonResponse({ text: "nope" });
      }) as typeof fetch);
      await assert.rejects(bad.reply({ prompt, signal: new AbortController().signal }), /https or loopback http/);
      assert.equal(called, false);

      let seenBody = "";
      let seenSig = "";
      const good = webhookEngine({ kind: "webhook", url: "https://hook.example/reply", secret, timeoutMs: 5_000 }, (async (_url: any, init: any) => {
        seenBody = String(init.body);
        seenSig = String(init.headers["X-MAPR-Signature"]);
        return jsonResponse({ text: "ok" });
      }) as typeof fetch);
      assert.equal(await good.reply({ prompt, signal: new AbortController().signal }), "ok");
      const expected = createHmac("sha256", secret).update(seenBody).digest("hex");
      assert.equal(seenSig, expected);
    }),
    { seed: propertySeed(SEED + 36), numRuns: 10 },
  );
});

// --- 37..42: helper/agentIntegrations.ts ---

test("wave185d boundary: agentIntegrations rejects array body on install and remove", async () => {
  await withTmp("wave185d-int-arr-", async (dir) => {
    const svc = makeIntegrationService(dir, dir);
    const arrWithProps = Object.assign([], { seatId: "seat-1", confirm: true });
    for (const action of ["install", "remove"] as const) {
      await assert.rejects(
        svc[action]("claude-code", arrWithProps),
        (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "seat_id_required",
      );
    }
  });
});

test("wave185d boundary: agentIntegrations rejects prototype-inherited seatId", async () => {
  await withTmp("wave185d-int-proto-seat-", async (dir) => {
    const svc = makeIntegrationService(dir, dir);
    const body = Object.create({ seatId: "seat-1", confirm: true });
    for (const action of ["install", "remove"] as const) {
      await assert.rejects(
        svc[action]("claude-code", body),
        (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "seat_id_required",
      );
    }
  });
});

test("wave185d boundary: agentIntegrations rejects prototype-inherited confirm", async () => {
  await withTmp("wave185d-int-proto-confirm-", async (dir) => {
    const svc = makeIntegrationService(dir, dir);
    const body = Object.create({ confirm: true });
    body.seatId = "seat-1";
    for (const action of ["install", "remove"] as const) {
      await assert.rejects(
        svc[action]("claude-code", body),
        (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "confirmation_required",
      );
    }
  });
});

test("wave185d property: agentIntegrations rejects invalid seatId shapes", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("", "-bad", "../escape", "seat with space", "a".repeat(65), "seat/1"),
      async (seatId) => {
        await withTmp("wave185d-int-seat-", async (dir) => {
          const svc = makeIntegrationService(dir, dir);
          await assert.rejects(
            svc.install("claude-code", { seatId, confirm: true }),
            (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "invalid_seat_id",
          );
        });
      },
    ),
    { seed: propertySeed(SEED + 40), numRuns: 10 },
  );
});

test("wave185d property: agentIntegrations rejects unsupported method values", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("manual", "copy", "", null, 1, true), async (method) => {
      await withTmp("wave185d-int-method-", async (dir) => {
        const svc = makeIntegrationService(dir, dir);
        await assert.rejects(
          svc.install("claude-code", { seatId: "seat-1", confirm: true, method }),
          (err: unknown) => err instanceof HelperHttpError && err.status === 400 && err.message === "unsupported_method",
        );
      });
    }),
    { seed: propertySeed(SEED + 41), numRuns: 10 },
  );
});

test("wave185d property: agentIntegrations returns 404 for unknown agent keys", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 16), async (rawKey) => {
      const key = `unknown-${rawKey}`;
      await withTmp("wave185d-int-unknown-", async (dir) => {
        const svc = makeIntegrationService(dir, dir);
        await assert.rejects(
          svc.probe(key),
          (err: unknown) => err instanceof HelperHttpError && err.status === 404 && err.message === "agent_not_found",
        );
      });
    }),
    { seed: propertySeed(SEED + 42), numRuns: 6 },
  );
});

// --- 43..48: helper/cloudSeat.ts ---

test("wave185d boundary: checkCloudSeat treats array 200 response as unknown", async () => {
  const res = await checkCloudSeat({
    hubOrigin: HUB,
    seatId: SEAT_ID,
    agentToken: AGENT_TOKEN,
    fetchImpl: (async () => jsonResponse([{ seat_id: SEAT_ID, group_status: "added" }])) as typeof fetch,
  });
  assert.equal(res.state, "unknown");
  assert.equal(res.confirmedRemoval, undefined);
  assert.equal(res.tokenRenewed, false);
});

test("wave185d property: checkCloudSeat treats array 403/404 response as unconfirmed removal", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(403, 404), async (status) => {
      const res = await checkCloudSeat({
        hubOrigin: HUB,
        seatId: SEAT_ID,
        agentToken: AGENT_TOKEN,
        fetchImpl: (async () => jsonResponse(["Agent account required"], status)) as typeof fetch,
      });
      assert.equal(res.state, "removed");
      assert.equal(res.confirmedRemoval, undefined);
    }),
    { seed: propertySeed(SEED + 44), numRuns: 6 },
  );
});

test("wave185d property: checkCloudSeat ignores array responses on token renewal", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(200, 409), async (renewStatus) => {
      let step = 0;
      const res = await checkCloudSeat({
        hubOrigin: HUB,
        seatId: SEAT_ID,
        agentToken: AGENT_TOKEN,
        renewToken: true,
        fetchImpl: (async () => {
          step += 1;
          if (step === 1) return jsonResponse({ seat_id: SEAT_ID, group_status: "added", paused_at: null, removed_at: null });
          return jsonResponse(["not-a-record"], renewStatus);
        }) as typeof fetch,
      });
      assert.equal(res.state, "active");
      assert.equal(res.tokenRenewed, false);
      assert.equal(res.agentToken, AGENT_TOKEN);
      assert.equal(res.confirmedRemoval, undefined);
    }),
    { seed: propertySeed(SEED + 45), numRuns: 6 },
  );
});

test("wave185d property: checkCloudSeat rejects invalid seatId or control-char token", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        { seatId: "../bad", agentToken: AGENT_TOKEN },
        { seatId: "seat-1", agentToken: "" },
        { seatId: "seat-1", agentToken: "tok with space" },
        { seatId: "seat-1", agentToken: "tok\r\nInjected: 1" },
        { seatId: "seat-1", agentToken: "a".repeat(2049) },
      ),
      async (input) => {
        await assert.rejects(
          checkCloudSeat({ hubOrigin: HUB, ...input, fetchImpl: (async () => jsonResponse({})) as typeof fetch }),
          /invalid_cloud_seat_input/,
        );
      },
    ),
    { seed: propertySeed(SEED + 46), numRuns: 10 },
  );
});

test("wave185d property: checkCloudSeat keeps old token when renewal token is malformed", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("", "  ", "bad token", "bad\ntoken", 123, null), async (badTok) => {
      let step = 0;
      const res = await checkCloudSeat({
        hubOrigin: HUB,
        seatId: SEAT_ID,
        agentToken: AGENT_TOKEN,
        renewToken: true,
        fetchImpl: (async () => {
          step += 1;
          if (step === 1) return jsonResponse({ seat_id: SEAT_ID, group_status: "added", paused_at: null, removed_at: null });
          return jsonResponse({ agent_token: badTok });
        }) as typeof fetch,
      });
      assert.equal(res.state, "active");
      assert.equal(res.tokenRenewed, false);
      assert.equal(res.agentToken, AGENT_TOKEN);
    }),
    { seed: propertySeed(SEED + 47), numRuns: 10 },
  );
});

test("wave185d boundary: checkCloudSeat maps paused and removed seat responses accurately", async () => {
  const paused = await checkCloudSeat({
    hubOrigin: HUB,
    seatId: SEAT_ID,
    agentToken: AGENT_TOKEN,
    fetchImpl: (async () => jsonResponse({
      seat_id: SEAT_ID,
      group_status: "added",
      paused_at: "2026-12-01T00:00:00.000Z",
      removed_at: null,
    })) as typeof fetch,
  });
  assert.equal(paused.state, "paused");
  assert.equal(paused.pausedAt, "2026-12-01T00:00:00.000Z");

  const removed = await checkCloudSeat({
    hubOrigin: HUB,
    seatId: SEAT_ID,
    agentToken: AGENT_TOKEN,
    fetchImpl: (async () => jsonResponse({
      seat_id: SEAT_ID,
      group_status: "removed",
      paused_at: null,
      removed_at: "2026-12-01T01:00:00.000Z",
    })) as typeof fetch,
  });
  assert.equal(removed.state, "removed");
  assert.equal(removed.confirmedRemoval, true);
});

// --- 49..52: configWrite/mcpTargets.ts ---

test("wave185d property: yamlFields goose rejects hostile serverName values", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("bad\nevil: true", "bad: value", "bad name", "../escape", "-leading", ""),
      (serverName) => {
        assert.throws(
          () => yamlFields(
            { id: "goose", label: "Goose", format: "yaml", rootKey: "extensions", entryStyle: "goose", paths: { default: homePath("x") } },
            { serverName, url: "http://127.0.0.1:4100/mcp", token: "tok" },
          ),
          (err: unknown) => err instanceof ConfigWriteError && err.code === "invalid_seat_id",
        );
      },
    ),
    { seed: propertySeed(SEED + 49), numRuns: 12 },
  );
});

test("wave185d boundary: yamlFields goose preserves unquoted safe name and escapes uri/token", () => {
  const fields = yamlFields(
    { id: "goose", label: "Goose", format: "yaml", rootKey: "extensions", entryStyle: "goose", paths: { default: homePath("x") } },
    { serverName: "parlor-seat_1", url: "http://127.0.0.1:4100/mcp?a=1\nb=2", token: 'tok"quote\nnext' },
  );
  assert.equal(fields[0], "name: parlor-seat_1");
  assert.ok(fields.every((line) => !line.includes("\n")));
});

test("wave185d property: serverNameForSeat enforces shape and parlor prefix", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9][A-Za-z0-9_-]{0,30}$/), (seatId) => {
      assert.equal(serverNameForSeat(seatId), `parlor-${seatId}`);
    }),
    { seed: propertySeed(SEED + 51), numRuns: 20 },
  );
});

test("wave185d property: tomlFields and jsonEntry prevent newline injection in values", () => {
  fc.assert(
    fc.property(unicodeText(1, 20), unicodeText(1, 20), (suffix, tokenSuffix) => {
      const url = `http://127.0.0.1:4100/${suffix}\n[evil]`;
      const token = `tok_${tokenSuffix}\r\nAuthorization: evil`;
      const codex = tomlFields(
        { id: "codex", label: "Codex", format: "toml", style: "codex-table", paths: { default: homePath("x") } },
        { serverName: "parlor-s1", url, token },
      );
      assert.ok(codex.every((line) => !line.includes("\n") && !line.includes("\r")));
      const entry = jsonEntry(
        { id: "j", label: "J", format: "json", serverPath: ["mcpServers"], entry: { urlField: "url" }, paths: { default: homePath("x") } },
        { serverName: "parlor-s1", url, token },
      ) as Record<string, any>;
      assert.equal(entry.url, url);
      assert.equal(entry.headers.Authorization, `Bearer ${token}`);
    }),
    { seed: propertySeed(SEED + 52), numRuns: 15 },
  );
});

// --- 53..60: trayState, agentScanCache, pairingInstall, workstreamHeartbeat ---

test("wave185d property: deriveTrayState offline dominates all other signals", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, HEARTBEAT_OFFLINE_THRESHOLD_SECONDS + 1, 10_000),
      fc.integer({ min: 0, max: 100 }),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        assert.deepEqual(
          deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking }),
          { state: "offline", badgeCount: 0 },
        );
      },
    ),
    { seed: propertySeed(SEED + 53), numRuns: 24 },
  );
});

test("wave185d property: deriveTrayState badgeCount is finite safe integer iff needs_you", () => {
  fc.assert(
    fc.property(
      fc.double({ min: -50, max: HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, noNaN: true }),
      fc.constantFrom(-5, 0, 0.9, 1, 3.7, Number.NaN, Number.NEGATIVE_INFINITY, Number.POSITIVE_INFINITY),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        const snap = deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking });
        assert.ok(Number.isSafeInteger(snap.badgeCount) && snap.badgeCount >= 0);
        if (snap.state === "needs_you") assert.ok(snap.badgeCount >= 1);
        else assert.equal(snap.badgeCount, 0);
      },
    ),
    { seed: propertySeed(SEED + 54), numRuns: 24 },
  );
});

test("wave185d property: deriveTrayState normalizes negative age and preserves priority order", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: -1000, max: 0 }),
      fc.boolean(),
      fc.boolean(),
      (age, paused, anyWorking) => {
        const needs = deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: 2, paused, anyWorking });
        assert.deepEqual(needs, { state: "needs_you", badgeCount: 2 });
        const noPending = deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: 0, paused, anyWorking });
        if (paused) assert.deepEqual(noPending, { state: "paused", badgeCount: 0 });
        else if (anyWorking) assert.deepEqual(noPending, { state: "working", badgeCount: 0 });
        else assert.deepEqual(noPending, { state: "idle", badgeCount: 0 });
      },
    ),
    { seed: propertySeed(SEED + 55), numRuns: 16 },
  );
});

test("wave185d property: createAgentScanCache rejects invalid ttlMs", () => {
  fc.assert(
    fc.property(fc.constantFrom(Number.NaN, -1, -0.1, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY), (ttlMs) => {
      assert.throws(() => createAgentScanCache({ ttlMs, scan: async () => [] }), /invalid_agent_scan_ttl/);
    }),
    { seed: propertySeed(SEED + 56), numRuns: 10 },
  );
});

test("wave185d property: createAgentScanCache defensively clones returned arrays and objects", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 12), async (suffix) => {
      const source = [makeLocalAgent(`k-${suffix}`)];
      const cache = createAgentScanCache({ scan: async () => source, ttlMs: 60_000 });
      const first = await cache.read();
      source[0].displayName = "mutated-source";
      first[0].displayName = "mutated-caller";
      first.push(makeLocalAgent("injected"));
      const second = await cache.read();
      assert.equal(second.length, 1);
      assert.equal(second[0].displayName, `Agent k-${suffix}`);
    }),
    { seed: propertySeed(SEED + 57), numRuns: 8 },
  );
});

test("wave185d property: validateDeviceLabel enforces 1..24 code points and rejects control/hidden text", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: MAX_DEVICE_LABEL_CHARS }), (count) => {
      assert.equal(validateDeviceLabel("书".repeat(count)), "书".repeat(count));
    }),
    { seed: propertySeed(SEED + 58), numRuns: 12 },
  );
  assert.equal(validateDeviceLabel("书".repeat(MAX_DEVICE_LABEL_CHARS + 1)), undefined);
  assert.equal(validateDeviceLabel("   \t  "), undefined);
  assert.equal(validateDeviceLabel("ok\u0007name"), undefined);
  assert.equal(validateDeviceLabel("\u200c\u200d"), undefined);
  assert.equal(validateDeviceLabel(123), undefined);
});

test("wave185d property: buildWorkstreamHeartbeat rejects unsafe ids, epochs, seqs, and event kinds", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(
        { seatId: "bad seat", event: { kind: "idle" }, epoch: 1, seq: 1 },
        { seatId: "mhp_secret.value", event: { kind: "idle" }, epoch: 1, seq: 1 },
        { seatId: "seat-1", event: { kind: "unknown_event" }, epoch: 1, seq: 1 },
        { seatId: "seat-1", event: { kind: "idle" }, epoch: 0, seq: 1 },
        { seatId: "seat-1", event: { kind: "idle" }, epoch: 1, seq: 1.5 },
        { seatId: "seat-1", event: { kind: "idle" }, epoch: Number.MAX_SAFE_INTEGER + 1, seq: 1 },
      ),
      (input) => {
        assert.equal(buildWorkstreamHeartbeat(input), null);
      },
    ),
    { seed: propertySeed(SEED + 59), numRuns: 12 },
  );
});

test("wave185d property: workstreamHeartbeatFingerprint ignores epoch/seq and distinguishes event kind", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(...WORKSTREAM_EVENT_KINDS),
      fc.integer({ min: 1, max: 1_000_000 }),
      fc.integer({ min: 1, max: 1_000_000 }),
      (kind, e1, e2) => {
        const a = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind }, epoch: e1, seq: 1 });
        const b = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind }, epoch: e2, seq: 99 });
        assert.ok(a && b);
        assert.equal(workstreamHeartbeatFingerprint(a), workstreamHeartbeatFingerprint(b));
      },
    ),
    { seed: propertySeed(SEED + 60), numRuns: 16 },
  );
  const working = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "assistant_started" }, epoch: 1, seq: 1 })!;
  const idle = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: 1, seq: 1 })!;
  assert.notEqual(workstreamHeartbeatFingerprint(working), workstreamHeartbeatFingerprint(idle));
});
