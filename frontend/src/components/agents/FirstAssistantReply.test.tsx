// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { listRoomRevocations, type RoomRevocationView } from "../../lib/seatGroupSync";
import {
  REVOCATION_SEND_BLOCK_MESSAGE,
  REVOCATION_SEND_ERROR_MESSAGE,
  REVOCATION_SEND_LOADING_MESSAGE,
  sendXmtpMessage,
} from "../../lib/xmtpSend";
import { FirstAssistantReply } from "./FirstAssistantReply";

const history = vi.hoisted(() => ({
  rawXmtpMessages: [] as Array<{ senderInboxId: string; content: string; createdAt: string }>,
  inboxAddresses: { unrelated: "0xother", intended: "0x123" } as Record<string, string>,
}));

vi.mock("../../hooks/room/useXmtpSession", () => ({
  useXmtpSession: () => ({ session: { kind: "ready" }, xmtpClient: {}, draftKeyMaterial: {} }),
}));
vi.mock("../../hooks/room/useXmtpMessages", () => ({
  useXmtpMessages: () => history,
}));
vi.mock("../../lib/xmtpSend", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/xmtpSend")>();
  return { ...actual, sendXmtpMessage: vi.fn() };
});
vi.mock("../../lib/seatGroupSync", () => ({ listRoomRevocations: vi.fn() }));

function step({ status, children, done }: { status: string; children?: React.ReactNode; done: boolean }) {
  return <section data-done={done}><p>{status}</p>{children}</section>;
}

async function flush(times = 4) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

async function clickButton(container: HTMLElement, label: string) {
  const button = [...container.querySelectorAll("button")].find((item) => item.textContent?.includes(label));
  expect(button, `missing button ${label}`).toBeTruthy();
  await act(async () => {
    button?.click();
  });
}

function renderInto(root: Root, queryClient: QueryClient, name: string) {
  const room = { id: "room", name: "Room", description: "", created_at: "", xmtp_group_id: "group" };
  const seat = {
    seat_id: "seat", room_id: "room", owner_user_id: "owner", agent_user_id: "agent",
    xmtp_address: "0x123", agent_display_name: name, kind: "codex", group_status: "added",
  } as const;
  return act(async () => root.render(<QueryClientProvider client={queryClient}><MemoryRouter>
    <FirstAssistantReply room={room} seat={seat} step={step} />
  </MemoryRouter></QueryClientProvider>));
}

function testQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

it.each(["Codex", "Gemini CLI"])("verifies %s only from the matching sender and challenge when the revocation gate is clear", async (name) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(listRoomRevocations).mockReset().mockResolvedValue([]);
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await renderInto(root, queryClient, name);
    await flush();
    await clickButton(container, "验证助手回复");
    await flush();
    await clickButton(container, "发送测试消息");
    await flush();
    const sent = vi.mocked(sendXmtpMessage).mock.calls[0]?.[0];
    expect(sent.groupId).toBe("group");
    expect(sent.revocationGate?.state).toBe("clear");
    expect(sent.content).toContain(`@${name}`);
    const code = sent.content.match(/PARLOR-[a-f0-9-]{36}$/u)?.[0];
    if (!code) throw new Error("the test request omitted its challenge");
    const createdAt = new Date().toISOString();
    history.rawXmtpMessages = [
      { senderInboxId: "unrelated", content: code, createdAt },
      { senderInboxId: "intended", content: "old or unrelated message", createdAt },
    ];
    await renderInto(root, queryClient, name);
    expect(container.querySelector("section")?.dataset.done).toBe("false");
    history.rawXmtpMessages.push({ senderInboxId: "intended", content: code, createdAt });
    await renderInto(root, queryClient, name);
    expect(container.querySelector("section")?.dataset.done).toBe("true");
    expect(container.textContent).toContain(`已收到 ${name}`);
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it.each(["loading", "error", "blocked"] as const)("re-checks at the final send boundary and blocks a %s gate after the first clear read", async (state) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  let revocationReads = 0;
  vi.mocked(listRoomRevocations).mockReset().mockImplementation(() => {
    revocationReads += 1;
    if (revocationReads === 1) return Promise.resolve([]);
    if (state === "loading") return new Promise<RoomRevocationView[]>(() => {});
    if (state === "error") return Promise.reject(new Error("network down"));
    return Promise.resolve([{
      id: "rev-1", room_id: "room", target_type: "seat", generation: 1, status: "revoking",
    }]);
  });
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await renderInto(root, queryClient, "Codex");
    await flush();
    await clickButton(container, "验证助手回复");
    await flush();
    await clickButton(container, "发送测试消息");
    await flush();
    expect(revocationReads).toBeGreaterThanOrEqual(2);
    expect(vi.mocked(sendXmtpMessage)).not.toHaveBeenCalled();
    if (state !== "loading") expect(container.textContent).toContain(state === "error" ? REVOCATION_SEND_ERROR_MESSAGE : REVOCATION_SEND_BLOCK_MESSAGE);
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it.each([
  ["loading", REVOCATION_SEND_LOADING_MESSAGE],
  ["error", REVOCATION_SEND_ERROR_MESSAGE],
  ["blocked", REVOCATION_SEND_BLOCK_MESSAGE],
] as const)("blocks the first assistant test send while the revocation gate is %s", async (state, message) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  vi.mocked(listRoomRevocations).mockReset();
  if (state === "loading") {
    vi.mocked(listRoomRevocations).mockImplementation(() => new Promise<RoomRevocationView[]>(() => {}));
  } else if (state === "error") {
    vi.mocked(listRoomRevocations).mockRejectedValue(new Error("network down"));
  } else {
    vi.mocked(listRoomRevocations).mockResolvedValue([{
      id: "rev-1", room_id: "room", target_type: "seat", generation: 1, status: "revoking",
    }]);
  }
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await renderInto(root, queryClient, "Codex");
    if (state !== "loading") await flush();
    await clickButton(container, "验证助手回复");
    if (state !== "loading") await flush();
    expect(container.textContent).toContain(message);
    expect(container.textContent).not.toContain("发送测试消息");
    expect(vi.mocked(sendXmtpMessage)).not.toHaveBeenCalled();
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});
