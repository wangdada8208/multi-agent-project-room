import { normalizeScope } from "./canonical.ts";
import { KNOWN_SCOPES } from "./envelope.ts";
import { normalizeRules, type RulesConfig } from "./rulesEngine.ts";
import { readStateFileNoFollow } from "./secureFile.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";

export interface Policy {
  allow: Record<string, string[]>;
  max_range_days: number;
  /** House Rules + 单成员覆盖；缺省时 rulesEngine 走出厂默认（"*"→ask）。 */
  rules?: RulesConfig;
}

const DAY_MS = 24 * 60 * 60 * 1000;
const MAX_POLICY_BYTES = 64 * 1024;

function parseStrictUtcDate(value: unknown): number | null {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const [year, month, day] = value.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  date.setUTCFullYear(year);
  date.setUTCMonth(month - 1, day);
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return date.getTime();
}

export function defaultPolicy(): Policy {
  return { allow: {}, max_range_days: 14 };
}

export function normalizePolicy(raw: any): Policy {
  const allow: Record<string, string[]> = {};
  const seen = new Set<string>();
  if (raw && typeof raw === "object" && !Array.isArray(raw) && Object.prototype.hasOwnProperty.call(raw, "allow")
    && typeof raw.allow === "object" && raw.allow !== null && !Array.isArray(raw.allow)) {
    for (const [address, scopes] of Object.entries(raw.allow)) {
      const actor = address.toLowerCase();
      if (!/^0x[0-9a-f]{40}$/.test(actor)) continue;
      if (seen.has(actor)) {
        delete allow[actor];
        continue;
      }
      seen.add(actor);
      if (Array.isArray(scopes)) {
        allow[address.toLowerCase()] = scopes
          .filter((s): s is string => typeof s === "string")
          .map((s) => normalizeScope(s));
      }
    }
  }
  const rawDays = raw && typeof raw === "object" && Object.prototype.hasOwnProperty.call(raw, "max_range_days")
    ? raw.max_range_days
    : undefined;
  raw = {
    allow,
    max_range_days: typeof rawDays === "number" ? rawDays : typeof rawDays === "string" && rawDays.trim() !== "" ? rawDays : undefined,
    rules: raw && typeof raw === "object" && Object.prototype.hasOwnProperty.call(raw, "rules") ? raw.rules : undefined,
  };
  const days = Number(raw?.max_range_days);
  // 低于合法下限不能回弹到更宽的默认窗口；高于上限才回到保守默认。
  const max_range_days = !Number.isFinite(days) ? 14 : days < 1 ? 1 : days <= 31 ? Math.max(1, Math.floor(days)) : 14;
  const rules = raw?.rules ? normalizeRules(raw.rules) : undefined;
  return rules ? { allow, max_range_days, rules } : { allow, max_range_days };
}

export async function loadPolicy(file: string): Promise<Policy> {
  if (typeof file !== "string" || !file || file.includes("\0")) throw new Error("invalid_policy_path");
  const text = await readStateFileNoFollow(file, "Policy", MAX_POLICY_BYTES);
  if (text === null) return defaultPolicy();
  return normalizePolicy(JSON.parse(text));
}

/** scope 可服务性与约束合法性——谁批的不管（规则引擎的事），只管「这个请求本身成不成立」。 */
export function checkScopeConstraints(
  policy: Policy,
  request: { scope: string; constraints?: any }
): { ok: true } | { ok: false; reason: "out_of_scope" } {
  const denied = { ok: false as const, reason: "out_of_scope" as const };
  if (typeof request?.scope !== "string") return denied;
  const scope = normalizeScope(request.scope);
  const known = (KNOWN_SCOPES as readonly string[]).includes(scope);
  if (!known) return denied;
  if (scope === "task.run") {
    return { ok: true };
  }
  if (!Number.isSafeInteger(policy.max_range_days) || policy.max_range_days < 1 || policy.max_range_days > 31) return denied;
  if (typeof request.constraints !== "object" || Array.isArray(request.constraints)) return denied;
  if (!request.constraints) return denied;

  if (scope === "email.receipt") {
    if (!Object.prototype.hasOwnProperty.call(request.constraints, "query")) return denied;
    if (
      typeof request.constraints.query !== "string" ||
      request.constraints.query.trim().length === 0 ||
      request.constraints.query.length === 0 ||
      request.constraints.query.length > 200 ||
      hasUnicodeControlText(request.constraints.query)
    ) {
      return denied;
    }
  }

  if (!Object.prototype.hasOwnProperty.call(request.constraints, "date_from")
    || !Object.prototype.hasOwnProperty.call(request.constraints, "date_to")) return denied;
  const from = parseStrictUtcDate(request.constraints.date_from);
  const to = parseStrictUtcDate(request.constraints.date_to);
  if (from === null || to === null || to < from) return denied;
  const days = (to - from) / DAY_MS + 1;
  if (days > policy.max_range_days) return denied;
  return { ok: true };
}
