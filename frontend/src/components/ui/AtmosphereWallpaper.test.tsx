// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AtmosphereWallpaper } from "./AtmosphereWallpaper";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

function stubMotion(reduced: boolean): void {
  vi.stubGlobal("matchMedia", vi.fn((query: string) => ({
    matches: reduced && query.includes("prefers-reduced-motion"),
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: () => false,
  })));
  Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
}

function mount(element: React.ReactElement): Root {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root?.render(element));
  return root;
}

function ellipses(): SVGElement[] {
  return Array.from(host?.querySelectorAll<SVGElement>("ellipse") ?? []);
}

function cxList(): string[] {
  return ellipses().map((el) => el.style.getPropertyValue("cx") || (el.style as unknown as { cx?: string }).cx || "");
}

describe("AtmosphereWallpaper", () => {
  beforeEach(() => { stubMotion(false); });
  afterEach(() => {
    if (root) act(() => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.useRealTimers();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("renders four blobs on an aria-hidden, pointer-transparent layer", () => {
    mount(<AtmosphereWallpaper seed="room-1" />);
    const layer = host?.querySelector(".pd-atmo");
    expect(layer?.getAttribute("aria-hidden")).toBe("true");
    expect(ellipses()).toHaveLength(4);
    expect(host?.querySelector("g")?.getAttribute("filter")).toContain("pd-atmo-soften-");
  });

  it("renders only grain while dormant", () => {
    mount(<AtmosphereWallpaper dormant seed="room-1" />);
    expect(ellipses()).toHaveLength(0);
    expect(host?.querySelector("rect.pd-atmo__grain")).not.toBeNull();
  });

  it("advances at least one blob when pulse changes", () => {
    const instance = mount(<AtmosphereWallpaper seed="room-1" pulse="m1" />);
    const before = cxList();
    act(() => instance.render(<AtmosphereWallpaper seed="room-1" pulse="m2" />));
    const after = cxList();
    expect(after.some((value, index) => value !== before[index])).toBe(true);
  });

  it("keeps the component source free of hex literals", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const source: unknown = fs.readFileSync("src/components/ui/AtmosphereWallpaper.tsx", "utf8");
    if (typeof source !== "string") throw new Error("could not read AtmosphereWallpaper.tsx");
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
  });

  it("does not drift in auth mode but drifts every 24s on stage", async () => {
    vi.useFakeTimers();
    const auth = mount(<AtmosphereWallpaper mode="auth" seed="room-1" />);
    const authBefore = cxList();
    await act(async () => { await vi.advanceTimersByTimeAsync(24_000); });
    expect(cxList()).toEqual(authBefore);
    act(() => auth.unmount());
    const stageHost = document.createElement("div");
    stageHost.className = "stage-host";
    document.body.appendChild(stageHost);
    host = stageHost as HTMLDivElement;
    root = createRoot(stageHost);
    act(() => root?.render(<AtmosphereWallpaper mode="stage" seed="room-1" />));
    const stageBefore = cxList();
    await act(async () => { await vi.advanceTimersByTimeAsync(24_000); });
    expect(cxList()).not.toEqual(stageBefore);
  });

  it("registers no drift timer under reduced motion", async () => {
    stubMotion(true);
    vi.useFakeTimers();
    mount(<AtmosphereWallpaper mode="stage" seed="room-1" />);
    const before = cxList();
    await act(async () => { await vi.advanceTimersByTimeAsync(24_000); });
    expect(cxList()).toEqual(before);
  });
});
