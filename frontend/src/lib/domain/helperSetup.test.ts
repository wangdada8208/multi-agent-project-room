import { describe, expect, it } from "vitest";
import {
  buildHelperOnboardingSteps,
  deriveHelperOnboardingPhase,
  detectHelperPlatform,
  formatHelperOriginLabel,
  getHelperPlatformMeta,
  hasHelperJargon,
  HELPER_PRIVACY_PROMISES,
  helperHeroStatusText,
  isSafeHelperDownloadUrl,
} from "./helperSetup";

describe("helperSetup domain", () => {
  it("keeps all privacy promise items free of engineering jargon", () => {
    expect(HELPER_PRIVACY_PROMISES).toHaveLength(3);
    for (const item of HELPER_PRIVACY_PROMISES) {
      expect(hasHelperJargon(item.title)).toBe(false);
      expect(hasHelperJargon(item.detail)).toBe(false);
    }
    expect(HELPER_PRIVACY_PROMISES[0].title).toContain("本机加密");
    expect(HELPER_PRIVACY_PROMISES[1].title).toContain("服务器不看明文");
  });

  it("detects macOS, Windows, Linux, and mobile user agents accurately", () => {
    expect(detectHelperPlatform("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0)).toBe("mac");
    expect(detectHelperPlatform("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 0)).toBe("windows");
    expect(detectHelperPlatform("Mozilla/5.0 (X11; Linux x86_64)", 0)).toBe("linux");
    expect(detectHelperPlatform("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5)).toBe("mobile");
    expect(detectHelperPlatform("Mozilla/5.0 (Linux; Android 15)", 5)).toBe("mobile");
    expect(detectHelperPlatform("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5)).toBe("mobile");
  });

  it("falls back to linux when user agent is empty or unknown", () => {
    expect(detectHelperPlatform("", 0)).toBe("linux");
    expect(detectHelperPlatform("CustomBrowser/1.0", 0)).toBe("linux");
  });

  it("returns desktop download metadata and disables direct download on mobile", () => {
    for (const id of ["mac", "windows", "linux"] as const) {
      const meta = getHelperPlatformMeta(id);
      expect(meta.supportsDirectDownload).toBe(true);
      expect(hasHelperJargon(meta.detectedLabel)).toBe(false);
      expect(hasHelperJargon(meta.requirementsLabel)).toBe(false);
      expect(hasHelperJargon(meta.downloadLabel)).toBe(false);
    }
    const mobile = getHelperPlatformMeta("mobile");
    expect(mobile.supportsDirectDownload).toBe(false);
    expect(mobile.downloadLabel).toBe("复制接入链接");
  });

  it("enforces running before paired in onboarding phase derivation", () => {
    expect(deriveHelperOnboardingPhase({ running: false, paired: false })).toBe("download");
    expect(deriveHelperOnboardingPhase({ running: false, paired: true })).toBe("download");
    expect(deriveHelperOnboardingPhase({ running: true, paired: false })).toBe("pair");
    expect(deriveHelperOnboardingPhase({ running: true, paired: true })).toBe("ready");
  });

  it("builds exactly three sequential steps in download phase", () => {
    const steps = buildHelperOnboardingSteps({ running: false, paired: false });
    expect(steps).toHaveLength(3);
    expect(steps.map((s) => s.status)).toEqual(["current", "pending", "pending"]);
    expect(steps.map((s) => s.number)).toEqual([1, 2, 3]);
    expect(steps[0].title).toBe("下载并打开");
    expect(steps[1].title).toBe("确认配对");
    expect(steps[2].title).toBe("进房帮忙");
  });

  it("marks step 1 done and step 2 current while helper is running but unpaired", () => {
    const steps = buildHelperOnboardingSteps({ running: true, paired: false });
    expect(steps.map((s) => s.status)).toEqual(["done", "current", "pending"]);
    expect(steps[0].summary).toBe("电脑助手已启动");
    expect(steps[1].summary).toBe("复制一次性配对码");
  });

  it("marks steps 1 and 2 done and step 3 current when running and paired", () => {
    const steps = buildHelperOnboardingSteps({ running: true, paired: true });
    expect(steps.map((s) => s.status)).toEqual(["done", "done", "current"]);
    expect(steps[1].summary).toBe("这台电脑已绑定");
  });

  it("keeps step 2 pending if paired flag is true without a running helper", () => {
    const steps = buildHelperOnboardingSteps({ running: false, paired: true });
    expect(steps.map((s) => s.status)).toEqual(["current", "pending", "pending"]);
  });

  it("produces jargon-free hero copy across all onboarding states", () => {
    const states = [
      { mobile: false, running: false, paired: false },
      { mobile: false, running: true, paired: false },
      { mobile: false, running: true, paired: true },
      { mobile: true, running: false, paired: false },
    ];
    for (const state of states) {
      const hero = helperHeroStatusText(state);
      expect(hasHelperJargon(`${hero.eyebrow} ${hero.title} ${hero.subtitle} ${hero.ariaLabel}`)).toBe(false);
    }
    expect(helperHeroStatusText({ mobile: false, running: false, paired: false }).title).toBe("三步，把这台电脑接进来");
    expect(helperHeroStatusText({ mobile: false, running: true, paired: true }).ariaLabel).toBe("接入进度：进房帮忙");
  });

  it("validates safe helper download URLs and rejects unsafe schemes", () => {
    expect(isSafeHelperDownloadUrl("https://parlor.example/downloads/xmtp-member-latest.tar.gz")).toBe(true);
    expect(isSafeHelperDownloadUrl("http://127.0.0.1:4173/downloads/xmtp-member-latest.tar.gz")).toBe(true);
    expect(isSafeHelperDownloadUrl("/downloads/xmtp-member-latest.tar.gz")).toBe(true);
    expect(isSafeHelperDownloadUrl("javascript:alert(1)")).toBe(false);
    expect(isSafeHelperDownloadUrl("data:text/html,hi")).toBe(false);
    expect(isSafeHelperDownloadUrl("ftp://example.com/downloads/xmtp-member-latest.tar.gz")).toBe(false);
    expect(isSafeHelperDownloadUrl("https://example.com/other/file.zip")).toBe(false);
    expect(isSafeHelperDownloadUrl("")).toBe(false);
  });

  it("formats helper origin labels cleanly without exposing paths or queries", () => {
    expect(formatHelperOriginLabel("https://parlor.example:8443/rooms/1?secret=1#frag")).toBe("parlor.example:8443");
    expect(formatHelperOriginLabel("http://127.0.0.1:5173")).toBe("127.0.0.1:5173");
    expect(formatHelperOriginLabel("javascript:alert(1)")).toBe("当前站点");
    expect(formatHelperOriginLabel("not-a-url")).toBe("当前站点");
    expect(formatHelperOriginLabel("")).toBe("当前站点");
  });

  it("detects engineering jargon inside helper copy", () => {
    expect(hasHelperJargon("连接 XMTP 网络")).toBe(true);
    expect(hasHelperJargon("配置 MCP 服务")).toBe(true);
    expect(hasHelperJargon("输入 CLI 指令")).toBe(true);
    expect(hasHelperJargon("vault 损坏")).toBe(true);
    expect(hasHelperJargon("0xdeadbeef")).toBe(true);
    expect(hasHelperJargon("消息先在本机加密")).toBe(false);
  });
});
