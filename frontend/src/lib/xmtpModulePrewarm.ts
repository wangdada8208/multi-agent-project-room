import { prewarmXmtpModule } from "./xmtpLocalIdentity";
import {
  clampRoundedMs,
  isSafePrewarmNetworkType,
  isSlowEffectiveNetworkType,
  isValidUnlockProgressStage,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

export type XmtpPrewarmIntent = "none" | "focus" | "type" | "submit";

export type XmtpUnlockProgressStage = "opening" | "connecting" | "syncing" | "ready";
export type XmtpUnlockTerminalStatus = "failed" | "timeout" | "cancelled";
export type XmtpUnlockStageTerminalStatus = "completed" | XmtpUnlockTerminalStatus;
export type XmtpUnlockTimingOutcome = "in-progress" | "ready" | XmtpUnlockTerminalStatus;

export type XmtpUnlockStageMeasurement =
  | { stage: XmtpUnlockProgressStage; state: "not-started" }
  | { stage: XmtpUnlockProgressStage; state: "active"; elapsedMs: number }
  | { stage: XmtpUnlockProgressStage; state: XmtpUnlockStageTerminalStatus; durationMs: number };

export interface XmtpUnlockTimingSnapshot {
  outcome: XmtpUnlockTimingOutcome;
  totalElapsedMs: number;
  stages: readonly XmtpUnlockStageMeasurement[];
}

export interface XmtpUnlockDiagnosticNetwork {
  online: boolean;
  saveData: boolean;
  effectiveType: string | null;
}

export const XMTP_UNLOCK_STEPS: ReadonlyArray<{ id: XmtpUnlockProgressStage; label: string }> = [
  { id: "opening", label: "打开本地锁" },
  { id: "connecting", label: "连接私密房间" },
  { id: "syncing", label: "同步历史消息" },
  { id: "ready", label: "准备就绪，可以发消息" },
];

export interface XmtpNetworkSignal {
  online: boolean;
  saveData: boolean;
  effectiveType: string | null;
  narrowScreen: boolean;
  downlinkMbps: number | null;
}

const SLOW_EFFECTIVE_TYPES = new Set(["slow-2g", "2g", "3g"]);

type NetworkInformationLike = {
  saveData?: unknown;
  effectiveType?: unknown;
  downlink?: unknown;
};

export function readXmtpNetworkSignal(): XmtpNetworkSignal {
  const nav = typeof navigator === "undefined" ? undefined : navigator as Navigator & { connection?: NetworkInformationLike };
  const connection = nav?.connection;
  const rawEffectiveType = typeof connection?.effectiveType === "string" ? connection.effectiveType.trim() : null;
  const effectiveType = rawEffectiveType && isSafePrewarmNetworkType(rawEffectiveType) ? rawEffectiveType.toLowerCase() : rawEffectiveType;
  const downlink = typeof connection?.downlink === "number" && Number.isFinite(connection.downlink) ? connection.downlink : null;
  return {
    online: nav?.onLine !== false,
    saveData: connection?.saveData === true,
    effectiveType,
    narrowScreen: typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth < 768,
    downlinkMbps: downlink,
  };
}

export function constrainedByNetwork(signal: XmtpNetworkSignal): boolean {
  if (!signal.online || signal.saveData) return true;
  if (signal.effectiveType && (SLOW_EFFECTIVE_TYPES.has(signal.effectiveType) || isSlowEffectiveNetworkType(signal.effectiveType))) return true;
  return signal.narrowScreen && signal.downlinkMbps !== null && signal.downlinkMbps > 0 && signal.downlinkMbps < 1.5;
}

export function shouldStartXmtpPrewarm(intent: XmtpPrewarmIntent, signal: XmtpNetworkSignal): boolean {
  if (intent === "none") return false;
  if (intent === "submit") return true;
  return !constrainedByNetwork(signal);
}

export type XmtpPrewarmStart =
  | { kind: "started"; done: Promise<void> }
  | { kind: "deferred" };

export function createXmtpModulePrewarmer({
  load,
  network,
}: {
  load: () => Promise<void>;
  network: () => XmtpNetworkSignal;
}) {
  let inFlight: Promise<void> | null = null;
  return {
    warm(intent: XmtpPrewarmIntent): XmtpPrewarmStart {
      if (!shouldStartXmtpPrewarm(intent, network())) return { kind: "deferred" };
      if (!inFlight) {
        try {
          inFlight = Promise.resolve(load());
          inFlight.then(
            () => undefined,
            () => { inFlight = null; },
          );
        } catch (error) {
          inFlight = null;
          throw error;
        }
      }
      return { kind: "started", done: inFlight };
    },
  };
}

const browserPrewarmer = createXmtpModulePrewarmer({
  load: prewarmXmtpModule,
  network: readXmtpNetworkSignal,
});

export function prewarmXmtpModuleForIntent(intent: Exclude<XmtpPrewarmIntent, "none">): Promise<void> | null {
  const started = browserPrewarmer.warm(intent);
  return started.kind === "started" ? started.done : null;
}

const UNLOCK_STAGE_MARK_PREFIX = "mapr-unlock-stage:";
const UNLOCK_STAGE_MEASURE_PREFIX = "mapr-unlock-duration:";
const UNLOCK_STAGE_ORDER: readonly XmtpUnlockProgressStage[] = ["opening", "connecting", "syncing", "ready"];

type XmtpUnlockTimingState = {
  startedAt: number;
  endedAt?: number;
  marks: Partial<Record<XmtpUnlockProgressStage, number>>;
  measurements: Partial<Record<XmtpUnlockProgressStage, {
    durationMs: number;
    status: XmtpUnlockStageTerminalStatus;
  }>>;
  outcome: XmtpUnlockTimingOutcome;
};

let unlockTimingState: XmtpUnlockTimingState | null = null;

function unlockNow(): number {
  return typeof performance === "undefined" ? 0 : performance.now();
}

function roundedMs(value: number): number {
  return clampRoundedMs(value);
}

export function beginXmtpUnlockTiming(): void {
  const now = unlockNow();
  unlockTimingState = {
    startedAt: now,
    marks: { opening: now },
    measurements: {},
    outcome: "in-progress",
  };
  if (typeof performance === "undefined") return;
  for (const stage of UNLOCK_STAGE_ORDER) {
    performance.clearMarks(`${UNLOCK_STAGE_MARK_PREFIX}${stage}`);
    performance.clearMeasures(`${UNLOCK_STAGE_MEASURE_PREFIX}${stage}`);
  }
  performance.mark(`${UNLOCK_STAGE_MARK_PREFIX}opening`);
}

export function markXmtpUnlockStage(stage: XmtpUnlockProgressStage): void {
  if (!isValidUnlockProgressStage(stage)) return;
  if (typeof performance !== "undefined") {
    const markName = `${UNLOCK_STAGE_MARK_PREFIX}${stage}`;
    performance.clearMarks(markName);
    performance.mark(markName);
    const measureName = `${UNLOCK_STAGE_MEASURE_PREFIX}${stage}`;
    performance.clearMeasures(measureName);
    try {
      performance.measure(measureName, `${UNLOCK_STAGE_MARK_PREFIX}opening`, markName);
    } catch {
      // Timing is diagnostic only; a missing opening mark must never block unlock.
    }
  }

  const timing = unlockTimingState;
  if (!timing || timing.outcome !== "in-progress") return;
  const stageIndex = UNLOCK_STAGE_ORDER.indexOf(stage);
  if (stageIndex <= 0 || timing.marks[stage] !== undefined) return;
  const now = unlockNow();
  const previousStage = UNLOCK_STAGE_ORDER[stageIndex - 1];
  const previousStartedAt = timing.marks[previousStage];
  if (previousStartedAt !== undefined && !timing.measurements[previousStage]) {
    timing.measurements[previousStage] = {
      durationMs: now - previousStartedAt,
      status: "completed",
    };
  }
  timing.marks[stage] = now;
  if (stage === "ready") {
    timing.measurements.ready = { durationMs: 0, status: "completed" };
    timing.outcome = "ready";
    timing.endedAt = now;
  }
}

export function finishXmtpUnlockTiming(stage: XmtpUnlockProgressStage, status: XmtpUnlockTerminalStatus): void {
  if (!isValidUnlockProgressStage(stage)) return;
  const timing = unlockTimingState;
  if (!timing || timing.outcome !== "in-progress") return;
  const now = unlockNow();
  const startedAt = timing.marks[stage] ?? (stage === "opening" ? timing.startedAt : undefined);
  if (startedAt !== undefined && !timing.measurements[stage]) {
    timing.measurements[stage] = { durationMs: now - startedAt, status };
  }
  timing.outcome = status;
  timing.endedAt = now;
}

export function xmtpUnlockTimingSnapshot(): XmtpUnlockTimingSnapshot | null {
  const timing = unlockTimingState;
  if (!timing) return null;
  const now = timing.endedAt ?? unlockNow();
  return {
    outcome: timing.outcome,
    totalElapsedMs: roundedMs(now - timing.startedAt),
    stages: UNLOCK_STAGE_ORDER.map((stage): XmtpUnlockStageMeasurement => {
      const measurement = timing.measurements[stage];
      if (measurement) {
        return {
          stage,
          state: measurement.status,
          durationMs: roundedMs(measurement.durationMs),
        };
      }
      const startedAt = timing.marks[stage];
      if (startedAt !== undefined && timing.outcome === "in-progress") {
        return { stage, state: "active", elapsedMs: roundedMs(now - startedAt) };
      }
      return { stage, state: "not-started" };
    }),
  };
}

function unlockStepLabel(stage: XmtpUnlockProgressStage): string {
  return XMTP_UNLOCK_STEPS.find((step) => step.id === stage)?.label ?? stage;
}

function measurementLine(measurement: XmtpUnlockStageMeasurement): string {
  const label = unlockStepLabel(measurement.stage);
  switch (measurement.state) {
    case "completed":
      return `- ${label}：${measurement.durationMs} ms（已完成）`;
    case "failed":
      return `- ${label}：${measurement.durationMs} ms（未完成）`;
    case "timeout":
      return `- ${label}：${measurement.durationMs} ms（超时）`;
    case "cancelled":
      return `- ${label}：${measurement.durationMs} ms（已取消）`;
    case "active":
      return `- ${label}：已进行 ${measurement.elapsedMs} ms`;
    case "not-started":
      return `- ${label}：未开始`;
    default: {
      const exhaustive: never = measurement;
      return exhaustive;
    }
  }
}

function diagnosticNetworkLine(network: XmtpUnlockDiagnosticNetwork | undefined): string {
  if (!network) return "网络：未采集";
  const knownType = network.effectiveType && isSafePrewarmNetworkType(network.effectiveType)
    ? network.effectiveType.trim().toUpperCase()
    : "未知";
  return `网络：${network.online ? "在线" : "离线"}；省流模式：${network.saveData ? "开启" : "关闭"}；类型：${knownType}`;
}

export function formatXmtpUnlockDiagnosticText(
  snapshot: XmtpUnlockTimingSnapshot,
  network?: XmtpUnlockDiagnosticNetwork,
): string {
  const troubled = snapshot.stages.find((measurement) => (
    measurement.state === "failed" || measurement.state === "timeout" || measurement.state === "cancelled"
  ));
  const active = snapshot.stages.find((measurement) => measurement.state === "active");
  let result = "解锁已准备好";
  if (troubled) {
    const label = unlockStepLabel(troubled.stage);
    if (troubled.state === "timeout") result = `${label}超时`;
    if (troubled.state === "failed") result = `${label}未完成`;
    if (troubled.state === "cancelled") result = `${label}已取消`;
  } else if (active) {
    result = `${unlockStepLabel(active.stage)}仍在进行`;
  } else if (snapshot.outcome !== "ready") {
    result = "解锁未完成";
  }
  return [
    "解锁诊断摘要（已脱敏）",
    `结果：${result}`,
    `总时长：${snapshot.totalElapsedMs} ms`,
    "阶段：",
    ...snapshot.stages.map(measurementLine),
    diagnosticNetworkLine(network),
    "说明：只含阶段、时长和粗略网络状态；不含输入内容、身份材料、房间标识或聊天内容。",
  ].join("\n");
}
