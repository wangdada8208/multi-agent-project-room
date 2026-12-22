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

function layer(): HTMLElement | null {
  return host?.querySelector<HTMLElement>(".pd-atmo") ?? null;
}

function phase(): string | null {
  return layer()?.getAttribute("data-atmo-phase") ?? null;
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

  it("renders one flat aria-hidden layer with no gradient, blob or grain", () => {
    mount(<AtmosphereWallpaper seed="room-1" />);
    expect(layer()?.getAttribute("aria-hidden")).toBe("true");
    expect(host?.querySelectorAll("svg, ellipse, rect, g")).toHaveLength(0);
    expect(layer()?.children).toHaveLength(0);
  });

  it("drops the phase while dormant", () => {
    mount(<AtmosphereWallpaper dormant seed="room-1" />);
    expect(phase()).toBeNull();
  });

  it("advances the phase when pulse changes", () => {
    const instance = mount(<AtmosphereWallpaper seed="room-1" pulse="m1" />);
    const before = phase();
    act(() => instance.render(<AtmosphereWallpaper seed="room-1" pulse="m2" />));
    expect(phase()).not.toBe(before);
  });

  it("keeps the component and its stylesheet free of colour literals and gradients", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    for (const file of ["src/components/ui/AtmosphereWallpaper.tsx", "src/components/ui/AtmosphereWallpaper.css"]) {
      const source: unknown = fs.readFileSync(file, "utf8");
      if (typeof source !== "string") throw new Error(`could not read ${file}`);
      expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
      expect(source).not.toMatch(/gradient\(/u);
    }
  });

  it("does not drift in auth mode but drifts every 24s on stage", async () => {
    vi.useFakeTimers();
    const auth = mount(<AtmosphereWallpaper mode="auth" seed="room-1" />);
    const authBefore = phase();
    await act(async () => { await vi.advanceTimersByTimeAsync(24_000); });
    expect(phase()).toBe(authBefore);
    act(() => auth.unmount());
    const stageHost = document.createElement("div");
    document.body.appendChild(stageHost);
    host = stageHost as HTMLDivElement;
    root = createRoot(stageHost);
    act(() => root?.render(<AtmosphereWallpaper mode="stage" seed="room-1" />));
    const stageBefore = phase();
    await act(async () => { await vi.advanceTimersByTimeAsync(24_000); });
    expect(phase()).not.toBe(stageBefore);
  });

  it("registers no drift timer under reduced motion", async () => {
    stubMotion(true);
    vi.useFakeTimers();
    mount(<AtmosphereWallpaper mode="stage" seed="room-1" />);
    const before = phase();
    await act(async () => { await vi.advanceTimersByTimeAsync(24_000); });
    expect(phase()).toBe(before);
  });
});
