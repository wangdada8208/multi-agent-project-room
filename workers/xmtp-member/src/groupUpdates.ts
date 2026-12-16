/** XMTP group-update 是不可信输入；只按精确 inboxId 识别本机是否被移除。 */
export function isSelfRemovalUpdate(content: unknown, selfInboxId: string): boolean {
  if (!content || typeof content !== "object" || !selfInboxId) return false;
  const removed = !Array.isArray(content) && Object.hasOwn(content, "removedInboxes") &&
    (content as { removedInboxes?: unknown }).removedInboxes;
  if (!Array.isArray(removed)) return false;
  return removed.some((entry) =>
    isInboxEntry(entry) && (entry as { inboxId?: unknown }).inboxId === selfInboxId
  );
}

function hasMembershipListMutation(content: unknown): boolean {
  if (!content || typeof content !== "object") return false;
  const update = content as { addedInboxes?: unknown; removedInboxes?: unknown; leftInboxes?: unknown };
  if (Array.isArray(update.leftInboxes) && update.leftInboxes.length > 0) return true;
  return (Array.isArray(update.addedInboxes) && update.addedInboxes.length > 0)
    || (Array.isArray(update.removedInboxes) && update.removedInboxes.length > 0);
}

interface GroupMembershipCacheUpdateContext {
  conversation: { id: string };
  message: { content: unknown };
}

interface GroupMembershipCacheUpdateDeps {
  activeGroupId: () => string | null;
  invalidateGroupMembers: (groupId: string) => void;
}

/** 当前物理群的成员增减先让授权缓存过期；其他群的更新不得误清本群缓存。 */
export function invalidateGroupMembershipCacheUpdate(
  ctx: GroupMembershipCacheUpdateContext,
  deps: GroupMembershipCacheUpdateDeps,
): void {
  const activeGroupId = deps.activeGroupId();
  if (!activeGroupId || ctx.conversation.id !== activeGroupId) return;
  if (hasMembershipListMutation(ctx.message.content)) deps.invalidateGroupMembers(activeGroupId);
}
function isInboxEntry(entry: unknown): boolean {
  return Boolean(entry && typeof entry === "object" && !Array.isArray(entry) && Object.hasOwn(entry, "inboxId"));
}
