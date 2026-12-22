import {
  clampViewportWidth,
  safeOwnGet,
  stripControlAndBidi,
} from "../../domain/onboardingOverlaysAndHooksGuards";

export type MobileCommandTone = "jade" | "attn" | "neutral";

export type MobileCommandKindLike = "unlock" | "decide" | "review" | "blocked" | "reply";

export type HeaderActionId = "members" | "search" | "notify" | "invite" | "checklist" | "quiet" | "overflow" | "inspector";

export interface HeaderActionDescriptor {
  readonly id: HeaderActionId;
  readonly widthPx: number;
  readonly label: string;
}

export interface HeaderLayoutPlan {
  readonly compact: boolean;
  readonly viewportWidth: number;
  readonly visibleIds: readonly HeaderActionId[];
  readonly overflowIds: readonly HeaderActionId[];
  readonly reservedRightPx: number;
  readonly titleBudgetPx: number;
}

export interface MobileCommandLike {
  readonly id: string;
  readonly kind: MobileCommandKindLike;
  readonly label: string;
  readonly hint?: string;
}

export interface NormalizedMobileCommandQueue<T extends MobileCommandLike> {
  readonly uniqueVisible: readonly T[];
  readonly active: T | null;
  readonly total: number;
  readonly remaining: number;
  readonly queued: boolean;
  readonly completedCycle: boolean;
}

export type StallSeverity = "brief" | "moderate" | "extended";

export interface StalledRecoveryGuidance {
  readonly severity: StallSeverity;
  readonly tone: "neutral" | "attn";
  readonly headline: string;
  readonly detail: string;
  readonly durationLabel: string;
}

export type AttachmentDisplayKind = "image" | "pdf" | "code_patch" | "document" | "file";

export const MOBILE_COMPACT_HEADER_MAX_PX = 480;
export const MOBILE_HEADER_BREAKPOINT_PX = 767;
export const MOBILE_HEADER_LEFT_CHROME_PX = 48;
export const MOBILE_HEADER_RIGHT_PAD_PX = 2;
export const HEADER_TOUCH_TARGET_PX = 44;
export const HEADER_DESKTOP_TARGET_PX = 40;
export const MIN_READABLE_TITLE_PX = 140;

export const STALL_BRIEF_MAX_MS = 90_000;
export const STALL_MODERATE_MAX_MS = 300_000;

export const MOBILE_COMMAND_PRIORITY: Readonly<Record<MobileCommandKindLike, number>> = {
  unlock: 0,
  blocked: 1,
  decide: 2,
  review: 3,
  reply: 4,
};

const CONTROL_STRIP_KEEP = /[\u0000-\u001F\u007F-\u009F\u200E\u200F\u202A-\u202E\u2066-\u2069]/gu;
const WHITESPACE_RUN_RE = /\s+/gu;
void CONTROL_STRIP_KEEP;
void WHITESPACE_RUN_RE;

export function mobileCommandTone(kind: MobileCommandKindLike): MobileCommandTone {
  if (kind === "unlock" || kind === "review") return "jade";
  if (kind === "blocked" || kind === "decide") return "attn";
  return "neutral";
}

export function mobileCommandStatusLabel(kind: MobileCommandKindLike): string {
  if (kind === "unlock") return "已加密";
  if (kind === "blocked") return "需要处理";
  if (kind === "decide") return "等你拍板";
  if (kind === "review") return "待验收";
  return "有新消息";
}

