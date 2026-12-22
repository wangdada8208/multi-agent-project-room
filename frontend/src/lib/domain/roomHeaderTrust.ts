/**
 * Pure domain helpers for Wave 194C (Direction C):
 * Signal-style encryption trust copy, Raycast-style local search highlighting and shortcut catalog,
 * Linear-style member role grouping, private pinned bar summaries, and 1Password-style recovery drill state.
 *
 * No DOM, no React, no side effects. Zero engineering jargon in default user-facing strings.
 */

import type { SeatWorkState } from "../seatWorkStates";
import { excerptAroundMatch, splitTextMatches, type TextMatchPart } from "../textHighlight";
import {
  stableCompareStrings,
  stripControlCharacters,
  wrapCyclicIndex,
} from "../../domain/e2eeStorageAndTriageInvariants";

/* -------------------------------------------------------------------------- */
/*  1. Encryption trust (Signal-grade plain language)                         */
/* -------------------------------------------------------------------------- */

export type EncryptionTrustState = "ready" | "connecting" | "locked" | "plain" | "unverified";
export type EncryptionTrustTone = "jade" | "info" | "amber" | "neutral";

export interface EncryptionTrustInput {
  encrypted?: boolean;
  ready: boolean;
  connecting?: boolean;
  needsKeyConfirm?: boolean;
}

export interface EncryptionTrustSummary {
  state: EncryptionTrustState;
  tone: EncryptionTrustTone;
  badgeLabel: string;
  shortLabel: string;
  headerLabel: string;
  title: string;
  subtitle: string;
  audienceLine: string;
  keyStateLabel: string;
  checklist: readonly string[];
}

export const ENCRYPTION_JARGON_PATTERN =
  /\b(?:XMTP|MLS|AES|EIP-191|ciphertext|cipher|vault|payload|groupId|private key|secret key|webhook|rpc)\b|0x[0-9a-f]{8,}|[0-9a-f]{64}/iu;

export function hasEncryptionJargon(text: string): boolean {
  return ENCRYPTION_JARGON_PATTERN.test(text);
}

export function resolveEncryptionTrustState(input: EncryptionTrustInput): EncryptionTrustState {
  if (input.encrypted === false) return "plain";
  if (input.needsKeyConfirm) return "unverified";
  if (input.ready) return "ready";
  if (input.connecting) return "connecting";
  return "locked";
}

export function describeEncryptionTrust(input: EncryptionTrustInput): EncryptionTrustSummary {
  const state = resolveEncryptionTrustState(input);
  switch (state) {
    case "ready":
      return {
        state,
        tone: "jade",
        badgeLabel: "已端到端加密",
        shortLabel: "已加密",
        headerLabel: "只有房间里的人能看到",
        title: "这间房已端到端加密",
        subtitle: "消息和附件在离开这台设备前已加锁。",
        audienceLine: "端到端加密：只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
        keyStateLabel: "已在这台设备解锁；只保存在本机加密保管箱",
        checklist: [
          "只有房间里的人能解开，平台看不到聊天内容。",
          "图片和文件也会先在这台设备上加锁，再发给房间里的人。",
          "新成员或助手进入前，需要房主邀请。",
        ],
      };
    case "connecting":
      return {
        state,
        tone: "info",
        badgeLabel: "正在连接加密…",
        shortLabel: "连接中",
        headerLabel: "正在连接加密…",
        title: "正在连接加密",
        subtitle: "正在与本机安全环境建立连接，请稍候。",
        audienceLine: "正在连接加密；连好后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
        keyStateLabel: "正在准备；准备好前不会解开聊天",
        checklist: [
          "只有房间里的人能解开，平台看不到聊天内容。",
          "图片和文件也会先在这台设备上加锁，再发给房间里的人。",
          "新成员或助手进入前，需要房主邀请。",
        ],
      };
    case "unverified":
      return {
        state,
        tone: "amber",
        badgeLabel: "密钥待确认",
        shortLabel: "待确认",
        headerLabel: "密钥待确认",
        title: "成员设备变更，待你确认",
        subtitle: "确认前建议先不要发送敏感资料或密码。",
        audienceLine: "确认成员新设备后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
        keyStateLabel: "检测到新的设备标识，等待你当面或通过其他方式核对",
        checklist: [
          "确认是本人更换了手机或电脑后再继续分享重要文件。",
          "核对通过后，加密保护会恢复为正常状态。",
          "如有疑问，请先联系房主确认成员名单。",
        ],
      };
    case "plain":
      return {
        state,
        tone: "neutral",
        badgeLabel: "普通房间",
        shortLabel: "普通",
        headerLabel: "普通房间",
        title: "这是普通房间",
        subtitle: "适合公开讨论或非敏感协作，不启用设备锁。",
        audienceLine: "普通房间消息经房间服务同步，建议不要在此发送密码、私钥或私密证件。",
        keyStateLabel: "未启用本机锁",
        checklist: [
          "需要私密沟通时，可新建已加密房间。",
          "新成员或助手进入前，仍需要房主邀请。",
          "可随时在房间设置中查看当前成员名单。",
        ],
      };
    case "locked":
    default:
      return {
        state: "locked",
        tone: "amber",
        badgeLabel: "加密未解锁",
        shortLabel: "未解锁",
        headerLabel: "加密未解锁",
        title: "加密还未解锁",
        subtitle: "输入口令解锁后，这台设备就能查看历史消息。",
        audienceLine: "解锁后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
        keyStateLabel: "已收起；重新解锁后才能阅读",
        checklist: [
          "只有房间里的人能解开，平台看不到聊天内容。",
          "图片和文件也会先在这台设备上加锁，再发给房间里的人。",
          "新成员或助手进入前，需要房主邀请。",
        ],
      };
  }
}

