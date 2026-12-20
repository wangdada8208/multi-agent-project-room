import { describe, expect, it } from "vitest";
import {
  canMergeMessageGroup,
  describeCodeBlockFoldHint,
  distillConclusionCard,
  formatCodeLanguageLabel,
  formatInspectorBadgeCount,
  formatMessageClockTime,
  formatReadingDayLabel,
  groupMessagesForReading,
  inferConclusionStatus,
  isSameCalendarDay,
  isSafeMarkdownHref,
  MESSAGE_GROUP_WINDOW_MS,
  parseMessageTimestamp,
  readingDayKey,
  sanitizeCodeCopyText,
  stripConsensusPrefix,
  summarizeInspectorTabs,
} from "./messageReadingFlow";

function msg(overrides: Partial<{
  id: string;
  sender_id: string;
  actor: "me" | "human" | "cloud" | "local";
  msg_type: "text" | "system" | "consensus" | "report";
  created_at: string;
}> = {}) {
  return {
    id: overrides.id ?? "m-1",
    sender_id: overrides.sender_id ?? "agent-1",
    actor: overrides.actor ?? "cloud",
    msg_type: overrides.msg_type ?? "text",
    created_at: overrides.created_at ?? "2026-12-20T09:00:00.000Z",
  };
}

describe("messageReadingFlow timestamps and day dividers", () => {
  it("parses valid ISO strings and epoch ms and rejects invalid inputs", () => {
    const iso = "2026-12-20T09:30:00.000Z";
    expect(parseMessageTimestamp(iso)).toBe(Date.parse(iso));
    expect(parseMessageTimestamp(1_700_000_000_000)).toBe(1_700_000_000_000);
    expect(parseMessageTimestamp("")).toBeNull();
    expect(parseMessageTimestamp("   ")).toBeNull();
    expect(parseMessageTimestamp("not-a-date")).toBeNull();
    expect(parseMessageTimestamp(Number.NaN)).toBeNull();
    expect(parseMessageTimestamp(Number.POSITIVE_INFINITY)).toBeNull();
    expect(parseMessageTimestamp(null)).toBeNull();
    expect(parseMessageTimestamp(undefined)).toBeNull();
  });

  it("checks same calendar day safely", () => {
    const morning = new Date(2026, 11, 20, 8, 0).getTime();
    const night = new Date(2026, 11, 20, 23, 59).getTime();
    const nextDay = new Date(2026, 11, 21, 0, 1).getTime();
    expect(isSameCalendarDay(morning, night)).toBe(true);
    expect(isSameCalendarDay(morning, nextDay)).toBe(false);
    expect(isSameCalendarDay(Number.NaN, night)).toBe(false);
  });

  it("formats reading day keys with zero padding", () => {
    const date = new Date(2026, 0, 5, 10, 0).getTime();
    expect(readingDayKey(date)).toBe("2026-01-05");
    expect(readingDayKey("bad")).toBe("");
  });

  it("formats 今天, 昨天, same-year month/day, and cross-year labels in plain Chinese", () => {
    const now = new Date(2026, 11, 20, 14, 0).getTime();
    const today = new Date(2026, 11, 20, 9, 0).getTime();
    const yesterday = new Date(2026, 11, 19, 23, 50).getTime();
    const earlier = new Date(2026, 10, 3, 12, 0).getTime();
    const lastYear = new Date(2025, 11, 20, 12, 0).getTime();

    expect(formatReadingDayLabel(today, now)).toBe("今天");
    expect(formatReadingDayLabel(yesterday, now)).toBe("昨天");
    expect(formatReadingDayLabel(earlier, now)).toBe("11 月 3 日");
    expect(formatReadingDayLabel(lastYear, now)).toBe("2025 年 12 月 20 日");
    expect(formatReadingDayLabel("invalid", now)).toBe("");
    expect(formatReadingDayLabel(Number.NaN, now)).toBe("");
  });

  it("formats clock time safely as HH:mm", () => {
    const date = new Date(2026, 11, 20, 7, 5).getTime();
    expect(formatMessageClockTime(date)).toBe("07:05");
    expect(formatMessageClockTime("invalid")).toBe("");
    expect(formatMessageClockTime(undefined)).toBe("");
  });
});

