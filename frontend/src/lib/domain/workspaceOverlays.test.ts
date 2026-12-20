import { describe, expect, it } from "vitest";
import {
  APPROVAL_UNDO_SECONDS,
  PEEK_DEFAULT_HINT,
  PEEK_DEFAULT_WHEN,
  PEER_LOCKED_PEEK_TEXT,
  approvalShortcutLegend,
  classifyApprovalUrgency,
  createSafeErrorReport,
  fleetPriorityRank,
  formatApprovalExpiryInfo,
  formatApprovalPositionText,
  formatApprovalTriageHeadline,
  formatApprovalUndoSummary,
  formatSafeErrorReportText,
  hasJargonTerm,
  normalizeDisplayName,
  normalizeSafeErrorType,
  presentFleetStatus,
  redactSharedPathname,
  resolveEmptyStateCopy,
  resolveOverlayTitle,
  resolvePeekPresentation,
  resolveToastSemantics,
  sanitizeOverlayText,
  sortFleetRosterStable,
  summarizeApprovalTriage,
  summarizeFleetRoster,
  toastDurationMs,
} from "./workspaceOverlays";

const NOW = Date.parse("2026-12-20T12:00:00.000Z");

describe("workspaceOverlays text sanitization", () => {
  it("flags common engineering jargon tokens and ISO timestamps", () => {
    for (const sample of [
      "XMTP sync failed",
      "MCP server unreachable",
      "Webhook rejected",
      "missing token",
      "invalid scope",
      "api key expired",
      "0xdeadbeef",
      "2026-12-20T12:00:00Z",
      "vault locked",
    ]) {
      expect(hasJargonTerm(sample), sample).toBe(true);
    }
  });

  it("allows ordinary Chinese and friendly product words", () => {
    for (const sample of [
      "小王申请加入项目房",
      "Claude Code 正在整理会议纪要",
      "5 秒内可撤销",
      "已加密，只给房间成员看",
    ]) {
      expect(hasJargonTerm(sample), sample).toBe(false);
    }
  });

  it("strips control characters and collapses whitespace", () => {
    expect(sanitizeOverlayText("  你好\u0000\t世界 \n 呀  ")).toBe("你好 世界 呀");
  });

  it("returns fallback when text is empty or contains jargon", () => {
    expect(sanitizeOverlayText("   ", "默认文案")).toBe("默认文案");
    expect(sanitizeOverlayText(null, "默认文案")).toBe("默认文案");
    expect(sanitizeOverlayText(undefined, "默认文案")).toBe("默认文案");
    expect(sanitizeOverlayText("XMTP handshake error", "安全提示")).toBe("安全提示");
  });

  it("truncates long strings cleanly with ellipsis", () => {
    const out = sanitizeOverlayText("一二三四五六七八九十", "", 6);
    expect(out).toBe("一二三四五…");
    expect(out.length).toBeLessThanOrEqual(6);
  });

  it("handles maxLength=1 without appending ellipsis", () => {
    expect(sanitizeOverlayText("你好世界", "", 1)).toBe("你");
  });

  it("normalizes legacy 智能助手 name to 云端助手", () => {
    expect(normalizeDisplayName("智能助手")).toBe("云端助手");
    expect(normalizeDisplayName("Codex")).toBe("Codex");
    expect(normalizeDisplayName("", "成员")).toBe("成员");
  });

  it("resolves safe overlay titles with fallback", () => {
    expect(resolveOverlayTitle("管理设备")).toBe("管理设备");
    expect(resolveOverlayTitle("MCP config", "设置")).toBe("设置");
    expect(resolveOverlayTitle("   ", "详情")).toBe("详情");
  });
});

