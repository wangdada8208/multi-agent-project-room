/**
 * Pure domain helpers for Wave 208C (Direction C · Warm White / Warm Charcoal):
 * - Inline decision card state transitions & anti-double-submit locking (prototype-safe)
 * - @mention and /slash command ranking & safe keyboard wrap-around navigation
 * - Plain-language end-to-end encryption lock state summaries (zero jargon)
 * - Linear-time local search highlight slicing & result cycling (zero ReDoS)
 * - Calm Apple-grade spring curves & prefers-reduced-motion degradation bounds
 */

export type DecisionCardStatus = "pending" | "syncing" | "approved" | "denied" | "expired";
export type DecisionTransitionEvent = "approve" | "deny" | "sync_done" | "sync_failed" | "expire" | "reset";
export type RoomLockVisualState = "verified" | "member_unverified" | "offline_locked" | "connecting" | "locked";
export type RoomLockTone = "ok" | "warn" | "neutral";
export type MentionCandidateActor = "shortcut" | "local" | "cloud" | "human";

export interface DecisionTransitionResult {
  status: DecisionCardStatus;
  accepted: boolean;
  locked: boolean;
  announcement: string;
}

export interface DecisionActionGuardInput {
  status: DecisionCardStatus;
  busy: boolean;
  canDecide: boolean;
  locked?: boolean;
}

export interface DecisionActionGuardResult {
  canApprove: boolean;
  canDeny: boolean;
  disabledReason: string | null;
}

export interface MentionRankCandidate {
  id: string;
  name: string;
  actor: MentionCandidateActor;
  disabled?: boolean;
  status?: string;
}

export interface SlashCommandRankItem {
  id: string;
  label: string;
  hint: string;
  keywords: readonly string[];
}

export interface RoomLockSummaryInput {
  ready: boolean;
  connecting?: boolean;
  hasNewUnverifiedMember?: boolean;
  offline?: boolean;
  memberCount?: number;
}

export interface RoomLockSummary {
  state: RoomLockVisualState;
  badgeLabel: string;
  shortLabel: string;
  detailLine: string;
  tone: RoomLockTone;
  ariaLabel: string;
  isProtected: boolean;
}

export interface SearchHighlightSegment {
  text: string;
  match: boolean;
}

export interface SearchHighlightSlice {
  segments: SearchHighlightSegment[];
  matchCount: number;
  truncated: boolean;
}

export interface MotionSpringConfig {
  readonly stiffness: number;
  readonly damping: number;
  readonly mass: number;
}

export type CubicBezierTuple = readonly [number, number, number, number];

const CONTROL_OR_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu;
const PROTOTYPE_KEYS = new Set([
  "__proto__",
  "constructor",
  "prototype",
  "toString",
  "valueOf",
  "hasOwnProperty",
  "isPrototypeOf",
  "propertyIsEnumerable",
  "toLocaleString",
]);
const ENGINEERING_JARGON_RE =
  /\b(?:XMTP|AES|MLS|ciphertext|payload|SDK|API|RPC|hash|blob|token|WebSocket|envelope|inboxId|groupId|key\s*bundle)\b/iu;

export const CALM_STANDARD_BEZIER: CubicBezierTuple = [0.22, 0.9, 0.24, 1];
export const CALM_DRAWER_BEZIER: CubicBezierTuple = [0.32, 0.72, 0, 1];
export const MAX_CALM_DURATION_MS = 450;

export const DAMPED_SPRING_SNAPPY: MotionSpringConfig = Object.freeze({
  stiffness: 420,
  damping: 34,
  mass: 0.8,
});

export const DAMPED_SPRING_GENTLE: MotionSpringConfig = Object.freeze({
  stiffness: 300,
  damping: 30,
  mass: 1,
});

export const DAMPED_SPRING_DRAWER: MotionSpringConfig = Object.freeze({
  stiffness: 340,
  damping: 36,
  mass: 1,
});

function cleanText(raw: string): string {
  return raw.replace(/[\t\n\r]+/gu, " ").replace(CONTROL_OR_BIDI_RE, "").replace(/\s+/gu, " ").trim();
}

export function hasEngineeringJargon(text: string): boolean {
  return ENGINEERING_JARGON_RE.test(text);
}

