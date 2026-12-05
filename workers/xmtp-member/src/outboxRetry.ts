import { streamRestartDelayMs, type StreamRestartOptions } from "./runtime/streamRestart.ts";

export interface OutboxRetryPolicyDeps extends StreamRestartOptions {
  now?: () => number;
  random?: () => number;
}

/** 发件箱重试闸门：成功清零，失败按同一套有界指数退避延迟下一次网络尝试。 */
export class OutboxRetryPolicy {
  private failures = 0;
  private retryAt = 0;
  private readonly now: () => number;
  private readonly random: () => number;
  private readonly options: StreamRestartOptions;

  constructor(deps: OutboxRetryPolicyDeps = {}) {
    this.now = deps.now ?? Date.now;
    this.random = deps.random ?? Math.random;
    this.options = { baseDelayMs: deps.baseDelayMs, capDelayMs: deps.capDelayMs };
  }

  canRun(): boolean {
    return this.now() >= this.retryAt;
  }

  failure(): void {
    this.failures += 1;
    this.retryAt = this.now() + streamRestartDelayMs(this.failures, this.random, this.options);
  }

  success(): void {
    this.failures = 0;
    this.retryAt = 0;
  }

  nextRetryAt(): number {
    return this.retryAt;
  }
}
