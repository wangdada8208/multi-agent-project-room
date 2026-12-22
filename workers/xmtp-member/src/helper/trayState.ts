/**
 * 环境托盘状态机（Wave 133D P1-1）——纯状态机缝，不冒充图标。
 *
 * 输入 = 既有派生信号（seat 心跳新鲜度、待拍板数、paused 标志）；
 * 输出 = 封闭枚举 `idle|working|needs_you|paused|offline` + `badgeCount`。
 *
 * 规则（spec 定死）：
 * - needs_you 仅 pending>0（blocked/待拍板）时出现；
 * - paused 压过 working（暂停中的助手不算「在干活」）；
 * - offline 由心跳超时派生（90s），且压过一切（连 needs_you 也不出声——离线时谈不上拍板）；
 * - badgeCount 与待拍板数一致（仅 needs_you 时携带，其余为 0）。
 *
 * 原生图标/签名安装器不在本波（spec 明示）；`TrayAdapter` 缝供后续原生波接入。
 */

/** 心跳间隔 30s（与既有 seat 心跳派生同源）。 */
export const HEARTBEAT_INTERVAL_SECONDS = 30;

/** 离线判定阈值 = 3 × 心跳间隔（90s）；改心跳间隔必须同步改这里——同源常量在此锁定。 */
export const HEARTBEAT_OFFLINE_THRESHOLD_SECONDS = HEARTBEAT_INTERVAL_SECONDS * 3;

export type TrayState = "idle" | "working" | "needs_you" | "paused" | "offline";

export interface TraySignals {
  /** 最近一次 seat 心跳距今的秒数（无心跳时传 Infinity）。 */
  seatHeartbeatAgeSeconds: number;
  /** 待拍板数（consent pending + blocked 派生计数）。 */
  pendingDecisions: number;
  /** 全局暂停标志（暂停全部助手入口）。 */
  paused: boolean;
  /** 是否有席位在执行任务。 */
  anyWorking: boolean;
}

export interface TraySnapshot {
  state: TrayState;
  badgeCount: number;
}

export function deriveTrayState(input: TraySignals): TraySnapshot {
  if (!input || typeof input !== "object") {
    return { state: "offline", badgeCount: 0 };
  }
  // 边界归一化：非有限信号不得污染徽标（Infinity 会让 badgeCount 序列化成 null、NaN 会静默吞掉待拍板）。
  // +Infinity 待拍板视为「至少有一件」并钳到安全整数；负心跳年龄（时钟回拨）按 0 处理，NaN 年龄保留非有限走 offline。
  const signals: TraySignals = {
    ...input,
    paused: input.paused === true,
    anyWorking: input.anyWorking === true,
    seatHeartbeatAgeSeconds: Number.isFinite(input.seatHeartbeatAgeSeconds)
      ? Math.max(0, input.seatHeartbeatAgeSeconds)
      : input.seatHeartbeatAgeSeconds,
    pendingDecisions: Number.isFinite(input.pendingDecisions)
      ? Math.min(input.pendingDecisions, Number.MAX_SAFE_INTEGER)
      : input.pendingDecisions > 0
        ? Number.MAX_SAFE_INTEGER
        : 0,
  };
  const pending = Math.max(0, Math.floor(signals.pendingDecisions));
  const age = signals.seatHeartbeatAgeSeconds;
  if (!Number.isFinite(age) || age > HEARTBEAT_OFFLINE_THRESHOLD_SECONDS) {
    return { state: "offline", badgeCount: 0 };
  }
  if (pending > 0) return { state: "needs_you", badgeCount: pending };
  if (signals.paused) return { state: "paused", badgeCount: 0 };
  if (signals.anyWorking) return { state: "working", badgeCount: 0 };
  return { state: "idle", badgeCount: 0 };
}

/** 适配器缝：原生托盘波实现 `setState(state, badge)` 单方法即可接入。 */
export interface TrayAdapter {
  setState(state: TrayState, badgeCount: number): void;
}

/** 默认实现：什么都不画（网页里不冒充系统托盘——spec 明示）。 */
export const noopTrayAdapter: TrayAdapter = {
  setState() {},
};

/** 唤起快捷键描述，供前端提示文案引用（⌥Space / Ctrl+Space）。 */
export const TRAY_SUMMON_SHORTCUT = "⌥Space / Ctrl+Space";
