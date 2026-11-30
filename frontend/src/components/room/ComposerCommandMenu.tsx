import { useEffect } from "react";
import { ClipboardPlus, Handshake, LockKeyhole, Search, UserPlus } from "lucide-react";
import type { ComposerCommandAction } from "../../lib/domain/composerCommands";

const icons = {
  checklist: ClipboardPlus,
  search: Search,
  invite: UserPlus,
  lock: LockKeyhole,
  handoff: Handshake,
} as const;

export function composerCommandOptionId(menuId: string, actionId: string): string {
  return `${menuId}-${encodeURIComponent(actionId)}`;
}

export function ComposerCommandMenu({ id, items, activeId, onChoose }: {
  id: string;
  items: readonly ComposerCommandAction[];
  activeId?: string;
  onChoose: (action: ComposerCommandAction) => void;
}) {
  useEffect(() => {
    if (!activeId) return;
    document.getElementById(composerCommandOptionId(id, activeId))?.scrollIntoView?.({ block: "nearest" });
  }, [activeId, id]);

  return (
    <div className="composer-command-menu" id={id} role="listbox" aria-label="可用动作">
      {items.map((action) => {
        const Icon = icons[action.id];
        return (
          <button
            key={action.id}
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
  );
}
