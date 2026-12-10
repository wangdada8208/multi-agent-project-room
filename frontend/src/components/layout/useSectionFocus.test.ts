// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { nextSection, useSectionFocus } from "./useSectionFocus";

it("wraps in both directions and skips a navigation cycle without zones", () => {
  expect(nextSection(-1, 3, false)).toBe(0);
  expect(nextSection(-1, 3, true)).toBe(2);
  expect(nextSection(2, 3, false)).toBe(0);
  expect(nextSection(0, 3, true)).toBe(2);
  expect(nextSection(0, 0, false)).toBe(-1);
});

it("moves between visible zones and leaves editables and modal focus alone", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const shell = document.body.appendChild(document.createElement("div"));
  shell.innerHTML = '<aside data-section="nav"><button class="app-rail__quick-jump">搜索</button></aside>'
    + '<main data-section="main"><button>房间</button><input><aside data-section="panel"><button>清单</button></aside></main>';
  const [rail, main, panel] = shell.querySelectorAll("button");
  for (const button of [rail, main, panel]) {
    Object.defineProperty(button, "checkVisibility", { value: () => !button.hidden });
  }
  const root = createRoot(host);
  function Harness() {
    useSectionFocus({ current: shell }, false);
    return null;
  }
  function press(init?: KeyboardEventInit) {
    const event = new KeyboardEvent("keydown", { key: "F6", bubbles: true, cancelable: true, ...init });
    document.activeElement?.dispatchEvent(event);
    return event.defaultPrevented;
  }
  try {
    act(() => root.render(createElement(Harness)));
    expect(press()).toBe(true);
    expect(document.activeElement).toBe(rail);
    press();
    expect(document.activeElement).toBe(main);
    press();
    expect(document.activeElement).toBe(panel);
    press();
    expect(document.activeElement).toBe(rail);
    press({ shiftKey: true });
    expect(document.activeElement).toBe(panel);
    panel.hidden = true;
    rail.focus();
    press({ shiftKey: true });
    expect(document.activeElement).toBe(main);
    expect(press({ isComposing: true })).toBe(false);
    const input = shell.querySelector("input")!;
    input.focus();
    expect(press()).toBe(false);
    expect(document.activeElement).toBe(input);
    const modal = document.body.appendChild(document.createElement("dialog"));
    modal.setAttribute("open", "");
    main.focus();
    expect(press()).toBe(false);
    modal.remove();
  } finally {
    act(() => root.unmount());
    shell.remove();
    host.remove();
    vi.unstubAllGlobals();
  }
});