export function isPrototypeKey(key: string): boolean {
  return PROTOTYPE_KEYS.has(key.trim());
}

export function sanitizeDecisionKey(raw: string, fallback = "decision-unknown"): string {
  const cleaned = cleanText(raw);
  if (!cleaned || isPrototypeKey(cleaned)) return fallback;
  return `key:${cleaned.slice(0, 128)}`;
}

export function createDecisionLockSet(initialKeys: Iterable<string> = []): ReadonlySet<string> {
  const next = new Set<string>();
  for (const raw of initialKeys) {
    const cleaned = cleanText(raw);
    if (cleaned && !isPrototypeKey(cleaned)) next.add(`key:${cleaned.slice(0, 128)}`);
  }
  return next;
}

export function isDecisionLocked(lockedKeys: ReadonlySet<string>, rawKey: string): boolean {
  const cleaned = cleanText(rawKey);
  if (!cleaned || isPrototypeKey(cleaned)) return true;
  return lockedKeys.has(`key:${cleaned.slice(0, 128)}`);
}

export function acquireDecisionLock(
  lockedKeys: ReadonlySet<string>,
  rawKey: string,
): { acquired: boolean; next: ReadonlySet<string>; key: string | null } {
  const cleaned = cleanText(rawKey);
  if (!cleaned || isPrototypeKey(cleaned)) {
    return { acquired: false, next: lockedKeys, key: null };
  }
  const safeKey = `key:${cleaned.slice(0, 128)}`;
  if (lockedKeys.has(safeKey)) {
    return { acquired: false, next: lockedKeys, key: safeKey };
  }
  const next = new Set(lockedKeys);
  next.add(safeKey);
  return { acquired: true, next, key: safeKey };
}

export function releaseDecisionLock(
  lockedKeys: ReadonlySet<string>,
  rawKey: string,
): ReadonlySet<string> {
  const cleaned = cleanText(rawKey);
  if (!cleaned || isPrototypeKey(cleaned)) return lockedKeys;
  const safeKey = `key:${cleaned.slice(0, 128)}`;
  if (!lockedKeys.has(safeKey)) return lockedKeys;
  const next = new Set(lockedKeys);
  next.delete(safeKey);
  return next;
}

export function decisionAriaAnnouncement(status: DecisionCardStatus, applicantName: string): string {
  const name = cleanText(applicantName) || "申请人";
  switch (status) {
    case "pending":
      return `等待你决定是否让 ${name} 加入`;
    case "syncing":
      return `正在为 ${name} 同步加密房间状态`;
    case "approved":
      return `已同意 ${name} 加入`;
    case "denied":
      return `已拒绝 ${name} 加入`;
    case "expired":
      return `${name} 的加入申请已过期`;
  }
}

export function transitionDecisionState(
  current: DecisionCardStatus,
  event: DecisionTransitionEvent,
  applicantName = "申请人",
): DecisionTransitionResult {
  let next: DecisionCardStatus = current;
  let accepted = false;

  if (current === "pending") {
    if (event === "approve") {
      next = "syncing";
      accepted = true;
    } else if (event === "deny") {
      next = "denied";
      accepted = true;
    } else if (event === "expire") {
      next = "expired";
      accepted = true;
    }
  } else if (current === "syncing") {
    if (event === "sync_done") {
      next = "approved";
      accepted = true;
    } else if (event === "sync_failed" || event === "reset") {
      next = "pending";
      accepted = true;
    }
  } else if (current === "expired" && event === "reset") {
    next = "pending";
    accepted = true;
  }

  return {
    status: next,
    accepted,
    locked: next !== "pending",
    announcement: decisionAriaAnnouncement(next, applicantName),
  };
}

export function decisionActionGuard(input: DecisionActionGuardInput): DecisionActionGuardResult {
  if (!input.canDecide) {
    return { canApprove: false, canDeny: false, disabledReason: "正在等房主处理" };
  }
  if (input.status === "syncing") {
    return { canApprove: false, canDeny: false, disabledReason: "正在同步房间状态，请稍候" };
  }
  if (input.status === "approved") {
    return { canApprove: false, canDeny: false, disabledReason: "已同意加入" };
  }
  if (input.status === "denied") {
    return { canApprove: false, canDeny: false, disabledReason: "已拒绝加入" };
  }
  if (input.status === "expired") {
    return { canApprove: false, canDeny: false, disabledReason: "申请已过期" };
  }
  if (input.busy || input.locked) {
    return { canApprove: false, canDeny: false, disabledReason: "正在提交决定，请勿重复点击" };
  }
  return { canApprove: true, canDeny: true, disabledReason: null };
}

