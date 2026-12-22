/**
 * Pure domain helpers for Wave 211C (Direction C):
 * - Mid-task living breadcrumb & plain-language reversibility (Cursor / Claude Code 2026)
 * - End-to-end encrypted attachment clarity & safe preview gating (Signal / 1Password 2026)
 * - Calm, monotonic first-unlock milestones & recovery drill rhythm
 * - Normalized quick-start suggestions, peek drawer summaries & helper intro steps
 *
 * Zero DOM, zero React, zero side effects, zero runtime dependencies.
 * Default user-facing copy contains zero engineering jargon.
 */

/* -------------------------------------------------------------------------- */
/*  0. Shared sanitization & jargon guards                                    */
/* -------------------------------------------------------------------------- */

const CONTROL_AND_BIDI_RE =
  /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/gu;
const DANGEROUS_SCHEME_RE = /\b(?:javascript|vbscript|data|file)\s*:/giu;
const RAW_HEX_RE = /\b0x[0-9a-f]{8,}\b|\b[0-9a-f]{40,}\b/giu;
const LONG_PATH_RE = /(?:[A-Za-z]:[\\/]|\/)(?:[^\s/\\]+[\\/]){2,}([^\s/\\]+)/gu;
const MULTI_SPACE_RE = /\s+/gu;

const PROTOTYPE_KEYS = new Set(["__proto__", "constructor", "prototype"]);

export const FORBIDDEN_JARGON_RE =
  /\b(?:XMTP|MCP|Webhook|Hub\s+API|scope|vault|PBKDF2|WASM|MLS|ciphertext|cipher|payload|EIP-191|AES-?GCM|SHA-?256|MIME|diff|hunk|rpc|groupId)\b|\b0x[0-9a-f]{8,}\b|\b[0-9a-f]{40,}\b/iu;

const JARGON_REPLACEMENTS: readonly (readonly [RegExp, string])[] = [
  [/\bHub\s+API\b/giu, "连接服务"],
  [/\bXMTP\b/giu, "加密通道"],
  [/\bMCP\b/giu, "助手工具"],
  [/\bWebhook\b/giu, "消息提醒"],
  [/\bPBKDF2\b/giu, "口令保护"],
  [/\bWASM\b/giu, "本机组件"],
  [/\bMLS\b/giu, "群加密"],
  [/\bEIP-191\b/giu, "身份确认"],
  [/\bAES-?GCM\b/giu, "本机加密"],
  [/\bSHA-?256\b/giu, "校验码"],
  [/\bciphertext\b/giu, "加密内容"],
  [/\bpayload\b/giu, "消息内容"],
  [/\bvault\b/giu, "本机保管箱"],
  [/\bscope\b/giu, "查看范围"],
  [/\bgroupId\b/giu, "房间编号"],
  [/\bMIME\b/giu, "文件格式"],
];

function clampInt(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, Math.trunc(value)));
}

export function isSafeOwnKey(key: string): boolean {
  return key.length > 0 && !PROTOTYPE_KEYS.has(key);
}

export function hasForbiddenEngineeringJargon(text: string): boolean {
  if (typeof text !== "string" || text.length === 0) return false;
  return FORBIDDEN_JARGON_RE.test(text);
}

export function sanitizePlainUxText(
  input: unknown,
  fallback = "",
  maxLength = 120,
): string {
  const safeMax = clampInt(maxLength, 1, 240);
  const safeFallback =
    typeof fallback === "string"
      ? fallback.replace(CONTROL_AND_BIDI_RE, "").trim().slice(0, safeMax)
      : "";
  if (typeof input !== "string") return safeFallback;

  let text = input
    .replace(CONTROL_AND_BIDI_RE, " ")
    .replace(DANGEROUS_SCHEME_RE, "")
    .replace(RAW_HEX_RE, "已隐藏编号")
    .replace(LONG_PATH_RE, "…/$1");

  for (const [pattern, replacement] of JARGON_REPLACEMENTS) {
    text = text.replace(pattern, replacement);
  }

  text = text.replace(MULTI_SPACE_RE, " ").trim();
  if (!text) return safeFallback;
  if (text.length <= safeMax) return text;
  if (safeMax === 1) return text.slice(0, 1);
  return `${text.slice(0, safeMax - 1).trimEnd()}…`;
}

