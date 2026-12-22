// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../../stores/authStore";
import { SignOutOtherBrowsersDialog } from "./SignOutOtherBrowsersDialog";

let host: HTMLDivElement;
let root: Root;

function render(open: boolean, onClose = vi.fn()) {
  act(() => root.render(<>
    <button type="button" data-testid="account-trigger">账号</button>
    <SignOutOtherBrowsersDialog open={open} onClose={onClose} />
  </>));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  useAuthStore.setState({ userType: "human", token: "token" });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  useAuthStore.setState({ userType: "human", token: null });
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("SignOutOtherBrowsersDialog", () => {
  it("moves focus into the dialog deterministically and restores it to the account trigger when closed", () => {
    render(false);
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="account-trigger"]')!;
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    render(true);
    const cancel = host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-cancel]");
    expect(document.activeElement).toBe(cancel);

    render(false);
    expect(document.activeElement).toBe(trigger);
  });

  it("shows plain-language confirmation, focuses done button on success, and restores focus on close", async () => {
    const revokeOtherSessions = vi.fn(async () => true);
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    const onClose = vi.fn();
    render(false, onClose);
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="account-trigger"]')!;
    trigger.focus();

    render(true, onClose);
    const confirm = host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")!;
    expect(confirm.textContent).toBe("确认退出其他浏览器");

    await act(async () => {
      confirm.click();
    });
    expect(revokeOtherSessions).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("其他浏览器已退出");
    const done = host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-done]");
    expect(done?.textContent).toBe("好，知道了");
    expect(document.activeElement).toBe(done);
    expect(host.querySelector('[role="status"]')?.textContent).toContain("当前浏览器仍保持登录");

    act(() => {
      done?.click();
    });
    expect(onClose).toHaveBeenCalledTimes(1);
    render(false, onClose);
    expect(document.activeElement).toBe(trigger);
  });

  it("surfaces calm retry guidance, focuses retry button on failure, and restores focus after closing", async () => {
    const revokeOtherSessions = vi.fn(async () => false);
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    render(false);
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="account-trigger"]')!;
    trigger.focus();

    render(true);
    await act(async () => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")?.click();
    });
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("当前浏览器仍保持登录");
    const retry = host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]");
    expect(retry?.textContent).toBe("重试");
    expect(document.activeElement).toBe(retry);

    render(false);
    expect(document.activeElement).toBe(trigger);
  });

  it("allows retrying after a failure and succeeds cleanly on the second attempt", async () => {
    const revokeOtherSessions = vi.fn()
      .mockResolvedValueOnce(false)
      .mockResolvedValueOnce(true);
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    render(true);

    await act(async () => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")?.click();
    });
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("其他浏览器可能还在登录");

    await act(async () => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")?.click();
    });
    expect(revokeOtherSessions).toHaveBeenCalledTimes(2);
    expect(host.querySelector('[role="status"]')?.textContent).toContain("已经失效");
    expect(document.activeElement).toBe(host.querySelector("[data-signout-other-browsers-done]"));
  });

  it("disables cancel button and ignores duplicate clicks while revocation is in flight", async () => {
    let resolveRevoke!: (value: boolean) => void;
    const revokeOtherSessions = vi.fn(() => new Promise<boolean>((resolve) => {
      resolveRevoke = resolve;
    }));
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    render(true);
    const confirm = host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")!;
    act(() => {
      confirm.click();
      confirm.click();
    });
    expect(revokeOtherSessions).toHaveBeenCalledTimes(1);
    expect(host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-cancel]")?.disabled).toBe(true);
    expect(host.querySelector(".signout-other-browsers__copy")?.hasAttribute("style")).toBe(false);
    expect(host.querySelector(".signout-other-browsers__copy")?.querySelectorAll("[style]")).toHaveLength(0);
    await act(async () => {
      resolveRevoke(true);
    });
    expect(document.activeElement).toBe(host.querySelector("[data-signout-other-browsers-done]"));
  });

  it("resets back to the confirmation step when reopened after success", async () => {
    const revokeOtherSessions = vi.fn(async () => true);
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    render(true);
    await act(async () => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")?.click();
    });
    expect(host.querySelector("[data-signout-other-browsers-done]")).not.toBeNull();

    render(false);
    render(true);
    expect(host.querySelector("[data-signout-other-browsers-confirm]")?.textContent).toBe("确认退出其他浏览器");
    expect(document.activeElement).toBe(host.querySelector("[data-signout-other-browsers-cancel]"));
  });

  it("restores focus to trigger if unmounted while open", () => {
    render(false);
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="account-trigger"]')!;
    const outsideTrigger = document.createElement("button");
    outsideTrigger.textContent = "外部触发";
    document.body.append(outsideTrigger);
    try {
      outsideTrigger.focus();
      render(true);
      expect(document.activeElement).toBe(host.querySelector("[data-signout-other-browsers-cancel]"));
      act(() => root.render(<button type="button" data-testid="account-trigger">账号</button>));
      expect(document.activeElement).toBe(outsideTrigger);
      void trigger;
    } finally {
      outsideTrigger.remove();
    }
  });

  it("links dialog description via aria-describedby to the visible copy paragraph", () => {
    render(true);
    const dialog = host.querySelector<HTMLDialogElement>("dialog.signout-other-browsers");
    const describedBy = dialog?.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    const copyParagraph = describedBy ? document.getElementById(describedBy) : null;
    expect(copyParagraph?.textContent).toContain("让其他电脑或手机上的登录立刻失效");
  });

  it("handles repeated rapid open/close cycles without losing trigger focus", () => {
    render(false);
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="account-trigger"]')!;
    trigger.focus();
    for (let cycle = 0; cycle < 8; cycle += 1) {
      render(true);
      expect(document.activeElement).toBe(host.querySelector("[data-signout-other-browsers-cancel]"));
      render(false);
      expect(document.activeElement).toBe(trigger);
    }
  });
});
