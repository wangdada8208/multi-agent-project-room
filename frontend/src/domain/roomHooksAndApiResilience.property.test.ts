import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildDecisionLockKey,
  buildPaginatedUrl,
  buildSeatLockKey,
  clampMonotonicWindow,
  clampPageLimit,
  computeRetryDelayMs,
  createIdempotentActionLock,
  createRequestSequenceGuard,
  dedupeByIdStable,
  dedupeSenderOptions,
  encodePathSegment,
  formatPlainErrorMessage,
  hasInvalidatedRoomContext,
  hasSecretLeak,
  hasTechnicalJargon,
  isCurrentRequestSeq,
  isNonRetryableInviteStatus,
  isPlainObject,
  isRetryableHttpStatus,
  isSafeObjectKey,
  isSafeRedirectTarget,
  isScopedStateMatch,
  mapApiErrorToPlainChinese,
  maskAddress,
  mergeChecklistOutbox,
  mergePaginatedItems,
  mergeRoomSummariesSafe,
  mergeUniqueRevocations,
  mergeWorkStateSummaries,
  normalizeChatMessageList,
  normalizeRoomIdParam,
  normalizeSeatWorkStatePatch,
  redactSensitiveErrorText,
  resolveScopedValue,
  runWithActionLock,
  safeArray,
  safeNonNegativeInt,
  safeNullableString,
  safeOwnEntries,
  safeTrimmedString,
  sanitizeChecklistDedupeKey,
  sanitizeCursor,
  sanitizeStringRecord,
  sanitizeUserFacingJargon,
  shouldAcceptAsyncResult,
  shouldRunSyncTick,
  stripPrototypeKeys,
  toSafeRecord,
  validateNextCursor,
} from "./roomHooksAndApiResilience";

const FC_PARAMS = { seed: 20261221, numRuns: 60 } as const;

