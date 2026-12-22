import { computeMenuScrollDelta } from "../../domain/streamingMarkdownAndComposerUx";

export function scrollComposerOptionIntoView(option: HTMLElement) {
  const menu = option.closest<HTMLElement>('[role="listbox"]');
  if (!menu) return;
  const menuRect = menu.getBoundingClientRect();
  const optionRect = option.getBoundingClientRect();
  if (optionRect.top < menuRect.top) {
    menu.scrollTop -= menuRect.top - optionRect.top;
    return;
  }
  if (optionRect.bottom > menuRect.bottom) {
    menu.scrollTop += optionRect.bottom - menuRect.bottom;
  }
}

export function computeComposerMenuScrollOffset(
  menuRect: Pick<DOMRect, "top" | "bottom">,
  optionRect: Pick<DOMRect, "top" | "bottom">,
): number {
  return computeMenuScrollDelta(menuRect.top, menuRect.bottom, optionRect.top, optionRect.bottom);
}
