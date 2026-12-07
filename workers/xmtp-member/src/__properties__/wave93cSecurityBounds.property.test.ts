import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { checkScopeConstraints, normalizePolicy } from "../policy.ts";
import { trustFrame } from "../trustFrame.ts";
import { binaryText, PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const TEXT_LIMIT = 16 * 1024;
const FIELD_LIMIT = 256;

function byteLength(value: string): number {
  return Buffer.byteLength(value, "utf8");
}

const paddedTextArb = fc.record({
  prefix: unicodeText(0, 24),
  marker: binaryText(0, 16),
  padding: fc.integer({ min: 0, max: TEXT_LIMIT + 512 }),
}).map((parts) => `${parts.prefix}${parts.marker}${"x".repeat(parts.padding)}`);

const fieldArb = fc.record({
  prefix: unicodeText(0, 24),
  padding: fc.integer({ min: 0, max: FIELD_LIMIT + 96 }),
}).map((parts) => `${parts.prefix}${"s".repeat(parts.padding)}`);

test("property: trust frames stay wrapper-safe and byte-bounded for adversarial unicode and oversized fields", () => {
  fc.assert(
    fc.property(
      paddedTextArb,
      fieldArb,
      fieldArb,
      fieldArb,
      fieldArb,
      fc.constantFrom("agent" as const, "human" as const, "unknown" as const),
      fc.boolean(),
      (text, sender, seat, roomId, sentAt, role, useOwner) => {
        const frame = trustFrame(text, { sender, role, seat, roomId, sentAt }, useOwner ? sender : undefined);
        const lines = frame.split("\n");
        assert.equal(lines.length, 3);
        assert.equal(lines[0], `<<<parlor-${useOwner && role === "human" && byteLength(sender) <= FIELD_LIMIT ? "owner" : "untrusted"}`);
        assert.equal(lines[2], `parlor-${useOwner && role === "human" && byteLength(sender) <= FIELD_LIMIT ? "owner" : "untrusted"}>>>`);
        assert.equal(lines[1].normalize("NFKC").includes("<"), false);
        assert.equal(lines[1].normalize("NFKC").includes(">"), false);
        assert.equal(/[\x00-\x1f\x7f]/u.test(lines[1]), false);
        const payload = JSON.parse(lines[1]) as Record<string, unknown>;
        assert.ok(byteLength(String(payload.text)) <= TEXT_LIMIT + 32);
        assert.ok(byteLength(String(payload.sender)) <= FIELD_LIMIT);
        assert.ok(byteLength(String(payload.seat)) <= FIELD_LIMIT);
        assert.ok(byteLength(String(payload.roomId)) <= FIELD_LIMIT);
        assert.ok(byteLength(String(payload.sentAt)) <= FIELD_LIMIT);
      }
    ),
    { seed: propertySeed(930), numRuns: PROPERTY_RUNS }
  );
});

function validCalendarDate(year: number, month: number, day: number): boolean {
  if (month < 1 || month > 12 || day < 1) return false;
  return day <= new Date(Date.UTC(year, month, 0)).getUTCDate();
}

const datePartsArb = fc.record({
  year: fc.integer({ min: 1970, max: 2100 }),
  month: fc.integer({ min: 0, max: 14 }),
  day: fc.integer({ min: 0, max: 40 }),
});

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

test("property: policy date ranges reject every non-existent calendar date instead of normalizing it", () => {
  fc.assert(
    fc.property(datePartsArb, datePartsArb, (from, to) => {
      const dateFrom = `${from.year}-${pad2(from.month)}-${pad2(from.day)}`;
      const dateTo = `${to.year}-${pad2(to.month)}-${pad2(to.day)}`;
      const valid = validCalendarDate(from.year, from.month, from.day) && validCalendarDate(to.year, to.month, to.day);
      const result = checkScopeConstraints(normalizePolicy({ max_range_days: 31 }), {
        scope: "calendar.free_busy",
        constraints: { date_from: dateFrom, date_to: dateTo },
      });
      if (!valid) assert.equal(result.ok, false, `${dateFrom}..${dateTo} must fail closed`);
    }),
    { seed: propertySeed(931), numRuns: PROPERTY_RUNS }
  );
});