describe("workspaceOverlays approval triage", () => {
  it("classifies null, invalid, and far-future expiry as none", () => {
    expect(classifyApprovalUrgency(null, NOW)).toBe("none");
    expect(classifyApprovalUrgency("not-a-date", NOW)).toBe("none");
    expect(classifyApprovalUrgency(new Date(NOW + 10 * 86_400_000).toISOString(), NOW)).toBe("none");
  });

  it("classifies past or exact-now expiry as expired", () => {
    expect(classifyApprovalUrgency(new Date(NOW).toISOString(), NOW)).toBe("expired");
    expect(classifyApprovalUrgency(new Date(NOW - 5_000).toISOString(), NOW)).toBe("expired");
  });

  it("classifies under 24 hours as soon and 1–7 days as calm", () => {
    expect(classifyApprovalUrgency(new Date(NOW + 30 * 60_000).toISOString(), NOW)).toBe("soon");
    expect(classifyApprovalUrgency(new Date(NOW + 23 * 3_600_000).toISOString(), NOW)).toBe("soon");
    expect(classifyApprovalUrgency(new Date(NOW + 24 * 3_600_000).toISOString(), NOW)).toBe("calm");
    expect(classifyApprovalUrgency(new Date(NOW + 7 * 86_400_000).toISOString(), NOW)).toBe("calm");
  });

  it("formats expiry info with distinct semantic tones", () => {
    expect(formatApprovalExpiryInfo(null, NOW)).toBeNull();
    expect(formatApprovalExpiryInfo(new Date(NOW - 1000).toISOString(), NOW)).toEqual({
      urgency: "expired",
      label: "邀请已过期",
      tone: "danger",
    });
    expect(formatApprovalExpiryInfo(new Date(NOW + 2 * 3_600_000).toISOString(), NOW)).toEqual({
      urgency: "soon",
      label: "2 小时内到期",
      tone: "attention",
    });
    expect(formatApprovalExpiryInfo(new Date(NOW + 3 * 86_400_000).toISOString(), NOW)).toEqual({
      urgency: "calm",
      label: "3 天后到期",
      tone: "neutral",
    });
  });

  it("summarizes empty queue with empty band", () => {
    const summary = summarizeApprovalTriage([], NOW);
    expect(summary).toEqual({
      total: 0,
      humanCount: 0,
      agentCount: 0,
      urgentCount: 0,
      expiredCount: 0,
      roomCount: 0,
      band: "empty",
    });
    expect(formatApprovalTriageHeadline(summary)).toBe("全部清零，暂无待处理申请");
  });

  it("deduplicates entries by roomId + id when summarizing", () => {
    const summary = summarizeApprovalTriage([
      { id: "a1", roomId: "r1", kind: "human" },
      { id: "a1", roomId: "r1", kind: "human" },
      { id: "a1", roomId: "r2", kind: "agent", expiresAt: new Date(NOW + 3_600_000).toISOString() },
    ], NOW);
    expect(summary.total).toBe(2);
    expect(summary.humanCount).toBe(1);
    expect(summary.agentCount).toBe(1);
    expect(summary.urgentCount).toBe(1);
    expect(summary.roomCount).toBe(2);
    expect(summary.band).toBe("urgent");
  });

  it("prioritizes expired band over urgent and calm", () => {
    const summary = summarizeApprovalTriage([
      { id: "a1", roomId: "r1", kind: "human", expiresAt: new Date(NOW + 3_600_000).toISOString() },
      { id: "a2", roomId: "r1", kind: "agent", expiresAt: new Date(NOW - 3_600_000).toISOString() },
    ], NOW);
    expect(summary.band).toBe("expired");
    expect(formatApprovalTriageHeadline(summary)).toBe("2 条待处理，其中 1 条邀请已过期");
  });

  it("formats single-room and multi-room calm headlines", () => {
    const oneRoom = summarizeApprovalTriage([
      { id: "a1", roomId: "r1", kind: "human" },
    ], NOW);
    expect(formatApprovalTriageHeadline(oneRoom)).toBe("共 1 条等你拍板");

    const multiRoom = summarizeApprovalTriage([
      { id: "a1", roomId: "r1", kind: "human" },
      { id: "a2", roomId: "r2", kind: "agent" },
    ], NOW);
    expect(formatApprovalTriageHeadline(multiRoom)).toBe("跨 2 个房间，共 2 条等你拍板");
  });

  it("formats undo summary for single and batch decisions", () => {
    expect(formatApprovalUndoSummary("approve", 1)).toEqual({
      title: "即将同意",
      subtitle: `${APPROVAL_UNDO_SECONDS} 秒内可撤销；现在离开会立即提交。`,
      countdownSeconds: 5,
    });
    expect(formatApprovalUndoSummary("reject", 4)).toEqual({
      title: "即将拒绝 4 条申请",
      subtitle: `${APPROVAL_UNDO_SECONDS} 秒内可撤销；现在离开会立即提交。`,
      countdownSeconds: 5,
    });
  });

  it("clamps invalid or zero undo counts to 1", () => {
    expect(formatApprovalUndoSummary("approve", 0).title).toBe("即将同意");
    expect(formatApprovalUndoSummary("reject", -3).title).toBe("即将拒绝");
    expect(formatApprovalUndoSummary("approve", Number.NaN).title).toBe("即将同意");
  });

  it("returns full and compact keyboard shortcut legends", () => {
    const full = approvalShortcutLegend(false);
    const compact = approvalShortcutLegend(true);
    expect(full.some((item) => item.keys.includes("Space"))).toBe(true);
    expect(compact.some((item) => item.keys.includes("Space"))).toBe(false);
    expect(compact.some((item) => item.keys.includes("Esc"))).toBe(true);
  });

  it("formats triage position text and rejects out-of-range indices", () => {
    expect(formatApprovalPositionText(0, 3)).toBe("第 1 / 3 条");
    expect(formatApprovalPositionText(2, 3)).toBe("第 3 / 3 条");
    expect(formatApprovalPositionText(-1, 3)).toBeNull();
    expect(formatApprovalPositionText(3, 3)).toBeNull();
    expect(formatApprovalPositionText(0, 0)).toBeNull();
  });
});