describe("roomHooksAndApiResilience property tests (fixed seed 20261221)", () => {
  it("toSafeRecord never emits forbidden prototype keys", () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.oneof(fc.string(), fc.constantFrom("__proto__", "constructor", "prototype")), fc.anything()),
        (input) => {
          const result = toSafeRecord(input);
          for (const key of Object.keys(result)) {
            expect(isSafeObjectKey(key)).toBe(true);
          }
          expect(Object.prototype.hasOwnProperty.call(result, "__proto__")).toBe(false);
          expect(Object.prototype.hasOwnProperty.call(result, "constructor")).toBe(false);
          expect(Object.prototype.hasOwnProperty.call(result, "prototype")).toBe(false);
        },
      ),
      FC_PARAMS,
    );
  });

  it("stripPrototypeKeys is idempotent", () => {
    fc.assert(
      fc.property(fc.dictionary(fc.string(), fc.string()), (obj) => {
        const once = stripPrototypeKeys(obj);
        const twice = stripPrototypeKeys(once as Record<string, unknown>);
        expect(twice).toEqual(once);
      }),
      FC_PARAMS,
    );
  });

  it("sanitizeStringRecord only retains string values and safe keys", () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.string(), fc.oneof(fc.string(), fc.integer(), fc.boolean(), fc.constant(null))),
        (obj) => {
          const cleaned = sanitizeStringRecord(obj);
          for (const [k, v] of Object.entries(cleaned)) {
            expect(isSafeObjectKey(k)).toBe(true);
            expect(typeof v).toBe("string");
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("mergeRoomSummariesSafe preserves existing safe entries on arbitrary incoming payloads", () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.string({ minLength: 1, maxLength: 16 }), fc.anything()),
        (incoming) => {
          const target: Record<string, Record<string, unknown>> = { stable: { room_id: "stable" } };
          mergeRoomSummariesSafe(target, incoming);
          for (const key of Object.keys(target)) {
            expect(isSafeObjectKey(key)).toBe(true);
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("normalizeRoomIdParam only returns clean bounded IDs without separators", () => {
    fc.assert(
      fc.property(fc.string(), (raw) => {
        const normalized = normalizeRoomIdParam(raw);
        if (normalized !== null) {
          expect(normalized.length).toBeGreaterThan(0);
          expect(normalized.length).toBeLessThanOrEqual(128);
          expect(normalized).not.toBe(".");
          expect(normalized).not.toBe("..");
          expect(normalized).not.toMatch(/[\/\\?#]/u);
        }
      }),
      FC_PARAMS,
    );
  });

  it("isSafeRedirectTarget never permits protocol-relative or external URLs", () => {
    fc.assert(
      fc.property(fc.string(), (candidate) => {
        if (isSafeRedirectTarget(candidate)) {
          expect(candidate.startsWith("/")).toBe(true);
          expect(candidate.startsWith("//")).toBe(false);
          expect(candidate.startsWith("/\\")).toBe(false);
        }
      }),
      FC_PARAMS,
    );
  });

  it("sanitizeCursor enforces trimmed length bound", () => {
    fc.assert(
      fc.property(fc.string(), (raw) => {
        const result = sanitizeCursor(raw);
        if (result !== undefined) {
          expect(result.length).toBeGreaterThan(0);
          expect(result.length).toBeLessThanOrEqual(512);
          expect(result).toBe(result.trim());
        }
      }),
      FC_PARAMS,
    );
  });

  it("clampPageLimit always stays within [min, max]", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.double(), fc.integer(), fc.constant(Number.NaN), fc.constant(Number.POSITIVE_INFINITY), fc.constant(Number.NEGATIVE_INFINITY)),
        fc.integer({ min: 1, max: 50 }),
        fc.integer({ min: 50, max: 500 }),
        (raw, min, max) => {
          const result = clampPageLimit(raw, min, min, max);
          expect(Number.isInteger(result)).toBe(true);
          expect(result).toBeGreaterThanOrEqual(min);
          expect(result).toBeLessThanOrEqual(max);
        },
      ),
      FC_PARAMS,
    );
  });

  it("buildPaginatedUrl embeds valid cursors without losing path prefix", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-zA-Z0-9_-]{1,24}$/u),
        fc.integer({ min: -50, max: 500 }),
        (cursor, limit) => {
          const url = buildPaginatedUrl("/api/v1/items", { cursor, limit });
          expect(url.startsWith("/api/v1/items?")).toBe(true);
          expect(url).toContain(`cursor=${encodeURIComponent(cursor)}`);
          const parsed = new URL(`https://example.test${url}`);
          const parsedLimit = Number(parsed.searchParams.get("limit"));
          expect(parsedLimit).toBeGreaterThanOrEqual(1);
          expect(parsedLimit).toBeLessThanOrEqual(200);
        },
      ),
      FC_PARAMS,
    );
  });

  it("validateNextCursor never yields the same cursor twice for a shared seen set", () => {
    fc.assert(
      fc.property(fc.array(fc.stringMatching(/^[a-z0-9_-]{1,12}$/u), { maxLength: 30 }), (cursors) => {
        const seen = new Set<string>();
        const emitted = new Set<string>();
        for (const nextCursor of cursors) {
          const res = validateNextCursor({ has_more: true, next_cursor: nextCursor }, seen);
          if (res.kind === "next") {
            expect(emitted.has(res.cursor)).toBe(false);
            emitted.add(res.cursor);
          } else {
            expect(res.kind).toBe("invalid");
          }
        }
      }),
      FC_PARAMS,
    );
  });

  it("dedupeByIdStable is idempotent and produces unique non-empty IDs", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.string({ maxLength: 6 }), val: fc.integer() }), { maxLength: 40 }),
        fc.constantFrom("first" as const, "last" as const),
        (items, prefer) => {
          const once = dedupeByIdStable(items, (x) => x.id, { prefer });
          const twice = dedupeByIdStable(once, (x) => x.id, { prefer });
          expect(twice).toEqual(once);
          const ids = once.map((x) => x.id);
          expect(new Set(ids).size).toBe(ids.length);
          expect(ids.every((id) => id.length > 0)).toBe(true);
        },
      ),
      FC_PARAMS,
    );
  });

  it("mergePaginatedItems produces sorted unique output for asc and desc orders", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.stringMatching(/^[a-z]{1,4}$/u), ts: fc.integer({ min: 0, max: 1_000_000 }) }), { maxLength: 25 }),
        fc.array(fc.record({ id: fc.stringMatching(/^[a-z]{1,4}$/u), ts: fc.integer({ min: 0, max: 1_000_000 }) }), { maxLength: 25 }),
        fc.constantFrom("asc" as const, "desc" as const),
        (a, b, sortOrder) => {
          const merged = mergePaginatedItems(a, b, (x) => x.id, { getTimestamp: (x) => x.ts, sortOrder });
          expect(new Set(merged.map((x) => x.id)).size).toBe(merged.length);
          for (let i = 1; i < merged.length; i += 1) {
            const prev = merged[i - 1]!.ts;
            const cur = merged[i]!.ts;
            expect(sortOrder === "asc" ? prev <= cur : prev >= cur).toBe(true);
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("clampMonotonicWindow is non-decreasing and bounded", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 500 }),
        fc.integer({ min: -50, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        (cur, delta, min) => {
          const max = 500;
          const next = clampMonotonicWindow(cur, delta, { min, max });
          expect(next).toBeGreaterThanOrEqual(min);
          expect(next).toBeLessThanOrEqual(max);
          expect(next).toBeGreaterThanOrEqual(Math.min(max, Math.max(min, cur)));
        },
      ),
      FC_PARAMS,
    );
  });

  it("mergeWorkStateSummaries never produces negative or NaN totals", () => {
    fc.assert(
      fc.property(
        fc.record({ working: fc.integer({ min: -20, max: 100 }), blocked: fc.integer({ min: -20, max: 100 }), needs_review: fc.integer({ min: -20, max: 100 }) }),
        fc.anything(),
        (base, incoming) => {
          const merged = mergeWorkStateSummaries(base, incoming);
          for (const v of [merged.working, merged.blocked, merged.needs_review]) {
            expect(Number.isInteger(v)).toBe(true);
            expect(v).toBeGreaterThanOrEqual(0);
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("mapApiErrorToPlainChinese never outputs technical jargon or secrets for any HTTP status", () => {
    fc.assert(
      fc.property(fc.integer({ min: 100, max: 599 }), fc.string({ maxLength: 60 }), (status, message) => {
        const mapped = mapApiErrorToPlainChinese({ status, message });
        expect(mapped.message.length).toBeGreaterThan(0);
        expect(hasTechnicalJargon(mapped.message)).toBe(false);
        expect(hasSecretLeak(mapped.message)).toBe(false);
      }),
      FC_PARAMS,
    );
  });

  it("sanitizeUserFacingJargon strips jargon across arbitrary mixed inputs", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom("XMTP", "MCP", "Webhook", "Hub API", "vault", "scope", "Bearer", "HTTP 502", "HTTP 429", "正常文本"), { maxLength: 10 }),
        (tokens) => {
          const cleaned = sanitizeUserFacingJargon(tokens.join(" "));
          expect(hasTechnicalJargon(cleaned)).toBe(false);
        },
      ),
      FC_PARAMS,
    );
  });

  it("redactSensitiveErrorText removes generated JWT/Bearer/key/address patterns", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[A-Za-z0-9]{16,32}$/u),
        (secret) => {
          const sample = `err Bearer ${secret} ghp_${secret} sk-${secret} 0x${secret.replace(/[^A-Fa-f0-9]/gu, "a").padEnd(20, "0")}`;
          const redacted = redactSensitiveErrorText(sample);
          expect(redacted).not.toContain(secret);
          expect(hasSecretLeak(redacted)).toBe(false);
        },
      ),
      FC_PARAMS,
    );
  });

  it("maskAddress never outputs raw 0x hex addresses", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[0-9a-fA-F]{10,40}$/u), (hex) => {
        expect(maskAddress(`0x${hex}`)).toBe("已绑定身份");
      }),
      FC_PARAMS,
    );
  });

  it("isRetryableHttpStatus and isNonRetryableInviteStatus are disjoint", () => {
    fc.assert(
      fc.property(fc.integer({ min: 100, max: 599 }), (status) => {
        expect(isRetryableHttpStatus(status) && isNonRetryableInviteStatus(status)).toBe(false);
      }),
      FC_PARAMS,
    );
  });

  it("request sequence guard strictly invalidates all earlier sequence numbers", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 40 }), (count) => {
        const guard = createRequestSequenceGuard();
        const seqs = Array.from({ length: count }, () => guard.next());
        for (let i = 0; i < seqs.length - 1; i += 1) {
          expect(guard.isLatest(seqs[i]!)).toBe(false);
        }
        expect(guard.isLatest(seqs[seqs.length - 1]!)).toBe(true);
        guard.invalidate();
        expect(guard.isLatest(seqs[seqs.length - 1]!)).toBe(false);
      }),
      FC_PARAMS,
    );
  });

  it("shouldAcceptAsyncResult accepts only exact latest non-cancelled same-room result", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 10 }),
        fc.integer({ min: 0, max: 10 }),
        fc.string({ maxLength: 8 }),
        fc.string({ maxLength: 8 }),
        fc.boolean(),
        (requestSeq, latestSeq, requestRoomId, activeRoomId, cancelled) => {
          const accepted = shouldAcceptAsyncResult({ requestSeq, latestSeq, requestRoomId, activeRoomId, cancelled });
          const expected = !cancelled
            && isCurrentRequestSeq(requestSeq, latestSeq)
            && isScopedStateMatch(requestRoomId, activeRoomId);
          expect(accepted).toBe(expected);
        },
      ),
      FC_PARAMS,
    );
  });

  it("computeRetryDelayMs is monotonic non-decreasing and bounded by maxMs", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 20 }),
        fc.integer({ min: 50, max: 1000 }),
        fc.integer({ min: 1000, max: 60_000 }),
        (attempt, baseMs, maxMs) => {
          const d1 = computeRetryDelayMs(attempt, { baseMs, maxMs });
          const d2 = computeRetryDelayMs(attempt + 1, { baseMs, maxMs });
          expect(d1).toBeGreaterThanOrEqual(baseMs);
          expect(d2).toBeGreaterThanOrEqual(d1);
          expect(d2).toBeLessThanOrEqual(maxMs);
        },
      ),
      FC_PARAMS,
    );
  });

  it("idempotent action lock grants exclusivity per key until released", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-z0-9:_-]{1,20}$/u), (key) => {
        const lock = createIdempotentActionLock();
        expect(lock.tryAcquire(key)).toBe(true);
        expect(lock.tryAcquire(key)).toBe(false);
        expect(lock.isLocked(key)).toBe(true);
        lock.release(key);
        expect(lock.isLocked(key)).toBe(false);
        expect(lock.tryAcquire(key)).toBe(true);
      }),
      FC_PARAMS,
    );
  });

  it("decision and seat lock keys differentiate distinct rooms and actions", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-z0-9]{1,8}$/u),
        fc.stringMatching(/^[a-z0-9]{1,8}$/u),
        (room, id) => {
          expect(buildDecisionLockKey(room, id, "approve")).not.toBe(buildDecisionLockKey(room, id, "deny"));
          expect(buildSeatLockKey(room, id, "remove")).not.toBe(buildSeatLockKey(room, id, "pause"));
        },
      ),
      FC_PARAMS,
    );
  });

  it("shouldRunSyncTick returns true only when active, idle, and visible", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (cancelled, running, hidden) => {
        expect(shouldRunSyncTick({ cancelled, running, hidden })).toBe(!cancelled && !running && !hidden);
      }),
      FC_PARAMS,
    );
  });

  it("dedupeSenderOptions produces unique trimmed IDs", () => {
    fc.assert(
      fc.property(
        fc.array(fc.tuple(fc.string({ maxLength: 8 }), fc.string({ maxLength: 20 })), { maxLength: 25 }),
        (entries) => {
          const deduped = dedupeSenderOptions(entries);
          const ids = deduped.map(([id]) => id);
          expect(new Set(ids).size).toBe(ids.length);
          expect(ids.every((id) => id.length > 0 && id === id.trim())).toBe(true);
        },
      ),
      FC_PARAMS,
    );
  });

  it("normalizeSeatWorkStatePatch preserves row count and updates only target seat", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ seatId: fc.stringMatching(/^s[0-9]$/u), workState: fc.constantFrom("idle", "working", "blocked") }), { maxLength: 15 }),
        fc.stringMatching(/^s[0-9]$/u),
        (rows, targetSeatId) => {
          const next = normalizeSeatWorkStatePatch(rows, targetSeatId, "idle");
          expect(next).toHaveLength(rows.length);
          for (let i = 0; i < rows.length; i += 1) {
            if (rows[i]!.seatId === targetSeatId) {
              expect(next[i]!.workState).toBe("idle");
            } else {
              expect(next[i]!.workState).toBe(rows[i]!.workState);
            }
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("normalizeChatMessageList rejects non-object elements safely", () => {
    fc.assert(
      fc.property(fc.array(fc.anything(), { maxLength: 20 }), (raw) => {
        const cleaned = normalizeChatMessageList(raw);
        for (const item of cleaned) {
          expect(typeof item).toBe("object");
          expect(item).not.toBeNull();
          expect(Array.isArray(item)).toBe(false);
        }
      }),
      FC_PARAMS,
    );
  });

  it("mergeChecklistOutbox isolates strictly to requested roomId with unique eventIds", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ eventId: fc.string({ maxLength: 6 }), roomId: fc.constantFrom("r1", "r2") }), { maxLength: 20 }),
        fc.array(fc.record({ eventId: fc.string({ maxLength: 6 }), roomId: fc.constantFrom("r1", "r2") }), { maxLength: 20 }),
        fc.constantFrom("r1", "r2"),
        (a, b, roomId) => {
          const merged = mergeChecklistOutbox(a, b, roomId);
          expect(merged.every((item) => item.roomId === roomId && item.eventId.length > 0)).toBe(true);
          expect(new Set(merged.map((item) => item.eventId)).size).toBe(merged.length);
        },
      ),
      FC_PARAMS,
    );
  });

  it("sanitizeChecklistDedupeKey emits only bounded safe characters", () => {
    fc.assert(
      fc.property(fc.string(), (raw) => {
        const cleaned = sanitizeChecklistDedupeKey(raw);
        if (cleaned !== null) {
          expect(cleaned.length).toBeGreaterThan(0);
          expect(cleaned.length).toBeLessThanOrEqual(80);
          expect(cleaned).toMatch(/^[a-zA-Z0-9_-]+$/u);
        }
      }),
      FC_PARAMS,
    );
  });

  it("mergeUniqueRevocations keeps only revoking matching unique records", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.stringMatching(/^rev[0-5]$/u),
            status: fc.constantFrom("revoking", "revoked", "failed"),
            target_seat_id: fc.constantFrom("s1", "s2", null),
            target_user_id: fc.constantFrom("u1", "u2", null),
          }),
          { maxLength: 20 },
        ),
        (rows) => {
          const merged = mergeUniqueRevocations(rows, "s1", "u1");
          expect(new Set(merged.map((r) => r.id)).size).toBe(merged.length);
          for (const row of merged) {
            expect(row.status).toBe("revoking");
            expect(row.target_seat_id === "s1" || row.target_user_id === "u1").toBe(true);
          }
        },
      ),
      FC_PARAMS,
    );
  });
});

