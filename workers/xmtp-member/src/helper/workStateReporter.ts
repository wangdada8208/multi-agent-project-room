import type { SeatWorkState } from "../workState.ts";

export interface SeatWorkStateTarget {
  roomId: string;
  seatId: string;
}

export interface WorkStateReporter {
  /** fire-and-forget 语义；返回 Promise 只为测试与关停时观察，永不因上报失败拒绝。 */
  report(target: SeatWorkStateTarget, state: SeatWorkState): Promise<void>;
  /** 等当前已排队的上报收尾；测试与关停路径用，正常消息流程不需要调用。 */
  flush(): Promise<void>;
  /** 清理续期定时器；已经在飞的请求继续自然结束，不再派生后续上报。 */
  stop(): void;
}

export interface WorkStateHubCredentials {
  hubOrigin: string;
  helperToken: string;
}

type TimerCancel = () => void;

export interface WorkStateReporterOptions {
  /** 动态读配对信息：重新配对后新令牌自然生效；未配对时本次上报安静丢弃。 */
  credentials: () => WorkStateHubCredentials | null;
  fetchImpl?: typeof fetch;
  now?: () => number;
  /** 同一状态在这个窗口内重复出现时只发一次。 */
  dedupeMs?: number;
  /** 非 idle 状态的保鲜间隔；低于 Hub 15 分钟 TTL。 */
  refreshMs?: number;
  timeoutMs?: number;
  /** 测试注入确定性定时器。返回取消函数。 */
  scheduleTimer?: (callback: () => void, ms: number) => TimerCancel;
}

type WorkStateRequestBody = {
  work_state: SeatWorkState;
};

interface Entry {
  tail: Promise<void>;
  queue: SeatWorkState[];
  latestState: SeatWorkState | null;
  lastAttemptedState: SeatWorkState | null;
  lastAttemptAt: number;
  cancelRefresh: TimerCancel | null;
  stopped: boolean;
}

const DEFAULT_DEDUPE_MS = 60_000;
const DEFAULT_REFRESH_MS = 10 * 60_000;
const DEFAULT_TIMEOUT_MS = 5_000;

function defaultScheduleTimer(callback: () => void, ms: number): TimerCancel {
  const timer = setTimeout(callback, ms);
  timer.unref();
  return () => clearTimeout(timer);
}

function keyOf(target: SeatWorkStateTarget): string {
  return JSON.stringify([target.roomId, target.seatId]);
}

/**
 * helper 父进程侧的席位状态上报器。
 *
 * 零明文边界在序列化点收紧：body 的静态类型只有 `work_state` 一个键，
 * 房间号与席位号只进 URL，helper 令牌只进 Authorization 头。
 * 旧版 Hub（404）、网络抖动与超时都安静降级；调用方不 await 也能继续收发加密消息。
 */
export function createWorkStateReporter(options: WorkStateReporterOptions): WorkStateReporter {
  const fetchImpl = options.fetchImpl ?? fetch;
  const now = options.now ?? (() => Date.now());
  const dedupeMs = options.dedupeMs ?? DEFAULT_DEDUPE_MS;
  const refreshMs = options.refreshMs ?? DEFAULT_REFRESH_MS;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const scheduleTimer = options.scheduleTimer ?? defaultScheduleTimer;
  const entries = new Map<string, Entry>();

  const entryFor = (target: SeatWorkStateTarget): Entry => {
    const key = keyOf(target);
    let entry = entries.get(key);
    if (!entry) {
      entry = {
        tail: Promise.resolve(),
        queue: [],
        latestState: null,
        lastAttemptedState: null,
        lastAttemptAt: -Infinity,
        cancelRefresh: null,
        stopped: false,
      };
      entries.set(key, entry);
    }
    return entry;
  };

  const clearRefresh = (entry: Entry): void => {
    entry.cancelRefresh?.();
    entry.cancelRefresh = null;
  };

  async function post(target: SeatWorkStateTarget, state: SeatWorkState): Promise<void> {
    const credentials = options.credentials();
    if (!credentials) throw new Error("work-state reporter is not paired");
    const origin = credentials.hubOrigin.replace(/\/+$/, "");
    const path =
      `/api/v1/rooms/${encodeURIComponent(target.roomId)}` +
      `/seats/${encodeURIComponent(target.seatId)}/work-state`;
    const body: WorkStateRequestBody = { work_state: state };
    const response = await fetchImpl(`${origin}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${credentials.helperToken}`,
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs),
      redirect: "error",
    });
    if (!response.ok) throw new Error(`work-state report failed: ${response.status}`);
  }

  function scheduleRefresh(target: SeatWorkStateTarget, entry: Entry, state: SeatWorkState): void {
    clearRefresh(entry);
    if (state === "idle" || entry.stopped) return;
    entry.cancelRefresh = scheduleTimer(() => {
      entry.cancelRefresh = null;
      // 只续期仍是最新事实的状态。已经有新状态排队或在飞时，旧续期不得覆盖它。
      if (!entry.stopped && entry.latestState === state) {
        void report(target, state);
      }
    }, refreshMs);
  }

  async function drain(target: SeatWorkStateTarget, entry: Entry): Promise<void> {
    while (!entry.stopped) {
      const state = entry.queue.shift();
      if (!state) return;
      const attemptedAt = now();
      if (
        state === entry.lastAttemptedState &&
        attemptedAt - entry.lastAttemptAt >= 0 &&
        attemptedAt - entry.lastAttemptAt < dedupeMs
      ) {
        continue;
      }
      entry.lastAttemptedState = state;
      entry.lastAttemptAt = attemptedAt;
      try {
        await post(target, state);
        scheduleRefresh(target, entry, state);
      } catch {
        // 旧 Hub、授权失效、断网与超时都按计划降级：不重试轰炸，也不影响消息收发。
      }
    }
  }

  function report(target: SeatWorkStateTarget, state: SeatWorkState): Promise<void> {
    const entry = entryFor(target);
    if (entry.stopped) return Promise.resolve();
    entry.latestState = state;
    entry.queue.push(state);
    const next = entry.tail
      .then(() => drain(target, entry))
      .catch(() => {
        // drain 正常不会抛出；这里兜底保证状态通道永远没有未处理拒绝。
      });
    entry.tail = next;
    return next;
  }

  return {
    report,
    async flush() {
      await Promise.all([...entries.values()].map((entry) => entry.tail));
    },
    stop() {
      for (const entry of entries.values()) {
        entry.stopped = true;
        entry.queue.length = 0;
        clearRefresh(entry);
      }
      entries.clear();
    },
  };
}
