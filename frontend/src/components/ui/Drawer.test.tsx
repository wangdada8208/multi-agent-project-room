// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Drawer } from "./Drawer";

async function waitPaint() {
  await act(async () => {
    await new Promise((resolve) => requestAnimationFrame(() => resolve(undefined)));
  });
}

describe("Drawer focus management", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    vi.unstubAllGlobals();
  });

  it("moves focus into the drawer and restores it to the trigger on close", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    const onClose = vi.fn();

    act(() => root.render(<>
      <button type="button" data-testid="trigger">打开成员</button>
      <Drawer open={false} onClose={onClose} title="成员"><p>内容</p></Drawer>
    </>));
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="trigger"]')!;
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    act(() => root.render(<>
      <button type="button" data-testid="trigger">打开成员</button>
      <Drawer open onClose={onClose} title="成员"><p>内容</p></Drawer>
    </>));
    await waitPaint();

    expect(document.activeElement).toBeInstanceOf(HTMLButtonElement);
    expect((document.activeElement as HTMLElement).getAttribute("aria-label")).toBe("关闭");

    act(() => root.render(<>
      <button type="button" data-testid="trigger">打开成员</button>
      <Drawer open={false} onClose={onClose} title="成员"><p>内容</p></Drawer>
    </>));

    expect(document.activeElement).toBe(trigger);
    act(() => root.unmount());
  });

  it("restores focus when an open drawer is unmounted by its parent", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    const onClose = vi.fn();

    act(() => root.render(<>
      <button type="button" data-testid="trigger">打开房间信息</button>
      <Drawer open={false} onClose={onClose} title="房间信息"><p>内容</p></Drawer>
    </>));
    const trigger = host.querySelector<HTMLButtonElement>('[data-testid="trigger"]')!;
    trigger.focus();
    act(() => root.render(<>
      <button type="button" data-testid="trigger">打开房间信息</button>
      <Drawer open onClose={onClose} title="房间信息"><p>内容</p></Drawer>
    </>));
    await waitPaint();

    act(() => root.render(<>
      <button type="button" data-testid="trigger">打开房间信息</button>
    </>));

    expect(document.activeElement).toBe(trigger);
    act(() => root.unmount());
  });

  it("renders bottom Sheet variant with close button and forwards onClose", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    const onClose = vi.fn();

    act(() => root.render(
      <Drawer open side="bottom" onClose={onClose} title="底部操作">
        <p>底部内容</p>
      </Drawer>,
    ));
    await waitPaint();
    expect(document.body.textContent).toContain("底部操作");
    expect(document.body.textContent).toContain("底部内容");
    const closeBtn = document.querySelector<HTMLButtonElement>("[data-parlor-close]");
    expect(closeBtn).not.toBeNull();
    act(() => closeBtn?.click());
    expect(onClose).toHaveBeenCalledTimes(1);
    act(() => root.unmount());
  });
});
