import { Menu } from "@base-ui/react/menu";
import { Check, LogOut, Monitor, MonitorSmartphone, Moon, Settings as SettingsIcon, Sun, User, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { roomAttentionRank } from "../../lib/domain/attentionQueue";
import { clampCountBadge } from "../../domain/shellPanelsAndPermissionsUx";
import { useApprovalCenter, useApprovalDecisionQueue } from "../../hooks/useApprovalCenter";
import { useWorkspaceAttention } from "../../hooks/useWorkspaceAttention";
import { setThemePreference, useThemePreference, type ThemePreference } from "../../lib/theme";
import { useGlobalShortcuts } from "../../hooks/useGlobalShortcuts";
import { useAuthStore } from "../../stores/authStore";
import { prefetchAuthenticatedRoute, type PrefetchableRoute } from "../../lib/routePrefetch";
import { useWorkspaceUiStore } from "../../stores/workspaceUiStore";
import { homeRoomStatusFrom, type HomePlainStatusKind } from "../home/plainStatus";
import { ShortcutHelpModal } from "../ShortcutHelpModal";
import { SignOutOtherBrowsersDialog } from "./SignOutOtherBrowsersDialog";
import { CreateRoomDrawer } from "../rooms/CreateRoomDrawer";
import "../ui/glisseCompat";
import { Avatar } from "../ui/Avatar";
import { IconSwap } from "../ui/IconSwap";
import { PaperIcon } from "../ui/PaperIcon";
import { isImeComposingEvent } from "../ui/base/Popover";
import "./AppShell.css";
import { ShellSidebar, useRailRoomMarkers } from "./ShellSidebar";
import { ShellNavButton, ShellTopbarSlot, type ShellTopbarProps } from "./ShellTopbar";
import { useRailResize } from "./useRailResize";
import { useSectionFocus } from "./useSectionFocus";
import type { Room } from "../../types/chat";

const CommandPalette = lazy(async () => ({ default: (await import("./CommandPalette")).CommandPalette }));
const LazyNavDrawer = lazy(async () => ({ default: (await import("../ui/NavDrawer")).NavDrawer }));

const themes = [
  { value: "light", label: "浅色模式", icon: Sun },
  { value: "dark", label: "深色模式", icon: Moon },
  { value: "system", label: "跟随系统", icon: Monitor },
] as const satisfies readonly { value: ThemePreference; label: string; icon: typeof Sun }[];

function roomIdFromPath(pathname: string): string | null {
  const match = /^\/rooms\/([^/]+)/.exec(pathname);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

function navCurrent(pathname: string, to: string): "page" | undefined {
  return pathname === to || pathname.startsWith(`${to}/`) ? "page" : undefined;
}

export function AppShell({ children, roomId, pending, topbar, mobileTopbarTitle, summaryReady }: {
  children: ReactNode;
  roomId?: string;
  pending?: number;
  topbar?: Omit<ShellTopbarProps, "onOpenNav">;
  mobileTopbarTitle?: string;
  /** 房间页专用：房间可用后才允许外壳列表走「首次操作后」释放；其他页面不传。 */
  summaryReady?: boolean;
}) {
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  const location = useLocation();
  const navigate = useNavigate();
  const currentRoomId = roomId ?? roomIdFromPath(location.pathname);
  const { rooms, roomsReady, groups: pendingGroups, totalCount: count } = useApprovalCenter({
    currentRoomId: roomId,
    currentRoomPendingCount: pending,
    metadataOnly: location.pathname !== "/approvals",
    deferHomeSummaryUntilReady: summaryReady !== undefined,
    homeSummaryReady: Boolean(summaryReady),
  });
  // 房间直达冷进时 home-summary 被延后：用 bootstrap 已缓存的当前房间元数据
  // （["rooms", id] 缓存，只读订阅、零网络请求）占位左栏，列表到达后自动去重。
  const cachedCurrentRoom = useQuery<Room | undefined>({
    queryKey: ["rooms", currentRoomId ?? ""],
    queryFn: async () => undefined,
    enabled: false,
  }).data;
  const displayRooms = currentRoomId && cachedCurrentRoom && !rooms.some((candidate) => candidate.id === currentRoomId)
    ? [cachedCurrentRoom, ...rooms]
    : rooms;
  const workspaceAttention = useWorkspaceAttention();
  const approvalDecisionQueue = useApprovalDecisionQueue();
  const roomMarkers = useRailRoomMarkers(rooms, user?.id);
  const shellRef = useRef<HTMLDivElement>(null);
  const navTrigger = useRef<HTMLButtonElement>(null);
  const drawerClose = useRef<HTMLButtonElement>(null);
  const [navOpen, setNavOpen] = useState(false);
  const [navDrawerArmed, setNavDrawerArmed] = useState(false);
  const { style, dragging, separator } = useRailResize();
  useSectionFocus(shellRef, navOpen);
  const pendingRoomIds = new Set(pendingGroups.map((group) => group.room.id));
  if (roomId && pending !== undefined) {
    pendingRoomIds.delete(roomId);
    if (pending > 0) pendingRoomIds.add(roomId);
  }
  const theme = useThemePreference();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteArmed, setPaletteArmed] = useState(false);
  const paletteTrigger = useRef<{ button: HTMLButtonElement; locationKey: string } | null>(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [signoutOtherBrowsersOpen, setSignoutOtherBrowsersOpen] = useState(false);
  const createRoomOpen = useWorkspaceUiStore((state) => state.createRoomOpen);
  const createRoomInitialName = useWorkspaceUiStore((state) => state.createRoomInitialName);
  const openCreateRoom = useWorkspaceUiStore((state) => state.openCreateRoom);
  const closeCreateRoom = useWorkspaceUiStore((state) => state.closeCreateRoom);
  const name = (user?.display_name || user?.username || "").trim() || "我的账号";
  const countBadge = clampCountBadge(count);
  const usesCommandKey = /^(Mac|iPhone|iPad|iPod)/i.test(navigator.platform);
  const prefetchRoute = (route: PrefetchableRoute) => () => {
    void prefetchAuthenticatedRoute(route);
  };
  const openPalette = useCallback(() => {
    setPaletteArmed(true);
    setPaletteOpen(true);
  }, []);

  useEffect(() => {
    if (paletteOpen || !paletteTrigger.current) return;
    const { button, locationKey } = paletteTrigger.current;
    paletteTrigger.current = null;
    if (location.key === locationKey && !shortcutsOpen && !createRoomOpen) {
      (button.isConnected && (button.checkVisibility?.() ?? true) ? button : navTrigger.current)?.focus({ preventScroll: true });
    }
  }, [paletteOpen, location.key, shortcutsOpen, createRoomOpen]);

  const rankedRooms = displayRooms.map((room, index) => {
    const { pinned = false, unread = 0 } = roomMarkers.get(room.id) ?? {};
    const attention = workspaceAttention.byRoomId.get(room.id);
    if (attention && attention.kind !== "idle") {
      return { room, status: homeRoomStatusFrom(attention).kind, rank: roomAttentionRank(attention.kind), index, pinned, unread };
    }
    const status: HomePlainStatusKind = pendingRoomIds.has(room.id) ? "decide" : "idle";
    return { room, status, rank: roomAttentionRank(status), index, pinned, unread };
  });
  function compareAttention(left: (typeof rankedRooms)[number], right: (typeof rankedRooms)[number]) {
    return left.rank - right.rank || left.index - right.index;
  }
  const roomsWithAttention = [
    ...rankedRooms.filter(({ pinned }) => pinned).sort(compareAttention),
    ...rankedRooms.filter(({ pinned }) => !pinned).sort(compareAttention),
  ];

  const focusRoomSearch = useCallback(() => {
    const input = document.querySelector<HTMLInputElement>("[data-shortcut-room-search]");
    if (input) {
      input.focus();
      input.select();
      return;
    }
    if (roomId && document.querySelector("[data-room-search-trigger]")) {
      window.dispatchEvent(new CustomEvent("parlor:room-command", { detail: { type: "room.search" } }));
      return;
    }
    openPalette();
  }, [roomId, openPalette]);

  const closeTopLayer = useCallback(() => {
    if (paletteOpen) {
      setPaletteOpen(false);
      return true;
    }
    if (shortcutsOpen) {
      setShortcutsOpen(false);
      return true;
    }
    return false;
  }, [paletteOpen, shortcutsOpen]);

  function goRoom(direction: -1 | 1) {
    if (roomsWithAttention.length === 0) return;
    const currentId = currentRoomId;
    const currentIndex = roomsWithAttention.findIndex(({ room }) => room.id === currentId);
    const nextIndex = currentIndex >= 0
      ? (currentIndex + direction + roomsWithAttention.length) % roomsWithAttention.length
      : direction === 1 ? 0 : roomsWithAttention.length - 1;
    navigate(`/rooms/${encodeURIComponent(roomsWithAttention[nextIndex].room.id)}`);
  }

  useGlobalShortcuts({
    toggleCommandPalette: () => {
      if (!navOpen) {
        setPaletteArmed(true);
        setPaletteOpen((open) => !open);
      }
    },
    focusRoomSearch,
    openCreateRoom,
    closeTopLayer,
    showShortcutHelp: () => {
      setPaletteOpen(false);
      setShortcutsOpen(true);
    },
    goHome: () => navigate("/home"),
    goApprovals: () => navigate("/approvals"),
    goAgents: () => navigate("/agents"),
    goFirstAttention: () => navigate(workspaceAttention.items[0]?.href ?? "/home"),
    goPreviousRoom: () => goRoom(-1),
    goNextRoom: () => goRoom(1),
  }, roomId ? "room" : location.pathname === "/agents" ? "agents" : "workspace");

  const account = (mobile: boolean) => (
    <div className={mobile ? "app-account app-account--mobile" : "app-account"}>
      <Menu.Root
        onOpenChange={(nextOpen, details) => {
          if (!nextOpen && details.reason === "escape-key" && isImeComposingEvent(details.event)) {
            details.cancel();
          }
        }}
      >
        <Menu.Trigger
          className={mobile ? "app-account__button app-account__button--mobile" : "app-account__button"}
          aria-label={mobile ? "我的账号和外观" : `账号和外观：${name}`}
          title={name}
        >
          {mobile ? (
            <span className="app-account__mobile-trigger">
              <User size={20} aria-hidden="true" />
              <span>我的</span>
            </span>
          ) : (
            <span className="app-account__trigger">
              <Avatar actor="me" name={name} size="sm" />
              <span className="app-account__identity">
                <span>{name}</span>
                {user?.email && <small>{user.email}</small>}
              </span>
            </span>
          )}
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Positioner
            side="top"
            align={mobile ? "end" : "start"}
            sideOffset={8}
            collisionPadding={12}
            className="app-account__positioner"
          >
            <Menu.Popup className="app-account__menu" aria-label="账号和外观">
              <Menu.Group>
                <Menu.GroupLabel className="app-account__menu-label">外观</Menu.GroupLabel>
                <Menu.RadioGroup
                  value={theme}
                  onValueChange={(nextTheme) => setThemePreference(nextTheme as ThemePreference)}
                >
                  {themes.map(({ label, value, icon: ThemeIcon }) => (
                    <Menu.RadioItem
                      key={value}
                      value={value}
                      closeOnClick
                      className="app-account__item app-account__theme-choice"
                    >
                      <ThemeIcon size={14} strokeWidth={1.9} aria-hidden="true" />
                      <span className="app-account__theme-label">{label}</span>
                      {theme === value && <Check size={14} strokeWidth={2.1} className="app-account__theme-check" aria-hidden="true" />}
                    </Menu.RadioItem>
                  ))}
                </Menu.RadioGroup>
              </Menu.Group>
              <Menu.Separator className="app-account__separator" />
              <Menu.Item className="app-account__item" onClick={() => { setNavOpen(false); navigate("/settings"); }}>
                <SettingsIcon size={14} aria-hidden="true" />
                <span>设置</span>
              </Menu.Item>
              <Menu.Item className="app-account__item" onClick={() => { setNavOpen(false); setSignoutOtherBrowsersOpen(true); }}>
                <MonitorSmartphone size={14} aria-hidden="true" />
                <span>退出其他浏览器</span>
              </Menu.Item>
              <Menu.Item className="app-account__item app-account__logout" onClick={logout}>
                <LogOut size={14} aria-hidden="true" />
                <span>退出登录</span>
              </Menu.Item>
            </Menu.Popup>
          </Menu.Positioner>
        </Menu.Portal>
      </Menu.Root>
    </div>
  );

  const resolvedDark = theme === "dark" || (theme === "system" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-color-scheme: dark)").matches);

  function changeNavOpen(open: boolean) {
    if (open) setNavDrawerArmed(true);
    setNavOpen(open);
    if (!open) window.requestAnimationFrame(() => navTrigger.current?.focus({ preventScroll: true }));
  }

  useEffect(() => {
    if (!navOpen) return;
    const desktop = window.matchMedia("(min-width: 768px)");
    const closeOnDesktop = (event: MediaQueryListEvent) => {
      if (event.matches) setNavOpen(false);
    };
    const frame = window.requestAnimationFrame(() => drawerClose.current?.focus());
    desktop.addEventListener("change", closeOnDesktop);
    return () => {
      window.cancelAnimationFrame(frame);
      desktop.removeEventListener("change", closeOnDesktop);
    };
  }, [navOpen]);

  const navButton = <ShellNavButton buttonRef={navTrigger} open={navOpen} onClick={() => changeNavOpen(true)} />;
  const sidebar = (
    <ShellSidebar
      rooms={roomsWithAttention}
      roomsReady={roomsReady && !currentRoomId}
      paletteOpen={paletteOpen}
      usesCommandKey={usesCommandKey}
      onNavigate={() => setNavOpen(false)}
      onCreateRoom={() => { setNavOpen(false); openCreateRoom(); }}
      onOpenPalette={(button) => {
        if (!navOpen) button.focus({ preventScroll: true });
        paletteTrigger.current = { button: navOpen ? navTrigger.current ?? button : button, locationKey: location.key };
        setNavOpen(false);
        openPalette();
      }}
      navigation={<>
          <Link className="pd-row" to="/home" title="首页" aria-current={navCurrent(location.pathname, "/home")}><PaperIcon name="home" /><span>首页</span></Link>
          <Link className="pd-row" to="/approvals" title="等你处理" aria-current={navCurrent(location.pathname, "/approvals")} onPointerEnter={prefetchRoute("approvals")} onFocus={prefetchRoute("approvals")}>
            <PaperIcon name="inbox" /><span>等你处理</span>{count > 0 && <b key={count} className="app-nav-badge" data-badge-capped={countBadge || undefined} aria-label={`${count} 件等你处理`}>{count}</b>}
          </Link>
          <Link className="pd-row" to="/agents" title="助手" aria-current={navCurrent(location.pathname, "/agents")} onPointerEnter={prefetchRoute("agents")} onFocus={prefetchRoute("agents")}><PaperIcon name="assistant" /><span>助手</span></Link>
      </>}
      renderRoomLink={(room: Room, copy) => (
        <Link key={room.id} className="pd-row" to={`/rooms/${encodeURIComponent(room.id)}`} title={room.name} aria-current={currentRoomId === room.id ? "page" : undefined} onPointerEnter={prefetchRoute("room")} onFocus={prefetchRoute("room")}>
          {copy}
        </Link>
      )}
      account={<>
          {account(false)}
          <button
            type="button"
            className="app-rail__theme"
            aria-label={resolvedDark ? "切换到浅色" : "切换到深色"}
            title={resolvedDark ? "切换到浅色" : "切换到深色"}
            onClick={() => setThemePreference(resolvedDark ? "light" : "dark")}
          >
            <IconSwap
              swapped={resolvedDark}
              first={<PaperIcon name="moon" size={15} />}
              second={<PaperIcon name="sun" size={15} />}
            />
          </button>
      </>}
    />
  );

  return (
    <div ref={shellRef} className={roomId ? "app-shell app-shell--room" : "app-shell"} style={style}
      data-rail-dragging={dragging ? "" : undefined}
      data-theme-resolved={resolvedDark ? "dark" : "light"}>
      {sidebar}
      <div className="app-rail__resizer" role="separator" tabIndex={0} aria-label="调整侧栏宽度"
        aria-orientation="vertical" {...separator} />
      {mobileTopbarTitle ? <div className="app-shell__mobile-topbar">
        <ShellTopbarSlot title={mobileTopbarTitle} navButton={navButton} />
      </div> : (!topbar || roomId) && <div className="pd-topbar__mobile-nav">{navButton}</div>}
      <main className="app-shell__main" data-glisse-backdrop="" data-section="main">
        {topbar && !roomId && <ShellTopbarSlot {...topbar} navButton={navButton} />}
        {children}
      </main>
      {navDrawerArmed && (
        <Suspense fallback={null}>
          <LazyNavDrawer open={navOpen} onOpenChange={changeNavOpen} title="导航" className="pd-shell-drawer">
            <div className="pd-shell-drawer__body" onKeyDown={(event) => event.stopPropagation()}>
              <button ref={drawerClose} type="button" className="pd-shell-drawer__close" aria-label="关闭导航"
                onClick={() => changeNavOpen(false)}><X size={18} aria-hidden="true" /></button>
              {sidebar}
            </div>
          </LazyNavDrawer>
        </Suspense>
      )}
      {paletteArmed && (
        <Suspense fallback={null}>
          <CommandPalette
            open={paletteOpen}
            rooms={rooms}
            onClose={() => setPaletteOpen(false)}
            onCreateRoom={openCreateRoom}
            onShowShortcuts={() => {
              setPaletteOpen(false);
              setShortcutsOpen(true);
            }}
            approvalDecisionEntries={approvalDecisionQueue.entries}
            approvalDecisionErrors={approvalDecisionQueue.errors}
            approvalUndoWindowMs={approvalDecisionQueue.undoWindowMs}
            onScheduleApprovalDecisions={approvalDecisionQueue.scheduleMany}
            onUndoApprovalDecisionBatch={approvalDecisionQueue.undo}
          />
        </Suspense>
      )}
      <ShortcutHelpModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
      <SignOutOtherBrowsersDialog open={signoutOtherBrowsersOpen} onClose={() => setSignoutOtherBrowsersOpen(false)} />
      <CreateRoomDrawer open={createRoomOpen} onClose={closeCreateRoom} initialRoomName={createRoomInitialName} />
      {!roomId && <nav className="app-mobile-tabs" aria-label="主导航" data-glass-scope="chrome">
        <Link to="/home" aria-current={navCurrent(location.pathname, "/home")}><PaperIcon name="home" size={20} /><span>首页</span></Link>
        <Link to="/approvals" aria-label={count > 0 ? `等你处理，${count} 件` : undefined} aria-current={navCurrent(location.pathname, "/approvals")} onPointerEnter={prefetchRoute("approvals")} onFocus={prefetchRoute("approvals")}>
          <span className="app-mobile-tabs__icon" aria-hidden="true">
            <PaperIcon name="inbox" size={20} />
            {count > 0 && <span key={count} className="app-nav-badge" data-badge-capped={countBadge || undefined}>{count > 99 ? "99+" : count}</span>}
          </span>
          <span>等你处理</span>
        </Link>
        <Link to="/agents" aria-current={navCurrent(location.pathname, "/agents")} onPointerEnter={prefetchRoute("agents")} onFocus={prefetchRoute("agents")}><PaperIcon name="assistant" size={20} /><span>助手</span></Link>
        {account(true)}
      </nav>}
    </div>
  );
}
