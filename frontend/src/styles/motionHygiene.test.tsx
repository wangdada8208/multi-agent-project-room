// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../components/ui/Button";
import { CopyButton } from "../components/CopyButton";
import { Segmented } from "../components/ui/Segmented";

type NodeFs = {
  readdirSync: (path: string, options: { withFileTypes: true }) => { name: string; isDirectory: () => boolean }[];
  readFileSync: (path: string | URL, encoding: "utf8") => string;
};

type NodePath = {
  join: (...parts: string[]) => string;
  relative: (from: string, to: string) => string;
  resolve: (...parts: string[]) => string;
};

type NodeProcess = {
  cwd: () => string;
};

async function loadNodeModules(): Promise<{ fs: NodeFs; path: NodePath; srcRoot: string }> {
  const fsSpecifier = ["node", "fs"].join(":");
  const pathSpecifier = ["node", "path"].join(":");
  const processSpecifier = ["node", "process"].join(":");
  const fs = (await import(fsSpecifier)) as NodeFs;
  const path = (await import(pathSpecifier)) as NodePath;
  const nodeProcess = (await import(processSpecifier)) as NodeProcess;
  const srcRoot = path.resolve(nodeProcess.cwd(), "src");
  return { fs, path, srcRoot };
}

function collectCssFiles(fs: NodeFs, path: NodePath, dir: string): string[] {
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...collectCssFiles(fs, path, full));
    } else if (entry.name.endsWith(".css")) {
      results.push(full);
    }
  }
  return results.sort();
}

function stripComments(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//gu, (match) => match.replace(/[^\n]/gu, " "));
}

function findUngatedHoverRules(relPath: string, css: string): string[] {
  const src = stripComments(css);
  const violations: string[] = [];
  const stack: { isHoverMedia: boolean }[] = [];
  let buf = "";
  let line = 1;
  let bufStartLine = 1;

  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (ch === "\n") line++;
    if (ch === "{") {
      const header = buf.trim();
      const isHoverMedia = /^@media\b[^{]*hover\s*:\s*hover/iu.test(header);
      const inHoverMedia = stack.some((frame) => frame.isHoverMedia);
      if (!header.startsWith("@") && /:hover\b/u.test(header) && !inHoverMedia) {
        violations.push(`${relPath}:${bufStartLine} -> ${header.replace(/\s+/gu, " ")}`);
      }
      stack.push({ isHoverMedia });
      buf = "";
      bufStartLine = line;
    } else if (ch === "}") {
      stack.pop();
      buf = "";
      bufStartLine = line;
    } else if (ch === ";") {
      buf = "";
      bufStartLine = line;
    } else {
      if (buf.length === 0 && /\s/u.test(ch)) {
        bufStartLine = line;
      } else {
        buf += ch;
      }
    }
  }

  return violations;
}

function findForbiddenTransitions(relPath: string, css: string, propertyPattern: RegExp): string[] {
  const src = stripComments(css);
  const violations: string[] = [];
  const transitionRe = /\btransition(?:-property)?\s*:([^;{}]*)/giu;
  let match: RegExpExecArray | null;
  while ((match = transitionRe.exec(src)) !== null) {
    if (propertyPattern.test(match[1])) {
      const line = src.slice(0, match.index).split("\n").length;
      violations.push(`${relPath}:${line} -> ${match[0].replace(/\s+/gu, " ").trim()}`);
    }
  }
  return violations;
}

