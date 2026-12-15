import assert from "node:assert/strict";
import { once } from "node:events";
import { mkdtemp, rm } from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import test, { type TestContext } from "node:test";
import fc from "fast-check";
import { checkCloudSeat } from "../helper/cloudSeat.ts";
import { createHelperServer, guardHelperRequest, handleCreateSeat, HelperHttpError, type HelperServerDeps } from "../helper/server.ts";
import { createSeatStore } from "../helper/seats.ts";
import { deriveTrayState } from "../helper/trayState.ts";
import type { SeatRecord } from "../helper/types.ts";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import { checkLocalRequest } from "../localGuard.ts";
import { createLocalLoop, loadLoopState, saveLoopState } from "../localLoop.ts";
import { onInboundText } from "../onInboundText.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { PointerBeaconReducer } from "../pointerBeacon.ts";
import { admitConversation } from "../roomIngress.ts";
import { structuredErrorInfo } from "../structuredError.ts";

const settings = { seed: 169_004, numRuns: 20 };
const hidden = fc.constantFrom("\u00ad", "\u034f", "\u200b", "\u2060", "\u202e", "\u2028", "\uFEFF");
const target = { seatId: "seat-1", roomId: "room-1" };
const credentials = () => ({ hubOrigin: "https://hub.example", helperToken: "helper-token" });
const state = createLocalLoop({ selfName: "Alice", participants: ["Alice"] });
const sender = "0x" + "a".repeat(40);

async function tempDir(t: TestContext): Promise<string> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave169d-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  return dir;
}

async function helperDeps(t: TestContext): Promise<HelperServerDeps> {
  return {
    version: "test",
    config: () => null,
    pair: async () => { throw new Error("unexpected pair"); },
    agents: async () => [{ key: "alice", kind: "codex", displayName: "Alice", source: "detected", loginState: "unknown" }],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants: async () => [],
    hub: () => { throw new Error("unexpected Hub access"); },
    store: createSeatStore(await tempDir(t)),
    supervisor: { start: async () => {}, stop: async () => {}, stopAll: async () => {}, views: async () => [] },
  };
}

async function localServer(t: TestContext): Promise<number> {
  const deps = await helperDeps(t);
  deps.addManualAgent = async () => ({ key: "alice", kind: "codex", displayName: "Alice", source: "detected", loginState: "unknown" });
  deps.testAgent = async () => ({ ok: true, latencyMs: 0, detail: "ready" });
  const server = createHelperServer(deps);
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => new Promise<void>((resolve, reject) => server.close((err) => err ? reject(err) : resolve())));
  return (server.address() as AddressInfo).port;
}

function post(port: number, pathname: string, bytes: string | Buffer, origin?: string): Promise<{ status: number; reason?: string }> {
  return new Promise((resolve, reject) => {
    const req = http.request({
      hostname: "127.0.0.1", port, method: "POST", path: pathname, agent: false,
      headers: {
        "Content-Length": Buffer.byteLength(bytes), "X-MAPR-Owner": "1",
        ...(origin === undefined ? {} : { Origin: origin }),
      },
    }, (res) => {
      let body = "";
      res.setEncoding("utf8").on("data", (chunk) => { body += chunk; });
      res.on("error", reject);
      res.on("end", () => {
        try { resolve({ status: res.statusCode ?? 0, reason: JSON.parse(body).reason }); }
        catch (error) { reject(error); }
      });
    });
    req.on("error", reject);
    req.end(bytes);
  });
}

test("helper JSON rejects nested non-finite numbers", async (t) => {
  const port = await localServer(t);
  await fc.assert(fc.asyncProperty(fc.integer({ min: 309, max: 999 }), fc.boolean(), async (exp, negative) => {
    const body = `{"nested":[{"number":${negative ? "-" : ""}1e${exp}}]}`;
    assert.deepEqual(await post(port, "/api/agents/manual", body), { status: 400, reason: "bad_json" });
  }), settings);
});

test("helper JSON requires an object", async (t) => {
  const port = await localServer(t);
  await fc.assert(fc.asyncProperty(fc.constantFrom("null", "true", "23", "[]", '"agent"'), async (body) => {
    assert.equal((await post(port, "/api/agents/manual", body)).status, 400);
  }), settings);
});

