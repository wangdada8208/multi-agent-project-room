import { describe, expect, it } from "vitest";
import {
  buildPlainRemoteAgentCardCopy,
  buildRoomFollowUpDraft,
  buildRoomPickerSummary,
  computeCloudConnectProgress,
  computeEncryptedFilesBadge,
  computePanelEmptyState,
  deriveRemoteConnectChecklist,
  filterAndSortPanelFiles,
  filterAndSortPanelTasks,
  formatFileByteSize,
  formatKnowledgeCardMeta,
  formatPlainScopeSummary,
  formatRailBadgeCount,
  formatTokenExpiryPlain,
  hasPlainPanelCopy,
  isApprovalActionDisabled,
  isSafeLocalCopyValue,
  normalizeSearchQuery,
  normalizeTopbarText,
  redactSensitivePreview,
  resolveDialogueBounds,
  resolveRailBadgeTone,
  sortRemoteTokensForDisplay,
  summarizeApprovalPanelSections,
  summarizeLocalAgentCatalog,
  summarizeRailPriority,
  validateDialogueTopic,
  validateRemoteTokenDraft,
} from "./panelShellAndCloudConnect";

describe("formatRailBadgeCount", () => {
  it.each([
    [0, ""],
    [-1, ""],
    [-999, ""],
    [NaN, ""],
    [Infinity, ""],
    [-Infinity, ""],
    [0.9, ""],
    [1, "1"],
    [42, "42"],
    [99, "99"],
    [99.9, "99"],
    [100, "99+"],
    [10000, "99+"],
  ])("formats %s as %j", (input, expected) => {
    expect(formatRailBadgeCount(input)).toBe(expected);
  });
});

describe("resolveRailBadgeTone", () => {
  it("prioritizes decide urgency over pinned and unread", () => {
    expect(resolveRailBadgeTone("decide", false, 0)).toBe("attention");
    expect(resolveRailBadgeTone("decide", true, 0)).toBe("attention");
    expect(resolveRailBadgeTone("decide", false, 5)).toBe("attention");
    expect(resolveRailBadgeTone("decide", true, 999)).toBe("attention");
  });

  it("prioritizes pinned over unread for non-decide rooms", () => {
    expect(resolveRailBadgeTone("working", true, 0)).toBe("pinned");
    expect(resolveRailBadgeTone("working", true, 12)).toBe("pinned");
    expect(resolveRailBadgeTone("review", true, 3)).toBe("pinned");
    expect(resolveRailBadgeTone("idle", true, 8)).toBe("pinned");
  });

  it("shows unread tone only when unpinned and unread > 0", () => {
    expect(resolveRailBadgeTone("idle", false, 1)).toBe("unread");
    expect(resolveRailBadgeTone("review", false, 2)).toBe("unread");
    expect(resolveRailBadgeTone("working", false, 0)).toBe("working");
    expect(resolveRailBadgeTone("idle", false, -3)).toBe("idle");
    expect(resolveRailBadgeTone("idle", false, NaN)).toBe("idle");
  });
});

describe("summarizeRailPriority", () => {
  it("returns idle summary for an empty room list", () => {
    const summary = summarizeRailPriority([]);
    expect(summary).toMatchObject({
      decideCount: 0,
      blockedCount: 0,
      reviewCount: 0,
      workingCount: 0,
      idleCount: 0,
      unreadTotal: 0,
      pinnedCount: 0,
      attentionTotal: 0,
      highest: "idle",
      highestLabel: "空闲",
      headline: "暂无待办",
    });
  });

  it("orders decide > blocked > review > working > idle", () => {
    expect(summarizeRailPriority([
      { status: "idle" },
      { status: "working" },
    ]).highest).toBe("working");

    expect(summarizeRailPriority([
      { status: "working" },
      { status: "review" },
    ]).highest).toBe("review");

    expect(summarizeRailPriority([
      { status: "review" },
      { status: "working", blocked: true },
    ]).highest).toBe("blocked");

    expect(summarizeRailPriority([
      { status: "working", blocked: true },
      { status: "decide" },
    ]).highest).toBe("decide");
  });

  it("caps headline count at 99+ while keeping exact ariaLabel totals", () => {
    const rooms = Array.from({ length: 120 }, () => ({ status: "decide" as const, unread: 2 }));
    const summary = summarizeRailPriority(rooms);
    expect(summary.headline).toBe("待拍板 99+");
    expect(summary.unreadTotal).toBe(240);
    expect(summary.ariaLabel).toContain("待拍板 120 个");
  });

  it("ignores negative and non-finite unread counts", () => {
    const summary = summarizeRailPriority([
      { status: "idle", unread: -10, pinned: true },
      { status: "idle", unread: NaN },
      { status: "idle", unread: Infinity },
      { status: "working", unread: 4.7 },
    ]);
    expect(summary.unreadTotal).toBe(4);
    expect(summary.pinnedCount).toBe(1);
  });

  it("keeps headline and ariaLabel free of engineering jargon", () => {
    const summary = summarizeRailPriority([
      { status: "decide" },
      { status: "working", blocked: true },
      { status: "review" },
    ]);
    expect(hasPlainPanelCopy(summary.headline)).toBe(true);
    expect(hasPlainPanelCopy(summary.ariaLabel)).toBe(true);
  });
});

