/**
 * Pure domain helpers for Wave 204C (Direction C):
 * - Raycast/Linear-style shortcut grouping, platform modifier normalization, conflict-free dedupe & plain search.
 * - Tailscale/Grok Bot/1Password-style assistant setup wizard state machine, permission receipt grading & least-privilege check.
 * - Recovery drill step verification & false-pass boundary guards.
 *
 * No DOM, no React, no side effects. Zero engineering jargon in default user-facing strings.
 */

export type ShortcutPlatformKind = "mac" | "windows" | "linux" | "both";
export type ShortcutSceneId = "navigate" | "rooms" | "chat" | "assistants" | "approvals" | "focus";

export interface ShortcutBinding {
  readonly id: string;
  readonly scene: ShortcutSceneId;
  readonly keys: string;
  readonly description: string;
  readonly keywords?: readonly string[];
  readonly allowWhenTyping?: boolean;
}

export interface NormalizedShortcutBinding extends ShortcutBinding {
  readonly displayKeys: string;
  readonly canonicalKey: string;
}

export interface ShortcutSceneGroup {
  readonly id: ShortcutSceneId;
  readonly title: string;
  readonly items: readonly NormalizedShortcutBinding[];
}

export interface ShortcutConflict {
  readonly scene: ShortcutSceneId;
  readonly canonicalKey: string;
  readonly ids: readonly string[];
}

export const SHORTCUT_SCENE_ORDER: readonly ShortcutSceneId[] = [
  "navigate",
  "rooms",
  "chat",
  "assistants",
  "approvals",
  "focus",
];

export const SHORTCUT_SCENE_TITLES: Record<ShortcutSceneId, string> = {
  navigate: "常去的地方",
  rooms: "换房间",
  chat: "在房间里",
  assistants: "查找助手",
  approvals: "处理审批",
  focus: "在页面里移动",
};

/** Default user-facing jargon pattern: matches raw engineering abbreviations that should not leak into plain copy. */
export const PLAIN_COPY_JARGON_RE =
  /\b(?:XMTP|MLS|MCP|Webhook|Token|API|RPC|WebSocket|localStorage|IndexedDB|vault|ciphertext|payload|groupId)\b/iu;

export function hasPlainCopyJargon(text: string): boolean {
  return PLAIN_COPY_JARGON_RE.test(text);
}

export function normalizeShortcutPlatform(hint?: string | null): "mac" | "windows" | "linux" {
  const lower = (hint ?? "").trim().toLowerCase();
  if (/(mac|darwin|iphone|ipad|ipod|os x)/u.test(lower)) return "mac";
  if (/(win|windows|win32|win64)/u.test(lower)) return "windows";
  return "linux";
}

export function normalizeModifierKeys(rawKeys: string, platform: ShortcutPlatformKind): string {
  const cleaned = rawKeys.replace(/\s+/gu, " ").trim();
  if (!cleaned) return "";
  if (platform === "mac") {
    return cleaned
      .replace(/⌘\s*\/\s*Ctrl/gu, "⌘")
      .replace(/\bCmd\b/giu, "⌘")
      .replace(/\bCommand\b/giu, "⌘")
      .replace(/\bControl\b/giu, "⌃")
      .replace(/\bAlt\b/giu, "⌥")
      .replace(/\bOption\b/giu, "⌥")
      .replace(/\bShift\b/giu, "⇧")
      .replace(/\bEnter\b/giu, "↵")
      .replace(/\bEscape\b/giu, "Esc");
  }
  if (platform === "windows" || platform === "linux") {
    return cleaned
      .replace(/⌘\s*\/\s*Ctrl/gu, "Ctrl")
      .replace(/⌘/gu, "Ctrl")
      .replace(/\bCmd\b/giu, "Ctrl")
      .replace(/\bCommand\b/giu, "Ctrl")
      .replace(/⌥/gu, "Alt")
      .replace(/\bOption\b/giu, "Alt")
      .replace(/\bControl\b/giu, "Ctrl")
      .replace(/\bEscape\b/giu, "Esc");
  }
  return cleaned
    .replace(/\bCommand\b/giu, "⌘")
    .replace(/\bOption\b/giu, "Alt")
    .replace(/\bEscape\b/giu, "Esc");
}

