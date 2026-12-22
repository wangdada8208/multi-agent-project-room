// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import {
  ATTACHMENT_PREVIEW_LIMITS,
  RECOVERY_DRILL_STEP_IDS,
  SAFE_ATTACHMENT_CATEGORIES,
  UNLOCK_MILESTONE_IDS,
  WORKSTREAM_REVERSIBILITY_LEVELS,
  advanceUnlockMilestoneMonotonic,
  buildAttachmentSummaryCard,
  canSafelyPreviewAttachment,
  classifyAttachmentCategory,
  classifyWorkstreamReversibility,
  describeEncryptedAttachmentTrust,
  describeRecoveryDrillRhythm,
  describeUnlockMilestone,
  formatSafeByteSize,
  formatWorkstreamDurationPlain,
  hasForbiddenEngineeringJargon,
  isSafeOwnKey,
  normalizeHelperIntroSteps,
  normalizePeekSummary,
  normalizeQuickStartSuggestions,
  normalizeRecoveryDrillFlags,
  normalizeUnlockMilestone,
  sanitizeDisplayFileName,
  sanitizePlainUxText,
  summarizeWorkstreamBreadcrumb,
} from "./roomWorkstreamAndAttachmentUx";

async function readSrc(rel: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const source: unknown = fs.readFileSync(`${processLike.cwd()}/src/${rel}`, "utf8");
  if (typeof source !== "string") throw new Error(`could not read ${rel}`);
  return source;
}

describe("isSafeOwnKey & jargon detection", () => {
  it.each(["__proto__", "constructor", "prototype", ""])("rejects unsafe key %j", (key) => {
    expect(isSafeOwnKey(key)).toBe(false);
  });

  it.each(["room-1", "item_a", "测试", "a.b", "0"])("accepts safe key %j", (key) => {
    expect(isSafeOwnKey(key)).toBe(true);
  });

  it.each([
    "XMTP",
    "MCP",
    "Webhook",
    "Hub API",
    "scope",
    "vault",
    "PBKDF2",
    "WASM",
    "MLS",
    "ciphertext",
    "payload",
    "EIP-191",
    "AES-GCM",
    "SHA-256",
    "MIME",
    "diff",
    "hunk",
    "rpc",
    "groupId",
    "0x1234567890abcdef",
    "a".repeat(40),
  ])("detects forbidden engineering jargon token %s", (token) => {
    expect(hasForbiddenEngineeringJargon(`消息里有 ${token} 词`)).toBe(true);
  });

  it.each([
    "",
    "已加密 · 只有房内成员能看",
    "正在整理验收清单",
    "本机先加锁，再进房间",
    "第 2 步，共 4 步",
    "0x12",
  ])("accepts plain language text %j", (text) => {
    expect(hasForbiddenEngineeringJargon(text)).toBe(false);
  });
});