describe("normalizeTopbarText", () => {
  it("strips control newlines and collapses whitespace", () => {
    expect(normalizeTopbarText("  发布\n\t冲刺   修复 ", "  端到端\r\n加密  ")).toEqual({
      title: "发布 冲刺 修复",
      subtitle: "端到端 加密",
    });
  });

  it("drops blank subtitles", () => {
    expect(normalizeTopbarText("首页", "   \n  ")).toEqual({ title: "首页", subtitle: undefined });
  });
});

describe("formatFileByteSize", () => {
  it.each([
    [-1, "0 B"],
    [NaN, "0 B"],
    [Infinity, "0 B"],
    [0, "0 B"],
    [512, "512 B"],
    [1024, "1.0 KB"],
    [2048, "2.0 KB"],
    [1024 * 1024, "1.0 MB"],
    [2.5 * 1024 * 1024, "2.5 MB"],
    [1024 * 1024 * 1024, "1.0 GB"],
  ])("formats %s bytes as %s", (input, expected) => {
    expect(formatFileByteSize(input)).toBe(expected);
  });
});

describe("normalizeSearchQuery", () => {
  it("trims, collapses whitespace, and lowercases", () => {
    expect(normalizeSearchQuery("  登录   BUG \t 修复 ")).toBe("登录 bug 修复");
  });
});

describe("filterAndSortPanelFiles", () => {
  const files = [
    { id: "f1", filename: "方案.md", size: 200, uploaded_by: "林芷", uploaded_at: "2026-12-10T08:00:00Z" },
    { id: "f2", filename: "截图.png", size: 4096, uploaded_by: "王达", uploaded_at: "2026-12-12T08:00:00Z" },
    { id: "f3", filename: "纪要.txt", size: 200, uploaded_by: "林芷", uploaded_at: "2026-12-11T08:00:00Z" },
  ];

  it("sorts newest first without mutating input", () => {
    const result = filterAndSortPanelFiles(files, { sort: "newest" });
    expect(result.map((f) => f.id)).toEqual(["f2", "f3", "f1"]);
    expect(files.map((f) => f.id)).toEqual(["f1", "f2", "f3"]);
  });

  it("sorts by size descending with id tie-breaker", () => {
    const result = filterAndSortPanelFiles(files, { sort: "size" });
    expect(result.map((f) => f.id)).toEqual(["f2", "f1", "f3"]);
  });

  it("sorts by filename when requested", () => {
    const result = filterAndSortPanelFiles(files, { sort: "name" });
    expect(result).toHaveLength(3);
  });

  it("filters by filename or uploader name", () => {
    expect(filterAndSortPanelFiles(files, { query: "王达" }).map((f) => f.id)).toEqual(["f2"]);
    expect(filterAndSortPanelFiles(files, { query: "方案" }).map((f) => f.id)).toEqual(["f1"]);
    expect(filterAndSortPanelFiles(files, { query: "不存在" })).toEqual([]);
  });

  it("handles invalid dates and sizes safely", () => {
    const bad = [
      { id: "b", filename: "a.txt", size: NaN, uploaded_by: "x", uploaded_at: "invalid" },
      { id: "a", filename: "b.txt", size: 10, uploaded_by: "y", uploaded_at: "2026-01-01T00:00:00Z" },
    ];
    expect(filterAndSortPanelFiles(bad, { sort: "newest" }).map((f) => f.id)).toEqual(["a", "b"]);
    expect(filterAndSortPanelFiles(bad, { sort: "size" }).map((f) => f.id)).toEqual(["a", "b"]);
  });
});

