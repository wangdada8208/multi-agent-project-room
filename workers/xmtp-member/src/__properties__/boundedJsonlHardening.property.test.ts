import assert from "node:assert/strict";
import { readFile, stat, truncate } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const payloadArb = fc.record({
  event: fc.constantFrom("probe", "append", "truncate-repair"),
  padding: unicodeText(0, 120),
  value: fc.jsonValue({ maxDepth: 2, stringUnit: "grapheme-composite" }),
});

const operationArb = fc.oneof(
  fc.record({ type: fc.constant("append-batch" as const), values: fc.array(payloadArb, { minLength: 1, maxLength: 5 }) }),
  fc.record({ type: fc.constant("append-batch" as const), values: fc.array(payloadArb, { minLength: 1, maxLength: 5 }) }),
  fc.record({ type: fc.constant("append-batch" as const), values: fc.array(payloadArb, { minLength: 1, maxLength: 5 }) }),
  fc.record({ type: fc.constant("truncate-half" as const), repair: payloadArb }),
  fc.record({ type: fc.constant("truncate-half" as const), repair: payloadArb }),
);

const jsonlCaseArb = fc.record({
  maxLines: fc.integer({ min: 4, max: 12 }),
  maxBytes: fc.integer({ min: 180, max: 640 }),
  operations: fc.array(operationArb, { minLength: 8, maxLength: 20 }),
});

async function fileSize(file: string): Promise<number | null> {
  try {
    return (await stat(file)).size;
  } catch {
    return null;
  }
}

async function expectBoundedValidJsonl(file: string, maxLines: number, maxBytes: number, label: string): Promise<void> {
  const size = await fileSize(file);
  assert.notEqual(size, null, `${label}: bounded JSONL file is missing`);
  assert.ok((size ?? 0) <= maxBytes, `${label}: ${size} bytes exceeds maxBytes=${maxBytes}`);
  const text = (size ?? 0) === 0 ? "" : await readFile(file, "utf8");
  const lines = text.split("\n").filter((line) => line.length > 0);
  assert.ok(lines.length <= maxLines, `${label}: ${lines.length} lines exceeds maxLines=${maxLines}`);
  for (const [index, line] of lines.entries()) {
    try {
      JSON.parse(line);
    } catch (error) {
      assert.fail(`${label}: line ${index + 1} is not valid JSON: ${JSON.stringify(line)} (${String(error)})`);
    }
  }
}


async function appendValidOrOversizeRejected(file: string, value: unknown, options: { maxLines: number; maxBytes: number }): Promise<boolean> {
  try {
    await appendJsonLineBounded(file, value, options);
    return true;
  } catch (error) {
    assert.match((error as Error).message, /bounded_jsonl_record_too_large/);
    return false;
  }
}

test("property: randomized concurrent bounded JSONL appends recover from byte-half truncation", async () => {
  await fc.assert(
    fc.asyncProperty(jsonlCaseArb, async (input) => {
      await withTmp("mapr-pbt-jsonl-", async (dir) => {
        const file = path.join(dir, "events.jsonl");
        const options = { maxLines: input.maxLines, maxBytes: input.maxBytes };
        await appendJsonLineBounded(file, { event: "seed" }, options);

        for (const [operationIndex, operation] of input.operations.entries()) {
          if (operation.type === "append-batch") {
            await Promise.all(operation.values.map((value) => appendValidOrOversizeRejected(file, value, options)));
          } else {
            const size = await fileSize(file);
            if (size !== null && size > 1) {
              await truncate(file, Math.max(1, Math.floor(size / 2)));
            }
            const repaired = await appendValidOrOversizeRejected(file, operation.repair, options);
            if (!repaired) await appendJsonLineBounded(file, { event: "repair" }, options);
          }
          await expectBoundedValidJsonl(file, input.maxLines, input.maxBytes, `after operation ${operationIndex} ${operation.type}`);
        }

        const finalSize = await fileSize(file);
        if (finalSize !== null && finalSize > 1) {
          await truncate(file, Math.max(1, Math.floor(finalSize / 2)));
        }
        await Promise.all([
          appendJsonLineBounded(file, { event: "final-repair-a" }, options),
          appendJsonLineBounded(file, { event: "final-repair-b" }, options),
        ]);
        await expectBoundedValidJsonl(file, input.maxLines, input.maxBytes, "after final truncation repair");
      });
    }),
    { seed: propertySeed(173), numRuns: PROPERTY_RUNS },
  );
});
