import { describe, expect, it } from "vitest";
import {
  SHORTCUT_SCENE_ORDER,
  SHORTCUT_SCENE_TITLES,
  canTransitionSetupStep,
  canonicalizeShortcutKey,
  dedupeShortcutBindings,
  groupAndFilterShortcuts,
  hasPlainCopyJargon,
  nextAllowedDrillStep,
  normalizeModifierKeys,
  normalizeScopes,
  normalizeShortcutPlatform,
  resolveSetupWizardState,
  sanitizePassedTimestamp,
  summarizePermissionReceipt,
  validateRecoveryDrill,
  type ShortcutBinding,
} from "./agentSetupAndShortcuts";

const SAMPLE_BINDINGS: readonly ShortcutBinding[] = [
  { id: "nav-home", scene: "navigate", keys: "G 然后 H", description: "回到房间首页", keywords: ["home", "首页"] },
  { id: "nav-approvals", scene: "navigate", keys: "G 然后 P", description: "去看待审批", keywords: ["approval"] },
  { id: "nav-help", scene: "navigate", keys: "?", description: "查看快捷键" },
  { id: "room-next", scene: "rooms", keys: "Alt + ↓", description: "去下一个房间" },
  { id: "room-prev", scene: "rooms", keys: "Alt + ↑", description: "去上一个房间" },
  { id: "chat-search", scene: "chat", keys: "⌘ / Ctrl + K", description: "搜索房间或找操作", keywords: ["cmdk", "palette"] },
  { id: "chat-detail", scene: "chat", keys: "⌘ / Ctrl + .", description: "打开或收起房间详情" },
  { id: "chat-send", scene: "chat", keys: "Enter", description: "发送消息", allowWhenTyping: true },
  { id: "chat-newline", scene: "chat", keys: "Shift + Enter", description: "换一行", allowWhenTyping: true },
  { id: "chat-esc", scene: "chat", keys: "Escape", description: "关掉当前弹窗", allowWhenTyping: true },
  { id: "assist-search", scene: "assistants", keys: "/", description: "在助手页搜索" },
  { id: "approve-yes", scene: "approvals", keys: "A", description: "同意当前选中的申请" },
  { id: "focus-pane", scene: "focus", keys: "F6 / Shift + F6", description: "在左栏、页面中间和右栏之间移动" },
];

describe("normalizeShortcutPlatform", () => {
  it.each([
    ["MacIntel", "mac"],
    ["macOS 15", "mac"],
    ["Darwin arm64", "mac"],
    ["iPhone", "mac"],
    ["iPadOS", "mac"],
    ["Win32", "windows"],
    ["Windows NT 10.0", "windows"],
    ["win64", "windows"],
    ["Linux x86_64", "linux"],
    ["", "linux"],
    [null, "linux"],
    [undefined, "linux"],
  ])("maps %j to %s", (hint, expected) => {
    expect(normalizeShortcutPlatform(hint)).toBe(expected);
  });
});

describe("normalizeModifierKeys", () => {
  it("converts dual modifiers to macOS glyphs", () => {
    expect(normalizeModifierKeys("⌘ / Ctrl + K", "mac")).toBe("⌘ + K");
    expect(normalizeModifierKeys("Command + Alt + Enter", "mac")).toBe("⌘ + ⌥ + ↵");
    expect(normalizeModifierKeys("Control + Shift + Escape", "mac")).toBe("⌃ + ⇧ + Esc");
    expect(normalizeModifierKeys("Option + ↓", "mac")).toBe("⌥ + ↓");
  });

  it("converts modifiers to Windows and Linux labels", () => {
    expect(normalizeModifierKeys("⌘ / Ctrl + K", "windows")).toBe("Ctrl + K");
    expect(normalizeModifierKeys("⌘ + ⌥ + K", "linux")).toBe("Ctrl + Alt + K");
    expect(normalizeModifierKeys("Command + Option + Escape", "windows")).toBe("Ctrl + Alt + Esc");
    expect(normalizeModifierKeys("Control + K", "linux")).toBe("Ctrl + K");
  });

  it("keeps dual labels readable in both mode while normalizing verbose names", () => {
    expect(normalizeModifierKeys("⌘ / Ctrl + K", "both")).toBe("⌘ / Ctrl + K");
    expect(normalizeModifierKeys("Command + Option + Escape", "both")).toBe("⌘ + Alt + Esc");
  });

  it("collapses extra whitespace and handles empty strings", () => {
    expect(normalizeModifierKeys("  ⌘   /  Ctrl  +  K  ", "mac")).toBe("⌘ + K");
    expect(normalizeModifierKeys("   ", "both")).toBe("");
  });
});

