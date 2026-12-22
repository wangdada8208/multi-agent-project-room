/**
 * Wave 210C — 外部标杆纯领域模块（零 React / DOM / IO 依赖）：
 * 1. Cursor / Claude Code 2026：活面包屑排序折叠 + 中途纠偏草稿拼装（防重复 @、加密锁定 fail-closed）
 * 2. Linear / Claude Code Review 2026：2x2 影响面 × 可逆性自主权分级（高风险/不可逆/未知输入强制人工拍板）
 * 3. Signal / Tailscale / 1Password 2026：状态驱动的端到端安心验证与「换锁换钥匙」白话自愈引导
 */

export type BreadcrumbWorkState = "working" | "blocked" | "needs_review" | "idle";

export interface BreadcrumbInput {
  readonly seatId: string;
  readonly seatName?: string | null;
  readonly workState?: unknown;
  readonly stepSummary?: string | null;
  readonly updatedAt?: string | number | null;
}

export interface LivingBreadcrumbItem {
  readonly seatId: string;
  readonly seatName: string;
  readonly workState: BreadcrumbWorkState;
  readonly stateLabel: string;
  readonly actionHint: string;
  readonly summary: string;
  readonly elapsedLabel: string;
  readonly updatedAtMs: number;
  readonly canSteer: boolean;
  readonly priority: number;
}

export interface LivingBreadcrumbSummary {
  readonly visible: readonly LivingBreadcrumbItem[];
  readonly hiddenCount: number;
  readonly totalCount: number;
  readonly headline: string;
  readonly steeringHint: string;
  readonly locked: boolean;
  readonly countsByState: Readonly<Record<BreadcrumbWorkState, number>>;
}

export type SteeringActionKind = "steer" | "pause" | "continue" | "retry" | "review";

export interface SteeringDraftInput {
  readonly assistantName: string;
  readonly action?: SteeringActionKind;
  readonly existingDraft?: string | null;
  readonly hint?: string | null;
}

export type ActionImpactScope =
  | "local_readonly"
  | "room_internal"
  | "external_shared"
  | "account_billing";

export type ActionReversibility =
  | "reversible"
  | "hard_to_undo"
  | "irreversible";

export type AutonomyTier =
  | "auto_quiet"
  | "auto_notify"
  | "ask_first"
  | "strict_confirm";

export interface AutonomyDecisionInput {
  readonly impact: unknown;
  readonly reversibility: unknown;
  readonly confidence?: number | null;
  readonly affectsOtherPeople?: boolean;
  readonly explicitSensitive?: boolean;
}

export interface AutonomyDecision {
  readonly tier: AutonomyTier;
  readonly requiresHumanApproval: boolean;
  readonly requiresSoloConfirmation: boolean;
  readonly badgeLabel: string;
  readonly title: string;
  readonly explanation: string;
  readonly consequenceHint: string;
  readonly tone: "ok" | "neutral" | "attn" | "danger";
}

export interface AutonomyMatrixRow {
  readonly id: string;
  readonly impactLabel: string;
  readonly reversibilityLabel: string;
  readonly tier: AutonomyTier;
  readonly badgeLabel: string;
  readonly title: string;
  readonly summary: string;
  readonly example: string;
  readonly tone: "ok" | "neutral" | "attn" | "danger";
}

export type TrustLockState =
  | "verified"
  | "connecting"
  | "locked"
  | "key_changed"
  | "recovery_needed";

export interface TrustLockInput {
  readonly encrypted: boolean;
  readonly ready?: boolean;
  readonly connecting?: boolean;
  readonly keyChanged?: boolean;
  readonly vaultMissing?: boolean;
  readonly memberCount?: number | null;
  readonly changedMemberName?: string | null;
  readonly hasBackupDrill?: boolean;
}

export interface TrustRecoveryStep {
  readonly step: 1 | 2 | 3;
  readonly title: string;
  readonly detail: string;
  readonly done?: boolean;
}

