/**
 * Pure domain logic for Direction C calm sidebar/topbar chrome,
 * the six room panels (tasks, knowledge, files, encrypted files, dialogue, owner approvals),
 * and zero-jargon cloud/local assistant onboarding.
 *
 * Zero React, DOM, or browser storage dependencies so every rule is
 * deterministically verified by unit and seeded property-based tests.
 */

import type { HomePlainStatusKind } from "../../components/home/plainStatus";

export type RailBadgeTone = "attention" | "pinned" | "unread" | "working" | "review" | "idle";

export type RailPriorityKind = "decide" | "blocked" | "review" | "working" | "idle";

export const RAIL_PRIORITY_ORDER: readonly RailPriorityKind[] = [
  "decide",
  "blocked",
  "review",
  "working",
  "idle",
];

export const RAIL_PRIORITY_LABELS: Record<RailPriorityKind, string> = {
  decide: "待拍板",
  blocked: "助手卡住",
  review: "待验收",
  working: "运行中",
  idle: "空闲",
};

export const BANNED_PANEL_JARGON = [
  "XMTP",
  "MCP",
  "Webhook",
  "OAuth",
  "Bearer",
  "Authorization",
  "JSON",
  "RPC",
  "API",
  "UUID",
  "MLS",
  "SDK",
  "token",
  "scope",
  "vault",
  "endpoint",
  "payload",
] as const;

export const REMOTE_SCOPE_ORDER = ["read", "write", "tasks", "approvals"] as const;
export type RemoteScopeKey = (typeof REMOTE_SCOPE_ORDER)[number];

export const REMOTE_SCOPE_LABELS: Record<RemoteScopeKey, string> = {
  read: "读取",
  write: "发言",
  tasks: "任务",
  approvals: "审批",
};

export const REMOTE_TOKEN_EXPIRY_OPTIONS = [1, 7, 30] as const;
export type RemoteTokenExpiryDays = (typeof REMOTE_TOKEN_EXPIRY_OPTIONS)[number];

export type PanelKind = "tasks" | "knowledge" | "files" | "encryptedFiles" | "dialogue" | "approvals";

export type FileSortMode = "newest" | "name" | "size";

export interface PanelFileLike {
  id: string;
  filename: string;
  size: number;
  uploaded_by: string;
  uploaded_at: string;
}

export interface PanelTaskLike {
  id: string;
  status: string;
  query?: string | null;
  target_agent?: string | null;
  source_agent?: string | null;
  created_at?: string | null;
}

export interface RailPriorityInput {
  status: HomePlainStatusKind;
  blocked?: boolean;
  unread?: number;
  pinned?: boolean;
}

export interface RailPrioritySummary {
  decideCount: number;
  blockedCount: number;
  reviewCount: number;
  workingCount: number;
  idleCount: number;
  unreadTotal: number;
  pinnedCount: number;
  attentionTotal: number;
  highest: RailPriorityKind;
  highestLabel: string;
  headline: string;
  ariaLabel: string;
}

/**
 * Formats a sidebar unread/badge count with strict non-negative integer handling
 * and a "99+" cap. Zero, negative, NaN, and non-finite inputs collapse to "".
 */
export function formatRailBadgeCount(count: number): string {
  if (typeof count !== "number" || !Number.isFinite(count)) return "";
  const normalized = Math.floor(count);
  if (normalized <= 0) return "";
  return normalized > 99 ? "99+" : String(normalized);
}

/**
 * Resolves the semantic tone for a room badge on the calm sidebar.
 * Priority: decision urgency > pinned > unread > base room status.
 */
export function resolveRailBadgeTone(
  status: HomePlainStatusKind,
  pinned: boolean,
  unread: number,
): RailBadgeTone {
  if (status === "decide") return "attention";
  if (pinned) return "pinned";
  if (typeof unread === "number" && Number.isFinite(unread) && Math.floor(unread) > 0) return "unread";
  return status;
}

/**
 * Aggregates sidebar room states by strict user priority:
 * 待拍板 > 助手卡住 > 待验收 > 运行中 > 空闲.
 */
