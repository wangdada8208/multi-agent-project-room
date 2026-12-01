// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FirstUnlockProgress } from "./FirstUnlockProgress";

describe("FirstUnlockProgress", () => {
  let host: HTMLDivElement;
  let root: ReturnType<typeof createRoot>;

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
      "✓ 打开本地锁",
      "● 连接私密房间",
      "○ 同步历史消息",
      "○ 准备就绪，可以发消息",
    ]);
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
});
