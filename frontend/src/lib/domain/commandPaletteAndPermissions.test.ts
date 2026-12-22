import { describe, expect, it } from "vitest";
import {
  COMMAND_GROUP_META,
  COMMAND_GROUP_ORDER,
  DEFAULT_EMPTY_PALETTE_SUGGESTIONS,
  DEFAULT_SUBMIT_LOCK_TTL_MS,
  acquireSubmitLock,
  auditPermissionPosture,
  buildEmptyStateSuggestions,
  canFirePaletteTriageHotkey,
  clampUnreadCount,
  classifyActionCardRisk,
  classifyInviteHealth,
  computeRemainingInviteUses,
  containsForbiddenJargon,
  createSubmitLockState,
  describeMemberAccessInPlainLanguage,
  describeRailBadgeAria,
  describeRedemptionRequest,
  describeUnlockSecurityState,
  detectHouseRuleConflicts,
  explainRoleCapabilities,
  formatGroupCountLabel,
  formatInviteCountdownPlain,
  formatInviteQuotaPlain,
  formatUnreadBadgeText,
  isRoleEscalation,
  isSubmitLockActive,
  matchPaletteCandidate,
  movePaletteSelection,
  normalizeAccessRole,
  normalizeSearchInput,
  pruneExpiredSubmitLocks,
  rankAndGroupPaletteEntries,
  recommendLeastPrivilegeRole,
  releaseSubmitLock,
  resolveSafeSelection,
  resolveStrictestDecision,
  sanitizePaletteLabel,
  summarizeActionCardProgress,
  summarizeConflictMarkers,
  type RankablePaletteCandidate,
} from "./commandPaletteAndPermissions";

const SAMPLE_CANDIDATES: readonly RankablePaletteCandidate[] = [
  {
    key: "room:sprint",
    label: "发布冲刺 · 登录修复",
    hint: "3 位助手在线",
    group: "rooms",
    pinyinInitials: ["fbcc", "dlxf"],
    aliases: ["login", "release"],
    priority: 0,
    recentRank: 1,
  },
  {
    key: "room:weekly",
    label: "周报与材料整理",
    hint: "已完成",
    group: "rooms",
    pinyinInitials: ["zbyclzl"],
    aliases: ["weekly", "report"],
    priority: 1,
    recentRank: 0,
  },
  {
    key: "attn:1",
    label: "Gemini CLI 申请加入",
    hint: "等你拍板",
    group: "attention",
    pinyinInitials: ["sqjr"],
    aliases: ["approve", "join"],
    priority: 0,
  },
  {
    key: "asst:agents",
    label: "去助手页",
    hint: "管理云端和电脑助手",
    group: "assistants",
    pinyinInitials: ["qzsy", "zsy"],
    aliases: ["agents", "assistant"],
    priority: 0,
  },
  {
    key: "act:create",
    label: "新建房间",
    hint: "开一个协作房间",
    group: "actions",
    pinyinInitials: ["xjfj"],
    aliases: ["new room", "create"],
    priority: 0,
  },
  {
    key: "act:theme",
    label: "切换到深色外观",
    hint: "立即切换外观",
    group: "actions",
    pinyinInitials: ["qhdsswg", "ss"],
    aliases: ["dark", "theme"],
    priority: 1,
  },
];

describe("plain-language and sanitization helpers", () => {
  it.each([
    "XMTP group error",
    "vault locked",
    "e2ee handshake",
    "webhook failed",
    "jsonrpc -32000",
    "payload invalid",
    "missing token",
    "scope denied",
    "redemption pending",
    "RBAC rule",
    "/api/rooms/123",
    "0x1234567890abcdef1234567890abcdef12345678",
  ])("flags engineering jargon term: %s", (text) => {
    expect(containsForbiddenJargon(text)).toBe(true);
  });

  it.each(["等你拍板", "新建房间", "只在这台设备解开", "还有 2 小时失效", ""])(
    "accepts plain Chinese copy without jargon: %s",
    (text) => {
      expect(containsForbiddenJargon(text)).toBe(false);
    },
  );

  it("handles non-string inputs safely in containsForbiddenJargon", () => {
    expect(containsForbiddenJargon(null)).toBe(false);
    expect(containsForbiddenJargon(undefined)).toBe(false);
    expect(containsForbiddenJargon(42)).toBe(false);
  });

  it("sanitizes control chars, collapses whitespace, and truncates long labels", () => {
    expect(sanitizePaletteLabel("  发布\n\t冲刺  \u0007")).toBe("发布 冲刺");
    expect(sanitizePaletteLabel("一二三四五六七八", "兜底", 4)).toBe("一二三…");
    expect(sanitizePaletteLabel("abcdef", "兜底", 1)).toBe("…");
    expect(sanitizePaletteLabel("   ", "空标题")).toBe("空标题");
    expect(sanitizePaletteLabel(null, "兜底")).toBe("兜底");
  });

  it("normalizes full-width, uppercase, whitespace, and control chars in queries", () => {
    expect(normalizeSearchInput("  ＡＢＣ  \t １２\n")).toBe("abc12");
    expect(normalizeSearchInput("  新 建\u0000房 间 ")).toBe("新建房间");
    expect(normalizeSearchInput(undefined)).toBe("");
    expect(normalizeSearchInput(123)).toBe("");
  });
});