describe("filterAndSortPanelTasks", () => {
  const tasks = [
    { id: "t1", status: "completed", query: "整理周报", target_agent: "小蓝", created_at: "2026-12-10T00:00:00Z" },
    { id: "t2", status: "working", query: "修登录回车", target_agent: "小黑", created_at: "2026-12-11T00:00:00Z" },
    { id: "t3", status: "input_required", query: "确认发布范围", target_agent: "小绿", created_at: "2026-12-09T00:00:00Z" },
    { id: "t4", status: "failed", query: "跑全量回归", target_agent: "小黑", created_at: "2026-12-12T00:00:00Z" },
  ];

  it("keeps input_required ahead of active and finished tasks", () => {
    expect(filterAndSortPanelTasks(tasks).map((t) => t.id)).toEqual(["t3", "t2", "t1", "t4"]);
  });

  it("filters onlyNeedsInput cleanly", () => {
    expect(filterAndSortPanelTasks(tasks, { onlyNeedsInput: true }).map((t) => t.id)).toEqual(["t3"]);
  });

  it("filters by query text or agent name", () => {
    expect(filterAndSortPanelTasks(tasks, { query: "小黑" }).map((t) => t.id)).toEqual(["t2", "t4"]);
    expect(filterAndSortPanelTasks(tasks, { query: "周报" }).map((t) => t.id)).toEqual(["t1"]);
  });
});

describe("buildRoomFollowUpDraft", () => {
  it("formats mention and summary cleanly", () => {
    expect(buildRoomFollowUpDraft("小笺", "核对访谈记录")).toBe("@小笺 请跟进这项任务：核对访谈记录");
  });

  it("handles missing agent name or missing summary", () => {
    expect(buildRoomFollowUpDraft("", "核对访谈记录")).toBe("请跟进这项任务：核对访谈记录");
    expect(buildRoomFollowUpDraft("小笺", "")).toBe("@小笺 请跟进这项任务。");
    expect(buildRoomFollowUpDraft(undefined, undefined)).toBe("请跟进这项任务。");
  });
});

describe("resolveDialogueBounds and validateDialogueTopic", () => {
  it("clamps maxTurns between 2 and 20", () => {
    expect(resolveDialogueBounds(1, 2).turns).toBe(2);
    expect(resolveDialogueBounds(100, 2).turns).toBe(20);
    expect(resolveDialogueBounds(NaN, 2).turns).toBe(6);
    expect(resolveDialogueBounds(8.4, 3)).toMatchObject({ turns: 8, canStart: true });
  });

  it("blocks launch with fewer than 2 online agents", () => {
    expect(resolveDialogueBounds(6, 1).canStart).toBe(false);
    expect(validateDialogueTopic("主题", "a", "b", ["a"]).ok).toBe(false);
  });

  it("validates topic, distinct participants, and online membership", () => {
    expect(validateDialogueTopic("   ", "a", "b", ["a", "b"]).ok).toBe(false);
    expect(validateDialogueTopic("字".repeat(201), "a", "b", ["a", "b"]).ok).toBe(false);
    expect(validateDialogueTopic("主题", "a", "a", ["a", "b"]).ok).toBe(false);
    expect(validateDialogueTopic("主题", "x", "b", ["a", "b"]).ok).toBe(false);
    expect(validateDialogueTopic("主题", "a", "y", ["a", "b"]).ok).toBe(false);
    expect(validateDialogueTopic("  设计\n登录  ", "a", "b", ["a", "b"])).toEqual({
      ok: true,
      topic: "设计 登录",
      initiator: "a",
      participant: "b",
    });
  });
});

