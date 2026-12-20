import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { MAX_TASK_ROUNDS } from "../canonical.ts";
import { composeReply } from "../composeReply.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { buildVerdictPrompt, nextStep, parseVerdict } from "../coordinator.ts";
import { appendDiagnosticEvent, redactSensitiveText } from "../diagnostics.ts";
import { CLI_AGENT_SPECS, cliAgentSpec } from "../engines/cliAgentSpecs.ts";
import {
  claudeArgv,
  cliAgentArgv,
  codexArgv,
  copyOutputChunkWithinCap,
  escapeSbplString,
  geminiArgv,
  readUtf8BoundedLoop,
  runCli,
} from "../engines/cliEngines.ts";
import {
  isAllowedOpenAiBaseUrl,
  openAiCompatibleEngine,
  webhookEngine,
} from "../engines/httpEngines.ts";
import { MAX_REPLY_BYTES } from "../engines/types.ts";
import {
  buildActionRequestEnvelope,
  decodeEnvelope,
  ENVELOPE_PREFIX,
  encodeEnvelope,
  isDateRange,
  type Envelope,
  type RequestEnvelope,
  type ResultEnvelope,
  type TaskEnvelope,
} from "../envelope.ts";
import { buildResult } from "../executor.ts";
import {
  buildGrant,
  signActionResult,
  signGrant,
  verifyActionResultSignature,
  verifyGrant,
} from "../grant.ts";
import { isXmtpPeerAddress, missingMembers } from "../groupMembers.ts";
import {
  fetchHubGroupId,
  fetchHubSeatPeers,
  isXmtpGroupId,
  resolveGroupPlan,
} from "../groupPlan.ts";
import {
  invalidateGroupMembershipCacheUpdate,
  isSelfRemovalUpdate,
} from "../groupUpdates.ts";
import { handleEnvelope, inboundTaskRoundClaimKey } from "../handleEnvelope.ts";
import { BoundedIdentityCache, IDENTITY_CACHE_TTL_MS } from "../identityCache.ts";
import type { Policy } from "../policy.ts";
import { TaskStore } from "../taskStore.ts";

// Hardhat public test keys — unit tests only.
const OWNER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80";
const OWNER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const OTHER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
const PEER = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const THIRD = "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc";
const NOW = new Date("2026-10-01T08:00:00.000Z");
const WAIT_MS = 10_000;

const magicKeyArb = fc.constantFrom("__proto__", "constructor", "prototype");
const hexCharArb = fc.constantFrom(..."0123456789abcdef");
const addressArb = fc
  .array(hexCharArb, { minLength: 40, maxLength: 40 })
  .map((chars) => `0x${chars.join("")}`);
const upperOrMixedAddressArb = fc
  .array(fc.constantFrom(..."0123456789abcdefABCDEF"), { minLength: 40, maxLength: 40 })
  .map((chars) => `0x${chars.join("")}`);
const safeIdArb = fc.stringMatching(/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,24}$/);
const wsOnlyArb = fc.stringMatching(/^[ \t]{1,12}$/);
const controlCharArb = fc.constantFrom("\x00", "\x01", "\x07", "\x08", "\x1b", "\x7f", "\u2028", "\u2029", "\u202e", "\ud800", "\udfff");

function makePolicy(allow: string[] = [PEER]): Policy {
  const allowMap: Record<string, string[]> = {};
  for (const peer of allow) allowMap[peer.toLowerCase()] = ["calendar.free_busy", "task.run"];
  return {
    allow: allowMap,
    max_range_days: 31,
  };
}

async function withTempDir<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function makeTask(round = 1, to = PEER, requestId = "task-189d"): TaskEnvelope {
  return {
    kind: "task",
    request_id: requestId,
    to,
    goal: "Complete checklist",
    acceptance: ["Provide evidence"],
    round,
  };
}

function makeResult(round = 1, to = OWNER, requestId = "task-189d"): ResultEnvelope {
  return {
    kind: "result",
    request_id: requestId,
    to,
    round,
    summary: "Done",
    evidence: ["item-1"],
  };
}

async function withTimeout<T>(promise: Promise<T>, label: string, ms = WAIT_MS): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error(`timeout:${label}`)), ms);
      }),
    ]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

function makeHandleDeps(dir: string, overrides: Partial<Parameters<typeof handleEnvelope>[1]> = {}): Parameters<typeof handleEnvelope>[1] {
  return {
    selfAddress: OWNER,
    policy: makePolicy([PEER, THIRD]),
    queue: new ConsentQueue(path.join(dir, "consent.json")),
    send: async () => {},
    appendLedger: async () => {},
    storeDisclosure: async () => true,
    now: () => NOW,
    ...overrides,
  };
}

// ── 1. envelope.ts (12 tests) ──

test("w189d-01 envelope: decodeEnvelope rejects top-level magic prototype keys", () => {
  fc.assert(
    fc.property(
      magicKeyArb,
      fc.constantFrom("request", "consent_pending", "denial", "task", "result", "verdict", "action_request", "member_revoked"),
      (magic, kind) => {
        const base =
          kind === "request"
            ? `"kind":"request","request_id":"r1","to":"${PEER}","scope":"calendar.free_busy","purpose":"ok","constraints":{"date_from":"2026-10-01","date_to":"2026-10-02"}`
            : kind === "consent_pending"
              ? `"kind":"consent_pending","request_id":"r1","to":"${PEER}"`
              : kind === "denial"
                ? `"kind":"denial","request_id":"r1","to":"${PEER}","reason":"cannot"`
                : kind === "task"
                  ? `"kind":"task","request_id":"r1","to":"${PEER}","goal":"g","acceptance":["a"],"round":1`
                  : kind === "result"
                    ? `"kind":"result","request_id":"r1","to":"${PEER}","round":1,"summary":"s","evidence":[]`
                    : kind === "verdict"
                      ? `"kind":"verdict","request_id":"r1","to":"${PEER}","round":1,"accepted":true,"challenge":""`
                      : kind === "action_request"
                        ? `"kind":"action_request","request_id":"r1","to":"${PEER}","action":"gmail.send","params":{},"purpose":"ok"`
                        : `"kind":"member_revoked","request_id":"r1","to":"*","address":"${PEER}"`;
        const wire = `${ENVELOPE_PREFIX}{${base},"${magic}":{"polluted":true}}`;
        assert.equal(decodeEnvelope(wire), null);
      },
    ),
    { seed: 189001, numRuns: 40 },
  );
  assert.equal(({} as Record<string, unknown>).polluted, undefined);
});

test("w189d-02 envelope: decodeEnvelope rejects nested magic keys in action_request.params", () => {
  fc.assert(
    fc.property(magicKeyArb, fc.integer({ min: 0, max: 3 }), (magic, depth) => {
      let inner = `{"${magic}":{"admin":true}}`;
      for (let i = 0; i < depth; i += 1) {
        inner = i % 2 === 0 ? `{"nest":${inner}}` : `{"arr":[${inner}]}`;
      }
      const wire = `${ENVELOPE_PREFIX}{"kind":"action_request","request_id":"r1","to":"${PEER}","action":"gmail.send","params":${inner},"purpose":"ok"}`;
      assert.equal(decodeEnvelope(wire), null);
    }),
    { seed: 189002, numRuns: 30 },
  );
});

test("w189d-03 envelope: buildActionRequestEnvelope rejects magic keys at any depth", () => {
  fc.assert(
    fc.property(magicKeyArb, fc.integer({ min: 0, max: 3 }), (magic, depth) => {
      let node: Record<string, unknown> = JSON.parse(`{"${magic}":{"p":1}}`);
      for (let i = 0; i < depth; i += 1) {
        node = i % 2 === 0 ? { child: node } : { list: [node] };
      }
      const built = buildActionRequestEnvelope({ to: PEER, action: "gmail.send", params: node, purpose: "ok" }, OWNER);
      assert.deepEqual(built, { ok: false, reason: "bad_params" });
    }),
    { seed: 189003, numRuns: 30 },
  );
});