describe("messageReadingFlow grouping", () => {
  it("merges same-sender messages within 5 minutes on the same day", () => {
    const t0 = new Date(2026, 11, 20, 10, 0, 0).toISOString();
    const tExact5m = new Date(2026, 11, 20, 10, 5, 0).toISOString();
    const tOver5m = new Date(2026, 11, 20, 10, 5, 1).toISOString();
    expect(canMergeMessageGroup(msg({ created_at: tExact5m }), msg({ created_at: t0 }))).toBe(true);
    expect(canMergeMessageGroup(msg({ created_at: tOver5m }), msg({ created_at: t0 }))).toBe(false);
  });

  it("rejects merging across system messages, different senders, different actors, or negative elapsed time", () => {
    const t0 = new Date(2026, 11, 20, 10, 0, 0).toISOString();
    const t1 = new Date(2026, 11, 20, 10, 1, 0).toISOString();
    expect(canMergeMessageGroup(msg({ created_at: t1 }), msg({ msg_type: "system", created_at: t0 }))).toBe(false);
    expect(canMergeMessageGroup(msg({ msg_type: "system", created_at: t1 }), msg({ created_at: t0 }))).toBe(false);
    expect(canMergeMessageGroup(msg({ sender_id: "other", created_at: t1 }), msg({ created_at: t0 }))).toBe(false);
    expect(canMergeMessageGroup(msg({ actor: "local", created_at: t1 }), msg({ actor: "cloud", created_at: t0 }))).toBe(false);
    expect(canMergeMessageGroup(msg({ created_at: t0 }), msg({ created_at: t1 }))).toBe(false);
    expect(canMergeMessageGroup(msg({ created_at: t1 }), msg({ created_at: t0 }), Number.NaN)).toBe(false);
    expect(canMergeMessageGroup(msg({ created_at: "bad" }), msg({ created_at: t0 }))).toBe(false);
    expect(canMergeMessageGroup(msg({ sender_id: "", created_at: t1 }), msg({ sender_id: "", created_at: t0 }))).toBe(false);
  });

  it("does not merge across midnight even within 5 minutes", () => {
    const late = new Date(2026, 11, 19, 23, 58, 0).toISOString();
    const early = new Date(2026, 11, 20, 0, 1, 0).toISOString();
    expect(canMergeMessageGroup(msg({ created_at: early }), msg({ created_at: late }), MESSAGE_GROUP_WINDOW_MS)).toBe(false);
  });

  it("computes group meta, date dividers, and nextContinued flags in one pass", () => {
    const now = new Date(2026, 11, 20, 15, 0).getTime();
    const items = [
      msg({ id: "a1", created_at: new Date(2026, 11, 19, 23, 58).toISOString() }),
      msg({ id: "a2", created_at: new Date(2026, 11, 20, 0, 1).toISOString() }),
      msg({ id: "a3", created_at: new Date(2026, 11, 20, 0, 3).toISOString() }),
      msg({ id: "sys", msg_type: "system", actor: "human", sender_id: "sys", created_at: new Date(2026, 11, 20, 0, 4).toISOString() }),
      msg({ id: "a4", created_at: new Date(2026, 11, 20, 0, 5).toISOString() }),
    ];
    const meta = groupMessagesForReading(items, { nowMs: now });
    expect(meta.map((item) => [item.id, item.continued, item.nextContinued, item.dateLabel])).toEqual([
      ["a1", false, false, "昨天"],
      ["a2", false, true, "今天"],
      ["a3", true, false, ""],
      ["sys", false, false, ""],
      ["a4", false, false, ""],
    ]);
    expect(meta.map((item) => item.groupIndex)).toEqual([0, 1, 1, 2, 3]);
  });

  it("handles empty message lists cleanly", () => {
    expect(groupMessagesForReading([])).toEqual([]);
  });
});

