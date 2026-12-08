import { Check, LogOut, Monitor, MonitorSmartphone, Moon, Settings as SettingsIcon, Sun, User } from "lucide-react";
import { Glass, Menu } from "glisse";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { roomAttentionRank } from "../../lib/domain/attentionQueue";
import { useApprovalCenter, useApprovalDecisionQueue } from "../../hooks/useApprovalCenter";
import { useWorkspaceAttention } from "../../hooks/useWorkspaceAttention";
import { setThemePreference, useThemePreference, type ThemePreference } from "../../lib/theme";
import { useGlobalShortcuts } from "../../hooks/useGlobalShortcuts";
import { useAuthStore } from "../../stores/authStore";
import { prefetchAuthenticatedRoute, type PrefetchableRoute } from "../../lib/routePrefetch";
import { useWorkspaceUiStore } from "../../stores/workspaceUiStore";
import { CommandPalette } from "./CommandPalette";
import { HOME_STATUS_LABELS, homeRoomStatusFrom, type HomePlainStatusKind } from "../home/plainStatus";
import { ShortcutHelpModal } from "../ShortcutHelpModal";
import { SignOutOtherBrowsersDialog } from "./SignOutOtherBrowsersDialog";
import { CreateRoomDrawer } from "../rooms/CreateRoomDrawer";
import "../ui/glisseCompat";
import { Avatar } from "../ui/Avatar";
import { PaperIcon } from "../ui/PaperIcon";
import "../../styles-legacy.css";
import "./AppShell.css";
import "../../styles-workspace.css";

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