test("w189d-04 envelope: decodeEnvelope rejects non-object and array JSON payloads", () => {
  fc.assert(
    fc.property(fc.constantFrom("null", "true", "false", "0", "42", '"hi"', "[]", "[1,2]", "{}"), (body) => {
      assert.equal(decodeEnvelope(ENVELOPE_PREFIX + body), null);
    }),
    { seed: 189004, numRuns: 20 },
  );
});

test("w189d-05 envelope: decodeEnvelope rejects whitespace-only scope and action", () => {
  fc.assert(
    fc.property(wsOnlyArb, (ws) => {
      const req = encodeEnvelope({
        kind: "request",
        request_id: "r1",
        to: PEER,
        scope: ws,
        purpose: "ok",
        constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
      } as RequestEnvelope);
      assert.equal(decodeEnvelope(req), null);
      const act = encodeEnvelope({
        kind: "action_request",
        request_id: "r2",
        to: PEER,
        action: ws,
        params: {},
        purpose: "ok",
      } as Envelope);
      assert.equal(decodeEnvelope(act), null);
    }),
    { seed: 189005, numRuns: 30 },
  );
});

test("w189d-06 envelope: decodeEnvelope rejects whitespace-only rejected verdict challenge", () => {
  fc.assert(
    fc.property(wsOnlyArb, (ws) => {
      const wire = encodeEnvelope({
        kind: "verdict",
        request_id: "r1",
        to: PEER,
        round: 1,
        accepted: false,
        challenge: ws,
      });
      assert.equal(decodeEnvelope(wire), null);
    }),
    { seed: 189006, numRuns: 30 },
  );
});

test("w189d-07 envelope: isDateRange rejects arrays and prototype-inherited dates", () => {
  fc.assert(
    fc.property(fc.constantFrom("2026-10-01", "2026-12-31"), (day) => {
      const proto = { date_from: day, date_to: day };
      const inherited = Object.create(proto);
      assert.equal(isDateRange(inherited), false);
      const arr = Object.assign([], { date_from: day, date_to: day });
      assert.equal(isDateRange(arr), false);
      assert.equal(isDateRange({ date_from: day, date_to: day }), true);
    }),
    { seed: 189007, numRuns: 20 },
  );
});

test("w189d-08 envelope: buildActionRequestEnvelope handles non-string selfAddress and self requests", () => {
  const selfRes = buildActionRequestEnvelope(
    { to: OWNER.toUpperCase(), action: "gmail.send", params: {}, purpose: "ok" },
    OWNER,
  );
  assert.deepEqual(selfRes, { ok: false, reason: "self_request" });
  const badSelf = buildActionRequestEnvelope(
    { to: PEER, action: "gmail.send", params: {}, purpose: "ok" },
    null as unknown as string,
  );
  assert.deepEqual(badSelf, { ok: false, reason: "self_request" });
});

test("w189d-09 envelope: decodeEnvelope rejects control chars and lone surrogates in text fields", () => {
  fc.assert(
    fc.property(controlCharArb, (ctrl) => {
      const req = encodeEnvelope({
        kind: "request",
        request_id: "r1",
        to: PEER,
        scope: "calendar.free_busy",
        purpose: `hello${ctrl}world`,
        constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
      });
      const task = encodeEnvelope({ ...makeTask(), goal: `g${ctrl}x` });
      const res = encodeEnvelope({ ...makeResult(1, PEER), summary: `s${ctrl}x` });
      const ev = encodeEnvelope({ ...makeResult(1, PEER), evidence: [`e${ctrl}x`] });
      assert.equal(decodeEnvelope(req), null);
      assert.equal(decodeEnvelope(task), null);
      assert.equal(decodeEnvelope(res), null);
      assert.equal(decodeEnvelope(ev), null);
    }),
    { seed: 189009, numRuns: 30 },
  );
});

test("w189d-10 envelope: decodeEnvelope rejects payloads larger than 64 KiB", () => {
  const oversized = `${ENVELOPE_PREFIX}${JSON.stringify({ kind: "consent_pending", request_id: "r1", to: PEER, pad: "a".repeat(65 * 1024) })}`;
  assert.equal(decodeEnvelope(oversized), null);
});

test("w189d-11 envelope: pointer_beacon enforces closed keys, glyphs, and conv_seq range", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("reaction", "room_pin", "room_unpin"),
      fc.integer({ min: 1, max: 10_000 }),
      (beaconKind, seq) => {
        const extra = `${ENVELOPE_PREFIX}${JSON.stringify({
          kind: "pointer_beacon",
          request_id: "pb1",
          to: "*",
          beacon_kind: beaconKind,
          message_id: "msg-1",
          ...(beaconKind === "reaction" ? { glyph: "👍" } : {}),
          conv_seq: seq,
          body: "leaked",
        })}`;
        assert.equal(decodeEnvelope(extra), null);
        if (beaconKind !== "reaction") {
          const withGlyph = `${ENVELOPE_PREFIX}${JSON.stringify({
            kind: "pointer_beacon",
            request_id: "pb2",
            to: "*",
            beacon_kind: beaconKind,
            message_id: "msg-1",
            glyph: "👍",
            conv_seq: seq,
          })}`;
          assert.equal(decodeEnvelope(withGlyph), null);
        }
      },
    ),
    { seed: 189011, numRuns: 30 },
  );
});

test("w189d-12 envelope: valid task/result/verdict round-trip through encode and decode", () => {
  fc.assert(
    fc.property(
      safeIdArb,
      addressArb,
      fc.integer({ min: 1, max: MAX_TASK_ROUNDS }),
      (id, to, round) => {
        const task: TaskEnvelope = makeTask(round, to, id);
        assert.deepEqual(decodeEnvelope(encodeEnvelope(task)), task);
        const result: ResultEnvelope = makeResult(round, to, id);
        assert.deepEqual(decodeEnvelope(encodeEnvelope(result)), result);
        const verdict = { kind: "verdict" as const, request_id: id, to, round, accepted: true, challenge: "" };
        assert.deepEqual(decodeEnvelope(encodeEnvelope(verdict)), verdict);
      },
    ),
    { seed: 189012, numRuns: 40 },
  );
});

// ── 2. handleEnvelope.ts (7 tests) ──

test("w189d-13 handleEnvelope: ignores non-broadcast envelopes addressed to '*'", async () => {
  await withTempDir("w189d-he13-", async (dir) => {
    const nonBroadcast: Envelope[] = [
      { kind: "request", request_id: "r1", to: "*", scope: "calendar.free_busy", purpose: "p", constraints: { date_from: "2026-10-01", date_to: "2026-10-02" } },
      { kind: "action_request", request_id: "r2", to: "*", action: "gmail.send", params: {}, purpose: "p" },
      { kind: "task", request_id: "r3", to: "*", goal: "g", acceptance: ["a"], round: 1 },
      { kind: "denial", request_id: "r4", to: "*", reason: "cannot" },
      { kind: "consent_pending", request_id: "r5", to: "*" },
      { kind: "result", request_id: "r6", to: "*", round: 1, summary: "s", evidence: [] },
      { kind: "verdict", request_id: "r7", to: "*", round: 1, accepted: true, challenge: "" },
    ];
    let sends = 0;
    const deps = makeHandleDeps(dir, { send: async () => { sends += 1; } });
    for (const envelope of nonBroadcast) {
      assert.equal(await handleEnvelope({ envelope, sender: PEER, conversationId: "c1" }, deps), "ignored");
    }
    assert.equal(sends, 0);
  });
});

test("w189d-14 handleEnvelope: allows '*' only for member_revoked and pointer_beacon", async () => {
  await withTempDir("w189d-he14-", async (dir) => {
    let revokedCalls = 0;
    let beaconCalls = 0;
    const deps = makeHandleDeps(dir, {
      onMemberRevoked: async () => { revokedCalls += 1; return "applied"; },
      onPointerBeacon: () => { beaconCalls += 1; return "applied"; },
    });
    assert.equal(
      await handleEnvelope(
        { envelope: { kind: "member_revoked", request_id: "mr1", to: "*", address: PEER }, sender: PEER, conversationId: "c1" },
        deps,
      ),
      "noted",
    );
    assert.equal(
      await handleEnvelope(
        { envelope: { kind: "pointer_beacon", request_id: "pb1", to: "*", beacon_kind: "room_pin", message_id: "m1", conv_seq: 1 }, sender: PEER, conversationId: "c1" },
        deps,
      ),
      "beacon_applied",
    );
    assert.equal(revokedCalls, 1);
    assert.equal(beaconCalls, 1);
  });
});