export interface EncryptionReassuranceModel {
  readonly state: TrustLockState;
  readonly tone: "ok" | "neutral" | "attn";
  readonly badgeLabel: string;
  readonly headline: string;
  readonly metaphor: string;
  readonly detail: string;
  readonly memberNote: string;
  readonly primaryActionLabel: string;
  readonly calmFooter: string;
  readonly recoverySteps: readonly TrustRecoveryStep[];
}

export const LOCKED_BREADCRUMB_PLACEHOLDER = "解锁后查看进展";

const MAX_SAFE_ID_LEN = 128;
const MAX_SAFE_NAME_LEN = 48;
const MAX_SAFE_SUMMARY_LEN = 96;
const MAX_VISIBLE_CLAMP_MIN = 1;
const MAX_VISIBLE_CLAMP_MAX = 6;
const DEFAULT_MAX_VISIBLE = 2;

const CONTROL_AND_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/gu;
const MULTI_SPACE_RE = /\s+/gu;
const HEX_FINGERPRINT_RE = /0x[0-9a-f]{8,}|\b[0-9a-f]{24,}\b/giu;
const FORBIDDEN_JARGON_RE = /\b(?:xmtp|mcp|sha-?256|ecdsa|ed25519|mls|jwt|oauth|pkcs|fingerprint|token)\b|0x[0-9a-f]{8,}|\b[0-9a-f]{24,}\b|-----begin\s/iu;
const FORBIDDEN_PROTOTYPE_KEYS = new Set(["__proto__", "constructor", "prototype"]);

const BREADCRUMB_PRIORITY: Readonly<Record<BreadcrumbWorkState, number>> = {
  blocked: 0,
  needs_review: 1,
  working: 2,
  idle: 3,
};

const BREADCRUMB_STATE_LABEL: Readonly<Record<BreadcrumbWorkState, string>> = {
  blocked: "卡住了",
  needs_review: "等你验收",
  working: "正在处理",
  idle: "待命中",
};

const BREADCRUMB_ACTION_HINT: Readonly<Record<BreadcrumbWorkState, string>> = {
  blocked: "点一下插话帮它绕开卡点",
  needs_review: "点一下核对成果并决定下一步",
  working: "干活中也能顺手插话调方向",
  idle: "随时可以继续派活",
};

const STEERING_ACTION_PHRASE: Readonly<Record<SteeringActionKind, string>> = {
  steer: "",
  pause: "先暂停一下，我想调整方向：",
  continue: "继续刚才那一步。",
  retry: "请重试这一步，刚才停在哪就从哪继续。",
  review: "结果我看过了，补充一点意见：",
};

const AUTONOMY_RANK: Readonly<Record<AutonomyTier, number>> = {
  strict_confirm: 0,
  ask_first: 1,
  auto_notify: 2,
  auto_quiet: 3,
};

export const AUTONOMY_MATRIX_ROWS: readonly AutonomyMatrixRow[] = [
  {
    id: "readonly-reversible",
    impactLabel: "只读 · 自己可见",
    reversibilityLabel: "可随时撤回",
    tier: "auto_quiet",
    badgeLabel: "自动完成",
    title: "只读可放心自动做",
    summary: "只做查阅、汇总与整理，不发消息也不改外部资料，完成后留一条安静记录。",
    example: "例：汇总今日待办、整理会议纪要草稿",
    tone: "ok",
  },
  {
    id: "internal-reversible",
    impactLabel: "房内协作",
    reversibilityLabel: "容易撤回",
    tier: "auto_notify",
    badgeLabel: "完成后提醒",
    title: "房内整理先做再告诉你",
    summary: "只在当前房间内整理清单或起草建议，你可以随时修改、打回或撤回。",
    example: "例：更新核对清单草稿、补充讨论摘要",
    tone: "neutral",
  },
  {
    id: "external-or-hard",
    impactLabel: "会影响外部",
    reversibilityLabel: "不太好撤回",
    tier: "ask_first",
    badgeLabel: "动手前先问我",
    title: "涉及外部影响先等你拍板",
    summary: "只要可能发邮件、改日程或影响他人，助手会先停下并说明后果，等你点同意。",
    example: "例：发送邮件回复、邀请新成员入房",
    tone: "attn",
  },
  {
    id: "irreversible-sensitive",
    impactLabel: "高敏感 / 账单",
    reversibilityLabel: "不可撤销",
    tier: "strict_confirm",
    badgeLabel: "逐条确认",
    title: "不可撤销操作必须逐条拍板",
    summary: "不支持批量跳过；每一条都要单独看清影响范围后，再由你亲手确认。",
    example: "例：移除成员权限、重设这台设备的房间锁",
    tone: "danger",
  },
] as const;

