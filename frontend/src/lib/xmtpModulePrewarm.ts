import { prewarmXmtpModule } from "./xmtpLocalIdentity";

export type XmtpPrewarmIntent = "none" | "focus" | "type" | "submit";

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
  const effectiveType = typeof connection?.effectiveType === "string" ? connection.effectiveType : null;
  const downlink = typeof connection?.downlink === "number" ? connection.downlink : null;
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
  if (signal.effectiveType && SLOW_EFFECTIVE_TYPES.has(signal.effectiveType)) return true;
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