export function isSafeImeConfirmKey(event: {
  key: string;
  isComposing?: boolean;
  keyCode?: number;
  nativeEvent?: { isComposing?: boolean };
}): boolean {
  if (event.isComposing || event.nativeEvent?.isComposing || event.keyCode === 229) return false;
  return event.key === "Enter" || event.key === "Tab";
}

export function resolveMenuActiveIndex(current: number, delta: number, count: number): number {
  if (!Number.isInteger(count) || count <= 0) return -1;
  const safeCurrent = Number.isInteger(current) ? current : 0;
  const safeDelta = Number.isInteger(delta) ? delta : 0;
  const normalized = ((safeCurrent + safeDelta) % count + count) % count;
  return normalized;
}

export function scoreMentionMatch(candidate: Pick<MentionRankCandidate, "name" | "actor" | "disabled">, query: string): number {
  const needle = cleanText(query).toLocaleLowerCase();
  const hay = cleanText(candidate.name).toLocaleLowerCase();
  if (!needle) {
    if (candidate.actor === "shortcut") return 100;
    if (candidate.disabled) return 10;
    return candidate.actor === "human" ? 40 : 60;
  }
  if (!hay) return -1;
  if (hay === needle) return 200;
  if (hay.startsWith(needle)) return 150;
  const wordStart = hay.indexOf(` ${needle}`);
  if (wordStart >= 0) return 120;
  if (hay.includes(needle)) return 80;
  return -1;
}

function mentionAvailabilityRank(candidate: MentionRankCandidate, workState?: string): number {
  if (candidate.disabled) return 4;
  if (candidate.status === "待入群") return 3;
  if (candidate.actor === "shortcut") return 0;
  if (candidate.actor === "human") return 2;
  if (workState === "working" || workState === "blocked") return 2;
  return 1;
}

export function rankMentionCandidates<T extends MentionRankCandidate>(
  candidates: readonly T[],
  query: string,
  workStates?: ReadonlyMap<string, string | undefined>,
  options?: { excludeDisabled?: boolean },
): T[] {
  const scored: Array<{ item: T; score: number; avail: number; index: number }> = [];
  for (let i = 0; i < candidates.length; i += 1) {
    const item = candidates[i];
    if (options?.excludeDisabled && item.disabled) continue;
    const score = scoreMentionMatch(item, query);
    if (score < 0) continue;
    const state = workStates?.get(item.id);
    scored.push({
      item,
      score,
      avail: mentionAvailabilityRank(item, state),
      index: i,
    });
  }
  scored.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score;
    if (a.avail !== b.avail) return a.avail - b.avail;
    return a.index - b.index;
  });
  return scored.map((entry) => entry.item);
}

export function rankSlashCommands<T extends SlashCommandRankItem>(
  commands: readonly T[],
  query: string,
): T[] {
  const needle = cleanText(query).toLocaleLowerCase();
  if (!needle) return [...commands];
  const scored: Array<{ item: T; score: number; index: number }> = [];
  for (let i = 0; i < commands.length; i += 1) {
    const item = commands[i];
    const label = cleanText(item.label).toLocaleLowerCase();
    const hint = cleanText(item.hint).toLocaleLowerCase();
    let score = -1;
    if (label === needle) score = 200;
    else if (label.startsWith(needle)) score = 150;
    else if (item.keywords.some((kw) => cleanText(kw).toLocaleLowerCase() === needle)) score = 140;
    else if (item.keywords.some((kw) => cleanText(kw).toLocaleLowerCase().startsWith(needle))) score = 120;
    else if (label.includes(needle)) score = 100;
    else if (item.keywords.some((kw) => cleanText(kw).toLocaleLowerCase().includes(needle))) score = 80;
    else if (hint.includes(needle)) score = 50;
    if (score >= 0) scored.push({ item, score, index: i });
  }
  scored.sort((a, b) => (b.score !== a.score ? b.score - a.score : a.index - b.index));
  return scored.map((entry) => entry.item);
}

