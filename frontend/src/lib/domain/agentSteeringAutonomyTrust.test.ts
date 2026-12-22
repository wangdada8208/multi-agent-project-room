import { describe, expect, it } from "vitest";
import {
  AUTONOMY_MATRIX_ROWS,
  buildEncryptionReassurance,
  buildKeyRotationHealingSteps,
  buildLivingBreadcrumbs,
  buildMidTaskSteeringDraft,
  classifyAutonomyDecision,
  deriveTrustLockState,
  evaluateRoutineAutonomy,
  formatElapsedPlain,
  isPlainLanguageSafe,
  LOCKED_BREADCRUMB_PLACEHOLDER,
  normalizeBreadcrumbState,
  redactTechnicalIdentifier,
  sanitizeSteeringLabel,
  shouldOfferMidTaskSteering,
  sortDecisionsByApprovalUrgency,
  steeringAriaLabel,
  stripControlAndBidiChars,
  summarizeAutonomyMatrix,
  truncateGraphemes,
  type AutonomyTier,
  type BreadcrumbWorkState,
  type TrustLockState,
} from "./agentSteeringAutonomyTrust";

describe("stripControlAndBidiChars", () => {
  it("returns empty string for null", () => {
    expect(stripControlAndBidiChars(null)).toBe("");
  });
  it("returns empty string for undefined", () => {
    expect(stripControlAndBidiChars(undefined)).toBe("");
  });
  it("returns empty string for numbers", () => {
    expect(stripControlAndBidiChars(42)).toBe("");
  });
  it("removes C0 control characters and collapses whitespace", () => {
    expect(stripControlAndBidiChars("a\u0000\u0007\n\tb")).toBe("a b");
  });
  it("removes C1 control characters", () => {
    expect(stripControlAndBidiChars("hello\u0085\u009fworld")).toBe("hello world");
  });
  it("removes zero-width characters", () => {
    expect(stripControlAndBidiChars("助\u200b\u200c手")).toBe("助 手");
  });
  it("removes bidi override characters", () => {
    expect(stripControlAndBidiChars("safe\u202e\u2066name")).toBe("safe name");
  });
  it("trims leading and trailing spaces", () => {
    expect(stripControlAndBidiChars("   Claude Code   ")).toBe("Claude Code");
  });
  it("preserves clean Chinese and emoji text", () => {
    expect(stripControlAndBidiChars("正在核对登录排版")).toBe("正在核对登录排版");
  });
});

describe("truncateGraphemes", () => {
  it("keeps short strings untouched", () => {
    expect(truncateGraphemes("短文案", 10)).toBe("短文案");
  });
  it("truncates long strings with ellipsis", () => {
    expect(truncateGraphemes("一二三四五六七八九十", 5)).toBe("一二三四…");
  });
  it("handles maxLen of 1 safely", () => {
    expect(truncateGraphemes("abcdef", 1)).toBe("…");
  });
  it("handles NaN maxLen using safe default", () => {
    expect(truncateGraphemes("你好", Number.NaN)).toBe("你好");
  });
  it("handles negative maxLen by clamping to 1", () => {
    expect(truncateGraphemes("abcdef", -3)).toBe("…");
  });
  it("handles exact boundary length without adding ellipsis", () => {
    expect(truncateGraphemes("abcde", 5)).toBe("abcde");
  });
});

describe("redactTechnicalIdentifier", () => {
  it("returns 未登记 for empty input", () => {
    expect(redactTechnicalIdentifier("")).toBe("未登记");
  });
  it("returns 未登记 for null", () => {
    expect(redactTechnicalIdentifier(null)).toBe("未登记");
  });
  it("redacts 0x-prefixed hex addresses", () => {
    expect(redactTechnicalIdentifier("0x1234567890abcdef1234567890abcdef12345678")).toBe("已核对");
  });
  it("redacts long bare hex fingerprints", () => {
    expect(redactTechnicalIdentifier("abcdef0123456789abcdef0123456789")).toBe("已核对");
  });
  it("preserves readable human names", () => {
    expect(redactTechnicalIdentifier("林晓的 MacBook")).toBe("林晓的 MacBook");
  });
  it("truncates overly long non-hex labels", () => {
    const out = redactTechnicalIdentifier("非常长非常长非常长非常长非常长非常长非常长的设备名称");
    expect(out.endsWith("…")).toBe(true);
    expect(Array.from(out).length).toBeLessThanOrEqual(24);
  });
});

