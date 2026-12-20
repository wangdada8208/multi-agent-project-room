import { describe, expect, it } from "vitest";
import {
  LOCAL_SEARCH_PRIVACY_NOTE,
  PINNED_BAR_HINT,
  PINNED_BAR_LABEL,
  SHORTCUT_GROUPS,
  SHORTCUT_TOTAL_COUNT,
  countRoomMembersByRole,
  describeEncryptionTrust,
  detectShortcutPlatform,
  filterShortcutGroups,
  formatIdentifierSafe,
  formatMembersSummaryLine,
  formatPinnedSummary,
  formatShortcutKeys,
  hasEncryptionJargon,
  recoveryPassedDateLabel,
  redactIdentifierPreview,
  resolveEncryptionTrustState,
  resolveRecoveryDrillState,
  roomSearchCoverageText,
  roomSearchEmptyHint,
  safeSearchExcerpt,
  safeSearchHighlightSegments,
  sortDrawerAssistants,
  sortDrawerHumans,
  splitShortcutTokens,
  wrapSearchResultIndex,
} from "./roomHeaderTrust";

describe("roomHeaderTrust — encryption trust", () => {
  it("resolves all five encryption trust states accurately", () => {
    expect(resolveEncryptionTrustState({ encrypted: false, ready: true })).toBe("plain");
    expect(resolveEncryptionTrustState({ ready: true, needsKeyConfirm: true })).toBe("unverified");
    expect(resolveEncryptionTrustState({ ready: true })).toBe("ready");
    expect(resolveEncryptionTrustState({ ready: false, connecting: true })).toBe("connecting");
    expect(resolveEncryptionTrustState({ ready: false })).toBe("locked");
  });

  it("maps each state to plain Chinese trust copy with zero engineering jargon", () => {
    const cases = [
      { ready: true },
      { ready: false, connecting: true },
      { ready: false },
      { encrypted: false, ready: false },
      { ready: true, needsKeyConfirm: true },
    ] as const;

    for (const input of cases) {
      const trust = describeEncryptionTrust(input);
      const joined = [
        trust.badgeLabel,
        trust.shortLabel,
        trust.headerLabel,
        trust.title,
        trust.subtitle,
        trust.audienceLine,
        trust.keyStateLabel,
        ...trust.checklist,
      ].join("\n");
      expect(hasEncryptionJargon(joined)).toBe(false);
      expect(trust.checklist.length).toBeGreaterThanOrEqual(3);
    }
  });

  it("uses jade for ready, info for connecting, amber for locked/unverified, neutral for plain", () => {
    expect(describeEncryptionTrust({ ready: true }).tone).toBe("jade");
    expect(describeEncryptionTrust({ ready: false, connecting: true }).tone).toBe("info");
    expect(describeEncryptionTrust({ ready: false }).tone).toBe("amber");
    expect(describeEncryptionTrust({ ready: true, needsKeyConfirm: true }).tone).toBe("amber");
    expect(describeEncryptionTrust({ encrypted: false, ready: false }).tone).toBe("neutral");
  });

  it("formats and redacts identifiers safely", () => {
    expect(formatIdentifierSafe("  abc  ", "空")).toBe("abc");
    expect(formatIdentifierSafe("   ", "尚未生成")).toBe("尚未生成");
    expect(formatIdentifierSafe(null, "尚未解锁")).toBe("尚未解锁");
    expect(redactIdentifierPreview("0x1234567890abcdef1234567890abcdef12345678")).toBe("0x1234…5678");
    expect(redactIdentifierPreview("short-id")).toBe("short-id");
    expect(redactIdentifierPreview("   ")).toBe("尚未生成");
  });

  it("detects engineering jargon tokens", () => {
    expect(hasEncryptionJargon("XMTP relay")).toBe(true);
    expect(hasEncryptionJargon("MLS group")).toBe(true);
    expect(hasEncryptionJargon("raw ciphertext")).toBe(true);
    expect(hasEncryptionJargon("0xabcdef012345")).toBe(true);
    expect(hasEncryptionJargon("只有房间里的人能看到")).toBe(false);
  });
});