describe("workspaceOverlays fleet roster", () => {
  it("orders fleet states by attention priority", () => {
    expect(fleetPriorityRank("blocked")).toBeLessThan(fleetPriorityRank("needs_review"));
    expect(fleetPriorityRank("needs_review")).toBeLessThan(fleetPriorityRank("working"));
    expect(fleetPriorityRank("working")).toBeLessThan(fleetPriorityRank("paused"));
    expect(fleetPriorityRank("paused")).toBeLessThan(fleetPriorityRank("idle"));
  });

  it("folds paused state into idle bucket while keeping paused label and neutral tone", () => {
    const paused = presentFleetStatus("paused");
    expect(paused.bucket).toBe("idle");
    expect(paused.label).toBe("已暂停");
    expect(paused.tone).toBe("neutral");
  });

  it("maps working to jade and blocked/needs_review to attention", () => {
    expect(presentFleetStatus("working").tone).toBe("jade");
    expect(presentFleetStatus("blocked").tone).toBe("attention");
    expect(presentFleetStatus("needs_review").tone).toBe("attention");
    expect(presentFleetStatus("idle").tone).toBe("neutral");
  });

  it("sorts fleet roster stably by priority, zh-CN name, and id without mutating input", () => {
    const input = [
      { id: "2", name: "乙助手", roomId: "r1", state: "idle" as const, source: "local" as const },
      { id: "1", name: "甲助手", roomId: "r1", state: "blocked" as const, source: "cloud" as const },
      { id: "3", name: "丙助手", roomId: "r2", state: "working" as const, source: "local" as const },
    ];
    const sorted = sortFleetRosterStable(input);
    expect(sorted.map((r) => r.id)).toEqual(["1", "3", "2"]);
    expect(input.map((r) => r.id)).toEqual(["2", "1", "3"]);
  });

  it("summarizes empty roster cleanly", () => {
    const summary = summarizeFleetRoster([]);
    expect(summary.total).toBe(0);
    expect(summary.headline).toBe("还没有接入助手");
  });

  it("summarizes roster with attention priority headline", () => {
    const summary = summarizeFleetRoster([
      { id: "1", name: "Codex", roomId: "r1", state: "blocked", source: "local" },
      { id: "2", name: "Grok", roomId: "r2", state: "working", source: "cloud" },
      { id: "3", name: "Gemini", roomId: "r1", state: "paused", source: "local" },
    ]);
    expect(summary.localCount).toBe(2);
    expect(summary.cloudCount).toBe(1);
    expect(summary.roomCount).toBe(2);
    expect(summary.pausedCount).toBe(1);
    expect(summary.buckets.idle).toBe(1);
    expect(summary.attentionCount).toBe(1);
    expect(summary.headline).toBe("1 位助手等你处理，先看需要拍板的");
  });

  it("summarizes all-working, all-paused, and idle rosters with accurate plain copy", () => {
    expect(summarizeFleetRoster([
      { id: "1", name: "A", roomId: "r1", state: "working", source: "local" },
    ]).headline).toBe("1 位助手正在干活");

    expect(summarizeFleetRoster([
      { id: "1", name: "A", roomId: "r1", state: "paused", source: "local" },
    ]).headline).toBe("1 位助手都已暂停，可随时恢复");

    expect(summarizeFleetRoster([
      { id: "1", name: "A", roomId: "r1", state: "idle", source: "local" },
    ]).headline).toBe("1 位助手空闲中，随时可以派活");
  });
});

