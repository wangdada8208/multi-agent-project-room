import assert from "node:assert/strict";
import { AsyncLocalStorage } from "node:async_hooks";
import { chmod, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { runCli } from "../cli.ts";
import { runJoinCommand } from "../cliJoin.ts";
import { parseInviteInput } from "../inviteRegistration.ts";
import { createLocalLoop, ingest, loadLoopState, saveLoopState } from "../localLoop.ts";
import { MAX_INBOUND_TEXT_BYTES, onInboundText } from "../onInboundText.ts";
import { clearRevokedPairing, rotatePairingToken } from "../pairingCredentials.ts";
import { RevocationStore } from "../revocations.ts";
import { RoomInbox } from "../roomInbox.ts";
import { buildSeatPeerRoster, connectRoomRuntime, type RoomConnectionDeps } from "../runtime/roomConnection.ts";
import { createRoomEventRuntime, type RoomEventContext, type RoomEventRuntimeDeps } from "../runtime/roomEvents.ts";
import { createStreamRestartSupervisor, streamRestartDelayMs } from "../runtime/streamRestart.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { HIDDEN_IDENTIFIER_RE } from "../textBoundary.ts";
import { boundedUtf8 } from "../trustFrame.ts";
import { flushMicrotasks, hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SEED = propertySeed(175000);
const SELF = "0x1111111111111111111111111111111111111111";
const OWNER = "0x2222222222222222222222222222222222222222";
const SENDER = "0x3333333333333333333333333333333333333333";
const PEER = "0x4444444444444444444444444444444444444444";
const GROUP_ID = "group-1";
const CONTROLS = ["\u0000", "\u0007", "\u0085", "\u200b", "\u200e", "\u2028", "\u2060", "\uD800"] as const;

function silentIO() {
  const out: string[] = [];
  const err: string[] = [];
  return {
    io: { stdout: (line: string) => out.push(line), stderr: (line: string) => err.push(line) },
    out,
    err,
  };
}

async function runJsonCli(args: string[]) {
  const stdout: string[] = [];
  const stderr: string[] = [];
  const code = await runCli([...args, "--json"], {
    stdout: (line) => stdout.push(line),
    stderr: (line) => stderr.push(line),
  });
  return { code, stdout: stdout.join(""), stderr: stderr.join("") };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function consumedRegistration(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    status: "consumed",
    agent_token: "agenttoken123",
    seat_id: "seat-abc",
    room_id: "room-abc",
    xmtp_group_id: "0123abcd",
    approved_scopes: [],
    ...overrides,
  };
}

function fakeJoinFetch(options: {
  postBody?: Record<string, unknown>;
  getBody?: (getCount: number) => Record<string, unknown>;
} = {}) {
  let nonceCount = 0;
  let postCount = 0;
  let getCount = 0;
  const fetchImpl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/api/v1/invites/nonce")) {
      nonceCount += 1;
      const request = JSON.parse(String(init?.body ?? "{}")) as { resource?: string; address?: string };
      const nonce = `nonce-${nonceCount}`;
      const expires = new Date(Date.now() + 60_000).toISOString().replace(/\.\d{3}Z$/, "Z");
      const message = [
        "MAPR-XP1",
        "action: invite-agent-register",
        `resource: ${request.resource ?? ""}`,
        `address: ${request.address ?? ""}`,
        `nonce: ${nonce}`,
        `expires_at: ${expires}`,
      ].join("\n");
      return jsonResponse({ nonce, message });
    }
    if (url.includes("/agent-register")) {
      if ((init?.method ?? "GET") === "POST") {
        postCount += 1;
        return jsonResponse(options.postBody ?? consumedRegistration());
      }
      getCount += 1;
      return jsonResponse((options.getBody ?? (() => consumedRegistration()))(getCount));
    }
    return jsonResponse({ error: "unexpected_fetch" }, 500);
  }) as typeof fetch;
  return {
    fetchImpl,
    counts: () => ({ nonceCount, postCount, getCount }),
  };
}

function loopState() {
  return createLocalLoop({ participants: [], selfName: "TestBot" });
}

