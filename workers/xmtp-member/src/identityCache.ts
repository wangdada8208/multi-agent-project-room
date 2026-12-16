import { isXmtpPeerAddress } from "./groupMembers.ts";

export const IDENTITY_CACHE_MAX_KEY_BYTES = 1024;
export const IDENTITY_CACHE_MAX_VALUE_BYTES = 1024;
export const IDENTITY_CACHE_MAX_TOTAL_BYTES = 256 * 1024;
export const IDENTITY_CACHE_MAX_ENTRIES = 4096;

const IDENTITY_CONTROL_TEXT_RE = /[\p{C}\p{Zl}\p{Zp}]/u;

function hasIdentityControlText(value: string): boolean {
  return IDENTITY_CONTROL_TEXT_RE.test(value);
}

function identityTextBytes(value: string): number {
  return Buffer.byteLength(value, "utf8");
}

/** 有界 LRU 身份缓存：只缓存成功解析结果，失败不毒化缓存；条目数与字节总量双封顶。 */
export class BoundedIdentityCache {
  private values = new Map<string, string>();
  private byteSize = 0;
  private readonly limit: number;

  constructor(limit = 512) {
    if (!Number.isSafeInteger(limit) || limit < 1) throw new Error("invalid_identity_cache_limit");
    if (limit > IDENTITY_CACHE_MAX_ENTRIES) throw new Error("invalid_identity_cache_limit");
    this.limit = limit;
  }

  get size(): number {
    return this.values.size;
  }

  private remove(inboxId: string): void {
    const value = this.values.get(inboxId);
    if (value === undefined) return;
    this.values.delete(inboxId);
    this.byteSize -= identityTextBytes(inboxId) + identityTextBytes(value);
  }

  async resolve(inboxId: string, lookup: (inboxId: string) => Promise<string>): Promise<string> {
    if (typeof inboxId !== "string" || !inboxId || hasIdentityControlText(inboxId)) return "";
    const hit = this.values.get(inboxId);
    if (hit !== undefined) {
      this.values.delete(inboxId);
      this.values.set(inboxId, hit);
      return hit;
    }
    const value = await lookup(inboxId);
    if (!value) return "";
    if (typeof value !== "string" || hasIdentityControlText(value)) return "";
    const keyBytes = identityTextBytes(inboxId);
    const valueBytes = identityTextBytes(value);
    if (keyBytes > IDENTITY_CACHE_MAX_KEY_BYTES || valueBytes > IDENTITY_CACHE_MAX_VALUE_BYTES) return value;
    const previousValue = this.values.get(inboxId);
    if (this.values.has(inboxId)) this.values.delete(inboxId);
    if (previousValue !== undefined) this.byteSize -= keyBytes + identityTextBytes(previousValue);
    this.values.set(inboxId, value);
    this.byteSize += keyBytes + valueBytes;
    while (this.values.size > this.limit) {
      const oldest = this.values.keys().next();
      if (oldest.done) break;
      const oldestValue = this.values.get(oldest.value);
      this.values.delete(oldest.value);
      if (oldestValue !== undefined) this.byteSize -= identityTextBytes(oldest.value) + identityTextBytes(oldestValue);
    }
    while (this.byteSize > IDENTITY_CACHE_MAX_TOTAL_BYTES) {
      const oldest = this.values.keys().next();
      if (oldest.done) break;
      this.remove(oldest.value);
    }
    return value;
  }

  async resolveXmtpAddress(inboxId: string, lookup: (inboxId: string) => Promise<unknown>): Promise<string> {
    const window = this.currentWindow();
    const resolved = await this.resolve(inboxId, async (id) => {
      const value = await lookup(id);
      if (window !== this.currentWindow()) return "";
      const address = typeof value === "string" ? value.toLowerCase() : "";
      return isXmtpPeerAddress(address) ? address : "";
    });
    return isXmtpPeerAddress(resolved) ? resolved : "";
  }

  private windowStart = 0;

  private currentWindow(): number {
    const time = performance.now();
    if (Number.isFinite(time) && time - this.windowStart >= IDENTITY_CACHE_TTL_MS) {
      this.windowStart = time;
      this.values.clear();
      this.byteSize = 0;
    }
    return this.windowStart;
  }
}

export const IDENTITY_CACHE_TTL_MS = 60_000;
