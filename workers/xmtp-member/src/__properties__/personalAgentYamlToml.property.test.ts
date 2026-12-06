import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { upsertYamlServer, removeYamlServer } from "../configWrite/yamlConfig.ts";
import { upsertTomlServer, removeTomlServer } from "../configWrite/tomlConfig.ts";
import { ConfigWriteError } from "../configWrite/types.ts";
import { hexText, PROPERTY_RUNS, propertySeed, stringOf } from "./propertyTestUtils.ts";

type SeatOperation =
  | { type: "upsert"; seatId: string; token: string; port: number }
  | { type: "remove"; seatId: string };

const safeCharArb = fc.constantFrom(
  "a", "b", "Z", "0", "9", " ", "_", "-", ".", ",", ";", ":", "@", "%", "(", ")", "+", "=", "?", "'", "\\", "é", "ü", "漢", "字", "🔑",
);
const safeTextArb = stringOf(safeCharArb, { minLength: 1, maxLength: 18 });
const seatIdArb = fc.constantFrom("a", "b", "c", "seat-1", "seat_2", "Z9");
const operationArb: fc.Arbitrary<SeatOperation> = fc.oneof(
  fc.record({ type: fc.constant("upsert" as const), seatId: seatIdArb, token: hexText(64), port: fc.integer({ min: 10000, max: 59999 }) }),
  fc.record({ type: fc.constant("upsert" as const), seatId: seatIdArb, token: hexText(64), port: fc.integer({ min: 10000, max: 59999 }) }),
  fc.record({ type: fc.constant("remove" as const), seatId: seatIdArb }),
);

const yamlCaseArb = fc.record({
  rootKey: fc.constantFrom("extensions" as const, "mcp_servers" as const),
  entryStyle: fc.constantFrom("goose" as const, "hermes" as const),
  eol: fc.constantFrom("\n" as const, "\r\n" as const),
  finalNewline: fc.boolean(),
  rootPresent: fc.boolean(),
  rootPosition: fc.constantFrom("before-top" as const, "after-top" as const, "only" as const),
  blankInsideRoot: fc.boolean(),
  blankBeforeNext: fc.boolean(),
  topComment: safeTextArb,
  ownerComment: safeTextArb,
  trailingComment: safeTextArb,
  specialValue: safeTextArb,
  operations: fc.array(operationArb, { minLength: 6, maxLength: 14 }),
});

const tomlCaseArb = fc.record({
  style: fc.constantFrom("codex-table" as const, "zeroclaw-array" as const),
  eol: fc.constantFrom("\n" as const, "\r\n" as const),
  finalNewline: fc.boolean(),
  namespacePresent: fc.boolean(),
  namespacePosition: fc.constantFrom("before-table" as const, "after-table" as const, "only" as const),
  blankInsideNamespace: fc.boolean(),
  blankBeforeNext: fc.boolean(),
  topComment: safeTextArb,
  ownerComment: safeTextArb,
  trailingComment: safeTextArb,
  specialValue: safeTextArb,
  operations: fc.array(operationArb, { minLength: 6, maxLength: 14 }),
});

function serverName(seatId: string): string {
  return `parlor-${seatId}`;
}

function joinLines(lines: readonly string[], eol: string, finalNewline: boolean): string {
  return lines.join(eol) + (finalNewline ? eol : "");
}

function yamlDocument(input: {
  rootKey: "extensions" | "mcp_servers";
  eol: "\n" | "\r\n";
  finalNewline: boolean;
  rootPresent: boolean;
  rootPosition: "before-top" | "after-top" | "only";
  blankInsideRoot: boolean;
  blankBeforeNext: boolean;
  topComment: string;
  ownerComment: string;
  trailingComment: string;
  specialValue: string;
}): string {
  const lines = [`# top ${input.topComment}`, `model: ${JSON.stringify(input.specialValue)}`];
  const rootLines = [
    `# owner ${input.ownerComment}`,
    `${input.rootKey}:`,
    "  other:",
    "    type: builtin",
    "    enabled: true",
    `    note: ${JSON.stringify(input.specialValue)}`,
    ...(input.blankInsideRoot ? [""] : []),
    "  third_party:",
    "    type: streamable_http",
    '    url: "http://example.invalid/mcp"',
    "  # root-owner-comment",
    ...(input.blankBeforeNext ? [""] : []),
  ];
  const topLines = ["other_top:", "  setting: true"];
  if (input.rootPresent) {
    if (input.rootPosition === "before-top") lines.push(...rootLines, ...topLines);
    else if (input.rootPosition === "after-top") lines.push(...topLines, ...rootLines);
    else lines.push(...rootLines);
  } else if (input.rootPosition !== "only") {
    lines.push(...topLines);
  }
  lines.push(`# trailing ${input.trailingComment}`);
  return joinLines(lines, input.eol, input.finalNewline);
}

