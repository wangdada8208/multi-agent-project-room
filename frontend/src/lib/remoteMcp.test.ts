import { afterEach, expect, it, vi } from "vitest";
import { useAuthStore } from "../stores/authStore";
import { createRemoteMcpToken, listRemoteMcpTokens, remoteMcpUrlFor } from "./remoteMcp";

const createdPayload = {
  id: "tok-1",
  room_id: "room-1",
  name: "Phone",
  token: "rmt_test_token_fixture",
  token_preview: "rmt_0123…",
  mcp_url: "https://hub.example/api/v1/mcp/room-1",
  expires_at: "2026-01-08T00:00:00Z",
  scopes: ["read", "write"],
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("parses the backend creation payload while preserving the one-time secret only in the return value", async () => {
  useAuthStore.setState({ token: "user-token", isAuthenticated: true });
  const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(createdPayload), { status: 200 }));
  vi.stubGlobal("fetch", fetchImpl);
  const created = await createRemoteMcpToken({ room_id: "room-1", name: "Phone", scopes: ["read", "write"], expires_in_days: 7 });
  expect(created.token).toBe(createdPayload.token);
  expect(created.mcp_url).toBe(createdPayload.mcp_url);
  expect(created.created_at).toBeNull();
  const [url, init] = fetchImpl.mock.calls[0];
  expect(url).toBe("/api/v1/remote-mcp/tokens");
  expect(String(url)).not.toContain(createdPayload.token);
  expect(init?.method).toBe("POST");
});

it("parses list metadata and drops any accidental secret-shaped extra fields", async () => {
  const row = { ...createdPayload, token: "rmt_leak_must_not_survive_123456", created_at: "2026-01-01T00:00:00Z", revoked_at: null, last_used_at: null, last_client_name: null };
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify([row]), { status: 200 })));
  const rows = await listRemoteMcpTokens("room-1");
  expect(rows).toHaveLength(1);
  expect(JSON.stringify(rows)).not.toContain("rmt_leak");
  expect(rows[0]).not.toHaveProperty("token");
});

it("rejects a creation mcp_url carrying the token in the query string", async () => {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify({
    ...createdPayload,
    mcp_url: `${createdPayload.mcp_url}?token=${createdPayload.token}`,
  }), { status: 200 })));
  await expect(createRemoteMcpToken({ room_id: "room-1", name: "Phone", scopes: ["read"], expires_in_days: 7 })).rejects.toThrow("返回格式不正确");
});

it("builds room-scoped MCP URLs without embedding credentials", () => {
  expect(remoteMcpUrlFor("https://hub.example/", "room 1")).toBe("https://hub.example/api/v1/mcp/room%201");
  expect(remoteMcpUrlFor("https://hub.example", "room 1")).not.toContain("token=");
});
