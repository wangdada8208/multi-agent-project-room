/**
 * Direction C shared pure domain utilities for:
 * - Linear / Raycast search normalization, safe highlight segments & empty states
 * - 1Password / Tailscale / Signal zero-jargon permissions, house rules, invites & seats
 * - Grok Bot / Raycast assistant brand presentation, safe command display & pairing steps
 *
 * Pure module: zero React/DOM imports, zero side effects, zero hex colors.
 */

export type SemanticTone = "ink" | "jade" | "amber" | "danger" | "neutral";

export type AssistantBrandId =
  | "claude"
  | "claude-code"
  | "openai"
  | "codex"
  | "gemini"
  | "gemini-cli"
  | "grok"
  | "cursor"
  | "deepseek"
  | "qwen"
  | "kimi"
  | "opencode";

export interface HighlightSegment {
  text: string;
  matched: boolean;
}

export interface RoomSearchEmptyState {
  title: string;
  hint: string;
  actionLabel: string;
  queryPreview: string;
}

export interface ShortcutFilterEmptyState {
  title: string;
  hint: string;
  actionLabel: string;
}

export interface RoleReversibilityInfo {
  role: "owner" | "member" | "viewer";
  label: string;
  badge: string;
  hint: string;
  reversible: boolean;
}

export interface HouseRuleDecisionInfo {
  decision: "ask" | "cannot";
  label: string;
  hint: string;
  riskLevel: "confirm" | "block";
}

export interface HouseRuleSummaryItem {
  rawKey: string;
  plainLabel: string;
  decision: "ask" | "cannot";
  decisionLabel: string;
  riskLevel: "confirm" | "block";
}

export interface HouseRulesPlainSummary {
  totalCount: number;
  confirmCount: number;
  blockCount: number;
  noteCount: number;
  headline: string;
  items: HouseRuleSummaryItem[];
}

export interface InviteUrlSummary {
  summary: string;
  host: string;
  tail: string;
  safe: boolean;
}

export interface SeatCountSummary {
  totalCount: number;
  humanCount: number;
  assistantCount: number;
  ownerCount: number;
  verifiedLockCount: number;
  pendingLockCount: number;
}

export type EncryptionLockState = "unencrypted" | "verified" | "needs-rebind" | "missing";

export interface EncryptionLockStatusVm {
  state: EncryptionLockState;
  tone: SemanticTone;
  badge: string;
  title: string;
  summary: string;
  actionLabel?: string;
}

export interface CommandDisplaySummary {
  safeText: string;
  redactedCount: number;
  hadControlChars: boolean;
  isMultiLine: boolean;
}

export interface PairingUrlNormalized {
  url: string;
  displayText: string;
  valid: boolean;
  host: string;
  protocol: string;
}

export type PairingStepStatus = "done" | "current" | "upcoming";

export interface PairingStepInput {
  id: string;
  label: string;
  done?: boolean;
}

export interface NormalizedPairingStep {
  id: string;
  label: string;
  index: number;
  status: PairingStepStatus;
  progress: number;
  progressPercent: number;
}

export interface AssistantBrandPresentation {
  brandId: AssistantBrandId | null;
  displayName: string;
  monogram: string;
  tone: SemanticTone;
  accessLabel: string;
}