describe("sanitizePlainUxText", () => {
  it("falls back for non-string inputs", () => {
    expect(sanitizePlainUxText(null, "默认文案")).toBe("默认文案");
    expect(sanitizePlainUxText(undefined, "默认文案")).toBe("默认文案");
    expect(sanitizePlainUxText(42, "默认文案")).toBe("默认文案");
    expect(sanitizePlainUxText({}, "默认文案")).toBe("默认文案");
    expect(sanitizePlainUxText([], "默认文案")).toBe("默认文案");
  });

  it("falls back on empty or whitespace-only strings", () => {
    expect(sanitizePlainUxText("", "备用")).toBe("备用");
    expect(sanitizePlainUxText("   \n\t  ", "备用")).toBe("备用");
    expect(sanitizePlainUxText("\u202e\u200b\u0000", "备用")).toBe("备用");
  });

  it("strips control characters and bidi overrides", () => {
    expect(sanitizePlainUxText("你好\u0000\u001f\u202e世界\u200b")).toBe("你好 世界");
  });

  it("strips dangerous URL schemes", () => {
    expect(sanitizePlainUxText("javascript:alert(1)")).not.toMatch(/javascript:/iu);
    expect(sanitizePlainUxText("data:text/html,hi")).not.toMatch(/data:/iu);
    expect(sanitizePlainUxText("vbscript:msgbox(1)")).not.toMatch(/vbscript:/iu);
    expect(sanitizePlainUxText("file:///etc/passwd")).not.toMatch(/file:/iu);
  });

  it("redacts long hex identifiers and hashes", () => {
    expect(sanitizePlainUxText("地址 0x1234567890abcdef")).toContain("已隐藏编号");
    expect(sanitizePlainUxText("地址 0x1234567890abcdef")).not.toContain("0x1234");
    expect(sanitizePlainUxText(`sha ${"f".repeat(64)}`)).toContain("已隐藏编号");
  });

  it("shortens deep POSIX and Windows paths to tail filename", () => {
    expect(sanitizePlainUxText("查看 /home/alice/projects/app/report.pdf")).toContain("…/report.pdf");
    expect(sanitizePlainUxText("查看 C:\\Users\\alice\\docs\\notes.txt")).toContain("…/notes.txt");
  });

  it.each([
    ["XMTP", "加密通道"],
    ["MCP", "助手工具"],
    ["Webhook", "消息提醒"],
    ["Hub API", "连接服务"],
    ["PBKDF2", "口令保护"],
    ["WASM", "本机组件"],
    ["MLS", "群加密"],
    ["vault", "本机保管箱"],
    ["scope", "查看范围"],
    ["ciphertext", "加密内容"],
    ["payload", "消息内容"],
    ["EIP-191", "身份确认"],
    ["AES-GCM", "本机加密"],
    ["SHA-256", "校验码"],
    ["groupId", "房间编号"],
    ["MIME", "文件格式"],
  ])("rewrites jargon %s into plain Chinese %s", (raw, expected) => {
    expect(sanitizePlainUxText(`提示 ${raw} 信息`)).toContain(expected);
    expect(sanitizePlainUxText(`提示 ${raw} 信息`)).not.toMatch(new RegExp(`\\b${raw}\\b`, "iu"));
  });

  it("truncates strictly to maxLength with ellipsis", () => {
    const out = sanitizePlainUxText("一二三四五六七八九十", "", 6);
    expect(out.length).toBeLessThanOrEqual(6);
    expect(out.endsWith("…")).toBe(true);
  });

  it("handles maxLength=1 without appending ellipsis", () => {
    expect(sanitizePlainUxText("你好世界", "", 1)).toBe("你");
  });

  it("clamps invalid maxLength cleanly", () => {
    expect(sanitizePlainUxText("测试文案", "", Number.NaN).length).toBeGreaterThanOrEqual(1);
    expect(sanitizePlainUxText("a".repeat(400), "", 9999).length).toBeLessThanOrEqual(240);
  });

  it("sanitizes fallback itself if fallback contains control chars", () => {
    expect(sanitizePlainUxText(null, "安全\u0000默认")).toBe("安全默认");
  });
});

describe("formatWorkstreamDurationPlain", () => {
  it.each([
    [-1, ""],
    [-10000, ""],
    [Number.NaN, ""],
    [Number.POSITIVE_INFINITY, ""],
    [Number.NEGATIVE_INFINITY, ""],
    [null, ""],
    [undefined, ""],
    ["1000", ""],
    [0, "不到 1 秒"],
    [999, "不到 1 秒"],
    [1000, "1 秒"],
    [59000, "59 秒"],
    [60000, "1 分钟"],
    [90000, "1 分 30 秒"],
    [150000, "2 分 30 秒"],
    [3599000, "59 分 59 秒"],
    [3600000, "1 小时"],
    [3660000, "1 小时 1 分"],
    [7320000, "2 小时 2 分"],
  ])("formats %j as %j", (input, expected) => {
    expect(formatWorkstreamDurationPlain(input)).toBe(expected);
  });
});

describe("classifyWorkstreamReversibility", () => {
  it("exposes all four reversibility levels in canonical order", () => {
    expect(WORKSTREAM_REVERSIBILITY_LEVELS).toEqual([
      "read_only",
      "reversible",
      "needs_confirm",
      "external_impact",
    ]);
  });

  it("forces external_impact when hasExternalAction is true", () => {
    const res = classifyWorkstreamReversibility({ workState: "working", hasExternalAction: true });
    expect(res.level).toBe("external_impact");
    expect(res.requiresApproval).toBe(true);
    expect(res.tone).toBe("danger");
  });

  it.each(["发布到线上", "对外发送邮件", "删除旧记录", "覆盖线上配置", "扣费提醒", "发送给客户"])(
    "escalates blocked hint %j to external_impact",
    (blockerHint) => {
      const res = classifyWorkstreamReversibility({ workState: "blocked", blockerHint });
      expect(res.level).toBe("external_impact");
      expect(res.requiresApproval).toBe(true);
    },
  );

  it("classifies ordinary blocked state as needs_confirm", () => {
    const res = classifyWorkstreamReversibility({ workState: "blocked", blockerHint: "等你选方案 A 或 B" });
    expect(res.level).toBe("needs_confirm");
    expect(res.tone).toBe("amber");
    expect(res.requiresApproval).toBe(true);
  });

  it("classifies review state as reversible without forced approval", () => {
    const res = classifyWorkstreamReversibility({ workState: "review", phaseCode: "awaiting_review" });
    expect(res.level).toBe("reversible");
    expect(res.tone).toBe("jade");
    expect(res.requiresApproval).toBe(false);
  });

  it.each(["analyzing", "testing"])("classifies working phase %s as read_only", (phaseCode) => {
    const res = classifyWorkstreamReversibility({ workState: "working", phaseCode });
    expect(res.level).toBe("read_only");
    expect(res.requiresApproval).toBe(false);
  });

  it("classifies idle state as read_only", () => {
    expect(classifyWorkstreamReversibility({ workState: "idle" }).level).toBe("read_only");
  });

  it("classifies editing working state as reversible", () => {
    expect(classifyWorkstreamReversibility({ workState: "working", phaseCode: "editing" }).level).toBe("reversible");
  });
});

