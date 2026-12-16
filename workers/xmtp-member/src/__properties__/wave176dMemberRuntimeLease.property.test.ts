import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import os from "node:os";
import path from "node:path";
import { setImmediate, setTimeout } from "node:timers/promises";
import test from "node:test";
import { Agent } from "@xmtp/agent-sdk";
import { Client } from "@xmtp/node-sdk";
import fc from "fast-check";
import { memberAccess } from "../capabilities.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { createSeatLease as createCloudLease, SEAT_LEASE_MS } from "../helper/hubClient.ts";
import { createLocalLoop, ingest, loadLoopState, saveLoopState } from "../localLoop.ts";
import { bindGroupToHub, loadConfigFromEnv } from "../runtime/config.ts";
import { createConsentRuntime } from "../runtime/consentRuntime.ts";
import { createSeatLease } from "../runtime/lease.ts";
import { createConsentLifecycleReconciler, createMaintenanceTimer } from "../runtime/maintenance.ts";
import { createMemberShutdown, type MemberShutdownDeps } from "../runtime/process.ts";
import { startMember } from "../runtime/startMember.ts";

const runs = (seed: number, numRuns = 8) => ({ seed: 176_400 + seed, numRuns });
const name = fc.stringMatching(/^[a-z][a-z0-9]{0,10}$/);
const hidden = fc.constantFrom("\u034f", "\u200b", "\ufeff", "\u2028");
const url = "https://hub.example";
const address = "0x1111111111111111111111111111111111111111";
const signer = "0x7e5f4552091a69125d5dfcb7b8c2659029395bdf";
const privateKey = "0x0000000000000000000000000000000000000000000000000000000000000001";
const maxCounter = Number.MAX_SAFE_INTEGER;

async function inTemp(run: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-wave176d-"));
  try { await run(dir); }
  finally { await rm(dir, { recursive: true, force: true }); }
}

const invalidModelUrls: Array<[string, (label: string) => string]> = [
  ["public cleartext", (label) => "http://" + label + ".example/model"],
  ["userinfo", (label) => "https://" + label + "@example.com/model"],
  ["missing authority", (label) => "https:/" + label + ".example/model"],
  ["backslash", (label) => "https://example.com\\" + label],
  ["embedded whitespace", (label) => "https://example.com/model " + label],
  ["oversize", (label) => "https://example.com/" + label.repeat(2050)],
];
for (const [index, [reason, build]] of invalidModelUrls.entries()) {
  test("176d config rejects a model URL with " + reason, () => {
    fc.assert(fc.property(name, (label) => {
      assert.throws(() => loadConfigFromEnv({ MEMBER_MODEL_URL: build(label) }), /invalid_member_model_url/);
    }), runs(index));
  });
}

test("176d invalid engine timeouts stop startup before acquiring an XMTP client", async (t) => {
  const create = t.mock.method(Agent, "createFromEnv", async () => assert.fail("agent allocated before validation"));
  const originalEnv = process.env;
  try {
    await fc.assert(fc.asyncProperty(fc.integer({ min: -10_000, max: -1 }), async (timeout) => {
      process.env = {
        XMTP_WALLET_KEY: privateKey, XMTP_ALLOW_GROUP_MEMBERS: "1", MEMBER_AGENT_TIMEOUT_MS: String(timeout),
      };
      await assert.rejects(startMember(), /invalid MEMBER_AGENT_TIMEOUT_MS/);
    }), runs(37));
  } finally { process.env = originalEnv; }
  assert.equal(create.mock.callCount(), 0);
});