export function stripControlAndBidiChars(value: unknown): string {
  if (typeof value !== "string") return "";
  return value
    .replace(CONTROL_AND_BIDI_RE, " ")
    .replace(MULTI_SPACE_RE, " ")
    .trim();
}

export function truncateGraphemes(text: string, maxLen: number): string {
  const limit = Number.isFinite(maxLen) ? Math.max(1, Math.floor(maxLen)) : MAX_SAFE_SUMMARY_LEN;
  const chars = Array.from(text);
  if (chars.length <= limit) return text;
  if (limit <= 1) return "…";
  return `${chars.slice(0, limit - 1).join("")}…`;
}

export function redactTechnicalIdentifier(value: unknown): string {
  const cleaned = stripControlAndBidiChars(value);
  if (!cleaned) return "未登记";
  if (HEX_FINGERPRINT_RE.test(cleaned)) {
    HEX_FINGERPRINT_RE.lastIndex = 0;
    return "已核对";
  }
  return truncateGraphemes(cleaned, 24);
}

export function sanitizeSteeringLabel(
  value: unknown,
  fallback: string,
  maxLen = MAX_SAFE_NAME_LEN,
): string {
  const safeFallback = stripControlAndBidiChars(fallback) || "未命名";
  const cleaned = stripControlAndBidiChars(value)
    .replace(HEX_FINGERPRINT_RE, "")
    .replace(MULTI_SPACE_RE, " ")
    .trim();
  if (!cleaned) return truncateGraphemes(safeFallback, maxLen);
  return truncateGraphemes(cleaned, maxLen);
}

export function isPlainLanguageSafe(text: unknown): boolean {
  if (typeof text !== "string") return true;
  return !FORBIDDEN_JARGON_RE.test(text);
}

export function normalizeBreadcrumbState(value: unknown): BreadcrumbWorkState {
  if (value === "blocked") return "blocked";
  if (value === "needs_review" || value === "review") return "needs_review";
  if (value === "working" || value === "running" || value === "in_progress") return "working";
  return "idle";
}

function parseTimestampMs(value: string | number | null | undefined): number {
  if (typeof value === "number") {
    return Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0;
  }
  if (typeof value === "string" && value.trim()) {
    const parsed = Date.parse(value);
    return Number.isFinite(parsed) && parsed >= 0 ? Math.floor(parsed) : 0;
  }
  return 0;
}

export function formatElapsedPlain(
  updatedAt: string | number | null | undefined,
  nowMs: number,
): string {
  const safeNow = Number.isFinite(nowMs) && nowMs > 0 ? Math.floor(nowMs) : 0;
  const ts = parseTimestampMs(updatedAt);
  if (ts === 0 || safeNow === 0) return "";
  const deltaMs = Math.max(0, safeNow - ts);
  const minutes = Math.floor(deltaMs / 60_000);
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  return `${Math.min(days, 99)} 天前`;
}

function normalizeSeatId(raw: unknown): string {
  const cleaned = stripControlAndBidiChars(raw);
  if (!cleaned || FORBIDDEN_PROTOTYPE_KEYS.has(cleaned.toLowerCase())) return "";
  return truncateGraphemes(cleaned, MAX_SAFE_ID_LEN);
}

function compareBreadcrumbs(a: LivingBreadcrumbItem, b: LivingBreadcrumbItem): number {
  if (a.priority !== b.priority) return a.priority - b.priority;
  if (a.updatedAtMs !== b.updatedAtMs) return b.updatedAtMs - a.updatedAtMs;
  if (a.seatId < b.seatId) return -1;
  if (a.seatId > b.seatId) return 1;
  return 0;
}

