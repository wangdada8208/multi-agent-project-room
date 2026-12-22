import { useEffect, useRef } from "react";
import { G_SEQUENCE_TIMEOUT_MS, resolveGSequenceTarget } from "../lib/domain/approvalsAndWorkspaceHooks";

export interface GlobalShortcutActions {
  toggleCommandPalette: () => void;
  focusRoomSearch: () => void;
  openCreateRoom: () => void;
  closeTopLayer: () => boolean;
  showShortcutHelp: () => void;
  goHome: () => void;
  goApprovals: () => void;
  goAgents: () => void;
  goFirstAttention: () => void;
  goPreviousRoom: () => void;
  goNextRoom: () => void;
}

const G_SEQUENCE_WINDOW_MS = G_SEQUENCE_TIMEOUT_MS;

export function isEditableShortcutTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target.contentEditable === "true") return true;
  const editable = target.closest("[contenteditable]");
  if (editable && editable.getAttribute("contenteditable") !== "false") return true;
  return ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export function hasOpenModalLayer(): boolean {
  return Boolean(document.querySelector('dialog[open], [role="dialog"][aria-modal="true"], [vaul-drawer][data-state="open"]'));
}

function isRailTarget(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && Boolean(target.closest(".app-rail"));
}

export function useGlobalShortcuts(actions: GlobalShortcutActions, page: "room" | "agents" | "approvals" | "workspace" = "workspace") {
  const actionsRef = useRef(actions);
  const waitingForGRef = useRef(false);
  const gTimerRef = useRef<number | null>(null);

  useEffect(() => {
    actionsRef.current = actions;
  }, [actions]);

  useEffect(() => {
    function clearGSequence() {
      waitingForGRef.current = false;
      if (gTimerRef.current !== null) {
        window.clearTimeout(gTimerRef.current);
        gTimerRef.current = null;
      }
    }

    function startGSequence() {
      if (gTimerRef.current !== null) window.clearTimeout(gTimerRef.current);
      waitingForGRef.current = true;
      gTimerRef.current = window.setTimeout(() => {
        waitingForGRef.current = false;
        gTimerRef.current = null;
      }, G_SEQUENCE_WINDOW_MS);
    }

    function runGSequence(key: string): boolean {
      switch (resolveGSequenceTarget(key)) {
        case "home":
          actionsRef.current.goHome();
          return true;
        case "approvals":
          actionsRef.current.goApprovals();
          return true;
        case "agents":
          actionsRef.current.goAgents();
          return true;
        case "attention":
          actionsRef.current.goFirstAttention();
          return true;
        default:
          return false;
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      const key = event.key.toLowerCase();
      if ((event.metaKey || event.ctrlKey) && key === "k") {
        event.preventDefault();
        clearGSequence();
        actionsRef.current.toggleCommandPalette();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && key === "f") {
        const trigger = document.querySelector<HTMLButtonElement>("[data-room-search-trigger]");
        if (trigger && !trigger.disabled) {
          event.preventDefault();
          clearGSequence();
          actionsRef.current.focusRoomSearch();
          return;
        }
      }
      if (event.key === "Escape") {
        clearGSequence();
        if (actionsRef.current.closeTopLayer()) {
          event.preventDefault();
          event.stopPropagation();
        }
        return;
      }
      if (event.metaKey || event.ctrlKey) {
        clearGSequence();
        return;
      }
      if (isEditableShortcutTarget(event.target)) {
        clearGSequence();
        return;
      }
      if (hasOpenModalLayer()) {
        clearGSequence();
        return;
      }

      if (event.altKey) {
        if (key === "arrowdown" || key === "arrowup") {
          event.preventDefault();
          clearGSequence();
          if (key === "arrowdown") actionsRef.current.goNextRoom();
          else actionsRef.current.goPreviousRoom();
        }
        return;
      }

      if (key === "g") {
        event.preventDefault();
        if (!event.repeat) startGSequence();
        return;
      }

      const wasWaitingForG = waitingForGRef.current;
      if (wasWaitingForG) clearGSequence();
      if (wasWaitingForG && runGSequence(key)) {
        event.preventDefault();
        return;
      }

      const pageOwnsJK = page === "agents" || page === "approvals";
      if (key === "[" || (key === "k" && !pageOwnsJK)) {
        event.preventDefault();
        actionsRef.current.goPreviousRoom();
      } else if (key === "]" || (key === "j" && !pageOwnsJK)) {
        event.preventDefault();
        actionsRef.current.goNextRoom();
      } else if ((key === "arrowdown" || key === "arrowup") && isRailTarget(event.target)) {
        event.preventDefault();
        if (key === "arrowdown") actionsRef.current.goNextRoom();
        else actionsRef.current.goPreviousRoom();
      } else if (event.key === "/" && (page === "workspace" || page === "approvals")) {
        event.preventDefault();
        actionsRef.current.focusRoomSearch();
      } else if (key === "n") {
        event.preventDefault();
        actionsRef.current.openCreateRoom();
      } else if (event.key === "?") {
        event.preventDefault();
        actionsRef.current.showShortcutHelp();
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      clearGSequence();
    };
  }, [page]);
}