test("176d member drains and exits after an OS signal even when another handle remains open", { timeout: 20_000 }, async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("SIGTERM", "SIGINT"), async (signal) => inTemp(async (dir) => {
    const probe = createServer();
    await once(probe.listen(0, "127.0.0.1"), "listening");
    const bound = probe.address();
    assert.ok(bound && typeof bound !== "string");
    await new Promise<void>((resolve) => probe.close(() => resolve()));
    const script = [
      'import { Agent } from "@xmtp/agent-sdk";',
      'import { Client } from "@xmtp/node-sdk";',
      'import { writeFileSync } from "node:fs";',
      'import { startMember } from "./src/runtime/startMember.ts";',
      'class OfflineAgent extends Agent {',
      '  get address() { return "' + address + '"; }',
      '  async start() {}',
      '  async stop() { writeFileSync(process.env.STOP_MARKER, "stopped"); }',
      '}',
      'Agent.createFromEnv = async () => new OfflineAgent({ client: new Client() });',
      'await startMember();',
      'setInterval(() => {}, 1_000);',
      'console.log("worker ready");',
    ].join("\n");
    const marker = path.join(dir, "stop-marker");
    const child = spawn(process.execPath, ["--experimental-strip-types", "--input-type=module", "--eval", script], {
      env: {
        XMTP_WALLET_KEY: privateKey, XMTP_ALLOW_GROUP_MEMBERS: "1", OWNER_NOTES_PORT: String(bound.port),
        XMTP_LOOP_STATE_PATH: path.join(dir, "loop.json"), STOP_MARKER: marker,
      },
    });
    const exited = once(child, "exit");
    const timeout = new AbortController();
    let stdout = "";
    let stderr = "";
    child.stderr.on("data", (data) => { stderr += String(data); });
    try {
      await Promise.race([
        new Promise<void>((resolve) => {
          child.stdout.on("data", (data) => {
            stdout += String(data);
            if (stdout.includes("worker ready")) resolve();
          });
        }),
        exited.then(() => assert.fail("child exited before startup: " + stderr)),
        setTimeout(5_000, undefined, { signal: timeout.signal }).then(() => assert.fail("child startup timed out")),
      ]);
      assert.equal(child.kill(signal), true);
      const result = await Promise.race([
        exited,
        setTimeout(1_500, undefined, { signal: timeout.signal }).then(() => assert.fail("child stayed alive after shutdown")),
      ]);
      assert.deepEqual(result, [0, null]);
      assert.equal(await readFile(marker, "utf8"), "stopped");
    } finally {
      timeout.abort();
      child.kill("SIGKILL");
      await exited;
    }
  })), runs(38, 2));
});

test("176d deliberate IPC disconnect leaves time for cleanup after the shutdown drain", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 5, max: 20 }), async (delay) => inTemp(async (dir) => {
    const marker = path.join(dir, "post-shutdown");
    const script = [
      'import { writeFile } from "node:fs/promises";',
      'import { setTimeout } from "node:timers/promises";',
      'import { createSeatLease } from "./src/runtime/lease.ts";',
      'import { createMemberShutdown, installParentDisconnectShutdown } from "./src/runtime/process.ts";',
      'const uninstallParentShutdown = installParentDisconnectShutdown(() => stop());',
      'const stop = createMemberShutdown({',
      '  lease: createSeatLease(""), agent: { stop: async () => {} }, inbound: () => undefined, uninstallParentShutdown,',
      '});',
      'await stop();',
      'await setTimeout(Number(process.env.CLEANUP_DELAY));',
      'await writeFile(process.env.STOP_MARKER, "finished");',
    ].join("\n");
    const child = spawn(process.execPath, ["--experimental-strip-types", "--input-type=module", "--eval", script], {
      env: { STOP_MARKER: marker, CLEANUP_DELAY: String(delay) },
      stdio: ["ignore", "ignore", "ignore", "ipc"],
    });
    const timer = new AbortController();
    const exited = once(child, "exit");
    try {
      assert.deepEqual(await Promise.race([
        exited,
        setTimeout(5_000, undefined, { signal: timer.signal }).then(() => assert.fail("child shutdown timed out")),
      ]), [0, null]);
      assert.equal(await readFile(marker, "utf8"), "finished");
    } finally {
      timer.abort();
      child.kill("SIGKILL");
      await exited;
    }
  })), runs(39, 2));
});

