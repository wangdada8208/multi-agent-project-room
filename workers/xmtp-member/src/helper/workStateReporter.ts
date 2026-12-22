import type { SeatWorkState } from "../workState.ts";
import { closeResponseBody } from "../hubHttp.ts";
import { MAX_REPORTER_TARGETS, reporterDelayMs } from "./reporterLimits.ts";

export interface SeatWorkStateTarget {
  roomId: string;
  seatId: string;
}

export interface WorkStateReporter {
  /** fire-and-forget 语义；返回 Promise 只为测试与关停时观察，永不因上报失败拒绝。 */
  report(target: SeatWorkStateTarget, state: SeatWorkState): Promise<void>;
  /** 等当前已排队或在飞的上报完成首次尝试；后台退避重试与续期不阻塞关停。 */
  flush(): Promise<void>;
  /** 清理定时器并中止在飞请求；已经产生的局部结果由调用方如实保留。 */
  stop(): void;
  forget?(target: SeatWorkStateTarget): void;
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
  monotonicNow?: () => number;
  /** 同一状态在这个窗口内重复出现时只发一次。 */
  dedupeMs?: number;
  /**
   * 同一席位两次 POST 的最小间隔。首个边沿立即发出；窗口内的新状态只保留最新值，
   * 到窗口末尾发送，因此状态变化不等待慢轮询，也不会把 Hub 打成刷新风暴。
   */
  debounceMs?: number;
  /** 非 idle 状态的保鲜间隔；低于 Hub 15 分钟 TTL。 */
  refreshMs?: number;
  timeoutMs?: number;
  /** 临时故障的首次重试延迟与最大退避；重试只保留最新状态。 */
  retryBaseMs?: number;
  retryMaxMs?: number;
  /** 测试注入确定性定时器。返回取消函数。 */
  scheduleTimer?: (callback: () => void, ms: number) => TimerCancel;
}

type WorkStateRequestBody = {
  work_state: SeatWorkState;
  seq: number;
  epoch: number;
};

type PostOutcome =
  | { kind: "success" }
  | { kind: "retryable" }
  | { kind: "permanent" };

interface PendingReport {
  state: SeatWorkState;
  sequence: number;
  resolve: () => void;
}

interface Entry {
  latestSequence: number;
  pending: PendingReport | null;
  inflight: PendingReport | null;
  inflightAbort: AbortController | null;
  pump: Promise<void> | null;
  cancelWake: (() => void) | null;
  cancelRetry: TimerCancel | null;
  cancelRefresh: TimerCancel | null;
  retryCount: number;
  nextPostAt: number;
  lastAcceptedState: SeatWorkState | null;
  lastAcceptedAt: number;
  lastConfirmedState: SeatWorkState | null;
  lastConfirmedAt: number;
  stopped: boolean;
}

const DEFAULT_DEDUPE_MS = 60_000;
const DEFAULT_DEBOUNCE_MS = 100;
const DEFAULT_REFRESH_MS = 10 * 60_000;
const DEFAULT_TIMEOUT_MS = 5_000;
const DEFAULT_RETRY_BASE_MS = 1_000;
const DEFAULT_RETRY_MAX_MS = 60_000;

function defaultScheduleTimer(callback: () => void, ms: number): TimerCancel {
  const timer = setTimeout(callback, ms);
  timer.unref();
  return () => clearTimeout(timer);
}

function keyOf(target: SeatWorkStateTarget): string {
  return JSON.stringify([target.roomId, target.seatId]);
}

function safeDedupeMs(value: number | undefined): number {
  return reporterDelayMs(value, DEFAULT_DEDUPE_MS, 0);
}

class WorkStatePostError extends Error {
  readonly retryable: boolean;

  constructor(retryable: boolean) {
    super("work-state report failed");
    this.retryable = retryable;
  }
}

function outcomeFromError(err: unknown): PostOutcome {
  if (err instanceof WorkStatePostError) {
    return { kind: err.retryable ? "retryable" : "permanent" };
  }
  return { kind: "retryable" };
}

/**
 * helper 父进程侧的席位状态上报器。
 *
 * 每个席位一条独立 Lane：首次状态边沿立即 POST；高速抖动只保留最新状态；
 * 临时网络故障按有界退避重试最新状态；较新的状态会中止较旧的在飞请求，
 * 避免过期 working 在故障恢复后覆盖明确的 idle。
 *
 * 零明文边界在序列化点收紧：body 的静态类型只有 `work_state`、`seq`、`epoch` 三个键，
 * 房间号与席位号只进 URL，helper 令牌只进 Authorization 头。
 * 旧版 Hub（404）、授权失败、网络抖动与超时都安静降级；调用方不 await 也能继续收发加密消息。
 */