describe("summarizeWorkstreamBreadcrumb", () => {
  it("builds a complete plain-language breadcrumb for a blocked lane", () => {
    const view = summarizeWorkstreamBreadcrumb({
      seatName: "小林",
      workState: "blocked",
      phaseCode: "blocked_input",
      currentAction: "核对 XMTP 方案",
      blockerHint: "等你定范围",
      elapsedMs: 125_000,
    });
    expect(view.safeSeatName).toBe("小林");
    expect(view.statusLabel).toBe("等你拍板");
    expect(view.actionSummary).toContain("加密通道");
    expect(view.elapsedLabel).toBe("2 分 5 秒");
    expect(view.singleLinePill).toBe("等你拍板 · 已 2 分 5 秒");
    expect(view.isBlocked).toBe(true);
    expect(view.canSteerMidTask).toBe(true);
  });

  it("allows mid-task steering for working lanes but not review/idle", () => {
    expect(summarizeWorkstreamBreadcrumb({ seatName: "A", workState: "working" }).canSteerMidTask).toBe(true);
    expect(summarizeWorkstreamBreadcrumb({ seatName: "A", workState: "review" }).canSteerMidTask).toBe(false);
    expect(summarizeWorkstreamBreadcrumb({ seatName: "A", workState: "idle" }).canSteerMidTask).toBe(false);
  });

  it("supplies sensible defaults when seatName or action are missing", () => {
    const blocked = summarizeWorkstreamBreadcrumb({ seatName: "", workState: "blocked" });
    expect(blocked.safeSeatName).toBe("助手");
    expect(blocked.actionSummary).toBe("正在等你补充说明");
    const review = summarizeWorkstreamBreadcrumb({ seatName: null, workState: "review" });
    expect(review.actionSummary).toBe("已整理好结果等你看看");
    const working = summarizeWorkstreamBreadcrumb({ seatName: undefined, workState: "unknown" });
    expect(working.statusLabel).toBe("进行中");
    expect(working.actionSummary).toBe("正在安静处理中");
  });

  it("omits elapsed segment when elapsedMs is invalid", () => {
    const view = summarizeWorkstreamBreadcrumb({ seatName: "阿澈", workState: "working", phaseCode: "editing", elapsedMs: -5 });
    expect(view.elapsedLabel).toBe("");
    expect(view.singleLinePill).toBe("随时可撤回");
  });
});

describe("formatSafeByteSize", () => {
  it.each([
    [0, "0 B"],
    [-1, "0 B"],
    [Number.NaN, "0 B"],
    [Number.POSITIVE_INFINITY, "0 B"],
    ["123", "0 B"],
    [null, "0 B"],
    [512, "512 B"],
    [1023, "1023 B"],
    [1024, "1 KB"],
    [1536, "1.5 KB"],
    [150 * 1024, "150 KB"],
    [1024 * 1024, "1 MB"],
    [3 * 1024 * 1024, "3 MB"],
    [2.5 * 1024 * 1024, "2.5 MB"],
    [1024 * 1024 * 1024, "1 GB"],
    [1.5 * 1024 * 1024 * 1024, "1.5 GB"],
  ])("formats %j as %j", (bytes, expected) => {
    expect(formatSafeByteSize(bytes)).toBe(expected);
  });
});