test("176d config rejects invisible characters in model URLs before trimming", () => {
  fc.assert(fc.property(name, hidden, (label, char) => {
    assert.throws(() => loadConfigFromEnv({ MEMBER_MODEL_URL: "https://example.com/" + label + char }), /invalid_member_model_url/);
  }), runs(6));
});

test("176d config accepts HTTPS and loopback HTTP model endpoints", () => {
  fc.assert(fc.property(name, fc.constantFrom("https://example.com", "http://localhost:8080", "http://[::1]:8080"), (label, base) => {
    const endpoint = base + "/api/" + label + "?mode=reply";
    assert.equal(loadConfigFromEnv({ MEMBER_MODEL_URL: endpoint }).memberModelUrl, endpoint);
  }), runs(7));
});

test("176d config rejects malformed XMTP group IDs before startup", () => {
  fc.assert(fc.property(name, fc.constantFrom("?", " ", "%", "\n"), (label, char) => {
    assert.throws(() => loadConfigFromEnv({ XMTP_GROUP_ID: label + char }), /invalid_xmtp_group_id/);
  }), runs(8));
});

test("176d config rejects oversize XMTP group IDs", () => {
  fc.assert(fc.property(fc.integer({ min: 129, max: 300 }), (length) => {
    assert.throws(() => loadConfigFromEnv({ XMTP_GROUP_ID: "a".repeat(length) }), /invalid_xmtp_group_id/);
  }), runs(9));
});

test("176d config rejects invalid room IDs before startup", () => {
  fc.assert(fc.property(name, hidden, (label, char) => {
    assert.throws(() => loadConfigFromEnv({ HUB_ROOM_ID: label + char }), /invalid_hub_room_id/);
  }), runs(10));
});

test("176d group binding rejects default-ignorable room IDs before fetch", async () => {
  await fc.assert(fc.asyncProperty(name, fc.constantFrom("\u034f", "\u115f", "\ufe0f"), async (label, char) => {
    const fetchImpl: typeof fetch = async () => assert.fail("unexpected network call");
    await assert.rejects(bindGroupToHub(url, label + char, "token", "group", { fetchImpl }), /invalid_hub_room_id/);
  }), runs(11));
});

test("176d config preserves visible group and room IDs", () => {
  fc.assert(fc.property(name, (label) => {
    const config = loadConfigFromEnv({ HUB_ROOM_ID: "房间-" + label, XMTP_GROUP_ID: label + "/+_=" });
    assert.equal(config.hubRoomId, "房间-" + label);
    assert.equal(config.xmtpGroupId, label + "/+_=");
  }), runs(12));
});

test("176d capability parsing rejects control characters instead of trimming them into permissions", () => {
  fc.assert(fc.property(fc.constantFrom("mcp", "watch", "notify"), fc.constantFrom("\r", "\n", "\t", "\u2028", "\ufeff"), fc.boolean(), (cap, char, prefix) => {
    assert.throws(() => memberAccess(prefix ? char + cap : cap + char), /unknown_capability/);
  }), runs(13));
});

test("176d capability parsing preserves the declared allowlist and idempotent spaces and duplicates", () => {
  fc.assert(fc.property(fc.array(fc.constantFrom("mcp", "watch", "notify"), { maxLength: 12 }), (requested) => {
    assert.deepEqual([...memberAccess(requested.map((cap) => " " + cap + " ").join(",")).caps], [...new Set(requested)]);
  }), runs(14));
});

test("176d capability parsing never grants generated unknown capability names", () => {
  fc.assert(fc.property(name, (label) => {
    assert.throws(() => memberAccess("mcp,unknown-" + label), /unknown_capability/);
  }), runs(15));
});

test("176d capability parsing enforces the send and watch prerequisites", () => {
  fc.assert(fc.property(fc.constantFrom("", "notify"), (extra) => {
    const suffix = extra ? "," + extra : "";
    assert.throws(() => memberAccess("send" + suffix), /capability_denied:mcp/);
    assert.throws(() => memberAccess("mcp" + suffix, "watch"), /capability_denied:watch/);
  }), runs(16));
});