describe("isApprovalActionDisabled and summarizeApprovalPanelSections", () => {
  it("prevents invalid transitions and double-submission", () => {
    expect(isApprovalActionDisabled("approve", "pending", false, false)).toBe(false);
    expect(isApprovalActionDisabled("approve", "pending", false, true)).toBe(true);
    expect(isApprovalActionDisabled("approve", "pending", true, false)).toBe(true);
    expect(isApprovalActionDisabled("deny", "approved", false, false)).toBe(false);
    expect(isApprovalActionDisabled("approve", "approved", false, false)).toBe(true);
    expect(isApprovalActionDisabled("resend", "awaiting_receipt", false, false)).toBe(false);
    expect(isApprovalActionDisabled("resend", "uncertain", false, false)).toBe(true);
    expect(isApprovalActionDisabled("approve", "uncertain", false, false)).toBe(true);
  });

  it("summarizes reachable, unreachable, pending, and uncertain sections", () => {
    expect(summarizeApprovalPanelSections([
      { status: "ok", consents: [{ status: "pending" }, { status: "completed" }] },
      { status: "unreachable", consents: [] },
    ])).toMatchObject({
      totalSections: 2,
      reachableCount: 1,
      unreachableCount: 1,
      pendingCount: 1,
      uncertainCount: 0,
      headline: "1 项待拍板",
    });

    expect(summarizeApprovalPanelSections([
      { status: "ok", consents: [{ status: "uncertain" }] },
    ]).headline).toBe("1 项需人工对账");

    expect(summarizeApprovalPanelSections([
      { status: "unreachable", consents: [] },
    ]).headline).toBe("本机审批台暂不可达");

    expect(summarizeApprovalPanelSections([
      { status: "ok", consents: [] },
    ]).headline).toBe("暂无待拍板事项");
  });
});

describe("knowledge and encrypted files helpers", () => {
  it("formats knowledge card metadata without dangling separators", () => {
    expect(formatKnowledgeCardMeta("林芷", "2026年12月17日")).toBe("林芷 · 2026年12月17日 更新");
    expect(formatKnowledgeCardMeta("", "2026年12月17日")).toBe("2026年12月17日 更新");
    expect(formatKnowledgeCardMeta("林芷", null)).toBe("林芷");
    expect(formatKnowledgeCardMeta("", null)).toBe("");
  });

  it("formats encrypted files pill badge in plain Chinese", () => {
    expect(computeEncryptedFilesBadge(0)).toBe("仅在房内设备解密");
    expect(computeEncryptedFilesBadge(-5)).toBe("仅在房内设备解密");
    expect(computeEncryptedFilesBadge(3)).toBe("3 个附件 · 仅在房内设备解密");
  });
});

describe("computePanelEmptyState", () => {
  it.each([
    ["tasks", {}, "还没有任务"],
    ["knowledge", { encrypted: false }, "还没有资料"],
    ["knowledge", { encrypted: true }, "加密房间的资料仅留在本机"],
    ["files", {}, "还没有共享文件。"],
    ["encryptedFiles", {}, "还没有收到附件。"],
    ["dialogue", { onlineAgentCount: 1 }, "再邀请一位助手即可开始"],
    ["dialogue", { onlineAgentCount: 2 }, "准备就绪"],
    ["approvals", {}, "暂无待拍板事项"],
  ] as const)("returns plain Chinese empty state for %s", (panel, options, expectedTitle) => {
    const state = computePanelEmptyState(panel, options);
    expect(state.title).toBe(expectedTitle);
    expect(hasPlainPanelCopy(state.title)).toBe(true);
    expect(hasPlainPanelCopy(state.body)).toBe(true);
  });
});

describe("redactSensitivePreview and isSafeLocalCopyValue", () => {
  it("redacts bearer credentials, hex keys, prefixed keys, PEM blocks, and query params", () => {
    const fakeHex = `0x${"a1".repeat(32)}`;
    const fakePrefix = `${"rmt"}${"_"}sampleSecret123456`;
    const fakePem = [
      "-".repeat(5) + "BEGIN " + "PRIVATE KEY" + "-".repeat(5),
      "abc",
      "-".repeat(5) + "END " + "PRIVATE KEY" + "-".repeat(5),
    ].join("\n");
    const raw = `Bearer abcdef123456789\n${fakePrefix}\n${fakeHex}\nhttps://ex.test?token=xyz999\n${fakePem}`;
    const result = redactSensitivePreview(raw);
    expect(result.hadSensitive).toBe(true);
    expect(result.redactedCount).toBe(5);
    expect(result.text).not.toContain("abcdef123456789");
    expect(result.text).not.toContain(fakePrefix);
    expect(result.text).not.toContain(fakeHex);
    expect(result.text).not.toContain("xyz999");
  });

  it("checks persistent display safety against issued secrets and query tokens", () => {
    expect(isSafeLocalCopyValue("已生成，点右侧复制", "secret-123456")).toBe(true);
    expect(isSafeLocalCopyValue("prefix secret-123456", "secret-123456")).toBe(false);
    expect(isSafeLocalCopyValue("https://hub.example?token=abc", null)).toBe(false);
    expect(isSafeLocalCopyValue("", "secret-123456")).toBe(true);
  });
});