describe("sanitizeDisplayFileName", () => {
  it.each([
    ["", "未命名附件"],
    ["   ", "未命名附件"],
    [null, "未命名附件"],
    [undefined, "未命名附件"],
    ["__proto__", "未命名附件"],
    ["constructor", "未命名附件"],
    ["prototype", "未命名附件"],
    ["../../../etc/passwd", "etc-passwd"],
    ["..\\..\\secret.txt", "secret.txt"],
    [".hidden", "hidden"],
    ["report\u0000\u202e.pdf", "report.pdf"],
    ["a/b\\c.bin", "a-b-c.bin"],
  ])("sanitizes %j -> %j", (raw, expected) => {
    expect(sanitizeDisplayFileName(raw)).toBe(expected);
  });

  it("preserves extension when truncating long filenames", () => {
    const out = sanitizeDisplayFileName(`${"长".repeat(150)}.pdf`, "附件", 32);
    expect(out.length).toBeLessThanOrEqual(32);
    expect(out.endsWith(".pdf")).toBe(true);
    expect(out).toContain("…");
  });

  it("truncates long extensionless filenames cleanly", () => {
    const out = sanitizeDisplayFileName("a".repeat(200), "附件", 20);
    expect(out.length).toBe(20);
    expect(out.endsWith("…")).toBe(true);
  });

  it("uses custom fallback safely", () => {
    expect(sanitizeDisplayFileName("", "默认文件")).toBe("默认文件");
    expect(sanitizeDisplayFileName("", "")).toBe("未命名附件");
  });
});

describe("classifyAttachmentCategory", () => {
  it("lists all six safe attachment categories", () => {
    expect(SAFE_ATTACHMENT_CATEGORIES).toEqual([
      "image",
      "document",
      "spreadsheet",
      "archive",
      "code_change",
      "other",
    ]);
  });

  it.each([
    ["change.diff", "text/plain", "code_change", "代码变更", "amber"],
    ["fix.patch", "application/octet-stream", "code_change", "代码变更", "amber"],
    ["doc.pdf", "application/pdf", "document", "PDF 文档", "jade"],
    ["photo.png", "image/png", "image", "图片", "jade"],
    ["shot.WEBP", "", "image", "图片", "jade"],
    ["budget.xlsx", "", "spreadsheet", "表格", "neutral"],
    ["rows.csv", "text/csv", "spreadsheet", "表格", "neutral"],
    ["bundle.zip", "application/zip", "archive", "压缩包", "neutral"],
    ["backup.tar.gz", "", "archive", "压缩包", "neutral"],
    ["notes.md", "text/markdown", "document", "文档", "neutral"],
    ["README.txt", "", "document", "文档", "neutral"],
    ["data.bin", "application/octet-stream", "other", "附件", "neutral"],
  ] as const)("classifies %s (%s) as %s/%s", (name, mime, category, label, tone) => {
    const res = classifyAttachmentCategory(name, mime);
    expect(res.category).toBe(category);
    expect(res.label).toBe(label);
    expect(res.iconTone).toBe(tone);
  });

  it("marks PDF distinctly via isPdf", () => {
    expect(classifyAttachmentCategory("a.pdf", "").isPdf).toBe(true);
    expect(classifyAttachmentCategory("a.txt", "application/pdf").isPdf).toBe(true);
    expect(classifyAttachmentCategory("a.md", "text/plain").isPdf).toBe(false);
  });
});

describe("canSafelyPreviewAttachment", () => {
  it.each([
    ["index.html", "text/html"],
    ["evil.svg", "image/svg+xml"],
    ["app.js", "application/javascript"],
    ["run.sh", "application/x-sh"],
    ["setup.exe", "application/x-msdownload"],
    ["script.bat", ""],
    ["mod.mjs", "text/javascript"],
    ["page.htm", ""],
  ])("blocks inline preview for dangerous file %s (%s)", (fileName, mimeType) => {
    const res = canSafelyPreviewAttachment({ fileName, mimeType, byteSize: 128 });
    expect(res.allowed).toBe(false);
    expect(res.mode).toBe("download_only");
    expect(res.reason).toContain("保存原文件");
  });

  it("allows inline preview within safe size budgets", () => {
    expect(canSafelyPreviewAttachment({ fileName: "a.png", mimeType: "image/png", byteSize: ATTACHMENT_PREVIEW_LIMITS.imageBytes }).allowed).toBe(true);
    expect(canSafelyPreviewAttachment({ fileName: "a.pdf", mimeType: "application/pdf", byteSize: ATTACHMENT_PREVIEW_LIMITS.pdfBytes }).allowed).toBe(true);
    expect(canSafelyPreviewAttachment({ fileName: "a.diff", mimeType: "text/plain", byteSize: ATTACHMENT_PREVIEW_LIMITS.textBytes }).allowed).toBe(true);
    expect(canSafelyPreviewAttachment({ fileName: "a.md", mimeType: "text/plain", byteSize: ATTACHMENT_PREVIEW_LIMITS.textBytes }).allowed).toBe(true);
  });

  it("falls back to download_only above safe size budgets", () => {
    expect(canSafelyPreviewAttachment({ fileName: "a.png", mimeType: "image/png", byteSize: ATTACHMENT_PREVIEW_LIMITS.imageBytes + 1 }).allowed).toBe(false);
    expect(canSafelyPreviewAttachment({ fileName: "a.pdf", mimeType: "application/pdf", byteSize: ATTACHMENT_PREVIEW_LIMITS.pdfBytes + 1 }).allowed).toBe(false);
    expect(canSafelyPreviewAttachment({ fileName: "a.diff", mimeType: "text/plain", byteSize: ATTACHMENT_PREVIEW_LIMITS.textBytes + 1 }).allowed).toBe(false);
    expect(canSafelyPreviewAttachment({ fileName: "a.md", mimeType: "text/plain", byteSize: ATTACHMENT_PREVIEW_LIMITS.textBytes + 1 }).allowed).toBe(false);
  });

  it("forces download_only for archives, spreadsheets, and unknown types", () => {
    expect(canSafelyPreviewAttachment({ fileName: "a.zip", mimeType: "application/zip", byteSize: 100 }).mode).toBe("download_only");
    expect(canSafelyPreviewAttachment({ fileName: "a.xlsx", mimeType: "", byteSize: 100 }).mode).toBe("download_only");
    expect(canSafelyPreviewAttachment({ fileName: "a.bin", mimeType: "", byteSize: 100 }).mode).toBe("download_only");
  });

  it("rejects invalid byteSize safely", () => {
    expect(canSafelyPreviewAttachment({ fileName: "a.png", mimeType: "image/png", byteSize: Number.NaN }).allowed).toBe(false);
    expect(canSafelyPreviewAttachment({ fileName: "a.png", mimeType: "image/png", byteSize: -1 }).allowed).toBe(false);
  });
});

