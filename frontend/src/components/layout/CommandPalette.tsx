import { Command } from "cmdk";
import {
  Activity,
  AlertTriangle,
  Bot,
  Check,
  ClipboardCheck,
  FilePlus2,
  Folder,
  Hand,
  House,
  Keyboard,
  LockKeyhole,
  Monitor,
  Moon,
  RefreshCw,
  RotateCcw,
  ScrollText,
  Search,
  Settings,
  Sun,
  UserPlus,
  X,
} from "lucide-react";
import { Modal } from "glisse";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ComponentPropsWithRef, type KeyboardEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { getHomeSummary, roomsFromHomeSummary, type HomeSummaryResponse } from "../../lib/api";
import {
  buildWorkspaceAttention,
  parseAttentionSnoozeRecords,
  pruneAttentionSnoozes,
  serializeAttentionSnoozeRecords,
  splitAttentionItems,
  type AttentionItemVm,
  type AttentionSnoozeMap,
  type WorkspaceAttention,
} from "../../lib/domain/attentionQueue";
import {
  approvalCenterItemForAttention,
  commandPaletteFooterModel,
  COMMAND_PALETTE_LATER_STORAGE_KEY,
  COMMAND_PALETTE_LATER_UNDO_MS,
  createCommandPaletteLaterRecord,
  summarizeCommandPaletteBatches,
  undoableCommandPaletteBatchIds,
  type CommandPaletteBatch,
} from "../../lib/domain/commandPaletteActions";
import {
  COMMAND_PALETTE_PRIVACY_NOTE,
  COMMAND_PALETTE_RECENTS_STORAGE_KEY,
  commandPaletteEmptyStateModel,
  commandPaletteLoadingModel,
  isRecentRoom,
  normalizePaletteQuery,
  paletteEndIndex,
  paletteHomeIndex,
  paletteOptionDomId,
  paletteRowShortcut,
  parsePaletteRecentRoomIds,
  recordPaletteRecentRoom,
} from "../../lib/domain/commandPaletteSearch";
import {
  buildEmptyStateSuggestions,
  formatGroupCountLabel,
} from "../../lib/domain/commandPaletteAndPermissions";
import type { ApprovalDecisionAction } from "../../lib/domain/pendingRequests";
import { setThemePreference, useThemePreference, type ThemePreference } from "../../lib/theme";
import { HOME_SUMMARY_QUERY_KEY } from "../../hooks/useWorkspaceAttention";
import type { ApprovalCenterItem, ApprovalDecisionEntry } from "../../hooks/useApprovalCenter";
import type { RoomCommandEventDetail } from "../../hooks/room/useRoomWorkspace";
import type { Room } from "../../types/chat";
import { HOME_STATUS_LABELS, homePlainStatusRank, homeRoomStatusFrom, type HomePlainStatusKind } from "../home/plainStatus";
import "./CommandPalette.css";
import "../ui/glisseCompat";

type PaletteCommandId =
  | "home"
  | "create-room"
  | "agents"
  | "approvals"
  | "needs-you"
  | "shortcuts"
  | "working-assistants"
  | "toggle-theme"
  | "rescan-assistants"
  | "settings"
  | "pairing-guide";
type PaletteRoomCommandId = "room-lock" | "room-search" | "room-invite" | "room-rules" | "room-activity";

type PaletteEntry =
  | { kind: "attention"; key: string; label: string; hint: string; keywords: string; item: AttentionItemVm }
  | { kind: "command"; key: string; id: PaletteCommandId; label: string; hint: string; keywords: string; priority: number }
  | { kind: "room-action"; key: string; id: PaletteRoomCommandId; roomId: string; label: string; hint: string; keywords: string }
  | { kind: "room"; key: string; id: string; label: string; hint: string; keywords: string; status: HomePlainStatusKind }
  | { kind: "theme"; key: string; theme: ThemePreference; label: string; hint: string; keywords: string };

type PaletteGroupId = "rooms" | "attention" | "assistants" | "actions";

const PALETTE_GROUPS: readonly { id: PaletteGroupId; title: string; hint?: string }[] = [
  { id: "rooms", title: "快速切房" },
  { id: "attention", title: "等你处理" },
  { id: "assistants", title: "助手总览" },
  { id: "actions", title: "常用操作" },
];

function paletteGroupId(entry: PaletteEntry): PaletteGroupId {
  if (entry.kind === "room") return "rooms";
  if (entry.kind === "attention") return "attention";
  if (entry.kind === "command" && ["working-assistants", "agents", "rescan-assistants", "pairing-guide"].includes(entry.id)) {
    return "assistants";
  }
  return "actions";
}

function paletteGroupRank(entry: PaletteEntry): number {
  return PALETTE_GROUPS.findIndex((group) => group.id === paletteGroupId(entry));
}

interface WorkingAssistantTarget {
  roomId: string;
  roomName: string;
  seatId: string;
  seatName: string;
  updatedAt: string | null;
}

