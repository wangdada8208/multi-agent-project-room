import {
  CALM_DRAWER_BEZIER,
  CALM_STANDARD_BEZIER,
  clampDurationMs,
  isValidCubicBezier,
  MAX_CALM_DURATION_MS,
  resolveCubicBezier,
  type CubicBezierTuple,
} from "../../lib/domain/roomDecisionAndMotion";

export const EASE_SMOOTH_OUT = [0.22, 1, 0.36, 1] as const;
export const EASE_PANEL = [0.32, 0.72, 0, 1] as const;
export const EASE_BOUNCE = [0.34, 1.36, 0.64, 1] as const;
export const EASE_BOUNCE_STRONG = [0.34, 3.85, 0.64, 1] as const;

export const DURATION_QUICK_S = 0.15;
export const DURATION_FAST_S = 0.25;
export const DURATION_MEDIUM_S = 0.35;
export const DURATION_SLOW_S = 0.4;
export const DURATION_VERY_SLOW_S = 0.5;

export const EASE_DRAWER = CALM_DRAWER_BEZIER;
export const EASE_CALM_STANDARD = CALM_STANDARD_BEZIER;
export const MAX_MOTION_MS = MAX_CALM_DURATION_MS;

export function clampMotionMs(ms: number): number {
  return clampDurationMs(ms, MAX_MOTION_MS);
}

export function isRestrainedBezier(curve: CubicBezierTuple): boolean {
  return isValidCubicBezier(curve);
}

export function resolveBezierCurve(curve: CubicBezierTuple): CubicBezierTuple {
  return resolveCubicBezier(curve);
}
