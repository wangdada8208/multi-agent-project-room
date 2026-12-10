// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { RoutinesPanel } from "./RoutinesPanel";

it("keeps routines hidden when disabled and exposes the enabled presets as native radios", () => {
  expect(renderToStaticMarkup(<RoutinesPanel enabled={false} />)).toBe("");
  const doc = new DOMParser().parseFromString(renderToStaticMarkup(<RoutinesPanel enabled />), "text/html");
  const presets = doc.querySelector('[role="radiogroup"][aria-label="预置模板"]');
  expect(presets?.querySelectorAll('input[type="radio"]')).toHaveLength(4);
  expect(presets?.querySelector<HTMLInputElement>("input:checked")?.value).toBe("morning-brief");
  expect(doc.querySelector("#routines-title")?.textContent).toBe("定时帮忙");
});
