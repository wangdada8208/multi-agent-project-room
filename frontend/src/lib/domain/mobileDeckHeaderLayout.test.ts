import { describe, expect, it } from "vitest";
import {
  classifyAttachmentKind,
  classifyStallSeverity,
  estimateCjkReadableWidth,
  formatAttachmentBytes,
  formatStallDurationZh,
  HEADER_DESKTOP_TARGET_PX,
  HEADER_TOUCH_TARGET_PX,
  isCompactMobileHeaderWidth,
  measureRoomTitleBudgetPx,
  MIN_READABLE_TITLE_PX,
  MOBILE_COMMAND_PRIORITY,
  MOBILE_COMPACT_HEADER_MAX_PX,
  MOBILE_HEADER_LEFT_CHROME_PX,
  MOBILE_HEADER_RIGHT_PAD_PX,
  mobileCommandStatusLabel,
  mobileCommandTone,
  nextDeferredCommandIds,
  normalizeMobileCommandQueue,
  planRoomHeaderActions,
  sanitizeAttachmentHint,
  sanitizeFiniteWidth,
  STALL_BRIEF_MAX_MS,
  STALL_MODERATE_MAX_MS,
  stalledRecoveryGuidance,
  truncateAttachmentFileName,
  type MobileCommandLike,
} from "./mobileDeckHeaderLayout";

function cmd(id: string, kind: MobileCommandLike["kind"], label = `动作-${id}`): MobileCommandLike {
  return { id, kind, label };
}

describe("mobileDeckHeaderLayout constants & tone helpers", () => {
  it("exposes expected mobile compact and touch target thresholds", () => {
    expect(MOBILE_COMPACT_HEADER_MAX_PX).toBe(480);
    expect(HEADER_TOUCH_TARGET_PX).toBe(44);
    expect(HEADER_DESKTOP_TARGET_PX).toBe(40);
    expect(MIN_READABLE_TITLE_PX).toBe(140);
    expect(MOBILE_HEADER_LEFT_CHROME_PX).toBe(48);
    expect(MOBILE_HEADER_RIGHT_PAD_PX).toBe(2);
  });

  it("maps every mobile command kind to its Direction C semantic tone", () => {
    expect(mobileCommandTone("unlock")).toBe("jade");
    expect(mobileCommandTone("review")).toBe("jade");
    expect(mobileCommandTone("blocked")).toBe("attn");
    expect(mobileCommandTone("decide")).toBe("attn");
    expect(mobileCommandTone("reply")).toBe("neutral");
  });

  it("returns plain Chinese status labels with zero engineering jargon", () => {
    const kinds: MobileCommandLike["kind"][] = ["unlock", "blocked", "decide", "review", "reply"];
    expect(kinds.map(mobileCommandStatusLabel)).toEqual([
      "已加密",
      "需要处理",
      "等你拍板",
      "待验收",
      "有新消息",
    ]);
    for (const kind of kinds) {
      expect(mobileCommandStatusLabel(kind)).not.toMatch(/XMTP|AES|SHA|payload|blob|http/iu);
    }
  });

  it("orders command priority deterministically from unlock to reply", () => {
    expect(MOBILE_COMMAND_PRIORITY.unlock).toBeLessThan(MOBILE_COMMAND_PRIORITY.blocked);
    expect(MOBILE_COMMAND_PRIORITY.blocked).toBeLessThan(MOBILE_COMMAND_PRIORITY.decide);
    expect(MOBILE_COMMAND_PRIORITY.decide).toBeLessThan(MOBILE_COMMAND_PRIORITY.review);
    expect(MOBILE_COMMAND_PRIORITY.review).toBeLessThan(MOBILE_COMMAND_PRIORITY.reply);
  });
});

