import { describe, expect, it } from "vitest";
import {
  classifyComposerAttachment,
  COMPOSER_ATTACHMENT_EMPTY_NAME,
  COMPOSER_ATTACHMENT_STATUS_COPY,
  COMPOSER_CAPSULE_LABELS,
  COMPOSER_HINT_COPY,
  COMPOSER_PRIVACY_COPY,
  computeComposerCapsuleState,
  dedupeRecipients,
  describeComposerAttachment,
  describeComposerDraft,
  describeRecipientPill,
  formatComposerHint,
  hasComposerEngineeringJargon,
  planSlashQuickTrigger,
  safeAttachmentByteSize,
  sanitizeComposerDisplayName,
  summarizePendingAttachments,
} from "./composerCapsules";
import { parseComposerActionQuery } from "./composerCommands";

describe("composerCapsules plain-language constants", () => {
  it("keeps the exact privacy notice free of engineering jargon", () => {
    expect(COMPOSER_PRIVACY_COPY).toBe("文件会先在这台电脑上加锁，再发给房间里的人");
    expect(hasComposerEngineeringJargon(COMPOSER_PRIVACY_COPY)).toBe(false);
    expect(hasComposerEngineeringJargon(COMPOSER_ATTACHMENT_STATUS_COPY)).toBe(false);
  });

  it("keeps all capsule labels and hints free of engineering jargon", () => {
    for (const label of Object.values(COMPOSER_CAPSULE_LABELS)) {
      expect(hasComposerEngineeringJargon(label)).toBe(false);
    }
    for (const hint of Object.values(COMPOSER_HINT_COPY)) {
      expect(hasComposerEngineeringJargon(hint)).toBe(false);
    }
  });

  it("flags banned engineering words case-insensitively", () => {
    for (const word of ["AES-256", "XMTP", "vault", "blob", "payload", "MIME", "token", "RPC", "WebSocket"]) {
      expect(hasComposerEngineeringJargon(`测试 ${word} 提示`)).toBe(true);
    }
  });
});

describe("sanitizeComposerDisplayName", () => {
  it("removes control characters and BiDi overrides and collapses spaces", () => {
    expect(sanitizeComposerDisplayName("  \u202e设计稿\t最终版\n.png\u0000  ")).toBe("设计稿 最终版 .png");
  });

  it("falls back when name is empty or control-only", () => {
    expect(sanitizeComposerDisplayName("   ")).toBe(COMPOSER_ATTACHMENT_EMPTY_NAME);
    expect(sanitizeComposerDisplayName("\u202a\u202c\u0007")).toBe(COMPOSER_ATTACHMENT_EMPTY_NAME);
  });
});

describe("classifyComposerAttachment", () => {
  it("classifies image files by extension and mime type", () => {
    expect(classifyComposerAttachment("screenshot.PNG")).toBe("image");
    expect(classifyComposerAttachment("photo.webp")).toBe("image");
    expect(classifyComposerAttachment("preview", "image/jpeg")).toBe("image");
  });

  it("classifies code and patch files accurately", () => {
    expect(classifyComposerAttachment("change.diff")).toBe("code");
    expect(classifyComposerAttachment("fix.patch")).toBe("code");
    expect(classifyComposerAttachment("Composer.tsx")).toBe("code");
    expect(classifyComposerAttachment("config.yaml")).toBe("code");
  });

  it("classifies document files by extension and mime type", () => {
    expect(classifyComposerAttachment("plan.pdf")).toBe("document");
    expect(classifyComposerAttachment("notes.md")).toBe("document");
    expect(classifyComposerAttachment("summary.txt")).toBe("document");
    expect(classifyComposerAttachment("export", "application/pdf")).toBe("document");
    expect(classifyComposerAttachment("readme", "text/plain")).toBe("document");
  });

  it("falls back to generic file for unknown extensions and dotfiles", () => {
    expect(classifyComposerAttachment("archive.bin")).toBe("file");
    expect(classifyComposerAttachment(".gitignore")).toBe("file");
    expect(classifyComposerAttachment("trailingdot.")).toBe("file");
  });
});

