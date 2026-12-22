// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import fc from "fast-check";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { parseUnifiedPatch, type AttachmentChecklistDraft } from "../../lib/domain/attachmentReview";
import * as uiGeneration from "../../lib/ui-generation/ui-generation";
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
    expect(host.querySelector(".code-change-review__file-stats")?.getAttribute("aria-label")).toBe("新增 1 行，删除 1 行");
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
    expect(document.getElementById(link?.hash.slice(1) ?? "")?.querySelector("summary")?.textContent).toContain("src/price.ts");
    expect(host.textContent).not.toMatch(/diff|hunk/iu);
  });

  it("opens and focuses the right file from a tour link even with two reviews mounted", () => {
    const secondFile = parseUnifiedPatch(patchText).files[0];
    fc.assert(fc.property(fc.integer({ min: 1, max: 999 }), (seed) => {
      const parsed = parseUnifiedPatch(patchText);
      const displayPath = `例子/${seed}/第二份文件.txt`;
      const files = [...parsed.files, { ...secondFile, displayPath }];
      const props = { patchText, byteSize: patchText.length, files };
      act(() => root.render(<>
        <CodeChangeReview key={`first-${seed}`} fileName="第一份改动" {...props} />
        <CodeChangeReview key={`second-${seed}`} fileName="第二份改动" {...props} />
      </>));
      const reviews = host.querySelectorAll("article");
      const targets = [...reviews].map((review) => {
        const link = review.querySelectorAll<HTMLAnchorElement>(".code-change-review__tour-list a")[1];
        const file = document.getElementById(link.hash.slice(1));
        if (!(file instanceof HTMLDetailsElement)) throw new Error("Missing linked file");
        expect(file.open).toBe(false);
        expect(file.querySelector("summary")?.textContent).toContain(displayPath);
        return { file, link };
      });
      act(() => targets[1].link.click());
      expect(targets[0].file.open).toBe(false);
      expect(targets[1].file.open).toBe(true);
      expect(document.activeElement).toBe(targets[1].file.querySelector("summary"));
    }), { seed: 178031, numRuns: 12 });
  });

  it("lets the user retry after a failed checklist write", async () => {
    const onAddToChecklist = vi.fn<() => boolean>().mockReturnValueOnce(false).mockReturnValueOnce(true);
    renderReview({ onAddToChecklist });
    const add = [...host.querySelectorAll("button")].find((button) => button.textContent === "加入核对清单");
    await act(async () => add?.click());
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("还没有加入，请稍后再试。");
    expect(add?.disabled).toBe(false);
    await act(async () => add?.click());
    expect(host.querySelector('[role="status"]')?.textContent).toBe("已加入核对清单。");
    expect(onAddToChecklist).toHaveBeenCalledTimes(2);
  });

  it("explains if there is no readable file to compare", () => {
    renderReview({ files: [], truncated: true });
    expect(host.querySelector('[role="note"]')?.textContent).toContain("只显示前一部分");
    expect(host.textContent).toContain("没有识别出可以逐行对照的代码变更");
    expect(host.querySelector("table")).toBeNull();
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

  it("copies patch text and reports plain-language success feedback", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderReview();
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "复制改动");
    expect(button).toBeDefined();
    await act(async () => button?.click());
    await flush();
    expect(writeText).toHaveBeenCalledWith(patchText);
    expect(host.querySelector('[role="status"]')?.textContent).toBe("已复制改动内容。");
    expect(host.textContent).toContain("已复制");
  });

  it("shows graceful failure feedback when clipboard is unavailable", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    renderReview();
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "复制改动");
    await act(async () => button?.click());
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("当前浏览器无法复制，请手动选择内容。");
  });

  it("shows graceful failure feedback when clipboard write rejects", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderReview();
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "复制改动");
    await act(async () => button?.click());
    await flush();
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("复制失败，请手动选择内容。");
  });

  it("omits copy button when patchText is whitespace-only", () => {
    renderReview({ patchText: "   \n  ", files: [] });
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent?.includes("复制"));
    expect(button).toBeUndefined();
  });

  it("renders binary file placeholder instead of a comparison table", () => {
    renderReview({
      files: [{
        kind: "modified_file",
        oldPath: "assets/logo.png",
        newPath: "assets/logo.png",
        displayPath: "assets/logo.png",
        addedCount: 0,
        deletedCount: 0,
        hunks: [],
        isBinary: true,
        truncated: false,
        omittedLineCount: 0,
      }],
    });
    expect(host.textContent).toContain("这种文件不能逐行对照");
    expect(host.querySelector("table")).toBeNull();
  });

  it("shows existing checklist item message and link callback", async () => {
    const openChecklist = vi.fn();
    const onAddToChecklist = vi.fn(() => ({ state: "existing" as const, openChecklist }));
    renderReview({ onAddToChecklist });
    const add = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "加入核对清单");
    await act(async () => add?.click());
    await flush();
    expect(host.querySelector('[role="status"]')?.textContent).toContain("已在核对清单中。");
    const openLink = host.querySelector<HTMLButtonElement>(".code-change-review__open-checklist");
    act(() => openLink?.click());
    expect(openChecklist).toHaveBeenCalledTimes(1);
  });

  it("reports failure when request-changes callback throws", async () => {
    const onRequestChanges = vi.fn(() => { throw new Error("boom"); });
    renderReview({ onRequestChanges });
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "打回修改");
    await act(async () => button?.click());
    await flush();
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("还没有记下，请稍后再试。");
  });

  it("marks added, removed, and changed rows with distinct data-tone attributes", () => {
    const mixedPatch = `--- a/src/a.ts
+++ b/src/a.ts
@@ -1,3 +1,3 @@
 const keep = 1;
-const old = 2;
+const next = 3;
+const extra = 4;
`;
    const parsed = parseUnifiedPatch(mixedPatch);
    renderReview({ patchText: mixedPatch, files: parsed.files });
    const tones = [...host.querySelectorAll("tbody tr")].map((tr) => tr.getAttribute("data-tone"));
    expect(tones).toEqual(["same", "changed", "added"]);
  });

  it("runs scan while busy submitting or analyzing and cancels cleanly when settled", async () => {
    const originalMatchMedia = window.matchMedia;
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      value: (query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }),
    });
    const cancel = vi.fn();
    const scanSpy = vi.spyOn(uiGeneration, "scan").mockImplementation((el) => ({
      finished: Promise.resolve(el as Element),
      cancel,
      element: el as Element,
    }));

    try {
      let resolveAction!: (value: boolean) => void;
      const onAddToChecklist = vi.fn(() => new Promise<boolean>((resolve) => {
        resolveAction = resolve;
      }));
      renderReview({ onAddToChecklist });
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).not.toHaveBeenCalled();

      const addButton = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "加入核对清单");
      await act(async () => {
        addButton?.click();
      });
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).toHaveBeenCalledTimes(1);
      expect(scanSpy).toHaveBeenCalledWith(host.querySelector(".code-change-review"));
      expect(cancel).not.toHaveBeenCalled();

      await act(async () => {
        resolveAction(true);
        await Promise.resolve();
      });
      await flush();
      expect(cancel).toHaveBeenCalledTimes(1);

      renderReview({ analyzing: true });
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).toHaveBeenCalledTimes(2);

      renderReview({ analyzing: false });
      expect(cancel).toHaveBeenCalledTimes(2);
    } finally {
      Object.defineProperty(window, "matchMedia", { configurable: true, value: originalMatchMedia });
    }
  });

  it("skips scan in CodeChangeReview when prefers-reduced-motion is enabled", async () => {
    const originalMatchMedia = window.matchMedia;
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      value: (query: string) => ({
        matches: true,
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }),
    });
    const scanSpy = vi.spyOn(uiGeneration, "scan").mockImplementation((el) => ({
      finished: Promise.resolve(el as Element),
      cancel: vi.fn(),
      element: el as Element,
    }));
    try {
      renderReview({ analyzing: true });
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).not.toHaveBeenCalled();
    } finally {
      Object.defineProperty(window, "matchMedia", { configurable: true, value: originalMatchMedia });
    }
  });
});