/* -------------------------------------------------------------------------- */
/*  1. Workstream living breadcrumb & 2x2 reversibility (Cursor / Linear 2026) */
/* -------------------------------------------------------------------------- */

export const WORKSTREAM_REVERSIBILITY_LEVELS = [
  "read_only",
  "reversible",
  "needs_confirm",
  "external_impact",
] as const;
export type WorkstreamReversibilityLevel =
  (typeof WORKSTREAM_REVERSIBILITY_LEVELS)[number];

export interface WorkstreamReversibilityMeta {
  level: WorkstreamReversibilityLevel;
  label: string;
  guidance: string;
  tone: "neutral" | "jade" | "amber" | "danger";
  requiresApproval: boolean;
}

const REVERSIBILITY_META_MAP = new Map<
  WorkstreamReversibilityLevel,
  WorkstreamReversibilityMeta
>([
  [
    "read_only",
    {
      level: "read_only",
      label: "只读查看",
      guidance: "仅查看本房间内容，不会改动任何文件",
      tone: "neutral",
      requiresApproval: false,
    },
  ],
  [
    "reversible",
    {
      level: "reversible",
      label: "随时可撤回",
      guidance: "改动先留作草稿，确认满意再采纳",
      tone: "jade",
      requiresApproval: false,
    },
  ],
  [
    "needs_confirm",
    {
      level: "needs_confirm",
      label: "等你拍板",
      guidance: "已停在这一步，你点头后才会继续",
      tone: "amber",
      requiresApproval: true,
    },
  ],
  [
    "external_impact",
    {
      level: "external_impact",
      label: "影响外部 · 必审",
      guidance: "涉及对外发送或发布，必须由你亲自确认",
      tone: "danger",
      requiresApproval: true,
    },
  ],
]);

export function formatWorkstreamDurationPlain(elapsedMs: unknown): string {
  if (typeof elapsedMs !== "number" || !Number.isFinite(elapsedMs) || elapsedMs < 0) {
    return "";
  }
  if (elapsedMs < 1000) return "不到 1 秒";
  const totalSeconds = Math.floor(elapsedMs / 1000);
  if (totalSeconds < 60) return `${totalSeconds} 秒`;
  const totalMinutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (totalMinutes < 60) {
    return seconds === 0 ? `${totalMinutes} 分钟` : `${totalMinutes} 分 ${seconds} 秒`;
  }
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return minutes === 0 ? `${hours} 小时` : `${hours} 小时 ${minutes} 分`;
}

export function classifyWorkstreamReversibility(input: {
  workState: string;
  phaseCode?: string | null;
  blockerHint?: string | null;
  hasExternalAction?: boolean;
}): WorkstreamReversibilityMeta {
  if (input.hasExternalAction) {
    return REVERSIBILITY_META_MAP.get("external_impact")!;
  }
  if (input.workState === "blocked" || input.phaseCode === "blocked_input") {
    const hint = typeof input.blockerHint === "string" ? input.blockerHint : "";
    if (/发布|对外|删除|覆盖|扣费|发送给/u.test(hint)) {
      return REVERSIBILITY_META_MAP.get("external_impact")!;
    }
    return REVERSIBILITY_META_MAP.get("needs_confirm")!;
  }
  if (input.workState === "review" || input.phaseCode === "awaiting_review") {
    return REVERSIBILITY_META_MAP.get("reversible")!;
  }
  if (input.phaseCode === "analyzing" || input.phaseCode === "testing" || input.workState === "idle") {
    return REVERSIBILITY_META_MAP.get("read_only")!;
  }
  return REVERSIBILITY_META_MAP.get("reversible")!;
}