function globalCommandEntries({
  pendingApprovalCount,
  workingAssistants,
  nextTheme,
}: {
  pendingApprovalCount: number;
  workingAssistants: readonly WorkingAssistantTarget[];
  nextTheme: ThemePreference;
}): Extract<PaletteEntry, { kind: "command" }>[] {
  const workingCount = workingAssistants.length;
  const firstWorking = workingAssistants[0] ?? null;
  const themeLabel = nextTheme === "dark" ? "切换到深色外观" : "切换到浅色外观";
  return [
    {
      kind: "command",
      key: "command:home",
      id: "home",
      label: "去首页",
      hint: "回到房间总览",
      keywords: "去首页 首页 房间总览 回家 quzhuye qzy zhuye zy fangjianzonglan fjzl home",
      priority: 0,
    },
    {
      kind: "command",
      key: "command:create-room",
      id: "create-room",
      label: "新建房间",
      hint: "开一个协作房间",
      keywords: "新建房间 新建加密房间 新建 创建 房间 xinjianfangjian xjfj xinjianjiamifangjian xjjmfj create room n",
      priority: 1,
    },
    {
      kind: "command",
      key: "command:needs-you",
      id: "needs-you",
      label: "去等你处理",
      hint: "审批、卡住和待验收",
      keywords: "去等你处理 等你处理 等 审批 卡住 验收 需要 处理 qudengnichuli qdncl dengnichuli dncl chakanxuyaonichulideshi ckxynclds xuyaonichuli xyncl attention",
      priority: 2,
    },
    {
      kind: "command",
      key: "command:agents",
      id: "agents",
      label: "去助手页",
      hint: "管理云端和电脑助手",
      keywords: "去助手页 助手页 助手 接入 agents quzhushouye qzsy zhushouye zsy qujieruzhushou qjrzs jieruzhushou jrzs",
      priority: 3,
    },
    {
      kind: "command",
      key: "command:pairing-guide",
      id: "pairing-guide",
      label: "去电脑助手接入",
      hint: "打开安装指引和配对码",
      keywords: "去电脑助手接入 电脑助手 接入 配对 指引 安装 命令 qudiannaozhushoujieru qdnzsjr diannaozhushou dnzs jieru jr peidui pd pairing guide install",
      priority: 4,
    },
    {
      kind: "command",
      key: "command:settings",
      id: "settings",
      label: "打开设置",
      hint: "管理账号、安全和外观",
      keywords: "打开设置 设置 账号 安全 外观 dakaishezhi dksz shezhi sz zhanghao anquan waiguan settings preferences",
      priority: 5,
    },
    {
      kind: "command",
      key: "command:shortcuts",
      id: "shortcuts",
      label: "打开快捷键说明",
      hint: "查看键盘操作",
      keywords: "打开快捷键说明 查看快捷键说明 快捷键 键盘 说明 dakaikuaijiejianshuoming dkkjjjsm chakankuaijiejianshuoming ckkjjsm kuaijie kj shortcuts keyboard ?",
      priority: 6,
    },
    {
      kind: "command",
      key: "command:approvals",
      id: "approvals",
      label: pendingApprovalCount > 0 ? `待我拍板 ${pendingApprovalCount} 条` : "待我拍板",
      hint: pendingApprovalCount > 0 ? "看看有哪些申请等你决定" : "现在没有等你拍板的申请",
      keywords: "待我拍板 审批 拍板 批准 拒绝 等你处理 daiwopaiban dwpb shenpi sp paiban pb approvals approve reject",
      priority: 7,
    },
    {
      kind: "command",
      key: "command:working-assistants",
      id: "working-assistants",
      label: workingCount > 0 ? `正在干活的助手 ${workingCount} 位` : "正在干活的助手",
      hint: firstWorking ? `${firstWorking.seatName} 在「${firstWorking.roomName}」干活` : "现在没有正在干活的助手",
      keywords: "正在干活的助手 助手 干活 协作 zhengzaiganhuodezhushou zzghdzs zhushou zs working assistants agents",
      priority: 8,
    },
    {
      kind: "command",
      key: "command:toggle-theme",
      id: "toggle-theme",
      label: themeLabel,
      hint: "立即切换外观",
      keywords: "切换 深色 浅色 主题 外观 qiehuanqianseshensewaiguan qhqssswg qiehuandaoshensewaiguan qhdsswg qiehuandaoqiansewaiguan qhdqswg waiguan wg theme light dark",
      priority: 9,
    },
    {
      kind: "command",
      key: "command:rescan-assistants",
      id: "rescan-assistants",
      label: "重扫电脑助手",
      hint: "重新查找这台电脑上的助手",
      keywords: "重扫电脑助手 重新扫描 本电脑 连接程序 重扫 扫描 接入 chongsaodiannaozhushou csdnzs chongxinsaomiao cxsm qujieruyechongsaodiannaozhushou qjrycsdnzs rescan",
      priority: 10,
    },
  ];
}

const THEME_ENTRIES: readonly Extract<PaletteEntry, { kind: "theme" }>[] = [
  { kind: "theme", key: "theme:light", theme: "light", label: "浅色模式", hint: "立即切换外观", keywords: "主题 外观 浅色 qiansemoshi qsms light theme" },
  { kind: "theme", key: "theme:dark", theme: "dark", label: "深色模式", hint: "立即切换外观", keywords: "主题 外观 深色 shensemoshi ssms dark theme" },
  { kind: "theme", key: "theme:system", theme: "system", label: "跟随系统", hint: "立即切换外观", keywords: "主题 外观 系统 gensuixitong gsxt system theme" },
];