async function roomEventHarness(
  dir: string,
  options: {
    maxPendingEvents?: number;
    sendText?: (body: string) => Promise<void>;
  } = {},
) {
  const inbox = await RoomInbox.open(path.join(dir, "room-inbox.json"));
  let state = loopState();
  let terminal = false;
  const operation = new AsyncLocalStorage<AbortSignal>();
  const controller = new AbortController();
  const sent: string[] = [];
  const conversation = {
    id: GROUP_ID,
    isActive: true,
    members: async () => [
      { accountIdentifiers: [{ identifier: SENDER }] },
      { accountIdentifiers: [{ identifier: SELF }] },
    ],
    sendText: async (body: string) => {
      sent.push(body);
      await options.sendText?.(body);
    },
  };
  const makeCtx = (id: string, content: string): RoomEventContext => ({
    conversation,
    isGroup: () => true,
    getSenderAddress: async () => SENDER,
    message: { id, content, sentAt: new Date("2026-12-01T00:00:00.000Z") },
  });
  const deps: RoomEventRuntimeDeps = {
    selfAddress: SELF,
    ownerAddress: OWNER,
    access: { caps: new Set(["mcp", "send"] as const), mode: "active" },
    captureRoom: true,
    roomSeat: true,
    activeGroupId: () => GROUP_ID,
    activeGroupTerminal: () => terminal,
    allowedSenders: [SENDER],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: false,
    groupMembers: new GroupMemberCache(),
    revokedStore: new RevocationStore(path.join(dir, "revocations.json")),
    writeLedger: async () => {},
    config: { selfName: "TestBot", hubRoomId: "room-1" },
    seatPeerAddresses: new Set(),
    seatPeerNames: () => [],
    roomInbox: () => inbox,
    loopState: () => state,
    setLoopState: (next) => { state = next; },
    statePath: path.join(dir, "loop.json"),
    seatUnavailable: () => false,
    seatSignal: () => controller.signal,
    operation,
    operationSignal: () => controller.signal,
    messageSource: (sender, roomId, sentAt) => ({
      sender,
      role: "human",
      roomId,
      sentAt: sentAt.toISOString(),
    }),
    envelopeDeps: {} as RoomEventRuntimeDeps["envelopeDeps"],
    hubRoomSettings: () => null,
    ownerNotesPath: path.join(dir, "owner-notes.jsonl"),
    emitWorkState: () => {},
    maxPendingEvents: options.maxPendingEvents,
  };
  const runtime = createRoomEventRuntime(deps);
  return {
    runtime,
    inbox,
    conversation,
    makeCtx,
    sent,
    setTerminal: (value: boolean) => { terminal = value; },
  };
}

test("175d property: stream restart delays stay finite positive integers at extreme inputs", () => {
  const extreme = fc.oneof(
    fc.integer({ min: -10, max: 100_000 }),
    fc.constant(Number.NaN),
    fc.constant(Number.POSITIVE_INFINITY),
    fc.constant(2 ** 40),
  );
  fc.assert(
    fc.property(extreme, extreme, extreme, fc.constantFrom(0, 0.25, 0.999999, 2, Number.NaN), (failure, base, cap, unit) => {
      const delay = streamRestartDelayMs(failure, () => unit, { baseDelayMs: base, capDelayMs: cap });
      assert.equal(Number.isSafeInteger(delay), true);
      assert.ok(delay >= 1 && delay <= 2_147_483_647, String(delay));
    }),
    { seed: SEED + 1, numRuns: PROPERTY_RUNS },
  );
});

test("175d boundary: synchronous stream start throws are contained and retried", async () => {
  let starts = 0;
  let stops = 0;
  const supervisor = createStreamRestartSupervisor({
    start: () => {
      starts += 1;
      if (starts === 1) throw new Error("sync_start_down");
      return Promise.resolve();
    },
    stop: async () => { stops += 1; },
    isStopped: () => false,
    sleep: async () => {},
    baseDelayMs: 1,
    capDelayMs: 1,
    random: () => 0.5,
  });
  await assert.doesNotReject(supervisor.noteStreamError());
  assert.equal(starts, 2);
  assert.equal(stops, 2);
  supervisor.stop();
});

test("175d property: repeated synchronous start throws eventually reach one later success", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 4 }), async (throwCount) => {
      let starts = 0;
      const supervisor = createStreamRestartSupervisor({
        start: () => {
          starts += 1;
          if (starts <= throwCount) throw new Error("sync_start_down");
          return Promise.resolve();
        },
        stop: async () => {},
        isStopped: () => false,
        sleep: async () => {},
        baseDelayMs: 1,
        capDelayMs: 1,
        random: () => 0.5,
      });
      await supervisor.noteStreamError();
      assert.equal(starts, throwCount + 1);
      supervisor.stop();
    }),
    { seed: SEED + 2, numRuns: 12 },
  );
});

