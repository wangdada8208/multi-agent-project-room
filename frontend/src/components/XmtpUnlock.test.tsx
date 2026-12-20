// @vitest-environment jsdom
import fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  hasEncryptedVault,
  inboxAddress,
  LEGACY_STORAGE_KEY,
  lockXmtpIdentity,
  SESSION_UNLOCK_STORAGE_KEY,
  storeEncryptedKey,
  unlockPrivateKey,
  VAULT_STORAGE_KEY,
} from "../lib/xmtpLocalIdentity";
import { openEncryptedDraft } from "../lib/encryptedDrafts";
import { propertySeed } from "../__properties__/propertyTestUtils";
import type { XmtpUnlockHandoff } from "../lib/xmtpUnlockSession";
import { unlockOrCreateInboxKeySinglePass, XmtpUnlock } from "./XmtpUnlock";

const sampleKey = `0x${"ab".repeat(32)}`;
const goodPassword = "correct horse battery";
const REAL_ASYNC_TIMEOUT_MS = 15_000;

async function readUnlockCss(path = "./XmtpUnlock.css"): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read unlock source ${path}`);
  return source;
}

async function waitForUnlockAssertion(assertion: () => void) {
  await vi.waitFor(assertion, { timeout: REAL_ASYNC_TIMEOUT_MS, interval: 25 });
  await act(async () => {
    await Promise.resolve();
  });
}

async function flush(times = 5) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

function setNativeValue(el: HTMLInputElement, value: string) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function inputByLabel(host: HTMLElement, label: string) {
  const input = host.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`);
  if (!input) throw new Error(`Missing input ${label}`);
  return input;
}

function buttonByText(host: HTMLElement, text: string) {
  const button = [...host.querySelectorAll("button")].find((item) => item.textContent?.includes(text));
  if (!button) throw new Error(`Missing button ${text}`);
  return button;
}

function buttonByLabel(host: HTMLElement, label: string) {
  const button = host.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
  if (!button) throw new Error(`Missing button ${label}`);
  return button;
}

