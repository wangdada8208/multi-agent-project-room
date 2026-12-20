import { describe, expect, it, vi } from "vitest";
import {
  FIRST_UNLOCK_STAGES,
  ONBOARDING_STEP_KEYS,
  WORKSTREAM_ONBOARDING_BANNED_TERMS,
  WORKSTREAM_STAGE_META,
  WORKSTREAM_STEP_STAGES,
  advanceFirstUnlockStageMonotonic,
  clampDurationMs,
  classifySafeMarkdownUrl,
  copyTextWithFallback,
  createInitialOnboardingWizardState,
  describeFirstUnlockStage,
  findBannedJargon,
  firstUnlockProgressPercent,
  firstUnlockStageOrder,
  formatElapsedDurationMs,
  formatTabularElapsedClock,
  hasBannedJargon,
  isClipboardCopySuccess,
  isFirstUnlockStage,
  normalizeWorkstreamStepStage,
  resolveOnboardingStepVisualState,
  summarizeWorkstreamStages,
  transitionClipboardCopyState,
  transitionOnboardingWizard,
  workstreamStageMeta,
} from "./workstreamOnboardingFlow";

describe("workstreamOnboardingFlow banned jargon guard", () => {
  it("detects every banned engineering term case-insensitively", () => {
    for (const term of WORKSTREAM_ONBOARDING_BANNED_TERMS) {
      expect(findBannedJargon(`提示：${term}`)).toContain(term);
      expect(hasBannedJargon(`notice ${term.toLowerCase()}`)).toBe(true);
    }
  });

  it("returns empty list for plain Chinese user-facing copy", () => {
    expect(findBannedJargon("正在在这台设备解锁你的房间锁")).toEqual([]);
    expect(hasBannedJargon("说一句话，几位助手一起动手")).toBe(false);
  });

  it("reports multiple jargon terms in one string", () => {
    const hits = findBannedJargon("请检查 XMTP 与 Webhook 配置");
    expect(hits).toEqual(expect.arrayContaining(["XMTP", "Webhook"]));
  });
});

describe("normalizeWorkstreamStepStage and metadata", () => {
  it("maps blocked and blocked_input to needs_decision", () => {
    expect(normalizeWorkstreamStepStage({ workState: "blocked" })).toBe("needs_decision");
    expect(normalizeWorkstreamStepStage({ workState: "working", phaseCode: "blocked_input" })).toBe("needs_decision");
  });

  it("maps review, awaiting_review, done, and completed to done", () => {
    expect(normalizeWorkstreamStepStage({ workState: "review" })).toBe("done");
    expect(normalizeWorkstreamStepStage({ workState: "working", phaseCode: "awaiting_review" })).toBe("done");
    expect(normalizeWorkstreamStepStage({ workState: "done" })).toBe("done");
    expect(normalizeWorkstreamStepStage({ workState: "completed" })).toBe("done");
  });

  it("maps analyzing, planning, and understanding phases to understanding", () => {
    expect(normalizeWorkstreamStepStage({ workState: "working", phaseCode: "analyzing" })).toBe("understanding");
    expect(normalizeWorkstreamStepStage({ workState: "working", phaseCode: "planning" })).toBe("understanding");
    expect(normalizeWorkstreamStepStage({ workState: "idle", phaseCode: "understanding" })).toBe("understanding");
  });

  it("maps working, editing, and testing to working", () => {
    expect(normalizeWorkstreamStepStage({ workState: "working" })).toBe("working");
    expect(normalizeWorkstreamStepStage({ workState: "working", phaseCode: "editing" })).toBe("working");
    expect(normalizeWorkstreamStepStage({ workState: "working", phaseCode: "testing" })).toBe("working");
  });

  it("handles uppercase, whitespace, null, undefined, and unknown values safely", () => {
    expect(normalizeWorkstreamStepStage({ workState: "  BLOCKED  " })).toBe("needs_decision");
    expect(normalizeWorkstreamStepStage({ workState: null, phaseCode: null })).toBe("understanding");
    expect(normalizeWorkstreamStepStage({ workState: undefined, phaseCode: "mystery" })).toBe("understanding");
    expect(normalizeWorkstreamStepStage({ workState: "" })).toBe("understanding");
  });

  it("exposes jargon-free metadata with distinct semantic tones for all four stages", () => {
    const tones = new Set(WORKSTREAM_STEP_STAGES.map((stage) => workstreamStageMeta(stage).tone));
    expect(tones.size).toBe(4);
    for (const stage of WORKSTREAM_STEP_STAGES) {
      const meta = WORKSTREAM_STAGE_META[stage];
      expect(hasBannedJargon(meta.label)).toBe(false);
      expect(hasBannedJargon(meta.detail)).toBe(false);
    }
  });

  it("summarizes empty workstream list cleanly", () => {
    expect(summarizeWorkstreamStages([])).toEqual({
      total: 0,
      needsDecision: 0,
      done: 0,
      working: 0,
      understanding: 0,
      overviewText: "暂时没有进行中的助手",
    });
  });

  it("summarizes mixed stages in priority order", () => {
    const summary = summarizeWorkstreamStages([
      "understanding",
      "working",
      "needs_decision",
      "done",
      "working",
    ]);
    expect(summary.total).toBe(5);
    expect(summary.overviewText).toBe("1 位等你拍板 · 1 位已交卷 · 2 位正在干活 · 1 位正在理解");
  });
});