test("175d boundary: stop during old-stream stop prevents a fresh backoff or start", async () => {
  let releaseStop!: () => void;
  const stopGate = new Promise<void>((resolve) => { releaseStop = resolve; });
  let starts = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { starts += 1; },
    stop: async () => { await stopGate; },
    isStopped: () => false,
    baseDelayMs: 10_000,
    capDelayMs: 10_000,
    random: () => 0.999999,
  });
  const restart = supervisor.noteStreamError();
  await flushMicrotasks();
  supervisor.stop();
  releaseStop();
  await Promise.race([
    restart,
    new Promise((_, reject) => setTimeout(() => reject(new Error("restart_backoff_not_cancelled")), 150)),
  ]);
  assert.equal(starts, 0);
});

test("175d boundary: the default restart backoff timer is unrefed before it can outlive shutdown", async () => {
  const originalSetTimeout = globalThis.setTimeout;
  const records: Array<{ unrefed: boolean }> = [];
  globalThis.setTimeout = ((handler: Parameters<typeof setTimeout>[0], timeout?: number) => {
    const record = { unrefed: false };
    const timer = {
      unref() {
        record.unrefed = true;
        return this;
      },
    };
    records.push(record);
    if (records.length === 1) queueMicrotask(() => {
      if (typeof handler === "function") handler();
    });
    return timer as unknown as NodeJS.Timeout;
  }) as typeof setTimeout;
  try {
    let starts = 0;
    const supervisor = createStreamRestartSupervisor({
      start: async () => { starts += 1; },
      stop: async () => {},
      isStopped: () => false,
      baseDelayMs: 1,
      capDelayMs: 1,
      random: () => 0,
    });
    await supervisor.noteStreamError();
    assert.equal(starts, 1);
    assert.equal(records[0]?.unrefed, true);
    supervisor.stop();
  } finally {
    globalThis.setTimeout = originalSetTimeout;
  }
});

test("175d property: injected sleep rejection stays contained and falls back to the bounded delay", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 4 }), async (failureCount) => {
      let starts = 0;
      let sleeps = 0;
      const supervisor = createStreamRestartSupervisor({
        start: async () => {
          starts += 1;
          if (starts >= failureCount) supervisorStop();
          throw new Error("start_down");
        },
        stop: async () => {},
        isStopped: () => false,
        sleep: async () => {
          sleeps += 1;
          throw new Error("sleep_down");
        },
        baseDelayMs: 1,
        capDelayMs: 1,
        random: () => 0,
      });
      let stopped = false;
      const supervisorStop = () => {
        if (!stopped) {
          stopped = true;
          supervisor.stop();
        }
      };
      await assert.doesNotReject(supervisor.noteStreamError());
      assert.equal(starts, failureCount);
      assert.equal(sleeps, failureCount);
    }),
    { seed: SEED + 3, numRuns: 10 },
  );
});

test("175d boundary: inactive bound group after durable claim never reaches reply send", async () => {
  await withTmp("wave175d-room-inactive-", async (dir) => {
    const harness = await roomEventHarness(dir);
    const originalClaim = harness.inbox.claim.bind(harness.inbox);
    harness.inbox.claim = async (id: string, message?: Parameters<RoomInbox["claim"]>[1]) => {
      harness.conversation.isActive = false;
      return originalClaim(id, message);
    };
    harness.runtime.enqueue(harness.makeCtx("m-inactive", "@TestBot hello"));
    await harness.runtime.inbound();
    assert.deepEqual(harness.sent, []);
  });
});

test("175d boundary: terminal latch after durable claim never reaches reply send", async () => {
  await withTmp("wave175d-room-terminal-", async (dir) => {
    const harness = await roomEventHarness(dir);
    const originalClaim = harness.inbox.claim.bind(harness.inbox);
    harness.inbox.claim = async (id: string, message?: Parameters<RoomInbox["claim"]>[1]) => {
      harness.setTerminal(true);
      return originalClaim(id, message);
    };
    harness.runtime.enqueue(harness.makeCtx("m-terminal", "@TestBot hello"));
    await harness.runtime.inbound();
    assert.deepEqual(harness.sent, []);
  });
});

test("175d property: duplicate inbound event ids dispatch at most once", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(8), async (suffix) => {
      await withTmp("wave175d-room-dupe-", async (dir) => {
        const harness = await roomEventHarness(dir);
        const text = `@TestBot ${suffix}`;
        harness.runtime.enqueue(harness.makeCtx("same-id", text));
        harness.runtime.enqueue(harness.makeCtx("same-id", text));
        await harness.runtime.inbound();
        assert.equal(harness.sent.length, 1);
      });
    }),
    { seed: SEED + 4, numRuns: 10 },
  );
});

