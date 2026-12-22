import { AsyncLocalStorage } from "node:async_hooks";
import type { CloudSeatPoller } from "../helper/cloudSeat.ts";

export interface SeatLease {
  lifetime: AbortController;
  operation: AsyncLocalStorage<AbortSignal>;
  approvals: Set<Promise<unknown>>;
  seatSignal: () => AbortSignal;
  operationSignal: () => AbortSignal;
  seatUnavailable: () => boolean;
  guardedFetch: typeof fetch;
  setPoller: (poller: CloudSeatPoller | undefined) => void;
  poller: () => CloudSeatPoller | undefined;
  stopping: () => boolean;
  markStopping: () => void;
}

/**
 * 授权租约与执行取消边界。未验证的托管席位一开始就是 stale lease；
 * 停机后所有新动作走 lifetime，已登记审批仍作为同一批收尾等待。
 */
export function createSeatLease(managedSeatId: string): SeatLease {
  managedSeatId = typeof managedSeatId === "string" ? managedSeatId.trim() : "";
  const lifetime = new AbortController();
  const unverified = AbortSignal.abort(new DOMException("stale_lease", "AbortError"));
  const operation = new AsyncLocalStorage<AbortSignal>();
  const approvals = new Set<Promise<unknown>>();
  let seatPoller: CloudSeatPoller | undefined;
  let stopping = false;
  const seatSignal = () => stopping ? lifetime.signal
    : managedSeatId ? seatPoller?.signal() ?? unverified : lifetime.signal;
  const operationSignal = () => operation.getStore() ?? seatSignal();
  const seatUnavailable = () => seatSignal().aborted;
  const guardedFetch: typeof fetch = (input, init) => {
    if (stopping) lifetime.signal.throwIfAborted();
    if (init?.signal === undefined && input instanceof Request) init = { ...init, signal: input.signal };
    const current = seatSignal();
    current.throwIfAborted();
    if (managedSeatId || operation.getStore() && operation.getStore() !== current) {
      const signals = [current, lifetime.signal];
      if (init?.signal) signals.push(init.signal);
      init = { ...init, signal: AbortSignal.any(signals) };
    }
    const signal = operationSignal();
    signal.throwIfAborted();
    return fetch(input, { ...init, signal: init?.signal ? AbortSignal.any([signal, init.signal]) : signal });
  };
  return {
    lifetime,
    operation,
    approvals,
    seatSignal,
    operationSignal: () => stopping ? lifetime.signal : operationSignal(),
    seatUnavailable,
    guardedFetch,
    setPoller: (poller) => {
      if (stopping) {
        try { poller?.stop(); } catch { /* ignore late poller stop failure */ }
        return;
      }
      seatPoller = poller;
    },
    poller: () => seatPoller,
    stopping: () => stopping,
    markStopping: () => {
      stopping = true;
      lifetime.abort();
    },
  };
}
