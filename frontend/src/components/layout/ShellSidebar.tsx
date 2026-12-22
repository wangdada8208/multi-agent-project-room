import { Pin, X } from "lucide-react";
import { useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { formatCompactCount, summarizeSidebarRooms, type HomeSidebarSummary } from "../../lib/domain/homeWorkspace";
import { currentUnlockedXmtpIdentity, currentUnlockedXmtpKey, subscribeSessionInvalidation } from "../../lib/xmtpUnlockSession";
import type { Room } from "../../types/chat";
import type { HomePlainStatusKind } from "../home/plainStatus";
import { ParlorBadge } from "../BrandMark";
import { PaperIcon } from "../ui/PaperIcon";
import { StatusDot } from "../ui/StatusDot";
import { railBadgeAriaLabel, railBadgeFor } from "./railBadges";
import { railHue, railInitial } from "./railHue";

export interface ShellRoom {
  room: Room; status: HomePlainStatusKind; pinned: boolean; unread: number;
}

interface ShellSidebarProps {
  rooms: ShellRoom[]; paletteOpen: boolean; usesCommandKey: boolean;
  /** 房间列表是否已真正加载完成；未就绪（延后/加载中）时绝不显示「还没有房间」空状态。 */
  roomsReady?: boolean;
  onOpenPalette: (button: HTMLButtonElement) => void; onNavigate?: () => void; onCreateRoom?: () => void;
  navigation: ReactNode; renderRoomLink: (room: Room, children: ReactNode) => ReactNode; account: ReactNode;
}

export function ShellSidebar({
  rooms, paletteOpen, usesCommandKey, onOpenPalette, onNavigate, onCreateRoom, navigation, renderRoomLink, account, roomsReady = true,
}: ShellSidebarProps) {
  function closeOnLink(event: MouseEvent<HTMLElement>) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.altKey || event.ctrlKey || event.shiftKey) return;
    if (event.target instanceof Element && event.target.closest("a[href]")) onNavigate?.();
  }
  const summary = summarizeSidebarRooms(rooms);

  return (
    <aside className="app-rail" data-section="nav" onClickCapture={closeOnLink}>
      <Link to="/home" className="app-rail__brand" title="Parlor 首页">
        <ParlorBadge size={24} /><strong>Parlor</strong>
      </Link>
      {onCreateRoom && (
        <button type="button" className="app-rail__new" aria-keyshortcuts="N" onClick={onCreateRoom}>
          <PaperIcon name="plus" size={15} />
          <span>新建房间</span>
          <kbd className="pd-kbd" aria-hidden="true">N</kbd>
        </button>
      )}
      <nav className="app-rail__nav" aria-label="主导航">
        <button
          type="button"
          className="app-rail__quick-jump pd-row"
          aria-haspopup="dialog"
          aria-expanded={paletteOpen}
          aria-keyshortcuts={usesCommandKey ? "Meta+K" : "Control+K"}
          onClick={(event) => onOpenPalette(event.currentTarget)}
        >
          <PaperIcon name="search" size={15} />
          <span>搜索</span>
          <kbd className="pd-kbd" aria-hidden="true">{usesCommandKey ? "⌘K" : "Ctrl K"}</kbd>
        </button>
        {navigation}
      </nav>
      <nav className="app-rail__rooms" aria-label="房间">
        <h2 className="pd-row pd-section-label">
          <span>房间</span>
          <RailSummaryStrip summary={summary} />
          {!onCreateRoom && <span className="pd-row__actions">
            <Link to="/setup" aria-label="新建房间" title="新建房间"><PaperIcon name="plus" size={14} /></Link>
          </span>}
        </h2>
        {rooms.length === 0 && roomsReady && <p className="app-rail__empty">还没有房间</p>}
        {rooms.map(({ room, status, pinned, unread }) => {
          const badge = railBadgeFor(status, pinned, unread);
          return renderRoomLink(room, <>
            <span className={`app-rail__avatar app-rail__avatar--h${railHue(room.id)}`} aria-hidden="true">
              {railInitial(room.name)}
              <StatusDot kind={badge.dotKind} className={`app-rail__dot app-rail__dot--${status}`} />
            </span>
            {pinned && <Pin size={12} aria-hidden="true" />}
            <strong>{room.name}</strong>
            <span
              key={`${badge.tone}-${badge.pillLabel}-${unread}`}
              className={`app-rail__status-pill app-rail__status-pill--${status}`}
              data-tone={badge.tone}
              aria-label={railBadgeAriaLabel(status, pinned, unread)}
              title={pinned ? "已置顶" : undefined}
            >
              <span>{badge.pillLabel}</span>
              {unread > 0 && <span aria-label={`${unread} 条未读`}> {unread > 99 ? "99+" : unread}</span>}
            </span>
          </>);
        })}
      </nav>
      <div className="app-rail__me">{account}</div>
    </aside>
  );
}