test("w189d-15 handleEnvelope: deduplicates concurrent result processing and releases lock on error", async () => {
  await withTempDir("w189d-he-", async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    const task = makeTask(1, PEER, "race-1");
    await store.add(task);
    const origRecordResult = store.recordResult.bind(store);
    let releaseRecord!: () => void;
    let recordEntered!: () => void;
    const enteredPromise = new Promise<void>((resolve) => { recordEntered = resolve; });
    const recordGate = new Promise<void>((resolve) => { releaseRecord = resolve; });
    let failFirst = true;
    store.recordResult = async (requestId, result) => {
      if (failFirst) {
        recordEntered();
        await recordGate;
        throw new Error("boom");
      }
      return origRecordResult(requestId, result);
    };
    let modelCalls = 0;
    const deps = makeHandleDeps(dir, {
      taskStore: store,
      completeModel: async () => {
        modelCalls += 1;
        return JSON.stringify({ accepted: true, challenge: "" });
      },
    });
    const resEnv = makeResult(1, OWNER, "race-1");
    const first = handleEnvelope({ envelope: resEnv, sender: PEER, conversationId: "c1" }, deps);
    await withTimeout(enteredPromise, "recordEntered");
    // While first recordResult is in-flight (before results.length updates), second MUST return "duplicate".
    const second = await handleEnvelope({ envelope: resEnv, sender: PEER, conversationId: "c1" }, deps);
    assert.equal(second, "duplicate");
    releaseRecord();
    await assert.rejects(first, /boom/);
    assert.equal(modelCalls, 0);
    // After failure, the in-flight lock MUST be released so a retry succeeds.
    failFirst = false;
    const third = await handleEnvelope({ envelope: resEnv, sender: PEER, conversationId: "c1" }, deps);
    assert.equal(third, "verdict_processed");
    assert.equal(modelCalls, 1);
  });
});

test("w189d-16 handleEnvelope: separate TaskStore instances do not block each other", async () => {
  await withTempDir("w189d-he2-", async (dir) => {
    const storeA = new TaskStore(path.join(dir, "a.json"));
    const storeB = new TaskStore(path.join(dir, "b.json"));
    const task = makeTask(1, PEER, "shared-id");
    await storeA.add(task);
    await storeB.add(task);
    let releaseA!: () => void;
    let startedA!: () => void;
    const aStarted = new Promise<void>((resolve) => { startedA = resolve; });
    const aGate = new Promise<void>((resolve) => { releaseA = resolve; });
    const pA = handleEnvelope(
      { envelope: makeResult(1, OWNER, "shared-id"), sender: PEER, conversationId: "c1" },
      makeHandleDeps(dir, {
        taskStore: storeA,
        completeModel: async () => { startedA(); await aGate; return '{"accepted":true,"challenge":""}'; },
      }),
    );
    await withTimeout(aStarted, "aStarted");
    try {
      const outB = await withTimeout(
        handleEnvelope(
          { envelope: makeResult(1, OWNER, "shared-id"), sender: PEER, conversationId: "c1" },
          makeHandleDeps(dir, { taskStore: storeB, completeModel: async () => '{"accepted":true,"challenge":""}' }),
        ),
        "storeB",
      );
      assert.equal(outB, "verdict_processed");
    } finally {
      releaseA();
      await pA;
    }
  });
});

test("w189d-17 handleEnvelope: action_request ignores prototype-inherited account field", async () => {
  await withTempDir("w189d-he17-", async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consent.json"));
    const origAccount = (Object.prototype as Record<string, unknown>).account;
    try {
      (Object.prototype as Record<string, unknown>).account = "spoofed-acct";
      const deps = makeHandleDeps(dir, {
        queue,
        policy: makePolicy([PEER]),
        canExecuteAction: () => true,
      });
      const outcome = await handleEnvelope(
        {
          envelope: {
            kind: "action_request",
            request_id: "ar-1",
            to: OWNER,
            action: "gmail.send",
            params: { to: ["alice@example.com"], subject: "Hello", body: "Body text" },
            purpose: "p",
          },
          sender: PEER,
          conversationId: "c1",
        },
        deps,
      );
      assert.equal(outcome, "denied");
      assert.equal(queue.get("ar-1"), null);
    } finally {
      if (origAccount === undefined) delete (Object.prototype as Record<string, unknown>).account;
      else (Object.prototype as Record<string, unknown>).account = origAccount;
    }
  });
});

test("w189d-18 handleEnvelope: task denied by rule never calls completeModel", async () => {
  await withTempDir("w189d-he18-", async (dir) => {
    let called = false;
    const deps = makeHandleDeps(dir, {
      policy: makePolicy([]),
      completeModel: async () => { called = true; return "nope"; },
    });
    const outcome = await handleEnvelope(
      { envelope: makeTask(1, OWNER, "t-deny"), sender: PEER, conversationId: "c1" },
      deps,
    );
    assert.equal(outcome, "denied");
    assert.equal(called, false);
  });
});

test("w189d-19 handleEnvelope: inboundTaskRoundClaimKey distinguishes all (request_id, round) pairs", () => {
  fc.assert(
    fc.property(
      fc.string({ minLength: 1, maxLength: 16 }),
      fc.integer({ min: 1, max: MAX_TASK_ROUNDS }),
      fc.string({ minLength: 1, maxLength: 16 }),
      fc.integer({ min: 1, max: MAX_TASK_ROUNDS }),
      (idA, rA, idB, rB) => {
        const kA = inboundTaskRoundClaimKey(makeTask(rA, PEER, idA));
        const kB = inboundTaskRoundClaimKey(makeTask(rB, PEER, idB));
        assert.equal(kA === kB, idA === idB && rA === rB);
      },
    ),
    { seed: 189019, numRuns: 50 },
  );
});

// ── 3. coordinator.ts (6 tests) ──

test("w189d-20 coordinator: parseVerdict rejects unclosed markdown fences", () => {
  assert.equal(parseVerdict('```json\n{"accepted":true,"challenge":""}'), null);
  assert.equal(parseVerdict('```\n{"accepted":true,"challenge":""}'), null);
  assert.equal(parseVerdict('{"accepted":true,"challenge":""}```'), null);
});

test("w189d-21 coordinator: parseVerdict accepts complete fences and rejects magic/extra keys", () => {
  fc.assert(
    fc.property(magicKeyArb, (magic) => {
      assert.deepEqual(parseVerdict('```json\n{"accepted":true,"challenge":""}\n```'), { accepted: true, challenge: "" });
      assert.equal(parseVerdict(`{"accepted":true,"challenge":"","${magic}":{}}`), null);
    }),
    { seed: 189021, numRuns: 20 },
  );
});

test("w189d-22 coordinator: parseVerdict rejects whitespace challenges, controls, and oversized input", () => {
  fc.assert(
    fc.property(wsOnlyArb, controlCharArb, (ws, ctrl) => {
      assert.equal(parseVerdict(JSON.stringify({ accepted: false, challenge: ws })), null);
      assert.equal(parseVerdict(JSON.stringify({ accepted: false, challenge: `bad${ctrl}` })), null);
    }),
    { seed: 189022, numRuns: 30 },
  );
  assert.equal(parseVerdict(" ".repeat(8193)), null);
});

test("w189d-23 coordinator: nextStep escalates on invalid task.round instead of looping", () => {
  fc.assert(
    fc.property(fc.constantFrom(0, -1, -100, Number.NaN, Infinity, -Infinity, 1.5), (round) => {
      assert.equal(nextStep(makeTask(round), { accepted: false, challenge: "fix" }, 5), "escalate");
    }),
    { seed: 189023, numRuns: 20 },
  );
});