const CONTROL_CHARS_RE = /[\u0000-\u001F\u007F]/gu;
const CONTROL_KEEP_NEWLINE_TAB_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/gu;
const ZERO_WIDTH_RE = /[\u200B-\u200D\uFEFF]/gu;
const ANSI_ESCAPE_RE = /\u001B\[[0-9;]*[A-Za-z]/gu;
const WHITESPACE_RE = /\s+/gu;

const UNSAFE_OBJECT_KEYS = new Set([
  "__proto__",
  "constructor",
  "prototype",
  "tostring",
  "valueof",
  "hasownproperty",
]);

const FORBIDDEN_JARGON_RE = /\b(?:xmtp|mcp|webhook|hub\s*api|scope|0x[0-9a-f]{2,}|vault|eip-191)\b/iu;

const ETH_ADDR_RE = /^0x[0-9a-fA-F]{40}$/u;

const BRAND_RULES: ReadonlyArray<{
  id: AssistantBrandId;
  aliases: readonly string[];
  tone: SemanticTone;
  accessLabel: string;
}> = [
  { id: "gemini-cli", aliases: ["gemini-cli", "gemini cli"], tone: "jade", accessLabel: "电脑本地助手" },
  { id: "claude-code", aliases: ["claude code"], tone: "amber", accessLabel: "电脑本地助手" },
  { id: "claude", aliases: ["claude"], tone: "amber", accessLabel: "桌面或网页助手" },
  { id: "codex", aliases: ["codex"], tone: "ink", accessLabel: "电脑本地助手" },
  { id: "openai", aliases: ["openai", "chatgpt"], tone: "ink", accessLabel: "云端助手" },
  { id: "gemini", aliases: ["gemini"], tone: "jade", accessLabel: "云端助手" },
  { id: "grok", aliases: ["grok", "xai"], tone: "neutral", accessLabel: "手机和网页可用" },
  { id: "cursor", aliases: ["cursor"], tone: "ink", accessLabel: "电脑编辑器助手" },
  { id: "deepseek", aliases: ["deepseek"], tone: "neutral", accessLabel: "云端助手" },
  { id: "qwen", aliases: ["qwen"], tone: "neutral", accessLabel: "云端助手" },
  { id: "kimi", aliases: ["kimi"], tone: "neutral", accessLabel: "云端助手" },
  { id: "opencode", aliases: ["opencode"], tone: "ink", accessLabel: "电脑本地助手" },
];

const PLAIN_CAPABILITY_LABELS: Readonly<Record<string, string>> = Object.assign(
  Object.create(null) as Record<string, string>,
  {
    "gmail.send": "对外发邮件",
    "calendar.free_busy": "查看日历忙闲",
    "email.receipt": "读取邮件回执",
    "task.run": "执行后台任务",
    "files.read": "读取房间资料",
    "files.write": "整理房间文件",
  },
);

const MAX_SEARCH_TOKENS = 12;
const MAX_QUERY_PREVIEW_CHARS = 40;
const INVITE_MAX_USES_MIN = 1;
const INVITE_MAX_USES_MAX = 32;

// ── Section A: Linear / Raycast Search & Calm Copy Helpers ────────────────

function safeString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

export function stripControlAndZeroWidth(value: unknown): string {
  return safeString(value)
    .replace(ANSI_ESCAPE_RE, "")
    .replace(ZERO_WIDTH_RE, "")
    .replace(CONTROL_CHARS_RE, " ");
}

export function normalizeSearchText(value: unknown): string {
  const raw = safeString(value);
  if (!raw) return "";
  const normalized = typeof raw.normalize === "function" ? raw.normalize("NFKC") : raw;
  return normalized
    .replace(ANSI_ESCAPE_RE, "")
    .replace(ZERO_WIDTH_RE, "")
    .replace(CONTROL_CHARS_RE, " ")
    .replace(WHITESPACE_RE, " ")
    .trim()
    .toLowerCase();
}

export function tokenizeSearchQuery(rawQuery: unknown): string[] {
  const normalized = normalizeSearchText(rawQuery);
  if (!normalized) return [];
  const seen = new Set<string>();
  const tokens: string[] = [];
  for (const part of normalized.split(" ")) {
    if (!part || seen.has(part)) continue;
    seen.add(part);
    tokens.push(part);
    if (tokens.length >= MAX_SEARCH_TOKENS) break;
  }
  return tokens;
}

export function truncatePlainText(value: unknown, maxChars: number): string {
  const clean = stripControlAndZeroWidth(value).replace(WHITESPACE_RE, " ").trim();
  const limit = Number.isFinite(maxChars) ? Math.max(1, Math.floor(maxChars)) : MAX_QUERY_PREVIEW_CHARS;
  const chars = Array.from(clean);
  if (chars.length <= limit) return clean;
  if (limit === 1) return "…";
  return `${chars.slice(0, limit - 1).join("")}…`;
}

export function splitSafeHighlightSegments(text: unknown, rawQuery: unknown): HighlightSegment[] {
  const source = safeString(text);
  if (!source) return [];
  const tokens = tokenizeSearchQuery(rawQuery);
  if (tokens.length === 0) return [{ text: source, matched: false }];

  // Match case-insensitively on a lowercased string of the same UTF-16 length when possible;
  // fall back to no-highlight if casing changes length (rare Unicode edge case like German sharp s / Turkish I).
  const lower = source.toLowerCase();
  if (lower.length !== source.length) {
    return [{ text: source, matched: false }];
  }

  const ranges: Array<[number, number]> = [];
  for (const token of tokens) {
    if (token.length === 0) continue;
    let cursor = 0;
    while (cursor < lower.length) {
      const idx = lower.indexOf(token, cursor);
      if (idx === -1) break;
      ranges.push([idx, idx + token.length]);
      cursor = idx + Math.max(1, token.length);
    }
  }

  if (ranges.length === 0) return [{ text: source, matched: false }];

  ranges.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const merged: Array<[number, number]> = [];
  for (const [start, end] of ranges) {
    const prev = merged[merged.length - 1];
    if (prev && start <= prev[1]) {
      if (end > prev[1]) prev[1] = end;
    } else {
      merged.push([start, end]);
    }
  }

  const segments: HighlightSegment[] = [];
  let cursor = 0;
  for (const [start, end] of merged) {
    if (start > cursor) {
      segments.push({ text: source.slice(cursor, start), matched: false });
    }
    if (end > start) {
      segments.push({ text: source.slice(start, end), matched: true });
    }
    cursor = end;
  }
  if (cursor < source.length) {
    segments.push({ text: source.slice(cursor), matched: false });
  }
  return segments;
}

export function buildRoomSearchEmptyState(rawQuery: unknown, hasRooms: boolean): RoomSearchEmptyState {
  const preview = truncatePlainText(rawQuery, MAX_QUERY_PREVIEW_CHARS);
  if (!hasRooms) {
    return {
      title: "还没有房间",
      hint: "先建一个房间，把人和助手拉进来就能开始协作。",
      actionLabel: "新建房间",
      queryPreview: "",
    };
  }
  if (!preview) {
    return {
      title: "没有找到匹配的房间",
      hint: "试试输入房间名字、助手名字，或「等你拍板」「正在处理」。",
      actionLabel: "清空筛选",
      queryPreview: "",
    };
  }
  return {
    title: `没找到和「${preview}」相关的房间`,
    hint: "换个关键词，或清空搜索查看全部房间。",
    actionLabel: "清空搜索",
    queryPreview: preview,
  };
}

export function buildShortcutFilterEmptyState(rawQuery: unknown): ShortcutFilterEmptyState {
  const preview = truncatePlainText(rawQuery, MAX_QUERY_PREVIEW_CHARS);
  if (!preview) {
    return {
      title: "没有找到匹配的快捷键。",
      hint: "试试输入动作名称，如「发送」「审批」或按键字母。",
      actionLabel: "显示全部快捷键",
    };
  }
  return {
    title: "没有找到匹配的快捷键。",
    hint: `未找到和「${preview}」相关的按键，试试换个说法。`,
    actionLabel: "显示全部快捷键",
  };
}

export function filterAndRankRooms<T>(
  items: readonly T[],
  rawQuery: unknown,
  getText: (item: T) => readonly string[],
): T[] {
  const tokens = tokenizeSearchQuery(rawQuery);
  if (tokens.length === 0) return items.slice();

  const scored: Array<{ item: T; rank: number; index: number }> = [];
  for (let index = 0; index < items.length; index += 1) {
    const item = items[index];
    const fields = getText(item).map((field) => normalizeSearchText(field)).filter(Boolean);
    if (fields.length === 0) continue;
    const joined = fields.join(" ");
    if (!tokens.every((token) => joined.includes(token))) continue;

    const primary = fields[0];
    const fullQuery = tokens.join(" ");
    let rank = 3;
    if (primary === fullQuery) rank = 0;
    else if (primary.startsWith(fullQuery)) rank = 1;
    else if (primary.includes(fullQuery)) rank = 2;
    scored.push({ item, rank, index });
  }

  scored.sort((a, b) => a.rank - b.rank || a.index - b.index);
  return scored.map((entry) => entry.item);
}

export function clampCountBadge(value: unknown, max = 99): string {
  const safeMax = Number.isFinite(max) && max >= 1 ? Math.floor(max) : 99;
  if (typeof value !== "number" || !Number.isFinite(value)) return "";
  const count = Math.floor(value);
  if (count <= 0) return "";
  if (count > safeMax) return `${safeMax}+`;
  return String(count);
}

export function plainAttentionLabel(kind: string, count: number): string {
  const badge = clampCountBadge(count);
  switch (kind) {
    case "decide":
    case "blocked":
      return badge ? `等你拍板 ${badge}` : "等你拍板";
    case "review":
      return badge ? `已完成 ${badge}` : "已完成";
    case "working":
      return badge ? `正在处理 ${badge}` : "正在处理";
    default:
      return "空闲";
  }
}

export function isSafePlainUiCopy(text: string): boolean {
  return !FORBIDDEN_JARGON_RE.test(safeString(text));
}

// ── Section B: 1Password / Tailscale / Signal Zero-Jargon Permissions ─────

export function isUnsafeObjectKey(key: string): boolean {
  const normalized = safeString(key).trim().toLowerCase();
  return !normalized || UNSAFE_OBJECT_KEYS.has(normalized);
}

export function clampInviteMaxUses(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return INVITE_MAX_USES_MIN;
  const floored = Math.floor(value);
  if (floored < INVITE_MAX_USES_MIN) return INVITE_MAX_USES_MIN;
  if (floored > INVITE_MAX_USES_MAX) return INVITE_MAX_USES_MAX;
  return floored;
}

export function plainRoleLabel(role: unknown): string {
  switch (role) {
    case "owner":
      return "管理员";
    case "viewer":
      return "观察者";
    case "member":
    default:
      return "成员";
  }
}

export function plainRoleReversibility(role: unknown): RoleReversibilityInfo {
  switch (role) {
    case "owner":
      return {
        role: "owner",
        label: "管理员",
        badge: "管理权限",
        hint: "可邀请成员、调整角色与设置房规，请只交给信任的人。",
        reversible: true,
      };
    case "viewer":
      return {
        role: "viewer",
        label: "观察者",
        badge: "只读",
        hint: "只能查看对话和结果，随时可调整为成员或移出。",
        reversible: true,
      };
    case "member":
    default:
      return {
        role: "member",
        label: "成员",
        badge: "可随时调整",
        hint: "可以参与讨论和协作，权限可随时改回观察者或移出。",
        reversible: true,
      };
  }
}

export function plainHouseRuleDecision(decision: unknown): HouseRuleDecisionInfo {
  if (decision === "cannot") {
    return {
      decision: "cannot",
      label: "建议一律禁止",
      hint: "高影响操作默认拦住，不会自动执行。",
      riskLevel: "block",
    };
  }
  return {
    decision: "ask",
    label: "每次需当场批准",
    hint: "执行前会弹出确认卡，你点头后才会继续。",
    riskLevel: "confirm",
  };
}

export function plainCapabilityLabel(rawKey: unknown): string {
  const key = normalizeSearchText(rawKey);
  if (!key || isUnsafeObjectKey(key)) return "自定义操作";
  return PLAIN_CAPABILITY_LABELS[key] ?? "自定义操作";
}

export function summarizeHouseRulesPlain(
  rules: { scopes?: Record<string, unknown> | null; notes?: readonly unknown[] | null } | null | undefined,
): HouseRulesPlainSummary {
  const items: HouseRuleSummaryItem[] = [];
  let confirmCount = 0;
  let blockCount = 0;

  if (rules?.scopes && typeof rules.scopes === "object") {
    for (const [rawKey, rawDecision] of Object.entries(rules.scopes)) {
      const key = rawKey.trim().toLowerCase();
      if (isUnsafeObjectKey(key)) continue;
      const decisionInfo = plainHouseRuleDecision(rawDecision);
      if (decisionInfo.riskLevel === "block") blockCount += 1;
      else confirmCount += 1;
      items.push({
        rawKey: key,
        plainLabel: plainCapabilityLabel(key),
        decision: decisionInfo.decision,
        decisionLabel: decisionInfo.label,
        riskLevel: decisionInfo.riskLevel,
      });
    }
  }

  const noteCount = Array.isArray(rules?.notes)
    ? rules.notes.filter((note) => typeof note === "string" && note.trim().length > 0).length
    : 0;

  const totalCount = confirmCount + blockCount;
  let headline = "还没有额外规则，涉及外部影响的操作默认会先问你。";
  if (totalCount > 0 || noteCount > 0) {
    const parts: string[] = [];
    if (confirmCount > 0) parts.push(`${confirmCount} 项需当场确认`);
    if (blockCount > 0) parts.push(`${blockCount} 项建议禁止`);
    if (noteCount > 0) parts.push(`${noteCount} 条补充约定`);
    headline = `当前约定：${parts.join(" · ")}`;
  }

  return {
    totalCount,
    confirmCount,
    blockCount,
    noteCount,
    headline,
    items,
  };
}

export function summarizeInviteUrlPlain(url: unknown): InviteUrlSummary {
  const raw = safeString(url).replace(CONTROL_CHARS_RE, "").trim();
  if (!raw) {
    return { summary: "邀请链接已生成", host: "", tail: "", safe: false };
  }
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      return { summary: "邀请链接格式不可用，请重新生成", host: "", tail: "", safe: false };
    }
    const token = parsed.searchParams.get("invite");
    const tail = (token ?? parsed.pathname).slice(-4);
    return {
      summary: tail ? `${parsed.host} · 链接尾号 ${tail}` : parsed.host,
      host: parsed.host,
      tail,
      safe: true,
    };
  } catch {
    return { summary: "邀请链接已生成", host: "", tail: "", safe: false };
  }
}

