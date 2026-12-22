import type { DisplayMessage } from "./displayMessages";
import {
  isSafeNonNegativeInteger,
  isSafePlainRecord,
  parseFiniteTimestampMs,
  stableCompareStrings,
  stripControlCharacters,
} from "../../domain/e2eeStorageAndTriageInvariants";

export type RoomChecklistStatus = "doing" | "needs_review" | "done";
export type SharedRoomChecklistStatus = "open" | "review" | "done";

export interface RoomChecklistItem {
  id: string;
  title: string;
  assigneeLabel: string;
  status: RoomChecklistStatus;
  createdAt: string;
  updatedAt: string;
  version?: number;
  actor?: string;
  sourceMessageId?: string | null;
  origin?: "shared" | "local";
}

export interface RoomChecklistDraft {
  title: string;
  assigneeLabel: string;
  sourceMessageId?: string | null;
}

export interface RoomChecklistEvent {
  v: 1;
  kind: "room-checklist-item";
  roomId: string;
  eventId: string;
  itemId: string;
  sourceMessageId: string | null;
  title: string;
  assignee: string;
  status: SharedRoomChecklistStatus;
  actor: string;
  version: number;
  createdAt: string;
  updatedAt: string;
  deleted: boolean;
}

export const ROOM_CHECKLIST_EVENT_PREFIX = "MAPRC1|";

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
    const rightMs = parseFiniteTimestampMs(right.updatedAt);
    const leftMs = parseFiniteTimestampMs(left.updatedAt);
    if (rightMs !== leftMs) return rightMs - leftMs;
    return Date.parse(right.updatedAt) - Date.parse(left.updatedAt) || left.id.localeCompare(right.id);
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

export function checklistDraftFromMessage(message: Pick<DisplayMessage, "content" | "sender_name" | "sender_id"> & { id?: string }): RoomChecklistDraft {
  const title = conciseTitle(firstMeaningfulLine(message.content));
  const mentioned = leadingMention(title);
  const sender = message.sender_name?.trim() || message.sender_id.slice(0, 8) || "我";
  return {
    title,
    assigneeLabel: mentioned || sender,
    ...(typeof message.id === "string" && message.id ? { sourceMessageId: message.id } : {}),
  };
}

export function normalizeChecklistTitle(title: string): string {
  return stripControlCharacters(title, false).replace(/\s+/gu, " ").trim().slice(0, 96);
}

function checklistActor(actor: string): string {
  return stripControlCharacters(actor, false).replace(/\s+/gu, " ").trim().slice(0, 80) || "房间成员";
}

function checklistAssignee(assignee: string): string {
  return stripControlCharacters(assignee, false).replace(/\s+/gu, " ").trim().slice(0, 40) || "我";
}

export function sharedStatusForChecklistStatus(status: RoomChecklistStatus): SharedRoomChecklistStatus {
  switch (status) {
    case "doing": return "open";
    case "needs_review": return "review";
    case "done": return "done";
  }
}

export function checklistStatusForSharedStatus(status: SharedRoomChecklistStatus): RoomChecklistStatus {
  switch (status) {
    case "open": return "doing";
    case "review": return "needs_review";
    case "done": return "done";
  }
}

function validIso(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}

function boundedText(value: unknown, maxLength: number, allowEmpty = false): value is string {
  return typeof value === "string" && (allowEmpty || value.trim().length > 0) && value.length <= maxLength;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return isSafePlainRecord(value) ? value : null;
}

export function parseRoomChecklistEvent(value: unknown): RoomChecklistEvent | null {
  const record = asRecord(value);
  if (!record) return null;
  if (record.v !== 1 || record.kind !== "room-checklist-item") return null;
  if (!boundedText(record.roomId, 128)) return null;
  if (!boundedText(record.eventId, 96)) return null;
  if (!boundedText(record.itemId, 128)) return null;
  if (record.sourceMessageId !== null && !boundedText(record.sourceMessageId, 160)) return null;
  if (!boundedText(record.title, 96)) return null;
  if (!boundedText(record.assignee, 40)) return null;
  if (record.status !== "open" && record.status !== "review" && record.status !== "done") return null;
  if (!boundedText(record.actor, 80)) return null;
  if (!isSafeNonNegativeInteger(record.version)) return null;
  if (typeof record.version !== "number" || !Number.isSafeInteger(record.version) || record.version < 1 || record.version > 1_000_000) return null;
  if (!validIso(record.createdAt) || !validIso(record.updatedAt)) return null;
  if (typeof record.deleted !== "boolean") return null;
  return {
    v: 1,
    kind: "room-checklist-item",
    roomId: record.roomId,
    eventId: record.eventId,
    itemId: record.itemId,
    sourceMessageId: typeof record.sourceMessageId === "string" ? record.sourceMessageId : null,
    title: normalizeChecklistTitle(record.title),
    assignee: checklistAssignee(record.assignee),
    status: record.status,
    actor: checklistActor(record.actor),
    version: record.version,
    createdAt: new Date(record.createdAt).toISOString(),
    updatedAt: new Date(record.updatedAt).toISOString(),
    deleted: record.deleted,
  };
}

