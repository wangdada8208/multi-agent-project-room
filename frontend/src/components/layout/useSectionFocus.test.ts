// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { nextSection, useSectionFocus } from "./useSectionFocus";

describe("nextSection", () => {
  it("wraps in both directions and skips a navigation cycle without zones", () => {
    expect(nextSection(-1, 3, false)).toBe(0);
    expect(nextSection(-1, 3, true)).toBe(2);
    expect(nextSection(2, 3, false)).toBe(0);
    expect(nextSection(0, 3, true)).toBe(2);
    expect(nextSection(0, 0, false)).toBe(-1);
  });

  it("handles negative, out-of-range, and non-finite inputs", () => {
    expect(nextSection(9, 3, false)).toBe(0);
    expect(nextSection(9, 3, true)).toBe(2);
    expect(nextSection(Number.NaN, 3, false)).toBe(0);
    expect(nextSection(0, -2, false)).toBe(-1);
    expect(nextSection(0, Number.POSITIVE_INFINITY, false)).toBe(-1);
    expect(nextSection(0, 1, false)).toBe(0);
    expect(nextSection(0, 1, true)).toBe(0);
  });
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
    expect(press({ keyCode: 229 })).toBe(false);
    expect(press({ ctrlKey: true })).toBe(false);
    expect(press({ metaKey: true })).toBe(false);
    expect(press({ altKey: true })).toBe(false);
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

describe("useSectionFocus Wave 202C guards", () => {
  function withShell(html: string, navOpen: boolean, run: (shell: HTMLDivElement) => void) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.body.appendChild(document.createElement("div"));
    const shell = document.body.appendChild(document.createElement("div"));
    shell.innerHTML = html;
    const root = createRoot(host);
    function Harness() {
      useSectionFocus({ current: shell }, navOpen);
      return null;
    }
    try {
      act(() => root.render(createElement(Harness)));
      run(shell);
    } finally {
      act(() => root.unmount());
      shell.remove();
      host.remove();
      vi.unstubAllGlobals();
    }
  }

  function fireF6(init?: KeyboardEventInit) {
    const event = new KeyboardEvent("keydown", { key: "F6", bubbles: true, cancelable: true, ...init });
    document.activeElement?.dispatchEvent(event);
    return event.defaultPrevented;
  }

  it("skips disabled, aria-disabled, negative tabindex, and inert controls", () => {
    withShell(
      '<main data-section="main">'
      + '<button disabled>禁用</button>'
      + '<button aria-disabled="true">假禁用</button>'
      + '<button tabindex="-1">负索引</button>'
      + '<div inert><button>惰性</button></div>'
      + '<button id="real">可用</button>'
      + "</main>",
      false,
      (shell) => {
        expect(fireF6()).toBe(true);
        expect(document.activeElement).toBe(shell.querySelector("#real"));
      },
    );
  });

  it("stays idle when mobile nav drawer is open", () => {
    withShell('<main data-section="main"><button>主体</button></main>', true, () => {
      expect(fireF6()).toBe(false);
    });
  });

  it("falls back to complementary landmark when data-section=panel is absent", () => {
    withShell(
      '<main data-section="main"><button id="m">主区</button><aside role="complementary"><button id="p">面板</button></aside></main>',
      false,
      (shell) => {
        expect(fireF6()).toBe(true);
        expect(document.activeElement).toBe(shell.querySelector("#m"));
        expect(fireF6()).toBe(true);
        expect(document.activeElement).toBe(shell.querySelector("#p"));
      },
    );
  });

  it("cycles through mobile bottom tabs without crashing when checkVisibility is absent", () => {
    withShell(
      '<nav class="app-mobile-tabs"><a href="/home" id="tab">首页</a></nav>'
      + '<main data-section="main"><button id="m">房间</button></main>',
      false,
      (shell) => {
        expect(fireF6()).toBe(true);
        expect(document.activeElement).toBe(shell.querySelector("#tab"));
        expect(fireF6()).toBe(true);
        expect(document.activeElement).toBe(shell.querySelector("#m"));
      },
    );
  });
});