describe("command palette ranking, pinyin/alias matching, and grouping", () => {
  it("defines all four Direction C groups in canonical order with plain titles", () => {
    expect(COMMAND_GROUP_ORDER).toEqual(["rooms", "attention", "assistants", "actions"]);
    for (const id of COMMAND_GROUP_ORDER) {
      expect(containsForbiddenJargon(COMMAND_GROUP_META[id].title)).toBe(false);
      expect(containsForbiddenJargon(COMMAND_GROUP_META[id].emptyHint)).toBe(false);
    }
  });

  it("matches exact label better than prefix, prefix better than substring, substring better than subsequence", () => {
    const exact = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "新建房间");
    const prefix = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "新建");
    const substr = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "建房");
    const subseq = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "新间");
    expect(exact?.score).toBeLessThan(prefix!.score);
    expect(prefix?.score).toBeLessThan(substr!.score);
    expect(substr?.score).toBeLessThan(subseq!.score);
    expect(exact?.matchKind).toBe("exact");
    expect(prefix?.matchKind).toBe("prefix");
    expect(substr?.matchKind).toBe("substring");
    expect(subseq?.matchKind).toBe("subsequence");
  });

  it("matches pinyin initials exactly and by prefix", () => {
    const exact = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "xjfj");
    const prefix = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "xj");
    expect(exact?.matchKind).toBe("alias");
    expect(prefix?.matchKind).toBe("alias");
    expect(exact!.score).toBeLessThan(prefix!.score);
  });

  it("matches English aliases case-insensitively and ignores spaces", () => {
    const match = matchPaletteCandidate(SAMPLE_CANDIDATES[4], "NEWROOM");
    expect(match).not.toBeNull();
    expect(match?.matchKind).toBe("alias");
  });

  it("matches hint text at lower priority than label", () => {
    const hintMatch = matchPaletteCandidate(SAMPLE_CANDIDATES[0], "在线");
    const labelMatch = matchPaletteCandidate(SAMPLE_CANDIDATES[0], "发布");
    expect(hintMatch).not.toBeNull();
    expect(labelMatch!.score).toBeLessThan(hintMatch!.score);
  });

  it("returns null when query matches nothing", () => {
    expect(matchPaletteCandidate(SAMPLE_CANDIDATES[4], "完全不存在的词")).toBeNull();
  });

  it("returns neutral score for empty query", () => {
    const empty = matchPaletteCandidate(SAMPLE_CANDIDATES[0], "   ");
    expect(empty?.score).toBe(0);
    expect(empty?.matchKind).toBe("none");
  });

  it("groups candidates in canonical order and orders empty-query rooms by recentRank", () => {
    const groups = rankAndGroupPaletteEntries(SAMPLE_CANDIDATES, "");
    expect(groups.map((g) => g.id)).toEqual(["rooms", "attention", "assistants", "actions"]);
    expect(groups[0].items.map((item) => item.key)).toEqual(["room:weekly", "room:sprint"]);
    expect(groups[0].countLabel).toBe("2 项");
  });

  it("deduplicates entries with identical keys deterministically", () => {
    const dupes = [SAMPLE_CANDIDATES[4], { ...SAMPLE_CANDIDATES[4], label: "重复项" }];
    const groups = rankAndGroupPaletteEntries(dupes, "");
    expect(groups).toHaveLength(1);
    expect(groups[0].items).toHaveLength(1);
    expect(groups[0].items[0].label).toBe("新建房间");
  });

  it("promotes the group with the best fuzzy score when searching", () => {
    const groups = rankAndGroupPaletteEntries(SAMPLE_CANDIDATES, "dark");
    expect(groups[0].id).toBe("actions");
    expect(groups[0].items[0].key).toBe("act:theme");
  });

  it("returns empty array for empty or non-array inputs", () => {
    expect(rankAndGroupPaletteEntries([], "test")).toEqual([]);
    expect(rankAndGroupPaletteEntries(null as unknown as RankablePaletteCandidate[], "")).toEqual([]);
  });

  it("formats group count labels safely", () => {
    expect(formatGroupCountLabel(3)).toBe("3 项");
    expect(formatGroupCountLabel(0)).toBe("0 项");
    expect(formatGroupCountLabel(-2)).toBe("0 项");
    expect(formatGroupCountLabel(Number.NaN)).toBe("0 项");
    expect(formatGroupCountLabel(2.9)).toBe("2 项");
  });

  it("builds empty-state suggestions omitting exact duplicate query", () => {
    const all = buildEmptyStateSuggestions("无匹配", 3);
    expect(all).toHaveLength(3);
    const filtered = buildEmptyStateSuggestions("新建", 4);
    expect(filtered.some((s) => s.query === "新建")).toBe(false);
    expect(filtered.length).toBe(DEFAULT_EMPTY_PALETTE_SUGGESTIONS.length - 1);
  });

  it("wraps selection forward and backward cleanly", () => {
    expect(movePaletteSelection(0, -1, 4)).toBe(3);
    expect(movePaletteSelection(3, 1, 4)).toBe(0);
    expect(movePaletteSelection(-1, 1, 4)).toBe(0);
    expect(movePaletteSelection(-1, -1, 4)).toBe(3);
    expect(movePaletteSelection(0, 1, 1)).toBe(0);
    expect(movePaletteSelection(0, 1, 0)).toBe(-1);
    expect(movePaletteSelection(Number.NaN, 1, 3)).toBe(0);
  });

  it("clamps active index safely when list shrinks", () => {
    expect(resolveSafeSelection(5, 3)).toBe(2);
    expect(resolveSafeSelection(-2, 3)).toBe(0);
    expect(resolveSafeSelection(0, 0)).toBe(-1);
    expect(resolveSafeSelection(Number.POSITIVE_INFINITY, 3)).toBe(0);
  });

  it("gates triage hotkeys during IME composition, disarmed state, or busy state", () => {
    expect(canFirePaletteTriageHotkey({
      isComposing: false,
      hotkeysArmed: true,
      hasActiveOrSelectedAttention: true,
      allSelectedBusy: false,
    })).toBe(true);
    expect(canFirePaletteTriageHotkey({
      isComposing: true,
      hotkeysArmed: true,
      hasActiveOrSelectedAttention: true,
      allSelectedBusy: false,
    })).toBe(false);
    expect(canFirePaletteTriageHotkey({
      isComposing: false,
      hotkeysArmed: false,
      hasActiveOrSelectedAttention: true,
      allSelectedBusy: false,
    })).toBe(false);
    expect(canFirePaletteTriageHotkey({
      isComposing: false,
      hotkeysArmed: true,
      hasActiveOrSelectedAttention: false,
      allSelectedBusy: false,
    })).toBe(false);
    expect(canFirePaletteTriageHotkey({
      isComposing: false,
      hotkeysArmed: true,
      hasActiveOrSelectedAttention: true,
      allSelectedBusy: true,
    })).toBe(false);
  });
});

