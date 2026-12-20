import { describe, expect, it } from "vitest";
import {
  activityBucketLabel,
  buildCleanRuleOverrides,
  buildTemplateRuleHighlights,
  clampRoomRounds,
  classifyActivityBucket,
  countActiveActivityFilters,
  describeRoutineEmptyState,
  encryptedFilesTrustCopy,
  formatFileByteSize,
  formatHumanRoleName,
  formatHumanTemplateNote,
  formatRoutineCadencePlain,
  formatRoutineHourHint,
  groupActivityByDay,
  moveTemplateRadioIndex,
  plainTemplateText,
  resolveTemplateArchetype,
  routineModeCopy,
  routineQuotaSummary,
  sortRoutinesForDisplay,
  summarizeRoomFiles,
  templateBadgeLabel,
  templatePlainDescription,
  templateRoomPlaceholder,
} from "./roomCreationRoutines";

describe("plain template language and archetypes", () => {
  it("strips engineering jargon from template copy", () => {
    expect(plainTemplateText("Agent 协作 XMTP Hub scopes E2EE webhook")).toBe(
      "助手协作加密聊天服务中心权限端到端加密自动通知",
    );
  });

  it("maps known template keys and names to archetypes", () => {
    expect(resolveTemplateArchetype(null)).toBe("blank");
    expect(resolveTemplateArchetype({ key: "code_review", name: "评审" })).toBe("code_review");
    expect(resolveTemplateArchetype({ key: "x", name: "头脑风暴" })).toBe("brainstorm");
    expect(resolveTemplateArchetype({ key: "debate", name: "方案" })).toBe("debate");
    expect(resolveTemplateArchetype({ key: "dev_team", name: "协作" })).toBe("dev_team");
    expect(resolveTemplateArchetype({ key: "weekly_sync", name: "周会" })).toBe("custom");
  });

  it("produces natural placeholders, descriptions, and badge labels", () => {
    expect(templateRoomPlaceholder({ key: "code_review", name: "评审" })).toBe("本周代码评审");
    expect(templateRoomPlaceholder({ key: "brainstorm", name: "灵感" })).toBe("新功能头脑风暴");
    expect(templateRoomPlaceholder({ key: "debate", name: "辩论" })).toBe("方案利弊讨论");
    expect(templateRoomPlaceholder({ key: "dev_team", name: "开发" })).toBe("本周开发协作");
    expect(templateRoomPlaceholder(null)).toBe("给这个讨论起个名字");

    expect(templatePlainDescription({ key: "code_review", name: "", description: "raw" })).toContain("检查代码");
    expect(templatePlainDescription({ key: "other", name: "周会", description: "Agent 同步" })).toBe("助手同步");
    expect(templatePlainDescription({ key: "other", name: "周会", description: null })).toBe("预置分工，适合快速开始");

    expect(templateBadgeLabel(null)).toBe("自由开聊");
    expect(templateBadgeLabel({ key: "code_review", name: "" })).toBe("代码把关");
    expect(templateBadgeLabel({ key: "brainstorm", name: "" })).toBe("灵感共创");
    expect(templateBadgeLabel({ key: "debate", name: "" })).toBe("取舍评估");
    expect(templateBadgeLabel({ key: "dev_team", name: "" })).toBe("开发协作");
    expect(templateBadgeLabel({ key: "custom", name: "自定义" })).toBe("定制模板");
  });

  it("cleans English suffixes from role names and translates standard notes", () => {
    expect(formatHumanRoleName("审查者 Reviewer")).toBe("审查者");
    expect(formatHumanRoleName("架构师 (Architect)")).toBe("架构师");
    expect(formatHumanRoleName("Agent 助手")).toBe("助手助手");
    expect(formatHumanTemplateNote("gmail.send cannot")).toBe("不会替你对外发邮件。");
    expect(formatHumanTemplateNote("gmail.send ask")).toBe("要发邮件前，会先问你。");
    expect(formatHumanTemplateNote("默认 ask 规则")).toBe("助手要查看或使用你的其他账号前，都会先问你。");
    expect(formatHumanTemplateNote("三轮无法达成共识则暂停")).toBe("讨论三轮后仍没有结论时，会交给你决定。");
    expect(formatHumanTemplateNote("保留重要结论")).toBe("保留重要结论。");
  });
});

