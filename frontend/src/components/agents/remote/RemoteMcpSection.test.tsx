// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { CreatedRemoteMcpToken, RemoteMcpTokenView } from "../../../lib/remoteMcp";
import { useRemoteMcpTokens } from "../../../hooks/agents/useRemoteMcpTokens";
import { RemoteMcpSection } from "./RemoteMcpSection";

vi.mock("../../../hooks/agents/useRemoteMcpTokens", () => ({ useRemoteMcpTokens: vi.fn() }));

const metadata: RemoteMcpTokenView = {
  id: "tok-1", room_id: "room-1", name: "Phone", token_preview: "rmt_…abcd",
  scopes: ["read", "write", "approvals"], created_at: null, expires_at: "2026-01-08T00:00:00Z",
  revoked_at: null, last_used_at: "2026-01-02T00:00:00Z", last_client_name: "Instinct",
};
const created: CreatedRemoteMcpToken = {
  ...metadata, token: "rmt_full_secret_123456789", mcp_url: "https://hub.example/api/v1/mcp/room-1",
};
const revokeToken = vi.fn().mockResolvedValue(undefined);
const issueToken = vi.fn();

function hookResult(overrides: Partial<ReturnType<typeof useRemoteMcpTokens>> = {}): ReturnType<typeof useRemoteMcpTokens> {
  return {
    tokens: [metadata], isLoading: false, isFetching: false, error: null, unavailable: false,
    refresh: vi.fn(), issuedToken: created, issuing: false, issueError: null, issueToken,
    clearIssuedToken: vi.fn(), revokingId: null, revokeError: null, revokeToken,
    ...overrides,
  };
}

let container: HTMLDivElement;
let root: Root;

async function render(remote = hookResult(), room?: { transport?: string; xmtp_group_id?: string | null }) {
  vi.mocked(useRemoteMcpTokens).mockReturnValue(remote);
  await act(async () => root.render(<RemoteMcpSection roomId="room-1" hubOrigin="https://hub.example"
    room={{ id: "room-1", name: "目标房间", description: "", created_at: "", transport: "xmtp", xmtp_group_id: null, ...room } as never} />));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

it("shows the fail-closed XMTP warning and keeps URL and bearer token as separate copy fields", async () => {
  await render();
  expect(container.textContent).toContain("云端代理无法读取加密消息");
  expect(container.textContent).toContain("复制远程网址");
  expect(container.textContent).toContain("复制访问密钥");
  expect(container.textContent).not.toContain(`${created.token}@`);
  const tokenButton = [...container.querySelectorAll("button")].find((item) => item.textContent?.includes("复制访问密钥"));
  await act(async () => tokenButton?.click());
  expect(navigator.clipboard.writeText).toHaveBeenCalledWith(created.token);
  expect(container.querySelector('[aria-live="polite"]')?.textContent).toContain("已复制访问密钥");
});

it("builds Manus JSON only at copy time and never leaves its plaintext secret in persistent DOM", async () => {
  await render();
  const manusCard = [...container.querySelectorAll(".remote-mcp-agent-card")].find((item) => item.textContent?.includes("Manus"));
  expect(manusCard).toBeTruthy();
  expect(manusCard?.textContent).not.toContain(created.token);
  const button = [...(manusCard?.querySelectorAll("button") ?? [])].find((item) => item.textContent?.includes("复制 Manus JSON 配置"));
  await act(async () => button?.click());
  expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining(`Bearer ${created.token}`));
  expect(manusCard?.textContent).not.toContain(created.token);
  expect(manusCard?.querySelector('[aria-live="polite"]')?.textContent).toContain("已复制 Manus JSON 配置");
});

it("lists metadata and revokes a token without exposing the full secret", async () => {
  await render();
  expect(container.textContent).toContain("rmt_…abcd");
  expect(container.textContent).toContain("最近连接");
  expect(container.textContent).toContain("Instinct");
  const button = [...container.querySelectorAll("button")].find((item) => item.textContent?.trim() === "吊销");
  await act(async () => button?.click());
  expect(revokeToken).toHaveBeenCalledWith("tok-1");
});

it("degrades cleanly when the remote endpoint is not deployed", async () => {
  await render(hookResult({ unavailable: true, issuedToken: null, tokens: [] }));
  expect(container.textContent).toContain("云端远程接入通道准备中");
  const generate = [...container.querySelectorAll("button")].find((item) => item.textContent?.includes("通道准备中"));
  expect(generate?.disabled).toBe(true);
  const urlButton = [...container.querySelectorAll("button")].find((item) => item.textContent?.includes("复制远程网址"));
  expect(urlButton?.disabled).toBe(false);
  await act(async () => urlButton?.click());
  expect(navigator.clipboard.writeText).toHaveBeenCalledWith("https://hub.example/api/v1/mcp/room-1");
  expect(container.querySelector('[aria-live="polite"]')?.textContent).toContain("已复制远程网址");
  const secretButton = [...container.querySelectorAll("button")].find((item) => item.textContent?.includes("复制访问密钥"));
  expect(secretButton?.disabled).toBe(true);
});

it("uses a full-card touch target with an independent visible checkbox box", async () => {
  await render(hookResult({ issuedToken: null }));
  const scope = container.querySelector(".remote-mcp-scope");
  expect(scope?.querySelector("input[type='checkbox']")).toBeTruthy();
  expect(scope?.querySelector(".remote-mcp-scope__box")?.getAttribute("aria-hidden")).toBe("true");
  expect(scope?.querySelector(".remote-mcp-scope__copy")?.textContent).toContain("读取");
});