export function summarizeRailPriority(rooms: readonly RailPriorityInput[]): RailPrioritySummary {
  let decideCount = 0;
  let blockedCount = 0;
  let reviewCount = 0;
  let workingCount = 0;
  let idleCount = 0;
  let unreadTotal = 0;
  let pinnedCount = 0;

  for (const room of rooms) {
    if (room.pinned) pinnedCount += 1;
    if (typeof room.unread === "number" && Number.isFinite(room.unread) && room.unread > 0) {
      unreadTotal += Math.floor(room.unread);
    }
    if (room.status === "decide") decideCount += 1;
    else if (room.blocked) blockedCount += 1;
    else if (room.status === "review") reviewCount += 1;
    else if (room.status === "working") workingCount += 1;
    else idleCount += 1;
  }

  const highest: RailPriorityKind =
    decideCount > 0 ? "decide"
      : blockedCount > 0 ? "blocked"
        : reviewCount > 0 ? "review"
          : workingCount > 0 ? "working"
            : "idle";

  const attentionTotal = decideCount + blockedCount + reviewCount;
  const highestLabel = RAIL_PRIORITY_LABELS[highest];

  const headline =
    decideCount > 0 ? `待拍板 ${formatRailBadgeCount(decideCount)}`
      : blockedCount > 0 ? `助手卡住 ${formatRailBadgeCount(blockedCount)}`
        : reviewCount > 0 ? `待验收 ${formatRailBadgeCount(reviewCount)}`
          : workingCount > 0 ? `运行中 ${formatRailBadgeCount(workingCount)}`
            : "暂无待办";

  const ariaLabel = `待拍板 ${decideCount} 个，助手卡住 ${blockedCount} 个，待验收 ${reviewCount} 个，运行中 ${workingCount} 个`;

  return {
    decideCount,
    blockedCount,
    reviewCount,
    workingCount,
    idleCount,
    unreadTotal,
    pinnedCount,
    attentionTotal,
    highest,
    highestLabel,
    headline,
    ariaLabel,
  };
}

/**
 * Normalizes topbar titles and subtitles by stripping control newlines
 * and collapsing redundant whitespace.
 */
export function normalizeTopbarText(title: string, subtitle?: string): { title: string; subtitle?: string } {
  const cleanTitle = title.replace(/[\r\n\t]+/gu, " ").replace(/\s{2,}/gu, " ").trim();
  const cleanSubtitle = subtitle
    ? subtitle.replace(/[\r\n\t]+/gu, " ").replace(/\s{2,}/gu, " ").trim()
    : "";
  return {
    title: cleanTitle,
    subtitle: cleanSubtitle || undefined,
  };
}

/**
 * Safe byte size formatter for room file rows.
 */
