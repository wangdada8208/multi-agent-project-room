import { useCallback, useEffect, useRef, type RefObject } from "react";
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
import { renderBodyPortal, useAnchoredOverlay } from "./roomOverlayPortal";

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

export function ComposerCommandMenu({ id, items, activeId, onChoose, anchorRef }: {
  id: string;
  items: readonly ComposerMenuAction[];
  activeId?: string;
  onChoose: (action: ComposerMenuAction) => void;
  anchorRef?: RefObject<HTMLElement | null>;
}) {
  const shellRef = useRef<HTMLDivElement | null>(null);
  const portaled = Boolean(anchorRef);

  const syncPosition = useCallback((anchor: HTMLElement, overlay: HTMLElement) => {
    const rect = anchor.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) return;
    const gap = window.innerWidth <= 767 ? 6 : 8;
    const bottom = Math.max(8, Math.round(window.innerHeight - rect.top + gap));
    const width = Math.max(200, Math.min(window.innerWidth - 16, Math.round(rect.width)));
    const left = Math.max(8, Math.min(Math.max(8, window.innerWidth - width - 8), Math.round(rect.left)));
    overlay.style.setProperty("--wb-composer-overlay-left", `${left}px`);
    overlay.style.setProperty("--wb-composer-overlay-bottom", `${bottom}px`);
    overlay.style.setProperty("--wb-composer-overlay-width", `${width}px`);
  }, []);

  useAnchoredOverlay(portaled, anchorRef, shellRef, syncPosition);

  useEffect(() => {
    if (!activeId) return;
    const option = document.getElementById(composerCommandOptionId(id, activeId));
    if (option) scrollComposerOptionIntoView(option);
  }, [activeId, id]);

  const shell = (
    <div ref={shellRef} className={`composer-command-menu-shell${portaled ? " composer-command-menu-shell--portaled" : ""}`}>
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

  return portaled ? renderBodyPortal(shell) : shell;
}