test("helper HTTP caps UTF-8 bytes and rejects malformed UTF-8", async (t) => {
  const port = await localServer(t);
  await fc.assert(fc.asyncProperty(fc.constantFrom("中", "😀", "é"), fc.integer({ min: 1, max: 12 }), async (char, extra) => {
    const body = JSON.stringify({ text: char.repeat(Math.floor(16384 / Buffer.byteLength(char)) + extra) });
    assert.deepEqual(await post(port, "/api/agents/manual", body), { status: 413, reason: "body_too_large" });
    const malformed = Buffer.concat([Buffer.from('{"text":"'), Buffer.from([0xc0, 0xaf]), Buffer.from('"}')]);
    assert.deepEqual(await post(port, "/api/agents/manual", malformed), { status: 400, reason: "bad_json" });
  }), settings);
});

test("helper refuses foreign origins before parsing seat bodies", async (t) => {
  const port = await localServer(t);
  await fc.assert(fc.asyncProperty(fc.integer(), async (n) => {
    const result = await post(port, "/api/seats", `{${n}`, "https://foreign.example");
    assert.deepEqual(result, { status: 403, reason: "forbidden" });
  }), settings);
});

test("helper refuses hidden characters in decoded route identifiers", async (t) => {
  const port = await localServer(t);
  await fc.assert(fc.asyncProperty(hidden, async (control) => {
    const result = await post(port, `/api/agents/${encodeURIComponent(`ali${control}ce`)}/test`, "");
    assert.deepEqual(result, { status: 400, reason: "bad_uri_segment" });
  }), settings);
});

test("local guards accept only serialized HTTP origins", () => {
  fc.assert(fc.property(fc.integer({ min: 1024, max: 65535 }), fc.constantFrom("", "/", "/.", "?", "#", "/a/..", "\\"), (port, suffix) => {
    const host = `127.0.0.1:${port}`;
    const input = { method: "POST", host, origin: `http://${host}${suffix}`, ownerHeader: "1" };
    assert.equal(checkLocalRequest(input), suffix === "");
    assert.equal(guardHelperRequest({ ...input, hubOrigin: null, requestClass: "owner-write" }).ok, suffix === "");
  }), settings);
});

test("local console refuses an empty Origin header", () => {
  fc.assert(fc.property(fc.integer({ min: 1024, max: 65535 }), (port) => {
    const input = { method: "POST", host: `127.0.0.1:${port}`, ownerHeader: "1" };
    assert.equal(checkLocalRequest(input), true);
    assert.equal(checkLocalRequest({ ...input, origin: "" }), false);
  }), settings);
});

test("seat creation rejects hidden fields before Hub access or trimming", async (t) => {
  const deps = await helperDeps(t);
  await fc.assert(fc.asyncProperty(fc.constantFrom("agent_key", "room_id", "ticket"), hidden, async (field, control) => {
    const body = { via: field === "ticket" ? "ticket" : "local", agent_key: "alice", room_id: "room-1", ticket: "ticket" };
    body[field] = body[field] + control;
    await assert.rejects(handleCreateSeat(deps, body), (err: unknown) =>
      err instanceof HelperHttpError && err.status === 400 && err.message === `invalid_${field}`);
  }), settings);
});

test("seat records reject invisible characters in routing identifiers", async (t) => {
  const store = createSeatStore(await tempDir(t));
  const record: SeatRecord = {
    seatId: "seat-1", roomId: "room", agentKey: "alice", roomName: "Room", agentUsername: "Alice",
    xmtpWalletKey: "0x" + "1".repeat(64), xmtpDbEncryptionKey: "0x" + "2".repeat(64),
    xmtpAddress: sender, xmtpGroupId: "group", allowedSenders: [], agentToken: "agent-token",
    consolePort: 8791, createdAt: "2026-01-01T00:00:00Z",
  };
  await store.save(record);
  assert.deepEqual(await store.get(record.seatId), record);
  await fc.assert(fc.asyncProperty(fc.constantFrom("agentKey", "roomId", "xmtpGroupId"), hidden, async (field, control) => {
    await assert.rejects(store.save({ ...record, [field]: record[field] + control }), /invalid|malformed/i);
    assert.deepEqual(await store.get(record.seatId), record);
  }), settings);
});