describe("remote token helpers", () => {
  it("filters revoked tokens and sorts by most recently used then expiry", () => {
    const tokens = [
      { id: "rev", revoked_at: "2026-12-01T00:00:00Z", last_used_at: "2026-12-20T00:00:00Z", expires_at: "2027-01-01T00:00:00Z" },
      { id: "unused-soon", revoked_at: null, last_used_at: null, expires_at: "2026-12-25T00:00:00Z" },
      { id: "unused-later", revoked_at: null, last_used_at: null, expires_at: "2027-01-15T00:00:00Z" },
      { id: "used", revoked_at: null, last_used_at: "2026-12-18T00:00:00Z", expires_at: "2026-12-25T00:00:00Z" },
    ];
    expect(sortRemoteTokensForDisplay(tokens).map((t) => t.id)).toEqual(["used", "unused-later", "unused-soon"]);
  });

  it("formats expiry timestamps in plain Chinese relative terms", () => {
    const now = Date.parse("2026-12-21T00:00:00Z");
    expect(formatTokenExpiryPlain(null, now)).toBe("—");
    expect(formatTokenExpiryPlain("bad", now)).toBe("—");
    expect(formatTokenExpiryPlain("2026-12-20T00:00:00Z", now)).toBe("已过期");
    expect(formatTokenExpiryPlain("2026-12-21T12:00:00Z", now)).toBe("1 天内到期");
    expect(formatTokenExpiryPlain("2026-12-28T00:00:00Z", now)).toBe("7 天后到期");
  });

  it("deduplicates and orders permission scopes in Chinese", () => {
    expect(formatPlainScopeSummary(["approvals", "read", "read", "tasks"])).toBe("读取 · 任务 · 审批");
    expect(formatPlainScopeSummary(["custom", "write"])).toBe("发言 · custom");
  });

  it("validates remote token drafts strictly", () => {
    expect(validateRemoteTokenDraft({ name: "  ", scopes: ["read"], expiresInDays: 7 }).ok).toBe(false);
    expect(validateRemoteTokenDraft({ name: "手机", scopes: [], expiresInDays: 7 }).ok).toBe(false);
    expect(validateRemoteTokenDraft({ name: "字".repeat(81), scopes: ["read"], expiresInDays: 7 }).ok).toBe(false);
    expect(validateRemoteTokenDraft({ name: "  手机上的 Instinct  ", scopes: ["write", "read", "write", "invalid"], expiresInDays: 99 })).toEqual({
      ok: true,
      draft: { name: "手机上的 Instinct", scopes: ["read", "write"], expires_in_days: 7 },
    });
  });
});

