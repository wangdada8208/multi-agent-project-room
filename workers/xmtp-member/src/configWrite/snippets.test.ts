import assert from "node:assert/strict";
import test from "node:test";
import { PERSONAL_AGENT_SPECS, PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import type { PersonalAgentSpec } from "../personalAgents/types.ts";
import { renderPersonalAgentSnippet } from "./snippets.ts";

const EXPECTED_KEYS = [
  "openclaw", "hermes-agent", "picoclaw", "zeroclaw", "ironclaw", "nanoclaw",
  "open-instinct", "letta", "pi", "claude-desktop", "cursor", "windsurf", "cline",
  "roo-code", "antigravity", "orca", "claude-code", "codex", "gemini-cli", "opencode",
  "goose", "devin",
];

test("every catalog agent has a complete redacted snippet with the contracted response shape", () => {
  assert.equal(PERSONAL_AGENT_SPECS.length >= 20, true);
  assert.deepEqual(PERSONAL_AGENT_SPECS.map((spec) => spec.key), EXPECTED_KEYS);
  for (const spec of PERSONAL_AGENT_SPECS) {
    const rendered = renderPersonalAgentSnippet(spec, "linux");
    assert.deepEqual(Object.keys(rendered).sort(), ["configLabel", "displayName", "format", "instructions", "key", "snippet", "triggerMode"].sort(), spec.key);
    assert.equal(rendered.key, spec.key);
    assert.equal(rendered.displayName, spec.displayName);
    assert.equal(rendered.triggerMode, spec.trigger.mode);
    assert.equal(typeof rendered.configLabel, "string");
    assert.equal(typeof rendered.instructions, "string");
    assert.ok(rendered.snippet.length > 20, spec.key);
    assert.ok(rendered.instructions.length > 20, spec.key);
    assert.equal(JSON.stringify(rendered).includes("/home/wave85b-user"), false, spec.key);
    assert.equal(/[a-f0-9]{64}/i.test(JSON.stringify(rendered)), false, spec.key);
    assert.equal(/(?:^|[\s"'])(?:\/home\/|\/Users\/|[A-Za-z]:[\\/])/.test(JSON.stringify(rendered)), false, spec.key);
  }
});

test("JSON snippets are parseable exact target shapes and preserve each product's field vocabulary", () => {
  const openclaw = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("openclaw")!, "linux");
  assert.equal(openclaw.format, "json");
  const openclawJson = JSON.parse(openclaw.snippet);
  assert.deepEqual(openclawJson, {
    mcp: {
      servers: {
        "parlor-personal": {
          type: "http",
          url: "<PARLOR_MCP_URL>",
          headers: { Authorization: "Bearer <PARLOR_MCP_TOKEN>" },
        },
      },
    },
  });
  assert.match(openclaw.instructions, /~\/\.openclaw\/openclaw\.json/);

  const cursor = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("cursor")!, "linux");
  const cursorJson = JSON.parse(cursor.snippet);
  assert.equal(cursorJson.mcpServers["parlor-personal"].url, "<PARLOR_MCP_URL>");
  assert.equal("type" in cursorJson.mcpServers["parlor-personal"], false);

  const cline = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("cline")!, "linux");
  const clineJson = JSON.parse(cline.snippet);
  assert.equal(clineJson.mcpServers["parlor-personal"].type, "streamableHttp");
  assert.deepEqual(clineJson.mcpServers["parlor-personal"].autoApprove, []);
  assert.equal(clineJson.mcpServers["parlor-personal"].disabled, false);
});

test("YAML and TOML snippets use the same canonical managed blocks as safe file writes", () => {
  const hermes = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("hermes-agent")!, "linux");
  assert.equal(hermes.format, "yaml");
  assert.match(hermes.snippet, /^# mapr-root-begin mcp_servers\nmcp_servers:\n/);
  assert.match(hermes.snippet, /type: streamable_http/);
  assert.match(hermes.snippet, /url: "<PARLOR_MCP_URL>"/);
  assert.match(hermes.snippet, /Authorization: "Bearer <PARLOR_MCP_TOKEN>"/);

  const goose = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("goose")!, "linux");
  assert.match(goose.snippet, /^# mapr-root-begin extensions\nextensions:\n/);
  assert.match(goose.snippet, /name: parlor-personal/);
  assert.match(goose.snippet, /uri: "<PARLOR_MCP_URL>"/);
  assert.match(goose.snippet, /enabled: true/);

  const zeroclaw = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("zeroclaw")!, "linux");
  assert.match(zeroclaw.snippet, /\[\[mcp\.servers\]\]/);
  assert.match(zeroclaw.snippet, /name = "parlor-personal"/);
  assert.match(zeroclaw.snippet, /headers = \{ Authorization = "Bearer <PARLOR_MCP_TOKEN>" \}/);
});

