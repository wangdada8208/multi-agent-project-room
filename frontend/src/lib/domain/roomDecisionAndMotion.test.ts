import { describe, expect, it } from "vitest";
import {
  acquireDecisionLock,
  CALM_DRAWER_BEZIER,
  CALM_STANDARD_BEZIER,
  clampDurationMs,
  computeDampingRatio,
  createDecisionLockSet,
  DAMPED_SPRING_DRAWER,
  DAMPED_SPRING_GENTLE,
  DAMPED_SPRING_SNAPPY,
  decisionActionGuard,
  decisionAriaAnnouncement,
  describeRoomLockPlainly,
  formatSearchPositionLabel,
  hasEngineeringJargon,
  isDecisionLocked,
  isPrototypeKey,
  isRestrainedSpring,
  isSafeImeConfirmKey,
  isValidCubicBezier,
  MAX_CALM_DURATION_MS,
  rankMentionCandidates,
  rankSlashCommands,
  releaseDecisionLock,
  resolveCubicBezier,
  resolveLayoutMode,
  resolveMenuActiveIndex,
  resolveTransitionForMotion,
  safeMemberCount,
  sanitizeDecisionKey,
  scoreMentionMatch,
  sliceSearchHighlight,
  stepSearchMatchIndex,
  transitionDecisionState,
  type DecisionCardStatus,
  type DecisionTransitionEvent,
  type MentionRankCandidate,
  type SlashCommandRankItem,
} from "./roomDecisionAndMotion";

const SAMPLE_MENTIONS: MentionRankCandidate[] = [
  { id: "all", name: "全体", actor: "shortcut" },
  { id: "claude", name: "Claude Code", actor: "cloud" },
  { id: "codex", name: "Codex", actor: "local" },
  { id: "gemini", name: "Gemini CLI", actor: "local", status: "待入群" },
  { id: "paused", name: "LegacyBot", actor: "local", disabled: true },
  { id: "alice", name: "Alice", actor: "human" },
];

const SAMPLE_COMMANDS: SlashCommandRankItem[] = [
  { id: "progress", label: "叫所有助手报进度", hint: "发出一句追问看看做到哪了", keywords: ["进度", "status"] },
  { id: "checklist", label: "打开核对清单", hint: "查看待验收项", keywords: ["清单", "checklist"] },
  { id: "search", label: "搜索聊天记录", hint: "在本机查找已加载消息", keywords: ["搜索", "search", "find"] },
  { id: "invite", label: "邀请成员或助手", hint: "生成一次性邀请链接", keywords: ["邀请", "invite"] },
  { id: "lock", label: "立即锁定房间", hint: "收起本机已解开的聊天", keywords: ["锁定", "lock"] },
];

describe("roomDecisionAndMotion: prototype safety & decision locks", () => {
  it.each([
    "__proto__",
    "constructor",
    "prototype",
    "toString",
    "valueOf",
    "hasOwnProperty",
    "isPrototypeOf",
    "propertyIsEnumerable",
    "toLocaleString",
  ])("flags %s as a prototype key and refuses lock acquisition", (protoKey) => {
    expect(isPrototypeKey(protoKey)).toBe(true);
    expect(sanitizeDecisionKey(protoKey)).toBe("decision-unknown");
    const locked = createDecisionLockSet([protoKey]);
    expect(locked.size).toBe(0);
    expect(isDecisionLocked(locked, protoKey)).toBe(true);
    const attempt = acquireDecisionLock(locked, protoKey);
    expect(attempt.acquired).toBe(false);
    expect(attempt.key).toBeNull();
  });

  it("strips control and bidi override chars from decision keys", () => {
    expect(sanitizeDecisionKey("req\u202e-123\u0000\t")).toBe("key:req-123");
    expect(sanitizeDecisionKey("   \n\r  ")).toBe("decision-unknown");
    expect(sanitizeDecisionKey("a".repeat(200))).toBe(`key:${"a".repeat(128)}`);
  });

  it("prevents duplicate lock acquisition and allows clean release", () => {
    const empty = createDecisionLockSet();
    const first = acquireDecisionLock(empty, "req-1");
    expect(first.acquired).toBe(true);
    expect(isDecisionLocked(first.next, "req-1")).toBe(true);

    const second = acquireDecisionLock(first.next, "req-1");
    expect(second.acquired).toBe(false);
    expect(second.next).toBe(first.next);

    const released = releaseDecisionLock(first.next, "req-1");
    expect(isDecisionLocked(released, "req-1")).toBe(false);
    expect(releaseDecisionLock(released, "req-1")).toBe(released);
    expect(releaseDecisionLock(released, "__proto__")).toBe(released);
  });

  it("keeps lock sets immutable when adding/removing separate keys", () => {
    const base = createDecisionLockSet(["a"]);
    const withB = acquireDecisionLock(base, "b").next;
    expect(isDecisionLocked(base, "a")).toBe(true);
    expect(isDecisionLocked(base, "b")).toBe(false);
    expect(isDecisionLocked(withB, "a")).toBe(true);
    expect(isDecisionLocked(withB, "b")).toBe(true);
  });
});