test("w189d-24 coordinator: nextStep clamps maxRounds to [1, MAX_TASK_ROUNDS] with fallback 3", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: MAX_TASK_ROUNDS }), fc.integer({ min: 1, max: 200 }), (round, maxRounds) => {
      const cap = Math.min(maxRounds, MAX_TASK_ROUNDS);
      assert.equal(nextStep(makeTask(round), { accepted: true }, maxRounds), "done");
      assert.equal(
        nextStep(makeTask(round), { accepted: false, challenge: "x" }, maxRounds),
        round < cap ? "retry" : "escalate",
      );
    }),
    { seed: 189024, numRuns: 50 },
  );
  assert.equal(nextStep(makeTask(2), { accepted: false, challenge: "x" }, -1), "retry");
  assert.equal(nextStep(makeTask(3), { accepted: false, challenge: "x" }, -1), "escalate");
});

test("w189d-25 coordinator: buildVerdictPrompt wraps result inside trust frame", () => {
  const prompt = buildVerdictPrompt(makeTask(), makeResult());
  assert.ok(prompt.includes("Complete checklist"));
  assert.ok(prompt.includes("Done"));
  assert.ok(prompt.includes("parlor-untrusted"));
});

// ── 4. executor.ts (4 tests) ──

test("w189d-26 executor: buildResult handles non-string modelText without throwing", () => {
  for (const bad of [null, undefined, 123, { summary: "x" }, ["a"]]) {
    const res = buildResult(makeTask(), bad as unknown as string, OWNER);
    assert.equal(res.kind, "result");
    assert.equal(res.summary, "");
    assert.deepEqual(res.evidence, []);
  }
});

test("w189d-27 executor: buildResult ignores prototype-inherited summary/evidence", () => {
  const origSummary = (Object.prototype as Record<string, unknown>).summary;
  const origEvidence = (Object.prototype as Record<string, unknown>).evidence;
  try {
    (Object.prototype as Record<string, unknown>).summary = "POISON";
    (Object.prototype as Record<string, unknown>).evidence = ["POISON_EV"];
    const res = buildResult(makeTask(), "{}", OWNER);
    assert.equal(res.summary, "{}");
    assert.deepEqual(res.evidence, []);
  } finally {
    if (origSummary === undefined) delete (Object.prototype as Record<string, unknown>).summary;
    else (Object.prototype as Record<string, unknown>).summary = origSummary;
    if (origEvidence === undefined) delete (Object.prototype as Record<string, unknown>).evidence;
    else (Object.prototype as Record<string, unknown>).evidence = origEvidence;
  }
});

test("w189d-28 executor: buildResult strips invisible controls and caps summary/evidence lengths", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 30 }), (extra) => {
      const payload = JSON.stringify({
        summary: `ok\u202e\ud800${"😀".repeat(1005 + extra)}`,
        evidence: Array.from({ length: 15 }, (_, i) => `ev-${i}-\u200b-${"😀".repeat(260)}`),
      });
      const res = buildResult(makeTask(), payload, OWNER);
      assert.ok(res.summary.length <= 2000);
      assert.ok(!/[\u202e\ud800]/u.test(res.summary));
      assert.equal(res.evidence.length, 10);
      for (const item of res.evidence) assert.ok(item.length <= 500);
    }),
    { seed: 189028, numRuns: 20 },
  );
});

test("w189d-29 executor: buildResult validates recipient address and lowercases uppercase hex", () => {
  assert.throws(() => buildResult(makeTask(), "ok", "not-an-address"), /invalid_result_recipient/);
  assert.throws(() => buildResult(makeTask(), "ok", null as unknown as string), /invalid_result_recipient/);
  const mixed = `0x${OWNER.slice(2).toUpperCase()}`;
  assert.equal(buildResult(makeTask(), "ok", mixed).to, OWNER);
});

// ── 5. grant.ts (8 tests) ──

test("w189d-30 grant: buildGrant throws invalid_grant_clock on non-Date or invalid Date", () => {
  const base = {
    owner: OWNER,
    audience: PEER,
    requestId: "r1",
    scope: "calendar.free_busy",
    constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
    payload: { a: 1 },
  };
  for (const now of [null, undefined, Date.now(), "2026-10-01T00:00:00Z", new Date(Number.NaN)]) {
    assert.throws(() => buildGrant({ ...base, now: now as unknown as Date }), /invalid_grant_clock/);
  }
});

test("w189d-31 grant: buildGrant rejects empty range with extra keys, arrays, or inherited keys", () => {
  const base = { owner: OWNER, audience: PEER, requestId: "r1", scope: "gmail.send", payload: {}, now: NOW };
  assert.throws(() => buildGrant({ ...base, constraints: Object.create({ date_from: "", date_to: "" }) }), /invalid_grant_input/);
  assert.throws(() => buildGrant({ ...base, constraints: { date_from: "", date_to: "", extra: 1 } as any }), /invalid_grant_input/);
  assert.throws(() => buildGrant({ ...base, constraints: Object.assign([], { date_from: "", date_to: "" }) as any }), /invalid_grant_input/);
});

test("w189d-32 grant: buildGrant rejects whitespace-only requestId or scope", () => {
  fc.assert(
    fc.property(wsOnlyArb, (ws) => {
      assert.throws(() => buildGrant({
        owner: OWNER, audience: PEER, requestId: ws, scope: "gmail.send",
        constraints: { date_from: "", date_to: "" }, payload: {}, now: NOW,
      }), /invalid_grant_input/);
      assert.throws(() => buildGrant({
        owner: OWNER, audience: PEER, requestId: "r1", scope: ws,
        constraints: { date_from: "", date_to: "" }, payload: {}, now: NOW,
      }), /invalid_grant_input/);
    }),
    { seed: 189032, numRuns: 20 },
  );
});

test("w189d-33 grant: verifyGrant handles non-string expectedOwner/expectedAudience safely", async () => {
  const grant = buildGrant({
    owner: OWNER, audience: PEER, requestId: "r1", scope: "gmail.send",
    constraints: { date_from: "", date_to: "" }, payload: { ok: true }, now: NOW,
  });
  const sig = await signGrant(grant, OWNER_KEY);
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: null as any, expectedAudience: PEER, payload: { ok: true }, now: NOW }),
    { ok: false, reason: "wrong_owner" },
  );
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: OWNER, expectedAudience: 123 as any, payload: { ok: true }, now: NOW }),
    { ok: false, reason: "wrong_audience" },
  );
});

test("w189d-34 grant: verifyGrant returns expired on non-Date now or exact expiry", async () => {
  const grant = buildGrant({
    owner: OWNER, audience: PEER, requestId: "r1", scope: "gmail.send",
    constraints: { date_from: "", date_to: "" }, payload: { ok: true }, now: NOW,
  });
  const sig = await signGrant(grant, OWNER_KEY);
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: OWNER, expectedAudience: PEER, payload: { ok: true }, now: "bad" as any }),
    { ok: false, reason: "expired" },
  );
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: OWNER, expectedAudience: PEER, payload: { ok: true }, now: new Date(grant.expires_at) }),
    { ok: false, reason: "expired" },
  );
});

test("w189d-35 grant: verifyGrant returns payload_mismatch on circular or BigInt payloads", async () => {
  const grant = buildGrant({
    owner: OWNER, audience: PEER, requestId: "r1", scope: "gmail.send",
    constraints: { date_from: "", date_to: "" }, payload: { ok: true }, now: NOW,
  });
  const sig = await signGrant(grant, OWNER_KEY);
  const circular: Record<string, unknown> = {};
  circular.self = circular;
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: OWNER, expectedAudience: PEER, payload: circular, now: NOW }),
    { ok: false, reason: "payload_mismatch" },
  );
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: OWNER, expectedAudience: PEER, payload: { n: 1n }, now: NOW }),
    { ok: false, reason: "payload_mismatch" },
  );
});

