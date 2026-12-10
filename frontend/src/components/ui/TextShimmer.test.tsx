import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { TextShimmer } from "./TextShimmer";

it("returns plain text while inactive", () => {
  const rendered = renderToStaticMarkup(<TextShimmer text="正在整理" active={false} />);
  expect(rendered).toContain("正在整理");
  expect(rendered).not.toContain("pd-shimmer__char");
});

it("splits into staggered character spans while active", () => {
  const rendered = renderToStaticMarkup(<TextShimmer text="整理中" active />);
  expect(rendered).toContain("pd-shimmer__char");
  expect(rendered).toContain("--i:0");
  expect(rendered).toContain("--i:1");
  expect(rendered).toContain("--i:2");
});
