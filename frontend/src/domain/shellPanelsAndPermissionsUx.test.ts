import { describe, expect, it } from "vitest";
import {
  buildRoomSearchEmptyState,
  buildShortcutFilterEmptyState,
  clampCountBadge,
  clampInviteMaxUses,
  filterAndRankRooms,
  isSafePlainUiCopy,
  isUnsafeObjectKey,
  normalizePairingSteps,
  normalizePairingUrl,
  normalizeSearchText,
  plainAttentionLabel,
  plainCapabilityLabel,
  plainEncryptionLockStatus,
  plainHouseRuleDecision,
  plainPermissionErrorMessage,
  plainRevocationPhaseLabel,
  plainRoleLabel,
  plainRoleReversibility,
  resolveAssistantBrandPresentation,
  sanitizeCommandDisplay,
  splitSafeHighlightSegments,
  stripControlAndZeroWidth,
  summarizeHouseRulesPlain,
  summarizeInviteUrlPlain,
  summarizeSeatCounts,
  tokenizeSearchQuery,
  truncatePlainText,
} from "./shellPanelsAndPermissionsUx";

const VALID_ADDR = "0x1111111111111111111111111111111111111111";
const OTHER_ADDR = "0x2222222222222222222222222222222222222222";
const SYNTH_TOKEN = ["gh", "p_", "a".repeat(24)].join("");
const SYNTH_KEY = ["AK", "IA", "B".repeat(16)].join("");

describe("stripControlAndZeroWidth & normalizeSearchText", () => {
  it.each([
    ["", ""],
    ["   \t\n  ", ""],
    ["  Hello   WORLD  ", "hello world"],
    ["Ｆｕｌｌｗｉｄｔｈ　Ｔｅｘｔ", "fullwidth text"],
    ["a\u200Bb\u200Cc\u200Dd\uFEFFe", "abcde"],
    ["\u001b[31mRed\u001b[0m Text", "red text"],
    ["line1\u0000\u0007\u001fline2", "line1 line2"],
    [" 发布   冲刺 \t 2026 ", "发布 冲刺 2026"],
    ["\u007ftrimmed\u007f", "trimmed"],
  ])("normalizes %j to %j", (input, expected) => {
    expect(normalizeSearchText(input)).toBe(expected);
  });

  it.each([null, undefined, 0, 42, {}, []])("handles non-string input %j safely", (value) => {
    expect(normalizeSearchText(value)).toBe("");
    expect(stripControlAndZeroWidth(value)).toBe("");
  });

  it("strips ANSI and zero-width characters while keeping letter case", () => {
    expect(stripControlAndZeroWidth("\u001b[32mReady\u001b[0m\u200B Now")).toBe("Ready Now");
  });
});

describe("tokenizeSearchQuery & truncatePlainText", () => {
  it("deduplicates tokens and strips control noise", () => {
    expect(tokenizeSearchQuery("Alpha  beta ALPHA\tgamma\u200B beta")).toEqual(["alpha", "beta", "gamma"]);
  });

  it("caps token count at 12", () => {
    const many = Array.from({ length: 20 }, (_, i) => `tok${i}`).join(" ");
    expect(tokenizeSearchQuery(many)).toHaveLength(12);
  });

  it.each(["", "   ", null, undefined])("returns empty tokens for %j", (value) => {
    expect(tokenizeSearchQuery(value)).toEqual([]);
  });

  it.each([
    ["short", 10, "short"],
    ["1234567890", 10, "1234567890"],
    ["12345678901", 10, "123456789…"],
    ["产品发布冲刺讨论群", 5, "产品发布…"],
    ["  hello \u0000 world  ", 20, "hello world"],
    ["", 5, ""],
  ])("truncates %j (max %d) to %j", (input, max, expected) => {
    expect(truncatePlainText(input, max)).toBe(expected);
  });

  it("handles invalid maxChars values gracefully", () => {
    expect(truncatePlainText("abc", 0)).toBe("…");
    expect(truncatePlainText("abc", -5)).toBe("…");
    expect(truncatePlainText("abc", Number.NaN)).toBe("abc");
  });
});

