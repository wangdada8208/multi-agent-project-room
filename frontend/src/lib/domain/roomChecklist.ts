import type { DisplayMessage } from "./displayMessages";

export type RoomChecklistStatus = "doing" | "needs_review" | "done";

export interface RoomChecklistItem {
  id: string;
  title: string;
  assigneeLabel: string;
  status: RoomChecklistStatus;
  createdAt: string;
  updatedAt: string;
}

export interface RoomChecklistDraft {
  title: string;
  assigneeLabel: string;
}

const STATUS_ORDER: Record<RoomChecklistStatus, number> = {
  doing: 0,
  needs_review: 1,
  done: 2,
};

export const roomChecklistStatusLabel: Record<RoomChecklistStatus, string> = {
  doing: "进行中",
  needs_review: "等你验收",
  done: "已通过",
};

export function nextRoomChecklistStatus(status: RoomChecklistStatus): RoomChecklistStatus {
  switch (status) {
    case "doing": return "needs_review";
    case "needs_review": return "done";
    case "done": return "doing";
  }
}

export function roomChecklistActionLabel(status: RoomChecklistStatus): string {
  switch (status) {
    case "doing": return "送去验收";
    case "needs_review": return "通过验收";
    case "done": return "重新打开";
  }
}

export function sortRoomChecklistItems(items: readonly RoomChecklistItem[]): RoomChecklistItem[] {
  return [...items].sort((left, right) => {
    const statusDelta = STATUS_ORDER[left.status] - STATUS_ORDER[right.status];
    if (statusDelta !== 0) return statusDelta;
    return Date.parse(right.updatedAt) - Date.parse(left.updatedAt);
  });
}

function firstMeaningfulLine(content: string): string {
  return content
    .split(/\r?\n/u)
    .map((line) => line.trim())
    .find(Boolean) ?? "";
}

function conciseTitle(line: string): string {
  const withoutListMarker = line.replace(/^(?:#+\s*|>\s*|[-*+]\s+|\d+[.)]\s*)/u, "");
  const collapsed = withoutListMarker.replace(/\s+/gu, " ").trim();
  return collapsed.slice(0, 96) || "这条消息";
}

function leadingMention(title: string): string {
  return title.match(/^@([^\s@，。,.:：]+)/u)?.[1] ?? "";
}

export function checklistDraftFromMessage(message: Pick<DisplayMessage, "content" | "sender_name" | "sender_id">): RoomChecklistDraft {
  const title = conciseTitle(firstMeaningfulLine(message.content));
  const mentioned = leadingMention(title);
  const sender = message.sender_name?.trim() || message.sender_id.slice(0, 8) || "我";
  return {
    title,
    assigneeLabel: mentioned || sender,
  };
}

export function normalizeChecklistTitle(title: string): string {
  return title.replace(/\s+/gu, " ").trim().slice(0, 96);
}