describe("normalizeMobileCommandQueue & deferral cycle", () => {
  it("returns empty queue metadata when there are no actions", () => {
    expect(normalizeMobileCommandQueue([], [], [])).toEqual({
      uniqueVisible: [],
      active: null,
      total: 0,
      remaining: 0,
      queued: false,
      completedCycle: false,
    });
  });

  it("deduplicates repeated IDs and ignores blank IDs", () => {
    const result = normalizeMobileCommandQueue(
      [cmd("", "blocked"), cmd("a", "reply"), cmd("a", "unlock"), cmd("b", "decide")],
      [],
      [],
    );
    expect(result.uniqueVisible.map((item) => item.id)).toEqual(["b", "a"]);
    expect(result.total).toBe(2);
    expect(result.remaining).toBe(1);
    expect(result.queued).toBe(true);
  });

  it("filters out completed items and returns null active when all complete", () => {
    const result = normalizeMobileCommandQueue([cmd("a", "blocked"), cmd("b", "review")], ["a", "b"], []);
    expect(result.active).toBeNull();
    expect(result.total).toBe(0);
    expect(result.queued).toBe(false);
  });

  it("ignores empty strings inside completedIds", () => {
    const result = normalizeMobileCommandQueue([cmd("a", "review")], [""], []);
    expect(result.active?.id).toBe("a");
    expect(result.total).toBe(1);
  });

  it("sorts mixed actions by priority while preserving relative order for ties", () => {
    const result = normalizeMobileCommandQueue(
      [cmd("r1", "reply"), cmd("d1", "decide"), cmd("b1", "blocked"), cmd("u1", "unlock"), cmd("d2", "decide"), cmd("v1", "review")],
      [],
      [],
    );
    expect(result.uniqueVisible.map((item) => item.id)).toEqual(["u1", "b1", "d1", "d2", "v1", "r1"]);
  });

  it("picks the first non-deferred action", () => {
    const result = normalizeMobileCommandQueue(
      [cmd("u1", "unlock"), cmd("b1", "blocked"), cmd("d1", "decide")],
      [],
      ["u1"],
    );
    expect(result.active?.id).toBe("b1");
    expect(result.completedCycle).toBe(false);
  });

  it("flags completedCycle when every visible action is deferred", () => {
    const result = normalizeMobileCommandQueue(
      [cmd("u1", "unlock"), cmd("b1", "blocked")],
      [],
      ["u1", "b1"],
    );
    expect(result.completedCycle).toBe(true);
    expect(result.active?.id).toBe("u1");
  });

  it("ignores stale deferred IDs not present in visible items", () => {
    const result = normalizeMobileCommandQueue([cmd("a", "review")], [], ["ghost-1", "ghost-2"]);
    expect(result.completedCycle).toBe(false);
    expect(result.active?.id).toBe("a");
  });

  it("cycles deferral deterministically and resets on full loop", () => {
    expect(nextDeferredCommandIds(["a", "b", "c"], [], "a")).toEqual(["a"]);
    expect(nextDeferredCommandIds(["a", "b", "c"], ["a"], "b")).toEqual(["a", "b"]);
    expect(nextDeferredCommandIds(["a", "b", "c"], ["a", "b"], "c")).toEqual([]);
  });

  it("returns empty deferral for single-item or unknown activeId", () => {
    expect(nextDeferredCommandIds(["only"], [], "only")).toEqual([]);
    expect(nextDeferredCommandIds(["a", "b"], ["a"], "missing")).toEqual([]);
    expect(nextDeferredCommandIds([], [], "a")).toEqual([]);
  });

  it("resets stale full deferral set before adding the new activeId", () => {
    expect(nextDeferredCommandIds(["a", "b", "c"], ["a", "b", "c"], "a")).toEqual(["a"]);
  });

  it("deduplicates duplicate IDs inside visibleIds during deferral calculation", () => {
    expect(nextDeferredCommandIds(["a", "a", "b"], [], "a")).toEqual(["a"]);
    expect(nextDeferredCommandIds(["a", "a", "b"], ["a"], "b")).toEqual([]);
  });
});

