// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { cloudAgentConnectCommand } from "../../lib/agentPresets";
import { CommandBlock } from "./CommandBlock";

it("copies the exact generated command from either display mode", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  const writeText = vi.fn(async () => {});
  const clipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  const rootElement = document.createElement("div");
  const root = createRoot(rootElement);
  const command = cloudAgentConnectCommand({
    hubOrigin: "https://example.com", inviteUrl: "https://example.com/rooms/room?invite=example%26",
    title: "Grok Bot", env: "dev",
  });

  try {
    act(() => root.render(<CommandBlock command={command} />));
    expect(rootElement.querySelector("code")?.textContent).not.toBe(command);
    const [toggle, copy] = rootElement.querySelectorAll("button");
    await act(async () => { copy.click(); });
    expect(writeText).toHaveBeenNthCalledWith(1, command);
    act(() => toggle.click());
    expect(rootElement.querySelector("code")?.textContent).toBe(command);
    await act(async () => { copy.click(); });
    expect(writeText).toHaveBeenNthCalledWith(2, command);
  } finally {
    act(() => root.unmount());
    if (clipboard) Object.defineProperty(navigator, "clipboard", clipboard);
    else Reflect.deleteProperty(navigator, "clipboard");
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});

it("redacts invite tokens and hides npm ci in collapsed summary while copying exact command", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const writeText = vi.fn(async () => {});
  const clipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  const rootElement = document.createElement("div");
  const root = createRoot(rootElement);
  const secretCommand = "curl -fsSL https://example.com/setup.sh && npm ci && node bridge.mjs --url https://example.com/join?invite=supersecretinvite99";

  try {
    act(() => root.render(<CommandBlock command={secretCommand} />));
    const codeText = rootElement.querySelector("code")?.textContent ?? "";
    expect(codeText).toContain("下载并安装连接程序");
    expect(codeText).not.toContain("npm ci");
    expect(codeText).not.toContain("supersecretinvite99");
    expect(rootElement.querySelectorAll("[style]")).toHaveLength(0);

    const [toggle, copy] = rootElement.querySelectorAll("button");
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    await act(async () => { copy.click(); });
    expect(writeText).toHaveBeenCalledWith(secretCommand);

    act(() => toggle.click());
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(rootElement.querySelector("code")?.textContent).toBe(secretCommand);
  } finally {
    act(() => root.unmount());
    if (clipboard) Object.defineProperty(navigator, "clipboard", clipboard);
    else Reflect.deleteProperty(navigator, "clipboard");
    vi.unstubAllGlobals();
  }
});

it("shows empty summary safely without inline styles for single-line plain command", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const rootElement = document.createElement("div");
  const root = createRoot(rootElement);
  try {
    act(() => root.render(<CommandBlock command="echo ready" />));
    expect(rootElement.querySelector("code")?.textContent).toBe("echo ready");
    expect(rootElement.querySelectorAll("[style]")).toHaveLength(0);
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
