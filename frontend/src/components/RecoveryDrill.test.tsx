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

  it("advances data-step and 3-segment progress bar across all stages", () => {
    act(() => root.render(<RecoveryDrill passedAtMs={null} onSaved={vi.fn()} onTryPassed={vi.fn()} onFamilyConfirmed={vi.fn()} />));
    const card = host.querySelector(".wb-recovery-drill");
    expect(card?.getAttribute("data-step")).toBe("write");
    expect(host.querySelectorAll(".wb-recovery-drill__segment--done")).toHaveLength(0);
    expect(host.querySelectorAll(".wb-recovery-drill__segment--current")).toHaveLength(1);

    clickButton("我已保存");
    expect(card?.getAttribute("data-step")).toBe("try");
    expect(host.querySelectorAll(".wb-recovery-drill__segment--done")).toHaveLength(1);

    clickButton("我已经用纸上口令解锁成功");
    expect(card?.getAttribute("data-step")).toBe("family");
    expect(host.querySelectorAll(".wb-recovery-drill__segment--done")).toHaveLength(2);

    clickButton("我已经告诉家人了");
    expect(card?.getAttribute("data-step")).toBe("passed");
    expect(host.querySelectorAll(".wb-recovery-drill__segment--done")).toHaveLength(3);
  });

  it("displays the supplied passed date once all three steps finish", () => {
    const passedAt = new Date(2026, 11, 18, 9, 0, 0).getTime();
    act(() => root.render(<RecoveryDrill passedAtMs={passedAt} onSaved={vi.fn()} onTryPassed={vi.fn()} onFamilyConfirmed={vi.fn()} />));
    expect(host.querySelector(".wb-recovery-drill__badge")?.textContent).toContain("就差一步");

    clickButton("我已保存");
    clickButton("我已经用纸上口令解锁成功");
    clickButton("我已经告诉家人了");
    expect(host.querySelector(".wb-recovery-drill__badge")?.textContent).toContain("演练通过 · 12 月 18 日");
  });

  it("keeps step 3 locked until step 2 finishes", () => {
    act(() => root.render(<RecoveryDrill passedAtMs={null} onSaved={vi.fn()} onTryPassed={vi.fn()} onFamilyConfirmed={vi.fn()} />));
    clickButton("我已保存");
    const step3 = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("先完成第 ② 步"));
    expect(step3?.disabled).toBe(true);
  });

  it("uses zero bare hex colors or gradients in RecoveryDrill.css", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const source: unknown = fs.readFileSync("src/components/RecoveryDrill.css", "utf8");
    if (typeof source !== "string") throw new Error("could not read RecoveryDrill.css");
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(source).not.toMatch(/linear-gradient|radial-gradient/i);
  });
});