export interface WorkstreamBreadcrumbInput {
  seatName: unknown;
  workState: string;
  phaseCode?: string | null;
  currentAction?: unknown;
  blockerHint?: unknown;
  elapsedMs?: unknown;
  hasExternalAction?: boolean;
}

export interface WorkstreamBreadcrumbView {
  safeSeatName: string;
  statusLabel: string;
  actionSummary: string;
  elapsedLabel: string;
  reversibility: WorkstreamReversibilityMeta;
  singleLinePill: string;
  isBlocked: boolean;
  canSteerMidTask: boolean;
}

const WORKSTATE_LABELS = new Map<string, string>([
  ["blocked", "等你拍板"],
  ["review", "等你验收"],
  ["working", "进行中"],
  ["idle", "待命中"],
]);

export function summarizeWorkstreamBreadcrumb(
  input: WorkstreamBreadcrumbInput,
): WorkstreamBreadcrumbView {
  const safeSeatName = sanitizePlainUxText(input.seatName, "助手", 48);
  const statusLabel = WORKSTATE_LABELS.get(input.workState) ?? "进行中";
  const actionSummary = sanitizePlainUxText(
    input.currentAction,
    input.workState === "blocked"
      ? "正在等你补充说明"
      : input.workState === "review"
        ? "已整理好结果等你看看"
        : "正在安静处理中",
    96,
  );
  const elapsedLabel = formatWorkstreamDurationPlain(input.elapsedMs);
  const reversibility = classifyWorkstreamReversibility({
    workState: input.workState,
    phaseCode: input.phaseCode,
    blockerHint: typeof input.blockerHint === "string" ? input.blockerHint : null,
    hasExternalAction: input.hasExternalAction,
  });
  const pillParts = [reversibility.label];
  if (elapsedLabel) pillParts.push(`已 ${elapsedLabel}`);
  return {
    safeSeatName,
    statusLabel,
    actionSummary,
    elapsedLabel,
    reversibility,
    singleLinePill: pillParts.join(" · "),
    isBlocked: input.workState === "blocked",
    canSteerMidTask: input.workState === "blocked" || input.workState === "working",
  };
}

/* -------------------------------------------------------------------------- */
/*  2. End-to-end encrypted attachment clarity (Signal / 1Password 2026)       */
/* -------------------------------------------------------------------------- */

export const SAFE_ATTACHMENT_CATEGORIES = [
  "image",
  "document",
  "spreadsheet",
  "archive",
  "code_change",
  "other",
] as const;
export type SafeAttachmentCategory = (typeof SAFE_ATTACHMENT_CATEGORIES)[number];

export const ATTACHMENT_PREVIEW_LIMITS = {
  imageBytes: 10 * 1024 * 1024,
  textBytes: 1 * 1024 * 1024,
  pdfBytes: 10 * 1024 * 1024,
  chunkedThresholdBytes: 2 * 1024 * 1024,
} as const;

export function formatSafeByteSize(bytes: unknown): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) {
    return "0 B";
  }
  const n = Math.floor(bytes);
  if (n < 1024) return `${n} B`;
  const kb = n / 1024;
  if (kb < 1024) {
    const rounded = kb >= 100 ? Math.round(kb) : Math.round(kb * 10) / 10;
    return `${rounded} KB`;
  }
  const mb = kb / 1024;
  if (mb < 1024) {
    const rounded = mb >= 100 ? Math.round(mb) : Math.round(mb * 10) / 10;
    return `${rounded} MB`;
  }
  const gb = mb / 1024;
  return `${Math.round(gb * 10) / 10} GB`;
}