describe("safeAttachmentByteSize", () => {
  it("clamps negative, NaN, and infinite values to zero and floors fractional bytes", () => {
    expect(safeAttachmentByteSize(-10)).toBe(0);
    expect(safeAttachmentByteSize(Number.NaN)).toBe(0);
    expect(safeAttachmentByteSize(Number.POSITIVE_INFINITY)).toBe(0);
    expect(safeAttachmentByteSize(1024.9)).toBe(1024);
  });
});

describe("describeComposerAttachment", () => {
  it("formats a complete plain-language attachment view for a diff file", () => {
    const view = describeComposerAttachment({ fileName: "release.diff", byteSize: 4096 });
    expect(view.displayName).toBe("release.diff");
    expect(view.kind).toBe("code");
    expect(view.kindLabel).toBe("改动");
    expect(view.sizeLabel).toBe("4 KB");
    expect(view.statusLabel).toBe(COMPOSER_ATTACHMENT_STATUS_COPY);
    expect(view.privacyNote).toBe(COMPOSER_PRIVACY_COPY);
    expect(view.openAriaLabel).toBe("查看加密附件 release.diff");
    expect(view.removeAriaLabel).toBe("移除附件 release.diff");
  });

  it("sanitizes dangerous filenames before building aria labels", () => {
    const view = describeComposerAttachment({ fileName: "\u202e报价单.pdf\u0007", byteSize: 12000 });
    expect(view.displayName).toBe("报价单.pdf");
    expect(view.kind).toBe("document");
    expect(view.openAriaLabel).toBe("查看加密附件 报价单.pdf");
    expect(view.removeAriaLabel).toBe("移除附件 报价单.pdf");
  });

  it("handles empty filenames and invalid sizes safely", () => {
    const view = describeComposerAttachment({ fileName: "", byteSize: -1 });
    expect(view.displayName).toBe(COMPOSER_ATTACHMENT_EMPTY_NAME);
    expect(view.byteSize).toBe(0);
    expect(view.sizeLabel).toBe("0 字节");
  });
});

describe("summarizePendingAttachments", () => {
  it("returns null when there are no attachments", () => {
    expect(summarizePendingAttachments([])).toBeNull();
  });

  it("summarizes a single attachment with size and privacy note", () => {
    const summary = summarizePendingAttachments([{ byteSize: 2048 }]);
    expect(summary?.count).toBe(1);
    expect(summary?.totalBytes).toBe(2048);
    expect(summary?.label).toBe("1 个加密文件 · 2 KB");
    expect(summary?.privacyNote).toBe(COMPOSER_PRIVACY_COPY);
  });

  it("sums multiple attachments and ignores negative sizes", () => {
    const summary = summarizePendingAttachments([{ byteSize: 1024 }, { byteSize: 2048 }, { byteSize: -500 }]);
    expect(summary?.count).toBe(3);
    expect(summary?.totalBytes).toBe(3072);
    expect(summary?.label).toBe("3 个加密文件 · 共 3 KB");
  });
});

