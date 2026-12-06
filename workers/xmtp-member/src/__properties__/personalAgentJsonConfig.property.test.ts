import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { upsertJsonServer, removeJsonServer } from "../configWrite/jsonConfig.ts";
import { ConfigWriteError } from "../configWrite/types.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

type JsonObject = Record<string, fc.JsonValue>;
type ServerPath = readonly [string, ...string[]];
type JsonOperation =
  | { type: "upsert"; seatId: string; entry: fc.JsonValue }
  | { type: "remove"; seatId: string };

const serverPathArb: fc.Arbitrary<ServerPath> = fc.constantFrom(
  ["mcpServers"] as ServerPath,
  ["mcp", "servers"] as ServerPath,
  ["tools", "mcp", "servers"] as ServerPath,
);

function normalizeJson(value: fc.JsonValue): fc.JsonValue {
  return JSON.parse(JSON.stringify(value)) as fc.JsonValue;
}

const jsonValueArb = fc.jsonValue({ maxDepth: 3, stringUnit: "grapheme-composite" }).map(normalizeJson);
const unmanagedKeyArb = fc.oneof(
  unicodeText(1, 14),
  fc.constantFrom("third-party", "服务", "🔑 key", "null", "a b", "üñï", "owner\\quote\"key"),
).filter((key) => !key.startsWith("parlor-"));
const serverEntriesArb = fc.uniqueArray(fc.tuple(unmanagedKeyArb, jsonValueArb), {
  minLength: 1,
  maxLength: 5,
  selector: (entry) => entry[0],
});
const outsideEntriesArb = fc.uniqueArray(fc.tuple(unmanagedKeyArb, jsonValueArb), {
  minLength: 0,
  maxLength: 4,
  selector: (entry) => entry[0],
});
const seatIdArb = fc.constantFrom("a", "b", "c", "seat-1", "seat_2", "Z9");
const operationArb: fc.Arbitrary<JsonOperation> = fc.oneof(
  fc.record({ type: fc.constant("upsert" as const), seatId: seatIdArb, entry: jsonValueArb }),
  fc.record({ type: fc.constant("upsert" as const), seatId: seatIdArb, entry: jsonValueArb }),
  fc.record({ type: fc.constant("remove" as const), seatId: seatIdArb }),
);

const jsonCaseArb = fc.record({
  serverPath: serverPathArb,
  serverEntries: serverEntriesArb,
  outsideEntries: outsideEntriesArb,
  operations: fc.array(operationArb, { minLength: 6, maxLength: 16 }),
  finalNewline: fc.boolean(),
});

function objectFrom(entries: readonly (readonly [string, fc.JsonValue])[]): JsonObject {
  const out: JsonObject = {};
  for (const [key, value] of entries) out[key] = value;
  return out;
}

function buildDocument(input: {
  serverPath: ServerPath;
  serverEntries: readonly (readonly [string, fc.JsonValue])[];
  outsideEntries: readonly (readonly [string, fc.JsonValue])[];
  finalNewline: boolean;
}): { text: string; model: JsonObject } {
  const root: JsonObject = {};
  for (const [key, value] of input.outsideEntries) {
    if (key !== input.serverPath[0]) root[key] = value;
  }
  let cursor = root;
  for (const key of input.serverPath.slice(0, -1)) {
    const child: JsonObject = {};
    cursor[key] = child;
    cursor = child;
  }
  cursor[input.serverPath[input.serverPath.length - 1]] = objectFrom(input.serverEntries);
  const spacing = input.finalNewline ? 2 : 0;
  return { text: JSON.stringify(root, null, 2) + (input.finalNewline ? "\n" : ""), model: root };
}

function cloneJsonObject(value: JsonObject): JsonObject {
  return JSON.parse(JSON.stringify(value)) as JsonObject;
}

function isJsonObject(value: fc.JsonValue | undefined): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function objectAt(root: JsonObject, path: ServerPath): JsonObject {
  let cursor = root;
  for (const key of path) {
    const child = cursor[key];
    assert.ok(isJsonObject(child), `test model missing object at ${key}`);
    cursor = child;
  }
  return cursor;
}

