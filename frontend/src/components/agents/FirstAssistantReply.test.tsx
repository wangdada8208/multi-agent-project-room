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


it("shows fallback status and no action button when no assistant seat is present", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await act(async () => root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <FirstAssistantReply
            room={{ id: "room", name: "Room", description: "", created_at: "", xmtp_group_id: "group" }}
            seat={undefined}
            step={step}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    ));
    expect(container.textContent).toContain("等助手进入加密聊天后发送测试消息");
    expect(container.querySelector("button")).toBeNull();
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it("links back to the room when the seat exists but encrypted group is not ready", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    const seat = {
      seat_id: "seat", room_id: "room", owner_user_id: "owner", agent_user_id: "agent",
      xmtp_address: "0x123", agent_display_name: "Codex", kind: "codex", group_status: "added",
    } as const;
    await act(async () => root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <FirstAssistantReply
            room={{ id: "room with space", name: "Room", description: "", created_at: "", xmtp_group_id: null }}
            seat={seat}
            step={step}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    ));
    const link = container.querySelector<HTMLAnchorElement>("a");
    expect(link?.getAttribute("href")).toBe("/rooms/room%20with%20space");
    expect(link?.textContent).toContain("打开房间检查加密连接");
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it("exposes data-echo-state=ready_to_send before sending and waiting_reply after send, then verified on match", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(listRoomRevocations).mockReset().mockResolvedValue([]);
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await renderInto(root, queryClient, "Codex");
    await flush();
    await clickButton(container, "验证助手回复");
    await flush();
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("ready_to_send");

    await clickButton(container, "发送测试消息");
    await flush();
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("waiting_reply");

    const code = vi.mocked(sendXmtpMessage).mock.calls[0]?.[0].content.match(/PARLOR-[a-f0-9-]{36}$/u)?.[0];
    history.rawXmtpMessages = [{ senderInboxId: "intended", content: ` ${code} `, createdAt: new Date().toISOString() }];
    await renderInto(root, queryClient, "Codex");
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("verified");
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it("switches to send_error state and offers retry button when sendXmtpMessage rejects", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(listRoomRevocations).mockReset().mockResolvedValue([]);
  vi.mocked(sendXmtpMessage).mockReset().mockRejectedValue(new Error("boom"));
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
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("send_error");
    expect(container.textContent).toContain("暂时无法确认测试消息已发送");
    expect(container.textContent).toContain("重新发送测试消息");
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it("exposes gate_blocked and allows rechecking when revocations appear", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  const listMock = vi.mocked(listRoomRevocations).mockReset();
  listMock.mockResolvedValue([{
    id: "rev-1", room_id: "room", target_type: "seat", generation: 1, status: "revoking",
  }]);
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await renderInto(root, queryClient, "Codex");
    await flush();
    await clickButton(container, "验证助手回复");
    await flush();
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("gate_blocked");
    listMock.mockResolvedValue([]);
    await clickButton(container, "重新核对");
    await flush();
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("ready_to_send");
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it("rejects mismatched challenge casing while matching sender address case-insensitively", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  history.inboxAddresses = { intended: "0xABC123" };
  vi.mocked(listRoomRevocations).mockReset().mockResolvedValue([]);
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    const room = { id: "room", name: "Room", description: "", created_at: "", xmtp_group_id: "group" };
    const seat = {
      seat_id: "seat", room_id: "room", owner_user_id: "owner", agent_user_id: "agent",
      xmtp_address: "0xabc123", agent_display_name: "Codex", kind: "codex", group_status: "added",
    } as const;
    await act(async () => root.render(<QueryClientProvider client={queryClient}><MemoryRouter>
      <FirstAssistantReply room={room} seat={seat} step={step} />
    </MemoryRouter></QueryClientProvider>));
    await flush();
    await clickButton(container, "验证助手回复");
    await flush();
    await clickButton(container, "发送测试消息");
    await flush();
    const code = vi.mocked(sendXmtpMessage).mock.calls[0]?.[0].content.match(/PARLOR-[a-f0-9-]{36}$/u)?.[0]!;
    history.rawXmtpMessages = [{ senderInboxId: "intended", content: code.toLowerCase(), createdAt: new Date().toISOString() }];
    await act(async () => root.render(<QueryClientProvider client={queryClient}><MemoryRouter>
      <FirstAssistantReply room={room} seat={seat} step={step} />
    </MemoryRouter></QueryClientProvider>));
    expect(container.querySelector("section")?.dataset.done).toBe("false");

    history.rawXmtpMessages = [{ senderInboxId: "intended", content: code, createdAt: new Date().toISOString() }];
    await act(async () => root.render(<QueryClientProvider client={queryClient}><MemoryRouter>
      <FirstAssistantReply room={room} seat={seat} step={step} />
    </MemoryRouter></QueryClientProvider>));
    expect(container.querySelector("section")?.dataset.done).toBe("true");
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.unstubAllGlobals();
  }
});

it("offers timeout recovery after 90 seconds with no matching echo reply", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(listRoomRevocations).mockReset().mockResolvedValue([]);
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  const container = document.createElement("div");
  const root = createRoot(container);
  const queryClient = testQueryClient();
  try {
    await renderInto(root, queryClient, "Codex");
    await act(async () => { await Promise.resolve(); });
    await clickButton(container, "验证助手回复");
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    await clickButton(container, "发送测试消息");
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("waiting_reply");

    await act(async () => { await vi.advanceTimersByTimeAsync(90_000); });
    expect(container.querySelector("[data-echo-state]")?.getAttribute("data-echo-state")).toBe("timed_out");
    expect(container.textContent).toContain("暂未收到匹配回复");
    expect(container.textContent).toContain("重新发送测试消息");
  } finally {
    await act(() => root.unmount());
    queryClient.clear();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});
