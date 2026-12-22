/**
 * 同意卡白话视图模型（Wave 133D P0-1/P0-2/P1-2）——纯函数，无新状态、无新端点。
 *
 * 铁律：
 * - 默认卡字段永不含原始 scope 字符串与裸地址；scope 原文只进 `advancedScope`（高级折叠）。
 * - 未知 scope 诚实降级为「以及几件你还没见过的事」，不假装懂。
 * - 风险三档词表与后端 `Approval.risk_level`（low/medium/high）同源映射（路线图 §4.6）；
 *   high 类卡 `allowBulk=false`——控制台本无批量，前端批量守卫在 128B，本波只保证卡面单条语义诚实。
 * - 每个新状态经 consentFlow/consentActions 既有审批原语，禁绕过 consent 直接执行——
 *   本文件只翻译呈现，不触碰 CAS/过期/撤销路径。
 */
import type { ConsentKind, ConsentStatus } from "./consentQueue.ts";

/** consent 记录的最小投影（/api/state 的 redactConsent 结果可直接喂入）。 */
export interface ConsentLikeRecord {
  request_id: string;
  requester: string;
  scope: string;
  kind: ConsentKind | string;
  status: ConsentStatus | string;
  purpose?: string;
  created_at?: string;
  expires_at?: string;
  decided_at?: string;
  source?: "envelope" | "trigger" | string;
  /** 命中规则原文（如 `house:gmail.send=ask`）——默认卡只说「被你设的规则拦下」，原文进高级。 */
  rule_hit?: string;
  /** 风险等级（后端 Approval.risk_level 同源）；缺省时按 scope 派生。 */
  risk_level?: "low" | "medium" | "high" | string;
  account_id?: string;
}

export type ConsentRiskLevel = "low" | "medium" | "high";

export interface ConsentCardView {
  /** 哪位助手在请求（一句白话；触发器来源标注「由你设的自动提醒发起」）。 */
  whoLabel: string;
  /** 想要什么（一句：动词+对象）。 */
  wantsOneLine: string;
  /** 范围白话句（不含 scope 原文）。 */
  scopeLabel: string;
  /** 到期人话（「只用这一次」「5 分钟内」）。 */
  expiresLabel: string;
  /** 已批准未执行时可经既有 revoke 路径收回。 */
  canRevoke: boolean;
  /** 风险三档（与后端 risk_level 同源）。 */
  riskLevel: ConsentRiskLevel;
  /** 风险白话句（只读起草类一句）。 */
  riskLabel: string;
  /** high 类卡默认不渲染「批量允许」任何入口。 */
  allowBulk: boolean;
  /** 对方说明的用途原话（白话区展示；空则「（没写用途）」）。 */
  purposeLabel: string;
  /** 高级区才展开：scope 原文、请求方地址、rule_hit 原文。 */
  advancedScope: string;
  advancedRequester: string;
  advancedRuleHit?: string;
}

interface ScopeTranslation {
  wantsOneLine: string;
  scopeLabel: string;
  riskLevel: ConsentRiskLevel;
  riskLabel: string;
}

/**
 * 封闭映射表：已知 scope → 白话句；未知 scope 一律降级（见 FALLBACK）。
 * 词表与 121C P1-3 三档白话对齐（同一组词，测试锁定）。
 */
const SCOPE_TRANSLATIONS: Record<string, ScopeTranslation> = {
  "calendar.free_busy": {
    wantsOneLine: "想看看你哪段时间有空（只看忙/闲，不看内容）",
    scopeLabel: "只看忙闲，不看日程标题和备注",
    riskLevel: "low",
    riskLabel: "只看不改，风险低",
  },
  "task.run": {
    wantsOneLine: "想领一个房间里交办的任务来做",
    scopeLabel: "只在房间里做你交办的事，不碰你的私人账号",
    riskLevel: "medium",
    riskLabel: "会花时间办事，先看清再点头",
  },
  "gmail.send": {
    wantsOneLine: "想代你发出一封邮件",
    scopeLabel: "只发这一封邮件，内容以请示卡为准",
    riskLevel: "high",
    riskLabel: "会对外发出内容，需要你逐条确认",
  },
  "email.receipt": {
    wantsOneLine: "想把一封邮件的回执递给你看",
    scopeLabel: "只递回执，不动你的邮箱",
    riskLevel: "low",
    riskLabel: "只看不改，风险低",
  },
};

const FALLBACK_TRANSLATION: ScopeTranslation = {
  wantsOneLine: "想做几件你还没见过的事，需要你先看清再决定",
  scopeLabel: "以及几件你还没见过的事，细节在「高级」里",
  riskLevel: "high",
  riskLabel: "会对外发出内容，需要你逐条确认",
};