describe("roomHeaderTrust — local search helpers", () => {
  it("highlights regex metacharacters as literal substrings without throwing", () => {
    const text = "检查 [a+b]*(c)? 表达式";
    const segments = safeSearchHighlightSegments(text, "[a+b]*(c)?");
    expect(segments.filter((s) => s.match).map((s) => s.text)).toEqual(["[a+b]*(c)?"]);
    expect(segments.map((s) => s.text).join("")).toBe(text);
  });

  it("returns unhighlighted text for blank queries", () => {
    expect(safeSearchHighlightSegments("普通消息", "   ")).toEqual([{ text: "普通消息", match: false }]);
  });

  it("produces safe centered excerpts for very long text", () => {
    const longText = `${"前".repeat(100)}目标关键词${"后".repeat(100)}`;
    const excerpt = safeSearchExcerpt(longText, "目标关键词", 40);
    expect(excerpt).toContain("目标关键词");
    expect(excerpt.startsWith("…")).toBe(true);
    expect(excerpt.endsWith("…")).toBe(true);
  });

  it("clamps invalid excerpt maxLength safely", () => {
    const excerpt = safeSearchExcerpt("这是一段很长很长的测试消息内容，用来验证边界", "测试", 0);
    expect(excerpt.length).toBeGreaterThanOrEqual(8);
  });

  it("writes plain-language empty hints tailored to encryption and sender filters", () => {
    expect(roomSearchEmptyHint("报价单", true, false)).toContain(LOCAL_SEARCH_PRIVACY_NOTE);
    expect(roomSearchEmptyHint("报价单", true, true)).toContain("切换回全部发送者");
    expect(roomSearchEmptyHint("报价单", false, true)).not.toContain("已解开");
    expect(roomSearchEmptyHint("   ", true, false)).toBe(LOCAL_SEARCH_PRIVACY_NOTE);
  });

  it("truncates overly long queries inside the empty hint and strips newlines", () => {
    const hint = roomSearchEmptyHint(`第一行\n${"字".repeat(40)}`, true, false);
    expect(hint).not.toContain("\n");
    expect(hint).toContain("…");
  });

  it("includes both base and local-only privacy wording in coverage text", () => {
    const empty = roomSearchCoverageText(null, "平台看不到聊天内容");
    expect(empty).toContain("暂时没有已加载的消息");
    expect(empty).toContain("平台看不到聊天内容");
    expect(empty).toContain(LOCAL_SEARCH_PRIVACY_NOTE);

    const filled = roomSearchCoverageText(
      { count: 18, oldest: 1000, newest: 1000 },
      "平台看不到聊天内容",
      () => "2026/12/20",
    );
    expect(filled).toContain("18 条消息（2026/12/20）");
    expect(filled).toContain(LOCAL_SEARCH_PRIVACY_NOTE);
  });

  it("wraps search result index cyclically in both directions", () => {
    expect(wrapSearchResultIndex(-1, 1, 3)).toBe(0);
    expect(wrapSearchResultIndex(-1, -1, 3)).toBe(2);
    expect(wrapSearchResultIndex(2, 1, 3)).toBe(0);
    expect(wrapSearchResultIndex(0, -1, 3)).toBe(2);
    expect(wrapSearchResultIndex(0, 1, 0)).toBe(-1);
  });
});

