import { describe, expect, it } from "vitest";
import {
  DURATION_FAST_S,
  DURATION_MEDIUM_S,
  DURATION_QUICK_S,
  DURATION_SLOW_S,
  DURATION_VERY_SLOW_S,
  EASE_BOUNCE,
  EASE_BOUNCE_STRONG,
  EASE_PANEL,
  EASE_SMOOTH_OUT,
} from "../components/motion/curves";

async function readSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read ${path}`);
  return source;
}

function allMatches(source: string, pattern: RegExp): string[] {
  return Array.from(source.matchAll(pattern), (match) => match[1]);
}

function hexToRgb(hex: string): [number, number, number] {
  return [1, 3, 5].map((offset) => parseInt(hex.slice(offset, offset + 2), 16)) as [number, number, number];
}

function luminanceRgb(rgb: [number, number, number]): number {
  const channels = rgb.map((value) => value / 255);
  const linear = channels.map((channel) => (channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4));
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrastRgb(a: [number, number, number], b: [number, number, number]): number {
  const high = Math.max(luminanceRgb(a), luminanceRgb(b));
  const low = Math.min(luminanceRgb(a), luminanceRgb(b));
  return (high + 0.05) / (low + 0.05);
}

describe("Wave 162C design tokens", () => {
  it("keeps the two dark blocks declaration-identical", async () => {
    const tokens = await readSource("./tokens.css");
    const darkStart = tokens.indexOf('[data-theme="dark"] {');
    const mediaStart = tokens.indexOf("@media (prefers-color-scheme: dark) {");
    expect(darkStart).toBeGreaterThanOrEqual(0);
    expect(mediaStart).toBeGreaterThan(darkStart);
    const darkEnd = tokens.indexOf("\n}", darkStart);
    const manual = tokens.slice(darkStart, darkEnd);
    const mediaInnerStart = tokens.indexOf(":root:not([data-theme]) {", mediaStart);
    const mediaInnerEnd = tokens.indexOf("\n  }", mediaInnerStart);
    const system = tokens.slice(mediaInnerStart, mediaInnerEnd);
    const strip = (value: string) => value.slice(value.indexOf("{") + 1).replace(/\s+/gu, "");
    expect(strip(system)).toBe(strip(manual));
  });

  it("declares text-3 and bg-canvas as exactly three six-digit hex values each", async () => {
    const tokens = await readSource("./tokens.css");
    expect(allMatches(tokens, /--text-3:\s*(#[0-9a-f]{6})/giu)).toHaveLength(3);
    expect(allMatches(tokens, /--bg-canvas:\s*(#[0-9a-f]{6})/giu)).toHaveLength(3);
  });

  it("keeps text-3 at WCAG AA on the stage, sidebar and card surfaces in both themes", async () => {
    const tokens = await readSource("./tokens.css");
    const text3 = allMatches(tokens, /--text-3:\s*(#[0-9a-f]{6})/giu).map(hexToRgb);
    for (const name of ["--bg-window", "--bg-side", "--bg-surface"]) {
      const surfaces = allMatches(tokens, new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, "giu")).map(hexToRgb);
      expect(surfaces).toHaveLength(3);
      for (const theme of [0, 1]) expect(contrastRgb(text3[theme], surfaces[theme])).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("paints flat surfaces: no gradients and no atmosphere palette", async () => {
    const tokens = await readSource("./tokens.css");
    expect(tokens).not.toMatch(/gradient\(/u);
    expect(tokens).not.toMatch(/--atmo-/u);
    expect(allMatches(tokens, /--bg-canvas:\s*(#[0-9a-f]{6})/giu)[0]).toBe("#faf9f6");
  });

  it("matches motion curves and durations to the token definitions", async () => {
    const tokens = await readSource("./tokens.css");
    const tokenCurve = (name: string): number[] => {
      const match = new RegExp(`${name}:\\s*cubic-bezier\\(([^)]+)\\)`, "u").exec(tokens);
      if (!match) throw new Error(`missing ${name}`);
      return match[1].split(",").map((part) => Number(part.trim()));
    };
    const tokenDurationSeconds = (name: string): number => {
      const match = new RegExp(`${name}:\\s*(\\d+(?:\\.\\d+)?)ms`, "u").exec(tokens);
      if (!match) throw new Error(`missing ${name}`);
      return Number(match[1]) / 1000;
    };

    expect([...EASE_SMOOTH_OUT]).toEqual(tokenCurve("--ease-smooth-out"));
    expect([...EASE_PANEL]).toEqual(tokenCurve("--motion-panel-ease"));
    expect([...EASE_BOUNCE]).toEqual(tokenCurve("--ease-bounce"));
    expect([...EASE_BOUNCE_STRONG]).toEqual(tokenCurve("--ease-bounce-strong"));

    expect(DURATION_QUICK_S).toBe(tokenDurationSeconds("--duration-quick"));
    expect(DURATION_FAST_S).toBe(tokenDurationSeconds("--duration-fast"));
    expect(DURATION_MEDIUM_S).toBe(tokenDurationSeconds("--duration-medium"));
    expect(DURATION_SLOW_S).toBe(tokenDurationSeconds("--duration-slow"));
    expect(DURATION_VERY_SLOW_S).toBe(tokenDurationSeconds("--duration-very-slow"));

    for (const removed of ["--dur-4:", "--ease-back:", "--ease-layer:", "--ease-slide:"]) {
      expect(tokens).not.toContain(removed);
    }
    expect(tokens).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("defines a complete semantic z-index scale with drawer between popover and toast", async () => {
    const tokens = await readSource("./tokens.css");
    const zValue = (name: string): number => {
      const match = new RegExp(`${name}:\\s*(\\d+)`, "u").exec(tokens);
      if (!match) throw new Error(`missing ${name}`);
      return Number(match[1]);
    };

    expect(zValue("--z-sticky")).toBeLessThan(zValue("--z-header"));
    expect(zValue("--z-header")).toBeLessThan(zValue("--z-popover"));
    expect(zValue("--z-popover")).toBeLessThan(zValue("--z-drawer"));
    expect(zValue("--z-drawer")).toBeLessThan(zValue("--z-toast"));
  });
});
