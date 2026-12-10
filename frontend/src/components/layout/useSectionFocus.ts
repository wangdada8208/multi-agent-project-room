import { useEffect, type RefObject } from "react";
import { isEditableShortcutTarget } from "../../hooks/useGlobalShortcuts";

const tabbable = 'a[href], button, input, select, textarea, summary, [tabindex]';
const openModal = 'dialog[open], [role="dialog"][aria-modal="true"], [vaul-drawer][data-state="open"]';

function firstFocusable(containers: Iterable<HTMLElement>, exclude?: HTMLElement) {
  for (const container of containers) {
    for (const element of container.querySelectorAll<HTMLElement>(tabbable)) {
      if (exclude?.contains(element) || element.matches(':disabled, [aria-disabled="true"]') || element.tabIndex < 0) continue;
      if (!element.closest('[inert], [hidden], [aria-hidden="true"]') && element.checkVisibility({ visibilityProperty: true })) return element;
    }
  }
  return undefined;
}

export function nextSection(current: number, count: number, reverse: boolean): number {
  if (!count) return -1;
  if (current < 0) return reverse ? count - 1 : 0;
  return (current + (reverse ? -1 : 1) + count) % count;
}

export function useSectionFocus(shellRef: RefObject<HTMLDivElement | null>, navOpen: boolean) {
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key !== "F6" || event.defaultPrevented || event.isComposing || event.keyCode === 229
        || event.ctrlKey || event.altKey || event.metaKey || navOpen || isEditableShortcutTarget(event.target)
        || isEditableShortcutTarget(document.activeElement) || document.querySelector(openModal)) return;
      const shell = shellRef.current;
      if (!shell) return;
      const rail = shell.querySelector<HTMLElement>("[data-section=nav]");
      const main = shell.querySelector<HTMLElement>("[data-section=main]");
      const panel = shell.querySelector<HTMLElement>("[data-section=panel]") ?? shell.querySelector<HTMLElement>(".wb-inspector, [role=complementary]");
      const railSearch = rail?.querySelector<HTMLElement>(".app-rail__quick-jump");
      const mobileNav = shell.querySelector<HTMLElement>(".app-mobile-tabs");
      const zones = [
        { root: rail, target: railSearch?.checkVisibility() ? railSearch : undefined },
        { root: mobileNav, target: mobileNav ? firstFocusable([mobileNav]) : undefined },
        { root: main, target: main ? firstFocusable([main], panel ?? undefined) : undefined },
        { root: panel, target: panel ? firstFocusable([panel]) : undefined },
      ].filter((zone) => zone.target);
      const active = document.activeElement;
      const current = zones.findIndex(({ root }) => root?.contains(active) && (root !== main || !panel?.contains(active)));
      const next = zones[nextSection(current, zones.length, event.shiftKey)]?.target;
      if (!next) return;
      event.preventDefault();
      next.focus({ preventScroll: false });
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [shellRef, navOpen]);
}
