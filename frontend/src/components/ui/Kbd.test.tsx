import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Kbd } from "./Kbd";

it("renders each key as a kbd element and translates mod", () => {
  const rendered = renderToStaticMarkup(<Kbd keys={["mod", "K"]} />);
  expect(rendered).toContain("<kbd");
  expect(rendered).toContain(">K<");
  expect(rendered.includes("⌘") || rendered.includes("Ctrl")).toBe(true);
});