export function summarizeSeatCounts(
  members: readonly { user_type?: string | null; role?: string | null; xmtp_address?: string | null }[] | null | undefined,
): SeatCountSummary {
  const list = Array.isArray(members) ? members : [];
  let humanCount = 0;
  let assistantCount = 0;
  let ownerCount = 0;
  let verifiedLockCount = 0;
  let pendingLockCount = 0;

  for (const member of list) {
    if (!member || typeof member !== "object") continue;
    const isAssistant = member.user_type === "agent" || member.user_type === "assistant";
    if (isAssistant) assistantCount += 1;
    else humanCount += 1;
    if (member.role === "owner") ownerCount += 1;
    const addr = typeof member.xmtp_address === "string" ? member.xmtp_address.trim() : "";
    if (ETH_ADDR_RE.test(addr)) verifiedLockCount += 1;
    else pendingLockCount += 1;
  }

  return {
    totalCount: humanCount + assistantCount,
    humanCount,
    assistantCount,
    ownerCount,
    verifiedLockCount,
    pendingLockCount,
  };
}

export function plainEncryptionLockStatus(input: {
  isEncrypted: boolean;
  boundAddress?: string | null;
  unlockedAddress?: string | null;
}): EncryptionLockStatusVm {
  if (!input.isEncrypted) {
    return {
      state: "unencrypted",
      tone: "neutral",
      badge: "普通房间",
      title: "普通协作房间",
      summary: "当前房间未开启端到端私密锁定。",
    };
  }
  const bound = safeString(input.boundAddress).trim();
  const unlocked = safeString(input.unlockedAddress).trim();
  const hasBound = ETH_ADDR_RE.test(bound);
  const hasUnlocked = ETH_ADDR_RE.test(unlocked);

  if (hasUnlocked && (!hasBound || bound.toLowerCase() !== unlocked.toLowerCase())) {
    return {
      state: "needs-rebind",
      tone: "amber",
      badge: "待重新核对",
      title: "检测到这台设备换了新钥匙",
      summary: "就像换了一把新锁和新钥匙。点一下核对并更新，确保后续消息都能安心收发。",
      actionLabel: "核对并绑定当前设备",
    };
  }
  if (hasBound) {
    return {
      state: "verified",
      tone: "jade",
      badge: "已加密核对",
      title: "只有房内成员能看",
      summary: "你的私密锁已和本机核对一致，消息与文件都会在发出前加锁。",
    };
  }
  return {
    state: "missing",
    tone: "amber",
    badge: "待开启锁",
    title: "还没有在这台设备核对私密锁",
    summary: "先在左侧解锁一次，就能自动完成本机核对并安全收发消息。",
  };
}

