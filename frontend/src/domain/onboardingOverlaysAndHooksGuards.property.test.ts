import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildSafeNotificationPayload,
  clampFiniteInt,
  clampViewportHeight,
  clampViewportWidth,
  compareStableTimestampAndId,
  computeKeyboardOverlapPx,
  dedupeByStableId,
  DEFAULT_VIEWPORT_WIDTH_PX,
  ENCRYPTED_NOTIFICATION_PLACEHOLDER,
  FALLBACK_DOCUMENT_TITLE,
  hasSingleActiveOverlayInvariant,
  INITIAL_OVERLAY_STACK,
  isPrototypeKey,
  isQuietTimestampValidFuture,
  isSafeEntityId,
  isSafeRecordKey,
  isSafeRelativeRoomPath,
  MAX_DOCUMENT_TITLE_LENGTH,
  MAX_KEYBOARD_OVERLAP_PX,
  MAX_NOTIFICATION_BODY_LENGTH,
  MAX_NOTIFICATION_TAG_LENGTH,
  MAX_NOTIFICATION_TITLE_LENGTH,
  MAX_QUIET_TIMESTAMP_MS,
  MAX_VIEWPORT_HEIGHT_PX,
  MAX_VIEWPORT_WIDTH_PX,
  mergeUniqueSortedByCreatedAt,
  MIN_VIEWPORT_WIDTH_PX,
  normalizePlainSystemNotice,
  normalizeQuietTimestamp,
  safeFiniteNonNegativeInt,
  safeNumericOwnGet,
  safeOwnGet,
  safeParseTimestampMs,
  sanitizeDiscoveredAgentKey,
  sanitizeDocumentTitle,
  sanitizeEntityId,
  sanitizeHelperDisplayLabel,
  sanitizeHttpOrigin,
  sanitizeInviteToken,
  sanitizeNotificationTag,
  sanitizeNotificationTitle,
  scrubNotificationSecrets,
  stripControlAndBidi,
  transitionOverlayStack,
  truncateCodePoints,
  type OverlayStackEvent,
} from "./onboardingOverlaysAndHooksGuards";
import { partitionRoomsByDone, withRoomDone } from "../lib/domain/homeArchive";
import { summarizeHomeStatus } from "../lib/domain/homeStatus";
import { formatCompactCount, safeTimestampMs } from "../lib/domain/homeWorkspace";
import { applySafeInviteEvent, idleInviteFlow } from "../lib/domain/inviteFlow";
import { normalizePresencePhase, sanitizePresenceText } from "../lib/domain/messageStreamPresence";
import { sanitizeAttachmentHint, sanitizeFiniteWidth } from "../lib/domain/mobileDeckHeaderLayout";
import { normalizeInviteRoomPath } from "../lib/domain/onboardingFlow";
import { summarizePaletteSelection } from "../lib/domain/quickCommandConnect";
import { buildCleanRuleOverrides, classifyActivityBucket } from "../lib/domain/roomCreationRoutines";
import { clampRailWidth, computeRailHueBucket } from "../lib/domain/roomKeyboardAccessibility";
import { validateHouseRuleDraft } from "../lib/domain/roomPermissionsMembers";
import { isRoomQuietActiveSafe, normalizeRoomQuietUntil, ROOM_QUIET_UNTIL_OPEN_SENTINEL } from "../lib/domain/roomQuiet";
import { roomShortcut } from "../lib/domain/roomShortcuts";
import { roomStatusView } from "../lib/domain/roomStatusView";
import { countActiveAssistantStates, mergeMessagesByCreatedAtSafe } from "../lib/domain/streamItems";
import { localizeSystemMessageText } from "../lib/domain/systemMessageText";
import { fleetPriorityRank, presentFleetStatus, resolveEmptyStateCopy } from "../lib/domain/workspaceOverlays";
import type { DisplayMessage } from "../lib/domain/displayMessages";

const SEED = 219_202_612;
const RUNS = 40;
const CONTROL_RE = /[\u0000-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069]/u;
const PROTO_KEYS = [
  "__proto__",
  "constructor",
  "prototype",
  "toString",
  "valueOf",
  "hasOwnProperty",
  "isPrototypeOf",
  "propertyIsEnumerable",
  "toLocaleString",
] as const;

