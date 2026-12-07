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
});
