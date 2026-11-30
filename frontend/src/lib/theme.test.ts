// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { getThemePreference, initializeTheme, setThemePreference, subscribeThemePreference } from "./theme";

afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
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