export function canonicalizeShortcutKey(rawKeys: string): string {
  return rawKeys
    .normalize("NFKC")
    .toLowerCase()
    .replace(/⌘\s*\/\s*ctrl/gu, "mod")
    .replace(/⌘|\bcmd\b|\bcommand\b|\bctrl\b|\bcontrol\b/gu, "mod")
    .replace(/⌥|\bopt\b|\boption\b|\balt\b/gu, "alt")
    .replace(/⇧|\bshift\b/gu, "shift")
    .replace(/↵|\breturn\b/gu, "enter")
    .replace(/\bescape\b/gu, "esc")
    .replace(/\s+/gu, " ")
    .trim();
}

export function dedupeShortcutBindings(
  bindings: readonly ShortcutBinding[],
  platform: ShortcutPlatformKind = "both",
): { items: NormalizedShortcutBinding[]; conflicts: ShortcutConflict[] } {
  const seenKeyByScene = new Map<string, string>();
  const seenIds = new Set<string>();
  const conflictMap = new Map<string, { scene: ShortcutSceneId; canonicalKey: string; ids: string[] }>();
  const items: NormalizedShortcutBinding[] = [];

  for (const binding of bindings) {
    const id = binding.id.trim();
    const displayKeys = normalizeModifierKeys(binding.keys, platform);
    const canonicalKey = canonicalizeShortcutKey(binding.keys);
    if (!id || !canonicalKey) continue;
    if (seenIds.has(id)) continue;
    seenIds.add(id);

    const slot = `${binding.scene}\u0000${canonicalKey}`;
    const existingId = seenKeyByScene.get(slot);
    if (existingId) {
      const entry = conflictMap.get(slot) ?? { scene: binding.scene, canonicalKey, ids: [existingId] };
      entry.ids.push(id);
      conflictMap.set(slot, entry);
      continue;
    }

    seenKeyByScene.set(slot, id);
    items.push({ ...binding, id, displayKeys, canonicalKey });
  }

  return { items, conflicts: [...conflictMap.values()] };
}

