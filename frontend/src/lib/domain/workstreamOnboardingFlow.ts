/**
 * Pure domain helpers for Direction C (Wave 201C):
 * live assistant workstream stage normalization & safe elapsed clocks,
 * monotonic first-unlock progress & plain-language guidance,
 * onboarding wizard step transitions with skip/restore,
 * strict Markdown link protocol allowlist classification,
 * and clipboard copy with fallback state machine.
 *
 * No DOM, no React, no network calls. Default user-facing copy is plain Chinese
 * with zero engineering jargon.
 */

/* -------------------------------------------------------------------------- */
/*  1. Banned jargon guard                                                    */
/* -------------------------------------------------------------------------- */

export const WORKSTREAM_ONBOARDING_BANNED_TERMS = [
  "XMTP",
  "MCP",
  "Webhook",
  "Hub API",
  "scope",
  "0x",
  "vault",
  "PBKDF2",
  "WASM",
  "MLS",
  "智能助手",
] as const;

export function findBannedJargon(text: string): string[] {
  const lower = text.toLowerCase();
  const hits: string[] = [];
  for (const term of WORKSTREAM_ONBOARDING_BANNED_TERMS) {
    if (lower.includes(term.toLowerCase())) {
      hits.push(term);
    }
  }
  return hits;
}

export function hasBannedJargon(text: string): boolean {
  return findBannedJargon(text).length > 0;
}

/* -------------------------------------------------------------------------- */
/*  2. Live workstream step stages & safe elapsed duration formatting         */
/* -------------------------------------------------------------------------- */

export const WORKSTREAM_STEP_STAGES = [
  "understanding",
  "working",
  "needs_decision",
  "done",
] as const;
export type WorkstreamStepStage = (typeof WORKSTREAM_STEP_STAGES)[number];

export type WorkstreamStageTone = "neutral" | "info" | "attn" | "jade";

export interface WorkstreamStageMeta {
  readonly stage: WorkstreamStepStage;
  readonly label: string;
  readonly shortLabel: string;
  readonly tone: WorkstreamStageTone;
  readonly detail: string;
  readonly order: 0 | 1 | 2 | 3;
}

export const WORKSTREAM_STAGE_META: Readonly<Record<WorkstreamStepStage, WorkstreamStageMeta>> = {
  needs_decision: {
    stage: "needs_decision",
    label: "等你拍板",
    shortLabel: "待拍板",
    tone: "attn",
    detail: "停在关键选择上，等你回复一句",
    order: 0,
  },
  done: {
    stage: "done",
    label: "已交卷",
    shortLabel: "已交卷",
    tone: "jade",
    detail: "结果已准备好，等你查看确认",
    order: 1,
  },
  working: {
    stage: "working",
    label: "正在干活",
    shortLabel: "干活中",
    tone: "info",
    detail: "正在推进当前步骤",
    order: 2,
  },
  understanding: {
    stage: "understanding",
    label: "正在理解",
    shortLabel: "理解中",
    tone: "neutral",
    detail: "正在理清目标和边界",
    order: 3,
  },
};

export function normalizeWorkstreamStepStage(input: {
  readonly workState: string | null | undefined;
  readonly phaseCode?: string | null | undefined;
}): WorkstreamStepStage {
  const state = (input.workState ?? "").trim().toLowerCase();
  const phase = (input.phaseCode ?? "").trim().toLowerCase();

  if (state === "blocked" || phase === "blocked_input") {
    return "needs_decision";
  }
  if (state === "review" || phase === "awaiting_review" || state === "done" || state === "completed") {
    return "done";
  }
  if (phase === "analyzing" || phase === "planning" || phase === "understanding") {
    return "understanding";
  }
  if (state === "working" || phase === "editing" || phase === "testing") {
    return "working";
  }
  return "understanding";
}

export function workstreamStageMeta(stage: WorkstreamStepStage): WorkstreamStageMeta {
  return WORKSTREAM_STAGE_META[stage];
}