const RISK_LABELS: Record<ConsentRiskLevel, string> = {
  low: "只看不改，风险低",
  medium: "会花时间办事，先看清再点头",
  high: "会对外发出内容，需要你逐条确认",
};

function normalizeRisk(raw: unknown, fallback: ConsentRiskLevel): ConsentRiskLevel {
  return raw === "low" || raw === "medium" || raw === "high" ? raw : fallback;
}

const PURPOSE_MAX_CHARS = 280;
const BARE_ADDRESS_RE = /0x[0-9a-fA-F]{40}/g;
const CONTROL_CHARS_RE = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/gu;

/**
 * 用途原文只作展示：剥控制字符、隐藏裸地址与 scope 原文、截断到信封用途上限——
 * 默认卡字段不得因请求方自填用途而漏出地址、原始 scope 或终端/日志注入字符。
 */
function sanitizePurpose(rawPurpose: unknown, rawScope: unknown): string {
  if (typeof rawPurpose !== "string") return "";
  let cleaned = rawPurpose.replace(CONTROL_CHARS_RE, " ").replace(BARE_ADDRESS_RE, "（已隐藏地址）");
  const scope = typeof rawScope === "string" ? rawScope.trim() : "";
  if (scope.length >= 4) cleaned = cleaned.split(scope).join("（已隐藏范围）");
  cleaned = redactPurposeExtras(cleaned, scope).replace(/ {2,}/g, " ").trim();
  if (cleaned.length > PURPOSE_MAX_CHARS) cleaned = `${cleaned.slice(0, PURPOSE_MAX_CHARS - 1)}…`;
  cleaned = cleaned.replace(/[\uD800-\uDBFF](?=…$)/u, "");
  cleaned = redactFormatSplitSecrets(rawPurpose, scope, cleaned);
  return cleaned;
}

/** 到期人话化：≤60s「只用这一次」，分钟/小时取整，已过期诚实标注。 */
function humanizeExpiry(expiresAt: string | undefined, now: Date): string {
  if (!expiresAt) return "只用这一次";
  const ms = Date.parse(expiresAt) - now.getTime();
  if (!Number.isFinite(ms)) return "只用这一次";
  if (ms <= 0) return "已经过期了";
  if (ms <= 60_000) return "只用这一次";
  if (ms < 3_600_000) return `${Math.max(1, Math.round(ms / 60_000))} 分钟内有效`;
  return `${Math.max(1, Math.round(ms / 3_600_000))} 小时内有效`;
}

/**
 * 纯函数：consent 记录 → 白话卡视图模型。
 * 默认字段（whoLabel/wantsOneLine/scopeLabel/expiresLabel/riskLabel/purposeLabel）
 * 永不含原始 scope 串与裸地址；原文只进 advanced* 字段（高级折叠区渲染）。
 */
export function consentCardView(record: ConsentLikeRecord, now: Date): ConsentCardView {
  const originalScope = record.scope;
  record = {
    ...record,
    scope: boundedVisibleAdvancedText(record.scope, 128),
    requester: boundedVisibleAdvancedText(record.requester, 128),
    rule_hit: record.rule_hit === undefined ? undefined : boundedVisibleAdvancedText(record.rule_hit, 256),
  };
  const translation = SCOPE_TRANSLATIONS[record.scope] ?? FALLBACK_TRANSLATION;
  const safeTranslation = Object.prototype.hasOwnProperty.call(SCOPE_TRANSLATIONS, record.scope) ? translation : FALLBACK_TRANSLATION;
  const riskLevel = normalizeRisk(record.risk_level, safeTranslation.riskLevel);
  const status = typeof record.status === "string" ? record.status : "pending";
  const isTrigger = record.source === "trigger";
  const purpose = sanitizePurpose(record.purpose, originalScope);
  return {
    whoLabel: isTrigger ? "你设的自动提醒想请你拍板" : "房间里的一位助手想请你拍板",
    wantsOneLine: safeTranslation.wantsOneLine,
    scopeLabel: safeTranslation.scopeLabel,
    expiresLabel: humanizeExpiry(record.expires_at, now),
    canRevoke: status === "approved",
    riskLevel,
    riskLabel: RISK_LABELS[riskLevel],
    allowBulk: riskLevel !== "high",
    purposeLabel: purpose.length > 0 ? purpose : "（没写用途）",
    advancedScope: record.scope,
    advancedRequester: record.requester,
    advancedRuleHit: record.rule_hit,
  };
}

function boundedVisibleAdvancedText(value: unknown, maxChars: number): string {
  if (typeof value !== "string") return "";
  let cleaned = value.replace(CONTROL_CHARS_RE, "�");
  if (cleaned.length > maxChars) {
    cleaned = cleaned.slice(0, maxChars).replace(/[\uD800-\uDBFF]$/u, "");
  }
  return cleaned;
}

