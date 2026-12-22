/**
 * 纯领域模块：命令面板快捷分组与搜索排序摘要、房内决策卡风险分级与白话后果、
 * 助手动作卡进度与敏感信息脱敏预览、一键接入步骤进度与错误处理。
 * 零 React / DOM / 浏览器 API 依赖，所有边界规则可被单元测试与 fast-check 属性测试直接验证。
 */

import {
  safeFiniteNonNegativeInt,
  safeParseTimestampMs,
  stripControlAndBidi,
} from "../../domain/onboardingOverlaysAndHooksGuards";

export type CommandPaletteGroupKind = "rooms" | "attention" | "assistants" | "actions";

export interface CommandPaletteGroupSummary {
  id: CommandPaletteGroupKind;
  title: string;
  count: number;
}

export interface PaletteRankableItem {
  id: string;
  label: string;
  hint?: string;
  keywords?: string;
  group: CommandPaletteGroupKind;
  priority?: number;
}

export interface RankedPaletteMatch<T extends PaletteRankableItem> {
  item: T;
  score: number;
}

export const QUICK_PALETTE_GROUP_ORDER: readonly { id: CommandPaletteGroupKind; title: string }[] = [
  { id: "rooms", title: "快速切房" },
  { id: "attention", title: "等你处理" },
  { id: "assistants", title: "助手总览" },
  { id: "actions", title: "常用操作" },
];

export type DecisionRiskLevel = "low" | "medium" | "high";

export interface DecisionRiskInput {
  kind: "human" | "agent";
  encrypted: boolean;
  hasExternalAccess?: boolean;
  batchSize?: number;
}

export interface DecisionConsequenceSummary {
  riskLevel: DecisionRiskLevel;
  riskLabel: string;
  eyebrow: string;
  headline: string;
  approveEffect: string;
  denyEffect: string;
  requiresIndividualReview: boolean;
}

export type DecisionTimelineStatus = "pending" | "syncing" | "approved" | "denied" | "expired";

export interface DecisionTimelineMeta {
  status: DecisionTimelineStatus;
  badgeLabel: string;
  hint: string;
  showActions: boolean;
  tone: "attn" | "info" | "ok" | "danger" | "muted";
}

export type ActionProgressStepState = "done" | "running" | "attention" | "pending";

export interface ActionProgressStep {
  id: string;
  label: string;
  status: ActionProgressStepState;
}

export interface ActionProgressSummary {
  total: number;
  done: number;
  running: number;
  attention: number;
  pending: number;
  percent: number;
  headline: string;
  needsAttention: boolean;
}

export interface SafeCommandPreview {
  summary: string;
  redactedCount: number;
  truncated: boolean;
  hiddenLineCount: number;
  hasSensitiveMaterial: boolean;
}

export type ConnectStepState = "done" | "current" | "upcoming" | "error";

export interface ConnectStepItem {
  id: string;
  stepNumber: number;
  title: string;
  description: string;
  state: ConnectStepState;
}

export interface SetupPassphraseChecklist {
  minLength: number;
  lengthOk: boolean;
  remainingChars: number;
  canSubmit: boolean;
  hint: string;
}

export interface CloudConnectStepInput {
  presetTitle: string;
  hasCommand: boolean;
  hasPendingRequest: boolean;
  seatReady: boolean;
  flowKind: "idle" | "generating" | "ready" | "copied" | "waiting" | "pending" | "approved" | "denied" | "expired";
}

export interface InstinctConnectStepInput {
  roomSelected: boolean;
  hasIssuedToken: boolean;
  hasLastUsed: boolean;
  encrypted: boolean;
}

const JARGON_REPLACEMENTS: readonly (readonly [RegExp, string])[] = [
  [/\bXMTP\b/giu, "加密聊天"],
  [/\bRemote\s+MCP\b/giu, "远程服务"],
  [/\bMCP\b/giu, "本地工具"],
  [/\bWebhook\s+Routine\b/giu, "定时唤醒"],
  [/\bwebhook(?:s)?\b/giu, "自动通知"],
  [/\bBearer\s+token\b/giu, "访问密钥"],
  [/\bquery\s+string\b/giu, "网址参数"],
  [/\bConnected\s+Apps\s*\/\s*Vault\b/giu, "已连接应用"],
  [/\bVault\b/giu, "密钥库"],
  [/\bpayload(?:s)?\b/giu, "内容"],
  [/\bscope(?:s)?\b/giu, "权限范围"],
  [/\bRPC\b/giu, "连接请求"],
  [/\bWebSocket\b/giu, "实时连接"],
  [/\b0x[0-9a-f]{6,}\b/giu, "编号"],
];

