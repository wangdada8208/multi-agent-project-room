import { describe, expect, it } from "vitest";
import {
  buildReassuranceCopy,
  buildRoomStatusHeadline,
  buildStalledRecoverySummary,
  buildTemplateRecommendationMeta,
  clampComposerClearancePx,
  classifyStreamUrlScheme,
  computeChecklistProgress,
  DEFAULT_PINNED_SUMMARY_MAX_CHARS,
  DEFAULT_ROOM_NAME_MAX_LENGTH,
  DEFAULT_SEAT_GUARD_ROUND_LIMIT,
  formatCalmWaitDuration,
  formatSeatGuardMessage,
  formatStreamJumpLabel,
  hasUnsafeControlOrBidiChars,
  isSafeRuleKey,
  normalizeTemplateHouseRules,
  ROOM_SHELL_COMPOSER_GAP_PX,
  sanitizeRoomNameInput,
  sanitizeStreamUrl,
  stripControlAndCollapseWhitespace,
  stripRoomJargon,
  summarizeHouseRuleCounts,
  truncatePinnedSummaryText,
  type RoomStatusHeadlineKind,
} from "./roomStreamAndCreationUx";

describe("roomStreamAndCreationUx URL safety", () => {
  it.each([
    ["https://example.com", "https", true],
    ["https://parlor.app/rooms/123?tab=files#top", "https", true],
    ["http://localhost:3000/test", "http", true],
    ["HTTP://EXAMPLE.COM/path", "http", true],
    ["HTTPS://sub.domain.example.org/a/b", "https", true],
    ["https://example.com/中文路径", "https", true],
    ["https://example.com/path?a=1&b=2", "https", true],
    ["http://127.0.0.1:8080/health", "http", true],
  ] as const)("allows safe HTTP(S) URL %s", (url, expectedScheme, expectedExternal) => {
    const result = sanitizeStreamUrl(url);
    expect(result).toEqual({ href: url, external: expectedExternal, scheme: expectedScheme });
    expect(classifyStreamUrlScheme(url)).toBe(expectedScheme);
  });

  it.each([
    "mailto:hello@example.com",
    "mailto:team+ops@parlor.app",
    "mailto:alice@example.org?subject=hi",
    "MAILTO:support@example.com#section",
    "  mailto:user@domain.co  ",
  ])("allows valid mailto URL %s", (url) => {
    const result = sanitizeStreamUrl(url);
    expect(result?.scheme).toBe("mailto");
    expect(result?.external).toBe(false);
    expect(classifyStreamUrlScheme(url)).toBe("mailto");
  });

  it.each([
    "/rooms/abc",
    "./details",
    "../home",
    "#heading-1",
    "guide/getting-started",
    "?q=hello",
  ])("allows safe relative URL %s", (url) => {
    const result = sanitizeStreamUrl(url);
    expect(result).toEqual({ href: url, external: false, scheme: "relative" });
  });

  it.each([
    "",
    "   ",
    "\t\n",
    "javascript:alert(1)",
    "JavaScript:void(0)",
    "javascript://%0aalert(1)",
    "data:text/html,<script>alert(1)</script>",
    "data:image/svg+xml;base64,PHN2Zz4=",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "blob:https://example.com/uuid",
    "ftp://example.com/archive.zip",
    "chrome://settings",
    "about:blank",
    "//evil.example.com/phish",
    "///evil.example.com",
    "https://evil.example\\@parlor.app",
    "https://example.com/a b",
    "https://example.com/\tpath",
    "https://example.com/\npath",
    "https://example.com/\rpath",
    "https://example.com/\u0000path",
    "https://example.com/\u001fpath",
    "https://example.com/\u007fpath",
    "https://example.com/\u0085path",
    "https://example.com/\u202epath",
    "https://example.com/\u2066path",
    "https://example.com/\u2069path",
    "https://example.com/\u200epath",
    "https://example.com/\u200fpath",
    "https://",
    "http://",
    "mailto:",
    "mailto:not-an-email",
    "mailto:@example.com",
    "mailto:a@localhost",
    "mailto:a@b",
    "mailto:a b@example.com",
    "mailto:a@example.com\ncc=evil",
    "javascript\u0000:alert(1)",
    "data\t:text/html,hi",
    "\\evil\\path",
    "custom-scheme:payload",
  ])("blocks unsafe URL %j", (url) => {
    expect(sanitizeStreamUrl(url)).toBeNull();
    expect(classifyStreamUrlScheme(url)).toBe("blocked");
  });

  it("handles trimmed outer whitespace around valid https URL", () => {
    expect(sanitizeStreamUrl("  https://example.com/ok  ")).toEqual({
      href: "https://example.com/ok",
      external: true,
      scheme: "https",
    });
  });
});

