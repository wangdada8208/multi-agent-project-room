import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { isDiffBlockContent, plainLanguageLabel, summarizeCodeBlock } from "./codeBlockSummary";

describe("plainLanguageLabel", () => {
  it("maps known languages to calm Chinese labels and falls back safely", () => {
    expect(plainLanguageLabel("bash")).toBe("终端命令");
    expect(plainLanguageLabel("sh")).toBe("终端命令");
    expect(plainLanguageLabel("diff")).toBe("改动摘要");
    expect(plainLanguageLabel("patch")).toBe("改动摘要");
    expect(plainLanguageLabel("json")).toBe("JSON 数据");
    expect(plainLanguageLabel("yaml")).toBe("YAML 配置");
    expect(plainLanguageLabel("ts")).toBe("TypeScript");
    expect(plainLanguageLabel("")).toBe("代码");
    expect(plainLanguageLabel("   ")).toBe("代码");
    expect(plainLanguageLabel("elixir")).toBe("elixir");
  });
});

describe("isDiffBlockContent", () => {
  it("recognizes explicit diff/patch tags and unified git diffs", () => {
    expect(isDiffBlockContent("diff", ["+a"])).toBe(true);
    expect(isDiffBlockContent("patch", ["-a"])).toBe(true);
    expect(isDiffBlockContent("text", ["@@ -1,1 +1,1 @@", "-old", "+new"])).toBe(true);
    expect(isDiffBlockContent("text", ["--- a/file.ts", "+++ b/file.ts", "+added"])).toBe(true);
    expect(isDiffBlockContent("text", ["diff --git a/x.ts b/x.ts", "-removed"])).toBe(true);
    expect(isDiffBlockContent("ts", ["const a = 1;", "const b = 2;"])).toBe(false);
    expect(isDiffBlockContent("text", ["--- a/file.ts", "+++ b/file.ts"])).toBe(false);
  });
});

describe("summarizeCodeBlock", () => {
  it("summarizes regular code blocks with language and line count", () => {
    const code = Array.from({ length: 18 }, (_, i) => `const x${i} = ${i};`).join("\n");
    const summary = summarizeCodeBlock("ts", code, 18);
    expect(summary.isDiff).toBe(false);
    expect(summary.headerTitle).toBe("TypeScript");
    expect(summary.statsSummary).toBe("18 行");
    expect(summary.isLarge).toBe(true);
    expect(summary.fileCount).toBe(0);
    expect(summary.addedLines).toBe(0);
    expect(summary.removedLines).toBe(0);
  });

  it("marks exactly 14 lines as non-large and 15 lines as large", () => {
    expect(summarizeCodeBlock("text", "a", 14).isLarge).toBe(false);
    expect(summarizeCodeBlock("text", "a", 15).isLarge).toBe(true);
  });

  it("summarizes single-file unified diffs without counting +++/--- headers as line edits", () => {
    const diff = [
      "diff --git a/src/app.ts b/src/app.ts",
      "index 1111111..2222222 100644",
      "--- a/src/app.ts",
      "+++ b/src/app.ts",
      "@@ -1,3 +1,4 @@",
      "-const oldName = \"room\";",
      "+const newName = \"parlor\";",
      "+const ready = true;",
      " export { newName, ready };",
    ].join("\n");

    const summary = summarizeCodeBlock("diff", diff, diff.split("\n").length);
    expect(summary.isDiff).toBe(true);
    expect(summary.fileCount).toBe(1);
    expect(summary.files).toEqual(["src/app.ts"]);
    expect(summary.addedLines).toBe(2);
    expect(summary.removedLines).toBe(1);
    expect(summary.headerTitle).toBe("改动摘要 · app.ts");
    expect(summary.statsSummary).toBe("新增 2 行 · 删除 1 行");
  });

  it("summarizes multi-file diffs with file count", () => {
    const diff = [
      "diff --git a/src/a.ts b/src/a.ts",
      "--- a/src/a.ts",
      "+++ b/src/a.ts",
      "+export const a = 1;",
      "diff --git a/src/b.css b/src/b.css",
      "--- a/src/b.css",
      "+++ b/src/b.css",
      "-color: red;",
    ].join("\n");

    const summary = summarizeCodeBlock("patch", diff, diff.split("\n").length);
    expect(summary.fileCount).toBe(2);
    expect(summary.files).toEqual(["src/a.ts", "src/b.css"]);
    expect(summary.headerTitle).toBe("改动摘要 · 2 个文件");
    expect(summary.addedLines).toBe(1);
    expect(summary.removedLines).toBe(1);
  });

  it("handles deleted files cleanly when target is /dev/null", () => {
    const diff = [
      "diff --git a/src/old.ts b/dev/null",
      "--- a/src/old.ts",
      "+++ /dev/null",
      "-export const dead = true;",
    ].join("\n");
    const summary = summarizeCodeBlock("diff", diff, 4);
    expect(summary.files).toEqual(["src/old.ts"]);
  });

  it("falls back to line count when a diff-tagged block has no +/- edits", () => {
    const summary = summarizeCodeBlock("diff", "context line 1\ncontext line 2", 2);
    expect(summary.isDiff).toBe(true);
    expect(summary.headerTitle).toBe("改动摘要");
    expect(summary.statsSummary).toBe("2 行");
  });

  it("handles zero-line and empty-code edge cases safely", () => {
    expect(summarizeCodeBlock("ts", "", 0)).toMatchObject({
      lineCountLabel: "0 行",
      isLarge: false,
      addedLines: 0,
      removedLines: 0,
    });
    expect(summarizeCodeBlock("ts", "", 3).lineCountLabel).toBe("3 行");
  });

  it("satisfies non-negative counts and bounded totals on arbitrary diffs (fixed-seed fast-check)", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.oneof(
            fc.constantFrom("+add", "-del", " context", "--- a/file.ts", "+++ b/file.ts", "@@ -1 +1 @@"),
            fc.string({ minLength: 0, maxLength: 10 }).filter((s) => !s.includes("\n")),
          ),
          { minLength: 0, maxLength: 25 },
        ),
        (lines) => {
          const code = lines.join("\n");
          const summary = summarizeCodeBlock("diff", code, lines.length);
          expect(summary.addedLines).toBeGreaterThanOrEqual(0);
          expect(summary.removedLines).toBeGreaterThanOrEqual(0);
          expect(summary.addedLines + summary.removedLines).toBeLessThanOrEqual(lines.length);
          expect(summary.fileCount).toBe(summary.files.length);
          expect(summary.isLarge).toBe(lines.length > 14);
        },
      ),
      { seed: 186006, numRuns: 100 },
    );
  });
});