describe("sanitizeSteeringLabel", () => {
  it("uses fallback when label is blank", () => {
    expect(sanitizeSteeringLabel("   ", "未命名助手")).toBe("未命名助手");
  });
  it("strips hex fingerprints embedded in a label", () => {
    expect(sanitizeSteeringLabel("助手 0x1234567890abcdef", "备用")).toBe("助手");
  });
  it("uses fallback when label only contains a hex fingerprint", () => {
    expect(sanitizeSteeringLabel("0x1234567890abcdef1234", "未命名助手")).toBe("未命名助手");
  });
  it("respects custom maxLen", () => {
    const out = sanitizeSteeringLabel("一二三四五六七八九十", "备用", 4);
    expect(Array.from(out).length).toBe(4);
  });
  it("handles non-string inputs cleanly", () => {
    expect(sanitizeSteeringLabel({ bad: true }, "助手")).toBe("助手");
  });
});

describe("isPlainLanguageSafe", () => {
  it("accepts warm plain Chinese reassurance copy", () => {
    expect(isPlainLanguageSafe("已加密核对 · 只有房内成员能看")).toBe(true);
  });
  it("rejects XMTP jargon", () => {
    expect(isPlainLanguageSafe("XMTP 群组已连接")).toBe(false);
  });
  it("rejects MCP jargon", () => {
    expect(isPlainLanguageSafe("调用 MCP 工具")).toBe(false);
  });
  it("rejects fingerprint jargon", () => {
    expect(isPlainLanguageSafe("请核对 fingerprint")).toBe(false);
  });
  it("rejects token jargon", () => {
    expect(isPlainLanguageSafe("刷新 token 失败")).toBe(false);
  });
  it("rejects raw 0x hex strings", () => {
    expect(isPlainLanguageSafe("地址 0xdeadbeef1234")).toBe(false);
  });
  it("rejects long hex hashes", () => {
    expect(isPlainLanguageSafe("digest abcdef0123456789abcdef01")).toBe(false);
  });
  it("rejects SHA-256 references", () => {
    expect(isPlainLanguageSafe("使用 SHA-256 校验")).toBe(false);
  });
  it("treats non-strings as safe", () => {
    expect(isPlainLanguageSafe(null)).toBe(true);
  });
});

describe("normalizeBreadcrumbState", () => {
  it("maps blocked to blocked", () => {
    expect(normalizeBreadcrumbState("blocked")).toBe("blocked");
  });
  it("maps needs_review to needs_review", () => {
    expect(normalizeBreadcrumbState("needs_review")).toBe("needs_review");
  });
  it("maps review alias to needs_review", () => {
    expect(normalizeBreadcrumbState("review")).toBe("needs_review");
  });
  it("maps working to working", () => {
    expect(normalizeBreadcrumbState("working")).toBe("working");
  });
  it("maps running alias to working", () => {
    expect(normalizeBreadcrumbState("running")).toBe("working");
  });
  it("maps in_progress alias to working", () => {
    expect(normalizeBreadcrumbState("in_progress")).toBe("working");
  });
  it("defaults unknown values to idle", () => {
    expect(normalizeBreadcrumbState("mystery")).toBe("idle");
  });
  it("defaults null to idle", () => {
    expect(normalizeBreadcrumbState(null)).toBe("idle");
  });
});

describe("formatElapsedPlain", () => {
  const now = Date.parse("2026-12-21T08:00:00.000Z");

  it("returns empty string for missing timestamp", () => {
    expect(formatElapsedPlain(null, now)).toBe("");
  });
  it("returns empty string for invalid string", () => {
    expect(formatElapsedPlain("not-a-date", now)).toBe("");
  });
  it("returns 刚刚 for sub-minute delta", () => {
    expect(formatElapsedPlain(now - 30_000, now)).toBe("刚刚");
  });
  it("clamps future timestamps to 刚刚 instead of negative", () => {
    expect(formatElapsedPlain(now + 600_000, now)).toBe("刚刚");
  });
  it("formats minutes", () => {
    expect(formatElapsedPlain(now - 7 * 60_000, now)).toBe("7 分钟前");
  });
  it("formats hours", () => {
    expect(formatElapsedPlain(now - 3 * 3_600_000, now)).toBe("3 小时前");
  });
  it("formats days", () => {
    expect(formatElapsedPlain(now - 2 * 86_400_000, now)).toBe("2 天前");
  });
  it("caps days at 99", () => {
    expect(formatElapsedPlain(now - 400 * 86_400_000, now)).toBe("99 天前");
  });
  it("accepts ISO strings", () => {
    expect(formatElapsedPlain("2026-12-21T07:55:00.000Z", now)).toBe("5 分钟前");
  });
  it("returns empty when nowMs is 0 or NaN", () => {
    expect(formatElapsedPlain(now - 10_000, Number.NaN)).toBe("");
  });
});

