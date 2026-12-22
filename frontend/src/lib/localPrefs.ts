// 本地加密偏好（Wave 121C §1.0）：钉住 / 稍后再看 / 标未读 / 安静 / 恢复演练状态统一走本模块。
// - 加密原语与 encryptedDrafts 同源（HKDF 派生 AES-GCM），独立命名空间 mapr-localprefs-v1:，
//   通过 draft scope 偏移让密文与草稿完全隔离、互不可见。
// - 只存 id / 时间戳 / 枚举种类，禁止消息正文、摘录、房名；摘录在渲染时从已解密消息按 id 现取。
// - 未解锁（无 key material）时读取返回 []，调用方必须渲染「需要先解锁」占位，绝不抛错、绝不泄漏内容。

import { openSecureText, secureTextStorage } from "./secureLocalText";
import {
  hasControlCharacters,
  isSafeNonNegativeInteger,
  isSafePlainRecord,
  parseSafeJsonValue,
  safeStorageKey,
  safeStorageLength,
  safeStorageRemoveItem,
  stableCompareStrings,
} from "../domain/e2eeStorageAndTriageInvariants";

export type LocalPrefKind = "pin" | "later" | "unread" | "quiet" | "recovery" | "checked" | "homePin" | "done";

export interface LocalPrefRecord {
  v: 1;
  kind: LocalPrefKind;
  roomId: string;
  messageId?: string;
  dueAt?: number;
  at: number;
}

export interface LocalPrefScope {
  roomId: string;
  identityAddress: string;
}

const PREF_KEY_PREFIX = "mapr-localprefs-v1";
const PREF_SCOPE_SUFFIX = "-localprefs";
const LOCAL_PREFS_CHANGED_EVENT = "parlor:local-prefs-changed";
const MAX_RECORDS = 200;
const FORBIDDEN_KEYS = new Set(["body", "text", "excerpt", "content", "roomName", "name", "title"]);

type PrefStorage = Pick<Storage, "getItem" | "setItem" | "removeItem" | "key" | "length">;

function prefStorage(storage?: PrefStorage): PrefStorage | undefined {
  if (storage) return storage;
  try {
    return globalThis.localStorage;
  } catch {
    return undefined;
  }
}

export function localPrefStorageKey(scope: LocalPrefScope): string {
  return `${PREF_KEY_PREFIX}:${scope.roomId}:${scope.identityAddress.toLowerCase()}`;
}

function prefDraftScope(scope: LocalPrefScope): { roomId: string; identityAddress: string } {
  return { roomId: `${scope.roomId}${PREF_SCOPE_SUFFIX}`, identityAddress: scope.identityAddress };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return isSafePlainRecord(value);
}

function isKind(value: unknown): value is LocalPrefKind {
  return value === "pin" || value === "later" || value === "unread" || value === "quiet"
    || value === "recovery" || value === "checked" || value === "homePin" || value === "done";
}

function cleanId(value: unknown): string | null {
  if (typeof value !== "string" || hasControlCharacters(value, false)) return null;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 160) return null;
  return trimmed;
}

function cleanRecord(value: unknown): LocalPrefRecord | null {
  if (!isRecord(value)) return null;
  for (const key of Object.keys(value)) {
    if (FORBIDDEN_KEYS.has(key)) return null;
  }
  if (value.v !== 1 || !isKind(value.kind)) return null;
  const roomId = cleanId(value.roomId);
  if (!roomId) return null;
  if (typeof value.at !== "number" || !Number.isSafeInteger(value.at) || value.at < 0) return null;
  const record: LocalPrefRecord = { v: 1, kind: value.kind, roomId, at: value.at };
  if (value.messageId !== undefined) {
    const messageId = cleanId(value.messageId);
    if (!messageId) return null;
    record.messageId = messageId;
  }
  if (value.dueAt !== undefined) {
    if (typeof value.dueAt !== "number" || !Number.isSafeInteger(value.dueAt) || value.dueAt < 0) return null;
    if (!isSafeNonNegativeInteger(value.dueAt)) return null;
    record.dueAt = value.dueAt;
  }
  return record;
}

