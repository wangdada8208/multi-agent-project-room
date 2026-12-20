import path from "node:path";
import type http from "node:http";
import type { Agent } from "@xmtp/agent-sdk";
import { startCloudSeatPolling, type CloudSeatPoller } from "../helper/cloudSeat.ts";
import { clearRevokedPairing, rotatePairingToken } from "../pairingCredentials.ts";
import { isPrintableAsciiText } from "../textBoundary.ts";
import type { TriggerEngine } from "../triggers.ts";
import type { SeatWorkStateEmit } from "../workState.ts";
import type { MemberAccess } from "../capabilities.ts";
import type { SeatLease } from "./lease.ts";

export interface MemberShutdownDeps {
  lease: SeatLease;
  emitWorkState?: SeatWorkStateEmit;
  expiryTimer?: NodeJS.Timeout;
  historyTimer?: NodeJS.Timeout;
  peerTimer?: NodeJS.Timeout;
  triggerEngine?: Pick<TriggerEngine, "stop">;
  consoleServer?: http.Server;
  agent: Pick<Agent, "stop">;
  mcp?: { stop: () => Promise<void> } | null;
  inbound: () => Promise<unknown> | undefined;
  streamRestarts?: { stop: () => void };
  shutdownTimeoutMs?: number;
  uninstallParentShutdown?: () => void;
}

const MEMBER_SHUTDOWN_TIMEOUT_MS = 5_000;

async function boundedShutdownCleanup(cleanup: Promise<unknown>, timeoutMs: number): Promise<void> {
  cleanup = cleanup.catch(() => undefined);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<"timeout">((resolve) => {
    timer = setTimeout(() => resolve("timeout"), timeoutMs);
    timer.unref();
  });
  const outcome = await Promise.race([cleanup.then(() => "settled" as const), timeout]);
  if (timer) clearTimeout(timer);
  if (outcome === "timeout") console.error("[member] shutdown cleanup timed out");
}

/** 进程停机编排：先吊销新工作，再停周期任务、外部入口与正在收尾的审批。 */
export function createMemberShutdown(deps: MemberShutdownDeps): () => Promise<void> {
  let completion: Promise<void> | undefined;
  async function stopTimers() {
    if (deps.lease.stopping()) return;
    deps.lease.markStopping();
    try { if (deps.emitWorkState) deps.emitWorkState("idle", "idle"); } catch { /* 单步失败不得中断其余停机清理 */ }
    clearInterval(deps.expiryTimer);
    clearInterval(deps.historyTimer);
    clearInterval(deps.peerTimer);
    try { deps.streamRestarts?.stop(); } catch { /* 单步失败不得中断其余停机清理 */ }
    try { if (deps.triggerEngine) deps.triggerEngine.stop(); } catch { /* 单步失败不得中断其余停机清理 */ }
    try { deps.lease.poller()?.stop(); } catch { /* 单步失败不得中断其余停机清理 */ }
    if (deps.consoleServer) {
      try { deps.consoleServer.close(); } catch { /* 单步失败不得中断其余停机清理 */ }
      try { deps.consoleServer.closeAllConnections(); } catch { /* 单步失败不得中断其余停机清理 */ }
    }
    const configuredTimeout = deps.shutdownTimeoutMs;
    const timeoutMs = typeof configuredTimeout === "number" && Number.isFinite(configuredTimeout) && configuredTimeout > 0 &&
      Number.isInteger(configuredTimeout)
      ? Math.min(configuredTimeout, 2_147_483_647)
      : MEMBER_SHUTDOWN_TIMEOUT_MS;
    const beginCleanup = (work: () => Promise<unknown> | undefined) => Promise.resolve().then(work);
    await boundedShutdownCleanup(
      Promise.allSettled([
        beginCleanup(() => deps.agent.stop()),
        beginCleanup(() => deps.mcp?.stop()),
        ...deps.lease.approvals,
        beginCleanup(deps.inbound),
      ]),
      timeoutMs,
    );
    try { deps.uninstallParentShutdown?.(); } catch { /* 单步失败不得中断其余停机清理 */ }
    try { if (process.connected) process.disconnect?.(); } catch { /* 单步失败不得中断其余停机清理 */ }
  }
  return () => {
    if (!completion) {
      let resolve!: (cleanup: Promise<void>) => void;
      completion = new Promise<void>((done) => { resolve = done; });
      resolve(stopTimers());
    }
    return completion;
  };
}