describe("viewport header budget & action collapse planning", () => {
  it("sanitizes invalid, negative, NaN, and Infinity widths", () => {
    expect(sanitizeFiniteWidth(NaN)).toBe(0);
    expect(sanitizeFiniteWidth(Infinity)).toBe(0);
    expect(sanitizeFiniteWidth(-390)).toBe(0);
    expect(sanitizeFiniteWidth(390.4)).toBe(390);
    expect(sanitizeFiniteWidth(390.6)).toBe(391);
  });

  it("detects compact mobile header width accurately around 480px boundary", () => {
    expect(isCompactMobileHeaderWidth(320)).toBe(true);
    expect(isCompactMobileHeaderWidth(390)).toBe(true);
    expect(isCompactMobileHeaderWidth(480)).toBe(true);
    expect(isCompactMobileHeaderWidth(481)).toBe(false);
    expect(isCompactMobileHeaderWidth(767)).toBe(false);
    expect(isCompactMobileHeaderWidth(1440)).toBe(false);
    expect(isCompactMobileHeaderWidth(0)).toBe(false);
    expect(isCompactMobileHeaderWidth(NaN)).toBe(false);
  });

  it("estimates readable CJK, ASCII, and middle-dot widths", () => {
    expect(estimateCjkReadableWidth("")).toBe(0);
    expect(estimateCjkReadableWidth("发布冲刺 · 登录修复", 15)).toBeGreaterThanOrEqual(120);
    expect(estimateCjkReadableWidth("发布冲刺 · 登录修复", 15)).toBeLessThanOrEqual(160);
    expect(estimateCjkReadableWidth("abc", 15)).toBeLessThan(estimateCjkReadableWidth("中文啊", 15));
    expect(estimateCjkReadableWidth("测试", NaN)).toBe(30);
    expect(estimateCjkReadableWidth("测试", -5)).toBe(30);
  });

  it("measures title budget without returning negative numbers", () => {
    expect(measureRoomTitleBudgetPx(390, [44, 44, 44])).toBe(208);
    expect(measureRoomTitleBudgetPx(320, [44, 44, 44])).toBe(138);
    expect(measureRoomTitleBudgetPx(120, [44, 44, 44])).toBe(0);
    expect(measureRoomTitleBudgetPx(390, [NaN, -10, 44], -20, NaN)).toBe(346);
  });

  it("collapses secondary actions on 390px phone so room title gets >= 200px", () => {
    const plan = planRoomHeaderActions({
      viewportWidth: 390,
      hasChecklist: true,
      hasQuietControl: true,
      hasMembers: true,
      hasInvite: true,
    });
    expect(plan.compact).toBe(true);
    expect(plan.visibleIds).toEqual(["search", "overflow", "inspector"]);
    expect(plan.overflowIds).toEqual(["members", "invite", "checklist", "quiet"]);
    expect(plan.reservedRightPx).toBe(132);
    expect(plan.titleBudgetPx).toBe(208);
    expect(plan.titleBudgetPx).toBeGreaterThanOrEqual(estimateCjkReadableWidth("发布冲刺 · 登录修复", 15));
  });

  it("omits overflow button on compact phones when no secondary actions exist", () => {
    const plan = planRoomHeaderActions({
      viewportWidth: 390,
      hasChecklist: false,
      hasQuietControl: false,
      hasMembers: false,
      hasInvite: false,
    });
    expect(plan.visibleIds).toEqual(["search", "inspector"]);
    expect(plan.overflowIds).toEqual([]);
    expect(plan.titleBudgetPx).toBe(252);
  });

  it("keeps full action set visible at 768px tablet and 1440px desktop", () => {
    const tablet = planRoomHeaderActions({
      viewportWidth: 768,
      hasChecklist: true,
      hasQuietControl: true,
      hasNotify: true,
    });
    expect(tablet.compact).toBe(false);
    expect(tablet.overflowIds).toEqual([]);
    expect(tablet.visibleIds).toEqual(["members", "search", "notify", "invite", "checklist", "quiet", "inspector"]);
    expect(tablet.titleBudgetPx).toBeGreaterThan(250);

    const desktop = planRoomHeaderActions({
      viewportWidth: 1440,
      hasChecklist: true,
      hasQuietControl: true,
      hasNotify: true,
    });
    expect(desktop.titleBudgetPx).toBeGreaterThan(900);
  });

  it("keeps touch-sized layout between 481px and 767px without notify button", () => {
    const mid = planRoomHeaderActions({
      viewportWidth: 640,
      hasChecklist: true,
      hasQuietControl: true,
      hasNotify: true,
    });
    expect(mid.compact).toBe(false);
    expect(mid.visibleIds).not.toContain("notify");
    expect(mid.visibleIds).toContain("members");
    expect(mid.visibleIds).toContain("invite");
    expect(mid.visibleIds).toContain("checklist");
    expect(mid.visibleIds).toContain("quiet");
  });

  it("handles 320px minimum phone width with search, overflow, and inspector", () => {
    const tiny = planRoomHeaderActions({ viewportWidth: 320, hasChecklist: true, hasQuietControl: true });
    expect(tiny.compact).toBe(true);
    expect(tiny.visibleIds).toEqual(["search", "overflow", "inspector"]);
    expect(tiny.titleBudgetPx).toBe(138);
  });

  it("sanitizes invalid checklist label width safely", () => {
    const plan = planRoomHeaderActions({
      viewportWidth: 1024,
      hasChecklist: true,
      checklistLabelWidthPx: NaN,
    });
    expect(plan.titleBudgetPx).toBeGreaterThan(600);
  });

  it("verifies 390px compact header never overlaps with 12-char Chinese room title", () => {
    const titleWidth = estimateCjkReadableWidth("发布冲刺 · 登录修复", 15);
    const plan = planRoomHeaderActions({ viewportWidth: 390, hasChecklist: true, hasQuietControl: true });
    expect(plan.titleBudgetPx - titleWidth).toBeGreaterThanOrEqual(40);
  });

  it("keeps total accounted width equal to viewport width across standard breakpoints", () => {
    for (const width of [320, 375, 390, 414, 480, 640, 767, 768, 1024, 1280, 1440]) {
      const plan = planRoomHeaderActions({ viewportWidth: width, hasChecklist: true, hasQuietControl: true, hasNotify: true });
      const leftPad = width <= 767 ? MOBILE_HEADER_LEFT_CHROME_PX : 28;
      const rightPad = width <= 767 ? MOBILE_HEADER_RIGHT_PAD_PX : 16;
      expect(leftPad + rightPad + plan.reservedRightPx + plan.titleBudgetPx).toBe(width);
    }
  });
});

