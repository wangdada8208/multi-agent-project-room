import {
  moveComposerOptionIndex,
  resolveComposerMenuKeyAction,
  type ComposerMenuExtendedKeyAction,
  type ComposerOptionDirection,
} from "../../domain/streamingMarkdownAndComposerUx";

export const composerMenuHint = "↑↓ 选择 · Enter 确认 · Esc 关闭";
export const composerMenuExtendedHint = "↑↓ 选择 · Home/End 首尾 · Enter 确认 · Esc 关闭";

export function composerMenuKey(event: Pick<KeyboardEvent, "key" | "shiftKey" | "ctrlKey" | "metaKey" | "altKey">) {
  if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return null;
  switch (event.key) {
    case "Escape": return "dismiss";
    case "ArrowDown": return "next";
    case "ArrowUp": return "previous";
    case "Enter": return "confirm";
    case "Tab": return "complete";
    default: return null;
  }
}

export function composerMenuExtendedKey(
  event: Pick<KeyboardEvent, "key" | "shiftKey" | "ctrlKey" | "metaKey" | "altKey">,
): ComposerMenuExtendedKeyAction | null {
  return resolveComposerMenuKeyAction(event);
}

export function moveComposerOption(index: number, count: number, direction: "next" | "previous"): number {
  return count === 0 ? 0 : (index % count + (direction === "next" ? 1 : count - 1)) % count;
}

export function moveComposerOptionSafe(
  index: number,
  count: number,
  direction: ComposerOptionDirection,
  pageSize?: number,
): number {
  return moveComposerOptionIndex(index, count, direction, pageSize);
}