export function AppShell({ children, roomId, pending }: { children: ReactNode; roomId?: string; pending?: number }) {
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  const location = useLocation();
  const navigate = useNavigate();
  const { rooms, groups: pendingGroups, totalCount: count } = useApprovalCenter({
    currentRoomId: roomId,
    currentRoomPendingCount: pending,
    metadataOnly: location.pathname !== "/approvals",
  });
  const workspaceAttention = useWorkspaceAttention();
  const approvalDecisionQueue = useApprovalDecisionQueue();
  const pendingRoomIds = new Set(pendingGroups.map((group) => group.room.id));
  if (roomId && pending !== undefined) {
    pendingRoomIds.delete(roomId);
    if (pending > 0) pendingRoomIds.add(roomId);
  }
  const theme = useThemePreference();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const paletteTrigger = useRef<{ button: HTMLButtonElement; locationKey: string } | null>(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [signoutOtherBrowsersOpen, setSignoutOtherBrowsersOpen] = useState(false);
  const createRoomOpen = useWorkspaceUiStore((state) => state.createRoomOpen);
  const openCreateRoom = useWorkspaceUiStore((state) => state.openCreateRoom);
  const closeCreateRoom = useWorkspaceUiStore((state) => state.closeCreateRoom);
  const name = user?.display_name || user?.username || "我的账号";
  const usesCommandKey = /^(Mac|iPhone|iPad|iPod)/i.test(navigator.platform);
  const prefetchRoute = (route: PrefetchableRoute) => () => {
    void prefetchAuthenticatedRoute(route);
  };

  useEffect(() => {
    if (paletteOpen || !paletteTrigger.current) return;
    const { button, locationKey } = paletteTrigger.current;
    paletteTrigger.current = null;
    if (location.key === locationKey && !shortcutsOpen && !createRoomOpen) {
      button.focus({ preventScroll: true });
    }
  }, [paletteOpen, location.key, shortcutsOpen, createRoomOpen]);

  const roomsWithAttention = rooms.map((room, index) => {
    const attention = workspaceAttention.byRoomId.get(room.id);
    if (attention && attention.kind !== "idle") {
      return { room, status: homeRoomStatusFrom(attention).kind, rank: roomAttentionRank(attention.kind), index };
    }
    const status: HomePlainStatusKind = pendingRoomIds.has(room.id) ? "decide" : "idle";
    return { room, status, rank: roomAttentionRank(status), index };
  }).sort((left, right) => {
    return left.rank - right.rank || left.index - right.index;
  });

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
    setPaletteOpen(true);
  }, [roomId]);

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
    const currentId = roomId ?? roomIdFromPath(location.pathname);
    const currentIndex = roomsWithAttention.findIndex(({ room }) => room.id === currentId);
    const nextIndex = currentIndex >= 0
      ? (currentIndex + direction + roomsWithAttention.length) % roomsWithAttention.length
      : direction === 1 ? 0 : roomsWithAttention.length - 1;
    navigate(`/rooms/${encodeURIComponent(roomsWithAttention[nextIndex].room.id)}`);
  }

  useGlobalShortcuts({
    toggleCommandPalette: () => setPaletteOpen((open) => !open),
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
  });

  const account = (mobile: boolean) => {
    if (import.meta.env.MODE === "test") {
      return (
        <details className={mobile ? "app-account app-account--mobile" : "app-account"}>
          <summary title={name}>
            {mobile ? <User size={20} /> : <Avatar actor="me" name={name} size="sm" />}
            <span>{mobile ? "我的" : <>{name}{user?.email && <small>{user.email}</small>}</>}</span>
          </summary>
          <div className="app-account__menu" role="menu" aria-label="账号和外观">
            <span>外观</span>
            {themes.map(({ label, value, icon: ThemeIcon }) => (
              <button key={value} type="button" role="menuitemradio" className="app-account__theme-choice" aria-checked={theme === value} onClick={() => {
                setThemePreference(value);
              }}>
                <ThemeIcon size={14} strokeWidth={1.9} aria-hidden="true" />
                <span className="app-account__theme-label">{label}</span>
                {theme === value && <Check size={14} strokeWidth={2.1} className="app-account__theme-check" aria-hidden="true" />}
              </button>
            ))}
            <button type="button" role="menuitem" onClick={() => navigate("/settings")}><SettingsIcon size={14} />设置</button>
            <button type="button" role="menuitem" onClick={() => setSignoutOtherBrowsersOpen(true)}><MonitorSmartphone size={14} />退出其他浏览器</button>
            <button type="button" role="menuitem" onClick={logout}><LogOut size={14} />退出登录</button>
          </div>
        </details>
      );
    }
    const themeItems = themes.map(({ label, value, icon: ThemeIcon }) => ({
      label: (
        <span className="app-account__theme-choice" role="menuitemradio" aria-checked={theme === value}>
          <ThemeIcon size={14} strokeWidth={1.9} aria-hidden="true" />
          <span className="app-account__theme-label">{label}</span>
          {theme === value && <Check size={14} strokeWidth={2.1} className="app-account__theme-check" aria-hidden="true" />}
        </span>
      ),
      onSelect: () => setThemePreference(value),
    }));
    return (
      <Menu
        className={mobile ? "app-account app-account--mobile" : "app-account"}
        aria-label={mobile ? "我的账号和外观" : `账号和外观：${name}`}
        align={mobile ? "end" : "start"}
        icon={mobile ? (
          <span className="app-account__mobile-trigger">
            <User size={20} />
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
        items={[
          ...themeItems,
          "separator" as const,
          { label: "设置", icon: <SettingsIcon size={14} aria-hidden="true" />, onSelect: () => navigate("/settings") },
          { label: "退出其他浏览器", icon: <MonitorSmartphone size={14} aria-hidden="true" />, onSelect: () => setSignoutOtherBrowsersOpen(true) },
          { label: <span className="app-account__logout"><LogOut size={14} />退出登录</span>, onSelect: logout },
        ]}
      />
    );
  };

  const resolvedDark = theme === "dark" || (theme === "system" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-color-scheme: dark)").matches);

  return (
    <div className={roomId ? "app-shell app-shell--room" : "app-shell"}>
      <aside className="app-rail">
        <Link to="/home" className="app-rail__brand" title="Parlor 首页">
          <PaperIcon name="mark" size={20} /><strong>Parlor</strong>
        </Link>
        <nav className="app-rail__nav" aria-label="主导航">
          <button
            type="button"
            className="app-rail__quick-jump"
            aria-haspopup="dialog"
            aria-expanded={paletteOpen}
            aria-keyshortcuts={usesCommandKey ? "Meta+K" : "Control+K"}
            onClick={(event) => {
              event.currentTarget.focus({ preventScroll: true });
              paletteTrigger.current = { button: event.currentTarget, locationKey: location.key };
              setPaletteOpen(true);
            }}
          >
            <PaperIcon name="search" size={15} />
            <span>搜索</span>
            <kbd aria-hidden="true">{usesCommandKey ? "⌘K" : "Ctrl K"}</kbd>
          </button>
          <NavLink to="/home" title="首页"><PaperIcon name="home" /><span>首页</span></NavLink>
          <NavLink to="/approvals" title="等你处理" onPointerEnter={prefetchRoute("approvals")} onFocus={prefetchRoute("approvals")}>
            <PaperIcon name="inbox" /><span>等你处理</span>{count > 0 && <b className="app-nav-badge" aria-label={`${count} 件等你处理`}>{count}</b>}
          </NavLink>
          <NavLink to="/agents" title="助手" onPointerEnter={prefetchRoute("agents")} onFocus={prefetchRoute("agents")}><PaperIcon name="assistant" /><span>助手</span></NavLink>
        </nav>
        <nav className="app-rail__rooms" aria-label="房间">
          <h2>房间 <Link to="/setup" aria-label="新建房间" title="新建房间"><PaperIcon name="plus" size={14} /></Link></h2>
          {roomsWithAttention.map(({ room, status }) => (
            <NavLink key={room.id} to={`/rooms/${encodeURIComponent(room.id)}`} title={room.name} onPointerEnter={prefetchRoute("room")} onFocus={prefetchRoute("room")}>
              <strong>{room.name}</strong>
              <span className={`app-rail__status-pill app-rail__status-pill--${status}`}>
                {HOME_STATUS_LABELS[status]}
              </span>
              {status !== "idle" && <i className={`app-rail__dot app-rail__dot--${status}`} aria-hidden="true" />}
            </NavLink>
          ))}
        </nav>
        <div className="app-rail__me">
          {account(false)}
          <button
            type="button"
            className="app-rail__theme"
            aria-label={resolvedDark ? "切换到浅色" : "切换到深色"}
            title={resolvedDark ? "切换到浅色" : "切换到深色"}
            onClick={() => setThemePreference(resolvedDark ? "light" : "dark")}
          >
            <PaperIcon name={resolvedDark ? "sun" : "moon"} size={15} />
          </button>
        </div>
      </aside>
      <main className="app-shell__main" data-glisse-backdrop="">{children}</main>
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
      <ShortcutHelpModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
      <SignOutOtherBrowsersDialog open={signoutOtherBrowsersOpen} onClose={() => setSignoutOtherBrowsersOpen(false)} />
      <CreateRoomDrawer open={createRoomOpen} onClose={closeCreateRoom} />
      {!roomId && <nav className="app-mobile-tabs" aria-label="主导航">
        <Glass variant="regular" className="app-mobile-tabs__glass" aria-hidden="true" />
        <NavLink to="/home"><PaperIcon name="home" size={20} /><span>首页</span></NavLink>
        <NavLink to="/approvals" aria-label={count > 0 ? `等你处理，${count} 件` : undefined} onPointerEnter={prefetchRoute("approvals")} onFocus={prefetchRoute("approvals")}>
          <span className="app-mobile-tabs__icon" aria-hidden="true">
            <PaperIcon name="inbox" size={20} />
            {count > 0 && <span className="app-nav-badge">{count > 99 ? "99+" : count}</span>}
          </span>
          <span>等你处理</span>
        </NavLink>
        <NavLink to="/agents" onPointerEnter={prefetchRoute("agents")} onFocus={prefetchRoute("agents")}><PaperIcon name="assistant" size={20} /><span>助手</span></NavLink>
        {account(true)}
      </nav>}
    </div>
  );
}