describe("roomDecisionAndMotion: decision state machine", () => {
  const validTransitions: Array<[DecisionCardStatus, DecisionTransitionEvent, DecisionCardStatus]> = [
    ["pending", "approve", "syncing"],
    ["pending", "deny", "denied"],
    ["pending", "expire", "expired"],
    ["syncing", "sync_done", "approved"],
    ["syncing", "sync_failed", "pending"],
    ["syncing", "reset", "pending"],
    ["expired", "reset", "pending"],
  ];

  it.each(validTransitions)("transitions %s via %s -> %s", (from, event, expected) => {
    const res = transitionDecisionState(from, event, "Gemini CLI");
    expect(res.accepted).toBe(true);
    expect(res.status).toBe(expected);
    expect(res.locked).toBe(expected !== "pending");
    expect(hasEngineeringJargon(res.announcement)).toBe(false);
  });

  const rejectedTransitions: Array<[DecisionCardStatus, DecisionTransitionEvent]> = [
    ["pending", "sync_done"],
    ["pending", "sync_failed"],
    ["pending", "reset"],
    ["syncing", "approve"],
    ["syncing", "deny"],
    ["syncing", "expire"],
    ["approved", "approve"],
    ["approved", "deny"],
    ["approved", "reset"],
    ["approved", "expire"],
    ["approved", "sync_done"],
    ["approved", "sync_failed"],
    ["denied", "approve"],
    ["denied", "deny"],
    ["denied", "reset"],
    ["denied", "expire"],
    ["denied", "sync_done"],
    ["denied", "sync_failed"],
    ["expired", "approve"],
    ["expired", "deny"],
    ["expired", "sync_done"],
    ["expired", "sync_failed"],
  ];

  it.each(rejectedTransitions)("rejects illegal transition %s via %s", (from, event) => {
    const res = transitionDecisionState(from, event, "Codex");
    expect(res.accepted).toBe(false);
    expect(res.status).toBe(from);
  });

  it("produces plain-language aria announcements for every decision state", () => {
    const statuses: DecisionCardStatus[] = ["pending", "syncing", "approved", "denied", "expired"];
    for (const status of statuses) {
      const text = decisionAriaAnnouncement(status, "王达");
      expect(text).toContain("王达");
      expect(hasEngineeringJargon(text)).toBe(false);
    }
    expect(decisionAriaAnnouncement("pending", "   ")).toContain("申请人");
  });

  it("enforces decisionActionGuard for every blocked state", () => {
    expect(decisionActionGuard({ status: "pending", busy: false, canDecide: true })).toEqual({
      canApprove: true,
      canDeny: true,
      disabledReason: null,
    });
    expect(decisionActionGuard({ status: "pending", busy: false, canDecide: false }).disabledReason).toBe("正在等房主处理");
    expect(decisionActionGuard({ status: "pending", busy: true, canDecide: true }).disabledReason).toContain("请勿重复点击");
    expect(decisionActionGuard({ status: "pending", busy: false, canDecide: true, locked: true }).disabledReason).toContain("请勿重复点击");
    expect(decisionActionGuard({ status: "syncing", busy: false, canDecide: true }).disabledReason).toContain("正在同步");
    expect(decisionActionGuard({ status: "approved", busy: false, canDecide: true }).disabledReason).toBe("已同意加入");
    expect(decisionActionGuard({ status: "denied", busy: false, canDecide: true }).disabledReason).toBe("已拒绝加入");
    expect(decisionActionGuard({ status: "expired", busy: false, canDecide: true }).disabledReason).toBe("申请已过期");
  });
});