/** 子进程与 helper 的 IPC 断开时，同一停机路径必须有界执行并退出，避免成员进程变孤儿。 */
export function installParentDisconnectShutdown(stop: () => Promise<void>): (() => void) | undefined {
  if (!process.connected) return;
  let stopping = false;
  process.once("disconnect", onDisconnect);
  return () => { process.off("disconnect", onDisconnect); };

  function onDisconnect() {
    if (stopping) return;
    stopping = true;
    const forceExit = setTimeout(() => process.exit(0), 5_000);
    forceExit.unref();
    const rawStop = stop;
    const safeStop = () => Promise.resolve().then(rawStop).catch(() => {});
    stop = safeStop;
    void Promise.resolve()
      .then(stop)
      .catch(() => {})
      .finally(() => process.exit(0));
  }
}

export interface ManagedSeatLeaseDeps {
  managedSeatId: string;
  seatHubOrigin: string;
  currentHubToken: string;
  cloudSeatId: string;
  localSeatId: string;
  stateDir: string;
  connected: () => boolean;
  accessMode: MemberAccess["mode"];
  reconcileConsentLifecycle: () => Promise<void>;
  triggerEngine: Pick<TriggerEngine, "refresh" | "stop">;
  emitWorkState: SeatWorkStateEmit;
  setCurrentHubToken: (token: string) => void;
  stop: () => Promise<void>;
}

/** 云端席位租约巡检；席位被移除时先走同一停机路径，再清理本机配对凭据。 */
export function startManagedSeatLease(deps: ManagedSeatLeaseDeps): CloudSeatPoller | undefined {
  if (!deps.managedSeatId || !deps.seatHubOrigin || !deps.currentHubToken) return undefined;
  console.info("[member] authorization lease: stale_lease");
  let activeToken = deps.currentHubToken;
  const rawStop = deps.stop;
  const rawReconcile = deps.reconcileConsentLifecycle;
  deps = { ...deps, stop: () => Promise.resolve().then(rawStop).catch(() => {}), reconcileConsentLifecycle: () => Promise.resolve().then(rawReconcile).catch(() => {}) };
  const cloudOwnedPairing = Boolean(deps.cloudSeatId && !deps.localSeatId);
  const poller = startCloudSeatPolling({
    hubOrigin: deps.seatHubOrigin,
    seatId: deps.managedSeatId,
    agentToken: activeToken,
    renewToken: cloudOwnedPairing,
    onToken: async (nextToken) => {
      if (!isPrintableAsciiText(nextToken)) throw new Error("invalid_rotated_hub_token");
      if (cloudOwnedPairing) {
        const rotation = await rotatePairingToken({
          envFile: path.resolve(process.env.MAPR_PAIRING_ENV_FILE || ".env"),
          seatId: deps.cloudSeatId,
          previousToken: activeToken,
          nextToken,
        });
        if (rotation === "not_applicable") throw new Error("pairing_token_rotation_not_durable");
      }
      activeToken = nextToken;
      deps.setCurrentHubToken(nextToken);
    },
    onState: (state) => {
      console.info(`[member] authorization lease: ${state}`);
      if (state === "online") {
        if (deps.connected() && deps.accessMode === "active") {
          void deps.reconcileConsentLifecycle();
          deps.triggerEngine.refresh();
        }
      } else {
        deps.triggerEngine.stop();
        deps.emitWorkState("idle", "idle");
      }
    },
    onRemoved: async (confirmed) => {
      await deps.stop();
      if (confirmed && deps.cloudSeatId && !deps.localSeatId) {
        await clearRevokedPairing({
          envFile: path.resolve(process.env.MAPR_PAIRING_ENV_FILE || ".env"),
          stateDir: deps.stateDir,
          seatId: deps.cloudSeatId,
          token: activeToken,
        }).catch(() => console.error("[member] could not clear revoked credentials from the local pairing file"));
      }
      process.exit(0);
    },
  });
  return poller;
}