describe("shouldOfferMidTaskSteering", () => {
  it("offers steering for working", () => {
    expect(shouldOfferMidTaskSteering("working")).toBe(true);
  });
  it("offers steering for blocked", () => {
    expect(shouldOfferMidTaskSteering("blocked")).toBe(true);
  });
  it("offers steering for needs_review", () => {
    expect(shouldOfferMidTaskSteering("needs_review")).toBe(true);
  });
  it("does not offer mid-task steering for idle", () => {
    expect(shouldOfferMidTaskSteering("idle")).toBe(false);
  });
});

describe("buildLivingBreadcrumbs", () => {
  const now = Date.parse("2026-12-21T08:30:00.000Z");

  it("handles empty list gracefully", () => {
    const out = buildLivingBreadcrumbs([], { nowMs: now });
    expect(out.visible).toEqual([]);
    expect(out.totalCount).toBe(0);
    expect(out.hiddenCount).toBe(0);
    expect(out.headline).toBe("目前没有正在忙碌的助手");
  });

  it("orders blocked before needs_review before working before idle", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "s-idle", seatName: "D", workState: "idle", updatedAt: now },
      { seatId: "s-work", seatName: "C", workState: "working", updatedAt: now },
      { seatId: "s-rev", seatName: "B", workState: "needs_review", updatedAt: now },
      { seatId: "s-blk", seatName: "A", workState: "blocked", updatedAt: now },
    ], { maxVisible: 4, nowMs: now });
    expect(out.visible.map((item) => item.seatId)).toEqual(["s-blk", "s-rev", "s-work", "s-idle"]);
  });

  it("deduplicates by seatId keeping higher priority state", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "seat-1", seatName: "Claude", workState: "working", stepSummary: "读文件", updatedAt: now - 10_000 },
      { seatId: "seat-1", seatName: "Claude", workState: "blocked", stepSummary: "需要补充说明", updatedAt: now - 20_000 },
    ], { nowMs: now });
    expect(out.totalCount).toBe(1);
    expect(out.visible[0].workState).toBe("blocked");
    expect(out.visible[0].summary).toBe("需要补充说明");
  });

  it("deduplicates equal-priority rows keeping newest timestamp", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "seat-1", seatName: "Codex", workState: "working", stepSummary: "旧步骤", updatedAt: now - 60_000 },
      { seatId: "seat-1", seatName: "Codex", workState: "working", stepSummary: "新步骤", updatedAt: now - 5_000 },
    ], { nowMs: now });
    expect(out.totalCount).toBe(1);
    expect(out.visible[0].summary).toBe("新步骤");
  });

  it("ignores empty and prototype-polluting seatIds", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "", seatName: "坏", workState: "blocked" },
      { seatId: "__proto__", seatName: "坏", workState: "blocked" },
      { seatId: "constructor", seatName: "坏", workState: "blocked" },
      { seatId: "prototype", seatName: "坏", workState: "blocked" },
      { seatId: "ok-1", seatName: "Codex", workState: "working" },
    ], { nowMs: now });
    expect(out.totalCount).toBe(1);
    expect(out.visible[0].seatId).toBe("ok-1");
  });

  it("drops sensitive summaries and elapsed metadata when locked", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "seat-1", seatName: "Claude", workState: "working", stepSummary: "机密合同正文", updatedAt: now - 120_000 },
    ], { locked: true, nowMs: now });
    expect(out.locked).toBe(true);
    expect(out.visible[0].summary).toBe(LOCKED_BREADCRUMB_PLACEHOLDER);
    expect(out.visible[0].elapsedLabel).toBe("");
    expect(out.visible[0].updatedAtMs).toBe(0);
    expect(out.visible[0].canSteer).toBe(false);
    expect(out.visible[0].summary).not.toContain("机密合同正文");
  });

  it("folds items beyond maxVisible default of 2", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "A", workState: "working" },
      { seatId: "2", seatName: "B", workState: "working" },
      { seatId: "3", seatName: "C", workState: "working" },
      { seatId: "4", seatName: "D", workState: "working" },
    ], { nowMs: now });
    expect(out.visible).toHaveLength(2);
    expect(out.hiddenCount).toBe(2);
    expect(out.totalCount).toBe(4);
  });

  it("clamps maxVisible between 1 and 6", () => {
    const items = Array.from({ length: 9 }, (_, i) => ({ seatId: `s-${i}`, seatName: `助手${i}`, workState: "working" }));
    expect(buildLivingBreadcrumbs(items, { maxVisible: 0, nowMs: now }).visible).toHaveLength(1);
    expect(buildLivingBreadcrumbs(items, { maxVisible: 20, nowMs: now }).visible).toHaveLength(6);
  });

  it("produces blocked headline when any assistant is blocked", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "A", workState: "blocked" },
      { seatId: "2", seatName: "B", workState: "working" },
    ], { nowMs: now });
    expect(out.headline).toContain("卡住");
    expect(out.countsByState.blocked).toBe(1);
    expect(out.countsByState.working).toBe(1);
  });

  it("produces review headline when none blocked and some needs_review", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "A", workState: "needs_review" },
    ], { nowMs: now });
    expect(out.headline).toContain("验收");
  });

  it("produces working headline when only working", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "A", workState: "working" },
    ], { nowMs: now });
    expect(out.headline).toContain("正在推进");
  });

  it("produces idle headline when only idle assistants exist", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "A", workState: "idle" },
    ], { nowMs: now });
    expect(out.headline).toContain("待命中");
  });

  it("uses lexical seatId tie-breaker when priority and timestamp match", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "b", seatName: "B", workState: "working", updatedAt: now },
      { seatId: "a", seatName: "A", workState: "working", updatedAt: now },
    ], { nowMs: now });
    expect(out.visible.map((x) => x.seatId)).toEqual(["a", "b"]);
  });

  it("sanitizes control characters and hex strings in step summaries", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "Cl\u0000aude", workState: "working", stepSummary: "核对\u202e 0x1234567890abcdef 完成" },
    ], { nowMs: now });
    expect(out.visible[0].seatName).toBe("Cl aude");
    expect(isPlainLanguageSafe(out.visible[0].summary)).toBe(true);
  });

  it("builds complete accessible aria-label", () => {
    const out = buildLivingBreadcrumbs([
      { seatId: "1", seatName: "Claude", workState: "working", stepSummary: "整理登录改动", updatedAt: now - 120_000 },
    ], { nowMs: now });
    const label = steeringAriaLabel(out.visible[0]);
    expect(label).toContain("Claude 正在处理");
    expect(label).toContain("整理登录改动");
    expect(label).toContain("2 分钟前");
  });
});

