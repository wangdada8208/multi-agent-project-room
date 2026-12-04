// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { toast, ToastContainer } from "./Toast";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

function mount() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root?.render(<ToastContainer />));
}

function unmount() {
  if (root) act(() => root?.unmount());
  root = null;
  host?.remove();
  host = null;
}

describe("ToastContainer", () => {
  afterEach(() => {
    unmount();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("shows tone-specific live regions and dismisses a toast from its close button", () => {
    mount();
    act(() => {
      toast("已保存。", "ok");
      toast("没有保存成功。", "danger");
    });

    expect(host?.querySelector('[role="status"]')?.textContent).toBe("已保存。");
    expect(host?.querySelector('[role="alert"]')?.textContent).toBe("没有保存成功。");

    const dangerToast = host?.querySelector(".ui-toast--danger");
    const close = dangerToast?.querySelector<HTMLButtonElement>('button[aria-label="关闭通知"]');
    expect(close).not.toBeNull();
    act(() => close?.click());

    expect(host?.querySelector(".ui-toast--danger")).toBeNull();
    expect(host?.querySelector('[role="status"]')?.textContent).toBe("已保存。");

    const okClose = host?.querySelector<HTMLButtonElement>('.ui-toast--ok button[aria-label="关闭通知"]');
    act(() => okClose?.click());
    expect(host?.querySelector(".ui-toast")).toBeNull();
  });


  it("keeps Toast free of static glisse runtime while using tokenized glass styling", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const component: unknown = fs.readFileSync("src/components/ui/Toast.tsx", "utf8");
    const styles: unknown = fs.readFileSync("src/components/ui/Toast.css", "utf8");
    if (typeof component !== "string" || typeof styles !== "string") throw new Error("could not read Toast sources");

    expect(component).not.toMatch(/from\s+["']glisse["']/u);
    expect(component).not.toContain("./glisseCompat");
    expect(styles).toContain("background: var(--lg-glass);");
    expect(styles).toContain("backdrop-filter: blur(var(--lg-blur)) saturate(1.5);");
    expect(styles).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
    expect(styles).toContain("width: 40px;");
    expect(styles).toContain("width: 44px;");
  });

  it("keeps danger messages visible longer than success messages", () => {
    vi.useFakeTimers();
    mount();
    act(() => {
      toast("已保存。", "ok");
      toast("没有保存成功。", "danger");
    });

    act(() => { vi.advanceTimersByTime(5100); });
    expect(host?.querySelector(".ui-toast--ok")).toBeNull();
    expect(host?.querySelector(".ui-toast--danger")).not.toBeNull();

    act(() => { vi.advanceTimersByTime(3000); });
    expect(host?.querySelector(".ui-toast--danger")).toBeNull();
  });
});
