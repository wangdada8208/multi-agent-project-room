export type StreamUrlSchemeKind = "https" | "http" | "mailto" | "relative" | "blocked";

export type SanitizedStreamUrl = {
  href: string;
  external: boolean;
  scheme: Exclude<StreamUrlSchemeKind, "blocked">;
};

export type ChecklistItemLike = {
  status: "doing" | "needs_review" | "done";
};

export type ChecklistProgressSummary = {
  total: number;
  done: number;
  review: number;
  doing: number;
  percent: number;
  isComplete: boolean;
  label: string;
};

export type StalledSeverity = "brief" | "moderate" | "extended";

export type StalledRecoverySummary = {
  severity: StalledSeverity;
  waitLabel: string;
  reassurance: string;
  nextHint: string;
};

export type SeatGuardCopy = {
  headline: string;
  detail: string;
  namesText: string;
};

export type ReassuranceCopy = {
  statusNote: string;
  checkedLabel: string | null;
};

export type RoomStatusHeadlineKind =
  | "connecting"
  | "enableGroup"
  | "waitForGroup"
  | "awaitingApproval"
  | "awaitingAdd"
  | "notInGroup"
  | "inviteError"
  | "error";

export type TemplateMetaLike = {
  key: string;
  name: string;
  description?: string | null;
  default_max_rounds?: number | null;
};

export type TemplateRecommendationMeta = {
  tag: string;
  audienceHint: string;
};

export type NormalizedHouseRuleDecision = "ask" | "cannot";

export type NormalizedHouseRules = {
  scopes: Record<string, NormalizedHouseRuleDecision>;
  notes: string[];
};

export type HouseRuleCountsSummary = {
  total: number;
  ask: number;
  cannot: number;
  riskSummary: string;
};

export const ROOM_SHELL_COMPOSER_GAP_PX = 8;
export const DEFAULT_PINNED_SUMMARY_MAX_CHARS = 72;
export const DEFAULT_ROOM_NAME_MAX_LENGTH = 64;
export const DEFAULT_SEAT_GUARD_ROUND_LIMIT = 6;