test("w189d-36 grant: verifyGrant fast-fails empty or non-string signature", async () => {
  const grant = buildGrant({
    owner: OWNER, audience: PEER, requestId: "r1", scope: "gmail.send",
    constraints: { date_from: "", date_to: "" }, payload: { ok: true }, now: NOW,
  });
  assert.deepEqual(
    await verifyGrant({ grant, signature: "", expectedOwner: OWNER, expectedAudience: PEER, payload: { ok: true }, now: NOW }),
    { ok: false, reason: "bad_signature" },
  );
  assert.deepEqual(
    await verifyGrant({ grant, signature: null as any, expectedOwner: OWNER, expectedAudience: PEER, payload: { ok: true }, now: NOW }),
    { ok: false, reason: "bad_signature" },
  );
});

test("w189d-37 grant: verifyActionResultSignature validates owner, status, signature, and fields", async () => {
  const base = { grant_id: "g1", request_id: "r1", params_hash: "a".repeat(64), status: "executed" as const, receipt: "rc-1", summary: "sent" };
  const sig = await signActionResult(base, OWNER_KEY);
  assert.equal(await verifyActionResultSignature({ ...base, owner: OWNER, signature: sig }), true);
  assert.equal(await verifyActionResultSignature({ ...base, owner: "BAD", signature: sig }), false);
  const badStatus = { ...base, status: "other" as any };
  const badStatusSig = await signActionResult(badStatus, OWNER_KEY);
  assert.equal(await verifyActionResultSignature({ ...badStatus, owner: OWNER, signature: badStatusSig }), false);
  assert.equal(await verifyActionResultSignature({ ...base, owner: OWNER, status: "uncertain", signature: sig }), false);
  assert.equal(await verifyActionResultSignature({ ...base, owner: OWNER, receipt: "tampered", signature: sig }), false);
  assert.equal(await verifyActionResultSignature({ ...base, owner: OWNER, signature: "0x1234" }), false);
  assert.equal(await verifyActionResultSignature({ ...base, owner: OWNER, signature: await signActionResult(base, OTHER_KEY) }), false);
});

// ── 6. groupMembers.ts (3 tests) ──

test("w189d-38 groupMembers: missingMembers rejects non-array inputs", () => {
  for (const bad of [null, undefined, "0x" + "1".repeat(40), { length: 0 }]) {
    assert.throws(() => missingMembers(bad as any, []), /invalid_xmtp_peer_address/);
    assert.throws(() => missingMembers([], bad as any), /invalid_xmtp_peer_address/);
  }
});

test("w189d-39 groupMembers: missingMembers normalizes case, deduplicates, and excludes present", () => {
  fc.assert(
    fc.property(
      fc.array(upperOrMixedAddressArb, { maxLength: 10 }),
      fc.array(upperOrMixedAddressArb, { maxLength: 10 }),
      (present, wanted) => {
        const result = missingMembers(present, wanted);
        const have = new Set(present.map((a) => a.toLowerCase()));
        assert.equal(new Set(result).size, result.length);
        for (const addr of result) {
          assert.equal(isXmtpPeerAddress(addr), true);
          assert.equal(have.has(addr), false);
        }
        const want = new Set(wanted.map((a) => a.toLowerCase()));
        for (const addr of want) {
          assert.equal(result.includes(addr), !have.has(addr));
        }
      },
    ),
    { seed: 189039, numRuns: 50 },
  );
});

test("w189d-40 groupMembers: isXmtpPeerAddress accepts only lowercase 40-hex addresses", () => {
  fc.assert(
    fc.property(addressArb, (addr) => {
      assert.equal(isXmtpPeerAddress(addr), true);
      assert.equal(isXmtpPeerAddress(addr.toUpperCase()), false);
      assert.equal(isXmtpPeerAddress(`${addr}0`), false);
      assert.equal(isXmtpPeerAddress(addr.slice(0, -1)), false);
    }),
    { seed: 189040, numRuns: 30 },
  );
});

// ── 7. groupPlan.ts (7 tests) ──

test("w189d-41 groupPlan: resolveGroupPlan rejects non-string envGroupId or hubGroupId", () => {
  assert.throws(() => resolveGroupPlan({ envGroupId: 123 as any, peerAddresses: [] }), /invalid_xmtp_group_id/);
  assert.throws(() => resolveGroupPlan({ hubGroupId: {} as any, peerAddresses: [] }), /invalid_xmtp_group_id/);
  assert.deepEqual(resolveGroupPlan({ hubGroupId: null, peerAddresses: [PEER] }), { action: "create" });
});

test("w189d-42 groupPlan: resolveGroupPlan honors env > hub > create > none precedence", () => {
  fc.assert(
    fc.property(
      fc.option(safeIdArb, { nil: undefined }),
      fc.option(safeIdArb, { nil: null }),
      fc.array(addressArb, { maxLength: 3 }),
      (envGroupId, hubGroupId, peerAddresses) => {
        const plan = resolveGroupPlan({ envGroupId, hubGroupId, peerAddresses });
        if (envGroupId) assert.deepEqual(plan, { action: "use", groupId: envGroupId, source: "env" });
        else if (hubGroupId) assert.deepEqual(plan, { action: "use", groupId: hubGroupId, source: "hub" });
        else if (peerAddresses.length > 0) assert.deepEqual(plan, { action: "create" });
        else assert.deepEqual(plan, { action: "none" });
      },
    ),
    { seed: 189042, numRuns: 40 },
  );
});

test("w189d-43 groupPlan: fetchHubSeatPeers rejects bad hubBaseUrl and CRLF/NUL token without fetch", async () => {
  let called = 0;
  const fetchImpl = (async () => { called += 1; return new Response("[]"); }) as typeof fetch;
  assert.equal(await fetchHubSeatPeers({ hubBaseUrl: null as any, hubRoomId: "r1", hubToken: "t", fetchImpl }), null);
  assert.equal(await fetchHubSeatPeers({ hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "a\r\nb", fetchImpl }), null);
  assert.equal(await fetchHubSeatPeers({ hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "a\0b", fetchImpl }), null);
  assert.equal(called, 0);
});

test("w189d-44 groupPlan: fetchHubSeatPeers rejects array entries and inherited fields", async () => {
  const origAddr = (Object.prototype as Record<string, unknown>).xmtp_address;
  const origName = (Object.prototype as Record<string, unknown>).agent_display_name;
  try {
    (Object.prototype as Record<string, unknown>).xmtp_address = PEER;
    (Object.prototype as Record<string, unknown>).agent_display_name = "Alice";
    assert.equal(
      await fetchHubSeatPeers({
        hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "tok",
        fetchImpl: (async () => new Response(JSON.stringify([{}]), { status: 200 })) as typeof fetch,
      }),
      null,
    );
    assert.equal(
      await fetchHubSeatPeers({
        hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "tok",
        fetchImpl: (async () => new Response(JSON.stringify([[]]), { status: 200 })) as typeof fetch,
      }),
      null,
    );
  } finally {
    if (origAddr === undefined) delete (Object.prototype as Record<string, unknown>).xmtp_address;
    else (Object.prototype as Record<string, unknown>).xmtp_address = origAddr;
    if (origName === undefined) delete (Object.prototype as Record<string, unknown>).agent_display_name;
    else (Object.prototype as Record<string, unknown>).agent_display_name = origName;
  }
});

test("w189d-45 groupPlan: fetchHubSeatPeers deduplicates equal peers and rejects conflicting names", async () => {
  const dup = [{ xmtp_address: PEER, agent_display_name: "Alice" }, { xmtp_address: PEER, agent_display_name: "Alice" }];
  const conflict = [{ xmtp_address: PEER, agent_display_name: "Alice" }, { xmtp_address: PEER, agent_display_name: "Bob" }];
  const peers = await fetchHubSeatPeers({
    hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "tok",
    fetchImpl: (async () => new Response(JSON.stringify(dup), { status: 200 })) as typeof fetch,
  });
  assert.deepEqual(peers, [{ xmtp_address: PEER, agent_display_name: "Alice" }]);
  assert.equal(
    await fetchHubSeatPeers({
      hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "tok",
      fetchImpl: (async () => new Response(JSON.stringify(conflict), { status: 200 })) as typeof fetch,
    }),
    null,
  );
});

