import { describe, expect, it } from "vitest";
import {
  ATTACHMENT_CARD_TRUST_LABEL,
  ATTACHMENT_CHUNKED_HINT,
  ATTACHMENT_TRUST_LABEL,
  CHUNKED_ATTACHMENT_HINT_THRESHOLD_BYTES,
  classifySafeAttachmentType,
  classifyStallRecovery,
  computeChecklistProgress,
  formatAttachmentMetaLine,
  formatChunkedAttachmentHint,
  formatReassuranceSummary,
  formatSafeAttachmentSize,
  formatStallDurationLabel,
  mapWorkstreamStateToPresencePhase,
  normalizePresencePhase,
  PRESENCE_PHASE_LABELS,
  sanitizePresenceText,
  sanitizeSafeFileName,
  selectVisibleMobileCommands,
  summarizeAssistantPresence,
  translatePresencePhase,
} from "./messageStreamPresence";

describe("messageStreamPresence: phase translation and summary", () => {
  it("translates all canonical phases to calm plain Chinese", () => {
    expect(PRESENCE_PHASE_LABELS).toEqual({
      waiting_approval: "等你拍板",
      stalled: "卡住了",
      completed: "刚做好，等你验收",
      running: "正在干活",
      idle: "待命",
    });
    expect(translatePresencePhase("running")).toBe("正在干活");
    expect(translatePresencePhase("waiting_approval")).toBe("等你拍板");
    expect(translatePresencePhase("stalled")).toBe("卡住了");
    expect(translatePresencePhase("completed")).toBe("刚做好，等你验收");
    expect(translatePresencePhase("idle")).toBe("待命");
  });

  it("normalizes legacy aliases and rejects unknown or prototype keys safely", () => {
    expect(normalizePresencePhase("working")).toBe("running");
    expect(normalizePresencePhase("editing")).toBe("running");
    expect(normalizePresencePhase("analyzing")).toBe("running");
    expect(normalizePresencePhase("blocked_input")).toBe("waiting_approval");
    expect(normalizePresencePhase("blocked")).toBe("waiting_approval");
    expect(normalizePresencePhase("timeout")).toBe("stalled");
    expect(normalizePresencePhase("awaiting_review")).toBe("completed");
    expect(normalizePresencePhase("needs_review")).toBe("completed");
    expect(normalizePresencePhase("toString")).toBe("idle");
    expect(normalizePresencePhase("__proto__")).toBe("idle");
    expect(normalizePresencePhase(null)).toBe("idle");
    expect(normalizePresencePhase(undefined)).toBe("idle");
    expect(normalizePresencePhase("")).toBe("idle");
  });

  it("maps workstream state and stalled flag cleanly", () => {
    expect(mapWorkstreamStateToPresencePhase("working", true)).toBe("stalled");
    expect(mapWorkstreamStateToPresencePhase("review", false)).toBe("completed");
    expect(mapWorkstreamStateToPresencePhase("blocked", false)).toBe("waiting_approval");
    expect(mapWorkstreamStateToPresencePhase("idle", false)).toBe("idle");
  });

  it("strips control characters, bidi overrides, and internal code tokens", () => {
    expect(sanitizePresenceText("  整理\u0000验收\u202e清单  awaiting_review\n")).toBe("整理 验收 清单");
    expect(sanitizePresenceText("\u0007\u001b  ", "默认值")).toBe("默认值");
    expect(sanitizePresenceText(42, "备用")).toBe("备用");
    expect(sanitizePresenceText("一二三四五六七八九十", "", 5)).toBe("一二三四五");
  });

  it("deduplicates by seatId preferring higher priority then newer timestamp", () => {
    const result = summarizeAssistantPresence([
      { seatId: "a", label: "小林", phase: "running", updatedAtMs: 100 },
      { seatId: "a", label: "小林", phase: "waiting_approval", updatedAtMs: 50 },
      { seatId: "b", label: "阿澈", phase: "completed", updatedAtMs: 10 },
      { seatId: "b", label: "阿澈新版", phase: "completed", updatedAtMs: 90 },
      { seatId: "c", label: "待命助手", phase: "idle", updatedAtMs: 200 },
    ], { maxVisible: 2 });

    expect(result.active.map((row) => row.seatId)).toEqual(["a", "b"]);
    expect(result.active[0]?.phase).toBe("waiting_approval");
    expect(result.active[1]?.label).toBe("阿澈新版");
    expect(result.visible).toHaveLength(2);
    expect(result.overflowCount).toBe(0);
    expect(result.counts.idle).toBe(1);
    expect(result.summaryText).toBe("1 位等你拍板 · 1 位刚做好，等你验收");
  });

  it("sorts active assistants deterministically and reports overflow count", () => {
    const result = summarizeAssistantPresence([
      { seatId: "s-run", label: "运行", phase: "running", updatedAtMs: 100 },
      { seatId: "s-done", label: "完成", phase: "completed", updatedAtMs: 50 },
      { seatId: "s-stuck", label: "卡住", phase: "stalled", updatedAtMs: 20 },
      { seatId: "s-wait", label: "拍板", phase: "waiting_approval", updatedAtMs: 10 },
    ], { maxVisible: 2 });

    expect(result.active.map((row) => row.seatId)).toEqual(["s-wait", "s-stuck", "s-done", "s-run"]);
    expect(result.visible.map((row) => row.seatId)).toEqual(["s-wait", "s-stuck"]);
    expect(result.overflowCount).toBe(2);
    expect(result.summaryText).toBe("1 位等你拍板 · 1 位卡住了 · 1 位刚做好，等你验收 · 1 位正在干活");
  });

  it("returns empty summary when all assistants are idle or invalid", () => {
    const result = summarizeAssistantPresence([
      { seatId: "", label: "空ID", phase: "running" },
      { seatId: "idle-1", label: "休息中", phase: "idle" },
    ]);
    expect(result.active).toEqual([]);
    expect(result.visible).toEqual([]);
    expect(result.overflowCount).toBe(0);
    expect(result.summaryText).toBe("");
  });

  it("falls back gracefully for missing labels and invalid timestamps", () => {
    const result = summarizeAssistantPresence([
      { seatId: "x", label: "  \u0000  ", phase: "running", updatedAtMs: Number.NaN },
      { seatId: "y", label: "小林", phase: "running", updatedAtMs: -50 },
    ], { maxVisible: Number.NaN });
    expect(result.active[0]?.label).toBe("未命名助手");
    expect(result.active[0]?.updatedAtMs).toBe(0);
    expect(result.visible).toHaveLength(2);
  });

  it("handles maxVisible = 0 cleanly without dropping counts", () => {
    const result = summarizeAssistantPresence([
      { seatId: "a", label: "甲", phase: "running" },
    ], { maxVisible: 0 });
    expect(result.visible).toEqual([]);
    expect(result.overflowCount).toBe(1);
    expect(result.counts.running).toBe(1);
  });
});