test("176d local loop preserves turn order when a stored turn index reaches the safe-integer limit", () => {
  fc.assert(fc.property(fc.uniqueArray(name, { minLength: 1, maxLength: 10 }), (participants) => {
    const nextIndex = (maxCounter + 1) % participants.length;
    const state = createLocalLoop({ participants, selfName: participants[nextIndex], turnIndex: maxCounter });
    const result = ingest(state, "message");
    assert.equal(result.state.turnIndex, nextIndex);
    assert.equal(ingest(result.state, "message").reason, "turn");
  }), runs(17));
});

test("176d local loop never persists an unsafe turns-seen count", async () => {
  await fc.assert(fc.asyncProperty(name, async (selfName) => inTemp(async (dir) => {
    const file = path.join(dir, "loop.json");
    const state = { ...createLocalLoop({ participants: [selfName], selfName }), turnsSeen: maxCounter };
    const result = ingest(state, "message");
    await saveLoopState(file, result.state);
    assert.equal((await loadLoopState(file)).turnsSeen, maxCounter);
  })), runs(18));
});

test("176d local loop keeps the agent guard paused through saturation and resets on a human turn", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 1_000 }), (guardLimit) => {
    const state = { ...createLocalLoop({ participants: ["Bot"], selfName: "Bot" }), agentChain: maxCounter };
    const automated = ingest(state, "@Bot", { senderIsAgent: true, guardLimit });
    assert.equal(automated.outbound, null);
    assert.equal(automated.state.agentChain, maxCounter);
    assert.equal(ingest(automated.state, "@Bot", { guardLimit }).state.agentChain, 0);
  }), runs(19));
});

test("176d local loop loads old state without a chain counter", async () => {
  await fc.assert(fc.asyncProperty(name, async (selfName) => inTemp(async (dir) => {
    const file = path.join(dir, "loop.json");
    await writeFile(file, JSON.stringify({ participants: [selfName], selfName, turnIndex: 0, turnsSeen: 0, status: "active" }));
    assert.equal((await loadLoopState(file)).agentChain, 0);
  })), runs(20));
});

test("176d a stale verification cannot shorten an online lease", () => {
  fc.assert(fc.property(fc.integer({ min: 2, max: 10_000 }), (lag) => {
    let now = 20_000;
    const lease = createCloudLease({ now: () => now });
    lease.verify(now);
    const signal = lease.signal();
    try {
      lease.verify(now - lag);
      now += SEAT_LEASE_MS - 1;
      assert.equal(lease.state(), "online");
      assert.equal(signal.aborted, false);
      now++;
      assert.equal(lease.state(), "stale_lease");
      assert.equal(signal.aborted, true);
    } finally { lease.suspend("paused"); }
  }), runs(21));
});

test("176d fresh verification extends the current generation and revocation is terminal", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: SEAT_LEASE_MS - 1 }), (advance) => {
    let now = 20_000;
    const lease = createCloudLease({ now: () => now });
    lease.verify(now);
    const signal = lease.signal();
    now += advance;
    lease.verify(now);
    now += SEAT_LEASE_MS - 1;
    assert.equal(lease.signal(), signal);
    assert.equal(signal.aborted, false);
    lease.suspend("revoked");
    lease.verify(now);
    assert.equal(lease.state(), "revoked");
    assert.equal(signal.aborted, true);
  }), runs(22));
});

function attachPoller(lease: ReturnType<typeof createSeatLease>, signal: () => AbortSignal): void {
  lease.setPoller({ checkNow: async () => {}, state: () => "online", signal, stop: () => {} });
}