const SECRET_RULES: readonly (readonly [RegExp, string])[] = [
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)/gu, "[已隐藏密钥内容]"],
  [/\bghp_[A-Za-z0-9]{20,}\b/gu, "[已隐藏令牌]"],
  [/\bAKIA[0-9A-Z]{16}\b/gu, "[已隐藏密钥]"],
  [/\bsk-[A-Za-z0-9_-]{16,}\b/gu, "[已隐藏密钥]"],
  [/\b(Bearer\s+)[A-Za-z0-9._~+/=-]{12,}/giu, "$1[已隐藏密钥]"],
  [/([?&](?:token|key|invite|secret|access_token)=)[^&#\s"'`]+/giu, "$1[已隐藏]"],
  [/\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b/gu, "$1***@$2"],
  [/\b1[3-9]\d{9}\b/gu, "1**********"],
];

const SECRET_DETECTION_PATTERNS: readonly RegExp[] = [
  /-----BEGIN [A-Z ]*PRIVATE KEY-----/u,
  /\bghp_[A-Za-z0-9]{20,}\b/u,
  /\bAKIA[0-9A-Z]{16}\b/u,
  /\bsk-[A-Za-z0-9_-]{16,}\b/u,
  /\bBearer\s+[A-Za-z0-9._~+/=-]{12,}/iu,
  /[?&](?:token|key|invite|secret|access_token)=[^&#\s"'`]+/iu,
];

/** 把工程术语替换为普通人一眼能懂的中文白话，并收起多余空白。 */
export function sanitizeDisplayCopy(text: string): string {
  let result = text;
  for (const [pattern, replacement] of JARGON_REPLACEMENTS) {
    result = result.replace(pattern, replacement);
  }
  return result.replace(/\s{2,}/gu, " ").trim();
}

/** 统一搜索词格式：全角转半角、转小写、去空白。 */
export function normalizeQuickQuery(raw: string): string {
  return raw.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

function scoreSingleField(field: string, normalizedQuery: string): number | null {
  const haystack = normalizeQuickQuery(field);
  if (!normalizedQuery) return 0;
  if (haystack === normalizedQuery) return -1;
  const idx = haystack.indexOf(normalizedQuery);
  if (idx === 0) return 0;
  if (idx > 0) return 1;
  let cursor = 0;
  for (const ch of Array.from(normalizedQuery)) {
    cursor = haystack.indexOf(ch, cursor);
    if (cursor < 0) return null;
    cursor += ch.length;
  }
  return 4;
}

/** 对命令面板候选条目做确定性模糊评分与稳定排序（不修改输入数组）。 */
export function rankPaletteSearchMatches<T extends PaletteRankableItem>(
  items: readonly T[],
  rawQuery: string,
): RankedPaletteMatch<T>[] {
  const query = normalizeQuickQuery(rawQuery);
  const groupRank = (group: CommandPaletteGroupKind) =>
    QUICK_PALETTE_GROUP_ORDER.findIndex((entry) => entry.id === group);

  const ranked: RankedPaletteMatch<T>[] = [];
  for (const item of items) {
    if (!query) {
      ranked.push({ item, score: 0 });
      continue;
    }
    const fields = [item.label, item.hint ?? "", ...(item.keywords ?? "").split(/\s+/u)].filter(Boolean);
    const scores = fields
      .map((field) => scoreSingleField(field, query))
      .filter((value): value is number => value !== null);
    if (scores.length > 0) {
      ranked.push({ item, score: Math.min(...scores) });
    }
  }

  return ranked.sort((left, right) =>
    left.score - right.score
    || groupRank(left.item.group) - groupRank(right.item.group)
    || (left.item.priority ?? 0) - (right.item.priority ?? 0)
    || left.item.label.localeCompare(right.item.label, "zh-CN")
    || left.item.id.localeCompare(right.item.id),
  );
}

/** 统计当前命令面板各分组数量，跳过空分组并保持固定顺序。 */
export function paletteEntryCategorySummary(
  items: readonly { group: CommandPaletteGroupKind }[],
): { groups: CommandPaletteGroupSummary[]; total: number; attentionCount: number } {
  const counts = new Map<CommandPaletteGroupKind, number>();
  for (const item of items) {
    counts.set(item.group, (counts.get(item.group) ?? 0) + 1);
  }
  const groups = QUICK_PALETTE_GROUP_ORDER
    .map((meta) => ({ id: meta.id, title: meta.title, count: counts.get(meta.id) ?? 0 }))
    .filter((entry) => entry.count > 0);
  return {
    groups,
    total: items.length,
    attentionCount: counts.get("attention") ?? 0,
  };
}

/** 生成面向普通用户的快捷键提示文案（统一 macOS 与通用桌面符号）。 */
export function formatPaletteShortcutHint(shortcut: string, isMac = true): string {
  const cleaned = shortcut.trim();
  if (!cleaned) return "";
  return cleaned
    .replace(/\bMod\+/giu, isMac ? "⌘" : "Ctrl+")
    .replace(/\bCmd\+/giu, isMac ? "⌘" : "Ctrl+")
    .replace(/\bEnter\b/giu, "回车")
    .replace(/\bEscape\b/giu, "Esc");
}

/** 生成批量勾选状态摘要，保证数量永不为负且不超过可见总数。 */
export function summarizePaletteSelection(selectedCount: number, totalVisible: number): string {
  const total = Math.max(0, Math.floor(Number.isFinite(totalVisible) ? totalVisible : 0));
  const raw = Math.max(0, Math.floor(Number.isFinite(selectedCount) ? selectedCount : 0));
  const selected = Math.min(raw, total);
  if (selected === 0) return "尚未选中事项";
  return `已选 ${selected} / ${total} 项`;
}

export function formatLatestConnectionSafe(lastUsedAt: unknown, clientName?: unknown): string {
  const parsed = safeParseTimestampMs(lastUsedAt);
  if (parsed === null) return "尚未连接";
  const safeClient = stripControlAndBidi(clientName);
  return formatLatestConnectionLabel(new Date(parsed).toISOString(), safeClient);
}

export function clampPaletteSelectionCount(count: unknown, totalVisible: unknown): number {
  const total = safeFiniteNonNegativeInt(totalVisible, 0);
  return Math.min(safeFiniteNonNegativeInt(count, 0), total);
}

/** 对房内申请进行风险分级：涉及外部权限、多条批量或助手进入加密房间时提升提醒等级。 */
export function classifyDecisionRisk(input: DecisionRiskInput): DecisionRiskLevel {
  const batchSize = Math.max(1, Math.floor(Number.isFinite(input.batchSize) ? input.batchSize ?? 1 : 1));
  if (input.hasExternalAccess || (input.kind === "agent" && input.encrypted)) {
    return "high";
  }
  if (batchSize > 1 || input.kind === "agent" || input.encrypted) {
    return "medium";
  }
  return "low";
}

/** 生成房内决策卡的白话风险与后果说明（同意后会发生什么 / 拒绝后会发生什么）。 */
export function buildDecisionConsequenceSummary({
  applicantName,
  kind,
  encrypted,
  canDecide,
  hasExternalAccess = false,
  batchSize = 1,
}: {
  applicantName: string;
  kind: "human" | "agent";
  encrypted: boolean;
  canDecide: boolean;
  hasExternalAccess?: boolean;
  batchSize?: number;
}): DecisionConsequenceSummary {
  const safeName = sanitizeDisplayCopy(applicantName) || (kind === "agent" ? "这位助手" : "新成员");
  const riskLevel = classifyDecisionRisk({ kind, encrypted, hasExternalAccess, batchSize });
  const riskLabel =
    riskLevel === "high"
      ? "请单独确认"
      : riskLevel === "medium"
        ? "需要你过目"
        : "常规申请";
  const eyebrow = canDecide ? "等你拍板" : "等待房主处理";
  const headline = kind === "agent"
    ? `${safeName} 想使用助手席位`
    : `${safeName} 想加入房间`;
  const approveEffect = kind === "agent"
    ? encrypted
      ? `同意后会占用 1 个助手席位；加密聊天须等你这台设备确认后才可见。`
      : `同意后会占用 1 个助手席位，只能访问当前房间。`
    : encrypted
      ? `同意后对方可进房；加密聊天须等你这边确认后才可见。`
      : `同意后对方可立即进房一起协作。`;
  const denyEffect = "拒绝后对方不会进入房间，可随时重新邀请。";

  return {
    riskLevel,
    riskLabel,
    eyebrow,
    headline,
    approveEffect,
    denyEffect,
    requiresIndividualReview: riskLevel === "high",
  };
}

/** 返回决策卡主次按钮的清晰无障碍标签。 */
export function formatDecisionActionButtonLabels({
  applicantName,
  kind,
}: {
  applicantName: string;
  kind: "human" | "agent";
}): { approveLabel: string; denyLabel: string; approveAriaLabel: string; denyAriaLabel: string } {
  const safeName = sanitizeDisplayCopy(applicantName) || (kind === "agent" ? "助手" : "新成员");
  return {
    approveLabel: "同意",
    denyLabel: "拒绝",
    approveAriaLabel: `同意${safeName}加入`,
    denyAriaLabel: `拒绝${safeName}加入`,
  };
}

/** 映射决策卡时间线各状态的徽标、色调与操作可用性。 */
export function summarizeDecisionTimelineStep(status: DecisionTimelineStatus): DecisionTimelineMeta {
  switch (status) {
    case "pending":
      return {
        status,
        badgeLabel: "等你拍板",
        hint: "同意或拒绝后才会生效",
        showActions: true,
        tone: "attn",
      };
    case "syncing":
      return {
        status,
        badgeLabel: "正在同步",
        hint: "正在把对方安全加入房间",
        showActions: false,
        tone: "info",
      };
    case "approved":
      return {
        status,
        badgeLabel: "已同意",
        hint: "已保留处理记录",
        showActions: false,
        tone: "ok",
      };
    case "denied":
      return {
        status,
        badgeLabel: "已拒绝",
        hint: "未进入房间",
        showActions: false,
        tone: "danger",
      };
    case "expired":
      return {
        status,
        badgeLabel: "已过期",
        hint: "如需继续请重新发送邀请",
        showActions: false,
        tone: "muted",
      };
  }
}

/** 计算助手动作卡的步骤进度百分比与白话摘要。 */
export function summarizeActionCardProgress(steps: readonly ActionProgressStep[]): ActionProgressSummary {
  const total = steps.length;
  let done = 0;
  let running = 0;
  let attention = 0;
  let pending = 0;
  for (const step of steps) {
    if (step.status === "done") done += 1;
    else if (step.status === "running") running += 1;
    else if (step.status === "attention") attention += 1;
    else pending += 1;
  }
  const percent = total === 0 ? 0 : Math.min(100, Math.max(0, Math.round((done / total) * 100)));
  let headline: string;
  if (total === 0) headline = "暂无执行步骤";
  else if (attention > 0) headline = `${attention} 项需要你留意`;
  else if (done === total) headline = `全部完成 · ${done}/${total} 步`;
  else if (running > 0) headline = `进行中 · 已完成 ${done}/${total} 步`;
  else headline = `待开始 · 共 ${total} 步`;

  return {
    total,
    done,
    running,
    attention,
    pending,
    percent,
    headline,
    needsAttention: attention > 0,
  };
}

/** 判断文本中是否含有敏感凭据特征（不返回原文，仅做布尔判定）。 */
export function containsSecretPattern(text: string): boolean {
  return SECRET_DETECTION_PATTERNS.some((pattern) => pattern.test(text));
}

/** 对单行日志或命令预览做敏感信息脱敏。 */
export function redactSensitivePreviewLine(line: string): { text: string; redactedCount: number } {
  let text = line;
  let redactedCount = 0;
  for (const [pattern, replacement] of SECRET_RULES) {
    text = text.replace(pattern, (...args) => {
      redactedCount += 1;
      return replacement.replace("$1", typeof args[1] === "string" ? args[1] : "");
    });
  }
  return { text, redactedCount };
}

/**
 * 为命令复制块生成折叠态安全摘要：
 * - 隐藏安装脚本长链与敏感参数/密钥
 * - 复制按钮依然复制完整原始指令（调用方自行持有原文）
 */
export function buildSafeCommandPreview(command: string, maxLines = 4): SafeCommandPreview {
  const safeMaxLines = Math.max(1, Math.floor(Number.isFinite(maxLines) ? maxLines : 4));
  const trimmed = command.trim();
  if (!trimmed) {
    return {
      summary: "",
      redactedCount: 0,
      truncated: false,
      hiddenLineCount: 0,
      hasSensitiveMaterial: false,
    };
  }

  const hasSensitiveMaterial = containsSecretPattern(trimmed);
  let baseText = trimmed;
  const bridgeParts = trimmed.split(" && node ");
  if (bridgeParts.length > 1) {
    const tail = bridgeParts.at(-1) ?? "";
    baseText = "# 下载并安装连接程序\n运行桥接指令：" + tail;
  }

  const redacted = redactSensitivePreviewLine(baseText);
  const lines = redacted.text.split(/\r?\n/u);
  const truncated = lines.length > safeMaxLines;
  const visibleLines = truncated ? lines.slice(0, safeMaxLines) : lines;
  return {
    summary: visibleLines.join("\n"),
    redactedCount: redacted.redactedCount,
    truncated,
    hiddenLineCount: truncated ? lines.length - safeMaxLines : 0,
    hasSensitiveMaterial: hasSensitiveMaterial || redacted.redactedCount > 0,
  };
}

/** 计算云端助手接入面板的三步进度，保证状态互斥且顺序单调。 */
export function deriveCloudConnectSteps(input: CloudConnectStepInput): ConnectStepItem[] {
  const safeTitle = sanitizeDisplayCopy(input.presetTitle) || "助手";
  const step1State: ConnectStepState = input.hasCommand ? "done" : "current";
  const step2State: ConnectStepState = !input.hasCommand
    ? "upcoming"
    : input.seatReady || input.hasPendingRequest || input.flowKind === "pending" || input.flowKind === "approved"
      ? "done"
      : input.flowKind === "expired"
        ? "error"
        : "current";
  const step3State: ConnectStepState = input.seatReady || input.flowKind === "approved"
    ? "done"
    : input.flowKind === "denied" || input.flowKind === "expired"
      ? "error"
      : input.hasPendingRequest || input.flowKind === "pending"
        ? "current"
        : "upcoming";

  return [
    {
      id: "invite",
      stepNumber: 1,
      title: "生成一次性邀请",
      description: input.hasCommand ? "已生成，72 小时内仅限 1 次" : "设置是否需要你批准入房",
      state: step1State,
    },
    {
      id: "copy",
      stepNumber: 2,
      title: `把指令发给 ${safeTitle}`,
      description: input.hasCommand ? "复制后发送给对方即可自动连线" : "先完成上一步生成指令",
      state: step2State,
    },
    {
      id: "approve",
      stepNumber: 3,
      title: "确认并安全入房",
      description: input.seatReady
        ? `${safeTitle} 已入驻当前房间`
        : input.hasPendingRequest || input.flowKind === "pending"
          ? "对方已发起申请，等你点头"
          : input.flowKind === "denied"
            ? "已拒绝入房申请"
            : input.flowKind === "expired"
              ? "邀请已过期，请重新生成"
              : "连接成功后会自动显示在这里",
      state: step3State,
    },
  ];
}

/** 校验房间口令设置状态并给出温和白话提示。 */
export function deriveSetupPassphraseChecklist({
  password,
  isNewPassphrase,
  minLength = 10,
}: {
  password: string;
  isNewPassphrase: boolean;
  minLength?: number;
}): SetupPassphraseChecklist {
  const effectiveMin = isNewPassphrase ? Math.max(1, Math.floor(minLength)) : 1;
  const currentLength = password.length;
  const lengthOk = currentLength >= effectiveMin;
  const remainingChars = Math.max(0, effectiveMin - currentLength);
  let hint: string;
  if (!isNewPassphrase) {
    hint = currentLength > 0 ? "已输入口令，点击解锁即可进入" : "请输入这台设备之前设过的房间口令";
  } else if (currentLength === 0) {
    hint = `请设置至少 ${effectiveMin} 个字符的口令，只保存在这台设备`;
  } else if (remainingChars > 0) {
    hint = `还差 ${remainingChars} 个字符就够 ${effectiveMin} 位了`;
  } else {
    hint = "长度已达标，请记在安全的地方";
  }

  return {
    minLength: effectiveMin,
    lengthOk,
    remainingChars,
    canSubmit: lengthOk,
    hint,
  };
}

/** 计算 Instinct 专属远程连接卡片的三步状态。 */
export function deriveInstinctConnectSteps(input: InstinctConnectStepInput): ConnectStepItem[] {
  const step1State: ConnectStepState = input.hasIssuedToken ? "done" : input.roomSelected ? "current" : "upcoming";
  const step2State: ConnectStepState = input.hasIssuedToken ? "current" : "upcoming";
  const step3State: ConnectStepState = input.hasLastUsed
    ? "done"
    : input.hasIssuedToken
      ? "current"
      : "upcoming";

  return [
    {
      id: "issue",
      stepNumber: 1,
      title: "选择房间并生成接入密钥",
      description: input.roomSelected ? "密钥只绑定当前所选房间" : "请先在页面顶部选择一个房间",
      state: step1State,
    },
    {
      id: "open-app",
      stepNumber: 2,
      title: "打开 Instinct 的已连接应用",
      description: "新增一个远程服务连接，把 Parlor 添加进去",
      state: step2State,
    },
    {
      id: "paste-verify",
      stepNumber: 3,
      title: "分开粘贴网址与密钥并确认状态",
      description: input.encrypted
        ? "两项分字段填写；加密房间正文请改用本机助手"
        : "两项分字段填写，不要拼进网址参数里",
      state: step3State,
    },
  ];
}

/** 将常见连接/授权报错转换为普通人能看懂的处理建议。 */
export function formatPlainConnectError(rawReason: string | null | undefined): string {
  const reason = (rawReason ?? "").trim();
  const lowered = reason.toLowerCase();
  if (!reason || lowered.includes("authorization denied") || lowered.includes("access_denied") || lowered.includes("cancelled")) {
    return "没有完成授权，你可以随时重新发起。";
  }
  if (lowered.includes("popup") || lowered.includes("blocked")) {
    return "浏览器拦住了授权窗口，请允许弹窗后再试一次。";
  }
  if (lowered.includes("timeout") || lowered.includes("timed out")) {
    return "等待超时了，请检查网络或对方程序是否还在运行。";
  }
  if (lowered.includes("network") || lowered.includes("failed to fetch") || lowered.includes("offline")) {
    return "网络暂时连不上，请稍后重试。";
  }
  if (lowered.includes("401") || lowered.includes("403") || lowered.includes("unauthorized") || lowered.includes("forbidden")) {
    return "当前没有操作权限，请确认你是房间负责人或重新生成邀请。";
  }
  if (lowered.includes("500") || lowered.includes("502") || lowered.includes("503")) {
    return "服务暂时忙碌，请等几秒后再试一次。";
  }
  const cleaned = sanitizeDisplayCopy(reason);
  return cleaned || "连接没有成功，请稍后再试。";
}

/** 安全格式化最近连接时间，遇到非法时间字符串绝不抛出异常或显示 Invalid Date。 */
export function formatLatestConnectionLabel(
  lastUsedAt: string | null | undefined,
  clientName?: string | null,
): string {
  if (!lastUsedAt || !lastUsedAt.trim()) return "尚未连接";
  const parsed = safeParseTimestampMs(lastUsedAt) ?? NaN;
  if (!Number.isFinite(parsed)) return "尚未连接";
  const when = new Date(parsed).toLocaleString("zh-CN", { hour12: false });
  const safeClient = clientName ? sanitizeDisplayCopy(stripControlAndBidi(clientName)) : "";
  return safeClient ? `最近连接：${when} · ${safeClient}` : `最近连接：${when}`;
}
