export const SESSION_UNLOCK_STORAGE_KEY = "mapr-xmtp-session-unlock";

export type XmtpUnlockHandoffStage = "connecting" | "syncing";
export type XmtpUnlockProgressStage = "opening" | XmtpUnlockHandoffStage | "ready";

export type XmtpUnlockHandoffResult =
  | { kind: "ready" }
  | { kind: "failed"; message: string }
  | { kind: "cancelled" };

export interface XmtpUnlockHandoff {
  done: Promise<XmtpUnlockHandoffResult>;
  cancel: () => void;
  subscribeStage: (listener: (stage: XmtpUnlockHandoffStage) => void) => () => void;
}

export function isXmtpUnlockHandoff(value: unknown): value is XmtpUnlockHandoff {
  if (!value || typeof value !== "object") return false;
  if (!("done" in value) || !("cancel" in value) || !("subscribeStage" in value)) return false;
  const done = value.done;
  const cancel = value.cancel;
  const subscribeStage = value.subscribeStage;
  return Boolean(
    done
    && typeof done === "object"
    && "then" in done
    && typeof done.then === "function"
    && typeof cancel === "function"
    && typeof subscribeStage === "function",
  );
}

let unlockedPrivateKey: string | null = null;

function sessionStorageOrNull(): Pick<Storage, "getItem" | "setItem" | "removeItem"> | null {
  return typeof sessionStorage !== "undefined" ? sessionStorage : null;
}

function validPrivateKey(candidate: string | null): candidate is string {
  return Boolean(candidate && /^0x[0-9a-fA-F]{64}$/.test(candidate));
}

function readRememberedSessionKey(): string | null {
  const storage = sessionStorageOrNull();
  if (!storage) return null;
  try {
    const stored = storage.getItem(SESSION_UNLOCK_STORAGE_KEY);
    if (validPrivateKey(stored)) return stored;
    if (stored) storage.removeItem(SESSION_UNLOCK_STORAGE_KEY);
  } catch {
    return null;
  }
  return null;
}

let waitingFirstDraft = "";

export function rememberUnlockedXmtpKey(privateKey: string, keepInThisTab: boolean): void {
  unlockedPrivateKey = privateKey;
  const storage = sessionStorageOrNull();
  if (!storage) return;
  try {
    if (keepInThisTab) storage.setItem(SESSION_UNLOCK_STORAGE_KEY, privateKey);
    else storage.removeItem(SESSION_UNLOCK_STORAGE_KEY);
  } catch {
    // An in-memory unlock still works when browser storage is blocked.
  }
}

export function currentUnlockedXmtpKey(): string | null {
  if (validPrivateKey(unlockedPrivateKey)) return unlockedPrivateKey;
  unlockedPrivateKey = null;
  const remembered = readRememberedSessionKey();
  if (remembered) unlockedPrivateKey = remembered;
  return remembered;
}

export function rememberFirstUnlockDraft(text: string): void {
  waitingFirstDraft = text;
}

export function currentFirstUnlockDraft(): string {
  return waitingFirstDraft;
}

export function clearFirstUnlockDraft(): void {
  waitingFirstDraft = "";
}

export function lockXmtpIdentity(): void {
  unlockedPrivateKey = null;
  waitingFirstDraft = "";
  try {
    sessionStorageOrNull()?.removeItem(SESSION_UNLOCK_STORAGE_KEY);
  } catch {
    // Clearing remains best-effort when browser storage is blocked.
  }
}

export function setUnlockedXmtpKey(privateKey: string | null): void {
  unlockedPrivateKey = privateKey;
}

export function clearUnlockedXmtpKey(): void {
  unlockedPrivateKey = null;
}

export function hasUnlockedXmtpKey(): boolean {
  return currentUnlockedXmtpKey() !== null;
}

const UNLOCK_STAGE_MARK_PREFIX = "mapr-unlock-stage:";
const UNLOCK_STAGE_MEASURE_PREFIX = "mapr-unlock-duration:";
const UNLOCK_STAGE_ORDER: readonly XmtpUnlockProgressStage[] = ["opening", "connecting", "syncing", "ready"];

export function beginXmtpUnlockTiming(): void {
  if (typeof performance === "undefined") return;
  for (const stage of UNLOCK_STAGE_ORDER) {
    performance.clearMarks(`${UNLOCK_STAGE_MARK_PREFIX}${stage}`);
    performance.clearMeasures(`${UNLOCK_STAGE_MEASURE_PREFIX}${stage}`);
  }
  performance.mark(`${UNLOCK_STAGE_MARK_PREFIX}opening`);
}

export function markXmtpUnlockStage(stage: XmtpUnlockProgressStage): void {
  if (typeof performance === "undefined") return;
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
