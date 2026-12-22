import { isPrototypeKey } from "../../domain/onboardingOverlaysAndHooksGuards";

type ShortcutKey = Pick<KeyboardEvent,
  "key" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey" | "isComposing" | "keyCode" | "defaultPrevented" | "repeat"
>;

export function roomShortcut(event: ShortcutKey, context: {
  editing: boolean;
  overlayOpen: boolean;
  canCompose: boolean;
}) {
  if (!event || !context || typeof event.key !== "string" || isPrototypeKey(event.key)) return null;
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat
    || event.altKey || context.editing || context.overlayOpen) return null;

  if (event.ctrlKey || event.metaKey) {
    return event.key === "." && !event.shiftKey && event.ctrlKey !== event.metaKey ? "inspector" : null;
  }
  if (!context.canCompose) return null;
  if (event.key === "/" && !event.shiftKey) return "slash";
  if (event.key === "@") return "mention";
  return null;
}
