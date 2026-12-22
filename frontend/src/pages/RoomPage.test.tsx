// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { isHex, recoverMessageAddress } from "viem";
import { generatePrivateKey } from "viem/accounts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../stores/authStore";
import { useChatStore } from "../stores/chatStore";
import { hasUnlockedXmtpKey, inboxAddress, lockXmtpIdentity } from "../lib/xmtpLocalIdentity";
import { saveEncryptedRoomChecklist } from "../lib/encryptedRoomChecklist";
import { RoomPage } from "./RoomPage";

const sdk = vi.hoisted(() => ({
  init: vi.fn(),
  reload: vi.fn(),
  group: vi.fn(),
  close: vi.fn(),
}));
const undoSession = useAuthStore.getInitialState();
let roomTransport: string;
let roomRole: string;
let roomStatusCode: number;
let roomErrorBody: Record<string, unknown>;
let messageStatusCode: number;
let seatRows: Record<string, unknown>[];
let redemptionRows: Record<string, unknown>[];
let workStateRows: Record<string, unknown>[];
let root: Root;
let container: HTMLDivElement;
let client: QueryClient;
const addressKey = generatePrivateKey();
const challenge = "Authenticate this test room invite";
const fetcher = vi.fn<typeof fetch>();
const scrollIntoView = vi.fn();
Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
  configurable: true,
  value: scrollIntoView,
});

vi.mock("../hooks/useWebSocket", () => ({ useWebSocket: () => ({ sendMessage: vi.fn() }) }));
vi.mock("../components/XmtpUnlock", () => ({
  XmtpUnlock: ({ onUnlock }: { onUnlock: (key: string) => void }) =>
    <button type="button" onClick={() => onUnlock(addressKey)}>Unlock test identity</button>,
}));
vi.mock("../lib/xmtpLocalIdentity", async (getOriginal) => ({
  ...await getOriginal<typeof import("../lib/xmtpLocalIdentity")>(),
  createLocalXmtpClient: sdk.init,
}));

beforeEach(() => {
  vi.useFakeTimers();
  scrollIntoView.mockClear();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue("iPhone");
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  lockXmtpIdentity();
  roomTransport = "xmtp";
  roomRole = "owner";
  roomStatusCode = 200;
  roomErrorBody = {};
  messageStatusCode = 200;
  seatRows = [];
  redemptionRows = [];
  workStateRows = [];
  useAuthStore.setState({ user: { id: "owner", username: "owner", display_name: "Owner", user_type: "human" } });
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);

  sdk.group.mockReset().mockResolvedValue(undefined);
  sdk.init.mockReset().mockImplementation(async () => ({
    inboxId: "my-inbox",
    close: sdk.close,
    conversations: {
      syncAll: sdk.reload.mockResolvedValue(undefined),
      getConversationById: sdk.group,
      streamAllMessages: async () => {
        let stop: (() => void) | undefined;
        return {
          [Symbol.asyncIterator]() { return this; },
          next: () => new Promise((resolve) => { stop = () => resolve({ done: true }); }),
          return: async () => { stop?.(); return { done: true }; },
        };
      },
    },
  }));
  fetcher.mockReset().mockImplementation(async (input) => {
    const url = new URL(String(input), window.location.origin);
    const decision = url.pathname.match(/^\/api\/v1\/rooms\/room\/redemptions\/([^/]+)\/(approve|deny)$/u);
    if (decision) {
      const status = decision[2] === "approve" ? "approved" : "denied";
      const decidedAt = new Date().toISOString();
      redemptionRows = redemptionRows.map((item) => item.id === decision[1] ? { ...item, status, decided_at: decidedAt } : item);
      const row = redemptionRows.find((item) => item.id === decision[1]) ?? { id: decision[1], kind: "human", status, decided_at: decidedAt };
      return Response.json({ redemption: row });
    }
    switch (url.pathname) {
      case "/api/v1/rooms/room":
        if (roomStatusCode !== 200) return Response.json(roomErrorBody, { status: roomStatusCode });
        return Response.json({ room: { id: "room", name: "Regression room", transport: roomTransport, xmtp_group_id: "group" } });
      case "/api/v1/rooms/room/permissions":
        return Response.json({ members: [{ user_id: "owner", role: roomRole }] });
      case "/api/v1/rooms/room/invites": return Response.json({ invites: [] });
      case "/api/v1/rooms/room/redemptions": return Response.json({ redemptions: redemptionRows });
      case "/api/v1/rooms/room/seat-work-states": return Response.json(workStateRows);
      case "/api/v1/rooms/room/docs": return Response.json({ docs: [], has_more: false });
      case "/api/v1/rooms/room/tasks": return Response.json({ tasks: [] });
      case "/api/v1/rooms/room/messages":
        if (messageStatusCode !== 200) return Response.json({}, { status: messageStatusCode });
        return Response.json({ messages: [] });
      case "/api/v1/rooms/room/seats": return Response.json(seatRows);
      case "/api/v1/invites/sample-invite/accept": return Response.json({ room_id: "room", role: "member" });
      case "/api/v1/invites/nonce": return Response.json({ nonce: "one-time-nonce", message: challenge });
      case "/api/v1/invites/sample-invite/redeem": return Response.json({ status: "pending" });
      default: return Response.json({});
    }
  });
  vi.stubGlobal("fetch", fetcher);
});