describe("messageReadingFlow code blocks and safe links", () => {
  it("maps shorthand and uppercase languages to friendly labels", () => {
    expect(formatCodeLanguageLabel("ts")).toBe("TypeScript");
    expect(formatCodeLanguageLabel("TSX")).toBe("React TSX");
    expect(formatCodeLanguageLabel("py")).toBe("Python");
    expect(formatCodeLanguageLabel("sh")).toBe("命令");
    expect(formatCodeLanguageLabel("bash")).toBe("命令");
    expect(formatCodeLanguageLabel("diff")).toBe("改动摘要");
    expect(formatCodeLanguageLabel("custom-dsl")).toBe("custom-dsl");
    expect(formatCodeLanguageLabel("   ")).toBe("代码");
    expect(formatCodeLanguageLabel(null)).toBe("代码");
  });

  it("sanitizes line endings and null bytes before copying code", () => {
    expect(sanitizeCodeCopyText("a\r\nb\rc\u0000d")).toBe("a\nb\ncd");
  });

  it("produces clear fold hints for short, long, collapsed, expanded, and invalid counts", () => {
    expect(describeCodeBlockFoldHint(0, false).summaryLabel).toBe("空代码块");
    expect(describeCodeBlockFoldHint(14, false).shouldFold).toBe(false);
    expect(describeCodeBlockFoldHint(15, false)).toMatchObject({
      shouldFold: true,
      lineCount: 15,
      summaryLabel: "15 行 · 较长已折叠",
      toggleLabel: "展开全部 15 行",
      copyLabel: "复制代码",
    });
    expect(describeCodeBlockFoldHint(15, true)).toMatchObject({
      shouldFold: true,
      summaryLabel: "15 行 · 较长已展开",
      toggleLabel: "收起代码",
    });
    expect(describeCodeBlockFoldHint(Number.NaN, false)).toMatchObject({ shouldFold: false, lineCount: 0 });
    expect(describeCodeBlockFoldHint(-5, false)).toMatchObject({ shouldFold: false, lineCount: 0 });
  });

  it("allows safe http/https/relative hrefs and blocks unsafe schemes", () => {
    expect(isSafeMarkdownHref("https://example.com/docs")).toBe(true);
    expect(isSafeMarkdownHref("http://127.0.0.1:8080/health")).toBe(true);
    expect(isSafeMarkdownHref("/rooms/abc")).toBe(true);
    expect(isSafeMarkdownHref("#section")).toBe(true);
    expect(isSafeMarkdownHref("javascript:alert(1)")).toBe(false);
    expect(isSafeMarkdownHref("JaVaScRiPt:alert(1)")).toBe(false);
    expect(isSafeMarkdownHref("vbscript:msgbox(1)")).toBe(false);
    expect(isSafeMarkdownHref("data:text/html,<script>")).toBe(false);
    expect(isSafeMarkdownHref("file:///etc/passwd")).toBe(false);
    expect(isSafeMarkdownHref("//evil.example/a")).toBe(false);
    expect(isSafeMarkdownHref("https://example.com\\path")).toBe(false);
    expect(isSafeMarkdownHref("https://example.com/a b")).toBe(false);
    expect(isSafeMarkdownHref("https://example.com/\u0000")).toBe(false);
    expect(isSafeMarkdownHref("")).toBe(false);
    expect(isSafeMarkdownHref(null)).toBe(false);
  });
});

describe("messageReadingFlow conclusion distillation", () => {
  it("strips leading CONSENSUS marker case-insensitively", () => {
    expect(stripConsensusPrefix("  [consensus] 正文内容")).toBe("正文内容");
    expect(stripConsensusPrefix("[CONSENSUS]\n# 标题")).toBe("# 标题");
    expect(stripConsensusPrefix("普通文字")).toBe("普通文字");
  });

  it("infers status from plain-language cues", () => {
    expect(inferConclusionStatus("已按计划完成所有改动。")).toBe("completed");
    expect(inferConclusionStatus("有两个方案，需要你拍板。")).toBe("needs_decision");
    expect(inferConclusionStatus("改好了，请看结果。")).toBe("needs_review");
  });

  it("distills heading, summary, artifact label, and badge tone", () => {
    const review = distillConclusionCard("[CONSENSUS]\n# 发布前核对\n\n第一句结论已完成。补充说明。");
    expect(review.heading).toBe("发布前核对");
    expect(review.status).toBe("needs_review");
    expect(review.statusLabel).toBe("已做好，等你验收");
    expect(review.shortConfirmLabel).toBe("待你确认");
    expect(review.statusTone).toBe("warn");
    expect(review.summary).toBe("第一句结论已完成。");
    expect(review.artifactLabel).toBe("成果物 · 文字总结");

    const decision = distillConclusionCard("请确认方案 A 或 B，需要你拍板。");
    expect(decision.status).toBe("needs_decision");
    expect(decision.statusLabel).toBe("需要你拍板");
    expect(decision.heading).toBeNull();

    const completed = distillConclusionCard("```ts\nconst ok = true;\n```\n已按计划完成。");
    expect(completed.status).toBe("completed");
    expect(completed.statusLabel).toBe("已按计划完成");
    expect(completed.statusTone).toBe("ok");
    expect(completed.artifactLabel).toBe("成果物 · 带代码的总结");

    const override = distillConclusionCard("普通文字", "completed");
    expect(override.status).toBe("completed");
  });

  it("truncates overly long conclusion summary sentences with ellipsis", () => {
    const longLine = "完".repeat(120);
    const distilled = distillConclusionCard(longLine);
    expect(distilled.summary.endsWith("…")).toBe(true);
    expect([...distilled.summary].length).toBe(73);
  });
});