export function shouldOfferMidTaskSteering(state: BreadcrumbWorkState): boolean {
  return state === "working" || state === "blocked" || state === "needs_review";
}

export function buildLivingBreadcrumbs(
  inputs: readonly BreadcrumbInput[],
  options: { readonly locked?: boolean; readonly maxVisible?: number; readonly nowMs?: number } = {},
): LivingBreadcrumbSummary {
  const locked = Boolean(options.locked);
  const rawMax = typeof options.maxVisible === "number" && Number.isFinite(options.maxVisible)
    ? Math.floor(options.maxVisible)
    : DEFAULT_MAX_VISIBLE;
  const maxVisible = Math.min(MAX_VISIBLE_CLAMP_MAX, Math.max(MAX_VISIBLE_CLAMP_MIN, rawMax));
  const nowMs = typeof options.nowMs === "number" ? options.nowMs : Date.now();

  const deduped = new Map<string, LivingBreadcrumbItem>();

  for (const input of inputs) {
    if (!input || typeof input !== "object") continue;
    const seatId = normalizeSeatId(input.seatId);
    if (!seatId) continue;

    const workState = normalizeBreadcrumbState(input.workState);
    const priority = BREADCRUMB_PRIORITY[workState];
    const updatedAtMs = locked ? 0 : parseTimestampMs(input.updatedAt);
    const seatName = sanitizeSteeringLabel(input.seatName, "未命名助手", MAX_SAFE_NAME_LEN);
    const rawSummary = locked
      ? LOCKED_BREADCRUMB_PLACEHOLDER
      : sanitizeSteeringLabel(input.stepSummary, BREADCRUMB_STATE_LABEL[workState], MAX_SAFE_SUMMARY_LEN);
    const elapsedLabel = locked ? "" : formatElapsedPlain(input.updatedAt, nowMs);

    const candidate: LivingBreadcrumbItem = {
      seatId,
      seatName,
      workState,
      stateLabel: BREADCRUMB_STATE_LABEL[workState],
      actionHint: locked ? "输入口令解锁后可查看详情与插话纠偏" : BREADCRUMB_ACTION_HINT[workState],
      summary: rawSummary,
      elapsedLabel,
      updatedAtMs,
      canSteer: !locked && shouldOfferMidTaskSteering(workState),
      priority,
    };

    const existing = deduped.get(seatId);
    if (!existing || compareBreadcrumbs(candidate, existing) < 0) {
      deduped.set(seatId, candidate);
    }
  }

  const ordered = [...deduped.values()].sort(compareBreadcrumbs);
  const counts: Record<BreadcrumbWorkState, number> = {
    working: 0,
    blocked: 0,
    needs_review: 0,
    idle: 0,
  };
  for (const item of ordered) {
    counts[item.workState] += 1;
  }

  const visible = ordered.slice(0, maxVisible);
  const hiddenCount = Math.max(0, ordered.length - visible.length);

  let headline = "目前没有正在忙碌的助手";
  if (counts.blocked > 0) {
    headline = `${counts.blocked} 位助手卡住了，等你插话指路`;
  } else if (counts.needs_review > 0) {
    headline = `${counts.needs_review} 位助手等你验收成果`;
  } else if (counts.working > 0) {
    headline = `${counts.working} 位助手正在推进，随时可中途调方向`;
  } else if (ordered.length > 0) {
    headline = `${ordered.length} 位助手待命中`;
  }

  const steeringHint = locked
    ? "房间已上锁，解锁后才会显示助手的实时进展"
    : ordered.some((item) => item.canSteer)
      ? "点任意助手即可带入 @助手 中途调整方向，不打断主对话"
      : "直接发消息或输入 @ 就能开始派活";

  return {
    visible,
    hiddenCount,
    totalCount: ordered.length,
    headline,
    steeringHint,
    locked,
    countsByState: counts,
  };
}

export function steeringAriaLabel(item: LivingBreadcrumbItem): string {
  const parts = [`${item.seatName} ${item.stateLabel}`, item.summary];
  if (item.elapsedLabel) parts.push(item.elapsedLabel);
  parts.push(item.actionHint);
  return parts.join("，");
}