test("copy-only products get an honest generic manual JSON block without invented paths", () => {
  for (const key of ["ironclaw", "nanoclaw", "open-instinct", "letta", "pi", "antigravity", "orca", "devin"]) {
    const rendered = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get(key)!, "linux");
    assert.equal(rendered.format, "copy-only", key);
    assert.match(rendered.configLabel, /手动/, key);
    const parsed = JSON.parse(rendered.snippet);
    assert.equal(parsed.mcpServers["parlor-personal"].type, "http", key);
    assert.equal(parsed.mcpServers["parlor-personal"].url, "<PARLOR_MCP_URL>", key);
    assert.equal(parsed.mcpServers["parlor-personal"].headers.Authorization, "Bearer <PARLOR_MCP_TOKEN>", key);
    assert.equal(rendered.instructions.includes("~/"), false, key);
    assert.match(rendered.instructions, /如果该产品只支持 stdio 或不支持远程 MCP，不要使用这个片段/, key);
  }
});

test("verified one-shot developer CLI registrations render exact pasteable commands", () => {
  const claude = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("claude-code")!, "linux");
  assert.equal(claude.format, "cli");
  assert.equal(claude.snippet, "claude mcp add --transport http --scope user parlor-personal '<PARLOR_MCP_URL>' --header 'Authorization: Bearer <PARLOR_MCP_TOKEN>'\n");

  const gemini = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("gemini-cli")!, "linux");
  assert.equal(gemini.format, "cli");
  assert.equal(gemini.snippet, "gemini mcp add --transport http --scope user --header 'Authorization: Bearer <PARLOR_MCP_TOKEN>' parlor-personal '<PARLOR_MCP_URL>'\n");

  const codex = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("codex")!, "linux");
  assert.equal(codex.format, "cli");
  assert.equal(codex.snippet, "codex mcp add parlor-personal --url '<PARLOR_MCP_URL>' --bearer-token-env-var PARLOR_MCP_TOKEN\n");
  assert.match(codex.instructions, /PARLOR_MCP_TOKEN 环境变量/);

  const opencode = renderPersonalAgentSnippet(PERSONAL_AGENT_SPEC_BY_KEY.get("opencode")!, "linux");
  assert.equal(opencode.format, "cli");
  assert.equal(opencode.snippet, "opencode mcp add parlor-personal --url '<PARLOR_MCP_URL>' --header 'Authorization=Bearer {env:PARLOR_MCP_TOKEN}' --global\n");
  assert.match(opencode.instructions, /PARLOR_MCP_TOKEN 环境变量/);
});

test("cli-first registration renders one pasteable direct command without shell evaluation or token argv", () => {
  const spec: PersonalAgentSpec = {
    key: "cli-test",
    displayName: "CLI Test",
    family: "dev-cli",
    binaries: ["cli-test"],
    loginMarkers: [],
    configTargets: [],
    mcpClientMode: "streamable-http",
    trigger: { mode: "one-shot-cli" },
    registration: {
      mode: "cli-first",
      argv: ({ serverName, url }) => ["cli-test", "mcp", "add", "--transport", "http", serverName, url],
    },
  };
  const rendered = renderPersonalAgentSnippet(spec, "linux");
  assert.equal(rendered.format, "cli");
  assert.equal(rendered.snippet, "cli-test mcp add --transport http parlor-personal '<PARLOR_MCP_URL>'\n");
  assert.equal(/Bearer|Authorization|token/i.test(rendered.snippet), false);
});