describe("roomDecisionAndMotion: mention & slash command ranking", () => {
  it("guards IME confirm keys during composition", () => {
    expect(isSafeImeConfirmKey({ key: "Enter", isComposing: true })).toBe(false);
    expect(isSafeImeConfirmKey({ key: "Enter", nativeEvent: { isComposing: true } })).toBe(false);
    expect(isSafeImeConfirmKey({ key: "Tab", keyCode: 229 })).toBe(false);
    expect(isSafeImeConfirmKey({ key: "Enter" })).toBe(true);
    expect(isSafeImeConfirmKey({ key: "Tab" })).toBe(true);
    expect(isSafeImeConfirmKey({ key: "Escape" })).toBe(false);
  });

  it.each([
    [0, 1, 3, 1],
    [2, 1, 3, 0],
    [0, -1, 3, 2],
    [1, -5, 3, 2],
    [0, 1, 0, -1],
    [0, 1, -2, -1],
    [Number.NaN, 1, 4, 1],
  ])("resolveMenuActiveIndex(%s, %s, %s) -> %s", (curr, delta, count, expected) => {
    expect(resolveMenuActiveIndex(curr, delta, count)).toBe(expected);
  });

  it("ranks shortcuts first and idle assistants ahead of busy/pending/disabled", () => {
    const workStates = new Map<string, string | undefined>([
      ["claude", "working"],
      ["codex", "idle"],
    ]);
    const ranked = rankMentionCandidates(SAMPLE_MENTIONS, "", workStates);
    expect(ranked[0].id).toBe("all");
    expect(ranked[1].id).toBe("codex");
    expect(ranked[ranked.length - 1].id).toBe("paused");
  });

  it("filters disabled mentions when excludeDisabled is true", () => {
    const ranked = rankMentionCandidates(SAMPLE_MENTIONS, "", undefined, { excludeDisabled: true });
    expect(ranked.some((item) => item.id === "paused")).toBe(false);
  });

  it("scores exact > prefix > word-start > substring > miss", () => {
    const c = { name: "Claude Code", actor: "cloud" as const };
    expect(scoreMentionMatch(c, "claude code")).toBe(200);
    expect(scoreMentionMatch(c, "clau")).toBe(150);
    expect(scoreMentionMatch(c, "code")).toBe(120);
    expect(scoreMentionMatch(c, "aude")).toBe(80);
    expect(scoreMentionMatch(c, "zzz")).toBe(-1);
  });

  it("handles regex metacharacters safely in mention and slash queries", () => {
    const weird = [{ id: "w", name: "Bot(v1)+[a]", actor: "local" as const }];
    expect(rankMentionCandidates(weird, "(v1)+").map((x) => x.id)).toEqual(["w"]);
    expect(rankSlashCommands(SAMPLE_COMMANDS, "[a-z]*")).toEqual([]);
  });

  it("ranks slash commands deterministically by label/keyword/hint", () => {
    expect(rankSlashCommands(SAMPLE_COMMANDS, "")).toHaveLength(SAMPLE_COMMANDS.length);
    expect(rankSlashCommands(SAMPLE_COMMANDS, "search")[0].id).toBe("search");
    expect(rankSlashCommands(SAMPLE_COMMANDS, "锁定")[0].id).toBe("lock");
    expect(rankSlashCommands(SAMPLE_COMMANDS, "邀请链接")[0].id).toBe("invite");
    expect(rankSlashCommands(SAMPLE_COMMANDS, "不存在的命令")).toEqual([]);
  });
});

