import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  MAX_PATCH_FILES,
  MAX_PATCH_LINE_CHARS,
  MAX_PATCH_PREVIEW_LINES,
  buildChecklistItemFromAttachment,
  classifyAttachmentPreview,
  formatAttachmentBytes,
  formatAttachmentReviewStatus,
  parseUnifiedDiff,
  parseUnifiedPatch,
  summarizeCodePatch,
  summarizeCodePatchInPlainLanguage,
} from "./attachmentReview";
import {
  PROPERTY_RUNS,
  propertySeed,
  unicodeText,
} from "../../__properties__/propertyTestUtils";

const SIMPLE_PATCH = `diff --git a/src/a.ts b/src/a.ts
index 1111111..2222222 100644
--- a/src/a.ts
+++ b/src/a.ts
@@ -1,4 +1,4 @@
 const keep = 1;
-oldValue();
+newValue();
 const same = true;
 const tail = 2;
diff --git a/src/new.ts b/src/new.ts
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/src/new.ts
@@ -0,0 +1,2 @@
+first
+second
`;

type GeneratedOperation = {
  kind: "context" | "added" | "deleted";
  text: string;
};

type GeneratedHunk = {
  oldStart: number;
  newStart: number;
  operations: GeneratedOperation[];
};

function buildGeneratedPatch(files: Array<{ path: string; hunks: GeneratedHunk[] }>): string {
  return files.map((file, fileIndex) => {
    const header = [
      `diff --git a/src/${file.path}-${fileIndex}.ts b/src/${file.path}-${fileIndex}.ts`,
      `--- a/src/${file.path}-${fileIndex}.ts`,
      `+++ b/src/${file.path}-${fileIndex}.ts`,
    ].join("\n");
    const hunks = file.hunks.map((hunk) => {
      const oldLines = hunk.operations.filter((operation) => operation.kind !== "added").length;
      const newLines = hunk.operations.filter((operation) => operation.kind !== "deleted").length;
      const body = hunk.operations.map((operation) => {
        if (operation.kind === "context") return ` ${operation.text}`;
        if (operation.kind === "added") return `+${operation.text}`;
        return `-${operation.text}`;
      }).join("\n");
      return `@@ -${hunk.oldStart},${oldLines} +${hunk.newStart},${newLines} @@\n${body}`;
    }).join("\n");
    return `${header}\n${hunks}`;
  }).join("\n") + "\n";
}

const operationArb = fc.record({
  kind: fc.constantFrom("context", "added", "deleted") as fc.Arbitrary<GeneratedOperation["kind"]>,
  text: fc.stringMatching(/^[A-Za-z0-9 _-]{0,20}$/u),
});
const hunkArb = fc.record({
  oldStart: fc.integer({ min: 1, max: 50 }),
  newStart: fc.integer({ min: 1, max: 50 }),
  operations: fc.array(operationArb, { minLength: 1, maxLength: 12 }),
}) as fc.Arbitrary<GeneratedHunk>;
const patchFileArb = fc.record({
  path: fc.stringMatching(/^[a-z]{1,8}$/u),
  hunks: fc.array(hunkArb, { minLength: 1, maxLength: 2 }),
});