export function sanitizeDisplayFileName(
  rawName: unknown,
  fallback = "未命名附件",
  maxLength = 120,
): string {
  const safeMax = clampInt(maxLength, 4, 180);
  const safeFallback =
    typeof fallback === "string" && fallback.trim().length > 0
      ? fallback.replace(CONTROL_AND_BIDI_RE, "").trim().slice(0, safeMax)
      : "未命名附件";
  if (typeof rawName !== "string") return safeFallback;

  let cleaned = rawName.replace(CONTROL_AND_BIDI_RE, "").trim();
  if (!cleaned) return safeFallback;

  // Reject path traversal segments and strip leading directory separators.
  cleaned = cleaned.replace(/\\/gu, "/");
  cleaned = cleaned.replace(/^(?:\.\.\/)+/gu, "");
  cleaned = cleaned.replace(/\/(?:\.\.\/)+/gu, "/");
  cleaned = cleaned.replace(/^\.+/u, "");
  cleaned = cleaned.replace(/\/+/gu, "-").replace(/^-+|-+$/gu, "").trim();

  if (!cleaned || PROTOTYPE_KEYS.has(cleaned.toLowerCase())) {
    return safeFallback;
  }

  if (cleaned.length <= safeMax) return cleaned;

  const dotIndex = cleaned.lastIndexOf(".");
  const hasExt = dotIndex > 0 && cleaned.length - dotIndex <= 12;
  if (hasExt) {
    const ext = cleaned.slice(dotIndex);
    const stemBudget = Math.max(1, safeMax - ext.length - 1);
    return `${cleaned.slice(0, stemBudget).trimEnd()}…${ext}`;
  }
  return `${cleaned.slice(0, safeMax - 1).trimEnd()}…`;
}

export interface AttachmentCategoryMeta {
  category: SafeAttachmentCategory;
  label: string;
  iconTone: "jade" | "amber" | "neutral";
  isPdf: boolean;
}

const IMAGE_EXT_RE = /\.(?:png|jpe?g|gif|webp|avif|bmp|heic)$/iu;
const SPREADSHEET_EXT_RE = /\.(?:xlsx?|csv|tsv|numbers|ods)$/iu;
const ARCHIVE_EXT_RE = /\.(?:zip|tar|gz|tgz|bz2|7z|rar)$/iu;
const CODE_PATCH_EXT_RE = /\.(?:diff|patch)$/iu;
const DOC_EXT_RE = /\.(?:pdf|txt|md|markdown|json|log|rtf|docx?|odt)$/iu;

const DANGEROUS_INLINE_MIME_RE =
  /^(?:text\/html|application\/xhtml\+xml|image\/svg\+xml|application\/javascript|text\/javascript|application\/x-msdownload|application\/x-sh)/iu;

export function classifyAttachmentCategory(
  fileName: unknown,
  mimeType: unknown,
): AttachmentCategoryMeta {
  const safeName = typeof fileName === "string" ? fileName.toLowerCase() : "";
  const safeMime = typeof mimeType === "string" ? mimeType.toLowerCase().trim() : "";

  if (CODE_PATCH_EXT_RE.test(safeName)) {
    return { category: "code_change", label: "代码变更", iconTone: "amber", isPdf: false };
  }
  if (safeMime === "application/pdf" || safeName.endsWith(".pdf")) {
    return { category: "document", label: "PDF 文档", iconTone: "jade", isPdf: true };
  }
  if (safeMime.startsWith("image/") || IMAGE_EXT_RE.test(safeName)) {
    return { category: "image", label: "图片", iconTone: "jade", isPdf: false };
  }
  if (
    SPREADSHEET_EXT_RE.test(safeName) ||
    safeMime === "text/csv" ||
    safeMime.includes("spreadsheet") ||
    safeMime.includes("excel")
  ) {
    return { category: "spreadsheet", label: "表格", iconTone: "neutral", isPdf: false };
  }
  if (
    ARCHIVE_EXT_RE.test(safeName) ||
    safeMime === "application/zip" ||
    safeMime.includes("compressed") ||
    safeMime.includes("gzip")
  ) {
    return { category: "archive", label: "压缩包", iconTone: "neutral", isPdf: false };
  }
  if (safeMime.startsWith("text/") || DOC_EXT_RE.test(safeName)) {
    return { category: "document", label: "文档", iconTone: "neutral", isPdf: false };
  }
  return { category: "other", label: "附件", iconTone: "neutral", isPdf: false };
}