describe("roomStreamAndCreationUx control/bidi and jargon hygiene", () => {
  it.each([
    ["plain text", false],
    ["中文测试", false],
    ["hello\u0000world", true],
    ["line\nbreak", true],
    ["tab\there", true],
    ["del\u007fchar", true],
    ["c1\u009fchar", true],
    ["lrm\u200echar", true],
    ["rlm\u200fchar", true],
    ["rlo\u202eexe", true],
    ["lri\u2066text", true],
    ["pdi\u2069text", true],
  ] as const)("hasUnsafeControlOrBidiChars(%j) -> %s", (input, expected) => {
    expect(hasUnsafeControlOrBidiChars(input)).toBe(expected);
  });

  it.each([
    ["  第一行\n\n  第二行  ", "第一行 第二行"],
    ["a\tb\rc", "a b c"],
    ["x\u0000y\u202ez", "x y z"],
    ["   ", ""],
    ["", ""],
  ] as const)("stripControlAndCollapseWhitespace(%j) -> %j", (input, expected) => {
    expect(stripControlAndCollapseWhitespace(input)).toBe(expected);
  });

  it.each([
    ["Agent 协作", "助手协作"],
    ["Agents 列表", "助手列表"],
    ["XMTP Hub scopes", "加密聊天服务中心权限"],
    ["MCP Webhook 配置", "工具连接自动通知配置"],
    ["Hub API 连接", "服务中心接口连接"],
    ["local vault 加密", "local钥匙箱加密"],
    ["纯中文无术语", "纯中文无术语"],
    ["  \u202eXMTP\u0000 房间  ", "加密聊天房间"],
    ["电脑端 Agent", "电脑端助手"],
    ["云端 Agent", "云端助手"],
  ] as const)("stripRoomJargon(%j) -> %j", (input, expected) => {
    expect(stripRoomJargon(input)).toBe(expected);
  });
});

describe("roomStreamAndCreationUx pinned summary truncation", () => {
  it.each([
    ["", 20, ""],
    ["   \n\t  ", 20, ""],
    ["短消息", 20, "短消息"],
    ["刚好五个字", 5, "刚好五个字"],
    ["超过五个字的内容", 5, "超过五个字…"],
    ["第一行\n\n第二行", 10, "第一行 第二行"],
    ["带\u0000控制\u202e字符", 20, "带 控制 字符"],
    ["🎉🎉🎉🎉🎉", 3, "🎉🎉🎉…"],
    ["你好😀世界🚀测试", 5, "你好😀世界…"],
    ["a".repeat(200), DEFAULT_PINNED_SUMMARY_MAX_CHARS, `${"a".repeat(DEFAULT_PINNED_SUMMARY_MAX_CHARS)}…`],
    ["a".repeat(20), 0, "a…"],
    ["a".repeat(20), -5, "a…"],
    ["a".repeat(20), Number.NaN, "a".repeat(20)],
    ["末尾空格   ", 4, "末尾空格"],
  ] as const)("truncatePinnedSummaryText(%j, %s) -> %j", (raw, max, expected) => {
    expect(truncatePinnedSummaryText(raw, max)).toBe(expected);
  });

  it("never leaves a dangling lone surrogate when truncating emojis", () => {
    const raw = "🔥".repeat(15);
    const out = truncatePinnedSummaryText(raw, 7);
    expect(out).toBe(`${"🔥".repeat(7)}…`);
    expect(out).not.toMatch(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/u);
  });
});

