// 房间安静语义（Wave 144C §1.3，Telegram 静音借鉴）：状态仍走加密 localPrefs 的 quiet 记录。
// - 「安静 1 小时」：dueAt = 现在 + 1 小时，到期自动失效。
// - 「安静到我打开它」：dueAt = 一个远期哨兵；下次进房（记录时间早于本次挂载）时自动清除。
// 静默只关非紧急提醒，高风险待拍板（pending 红点、拍板卡）永不隐藏——由调用方保证。

import { isQuietTimestampValidFuture, normalizeQuietTimestamp } from "../../domain/onboardingOverlaysAndHooksGuards";

export const ROOM_QUIET_ONE_HOUR_MS = 60 * 60 * 1000;
export const ROOM_QUIET_UNTIL_OPEN_SENTINEL = Number.MAX_SAFE_INTEGER;

export function isRoomQuietActive(quietUntil: number | null, nowMs: number): boolean {
  return quietUntil !== null && quietUntil > nowMs;
}

export function roomQuietModeLabel(quietUntil: number | null): string {
  if (quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL) return "安静到我打开它";
  if (quietUntil !== null) return "安静 1 小时";
  return "";
}

/**
 * 「安静到我打开它」只在下一次进房时清除：本次页面挂载后刚设置的记录
 * （at >= mountedAtMs）不会被自己误清；早于本次挂载的哨兵记录才算「我又打开了它」。
 */
export function shouldClearRoomQuietOnOpen(input: {
  quietUntil: number | null;
  quietRecordAt: number | null;
  mountedAtMs: number;
}): boolean {
  return input.quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL
    && input.quietRecordAt !== null
    && input.quietRecordAt < input.mountedAtMs;
}

export function normalizeRoomQuietUntil(value: unknown): number | null {
  return normalizeQuietTimestamp(value, ROOM_QUIET_UNTIL_OPEN_SENTINEL);
}

export function isRoomQuietActiveSafe(quietUntil: unknown, nowMs: unknown): boolean {
  return isQuietTimestampValidFuture(quietUntil, nowMs, ROOM_QUIET_UNTIL_OPEN_SENTINEL);
}