describe("elapsed duration formatting", () => {
  it("clamps NaN, negative, and non-finite inputs to zero", () => {
    expect(clampDurationMs(Number.NaN)).toBe(0);
    expect(clampDurationMs(-5000)).toBe(0);
    expect(clampDurationMs(Number.NEGATIVE_INFINITY)).toBe(0);
    expect(clampDurationMs(Number.POSITIVE_INFINITY)).toBe(0);
  });

  it("caps huge overflow durations safely", () => {
    expect(clampDurationMs(1e20)).toBe(99 * 24 * 60 * 60 * 1000);
    expect(formatElapsedDurationMs(1e20)).toBe("超过 99 天");
    expect(formatElapsedDurationMs(Number.POSITIVE_INFINITY)).toBe("刚刚");
  });

  it("formats sub-second, seconds, minutes, hours, and days cleanly", () => {
    expect(formatElapsedDurationMs(0)).toBe("刚刚");
    expect(formatElapsedDurationMs(-100)).toBe("刚刚");
    expect(formatElapsedDurationMs(Number.NaN)).toBe("刚刚");
    expect(formatElapsedDurationMs(450)).toBe("不足 1 秒");
    expect(formatElapsedDurationMs(5_200)).toBe("5 秒");
    expect(formatElapsedDurationMs(60_000)).toBe("1 分钟");
    expect(formatElapsedDurationMs(95_000)).toBe("1 分 35 秒");
    expect(formatElapsedDurationMs(3_600_000)).toBe("1 小时");
    expect(formatElapsedDurationMs(3_720_000)).toBe("1 小时 2 分钟");
    expect(formatElapsedDurationMs(2 * 86_400_000)).toBe("2 天");
  });

  it("formats tabular monospace clock strings with safe bounds", () => {
    expect(formatTabularElapsedClock(Number.NaN)).toBe("00:00");
    expect(formatTabularElapsedClock(-500)).toBe("00:00");
    expect(formatTabularElapsedClock(9_000)).toBe("00:09");
    expect(formatTabularElapsedClock(75_000)).toBe("01:15");
    expect(formatTabularElapsedClock(3_661_000)).toBe("01:01:01");
    expect(formatTabularElapsedClock(999 * 3_600_000)).toBe("99:59:59");
  });
});