export function formatIdentifierSafe(value: string | null | undefined, emptyFallback: string): string {
  const trimmed = value?.trim();
  return trimmed ? trimmed : emptyFallback;
}

export function redactIdentifierPreview(value: string | null | undefined, emptyFallback = "尚未生成"): string {
  const trimmed = value?.trim();
  if (!trimmed) return emptyFallback;
  if (trimmed.length <= 12) return trimmed;
  return `${trimmed.slice(0, 6)}…${trimmed.slice(-4)}`;
}

/* -------------------------------------------------------------------------- */
/*  2. Local room search highlight, safe excerpt & zero-match copy            */
/* -------------------------------------------------------------------------- */

export const LOCAL_SEARCH_PRIVACY_NOTE = "仅在本机已解密消息中搜索，不发往服务器";

export function safeSearchHighlightSegments(text: string, query: string): TextMatchPart[] {
  const safeText = typeof text === "string" ? text : "";
  const safeQuery = typeof query === "string" ? query : "";
  return splitTextMatches(safeText, safeQuery);
}

export function safeSearchExcerpt(text: string, query: string, maxLength = 132): string {
  const safeText = typeof text === "string" ? text : "";
  const safeQuery = typeof query === "string" ? query : "";
  const clamped = Number.isFinite(maxLength) ? Math.max(12, Math.floor(maxLength)) : 132;
  return excerptAroundMatch(safeText, safeQuery, clamped);
}

function sanitizeQueryPreview(query: string, maxChars = 24): string {
  const collapsed = stripControlCharacters(query, false).replace(/\s+/gu, " ").trim();
  if (collapsed.length <= maxChars) return collapsed;
  return `${collapsed.slice(0, Math.max(1, maxChars - 1))}…`;
}

export function roomSearchEmptyHint(query: string, encrypted: boolean, hasSenderFilter = false): string {
  const preview = sanitizeQueryPreview(query);
  if (!preview) {
    return encrypted ? LOCAL_SEARCH_PRIVACY_NOTE : "输入关键词查找房间里的历史消息。";
  }
  if (encrypted) {
    const filterHint = hasSenderFilter ? "，或切换回全部发送者" : "";
    return `这台设备已解开的消息里没有找到「${preview}」。试试更少的字${filterHint}。（${LOCAL_SEARCH_PRIVACY_NOTE}）`;
  }
  return `没有找到包含「${preview}」的消息。试试更少的字，或换个说法。`;
}

export function roomSearchCoverageText(
  range: { count: number; oldest: number; newest: number } | null,
  basePrivacyNote: string,
  formatDate: (ms: number) => string = (ms) => new Date(ms).toLocaleDateString("zh-CN"),
): string {
  if (!range || range.count <= 0) {
    return `这间房间暂时没有已加载的消息。${basePrivacyNote}（${LOCAL_SEARCH_PRIVACY_NOTE}）`;
  }
  const oldest = formatDate(range.oldest);
  const newest = formatDate(range.newest);
  const dates = oldest === newest ? oldest : `${oldest} 至 ${newest}`;
  return `搜索这间房间已加载的 ${range.count} 条消息（${dates}）。${basePrivacyNote}（${LOCAL_SEARCH_PRIVACY_NOTE}）`;
}

