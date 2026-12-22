import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import type {
  HomePendingRedemption,
  HomeRoomSummary,
  HomeSeatWorkState,
  HomeSummaryResponse,
  HomeSummaryRoom,
} from "./api";
import type { SeatView } from "../hubContracts.generated";
import type { HubSeatView } from "./localHelper";
import type { PresenceParticipant } from "../types/chat";
import {
  draftStorageKey,
  openEncryptedDraft,
  retireUnencryptedDraftIdentity,
  unencryptedDraftKeyMaterialForIdentity,
} from "./encryptedDrafts";
import { buildWorkspaceAttention, type AttentionItemVm } from "./domain/attentionQueue";
import {
  filterMentionCandidates,
  mentionCandidatesFrom,
  parseMentionQuery,
  type MentionCandidate,
} from "./domain/mentions";
import {
  checklistDraftFromMessage,
  materializeRoomChecklistItems,
  mergeRoomChecklistEvents,
  parseRoomChecklistEvent,
  parseRoomChecklistEventEnvelope,
  serializeRoomChecklistEvent,
  sortRoomChecklistItems,
  type RoomChecklistEvent,
  type RoomChecklistItem,
  type RoomChecklistStatus,
} from "./domain/roomChecklist";
import { searchXmtpHistory, type XmtpSearchEntry } from "./xmtpSearch";
import {
  ethAddress,
  isoDate,
  memoryStorage,
  printableUnicodeText,
  PROPERTY_RUNS,
  propertySeed,
  unicodeText,
} from "../__properties__/propertyTestUtils";

const longGraphemeText = fc.string({ unit: "grapheme", minLength: 80, maxLength: 180 });
const fuzzyText = (minLength = 0, maxLength = 48) => fc.oneof(
  printableUnicodeText(minLength, maxLength),
  unicodeText(minLength, maxLength),
  longGraphemeText,
  fc.constantFrom(
    "😀😃😄😁😆 🧑‍💻👨‍👩‍👧‍👦",
    "e\u0301 cafe\u0301 中文と日本語한국어",
    "@全体 @助手 🚀\n第二行\t缩进",
    " ".repeat(24),
    "x".repeat(160),
  ),
);
const compactId = fc.stringMatching(/^[A-Za-z0-9_-]{1,16}$/u);
const nullableIsoOrNoise = fc.oneof(
  isoDate(),
  fc.constant(null),
  printableUnicodeText(0, 24),
  fc.constant("not-a-date"),
  fc.constant("9999-99-99T99:99:99.999Z"),
);
const validIsoOutOfOrder = fc.integer({
  min: Date.parse("2024-01-01T00:00:00.000Z"),
  max: Date.parse("2028-12-31T23:59:59.999Z"),
}).map((ms) => new Date(ms).toISOString());

// ---------------------------------------------------------------------------
// encryptedDrafts: model-based multi-tab / multi-account / multi-room fuzzing
// ---------------------------------------------------------------------------

type MemoryStorage = ReturnType<typeof memoryStorage>;
type DraftHandle = NonNullable<ReturnType<typeof openEncryptedDraft>>;

type DraftCorruptionMode =
  | "not-json"
  | "wrong-shape"
  | "missing-generation"
  | "negative-generation"
  | "fractional-generation"
  | "string-generation"
  | "older-generation"
  | "future-generation"
  | "flip-iv"
  | "flip-ciphertext";

type DraftAction =
  | { kind: "open"; scope: number; tab: number }
  | { kind: "save"; scope: number; tab: number; text: string }
  | { kind: "clear"; scope: number; tab: number }
  | { kind: "close"; scope: number; tab: number }
  | { kind: "retire"; identity: number }
  | { kind: "corrupt-record"; key: number; mode: DraftCorruptionMode }
  | { kind: "corrupt-counter"; identity: number; mode: "lower" | "invalid" | "ahead"; noise: string };

interface DraftScopeModel {
  roomIndex: number;
  identityIndex: number;
  roomId: string;
  identityAddress: string;
}

interface RevisionMeta {
  scopeIndex: number;
  identityIndex: number;
  roomIndex: number;
  text: string;
  writeGeneration: number;
  originalRaw: string;
  wellFormed: boolean;
  ciphertextIntact: boolean;
}

interface DraftActor {
  handle: DraftHandle;
  scopeIndex: number;
  generation: number;
  observed: Map<string, string>;
  lastText: string;
}

const draftActionArb: fc.Arbitrary<DraftAction> = fc.oneof(
  fc.record({ scope: fc.integer({ min: 0, max: 15 }), tab: fc.integer({ min: 0, max: 5 }) })
    .map((value): DraftAction => ({ kind: "open", ...value })),
  fc.record({ scope: fc.integer({ min: 0, max: 15 }), tab: fc.integer({ min: 0, max: 5 }) })
    .map((value): DraftAction => ({ kind: "open", ...value })),
  fc.record({
    scope: fc.integer({ min: 0, max: 15 }),
    tab: fc.integer({ min: 0, max: 5 }),
    text: fuzzyText(0, 48),
  }).map((value): DraftAction => ({ kind: "save", ...value })),
  fc.record({
    scope: fc.integer({ min: 0, max: 15 }),
    tab: fc.integer({ min: 0, max: 5 }),
    text: fuzzyText(1, 48),
  }).map((value): DraftAction => ({ kind: "save", ...value })),
  fc.record({ scope: fc.integer({ min: 0, max: 15 }), tab: fc.integer({ min: 0, max: 5 }) })
    .map((value): DraftAction => ({ kind: "clear", ...value })),
  fc.record({ scope: fc.integer({ min: 0, max: 15 }), tab: fc.integer({ min: 0, max: 5 }) })
    .map((value): DraftAction => ({ kind: "close", ...value })),
  fc.integer({ min: 0, max: 5 }).map((identity): DraftAction => ({ kind: "retire", identity })),
  fc.integer({ min: 0, max: 5 }).map((identity): DraftAction => ({ kind: "retire", identity })),
  fc.record({
    key: fc.integer({ min: 0, max: 199 }),
    mode: fc.constantFrom<DraftCorruptionMode>(
      "not-json",
      "wrong-shape",
      "missing-generation",
      "negative-generation",
      "fractional-generation",
      "string-generation",
      "older-generation",
      "future-generation",
      "flip-iv",
      "flip-ciphertext",
    ),
  }).map((value): DraftAction => ({ kind: "corrupt-record", ...value })),
  fc.record({
    key: fc.integer({ min: 0, max: 199 }),
    mode: fc.constantFrom<DraftCorruptionMode>(
      "missing-generation",
      "negative-generation",
      "fractional-generation",
      "string-generation",
      "older-generation",
      "future-generation",
    ),
  }).map((value): DraftAction => ({ kind: "corrupt-record", ...value })),
  fc.record({
    identity: fc.integer({ min: 0, max: 5 }),
    mode: fc.constantFrom("lower" as const, "invalid" as const, "ahead" as const),
    noise: printableUnicodeText(0, 12).map((value) => `invalid-generation-${value}`),
  }).map((value): DraftAction => ({ kind: "corrupt-counter", ...value })),
);