export function normalizeMobileCommandQueue<T extends MobileCommandLike>(
  actions: readonly T[],
  completedIds: readonly string[],
  deferredIds: readonly string[],
): NormalizedMobileCommandQueue<T> {
  const completedSet = new Set(completedIds.filter((id) => id.length > 0));
  const seen = new Set<string>();
  const uniqueVisible: T[] = [];
  for (const action of actions) {
    if (!action.id || completedSet.has(action.id) || seen.has(action.id)) continue;
    seen.add(action.id);
    uniqueVisible.push(action);
  }
  uniqueVisible.sort(
    (left, right) => (safeOwnGet(MOBILE_COMMAND_PRIORITY, left.kind) ?? 99)
      - (safeOwnGet(MOBILE_COMMAND_PRIORITY, right.kind) ?? 99),
  );

  const total = uniqueVisible.length;
  if (total === 0) {
    return {
      uniqueVisible,
      active: null,
      total: 0,
      remaining: 0,
      queued: false,
      completedCycle: false,
    };
  }

  const visibleIdSet = new Set(uniqueVisible.map((item) => item.id));
  const deferredSet = new Set(deferredIds.filter((id) => visibleIdSet.has(id)));
  const firstOpen = uniqueVisible.find((item) => !deferredSet.has(item.id));
  const completedCycle = !firstOpen;
  const active = firstOpen ?? uniqueVisible[0];
  return {
    uniqueVisible,
    active,
    total,
    remaining: Math.max(0, total - 1),
    queued: total > 1,
    completedCycle,
  };
}

export function nextDeferredCommandIds(
  visibleIds: readonly string[],
  deferredIds: readonly string[],
  activeId: string,
): readonly string[] {
  const uniqueVisible: string[] = [];
  const seen = new Set<string>();
  for (const id of visibleIds) {
    if (!id || seen.has(id)) continue;
    seen.add(id);
    uniqueVisible.push(id);
  }
  if (uniqueVisible.length <= 1 || !seen.has(activeId)) return [];
  const next = new Set(deferredIds.filter((id) => seen.has(id)));
  if (uniqueVisible.every((id) => next.has(id))) {
    next.clear();
  }
  next.add(activeId);
  return next.size >= uniqueVisible.length ? [] : [...next];
}

export function sanitizeFiniteWidth(viewportWidth: number): number {
  if (!Number.isFinite(viewportWidth) || viewportWidth <= 0) return 0;
  return clampViewportWidth(viewportWidth, 0);
}

export function isCompactMobileHeaderWidth(viewportWidth: number): boolean {
  const width = sanitizeFiniteWidth(viewportWidth);
  return width > 0 && width <= MOBILE_COMPACT_HEADER_MAX_PX;
}

export function estimateCjkReadableWidth(text: string, fontSizePx = 15): number {
  const safeFont = Number.isFinite(fontSizePx) && fontSizePx > 0 ? fontSizePx : 15;
  const cleaned = sanitizeAttachmentHint(text);
  if (!cleaned) return 0;
  let units = 0;
  for (const char of cleaned) {
    const code = char.codePointAt(0) ?? 0;
    if (code <= 0x7f) {
      units += char === " " ? 0.3 : 0.56;
    } else if (code === 0x00b7) {
      units += 0.38;
    } else {
      units += 1.0;
    }
  }
  return Math.ceil(units * safeFont);
}

export function measureRoomTitleBudgetPx(
  viewportWidth: number,
  visibleActionWidths: readonly number[],
  reservedLeftPx = MOBILE_HEADER_LEFT_CHROME_PX,
  reservedRightPx = MOBILE_HEADER_RIGHT_PAD_PX,
): number {
  const width = sanitizeFiniteWidth(viewportWidth);
  const left = Number.isFinite(reservedLeftPx) && reservedLeftPx > 0 ? reservedLeftPx : 0;
  const right = Number.isFinite(reservedRightPx) && reservedRightPx > 0 ? reservedRightPx : 0;
  const actionsSum = visibleActionWidths.reduce(
    (sum, item) => sum + (Number.isFinite(item) && item > 0 ? item : 0),
    0,
  );
  return Math.max(0, Math.round(width - left - right - actionsSum));
}

