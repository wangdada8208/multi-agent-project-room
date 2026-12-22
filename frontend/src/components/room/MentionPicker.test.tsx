// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import type { MentionCandidate } from "../../lib/domain/mentions";
import { Composer } from "./Composer";
import { groupMentionCandidates, mentionBusyHint, mentionOptionId, recipientRefFromMentionCandidate } from "./MentionPicker";

it("groups mentions, skips paused seats, and leaves composition to the input method", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const send = vi.fn(() => true);
  const items: MentionCandidate[] = [
    { id: "muse", name: "Muse", actor: "cloud", disabled: false, status: "已入群" },
    { id: "codex", name: "Codex", actor: "local", disabled: true },
    { id: "lin", name: "林溪", actor: "human", disabled: false },
  ];
  const key = (input: HTMLTextAreaElement, name: string, isComposing = false) =>
    input.dispatchEvent(new KeyboardEvent("keydown", { key: name, isComposing, bubbles: true, cancelable: true }));

  try {
    act(() => root.render(<Composer disabled={false} onlineAgents={[]} candidates={items} onSend={send} />));
    const input = host.querySelector("textarea");
    if (!input) throw new Error("Missing composer textarea");
    act(() => {
      const trigger = host.querySelector<HTMLButtonElement>('button[aria-label="提及成员"]');
      trigger?.click();
    });
    expect(input.value).toBe("@");
    expect(document.body.querySelector(".wb-mentions-shell")?.parentElement).toBe(document.body);
    expect([...document.body.querySelectorAll('.wb-mentions [role="group"]')].map((group) => group.getAttribute("aria-label"))).toEqual(["助手", "成员"]);
    expect(document.body.querySelector('[role="option"][disabled]')?.textContent).toContain("已暂停");
    expect(document.body.querySelector(".wb-mentions-shell .lg-drawn")).toBeNull();
    expect(document.body.querySelector(".wb-mentions-shell footer")?.textContent).toBe("↑↓ 选择 · Enter 确认 · Esc 关闭");
    for (const jargon of ["Agent", "XMTP", "MCP", "Hub", "scope", "0x"]) {
      expect(document.body.textContent).not.toContain(jargon);
    }
    act(() => { key(input, "Enter", true); });
    expect(input.value).toBe("@");
    expect(send).not.toHaveBeenCalled();
    act(() => { key(input, "ArrowDown"); });
    act(() => { key(input, "Tab"); });
    expect(input.value).toBe("");
    expect(host.textContent).toContain("给 林溪");
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
    if (!setter) throw new Error("Missing textarea value setter");
    act(() => {
      setter.call(input, "请总结这段讨论");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(host.querySelector(".wb-send")?.getAttribute("data-state")).toBe("ready");
    expect(document.body.querySelector('[role="listbox"]')).toBeNull();
    expect(send).not.toHaveBeenCalled();
    await act(async () => { key(input, "Enter"); });
    expect(send).toHaveBeenCalledWith("@林溪 请总结这段讨论", "human");
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("suggests an idle substitute only when the highlighted assistant is busy or blocked", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const items: MentionCandidate[] = [
    { id: "muse", name: "Muse", actor: "cloud", disabled: false },
    { id: "codex", name: "Codex", actor: "local", disabled: false },
    { id: "lin", name: "林溪", actor: "local", disabled: false },
    { id: "yu", name: "小雨", actor: "cloud", disabled: false },
  ];
  const busy = new Map([
    ["muse", { workState: "working" }], ["codex", { workState: "idle" }],
    ["lin", { workState: "blocked" }], ["yu", { workState: "needs_review" }],
  ]);
  const hint = mentionBusyHint(items[0], items, busy);
  expect(hint?.text).toContain("正在干活");
  expect(hint?.substitute?.id).toBe("codex");
  const blocked = new Map([["muse", { workState: "blocked" }], ["codex", { workState: "working" }]]);
  const blockedHint = mentionBusyHint(items[0], items.slice(0, 2), blocked);
  expect(blockedHint?.text).toContain("卡住了");
  expect(blockedHint?.substitute).toBeUndefined();
  expect(mentionBusyHint(items[1], items, busy)).toBeNull();

  try {
    act(() => root.render(
      <Composer disabled={false} onlineAgents={[]} candidates={items} seatWorkStates={busy} onSend={() => true} />,
    ));
    const input = host.querySelector("textarea");
    if (!input) throw new Error("Missing composer textarea");
    act(() => {
      host.querySelector<HTMLButtonElement>('button[aria-label="提及成员"]')?.click();
    });
    expect(document.body.textContent).toContain("正在干活，可能会回复慢一点");
    expect([...document.body.querySelectorAll('[role="option"] .wb-mentions__status')].map((status) => status.textContent))
      .toEqual(["正在干活", "空闲", "等你拍板", "等你验收"]);
    const switchButton = [...document.body.querySelectorAll("button")].find((button) => button.textContent?.includes("改找 Codex"));
    expect(switchButton).toBeDefined();
    act(() => { switchButton?.click(); });
    // 选择后 @Muse 被移除、收件人胶囊里出现 Codex（与既有「给 林溪」契约同源）
    expect(input.value).not.toContain("@");
    expect(host.textContent).toContain("给 Codex");
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  }
});

it("renders a plain empty state and skips busy hints for humans, shortcuts, or pending seats", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const pending: MentionCandidate = { id: "p", name: "待加入助手", actor: "cloud", disabled: false, status: "待入群" };
  const human: MentionCandidate = { id: "h", name: "小陈", actor: "human", disabled: false };
  const states = new Map([
    ["p", { workState: "working" }],
    ["h", { workState: "blocked" }],
  ]);
  expect(mentionBusyHint(pending, [pending], states)).toBeNull();
  expect(mentionBusyHint(human, [human], states)).toBeNull();
  try {
    act(() => root.render(
      <Composer disabled={false} onlineAgents={[]} candidates={[pending]} onSend={() => true} />,
    ));
    const input = host.querySelector("textarea");
    if (!input) throw new Error("Missing composer textarea");
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
      setter?.call(input, "@不存在的人");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(document.body.querySelector(".composer-menu__empty")?.textContent).toBe("没找到可提及的人或助手");
    expect(document.body.querySelector(".wb-mentions__busy")).toBeNull();
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("groups shortcut, assistant, and human mention candidates in stable order", () => {
  const candidates: MentionCandidate[] = [
    { id: "h1", name: "林溪", actor: "human", disabled: false },
    { id: "c1", name: "Claude", actor: "cloud", disabled: false },
    { id: "s1", name: "全体", actor: "shortcut", disabled: false },
    { id: "l1", name: "Codex", actor: "local", disabled: false },
  ];
  const grouped = groupMentionCandidates(candidates);
  expect(grouped.map((g) => [g.label, g.items.map((i) => i.id)])).toEqual([
    ["快捷", ["s1"]],
    ["助手", ["c1", "l1"]],
    ["成员", ["h1"]],
  ]);
});

it("maps human and assistant candidates to the right recipient kind", () => {
  expect(recipientRefFromMentionCandidate({ id: "h1", name: "小王", actor: "human", disabled: false }))
    .toEqual({ key: "h1", label: "小王", kind: "human" });
  expect(recipientRefFromMentionCandidate({ id: "c1", name: "Muse", actor: "cloud", disabled: false }))
    .toEqual({ key: "c1", label: "Muse", kind: "assistant" });
});

it("encodes mention option ids safely for special characters", () => {
  expect(mentionOptionId("picker", "agent:a/b c")).toBe("picker-agent%3Aa%2Fb%20c");
});

it("skips disabled assistants when selecting a substitute for a busy seat", () => {
  const items: MentionCandidate[] = [
    { id: "a", name: "Alpha", actor: "cloud", disabled: false },
    { id: "b", name: "Beta", actor: "local", disabled: true },
    { id: "c", name: "Gamma", actor: "cloud", disabled: false },
  ];
  const hint = mentionBusyHint(items[0], items, new Map([["a", "working"], ["b", "idle"], ["c", "idle"]]));
  expect(hint?.substitute?.id).toBe("c");
});

it("returns null busy hint when candidate is missing or disabled", () => {
  const disabled: MentionCandidate = { id: "d", name: "已停用", actor: "local", disabled: true };
  expect(mentionBusyHint(undefined, [disabled], new Map([["d", "working"]]))).toBeNull();
  expect(mentionBusyHint(disabled, [disabled], new Map([["d", "working"]]))).toBeNull();
});