afterEach(() => {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1024 });
  act(() => root.unmount());
  client.clear();
  container.remove();
  useAuthStore.setState(undoSession);
  useChatStore.setState(useChatStore.getInitialState());
  lockXmtpIdentity();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function advance(ms = 5) {
  await act(async () => vi.advanceTimersByTimeAsync(ms));
}

function setViewportWidth(width: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: width });
  window.dispatchEvent(new Event("resize"));
}

async function renderRoom(path = "/rooms/room") {
  await act(async () => root.render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[path]}>
          <Routes><Route path="/rooms/:roomId" element={<RoomPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>
    </StrictMode>,
  ));
  await advance();
}

async function unlock() {
  const button = [...container.querySelectorAll("button")].find((item) => item.textContent === "Unlock test identity");
  expect(button).toBeDefined();
  await act(async () => button?.click());
  await advance();
}

async function clickImmediateLock() {
  const badge = container.querySelector<HTMLButtonElement>(".wb-encryption__badge");
  expect(badge).toBeDefined();
  await act(async () => badge?.click());
  await advance();
  const button = [...container.querySelectorAll("button")].find((item) => item.textContent === "立即锁定");
  expect(button).toBeDefined();
  await act(async () => button?.click());
  await advance();
}

function calls(path: string) {
  return fetcher.mock.calls.filter(([url]) => new URL(String(url), window.location.origin).pathname === path);
}

function pendingRedemption(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: "redemption-1",
    token: "invite-token",
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-linxi",
    redeemer_address: null,
    redeemer_display_name: "林溪",
    redeemer_username: "linxi",
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-29T10:00:00.000Z",
    ...overrides,
  };
}