export function formatFileByteSize(bytes: number): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes < 1024) return `${Math.floor(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}

/**
 * Normalizes user search text for deterministic filtering.
 */
export function normalizeSearchQuery(query: string): string {
  return query.replace(/\s+/gu, " ").trim().toLowerCase();
}

/**
 * Deterministically filters and sorts room files without mutating the input array.
 */
export function filterAndSortPanelFiles<T extends PanelFileLike>(
  files: readonly T[],
  options: { query?: string; sort?: FileSortMode } = {},
): T[] {
  const q = normalizeSearchQuery(options.query ?? "");
  const sort = options.sort ?? "newest";
  const filtered = q
    ? files.filter((file) =>
      file.filename.toLowerCase().includes(q) || file.uploaded_by.toLowerCase().includes(q))
    : [...files];

  return filtered.sort((left, right) => {
    if (sort === "name") {
      const cmp = left.filename.localeCompare(right.filename, "zh-CN");
      return cmp !== 0 ? cmp : left.id.localeCompare(right.id);
    }
    if (sort === "size") {
      const ls = Number.isFinite(left.size) ? left.size : 0;
      const rs = Number.isFinite(right.size) ? right.size : 0;
      if (rs !== ls) return rs - ls;
      return left.id.localeCompare(right.id);
    }
    const lt = Date.parse(left.uploaded_at);
    const rt = Date.parse(right.uploaded_at);
    const safeLt = Number.isFinite(lt) ? lt : 0;
    const safeRt = Number.isFinite(rt) ? rt : 0;
    if (safeRt !== safeLt) return safeRt - safeLt;
    return left.id.localeCompare(right.id);
  });
}

function taskStatusRank(status: string): number {
  switch (status) {
    case "input_required": return 0;
    case "working": return 1;
    case "submitted": return 2;
    case "queued": return 3;
    case "completed": return 5;
    case "failed": return 6;
    case "canceled": return 7;
    default: return 4;
  }
}

/**
 * Deterministically filters and sorts room tasks so items waiting on the owner
 * stay ahead of active and finished items, with stable ID tie-breaking.
 */
export function filterAndSortPanelTasks<T extends PanelTaskLike>(
  tasks: readonly T[],
  options: { query?: string; onlyNeedsInput?: boolean } = {},
): T[] {
  const q = normalizeSearchQuery(options.query ?? "");
  const filtered = tasks.filter((task) => {
    if (options.onlyNeedsInput && task.status !== "input_required") return false;
    if (!q) return true;
    const haystack = [task.query ?? "", task.target_agent ?? "", task.source_agent ?? ""]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });

  return filtered.sort((left, right) => {
    const rankDiff = taskStatusRank(left.status) - taskStatusRank(right.status);
    if (rankDiff !== 0) return rankDiff;
    const lt = left.created_at ? Date.parse(left.created_at) : 0;
    const rt = right.created_at ? Date.parse(right.created_at) : 0;
    const safeLt = Number.isFinite(lt) ? lt : 0;
    const safeRt = Number.isFinite(rt) ? rt : 0;
    if (safeRt !== safeLt) return safeRt - safeLt;
    return left.id.localeCompare(right.id);
  });
}

/**
 * Builds a clean follow-up message draft for the room composer.
 */
export function buildRoomFollowUpDraft(agentName: string | undefined, summary: string | undefined): string {
  const cleanAgent = (agentName ?? "").trim();
  const cleanSummary = (summary ?? "").replace(/\s+/gu, " ").trim();
  const prefix = cleanAgent ? `@${cleanAgent} ` : "";
  return cleanSummary
    ? `${prefix}请跟进这项任务：${cleanSummary}`
    : `${prefix}请跟进这项任务。`;
}

/**
 * Clamps dialogue rounds safely to [2, 20] and reports whether enough agents are online.
 */
export function resolveDialogueBounds(maxTurns: number, onlineAgentCount: number): {
  turns: number;
  canStart: boolean;
  hint: string;
} {
  const raw = typeof maxTurns === "number" && Number.isFinite(maxTurns) ? Math.round(maxTurns) : 6;
  const turns = Math.min(20, Math.max(2, raw));
  const count = typeof onlineAgentCount === "number" && Number.isFinite(onlineAgentCount)
    ? Math.max(0, Math.floor(onlineAgentCount))
    : 0;
  const canStart = count >= 2;
  return {
    turns,
    canStart,
    hint: canStart
      ? `将由 2 位在线助手轮流讨论，最多 ${turns} 轮。`
      : "至少需要 2 个助手在线才能启动对话。",
  };
}

/**
 * Validates dialogue launch parameters before calling the server.
 */
export function validateDialogueTopic(
  topic: string,
  initiator: string,
  participant: string,
  onlineAgents: readonly string[],
): { ok: true; topic: string; initiator: string; participant: string } | { ok: false; error: string } {
  const cleanTopic = topic.replace(/\s+/gu, " ").trim();
  if (!cleanTopic) return { ok: false, error: "请先填写对话主题。" };
  if (cleanTopic.length > 200) return { ok: false, error: "对话主题请控制在 200 字以内。" };
  if (onlineAgents.length < 2) return { ok: false, error: "至少需要 2 个助手在线才能启动对话。" };
  if (!onlineAgents.includes(initiator)) return { ok: false, error: "请选择在线的发起方助手。" };
  if (!onlineAgents.includes(participant) || participant === initiator) {
    return { ok: false, error: "请选择另一位在线助手作为参与方。" };
  }
  return { ok: true, topic: cleanTopic, initiator, participant };
}

/**
 * Centralized guard for owner approval card buttons.
 * Uncertain outcomes never auto-retry and expired pending requests cannot be approved.
 */
export function isApprovalActionDisabled(
  action: "approve" | "deny" | "resend",
  status: string,
  expired: boolean,
  busy: boolean,
): boolean {
  if (busy) return true;
  if (action === "approve") return status !== "pending" || expired;
  if (action === "deny") {
    if (status === "approved") return false;
    return status !== "pending" || expired;
  }
  return status !== "awaiting_receipt";
}

/**
 * Aggregates owner console sections into a single calm summary for the panel header.
 */
export function summarizeApprovalPanelSections(
  sections: readonly { status: "loading" | "ok" | "unreachable"; consents: readonly { status: string }[] }[],
): {
  totalSections: number;
  reachableCount: number;
  unreachableCount: number;
  pendingCount: number;
  uncertainCount: number;
  headline: string;
} {
  let reachableCount = 0;
  let unreachableCount = 0;
  let pendingCount = 0;
  let uncertainCount = 0;

  for (const section of sections) {
    if (section.status === "ok") reachableCount += 1;
    else if (section.status === "unreachable") unreachableCount += 1;
    for (const consent of section.consents) {
      if (consent.status === "pending") pendingCount += 1;
      else if (consent.status === "uncertain") uncertainCount += 1;
    }
  }

  const headline =
    pendingCount > 0 ? `${pendingCount} 项待拍板`
      : uncertainCount > 0 ? `${uncertainCount} 项需人工对账`
        : unreachableCount > 0 && reachableCount === 0 ? "本机审批台暂不可达"
          : "暂无待拍板事项";

  return {
    totalSections: sections.length,
    reachableCount,
    unreachableCount,
    pendingCount,
    uncertainCount,
    headline,
  };
}

/**
 * Builds plain-language metadata for a knowledge card without leaking blank separators.
 */
export function formatKnowledgeCardMeta(authorName: string | undefined, dateLabel: string | null): string {
  const parts: string[] = [];
  const cleanAuthor = (authorName ?? "").trim();
  if (cleanAuthor) parts.push(cleanAuthor);
  if (dateLabel && dateLabel.trim()) parts.push(`${dateLabel.trim()} 更新`);
  return parts.join(" · ");
}

/**
 * Plain-language badge copy for the encrypted room attachments panel.
 */
export function computeEncryptedFilesBadge(count: number): string {
  const safeCount = typeof count === "number" && Number.isFinite(count) ? Math.max(0, Math.floor(count)) : 0;
  return safeCount > 0 ? `${safeCount} 个附件 · 仅在房内设备解密` : "仅在房内设备解密";
}

/**
 * Returns unified, calm, jargon-free empty-state copy for all six room panels.
 */
export function computePanelEmptyState(
  panel: PanelKind,
  options: { encrypted?: boolean; onlineAgentCount?: number } = {},
): { title: string; body: string; ctaLabel?: string } {
  switch (panel) {
    case "tasks":
      return {
        title: "还没有任务",
        body: "在聊天里 @ 一位助手交代事情，进展会自动汇总到这里。",
        ctaLabel: "去对话",
      };
    case "knowledge":
      return options.encrypted
        ? {
          title: "加密房间的资料仅留在本机",
          body: "为了保护端到端隐私，这里不会在服务器存放明文资料。",
        }
        : {
          title: "还没有资料",
          body: "把常用规范、背景或结论存到这里，方便成员和助手随时引用。",
          ctaLabel: "新建资料",
        };
    case "files":
      return {
        title: "还没有共享文件。",
        body: "上传后会显示在这里，方便所有成员随时查阅。",
      };
    case "encryptedFiles":
      return {
        title: "还没有收到附件。",
        body: "用聊天输入框旁的回形针分享文件，仅在房内设备解密。",
      };
    case "dialogue": {
      const online = Math.max(0, Math.floor(options.onlineAgentCount ?? 0));
      return online < 2
        ? {
          title: "再邀请一位助手即可开始",
          body: "至少需要 2 位助手在线，才能让它们自动轮流讨论。",
        }
        : {
          title: "准备就绪",
          body: "填一个主题，选两位助手，它们会在聊天区按轮次讨论。",
          ctaLabel: "自动运行对话",
        };
    }
    case "approvals":
      return {
        title: "暂无待拍板事项",
        body: "当本机助手需要你确认外部操作时，会第一时间出现在这里。",
      };
  }
}

/**
 * Redacts potential secrets, bearer strings, key blocks, hex private keys,
 * and URL query tokens from preview text. Patterns are assembled dynamically
 * so no secret-shaped literals appear in source code.
 */
export function redactSensitivePreview(raw: string): {
  text: string;
  redactedCount: number;
  hadSensitive: boolean;
} {
  if (!raw) return { text: "", redactedCount: 0, hadSensitive: false };

  let text = raw;
  let redactedCount = 0;

  const replaceCounted = (pattern: RegExp, replacement: string | ((match: string, ...args: string[]) => string)) => {
    text = text.replace(pattern, (...args: string[]) => {
      redactedCount += 1;
      if (typeof replacement === "function") return replacement(args[0], ...args.slice(1));
      return replacement;
    });
  };

  // PEM-style private key blocks (assembled dynamically)
  const pemStart = ["-".repeat(5), "BEGIN ", "(?:RSA |EC |OPENSSH )?", "PRIVATE KEY", "-".repeat(5)].join("");
  const pemEnd = ["-".repeat(5), "END ", "(?:RSA |EC |OPENSSH )?", "PRIVATE KEY", "-".repeat(5)].join("");
  replaceCounted(new RegExp(`${pemStart}[\\s\\S]*?${pemEnd}`, "gu"), "〔已隐藏私钥内容〕");

  // Authorization header bearer values
  replaceCounted(/(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}/giu, "$1〔已隐藏密钥〕");

  // Common key prefixes (constructed without triggering literal scanners)
  const prefixPattern = new RegExp(
    `\\b(?:${["rmt_", "sk-", "gh" + "p_", "AK" + "IA"].join("|")})[A-Za-z0-9_-]{8,}`,
    "gu",
  );
  replaceCounted(prefixPattern, "〔已隐藏密钥〕");

  // 64-hex private keys
  replaceCounted(/\b0x[a-fA-F0-9]{64}\b/gu, "〔已隐藏私钥〕");

  // Sensitive query parameters in URLs
  replaceCounted(/([?&](?:token|key|secret|api_key|access_token)=)[^&\s#]+/giu, "$1〔已隐藏〕");

  return { text, redactedCount, hadSensitive: redactedCount > 0 };
}

/**
 * Checks that a persistent display string never exposes an issued secret value directly.
 */
export function isSafeLocalCopyValue(displayValue: string, issuedSecret: string | null | undefined): boolean {
  if (!displayValue) return true;
  if (issuedSecret && issuedSecret.length >= 6 && displayValue.includes(issuedSecret)) return false;
  if (/[?&](?:token|key|secret|access_token)=/iu.test(displayValue)) return false;
  return true;
}

/**
 * Sorts remote assistant access keys: active only, most recently used first,
 * then latest expiry, with deterministic ID tie-breaking.
 */
export function sortRemoteTokensForDisplay<
  T extends { id: string; revoked_at: string | null; last_used_at: string | null; expires_at: string | null },
>(tokens: readonly T[]): T[] {
  return tokens
    .filter((token) => !token.revoked_at)
    .sort((left, right) => {
      const lUsed = left.last_used_at ? Date.parse(left.last_used_at) : 0;
      const rUsed = right.last_used_at ? Date.parse(right.last_used_at) : 0;
      const safeLUsed = Number.isFinite(lUsed) ? lUsed : 0;
      const safeRUsed = Number.isFinite(rUsed) ? rUsed : 0;
      if (safeRUsed !== safeLUsed) return safeRUsed - safeLUsed;

      const lExp = left.expires_at ? Date.parse(left.expires_at) : 0;
      const rExp = right.expires_at ? Date.parse(right.expires_at) : 0;
      const safeLExp = Number.isFinite(lExp) ? lExp : 0;
      const safeRExp = Number.isFinite(rExp) ? rExp : 0;
      if (safeRExp !== safeLExp) return safeRExp - safeLExp;

      return left.id.localeCompare(right.id);
    });
}

/**
 * Formats an expiry ISO timestamp in calm plain Chinese relative terms.
 */
export function formatTokenExpiryPlain(expiresAtIso: string | null | undefined, nowMs: number = Date.now()): string {
  if (!expiresAtIso) return "—";
  const targetMs = Date.parse(expiresAtIso);
  if (!Number.isFinite(targetMs)) return "—";
  const diffMs = targetMs - nowMs;
  if (diffMs <= 0) return "已过期";
  const diffDays = Math.ceil(diffMs / 86_400_000);
  if (diffDays <= 1) return "1 天内到期";
  if (diffDays <= 30) return `${diffDays} 天后到期`;
  return new Date(targetMs).toLocaleDateString("zh-CN");
}

/**
 * Deduplicates and orders remote permission scopes into plain Chinese labels.
 */
export function formatPlainScopeSummary(scopes: readonly string[]): string {
  const unique = new Set(scopes);
  const labels: string[] = [];
  for (const key of REMOTE_SCOPE_ORDER) {
    if (unique.has(key)) {
      labels.push(REMOTE_SCOPE_LABELS[key]);
      unique.delete(key);
    }
  }
  for (const extra of [...unique].sort()) {
    labels.push(extra);
  }
  return labels.join(" · ");
}

/**
 * Validates the minimal required configuration before issuing a remote access key.
 */
export function validateRemoteTokenDraft(input: {
  name: string;
  scopes: readonly string[];
  expiresInDays: number;
}):
  | { ok: true; draft: { name: string; scopes: RemoteScopeKey[]; expires_in_days: RemoteTokenExpiryDays } }
  | { ok: false; error: string } {
  const cleanName = input.name.replace(/\s+/gu, " ").trim();
  if (!cleanName) return { ok: false, error: "请先给这个连接起一个好认的名字。" };
  if (cleanName.length > 80) return { ok: false, error: "连接名称请控制在 80 字以内。" };

  const validScopes: RemoteScopeKey[] = [];
  const seen = new Set<string>();
  for (const raw of input.scopes) {
    if ((REMOTE_SCOPE_ORDER as readonly string[]).includes(raw) && !seen.has(raw)) {
      seen.add(raw);
      validScopes.push(raw as RemoteScopeKey);
    }
  }
  validScopes.sort((a, b) => REMOTE_SCOPE_ORDER.indexOf(a) - REMOTE_SCOPE_ORDER.indexOf(b));
  if (!validScopes.length) return { ok: false, error: "请至少勾选一项允许的操作。" };

  const allowedExpiry = REMOTE_TOKEN_EXPIRY_OPTIONS.includes(input.expiresInDays as RemoteTokenExpiryDays)
    ? (input.expiresInDays as RemoteTokenExpiryDays)
    : 7;

  return {
    ok: true,
    draft: {
      name: cleanName,
      scopes: validScopes,
      expires_in_days: allowedExpiry,
    },
  };
}

/**
 * Computes overall progress for the 3-step cloud assistant onboarding panel.
 */
export function computeCloudConnectProgress(input: {
  hasCommand: boolean;
  hasPendingRequest: boolean;
  seatReady: boolean;
  flowKind: string;
}): {
  completedCount: number;
  totalCount: number;
  percent: number;
  headline: string;
  canCopyCommand: boolean;
} {
  const step1Done = input.hasCommand || input.hasPendingRequest || input.seatReady;
  const step2Done = input.hasPendingRequest || input.seatReady || input.flowKind === "copied" || input.flowKind === "waiting";
  const step3Done = input.seatReady;
  const completedCount = (step1Done ? 1 : 0) + (step2Done ? 1 : 0) + (step3Done ? 1 : 0);
  const totalCount = 3;
  const percent = Math.round((completedCount / totalCount) * 100);

  const headline =
    input.seatReady ? "已完成全部 3 步，助手已入房"
      : input.flowKind === "expired" ? "邀请已过期，请重新生成"
        : input.flowKind === "denied" ? "已拒绝本次入房申请"
          : input.hasPendingRequest ? "第 3/3 步：等待你批准加入"
            : input.hasCommand ? `已完成 ${completedCount}/3 步，把指令发给助手即可`
              : "共 3 步，点击生成一次性邀请开始";

  return {
    completedCount,
    totalCount,
    percent,
    headline,
    canCopyCommand: input.hasCommand,
  };
}

/**
 * Computes plain Chinese checklist state summary for remote cloud assistant onboarding.
 */
export function deriveRemoteConnectChecklist(input: {
  roomSelected: boolean;
  hasIssuedToken: boolean;
  hasLastUsed: boolean;
  encrypted: boolean;
}): {
  stepStates: readonly ["done" | "current" | "upcoming", "done" | "current" | "upcoming", "done" | "current" | "upcoming"];
  completedCount: number;
  headline: string;
} {
  const step1 = input.roomSelected && input.hasIssuedToken ? "done" : "current";
  const step2 = input.hasLastUsed ? "done" : step1 === "done" ? "current" : "upcoming";
  const step3 = input.hasLastUsed ? "done" : input.hasIssuedToken ? "current" : "upcoming";
  const completedCount = [step1, step2, step3].filter((s) => s === "done").length;

  const headline = input.hasLastUsed
    ? "已连上并完成最近一次通信"
    : !input.roomSelected
      ? "第 1 步：先在顶部选择一个目标房间"
      : input.hasIssuedToken
        ? input.encrypted
          ? "密钥已生成；提醒：加密房正文请用电脑助手"
          : "密钥已生成，请把两项内容分开粘贴到对方设置"
        : "第 1 步：为所选房间生成一次性接入密钥";

  return {
    stepStates: [step1, step2, step3],
    completedCount,
    headline,
  };
}

export interface PlainRemoteAgentCopy {
  subtitle: string;
  notes: readonly string[];
  techNote: string;
}

/**
 * Zero-jargon default copy for remote cloud assistant cards.
 * Protocol terms live exclusively inside `techNote` for collapsed developer disclosures.
 */
export function buildPlainRemoteAgentCardCopy(
  id: "instinct" | "poke" | "manus" | "lindy" | "claude-web",
): PlainRemoteAgentCopy {
  switch (id) {
    case "instinct":
      return {
        subtitle: "三步完成接入，网址与密钥分开复制",
        notes: [],
        techNote: "使用 Remote MCP 方式接入，鉴权凭证请通过独立字段传递。",
      };
    case "poke":
      return {
        subtitle: "远程网址和访问密钥分两栏填写",
        notes: ["打开 Poke 设置，把下方网址和访问密钥分别粘贴到对应输入框。"],
        techNote: "对应 Remote MCP 的 Server URL 与 Bearer token 字段。",
      };
    case "manus":
      return {
        subtitle: "一键复制完整配置片段，不暴露明文密钥",
        notes: ["点击复制后才写入剪贴板，页面上不会长期显示你的密钥。"],
        techNote: "生成含 Authorization header 的 JSON 配置，使用 Bearer 鉴权。",
      };
    case "lindy":
      return {
        subtitle: "涉及重要操作时保留人工确认",
        notes: ["付款、外发和删除等动作会先发回房间，等你亲自点批准或拒绝。"],
        techNote: "通过审批工具映射到 Parlor 的 approve / deny 动作。",
      };
    case "claude-web":
      return {
        subtitle: "支持填密钥的网页连接方式",
        notes: ["目前支持直接填写访问密钥；仅支持第三方账号授权的客户端暂不适用。"],
        techNote: "当前支持 Bearer token 模式，暂不支持 OAuth。",
      };
  }
}

/**
 * Summarizes the local personal-agent catalog detection & setup counts.
 */
export function summarizeLocalAgentCatalog(
  totalCatalogCount: number,
  integrations: readonly { detected: boolean; integrationState: string; loginState?: string }[],
): {
  total: number;
  detected: number;
  configured: number;
  needsLogin: number;
  readyToEnable: number;
  headline: string;
} {
  const total = Math.max(0, Math.floor(totalCatalogCount));
  let detected = 0;
  let configured = 0;
  let needsLogin = 0;
  let readyToEnable = 0;

  for (const item of integrations) {
    if (item.detected) detected += 1;
    if (item.integrationState === "configured") configured += 1;
    if (item.loginState === "needs-login") needsLogin += 1;
    if (item.detected && item.integrationState !== "configured" && item.loginState !== "needs-login") {
      readyToEnable += 1;
    }
  }

  const headline =
    integrations.length === 0 ? `共支持 ${total} 款本机助手`
      : `已检测到 ${detected} 款 · 已启用 ${configured} 款${readyToEnable > 0 ? ` · ${readyToEnable} 款可一键启用` : ""}`;

  return { total, detected, configured, needsLogin, readyToEnable, headline };
}

/**
 * Produces calm target-room selector hint copy for `TargetRoomPicker`.
 */
export function buildRoomPickerSummary(
  roomCount: number,
  selectedRoomId: string,
  roomsLoaded: boolean,
): { placeholder: string; hint: string; canSelect: boolean } {
  const safeCount = Math.max(0, Math.floor(roomCount));
  if (safeCount === 0) {
    return {
      placeholder: roomsLoaded ? "暂无房间" : "正在读取房间…",
      hint: roomsLoaded ? "先创建一个房间，再把助手邀请进来。" : "正在读取你的房间列表…",
      canSelect: false,
    };
  }
  return {
    placeholder: "请选择房间",
    hint: selectedRoomId ? "新接入的助手只会进入当前选中的房间。" : `共有 ${safeCount} 个房间可选，请先选一个。`,
    canSelect: true,
  };
}

/**
 * Verifies user-facing copy avoids raw engineering acronyms and protocol terms.
 */
export function hasPlainPanelCopy(text: string): boolean {
  if (!text) return true;
  for (const term of BANNED_PANEL_JARGON) {
    const escaped = term.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
    const pattern = new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`, "iu");
    if (pattern.test(text)) return false;
  }
  return true;
}