describe("messageStreamPresence: encrypted attachment metadata", () => {
  it("formats attachment byte sizes safely including boundary and invalid inputs", () => {
    expect(formatSafeAttachmentSize(0)).toBe("0 B");
    expect(formatSafeAttachmentSize(820)).toBe("820 B");
    expect(formatSafeAttachmentSize(1536)).toBe("1.5 KB");
    expect(formatSafeAttachmentSize(256 * 1024)).toBe("256 KB");
    expect(formatSafeAttachmentSize(2.5 * 1024 * 1024)).toBe("2.5 MB");
    expect(formatSafeAttachmentSize(1.2 * 1024 * 1024 * 1024)).toBe("1.2 GB");
    expect(formatSafeAttachmentSize(-1)).toBe("大小未知");
    expect(formatSafeAttachmentSize(Number.NaN)).toBe("大小未知");
    expect(formatSafeAttachmentSize(Number.POSITIVE_INFINITY)).toBe("大小未知");
    expect(formatSafeAttachmentSize("1024")).toBe("大小未知");
  });

  it("classifies file types without leaking raw MIME strings", () => {
    expect(classifySafeAttachmentType("fix.patch", "text/plain")).toEqual({ kind: "code_patch", label: "代码变更" });
    expect(classifySafeAttachmentType("fix.diff", "application/octet-stream")).toEqual({ kind: "code_patch", label: "代码变更" });
    expect(classifySafeAttachmentType("photo.webp", "application/octet-stream")).toEqual({ kind: "image", label: "图片" });
    expect(classifySafeAttachmentType("pic", "image/png")).toEqual({ kind: "image", label: "图片" });
    expect(classifySafeAttachmentType("spec.pdf", "application/octet-stream")).toEqual({ kind: "pdf", label: "PDF 文档" });
    expect(classifySafeAttachmentType("notes.md", "")).toEqual({ kind: "document", label: "文档" });
    expect(classifySafeAttachmentType("archive.bin", "application/x-unknown")).toEqual({ kind: "file", label: "附件" });
  });

  it("sanitizes path traversal, separators, and control characters from filenames", () => {
    expect(sanitizeSafeFileName("../../secret.pdf")).toBe("secret.pdf");
    expect(sanitizeSafeFileName("dir/sub\\file\u0000.txt")).toBe("dir-sub-file-.txt");
    expect(sanitizeSafeFileName("...   ")).toBe("附件");
    expect(sanitizeSafeFileName("", "未命名附件")).toBe("未命名附件");
    expect(sanitizeSafeFileName(null, "未命名附件")).toBe("未命名附件");
    expect(sanitizeSafeFileName("a".repeat(200)).length).toBe(120);
  });

  it("returns chunked hint only when byte size meets threshold", () => {
    expect(formatChunkedAttachmentHint(CHUNKED_ATTACHMENT_HINT_THRESHOLD_BYTES - 1)).toBeNull();
    expect(formatChunkedAttachmentHint(CHUNKED_ATTACHMENT_HINT_THRESHOLD_BYTES)).toBe(ATTACHMENT_CHUNKED_HINT);
    expect(formatChunkedAttachmentHint(Number.NaN)).toBeNull();
    expect(formatChunkedAttachmentHint(-500)).toBeNull();
    expect(formatChunkedAttachmentHint(100, 100)).toBe(ATTACHMENT_CHUNKED_HINT);
  });

  it("assembles complete trust-labeled attachment meta line", () => {
    const meta = formatAttachmentMetaLine({
      fileName: "../report.pdf",
      mimeType: "application/pdf",
      byteSize: 3 * 1024 * 1024,
    });
    expect(meta.kind).toBe("pdf");
    expect(meta.typeLabel).toBe("PDF 文档");
    expect(meta.sizeLabel).toBe("3 MB");
    expect(meta.safeFileName).toBe("report.pdf");
    expect(meta.metaLine).toBe("PDF 文档 · 3 MB");
    expect(meta.chunkHint).toBe(ATTACHMENT_CHUNKED_HINT);
    expect(meta.trustLabel).toBe(ATTACHMENT_TRUST_LABEL);
    expect(meta.cardTrustLabel).toBe(ATTACHMENT_CARD_TRUST_LABEL);
  });

  it("strips control characters before checking extension", () => {
    expect(classifySafeAttachmentType("review.patch\u0000", "text/plain").label).toBe("代码变更");
  });
});