describe("buildMidTaskSteeringDraft", () => {
  it("inserts clean @assistant prefix for empty draft", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Claude Code" })).toBe("@Claude Code ");
  });
  it("strips redundant leading @ characters from assistant name", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "@@Codex" })).toBe("@Codex ");
  });
  it("does not duplicate @assistant prefix if already present", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Codex", existingDraft: "@Codex 先检查手机端" }))
      .toBe("@Codex 先检查手机端");
  });
  it("prepends @assistant to existing draft without mention", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Codex", existingDraft: "顺便看看对比度" }))
      .toBe("@Codex 顺便看看对比度");
  });
  it("handles pause steering action", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Claude", action: "pause" }))
      .toBe("@Claude 先暂停一下，我想调整方向：");
  });
  it("handles continue steering action", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Claude", action: "continue" }))
      .toBe("@Claude 继续刚才那一步。");
  });
  it("handles retry steering action", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Claude", action: "retry" }))
      .toBe("@Claude 请重试这一步，刚才停在哪就从哪继续。");
  });
  it("handles review steering action", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Claude", action: "review" }))
      .toBe("@Claude 结果我看过了，补充一点意见：");
  });
  it("is idempotent when called twice with same action and hint", () => {
    const once = buildMidTaskSteeringDraft({ assistantName: "Codex", action: "continue" });
    const twice = buildMidTaskSteeringDraft({ assistantName: "Codex", action: "continue", existingDraft: once });
    expect(twice).toBe(once);
  });
  it("preserves existing body text when adding a pause instruction", () => {
    const out = buildMidTaskSteeringDraft({
      assistantName: "Codex",
      action: "pause",
      existingDraft: "先别改样式表",
    });
    expect(out).toBe("@Codex 先暂停一下，我想调整方向：\n先别改样式表");
  });
  it("matches @prefix case-insensitively to prevent duplicates", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Codex", existingDraft: "@codex 复查这一段" }))
      .toBe("@Codex 复查这一段");
  });
  it("escapes regex special characters in assistant name", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Bot (v2)+", existingDraft: "@Bot (v2)+ 你好" }))
      .toBe("@Bot (v2)+ 你好");
  });
  it("handles empty assistant name gracefully", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "", action: "continue", existingDraft: "保留我" }))
      .toContain("保留我");
  });
  it("prefers explicit sanitized hint over default action phrase", () => {
    expect(buildMidTaskSteeringDraft({ assistantName: "Claude", action: "pause", hint: "改用简洁文案" }))
      .toBe("@Claude 改用简洁文案");
  });
  it("strips control characters from hint and draft", () => {
    const out = buildMidTaskSteeringDraft({
      assistantName: "Claude",
      hint: "停\u0000下来",
      existingDraft: "旧\u202e草稿",
    });
    expect(out).not.toContain("\u0000");
    expect(out).not.toContain("\u202e");
  });
});