describe("canonicalizeShortcutKey", () => {
  it("normalizes macOS and Windows/Linux equivalents to the same canonical key", () => {
    expect(canonicalizeShortcutKey("⌘ + K")).toBe("mod + k");
    expect(canonicalizeShortcutKey("Ctrl + K")).toBe("mod + k");
    expect(canonicalizeShortcutKey("⌘ / Ctrl + K")).toBe("mod + k");
    expect(canonicalizeShortcutKey("Command + K")).toBe("mod + k");
  });

  it("normalizes Option/Alt, Shift, Enter/Return, and Escape/Esc", () => {
    expect(canonicalizeShortcutKey("⌥ + ↓")).toBe("alt + ↓");
    expect(canonicalizeShortcutKey("Option + ↓")).toBe("alt + ↓");
    expect(canonicalizeShortcutKey("⇧ + ↵")).toBe("shift + enter");
    expect(canonicalizeShortcutKey("Shift + Return")).toBe("shift + enter");
    expect(canonicalizeShortcutKey("Escape")).toBe("esc");
    expect(canonicalizeShortcutKey("ESC")).toBe("esc");
  });

  it("applies NFKC normalization for fullwidth input", () => {
    expect(canonicalizeShortcutKey("Ｃｔｒｌ　＋　Ｋ")).toBe("mod + k");
  });
});

describe("dedupeShortcutBindings", () => {
  it("deduplicates duplicate ids and reports same-scene key conflicts", () => {
    const { items, conflicts } = dedupeShortcutBindings([
      { id: "a", scene: "chat", keys: "⌘ + K", description: "搜索" },
      { id: "a", scene: "chat", keys: "⌘ + K", description: "重复ID" },
      { id: "b", scene: "chat", keys: "Ctrl + K", description: "冲突项" },
      { id: "c", scene: "rooms", keys: "Ctrl + K", description: "跨场景允许" },
      { id: "", scene: "chat", keys: "X", description: "空ID忽略" },
      { id: "d", scene: "chat", keys: "   ", description: "空按键忽略" },
    ], "mac");

    expect(items.map((item) => item.id)).toEqual(["a", "c"]);
    expect(items[0]?.displayKeys).toBe("⌘ + K");
    expect(conflicts).toEqual([{ scene: "chat", canonicalKey: "mod + k", ids: ["a", "b"] }]);
  });

  it("tracks three-way conflicts under one conflict entry", () => {
    const { conflicts } = dedupeShortcutBindings([
      { id: "one", scene: "navigate", keys: "G 然后 H", description: "首页" },
      { id: "two", scene: "navigate", keys: "g 然后 h", description: "首页2" },
      { id: "three", scene: "navigate", keys: "G  然后  H", description: "首页3" },
    ]);
    expect(conflicts).toEqual([{ scene: "navigate", canonicalKey: "g 然后 h", ids: ["one", "two", "three"] }]);
  });
});

describe("groupAndFilterShortcuts", () => {
  it("preserves canonical scene order across all six groups", () => {
    const result = groupAndFilterShortcuts([...SAMPLE_BINDINGS].reverse(), "", "both");
    expect(result.groups.map((g) => g.id)).toEqual(SHORTCUT_SCENE_ORDER);
    expect(result.groups.map((g) => g.title)).toEqual(SHORTCUT_SCENE_ORDER.map((id) => SHORTCUT_SCENE_TITLES[id]));
    expect(result.totalMatched).toBe(SAMPLE_BINDINGS.length);
    expect(result.conflicts).toEqual([]);
  });

  it("filters by plain Chinese description, scene title, keyword, or keycap", () => {
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "发送消息").totalMatched).toBe(1);
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "处理审批").groups.map((g) => g.id)).toEqual(["approvals"]);
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "palette").groups[0]?.items[0]?.id).toBe("chat-search");
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "⌘+K", "mac").totalMatched).toBe(1);
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "ctrl+k", "windows").totalMatched).toBe(1);
  });

  it("handles fullwidth queries and whitespace-insensitive matching", () => {
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "Ｃｔｒｌ＋Ｋ").totalMatched).toBe(1);
    expect(groupAndFilterShortcuts(SAMPLE_BINDINGS, "  待 审 批  ").groups[0]?.items[0]?.id).toBe("nav-approvals");
  });

  it("returns zero matches for unknown queries", () => {
    const result = groupAndFilterShortcuts(SAMPLE_BINDINGS, "完全不存在的指令");
    expect(result.groups).toEqual([]);
    expect(result.totalMatched).toBe(0);
  });

  it("formats displayKeys for the chosen platform while keeping esc clean", () => {
    const mac = groupAndFilterShortcuts(SAMPLE_BINDINGS, "弹窗", "mac");
    expect(mac.groups[0]?.items[0]?.displayKeys).toBe("Esc");
    const win = groupAndFilterShortcuts(SAMPLE_BINDINGS, "下一个", "windows");
    expect(win.groups[0]?.items[0]?.displayKeys).toBe("Alt + ↓");
  });
});

