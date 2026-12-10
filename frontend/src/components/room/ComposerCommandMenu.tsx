import { useEffect } from "react";
import { Glass } from "glisse";
import "../ui/glisseCompat";
import {
  ClipboardCheck,
  ClipboardPlus,
  Handshake,
  LockKeyhole,
  MessagesSquare,
  Paperclip,
  Search,
  UserPlus,
} from "lucide-react";
import { scrollComposerOptionIntoView } from "./composerMenuScroll";
import type { ComposerMenuAction, ComposerMenuActionId } from "./composerMenuActions";

const icons: Record<ComposerMenuActionId, typeof Search> = {
  progress: MessagesSquare,
  "open-checklist": ClipboardCheck,
  attachment: Paperclip,
  checklist: ClipboardPlus,
  search: Search,
  invite: UserPlus,
  lock: LockKeyhole,
  handoff: Handshake,
};

export function composerCommandOptionId(menuId: string, actionId: string): string {
  return `${menuId}-${encodeURIComponent(actionId)}`;
}

export function ComposerCommandMenu({ id, items, activeId, onChoose }: {
  id: string;
  items: readonly ComposerMenuAction[];
  activeId?: string;
  onChoose: (action: ComposerMenuAction) => void;
}) {
  useEffect(() => {
    if (!activeId) return;
    const option = document.getElementById(composerCommandOptionId(id, activeId));
    if (option) scrollComposerOptionIntoView(option);
  }, [activeId, id]);

  return (
    <div className="composer-command-menu-shell">
      <Glass variant="regular" className="composer-command-menu-shell__glass">
        <div className="composer-command-menu" id={id} role="listbox" aria-label="可用动作">
        {items.map((action) => {
          const Icon = icons[action.id];
          return (
            <button
              key={action.id}
              className="pd-row"
              id={composerCommandOptionId(id, action.id)}
              type="button"
              role="option"
              aria-selected={activeId === action.id}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => onChoose(action)}
            >
              <span className="composer-command-menu__icon" aria-hidden="true"><Icon size={17} strokeWidth={1.9} /></span>
              <span className="composer-command-menu__copy">
                <strong>{action.label}</strong>
                <small>{action.hint}</small>
              </span>
            </button>
          );
        })}
          <footer>↑↓ 选择 · Enter 使用 · Esc 关闭</footer>
        </div>
      </Glass>
    </div>
  );
}
