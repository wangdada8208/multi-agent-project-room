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
