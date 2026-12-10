import type { ComponentProps } from "react";
import { PaperIcon } from "../ui/PaperIcon";
import { Link } from "react-router-dom";
import { Glass } from "glisse";
import "../ui/glisseCompat";
import { AvatarStack } from "../ui/AvatarStack";
import { Button } from "../ui/Button";
import { IconButton } from "../ui/IconButton";
import { E2eeBadge } from "./E2eeBadge";

export function RoomHeader({ name, encryption, checklist, avatars, pending, inspector, notifications, searchOpen, searchEnabled = true, onSearch, onNotify, onInvite, onMembers, onInspector }: {
  name: string;
  checklist?: { open: boolean; id: string; done?: number; total?: number; onToggle: () => void };
  encryption?: ComponentProps<typeof E2eeBadge>;
  avatars: ComponentProps<typeof AvatarStack>["avatars"];
  pending: number;
  inspector: boolean;
  notifications: boolean;
  searchOpen: boolean;
  searchEnabled?: boolean;
  onSearch: () => void;
  onNotify: () => void;
  onInvite: () => void;
  onMembers: () => void;
  onInspector: () => void;
}) {
  return <header className="wb-room-head">
    <Glass variant="regular" data-glass-scope="chrome" className="wb-room-head__glass">
      <div className="wb-room-head__content">
        <Link className="wb-room-back wb-mobile" to="/home" aria-label="返回房间"><PaperIcon name="back" size={19} /></Link>
        <div className="wb-room-head__title">
          <h1 title={name}>{name}</h1>
          {encryption && <E2eeBadge {...encryption} roomHeader />}
        </div>
        <div className="wb-room-head__actions">
          <button type="button" className="wb-head-members wb-desktop" aria-label="打开成员" onClick={onMembers}>
            {avatars.length ? <AvatarStack avatars={avatars} max={3} /> : <PaperIcon name="invite" />}
          </button>
          <IconButton label={encryption ? "本机搜索加密消息" : "搜索消息"} pressed={searchOpen} disabled={!searchEnabled}
            data-room-search-trigger={searchEnabled ? "" : undefined} onClick={onSearch}><PaperIcon name="search" /></IconButton>
          <IconButton className="wb-desktop" label={notifications ? "助手回复通知已开启" : "开启助手回复通知"} pressed={notifications} onClick={onNotify}>
            <PaperIcon name="bell" />
          </IconButton>
          <Button className="wb-desktop" variant="secondary" size="sm" aria-label="邀请成员或助手" onClick={onInvite}><PaperIcon name="invite" size={15} />邀请</Button>
          <IconButton className="wb-mobile" label="邀请成员或助手" onClick={onInvite}><PaperIcon name="invite" size={19} /></IconButton>
          {checklist && <button type="button" className="wb-checklist-toggle" aria-expanded={checklist.open}
            aria-controls={checklist.id} onClick={checklist.onToggle}>
            <PaperIcon name="list" size={15} />清单
            {checklist.total !== undefined && <span>{checklist.done}/{checklist.total}</span>}
          </button>}
          <div className="wb-room-more">
            <IconButton label="更多房间操作" pressed={inspector} onClick={onInspector}><PaperIcon name="more" /></IconButton>
            {pending > 0 && <span className="wb-room-more__dot" role="img" aria-label={`${pending} 个待审批`} />}
          </div>
        </div>
      </div>
    </Glass>
  </header>;
}