describe("splitSafeHighlightSegments", () => {
  it("returns empty array for empty text", () => {
    expect(splitSafeHighlightSegments("", "foo")).toEqual([]);
    expect(splitSafeHighlightSegments(null, "foo")).toEqual([]);
  });

  it("returns single unmatched segment when query is blank", () => {
    expect(splitSafeHighlightSegments("发布冲刺", "   ")).toEqual([{ text: "发布冲刺", matched: false }]);
  });

  it("highlights case-insensitively while preserving original casing", () => {
    expect(splitSafeHighlightSegments("Hello Parlor World", "parlor")).toEqual([
      { text: "Hello ", matched: false },
      { text: "Parlor", matched: true },
      { text: " World", matched: false },
    ]);
  });

  it("merges overlapping tokens cleanly", () => {
    expect(splitSafeHighlightSegments("abcdef", "abc bcd")).toEqual([
      { text: "abcd", matched: true },
      { text: "ef", matched: false },
    ]);
  });

  it("highlights multiple occurrences and CJK text", () => {
    expect(splitSafeHighlightSegments("发布准备与发布复盘", "发布")).toEqual([
      { text: "发布", matched: true },
      { text: "准备与", matched: false },
      { text: "发布", matched: true },
      { text: "复盘", matched: false },
    ]);
  });

  it("never builds HTML even when query or text contains angle brackets", () => {
    const segs = splitSafeHighlightSegments("<script>alert(1)</script>", "script");
    expect(segs.map((s) => s.text).join("")).toBe("<script>alert(1)</script>");
    expect(segs.some((s) => s.matched && s.text === "script")).toBe(true);
  });

  it("falls back safely when lowercasing changes UTF-16 length", () => {
    const source = "İSTANBUL";
    const segs = splitSafeHighlightSegments(source, "istanbul");
    expect(segs.map((s) => s.text).join("")).toBe(source);
  });
});

describe("buildRoomSearchEmptyState & buildShortcutFilterEmptyState", () => {
  it("guides users to create a room when there are no rooms", () => {
    const state = buildRoomSearchEmptyState("anything", false);
    expect(state.title).toBe("还没有房间");
    expect(state.actionLabel).toBe("新建房间");
    expect(state.queryPreview).toBe("");
    expect(isSafePlainUiCopy(`${state.title} ${state.hint}`)).toBe(true);
  });

  it("returns warm fallback when rooms exist and query is blank", () => {
    const state = buildRoomSearchEmptyState("   ", true);
    expect(state.title).toBe("没有找到匹配的房间");
    expect(state.actionLabel).toBe("清空筛选");
  });

  it("truncates long search previews and strips control chars", () => {
    const state = buildRoomSearchEmptyState(`x\u0007${"中".repeat(60)}`, true);
    expect(Array.from(state.queryPreview).length).toBeLessThanOrEqual(40);
    expect(state.title).toContain(state.queryPreview);
    expect(state.title).not.toContain("\u0007");
  });

  it("builds plain-language shortcut empty states with and without query", () => {
    const blank = buildShortcutFilterEmptyState("");
    expect(blank.actionLabel).toBe("显示全部快捷键");
    const filled = buildShortcutFilterEmptyState("撤销");
    expect(filled.hint).toContain("撤销");
    expect(isSafePlainUiCopy(`${filled.title} ${filled.hint}`)).toBe(true);
  });
});

describe("filterAndRankRooms", () => {
  const rooms = [
    { id: "1", name: "产品发布会", desc: "下周上线" },
    { id: "2", name: "发布", desc: "总控" },
    { id: "3", name: "内部复盘", desc: "包含发布总结" },
    { id: "4", name: "发布会现场", desc: "场地" },
  ];

  it("returns a shallow copy of all rooms for blank query", () => {
    const out = filterAndRankRooms(rooms, "  ", (r) => [r.name, r.desc]);
    expect(out).toEqual(rooms);
    expect(out).not.toBe(rooms);
  });

  it("ranks exact > prefix > substring > secondary field stably", () => {
    const out = filterAndRankRooms(rooms, "发布", (r) => [r.name, r.desc]);
    expect(out.map((r) => r.id)).toEqual(["2", "4", "1", "3"]);
  });

  it("supports multi-token AND matching across fields", () => {
    const out = filterAndRankRooms(rooms, "发布 场地", (r) => [r.name, r.desc]);
    expect(out.map((r) => r.id)).toEqual(["4"]);
  });

  it("returns empty array when nothing matches", () => {
    expect(filterAndRankRooms(rooms, "完全不存在", (r) => [r.name, r.desc])).toEqual([]);
  });
});