describe("messageStreamPresence: stall recovery and reassurance", () => {
  it("formats stall durations across seconds, minutes, hours, and days", () => {
    expect(formatStallDurationLabel(-5)).toBe("刚刚");
    expect(formatStallDurationLabel(Number.NaN)).toBe("刚刚");
    expect(formatStallDurationLabel(4_000)).toBe("刚刚");
    expect(formatStallDurationLabel(35_000)).toBe("已停 35 秒");
    expect(formatStallDurationLabel(125_000)).toBe("已停 2 分钟");
    expect(formatStallDurationLabel(3_600_000 * 2)).toBe("已停 2 小时");
    expect(formatStallDurationLabel(3_600_000 * 30)).toBe("已停 1 天以上");
  });

  it("grades stall recovery calmly without alarmist terms", () => {
    const brief = classifyStallRecovery(5_000);
    const moderate = classifyStallRecovery(180_000, "缺少负责人确认");
    const extended = classifyStallRecovery(600_000, "等待太久");

    expect(brief.severity).toBe("brief");
    expect(brief.primaryAction).toBe("continue");
    expect(brief.tone).toBe("neutral");
    expect(moderate.severity).toBe("moderate");
    expect(moderate.primaryAction).toBe("retry");
    expect(moderate.suggestion).toContain("缺少负责人确认");
    expect(extended.severity).toBe("extended");
    expect(extended.primaryAction).toBe("switch");
    expect(`${brief.headline}${moderate.headline}${extended.headline}`).not.toMatch(/崩溃|致命|错误码|stack|crash|fatal/iu);
  });

  it("sanitizes untrusted blockerHint inside stall advice", () => {
    const advice = classifyStallRecovery(180_000, "blocked_input \u0000需要你确认");
    expect(advice.suggestion).toContain("需要你确认");
    expect(advice.suggestion).not.toContain("blocked_input");
  });

  it("formats reassurance summaries defensively", () => {
    expect(formatReassuranceSummary(true, 1)).toEqual({
      title: "已加密核对通过",
      countLabel: "这间房只有 1 个人能解开。",
      badgeLabel: "本机已核对",
      ariaLabel: "已加密核对通过，这间房只有 1 个人能解开。",
    });
    expect(formatReassuranceSummary(false, -3).countLabel).toBe("这间房只有 0 个人/助手能解开。");
    expect(formatReassuranceSummary(true, Number.NaN).countLabel).toBe("这间房只有 0 个人/助手能解开。");
    expect(formatReassuranceSummary(true, 3.8).countLabel).toBe("这间房只有 3 个人/助手能解开。");
  });
});

