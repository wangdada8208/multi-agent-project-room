import { describe, expect, it } from "vitest";
import {
  compareRoomMembers,
  containsEngineerJargon,
  countActiveInvites,
  ENCRYPTION_TRUST_COPY,
  formatRelativeExpiry,
  formatTechnicalAddressPreview,
  isForbiddenRuleScope,
  isValidEncryptionAddress,
  maskInviteToken,
  memberCategoryOf,
  normalizeMemberRole,
  OWNER_APPROVAL_EMPTY_COPY,
  plainConsentScopeLabel,
  plainRuleHitLabel,
  plainScopeDecisionLabel,
  plainScopeLabel,
  presentRoomMember,
  safeDisplayText,
  sortRoomMembers,
  summarizeHouseRules,
  summarizeInvite,
  summarizeMemberCounts,
  summarizeOwnerConsents,
  summarizeRoomKnowledge,
  summarizeRoomTasks,
  validateHouseRuleDraft,
} from "./roomPermissionsMembers";

const NOW = Date.parse("2026-12-20T00:00:00.000Z");
const ADDR_A = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const ADDR_B = "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
const UUID_A = "123e4567-e89b-12d3-a456-426614174000";

describe("text, address, and token helpers", () => {
  it("sanitizes control characters and truncates overlong display text", () => {
    expect(safeDisplayText("  林\u0000小\n满  ", 20)).toBe("林 小 满");
    expect(safeDisplayText("一二三四五六七八九十", 5)).toBe("一二三四…");
    expect(safeDisplayText("abc", 1)).toBe("…");
    expect(safeDisplayText(null)).toBe("");
    expect(safeDisplayText(123)).toBe("");
  });

  it("validates encryption addresses and formats compact previews", () => {
    expect(isValidEncryptionAddress(ADDR_A)).toBe(true);
    expect(isValidEncryptionAddress(`  ${ADDR_A}  `)).toBe(true);
    expect(isValidEncryptionAddress("0x1234")).toBe(false);
    expect(isValidEncryptionAddress(null)).toBe(false);
    expect(formatTechnicalAddressPreview(ADDR_A)).toBe("0xaaaa…aaaa");
    expect(formatTechnicalAddressPreview("invalid")).toBeNull();
  });

  it("masks invite tokens without leaking full secrets", () => {
    expect(maskInviteToken("super-secret-token-9f3k")).toBe("尾号 9f3k");
    expect(maskInviteToken("ab")).toBe("尾号 ab");
    expect(maskInviteToken("")).toBe("尾号未知");
    expect(maskInviteToken(undefined)).toBe("尾号未知");
    expect(maskInviteToken("tok\u0007en12")).toBe("尾号 en12");
  });

  it("detects common engineer jargon patterns", () => {
    expect(containsEngineerJargon(`addr=${ADDR_A}`)).toBe(true);
    expect(containsEngineerJargon(`id ${UUID_A}`)).toBe(true);
    expect(containsEngineerJargon("RBAC matrix")).toBe(true);
    expect(containsEngineerJargon("HTTP 502")).toBe(true);
    expect(containsEngineerJargon("发邮件前必须我确认")).toBe(false);
  });
});