describe("recipient helpers", () => {
  it("deduplicates recipients by key while preserving first order and sanitizing labels", () => {
    const deduped = dedupeRecipients([
      { key: "muse", label: " Muse ", kind: "assistant" },
      { key: "lin", label: "林溪", kind: "human" },
      { key: "muse", label: "Muse 重复", kind: "assistant" },
      { key: "", label: "无键", kind: "human" },
      { key: "empty", label: "   ", kind: "human" },
    ]);
    expect(deduped).toEqual([
      { key: "muse", label: "Muse", kind: "assistant" },
      { key: "lin", label: "林溪", kind: "human" },
    ]);
  });

  it("describes assistant, human, and all-shortcut pills cleanly", () => {
    expect(describeRecipientPill({ key: "all", label: "全体", kind: "assistant" })).toMatchObject({
      displayText: "给 全体",
      kindLabel: "全体",
      isAllShortcut: true,
      removeAriaLabel: "不再发给 全体",
    });
    expect(describeRecipientPill({ key: "muse", label: "Muse", kind: "assistant" })).toMatchObject({
      displayText: "给 Muse",
      kindLabel: "助手",
      isAllShortcut: false,
    });
    expect(describeRecipientPill({ key: "lin", label: "林溪", kind: "human" })).toMatchObject({
      displayText: "给 林溪",
      kindLabel: "成员",
      isAllShortcut: false,
    });
  });
});

describe("describeComposerDraft", () => {
  it("marks whitespace-only drafts as empty and unsendable without an attachment", () => {
    const summary = describeComposerDraft({ text: "   \n  ", hasAttachment: false });
    expect(summary.isEmpty).toBe(true);
    expect(summary.canSend).toBe(false);
    expect(summary.charCount).toBe(0);
    expect(summary.metaLabel).toBeNull();
  });

  it("allows sending attachment-only drafts", () => {
    const summary = describeComposerDraft({ text: "", hasAttachment: true });
    expect(summary.isEmpty).toBe(true);
    expect(summary.canSend).toBe(true);
  });

  it("counts multiline drafts and normalizes CRLF line endings", () => {
    const summary = describeComposerDraft({ text: "第一行\r\n第二行\r\n第三行", hasAttachment: false });
    expect(summary.lineCount).toBe(3);
    expect(summary.isLong).toBe(false);
    expect(summary.metaLabel).toBe("3 行");
  });

  it("counts Unicode code points accurately for long drafts", () => {
    const text = "你好".repeat(205);
    const summary = describeComposerDraft({ text, hasAttachment: false });
    expect(summary.charCount).toBe(410);
    expect(summary.isLong).toBe(true);
    expect(summary.metaLabel).toBe("1 行 · 410 字");
  });
});

describe("formatComposerHint", () => {
  it("adapts the Enter verb between chat and handoff while keeping Shift+Enter newline hint", () => {
    const chat = formatComposerHint("chat");
    expect(chat.primary).toBe("/ 快捷动作 · @ 喊助手 · Enter 发送");
    expect(chat.secondary).toBe("Shift+Enter 换行");
    expect(chat.combined).toContain("Enter 发送");
    expect(chat.combined).toContain("Shift+Enter 换行");

    const handoff = formatComposerHint("handoff");
    expect(handoff.primary).toBe("/ 快捷动作 · @ 喊助手 · Enter 交办");
    expect(handoff.secondary).toBe("Shift+Enter 换行");
  });
});

describe("planSlashQuickTrigger", () => {
  it("inserts a leading slash when the composer is empty", () => {
    const plan = planSlashQuickTrigger("", 0);
    expect(plan).toEqual({ kind: "open", nextText: "/", nextCursor: 1 });
    expect(parseComposerActionQuery(plan.nextText, plan.nextCursor)?.query).toBe("");
  });

  it("preserves an existing draft by appending a newline before slash", () => {
    const plan = planSlashQuickTrigger("明天讨论定价", 6);
    expect(plan).toEqual({ kind: "open", nextText: "明天讨论定价\n/", nextCursor: 8 });
    expect(plan.nextText.startsWith("明天讨论定价")).toBe(true);
    expect(parseComposerActionQuery(plan.nextText, plan.nextCursor)?.query).toBe("");
  });

  it("does not double the newline if the draft already ends with one", () => {
    const plan = planSlashQuickTrigger("第一行\n", 4);
    expect(plan).toEqual({ kind: "open", nextText: "第一行\n/", nextCursor: 5 });
  });

  it("focuses an active slash query without modifying text", () => {
    const plan = planSlashQuickTrigger("先写一句\n/搜", 7);
    expect(plan).toEqual({ kind: "focus-existing", nextText: "先写一句\n/搜", nextCursor: 7 });
  });
});