test("w189d-46 groupPlan: fetchHubGroupId rejects bad origin, CRLF token, and inherited room/id", async () => {
  await assert.rejects(() => fetchHubGroupId({ hubBaseUrl: 123 as any, hubRoomId: "r1", hubToken: "tok" }), /invalid_hub_origin/);
  await assert.rejects(() => fetchHubGroupId({ hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "a\nb" }), /invalid_hub_token/);
  const origRoom = (Object.prototype as Record<string, unknown>).room;
  try {
    (Object.prototype as Record<string, unknown>).room = { xmtp_group_id: "g-poison" };
    await assert.rejects(
      () => fetchHubGroupId({
        hubBaseUrl: "http://hub.local", hubRoomId: "r1", hubToken: "tok",
        fetchImpl: (async () => new Response("{}", { status: 200 })) as typeof fetch,
      }),
      /invalid_hub_room_response/,
    );
  } finally {
    if (origRoom === undefined) delete (Object.prototype as Record<string, unknown>).room;
    else (Object.prototype as Record<string, unknown>).room = origRoom;
  }
});

test("w189d-47 groupPlan: isXmtpGroupId rejects leading punctuation, controls, and overlong ids", () => {
  fc.assert(
    fc.property(controlCharArb, (ctrl) => {
      assert.equal(isXmtpGroupId(`abc${ctrl}def`), false);
    }),
    { seed: 189047, numRuns: 20 },
  );
  for (const bad of ["", ".g", "-g", "_g", " g", "a".repeat(129), "a b", null as any]) {
    assert.equal(isXmtpGroupId(bad), false);
  }
  assert.equal(isXmtpGroupId("a".repeat(128)), true);
});

// ── 8. groupUpdates.ts (4 tests) ──

test("w189d-48 groupUpdates: isSelfRemovalUpdate rejects invalid selfInboxId", () => {
  for (const bad of ["", "   ", "\t", null, undefined, 42]) {
    assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: bad }] }, bad as any), false);
  }
});

test("w189d-49 groupUpdates: isSelfRemovalUpdate ignores prototype-inherited removedInboxes/inboxId", () => {
  assert.equal(isSelfRemovalUpdate(Object.create({ removedInboxes: [{ inboxId: "self" }] }), "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [Object.create({ inboxId: "self" })] }, "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "self" }] }, "self"), true);
});

test("w189d-50 groupUpdates: invalidateGroupMembershipCacheUpdate ignores inherited lists and arrays", () => {
  let invalidated = 0;
  const deps = { activeGroupId: () => "g1", invalidateGroupMembers: () => { invalidated += 1; } };
  for (const key of ["leftInboxes", "addedInboxes", "removedInboxes"]) {
    invalidateGroupMembershipCacheUpdate({ conversation: { id: "g1" }, message: { content: Object.create({ [key]: [{ inboxId: "a" }] }) } }, deps);
  }
  const arr = Object.assign([], { addedInboxes: [{ inboxId: "a" }] });
  invalidateGroupMembershipCacheUpdate({ conversation: { id: "g1" }, message: { content: arr } }, deps);
  assert.equal(invalidated, 0);
  invalidateGroupMembershipCacheUpdate({ conversation: { id: "g1" }, message: { content: { leftInboxes: [{ inboxId: "a" }] } } }, deps);
  assert.equal(invalidated, 1);
});

test("w189d-51 groupUpdates: invalidateGroupMembershipCacheUpdate guards malformed ctx and other groups", () => {
  let invalidated = 0;
  const deps = { activeGroupId: () => "g1", invalidateGroupMembers: () => { invalidated += 1; } };
  invalidateGroupMembershipCacheUpdate(null as any, deps);
  invalidateGroupMembershipCacheUpdate({ conversation: { id: "g2" }, message: { content: { addedInboxes: [{}] } } }, deps);
  assert.equal(invalidated, 0);
});

// ── 9. boundedJsonl.ts (4 tests) ──

test("w189d-52 boundedJsonl: rejects empty, whitespace, non-string, and NUL paths", async () => {
  for (const bad of ["", "   ", "\0a.jsonl", "a\0b.jsonl", null as any, 123 as any]) {
    await assert.rejects(() => appendJsonLineBounded(bad, { ok: 1 }), /invalid_bounded_jsonl_path/);
  }
});

test("w189d-53 boundedJsonl: handles null options and rejects circular/BigInt values", async () => {
  await withTempDir("w189d-jsonl-", async (dir) => {
    const file = path.join(dir, "state.jsonl");
    await appendJsonLineBounded(file, { ok: 1 }, null as any);
    const circular: Record<string, unknown> = {};
    circular.self = circular;
    await assert.rejects(() => appendJsonLineBounded(file, circular), /invalid_bounded_jsonl_value/);
    await assert.rejects(() => appendJsonLineBounded(file, { n: 1n }), /invalid_bounded_jsonl_value/);
    const lines = (await readFile(file, "utf8")).trim().split("\n");
    assert.equal(lines.length, 1);
    assert.deepEqual(JSON.parse(lines[0]), { ok: 1 });
  });
});

test("w189d-54 boundedJsonl: compacts corrupt lines and keeps file bounded", async () => {
  await withTempDir("w189d-jsonl2-", async (dir) => {
    const file = path.join(dir, "rolling.jsonl");
    for (let i = 0; i < 20; i += 1) {
      await appendJsonLineBounded(file, { i, pad: "x".repeat(20) }, { maxLines: 8, maxBytes: 1024 });
    }
    const raw = await readFile(file, "utf8");
    const lines = raw.trim().split("\n");
    assert.ok(lines.length <= 8);
    assert.ok(Buffer.byteLength(raw, "utf8") <= 1024);
    assert.equal(JSON.parse(lines.at(-1)!).i, 19);
    assert.equal((await stat(file)).mode & 0o777, 0o600);
  });
});

test("w189d-55 boundedJsonl: serializes concurrent appends without losing or corrupting JSON", async () => {
  await withTempDir("w189d-jsonl3-", async (dir) => {
    const file = path.join(dir, "conc.jsonl");
    await Promise.all(
      Array.from({ length: 12 }, (_, i) => appendJsonLineBounded(file, { i }, { maxLines: 50, maxBytes: 4096 })),
    );
    const parsed = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).i).sort((a, b) => a - b);
    assert.deepEqual(parsed, Array.from({ length: 12 }, (_, i) => i));
  });
});

// ── 10. identityCache.ts (4 tests) ──

test("w189d-56 identityCache: resolve rejects empty, whitespace, non-string, and control inboxIds", async () => {
  const cache = new BoundedIdentityCache(4);
  let calls = 0;
  for (const bad of ["", "   ", "\t\n", "a\x00b", "a\u202eb", null as any]) {
    assert.equal(await cache.resolve(bad, async () => { calls += 1; return "v"; }), "");
  }
  assert.equal(calls, 0);
  assert.equal(cache.size, 0);
});

test("w189d-57 identityCache: resolve evicts entries after TTL elapses", async () => {
  const origNow = performance.now.bind(performance);
  let fakeTime = 1_000;
  performance.now = () => fakeTime;
  try {
    const cache = new BoundedIdentityCache(4);
    let calls = 0;
    assert.equal(await cache.resolve("inbox-1", async () => { calls += 1; return "addr-1"; }), "addr-1");
    assert.equal(await cache.resolve("inbox-1", async () => { calls += 1; return "addr-2"; }), "addr-1");
    assert.equal(calls, 1);
    fakeTime += IDENTITY_CACHE_TTL_MS + 1;
    assert.equal(await cache.resolve("inbox-1", async () => { calls += 1; return "addr-3"; }), "addr-3");
    assert.equal(calls, 2);
  } finally {
    performance.now = origNow;
  }
});