describe("formatRelativeExpiry and summarizeInvite", () => {
  it("formats relative expiry across every time bucket safely", () => {
    expect(formatRelativeExpiry(null, NOW)).toBe("长期有效");
    expect(formatRelativeExpiry("not-a-date", NOW)).toBe("长期有效");
    expect(formatRelativeExpiry("2026-12-19T23:59:00.000Z", NOW)).toBe("已过期");
    expect(formatRelativeExpiry("2026-12-20T00:00:30.000Z", NOW)).toBe("即将失效");
    expect(formatRelativeExpiry("2026-12-20T00:15:00.000Z", NOW)).toBe("15 分钟后失效");
    expect(formatRelativeExpiry("2026-12-21T00:00:00.000Z", NOW)).toBe("24 小时后失效");
    expect(formatRelativeExpiry("2026-12-25T00:00:00.000Z", NOW)).toBe("5 天后失效");
    expect(formatRelativeExpiry("2099-12-25T00:00:00.000Z", NOW)).toBe("长期有效");
  });

  it("summarizes an active invite with remaining count and relative expiry", () => {
    const s = summarizeInvite(
      {
        token: "secret-invite-wxyz",
        max_uses: 5,
        use_count: 2,
        expires_at: "2026-12-21T00:00:00.000Z",
        requires_approval: true,
        role: "member",
      },
      NOW,
    );
    expect(s.kind).toBe("active");
    expect(s.tone).toBe("ok");
    expect(s.remainingUses).toBe(3);
    expect(s.detailText).toBe("可用 · 剩 3 次 · 24 小时后失效");
    expect(s.canRevoke).toBe(true);
    expect(s.needsApprovalLabel).toBe("需批准");
    expect(s.roleLabel).toBe("成员");
    expect(s.tokenMask).toBe("尾号 wxyz");
  });

  it("prioritizes revoked over exhausted and expired", () => {
    const s = summarizeInvite(
      {
        token: "tok-1234",
        revoked_at: "2026-12-19T12:00:00Z",
        is_expired: true,
        max_uses: 1,
        use_count: 1,
      },
      NOW,
    );
    expect(s.kind).toBe("revoked");
    expect(s.badgeLabel).toBe("已撤销");
    expect(s.canRevoke).toBe(false);
  });

  it("marks exhausted invites accurately", () => {
    const s = summarizeInvite({ token: "t1", max_uses: 2, use_count: 2 }, NOW);
    expect(s.kind).toBe("exhausted");
    expect(s.detailText).toBe("已用完");
    expect(s.remainingUses).toBe(0);
    expect(s.canRevoke).toBe(false);
  });

  it("marks expired invites by flag or timestamp", () => {
    expect(summarizeInvite({ token: "t1", is_expired: true, max_uses: 3, use_count: 0 }, NOW).kind).toBe("expired");
    expect(
      summarizeInvite({ token: "t2", expires_at: "2026-12-19T00:00:00Z", max_uses: 3, use_count: 0 }, NOW).kind,
    ).toBe("expired");
  });

  it("guards against NaN, negative, Infinity, and null invite payloads", () => {
    const weird = summarizeInvite(
      { max_uses: Number.NaN, use_count: -5, expires_at: "bogus", role: "viewer" },
      NOW,
    );
    expect(weird.kind).toBe("active");
    expect(weird.maxUses).toBe(1);
    expect(weird.usedCount).toBe(0);
    expect(weird.remainingUses).toBe(1);
    expect(weird.roleLabel).toBe("观察者");
    expect(weird.detailText).not.toMatch(/NaN|Invalid/u);

    const inf = summarizeInvite({ max_uses: Number.POSITIVE_INFINITY, use_count: Number.NEGATIVE_INFINITY }, NOW);
    expect(inf.remainingUses).toBe(1);
    expect(summarizeInvite(null, NOW).kind).toBe("active");
  });

  it("counts invite statuses and builds a plain-language headline", () => {
    expect(countActiveInvites([], NOW).headline).toBe("暂无邀请链接");
    const counts = countActiveInvites(
      [
        { max_uses: 3, use_count: 1 },
        { max_uses: 1, use_count: 1 },
        { max_uses: 2, use_count: 0, is_expired: true },
        { max_uses: 2, use_count: 0, revoked_at: "2026-12-01T00:00:00Z" },
      ],
      NOW,
    );
    expect(counts).toEqual({
      total: 4,
      active: 1,
      exhausted: 1,
      expired: 1,
      revoked: 1,
      headline: "1 个可用 · 共 4 个",
    });
    expect(countActiveInvites([{ revoked_at: "2026-12-01T00:00:00Z" }], NOW).headline).toBe("共 1 个（暂无可用）");
  });
});