describe("first unlock monotonic progress", () => {
  it("recognizes valid stages and rejects unknown strings", () => {
    for (const stage of FIRST_UNLOCK_STAGES) {
      expect(isFirstUnlockStage(stage)).toBe(true);
    }
    expect(isFirstUnlockStage("unlocking")).toBe(false);
    expect(isFirstUnlockStage(null)).toBe(false);
    expect(isFirstUnlockStage(123)).toBe(false);
  });

  it("orders stages monotonically from 0 to 3", () => {
    expect(FIRST_UNLOCK_STAGES.map(firstUnlockStageOrder)).toEqual([0, 1, 2, 3]);
    expect(FIRST_UNLOCK_STAGES.map(firstUnlockProgressPercent)).toEqual([25, 50, 75, 100]);
  });

  it("never regresses backward or accepts invalid candidate stages", () => {
    expect(advanceFirstUnlockStageMonotonic("opening", "connecting")).toBe("connecting");
    expect(advanceFirstUnlockStageMonotonic("syncing", "opening")).toBe("syncing");
    expect(advanceFirstUnlockStageMonotonic("ready", "syncing")).toBe("ready");
    expect(advanceFirstUnlockStageMonotonic("connecting", "invalid")).toBe("connecting");
    expect(advanceFirstUnlockStageMonotonic("connecting", undefined)).toBe("connecting");
    expect(advanceFirstUnlockStageMonotonic("syncing", "syncing")).toBe("syncing");
  });

  it("provides plain-language guidance for both active and slow modes", () => {
    for (const stage of FIRST_UNLOCK_STAGES) {
      const normal = describeFirstUnlockStage(stage, false);
      const slow = describeFirstUnlockStage(stage, true);
      expect(normal.guidance).toBe(normal.activeGuidance);
      expect(slow.guidance).toBe(slow.slowGuidance);
      expect(slow.guidance).toContain("可以重试或取消返回");
      expect(hasBannedJargon(normal.headline)).toBe(false);
      expect(hasBannedJargon(normal.guidance)).toBe(false);
      expect(hasBannedJargon(slow.guidance)).toBe(false);
    }
    expect(describeFirstUnlockStage("opening").headline).toContain("解锁你的房间锁");
  });
});

