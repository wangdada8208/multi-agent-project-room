// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../../stores/authStore";
import { useChatStore } from "../../stores/chatStore";
import { registerRoomChecklistTransport, roomChecklistStorageKey } from "../../lib/encryptedRoomChecklist";
import {
  CHUNKED_ATTACHMENT_FRAME_PREFIX,
  clearChunkedAttachmentTransferState,
  encryptChunkedXmtpAttachment,
  registerOutboundChunkedAttachment,
} from "../../lib/encryptedAttachmentChunks";
import { serializeEncryptedAttachmentMessage } from "../../lib/xmtp/attachmentMessages";
import { openEncryptedDraft } from "../../lib/encryptedDrafts";
import { useRoomWorkspace } from "./useRoomWorkspace";

const mocks = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  track: vi.fn(),
  lockXmtpSession: vi.fn(),
  clearXmtpMessages: vi.fn(),
  clearEncryptedAttachmentMessages: vi.fn(),
  fetchTasks: vi.fn(),
  fetchAgents: vi.fn(),
  fetchTemplates: vi.fn(),
  fetchMessages: vi.fn(),
  listRoomRevocations: vi.fn(),
  roomTransport: "hub" as string,
  xmtpSession: null as null | Record<string, unknown>,
  search: {
    searchQuery: "",
    showSearch: false,
    searchResults: [],
    isSearching: false,
    searchSender: "",
    searchError: "",
    xmtpSenderOptions: [],
    setSearchQuery: vi.fn(),
    setShowSearch: vi.fn(),
    setSearchSender: vi.fn(),
    handleSearch: vi.fn(),
    closeSearch: vi.fn(),
  },
}));

vi.mock("../useWebSocket", () => ({ useWebSocket: () => ({ sendMessage: mocks.sendMessage }) }));
vi.mock("../useNotification", () => ({ useNotification: () => ({ enabled: false, toggle: vi.fn() }) }));
vi.mock("../useLocalHelper", () => ({ useLocalHelper: () => ({ reason: null, probe: null }) }));
vi.mock("../useAnalytics", () => ({ useAnalytics: () => ({ track: mocks.track }) }));
vi.mock("./useInviteFlow", () => ({
  useInviteFlow: () => ({ invite: { kind: "idle" }, dispatch: vi.fn(), accepting: false }),
  useInviteRedemption: () => vi.fn(),
}));
vi.mock("./useXmtpSession", () => ({
  useXmtpSession: () => mocks.xmtpSession ?? ({
    session: { kind: "locked" }, xmtpClient: null, setUnlockedKey: vi.fn(), lock: mocks.lockXmtpSession,
    listenRetry: 0, dispatch: vi.fn(), restartListener: vi.fn(), reconnect: vi.fn(), myXmtpAddress: null,
    draftKeyMaterial: null, bindingGroup: false, bindGroup: vi.fn(),
  }),
}));
vi.mock("./useXmtpMessages", () => ({
  useXmtpMessages: () => ({
    rawXmtpMessages: [], inboxAddresses: new Map(), updateInboxMap: vi.fn(), clear: mocks.clearXmtpMessages,
  }),
}));
vi.mock("./useGroupSync", () => ({ useGroupSync: vi.fn() }));
vi.mock("./useMessageSearch", () => ({ useMessageSearch: () => mocks.search }));
vi.mock("./usePendingRequests", () => ({ usePendingRequests: () => ({ requests: [], decide: vi.fn() }) }));
vi.mock("./useRoomRequestDecisions", () => ({ useRoomRequestDecisions: () => ({ joined: [] }) }));
vi.mock("./useSeatActions", () => ({ useSeatActions: () => ({}) }));
vi.mock("./useRoomData", () => ({
  useRoomData: () => ({
    roomQuery: {
      data: {
        id: "room-1",
        name: "测试房",
        description: "",
        created_at: "2026-01-01T00:00:00.000Z",
        transport: mocks.roomTransport,
        ...(mocks.roomTransport === "xmtp" ? { xmtp_group_id: "group-workspace-gate" } : {}),
      },
      isSuccess: true,
      refetch: vi.fn(),
    },
    permissionsQuery: {
      data: { members: [{
        user_id: "user-1",
        username: "owner",
        display_name: "主人",
        user_type: "human",
        role: "owner",
        xmtp_address: "0xabc00000000000000000000000000000000000aa",
      }] },
      isPending: false,
      refetch: vi.fn(),
    },
    roomSeatsQuery: { data: [], refetch: vi.fn() },
    myRoomRole: "owner",
    roomError: null,
    isObserver: false,
    pendingApproval: false,
  }),
}));
vi.mock("../../lib/seatGroupSync", () => ({
  listRoomRevocations: mocks.listRoomRevocations,
  unclosedRevocations: (revocations: { status?: string }[] | undefined | null) =>
    (revocations ?? []).filter((item) => item.status === "revoking"),
}));
vi.mock("../../lib/xmtp/attachmentMessages", async () => {
  const actual = await vi.importActual<typeof import("../../lib/xmtp/attachmentMessages")>("../../lib/xmtp/attachmentMessages");
  return { ...actual, clearEncryptedAttachmentMessages: mocks.clearEncryptedAttachmentMessages };
});
vi.mock("../../lib/api", () => ({
  fetchMessages: mocks.fetchMessages,
  fetchAgents: mocks.fetchAgents,
  fetchTasks: mocks.fetchTasks,
  fetchTemplates: mocks.fetchTemplates,
}));

