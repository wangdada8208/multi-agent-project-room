import {
  clearFirstUnlockDraft,
  currentFirstUnlockDraft,
  rememberFirstUnlockDraft,
} from "../../lib/xmtpUnlockSession";
import { useAuthStore } from "../../stores/authStore";

const inactiveWaitingDrafts = new Map<string, string>();
let activeWaitingDraftRoomId: string | null = null;

function writeActiveWaitingDraft(text: string): void {
  if (text) rememberFirstUnlockDraft(text);
  else clearFirstUnlockDraft();
}

function captureActiveWaitingDraft(): void {
  if (!activeWaitingDraftRoomId) return;
  const draft = currentFirstUnlockDraft();
  if (draft) inactiveWaitingDrafts.set(activeWaitingDraftRoomId, draft);
  else inactiveWaitingDrafts.delete(activeWaitingDraftRoomId);
}

function takeInactiveWaitingDraft(roomId: string): string {
  const draft = inactiveWaitingDrafts.get(roomId) ?? "";
  inactiveWaitingDrafts.delete(roomId);
  return draft;
}

export function activateWaitingDraftRoom(roomId: string): void {
  if (!roomId || activeWaitingDraftRoomId === roomId) return;
  captureActiveWaitingDraft();
  activeWaitingDraftRoomId = roomId;
  writeActiveWaitingDraft(takeInactiveWaitingDraft(roomId));
}

export function deactivateWaitingDraftRoom(roomId: string): void {
  if (!roomId || activeWaitingDraftRoomId !== roomId) return;
  captureActiveWaitingDraft();
  activeWaitingDraftRoomId = null;
  clearFirstUnlockDraft();
}

export function preserveWaitingDraftBeforeRelock(): void {
  captureActiveWaitingDraft();
}

export function restoreWaitingDraftAfterRelock(): void {
  if (!activeWaitingDraftRoomId) return;
  writeActiveWaitingDraft(takeInactiveWaitingDraft(activeWaitingDraftRoomId));
}

export function peekWaitingDraftForRoom(roomId: string): string {
  if (!roomId) return "";
  if (activeWaitingDraftRoomId === roomId) return currentFirstUnlockDraft();
  return inactiveWaitingDrafts.get(roomId) ?? "";
}

export function discardWaitingDraftForRoom(roomId: string): void {
  if (!roomId) return;
  inactiveWaitingDrafts.delete(roomId);
  if (activeWaitingDraftRoomId === roomId) clearFirstUnlockDraft();
}

export function clearWaitingDraftRoomSlots(): void {
  inactiveWaitingDrafts.clear();
  activeWaitingDraftRoomId = null;
  clearFirstUnlockDraft();
}

useAuthStore.subscribe((state, previousState) => {
  if (previousState.isAuthenticated && !state.isAuthenticated) clearWaitingDraftRoomSlots();
});
