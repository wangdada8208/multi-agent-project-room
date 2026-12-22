// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isEditableShortcutTarget, useGlobalShortcuts, type GlobalShortcutActions } from "./useGlobalShortcuts";

function Harness({ actions, page }: { actions: GlobalShortcutActions; page?: "room" | "agents" | "approvals" | "workspace" }) {
  useGlobalShortcuts(actions, page);
  return null;
}

describe("useGlobalShortcuts", () => {
  let host: HTMLDivElement;
  let root: Root;
  let actions: { [K in keyof GlobalShortcutActions]: ReturnType<typeof vi.fn<GlobalShortcutActions[K]>> };

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    actions = {
      toggleCommandPalette: vi.fn<GlobalShortcutActions["toggleCommandPalette"]>(),
      focusRoomSearch: vi.fn<GlobalShortcutActions["focusRoomSearch"]>(),
      openCreateRoom: vi.fn<GlobalShortcutActions["openCreateRoom"]>(),
      closeTopLayer: vi.fn<GlobalShortcutActions["closeTopLayer"]>().mockReturnValue(true),
      showShortcutHelp: vi.fn<GlobalShortcutActions["showShortcutHelp"]>(),
      goHome: vi.fn<GlobalShortcutActions["goHome"]>(),
      goApprovals: vi.fn<GlobalShortcutActions["goApprovals"]>(),
      goAgents: vi.fn<GlobalShortcutActions["goAgents"]>(),
      goFirstAttention: vi.fn<GlobalShortcutActions["goFirstAttention"]>(),
      goPreviousRoom: vi.fn<GlobalShortcutActions["goPreviousRoom"]>(),
      goNextRoom: vi.fn<GlobalShortcutActions["goNextRoom"]>(),
    };
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root.render(<Harness actions={actions} />));
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    document.body.innerHTML = "";
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function press(key: string, init: KeyboardEventInit = {}, target: EventTarget = window) {
    const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
    act(() => {
      target.dispatchEvent(event);
    });
    return event;
  }

  it("triggers all five real shortcuts from the workspace", () => {
    const ctrlK = press("k", { ctrlKey: true });
    expect(actions.toggleCommandPalette).toHaveBeenCalledTimes(1);
    expect(ctrlK.defaultPrevented).toBe(true);

    press("/", {}, document.body);
    expect(actions.focusRoomSearch).toHaveBeenCalledTimes(1);

    press("n", {}, document.body);
    expect(actions.openCreateRoom).toHaveBeenCalledTimes(1);

    press("?", {}, document.body);
    expect(actions.showShortcutHelp).toHaveBeenCalledTimes(1);

    const escape = press("Escape", {}, document.body);
    expect(actions.closeTopLayer).toHaveBeenCalledTimes(1);
    expect(escape.defaultPrevented).toBe(true);
  });

  it("treats Meta+K the same as Ctrl+K", () => {
    press("k", { metaKey: true }, document.body);
    expect(actions.toggleCommandPalette).toHaveBeenCalledTimes(1);
  });

  it("runs the four G sequences inside one quick window", () => {
    press("g", {}, document.body);
    const home = press("h", {}, document.body);
    expect(actions.goHome).toHaveBeenCalledTimes(1);
    expect(home.defaultPrevented).toBe(true);

    press("g", {}, document.body);
    press("p", {}, document.body);
    expect(actions.goApprovals).toHaveBeenCalledTimes(1);

    press("g", {}, document.body);
    press("a", {}, document.body);
    expect(actions.goAgents).toHaveBeenCalledTimes(1);

    press("g", {}, document.body);
    press("u", {}, document.body);
    expect(actions.goFirstAttention).toHaveBeenCalledTimes(1);
  });

  it("expires the G sequence after 800 milliseconds", () => {
    vi.useFakeTimers();
    press("g", {}, document.body);
    act(() => {
      vi.advanceTimersByTime(801);
    });
    press("h", {}, document.body);

    expect(actions.goHome).not.toHaveBeenCalled();
  });

  it("drops an unknown G sequence and still lets the second key do its own work", () => {
    press("g", {}, document.body);
    press("n", {}, document.body);

    expect(actions.goHome).not.toHaveBeenCalled();
    expect(actions.openCreateRoom).toHaveBeenCalledTimes(1);
  });

  it("moves between rooms with Alt arrows, brackets, and J or K", () => {
    const altDown = press("ArrowDown", { altKey: true }, document.body);
    const altUp = press("ArrowUp", { altKey: true }, document.body);
    expect(actions.goNextRoom).toHaveBeenCalledTimes(1);
    expect(actions.goPreviousRoom).toHaveBeenCalledTimes(1);
    expect(altDown.defaultPrevented).toBe(true);
    expect(altUp.defaultPrevented).toBe(true);

    press("]", {}, document.body);
    press("j", {}, document.body);
    press("[", {}, document.body);
    press("k", {}, document.body);
    expect(actions.goNextRoom).toHaveBeenCalledTimes(3);
    expect(actions.goPreviousRoom).toHaveBeenCalledTimes(3);
  });

  it("uses plain arrow keys only when focus is inside the left rail", () => {
    const railLink = document.createElement("a");
    railLink.className = "rail-link";
    const rail = document.createElement("nav");
    rail.className = "app-rail";
    rail.appendChild(railLink);
    document.body.appendChild(rail);

    press("ArrowDown", {}, document.body);
    expect(actions.goNextRoom).not.toHaveBeenCalled();

    press("ArrowDown", {}, railLink);
    press("ArrowUp", {}, railLink);
    expect(actions.goNextRoom).toHaveBeenCalledTimes(1);
    expect(actions.goPreviousRoom).toHaveBeenCalledTimes(1);
  });

  it("does not fire single-key shortcuts while typing in inputs, textareas, selects, or editable content", () => {
    const input = document.createElement("input");
    const textarea = document.createElement("textarea");
    const select = document.createElement("select");
    const editable = document.createElement("div");
    editable.contentEditable = "true";
    document.body.append(input, textarea, select, editable);

    expect(isEditableShortcutTarget(input)).toBe(true);
    press("/", {}, input);
    press("n", {}, textarea);
    press("?", {}, select);
    press("/", {}, editable);
    press("g", {}, input);
    press("h", {}, input);
    press("[", {}, input);
    press("]", {}, textarea);
    press("ArrowDown", { altKey: true }, input);

    expect(actions.focusRoomSearch).not.toHaveBeenCalled();
    expect(actions.openCreateRoom).not.toHaveBeenCalled();
    expect(actions.showShortcutHelp).not.toHaveBeenCalled();
    expect(actions.goHome).not.toHaveBeenCalled();
    expect(actions.goPreviousRoom).not.toHaveBeenCalled();
    expect(actions.goNextRoom).not.toHaveBeenCalled();
  });

  it("keeps Ctrl+K available inside an input but ignores modified single-letter keys", () => {
    const input = document.createElement("input");
    document.body.appendChild(input);

    press("k", { ctrlKey: true }, input);
    press("n", { ctrlKey: true }, document.body);
    press("/", { altKey: true }, document.body);
    press("?", { metaKey: true }, document.body);
    press("g", { ctrlKey: true }, document.body);
    press("[", { metaKey: true }, document.body);

    expect(actions.toggleCommandPalette).toHaveBeenCalledTimes(1);
    expect(actions.openCreateRoom).not.toHaveBeenCalled();
    expect(actions.focusRoomSearch).not.toHaveBeenCalled();
    expect(actions.showShortcutHelp).not.toHaveBeenCalled();
    expect(actions.goPreviousRoom).not.toHaveBeenCalled();
  });

  it("ignores composing input-method key events", () => {
    press("g", { isComposing: true }, document.body);
    press("h", {}, document.body);
    press("]", { isComposing: true }, document.body);
    press("?", { isComposing: true }, document.body);

    expect(actions.goHome).not.toHaveBeenCalled();
    expect(actions.goNextRoom).not.toHaveBeenCalled();
    expect(actions.showShortcutHelp).not.toHaveBeenCalled();
  });

  it("ignores input-method key events whose only composing signal is keyCode 229", () => {
    const event = new KeyboardEvent("keydown", { key: "j", bubbles: true, cancelable: true });
    Object.defineProperty(event, "keyCode", { value: 229 });
    act(() => {
      document.body.dispatchEvent(event);
    });

    expect(actions.goNextRoom).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it("does not navigate while a modal layer is open", () => {
    const modal = document.createElement("section");
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    document.body.appendChild(modal);

    press("g", {}, document.body);
    press("h", {}, document.body);
    press("]", {}, document.body);
    press("ArrowDown", { altKey: true }, document.body);

    expect(actions.goHome).not.toHaveBeenCalled();
    expect(actions.goNextRoom).not.toHaveBeenCalled();
  });

  it("lets Escape continue to local dialogs when no palette layer is open", () => {
    actions.closeTopLayer.mockReturnValue(false);
    const event = press("Escape", {}, document.body);
    expect(event.defaultPrevented).toBe(false);
  });

  it("uses Ctrl+F or Meta+F only when the room search trigger is available", () => {
    const blocked = press("f", { ctrlKey: true }, document.body);
    expect(actions.focusRoomSearch).not.toHaveBeenCalled();
    expect(blocked.defaultPrevented).toBe(false);

    const trigger = document.createElement("button");
    trigger.setAttribute("data-room-search-trigger", "");
    document.body.appendChild(trigger);
    const accepted = press("f", { metaKey: true }, document.body);
    expect(actions.focusRoomSearch).toHaveBeenCalledTimes(1);
    expect(accepted.defaultPrevented).toBe(true);

    trigger.disabled = true;
    const disabled = press("f", { ctrlKey: true }, document.body);
    expect(actions.focusRoomSearch).toHaveBeenCalledTimes(1);
    expect(disabled.defaultPrevented).toBe(false);
  });

  it("yields J and K on the approvals page while keeping bracket room navigation", () => {
    act(() => root.render(<Harness actions={actions} page="approvals" />));

    const jEvent = press("j", {}, document.body);
    const kEvent = press("k", {}, document.body);
    expect(actions.goNextRoom).not.toHaveBeenCalled();
    expect(actions.goPreviousRoom).not.toHaveBeenCalled();
    expect(jEvent.defaultPrevented).toBe(false);
    expect(kEvent.defaultPrevented).toBe(false);

    press("]", {}, document.body);
    press("[", {}, document.body);
    expect(actions.goNextRoom).toHaveBeenCalledTimes(1);
    expect(actions.goPreviousRoom).toHaveBeenCalledTimes(1);
  });

});