describe("roomStreamAndCreationUx checklist progress", () => {
  it("returns zero progress for empty list without NaN", () => {
    expect(computeChecklistProgress([])).toEqual({
      total: 0,
      done: 0,
      review: 0,
      doing: 0,
      percent: 0,
      isComplete: false,
      label: "0 项",
    });
  });

  it.each([
    [["doing"], 0, 0, 1, 0, false, "0/1 · 0%"],
    [["needs_review"], 0, 1, 0, 0, false, "0/1 · 0%"],
    [["done"], 1, 0, 0, 100, true, "1/1 · 100%"],
    [["done", "doing"], 1, 0, 1, 50, false, "1/2 · 50%"],
    [["done", "needs_review", "doing"], 1, 1, 1, 33, false, "1/3 · 33%"],
    [["done", "done", "doing"], 2, 0, 1, 67, false, "2/3 · 67%"],
    [["done", "done", "done"], 3, 0, 0, 100, true, "3/3 · 100%"],
    [["done", "needs_review", "needs_review", "doing"], 1, 2, 1, 25, false, "1/4 · 25%"],
  ] as const)("computes progress for %j", (statuses, done, review, doing, percent, isComplete, label) => {
    const items = statuses.map((status) => ({ status }));
    expect(computeChecklistProgress(items)).toEqual({
      total: items.length,
      done,
      review,
      doing,
      percent,
      isComplete,
      label,
    });
  });
});

describe("roomStreamAndCreationUx stream jump label", () => {
  it.each([
    [0, 0, "回到最新消息 ↓"],
    [-3, 0, "回到最新消息 ↓"],
    [Number.NaN, 0, "回到最新消息 ↓"],
    [Number.POSITIVE_INFINITY, 0, "回到最新消息 ↓"],
    [1, 0, "1 条新消息 ↓"],
    [12.9, 0, "12 条新消息 ↓"],
    [0, 2, "回到最新消息 ↓ · 2 件等你拍板"],
    [3, 1, "3 条新消息 ↓ · 1 件等你拍板"],
    [0, -4, "回到最新消息 ↓"],
    [5, Number.NaN, "5 条新消息 ↓"],
    [2.7, 3.8, "2 条新消息 ↓ · 3 件等你拍板"],
  ] as const)("formatStreamJumpLabel(%s, %s) -> %j", (unread, decisions, expected) => {
    expect(formatStreamJumpLabel(unread, decisions)).toBe(expected);
  });
});

describe("roomStreamAndCreationUx calm wait and stalled recovery", () => {
  it.each([
    [-100, "刚等待片刻"],
    [0, "刚等待片刻"],
    [59_999, "刚等待片刻"],
    [Number.NaN, "刚等待片刻"],
    [Number.POSITIVE_INFINITY, "刚等待片刻"],
    [60_000, "已等待 1 分钟"],
    [180_000, "已等待 3 分钟"],
    [3_540_000, "已等待 59 分钟"],
    [3_600_000, "已等待 1 小时"],
    [3_660_000, "已等待 1 小时 1 分钟"],
    [7_500_000, "已等待 2 小时 5 分钟"],
  ] as const)("formatCalmWaitDuration(%s) -> %j", (ms, expected) => {
    expect(formatCalmWaitDuration(ms)).toBe(expected);
  });

  it.each([
    [0, "brief", "刚等待片刻"],
    [30_000, "brief", "刚等待片刻"],
    [60_000, "moderate", "已等待 1 分钟"],
    [299_999, "moderate", "已等待 4 分钟"],
    [300_000, "extended", "已等待 5 分钟"],
    [900_000, "extended", "已等待 15 分钟"],
  ] as const)("classifies stall severity for %sms as %s", (ms, severity, waitLabel) => {
    const summary = buildStalledRecoverySummary(ms, null, false);
    expect(summary.severity).toBe(severity);
    expect(summary.waitLabel).toBe(waitLabel);
    expect(summary.reassurance.length).toBeGreaterThan(0);
    expect(summary.nextHint).toContain("确认后再发送");
  });

  it("prioritizes retry guidance when hasError is true", () => {
    const summary = buildStalledRecoverySummary(120_000, "网络抖动", true);
    expect(summary.nextHint).toContain("重试这一步");
    expect(summary.nextHint).toContain("在这回答");
  });

  it("strips jargon and truncates long blocker hints calmly", () => {
    const summary = buildStalledRecoverySummary(120_000, "XMTP Agent 缺少确认".repeat(4), false);
    expect(summary.nextHint).not.toMatch(/XMTP|Agent/i);
    expect(summary.nextHint).toContain("…");
  });

  it.each([0, 60_000, 300_000, 1_200_000])("never emits alarmist jargon at %sms", (ms) => {
    const summary = buildStalledRecoverySummary(ms, "waiting", true);
    expect(`${summary.reassurance} ${summary.nextHint}`).not.toMatch(/崩溃|致命|crash|fatal|HTTP 500|stack/i);
  });
});

