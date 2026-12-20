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

it("defaults to neutral tone with beam disabled when optional props are omitted", () => {
  const rendered = renderToStaticMarkup(<DockCard title="房间状态" />);
  expect(rendered).toContain("pd-dock--neutral");
  expect(rendered).toContain('data-beam="false"');
  expect(rendered).toContain("房间状态");
});

it("omits body and footer wrappers when children and actions are absent", () => {
  const rendered = renderToStaticMarkup(<DockCard title="极简卡片" eyebrow="提示" />);
  expect(rendered).not.toContain("pd-dock__body");
  expect(rendered).not.toContain("pd-dock__foot");
});

it("renders custom className and icon slot with aria-hidden protection", () => {
  const rendered = renderToStaticMarkup(
    <DockCard title="标题" className="custom-dock" icon={<span>!</span>}>正文</DockCard>,
  );
  expect(rendered).toContain("custom-dock");
  expect(rendered).toContain('class="pd-dock__icon" aria-hidden="true"');
});
