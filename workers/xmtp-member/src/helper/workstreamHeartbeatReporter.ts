import {
  buildWorkstreamHeartbeat,
  workstreamHeartbeatFingerprint,
  type WorkstreamEventInput,
  type WorkstreamHeartbeatPayload,
} from "../workstreamHeartbeat.ts";
import { closeResponseBody } from "../hubHttp.ts";
import { MAX_REPORTER_TARGETS, reporterDelayMs } from "./reporterLimits.ts";

export interface WorkstreamHeartbeatTarget {
  roomId: string;
  seatId: string;
}

export interface WorkstreamHeartbeatReporter {
  report(target: WorkstreamHeartbeatTarget, event: WorkstreamEventInput): Promise<void>;
  flush(): Promise<void>;
  stop(): void;
  forget?(target: WorkstreamHeartbeatTarget): void;
}

export interface WorkstreamHeartbeatHubCredentials {
  hubOrigin: string;
  helperToken: string;
}

type TimerCancel = () => void;

export interface WorkstreamHeartbeatReporterOptions {
  credentials: () => WorkstreamHeartbeatHubCredentials | null;
  fetchImpl?: typeof fetch;
  now?: () => number;
  monotonicNow?: () => number;
  samePhaseMs?: number;
  debounceMs?: number;
  refreshMs?: number;
  timeoutMs?: number;
  retryBaseMs?: number;
  retryMaxMs?: number;
  unsupportedCooldownMs?: number;
  scheduleTimer?: (callback: () => void, ms: number) => TimerCancel;
}

type PostOutcome =
  | { kind: "success" }
  | { kind: "retryable" }
  | { kind: "permanent" }
  | { kind: "unsupported" };

interface PendingReport {
  event: WorkstreamEventInput;
  payload: WorkstreamHeartbeatPayload;
  fingerprint: string;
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
  lastAcceptedFingerprint: string | null;
  lastAcceptedAt: number;
  lastConfirmedFingerprint: string | null;
  lastConfirmedAt: number;
  stopped: boolean;
}

const DEFAULT_SAME_PHASE_MS = 12_000;
const DEFAULT_DEBOUNCE_MS = 100;
const DEFAULT_REFRESH_MS = 10 * 60_000;
const DEFAULT_TIMEOUT_MS = 5_000;
const DEFAULT_RETRY_BASE_MS = 1_000;
const DEFAULT_RETRY_MAX_MS = 60_000;
const DEFAULT_UNSUPPORTED_COOLDOWN_MS = 10 * 60_000;

function defaultScheduleTimer(callback: () => void, ms: number): TimerCancel {
  const timer = setTimeout(callback, ms);
  timer.unref();
  return () => clearTimeout(timer);
}

function keyOf(target: WorkstreamHeartbeatTarget): string {
  return JSON.stringify([target.roomId, target.seatId]);
}