export function wrapSearchResultIndex(currentIndex: number, delta: -1 | 1, total: number): number {
  if (!Number.isFinite(total) || total <= 0) return -1;
  const count = Math.floor(total);
  const base = currentIndex >= 0 && currentIndex < count
    ? Math.floor(currentIndex)
    : delta > 0
      ? -1
      : 0;
  const wrapped = wrapCyclicIndex(base + delta, count);
  if (wrapped < 0) return -1;
  return (base + delta + count) % count;
}

/* -------------------------------------------------------------------------- */
/*  3. Shortcut catalog, platform modifiers & search filtering                */
/* -------------------------------------------------------------------------- */

export type ShortcutPlatform = "mac" | "other" | "both";

export interface ShortcutItem {
  readonly keys: string;
  readonly description: string;
}

export interface ShortcutGroup {
  readonly title: string;
  readonly items: readonly ShortcutItem[];
}

export interface ShortcutToken {
  readonly text: string;
  readonly kind: "key" | "sep";
}

export const SHORTCUT_GROUPS: readonly ShortcutGroup[] = [
  {
    title: "常去的地方",
    items: [
      { keys: "G 然后 H", description: "回到房间首页" },
      { keys: "G 然后 P", description: "去看待审批" },
      { keys: "G 然后 A", description: "去助手页" },
      { keys: "G 然后 U", description: "去第一件等你处理的事" },
      { keys: "N", description: "新建房间" },
      { keys: "?", description: "查看快捷键" },
      { keys: "/", description: "在首页找房间" },
    ],
  },
  {
    title: "换房间",
    items: [
      { keys: "J 或 ]", description: "去下一个房间（助手页只用 ]）" },
      { keys: "K 或 [", description: "去上一个房间（助手页只用 [）" },
      { keys: "Alt + ↓", description: "去下一个房间" },
      { keys: "Alt + ↑", description: "去上一个房间" },
      { keys: "↑ / ↓", description: "在左栏选房间" },
    ],
  },
  {
    title: "在房间里",
    items: [
      { keys: "⌘ / Ctrl + K", description: "搜索房间或找操作" },
      { keys: "/", description: "查看房间里能做的事" },
      { keys: "@", description: "写消息时选一位助手" },
      { keys: "⌘ / Ctrl + .", description: "打开或收起房间详情" },
      { keys: "Alt + M", description: "在聊天和交办之间切换" },
      { keys: "Enter", description: "发送消息" },
      { keys: "Shift + Enter", description: "换一行" },
      { keys: "Esc", description: "关掉当前弹窗" },
    ],
  },
  {
    title: "查找助手",
    items: [
      { keys: "/", description: "在助手页搜索" },
      { keys: "J / K", description: "选下一位或上一位助手" },
      { keys: "Enter", description: "进入选中助手的房间" },
    ],
  },
  {
    title: "处理审批",
    items: [
      { keys: "J 或 ↓", description: "选中下一条申请" },
      { keys: "K 或 ↑", description: "选中上一条申请" },
      { keys: "A", description: "同意当前选中的申请" },
      { keys: "R", description: "先看拒绝后果，再确认拒绝" },
      { keys: "Enter / Esc", description: "确认拒绝或返回列表" },
    ],
  },
  {
    title: "在页面里移动",
    items: [
      { keys: "F6 / Shift + F6", description: "在左栏、页面中间和右栏之间移动" },
    ],
  },
] as const;

export const SHORTCUT_TOTAL_COUNT: number = SHORTCUT_GROUPS.reduce((sum, group) => sum + group.items.length, 0);

export function detectShortcutPlatform(hint?: string | null): "mac" | "other" {
  const source = (hint ?? "").toLowerCase();
  if (/(mac|iphone|ipad|ipod|darwin)/u.test(source)) return "mac";
  return "other";
}

export function formatShortcutKeys(keys: string, platform: ShortcutPlatform): string {
  if (platform === "mac") return keys.replace(/⌘ \/ Ctrl/gu, "⌘").replace(/Alt/gu, "⌥");
  if (platform === "other") return keys.replace(/⌘ \/ Ctrl/gu, "Ctrl");
  return keys;
}

/**
 * Split a key string into visual keycap segments while preserving the exact concatenated textContent
 * (including spaces) so screen readers and DOM assertions see the exact human-readable shortcut.
 */
