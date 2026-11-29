// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ActivityPanel } from "./ActivityPanel";

describe("ActivityPanel plain-language defaults", () => {
  it("does not expose protocol, hub, raw status, or kind jargon in the default filter copy", () => {
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(<ActivityPanel roomId="room-1" />);
    const text = host.textContent ?? "";

    expect(text).toContain("平台任务/审批");
    expect(text).toContain("加密聊天");
    expect(text).toContain("待审批");
    expect(text).toContain("状态不明");
    expect(text).not.toMatch(/XMTP|Hub|pending|\bok\b|denied|failed|expired|uncertain|按类型 kind/);
  });
});