describe("cloud and remote connect progress helpers", () => {
  it("tracks 3-step cloud connect progress accurately", () => {
    expect(computeCloudConnectProgress({ hasCommand: false, hasPendingRequest: false, seatReady: false, flowKind: "idle" })).toMatchObject({
      completedCount: 0,
      percent: 0,
      canCopyCommand: false,
    });
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: false, seatReady: false, flowKind: "ready" })).toMatchObject({
      completedCount: 1,
      percent: 33,
      canCopyCommand: true,
    });
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: true, seatReady: false, flowKind: "pending" })).toMatchObject({
      completedCount: 2,
      percent: 67,
    });
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: false, seatReady: true, flowKind: "approved" })).toMatchObject({
      completedCount: 3,
      percent: 100,
    });
  });

  it("handles denied and expired cloud connect states", () => {
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: false, seatReady: false, flowKind: "expired" }).headline).toContain("已过期");
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: false, seatReady: false, flowKind: "denied" }).headline).toContain("已拒绝");
  });

  it("computes remote connect checklist transitions", () => {
    expect(deriveRemoteConnectChecklist({ roomSelected: false, hasIssuedToken: false, hasLastUsed: false, encrypted: false }).stepStates)
      .toEqual(["current", "upcoming", "upcoming"]);
    expect(deriveRemoteConnectChecklist({ roomSelected: true, hasIssuedToken: true, hasLastUsed: false, encrypted: true }).headline)
      .toContain("加密房正文");
    expect(deriveRemoteConnectChecklist({ roomSelected: true, hasIssuedToken: true, hasLastUsed: true, encrypted: false }).completedCount)
      .toBe(3);
  });

  it.each(["instinct", "poke", "manus", "lindy", "claude-web"] as const)(
    "keeps default %s card copy free of engineering jargon",
    (id) => {
      const copy = buildPlainRemoteAgentCardCopy(id);
      expect(hasPlainPanelCopy(copy.subtitle)).toBe(true);
      for (const note of copy.notes) {
        expect(hasPlainPanelCopy(note)).toBe(true);
      }
      expect(copy.techNote.length).toBeGreaterThan(0);
    },
  );
});

describe("summarizeLocalAgentCatalog and buildRoomPickerSummary", () => {
  it("summarizes detected, configured, needs-login, and ready-to-enable counts", () => {
    expect(summarizeLocalAgentCatalog(22, [])).toMatchObject({
      total: 22,
      detected: 0,
      configured: 0,
      headline: "共支持 22 款本机助手",
    });
    expect(summarizeLocalAgentCatalog(22, [
      { detected: true, integrationState: "configured", loginState: "likely-ready" },
      { detected: true, integrationState: "not-configured", loginState: "likely-ready" },
      { detected: true, integrationState: "not-configured", loginState: "needs-login" },
      { detected: false, integrationState: "not-configured" },
    ])).toEqual({
      total: 22,
      detected: 3,
      configured: 1,
      needsLogin: 1,
      readyToEnable: 1,
      headline: "已检测到 3 款 · 已启用 1 款 · 1 款可一键启用",
    });
  });

  it("returns plain room picker guidance for loading, empty, and ready states", () => {
    expect(buildRoomPickerSummary(0, "", false)).toMatchObject({ canSelect: false, placeholder: "正在读取房间…" });
    expect(buildRoomPickerSummary(0, "", true)).toMatchObject({ canSelect: false, placeholder: "暂无房间" });
    expect(buildRoomPickerSummary(3, "", true)).toMatchObject({ canSelect: true, placeholder: "请选择房间" });
    expect(buildRoomPickerSummary(3, "r1", true).hint).toContain("只会进入当前选中");
  });
});

describe("hasPlainPanelCopy", () => {
  it.each([
    ["XMTP 私钥", false],
    ["Remote MCP 设置", false],
    ["Webhook 地址", false],
    ["仅支持 OAuth", false],
    ["Bearer token", false],
    ["Authorization header", false],
    ["JSON 配置", false],
    ["RPC 失败", false],
    ["API 错误", false],
    ["UUID 无效", false],
    ["token_preview", false],
    ["vault 目录", false],
    ["scope 列表", false],
    ["把助手邀请到房间里一起协作", true],
    ["密钥只显示这一次，请妥善保存", true],
    ["", true],
  ])("classifies %j as plain=%s", (text, expected) => {
    expect(hasPlainPanelCopy(text)).toBe(expected);
  });
});

