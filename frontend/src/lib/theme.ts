import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";

const STORAGE_KEY = "mapr-theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";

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

function applyTheme(value: ThemePreference, dark = window.matchMedia?.(DARK_QUERY).matches ?? false) {
  document.documentElement.dataset.theme = value === "system" ? (dark ? "dark" : "light") : value;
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