describe("permission rule conflict detection and least-privilege advice", () => {
  it("resolves strictest decision so cannot always beats ask", () => {
    expect(resolveStrictestDecision("ask", "ask")).toBe("ask");
    expect(resolveStrictestDecision("ask", "cannot")).toBe("cannot");
    expect(resolveStrictestDecision("cannot", "ask")).toBe("cannot");
    expect(resolveStrictestDecision("cannot", "cannot")).toBe("cannot");
  });

  it("detects conflicting decisions on the same scope and picks cannot", () => {
    const report = detectHouseRuleConflicts([
      { scope: "gmail.send", decision: "ask" },
      { scope: "GMAIL.SEND ", decision: "cannot" },
    ]);
    expect(report.hasConflicts).toBe(true);
    expect(report.conflicts).toHaveLength(1);
    expect(report.conflicts[0].scope).toBe("gmail.send");
    expect(report.conflicts[0].resolvedDecision).toBe("cannot");
    expect(report.effectiveRules).toEqual([{ scope: "gmail.send", decision: "cannot" }]);
    expect(report.summaryText).toContain("发邮件");
    expect(containsForbiddenJargon(report.summaryText)).toBe(false);
  });

  it("summarizes multiple conflicting scopes clearly", () => {
    const report = detectHouseRuleConflicts([
      { scope: "gmail.send", decision: "ask" },
      { scope: "gmail.send", decision: "cannot" },
      { scope: "file.share", decision: "ask" },
      { scope: "file.share", decision: "cannot" },
    ]);
    expect(report.conflicts).toHaveLength(2);
    expect(report.summaryText).toContain("2 项操作");
  });

  it("treats identical duplicate rules as non-conflicting", () => {
    const report = detectHouseRuleConflicts([
      { scope: "task.run", decision: "ask" },
      { scope: "task.run", decision: "ask" },
    ]);
    expect(report.hasConflicts).toBe(false);
    expect(report.summaryText).toBeNull();
    expect(report.effectiveRules).toEqual([{ scope: "task.run", decision: "ask" }]);
  });

  it("separates forbidden and malformed scopes from effective rules", () => {
    const report = detectHouseRuleConflicts([
      { scope: "payment.charge", decision: "ask" },
      { scope: "credentials.read", decision: "cannot" },
      { scope: "bad scope!", decision: "ask" },
      { scope: "", decision: "ask" },
      { scope: "calendar.free_busy", decision: "ask" },
    ]);
    expect(report.forbiddenScopes).toEqual(["credentials.read", "payment.charge"]);
    expect(report.invalidScopes).toEqual(["bad scope!"]);
    expect(report.effectiveRules).toEqual([{ scope: "calendar.free_busy", decision: "ask" }]);
  });

  it("handles null or undefined rules safely", () => {
    expect(detectHouseRuleConflicts(null).hasConflicts).toBe(false);
    expect(detectHouseRuleConflicts(undefined).effectiveRules).toEqual([]);
  });

  it("normalizes roles and identifies role escalation strictly", () => {
    expect(normalizeAccessRole("owner")).toBe("owner");
    expect(normalizeAccessRole("member")).toBe("member");
    expect(normalizeAccessRole("unknown")).toBe("viewer");
    expect(isRoleEscalation("viewer", "member")).toBe(true);
    expect(isRoleEscalation("member", "owner")).toBe(true);
    expect(isRoleEscalation("owner", "member")).toBe(false);
    expect(isRoleEscalation("member", "member")).toBe(false);
  });

  it("explains role capabilities and member access without jargon", () => {
    for (const role of ["owner", "member", "viewer"] as const) {
      const text = explainRoleCapabilities(role);
      expect(text.length).toBeGreaterThan(4);
      expect(containsForbiddenJargon(text)).toBe(false);
    }
    expect(describeMemberAccessInPlainLanguage({
      role: "member",
      isAssistant: true,
      isEncrypted: true,
      hasEncryptionAddress: true,
    })).toContain("已就绪");
    expect(describeMemberAccessInPlainLanguage({
      role: "member",
      isAssistant: false,
      isEncrypted: true,
      hasEncryptionAddress: false,
    })).toContain("尚未绑定");
    expect(describeMemberAccessInPlainLanguage({
      role: "viewer",
      isAssistant: true,
      isEncrypted: false,
      hasEncryptionAddress: false,
    })).toContain("只读旁听");
  });

  it("recommends least-privilege role based on required capabilities", () => {
    expect(recommendLeastPrivilegeRole({ needsChat: false, needsAssistant: false, needsAdmin: false }).role).toBe("viewer");
    expect(recommendLeastPrivilegeRole({ needsChat: true, needsAssistant: false, needsAdmin: false }).role).toBe("member");
    expect(recommendLeastPrivilegeRole({ needsChat: false, needsAssistant: true, needsAdmin: false }).role).toBe("member");
    expect(recommendLeastPrivilegeRole({ needsChat: true, needsAssistant: true, needsAdmin: true }).role).toBe("owner");
  });

  it("audits permission posture into calm, notice, and attention tiers", () => {
    expect(auditPermissionPosture({
      memberCount: 2,
      ownerCount: 1,
      activeInviteCount: 0,
      unapprovedInviteCount: 0,
      pendingRedemptionCount: 0,
      hasRuleConflicts: false,
    }).level).toBe("calm");

    expect(auditPermissionPosture({
      memberCount: 2,
      ownerCount: 1,
      activeInviteCount: 1,
      unapprovedInviteCount: 1,
      pendingRedemptionCount: 0,
      hasRuleConflicts: false,
    }).level).toBe("notice");

    expect(auditPermissionPosture({
      memberCount: 2,
      ownerCount: 2,
      activeInviteCount: 0,
      unapprovedInviteCount: 0,
      pendingRedemptionCount: 0,
      hasRuleConflicts: false,
    }).level).toBe("notice");

    expect(auditPermissionPosture({
      memberCount: 2,
      ownerCount: 1,
      activeInviteCount: 1,
      unapprovedInviteCount: 0,
      pendingRedemptionCount: 2,
      hasRuleConflicts: false,
    }).level).toBe("attention");

    expect(auditPermissionPosture({
      memberCount: 2,
      ownerCount: 1,
      activeInviteCount: 0,
      unapprovedInviteCount: 0,
      pendingRedemptionCount: 0,
      hasRuleConflicts: true,
    }).level).toBe("attention");
  });
});