export interface SafePreviewEligibility {
  allowed: boolean;
  mode: "image" | "pdf" | "text" | "code_change" | "download_only";
  reason: string;
}

export function canSafelyPreviewAttachment(input: {
  fileName: unknown;
  mimeType: unknown;
  byteSize: unknown;
}): SafePreviewEligibility {
  const safeMime = typeof input.mimeType === "string" ? input.mimeType.toLowerCase().trim() : "";
  const safeName = typeof input.fileName === "string" ? input.fileName.toLowerCase() : "";
  const size =
    typeof input.byteSize === "number" && Number.isFinite(input.byteSize) && input.byteSize >= 0
      ? Math.floor(input.byteSize)
      : Number.POSITIVE_INFINITY;

  if (
    DANGEROUS_INLINE_MIME_RE.test(safeMime) ||
    /\.(?:html?|svg|exe|bat|cmd|sh|js|mjs)$/iu.test(safeName)
  ) {
    return {
      allowed: false,
      mode: "download_only",
      reason: "为保护你的设备安全，这类文件不在页面内直接打开，请保存原文件后查看。",
    };
  }

  const meta = classifyAttachmentCategory(input.fileName, input.mimeType);
  if (meta.category === "code_change") {
    return size <= ATTACHMENT_PREVIEW_LIMITS.textBytes
      ? { allowed: true, mode: "code_change", reason: "只在这台设备上解开比对改动。" }
      : { allowed: false, mode: "download_only", reason: "改动内容较大，建议保存原文件查看。" };
  }
  if (meta.isPdf) {
    return size <= ATTACHMENT_PREVIEW_LIMITS.pdfBytes
      ? { allowed: true, mode: "pdf", reason: "这份文档只在这台设备上解开显示。" }
      : { allowed: false, mode: "download_only", reason: "文档超过在线查看上限，请保存原文件查看。" };
  }
  if (meta.category === "image") {
    return size <= ATTACHMENT_PREVIEW_LIMITS.imageBytes
      ? { allowed: true, mode: "image", reason: "图片只在这台设备上解开显示。" }
      : { allowed: false, mode: "download_only", reason: "图片较大，请保存原文件查看。" };
  }
  if (meta.category === "document") {
    return size <= ATTACHMENT_PREVIEW_LIMITS.textBytes
      ? { allowed: true, mode: "text", reason: "文字只在这台设备上解开阅读。" }
      : { allowed: false, mode: "download_only", reason: "文档内容较长，请保存原文件查看。" };
  }
  return {
    allowed: false,
    mode: "download_only",
    reason: "这类文件暂不支持直接预览，你可以先加密保存原文件再打开。",
  };
}

export interface EncryptedAttachmentTrustCopy {
  badge: string;
  sendHint: string;
  receiveHint: string;
  chunkNote: string | null;
}

export function describeEncryptedAttachmentTrust(input: {
  byteSize: unknown;
  chunkCount?: unknown;
}): EncryptedAttachmentTrustCopy {
  const size =
    typeof input.byteSize === "number" && Number.isFinite(input.byteSize) && input.byteSize >= 0
      ? Math.floor(input.byteSize)
      : 0;
  const chunks =
    typeof input.chunkCount === "number" && Number.isFinite(input.chunkCount) && input.chunkCount > 1
      ? Math.floor(input.chunkCount)
      : 0;

  let chunkNote: string | null = null;
  if (chunks > 1) {
    chunkNote = `已自动分成 ${chunks} 段加密传输，收齐后本机合成`;
  } else if (size >= ATTACHMENT_PREVIEW_LIMITS.chunkedThresholdBytes) {
    chunkNote = "大文件会自动分段加密发送，断网也可重试";
  }

  return {
    badge: "本机先加锁，再进房间",
    sendHint: "文件名与内容都只在这台设备上加密，服务侧看不到明文。",
    receiveHint: "只在这台设备上解开查看；不会上传到服务端。",
    chunkNote,
  };
}