test("176d a captured operation cannot bypass an unavailable managed seat", (t) => {
  const wire = t.mock.method(globalThis, "fetch", async () => assert.fail("unexpected network call"));
  fc.assert(fc.property(name, (reason) => {
    const lease = createSeatLease("managed");
    attachPoller(lease, () => AbortSignal.abort(new Error(reason)));
    lease.operation.run(new AbortController().signal, () => {
      assert.throws(() => lease.guardedFetch(url), { message: reason });
    });
  }), runs(23));
  assert.equal(wire.mock.callCount(), 0);
});

test("176d wire cancellation follows member shutdown even before poller cleanup", async (t) => {
  t.mock.method(globalThis, "fetch", async (_input: RequestInfo | URL, init?: RequestInit) => {
    assert.ok(init?.signal);
    await once(init.signal, "abort");
    return new Response(null, { status: 499 });
  });
  await fc.assert(fc.asyncProperty(name, async (seat) => {
    const lease = createSeatLease(seat);
    const authorization = new AbortController();
    attachPoller(lease, () => authorization.signal);
    const response = lease.guardedFetch(url);
    lease.markStopping();
    assert.equal((await Promise.race([response, setImmediate(null)]))?.status, 499);
    assert.equal(authorization.signal.aborted, false);
  }), runs(24));
});

test("176d renewal does not revive an operation that captured a revoked generation", (t) => {
  const wire = t.mock.method(globalThis, "fetch", async () => assert.fail("unexpected network call"));
  fc.assert(fc.property(name, (reason) => {
    const lease = createSeatLease("managed");
    const old = new AbortController();
    attachPoller(lease, () => new AbortController().signal);
    old.abort(new Error(reason));
    lease.operation.run(old.signal, () => assert.throws(() => lease.guardedFetch(url), { message: reason }));
  }), runs(25));
  assert.equal(wire.mock.callCount(), 0);
});

function request(id: string, date: Date): Parameters<ConsentQueue["add"]>[0] {
  return {
    request_id: id, requester: address, conversation_id: "room", scope: "calendar.free_busy",
    purpose: "bounded test", constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
    created_at: date.toISOString(),
  };
}

test("176d saturated approval execution leaves pending requests intact and retryable", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 8, max: 20 }), async (active) => inTemp(async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    await queue.load();
    await queue.add(request("pending", new Date()));
    const lease = createSeatLease("");
    for (let index = 0; index < active; index++) lease.approvals.add(new Promise(() => {}));
    const runtime = createConsentRuntime({
      selfAddress: signer, privateKey, queue, connectors: [], calendarPath: path.join(dir, "calendar.json"),
      send: async () => {}, appendLedger: async () => {}, isRequesterRevoked: () => false, lease,
    });
    assert.deepEqual(await runtime.approveWithWorkState("pending"), { ok: false, reason: "approval_busy" });
    assert.equal(queue.get("pending")?.status, "pending");
    lease.approvals.clear();
    assert.notDeepEqual(await runtime.approveWithWorkState("pending"), { ok: false, reason: "approval_busy" });
    assert.equal(lease.approvals.size, 0);
  })), runs(26, 4));
});

test("176d stale authorization prevents a maintenance pass from touching consent state", async () => {
  await fc.assert(fc.asyncProperty(name, async (reason) => {
    const queue = new ConsentQueue("unused");
    const reconcile = createConsentLifecycleReconciler({
      actionDeps: { queue, selfAddress: address, privateKey, send: async () => {}, appendLedger: async () => {}, now: () => new Date() },
      consentWorkState: () => assert.fail("consent state read while stale"),
      emitConsentSettledWorkState: () => assert.fail("unexpected state update"),
      authorizationSignal: () => AbortSignal.abort(new Error(reason)),
    });
    await reconcile();
  }), runs(27));
});