function normalizeSearchNeedle(text: string): string {
  return text.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

export function groupAndFilterShortcuts(
  bindings: readonly ShortcutBinding[],
  rawQuery: string,
  platform: ShortcutPlatformKind = "both",
): { groups: ShortcutSceneGroup[]; totalMatched: number; conflicts: ShortcutConflict[] } {
  const { items, conflicts } = dedupeShortcutBindings(bindings, platform);
  const needle = normalizeSearchNeedle(rawQuery);
  const grouped = new Map<ShortcutSceneId, NormalizedShortcutBinding[]>();

  for (const scene of SHORTCUT_SCENE_ORDER) grouped.set(scene, []);

  for (const item of items) {
    if (needle) {
      const title = SHORTCUT_SCENE_TITLES[item.scene];
      const haystacks = [
        title,
        item.description,
        item.keys,
        item.displayKeys,
        item.canonicalKey,
        ...(item.keywords ?? []),
      ];
      if (!haystacks.some((part) => normalizeSearchNeedle(part).includes(needle))) continue;
    }
    grouped.get(item.scene)?.push(item);
  }

  const groups: ShortcutSceneGroup[] = [];
  let totalMatched = 0;
  for (const scene of SHORTCUT_SCENE_ORDER) {
    const sceneItems = grouped.get(scene) ?? [];
    if (sceneItems.length > 0) {
      groups.push({ id: scene, title: SHORTCUT_SCENE_TITLES[scene], items: sceneItems });
      totalMatched += sceneItems.length;
    }
  }

  return { groups, totalMatched, conflicts };
}

/* -------------------------------------------------------------------------- */
/*  Assistant setup wizard state machine (Tailscale / Grok Bot style)         */
/* -------------------------------------------------------------------------- */

export type SetupWizardStepId = "disconnected" | "copy_or_scan" | "awaiting_echo" | "ready";
export type SetupWizardTone = "neutral" | "amber" | "jade";

export interface SetupWizardSignals {
  readonly hasTargetRoom: boolean;
  readonly channelReady: boolean;
  readonly commandCopiedOrScanned: boolean;
  readonly pairingExpired: boolean;
  readonly echoReceived: boolean;
  readonly paused?: boolean;
  readonly isCloudClient?: boolean;
}

export interface SetupWizardStateView {
  readonly step: SetupWizardStepId;
  readonly stepIndex: 0 | 1 | 2 | 3;
  readonly tone: SetupWizardTone;
  readonly badgeLabel: string;
  readonly headline: string;
  readonly nextAction: string;
  readonly canCopy: boolean;
  readonly needsRefreshCode: boolean;
  readonly progressPercent: 0 | 33 | 66 | 100;
}

export function resolveSetupWizardState(signals: SetupWizardSignals): SetupWizardStateView {
  if (!signals.hasTargetRoom) {
    return {
      step: "disconnected",
      stepIndex: 0,
      tone: "neutral",
      badgeLabel: "未连接",
      headline: "先选一个要接入的房间",
      nextAction: "在顶部选择或新建一个房间后，就能生成专属接入说明。",
      canCopy: false,
      needsRefreshCode: false,
      progressPercent: 0,
    };
  }

  if (signals.echoReceived) {
    if (signals.paused) {
      return {
        step: "ready",
        stepIndex: 3,
        tone: "neutral",
        badgeLabel: "已暂停",
        headline: "助手已连接，但当前已暂停",
        nextAction: "需要它继续干活时，点击「恢复」即可。",
        canCopy: true,
        needsRefreshCode: false,
        progressPercent: 100,
      };
    }
    return {
      step: "ready",
      stepIndex: 3,
      tone: "jade",
      badgeLabel: "运行中",
      headline: "助手已就绪，可以开始协作",
      nextAction: "回到房间里 @ 它说一句你想做的事。",
      canCopy: true,
      needsRefreshCode: false,
      progressPercent: 100,
    };
  }

  if (signals.pairingExpired && !signals.isCloudClient) {
    return {
      step: "copy_or_scan",
      stepIndex: 1,
      tone: "amber",
      badgeLabel: "待授权",
      headline: "这次的配对码已过期",
      nextAction: "点一下重新生成，再复制发给助手。",
      canCopy: false,
      needsRefreshCode: true,
      progressPercent: 33,
    };
  }

  if (!signals.channelReady) {
    return {
      step: "disconnected",
      stepIndex: 0,
      tone: "neutral",
      badgeLabel: "准备中",
      headline: "正在准备安全接入信息",
      nextAction: "稍等两秒，准备好后就能一键复制。",
      canCopy: false,
      needsRefreshCode: false,
      progressPercent: 0,
    };
  }

  if (signals.commandCopiedOrScanned) {
    return {
      step: "awaiting_echo",
      stepIndex: 2,
      tone: "amber",
      badgeLabel: "待授权",
      headline: "正在等助手发回第一条报到消息",
      nextAction: signals.isCloudClient
        ? "在云端助手里执行后，回到这里确认它的入房申请。"
        : "打开你的助手窗口粘贴发送，连上后这里会自动亮绿灯。",
      canCopy: true,
      needsRefreshCode: false,
      progressPercent: 66,
    };
  }

  return {
    step: "copy_or_scan",
    stepIndex: 1,
    tone: "neutral",
    badgeLabel: "待接入",
    headline: signals.isCloudClient ? "复制云端说明或扫码发起连接" : "复制一段话发给你的助手",
    nextAction: signals.isCloudClient
      ? "只生成一次性的邀请信息，随时可以暂停或吊销。"
      : "不需要手动敲命令，把提示词贴给助手即可。",
    canCopy: true,
    needsRefreshCode: false,
    progressPercent: 33,
  };
}

export function canTransitionSetupStep(from: SetupWizardStepId, to: SetupWizardStepId): boolean {
  if (from === to) return true;
  const allowed: Record<SetupWizardStepId, readonly SetupWizardStepId[]> = {
    disconnected: ["copy_or_scan"],
    copy_or_scan: ["disconnected", "awaiting_echo", "ready"],
    awaiting_echo: ["copy_or_scan", "ready", "disconnected"],
    ready: ["disconnected", "copy_or_scan"],
  };
  return allowed[from].includes(to);
}

/* -------------------------------------------------------------------------- */
/*  Permission receipt plain-language summary & least-privilege check         */
/* -------------------------------------------------------------------------- */

export type AssistantScopeId = "read" | "write" | "tasks" | "approvals";
export type PermissionRiskGrade = "minimal" | "standard" | "elevated";

export interface PermissionReceiptSummary {
  readonly scopes: readonly AssistantScopeId[];
  readonly grade: PermissionRiskGrade;
  readonly badgeLabel: string;
  readonly tone: "jade" | "amber" | "danger";
  readonly canRead: boolean;
  readonly canSpeak: boolean;
  readonly canManageTasks: boolean;
  readonly canApproveOthers: boolean;
  readonly leastPrivilege: boolean;
  readonly warning: string | null;
  readonly bullets: readonly string[];
}

const VALID_SCOPES: readonly AssistantScopeId[] = ["read", "write", "tasks", "approvals"];

const SCOPE_PLAIN_LABELS: Record<AssistantScopeId, string> = {
  read: "看得到这个房间的普通消息",
  write: "能在房间里发言和回复你",
  tasks: "能帮忙登记和更新任务进度",
  approvals: "能代你发起或处理审批申请",
};

export function normalizeScopes(rawScopes: readonly string[]): AssistantScopeId[] {
  const unique = new Set<AssistantScopeId>();
  for (const raw of rawScopes) {
    const cleaned = raw.trim().toLowerCase() as AssistantScopeId;
    if (VALID_SCOPES.includes(cleaned)) unique.add(cleaned);
  }
  return VALID_SCOPES.filter((scope) => unique.has(scope));
}

export function summarizePermissionReceipt(
  rawScopes: readonly string[],
  options: { encryptedRoom?: boolean; cloudClient?: boolean } = {},
): PermissionReceiptSummary {
  const scopes = normalizeScopes(rawScopes);
  const encrypted = Boolean(options.encryptedRoom);
  const cloud = Boolean(options.cloudClient);
  const canRead = scopes.includes("read");
  const canSpeak = scopes.includes("write");
  const canManageTasks = scopes.includes("tasks");
  const canApproveOthers = scopes.includes("approvals");

  let grade: PermissionRiskGrade = "minimal";
  if (canApproveOthers) grade = "elevated";
  else if (canSpeak || canManageTasks) grade = "standard";

  const leastPrivilege = !canApproveOthers && !(cloud && encrypted && canRead);

  const badgeLabel = grade === "elevated"
    ? "含审批权限"
    : grade === "standard"
      ? "常规协作权限"
      : scopes.length === 0
        ? "无操作权限"
        : "仅查看";

  const tone: "jade" | "amber" | "danger" = grade === "elevated"
    ? "danger"
    : grade === "standard"
      ? "amber"
      : "jade";

  const warning = canApproveOthers
    ? "已开启审批权限：建议只在你完全信任且需要代办时开启，不用时可随时取消。"
    : cloud && encrypted
      ? "加密房内容只留在你的电脑里，云端助手看不到加密正文。"
      : null;

  const bullets = scopes.length > 0
    ? scopes.map((scope) => SCOPE_PLAIN_LABELS[scope])
    : ["当前未勾选任何权限，助手连上后什么也做不了。"];

  return {
    scopes,
    grade,
    badgeLabel,
    tone,
    canRead,
    canSpeak,
    canManageTasks,
    canApproveOthers,
    leastPrivilege,
    warning,
    bullets,
  };
}

/* -------------------------------------------------------------------------- */
/*  Recovery drill validation & anti-false-pass guards (1Password style)      */
/* -------------------------------------------------------------------------- */

export type DrillStepKey = "saved" | "tried" | "family";

export interface RecoveryDrillInput {
  readonly saved: boolean;
  readonly tried: boolean;
  readonly family: boolean;
  readonly passedAtMs?: number | null;
  readonly nowMs?: number;
  readonly maxClockSkewMs?: number;
}

export interface RecoveryDrillValidation {
  readonly valid: boolean;
  readonly passed: boolean;
  readonly effectiveSaved: boolean;
  readonly effectiveTried: boolean;
  readonly effectiveFamily: boolean;
  readonly completedSteps: 0 | 1 | 2 | 3;
  readonly blockedReason: string | null;
  readonly nextStep: DrillStepKey | "done";
  readonly sanitizedPassedAtMs: number | null;
}

const DEFAULT_MAX_SKEW_MS = 5 * 60 * 1000;

export function sanitizePassedTimestamp(
  rawMs: number | null | undefined,
  nowMs: number,
  maxSkewMs = DEFAULT_MAX_SKEW_MS,
): number | null {
  if (rawMs === null || rawMs === undefined) return null;
  if (!Number.isFinite(rawMs) || rawMs <= 0) return null;
  if (!Number.isFinite(nowMs) || nowMs <= 0) return null;
  const skew = Number.isFinite(maxSkewMs) && maxSkewMs >= 0 ? maxSkewMs : DEFAULT_MAX_SKEW_MS;
  if (rawMs > nowMs + skew) return null;
  const floored = Math.floor(rawMs);
  return floored > 0 ? floored : null;
}

export function validateRecoveryDrill(input: RecoveryDrillInput): RecoveryDrillValidation {
  const effectiveSaved = Boolean(input.saved);
  const effectiveTried = effectiveSaved && Boolean(input.tried);
  const effectiveFamily = effectiveTried && Boolean(input.family);
  const rawNow = input.nowMs ?? Date.now();
  const sanitizedPassedAtMs = sanitizePassedTimestamp(input.passedAtMs, rawNow, input.maxClockSkewMs);

  let blockedReason: string | null = null;
  if (!effectiveSaved && (input.tried || input.family)) {
    blockedReason = "需要先完成第 ① 步（写下来并保存），才能记录后续演练结果。";
  } else if (!effectiveTried && input.family) {
    blockedReason = "需要先完成第 ② 步（亲自试一次能否打开），才能盖章通过。";
  }

  const completedSteps = (effectiveFamily ? 3 : effectiveTried ? 2 : effectiveSaved ? 1 : 0) as 0 | 1 | 2 | 3;
  const nextStep: DrillStepKey | "done" = !effectiveSaved
    ? "saved"
    : !effectiveTried
      ? "tried"
      : !effectiveFamily
        ? "family"
        : "done";

  const passed = effectiveFamily && sanitizedPassedAtMs !== null;
  const valid = blockedReason === null;

  return {
    valid,
    passed,
    effectiveSaved,
    effectiveTried,
    effectiveFamily,
    completedSteps,
    blockedReason,
    nextStep,
    sanitizedPassedAtMs,
  };
}

import {
  formatCopyStatusLabel,
  hasForbiddenTechnicalJargon,
  type CopyFeedbackState,
} from "../../domain/streamingMarkdownAndComposerUx";

export function nextAllowedDrillStep(current: Pick<RecoveryDrillInput, "saved" | "tried" | "family">): DrillStepKey | "done" {
  if (!current.saved) return "saved";
  if (!current.tried) return "tried";
  if (!current.family) return "family";
  return "done";
}

export function isSafePlainRecoveryCopy(text: string): boolean {
  return !hasPlainCopyJargon(text) && !hasForbiddenTechnicalJargon(text);
}

export function describeSetupCopyState(state: CopyFeedbackState, defaultLabel = "复制接入说明"): string {
  return formatCopyStatusLabel(state, defaultLabel);
}