describe("stalled recovery thresholds & plain-language guidance", () => {
  it("classifies brief, moderate, and extended boundaries accurately", () => {
    expect(classifyStallSeverity(-100)).toBe("brief");
    expect(classifyStallSeverity(NaN)).toBe("brief");
    expect(classifyStallSeverity(0)).toBe("brief");
    expect(classifyStallSeverity(STALL_BRIEF_MAX_MS - 1)).toBe("brief");
    expect(classifyStallSeverity(STALL_BRIEF_MAX_MS)).toBe("moderate");
    expect(classifyStallSeverity(STALL_MODERATE_MAX_MS - 1)).toBe("moderate");
    expect(classifyStallSeverity(STALL_MODERATE_MAX_MS)).toBe("extended");
    expect(classifyStallSeverity(3_600_000)).toBe("extended");
  });

  it("formats stall durations in calm natural Chinese", () => {
    expect(formatStallDurationZh(NaN)).toBe("刚刚");
    expect(formatStallDurationZh(0)).toBe("刚刚");
    expect(formatStallDurationZh(-5_000)).toBe("刚刚");
    expect(formatStallDurationZh(500)).toBe("已停 1 秒");
    expect(formatStallDurationZh(12_000)).toBe("已停 12 秒");
    expect(formatStallDurationZh(59_999)).toBe("已停 59 秒");
    expect(formatStallDurationZh(60_000)).toBe("已停 1 分钟");
    expect(formatStallDurationZh(180_000)).toBe("已停 3 分钟");
    expect(formatStallDurationZh(3_600_000)).toBe("已停 1 小时");
    expect(formatStallDurationZh(4_500_000)).toBe("已停 1 小时 15 分钟");
  });

  it("returns sanitized, jargon-free guidance for each severity level", () => {
    const brief = stalledRecoveryGuidance(10_000, "小\u202e林");
    expect(brief.severity).toBe("brief");
    expect(brief.tone).toBe("neutral");
    expect(brief.headline).toContain("小林");
    expect(brief.headline).not.toContain("\u202e");

    const moderate = stalledRecoveryGuidance(180_000, "   ");
    expect(moderate.severity).toBe("moderate");
    expect(moderate.tone).toBe("attn");
    expect(moderate.headline).toContain("已停 3 分钟");

    const extended = stalledRecoveryGuidance(420_000, "Codex");
    expect(extended.severity).toBe("extended");
    expect(extended.tone).toBe("attn");
    expect(extended.headline).toContain("已停 7 分钟");

    for (const g of [brief, moderate, extended]) {
      expect(`${g.headline} ${g.detail}`).not.toMatch(/崩溃|致命|crash|fatal|HTTP 500|stack|exception/iu);
    }
  });
});