describe("describeEncryptedAttachmentTrust & buildAttachmentSummaryCard", () => {
  it("reports plain-language lock reassurance and omits chunk note for small files", () => {
    const trust = describeEncryptedAttachmentTrust({ byteSize: 1024 });
    expect(trust.badge).toBe("本机先加锁，再进房间");
    expect(trust.chunkNote).toBeNull();
    expect(hasForbiddenEngineeringJargon(trust.sendHint)).toBe(false);
    expect(hasForbiddenEngineeringJargon(trust.receiveHint)).toBe(false);
  });

  it("adds chunk reassurance note for large files or explicit chunkCount > 1", () => {
    expect(describeEncryptedAttachmentTrust({ byteSize: ATTACHMENT_PREVIEW_LIMITS.chunkedThresholdBytes }).chunkNote).toContain("分段加密");
    expect(describeEncryptedAttachmentTrust({ byteSize: 100, chunkCount: 4 }).chunkNote).toContain("4 段");
  });

  it("assembles a coherent summary card", () => {
    const card = buildAttachmentSummaryCard({
      fileName: "../../季度汇总.pdf",
      mimeType: "application/pdf",
      byteSize: 2 * 1024 * 1024,
      chunkCount: 3,
    });
    expect(card.displayName).toBe("季度汇总.pdf");
    expect(card.metaLine).toBe("PDF 文档 · 2 MB");
    expect(card.preview.mode).toBe("pdf");
    expect(card.trust.chunkNote).toContain("3 段");
  });
});

describe("first-unlock milestones", () => {
  it("keeps canonical four unlock milestone ids", () => {
    expect(UNLOCK_MILESTONE_IDS).toEqual(["opening", "connecting", "syncing", "ready"]);
  });

  it("normalizes unknown milestone values to opening", () => {
    expect(normalizeUnlockMilestone("bogus")).toBe("opening");
    expect(normalizeUnlockMilestone(null)).toBe("opening");
    expect(normalizeUnlockMilestone("syncing")).toBe("syncing");
  });

  it("advances strictly monotonically", () => {
    expect(advanceUnlockMilestoneMonotonic("opening", "connecting")).toBe("connecting");
    expect(advanceUnlockMilestoneMonotonic("syncing", "connecting")).toBe("syncing");
    expect(advanceUnlockMilestoneMonotonic("ready", "opening")).toBe("ready");
    expect(advanceUnlockMilestoneMonotonic("connecting", "connecting")).toBe("connecting");
  });

  it.each([
    ["opening", 1, 25, true],
    ["connecting", 2, 50, true],
    ["syncing", 3, 75, true],
    ["ready", 4, 100, false],
  ] as const)("describes %s with stepNumber=%d percent=%d retryable=%s", (stage, stepNumber, percent, retryable) => {
    const r = describeUnlockMilestone(stage);
    expect(r.stepNumber).toBe(stepNumber);
    expect(r.percent).toBe(percent);
    expect(r.retryable).toBe(retryable);
    expect(hasForbiddenEngineeringJargon(r.calmNote)).toBe(false);
  });

  it("shows calm slow-network notice and marks retryable when slow", () => {
    const r = describeUnlockMilestone("ready", { slow: true });
    expect(r.retryable).toBe(true);
    expect(r.calmNote).toContain("不用担心");
  });
});