describe("hasPlainCopyJargon", () => {
  it.each([
    ["XMTP group ready", true],
    ["MCP endpoint", true],
    ["Webhook URL", true],
    ["Access token", true],
    ["API error", true],
    ["WebSocket disconnected", true],
    ["vault locked", true],
    ["payload size", true],
    ["在你的电脑上运行，只有房间里的人能看到", false],
    ["复制一段话发给你的助手，它就会自己连进来", false],
  ])("detects jargon in %j -> %s", (text, expected) => {
    expect(hasPlainCopyJargon(text)).toBe(expected);
  });
});

describe("resolveSetupWizardState", () => {
  const base = {
    hasTargetRoom: true,
    channelReady: true,
    commandCopiedOrScanned: false,
    pairingExpired: false,
    echoReceived: false,
  };

  it("starts disconnected when no target room is selected", () => {
    const state = resolveSetupWizardState({ ...base, hasTargetRoom: false });
    expect(state.step).toBe("disconnected");
    expect(state.stepIndex).toBe(0);
    expect(state.canCopy).toBe(false);
    expect(state.progressPercent).toBe(0);
    expect(state.badgeLabel).toBe("未连接");
  });

  it("stays disconnected while channel is preparing", () => {
    const state = resolveSetupWizardState({ ...base, channelReady: false });
    expect(state.step).toBe("disconnected");
    expect(state.badgeLabel).toBe("准备中");
    expect(state.canCopy).toBe(false);
  });

  it("moves to copy_or_scan once ready", () => {
    const state = resolveSetupWizardState(base);
    expect(state.step).toBe("copy_or_scan");
    expect(state.stepIndex).toBe(1);
    expect(state.canCopy).toBe(true);
    expect(state.progressPercent).toBe(33);
    expect(state.needsRefreshCode).toBe(false);
  });

  it("uses cloud copy when isCloudClient is true", () => {
    const state = resolveSetupWizardState({ ...base, isCloudClient: true });
    expect(state.headline).toContain("云端");
    expect(state.canCopy).toBe(true);
  });

  it("flags expired pairing code for local clients and disables copy", () => {
    const state = resolveSetupWizardState({ ...base, pairingExpired: true, isCloudClient: false });
    expect(state.step).toBe("copy_or_scan");
    expect(state.tone).toBe("amber");
    expect(state.badgeLabel).toBe("待授权");
    expect(state.canCopy).toBe(false);
    expect(state.needsRefreshCode).toBe(true);
  });

  it("ignores local pairingExpired flag for cloud clients", () => {
    const state = resolveSetupWizardState({ ...base, pairingExpired: true, isCloudClient: true });
    expect(state.canCopy).toBe(true);
    expect(state.needsRefreshCode).toBe(false);
  });

  it("enters awaiting_echo after copying or scanning", () => {
    const local = resolveSetupWizardState({ ...base, commandCopiedOrScanned: true });
    expect(local.step).toBe("awaiting_echo");
    expect(local.stepIndex).toBe(2);
    expect(local.tone).toBe("amber");
    expect(local.progressPercent).toBe(66);

    const cloud = resolveSetupWizardState({ ...base, commandCopiedOrScanned: true, isCloudClient: true });
    expect(cloud.nextAction).toContain("云端助手");
  });

  it("becomes ready with jade badge when echo arrives and neutral when paused", () => {
    const active = resolveSetupWizardState({ ...base, echoReceived: true });
    expect(active.step).toBe("ready");
    expect(active.tone).toBe("jade");
    expect(active.badgeLabel).toBe("运行中");
    expect(active.progressPercent).toBe(100);

    const paused = resolveSetupWizardState({ ...base, echoReceived: true, paused: true });
    expect(paused.step).toBe("ready");
    expect(paused.tone).toBe("neutral");
    expect(paused.badgeLabel).toBe("已暂停");
    expect(paused.progressPercent).toBe(100);
  });

  it("keeps all setup wizard copy free of raw engineering jargon", () => {
    const scenarios = [
      { ...base, hasTargetRoom: false },
      { ...base, channelReady: false },
      base,
      { ...base, isCloudClient: true },
      { ...base, pairingExpired: true },
      { ...base, commandCopiedOrScanned: true },
      { ...base, commandCopiedOrScanned: true, isCloudClient: true },
      { ...base, echoReceived: true },
      { ...base, echoReceived: true, paused: true },
    ];
    for (const s of scenarios) {
      const view = resolveSetupWizardState(s);
      expect(hasPlainCopyJargon(view.badgeLabel)).toBe(false);
      expect(hasPlainCopyJargon(view.headline)).toBe(false);
      expect(hasPlainCopyJargon(view.nextAction)).toBe(false);
    }
  });
});