describe("roomStreamAndCreationUx seat guard and reassurance copy", () => {
  it("formats deduplicated jargon-free seat guard copy with default limit", () => {
    const copy = formatSeatGuardMessage(["小明", "小明", "  Agent Alpha  ", "  ", "阿澈"]);
    expect(copy.headline).toBe(`助手连续对话已达 ${DEFAULT_SEAT_GUARD_ROUND_LIMIT} 轮，已自动暂停发言。`);
    expect(copy.namesText).toBe("小明、助手Alpha、阿澈");
    expect(copy.detail).toBe("你发任意消息即可恢复（小明、助手Alpha、阿澈）。");
  });

  it.each([
    [1, 1],
    [10, 10],
    [0, DEFAULT_SEAT_GUARD_ROUND_LIMIT],
    [-2, DEFAULT_SEAT_GUARD_ROUND_LIMIT],
    [Number.NaN, DEFAULT_SEAT_GUARD_ROUND_LIMIT],
    [8.9, 8],
  ] as const)("normalizes seat guard round limit %s -> %s", (input, expected) => {
    expect(formatSeatGuardMessage([], input).headline).toContain(`${expected} 轮`);
  });

  it("omits parentheses when no assistant names remain", () => {
    const copy = formatSeatGuardMessage(["", "   ", "\u0000"]);
    expect(copy.namesText).toBe("");
    expect(copy.detail).toBe("你发任意消息即可恢复。");
  });

  it.each([
    [true, 3, "今天 10:00", "3 位成员", "核对时间：今天 10:00（只记在这台设备上）"],
    [true, 0, null, "这台设备和获批成员", null],
    [true, -5, "   ", "这台设备和获批成员", null],
    [false, 2, "刚才", "正在安静核对", "核对时间：刚才（只记在这台设备上）"],
    [false, 0, undefined, "正在安静核对", null],
  ] as const)("buildReassuranceCopy(%s, %s, %j)", (ready, count, checked, noteSub, checkedSub) => {
    const copy = buildReassuranceCopy(ready, count, checked);
    expect(copy.statusNote).toContain(noteSub);
    expect(copy.checkedLabel).toBe(checkedSub);
    expect(copy.statusNote).not.toMatch(/0x|XMTP|hex|指纹/i);
  });
});

describe("roomStreamAndCreationUx room status headlines and composer clearance", () => {
  it.each([
    ["connecting", {}, "正在连接加密对话…"],
    ["enableGroup", { binding: true }, "正在开启端到端加密…"],
    ["enableGroup", { binding: false }, "这个房间还没开启加密对话"],
    ["waitForGroup", {}, "等房主打开房间并开启加密对话"],
    ["awaitingApproval", {}, "入房申请已提交，等待房主批准"],
    ["awaitingAdd", {}, "这台设备的钥匙已登记"],
    ["notInGroup", { isOwner: true }, "这台设备的钥匙已更换，暂时无法解密原来的对话"],
    ["notInGroup", { isOwner: false }, "这台设备还看不到房间里的加密聊天"],
    ["inviteError", {}, "邀请链接核销失败"],
    ["error", { bindFailed: true }, "端到端加密开启失败"],
    ["error", { bindFailed: false }, "加密连接中断"],
  ] as const)("buildRoomStatusHeadline(%s, %j) -> %j", (kind, opts, expected) => {
    expect(buildRoomStatusHeadline(kind as RoomStatusHeadlineKind, opts)).toBe(expected);
  });

  it.each([
    [0, ROOM_SHELL_COMPOSER_GAP_PX, 0],
    [-20, ROOM_SHELL_COMPOSER_GAP_PX, 0],
    [Number.NaN, ROOM_SHELL_COMPOSER_GAP_PX, 0],
    [100, 8, 108],
    [100.1, 8, 109],
    [120, 0, 120],
    [120, -4, 120 + ROOM_SHELL_COMPOSER_GAP_PX],
    [120, 12.9, 132],
    [Number.POSITIVE_INFINITY, 8, 0],
  ] as const)("clampComposerClearancePx(%s, %s) -> %s", (h, gap, expected) => {
    expect(clampComposerClearancePx(h, gap)).toBe(expected);
  });
});