test("inbound controls cannot cause a reply or advance local state", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("\0", "\u202e", "\u200b", "\u2028", "\uD800"), async (control) => {
    const fail = async () => assert.fail("unsafe content reached a side effect");
    const result = await onInboundText({ state, text: `@Alice ${control} hello`, sendText: fail, saveState: fail, complete: fail });
    assert.equal(result, state);
  }), settings);
});

test("persisted loop names fail closed on hidden characters", async (t) => {
  const file = path.join(await tempDir(t), "loop.json");
  await fc.assert(fc.asyncProperty(hidden, fc.boolean(), async (control, self) => {
    const invalid = self ? { selfName: `Alice${control}` } : { participants: [`Alice${control}`] };
    await saveLoopState(file, { ...state, ...invalid });
    await assert.rejects(loadLoopState(file), /Invalid loop state structure/);
  }), settings);
});

test("room ingress rejects hidden bound group IDs and keeps seat revocation first", () => {
  fc.assert(fc.property(hidden, fc.boolean(), (control, seatAvailable) => {
    const group = `group-${control}1`;
    assert.deepEqual(admitConversation({
      seatAvailable, roomSeat: true, activeGroupId: group, conversationId: group,
      conversationActive: true, isGroup: true, dmHandoffEnabled: false,
    }), { kind: "drop", reason: seatAvailable ? "unbound_conversation" : "seat_unavailable" });
  }), settings);
});

test("pointer reducer refuses sequences above the wire bound without poisoning sender state", () => {
  fc.assert(fc.property(fc.integer({ min: 2 ** 31, max: Number.MAX_SAFE_INTEGER }), (seq) => {
    const reducer = new PointerBeaconReducer();
    const beacon = { kind: "room_pin", message_id: "message-1", conv_seq: seq } as const;
    assert.equal(reducer.apply({ sender, beacon }), "invalid");
    assert.equal(reducer.apply({ sender, beacon: { ...beacon, conv_seq: 1 } }), "applied");
  }), settings);
});

test("outbox backoff ignores wall clock changes", (t) => {
  const clock = t.mock.method(Date, "now", () => 10_000);
  fc.assert(fc.property(fc.integer({ min: 100_000, max: 1_000_000_000 }), (jump) => {
    clock.mock.mockImplementation(() => 10_000);
    const retry = new OutboxRetryPolicy({ random: () => 0, baseDelayMs: 20_000 });
    retry.failure();
    clock.mock.mockImplementation(() => 10_000 + jump);
    assert.equal(retry.canRun(), false);
  }), settings);
});

test("structured errors emit only safe integral exit codes", () => {
  fc.assert(fc.property(fc.constantFrom(NaN, Infinity, -Infinity, Number.MAX_SAFE_INTEGER + 1, 1.25), (exitCode) => {
    const info = structuredErrorInfo("member_exited", { exitCode });
    assert.equal(info.exitCode, null);
    assert.equal(structuredErrorInfo("member_exited", { exitCode: 1 }).exitCode, 1);
  }), settings);
});

test("tray badges saturate at a safe integer", () => {
  fc.assert(fc.property(fc.double({ min: Number.MAX_SAFE_INTEGER + 1, max: Number.MAX_VALUE, noNaN: true }), (pendingDecisions) => {
    assert.deepEqual(deriveTrayState({ pendingDecisions, seatHeartbeatAgeSeconds: 0, paused: false, anyWorking: false }),
      { state: "needs_you", badgeCount: Number.MAX_SAFE_INTEGER });
  }), settings);
});

test("cloud seat removal survives malformed optional timestamps without renewing a token", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("paused_at", "removed_at"), fc.string(), async (key, value) => {
    let calls = 0;
    const fetchImpl: typeof fetch = async () => {
      calls++;
      return Response.json({ seat_id: target.seatId, group_status: "removed", [key]: `invalid-${value}` });
    };
    const result = await checkCloudSeat({ ...credentials(), ...target, agentToken: "agent-token", renewToken: true, fetchImpl });
    assert.equal(result.state, "removed");
    assert.equal(result.confirmedRemoval, true);
    assert.equal(calls, 1);
  }), settings);
});