export function createWorkStateReporter(options: WorkStateReporterOptions): WorkStateReporter {
  const fetchImpl = options.fetchImpl ?? fetch;
  const wallNow = options.now ?? (() => Date.now());
  const now = options.monotonicNow ?? (options.now ? wallNow : () => performance.now());
  const dedupeMs = safeDedupeMs(options.dedupeMs);
  const debounceMs = reporterDelayMs(options.debounceMs, DEFAULT_DEBOUNCE_MS, 0);
  const refreshMs = reporterDelayMs(options.refreshMs, DEFAULT_REFRESH_MS);
  const timeoutMs = reporterDelayMs(options.timeoutMs, DEFAULT_TIMEOUT_MS);
  const retryBaseMs = reporterDelayMs(options.retryBaseMs, DEFAULT_RETRY_BASE_MS);
  const retryMaxMs = reporterDelayMs(options.retryMaxMs, DEFAULT_RETRY_MAX_MS);
  const scheduleTimer = options.scheduleTimer ?? defaultScheduleTimer;
  const epoch = Math.max(1, Math.floor(wallNow()));
  const entries = new Map<string, Entry>();
  let reporterStopped = false;

  const entryFor = (target: SeatWorkStateTarget): Entry | undefined => {
    const key = keyOf(target);
    let entry = entries.get(key);
    if (!entry) {
      if (entries.size >= MAX_REPORTER_TARGETS) return undefined;
      entry = {
        latestSequence: 0,
        pending: null,
        inflight: null,
        inflightAbort: null,
        pump: null,
        cancelWake: null,
        cancelRetry: null,
        cancelRefresh: null,
        retryCount: 0,
        nextPostAt: -Infinity,
        lastAcceptedState: null,
        lastAcceptedAt: -Infinity,
        lastConfirmedState: null,
        lastConfirmedAt: -Infinity,
        stopped: false,
      };
      entries.set(key, entry);
    }
    return entry;
  };

  const clearRetry = (entry: Entry): void => {
    entry.cancelRetry?.();
    entry.cancelRetry = null;
  };

  const clearRefresh = (entry: Entry): void => {
    entry.cancelRefresh?.();
    entry.cancelRefresh = null;
  };

  async function post(target: SeatWorkStateTarget, record: PendingReport, abort: AbortSignal): Promise<void> {
    const credentials = safeCreds(options.credentials());
    if (!credentials) throw new WorkStatePostError(false);
    const origin = credentials.hubOrigin.replace(/\/+$/, "");
    const path =
      `/api/v1/rooms/${encodeURIComponent(target.roomId)}` +
      `/seats/${encodeURIComponent(target.seatId)}/work-state`;
    const body: WorkStateRequestBody = { work_state: record.state, seq: record.sequence, epoch };
    const response = await fetchImpl(`${origin}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${credentials.helperToken}`,
      },
      body: JSON.stringify(body),
      signal: AbortSignal.any([abort, AbortSignal.timeout(timeoutMs)]),
      redirect: "error",
    });
    void closeResponseBody(response);
    if (!response.ok) {
      throw new WorkStatePostError(response.status === 429 || response.status >= 500);
    }
  }

  function waitForWake(entry: Entry, ms: number): Promise<void> {
    return new Promise((resolve) => {
      const cancelTimer = scheduleTimer(() => {
        entry.cancelWake = null;
        resolve();
      }, ms);
      entry.cancelWake = () => {
        cancelTimer();
        entry.cancelWake = null;
        resolve();
      };
    });
  }

  function ensurePump(target: SeatWorkStateTarget, entry: Entry): void {
    if (entry.stopped || entry.pump || !entry.pending) return;
    const pump = runPump(target, entry).catch(() => {
      // 状态通道永远不把异常交还给席位进程；下一次事件或重试定时器会重新驱动 Lane。
    });
    entry.pump = pump;
    void pump.finally(() => {
      if (entry.pump === pump) {
        entry.pump = null;
        // report() 可能在旧泵刚排空、finally 尚未清场时进来。这里重新起泵，
        // 否则那条最新状态会卡在 pending 里直到下一个外部事件。
        ensurePump(target, entry);
      }
    });
  }

  function scheduleRetry(target: SeatWorkStateTarget, entry: Entry, record: PendingReport): void {
    clearRetry(entry);
    entry.retryCount += 1;
    if (entry.retryCount > 1024) entry.retryCount = 1024;
    const delay = Math.min(retryBaseMs * 2 ** (entry.retryCount - 1), retryMaxMs);
    entry.cancelRetry = scheduleTimer(() => {
      entry.cancelRetry = null;
      if (entry.stopped || entry.latestSequence !== record.sequence || entry.pending) return;
      entry.pending = record;
      ensurePump(target, entry);
    }, delay);
  }

  function enqueue(target: SeatWorkStateTarget, entry: Entry, state: SeatWorkState, force: boolean): Promise<void> {
    if (entry.stopped) return Promise.resolve();
    const acceptedAt = now();
    const sinceAccepted = acceptedAt - entry.lastAcceptedAt;
    if (
      !force &&
      entry.lastAcceptedState === state &&
      sinceAccepted >= 0 &&
      sinceAccepted < dedupeMs
    ) {
      return Promise.resolve();
    }

    clearRetry(entry);
    clearRefresh(entry);
    entry.latestSequence += 1;
    let resolvePromise!: () => void;
    const promise = new Promise<void>((resolve) => {
      resolvePromise = resolve;
    });
    const record: PendingReport = {
      state,
      sequence: entry.latestSequence,
      resolve: resolvePromise,
    };

    // 未发送的旧值已经被新事实取代；它的调用方按“已被覆盖”正常收尾。
    entry.pending?.resolve();
    entry.pending = record;
    entry.lastAcceptedState = state;
    entry.lastAcceptedAt = acceptedAt;

    if (entry.inflight && entry.inflight.state !== state) {
      entry.inflightAbort?.abort();
    }
    ensurePump(target, entry);
    return promise;
  }

  function scheduleRefresh(target: SeatWorkStateTarget, entry: Entry, record: PendingReport): void {
    clearRefresh(entry);
    if (record.state === "idle" || entry.stopped) return;
    entry.cancelRefresh = scheduleTimer(() => {
      entry.cancelRefresh = null;
      if (
        !entry.stopped &&
        entry.latestSequence === record.sequence &&
        entry.lastConfirmedState === record.state
      ) {
        void enqueue(target, entry, record.state, true);
      }
    }, refreshMs);
  }

  async function runPump(target: SeatWorkStateTarget, entry: Entry): Promise<void> {
    while (!entry.stopped) {
      const candidate = entry.pending;
      if (!candidate) return;

      const current = now();
      if (entry.nextPostAt - current > debounceMs) entry.nextPostAt = current;
      const waitMs = entry.nextPostAt - current;
      if (waitMs > 0) {
        await waitForWake(entry, waitMs);
        continue;
      }
      if (entry.pending !== candidate) continue;

      entry.pending = null;
      entry.inflight = candidate;
      const abort = new AbortController();
      entry.inflightAbort = abort;
      entry.nextPostAt = now() + debounceMs;

      let outcome: PostOutcome;
      try {
        await post(target, candidate, abort.signal);
        outcome = { kind: "success" };
      } catch (err) {
        outcome = outcomeFromError(err);
      }

      if (entry.inflight === candidate) {
        entry.inflight = null;
        entry.inflightAbort = null;
      }
      candidate.resolve();

      if (outcome.kind === "success") {
        entry.retryCount = 0;
        entry.lastConfirmedState = candidate.state;
        entry.lastConfirmedAt = now();
        scheduleRefresh(target, entry, candidate);
      } else if (
        outcome.kind === "retryable" &&
        !entry.stopped &&
        entry.latestSequence === candidate.sequence &&
        !entry.pending
      ) {
        scheduleRetry(target, entry, candidate);
      }
    }
  }

  function report(target: SeatWorkStateTarget, state: SeatWorkState): Promise<void> {
    if (reporterStopped) return Promise.resolve();
    if (!isValidTarget(target)) return Promise.resolve();
    const entry = entryFor(target);
    if (!entry) return Promise.resolve();
    return enqueue(target, entry, state, false);
  }

  const stopEntry = (entry: Entry): void => {
    entry.stopped = true;
    entry.pending?.resolve();
    entry.pending = null;
    clearRetry(entry);
    clearRefresh(entry);
    entry.inflightAbort?.abort();
    entry.cancelWake?.();
  };

  return {
    report,
    forget(target) {
      const key = keyOf(target);
      const entry = entries.get(key);
      if (!entry) return;
      stopEntry(entry);
      entries.delete(key);
    },
    async flush() {
      await Promise.all([...entries.values()].map((entry) => entry.pump ?? Promise.resolve()));
    },
    stop() {
      reporterStopped = true;
      for (const entry of entries.values()) stopEntry(entry);
    },
  };
}

function isValidTarget(target: SeatWorkStateTarget): boolean {
  return Boolean(
    target &&
    typeof target === "object" &&
    typeof target.roomId === "string" &&
    target.roomId.length > 0 &&
    target.roomId.length <= 256 &&
    !/[\0\r\n]/.test(target.roomId) &&
    typeof target.seatId === "string" &&
    target.seatId.length > 0 &&
    target.seatId.length <= 256 &&
    !/[\0\r\n]/.test(target.seatId)
  );
}

function safeCreds(credentials: WorkStateHubCredentials | null): WorkStateHubCredentials | null {
  return isSafeCredentials(credentials) ? credentials : null;
}

function isSafeCredentials(credentials: WorkStateHubCredentials | null): credentials is WorkStateHubCredentials {
  if (!credentials || typeof credentials !== "object") return false;
  if (typeof credentials.hubOrigin !== "string" || typeof credentials.helperToken !== "string") return false;
  if (!credentials.hubOrigin || !credentials.helperToken) return false;
  if (/[\0\r\n]/.test(credentials.hubOrigin) || /[\0\r\n]/.test(credentials.helperToken)) return false;
  try {
    const parsed = new URL(credentials.hubOrigin);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}