describe("recovery drill rhythm", () => {
  it("keeps canonical four recovery drill step ids", () => {
    expect(RECOVERY_DRILL_STEP_IDS).toEqual(["write", "try", "family", "passed"]);
  });

  it.each([
    [{ saved: false, tried: true, family: true }, { saved: false, tried: false, family: false }],
    [{ saved: true, tried: false, family: true }, { saved: true, tried: false, family: false }],
    [{ saved: true, tried: true, family: false }, { saved: true, tried: true, family: false }],
    [{ saved: true, tried: true, family: true }, { saved: true, tried: true, family: true }],
    [{ saved: "yes", tried: 1, family: {} }, { saved: false, tried: false, family: false }],
  ])("normalizes recovery flags %j -> %j", (input, expected) => {
    expect(normalizeRecoveryDrillFlags(input)).toEqual(expected);
  });

  it("progresses through 0/3 -> 1/3 -> 2/3 -> passed with matching percentages", () => {
    expect(describeRecoveryDrillRhythm({}).percent).toBe(0);
    expect(describeRecoveryDrillRhythm({ saved: true }).percent).toBe(33);
    expect(describeRecoveryDrillRhythm({ saved: true, tried: true }).percent).toBe(67);
    const passed = describeRecoveryDrillRhythm({ saved: true, tried: true, family: true });
    expect(passed.step).toBe("passed");
    expect(passed.percent).toBe(100);
    expect(passed.progressLabel).toBe("全部 3 步已完成");
  });

  it("treats hasPassedRecord as completed regardless of local flags", () => {
    const passed = describeRecoveryDrillRhythm({ hasPassedRecord: true });
    expect(passed.step).toBe("passed");
    expect(passed.completedCount).toBe(3);
  });
});

describe("quick-start, peek summary & helper intro normalization", () => {
  it("deduplicates, sanitizes, and caps quick-start suggestions", () => {
    const items = normalizeQuickStartSuggestions([
      { label: "总结 XMTP", prompt: "帮我总结 MCP 进度" },
      { label: "总结 加密通道" },
      { label: "  ", prompt: "空" },
      { label: "检查风险", prompt: "看看有没有遗漏" },
      { label: "写验收清单" },
      { label: "对比改动" },
    ], { maxItems: 2 });
    expect(items).toHaveLength(2);
    expect(items[0].label).toBe("总结 加密通道");
    expect(items[0].prompt).toBe("帮我总结 助手工具 进度");
    expect(items[1].label).toBe("检查风险");
  });

  it("returns empty array for empty or non-array suggestions", () => {
    expect(normalizeQuickStartSuggestions([])).toEqual([]);
    expect(normalizeQuickStartSuggestions(null as never)).toEqual([]);
  });

  it("redacts everything when peek item is locked", () => {
    const view = normalizePeekSummary({
      who: "秘密成员",
      what: "秘密动作",
      when: "1 分钟前",
      summary: "绝对不能泄漏的摘要",
      riskLabel: "高风险",
      locked: true,
    });
    expect(view.locked).toBe(true);
    expect(view.safeWho).toBe("");
    expect(view.safeWhat).toBe("");
    expect(view.safeSummary).toBeNull();
    expect(view.safeRiskLabel).toBeNull();
    expect(view.canDecide).toBe(false);
  });

  it("classifies high-risk peek labels as danger tone and neutral when absent", () => {
    expect(normalizePeekSummary({ who: "甲", what: "删除房内文件", when: "刚刚", riskLabel: "不可撤回" }).riskTone).toBe("danger");
    expect(normalizePeekSummary({ who: "甲", what: "加入", when: "刚刚", riskLabel: "需房主确认" }).riskTone).toBe("amber");
    expect(normalizePeekSummary({ who: "甲", what: "加入", when: "刚刚" }).riskTone).toBe("neutral");
  });

  it("deduplicates helper intro steps, rejects prototype keys, and clamps durationMs", () => {
    const out = normalizeHelperIntroSteps([
      { id: "__proto__", label: "坏", title: "坏", body: "坏", durationMs: 2000 },
      { id: "discover", label: "发现", title: "找到助手", body: "自动识别 XMTP", durationMs: 100 },
      { id: "discover", label: "重复", title: "重复", body: "重复", durationMs: 5000 },
      { id: "pair", label: "配对", title: "点一下配对", body: "加入房间", durationMs: 999999 },
      { id: "collab", label: "协作", title: "开始协作", body: "一起做事", durationMs: Number.NaN },
    ]);
    expect(out.map((s) => s.id)).toEqual(["discover", "pair", "collab"]);
    expect(out[0].durationMs).toBe(1500);
    expect(out[0].body).toContain("加密通道");
    expect(out[1].durationMs).toBe(15000);
    expect(out[2].durationMs).toBe(4000);
  });
});