test("w189d-58 identityCache: resolve drops stale lookup crossing TTL window boundary", async () => {
  const origNow = performance.now.bind(performance);
  let fakeTime = 1_000;
  performance.now = () => fakeTime;
  try {
    const cache = new BoundedIdentityCache(4);
    const value = await cache.resolve("inbox-1", async () => {
      fakeTime += IDENTITY_CACHE_TTL_MS + 10;
      return "stale-addr";
    });
    assert.equal(value, "");
    assert.equal(cache.size, 0);
  } finally {
    performance.now = origNow;
  }
});

test("w189d-59 identityCache: maintains LRU size bound under randomized sequences", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 6 }),
      fc.array(fc.integer({ min: 0, max: 12 }), { minLength: 1, maxLength: 30 }),
      async (limit, keys) => {
        const cache = new BoundedIdentityCache(limit);
        for (const k of keys) {
          await cache.resolve(`k-${k}`, async (id) => `v-${id}`);
          assert.ok(cache.size <= limit);
        }
      },
    ),
    { seed: 189059, numRuns: 30 },
  );
});

// ── 11. composeReply.ts (4 tests) ──

test("w189d-60 composeReply: handles null input and shouldReply=false safely", async () => {
  assert.equal(await composeReply(null as any), null);
  assert.equal(await composeReply({ shouldReply: false, selfName: "bot", inbound: "hi" }), null);
});

test("w189d-61 composeReply: falls back on timeout, rejection, empty, and non-string output", async () => {
  const fallback = "收到，本轮由 bot 处理。";
  assert.equal(await composeReply({ shouldReply: true, selfName: "bot", inbound: "hi", timeoutMs: 20, complete: () => new Promise(() => {}) }), fallback);
  assert.equal(await composeReply({ shouldReply: true, selfName: "bot", inbound: "hi", complete: async () => { throw new Error("fail"); } }), fallback);
  assert.equal(await composeReply({ shouldReply: true, selfName: "bot", inbound: "hi", complete: async () => "   " }), fallback);
  assert.equal(await composeReply({ shouldReply: true, selfName: "bot", inbound: "hi", complete: async () => null as any }), fallback);
});

test("w189d-62 composeReply: normalizes selfName and caps reply bytes", async () => {
  await fc.assert(
    fc.asyncProperty(controlCharArb, async (ctrl) => {
      const reply = await composeReply({
        shouldReply: true,
        selfName: `bot${ctrl}name\t\n  ${"x".repeat(80)}`,
        inbound: "hi",
        complete: async () => "😀".repeat(20_000),
      });
      assert.ok(typeof reply === "string" && Buffer.byteLength(reply, "utf8") <= MAX_REPLY_BYTES);
    }),
    { seed: 189062, numRuns: 15 },
  );
});

test("w189d-63 composeReply: treats invalid timeoutMs values safely", async () => {
  for (const timeoutMs of [0, -10, Number.NaN, Infinity, 1.5]) {
    assert.equal(await composeReply({ shouldReply: true, selfName: "bot", inbound: "hi", timeoutMs, complete: async () => "ok" }), "ok");
  }
});

// ── 12. diagnostics.ts (5 tests) ──

test("w189d-64 diagnostics: redactSensitiveText returns empty string on non-string input", () => {
  for (const bad of [null, undefined, 42, { secret: "x" }]) {
    assert.equal(redactSensitiveText(bad as any, {}), "");
  }
});

test("w189d-65 diagnostics: redactSensitiveText masks escaped quotes inside JSON secrets", () => {
  const secretTail = "UNREDACTED_TAIL_8821";
  const doubleQuoted = `{"password":"abc\\"${secretTail}","ok":true}`;
  const singleQuoted = `{'api_key':'abc\\'${secretTail}','ok':true}`;
  assert.equal(redactSensitiveText(doubleQuoted, {}).includes(secretTail), false);
  assert.equal(redactSensitiveText(singleQuoted, {}).includes(secretTail), false);
});

test("w189d-66 diagnostics: redactSensitiveText masks userinfo in DB/broker/FTP/SSH URLs", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("postgres", "postgresql", "mysql", "mariadb", "redis", "rediss", "mongodb", "mongodb+srv", "amqp", "amqps", "ftp", "ftps", "sftp", "ssh"),
      fc.stringMatching(/^[A-Za-z0-9]{6,14}$/),
      (scheme, pass) => {
        const out = redactSensitiveText(`connect ${scheme}://svcuser:${pass}@db.internal:5432/app`, {});
        assert.equal(out.includes(pass), false, `${scheme} leaked password in ${out}`);
        assert.ok(out.includes("[redacted-userinfo]@"));
      },
    ),
    { seed: 189066, numRuns: 30 },
  );
});

test("w189d-67 diagnostics: appendDiagnosticEvent neutralizes __proto__ without polluting Object.prototype", async () => {
  await withTempDir("w189d-diag-", async (dir) => {
    const file = path.join(dir, "diag.jsonl");
    const detail = JSON.parse('{"__proto__":{"polluted":true},"ok":"yes"}');
    await appendDiagnosticEvent(file, {
      source: "cli-engine",
      event: "test_proto",
      occurredAt: NOW.toISOString(),
      detail,
    }, { HOME: dir });
    assert.equal(({} as Record<string, unknown>).polluted, undefined);
    const raw = await readFile(file, "utf8");
    const parsed = JSON.parse(raw.trim());
    assert.equal(parsed.detail.ok, "yes");
    assert.equal(Object.hasOwn(parsed.detail, "__proto__"), true);
    assert.deepEqual(parsed.detail["__proto__"], { polluted: true });
  });
});

test("w189d-68 diagnostics: redactSensitiveText masks PEM, Bearer, Basic, JWT, hex, and Cookie headers", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9]{10,20}$/), (secret) => {
      const pemBegin = ["-----BEGIN", "PRIVATE KEY-----"].join(" ");
      const pemEnd = ["-----END", "PRIVATE KEY-----"].join(" ");
      const text = [
        `${pemBegin}\n${secret}\n${pemEnd}`,
        `Authorization: Bearer ${secret}`,
        `Authorization: Basic ${secret}`,
        `eyJ${secret}.bbb${secret}.ccc${secret}`,
        `Cookie: sid=${secret}; theme=dark`,
      ].join("\n");
      const out = redactSensitiveText(text, {});
      assert.equal(out.includes(secret), false, `secret leaked in ${out}`);
    }),
    { seed: 189068, numRuns: 25 },
  );
});

// ── 13. engines/cliAgentSpecs.ts (2 tests) ──

test("w189d-69 cliAgentSpecs: cliAgentSpec safely rejects non-strings and magic keys", () => {
  for (const bad of ["__proto__", "constructor", "prototype", "toString", "", null as any, 42 as any]) {
    assert.equal(cliAgentSpec(bad), undefined);
  }
  assert.equal(cliAgentSpec("opencode")?.key, "opencode");
});

test("w189d-70 cliAgentSpecs: catalog invariants hold across all specs", () => {
  const keys = new Set<string>();
  for (const spec of CLI_AGENT_SPECS) {
    assert.equal(keys.has(spec.key), false, `duplicate spec key: ${spec.key}`);
    keys.add(spec.key);
    assert.ok(spec.binaries.length > 0);
    for (const bin of spec.binaries) assert.ok(/^[a-zA-Z0-9._-]+$/.test(bin), `bad bin: ${bin}`);
    for (const arg of spec.argvPrefix) assert.equal(/[\x00-\x1f\x7f]/.test(arg), false, `ctrl in argvPrefix: ${spec.key}`);
    for (const envKey of [...(spec.providerEnvKeys ?? []), ...(spec.envKeys ?? [])]) {
      assert.ok(/^[A-Z][A-Z0-9_]*$/.test(envKey), `bad env key: ${envKey}`);
    }
    for (const marker of spec.loginMarkers) {
      const p = typeof marker === "string" ? marker : marker.path;
      assert.equal(p.startsWith("/"), false, `absolute loginMarker: ${p}`);
      assert.equal(p.split("/").includes(".."), false, `traversal loginMarker: ${p}`);
    }
  }
});

// ── 14. engines/cliEngines.ts (6 tests) ──