function keysForDraftScope(storage: MemoryStorage, scope: { roomId: string; identityAddress: string }): string[] {
  const baseKey = draftStorageKey(scope);
  return [...storage.map.keys()]
    .filter((key) => key === baseKey || key.startsWith(`${baseKey}:revision:`))
    .sort();
}

function draftRecordGenerationForModel(raw: string): number | null {
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return null;
    if (!("g" in parsed)) return 0;
    return typeof parsed.g === "number" && Number.isSafeInteger(parsed.g) && parsed.g >= 0 ? parsed.g : null;
  } catch {
    return null;
  }
}

function flipHexDigit(hex: string): string {
  if (!hex.startsWith("0x") || hex.length <= 3) return `${hex}00`;
  const index = hex.length - 1;
  const digit = hex[index];
  const replacement = digit === "0" ? "1" : "0";
  return `${hex.slice(0, index)}${replacement}`;
}

function corruptDraftPayload(raw: string, mode: DraftCorruptionMode, writeGeneration: number, currentGeneration: number): string {
  if (mode === "not-json") return "{not-json";
  if (mode === "wrong-shape") return JSON.stringify({ v: 2, g: currentGeneration, iv: false, ct: null });
  const parsed = JSON.parse(raw) as Record<string, unknown>;
  const next: Record<string, unknown> = { ...parsed };
  if (mode === "missing-generation") delete next.g;
  if (mode === "negative-generation") next.g = -1;
  if (mode === "fractional-generation") next.g = 0.5;
  if (mode === "string-generation") next.g = String(currentGeneration);
  if (mode === "older-generation") next.g = Math.max(0, writeGeneration - 1);
  if (mode === "future-generation") next.g = currentGeneration + 1;
  if (mode === "flip-iv" && typeof next.iv === "string") next.iv = flipHexDigit(next.iv);
  if (mode === "flip-ciphertext" && typeof next.ct === "string") next.ct = flipHexDigit(next.ct);
  return JSON.stringify(next);
}

function corruptionKeepsShape(mode: DraftCorruptionMode): boolean {
  return mode === "missing-generation"
    || mode === "older-generation"
    || mode === "future-generation"
    || mode === "flip-iv"
    || mode === "flip-ciphertext";
}

function draftGenerationCounterKey(identityAddress: string): string {
  return `mapr-draft-generation-v1:${encodeURIComponent(identityAddress.toLowerCase())}`;
}

// ---------------------------------------------------------------------------
// attentionQueue fixtures and ordering model
// ---------------------------------------------------------------------------

interface AttentionRedemptionCase {
  id: string;
  kind: string;
  status: string;
  createdAt: string | null;
  displayName: string | null;
  username: string | null;
}

interface AttentionSeatCase {
  seatId: string;
  displayName: string;
  workState: HomeSeatWorkState;
  updatedAt: string | null;
}

interface AttentionRoomCase {
  roomName: string;
  role: "owner" | "member" | "viewer";
  redemptions: AttentionRedemptionCase[];
  seats: AttentionSeatCase[];
}

const redemptionCaseArb: fc.Arbitrary<AttentionRedemptionCase> = fc.record({
  id: fc.constantFrom("duplicate", "join-1", "join-2", "join-3", "join-4"),
  kind: fc.constantFrom("human", "agent", "service"),
  status: fc.constantFrom("pending", "approved", "denied", "expired"),
  createdAt: nullableIsoOrNoise,
  displayName: fc.option(fuzzyText(0, 40), { nil: null }),
  username: fc.option(fuzzyText(0, 32), { nil: null }),
});
const seatCaseArb: fc.Arbitrary<AttentionSeatCase> = fc.record({
  seatId: fc.constantFrom("seat-duplicate", "seat-1", "seat-2", "seat-3", "seat-4"),
  displayName: fuzzyText(0, 48),
  workState: fc.constantFrom<HomeSeatWorkState>("idle", "working", "blocked", "needs_review"),
  updatedAt: nullableIsoOrNoise,
});
const attentionRoomArb: fc.Arbitrary<AttentionRoomCase> = fc.record({
  roomName: fuzzyText(1, 64),
  role: fc.constantFrom<"owner" | "member" | "viewer">("owner", "member", "viewer"),
  redemptions: fc.array(redemptionCaseArb, { minLength: 0, maxLength: 5 }),
  seats: fc.array(seatCaseArb, { minLength: 0, maxLength: 5 }),
});

function homeRoom(id: string, name: string): HomeSummaryRoom {
  return {
    id,
    name,
    description: null,
    created_by: "owner",
    is_active: true,
    transport: "xmtp",
    xmtp_group_id: `group-${id}`,
    settings_version: 0,
    created_at: "2026-01-01T00:00:00.000Z",
  };
}

function homeSeat(roomId: string, row: AttentionSeatCase): SeatView {
  return {
    seat_id: row.seatId,
    room_id: roomId,
    agent_user_id: `agent-${row.seatId}`,
    agent_display_name: row.displayName,
    owner_user_id: "owner",
    kind: "cloud-agent",
    trust_tier: "cloud-api",
    xmtp_address: `address-${row.seatId}`,
    group_status: "added",
    source: "helper",
    paused_at: null,
  };
}

