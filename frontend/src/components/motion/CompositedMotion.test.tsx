// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FirstUnlockProgress } from "../room/FirstUnlockProgress";
import { RecoveryDrill } from "../RecoveryDrill";
import { ComposerAttachmentDock, type PreparedEncryptedAttachment } from "../room/ComposerAttachmentDock";

async function readCss(relativePath: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(relativePath, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read ${relativePath}`);
  return source;
}

async function flushUntil(check: () => boolean, description: string): Promise<void> {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 2500) throw new Error(`Timed out waiting for ${description}`);
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 10));
    });
  }
}

describe("Composited step, progress, skeleton, and E2EE scan motion contracts", () => {
  let host: HTMLDivElement;
  let root: Root;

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

  it("animates .unlock-progress-meter > span with composited transform: scaleX(...) instead of inline-size", async () => {
    const css = await readCss("../XmtpUnlock.css");
    expect(css).not.toMatch(/transition:[^;]*inline-size/u);
    expect(css).not.toMatch(/transition:[^;]*\bwidth\b/u);
    expect(css).toMatch(/\.unlock-progress-meter\s*>\s*span\s*\{[^}]*transform-origin:\s*left center;/u);
    expect(css).toMatch(/\.unlock-progress-meter\s*>\s*span\s*\{[^}]*transition:\s*transform/u);
    expect(css).toContain(".unlock-progress-meter--step-1 > span { transform: scaleX(0.25); }");
    expect(css).toContain(".unlock-progress-meter--step-2 > span { transform: scaleX(0.5); }");
    expect(css).toContain(".unlock-progress-meter--step-3 > span { transform: scaleX(0.75); }");
    expect(css).toContain(".unlock-progress-meter--step-4 > span { transform: scaleX(1); }");
  });

  it("mounts lazy E2EE scan overlay during active unlock and cancels cleanly on ready or unmount", async () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({
      matches: false,
      media: "",
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    act(() => {
      root.render(<FirstUnlockProgress stage="syncing" />);
    });
    await flushUntil(() => host.querySelector(".t-e2ee-scan") !== null, "lazy E2EE scan overlay");
    const activeStep = host.querySelector<HTMLElement>(".unlock-progress__current");
    expect(activeStep?.dataset.e2eeScanning).toBe("true");
    expect(activeStep?.querySelector(".t-e2ee-scan")).not.toBeNull();

    await act(async () => {
      root.render(<FirstUnlockProgress stage="ready" />);
      await Promise.resolve();
    });
    expect(host.querySelector(".t-e2ee-scan")).toBeNull();
    expect(host.querySelector('[data-e2ee-scanning="true"]')).toBeNull();
  });

  it("suppresses E2EE scan overlay when prefers-reduced-motion is reduce", async () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({
      matches: true,
      media: "(prefers-reduced-motion: reduce)",
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    await act(async () => {
      root.render(<FirstUnlockProgress stage="syncing" />);
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 30));
    });
    expect(host.querySelector(".t-e2ee-scan")).toBeNull();
    expect(host.querySelector('[data-e2ee-scanning="true"]')).toBeNull();
  });

  it("animates RecoveryDrill step completion with SVG stroke-draw and reveals passed banner", async () => {
    const css = await readCss("../RecoveryDrill.css");
    expect(css).toContain("@keyframes wb-recovery-panel-reveal");
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");

    act(() => root.render(
      <RecoveryDrill passedAtMs={null} onSaved={vi.fn()} onTryPassed={vi.fn()} onFamilyConfirmed={vi.fn()} />,
    ));
    expect(host.querySelectorAll(".t-success-check.is-drawn")).toHaveLength(0);

    const click = (label: string) => {
      const btn = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(label));
      act(() => btn?.click());
    };
    click("我已保存");
    expect(host.querySelectorAll(".t-success-check.is-drawn")).toHaveLength(1);
    click("我已经用纸上口令解锁成功");
    expect(host.querySelectorAll(".t-success-check.is-drawn")).toHaveLength(2);
    click("我已经告诉家人了");
    expect(host.querySelectorAll(".t-success-check.is-drawn")).toHaveLength(3);
    expect(host.querySelector(".wb-recovery-drill__passed")).not.toBeNull();
  });

  it("shows indeterminate 0% progress and brief completion check in ComposerAttachmentDock", async () => {
    const ready: PreparedEncryptedAttachment[] = [];
    act(() => root.render(<ComposerAttachmentDock onReady={(item) => ready.push(item)} />));
    const input = host.querySelector<HTMLInputElement>('input[type="file"]');
    if (!input) throw new Error("Missing file input");

    const originalEncrypt = crypto.subtle.encrypt.bind(crypto.subtle);
    let release: () => void = () => {};
    const hold = new Promise<void>((resolve) => { release = resolve; });
    vi.spyOn(crypto.subtle, "encrypt").mockImplementation(async (algorithm, key, data) => {
      await hold;
      return originalEncrypt(algorithm, key, data);
    });

    const bytes = new TextEncoder().encode("encrypted test body");
    const file = new File([bytes], "spec.txt", { type: "text/plain" });
    Object.defineProperty(file, "arrayBuffer", {
      configurable: true,
      value: async () => {
        const copy = new ArrayBuffer(bytes.byteLength);
        new Uint8Array(copy).set(bytes);
        return copy;
      },
    });

    act(() => {
      Object.defineProperty(input, "files", { configurable: true, value: [file] });
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });

    // At 0% progress, Glisse Progress should be indeterminate (portaled to document.body)
    expect(document.body.querySelector('.lg-progress[data-indeterminate]')).not.toBeNull();
    expect(document.body.querySelector('.composer-attachment-dock__card[data-phase="entering"]')).not.toBeNull();

    release();
    await flushUntil(() => ready.length === 1, "attachment encryption completion");

    expect(ready).toHaveLength(1);
    expect(document.body.querySelector(".composer-attachment-dock__card--complete")).not.toBeNull();
    expect(document.body.querySelector(".composer-attachment-dock__ready-pill .t-success-check.is-drawn")).not.toBeNull();
    expect(document.body.textContent).toContain("已就绪");
  });

  it("applies GPU-composited translateX shimmer sweeps and reduced-motion guards to skeletons", async () => {
    const paletteCss = await readCss("../layout/CommandPalette.css");
    const roomShellCss = await readCss("../room/RoomShell.css");

    expect(paletteCss).toContain("--shimmer-highlight");
    expect(paletteCss).toContain("translateX(-100%)");
    expect(paletteCss).toContain("translateX(100%)");
    expect(paletteCss).toContain(".command-palette__skeleton-row::after");
    expect(paletteCss).toContain(".command-palette__list[data-skeleton-reveal=\"true\"] .command-palette__group");
    expect(paletteCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.command-palette__skeleton-row::after/u);

    expect(roomShellCss).toContain("--shimmer-highlight");
    expect(roomShellCss).toContain(".wb-skeleton i::after");
    expect(roomShellCss).toContain("translateX(-100%)");
    expect(roomShellCss).toContain("translateX(100%)");
    expect(roomShellCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.wb-skeleton i::after/u);
  });

  it("delays .loading-center--full .spinner opacity reveal by 180ms with reduced-motion fallback", async () => {
    const stylesCss = await readCss("../../styles.css");
    expect(stylesCss).toMatch(/\.loading-center--full \.spinner\s*\{[^}]*opacity:\s*0;/u);
    expect(stylesCss).toContain("180ms forwards");
    expect(stylesCss).toContain("@keyframes loading-spinner-reveal");
    expect(stylesCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.loading-center--full \.spinner/u);
  });
});