export function splitShortcutTokens(keys: string): ShortcutToken[] {
  const parts = keys.split(/(\s+然后\s+|\s+或\s+|\s+\+\s+|\s+\/\s+)/u).filter((part) => part.length > 0);
  if (parts.length <= 1) {
    return parts.map((part) => ({ text: part, kind: "key" as const }));
  }
  return parts.map((part) => {
    const trimmed = part.trim();
    const isSep = trimmed === "然后" || trimmed === "或" || trimmed === "+" || trimmed === "/";
    return { text: part, kind: isSep ? "sep" : "key" };
  });
}

function normalizeFilterText(value: string): string {
  return value.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

export function filterShortcutGroups(
  groups: readonly ShortcutGroup[],
  rawQuery: string,
  platform: ShortcutPlatform = "both",
): ShortcutGroup[] {
  const needle = normalizeFilterText(rawQuery);
  if (!needle) {
    return groups.map((group) => ({
      title: group.title,
      items: group.items.map((item) => ({
        keys: formatShortcutKeys(item.keys, platform),
        description: item.description,
      })),
    }));
  }
  const result: ShortcutGroup[] = [];
  for (const group of groups) {
    const groupMatched = normalizeFilterText(group.title).includes(needle);
    const items = group.items
      .map((item) => ({
        rawKeys: item.keys,
        keys: formatShortcutKeys(item.keys, platform),
        description: item.description,
      }))
      .filter((item) => (
        groupMatched
        || normalizeFilterText(item.description).includes(needle)
        || normalizeFilterText(item.rawKeys).includes(needle)
        || normalizeFilterText(item.keys).includes(needle)
      ))
      .map(({ keys, description }) => ({ keys, description }));
    if (items.length > 0) result.push({ title: group.title, items });
  }
  return result;
}

/* -------------------------------------------------------------------------- */
/*  4. Private pinned bar summary                                             */
/* -------------------------------------------------------------------------- */

export const PINNED_BAR_LABEL = "钉在房顶（只对我）";
export const PINNED_BAR_HINT = "只保存在这台设备上，别人看不到。";
export const PINNED_BAR_TAG = "仅我可见";

export function formatPinnedSummary(
  sender: string,
  excerpt: string,
  maxExcerptLength = 88,
): { sender: string; excerpt: string; truncated: boolean } {
  sender = stripControlCharacters(sender, true);
  excerpt = stripControlCharacters(excerpt, true);
  const safeSender = sender.replace(/\s+/gu, " ").trim() || "房间成员";
  const normalizedExcerpt = excerpt.replace(/\s+/gu, " ").trim();
  if (!normalizedExcerpt) {
    return { sender: safeSender, excerpt: "已钉住的消息", truncated: false };
  }
  const limit = Number.isFinite(maxExcerptLength) ? Math.max(8, Math.floor(maxExcerptLength)) : 88;
  if (normalizedExcerpt.length <= limit) {
    return { sender: safeSender, excerpt: normalizedExcerpt, truncated: false };
  }
  return {
    sender: safeSender,
    excerpt: `${normalizedExcerpt.slice(0, limit - 1).trimEnd()}…`,
    truncated: true,
  };
}

/* -------------------------------------------------------------------------- */
/*  5. Room members drawer role counts & stable ordering                      */
/* -------------------------------------------------------------------------- */

export interface MemberHumanLike {
  readonly id: string;
  readonly name: string;
  readonly isOwner?: boolean;
  readonly isMe?: boolean;
  readonly online: boolean;
}

export interface MemberAssistantLike {
  readonly id: string;
  readonly name: string;
  readonly origin: "cloud" | "local";
  readonly workState: SeatWorkState;
  readonly paused: boolean;
  readonly pending?: boolean;
}

export interface RoomMemberRoleCounts {
  humans: number;
  owners: number;
  collaborators: number;
  onlineHumans: number;
  offlineHumans: number;
  assistants: number;
  cloudAssistants: number;
  localAssistants: number;
  working: number;
  blocked: number;
  needsReview: number;
  needsAttention: number;
  paused: number;
  pendingEntry: number;
  readyAssistants: number;
}

export function countRoomMembersByRole(
  humans: readonly MemberHumanLike[],
  assistants: readonly MemberAssistantLike[],
): RoomMemberRoleCounts {
  const owners = humans.filter((h) => Boolean(h.isOwner)).length;
  const onlineHumans = humans.filter((h) => Boolean(h.online || h.isMe)).length;
  const cloudAssistants = assistants.filter((a) => a.origin === "cloud").length;
  const working = assistants.filter((a) => !a.paused && a.workState === "working").length;
  const blocked = assistants.filter((a) => !a.paused && a.workState === "blocked").length;
  const needsReview = assistants.filter((a) => !a.paused && a.workState === "needs_review").length;
  const paused = assistants.filter((a) => a.paused).length;
  const pendingEntry = assistants.filter((a) => Boolean(a.pending)).length;
  const readyAssistants = assistants.filter((a) => !a.paused && !a.pending).length;

  return {
    humans: humans.length,
    owners,
    collaborators: humans.length - owners,
    onlineHumans,
    offlineHumans: humans.length - onlineHumans,
    assistants: assistants.length,
    cloudAssistants,
    localAssistants: assistants.length - cloudAssistants,
    working,
    blocked,
    needsReview,
    needsAttention: blocked + needsReview,
    paused,
    pendingEntry,
    readyAssistants,
  };
}

export function formatMembersSummaryLine(counts: Pick<
  RoomMemberRoleCounts,
  "humans" | "assistants" | "working" | "needsAttention" | "pendingEntry"
>): string {
  const parts = [`${counts.humans} 位真人 · ${counts.assistants} 位助手`];
  if (counts.working > 0) parts.push(`${counts.working} 位正在干活`);
  if (counts.needsAttention > 0) parts.push(`${counts.needsAttention} 件等你处理`);
  if (counts.pendingEntry > 0) parts.push(`${counts.pendingEntry} 位待入房`);
  return parts.join(" · ");
}

export function sortDrawerHumans<T extends MemberHumanLike>(humans: readonly T[]): T[] {
  return [...humans].sort((a, b) => {
    const rank = (h: MemberHumanLike) => (h.isOwner ? 0 : h.isMe ? 1 : h.online ? 2 : 3);
    const diff = rank(a) - rank(b);
    if (diff !== 0) return diff;
    return a.name.localeCompare(b.name, "zh-CN") || stableCompareStrings(a.id, b.id);
  });
}

function assistantSortRank(a: MemberAssistantLike): number {
  if (a.paused) return 5;
  if (a.pending) return 4;
  switch (a.workState) {
    case "blocked": return 0;
    case "needs_review": return 1;
    case "working": return 2;
    case "idle":
    default:
      return 3;
  }
}

export function sortDrawerAssistants<T extends MemberAssistantLike>(assistants: readonly T[]): T[] {
  return [...assistants].sort((a, b) => {
    const diff = assistantSortRank(a) - assistantSortRank(b);
    if (diff !== 0) return diff;
    return a.name.localeCompare(b.name, "zh-CN") || stableCompareStrings(a.id, b.id);
  });
}

/* -------------------------------------------------------------------------- */
/*  6. Recovery drill pure state machine                                      */
/* -------------------------------------------------------------------------- */

export type RecoveryDrillStep = "write" | "try" | "family" | "passed";

export interface RecoveryDrillFlags {
  saved: boolean;
  tried: boolean;
  family: boolean;
  persistedPassedAt: number | null;
  passedAtMs: number | null;
}

export interface RecoveryDrillStateView {
  step: RecoveryDrillStep;
  completedCount: 0 | 1 | 2 | 3;
  effectiveSaved: boolean;
  effectiveTried: boolean;
  effectiveFamily: boolean;
  badgeText: string;
  passed: boolean;
}

export function recoveryPassedDateLabel(atMs: number): string {
  const date = new Date(atMs);
  return `演练通过 · ${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

export function resolveRecoveryDrillState(flags: RecoveryDrillFlags, nowMs = Date.now()): RecoveryDrillStateView {
  const effectiveSaved = Boolean(flags.saved);
  const effectiveTried = effectiveSaved && Boolean(flags.tried);
  const effectiveFamily = effectiveTried && Boolean(flags.family);
  const step: RecoveryDrillStep = effectiveFamily
    ? "passed"
    : effectiveTried
      ? "family"
      : effectiveSaved
        ? "try"
        : "write";
  const completedCount = (effectiveFamily ? 3 : effectiveTried ? 2 : effectiveSaved ? 1 : 0) as 0 | 1 | 2 | 3;
  const passedTimestamp = flags.persistedPassedAt ?? flags.passedAtMs ?? (effectiveFamily ? nowMs : null);
  const passed = step === "passed";
  const badgeText = passed && passedTimestamp !== null && Number.isFinite(passedTimestamp)
    ? recoveryPassedDateLabel(passedTimestamp)
    : "就差一步";

  return {
    step,
    completedCount,
    effectiveSaved,
    effectiveTried,
    effectiveFamily,
    badgeText,
    passed,
  };
}
