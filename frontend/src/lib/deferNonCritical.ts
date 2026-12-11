/**
 * 非关键后台工作延迟调度（Wave 141C）：房间入场时，统计上报与外壳房间列表
 * 不是首屏必需，延后到用户第一次操作之后（或兜底超时）再做，避免挤占
 * bootstrap / 撤权核对 / WS 票据等关键请求。本函数只负责计时与监听，
 * 不改变回调本身的任何安全语义（撤权、鉴权从不在此延迟）。
 */

export const DEFER_NON_CRITICAL_FALLBACK_MS = 6_000;

const INTERACTION_EVENTS = ["pointerdown", "keydown", "touchstart"] as const;

export interface DeferredNonCriticalHandle {
  cancel: () => void;
}

/**
 * 在用户第一次操作（点击/按键/触摸）后、或兜底超时后，恰好调用一次 callback。
 * 返回的 cancel 可取消尚未触发的调度（组件卸载/切换房间时必须调用）。
 */
export function scheduleAfterFirstInteraction(
  callback: () => void,
  fallbackMs: number = DEFER_NON_CRITICAL_FALLBACK_MS,
): DeferredNonCriticalHandle {
  if (typeof window === "undefined") {
    return { cancel: () => {} };
  }
  let settled = false;
  let timer: number | undefined;

  const cleanup = () => {
    if (timer !== undefined) window.clearTimeout(timer);
    timer = undefined;
    for (const type of INTERACTION_EVENTS) {
      window.removeEventListener(type, fire);
    }
  };
  const fire = () => {
    if (settled) return;
    settled = true;
    cleanup();
    callback();
  };

  for (const type of INTERACTION_EVENTS) {
    window.addEventListener(type, fire, { passive: true });
  }
  timer = window.setTimeout(fire, Math.max(0, fallbackMs));

  return {
    cancel: () => {
      if (settled) return;
      settled = true;
      cleanup();
    },
  };
}