describe("invite quota, countdown, and redemption formatting", () => {
  const BASE_NOW = Date.parse("2026-12-21T00:00:00.000Z");

  it("computes remaining uses with defensive bounds", () => {
    expect(computeRemainingInviteUses(5, 2)).toEqual({ max: 5, used: 2, remaining: 3 });
    expect(computeRemainingInviteUses(3, 10)).toEqual({ max: 3, used: 10, remaining: 0 });
    expect(computeRemainingInviteUses(0, -4)).toEqual({ max: 1, used: 0, remaining: 1 });
    expect(computeRemainingInviteUses(Number.NaN, Number.NaN)).toEqual({ max: 1, used: 0, remaining: 1 });
  });

  it("formats remaining quota in plain Chinese", () => {
    expect(formatInviteQuotaPlain(5, 0)).toBe("可用 5 次");
    expect(formatInviteQuotaPlain(5, 2)).toBe("还能用 3 次（共 5 次）");
    expect(formatInviteQuotaPlain(5, 5)).toBe("已用完（共 5 次）");
  });

  it("formats expiry countdown accurately across time buckets", () => {
    expect(formatInviteCountdownPlain(null, BASE_NOW)).toBe("长期有效");
    expect(formatInviteCountdownPlain("not-a-date", BASE_NOW)).toBe("长期有效");
    expect(formatInviteCountdownPlain(new Date(BASE_NOW - 1000).toISOString(), BASE_NOW)).toBe("已过期");
    expect(formatInviteCountdownPlain(new Date(BASE_NOW + 30_000).toISOString(), BASE_NOW)).toBe("不到 1 分钟后失效");
    expect(formatInviteCountdownPlain(new Date(BASE_NOW + 12 * 60_000).toISOString(), BASE_NOW)).toBe("还有 12 分钟失效");
    expect(formatInviteCountdownPlain(new Date(BASE_NOW + 5 * 3_600_000).toISOString(), BASE_NOW)).toBe("还有 5 小时失效");
    expect(formatInviteCountdownPlain(new Date(BASE_NOW + 5 * 86_400_000).toISOString(), BASE_NOW)).toBe("还有 5 天失效");
    expect(formatInviteCountdownPlain(new Date(BASE_NOW + 4000 * 86_400_000).toISOString(), BASE_NOW)).toBe("长期有效");
  });

  it("classifies invite health precedence: revoked > exhausted > expired > expiring-soon > low-quota > active", () => {
    expect(classifyInviteHealth({
      maxUses: 3,
      useCount: 3,
      revokedAt: "2026-12-20T00:00:00Z",
      isExpired: true,
      nowMs: BASE_NOW,
    }).kind).toBe("revoked");

    expect(classifyInviteHealth({
      maxUses: 2,
      useCount: 2,
      isExpired: true,
      nowMs: BASE_NOW,
    }).kind).toBe("exhausted");

    expect(classifyInviteHealth({
      maxUses: 2,
      useCount: 0,
      expiresAt: new Date(BASE_NOW - 60_000).toISOString(),
      nowMs: BASE_NOW,
    }).kind).toBe("expired");

    expect(classifyInviteHealth({
      maxUses: 5,
      useCount: 1,
      expiresAt: new Date(BASE_NOW + 2 * 3_600_000).toISOString(),
      nowMs: BASE_NOW,
    }).kind).toBe("expiring-soon");

    expect(classifyInviteHealth({
      maxUses: 2,
      useCount: 1,
      expiresAt: new Date(BASE_NOW + 5 * 86_400_000).toISOString(),
      nowMs: BASE_NOW,
    }).kind).toBe("low-quota");

    expect(classifyInviteHealth({
      maxUses: 5,
      useCount: 1,
      expiresAt: new Date(BASE_NOW + 5 * 86_400_000).toISOString(),
      nowMs: BASE_NOW,
    }).kind).toBe("active");
  });

  it("describes human and agent redemption requests without raw wallet addresses", () => {
    const agent = describeRedemptionRequest({ kind: "agent", name: "Gemini CLI" });
    expect(agent.roleBadge).toBe("云端助手");
    expect(agent.plainSummary).toContain("Gemini CLI");
    expect(containsForbiddenJargon(agent.plainSummary)).toBe(false);

    const human = describeRedemptionRequest({ kind: "human", name: "小王", username: "xiaowang" });
    expect(human.roleBadge).toBe("真人");
    expect(human.plainSummary).toContain("@xiaowang");

    const masked = describeRedemptionRequest({
      kind: "human",
      name: "协作者",
      username: "0x1234567890abcdef1234567890abcdef12345678",
    });
    expect(masked.plainSummary).not.toContain("0x1234");
  });
});

