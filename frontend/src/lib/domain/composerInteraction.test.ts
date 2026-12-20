import { describe, expect, it } from "vitest";
import {
  COMPOSER_MAX_PENDING_ATTACHMENTS,
  COMPOSER_MAX_SINGLE_ATTACHMENT_BYTES,
  COMPOSER_MAX_TOTAL_ATTACHMENT_BYTES,
  enqueuePendingAttachment,
  evaluateComposerSubmitKey,
  filterComposerMenuOptions,
  railBadgePriority,
  removePendingAttachmentById,
  resolveComposerEscapeAction,
  shouldGuardComposerSubmit,
  sortRailRoomEntries,
  stepMenuIndex,
  summarizeDiffRows,
  summarizeRailBadgeCounts,
  truncateDiffLineSafe,
  wrapMenuIndex,
  type PendingAttachmentEntry,
} from "./composerInteraction";

describe("composer submit key guard", () => {
  it("allows plain Enter submission", () => {
    expect(evaluateComposerSubmitKey({ key: "Enter" })).toBe("allow");
    expect(shouldGuardComposerSubmit({ key: "Enter" })).toBe(false);
  });

  it("blocks Shift+Enter as newline", () => {
    expect(evaluateComposerSubmitKey({ key: "Enter", shiftKey: true })).toBe("newline");
    expect(shouldGuardComposerSubmit({ key: "Enter", shiftKey: true })).toBe(true);
  });

  it("blocks IME composition via isComposing", () => {
    expect(evaluateComposerSubmitKey({ key: "Enter", isComposing: true })).toBe("composing");
  });

  it("blocks IME composition via local composing state", () => {
    expect(evaluateComposerSubmitKey({ key: "Enter", composing: true })).toBe("composing");
  });

  it("blocks IME composition via keyCode 229", () => {
    expect(evaluateComposerSubmitKey({ key: "Enter", keyCode: 229 })).toBe("composing");
    expect(evaluateComposerSubmitKey({ key: "a", keyCode: 229 })).toBe("composing");
  });

  it("blocks default-prevented Enter events", () => {
    expect(evaluateComposerSubmitKey({ key: "Enter", defaultPrevented: true })).toBe("prevented");
  });

  it("rejects non-Enter keys", () => {
    expect(evaluateComposerSubmitKey({ key: "Escape" })).toBe("not-enter");
    expect(evaluateComposerSubmitKey({ key: "Tab" })).toBe("not-enter");
  });
});

describe("composer escape layering", () => {
  it("closes attachment preview before any other layer", () => {
    expect(resolveComposerEscapeAction({
      attachmentPreviewOpen: true,
      commandMenuOpen: true,
      mentionMenuOpen: true,
      hasReplyTarget: true,
    })).toEqual({ action: "close-preview", clearsDraft: false, consumesEvent: true });
  });

  it("closes command menu before mention menu and reply banner", () => {
    expect(resolveComposerEscapeAction({
      attachmentPreviewOpen: false,
      commandMenuOpen: true,
      mentionMenuOpen: true,
      hasReplyTarget: true,
    })).toEqual({ action: "close-command-menu", clearsDraft: false, consumesEvent: true });
  });

  it("closes mention menu before reply banner", () => {
    expect(resolveComposerEscapeAction({
      attachmentPreviewOpen: false,
      commandMenuOpen: false,
      mentionMenuOpen: true,
      hasReplyTarget: true,
    })).toEqual({ action: "close-mention-menu", clearsDraft: false, consumesEvent: true });
  });

  it("cancels reply target when no overlays are open", () => {
    expect(resolveComposerEscapeAction({
      attachmentPreviewOpen: false,
      commandMenuOpen: false,
      mentionMenuOpen: false,
      hasReplyTarget: true,
    })).toEqual({ action: "cancel-reply", clearsDraft: false, consumesEvent: true });
  });

  it("does nothing and never clears draft when idle", () => {
    expect(resolveComposerEscapeAction({
      attachmentPreviewOpen: false,
      commandMenuOpen: false,
      mentionMenuOpen: false,
      hasReplyTarget: false,
    })).toEqual({ action: "none", clearsDraft: false, consumesEvent: false });
  });
});