export function planRoomHeaderActions({
  viewportWidth,
  hasChecklist = false,
  hasQuietControl = false,
  hasMembers = true,
  hasInvite = true,
  hasNotify = false,
  checklistLabelWidthPx = 68,
}: {
  viewportWidth: number;
  hasChecklist?: boolean;
  hasQuietControl?: boolean;
  hasMembers?: boolean;
  hasInvite?: boolean;
  hasNotify?: boolean;
  checklistLabelWidthPx?: number;
}): HeaderLayoutPlan {
  const width = sanitizeFiniteWidth(viewportWidth);
  const compact = isCompactMobileHeaderWidth(width);

  if (compact) {
    const overflowIds: HeaderActionId[] = [];
    if (hasMembers) overflowIds.push("members");
    if (hasInvite) overflowIds.push("invite");
    if (hasChecklist) overflowIds.push("checklist");
    if (hasQuietControl) overflowIds.push("quiet");

    const visibleIds: HeaderActionId[] = overflowIds.length > 0
      ? ["search", "overflow", "inspector"]
      : ["search", "inspector"];
    const actionWidths = visibleIds.map(() => HEADER_TOUCH_TARGET_PX);
    const reservedRightPx = actionWidths.reduce((sum, item) => sum + item, 0);
    return {
      compact: true,
      viewportWidth: width,
      visibleIds,
      overflowIds,
      reservedRightPx,
      titleBudgetPx: measureRoomTitleBudgetPx(width, actionWidths, MOBILE_HEADER_LEFT_CHROME_PX, MOBILE_HEADER_RIGHT_PAD_PX),
    };
  }

  const isTouch = width > 0 && width <= MOBILE_HEADER_BREAKPOINT_PX;
  const controlPx = isTouch ? HEADER_TOUCH_TARGET_PX : HEADER_DESKTOP_TARGET_PX;
  const visibleIds: HeaderActionId[] = [];
  const actionWidths: number[] = [];

  if (hasMembers) {
    visibleIds.push("members");
    actionWidths.push(isTouch ? HEADER_TOUCH_TARGET_PX : 76);
  }
  visibleIds.push("search");
  actionWidths.push(controlPx);

  if (!isTouch && hasNotify) {
    visibleIds.push("notify");
    actionWidths.push(controlPx);
  }
  if (hasInvite) {
    visibleIds.push("invite");
    actionWidths.push(isTouch ? HEADER_TOUCH_TARGET_PX : 72);
  }
  if (hasChecklist) {
    visibleIds.push("checklist");
    actionWidths.push(Math.max(controlPx, Math.round(Number.isFinite(checklistLabelWidthPx) ? checklistLabelWidthPx : 68)));
  }
  if (hasQuietControl) {
    visibleIds.push("quiet");
    actionWidths.push(controlPx);
  }
  visibleIds.push("inspector");
  actionWidths.push(isTouch ? HEADER_TOUCH_TARGET_PX : 104);

  const leftPad = isTouch ? MOBILE_HEADER_LEFT_CHROME_PX : 28;
  const rightPad = isTouch ? MOBILE_HEADER_RIGHT_PAD_PX : 16;
  const reservedRightPx = actionWidths.reduce((sum, item) => sum + item, 0);
  return {
    compact: false,
    viewportWidth: width,
    visibleIds,
    overflowIds: [],
    reservedRightPx,
    titleBudgetPx: measureRoomTitleBudgetPx(width, actionWidths, leftPad, rightPad),
  };
}

export function classifyStallSeverity(elapsedMs: number): StallSeverity {
  if (!Number.isFinite(elapsedMs) || elapsedMs < STALL_BRIEF_MAX_MS) return "brief";
  if (elapsedMs < STALL_MODERATE_MAX_MS) return "moderate";
  return "extended";
}

export function formatStallDurationZh(elapsedMs: number): string {
  if (!Number.isFinite(elapsedMs) || elapsedMs <= 0) return "刚刚";
  const totalSeconds = Math.floor(elapsedMs / 1000);
  if (totalSeconds < 60) return `已停 ${Math.max(1, totalSeconds)} 秒`;
  const totalMinutes = Math.floor(totalSeconds / 60);
  if (totalMinutes < 60) return `已停 ${totalMinutes} 分钟`;
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return minutes === 0 ? `已停 ${hours} 小时` : `已停 ${hours} 小时 ${minutes} 分钟`;
}

