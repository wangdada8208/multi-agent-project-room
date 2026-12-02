export const LEGACY_STORAGE_KEY = "mapr-xmtp-inbox-key";
const LEGACY_MIGRATION_STORAGE_KEY = "mapr-xmtp-legacy-migration";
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
  detach?: () => void;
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

type SessionInvalidation = "lock" | "logout";
const generationKeys = {
  lock: "mapr-xmtp-lock-generation",
  logout: "mapr-auth-logout-generation",
} as const;
const invalidations = new Set<(reason: SessionInvalidation) => void>();
let unlockedPrivateKey: string | null = null;
let unlockedIdentity: object | null = null;
let waitingFirstDraft = "";
let pendingLegacyKey: string | null = null;
let pendingLegacyByStorage = new WeakMap<object, string>();

function withBrowserStorage<T>(kind: "localStorage" | "sessionStorage", action: (storage: Storage) => T): T | undefined {
  try {
    if (typeof window !== "undefined") return action(window[kind]);
  } catch {
    // A browser can revoke storage access while a tab is open.
  }
}

function scrubLegacyXmtpStorage(preserveForMigration = false): void {
  for (const kind of ["localStorage", "sessionStorage"] as const) {
    withBrowserStorage(kind, (storage) => {
      if (preserveForMigration) pendingLegacyKey ??= storage.getItem(LEGACY_STORAGE_KEY);
      storage.removeItem(LEGACY_STORAGE_KEY);
      storage.removeItem(SESSION_UNLOCK_STORAGE_KEY);
    });
  }
  if (preserveForMigration && pendingLegacyKey !== null) {
    withBrowserStorage("localStorage", (storage) => storage.setItem(LEGACY_MIGRATION_STORAGE_KEY, "1"));
  }
}

scrubLegacyXmtpStorage(true);

export function legacyXmtpKeyForMigration(storage: Pick<Storage, "getItem" | "removeItem" | "setItem">): string | null {
  const legacy = storage.getItem(LEGACY_STORAGE_KEY);
  if (legacy !== null) pendingLegacyByStorage.set(storage, legacy);
  storage.removeItem(LEGACY_STORAGE_KEY);
  storage.removeItem(SESSION_UNLOCK_STORAGE_KEY);
  scrubLegacyXmtpStorage(true);
  if (legacy !== null) {
    try {
      storage.setItem(LEGACY_MIGRATION_STORAGE_KEY, "1");
    } catch {
      // The legacy key remains available in this page for a retry.
    }
  }
  return pendingLegacyByStorage.get(storage) ?? pendingLegacyKey;
}

export function hasPendingLegacyXmtpKey(): boolean {
  return pendingLegacyKey !== null;
}

export function hasLegacyXmtpMigration(storage?: Pick<Storage, "getItem">): boolean {
  const hasMarker = (area: Pick<Storage, "getItem">) => area.getItem(LEGACY_MIGRATION_STORAGE_KEY) === "1";
  return storage ? hasMarker(storage) : withBrowserStorage("localStorage", hasMarker) ?? false;
}

export function finishLegacyXmtpMigration(storage?: Pick<Storage, "removeItem">): void {
  if (storage) storage.removeItem(LEGACY_MIGRATION_STORAGE_KEY);
  pendingLegacyByStorage = new WeakMap();
  pendingLegacyKey = null;
  scrubLegacyXmtpStorage();
}

function readGeneration(reason: SessionInvalidation): string | null | undefined {
  return withBrowserStorage("localStorage", (storage) => storage.getItem(generationKeys[reason]));
}

const durableGenerations = { lock: readGeneration("lock"), logout: readGeneration("logout") };
const deliveredGenerations = { ...durableGenerations };
const channel = typeof window !== "undefined" && typeof window.BroadcastChannel === "function"
  ? new window.BroadcastChannel("mapr-session-invalidation")
  : null;

export function subscribeSessionInvalidation(listener: (reason: SessionInvalidation) => void): () => void {
  invalidations.add(listener);
  return () => { invalidations.delete(listener); };
}

function applyInvalidation(reason: SessionInvalidation, generation: string): void {
  if (deliveredGenerations[reason] === generation) return;
  deliveredGenerations[reason] = generation;
  clearUnlockedXmtpKey();
  waitingFirstDraft = "";
  for (const listener of invalidations) listener(reason);
}

function reconcileGeneration(reason: SessionInvalidation, eventGeneration?: string): void {
  const persisted = readGeneration(reason);
  if (persisted) {
    if (durableGenerations[reason] === persisted) return;
    durableGenerations[reason] = persisted;
    applyInvalidation(reason, persisted);
  } else if (eventGeneration) {
    applyInvalidation(reason, eventGeneration);
  }
}

function reconcileGenerations(): void {
  reconcileGeneration("logout");
  reconcileGeneration("lock");
}

channel?.addEventListener("message", (event: MessageEvent<unknown>) => {
  const data = event.data;
  if (!data || typeof data !== "object" || !("reason" in data) || !("generation" in data)) return;
  if ((data.reason === "lock" || data.reason === "logout") && typeof data.generation === "string") {
    // Prefer the durable generation when the publisher confirmed the write.
    if ("persisted" in data && data.persisted === true) reconcileGeneration(data.reason, data.generation);
    else applyInvalidation(data.reason, data.generation);
  }
});

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.newValue && (event.key === LEGACY_STORAGE_KEY || event.key === SESSION_UNLOCK_STORAGE_KEY)) {
      scrubLegacyXmtpStorage(true);
    }
    if (event.key === generationKeys.lock) reconcileGeneration("lock", event.newValue ?? undefined);
    if (event.key === generationKeys.logout) reconcileGeneration("logout", event.newValue ?? undefined);
  });
  window.addEventListener("pageshow", reconcileGenerations);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") reconcileGenerations();
  });
}

export function lockXmtpIdentity(reason: SessionInvalidation = "lock"): void {
  const generation = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
  const persisted = withBrowserStorage("localStorage", (storage) => {
    storage.setItem(generationKeys[reason], generation);
    return true;
  }) ?? false;
  if (persisted) durableGenerations[reason] = generation;
  applyInvalidation(reason, generation);
  channel?.postMessage({ reason, generation, persisted });
}

export function currentUnlockedXmtpKey(): string | null {
  return unlockedPrivateKey;
}

export function currentUnlockedXmtpIdentity(): object | null {
  return unlockedIdentity;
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

export function setUnlockedXmtpKey(privateKey: string | null): void {
  finishLegacyXmtpMigration();
  if (unlockedPrivateKey !== privateKey) unlockedIdentity = privateKey ? {} : null;
  unlockedPrivateKey = privateKey;
}

export function clearUnlockedXmtpKey(): void {
  unlockedPrivateKey = null;
  unlockedIdentity = null;
  finishLegacyXmtpMigration();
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
