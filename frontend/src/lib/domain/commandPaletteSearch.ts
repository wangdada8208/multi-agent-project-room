/**
 * 纯逻辑层：命令面板（Ctrl+K）的零状态、分组模糊匹配、全键盘导航、
 * 有出路的空状态与隐私白话边界。本模块不碰 DOM、不碰框架，
 * 组件只负责渲染与执行，排序/截断/环绕规则都收在这里便于属性测试。
 */

import {
  capInputLength,
  clampSafeInt,
  isDangerousPrototypeKey,
  MAX_PALETTE_QUERY_CHARS,
  normalizeBoundedQuery,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

export const COMMAND_PALETTE_RECENTS_STORAGE_KEY = "mapr-command-palette-recents";
export const COMMAND_PALETTE_RECENTS_LIMIT = 8;
export const COMMAND_PALETTE_PRIVACY_NOTE =
  "只在这台电脑已解锁的消息里查找，平台看不到聊天内容";

/** 面向用户文案里绝不能出现的工程术语（大小写不敏感）。 */
export const ENGINEERING_TERMS: readonly string[] = [
  "xmtp",
  "vault",
  "e2ee",
  "index",
  "payload",
  "token",
  "webhook",
  "rpc",
  "/api/",
  "redemption",
  "scope",
];

export function containsEngineeringTerm(text: string): boolean {
  const lowered = text.toLowerCase();
  return ENGINEERING_TERMS.some((term) => lowered.includes(term));
}

/** 搜索词规范化：全角转半角、统一小写、去掉所有空白，方便拼音与中文混输。 */
export function normalizePaletteQuery(value: string): string {
  value = capInputLength(stripControlAndZeroWidthChars(value), MAX_PALETTE_QUERY_CHARS);
  return value.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

function normalizeHaystack(value: string): string {
  return normalizeBoundedQuery(value, MAX_PALETTE_QUERY_CHARS * 4);
}

/**
 * 模糊评分（越小越靠前）：精确相等 -1，命中开头 0，子串命中 1，
 * 仅子序列命中 4，无命中返回 null。空查询返回 0（不额外加权）。
 */
export function scorePaletteFuzzyMatch(text: string, normalizedQuery: string): number | null {
  const haystack = normalizeHaystack(text);
  const needle = normalizedQuery;
  if (!needle) return 0;
  if (haystack === needle) return -1;
  const index = haystack.indexOf(needle);
  if (index === 0) return 0;
  if (index > 0) return 1;
  let position = 0;
  for (const character of Array.from(needle)) {
    position = haystack.indexOf(character, position);
    if (position < 0) return null;
    position += character.length;
  }
  return 4;
}

export function cleanRoomId(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const cleaned = value.trim();
  const stripped = stripControlAndZeroWidthChars(cleaned).trim();
  if (!stripped || isDangerousPrototypeKey(stripped)) return null;
  return cleaned.length > 0 ? cleaned : null;
}

/** 把外部存下来的「最近房间」解析成可信列表：去重、去空、限长。 */
export function parsePaletteRecentRoomIds(raw: unknown, limit = COMMAND_PALETTE_RECENTS_LIMIT): string[] {
  limit = clampSafeInt(limit, 0, 100, COMMAND_PALETTE_RECENTS_LIMIT);
  const parsed: unknown = typeof raw === "string"
    ? safeParseJson(raw)
    : raw;
  if (!Array.isArray(parsed)) return [];
  if (limit === 0) return [];
  const seen = new Set<string>();
  const result: string[] = [];
  for (const candidate of parsed) {
    const roomId = cleanRoomId(candidate);
    if (!roomId || seen.has(roomId)) continue;
    seen.add(roomId);
    result.push(roomId);
    if (result.length >= limit) break;
  }
  return result;
}

function safeParseJson(raw: string): unknown {
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return null;
  }
}

export function serializePaletteRecentRoomIds(roomIds: readonly string[]): string {
  return JSON.stringify(parsePaletteRecentRoomIds(roomIds));
}

/** 打开一个房间后把它移到最近列表最前；空 id 不改变列表。 */
export function recordPaletteRecentRoom(
  current: readonly string[],
  roomId: string,
  limit = COMMAND_PALETTE_RECENTS_LIMIT,
): string[] {
  const cleaned = cleanRoomId(roomId);
  const existing = parsePaletteRecentRoomIds(current, limit);
  if (!cleaned) return existing;
  return [cleaned, ...existing.filter((id) => id !== cleaned)].slice(0, limit);
}

/**
 * 零状态排序：最近访问的房间优先，其余保持原有相对顺序。
 * 未知 id（房间已删除）会被忽略，不会凭空造出不存在的房间行。
 */
export function orderRoomsByRecents<T extends { id: string }>(
  rooms: readonly T[],
  recentRoomIds: readonly string[],
  limit = COMMAND_PALETTE_RECENTS_LIMIT,
): T[] {
  const byId = new Map<string, T>();
  for (const room of rooms) {
    if (!byId.has(room.id)) byId.set(room.id, room);
  }
  const ordered: T[] = [];
  const used = new Set<string>();
  for (const roomId of parsePaletteRecentRoomIds(recentRoomIds, limit)) {
    const room = byId.get(roomId);
    if (!room || used.has(room.id)) continue;
    used.add(room.id);
    ordered.push(room);
  }
  for (const room of rooms) {
    if (used.has(room.id)) continue;
    used.add(room.id);
    ordered.push(room);
  }
  return ordered;
}

export function isRecentRoom(roomId: string, recentRoomIds: readonly string[]): boolean {
  return recentRoomIds.includes(roomId);
}

/** ↑/↓ 环绕：count 为 0 时没有选中项（-1）；单项时永远停在 0。 */
const finInt = (n: number, fb: number) => (Number.isFinite(n) ? Math.trunc(n) : fb);
export function movePaletteActiveIndex(currentIndex: number, delta: number, count: number): number {
  count = finInt(count, 0); delta = finInt(delta, 0); currentIndex = finInt(currentIndex, -1);
  if (count <= 0) return -1;
  const base = currentIndex >= 0 && currentIndex < count ? currentIndex : delta < 0 ? 0 : -1;
  return ((base + delta) % count + count) % count;
}
export function paletteHomeIndex(count: number): number { return count > 0 ? 0 : -1; }
export function paletteEndIndex(count: number): number { return count > 0 ? count - 1 : -1; }
export function resolvePaletteActiveIndex(currentIndex: number, count: number): number {
  count = finInt(count, 0); currentIndex = finInt(currentIndex, -1);
  if (count <= 0) return -1;
  if (currentIndex < 0) return 0;
  return Math.min(currentIndex, count - 1);
}
export function paletteOptionDomId(index: number): string | null { return index >= 0 ? `command-palette-option-${index}` : null; }

export type PaletteSearchGroupId = "rooms" | "attention" | "assistants" | "actions";

export interface PaletteSearchGroupMeta {
  id: PaletteSearchGroupId;
  /** 白话分组名：与界面既有四组保持一致。 */
  title: string;
}

export const PALETTE_SEARCH_GROUPS: readonly PaletteSearchGroupMeta[] = [
  { id: "rooms", title: "快速切房" },
  { id: "attention", title: "等你处理" },
  { id: "assistants", title: "助手总览" },
  { id: "actions", title: "常用操作" },
];

export type PaletteRowKind = "room" | "attention" | "command" | "room-action" | "theme";

export function paletteSearchGroupFor(kind: PaletteRowKind, commandId?: string): PaletteSearchGroupId {
  if (kind === "room") return "rooms";
  if (kind === "attention") return "attention";
  if (
    kind === "command" &&
    ["working-assistants", "agents", "rescan-assistants", "pairing-guide"].includes(commandId ?? "")
  ) {
    return "assistants";
  }
  return "actions";
}

/** 行尾安静的快捷键胶囊：新建房间给 N，其余可打开的行给 ↵，关闭提示给 Esc。 */
export type PaletteRowShortcut = "N" | "↵" | "Esc" | null;

export function paletteRowShortcut(kind: PaletteRowKind, commandId?: string): PaletteRowShortcut {
  if (kind === "command" && commandId === "create-room") return "N";
  if (kind === "room" || kind === "attention" || kind === "command" || kind === "room-action" || kind === "theme") {
    return "↵";
  }
  return null;
}

export interface PaletteEmptyStateModel {
  kind: "no-match";
  title: string;
  detail: string;
  /** 用户输入经清理后的名称（去首尾空白与控制字符），过长时截断展示。 */
  queryLabel: string;
  clearLabel: string;
  createLabel: string;
  /** 可直接拿去新建房间的名称；空输入时不提供新建出口。 */
  createRoomName: string | null;
}

const EMPTY_STATE_QUERY_LIMIT = 24;

function cleanPaletteQueryFull(value: string): string {
  value = capInputLength(value, MAX_PALETTE_QUERY_CHARS).replace(/[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/gu, "");
  return value
    .normalize("NFKC")
    .replace(/\s+/gu, " ")
    .replace(/[\u0000-\u001f\u007f]/gu, "")
    .trim();
}

export function cleanPaletteQueryLabel(value: string): string {
  const cleaned = cleanPaletteQueryFull(value);
  if (cleaned.length <= EMPTY_STATE_QUERY_LIMIT) return cleaned;
  return `${cleaned.slice(0, EMPTY_STATE_QUERY_LIMIT)}…`;
}

/**
 * 有出路的空状态：无匹配时永远给「清空搜索词」，
 * 输入非空时再给「用该名称新建房间」一步出口，绝不给死胡同。
 */
export function commandPaletteEmptyStateModel(query: string): PaletteEmptyStateModel {
  const queryLabel = cleanPaletteQueryLabel(query);
  const fullName = cleanPaletteQueryFull(query);
  return {
    kind: "no-match",
    title: "没有找到匹配操作",
    detail: "试试换个说法，或清空搜索词看看常用操作。",
    queryLabel,
    clearLabel: "清空搜索词",
    createLabel: queryLabel ? `用「${queryLabel}」新建房间` : "新建房间",
    createRoomName: fullName.length > 0 ? fullName.slice(0, 60) : null,
  };
}

/** 骨架行：固定行数与固定高度，加载完成前不跳动（零布局位移）。 */
export const COMMAND_PALETTE_SKELETON_ROW_COUNT = 4;

export interface PaletteLoadingModel {
  showSkeleton: boolean;
  skeletonRowCount: number;
  /** 屏幕阅读器播报文案，保持白话。 */
  statusLabel: string;
}

export function commandPaletteLoadingModel({
  isLoading,
  entryCount,
}: {
  isLoading: boolean;
  entryCount: number;
}): PaletteLoadingModel {
  const showSkeleton = isLoading && entryCount === 0;
  return {
    showSkeleton,
    skeletonRowCount: showSkeleton ? COMMAND_PALETTE_SKELETON_ROW_COUNT : 0,
    statusLabel: "正在加载房间和常用操作",
  };
}