// ── P0-2 权限收据数据面（与 121C 同源，路线图 §4.5）────────────────────────

export interface PermissionReceipt {
  will: string[];
  wont: string[];
  stop: string[];
  /** 「永远不会做」栏每条与实现项一一绑定的代码侧事实（测试以常量列表锁定）。 */
  implementationBindings: string[];
}

/**
 * 权限收据三栏常量——唯一来源。文案只写代码可验证项（本机运行、只连已批准房间、
 * 同意可随时收回、暂停全部助手入口）。121C 安装前卡引用同一关键句并双测锁定。
 * 无界承诺黑名单（「永不收集」类）只许出现在「永远不会做」栏且与实现项绑定。
 */
export const PERMISSION_RECEIPT: PermissionReceipt = {
  will: [
    "只在你这台电脑上运行，不把你的内容发到别处中转",
    "只连接你批准过的房间",
    "每次对外动手前都会先问你一句",
  ],
  wont: [
    "永远不会把消息正文交出去——加密在本机完成，服务器收不到正文",
    "永不收集你的账号密码之外的东西；需要凭据时只存在你这台电脑上",
    "不会在你没点头时自己发邮件或办事",
  ],
  stop: [
    "随时收回已批准、还没执行的事",
    "一键暂停全部助手，暂停期间一个都不跑",
  ],
  implementationBindings: [
    "只在你这台电脑上运行，不把你的内容发到别处中转",
    "只连接你批准过的房间",
    "每次对外动手前都会先问你一句",
    "永远不会把消息正文交出去——加密在本机完成，服务器收不到正文",
    "永不收集你的账号密码之外的东西；需要凭据时只存在你这台电脑上",
    "不会在你没点头时自己发邮件或办事",
    "随时收回已批准、还没执行的事",
    "一键暂停全部助手，暂停期间一个都不跑",
  ],
};

/** helper 本地页与控制台共用的收据视图（深拷贝，防调用方原地改坏常量）。 */
export function receiptView(): PermissionReceipt {
  return {
    will: [...PERMISSION_RECEIPT.will],
    wont: [...PERMISSION_RECEIPT.wont],
    stop: [...PERMISSION_RECEIPT.stop],
    implementationBindings: [...PERMISSION_RECEIPT.implementationBindings],
  };
}

/**
 * 凭据掩码：只显示「前 2 + 后 2 + 长度」，原文永不进跟随 DOM。
 * 供控制台「高级」折叠区粘贴框使用——值仅在粘贴瞬间可达，渲染层持有本函数副产物。
 */
export function maskSecretValue(value: string): string {
  if (typeof value !== "string") return "••••••";
  const clean = value.replace(CONTROL_CHARS_RE, "");
  if (value.length <= 8) return "••••••";
  if (clean.length <= 8) return "••••••";
  const head = [...clean].slice(0, 2).join("");
  const tail = [...clean].slice(-2).join("");
  return `${head}••••••${tail}（${value.length} 字符，已掩码）`;
}

function redactPurposeExtras(cleaned: string, scope: string): string {
  // Redact trailing hex characters of >40-hex secrets (e.g. 64-hex private keys) left after BARE_ADDRESS_RE,
  // and redact uppercase/mixed-case scope variants so neither leaks onto the default consent card.
  let out = cleaned.replace(/（已隐藏地址）[0-9a-fA-F]+/g, "（已隐藏地址）");
  if (scope.length >= 4) {
    out = out.replace(new RegExp(scope.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), "（已隐藏范围）");
  }
  return out;
}

function redactFormatSplitSecrets(rawPurpose: string, rawScope: string, current: string): string {
  current = current.replace(/[\uD800-\uDFFF]/gu, "");
  if (!/\p{Cf}/u.test(rawPurpose) && !/\p{Cf}/u.test(rawScope)) return current;
  const collapsedPurpose = rawPurpose.replace(/\p{Cf}/gu, "");
  const collapsedScope = rawScope.replace(/\p{Cf}/gu, "").trim();
  let out = collapsedPurpose.replace(CONTROL_CHARS_RE, " ").replace(BARE_ADDRESS_RE, "（已隐藏地址）");
  if (collapsedScope.length >= 4) out = out.split(collapsedScope).join("（已隐藏范围）");
  out = redactPurposeExtras(out, collapsedScope).replace(/ {2,}/g, " ").trim();
  if (out.length > PURPOSE_MAX_CHARS) out = `${out.slice(0, PURPOSE_MAX_CHARS - 1)}…`;
  return out.replace(/[\uD800-\uDFFF]/gu, "");
}
