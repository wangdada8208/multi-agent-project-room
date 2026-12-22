// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

async function readCss(relativeFromSrc: string): Promise<string> {
  const fs = await import(["node", "fs"].join(":"));
  const path = await import(["node", "path"].join(":"));
  return fs.readFileSync(path.resolve("src", relativeFromSrc), "utf8");
}

describe("Overlay and drawer motion contracts", () => {
  it("standardizes Base UI popover, tooltip, collapsible, and tab transitions in base.css", async () => {
    const css = await readCss("components/ui/base/base.css");
    expect(css).not.toMatch(/@keyframes\s+pd-pop-in/u);
    expect(css).not.toMatch(/@keyframes\s+pd-collapsible-in/u);
    expect(css).toContain("transform-origin: var(--transform-origin)");
    expect(css).toMatch(/\.pd-popover-popup[^}]*250ms/su);
    expect(css).toMatch(/\.pd-popover-popup\[data-starting-style\][^}]*scale\(0\.97\)/su);
    expect(css).toMatch(/\.pd-popover-popup\[data-ending-style\][^}]*scale\(0\.99\)[^}]*transition-duration:\s*150ms/su);
    expect(css).toMatch(/\.pd-tooltip-popup[^}]*150ms/su);
    expect(css).toMatch(/\.pd-tooltip-popup\[data-ending-style\][^}]*transition:\s*none/su);
    expect(css).toMatch(/\.pd-collapsible__panel[^}]*height:\s*var\(--collapsible-panel-height\)/su);
    expect(css).toMatch(/\.pd-collapsible__panel\[data-starting-style\],\s*\.pd-collapsible__panel\[data-ending-style\][^}]*height:\s*0/su);
    expect(css).toMatch(/\.pd-tabs__indicator[^}]*--active-tab-width[^}]*--active-tab-left[^}]*250ms/su);
    expect(css).toMatch(/@media\s*\(prefers-reduced-motion:\s*reduce\)/u);
  });

  it("uses asymmetric 400ms/350ms drawer timing, reduced-motion guard, and valid hitarea selector in vaul-structure.css", async () => {
    const css = await readCss("components/ui/vaul-structure.css");
    expect(css).not.toContain("[data-vaul-handle-hitarea]: {");
    expect(css).toContain("[data-vaul-handle-hitarea] {");
    expect(css).not.toMatch(/\b0\.5s\b/u);
    expect(css).toMatch(/\[data-vaul-drawer\][^}]*0\.4s/su);
    expect(css).toMatch(/\[data-vaul-drawer\]\[data-state='closed'\][^}]*0\.35s/su);
    expect(css).toMatch(/\[data-vaul-overlay\]\[data-state='closed'\][^}]*0\.35s/su);
    expect(css).toMatch(/@media\s*\(prefers-reduced-motion:\s*reduce\)/u);
  });

  it("aligns RoomMembersDrawer timing to 400ms/350ms without duplicate keyframes or decorative handle", async () => {
    const css = await readCss("components/room/RoomMembersDrawer.css");
    const inKeyframes = css.match(/@keyframes\s+wb-members-drawer-in\b/gu) ?? [];
    expect(inKeyframes).toHaveLength(1);
    expect(css).toMatch(/@keyframes\s+wb-members-drawer-out\b/u);
    expect(css).toContain("400ms var(--ease-sheet)");
    expect(css).toContain("350ms var(--ease-sheet)");
    expect(css).not.toContain(".wb-members-drawer::before");
    expect(css).toMatch(/@media\s*\(prefers-reduced-motion:\s*reduce\)/u);
  });

  it("removes dead drawer keyframes and matching animation: none overrides", async () => {
    const drawerCss = await readCss("components/ui/Drawer.css");
    const glisseCss = await readCss("components/ui/glisse-compat.css");
    const peekCss = await readCss("components/PeekDrawer.css");
    expect(drawerCss).not.toMatch(/@keyframes\s+ui-drawer-(right|bottom)-in/u);
    expect(glisseCss).not.toContain(".ui-glisse-drawer.ui-drawer--right[open]");
    expect(peekCss).not.toContain(".wb-peek-drawer.ui-drawer--right[open]");
  });

  it("keeps CommandPalette item highlight instant without background or shadow transitions", async () => {
    const css = await readCss("components/layout/CommandPalette.css");
    const itemRule = css.match(/\.command-palette__item\s*\{[^}]*\}/su)?.[0] ?? "";
    expect(itemRule).not.toContain("background-color");
    expect(itemRule).not.toContain("box-shadow");
  });
});
