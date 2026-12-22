// @vitest-environment jsdom
import fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { XMTP_NETWORK_ERROR_MESSAGE } from "../../lib/xmtpLocalIdentity";
import { RoomStatusCard } from "./RoomStatusCard";

describe("RoomStatusCard encryption states", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function renderCard(props: Partial<Parameters<typeof RoomStatusCard>[0]>) {
    const finalProps: Parameters<typeof RoomStatusCard>[0] = {
      view: { kind: "enableGroup" },
      address: "",
      roomId: "room",
      accepted: false,
      binding: false,
      canBind: true,
      isOwner: false,
      hasOtherMembers: false,
      onUnlock: vi.fn(),
      onBind: vi.fn(),
      onReconnect: vi.fn(),
      onInvite: vi.fn(),
      starters: [],
      ...props,
    };
    act(() => root.render(<MemoryRouter><RoomStatusCard {...finalProps} /></MemoryRouter>));
    return finalProps;
  }

  it("shows a smooth automatic enabling state instead of a second manual decision", () => {
    renderCard({ view: { kind: "enableGroup" }, binding: true });

    expect(host.textContent).toContain("正在开启端到端加密…");
    expect(host.textContent).not.toContain("立即启用");
  });

  it("shows retry enabling only after automatic binding fails", async () => {
    const onBind = vi.fn();
    renderCard({
      view: { kind: "error", message: "暂时无法开启端到端加密，请稍后重试。", reason: "bind" },
      onBind,
    });

    expect(host.textContent).toContain("端到端加密开启失败");
    const retry = [...host.querySelectorAll("button")].find((button) => button.textContent === "重试开启");
    expect(retry).toBeDefined();
    await act(async () => retry?.click());
    expect(onBind).toHaveBeenCalledTimes(1);
  });

  it("explains that the connecting state is bounded and will end in a retryable result", () => {
    renderCard({ view: { kind: "connecting" } });

    expect(host.textContent).toContain("正在连接加密对话");
    expect(host.textContent).toContain("15 秒");
    expect(host.textContent).toContain("重试连接");
    expect(host.textContent).toContain("口令只留在这台浏览器");
  });

  it("assures the user that a connection failure leaves local data safe and names the lock exit", () => {
    renderCard({ view: { kind: "error", message: XMTP_NETWORK_ERROR_MESSAGE, reason: "connect" } });

    expect(host.textContent).toContain("重试连接");
    expect(host.textContent).toContain("本机数据还在");
    expect(host.textContent).toContain("页面顶部");
    expect(host.textContent).toContain("立即锁定");
  });

  it("uses the Chinese network failure copy with a retry action", () => {
    renderCard({ view: { kind: "error", message: XMTP_NETWORK_ERROR_MESSAGE, reason: "connect" } });

    expect(host.textContent).toContain("暂时连不上加密网络，请稍后重试");
    expect(host.textContent).toContain("重试连接");
    expect(host.textContent).not.toContain("Decryption failed");
  });

  it("gives an empty ready room direct first actions even without starter chips", async () => {
    const onInvite = vi.fn();
    renderCard({ view: { kind: "ready" }, roomId: "room-1", onInvite, starters: [] });

    expect(host.textContent).toContain("从第一句话开始");
    expect(host.querySelector("button.wb-suggestion")).toBeNull();
    expect(host.textContent).not.toContain("XMTP");
    const connect = host.querySelector<HTMLAnchorElement>('a[href="/agents?room=room-1"]');
    expect(connect?.textContent).toContain("接入助手");
    const invite = [...host.querySelectorAll("button")].find((button) => button.textContent === "邀请同事");
    expect(invite).toBeDefined();
    await act(async () => invite?.click());
    expect(onInvite).toHaveBeenCalledTimes(1);
  });

  it("uses a small conversation mark in an empty ready room", () => {
    renderCard({ view: { kind: "ready" }, starters: [] });

    expect(host.querySelector(".wb-welcome__scene")).toBeNull();
    expect(host.querySelector('.wb-welcome__mark[aria-hidden="true"]')).not.toBeNull();
    expect(host.querySelector(".wb-welcome__mark svg")).not.toBeNull();
  });

  it("prefills each suggestion when an assistant is available", async () => {
    const onStarter = vi.fn();
    renderCard({
      view: { kind: "ready" },
      starters: ["@助手 你好，请先介绍一下你能协助的工作", "@助手 帮我拆解接下来的推进计划"],
      onStarter,
    });

    const suggestions = [...host.querySelectorAll<HTMLButtonElement>("button.wb-suggestion")];
    expect(suggestions.map((button) => button.lastElementChild?.textContent)).toEqual([
      "@助手 你好，请先介绍一下你能协助的工作", "@助手 帮我拆解接下来的推进计划",
    ]);
    expect(suggestions[1]?.querySelector('.wb-suggestion__mark[aria-hidden="true"]')).not.toBeNull();
    await act(async () => suggestions[1]?.click());
    expect(onStarter).toHaveBeenCalledExactlyOnceWith("@助手 帮我拆解接下来的推进计划");
  });

  it.each(["locked", "connecting", "enableGroup", "waitForGroup", "awaitingApproval", "awaitingAdd", "notInGroup"] as const)(
    "withholds quickstart in the %s state",
    (kind) => {
      const onStarter = vi.fn();
      renderCard({ view: { kind }, starters: ["这是一句私密起手句"], onStarter });
      expect(host.querySelector(".wb-welcome")).toBeNull();
      expect(host.textContent).not.toContain("这是一句私密起手句");
      expect(onStarter).not.toHaveBeenCalled();
    },
  );

  it.each([0, 1, 2])("fills the default starter at position %i only after activation", async (index) => {
    const onStarter = vi.fn();
    renderCard({ view: { kind: "ready" }, onStarter });
    const button = host.querySelectorAll<HTMLButtonElement>(".wb-suggestion")[index];
    button.focus();
    expect(document.activeElement).toBe(button);
    expect(onStarter).not.toHaveBeenCalled();
    await act(async () => button.click());
    expect(onStarter).toHaveBeenCalledExactlyOnceWith(button.textContent);
  });

  it("preserves the exact wording of seeded starter suggestions", () => {
    fc.assert(fc.property(fc.stringMatching(/^[林舟简同事]{1,24}$/), (name) => {
      const onStarter = vi.fn();
      const text = `@${name} 请帮我列出下一步。`;
      renderCard({ view: { kind: "ready" }, starters: [text], onStarter });
      const suggestions = host.querySelectorAll<HTMLButtonElement>(".wb-suggestion");
      expect(suggestions).toHaveLength(1);
      act(() => suggestions[0].click());
      expect(onStarter).toHaveBeenCalledExactlyOnceWith(text);
    }), { seed: 181_003, numRuns: 24 });
  });

  it("keeps the member-facing invitation copy when a non-owner is outside the group", () => {
    renderCard({ view: { kind: "notInGroup" }, isOwner: false, hasOtherMembers: true });

    expect(host.textContent).toContain("请向房主索取邀请链接，或把这台设备的入场地址发给房主");
    expect(host.textContent).not.toContain("新建一个房间");
  });

  it("gives an owner without other members an honest recovery exit instead of the circular owner copy", () => {
    renderCard({ view: { kind: "notInGroup" }, isOwner: true, hasOtherMembers: false, address: "0xabc" });

    expect(host.textContent).toContain("这台设备的钥匙已更换，暂时无法解密原来的对话");
    expect(host.textContent).toContain("用那台设备打开本房间即可自动把这台设备加回群");
    expect(host.textContent).toContain("原有加密对话无法恢复");
    expect(host.textContent).not.toContain("请向房主索取邀请链接");
    const newRoom = [...host.querySelectorAll("a")].find((link) => link.textContent === "新建一个房间");
    expect(newRoom?.getAttribute("href")).toBe("/home");
    expect(host.textContent).toContain("重新检查入群");
  });

  it("never shows the circular owner copy to an owner even when the room has other members", () => {
    renderCard({ view: { kind: "notInGroup" }, isOwner: true, hasOtherMembers: true });

    expect(host.textContent).toContain("这台设备的钥匙已更换，暂时无法解密原来的对话");
    expect(host.textContent).not.toContain("请向房主索取邀请链接");
    expect([...host.querySelectorAll("a")].some((link) => link.textContent === "新建一个房间")).toBe(true);
  });

  it("renders invite relay progress steps with zero inline styles", () => {
    renderCard({
      view: { kind: "awaitingAdd" },
      inviteRelay: {
        approvalPassed: true,
        deviceKeyRegistered: false,
        groupConfirmed: false,
        checking: false,
      },
    });
    expect(host.querySelector(".wb-relay-steps")).not.toBeNull();
    expect(host.querySelector("[style]")).toBeNull();
    expect(host.querySelectorAll(".wb-relay-step--done")).toHaveLength(1);
    expect(host.querySelectorAll(".wb-relay-step--current")).toHaveLength(1);
    expect(host.textContent).toContain("审批通过：已完成");
    expect(host.textContent).toContain("设备钥匙已登记：等待中");
  });

  it("shows checking label and triggers onCheckNow in relay progress", () => {
    const onCheckNow = vi.fn();
    renderCard({
      view: { kind: "awaitingApproval" },
      inviteRelay: {
        approvalPassed: true,
        deviceKeyRegistered: true,
        groupConfirmed: false,
        checking: true,
        onCheckNow,
      },
    });
    expect(host.textContent).toContain("等待加密群确认：正在检查");
    const button = host.querySelector<HTMLButtonElement>(".wb-relay-steps__check");
    expect(button).not.toBeNull();
    expect(button?.disabled).toBe(true);
  });

  it("displays relay error alert and enables immediate retry when idle", async () => {
    const onCheckNow = vi.fn();
    renderCard({
      view: { kind: "awaitingAdd" },
      inviteRelay: {
        approvalPassed: true,
        deviceKeyRegistered: false,
        groupConfirmed: false,
        checking: false,
        lastError: "网络暂时抖动",
        onCheckNow,
      },
    });
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("网络暂时抖动");
    const button = host.querySelector<HTMLButtonElement>(".wb-relay-steps__check");
    await act(async () => button?.click());
    expect(onCheckNow).toHaveBeenCalledOnce();
  });

  it("shows inviteError retry action when onRetryInvite is provided", async () => {
    const onRetryInvite = vi.fn();
    renderCard({
      view: { kind: "inviteError", message: "邀请已失效，请重试。" },
      onRetryInvite,
    });
    const retry = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "重试核销");
    expect(retry).toBeDefined();
    await act(async () => retry?.click());
    expect(onRetryInvite).toHaveBeenCalledOnce();
  });

  it("renders address details disclosure cleanly when awaiting approval", () => {
    renderCard({
      view: { kind: "awaitingApproval" },
      address: "0x1234567890abcdef",
    });
    expect(host.querySelector("details summary")?.textContent).toContain("我的入场地址");
    expect(host.querySelector("details code")?.textContent).toBe("0x1234567890abcdef");
  });
});
