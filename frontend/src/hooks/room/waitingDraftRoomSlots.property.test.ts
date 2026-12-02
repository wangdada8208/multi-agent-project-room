// @vitest-environment jsdom
import * as fc from "fast-check";
import { beforeEach, describe, expect, it } from "vitest";
import { openEncryptedDraft } from "../../lib/encryptedDrafts";
import {
  clearFirstUnlockDraft,
  currentFirstUnlockDraft,
  lockXmtpIdentity,
  rememberFirstUnlockDraft,
} from "../../lib/xmtpUnlockSession";
import { useAuthStore, type AuthUser } from "../../stores/authStore";
import {
  activateWaitingDraftRoom,
  clearWaitingDraftRoomSlots,
  discardWaitingDraftForRoom,
  peekWaitingDraftForRoom,
  preserveWaitingDraftBeforeRelock,
  restoreWaitingDraftAfterRelock,
} from "./waitingDraftRoomSlots";
import {
  printableUnicodeText,
  PROPERTY_RUNS,
  propertySeed,
} from "../../__properties__/propertyTestUtils";

type RoomId = "room-a" | "room-b";
type TerminalAction = "lock" | "logout";
type MiddleAction =
  | { kind: "type-waiting"; text: string }
  | { kind: "start-unlock" }
  | { kind: "cancel-unlock" }
  | { kind: "complete-unlock" }
  | { kind: "switch"; room: RoomId; activateFirst: boolean }
  | { kind: "type-composer"; text: string }
  | { kind: "send-composer" };

const KEY_MATERIAL = "wave43a-property-key-material";
const IDENTITY = "0xabc000000000000000000000000000000000430a";
const user: AuthUser = {
  id: "user-property",
  username: "property",
  display_name: "Property User",
  user_type: "human",
};

function nonemptyOrNull(text: string): string | null {
  return text ? text : null;
}

function storedWebStorageText(): string {
  return [localStorage, sessionStorage].flatMap((storage) => (
    Array.from({ length: storage.length }, (_, index) => storage.getItem(storage.key(index) ?? "") ?? "")
  )).join("\n");
}

class WaitingDraftProductHarness {
  activeRoom: RoomId = "room-a";
  handoffActive = false;
  unlocked = false;
  terminated = false;
  waiting: Record<RoomId, string | null> = { "room-a": null, "room-b": null };
  composer: Record<RoomId, string | null> = { "room-a": null, "room-b": null };
  readonly plaintexts = new Set<string>();

  constructor() {
    clearWaitingDraftRoomSlots();
    lockXmtpIdentity();
    clearFirstUnlockDraft();
    localStorage.clear();
    sessionStorage.clear();
    useAuthStore.setState({ user, token: "property-token", isAuthenticated: true });
    activateWaitingDraftRoom(this.activeRoom);
  }

  trackPlaintext(text: string): void {
    if (text.length >= 8) this.plaintexts.add(text);
  }

  rollbackThroughRelock(): void {
    preserveWaitingDraftBeforeRelock();
    lockXmtpIdentity();
    restoreWaitingDraftAfterRelock();
  }

  async composerMountSync(): Promise<void> {
    if (!this.unlocked) return;
    const waitingDraft = peekWaitingDraftForRoom(this.activeRoom);
    if (!waitingDraft) return;
    discardWaitingDraftForRoom(this.activeRoom);
    openEncryptedDraft({ roomId: this.activeRoom, identityAddress: IDENTITY }, KEY_MATERIAL)?.save(waitingDraft);
    this.composer[this.activeRoom] = waitingDraft;
    this.waiting[this.activeRoom] = null;
  }

  async typeWaiting(text: string): Promise<void> {
    if (this.terminated || this.unlocked) return;
    this.trackPlaintext(text);
    rememberFirstUnlockDraft(text);
    this.waiting[this.activeRoom] = nonemptyOrNull(text);
  }

  startUnlock(): void {
    if (this.terminated || this.unlocked) return;
    this.handoffActive = true;
  }

  cancelUnlock(): void {
    if (this.terminated || !this.handoffActive) return;
    this.rollbackThroughRelock();
    this.handoffActive = false;
    this.unlocked = false;
  }

  async switchRoom(room: RoomId, activateFirst: boolean): Promise<void> {
    if (this.terminated) return;
    if (this.handoffActive) {
      if (activateFirst) {
        activateWaitingDraftRoom(room);
        this.rollbackThroughRelock();
      } else {
        this.rollbackThroughRelock();
        activateWaitingDraftRoom(room);
      }
      this.handoffActive = false;
      this.unlocked = false;
    } else {
      activateWaitingDraftRoom(room);
    }
    this.activeRoom = room;
    await this.composerMountSync();
  }

  async completeUnlock(): Promise<void> {
    if (this.terminated || !this.handoffActive) return;
    const draft = currentFirstUnlockDraft();
    if (draft.trim()) {
      openEncryptedDraft({ roomId: this.activeRoom, identityAddress: IDENTITY }, KEY_MATERIAL)?.save(draft);
      this.composer[this.activeRoom] = draft;
      this.waiting[this.activeRoom] = null;
    }
    clearFirstUnlockDraft();
    this.handoffActive = false;
    this.unlocked = true;
    await this.composerMountSync();
  }

