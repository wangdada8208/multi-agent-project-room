// @vitest-environment jsdom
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
