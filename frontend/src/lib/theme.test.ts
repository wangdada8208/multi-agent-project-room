// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { getThemePreference, initializeTheme, setThemePreference, subscribeThemePreference } from "./theme";

afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  document.documentElement.removeAttribute("data-theme-switching");
  Reflect.deleteProperty(document, "startViewTransition");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("follows the system setting until a preference overrides it and restores it on startup", () => {
  const media = Object.assign(new EventTarget(), { matches: true });
  vi.stubGlobal("matchMedia", vi.fn(() => media));
  const setSystemDark = (matches: boolean) => {
    media.matches = matches;
    media.dispatchEvent(Object.assign(new Event("change"), { matches }));
  };

  localStorage.setItem("mapr-theme", "invalid");
  expect(getThemePreference()).toBe("system");
  const stop = initializeTheme();
  try {
    expect(document.documentElement.dataset.theme).toBe("dark");
    setSystemDark(false);
    expect(document.documentElement.dataset.theme).toBe("light");
    setThemePreference("dark");
    expect(localStorage.getItem("mapr-theme")).toBe("dark");
    setSystemDark(false);
    expect(document.documentElement.dataset.theme).toBe("dark");
    setThemePreference("system");
    expect(localStorage.getItem("mapr-theme")).toBe("system");
    expect(document.documentElement.dataset.theme).toBe("light");
  } finally {
    stop();
  }

  localStorage.setItem("mapr-theme", "light");
  setSystemDark(true);
  const stopAfterReload = initializeTheme();
  try {
    expect(document.documentElement.dataset.theme).toBe("light");
  } finally {
    stopAfterReload();
  }
});

it("notifies subscribers immediately when any caller changes the preference", () => {
  const listener = vi.fn();
  const unsubscribe = subscribeThemePreference(listener);

  setThemePreference("dark");
  expect(listener).toHaveBeenCalledTimes(1);
  expect(getThemePreference()).toBe("dark");
  expect(document.documentElement.dataset.theme).toBe("dark");

  setThemePreference("light");
  expect(listener).toHaveBeenCalledTimes(2);
  expect(getThemePreference()).toBe("light");
  expect(document.documentElement.dataset.theme).toBe("light");

  unsubscribe();
  setThemePreference("system");
  expect(listener).toHaveBeenCalledTimes(2);
});

it("keeps the in-page preference readable when storage rejects writes", () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("storage unavailable");
  });
  const listener = vi.fn();
  const unsubscribe = subscribeThemePreference(listener);
  try {
    setThemePreference("dark");
    expect(getThemePreference()).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(listener).toHaveBeenCalledTimes(1);
  } finally {
    unsubscribe();
  }
});

it("applies and broadcasts cross-tab storage changes", () => {
  const listener = vi.fn();
  const unsubscribe = subscribeThemePreference(listener);
  try {
    localStorage.setItem("mapr-theme", "dark");
    window.dispatchEvent(new StorageEvent("storage", {
      key: "mapr-theme",
      newValue: "dark",
      storageArea: localStorage,
    }));

    expect(listener).toHaveBeenCalledTimes(1);
    expect(getThemePreference()).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");

    localStorage.clear();
    window.dispatchEvent(new StorageEvent("storage", {
      key: null,
      storageArea: localStorage,
    }));
    expect(listener).toHaveBeenCalledTimes(2);
    expect(getThemePreference()).toBe("system");
  } finally {
    unsubscribe();
  }
});

it("ignores storage events for unrelated keys", () => {
  const listener = vi.fn();
  const unsubscribe = subscribeThemePreference(listener);
  try {
    window.dispatchEvent(new StorageEvent("storage", {
      key: "someone-else",
      newValue: "dark",
      storageArea: localStorage,
    }));
    expect(listener).not.toHaveBeenCalled();
  } finally {
    unsubscribe();
  }
});

it("wraps user-initiated theme changes in startViewTransition and clears the transition-suppression guard on the next frame", () => {
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", vi.fn((cb: FrameRequestCallback) => {
    frames.push(cb);
    return frames.length;
  }));
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn(() => Object.assign(new EventTarget(), { matches: false })));

  const startViewTransition = vi.fn((cb: () => void) => {
    cb();
    return { finished: Promise.resolve() };
  });
  Object.defineProperty(document, "startViewTransition", {
    configurable: true,
    writable: true,
    value: startViewTransition,
  });

  document.documentElement.dataset.theme = "light";
  const listener = vi.fn();
  const unsubscribe = subscribeThemePreference(listener);
  try {
    setThemePreference("dark");
    expect(startViewTransition).toHaveBeenCalledTimes(1);
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.hasAttribute("data-theme-switching")).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    // Repeating the same resolved theme skips startViewTransition.
    setThemePreference("dark");
    expect(startViewTransition).toHaveBeenCalledTimes(1);

    // Next animation frame clears the guard.
    frames.at(-1)?.(16);
    expect(document.documentElement.hasAttribute("data-theme-switching")).toBe(false);
  } finally {
    unsubscribe();
  }
});

it("bypasses startViewTransition when reduced motion is enabled or on startup, storage sync, and system changes", () => {
  const darkMedia = Object.assign(new EventTarget(), { matches: false });
  let reducedMotion = true;
  vi.stubGlobal("matchMedia", vi.fn((query: string) => (
    query === "(prefers-reduced-motion: reduce)"
      ? Object.assign(new EventTarget(), { matches: reducedMotion })
      : darkMedia
  )));

  const startViewTransition = vi.fn((cb: () => void) => {
    cb();
    return { finished: Promise.resolve() };
  });
  Object.defineProperty(document, "startViewTransition", {
    configurable: true,
    writable: true,
    value: startViewTransition,
  });

  // Startup stays synchronous without View Transitions.
  const stop = initializeTheme();
  try {
    expect(startViewTransition).not.toHaveBeenCalled();
    expect(document.documentElement.dataset.theme).toBe("light");

    // Reduced motion bypasses View Transitions.
    setThemePreference("dark");
    expect(startViewTransition).not.toHaveBeenCalled();
    expect(document.documentElement.dataset.theme).toBe("dark");

    // Even with reduced motion off, storage sync and system changes bypass View Transitions.
    reducedMotion = false;
    const unsubscribe = subscribeThemePreference(() => {});
    try {
      localStorage.setItem("mapr-theme", "system");
      window.dispatchEvent(new StorageEvent("storage", {
        key: "mapr-theme",
        newValue: "system",
        storageArea: localStorage,
      }));
      expect(startViewTransition).not.toHaveBeenCalled();
      expect(document.documentElement.dataset.theme).toBe("light");

      darkMedia.matches = true;
      darkMedia.dispatchEvent(Object.assign(new Event("change"), { matches: true }));
      expect(startViewTransition).not.toHaveBeenCalled();
      expect(document.documentElement.dataset.theme).toBe("dark");
    } finally {
      unsubscribe();
    }
  } finally {
    stop();
  }
});