describe("action card risk classification and duplicate-submit lock", () => {
  it("classifies high-risk actions requiring double check", () => {
    const risk = classifyActionCardRisk({
      title: "清理旧房间",
      summary: "删除已归档的历史数据",
      status: "attention",
      steps: [{ id: "1", label: "删除旧消息", status: "attention" }],
    });
    expect(risk.level).toBe("high");
    expect(risk.requiresDoubleCheck).toBe(true);
    expect(containsForbiddenJargon(risk.confirmationHint)).toBe(false);
  });

  it("classifies medium-risk actions for edits or attention steps", () => {
    const byStatus = classifyActionCardRisk({
      title: "核对文档",
      summary: "需要确认一处内容",
      status: "attention",
      steps: [{ id: "1", label: "查看章节", status: "attention" }],
    });
    expect(byStatus.level).toBe("medium");
    expect(byStatus.requiresDoubleCheck).toBe(false);

    const byKeyword = classifyActionCardRisk({
      title: "修改配置",
      summary: "更新显示偏好",
      status: "done",
      steps: [{ id: "1", label: "修改设置项", status: "done" }],
    });
    expect(byKeyword.level).toBe("medium");
  });

  it("classifies calm read-only action cards as low risk", () => {
    const low = classifyActionCardRisk({
      title: "整理周报",
      summary: "汇总本周进展",
      status: "done",
      steps: [{ id: "1", label: "读取纪要", status: "done" }],
    });
    expect(low.level).toBe("low");
    expect(low.requiresDoubleCheck).toBe(false);
  });

  it("summarizes action card step progress accurately", () => {
    expect(summarizeActionCardProgress([])).toMatchObject({ total: 0, percent: 0, plainLabel: "暂无步骤" });
    expect(summarizeActionCardProgress([
      { status: "done" },
      { status: "done" },
      { status: "attention" },
      { status: "pending" },
    ])).toEqual({
      total: 4,
      done: 2,
      running: 0,
      attention: 1,
      pending: 1,
      percent: 50,
      plainLabel: "已完成 2/4，1 步需确认",
    });
    expect(summarizeActionCardProgress([{ status: "done" }, { status: "done" }])).toMatchObject({
      percent: 100,
      plainLabel: "全部 2 步已完成",
    });
  });

  it("prevents duplicate submissions within TTL and allows retry after expiry or release", () => {
    const initial = createSubmitLockState();
    const first = acquireSubmitLock(initial, "approve:r1", 1000, 5000);
    expect(first.acquired).toBe(true);
    expect(isSubmitLockActive(first.state, "approve:r1", 1000)).toBe(true);
    expect(isSubmitLockActive(first.state, "approve:r1", 5999)).toBe(true);

    const dup = acquireSubmitLock(first.state, "approve:r1", 2000, 5000);
    expect(dup.acquired).toBe(false);

    const other = acquireSubmitLock(first.state, "approve:r2", 2000, 5000);
    expect(other.acquired).toBe(true);

    expect(isSubmitLockActive(first.state, "approve:r1", 6000)).toBe(false);
    const afterExpiry = acquireSubmitLock(first.state, "approve:r1", 6000, 5000);
    expect(afterExpiry.acquired).toBe(true);

    const released = releaseSubmitLock(afterExpiry.state, "approve:r1");
    expect(isSubmitLockActive(released, "approve:r1", 6001)).toBe(false);
  });

  it("rejects blank keys and falls back to default TTL on invalid values", () => {
    const state = createSubmitLockState();
    expect(acquireSubmitLock(state, "   ", 1000).acquired).toBe(false);
    const res = acquireSubmitLock(state, "k1", 1000, -100);
    expect(res.acquired).toBe(true);
    expect(res.state.activeUntilMs.k1).toBe(1000 + DEFAULT_SUBMIT_LOCK_TTL_MS);
    expect(pruneExpiredSubmitLocks(res.state, 1000 + DEFAULT_SUBMIT_LOCK_TTL_MS).activeUntilMs).toEqual({});
  });
});

