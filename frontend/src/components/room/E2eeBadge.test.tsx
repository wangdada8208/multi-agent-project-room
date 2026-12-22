// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastContainer } from "../ui/Toast";
import { E2eeBadge, EncryptionDetails } from "./E2eeBadge";

const ADDRESS = "0x1111111111111111111111111111111111111111";

const mountedRoots: Array<{ root: Root; host: HTMLElement }> = [];

function mount() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  if (typeof globalThis.ResizeObserver === "undefined") {
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  }
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const entry = { host, root };
  mountedRoots.push(entry);
  return entry;
}

function unmount(root: Root, host: HTMLElement) {
  const index = mountedRoots.findIndex((entry) => entry.root === root);
  if (index >= 0) mountedRoots.splice(index, 1);
  act(() => root.unmount());
  host.remove();
}

function badge(host: HTMLElement): HTMLButtonElement {
  const button = host.querySelector<HTMLButtonElement>(".wb-encryption__badge");
  expect(button).not.toBeNull();
  return button as HTMLButtonElement;
}

async function openPopover(host: HTMLElement) {
  await act(async () => badge(host).click());
  await vi.waitFor(() => {
    expect(document.querySelector(".wb-encryption__popover")).not.toBeNull();
  });
}

function immediateLock(scope: ParentNode = document): HTMLButtonElement {
  const button = [...scope.querySelectorAll("button")].find((candidate) => candidate.textContent === "立即锁定");
  expect(button).toBeDefined();
  return button as HTMLButtonElement;
}

