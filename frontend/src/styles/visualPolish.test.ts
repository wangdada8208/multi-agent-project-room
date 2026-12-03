// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

async function cssSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${path}`);
  return source;
}

function luminance(hex: string): number {
  const channels = [0, 2, 4].map((offset) => parseInt(hex.slice(offset + 1, offset + 3), 16) / 255);
  const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(foreground: string, background: string): number {
  const high = Math.max(luminance(foreground), luminance(background));
  const low = Math.min(luminance(foreground), luminance(background));
  return (high + 0.05) / (low + 0.05);
}

describe("Wave 14C visual polish contracts", () => {
  it("keeps tablet room cards on a readable minimum track and lets titles use two lines", async () => {
    const rooms = await cssSource("../components/rooms/Rooms.css");
    const grid = rooms.match(/\.wb-rooms-grid\s*\{(?<body>[\s\S]*?)\n\}/u)?.groups?.body ?? "";
    expect(grid).toContain("grid-template-columns: repeat(3, minmax(0, 1fr));");
    expect(rooms).toContain("@media (max-width: 1120px)");
    expect(rooms).toContain("grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr));");
    const title = rooms.match(/\.wb-room-card__title\s*\{(?<body>[\s\S]*?)\n\}/u)?.groups?.body ?? "";
    expect(title).toContain("-webkit-line-clamp: 2");
    expect(title).not.toContain("white-space: nowrap");
    const top = rooms.match(/\.wb-room-card__top\s*\{(?<body>[\s\S]*?)\n\}/u)?.groups?.body ?? "";
    expect(top).toContain("flex-wrap: wrap");
  });

  it("defines soft code and scrollbar tokens for both explicit and system dark mode", async () => {
    const tokens = await cssSource("./tokens.css");
    for (const name of ["--code-bg", "--code-border", "--code-header-bg", "--scroll-thumb", "--scroll-thumb-hover"]) {
      expect(tokens.match(new RegExp(`${name}\\s*:`, "gu"))?.length ?? 0).toBeGreaterThanOrEqual(3);
    }
  });

  it("keeps dark helper text at WCAG AA on every dark surface including pressed areas", async () => {
    const tokens = await cssSource("./tokens.css");
    const text3 = Array.from(tokens.matchAll(/--text-3:\s*(#[0-9a-f]{6})/giu), (match) => match[1]);
    expect(text3.length).toBeGreaterThanOrEqual(2);
    for (const darkText of text3.slice(1)) {
      for (const background of ["#0f0f0e", "#171716", "#1d1d1b", "#1f1f1d", "#2a2a27"]) {
        expect(contrast(darkText, background)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("uses soft tokenized native scrollbars and completes reduced-motion degradation", async () => {
    const base = await cssSource("./base.css");
    expect(base).toContain("scrollbar-color: var(--scroll-thumb) transparent");
    expect(base).toContain("animation-iteration-count: 1 !important");
    expect(base).toContain("scroll-behavior: auto !important");
  });
});

describe("Wave 30B focus and calm interaction contracts", () => {
  it("keeps focus rings monochrome and crisp in explicit light, explicit dark, and system dark themes", async () => {
    const tokens = await cssSource("./tokens.css");
    expect(tokens).toContain("--focus-ring: 0 0 0 2px var(--bg-surface), 0 0 0 4px rgba(17, 17, 19, 0.56);");
    expect(tokens.match(/rgba\(237, 237, 239, 0\.62\)/gu)?.length).toBeGreaterThanOrEqual(2);
    expect(tokens).toContain("--focus-field:");
    expect(tokens).toContain("--selection:");
    expect(tokens).not.toContain("outline-color: highlight");
  });

  it("keeps approval rows calm, compact on desktop, touch-sized on mobile, and free of long-name overflow", async () => {
    const approvals = await cssSource("../pages/ApprovalsPage.css");
    expect(approvals).toContain(".approval-item:hover");
    expect(approvals).toContain("min-height: 40px;");
    expect(approvals).toContain("min-height: 44px;");
    expect(approvals).toContain("text-overflow: ellipsis;");
    expect(approvals).toContain("max-width: 18ch;");
  });

  it("keeps checklist controls responsive without motion for reduced-motion users", async () => {
    const checklist = await cssSource("../components/room/RoomChecklistCard.css");
    expect(checklist).toContain(".wb-checklist-card__primary:hover:not(:disabled)");
    expect(checklist).toContain("border-color: var(--accent-hover);");
    expect(checklist).toContain("@media (prefers-reduced-motion: reduce)");
    expect(checklist).toContain("transition: none;");
  });
});
