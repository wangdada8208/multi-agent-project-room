import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildSharedRoomSummaryCopy,
  classifyApprovalExpiry,
  classifySetupStageStates,
  computeAgentOnboardingProgress,
  computeBoundedJitteredDelayMs,
  computeExponentialBackoffMs,
  computeGapOverlapTimestampIso,
  computeHelperProbeDelayMs,
  computeHelperWaitStatus,
  computeNextActionableItemId,
  computeNextTriageItemId,
  computeSetupPassphraseProgress,
  computeUnreadIdCount,
  dedupeBatchApprovalItems,
  deriveApprovalUndoProgress,
  FORBIDDEN_OBJECT_KEYS,
  formatApprovalProgressAnnouncement,
  groupEntriesByBatchId,
  HELPER_RETRY_BASE_MS,
  HELPER_RETRY_MAX_MS,
  HELPER_RUNNING_INTERVAL_MS,
  isForbiddenObjectKey,
  isQuietWindowActive,
  isSafeCatchUpCursor,
  isSafeRoomRedirectId,
  isSafeSocketPayloadObject,
  isWithinGSequenceWindow,
  normalizeApprovalFilter,
  pruneSelectedApprovalIds,
  resolveApprovalTriageShortcut,
  resolveGSequenceTarget,
  safeRecordGet,
  safeRecordHas,
  sanitizePrefId,
  sanitizePrefTimestamp,
  sanitizeStoredShortcutFlag,
  shouldIgnoreShortcutRepeat,
  shouldReconnectAfterCloseCode,
  shouldSuppressGlobalShortcut,
  sortApprovalsByPriority,
  summarizeApprovalQueue,
  toggleRoomBatchSelection,
  type ApprovalRankableItem,
} from "../lib/domain/approvalsAndWorkspaceHooks";
import { isoDate, printableUnicodeText, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const FIXED_NOW = Date.parse("2026-12-21T08:00:00.000Z");
const FORBIDDEN_ARB = fc.constantFrom(...FORBIDDEN_OBJECT_KEYS);

describe("Wave 209C approvals and workspace hooks properties", () => {
  it("normalizeApprovalFilter always returns a closed enum value", () => {
    fc.assert(
      fc.property(fc.anything(), (value) => {
        expect(["all", "human", "agent"]).toContain(normalizeApprovalFilter(value));
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20901) },
    );
  });

  it("safeRecordHas and safeRecordGet always reject forbidden keys", () => {
    fc.assert(
      fc.property(FORBIDDEN_ARB, fc.dictionary(fc.string(), fc.string()), (key, dict) => {
        expect(isForbiddenObjectKey(key)).toBe(true);
        expect(safeRecordHas(dict, key)).toBe(false);
        expect(safeRecordGet(dict, key)).toBeUndefined();
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20902) },
    );
  });

  it("classifyApprovalExpiry remainingMs is always non-negative when present", () => {
    fc.assert(
      fc.property(
        isoDate(),
        fc.integer({ min: Date.parse("2024-01-01T00:00:00Z"), max: Date.parse("2028-12-31T00:00:00Z") }),
        (expiresAt, nowMs) => {
          const badge = classifyApprovalExpiry(expiresAt, nowMs);
          if (badge) {
            expect(badge.remainingMs).toBeGreaterThanOrEqual(0);
            expect(["calm", "soon", "expired"]).toContain(badge.tone);
            expect(badge.text.length).toBeGreaterThan(0);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20903) },
    );
  });

  it("classifyApprovalExpiry returns null for whitespace or non-date strings", () => {
    fc.assert(
      fc.property(fc.constantFrom("", "   ", "\t\n", "not-a-timestamp", "2026-99-99"), (raw) => {
        expect(classifyApprovalExpiry(raw, FIXED_NOW)).toBeNull();
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20904) },
    );
  });

  it("sortApprovalsByPriority is a length-preserving permutation", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.string({ minLength: 1, maxLength: 12 }),
            roomId: fc.constantFrom("r1", "r2"),
            kind: fc.constantFrom("human" as const, "agent" as const),
            createdAt: fc.option(isoDate(), { nil: null }),
            expiresAt: fc.option(isoDate(), { nil: null }),
          }),
          { maxLength: 30 },
        ),
        (items) => {
          const sorted = sortApprovalsByPriority(items, FIXED_NOW);
          expect(sorted).toHaveLength(items.length);
          expect(sorted.map((x) => x.id).sort()).toEqual(items.map((x) => x.id).sort());
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20905) },
    );
  });

  it("sortApprovalsByPriority is idempotent", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.string({ minLength: 1, maxLength: 10 }),
            roomId: fc.constant("r1"),
            kind: fc.constantFrom("human" as const, "agent" as const),
            createdAt: fc.option(isoDate(), { nil: null }),
            expiresAt: fc.option(isoDate(), { nil: null }),
          }),
          { maxLength: 20 },
        ),
        (items) => {
          const once = sortApprovalsByPriority(items, FIXED_NOW);
          const twice = sortApprovalsByPriority(once, FIXED_NOW);
          expect(twice.map((x) => x.id)).toEqual(once.map((x) => x.id));
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20906) },
    );
  });

  it("sortApprovalsByPriority never places no-expiry before expired", () => {
    fc.assert(
      fc.property(
        fc.array(isoDate(), { maxLength: 15 }),
        (dates) => {
          const items: ApprovalRankableItem[] = dates.map((d, idx) => ({
            id: `i-${idx}`,
            roomId: "r1",
            kind: idx % 2 === 0 ? "human" : "agent",
            createdAt: d,
            expiresAt: idx % 3 === 0 ? new Date(FIXED_NOW - 1000).toISOString() : null,
          }));
          const sorted = sortApprovalsByPriority(items, FIXED_NOW);
          let seenNoExpiry = false;
          for (const entry of sorted) {
            if (!entry.expiresAt) seenNoExpiry = true;
            else expect(seenNoExpiry).toBe(false);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20907) },
    );
  });

  it("dedupeBatchApprovalItems always yields unique, non-forbidden, unqueued IDs", () => {
    fc.assert(
      fc.property(
        fc.array(fc.oneof(fc.string({ maxLength: 12 }), FORBIDDEN_ARB), { maxLength: 30 }),
        fc.array(fc.string({ maxLength: 12 }), { maxLength: 15 }),
        (rawIds, queuedList) => {
          const queued = new Set(queuedList);
          const result = dedupeBatchApprovalItems(rawIds.map((id) => ({ id })), queued);
          const freshIds = result.fresh.map((item) => item.id);
          expect(new Set(freshIds).size).toBe(freshIds.length);
          for (const id of freshIds) {
            expect(isForbiddenObjectKey(id)).toBe(false);
            expect(queued.has(id)).toBe(false);
            expect(id.trim().length).toBeGreaterThan(0);
          }
          expect(freshIds.length + result.skippedDuplicates + result.skippedAlreadyQueued + result.skippedForbidden).toBe(rawIds.length);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20908) },
    );
  });

  it("computeNextTriageItemId +1 then -1 restores the active item", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 1, maxLength: 20 }),
        fc.integer({ min: 0, max: 19 }),
        (ids, idxRaw) => {
          const current = ids[idxRaw % ids.length];
          const next = computeNextTriageItemId(ids, current, 1);
          expect(next).not.toBeNull();
          expect(computeNextTriageItemId(ids, next, -1)).toBe(current);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20909) },
    );
  });

  it("computeNextTriageItemId always returns an element of orderedIds when non-empty", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 1, maxLength: 15 }),
        fc.option(fc.string({ maxLength: 10 }), { nil: null }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        (ids, activeId, delta) => {
          const next = computeNextTriageItemId(ids, activeId, delta);
          expect(next).not.toBeNull();
          expect(ids).toContain(next);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20910) },
    );
  });

  it("computeNextActionableItemId prefers unqueued items when any exist", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 1, maxLength: 16 }),
        fc.integer({ min: 0, max: 15 }),
        fc.array(fc.integer({ min: 0, max: 15 }), { maxLength: 12 }),
        (ids, activeIdxRaw, queuedIndices) => {
          const activeId = ids[activeIdxRaw % ids.length];
          const queued = new Set(queuedIndices.map((i) => ids[i % ids.length]));
          const next = computeNextActionableItemId(ids, activeId, queued);
          const hasUnqueuedOther = ids.some((id) => id !== activeId && !queued.has(id));
          if (hasUnqueuedOther) {
            expect(next).not.toBeNull();
            expect(queued.has(next as string)).toBe(false);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20911) },
    );
  });

  it("summarizeApprovalQueue invariants hold for all queues", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.string({ minLength: 1, maxLength: 8 }),
            roomId: fc.constantFrom("r1", "r2", "r3"),
            kind: fc.constantFrom("human" as const, "agent" as const),
            createdAt: fc.option(isoDate(), { nil: null }),
            expiresAt: fc.option(isoDate(), { nil: null }),
          }),
          { maxLength: 25 },
        ),
        fc.array(fc.string({ maxLength: 8 }), { maxLength: 10 }),
        fc.array(fc.string({ maxLength: 8 }), { maxLength: 10 }),
        (items, selectedList, queuedList) => {
          const summary = summarizeApprovalQueue(items, new Set(selectedList), new Set(queuedList), FIXED_NOW);
          expect(summary.total).toBe(items.length);
          expect(summary.humans + summary.agents).toBe(summary.total);
          expect(summary.actionable).toBeLessThanOrEqual(summary.total);
          expect(summary.selected).toBeLessThanOrEqual(summary.actionable);
          expect(summary.expired + summary.expiringSoon).toBeLessThanOrEqual(summary.total);
          expect(summary.uniqueRooms).toBeLessThanOrEqual(summary.total);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20912) },
    );
  });

  it("formatApprovalProgressAnnouncement never emits NaN or Infinity", () => {
    fc.assert(
      fc.property(
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        printableUnicodeText(0, 12),
        (activeIndex, total, label) => {
          const msg = formatApprovalProgressAnnouncement(activeIndex, total, label);
          expect(msg.length).toBeGreaterThan(0);
          expect(msg).not.toMatch(/NaN|Infinity|undefined/u);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20913) },
    );
  });

  it("groupEntriesByBatchId excludes every forbidden batchId key", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            batchId: fc.oneof(fc.string({ minLength: 1, maxLength: 10 }), FORBIDDEN_ARB),
            payload: fc.integer(),
          }),
          { maxLength: 25 },
        ),
        (entries) => {
          const grouped = groupEntriesByBatchId(entries);
          for (const key of FORBIDDEN_OBJECT_KEYS) {
            expect(grouped.has(key)).toBe(false);
          }
          const kept = [...grouped.values()].reduce((acc, list) => acc + list.length, 0);
          const expected = entries.filter((e) => !isForbiddenObjectKey(e.batchId)).length;
          expect(kept).toBe(expected);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20914) },
    );
  });

  it("pruneSelectedApprovalIds is idempotent and yields a subset of selectableIds", () => {
    fc.assert(
      fc.property(
        fc.array(fc.oneof(fc.string({ maxLength: 8 }), FORBIDDEN_ARB), { maxLength: 15 }),
        fc.array(fc.oneof(fc.string({ maxLength: 8 }), FORBIDDEN_ARB), { maxLength: 15 }),
        (selList, ableList) => {
          const selected = new Set(selList);
          const selectable = new Set(ableList);
          const once = pruneSelectedApprovalIds(selected, selectable);
          const twice = pruneSelectedApprovalIds(once, selectable);
          expect(twice).toBe(once);
          for (const id of once) {
            expect(selectable.has(id)).toBe(true);
            expect(isForbiddenObjectKey(id)).toBe(false);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20915) },
    );
  });

  it("toggleRoomBatchSelection applied twice on clean room ids restores clean initial state", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(fc.string({ minLength: 1, maxLength: 8 }).filter((s) => s.trim().length > 0 && !isForbiddenObjectKey(s)), { minLength: 1, maxLength: 10 }),
        fc.array(fc.string({ minLength: 1, maxLength: 8 }), { maxLength: 8 }),
        (roomIds, otherIds) => {
          const initial = new Set(otherIds.filter((id) => !roomIds.includes(id)));
          const after1 = toggleRoomBatchSelection(initial, roomIds);
          const after2 = toggleRoomBatchSelection(after1, roomIds);
          expect([...after2].sort()).toEqual([...initial].sort());
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20916) },
    );
  });

  it("deriveApprovalUndoProgress clamps elapsedRatio to [0, 1] and remainingMs >= 0", () => {
    fc.assert(
      fc.property(
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        (startedAtMs, nowMs, windowMs) => {
          const res = deriveApprovalUndoProgress(startedAtMs, nowMs, windowMs);
          expect(res.remainingMs).toBeGreaterThanOrEqual(0);
          expect(res.elapsedRatio).toBeGreaterThanOrEqual(0);
          expect(res.elapsedRatio).toBeLessThanOrEqual(1);
          expect(res.expired).toBe(res.remainingMs <= 0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20917) },
    );
  });

  it("shouldSuppressGlobalShortcut always suppresses when any guard flag is active", () => {
    fc.assert(
      fc.property(
        fc.record({
          defaultPrevented: fc.boolean(),
          isComposing: fc.boolean(),
          keyCode: fc.constantFrom(0, 65, 229),
          metaKey: fc.boolean(),
          ctrlKey: fc.boolean(),
          altKey: fc.boolean(),
          isEditable: fc.boolean(),
          hasOpenModal: fc.boolean(),
          isInteractiveTarget: fc.boolean(),
        }),
        (input) => {
          const decision = shouldSuppressGlobalShortcut(input);
          const anyFlag = input.defaultPrevented || input.isComposing || input.keyCode === 229
            || input.metaKey || input.ctrlKey || input.altKey
            || input.isEditable || input.hasOpenModal || input.isInteractiveTarget;
          expect(decision.suppress).toBe(anyFlag);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20918) },
    );
  });

  it("isWithinGSequenceWindow returns false for negative elapsed or invalid windows", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 1_000_000 }),
        fc.integer({ min: -1_000, max: 2_000 }),
        fc.integer({ min: -100, max: 1_000 }),
        (start, offset, windowMs) => {
          const inWindow = isWithinGSequenceWindow(start, start + offset, windowMs);
          expect(inWindow).toBe(windowMs > 0 && offset >= 0 && offset <= windowMs);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20919) },
    );
  });

  it("resolveGSequenceTarget only maps h, p, a, u case-insensitively", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 12), (key) => {
        const dest = resolveGSequenceTarget(key);
        if (dest !== null) {
          expect(["h", "p", "a", "u"]).toContain(key.toLowerCase());
          expect(["home", "approvals", "agents", "attention"]).toContain(dest);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20920) },
    );
  });

  it("shouldIgnoreShortcutRepeat never ignores navigation keys", () => {
    fc.assert(
      fc.property(fc.constantFrom("j", "k", "ArrowUp", "ArrowDown", "Escape", " "), fc.boolean(), (key, repeat) => {
        expect(shouldIgnoreShortcutRepeat(key, repeat)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20921) },
    );
  });

  it("resolveApprovalTriageShortcut never approves during confirm-reject mode", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 10 }),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (key, repeat, spaceAllowed, hasCurrentItem) => {
          const out = resolveApprovalTriageShortcut(key, "confirm-reject", { repeat, spaceAllowed, hasCurrentItem });
          expect(out.action).not.toBe("approve");
          expect(out.action).not.toBe("move");
          expect(out.action).not.toBe("peek");
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20922) },
    );
  });

  it("computeExponentialBackoffMs is always finite, monotone, and bounded in [baseMs, maxMs]", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -5, max: 200 }),
        fc.integer({ min: 100, max: 5_000 }),
        fc.integer({ min: 5_000, max: 120_000 }),
        (attempt, baseMs, maxMs) => {
          const d1 = computeExponentialBackoffMs(attempt, { baseMs, maxMs });
          const d2 = computeExponentialBackoffMs(attempt + 1, { baseMs, maxMs });
          expect(Number.isFinite(d1)).toBe(true);
          expect(d1).toBeGreaterThanOrEqual(baseMs);
          expect(d1).toBeLessThanOrEqual(maxMs);
          expect(d2).toBeGreaterThanOrEqual(d1);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20923) },
    );
  });

  it("computeExponentialBackoffMs never returns NaN or Infinity on arbitrary doubles", () => {
    fc.assert(
      fc.property(
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        (attempt, baseMs, maxMs) => {
          const out = computeExponentialBackoffMs(attempt, { baseMs, maxMs });
          expect(Number.isFinite(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(1);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20924) },
    );
  });

  it("computeBoundedJitteredDelayMs stays strictly within [baseMs, maxMs]", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 50 }),
        fc.integer({ min: 500, max: 3_000 }),
        fc.integer({ min: 3_000, max: 60_000 }),
        fc.double({ min: -1, max: 3, noNaN: false }),
        fc.double({ min: -1, max: 3, noNaN: false }),
        (attempt, baseMs, maxMs, jitterRatio, jitterSample) => {
          const out = computeBoundedJitteredDelayMs(attempt, { baseMs, maxMs, jitterRatio, jitterSample });
          expect(Number.isFinite(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(baseMs);
          expect(out).toBeLessThanOrEqual(maxMs);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20925) },
    );
  });

  it("computeHelperProbeDelayMs is always running interval or bounded retry backoff", () => {
    fc.assert(
      fc.property(
        fc.option(fc.constantFrom("running", "not_running", "unpaired", "unreachable"), { nil: null }),
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        (state, failures) => {
          const delay = computeHelperProbeDelayMs(state, failures);
          if (state === "running") {
            expect(delay).toBe(HELPER_RUNNING_INTERVAL_MS);
          } else {
            expect(delay).toBeGreaterThanOrEqual(HELPER_RETRY_BASE_MS);
            expect(delay).toBeLessThanOrEqual(HELPER_RETRY_MAX_MS);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20926) },
    );
  });

  it("shouldReconnectAfterCloseCode stops strictly for 4001 and non-finite codes", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1000, max: 4999 }), (code) => {
        expect(shouldReconnectAfterCloseCode(code)).toBe(code !== 4001);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20927) },
    );
  });

  it("isSafeCatchUpCursor enforces strict monotonicity", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 1_000_000 }), fc.integer({ min: 0, max: 1_000_000 }), (next, curr) => {
        expect(isSafeCatchUpCursor(next, curr)).toBe(next > curr);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20928) },
    );
  });

  it("computeGapOverlapTimestampIso returns valid ISO strings for arrays with any finite timestamp", () => {
    fc.assert(
      fc.property(
        fc.array(fc.integer({ min: 0, max: 2_000_000_000_000 }), { minLength: 1, maxLength: 20 }),
        fc.integer({ min: 0, max: 1000 }),
        (timestamps, overlap) => {
          const iso = computeGapOverlapTimestampIso(timestamps, overlap);
          expect(iso).not.toBeNull();
          expect(Number.isFinite(Date.parse(iso as string))).toBe(true);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20929) },
    );
  });

  it("isSafeSocketPayloadObject always rejects primitives and arrays", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.string(), fc.integer(), fc.boolean(), fc.constant(null), fc.constant(undefined), fc.array(fc.integer())),
        (value) => {
          expect(isSafeSocketPayloadObject(value)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20930) },
    );
  });

  it("sanitizePrefTimestamp accepts only non-negative safe integers", () => {
    fc.assert(
      fc.property(fc.anything(), (value) => {
        const out = sanitizePrefTimestamp(value);
        if (out !== null) {
          expect(Number.isSafeInteger(out)).toBe(true);
          expect(out).toBeGreaterThanOrEqual(0);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20931) },
    );
  });

  it("sanitizePrefId never outputs empty strings, control chars, or forbidden keys", () => {
    fc.assert(
      fc.property(fc.oneof(printableUnicodeText(0, 180), FORBIDDEN_ARB), (raw) => {
        const out = sanitizePrefId(raw);
        if (out !== null) {
          expect(out.length).toBeGreaterThan(0);
          expect(out.length).toBeLessThanOrEqual(160);
          expect(isForbiddenObjectKey(out)).toBe(false);
          expect(/[\u0000-\u001f\u007f]/u.test(out)).toBe(false);
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20932) },
    );
  });

  it("isQuietWindowActive matches strict inequality on finite inputs", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 1_000_000 }), fc.integer({ min: 0, max: 1_000_000 }), (until, now) => {
        expect(isQuietWindowActive(until, now)).toBe(until > now);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20933) },
    );
  });

  it("computeUnreadIdCount is always non-negative and bounded by input length", () => {
    fc.assert(
      fc.property(fc.array(fc.oneof(printableUnicodeText(0, 20), FORBIDDEN_ARB), { maxLength: 30 }), (ids) => {
        const count = computeUnreadIdCount(ids);
        expect(count).toBeGreaterThanOrEqual(0);
        expect(count).toBeLessThanOrEqual(ids.length);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20934) },
    );
  });

  it("sanitizeStoredShortcutFlag returns false iff raw === '1'", () => {
    fc.assert(
      fc.property(fc.option(fc.string(), { nil: null }), (raw) => {
        expect(sanitizeStoredShortcutFlag(raw)).toBe(raw !== "1");
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20935) },
    );
  });

  it("isSafeRoomRedirectId rejects traversal and separator sequences", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 20 }),
        fc.constantFrom("/", "\\", "..", "\u0000", "\n"),
        (prefix, bad) => {
          expect(isSafeRoomRedirectId(`${prefix}${bad}x`)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20936) },
    );
  });

  it("computeSetupPassphraseProgress keeps percent in [0, 100] and ready iff remainingChars === 0", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 40 }),
        fc.boolean(),
        fc.integer({ min: 1, max: 32 }),
        (password, isNew, minLength) => {
          const out = computeSetupPassphraseProgress(password, isNew, minLength);
          expect(out.percent).toBeGreaterThanOrEqual(0);
          expect(out.percent).toBeLessThanOrEqual(100);
          expect(out.ready).toBe(out.remainingChars === 0);
          expect(out.hint.length).toBeGreaterThan(0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20937) },
    );
  });

  it("classifySetupStageStates counts are always consistent with total", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({ state: fc.constantFrom("idle" as const, "running" as const, "done" as const, "failed" as const) }),
          { maxLength: 10 },
        ),
        (stages) => {
          const s = classifySetupStageStates(stages);
          expect(s.total).toBe(stages.length);
          expect(s.completedCount + s.failedCount).toBeLessThanOrEqual(s.total);
          expect(s.allDone).toBe(stages.length > 0 && s.completedCount === stages.length);
          expect(s.hasError).toBe(s.failedCount > 0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20938) },
    );
  });

  it("computeHelperWaitStatus always clamps negative and NaN seconds cleanly", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: false, noDefaultInfinity: false }), (seconds) => {
        const status = computeHelperWaitStatus(seconds);
        expect(status.clampedSeconds).toBeGreaterThanOrEqual(0);
        expect(["probing", "waiting", "slow"]).toContain(status.tone);
        expect(status.label).not.toMatch(/NaN|Infinity/u);
        expect(status.hint).not.toMatch(/NaN|Infinity/u);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20939) },
    );
  });

  it("buildSharedRoomSummaryCopy never exposes NaN/Infinity or technical terms", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.string({ maxLength: 20 }), fc.double({ noNaN: false, noDefaultInfinity: false }), (loading, err, count) => {
        const copy = buildSharedRoomSummaryCopy(loading, err, count);
        expect(copy.length).toBeGreaterThan(0);
        expect(copy).not.toMatch(/NaN|Infinity|XMTP|MLS|JSON-RPC|OAuth|WebSocket|智能体/u);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20940) },
    );
  });

  it("computeAgentOnboardingProgress percent is bounded in [0, 100]", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ state: fc.constantFrom("done", "current", "upcoming") }), { maxLength: 8 }),
        (steps) => {
          const out = computeAgentOnboardingProgress(steps);
          expect(out.percent).toBeGreaterThanOrEqual(0);
          expect(out.percent).toBeLessThanOrEqual(100);
          expect(out.completed).toBeLessThanOrEqual(out.total);
          if (out.currentIndex >= 0) expect(out.currentIndex).toBeLessThan(out.total);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20941) },
    );
  });

  it("isSafeSocketPayloadObject accepts arbitrary string-keyed records", () => {
    fc.assert(
      fc.property(fc.dictionary(fc.string({ maxLength: 10 }), fc.jsonValue()), (record) => {
        expect(isSafeSocketPayloadObject(record)).toBe(true);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20942) },
    );
  });

  it("computeExponentialBackoffMs stays constant when baseMs === maxMs", () => {
    fc.assert(
      fc.property(fc.integer({ min: -10, max: 100 }), fc.integer({ min: 100, max: 5000 }), (attempt, fixed) => {
        expect(computeExponentialBackoffMs(attempt, { baseMs: fixed, maxMs: fixed })).toBe(fixed);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20943) },
    );
  });

  it("dedupeBatchApprovalItems is idempotent on its own fresh output", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.oneof(fc.string({ maxLength: 10 }), FORBIDDEN_ARB) }), { maxLength: 20 }),
        (items) => {
          const first = dedupeBatchApprovalItems(items, new Set());
          const second = dedupeBatchApprovalItems(first.fresh, new Set());
          expect(second.fresh.map((x) => x.id)).toEqual(first.fresh.map((x) => x.id));
          expect(second.skippedDuplicates).toBe(0);
          expect(second.skippedForbidden).toBe(0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20944) },
    );
  });

  it("classifyApprovalExpiry is monotone in remaining time buckets", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 7 * 86_400_000 }),
        fc.integer({ min: 1, max: 24 * 3_600_000 }),
        (offset1, extra) => {
          const soon = classifyApprovalExpiry(new Date(FIXED_NOW + offset1).toISOString(), FIXED_NOW);
          const later = classifyApprovalExpiry(new Date(FIXED_NOW + offset1 + extra).toISOString(), FIXED_NOW);
          const rank = (tone: string | undefined) => tone === "expired" ? 0 : tone === "soon" ? 1 : tone === "calm" ? 2 : 3;
          expect(rank(later?.tone)).toBeGreaterThanOrEqual(rank(soon?.tone));
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(20945) },
    );
  });
});
