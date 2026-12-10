import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { DockCard } from "./DockCard";

it("renders eyebrow, title, body and actions in caller order", () => {
  const rendered = renderToStaticMarkup(
    <DockCard tone="attention" eyebrow="等你拍板" title="是否发送？" beam actions={<><button type="button">拒绝</button><button type="button">总是允许</button><button type="button">同意</button></>}>
      说明正文
    </DockCard>,
  );
  expect(rendered).toContain("等你拍板");
  expect(rendered).toContain("是否发送？");
  expect(rendered).toContain("说明正文");
  expect(rendered).toContain('data-beam="true"');
  const reject = rendered.indexOf("拒绝");
  const always = rendered.indexOf("总是允许");
  const approve = rendered.indexOf("同意");
  expect(reject).toBeGreaterThan(-1);
  expect(reject).toBeLessThan(always);
  expect(always).toBeLessThan(approve);
});