describe("clampCountBadge & plainAttentionLabel & isSafePlainUiCopy", () => {
  it.each([
    [0, ""],
    [-3, ""],
    [Number.NaN, ""],
    [Number.POSITIVE_INFINITY, ""],
    [1, "1"],
    [9, "9"],
    [99, "99"],
    [100, "99+"],
    [5000, "99+"],
    [4.9, "4"],
    ["5", ""],
    [null, ""],
  ])("clamps badge %j to %j", (value, expected) => {
    expect(clampCountBadge(value)).toBe(expected);
  });

  it("supports custom max bound", () => {
    expect(clampCountBadge(12, 9)).toBe("9+");
    expect(clampCountBadge(9, 9)).toBe("9");
  });

  it.each([
    ["decide", 3, "等你拍板 3"],
    ["blocked", 2, "等你拍板 2"],
    ["decide", 0, "等你拍板"],
    ["review", 1, "已完成 1"],
    ["review", 0, "已完成"],
    ["working", 120, "正在处理 99+"],
    ["idle", 5, "空闲"],
    ["unknown", 5, "空闲"],
  ])("formats attention label (%s, %d) as %s", (kind, count, expected) => {
    expect(plainAttentionLabel(kind, count)).toBe(expected);
  });

  it.each([
    ["只有房内成员能看，已加密核对。", true],
    ["请检查 XMTP 地址", false],
    ["配置 MCP 服务", false],
    ["填写 Webhook 地址", false],
    ["调用 Hub API 失败", false],
    ["缺少 scope 权限", false],
    ["地址 0xabcd 异常", false],
    ["打开 vault 解锁", false],
    ["需要 EIP-191 签名", false],
  ])("checks plain UI copy %j => %s", (text, expected) => {
    expect(isSafePlainUiCopy(text)).toBe(expected);
  });
});

describe("Permissions: prototype safety, roles, bounds & house rules", () => {
  it.each([
    ["__proto__", true],
    ["constructor", true],
    ["prototype", true],
    ["  __PROTO__  ", true],
    ["toString", true],
    ["valueOf", true],
    ["hasOwnProperty", true],
    ["", true],
    ["   ", true],
    ["gmail.send", false],
    ["task.run", false],
  ])("detects unsafe object key %j => %s", (key, expected) => {
    expect(isUnsafeObjectKey(key)).toBe(expected);
  });

  it.each([
    [0, 1],
    [-10, 1],
    [1, 1],
    [5.9, 5],
    [32, 32],
    [99, 32],
    [Number.NaN, 1],
    [Number.POSITIVE_INFINITY, 1],
    ["12", 1],
    [null, 1],
    [undefined, 1],
  ])("clamps invite maxUses %j to %d", (input, expected) => {
    expect(clampInviteMaxUses(input)).toBe(expected);
  });

  it.each([
    ["owner", "管理员"],
    ["member", "成员"],
    ["viewer", "观察者"],
    ["__proto__", "成员"],
    ["constructor", "成员"],
    ["unknown", "成员"],
    [null, "成员"],
  ])("maps role %j to plain label %s", (role, expected) => {
    expect(plainRoleLabel(role)).toBe(expected);
  });

  it.each(["owner", "member", "viewer", "__proto__", "unknown"])("provides reversible plain copy for role %s", (role) => {
    const info = plainRoleReversibility(role);
    expect(info.reversible).toBe(true);
    expect(isSafePlainUiCopy(`${info.label} ${info.badge} ${info.hint}`)).toBe(true);
  });

  it("maps house rule decisions cleanly", () => {
    expect(plainHouseRuleDecision("cannot").riskLevel).toBe("block");
    expect(plainHouseRuleDecision("cannot").label).toBe("建议一律禁止");
    expect(plainHouseRuleDecision("ask").riskLevel).toBe("confirm");
    expect(plainHouseRuleDecision("unexpected").decision).toBe("ask");
  });

  it.each([
    ["gmail.send", "对外发邮件"],
    ["calendar.free_busy", "查看日历忙闲"],
    ["email.receipt", "读取邮件回执"],
    ["task.run", "执行后台任务"],
    ["files.read", "读取房间资料"],
    ["files.write", "整理房间文件"],
    ["__proto__", "自定义操作"],
    ["unknown.cap", "自定义操作"],
  ])("maps capability %j to plain label %s", (key, expected) => {
    expect(plainCapabilityLabel(key)).toBe(expected);
  });

  it("summarizes house rules safely without leaking prototype keys or jargon", () => {
    const scopes = Object.create(null) as Record<string, unknown>;
    scopes["gmail.send"] = "ask";
    scopes["task.run"] = "cannot";
    scopes["__proto__"] = "cannot";
    scopes["constructor"] = "ask";
    scopes["prototype"] = "cannot";

    const summary = summarizeHouseRulesPlain({
      scopes,
      notes: ["发布前先通知我", "   ", 42],
    });
    expect(summary.totalCount).toBe(2);
    expect(summary.confirmCount).toBe(1);
    expect(summary.blockCount).toBe(1);
    expect(summary.noteCount).toBe(1);
    expect(summary.items.map((item) => item.plainLabel)).toEqual(["对外发邮件", "执行后台任务"]);
    expect(isSafePlainUiCopy(summary.headline)).toBe(true);
    expect(summary.items.every((item) => isSafePlainUiCopy(item.plainLabel))).toBe(true);
  });

  it("handles empty or null house rules", () => {
    const summary = summarizeHouseRulesPlain(null);
    expect(summary.totalCount).toBe(0);
    expect(summary.noteCount).toBe(0);
    expect(isSafePlainUiCopy(summary.headline)).toBe(true);
  });
});

