import { expireDue, resendPendingReceipts, type ConsentActionDeps } from "../consentActions.ts";
import { checkpointFromVerification, projectHubCheckpoint, signLedgerCheckpoint } from "../activity.ts";
import { verifyLedger } from "../ledger.ts";
import { writeJsonSecure } from "../secureFile.ts";
import type { SeatWorkState } from "../workState.ts";
import type { RevocationReconciler } from "../revocations.ts";
import { loadHubRoomSettings, type HubRoomSettings } from "../rulesEngine.ts";
import { closeResponseBody, hubRequestInit } from "../hubHttp.ts";

export interface ConsentLifecycleDeps {
  actionDeps: ConsentActionDeps;
  consentWorkState: () => SeatWorkState | null;
  emitConsentSettledWorkState: () => void;
  authorizationSignal?: () => AbortSignal;
}

/** 审批到期与回执重发的单轮对账；单类故障只记日志，不阻断另一类。 */
export function createConsentLifecycleReconciler(deps: ConsentLifecycleDeps): () => Promise<void> {
  let running: Promise<void> | null = null;
  const run = async (): Promise<void> => {
    const signal = deps.authorizationSignal?.();
    if (signal?.aborted) return;
    const before = deps.consentWorkState();
    let changed = 0;
    try {
      changed += await expireDue(deps.actionDeps);
    } catch (err) {
      console.error("Expiry error: consent_expiry_failed");
    }
    if (signal?.aborted) return;
    if (deps.authorizationSignal?.().aborted) return;
    try {
      changed += await resendPendingReceipts(deps.actionDeps);
    } catch (err) {
      console.error("Receipt resend error: receipt_resend_failed");
    }
    if (signal?.aborted) return;
    if (deps.authorizationSignal?.().aborted) return;
    if (changed > 0 && before !== deps.consentWorkState()) deps.emitConsentSettledWorkState();
  };
  return () => {
    if (!running) {
      running = run().finally(() => {
        running = null;
      });
    }
    return running;
  };
}

export interface LedgerCheckpointDeps {
  ledgerPath: string;
  checkpointPath: string;
  walletKey: string;
  selfAddress: string;
  hubRoomId?: string;
  activeGroupId: () => string | null;
  hubBaseUrl?: string;
  currentHubToken: () => string;
  lifetimeSignal: AbortSignal;
  /** 动态读取当前席位授权；暂停/撤席更换 controller 时不能捕获旧信号。 */
  authorizationSignal?: () => AbortSignal;
}

/** 本地账本验链、签名锚点落盘，并按 seq 去重上传 Hub。 */
export function createLedgerCheckpointWriter(deps: LedgerCheckpointDeps): () => Promise<void> {
  let lastUploadedCheckpointSeq = -1;
  return async () => {
    if (deps.lifetimeSignal.aborted) return;
    const result = await verifyLedger(deps.ledgerPath, { baseSigner: deps.selfAddress });
    if (!result.ok || !result.head) return;
    const roomId = deps.hubRoomId || deps.activeGroupId() || "local";
    const checkpoint = await signLedgerCheckpoint(
      checkpointFromVerification(result, {
        room_id: roomId,
        stream_id: deps.selfAddress,
      }),
      deps.walletKey
    );
    await writeJsonSecure(deps.checkpointPath, checkpoint);
    const cloudSeatId = (process.env.MAPR_SEAT_ID || "").trim();
    const hubOrigin = (deps.hubBaseUrl || "").trim().replace(/\/+$/, "");
    const rawHubToken = deps.currentHubToken();
    const currentHubToken = typeof rawHubToken === "string" ? rawHubToken.trim() : "";
    if (cloudSeatId && hubOrigin && deps.hubRoomId && currentHubToken && checkpoint.head_seq > lastUploadedCheckpointSeq) {
      try {
        const authorization = deps.authorizationSignal?.();
        if (deps.lifetimeSignal.aborted || authorization?.aborted) return;
        const uploadSignal = authorization ? AbortSignal.any([deps.lifetimeSignal, authorization]) : deps.lifetimeSignal;
        const res = await fetch(
          `${hubOrigin}/api/v1/rooms/${encodeURIComponent(deps.hubRoomId)}/activity/checkpoints`,
          hubRequestInit({
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${currentHubToken}`,
            },
            body: JSON.stringify({ checkpoints: [projectHubCheckpoint(checkpoint)] }),
          }, 10_000, uploadSignal)
        );
        void closeResponseBody(res);
        if (checkpoint.head_seq > lastUploadedCheckpointSeq) {
          if (res.ok) lastUploadedCheckpointSeq = checkpoint.head_seq;
        }
      } catch {
        // 检查点上传失败不致命，下轮定时刷新会自动重传。
      }
    }
  };
}

export interface MaintenanceTimerDeps {
  accessMode: "active" | "watch";
  seatUnavailable: () => boolean;
  reconcileConsentLifecycle: () => Promise<void>;
  writeLedgerCheckpoint: () => Promise<void>;
  hubRoomSettingsPath: string;
  applyHubRoomSettings: (settings: HubRoomSettings | null) => void;
  revocationReady: () => boolean;
  revocationReconciler: Pick<RevocationReconciler, "reconcile">;
  reportRevocationError: (error: unknown) => void;
  lifetimeSignal?: AbortSignal;
}

/** 30 秒周期维护：审批对账、账本锚点、Hub 房间规则刷新与撤销补查。 */
export function createMaintenanceTimer(deps: MaintenanceTimerDeps): NodeJS.Timeout {
  const running = new Set<string>();
  const runExclusive = (lane: string, operation: () => Promise<void>, onError: (error: unknown) => void): void => {
    if (running.has(lane)) return;
    running.add(lane);
    const safeOnError = (error: unknown) => {
      try {
        onError(error);
      } catch {
        // 观测回调异常不得冒泡成未处理拒绝。
      }
    };
    onError = safeOnError;
    void Promise.resolve()
      .then(() => {
        if (!deps.lifetimeSignal?.aborted) return operation();
      })
      .catch(onError)
      .finally(() => {
        running.delete(lane);
      });
  };
  const timer = setInterval(() => {
    if (deps.lifetimeSignal?.aborted) {
      clearInterval(timer);
      return;
    }
    if (deps.accessMode === "active" && !deps.seatUnavailable()) {
      runExclusive("consent", deps.reconcileConsentLifecycle, () => console.error("Consent reconciliation error: consent_reconcile_failed"));
    }
    runExclusive("ledger", deps.writeLedgerCheckpoint, () => console.error("Checkpoint error: checkpoint_failed"));
    runExclusive(
      "room-settings",
      async () => {
        const settings = await loadHubRoomSettings(deps.hubRoomSettingsPath);
        if (!deps.lifetimeSignal?.aborted) deps.applyHubRoomSettings(settings);
      },
      () => {}
    );
    if (deps.revocationReady()) runExclusive("revocations", () => deps.revocationReconciler.reconcile(), deps.reportRevocationError);
  }, 30_000);
  timer.unref();
  if (deps.lifetimeSignal) {
    if (deps.lifetimeSignal.aborted) clearInterval(timer);
    else deps.lifetimeSignal.addEventListener("abort", () => clearInterval(timer), { once: true });
  }
  return timer;
}
