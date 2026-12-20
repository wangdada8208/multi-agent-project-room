import { useEffect } from "react";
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
import { composerMenuHint } from "./composerMenuKeys";
import { composerActionGroup, type ComposerMenuAction, type ComposerMenuActionId } from "./composerMenuActions";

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

function groupComposerActions(items: readonly ComposerMenuAction[]) {
  const groups: { label: string; items: ComposerMenuAction[] }[] = [];
  for (const item of items) {
    const label = composerActionGroup[item.id];
    const current = groups.at(-1);
    if (current?.label === label) current.items.push(item);
    else groups.push({ label, items: [item] });
  }
  return groups;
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
      <div className="composer-command-menu composer-menu__options" id={id} role="listbox" aria-label="可用动作">
        {groupComposerActions(items).map(({ label, items }, index) => (
          <div key={index} role="group" aria-label={label}>
            <div className="composer-menu__group-label" aria-hidden="true">{label}</div>
            {items.map((action) => {
              const Icon = icons[action.id];
              return (
                <button
                  key={action.id}
                  className="pd-row"
                  id={composerCommandOptionId(id, action.id)}
                  type="button"
                  tabIndex={-1}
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
          </div>
        ))}
      </div>
      {items.length === 0 && <p className="composer-menu__empty" role="status" aria-live="polite">没有匹配的常用动作</p>}
      <footer>{composerMenuHint}</footer>
    </div>
  );
}