export function safeMemberCount(raw: number | undefined): number {
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw < 0) return 0;
  return Math.floor(raw);
}

export function describeRoomLockPlainly(input: RoomLockSummaryInput): RoomLockSummary {
  const members = safeMemberCount(input.memberCount);
  const memberSuffix = members > 0 ? ` · 共 ${members} 位成员` : "";

  if (input.offline) {
    const badgeLabel = "离线已上锁";
    const detailLine = "当前没有网络，聊天内容仍保留在本机加密保护中。恢复连接后自动同步。";
    return {
      state: "offline_locked",
      badgeLabel,
      shortLabel: "已上锁",
      detailLine,
      tone: "neutral",
      ariaLabel: `${badgeLabel}，${detailLine}`,
      isProtected: true,
    };
  }

  if (input.connecting) {
    const badgeLabel = "正在连接加密";
    const detailLine = "连好前不会解开聊天内容，请稍等片刻。";
    return {
      state: "connecting",
      badgeLabel,
      shortLabel: "连接中",
      detailLine,
      tone: "neutral",
      ariaLabel: `${badgeLabel}，${detailLine}`,
      isProtected: false,
    };
  }

  if (!input.ready) {
    const badgeLabel = "加密未解锁";
    const detailLine = "重新解锁后，这台设备才能阅读和搜索历史消息。";
    return {
      state: "locked",
      badgeLabel,
      shortLabel: "未解锁",
      detailLine,
      tone: "neutral",
      ariaLabel: `${badgeLabel}，${detailLine}`,
      isProtected: false,
    };
  }

  if (input.hasNewUnverifiedMember) {
    const badgeLabel = "有新成员待核对";
    const detailLine = `房间已端到端加密${memberSuffix}，有新加入的成员或助手还没核对。`;
    return {
      state: "member_unverified",
      badgeLabel,
      shortLabel: "待核对",
      detailLine,
      tone: "warn",
      ariaLabel: `${badgeLabel}，${detailLine}`,
      isProtected: true,
    };
  }

  const badgeLabel = "已核对加密";
  const detailLine = `消息只在本房成员设备间解开${memberSuffix}，平台看不到内容。`;
  return {
    state: "verified",
    badgeLabel,
    shortLabel: "已核对",
    detailLine,
    tone: "ok",
    ariaLabel: `${badgeLabel}，${detailLine}`,
    isProtected: true,
  };
}

export function sliceSearchHighlight(
  text: string,
  query: string,
  options?: { maxSegments?: number; contextChars?: number },
): SearchHighlightSlice {
  const maxSegments = Math.max(1, Math.floor(options?.maxSegments ?? 40));
  const needle = query.trim();
  if (!text) return { segments: [], matchCount: 0, truncated: false };
  if (!needle) return { segments: [{ text, match: false }], matchCount: 0, truncated: false };

  const lowerText = text.toLocaleLowerCase();
  const lowerNeedle = needle.toLocaleLowerCase();
  const needleLen = lowerNeedle.length;
  if (needleLen === 0 || lowerText.length !== text.length) {
    // Unicode case-folding changed string length; fall back safely without misaligning slices
    const idx = lowerText.indexOf(lowerNeedle);
    if (idx < 0) return { segments: [{ text, match: false }], matchCount: 0, truncated: false };
    return { segments: [{ text, match: false }], matchCount: 1, truncated: true };
  }

  const rawRanges: Array<[number, number]> = [];
  let cursor = 0;
  while (cursor <= lowerText.length - needleLen) {
    const found = lowerText.indexOf(lowerNeedle, cursor);
    if (found < 0) break;
    rawRanges.push([found, found + needleLen]);
    cursor = found + needleLen;
  }

  if (rawRanges.length === 0) {
    return { segments: [{ text, match: false }], matchCount: 0, truncated: false };
  }

  let startOffset = 0;
  let endOffset = text.length;
  const contextChars = options?.contextChars;
  if (typeof contextChars === "number" && Number.isFinite(contextChars) && contextChars >= 0) {
    const first = rawRanges[0];
    startOffset = Math.max(0, first[0] - Math.floor(contextChars));
    endOffset = Math.min(text.length, first[1] + Math.floor(contextChars));
  }

  const segments: SearchHighlightSegment[] = [];
  let pos = startOffset;
  let truncated = startOffset > 0 || endOffset < text.length;

  for (const [matchStart, matchEnd] of rawRanges) {
    if (matchEnd <= startOffset) continue;
    if (matchStart >= endOffset) break;
    const clampedStart = Math.max(matchStart, startOffset);
    const clampedEnd = Math.min(matchEnd, endOffset);
    if (clampedStart > pos) {
      if (segments.length >= maxSegments - 1) {
        truncated = true;
        break;
      }
      segments.push({ text: text.slice(pos, clampedStart), match: false });
    }
    if (segments.length >= maxSegments) {
      truncated = true;
      break;
    }
    segments.push({ text: text.slice(clampedStart, clampedEnd), match: true });
    pos = clampedEnd;
  }

  if (pos < endOffset) {
    if (segments.length < maxSegments) {
      segments.push({ text: text.slice(pos, endOffset), match: false });
    } else {
      truncated = true;
    }
  }

  return { segments, matchCount: rawRanges.length, truncated };
}