describe("member roles, sorting, presentation, and counts", () => {
  it("normalizes roles and categorizes owners, humans, and assistants", () => {
    expect(normalizeMemberRole("owner")).toBe("owner");
    expect(normalizeMemberRole("viewer")).toBe("viewer");
    expect(normalizeMemberRole("superadmin")).toBe("member");
    expect(memberCategoryOf({ role: "owner", user_type: "human" })).toBe("owner");
    expect(memberCategoryOf({ role: "member", user_type: "human" })).toBe("human");
    expect(memberCategoryOf({ role: "member", user_type: "agent" })).toBe("assistant");
    expect(memberCategoryOf(null)).toBe("human");
  });

  it("sorts owner first, then humans, then assistants, ready before pending", () => {
    const members = [
      { user_id: "bot-2", display_name: "翻译助手", role: "member", user_type: "agent", xmtp_address: null },
      { user_id: "hum-2", display_name: "周二", role: "member", user_type: "human", xmtp_address: null },
      { user_id: "hum-1", display_name: "阿明", role: "member", user_type: "human", xmtp_address: ADDR_B },
      { user_id: "bot-1", display_name: "文档助手", role: "member", user_type: "agent", xmtp_address: ADDR_A },
      { user_id: "own-1", display_name: "房主", role: "owner", user_type: "human", xmtp_address: ADDR_A },
    ];
    const sorted = sortRoomMembers(members);
    expect(sorted.map((m) => m.user_id)).toEqual(["own-1", "hum-1", "hum-2", "bot-1", "bot-2"]);
    expect(compareRoomMembers(members[0], members[0])).toBe(0);
    // Input array is not mutated
    expect(members[0].user_id).toBe("bot-2");
  });

  it("hides raw 0x addresses and UUIDs from primary member labels", () => {
    const view = presentRoomMember(
      { user_id: UUID_A, display_name: ADDR_A, username: UUID_A, role: "member", user_type: "human", xmtp_address: ADDR_A },
      true,
    );
    expect(view.displayName).toBe("房间成员");
    expect(view.handle).toBeNull();
    expect(view.encryptionStatus).toBe("ready");
    expect(view.encryptionLabel).toBe("加密已就绪");
    expect(view.technicalAddressPreview).toBe("0xaaaa…aaaa");
  });

  it("labels assistant and plain-room members accurately", () => {
    const agent = presentRoomMember(
      { user_id: "a1", display_name: "小墨", username: "@xiao_mo", role: "member", user_type: "agent", xmtp_address: null },
      true,
    );
    expect(agent.isAssistant).toBe(true);
    expect(agent.roleLabel).toBe("助手");
    expect(agent.handle).toBe("@xiao_mo");
    expect(agent.encryptionStatus).toBe("pending");
    expect(agent.encryptionLabel).toBe("待绑定");

    const plain = presentRoomMember({ user_id: "u1", display_name: "林芷", role: "viewer" }, false);
    expect(plain.roleLabel).toBe("观察者");
    expect(plain.encryptionStatus).toBe("none");
    expect(plain.encryptionLabel).toBeNull();
  });

  it("summarizes member counts cleanly", () => {
    expect(summarizeMemberCounts([], true).headline).toBe("暂无成员");
    const counts = summarizeMemberCounts(
      [
        { role: "owner", user_type: "human", xmtp_address: ADDR_A },
        { role: "member", user_type: "human", xmtp_address: null },
        { role: "member", user_type: "agent", xmtp_address: ADDR_B },
      ],
      true,
    );
    expect(counts).toEqual({
      total: 3,
      owners: 1,
      humans: 1,
      assistants: 1,
      readyEncrypted: 2,
      pendingEncrypted: 1,
      headline: "共 3 位 · 1 位房主 · 1 位成员 · 1 位助手",
    });
  });
});

