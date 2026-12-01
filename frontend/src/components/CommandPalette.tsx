import {
  Activity,
  AlertTriangle,
  Bot,
  ClipboardCheck,
  FilePlus2,
  Folder,
  Hand,
  Keyboard,
  LockKeyhole,
  Monitor,
  Moon,
  ScrollText,
  Search,
  Sun,
  UserPlus,
  X,
} from "lucide-react";
import { Modal, SearchField } from "glisse";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { roomsFromHomeSummary, type HomeSummaryResponse } from "../lib/api";
import { buildWorkspaceAttention, type AttentionItemVm } from "../lib/domain/attentionQueue";
import { setThemePreference, useThemePreference, type ThemePreference } from "../lib/theme";
import { HOME_SUMMARY_QUERY_KEY } from "../hooks/useWorkspaceAttention";
import type { RoomCommandEventDetail } from "../hooks/room/useRoomWorkspace";
import type { Room } from "../types/chat";
import "./CommandPalette.css";
import "./ui/glisseCompat";

type PaletteCommandId =
  | "create-room"
  | "agents"
  | "approvals"
  | "needs-you"
  | "shortcuts"
  | "working-assistants"
  | "toggle-theme";
type PaletteRoomCommandId = "room-lock" | "room-search" | "room-invite" | "room-rules" | "room-activity";

type PaletteEntry =
  | { kind: "attention"; key: string; label: string; hint: string; keywords: string; item: AttentionItemVm }
  | { kind: "command"; key: string; id: PaletteCommandId; label: string; hint: string; keywords: string; priority: number }
  | { kind: "room-action"; key: string; id: PaletteRoomCommandId; roomId: string; label: string; hint: string; keywords: string }
  | { kind: "room"; key: string; id: string; label: string; hint: string; keywords: string }
  | { kind: "theme"; key: string; theme: ThemePreference; label: string; hint: string; keywords: string };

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
      key: "command:approvals",
      id: "approvals",
      label: pendingApprovalCount > 0 ? `待我拍板 ${pendingApprovalCount} 条` : "待我拍板",
      hint: pendingApprovalCount > 0 ? "去审批决策台处理" : "现在没有待审批",
      keywords: "待我拍板 审批 拍板 批准 拒绝 等你处理 daiwopaiban dwpb shenpi sp approvals approve reject",
      priority: 0,
    },
    {
      kind: "command",
      key: "command:working-assistants",
      id: "working-assistants",
      label: workingCount > 0 ? `正在干活的助手 ${workingCount} 位` : "正在干活的助手",
      hint: firstWorking ? `${firstWorking.seatName} 在「${firstWorking.roomName}」干活` : "现在没有正在干活的助手",
      keywords: "正在干活的助手 助手 干活 协作 zhengzaiganhuodezhushou zzghdzs zhushou zs working assistants agents",
      priority: 1,
    },
    {
      kind: "command",
      key: "command:create-room",
      id: "create-room",
      label: "新建加密房间",
      hint: "开一个协作房间",
      keywords: "新建加密房间 新建 创建 加密 房间 xinjianjiamifangjian xjjmfj create encrypted room n",
      priority: 2,
    },
    {
      kind: "command",
      key: "command:toggle-theme",
      id: "toggle-theme",
      label: themeLabel,
      hint: "立即切换外观",
      keywords: "切换浅色深色外观 切换 深色 浅色 主题 外观 qiehuanqianseshensewaiguan qhqssswg waiguan wg theme light dark",
      priority: 3,
    },
    {
      kind: "command",
      key: "command:shortcuts",
      id: "shortcuts",
      label: "查看快捷键说明",
      hint: "打开快捷键卡片",
      keywords: "查看快捷键说明 快捷键 键盘 说明 chakankuaijiejianshuoming ckkjjjsm kuaijie kj shortcuts keyboard ?",
      priority: 4,
    },
    {
      kind: "command",
      key: "command:needs-you",
      id: "needs-you",
      label: "查看需要你处理的事",
      hint: "审批、卡住和待验收",
      keywords: "等 审批 卡住 验收 需要 处理 attention",
      priority: 8,
    },
    {
      kind: "command",
      key: "command:agents",
      id: "agents",
      label: "去接入助手",
      hint: "/agents",
      keywords: "助手 接入 agents jieruzhushou jrzs",
      priority: 9,
    },
  ];
}