describe("workspaceOverlays error reports, toast, peek, empty", () => {
  it("redacts /shared paths and strips query/hash fragments", () => {
    expect(redactSharedPathname("/shared/secret-token?x=1#y")).toBe("/shared/<已隐藏>");
    expect(redactSharedPathname("/rooms/abc?invite=secret#top")).toBe("/rooms/abc");
    expect(redactSharedPathname("rooms/abc")).toBe("/rooms/abc");
    expect(redactSharedPathname("")).toBe("/");
    expect(redactSharedPathname(null)).toBe("/");
  });

  it("restricts error types to closed safe alphanumeric identifiers", () => {
    expect(normalizeSafeErrorType("TypeError")).toBe("TypeError");
    expect(normalizeSafeErrorType("RangeError")).toBe("RangeError");
    expect(normalizeSafeErrorType("token=secret")).toBe("Error");
    expect(normalizeSafeErrorType("1Bad")).toBe("Error");
    expect(normalizeSafeErrorType("A".repeat(33))).toBe("Error");
    expect(normalizeSafeErrorType(undefined)).toBe("Error");
  });

  it("creates and formats a four-line redacted error report", () => {
    const report = createSafeErrorReport("SyntaxError", "/shared/top-secret", NOW);
    const text = formatSafeErrorReportText(report);
    const lines = text.split("\n");
    expect(lines).toHaveLength(4);
    expect(lines[0]).toMatch(/^短码：P-[0-9A-Z]{6}$/);
    expect(lines[1]).toBe("时间：2026-12-20T12:00:00.000Z");
    expect(lines[2]).toBe("页面：/shared/<已隐藏>");
    expect(lines[3]).toBe("错误类型：SyntaxError");
    expect(text).not.toContain("top-secret");
  });

  it("handles negative or NaN timestamps safely in createSafeErrorReport", () => {
    const report = createSafeErrorReport("Error", "/", Number.NaN);
    expect(report.code).toBe("P-000000");
    expect(report.time).toBe("1970-01-01T00:00:00.000Z");
  });

  it("maps toast tones to distinct non-conflicting semantics and durations", () => {
    expect(toastDurationMs("danger")).toBe(8_000);
    expect(toastDurationMs("ok")).toBe(5_000);
    expect(toastDurationMs("info")).toBe(5_000);

    expect(resolveToastSemantics("info")).toEqual({
      tone: "info",
      semantic: "neutral",
      role: "status",
      durationMs: 5_000,
      ariaLabel: "提示通知",
    });
    expect(resolveToastSemantics("ok").semantic).toBe("jade");
    expect(resolveToastSemantics("danger").semantic).toBe("danger");
    expect(resolveToastSemantics("danger").role).toBe("alert");
  });

  it("hides all sensitive fields in locked PeekDrawer presentation", () => {
    const locked = resolvePeekPresentation({
      id: "p1",
      who: "秘密成员",
      what: "敏感操作",
      when: "1 分钟前",
      summary: "绝不可泄漏的正文",
      riskLabel: "高风险",
      locked: true,
    });
    expect(locked.mode).toBe("locked");
    expect(locked.lockedMessage).toBe(PEER_LOCKED_PEEK_TEXT);
    expect(locked.who).toBe("");
    expect(locked.what).toBe("");
    expect(locked.summary).toBeNull();
    expect(locked.riskLabel).toBeNull();
  });

  it("normalizes unlocked PeekDrawer presentation and strips jargon", () => {
    const ready = resolvePeekPresentation({
      id: "p2",
      who: "智能助手",
      what: "加入房间一起协作",
      when: "",
      summary: "XMTP payload detail",
      riskLabel: "低风险",
    });
    expect(ready.mode).toBe("ready");
    expect(ready.who).toBe("云端助手");
    expect(ready.when).toBe(PEEK_DEFAULT_WHEN);
    expect(ready.summary).toBeNull();
    expect(ready.riskLabel).toBe("低风险");
    expect(ready.hint).toBe(PEEK_DEFAULT_HINT);
  });

  it("resolves jargon-free empty state defaults and overrides", () => {
    expect(resolveEmptyStateCopy("room").title).toBe("还没有房间");
    expect(resolveEmptyStateCopy("assistants").title).toBe("还没有接入助手");
    expect(resolveEmptyStateCopy("search").title).toBe("没有找到匹配内容");
    expect(resolveEmptyStateCopy("search", "MCP 没找到", "Webhook 失败")).toEqual({
      scene: "search",
      title: "没有找到匹配内容",
      description: "换个关键词试试，或清空筛选查看全部。",
    });
    expect(resolveEmptyStateCopy("room", "这里还空着", "点击新建开始").title).toBe("这里还空着");
  });
});