describe("roomStreamAndCreationUx room creation and template normalization", () => {
  it.each([
    ["", ""],
    ["   \t\n  ", ""],
    ["  本周\n\n代码评审  ", "本周 代码评审"],
    ["安全\u202e讨论\u0000室", "安全 讨论 室"],
    ["a".repeat(80), "a".repeat(DEFAULT_ROOM_NAME_MAX_LENGTH)],
    ["🚀".repeat(20), "🚀".repeat(20)],
  ] as const)("sanitizeRoomNameInput(%j) -> %j", (input, expected) => {
    expect(sanitizeRoomNameInput(input)).toBe(expected);
  });

  it("respects custom maxLength without splitting surrogate pairs", () => {
    expect(sanitizeRoomNameInput("🌟".repeat(10), 4)).toBe("🌟".repeat(4));
    expect(sanitizeRoomNameInput("hello world", 0)).toBe("h");
    expect(sanitizeRoomNameInput("hello world", Number.NaN)).toBe("hello world");
  });

  it.each([
    ["calendar.free_busy", true],
    ["GMAIL.SEND", true],
    ["custom.rule_1", true],
    ["", false],
    ["   ", false],
    ["__proto__", false],
    ["constructor", false],
    ["prototype", false],
    ["__PROTO__", false],
    ["bad key", false],
    ["bad\u0000key", false],
    ["bad\u202ekey", false],
    ["a".repeat(65), false],
  ] as const)("isSafeRuleKey(%j) -> %s", (key, expected) => {
    expect(isSafeRuleKey(key)).toBe(expected);
  });

  it("normalizes house rules and strips prototype-pollution keys and duplicate notes", () => {
    const rawScopes = Object.assign(Object.create(null) as Record<string, string>, {
      " Calendar.Free_Busy ": "ask",
      "gmail.send": "cannot",
      "__proto__": "cannot",
      "constructor": "ask",
      "prototype": "cannot",
      "unknown.mode": "allow",
      "has space": "ask",
      "": "ask",
    });
    const normalized = normalizeTemplateHouseRules(rawScopes, [
      "  第一条\n规则  ",
      "第一条 规则",
      "   ",
      "第二条\u202e规则",
    ]);
    expect(normalized.scopes).toEqual({
      "calendar.free_busy": "ask",
      "gmail.send": "cannot",
    });
    expect(Object.prototype.hasOwnProperty.call(normalized.scopes, "__proto__")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(normalized.scopes, "constructor")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(normalized.scopes, "prototype")).toBe(false);
    expect(normalized.notes).toEqual(["第一条 规则", "第二条 规则"]);
  });

  it.each([
    [null, "自由协作"],
    [{ key: "code_review", name: "代码评审" }, "代码把关"],
    [{ key: "custom", name: "安全Review" }, "代码把关"],
    [{ key: "brainstorm", name: "头脑风暴" }, "打开思路"],
    [{ key: "custom", name: "创意发散" }, "打开思路"],
    [{ key: "debate", name: "技术辩论" }, "看清取舍"],
    [{ key: "custom", name: "方案辩论" }, "看清取舍"],
    [{ key: "dev_team", name: "开发团队" }, "推进任务"],
    [{ key: "custom", name: "架构协作" }, "推进任务"],
    [{ key: "other", name: "日常讨论" }, "常用模板"],
  ] as const)("buildTemplateRecommendationMeta(%j) tags as %s", (template, expectedTag) => {
    const meta = buildTemplateRecommendationMeta(template);
    expect(meta.tag).toBe(expectedTag);
    expect(meta.audienceHint.length).toBeGreaterThan(4);
    expect(meta.audienceHint).not.toMatch(/XMTP|MCP|scope|Agent/i);
  });

  it.each([
    [[], 0, 0, 0, "暂无额外限制"],
    [[["a", "ask"]], 1, 1, 0, "1 项外部动作执行前会先请你确认"],
    [[["a", "cannot"], ["b", "cannot"]], 2, 0, 2, "2 项高风险动作默认不自动执行"],
    [[["a", "ask"], ["b", "cannot"], ["c", "ask"]], 3, 2, 1, "2 项先问你，1 项默认不自动执行"],
    [[["a", "invalid"], ["b", "ask"]], 1, 1, 0, "1 项外部动作执行前会先请你确认"],
  ] as const)("summarizeHouseRuleCounts(%j)", (entries, total, ask, cannot, summarySub) => {
    const res = summarizeHouseRuleCounts(entries);
    expect(res.total).toBe(total);
    expect(res.ask).toBe(ask);
    expect(res.cannot).toBe(cannot);
    expect(res.riskSummary).toContain(summarySub);
  });
});

