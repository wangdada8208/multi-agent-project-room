import { useEffect, useRef, useState, type ComponentProps } from "react";
import {
  isRoomQuietActive,
  ROOM_QUIET_ONE_HOUR_MS,
  ROOM_QUIET_UNTIL_OPEN_SENTINEL,
  roomQuietModeLabel,
} from "../../lib/domain/roomQuiet";
import { MoreHorizontal, Users } from "lucide-react";
import { MOBILE_COMPACT_HEADER_MAX_PX } from "../../lib/domain/mobileDeckHeaderLayout";
import { PaperIcon } from "../ui/PaperIcon";
import { Link } from "react-router-dom";
import "../ui/glisseCompat";
import { AvatarStack } from "../ui/AvatarStack";
import { Button } from "../ui/Button";
import { IconButton } from "../ui/IconButton";
import { E2eeBadge } from "./E2eeBadge";

export function RoomHeader({ name, encryption, checklist, avatars, pending, inspector, notifications, searchOpen, searchEnabled = true, quietUntil = null, membersOpen, onQuietUntilChange, onSearch, onNotify, onInvite, onMembers, onInspector }: {
  name: string;
  checklist?: { open: boolean; id: string; done?: number; total?: number; onToggle: () => void };
  encryption?: ComponentProps<typeof E2eeBadge>;
  avatars: ComponentProps<typeof AvatarStack>["avatars"];
  pending: number;
  inspector: boolean;
  notifications: boolean;
  searchOpen: boolean;
  searchEnabled?: boolean;
  /** 加密本地偏好里的安静到期时间；哨兵值表示「安静到我打开它」。 */
  quietUntil?: number | null;
  /** 成员与助手抽屉是否开着；传了才渲染 aria-expanded。 */
  membersOpen?: boolean;
  onQuietUntilChange?: (until: number | null) => void;
  onSearch: () => void;
  onNotify: () => void;
  onInvite: () => void;
  onMembers: () => void;
  onInspector: () => void;
}) {
  const [quietMenuOpen, setQuietMenuOpen] = useState(false);
  const [compactHeader, setCompactHeader] = useState(false);
  const quietMenuRef = useRef<HTMLDivElement | null>(null);
  const quietActive = isRoomQuietActive(quietUntil, Date.now());
  const quietMode = quietActive ? roomQuietModeLabel(quietUntil) : "";

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const query = window.matchMedia(`(max-width: ${MOBILE_COMPACT_HEADER_MAX_PX}px)`);
    const sync = () => setCompactHeader(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (!quietMenuOpen) return undefined;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && quietMenuRef.current && !quietMenuRef.current.contains(event.target)) {
        setQuietMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "Escape") setQuietMenuOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [quietMenuOpen]);

  function chooseQuiet(until: number | null) {
    setQuietMenuOpen(false);
    onQuietUntilChange?.(until);
  }
  return <header className="wb-room-head">
    <div className="wb-room-head__glass">
      <div className="wb-room-head__content">
        <Link className="wb-room-back wb-mobile" to="/home" aria-label="返回房间"><PaperIcon name="back" size={19} /></Link>
        <div className="wb-room-head__title">
          <h1 title={name}>{name}</h1>
          {encryption && <E2eeBadge {...encryption} roomHeader />}
        </div>
        <div className="wb-room-head__actions">
          {!compactHeader && <button type="button" className="wb-head-members" aria-label="打开成员"
            aria-haspopup="dialog" aria-expanded={membersOpen} onClick={onMembers}>
            {avatars.length ? <AvatarStack avatars={avatars} max={3} /> : <Users size={17} aria-hidden="true" />}
          </button>}
          <IconButton label={encryption ? "本机搜索加密消息" : "搜索消息"} pressed={searchOpen} disabled={!searchEnabled}
            data-room-search-trigger={searchEnabled ? "" : undefined} onClick={onSearch}><PaperIcon name="search" /></IconButton>
          {!compactHeader && <>
            <IconButton className="wb-desktop" label={notifications ? "助手回复通知已开启" : "开启助手回复通知"} pressed={notifications} onClick={onNotify}>
              <PaperIcon name="bell" />
            </IconButton>
            <Button className="wb-desktop" variant="secondary" size="sm" aria-label="邀请成员或助手" onClick={onInvite}><PaperIcon name="invite" size={15} />邀请</Button>
            <IconButton className="wb-mobile" label="邀请成员或助手" onClick={onInvite}><PaperIcon name="invite" size={19} /></IconButton>
            {checklist && <button type="button" className="wb-checklist-toggle" aria-expanded={checklist.open}
              aria-controls={checklist.id} onClick={checklist.onToggle}>
              <PaperIcon name="list" size={15} />清单
              {checklist.total !== undefined && checklist.total > 0 && <span>{checklist.done}/{checklist.total}</span>}
            </button>}
            {onQuietUntilChange && (
              <div className="wb-room-quiet" ref={quietMenuRef}>
                <IconButton
                  label={quietActive ? `房间安静设置（${quietMode}）` : "房间安静设置"}
                  pressed={quietActive}
                  aria-haspopup="menu"
                  aria-expanded={quietMenuOpen}
                  onClick={() => setQuietMenuOpen((open) => !open)}
                >
                  <PaperIcon name="moon" />
                </IconButton>
                {quietMenuOpen && (
                  <div className="wb-room-quiet__menu" role="menu" aria-label="房间安静">
                    {quietActive && <p className="wb-room-quiet__state">正在{quietMode}，普通提醒先不打扰；等你拍板的高风险事项仍会提醒。</p>}
                    <button type="button" role="menuitem" className="wb-room-quiet__item" aria-current={quietActive && quietUntil !== ROOM_QUIET_UNTIL_OPEN_SENTINEL ? "true" : undefined} onClick={() => chooseQuiet(Date.now() + ROOM_QUIET_ONE_HOUR_MS)}>安静 1 小时</button>
                    <button type="button" role="menuitem" className="wb-room-quiet__item" aria-current={quietActive && quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL ? "true" : undefined} onClick={() => chooseQuiet(ROOM_QUIET_UNTIL_OPEN_SENTINEL)}>安静到我打开它</button>
                    {quietActive && (
                      <button type="button" role="menuitem" className="wb-room-quiet__item" onClick={() => chooseQuiet(null)}>
                        恢复提醒
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}
          </>}
          {compactHeader && <CompactHeaderOverflow
            avatarCount={avatars.length}
            checklist={checklist}
            quietActive={quietActive}
            quietMode={quietMode}
            quietUntil={quietUntil}
            onMembers={onMembers}
            onInvite={onInvite}
            onQuietUntilChange={onQuietUntilChange}
          />}
          <div className="wb-room-more">
            <Button className="wb-room-info" variant="secondary" size="sm" aria-label="更多房间操作" aria-keyshortcuts="Control+. Meta+." aria-pressed={inspector} onClick={onInspector}>
              <PaperIcon name="panel" size={15} /><span className="wb-room-info__label">房间操作</span>
            </Button>
            {pending > 0 && <span className="wb-room-more__dot" role="img" aria-label={`${pending} 个待审批`} />}
          </div>
        </div>
      </div>
    </div>
  </header>;
}

function CompactHeaderOverflow({
  avatarCount,
  checklist,
  quietActive,
  quietMode,
  quietUntil,
  onMembers,
  onInvite,
  onQuietUntilChange,
}: {
  avatarCount: number;
  checklist?: { open: boolean; id: string; done?: number; total?: number; onToggle: () => void };
  quietActive: boolean;
  quietMode: string;
  quietUntil: number | null;
  onMembers: () => void;
  onInvite: () => void;
  onQuietUntilChange?: (until: number | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && menuRef.current && !menuRef.current.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  function chooseQuiet(until: number | null) {
    setOpen(false);
    onQuietUntilChange?.(until);
  }

  return (
    <div className="wb-room-quiet" ref={menuRef}>
      <IconButton
        label="更多房间功能"
        pressed={open}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <MoreHorizontal size={18} aria-hidden="true" />
      </IconButton>
      {open && (
        <div className="wb-room-quiet__menu" role="menu" aria-label="更多房间功能">
          <button type="button" role="menuitem" className="wb-room-quiet__item"
            onClick={() => { setOpen(false); onMembers(); }}>
            打开成员{avatarCount > 0 ? `（${avatarCount}）` : ""}
          </button>
          <button type="button" role="menuitem" className="wb-room-quiet__item"
            onClick={() => { setOpen(false); onInvite(); }}>
            邀请成员或助手
          </button>
          {checklist && (
            <button type="button" role="menuitem" className="wb-room-quiet__item"
              onClick={() => { setOpen(false); checklist.onToggle(); }}>
              清单{checklist.total !== undefined && checklist.total > 0 ? `（${checklist.done}/${checklist.total}）` : ""}
            </button>
          )}
          {onQuietUntilChange && (
            <>
              {quietActive && <p className="wb-room-quiet__state">正在{quietMode}，普通提醒先不打扰；等你拍板的高风险事项仍会提醒。</p>}
              <button type="button" role="menuitem" className="wb-room-quiet__item"
                aria-current={quietActive && quietUntil !== ROOM_QUIET_UNTIL_OPEN_SENTINEL ? "true" : undefined}
                onClick={() => chooseQuiet(Date.now() + ROOM_QUIET_ONE_HOUR_MS)}>
                安静 1 小时
              </button>
              <button type="button" role="menuitem" className="wb-room-quiet__item"
                aria-current={quietActive && quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL ? "true" : undefined}
                onClick={() => chooseQuiet(ROOM_QUIET_UNTIL_OPEN_SENTINEL)}>
                安静到我打开它
              </button>
              {quietActive && (
                <button type="button" role="menuitem" className="wb-room-quiet__item" onClick={() => chooseQuiet(null)}>
                  恢复提醒
                </button>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