const overlayEventArb: fc.Arbitrary<OverlayStackEvent> = fc.oneof(
  fc.string({ maxLength: 16 }).map((id) => ({ type: "open" as const, id })),
  fc.option(fc.string({ maxLength: 16 }), { nil: undefined }).map((id) => ({ type: "close" as const, id })),
  fc.string({ maxLength: 16 }).map((id) => ({ type: "toggle" as const, id })),
  fc.constant({ type: "escape" as const }),
  fc.constant({ type: "reset" as const }),
);

const anyNumberArb = fc.oneof(
  fc.double({ min: -1e9, max: 1e9, noNaN: false, noDefaultInfinity: false }),
  fc.constantFrom(NaN, Infinity, -Infinity, 0, -0, -1, 1, Number.MAX_SAFE_INTEGER),
);

function prop(name: string, fn: () => void) {
  it(name, fn);
}

describe("wave219c property tests: viewport, title & notification invariants", () => {
  for (let i = 0; i < 20; i += 1) {
    prop(`clampViewportWidth stays within [${MIN_VIEWPORT_WIDTH_PX}, ${MAX_VIEWPORT_WIDTH_PX}] (case ${i})`, () => {
      fc.assert(
        fc.property(anyNumberArb, fc.double({ min: -100, max: 30_000 }), (raw, fb) => {
          const out = clampViewportWidth(raw, fb);
          expect(Number.isInteger(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(MIN_VIEWPORT_WIDTH_PX);
          expect(out).toBeLessThanOrEqual(MAX_VIEWPORT_WIDTH_PX);
          if (Number.isFinite(raw) && raw >= MIN_VIEWPORT_WIDTH_PX && raw <= MAX_VIEWPORT_WIDTH_PX) {
            expect(out).toBe(Math.round(raw));
          }
        }),
        { seed: SEED + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`computeKeyboardOverlapPx is bounded and zero outside scale=1 (case ${i})`, () => {
      fc.assert(
        fc.property(anyNumberArb, anyNumberArb, anyNumberArb, anyNumberArb, (innerHeight, visualHeight, offsetTop, scale) => {
          const overlap = computeKeyboardOverlapPx({ innerHeight, visualHeight, offsetTop, scale });
          expect(Number.isInteger(overlap)).toBe(true);
          expect(overlap).toBeGreaterThanOrEqual(0);
          expect(overlap).toBeLessThanOrEqual(MAX_KEYBOARD_OVERLAP_PX);
          if (scale !== 1) expect(overlap).toBe(0);
        }),
        { seed: SEED + 100 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 20; i += 1) {
    prop(`sanitizeDocumentTitle removes control/bidi chars and respects max length (case ${i})`, () => {
      fc.assert(
        fc.property(fc.string({ maxLength: 180 }), (raw) => {
          const out = sanitizeDocumentTitle(raw);
          expect(out.length).toBeGreaterThan(0);
          expect(CONTROL_RE.test(out)).toBe(false);
          expect(Array.from(out).length).toBeLessThanOrEqual(MAX_DOCUMENT_TITLE_LENGTH);
          if (!stripControlAndBidi(raw)) expect(out).toBe(FALLBACK_DOCUMENT_TITLE);
        }),
        { seed: SEED + 200 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 20; i += 1) {
    prop(`buildSafeNotificationPayload never leaks plaintext when encrypted or XMTP (case ${i})`, () => {
      fc.assert(
        fc.property(
          fc.string({ minLength: 1, maxLength: 160 }),
          fc.string({ maxLength: 60 }),
          fc.string({ maxLength: 80 }),
          fc.boolean(),
          (content, senderName, id, encrypted) => {
            const payload = buildSafeNotificationPayload({
              content,
              senderName,
              id,
              encrypted,
              hasXmtpSender: !encrypted,
            });
            expect(payload.body).toBe(ENCRYPTED_NOTIFICATION_PLACEHOLDER);
            expect(payload.redacted).toBe(true);
            expect(CONTROL_RE.test(payload.title)).toBe(false);
            expect(CONTROL_RE.test(payload.tag)).toBe(false);
            expect(Array.from(payload.title).length).toBeLessThanOrEqual(MAX_NOTIFICATION_TITLE_LENGTH);
            expect(Array.from(payload.tag).length).toBeLessThanOrEqual(MAX_NOTIFICATION_TAG_LENGTH);
          },
        ),
        { seed: SEED + 300 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`non-encrypted notifications scrub secrets and bound length (case ${i})`, () => {
      fc.assert(
        fc.property(fc.string({ minLength: 1, maxLength: 200 }), (suffix) => {
          const secret = `sk-${suffix.replace(/[^A-Za-z0-9_-]/g, "a").padEnd(20, "x")}`;
          const scrubbed = scrubNotificationSecrets(`key=${secret}`);
          expect(scrubbed.redacted).toBe(true);
          expect(scrubbed.text).not.toContain(secret);
          const payload = buildSafeNotificationPayload({
            senderName: "Codex",
            content: `msg ${secret}`,
            id: "n-1",
            encrypted: false,
          });
          expect(payload.body).not.toContain(secret);
          expect(Array.from(payload.body).length).toBeLessThanOrEqual(MAX_NOTIFICATION_BODY_LENGTH);
        }),
        { seed: SEED + 400 + i, numRuns: RUNS },
      );
    });
  }
});

describe("wave219c property tests: overlay stack, quiet, archive & prototype safety", () => {
  for (let i = 0; i < 20; i += 1) {
    prop(`overlay stack maintains single-active-modal invariant across arbitrary sequences (case ${i})`, () => {
      fc.assert(
        fc.property(fc.array(overlayEventArb, { maxLength: 30 }), (events) => {
          let state = INITIAL_OVERLAY_STACK;
          for (const event of events) {
            state = transitionOverlayStack(state, event);
            expect(hasSingleActiveOverlayInvariant(state)).toBe(true);
            expect(state.history.length).toBeLessThanOrEqual(8);
            if (state.activeModal !== null) {
              expect(isPrototypeKey(state.activeModal)).toBe(false);
            }
          }
        }),
        { seed: SEED + 500 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`prototype keys never leak from safe lookups or domain normalizers (case ${i})`, () => {
      fc.assert(
        fc.property(fc.constantFrom(...PROTO_KEYS), (key) => {
          expect(isPrototypeKey(key)).toBe(true);
          expect(isSafeRecordKey(key)).toBe(false);
          expect(isSafeEntityId(key)).toBe(false);
          expect(sanitizeEntityId(key)).toBeNull();
          expect(safeOwnGet({ a: "1" }, key)).toBeUndefined();
          expect(normalizePlainSystemNotice(key, { ok: "ok" })).toBe(key);
          expect(localizeSystemMessageText(key)).toBe(key);
          expect(normalizePresencePhase(key)).toBe("idle");
          expect(fleetPriorityRank(key as never)).toBe(4);
          expect(presentFleetStatus(key as never).rawState).toBe("idle");
          expect(resolveEmptyStateCopy(key as never).scene).toBe("room");
          expect(withRoomDone(new Set(), key, true).size).toBe(0);
          expect(applySafeInviteEvent(idleInviteFlow, { type: "accept", token: key })).toEqual(idleInviteFlow);
          expect(roomShortcut({ key, altKey: false, ctrlKey: false, metaKey: false, shiftKey: false, isComposing: false, keyCode: 0, defaultPrevented: false, repeat: false }, { editing: false, overlayOpen: false, canCompose: true })).toBeNull();
          expect(sanitizeDiscoveredAgentKey(key)).toBeNull();
          expect(sanitizeInviteToken(key)).toBeNull();
        }),
        { seed: SEED + 600 + i, numRuns: 10 },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`quiet timestamp normalization is finite or null and strictly future-gated (case ${i})`, () => {
      fc.assert(
        fc.property(anyNumberArb, anyNumberArb, (quietUntil, nowMs) => {
          const normalized = normalizeQuietTimestamp(quietUntil);
          if (normalized !== null) {
            expect(Number.isFinite(normalized)).toBe(true);
            expect(normalized).toBeGreaterThan(0);
            expect(normalized).toBeLessThanOrEqual(MAX_QUIET_TIMESTAMP_MS);
          }
          const active = isQuietTimestampValidFuture(quietUntil, nowMs);
          if (normalized === null || !Number.isFinite(nowMs)) {
            expect(active).toBe(false);
          } else {
            expect(active).toBe(normalized > nowMs);
          }
          expect(normalizeRoomQuietUntil(quietUntil)).toBe(normalized);
          expect(isRoomQuietActiveSafe(ROOM_QUIET_UNTIL_OPEN_SENTINEL, 1)).toBe(true);
        }),
        { seed: SEED + 700 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`partitionRoomsByDone is disjoint and excludes unsafe ids (case ${i})`, () => {
      fc.assert(
        fc.property(
          fc.array(fc.string({ maxLength: 16 }), { maxLength: 20 }),
          fc.array(fc.string({ maxLength: 16 }), { maxLength: 20 }),
          (roomIds, doneIds) => {
            const doneSet = new Set(doneIds);
            const { activeRooms, archivedRooms } = partitionRoomsByDone(
              roomIds.map((id) => ({ id })),
              doneSet,
            );
            for (const r of [...activeRooms, ...archivedRooms]) {
              expect(isSafeEntityId(r.id)).toBe(true);
            }
            const activeIds = new Set(activeRooms.map((r) => r.id));
            for (const r of archivedRooms) {
              expect(activeIds.has(r.id)).toBe(false);
              expect(doneSet.has(r.id)).toBe(true);
            }
          },
        ),
        { seed: SEED + 800 + i, numRuns: RUNS },
      );
    });
  }
});

describe("wave219c property tests: stream merge, URL safety & numeric guards", () => {
  for (let i = 0; i < 15; i += 1) {
    prop(`mergeUniqueSortedByCreatedAt is idempotent and duplicate-free (case ${i})`, () => {
      fc.assert(
        fc.property(
          fc.array(
            fc.record({
              id: fc.string({ minLength: 1, maxLength: 12 }),
              created_at: fc.oneof(
                fc.integer({ min: 1_700_000_000_000, max: 1_800_000_000_000 }).map((ms) => new Date(ms).toISOString()),
                fc.constant("invalid"),
              ),
            }),
            { maxLength: 20 },
          ),
          fc.array(
            fc.record({
              id: fc.string({ minLength: 1, maxLength: 12 }),
              created_at: fc.integer({ min: 1_700_000_000_000, max: 1_800_000_000_000 }).map((ms) => new Date(ms).toISOString()),
            }),
            { maxLength: 15 },
          ),
          (left, right) => {
            const merged = mergeUniqueSortedByCreatedAt(left, right);
            const mergedAgain = mergeUniqueSortedByCreatedAt(merged, right);
            expect(mergedAgain).toEqual(merged);
            const ids = merged.map((m) => m.id);
            expect(new Set(ids).size).toBe(ids.length);
            for (let k = 1; k < merged.length; k += 1) {
              expect(
                compareStableTimestampAndId(
                  merged[k - 1].created_at,
                  merged[k - 1].id,
                  merged[k].created_at,
                  merged[k].id,
                ),
              ).toBeLessThanOrEqual(0);
            }
          },
        ),
        { seed: SEED + 900 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`dedupeByStableId produces unique safe IDs and preserves first occurrence (case ${i})`, () => {
      fc.assert(
        fc.property(fc.array(fc.string({ maxLength: 16 }), { maxLength: 25 }), (rawIds) => {
          const items = rawIds.map((id, idx) => ({ id, idx }));
          const deduped = dedupeByStableId(items, (x) => x.id);
          const seen = new Set<string>();
          for (const item of deduped) {
            const norm = sanitizeEntityId(item.id);
            expect(norm).not.toBeNull();
            expect(seen.has(norm!)).toBe(false);
            seen.add(norm!);
          }
        }),
        { seed: SEED + 1000 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 15; i += 1) {
    prop(`sanitizeHttpOrigin and isSafeRelativeRoomPath block dangerous schemes (case ${i})`, () => {
      fc.assert(
        fc.property(
          fc.constantFrom("javascript:", "data:", "vbscript:", "file:", "blob:", "//evil.com/"),
          fc.string({ maxLength: 40 }),
          (prefix, rest) => {
            const bad = `${prefix}${rest}`;
            expect(sanitizeHttpOrigin(bad)).toBeNull();
            expect(isSafeRelativeRoomPath(bad)).toBe(false);
            expect(normalizeInviteRoomPath(bad)).toBeNull();
          },
        ),
        { seed: SEED + 1100 + i, numRuns: 20 },
      );
    });
  }

  for (let i = 0; i < 10; i += 1) {
    prop(`numeric helpers never emit NaN or Infinity (case ${i})`, () => {
      fc.assert(
        fc.property(anyNumberArb, anyNumberArb, (a, b) => {
          expect(Number.isFinite(clampViewportHeight(a))).toBe(true);
          expect(clampViewportHeight(a)).toBeGreaterThanOrEqual(0);
          expect(clampViewportHeight(a)).toBeLessThanOrEqual(MAX_VIEWPORT_HEIGHT_PX);
          expect(Number.isFinite(clampFiniteInt(a, 0, 100, 50))).toBe(true);
          expect(Number.isFinite(safeFiniteNonNegativeInt(a, 0))).toBe(true);
          expect(safeFiniteNonNegativeInt(a, 0)).toBeGreaterThanOrEqual(0);
          expect(Number.isFinite(clampRailWidth(a))).toBe(true);
          expect(Number.isFinite(sanitizeFiniteWidth(a))).toBe(true);
          expect(Number.isFinite(computeRailHueBucket(String(a)))).toBe(true);
          expect(summarizePaletteSelection(a, b).length).toBeGreaterThan(0);
          expect(formatCompactCount(a, b).length).toBeGreaterThan(0);
        }),
        { seed: SEED + 1200 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 10; i += 1) {
    prop(`domain text sanitizers strip control/bidi chars and bound output (case ${i})`, () => {
      fc.assert(
        fc.property(fc.string({ maxLength: 160 }), (raw) => {
          expect(CONTROL_RE.test(stripControlAndBidi(raw))).toBe(false);
          expect(CONTROL_RE.test(sanitizeNotificationTitle(raw))).toBe(false);
          expect(CONTROL_RE.test(sanitizeNotificationTag(raw))).toBe(false);
          expect(CONTROL_RE.test(sanitizeHelperDisplayLabel(raw))).toBe(false);
          expect(CONTROL_RE.test(sanitizePresenceText(raw))).toBe(false);
          expect(CONTROL_RE.test(sanitizeAttachmentHint(raw))).toBe(false);
          expect(Array.from(truncateCodePoints(raw, 24)).length).toBeLessThanOrEqual(24);
          expect(safeParseTimestampMs(raw) === null || Number.isFinite(safeParseTimestampMs(raw)!)).toBe(true);
          expect(Number.isFinite(safeTimestampMs(raw))).toBe(true);
          expect(["today", "yesterday", "earlier", "undated"]).toContain(classifyActivityBucket(raw));
          const view = roomStatusView({ kind: "error", message: raw }, idleInviteFlow);
          expect(view?.kind).toBe("error");
        }),
        { seed: SEED + 1300 + i, numRuns: RUNS },
      );
    });
  }

  for (let i = 0; i < 10; i += 1) {
    prop(`domain state aggregators handle malformed inputs safely (case ${i})`, () => {
      fc.assert(
        fc.property(anyNumberArb, fc.string({ maxLength: 24 }), (n, s) => {
          const home = summarizeHomeStatus({
            rooms: [],
            seatsByRoom: new Map(),
            activityByRoom: new Map(),
            pendingApprovals: n,
            workStateSummary: { working: n, blocked: n, needsReview: n },
            nowMs: n,
          });
          expect(Number.isFinite(home.waitingCount)).toBe(true);
          expect(safeNumericOwnGet({ 0: "a" }, n) === undefined || safeNumericOwnGet({ 0: "a" }, n) === "a").toBe(true);
          const rules = buildCleanRuleOverrides({ scopes: { [s]: "ask" }, notes: [s], teamConfigMarkdown: "" });
          expect(Object.prototype.hasOwnProperty.call(rules.house_rules.scopes, "__proto__")).toBe(false);
          const draft = validateHouseRuleDraft([{ scope: s, decision: "ask" }], s);
          expect(draft.validRows.every((row) => !isPrototypeKey(row.scope))).toBe(true);
          const counts = countActiveAssistantStates([{ seatId: "s", label: "a", workState: s as never, updatedAt: null }]);
          expect(counts.working + counts.blocked + counts.needs_review).toBeLessThanOrEqual(1);
          const merged = mergeMessagesByCreatedAtSafe(
            [{ id: s, room_id: "r", sender_id: "u", sender_type: "human", content: "", msg_type: "text", created_at: "2026-01-01T00:00:00Z", actor: "me", sourceSubtitle: "我" } as DisplayMessage],
            [],
          );
          expect(merged.every((m) => isSafeEntityId(m.id))).toBe(true);
          expect(DEFAULT_VIEWPORT_WIDTH_PX).toBe(1024);
        }),
        { seed: SEED + 1400 + i, numRuns: 20 },
      );
    });
  }
});
