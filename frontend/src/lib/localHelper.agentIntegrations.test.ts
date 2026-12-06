import { expect, it, vi } from "vitest";
import { getAgentIntegrationSnippet, listAgentIntegrations } from "./localHelper";

const row = {
  key: "claude-code", displayName: "Claude Code", detected: true, loginState: "likely-ready",
  integrationState: "not-configured", supportedActions: ["install-mcp"], configFormat: "json",
  token: "must-not-survive", path: "/secret/path", env: { TOKEN: "x" },
};

it("parses only the whitelisted read-only integration fields", async () => {
  const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({ integrations: [row] }), { status: 200 }));
  const result = await listAgentIntegrations(fetchImpl);
  expect(result.state).toBe("ready");
  if (result.state !== "ready") return;
  expect(result.integrations).toEqual([{
    key: "claude-code", displayName: "Claude Code", detected: true, loginState: "likely-ready",
    integrationState: "not-configured", supportedActions: ["install-mcp"], configFormat: "json",
  }]);
  expect(JSON.stringify(result)).not.toContain("must-not-survive");
});

it("maps an old helper 404 to the unsupported degradation state", async () => {
  const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response("missing", { status: 404 }));
  await expect(listAgentIntegrations(fetchImpl)).resolves.toEqual({ state: "unsupported", reason: "helper-too-old" });
});

it("maps browser loopback blocking and a stopped helper to distinct states", async () => {
  const blocked = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("blocked"));
  await expect(listAgentIntegrations(blocked)).resolves.toEqual({ state: "blocked" });
  const stopped = vi.fn<typeof fetch>().mockRejectedValue(new Error("offline"));
  await expect(listAgentIntegrations(stopped)).resolves.toEqual({ state: "not-running" });
});

const snippetBody = {
  key: "claude-code",
  displayName: "Claude Code",
  format: "cli",
  configLabel: "命令行注册命令",
  snippet: "claude mcp add --transport http parlor-personal '<PARLOR_MCP_URL>'\n",
  instructions: "把 <PARLOR_MCP_URL> 替换为本机地址。",
  triggerMode: "one-shot-cli",
  token: "must-not-survive",
  path: "/Users/alice/secret/config.json",
};

it("parses only the whitelisted redacted snippet fields", async () => {
  const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(snippetBody), { status: 200 }));
  const result = await getAgentIntegrationSnippet("claude-code", fetchImpl);
  expect(result.state).toBe("ready");
  if (result.state !== "ready") return;
  expect(result.snippet).toEqual({
    key: "claude-code",
    displayName: "Claude Code",
    format: "cli",
    configLabel: "命令行注册命令",
    snippet: "claude mcp add --transport http parlor-personal '<PARLOR_MCP_URL>'\n",
    instructions: "把 <PARLOR_MCP_URL> 替换为本机地址。",
    triggerMode: "one-shot-cli",
  });
  expect(JSON.stringify(result)).not.toContain("must-not-survive");
  expect(JSON.stringify(result)).not.toContain("/Users/alice");
});

it("rejects a snippet that carries a real home path or token-shaped secret", async () => {
  for (const snippet of [
    '{"path":"/home/alice/.config/secret.json"}',
    '{"headers":{"Authorization":"Bearer 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"}}',
  ]) {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({ ...snippetBody, snippet }), { status: 200 }));
    await expect(getAgentIntegrationSnippet("claude-code", fetchImpl)).resolves.toEqual({ state: "unsupported", reason: "invalid-response" });
  }
});

it("maps snippet 404 and 501 responses to the unsupported degradation state", async () => {
  for (const status of [404, 501]) {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response("missing", { status }));
    await expect(getAgentIntegrationSnippet("claude-code", fetchImpl)).resolves.toEqual({ state: "unsupported", reason: "helper-too-old" });
  }
});

it("maps snippet loopback blocking and a stopped helper to distinct states", async () => {
  const blocked = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("blocked"));
  await expect(getAgentIntegrationSnippet("claude-code", blocked)).resolves.toEqual({ state: "blocked" });
  const stopped = vi.fn<typeof fetch>().mockRejectedValue(new Error("offline"));
  await expect(getAgentIntegrationSnippet("claude-code", stopped)).resolves.toEqual({ state: "not-running" });
});