describe("rule highlights and overrides", () => {
  it("caps template rule highlights to at most three plain sentences", () => {
    const lines = buildTemplateRuleHighlights({
      description: "两个 Agent 互相审查代码",
      roleNames: ["审查者 Reviewer", "记录员 Writer"],
      scopeEntries: [
        ["calendar.free_busy", "ask"],
        ["gmail.send", "cannot"],
      ],
      noteCount: 2,
      maxRounds: 4,
    });
    expect(lines).toEqual([
      "两个助手互相审查代码。",
      "助手要查看或使用你的其他账号前，都会先问你。",
      "不会替你对外发邮件。",
    ]);
  });

  it("falls back to role summary and round limit when description is empty", () => {
    const lines = buildTemplateRuleHighlights({
      description: "",
      roleNames: ["创意者 Creative", "分析者 Analyst"],
      scopeEntries: [],
      noteCount: 0,
      maxRounds: 3,
    });
    expect(lines).toEqual([
      "这个模板会安排创意者、分析者一起协作。",
      "讨论最多进行 3 轮，避免一直停不下来。",
    ]);
  });

  it("normalizes scope keys, drops blanks, and clamps rounds", () => {
    expect(clampRoomRounds(undefined)).toBeUndefined();
    expect(clampRoomRounds("")).toBeUndefined();
    expect(clampRoomRounds("abc")).toBeUndefined();
    expect(clampRoomRounds(0)).toBe(1);
    expect(clampRoomRounds(999)).toBe(64);
    expect(clampRoomRounds("4.6")).toBe(5);

    expect(
      buildCleanRuleOverrides({
        scopes: { " Gmail.Send ": "cannot", "  ": "ask", "Task.Run": "ask" },
        notes: ["  保持简明 ", "", "   "],
        teamConfigMarkdown: "### 助手",
        defaultMaxRounds: 120,
      }),
    ).toEqual({
      house_rules: {
        scopes: { "gmail.send": "cannot", "task.run": "ask" },
        notes: ["保持简明"],
      },
      team_config_markdown: "### 助手",
      default_max_rounds: 64,
    });
  });

  it("computes bounded roving radio navigation indices", () => {
    expect(moveTemplateRadioIndex(0, 0, "ArrowRight")).toBeNull();
    expect(moveTemplateRadioIndex(0, 4, "ArrowLeft")).toBe(0);
    expect(moveTemplateRadioIndex(0, 4, "ArrowDown")).toBe(1);
    expect(moveTemplateRadioIndex(3, 4, "ArrowRight")).toBe(3);
    expect(moveTemplateRadioIndex(2, 4, "Home")).toBe(0);
    expect(moveTemplateRadioIndex(1, 4, "End")).toBe(3);
    expect(moveTemplateRadioIndex(1, 4, "Tab")).toBeNull();
  });
});

describe("routines pure helpers", () => {
  it("formats daily, weekday, weekly, and interval cadences in plain Chinese", () => {
    expect(formatRoutineCadencePlain({ kind: "daily", hour: 9 })).toBe("每天早上 9 点");
    expect(formatRoutineCadencePlain({ kind: "daily", hour: 12 })).toBe("每天中午 12 点");
    expect(formatRoutineCadencePlain({ kind: "weekdays", hour: 10 })).toBe("工作日早上 10 点");
    expect(formatRoutineCadencePlain({ kind: "weekly", weekday: 5, hour: 17 })).toBe("每周五下午 5 点");
    expect(formatRoutineCadencePlain({ kind: "weekly", weekday: 1, hour: 20 })).toBe("每周一晚上 8 点");
    expect(formatRoutineCadencePlain({ kind: "interval_hours", interval_hours: 2 })).toBe("每 2 小时看看有没有新动静");
  });

  it("previews hour overrides and clamps out-of-range values", () => {
    expect(formatRoutineHourHint("", { kind: "daily", hour: 9 })).toBe("每天早上 9 点");
    expect(formatRoutineHourHint("15", { kind: "weekly", weekday: 5, hour: 17 })).toBe("每周五下午 3 点");
    expect(formatRoutineHourHint("99", { kind: "daily", hour: 9 })).toBe("每天晚上 11 点");
    expect(formatRoutineHourHint("8", { kind: "interval_hours", interval_hours: 3 })).toBe("每 3 小时看看有没有新动静");
  });

  it("describes modes, quotas, and empty states clearly", () => {
    expect(routineModeCopy("execute").title).toBe("到点就做");
    expect(routineModeCopy("monitor").title).toBe("有变化才提醒");
    expect(routineQuotaSummary({ currentCount: 1 })).toEqual({
      used: 1,
      remaining: 3,
      limit: 4,
      full: false,
      label: "已设 1/4 条 · 还能加 3 条",
    });
    expect(routineQuotaSummary({ currentCount: 4 }).full).toBe(true);
    expect(routineQuotaSummary({ currentCount: 4 }).label).toBe("已设满 4/4 条");

    expect(describeRoutineEmptyState({ isOwner: false, assistantCount: 1 }).canCreate).toBe(false);
    expect(describeRoutineEmptyState({ isOwner: true, assistantCount: 0 }).canCreate).toBe(false);
    expect(describeRoutineEmptyState({ isOwner: true, assistantCount: 2 }).canCreate).toBe(true);
  });

  it("sorts active routines ahead of paused ones without mutating the source array", () => {
    const input = [
      { id: "r1", name: "周五复盘", enabled: false },
      { id: "r2", name: "每日晨间摘要", enabled: true },
      { id: "r3", name: "停滞清单提醒", enabled: true },
    ];
    const sorted = sortRoutinesForDisplay(input);
    expect(sorted.map((item) => item.id)).toEqual(["r2", "r3", "r1"]);
    expect(input.map((item) => item.id)).toEqual(["r1", "r2", "r3"]);
  });
});