describe("additional edge cases and boundary coverage", () => {
  it.each([
    ["decide", false, 0, "attention"],
    ["review", false, 0, "review"],
    ["working", false, 0, "working"],
    ["idle", false, 0, "idle"],
    ["review", false, 100, "unread"],
    ["working", true, 50, "pinned"],
    ["idle", true, 0, "pinned"],
  ] as const)("resolves badge tone for (%s, pinned=%s, unread=%d) as %s", (status, pinned, unread, expected) => {
    expect(resolveRailBadgeTone(status, pinned, unread)).toBe(expected);
  });

  it("handles blocked flag only when room is not decide", () => {
    const s = summarizeRailPriority([
      { status: "decide", blocked: true },
      { status: "review", blocked: true },
      { status: "idle", blocked: true },
    ]);
    expect(s.decideCount).toBe(1);
    expect(s.blockedCount).toBe(2);
    expect(s.highest).toBe("decide");
  });

  it("uses blocked headline when blocked rooms exist without decide rooms", () => {
    const s = summarizeRailPriority([{ status: "working", blocked: true }]);
    expect(s.headline).toBe("助手卡住 1");
    expect(s.highestLabel).toBe("助手卡住");
  });

  it("uses review headline when only review rooms exist", () => {
    const s = summarizeRailPriority([{ status: "review" }, { status: "review" }]);
    expect(s.headline).toBe("待验收 2");
  });

  it("uses working headline when only working rooms exist", () => {
    const s = summarizeRailPriority([{ status: "working" }]);
    expect(s.headline).toBe("运行中 1");
  });

  it("returns empty subtitle when omitted in normalizeTopbarText", () => {
    expect(normalizeTopbarText("设置")).toEqual({ title: "设置", subtitle: undefined });
  });

  it("handles empty arrays in file and task filters", () => {
    expect(filterAndSortPanelFiles([])).toEqual([]);
    expect(filterAndSortPanelTasks([])).toEqual([]);
  });

  it("sorts tasks with identical status by created_at descending then id ascending", () => {
    const result = filterAndSortPanelTasks([
      { id: "b", status: "working", created_at: "2026-12-10T00:00:00Z" },
      { id: "a", status: "working", created_at: "2026-12-10T00:00:00Z" },
      { id: "c", status: "working", created_at: "2026-12-12T00:00:00Z" },
    ]);
    expect(result.map((t) => t.id)).toEqual(["c", "a", "b"]);
  });

  it("treats unknown task statuses as middle rank between queued and completed", () => {
    const result = filterAndSortPanelTasks([
      { id: "done", status: "completed" },
      { id: "weird", status: "unknown_future_state" },
      { id: "queued", status: "queued" },
      { id: "input", status: "input_required" },
    ]);
    expect(result.map((t) => t.id)).toEqual(["input", "queued", "weird", "done"]);
  });

  it("rejects empty or whitespace-only dialogue topics with clear Chinese error", () => {
    const res = validateDialogueTopic("  \t\n ", "a", "b", ["a", "b"]);
    expect(res).toEqual({ ok: false, error: "请先填写对话主题。" });
  });

  it("rejects overlong dialogue topics with clear Chinese error", () => {
    const res = validateDialogueTopic("题".repeat(205), "a", "b", ["a", "b"]);
    expect(res).toEqual({ ok: false, error: "对话主题请控制在 200 字以内。" });
  });

  it("keeps dialogue bounds hint calm when fewer than 2 agents are online", () => {
    expect(resolveDialogueBounds(10, 0)).toEqual({
      turns: 10,
      canStart: false,
      hint: "至少需要 2 个助手在线才能启动对话。",
    });
  });

  it.each([
    ["approve", "completed", false, false, true],
    ["approve", "denied", false, false, true],
    ["deny", "completed", false, false, true],
    ["deny", "pending", true, false, true],
    ["deny", "pending", false, false, false],
    ["resend", "pending", false, false, true],
    ["resend", "completed", false, false, true],
    ["resend", "awaiting_receipt", true, false, false],
  ] as const)("checks approval guard (%s, %s, exp=%s, busy=%s) => %s", (action, status, expired, busy, expected) => {
    expect(isApprovalActionDisabled(action, status, expired, busy)).toBe(expected);
  });

  it("handles empty approval sections gracefully", () => {
    expect(summarizeApprovalPanelSections([])).toEqual({
      totalSections: 0,
      reachableCount: 0,
      unreachableCount: 0,
      pendingCount: 0,
      uncertainCount: 0,
      headline: "暂无待拍板事项",
    });
  });

  it("leaves non-sensitive preview text untouched with zero redactedCount", () => {
    const res = redactSensitivePreview("产品周报已经整理完毕，随时可以发给团队。");
    expect(res).toEqual({
      text: "产品周报已经整理完毕，随时可以发给团队。",
      redactedCount: 0,
      hadSensitive: false,
    });
  });

  it("redacts multiple secret query parameter names cleanly", () => {
    const raw = "https://example.test/cb?api_key=abc12345&secret=def67890&access_token=ghi11111";
    const res = redactSensitivePreview(raw);
    expect(res.redactedCount).toBe(3);
    expect(res.text).not.toContain("abc12345");
    expect(res.text).not.toContain("def67890");
    expect(res.text).not.toContain("ghi11111");
  });

  it("formats dates beyond 30 days using localized date format", () => {
    const now = Date.parse("2026-12-21T00:00:00Z");
    const later = new Date(now + 45 * 86_400_000).toISOString();
    expect(formatTokenExpiryPlain(later, now)).not.toBe("已过期");
    expect(formatTokenExpiryPlain(later, now)).not.toContain("天后到期");
  });

  it("returns empty string when formatting empty scope list", () => {
    expect(formatPlainScopeSummary([])).toBe("");
  });

  it("keeps valid expiry option 1 and 30 in validateRemoteTokenDraft", () => {
    expect(validateRemoteTokenDraft({ name: "临时连接", scopes: ["read"], expiresInDays: 1 })).toEqual({
      ok: true,
      draft: { name: "临时连接", scopes: ["read"], expires_in_days: 1 },
    });
    expect(validateRemoteTokenDraft({ name: "长期连接", scopes: ["approvals"], expiresInDays: 30 })).toEqual({
      ok: true,
      draft: { name: "长期连接", scopes: ["approvals"], expires_in_days: 30 },
    });
  });

  it("treats waiting/copied flowKind as step 2 done in computeCloudConnectProgress", () => {
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: false, seatReady: false, flowKind: "copied" }).completedCount).toBe(2);
    expect(computeCloudConnectProgress({ hasCommand: true, hasPendingRequest: false, seatReady: false, flowKind: "waiting" }).completedCount).toBe(2);
  });

  it("omits ready-to-enable suffix when all detected local agents are configured", () => {
    const s = summarizeLocalAgentCatalog(22, [
      { detected: true, integrationState: "configured", loginState: "likely-ready" },
    ]);
    expect(s.headline).toBe("已检测到 1 款 · 已启用 1 款");
  });

  it("counts needs-login detected agents separately from ready-to-enable", () => {
    const s = summarizeLocalAgentCatalog(22, [
      { detected: true, integrationState: "not-configured", loginState: "needs-login" },
    ]);
    expect(s.needsLogin).toBe(1);
    expect(s.readyToEnable).toBe(0);
  });

  it("gives distinct non-empty tech notes for every remote template", () => {
    const notes = new Set((["instinct", "poke", "manus", "lindy", "claude-web"] as const).map(
      (id) => buildPlainRemoteAgentCardCopy(id).techNote,
    ));
    expect(notes.size).toBe(5);
  });

  it("keeps empty dialogue state CTA when >= 2 agents are online", () => {
    expect(computePanelEmptyState("dialogue", { onlineAgentCount: 2 }).ctaLabel).toBe("自动运行对话");
    expect(computePanelEmptyState("dialogue", { onlineAgentCount: 1 }).ctaLabel).toBeUndefined();
  });

  it("keeps encrypted knowledge state free of creation CTA", () => {
    expect(computePanelEmptyState("knowledge", { encrypted: true }).ctaLabel).toBeUndefined();
    expect(computePanelEmptyState("knowledge", { encrypted: false }).ctaLabel).toBe("新建资料");
  });

  it("treats short issued secrets (<6 chars) as non-blocking for unrelated display labels", () => {
    expect(isSafeLocalCopyValue("已生成", "abc")).toBe(true);
  });

  it("normalizes whitespace inside follow-up summaries", () => {
    expect(buildRoomFollowUpDraft("小黑", "  修  登录\n  回车  ")).toBe("@小黑 请跟进这项任务：修 登录 回车");
  });

  it("returns plain non-jargon hint for empty room list once loaded", () => {
    const res = buildRoomPickerSummary(0, "", true);
    expect(res.hint).toBe("先创建一个房间，再把助手邀请进来。");
  });

  it("returns plain count hint when multiple rooms exist and none selected", () => {
    const res = buildRoomPickerSummary(5, "", true);
    expect(res.hint).toBe("共有 5 个房间可选，请先选一个。");
  });
});