export interface AttachmentSummaryCard {
  displayName: string;
  sizeLabel: string;
  category: AttachmentCategoryMeta;
  preview: SafePreviewEligibility;
  trust: EncryptedAttachmentTrustCopy;
  metaLine: string;
}

export function buildAttachmentSummaryCard(input: {
  fileName: unknown;
  mimeType: unknown;
  byteSize: unknown;
  chunkCount?: unknown;
}): AttachmentSummaryCard {
  const displayName = sanitizeDisplayFileName(input.fileName, "未命名附件", 120);
  const sizeLabel = formatSafeByteSize(input.byteSize);
  const category = classifyAttachmentCategory(displayName, input.mimeType);
  const preview = canSafelyPreviewAttachment({
    fileName: displayName,
    mimeType: input.mimeType,
    byteSize: input.byteSize,
  });
  const trust = describeEncryptedAttachmentTrust({
    byteSize: input.byteSize,
    chunkCount: input.chunkCount,
  });
  return {
    displayName,
    sizeLabel,
    category,
    preview,
    trust,
    metaLine: `${category.label} · ${sizeLabel}`,
  };
}

/* -------------------------------------------------------------------------- */
/*  3. First-unlock milestones & recovery drill rhythm                        */
/* -------------------------------------------------------------------------- */

export const UNLOCK_MILESTONE_IDS = [
  "opening",
  "connecting",
  "syncing",
  "ready",
] as const;
export type UnlockMilestoneId = (typeof UNLOCK_MILESTONE_IDS)[number];

const UNLOCK_INDEX_MAP = new Map<UnlockMilestoneId, 0 | 1 | 2 | 3>([
  ["opening", 0],
  ["connecting", 1],
  ["syncing", 2],
  ["ready", 3],
]);

export function normalizeUnlockMilestone(raw: unknown): UnlockMilestoneId {
  if (typeof raw === "string" && UNLOCK_INDEX_MAP.has(raw as UnlockMilestoneId)) {
    return raw as UnlockMilestoneId;
  }
  return "opening";
}

export function advanceUnlockMilestoneMonotonic(
  current: UnlockMilestoneId,
  next: unknown,
): UnlockMilestoneId {
  const safeCurrent = normalizeUnlockMilestone(current);
  const safeNext = normalizeUnlockMilestone(next);
  return UNLOCK_INDEX_MAP.get(safeNext)! >= UNLOCK_INDEX_MAP.get(safeCurrent)!
    ? safeNext
    : safeCurrent;
}

export interface UnlockMilestoneRhythm {
  stage: UnlockMilestoneId;
  index: 0 | 1 | 2 | 3;
  stepNumber: 1 | 2 | 3 | 4;
  totalSteps: 4;
  percent: 25 | 50 | 75 | 100;
  calmNote: string;
  retryable: boolean;
}

const UNLOCK_CALM_NOTES = new Map<UnlockMilestoneId, string>([
  ["opening", "钥匙只留在这台设备，不会发到别处"],
  ["connecting", "正在轻声敲开私密房门，马上就好"],
  ["syncing", "正在补齐最近的聊天记录，可以稍等片刻"],
  ["ready", "门已打开，现在可以安心说话了"],
]);