/**
 * 归一化偏好集合：钉住每房至多一条（后写胜出）、稍后按到期时间升序、其余按写入时间升序，
 * 并截断到上限防止本机存储被写爆。任何含正文字段的记录整条丢弃。
 */
export function parseLocalPrefs(raw: string): LocalPrefRecord[] {
  const safeParsed = parseSafeJsonValue(raw, 8);
  if (!safeParsed.ok) return [];
  const parsed = safeParsed.value;
  if (!Array.isArray(parsed)) return [];
  const cleaned = parsed.map(cleanRecord).filter((r): r is LocalPrefRecord => r !== null);
  const byKey = new Map<string, LocalPrefRecord>();
  for (const record of cleaned) {
    const key = record.kind === "pin" || record.kind === "homePin" || record.kind === "quiet" || record.kind === "recovery"
      ? `${record.kind}:${record.roomId}`
      : `${record.kind}:${record.roomId}:${record.messageId ?? ""}`;
    byKey.set(key, record);
  }
  const records = [...byKey.values()];
  records.sort((a, b) => {
    if (a.kind === "later" && b.kind === "later") return (a.dueAt ?? 0) - (b.dueAt ?? 0) || a.at - b.at;
    return a.at - b.at || stableCompareStrings(a.roomId, b.roomId) || stableCompareStrings(a.messageId ?? "", b.messageId ?? "");
  });
  return records.slice(-MAX_RECORDS);
}

export function serializeLocalPrefs(records: readonly LocalPrefRecord[]): string {
  return JSON.stringify(parseLocalPrefs(JSON.stringify(records)));
}

function broadcastLocalPrefsChanged(scope: LocalPrefScope): void {
  try {
    window.dispatchEvent(new CustomEvent(LOCAL_PREFS_CHANGED_EVENT, { detail: { roomId: scope.roomId } }));
  } catch {
    // 无窗口环境（测试/SSR）静默。
  }
}

export async function putLocalPref(
  scope: LocalPrefScope,
  material: string | null,
  records: readonly LocalPrefRecord[],
  storage?: PrefStorage,
): Promise<void> {
  const target = prefStorage(storage);
  if (!material || !target) return;
  const serialized = serializeLocalPrefs(records);
  const draft = openSecureText(prefDraftScope(scope), material, { keyPrefix: "mapr-draft-v1", generation: 0, storage: target });
  if (!draft) return;
  try {
    draft.save(serialized === "[]" ? "" : serialized);
  } finally {
    draft.close();
  }
  broadcastLocalPrefsChanged(scope);
}

export async function getLocalPrefs(
  scope: LocalPrefScope,
  material: string | null,
  storage?: PrefStorage,
): Promise<LocalPrefRecord[]> {
  const target = prefStorage(storage);
  if (!material || !target) return [];
  const draft = openSecureText(prefDraftScope(scope), material, { keyPrefix: "mapr-draft-v1", generation: 0, storage: target });
  if (!draft) return [];
  try {
    const text = draft.text;
    return text ? parseLocalPrefs(text) : [];
  } catch {
    return [];
  } finally {
    draft.close();
  }
}

export function clearLocalPref(scope: LocalPrefScope, storage?: PrefStorage): void {
  const target = prefStorage(storage);
  if (!target) return;
  const baseKey = localPrefStorageKey(scope);
  try {
    const prefix = `${baseKey}:revision:`;
    // encryptedDrafts 使用 mapr-draft-v1 前缀的派生键（roomId 带后缀），这里按实际写入前缀清理。
    const draftBase = `mapr-draft-v1:${scope.roomId}${PREF_SCOPE_SUFFIX}:${scope.identityAddress.toLowerCase()}`;
    const draftPrefix = `${draftBase}:revision:`;
    const keys: string[] = [];
    const total = safeStorageLength(target);
    for (let index = 0; index < total; index += 1) {
      const key = safeStorageKey(target, index);
      if (key && (key === draftBase || key.startsWith(draftPrefix) || key === baseKey || key.startsWith(prefix))) keys.push(key);
    }
    for (const key of keys) safeStorageRemoveItem(target, key);
  } catch {
    // 存储不可用时静默。
  }
  broadcastLocalPrefsChanged(scope);
}

export { LOCAL_PREFS_CHANGED_EVENT };