describe("classifyAutonomyDecision & 2x2 matrix", () => {
  it("classifies local_readonly + reversible + high confidence as auto_quiet", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: 0.9 });
    expect(out.tier).toBe("auto_quiet");
    expect(out.requiresHumanApproval).toBe(false);
    expect(out.requiresSoloConfirmation).toBe(false);
    expect(out.tone).toBe("ok");
  });

  it("classifies room_internal + reversible + high confidence as auto_notify", () => {
    const out = classifyAutonomyDecision({ impact: "room_internal", reversibility: "reversible", confidence: 0.85 });
    expect(out.tier).toBe("auto_notify");
    expect(out.requiresHumanApproval).toBe(false);
  });

  it("requires ask_first for external_shared even when reversible", () => {
    const out = classifyAutonomyDecision({ impact: "external_shared", reversibility: "reversible", confidence: 0.99 });
    expect(out.tier).toBe("ask_first");
    expect(out.requiresHumanApproval).toBe(true);
  });

  it("requires ask_first for hard_to_undo even when room_internal", () => {
    const out = classifyAutonomyDecision({ impact: "room_internal", reversibility: "hard_to_undo", confidence: 0.99 });
    expect(out.tier).toBe("ask_first");
    expect(out.requiresHumanApproval).toBe(true);
  });

  it("forces strict_confirm for irreversible actions", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "irreversible", confidence: 1 });
    expect(out.tier).toBe("strict_confirm");
    expect(out.requiresHumanApproval).toBe(true);
    expect(out.requiresSoloConfirmation).toBe(true);
    expect(out.tone).toBe("danger");
  });

  it("forces strict_confirm for account_billing scope", () => {
    const out = classifyAutonomyDecision({ impact: "account_billing", reversibility: "reversible", confidence: 1 });
    expect(out.tier).toBe("strict_confirm");
    expect(out.requiresSoloConfirmation).toBe(true);
  });

  it("forces strict_confirm when explicitSensitive is true", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", explicitSensitive: true });
    expect(out.tier).toBe("strict_confirm");
  });

  it("requires ask_first when affectsOtherPeople is true", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", affectsOtherPeople: true, confidence: 1 });
    expect(out.tier).toBe("ask_first");
    expect(out.requiresHumanApproval).toBe(true);
  });

  it("requires ask_first when confidence is below 0.5", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: 0.3 });
    expect(out.tier).toBe("ask_first");
    expect(out.requiresHumanApproval).toBe(true);
  });

  it("demotes local_readonly with medium confidence (0.5..0.69) to auto_notify", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: 0.6 });
    expect(out.tier).toBe("auto_notify");
  });

  it("fails closed to ask_first for unknown impact", () => {
    const out = classifyAutonomyDecision({ impact: "unknown_scope", reversibility: "reversible", confidence: 1 });
    expect(out.tier).toBe("ask_first");
    expect(out.requiresHumanApproval).toBe(true);
  });

  it("fails closed to ask_first for unknown reversibility", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "magic", confidence: 1 });
    expect(out.tier).toBe("ask_first");
    expect(out.requiresHumanApproval).toBe(true);
  });

  it("fails closed when confidence is NaN", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: Number.NaN });
    expect(out.tier).toBe("auto_notify");
  });

  it("clamps confidence > 1 cleanly", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: 99 });
    expect(out.tier).toBe("auto_quiet");
  });

  it("clamps negative confidence to ask_first", () => {
    const out = classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: -5 });
    expect(out.tier).toBe("ask_first");
  });

  it("exposes exactly 4 matrix rows covering all tiers", () => {
    const rows = summarizeAutonomyMatrix();
    expect(rows).toBe(AUTONOMY_MATRIX_ROWS);
    expect(rows).toHaveLength(4);
    expect(rows.map((r) => r.tier)).toEqual(["auto_quiet", "auto_notify", "ask_first", "strict_confirm"]);
  });

  it("keeps all matrix rows in plain language without jargon", () => {
    for (const row of summarizeAutonomyMatrix()) {
      expect(isPlainLanguageSafe(row.title)).toBe(true);
      expect(isPlainLanguageSafe(row.summary)).toBe(true);
      expect(isPlainLanguageSafe(row.example)).toBe(true);
    }
  });

  it("evaluates monitor routine as auto_quiet", () => {
    expect(evaluateRoutineAutonomy("monitor", 1).tier).toBe("auto_quiet");
  });

  it("evaluates low-frequency execute routine as auto_notify", () => {
    expect(evaluateRoutineAutonomy("execute", 2).tier).toBe("auto_notify");
  });

  it("evaluates high-frequency execute routine (>=6/day) as ask_first", () => {
    expect(evaluateRoutineAutonomy("execute", 6).tier).toBe("ask_first");
    expect(evaluateRoutineAutonomy("execute", 24).requiresHumanApproval).toBe(true);
  });

  it("handles NaN maxRunsPerDay in evaluateRoutineAutonomy", () => {
    expect(evaluateRoutineAutonomy("execute", Number.NaN).tier).toBe("auto_notify");
  });

  it("sorts decisions by approval urgency", () => {
    const input: { id: string; tier: AutonomyTier }[] = [
      { id: "1", tier: "auto_quiet" },
      { id: "2", tier: "ask_first" },
      { id: "3", tier: "strict_confirm" },
      { id: "4", tier: "auto_notify" },
    ];
    expect(sortDecisionsByApprovalUrgency(input).map((x) => x.tier)).toEqual([
      "strict_confirm",
      "ask_first",
      "auto_notify",
      "auto_quiet",
    ]);
  });
});

