import {
  clampPositiveInt,
  stripControlCharacters,
  toSafePositiveTimestamp,
} from "../../domain/e2eeStorageAndTriageInvariants";

export type EncryptionPostureLevel = "unlocked" | "locked" | "unset";
export type EncryptionPostureTone = "ok" | "attn" | "neutral";

export interface EncryptionPostureSummary {
  level: EncryptionPostureLevel;
  tone: EncryptionPostureTone;
  badgeLabel: string;
  headline: string;
  detail: string;
  deviceLockValue: string;
  sessionStateValue: string;
}

export interface PrivacyGuarantee {
  id: "local-only" | "no-plaintext" | "recoverable-scope";
  title: string;
  description: string;
}

export type PasswordChangeField = "current" | "next" | "confirm";
export type PasswordChangeErrors = Partial<Record<PasswordChangeField, string>>;

export interface PasswordChangeValidation {
  errors: PasswordChangeErrors;
  firstError: PasswordChangeField | null;
  isValid: boolean;
}

export interface PassphraseStrength {
  score: 0 | 1 | 2 | 3 | 4;
  tone: "empty" | "weak" | "fair" | "good" | "strong";
  label: string;
  hint: string;
  meetsMinimum: boolean;
}

export type SettingsSectionId = "profile" | "appearance" | "password" | "privacy" | "devices";

export interface SettingsSectionNavItem {
  id: SettingsSectionId;
  label: string;
  targetId: string;
}

export const RESET_CONFIRMATION_WORD = "重设";
export const MIN_ACCOUNT_PASSWORD_LENGTH = 8;
export const MIN_ROOM_LOCK_PASSPHRASE_LENGTH = 10;

const PRIVACY_JARGON_PATTERN = /\b(?:xmtp|vault|mcp|cli|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b|0x[0-9a-fA-F]{4,}|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}/i;

export const PRIVACY_GUARANTEES: readonly PrivacyGuarantee[] = [
  {
    id: "local-only",
    title: "口令只留在这台设备",
    description: "解锁与加密都在浏览器本地完成，口令不会上传给平台。",
  },
  {
    id: "no-plaintext",
    title: "服务器看不到明文",
    description: "消息与未发出的草稿先加密再同步，平台无法代你阅读内容。",
  },
  {
    id: "recoverable-scope",
    title: "重设只影响当前设备",
    description: "忘记口令重设房间锁时，其他已登录设备与新消息仍可继续使用。",
  },
];

export const SETTINGS_SECTIONS: readonly SettingsSectionNavItem[] = [
  { id: "profile", label: "账号", targetId: "settings-profile-section" },
  { id: "appearance", label: "外观", targetId: "settings-theme-section" },
  { id: "password", label: "登录密码", targetId: "settings-password-section" },
  { id: "privacy", label: "加密保护", targetId: "settings-encryption-section" },
  { id: "devices", label: "登录设备", targetId: "settings-sessions-section" },
];

export function hasPrivacyJargon(text: string): boolean {
  return PRIVACY_JARGON_PATTERN.test(text);
}

export function deriveEncryptionPosture(input: {
  vaultExists: boolean;
  unlocked: boolean;
}): EncryptionPostureSummary {
  if (input.vaultExists && input.unlocked) {
    return {
      level: "unlocked",
      tone: "ok",
      badgeLabel: "已解锁保护",
      headline: "这台设备已开启本机加密保护",
      detail: "私密房间内容只在这台浏览器里解开，服务器不会保存明文。",
      deviceLockValue: "已设置",
      sessionStateValue: "已解锁",
    };
  }
  if (input.vaultExists) {
    return {
      level: "locked",
      tone: "attn",
      badgeLabel: "已上锁",
      headline: "房间锁已设置，目前处于锁定状态",
      detail: "进入私密房间前输入口令即可解开；忘记口令时平台无法代你找回。",
      deviceLockValue: "已设置",
      sessionStateValue: "未解锁",
    };
  }
  return {
    level: "unset",
    tone: "neutral",
    badgeLabel: "待设置",
    headline: "还没有在这台设备设置房间锁",
    detail: "首次进入私密房间时设置口令，就能保护这台设备上的聊天与草稿。",
    deviceLockValue: "还没有设置",
    sessionStateValue: "未解锁",
  };
}

export function isValidNewAccountPassword(value: string): boolean {
  return value.length >= MIN_ACCOUNT_PASSWORD_LENGTH;
}

export function firstPasswordChangeError(errors: PasswordChangeErrors): PasswordChangeField | null {
  return (["current", "next", "confirm"] as const).find((field) => errors[field]) ?? null;
}