describe("rail badge aria, unlock reassurance, and conflict marker summary", () => {
  it("clamps and formats unread badge counts safely", () => {
    expect(clampUnreadCount(-3)).toBe(0);
    expect(clampUnreadCount(Number.NaN)).toBe(0);
    expect(clampUnreadCount(4.8)).toBe(4);
    expect(formatUnreadBadgeText(0)).toBeNull();
    expect(formatUnreadBadgeText(12)).toBe("12");
    expect(formatUnreadBadgeText(150)).toBe("99+");
  });

  it("builds plain-language rail badge aria labels", () => {
    expect(describeRailBadgeAria("等你拍板", true, 5)).toBe("等你拍板，已置顶，5 条未读");
    expect(describeRailBadgeAria("空闲", false, 120)).toBe("空闲，超过 99 条未读");
    expect(describeRailBadgeAria("已完成", false, 0)).toBe("已完成");
  });

  it("returns calm plain-language unlock security messages", () => {
    for (const args of [
      [true, false],
      [false, true],
      [false, false],
    ] as const) {
      const msg = describeUnlockSecurityState(args[0], args[1]);
      expect(msg.length).toBeGreaterThan(8);
      expect(containsForbiddenJargon(msg)).toBe(false);
    }
  });

  it("deduplicates and summarizes explicit conflict markers", () => {
    expect(summarizeConflictMarkers(null)).toBeNull();
    expect(summarizeConflictMarkers(["", "  "])).toBeNull();
    expect(summarizeConflictMarkers(["超时时间不一致"])).toBe("有 1 处待对齐的分歧：超时时间不一致");
    expect(summarizeConflictMarkers(["A", "A", "B", "C", "D"])).toBe("有 3 处待对齐的分歧");
  });
});