describe("room security and state integration", () => {
  it.each([
    [403, "你没有这个房间的访问权限"],
    [404, "房间不存在或已删除"],
    [410, "邀请已过期"],
  ] as const)("shows the room-specific message for HTTP %s", async (status, message) => {
    roomStatusCode = status;
    await renderRoom();
    expect(container.querySelector(".page-error")?.textContent).toContain(message);
    const homeLink = container.querySelector<HTMLAnchorElement>('.page-error a[href="/home"]');
    expect(homeLink).not.toBeNull();
    expect(homeLink?.className).toContain("btn");
    expect(homeLink?.className).toContain("btn-secondary");
    expect(calls("/api/v1/rooms/room")).toHaveLength(1);
  });

  it("refetches a failed room load from the error card", async () => {
    roomStatusCode = 403;
    await renderRoom();
    expect(calls("/api/v1/rooms/room")).toHaveLength(1);

    roomStatusCode = 200;
    const retry = [...container.querySelectorAll("button")].find((button) => button.textContent === "重新加载");
    expect(retry).toBeDefined();
    await act(async () => retry?.click());
    await advance();

    expect(calls("/api/v1/rooms/room")).toHaveLength(2);
    expect(container.textContent).toContain("Regression room");
  });

  it("refetches failed hub messages without refreshing the page", async () => {
    roomTransport = "hub";
    messageStatusCode = 500;
    await renderRoom();

    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("消息加载失败");
    expect(calls("/api/v1/rooms/room/messages")).toHaveLength(1);

    messageStatusCode = 200;
    const retry = [...container.querySelectorAll("button")].find((button) => button.textContent === "重新加载");
    expect(retry).toBeDefined();
    await act(async () => retry?.click());
    await advance();

    expect(calls("/api/v1/rooms/room/messages")).toHaveLength(2);
    expect(container.textContent).toContain("对话已就绪");
  });

  it("shows a branded waiting page instead of an access-denied dead end while approval is pending", async () => {
    roomStatusCode = 403;
    roomErrorBody = { detail: { code: "pending_approval", message: "已提交加入申请，等待房主批准" } };
    await renderRoom();
    const page = container.querySelector(".page-error");
    expect(page?.textContent).toContain("Parlor");
    expect(page?.textContent).toContain("已提交加入申请");
    expect(page?.textContent).toContain("房主批准后会自动允许进入");
    expect(page?.textContent).toContain("为什么需要房主确认");
    expect(page?.textContent).toContain("正在自动检查状态");
    expect(page?.textContent).not.toContain("你没有这个房间的访问权限");
    expect(page?.textContent).not.toMatch(/XMTP|Hub|token|scope/iu);
    expect([...page?.querySelectorAll("button") ?? []].some((button) => button.textContent === "立即检查")).toBe(true);
    expect(page?.querySelector('a[href="/home"]')?.textContent).toContain("回到我的房间");
  });

  it("passes owner recovery context so a sole owner outside the group gets a new-room exit", async () => {
    await renderRoom();
    await unlock();
    await advance();

    expect(container.textContent).toContain("这台设备的钥匙已更换，暂时无法解密原来的对话");
    expect(container.textContent).not.toContain("请向房主索取邀请链接");
    const newRoom = [...container.querySelectorAll("a")].find((link) => link.textContent === "新建一个房间");
    expect(newRoom?.getAttribute("href")).toBe("/home");
  });

  it("sends one signed nonce after acceptance, shows one pending card and keeps the in-memory unlock across room exits", async () => {
    roomRole = "member";
    await renderRoom("/rooms/room?invite=sample-invite");
    expect(calls("/api/v1/invites/sample-invite/accept")).toHaveLength(1);
    await unlock();
    expect(hasUnlockedXmtpKey()).toBe(true);
    const nonce = calls("/api/v1/invites/nonce");
    const redeemed = calls("/api/v1/invites/sample-invite/redeem");
    expect(nonce).toHaveLength(1);
    expect(redeemed).toHaveLength(1);
    expect(fetcher.mock.calls.indexOf(nonce[0])).toBeLessThan(fetcher.mock.calls.indexOf(redeemed[0]));
    expect(JSON.parse(String(nonce[0][1]?.body))).toEqual({ action: "invite-redeem", resource: "sample-invite", address: inboxAddress(addressKey) });
    const payload = JSON.parse(String(redeemed[0][1]?.body));
    expect(payload).toMatchObject({ nonce: "one-time-nonce", xmtp_address: inboxAddress(addressKey) });
    expect(isHex(payload.signature)).toBe(true);
    if (!isHex(payload.signature)) throw new Error("Missing EIP-191 signature");
    expect((await recoverMessageAddress({ message: challenge, signature: payload.signature })).toLowerCase()).toBe(inboxAddress(addressKey));
    expect(container.textContent).toContain("入房申请已提交，等待房主批准");
    expect(container.textContent).not.toContain("这台设备还看不到房间里的加密聊天");
    expect(container.querySelector('a[href^="http://127.0.0.1"]')).toBeNull();
    await act(async () => root.render(null));
    expect(hasUnlockedXmtpKey()).toBe(true);
  });

  it("keeps encrypted messages and search text off the Hub, hides files and share, and pauses mobile helper navigation", async () => {
    const firstSentAt = Date.now() - 25000;
    const history = [
      {
        conversationId: "group", senderInboxId: "remote", id: "message-oldest",
        content: "<script>local needle</script>", sentAt: new Date(firstSentAt),
      },
      ...Array.from({ length: 24 }, (_, index) => ({
        conversationId: "group", senderInboxId: "remote", id: `message-filler-${index}`,
        content: `filler ${index}`, sentAt: new Date(firstSentAt + (index + 1) * 1000),
      })),
    ];
    sdk.group.mockResolvedValue({
      sync: async () => {},
      members: async () => [],
      messages: async () => history,
    });
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    await renderRoom();
    await unlock();
    expect(container.textContent).toContain("<script>local needle</script>");
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector('button[title="分享只读链接"]')).toBeNull();
    const files = [...container.querySelectorAll("button")].find((button) => button.textContent?.trim() === "文件");
    expect(files).toBeUndefined();
    expect(container.querySelector('a[href^="http://127.0.0.1"]')).toBeNull();
    expect(open).not.toHaveBeenCalled();
    const search = container.querySelector<HTMLButtonElement>('button[title="本机搜索加密消息"]');
    expect(search).toBeDefined();
    await act(async () => search?.click());
    const input = container.querySelector<HTMLInputElement>(".search-bar input");
    if (!input) throw new Error("Missing encrypted search input");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "local needle");
      input?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(container.querySelector(".search-results")?.textContent).toContain("local needle");
    const result = container.querySelector<HTMLButtonElement>(".search-result");
    expect(result?.tagName).toBe("BUTTON");
    await act(async () => result?.click());
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "center" });
    expect(container.querySelector(".wb-search-hit")?.textContent).toContain("local needle");
    await advance(1500);
    expect(container.querySelector(".wb-search-hit")).toBeNull();
    expect(calls("/api/v1/rooms/room/messages")).toHaveLength(0);
    expect(calls("/api/v1/rooms/room/messages/search")).toHaveLength(0);
    expect(calls("/api/v1/rooms/room/share")).toHaveLength(0);
    expect(fetcher.mock.calls.some(([url]) => String(url).startsWith("http://127.0.0.1"))).toBe(false);
  });

  it("explains the locked composer state in plain Chinese", async () => {
    await renderRoom();

    expect(container.textContent).toContain("解锁这把房间锁后就能发消息");
    expect(container.textContent).not.toContain("等待加密连接就绪…");
    expect(container.textContent).not.toContain("正在准备加密连接…");
  });

  it("keeps the preparing copy while the unlocked client is connecting", async () => {
    sdk.init.mockImplementation(() => new Promise(() => {}));
    await renderRoom();
    await unlock();

    expect(sdk.init).toHaveBeenCalled();
    expect(container.textContent).toContain("正在准备加密连接…");
    expect(container.textContent).not.toContain("解锁这把房间锁后就能发消息");
    expect(container.textContent).not.toContain("等待加密连接就绪…");
  });

  it("immediate lock removes decrypted plaintext copies and re-unlocking reloads history", async () => {
    const secret = "lock-removes-this-secret";
    sdk.group.mockResolvedValue({
      sync: async () => {},
      members: async () => [],
      messages: async () => [{
        conversationId: "group", senderInboxId: "remote", id: "message-before-lock",
        content: secret, sentAt: new Date(Date.now()),
      }],
    });
    await renderRoom();
    await unlock();
    expect(container.textContent).toContain(secret);

    const searchToggle = container.querySelector<HTMLButtonElement>('button[title="本机搜索加密消息"]');
    expect(searchToggle).toBeDefined();
    await act(async () => searchToggle?.click());
    const input = container.querySelector<HTMLInputElement>(".search-bar input");
    if (!input) throw new Error("Missing encrypted search input");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "lock-removes");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await advance();
    expect(container.querySelector(".search-results")?.textContent).toContain(secret);

    const reply = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.getAttribute("aria-label") === "回复此消息");
    expect(reply).toBeDefined();
    await act(async () => reply?.click());
    expect(container.querySelector(".chat-input__reply-text")?.textContent).toContain(secret);

    await clickImmediateLock();
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(container.textContent).not.toContain(secret);
    expect(container.querySelector(".wb-search")).toBeNull();
    expect(container.querySelector(".chat-input__reply-text")).toBeNull();
    expect(container.querySelector('textarea[aria-label="输入消息"]')).toBeNull();
    expect(container.textContent).toContain("解锁这把房间锁后就能发消息");
    expect(container.textContent).not.toContain("等待加密连接就绪…");
    expect(container.textContent).toContain("Unlock test identity");

    await unlock();
    expect(container.textContent).toContain(secret);
    expect(container.querySelector('textarea[aria-label="输入消息"]')).not.toBeNull();
  });

  it("immediate lock removes decrypted checklist entries and shows the locked checklist state", async () => {
    const checklistSecret = "锁定后不能看到的验收项";
    expect(await saveEncryptedRoomChecklist({
      roomId: "room",
      identityAddress: inboxAddress(addressKey),
      keyMaterial: addressKey,
      items: [{
        id: "checklist-before-lock",
        title: checklistSecret,
        assigneeLabel: "Owner",
        status: "doing",
        createdAt: "2026-01-01T00:00:00.000Z",
        updatedAt: "2026-01-01T00:00:00.000Z",
      }],
    })).toBe(true);
    sdk.group.mockResolvedValue({
      sync: async () => {},
      members: async () => [],
      messages: async () => [],
    });
    await renderRoom();
    await unlock();
    for (let attempt = 0; attempt < 5 && !container.textContent?.includes(checklistSecret); attempt += 1) {
      await advance();
    }
    expect(container.textContent).toContain(checklistSecret);

    await clickImmediateLock();
    expect(container.textContent).not.toContain(checklistSecret);
    expect(container.textContent).toContain("解锁后可见");
  });

  it("shows direct first actions in an empty ready room and keeps invite reachable on mobile", async () => {
    sdk.group.mockResolvedValue({
      sync: async () => {}, members: async () => [], messages: async () => [], addMembersByIdentifiers: vi.fn(),
    });
    await renderRoom();
    await unlock();

    expect(container.textContent).toContain("端到端加密对话已就绪");
    expect(container.querySelector('a[href="/agents?room=room"]')?.textContent).toContain("接入助手");
    expect([...container.querySelectorAll("button")].some((button) => button.textContent === "邀请同事")).toBe(true);
    const mobileInvite = container.querySelector<HTMLButtonElement>('button[aria-label="邀请成员或助手"]');
    expect(mobileInvite).not.toBeNull();
    await act(async () => mobileInvite?.click());
    expect(container.textContent).toContain("快速接入云端助手");
  });

  it("does not float the inspector status pill over the empty encrypted-room onboarding card", async () => {
    redemptionRows = [pendingRedemption()];
    sdk.group.mockResolvedValue({
      sync: async () => {}, members: async () => [], messages: async () => [], addMembersByIdentifiers: vi.fn(),
    });
    await renderRoom();
    await unlock();

    expect(container.textContent).toContain("端到端加密对话已就绪");
    expect(container.querySelector(".wb-stream__inner .wb-decision-card")?.textContent).toContain("林溪 想加入房间");
    expect(container.querySelector(".wb-inspector-status-pill")).toBeNull();
  });

  it("offers two starter chips for one online assistant and prefills the composer", async () => {
    seatRows = [{
      seat_id: "seat-1", room_id: "room", agent_user_id: "agent-user", agent_display_name: "助手",
      owner_user_id: "owner", kind: "cloud-agent", trust_tier: "cloud-api", xmtp_address: "",
      group_status: "added", source: "invite", paused_at: null,
    }];
    sdk.group.mockResolvedValue({
      sync: async () => {}, members: async () => [], messages: async () => [], addMembersByIdentifiers: vi.fn(),
    });
    await renderRoom();
    await unlock();
    await advance();

    const chips = [...container.querySelectorAll("button")].filter((button) => button.textContent?.startsWith("@助手"));
    expect(chips.length).toBeGreaterThanOrEqual(2);
    await act(async () => chips[0]?.click());
    const composer = container.querySelector<HTMLTextAreaElement>('textarea[aria-label="输入消息"]');
    expect(composer?.value).toContain("@助手 你好，请先介绍一下你能协助的工作");
  });

  it("uses cached permissions during sync polling and seat query updates", async () => {
    sdk.group.mockResolvedValue({
      sync: async () => {}, members: async () => [], messages: async () => [], addMembersByIdentifiers: vi.fn(),
    });
    await renderRoom();
    await unlock();
    expect(container.textContent).toContain("端到端加密对话已就绪");
    expect(calls("/api/v1/rooms/room/redemptions").filter(([url]) => !String(url).includes("?"))).toHaveLength(1);
    await act(async () => client.setQueryData(["rooms", "room", "seats"], [
      { seat_id: "old-seat", group_status: "removed", xmtp_address: "", agent_display_name: "Old seat" },
    ]));
    await advance();
    expect(calls("/api/v1/rooms/room/redemptions").filter(([url]) => !String(url).includes("?"))).toHaveLength(1);
    await advance(11_000);
    expect(calls("/api/v1/rooms/room/redemptions").filter(([url]) => !String(url).includes("?")).length).toBeGreaterThan(1);
    expect(calls("/api/v1/rooms/room/permissions")).toHaveLength(1);
  });
  it("keeps the wide desktop inspector at status level by default and opens the focus panel from a deep link", async () => {
    roomTransport = "hub";
    await renderRoom();
    expect(container.textContent).toContain("对话已就绪");
    expect(container.querySelector(".wb-inspector")).toBeNull();
    expect(container.querySelector(".wb-inspector-status-pill")).toBeNull();
  });

  it("opens both composer menus and toggles the desktop inspector from the room", async () => {
    roomTransport = "hub";
    useChatStore.setState({ connectionStatus: "open" });
    setViewportWidth(1440);
    await renderRoom();
    const input = container.querySelector("textarea.wb-composer__input");
    if (!(input instanceof HTMLTextAreaElement)) throw new Error("Missing composer");
    expect(input.disabled).toBe(false);
    expect(document.activeElement).toBe(document.body);
    const press = (key: string, init?: KeyboardEventInit) => {
      const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
      act(() => (document.activeElement ?? document.body).dispatchEvent(event));
      return event.defaultPrevented;
    };

    expect(press("/", { isComposing: true })).toBe(false);
    expect(press("/")).toBe(true);
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("/");
    expect(input.selectionStart).toBe(1);
    expect(document.body.querySelector('[role="listbox"][aria-label="可用动作"]')).not.toBeNull();
    expect(press(".", { ctrlKey: true })).toBe(false);
    expect(press("Escape")).toBe(true);
    expect(document.activeElement).toBe(input);
    expect(document.body.querySelector('[role="listbox"]')).toBeNull();
    act(() => input.blur());

    expect(press("/")).toBe(true);
    expect(input.value).toBe("/");
    act(() => input.blur());
    expect(press("@", { shiftKey: true })).toBe(true);
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("/ @");
    expect(document.body.querySelector('[role="listbox"][aria-label="提及候选"]')).not.toBeNull();
    act(() => input.blur());

    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.append(dialog);
    try {
      expect(press(".", { metaKey: true })).toBe(false);
      expect(press("@", { shiftKey: true })).toBe(false);
      expect(document.activeElement).toBe(document.body);
    } finally {
      dialog.remove();
    }
    expect(press(".", { ctrlKey: true })).toBe(true);
    expect(container.querySelector(".wb-inspector--peek")).not.toBeNull();
    expect(press(".", { metaKey: true })).toBe(true);
    expect(container.querySelector(".wb-inspector")).toBeNull();
  });

  it("keeps panel deep links on the full focus inspector", async () => {
    roomTransport = "hub";
    await renderRoom("/rooms/room?panel=invite");
    await advance();

    expect(container.querySelector(".wb-inspector")).not.toBeNull();
    expect(container.querySelector(".wb-inspector__tabs")).not.toBeNull();
    expect(container.textContent).toContain("快速接入云端助手");
  });

  it("renders an inline owner decision card, opens peek from the status pill, and approves without navigation", async () => {
    roomTransport = "hub";
    redemptionRows = [pendingRedemption()];
    await renderRoom();
    await advance();
    await advance();

    const card = container.querySelector(".wb-stream__inner .wb-decision-card");
    expect(card?.textContent).toContain("林溪 想加入房间");
    expect(card?.textContent).toContain("同意后可以进房一起协作；拒绝后不会进入。");
    expect(container.querySelector(".wb-pending")).toBeNull();
    expect(container.querySelector(".wb-inspector-status-pill")?.textContent).toContain("1 件等你处理");

    await act(async () => container.querySelector<HTMLButtonElement>(".wb-inspector-status-pill")?.click());
    await advance();
    expect(container.querySelector(".wb-inspector--peek")?.textContent).toContain("等你拍板");
    expect(container.querySelector(".wb-inspector--peek")?.textContent).toContain("林溪");

    const approve = [...container.querySelectorAll<HTMLButtonElement>(".wb-decision-card button")]
      .find((button) => button.textContent === "同意");
    expect(approve).toBeDefined();
    await act(async () => approve?.click());
    await advance();
    await advance();

    expect(calls("/api/v1/rooms/room/redemptions/redemption-1/approve")).toHaveLength(1);
    expect(container.querySelector(".wb-decision-card")).toBeNull();
  });

  it("shows a one-line assistant status strip and opens peek without task details", async () => {
    seatRows = [{
      seat_id: "seat-1", room_id: "room", agent_user_id: "agent-user", agent_display_name: "小林",
      owner_user_id: "owner", kind: "cloud-agent", trust_tier: "cloud-api", xmtp_address: "",
      group_status: "added", source: "invite", paused_at: null,
    }];
    workStateRows = [{ seat_id: "seat-1", work_state: "working", updated_at: "2026-11-29T10:00:00.000Z" }];
    await renderRoom();
    await advance();
    await advance();

    const strip = container.querySelector(".wb-assistant-strip");
    expect(strip?.textContent).toContain("小林");
    expect(strip?.textContent).toContain("干活中");
    expect(strip?.textContent).not.toMatch(/query|payload|http|stack|\/tmp/iu);

    const row = container.querySelector<HTMLButtonElement>(".wb-assistant-strip__row");
    await act(async () => row?.click());
    await advance();
    const peek = container.querySelector(".wb-inspector--peek");
    expect(peek?.textContent).toContain("助手状态");
    expect(peek?.textContent).toContain("小林");
    expect(peek?.textContent).toContain("完整管理");
  });


  it("renders exactly one inline decision strip per pending request and keeps decisions out of the mobile deck", async () => {
    setViewportWidth(390);
    redemptionRows = [
      pendingRedemption(),
      pendingRedemption({
        id: "redemption-2",
        token: "invite-token-2",
        redeemer_user_id: "user-ache",
        redeemer_display_name: "阿澈",
        redeemer_username: "ache",
      }),
    ];
    sdk.group.mockResolvedValue({
      sync: async () => {}, members: async () => [], messages: async () => [], addMembersByIdentifiers: vi.fn(),
    });
    await renderRoom();

    expect(container.querySelector(".wb-mobile-command-deck")?.textContent).toContain("解锁房间");

    await unlock();
    await advance();

    const cards = () => [...container.querySelectorAll<HTMLElement>(".wb-decision-card")];
    expect(cards().filter((card) => card.textContent?.includes("林溪"))).toHaveLength(1);
    expect(cards().filter((card) => card.textContent?.includes("阿澈"))).toHaveLength(1);
    expect(container.querySelector(".wb-permission-dock")).toBeNull();
    expect(container.querySelector(".wb-mobile-command-deck")?.textContent ?? "").not.toContain("拍板审批");

    const approve = cards().find((card) => card.textContent?.includes("林溪"))
      ?.querySelector<HTMLButtonElement>(".wb-decision-card__actions button:last-child");
    expect(approve?.textContent).toBe("同意");
    await act(async () => approve?.click());
    await advance();
    await advance();

    expect(calls("/api/v1/rooms/room/redemptions/redemption-1/approve")).toHaveLength(1);
    expect(cards().filter((card) => card.textContent?.includes("林溪"))).toHaveLength(0);
    expect(cards().filter((card) => card.textContent?.includes("阿澈"))).toHaveLength(1);
  });

  it("keeps the composer directly reachable beside a pending inline decision on mobile", async () => {
    setViewportWidth(390);
    redemptionRows = [pendingRedemption()];
    sdk.group.mockResolvedValue({
      sync: async () => {}, members: async () => [], messages: async () => [], addMembersByIdentifiers: vi.fn(),
    });
    await renderRoom();
    await unlock();
    await advance();

    expect(container.querySelectorAll(".wb-decision-card")).toHaveLength(1);
    const composer = container.querySelector<HTMLTextAreaElement>('textarea[aria-label="输入消息"]');
    expect(composer).not.toBeNull();
    expect(composer?.closest("[hidden]")).toBeNull();
    await act(async () => composer?.focus());
    expect(document.activeElement).toBe(composer);
    expect(container.querySelectorAll(".wb-decision-card")).toHaveLength(1);
  });

  it("cancels a pending decision focus callback when the room unmounts", async () => {
    roomTransport = "hub";
    redemptionRows = [pendingRedemption()];
    const focusSpy = vi.spyOn(HTMLElement.prototype, "focus");
    await renderRoom("/rooms/room?focus=approval&redemption=redemption-1");
    await advance();
    await advance();
    expect(container.querySelectorAll(".wb-decision-card")).toHaveLength(1);
    act(() => root.render(null));
    focusSpy.mockClear();

    await act(async () => vi.advanceTimersByTimeAsync(250));
    expect(focusSpy).not.toHaveBeenCalled();
  });

});