describe("Wave 211C component consumption & Direction C CSS hygiene", () => {
  it.each([
    "components/room/AssistantWorkstream.tsx",
    "components/room/AssistantQuickStart.tsx",
    "components/room/ComposerAttachmentDock.tsx",
    "components/room/EncryptedAttachmentMessage.tsx",
    "components/room/EncryptedAttachmentPreview.tsx",
    "components/room/FirstUnlockProgress.tsx",
    "components/PeekDrawer.tsx",
    "components/RecoveryDrill.tsx",
    "components/HelperIntroDemo.tsx",
  ])("%s consumes roomWorkstreamAndAttachmentUx", async (rel) => {
    expect(await readSrc(rel)).toContain("roomWorkstreamAndAttachmentUx");
  });

  it.each([
    "components/room/AssistantWorkstream.css",
    "components/room/Composer.css",
    "components/room/ComposerAttachmentDock.css",
    "components/room/CodeChangeReview.css",
    "components/room/FollowUpBar.css",
    "components/room/InlineDecisionCard.css",
  ])("%s has zero raw hex colors and zero gradients", async (rel) => {
    const css = await readSrc(rel);
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/iu);
  });

  it.each([
    "components/room/AssistantWorkstream.css",
    "components/room/Composer.css",
    "components/room/ComposerAttachmentDock.css",
    "components/room/CodeChangeReview.css",
    "components/room/FollowUpBar.css",
    "components/room/InlineDecisionCard.css",
  ])("%s respects prefers-reduced-motion", async (rel) => {
    expect(await readSrc(rel)).toContain("prefers-reduced-motion: reduce");
  });

  it("keeps mobile touch targets at >= 44px across refined stylesheets", async () => {
    for (const rel of [
      "components/room/AssistantWorkstream.css",
      "components/room/Composer.css",
      "components/room/ComposerAttachmentDock.css",
      "components/room/CodeChangeReview.css",
      "components/room/FollowUpBar.css",
      "components/room/InlineDecisionCard.css",
    ]) {
      expect(await readSrc(rel)).toContain("min-height: 44px");
    }
  });

  it("keeps AssistantWorkstream trust badge semantic styles on Direction C tokens", async () => {
    const css = await readSrc("components/room/AssistantWorkstream.css");
    expect(css).toContain(".wb-assistant-workstream__trust--jade");
    expect(css).toContain(".wb-assistant-workstream__trust--amber");
    expect(css).toContain(".wb-assistant-workstream__trust--danger");
    expect(css).toContain("var(--jade-bg)");
    expect(css).toContain("var(--attn-bg)");
    expect(css).toContain("var(--danger-bg)");
  });

  it("keeps ComposerAttachmentDock card metadata ellipsized without overflowing 390px screens", async () => {
    const css = await readSrc("components/room/ComposerAttachmentDock.css");
    expect(css).toContain(".composer-attachment-dock__card-meta");
    expect(css).toContain("text-overflow: ellipsis");
    expect(css).toContain("white-space: nowrap");
  });

  it("keeps FollowUpBar chips capped to container width with ellipsis", async () => {
    const css = await readSrc("components/room/FollowUpBar.css");
    expect(css).toContain("max-width: 100%");
    expect(css).toContain("text-overflow: ellipsis");
  });

  it("keeps CodeChangeReview chevron transition disabled under reduced motion", async () => {
    const css = await readSrc("components/room/CodeChangeReview.css");
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*?\.code-change-review summary > svg/u);
  });

  it("keeps InlineDecisionCard details toggle transition disabled under reduced motion", async () => {
    const css = await readSrc("components/room/InlineDecisionCard.css");
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*?wb-decision-card__details-toggle/u);
  });

  it("preserves exact formal-anchor lines inside RecoveryDrill and PeekDrawer", async () => {
    const recovery = await readSrc("components/RecoveryDrill.tsx");
    const peek = await readSrc("components/PeekDrawer.tsx");
    expect(recovery).toContain("if (!saved) return;");
    expect(recovery).toContain("if (!tried) return;");
    expect(peek).toContain("if (event.isComposing || event.keyCode === 229) return false;");
  });

  it("preserves exact formal-anchor overflow and ask rules inside AssistantWorkstream", async () => {
    const src = await readSrc("components/room/AssistantWorkstream.tsx");
    expect(src).toContain("const MAX_VISIBLE_LANES = 3;");
    expect(src).toContain('const canAsk = lane.workState === "blocked" || lane.workState === "working";');
    expect(src).toContain("data-reversibility={breadcrumb.reversibility.level}");
  });
});