function tomlDocument(input: {
  style: "codex-table" | "zeroclaw-array";
  eol: "\n" | "\r\n";
  finalNewline: boolean;
  namespacePresent: boolean;
  namespacePosition: "before-table" | "after-table" | "only";
  blankInsideNamespace: boolean;
  blankBeforeNext: boolean;
  topComment: string;
  ownerComment: string;
  trailingComment: string;
  specialValue: string;
}): string {
  const lines = [`# top ${input.topComment}`];
  const ownerTable = ["[owner]", `note = ${JSON.stringify(input.specialValue)}`];
  const namespace = input.style === "codex-table"
    ? [
        "# owner " + input.ownerComment,
        "[mcp_servers.thirdparty]",
        'url = "http://example.invalid/mcp"',
        ...(input.blankInsideNamespace ? [""] : []),
        "# namespace-owner-comment",
        ...(input.blankBeforeNext ? [""] : []),
      ]
    : [
        "# owner " + input.ownerComment,
        "[[mcp.servers]]",
        'name = "thirdparty"',
        'url = "http://example.invalid/mcp"',
        ...(input.blankInsideNamespace ? [""] : []),
        "# namespace-owner-comment",
        ...(input.blankBeforeNext ? [""] : []),
      ];
  const later = ["[later]", "enabled = true"];
  lines.push(...ownerTable);
  if (input.namespacePresent) {
    if (input.namespacePosition === "before-table") lines.push(...namespace, ...later);
    else if (input.namespacePosition === "after-table") lines.push(...later, ...namespace);
    else lines.push(...namespace);
  } else if (input.namespacePosition !== "only") {
    lines.push(...later);
  }
  lines.push(`# trailing ${input.trailingComment}`);
  return joinLines(lines, input.eol, input.finalNewline);
}

function yamlFields(entryStyle: "goose" | "hermes", name: string, port: number, token: string): string[] {
  const url = `http://127.0.0.1:${port}/mcp`;
  if (entryStyle === "goose") {
    return [
      `name: ${name}`,
      "type: streamable_http",
      "enabled: true",
      `uri: ${JSON.stringify(url)}`,
      "timeout: 60",
      "headers:",
      `  Authorization: ${JSON.stringify(`Bearer ${token}`)}`,
    ];
  }
  return [
    "type: streamable_http",
    `url: ${JSON.stringify(url)}`,
    "headers:",
    `  Authorization: ${JSON.stringify(`Bearer ${token}`)}`,
  ];
}

function tomlFields(style: "codex-table" | "zeroclaw-array", name: string, port: number, token: string): string[] {
  const url = `http://127.0.0.1:${port}/mcp`;
  if (style === "codex-table") return [`url = ${JSON.stringify(url)}`, `bearer_token = ${JSON.stringify(token)}`];
  return [
    `name = ${JSON.stringify(name)}`,
    'type = "streamable-http"',
    `url = ${JSON.stringify(url)}`,
    `headers = { Authorization = ${JSON.stringify(`Bearer ${token}`)} }`,
  ];
}

function countMatches(text: string, pattern: RegExp): number {
  return (text.match(pattern) ?? []).length;
}

function assertOriginalYamlLinesSurvive(text: string, input: { topComment: string; ownerComment: string; trailingComment: string; rootPresent: boolean }): void {
  assert.equal(text.includes(`# top ${input.topComment}`), true, "top comment was lost");
  assert.equal(text.includes(`# trailing ${input.trailingComment}`), true, "trailing comment was lost");
  if (input.rootPresent) assert.equal(text.includes(`# owner ${input.ownerComment}`), true, "owner comment was lost");
}

function assertOriginalTomlLinesSurvive(text: string, input: { topComment: string; ownerComment: string; trailingComment: string; namespacePresent: boolean }): void {
  assert.equal(text.includes(`# top ${input.topComment}`), true, "top comment was lost");
  assert.equal(text.includes(`# trailing ${input.trailingComment}`), true, "trailing comment was lost");
  if (input.namespacePresent) assert.equal(text.includes(`# owner ${input.ownerComment}`), true, "owner comment was lost");
}

function assertConfigWriteThrows(fn: () => unknown, label: string): void {
  assert.throws(fn, (error: unknown) => error instanceof ConfigWriteError, label);
}