const ROOM_STATUS_PINYIN: Record<HomePlainStatusKind, string> = {
  decide: "dengnipaiban dnpb",
  review: "dengniyanshou dnys",
  working: "ganhuozhong ghz",
  idle: "kongxian kx",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isHomeSummaryResponse(value: unknown): value is HomeSummaryResponse {
  return isRecord(value) && Array.isArray(value.rooms) && isRecord(value.room_summaries);
}

function roomIdFromPath(pathname: string): string | null {
  const match = /^\/rooms\/([^/]+)/.exec(pathname);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

function attentionKeywords(item: AttentionItemVm): string {
  const common = `${item.title} ${item.detail ?? ""} ${item.roomName} ${item.primaryLabel} 等你处理`;
  if (item.kind === "approval") return `${common} 审批 拍板 加入 接入 qupaiban qpb`;
  if (item.kind === "blocked") return `${common} 卡住 助手 看看 kankan kk`;
  return `${common} 验收 完成 quyanshou qys`;
}

function attentionEntry(item: AttentionItemVm): Extract<PaletteEntry, { kind: "attention" }> {
  return {
    kind: "attention",
    key: `attention:${item.id}`,
    label: item.title,
    hint: item.detail ?? item.primaryLabel,
    keywords: attentionKeywords(item),
    item,
  };
}

function roomEntries(
  rooms: readonly Room[],
  attentionByRoom: WorkspaceAttention["byRoomId"] | undefined,
): Extract<PaletteEntry, { kind: "room" }>[] {
  return rooms.map((room) => {
    const attention = attentionByRoom?.get(room.id);
    const status = attention ? homeRoomStatusFrom(attention).kind : "idle";
    return {
      kind: "room",
      key: `room:${room.id}`,
      id: room.id,
      label: room.name,
      hint: room.description || "进入房间",
      keywords: `房间 进入 ${HOME_STATUS_LABELS[status]} ${ROOM_STATUS_PINYIN[status]}`,
      status,
    };
  });
}

function workStateTime(value: string | null): number {
  if (!value) return 0;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function workingAssistantTargets(summary: HomeSummaryResponse): WorkingAssistantTarget[] {
  return summary.rooms.flatMap((room) => {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary || roomSummary.role === "viewer") return [];
    const seatNameById = new Map(roomSummary.seats.map((seat) => [seat.seat_id, seat.agent_display_name]));
    return (roomSummary.workStates ?? [])
      .filter((state) => state.workState === "working")
      .map((state) => ({
        roomId: room.id,
        roomName: room.name,
        seatId: state.seatId,
        seatName: seatNameById.get(state.seatId)?.trim() || "一位助手",
        updatedAt: state.updatedAt,
      }));
  }).sort((left, right) => workStateTime(right.updatedAt) - workStateTime(left.updatedAt));
}

function roomActionEntries(room: Room): Extract<PaletteEntry, { kind: "room-action" }>[] {
  const entries: Extract<PaletteEntry, { kind: "room-action" }>[] = [
    { kind: "room-action", key: "room-action:search", id: "room-search", roomId: room.id, label: "搜索这个房间", hint: "在当前房间里查找", keywords: "搜索 查找 房间 sousuozhegefangjian sszgfj search" },
    { kind: "room-action", key: "room-action:invite", id: "room-invite", roomId: room.id, label: "邀请进这个房间", hint: "打开邀请", keywords: "邀请 成员 yaoqingjinzhegefangjian yqjzgfj invite" },
    { kind: "room-action", key: "room-action:rules", id: "room-rules", roomId: room.id, label: "打开房间规则", hint: "查看这个房间的约定", keywords: "规则 权限 房间 dakaifangjianguize dkfjgz rules" },
    { kind: "room-action", key: "room-action:activity", id: "room-activity", roomId: room.id, label: "打开房间活动", hint: "查看这个房间的进展", keywords: "活动 进展 记录 dakaifangjianhuodong dkfjhd activity" },
  ];
  if (room.transport === "xmtp") {
    entries.unshift({ kind: "room-action", key: "room-action:lock", id: "room-lock", roomId: room.id, label: "锁上这个房间", hint: "只收起这台设备上的聊天内容", keywords: "锁 上锁 锁定 加密 suoshangzhegefangjian sszgfj lock" });
  }
  return entries;
}

function normalizeFuzzyText(value: string): string {
  return value.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

function scoreText(text: string, query: string): number | null {
  const haystack = normalizeFuzzyText(text);
  const needle = query;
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

function entryScore(entry: PaletteEntry, query: string): number | null {
  if (!query) return 0;
  const triageQuery = ["等", "审批", "卡住", "验收"].some((term) => query.includes(term) || term.includes(query));
  if (entry.kind === "attention" && triageQuery && entry.keywords.includes(query)) return -2;
  const scores = [entry.label, entry.hint, ...entry.keywords.split(/\s+/u)]
    .map((text) => scoreText(text, query))
    .filter((score): score is number => score !== null);
  return scores.length ? Math.min(...scores) : null;
}

function entryKindRank(entry: PaletteEntry): number {
  switch (entry.kind) {
    case "attention": return 0;
    case "command": return 1;
    case "room-action": return 2;
    case "room": return 3;
    case "theme": return 4;
  }
}

function entryPriority(entry: PaletteEntry): number {
  if (entry.kind === "room") return homePlainStatusRank(entry.status);
  return entry.kind === "command" ? entry.priority : 0;
}

function defaultRank(entry: PaletteEntry): number {
  if (entry.kind === "room") return -1;
  if (entry.kind === "command") return 0;
  return entryKindRank(entry) + 1;
}

function dispatchRoomCommand(detail: RoomCommandEventDetail): void {
  window.dispatchEvent(new CustomEvent("parlor:room-command", { detail }));
}

function reducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function scrollCommandOptionIntoView(list: HTMLElement, item: HTMLElement): void {
  const listRect = list.getBoundingClientRect();
  const itemRect = item.getBoundingClientRect();
  const padding = 8;
  if (itemRect.top < listRect.top + padding) {
    list.scrollTop += itemRect.top - listRect.top - padding;
  } else if (itemRect.bottom > listRect.bottom - padding) {
    list.scrollTop += itemRect.bottom - listRect.bottom + padding;
  }
}

function approvalNameFromTitle(title: string): string {
  return /^(.+?)(?:想进入|想接入)/u.exec(title)?.[1]?.trim() ?? "";
}

function blockedNameFromTitle(title: string): string {
  return /里的(.+?)卡住了/u.exec(title)?.[1]?.trim() ?? "";
}

type PaletteTimeoutId = ReturnType<typeof window.setTimeout>;

type PaletteTimerRegistry = {
  active: Set<PaletteTimeoutId>;
  keyed: Map<string, PaletteTimeoutId>;
};

function createPaletteTimerRegistry(): PaletteTimerRegistry {
  return { active: new Set(), keyed: new Map() };
}

function clearPaletteTimer(registry: PaletteTimerRegistry, key: string): void {
  const timeout = registry.keyed.get(key);
  if (timeout === undefined) return;
  window.clearTimeout(timeout);
  registry.active.delete(timeout);
  registry.keyed.delete(key);
}

function schedulePaletteTimer(
  registry: PaletteTimerRegistry,
  key: string | null,
  callback: () => void,
  delayMs: number,
): void {
  if (key !== null) clearPaletteTimer(registry, key);
  const timeout = window.setTimeout(() => {
    registry.active.delete(timeout);
    if (key !== null && registry.keyed.get(key) === timeout) registry.keyed.delete(key);
    callback();
  }, delayMs);
  registry.active.add(timeout);
  if (key !== null) registry.keyed.set(key, timeout);
}

function clearPaletteTimers(registry: PaletteTimerRegistry): void {
  for (const timeout of registry.active) window.clearTimeout(timeout);
  registry.active.clear();
  registry.keyed.clear();
}

function focusableTarget(element: HTMLElement, timers: PaletteTimerRegistry): void {
  if (!element.matches("button, a, input, textarea, select, [tabindex]")) {
    element.setAttribute("tabindex", "-1");
  }
  element.scrollIntoView?.({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
  element.classList.add("parlor-command-focus");
  element.focus({ preventScroll: true });
  schedulePaletteTimer(timers, null, () => element.classList.remove("parlor-command-focus"), 1600);
}

function scheduleAttentionFocus(item: AttentionItemVm, timers: PaletteTimerRegistry): void {
  const timerKey = "attention-focus";
  let attempts = 0;
  const tryFocus = () => {
    if (typeof document === "undefined") return;
    attempts += 1;
    let target: HTMLElement | null = null;
    if (item.kind === "approval") {
      const applicant = approvalNameFromTitle(item.title);
      const cards = [...document.querySelectorAll<HTMLElement>('[data-stream-kind="decision"]')];
      target = cards.find((card) => applicant && card.getAttribute("aria-label")?.includes(applicant)) ?? cards[0] ?? null;
    } else if (item.kind === "blocked") {
      const assistant = blockedNameFromTitle(item.title);
      const rows = [...document.querySelectorAll<HTMLElement>(".wb-assistant-strip__row")];
      target = rows.find((row) => assistant && row.textContent?.includes(assistant)) ?? rows[0] ?? null;
    } else {
      target = document.querySelector<HTMLElement>(".wb-checklist-card");
    }
    if (target) {
      focusableTarget(target, timers);
      return;
    }
    if (attempts < 40) schedulePaletteTimer(timers, timerKey, tryFocus, 100);
  };
  schedulePaletteTimer(timers, timerKey, tryFocus, 60);
}

function readPaletteRecentRoomIds(): string[] {
  if (typeof window === "undefined") return [];
  try {
    return parsePaletteRecentRoomIds(window.localStorage.getItem(COMMAND_PALETTE_RECENTS_STORAGE_KEY));
  } catch {
    return [];
  }
}

function writePaletteRecentRoomIds(roomIds: readonly string[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(COMMAND_PALETTE_RECENTS_STORAGE_KEY, JSON.stringify(roomIds));
  } catch {
  }
}

function readCommandPaletteLaterRecords(): AttentionSnoozeMap {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.sessionStorage.getItem(COMMAND_PALETTE_LATER_STORAGE_KEY);
    if (!raw) return {};
    return parseAttentionSnoozeRecords(JSON.parse(raw), Date.now());
  } catch {
    return {};
  }
}

function writeCommandPaletteLaterRecords(records: AttentionSnoozeMap): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(COMMAND_PALETTE_LATER_STORAGE_KEY, serializeAttentionSnoozeRecords(records));
  } catch {
  }
}

function removeLaterRecords(records: AttentionSnoozeMap, itemIds: readonly string[]): AttentionSnoozeMap {
  const next = { ...records };
  for (const itemId of itemIds) delete next[itemId];
  return next;
}

function openPairingGuideOnAgentsPage(timers: PaletteTimerRegistry) {
  const timerKey = "agents-pairing-guide";
  const deadline = performance.now() + 3000;
  const tryOpen = () => {
    if (typeof document === "undefined") return;
    if (window.location.pathname !== "/agents") return;
    const details = document.querySelector<HTMLDetailsElement>("#install-pair-section");
    const summary = details?.querySelector<HTMLElement>("summary");
    if (details && summary) {
      details.open = true;
      focusableTarget(summary, timers);
      return;
    }
    if (performance.now() < deadline) schedulePaletteTimer(timers, timerKey, tryOpen, 50);
  };
  schedulePaletteTimer(timers, timerKey, tryOpen, 50);
}

function rescanOnAgentsPage(timers: PaletteTimerRegistry) {
  const timerKey = "agents-rescan";
  const deadline = performance.now() + 3000;
  const tryRescan = () => {
    if (typeof document === "undefined") return;
    if (window.location.pathname !== "/agents") return;
    const button = document.querySelector<HTMLButtonElement>("[data-command-rescan-assistants]");
    if (button && !button.disabled) {
      button.click();
      return;
    }
    if (performance.now() < deadline) schedulePaletteTimer(timers, timerKey, tryRescan, 50);
  };
  schedulePaletteTimer(timers, timerKey, tryRescan, 50);
}

function EntryIcon({ entry }: { entry: PaletteEntry }) {
  if (entry.kind === "room") return <Folder size={16} strokeWidth={1.8} />;
  if (entry.kind === "theme") {
    if (entry.theme === "light") return <Sun size={16} strokeWidth={1.8} />;
    if (entry.theme === "dark") return <Moon size={16} strokeWidth={1.8} />;
    return <Monitor size={16} strokeWidth={1.8} />;
  }
  if (entry.kind === "attention") {
    if (entry.item.kind === "approval") return <Hand size={16} strokeWidth={1.8} />;
    if (entry.item.kind === "blocked") return <AlertTriangle size={16} strokeWidth={1.8} />;
    return <ClipboardCheck size={16} strokeWidth={1.8} />;
  }
  if (entry.kind === "room-action") {
    if (entry.id === "room-lock") return <LockKeyhole size={16} strokeWidth={1.8} />;
    if (entry.id === "room-search") return <Search size={16} strokeWidth={1.8} />;
    if (entry.id === "room-invite") return <UserPlus size={16} strokeWidth={1.8} />;
    if (entry.id === "room-rules") return <ScrollText size={16} strokeWidth={1.8} />;
    return <Activity size={16} strokeWidth={1.8} />;
  }
  if (entry.id === "home") return <House size={16} strokeWidth={1.8} />;
  if (entry.id === "create-room") return <FilePlus2 size={16} strokeWidth={1.8} />;
  if (entry.id === "agents" || entry.id === "working-assistants") return <Bot size={16} strokeWidth={1.8} />;
  if (entry.id === "rescan-assistants") return <RefreshCw size={16} strokeWidth={1.8} />;
  if (entry.id === "toggle-theme") return entry.label.includes("浅色") ? <Sun size={16} strokeWidth={1.8} /> : <Moon size={16} strokeWidth={1.8} />;
  if (entry.id === "approvals" || entry.id === "needs-you") return <Hand size={16} strokeWidth={1.8} />;
  return <Keyboard size={16} strokeWidth={1.8} />;
}

function PaletteListElement(props: ComponentPropsWithRef<"div">) {
  return <div {...props} />;
}

export function CommandPalette({
  open,
  rooms,
  onClose,
  onCreateRoom,
  onShowShortcuts,
  approvalDecisionEntries,
  approvalDecisionErrors,
  approvalUndoWindowMs,
  onScheduleApprovalDecisions,
  onUndoApprovalDecisionBatch,
}: {
  open: boolean;
  rooms: readonly Room[];
  onClose: () => void;
  onCreateRoom: (initialRoomName?: string) => void;
  onShowShortcuts: () => void;
  approvalDecisionEntries: Readonly<Record<string, ApprovalDecisionEntry>>;
  approvalDecisionErrors: Readonly<Record<string, string>>;
  approvalUndoWindowMs: number;
  onScheduleApprovalDecisions: (items: readonly ApprovalCenterItem[], action: ApprovalDecisionAction) => string | null;
  onUndoApprovalDecisionBatch: (batchId: string) => void;
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const closeContinuationRef = useRef<(() => void) | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [paletteTimers] = useState(createPaletteTimerRegistry);
  const [query, setQuery] = useState("");
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [hotkeysArmed, setHotkeysArmed] = useState(false);
  const [selectedAttentionIds, setSelectedAttentionIds] = useState<readonly string[]>([]);
  const [paletteLaterRecords, setPaletteLaterRecords] = useState<AttentionSnoozeMap>(() => readCommandPaletteLaterRecords());
  const [recentRoomIds, setRecentRoomIds] = useState<string[]>(() => readPaletteRecentRoomIds());
  const [batches, setBatches] = useState<readonly CommandPaletteBatch[]>([]);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const laterBatchCounterRef = useRef(0);
  const normalizedQuery = normalizePaletteQuery(query);
  const summaryQuery = useQuery({
    queryKey: HOME_SUMMARY_QUERY_KEY,
    queryFn: getHomeSummary,
    subscribed: open,
    // The approvals page uses its own feed. Other workspace pages already load the shared summary.
    enabled: open && location.pathname === "/approvals",
    staleTime: 30_000,
    refetchInterval: 30_000,
    retry: false,
  });
  const { data: summary } = summaryQuery;
  const cachedSummary = isHomeSummaryResponse(summary) ? summary : null;
  const cachedRooms = useMemo(() => cachedSummary ? roomsFromHomeSummary(cachedSummary) : [], [cachedSummary]);
  const paletteRooms = cachedSummary ? cachedRooms : rooms;
  const workspaceAttention = useMemo(() => cachedSummary ? buildWorkspaceAttention(cachedSummary) : null, [cachedSummary]);
  const visibleAttentionItems = useMemo(() => {
    if (!workspaceAttention) return [];
    return splitAttentionItems(workspaceAttention.items, paletteLaterRecords, nowMs).activeItems;
  }, [workspaceAttention, paletteLaterRecords, nowMs]);
  const workingAssistants = useMemo(() => cachedSummary ? workingAssistantTargets(cachedSummary) : [], [cachedSummary]);
  const pendingApprovalCount = useMemo(
    () => workspaceAttention?.items.filter((item) => item.kind === "approval").length ?? 0,
    [workspaceAttention],
  );
  const themePreference = useThemePreference();
  const nextTheme = useMemo<ThemePreference>(() => {
    if (typeof document !== "undefined" && document.documentElement.dataset.theme === "dark") return "light";
    return "dark";
  }, [open, themePreference]);
  const commandEntries = useMemo(
    () => globalCommandEntries({ pendingApprovalCount, workingAssistants, nextTheme }),
    [nextTheme, pendingApprovalCount, workingAssistants],
  );
  const currentRoomId = roomIdFromPath(location.pathname);
  const currentRoom = currentRoomId ? paletteRooms.find((room) => room.id === currentRoomId) ?? null : null;

  const allEntries = useMemo<PaletteEntry[]>(() => [
      ...visibleAttentionItems.map(attentionEntry),
      ...(currentRoom ? roomActionEntries(currentRoom) : []),
      ...commandEntries,
      ...roomEntries(paletteRooms, workspaceAttention?.byRoomId),
      ...THEME_ENTRIES,
  ], [commandEntries, currentRoom, paletteRooms, visibleAttentionItems, workspaceAttention]);

  const entries = useMemo(() => {
    const rank = normalizedQuery ? entryKindRank : defaultRank;
    const rowsByGroup = new Map<PaletteGroupId, { entry: PaletteEntry; score: number; sourceIndex: number }[]>();
    for (const row of allEntries
      .map((entry, sourceIndex) => ({ entry, score: entryScore(entry, normalizedQuery), sourceIndex }))
      .filter((row): row is { entry: PaletteEntry; score: number; sourceIndex: number } => row.score !== null)) {
      const group = paletteGroupId(row.entry);
      rowsByGroup.set(group, [...rowsByGroup.get(group) ?? [], row]);
    }
    for (const rows of rowsByGroup.values()) {
      rows.sort((left, right) => {
        if (!normalizedQuery && left.entry.kind === "room" && right.entry.kind === "room") {
          const leftRecentIndex = recentRoomIds.indexOf(left.entry.id);
          const rightRecentIndex = recentRoomIds.indexOf(right.entry.id);
          const leftRecent = leftRecentIndex >= 0;
          const rightRecent = rightRecentIndex >= 0;
          if (leftRecent !== rightRecent) return leftRecent ? -1 : 1;
          const byStatus = entryPriority(left.entry) - entryPriority(right.entry);
          if (byStatus !== 0) return byStatus;
          if (leftRecent && rightRecent) return leftRecentIndex - rightRecentIndex;
          return left.sourceIndex - right.sourceIndex;
        }
        return left.score - right.score
          || rank(left.entry) - rank(right.entry)
          || entryPriority(left.entry) - entryPriority(right.entry)
          || left.entry.label.localeCompare(right.entry.label, "zh-CN");
      });
    }
    return PALETTE_GROUPS
      .map((group, groupIndex) => {
        const rows = rowsByGroup.get(group.id) ?? [];
        const bestScore = rows.length ? Math.min(...rows.map((row) => row.score)) : Number.POSITIVE_INFINITY;
        return { rows, bestScore, groupIndex };
      })
      .filter((group) => group.rows.length > 0)
      .sort((left, right) =>
        (normalizedQuery ? left.bestScore - right.bestScore : 0)
        || left.groupIndex - right.groupIndex,
      )
      .flatMap((group) => group.rows.map((row) => row.entry));
  }, [allEntries, normalizedQuery, recentRoomIds]);
  const groupedEntries = useMemo(() => {
    const groups: { id: PaletteGroupId; title: string; hint?: string; rows: { entry: PaletteEntry; index: number }[] }[] = [];
    entries.forEach((entry, index) => {
      const id = paletteGroupId(entry);
      let group = groups.find((candidate) => candidate.id === id);
      if (!group) {
        const meta = PALETTE_GROUPS.find((candidate) => candidate.id === id);
        if (!meta) return;
        group = { ...meta, rows: [] };
        groups.push(group);
      }
      group.rows.push({ entry, index });
    });
    return groups;
  }, [entries]);
  const active = Math.max(0, entries.findIndex((entry) => entry.key === activeKey));

  useEffect(() => () => clearPaletteTimers(paletteTimers), [paletteTimers]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const restoreFocus = () => {
      const target = returnFocusRef.current;
      const continuation = closeContinuationRef.current;
      returnFocusRef.current = null;
      closeContinuationRef.current = null;
      const active = document.activeElement;
      if (target?.isConnected && (active === document.body || dialog.contains(active))) target.focus({ preventScroll: true });
      continuation?.();
    };
    dialog.addEventListener("close", restoreFocus);
    return () => dialog.removeEventListener("close", restoreFocus);
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    closeContinuationRef.current = null;
    returnFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }, [open]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveKey(null);
    setHotkeysArmed(false);
    setSelectedAttentionIds([]);
    setNowMs(Date.now());
    setPaletteLaterRecords((current) => pruneAttentionSnoozes(current, Date.now()));
    const frame = window.requestAnimationFrame(() => inputRef.current?.focus());
    return () => window.cancelAnimationFrame(frame);
  }, [open]);

  useEffect(() => {
    writeCommandPaletteLaterRecords(paletteLaterRecords);
  }, [paletteLaterRecords]);

  useEffect(() => {
    const nextRestoreAt = Math.min(...Object.values(paletteLaterRecords).map((record) => record.restoreAtMs));
    if (!Number.isFinite(nextRestoreAt)) return;
    const timer = window.setTimeout(() => {
      setNowMs(Date.now());
      setPaletteLaterRecords((current) => pruneAttentionSnoozes(current, Date.now()));
    }, Math.max(0, nextRestoreAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [paletteLaterRecords]);

  useEffect(() => {
    const nextUndoAt = Math.min(...batches.flatMap((batch) => batch.undoableUntilMs === null ? [] : [batch.undoableUntilMs]));
    if (!Number.isFinite(nextUndoAt)) return;
    const timer = window.setTimeout(() => setNowMs(Date.now()), Math.max(0, nextUndoAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [batches]);

  useEffect(() => {
    const visibleIds = new Set(visibleAttentionItems.map((item) => item.id));
    setSelectedAttentionIds((current) => current.filter((itemId) => visibleIds.has(itemId)));
  }, [visibleAttentionItems]);

  useLayoutEffect(() => {
    if (!open) return;
    const list = listRef.current;
    if (!list) return;
    if (typeof list.scrollTo === "function") list.scrollTo({ top: 0 });
    else list.scrollTop = 0;
  }, [normalizedQuery, open]);

  useLayoutEffect(() => {
    if (!open) return;
    const list = listRef.current;
    const item = list?.querySelector<HTMLElement>(`[data-command-index="${active}"]`);
    if (list && item) scrollCommandOptionIntoView(list, item);
  }, [active, entries, open]);

  const activeEntry = entries[active] ?? null;
  const activeAttentionItem = activeEntry?.kind === "attention" ? activeEntry.item : null;
  const selectedAttentionItems = useMemo(() => {
    const byId = new Map(visibleAttentionItems.map((item) => [item.id, item] as const));
    return selectedAttentionIds
      .map((itemId) => byId.get(itemId))
      .filter((item): item is AttentionItemVm => Boolean(item));
  }, [selectedAttentionIds, visibleAttentionItems]);
  const selectedApprovalCount = selectedAttentionItems.filter((item) => (
    item.kind === "approval" && !approvalDecisionEntries[item.redemptionId]
  )).length;
  const selectedLaterCount = selectedAttentionItems.filter((item) => item.kind !== "approval").length;

  function approvalIsBusy(item: Extract<AttentionItemVm, { kind: "approval" }>): boolean {
    return Boolean(approvalDecisionEntries[item.redemptionId]);
  }

  function attentionIsBusy(item: AttentionItemVm): boolean {
    return item.kind === "approval" && approvalIsBusy(item);
  }

  function approvalTargetFor(item: Extract<AttentionItemVm, { kind: "approval" }>): ApprovalCenterItem | null {
    if (!cachedSummary) return null;
    return approvalCenterItemForAttention(
      item,
      cachedSummary.room_summaries[item.roomId]?.pending_redemptions ?? [],
    );
  }

  function triageCandidateItems(): AttentionItemVm[] {
    if (selectedAttentionItems.length > 0) return selectedAttentionItems;
    return activeAttentionItem ? [activeAttentionItem] : [];
  }

  function approvalTargetPairs(items: readonly AttentionItemVm[]): { attention: Extract<AttentionItemVm, { kind: "approval" }>; target: ApprovalCenterItem }[] {
    return items.flatMap((item) => {
      if (item.kind !== "approval" || approvalIsBusy(item)) return [];
      const target = approvalTargetFor(item);
      return target ? [{ attention: item, target }] : [];
    });
  }

  function moveToNextAttention(fromKey: string, processedItemIds: readonly string[]): void {
    const processed = new Set(processedItemIds);
    const attentionEntries = entries.filter((entry): entry is Extract<PaletteEntry, { kind: "attention" }> => entry.kind === "attention");
    const currentIndex = attentionEntries.findIndex((entry) => entry.key === fromKey);
    const ordered = currentIndex >= 0
      ? [...attentionEntries.slice(currentIndex + 1), ...attentionEntries.slice(0, currentIndex)]
      : attentionEntries;
    const next = ordered.find((entry) => entry.key !== fromKey && !processed.has(entry.item.id) && !attentionIsBusy(entry.item));
    if (next) setActiveKey(next.key);
  }

  function executeApprovalDecision(action: ApprovalDecisionAction): void {
    const pairs = approvalTargetPairs(triageCandidateItems());
    if (pairs.length === 0) return;
    const batchId = onScheduleApprovalDecisions(pairs.map(({ target }) => target), action);
    if (!batchId) return;
    const undoableUntilMs = Date.now() + approvalUndoWindowMs;
    setBatches((current) => [
      ...current,
      {
        id: batchId,
        action,
        itemIds: pairs.map(({ target }) => target.id),
        undoableUntilMs,
      },
    ]);
    const processedAttentionIds = pairs.map(({ attention }) => attention.id);
    setSelectedAttentionIds((current) => current.filter((itemId) => !processedAttentionIds.includes(itemId)));
    if (activeEntry) moveToNextAttention(activeEntry.key, processedAttentionIds);
  }

  function executeLater(): void {
    const items = triageCandidateItems().filter((item) => item.kind !== "approval" && !attentionIsBusy(item));
    if (items.length === 0) return;
    const startedAtMs = Date.now();
    setPaletteLaterRecords((current) => {
      const next = { ...current };
      for (const item of items) {
        const record = createCommandPaletteLaterRecord(item, startedAtMs);
        if (record) next[item.id] = record;
      }
      return next;
    });
    laterBatchCounterRef.current += 1;
    const batchId = `palette-later-${startedAtMs}-${laterBatchCounterRef.current}`;
    setBatches((current) => [
      ...current,
      {
        id: batchId,
        action: "later",
        itemIds: items.map((item) => item.id),
        undoableUntilMs: startedAtMs + COMMAND_PALETTE_LATER_UNDO_MS,
      },
    ]);
    const processedAttentionIds = items.map((item) => item.id);
    setSelectedAttentionIds((current) => current.filter((itemId) => !processedAttentionIds.includes(itemId)));
    if (activeEntry) moveToNextAttention(activeEntry.key, processedAttentionIds);
  }

  function toggleAttentionSelection(item: AttentionItemVm): void {
    if (attentionIsBusy(item)) return;
    setSelectedAttentionIds((current) => (
      current.includes(item.id)
        ? current.filter((itemId) => itemId !== item.id)
        : [...current, item.id]
    ));
  }

  function attentionRowState(item: AttentionItemVm): { label: string; tone: "intent" | "selected" | "undo" | "working" | "done" | "failed" } {
    if (item.kind === "approval") {
      const entry = approvalDecisionEntries[item.redemptionId];
      if (entry?.status === "undo") return { label: "已选好 · 可撤销", tone: "undo" };
      if (entry?.status === "submitting") return { label: "正在提交", tone: "working" };
      if (entry?.status === "succeeded") return { label: "已处理", tone: "done" };
      if (approvalDecisionErrors[item.redemptionId]) return { label: "未成功 · 可重试", tone: "failed" };
    }
    if (selectedAttentionIds.includes(item.id)) return { label: "已选中", tone: "selected" };
    return { label: item.primaryLabel, tone: "intent" };
  }

  function continueAfterClose(action: () => void) {
    closeContinuationRef.current = action;
  }

  function executeCommand(entry: Extract<PaletteEntry, { kind: "command" }>) {
    switch (entry.id) {
      case "home":
        navigate("/home");
        return;
      case "create-room":
        continueAfterClose(onCreateRoom);
        return;
      case "agents":
        navigate("/agents");
        return;
      case "rescan-assistants":
        if (location.pathname !== "/agents") navigate("/agents");
        rescanOnAgentsPage(paletteTimers);
        return;
      case "pairing-guide":
        if (location.pathname !== "/agents") navigate("/agents");
        openPairingGuideOnAgentsPage(paletteTimers);
        return;
      case "settings":
        navigate("/settings");
        return;
      case "approvals":
        navigate("/approvals");
        return;
      case "working-assistants": {
        const target = workingAssistants[0];
        if (target) {
          navigate(`/rooms/${encodeURIComponent(target.roomId)}?focus=assistant&seat=${encodeURIComponent(target.seatId)}`);
        } else {
          navigate("/agents");
        }
        return;
      }
      case "toggle-theme":
        setThemePreference(nextTheme);
        return;
      case "needs-you":
        navigate("/home");
        return;
      case "shortcuts":
        continueAfterClose(onShowShortcuts);
        return;
    }
  }

  function executeRoomAction(entry: Extract<PaletteEntry, { kind: "room-action" }>) {
    const encodedRoom = encodeURIComponent(entry.roomId);
    switch (entry.id) {
      case "room-lock":
        dispatchRoomCommand({ type: "room.lock" });
        return;
      case "room-search":
        dispatchRoomCommand({ type: "room.search" });
        return;
      case "room-invite":
        dispatchRoomCommand({ type: "room.invite" });
        return;
      case "room-rules":
        navigate(`/rooms/${encodedRoom}?panel=rules`);
        return;
      case "room-activity":
        navigate(`/rooms/${encodedRoom}?panel=activity`);
        return;
    }
  }

  function execute(entry: PaletteEntry) {
    if (entry.kind === "room") {
      const nextRecents = recordPaletteRecentRoom(recentRoomIds, entry.id);
      setRecentRoomIds(nextRecents);
      writePaletteRecentRoomIds(nextRecents);
      navigate(`/rooms/${encodeURIComponent(entry.id)}`);
    } else if (entry.kind === "attention") {
      navigate(entry.item.href);
      scheduleAttentionFocus(entry.item, paletteTimers);
    } else if (entry.kind === "command") {
      executeCommand(entry);
    } else if (entry.kind === "room-action") {
      executeRoomAction(entry);
    } else {
      setThemePreference(entry.theme);
    }
    onClose();
  }

  function handleInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) {
      event.stopPropagation();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setHotkeysArmed(true);
      if (entries.length > 0) {
        const direction = event.key === "ArrowDown" ? 1 : -1;
        setActiveKey(entries[(active + direction + entries.length) % entries.length].key);
      }
      return;
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      setHotkeysArmed(true);
      if (entries.length > 0) {
        const targetIndex = event.key === "Home" ? paletteHomeIndex(entries.length) : paletteEndIndex(entries.length);
        setActiveKey(entries[targetIndex].key);
      }
      return;
    }
    if (event.key === "Enter" && entries[active]) {
      event.preventDefault();
      execute(entries[active]);
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key === "*" && activeAttentionItem) {
      event.preventDefault();
      toggleAttentionSelection(activeAttentionItem);
      return;
    }
    const key = event.key.toLowerCase();
    const canUseTriageHotkeys = hotkeysArmed && (selectedAttentionItems.length > 0 || activeAttentionItem !== null);
    if (!canUseTriageHotkeys) return;
    if (key === "a" || key === "r") {
      event.preventDefault();
      executeApprovalDecision(key === "a" ? "approve" : "reject");
    } else if (key === "s") {
      event.preventDefault();
      executeLater();
    }
  }

  const batchCounts = summarizeCommandPaletteBatches(
    batches,
    approvalDecisionEntries,
    approvalDecisionErrors,
    nowMs,
  );
  const undoableBatchIds = undoableCommandPaletteBatchIds(batches, approvalDecisionEntries, nowMs);
  const hasBatchFeedback = batchCounts.processed + batchCounts.failed + batchCounts.undoable + batchCounts.inProgress > 0;
  const footerModel = commandPaletteFooterModel({
    subject: activeAttentionItem
      ? activeAttentionItem.kind === "approval" ? { kind: "approval" } : { kind: "attention" }
      : { kind: "navigation" },
    selectedCount: selectedAttentionItems.length,
    selectedApprovalCount,
    selectedLaterCount,
    quickKeysAvailable: hotkeysArmed && !(activeAttentionItem && attentionIsBusy(activeAttentionItem) && selectedAttentionItems.length === 0),
  });
  const emptyStateModel = commandPaletteEmptyStateModel(query);
  const summaryLoading = location.pathname === "/approvals" && summaryQuery.isPending;
  const loadingModel = commandPaletteLoadingModel({ isLoading: summaryLoading, entryCount: entries.length });
  const prevShowSkeletonRef = useRef(loadingModel.showSkeleton);
  const [revealedFromSkeleton, setRevealedFromSkeleton] = useState(false);

  useEffect(() => {
    if (prevShowSkeletonRef.current && !loadingModel.showSkeleton && entries.length > 0) {
      setRevealedFromSkeleton(true);
    } else if (loadingModel.showSkeleton) {
      setRevealedFromSkeleton(false);
    }
    prevShowSkeletonRef.current = loadingModel.showSkeleton;
  }, [loadingModel.showSkeleton, entries.length]);

  const activeOptionId = entries[active] ? (paletteOptionDomId(active) ?? undefined) : undefined;

  function undoPaletteBatch(batch: CommandPaletteBatch): void {
    if (batch.action === "later") {
      setPaletteLaterRecords((current) => removeLaterRecords(current, batch.itemIds));
    } else {
      onUndoApprovalDecisionBatch(batch.id);
    }
    setBatches((current) => current.filter((candidate) => candidate.id !== batch.id));
  }

  function undoAllUndoableBatches(): void {
    const undoable = new Set(undoableBatchIds);
    for (const batch of batches) {
      if (undoable.has(batch.id)) undoPaletteBatch(batch);
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={(next) => { if (!next) onClose(); }}
      className="command-palette"
      ref={dialogRef}
      closeButton={false}
      size="lg"
      aria-label="命令面板"
    >
      <Modal.Body className="command-palette__body">
        <div className="command-palette__search">
          <Search size={18} strokeWidth={1.8} aria-hidden="true" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => {
              const nextQuery = event.target.value;
              setQuery(nextQuery);
              setActiveKey(null);
              setHotkeysArmed(false);
            }}
            onKeyDown={handleInputKeyDown}
            placeholder="搜索房间、事项或操作"
            autoComplete="off"
            spellCheck={false}
            aria-label="搜索房间或命令"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded="true"
            aria-controls="command-palette-list"
            aria-activedescendant={activeOptionId}
          />
          <button type="button" aria-label="关闭命令面板" onClick={onClose}><X size={15} strokeWidth={1.9} /></button>
        </div>
        <p className="command-palette__privacy">
          <LockKeyhole size={13} strokeWidth={1.9} aria-hidden="true" />
          <span>{COMMAND_PALETTE_PRIVACY_NOTE}</span>
        </p>
        <Command className="pd-cmdk" shouldFilter={false} value={entries[active]?.key ?? ""} onValueChange={setActiveKey}
          label="命令面板" vimBindings={false} onKeyDown={(event) => {
            if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Home" || event.key === "End") event.preventDefault();
          }}>
          <Command.List asChild ref={listRef} label="可用命令">
            <PaletteListElement
              className="command-palette__list pd-cmdk__list"
              id="command-palette-list"
              data-skeleton-reveal={revealedFromSkeleton ? "true" : undefined}
              aria-activedescendant={undefined}
            >
              {loadingModel.showSkeleton && (
                <div className="command-palette__skeleton" role="status" aria-label={loadingModel.statusLabel}>
                  {Array.from({ length: loadingModel.skeletonRowCount }, (_, skeletonIndex) => (
                    <span className="command-palette__skeleton-row" key={skeletonIndex} aria-hidden="true" />
                  ))}
                </div>
              )}
              {groupedEntries.map((group) => (
                <Command.Group className="command-palette__group" key={group.id} value={group.id} heading={
                  <div className="command-palette__group-heading">
                    <span>{group.title}</span>
                    <small className="command-palette__group-count" aria-hidden="true">{formatGroupCountLabel(group.rows.length)}</small>
                    {group.hint && <kbd className="pd-kbd" aria-label={`按 ${group.hint} 快速切房`}>{group.hint}</kbd>}
                  </div>
                }>
                  {group.rows.map(({ entry, index }) => {
                  const attentionState = entry.kind === "attention" ? attentionRowState(entry.item) : null;
                  const batchSelected = entry.kind === "attention" && selectedAttentionIds.includes(entry.item.id);
                  const stateLabel = attentionState && attentionState.tone !== "intent" ? attentionState.label : null;
                  const rowShortcut = paletteRowShortcut(entry.kind, entry.kind === "command" ? entry.id : undefined);
                  return (
                  <Command.Item asChild value={entry.key} key={entry.key} onSelect={() => execute(entry)}>
                  <button
                    type="button"
                    id={`command-palette-option-${index}`}
                    data-command-index={index}
                    tabIndex={-1}
                    aria-label={entry.kind === "attention"
                      ? `${batchSelected ? "已选中，" : ""}${stateLabel ? `${stateLabel}，` : ""}${entry.item.primaryLabel}，${entry.label}，${entry.hint}`
                      : `${entry.label}，${entry.hint}${entry.kind === "room" ? `，${HOME_STATUS_LABELS[entry.status]}` : ""}`}
                    className={`command-palette__item pd-cmdk__item command-palette__item--${entry.kind}${entry.kind === "attention" ? ` command-palette__item--${entry.item.kind}` : ""}${index === active ? " command-palette__item--active" : ""}${batchSelected ? " command-palette__item--selected" : ""}${attentionState ? ` command-palette__item--state-${attentionState.tone}` : ""}`}
                  >
                    {entry.kind === "attention" && (
                      <span className={`command-palette__select${batchSelected ? " command-palette__select--selected" : ""}`} aria-hidden="true">
                        {batchSelected && <Check size={13} strokeWidth={2.2} />}
                      </span>
                    )}
                    <span className="command-palette__icon" aria-hidden="true"><EntryIcon entry={entry} /></span>
                    <span className="command-palette__copy"><strong>{entry.label}</strong><small>{entry.hint}</small></span>
                    {entry.kind === "room" ? (
                      <span className={`command-palette__status command-palette__status--${entry.status}`}>
                        {HOME_STATUS_LABELS[entry.status]}
                      </span>
                    ) : entry.kind === "attention" && attentionState ? (
                      <span className={`command-palette__intent command-palette__intent--${attentionState.tone}`}>{attentionState.label}</span>
                    ) : null}
                    {entry.kind === "room" && !normalizedQuery && isRecentRoom(entry.id, recentRoomIds) && (
                      <span className="command-palette__recent">最近</span>
                    )}
                    {rowShortcut && (
                      <kbd className="command-palette__shortcut pd-kbd" aria-hidden="true">
                        {rowShortcut}
                      </kbd>
                    )}
                  </button>
                  </Command.Item>
                  );
                  })}
                </Command.Group>
              ))}
              {entries.length === 0 && !loadingModel.showSkeleton && (
                emptyStateModel.queryLabel ? (
                <div className="command-palette__empty" role="status">
                  <strong className="command-palette__empty-title">{emptyStateModel.title}</strong>
                  <span className="command-palette__empty-query">「{emptyStateModel.queryLabel}」没有可直接打开的结果</span>
                  <p className="command-palette__empty-detail">{emptyStateModel.detail}</p>
                  <div className="command-palette__empty-actions">
                    <button
                      type="button"
                      className="command-palette__empty-action"
                      onClick={() => {
                        setQuery("");
                        setActiveKey(null);
                        setHotkeysArmed(false);
                        inputRef.current?.focus();
                      }}
                    >
                      {emptyStateModel.clearLabel}
                    </button>
                    <button
                      type="button"
                      className="command-palette__empty-action command-palette__empty-action--primary"
                      onClick={() => {
                        continueAfterClose(() => onCreateRoom(emptyStateModel.createRoomName ?? undefined));
                        onClose();
                      }}
                    >
                      {emptyStateModel.createLabel}
                    </button>
                  </div>
                  <div className="command-palette__empty-suggestions" aria-label="快捷搜索建议">
                    {buildEmptyStateSuggestions(query).map((suggestion) => (
                      <button
                        key={suggestion.id}
                        type="button"
                        className="command-palette__empty-chip"
                        onClick={() => {
                          setQuery(suggestion.query);
                          setActiveKey(null);
                          setHotkeysArmed(false);
                          inputRef.current?.focus();
                        }}
                      >
                        {suggestion.label}
                      </button>
                    ))}
                  </div>
                </div>
                ) : (
                  <p className="command-palette__empty">没有找到匹配操作</p>
                )
              )}
            </PaletteListElement>
          </Command.List>
        </Command>
        {hasBatchFeedback && (
          <div className="command-palette__result" role="status" aria-live="polite">
            <span className="command-palette__result-title">批量结果</span>
            <span className="command-palette__result-count command-palette__result-count--done">已处理 <strong>{batchCounts.processed}</strong></span>
            <span className={`command-palette__result-count${batchCounts.failed > 0 ? " command-palette__result-count--failed" : ""}`}>失败 <strong>{batchCounts.failed}</strong></span>
            <span className="command-palette__result-count">可撤销 <strong>{batchCounts.undoable}</strong></span>
            {batchCounts.inProgress > 0 && <span className="command-palette__result-count">处理中 <strong>{batchCounts.inProgress}</strong></span>}
            {batchCounts.undoable > 0 && (
              <button type="button" className="command-palette__undo" onClick={undoAllUndoableBatches}>
                <RotateCcw size={14} strokeWidth={2} aria-hidden="true" />
                撤销可撤销的 {batchCounts.undoable} 条
              </button>
            )}
          </div>
        )}
        <footer className="command-palette__footer">
          <div className="command-palette__hints" aria-label="当前可用快捷键">
            {footerModel.hints.map((hint, index) => (
              <span className="command-palette__hint-group" key={`${hint.key}-${hint.label}`}>
                {index > 0 && <span className="command-palette__hint-separator" aria-hidden="true"> · </span>}
                <span className="command-palette__hint">
                  <kbd className="pd-kbd">{hint.key}</kbd>
                  <span>{" "}{hint.label}</span>
                </span>
              </span>
            ))}
          </div>
          {footerModel.consequence && <p className="command-palette__consequence">{footerModel.consequence}</p>}
        </footer>
      </Modal.Body>
    </Modal>
  );
}