describe("additional boundary & matrix coverage", () => {
  it.each([
    ["photo.jpg", "image/jpeg", "image"],
    ["pic.jpeg", "", "image"],
    ["anim.gif", "image/gif", "image"],
    ["img.webp", "image/webp", "image"],
    ["hdr.avif", "", "image"],
    ["bmp.bmp", "", "image"],
    ["ios.heic", "", "image"],
    ["sheet.xls", "", "spreadsheet"],
    ["sheet.tsv", "text/tab-separated-values", "spreadsheet"],
    ["calc.ods", "", "spreadsheet"],
    ["nums.numbers", "", "spreadsheet"],
    ["pack.7z", "", "archive"],
    ["pack.rar", "", "archive"],
    ["pack.tgz", "", "archive"],
    ["pack.bz2", "", "archive"],
    ["spec.markdown", "", "document"],
    ["data.json", "application/json", "document"],
    ["run.log", "", "document"],
    ["doc.rtf", "", "document"],
    ["letter.docx", "", "document"],
    ["letter.odt", "", "document"],
  ] as const)("maps %s (%s) to category %s", (name, mime, expected) => {
    expect(classifyAttachmentCategory(name, mime).category).toBe(expected);
  });

  it.each([
    [1, "1 B"],
    [500, "500 B"],
    [1024 * 10, "10 KB"],
    [1024 * 99.5, "99.5 KB"],
    [1024 * 100, "100 KB"],
    [1024 * 1024 * 10, "10 MB"],
    [1024 * 1024 * 100, "100 MB"],
    [1024 * 1024 * 1024 * 2, "2 GB"],
  ] as const)("formats boundary size %d as %s", (size, expected) => {
    expect(formatSafeByteSize(size)).toBe(expected);
  });

  it.each([
    [500, "不到 1 秒"],
    [1001, "1 秒"],
    [30_000, "30 秒"],
    [60_000 * 5, "5 分钟"],
    [60_000 * 5 + 1000, "5 分 1 秒"],
    [3_600_000 * 3, "3 小时"],
    [3_600_000 * 3 + 60_000 * 15, "3 小时 15 分"],
  ] as const)("formats duration boundary %d ms as %s", (ms, expected) => {
    expect(formatWorkstreamDurationPlain(ms)).toBe(expected);
  });

  it("handles mixed case and duplicate slashes in sanitizeDisplayFileName", () => {
    expect(sanitizeDisplayFileName("///a///b\\\\c//d.pdf")).toBe("a-b-c-d.pdf");
    expect(sanitizeDisplayFileName("...leading.txt")).toBe("leading.txt");
  });

  it("keeps quick-start prompt fallback aligned with sanitized label when prompt is omitted", () => {
    const out = normalizeQuickStartSuggestions([{ label: "检查 XMTP 状况" }]);
    expect(out).toEqual([{ label: "检查 加密通道 状况", prompt: "检查 加密通道 状况" }]);
  });

  it("ignores non-object entries in normalizeQuickStartSuggestions", () => {
    const out = normalizeQuickStartSuggestions([
      null as never,
      undefined as never,
      "str" as never,
      { label: "有效建议" },
    ]);
    expect(out).toEqual([{ label: "有效建议", prompt: "有效建议" }]);
  });

  it("sanitizes engineering jargon inside PeekDrawer summary and riskLabel", () => {
    const view = normalizePeekSummary({
      who: "助手 MCP",
      what: "触发 Webhook",
      when: "1 分钟前",
      summary: "涉及 0xabcdef123456 和 vault",
      riskLabel: "对外发布风险",
    });
    expect(view.safeWho).toContain("助手工具");
    expect(view.safeWhat).toContain("消息提醒");
    expect(view.safeSummary).toContain("已隐藏编号");
    expect(view.safeSummary).toContain("本机保管箱");
    expect(view.riskTone).toBe("danger");
  });

  it("ignores null or malformed entries in normalizeHelperIntroSteps", () => {
    const out = normalizeHelperIntroSteps([
      null as never,
      { id: "", label: "空", title: "空", body: "空", durationMs: 3000 },
      { id: "ok", label: "正常", title: "标题", body: "内容", durationMs: 2500 },
    ]);
    expect(out).toEqual([{ id: "ok", label: "正常", title: "标题", body: "内容", durationMs: 2500 }]);
  });
});