test("property: YAML comments and unmanaged sections survive interleaved multi-seat writes", () => {
  fc.assert(
    fc.property(yamlCaseArb, (input) => {
      const original = yamlDocument(input);
      if (!input.finalNewline) {
        const first = input.operations.find((operation) => operation.type === "upsert");
        assert.ok(first, "generated YAML case has no upsert");
        const name = serverName(first.seatId);
        assertConfigWriteThrows(() => upsertYamlServer(original, input.rootKey, name, yamlFields(input.entryStyle, name, first.port, first.token)), "YAML accepted a file without final newline");
        return;
      }
      let text = original;
      const managed = new Map<string, { token: string; port: number }>();

      for (const [index, operation] of input.operations.entries()) {
        const name = serverName(operation.seatId);
        if (operation.type === "upsert") {
          const fields = yamlFields(input.entryStyle, name, operation.port, operation.token);
          text = upsertYamlServer(text, input.rootKey, name, fields);
          const repeated = upsertYamlServer(text, input.rootKey, name, fields);
          assert.equal(repeated, text, `YAML upsert ${index} for ${name} was not byte-idempotent`);
          managed.set(name, { token: operation.token, port: operation.port });
        } else {
          const before = text;
          text = removeYamlServer(text, input.rootKey, name);
          if (!managed.has(name)) assert.equal(text, before, `removing absent ${name} changed YAML bytes`);
          managed.delete(name);
        }

        assertOriginalYamlLinesSurvive(text, input);
        for (const seat of new Set(input.operations.map((operation) => operation.seatId))) {
          const key = serverName(seat);
          const count = countMatches(text, new RegExp(`^\\s+${key}:\\s*(?:#.*)?$`, "gm"));
          assert.equal(count, managed.has(key) ? 1 : 0, `YAML key count for ${key} after operation ${index}`);
        }
      }

      for (const name of [...managed.keys()]) text = removeYamlServer(text, input.rootKey, name);
      assert.equal(text, original, "YAML write/remove did not restore the original bytes");
    }),
    { seed: propertySeed(843), numRuns: PROPERTY_RUNS },
  );
});

test("property: TOML comments and unmanaged tables survive interleaved multi-seat writes", () => {
  fc.assert(
    fc.property(tomlCaseArb, (input) => {
      const original = tomlDocument(input);
      if (!input.finalNewline) {
        const first = input.operations.find((operation) => operation.type === "upsert");
        assert.ok(first, "generated TOML case has no upsert");
        const name = serverName(first.seatId);
        assertConfigWriteThrows(() => upsertTomlServer(original, input.style, name, tomlFields(input.style, name, first.port, first.token)), "TOML accepted a file without final newline");
        return;
      }
      let text = original;
      const managed = new Map<string, { token: string; port: number }>();

      for (const [index, operation] of input.operations.entries()) {
        const name = serverName(operation.seatId);
        if (operation.type === "upsert") {
          const fields = tomlFields(input.style, name, operation.port, operation.token);
          text = upsertTomlServer(text, input.style, name, fields);
          const repeated = upsertTomlServer(text, input.style, name, fields);
          assert.equal(repeated, text, `TOML upsert ${index} for ${name} was not byte-idempotent`);
          managed.set(name, { token: operation.token, port: operation.port });
        } else {
          const before = text;
          text = removeTomlServer(text, input.style, name);
          if (!managed.has(name)) assert.equal(text, before, `removing absent ${name} changed TOML bytes`);
          managed.delete(name);
        }

        assertOriginalTomlLinesSurvive(text, input);
        for (const seat of new Set(input.operations.map((operation) => operation.seatId))) {
          const key = serverName(seat);
          const pattern = input.style === "codex-table"
            ? new RegExp(`^\\[mcp_servers\\.${key}\\]\\s*(?:#.*)?$`, "gm")
            : new RegExp(`^name\\s*=\\s*"${key}"\\s*(?:#.*)?$`, "gm");
          const count = countMatches(text, pattern);
          assert.equal(count, managed.has(key) ? 1 : 0, `TOML key count for ${key} after operation ${index}`);
        }
      }

      for (const name of [...managed.keys()]) text = removeTomlServer(text, input.style, name);
      assert.equal(text, original, "TOML write/remove did not restore the original bytes");
    }),
    { seed: propertySeed(844), numRuns: PROPERTY_RUNS },
  );
});