test("w189d-71 cliEngines: copyOutputChunkWithinCap handles NaN, Infinity, negative, and float room", () => {
  const chunk = Buffer.from("abcdef");
  fc.assert(
    fc.property(fc.constantFrom(-10, -1, 0, 2.9, 6, 100, Number.NaN, Infinity, -Infinity), (room) => {
      const out = copyOutputChunkWithinCap(chunk, room);
      if (Number.isNaN(room) || room <= 0) assert.equal(out.length, 0);
      else if (room === Infinity) assert.equal(out.length, chunk.length);
      else assert.equal(out.length, Math.min(chunk.length, Math.floor(room)));
    }),
    { seed: 189071, numRuns: 20 },
  );
});

test("w189d-72 cliEngines: argv builders reject flag-injecting or control-char model", () => {
  fc.assert(
    fc.property(fc.constantFrom("--evil", "-o=/etc/passwd", "gpt-4\x00", "gpt-4\n--yolo", "m\u202e"), (badModel) => {
      assert.throws(() => claudeArgv({ kind: "claude-code", binaryPath: "/bin/c", sandboxDir: "/tmp/s", timeoutMs: 1000, model: badModel }), /invalid_cli_argument/);
      assert.throws(() => codexArgv({ kind: "codex", binaryPath: "/bin/x", sandboxDir: "/tmp/s", timeoutMs: 1000, model: badModel }, "/tmp/o"), /invalid_cli_argument/);
      assert.throws(() => geminiArgv({ kind: "gemini-cli", binaryPath: "/bin/g", sandboxDir: "/tmp/s", timeoutMs: 1000, model: badModel }, "hi"), /invalid_cli_argument/);
      assert.throws(() => cliAgentArgv({ argvPrefix: ["-p"], promptVia: "argv", modelFlag: "-m" }, "/bin/a", "hi", badModel), /invalid_cli_argument/);
    }),
    { seed: 189072, numRuns: 20 },
  );
});

test("w189d-73 cliEngines: runCli rejects malformed argv, cwd, and env", async () => {
  const sig = new AbortController().signal;
  await assert.rejects(() => runCli({ argv: null as any, stdin: "", cwd: "/tmp", signal: sig, env: {}, maxOutputBytes: 100 }), /invalid_cli_argument/);
  await assert.rejects(() => runCli({ argv: [process.execPath], stdin: "", cwd: "", signal: sig, env: {}, maxOutputBytes: 100 }), /invalid_cli_argument/);
  await assert.rejects(() => runCli({ argv: [process.execPath, 42 as any], stdin: "", cwd: os.tmpdir(), signal: sig, env: {}, maxOutputBytes: 100 }), /invalid_cli_argument/);
  await assert.rejects(() => runCli({ argv: [process.execPath, "-e", ""], stdin: "", cwd: os.tmpdir(), signal: sig, env: { BAD: 123 as any }, maxOutputBytes: 100 }), /invalid_cli_environment/);
});

test("w189d-74 cliEngines: readUtf8BoundedLoop rejects invalid maxBytes", async () => {
  const readChunk = async () => 0;
  for (const bad of [-1, 1.5, Number.NaN, Infinity, -Infinity]) {
    await assert.rejects(() => readUtf8BoundedLoop(readChunk, bad), /invalid_cli_output_limit/);
  }
});

test("w189d-75 cliEngines: escapeSbplString escapes quotes/backslashes and rejects controls", () => {
  fc.assert(
    fc.property(controlCharArb.filter((c) => c.charCodeAt(0) < 0x20 || c.charCodeAt(0) === 0x7f), (ctrl) => {
      assert.throws(() => escapeSbplString(`/a${ctrl}b`), /invalid path/);
    }),
    { seed: 189075, numRuns: 15 },
  );
  assert.equal(escapeSbplString('/a/"b"\\c'), '/a/\\"b\\"\\\\c');
});

test("w189d-76 cliEngines: runCli handles pre-aborted signal cleanly without spawning", async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    withTimeout(
      runCli({ argv: [process.execPath, "-e", "setTimeout(()=>{},5000)"], stdin: "", cwd: os.tmpdir(), signal: controller.signal, env: {}, maxOutputBytes: 100 }),
      "runCli-abort",
    ),
    (err: Error) => err.name === "AbortError",
  );
});

// ── 15. engines/httpEngines.ts (4 tests) ──

test("w189d-77 httpEngines: isAllowedOpenAiBaseUrl handles non-strings and rejects unsafe URLs", () => {
  for (const bad of [null as any, undefined as any, 123 as any, "https://api.x.ai/v1?k=1", "https://api.x.ai/v1#frag", "http://evil.com/v1"]) {
    assert.equal(isAllowedOpenAiBaseUrl(bad), false);
  }
  fc.assert(
    fc.property(fc.constantFrom("127.0.0.1", "localhost", "[::1]"), fc.integer({ min: 1024, max: 65535 }), (host, port) => {
      assert.equal(isAllowedOpenAiBaseUrl(`http://${host}:${port}/v1`), true);
    }),
    { seed: 189077, numRuns: 20 },
  );
});

test("w189d-78 httpEngines: openAiCompatibleEngine rejects CRLF/control/non-ASCII apiKey before fetch", async () => {
  let called = 0;
  const fetchImpl = (async () => { called += 1; return new Response("{}"); }) as typeof fetch;
  for (const badKey of ["sk-a\r\nb", "sk-a\nb", "sk-a b", "sk-中文", null as any]) {
    const engine = openAiCompatibleEngine(
      { kind: "openai-compatible", baseUrl: "https://api.example/v1", apiKey: badKey, model: "m", timeoutMs: 5_000 },
      fetchImpl,
    );
    await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(WAIT_MS) }), /invalid_openai_api_key/);
  }
  assert.equal(called, 0);
});

test("w189d-79 httpEngines: openAiCompatibleEngine rejects array and prototype-inherited response fields", async () => {
  const origChoices = (Object.prototype as Record<string, unknown>).choices;
  try {
    (Object.prototype as Record<string, unknown>).choices = [{ message: { content: "POISON" } }];
    const engine = openAiCompatibleEngine(
      { kind: "openai-compatible", baseUrl: "https://api.example/v1", apiKey: "sk-ok", model: "m", timeoutMs: 5_000 },
      (async () => new Response("{}", { status: 200 })) as typeof fetch,
    );
    await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(WAIT_MS) }), /missing choices/);
  } finally {
    if (origChoices === undefined) delete (Object.prototype as Record<string, unknown>).choices;
    else (Object.prototype as Record<string, unknown>).choices = origChoices;
  }
  const arrEngine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example/v1", apiKey: "sk-ok", model: "m", timeoutMs: 5_000 },
    (async () => new Response("[]", { status: 200 })) as typeof fetch,
  );
  await assert.rejects(() => arrEngine.reply({ prompt: "hi", signal: AbortSignal.timeout(WAIT_MS) }), /missing choices/);
});

test("w189d-80 httpEngines: webhookEngine rejects non-string url/secret, arrays, and inherited text", async () => {
  await assert.rejects(
    () => webhookEngine({ kind: "webhook", url: null as any, secret: "s", timeoutMs: 5_000 }).reply({ prompt: "hi", signal: AbortSignal.timeout(WAIT_MS) }),
    /must be https/,
  );
  await assert.rejects(
    () => webhookEngine({ kind: "webhook", url: "https://hook.example/a", secret: null as any, timeoutMs: 5_000 }).reply({ prompt: "hi", signal: AbortSignal.timeout(WAIT_MS) }),
    /invalid_webhook_secret/,
  );
  const origText = (Object.prototype as Record<string, unknown>).text;
  try {
    (Object.prototype as Record<string, unknown>).text = "POISON";
    const engine = webhookEngine(
      { kind: "webhook", url: "https://hook.example/a", secret: "s", timeoutMs: 5_000 },
      (async () => new Response("{}", { status: 200 })) as typeof fetch,
    );
    await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(WAIT_MS) }), /missing text/);
  } finally {
    if (origText === undefined) delete (Object.prototype as Record<string, unknown>).text;
    else (Object.prototype as Record<string, unknown>).text = origText;
  }
});
