// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DetectedAssistantsCard } from "./DetectedAssistantsCard";

const items = [
  { key: "claude-code", displayName: "Claude Code", description: "适合修改、审查和解释代码" },
  { key: "cursor-agent", displayName: "Cursor", description: "适合边看项目边改代码" },
  { key: "opencode", displayName: "OpenCode", description: "适合在终端里完成开发任务" },
];

describe("DetectedAssistantsCard", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  async function renderCard(props: Partial<Parameters<typeof DetectedAssistantsCard>[0]> = {}) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onJoin = vi.fn();
    await act(async () => root.render(
      <DetectedAssistantsCard items={items} roomSelected joiningKey={null} seatedKeys={new Set()} onJoin={onJoin} {...props} />,
    ));
    return { host, root, onJoin };
  }

  it("lists multiple detected products with one-click room entries", async () => {
    const { host, root, onJoin } = await renderCard();

    expect(host.textContent).toContain("已在这台电脑发现以下助手");
    expect(host.textContent).toContain("Claude Code");
    expect(host.textContent).toContain("Cursor");
    expect(host.textContent).toContain("OpenCode");
    const buttons = [...host.querySelectorAll("button")].filter((button) => button.textContent?.includes("加入房间"));
    expect(buttons).toHaveLength(3);
    await act(async () => buttons[1]?.click());
    expect(onJoin).toHaveBeenCalledExactlyOnceWith("cursor-agent");
    await act(async () => root.unmount());
  });

  it("returns null for zero detections", async () => {
    const { host, root } = await renderCard({ items: [] });
    expect(host.innerHTML).toBe("");
    await act(async () => root.unmount());
  });

  it("marks an assistant already seated in the selected room", async () => {
    const { host, root } = await renderCard({ seatedKeys: new Set(["opencode"]) });
    expect(host.textContent).toContain("已在当前房间");
    expect([...host.querySelectorAll("button")].filter((button) => button.textContent?.includes("加入房间"))).toHaveLength(2);
    await act(async () => root.unmount());
  });
});