export interface WorkstreamStageSummary {
  readonly total: number;
  readonly needsDecision: number;
  readonly done: number;
  readonly working: number;
  readonly understanding: number;
  readonly overviewText: string;
}

export function summarizeWorkstreamStages(stages: readonly WorkstreamStepStage[]): WorkstreamStageSummary {
  let needsDecision = 0;
  let done = 0;
  let working = 0;
  let understanding = 0;

  for (const stage of stages) {
    switch (stage) {
      case "needs_decision":
        needsDecision += 1;
        break;
      case "done":
        done += 1;
        break;
      case "working":
        working += 1;
        break;
      case "understanding":
        understanding += 1;
        break;
      default: {
        const exhaustive: never = stage;
        return exhaustive;
      }
    }
  }

  const parts: string[] = [];
  if (needsDecision > 0) parts.push(`${needsDecision} 位等你拍板`);
  if (done > 0) parts.push(`${done} 位已交卷`);
  if (working > 0) parts.push(`${working} 位正在干活`);
  if (understanding > 0) parts.push(`${understanding} 位正在理解`);

  return {
    total: stages.length,
    needsDecision,
    done,
    working,
    understanding,
    overviewText: parts.length > 0 ? parts.join(" · ") : "暂时没有进行中的助手",
  };
}

const MAX_SAFE_DURATION_MS = 99 * 24 * 60 * 60 * 1000;
const MAX_CLOCK_SECONDS = 99 * 3600 + 59 * 60 + 59;

export function clampDurationMs(rawMs: number): number {
  if (!Number.isFinite(rawMs) || rawMs <= 0) return 0;
  if (rawMs > MAX_SAFE_DURATION_MS) return MAX_SAFE_DURATION_MS;
  return Math.floor(rawMs);
}

export function formatElapsedDurationMs(rawMs: number): string {
  if (!Number.isFinite(rawMs) || rawMs <= 0) return "刚刚";
  if (rawMs > MAX_SAFE_DURATION_MS) return "超过 99 天";

  const clamped = Math.floor(rawMs);
  if (clamped < 1000) return "不足 1 秒";

  const totalSeconds = Math.floor(clamped / 1000);
  if (totalSeconds < 60) return `${totalSeconds} 秒`;

  const totalMinutes = Math.floor(totalSeconds / 60);
  const remSeconds = totalSeconds % 60;
  if (totalMinutes < 60) {
    return remSeconds === 0 ? `${totalMinutes} 分钟` : `${totalMinutes} 分 ${remSeconds} 秒`;
  }

  const totalHours = Math.floor(totalMinutes / 60);
  const remMinutes = totalMinutes % 60;
  if (totalHours < 24) {
    return remMinutes === 0 ? `${totalHours} 小时` : `${totalHours} 小时 ${remMinutes} 分钟`;
  }

  const days = Math.floor(totalHours / 24);
  return `${Math.min(days, 99)} 天`;
}

export function formatTabularElapsedClock(rawMs: number): string {
  if (!Number.isFinite(rawMs) || rawMs <= 0) return "00:00";
  const rawSeconds = Math.floor(rawMs / 1000);
  const totalSeconds = Math.min(Math.max(0, rawSeconds), MAX_CLOCK_SECONDS);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const pad = (value: number) => String(value).padStart(2, "0");
  if (hours > 0) return `${pad(hours)}:${pad(minutes)}:${pad(seconds)}`;
  return `${pad(minutes)}:${pad(seconds)}`;
}

/* -------------------------------------------------------------------------- */
/*  3. First unlock monotonic progress & plain-language guidance              */
/* -------------------------------------------------------------------------- */

export const FIRST_UNLOCK_STAGES = ["opening", "connecting", "syncing", "ready"] as const;
export type FirstUnlockStage = (typeof FIRST_UNLOCK_STAGES)[number];

export interface FirstUnlockStageDescription {
  readonly stage: FirstUnlockStage;
  readonly stepNumber: 1 | 2 | 3 | 4;
  readonly totalSteps: 4;
  readonly percent: 25 | 50 | 75 | 100;
  readonly headline: string;
  readonly slowGuidance: string;
  readonly activeGuidance: string;
}

