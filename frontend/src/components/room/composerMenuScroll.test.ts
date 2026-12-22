// @vitest-environment jsdom
import { expect, it } from "vitest";
import { scrollComposerOptionIntoView } from "./composerMenuScroll";

function rect(top: number, bottom: number): DOMRect {
  return { top, bottom, left: 0, right: 100, width: 100, height: bottom - top, x: 0, y: top, toJSON: () => ({}) } as DOMRect;
}

it("scrolls only the nearest option list when moving below the visible options", () => {
  const menu = document.createElement("div");
  menu.setAttribute("role", "listbox");
  const option = document.createElement("button");
  menu.append(option);
  document.body.append(menu);
  menu.getBoundingClientRect = () => rect(100, 200);
  option.getBoundingClientRect = () => rect(210, 240);
  menu.scrollTop = 100;

  scrollComposerOptionIntoView(option);

  expect(menu.scrollTop).toBe(140);
  menu.remove();
});

it("scrolls upward within the nearest option list without touching document scroll", () => {
  const menu = document.createElement("div");
  menu.setAttribute("role", "listbox");
  const group = document.createElement("div");
  const option = document.createElement("button");
  group.append(option);
  menu.append(group);
  document.body.append(menu);
  menu.getBoundingClientRect = () => rect(100, 200);
  option.getBoundingClientRect = () => rect(70, 90);
  menu.scrollTop = 100;

  scrollComposerOptionIntoView(option);

  expect(menu.scrollTop).toBe(70);
  menu.remove();
});