  async typeComposer(text: string): Promise<void> {
    if (this.terminated || !this.unlocked) return;
    this.trackPlaintext(text);
    openEncryptedDraft({ roomId: this.activeRoom, identityAddress: IDENTITY }, KEY_MATERIAL)?.save(text);
    this.composer[this.activeRoom] = nonemptyOrNull(text);
  }

  async sendComposer(): Promise<void> {
    if (this.terminated || !this.unlocked) return;
    openEncryptedDraft({ roomId: this.activeRoom, identityAddress: IDENTITY }, KEY_MATERIAL)?.save("");
    this.composer[this.activeRoom] = null;
  }

  lock(): void {
    if (this.terminated) return;
    clearWaitingDraftRoomSlots();
    lockXmtpIdentity();
    this.waiting = { "room-a": null, "room-b": null };
    this.handoffActive = false;
    this.unlocked = false;
    this.terminated = true;
  }

  logout(): void {
    if (this.terminated) return;
    useAuthStore.getState().logout();
    this.waiting = { "room-a": null, "room-b": null };
    this.handoffActive = false;
    this.unlocked = false;
    this.terminated = true;
  }

  async apply(action: MiddleAction): Promise<void> {
    switch (action.kind) {
      case "type-waiting":
        await this.typeWaiting(action.text);
        return;
      case "start-unlock":
        this.startUnlock();
        return;
      case "cancel-unlock":
        this.cancelUnlock();
        return;
      case "complete-unlock":
        await this.completeUnlock();
        return;
      case "switch":
        await this.switchRoom(action.room, action.activateFirst);
        return;
      case "type-composer":
        await this.typeComposer(action.text);
        return;
      case "send-composer":
        await this.sendComposer();
        return;
    }
  }

  async assertConsistent(): Promise<void> {
    for (const room of ["room-a", "room-b"] as const) {
      expect(peekWaitingDraftForRoom(room)).toBe(this.waiting[room] ?? "");
    }
    for (const room of ["room-a", "room-b"] as const) {
      expect(openEncryptedDraft({ roomId: room, identityAddress: IDENTITY }, KEY_MATERIAL)?.text || null).toBe(this.composer[room]);
    }

    const stored = storedWebStorageText();
    for (const plaintext of this.plaintexts) {
      expect(stored).not.toContain(plaintext);
    }
  }
}

const textArb = fc.oneof(
  fc.constant(""),
  printableUnicodeText(8, 48),
);
const seedTextArb = printableUnicodeText(8, 48);
const roomArb = fc.constantFrom<RoomId>("room-a", "room-b");
const middleActionArb: fc.Arbitrary<MiddleAction> = fc.oneof(
  textArb.map((text) => ({ kind: "type-waiting" as const, text })),
  fc.constant({ kind: "start-unlock" as const }),
  fc.constant({ kind: "cancel-unlock" as const }),
  fc.constant({ kind: "complete-unlock" as const }),
  fc.record({ room: roomArb, activateFirst: fc.boolean() }).map((value) => ({ kind: "switch" as const, ...value })),
  textArb.map((text) => ({ kind: "type-composer" as const, text })),
  fc.constant({ kind: "send-composer" as const }),
);

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  clearWaitingDraftRoomSlots();
  lockXmtpIdentity();
  useAuthStore.setState({ user, token: "property-token", isAuthenticated: true });
});

describe("waiting draft room isolation properties", () => {
  it("randomized room switches, unlocks, composer writes, sends, and final lock/logout lose nothing and leak no plaintext", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.record({
          draftA: seedTextArb,
          firstSwitchOrder: fc.boolean(),
          middle: fc.array(middleActionArb, { minLength: 1, maxLength: 8 }),
          returnSwitchOrder: fc.boolean(),
          tail: fc.array(middleActionArb, { minLength: 0, maxLength: 4 }),
          terminal: fc.constantFrom<TerminalAction>("lock", "logout"),
        }),
        async ({ draftA, firstSwitchOrder, middle, returnSwitchOrder, tail, terminal }) => {
          const harness = new WaitingDraftProductHarness();
          const draftAText = `room-a waiting seed:${draftA}`;
          harness.trackPlaintext(draftAText);

          await harness.typeWaiting(draftAText);
          harness.startUnlock();
          await harness.switchRoom("room-b", firstSwitchOrder);
          for (const action of middle) await harness.apply(action);

          await harness.switchRoom("room-a", returnSwitchOrder);
          for (const action of tail) await harness.apply(action);

          if (!harness.unlocked) {
            if (!harness.handoffActive) harness.startUnlock();
            await harness.completeUnlock();
          }
          if (terminal === "lock") harness.lock();
          else harness.logout();

          await harness.assertConsistent();
          expect(peekWaitingDraftForRoom("room-a")).toBe("");
          expect(peekWaitingDraftForRoom("room-b")).toBe("");
        },
      ),
      { seed: propertySeed(43), numRuns: PROPERTY_RUNS },
    );
  });
});