function escapeRegExp(literal: string): string {
  return literal.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
}

export function buildMidTaskSteeringDraft(input: SteeringDraftInput): string {
  const cleanName = sanitizeSteeringLabel(input.assistantName, "", MAX_SAFE_NAME_LEN).replace(/^@+/u, "").trim();
  const action = input.action ?? "steer";
  const phrase = stripControlAndBidiChars(input.hint) || STEERING_ACTION_PHRASE[action];
  const existing = typeof input.existingDraft === "string"
    ? input.existingDraft
      .replace(/\r\n?/gu, "\n")
      .replace(/[\u0000-\u0009\u000b-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/gu, " ")
      .split("\n")
      .map((line) => line.replace(/[ \t]+/gu, " ").trim())
      .filter(Boolean)
      .join("\n")
    : "";

  if (!cleanName) {
    if (phrase && existing) {
      return existing.includes(phrase) ? existing : `${phrase}\n${existing}`;
    }
    return existing || phrase;
  }

  const mentionToken = `@${cleanName}`;
  const mentionPrefixRe = new RegExp(`^@${escapeRegExp(cleanName)}(?:\\s+|$)`, "iu");
  const normalizedBase = phrase ? `${mentionToken} ${phrase}` : `${mentionToken} `;

  if (!existing) {
    return normalizedBase;
  }

  const existingHasMention = mentionPrefixRe.test(existing);
  const existingBody = existingHasMention ? existing.replace(mentionPrefixRe, "").trim() : existing;

  if (!phrase) {
    return existingBody ? `${mentionToken} ${existingBody}` : `${mentionToken} `;
  }

  if (existingBody.startsWith(phrase)) {
    return `${mentionToken} ${existingBody}`;
  }

  if (!existingBody) {
    return `${mentionToken} ${phrase}`;
  }

  return `${mentionToken} ${phrase}\n${existingBody}`;
}

function isKnownImpact(value: unknown): value is ActionImpactScope {
  return (
    value === "local_readonly"
    || value === "room_internal"
    || value === "external_shared"
    || value === "account_billing"
  );
}

function isKnownReversibility(value: unknown): value is ActionReversibility {
  return value === "reversible" || value === "hard_to_undo" || value === "irreversible";
}

function normalizeConfidence(value: number | null | undefined): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0.5;
  return Math.min(1, Math.max(0, value));
}

export function classifyAutonomyDecision(input: AutonomyDecisionInput): AutonomyDecision {
  const confidence = normalizeConfidence(input.confidence);
  const impactKnown = isKnownImpact(input.impact);
  const revKnown = isKnownReversibility(input.reversibility);
  const impact: ActionImpactScope = impactKnown ? input.impact : "external_shared";
  const rev: ActionReversibility = revKnown ? input.reversibility : "hard_to_undo";
  const explicitSensitive = Boolean(input.explicitSensitive);
  const affectsOthers = Boolean(input.affectsOtherPeople);

  if (explicitSensitive || rev === "irreversible" || impact === "account_billing") {
    return {
      tier: "strict_confirm",
      requiresHumanApproval: true,
      requiresSoloConfirmation: true,
      badgeLabel: "逐条确认",
      title: "不可撤销操作必须逐条拍板",
      explanation: "这一步影响重大或无法撤回，助手不会擅自执行，也不会混入批量同意。",
      consequenceHint: "请先看清影响对象与结果，再单独点确认。",
      tone: "danger",
    };
  }

  if (
    !impactKnown
    || !revKnown
    || impact === "external_shared"
    || rev === "hard_to_undo"
    || affectsOthers
    || confidence < 0.5
  ) {
    return {
      tier: "ask_first",
      requiresHumanApproval: true,
      requiresSoloConfirmation: false,
      badgeLabel: "动手前先问我",
      title: "涉及外部影响，动手前先等你拍板",
      explanation: !impactKnown || !revKnown
        ? "系统暂时无法判断影响范围，默认交给你来决定，绝不盲目自动执行。"
        : confidence < 0.5
          ? "助手对这一步把握不高，先停下来把方案和影响给你看。"
          : "这一步可能影响外部或房间里的其他人，确认后再执行更安心。",
      consequenceHint: "同意前不会对外发送任何内容或更改他人权限。",
      tone: "attn",
    };
  }

  if (impact === "local_readonly" && rev === "reversible" && confidence >= 0.7) {
    return {
      tier: "auto_quiet",
      requiresHumanApproval: false,
      requiresSoloConfirmation: false,
      badgeLabel: "自动完成",
      title: "只读可放心自动做",
      explanation: "只做查阅与整理，不会对外发送或覆盖内容，完成后自动留下一条安静记录。",
      consequenceHint: "可放心免打扰；你随时能在活动记录里查看。",
      tone: "ok",
    };
  }

  return {
    tier: "auto_notify",
    requiresHumanApproval: false,
    requiresSoloConfirmation: false,
    badgeLabel: "完成后提醒",
    title: "可先在房内整理并提醒你",
    explanation: "动作范围留在当前房间且容易撤回，助手完成后会提醒你复核。",
    consequenceHint: "如果不满意，可以随时撤回或直接打回重做。",
    tone: "neutral",
  };
}