export function describeUnlockMilestone(
  stage: unknown,
  options: { slow?: boolean } = {},
): UnlockMilestoneRhythm {
  const safeStage = normalizeUnlockMilestone(stage);
  const index = UNLOCK_INDEX_MAP.get(safeStage)!;
  const stepNumber = (index + 1) as 1 | 2 | 3 | 4;
  const percent = (stepNumber * 25) as 25 | 50 | 75 | 100;
  const calmNote = options.slow
    ? "网络有点慢，不用担心，钥匙没有丢；你可以再等一会儿、重试或先返回。"
    : UNLOCK_CALM_NOTES.get(safeStage)!;
  return {
    stage: safeStage,
    index,
    stepNumber,
    totalSteps: 4,
    percent,
    calmNote,
    retryable: Boolean(options.slow) || safeStage !== "ready",
  };
}

export const RECOVERY_DRILL_STEP_IDS = [
  "write",
  "try",
  "family",
  "passed",
] as const;
export type RecoveryDrillStepId = (typeof RECOVERY_DRILL_STEP_IDS)[number];

export interface NormalizedRecoveryFlags {
  saved: boolean;
  tried: boolean;
  family: boolean;
}

export function normalizeRecoveryDrillFlags(input: {
  saved?: unknown;
  tried?: unknown;
  family?: unknown;
}): NormalizedRecoveryFlags {
  const saved = input.saved === true;
  const tried = saved && input.tried === true;
  const family = tried && input.family === true;
  return { saved, tried, family };
}

export interface RecoveryDrillRhythm {
  step: RecoveryDrillStepId;
  completedCount: 0 | 1 | 2 | 3;
  totalSteps: 3;
  percent: 0 | 33 | 67 | 100;
  progressLabel: string;
  reassuranceLine: string;
  canAdvanceToTry: boolean;
  canAdvanceToFamily: boolean;
}

export function describeRecoveryDrillRhythm(input: {
  saved?: unknown;
  tried?: unknown;
  family?: unknown;
  hasPassedRecord?: boolean;
}): RecoveryDrillRhythm {
  const normalized = input.hasPassedRecord
    ? { saved: true, tried: true, family: true }
    : normalizeRecoveryDrillFlags(input);
  const completedCount = ((normalized.saved ? 1 : 0) +
    (normalized.tried ? 1 : 0) +
    (normalized.family ? 1 : 0)) as 0 | 1 | 2 | 3;
  const step: RecoveryDrillStepId =
    completedCount === 3
      ? "passed"
      : completedCount === 2
        ? "family"
        : completedCount === 1
          ? "try"
          : "write";
  const percent = (
    completedCount === 3 ? 100 : completedCount === 2 ? 67 : completedCount === 1 ? 33 : 0
  ) as 0 | 33 | 67 | 100;
  const reassuranceLine =
    step === "passed"
      ? "备份已经亲自试通过，换手机或换电脑也能安心拿回房间。"
      : step === "family"
        ? "最后一步：告诉一位信得过的家人备份放在哪儿就好。"
        : step === "try"
          ? "先在隐私窗口试一次打开，确认纸上那份真的管用。"
          : "花两分钟做一次演练，以后换锁换钥匙都不慌。";
  return {
    step,
    completedCount,
    totalSteps: 3,
    percent,
    progressLabel:
      completedCount === 3 ? "全部 3 步已完成" : `已完成 ${completedCount}/3 步`,
    reassuranceLine,
    canAdvanceToTry: normalized.saved,
    canAdvanceToFamily: normalized.tried,
  };
}

/* -------------------------------------------------------------------------- */
/*  4. Quick-start suggestions, peek summary & helper intro normalization     */
/* -------------------------------------------------------------------------- */

export interface QuickStartSuggestionInput {
  label: unknown;
  prompt?: unknown;
}

export interface NormalizedQuickStartSuggestion {
  label: string;
  prompt: string;
}

