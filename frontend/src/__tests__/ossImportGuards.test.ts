// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

async function fsModule() {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const nodePathSpecifier = ["node", "path"].join(":");
  return { fs: await import(nodeFsSpecifier), path: await import(nodePathSpecifier) };
}

async function collectSources(root: string): Promise<string[]> {
  const { fs, path } = await fsModule();
  const out: string[] = [];
  const walk = (dir: string): void => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (/\.(ts|tsx)$/u.test(entry.name) && !/\.test\.(ts|tsx)$/u.test(entry.name)) out.push(full);
    }
  };
  walk(root);
  return out;
}

const ENTRY_FILES = ["main.tsx", "App.tsx", "components/ErrorBoundary.tsx", "components/ui/Toast.tsx", "lib/theme.ts"];
const BANNED_ENTRY_SPECIFIERS = [
  "sonner", "vaul", "cmdk", "streamdown", "@streamdown/", "@fontsource", "@base-ui/react", "@lobehub/icons", "clsx", "tailwind-merge", "class-variance-authority",
];

describe("Wave 140A OSS import guards", () => {
  it("forbids bare lobehub, root base-ui and shiki imports in non-test sources", async () => {
    const { fs, path } = await fsModule();
    const srcRoot = path.resolve("src");
    const files = await collectSources(srcRoot);
    expect(files.length).toBeGreaterThan(50);
    for (const file of files) {
      const source: string = fs.readFileSync(file, "utf8");
      const label = path.relative(srcRoot, file);
      expect(source, label).not.toMatch(/from\s+["']@lobehub\/icons["']/u);
      expect(source, label).not.toMatch(/from\s+["']@lobehub\/ui["']/u);
      expect(source, label).not.toMatch(/from\s+["']@base-ui\/react["']/u);
      expect(source, label).not.toMatch(/from\s+["']shiki["']/u);
    }
  });

  it("keeps new OSS packages out of static entry imports", async () => {
    const { fs, path } = await fsModule();
    for (const relative of ENTRY_FILES) {
      const file = path.resolve("src", relative);
      const source: string = fs.readFileSync(file, "utf8");
      for (const specifier of BANNED_ENTRY_SPECIFIERS) {
        const escaped = specifier.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
        const pattern = new RegExp(`^\\s*import\\s+(?!\\()[^;\\n]*["']${escaped}`, "mu");
        expect(source, `${relative} statically imports ${specifier}`).not.toMatch(pattern);
      }
    }
  });

  it("requires pd- prefixed SVG fragment ids", async () => {
    const { fs, path } = await fsModule();
    const srcRoot = path.resolve("src");
    const files = await collectSources(srcRoot);
    const cssFiles: string[] = [];
    const walkCss = (dir: string): void => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) walkCss(full);
        else if (entry.name.endsWith(".css")) cssFiles.push(full);
      }
    };
    walkCss(srcRoot);
    for (const file of [...files, ...cssFiles]) {
      const source: string = fs.readFileSync(file, "utf8");
      for (const match of source.matchAll(/url\(#([A-Za-z0-9_-]+)/gu)) {
        expect(match[1].startsWith("pd-"), `${file} uses #${match[1]}`).toBe(true);
      }
    }
  });
});
