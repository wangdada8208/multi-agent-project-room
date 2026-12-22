import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";

const STORAGE_KEY = "mapr-theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";
const THEME_SWITCHING_ATTR = "data-theme-switching";

type ViewTransitionDocument = Document & {
  startViewTransition?: (updateCallback: () => void) => { finished?: Promise<void> };
};

let clearGuardFrame: number | null = null;

type StoredThemePreference =
  | { available: true; value: ThemePreference }
  | { available: false };

function readStoredThemePreference(): StoredThemePreference {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return {
      available: true,
      value: value === "light" || value === "dark" || value === "system" ? value : "system",
    };
  } catch {
    // Storage can be unavailable in private or embedded browsing.
    return { available: false };
  }
}

let fallbackPreference: ThemePreference | undefined;
let preferFallbackPreference = false;

export function getThemePreference(): ThemePreference {
  if (preferFallbackPreference && fallbackPreference) return fallbackPreference;
  const stored = readStoredThemePreference();
  return stored.available ? stored.value : fallbackPreference ?? "system";
}

const listeners = new Set<() => void>();

function resolveTheme(value: ThemePreference, dark = window.matchMedia?.(DARK_QUERY).matches ?? false): "light" | "dark" {
  return value === "system" ? (dark ? "dark" : "light") : value;
}

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && (window.matchMedia?.(REDUCED_MOTION_QUERY).matches ?? false);
}

function applyTheme(value: ThemePreference, dark = window.matchMedia?.(DARK_QUERY).matches ?? false) {
  const root = document.documentElement;
  if (clearGuardFrame !== null && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(clearGuardFrame);
    clearGuardFrame = null;
  }
  root.setAttribute(THEME_SWITCHING_ATTR, "");
  root.dataset.theme = resolveTheme(value, dark);
  if (typeof window !== "undefined") {
    void window.getComputedStyle?.(root).color;
  }
  if (typeof requestAnimationFrame === "function") {
    clearGuardFrame = requestAnimationFrame(() => {
      clearGuardFrame = null;
      root.removeAttribute(THEME_SWITCHING_ATTR);
    });
  } else {
    root.removeAttribute(THEME_SWITCHING_ATTR);
  }
}

function notifyThemePreferenceListeners() {
  for (const listener of [...listeners]) listener();
}

function handleStorage(event: StorageEvent) {
  if (event.key !== STORAGE_KEY && event.key !== null) return;
  if (event.storageArea) {
    try {
      if (event.storageArea !== localStorage) return;
    } catch {
      return;
    }
  }
  preferFallbackPreference = false;
  const next = getThemePreference();
  fallbackPreference = next;
  applyTheme(next);
  notifyThemePreferenceListeners();
}

export function subscribeThemePreference(listener: () => void): () => void {
  listeners.add(listener);
  if (typeof window !== "undefined" && listeners.size === 1) {
    window.addEventListener("storage", handleStorage);
  }
  return () => {
    listeners.delete(listener);
    if (typeof window !== "undefined" && listeners.size === 0) {
      window.removeEventListener("storage", handleStorage);
    }
  };
}

export function useThemePreference(): ThemePreference {
  return useSyncExternalStore(subscribeThemePreference, getThemePreference, getThemePreference);
}

export function setThemePreference(value: ThemePreference) {
  // Keep entry chunk free of lazy guard module imports while enforcing the closed whitelist.
  value = value === "light" || value === "dark" || value === "system" ? value : "system";
  fallbackPreference = value;
  try {
    localStorage.setItem(STORAGE_KEY, value);
    preferFallbackPreference = false;
  } catch {
    // Apply the preference for the current page even without storage.
    preferFallbackPreference = true;
  }
  const nextTheme = resolveTheme(value);
  const startViewTransition = (document as ViewTransitionDocument).startViewTransition;
  if (
    typeof startViewTransition === "function"
    && !prefersReducedMotion()
    && document.documentElement.dataset.theme !== nextTheme
  ) {
    try {
      const transition = startViewTransition.call(document, () => {
        applyTheme(value);
        notifyThemePreferenceListeners();
      });
      transition?.finished?.catch(() => {});
      return;
    } catch {
      // Fall back to an immediate atomic theme switch when View Transitions fail.
    }
  }
  applyTheme(value);
  notifyThemePreferenceListeners();
}

export function initializeTheme() {
  fallbackPreference = getThemePreference();
  const media = window.matchMedia?.(DARK_QUERY);
  applyTheme(fallbackPreference, media?.matches);
  const update = (event: MediaQueryListEvent) => {
    if (getThemePreference() === "system") applyTheme("system", event.matches);
  };
  media?.addEventListener("change", update);
  return () => media?.removeEventListener("change", update);
}