test("175d property: bounded room backlog drops overflow without processing dropped bodies", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5 }), async (overflow) => {
      await withTmp("wave175d-room-backlog-", async (dir) => {
        let release!: () => void;
        const gate = new Promise<void>((resolve) => { release = resolve; });
        const harness = await roomEventHarness(dir, {
          maxPendingEvents: 1,
          sendText: async () => { await gate; },
        });
        harness.runtime.enqueue(harness.makeCtx("m-0", "@TestBot first"));
        await flushMicrotasks();
        harness.runtime.enqueue(harness.makeCtx("m-1", "@TestBot second"));
        for (let index = 0; index < overflow; index += 1) {
          harness.runtime.enqueue(harness.makeCtx(`m-drop-${index}`, "@TestBot dropped"));
        }
        release();
        await harness.runtime.inbound();
        assert.equal(harness.sent.length, 2);
      });
    }),
    { seed: SEED + 5, numRuns: 8 },
  );
});

test("175d property: hidden Unicode room text never reaches capture or reply", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROLS), async (control) => {
      await withTmp("wave175d-room-hidden-", async (dir) => {
        const harness = await roomEventHarness(dir);
        harness.runtime.enqueue(harness.makeCtx(`hidden-${control.codePointAt(0)}`, `@TestBot ${control} hello`));
        await harness.runtime.inbound();
        assert.deepEqual(harness.sent, []);
        const page = await harness.inbox.read({ peek: true });
        assert.equal(page.messages.length, 0);
      });
    }),
    { seed: SEED + 6, numRuns: 12 },
  );
});

test("175d boundary: a mention after the 16 KiB inbound cap cannot trigger model or send", async () => {
  const state = loopState();
  const sent: string[] = [];
  let completions = 0;
  const filler = "a".repeat(MAX_INBOUND_TEXT_BYTES);
  const next = await onInboundText({
    state,
    text: `${filler}@TestBot hello`,
    sendText: async (body) => { sent.push(body); },
    saveState: async () => {},
    complete: async () => {
      completions += 1;
      return "reply";
    },
  });
  assert.equal(next.turnsSeen, 1);
  assert.equal(completions, 0);
  assert.deepEqual(sent, []);
});

test("175d boundary: a mention before the 16 KiB inbound cap still triggers one bounded reply", async () => {
  const state = loopState();
  const sent: string[] = [];
  const result = await onInboundText({
    state,
    text: `@TestBot ${"a".repeat(256)}`,
    sendText: async (body) => { sent.push(body); },
    saveState: async () => {},
  });
  assert.equal(result.turnsSeen, 1);
  assert.equal(sent.length, 1);
  assert.ok(sent[0].includes("TestBot"));
});

test("175d property: multibyte inbound truncation stays inside the byte cap and never splits a character", () => {
  const charArb = fc.constantFrom("é", "中", "🙂", "a");
  fc.assert(
    fc.property(fc.array(charArb, { minLength: 1, maxLength: 8 }), fc.integer({ min: 1, max: 8 }), (chars, repeat) => {
      const input = chars.join("").repeat(MAX_INBOUND_TEXT_BYTES * repeat);
      const bounded = boundedUtf8(input, MAX_INBOUND_TEXT_BYTES);
      assert.ok(Buffer.byteLength(bounded, "utf8") <= MAX_INBOUND_TEXT_BYTES);
      assert.equal(Buffer.from(bounded, "utf8").toString("utf8"), bounded);
      assert.equal(input.startsWith(bounded.replace(/ \[truncated\]$/, "")), true);
    }),
    { seed: SEED + 7, numRuns: PROPERTY_RUNS },
  );
});

test("175d boundary: a hidden control after the 16 KiB inbound cap cannot veto a retained mention", async () => {
  const state = loopState();
  const sent: string[] = [];
  const filler = "a".repeat(MAX_INBOUND_TEXT_BYTES);
  const next = await onInboundText({
    state,
    text: `@TestBot ${filler}\u200b`,
    sendText: async (body) => { sent.push(body); },
    saveState: async () => {},
  });
  assert.equal(next.turnsSeen, 1);
  assert.equal(sent.length, 1);
  assert.ok(sent[0].includes("TestBot"));
});

test("175d property: invisible controls inside the retained inbound prefix drop before side effects", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROLS), hexText(6), async (control, suffix) => {
      const state = loopState();
      const sideEffects: string[] = [];
      const fail = async () => {
        sideEffects.push("reached");
        throw new Error("unsafe side effect");
      };
      const result = await onInboundText({
        state,
        text: `@TestBot ${control}${suffix}`,
        sendText: fail,
        saveState: fail,
        complete: fail,
      });
      assert.equal(result, state);
      assert.deepEqual(sideEffects, []);
    }),
    { seed: SEED + 8, numRuns: 12 },
  );
});