describe("deriveTrustLockState & Signal/Tailscale self-healing", () => {
  it("returns verified for unencrypted rooms", () => {
    expect(deriveTrustLockState({ encrypted: false, ready: false })).toBe("verified");
  });
  it("prioritizes key_changed above all other encrypted states", () => {
    expect(deriveTrustLockState({ encrypted: true, ready: true, connecting: true, keyChanged: true })).toBe("key_changed");
  });
  it("returns connecting when connecting and no key change", () => {
    expect(deriveTrustLockState({ encrypted: true, connecting: true, ready: false })).toBe("connecting");
  });
  it("returns recovery_needed when vault is missing", () => {
    expect(deriveTrustLockState({ encrypted: true, vaultMissing: true, ready: false })).toBe("recovery_needed");
  });
  it("returns locked when encrypted and not ready", () => {
    expect(deriveTrustLockState({ encrypted: true, ready: false })).toBe("locked");
  });
  it("returns recovery_needed when ready but backup drill explicitly false", () => {
    expect(deriveTrustLockState({ encrypted: true, ready: true, hasBackupDrill: false })).toBe("recovery_needed");
  });
  it("returns verified when encrypted and ready", () => {
    expect(deriveTrustLockState({ encrypted: true, ready: true })).toBe("verified");
  });

  it("builds verified reassurance copy with member count and zero jargon", () => {
    const model = buildEncryptionReassurance({ encrypted: true, ready: true, memberCount: 4 });
    expect(model.state).toBe("verified");
    expect(model.tone).toBe("ok");
    expect(model.memberNote).toContain("4");
    expect(model.headline).toContain("只有房内成员能看");
    expect(isPlainLanguageSafe(model.headline)).toBe(true);
    expect(isPlainLanguageSafe(model.detail)).toBe(true);
    expect(isPlainLanguageSafe(model.metaphor)).toBe(true);
  });

  it("builds key_changed reassurance with new lock & key metaphor", () => {
    const model = buildEncryptionReassurance({
      encrypted: true,
      ready: true,
      keyChanged: true,
      changedMemberName: "林晓",
    });
    expect(model.state).toBe("key_changed");
    expect(model.tone).toBe("attn");
    expect(model.headline).toContain("林晓");
    expect(model.headline).toContain("新锁和新钥匙");
    expect(model.metaphor).toContain("新锁和新钥匙");
  });

  it("falls back to 一位成员 and strips hex when changedMemberName is a hex address", () => {
    const model = buildEncryptionReassurance({
      encrypted: true,
      keyChanged: true,
      changedMemberName: "0x1234567890abcdef1234567890abcdef12345678",
    });
    expect(model.headline).toContain("一位成员");
    expect(isPlainLanguageSafe(model.headline)).toBe(true);
  });

  it("builds connecting reassurance copy", () => {
    const model = buildEncryptionReassurance({ encrypted: true, connecting: true });
    expect(model.state).toBe("connecting");
    expect(model.tone).toBe("neutral");
  });

  it("builds locked reassurance copy", () => {
    const model = buildEncryptionReassurance({ encrypted: true, ready: false });
    expect(model.state).toBe("locked");
    expect(model.primaryActionLabel).toBe("输入口令解锁");
  });

  it("builds recovery_needed reassurance copy", () => {
    const model = buildEncryptionReassurance({ encrypted: true, ready: true, hasBackupDrill: false });
    expect(model.state).toBe("recovery_needed");
    expect(model.primaryActionLabel).toBe("去做恢复演练");
  });

  it("ignores negative or zero memberCount cleanly", () => {
    expect(buildEncryptionReassurance({ encrypted: true, ready: true, memberCount: -3 }).memberNote)
      .toBe("只有房间里的成员能解开消息");
    expect(buildEncryptionReassurance({ encrypted: true, ready: true, memberCount: 0 }).memberNote)
      .toBe("只有房间里的成员能解开消息");
  });

  it.each<TrustLockState>(["verified", "connecting", "locked", "key_changed", "recovery_needed"])(
    "returns 3 ordered plain-language healing steps for state %s",
    (state) => {
      const steps = buildKeyRotationHealingSteps(state);
      expect(steps).toHaveLength(3);
      expect(steps.map((s) => s.step)).toEqual([1, 2, 3]);
      for (const s of steps) {
        expect(isPlainLanguageSafe(s.title)).toBe(true);
        expect(isPlainLanguageSafe(s.detail)).toBe(true);
      }
    },
  );
});

