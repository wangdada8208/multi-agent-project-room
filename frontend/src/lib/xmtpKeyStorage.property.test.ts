// @vitest-environment jsdom
import * as fc from "fast-check";
import { afterEach, expect, it, vi } from "vitest";
import { useAuthStore } from "../stores/authStore";
import { unlockOrCreateInboxKey } from "./xmtpLocalIdentity";
import {
  currentUnlockedXmtpKey,
  LEGACY_STORAGE_KEY,
  lockXmtpIdentity,
  SESSION_UNLOCK_STORAGE_KEY,
  setUnlockedXmtpKey,
} from "./xmtpUnlockSession";

afterEach(() => {
  vi.restoreAllMocks();
  lockXmtpIdentity();
  localStorage.clear();
  sessionStorage.clear();
});

const sampleKey = `0x${"ab".repeat(32)}`;
const password = "local test vault passphrase";

function storedValues(storage: Storage): string[] {
  return Array.from({ length: storage.length }, (_, index) => storage.getItem(storage.key(index) ?? "") ?? "");
}

it("scrubs both legacy keys at page startup and declines to restore a session key", async () => {
  localStorage.setItem(LEGACY_STORAGE_KEY, sampleKey);
  localStorage.setItem(SESSION_UNLOCK_STORAGE_KEY, sampleKey);
  sessionStorage.setItem(LEGACY_STORAGE_KEY, sampleKey);
  sessionStorage.setItem(SESSION_UNLOCK_STORAGE_KEY, sampleKey);
  vi.resetModules();
  const freshPage = await import("./xmtpUnlockSession");
  expect(freshPage.currentUnlockedXmtpKey()).toBeNull();
  expect([...storedValues(localStorage), ...storedValues(sessionStorage)]).not.toContain(sampleKey);
  freshPage.lockXmtpIdentity();
  vi.resetModules();
  const reopened = await import("./xmtpLocalIdentity");
  await expect(reopened.unlockOrCreateInboxKey(password, localStorage, 1000)).rejects.toMatchObject({
    code: "legacy-migration-interrupted",
  });
  expect(localStorage.getItem(reopened.VAULT_STORAGE_KEY)).toBeNull();
  reopened.resetLocalXmtpIdentity();
});

it("keeps a new unlock valid after resuming from a broadcast-only lock", () => {
  lockXmtpIdentity();
  vi.spyOn(Storage.prototype, "setItem").mockImplementationOnce(() => {
    throw new DOMException("Shared storage temporarily unavailable", "SecurityError");
  });
  setUnlockedXmtpKey(sampleKey);
  // Unlock sanitizes only legacy storage keys, so the next write is the
  // lock generation. The previously persisted generation should stay seen.
  lockXmtpIdentity();
  expect(currentUnlockedXmtpKey()).toBeNull();

  setUnlockedXmtpKey(sampleKey);
  window.dispatchEvent(new Event("pageshow"));
  expect(currentUnlockedXmtpKey()).toBe(sampleKey);
});

it("never writes a clear private key across migration, unlock, lock, logout and visibility reconciliation", async () => {
  const writes = vi.spyOn(Storage.prototype, "setItem");
  await fc.assert(fc.asyncProperty(
    fc.uint8Array({ minLength: 31, maxLength: 31 }),
    fc.array(fc.constantFrom("unlock", "lock", "logout", "resume"), { minLength: 1, maxLength: 12 }),
    async (bytes, actions) => {
      const privateKey = `0x11${Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("")}`;
      lockXmtpIdentity();
      localStorage.clear();
      sessionStorage.clear();
      localStorage.setItem(LEGACY_STORAGE_KEY, privateKey);
      sessionStorage.setItem(SESSION_UNLOCK_STORAGE_KEY, privateKey);
      writes.mockClear();

      expect(await unlockOrCreateInboxKey(password, localStorage, 1000)).toBe(privateKey);
      expect(localStorage.getItem(LEGACY_STORAGE_KEY)).toBeNull();
      expect(sessionStorage.getItem(SESSION_UNLOCK_STORAGE_KEY)).toBeNull();
      setUnlockedXmtpKey(privateKey);
      for (const action of actions) {
        if (action === "unlock") setUnlockedXmtpKey(await unlockOrCreateInboxKey(password, localStorage, 1000));
        if (action === "lock") lockXmtpIdentity();
        if (action === "logout") useAuthStore.getState().logout();
        if (action === "resume") {
          localStorage.setItem("mapr-xmtp-lock-generation", crypto.randomUUID());
          window.dispatchEvent(new Event("pageshow"));
        }
        expect(currentUnlockedXmtpKey()).toBe(action === "unlock" ? privateKey : null);
        expect([...storedValues(localStorage), ...storedValues(sessionStorage)].join("\n")).not.toContain(privateKey);
      }
      expect(writes.mock.calls.some(([, value]) => value.includes(privateKey))).toBe(false);
    },
  ), { seed: 55003, numRuns: 60 });
});