export function validatePasswordChange(input: {
  currentPassword: string;
  newPassword: string;
  confirmPassword: string;
}): PasswordChangeValidation {
  const errors: PasswordChangeErrors = {};
  if (!input.currentPassword) errors.current = "请输入当前密码。";
  if (!input.newPassword) errors.next = "请输入新密码。";
  else if (!isValidNewAccountPassword(input.newPassword)) {
    errors.next = `新密码至少需要 ${MIN_ACCOUNT_PASSWORD_LENGTH} 位字符。`;
  }
  if (!input.confirmPassword) errors.confirm = "请再输入一次新密码。";
  else if (input.newPassword && input.newPassword !== input.confirmPassword) {
    errors.confirm = "两次输入的新密码不一致。";
  }
  const firstError = firstPasswordChangeError(errors);
  return { errors, firstError, isValid: firstError === null };
}

export function classifyPasswordChangeError(rawMessage: unknown): {
  field: "current" | "next" | "form";
  message: string;
} {
  if (typeof rawMessage === "string") rawMessage = stripControlCharacters(rawMessage, false);
  const cleaned = typeof rawMessage === "string" ? rawMessage.trim() : "";
  const safeMessage = cleaned && !hasPrivacyJargon(cleaned) ? cleaned : "修改密码失败，请重试。";
  if (safeMessage.includes("当前密码")) return { field: "current", message: safeMessage };
  if (safeMessage.includes("密码长度") || safeMessage.includes("至少")) return { field: "next", message: safeMessage };
  return { field: "form", message: safeMessage };
}

export function evaluateResetWord(
  input: string,
  expected = RESET_CONFIRMATION_WORD,
  mode: "exact" | "trimmed" = "exact",
): { matched: boolean; error: string } {
  const candidate = mode === "trimmed" ? input.trim() : input;
  if (candidate === expected) return { matched: true, error: "" };
  return { matched: false, error: `请一字不差输入「${expected}」。` };
}

export function assessPassphraseStrength(
  value: string,
  minLength = MIN_ROOM_LOCK_PASSPHRASE_LENGTH,
): PassphraseStrength {
  minLength = clampPositiveInt(minLength, MIN_ROOM_LOCK_PASSPHRASE_LENGTH, 1);
  if (value.length === 0) {
    return {
      score: 0,
      tone: "empty",
      label: "尚未输入",
      hint: `至少 ${minLength} 个字符，建议使用短语。`,
      meetsMinimum: false,
    };
  }
  if (value.length < minLength) {
    const remaining = minLength - value.length;
    return {
      score: 1,
      tone: "weak",
      label: "长度不足",
      hint: `还差 ${remaining} 个字符才能达到最低安全长度。`,
      meetsMinimum: false,
    };
  }
  let variety = 0;
  if (/[a-z]/.test(value)) variety += 1;
  if (/[A-Z]/.test(value)) variety += 1;
  if (/[0-9]/.test(value)) variety += 1;
  if (/[^a-zA-Z0-9\s]/.test(value)) variety += 1;
  if (/\s/.test(value.trim())) variety += 1;

  if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {
    return {
      score: 4,
      tone: "strong",
      label: "很强",
      hint: "口令长度与组合都很安心，记得备份在安全的地方。",
      meetsMinimum: true,
    };
  }
  if (value.length >= 14 || variety >= 3) {
    return {
      score: 3,
      tone: "good",
      label: "较强",
      hint: "再加几个字或混合符号会更难被猜到。",
      meetsMinimum: true,
    };
  }
  return {
    score: 2,
    tone: "fair",
    label: "可用",
    hint: "已达到最低长度，建议使用更长的常用短语。",
    meetsMinimum: true,
  };
}

export function formatRecoveryTimestampLabel(atMs: number | null | undefined): string {
  atMs = toSafePositiveTimestamp(atMs);
  if (typeof atMs !== "number" || !Number.isFinite(atMs) || atMs <= 0) {
    return "尚未完成演练";
  }
  const date = new Date(atMs);
  if (Number.isNaN(date.getTime())) return "尚未完成演练";
  return `最近通过 · ${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

export function sanitizeAccountLabel(raw: string | null | undefined, fallback: string): string {
  if (typeof raw !== "string") return fallback;
  raw = stripControlCharacters(raw, false);
  const normalized = raw.replace(/\s+/g, " ").trim();
  if (!normalized || hasPrivacyJargon(normalized)) return fallback;
  return normalized;
}