describe("canTransitionSetupStep", () => {
  it("allows identity transitions and valid forward/reset transitions", () => {
    expect(canTransitionSetupStep("disconnected", "disconnected")).toBe(true);
    expect(canTransitionSetupStep("disconnected", "copy_or_scan")).toBe(true);
    expect(canTransitionSetupStep("copy_or_scan", "awaiting_echo")).toBe(true);
    expect(canTransitionSetupStep("copy_or_scan", "ready")).toBe(true);
    expect(canTransitionSetupStep("awaiting_echo", "ready")).toBe(true);
    expect(canTransitionSetupStep("ready", "disconnected")).toBe(true);
  });

  it("blocks skipping straight from disconnected to awaiting_echo or ready", () => {
    expect(canTransitionSetupStep("disconnected", "awaiting_echo")).toBe(false);
    expect(canTransitionSetupStep("disconnected", "ready")).toBe(false);
  });
});

describe("normalizeScopes and summarizePermissionReceipt", () => {
  it("deduplicates, lowercases, trims, drops unknown scopes, and sorts canonically", () => {
    expect(normalizeScopes(["  WRITE ", "read", "unknown", "WRITE", "approvals", "tasks"])).toEqual([
      "read",
      "write",
      "tasks",
      "approvals",
    ]);
    expect(normalizeScopes([])).toEqual([]);
  });

  it("grades empty scope list as minimal with clear plain-language note", () => {
    const summary = summarizePermissionReceipt([]);
    expect(summary.grade).toBe("minimal");
    expect(summary.badgeLabel).toBe("无操作权限");
    expect(summary.tone).toBe("jade");
    expect(summary.leastPrivilege).toBe(true);
    expect(summary.bullets[0]).toContain("什么也做不了");
  });

  it("grades read-only scope as minimal and leastPrivilege", () => {
    const summary = summarizePermissionReceipt(["read"]);
    expect(summary.grade).toBe("minimal");
    expect(summary.badgeLabel).toBe("仅查看");
    expect(summary.canRead).toBe(true);
    expect(summary.canSpeak).toBe(false);
    expect(summary.leastPrivilege).toBe(true);
    expect(summary.warning).toBeNull();
  });

  it("grades write or tasks as standard amber permission", () => {
    const write = summarizePermissionReceipt(["read", "write"]);
    expect(write.grade).toBe("standard");
    expect(write.tone).toBe("amber");
    expect(write.canSpeak).toBe(true);
    expect(write.leastPrivilege).toBe(true);

    const tasks = summarizePermissionReceipt(["tasks"]);
    expect(tasks.grade).toBe("standard");
    expect(tasks.canManageTasks).toBe(true);
  });

  it("grades approvals as elevated danger permission and breaks leastPrivilege", () => {
    const summary = summarizePermissionReceipt(["read", "approvals"]);
    expect(summary.grade).toBe("elevated");
    expect(summary.tone).toBe("danger");
    expect(summary.badgeLabel).toBe("含审批权限");
    expect(summary.canApproveOthers).toBe(true);
    expect(summary.leastPrivilege).toBe(false);
    expect(summary.warning).toContain("审批权限");
  });

  it("warns when cloud client asks to read an encrypted room", () => {
    const summary = summarizePermissionReceipt(["read"], { encryptedRoom: true, cloudClient: true });
    expect(summary.leastPrivilege).toBe(false);
    expect(summary.warning).toContain("云端助手看不到加密正文");
  });

  it("keeps all permission receipt copy free of raw engineering jargon", () => {
    const cases = [
      summarizePermissionReceipt([]),
      summarizePermissionReceipt(["read"]),
      summarizePermissionReceipt(["read", "write", "tasks"]),
      summarizePermissionReceipt(["read", "approvals"]),
      summarizePermissionReceipt(["read"], { encryptedRoom: true, cloudClient: true }),
    ];
    for (const c of cases) {
      expect(hasPlainCopyJargon(c.badgeLabel)).toBe(false);
      if (c.warning) expect(hasPlainCopyJargon(c.warning)).toBe(false);
      for (const bullet of c.bullets) expect(hasPlainCopyJargon(bullet)).toBe(false);
    }
  });
});