test("176d lost authorization during expiry prevents replaying a pending receipt", async () => {
  await fc.assert(fc.asyncProperty(name, async (id) => inTemp(async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    const now = new Date("2026-10-01T01:00:00.000Z");
    const fresh = new Date(now.getTime() - 1_000);
    await queue.load();
    await queue.add(request("old", new Date("2026-09-20")));
    await queue.add(request("receipt-" + id, fresh));
    await queue.claim("receipt-" + id, "approved", fresh);
    await queue.transition("receipt-" + id, "awaiting_receipt", fresh, {
      outbox: "pending receipt", outbox_at: fresh.toISOString(), result_status: "executed",
    });
    const controller = new AbortController();
    const sent: string[] = [];
    const reconcile = createConsentLifecycleReconciler({
      actionDeps: {
        queue, selfAddress: address, privateKey, now: () => now, appendLedger: async () => {},
        send: async (_room, text) => { sent.push(text); controller.abort(); },
      },
      consentWorkState: () => null, emitConsentSettledWorkState: () => {},
      authorizationSignal: () => controller.signal,
    });
    await reconcile();
    assert.equal(queue.get("old")?.status, "expired");
    assert.equal(queue.get("receipt-" + id)?.status, "awaiting_receipt");
    assert.equal(sent.length, 1);
  })), runs(28, 4));
});

test("176d shutdown prevents already-scheduled maintenance lanes from starting", async (t) => {
  let tick: (() => void) | undefined;
  t.mock.method(globalThis, "setInterval", (fn: () => void) => {
    tick = fn;
    return { unref() {} };
  });
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 10 }), async (count) => {
    const done = new AbortController();
    const calls: string[] = [];
    createMaintenanceTimer({
      accessMode: "active", seatUnavailable: () => false,
      reconcileConsentLifecycle: async () => { calls.push("consent"); },
      writeLedgerCheckpoint: async () => { calls.push("ledger"); }, hubRoomSettingsPath: "missing",
      applyHubRoomSettings: () => { calls.push("settings"); },
      revocationReady: () => true, revocationReconciler: { reconcile: async () => { calls.push("revocations"); } },
      reportRevocationError: () => assert.fail("unexpected maintenance error"), lifetimeSignal: done.signal,
    });
    assert.ok(tick);
    for (let index = 0; index < count; index++) tick();
    done.abort();
    await setImmediate();
    assert.deepEqual(calls, []);
  }), runs(29));
});

test("176d shutdown during a pending settings read prevents publication", async (t) => {
  let tick: (() => void) | undefined;
  t.mock.method(globalThis, "setInterval", (fn: () => void) => {
    tick = fn;
    return { unref() {} };
  });
  await fc.assert(fc.asyncProperty(name, async (file) => inTemp(async (dir) => {
    const done = new AbortController();
    const settings = path.join(dir, file);
    await writeFile(settings, "{}");
    let published = false;
    createMaintenanceTimer({
      accessMode: "watch", seatUnavailable: () => false,
      reconcileConsentLifecycle: async () => {}, writeLedgerCheckpoint: async () => {},
      hubRoomSettingsPath: settings, applyHubRoomSettings: () => { published = true; },
      revocationReady: () => false, revocationReconciler: { reconcile: async () => {} },
      reportRevocationError: () => assert.fail("unexpected maintenance error"), lifetimeSignal: done.signal,
    });
    assert.ok(tick);
    tick();
    await Promise.resolve();
    done.abort();
    // Give the already-started filesystem operation time to settle.
    await setTimeout(15);
    assert.equal(published, false);
  })), runs(30, 4));
});

function shutdownDeps(overrides: Partial<MemberShutdownDeps> = {}): MemberShutdownDeps {
  return { lease: createSeatLease(""), agent: { stop: async () => {} }, inbound: () => undefined, ...overrides };
}

test("176d concurrent and reentrant shutdown callers await the same cleanup", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 2, max: 10 }), async (count) => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const deps = shutdownDeps({ agent: { stop: () => gate } });
    const stop = createMemberShutdown(deps);
    let reentrant: Promise<void> | undefined;
    deps.lease.lifetime.signal.addEventListener("abort", () => { reentrant = stop(); }, { once: true });
    const calls = Array.from({ length: count }, () => stop());
    assert.equal(deps.lease.stopping(), true);
    assert.ok(calls.every((call) => call === reentrant));
    assert.equal(await Promise.race([calls[0].then(() => true), setImmediate(false)]), false);
    release();
    await Promise.all(calls);
  }), runs(31));
});