function RailSummaryStrip({ summary }: { summary: HomeSidebarSummary }) {
  if (summary.decideCount === 0 && summary.workingCount === 0 && summary.reviewCount === 0) return null;
  return (
    <span className="app-rail__summary" aria-label={`待处理 ${summary.attentionTotal} 个，正在处理 ${summary.workingCount} 个`}>
      {summary.decideCount > 0 && (
        <span key={`decide-${summary.decideCount}`} className="app-rail__summary-chip" data-tone="attention">
          待拍板 {formatCompactCount(summary.decideCount)}
        </span>
      )}
      {summary.workingCount > 0 && (
        <span key={`working-${summary.workingCount}`} className="app-rail__summary-chip" data-tone="working">
          处理中 {formatCompactCount(summary.workingCount)}
        </span>
      )}
      {summary.decideCount === 0 && summary.workingCount === 0 && summary.reviewCount > 0 && (
        <span key={`review-${summary.reviewCount}`} className="app-rail__summary-chip" data-tone="review">
          待验收 {formatCompactCount(summary.reviewCount)}
        </span>
      )}
    </span>
  );
}

const KEYBOARD_HINT_DISMISSED_KEY = "parlor:keyboard-hint-dismissed-v1";

function readKeyboardHintDismissed(): boolean {
  try {
    return window.localStorage.getItem(KEYBOARD_HINT_DISMISSED_KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * 可关闭的极轻单行键盘提示（Wave 144C §1.4）：只提示本站真实存在的快捷键。
 * J/K 切换、⌘K 打开命令在首页/助手/审批列表真实生效；? 打开快捷键卡片。
 */
export function KeyboardHintBar({ roomNavigation = false, assistantShortcuts }: {
  roomNavigation?: boolean;
  assistantShortcuts?: { enabled: boolean; onToggle: () => void };
}) {
  const [dismissed, setDismissed] = useState<boolean>(readKeyboardHintDismissed);
  if (dismissed && !assistantShortcuts) return null;
  return (
    <p className="pd-kbd-hint" role="note">
      {assistantShortcuts ? (
        <span>{assistantShortcuts.enabled ? <><kbd className="pd-kbd">/</kbd> 搜助手，<kbd className="pd-kbd">J</kbd>/<kbd className="pd-kbd">K</kbd> 选助手，回车进房</> : "单键快捷键已关闭"}</span>
      ) : roomNavigation ? (
        <span><kbd className="pd-kbd">↑</kbd>/<kbd className="pd-kbd">↓</kbd> 选房间，<kbd className="pd-kbd">J</kbd>/<kbd className="pd-kbd">K</kbd> 切换，回车进入</span>
      ) : <span><kbd className="pd-kbd">J</kbd>/<kbd className="pd-kbd">K</kbd> 切换</span>}
      <span aria-hidden="true">·</span>
      <span><kbd className="pd-kbd">⌘K</kbd> 打开命令</span>
      <span aria-hidden="true">·</span>
      <span><kbd className="pd-kbd">?</kbd> 查看全部快捷键</span>
      {assistantShortcuts ? <button type="button" className="pd-kbd-hint__toggle"
        aria-pressed={assistantShortcuts.enabled} onClick={assistantShortcuts.onToggle}>单键快捷键</button> : <button
        type="button"
        className="pd-kbd-hint__close"
        aria-label="关闭键盘提示"
        onClick={() => {
          setDismissed(true);
          try {
            window.localStorage.setItem(KEYBOARD_HINT_DISMISSED_KEY, "1");
          } catch {
            // 存储不可用时本次会话内仍保持关闭。
          }
        }}
      >
        <X size={14} strokeWidth={2} aria-hidden="true" />
      </button>}
    </p>
  );
}

type RoomMarkers = ReadonlyMap<string, Pick<ShellRoom, "pinned" | "unread">>;
const emptyMarkers: RoomMarkers = new Map();

export function useRailRoomMarkers(rooms: readonly Room[], userId?: string): RoomMarkers {
  const roomScopes = JSON.stringify(rooms.map(({ id, transport }) => [id, transport === "xmtp"]));
  const xmtpIdentity = userId ? currentUnlockedXmtpIdentity() : null;
  const [local, setLocal] = useState<{ userId: string; markers: RoomMarkers }>();
  const [encrypted, setEncrypted] = useState<{ userId: string; identity: object; markers: RoomMarkers }>();

  useEffect(() => {
    if (!userId) return;
    const identity = userId;
    const scopes: [id: string, encrypted: boolean][] = JSON.parse(roomScopes);
    if (!scopes.length) return;
    let mounted = true;
    let generation = 0;

    async function refresh() {
      const revision = ++generation;
      const storedKeys = Object.keys(localStorage);
      const storedRooms = scopes.filter(([roomId]) =>
        storedKeys.some((key) => key.startsWith(`mapr-draft-v1:${roomId}-localprefs:`)));
      if (!storedRooms.length) {
        setLocal(undefined);
        setEncrypted(undefined);
        return;
      }
      const { getLocalPrefs } = await import("../../lib/localPrefs");
      const plainScopes = storedRooms.filter(([, isEncrypted]) => !isEncrypted);
      const encryptedScopes = storedRooms.filter(([, isEncrypted]) => isEncrypted);
      const xmtpKey = xmtpIdentity === currentUnlockedXmtpIdentity() ? currentUnlockedXmtpKey() : null;
      const plainKey = plainScopes.length
        ? await import("../../lib/secureLocalText").then((module) => module.unencryptedMaterialForIdentity(identity))
        : null;
      const xmtpAddress = xmtpKey && encryptedScopes.length
        ? await import("../../lib/xmtpLocalIdentity").then((module) => module.inboxAddress(xmtpKey))
        : null;
      if (!mounted || revision !== generation) return;
      async function read(entries: typeof scopes, identityAddress: string, material: string) {
        const markers = new Map<string, Pick<ShellRoom, "pinned" | "unread">>();
        for (const [roomId] of entries) {
          const records = await getLocalPrefs({ roomId, identityAddress }, material);
          const pinned = records.some((record) => record.roomId === roomId && record.kind === "homePin");
          const unread = records.filter((record) => record.roomId === roomId && record.kind === "unread" && record.messageId).length;
          if (pinned || unread) markers.set(roomId, { pinned, unread });
        }
        return markers;
      }
      const [markers, xmtpMarkers] = await Promise.all([
        plainKey ? read(plainScopes, identity, plainKey) : emptyMarkers,
        xmtpKey && xmtpAddress && currentUnlockedXmtpIdentity() === xmtpIdentity
          ? read(encryptedScopes, xmtpAddress, xmtpKey) : emptyMarkers,
      ]);
      if (!mounted || revision !== generation) return;
      setLocal({ userId: identity, markers });
      if (xmtpIdentity && currentUnlockedXmtpIdentity() === xmtpIdentity) {
        setEncrypted({ userId: identity, identity: xmtpIdentity, markers: xmtpMarkers });
      }
    }

    const reload = () => void refresh().catch(() => {});
    reload();
    window.addEventListener("parlor:local-prefs-changed", reload);
    window.addEventListener("storage", reload);
    const unsubscribe = subscribeSessionInvalidation(() => setEncrypted(undefined));
    return () => {
      mounted = false;
      unsubscribe();
      window.removeEventListener("parlor:local-prefs-changed", reload);
      window.removeEventListener("storage", reload);
    };
  }, [userId, roomScopes, xmtpIdentity]);

  const plainRooms = local && local.userId === userId ? local.markers : emptyMarkers;
  return encrypted && encrypted.userId === userId && encrypted.identity === xmtpIdentity
    ? new Map([...plainRooms, ...encrypted.markers]) : plainRooms;
}