function serverName(seatId: string): string {
  return `parlor-${seatId}`;
}

function assertConfigWriteThrows(fn: () => unknown, codes: readonly string[]): void {
  assert.throws(fn, (error: unknown) => error instanceof ConfigWriteError && codes.includes(error.code));
}

test("property: JSON server writes are byte-lossless for unmanaged content across interleaved seats", () => {
  fc.assert(
    fc.property(jsonCaseArb, (input) => {
      const initial = buildDocument(input);
      let text = initial.text;
      const managed = new Map<string, fc.JsonValue>();

      for (const [index, operation] of input.operations.entries()) {
        const name = serverName(operation.seatId);
        if (operation.type === "upsert") {
          text = upsertJsonServer(text, input.serverPath, name, operation.entry);
          const repeated = upsertJsonServer(text, input.serverPath, name, operation.entry);
          assert.equal(repeated, text, `upsert ${index} for ${name} was not byte-idempotent`);
          managed.set(name, operation.entry);
        } else {
          text = removeJsonServer(text, input.serverPath, name);
          managed.delete(name);
        }

        const expectedRoot = cloneJsonObject(initial.model);
        const expectedServers = objectAt(expectedRoot, input.serverPath);
        for (const key of Object.keys(expectedServers)) {
          if (key.startsWith("parlor-")) delete expectedServers[key];
        }
        for (const [key, entry] of managed) expectedServers[key] = entry;
        assert.deepStrictEqual(JSON.parse(text), expectedRoot, `unmanaged JSON structure changed after operation ${index}`);
      }

      for (const name of [...managed.keys()]) {
        text = removeJsonServer(text, input.serverPath, name);
      }
      assert.equal(text, initial.text, "removing every managed seat did not restore the original bytes");
    }),
    { seed: propertySeed(841), numRuns: PROPERTY_RUNS },
  );
});

function conflictDocument(path: ServerPath, depth: number): string {
  const conflictDepth = Math.min(depth, path.length - 1);
  const root: JsonObject = {};
  let cursor = root;
  for (let index = 0; index < conflictDepth; index += 1) {
    const child: JsonObject = {};
    cursor[path[index]] = child;
    cursor = child;
  }
  cursor[path[conflictDepth]] = conflictDepth === path.length - 1 ? "not-an-object" : 3;
  return JSON.stringify(root);
}

const invalidJsonCaseArb = fc.record({
  serverPath: serverPathArb,
  kind: fc.constantFrom(
    "truncated",
    "trailing-garbage",
    "top-array",
    "top-string",
    "duplicate-key",
    "path-conflict",
    "raw-control",
    "unterminated-comment",
  ),
  conflictDepth: fc.integer({ min: 0, max: 2 }),
});

test("property: malformed JSON and path conflicts always fail closed with ConfigWriteError", () => {
  fc.assert(
    fc.property(invalidJsonCaseArb, (input) => {
      const document = (() => {
        switch (input.kind) {
          case "truncated": return '{"mcpServers": {"other":';
          case "trailing-garbage": return '{"mcpServers":{}} trailing';
          case "top-array": return '[{"mcpServers":{}}]';
          case "top-string": return '"mcpServers"';
          case "duplicate-key": return '{"mcpServers":{"other":1,"other":2}}';
          case "path-conflict": return conflictDocument(input.serverPath, input.conflictDepth);
          case "raw-control": return '{"mcpServers":{"other":"a\u0001"}}';
          case "unterminated-comment": return '{"mcpServers":{} /* never closes';
        }
      })();
      const expectedCodes = input.kind === "path-conflict" ? ["invalid_json_shape", "invalid_json"] : ["invalid_json"];
      assertConfigWriteThrows(() => upsertJsonServer(document, input.serverPath, "parlor-a", { url: "http://127.0.0.1/mcp" }), expectedCodes);
      assertConfigWriteThrows(() => removeJsonServer(document, input.serverPath, "parlor-a"), expectedCodes);
    }),
    { seed: propertySeed(842), numRuns: PROPERTY_RUNS },
  );
});