const FIRST_UNLOCK_DESCRIPTIONS: Readonly<Record<FirstUnlockStage, FirstUnlockStageDescription>> = {
  opening: {
    stage: "opening",
    stepNumber: 1,
    totalSteps: 4,
    percent: 25,
    headline: "正在在这台设备解锁你的房间锁",
    activeGuidance: "钥匙只留在你这台设备，不会上传到云端。",
    slowGuidance: "这台设备还在打开房间锁。可以重试或取消返回。",
  },
  connecting: {
    stage: "connecting",
    stepNumber: 2,
    totalSteps: 4,
    percent: 50,
    headline: "正在连接你的私密房间",
    activeGuidance: "连接完成后，才会解开房间里的历史消息。",
    slowGuidance: "正在连接私密房间。网络有点慢；可以重试或取消返回。",
  },
  syncing: {
    stage: "syncing",
    stepNumber: 3,
    totalSteps: 4,
    percent: 75,
    headline: "正在同步历史消息",
    activeGuidance: "已经保存在这台设备的内容不会丢。",
    slowGuidance: "正在同步历史消息。网络有点慢；已经保存在这台设备的内容不会丢。可以重试或取消返回。",
  },
  ready: {
    stage: "ready",
    stepNumber: 4,
    totalSteps: 4,
    percent: 100,
    headline: "已经准备好，可以发消息了",
    activeGuidance: "这间房的内容只有房间成员能看到。",
    slowGuidance: "正在做最后准备。可以重试或取消返回。",
  },
};

export function isFirstUnlockStage(value: unknown): value is FirstUnlockStage {
  return typeof value === "string" && (FIRST_UNLOCK_STAGES as readonly string[]).includes(value);
}

export function firstUnlockStageOrder(stage: FirstUnlockStage): 0 | 1 | 2 | 3 {
  switch (stage) {
    case "opening":
      return 0;
    case "connecting":
      return 1;
    case "syncing":
      return 2;
    case "ready":
      return 3;
    default: {
      const exhaustive: never = stage;
      return exhaustive;
    }
  }
}

export function advanceFirstUnlockStageMonotonic(
  current: FirstUnlockStage,
  candidate: string | null | undefined,
): FirstUnlockStage {
  if (!isFirstUnlockStage(candidate)) return current;
  return firstUnlockStageOrder(candidate) >= firstUnlockStageOrder(current)
    ? candidate
    : current;
}

export function firstUnlockProgressPercent(stage: FirstUnlockStage): 25 | 50 | 75 | 100 {
  return FIRST_UNLOCK_DESCRIPTIONS[stage].percent;
}

export function describeFirstUnlockStage(
  stage: FirstUnlockStage,
  slow = false,
): FirstUnlockStageDescription & { readonly guidance: string } {
  const base = FIRST_UNLOCK_DESCRIPTIONS[stage];
  return {
    ...base,
    guidance: slow ? base.slowGuidance : base.activeGuidance,
  };
}

/* -------------------------------------------------------------------------- */
/*  4. Onboarding wizard navigation, skip & restore state machine             */
/* -------------------------------------------------------------------------- */

export const ONBOARDING_STEP_KEYS = ["room", "agent", "invite"] as const;
export type OnboardingWizardStepKey = (typeof ONBOARDING_STEP_KEYS)[number];
export type OnboardingWizardScenario = "solo" | "team";
export type OnboardingWizardIndex = 0 | 1 | 2;

export interface OnboardingWizardState {
  readonly step: OnboardingWizardIndex;
  readonly dismissed: boolean;
  readonly skippedSteps: readonly OnboardingWizardStepKey[];
  readonly scenario: OnboardingWizardScenario;
}