describe("XmtpUnlock", { timeout: 20_000 }, () => {
  let host: HTMLDivElement;
  let root: Root;
  let onUnlock: ReturnType<typeof vi.fn<(key: string) => void>>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    sessionStorage.clear();
    lockXmtpIdentity();
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    onUnlock = vi.fn<(key: string) => void>();
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    localStorage.clear();
    sessionStorage.clear();
    lockXmtpIdentity();
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("keeps first-time and returning lock screens free of engineering terms", async () => {
    await storeEncryptedKey(sampleKey, goodPassword);
    const serialized = localStorage.getItem(VAULT_STORAGE_KEY);
    expect(serialized).not.toBeNull();

    fc.assert(fc.property(
      fc.constantFrom("new", "returning", "existing-room"),
      fc.boolean(),
      (mode, revealPassphrase) => {
        localStorage.clear();
        if (mode === "returning" && serialized) localStorage.setItem(VAULT_STORAGE_KEY, serialized);
        if (mode === "existing-room") localStorage.setItem(LEGACY_STORAGE_KEY, sampleKey);
        act(() => root.render(null));
        act(() => root.render(<XmtpUnlock onUnlock={onUnlock} />));

        expect(host.textContent).toContain("输入口令后只在这台设备上解锁，平台看不到聊天内容。");
        expect(host.textContent).toContain("口令不会发给服务器。忘记口令无法找回，请记在安全的地方。");
        if (revealPassphrase) act(() => buttonByLabel(host, "显示口令").click());

        const labels = [...host.querySelectorAll("[aria-label], [title], [placeholder]")]
          .flatMap((element) => ["aria-label", "title", "placeholder"].map((name) => element.getAttribute(name)));
        expect([host.innerText ?? host.textContent, ...labels].join(" "))
          .not.toMatch(/XMTP|PBKDF2|salt|vault|cipher|keystore|0x/iu);
      },
    ), {
      seed: propertySeed(100),
      examples: [["new", false], ["returning", false], ["existing-room", false]],
      numRuns: 12,
    });
  });

  it("does not prewarm on mount and warms exactly once when the password field gains focus", async () => {
    act(() => root.unmount());
    vi.useFakeTimers();
    const prewarm = vi.fn(() => Promise.resolve());
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} prewarm={prewarm} />);
    });

    expect(prewarm).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(prewarm).not.toHaveBeenCalled();

    const password = inputByLabel(host, "设置口令");
    await act(async () => {
      password.focus();
      await Promise.resolve();
    });
    expect(prewarm).toHaveBeenCalledTimes(1);

    await act(async () => {
      password.blur();
      password.focus();
      await Promise.resolve();
    });
    expect(prewarm).toHaveBeenCalledTimes(1);

    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(prewarm).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  it("blocks mismatched creation passwords, explains the local-only passphrase, and toggles visibility", async () => {
    expect(host.textContent).toContain("输入口令后只在这台设备上解锁，平台看不到聊天内容。");
    expect(host.textContent).toContain("口令不会发给服务器。忘记口令无法找回，请记在安全的地方。");
    const password = inputByLabel(host, "设置口令");
    const confirmation = inputByLabel(host, "确认口令");
    expect(password.type).toBe("password");
    expect(confirmation.type).toBe("password");

    await act(async () => buttonByLabel(host, "显示口令").click());
    expect(inputByLabel(host, "设置口令").type).toBe("text");
    expect(inputByLabel(host, "确认口令").type).toBe("text");

    await act(async () => {
      setNativeValue(password, goodPassword);
      setNativeValue(confirmation, `${goodPassword} different`);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await flush();

    expect(host.textContent).toContain("两次输入的口令不一致，请重新输入");
    expect(hasEncryptedVault()).toBe(false);
    expect(onUnlock).not.toHaveBeenCalled();
  });

  it("links mismatch errors to the field and focuses the faulty input (Wave118C)", async () => {
    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), `${goodPassword} different`);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await flush();
    const confirmation = inputByLabel(host, "确认口令");
    expect(confirmation.getAttribute("aria-invalid")).toBe("true");
    expect(confirmation.getAttribute("aria-describedby")).toContain("xmtp-unlock-confirm-error");
    expect(document.getElementById("xmtp-unlock-confirm-error")?.textContent).toContain("两次输入的口令不一致，请重新输入");
    expect(document.activeElement).toBe(confirmation);
  });

  it("focuses the password field after a wrong-password error (Wave118C)", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    act(() => {
      root = createRoot(host);
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });
    await act(async () => setNativeValue(inputByLabel(host, "加密口令"), "wrong password"));
    await act(async () => buttonByText(host, "解锁").click());
    await waitForUnlockAssertion(() => {
      expect(host.textContent).toContain("口令不对，请检查大小写后重试，或点下方重设这把房间锁");
    });
    const password = inputByLabel(host, "加密口令");
    expect(password.getAttribute("aria-invalid")).toBe("true");
    expect(password.getAttribute("aria-describedby")).toContain("xmtp-unlock-password-error");
    expect(document.activeElement).toBe(password);
  });

  it("creates an encrypted vault and requires the passphrase again after refresh", async () => {
    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    expect(host.querySelector('input[type="checkbox"]')).toBeNull();
    expect(host.textContent).toContain("刷新页面后需要重新输入口令");

    await act(async () => buttonByText(host, "保存并进入").click());
    await waitForUnlockAssertion(() => expect(onUnlock).toHaveBeenCalledTimes(1));

    expect(onUnlock).toHaveBeenCalledTimes(1);
    const key = onUnlock.mock.calls[0][0];
    expect(key).toMatch(/^0x[0-9a-fA-F]{64}$/);
    expect(hasEncryptedVault()).toBe(true);
    expect(sessionStorage.getItem(SESSION_UNLOCK_STORAGE_KEY)).toBeNull();
    expect(localStorage.getItem(LEGACY_STORAGE_KEY)).toBeNull();
    expect(localStorage.getItem(VAULT_STORAGE_KEY)).not.toContain(key);
  });

  it("shows an actionable Chinese error for a wrong password without leaking the English exception", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    act(() => {
      root = createRoot(host);
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });

    await act(async () => setNativeValue(inputByLabel(host, "加密口令"), "wrong password"));
    await act(async () => buttonByText(host, "解锁").click());

    await waitForUnlockAssertion(() => {
      expect(host.textContent).toContain("口令不对，请检查大小写后重试，或点下方重设这把房间锁");
    });
    expect(host.textContent).not.toContain("Decryption failed");
    expect(onUnlock).not.toHaveBeenCalled();
  });

  it("gates the destructive reset behind the exact high-risk confirmation word", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    sessionStorage.setItem(SESSION_UNLOCK_STORAGE_KEY, sampleKey);
    act(() => {
      root = createRoot(host);
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });

    await act(async () => buttonByText(host, "忘记口令？重设这把房间锁").click());
    expect(host.textContent).toContain("高危操作：重设这把房间锁？");
    expect(host.textContent).toContain("重设后，这台设备上旧的加密聊天记录无法找回。");
    expect(host.textContent).toContain("如果你是房间里唯一成员且没有其他已登录设备，重设后将无法重新进入原有加密对话，需要新建一个房间继续。");

    const confirm = buttonByText(host, "确认重设");
    expect(confirm.disabled).toBe(true);
    await act(async () => confirm.click());
    await flush();
    expect(hasEncryptedVault()).toBe(true);

    const input = host.querySelector<HTMLInputElement>('input[aria-label="输入重设确认"]');
    if (!input) throw new Error("Missing reset confirmation input");
    await act(async () => setNativeValue(input, "我明白了"));
    expect(buttonByText(host, "确认重设").disabled).toBe(true);
    await act(async () => setNativeValue(input, "重设"));
    expect(buttonByText(host, "确认重设").disabled).toBe(false);

    await act(async () => buttonByText(host, "确认重设").click());
    await flush();

    expect(hasEncryptedVault()).toBe(false);
    expect(sessionStorage.getItem(SESSION_UNLOCK_STORAGE_KEY)).toBeNull();
    expect(host.textContent).toContain("给你的私密房间上把锁");
    expect(host.querySelector<HTMLInputElement>('input[aria-label="确认口令"]')).not.toBeNull();
  });

  it("does not trigger destructive reset from an Enter key used by an IME composition", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    sessionStorage.setItem(SESSION_UNLOCK_STORAGE_KEY, sampleKey);
    act(() => {
      root = createRoot(host);
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });

    await act(async () => buttonByText(host, "忘记口令？重设这把房间锁").click());
    const input = host.querySelector<HTMLInputElement>('input[aria-label="输入重设确认"]');
    if (!input) throw new Error("Missing reset confirmation input");
    await act(async () => setNativeValue(input, "重设"));

    const event = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
    Object.defineProperty(event, "isComposing", { value: true });
    await act(async () => input.dispatchEvent(event));
    await flush();

    expect(hasEncryptedVault()).toBe(true);
    expect(host.textContent).toContain("高危操作：重设这把房间锁？");
  });
  it("bounds a stuck local unlock without starting a competing vault write on retry", async () => {
    vi.useFakeTimers();
    act(() => root.unmount());
    let resolveUnlock!: (key: string) => void;
    const unlock = vi.fn(() => new Promise<string>((resolve) => {
      resolveUnlock = resolve;
    }));
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(unlock).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_999);
    });
    expect(host.textContent).not.toContain("处理口令超时");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(host.textContent).toContain("这台浏览器处理口令超时");
    expect(host.textContent).toContain("已保存的加密内容还在");

    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(unlock).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolveUnlock(sampleKey);
      await vi.advanceTimersByTimeAsync(30);
    });
    expect(onUnlock).toHaveBeenCalledTimes(1);
    expect(onUnlock).toHaveBeenCalledWith(sampleKey);
  });


  it("creates a vault in one derivation pass that the normal unlock path can reopen", async () => {
    const created = await unlockOrCreateInboxKeySinglePass(goodPassword, localStorage);
    expect(created).toMatch(/^0x[0-9a-fA-F]{64}$/);
    expect(hasEncryptedVault(localStorage)).toBe(true);
    await expect(unlockPrivateKey(goodPassword, localStorage)).resolves.toBe(created);
  });

  it("shows plain staged progress while opening the local lock", async () => {
    act(() => root.unmount());
    let finishUnlock!: (key: string) => void;
    const unlock = vi.fn(() => new Promise<string>((resolve) => {
      finishUnlock = resolve;
    }));
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => {
      await Promise.resolve();
    });

    expect(host.textContent).toContain("打开本地锁");
    expect(host.textContent).toContain("同步历史消息");
    expect(host.textContent).not.toContain("加密组件");
    expect(host.textContent).not.toContain("验证本机身份");
    expect(host.querySelector('[aria-current="step"]')?.textContent).toContain("打开本地锁");
    expect(host.querySelector('[role="progressbar"]')?.getAttribute("aria-valuetext")).toContain("正在进行第 1 步，共 4 步");

    await act(async () => {
      finishUnlock(sampleKey);
      await Promise.resolve();
    });
    await waitForUnlockAssertion(() => expect(onUnlock).toHaveBeenCalledTimes(1));
  });

  it("uses the signature lock-screen copy and never uses engineering terms", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    localStorage.setItem("mapr-draft-v1:room-1:0xabcdef", JSON.stringify({ v: 1, iv: "0x12", ct: "0x34" }));
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });

    expect(host.textContent).toContain("输入口令，打开房间锁");
    expect(host.textContent).toContain("忘记口令无法找回，请记在安全的地方");
    expect(host.textContent).toContain("只在这台设备解开");
    expect(host.textContent).toContain("草稿已安全保留");
    expect(host.textContent).not.toContain("0x34");
    expect(host.textContent).not.toMatch(/XMTP|payload|token|hash|worktree|RPC|WebSocket|AES|WASM/i);
  });

  it("hands off the unlocked key even when animation frames never fire", async () => {
    act(() => root.unmount());
    vi.stubGlobal("requestAnimationFrame", () => 1);
    let finishUnlock!: (key: string) => void;
    const unlock = vi.fn(() => new Promise<string>((resolve) => {
      finishUnlock = resolve;
    }));
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => {
      finishUnlock(sampleKey);
      await Promise.resolve();
    });

    await waitForUnlockAssertion(() => expect(onUnlock).toHaveBeenCalledTimes(1));
    expect(onUnlock).toHaveBeenCalledWith(sampleKey);
  });

  it("shows retry and cancel choices within eight seconds of a slow handoff", async () => {
    vi.useFakeTimers();
    act(() => root.unmount());
    const listeners = new Set<(stage: "connecting" | "syncing") => void>();
    let resolveDone!: (outcome: { kind: "cancelled" }) => void;
    const handoff = {
      done: new Promise<{ kind: "cancelled" }>((resolve) => {
        resolveDone = resolve;
      }),
      cancel: vi.fn(() => resolveDone({ kind: "cancelled" })),
      subscribeStage: vi.fn((listener: (stage: "connecting" | "syncing") => void) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      }),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(onUnlock).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("打开本地锁");
    expect(host.textContent).toContain("连接私密房间");
    expect(host.textContent).toContain("同步历史消息");

    await act(async () => {
      listeners.forEach((listener) => listener("syncing"));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(host.querySelector('[aria-current="step"]')?.textContent).toContain("同步历史消息");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(7_999);
    });
    expect(host.textContent).not.toContain("取消并返回锁屏");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(buttonByText(host, "重新尝试")).toBeDefined();
    expect(buttonByText(host, "取消并返回锁屏")).toBeDefined();

    await act(async () => buttonByText(host, "取消并返回锁屏").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(handoff.cancel).toHaveBeenCalledTimes(1);
    expect(inputByLabel(host, "设置口令").disabled).toBe(false);
    expect(host.textContent).not.toContain("同步历史消息");
  });

  it("fixed-seed repeated submissions never start duplicate unlock work", async () => {
    await fc.assert(fc.asyncProperty(fc.integer({ min: 2, max: 8 }), async (clickCount) => {
      act(() => root.render(null));
      localStorage.clear();
      sessionStorage.clear();
      lockXmtpIdentity();
      let finishUnlock!: (key: string) => void;
      const unlock = vi.fn(() => new Promise<string>((resolve) => {
        finishUnlock = resolve;
      }));
      const unlockCallback = vi.fn<(key: string) => void>();
      act(() => {
        root.render(<XmtpUnlock onUnlock={unlockCallback} unlock={unlock} />);
      });
      await act(async () => {
        setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
        setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
      });

      await act(async () => {
        const submit = buttonByText(host, "保存并进入");
        for (let index = 0; index < clickCount; index += 1) submit.click();
        await Promise.resolve();
      });
      expect(unlock).toHaveBeenCalledTimes(1);

      await act(async () => {
        finishUnlock(sampleKey);
        await Promise.resolve();
      });
      await waitForUnlockAssertion(() => expect(unlockCallback).toHaveBeenCalledTimes(1));
      expect(unlock).toHaveBeenCalledTimes(1);
      act(() => root.render(null));
    }), { seed: propertySeed(97), numRuns: 24 });
  });

  it("fixed-seed Escape presses cancel an active unlock once and return to the passphrase form", async () => {
    await fc.assert(fc.asyncProperty(
      fc.constantFrom("connecting" as const, "syncing" as const),
      fc.integer({ min: 1, max: 3 }),
      async (stage, escapeCount) => {
        act(() => root.render(null));
        localStorage.clear();
        sessionStorage.clear();
        lockXmtpIdentity();
        const listeners = new Set<(nextStage: "connecting" | "syncing") => void>();
        const handoff: XmtpUnlockHandoff = {
          done: new Promise(() => {}),
          cancel: vi.fn(),
          subscribeStage: vi.fn((listener: (nextStage: "connecting" | "syncing") => void) => {
            listeners.add(listener);
            return () => listeners.delete(listener);
          }),
        };
        const unlock = vi.fn(async () => sampleKey);
        const unlockCallback = vi.fn(() => handoff);
        act(() => {
          root.render(<XmtpUnlock onUnlock={unlockCallback} unlock={unlock} />);
        });
        await act(async () => {
          setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
          setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
        });
        await act(async () => buttonByText(host, "保存并进入").click());
        await waitForUnlockAssertion(() => expect(unlockCallback).toHaveBeenCalledTimes(1));
        await act(async () => {
          listeners.forEach((listener) => listener(stage));
          await Promise.resolve();
        });
        expect(host.querySelector('[aria-current="step"]')).not.toBeNull();

        for (let index = 0; index < escapeCount; index += 1) {
          await act(async () => {
            document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
            await Promise.resolve();
          });
        }
        expect(handoff.cancel).toHaveBeenCalledTimes(1);
        expect(inputByLabel(host, "设置口令").disabled).toBe(false);
        expect(host.textContent).toContain("已取消。口令仍只留在这台设备");
        expect(host.querySelector('[aria-current="step"]')).toBeNull();
        act(() => root.render(null));
      },
    ), { seed: propertySeed(98), numRuns: 12 });
  });

  it("accepts a reload re-unlock handoff that finishes after ten seconds but inside the session budget", async () => {
    vi.useFakeTimers();
    act(() => root.unmount());
    let resolveDone!: (outcome: { kind: "ready" }) => void;
    const handoff = {
      done: new Promise<{ kind: "ready" }>((resolve) => {
        resolveDone = resolve;
      }),
      cancel: vi.fn(),
      subscribeStage: vi.fn((listener: (stage: "connecting" | "syncing") => void) => {
        listener("connecting");
        return () => {};
      }),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "加密口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "解锁").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(onUnlock).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_500);
    });
    expect(host.textContent).not.toContain("这次连接没有及时完成");
    expect(handoff.cancel).not.toHaveBeenCalled();

    await act(async () => {
      resolveDone({ kind: "ready" });
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(handoff.cancel).not.toHaveBeenCalled();
    expect(inputByLabel(host, "加密口令").disabled).toBe(false);
    expect(host.textContent).not.toContain("重新尝试");
  });

  it("bounds a handoff that never answers and restores the password form", async () => {
    vi.useFakeTimers();
    act(() => root.unmount());
    const handoff = {
      done: new Promise(() => {}),
      cancel: vi.fn(),
      subscribeStage: vi.fn(() => () => {}),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(inputByLabel(host, "设置口令").disabled).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(19_999);
    });
    expect(host.textContent).not.toContain("这次连接没有及时完成");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });

    expect(handoff.cancel).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("这次连接没有及时完成");
    expect(host.textContent).toContain("已加密的草稿还在");
    expect(inputByLabel(host, "设置口令").disabled).toBe(false);
    expect(buttonByText(host, "重新尝试")).toBeDefined();
    expect(buttonByText(host, "取消并返回锁屏")).toBeDefined();
  });

  it("hands the waiting first draft to the encrypted room draft store without plaintext or a Hub request", async () => {
    window.history.pushState({}, "", "/rooms/room-draft-wave39a");
    act(() => root.unmount());
    let resolveDone!: (outcome: { kind: "ready" }) => void;
    const handoff = {
      done: new Promise<{ kind: "ready" }>((resolve) => { resolveDone = resolve; }),
      cancel: vi.fn(),
      subscribeStage: vi.fn((listener: (stage: "connecting" | "syncing") => void) => {
        listener("connecting");
        return () => {};
      }),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => Promise.resolve());

    const draft = "这是我等待时先写好的第一句话";
    const draftBox = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="等待时先写第一句话"]');
    expect(draftBox).not.toBeNull();
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(draftBox, draft);
      draftBox?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => {
      resolveDone({ kind: "ready" });
    });
    const storedKeys = () => {
      const keys: string[] = [];
      for (let index = 0; index < localStorage.length; index += 1) {
        const key = localStorage.key(index);
        if (key?.startsWith("mapr-draft-v1:room-draft-wave39a:")) keys.push(key);
      }
      return keys;
    };
    await waitForUnlockAssertion(() => {
      expect(host.textContent).not.toContain("等待时先写第一句话");
      expect(storedKeys()).toHaveLength(1);
    });

    const keys = storedKeys();
    const stored = localStorage.getItem(keys[0]) ?? "";
    expect(stored).toContain('"v":2');
    expect(stored).not.toContain(draft);
    window.history.pushState({}, "", "/");
  });

  it("keeps waiting draft editable after cancellation and clears it on destructive reset", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    let resolveDone!: (outcome: { kind: "cancelled" }) => void;
    const handoff = {
      done: new Promise<{ kind: "cancelled" }>((resolve) => { resolveDone = resolve; }),
      cancel: vi.fn(() => resolveDone({ kind: "cancelled" })),
      subscribeStage: vi.fn(() => () => {}),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });
    await act(async () => setNativeValue(inputByLabel(host, "加密口令"), goodPassword));
    await act(async () => buttonByText(host, "解锁").click());
    await act(async () => Promise.resolve());
    const draftBox = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="等待时先写第一句话"]');
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(draftBox, "取消后仍要保留");
      draftBox?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => {
      resolveDone({ kind: "cancelled" });
    });
    await waitForUnlockAssertion(() => {
      expect(host.querySelector<HTMLTextAreaElement>('textarea[aria-label="等待时先写第一句话"]')?.value).toBe("取消后仍要保留");
    });

    await act(async () => buttonByText(host, "忘记口令？重设这把房间锁").click());
    await act(async () => setNativeValue(host.querySelector<HTMLInputElement>('input[aria-label="输入重设确认"]')!, "重设"));
    await act(async () => buttonByText(host, "确认重设").click());
    expect(host.querySelector('textarea[aria-label="等待时先写第一句话"]')).toBeNull();
  });


  function renderFailedHandoff(stage: "connecting" | "syncing") {
    act(() => root.unmount());
    const handoff = {
      done: Promise.resolve({ kind: "failed" as const, message: "raw network diagnostic secret" }),
      cancel: vi.fn(),
      subscribeStage: vi.fn((listener: (next: "connecting" | "syncing") => void) => {
        listener(stage);
        return () => {};
      }),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });
    return handoff;
  }

  async function submitNewLock() {
    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
  }

  it("gives connecting and syncing failures distinct plain-language recovery", async () => {
    renderFailedHandoff("connecting");
    await submitNewLock();
    await waitForUnlockAssertion(() => {
      expect(host.textContent).toContain("还没有连上私密房间");
    });
    expect(host.textContent).toContain("检查网络后可以重新尝试连接");
    expect(host.textContent).not.toContain("历史消息还没有同步完");
    expect(buttonByText(host, "重新尝试连接")).toBeDefined();
    expect(buttonByText(host, "复制脱敏诊断信息")).toBeDefined();

    renderFailedHandoff("syncing");
    await submitNewLock();
    await waitForUnlockAssertion(() => {
      expect(host.textContent).toContain("历史消息还没有同步完");
    });
    expect(host.textContent).toContain("已经连上私密房间");
    expect(host.textContent).not.toContain("还没有连上私密房间");
    expect(buttonByText(host, "重新尝试同步")).toBeDefined();
    expect(buttonByText(host, "复制脱敏诊断信息")).toBeDefined();
  });

  it("copies only sanitized stage timings and network state as diagnostics", async () => {
    renderFailedHandoff("connecting");
    await submitNewLock();
    await waitForUnlockAssertion(() => {
      expect(host.textContent).toContain("还没有连上私密房间");
    });

    const writeText = vi.fn(async (_text: string) => {});
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    try {
      await act(async () => buttonByText(host, "复制脱敏诊断信息").click());
      await waitForUnlockAssertion(() => {
        expect(writeText).toHaveBeenCalledTimes(1);
      });
    } finally {
      Reflect.deleteProperty(navigator, "clipboard");
    }

    const copied = writeText.mock.calls[0][0];
    expect(copied).toContain("解锁诊断摘要（已脱敏）");
    expect(copied).toContain("结果：连接私密房间未完成");
    expect(copied).toContain("打开本地锁：");
    expect(copied).toContain("连接私密房间：");
    expect(copied).toContain("网络：");
    expect(copied).not.toContain(goodPassword);
    expect(copied).not.toContain(sampleKey);
    expect(copied).not.toContain("raw network diagnostic secret");
    expect(copied).not.toMatch(/0x[0-9a-fA-F]{64}|[\w.+-]+@[\w.-]+|口令|私钥|邮箱|令牌/);
    expect(host.textContent).toContain("已复制。只含");
  });

  it("keeps vault bytes and encrypted draft ciphertext unchanged across cancel and re-entry", async () => {
    act(() => root.unmount());
    window.history.pushState({}, "", "/rooms/room-cancel-wave64c");
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    const draft = openEncryptedDraft({ roomId: "room-cancel-wave64c", identityAddress: inboxAddress(sampleKey) }, sampleKey);
    draft?.save("取消前已经加密保存的草稿");
    draft?.close();
    const draftEntries = () => {
      const entries: Array<[string, string]> = [];
      for (let index = 0; index < localStorage.length; index += 1) {
        const key = localStorage.key(index);
        if (!key?.startsWith("mapr-draft-v1:room-cancel-wave64c:")) continue;
        entries.push([key, localStorage.getItem(key) ?? ""]);
      }
      return entries.sort(([left], [right]) => left.localeCompare(right));
    };
    const vaultBefore = localStorage.getItem(VAULT_STORAGE_KEY);
    const draftsBefore = draftEntries();
    expect(vaultBefore).toBeTruthy();
    expect(draftsBefore.length).toBeGreaterThan(0);

    vi.useFakeTimers();
    let resolveDone!: (result: { kind: "cancelled" }) => void;
    const handoff = {
      done: new Promise<{ kind: "cancelled" }>((resolve) => {
        resolveDone = resolve;
      }),
      cancel: vi.fn(() => resolveDone({ kind: "cancelled" })),
      subscribeStage: vi.fn((listener: (stage: "connecting" | "syncing") => void) => {
        listener("connecting");
        return () => {};
      }),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });

    await act(async () => setNativeValue(inputByLabel(host, "加密口令"), goodPassword));
    await act(async () => buttonByText(host, "解锁").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(8_000);
    });
    expect(buttonByText(host, "取消并返回锁屏")).toBeDefined();

    await act(async () => buttonByText(host, "取消并返回锁屏").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(localStorage.getItem(VAULT_STORAGE_KEY)).toBe(vaultBefore);
    expect(draftEntries()).toEqual(draftsBefore);

    await act(async () => buttonByText(host, "解锁").click());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(localStorage.getItem(VAULT_STORAGE_KEY)).toBe(vaultBefore);
    expect(draftEntries()).toEqual(draftsBefore);
    expect(draftsBefore.every(([, raw]) => !raw.includes("取消前已经加密保存的草稿"))).toBe(true);
    window.history.pushState({}, "", "/");
  });

  it("reveals the atmosphere as soon as the local lock starts opening", async () => {
    const unlock = vi.fn(() => new Promise<string>(() => {}));
    await act(async () => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
      await import("./ui/AtmosphereWallpaper");
    });

    const wrap = host.querySelector(".unlock-wrap");
    expect(wrap?.getAttribute("data-unlock-revealed")).toBe("false");
    expect(wrap?.querySelector(".pd-atmo")?.hasAttribute("data-atmo-phase")).toBe(false);

    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());

    expect(wrap?.getAttribute("data-unlock-revealed")).toBe("true");
    expect(wrap?.querySelector(".pd-atmo")?.hasAttribute("data-atmo-phase")).toBe(true);
    expect(host.querySelector('[role="progressbar"]')?.getAttribute("aria-valuenow")).toBe("1");
    expect(onUnlock).not.toHaveBeenCalled();
  });

  it("styles the four unlock stages with compact bars and a jade completion state", async () => {
    const unlockCss = await readUnlockCss();
    expect(unlockCss).toMatch(/\.unlock-progress li::before\s*\{[^}]*width:\s*14px;[^}]*height:\s*2px;/u);
    expect(unlockCss).toMatch(/\.unlock-progress__done::before\s*\{[^}]*background:\s*var\(--jade\)/u);
  });

  it("uses an opaque warm paper card instead of a glass shell", async () => {
    const unlockCss = await readUnlockCss();
    const surfacesCss = await readUnlockCss("./ui/surfaces.css");
    const card = host.querySelector<HTMLElement>(".unlock-card");
    expect(card?.tagName).toBe("SECTION");
    expect(card?.classList.contains("unlock-card--paper")).toBe(true);
    expect(card?.classList.contains("pd-paper-lift")).toBe(true);
    expect(card?.classList.contains("lg-glass")).toBe(false);
    expect(card?.getAttribute("aria-labelledby")).toBe("xmtp-unlock-title");
    expect(unlockCss).toContain(".unlock-card.unlock-card--paper");
    expect(unlockCss).not.toContain(".unlock-card.unlock-card--glass");
    expect(surfacesCss).toMatch(/\.pd-paper-lift\s*\{[^}]*border:\s*1px solid var\(--border-2\);[^}]*background:\s*var\(--bg-surface\);[^}]*box-shadow:\s*var\(--sh-lift\);/u);
    expect(surfacesCss).toMatch(/\.pd-paper-lift\s*\{[^}]*backdrop-filter:\s*none;/u);
  });

  it("gives the passphrase fields, reveal control, and submit button 44px targets", async () => {
    const unlockCss = await readUnlockCss();
    const fieldSelector = ".unlock-card .unlock-field .input";
    expect(inputByLabel(host, "设置口令").matches(fieldSelector)).toBe(true);
    expect(inputByLabel(host, "确认口令").matches(fieldSelector)).toBe(true);
    expect(buttonByLabel(host, "显示口令").matches(".unlock-card .unlock-eye")).toBe(true);
    expect(buttonByText(host, "保存并进入").matches(".unlock-card .unlock-submit")).toBe(true);
    expect(unlockCss).toMatch(/\.unlock-card \.unlock-field \.input,\s*\.unlock-card \.unlock-submit\s*\{[^}]*min-height:\s*44px;/u);
    expect(unlockCss).toMatch(/\.unlock-card \.unlock-eye\s*\{[^}]*width:\s*44px;[^}]*height:\s*44px;/u);
  });

  it("cancels an active handoff when the component unmounts", async () => {
    act(() => root.unmount());
    const handoff = {
      done: new Promise(() => {}),
      cancel: vi.fn(),
      subscribeStage: vi.fn(() => () => {}),
    };
    const unlock = vi.fn(async () => sampleKey);
    onUnlock.mockImplementation(() => handoff);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} unlock={unlock} />);
    });
    await act(async () => {
      setNativeValue(inputByLabel(host, "设置口令"), goodPassword);
      setNativeValue(inputByLabel(host, "确认口令"), goodPassword);
    });
    await act(async () => buttonByText(host, "保存并进入").click());
    await act(async () => Promise.resolve());
    expect(onUnlock).toHaveBeenCalledTimes(1);
    act(() => root.unmount());
    expect(handoff.cancel).toHaveBeenCalledTimes(1);
    root = createRoot(host);
  });

  it("shows the passphrase strength indicator only while creating a new lock", async () => {
    expect(host.querySelector(".unlock-strength")).toBeNull();
    await act(async () => setNativeValue(inputByLabel(host, "设置口令"), "short"));
    expect(host.querySelector(".unlock-strength")?.classList.contains("unlock-strength--weak")).toBe(true);
    expect(host.querySelector(".unlock-strength")?.textContent).toContain("长度不足");
    await act(async () => setNativeValue(inputByLabel(host, "设置口令"), "Quiet Morning Tea 2026!"));
    expect(host.querySelector(".unlock-strength")?.classList.contains("unlock-strength--strong")).toBe(true);
    expect(host.querySelector(".unlock-strength")?.textContent).toContain("很强");
  });

  it("hides the strength meter on the returning unlock screen", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });
    await act(async () => setNativeValue(inputByLabel(host, "加密口令"), "short"));
    expect(host.querySelector(".unlock-strength")).toBeNull();
    expect(host.textContent).toContain("只在这台设备解开");
  });

  it("renders the plain-language trust strip without engineering jargon or inline styles", () => {
    const strip = host.querySelector(".unlock-trust-strip");
    expect(strip?.textContent).toContain("本地加密解锁");
    expect(strip?.textContent).toContain("服务器不保存口令");
    expect(host.querySelector("[style]")).toBeNull();
    expect(host.textContent).not.toMatch(/\b(?:XMTP|vault|MCP|CLI)\b|0x[0-9a-fA-F]{4,}/i);
  });

  it("uses pure solid Direction C tokens and zero inline style rules in unlock CSS", async () => {
    const unlockCss = await readUnlockCss();
    expect(unlockCss).toContain("background: var(--bg-surface);");
    expect(unlockCss).toContain("border: 1px solid var(--border-2);");
    expect(unlockCss).not.toContain("linear-gradient(");
    expect(unlockCss).not.toContain("radial-gradient(");
  });

  it("keeps the password reveal button accessible with aria-pressed toggling", async () => {
    const toggle = buttonByLabel(host, "显示口令");
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    await act(async () => toggle.click());
    expect(buttonByLabel(host, "隐藏口令").getAttribute("aria-pressed")).toBe("true");
  });

  it("gives the passphrase strength bar four CSS segments without inline widths", async () => {
    await act(async () => setNativeValue(inputByLabel(host, "设置口令"), "abcdefghij"));
    const segments = host.querySelectorAll(".unlock-strength__bars > span");
    expect(segments).toHaveLength(4);
    expect(host.querySelectorAll(".unlock-strength__bars > span.is-on")).toHaveLength(2);
    expect(host.querySelector(".unlock-strength [style]")).toBeNull();
  });

  it("styles the unlock submit action as a Direction C capsule with 44px floor and focus ring", async () => {
    const unlockCss = await readUnlockCss();
    expect(unlockCss).toContain("border-radius: var(--r-full);");
    expect(unlockCss).toContain(".unlock-card .unlock-submit:focus-visible");
    expect(unlockCss).toContain("min-height: 44px;");
  });

  it("styles the preserved draft cue with calm jade semantic tokens", async () => {
    const unlockCss = await readUnlockCss();
    const matches = [...unlockCss.matchAll(/\.unlock-draft-cue\s*\{([^}]*)\}/gu)];
    const cueBlock = matches.at(-1)?.[1] ?? "";
    expect(cueBlock).toContain("background: var(--jade-bg);");
    expect(cueBlock).toContain("border: 1px solid var(--jade-border);");
    expect(cueBlock).toContain("color: var(--jade);");
  });

  it("disables submit button transitions under prefers-reduced-motion", async () => {
    const unlockCss = await readUnlockCss();
    const reducedIdx = unlockCss.indexOf("@media (prefers-reduced-motion: reduce)");
    expect(reducedIdx).toBeGreaterThanOrEqual(0);
    expect(unlockCss.slice(reducedIdx)).toContain(".unlock-card .unlock-submit");
  });

  it("keeps create-mode title calm and free of engineering jargon", () => {
    expect(host.querySelector("#xmtp-unlock-title")?.textContent).toBe("给你的私密房间上把锁");
    expect(host.querySelector("#unlock-passphrase-help")?.textContent).toContain("只在这台设备上解锁");
    expect(host.textContent).not.toMatch(/\b(?:XMTP|vault|MCP|Webhook|Hub API|scope)\b|0x[0-9a-fA-F]{4,}/i);
  });

  it("marks password inputs with minLength=10 and new-password autocomplete during creation", () => {
    const pw = inputByLabel(host, "设置口令");
    const confirm = inputByLabel(host, "确认口令");
    expect(pw.getAttribute("minlength")).toBe("10");
    expect(pw.getAttribute("autocomplete")).toBe("new-password");
    expect(confirm.getAttribute("minlength")).toBe("10");
    expect(confirm.getAttribute("autocomplete")).toBe("new-password");
  });

  it("keeps returning unlock screen focused on single-step unlock with local-only reassurance", async () => {
    act(() => root.unmount());
    await storeEncryptedKey(sampleKey, goodPassword, localStorage, 1000);
    root = createRoot(host);
    act(() => {
      root.render(<XmtpUnlock onUnlock={onUnlock} />);
    });
    expect(host.querySelector("#xmtp-unlock-title")?.textContent).toBe("输入口令，打开房间锁");
    expect(host.querySelector(".unlock-submit")?.textContent).toBe("解锁");
    expect(host.querySelector(".unlock-local-mark")?.textContent).toContain("只在这台设备解开");
  });

});
