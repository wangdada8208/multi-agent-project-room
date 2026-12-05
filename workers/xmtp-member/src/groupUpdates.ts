/** XMTP group-update 是不可信输入；只按精确 inboxId 识别本机是否被移除。 */
export function isSelfRemovalUpdate(content: unknown, selfInboxId: string): boolean {
  if (!content || typeof content !== "object" || !selfInboxId) return false;
  const removed = (content as { removedInboxes?: unknown }).removedInboxes;
  if (!Array.isArray(removed)) return false;
  return removed.some((entry) =>
    Boolean(entry && typeof entry === "object" && (entry as { inboxId?: unknown }).inboxId === selfInboxId)
  );
}