describe("cross-module plain-language guarantees", () => {
  it.each<BreadcrumbWorkState>(["working", "blocked", "needs_review", "idle"])(
    "breadcrumb labels for %s contain no engineering jargon",
    (state) => {
      const out = buildLivingBreadcrumbs([{ seatId: `s-${state}`, seatName: "助手", workState: state, stepSummary: "整理进度" }]);
      expect(isPlainLanguageSafe(out.headline)).toBe(true);
      expect(isPlainLanguageSafe(out.steeringHint)).toBe(true);
      expect(isPlainLanguageSafe(out.visible[0].stateLabel)).toBe(true);
      expect(isPlainLanguageSafe(out.visible[0].actionHint)).toBe(true);
    },
  );

  it("all autonomy decision outputs remain plain language", () => {
    const samples = [
      classifyAutonomyDecision({ impact: "local_readonly", reversibility: "reversible", confidence: 0.95 }),
      classifyAutonomyDecision({ impact: "room_internal", reversibility: "reversible", confidence: 0.8 }),
      classifyAutonomyDecision({ impact: "external_shared", reversibility: "hard_to_undo", confidence: 0.6 }),
      classifyAutonomyDecision({ impact: "account_billing", reversibility: "irreversible", confidence: 0.1 }),
    ];
    for (const s of samples) {
      expect(isPlainLanguageSafe(s.badgeLabel)).toBe(true);
      expect(isPlainLanguageSafe(s.title)).toBe(true);
      expect(isPlainLanguageSafe(s.explanation)).toBe(true);
      expect(isPlainLanguageSafe(s.consequenceHint)).toBe(true);
    }
  });

  const allCases: readonly [string, string, number, AutonomyTier][] = [
    ["local_readonly", "reversible", 0.95, "auto_quiet"],
    ["local_readonly", "reversible", 0.7, "auto_quiet"],
    ["local_readonly", "reversible", 0.69, "auto_notify"],
    ["local_readonly", "reversible", 0.5, "auto_notify"],
    ["local_readonly", "reversible", 0.49, "ask_first"],
    ["local_readonly", "reversible", 0.0, "ask_first"],
    ["local_readonly", "hard_to_undo", 0.95, "ask_first"],
    ["local_readonly", "hard_to_undo", 0.4, "ask_first"],
    ["local_readonly", "irreversible", 0.95, "strict_confirm"],
    ["local_readonly", "irreversible", 0.1, "strict_confirm"],
    ["room_internal", "reversible", 0.95, "auto_notify"],
    ["room_internal", "reversible", 0.7, "auto_notify"],
    ["room_internal", "reversible", 0.5, "auto_notify"],
    ["room_internal", "reversible", 0.49, "ask_first"],
    ["room_internal", "hard_to_undo", 0.95, "ask_first"],
    ["room_internal", "hard_to_undo", 0.5, "ask_first"],
    ["room_internal", "irreversible", 0.95, "strict_confirm"],
    ["room_internal", "irreversible", 0.2, "strict_confirm"],
    ["external_shared", "reversible", 0.99, "ask_first"],
    ["external_shared", "reversible", 0.5, "ask_first"],
    ["external_shared", "reversible", 0.1, "ask_first"],
    ["external_shared", "hard_to_undo", 0.99, "ask_first"],
    ["external_shared", "hard_to_undo", 0.2, "ask_first"],
    ["external_shared", "irreversible", 0.99, "strict_confirm"],
    ["external_shared", "irreversible", 0.1, "strict_confirm"],
    ["account_billing", "reversible", 0.99, "strict_confirm"],
    ["account_billing", "reversible", 0.2, "strict_confirm"],
    ["account_billing", "hard_to_undo", 0.99, "strict_confirm"],
    ["account_billing", "irreversible", 0.99, "strict_confirm"],
    ["account_billing", "irreversible", 0.0, "strict_confirm"],
  ];

  it.each(allCases)(
    "autonomy matrix (%s, %s, conf=%s) => %s",
    (impact, reversibility, confidence, expected) => {
      const result = classifyAutonomyDecision({ impact, reversibility, confidence });
      expect(result.tier).toBe(expected);
      expect(result.requiresHumanApproval).toBe(expected === "ask_first" || expected === "strict_confirm");
      expect(result.requiresSoloConfirmation).toBe(expected === "strict_confirm");
    },
  );

  const steeringMatrix: readonly [string, "steer" | "pause" | "continue" | "retry" | "review", string, string][] = [
    ["Claude Code", "steer", "", "@Claude Code "],
    ["Claude Code", "steer", "先看看移动端", "@Claude Code 先看看移动端"],
    ["Claude Code", "steer", "@Claude Code 先看看移动端", "@Claude Code 先看看移动端"],
    ["Claude Code", "pause", "", "@Claude Code 先暂停一下，我想调整方向："],
    ["Claude Code", "continue", "", "@Claude Code 继续刚才那一步。"],
    ["Claude Code", "retry", "", "@Claude Code 请重试这一步，刚才停在哪就从哪继续。"],
    ["Claude Code", "review", "", "@Claude Code 结果我看过了，补充一点意见："],
    ["Codex", "pause", "等我确认", "@Codex 先暂停一下，我想调整方向：\n等我确认"],
    ["Codex", "continue", "@Codex 继续刚才那一步。", "@Codex 继续刚才那一步。"],
    ["Gemini CLI", "retry", "@Gemini CLI 请重试这一步，刚才停在哪就从哪继续。", "@Gemini CLI 请重试这一步，刚才停在哪就从哪继续。"],
    ["Gemini CLI", "review", "@gemini cli 核对字号", "@Gemini CLI 结果我看过了，补充一点意见：\n核对字号"],
    ["@Codex", "steer", "改下间距", "@Codex 改下间距"],
  ];

  it.each(steeringMatrix)(
    "buildMidTaskSteeringDraft(%s, %s, %j) => %j",
    (assistantName, action, existingDraft, expected) => {
      expect(buildMidTaskSteeringDraft({ assistantName, action, existingDraft })).toBe(expected);
    },
  );

  const elapsedCases: readonly [number, string][] = [
    [0, "刚刚"],
    [59_999, "刚刚"],
    [60_000, "1 分钟前"],
    [5 * 60_000, "5 分钟前"],
    [59 * 60_000, "59 分钟前"],
    [60 * 60_000, "1 小时前"],
    [12 * 3_600_000, "12 小时前"],
    [23 * 3_600_000, "23 小时前"],
    [24 * 3_600_000, "1 天前"],
    [7 * 86_400_000, "7 天前"],
    [30 * 86_400_000, "30 天前"],
    [120 * 86_400_000, "99 天前"],
  ];

  it.each(elapsedCases)(
    "formatElapsedPlain delta=%dms => %s",
    (deltaMs, expected) => {
      const now = Date.parse("2026-12-21T12:00:00.000Z");
      expect(formatElapsedPlain(now - deltaMs, now)).toBe(expected);
    },
  );

  it.each([1, 2, 3, 4, 5, 6, 8, 12, 24])(
    "evaluateRoutineAutonomy execute runs=%d produces plain-language output",
    (runs) => {
      const out = evaluateRoutineAutonomy("execute", runs);
      expect(isPlainLanguageSafe(out.badgeLabel)).toBe(true);
      expect(isPlainLanguageSafe(out.title)).toBe(true);
      expect(isPlainLanguageSafe(out.explanation)).toBe(true);
      expect(out.requiresHumanApproval).toBe(runs >= 6);
    },
  );

  it.each([1, 2, 3, 5, 10, 20])(
    "buildEncryptionReassurance verified memberCount=%d embeds count safely",
    (memberCount) => {
      const out = buildEncryptionReassurance({ encrypted: true, ready: true, memberCount });
      expect(out.memberNote).toContain(String(memberCount));
      expect(isPlainLanguageSafe(out.memberNote)).toBe(true);
      expect(out.state).toBe("verified");
    },
  );
});
