// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { parseUnifiedPatch, type AttachmentChecklistDraft } from "../../lib/domain/attachmentReview";
import type { CodeChangeRequestContext } from "./CodeChangeReview";
import { CodeChangeReview } from "./CodeChangeReview";

const patchText = `--- a/src/price.ts
+++ b/src/price.ts
@@ -1,4 +1,4 @@ function total
 const price = 12;
-const shipping = 8;
+const shipping = 0;
 const total = price + shipping;
 export { total };
`;

let host: HTMLDivElement;
let root: Root;

function renderReview(props: Partial<Parameters<typeof CodeChangeReview>[0]> = {}) {
  const parsed = parseUnifiedPatch(patchText);
  act(() => root.render(
    <CodeChangeReview
      fileName="shipping.patch"
      patchText={patchText}
      byteSize={new TextEncoder().encode(patchText).byteLength}
      files={parsed.files}
      truncated={parsed.truncated}
      {...props}
    />,
  ));
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await new Promise((resolve) => window.setTimeout(resolve, 0));
  });
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("CodeChangeReview", () => {
  it("shows plain-language file statistics and a before-after comparison", () => {
    renderReview();
    expect(host.textContent).toContain("这份代码变更涉及 1 个文件，新增 1 行，删除 1 行。");
    expect(host.textContent).toContain("src/price.ts");
    expect(host.textContent).toContain("新增 1 行 · 删除 1 行");
    expect(host.textContent).toContain("原来的内容");
    expect(host.textContent).toContain("现在的内容");
    expect(host.textContent).toContain("const shipping = 8;");
    expect(host.textContent).toContain("const shipping = 0;");
    expect(host.querySelector(".code-change-review__scroll")).not.toBeNull();
    expect(host.textContent).not.toMatch(/diff|hunk|MIME/iu);
  });

  it("decodes escaped code as text instead of showing entities", () => {
    const markupPatch = `--- a/src/view.ts
+++ b/src/view.ts
@@ -1 +1 @@
-const oldText = "<b>old</b>";
+const newText = "<b>new</b>";
`;
    const parsed = parseUnifiedPatch(markupPatch);
    act(() => root.render(
      <CodeChangeReview fileName="view.patch" patchText={markupPatch} byteSize={markupPatch.length} files={parsed.files} />,
    ));
    expect(host.textContent).toContain('const oldText = "<b>old</b>";');
    expect(host.textContent).toContain('const newText = "<b>new</b>";');
    expect(host.textContent).not.toContain("&lt;b&gt;");
    expect(host.querySelector("script")).toBeNull();
  });

  it("calls the checklist action once and reports success in plain language", async () => {
    const drafts: AttachmentChecklistDraft[] = [];
    const onAddToChecklist = vi.fn((draft: AttachmentChecklistDraft) => {
      drafts.push(draft);
      return true;
    });
    renderReview({ onAddToChecklist });
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "加入核对清单");
    expect(button).toBeDefined();
    await act(async () => button?.click());
    await flush();
    expect(onAddToChecklist).toHaveBeenCalledTimes(1);
    expect(drafts[0]?.title).toBe("验收代码变更：shipping.patch");
    expect(host.textContent).toContain("已加入核对清单。");
  });

  it("calls the request-changes callback with a plain handoff message", async () => {
    const contexts: CodeChangeRequestContext[] = [];
    const onRequestChanges = vi.fn((context: CodeChangeRequestContext) => {
      contexts.push(context);
      return true;
    });
    renderReview({ onRequestChanges });
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "打回修改");
    await act(async () => button?.click());
    await flush();
    expect(onRequestChanges).toHaveBeenCalledTimes(1);
    const context = contexts[0];
    expect(context?.draftMessage).toContain("请修改这份代码变更：shipping.patch。");
    expect(context?.summary.addedCount).toBe(1);
    expect(host.textContent).toContain("已记下打回意见。");
  });

  it("adds a guided tour grouped by file with one plain reason per block", () => {
    renderReview();
    expect(host.textContent).toContain("先按顺序看这几块");
    const tourItem = host.querySelector(".code-change-review__tour-item");
    expect(tourItem).not.toBeNull();
    expect(tourItem?.querySelector("summary")?.textContent).toContain("src/price.ts");
    expect(tourItem?.querySelector("summary")?.textContent).toContain("有修改");
    expect(host.textContent).toContain("主要改在「function total」附近。");
    expect(host.textContent).toContain("新增 1 行 · 删除 1 行 · 改了 1 处");
    const link = tourItem?.querySelector<HTMLAnchorElement>("a");
    expect(link?.getAttribute("href")).toBe("#code-change-file-0");
    expect(host.querySelector("#code-change-file-0")).not.toBeNull();
    expect(host.textContent).not.toMatch(/diff|hunk/iu);
  });

  it("builds tour reasons for added and deleted files without reading code", async () => {
    const { buildCodeChangeTour } = await import("../../lib/domain/attachmentReview");
    const tour = buildCodeChangeTour([
      { kind: "added_file", oldPath: "", newPath: "src/new.ts", displayPath: "src/new.ts", addedCount: 12, deletedCount: 0, hunks: [], isBinary: false, truncated: false, omittedLineCount: 0 },
      { kind: "deleted_file", oldPath: "src/old.ts", newPath: "", displayPath: "src/old.ts", addedCount: 0, deletedCount: 30, hunks: [], isBinary: false, truncated: false, omittedLineCount: 0 },
    ]);
    expect(tour).toHaveLength(2);
    expect(tour[0]?.kindLabel).toBe("新文件");
    expect(tour[0]?.reason).toContain("全新的文件");
    expect(tour[1]?.kindLabel).toBe("要删掉");
    expect(tour[1]?.reason).toContain("确认没人再用它");
    expect(tour[1]?.anchorId).toBe("code-change-file-1");
  });
});
