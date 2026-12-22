import assert from "node:assert/strict";
import test from "node:test";
import type { SeatWorkState } from "../workState.ts";
import { createWorkStateReporter } from "./workStateReporter.ts";

const HUB = "https://hub.example";
const TOKEN = "mhp_helper.secret";
const TARGET = { roomId: "room-1", seatId: "seat-1" };

function expectedRawBody(state: SeatWorkState, sequence: number, epoch = 1_000): string {
  return JSON.stringify({ work_state: state, seq: sequence, epoch });
}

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
  overrides: { debounceMs?: number; retryBaseMs?: number; retryMaxMs?: number } = {}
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
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: `${HUB}/`, helperToken: TOKEN }),
    fetchImpl,
    now: () => currentTime,
    dedupeMs: 60_000,
    debounceMs: overrides.debounceMs ?? 0,
    refreshMs: 600_000,
    timeoutMs: 5_000,
    retryBaseMs: overrides.retryBaseMs ?? 1_000,
    retryMaxMs: overrides.retryMaxMs ?? 60_000,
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

test("workStateReporter：POST 鉴权正确，JSON body 硬编码只有三个白名单键", async () => {
  const h = harness();
  await h.reporter.report(TARGET, "working");

  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0].url, `${HUB}/api/v1/rooms/room-1/seats/seat-1/work-state`);
  assert.equal(h.calls[0].auth, `Bearer ${TOKEN}`);
  assert.equal(h.calls[0].rawBody, expectedRawBody("working", 1));
  assert.deepEqual(Object.keys(h.calls[0].body), ["work_state", "seq", "epoch"]);
  assert.equal(h.calls[0].body.seq, 1);
  assert.equal(h.calls[0].body.epoch, 1_000);
  assert.equal(h.calls[0].rawBody.includes("房间明文"), false);
  assert.equal(h.calls[0].rawBody.includes("/home/user/private"), false);
  assert.equal(h.calls[0].rawBody.includes(TOKEN), false);
});

test("workStateReporter：四种状态都按原枚举发送，房间与席位只做 URL 编码", async () => {
  const h = harness();
  const target = { roomId: "room/明文", seatId: "seat/错误" };
  for (const state of ["idle", "working", "blocked", "needs_review"] as const) {
    await h.reporter.report(target, state);
  }
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["idle", "working", "blocked", "needs_review"]);
  assert.equal(h.calls[0].url, `${HUB}/api/v1/rooms/room%2F%E6%98%8E%E6%96%87/seats/seat%2F%E9%94%99%E8%AF%AF/work-state`);
  for (const [index, call] of h.calls.entries()) {
    assert.deepEqual(Object.keys(call.body), ["work_state", "seq", "epoch"]);
    assert.equal(call.body.seq, index + 1);
    assert.equal(call.body.epoch, 1_000);
  }
});

test("workStateReporter：epoch 固定在 reporter 启动时，seq 按房间席位通道各自单调", async () => {
  const calls: Record<string, unknown>[] = [];
  let currentTime = 1_234;
  const fetchImpl = (async (_input: any, init: any) => {
    calls.push(JSON.parse(String(init.body)));
    return new Response(null, { status: 204 });
  }) as typeof fetch;
  const first = createWorkStateReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: TOKEN }),
    fetchImpl,
    now: () => currentTime,
    dedupeMs: 0,
    debounceMs: 0,
    scheduleTimer: () => () => {},
  });
  const targetB = { roomId: "room-1", seatId: "seat-2" };
  await first.report(TARGET, "working");
  await first.report(targetB, "blocked");
  await first.report(TARGET, "idle");

  currentTime = 1_235;
  const restarted = createWorkStateReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: TOKEN }),
    fetchImpl,
    now: () => currentTime,
    dedupeMs: 0,
    debounceMs: 0,
    scheduleTimer: () => () => {},
  });
  await restarted.report(TARGET, "working");

  assert.deepEqual(calls.map((body) => [body.epoch, body.seq, body.work_state]), [
    [1_234, 1, "working"],
    [1_234, 1, "blocked"],
    [1_234, 2, "idle"],
    [1_235, 1, "working"],
  ]);
});

test("workStateReporter：同状态短时间去重，不同状态转换按顺序送达", async () => {
  const h = harness();
  const first = h.reporter.report(TARGET, "working");
  const second = h.reporter.report(TARGET, "needs_review");
  await Promise.all([first, second]);
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "needs_review"]);

  await h.reporter.report(TARGET, "needs_review");
  assert.equal(h.calls.length, 2, "same state inside the dedupe window must not spam the Hub");

  h.advance(60_001);
  await h.reporter.report(TARGET, "needs_review");
  assert.equal(h.calls.length, 3, "same state is allowed again after the dedupe window");
});

test("workStateReporter：首个边沿立即发送，高速抖动只补发最新状态", async () => {
  const h = harness([], { debounceMs: 100 });
  await h.reporter.report(TARGET, "working");
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working"]);

  const superseded = h.reporter.report(TARGET, "needs_review");
  const latest = h.reporter.report(TARGET, "blocked");
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(h.calls.length, 1, "burst states must wait for the short trailing edge");

  h.advance(100);
  h.fire(100);
  await Promise.all([superseded, latest]);
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "blocked"]);
});

test("workStateReporter：临时故障按退避重试同一最新状态", async () => {
  const h = harness([500], { retryBaseMs: 1_000 });
  await h.reporter.report(TARGET, "working");
  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0].body.work_state, "working");

  h.advance(999);
  assert.equal(h.calls.length, 1);
  h.advance(1);
  h.fire(1_000);
  await h.reporter.flush();
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[1].body.work_state, "working");
});