export function summarizeAutonomyMatrix(): readonly AutonomyMatrixRow[] {
  return AUTONOMY_MATRIX_ROWS;
}

export function evaluateRoutineAutonomy(
  mode: "execute" | "monitor",
  maxRunsPerDay: number,
): AutonomyDecision {
  const safeRuns = Number.isFinite(maxRunsPerDay) ? Math.max(1, Math.min(24, Math.floor(maxRunsPerDay))) : 1;
  if (mode === "monitor") {
    return classifyAutonomyDecision({
      impact: "local_readonly",
      reversibility: "reversible",
      confidence: 0.9,
      affectsOtherPeople: false,
    });
  }
  return classifyAutonomyDecision({
    impact: safeRuns >= 6 ? "external_shared" : "room_internal",
    reversibility: safeRuns >= 6 ? "hard_to_undo" : "reversible",
    confidence: safeRuns >= 6 ? 0.65 : 0.85,
    affectsOtherPeople: safeRuns >= 6,
  });
}

export function sortDecisionsByApprovalUrgency<T extends { readonly tier: AutonomyTier }>(
  items: readonly T[],
): T[] {
  return [...items].sort((a, b) => AUTONOMY_RANK[a.tier] - AUTONOMY_RANK[b.tier]);
}

export function deriveTrustLockState(input: TrustLockInput): TrustLockState {
  if (!input.encrypted) return "verified";
  if (input.keyChanged) return "key_changed";
  if (input.connecting) return "connecting";
  if (input.vaultMissing) return "recovery_needed";
  if (!input.ready) return "locked";
  if (input.hasBackupDrill === false) return "recovery_needed";
  return "verified";
}

export function buildKeyRotationHealingSteps(state: TrustLockState): readonly TrustRecoveryStep[] {
  if (state === "key_changed") {
    return [
      { step: 1, title: "先确认对方是不是换了手机或重装", detail: "如果只是换设备，就像换了一把新锁和新钥匙，属于正常变化。" },
      { step: 2, title: "核对房间里的成员名单", detail: "打开「成员」确认没有陌生人加入，不需要去背一长串数字编号。" },
      { step: 3, title: "放心继续对话", detail: "核对无误后直接发消息即可，之后的新内容仍受端到端锁保护。" },
    ];
  }
  if (state === "recovery_needed") {
    return [
      { step: 1, title: "把口令备在只有你知道的地方", detail: "平台看不见你的口令，提前备份才能在换电脑时顺利开锁。" },
      { step: 2, title: "顺手做一次恢复小演练", detail: "在设置里试一遍解锁，确认自己记得住口令，不丢失任何内容。" },
      { step: 3, title: "换设备时用同一口令打开", detail: "新设备解锁后就能继续接收加密消息，无需重新建房。" },
    ];
  }
  if (state === "locked") {
    return [
      { step: 1, title: "输入这台设备的房间口令", detail: "口令只在本机用于开锁，不会上传到任何服务器。" },
      { step: 2, title: "如果忘了口令，先检查其他设备", detail: "旧聊天仍安全保存在已解锁的设备上，切勿盲目点重设。" },
      { step: 3, title: "确实无法找回时再重设新锁", detail: "重设后新消息照常保护，只是本机旧内容无法再解开。" },
    ];
  }
  return [
    { step: 1, title: "平时什么都不用记", detail: "系统默默核对锁状态，有异常变化才会轻轻提醒你。", done: true },
    { step: 2, title: "只有房内成员能解开", detail: "对话和附件先在你设备里上锁，平台服务器只能帮你转发。", done: true },
    { step: 3, title: "换机时按提示核对即可", detail: "如果某位成员换了新锁和新钥匙，这里会出现白话指引。", done: true },
  ];
}

