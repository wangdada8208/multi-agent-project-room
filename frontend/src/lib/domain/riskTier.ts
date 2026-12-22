import {
  escalateRiskTier as joinRiskTier,
  riskTierRank,
  type MonotonicRiskLevel,
} from "../../domain/e2eeStorageAndTriageInvariants";

/**
 * 风险分层呈现（P1-3）：后端 risk_level 为唯一事实源，前端只做白话映射 + 图标文字双标。
 * high 逐条确认由后端守卫强制，前端批量遇 high 自动拆出提示，不绕过守卫。
 */
export type RiskTier = MonotonicRiskLevel;

export { riskTierRank };

export function riskTierOf(value: unknown): RiskTier {
  return value === "high" || value === "medium" ? value : "low";
}

export function escalateRiskTier(current: unknown, next: unknown): RiskTier {
  return joinRiskTier(riskTierOf(current), riskTierOf(next));
}

export function riskTierLabel(tier: RiskTier): string {
  if (tier === "high") return "发送/发布类 · 请单独看";
  if (tier === "medium") return "起草等你看";
  return "只读/摘要 · 可批量";
}

export function splitBatchByRisk<T extends { riskLevel?: unknown }>(items: readonly T[]): { batchable: T[]; solo: T[] } {
  const batchable: T[] = [];
  const solo: T[] = [];
  for (const item of items) {
    if (riskTierOf(item.riskLevel) === "high") solo.push(item);
    else batchable.push(item);
  }
  return { batchable, solo };
}