describe("files and encrypted files helpers", () => {
  it("formats byte sizes cleanly and summarizes file lists", () => {
    expect(formatFileByteSize(0)).toBe("0 B");
    expect(formatFileByteSize(-10)).toBe("0 B");
    expect(formatFileByteSize(Number.NaN)).toBe("0 B");
    expect(formatFileByteSize(512)).toBe("512 B");
    expect(formatFileByteSize(2048)).toBe("2.0 KB");
    expect(formatFileByteSize(3 * 1024 * 1024)).toBe("3.0 MB");

    expect(summarizeRoomFiles([])).toEqual({
      count: 0,
      totalSizeLabel: "0 B",
      previewableCount: 0,
      summaryText: "暂无共享文件",
    });
    expect(
      summarizeRoomFiles([
        { filename: "方案.md", size: 1024 },
        { filename: "截图.png", size: 2048 },
      ]),
    ).toEqual({
      count: 2,
      totalSizeLabel: "3.0 KB",
      previewableCount: 1,
      summaryText: "共 2 个文件 · 3.0 KB · 1 个可预览",
    });
  });

  it("returns plain encrypted-files trust copy emphasizing local decryption", () => {
    expect(encryptedFilesTrustCopy(0)).toMatchObject({
      badge: "仅在房内设备解密",
      headline: "端到端加密保存",
    });
    expect(encryptedFilesTrustCopy(3)).toMatchObject({
      badge: "仅在房内设备解密",
      headline: "已收到 3 个加密附件",
    });
  });
});