export function buildEncryptionReassurance(input: TrustLockInput): EncryptionReassuranceModel {
  const state = deriveTrustLockState(input);
  const count = typeof input.memberCount === "number" && Number.isFinite(input.memberCount) && input.memberCount > 0
    ? Math.floor(input.memberCount)
    : 0;
  const memberNote = count > 0
    ? `当前只有房内这 ${count} 位成员能解开消息`
    : "只有房间里的成员能解开消息";
  const changedWho = sanitizeSteeringLabel(input.changedMemberName, "一位成员", 32);

  if (state === "key_changed") {
    return {
      state,
      tone: "attn",
      badgeLabel: "换了新钥匙",
      headline: `${changedWho}换了新锁和新钥匙`,
      metaphor: "就像换新手机或重装应用后换了一把新锁和新钥匙，不需要看懂复杂编号。",
      detail: "先花几秒确认对方确实换了设备，再继续对话就能安心保持端到端保护。",
      memberNote,
      primaryActionLabel: "去核对成员",
      calmFooter: "平台始终看不见聊天内容，也不保存你的口令。",
      recoverySteps: buildKeyRotationHealingSteps(state),
    };
  }

  if (state === "connecting") {
    return {
      state,
      tone: "neutral",
      badgeLabel: "核对中",
      headline: "正在确认这间房的锁状态",
      metaphor: "就像进门前轻拉一下门把手确认反锁。",
      detail: "核对完成前，消息依然全程保持加密保护，不会明文传给服务器。",
      memberNote,
      primaryActionLabel: "稍等片刻",
      calmFooter: "通常几秒内就会自动完成核对。",
      recoverySteps: buildKeyRotationHealingSteps(state),
    };
  }

  if (state === "locked") {
    return {
      state,
      tone: "attn",
      badgeLabel: "已上锁",
      headline: "这台设备暂时锁着房间",
      metaphor: "就像合上的日记本，内容安全待在里面。",
      detail: "输入你的口令后，只有这台设备会解开内容；服务器依然看不见正文。",
      memberNote,
      primaryActionLabel: "输入口令解锁",
      calmFooter: "离开座位时随时可以再锁上。",
      recoverySteps: buildKeyRotationHealingSteps(state),
    };
  }

  if (state === "recovery_needed") {
    return {
      state,
      tone: "attn",
      badgeLabel: "待备好钥匙",
      headline: "换机前先备好你的开锁口令",
      metaphor: "就像给家门多备一把备用钥匙，平时用不到，换手机时最安心。",
      detail: "平台无法替你找回忘记的口令，先做一次恢复小演练，换设备时更从容。",
      memberNote,
      primaryActionLabel: "去做恢复演练",
      calmFooter: "口令只留在你自己手里，绝不会上传。",
      recoverySteps: buildKeyRotationHealingSteps(state),
    };
  }

  return {
    state: "verified",
    tone: "ok",
    badgeLabel: "已加密核对",
    headline: "已加密核对 · 只有房内成员能看",
    metaphor: "日常无需操心复杂编号，只有在换锁换钥匙时才会提醒你。",
    detail: "消息和附件都在你和成员的设备上直接解开，服务器只负责安全传递。",
    memberNote,
    primaryActionLabel: "已安心保护",
    calmFooter: "端到端锁已生效 · 平台看不见正文。",
    recoverySteps: buildKeyRotationHealingSteps("verified"),
  };
}