describe("Static CSS motion hygiene contracts", () => {
  it("contains zero box-shadow transitions across all frontend/src CSS files", async () => {
    const { fs, path, srcRoot } = await loadNodeModules();
    const files = collectCssFiles(fs, path, srcRoot);
    expect(files.length).toBeGreaterThan(50);

    const violations: string[] = [];
    for (const file of files) {
      const rel = path.relative(srcRoot, file);
      const css = fs.readFileSync(file, "utf8");
      violations.push(...findForbiddenTransitions(rel, css, /\bbox-shadow\b/iu));
    }
    expect(violations).toEqual([]);
  });

  it("gates every :hover rule inside @media (hover: hover) across all frontend/src CSS files", async () => {
    const { fs, path, srcRoot } = await loadNodeModules();
    const files = collectCssFiles(fs, path, srcRoot);
    const violations: string[] = [];

    for (const file of files) {
      const rel = path.relative(srcRoot, file);
      const css = fs.readFileSync(file, "utf8");
      violations.push(...findUngatedHoverRules(rel, css));
    }
    expect(violations).toEqual([]);
  });

  it("contains zero layout width or height transitions across all frontend/src CSS files", async () => {
    const { fs, path, srcRoot } = await loadNodeModules();
    const files = collectCssFiles(fs, path, srcRoot);
    const violations: string[] = [];

    for (const file of files) {
      const rel = path.relative(srcRoot, file);
      const css = fs.readFileSync(file, "utf8");
      violations.push(...findForbiddenTransitions(rel, css, /(?<![-\w])(?:width|height)(?![-\w])/iu));
    }
    expect(violations).toEqual([]);
  });

  it("snaps CommandPalette selection in 0ms and keeps reduced-motion guards in primitives.css and AppShell.css", async () => {
    const { fs, path, srcRoot } = await loadNodeModules();
    const commandPalette = fs.readFileSync(path.join(srcRoot, "components/layout/CommandPalette.css"), "utf8");
    const itemBlock = commandPalette.match(/\.command-palette__item\s*\{([^}]*)\}/u)?.[1] ?? "";
    expect(itemBlock).not.toMatch(/background-color/u);
    expect(itemBlock).not.toMatch(/box-shadow/u);

    const primitives = fs.readFileSync(path.join(srcRoot, "styles/primitives.css"), "utf8");
    expect(primitives).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.ui-button:active:not\(:disabled\)[\s\S]*transform:\s*none/u);
    expect(primitives).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.ui-spinner[\s\S]*animation:\s*none/u);

    const appShell = fs.readFileSync(path.join(srcRoot, "components/layout/AppShell.css"), "utf8");
    expect(appShell).toContain(".copy-btn__icon-layer");
    expect(appShell).toContain(".copy-btn__label");
    expect(appShell).toContain(".copy-btn:active:not(:disabled)");
    expect(appShell).toContain(".copy-btn:focus-visible");
    expect(appShell).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*\.copy-btn/u);
  });
});

describe("Core control microinteraction contracts", () => {
  it("locks Button minWidth while loading after measuring idle width", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const originalRect = HTMLElement.prototype.getBoundingClientRect;
    HTMLElement.prototype.getBoundingClientRect = () => ({
      width: 96,
      height: 40,
      top: 0,
      left: 0,
      bottom: 40,
      right: 96,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });
    try {
      act(() => root.render(<Button loading={false}>保存</Button>));
      const button = host.querySelector<HTMLButtonElement>("button")!;
      expect(button.style.minWidth).toBe("");

      act(() => root.render(<Button loading={true}>保存</Button>));
      expect(button.style.minWidth).toBe("96px");
      expect(button.getAttribute("aria-busy")).toBe("true");

      act(() => root.render(<Button loading={false}>保存</Button>));
      expect(button.style.minWidth).toBe("");
    } finally {
      HTMLElement.prototype.getBoundingClientRect = originalRect;
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("locks CopyButton minWidth, cross-fades icon layers, and preserves exact textContent", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const originalRect = HTMLElement.prototype.getBoundingClientRect;
    HTMLElement.prototype.getBoundingClientRect = () => ({
      width: 112,
      height: 40,
      top: 0,
      left: 0,
      bottom: 40,
      right: 112,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });
    try {
      act(() => root.render(<CopyButton text="hello" label="复制命令" />));
      const button = host.querySelector<HTMLButtonElement>("button")!;
      const idleIcon = button.querySelector<HTMLElement>(".copy-btn__icon-layer--idle")!;
      const copiedIcon = button.querySelector<HTMLElement>(".copy-btn__icon-layer--copied")!;
      expect(button.textContent?.trim()).toBe("复制命令");
      expect(idleIcon.dataset.active).toBe("true");
      expect(copiedIcon.dataset.active).toBe("false");

      await act(async () => { button.click(); });
      expect(button.textContent?.trim()).toBe("已复制");
      expect(button.style.minWidth).toBe("112px");
      expect(idleIcon.dataset.active).toBe("false");
      expect(copiedIcon.dataset.active).toBe("true");
    } finally {
      HTMLElement.prototype.getBoundingClientRect = originalRect;
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("forwards per-option disabled in Segmented to radio buttons and ignores disabled selections", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const onChange = vi.fn();
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(
        <Segmented
          label="模式"
          value="a"
          onChange={onChange}
          options={[
            { value: "a", label: "选项 A" },
            { value: "b", label: "选项 B", disabled: true },
          ]}
        />,
      ));
      const radios = Array.from(host.querySelectorAll<HTMLButtonElement>('[role="radio"]'));
      expect(radios).toHaveLength(2);
      expect(radios[0].disabled).toBe(false);
      expect(radios[1].disabled).toBe(true);
      expect(radios[1].getAttribute("aria-disabled")).toBe("true");
      act(() => { radios[1].click(); });
      expect(onChange).not.toHaveBeenCalled();
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });
});