const yamlAttackArb = fc.record({
  rootKey: fc.constantFrom("extensions" as const, "mcp_servers" as const),
  kind: fc.constantFrom(
    "multi-document-lf",
    "multi-document-crlf",
    "document-end-marker",
    "duplicate-root",
    "duplicate-child",
    "tab-indent",
    "raw-control",
    "anchor-ambiguity",
    "field-newline-injection",
    "field-control-injection",
    "server-name-crlf",
  ),
  noise: safeTextArb,
});

function yamlAttackDocument(kind: string, rootKey: string, noise: string): string {
  switch (kind) {
    case "multi-document-lf": return `---\n${rootKey}:\n  other:\n    x: 1\n`;
    case "multi-document-crlf": return `---\r\n${rootKey}:\r\n  other:\r\n    x: 1\r\n`;
    case "document-end-marker": return `${rootKey}:\n  other:\n    x: 1\n...\n`;
    case "duplicate-root": return `${rootKey}:\n  a:\n    x: 1\n${rootKey}:\n  b:\n    x: 2\n`;
    case "duplicate-child": return `${rootKey}:\n  a:\n    x: 1\n  a:\n    x: 2\n`;
    case "tab-indent": return `${rootKey}:\n\tother:\n    x: 1\n`;
    case "raw-control": return `${rootKey}:\n  other:\n    x: "a\u0001${noise}"\n`;
    case "anchor-ambiguity": return `${rootKey}:\n  other: &anchor\n    x: 1\n`;
    default: return `${rootKey}:\n  other:\n    x: 1\n`;
  }
}

test("property: YAML ambiguity and control injection fail closed", () => {
  fc.assert(
    fc.property(yamlAttackArb, (input) => {
      const document = yamlAttackDocument(input.kind, input.rootKey, input.noise);
      const fields = input.kind === "field-newline-injection"
        ? ["type: streamable_http\n    evil: true"]
        : input.kind === "field-control-injection"
          ? [`type: streamable_http\u0001`]
          : ["type: streamable_http"];
      const name = input.kind === "server-name-crlf" ? "parlor-a\r\ninjected" : "parlor-a";
      assertConfigWriteThrows(() => upsertYamlServer(document, input.rootKey, name, fields), `YAML upsert accepted ${input.kind}`);
      if (!input.kind.startsWith("field-") && input.kind !== "server-name-crlf") {
        assertConfigWriteThrows(() => removeYamlServer(document, input.rootKey, "parlor-a"), `YAML remove accepted ${input.kind}`);
      }
    }),
    { seed: propertySeed(845), numRuns: PROPERTY_RUNS },
  );
});

const tomlAttackArb = fc.record({
  style: fc.constantFrom("codex-table" as const, "zeroclaw-array" as const),
  kind: fc.constantFrom(
    "duplicate-table",
    "duplicate-array-entry",
    "malformed-header",
    "raw-control",
    "field-newline-injection",
    "field-control-injection",
    "server-name-crlf",
  ),
  noise: safeTextArb,
});

function tomlAttackDocument(kind: string, style: "codex-table" | "zeroclaw-array", noise: string): string {
  if (kind === "duplicate-table") return "[mcp]\nx = 1\n[mcp]\nx = 2\n";
  if (kind === "duplicate-array-entry") return "[[mcp.servers]]\nname = \"parlor-a\"\n[[mcp.servers]]\nname = \"parlor-a\"\n";
  if (kind === "malformed-header") return "[mcp_servers.a\nx = 1\n";
  if (kind === "raw-control") return `[other]\nnote = "a\u0001${noise}"\n`;
  return "[other]\nx = 1\n";
}

test("property: TOML duplicate tables and control injection fail closed", () => {
  fc.assert(
    fc.property(tomlAttackArb, (input) => {
      const document = tomlAttackDocument(input.kind, input.style, input.noise);
      const fields = input.kind === "field-newline-injection"
        ? ["url = \"http://127.0.0.1/mcp\"\nevil = true"]
        : input.kind === "field-control-injection"
          ? [`url = "http://127.0.0.1/mcp"\u0001`]
          : ['url = "http://127.0.0.1/mcp"'];
      const name = input.kind === "server-name-crlf" ? "parlor-a\r\ninjected" : "parlor-a";
      assertConfigWriteThrows(() => upsertTomlServer(document, input.style, name, fields), `TOML upsert accepted ${input.kind}`);
      if (!input.kind.startsWith("field-") && input.kind !== "server-name-crlf") {
        assertConfigWriteThrows(() => removeTomlServer(document, input.style, "parlor-a"), `TOML remove accepted ${input.kind}`);
      }
    }),
    { seed: propertySeed(846), numRuns: PROPERTY_RUNS },
  );
});
