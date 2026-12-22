import assert from "node:assert/strict";
import test from "node:test";
import { upsertJsonServer, removeJsonServer } from "./jsonConfig.ts";
import { upsertYamlServer, removeYamlServer } from "./yamlConfig.ts";
import { upsertTomlServer, removeTomlServer } from "./tomlConfig.ts";

test("JSON round-trip preserves unmanaged bytes, comments and order", () => {
  const original = '{\n  // owner comment\n  "z": 1,\n  "mcpServers": {\n    "other": {"url":"https://x"}\n  },\n  "a": [1,2]\n}\n';
  const entry = { type: "http", url: "http://127.0.0.1:1/mcp", headers: { Authorization: "Bearer secret" } };
  const installed = upsertJsonServer(original, ["mcpServers"], "parlor-seat", entry);
  assert.match(installed, /owner comment/);
  assert.ok(installed.indexOf('"z"') < installed.indexOf('"mcpServers"'));
  const removed = removeJsonServer(installed, ["mcpServers"], "parlor-seat");
  assert.equal(removeJsonServer(removed, ["mcpServers"], "parlor-seat"), removed);
  assert.equal(removed.replace(/\n\s*\n/g, "\n"), original.replace(/\n\s*\n/g, "\n"));
});

test("JSON corrupt input and wrong shapes fail closed", () => {
  assert.throws(() => upsertJsonServer('{"mcpServers": 3}', ["mcpServers"], "parlor-a", {}), /invalid_json_shape/);
  assert.throws(() => upsertJsonServer('{"mcpServers":', ["mcpServers"], "parlor-a", {}), /invalid_json/);
  assert.throws(() => upsertJsonServer('{"mcpServers": {"a":1,"a":2}}', ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("YAML round-trip removes only managed block and preserves comments", () => {
  const original = '# goose\nmodel: test\nextensions:\n  other:\n    type: builtin\n    enabled: true\n';
  const fields = ["name: parlor-seat", "type: streamable_http", "enabled: true", 'uri: "http://127.0.0.1/mcp"'];
  const installed = upsertYamlServer(original, "extensions", "parlor-seat", fields);
  assert.match(installed, /# goose/);
  assert.match(installed, /other:/);
  const again = upsertYamlServer(installed, "extensions", "parlor-seat", fields);
  assert.equal((again.match(/parlor-seat:/g) ?? []).length, 1);
  const removed = removeYamlServer(again, "extensions", "parlor-seat");
  assert.equal(removed, original);
});

test("YAML duplicate keys and multi-document input fail closed", () => {
  assert.throws(() => upsertYamlServer("extensions:\n  a:\n    x: 1\n  a:\n    x: 2\n", "extensions", "parlor-a", []), /duplicate_yaml_key/);
  assert.throws(() => upsertYamlServer("---\nextensions: {}\n---\n", "extensions", "parlor-a", []), /ambiguous_yaml_document/);
});

test("TOML codex and array styles round-trip only their own seat block", () => {
  const original = '# codex\n[other]\na = 1\n';
  const fields = ['url = "http://127.0.0.1/mcp"', 'bearer_token = "abc"'];
  const installed = upsertTomlServer(original, "codex-table", "parlor-a", fields);
  const otherSeat = upsertTomlServer(installed, "codex-table", "parlor-b", fields);
  const removed = removeTomlServer(otherSeat, "codex-table", "parlor-a");
  assert.match(removed, /parlor-b/);
  assert.doesNotMatch(removed, /parlor-a/);
  assert.equal(removeTomlServer(removed, "codex-table", "parlor-a"), removed);
  const array = upsertTomlServer("", "zeroclaw-array", "parlor-a", ['name = "parlor-a"', 'url = "http://x"']);
  assert.match(array, /\[\[mcp\.servers\]\]/);
});

test("TOML duplicate table fails closed", () => {
  assert.throws(() => upsertTomlServer("[mcp_servers.a]\nx=1\n[mcp_servers.a]\nx=2\n", "codex-table", "parlor-a", []), /duplicate_toml_table/);
});