describe("roomHeaderTrust — shortcuts catalog & platform formatting", () => {
  it("detects mac vs other platforms reliably", () => {
    expect(detectShortcutPlatform("MacIntel")).toBe("mac");
    expect(detectShortcutPlatform("Mozilla/5.0 (Macintosh; Intel Mac OS X)")).toBe("mac");
    expect(detectShortcutPlatform("Win32")).toBe("other");
    expect(detectShortcutPlatform("Linux x86_64")).toBe("other");
    expect(detectShortcutPlatform(null)).toBe("other");
  });

  it("formats platform modifiers cleanly", () => {
    expect(formatShortcutKeys("⌘ / Ctrl + K", "mac")).toBe("⌘ + K");
    expect(formatShortcutKeys("Alt + ↓", "mac")).toBe("⌥ + ↓");
    expect(formatShortcutKeys("⌘ / Ctrl + K", "other")).toBe("Ctrl + K");
    expect(formatShortcutKeys("Alt + ↓", "other")).toBe("Alt + ↓");
    expect(formatShortcutKeys("⌘ / Ctrl + K", "both")).toBe("⌘ / Ctrl + K");
  });

  it("splits shortcut keys into keycaps and separators without changing textContent", () => {
    for (const sample of ["G 然后 H", "J 或 ]", "⌘ / Ctrl + K", "F6 / Shift + F6", "Enter", "/"]) {
      const tokens = splitShortcutTokens(sample);
      expect(tokens.map((t) => t.text).join("")).toBe(sample);
      expect(tokens.some((t) => t.kind === "key")).toBe(true);
    }
  });

  it("filters shortcut groups by description, key, group title, and platform label", () => {
    expect(filterShortcutGroups(SHORTCUT_GROUPS, "", "both").reduce((s, g) => s + g.items.length, 0))
      .toBe(SHORTCUT_TOTAL_COUNT);

    const byDesc = filterShortcutGroups(SHORTCUT_GROUPS, "发送消息", "both");
    expect(byDesc).toHaveLength(1);
    expect(byDesc[0]?.items).toEqual([{ keys: "Enter", description: "发送消息" }]);

    const byPlatform = filterShortcutGroups(SHORTCUT_GROUPS, "⌘ + K", "mac");
    expect(byPlatform.some((g) => g.items.some((i) => i.keys === "⌘ + K"))).toBe(true);

    const byGroup = filterShortcutGroups(SHORTCUT_GROUPS, "处理审批", "other");
    expect(byGroup).toHaveLength(1);
    expect(byGroup[0]?.title).toBe("处理审批");

    expect(filterShortcutGroups(SHORTCUT_GROUPS, "不存在的快捷键 xyz", "both")).toEqual([]);
  });

  it("renders standalone slash and punctuation keys as keycaps instead of separators", () => {
    expect(splitShortcutTokens("/")).toEqual([{ text: "/", kind: "key" }]);
    expect(splitShortcutTokens("?")).toEqual([{ text: "?", kind: "key" }]);
    expect(splitShortcutTokens("@")).toEqual([{ text: "@", kind: "key" }]);
  });

  it("handles undefined and non-string-like search highlights gracefully", () => {
    expect(safeSearchHighlightSegments("hello", "")).toEqual([{ text: "hello", match: false }]);
    expect(safeSearchExcerpt("", "abc", 20)).toBe("");
  });

  it("treats owner-and-me human as single entry in onlineHumans count", () => {
    const counts = countRoomMembersByRole(
      [{ id: "me", name: "我", isOwner: true, isMe: true, online: false }],
      [],
    );
    expect(counts.onlineHumans).toBe(1);
    expect(counts.offlineHumans).toBe(0);
    expect(counts.owners).toBe(1);
  });

  it("uses current time fallback when recovery drill passes without persisted date", () => {
    const now = new Date(2026, 11, 20, 4, 30, 0).getTime();
    const state = resolveRecoveryDrillState({
      saved: true,
      tried: true,
      family: true,
      persistedPassedAt: null,
      passedAtMs: null,
    }, now);
    expect(state.badgeText).toBe("演练通过 · 12 月 20 日");
  });

  it("formats room search coverage date range when oldest differs from newest", () => {
    const text = roomSearchCoverageText(
      { count: 7, oldest: 1000, newest: 86_401_000 },
      "平台看不到聊天内容",
      (ms) => (ms === 1000 ? "2026/12/01" : "2026/12/02"),
    );
    expect(text).toContain("2026/12/01 至 2026/12/02");
  });

  it("keeps shortcut catalog free of engineering jargon", () => {
    const allText = SHORTCUT_GROUPS.flatMap((g) => [g.title, ...g.items.map((i) => i.description)]).join("\n");
    expect(hasEncryptionJargon(allText)).toBe(false);
    expect(allText).not.toMatch(/cache|hook|storage|RPC|WebSocket|api/iu);
  });
});