describe("sanitizePassedTimestamp", () => {
  const now = Date.parse("2026-12-20T12:00:00.000Z");

  it("accepts past timestamps and small forward clock skew", () => {
    expect(sanitizePassedTimestamp(now - 60_000, now)).toBe(now - 60_000);
    expect(sanitizePassedTimestamp(now + 30_000.9, now)).toBe(now + 30_000);
  });

  it("rejects null, undefined, zero, negative, NaN, Infinity, and far-future timestamps", () => {
    expect(sanitizePassedTimestamp(null, now)).toBeNull();
    expect(sanitizePassedTimestamp(undefined, now)).toBeNull();
    expect(sanitizePassedTimestamp(0, now)).toBeNull();
    expect(sanitizePassedTimestamp(-100, now)).toBeNull();
    expect(sanitizePassedTimestamp(Number.NaN, now)).toBeNull();
    expect(sanitizePassedTimestamp(Number.POSITIVE_INFINITY, now)).toBeNull();
    expect(sanitizePassedTimestamp(now + 10 * 60_000, now)).toBeNull();
    expect(sanitizePassedTimestamp(now - 1000, Number.NaN)).toBeNull();
  });

  it("falls back to default skew when maxSkewMs is negative or NaN", () => {
    expect(sanitizePassedTimestamp(now + 60_000, now, -1)).toBe(now + 60_000);
    expect(sanitizePassedTimestamp(now + 10 * 60_000, now, Number.NaN)).toBeNull();
  });
});

describe("validateRecoveryDrill and nextAllowedDrillStep", () => {
  const now = Date.parse("2026-12-20T12:00:00.000Z");

  it("tracks sequential progress from saved -> tried -> family -> done", () => {
    const s0 = validateRecoveryDrill({ saved: false, tried: false, family: false, nowMs: now });
    expect(s0.valid).toBe(true);
    expect(s0.passed).toBe(false);
    expect(s0.completedSteps).toBe(0);
    expect(s0.nextStep).toBe("saved");

    const s1 = validateRecoveryDrill({ saved: true, tried: false, family: false, nowMs: now });
    expect(s1.completedSteps).toBe(1);
    expect(s1.nextStep).toBe("tried");

    const s2 = validateRecoveryDrill({ saved: true, tried: true, family: false, nowMs: now });
    expect(s2.completedSteps).toBe(2);
    expect(s2.nextStep).toBe("family");

    const s3 = validateRecoveryDrill({ saved: true, tried: true, family: true, passedAtMs: now - 1000, nowMs: now });
    expect(s3.valid).toBe(true);
    expect(s3.passed).toBe(true);
    expect(s3.completedSteps).toBe(3);
    expect(s3.nextStep).toBe("done");
    expect(s3.sanitizedPassedAtMs).toBe(now - 1000);
  });

  it("blocks false-pass attempts that skip step 1 or step 2", () => {
    const skip1 = validateRecoveryDrill({ saved: false, tried: true, family: true, passedAtMs: now, nowMs: now });
    expect(skip1.valid).toBe(false);
    expect(skip1.passed).toBe(false);
    expect(skip1.effectiveTried).toBe(false);
    expect(skip1.effectiveFamily).toBe(false);
    expect(skip1.blockedReason).toContain("第 ① 步");

    const skip2 = validateRecoveryDrill({ saved: true, tried: false, family: true, passedAtMs: now, nowMs: now });
    expect(skip2.valid).toBe(false);
    expect(skip2.passed).toBe(false);
    expect(skip2.effectiveFamily).toBe(false);
    expect(skip2.blockedReason).toContain("第 ② 步");
  });

  it("refuses to mark drill passed when timestamp is missing or in the far future", () => {
    const noTs = validateRecoveryDrill({ saved: true, tried: true, family: true, passedAtMs: null, nowMs: now });
    expect(noTs.valid).toBe(true);
    expect(noTs.effectiveFamily).toBe(true);
    expect(noTs.passed).toBe(false);

    const future = validateRecoveryDrill({ saved: true, tried: true, family: true, passedAtMs: now + 3_600_000, nowMs: now });
    expect(future.passed).toBe(false);
    expect(future.sanitizedPassedAtMs).toBeNull();
  });

  it("computes nextAllowedDrillStep cleanly", () => {
    expect(nextAllowedDrillStep({ saved: false, tried: false, family: false })).toBe("saved");
    expect(nextAllowedDrillStep({ saved: true, tried: false, family: false })).toBe("tried");
    expect(nextAllowedDrillStep({ saved: true, tried: true, family: false })).toBe("family");
    expect(nextAllowedDrillStep({ saved: true, tried: true, family: true })).toBe("done");
  });

  it("rejects sub-millisecond fractional timestamps that would floor to zero", () => {
    expect(sanitizePassedTimestamp(Number.MIN_VALUE, now)).toBeNull();
    expect(sanitizePassedTimestamp(0.999, now)).toBeNull();
    expect(sanitizePassedTimestamp(1.0, now)).toBe(1);
  });

  it("handles exact clock skew boundary inclusively and one ms over exclusively", () => {
    expect(sanitizePassedTimestamp(now + 300_000, now, 300_000)).toBe(now + 300_000);
    expect(sanitizePassedTimestamp(now + 300_001, now, 300_000)).toBeNull();
    expect(sanitizePassedTimestamp(now, now, 0)).toBe(now);
    expect(sanitizePassedTimestamp(now + 1, now, 0)).toBeNull();
  });
});