describe("Invite URL summary, seat counts, lock status & errors", () => {
  it("summarizes valid https invite URLs with tail-only token", () => {
    const res = summarizeInviteUrlPlain("https://parlor.example/rooms/r1?invite=secret-token-9876");
    expect(res).toEqual({
      summary: "parlor.example · 链接尾号 9876",
      host: "parlor.example",
      tail: "9876",
      safe: true,
    });
    expect(res.summary).not.toContain("secret-token");
  });

  it.each([
    "javascript:alert(1)",
    "data:text/html,<script>",
    "ftp://example.com/file",
  ])("rejects unsafe invite URL protocol %s", (url) => {
    const res = summarizeInviteUrlPlain(url);
    expect(res.safe).toBe(false);
    expect(res.tail).toBe("");
  });

  it("handles malformed or empty invite URLs", () => {
    expect(summarizeInviteUrlPlain("not-a-url").safe).toBe(false);
    expect(summarizeInviteUrlPlain("").safe).toBe(false);
  });

  it("counts humans, assistants, owners and encryption locks safely", () => {
    const counts = summarizeSeatCounts([
      { user_type: "human", role: "owner", xmtp_address: VALID_ADDR },
      { user_type: "human", role: "member", xmtp_address: null },
      { user_type: "agent", role: "member", xmtp_address: OTHER_ADDR },
      { user_type: "assistant", role: "viewer", xmtp_address: "bad" },
    ]);
    expect(counts).toEqual({
      totalCount: 4,
      humanCount: 2,
      assistantCount: 2,
      ownerCount: 1,
      verifiedLockCount: 2,
      pendingLockCount: 2,
    });
  });

  it("handles null seat list", () => {
    expect(summarizeSeatCounts(null).totalCount).toBe(0);
  });

  it("models all four Signal/Tailscale encryption lock states in plain copy", () => {
    const plain = plainEncryptionLockStatus({ isEncrypted: false });
    expect(plain.state).toBe("unencrypted");
    const verified = plainEncryptionLockStatus({ isEncrypted: true, boundAddress: VALID_ADDR });
    expect(verified.state).toBe("verified");
    expect(verified.tone).toBe("jade");
    const rebind = plainEncryptionLockStatus({ isEncrypted: true, boundAddress: VALID_ADDR, unlockedAddress: OTHER_ADDR });
    expect(rebind.state).toBe("needs-rebind");
    expect(rebind.title).toContain("换了新钥匙");
    const missing = plainEncryptionLockStatus({ isEncrypted: true, boundAddress: null, unlockedAddress: null });
    expect(missing.state).toBe("missing");

    for (const vm of [plain, verified, rebind, missing]) {
      expect(isSafePlainUiCopy(`${vm.badge} ${vm.title} ${vm.summary}`)).toBe(true);
      expect(`${vm.title} ${vm.summary}`).not.toContain("0x");
    }
  });

  it.each([
    ["sync", "正在同步加密群成员"],
    ["remove", "正在移出加密群"],
    ["verify", "正在重新核对群成员"],
    ["confirm", "正在记录撤权确认"],
    ["notify", "正在通知其他成员刷新"],
    ["__proto__", "正在收尾移出操作"],
    [null, "正在收尾移出操作"],
  ])("maps revocation phase %j to %s", (phase, expected) => {
    expect(plainRevocationPhaseLabel(phase)).toBe(expected);
  });

  it.each([
    [401, "登录状态已过期，请重新登录后再试"],
    [403, "无权限查看成员列表"],
    [404, "没有找到对应的房间或成员"],
    [409, "成员状态刚发生变化，请刷新后再试"],
    [429, "操作有点频繁，请稍等几秒再试"],
    [502, "服务暂时忙碌，请稍后再试"],
    [500, "服务暂时忙碌，请稍后再试"],
  ])("maps HTTP status %d to calm Chinese error", (status, expected) => {
    expect(plainPermissionErrorMessage(status)).toBe(expected);
  });

  it("uses sanitized fallback for unknown HTTP status", () => {
    expect(plainPermissionErrorMessage(null, "自定义提示\u0007")).toBe("自定义提示");
    expect(plainPermissionErrorMessage(null, "")).toBe("操作没有成功，请稍后再试");
  });
});

