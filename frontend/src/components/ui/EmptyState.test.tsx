import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { EmptyState } from "./EmptyState";

it.each(["room", "assistants", "search"] as const)("renders the %s scene with title, description and action", (scene) => {
  const rendered = renderToStaticMarkup(
    <EmptyState scene={scene} title="暂无内容" description="说明文字" action={<button type="button">新建房间</button>} />,
  );
  expect(rendered).toContain(`data-scene="${scene}"`);
  expect(rendered).toContain("暂无内容");
  expect(rendered).toContain("说明文字");
  expect(rendered).toContain("新建房间");
  expect(rendered).toContain('aria-hidden="true"');
});

it("omits optional description and action containers when not provided", () => {
  const rendered = renderToStaticMarkup(<EmptyState scene="room" title="空房间" />);
  expect(rendered).toContain("空房间");
  expect(rendered).not.toContain("pd-empty__description");
  expect(rendered).not.toContain("pd-empty__action");
});

it("applies custom className cleanly while preserving data-scene", () => {
  const rendered = renderToStaticMarkup(
    <EmptyState scene="search" title="未找到" className="custom-empty" />,
  );
  expect(rendered).toContain('class="pd-empty custom-empty"');
  expect(rendered).toContain('data-scene="search"');
});
