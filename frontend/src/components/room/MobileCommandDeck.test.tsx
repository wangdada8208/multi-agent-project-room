import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { MobileCommandDeck } from "./MobileCommandDeck";

it("renders one thumb-sized contextual action with plain language", () => {
  const html = renderToStaticMarkup(<MobileCommandDeck action={{ kind: "decide", label: "拍板审批", hint: "1 件加入申请等你处理", onPress: vi.fn() }} />);

  expect(html).toContain("wb-mobile-command-deck");
  expect(html).toContain("拍板审批");
  expect(html).toContain("1 件加入申请等你处理");
  expect(html).toContain("aria-label=\"拍板审批，1 件加入申请等你处理\"");
});

it("renders nothing when there is no contextual action", () => {
  expect(renderToStaticMarkup(<MobileCommandDeck action={null} />)).toBe("");
});
