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

  it("shows tone-specific live regions and dismisses a toast from its close button", async () => {
    mount();
    act(() => {
      toast("已保存。", "ok");
      toast("没有保存成功。", "danger");
    });

    await vi.waitFor(() => {
      expect(host?.querySelector('[role="status"]')?.textContent).toBe("已保存。");
      expect(host?.querySelector('[role="alert"]')?.textContent).toBe("没有保存成功。");
    });

    const dangerToast = host?.querySelector(".ui-toast--danger");
    const close = dangerToast?.querySelector<HTMLButtonElement>('button[aria-label="关闭通知"]');
    expect(close).not.toBeNull();
    await act(async () => close?.click());

    await vi.waitFor(() => {
      expect(host?.querySelector(".ui-toast--danger")).toBeNull();
      expect(host?.querySelector('[role="status"]')?.textContent).toBe("已保存。");
    });

    const okClose = host?.querySelector<HTMLButtonElement>('.ui-toast--ok button[aria-label="关闭通知"]');
    await act(async () => okClose?.click());
    await vi.waitFor(() => {
      expect(host?.querySelector(".ui-toast")).toBeNull();
    });
  });


  it("keeps Toast free of static glisse runtime while using an opaque tokenized surface", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const component: unknown = fs.readFileSync("src/components/ui/Toast.tsx", "utf8");
    const styles: unknown = fs.readFileSync("src/components/ui/Toast.css", "utf8");
    if (typeof component !== "string" || typeof styles !== "string") throw new Error("could not read Toast sources");

    expect(component).not.toMatch(/from\s+["']glisse["']/u);
    expect(component).not.toContain("./glisseCompat");
    expect(component).not.toMatch(/from\s+["']sonner["']/u);
    expect(component).toContain('import("./toast/SonnerToaster")');
    expect(styles).toContain("background: var(--bg-surface);");
    expect(styles).not.toMatch(/--lg-glass|backdrop-filter/);
    expect(styles).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
    expect(styles).toContain("width: 40px;");
    expect(styles).toContain("width: 44px;");
    expect(styles).toContain("background: var(--info);");
    expect(styles).not.toContain("background: var(--warn);");
    expect(styles).toContain("box-shadow: var(--elev-overlay);");
  });

  it("keeps DockCard/Drawer/NavDrawer/EmptyState/PeekDrawer/HelperIntroDemo/Approvals CSS free of hex, gradients, blur, and color-mix", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const cssFiles = [
      "src/pages/ApprovalsPage.css",
      "src/pages/AgentsPage.css",
      "src/components/PeekDrawer.css",
      "src/components/AgentPromptSetupPicker.css",
      "src/components/HelperIntroDemo.css",
      "src/components/ErrorBoundary.css",
      "src/components/ui/EmptyState.css",
      "src/components/ui/Toast.css",
      "src/components/ui/Drawer.css",
      "src/components/ui/NavDrawer.css",
      "src/components/ui/DockCard.css",
    ];
    for (const file of cssFiles) {
      const css: unknown = fs.readFileSync(file, "utf8");
      if (typeof css !== "string") throw new Error(`could not read ${file}`);
      expect(css, `${file} hex`).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
      expect(css, `${file} gradient`).not.toMatch(/(linear|radial|conic)-gradient\(/u);
      expect(css, `${file} blur`).not.toMatch(/backdrop-filter:\s*blur/u);
      expect(css, `${file} color-mix`).not.toMatch(/color-mix\(/u);
    }
  });

  it.each([0, 1, 2])("closes only toast %i from a queue with identical text", async (index) => {
    mount();
    const tones = ["info", "ok", "danger"] as const;
    const dismissers = tones.map((tone) => {
      let close!: () => void;
      act(() => { close = toast("同一条提示", tone); });
      return close;
    });
    try {
      await vi.waitFor(() => expect(host?.querySelectorAll(".ui-toast")).toHaveLength(3));
      const selector = `.ui-toast--${tones[index]}`;
      const button = host?.querySelector<HTMLButtonElement>(`${selector} button`);
      expect(button).not.toBeNull();
      await act(async () => button?.click());
      await vi.waitFor(() => expect(host?.querySelector(selector)).toBeNull());
      expect(host?.querySelectorAll(".ui-toast")).toHaveLength(2);
    } finally {
      act(() => dismissers.forEach((close) => close()));
    }
  });

  it("keeps danger messages visible longer than success messages", async () => {
    vi.useFakeTimers();
    mount();
    act(() => {
      toast("已保存。", "ok");
      toast("没有保存成功。", "danger");
    });
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    await act(async () => { await Promise.resolve(); });

    await vi.waitFor(() => {
      expect(host?.querySelector(".ui-toast--ok")).not.toBeNull();
      expect(host?.querySelector(".ui-toast--danger")).not.toBeNull();
    }, { interval: 50, timeout: 2000 });

    await act(async () => { await vi.advanceTimersByTimeAsync(5100); });
    await vi.waitFor(() => {
      expect(host?.querySelector(".ui-toast--ok")).toBeNull();
    }, { interval: 50, timeout: 2000 });
    expect(host?.querySelector(".ui-toast--danger")).not.toBeNull();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    await vi.waitFor(() => {
      expect(host?.querySelector(".ui-toast--danger")).toBeNull();
    }, { interval: 50, timeout: 2000 });
  });

  it("removes legacy toast rules from primitives.css and guards hover and reduced motion in Toast.css", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const primitives: unknown = fs.readFileSync("src/styles/primitives.css", "utf8");
    const styles: unknown = fs.readFileSync("src/components/ui/Toast.css", "utf8");
    if (typeof primitives !== "string" || typeof styles !== "string") throw new Error("could not read toast CSS files");

    expect(primitives).not.toContain(".ui-toast-list");
    expect(primitives).not.toMatch(/\.ui-toast(?![-\w])/u);
    expect(styles).not.toContain(".ui-toast.ui-toast");
    expect(styles).toContain(".ui-toast-list .ui-toast {");
    expect(styles).toContain("@media (hover: hover)");
    expect(styles).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("removes store entries cleanly on programmatic and Sonner-initiated dismissal without resurrection on remount", async () => {
    const { toast: sonnerToast } = await import("sonner");
    mount();

    let closeFirst!: () => void;
    act(() => {
      closeFirst = toast("程序关闭测试", "info");
      toast("滑动或外部关闭测试", "ok");
    });

    await vi.waitFor(() => {
      expect(host?.querySelectorAll(".ui-toast")).toHaveLength(2);
    });

    // Programmatic dismissal should be idempotent even if invoked multiple times.
    act(() => {
      closeFirst();
      closeFirst();
    });

    await vi.waitFor(() => {
      expect(host?.querySelectorAll(".ui-toast")).toHaveLength(1);
      expect(host?.querySelector(".ui-toast--info")).toBeNull();
      expect(host?.querySelector(".ui-toast--ok")).not.toBeNull();
    });

    // Sonner-initiated dismissal (same callback path as swipe dismissal) must also clear the store.
    act(() => {
      sonnerToast.dismiss();
    });

    await vi.waitFor(() => {
      expect(host?.querySelector(".ui-toast")).toBeNull();
    });

    // Remounting must not resurrect any orphaned store entries.
    unmount();
    mount();
    await act(async () => { await Promise.resolve(); });
    expect(host?.querySelector(".ui-toast")).toBeNull();
  });
});
