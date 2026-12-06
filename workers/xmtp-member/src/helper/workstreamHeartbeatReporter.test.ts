import assert from "node:assert/strict";
import test from "node:test";
import type { WorkstreamEventKind } from "../workstreamHeartbeat.ts";
import { createWorkstreamHeartbeatReporter } from "./workstreamHeartbeatReporter.ts";

const HUB = "https://hub.example";
const TOKEN = "mhp_helper.secret";
const TARGET = { roomId: "room-1", seatId: "seat-1" };

type FetchCall = {
  url: string;
  rawBody: string;
  body: Record<string, unknown>;
  auth: string;
};

type TimerRecord = {
  callback: () => void;
  ms: number;
  cancelled: boolean;
  fired: boolean;
};

function harness(
  outcomes: (number | Error)[] = [],
  overrides: { debounceMs?: number; retryBaseMs?: number; unsupportedCooldownMs?: number } = {}
) {
  const calls: FetchCall[] = [];
  const timers: TimerRecord[] = [];
  let currentTime = 1_000;
  const fetchImpl = (async (input: any, init: any) => {
    const rawBody = String(init.body);
    calls.push({
      url: String(input),
      rawBody,
      body: JSON.parse(rawBody),
      auth: init.headers.Authorization,
    });
    const outcome = outcomes.length > 0 ? outcomes.shift()! : 204;
    if (outcome instanceof Error) throw outcome;
    return new Response(null, { status: outcome });
  }) as typeof fetch;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: `${HUB}/`, helperToken: TOKEN }),
    fetchImpl,
    now: () => currentTime,
    samePhaseMs: 12_000,
    debounceMs: overrides.debounceMs ?? 0,
    refreshMs: 600_000,
    timeoutMs: 5_000,
    retryBaseMs: overrides.retryBaseMs ?? 1_000,
    retryMaxMs: 60_000,
    unsupportedCooldownMs: overrides.unsupportedCooldownMs ?? 60_000,
    scheduleTimer: (callback, ms) => {
      let timer: TimerRecord;
      timer = {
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
    advance(ms: number) {
      currentTime += ms;
    },
    fire(ms: number) {
      const timer = timers.find((entry) => !entry.cancelled && !entry.fired && entry.ms === ms);
      assert.ok(timer, `expected a live ${ms}ms timer`);
      timer.callback();
    },
  };
}

function event(kind: WorkstreamEventKind) {
  return { kind };
}

test("workstreamHeartbeatReporter：POST 地址、认证头与后端白名单 body 全部正确", async () => {
  const h = harness();
  await h.reporter.report(TARGET, event("instruction_received"));

  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0].url, `${HUB}/api/v1/rooms/room-1/workstreams/heartbeat`);
  assert.equal(h.calls[0].auth, `Bearer ${TOKEN}`);
  assert.deepEqual(Object.keys(h.calls[0].body), [
    "seat_id",
    "work_state",
    "phase_code",
    "current_action",
    "next_step",
    "blocker_hint",
    "artifact_ref",
    "epoch",
    "seq",
  ]);
  assert.equal(h.calls[0].body.seat_id, "seat-1");
  assert.equal(h.calls[0].body.work_state, "working");
  assert.equal(h.calls[0].body.phase_code, "analyzing");
  assert.equal(h.calls[0].body.current_action, "正在理解新指令");
  assert.equal(h.calls[0].body.next_step, "梳理要处理的事项");
  assert.equal(h.calls[0].body.blocker_hint, null);
  assert.equal(h.calls[0].body.artifact_ref, null);
  assert.equal(h.calls[0].body.epoch, 1_000);
  assert.equal(h.calls[0].body.seq, 1);
  assert.equal(h.calls[0].rawBody.includes(TOKEN), false);
  assert.equal(h.calls[0].rawBody.includes("房间明文"), false);
});

test("workstreamHeartbeatReporter：状态与阶段变化立即上报并按 seq 单调前进", async () => {
  const h = harness();
  await h.reporter.report(TARGET, event("instruction_received"));
  await h.reporter.report(TARGET, event("assistant_started"));
  await h.reporter.report(TARGET, event("owner_confirmation_needed"));
  await h.reporter.report(TARGET, event("approval_execution_finished"));

  assert.deepEqual(h.calls.map((call) => call.body.phase_code), ["analyzing", "editing", "blocked_input", "awaiting_review"]);
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "working", "blocked", "review"]);
  assert.deepEqual(h.calls.map((call) => call.body.seq), [1, 2, 3, 4]);
  assert.equal(h.calls[2].body.blocker_hint, "等待主人确认");
  assert.equal(h.calls[3].body.blocker_hint, null);
});

test("workstreamHeartbeatReporter：同阶段 12 秒内去重，超过 12 秒允许后端折叠", async () => {
  const h = harness();
  await h.reporter.report(TARGET, event("assistant_started"));
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.equal(h.calls.length, 1);

  h.advance(11_999);
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.equal(h.calls.length, 1);

  h.advance(1);
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[1].body.seq, 2);
  assert.equal(h.calls[0].body.current_action, h.calls[1].body.current_action);
});

