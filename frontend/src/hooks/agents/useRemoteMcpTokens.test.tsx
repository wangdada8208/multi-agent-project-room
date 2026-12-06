// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createRemoteMcpToken, listRemoteMcpTokens, RemoteMcpError, revokeRemoteMcpToken, type CreatedRemoteMcpToken, type RemoteMcpTokenView } from "../../lib/remoteMcp";
import { remoteMcpTokensKey, useRemoteMcpTokens } from "./useRemoteMcpTokens";

vi.mock("../../lib/remoteMcp", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/remoteMcp")>(),
  createRemoteMcpToken: vi.fn(),
  listRemoteMcpTokens: vi.fn(),
  revokeRemoteMcpToken: vi.fn(),
}));

const metadata: RemoteMcpTokenView = {
  id: "tok-1", room_id: "room-1", name: "Phone", token_preview: "rmt_…abcd",
  scopes: ["read", "write"], created_at: "2026-01-01T00:00:00Z", expires_at: "2026-01-08T00:00:00Z",
  revoked_at: null, last_used_at: null, last_client_name: null,
};
const created: CreatedRemoteMcpToken = {
  ...metadata, token: "rmt_full_secret_123456789", mcp_url: "https://hub.example/api/v1/mcp/room-1",
};

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;
let latest: ReturnType<typeof useRemoteMcpTokens> | undefined;

function Probe({ roomId }: { roomId: string }) {
  latest = useRemoteMcpTokens({ roomId });
  return <output>{latest.issuedToken?.token ?? "no-secret"}</output>;
}

async function render(roomId = "room-1") {
  await act(async () => root.render(<QueryClientProvider client={queryClient}><Probe roomId={roomId} /></QueryClientProvider>));
  await act(async () => Promise.resolve());
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  latest = undefined;
  vi.mocked(listRemoteMcpTokens).mockReset().mockResolvedValue([]);
  vi.mocked(createRemoteMcpToken).mockReset().mockResolvedValue(created);
  vi.mocked(revokeRemoteMcpToken).mockReset().mockResolvedValue(undefined);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  container.remove();
  vi.unstubAllGlobals();
});

it("keeps the created secret in component memory while the query cache receives metadata only", async () => {
  await render();
  await act(async () => {
    await latest?.issueToken({ name: "Phone", scopes: ["read", "write"], expires_in_days: 7 });
  });
  expect(container.textContent).toContain(created.token);
  expect(latest?.issuedToken?.token).toBe(created.token);
  const cached = queryClient.getQueryData(remoteMcpTokensKey("room-1"));
  expect(JSON.stringify(cached)).not.toContain(created.token);
  expect(cached).toEqual([metadata]);
});

it("clears the one-time secret when the room changes", async () => {
  await render();
  await act(async () => {
    await latest?.issueToken({ name: "Phone", scopes: ["read"], expires_in_days: 7 });
  });
  expect(container.textContent).toContain(created.token);
  await render("room-2");
  expect(latest?.issuedToken).toBeNull();
  expect(container.textContent).not.toContain(created.token);
});

it("leaves no secret in DOM or query cache after the component unmounts", async () => {
  await render();
  await act(async () => {
    await latest?.issueToken({ name: "Phone", scopes: ["read"], expires_in_days: 7 });
  });
  act(() => root.unmount());
  expect(container.textContent).not.toContain(created.token);
  expect(JSON.stringify(queryClient.getQueryData(remoteMcpTokensKey("room-1")))).not.toContain(created.token);
});

it("removes revoked metadata", async () => {
  vi.mocked(listRemoteMcpTokens).mockResolvedValue([metadata]);
  await render();
  await act(async () => {
    await latest?.revokeToken("tok-1");
  });
  expect(queryClient.getQueryData(remoteMcpTokensKey("room-1"))).toEqual([]);
});

it("marks absent backend endpoints as unavailable", async () => {
  vi.mocked(listRemoteMcpTokens).mockRejectedValue(new RemoteMcpError("not found", 404));
  await render("room-3");
  for (let index = 0; index < 4; index += 1) await act(async () => {
    await Promise.resolve();
    await new Promise((resolve) => window.setTimeout(resolve, 0));
  });
  expect(latest?.unavailable).toBe(true);
});