describe("onboarding wizard state machine", () => {
  it("initializes cleanly with clamped step and deduplicated skipped steps", () => {
    const state = createInitialOnboardingWizardState({
      step: 99,
      skippedSteps: ["room", "room", "agent"],
      scenario: "team",
      dismissed: false,
    });
    expect(state.step).toBe(2);
    expect(state.skippedSteps).toEqual(["room", "agent"]);
    expect(state.scenario).toBe("team");
    expect(state.dismissed).toBe(false);
  });

  it("clamps negative and NaN initial steps to zero", () => {
    expect(createInitialOnboardingWizardState({ step: -4 }).step).toBe(0);
    expect(createInitialOnboardingWizardState({ step: Number.NaN }).step).toBe(0);
  });

  it("switches scenario between solo and team", () => {
    const init = createInitialOnboardingWizardState();
    expect(transitionOnboardingWizard(init, { type: "select_scenario", scenario: "team" }).scenario).toBe("team");
    expect(transitionOnboardingWizard(init, { type: "select_scenario", scenario: "solo" }).scenario).toBe("solo");
  });

  it("moves forward, backward, and jumps within [0, 2]", () => {
    let state = createInitialOnboardingWizardState();
    state = transitionOnboardingWizard(state, { type: "prev" });
    expect(state.step).toBe(0);
    state = transitionOnboardingWizard(state, { type: "next" });
    expect(state.step).toBe(1);
    state = transitionOnboardingWizard(state, { type: "next" });
    expect(state.step).toBe(2);
    state = transitionOnboardingWizard(state, { type: "next" });
    expect(state.step).toBe(2);
    state = transitionOnboardingWizard(state, { type: "jump", step: 1 });
    expect(state.step).toBe(1);
    state = transitionOnboardingWizard(state, { type: "jump", step: 100 });
    expect(state.step).toBe(2);
    state = transitionOnboardingWizard(state, { type: "jump", step: -5 });
    expect(state.step).toBe(0);
  });

  it("skips current step once, advances, and allows unskipping", () => {
    let state = createInitialOnboardingWizardState({ step: 0 });
    state = transitionOnboardingWizard(state, { type: "skip_step" });
    expect(state.skippedSteps).toEqual(["room"]);
    expect(state.step).toBe(1);
    state = transitionOnboardingWizard(state, { type: "skip_step", key: "room" });
    expect(state.skippedSteps).toEqual(["room"]);
    state = transitionOnboardingWizard(state, { type: "unskip_step", key: "room" });
    expect(state.skippedSteps).toEqual([]);
  });

  it("keeps step index when skipping a non-current step or the final step", () => {
    const start = createInitialOnboardingWizardState({ step: 0 });
    const skippedOther = transitionOnboardingWizard(start, { type: "skip_step", key: "invite" });
    expect(skippedOther.step).toBe(0);
    expect(skippedOther.skippedSteps).toEqual(["invite"]);

    const atEnd = createInitialOnboardingWizardState({ step: 2 });
    const skippedEnd = transitionOnboardingWizard(atEnd, { type: "skip_step" });
    expect(skippedEnd.step).toBe(2);
    expect(skippedEnd.skippedSteps).toEqual([ONBOARDING_STEP_KEYS[2]]);
  });

  it("dismisses and restores while preserving progress metadata", () => {
    let state = createInitialOnboardingWizardState({ step: 1, scenario: "team", skippedSteps: ["room"] });
    state = transitionOnboardingWizard(state, { type: "dismiss" });
    expect(state.dismissed).toBe(true);
    state = transitionOnboardingWizard(state, { type: "restore" });
    expect(state.dismissed).toBe(false);
    expect(state.step).toBe(1);
    expect(state.scenario).toBe("team");
    expect(state.skippedSteps).toEqual(["room"]);
  });

  it("resolves visual states with strict precedence done > active > skipped > upcoming", () => {
    expect(resolveOnboardingStepVisualState({ done: true, active: true, skipped: true })).toBe("done");
    expect(resolveOnboardingStepVisualState({ done: false, active: true, skipped: true })).toBe("active");
    expect(resolveOnboardingStepVisualState({ done: false, active: false, skipped: true })).toBe("skipped");
    expect(resolveOnboardingStepVisualState({ done: false, active: false, skipped: false })).toBe("upcoming");
  });
});

describe("classifySafeMarkdownUrl protocol allowlist", () => {
  it("accepts valid http and https external URLs", () => {
    expect(classifySafeMarkdownUrl("https://parlor.app/docs")).toEqual({
      safe: true,
      href: "https://parlor.app/docs",
      external: true,
    });
    expect(classifySafeMarkdownUrl("  http://example.com/a?b=1  ")).toEqual({
      safe: true,
      href: "http://example.com/a?b=1",
      external: true,
    });
  });

  it("accepts safe relative paths as internal links", () => {
    expect(classifySafeMarkdownUrl("/rooms/alpha")).toEqual({
      safe: true,
      href: "/rooms/alpha",
      external: false,
    });
    expect(classifySafeMarkdownUrl("./guide.md")).toEqual({
      safe: true,
      href: "./guide.md",
      external: false,
    });
    expect(classifySafeMarkdownUrl("#heading")).toEqual({
      safe: true,
      href: "#heading",
      external: false,
    });
  });

  it("blocks javascript, data, vbscript, file, blob, mailto, and ftp schemes", () => {
    const dangerous = [
      "javascript:alert(1)",
      "JAVASCRIPT:alert(1)",
      "data:text/html,<script>alert(1)</script>",
      "vbscript:msgbox(1)",
      "file:///etc/passwd",
      "blob:https://example.com/123",
      "mailto:test@example.com",
      "ftp://example.com/file",
    ];
    for (const url of dangerous) {
      expect(classifySafeMarkdownUrl(url)).toEqual({ safe: false, reason: "blocked_scheme" });
    }
  });

  it("blocks empty, whitespace, control characters, backslashes, and protocol-relative links", () => {
    expect(classifySafeMarkdownUrl("")).toEqual({ safe: false, reason: "empty" });
    expect(classifySafeMarkdownUrl("   ")).toEqual({ safe: false, reason: "empty" });
    expect(classifySafeMarkdownUrl("https://example.com/a b")).toEqual({ safe: false, reason: "whitespace" });
    expect(classifySafeMarkdownUrl("java\u0000script:alert(1)")).toEqual({ safe: false, reason: "control" });
    expect(classifySafeMarkdownUrl("/rooms\\evil")).toEqual({ safe: false, reason: "backslash" });
    expect(classifySafeMarkdownUrl("//evil.example/x")).toEqual({ safe: false, reason: "protocol_relative" });
  });

  it("blocks malformed http URLs", () => {
    expect(classifySafeMarkdownUrl("https://")).toEqual({ safe: false, reason: "invalid_url" });
  });
});

