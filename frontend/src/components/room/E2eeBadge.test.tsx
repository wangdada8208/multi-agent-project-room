// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { E2eeBadge, EncryptionDetails } from "./E2eeBadge";

describe("EncryptionDetails", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    vi.unstubAllGlobals();
  });

  it("exposes immediate manual locking in the identity area", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const onLock = vi.fn();
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(
      <EncryptionDetails ready groupId="group" address="0x1111111111111111111111111111111111111111" onLock={onLock} />,
    ));

    expect(host.textContent).toContain("本机加密身份已解锁");
    const lock = [...host.querySelectorAll("button")].find((button) => button.textContent === "立即锁定");
    expect(lock).toBeDefined();
    await act(async () => lock?.click());
    expect(onLock).toHaveBeenCalledTimes(1);
    act(() => root.unmount());
  });
  it("uses plain assistant wording in the ready mobile badge", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(<E2eeBadge ready humans={1} agents={0} />));

    expect(host.querySelector(".wb-mobile")?.textContent).toContain("已端到端加密");
    expect(host.querySelector(".wb-mobile")?.textContent).toContain("0 个助手");
    expect(host.querySelector(".wb-desktop")?.textContent).toContain("已端到端加密");
    expect(host.textContent).not.toContain("Agent");
    act(() => root.unmount());
  });

  it("states locked encryption plainly on mobile and desktop instead of implying completion", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(<E2eeBadge ready={false} humans={2} agents={1} />));

    expect(host.querySelector(".wb-mobile")?.textContent).toContain("加密未解锁");
    expect(host.querySelector(".wb-mobile")?.textContent).toContain("2 人 · 1 个助手");
    expect(host.querySelector(".wb-desktop")?.textContent).toContain("加密未解锁");
    expect(host.querySelector(".wb-mobile")?.textContent).not.toContain("端到端加密");
    expect(host.querySelector(".wb-desktop")?.textContent).not.toContain("端到端加密");
    act(() => root.unmount());
  });

  it("keeps a visible immediate-lock exit available while encryption is still connecting", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const onLock = vi.fn();
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(
      <E2eeBadge ready={false} connecting humans={1} agents={0} address="0x1111111111111111111111111111111111111111" onLock={onLock} />,
    ));

    const directLock = host.querySelector<HTMLButtonElement>('button[aria-label="立即锁定并清除本机解密内容"]');
    expect(directLock).not.toBeNull();
    expect(directLock?.textContent).toContain("立即锁定");
    await act(async () => directLock?.click());
    expect(onLock).toHaveBeenCalledTimes(1);
    act(() => root.unmount());
  });

  it("states connecting encryption as in progress on mobile and desktop", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(<E2eeBadge ready={false} connecting humans={2} agents={1} />));

    expect(host.querySelector(".wb-mobile")?.textContent).toContain("正在连接加密…");
    expect(host.querySelector(".wb-desktop")?.textContent).toContain("正在连接加密…");
    expect(host.querySelector(".wb-mobile")?.textContent).not.toContain("端到端加密");
    act(() => root.unmount());
  });
});
