import type { RevocationStore } from "./revocations.ts";
import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";

export function parseAllowedSenders(raw: string | undefined): string[] {
  if (typeof raw !== "string") return [];
  return (raw || "")
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter((s) => /^0x[0-9a-f]{40}$/.test(s));
}

export function isAllowedSender(
  sender: string | undefined | null,
  allowed: string[]
): boolean {
  if (!sender) return false;
  if (typeof sender !== "string" || !Array.isArray(allowed)) return false;
  if (allowed.some((entry) => typeof entry === "string" && entry.toLowerCase() === sender.toLowerCase())) return true;
  return allowed.includes(sender.toLowerCase());
}

export interface GroupLike {
  id?: string;
  members?: () => Promise<unknown>;
}

/**
 * XMTP_ALLOW_GROUP_MEMBERS=1 时，同一加密群里的成员也算允许的发送者。
 * 成员列表按群缓存 ttlMs；缓存里没有该发送者时再拉一次新列表，
 * 覆盖「新成员刚进群就发消息」与「旧成员退群后继续发消息」两种情况。
 * members() 拉取失败时不缓存空结果，下一条消息会重试。
 */
const DEFAULT_MAX_GROUP_MEMBER_CACHE_GROUPS = 64;
const MAX_GROUP_ROSTER_MEMBERS = 4096;

function parseGroupMembers(list: unknown): Set<string> {
  const members = new Set<string>();
  if (!Array.isArray(list) || list.length === 0 || list.length > MAX_GROUP_ROSTER_MEMBERS) return members;
  let totalIdentifiers = 0;
  for (const member of list) {
    if (!member || typeof member !== "object" || !("accountIdentifiers" in member)
      || !Array.isArray(member.accountIdentifiers) || member.accountIdentifiers.length === 0) {
      return new Set<string>();
    }
    for (const identifier of member.accountIdentifiers) {
      totalIdentifiers += 1;
      if (totalIdentifiers > MAX_GROUP_ROSTER_MEMBERS) return new Set<string>();
      if (!identifier || typeof identifier !== "object" || !("identifier" in identifier)
        || typeof identifier.identifier !== "string"
        || !/^0x[0-9a-f]{40}$/.test(identifier.identifier.toLowerCase())) {
        return new Set<string>();
      }
      members.add(identifier.identifier.toLowerCase());
    }
  }
  return members;
}

export class GroupMemberCache {
  private readonly ttlMs: number;
  private readonly maxGroups: number;
  private readonly cache = new Map<string, { at: number; members: Set<string> }>();
  private readonly rosterExpiry = new WeakMap<Set<string>, number>();
  private readonly invalidations = new Map<string, number>();
  private readonly refreshVersions = new Map<string, object>();
  private invalidationFloor = 0;
  private nextEpoch = 0;

  constructor(ttlMs = 60_000, maxGroups = DEFAULT_MAX_GROUP_MEMBER_CACHE_GROUPS) {
    this.ttlMs = ttlMs;
    this.maxGroups = maxGroups;
    if (this.ttlMs > Number.MAX_SAFE_INTEGER) throw new Error("invalid_group_member_cache_ttl");
    if (!Number.isFinite(this.ttlMs) || this.ttlMs < 0) throw new Error("invalid_group_member_cache_ttl");
    if (!Number.isInteger(this.maxGroups) || this.maxGroups <= 0) throw new Error("invalid_group_member_cache_limit");
    if (!Number.isSafeInteger(this.maxGroups)) throw new Error("invalid_group_member_cache_limit");
  }

  epoch(groupId: string): number {
    return Math.max(this.invalidations.get(groupId) ?? 0, this.invalidationFloor);
  }

  async allows(sender: string, group: GroupLike, opts: { forceRefresh?: boolean } = {}): Promise<boolean> {
    if (typeof sender !== "string") return false;
    sender = sender.toLowerCase();
    if (typeof group?.members !== "function" || !group.id) return false;
    const key = group.id;
    let entry = this.cache.get(key);
    if (entry && performance.now() >= (this.rosterExpiry.get(entry.members) ?? 0)) {
      this.cache.delete(key);
      entry = undefined;
    }
    const staleSnapshot = entry && Date.now() - entry.at < this.ttlMs ? entry : undefined;
    if (!opts.forceRefresh && staleSnapshot?.members.has(sender)) return true;
    if (this.cache.get(key) === entry && !staleSnapshot) this.cache.delete(key);
    const fresh = await this.refresh(key, group, !opts.forceRefresh && staleSnapshot !== undefined);
    return fresh.has(sender);
  }

