import { describe, expect, it } from "vitest";
import { EASE_BACK, EASE_DRAWER, EASE_LAYER, EASE_MORPH, EASE_POP, EASE_SLIDE } from "../components/motion/curves";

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

describe("Wave 140A design tokens", () => {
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

  it("keeps text-3 readable over every atmosphere composite at peak opacity", async () => {
    const tokens = await readSource("./tokens.css");
    const text3 = allMatches(tokens, /--text-3:\s*(#[0-9a-f]{6})/giu).map(hexToRgb);
    const windows = allMatches(tokens, /--bg-window:\s*(#[0-9a-f]{6})/giu).map(hexToRgb);
    const peaks = allMatches(tokens, /--atmo-peak:\s*([0-9.]+)/gu).map(Number);
    expect(peaks[0]).toBeLessThanOrEqual(0.3);
    expect(peaks[1]).toBeLessThanOrEqual(0.28);
    for (const theme of [0, 1]) {
      const atmo = [1, 2, 3, 4].map((slot) => {
        const values = allMatches(tokens, new RegExp(`--atmo-${slot}:\\s*(#[0-9a-f]{6})`, "giu"));
        return hexToRgb(values[theme]);
      });
      const peak = peaks[theme];
      const windowRgb = windows[theme];
      for (const color of atmo) {
        const composite = color.map((channel, index) => Math.round(channel * peak + windowRgb[index] * (1 - peak))) as [number, number, number];
        expect(contrastRgb(text3[theme], composite)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("matches motion curves to the token easing literals", async () => {
    const tokens = await readSource("./tokens.css");
    const tokenCurve = (name: string): number[] => {
      const match = new RegExp(`${name}:\\s*cubic-bezier\\(([^)]+)\\)`, "u").exec(tokens);
      if (!match) throw new Error(`missing ${name}`);
      return match[1].split(",").map((part) => Number(part.trim()));
    };
    expect([...EASE_LAYER]).toEqual(tokenCurve("--ease-layer"));
    expect([...EASE_SLIDE]).toEqual(tokenCurve("--ease-slide"));
    expect([...EASE_POP]).toEqual(tokenCurve("--ease-pop"));
    expect([...EASE_BACK]).toEqual(tokenCurve("--ease-back"));
    expect([...EASE_MORPH]).toEqual(tokenCurve("--ease-morph"));
    expect([...EASE_DRAWER]).toEqual(tokenCurve("--ease-sheet"));
  });
});