export type OnboardingWizardEvent =
  | { readonly type: "select_scenario"; readonly scenario: OnboardingWizardScenario }
  | { readonly type: "next" }
  | { readonly type: "prev" }
  | { readonly type: "jump"; readonly step: number }
  | { readonly type: "skip_step"; readonly key?: OnboardingWizardStepKey }
  | { readonly type: "unskip_step"; readonly key: OnboardingWizardStepKey }
  | { readonly type: "dismiss" }
  | { readonly type: "restore" };

function clampWizardIndex(step: number): OnboardingWizardIndex {
  if (!Number.isFinite(step)) return 0;
  const floored = Math.floor(step);
  if (floored <= 0) return 0;
  if (floored >= 2) return 2;
  return 1;
}

export function createInitialOnboardingWizardState(
  overrides: Omit<Partial<OnboardingWizardState>, "step"> & { readonly step?: number } = {},
): OnboardingWizardState {
  const dedupedSkipped: OnboardingWizardStepKey[] = [];
  for (const key of overrides.skippedSteps ?? []) {
    if ((ONBOARDING_STEP_KEYS as readonly string[]).includes(key) && !dedupedSkipped.includes(key)) {
      dedupedSkipped.push(key);
    }
  }
  return {
    step: clampWizardIndex(overrides.step ?? 0),
    dismissed: Boolean(overrides.dismissed),
    skippedSteps: dedupedSkipped,
    scenario: overrides.scenario === "team" ? "team" : "solo",
  };
}

export function transitionOnboardingWizard(
  state: OnboardingWizardState,
  event: OnboardingWizardEvent,
): OnboardingWizardState {
  switch (event.type) {
    case "select_scenario":
      return { ...state, scenario: event.scenario };
    case "next":
      return { ...state, step: clampWizardIndex(state.step + 1) };
    case "prev":
      return { ...state, step: clampWizardIndex(state.step - 1) };
    case "jump":
      return { ...state, step: clampWizardIndex(event.step) };
    case "skip_step": {
      const targetKey = event.key ?? ONBOARDING_STEP_KEYS[state.step];
      const skippedSteps = state.skippedSteps.includes(targetKey)
        ? state.skippedSteps
        : [...state.skippedSteps, targetKey];
      const shouldAdvance = targetKey === ONBOARDING_STEP_KEYS[state.step] && state.step < 2;
      return {
        ...state,
        skippedSteps,
        step: shouldAdvance ? clampWizardIndex(state.step + 1) : state.step,
      };
    }
    case "unskip_step":
      return {
        ...state,
        skippedSteps: state.skippedSteps.filter((item) => item !== event.key),
      };
    case "dismiss":
      return { ...state, dismissed: true };
    case "restore":
      return { ...state, dismissed: false };
    default: {
      const exhaustive: never = event;
      return exhaustive;
    }
  }
}

export type OnboardingStepVisualState = "done" | "skipped" | "active" | "upcoming";

export function resolveOnboardingStepVisualState(input: {
  readonly done: boolean;
  readonly skipped: boolean;
  readonly active: boolean;
}): OnboardingStepVisualState {
  if (input.done) return "done";
  if (input.active) return "active";
  if (input.skipped) return "skipped";
  return "upcoming";
}

/* -------------------------------------------------------------------------- */
/*  5. Safe Markdown URL protocol allowlist                                   */
/* -------------------------------------------------------------------------- */

export type MarkdownUrlRejectionReason =
  | "empty"
  | "whitespace"
  | "control"
  | "backslash"
  | "protocol_relative"
  | "blocked_scheme"
  | "invalid_url";

export type MarkdownUrlCheckResult =
  | { readonly safe: true; readonly href: string; readonly external: boolean }
  | { readonly safe: false; readonly reason: MarkdownUrlRejectionReason };

const URL_WHITESPACE = /\s/u;
const URL_CONTROL = /[\u0000-\u001f\u007f]/u;
const URL_SCHEME_PREFIX = /^[A-Za-z][A-Za-z0-9+.-]*:/u;

