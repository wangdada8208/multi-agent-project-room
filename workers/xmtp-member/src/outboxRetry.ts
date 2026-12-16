import { streamRestartDelayMs, type StreamRestartOptions } from "./runtime/streamRestart.ts";

export interface OutboxRetryPolicyDeps extends StreamRestartOptions {
  now?: () => number;
  random?: () => number;
}

function monotonicNow(raw: () => number): number {
  const value = raw();
  return Number.isFinite(value) ? value : 0;
}

/** 发件箱重试闸门：成功清零，失败按同一套有界指数退避延迟下一次网络尝试。 */
export class OutboxRetryPolicy {
  private failures = 0;
  private retryAt = 0;
  private readonly now: () => number;
  private readonly random: () => number;
  private readonly options: StreamRestartOptions;

  constructor(deps: OutboxRetryPolicyDeps = {}) {
    const rawNow = deps.now ?? (() => performance.now());
    let highWater = 0;
    this.now = () => {
      const current = monotonicNow(rawNow);
      if (current > highWater) highWater = current;
      return highWater;
    };
    this.random = deps.random ?? Math.random;
    this.options = { baseDelayMs: deps.baseDelayMs, capDelayMs: deps.capDelayMs };
  }

  canRun(): boolean {
    return this.now() >= this.retryAt;
  }

  failure(): void {
    this.failures += 1;
    const previous = this.retryAt;
    this.retryAt = this.now() + streamRestartDelayMs(this.failures, this.random, this.options);
    this.retryAt = Math.max(previous, this.retryAt);
  }

  success(): void {
    this.failures = 0;
    this.retryAt = 0;
  }

  nextRetryAt(): number {
    return this.retryAt;
  }
}