describe("Wave 204C edge matrices", () => {
  it.each([
    ["disconnected", "disconnected", true],
    ["disconnected", "copy_or_scan", true],
    ["disconnected", "awaiting_echo", false],
    ["disconnected", "ready", false],
    ["copy_or_scan", "disconnected", true],
    ["copy_or_scan", "copy_or_scan", true],
    ["copy_or_scan", "awaiting_echo", true],
    ["copy_or_scan", "ready", true],
    ["awaiting_echo", "disconnected", true],
    ["awaiting_echo", "copy_or_scan", true],
    ["awaiting_echo", "awaiting_echo", true],
    ["awaiting_echo", "ready", true],
    ["ready", "disconnected", true],
    ["ready", "copy_or_scan", true],
    ["ready", "awaiting_echo", false],
    ["ready", "ready", true],
  ] as const)("transition %s -> %s is %s", (from, to, expected) => {
    expect(canTransitionSetupStep(from, to)).toBe(expected);
  });

  it("summarizes full four-scope permission bundle with clear bullets in canonical order", () => {
    const res = summarizePermissionReceipt(["approvals", "tasks", "write", "read"]);
    expect(res.scopes).toEqual(["read", "write", "tasks", "approvals"]);
    expect(res.bullets).toHaveLength(4);
    expect(res.grade).toBe("elevated");
    expect(res.canRead).toBe(true);
    expect(res.canSpeak).toBe(true);
    expect(res.canManageTasks).toBe(true);
    expect(res.canApproveOthers).toBe(true);
  });

  it("treats unknown scopes as empty permissions without throwing", () => {
    const res = summarizePermissionReceipt(["admin", "root", "shell", "   "]);
    expect(res.scopes).toEqual([]);
    expect(res.badgeLabel).toBe("无操作权限");
    expect(res.leastPrivilege).toBe(true);
  });

  it("keeps encrypted+cloud warning absent when room is not encrypted", () => {
    const res = summarizePermissionReceipt(["read"], { encryptedRoom: false, cloudClient: true });
    expect(res.warning).toBeNull();
    expect(res.leastPrivilege).toBe(true);
  });

  it("keeps encrypted+local room least-privilege when approvals is omitted", () => {
    const res = summarizePermissionReceipt(["read", "write"], { encryptedRoom: true, cloudClient: false });
    expect(res.warning).toBeNull();
    expect(res.leastPrivilege).toBe(true);
  });
});