describe("messageStreamPresence: checklist progress and mobile command deck", () => {
  it("computes checklist progress with bounded percentage and exact labels", () => {
    expect(computeChecklistProgress([])).toEqual({
      total: 0,
      doing: 0,
      needsReview: 0,
      done: 0,
      percent: 0,
      label: "0 项",
    });
    expect(computeChecklistProgress([
      { status: "doing" },
      { status: "needs_review" },
      { status: "done" },
    ])).toEqual({
      total: 3,
      doing: 1,
      needsReview: 1,
      done: 1,
      percent: 33,
      label: "1/3 · 33%",
    });
    expect(computeChecklistProgress([{ status: "done" }, { status: "done" }]).percent).toBe(100);
  });

  it("treats unknown checklist item statuses as doing so totals stay exact", () => {
    const stats = computeChecklistProgress([{ status: "weird" }, { status: "done" }]);
    expect(stats.total).toBe(2);
    expect(stats.doing).toBe(1);
    expect(stats.done).toBe(1);
  });

  it("selects mobile commands cleanly while ignoring completed, duplicate, and stale deferred IDs", () => {
    const actions = [
      { id: "a", kind: "decide" },
      { id: "a", kind: "decide" },
      { id: "b", kind: "review" },
      { id: "c", kind: "reply" },
    ];
    const first = selectVisibleMobileCommands(actions, [], ["stale"]);
    expect(first.visible.map((x) => x.id)).toEqual(["a", "b", "c"]);
    expect(first.active?.id).toBe("a");
    expect(first.remainingCount).toBe(2);
    expect(first.hasQueue).toBe(true);
    expect(first.nextDeferredIds).toEqual(["a"]);

    const second = selectVisibleMobileCommands(actions, ["a"], ["a"]);
    expect(second.active?.id).toBe("b");
    expect(second.remainingCount).toBe(1);

    const wrapped = selectVisibleMobileCommands(actions, [], ["a", "b", "c"]);
    expect(wrapped.cycleResetNeeded).toBe(true);
    expect(wrapped.active?.id).toBe("a");

    const empty = selectVisibleMobileCommands(actions, ["a", "b", "c"], ["a"]);
    expect(empty.active).toBeNull();
    expect(empty.total).toBe(0);
    expect(empty.cycleResetNeeded).toBe(true);
  });

  it("handles empty or single-item command deck without queue footer", () => {
    const single = selectVisibleMobileCommands([{ id: "only", kind: "reply" }], [], []);
    expect(single.hasQueue).toBe(false);
    expect(single.remainingCount).toBe(0);
    expect(single.nextDeferredIds).toEqual([]);
  });

  it("ignores blank command IDs safely", () => {
    const result = selectVisibleMobileCommands([{ id: "", kind: "reply" }, { id: "ok", kind: "review" }], [], []);
    expect(result.visible.map((x) => x.id)).toEqual(["ok"]);
  });

  it("keeps nextDeferredIds empty once all remaining items are deferred", () => {
    const result = selectVisibleMobileCommands(
      [{ id: "a", kind: "decide" }, { id: "b", kind: "review" }],
      [],
      ["a"],
    );
    expect(result.active?.id).toBe("b");
    expect(result.nextDeferredIds).toEqual([]);
  });
});