describe("clipboard copy fallback state machine", () => {
  it("transitions across start, copied, fallback_copied, failed, and reset", () => {
    expect(transitionClipboardCopyState("idle", { type: "start" })).toBe("copying");
    expect(transitionClipboardCopyState("copying", { type: "clipboard_ok" })).toBe("copied");
    expect(transitionClipboardCopyState("copying", { type: "fallback_ok" })).toBe("fallback_copied");
    expect(transitionClipboardCopyState("copying", { type: "fallback_error" })).toBe("failed");
    expect(transitionClipboardCopyState("failed", { type: "reset" })).toBe("idle");
    expect(transitionClipboardCopyState("idle", { type: "clipboard_ok" })).toBe("idle");
  });

  it("identifies success states accurately", () => {
    expect(isClipboardCopySuccess("copied")).toBe(true);
    expect(isClipboardCopySuccess("fallback_copied")).toBe(true);
    expect(isClipboardCopySuccess("idle")).toBe(false);
    expect(isClipboardCopySuccess("copying")).toBe(false);
    expect(isClipboardCopySuccess("failed")).toBe(false);
  });

  it("returns failed immediately for empty text without calling dependencies", async () => {
    const clipboardWrite = vi.fn(async () => {});
    const execCopy = vi.fn(() => true);
    const result = await copyTextWithFallback("", { clipboardWrite, execCopy });
    expect(result).toEqual({ ok: false, method: "none", state: "failed" });
    expect(clipboardWrite).not.toHaveBeenCalled();
    expect(execCopy).not.toHaveBeenCalled();
  });

  it("uses clipboard API first and skips fallback on success", async () => {
    const clipboardWrite = vi.fn(async () => {});
    const execCopy = vi.fn(() => true);
    const result = await copyTextWithFallback("hello", { clipboardWrite, execCopy });
    expect(result).toEqual({ ok: true, method: "clipboard", state: "copied" });
    expect(clipboardWrite).toHaveBeenCalledWith("hello");
    expect(execCopy).not.toHaveBeenCalled();
  });

  it("falls back to execCopy when clipboard API rejects", async () => {
    const clipboardWrite = vi.fn(async () => {
      throw new Error("denied");
    });
    const execCopy = vi.fn(() => true);
    const result = await copyTextWithFallback("fallback-text", { clipboardWrite, execCopy });
    expect(result).toEqual({ ok: true, method: "exec_command", state: "fallback_copied" });
    expect(execCopy).toHaveBeenCalledWith("fallback-text");
  });

  it("falls back directly when clipboard API is unavailable", async () => {
    const execCopy = vi.fn(() => true);
    const result = await copyTextWithFallback("legacy", { execCopy });
    expect(result).toEqual({ ok: true, method: "exec_command", state: "fallback_copied" });
  });

  it("returns failed without throwing when both clipboard and execCopy fail or throw", async () => {
    const clipboardWrite = vi.fn(async () => {
      throw new Error("no permission");
    });
    const execCopy = vi.fn(() => {
      throw new Error("blocked");
    });
    const result = await copyTextWithFallback("secret", { clipboardWrite, execCopy });
    expect(result).toEqual({ ok: false, method: "none", state: "failed" });
  });
});
