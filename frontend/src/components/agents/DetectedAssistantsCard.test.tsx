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
      <DetectedAssistantsCard items={items} roomSelected joiningKey={null} seatedKeys={new Set()} onJoin={onJoin} onOpenLocalSetup={() => {}} onRescan={() => {}} {...props} />,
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

  it("keeps a clear next step in place for zero detections", async () => {
    const { host, root } = await renderCard({ items: [] });
    expect(host.textContent).toContain("还没有看到可一键加入的助手");
    expect(host.textContent).toContain("重新扫描本电脑");
    expect(host.textContent).not.toContain("detected_assistants");
    await act(async () => root.unmount());
  });

  it.each([
    [{ helperState: "offline" as const }, "先打开电脑连接程序", "查看配对方法"],
    [{ helperState: "unpaired" as const }, "先完成电脑配对", "查看配对方法"],
    [{ helperState: "paired" as const, roomState: "loading" as const }, "正在读取你的房间", ""],
    [{ helperState: "paired" as const, roomState: "empty" as const }, "先创建一个房间", ""],
    [{ helperState: "paired" as const, roomState: "needs-selection" as const }, "先选择要接入的房间", ""],
    [{ helperState: "paired" as const, pendingUnlock: true }, "还差一步：设置房间锁密码", "去设置房间锁"],
  ])("shows the branch guidance %# instead of disappearing", async (props, title, action) => {
    const { host, root } = await renderCard({ items: [], ...props });
    expect(host.textContent).toContain(title);
    if (action) expect(host.textContent).toContain(action);
    await act(async () => root.unmount());
  });

  it("marks an assistant already seated in the selected room", async () => {
    const { host, root } = await renderCard({ seatedKeys: new Set(["opencode"]) });
    expect(host.textContent).toContain("已在当前房间");
    expect([...host.querySelectorAll("button")].filter((button) => button.textContent?.includes("加入房间"))).toHaveLength(2);
    await act(async () => root.unmount());
  });
});