export function stalledRecoveryGuidance(elapsedMs: number, assistantName = "助手"): StalledRecoveryGuidance {
  const safeName = sanitizeAttachmentHint(assistantName) || "助手";
  const severity = classifyStallSeverity(elapsedMs);
  const durationLabel = formatStallDurationZh(elapsedMs);
  if (severity === "brief") {
    return {
      severity,
      tone: "neutral",
      headline: `${safeName} 暂时停住了`,
      detail: "先等片刻或补一句说明，它就会继续往下做。",
      durationLabel,
    };
  }
  if (severity === "moderate") {
    return {
      severity,
      tone: "attn",
      headline: `${durationLabel}，需要你定一下方向`,
      detail: "可以点继续、重试这一步，或在这句话里补齐缺少的条件。",
      durationLabel,
    };
  }
  return {
    severity,
    tone: "attn",
    headline: `${durationLabel}，建议换一种方式处理`,
    detail: "你可以重试这一步、换一位助手接手，或先放一放稍后再看。",
    durationLabel,
  };
}

export function sanitizeAttachmentHint(text: string): string {
  if (typeof text !== "string") return "";
  return stripControlAndBidi(text.replace(/[\r\n\t]+/gu, " ").replace(CONTROL_STRIP_KEEP, ""));
}

export function formatAttachmentBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  const safe = Math.floor(Math.min(bytes, Number.MAX_SAFE_INTEGER));
  if (safe < 1024) return `${safe} B`;
  const kb = safe / 1024;
  if (kb < 1024) return `${kb >= 100 ? Math.round(kb) : kb.toFixed(1).replace(/\.0$/u, "")} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${mb >= 100 ? Math.round(mb) : mb.toFixed(1).replace(/\.0$/u, "")} MB`;
  const gb = mb / 1024;
  return `${gb >= 100 ? Math.round(gb) : gb.toFixed(1).replace(/\.0$/u, "")} GB`;
}

export function classifyAttachmentKind(mimeType: string, fileName = ""): AttachmentDisplayKind {
  const mime = sanitizeAttachmentHint(mimeType).toLowerCase();
  const name = sanitizeAttachmentHint(fileName).toLowerCase();
  if (mime.startsWith("image/") || /\.(?:png|jpe?g|gif|webp|avif)$/u.test(name)) return "image";
  if (mime === "application/pdf" || name.endsWith(".pdf")) return "pdf";
  if (/\.(?:patch|diff)$/u.test(name) || mime === "text/x-diff" || mime === "text/x-patch") return "code_patch";
  if (mime.startsWith("text/") || /\.(?:md|txt|json|csv|ya?ml|toml|ts|tsx|js|jsx|py)$/u.test(name)) return "document";
  return "file";
}

export function truncateAttachmentFileName(fileName: string, maxChars = 28): string {
  const cleaned = sanitizeAttachmentHint(fileName).replace(/[\\/]+/gu, "-");
  if (!cleaned) return "未命名附件";
  const safeMax = Number.isFinite(maxChars) && maxChars >= 8 ? Math.floor(maxChars) : 28;
  const chars = Array.from(cleaned);
  if (chars.length <= safeMax) return cleaned;

  const dotIndex = cleaned.lastIndexOf(".");
  const rawExt = dotIndex > 0 && dotIndex < cleaned.length - 1 ? cleaned.slice(dotIndex) : "";
  const extChars = Array.from(rawExt);
  const keepExt = extChars.length > 0 && extChars.length <= 10 && extChars.length < safeMax - 4;
  if (!keepExt) {
    return `${chars.slice(0, safeMax - 1).join("")}…`;
  }
  const headBudget = Math.max(3, safeMax - extChars.length - 1);
  return `${chars.slice(0, headBudget).join("")}…${rawExt}`;
}
