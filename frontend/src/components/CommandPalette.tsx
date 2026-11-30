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
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { roomsFromHomeSummary, type HomeSummaryResponse } from "../lib/api";
import { buildWorkspaceAttention, type AttentionItemVm } from "../lib/domain/attentionQueue";
import { setThemePreference, type ThemePreference } from "../lib/theme";
import { HOME_SUMMARY_QUERY_KEY } from "../hooks/useWorkspaceAttention";
import type { RoomCommandEventDetail } from "../hooks/room/useRoomWorkspace";
import type { Room } from "../types/chat";
import "./CommandPalette.css";

type PaletteCommandId = "create-room" | "agents" | "approvals" | "needs-you" | "shortcuts";
type PaletteRoomCommandId = "room-lock" | "room-search" | "room-invite" | "room-rules" | "room-activity";

type PaletteEntry =
  | { kind: "attention"; key: string; label: string; hint: string; keywords: string; item: AttentionItemVm }
  | { kind: "command"; key: string; id: PaletteCommandId; label: string; hint: string; keywords: string }
  | { kind: "room-action"; key: string; id: PaletteRoomCommandId; roomId: string; label: string; hint: string; keywords: string }
  | { kind: "room"; key: string; id: string; label: string; hint: string; keywords: string }
  | { kind: "theme"; key: string; theme: ThemePreference; label: string; hint: string; keywords: string };

const GLOBAL_COMMANDS: readonly Extract<PaletteEntry, { kind: "command" }>[] = [
  { kind: "command", key: "command:create-room", id: "create-room", label: "新建房间", hint: "开一个协作房间", keywords: "新建 创建 房间 create room n" },
  { kind: "command", key: "command:needs-you", id: "needs-you", label: "查看需要你处理的事", hint: "审批、卡住和待验收", keywords: "等 审批 卡住 验收 需要 处理 attention" },
  { kind: "command", key: "command:agents", id: "agents", label: "去接入助手", hint: "/agents", keywords: "助手 agents 接入" },
  { kind: "command", key: "command:approvals", id: "approvals", label: "去待审批", hint: "/approvals", keywords: "审批 approvals 等你处理" },
  { kind: "command", key: "command:shortcuts", id: "shortcuts", label: "查看快捷键", hint: "?", keywords: "快捷键 shortcuts keyboard ?" },
];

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

function useCachedHomeSummary(): HomeSummaryResponse | null {
  const queryClient = useQueryClient();
  const subscribe = useCallback(
    (onStoreChange: () => void) => queryClient.getQueryCache().subscribe(onStoreChange),
    [queryClient],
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

function scoreText(text: string, query: string): number | null {
  const haystack = text.toLowerCase();
  const needle = query.toLowerCase();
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
    case "room-action": return 1;
    case "command": return 2;
    case "room": return 3;
    case "theme": return 4;
  }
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
  if (entry.id === "agents") return <Bot size={16} strokeWidth={1.8} />;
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
  const cachedSummary = useCachedHomeSummary();
  const cachedRooms = useMemo(() => cachedSummary ? roomsFromHomeSummary(cachedSummary) : [], [cachedSummary]);
  const paletteRooms = cachedSummary ? cachedRooms : rooms;
  const attentionItems = useMemo(() => cachedSummary ? buildWorkspaceAttention(cachedSummary).items : [], [cachedSummary]);
  const currentRoomId = roomIdFromPath(location.pathname);
  const currentRoom = currentRoomId ? paletteRooms.find((room) => room.id === currentRoomId) ?? null : null;

  const entries = useMemo(() => {
    const all: PaletteEntry[] = [
      ...attentionItems.map(attentionEntry),
      ...(currentRoom ? roomActionEntries(currentRoom) : []),
      ...GLOBAL_COMMANDS,
      ...roomEntries(paletteRooms),
      ...THEME_ENTRIES,
    ];
    return all
      .map((entry) => ({ entry, score: entryScore(entry, normalizedQuery) }))
      .filter((row): row is { entry: PaletteEntry; score: number } => row.score !== null)
      .sort((left, right) =>
        left.score - right.score
        || entryKindRank(left.entry) - entryKindRank(right.entry)
        || left.entry.label.localeCompare(right.entry.label, "zh-CN"),
      )
      .map((row) => row.entry)
      .slice(0, 12);
  }, [attentionItems, currentRoom, normalizedQuery, paletteRooms]);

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
    <div className="command-palette-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section className="command-palette" role="dialog" aria-modal="true" aria-label="命令面板">
        <div className="command-palette__search">
          <Search size={16} strokeWidth={1.8} aria-hidden="true" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={handleInputKeyDown}
            placeholder="搜索房间、事项或命令…"
            aria-label="搜索房间或命令"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded="true"
            aria-controls="command-palette-list"
            aria-activedescendant={activeOptionId}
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
      </section>
    </div>
  );
}

const SHORTCUTS = [
  { keys: "⌘ / Ctrl + K", description: "打开命令面板" },
  { keys: "/", description: "聚焦房间搜索" },
  { keys: "n", description: "新建房间" },
  { keys: "Esc", description: "关闭当前弹层" },
  { keys: "?", description: "打开快捷键帮助" },
] as const;

export function ShortcutHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;
  return (
    <div className="command-palette-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section className="shortcut-help" role="dialog" aria-modal="true" aria-labelledby="shortcut-help-title">
        <header>
          <div>
            <h2 id="shortcut-help-title">快捷键</h2>
            <p>手不离键盘，也能完成常用操作。</p>
          </div>
          <button type="button" aria-label="关闭快捷键帮助" onClick={onClose}><X size={16} strokeWidth={1.9} /></button>
        </header>
        <ul>
          {SHORTCUTS.map((shortcut) => (
            <li key={shortcut.keys}>
              <kbd>{shortcut.keys}</kbd>
              <span>{shortcut.description}</span>
            </li>
          ))}
        </ul>
        <p className="shortcut-help__note">输入框聚焦时，单键 /、n、? 不会误触。</p>
      </section>
    </div>
  );
}
