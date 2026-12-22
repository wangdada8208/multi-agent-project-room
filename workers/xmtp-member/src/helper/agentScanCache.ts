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

// 扫描结果只含标量字段的一层记录；浅拷贝每一项并新建数组，
// 使调用方拿到手的元素改动不会反写进缓存快照（反之扫描函数的原数组后续被改也不影响快照）。
export function createAgentScanCache(options: AgentScanCacheOptions): AgentScanCache {
  const ttlMs = options.ttlMs ?? DEFAULT_AGENT_SCAN_TTL_MS;
  if (!Number.isFinite(ttlMs) || ttlMs < 0) throw new Error("invalid_agent_scan_ttl");
  const rawNow = options.now ?? (() => performance.now());
  let lastNow = Number.NEGATIVE_INFINITY;
  const now = (): number => {
    let t: number;
    try {
      t = rawNow();
    } catch {
      return Number.NaN;
    }
    if (!Number.isFinite(t)) return Number.NaN;
    if (t < lastNow && snapshot) snapshot.completedAt = Number.NEGATIVE_INFINITY;
    lastNow = t;
    return t;
  };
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
      if (inFlight.generation === generation) return inFlight.promise.then((agents) => cloneAgents(agents));
      return inFlight.promise.then(
        () => startScan(),
        () => startScan()
      );
    }

    const scanGeneration = generation;
    const promise = (async () => {
      const startedAt = now();
      try {
        const result = await options.scan();
        const agents = cloneAgents(result);
        if (scanGeneration === generation) {
          snapshot = { agents, completedAt: now(), generation: scanGeneration };
        }
        emit({
          generation: scanGeneration,
          durationMs: safeDuration(startedAt, now()),
          status: "ok",
          agentCount: agents.length,
        });
        return cloneAgents(agents);
      } catch (err) {
        emit({
          generation: scanGeneration,
          durationMs: safeDuration(startedAt, now()),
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
    return promise.then((agents) => cloneAgents(agents));
  };

  return {
    async read() {
      if (!snapshot) return startScan();
      if (now() - snapshot.completedAt < ttlMs) return cloneAgents(snapshot.agents);
      void startScan().catch(() => {});
      return cloneAgents(snapshot.agents);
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

function safeDuration(startedAt: number, finishedAt: number): number {
  const elapsed = finishedAt - startedAt;
  return Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : 0;
}

function cloneAgents(agents: readonly LocalAgent[]): LocalAgent[] {
  if (!Array.isArray(agents)) throw new Error("invalid_agent_scan_result");
  agents = agents.filter((agent): agent is LocalAgent => !!agent && typeof agent === "object");
  return agents.map((agent) => ({ ...agent }));
}
