export const MAX_REPORTER_TARGETS = 1024;
const MAX_TIMER_DELAY_MS = 2_147_483_647;

export function reporterDelayMs(value: number | undefined, fallback: number, min = 1): number {
  min = clampMin(min); fallback = clampFallback(fallback);
  return value !== undefined && Number.isFinite(value) && value >= min
    ? Math.min(MAX_TIMER_DELAY_MS, Math.floor(value))
    : fallback;
}

function clampMin(n: number): number {
  return Number.isFinite(n) ? Math.min(MAX_TIMER_DELAY_MS, Math.max(0, Math.floor(n))) : 1;
}

function clampFallback(n: number): number {
  return Number.isFinite(n) && n >= 0 ? Math.min(MAX_TIMER_DELAY_MS, Math.floor(n)) : 1;
}