describe("additional algebraic invariants (fixed seed 20261221)", () => {
  it("safeNonNegativeInt never returns negative or non-integer values", () => {
    fc.assert(
      fc.property(fc.anything(), fc.integer({ min: 0, max: 50 }), (raw, fallback) => {
        const result = safeNonNegativeInt(raw, fallback);
        expect(Number.isInteger(result)).toBe(true);
        expect(result).toBeGreaterThanOrEqual(0);
      }),
      FC_PARAMS,
    );
  });

  it("safeTrimmedString falls back whenever input is blank or non-string", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.string(), fc.constant(null), fc.constant(undefined), fc.integer()),
        fc.string({ minLength: 1, maxLength: 12 }),
        (raw, fallback) => {
          const result = safeTrimmedString(raw, fallback);
          if (typeof raw === "string" && raw.trim().length > 0) {
            expect(result).toBe(raw.trim());
          } else {
            expect(result).toBe(fallback);
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("safeNullableString returns null for every non-string input", () => {
    fc.assert(
      fc.property(fc.anything(), (raw) => {
        const result = safeNullableString(raw);
        if (typeof raw === "string") {
          expect(result).toBe(raw);
        } else {
          expect(result).toBeNull();
        }
      }),
      FC_PARAMS,
    );
  });

  it("safeArray always returns a fresh array copy", () => {
    fc.assert(
      fc.property(fc.array(fc.integer(), { maxLength: 20 }), (arr) => {
        const copy = safeArray(arr);
        expect(copy).toEqual(arr);
        expect(copy).not.toBe(arr);
      }),
      FC_PARAMS,
    );
  });

  it("safeOwnEntries never includes forbidden prototype keys", () => {
    fc.assert(
      fc.property(
        fc.dictionary(fc.oneof(fc.string(), fc.constantFrom("__proto__", "constructor", "prototype")), fc.integer()),
        (obj) => {
          const entries = safeOwnEntries(obj);
          expect(entries.every(([k]) => isSafeObjectKey(k))).toBe(true);
        },
      ),
      FC_PARAMS,
    );
  });

  it("encodePathSegment always round-trips safe trimmed values through decodeURIComponent", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-zA-Z0-9._:/?#@!$&'()*+,;=-]{1,24}$/u), (raw) => {
        fc.pre(raw !== "." && raw !== "..");
        expect(decodeURIComponent(encodePathSegment(raw))).toBe(raw);
      }),
      FC_PARAMS,
    );
  });

  it("formatPlainErrorMessage never exceeds 200 characters or leaks jargon", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 400 }), fc.string({ maxLength: 80 }), (msg, fb) => {
        const output = formatPlainErrorMessage(new Error(msg), fb);
        expect(output.length).toBeGreaterThan(0);
        expect(output.length).toBeLessThanOrEqual(200);
        expect(hasSecretLeak(output)).toBe(false);
      }),
      FC_PARAMS,
    );
  });

  it("resolveScopedValue returns entry iff roomId matches active room", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 10 }), fc.string({ maxLength: 10 }), fc.string({ maxLength: 20 }), (r1, r2, text) => {
        const entry = { roomId: r1, text };
        const resolved = resolveScopedValue(entry, r2);
        if (r1 && r2 && r1 === r2) {
          expect(resolved).toBe(entry);
        } else {
          expect(resolved).toBeNull();
        }
      }),
      FC_PARAMS,
    );
  });

  it("hasInvalidatedRoomContext matches trimmed inequality", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 12 }), fc.string({ maxLength: 12 }), (a, b) => {
        expect(hasInvalidatedRoomContext(a, b)).toBe(a.trim() !== b.trim());
      }),
      FC_PARAMS,
    );
  });

  it("runWithActionLock always releases lock even on synchronous or async failure", async () => {
    await fc.assert(
      fc.asyncProperty(fc.stringMatching(/^[a-z0-9_-]{1,12}$/u), fc.boolean(), async (key, shouldFail) => {
        const lock = createIdempotentActionLock();
        if (shouldFail) {
          await expect(runWithActionLock(lock, key, async () => { throw new Error("fail"); })).rejects.toThrow("fail");
        } else {
          const outcome = await runWithActionLock(lock, key, async () => 42);
          expect(outcome).toEqual({ executed: true, value: 42 });
        }
        expect(lock.isLocked(key)).toBe(false);
        expect(lock.size()).toBe(0);
      }),
      { seed: 20261221, numRuns: 30 },
    );
  });

  it("dedupeByIdStable with first keeps the earliest value per id", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.stringMatching(/^[a-e]$/u), idx: fc.integer() }), { maxLength: 25 }),
        (items) => {
          const firstMap = new Map<string, number>();
          for (const item of items) {
            if (!firstMap.has(item.id)) firstMap.set(item.id, item.idx);
          }
          const deduped = dedupeByIdStable(items, (x) => x.id, { prefer: "first" });
          for (const item of deduped) {
            expect(item.idx).toBe(firstMap.get(item.id));
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("dedupeByIdStable with last keeps the latest value per id", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.stringMatching(/^[a-e]$/u), idx: fc.integer() }), { maxLength: 25 }),
        (items) => {
          const lastMap = new Map<string, number>();
          for (const item of items) {
            lastMap.set(item.id, item.idx);
          }
          const deduped = dedupeByIdStable(items, (x) => x.id, { prefer: "last" });
          for (const item of deduped) {
            expect(item.idx).toBe(lastMap.get(item.id));
          }
        },
      ),
      FC_PARAMS,
    );
  });

  it("isPlainObject never accepts primitives or arrays", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.string(), fc.integer(), fc.boolean(), fc.constant(null), fc.constant(undefined), fc.array(fc.integer())),
        (value) => {
          expect(isPlainObject(value)).toBe(false);
        },
      ),
      FC_PARAMS,
    );
  });
});