describe("roomDecisionAndMotion: plain-language E2EE lock summaries", () => {
  it.each([
    [{ ready: true, memberCount: 4 }, "verified", "已核对加密", "ok", true],
    [{ ready: true, hasNewUnverifiedMember: true, memberCount: 3 }, "member_unverified", "有新成员待核对", "warn", true],
    [{ ready: false, offline: true }, "offline_locked", "离线已上锁", "neutral", true],
    [{ ready: true, offline: true }, "offline_locked", "离线已上锁", "neutral", true],
    [{ ready: false, connecting: true }, "connecting", "正在连接加密", "neutral", false],
    [{ ready: false }, "locked", "加密未解锁", "neutral", false],
  ] as const)("describes %o as %s without engineering jargon", (input, state, badge, tone, isProtected) => {
    const summary = describeRoomLockPlainly(input);
    expect(summary.state).toBe(state);
    expect(summary.badgeLabel).toBe(badge);
    expect(summary.tone).toBe(tone);
    expect(summary.isProtected).toBe(isProtected);
    expect(hasEngineeringJargon(summary.badgeLabel)).toBe(false);
    expect(hasEngineeringJargon(summary.shortLabel)).toBe(false);
    expect(hasEngineeringJargon(summary.detailLine)).toBe(false);
    expect(hasEngineeringJargon(summary.ariaLabel)).toBe(false);
  });

  it.each([-5, Number.NaN, Number.POSITIVE_INFINITY, 0, 2.9, 10])(
    "safeMemberCount(%s) yields a non-negative integer",
    (raw) => {
      const n = safeMemberCount(raw);
      expect(Number.isInteger(n)).toBe(true);
      expect(n).toBeGreaterThanOrEqual(0);
    },
  );

  it.each(["XMTP", "AES-256", "ciphertext", "payload", "WebSocket", "inboxId", "groupId", "key bundle"])(
    "detects engineering jargon word %s",
    (word) => {
      expect(hasEngineeringJargon(`消息使用 ${word} 传输`)).toBe(true);
    },
  );

  it.each(["端到端加密，只有房间成员能看到", "已上锁，草稿保存在本机", "已同意加入"])(
    "accepts plain Chinese copy: %s",
    (copy) => {
      expect(hasEngineeringJargon(copy)).toBe(false);
    },
  );
});

describe("roomDecisionAndMotion: safe local search highlight slicing", () => {
  it("handles empty text or empty query cleanly", () => {
    expect(sliceSearchHighlight("", "登录")).toEqual({ segments: [], matchCount: 0, truncated: false });
    expect(sliceSearchHighlight("登录修复", "")).toEqual({
      segments: [{ text: "登录修复", match: false }],
      matchCount: 0,
      truncated: false,
    });
    expect(sliceSearchHighlight("登录修复", "   ")).toEqual({
      segments: [{ text: "登录修复", match: false }],
      matchCount: 0,
      truncated: false,
    });
  });

  it("slices multiple literal matches case-insensitively and preserves text", () => {
    const text = "Login 回车提交，login 按钮防重复，LOGIN 手机端检查";
    const result = sliceSearchHighlight(text, "login");
    expect(result.matchCount).toBe(3);
    expect(result.truncated).toBe(false);
    expect(result.segments.map((s) => s.text).join("")).toBe(text);
    expect(result.segments.filter((s) => s.match).map((s) => s.text)).toEqual(["Login", "login", "LOGIN"]);
  });

  it("treats regex metacharacters as literal strings (zero ReDoS)", () => {
    const text = "price is (a+)+$ and .* literal";
    const res = sliceSearchHighlight(text, "(a+)+$");
    expect(res.matchCount).toBe(1);
    expect(res.segments.filter((s) => s.match)[0].text).toBe("(a+)+$");
  });

  it("respects contextChars window and maxSegments cap", () => {
    const long = `${"前".repeat(50)}关键目标${"后".repeat(50)}`;
    const windowed = sliceSearchHighlight(long, "关键目标", { contextChars: 6 });
    expect(windowed.matchCount).toBe(1);
    expect(windowed.truncated).toBe(true);
    expect(windowed.segments.map((s) => s.text).join("")).toBe(`${"前".repeat(6)}关键目标${"后".repeat(6)}`);

    const many = "ab-".repeat(40);
    const capped = sliceSearchHighlight(many, "ab", { maxSegments: 5 });
    expect(capped.segments.length).toBeLessThanOrEqual(5);
    expect(capped.truncated).toBe(true);
    expect(capped.matchCount).toBe(40);
  });

  it.each([
    [-1, 3, 1, 0],
    [0, 3, 1, 1],
    [2, 3, 1, 0],
    [-1, 3, -1, 2],
    [0, 3, -1, 2],
    [1, 3, -1, 0],
    [0, 0, 1, -1],
    [0, -2, -1, -1],
  ] as const)("stepSearchMatchIndex(%s, %s, %s) -> %s", (curr, total, delta, expected) => {
    expect(stepSearchMatchIndex(curr, total, delta)).toBe(expected);
  });

  it("formats plain-language search position labels", () => {
    expect(formatSearchPositionLabel(-1, 0, 0)).toBe("没有找到匹配消息");
    expect(formatSearchPositionLabel(-1, 4, 4)).toBe("找到 4 条结果");
    expect(formatSearchPositionLabel(1, 4, 4)).toBe("找到 4 条结果 · 第 2 条");
    expect(formatSearchPositionLabel(0, 12, 5)).toBe("找到 12 条结果，已显示最近 5 条 · 第 1 条");
    expect(formatSearchPositionLabel(9, 5, 5)).toBe("找到 5 条结果");
  });
});