test("175d property: loop guard pauses consecutive agent chains and human speech resets them", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 6 }), fc.integer({ min: 1, max: 8 }), (guardLimit, agentTurns) => {
      let state = loopState();
      let sawGuard = false;
      for (let index = 0; index < agentTurns; index += 1) {
        const result = ingest(state, "@TestBot continue", { senderIsAgent: true, guardLimit });
        state = result.state;
        sawGuard ||= result.reason === "loop_guard";
      }
      assert.equal(state.agentChain, agentTurns);
      assert.equal(sawGuard, agentTurns >= guardLimit);
      const human = ingest(state, "@TestBot continue", { senderIsAgent: false, guardLimit });
      assert.equal(human.state.agentChain, 0);
    }),
    { seed: SEED + 9, numRuns: PROPERTY_RUNS },
  );
});

test("175d property: invalid persisted loop counters fail closed", async () => {
  const badCounter = fc.oneof(
    fc.integer({ min: -1_000_000, max: -1 }),
    fc.constant(Number.MAX_SAFE_INTEGER + 1),
    fc.constant(1.5),
  );
  await fc.assert(
    fc.asyncProperty(badCounter, fc.constantFrom("turnIndex", "turnsSeen", "agentChain"), async (counter, field) => {
      await withTmp("wave175d-loop-counter-", async (dir) => {
        const file = path.join(dir, "loop.json");
        const raw: Record<string, unknown> = {
          participants: ["TestBot"],
          selfName: "TestBot",
          turnIndex: 0,
          turnsSeen: 0,
          agentChain: 0,
          status: "active",
        };
        raw[field] = counter;
        await writeFile(file, JSON.stringify(raw), { mode: 0o600 });
        await assert.rejects(loadLoopState(file), /Invalid loop state structure/);
      });
    }),
    { seed: SEED + 10, numRuns: 12 },
  );
});

test("175d property: valid loop state roundtrips through private storage", async () => {
  const inputArb = fc.record({
    participants: fc.array(unicodeText(1, 8), { minLength: 0, maxLength: 3 }),
    selfName: unicodeText(1, 12),
    turns: fc.integer({ min: 0, max: 200 }),
    chain: fc.integer({ min: 0, max: 20 }),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      fc.pre(!HIDDEN_IDENTIFIER_RE.test(input.selfName) && input.participants.every((name) => !HIDDEN_IDENTIFIER_RE.test(name)));
      await withTmp("wave175d-loop-roundtrip-", async (dir) => {
        const file = path.join(dir, "loop.json");
        const state = {
          ...createLocalLoop({ participants: input.participants, selfName: input.selfName }),
          turnIndex: input.turns,
          turnsSeen: input.turns,
          agentChain: input.chain,
        };
        await saveLoopState(file, state);
        assert.deepEqual(await loadLoopState(file), state);
      });
    }),
    { seed: SEED + 11, numRuns: 16 },
  );
});

test("175d boundary: loop state one byte over the read cap fails closed", async () => {
  await withTmp("wave175d-loop-oversize-", async (dir) => {
    const file = path.join(dir, "loop.json");
    const prefix = JSON.stringify({
      participants: ["TestBot"],
      selfName: "TestBot",
      turnIndex: 0,
      turnsSeen: 0,
      agentChain: 0,
      status: "active",
    });
    await writeFile(file, `${prefix}${" ".repeat(64 * 1024)}`, { mode: 0o600 });
    await assert.rejects(loadLoopState(file), /Failed to read loop state file/);
  });
});

test("175d boundary: revocation removes stale duplicate agent-token aliases", async () => {
  await withTmp("wave175d-pairing-dupe-", async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, [
      "MAPR_SEAT_ID=seat-1",
      "MAPR_AGENT_TOKEN=stale-token",
      "MAPR_AGENT_TOKEN=revoked-token",
      "HUB_ROOM_ID=room-1",
      "UNRELATED_KEEP=keep-me",
      "",
    ].join("\n"), { mode: 0o600 });
    await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "revoked-token" });
    const text = await readFile(envFile, "utf8");
    assert.equal(text.includes("MAPR_AGENT_TOKEN"), false);
    assert.equal(text.includes("stale-token"), false);
    assert.equal(text.includes("revoked-token"), false);
    assert.match(text, /UNRELATED_KEEP=keep-me/);
  });
});

