// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RecoveryDrill } from "./RecoveryDrill";

let host: HTMLDivElement;
let root: Root;

function clickButton(text: string) {
  const button = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(text));
  if (!button) throw new Error(`button not found: ${text}`);
  act(() => { button.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  return button;
}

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
  vi.restoreAllMocks();
});

describe("RecoveryDrill", () => {
  it("gates step 2 behind saved and the stamp behind the try step", () => {
    const onSaved = vi.fn();
    const onTryPassed = vi.fn();
    const onFamilyConfirmed = vi.fn();
    act(() => root.render(<RecoveryDrill passedAtMs={null} onSaved={onSaved} onTryPassed={onTryPassed} onFamilyConfirmed={onFamilyConfirmed} />));
    expect(host.textContent).toContain("就差一步");

    // 未保存前，第②步按钮禁用
    const tryButton = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("先完成第 ① 步"));
    expect(tryButton?.disabled).toBe(true);

    clickButton("我已保存");
    expect(onSaved).toHaveBeenCalledTimes(1);

    clickButton("我已经用纸上口令解锁成功");
    expect(onTryPassed).toHaveBeenCalledTimes(1);
    expect(host.textContent).not.toContain("演练通过");

    clickButton("我已经告诉家人了");
    expect(onFamilyConfirmed).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("演练通过");
  });

  it("never renders a password input in the drill", () => {
    act(() => root.render(<RecoveryDrill passedAtMs={null} onSaved={vi.fn()} onTryPassed={vi.fn()} onFamilyConfirmed={vi.fn()} />));
    expect(host.querySelector('input[type="password"]')).toBeNull();
  });
});