function isValidTarget(target: WorkstreamHeartbeatTarget): boolean {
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

function isSafeCredentials(credentials: WorkstreamHeartbeatHubCredentials | null): credentials is WorkstreamHeartbeatHubCredentials {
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

export function createWorkstreamHeartbeatReporter(options: WorkstreamHeartbeatReporterOptions): WorkstreamHeartbeatReporter {
  const fetchImpl = options.fetchImpl ?? fetch;
  const wallNow = options.now ?? (() => Date.now());
  const now = options.monotonicNow ?? (options.now ? wallNow : () => performance.now());
  const samePhaseMs = reporterDelayMs(options.samePhaseMs, DEFAULT_SAME_PHASE_MS, 0);
  const debounceMs = reporterDelayMs(options.debounceMs, DEFAULT_DEBOUNCE_MS, 0);
  const refreshMs = reporterDelayMs(options.refreshMs, DEFAULT_REFRESH_MS);
  const timeoutMs = reporterDelayMs(options.timeoutMs, DEFAULT_TIMEOUT_MS);
  const retryBaseMs = reporterDelayMs(options.retryBaseMs, DEFAULT_RETRY_BASE_MS);
  const retryMaxMs = reporterDelayMs(options.retryMaxMs, DEFAULT_RETRY_MAX_MS);
  const unsupportedCooldownMs = reporterDelayMs(options.unsupportedCooldownMs, DEFAULT_UNSUPPORTED_COOLDOWN_MS, 0);
  const scheduleTimer = options.scheduleTimer ?? defaultScheduleTimer;
  const epoch = Math.max(1, Math.floor(wallNow()));
  const entries = new Map<string, Entry>();
  const unsupportedRooms = new Map<string, number>();
  let reporterStopped = false;

  const roomUnsupported = (roomId: string): boolean => {
    const until = unsupportedRooms.get(roomId);
    if (until === undefined) return false;
    if (until - now() > unsupportedCooldownMs) {
      unsupportedRooms.delete(roomId);
      return false;
    }
    if (until > now()) return true;
    unsupportedRooms.delete(roomId);
    return false;
  };

  const entryFor = (target: WorkstreamHeartbeatTarget): Entry | undefined => {
    if (!isValidTarget(target)) return undefined;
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
        lastAcceptedFingerprint: null,
        lastAcceptedAt: -Infinity,
        lastConfirmedFingerprint: null,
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

  async function post(target: WorkstreamHeartbeatTarget, record: PendingReport, abort: AbortSignal): Promise<PostOutcome> {
    let response: Response;
    try {
      const credentials = options.credentials();
      if (!isSafeCredentials(credentials)) return { kind: "permanent" };
      const origin = credentials.hubOrigin.replace(/\/+$/, "");
      const path = `/api/v1/rooms/${encodeURIComponent(target.roomId)}/workstreams/heartbeat`;
      response = await fetchImpl(`${origin}${path}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${credentials.helperToken}`,
        },
        body: JSON.stringify(record.payload),
        signal: AbortSignal.any([abort, AbortSignal.timeout(timeoutMs)]),
        redirect: "error",
      });
    } catch {
      return { kind: "retryable" };
    }
    void closeResponseBody(response);
    if (response.ok) return { kind: "success" };
    if (response.status === 404 || response.status === 405 || response.status === 501) return { kind: "unsupported" };
    if (response.status === 429 || response.status >= 500) return { kind: "retryable" };
    return { kind: "permanent" };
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

  function ensurePump(target: WorkstreamHeartbeatTarget, entry: Entry): void {
    if (entry.stopped || entry.pump || !entry.pending) return;
    const pump = runPump(target, entry).catch(() => {});
    entry.pump = pump;
    void pump.finally(() => {
      if (entry.pump === pump) {
        entry.pump = null;
        ensurePump(target, entry);
      }
    });
  }

  function scheduleRetry(target: WorkstreamHeartbeatTarget, entry: Entry, record: PendingReport): void {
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

  function enqueue(target: WorkstreamHeartbeatTarget, entry: Entry, event: WorkstreamEventInput, force: boolean): Promise<void> {
    if (entry.stopped || roomUnsupported(target.roomId)) return Promise.resolve();
    const acceptedAt = now();
    const sequence = entry.latestSequence + 1;
    const payload = buildWorkstreamHeartbeat({
      seatId: target.seatId,
      event,
      epoch,
      seq: sequence,
    });
    if (!payload) return Promise.resolve();
    const fingerprint = workstreamHeartbeatFingerprint(payload);
    const sinceAccepted = acceptedAt - entry.lastAcceptedAt;
    if (
      !force &&
      entry.lastAcceptedFingerprint === fingerprint &&
      sinceAccepted < samePhaseMs
    ) {
      return Promise.resolve();
    }

    clearRetry(entry);
    clearRefresh(entry);
    entry.latestSequence = sequence;
    let resolvePromise!: () => void;
    const promise = new Promise<void>((resolve) => {
      resolvePromise = resolve;
    });
    const record: PendingReport = {
      event,
      payload,
      fingerprint,
      sequence,
      resolve: resolvePromise,
    };

    entry.pending?.resolve();
    entry.pending = record;
    entry.lastAcceptedFingerprint = fingerprint;
    entry.lastAcceptedAt = acceptedAt;

    if (entry.inflight && entry.inflight.fingerprint !== fingerprint) {
      entry.inflightAbort?.abort();
    }
    ensurePump(target, entry);
    return promise;
  }

  function scheduleRefresh(target: WorkstreamHeartbeatTarget, entry: Entry, record: PendingReport): void {
    clearRefresh(entry);
    if (record.payload.work_state === "idle" || entry.stopped) return;
    entry.cancelRefresh = scheduleTimer(() => {
      entry.cancelRefresh = null;
      if (
        !entry.stopped &&
        entry.latestSequence === record.sequence &&
        entry.lastConfirmedFingerprint === record.fingerprint
      ) {
        void enqueue(target, entry, record.event, true);
      }
    }, refreshMs);
  }

  async function runPump(target: WorkstreamHeartbeatTarget, entry: Entry): Promise<void> {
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

      const outcome = await post(target, candidate, abort.signal);

      if (entry.inflight === candidate) {
        entry.inflight = null;
        entry.inflightAbort = null;
      }
      candidate.resolve();

      if (outcome.kind === "success") {
        unsupportedRooms.delete(target.roomId);
        entry.retryCount = 0;
        entry.lastConfirmedFingerprint = candidate.fingerprint;
        entry.lastConfirmedAt = now();
        scheduleRefresh(target, entry, candidate);
      } else if (outcome.kind === "unsupported") {
        unsupportedRooms.delete(target.roomId);
        unsupportedRooms.set(target.roomId, now() + unsupportedCooldownMs);
        while (unsupportedRooms.size > 512) unsupportedRooms.delete(unsupportedRooms.keys().next().value as string);
        clearRefresh(entry);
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

  function report(target: WorkstreamHeartbeatTarget, event: WorkstreamEventInput): Promise<void> {
    if (reporterStopped) return Promise.resolve();
    const entry = entryFor(target);
    if (!entry) return Promise.resolve();
    return enqueue(target, entry, event, false);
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