describe("activity day grouping and filter counts", () => {
  const nowMs = new Date(2026, 11, 20, 14, 30, 0).getTime();

  it("classifies timestamps into today, yesterday, earlier, and undated buckets", () => {
    expect(classifyActivityBucket(new Date(2026, 11, 20, 8, 0, 0).toISOString(), nowMs)).toBe("today");
    expect(classifyActivityBucket(new Date(2026, 11, 19, 23, 59, 0).toISOString(), nowMs)).toBe("yesterday");
    expect(classifyActivityBucket(new Date(2026, 11, 18, 12, 0, 0).toISOString(), nowMs)).toBe("earlier");
    expect(classifyActivityBucket(null, nowMs)).toBe("undated");
    expect(classifyActivityBucket("not-a-date", nowMs)).toBe("undated");

    expect(activityBucketLabel("today")).toBe("今天");
    expect(activityBucketLabel("yesterday")).toBe("昨天");
    expect(activityBucketLabel("earlier")).toBe("更早");
    expect(activityBucketLabel("undated")).toBe("时间未记录");
  });

  it("groups entries in deterministic bucket order without dropping items", () => {
    const groups = groupActivityByDay(
      [
        { id: "a", created_at: new Date(2026, 11, 15, 9, 0, 0).toISOString() },
        { id: "b", created_at: new Date(2026, 11, 20, 10, 0, 0).toISOString() },
        { id: "c", created_at: null },
        { id: "d", created_at: new Date(2026, 11, 19, 18, 0, 0).toISOString() },
        { id: "e", created_at: new Date(2026, 11, 20, 9, 0, 0).toISOString() },
      ],
      nowMs,
    );
    expect(groups.map((g) => [g.bucket, g.items.map((i) => i.id)])).toEqual([
      ["today", ["b", "e"]],
      ["yesterday", ["d"]],
      ["earlier", ["a"]],
      ["undated", ["c"]],
    ]);
  });

  it("counts active activity filters ignoring whitespace-only values", () => {
    expect(
      countActiveActivityFilters({ actor: "", app: "  ", kind: "", status: "", since: "" }),
    ).toBe(0);
    expect(
      countActiveActivityFilters({ actor: "助手", app: "gmail", kind: "", status: "pending", since: "24h" }),
    ).toBe(4);
  });

  it("handles undefined/invalid cadence hours and interval values gracefully", () => {
    expect(formatRoutineCadencePlain({ kind: "daily", hour: Number.NaN })).toBe("每天凌晨 0 点");
    expect(formatRoutineCadencePlain({ kind: "daily", hour: -3 })).toBe("每天凌晨 0 点");
    expect(formatRoutineCadencePlain({ kind: "daily", hour: 27 })).toBe("每天晚上 11 点");
    expect(formatRoutineCadencePlain({ kind: "daily", hour: 3 })).toBe("每天凌晨 3 点");
    expect(formatRoutineCadencePlain({ kind: "interval_hours", interval_hours: 0 })).toBe("每 1 小时看看有没有新动静");
    expect(formatRoutineCadencePlain({ kind: "weekly", weekday: 0, hour: 15 })).toBe("每周日下午 3 点");
    expect(formatRoutineCadencePlain({ kind: "weekly", weekday: 7, hour: 10 })).toBe("每周日早上 10 点");
  });

  it("handles gmail ask decision and single-role highlight fallback", () => {
    expect(
      buildTemplateRuleHighlights({
        description: null,
        roleNames: ["策划 Planner"],
        scopeEntries: [["gmail.send", "ask"]],
        noteCount: 1,
        maxRounds: 5,
      }),
    ).toEqual([
      "这个模板会安排策划帮你处理房间事务。",
      "助手要查看或使用你的其他账号前，都会先问你。",
      "要发邮件前，也必须先问你。",
    ]);
  });

  it("adds note count and round limit when fewer than three highlights exist", () => {
    expect(
      buildTemplateRuleHighlights({
        description: "自由研讨",
        roleNames: [],
        scopeEntries: [],
        noteCount: 2,
        maxRounds: 6,
      }),
    ).toEqual([
      "自由研讨。",
      "还附带 2 条房间建议，可在详情中查看。",
      "讨论最多进行 6 轮，避免一直停不下来。",
    ]);
  });

  it("omits default_max_rounds from cleaned overrides when input is undefined or non-numeric", () => {
    const built = buildCleanRuleOverrides({
      scopes: {},
      notes: [],
      teamConfigMarkdown: "",
      defaultMaxRounds: Number.NaN,
    });
    expect("default_max_rounds" in built).toBe(false);
  });

  it("handles non-previewable file summaries without mentioning preview counts", () => {
    expect(
      summarizeRoomFiles([
        { filename: "封面.png", size: 4096 },
        { filename: "归档.zip", size: 1024 },
      ]),
    ).toEqual({
      count: 2,
      totalSizeLabel: "5.0 KB",
      previewableCount: 0,
      summaryText: "共 2 个文件 · 5.0 KB",
    });
  });

  it("clamps negative or NaN counts in routineQuotaSummary and encryptedFilesTrustCopy", () => {
    expect(routineQuotaSummary({ currentCount: -2, maxAllowed: 0 })).toMatchObject({
      used: 0,
      limit: 1,
      remaining: 1,
      full: false,
    });
    expect(encryptedFilesTrustCopy(Number.NaN)).toMatchObject({
      badge: "仅在房内设备解密",
      headline: "端到端加密保存",
    });
  });

  it("classifies malformed dates and missing nowMs as undated", () => {
    expect(classifyActivityBucket("2026-12-20T10:00:00Z", Number.NaN)).toBe("undated");
    expect(classifyActivityBucket(undefined, nowMs)).toBe("undated");
  });

  it("returns empty array when grouping empty activity list", () => {
    expect(groupActivityByDay([], nowMs)).toEqual([]);
  });
});