describe("attachment review domain", () => {
  it("parses a multi-file unified diff with exact counts and line numbers", () => {
    const files = parseUnifiedDiff(SIMPLE_PATCH);
    expect(files).toHaveLength(2);

    expect(files[0].displayPath).toBe("src/a.ts");
    expect(files[0].addedCount).toBe(1);
    expect(files[0].deletedCount).toBe(1);
    expect(files[0].hunks[0].lines.map((line) => [line.kind, line.oldLineNumber, line.newLineNumber])).toEqual([
      ["context", 1, 1],
      ["deleted", 2, null],
      ["added", null, 2],
      ["context", 3, 3],
      ["context", 4, 4],
    ]);

    expect(files[1].kind).toBe("added_file");
    expect(files[1].oldPath).toBe("/dev/null");
    expect(files[1].addedCount).toBe(2);
    expect(files[1].deletedCount).toBe(0);
  });

  it("handles omitted hunk counts, spaced paths, timestamps, and deleted files", () => {
    const parsed = parseUnifiedDiff(`--- a/src/old name.ts	2026-01-02 03:04:05
+++ b/src/new name.ts	2026-01-02 03:04:05
@@ -1 +1 @@
-old
+new
--- a/src/gone.ts
+++ /dev/null
@@ -1 +0,0 @@
+gone
`.replace("+gone", "-gone"));
    expect(parsed[0].displayPath).toBe("src/new name.ts");
    expect(parsed[0].hunks[0].oldLines).toBe(1);
    expect(parsed[0].hunks[0].newLines).toBe(1);
    expect(parsed[1].kind).toBe("deleted_file");
    expect(parsed[1].displayPath).toBe("src/gone.ts");
  });

  it("fails closed but does not crash on malformed hunk bodies", () => {
    expect(() => parseUnifiedPatch(`--- a/x.ts
+++ b/x.ts
@@ -999999999,999999999 +999999999,999999999 @@
+not-enough-lines
`)).not.toThrow();
    const parsed = parseUnifiedPatch(`--- a/x.ts
+++ b/x.ts
@@ -1 +1 @@
not-a-patch-line
`);
    expect(parsed.truncated).toBe(true);
  });

  it("escapes markup and controls in patch preview lines", () => {
    const parsed = parseUnifiedDiff(`--- a/x.ts
+++ b/x.ts
@@ -1 +1 @@
-old
+<script>alert("x")</script>
`);
    const added = parsed[0].hunks[0].lines.find((line) => line.kind === "added");
    expect(added?.content).toBe("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;");
    expect(added?.content).not.toContain("<script>");
  });

  it("truncates overlong lines within the exported character bound", () => {
    const longText = "x".repeat(MAX_PATCH_LINE_CHARS * 3);
    const parsed = parseUnifiedDiff(`--- a/x.txt
+++ b/x.txt
@@ -0,0 +1 @@
+${longText}
`);
    const line = parsed[0].hunks[0].lines[0];
    expect(line.content.length).toBeLessThanOrEqual(MAX_PATCH_LINE_CHARS);
    expect(line.content.endsWith("…")).toBe(true);
    expect(line.truncated).toBe(true);
  });

  it("keeps exact counts while capping stored preview lines", () => {
    const addedLines = Array.from({ length: MAX_PATCH_PREVIEW_LINES + 100 }, (_, index) => `+line-${index}`).join("\n");
    const parsed = parseUnifiedPatch(`--- a/big.txt
+++ b/big.txt
@@ -0,0 +1,${MAX_PATCH_PREVIEW_LINES + 100} @@
${addedLines}
`);
    expect(parsed.files[0].addedCount).toBe(MAX_PATCH_PREVIEW_LINES + 100);
    expect(parsed.previewLineCount).toBe(MAX_PATCH_PREVIEW_LINES);
    expect(parsed.truncated).toBe(true);
    expect(parsed.files[0].hunks[0].omittedLineCount).toBe(100);
  });

  it("classifies images, code patches, documents, oversized files, and unknown files", () => {
    expect(classifyAttachmentPreview({ fileName: "change.diff", mimeType: "text/plain", byteSize: 100 }).kind).toBe("code_patch");
    expect(classifyAttachmentPreview({ fileName: "photo.png", mimeType: "image/png", byteSize: 100 }).kind).toBe("image");
    expect(classifyAttachmentPreview({ fileName: "readme.pdf", mimeType: "application/pdf", byteSize: 100 }).kind).toBe("document");

    const large = classifyAttachmentPreview({ fileName: "readme.pdf", mimeType: "application/pdf", byteSize: 3 * 1024 * 1024 });
    expect(large.kind).toBe("document");
    expect(large.canPreview).toBe(false);
    expect(large.status).toBe("too_large");
    expect(formatAttachmentReviewStatus(large)).toContain("文件太大");

    const unknown = classifyAttachmentPreview({ fileName: "blob.bin", mimeType: "application/octet-stream", byteSize: 100 });
    expect(unknown.kind).toBe("document");
    expect(unknown.canPreview).toBe(false);
    expect(unknown.status).toBe("unsupported_type");
  });

  it("formats sizes and plain-language review states", () => {
    expect(formatAttachmentBytes(0)).toBe("0 字节");
    expect(formatAttachmentBytes(512)).toBe("512 字节");
    expect(formatAttachmentBytes(1536)).toBe("1.5 KB");
    expect(formatAttachmentBytes(2 * 1024 * 1024)).toBe("2 MB");
    const large = classifyAttachmentPreview({ fileName: "large.png", mimeType: "image/png", byteSize: 11 * 1024 * 1024 });
    expect(formatAttachmentReviewStatus(large)).toBe("文件太大，不能预览（11 MB）");
  });

  it("builds a plain-language checklist draft from a code patch", () => {
    const draft = buildChecklistItemFromAttachment({
      fileName: "fix.patch",
      mimeType: "text/plain",
      byteSize: SIMPLE_PATCH.length,
      textContent: SIMPLE_PATCH,
    });
    expect(draft.title).toBe("验收代码变更：fix.patch");
    expect(draft.assigneeLabel).toBe("我");
    expect(draft.description).toContain("涉及 2 个文件");
    expect(draft.description).toContain("新增 3 行");
    expect(draft.description).toContain("删除 1 行");
    expect(draft.description).not.toMatch(/diff|hunk|patch|mime|byte/iu);
  });

  it("escapes attachment names in checklist output", () => {
    const draft = buildChecklistItemFromAttachment({
      fileName: "<img src=x onerror=alert(1)>.png",
      mimeType: "image/png",
      byteSize: 20,
    });
    expect(draft.title).not.toContain("<img");
    expect(draft.source.fileName).not.toContain("<img");
  });
});