describe("roomDecisionAndMotion: calm Apple springs & reduced-motion degradation", () => {
  it.each([
    ["snappy", DAMPED_SPRING_SNAPPY],
    ["gentle", DAMPED_SPRING_GENTLE],
    ["drawer", DAMPED_SPRING_DRAWER],
  ])("spring %s is calm and restrained (0.75 <= damping ratio <= 1.35)", (_, cfg) => {
    const ratio = computeDampingRatio(cfg);
    expect(Number.isFinite(ratio)).toBe(true);
    expect(isRestrainedSpring(cfg)).toBe(true);
  });

  it("rejects bouncy or invalid springs", () => {
    expect(isRestrainedSpring({ stiffness: 500, damping: 8, mass: 1 })).toBe(false);
    expect(isRestrainedSpring({ stiffness: 100, damping: 40, mass: 1 })).toBe(false);
    expect(isRestrainedSpring({ stiffness: 0, damping: 30, mass: 1 })).toBe(false);
    expect(isRestrainedSpring({ stiffness: 300, damping: -5, mass: 1 })).toBe(false);
    expect(isRestrainedSpring({ stiffness: 300, damping: 30, mass: Number.NaN })).toBe(false);
  });

  it.each([
    [-10, 0],
    [0, 0],
    [180, 180],
    [9999, MAX_CALM_DURATION_MS],
    [Number.NaN, 0],
    [Number.POSITIVE_INFINITY, 0],
  ])("clampDurationMs(%s) -> %s", (ms, expected) => {
    expect(clampDurationMs(ms)).toBe(expected);
  });

  it("forces zero-delay transition and disables layout animations when reducedMotion is true", () => {
    const spring = DAMPED_SPRING_SNAPPY;
    expect(resolveTransitionForMotion(spring, true)).toEqual({ duration: 0 });
    expect(resolveTransitionForMotion(spring, false)).toBe(spring);
    expect(resolveLayoutMode("position", true)).toBe(false);
    expect(resolveLayoutMode("size", true)).toBe(false);
    expect(resolveLayoutMode(true, true)).toBe(false);
    expect(resolveLayoutMode("position", false)).toBe("position");
  });

  it("validates and safely falls back invalid cubic-bezier tuples", () => {
    expect(isValidCubicBezier(CALM_STANDARD_BEZIER)).toBe(true);
    expect(isValidCubicBezier(CALM_DRAWER_BEZIER)).toBe(true);
    expect(isValidCubicBezier([-0.1, 0, 0.5, 1])).toBe(false);
    expect(isValidCubicBezier([0.2, 0, 1.5, 1])).toBe(false);
    expect(isValidCubicBezier([Number.NaN, 0, 0.5, 1])).toBe(false);
    expect(resolveCubicBezier([1.2, 0, 0.5, 1])).toEqual(CALM_STANDARD_BEZIER);
    expect(resolveCubicBezier(CALM_DRAWER_BEZIER)).toEqual(CALM_DRAWER_BEZIER);
  });
});