function stubMotion(matches: boolean) {
  const matchMedia = vi.fn(() => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("matchMedia", matchMedia);
  return matchMedia;
}

describe("EncryptionDetails", () => {
  afterEach(() => {
    while (mountedRoots.length > 0) {
      const entry = mountedRoots.pop()!;
      act(() => entry.root.unmount());
      entry.host.remove();
    }
    document.body.innerHTML = "";
    document.body.classList.remove("parlor-room-locking");
    localStorage.clear();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("exposes immediate manual locking in the identity area", async () => {
    const onLock = vi.fn();
    const { host, root } = mount();
    act(() => root.render(
      <EncryptionDetails ready groupId="group" address={ADDRESS} onLock={onLock} />,
    ));

    expect(host.textContent).toContain("此标签页已解锁");
    await act(async () => immediateLock(host).click());
    expect(onLock).toHaveBeenCalledTimes(1);
    unmount(root, host);
  });

  it("uses plain encryption wording in the tactile badge", () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready />));

    expect(badge(host).getAttribute("aria-label")).toBe("已端到端加密，点按查看说明");
    expect(badge(host).textContent).toContain("已端到端加密");
    expect(badge(host).textContent).toContain("已加密");
    expect(host.textContent).not.toContain("Agent");
    unmount(root, host);
  });

  it("states locked encryption plainly instead of implying completion", () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready={false} />));

    expect(badge(host).getAttribute("aria-label")).toBe("加密未解锁，点按查看说明");
    expect(badge(host).textContent).toContain("加密未解锁");
    expect(badge(host).textContent).toContain("未解锁");
    unmount(root, host);
  });

  it("states connecting encryption as in progress", () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready={false} connecting />));

    expect(badge(host).getAttribute("aria-label")).toBe("正在连接加密…，点按查看说明");
    expect(badge(host).textContent).toContain("正在连接加密…");
    expect(badge(host).textContent).toContain("连接中");
    unmount(root, host);
  });

  it("opens the plain-language paper card and folds full identifiers into the advanced area", async () => {
    const { host, root } = mount();
    const groupId = "room-secret-group-abcdef0123456789";
    act(() => root.render(<E2eeBadge ready groupId={groupId} address={ADDRESS} onLock={() => {}} />));

    expect(document.querySelector(".wb-encryption__popover")).toBeNull();
    await openPopover(host);
    const popover = document.querySelector<HTMLElement>(".wb-encryption__popover");
    expect(popover?.getAttribute("role")).toBe("dialog");
    expect(popover?.classList.contains("pd-paper-lift")).toBe(true);
    expect(popover?.classList.contains("lg-glass")).toBe(false);
    expect(popover?.textContent).toContain("这间房已端到端加密");
    expect(popover?.textContent).toContain("只有房间里的人能解开，平台看不到聊天内容。");
    expect(popover?.textContent).toContain("图片和文件也会先在这台设备上加锁，再发给房间里的人。");
    expect(popover?.textContent).toContain("新成员或助手进入前，需要房主邀请。");
    expect(popover?.textContent).not.toContain(groupId);
    expect(popover?.textContent).not.toContain(ADDRESS);
    expect(popover?.textContent).not.toMatch(/XMTP|MLS|AES|EIP-191|cipher|0x/iu);

    const toggle = [...document.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "高级：完整标识");
    expect(toggle?.getAttribute("aria-expanded")).toBe("false");
    expect(popover?.textContent).not.toContain("房间完整标识");
    await act(async () => toggle?.click());
    expect(toggle?.getAttribute("aria-expanded")).toBe("true");
    expect(popover?.textContent).toContain("房间完整标识");
    expect(popover?.textContent).toContain("这台设备完整标识");
    expect(popover?.textContent).toContain(groupId);
    expect(popover?.textContent).toContain(ADDRESS);
    unmount(root, host);
  });

  it("moves initial focus inside the encryption dialog and allows keyboard access to all buttons", async () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready groupId="group-1" address={ADDRESS} onLock={vi.fn()} />));
    await openPopover(host);

    const popover = document.querySelector<HTMLElement>(".wb-encryption__popover");
    const lockButton = popover?.querySelector<HTMLButtonElement>(".wb-privacy__lock-action");
    const techToggle = popover?.querySelector<HTMLButtonElement>(".wb-privacy__tech-toggle");
    expect(lockButton).not.toBeNull();
    expect(techToggle).not.toBeNull();
    await vi.waitFor(() => {
      expect(popover?.contains(document.activeElement)).toBe(true);
    });
    act(() => techToggle?.focus());
    expect(document.activeElement).toBe(techToggle);
    unmount(root, host);
  });

  it("closes with Escape and returns focus to the badge", async () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready />));
    await openPopover(host);

    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    await vi.waitFor(() => {
      expect(document.querySelector(".wb-encryption__popover")).toBeNull();
      expect(document.activeElement).toBe(badge(host));
    });
    unmount(root, host);
  });

  it("does not close when Escape is only ending an IME composition", async () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready />));
    await openPopover(host);

    const event = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    Object.defineProperty(event, "isComposing", { value: true });
    await act(async () => {
      document.dispatchEvent(event);
    });
    expect(document.querySelector(".wb-encryption__popover")).not.toBeNull();
    unmount(root, host);
  });

  it("closes when pressing outside the card and returns focus to the badge", async () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready />));
    await openPopover(host);

    await act(async () => {
      document.body.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true, button: 0 }));
      document.body.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, button: 0 }));
    });
    await vi.waitFor(() => {
      expect(document.querySelector(".wb-encryption__popover")).toBeNull();
      expect(document.activeElement).toBe(badge(host));
    });
    unmount(root, host);
  });

  it("keeps a visible immediate-lock exit inside the card while encryption is still connecting", async () => {
    const onLock = vi.fn();
    const { host, root } = mount();
    act(() => root.render(
      <E2eeBadge ready={false} connecting address={ADDRESS} onLock={onLock} />,
    ));

    await openPopover(host);
    await act(async () => immediateLock().click());
    expect(onLock).toHaveBeenCalledTimes(1);
    unmount(root, host);
  });

  it("shows the calm lock toast and preserves only the ciphertext draft cue", async () => {
    localStorage.setItem(`mapr-draft-v1:room-1:${ADDRESS}:revision:example`, JSON.stringify({ v: 2, iv: "0x12", ct: "0x34" }));
    const onLock = vi.fn();
    const { host, root } = mount();
    act(() => root.render(<>
      <E2eeBadge ready address={ADDRESS} onLock={onLock} />
      <ToastContainer />
    </>));

    await openPopover(host);
    await act(async () => immediateLock().click());

    expect(onLock).toHaveBeenCalledTimes(1);
    // Toast renders lazily through sonner (Wave 140A); await the loaded surface.
    await vi.waitFor(() => {
      expect(host.textContent).toContain("已上锁，同一浏览器中的聊天内容已收起");
      expect(host.textContent).toContain("草稿已安全保留");
    });
    expect(host.textContent).not.toContain("0x34");
    unmount(root, host);
  });

  it("handles the room lock command before the workspace fallback so the same tactile path is used", async () => {
    const onLock = vi.fn();
    const fallback = vi.fn();
    window.addEventListener("parlor:room-command", fallback);
    const { host, root } = mount();
    await act(async () => root.render(
      <E2eeBadge ready address={ADDRESS} onLock={onLock} />,
    ));

    await act(async () => {
      window.dispatchEvent(new CustomEvent("parlor:room-command", { detail: { type: "room.lock" }, cancelable: true }));
      await Promise.resolve();
    });

    expect(onLock).toHaveBeenCalledTimes(1);
    expect(fallback).not.toHaveBeenCalled();
    window.removeEventListener("parlor:room-command", fallback);
    unmount(root, host);
  });

  it("locks before the tactile exit in both motion modes", async () => {
    vi.useFakeTimers();
    const matchMedia = stubMotion(false);
    const onLock = vi.fn();
    const { host, root } = mount();
    act(() => root.render(
      <E2eeBadge ready address={ADDRESS} onLock={onLock} />,
    ));

    await openPopover(host);
    await act(async () => immediateLock().click());
    expect(onLock).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("parlor-room-locking")).toBe(true);
    await act(async () => {
      vi.advanceTimersByTime(170);
      await Promise.resolve();
    });
    expect(onLock).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("parlor-room-locking")).toBe(false);
    unmount(root, host);
    vi.useRealTimers();

    matchMedia.mockImplementation(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    const reducedLock = vi.fn();
    const reduced = mount();
    act(() => reduced.root.render(
      <E2eeBadge ready address={ADDRESS} onLock={reducedLock} />,
    ));
    await openPopover(reduced.host);
    await act(async () => immediateLock().click());
    expect(reducedLock).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("parlor-room-locking")).toBe(false);
    unmount(reduced.root, reduced.host);
    vi.useRealTimers();
  });

  it("settles exactly one lock when the room unmounts during the tactile exit", async () => {
    vi.useFakeTimers();
    stubMotion(false);
    const onLock = vi.fn();
    const { host, root } = mount();
    act(() => root.render(
      <E2eeBadge ready address={ADDRESS} onLock={onLock} />,
    ));

    await openPopover(host);
    await act(async () => immediateLock().click());
    expect(onLock).toHaveBeenCalledTimes(1);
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

  it("exposes semantic trust state and tone attributes for ready, connecting, and locked states", () => {
    const { host, root } = mount();
    act(() => root.render(<EncryptionDetails ready />));
    expect(host.querySelector(".wb-privacy")?.getAttribute("data-trust-state")).toBe("ready");
    expect(host.querySelector(".wb-privacy")?.getAttribute("data-trust-tone")).toBe("jade");

    act(() => root.render(<EncryptionDetails ready={false} connecting />));
    expect(host.querySelector(".wb-privacy")?.getAttribute("data-trust-state")).toBe("connecting");
    expect(host.querySelector(".wb-privacy")?.getAttribute("data-trust-tone")).toBe("info");

    act(() => root.render(<EncryptionDetails ready={false} />));
    expect(host.querySelector(".wb-privacy")?.getAttribute("data-trust-state")).toBe("locked");
    expect(host.querySelector(".wb-privacy")?.getAttribute("data-trust-tone")).toBe("amber");
    unmount(root, host);
  });

  it("uses header-friendly ready copy inside roomHeader mode without dropping short label", () => {
    const { host, root } = mount();
    act(() => root.render(<E2eeBadge ready roomHeader />));
    expect(host.querySelector(".wb-encryption__label-full")?.textContent).toBe("只有房间里的人能看到");
    expect(host.querySelector(".wb-encryption__label-short")?.textContent).toBe("已加密");
    unmount(root, host);
  });

  it("renders three plain-language trust checklist points in EncryptionDetails", () => {
    const { host, root } = mount();
    act(() => root.render(<EncryptionDetails ready />));
    expect(host.querySelectorAll(".wb-privacy ul li")).toHaveLength(3);
    unmount(root, host);
  });
});
