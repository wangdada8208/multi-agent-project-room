import {
  CALM_DRAWER_BEZIER,
  CALM_STANDARD_BEZIER,
  clampDurationMs,
  isValidCubicBezier,
  MAX_CALM_DURATION_MS,
  resolveCubicBezier,
  type CubicBezierTuple,
} from "../../lib/domain/roomDecisionAndMotion";

export const EASE_LAYER = [0.33, 1, 0.68, 1] as const;
export const EASE_SLIDE = [0.25, 1, 0.5, 1] as const;
export const EASE_POP = [0.2, 0, 0.2, 1] as const;
export const EASE_BACK = [0.34, 1.56, 0.64, 1] as const;
export const EASE_MORPH = [0.37, 0, 0.63, 1] as const;
export const EASE_DRAWER = CALM_DRAWER_BEZIER;
export const EASE_CALM_STANDARD = CALM_STANDARD_BEZIER;
export const LAYER_MS = 300;
export const MOBILE_SLIDE_MS = 450;
export const POP_MS = 150;
export const BACK_MS = 250;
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