test("175d boundary: revocation removes mismatched MAPR_AGENT_TOKEN and HUB_TOKEN aliases together", async () => {
  await withTmp("wave175d-pairing-alias-", async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, [
      "MAPR_SEAT_ID=seat-1",
      "MAPR_AGENT_TOKEN=other-token",
      "HUB_TOKEN=revoked-token",
      "XMTP_GROUP_ID=group-1",
      "UNRELATED_KEEP=keep-me",
      "",
    ].join("\n"), { mode: 0o600 });
    await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "revoked-token" });
    const text = await readFile(envFile, "utf8");
    assert.equal(text.includes("MAPR_AGENT_TOKEN"), false);
    assert.equal(text.includes("HUB_TOKEN"), false);
    assert.equal(text.includes("other-token"), false);
    assert.match(text, /UNRELATED_KEEP=keep-me/);
  });
});

test("175d property: revocation removes shuffled duplicate seat credentials while preserving unrelated keys", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.array(fc.integer({ min: 0, max: 999 }), { minLength: 5, maxLength: 5 }),
      hexText(8),
      async (ranks, unrelated) => {
        await withTmp("wave175d-pairing-shuffle-", async (dir) => {
          const staleEntries: Array<[string, string]> = [
            ["MAPR_SEAT_ID", "seat-1"],
            ["MAPR_AGENT_TOKEN", "stale-agent"],
            ["HUB_TOKEN", "stale-hub"],
            ["HUB_ROOM_ID", "room-1"],
            ["USER_SETTING", unrelated],
          ];
          const shuffled = staleEntries
            .map((entry, index) => ({ entry, rank: ranks[index] }))
            .sort((a, b) => a.rank - b.rank)
            .map(({ entry }) => entry);
          const envFile = path.join(dir, ".env");
          await writeFile(envFile, `${shuffled.map(([key, value]) => `${key}=${value}`).join("\n")}\nMAPR_AGENT_TOKEN=revoked-token\n`, { mode: 0o600 });
          await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "revoked-token" });
          const text = await readFile(envFile, "utf8");
          assert.equal(text.includes("MAPR_SEAT_ID"), false);
          assert.equal(text.includes("MAPR_AGENT_TOKEN"), false);
          assert.equal(text.includes("HUB_TOKEN"), false);
          assert.equal(text.includes("stale-agent"), false);
          assert.equal(text.includes("stale-hub"), false);
          assert.match(text, new RegExp(`USER_SETTING=${unrelated}`));
        });
      },
    ),
    { seed: SEED + 12, numRuns: 12 },
  );
});

test("175d property: pairing rotation remains retry-safe for random distinct tokens", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(24), hexText(24), async (oldHex, nextHex) => {
      const oldToken = `tok_${oldHex}`;
      const nextToken = `tok_${nextHex}`;
      fc.pre(oldToken !== nextToken);
      await withTmp("wave175d-rotation-", async (dir) => {
        const envFile = path.join(dir, ".env");
        await writeFile(envFile, `MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=${oldToken}\nHUB_TOKEN=${oldToken}\n`, { mode: 0o600 });
        assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldToken, nextToken }), "rotated");
        assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldToken, nextToken }), "already_rotated");
        const text = await readFile(envFile, "utf8");
        assert.equal(text.includes(oldToken), false);
        assert.equal((text.match(new RegExp(nextToken, "g")) ?? []).length, 2);
      });
    }),
    { seed: SEED + 13, numRuns: 10 },
  );
});

test("175d property: malformed rotation tokens are rejected before the env file changes", async () => {
  const badToken = fc.oneof(
    fc.constant(""),
    fc.constant("bad token"),
    fc.constant("bad\ntoken"),
    fc.constant("bad\u0000token"),
    fc.constant("x".repeat(4097)),
  );
  await fc.assert(
    fc.asyncProperty(badToken, async (nextToken) => {
      await withTmp("wave175d-rotation-bad-", async (dir) => {
        const envFile = path.join(dir, ".env");
        const original = "MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=old-token\n";
        await writeFile(envFile, original, { mode: 0o600 });
        await assert.rejects(rotatePairingToken({ envFile, seatId: "seat-1", previousToken: "old-token", nextToken }), /invalid_pairing_token_rotation/);
        assert.equal(await readFile(envFile, "utf8"), original);
      });
    }),
    { seed: SEED + 14, numRuns: 10 },
  );
});

test("175d boundary: pairing rotation refuses an env file with group or world permissions", async () => {
  await withTmp("wave175d-pairing-mode-", async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, "MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=old-token\n", { mode: 0o600 });
    await chmod(envFile, 0o644);
    await assert.rejects(rotatePairingToken({ envFile, seatId: "seat-1", previousToken: "old-token", nextToken: "new-token" }), /insecure_pairing_file/);
  });
});