test("workstreamHeartbeatReporter：高速变化只补发最新状态，首个边沿仍然立即发出", async () => {
  const h = harness([], { debounceMs: 100 });
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.deepEqual(h.calls.map((call) => call.body.phase_code), ["editing"]);

  const superseded = h.reporter.report(TARGET, event("owner_confirmation_needed"));
  const latest = h.reporter.report(TARGET, event("assistant_finished"));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(h.calls.length, 1);

  h.advance(100);
  h.fire(100);
  await Promise.all([superseded, latest]);
  assert.deepEqual(h.calls.map((call) => call.body.phase_code), ["editing", "awaiting_review"]);
});

test("workstreamHeartbeatReporter：500 与网络临时故障退避重试，且不把异常交还主流程", async () => {
  const h = harness([500, new Error("network plaintext must stay local")], { retryBaseMs: 1_000 });
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.equal(h.calls.length, 1);

  h.fire(1_000);
  await h.reporter.flush();
  assert.equal(h.calls.length, 2);

  h.fire(2_000);
  await h.reporter.flush();
  assert.equal(h.calls.length, 3);
  assert.deepEqual(h.calls.map((call) => call.body.phase_code), ["editing", "editing", "editing"]);
});

test("workstreamHeartbeatReporter：更新的状态取代失败重试，旧状态不得复活", async () => {
  const h = harness([500], { retryBaseMs: 1_000 });
  await h.reporter.report(TARGET, event("assistant_started"));
  const retryTimer = h.timers.find((timer) => timer.ms === 1_000);
  assert.ok(retryTimer);

  await h.reporter.report(TARGET, event("idle"));
  assert.equal(retryTimer.cancelled, true);
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "idle"]);

  retryTimer.callback();
  await h.reporter.flush();
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "idle"]);
});

test("workstreamHeartbeatReporter：404、405、501 对房间轻量退避，主流程正常返回", async () => {
  for (const status of [404, 405, 501]) {
    const h = harness([status], { unsupportedCooldownMs: 60_000 });
    await h.reporter.report(TARGET, event("assistant_started"));
    assert.equal(h.calls.length, 1, String(status));

    await h.reporter.report(TARGET, event("assistant_finished"));
    assert.equal(h.calls.length, 1, "cooldown suppresses repeat attempts");

    h.advance(60_001);
    await h.reporter.report(TARGET, event("assistant_finished"));
    assert.equal(h.calls.length, 2, "cooldown expiry allows a fresh attempt");
  }
});

test("workstreamHeartbeatReporter：422 等永久失败不重试轰炸", async () => {
  const h = harness([422], { retryBaseMs: 1_000 });
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.equal(h.calls.length, 1);
  assert.equal(h.timers.some((timer) => timer.ms === 1_000), false);
});

test("workstreamHeartbeatReporter：非空闲状态温和续期，idle 不续期", async () => {
  const h = harness();
  await h.reporter.report(TARGET, event("assistant_started"));
  assert.equal(h.timers.length, 1);
  assert.equal(h.timers[0].ms, 600_000);

  h.advance(600_000);
  h.fire(600_000);
  await h.reporter.flush();
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[1].body.seq, 2);

  const idleHarness = harness();
  await idleHarness.reporter.report(TARGET, event("idle"));
  assert.equal(idleHarness.timers.length, 0);
});

test("workstreamHeartbeatReporter：未配对时安静丢弃，不发出任何请求", async () => {
  const calls: string[] = [];
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => null,
    fetchImpl: (async (input: any) => {
      calls.push(String(input));
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    debounceMs: 0,
    scheduleTimer: () => () => {},
  });
  await reporter.report(TARGET, event("assistant_started"));
  assert.deepEqual(calls, []);
});

test("workstreamHeartbeatReporter：stop 中止在飞请求，关停不会被慢网络卡住", async () => {
  let aborted = false;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: TOKEN }),
    timeoutMs: 30_000,
    debounceMs: 0,
    fetchImpl: (async (_input: any, init: any) => {
      await new Promise((_, reject) => {
        init.signal.addEventListener("abort", () => {
          aborted = true;
          reject(new Error("aborted during shutdown"));
        }, { once: true });
      });
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    scheduleTimer: () => () => {},
  });

  const pending = reporter.report(TARGET, event("idle"));
  await Promise.resolve();
  reporter.stop();
  await pending;
  assert.equal(aborted, true);
});

test("status-only heartbeat responses are cancelled so keep-alive resources are released", async () => {
  let cancelled = 0;
  const response = {
    ok: true,
    status: 204,
    body: { cancel: async () => { cancelled += 1; } },
  } as unknown as Response;
  const fetchImpl = (async () => response) as typeof fetch;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "https://hub.example", helperToken: "tok" }),
    fetchImpl,
    debounceMs: 0,
    retryBaseMs: 1,
  });
  reporter.report(TARGET, event("assistant_started"));
  await reporter.flush();
  assert.equal(cancelled, 1);
});