describe("roomStreamAndCreationUx extended edge cases", () => {
  it.each([
    ["mailto:ops@example.com?subject=hello&body=world", "mailto"],
    ["https://sub.example.com:8443/rooms/1?filter=open#latest", "https"],
    ["http://localhost/api/ping", "http"],
    ["/rooms/r1/settings", "relative"],
    ["javascript:void(document.cookie)", "blocked"],
    ["data:text/plain;charset=utf-8,hello", "blocked"],
    ["vbscript:ExecuteGlobal(1)", "blocked"],
    ["https://example.com/\u202aevil", "blocked"],
  ] as const)("classifies extended URL case %s as %s", (url, expected) => {
    expect(classifyStreamUrlScheme(url)).toBe(expected);
  });

  it("strips control characters and keeps valid template text intact in buildTemplateRecommendationMeta", () => {
    const meta = buildTemplateRecommendationMeta({ key: "custom_ops", name: "运维\u0000巡检" });
    expect(meta.tag).toBe("常用模板");
    expect(meta.audienceHint).not.toMatch(/XMTP|MCP|scope|Agent|Webhook|Hub/i);
  });

  it("handles large mixed checklist arrays cleanly with exact rounding", () => {
    const items = [
      ...Array.from({ length: 7 }, () => ({ status: "done" as const })),
      ...Array.from({ length: 2 }, () => ({ status: "needs_review" as const })),
      { status: "doing" as const },
    ];
    expect(computeChecklistProgress(items)).toEqual({
      total: 10,
      done: 7,
      review: 2,
      doing: 1,
      percent: 70,
      isComplete: false,
      label: "7/10 · 70%",
    });
  });

  it("keeps stalled recovery reassurance identical for brief and moderate waits", () => {
    const brief = buildStalledRecoverySummary(5_000, null, false);
    const moderate = buildStalledRecoverySummary(90_000, null, false);
    expect(brief.reassurance).toBe(moderate.reassurance);
    expect(brief.severity).toBe("brief");
    expect(moderate.severity).toBe("moderate");
  });

  it("normalizes uppercase and padded house rule keys safely without mutating input", () => {
    const input = { "  TASK.RUN  ": "ask", "GMAIL.SEND": "cannot" };
    const snapshot = { ...input };
    const normalized = normalizeTemplateHouseRules(input, ["  注意  ", "注意"]);
    expect(input).toEqual(snapshot);
    expect(normalized.scopes).toEqual({ "task.run": "ask", "gmail.send": "cannot" });
    expect(normalized.notes).toEqual(["注意"]);
  });

  it("truncates mixed CJK and emoji room names cleanly", () => {
    expect(sanitizeRoomNameInput("设计评审🎉方案讨论🚀v2", 7)).toBe("设计评审🎉方案");
  });
});
