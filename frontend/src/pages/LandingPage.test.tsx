// @vitest-environment jsdom
import fc from "fast-check";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as uiGeneration from "../lib/ui-generation/ui-generation";
import { useAuthStore } from "../stores/authStore";
import { LandingPage } from "./LandingPage";

const ENGINEERING_JARGON = /(?<![A-Za-z])(?:Hub|XMTP|MCP|Webhook|diff)(?![A-Za-z])/iu;
const FORBIDDEN_VISIBLE_JARGON = /XMTP|PBKDF2|salt|vault|cipher|keystore|0x|MCP|Webhook|Hub API|scope|API Key|diff|payload|token|智能体|智能助手/iu;

function LocationEcho() {
  const loc = useLocation();
  return <div data-testid="location">{`${loc.pathname}${loc.search}`}</div>;
}

async function textSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read text source ${path}`);
  return source;
}

function luminance(hex: string): number {
  const channels = [0, 2, 4].map((offset) => parseInt(hex.slice(offset + 1, offset + 3), 16) / 255);
  const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(foreground: string, background: string): number {
  const high = Math.max(luminance(foreground), luminance(background));
  const low = Math.min(luminance(foreground), luminance(background));
  return (high + 0.05) / (low + 0.05);
}

describe("LandingPage", () => {
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    useAuthStore.getState().logout();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function mountLanding() {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => {
      root.render(
        <MemoryRouter initialEntries={["/"]}>
          <LandingPage />
          <LocationEcho />
        </MemoryRouter>,
      );
    });
    return {
      host,
      unmount: () => {
        act(() => root.unmount());
        host.remove();
      },
    };
  }

  it("renders the plan C landing: flat stage, left copy, right product dialog, and agents.txt in the footer", async () => {
    const { host, unmount } = mountLanding();
    try {
      await act(async () => {
        await import("../components/ui/AtmosphereWallpaper");
      });
      expect(host.querySelector(".lp")?.getAttribute("data-glisse-backdrop")).toBe("");
      const wallpaper = host.querySelector(".lp")?.firstElementChild;
      expect(wallpaper?.matches('.pd-atmo[data-atmo-mode="landing"]')).toBe(true);
      expect(wallpaper?.querySelector("svg, ellipse")).toBeNull();
      expect(host.querySelector(".lp-hero h1")?.textContent).toBe("说一句话，几位助手一起动手。");
      expect(host.querySelector(".lp-hero h1 span")).toBeNull();
      expect(host.textContent).toContain("端到端加密，只有房间里的人能看到");
      expect(host.querySelector(".lp-hero-stage .lp-product-window")).not.toBeNull();
      expect(host.querySelectorAll(".lp-product-window .lp-strip")).toHaveLength(1);
      expect([...host.querySelectorAll(".lp-steps b")].map((node) => node.textContent))
        .toEqual(["开一个房间", "请助手进来", "等它们来问你"]);
      expect([...host.querySelectorAll(".lp-ecosystem__tile")].map((node) => node.textContent))
        .toEqual(["Claude Code", "Codex", "Gemini CLI", "Grok Bot", "Devin", "GitHub"]);
      const footerLink = host.querySelector<HTMLAnchorElement>('.lp-foot a[href="/agents.txt"]');
      expect(footerLink?.textContent).toBe("给助手的接入指南");
      expect(footerLink?.rel).toBe("noreferrer");
      expect(host.querySelector(".lp-final .ui-button--primary")?.getAttribute("href")).toBe("/login?mode=register");
      const css = await textSource("../components/landing/Landing.css");
      expect(css).toMatch(/\.lp-pill\s*\{[^}]*min-height:\s*40px/u);
      expect(css).toMatch(/@media \(max-width: 640px\)[\s\S]*?\.lp-pill\s*\{[^}]*min-height:\s*44px/u);
    } finally {
      unmount();
    }
  });

  it("lets visitors decide the demo approval inline and undo it", () => {
    const { host, unmount } = mountLanding();
    const strip = () => host.querySelector(".lp-strip")!;
    const button = (label: string) => [...strip().querySelectorAll("button")].find((node) => node.textContent === label)!;
    try {
      expect(strip().className).toContain("lp-strip--pending");
      expect(strip().textContent).toContain("等你拍板");
      act(() => button("同意").click());
      expect(strip().className).toContain("lp-strip--allowed");
      expect(strip().textContent).toContain("Gemini CLI 已进房");
      act(() => button("再看一次").click());
      act(() => button("拒绝").click());
      expect(strip().className).toContain("lp-strip--denied");
      expect(strip().textContent).toContain("它不会进入这个房间");
    } finally {
      unmount();
    }
  });

  it("keeps visible copy and control labels free of engineering terms across demo decisions", () => {
    const { host, unmount } = mountLanding();
    function checkCopy() {
      const labels = [...host.querySelectorAll("[aria-label], [title], [placeholder]")]
        .flatMap((element) => ["aria-label", "title", "placeholder"].map((name) => element.getAttribute(name)));
      expect([host.textContent, ...labels].join(" ")).not.toMatch(FORBIDDEN_VISIBLE_JARGON);
    }

    try {
      checkCopy();
      fc.assert(fc.property(fc.array(fc.constantFrom("同意", "拒绝", "再看一次"), { minLength: 1, maxLength: 4 }), (choices) => {
        for (const choice of choices) {
          const target = [...host.querySelectorAll<HTMLButtonElement>(".lp-strip button")].find((node) => node.textContent === choice);
          act(() => target?.click());
          checkCopy();
        }
      }), { seed: 1741605, numRuns: 12 });
    } finally {
      unmount();
    }
  }, 20_000);

  it("offers separate registration and login links to visitors and an app link to members", () => {
    const first = mountLanding();
    try {
      const heroCta = first.host.querySelector<HTMLAnchorElement>(".lp-hero .lp-cta .ui-button--primary")!;
      expect(heroCta).not.toBeNull();
      expect(heroCta.textContent).toContain("开始使用");
      expect(first.host.querySelector(".lp-nav__login")?.getAttribute("href")).toBe("/login");
      act(() => heroCta.click());
      expect(first.host.querySelector('[data-testid="location"]')?.textContent).toBe("/login?mode=register");
    } finally {
      first.unmount();
    }

    useAuthStore.getState().setSession(
      { id: "u-1", username: "wangda", display_name: "王达", user_type: "human" },
      "token-abc",
    );
    const second = mountLanding();
    try {
      const heroCta = second.host.querySelector<HTMLAnchorElement>(".lp-hero .lp-cta .ui-button--primary")!;
      expect(heroCta).not.toBeNull();
      act(() => heroCta.click());
      expect(second.host.querySelector('[data-testid="location"]')?.textContent).toBe("/home");
    } finally {
      second.unmount();
    }
  });

  it("keeps weak landing text on AA semantic tokens without hardcoded faint gray", async () => {
    const css = await textSource("../components/landing/Landing.css");
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|\brgba?\(/iu);
    expect(css).toContain("color: var(--text-3);");
    expect(css).toContain("background: var(--bg-canvas);");
    const tokens = await textSource("../styles/tokens.css");
    const mutedText = Array.from(tokens.matchAll(/--text-3:\s*(#[0-9a-f]{6})/giu), (match) => match[1]);
    const canvases = Array.from(tokens.matchAll(/--bg-canvas:\s*(#[0-9a-f]{6})/giu), (match) => match[1]);
    expect(mutedText.length).toBeGreaterThanOrEqual(3);
    expect(canvases).toHaveLength(mutedText.length);
    for (const [index, foreground] of mutedText.entries()) {
      expect(contrast(foreground, canvases[index])).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("uses ASCII word boundaries so GitHub is allowed while standalone Hub remains jargon", async () => {
    const helperDriver = await textSource("../../../.cursor/skills/verify-parlor/scripts/drivers/local_helper.py");
    expect(helperDriver).toContain("(?<![A-Za-z])Hub(?![A-Za-z])");
    expect("GitHub").not.toMatch(ENGINEERING_JARGON);
    expect("Hub").toMatch(ENGINEERING_JARGON);
    expect("Hub API").toMatch(ENGINEERING_JARGON);

    const { host, unmount } = mountLanding();
    try {
      expect(host.textContent).toContain("GitHub");
      expect(host.textContent).not.toMatch(ENGINEERING_JARGON);
    } finally {
      unmount();
    }
  });

  it("exposes .lp-product-window as a region landmark with focusable approval buttons", () => {
    const { host, unmount } = mountLanding();
    try {
      const preview = host.querySelector(".lp-product-window");
      expect(preview?.tagName).toBe("SECTION");
      expect(preview?.getAttribute("role")).toBe("region");
      expect(preview?.getAttribute("aria-label")).toBe("Parlor 房间示例：三位助手在同一个加密房间里协作");

      const pendingButtons = [...(preview?.querySelectorAll<HTMLButtonElement>(".lp-strip button") ?? [])];
      expect(pendingButtons.map((btn) => btn.textContent)).toEqual(["拒绝", "同意"]);
      for (const btn of pendingButtons) {
        expect(btn.disabled).toBe(false);
        expect(btn.tabIndex).toBe(0);
      }

      act(() => pendingButtons[1]?.click());
      const replayButton = preview?.querySelector<HTMLButtonElement>(".lp-strip button");
      expect(replayButton?.textContent).toBe("再看一次");
      expect(replayButton?.tabIndex).toBe(0);
    } finally {
      unmount();
    }
  });

  it("runs ui generation with skeleton-texts on wide desktop viewports and skeleton on narrow viewports", async () => {
    const cancel = vi.fn();
    const generateSpy = vi.spyOn(uiGeneration, "generate").mockImplementation((el) => ({
      finished: Promise.resolve(el as Element),
      cancel,
      element: el as Element,
    }));

    const originalWidth = window.innerWidth;
    try {
      Object.defineProperty(window, "innerWidth", { configurable: true, value: 1440 });
      const wide = mountLanding();
      await act(async () => {
        await Promise.resolve();
      });
      expect(generateSpy).toHaveBeenCalledTimes(1);
      expect(generateSpy).toHaveBeenLastCalledWith(
        wide.host.querySelector(".lp-product-window"),
        { variant: "ui", mode: "skeleton-texts" },
      );
      wide.unmount();
      expect(cancel).toHaveBeenCalledTimes(1);

      generateSpy.mockClear();
      cancel.mockClear();
      Object.defineProperty(window, "innerWidth", { configurable: true, value: 1024 });
      const narrow = mountLanding();
      await act(async () => {
        await Promise.resolve();
      });
      expect(generateSpy).toHaveBeenCalledTimes(1);
      expect(generateSpy).toHaveBeenLastCalledWith(
        narrow.host.querySelector(".lp-product-window"),
        { variant: "ui", mode: "skeleton" },
      );
      narrow.unmount();
      expect(cancel).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(window, "innerWidth", { configurable: true, value: originalWidth });
    }
  });
});
