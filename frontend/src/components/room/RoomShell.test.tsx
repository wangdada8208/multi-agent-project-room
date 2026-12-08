// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { RoomShell } from "./RoomShell";

vi.mock("../layout/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => children }));

it("places the assistant status strip between the stream and composer", () => {
  const html = renderToStaticMarkup(<RoomShell roomId="room" pendingCount={0} header={<div>头部</div>}
    messages={<div>消息流</div>} status={<div>助手状态</div>} composer={<div>输入区</div>} />);

  expect(html.indexOf("消息流")).toBeLessThan(html.indexOf("助手状态"));
  expect(html.indexOf("助手状态")).toBeLessThan(html.indexOf("输入区"));
});


it("moves focus into the mobile checklist drawer when it opens", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const showModal = vi.fn(function showModalMock(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  });
  const close = vi.fn(function closeMock(this: HTMLDialogElement) {
    this.removeAttribute("open");
  });
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", { configurable: true, value: showModal });
  Object.defineProperty(HTMLDialogElement.prototype, "close", { configurable: true, value: close });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);

  try {
    act(() => root.render(<RoomShell roomId="room" pendingCount={0} header={<div>头部</div>} messages={<div>消息流</div>}
      checklist={{ id: "checklist", open: true, drawer: true, close: vi.fn(), content: <button type="button" aria-label="关闭清单">关闭清单</button> }} />));
    await act(async () => new Promise((resolve) => window.requestAnimationFrame(() => resolve())));
    expect(document.activeElement).toBe(host.querySelector('[aria-label="关闭清单"]'));
  } finally {
    act(() => root.unmount());
    host.remove();
    delete (HTMLDialogElement.prototype as Partial<HTMLDialogElement>).showModal;
    delete (HTMLDialogElement.prototype as Partial<HTMLDialogElement>).close;
    vi.unstubAllGlobals();
  }
});