describe("roomHeaderTrust — pinned bar & members drawer helpers", () => {
  it("formats pinned summaries with safe fallbacks and truncation", () => {
    expect(PINNED_BAR_LABEL).toBe("钉在房顶（只对我）");
    expect(PINNED_BAR_HINT).toBe("只保存在这台设备上，别人看不到。");
    expect(formatPinnedSummary("  小满 ", "验收\n记录")).toEqual({
      sender: "小满",
      excerpt: "验收 记录",
      truncated: false,
    });
    expect(formatPinnedSummary("   ", "   ")).toEqual({
      sender: "房间成员",
      excerpt: "已钉住的消息",
      truncated: false,
    });
    const truncated = formatPinnedSummary("阿周", "A".repeat(40), 16);
    expect(truncated.truncated).toBe(true);
    expect(truncated.excerpt.endsWith("…")).toBe(true);
    expect(truncated.excerpt.length).toBeLessThanOrEqual(16);
  });

  it("counts humans and assistants by role and state accurately", () => {
    const counts = countRoomMembersByRole(
      [
        { id: "h1", name: "房主", isOwner: true, isMe: true, online: true },
        { id: "h2", name: "小林", online: true },
        { id: "h3", name: "阿周", online: false },
      ],
      [
        { id: "a1", name: "甲", origin: "local", workState: "working", paused: false },
        { id: "a2", name: "乙", origin: "cloud", workState: "blocked", paused: false },
        { id: "a3", name: "丙", origin: "cloud", workState: "needs_review", paused: false },
        { id: "a4", name: "丁", origin: "local", workState: "working", paused: true },
        { id: "a5", name: "戊", origin: "local", workState: "idle", paused: false, pending: true },
      ],
    );

    expect(counts).toEqual({
      humans: 3,
      owners: 1,
      collaborators: 2,
      onlineHumans: 2,
      offlineHumans: 1,
      assistants: 5,
      cloudAssistants: 2,
      localAssistants: 3,
      working: 1,
      blocked: 1,
      needsReview: 1,
      needsAttention: 2,
      paused: 1,
      pendingEntry: 1,
      readyAssistants: 3,
    });
    expect(formatMembersSummaryLine(counts)).toBe("3 位真人 · 5 位助手 · 1 位正在干活 · 2 件等你处理 · 1 位待入房");
  });

  it("sorts humans owner-first and assistants attention-first without mutating inputs", () => {
    const humans = [
      { id: "u3", name: "离线", online: false },
      { id: "u2", name: "在线", online: true },
      { id: "u1", name: "房主", isOwner: true, online: true },
    ];
    const sortedHumans = sortDrawerHumans(humans);
    expect(sortedHumans.map((h) => h.id)).toEqual(["u1", "u2", "u3"]);
    expect(humans.map((h) => h.id)).toEqual(["u3", "u2", "u1"]);

    const assistants = [
      { id: "p", name: "已暂停", origin: "local" as const, workState: "blocked" as const, paused: true },
      { id: "i", name: "空闲", origin: "local" as const, workState: "idle" as const, paused: false },
      { id: "w", name: "干活", origin: "cloud" as const, workState: "working" as const, paused: false },
      { id: "r", name: "待验收", origin: "cloud" as const, workState: "needs_review" as const, paused: false },
      { id: "b", name: "拍板", origin: "local" as const, workState: "blocked" as const, paused: false },
    ];
    expect(sortDrawerAssistants(assistants).map((a) => a.id)).toEqual(["b", "r", "w", "i", "p"]);
    expect(assistants.map((a) => a.id)).toEqual(["p", "i", "w", "r", "b"]);
  });
});

describe("roomHeaderTrust — recovery drill state machine", () => {
  it("gates step 2 behind saved and step 3 behind tried", () => {
    expect(resolveRecoveryDrillState({
      saved: false,
      tried: true,
      family: true,
      persistedPassedAt: null,
      passedAtMs: null,
    })).toMatchObject({
      step: "write",
      completedCount: 0,
      effectiveTried: false,
      effectiveFamily: false,
      passed: false,
      badgeText: "就差一步",
    });

    expect(resolveRecoveryDrillState({
      saved: true,
      tried: false,
      family: true,
      persistedPassedAt: null,
      passedAtMs: null,
    })).toMatchObject({
      step: "try",
      completedCount: 1,
      effectiveFamily: false,
      passed: false,
      badgeText: "就差一步",
    });
  });

  it("formats passed badge date once all three steps complete", () => {
    const ts = new Date(2026, 11, 20, 10, 0, 0).getTime();
    expect(recoveryPassedDateLabel(ts)).toBe("演练通过 · 12 月 20 日");
    expect(resolveRecoveryDrillState({
      saved: true,
      tried: true,
      family: true,
      persistedPassedAt: ts,
      passedAtMs: null,
    })).toMatchObject({
      step: "passed",
      completedCount: 3,
      passed: true,
      badgeText: "演练通过 · 12 月 20 日",
    });
  });
});
