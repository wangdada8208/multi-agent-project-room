import { expect, it, vi } from "vitest";
import { listAgentIntegrations } from "./localHelper";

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
