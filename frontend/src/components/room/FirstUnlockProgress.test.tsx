// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HubSeatView } from "../../lib/localHelper";
import { AssistantQuickStart } from "./AssistantQuickStart";
import { FirstUnlockProgress, firstUnlockStepIndex } from "./FirstUnlockProgress";

function seatFixture(overrides: Partial<HubSeatView> = {}): HubSeatView {
  return {
    seat_id: "seat-claude",
    room_id: "room-1",
    agent_user_id: "agent-1",
    agent_display_name: "Claude Code",
    owner_user_id: "user-1",
    kind: "claude-code",
    trust_tier: "local-cli",
    xmtp_address: "addr-1",
    group_status: "added",
    source: "helper",
    paused_at: null,
    ...overrides,
  };
}

describe("FirstUnlockProgress", () => {
  let host: HTMLDivElement;
  let root: ReturnType<typeof createRoot>;

  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    act(() => root?.unmount());
    host?.remove();
    vi.unstubAllGlobals();
  });

  function render(stage: "opening" | "connecting" | "syncing" | "ready", slow = false) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root.render(<FirstUnlockProgress stage={stage} slow={slow} />));
    return host;
  }

  it("shows exactly four plain-language steps without engineering terms", () => {
    const view = render("connecting");
    const items = [...view.querySelectorAll("li")].map((item) => item.textContent);
    expect(items).toEqual([
      "打开本地锁",
      "连接私密房间",
      "同步历史消息",
      "准备就绪，可以发消息",
    ]);
    expect(view.querySelectorAll("li[data-step-state='done'] .t-success-check.is-drawn")).toHaveLength(1);
    expect(view.querySelectorAll("li[data-step-state='current'] .unlock-progress__active-bar")).toHaveLength(1);
    expect(view.querySelectorAll("li[data-step-state='pending'] .unlock-progress__ring")).toHaveLength(2);
    expect(view.textContent).not.toMatch(/XMTP|WASM|PBKDF2|vault|MLS|client|payload|token/i);
  });

  it("marks earlier steps done and the active step with aria-current", () => {
    const view = render("syncing");
    expect(view.querySelectorAll(".unlock-progress__done")).toHaveLength(2);
    expect(view.querySelector('[aria-current="step"]')?.textContent).toContain("同步历史消息");
  });

  it("treats ready as the final step and offers plain slow-network guidance", () => {
    const view = render("ready", true);
    expect(view.querySelectorAll(".unlock-progress__done")).toHaveLength(3);
    expect(view.querySelector('[aria-current="step"]')?.textContent).toContain("准备就绪，可以发消息");
    expect(view.textContent).toContain("可以重试或取消返回");
  });

  it("exposes matching data-stage and data-percent attributes for every stage", () => {
    const cases: Array<["opening" | "connecting" | "syncing" | "ready", string]> = [
      ["opening", "25"],
      ["connecting", "50"],
      ["syncing", "75"],
      ["ready", "100"],
    ];
    for (const [stage, percent] of cases) {
      const view = render(stage);
      const container = view.querySelector<HTMLElement>(".first-unlock-progress");
      expect(container?.dataset.stage).toBe(stage);
      expect(container?.dataset.percent).toBe(percent);
      act(() => root.unmount());
      host.remove();
    }
  });

  it("shows plain device-lock guidance during opening even before slow mode triggers", () => {
    const view = render("opening", false);
    expect(view.textContent).toContain("正在在这台设备解锁你的房间锁");
    expect(view.textContent).toContain("钥匙只留在你这台设备");
    expect(view.querySelector('[role="status"]')).toBeNull();
  });

  it("marks slow-network guidance as role=status without engineering jargon", () => {
    const view = render("syncing", true);
    const status = view.querySelector('[role="status"]');
    expect(status?.textContent).toContain("可以重试或取消返回");
    expect(status?.textContent).not.toMatch(/XMTP|WASM|PBKDF2|vault|MLS|Webhook|MCP/i);
  });

  it("keeps progressbar ARIA bounds and valuetext accurate across all steps", () => {
    const view = render("connecting");
    const bar = view.querySelector('[role="progressbar"]');
    expect(bar?.getAttribute("aria-valuemin")).toBe("1");
    expect(bar?.getAttribute("aria-valuemax")).toBe("4");
    expect(bar?.getAttribute("aria-valuenow")).toBe("2");
    expect(bar?.getAttribute("aria-valuetext")).toContain("第 2 步，共 4 步");
  });

  it("maps firstUnlockStepIndex deterministically for all four stages", () => {
    expect(firstUnlockStepIndex("opening")).toBe(0);
    expect(firstUnlockStepIndex("connecting")).toBe(1);
    expect(firstUnlockStepIndex("syncing")).toBe(2);
    expect(firstUnlockStepIndex("ready")).toBe(3);
  });

  it("returns null from AssistantQuickStart when onCommand is omitted or seats are empty", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root.render(<AssistantQuickStart seats={[seatFixture()]} roomId="room-1" />));
    expect(host.querySelector(".wb-assistant-start")).toBeNull();

    act(() => root.render(<AssistantQuickStart seats={[]} roomId="room-1" onCommand={vi.fn()} />));
    expect(host.querySelector(".wb-assistant-start")).toBeNull();
  });

  it("prefills assistant quick commands without auto-sending and uses plain device-lock copy", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const onCommand = vi.fn();
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root.render(<AssistantQuickStart seats={[seatFixture()]} roomId="room-1" onCommand={onCommand} />));
    expect(host.textContent).toContain("只在这台设备解锁后可见");
    expect(host.textContent).not.toMatch(/XMTP|MCP|Webhook|vault|智能助手/i);
    const firstCmd = host.querySelector<HTMLButtonElement>(".wb-assistant-start__commands button");
    act(() => firstCmd?.click());
    expect(onCommand).toHaveBeenCalledTimes(1);
    expect(onCommand.mock.calls[0]?.[0]).toMatch(/^@Claude Code /);
  });

  it("persists the selected assistant seat in localStorage when switching", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    const seats = [
      seatFixture({ seat_id: "seat-a", agent_display_name: "Claude Code", kind: "claude-code" }),
      seatFixture({ seat_id: "seat-b", agent_display_name: "Codex", kind: "codex" }),
    ];
    act(() => root.render(<AssistantQuickStart seats={seats} roomId="room-99" onCommand={vi.fn()} />));
    const choiceBtns = [...host.querySelectorAll<HTMLButtonElement>(".wb-assistant-start__choices button")];
    expect(choiceBtns).toHaveLength(2);
    act(() => choiceBtns[1]?.click());
    expect(choiceBtns[1]?.getAttribute("aria-pressed")).toBe("true");
    expect(localStorage.getItem("mapr-assistant-quick-start:room-99")).toBe("seat-b");
  });
});