describe("Command display sanitization, pairing URL, steps & brand presentation", () => {
  it("redacts invite, pair, Bearer, and synthetic token patterns", () => {
    const cmd = `curl https://parlor.example/join?invite=supersecret99 --pair 'mpc_1234' -H "Authorization: Bearer abcdef123456" ${SYNTH_TOKEN} ${SYNTH_KEY}`;
    const res = sanitizeCommandDisplay(cmd);
    expect(res.redactedCount).toBe(5);
    expect(res.safeText).not.toContain("supersecret99");
    expect(res.safeText).not.toContain("mpc_1234");
    expect(res.safeText).not.toContain("abcdef123456");
    expect(res.safeText).not.toContain(SYNTH_TOKEN);
    expect(res.safeText).not.toContain(SYNTH_KEY);
    expect(res.safeText).toContain("invite=***");
  });

  it("strips ANSI and control characters while keeping newlines for multiline commands", () => {
    const res = sanitizeCommandDisplay("\u001b[32mline1\u001b[0m\r\nline2\u0000!");
    expect(res.hadControlChars).toBe(true);
    expect(res.isMultiLine).toBe(true);
    expect(res.safeText).toBe("line1\nline2!");
  });

  it("returns empty summary for empty or non-string command", () => {
    expect(sanitizeCommandDisplay("")).toEqual({
      safeText: "",
      redactedCount: 0,
      hadControlChars: false,
      isMultiLine: false,
    });
    expect(sanitizeCommandDisplay(null).safeText).toBe("");
  });

  it("normalizes valid pairing URLs and hides raw invite token in displayText", () => {
    const res = normalizePairingUrl("  https://parlor.example/pair?invite=topsecret8842\u200B  ");
    expect(res.valid).toBe(true);
    expect(res.host).toBe("parlor.example");
    expect(res.protocol).toBe("https:");
    expect(res.displayText).toContain("尾号 8842");
    expect(res.displayText).not.toContain("topsecret");
  });

  it.each([
    "",
    "javascript:alert(1)",
    "data:text/plain,hi",
    "vbscript:msgbox(1)",
    "not a url",
  ])("rejects invalid pairing URL %j", (raw) => {
    expect(normalizePairingUrl(raw).valid).toBe(false);
  });

  it("normalizes pairing steps monotonically", () => {
    const steps = normalizePairingSteps([
      { id: "a", label: "选助手", done: true },
      { id: "b", label: "配对", done: false },
      { id: "c", label: "发消息", done: false },
    ]);
    expect(steps.map((s) => s.status)).toEqual(["done", "current", "upcoming"]);
    expect(steps[0].progressPercent).toBe(33);
  });

  it("clamps explicit activeIndex within bounds", () => {
    const stepsLow = normalizePairingSteps([{ id: "a", label: "A" }, { id: "b", label: "B" }], -5);
    expect(stepsLow.map((s) => s.status)).toEqual(["current", "upcoming"]);
    const stepsHigh = normalizePairingSteps([{ id: "a", label: "A" }, { id: "b", label: "B" }], 99);
    expect(stepsHigh.map((s) => s.status)).toEqual(["done", "current"]);
  });

  it("marks all steps done when all input steps are done", () => {
    const steps = normalizePairingSteps([
      { id: "a", label: "A", done: true },
      { id: "b", label: "B", done: true },
    ]);
    expect(steps.every((s) => s.status === "done")).toBe(true);
    expect(steps[0].progress).toBe(1);
    expect(steps[0].progressPercent).toBe(100);
  });

  it("returns empty array for empty or null pairing steps", () => {
    expect(normalizePairingSteps([])).toEqual([]);
    expect(normalizePairingSteps(null)).toEqual([]);
  });

  it.each([
    ["Claude Code", "claude-code", "CC", "amber"],
    ["Gemini CLI", "gemini-cli", "GC", "jade"],
    ["Codex 助手", "codex", "C", "ink"],
    ["Grok Bot", "grok", "GB", "neutral"],
    ["Cursor", "cursor", "C", "ink"],
    ["DeepSeek", "deepseek", "D", "neutral"],
    ["Qwen", "qwen", "Q", "neutral"],
    ["Kimi", "kimi", "K", "neutral"],
    ["OpenCode", "opencode", "O", "ink"],
    ["OpenAI", "openai", "O", "ink"],
    ["ChatGPT", "openai", "C", "ink"],
    ["Claude Web", "claude", "CW", "amber"],
    ["Gemini", "gemini", "G", "jade"],
    ["我的助手", null, "我", "neutral"],
    ["   ", null, "助", "neutral"],
  ])("resolves brand presentation for %j", (name, brandId, monogram, tone) => {
    const res = resolveAssistantBrandPresentation(name);
    expect(res.brandId).toBe(brandId);
    expect(res.monogram).toBe(monogram);
    expect(res.tone).toBe(tone);
    expect(isSafePlainUiCopy(res.accessLabel)).toBe(true);
  });

  it("handles emoji and symbol-only assistant names without breaking monogram", () => {
    const res = resolveAssistantBrandPresentation("🤖 Bot");
    expect(Array.from(res.monogram).length).toBeGreaterThanOrEqual(1);
    expect(res.brandId).toBeNull();
  });

  it("strips control chars from assistant display name", () => {
    const res = resolveAssistantBrandPresentation("Claude\u0007 Code\u200B");
    expect(res.brandId).toBe("claude-code");
    expect(res.displayName).toBe("Claude Code");
  });
});

