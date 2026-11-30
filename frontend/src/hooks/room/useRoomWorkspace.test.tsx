// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../../stores/authStore";
import { useChatStore } from "../../stores/chatStore";
import { roomChecklistStorageKey } from "../../lib/encryptedRoomChecklist";
import { useRoomWorkspace } from "./useRoomWorkspace";

const mocks = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  track: vi.fn(),
  lockXmtpSession: vi.fn(),
  clearXmtpMessages: vi.fn(),
  fetchTasks: vi.fn(),
  fetchAgents: vi.fn(),
  fetchTemplates: vi.fn(),
  fetchMessages: vi.fn(),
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
  useXmtpSession: () => ({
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
      data: { id: "room-1", name: "测试房", description: "", created_at: "2026-01-01T00:00:00.000Z", transport: "hub" },
      isSuccess: true,
      refetch: vi.fn(),
    },
    permissionsQuery: {
      data: { members: [{ user_id: "user-1", username: "owner", display_name: "主人", user_type: "human", role: "owner" }] },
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
vi.mock("../../lib/api", () => ({
  fetchMessages: mocks.fetchMessages,
  fetchAgents: mocks.fetchAgents,
  fetchTasks: mocks.fetchTasks,
  fetchTemplates: mocks.fetchTemplates,
}));

type Workspace = ReturnType<typeof useRoomWorkspace>;
let latest: Workspace;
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

describe("useRoomWorkspace room commands", () => {
  let host: HTMLDivElement;
  let root: Root;
  let client: QueryClient;
  const undoAuth = useAuthStore.getInitialState();
  const undoChat = useChatStore.getInitialState();

  beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    useAuthStore.setState({
      user: { id: "user-1", username: "owner", display_name: "主人", user_type: "human" },
      token: "hub-session-token",
      isAuthenticated: true,
    });
    useChatStore.setState({ messages: [], participants: [], tasks: [], connectionStatus: "open" });
    for (const fn of [mocks.sendMessage, mocks.track, mocks.lockXmtpSession, mocks.clearXmtpMessages]) fn.mockReset();
    for (const fn of [mocks.search.setSearchQuery, mocks.search.setShowSearch, mocks.search.closeSearch]) fn.mockReset();
    mocks.sendMessage.mockResolvedValue(true);
    mocks.fetchTasks.mockResolvedValue([]);
    mocks.fetchAgents.mockResolvedValue([]);
    mocks.fetchTemplates.mockResolvedValue([]);
    mocks.fetchMessages.mockResolvedValue([]);
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root.render(<QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/rooms/room-1"]}><Probe /></MemoryRouter>
    </QueryClientProvider>));
    await flush();
  });

  afterEach(() => {
    act(() => root.unmount());
    client.clear();
    host.remove();
    localStorage.clear();
    useAuthStore.setState(undoAuth);
    useChatStore.setState(undoChat);
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("intercepts checklist todos without sending chat and stores ciphertext only", async () => {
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
});
