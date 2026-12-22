import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { IconSwap } from "./IconSwap";

async function readCss(relativePath: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(relativePath, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read ${relativePath}`);
  return source;
}

describe("IconSwap and shell micro-interaction contracts", () => {
  it("renders both icons in a shared slot and toggles data-swapped", () => {
    const initial = renderToStaticMarkup(
      <IconSwap swapped={false} first={<span data-icon="first" />} second={<span data-icon="second" />} />,
    );
    expect(initial).toContain('class="ui-icon-swap"');
    expect(initial).toContain('data-swapped="false"');
    expect(initial).toContain('data-icon="first"');
    expect(initial).toContain('data-icon="second"');

    const toggled = renderToStaticMarkup(
      <IconSwap swapped={true} first={<span data-icon="first" />} second={<span data-icon="second" />} />,
    );
    expect(toggled).toContain('data-swapped="true"');
  });

  it("defines View Transition cross-fade, transition-suppression guard, and reduced-motion override in base.css", async () => {
    const baseCss = await readCss("../../styles/base.css");
    expect(baseCss).toContain("::view-transition-old(root)");
    expect(baseCss).toContain("::view-transition-new(root)");
    expect(baseCss).toContain("var(--motion-duration-fast, var(--dur-2, 180ms))");
    expect(baseCss).toContain("[data-theme-switching]");
    expect(baseCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*::view-transition-old\(root\)[\s\S]*animation:\s*none !important/u);
  });

  it("defines desktop-gated avatar stack spread/lift in AvatarStack.css and icon swap cross-fade in IconSwap.css with reduced-motion guards", async () => {
    const avatarStackCss = await readCss("./AvatarStack.css");
    const iconSwapCss = await readCss("./IconSwap.css");
    expect(avatarStackCss).toMatch(/@media \(hover: hover\) and \(pointer: fine\)[\s\S]*\.ui-avatar-stack:hover > \* \+ \* \{ margin-inline-start: 2px; \}/u);
    expect(avatarStackCss).toContain(".ui-avatar-stack > *:hover { z-index: 2; transform: translateY(-2px) scale(1.06); }");
    expect(iconSwapCss).toContain(".ui-icon-swap__item");
    expect(iconSwapCss).toContain("filter: blur(var(--blur-small, 2px))");
    expect(iconSwapCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.ui-icon-swap__item \{ transition: none; filter: none; \}/u);
  });

  it("defines pure-CSS pop animations for nav badges, status pills, and summary chips in AppShell.css", async () => {
    const appShellCss = await readCss("../layout/AppShell.css");
    expect(appShellCss).toContain("@keyframes app-badge-pop");
    expect(appShellCss).toContain("@keyframes app-pill-pop");
    expect(appShellCss).toMatch(/\.app-nav-badge\s*\{[^}]*animation:\s*app-badge-pop/u);
    expect(appShellCss).toMatch(/\.app-rail__status-pill\s*\{[^}]*animation:\s*app-pill-pop/u);
    expect(appShellCss).toMatch(/\.app-rail__summary-chip\s*\{[^}]*animation:\s*app-pill-pop/u);
    expect(appShellCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.app-nav-badge,[\s\S]*animation:\s*none;/u);
  });
});
