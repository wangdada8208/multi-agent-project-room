// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { PinnedBar } from "./PinnedBar";

it("shows a private pin and wires the jump and unpin actions separately", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const root = createRoot(host);
  const onJump = vi.fn();
  const onUnpin = vi.fn();
  try {
    act(() => root.render(<PinnedBar sender="小满" excerpt="验收记录" onJump={onJump} onUnpin={onUnpin} />));
    const region = host.querySelector('[role="region"]');
    expect(region?.getAttribute("aria-label")).toBe("钉在房顶（只对我），只保存在这台设备上，别人看不到。");
    expect(region?.textContent).toContain("小满：验收记录");
    act(() => region?.querySelector<HTMLButtonElement>(".wb-pinned-bar__jump")?.click());
    expect(onJump).toHaveBeenCalledTimes(1);
    expect(onUnpin).not.toHaveBeenCalled();
    act(() => region?.querySelector<HTMLButtonElement>('[aria-label="取消钉住"]')?.click());
    expect(onUnpin).toHaveBeenCalledTimes(1);
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