describe("house rules validation and summary", () => {
  it("recognizes forbidden scopes case-insensitively", () => {
    expect(isForbiddenRuleScope("payment.charge")).toBe(true);
    expect(isForbiddenRuleScope("BANKING.TRANSFER")).toBe(true);
    expect(isForbiddenRuleScope("data.export_all")).toBe(true);
    expect(isForbiddenRuleScope("gmail.send")).toBe(false);
    expect(isForbiddenRuleScope(null)).toBe(false);
  });

  it("maps known scopes to plain Chinese labels", () => {
    expect(plainScopeLabel("gmail.send")).toBe("发邮件");
    expect(plainScopeLabel("calendar.free_busy")).toBe("查空闲时段");
    expect(plainScopeLabel("email.receipt")).toBe("发邮件回执");
    expect(plainScopeLabel("task.run")).toBe("运行任务");
    expect(plainScopeLabel("custom.export_pdf")).toBe("custom export pdf");
    expect(plainScopeLabel("")).toBe("未命名操作");
    expect(plainScopeDecisionLabel("cannot")).toBe("禁止执行");
    expect(plainScopeDecisionLabel("ask")).toBe("需我确认");
  });

  it("validates duplicates, forbidden scopes, invalid formats, and note lines", () => {
    const result = validateHouseRuleDraft(
      [
        { scope: "gmail.send", decision: "ask" },
        { scope: "GMAIL.SEND", decision: "cannot" },
        { scope: "wallet.send", decision: "ask" },
        { scope: "bad scope!", decision: "ask" },
        { scope: "task.run", decision: "cannot" },
      ],
      "第一条\n\n  第二条  \n",
    );
    expect(result.validRows).toEqual([
      { scope: "gmail.send", decision: "ask" },
      { scope: "task.run", decision: "cannot" },
    ]);
    expect(result.duplicateScopes).toEqual(["gmail.send"]);
    expect(result.forbiddenScopes).toEqual(["wallet.send"]);
    expect(result.invalidScopes).toEqual(["bad scope!"]);
    expect(result.noteLines).toEqual(["第一条", "第二条"]);
    expect(result.warningText).toContain("支付、银行、密码");
    expect(result.warningText).toContain("1 条重复规则");
    expect(result.warningText).toContain("1 条范围格式");
  });

  it("produces concise readable rule summary points", () => {
    expect(
      summarizeHouseRules(
        [
          { scope: "gmail.send", decision: "ask" },
          { scope: "external.link", decision: "cannot" },
        ],
        "仅限工作日\n先给我看草稿",
      ),
    ).toEqual(["发邮件前必须我确认", "建议禁止：打开外部链接", "附加说明 2 条"]);
    expect(summarizeHouseRules([], "")).toEqual([]);
  });
});