describe("encrypted attachment formatting, classification & truncation", () => {
  it("formats byte sizes safely across B, KB, MB, GB, and invalid inputs", () => {
    expect(formatAttachmentBytes(NaN)).toBe("0 B");
    expect(formatAttachmentBytes(-42)).toBe("0 B");
    expect(formatAttachmentBytes(Infinity)).toBe("0 B");
    expect(formatAttachmentBytes(0)).toBe("0 B");
    expect(formatAttachmentBytes(512)).toBe("512 B");
    expect(formatAttachmentBytes(1023)).toBe("1023 B");
    expect(formatAttachmentBytes(1024)).toBe("1 KB");
    expect(formatAttachmentBytes(1536)).toBe("1.5 KB");
    expect(formatAttachmentBytes(150 * 1024)).toBe("150 KB");
    expect(formatAttachmentBytes(1024 * 1024)).toBe("1 MB");
    expect(formatAttachmentBytes(2.5 * 1024 * 1024)).toBe("2.5 MB");
    expect(formatAttachmentBytes(250 * 1024 * 1024)).toBe("250 MB");
    expect(formatAttachmentBytes(3 * 1024 * 1024 * 1024)).toBe("3 GB");
  });

  it("classifies image, pdf, code patch, document, and generic files by MIME or extension", () => {
    expect(classifyAttachmentKind("image/png", "shot.bin")).toBe("image");
    expect(classifyAttachmentKind("application/octet-stream", "photo.JPG")).toBe("image");
    expect(classifyAttachmentKind("application/octet-stream", "ui.webp")).toBe("image");
    expect(classifyAttachmentKind("application/pdf", "doc.bin")).toBe("pdf");
    expect(classifyAttachmentKind("", "report.PDF")).toBe("pdf");
    expect(classifyAttachmentKind("text/plain", "fix.patch")).toBe("code_patch");
    expect(classifyAttachmentKind("text/x-diff", "changes.txt")).toBe("code_patch");
    expect(classifyAttachmentKind("text/plain", "notes.txt")).toBe("document");
    expect(classifyAttachmentKind("", "readme.md")).toBe("document");
    expect(classifyAttachmentKind("application/octet-stream", "archive.bin")).toBe("file");
    expect(classifyAttachmentKind("", "")).toBe("file");
  });

  it("strips control/bidi characters and collapses whitespace", () => {
    expect(sanitizeAttachmentHint("  hello\u0000\u202e\n\tworld  ")).toBe("helloworld".replace("helloworld", "hello world"));
    expect(sanitizeAttachmentHint("\u2066\u2067\u2069   ")).toBe("");
    expect(sanitizeAttachmentHint("a\r\n  b\tc")).toBe("a b c");
  });

  it("truncates long filenames while preserving short extensions", () => {
    expect(truncateAttachmentFileName("", 20)).toBe("未命名附件");
    expect(truncateAttachmentFileName("   ", 20)).toBe("未命名附件");
    expect(truncateAttachmentFileName("短文件.pdf", 20)).toBe("短文件.pdf");
    expect(truncateAttachmentFileName("a/b\\c.pdf", 20)).toBe("a-b-c.pdf");
    const longPdf = `${"需求评审纪要".repeat(10)}.pdf`;
    const truncated = truncateAttachmentFileName(longPdf, 18);
    expect(truncated.endsWith(".pdf")).toBe(true);
    expect(truncated.includes("…")).toBe(true);
    expect(Array.from(truncated).length).toBeLessThanOrEqual(18);
  });

  it("truncates without keeping excessively long extensions", () => {
    const weird = "prefix." + "x".repeat(30);
    const truncated = truncateAttachmentFileName(weird, 16);
    expect(truncated.endsWith("…")).toBe(true);
    expect(Array.from(truncated).length).toBe(16);
  });

  it("strips bidi overrides inside truncated filenames", () => {
    const bidi = `报告\u202egnp.${"长".repeat(30)}.pdf`;
    const truncated = truncateAttachmentFileName(bidi, 16);
    expect(truncated).not.toContain("\u202e");
    expect(truncated.endsWith(".pdf")).toBe(true);
  });

  it("handles emoji surrogate pairs safely when truncating filenames", () => {
    const emojiName = `${"📄".repeat(20)}.pdf`;
    const truncated = truncateAttachmentFileName(emojiName, 14);
    expect(truncated.endsWith(".pdf")).toBe(true);
    expect(Array.from(truncated).length).toBeLessThanOrEqual(14);
    expect(truncated).not.toMatch(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/u);
  });

  it("falls back to default maxChars when invalid", () => {
    const longName = `${"测".repeat(40)}.txt`;
    expect(Array.from(truncateAttachmentFileName(longName, NaN)).length).toBeLessThanOrEqual(28);
    expect(Array.from(truncateAttachmentFileName(longName, 2)).length).toBeLessThanOrEqual(28);
  });
});

