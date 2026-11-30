// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastContainer } from "../ui/Toast";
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


  it("shows the calm lock toast and preserves only the ciphertext draft cue", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const address = "0x1111111111111111111111111111111111111111";
    localStorage.setItem(`mapr-draft-v1:room-1:${address}`, JSON.stringify({ v: 1, iv: "0x12", ct: "0x34" }));
    const onLock = vi.fn();
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(<>
      <E2eeBadge ready humans={1} agents={0} address={address} onLock={onLock} />
      <ToastContainer />
    </>));

    const directLock = host.querySelector<HTMLButtonElement>('button[aria-label="立即锁定并清除本机解密内容"]');
    await act(async () => directLock?.click());

    expect(onLock).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("已上锁，这台设备上的聊天内容已收起");
    expect(host.textContent).toContain("草稿已安全保留");
    expect(host.textContent).not.toContain("0x34");
    act(() => root.unmount());
    localStorage.clear();
  });

  it("handles the room lock command before the workspace fallback so the same tactile path is used", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const onLock = vi.fn();
    const fallback = vi.fn();
    window.addEventListener("parlor:room-command", fallback);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(
      <E2eeBadge ready humans={1} agents={0} address="0x1111111111111111111111111111111111111111" onLock={onLock} />,
    ));

    await act(async () => {
      window.dispatchEvent(new CustomEvent("parlor:room-command", { detail: { type: "room.lock" }, cancelable: true }));
      await Promise.resolve();
    });

    expect(onLock).toHaveBeenCalledTimes(1);
    expect(fallback).not.toHaveBeenCalled();
    window.removeEventListener("parlor:room-command", fallback);
    act(() => root.unmount());
  });

  it("waits for one short tactile exit in full motion but locks instantly for reduced motion", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.useFakeTimers();
    const matchMedia = vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    vi.stubGlobal("matchMedia", matchMedia);
    const onLock = vi.fn();
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(
      <E2eeBadge ready humans={1} agents={0} address="0x1111111111111111111111111111111111111111" onLock={onLock} />,
    ));

    const directLock = host.querySelector<HTMLButtonElement>('button[aria-label="立即锁定并清除本机解密内容"]');
    await act(async () => directLock?.click());
    expect(onLock).not.toHaveBeenCalled();
    expect(document.body.classList.contains("parlor-room-locking")).toBe(true);
    await act(async () => {
      vi.advanceTimersByTime(170);
      await Promise.resolve();
    });
    expect(onLock).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("parlor-room-locking")).toBe(false);

    act(() => root.unmount());
    host.remove();
    vi.useRealTimers();

    matchMedia.mockImplementation(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    const reducedLock = vi.fn();
    const reducedHost = document.createElement("div");
    document.body.appendChild(reducedHost);
    const reducedRoot = createRoot(reducedHost);
    act(() => reducedRoot.render(
      <E2eeBadge ready humans={1} agents={0} address="0x1111111111111111111111111111111111111111" onLock={reducedLock} />,
    ));
    const reducedButton = reducedHost.querySelector<HTMLButtonElement>('button[aria-label="立即锁定并清除本机解密内容"]');
    await act(async () => reducedButton?.click());
    expect(reducedLock).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("parlor-room-locking")).toBe(false);
    act(() => reducedRoot.unmount());
    reducedHost.remove();
    vi.useRealTimers();
  });

  it("settles exactly one lock when the room unmounts during the tactile exit", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.useFakeTimers();
    const matchMedia = vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    vi.stubGlobal("matchMedia", matchMedia);
    const onLock = vi.fn();
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => root.render(
      <E2eeBadge ready humans={1} agents={0} address="0x1111111111111111111111111111111111111111" onLock={onLock} />,
    ));

    const directLock = host.querySelector<HTMLButtonElement>('button[aria-label="立即锁定并清除本机解密内容"]');
    await act(async () => directLock?.click());
    expect(onLock).not.toHaveBeenCalled();
    expect(document.body.classList.contains("parlor-room-locking")).toBe(true);

    await act(async () => {
      vi.advanceTimersByTime(80);
      await Promise.resolve();
    });
    act(() => root.unmount());

    expect(onLock).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("parlor-room-locking")).toBe(false);
    await act(async () => {
      vi.advanceTimersByTime(170);
      await Promise.resolve();
    });
    expect(onLock).toHaveBeenCalledTimes(1);
    host.remove();
    vi.useRealTimers();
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