describe("roomDecisionAndMotion: extended edge-case matrix", () => {
  it.each([
    ["req-a", "req-b", false],
    ["req-a", "req-a", true],
    ["  req-a  ", "req-a", true],
    ["req-a\n", "req-a", true],
    ["req-a\t", "req-a", true],
    ["req-a\u202e", "req-a", true],
    ["req-a\u0000", "req-a", true],
    ["req-a\u2066", "req-a", true],
    ["__proto__", "req-a", false],
    ["constructor", "req-a", false],
  ])("lock isolation check for (%j, %j) -> locked=%s", (held, probe, expectedLocked) => {
    const acquired = acquireDecisionLock(createDecisionLockSet(), held);
    expect(isDecisionLocked(acquired.next, probe)).toBe(expectedLocked);
  });

  it.each([
    ["", "req-1"],
    ["   ", "req-2"],
    ["\u202e", "req-3"],
    ["__proto__", "req-4"],
    ["prototype", "req-5"],
    ["constructor", "req-6"],
    ["toString", "req-7"],
    ["valueOf", "req-8"],
    ["hasOwnProperty", "req-9"],
    ["isPrototypeOf", "req-10"],
  ])("createDecisionLockSet drops unsafe entry %j while preserving valid entry %j", (unsafe, valid) => {
    const set = createDecisionLockSet([unsafe, valid]);
    expect(set.size).toBe(1);
    expect(isDecisionLocked(set, valid)).toBe(true);
  });

  it.each([
    ["approve", "syncing", "正在为 Alpha 同步加密房间状态"],
    ["deny", "denied", "已拒绝 Alpha 加入"],
    ["expire", "expired", "Alpha 的加入申请已过期"],
  ] as const)("pending -> %s yields %s and exact Chinese announcement", (event, status, announcement) => {
    const res = transitionDecisionState("pending", event, "Alpha");
    expect(res.status).toBe(status);
    expect(res.announcement).toBe(announcement);
  });

  it.each([
    ["Claude Code", "claude", 150],
    ["Claude Code", "CLAUDE", 150],
    ["Claude Code", "Code", 120],
    ["Claude Code", "laud", 80],
    ["Claude Code", "Claude Code", 200],
    ["Claude Code", "  claude code  ", 200],
    ["Codex", "codex", 200],
    ["Codex", "de", 80],
    ["Codex", "xyz", -1],
    ["全体", "全", 150],
    ["全体", "全体", 200],
    ["全体", "体", 80],
    ["", "a", -1],
    ["Gemini CLI", "gemini", 150],
    ["Gemini CLI", "CLI", 120],
  ])("scoreMentionMatch(%j, %j) === %d", (name, query, expected) => {
    expect(scoreMentionMatch({ name, actor: "local" }, query)).toBe(expected);
  });

  it.each([
    ["进度", "progress"],
    ["status", "progress"],
    ["清单", "checklist"],
    ["checklist", "checklist"],
    ["搜索", "search"],
    ["find", "search"],
    ["邀请", "invite"],
    ["invite", "invite"],
    ["锁定", "lock"],
    ["lock", "lock"],
    ["一次性邀请链接", "invite"],
    ["本机查找", "search"],
    ["待验收", "checklist"],
    ["叫所有", "progress"],
    ["立即锁", "lock"],
  ])("rankSlashCommands(%j) ranks %j first", (query, expectedId) => {
    expect(rankSlashCommands(SAMPLE_COMMANDS, query)[0]?.id).toBe(expectedId);
  });

  it.each([
    ["idle", "working"],
    ["idle", "blocked"],
    ["needs_review", "working"],
    ["needs_review", "blocked"],
  ] as const)("ranks available assistant (%s) ahead of busy assistant (%s)", (freeState, busyState) => {
    const items: MentionRankCandidate[] = [
      { id: "busy", name: "Helper A", actor: "local" },
      { id: "free", name: "Helper B", actor: "local" },
    ];
    const workStates = new Map<string, string | undefined>([
      ["busy", busyState],
      ["free", freeState],
    ]);
    const ranked = rankMentionCandidates(items, "helper", workStates);
    expect(ranked.map((x) => x.id)).toEqual(["free", "busy"]);
  });

  it.each([
    { ready: true, connecting: false, hasNewUnverifiedMember: false, offline: false, memberCount: 0, state: "verified", short: "已核对" },
    { ready: true, connecting: false, hasNewUnverifiedMember: false, offline: false, memberCount: 1, state: "verified", short: "已核对" },
    { ready: true, connecting: false, hasNewUnverifiedMember: false, offline: false, memberCount: 5, state: "verified", short: "已核对" },
    { ready: true, connecting: false, hasNewUnverifiedMember: true, offline: false, memberCount: 2, state: "member_unverified", short: "待核对" },
    { ready: true, connecting: false, hasNewUnverifiedMember: true, offline: false, memberCount: 0, state: "member_unverified", short: "待核对" },
    { ready: true, connecting: true, hasNewUnverifiedMember: false, offline: false, memberCount: 3, state: "connecting", short: "连接中" },
    { ready: false, connecting: true, hasNewUnverifiedMember: true, offline: false, memberCount: 3, state: "connecting", short: "连接中" },
    { ready: false, connecting: false, hasNewUnverifiedMember: true, offline: false, memberCount: 3, state: "locked", short: "未解锁" },
    { ready: false, connecting: false, hasNewUnverifiedMember: false, offline: false, memberCount: 0, state: "locked", short: "未解锁" },
    { ready: true, connecting: true, hasNewUnverifiedMember: true, offline: true, memberCount: 4, state: "offline_locked", short: "已上锁" },
    { ready: false, connecting: true, hasNewUnverifiedMember: false, offline: true, memberCount: 4, state: "offline_locked", short: "已上锁" },
    { ready: false, connecting: false, hasNewUnverifiedMember: false, offline: true, memberCount: 4, state: "offline_locked", short: "已上锁" },
  ] as const)("describeRoomLockPlainly truth-table %#", (tc) => {
    const out = describeRoomLockPlainly(tc);
    expect(out.state).toBe(tc.state);
    expect(out.shortLabel).toBe(tc.short);
    if (tc.memberCount > 0 && (tc.state === "verified" || tc.state === "member_unverified")) {
      expect(out.detailLine).toContain(`共 ${tc.memberCount} 位成员`);
    }
    expect(hasEngineeringJargon(out.ariaLabel)).toBe(false);
  });

  it.each([
    ["hello world", "hello", 1, true],
    ["hello world", "world", 1, true],
    ["aaaaaa", "aa", 3, true],
    ["中文 搜索 关键词", "搜索", 1, true],
    ["中文 搜索 关键词", "不存在", 0, false],
    ["abc.def", ".", 1, true],
    ["a*b*c", "*", 2, true],
    ["path\\to\\file", "\\", 2, true],
    ["price $9.99", "$9.99", 1, true],
    ["^start$", "^start$", 1, true],
    ["UPPER lower", "upper", 1, true],
    ["emoji 🔒 lock 🔒", "🔒", 2, true],
  ])("sliceSearchHighlight(%j, %j) finds %d matches (hasMatch=%s)", (text, query, expectedCount, hasMatch) => {
    const res = sliceSearchHighlight(text, query);
    expect(res.matchCount).toBe(expectedCount);
    expect(res.segments.some((s) => s.match)).toBe(hasMatch);
    expect(res.segments.map((s) => s.text).join("")).toBe(text);
  });

  it.each([
    [0, 1, 1, "找到 1 条结果 · 第 1 条"],
    [-1, 1, 1, "找到 1 条结果"],
    [2, 3, 3, "找到 3 条结果 · 第 3 条"],
    [3, 3, 3, "找到 3 条结果"],
    [1, 10, 4, "找到 10 条结果，已显示最近 4 条 · 第 2 条"],
    [4, 10, 4, "找到 10 条结果，已显示最近 4 条"],
    [0, 0, 0, "没有找到匹配消息"],
    [0, Number.NaN, 3, "没有找到匹配消息"],
    [0, 5, Number.NaN, "找到 5 条结果，已显示最近 0 条"],
    [0, -3, 2, "没有找到匹配消息"],
  ])("formatSearchPositionLabel(%s, %s, %s) -> %j", (active, total, displayed, expected) => {
    expect(formatSearchPositionLabel(active, total, displayed)).toBe(expected);
  });

  it.each([
    [[0, 0, 1, 1] as const, true],
    [[0.25, 0.1, 0.25, 1] as const, true],
    [[0.42, 0, 0.58, 1] as const, true],
    [[0.33, 1, 0.68, 1] as const, true],
    [[0.22, 0.9, 0.24, 1] as const, true],
    [[0.34, 1.56, 0.64, 1] as const, true],
    [[1.01, 0, 0.5, 1] as const, false],
    [[-0.01, 0, 0.5, 1] as const, false],
    [[0.2, 0, 1.01, 1] as const, false],
    [[0.2, 0, -0.01, 1] as const, false],
    [[0.2, Number.POSITIVE_INFINITY, 0.5, 1] as const, false],
    [[0.2, Number.NEGATIVE_INFINITY, 0.5, 1] as const, false],
  ])("isValidCubicBezier(%j) === %s", (curve, valid) => {
    expect(isValidCubicBezier(curve)).toBe(valid);
  });

  it.each([
    [{ stiffness: 420, damping: 34, mass: 0.8 }, true],
    [{ stiffness: 300, damping: 30, mass: 1 }, true],
    [{ stiffness: 340, damping: 36, mass: 1 }, true],
    [{ stiffness: 250, damping: 32, mass: 1 }, true],
    [{ stiffness: 400, damping: 40, mass: 1 }, true],
    [{ stiffness: 400, damping: 10, mass: 1 }, false],
    [{ stiffness: 200, damping: 80, mass: 1 }, false],
    [{ stiffness: -100, damping: 20, mass: 1 }, false],
    [{ stiffness: 100, damping: 0, mass: 1 }, false],
    [{ stiffness: 100, damping: 20, mass: 0 }, false],
  ])("isRestrainedSpring(%j) === %s", (spring, expected) => {
    expect(isRestrainedSpring(spring)).toBe(expected);
  });

  it.each([
    [1, 1, 1, 0],
    [0, 1, 5, 1],
    [0, -1, 5, 4],
    [4, 1, 5, 0],
    [2, 2, 5, 4],
    [2, -2, 5, 0],
    [2, 5, 5, 2],
    [2, -5, 5, 2],
    [0, 0, 5, 0],
    [3, 0, 5, 3],
  ])("resolveMenuActiveIndex wrap-around (%d, %d, %d) -> %d", (curr, delta, count, expected) => {
    expect(resolveMenuActiveIndex(curr, delta, count)).toBe(expected);
  });

  it.each([
    ["Enter", false, false, undefined, true],
    ["Tab", false, false, undefined, true],
    ["Space", false, false, undefined, false],
    ["ArrowDown", false, false, undefined, false],
    ["Escape", false, false, undefined, false],
    ["Enter", true, false, undefined, false],
    ["Enter", false, true, undefined, false],
    ["Enter", false, false, 229, false],
    ["Tab", true, false, undefined, false],
    ["Tab", false, false, 229, false],
  ])("isSafeImeConfirmKey(key=%s, comp=%s, native=%s, code=%s) -> %s", (key, isComposing, nativeComp, keyCode, expected) => {
    expect(isSafeImeConfirmKey({ key, isComposing, nativeEvent: { isComposing: nativeComp }, keyCode })).toBe(expected);
  });

  it.each([
    [50, 100, 50],
    [150, 100, 100],
    [-20, 100, 0],
    [200, -5, 200],
    [200, Number.NaN, 200],
    [600, 450, 450],
  ])("clampDurationMs(%s, max=%s) -> %s", (ms, max, expected) => {
    expect(clampDurationMs(ms, max)).toBe(expected);
  });
});