const THEME_ENTRIES: readonly Extract<PaletteEntry, { kind: "theme" }>[] = [
  { kind: "theme", key: "theme:light", theme: "light", label: "浅色模式", hint: "立即切换外观", keywords: "主题 外观 浅色 light theme" },
  { kind: "theme", key: "theme:dark", theme: "dark", label: "深色模式", hint: "立即切换外观", keywords: "主题 外观 深色 dark theme" },
  { kind: "theme", key: "theme:system", theme: "system", label: "跟随系统", hint: "立即切换外观", keywords: "主题 外观 系统 system theme" },
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isHomeSummaryResponse(value: unknown): value is HomeSummaryResponse {
  return isRecord(value) && Array.isArray(value.rooms) && isRecord(value.room_summaries);
}

function useCachedHomeSummary(enabled: boolean): HomeSummaryResponse | null {
  const queryClient = useQueryClient();
  const subscribe = useCallback(
    (onStoreChange: () => void) => enabled ? queryClient.getQueryCache().subscribe(onStoreChange) : () => {},
    [enabled, queryClient],
  );
  const getSnapshot = useCallback(
    () => queryClient.getQueryData<HomeSummaryResponse | null>(HOME_SUMMARY_QUERY_KEY),
    [queryClient],
  );
  const cached = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return isHomeSummaryResponse(cached) ? cached : null;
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
  if (item.kind === "approval") return `${common} 审批 拍板 加入 接入`;
  if (item.kind === "blocked") return `${common} 卡住 助手 看看`;
  return `${common} 验收 完成`;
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

function roomEntries(rooms: readonly Room[]): Extract<PaletteEntry, { kind: "room" }>[] {
  return rooms.map((room) => ({
    kind: "room",
    key: `room:${room.id}`,
    id: room.id,
    label: room.name,
    hint: room.description || "进入房间",
    keywords: `${room.name} ${room.description ?? ""} 房间 进入`,
  }));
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
    { kind: "room-action", key: "room-action:search", id: "room-search", roomId: room.id, label: "搜索这个房间", hint: "在当前房间里查找", keywords: "搜索 查找 房间 search" },
    { kind: "room-action", key: "room-action:invite", id: "room-invite", roomId: room.id, label: "邀请进这个房间", hint: "打开邀请", keywords: "邀请 成员 invite" },
    { kind: "room-action", key: "room-action:rules", id: "room-rules", roomId: room.id, label: "打开房间规则", hint: "查看这个房间的约定", keywords: "规则 权限 房间 rules" },
    { kind: "room-action", key: "room-action:activity", id: "room-activity", roomId: room.id, label: "打开房间活动", hint: "查看这个房间的进展", keywords: "活动 进展 记录 activity" },
  ];
  if (room.transport === "xmtp") {
    entries.unshift({ kind: "room-action", key: "room-action:lock", id: "room-lock", roomId: room.id, label: "锁上这个房间", hint: "只收起这台设备上的聊天内容", keywords: "锁 上锁 锁定 加密 lock" });
  }
  return entries;
}

function normalizeFuzzyText(value: string): string {
  return value.toLowerCase().replace(/\s+/gu, "");
}

function scoreText(text: string, query: string): number | null {
  const haystack = normalizeFuzzyText(text);
  const needle = normalizeFuzzyText(query);
  if (!needle) return 0;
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
  if (entry.kind === "attention" && triageQuery && entry.keywords.includes(query)) return -1;
  const scores = [entry.label, entry.hint, entry.keywords]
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

function commandPriority(entry: PaletteEntry): number {
  return entry.kind === "command" ? entry.priority : 0;
}

function dispatchRoomCommand(detail: RoomCommandEventDetail): void {
  window.dispatchEvent(new CustomEvent("parlor:room-command", { detail }));
}

function reducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function approvalNameFromTitle(title: string): string {
  return /^(.+?)(?:想进入|想接入)/u.exec(title)?.[1]?.trim() ?? "";
}

function blockedNameFromTitle(title: string): string {
  return /里的(.+?)卡住了/u.exec(title)?.[1]?.trim() ?? "";
}

function focusableTarget(element: HTMLElement): void {
  if (!element.matches("button, a, input, textarea, select, [tabindex]")) {
    element.setAttribute("tabindex", "-1");
  }
  element.scrollIntoView?.({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
  element.classList.add("parlor-command-focus");
  element.focus({ preventScroll: true });
  window.setTimeout(() => element.classList.remove("parlor-command-focus"), 1600);
}

function scheduleAttentionFocus(item: AttentionItemVm): void {
  let attempts = 0;
  const tryFocus = () => {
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
      focusableTarget(target);
      return;
    }
    if (attempts < 40) window.setTimeout(tryFocus, 100);
  };
  window.setTimeout(tryFocus, 60);
}

function scheduleWorkingAssistantFocus(targetAssistant: WorkingAssistantTarget): void {
  let attempts = 0;
  const tryFocus = () => {
    attempts += 1;
    const rows = [...document.querySelectorAll<HTMLElement>(".wb-assistant-strip__row")];
    const target = rows.find((row) => (
      row.classList.contains("wb-assistant-strip__row--working") && row.textContent?.includes(targetAssistant.seatName)
    )) ?? rows.find((row) => row.classList.contains("wb-assistant-strip__row--working")) ?? null;
    if (target) {
      focusableTarget(target);
      return;
    }
    if (attempts < 40) window.setTimeout(tryFocus, 100);
  };
  window.setTimeout(tryFocus, 60);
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
  if (entry.id === "create-room") return <FilePlus2 size={16} strokeWidth={1.8} />;
  if (entry.id === "agents" || entry.id === "working-assistants") return <Bot size={16} strokeWidth={1.8} />;
  if (entry.id === "toggle-theme") return entry.label.includes("浅色") ? <Sun size={16} strokeWidth={1.8} /> : <Moon size={16} strokeWidth={1.8} />;
  if (entry.id === "approvals" || entry.id === "needs-you") return <Hand size={16} strokeWidth={1.8} />;
  return <Keyboard size={16} strokeWidth={1.8} />;
}

export function CommandPalette({ open, rooms, onClose, onCreateRoom, onShowShortcuts }: {
  open: boolean;
  rooms: readonly Room[];
  onClose: () => void;
  onCreateRoom: () => void;
  onShowShortcuts: () => void;
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const restoreFocusRef = useRef<HTMLElement | null>(null);
  const wasOpenRef = useRef(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const normalizedQuery = query.trim().toLowerCase();
  const cachedSummary = useCachedHomeSummary(open);
  const cachedRooms = useMemo(() => cachedSummary ? roomsFromHomeSummary(cachedSummary) : [], [cachedSummary]);
  const paletteRooms = cachedSummary ? cachedRooms : rooms;
  const attentionItems = useMemo(() => cachedSummary ? buildWorkspaceAttention(cachedSummary).items : [], [cachedSummary]);
  const workingAssistants = useMemo(() => cachedSummary ? workingAssistantTargets(cachedSummary) : [], [cachedSummary]);
  const pendingApprovalCount = useMemo(
    () => attentionItems.filter((item) => item.kind === "approval").length,
    [attentionItems],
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

  const entries = useMemo(() => {
    const all: PaletteEntry[] = [
      ...attentionItems.map(attentionEntry),
      ...(currentRoom ? roomActionEntries(currentRoom) : []),
      ...commandEntries,
      ...roomEntries(paletteRooms),
      ...THEME_ENTRIES,
    ];
    return all
      .map((entry) => ({ entry, score: entryScore(entry, normalizedQuery) }))
      .filter((row): row is { entry: PaletteEntry; score: number } => row.score !== null)
      .sort((left, right) =>
        left.score - right.score
        || entryKindRank(left.entry) - entryKindRank(right.entry)
        || commandPriority(left.entry) - commandPriority(right.entry)
        || left.entry.label.localeCompare(right.entry.label, "zh-CN"),
      )
      .map((row) => row.entry)
      .slice(0, 12);
  }, [attentionItems, commandEntries, currentRoom, normalizedQuery, paletteRooms]);

  useEffect(() => {
    if (open && !wasOpenRef.current) {
      restoreFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    }
    if (!open && wasOpenRef.current) {
      const target = restoreFocusRef.current;
      restoreFocusRef.current = null;
      if (target?.isConnected) target.focus({ preventScroll: true });
    }
    wasOpenRef.current = open;
  }, [open]);

  useEffect(() => () => {
    const target = restoreFocusRef.current;
    restoreFocusRef.current = null;
    if (target?.isConnected) target.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActive(0);
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }, [open]);

  useEffect(() => {
    setActive(0);
  }, [normalizedQuery]);

  useEffect(() => {
    if (active >= entries.length) setActive(0);
  }, [active, entries.length]);

  useEffect(() => {
    if (!open) return;
    const item = listRef.current?.querySelector<HTMLElement>(`[data-command-index="${active}"]`);
    item?.scrollIntoView?.({ block: "nearest" });
  }, [active, entries.length, open]);

  if (!open) return null;

  function executeCommand(entry: Extract<PaletteEntry, { kind: "command" }>) {
    switch (entry.id) {
      case "create-room":
        onCreateRoom();
        return;
      case "agents":
        navigate("/agents");
        return;
      case "approvals":
        navigate("/approvals");
        return;
      case "working-assistants": {
        const target = workingAssistants[0];
        if (target) {
          navigate(`/rooms/${encodeURIComponent(target.roomId)}`);
          scheduleWorkingAssistantFocus(target);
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
        onShowShortcuts();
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
      navigate(`/rooms/${encodeURIComponent(entry.id)}`);
    } else if (entry.kind === "attention") {
      navigate(entry.item.href);
      scheduleAttentionFocus(entry.item);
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
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((index) => entries.length ? (index + 1) % entries.length : 0);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => entries.length ? (index - 1 + entries.length) % entries.length : 0);
    } else if (event.key === "Enter" && entries[active]) {
      event.preventDefault();
      execute(entries[active]);
    } else if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    }
  }

  const activeOptionId = entries[active] ? `command-palette-option-${active}` : undefined;

  return (
    <Modal
      open={open}
      onOpenChange={(next) => { if (!next) onClose(); }}
      className="command-palette"
      closeButton={false}
      size="lg"
      aria-label="命令面板"
    >
      <Modal.Body className="command-palette__body">
        <div className="command-palette__search">
          <SearchField
            ref={inputRef}
            value={query}
            onValueChange={setQuery}
            onKeyDown={handleInputKeyDown}
            placeholder="搜索房间、事项或命令…"
            aria-label="搜索房间或命令"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded="true"
            aria-controls="command-palette-list"
            aria-activedescendant={activeOptionId}
            size="lg"
          />
          <button type="button" aria-label="关闭命令面板" onClick={onClose}><X size={15} strokeWidth={1.9} /></button>
        </div>
        <div className="command-palette__list" id="command-palette-list" ref={listRef} role="listbox" aria-label="可用命令">
          {entries.map((entry, index) => (
            <button
              type="button"
              role="option"
              id={`command-palette-option-${index}`}
              data-command-index={index}
              aria-selected={index === active}
              aria-label={entry.kind === "attention" ? `${entry.item.primaryLabel}，${entry.label}，${entry.hint}` : `${entry.label}，${entry.hint}`}
              className={`command-palette__item command-palette__item--${entry.kind}${entry.kind === "attention" ? ` command-palette__item--${entry.item.kind}` : ""}${index === active ? " command-palette__item--active" : ""}`}
              key={entry.key}
              onMouseEnter={() => setActive(index)}
              onClick={() => execute(entry)}
            >
              <span className="command-palette__icon" aria-hidden="true"><EntryIcon entry={entry} /></span>
              <span className="command-palette__copy"><strong>{entry.label}</strong><small>{entry.hint}</small></span>
              {entry.kind === "attention" && <kbd>{entry.item.primaryLabel}</kbd>}
              {entry.kind === "command" && <kbd>{entry.id === "create-room" ? "n" : entry.id === "shortcuts" ? "?" : "Enter"}</kbd>}
            </button>
          ))}
          {entries.length === 0 && <p className="command-palette__empty">没有找到匹配操作</p>}
        </div>
        <footer className="command-palette__footer">↑↓ 选择 · Enter 打开 · Esc 关闭</footer>
      </Modal.Body>
    </Modal>  );
}