type Workspace = ReturnType<typeof useRoomWorkspace>;
let latest: Workspace;

function DynamicProbe({ roomId }: { roomId: string }) {
  latest = useRoomWorkspace(roomId);
  return null;
}

let locationSearch = "";
function Probe() {
  latest = useRoomWorkspace("room-1");
  locationSearch = useLocation().search;
  return null;
}

async function flush(times = 5) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

async function flushUntil(check: () => boolean, description: string) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 2000) throw new Error(`Timed out waiting for ${description}`);
    await flush(1);
  }
}

describe("useRoomWorkspace room commands", () => {
  let host: HTMLDivElement;
  let root: Root;
  let client: QueryClient;
  const undoAuth = useAuthStore.getInitialState();
  const undoChat = useChatStore.getInitialState();

  function renderWorkspace() {
    act(() => root.render(<QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/rooms/room-1"]}><Probe /></MemoryRouter>
    </QueryClientProvider>));
  }

  function enableEncryptedWorkspace(sendText: (content: string, options?: unknown) => Promise<void>) {
    mocks.roomTransport = "xmtp";
    mocks.xmtpSession = {
      session: { kind: "ready" },
      xmtpClient: {
        inboxId: "inbox-own",
        conversations: {
          getConversationById: async () => ({ sendText }),
        },
      },
      setUnlockedKey: vi.fn(),
      lock: mocks.lockXmtpSession,
      listenRetry: 0,
      dispatch: vi.fn(),
      restartListener: vi.fn(),
      reconnect: vi.fn(),
      myXmtpAddress: "0xabc00000000000000000000000000000000000aa",
      draftKeyMaterial: "workspace-test-key-material",
      bindingGroup: false,
      bindGroup: vi.fn(),
    };
    renderWorkspace();
  }

  async function expectChecklistPublishBlocked() {
    const checklistSend = vi.fn(async (_content: string, _options?: unknown) => "wire-id");
    const unregister = registerRoomChecklistTransport("group-workspace-gate", { sendText: checklistSend });
    await flushUntil(() => latest.checklist.state === "ready", "encrypted checklist ready");
    await act(async () => {
      expect(latest.checklist.addItem({ title: "不能进旧群的清单事项", assigneeLabel: "我" })).toBeTruthy();
    });
    await flush(4);
    expect(checklistSend).not.toHaveBeenCalled();
    expect(latest.checklist.syncState).toBe("failed");
    unregister();
  }

  beforeEach(async () => {
    clearChunkedAttachmentTransferState();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    useAuthStore.setState({
      user: { id: "user-1", username: "owner", display_name: "主人", user_type: "human" },
      token: "hub-session-token",
      isAuthenticated: true,
    });
    useChatStore.setState({ messages: [], participants: [], tasks: [], connectionStatus: "open" });
    for (const fn of [mocks.sendMessage, mocks.track, mocks.lockXmtpSession, mocks.clearXmtpMessages, mocks.clearEncryptedAttachmentMessages]) fn.mockReset();
    for (const fn of [mocks.search.setSearchQuery, mocks.search.setShowSearch, mocks.search.closeSearch]) fn.mockReset();
    mocks.roomTransport = "hub";
    mocks.xmtpSession = null;
    mocks.listRoomRevocations.mockReset().mockResolvedValue([]);
    mocks.sendMessage.mockImplementation(async (input: {
      content: string;
      xmtpGroupId?: string | null;
      sendToXmtp?: (groupId: string, content: string) => Promise<void>;
    }) => {
      if (input.sendToXmtp && input.xmtpGroupId) await input.sendToXmtp(input.xmtpGroupId, input.content);
      return true;
    });
    mocks.fetchTasks.mockResolvedValue([]);
    mocks.fetchAgents.mockResolvedValue([]);
    mocks.fetchTemplates.mockResolvedValue([]);
    mocks.fetchMessages.mockResolvedValue([]);
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    renderWorkspace();
    await flush();
  });

  afterEach(() => {
    clearChunkedAttachmentTransferState();
    act(() => root.unmount());
    client.clear();
    host.remove();
    localStorage.clear();
    useAuthStore.setState(undoAuth);
    useChatStore.setState(undoChat);
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("does not carry a reply target across a room switch", async () => {
    const view = (roomId: string) => <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/rooms/${roomId}`]}><DynamicProbe roomId={roomId} /></MemoryRouter>
    </QueryClientProvider>;
    act(() => root.render(view("room-1")));
    await flush();
    act(() => latest.setReplyTarget({ id: "message-a", senderName: "甲房间助手", excerpt: "甲房间内容" }));
    expect(latest.replyTarget?.id).toBe("message-a");

    act(() => root.render(view("room-2")));
    expect(latest.replyTarget).toBeNull();
  });


  async function prepareWireAttachment(attachmentId = "workspace-chunked") {
    const byteSize = 240 * 1024 + 1;
    const bytes = new Uint8Array(byteSize);
    bytes.fill(19);
    const encrypted = await encryptChunkedXmtpAttachment({
      attachmentId,
      fileName: "workspace.bin",
      mimeType: "application/octet-stream",
      bytes,
    });
    registerOutboundChunkedAttachment({
      attachmentId,
      fileName: "workspace.bin",
      byteSize,
      chunks: encrypted.chunks,
    });
    return serializeEncryptedAttachmentMessage({
      text: "",
      attachment: {
        id: attachmentId,
        fileName: "workspace.bin",
        mimeType: "application/octet-stream",
        byteSize,
        createdAt: "2026-01-01T00:00:00.000Z",
        envelope: encrypted.envelope,
        key: encrypted.key,
      },
    });
  }

  it("intercepts checklist todos without sending chat and stores ciphertext only", async () => {
    await flushUntil(() => Boolean(latest.unencryptedDraftKeyMaterial), "unencrypted draft key material");
    await act(async () => {
      expect(latest.handleSend("/待办 确认价格")).toBe(true);
    });
    await flush();
    expect(mocks.sendMessage).not.toHaveBeenCalled();
    expect(latest.checklist.items.map((item) => item.title)).toContain("确认价格");
    const stored = localStorage.getItem(roomChecklistStorageKey({ roomId: "room-1", identityAddress: "user-1" })) ?? "";
    expect(stored).not.toContain("确认价格");
    expect(JSON.parse(stored)).toMatchObject({ v: 1 });
  });

  it("uses isolated device draft material instead of the login token for hub rooms", async () => {
    await flushUntil(() => Boolean(latest.unencryptedDraftKeyMaterial), "unencrypted draft key material");
    const material = latest.unencryptedDraftKeyMaterial;
    expect(material).toBeTruthy();
    expect(material).not.toBe("hub-session-token");
    const scope = { roomId: "room-1", identityAddress: "user-1" };
    openEncryptedDraft(scope, material)?.save("只有设备密钥能还原");
    expect(openEncryptedDraft(scope, material)?.text).toBe("只有设备密钥能还原");
    expect(openEncryptedDraft(scope, "hub-session-token")?.text).toBe("");
  });

  it("keeps xmtp rooms on the in-memory xmtp key material", async () => {
    const sendText = vi.fn(async (_content: string, _options?: unknown) => {});
    enableEncryptedWorkspace(sendText);
    await flush();
    expect(latest.draftKeyMaterial).toBe("workspace-test-key-material");
    expect(latest.unencryptedDraftKeyMaterial).toBeNull();
  });

  it("opens search and invite locally from slash commands", async () => {
    await act(async () => {
      expect(latest.handleSend("/搜索 价格")).toBe(true);
      expect(latest.handleSend("/邀请")).toBe(true);
    });
    expect(mocks.search.setSearchQuery).toHaveBeenCalledWith("价格");
    expect(mocks.search.setShowSearch).toHaveBeenCalledWith(true);
    expect(locationSearch).toContain("panel=invite");
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it("handles the shared window event contract for search invite and lock", async () => {
    await act(async () => {
      window.dispatchEvent(new CustomEvent("parlor:room-command", { detail: { type: "room.search", query: "价格" } }));
      window.dispatchEvent(new CustomEvent("parlor:room-command", { detail: { type: "room.invite" } }));
      window.dispatchEvent(new CustomEvent("parlor:room-command", { detail: { type: "room.lock" } }));
    });
    expect(mocks.search.setSearchQuery).toHaveBeenCalledWith("价格");
    expect(mocks.search.setShowSearch).toHaveBeenCalledWith(true);
    expect(locationSearch).toContain("panel=invite");
    expect(mocks.clearXmtpMessages).toHaveBeenCalled();
    expect(mocks.clearEncryptedAttachmentMessages).toHaveBeenCalled();
    expect(mocks.search.closeSearch).toHaveBeenCalled();
    expect(mocks.lockXmtpSession).toHaveBeenCalled();
  });

  it("sends unknown slash text and mixed command-looking drafts verbatim", async () => {
    await act(async () => {
      expect(await latest.handleSend("/foo 不要丢")).toBe(true);
      expect(await latest.handleSend("前面保留\n/锁定\n后面保留")).toBe(true);
    });
    expect(mocks.sendMessage).toHaveBeenCalledTimes(2);
    expect(mocks.sendMessage.mock.calls[0][0].content).toBe("/foo 不要丢");
    expect(mocks.sendMessage.mock.calls[1][0].content).toBe("前面保留\n/锁定\n后面保留");
    expect(mocks.lockXmtpSession).not.toHaveBeenCalled();
  });

  it("fail-closes ordinary and checklist sends while the first revocation read is loading", async () => {
    mocks.listRoomRevocations.mockReturnValue(new Promise(() => {}));
    const sendText = vi.fn(async (_content: string, _options?: unknown) => {});
    enableEncryptedWorkspace(sendText);
    await flush(4);
    expect(latest.revocationGateState).toBe("loading");
    expect(latest.canSendNow).toBe(false);
    await act(async () => {
      expect(await latest.handleSend("这条正文不能发出去")).toBe(false);
    });
    expect(mocks.sendMessage).not.toHaveBeenCalled();
    expect(sendText).not.toHaveBeenCalled();
    await expectChecklistPublishBlocked();
  });

  it("fail-closes ordinary and checklist sends when revocation reading fails", async () => {
    mocks.listRoomRevocations.mockRejectedValue(new Error("network down"));
    const sendText = vi.fn(async (_content: string, _options?: unknown) => {});
    enableEncryptedWorkspace(sendText);
    await flushUntil(() => latest.revocationGateState === "error", "revocation error gate");
    expect(latest.canSendNow).toBe(false);
    await act(async () => {
      expect(await latest.handleSend("这条正文不能发出去")).toBe(false);
    });
    expect(sendText).not.toHaveBeenCalled();
    await expectChecklistPublishBlocked();
  });

  it("fail-closes ordinary and checklist sends while any revocation is open", async () => {
    mocks.listRoomRevocations.mockResolvedValue([{ status: "revoking" }]);
    const sendText = vi.fn(async (_content: string, _options?: unknown) => {});
    enableEncryptedWorkspace(sendText);
    await flushUntil(() => latest.revocationGateState === "blocked", "revocation blocked gate");
    expect(latest.canSendNow).toBe(false);
    await act(async () => {
      expect(await latest.handleSend("这条正文不能发出去")).toBe(false);
    });
    expect(sendText).not.toHaveBeenCalled();
    await expectChecklistPublishBlocked();
  });


  it("fans out a prepared encrypted attachment as manifest first and encrypted chunks after it", async () => {
    mocks.listRoomRevocations.mockResolvedValue([]);
    const sent: string[] = [];
    const sendText = vi.fn(async (content: string, _options?: unknown) => { sent.push(content); });
    enableEncryptedWorkspace(sendText);
    await flushUntil(() => latest.revocationGateState === "clear" && latest.canSendNow, "clear gate before attachment send");
    const wire = await prepareWireAttachment("workspace-chunked-send");
    const delivered = latest.handleSend(wire);
    expect(typeof delivered).not.toBe("boolean");
    await act(async () => {
      await expect(delivered).resolves.toBe(true);
    });
    expect(sent).toHaveLength(3);
    expect(sent[0]).toBe(wire);
    expect(sent.slice(1).every((content) => content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX))).toBe(true);
  });

  it("emits zero chunk writes when a fresh revocation appears before a chunked send", async () => {
    mocks.listRoomRevocations.mockResolvedValue([]);
    const sendText = vi.fn(async (_content: string, _options?: unknown) => {});
    enableEncryptedWorkspace(sendText);
    await flushUntil(() => latest.revocationGateState === "clear" && latest.canSendNow, "initially clear gate");
    const wire = await prepareWireAttachment("workspace-chunked-blocked");

    const nowSpy = vi.spyOn(Date, "now");
    nowSpy.mockReturnValue(Date.now() + 16_001);
    mocks.listRoomRevocations.mockResolvedValue([{ status: "revoking" }]);
    await act(async () => {
      await expect(latest.handleSend(wire)).rejects.toThrow("有成员撤权还没完成加密群核对");
    });
    expect(sendText).not.toHaveBeenCalled();
  });

  it("refreshes a stale snapshot and blocks a revocation created on another device before any xmtp send", async () => {
    mocks.listRoomRevocations.mockResolvedValue([]);
    const sendText = vi.fn(async (_content: string, _options?: unknown) => {});
    enableEncryptedWorkspace(sendText);
    await flushUntil(() => latest.revocationGateState === "clear" && latest.canSendNow, "initially clear revocation gate");

    const nowSpy = vi.spyOn(Date, "now");
    nowSpy.mockReturnValue(Date.now() + 16_001);
    mocks.listRoomRevocations.mockResolvedValue([{ status: "revoking" }]);
    await act(async () => {
      await expect(latest.handleSend("过期快照下的正文")).rejects.toThrow("有成员撤权还没完成加密群核对");
    });
    expect(sendText).not.toHaveBeenCalled();

    const checklistSend = vi.fn(async (_content: string, _options?: unknown) => "wire-id");
    const unregister = registerRoomChecklistTransport("group-workspace-gate", { sendText: checklistSend });
    await act(async () => {
      expect(latest.checklist.addItem({ title: "过期快照下的清单事项", assigneeLabel: "我" })).toBeTruthy();
    });
    await flush(4);
    expect(checklistSend).not.toHaveBeenCalled();
    unregister();
  });
});
