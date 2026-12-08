export interface StreamRestartOptions {
  baseDelayMs?: number;
  capDelayMs?: number;
}

/** 指数退避加 50%–100% 区间抖动；返回值永远不超过 capDelayMs。 */
export function streamRestartDelayMs(
  failure: number,
  random: () => number = Math.random,
  options: StreamRestartOptions = {}
): number {
  const base = options.baseDelayMs ?? 1_000;
  const cap = options.capDelayMs ?? 30_000;
  const exponential = Math.min(cap, base * 2 ** Math.max(0, failure - 1));
  const jitter = 0.5 + Math.min(0.999999, Math.max(0, random())) * 0.5;
  return Math.max(1, Math.floor(exponential * jitter));
}

export interface StreamRestartSupervisorDeps extends StreamRestartOptions {
  start: () => Promise<void>;
  stop: () => Promise<void>;
  isStopped: () => boolean;
  random?: () => number;
  sleep?: (ms: number) => Promise<void>;
  stableMs?: number;
  onStopFailure?: () => void;
}

/**
 * 包住 XMTP stream 的重启决策。SDK 自己也会恢复流；出现流错误时先停止旧实例，
 * 后续重启只由这里按指数退避、抖动和上限串行执行，避免双层重试叠加成密集重连。
 */
export function createStreamRestartSupervisor(deps: StreamRestartSupervisorDeps) {
  const random = deps.random ?? Math.random;
  const stableMs = deps.stableMs ?? 60_000;
  let failures = 0;
  let current: Promise<void> | null = null;
  let queued = false;
  let inStart = false;
  let stopped = false;
  let stableTimer: NodeJS.Timeout | undefined;
  let cancelSleep: (() => void) | undefined;

  const armStableReset = () => {
    if (stableTimer) clearTimeout(stableTimer);
    stableTimer = setTimeout(() => {
      failures = 0;
    }, stableMs);
    stableTimer.unref();
  };

  const restartOnce = async () => {
    failures += 1;
    inStart = false;
    let stopFailed = false;
    await deps.stop().catch(() => {
      stopFailed = true;
      deps.onStopFailure?.();
    });
    const delay = streamRestartDelayMs(failures, random, deps);
    if (deps.sleep) {
      await deps.sleep(delay);
    } else {
      await new Promise<void>((resolve) => {
        const timer = setTimeout(resolve, delay);
        cancelSleep = () => {
          clearTimeout(timer);
          resolve();
        };
      });
      cancelSleep = undefined;
    }
    if (stopped || deps.isStopped()) return;
    if (stopFailed) {
      // 旧流没有确认停止时不得并起新流；按同一退避节奏重试 stop。
      if (!stopped && !deps.isStopped()) queued = true;
      return;
    }
    inStart = true;
    let startFailed = false;
    try {
      await deps.start().catch(() => {
        startFailed = true;
      });
    } finally {
      inStart = false;
    }
    if (startFailed) {
      // start 在流建立前失败时不会再发出 stream error；由监督器自己继续按退避重试。
      if (!stopped && !deps.isStopped()) queued = true;
      return;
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
      if (stableTimer) clearTimeout(stableTimer);
      cancelSleep?.();
    },
    failures(): number {
      return failures;
    },
  };
}