for (const kind of ["work-state", "workstream"] as const) {
  function startReporter(options: Parameters<typeof createWorkStateReporter>[0]) {
    if (kind === "work-state") {
      const reporter = createWorkStateReporter(options);
      return { ...reporter, report: (dest = target, working = true) => reporter.report(dest, working ? "working" : "idle") };
    }
    const reporter = createWorkstreamHeartbeatReporter(options);
    return {
      ...reporter,
      report: (dest = target, working = true) => reporter.report(dest, { kind: working ? "instruction_received" : "idle" }),
    };
  }

  test(`${kind} clamps retry delays before handing them to a timer`, async () => {
    await fc.assert(fc.asyncProperty(fc.integer({ min: 2 ** 31, max: Number.MAX_SAFE_INTEGER }), async (delay) => {
      const timers: number[] = [];
      const reporter = startReporter({
        credentials,
        fetchImpl: async () => new Response(null, { status: 429 }),
        retryBaseMs: delay,
        retryMaxMs: delay,
        scheduleTimer: (_, ms) => { timers.push(ms); return () => {}; },
      });
      try {
        await reporter.report();
        assert.deepEqual(timers, [2 ** 31 - 1]);
      } finally {
        reporter.stop();
      }
    }), settings);
  });

  test(`${kind} bounds debounce, refresh and request timeout`, async () => {
    await fc.assert(fc.asyncProperty(fc.integer({ min: 2 ** 32, max: Number.MAX_SAFE_INTEGER }), async (delay) => {
      const timers: number[] = [];
      let sent = 0;
      const reporter = startReporter({
        credentials,
        monotonicNow: () => 0,
        fetchImpl: async () => { sent++; return new Response(null, { status: 204 }); },
        debounceMs: delay,
        refreshMs: delay,
        timeoutMs: delay,
        scheduleTimer: (_, ms) => { timers.push(ms); return () => {}; },
      });
      try {
        await reporter.report();
        assert.equal(sent, 1);
        const idle = reporter.report(target, false);
        await new Promise<void>((resolve) => setImmediate(resolve));
        assert.deepEqual(timers, [2 ** 31 - 1, 2 ** 31 - 1]);
        reporter.stop();
        await idle;
      } finally {
        reporter.stop();
      }
    }), settings);
  });

  test(`${kind} bounds target queues and reuses space after forget`, async () => {
    await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 12 }), async (extra) => {
      let sent = 0;
      const reporter = startReporter({
        credentials,
        fetchImpl: async () => { sent++; return new Response(null, { status: 204 }); },
        scheduleTimer: () => () => {},
      });
      const targets = Array.from({ length: 1024 + extra }, (_, index) => ({ ...target, seatId: `seat-${index}` }));
      try {
        await Promise.all(targets.map((dest) => reporter.report(dest)));
        assert.equal(sent, 1024);
        reporter.forget?.(targets[0]);
        await reporter.report(targets.at(-1));
        assert.equal(sent, 1025);
      } finally {
        reporter.stop();
      }
    }), { ...settings, numRuns: 4 });
  });
}

test("workstream releases callers and recovers after credentials throw", async () => {
  await fc.assert(fc.asyncProperty(fc.string(), async (message) => {
    let calls = 0;
    const reporter = createWorkstreamHeartbeatReporter({
      credentials: () => {
        if (calls++ === 0) throw new Error(message);
        return credentials();
      },
      fetchImpl: async () => new Response(null, { status: 204 }),
      debounceMs: 0,
      scheduleTimer: () => () => {},
    });
    try {
      let settled = false;
      void reporter.report(target, { kind: "instruction_received" }).then(() => { settled = true; });
      await new Promise<void>((resolve) => setImmediate(resolve));
      assert.equal(settled, true, "failed credential lookup must settle its caller");
      await reporter.report(target, { kind: "assistant_finished" });
      assert.equal(calls, 2);
    } finally {
      reporter.stop();
    }
  }), settings);
});