export function classifySafeMarkdownUrl(raw: string): MarkdownUrlCheckResult {
  if (typeof raw !== "string") return { safe: false, reason: "invalid_url" };
  const href = raw.trim();
  if (!href) return { safe: false, reason: "empty" };
  if (URL_CONTROL.test(href)) return { safe: false, reason: "control" };
  if (URL_WHITESPACE.test(href)) return { safe: false, reason: "whitespace" };
  if (href.includes("\\")) return { safe: false, reason: "backslash" };
  if (href.startsWith("//")) return { safe: false, reason: "protocol_relative" };

  if (/^https?:\/\//iu.test(href)) {
    try {
      const parsed = new URL(href);
      if ((parsed.protocol !== "http:" && parsed.protocol !== "https:") || !parsed.hostname) {
        return { safe: false, reason: "invalid_url" };
      }
      return { safe: true, href, external: true };
    } catch {
      return { safe: false, reason: "invalid_url" };
    }
  }

  if (URL_SCHEME_PREFIX.test(href)) {
    return { safe: false, reason: "blocked_scheme" };
  }

  try {
    const parsed = new URL(href, "https://parlor.local");
    if (parsed.protocol !== "https:") {
      return { safe: false, reason: "blocked_scheme" };
    }
    return { safe: true, href, external: false };
  } catch {
    return { safe: false, reason: "invalid_url" };
  }
}

/* -------------------------------------------------------------------------- */
/*  6. Clipboard copy with fallback state machine                             */
/* -------------------------------------------------------------------------- */

export type ClipboardCopyState = "idle" | "copying" | "copied" | "fallback_copied" | "failed";
export type ClipboardCopyMethod = "clipboard" | "exec_command" | "none";

export type ClipboardCopyEvent =
  | { readonly type: "start" }
  | { readonly type: "clipboard_ok" }
  | { readonly type: "clipboard_error" }
  | { readonly type: "fallback_ok" }
  | { readonly type: "fallback_error" }
  | { readonly type: "reset" };

export function transitionClipboardCopyState(
  state: ClipboardCopyState,
  event: ClipboardCopyEvent,
): ClipboardCopyState {
  switch (event.type) {
    case "start":
      return "copying";
    case "clipboard_ok":
      return state === "copying" ? "copied" : state;
    case "clipboard_error":
      return state === "copying" ? "copying" : state;
    case "fallback_ok":
      return state === "copying" ? "fallback_copied" : state;
    case "fallback_error":
      return state === "copying" ? "failed" : state;
    case "reset":
      return "idle";
    default: {
      const exhaustive: never = event;
      return exhaustive;
    }
  }
}

export function isClipboardCopySuccess(state: ClipboardCopyState): boolean {
  return state === "copied" || state === "fallback_copied";
}

export interface ClipboardCopyResult {
  readonly ok: boolean;
  readonly method: ClipboardCopyMethod;
  readonly state: ClipboardCopyState;
}

export async function copyTextWithFallback(
  text: string,
  deps: {
    readonly clipboardWrite?: (value: string) => Promise<void>;
    readonly execCopy?: (value: string) => boolean;
  } = {},
): Promise<ClipboardCopyResult> {
  if (!text) {
    return { ok: false, method: "none", state: "failed" };
  }

  let state = transitionClipboardCopyState("idle", { type: "start" });

  if (deps.clipboardWrite) {
    try {
      await deps.clipboardWrite(text);
      state = transitionClipboardCopyState(state, { type: "clipboard_ok" });
      return { ok: true, method: "clipboard", state };
    } catch {
      state = transitionClipboardCopyState(state, { type: "clipboard_error" });
    }
  }

  if (deps.execCopy) {
    try {
      const copied = deps.execCopy(text);
      if (copied) {
        state = transitionClipboardCopyState(state, { type: "fallback_ok" });
        return { ok: true, method: "exec_command", state };
      }
    } catch {
      // Fallback failed silently and transitions to failed below.
    }
  }

  state = transitionClipboardCopyState(state, { type: "fallback_error" });
  return { ok: false, method: "none", state };
}