export function stepSearchMatchIndex(currentIndex: number, total: number, delta: -1 | 1): number {
  if (!Number.isInteger(total) || total <= 0) return -1;
  const hasActive = Number.isInteger(currentIndex) && currentIndex >= 0 && currentIndex < total;
  const base = hasActive ? currentIndex : delta > 0 ? -1 : 0;
  return ((base + delta) % total + total) % total;
}

export function formatSearchPositionLabel(
  activeIndex: number,
  totalMatches: number,
  displayedCount: number,
): string {
  const safeTotal = Math.max(0, Math.floor(Number.isFinite(totalMatches) ? totalMatches : 0));
  const safeDisplayed = Math.max(0, Math.floor(Number.isFinite(displayedCount) ? displayedCount : 0));
  if (safeTotal === 0) return "没有找到匹配消息";
  const prefix = safeTotal > safeDisplayed
    ? `找到 ${safeTotal} 条结果，已显示最近 ${safeDisplayed} 条`
    : `找到 ${safeTotal} 条结果`;
  if (Number.isInteger(activeIndex) && activeIndex >= 0 && activeIndex < safeDisplayed) {
    return `${prefix} · 第 ${activeIndex + 1} 条`;
  }
  return prefix;
}

export function clampDurationMs(ms: number, maxMs = MAX_CALM_DURATION_MS): number {
  const ceiling = Number.isFinite(maxMs) && maxMs >= 0 ? maxMs : MAX_CALM_DURATION_MS;
  if (!Number.isFinite(ms) || ms <= 0) return 0;
  return Math.min(ms, ceiling);
}

export function computeDampingRatio(config: MotionSpringConfig): number {
  if (
    !Number.isFinite(config.stiffness) || config.stiffness <= 0
    || !Number.isFinite(config.damping) || config.damping <= 0
    || !Number.isFinite(config.mass) || config.mass <= 0
  ) {
    return Number.NaN;
  }
  return config.damping / (2 * Math.sqrt(config.stiffness * config.mass));
}

export function isRestrainedSpring(config: MotionSpringConfig): boolean {
  const ratio = computeDampingRatio(config);
  return Number.isFinite(ratio) && ratio >= 0.75 && ratio <= 1.35;
}

export function resolveTransitionForMotion<T extends object>(
  transition: T,
  reducedMotion: boolean,
): T | { readonly duration: 0 } {
  if (reducedMotion) return { duration: 0 } as const;
  return transition;
}

export function resolveLayoutMode(
  requestedLayout: boolean | "position" | "size" | "x" | "y" | "preserve-aspect",
  reducedMotion: boolean,
): false | "position" | "size" | "x" | "y" | "preserve-aspect" | true {
  if (reducedMotion) return false;
  return requestedLayout;
}

export function isValidCubicBezier(curve: CubicBezierTuple): boolean {
  if (curve.length !== 4) return false;
  if (!curve.every((n) => Number.isFinite(n))) return false;
  return curve[0] >= 0 && curve[0] <= 1 && curve[2] >= 0 && curve[2] <= 1;
}

export function resolveCubicBezier(curve: CubicBezierTuple): CubicBezierTuple {
  return isValidCubicBezier(curve) ? curve : CALM_STANDARD_BEZIER;
}