describe("Additional edge-case & integration invariants", () => {
  it.each([
    ["  hello  ", "hello", "hello"],
    ["A\tB\nC", "a b c", "a b c"],
    ["①②③", "123", "123"],
    ["ａｂｃ", "abc", "abc"],
    ["  发布　冲刺  ", "发布 冲刺", "发布 冲刺"],
    ["\u001b[1;34mBlue\u001b[0m", "blue", "blue"],
  ])("normalizes Unicode & control sequence %j", (raw, expected) => {
    expect(normalizeSearchText(raw)).toBe(expected);
  });

  it.each([
    ["https://parlor.example/rooms/a", "parlor.example · 链接尾号 ms/a", true],
    ["http://localhost:5173/rooms/test?invite=xyz1234", "localhost:5173 · 链接尾号 1234", true],
    ["https://parlor.example/?invite=ab", "parlor.example · 链接尾号 ab", true],
    ["https://parlor.example/", "parlor.example · 链接尾号 /", true],
    ["mailto:test@example.com", "邀请链接格式不可用，请重新生成", false],
    ["file:///etc/passwd", "邀请链接格式不可用，请重新生成", false],
  ])("summarizes invite URL %j cleanly", (url, expectedSummary, expectedSafe) => {
    const res = summarizeInviteUrlPlain(url);
    expect(res.safe).toBe(expectedSafe);
    expect(res.summary).toBe(expectedSummary);
  });

  it.each([
    ["http://127.0.0.1:8790/pair?code=secret9988", "127.0.0.1:8790/pair · 尾号 9988"],
    ["https://parlor.example/join?pair=abcd5566", "parlor.example/join · 尾号 5566"],
    ["https://parlor.example/", "parlor.example"],
    ["https://parlor.example/connect", "parlor.example/connect"],
  ])("normalizes pairing URL display text for %j", (raw, expectedDisplay) => {
    const res = normalizePairingUrl(raw);
    expect(res.valid).toBe(true);
    expect(res.displayText).toBe(expectedDisplay);
  });

  it.each([
    ["--pair abc123", "--pair ***"],
    ["-Pair 'xyz789'", "-Pair '***'"],
    ["--pair \"double99\"", "--pair \"***\""],
    ["curl -H 'Authorization: Bearer tok_1234567890'", "curl -H 'Authorization: Bearer ***'"],
    ["echo clean command", "echo clean command"],
    ["https://a.example/r?a=1&invite=secret_tok_99&b=2", "https://a.example/r?a=1&invite=***&b=2"],
  ])("sanitizes command %j to %j", (cmd, expected) => {
    expect(sanitizeCommandDisplay(cmd).safeText).toBe(expected);
  });

  it.each([
    [1, "1"],
    [50, "50"],
    [98, "98"],
    [99, "99"],
    [100, "99+"],
    [101, "99+"],
    [999, "99+"],
    [-1, ""],
  ])("badge count %d => %j", (n, expected) => {
    expect(clampCountBadge(n)).toBe(expected);
  });

  it("rejects custom max <= 0 safely by falling back to 99", () => {
    expect(clampCountBadge(50, 0)).toBe("50");
    expect(clampCountBadge(150, -5)).toBe("99+");
  });

  it("formats multiple house rules headline with confirm, block and notes", () => {
    const res = summarizeHouseRulesPlain({
      scopes: { "gmail.send": "ask", "files.read": "ask", "task.run": "cannot" },
      notes: ["不要动生产数据", "周报放周五"],
    });
    expect(res.headline).toBe("当前约定：2 项需当场确认 · 1 项建议禁止 · 2 条补充约定");
    expect(isSafePlainUiCopy(res.headline)).toBe(true);
  });

  it("formats notes-only house rules headline cleanly", () => {
    const res = summarizeHouseRulesPlain({ notes: ["先征求意见"] });
    expect(res.totalCount).toBe(0);
    expect(res.noteCount).toBe(1);
    expect(res.headline).toBe("当前约定：1 条补充约定");
  });

  it("handles missing or non-array notes safely", () => {
    const res = summarizeHouseRulesPlain({ scopes: { "task.run": "cannot" }, notes: undefined });
    expect(res.noteCount).toBe(0);
    expect(res.blockCount).toBe(1);
  });

  it("ignores non-string keys and trims mixed-case capability keys", () => {
    const res = summarizeHouseRulesPlain({ scopes: { "  GMAIL.SEND  ": "cannot" } });
    expect(res.items).toHaveLength(1);
    expect(res.items[0]?.plainLabel).toBe("对外发邮件");
    expect(res.items[0]?.decision).toBe("cannot");
  });

  it("gives distinct ids/labels fallback when pairing step fields are blank", () => {
    const res = normalizePairingSteps([{ id: "  ", label: "" }]);
    expect(res[0]?.id).toBe("step-1");
    expect(res[0]?.label).toBe("第 1 步");
  });

  it("handles non-positive and NaN activeIndex cleanly in normalizePairingSteps", () => {
    const res = normalizePairingSteps(
      [{ id: "a", label: "A", done: false }, { id: "b", label: "B", done: false }],
      Number.NaN,
    );
    expect(res.map((s) => s.status)).toEqual(["current", "upcoming"]);
  });

  it("returns invalid encryption lock when bound address is malformed", () => {
    const res = plainEncryptionLockStatus({ isEncrypted: true, boundAddress: "not-hex", unlockedAddress: null });
    expect(res.state).toBe("missing");
  });

  it("returns needs-rebind when unlocked address is valid and bound address is missing", () => {
    const res = plainEncryptionLockStatus({ isEncrypted: true, boundAddress: null, unlockedAddress: VALID_ADDR });
    expect(res.state).toBe("needs-rebind");
    expect(res.actionLabel).toBe("核对并绑定当前设备");
  });

  it("matches bound and unlocked addresses case-insensitively", () => {
    const res = plainEncryptionLockStatus({
      isEncrypted: true,
      boundAddress: VALID_ADDR.toLowerCase(),
      unlockedAddress: VALID_ADDR.toUpperCase().replace("0X", "0x"),
    });
    expect(res.state).toBe("verified");
  });
});