describe("pending attachment queue boundaries", () => {
  it("enqueues valid files and sums total bytes", () => {
    const first = enqueuePendingAttachment([], { id: "a1", fileName: "notes.md", byteSize: 1200 });
    expect(first.kind).toBe("added");
    expect(first.queue).toHaveLength(1);
    expect(first.totalBytes).toBe(1200);

    const second = enqueuePendingAttachment(first.queue, { id: "a2", fileName: "shot.png", byteSize: 800 });
    expect(second.kind).toBe("added");
    expect(second.queue).toHaveLength(2);
    expect(second.totalBytes).toBe(2000);
  });

  it("rejects duplicate ids", () => {
    const initial: PendingAttachmentEntry[] = [{ id: "a1", fileName: "notes.md", byteSize: 100 }];
    const result = enqueuePendingAttachment(initial, { id: "a1", fileName: "other.md", byteSize: 200 });
    expect(result.kind).toBe("duplicate");
    expect(result.queue).toEqual(initial);
  });

  it("rejects case-insensitive duplicate name and size pairs", () => {
    const initial: PendingAttachmentEntry[] = [{ id: "a1", fileName: "Report.PDF", byteSize: 512 }];
    const result = enqueuePendingAttachment(initial, { id: "a2", fileName: " report.pdf ", byteSize: 512 });
    expect(result.kind).toBe("duplicate");
    expect(result.totalBytes).toBe(512);
  });

  it("rejects files exceeding the single-file byte limit", () => {
    const result = enqueuePendingAttachment([], {
      id: "big",
      fileName: "video.mp4",
      byteSize: COMPOSER_MAX_SINGLE_ATTACHMENT_BYTES + 1,
    });
    expect(result.kind).toBe("file-too-large");
    expect(result.queue).toEqual([]);
  });

  it("rejects files exceeding max pending count", () => {
    let queue: PendingAttachmentEntry[] = [];
    for (let i = 0; i < COMPOSER_MAX_PENDING_ATTACHMENTS; i += 1) {
      const next = enqueuePendingAttachment(queue, { id: `f${i}`, fileName: `f${i}.txt`, byteSize: 10 });
      expect(next.kind).toBe("added");
      queue = next.queue;
    }
    const overflow = enqueuePendingAttachment(queue, { id: "extra", fileName: "extra.txt", byteSize: 10 });
    expect(overflow.kind).toBe("too-many");
    expect(overflow.queue).toHaveLength(COMPOSER_MAX_PENDING_ATTACHMENTS);
  });

  it("rejects files exceeding cumulative total byte limit", () => {
    const queue: PendingAttachmentEntry[] = [
      { id: "a", fileName: "a.bin", byteSize: 9 * 1024 * 1024 },
      { id: "b", fileName: "b.bin", byteSize: 9 * 1024 * 1024 },
    ];
    const result = enqueuePendingAttachment(queue, {
      id: "c",
      fileName: "c.bin",
      byteSize: COMPOSER_MAX_TOTAL_ATTACHMENT_BYTES - 18 * 1024 * 1024 + 1,
    });
    expect(result.kind).toBe("total-too-large");
  });

  it("rejects blank ids, blank names, NaN, and negative byte sizes", () => {
    expect(enqueuePendingAttachment([], { id: " ", fileName: "a.txt", byteSize: 1 }).kind).toBe("invalid");
    expect(enqueuePendingAttachment([], { id: "a", fileName: "  ", byteSize: 1 }).kind).toBe("invalid");
    expect(enqueuePendingAttachment([], { id: "a", fileName: "a.txt", byteSize: -1 }).kind).toBe("invalid");
    expect(enqueuePendingAttachment([], { id: "a", fileName: "a.txt", byteSize: Number.NaN }).kind).toBe("invalid");
  });

  it("removes entries cleanly by trimmed id", () => {
    const queue: PendingAttachmentEntry[] = [
      { id: "a", fileName: "a.txt", byteSize: 10 },
      { id: "b", fileName: "b.txt", byteSize: 20 },
    ];
    expect(removePendingAttachmentById(queue, " a ")).toEqual([queue[1]]);
    expect(removePendingAttachmentById(queue, "")).toEqual(queue);
  });
});

