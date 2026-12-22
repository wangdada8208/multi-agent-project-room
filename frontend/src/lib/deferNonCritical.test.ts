// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { scheduleAfterFirstInteraction } from "./deferNonCritical";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

it("waits for the first interaction instead of firing immediately", () => {
  const callback = vi.fn();
  const handle = scheduleAfterFirstInteraction(callback, 6_000);
  expect(callback).not.toHaveBeenCalled();
  window.dispatchEvent(new Event("pointerdown"));
  expect(callback).toHaveBeenCalledTimes(1);
  window.dispatchEvent(new Event("keydown"));
  window.dispatchEvent(new Event("pointerdown"));
  expect(callback).toHaveBeenCalledTimes(1);
  handle.cancel();
});

it("falls back after the timeout when the user never interacts", () => {
  const callback = vi.fn();
  scheduleAfterFirstInteraction(callback, 6_000);
  vi.advanceTimersByTime(5_999);
  expect(callback).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(callback).toHaveBeenCalledTimes(1);
});

it("cancel prevents both interaction and fallback firing", () => {
  const callback = vi.fn();
  const handle = scheduleAfterFirstInteraction(callback, 6_000);
  handle.cancel();
  window.dispatchEvent(new Event("pointerdown"));
  vi.advanceTimersByTime(10_000);
  expect(callback).not.toHaveBeenCalled();
});
