// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../stores/authStore";
import { LandingPage } from "./LandingPage";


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

  it("renders hero, both Agent kinds, safety grid, templates, and keeps agents.txt in footer", () => {
    const { host, unmount } = mountLanding();
    try {
      expect(host.textContent).toContain("一个人先把助手带进房间，");
      expect(host.textContent).toContain("随时拉人变成团队项目房。");
      expect(host.textContent).toContain("不用来回切窗口盯进度");
      expect(host.textContent).toContain("谁卡住了、谁做完了一眼看清");
      expect(host.textContent).toContain("谁在做、谁等你批准、谁已经完成");
      expect(host.textContent).toContain("单人工作台");
      expect(host.textContent).toContain("团队项目房");
      expect(host.textContent).toContain("手机上也能直接叫醒云端助手");
      expect(host.textContent).toContain("电脑端助手在你的电脑上运行");
      expect(host.textContent).toContain("谁能进房，你说了算");
      expect(host.textContent).toContain("常用场景模板");

      const hero = host.querySelector(".lp-hero")!;
      expect(hero.querySelector('a[href="/agents.txt"]')).toBeNull();
      const footer = host.querySelector(".lp-foot")!;
      const agentsLink = footer.querySelector('a[href="/agents.txt"]');
      expect(agentsLink).not.toBeNull();
      expect(agentsLink?.textContent).toContain("给助手的接口说明");
      expect(footer.textContent).toContain("服务运行正常");
      expect(footer.textContent).toContain("端到端加密保护");
      expect(footer.textContent).not.toContain("hub.");
      expect(footer.textContent).not.toContain(window.location.host);
      expect(footer.textContent).not.toMatch(/\b[Hh]ub\b/);
      expect(host.textContent).not.toContain("mapr up --pair");
      expect(host.textContent).not.toContain("node mapr bridge");
      expect(host.textContent).not.toContain("mapr agents pair");
      expect(host.textContent).not.toContain("输入指令，按 Enter 继续");
      expect(host.textContent).not.toContain("Parlor CLI");
      expect(host.textContent).toContain("助手已连接房间");
      expect(host.textContent).toContain("Grok Bot 已连接云端");
      const lazyImages = [...host.querySelectorAll<HTMLImageElement>(".lp-feature-art > img")];
      expect(lazyImages).toHaveLength(2);
      expect(lazyImages.every((img) => img.getAttribute("loading") === "lazy" && img.getAttribute("decoding") === "async")).toBe(true);
    } finally {
      unmount();
    }
  });

  it("switches between solo multi-agent and team room previews", () => {
    const { host, unmount } = mountLanding();
    try {
      expect(host.textContent).toContain("个人发布冲刺");
      expect(host.textContent).toContain("一个人的多个助手也在同一个加密房间里分工。");
      expect(host.textContent).not.toContain("支付回调评审");

      const teamTab = Array.from(host.querySelectorAll("button")).find((button) => button.textContent?.includes("团队项目房"))!;
      act(() => {
        teamTab.click();
      });

      expect(host.textContent).toContain("支付回调评审");
      expect(host.textContent).toContain("私密代码留在本机，平台看不到聊天内容。");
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
      expect(museRow.textContent).toContain("待审批");
      expect(host.textContent).toContain("Muse 申请加入房间");

      const approveBtn = Array.from(host.querySelectorAll("button")).find(
        (b) => b.textContent?.trim() === "批准入房",
      )!;
      act(() => {
        approveBtn.click();
      });

      expect(host.textContent).toContain("Muse 已加入房间");
      expect(museRow.textContent).not.toContain("待审批");
      expect(museRow.querySelector(".lp-dot--online")).not.toBeNull();
    } finally {
      unmount();
    }
  });

  it("links primary CTA to /login?next=%2Fhome when logged out and /home when logged in", () => {
    const first = mountLanding();
    try {
      const heroCta = first.host.querySelector<HTMLAnchorElement>(".lp-hero .lp-cta a.ui-button--primary")!;
      expect(heroCta.getAttribute("href")).toBe("/login?next=%2Fhome");
    } finally {
      first.unmount();
    }

    useAuthStore.getState().setSession(
      { id: "u-1", username: "wangda", display_name: "王达", user_type: "human" },
      "token-abc",
    );
    const second = mountLanding();
    try {
      const heroCta = second.host.querySelector<HTMLAnchorElement>(".lp-hero .lp-cta a.ui-button--primary")!;
      expect(heroCta.getAttribute("href")).toBe("/home");
    } finally {
      second.unmount();
    }
  });
});