describe("computeComposerCapsuleState", () => {
  it("reflects active menu states and mode note", () => {
    expect(computeComposerCapsuleState({
      disabled: false,
      hasMentionMenu: true,
      hasCommandMenu: false,
      intent: "chat",
    })).toEqual({
      mentionActive: true,
      actionsActive: false,
      disabled: false,
      modeNote: "只聊天",
    });

    expect(computeComposerCapsuleState({
      disabled: false,
      hasMentionMenu: false,
      hasCommandMenu: true,
      intent: "handoff",
    })).toEqual({
      mentionActive: false,
      actionsActive: true,
      disabled: false,
      modeNote: "交给助手做",
    });
  });

  it("deactivates both capsules when composer is disabled", () => {
    expect(computeComposerCapsuleState({
      disabled: true,
      hasMentionMenu: true,
      hasCommandMenu: true,
      intent: "chat",
    })).toMatchObject({
      mentionActive: false,
      actionsActive: false,
      disabled: true,
    });
  });

  it("reports neither capsule active when both menus are closed in handoff mode", () => {
    expect(computeComposerCapsuleState({
      disabled: false,
      hasMentionMenu: false,
      hasCommandMenu: false,
      intent: "handoff",
    })).toEqual({
      mentionActive: false,
      actionsActive: false,
      disabled: false,
      modeNote: "交给助手做",
    });
  });
});

describe("composerCapsules additional boundary cases", () => {
  it.each([
    ["photo.heic", "", "image"],
    ["diagram.svg", "", "image"],
    ["lib.rs", "", "code"],
    ["query.sql", "", "code"],
    ["budget.xlsx", "", "document"],
    ["deck.pptx", "", "document"],
    ["bundle.tar.gz", "", "file"],
    ["unknown", "IMAGE/WEBP", "image"],
    ["notes", "TEXT/MARKDOWN", "document"],
  ])("classifies %s (%s) as %s", (fileName, mimeType, expected) => {
    expect(classifyComposerAttachment(fileName, mimeType)).toBe(expected);
  });

  it("formats megabyte totals cleanly in summarizePendingAttachments", () => {
    const summary = summarizePendingAttachments([
      { byteSize: 2 * 1024 * 1024 },
      { byteSize: 1024 * 1024 },
    ]);
    expect(summary?.label).toBe("2 个加密文件 · 共 3 MB");
  });

  it("respects a custom longThreshold in describeComposerDraft", () => {
    expect(describeComposerDraft({ text: "一二三四五六", hasAttachment: false, longThreshold: 5 })).toMatchObject({
      isLong: true,
      metaLabel: "1 行 · 6 字",
    });
    expect(describeComposerDraft({ text: "一二三四", hasAttachment: false, longThreshold: 5 })).toMatchObject({
      isLong: false,
      metaLabel: null,
    });
  });

  it("clamps out-of-range cursor positions in planSlashQuickTrigger", () => {
    expect(planSlashQuickTrigger("草稿内容", -10)).toEqual({
      kind: "open",
      nextText: "草稿内容\n/",
      nextCursor: 6,
    });
    expect(planSlashQuickTrigger("/待办", 99)).toEqual({
      kind: "focus-existing",
      nextText: "/待办",
      nextCursor: 3,
    });
  });

  it("preserves recipient kind metadata after deduplicating", () => {
    const out = dedupeRecipients([
      { key: "h1", label: "王达", kind: "human" },
      { key: "a1", label: "Codex", kind: "assistant" },
      { key: "h1", label: "重复", kind: "assistant" },
    ]);
    expect(out).toEqual([
      { key: "h1", label: "王达", kind: "human" },
      { key: "a1", label: "Codex", kind: "assistant" },
    ]);
  });
});