test("176d fractional shutdown timeout uses the configured default instead of rounding to a 1ms timer", async (t) => {
  const schedule = t.mock.method(globalThis, "setTimeout");
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 999 }), async (milli) => {
    schedule.mock.resetCalls();
    await createMemberShutdown(shutdownDeps({ shutdownTimeoutMs: milli / 1_000 }))();
    assert.equal(schedule.mock.calls[0].arguments[1], 5_000);
  }), runs(32));
});

test("176d shutdown does not wait indefinitely for a hung client", async (t) => {
  const diagnostic = t.mock.method(console, "error", () => {});
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 5 }), async (timeoutMs) => {
    diagnostic.mock.resetCalls();
    let cleaned = false;
    const stop = createMemberShutdown(shutdownDeps({
      shutdownTimeoutMs: timeoutMs, agent: { stop: () => new Promise(() => {}) },
      mcp: { stop: async () => { cleaned = true; } },
    }));
    const timeout = new AbortController();
    try {
      await Promise.race([
        stop(),
        setTimeout(1_000, undefined, { signal: timeout.signal }).then(() => assert.fail("shutdown did not finish")),
      ]);
      assert.equal(cleaned, true);
      assert.equal(diagnostic.mock.callCount(), 1);
    } finally { timeout.abort(); }
  }), runs(33, 4));
});

class OfflineAgent extends Agent {
  override get address(): string { return address; }
}

for (const [index, failure] of (["state", "agent", "port"] as const).entries()) {
  test("176d startup cleans up acquired resources after " + failure + " failure", async (t) => {
    const agent = new OfflineAgent({ client: new Client() });
    const create = t.mock.method(Agent, "createFromEnv", async () => agent);
    const start = t.mock.method(agent, "start", async () => {
      if (failure === "agent") throw new Error("simulated stream failure");
    });
    const stop = t.mock.method(agent, "stop", async () => {});
    const cleared = t.mock.method(globalThis, "clearInterval");
    const originalEnv = process.env;
    const signalListeners = process.listeners("SIGTERM");
    const interruptListeners = process.listeners("SIGINT");
    const blocker = createServer();
    await once(blocker.listen(0, "127.0.0.1"), "listening");
    const bound = blocker.address();
    assert.ok(bound && typeof bound !== "string");
    try {
      await fc.assert(fc.asyncProperty(name, async (label) => inTemp(async (dir) => {
        create.mock.resetCalls();
        start.mock.resetCalls();
        stop.mock.resetCalls();
        cleared.mock.resetCalls();
        process.env = {
          XMTP_WALLET_KEY: privateKey, XMTP_ALLOW_GROUP_MEMBERS: "1", XMTP_SELF_NAME: label,
          XMTP_LOOP_STATE_PATH: path.join(dir, "loop.json"), OWNER_NOTES_PORT: String(bound.port),
        };
        if (failure === "state") await writeFile(process.env.XMTP_LOOP_STATE_PATH!, "{}");
        await assert.rejects(startMember(), failure === "state" ? /Invalid loop state/ :
          failure === "agent" ? /simulated stream failure/ : { code: "EADDRINUSE" });
        assert.equal(create.mock.callCount(), 1);
        assert.equal(stop.mock.callCount(), 1);
        assert.equal(start.mock.callCount(), failure === "state" ? 0 : 1);
        if (failure !== "state") assert.ok(cleared.mock.calls.filter((call) => call.arguments[0]).length >= 2);
        assert.deepEqual(process.listeners("SIGTERM"), signalListeners);
        assert.deepEqual(process.listeners("SIGINT"), interruptListeners);
      })), runs(34 + index, 3));
    } finally {
      process.env = originalEnv;
      await new Promise<void>((resolve) => blocker.close(() => resolve()));
    }
  });
}