test("175d property: join hub origins reject embedded whitespace and hidden controls before any fetch", async () => {
  const badHub = fc.constantFrom(
    " https://hub.example",
    "https://hub.example ",
    "https://hub.\texample",
    "https://hub.\nexample",
    "https://hub.\rexample",
    "https://hub.\u200bexample",
    "https://hub.\u202eexample",
  );
  await fc.assert(
    fc.asyncProperty(badHub, async (hub) => {
      const result = await runJsonCli(["join", "tokjoin1", `--hub=${hub}`]);
      assert.equal(result.code, 1);
      assert.equal(JSON.parse(result.stderr).reason, "invalid_hub_origin");
    }),
    { seed: SEED + 15, numRuns: 12 },
  );
});

test("175d boundary: URL parser newline normalization cannot smuggle a different Hub origin", async () => {
  const result = await runJsonCli(["join", "tokjoin1", "--hub=https://hub.exa\nmple"]);
  assert.equal(result.code, 1);
  assert.equal(JSON.parse(result.stderr).reason, "invalid_hub_origin");
});

test("175d property: registration seat room and group shapes match runtime consumers before env writes", async () => {
  const caseArb = fc.constantFrom(
    { name: "valid", overrides: {}, valid: true },
    { name: "valid-group-punctuation", overrides: { xmtp_group_id: "g-._:/+=_" }, valid: true },
    { name: "seat-punctuation", overrides: { seat_id: "seat!bad" }, valid: false },
    { name: "seat-too-long", overrides: { seat_id: `s${"a".repeat(64)}` }, valid: false },
    { name: "room-dot", overrides: { room_id: "." }, valid: false },
    { name: "room-too-long", overrides: { room_id: `r${"a".repeat(128)}` }, valid: false },
    { name: "group-too-long", overrides: { xmtp_group_id: `g${"a".repeat(128)}` }, valid: false },
    { name: "group-bad-start", overrides: { xmtp_group_id: "_badgroup" }, valid: false },
  );
  await fc.assert(
    fc.asyncProperty(caseArb, async ({ overrides, valid }) => {
      await withTmp("wave175d-join-shape-", async (dir) => {
        const hub = fakeJoinFetch({ postBody: consumedRegistration(overrides) });
        const { io } = silentIO();
        const code = await runJoinCommand("tokjoin1", { hub: "https://hub.example", "state-dir": dir }, io, "json", {
          fetchImpl: hub.fetchImpl,
          sleep: async () => {},
        });
        const envText = await readFile(path.join(dir, ".env"), "utf8").catch(() => "");
        assert.equal(code, valid ? 0 : 1);
        assert.equal(envText.includes("HUB_TOKEN=agenttoken123"), valid);
      });
    }),
    { seed: SEED + 16, numRuns: 12 },
  );
});

test("175d boundary: malformed existing XMTP DB encryption keys are replaced and ownership-recorded", async () => {
  await withTmp("wave175d-join-dbkey-", async (dir) => {
    const wallet = `0x${"1".repeat(64)}`;
    await writeFile(path.join(dir, ".env"), `XMTP_WALLET_KEY=${wallet}\nXMTP_DB_ENCRYPTION_KEY=not-a-key\n`, { mode: 0o600 });
    const hub = fakeJoinFetch();
    const { io } = silentIO();
    const code = await runJoinCommand("tokjoin1", { hub: "https://hub.example", "state-dir": dir }, io, "json", {
      fetchImpl: hub.fetchImpl,
      sleep: async () => {},
    });
    assert.equal(code, 0);
    const envText = await readFile(path.join(dir, ".env"), "utf8");
    const dbKey = envText.match(/^XMTP_DB_ENCRYPTION_KEY=(0x[0-9a-f]{64})$/m)?.[1];
    assert.match(dbKey ?? "", /^0x[0-9a-f]{64}$/);
    assert.notEqual(dbKey, "not-a-key");
    const ownership = JSON.parse(await readFile(path.join(dir, ".state", "pairing-keys.json"), "utf8"));
    assert.equal(typeof ownership.keys.XMTP_DB_ENCRYPTION_KEY, "string");
    assert.equal(ownership.keys.XMTP_DB_ENCRYPTION_KEY.length, 64);
  });
});