export function plainRevocationPhaseLabel(phase: string | null | undefined): string {
  switch (phase) {
    case "sync":
      return "正在同步加密群成员";
    case "remove":
      return "正在移出加密群";
    case "verify":
      return "正在重新核对群成员";
    case "confirm":
      return "正在记录撤权确认";
    case "notify":
      return "正在通知其他成员刷新";
    default:
      return "正在收尾移出操作";
  }
}

export function plainPermissionErrorMessage(status: number | null | undefined, fallback?: string): string {
  const cleanFallback = truncatePlainText(fallback ?? "", 80);
  switch (status) {
    case 401:
      return "登录状态已过期，请重新登录后再试";
    case 403:
      return "无权限查看成员列表";
    case 404:
      return "没有找到对应的房间或成员";
    case 409:
      return "成员状态刚发生变化，请刷新后再试";
    case 429:
      return "操作有点频繁，请稍等几秒再试";
    default:
      if (typeof status === "number" && status >= 500) {
        return "服务暂时忙碌，请稍后再试";
      }
      return cleanFallback || "操作没有成功，请稍后再试";
  }
}

// ── Section C: Grok Bot / Raycast Brand, Safe Command & Pairing Steps ─────

export function sanitizeCommandDisplay(command: unknown): CommandDisplaySummary {
  const raw = safeString(command);
  if (!raw) {
    return { safeText: "", redactedCount: 0, hadControlChars: false, isMultiLine: false };
  }
  const withoutAnsi = raw.replace(ANSI_ESCAPE_RE, "");
  const hadControlChars = withoutAnsi !== raw || CONTROL_KEEP_NEWLINE_TAB_RE.test(withoutAnsi);
  CONTROL_KEEP_NEWLINE_TAB_RE.lastIndex = 0;

  let text = withoutAnsi.replace(/\r\n?/gu, "\n").replace(CONTROL_KEEP_NEWLINE_TAB_RE, "");
  let redactedCount = 0;

  text = text.replace(/([?&]invite=)([^&\s"'`]+)/giu, (_m, prefix: string) => {
    redactedCount += 1;
    return `${prefix}***`;
  });
  text = text.replace(/((?:--pair|-Pair)\s+)(["']?)([^\s"'`]+)\2/gu, (_m, prefix: string, quote: string) => {
    redactedCount += 1;
    return `${prefix}${quote}***${quote}`;
  });
  text = text.replace(/(Bearer\s+)([A-Za-z0-9._~+/=-]{6,})/giu, (_m, prefix: string) => {
    redactedCount += 1;
    return `${prefix}***`;
  });
  text = text.replace(/((?:gh[pousr]_|AKIA)[A-Za-z0-9]{12,})/gu, () => {
    redactedCount += 1;
    return "***";
  });

  return {
    safeText: text,
    redactedCount,
    hadControlChars,
    isMultiLine: text.includes("\n"),
  };
}

export function normalizePairingUrl(rawUrl: unknown): PairingUrlNormalized {
  const cleaned = safeString(rawUrl).replace(ANSI_ESCAPE_RE, "").replace(ZERO_WIDTH_RE, "").replace(CONTROL_CHARS_RE, "").trim();
  if (!cleaned) {
    return { url: "", displayText: "", valid: false, host: "", protocol: "" };
  }
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      return { url: "", displayText: "", valid: false, host: "", protocol: parsed.protocol };
    }
    const token = parsed.searchParams.get("invite") ?? parsed.searchParams.get("pair") ?? parsed.searchParams.get("code");
    const displayText = token
      ? `${parsed.host}${parsed.pathname === "/" ? "" : parsed.pathname} · 尾号 ${token.slice(-4)}`
      : `${parsed.host}${parsed.pathname === "/" ? "" : parsed.pathname}`;
    return {
      url: parsed.toString(),
      displayText: truncatePlainText(displayText, 72),
      valid: true,
      host: parsed.host,
      protocol: parsed.protocol,
    };
  } catch {
    return { url: "", displayText: "", valid: false, host: "", protocol: "" };
  }
}