describe("menu filtering and index wrap-around", () => {
  const options = [
    { id: "checklist", label: "记为待办", hint: "把这段话记进房间清单", aliases: ["todo"] },
    { id: "search", label: "搜索聊天", hint: "查找历史消息", aliases: ["find"] },
    { id: "paused", label: "已暂停助手", hint: "暂时无法呼叫", disabled: true },
    { id: "handoff", label: "切换交办模式", hint: "交给助手执行" },
  ];

  it("returns all options for blank query", () => {
    expect(filterComposerMenuOptions(options, "   ")).toHaveLength(options.length);
  });

  it("matches label, hint, and alias case-insensitively", () => {
    expect(filterComposerMenuOptions(options, "TODO").map((o) => o.id)).toEqual(["checklist"]);
    expect(filterComposerMenuOptions(options, "历史").map((o) => o.id)).toEqual(["search"]);
    expect(filterComposerMenuOptions(options, "交办").map((o) => o.id)).toEqual(["handoff"]);
  });

  it("wraps positive and negative indices safely", () => {
    expect(wrapMenuIndex(-1, 4)).toBe(3);
    expect(wrapMenuIndex(4, 4)).toBe(0);
    expect(wrapMenuIndex(-5, 4)).toBe(3);
    expect(wrapMenuIndex(0, 0)).toBe(-1);
  });

  it("steps across enabled items and skips disabled ones", () => {
    expect(stepMenuIndex(1, options, "next")).toBe(3);
    expect(stepMenuIndex(3, options, "next")).toBe(0);
    expect(stepMenuIndex(0, options, "previous")).toBe(3);
    expect(stepMenuIndex(3, options, "previous")).toBe(1);
    expect(stepMenuIndex(2, options, "first")).toBe(0);
    expect(stepMenuIndex(0, options, "last")).toBe(3);
  });

  it("returns -1 when every option is disabled or list is empty", () => {
    expect(stepMenuIndex(0, [{ disabled: true }], "next")).toBe(-1);
    expect(stepMenuIndex(0, [], "first")).toBe(-1);
  });
});

describe("diff row summary and safe truncation", () => {
  it("summarizes row counts in plain Chinese", () => {
    const summary = summarizeDiffRows([
      { tone: "same" },
      { tone: "added" },
      { tone: "removed" },
      { tone: "changed", truncated: true },
    ]);
    expect(summary).toEqual({
      totalRows: 4,
      sameCount: 1,
      addedCount: 1,
      removedCount: 1,
      changedCount: 1,
      truncatedRowCount: 1,
      plainLabel: "新增 1 行 · 删除 1 行 · 修改 1 行 · 1 行已折叠",
    });
  });

  it("reports empty diff clearly", () => {
    expect(summarizeDiffRows([]).plainLabel).toBe("没有内容改动");
  });

  it("truncates long lines without splitting surrogate pairs", () => {
    const line = "🚀".repeat(10);
    const result = truncateDiffLineSafe(line, 4);
    expect(result.truncated).toBe(true);
    expect(Array.from(result.text)).toEqual(["🚀", "🚀", "🚀", "🚀", "…"]);
  });

  it("keeps short lines intact", () => {
    const result = truncateDiffLineSafe("const a = 1;", 40);
    expect(result).toEqual({ text: "const a = 1;", truncated: false });
  });
});

describe("rail badge priority sorting", () => {
  it("orders decide ahead of review, working, pinned, unread, and idle", () => {
    const entries = [
      { id: "idle", status: "idle" as const, pinned: false, unread: 0 },
      { id: "unread", status: "idle" as const, pinned: false, unread: 3 },
      { id: "pinned", status: "idle" as const, pinned: true, unread: 0 },
      { id: "working", status: "working" as const, pinned: false, unread: 0 },
      { id: "review", status: "review" as const, pinned: false, unread: 0 },
      { id: "decide", status: "decide" as const, pinned: false, unread: 0 },
    ];
    expect(sortRailRoomEntries(entries).map((item) => item.id)).toEqual([
      "decide",
      "review",
      "working",
      "pinned",
      "unread",
      "idle",
    ]);
    expect(railBadgePriority(entries[5])).toBeLessThan(railBadgePriority(entries[3]));
  });

  it("preserves input order for ties", () => {
    const entries = [
      { id: "first", status: "working" as const, pinned: false, unread: 1 },
      { id: "second", status: "working" as const, pinned: false, unread: 5 },
    ];
    expect(sortRailRoomEntries(entries).map((item) => item.id)).toEqual(["first", "second"]);
  });

  it("aggregates counts and picks the most urgent primary tone", () => {
    expect(summarizeRailBadgeCounts([
      { id: "a", status: "working", pinned: false, unread: 2 },
      { id: "b", status: "decide", pinned: true, unread: 4 },
      { id: "c", status: "idle", pinned: false, unread: -3 },
    ])).toEqual({
      decideCount: 1,
      reviewCount: 0,
      workingCount: 1,
      unreadRoomCount: 2,
      totalUnreadMessages: 6,
      primaryTone: "attention",
    });

    expect(summarizeRailBadgeCounts([{ id: "r", status: "review", pinned: false, unread: 0 }]).primaryTone).toBe("review");
    expect(summarizeRailBadgeCounts([{ id: "w", status: "working", pinned: false, unread: 0 }]).primaryTone).toBe("working");
    expect(summarizeRailBadgeCounts([]).primaryTone).toBe("idle");
  });
});
