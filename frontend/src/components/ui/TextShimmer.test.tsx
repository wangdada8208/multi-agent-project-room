import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { TextShimmer } from "./TextShimmer";

it("returns plain text while inactive", () => {
  const rendered = renderToStaticMarkup(<TextShimmer text="正在整理" active={false} />);
  expect(rendered).toContain("正在整理");
  expect(rendered).toContain("pd-shimmer--idle");
  expect(rendered).not.toContain("t-shimmer");
  expect(rendered).not.toContain("pd-shimmer__char");
});

it("renders a single shimmer span without per-character nodes while active", () => {
  const rendered = renderToStaticMarkup(<TextShimmer text="整理中" active />);
  expect(rendered).toContain("t-shimmer");
  expect(rendered).toContain("整理中");
  expect(rendered).not.toContain("pd-shimmer__char");
  expect(rendered.match(/<span\b/g)).toHaveLength(1);
});