function homeRedemption(row: AttentionRedemptionCase): HomePendingRedemption {
  return {
    id: row.id,
    kind: row.kind,
    status: row.status,
    redeemer_user_id: "user",
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: row.createdAt,
    redeemer_display_name: row.displayName,
    redeemer_username: row.username,
  };
}

function emptyRoomSummary(roomId: string): HomeRoomSummary {
  return {
    room_id: roomId,
    role: "member",
    human_member_count: 1,
    seats: [],
    seat_count: 0,
    total_seat_count: 0,
    seat_status_counts: { pending: 0, added: 0, removed: 0 },
    paused_seat_count: 0,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
    pending_redemption_count: 0,
    pending_redemptions: [],
    activity_summary: { room_id: roomId, items: [], count: 0 },
  };
}

function attentionSummary(rooms: readonly AttentionRoomCase[]): HomeSummaryResponse {
  const summaryRooms = rooms.map((room, index) => homeRoom(`room-${index}`, room.roomName));
  const roomSummaries: Record<string, HomeRoomSummary> = {};
  rooms.forEach((room, index) => {
    const roomId = `room-${index}`;
    roomSummaries[roomId] = {
      ...emptyRoomSummary(roomId),
      role: room.role,
      seats: room.seats.map((row) => homeSeat(roomId, row)),
      seat_count: room.seats.length,
      total_seat_count: room.seats.length,
      workStates: room.seats.map((row) => ({ seatId: row.seatId, workState: row.workState, updatedAt: row.updatedAt })),
      pending_redemption_count: room.redemptions.length,
      pending_redemptions: room.redemptions.map(homeRedemption),
    };
  });
  return {
    rooms: summaryRooms,
    room_summaries: roomSummaries,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function timeMsForModel(value: string | null | undefined): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function compareOldestFirstForModel(left: string | null | undefined, right: string | null | undefined): number {
  const leftMs = timeMsForModel(left);
  const rightMs = timeMsForModel(right);
  if (leftMs === null && rightMs === null) return 0;
  if (leftMs === null) return 1;
  if (rightMs === null) return -1;
  return leftMs - rightMs;
}

function compareAttentionItemsForModel(left: AttentionItemVm, right: AttentionItemVm): number {
  return left.priority - right.priority
    || compareOldestFirstForModel(left.createdAt, right.createdAt)
    || left.id.localeCompare(right.id);
}

function expectedAttentionCounts(room: AttentionRoomCase): {
  decide: number;
  blocked: number;
  review: number;
  working: number;
} {
  const decide = room.role === "owner"
    ? room.redemptions.filter((row) => row.status === "pending" && (row.kind === "human" || row.kind === "agent")).length
    : 0;
  const visibleStates = room.role === "viewer" ? [] : room.seats;
  return {
    decide,
    blocked: visibleStates.filter((row) => row.workState === "blocked").length,
    review: visibleStates.filter((row) => row.workState === "needs_review").length,
    working: visibleStates.filter((row) => row.workState === "working").length,
  };
}

function expectedRoomAttentionKind(counts: { decide: number; blocked: number; review: number; working: number }): {
  kind: string;
  count: number;
} {
  if (counts.decide > 0) return { kind: "decide", count: counts.decide };
  if (counts.blocked > 0) return { kind: "blocked", count: counts.blocked };
  if (counts.review > 0) return { kind: "review", count: counts.review };
  if (counts.working > 0) return { kind: "working", count: counts.working };
  return { kind: "idle", count: 0 };
}

// ---------------------------------------------------------------------------
// mentions model
// ---------------------------------------------------------------------------

interface MentionSeatCase {
  id: string;
  name: string;
  kind: HubSeatView["kind"];
  source: "helper" | "invite" | undefined;
  groupStatus: "pending" | "added" | "removed";
  paused: boolean;
}

interface MentionParticipantCase {
  id: string;
  name: string;
  senderType: "human" | "agent" | "system";
}

const mentionSeatArb: fc.Arbitrary<MentionSeatCase> = fc.record({
  id: fc.constantFrom("seat-dup", "seat-a", "seat-b", "seat-c"),
  name: fuzzyText(0, 48),
  kind: fc.constantFrom<HubSeatView["kind"]>("codex", "cloud-agent", "claude-code"),
  source: fc.constantFrom<"helper" | "invite" | undefined>("helper", "invite", undefined),
  groupStatus: fc.constantFrom<"pending" | "added" | "removed">("pending", "added", "removed"),
  paused: fc.boolean(),
});
const mentionParticipantArb: fc.Arbitrary<MentionParticipantCase> = fc.record({
  id: fc.constantFrom("person-dup", "person-a", "person-b", "agent-a"),
  name: fuzzyText(0, 48),
  senderType: fc.constantFrom<"human" | "agent" | "system">("human", "agent", "system"),
});

function hubSeatForMention(row: MentionSeatCase): HubSeatView {
  return {
    seat_id: row.id,
    room_id: "room",
    agent_user_id: `agent-${row.id}`,
    owner_user_id: "owner",
    agent_display_name: row.name,
    kind: row.kind,
    xmtp_address: `address-${row.id}`,
    group_status: row.groupStatus,
    source: row.source,
    paused_at: row.paused ? "2026-01-01T00:00:00.000Z" : null,
  };
}

function participantForMention(row: MentionParticipantCase): PresenceParticipant {
  return {
    sender_id: row.id,
    sender_name: row.name,
    sender_type: row.senderType,
    joined_at: "2026-01-01T00:00:00.000Z",
    last_seen_at: "2026-01-01T00:00:00.000Z",
  };
}

function expectedMentionQueryForModel(text: string, cursor: number): { query: string; start: number; end: number } | null {
  let at = cursor - 1;
  while (at >= 0 && !/\s|@/u.test(text[at])) at -= 1;
  if (at < 0 || text[at] !== "@") return null;
  if (at > 0 && !/\s/u.test(text[at - 1])) return null;
  return { query: text.slice(at + 1, cursor), start: at, end: cursor };
}

function expectedMentionCandidates(seatRows: readonly MentionSeatCase[], participantRows: readonly MentionParticipantCase[]): MentionCandidate[] {
  const candidates: MentionCandidate[] = [];
  const seen = new Set<string>();
  const add = (candidate: MentionCandidate) => {
    if (!candidate.name || seen.has(candidate.name)) return;
    seen.add(candidate.name);
    candidates.push(candidate);
  };
  for (const row of seatRows) {
    if (row.groupStatus === "removed") continue;
    add({
      id: row.id,
      name: row.name.trim(),
      actor: row.source === "invite" || row.kind === "cloud-agent" ? "cloud" : "local",
      disabled: row.paused,
    });
  }
  for (const row of participantRows) {
    if (row.senderType === "system") continue;
    add({
      id: row.id,
      name: (row.name.trim() || row.id).trim(),
      actor: row.senderType === "agent" ? "local" : "human",
      disabled: false,
    });
  }
  if (candidates.some(({ actor, disabled }) => !disabled && (actor === "local" || actor === "cloud"))) {
    candidates.unshift({ id: "all", name: "全体", actor: "shortcut", disabled: false });
  }
  return candidates;
}

// ---------------------------------------------------------------------------
// xmtpSearch model
// ---------------------------------------------------------------------------

interface XmtpEntryCase {
  id: string;
  senderInboxId: string;
  content: string;
  createdAt: string;
}

const xmtpEntryArb: fc.Arbitrary<XmtpEntryCase> = fc.record({
  id: fc.constantFrom("message-dup", "message-1", "message-2", "message-3", "", "😀-id"),
  senderInboxId: fc.constantFrom("inbox-a", "inbox-b", "inbox-duplicate", ""),
  content: fuzzyText(0, 96),
  createdAt: fc.oneof(validIsoOutOfOrder, printableUnicodeText(0, 32), fc.constant("not-a-date")),
});

function searchableXmtpEntries(entries: readonly XmtpSearchEntry[]): XmtpSearchEntry[] {
  return entries.filter((entry) => entry.id && entry.senderInboxId && entry.content && Number.isFinite(Date.parse(entry.createdAt)));
}

function expectedXmtpSearch(entries: readonly XmtpSearchEntry[], query: string, senderInboxId: string): {
  matches: XmtpSearchEntry[];
  range: { count: number; oldest: number; newest: number } | null;
} {
  const needle = query.trim().toLowerCase();
  const valid = searchableXmtpEntries(entries);
  const matches = needle
    ? valid.filter((entry) => (!senderInboxId || entry.senderInboxId === senderInboxId) && entry.content.toLowerCase().includes(needle))
    : [];
  matches.sort((left, right) => Date.parse(right.createdAt) - Date.parse(left.createdAt) || right.id.localeCompare(left.id));
  const times = valid.map((entry) => Date.parse(entry.createdAt));
  return {
    matches,
    range: times.length ? { count: times.length, oldest: Math.min(...times), newest: Math.max(...times) } : null,
  };
}

// ---------------------------------------------------------------------------
// roomChecklist helpers
// ---------------------------------------------------------------------------

const checklistStatusArb = fc.constantFrom<RoomChecklistStatus>("doing", "needs_review", "done");
const checklistItemArb: fc.Arbitrary<RoomChecklistItem> = fc.record({
  id: fc.constantFrom("item-dup", "item-a", "item-b", "item-c", "😀-item"),
  title: fuzzyText(0, 120),
  assigneeLabel: fuzzyText(0, 80),
  status: checklistStatusArb,
  createdAt: validIsoOutOfOrder,
  updatedAt: validIsoOutOfOrder,
  version: fc.integer({ min: 1, max: 1000 }),
});

function compareChecklistItemsForModel(left: RoomChecklistItem, right: RoomChecklistItem): number {
  const order: Record<RoomChecklistStatus, number> = { doing: 0, needs_review: 1, done: 2 };
  return order[left.status] - order[right.status]
    || Date.parse(right.updatedAt) - Date.parse(left.updatedAt)
    || left.id.localeCompare(right.id);
}

const boundedEventText = (maxLength: number) => fc.oneof(
  printableUnicodeText(1, Math.min(24, maxLength)),
  compactId,
  fc.constantFrom("核对上线", "😀 验收", "e\u0301 标题", "  两边空白  "),
).filter((value) => value.length <= maxLength && value.trim().length > 0);

const checklistEventArb: fc.Arbitrary<RoomChecklistEvent> = fc.record({
  roomId: fc.constant("room-1"),
  eventId: compactId,
  itemId: fc.constantFrom("item-dup", "item-a", "item-b", "item-c"),
  sourceMessageId: fc.option(compactId, { nil: null }),
  title: boundedEventText(96),
  assignee: boundedEventText(40),
  status: fc.constantFrom<"open" | "review" | "done">("open", "review", "done"),
  actor: boundedEventText(80),
  version: fc.integer({ min: 1, max: 20 }),
  createdAt: validIsoOutOfOrder,
  updatedAt: validIsoOutOfOrder,
  deleted: fc.boolean(),
}).map((row) => ({
  v: 1,
  kind: "room-checklist-item",
  roomId: row.roomId,
  eventId: row.eventId,
  itemId: row.itemId,
  sourceMessageId: row.sourceMessageId,
  title: row.title,
  assignee: row.assignee,
  status: row.status,
  actor: row.actor,
  version: row.version,
  createdAt: row.createdAt,
  updatedAt: row.updatedAt,
  deleted: row.deleted,
}));

function compareEventsForModel(left: RoomChecklistEvent, right: RoomChecklistEvent): number {
  if (left.version !== right.version) return left.version - right.version;
  const timeDelta = Date.parse(left.updatedAt) - Date.parse(right.updatedAt);
  if (timeDelta !== 0) return timeDelta;
  if (left.eventId === right.eventId) return 0;
  return left.eventId < right.eventId ? -1 : 1;
}

function expectedChecklistWinners(events: readonly RoomChecklistEvent[]): Map<string, RoomChecklistEvent> {
  const winners = new Map<string, RoomChecklistEvent>();
  for (const event of events) {
    const previous = winners.get(event.itemId);
    if (!previous || compareEventsForModel(previous, event) < 0) winners.set(event.itemId, event);
  }
  return winners;
}

function sortedEntriesByItem(winners: ReadonlyMap<string, RoomChecklistEvent>): [string, RoomChecklistEvent][] {
  return [...winners.entries()].sort(([left], [right]) => left.localeCompare(right));
}

let draftPropertyRunCounter = 0;

function identityWithRunSuffix(base: string, slot: number): string {
  const suffix = slot.toString(16).padStart(8, "0").slice(-8);
  return `0x${base.slice(2, 34)}${suffix}`;
}

// ---------------------------------------------------------------------------
// Properties
// ---------------------------------------------------------------------------

describe("security invariant properties", () => {
  it("multi-tab draft state machine never revives retired writes or crosses accounts and rooms", async () => {
    const originalLocalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
    await fc.assert(
      fc.asyncProperty(
        fc.record({
          firstIdentity: ethAddress(),
          secondIdentity: ethAddress(),
          firstRoom: fc.uuid(),
          secondRoom: fc.uuid(),
          actions: fc.array(draftActionArb, { minLength: 10, maxLength: 28 }),
        }),
        async ({ firstIdentity, secondIdentity, firstRoom, secondRoom, actions }) => {
          fc.pre(firstIdentity.toLowerCase() !== secondIdentity.toLowerCase());
          fc.pre(firstRoom !== secondRoom);
          const runPair = draftPropertyRunCounter;
          draftPropertyRunCounter += 2;
          const identities = [
            identityWithRunSuffix(firstIdentity, runPair),
            identityWithRunSuffix(secondIdentity, runPair + 1),
          ];
          const rooms = [firstRoom, secondRoom];
          const scopes: DraftScopeModel[] = rooms.flatMap((roomId, roomIndex) => identities.map((identityAddress, identityIndex) => ({
            roomIndex,
            identityIndex,
            roomId,
            identityAddress,
          })));
          const storage = memoryStorage();
          Object.defineProperty(globalThis, "localStorage", { value: storage, configurable: true });
          const generations = [0, 0];
          const actors = new Map<string, DraftActor>();
          const revisionMeta = new Map<string, RevisionMeta>();
          const writes: Array<{ scopeIndex: number; identityIndex: number; text: string; writeGeneration: number }> = [];
          const materialCache = new Map<string, string>();
          const materialFor = async (identityIndex: number, generation: number): Promise<string> => {
            const cacheKey = `${identityIndex}:${generation}`;
            const cached = materialCache.get(cacheKey);
            if (cached) return cached;
            const material = await unencryptedDraftKeyMaterialForIdentity(identities[identityIndex]);
            expect(material).toBeTruthy();
            if (!material) throw new Error("missing draft key material");
            materialCache.set(cacheKey, material);
            return material;
          };

          const modelRead = (scopeIndex: number): {
            text: string;
            conflicted: boolean;
            recoveredKeys: string[];
            removeKeys: string[];
          } => {
            const scope = scopes[scopeIndex];
            const generation = generations[scope.identityIndex];
            const keys = keysForDraftScope(storage, scope);
            for (const [key, meta] of revisionMeta) {
              if (meta.scopeIndex === scopeIndex) expect(storage.getItem(key), `missing tracked revision ${key}`).not.toBeNull();
            }
            const recoveredKeys: string[] = [];
            const recoveredTexts: string[] = [];
            const removeKeys: string[] = [];
            for (const key of keys) {
              const raw = storage.getItem(key);
              expect(raw).not.toBeNull();
              const meta = revisionMeta.get(key);
              expect(meta, `unexpected untracked draft revision ${key}`).toBeDefined();
              if (!meta || raw === null) continue;
              const recordGeneration = draftRecordGenerationForModel(raw);
              if (recordGeneration === null || recordGeneration < generation) {
                removeKeys.push(key);
                continue;
              }
              if (recordGeneration !== generation) continue;
              const decrypts = meta.wellFormed
                && meta.ciphertextIntact
                && meta.writeGeneration === generation
                && meta.identityIndex === scope.identityIndex
                && meta.roomIndex === scope.roomIndex;
              if (decrypts) {
                recoveredKeys.push(key);
                if (!recoveredTexts.includes(meta.text)) recoveredTexts.push(meta.text);
              } else {
                removeKeys.push(key);
              }
            }
            return {
              text: recoveredTexts.join("\n\n"),
              conflicted: recoveredTexts.length > 1,
              recoveredKeys,
              removeKeys,
            };
          };

          const reconcileAfterOpen = (scopeIndex: number, removeKeys: readonly string[]): void => {
            for (const key of removeKeys) {
              expect(storage.getItem(key), `corrupt or stale revision was not removed: ${key}`).toBeNull();
              revisionMeta.delete(key);
            }
            for (const key of keysForDraftScope(storage, scopes[scopeIndex])) {
              expect(revisionMeta.has(key), `live revision lost its model metadata: ${key}`).toBe(true);
            }
          };

          const checkFreshRead = async (scopeIndex: number): Promise<string> => {
            const scope = scopes[scopeIndex];
            const generation = generations[scope.identityIndex];
            const expected = modelRead(scopeIndex);
            const material = await materialFor(scope.identityIndex, generation);
            const draft = openEncryptedDraft(scope, material, storage);
            expect(draft).not.toBeNull();
            expect(draft?.text).toBe(expected.text);
            expect(draft?.conflicted).toBe(expected.conflicted);
            reconcileAfterOpen(scopeIndex, expected.removeKeys);
            draft?.close();
            return draft?.text ?? "";
          };

          const checkSafetyInvariants = async (): Promise<void> => {
            const visible: string[] = [];
            for (let scopeIndex = 0; scopeIndex < scopes.length; scopeIndex += 1) {
              visible.push(await checkFreshRead(scopeIndex));
            }
            const serializedStorage = [...storage.map.values()].join("\n");
            for (const write of writes) {
              if (write.text.length >= 8) expect(serializedStorage).not.toContain(write.text);
              const retired = write.writeGeneration < generations[write.identityIndex];
              for (let scopeIndex = 0; scopeIndex < scopes.length; scopeIndex += 1) {
                if (scopeIndex !== write.scopeIndex || retired) {
                  expect(visible[scopeIndex]).not.toContain(write.text);
                }
              }
            }
          };

          const openActor = async (scopeIndex: number, tab: number): Promise<void> => {
            const actorId = `${scopeIndex}:${tab}`;
            actors.get(actorId)?.handle.close();
            const scope = scopes[scopeIndex];
            const generation = generations[scope.identityIndex];
            const expected = modelRead(scopeIndex);
            const material = await materialFor(scope.identityIndex, generation);
            const handle = openEncryptedDraft(scope, material, storage);
            expect(handle).not.toBeNull();
            expect(handle?.text).toBe(expected.text);
            expect(handle?.conflicted).toBe(expected.conflicted);
            reconcileAfterOpen(scopeIndex, expected.removeKeys);
            if (!handle) return;
            const observed = new Map<string, string>();
            for (const key of expected.recoveredKeys) {
              if (!expected.removeKeys.includes(key) && storage.getItem(key) !== null) {
                observed.set(key, storage.getItem(key) ?? "");
              }
            }
            actors.set(actorId, {
              handle,
              scopeIndex,
              generation,
              observed,
              lastText: handle.text,
            });
          };

          const saveActor = (scopeIndex: number, tab: number, text: string, actionIndex: number): void => {
            const actor = actors.get(`${scopeIndex}:${tab}`);
            if (!actor) return;
            const scope = scopes[actor.scopeIndex];
            const nextText = text ? `${text}#draft-write-${actionIndex}` : "";
            const before = keysForDraftScope(storage, scope);
            const beforeRaw = new Map(before.map((key) => [key, storage.getItem(key) ?? ""]));
            actor.handle.save(nextText);
            const after = keysForDraftScope(storage, scope);
            if (actor.generation !== generations[scope.identityIndex] || nextText === actor.lastText) {
              expect(after).toEqual(before);
              return;
            }
            const removed = before.filter((key) => !after.includes(key));
            const added = after.filter((key) => !before.includes(key));
            const expectedRemoved = before.filter((key) => actor.observed.get(key) === beforeRaw.get(key));
            for (const key of removed) {
              expect(actor.observed.has(key), `save removed a revision this tab never observed: ${key}`).toBe(true);
              expect(actor.observed.get(key)).toBe(beforeRaw.get(key));
            }
            expect(new Set(removed)).toEqual(new Set(expectedRemoved));
            if (nextText) {
              expect(added).toHaveLength(1);
              const raw = storage.getItem(added[0]) ?? "";
              expect(raw).toBeTruthy();
              const meta: RevisionMeta = {
                scopeIndex: actor.scopeIndex,
                identityIndex: scope.identityIndex,
                roomIndex: scope.roomIndex,
                text: nextText,
                writeGeneration: actor.generation,
                originalRaw: raw,
                wellFormed: true,
                ciphertextIntact: true,
              };
              revisionMeta.set(added[0], meta);
              writes.push({
                scopeIndex: actor.scopeIndex,
                identityIndex: scope.identityIndex,
                text: nextText,
                writeGeneration: actor.generation,
              });
              actor.observed = new Map([[added[0], raw]]);
            } else {
              expect(added).toEqual([]);
              actor.observed = new Map();
            }
            for (const key of removed) revisionMeta.delete(key);
            actor.lastText = nextText;
          };

          const retireIdentity = (identityIndex: number): void => {
            const identity = identities[identityIndex];
            const beforeRaw = new Map<string, string>();
            for (const [key, meta] of revisionMeta) {
              if (meta.identityIndex === identityIndex) beforeRaw.set(key, storage.getItem(key) ?? "");
            }
            const removed = retireUnencryptedDraftIdentity(identity, storage);
            generations[identityIndex] += 1;
            const generation = generations[identityIndex];
            let expectedRemoved = 0;
            for (const [key, raw] of beforeRaw) {
              const recordGeneration = draftRecordGenerationForModel(raw);
              if (recordGeneration === null || recordGeneration < generation) {
                expectedRemoved += 1;
                expect(storage.getItem(key), `retired revision survived purge: ${key}`).toBeNull();
                revisionMeta.delete(key);
              } else {
                expect(storage.getItem(key), `future revision disappeared during purge: ${key}`).toBe(raw);
              }
            }
            expect(removed).toBe(expectedRemoved);
            for (const [actorId, actor] of [...actors]) {
              if (scopes[actor.scopeIndex].identityIndex === identityIndex) actors.delete(actorId);
            }
          };

          const corruptRecord = (keyIndex: number, mode: DraftCorruptionMode): void => {
            const keys = [...revisionMeta.keys()].sort();
            if (keys.length === 0) return;
            const key = keys[keyIndex % keys.length];
            const meta = revisionMeta.get(key);
            expect(meta).toBeDefined();
            if (!meta) return;
            const generation = generations[meta.identityIndex];
            const corrupted = corruptDraftPayload(meta.originalRaw, mode, meta.writeGeneration, generation);
            storage.setItem(key, corrupted);
            meta.wellFormed = corruptionKeepsShape(mode);
            meta.ciphertextIntact = mode !== "flip-iv" && mode !== "flip-ciphertext" && meta.wellFormed;
          };

          const corruptCounter = (identityIndex: number, mode: "lower" | "invalid" | "ahead", noise: string): void => {
            const identity = identities[identityIndex];
            const key = draftGenerationCounterKey(identity);
            const current = generations[identityIndex];
            if (mode === "lower") storage.setItem(key, String(Math.max(0, current - 1)));
            if (mode === "invalid") storage.setItem(key, noise);
            if (mode === "ahead") {
              storage.setItem(key, String(current + 1));
              generations[identityIndex] = current + 1;
            }
          };

          const scriptedActions: DraftAction[] = [
            { kind: "open", scope: 0, tab: 0 },
            { kind: "save", scope: 0, tab: 0, text: "首轮草稿😀" },
            { kind: "open", scope: 2, tab: 1 },
            { kind: "save", scope: 2, tab: 1, text: "另一房间草稿" },
            { kind: "open", scope: 1, tab: 2 },
            { kind: "save", scope: 1, tab: 2, text: "另一账号草稿" },
            { kind: "corrupt-record", key: 0, mode: "future-generation" },
            { kind: "retire", identity: 0 },
            { kind: "corrupt-counter", identity: 1, mode: "ahead", noise: "invalid-counter" },
            ...actions,
          ];

          for (const [actionIndex, action] of scriptedActions.entries()) {
            const scopeIndex = "scope" in action ? action.scope % scopes.length : 0;
            const tab = "tab" in action ? action.tab % 3 : 0;
            const identityIndex = "identity" in action ? action.identity % identities.length : scopes[scopeIndex].identityIndex;
            if (action.kind === "open") await openActor(scopeIndex, tab);
            if (action.kind === "save") saveActor(scopeIndex, tab, action.text, actionIndex);
            if (action.kind === "clear") saveActor(scopeIndex, tab, "", actionIndex);
            if (action.kind === "close") {
              const actorId = `${scopeIndex}:${tab}`;
              actors.get(actorId)?.handle.close();
              actors.delete(actorId);
            }
            if (action.kind === "retire") retireIdentity(identityIndex);
            if (action.kind === "corrupt-record") corruptRecord(action.key, action.mode);
            if (action.kind === "corrupt-counter") corruptCounter(identityIndex, action.mode, action.noise);
            await checkSafetyInvariants();
          }

          await checkSafetyInvariants();
          for (const actor of actors.values()) actor.handle.close();
        },
      ),
      { seed: propertySeed(79), numRuns: PROPERTY_RUNS },
    ).finally(() => {
      if (originalLocalStorage) Object.defineProperty(globalThis, "localStorage", originalLocalStorage);
      else delete (globalThis as { localStorage?: unknown }).localStorage;
    });
  });

  it("attentionQueue keeps counts exact and ordering deterministic with hostile Unicode, duplicate ids, and noisy times", () => {
    fc.assert(
      fc.property(fc.array(attentionRoomArb, { minLength: 1, maxLength: 4 }), (rooms) => {
        const first = buildWorkspaceAttention(attentionSummary(rooms));
        const second = buildWorkspaceAttention(attentionSummary(rooms));
        expect(second.items).toEqual(first.items);
        expect([...second.byRoomId.entries()]).toEqual([...first.byRoomId.entries()]);

        let expectedItemCount = 0;
        rooms.forEach((room, index) => {
          const counts = expectedAttentionCounts(room);
          expectedItemCount += counts.decide + counts.blocked + (counts.review > 0 ? 1 : 0);
          const expected = expectedRoomAttentionKind(counts);
          const actual = first.byRoomId.get(`room-${index}`);
          expect(actual?.kind).toBe(expected.kind);
          expect(actual?.count).toBe(expected.count);
        });
        expect(first.items).toHaveLength(expectedItemCount);
        for (let index = 1; index < first.items.length; index += 1) {
          expect(compareAttentionItemsForModel(first.items[index - 1], first.items[index])).toBeLessThanOrEqual(0);
        }
      }),
      { seed: propertySeed(80), numRuns: PROPERTY_RUNS },
    );
  });

  it("attentionQueue ordering is independent of input row order when item ids are unique", () => {
    fc.assert(
      fc.property(fc.array(attentionRoomArb, { minLength: 1, maxLength: 4 }), (rooms) => {
        const uniqueRooms = rooms.map((room, roomIndex) => ({
          ...room,
          redemptions: room.redemptions.map((row, index) => ({ ...row, id: `${row.id}-room-${roomIndex}-redemption-${index}` })),
          seats: room.seats.map((row, index) => ({ ...row, seatId: `${row.seatId}-room-${roomIndex}-seat-${index}` })),
        }));
        const reversedRooms = uniqueRooms.map((room) => ({
          ...room,
          redemptions: [...room.redemptions].reverse(),
          seats: [...room.seats].reverse(),
        }));
        const first = buildWorkspaceAttention(attentionSummary(uniqueRooms));
        const reversed = buildWorkspaceAttention(attentionSummary(reversedRooms));
        expect(reversed.items).toEqual(first.items);
      }),
      { seed: propertySeed(81), numRuns: PROPERTY_RUNS },
    );
  });

  it("mentions never throw, dedupe visible names exactly, and filter deterministically", () => {
    fc.assert(
      fc.property(
        fc.array(mentionSeatArb, { minLength: 0, maxLength: 8 }),
        fc.array(mentionParticipantArb, { minLength: 0, maxLength: 8 }),
        fuzzyText(0, 48),
        (seatRows, participantRows, query) => {
          const seats = seatRows.map(hubSeatForMention);
          const participants = participantRows.map(participantForMention);
          const actual = mentionCandidatesFrom(seats, participants);
          expect(actual).toEqual(expectedMentionCandidates(seatRows, participantRows));
          const names = actual.map((candidate) => candidate.name);
          expect(new Set(names).size).toBe(names.length);
          expect(actual.filter((candidate) => candidate.id === "all")).toHaveLength(
            actual.some((candidate) => candidate.id === "all") ? 1 : 0,
          );

          const needle = query.trim().toLocaleLowerCase();
          const expectedFiltered = actual.filter(({ name }) => name.toLocaleLowerCase().includes(needle));
          expect(filterMentionCandidates(actual, query)).toEqual(expectedFiltered);
          expect(filterMentionCandidates(actual, query)).toEqual(filterMentionCandidates(actual, query));
        },
      ),
      { seed: propertySeed(82), numRuns: PROPERTY_RUNS },
    );
  });

  it("parseMentionQuery returns bounded unicode queries or null for every valid cursor", () => {
    fc.assert(
      fc.property(fuzzyText(0, 120), fc.integer({ min: 0, max: 240 }), (text, rawCursor) => {
        const cursor = Math.min(rawCursor, text.length);
        expect(parseMentionQuery(text, cursor)).toEqual(expectedMentionQueryForModel(text, cursor));
      }),
      { seed: propertySeed(83), numRuns: PROPERTY_RUNS },
    );
  });

  it("xmtpSearch count, range, filtering, and newest-first order match an independent model", () => {
    fc.assert(
      fc.property(
        fc.array(xmtpEntryArb, { minLength: 0, maxLength: 30 }),
        fuzzyText(0, 48),
        fc.constantFrom("", "inbox-a", "inbox-b", "missing-inbox"),
        (rows, query, senderInboxId) => {
          const entries: XmtpSearchEntry[] = rows.map((row) => ({ ...row }));
          const actual = searchXmtpHistory(entries, query, senderInboxId);
          const expected = expectedXmtpSearch(entries, query, senderInboxId);
          expect(actual.matches).toEqual(expected.matches);
          expect(actual.range).toEqual(expected.range);
          expect(searchXmtpHistory(entries, query, senderInboxId)).toEqual(actual);
          for (let index = 1; index < actual.matches.length; index += 1) {
            const previous = actual.matches[index - 1];
            const current = actual.matches[index];
            const timeDelta = Date.parse(current.createdAt) - Date.parse(previous.createdAt);
            expect(timeDelta <= 0).toBe(true);
            if (timeDelta === 0) expect(previous.id.localeCompare(current.id)).toBeGreaterThanOrEqual(0);
          }
        },
      ),
      { seed: propertySeed(84), numRuns: PROPERTY_RUNS },
    );
  });

  it("xmtpSearch with unique ids is invariant under history arrival order", () => {
    fc.assert(
      fc.property(
        fc.array(xmtpEntryArb, { minLength: 1, maxLength: 30 }),
        fuzzyText(1, 32),
        (rows, query) => {
          const entries = rows.map((row, index) => ({ ...row, id: `${row.id}-unique-${index}` }));
          const forward = searchXmtpHistory(entries, query);
          const reverse = searchXmtpHistory([...entries].reverse(), query);
          expect(reverse).toEqual(forward);
        },
      ),
      { seed: propertySeed(85), numRuns: PROPERTY_RUNS },
    );
  });

  it("roomChecklist sorting is deterministic, count-preserving, and status grouped", () => {
    fc.assert(
      fc.property(fc.array(checklistItemArb, { minLength: 0, maxLength: 24 }), (items) => {
        const sorted = sortRoomChecklistItems(items);
        expect(sorted).toHaveLength(items.length);
        expect(sortRoomChecklistItems(items)).toEqual(sorted);
        const countById = new Map<string, number>();
        for (const item of items) countById.set(item.id, (countById.get(item.id) ?? 0) + 1);
        for (const item of sorted) countById.set(item.id, (countById.get(item.id) ?? 0) - 1);
        expect([...countById.values()].every((count) => count === 0)).toBe(true);
        for (let index = 1; index < sorted.length; index += 1) {
          expect(compareChecklistItemsForModel(sorted[index - 1], sorted[index])).toBeLessThanOrEqual(0);
        }
      }),
      { seed: propertySeed(86), numRuns: PROPERTY_RUNS },
    );
  });

  it("roomChecklist ordering is independent of input order when item ids are unique", () => {
    fc.assert(
      fc.property(fc.array(checklistItemArb, { minLength: 0, maxLength: 24 }), (items) => {
        const unique = items.map((item, index) => ({ ...item, id: `${item.id}-unique-${index}` }));
        expect(sortRoomChecklistItems([...unique].reverse())).toEqual(sortRoomChecklistItems(unique));
      }),
      { seed: propertySeed(87), numRuns: PROPERTY_RUNS },
    );
  });

  it("checklistDraftFromMessage accepts hostile Unicode and always returns bounded nonempty assignee data", () => {
    fc.assert(
      fc.property(
        fuzzyText(0, 180),
        fc.option(fuzzyText(0, 80), { nil: null }),
        fuzzyText(0, 48),
        fc.option(compactId, { nil: undefined }),
        (content, senderName, senderId, id) => {
          const draft = checklistDraftFromMessage({
            content,
            sender_name: senderName,
            sender_id: senderId,
            ...(id ? { id } : {}),
          });
          expect(draft.title.length).toBeLessThanOrEqual(96);
          expect(draft.title).not.toContain("\n");
          expect(draft.assigneeLabel.length).toBeGreaterThan(0);
          if (id) expect(draft.sourceMessageId).toBe(id);
          else expect(draft.sourceMessageId).toBeUndefined();
        },
      ),
      { seed: propertySeed(88), numRuns: PROPERTY_RUNS },
    );
  });

  it("shared checklist event merge converges under reordering, duplication, Unicode payloads, and out-of-order times", () => {
    fc.assert(
      fc.property(fc.array(checklistEventArb, { minLength: 1, maxLength: 14 }), (rows) => {
        const events = rows.map((event, index) => ({ ...event, eventId: `${event.eventId}-event-${index}` }));
        const forward = mergeRoomChecklistEvents(events);
        const reversed = mergeRoomChecklistEvents([...events].reverse());
        const duplicated = mergeRoomChecklistEvents([...events, ...events]);
        const expected = expectedChecklistWinners(events);
        expect(sortedEntriesByItem(forward)).toEqual(sortedEntriesByItem(expected));
        expect(sortedEntriesByItem(reversed)).toEqual(sortedEntriesByItem(expected));
        expect(sortedEntriesByItem(duplicated)).toEqual(sortedEntriesByItem(expected));
        const materialized = materializeRoomChecklistItems(forward);
        const expectedVisible = [...expected.values()].filter((event) => !event.deleted);
        expect(materialized).toHaveLength(expectedVisible.length);
        expect(new Set(materialized.map((item) => item.id)).size).toBe(materialized.length);
      }),
      { seed: propertySeed(89), numRuns: PROPERTY_RUNS },
    );
  });

  it("shared checklist serialization round-trips normalized events and malformed envelopes never throw", () => {
    fc.assert(
      fc.property(checklistEventArb, fuzzyText(0, 240), (event, malformed) => {
        const normalized = parseRoomChecklistEvent(event);
        expect(normalized).not.toBeNull();
        expect(parseRoomChecklistEventEnvelope(serializeRoomChecklistEvent(event))).toEqual(normalized);
        expect(() => parseRoomChecklistEventEnvelope(malformed)).not.toThrow();
        if (!malformed.startsWith("MAPRC1|")) expect(parseRoomChecklistEventEnvelope(malformed)).toBeNull();
      }),
      { seed: propertySeed(90), numRuns: PROPERTY_RUNS },
    );
  });
});