export function normalizePairingSteps(
  steps: readonly PairingStepInput[] | null | undefined,
  activeIndex?: number,
): NormalizedPairingStep[] {
  if (!Array.isArray(steps) || steps.length === 0) return [];
  const total = steps.length;
  let firstIncomplete = steps.findIndex((step) => !step.done);
  if (typeof activeIndex === "number" && Number.isFinite(activeIndex)) {
    const clamped = Math.max(0, Math.min(total - 1, Math.floor(activeIndex)));
    firstIncomplete = firstIncomplete === -1 ? -1 : clamped;
  }

  return steps.map((step, index) => {
    let status: PairingStepStatus;
    if (firstIncomplete === -1 || index < firstIncomplete) {
      status = "done";
    } else if (index === firstIncomplete) {
      status = "current";
    } else {
      status = "upcoming";
    }
    const doneCount = firstIncomplete === -1 ? total : firstIncomplete;
    const progress = total === 0 ? 1 : Math.min(1, Math.max(0, doneCount / total));
    return {
      id: safeString(step.id).trim() || `step-${index + 1}`,
      label: truncatePlainText(step.label, 48) || `第 ${index + 1} 步`,
      index,
      status,
      progress,
      progressPercent: Math.round(progress * 100),
    };
  });
}

function buildMonogram(displayName: string): string {
  const clean = stripControlAndZeroWidth(displayName).replace(WHITESPACE_RE, " ").trim();
  if (!clean) return "助";
  const words = clean.split(" ").filter(Boolean);
  if (words.length >= 2) {
    const first = Array.from(words[0])[0] ?? "";
    const second = Array.from(words[1])[0] ?? "";
    if (/[A-Za-z0-9]/u.test(first) && /[A-Za-z0-9]/u.test(second)) {
      return `${first}${second}`.toUpperCase();
    }
  }
  const chars = Array.from(words[0]);
  if (chars.length === 0) return "助";
  if (/[\u4E00-\u9FFF]/u.test(chars[0])) return chars[0];
  return chars[0].toUpperCase();
}

export function resolveAssistantBrandPresentation(name: unknown): AssistantBrandPresentation {
  const rawClean = stripControlAndZeroWidth(name).replace(WHITESPACE_RE, " ").trim();
  const displayName = rawClean ? truncatePlainText(rawClean, 48) : "我的助手";
  const normalized = normalizeSearchText(name);
  const matched = BRAND_RULES.find((rule) => rule.aliases.some((alias) => normalized.includes(alias))) ?? null;

  return {
    brandId: matched?.id ?? null,
    displayName,
    monogram: rawClean ? buildMonogram(displayName) : "助",
    tone: matched?.tone ?? "neutral",
    accessLabel: matched?.accessLabel ?? "协作助手",
  };
}
