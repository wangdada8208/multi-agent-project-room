import {
  approveConsent,
  denyConsent,
  type ConsentActionDeps,
  type ActionResult,
} from "../consentActions.ts";
import type { ConsentQueue } from "../consentQueue.ts";
import type { Connector } from "../connectors/types.ts";
import { loadCalendar } from "../calendar.ts";
import type { LedgerEntry } from "../ledger.ts";
import { emitSeatWorkState, type SeatWorkState, type SeatWorkStateEmit } from "../workState.ts";
import type { SeatLease } from "./lease.ts";

const MAX_CONCURRENT_APPROVALS = 8;

export interface ConsentRuntimeDeps {
  selfAddress: string;
  privateKey: string;
  queue: ConsentQueue;
  connectors: Connector[];
  calendarPath: string;
  send: (conversationId: string, text: string) => Promise<void>;
  appendLedger: (entry: LedgerEntry) => Promise<void>;
  isRequesterRevoked: (requester: string, conversationId: string) => boolean;
  lease: SeatLease;
}

export interface ConsentRuntime {
  actionDeps: ConsentActionDeps;
  emitWorkState: SeatWorkStateEmit;
  consentWorkState: () => SeatWorkState | null;
  emitConsentSettledWorkState: () => void;
  emitInitialConsentState: (recoveredCount: number) => void;
  approveWithWorkState: (id: string) => Promise<ActionResult>;
  denyWithWorkState: (id: string) => Promise<ActionResult>;
}

/** 同意队列执行、工作状态投影与审批收尾；执行取消仍统一受席位租约约束。 */
export function createConsentRuntime(deps: ConsentRuntimeDeps): ConsentRuntime {
  let reviewPending = false;
  const inFlightIds = new Set<string>();
  const emitWorkState: SeatWorkStateEmit = (state, event) => {
    if (state === "needs_review") reviewPending = true;
    if (state === "working" || state === "idle") reviewPending = false;
    emitSeatWorkState(state, undefined, event);
  };

  const actionDeps: ConsentActionDeps = {
    selfAddress: deps.selfAddress,
    privateKey: deps.privateKey,
    queue: deps.queue,
    connectors: deps.connectors,
    loadCalendar: () => loadCalendar(deps.calendarPath),
    send: deps.send,
    appendLedger: deps.appendLedger,
    isRequesterRevoked: deps.isRequesterRevoked,
    now: () => new Date(),
  };

  const consentWorkState = (): SeatWorkState | null => {
    const items = deps.queue.list();
    if (items.some((item) => item.status === "pending" || item.status === "approved")) return "blocked";
    if (items.some((item) => item.status === "executing" || item.status === "awaiting_receipt")) return "working";
    return null;
  };
  const consentSettledWorkState = (): SeatWorkState =>
    consentWorkState() ?? (reviewPending ? "needs_review" : "idle");
  const consentWorkstreamEvent = (state: SeatWorkState) => {
    if (state === "blocked") {
      const items = deps.queue.list();
      return items.some((item) => item.status === "pending" || item.status === "approved")
        ? "owner_confirmation_needed" as const
        : "approval_execution_blocked" as const;
    }
    if (state === "working") return "approval_execution_started" as const;
    if (state === "needs_review") return "assistant_finished" as const;
    return "idle" as const;
  };
  const emitConsentWorkState = (state: SeatWorkState): void => {
    emitWorkState(state, consentWorkstreamEvent(state));
  };
  const emitConsentSettledWorkState = (): void => {
    emitConsentWorkState(consentSettledWorkState());
  };

  const approveWithWorkState = async (id: string): Promise<ActionResult> => {
    if (typeof id !== "string" || !id || id.length > 128) {
      return { ok: false, reason: "not_pending" };
    }
    if (inFlightIds.has(id)) {
      return { ok: false, reason: "approval_busy" };
    }
    const signal = deps.lease.operationSignal();
    signal.throwIfAborted();
    if (deps.lease.approvals.size >= MAX_CONCURRENT_APPROVALS) {
      return { ok: false, reason: "approval_busy" };
    }
    const wasPending = deps.queue.get(id)?.status === "pending";
    if (wasPending) emitWorkState("working", "approval_execution_started");
    const executionBlocked = () => {
      const item = deps.queue.get(id);
      return item?.status === "uncertain" || item?.result_status === "failed" || item?.result_summary === "auth_required";
    };
    inFlightIds.add(id);
    try {
      const approval = deps.lease.operation.run(signal, () => approveConsent(id, actionDeps));
      deps.lease.approvals.add(approval);
      const result = await approval.finally(() => deps.lease.approvals.delete(approval));
      if (wasPending) {
        if (result.ok && executionBlocked()) {
          emitWorkState("blocked", "approval_execution_blocked");
        } else {
          const settled = consentWorkState();
          if (settled) emitConsentWorkState(settled);
          else emitWorkState(result.ok ? "needs_review" : "blocked", result.ok ? "approval_execution_finished" : "approval_execution_blocked");
        }
      }
      return result;
    } catch (err) {
      if (wasPending) {
        const settled = consentWorkState();
        if (settled) emitConsentWorkState(settled);
        else emitWorkState("blocked", "approval_execution_blocked");
      }
      throw err;
    } finally {
      inFlightIds.delete(id);
    }
  };

  const denyWithWorkState = async (id: string) => {
    const result = await denyConsent(id, "owner_denied", actionDeps);
    if (result.ok) emitConsentSettledWorkState();
    return result;
  };

  return {
    actionDeps,
    emitWorkState,
    consentWorkState,
    emitConsentSettledWorkState,
    emitInitialConsentState: (recoveredCount) => {
      const safeCount = Number.isFinite(recoveredCount) ? recoveredCount : 0;
      emitConsentWorkState(consentWorkState() ?? (safeCount > 0 ? "blocked" : "idle"));
    },
    approveWithWorkState,
    denyWithWorkState,
  };
}