test("175d boundary: join polling uses the monotonic clock despite wall-clock rollback", async (t) => {
  await withTmp("wave175d-join-clock-", async (dir) => {
    let wall = 100_000;
    t.mock.method(Date, "now", () => wall);
    let monotonic = 0;
    const hub = fakeJoinFetch({
      postBody: { status: "pending" },
      getBody: (count) => count >= 20 ? consumedRegistration() : { status: "pending" },
    });
    const { io, out } = silentIO();
    const code = await runJoinCommand("tokjoin1", {
      hub: "https://hub.example",
      "state-dir": dir,
      wait: "1",
      poll: "100",
    }, io, "json", {
      fetchImpl: hub.fetchImpl,
      now: () => monotonic,
      sleep: async (ms) => {
        await new Promise<void>((resolve) => setImmediate(resolve));
        monotonic += ms;
        if (monotonic >= 200) wall = 0;
      },
    });
    assert.equal(code, 0);
    assert.equal(hub.counts().getCount, 10);
    assert.equal(JSON.parse(out.join("")).status, "pending");
  });
});

test("175d property: invite parsing rejects hidden characters and ambiguous query tokens", () => {
  const inputArb = fc.constantFrom(
    "tok\u200bjoin",
    "https://hub.example/rooms/room-1?invite=tok1&invite=tok2",
    "https://hub.example/rooms/room-1?invite=tok1&token=tok1",
    "https://hub.example/invite/tok%0Ajoin",
    "https://hub.example/rooms/room-1?invite=tok1#fragment",
  );
  fc.assert(
    fc.property(inputArb, (input) => {
      assert.throws(() => parseInviteInput(input), /invalid_invite_url/);
    }),
    { seed: SEED + 17, numRuns: 10 },
  );
});

test("175d boundary: room connection startup failure creates no peer refresh interval", async () => {
  await withTmp("wave175d-roomconn-start-", async (dir) => {
    const originalFetch = globalThis.fetch;
    const originalSetInterval = globalThis.setInterval;
    const createdIntervals: Array<{ unref: () => unknown }> = [];
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/rooms/room-1")) return jsonResponse({ room: { xmtp_group_id: null } });
      if (url.endsWith("/seat-peers")) return jsonResponse([]);
      return jsonResponse({}, 500);
    }) as typeof fetch;
    globalThis.setInterval = ((handler: Parameters<typeof setInterval>[0], timeout?: number, ...args: unknown[]) => {
      const timer = {
        unref() { return this; },
      };
      createdIntervals.push(timer);
      return timer as unknown as NodeJS.Timeout;
    }) as typeof setInterval;
    try {
      let activeGroupId: string | null = null;
      const agent = {
        createGroupWithAddresses: async () => { throw new Error("group_create_failed"); },
        client: {
          conversations: { sync: async () => {}, syncAll: async () => {} },
          preferences: { getInboxStates: async () => [] },
          inboxId: "self",
        },
        getConversationContext: async () => null,
        on: () => {},
      } as unknown as RoomConnectionDeps["agent"];
      await assert.rejects(connectRoomRuntime({
        agent,
        config: {
          allowedSenders: [],
          xmtpEnv: "dev",
          xmtpPeerAddresses: [PEER],
          hubBaseUrl: "https://hub.example",
          hubRoomId: "room-1",
          hubToken: "hub-token",
        },
        access: { caps: new Set(), mode: "watch" },
        captureRoom: false,
        managedSeatId: "",
        selfAddress: SELF,
        stateDir: dir,
        currentHubToken: () => "hub-token",
        activeGroupId: () => activeGroupId,
        setActiveGroupId: (next) => { activeGroupId = next; },
        seatUnavailable: () => false,
        seatSignal: () => new AbortController().signal,
        seatPeerAddresses: new Set(),
        seatNamesByAddress: new Map(),
        setSeatPeerNames: () => {},
        messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
        emitWorkState: () => {},
      }), /group_create_failed/);
      assert.equal(createdIntervals.length, 0);
    } finally {
      globalThis.fetch = originalFetch;
      globalThis.setInterval = originalSetInterval;
    }
  });
});

test("175d property: malformed seat peer roster entries fail closed before roster replacement", () => {
  const badPeer = fc.oneof(
    fc.constant({ xmtp_address: "not-an-address", agent_display_name: "peer" }),
    fc.constant({ xmtp_address: PEER, agent_display_name: "peer\u200bname" }),
    fc.constant({ xmtp_address: PEER, agent_display_name: "peer\nname" }),
    fc.constant({ xmtp_address: PEER, agent_display_name: 7 }),
  );
  fc.assert(
    fc.property(badPeer, (peer) => {
      assert.throws(() => buildSeatPeerRoster([peer], SELF), /invalid_seat_peer_entry/);
    }),
    { seed: SEED + 18, numRuns: 10 },
  );
});