describe("extended viewport, byte, classification, and queue matrices", () => {
  it.each([
    [320, true, 138],
    [360, true, 178],
    [375, true, 193],
    [390, true, 208],
    [412, true, 230],
    [430, true, 248],
    [480, true, 298],
  ])("computes compact header title budget for %ipx phone", (width, expectedCompact, expectedBudget) => {
    const plan = planRoomHeaderActions({ viewportWidth: width, hasChecklist: true, hasQuietControl: true });
    expect(plan.compact).toBe(expectedCompact);
    expect(plan.titleBudgetPx).toBe(expectedBudget);
  });

  it.each([
    [0, "0 B"],
    [1, "1 B"],
    [500, "500 B"],
    [1024, "1 KB"],
    [2048, "2 KB"],
    [5120, "5 KB"],
    [102400, "100 KB"],
    [1048576, "1 MB"],
    [5242880, "5 MB"],
    [104857600, "100 MB"],
    [1073741824, "1 GB"],
    [2147483648, "2 GB"],
  ])("formats %i bytes as %s", (bytes, expected) => {
    expect(formatAttachmentBytes(bytes)).toBe(expected);
  });

  it.each([
    ["image/png", "a.bin", "image"],
    ["image/jpeg", "b.bin", "image"],
    ["image/gif", "c.bin", "image"],
    ["image/webp", "d.bin", "image"],
    ["", "shot.png", "image"],
    ["", "pic.jpeg", "image"],
    ["", "anim.gif", "image"],
    ["application/pdf", "x.bin", "pdf"],
    ["", "summary.pdf", "pdf"],
    ["text/x-patch", "a.txt", "code_patch"],
    ["text/x-diff", "b.txt", "code_patch"],
    ["", "fix.patch", "code_patch"],
    ["", "change.diff", "code_patch"],
    ["text/plain", "notes.txt", "document"],
    ["text/markdown", "doc.md", "document"],
    ["", "config.yaml", "document"],
    ["", "schema.json", "document"],
    ["application/zip", "bundle.zip", "file"],
  ])("classifies (%s, %s) as %s", (mime, fileName, expected) => {
    expect(classifyAttachmentKind(mime, fileName)).toBe(expected);
  });

  it.each([
    [0, "brief", "neutral"],
    [15_000, "brief", "neutral"],
    [89_999, "brief", "neutral"],
    [90_000, "moderate", "attn"],
    [180_000, "moderate", "attn"],
    [299_999, "moderate", "attn"],
    [300_000, "extended", "attn"],
    [600_000, "extended", "attn"],
    [3_600_000, "extended", "attn"],
  ])("grades %ims elapsed as %s (%s)", (ms, severity, tone) => {
    expect(classifyStallSeverity(ms)).toBe(severity);
    expect(stalledRecoveryGuidance(ms, "助手").tone).toBe(tone);
  });

  it.each([
    ["unlock", "jade", "已加密"],
    ["review", "jade", "待验收"],
    ["blocked", "attn", "需要处理"],
    ["decide", "attn", "等你拍板"],
    ["reply", "neutral", "有新消息"],
  ] as const)("maps %s to tone %s and status %s", (kind, tone, status) => {
    expect(mobileCommandTone(kind)).toBe(tone);
    expect(mobileCommandStatusLabel(kind)).toBe(status);
  });

  it("handles overflow menu subset combinations cleanly on compact phones", () => {
    const subsets = [
      { hasMembers: true, hasInvite: false, hasChecklist: false, hasQuietControl: false, expected: ["members"] },
      { hasMembers: false, hasInvite: true, hasChecklist: false, hasQuietControl: false, expected: ["invite"] },
      { hasMembers: false, hasInvite: false, hasChecklist: true, hasQuietControl: false, expected: ["checklist"] },
      { hasMembers: false, hasInvite: false, hasChecklist: false, hasQuietControl: true, expected: ["quiet"] },
    ];
    for (const s of subsets) {
      const plan = planRoomHeaderActions({
        viewportWidth: 390,
        hasMembers: s.hasMembers,
        hasInvite: s.hasInvite,
        hasChecklist: s.hasChecklist,
        hasQuietControl: s.hasQuietControl,
      });
      expect(plan.overflowIds).toEqual(s.expected);
      expect(plan.visibleIds).toEqual(["search", "overflow", "inspector"]);
      expect(plan.titleBudgetPx).toBe(208);
    }
  });
});