const CONTROL_OR_BIDI_CHAR = /[\u0000-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069]/u;
const CONTROL_OR_BIDI_CHAR_GLOBAL = /[\u0000-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu;
const ANY_WHITESPACE = /\s/u;
const WHITESPACE_RUN = /\s+/gu;
const SCHEME_PREFIX = /^[A-Za-z][A-Za-z0-9+.-]*:/u;
const FORBIDDEN_RULE_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const MAILTO_RECIPIENT = /^[^@\s/?#]+@[^@\s/?#]+\.[^@\s/?#]+$/u;

const JARGON_REPLACEMENTS: readonly (readonly [RegExp, string])[] = [
  [/\s*\bHub\s+API\b\s*/giu, "服务中心接口"],
  [/\s*\bWebhook\b\s*/giu, "自动通知"],
  [/\s*\bXMTP\b\s*/giu, "加密聊天"],
  [/\s*\bMCP\b\s*/giu, "工具连接"],
  [/\s*\bAgents?\b\s*/giu, "助手"],
  [/\s*\bHub\b\s*/giu, "服务中心"],
  [/\s*\bscopes?\b\s*/giu, "权限"],
  [/\s*\bvault\b\s*/giu, "钥匙箱"],
];

function nonNegativeInt(value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  return Math.floor(value);
}

/** Detect ASCII C0/C1 control chars and Unicode bidirectional override marks. */
export function hasUnsafeControlOrBidiChars(value: string): boolean {
  return CONTROL_OR_BIDI_CHAR.test(value);
}

/** Remove control/bidi characters and collapse whitespace runs into single spaces. */
export function stripControlAndCollapseWhitespace(value: string): string {
  return value
    .replace(CONTROL_OR_BIDI_CHAR_GLOBAL, " ")
    .replace(WHITESPACE_RUN, " ")
    .trim();
}

/** Replace internal engineering jargon with plain Chinese terms. */
export function stripRoomJargon(raw: string): string {
  let result = raw.replace(CONTROL_OR_BIDI_CHAR_GLOBAL, "");
  for (const [pattern, replacement] of JARGON_REPLACEMENTS) {
    result = result.replace(pattern, replacement);
  }
  return result.replace(WHITESPACE_RUN, " ").trim();
}

/**
 * Validate URLs for room stream rendering and previews.
 * Allows only `https:`, `http:`, `mailto:`, and safe non-protocol-relative paths.
 * Blocks `javascript:`, `data:`, `vbscript:`, `file:`, `blob:`, backslashes, whitespace, and control/bidi chars.
 */
export function sanitizeStreamUrl(raw: string): SanitizedStreamUrl | null {
  const href = raw.trim();
  if (!href || ANY_WHITESPACE.test(href) || hasUnsafeControlOrBidiChars(href) || href.includes("\\")) {
    return null;
  }

  if (/^mailto:/iu.test(href)) {
    const body = href.slice("mailto:".length);
    const recipient = body.split("?")[0]?.split("#")[0] ?? "";
    if (!recipient || !MAILTO_RECIPIENT.test(recipient)) return null;
    return { href, external: false, scheme: "mailto" };
  }

  if (/^https?:\/\//iu.test(href)) {
    try {
      const parsed = new URL(href);
      if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return null;
      if (!parsed.hostname) return null;
      return {
        href,
        external: true,
        scheme: parsed.protocol === "https:" ? "https" : "http",
      };
    } catch {
      return null;
    }
  }

  if (SCHEME_PREFIX.test(href) || href.startsWith("//")) {
    return null;
  }

  try {
    const resolved = new URL(href, "https://parlor.local");
    if (resolved.protocol !== "https:") return null;
    return { href, external: false, scheme: "relative" };
  } catch {
    return null;
  }
}

/** Classify a raw URL string without throwing. */
export function classifyStreamUrlScheme(raw: string): StreamUrlSchemeKind {
  return sanitizeStreamUrl(raw)?.scheme ?? "blocked";
}

/**
 * Safely truncate pinned message or reply excerpts by Unicode code points
 * so surrogate pairs (emoji / rare CJK) are never split mid-character.
 */
export function truncatePinnedSummaryText(raw: string, maxChars = DEFAULT_PINNED_SUMMARY_MAX_CHARS): string {
  const cleaned = stripControlAndCollapseWhitespace(raw);
  if (!cleaned) return "";
  const limit = Number.isFinite(maxChars) ? Math.max(1, Math.floor(maxChars)) : DEFAULT_PINNED_SUMMARY_MAX_CHARS;
  const chars = [...cleaned];
  if (chars.length <= limit) return cleaned;
  return `${chars.slice(0, limit).join("").trimEnd()}…`;
}

/** Compute bounded, monotonic checklist completion metrics. */
export function computeChecklistProgress(items: readonly ChecklistItemLike[]): ChecklistProgressSummary {
  const total = items.length;
  if (total === 0) {
    return {
      total: 0,
      done: 0,
      review: 0,
      doing: 0,
      percent: 0,
      isComplete: false,
      label: "0 项",
    };
  }
  let done = 0;
  let review = 0;
  let doing = 0;
  for (const item of items) {
    if (item.status === "done") done += 1;
    else if (item.status === "needs_review") review += 1;
    else doing += 1;
  }
  const percent = Math.max(0, Math.min(100, Math.round((done / total) * 100)));
  return {
    total,
    done,
    review,
    doing,
    percent,
    isComplete: done === total,
    label: `${done}/${total} · ${percent}%`,
  };
}

/** Format the floating jump-to-latest pill copy with safe integer counts. */
export function formatStreamJumpLabel(unreadCount: number, decisionCount: number): string {
  const unread = nonNegativeInt(unreadCount);
  const decisions = nonNegativeInt(decisionCount);
  const base = unread > 0 ? `${unread} 条新消息 ↓` : "回到最新消息 ↓";
  return decisions > 0 ? `${base} · ${decisions} 件等你拍板` : base;
}

/** Humanize wait duration calmly without raw milliseconds or negative values. */
export function formatCalmWaitDuration(elapsedMs: number): string {
  if (!Number.isFinite(elapsedMs) || elapsedMs < 60_000) return "刚等待片刻";
  const totalMinutes = Math.floor(elapsedMs / 60_000);
  if (totalMinutes < 60) return `已等待 ${totalMinutes} 分钟`;
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return minutes === 0 ? `已等待 ${hours} 小时` : `已等待 ${hours} 小时 ${minutes} 分钟`;
}

/** Calm, zero-anxiety recovery guidance for stalled assistant lanes. */
export function buildStalledRecoverySummary(
  elapsedMs: number,
  blockerHint?: string | null,
  hasError = false,
): StalledRecoverySummary {
  const safeMs = Number.isFinite(elapsedMs) && elapsedMs > 0 ? elapsedMs : 0;
  const severity: StalledSeverity = safeMs >= 300_000 ? "extended" : safeMs >= 60_000 ? "moderate" : "brief";
  const waitLabel = formatCalmWaitDuration(safeMs);
  const cleanedHint = blockerHint ? stripRoomJargon(stripControlAndCollapseWhitespace(blockerHint)) : "";
  const reassurance = severity === "extended"
    ? "消息和进度都安全留在当前房间，你可以随时决定下一步。"
    : "正在等待进一步回应，不会擅自发送或修改任何内容。";
  const nextHint = hasError
    ? "先点「重试这一步」，还是不行就点「在这回答」直接告诉它。"
    : cleanedHint
      ? `可以先围绕「${truncatePinnedSummaryText(cleanedHint, 28)}」补一句，或点「换一位助手」。`
      : "点下方任意按钮即可预填草稿，确认后再发送。";
  return { severity, waitLabel, reassurance, nextHint };
}

/** Build calm, jargon-free copy when the automatic assistant round guard pauses speech. */
export function formatSeatGuardMessage(
  agentNames: readonly string[],
  roundLimit = DEFAULT_SEAT_GUARD_ROUND_LIMIT,
): SeatGuardCopy {
  const safeLimit = Number.isFinite(roundLimit) && roundLimit >= 1
    ? Math.floor(roundLimit)
    : DEFAULT_SEAT_GUARD_ROUND_LIMIT;
  const seen = new Set<string>();
  const cleaned: string[] = [];
  for (const raw of agentNames) {
    const name = stripRoomJargon(stripControlAndCollapseWhitespace(raw));
    if (!name || seen.has(name)) continue;
    seen.add(name);
    cleaned.push(name);
  }
  const namesText = cleaned.join("、");
  return {
    headline: `助手连续对话已达 ${safeLimit} 轮，已自动暂停发言。`,
    detail: `你发任意消息即可恢复${namesText ? `（${namesText}）` : ""}。`,
    namesText,
  };
}

/** Signal-style calm key transparency reassurance copy (zero hex fingerprints). */
export function buildReassuranceCopy(
  ready: boolean,
  memberCount: number,
  checkedAtLabel?: string | null,
): ReassuranceCopy {
  const count = nonNegativeInt(memberCount);
  const statusNote = ready
    ? count > 0
      ? `已核对通过 · 只有房内这 ${count} 位成员能看懂内容。`
      : "已核对通过 · 内容只留在这台设备和获批成员之间。"
    : "正在安静核对成员钥匙，期间内容不会经过平台明文保存。";
  const cleanedChecked = checkedAtLabel ? stripControlAndCollapseWhitespace(checkedAtLabel) : "";
  return {
    statusNote,
    checkedLabel: cleanedChecked ? `核对时间：${cleanedChecked}（只记在这台设备上）` : null,
  };
}

/** Plain-language room status headline including Signal/Tailscale lock-swap metaphor. */
export function buildRoomStatusHeadline(
  kind: RoomStatusHeadlineKind,
  opts: { binding?: boolean; isOwner?: boolean; bindFailed?: boolean } = {},
): string {
  switch (kind) {
    case "connecting":
      return "正在连接加密对话…";
    case "enableGroup":
      return opts.binding ? "正在开启端到端加密…" : "这个房间还没开启加密对话";
    case "waitForGroup":
      return "等房主打开房间并开启加密对话";
    case "awaitingApproval":
      return "入房申请已提交，等待房主批准";
    case "awaitingAdd":
      return "这台设备的钥匙已登记";
    case "notInGroup":
      return opts.isOwner
        ? "这台设备的钥匙已更换，暂时无法解密原来的对话"
        : "这台设备还看不到房间里的加密聊天";
    case "inviteError":
      return "邀请链接核销失败";
    case "error":
      return opts.bindFailed ? "端到端加密开启失败" : "加密连接中断";
    default: {
      const exhaustive: never = kind;
      return exhaustive;
    }
  }
}

/** Compute non-negative integer composer clearance height with a bounded gap. */
export function clampComposerClearancePx(rawHeight: number, gapPx = ROOM_SHELL_COMPOSER_GAP_PX): number {
  if (!Number.isFinite(rawHeight) || rawHeight <= 0) return 0;
  const safeGap = Number.isFinite(gapPx) && gapPx >= 0 ? Math.floor(gapPx) : ROOM_SHELL_COMPOSER_GAP_PX;
  return Math.ceil(rawHeight) + safeGap;
}

/** Clean room names by stripping control/bidi chars, collapsing spaces, and bounding code points. */
export function sanitizeRoomNameInput(raw: string, maxLength = DEFAULT_ROOM_NAME_MAX_LENGTH): string {
  const cleaned = stripControlAndCollapseWhitespace(raw);
  if (!cleaned) return "";
  const limit = Number.isFinite(maxLength) ? Math.max(1, Math.floor(maxLength)) : DEFAULT_ROOM_NAME_MAX_LENGTH;
  const chars = [...cleaned];
  if (chars.length <= limit) return cleaned;
  return chars.slice(0, limit).join("").trimEnd();
}

/** Reject prototype-pollution keys and malformed rule identifiers. */
export function isSafeRuleKey(key: string): boolean {
  const normalized = key.trim().toLowerCase();
  if (!normalized || FORBIDDEN_RULE_KEYS.has(normalized)) return false;
  if (hasUnsafeControlOrBidiChars(normalized) || ANY_WHITESPACE.test(normalized)) return false;
  return normalized.length <= 64;
}

/** Normalize template house-rule scopes and notes while blocking prototype pollution. */
export function normalizeTemplateHouseRules(
  scopes: Readonly<Record<string, string>>,
  notes: readonly string[],
): NormalizedHouseRules {
  const cleanScopes: Record<string, NormalizedHouseRuleDecision> = {};
  for (const [rawKey, rawDecision] of Object.entries(scopes)) {
    const key = rawKey.trim().toLowerCase();
    if (!isSafeRuleKey(key)) continue;
    if (rawDecision !== "ask" && rawDecision !== "cannot") continue;
    cleanScopes[key] = rawDecision;
  }
  const seenNotes = new Set<string>();
  const cleanNotes: string[] = [];
  for (const rawNote of notes) {
    const note = stripControlAndCollapseWhitespace(rawNote);
    if (!note || seenNotes.has(note)) continue;
    seenNotes.add(note);
    cleanNotes.push(note);
  }
  return { scopes: cleanScopes, notes: cleanNotes };
}

/** Return calm recommendation tag and audience hint for a template or blank room. */
export function buildTemplateRecommendationMeta(
  template: TemplateMetaLike | null,
): TemplateRecommendationMeta {
  if (!template) {
    return { tag: "自由协作", audienceHint: "适合先聊起来，之后随时再补规则" };
  }
  const key = `${template.key} ${template.name}`.toLowerCase();
  if (key.includes("code_review") || key.includes("review") || key.includes("评审")) {
    return { tag: "代码把关", audienceHint: "适合改动合并前的双人复核与风险清单" };
  }
  if (key.includes("brainstorm") || key.includes("头脑") || key.includes("创意")) {
    return { tag: "打开思路", audienceHint: "适合方案发散、选题拆解与可行性初筛" };
  }
  if (key.includes("debate") || key.includes("辩论")) {
    return { tag: "看清取舍", audienceHint: "适合重大决策前的正反推演与前提核对" };
  }
  if (key.includes("dev_team") || key.includes("开发") || key.includes("架构")) {
    return { tag: "推进任务", audienceHint: "适合持续跟进需求、进度与验收收口" };
  }
  return { tag: "常用模板", audienceHint: "已预设温和的沟通轮次与安全边界" };
}

/** Summarize autonomy/reversibility rule counts in plain language (Linear 2026 style). */
export function summarizeHouseRuleCounts(
  entries: readonly (readonly [string, string])[],
): HouseRuleCountsSummary {
  let ask = 0;
  let cannot = 0;
  for (const [, decision] of entries) {
    if (decision === "ask") ask += 1;
    else if (decision === "cannot") cannot += 1;
  }
  const total = ask + cannot;
  if (total === 0) {
    return { total: 0, ask: 0, cannot: 0, riskSummary: "暂无额外限制，敏感操作仍会先由你确认" };
  }
  if (cannot > 0 && ask > 0) {
    return { total, ask, cannot, riskSummary: `${ask} 项先问你，${cannot} 项默认不自动执行` };
  }
  if (cannot > 0) {
    return { total, ask: 0, cannot, riskSummary: `${cannot} 项高风险动作默认不自动执行` };
  }
  return { total, ask, cannot: 0, riskSummary: `${ask} 项外部动作执行前会先请你确认` };
}