export function normalizeQuickStartSuggestions(
  items: readonly QuickStartSuggestionInput[],
  options: { maxItems?: number; maxLabelLength?: number; maxPromptLength?: number } = {},
): NormalizedQuickStartSuggestion[] {
  if (!Array.isArray(items) || items.length === 0) return [];
  const maxItems = clampInt(options.maxItems ?? 6, 1, 12);
  const maxLabel = clampInt(options.maxLabelLength ?? 32, 4, 80);
  const maxPrompt = clampInt(options.maxPromptLength ?? 160, 8, 240);
  const seen = new Set<string>();
  const result: NormalizedQuickStartSuggestion[] = [];

  for (const item of items) {
    if (!item || typeof item !== "object") continue;
    const label = sanitizePlainUxText(item.label, "", maxLabel);
    if (!label) continue;
    const dedupeKey = label.toLowerCase();
    if (!isSafeOwnKey(dedupeKey) || seen.has(dedupeKey)) continue;
    seen.add(dedupeKey);
    const prompt = sanitizePlainUxText(item.prompt ?? label, label, maxPrompt);
    result.push({ label, prompt });
    if (result.length >= maxItems) break;
  }

  return result;
}

export interface PeekSummaryInput {
  who: unknown;
  what: unknown;
  when: unknown;
  summary?: unknown;
  riskLabel?: unknown;
  locked?: unknown;
}

export interface NormalizedPeekSummary {
  locked: boolean;
  safeWho: string;
  safeWhat: string;
  safeWhen: string;
  safeSummary: string | null;
  safeRiskLabel: string | null;
  riskTone: "neutral" | "amber" | "danger";
  canDecide: boolean;
}

export function normalizePeekSummary(input: PeekSummaryInput): NormalizedPeekSummary {
  const locked = input.locked === true;
  if (locked) {
    return {
      locked: true,
      safeWho: "",
      safeWhat: "",
      safeWhen: "",
      safeSummary: null,
      safeRiskLabel: null,
      riskTone: "amber",
      canDecide: false,
    };
  }
  const safeWho = sanitizePlainUxText(input.who, "未知成员", 80);
  const safeWhat = sanitizePlainUxText(input.what, "需要你确认一件事", 120);
  const safeWhen = sanitizePlainUxText(input.when, "刚刚", 40);
  const rawSummary = sanitizePlainUxText(input.summary, "", 220);
  const rawRisk = sanitizePlainUxText(input.riskLabel, "", 60);
  const riskTone: "neutral" | "amber" | "danger" = !rawRisk
    ? "neutral"
    : /高风险|删除|不可撤|对外|发布|覆盖/u.test(rawRisk)
      ? "danger"
      : "amber";
  return {
    locked: false,
    safeWho,
    safeWhat,
    safeWhen,
    safeSummary: rawSummary || null,
    safeRiskLabel: rawRisk || null,
    riskTone,
    canDecide: true,
  };
}

export interface HelperIntroStepInput {
  id: string;
  label: unknown;
  title: unknown;
  body: unknown;
  durationMs: unknown;
}

export interface NormalizedHelperIntroStep {
  id: string;
  label: string;
  title: string;
  body: string;
  durationMs: number;
}

export function normalizeHelperIntroSteps(
  steps: readonly HelperIntroStepInput[],
): NormalizedHelperIntroStep[] {
  if (!Array.isArray(steps) || steps.length === 0) return [];
  const seen = new Set<string>();
  const out: NormalizedHelperIntroStep[] = [];
  for (const step of steps) {
    if (!step || typeof step.id !== "string") continue;
    const id = step.id.trim();
    if (!isSafeOwnKey(id) || seen.has(id)) continue;
    seen.add(id);
    const label = sanitizePlainUxText(step.label, id, 24);
    const title = sanitizePlainUxText(step.title, label, 60);
    const body = sanitizePlainUxText(step.body, "", 200);
    const rawDuration =
      typeof step.durationMs === "number" && Number.isFinite(step.durationMs)
        ? Math.round(step.durationMs)
        : 4000;
    const durationMs = Math.min(15000, Math.max(1500, rawDuration));
    out.push({ id, label, title, body, durationMs });
  }
  return out;
}
