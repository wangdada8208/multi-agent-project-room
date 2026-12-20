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
  it("restores focus to the account trigger when closed", async () => {
    render(false);
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="account-trigger"]')!;
    trigger.focus();
    render(true);
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    render(false);

    expect(document.activeElement).toBe(trigger);
  });

  it("shows plain-language confirmation and completes cleanly on success", async () => {
    const revokeOtherSessions = vi.fn(async () => true);
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    const onClose = vi.fn();
    render(true, onClose);
    const confirm = host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")!;
    expect(confirm.textContent).toBe("确认退出其他浏览器");

    await act(async () => {
      confirm.click();
    });
    expect(revokeOtherSessions).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("其他浏览器已退出");
    expect(host.querySelector("[data-signout-other-browsers-done]")?.textContent).toBe("好，知道了");
    act(() => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-done]")?.click();
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("surfaces calm retry guidance when revoking other browsers fails", async () => {
    const revokeOtherSessions = vi.fn(async () => false);
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    render(true);
    await act(async () => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")?.click();
    });
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("当前浏览器仍保持登录");
    expect(host.querySelector("[data-signout-other-browsers-confirm]")?.textContent).toBe("重试");
  });

  it("disables cancel button while revocation is in flight", async () => {
    let resolveRevoke!: (value: boolean) => void;
    const revokeOtherSessions = vi.fn(() => new Promise<boolean>((resolve) => {
      resolveRevoke = resolve;
    }));
    useAuthStore.setState({ userType: "human", token: "token", revokeOtherSessions });
    render(true);
    act(() => {
      host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-confirm]")?.click();
    });
    expect(host.querySelector<HTMLButtonElement>("[data-signout-other-browsers-cancel]")?.disabled).toBe(true);
    expect(host.querySelector(".signout-other-browsers__copy")?.hasAttribute("style")).toBe(false);
    expect(host.querySelector(".signout-other-browsers__copy")?.querySelectorAll("[style]")).toHaveLength(0);
    await act(async () => {
      resolveRevoke(true);
    });
  });
});