describe("Wave 207C extended edge cases & regression guards", () => {
  it("handles prototype keys safely in submit lock state machine", () => {
    const base = createSubmitLockState();
    const locked = acquireSubmitLock(base, "__proto__", 1000, 5000);
    expect(locked.acquired).toBe(true);
    expect(isSubmitLockActive(locked.state, "__proto__", 1500)).toBe(true);
    expect(isSubmitLockActive(locked.state, "constructor", 1500)).toBe(false);
    expect(isSubmitLockActive(locked.state, "toString", 1500)).toBe(false);
    const released = releaseSubmitLock(locked.state, "__proto__");
    expect(isSubmitLockActive(released, "__proto__", 1500)).toBe(false);
    expect(Object.getPrototypeOf(released.activeUntilMs)).toBeNull();
  });

  it("handles constructor and toString keys in submit lock without colliding", () => {
    const base = createSubmitLockState();
    const first = acquireSubmitLock(base, "constructor", 0, 100);
    const second = acquireSubmitLock(first.state, "toString", 0, 100);
    expect(first.acquired).toBe(true);
    expect(second.acquired).toBe(true);
    expect(isSubmitLockActive(second.state, "valueOf", 50)).toBe(false);
  });

  it("releaseSubmitLock returns same reference when key is absent", () => {
    const base = createSubmitLockState();
    expect(releaseSubmitLock(base, "missing")).toBe(base);
    expect(releaseSubmitLock(base, "   ")).toBe(base);
  });

  it("prunes expired keys while preserving still-active keys", () => {
    let state = createSubmitLockState();
    state = acquireSubmitLock(state, "short", 0, 100).state;
    state = acquireSubmitLock(state, "long", 0, 500).state;
    const pruned = pruneExpiredSubmitLocks(state, 200);
    expect(isSubmitLockActive(pruned, "short", 200)).toBe(false);
    expect(isSubmitLockActive(pruned, "long", 200)).toBe(true);
  });

  it("ignores non-string or blank aliases and pinyin initials", () => {
    const cand: RankablePaletteCandidate = {
      key: "k:blank",
      label: "设置",
      group: "actions",
      aliases: ["", "   "],
      pinyinInitials: ["", "  ", "sz"],
    };
    expect(matchPaletteCandidate(cand, "sz")?.matchKind).toBe("alias");
    expect(matchPaletteCandidate(cand, "xyz")).toBeNull();
  });

  it("matches substring inside pinyinInitials with lower priority than prefix", () => {
    const cand: RankablePaletteCandidate = {
      key: "k:py",
      label: "主题",
      group: "actions",
      pinyinInitials: ["abcztdef"],
    };
    const sub = matchPaletteCandidate(cand, "zt");
    const pre = matchPaletteCandidate(cand, "abc");
    expect(sub).not.toBeNull();
    expect(pre).not.toBeNull();
    expect(pre!.score).toBeLessThan(sub!.score);
  });

  it("handles NaN/Infinity priority and recentRank gracefully during ranking", () => {
    const items: RankablePaletteCandidate[] = [
      { key: "b", label: "乙", group: "actions", priority: Number.NaN, recentRank: Number.NaN },
      { key: "a", label: "甲", group: "actions", priority: Number.POSITIVE_INFINITY, recentRank: 0 },
    ];
    const sections = rankAndGroupPaletteEntries(items, "");
    expect(sections[0].items.map((x) => x.key)).toEqual(["a", "b"]);
  });

  it("breaks ties by zh-CN label and then by key deterministically", () => {
    const items: RankablePaletteCandidate[] = [
      { key: "k2", label: "同名操作", group: "actions", priority: 1 },
      { key: "k1", label: "同名操作", group: "actions", priority: 1 },
    ];
    const sections = rankAndGroupPaletteEntries(items, "");
    expect(sections[0].items.map((x) => x.key)).toEqual(["k1", "k2"]);
  });

  it("caps buildEmptyStateSuggestions at DEFAULT_EMPTY_PALETTE_SUGGESTIONS length", () => {
    expect(buildEmptyStateSuggestions("", 99)).toHaveLength(DEFAULT_EMPTY_PALETTE_SUGGESTIONS.length);
    expect(buildEmptyStateSuggestions("", 0)).toHaveLength(3);
    expect(buildEmptyStateSuggestions("", Number.NaN)).toHaveLength(3);
  });

  it("handles negative delta and large positive delta in movePaletteSelection", () => {
    expect(movePaletteSelection(1, -5, 4)).toBe(0);
    expect(movePaletteSelection(1, 9, 4)).toBe(2);
    expect(movePaletteSelection(2, 0, 4)).toBe(2);
    expect(movePaletteSelection(2, Number.NaN, 4)).toBe(2);
  });

  it("handles floating-point and negative counts in resolveSafeSelection", () => {
    expect(resolveSafeSelection(1.9, 3.8)).toBe(1);
    expect(resolveSafeSelection(0, -1)).toBe(-1);
    expect(resolveSafeSelection(0, Number.NaN)).toBe(-1);
  });

  it("detectHouseRuleConflicts deduplicates repeated forbidden and invalid scopes", () => {
    const report = detectHouseRuleConflicts([
      { scope: "payment.a", decision: "ask" },
      { scope: "PAYMENT.A", decision: "cannot" },
      { scope: "bad!!", decision: "ask" },
      { scope: "bad!!", decision: "cannot" },
      null as unknown as { scope: string; decision: "ask" },
    ]);
    expect(report.forbiddenScopes).toEqual(["payment.a"]);
    expect(report.invalidScopes).toEqual(["bad!!"]);
    expect(report.effectiveRules).toEqual([]);
  });

  it.each([
    ["owner", "owner", false],
    ["viewer", "viewer", false],
    ["viewer", "owner", true],
    ["owner", "viewer", false],
    ["unknown", "member", true],
  ] as const)("evaluates isRoleEscalation(%s, %s) === %s", (cur, next, expected) => {
    expect(isRoleEscalation(cur, next)).toBe(expected);
  });

  it.each([
    ["owner", false, false, false],
    ["member", false, false, false],
    ["viewer", false, false, false],
    ["owner", true, true, true],
    ["owner", true, true, false],
    ["viewer", true, true, true],
  ] as const)("produces jargon-free member description for (%s, asst=%s, enc=%s, addr=%s)", (role, isAsst, isEnc, hasAddr) => {
    const desc = describeMemberAccessInPlainLanguage({ role, isAssistant: isAsst, isEncrypted: isEnc, hasEncryptionAddress: hasAddr });
    expect(desc.length).toBeGreaterThan(6);
    expect(containsForbiddenJargon(desc)).toBe(false);
  });

  it("auditPermissionPosture handles negative and NaN counts safely", () => {
    const res = auditPermissionPosture({
      memberCount: Number.NaN,
      ownerCount: -1,
      activeInviteCount: -2,
      unapprovedInviteCount: Number.NaN,
      pendingRedemptionCount: -3,
      hasRuleConflicts: false,
    });
    expect(res.level).toBe("calm");
    expect(containsForbiddenJargon(res.advice)).toBe(false);
  });

  it("auditPermissionPosture reports active invite count in calm advice when > 0", () => {
    const res = auditPermissionPosture({
      memberCount: 3,
      ownerCount: 1,
      activeInviteCount: 2,
      unapprovedInviteCount: 0,
      pendingRedemptionCount: 0,
      hasRuleConflicts: false,
    });
    expect(res.level).toBe("calm");
    expect(res.advice).toContain("2 条有效邀请链接");
  });

  it("computeRemainingInviteUses floors fractional max and used values", () => {
    expect(computeRemainingInviteUses(4.9, 1.7)).toEqual({ max: 4, used: 1, remaining: 3 });
  });

  it("formatInviteCountdownPlain handles exact boundary at 60s, 60m, 48h, and 3650d", () => {
    const base = Date.parse("2026-12-21T00:00:00.000Z");
    expect(formatInviteCountdownPlain(new Date(base + 60_000).toISOString(), base)).toBe("还有 1 分钟失效");
    expect(formatInviteCountdownPlain(new Date(base + 60 * 60_000).toISOString(), base)).toBe("还有 1 小时失效");
    expect(formatInviteCountdownPlain(new Date(base + 48 * 3_600_000).toISOString(), base)).toBe("还有 2 天失效");
    expect(formatInviteCountdownPlain(new Date(base + 3650 * 86_400_000).toISOString(), base)).toBe("还有 3650 天失效");
    expect(formatInviteCountdownPlain(new Date(base + 3651 * 86_400_000).toISOString(), base)).toBe("长期有效");
    expect(formatInviteCountdownPlain(new Date(base).toISOString(), base)).toBe("已过期");
  });

  it("classifyInviteHealth handles 6-hour expiring-soon boundary accurately", () => {
    const base = Date.parse("2026-12-21T00:00:00.000Z");
    expect(classifyInviteHealth({
      maxUses: 5,
      useCount: 0,
      expiresAt: new Date(base + 6 * 3_600_000).toISOString(),
      nowMs: base,
    }).kind).toBe("expiring-soon");
    expect(classifyInviteHealth({
      maxUses: 5,
      useCount: 0,
      expiresAt: new Date(base + 6 * 3_600_000 + 1).toISOString(),
      nowMs: base,
    }).kind).toBe("active");
  });

  it("describeRedemptionRequest strips leading @ symbols and truncates long usernames", () => {
    const res = describeRedemptionRequest({
      kind: "human",
      name: "阿明",
      username: "@@@" + "a".repeat(40),
    });
    expect(res.plainSummary).toContain("@" + "a".repeat(24) + "）");
    expect(res.plainSummary).not.toContain("@@");
  });

  it("describeRedemptionRequest provides fallback names when missing", () => {
    expect(describeRedemptionRequest({ kind: "agent", name: "  " }).applicantName).toBe("云端助手");
    expect(describeRedemptionRequest({ kind: "human", name: null }).applicantName).toBe("协作者");
  });

  it.each(["删除", "清空", "覆盖", "重设", "移除", "转账", "付款", "密码", "吊销", "发布到线上", "上线"])(
    "classifies high-risk keyword %s in step detail",
    (kw) => {
      const risk = classifyActionCardRisk({
        title: "例行操作",
        summary: "处理请求",
        status: "running",
        steps: [{ id: "1", label: "准备", status: "running", detail: `涉及${kw}动作` }],
      });
      expect(risk.level).toBe("high");
    },
  );

  it.each(["修改", "发送", "邀请", "邮件", "批准", "外部", "写入", "更新", "权限"])(
    "classifies medium-risk keyword %s in step label",
    (kw) => {
      const risk = classifyActionCardRisk({
        title: "协作动作",
        summary: "处理请求",
        status: "done",
        steps: [{ id: "1", label: `${kw}配置`, status: "done" }],
      });
      expect(risk.level).toBe("medium");
    },
  );

  it("summarizeActionCardProgress handles null/undefined and running/pending states", () => {
    expect(summarizeActionCardProgress(null).total).toBe(0);
    expect(summarizeActionCardProgress(undefined).plainLabel).toBe("暂无步骤");
    expect(summarizeActionCardProgress([
      { status: "running" },
      { status: "pending" },
      { status: "done" },
    ])).toEqual({
      total: 3,
      done: 1,
      running: 1,
      attention: 0,
      pending: 1,
      percent: 33,
      plainLabel: "已完成 1/3 步",
    });
  });

  it("handles non-array or empty inputs in summarizeConflictMarkers", () => {
    expect(summarizeConflictMarkers(undefined)).toBeNull();
    expect(summarizeConflictMarkers([])).toBeNull();
    expect(summarizeConflictMarkers(["A", "B"])).toBe("有 2 处待对齐的分歧");
  });

  it("matches label and hint with proper score ordering across CJK text", () => {
    const cand: RankablePaletteCandidate = {
      key: "cjk",
      label: "权限管理面板",
      hint: "查看房间成员与邀请",
      group: "actions",
    };
    const labelHit = matchPaletteCandidate(cand, "权限");
    const hintHit = matchPaletteCandidate(cand, "邀请");
    expect(labelHit!.score).toBeLessThan(hintHit!.score);
  });

  it("formatUnreadBadgeText handles boundary values 1, 99, 100, and Infinity", () => {
    expect(formatUnreadBadgeText(1)).toBe("1");
    expect(formatUnreadBadgeText(99)).toBe("99");
    expect(formatUnreadBadgeText(100)).toBe("99+");
    expect(formatUnreadBadgeText(Number.POSITIVE_INFINITY)).toBeNull();
  });

  it("describeRailBadgeAria handles single status, pinned only, and 99 unread boundary", () => {
    expect(describeRailBadgeAria("正在处理", true, 0)).toBe("正在处理，已置顶");
    expect(describeRailBadgeAria("等你拍板", false, 99)).toBe("等你拍板，99 条未读");
    expect(describeRailBadgeAria("等你拍板", false, 100)).toBe("等你拍板，超过 99 条未读");
  });

  it("sanitizePaletteLabel strips surrogate-safe length properly", () => {
    expect(sanitizePaletteLabel("🚀🔥🎯✨", "icon", 3)).toBe("🚀🔥…");
    expect(sanitizePaletteLabel("ok", "icon", 0)).toBe("ok");
  });

  it("detectHouseRuleConflicts normalizes mixed-case scopes and sorts output alphabetically", () => {
    const report = detectHouseRuleConflicts([
      { scope: "Task.Run", decision: "ask" },
      { scope: "Auto.Continue", decision: "cannot" },
    ]);
    expect(report.effectiveRules).toEqual([
      { scope: "auto.continue", decision: "cannot" },
      { scope: "task.run", decision: "ask" },
    ]);
  });

  it("containsForbiddenJargon detects long 0x hex strings case-insensitively", () => {
    expect(containsForbiddenJargon("addr 0XABCDEF0123456789ABCDEF")).toBe(true);
    expect(containsForbiddenJargon("short 0x1234")).toBe(false);
  });

  it("handles empty candidate hint safely in matchPaletteCandidate", () => {
    const cand: RankablePaletteCandidate = { key: "noh", label: "首页", group: "actions" };
    expect(matchPaletteCandidate(cand, "首页")?.matchKind).toBe("exact");
    expect(matchPaletteCandidate(cand, "不存在")).toBeNull();
  });
});