describe("messageReadingFlow inspector tab health", () => {
  it("normalizes numeric and string badge counts", () => {
    expect(formatInspectorBadgeCount(undefined)).toBeNull();
    expect(formatInspectorBadgeCount(null)).toBeNull();
    expect(formatInspectorBadgeCount(0)).toBeNull();
    expect(formatInspectorBadgeCount(-3)).toBeNull();
    expect(formatInspectorBadgeCount(Number.NaN)).toBeNull();
    expect(formatInspectorBadgeCount(7)).toBe("7");
    expect(formatInspectorBadgeCount(99)).toBe("99");
    expect(formatInspectorBadgeCount(120)).toBe("99+");
    expect(formatInspectorBadgeCount("0")).toBeNull();
    expect(formatInspectorBadgeCount("150")).toBe("99+");
    expect(formatInspectorBadgeCount("新")).toBe("新");
    expect(formatInspectorBadgeCount("  ")).toBeNull();
  });

  it("summarizes quiet, working, blocked, review, and pending inspector health accurately", () => {
    expect(summarizeInspectorTabs({ pendingCount: 0, assistantRows: [], checklist: null })).toMatchObject({
      hasAttention: false,
      totalAttention: 0,
      tone: "quiet",
      headline: "目前没有待处理事项",
    });

    expect(summarizeInspectorTabs({
      pendingCount: 0,
      assistantRows: [{ seatId: "s1", label: "小云", workState: "working", updatedAt: null }],
      checklist: null,
    })).toMatchObject({
      hasAttention: false,
      workingCount: 1,
      tone: "working",
      headline: "1 位助手正在推进中",
    });

    expect(summarizeInspectorTabs({
      pendingCount: 0,
      assistantRows: [{ seatId: "s1", label: "小云", workState: "blocked", updatedAt: null }],
      checklist: null,
    })).toMatchObject({
      hasAttention: true,
      blockedCount: 1,
      tone: "attn",
      headline: "1 位助手需要你拍板",
    });

    expect(summarizeInspectorTabs({
      pendingCount: 0,
      assistantRows: [],
      checklist: { total: 3, doing: 1, needsReview: 2, done: 0 },
    })).toMatchObject({
      hasAttention: true,
      totalAttention: 2,
      tone: "attn",
      headline: "2 项核对内容等你验收",
    });

    expect(summarizeInspectorTabs({
      pendingCount: 2,
      assistantRows: [
        { seatId: "s1", label: "小云", workState: "needs_review", updatedAt: null },
        { seatId: "s2", label: "小青", workState: "blocked", updatedAt: null },
      ],
      checklist: { total: 1, doing: 0, needsReview: 1, done: 0 },
      counts: { members: 0, tasks: 120, activity: 5, rules: -2 },
    })).toEqual({
      totalAttention: 4,
      pendingCount: 2,
      needsReviewCount: 1,
      blockedCount: 1,
      workingCount: 0,
      hasAttention: true,
      headline: "2 件入房申请等你拍板",
      tone: "attn",
      badges: { tasks: "99+", activity: "5" },
    });
  });

  it("clamps invalid negative or NaN counts inside summarizeInspectorTabs", () => {
    expect(summarizeInspectorTabs({
      pendingCount: -5,
      assistantRows: [],
      checklist: { total: 1, doing: 0, needsReview: Number.NaN, done: 0 },
    })).toMatchObject({
      totalAttention: 0,
      pendingCount: 0,
      hasAttention: false,
      tone: "quiet",
    });
  });
});