describe("attachment review properties", () => {
  it("never crashes on arbitrary garbage and always respects preview bounds", () => {
    fc.assert(
      fc.property(unicodeText(0, 3000), (input) => {
        const parsed = parseUnifiedPatch(input);
        expect(parsed.files.length).toBeLessThanOrEqual(MAX_PATCH_FILES);
        expect(parsed.previewLineCount).toBeLessThanOrEqual(MAX_PATCH_PREVIEW_LINES);
        for (const file of parsed.files) {
          for (const hunk of file.hunks) {
            for (const line of hunk.lines) {
              expect(line.content.length).toBeLessThanOrEqual(MAX_PATCH_LINE_CHARS);
              expect(line.content).not.toContain("<");
              expect(line.content).not.toContain(">");
            }
          }
        }
      }),
      { seed: propertySeed(160), numRuns: PROPERTY_RUNS },
    );
  });

  it("keeps line numbers and addition/deletion counts exact for generated legal diffs", () => {
    fc.assert(
      fc.property(fc.array(patchFileArb, { minLength: 1, maxLength: 3 }), (generatedFiles) => {
        const patch = buildGeneratedPatch(generatedFiles);
        const parsed = parseUnifiedDiff(patch);
        expect(parsed).toHaveLength(generatedFiles.length);

        for (const [fileIndex, generatedFile] of generatedFiles.entries()) {
          const parsedFile = parsed[fileIndex];
          const operations = generatedFile.hunks.flatMap((hunk) => hunk.operations);
          expect(parsedFile.addedCount).toBe(operations.filter((operation) => operation.kind === "added").length);
          expect(parsedFile.deletedCount).toBe(operations.filter((operation) => operation.kind === "deleted").length);
          expect(parsedFile.hunks).toHaveLength(generatedFile.hunks.length);

          for (const [hunkIndex, generatedHunk] of generatedFile.hunks.entries()) {
            const parsedHunk = parsedFile.hunks[hunkIndex];
            let oldLine = generatedHunk.oldStart;
            let newLine = generatedHunk.newStart;
            expect(parsedHunk.lines).toHaveLength(generatedHunk.operations.length);
            for (const [lineIndex, operation] of generatedHunk.operations.entries()) {
              const line = parsedHunk.lines[lineIndex];
              expect(line.kind).toBe(operation.kind);
              expect(line.content).toBe(operation.text);
              if (operation.kind === "context") {
                expect(line.oldLineNumber).toBe(oldLine);
                expect(line.newLineNumber).toBe(newLine);
                oldLine += 1;
                newLine += 1;
              } else if (operation.kind === "added") {
                expect(line.oldLineNumber).toBeNull();
                expect(line.newLineNumber).toBe(newLine);
                newLine += 1;
              } else {
                expect(line.oldLineNumber).toBe(oldLine);
                expect(line.newLineNumber).toBeNull();
                oldLine += 1;
              }
            }
          }
        }
      }),
      { seed: propertySeed(161), numRuns: PROPERTY_RUNS },
    );
  });

  it("plain-language patch summaries avoid engineering jargon for generated legal diffs", () => {
    fc.assert(
      fc.property(fc.array(patchFileArb, { minLength: 1, maxLength: 2 }), (generatedFiles) => {
        const summary = summarizeCodePatchInPlainLanguage(parseUnifiedDiff(buildGeneratedPatch(generatedFiles)));
        expect(summary).not.toMatch(/diff|hunk|patch|mime|byte|aes|xss/iu);
        expect(summary.length).toBeGreaterThan(0);
      }),
      { seed: propertySeed(162), numRuns: PROPERTY_RUNS },
    );
  });

  it("classification always returns a safe type, bounded status, and formatted size", () => {
    const nameArb = fc.stringMatching(/^[a-z]{1,10}(?:\.(?:png|jpg|jpeg|gif|webp|pdf|txt|md|diff|patch|bin))?$/u);
    const mimeArb = fc.constantFrom(
      "image/png",
      "image/jpeg",
      "application/pdf",
      "text/plain",
      "text/x-diff",
      "application/octet-stream",
      "",
    );
    fc.assert(
      fc.property(nameArb, mimeArb, fc.nat({ max: 20 * 1024 * 1024 }), (fileName, mimeType, byteSize) => {
        const classification = classifyAttachmentPreview({ fileName, mimeType, byteSize });
        expect(["code_patch", "image", "document"]).toContain(classification.kind);
        expect(["ready", "too_large", "unsupported_type", "empty"]).toContain(classification.status);
        expect(classification.statusLabel.length).toBeGreaterThan(0);
        expect(classification.sizeLabel).not.toMatch(/NaN|Infinity/u);
      }),
      { seed: propertySeed(163), numRuns: PROPERTY_RUNS },
    );
  });

  it("summary counters exactly match parsed files", () => {
    fc.assert(
      fc.property(fc.array(patchFileArb, { minLength: 1, maxLength: 2 }), (generatedFiles) => {
        const files = parseUnifiedDiff(buildGeneratedPatch(generatedFiles));
        const summary = summarizeCodePatch(files);
        expect(summary.fileCount).toBe(files.length);
        expect(summary.addedCount).toBe(files.reduce((total, file) => total + file.addedCount, 0));
        expect(summary.deletedCount).toBe(files.reduce((total, file) => total + file.deletedCount, 0));
      }),
      { seed: propertySeed(164), numRuns: PROPERTY_RUNS },
    );
  });
});
