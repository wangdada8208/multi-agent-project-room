// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fc from "fast-check";
import type { RoomTemplateInfo } from "../../lib/api";
import { TemplatePicker } from "./TemplatePicker";

const templates: RoomTemplateInfo[] = ["代码评审", "创意讨论", "方案辩论"].map((name, index) => ({
  id: `template-${index}`, key: `template-${index}`, name, description: null, icon: "", team_config_markdown: null,
}));
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

function Picker({ initial, options }: { initial: string | null; options: readonly RoomTemplateInfo[] }) {
  const [key, setKey] = useState(initial);
  return <TemplatePicker templates={options} selectedKey={key} onSelect={(template) => setKey(template?.key ?? null)} />;
}

function radios() {
  return [...host.querySelectorAll<HTMLButtonElement>('[role="radio"]')];
}

it.each([
  [0, "ArrowLeft", 0],
  [0, "ArrowUp", 0],
  [0, "ArrowDown", 1],
  [1, "ArrowRight", 2],
  [1, "Home", 0],
  [2, "ArrowDown", 3],
  [3, "ArrowRight", 3],
  [3, "ArrowUp", 2],
  [0, "End", 3],
  [3, "Home", 0],
] as const)("moves from option %s with %s to option %s", (start, key, expected) => {
  act(() => root.render(<Picker initial={templates[start]?.key ?? null} options={templates} />));
  const startButton = radios()[start];
  startButton.focus();
  act(() => { startButton.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true })); });
  expect(document.activeElement).toBe(radios()[expected]);
  expect(radios().map((radio) => radio.tabIndex)).toEqual(radios().map((_, index) => index === expected ? 0 : -1));
  expect(radios().filter((radio) => radio.getAttribute("aria-checked") === "true")).toEqual([radios()[expected]]);
});

it("keeps a single reachable blank option when a saved template disappears", () => {
  fc.assert(fc.property(fc.integer({ min: 0, max: templates.length }), fc.nat(), (count, id) => {
    act(() => root.render(<TemplatePicker templates={templates.slice(0, count)} selectedKey={`missing-${id}`} onSelect={() => {}} />));
    const blank = radios().at(-1);
    expect(blank?.textContent).toContain("空白房间");
    expect(radios().filter((radio) => radio.tabIndex === 0)).toEqual([blank]);
    expect(radios().filter((radio) => radio.getAttribute("aria-checked") === "true")).toEqual([blank]);
  }), { seed: 179_302, numRuns: 16 });
});

it("replaces internal terminology in both a template name and its description", () => {
  const template = { ...templates[0], name: "Agent 协作", description: "XMTP Hub scopes" };
  act(() => root.render(<Picker initial={template.key} options={[template]} />));
  expect(radios()[0].textContent).toContain("助手协作");
  expect(radios()[0].textContent).toContain("加密聊天服务中心权限");
  expect(radios()[0].textContent).not.toMatch(/Agent|XMTP|Hub|scopes/i);
});
