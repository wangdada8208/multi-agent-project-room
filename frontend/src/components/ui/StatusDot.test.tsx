import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { StatusDot, StatusHalo } from "./StatusDot";

it("marks the dot aria-hidden with its kind class", () => {
  const rendered = renderToStaticMarkup(<StatusDot kind="working" />);
  expect(rendered).toContain('aria-hidden="true"');
  expect(rendered).toContain("pd-status-dot--working");
});

it("wraps children in a halo carrying the kind", () => {
  const rendered = renderToStaticMarkup(<StatusHalo kind="attention"><span>助手</span></StatusHalo>);
  expect(rendered).toContain("pd-status-halo");
  expect(rendered).toContain('data-kind="attention"');
  expect(rendered).toContain("助手");
});
