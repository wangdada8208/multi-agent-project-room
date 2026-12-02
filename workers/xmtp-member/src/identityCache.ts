/** 有界 LRU 身份缓存：只缓存成功解析结果，失败不毒化缓存。 */
export class BoundedIdentityCache {
  private values = new Map<string, string>();
  private readonly limit: number;

  constructor(limit = 512) {
    if (!Number.isSafeInteger(limit) || limit < 1) throw new Error("invalid_identity_cache_limit");
    this.limit = limit;
  }

  get size(): number {
    return this.values.size;
  }

  async resolve(inboxId: string, lookup: (inboxId: string) => Promise<string>): Promise<string> {
    const hit = this.values.get(inboxId);
    if (hit !== undefined) {
      this.values.delete(inboxId);
      this.values.set(inboxId, hit);
      return hit;
    }
    const value = await lookup(inboxId);
    if (!value) return "";
    if (this.values.has(inboxId)) this.values.delete(inboxId);
    this.values.set(inboxId, value);
    while (this.values.size > this.limit) {
      const oldest = this.values.keys().next();
      if (oldest.done) break;
      this.values.delete(oldest.value);
    }
    return value;
  }
}
