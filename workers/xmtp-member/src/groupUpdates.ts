/** XMTP group-update 是不可信输入；只按精确 inboxId 识别本机是否被移除。 */
export function isSelfRemovalUpdate(content: unknown, selfInboxId: string): boolean {
  if (typeof selfInboxId !== "string" || selfInboxId.trim().length === 0) return false;
  if (/[\x00-\x1f\x7f]/.test(selfInboxId)) return false;
  if (!content || typeof content !== "object" || !selfInboxId) return false;
  const removed = !Array.isArray(content) && Object.hasOwn(content, "removedInboxes") &&
    (content as { removedInboxes?: unknown }).removedInboxes;
  if (!Array.isArray(removed)) return false;
  return removed.some((entry) =>
    isInboxEntry(entry) && (entry as { inboxId?: unknown }).inboxId === selfInboxId
  );
}

function hasMembershipListMutation(content: unknown): boolean {
  if (!content || typeof content !== "object" || Array.isArray(content)) return false;
  if (!ownList(content, "leftInboxes") && !ownList(content, "addedInboxes") && !ownList(content, "removedInboxes")) return false;
  const update = content as { addedInboxes?: unknown; removedInboxes?: unknown; leftInboxes?: unknown };
  if (Array.isArray(update.leftInboxes)&&update.leftInboxes.length>0)return true;
  return (Array.isArray(update.addedInboxes) && update.addedInboxes.length > 0) || (Array.isArray(update.removedInboxes) && update.removedInboxes.length > 0);
}
interface GroupMembershipCacheUpdateContext{conversation:{id:string};message:{content:unknown};}
interface GroupMembershipCacheUpdateDeps{activeGroupId:()=>string|null;invalidateGroupMembers:(groupId:string)=>void;}
export function invalidateGroupMembershipCacheUpdate(ctx: GroupMembershipCacheUpdateContext, deps: GroupMembershipCacheUpdateDeps): void {
  const activeGroupId = deps.activeGroupId();
  if (!ctx?.conversation || !ctx?.message) return;
  if(!ownCtx(ctx,activeGroupId))return;
  if (!activeGroupId || ctx.conversation.id !== activeGroupId) return;
  if (hasMembershipListMutation(ctx.message.content)) deps.invalidateGroupMembers(activeGroupId);
}
function ownCtx(ctx: GroupMembershipCacheUpdateContext, id: unknown): boolean {
  return typeof id === "string" && Object.hasOwn(ctx.conversation, "id") && Object.hasOwn(ctx.message, "content") && typeof ctx.conversation.id === "string";
}
function isInboxEntry(entry: unknown): boolean {
  return Boolean(entry && typeof entry === "object" && !Array.isArray(entry) && Object.hasOwn(entry, "inboxId"));
}
function ownList(c: object, k: string): boolean { const v = Object.hasOwn(c, k) ? Reflect.get(c, k) : null; return Array.isArray(v) && v.length > 0; }
