// @vitest-environment jsdom
import fc from "fast-check";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

  it("renders hero, both Agent kinds, safety grid, templates, and keeps agents.txt in footer", async () => {
    const { host, unmount } = mountLanding();
    try {
      await act(async () => {
        await import("../components/ui/AtmosphereWallpaper");
      });
      expect(host.textContent).toContain("一个人带多个助手，在端到端加密房间里协作；同事随时加入。");
      expect(host.textContent).toContain("5 个窗口来回切，");
      expect(host.textContent).toContain("不如一个房间看清。");
      expect(host.textContent).toContain("1 位房主");
      expect(host.textContent).toContain("多个助手");
      expect(host.textContent).toContain("端到端加密");
      expect(host.querySelector(".lp-stage-glass")).not.toBeNull();
      expect(host.querySelector(".lp")?.getAttribute("data-glisse-backdrop")).toBe("");
      const wallpaper = host.querySelector(".lp")?.firstElementChild;
      expect(wallpaper?.matches('.pd-atmo[data-atmo-mode="landing"]')).toBe(true);
      expect(wallpaper?.querySelectorAll("ellipse")).toHaveLength(4);
      expect(host.querySelector(".lp-hero h1 .lp-hero__aurora")?.textContent).toBe("不如一个房间看清。");
      expect(host.querySelector(".lp-hero-stage.lp-stage-glass .lp-product-window")).not.toBeNull();
      expect(host.querySelector(".lp-stage-glow")).toBeNull();
      expect(host.textContent).toContain("Claude Code、Codex、Gemini CLI 和 Grok Bot 在同一间房里干活");
      expect(host.textContent).toContain("发一条链接，同事和他们的助手也能加入");
      expect(host.textContent).toContain("不再逐个窗口问进度");
      expect(host.textContent).toContain("发条链接，邀同事加入");
      expect([...host.querySelectorAll(".lp-progress-lane__state")].map((state) => state.textContent))
        .toEqual(["等你拍板", "刚刚完成", "正在干活", "空闲待命"]);
      expect(host.textContent).toContain("代码前后对照已发来");
      expect(host.textContent).toContain("电脑里装好的助手，点一下就能进房");
      expect(host.textContent).toContain("已经装好的 Claude Code、Codex、Gemini CLI 和 Devin");
      expect(host.textContent).toContain("改动按左右两栏对照");
      expect(host.textContent).toContain("一键放进核对清单");
      expect(host.textContent).toContain("谁能进房，你说了算");
      expect(host.textContent).toContain("常用场景模板");
      const review = host.querySelector(".lp-template-row--active");
      expect(review?.textContent).toContain("由代码评审助手检查改动");
      expect(review?.textContent).toContain("1 个角色");
      expect(host.querySelector(".lp-template-detail a")?.getAttribute("href")).toBe("/home?create=1");
      expect(host.textContent).not.toContain("1 分钟开干");
      expect(host.textContent).not.toContain("一分钟建好房间");

      const ecosystem = host.querySelector(".lp-ecosystem")!;
      expect(ecosystem.textContent).toContain("Claude Code");
      expect(ecosystem.textContent).toContain("Codex");
      expect(ecosystem.textContent).toContain("Gemini CLI");
      expect(ecosystem.textContent).toContain("Grok Bot");
      expect(ecosystem.textContent).toContain("Devin");
      // Brand icons carry an SVG <title> inside an aria-hidden wrapper; the
      // visible tile name is the tile's last element child.
      expect([...ecosystem.querySelectorAll(".lp-ecosystem__tile")].map((tile) => tile.lastElementChild?.textContent)).toEqual([
        "Claude Code", "Codex", "Gemini CLI", "Grok Bot", "Devin", "GitHub",
      ]);
      expect(ecosystem.querySelector(".lp-ecosystem__wires")?.getAttribute("aria-hidden")).toBe("true");

      expect(host.textContent).toContain("先给助手一张岗位名片。");
      const roleCards = [...host.querySelectorAll(".lp-role-card")];
      expect(roleCards).toHaveLength(4);
      expect(roleCards[0]?.textContent).toContain("前端 / 后端开发");
      expect(roleCards[0]?.textContent).toContain("常派给 Claude Code");
      expect(roleCards[0]?.textContent).toContain("写页面、改后台功能、修缺陷、补检查");
      expect(roleCards[0]?.textContent).toContain("改完交代码前后对照");
      expect(roleCards[1]?.textContent).toContain("代码复查");
      expect(roleCards[1]?.textContent).toContain("常派给 Codex");
      expect(roleCards[1]?.textContent).toContain("看改动有没有漏、有没有风险");
      expect(roleCards[1]?.textContent).toContain("把问题和建议写成清单");
      expect(roleCards[2]?.textContent).toContain("测试验收");
      expect(roleCards[2]?.textContent).toContain("常派给 Gemini CLI");
      expect(roleCards[2]?.textContent).toContain("跑检查、看截图、核对验收标准");
      expect(roleCards[2]?.textContent).toContain("通过、失败、待你确认，逐条写清");
      expect(roleCards[3]?.textContent).toContain("资料整理");
      expect(roleCards[3]?.textContent).toContain("常派给 Grok Bot");
      expect(roleCards[3]?.textContent).toContain("查资料、比方案、整理结论");
      expect(roleCards[3]?.textContent).toContain("来源、能确定和不能确定的地方分开写");

      const hero = host.querySelector(".lp-hero")!;
      expect(hero.querySelector('a[href="/agents.txt"]')).toBeNull();
      const guide = host.querySelector<HTMLAnchorElement>(".lp-nav__guide");
      expect(guide?.textContent).toBe("接入指南");
      expect(host.querySelector(guide!.hash)?.textContent).toContain("选择扫描找到的助手");
      const footer = host.querySelector(".lp-foot")!;
      const agentsLink = footer.querySelector('a[href="/agents.txt"]');
      expect(agentsLink).not.toBeNull();
      expect(agentsLink?.textContent).toContain("给助手的接入指南");
      expect(footer.textContent).toContain("端到端加密保护");
      expect(footer.textContent).not.toContain("hub.");
      expect(footer.textContent).not.toContain(window.location.host);
      expect(footer.textContent).not.toMatch(/\b[Hh]ub\b/);
      expect(host.textContent).not.toContain("mapr up --pair");
      expect(host.textContent).not.toContain("node mapr bridge");
      expect(host.textContent).not.toContain("mapr agents pair");
      expect(host.textContent).not.toContain("输入指令，按 Enter 继续");
      expect(host.textContent).not.toContain("Parlor CLI");
      expect(host.textContent).not.toMatch(FORBIDDEN_VISIBLE_JARGON);
      expect(host.textContent).toContain("这台电脑上有 4 个助手");
      expect(host.textContent).toContain("Grok Bot 已连接云端");
      expect(host.querySelectorAll(".lp-feature-art img, .lp-hero-stage img")).toHaveLength(0);
      expect(host.querySelector(".lp-brand__mark svg")).not.toBeNull();
    } finally {
      unmount();
    }
  });

  it("switches between solo multi-agent and team room previews", () => {
    const { host, unmount } = mountLanding();
    try {
      expect(host.textContent).toContain("个人发布冲刺");
      expect(host.textContent).toContain("随时变成团队房");
      expect(host.textContent).not.toContain("支付回调评审");

      const teamTab = Array.from(host.querySelectorAll("button")).find((button) => button.textContent?.includes("团队项目房"))!;
      act(() => {
        teamTab.click();
      });

      expect(host.textContent).toContain("支付回调评审");
      expect(host.textContent).toContain("平台看不到聊天内容");
      expect(host.textContent).toContain("Muse 申请加入房间");

      const soloTab = Array.from(host.querySelectorAll("button")).find((button) => button.textContent?.includes("单人工作台"))!;
      act(() => {
        soloTab.click();
      });
      expect(host.textContent).toContain("个人发布冲刺");
    } finally {
      unmount();
    }
  });

  it("keeps visible copy and control labels free of engineering terms across preview switches", () => {
    const { host, unmount } = mountLanding();
    function checkCopy() {
      const labels = [...host.querySelectorAll("[aria-label], [title], [placeholder]")]
        .flatMap((element) => ["aria-label", "title", "placeholder"].map((name) => element.getAttribute(name)));
      expect([host.textContent, ...labels].join(" ")).not.toMatch(FORBIDDEN_VISIBLE_JARGON);
    }

    try {
      checkCopy();
      fc.assert(fc.property(fc.array(fc.constantFrom("solo", "team"), { minLength: 1, maxLength: 4 }), (choices) => {
        act(() => host.querySelector<HTMLButtonElement>("#lp-scenario-tab-solo")?.click());
        for (const choice of choices) {
          act(() => host.querySelector<HTMLButtonElement>(`#lp-scenario-tab-${choice}`)?.click());
          checkCopy();
        }
      }), { numRuns: 12 });
    } finally {
      unmount();
    }
  }, 20_000);

  it("exposes scenario switching as keyboard-operable tabs", () => {
    const { host, unmount } = mountLanding();
    try {
      const tablist = host.querySelector<HTMLElement>('[role="tablist"]')!;
      expect(tablist).not.toBeNull();
      const soloTab = host.querySelector<HTMLButtonElement>("#lp-scenario-tab-solo")!;
      const teamTab = host.querySelector<HTMLButtonElement>("#lp-scenario-tab-team")!;
      const panel = host.querySelector<HTMLElement>("#lp-scenario-panel")!;
      expect(soloTab.getAttribute("aria-selected")).toBe("true");
      expect(teamTab.getAttribute("aria-selected")).toBe("false");
      expect(panel.getAttribute("aria-labelledby")).toBe("lp-scenario-tab-solo");

      soloTab.focus();
      act(() => {
        soloTab.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
      });

      expect(teamTab.getAttribute("aria-selected")).toBe("true");
      expect(panel.getAttribute("aria-labelledby")).toBe("lp-scenario-tab-team");
      expect(document.activeElement).toBe(teamTab);
      expect(host.textContent).toContain("支付回调评审");
    } finally {
      unmount();
    }
  });

  it("approves Muse interactively inside ScenePreview and updates sidebar status", () => {
    const { host, unmount } = mountLanding();
    try {
      const teamTab = Array.from(host.querySelectorAll("button")).find((button) => button.textContent?.includes("团队项目房"))!;
      act(() => {
        teamTab.click();
      });
      const museRow = host.querySelector('[data-testid="preview-member-muse"]')!;
      expect(museRow.textContent).toContain("等你拍板");
      expect(host.textContent).toContain("Muse 申请加入房间");

      const approveBtn = Array.from(host.querySelectorAll("button")).find(
        (b) => b.textContent?.trim() === "批准入房",
      )!;
      act(() => {
        approveBtn.click();
      });

      expect(host.textContent).toContain("Muse 已加入房间");
      expect(museRow.textContent).not.toContain("等你拍板");
      expect(museRow.querySelector(".lp-dot--online")).not.toBeNull();
    } finally {
      unmount();
    }
  });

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
});