export function serializeRoomChecklistEvent(event: RoomChecklistEvent): string {
  const checked = parseRoomChecklistEvent(event);
  if (!checked) throw new Error("invalid room checklist event");
  return `${ROOM_CHECKLIST_EVENT_PREFIX}${JSON.stringify(checked)}`;
}

export function parseRoomChecklistEventEnvelope(text: string): RoomChecklistEvent | null {
  if (!text.startsWith(ROOM_CHECKLIST_EVENT_PREFIX) || text.length > 8192) return null;
  try {
    return parseRoomChecklistEvent(JSON.parse(text.slice(ROOM_CHECKLIST_EVENT_PREFIX.length)));
  } catch {
    return null;
  }
}

export interface RoomChecklistEventProvenance {
  physicalGroupId?: string | null;
  senderInboxId?: string | null;
}

export function bindRoomChecklistEvent(
  event: RoomChecklistEvent,
  provenance: RoomChecklistEventProvenance,
  expected: { roomId: string; xmtpGroupId: string | null | undefined },
): RoomChecklistEvent | null {
  const physicalGroupId = typeof provenance.physicalGroupId === "string" ? provenance.physicalGroupId.trim() : "";
  const expectedGroupId = typeof expected.xmtpGroupId === "string" ? expected.xmtpGroupId.trim() : "";
  const senderInboxId = typeof provenance.senderInboxId === "string" ? provenance.senderInboxId.trim() : "";
  if (!expected.roomId || event.roomId !== expected.roomId) return null;
  if (!physicalGroupId || !expectedGroupId || physicalGroupId !== expectedGroupId) return null;
  if (!senderInboxId || senderInboxId.length > 80 || /\s/u.test(senderInboxId)) return null;
  return { ...event, actor: checklistActor(senderInboxId) };
}

export function compareRoomChecklistEvents(left: RoomChecklistEvent, right: RoomChecklistEvent): number {
  if (left.version !== right.version) return left.version - right.version;
  const timeDelta = parseFiniteTimestampMs(left.updatedAt) - parseFiniteTimestampMs(right.updatedAt);
  if (timeDelta !== 0) return timeDelta;
  return stableCompareStrings(left.eventId, right.eventId);
}

export function upsertRoomChecklistEvent(winners: ReadonlyMap<string, RoomChecklistEvent>, event: RoomChecklistEvent): {
  winners: Map<string, RoomChecklistEvent>;
  changed: boolean;
} {
  const next = new Map(winners);
  const previous = next.get(event.itemId);
  if (previous?.eventId === event.eventId) return { winners: next, changed: false };
  if (!previous || compareRoomChecklistEvents(previous, event) < 0) {
    next.set(event.itemId, event);
    return { winners: next, changed: true };
  }
  return { winners: next, changed: false };
}

export function mergeRoomChecklistEvents(events: readonly RoomChecklistEvent[]): Map<string, RoomChecklistEvent> {
  let winners = new Map<string, RoomChecklistEvent>();
  for (const event of events) winners = upsertRoomChecklistEvent(winners, event).winners;
  return winners;
}

export function checklistItemFromEvent(event: RoomChecklistEvent): RoomChecklistItem {
  return {
    id: event.itemId,
    title: event.title,
    assigneeLabel: event.assignee,
    status: checklistStatusForSharedStatus(event.status),
    createdAt: event.createdAt,
    updatedAt: event.updatedAt,
    version: event.version,
    actor: event.actor,
    sourceMessageId: event.sourceMessageId,
    origin: "shared",
  };
}

export function materializeRoomChecklistItems(winners: ReadonlyMap<string, RoomChecklistEvent>): RoomChecklistItem[] {
  return [...winners.values()]
    .filter((event) => !event.deleted)
    .map(checklistItemFromEvent);
}

export function eventForChecklistItem(input: {
  item: RoomChecklistItem;
  roomId: string;
  eventId: string;
  actor: string;
  updatedAt?: string;
  deleted?: boolean;
  version?: number;
}): RoomChecklistEvent {
  const now = input.updatedAt ?? new Date().toISOString();
  const event = {
    v: 1,
    kind: "room-checklist-item",
    roomId: input.roomId,
    eventId: input.eventId,
    itemId: input.item.id,
    sourceMessageId: input.item.sourceMessageId ?? null,
    title: normalizeChecklistTitle(input.item.title),
    assignee: checklistAssignee(input.item.assigneeLabel),
    status: sharedStatusForChecklistStatus(input.item.status),
    actor: checklistActor(input.actor),
    version: input.version ?? input.item.version ?? 1,
    createdAt: input.item.createdAt,
    updatedAt: now,
    deleted: input.deleted ?? false,
  } satisfies RoomChecklistEvent;
  const checked = parseRoomChecklistEvent(event);
  if (!checked) throw new Error("invalid room checklist event");
  return checked;
}
