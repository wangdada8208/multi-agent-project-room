export interface StreamRestartOptions {
  baseDelayMs?: number;
  capDelayMs?: number;
}

const MAX_TIMER_DELAY_MS = 2_147_483_647;
export const MAX_STREAM_RESTART_FAILURES = 1_024;

function restartJitterUnit(raw: number): number {
  return Number.isFinite(raw) ? Math.min(0.999999, Math.max(0, raw)) : 0.5;
}

/** 指数退避加 50%–100% 区间抖动；返回值永远不超过 capDelayMs。 */
export function streamRestartDelayMs(
  failure: number,
  random: () => number = Math.random,
  options: StreamRestartOptions = {}
): number {
  failure = Number.isFinite(failure) ? Math.max(1, failure) : 1;
  options = options && typeof options === "object" ? options : {};
  const baseInput = options.baseDelayMs ?? 1_000;
  const capInput = options.capDelayMs ?? 30_000;
  const base = Number.isFinite(baseInput) && baseInput > 0 ? baseInput : 1;
  const cap = Number.isFinite(capInput) && capInput >= 1 ? capInput : Math.max(1, base);
  random = typeof random === "function" ? random : () => 0.5;
  let rawRandom = 0.5;
  try {
    rawRandom = random();
  } catch {
    rawRandom = 0.5;
  }
  const exponential = Math.min(cap, base * 2 ** Math.max(0, failure - 1));
  const jitter = 0.5 + restartJitterUnit(rawRandom) * 0.5;
  if (exponential <= MAX_TIMER_DELAY_MS) {
    return Math.max(1, Math.floor(exponential * jitter));
  }
  return Math.max(1, Math.floor(MAX_TIMER_DELAY_MS * jitter));
}

interface StreamRestartSupervisorDeps extends StreamRestartOptions {
  start: () => Promise<void>;
  stop: () => Promise<void>;
  isStopped: () => boolean;
  random?: () => number;
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
  stableMs?: number;
  onStopFailure?: () => void;
  onStarted?: () => void;
}

/**
 * 包住 XMTP stream 的重启决策。SDK 自己也会恢复流；出现流错误时先停止旧实例，
 * 后续重启只由这里按指数退避、抖动和上限串行执行，避免双层重试叠加成密集重连。
 */
export function createStreamRestartSupervisor(deps: StreamRestartSupervisorDeps) {
  const random = deps.random ?? Math.random;
  const notifyStopFailure = () => {
    try {
      deps.onStopFailure?.();
    } catch {
      // 观测回调不得中断重启状态机。
    }
  };
  let failures = 0;
  let current: Promise<void> | null = null;
  let queued = false;
  let inStart = false;
  let stopped = false;
  let stableTimer: NodeJS.Timeout | undefined;
  let cancelSleep: (() => void) | undefined;
  const stopController = new AbortController();

  const waitBackoff = (ms: number) => new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms);
    cancelSleep = () => {
      clearTimeout(timer);
      resolve();
    };
  });

  const stableInput = deps.stableMs ?? 60_000;
  const stableMs = Number.isFinite(stableInput) && stableInput > 0
    ? Math.min(stableInput, 2_147_483_647)
    : 60_000;

  const armStableReset = () => {
    if (stopped || deps.isStopped()) return;
    if (stableTimer) clearTimeout(stableTimer);
    stableTimer = setTimeout(() => {
      failures = 0;
    }, stableMs);
    stableTimer.unref();
  };

  const restartOnce = async () => {
    failures += 1;
    failures = Math.min(failures, MAX_STREAM_RESTART_FAILURES);
    inStart = false;
    let stopFailed = false;
    try {
      await deps.stop().catch(() => {
        stopFailed = true;
        try {
          deps.onStopFailure?.();
        } catch {
          // 观测回调不得中断重启状态机；重复停止路径复用 notifyStopFailure。
        }
      });
    } catch {
      // stop 同步抛错（未及返回 Promise）同样计作停止失败，走既定延后重启。
      stopFailed = true;
      notifyStopFailure();
    }
    const delay = streamRestartDelayMs(failures, random, deps);
    if (stopped || deps.isStopped()) return;
    if (deps.sleep) {
      try {
        await Promise.race([
          deps.sleep(delay, stopController.signal),
          new Promise<void>((resolve) => {
            cancelSleep = resolve;
          }),
        ]);
      } catch {
        // 可注入 sleep 拒绝（如被中止）不得逃逸为未捕获拒绝；随后按 stopped 检查收口。
        if (stopped || deps.isStopped()) return;
        // 未被中止的 sleep 故障同样只观察不逃逸，但仍执行既定退避时长后继续重启。
        await waitBackoff(delay);
      }
      cancelSleep = undefined;
    } else {
      await waitBackoff(delay);
      cancelSleep = undefined;
    }
    if (stopped || deps.isStopped()) return;
    if (stopFailed) {
      if (!stopped && !deps.isStopped()) queued = true;
      return;
    }
    inStart = true;
    let startFailed = false;
    try {
      await deps.start().catch(() => {
        startFailed = true;
      });
    } catch {
      startFailed = true;
    } finally {
      inStart = false;
    }
    if (startFailed) {
      // start 在流建立前失败时不会再发出 stream error；由监督器自己继续按退避重试。
      if (!stopped && !deps.isStopped()) queued = true;
      return;
    }
    if (stopped || deps.isStopped()) {
      try {
        await deps.stop().catch(() => { notifyStopFailure(); });
      } catch { notifyStopFailure(); }
      return;
    }
    try {
      deps.onStarted?.();
    } catch {
      // 已启动钩子异常不得把成功重启变成未捕获拒绝。
    }
    armStableReset();
  };

  const run = async () => {
    do {
      queued = false;
      await restartOnce();
    } while (queued && !stopped && !deps.isStopped());
  };

  return {
    noteStreamError(): Promise<void> {
      if (stopped || deps.isStopped()) return Promise.resolve();
      if (current) {
        if (inStart) queued = true;
        return current;
      }
      current = run().finally(() => {
        current = null;
      });
      return current;
    },
    stop(): void {
      stopped = true;
      stopController.abort();
      if (stableTimer) clearTimeout(stableTimer);
      cancelSleep?.();
    },
    failures(): number {
      return failures;
    },
  };
}