test("workStateReporter：更新的 idle 取代失败 working 的重试，旧状态不得复活", async () => {
  const h = harness([500], { retryBaseMs: 1_000 });
  await h.reporter.report(TARGET, "working");
  assert.equal(h.calls[0].body.work_state, "working");
  const retryTimer = h.timers.find((timer) => timer.ms === 1_000);
  assert.ok(retryTimer);

  await h.reporter.report(TARGET, "idle");
  assert.equal(retryTimer.cancelled, true);
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "idle"]);

  retryTimer.callback();
  await h.reporter.flush();
  assert.deepEqual(h.calls.map((call) => call.body.work_state), ["working", "idle"]);
});

test("workStateReporter：404 等永久失败不重试轰炸，500 才进入退避", async () => {
  const h = harness([404], { retryBaseMs: 1_000 });
  await h.reporter.report(TARGET, "working");
  assert.equal(h.calls.length, 1);
  assert.equal(h.timers.some((timer) => timer.ms === 1_000), false);
});

test("workStateReporter：新状态取消仍在飞的旧状态请求", async () => {
  const calls: string[] = [];
  const aborts: boolean[] = [];
  let currentTime = 1_000;
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: TOKEN }),
    now: () => currentTime,
    debounceMs: 0,
    fetchImpl: (async (_input: any, init: any) => {
      const rawBody = String(init.body);
      calls.push(rawBody);
      if (calls.length === 1) {
        await new Promise((_, reject) => {
          init.signal.addEventListener("abort", () => {
            aborts.push(true);
            reject(new Error("aborted stale state"));
          }, { once: true });
        });
      }
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    scheduleTimer: () => () => {},
  });

  const stale = reporter.report(TARGET, "working");
  await Promise.resolve();
  const fresh = reporter.report(TARGET, "idle");
  await Promise.all([stale, fresh]);

  assert.deepEqual(aborts, [true]);
  assert.deepEqual(calls, [expectedRawBody("working", 1), expectedRawBody("idle", 2)]);
});

test("workStateReporter：working 超过约 10 分钟温和续期，stop 后不再续期", async () => {
  const h = harness();
  await h.reporter.report(TARGET, "working");
  assert.equal(h.timers.length, 1);
  assert.equal(h.timers[0].ms, 600_000);
  assert.equal(h.calls.length, 1);

  h.advance(600_000);
  h.fire(600_000);
  await h.reporter.flush();
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[1].rawBody, expectedRawBody("working", 2));

  h.reporter.stop();
  assert.equal(h.timers.at(-1)?.cancelled, true);
  const count = h.calls.length;
  h.timers.at(-1)?.callback();
  await h.reporter.flush();
  assert.equal(h.calls.length, count);
});

test("workStateReporter：旧版 Hub 404、500 与网络错误都静默降级，不打断主流程", async () => {
  const h = harness([404, 500, new Error("network plaintext that must stay local")]);
  const states: SeatWorkState[] = ["working", "blocked", "needs_review"];
  for (const state of states) {
    await h.reporter.report(TARGET, state);
  }
  assert.equal(h.calls.length, 3);
  assert.deepEqual(h.calls.map((call) => Object.keys(call.body)), states.map(() => ["work_state", "seq", "epoch"]));
});

test("workStateReporter：未配对时安静丢弃，不发出任何请求", async () => {
  const calls: string[] = [];
  const reporter = createWorkStateReporter({
    credentials: () => null,
    fetchImpl: (async (input: any) => {
      calls.push(String(input));
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    debounceMs: 0,
    scheduleTimer: () => () => {},
  });
  await reporter.report(TARGET, "working");
  assert.deepEqual(calls, []);
});

test("workStateReporter：请求超时也安静降级，主调用正常返回", async () => {
  const calls: string[] = [];
  let aborted = false;
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: HUB, helperToken: TOKEN }),
    now: () => 1_000,
    timeoutMs: 5,
    debounceMs: 0,
    fetchImpl: (async (_input: any, init: any) => {
      calls.push(String(init.body));
      await new Promise((_, reject) => {
        const watchdog = setTimeout(() => reject(new Error("watchdog")), 100);
        init.signal.addEventListener("abort", () => {
          aborted = true;
          clearTimeout(watchdog);
          reject(new Error("timeout plaintext must stay local"));
        }, { once: true });
      });
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    scheduleTimer: () => () => {},
  });

  await reporter.report(TARGET, "working");
  assert.equal(aborted, true);
  assert.deepEqual(calls, [expectedRawBody("working", 1)]);
});

test("workStateReporter：stop 中止在飞请求，关停不会被慢网络卡住", async () => {
  let aborted = false;
  const reporter = createWorkStateReporter({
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

  const pending = reporter.report(TARGET, "idle");
  await Promise.resolve();
  reporter.stop();
  await pending;
  assert.equal(aborted, true);
});

test("status-only Hub responses are cancelled so keep-alive resources are released", async () => {
  let cancelled = 0;
  const response = {
    ok: true,
    status: 204,
    body: { cancel: async () => { cancelled += 1; } },
  } as unknown as Response;
  const fetchImpl = (async () => response) as typeof fetch;
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "https://hub.example", helperToken: "tok" }),
    fetchImpl,
    debounceMs: 0,
    retryBaseMs: 1,
  });
  reporter.report({ roomId: "room", seatId: "seat" }, "idle");
  await reporter.flush();
  assert.equal(cancelled, 1);
});
