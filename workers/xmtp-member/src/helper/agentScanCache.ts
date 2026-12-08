import type { LocalAgent } from "./types.ts";

const DEFAULT_AGENT_SCAN_TTL_MS = 5 * 60_000;

export interface AgentScanEvent {
  generation: number;
  durationMs: number;
  status: "ok" | "error";
  agentCount?: number;
}

export interface AgentScanCacheOptions {
  scan: () => Promise<LocalAgent[]>;
  ttlMs?: number;
  now?: () => number;
  onScan?: (event: AgentScanEvent) => void;
}

export interface AgentScanCache {
  read: () => Promise<LocalAgent[]>;
  refresh: () => Promise<LocalAgent[]>;
  invalidate: () => void;
  warm: () => void;
}

interface Snapshot {
  agents: LocalAgent[];
  completedAt: number;
  generation: number;
}

interface InFlightScan {
  generation: number;
  promise: Promise<LocalAgent[]>;
}

export function createAgentScanCache(options: AgentScanCacheOptions): AgentScanCache {
  const ttlMs = options.ttlMs ?? DEFAULT_AGENT_SCAN_TTL_MS;
  if (!Number.isFinite(ttlMs) || ttlMs < 0) throw new Error("invalid_agent_scan_ttl");
  const now = options.now ?? (() => performance.now());
  let generation = 0;
  let snapshot: Snapshot | null = null;
  let inFlight: InFlightScan | null = null;

  const emit = (event: AgentScanEvent): void => {
    try {
      options.onScan?.(event);
    } catch {
    }
  };

  const startScan = (): Promise<LocalAgent[]> => {
    if (inFlight) {
      if (inFlight.generation === generation) return inFlight.promise;
      return inFlight.promise.then(
        () => startScan(),
        () => startScan()
      );
    }

    const scanGeneration = generation;
    const promise = (async () => {
      const startedAt = now();
      try {
        const agents = await options.scan();
        if (scanGeneration === generation) {
          snapshot = { agents, completedAt: now(), generation: scanGeneration };
        }
        emit({
          generation: scanGeneration,
          durationMs: Math.max(0, now() - startedAt),
          status: "ok",
          agentCount: agents.length,
        });
        return agents;
      } catch (err) {
        emit({
          generation: scanGeneration,
          durationMs: Math.max(0, now() - startedAt),
          status: "error",
        });
        throw err;
      }
    })();

    const current: InFlightScan = { generation: scanGeneration, promise };
    inFlight = current;
    void promise
      .finally(() => {
        if (inFlight === current) inFlight = null;
      })
      .catch(() => {});
    return promise;
  };

  return {
    async read() {
      if (!snapshot) return startScan();
      if (now() - snapshot.completedAt < ttlMs) return snapshot.agents;
      void startScan().catch(() => {});
      return snapshot.agents;
    },
    refresh() {
      return startScan();
    },
    invalidate() {
      generation += 1;
      snapshot = null;
    },
    warm() {
      void startScan().catch(() => {});
    },
  };
}
