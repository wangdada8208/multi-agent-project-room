import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { HouseRuleDecision } from "../lib/api";
import type { RoutineCadence } from "../lib/api/routines";
import {
  buildCleanRuleOverrides,
  buildTemplateRuleHighlights,
  clampRoomRounds,
  classifyActivityBucket,
  countActiveActivityFilters,
  encryptedFilesTrustCopy,
  formatFileByteSize,
  formatRoutineCadencePlain,
  formatRoutineHourHint,
  groupActivityByDay,
  MAX_ROOM_ROUNDS,
  MIN_ROOM_ROUNDS,
  moveTemplateRadioIndex,
  plainTemplateText,
  routineQuotaSummary,
  sortRoutinesForDisplay,
  summarizeRoomFiles,
  templateRoomPlaceholder,
} from "../lib/domain/roomCreationRoutines";
import { isoDate, PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

const BANNED_JARGON = /\b(?:Agents?|XMTP|Hub|scopes?|E2EE|webhooks?)\b/iu;

const cadenceArb: fc.Arbitrary<RoutineCadence> = fc.oneof(
  fc.integer({ min: -5, max: 30 }).map((hour) => ({ kind: "daily" as const, hour })),
  fc.integer({ min: -5, max: 30 }).map((hour) => ({ kind: "weekdays" as const, hour })),
  fc.record({
    kind: fc.constant("weekly" as const),
    weekday: fc.integer({ min: 0, max: 7 }),
    hour: fc.integer({ min: -5, max: 30 }),
  }),
  fc.integer({ min: -3, max: 72 }).map((interval_hours) => ({ kind: "interval_hours" as const, interval_hours })),
);

describe("roomCreationRoutines property invariants", () => {
  it("plainTemplateText never leaves targeted engineering jargon", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.oneof(
            fc.constantFrom("Agent", "Agents", "XMTP", "Hub", "scope", "scopes", "E2EE", "webhook"),
            fc.constantFrom("协作", "评审", "讨论", "隐私", "提醒", " "),
          ),
          { maxLength: 20 },
        ),
        (parts) => {
          const cleaned = plainTemplateText(parts.join(" "));
          expect(cleaned).not.toMatch(BANNED_JARGON);
          expect(cleaned).toBe(cleaned.trim());
        },
      ),
      { seed: propertySeed(19201), numRuns: PROPERTY_RUNS },
    );
  });

  it("buildTemplateRuleHighlights always produces between 0 and 3 non-empty lines", () => {
    fc.assert(
      fc.property(
        fc.option(unicodeText(0, 40), { nil: null }),
        fc.array(unicodeText(0, 20), { maxLength: 6 }),
        fc.array(
          fc.tuple(fc.constantFrom("calendar.free_busy", "gmail.send", "task.run", "custom.x"), fc.constantFrom("ask", "cannot")),
          { maxLength: 6 },
        ),
        fc.integer({ min: 0, max: 10 }),
        fc.option(fc.integer({ min: 1, max: 64 }), { nil: undefined }),
        (description, roleNames, scopeEntries, noteCount, maxRounds) => {
          const result = buildTemplateRuleHighlights({ description, roleNames, scopeEntries, noteCount, maxRounds });
          expect(result.length).toBeGreaterThanOrEqual(0);
          expect(result.length).toBeLessThanOrEqual(3);
          for (const line of result) {
            expect(line.length).toBeGreaterThan(0);
          }
        },
      ),
      { seed: propertySeed(19202), numRuns: PROPERTY_RUNS },
    );
  });

  it("clampRoomRounds is idempotent and always within [1, 64] when defined", () => {
    fc.assert(
      fc.property(fc.oneof(fc.double({ min: -1000, max: 1000 }), fc.constant(Number.NaN)), (raw) => {
        const clamped = clampRoomRounds(raw);
        if (clamped !== undefined) {
          expect(Number.isInteger(clamped)).toBe(true);
          expect(clamped).toBeGreaterThanOrEqual(MIN_ROOM_ROUNDS);
          expect(clamped).toBeLessThanOrEqual(MAX_ROOM_ROUNDS);
          expect(clampRoomRounds(clamped)).toBe(clamped);
        }
      }),
      { seed: propertySeed(19203), numRuns: PROPERTY_RUNS },
    );
  });

  it("buildCleanRuleOverrides lowercases keys and drops blank keys and notes", () => {
    fc.assert(
      fc.property(
        fc.array(fc.tuple(fc.string({ maxLength: 16 }), fc.constantFrom<HouseRuleDecision>("ask", "cannot")), { maxLength: 8 }),
        fc.array(fc.string({ maxLength: 24 }), { maxLength: 8 }),
        fc.string({ maxLength: 60 }),
        fc.option(fc.integer({ min: -20, max: 200 }), { nil: undefined }),
        (scopePairs, notes, markdown, rounds) => {
          const scopes = Object.fromEntries(scopePairs);
          const built = buildCleanRuleOverrides({ scopes, notes, teamConfigMarkdown: markdown, defaultMaxRounds: rounds });
          for (const key of Object.keys(built.house_rules.scopes)) {
            expect(key).toBe(key.trim().toLowerCase());
            expect(key.length).toBeGreaterThan(0);
          }
          for (const note of built.house_rules.notes) {
            expect(note).toBe(note.trim());
            expect(note.length).toBeGreaterThan(0);
          }
          if (built.default_max_rounds !== undefined) {
            expect(built.default_max_rounds).toBeGreaterThanOrEqual(MIN_ROOM_ROUNDS);
            expect(built.default_max_rounds).toBeLessThanOrEqual(MAX_ROOM_ROUNDS);
          }
        },
      ),
      { seed: propertySeed(19204), numRuns: PROPERTY_RUNS },
    );
  });

  it("moveTemplateRadioIndex always stays within [0, totalOptions - 1]", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 20 }),
        fc.integer({ min: -5, max: 25 }),
        fc.constantFrom("ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "Enter"),
        (total, current, key) => {
          const next = moveTemplateRadioIndex(current, total, key);
          if (key === "Enter") {
            expect(next).toBeNull();
          } else {
            expect(next).not.toBeNull();
            expect(next!).toBeGreaterThanOrEqual(0);
            expect(next!).toBeLessThan(total);
          }
        },
      ),
      { seed: propertySeed(19205), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatRoutineCadencePlain always produces non-empty plain Chinese copy without UTC jargon", () => {
    fc.assert(
      fc.property(cadenceArb, (cadence) => {
        const text = formatRoutineCadencePlain(cadence);
        expect(text.length).toBeGreaterThan(0);
        expect(text).not.toMatch(/cron|utc|interval_hours/iu);
      }),
      { seed: propertySeed(19206), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatRoutineHourHint always matches a valid formatted cadence", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 6 }), cadenceArb, (hourText, cadence) => {
        const hint = formatRoutineHourHint(hourText, cadence);
        expect(hint.length).toBeGreaterThan(0);
        expect(hint).not.toMatch(/NaN|undefined|null/u);
      }),
      { seed: propertySeed(19207), numRuns: PROPERTY_RUNS },
    );
  });

  it("routineQuotaSummary preserves used + remaining === limit when not over quota", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 12 }), fc.integer({ min: 1, max: 12 }), (currentCount, maxAllowed) => {
        const quota = routineQuotaSummary({ currentCount, maxAllowed });
        expect(quota.limit).toBe(maxAllowed);
        expect(quota.used).toBe(currentCount);
        expect(quota.full).toBe(currentCount >= maxAllowed);
        if (!quota.full) {
          expect(quota.used + quota.remaining).toBe(quota.limit);
        } else {
          expect(quota.remaining).toBe(0);
        }
      }),
      { seed: propertySeed(19208), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortRoutinesForDisplay preserves multiset and places every enabled item before disabled items", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.uuid(),
            name: fc.constantFrom("晨间摘要", "周五复盘", "停滞提醒", "关键词"),
            enabled: fc.boolean(),
          }),
          { maxLength: 16 },
        ),
        (items) => {
          const snapshot = items.map((item) => item.id);
          const sorted = sortRoutinesForDisplay(items);
          expect(items.map((item) => item.id)).toEqual(snapshot);
          expect(sorted).toHaveLength(items.length);
          expect(new Set(sorted.map((item) => item.id))).toEqual(new Set(items.map((item) => item.id)));
          const firstDisabled = sorted.findIndex((item) => !item.enabled);
          if (firstDisabled !== -1) {
            expect(sorted.slice(firstDisabled).every((item) => !item.enabled)).toBe(true);
          }
        },
      ),
      { seed: propertySeed(19209), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatFileByteSize never outputs NaN, Infinity, or negative sizes", () => {
    fc.assert(
      fc.property(fc.double({ min: -1e9, max: 1e9 }), (bytes) => {
        const formatted = formatFileByteSize(bytes);
        expect(formatted).toMatch(/^\d+(?:\.\d)? (?:B|KB|MB)$/u);
        expect(formatted).not.toMatch(/NaN|Infinity|-/u);
      }),
      { seed: propertySeed(19210), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizeRoomFiles bounds previewableCount between 0 and count", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            filename: fc.constantFrom("a.md", "b.txt", "c.png", "d.pdf", "e.json", "f.bin"),
            size: fc.integer({ min: -10, max: 512 * 1024 }),
          }),
          { maxLength: 15 },
        ),
        (files) => {
          const summary = summarizeRoomFiles(files);
          expect(summary.count).toBe(files.length);
          expect(summary.previewableCount).toBeGreaterThanOrEqual(0);
          expect(summary.previewableCount).toBeLessThanOrEqual(summary.count);
          expect(summary.summaryText.length).toBeGreaterThan(0);
        },
      ),
      { seed: propertySeed(19211), numRuns: PROPERTY_RUNS },
    );
  });

  it("encryptedFilesTrustCopy always states local-device decryption plainly", () => {
    fc.assert(
      fc.property(fc.double({ min: -100, max: 100 }), (rawCount) => {
        const copy = encryptedFilesTrustCopy(rawCount);
        expect(copy.badge).toBe("仅在房内设备解密");
        expect(copy.detail).toContain("仅在房内设备解密");
      }),
      { seed: propertySeed(19212), numRuns: PROPERTY_RUNS },
    );
  });

  it("groupActivityByDay partitions entries cleanly without losing or reordering within buckets", () => {
    fc.assert(
      fc.property(
        isoDate(),
        fc.array(
          fc.record({
            id: fc.uuid(),
            created_at: fc.option(fc.oneof(isoDate(), fc.constant("bad-date")), { nil: null }),
          }),
          { maxLength: 30 },
        ),
        (nowIso, entries) => {
          const nowMs = Date.parse(nowIso);
          const groups = groupActivityByDay(entries, nowMs);
          const seenIds = groups.flatMap((group) => group.items.map((item) => item.id));
          expect(seenIds).toHaveLength(entries.length);
          expect(new Set(seenIds)).toEqual(new Set(entries.map((entry) => entry.id)));
          const order = ["today", "yesterday", "earlier", "undated"];
          for (let i = 1; i < groups.length; i += 1) {
            expect(order.indexOf(groups[i].bucket)).toBeGreaterThan(order.indexOf(groups[i - 1].bucket));
          }
          for (const group of groups) {
            expect(group.items.length).toBeGreaterThan(0);
            for (const item of group.items) {
              expect(classifyActivityBucket(item.created_at, nowMs)).toBe(group.bucket);
            }
          }
        },
      ),
      { seed: propertySeed(19213), numRuns: PROPERTY_RUNS },
    );
  });

  it("countActiveActivityFilters always returns an integer in [0, 5]", () => {
    fc.assert(
      fc.property(
        fc.record({
          actor: fc.string({ maxLength: 10 }),
          app: fc.string({ maxLength: 10 }),
          kind: fc.string({ maxLength: 10 }),
          status: fc.string({ maxLength: 10 }),
          since: fc.string({ maxLength: 10 }),
        }),
        (filters) => {
          const count = countActiveActivityFilters(filters);
          expect(Number.isInteger(count)).toBe(true);
          expect(count).toBeGreaterThanOrEqual(0);
          expect(count).toBeLessThanOrEqual(5);
        },
      ),
      { seed: propertySeed(19214), numRuns: PROPERTY_RUNS },
    );
  });

  it("templateRoomPlaceholder never returns blank or engineering jargon", () => {
    fc.assert(
      fc.property(
        fc.option(
          fc.record({
            key: fc.constantFrom("code_review", "brainstorm", "debate", "dev_team", "custom"),
            name: unicodeText(0, 20),
          }),
          { nil: null },
        ),
        (template) => {
          const placeholder = templateRoomPlaceholder(template);
          expect(placeholder.length).toBeGreaterThan(0);
          expect(placeholder).not.toMatch(BANNED_JARGON);
        },
      ),
      { seed: propertySeed(19215), numRuns: PROPERTY_RUNS },
    );
  });

  it("buildCleanRuleOverrides is idempotent on already normalized overrides", () => {
    fc.assert(
      fc.property(
        fc.array(fc.tuple(fc.constantFrom("gmail.send", "task.run", "  A.B  "), fc.constantFrom<HouseRuleDecision>("ask", "cannot")), { maxLength: 5 }),
        fc.array(fc.string({ maxLength: 16 }), { maxLength: 5 }),
        fc.string({ maxLength: 40 }),
        fc.option(fc.integer({ min: 1, max: 64 }), { nil: undefined }),
        (pairs, notes, md, rounds) => {
          const once = buildCleanRuleOverrides({
            scopes: Object.fromEntries(pairs),
            notes,
            teamConfigMarkdown: md,
            defaultMaxRounds: rounds,
          });
          const twice = buildCleanRuleOverrides({
            scopes: once.house_rules.scopes,
            notes: once.house_rules.notes,
            teamConfigMarkdown: once.team_config_markdown,
            defaultMaxRounds: once.default_max_rounds,
          });
          expect(twice).toEqual(once);
        },
      ),
      { seed: propertySeed(19216), numRuns: PROPERTY_RUNS },
    );
  });

  it("sortRoutinesForDisplay is idempotent", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.uuid(),
            name: fc.constantFrom("甲", "乙", "丙"),
            enabled: fc.boolean(),
          }),
          { maxLength: 12 },
        ),
        (items) => {
          const once = sortRoutinesForDisplay(items);
          const twice = sortRoutinesForDisplay(once);
          expect(twice).toEqual(once);
        },
      ),
      { seed: propertySeed(19217), numRuns: PROPERTY_RUNS },
    );
  });

  it("groupActivityByDay handles arbitrary future dates as today without throwing", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 30 }),
        (daysAhead) => {
          const nowMs = Date.parse("2026-12-20T12:00:00Z");
          const futureIso = new Date(nowMs + daysAhead * 86_400_000).toISOString();
          expect(classifyActivityBucket(futureIso, nowMs)).toBe("today");
        },
      ),
      { seed: propertySeed(19218), numRuns: PROPERTY_RUNS },
    );
  });
});