describe("approvals, tasks, knowledge, and trust copy summaries", () => {
  it("exports calm plain-language encryption and empty-state copy", () => {
    expect(ENCRYPTION_TRUST_COPY.title).toContain("加密");
    expect(ENCRYPTION_TRUST_COPY.body).toContain("旧聊天记录");
    expect(OWNER_APPROVAL_EMPTY_COPY.noPendingHeadline).toBe("暂无待拍板事项");
  });

  it("translates consent scopes and rule_hit strings", () => {
    expect(plainConsentScopeLabel("gmail.send")).toBe("发邮件");
    expect(plainRuleHitLabel("house:gmail.send=ask")).toBe("房规：发邮件（需我确认）");
    expect(plainRuleHitLabel("house:external.link=cannot")).toBe("房规：打开外部链接（建议禁止）");
    expect(plainRuleHitLabel("local:custom")).toBe("命中本机规则");
    expect(plainRuleHitLabel("")).toBeNull();
  });

  it("summarizes owner consents accurately including expired pending requests", () => {
    expect(summarizeOwnerConsents([], NOW).headline).toBe("暂无待拍板事项");
    const s = summarizeOwnerConsents(
      [
        { status: "pending", expires_at: "2027-01-01T00:00:00Z" },
        { status: "pending", expires_at: "2025-01-01T00:00:00Z" },
        { status: "uncertain" },
        { status: "awaiting_receipt" },
        { status: "approved" },
        { status: "completed" },
        { status: "denied" },
      ],
      NOW,
    );
    expect(s).toEqual({
      total: 7,
      pending: 1,
      approved: 1,
      awaitingReceipt: 1,
      uncertain: 1,
      expired: 1,
      completed: 1,
      denied: 1,
      headline: "3 项待你处理",
    });
  });

  it("summarizes room tasks and knowledge panels cleanly", () => {
    expect(summarizeRoomTasks([]).headline).toBe("还没有任务");
    expect(
      summarizeRoomTasks([
        { status: "input_required" },
        { status: "working" },
        { status: "queued" },
        { status: "completed" },
        { status: "failed" },
      ]),
    ).toEqual({
      total: 5,
      awaitingReview: 1,
      inProgress: 2,
      completed: 2,
      headline: "1 项等你验收 · 2 项进行中 · 2 项已结束",
      emptyTitle: "还没有任务",
      emptyBody: "在对话中请助手做一件事，就能在这里跟进。",
    });

    expect(summarizeRoomKnowledge(3, true, true)).toEqual({
      count: 0,
      headline: "内容受端到端加密保护",
      emptyTitle: "加密房间的资料",
      emptyBody: "要共享背景或规范，可以写在加密对话里。",
    });
    expect(summarizeRoomKnowledge(2, false, true).headline).toBe("已加载 2 份资料 · 还有更多");
    expect(summarizeRoomKnowledge(2, false, false).headline).toBe("共 2 份资料");
    expect(summarizeRoomKnowledge(-4, false, false).headline).toBe("还没有资料");
  });

  it("treats unknown task statuses as in-progress without crashing", () => {
    expect(summarizeRoomTasks([{ status: "custom_state" }, { status: undefined }])).toEqual({
      total: 2,
      awaitingReview: 0,
      inProgress: 2,
      completed: 0,
      headline: "2 项进行中",
      emptyTitle: "还没有任务",
      emptyBody: "在对话中请助手做一件事，就能在这里跟进。",
    });
  });

  it("handles null and undefined arrays across all summary helpers", () => {
    expect(countActiveInvites(null, NOW).total).toBe(0);
    expect(countActiveInvites(undefined, NOW).total).toBe(0);
    expect(sortRoomMembers(null)).toEqual([]);
    expect(summarizeMemberCounts(undefined, false).total).toBe(0);
    expect(summarizeOwnerConsents(null, NOW).total).toBe(0);
    expect(summarizeRoomTasks(undefined).total).toBe(0);
    expect(validateHouseRuleDraft(null, null)).toEqual({
      validRows: [],
      duplicateScopes: [],
      forbiddenScopes: [],
      invalidScopes: [],
      noteLines: [],
      warningText: null,
    });
  });

  it("treats invalid consent expiry timestamps as non-expired pending requests", () => {
    const s = summarizeOwnerConsents([{ status: "pending", expires_at: "bad-iso" }], NOW);
    expect(s.pending).toBe(1);
    expect(s.expired).toBe(0);
    expect(s.headline).toBe("1 项待你处理");
  });

  it("formats member avatar characters safely including multi-codepoint emoji and fallback", () => {
    expect(presentRoomMember({ user_id: "1", display_name: "alice", role: "member" }, false).avatarChar).toBe("A");
    expect(presentRoomMember({ user_id: "2", display_name: "  ", role: "owner" }, false).avatarChar).toBe("房");
    expect(presentRoomMember({ user_id: "3", display_name: "  ", role: "member", user_type: "agent" }, false).avatarChar).toBe("房");
  });

  it("normalizes leading @ symbols on member handles without doubling", () => {
    expect(presentRoomMember({ user_id: "1", username: "@@lin" }, false).handle).toBe("@lin");
    expect(presentRoomMember({ user_id: "2", username: "chen" }, false).handle).toBe("@chen");
  });

  it("handles unknown rule decisions conservatively as ask", () => {
    const result = validateHouseRuleDraft([{ scope: "gmail.send", decision: "allow" }], "");
    expect(result.validRows).toEqual([{ scope: "gmail.send", decision: "ask" }]);
    expect(plainScopeDecisionLabel("allow")).toBe("需我确认");
  });

  it("truncates overly long note lines and caps total note line count at 50", () => {
    const longLine = "长".repeat(250);
    const notes = [longLine, ...Array.from({ length: 60 }, (_, i) => `备注 ${i}`)].join("\n");
    const result = validateHouseRuleDraft([], notes);
    expect(result.noteLines).toHaveLength(50);
    expect(Array.from(result.noteLines[0]).length).toBeLessThanOrEqual(200);
    expect(result.noteLines[0].endsWith("…")).toBe(true);
  });

  it("breaks member sort ties stably by user_id when names and states match", () => {
    const list = [
      { user_id: "u-b", display_name: "同名人", role: "member", user_type: "human", xmtp_address: ADDR_A },
      { user_id: "u-a", display_name: "同名人", role: "member", user_type: "human", xmtp_address: ADDR_A },
    ];
    expect(sortRoomMembers(list).map((m) => m.user_id)).toEqual(["u-a", "u-b"]);
  });
});