  invalidate(groupId: string): void {
    if (typeof groupId !== "string" || !groupId) return;
    this.invalidations.delete(groupId);
    this.invalidations.set(groupId, ++this.nextEpoch);
    while (this.invalidations.size > this.maxGroups) {
      const oldest = this.invalidations.entries().next().value as [string, number];
      this.invalidations.delete(oldest[0]);
      this.invalidationFloor = Math.max(this.invalidationFloor, oldest[1]);
    }
    this.cache.delete(groupId);
  }

  size(): number {
    return this.cache.size;
  }

  private async refresh(key: string, group: GroupLike, allowStaleOnFailure = true): Promise<Set<string>> {
    const version: { allowStaleOnFailure: boolean } = { allowStaleOnFailure };
    this.refreshVersions.set(key, version);
    try {
      return await this.refreshNow(key, group, version);
    } finally {
      if (this.refreshVersions.get(key) === version) this.refreshVersions.delete(key);
    }
  }

  private async refreshNow(key: string, group: GroupLike, version: object): Promise<Set<string>> {
    const gen = this.epoch(key);
    const stale = this.cache.get(key);
    const staleOk = (version as { allowStaleOnFailure?: boolean }).allowStaleOnFailure !== false;
    if (this.cache.has(key)) this.cache.delete(key);
    let members: Set<string>;
    try {
      members = parseGroupMembers(await group.members?.());
    } catch {
      // A failed refresh can retain an unexpired roster for a shorter grace period.
      if (staleOk && stale && this.epoch(key) === gen) {
        members = stale.members;
        const restored = this.restoreStaleOnFailure(key, stale, version);
        if (restored) return members;
      }
      return new Set<string>();
    }
    if (this.epoch(key) === gen) {
      if (this.refreshVersions.get(key) === version && members.size > 0) {
        this.cache.set(key, { at: Date.now(), members });
        this.rosterExpiry.set(members, performance.now() + this.ttlMs);
        while (this.cache.size > this.maxGroups) {
          this.cache.delete(this.cache.keys().next().value as string);
        }
      }
      if (this.refreshVersions.get(key) === version) return members;
    }
    return new Set<string>();
  }

  private restoreStaleOnFailure(key: string, stale: { at: number; members: Set<string> }, version: object) {
    if (Date.now() - stale.at >= this.ttlMs) return;
    if (this.refreshVersions.get(key) !== version) return;
    const expiry = this.rosterExpiry.get(stale.members) ?? 0;
    const monotonicNow = performance.now();
    if (monotonicNow >= expiry) return;
    const graceAt = Math.min(stale.at + this.ttlMs, Date.now() + this.ttlMs / 2) - this.ttlMs;
    this.rosterExpiry.set(stale.members, Math.min(expiry, monotonicNow + this.ttlMs / 2));
    this.cache.set(key, { at: graceAt, members: stale.members });
    while (this.cache.size > this.maxGroups) this.cache.delete(this.cache.keys().next().value as string);
    return true;
  }
}

export interface SenderAuthorizationDeps {
  allowedSenders: string[];
  allowGroupMembers: boolean;
  groupMembers: GroupMemberCache;
  revoked: Pick<RevocationStore, "has" | "remove">;
}

/** DM 不查群成员；群发送者必须已授权且当前仍在群内，撤销记录只作用于同一 conversation。 */
export async function isSenderAuthorized(
  input: { sender: string; isGroup: boolean | null | undefined; conversation: GroupLike },
  deps: SenderAuthorizationDeps
): Promise<boolean> {
  if (!input || typeof input !== "object" || !deps || typeof deps !== "object") return false;
  if (typeof input.sender !== "string") return false;
  if (typeof input.isGroup !== "boolean") return false;
  const sender = input.sender.toLowerCase();
  if (!/^0x[0-9a-f]{40}$/.test(sender)) return false;
  const explicitlyAllowed = isAllowedSender(sender, deps.allowedSenders);
  if (!input.isGroup) return explicitlyAllowed;
  if (!explicitlyAllowed && !deps.allowGroupMembers) return false;
  if (!explicitlyAllowed && deps.allowGroupMembers !== true) return false;
  if (!input.conversation || typeof input.conversation !== "object") return false;
  const conversationId = input.conversation.id;
  if (typeof conversationId !== "string" || conversationId.trim().length === 0) return false;
  if (HIDDEN_IDENTIFIER_RE.test(conversationId)) return false;

  const wasRevoked = deps.revoked.has(sender, conversationId);
  const epochBefore = deps.groupMembers.epoch(conversationId);
  const present = await deps.groupMembers.allows(sender, input.conversation, { forceRefresh: wasRevoked });
  if (!present) return false;
  if (deps.groupMembers.epoch(conversationId) !== epochBefore) return false;
  if (!wasRevoked) return true;
  try {
    await deps.revoked.remove(sender, conversationId);
    if (deps.groupMembers.epoch(conversationId) !== epochBefore) return false;
    return true;
  } catch {
    return false;
  }
}
