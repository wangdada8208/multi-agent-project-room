// @vitest-environment jsdom
import { act, useEffect, useMemo } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMessageSearch } from "../../hooks/room/useMessageSearch";
import type { DisplayMessage, RawXmtpMessage } from "../../lib/domain/displayMessages";
import { searchMessages } from "../../lib/api";
import { RoomSearch } from "./RoomSearch";

vi.mock("../../lib/api", () => ({ searchMessages: vi.fn() }));

const createdAt = "2026-11-29T08:00:00.000Z";
const rawMessages: RawXmtpMessage[] = [
  { id: "message-1", senderInboxId: "sender-inbox", content: "这里有一条 needle 消息", createdAt },
];
const displayMessage: DisplayMessage = {
  id: "message-1",
  room_id: "room",
  sender_id: "sender-inbox",
  sender_type: "human",
  sender_name: "小周",
  content: "这里有一条 needle 消息",
  msg_type: "text",
  created_at: createdAt,
  actor: "human",
  sourceSubtitle: "协作者",
  xmtpSenderInboxId: "sender-inbox",
};

const defaultDisplayMessages = [displayMessage];

function Harness({ onSelectMessage, messages = rawMessages, transport = "xmtp", displayMessages = defaultDisplayMessages }: {
  onSelectMessage: (messageId: string, query?: string) => void;
  messages?: RawXmtpMessage[];
  transport?: "hub" | "xmtp";
  displayMessages?: DisplayMessage[];
}) {
  const displayById = useMemo(() => new Map(displayMessages.map((message) => [message.id, message])), [displayMessages]);
  const search = useMessageSearch({
    roomId: "room", transport, groupId: "group", rawMessages: messages, displayById,
  });
  useEffect(() => {
    search.setShowSearch(true);
  }, [search.setShowSearch]);
  return <RoomSearch search={search} encrypted={transport === "xmtp"} onSelectMessage={onSelectMessage} />;
}


function staticSearch(overrides: Partial<ReturnType<typeof useMessageSearch>> = {}): ReturnType<typeof useMessageSearch> {
  return {
    searchQuery: "没有命中",
    setSearchQuery: vi.fn(),
    showSearch: true,
    setShowSearch: vi.fn(),
    searchResults: [],
    isSearching: false,
    searchSender: "",
    setSearchSender: vi.fn(),
    xmtpSenderOptions: [],
    handleSearch: vi.fn(async () => {}),
    closeSearch: vi.fn(),
    searchError: "",
    totalMatches: overrides.searchResults?.length ?? 0,
    range: null,
    loadMore: vi.fn(),
    ...overrides,
  };
}

describe("RoomSearch mobile structure and result actions", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function renderSearch(onSelectMessage = vi.fn()) {
    await act(async () => root.render(<Harness onSelectMessage={onSelectMessage} />));
    await act(async () => {});
    return onSelectMessage;
  }

  async function typeSearch(value: string) {
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索消息"]');
    if (!input) throw new Error("Missing search input");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => {});
  }

  it("keeps the mobile search input and close button in the first row and filters in the second row", async () => {
    await renderSearch();

    const primary = host.querySelector(".search-bar__primary");
    const controls = host.querySelector(".search-bar__controls");
    expect(primary?.querySelector('input[aria-label="搜索消息"]')).not.toBeNull();
    expect(primary?.querySelector('button[aria-label="关闭搜索"]')).not.toBeNull();
    expect(controls?.querySelector('select[aria-label="按发送者过滤"]')).not.toBeNull();
    expect(controls?.querySelector('button[type="submit"]')?.textContent).toContain("搜索");
  });

  it("renders each result as a button and reports the selected message id", async () => {
    const onSelectMessage = await renderSearch();
    await typeSearch("needle");

    const result = host.querySelector<HTMLButtonElement>(".search-result");
    expect(result?.tagName).toBe("BUTTON");
    expect(result?.textContent).toContain("这里有一条 needle 消息");
    await act(async () => result?.click());
    expect(onSelectMessage).toHaveBeenCalledWith("message-1", "needle");
  });

  it("paginates earlier matches and clears the count and results immediately on blank input", async () => {
    const messages = Array.from({ length: 101 }, (_, index) => ({
      ...rawMessages[0], id: `message-${index}`, createdAt: new Date(Date.parse(createdAt) - index * 86_400_000).toISOString(),
    }));
    await act(async () => root.render(<Harness onSelectMessage={vi.fn()} messages={messages} />));
    await typeSearch("needle");
    expect(host.querySelectorAll(".search-result")).toHaveLength(100);
    expect(host.textContent).toContain("找到 101 条结果，已显示最近 100 条");
    const loadMore = [...host.querySelectorAll("button")].find((button) => button.textContent === "加载更早的结果");
    await act(async () => loadMore?.click());
    expect(host.querySelectorAll(".search-result")).toHaveLength(101);

    await typeSearch("   ");
    expect(host.querySelectorAll(".search-result")).toHaveLength(0);
    expect(host.textContent).not.toContain("找到 101 条结果");
    expect(host.textContent).toContain("已加载的 101 条消息");
  });

  it("ignores a Hub result that resolves after the user clears the query", async () => {
    let resolveSearch: (messages: Awaited<ReturnType<typeof searchMessages>>) => void = () => {};
    vi.mocked(searchMessages).mockImplementationOnce(() => new Promise((resolve) => { resolveSearch = resolve; }));
    await act(async () => root.render(<Harness onSelectMessage={vi.fn()} transport="hub" />));
    await typeSearch("needle");
    await act(async () => host.querySelector("form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(searchMessages).toHaveBeenCalledWith("room", "needle");

    await typeSearch("");
    await act(async () => { resolveSearch([displayMessage]); });
    expect(host.querySelector(".search-result")).toBeNull();
    expect(host.textContent).not.toContain("找到 1 条结果");
  });

  it("shows a clear empty state after a search finds nothing", async () => {
    await renderSearch();
    await typeSearch("完全不存在的词");

    expect(host.textContent).toContain("没有找到");
  });

  it("waits for a hub search submission before showing empty state and resets it when closed", async () => {
    const search = staticSearch();
    await act(async () => root.render(<RoomSearch search={search} encrypted={false} onSelectMessage={vi.fn()} />));

    expect(host.textContent).not.toContain("没有找到相关消息，试试换个关键词");
    const form = host.querySelector("form");
    await act(async () => form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(search.handleSearch).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("没有找到");

    await act(async () => root.render(<RoomSearch search={{ ...search, showSearch: false }} encrypted={false} onSelectMessage={vi.fn()} />));
    await act(async () => root.render(<RoomSearch search={search} encrypted={false} onSelectMessage={vi.fn()} />));
    expect(host.textContent).not.toContain("没有找到相关消息，试试换个关键词");
  });

  it("moves between the search input and results with arrow keys", async () => {
    await renderSearch();
    await typeSearch("needle");

    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索消息"]');
    const result = host.querySelector<HTMLButtonElement>(".search-result");
    expect(input).not.toBeNull();
    expect(result).not.toBeNull();

    await act(async () => input?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true })));
    expect(document.activeElement).toBe(result);

    await act(async () => result?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true, cancelable: true })));
    expect(document.activeElement).toBe(input);

    await act(async () => input?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true, cancelable: true })));
    expect(document.activeElement).toBe(result);
  });

  it("marks the fixed-seed match inside the compact result excerpt", async () => {
    await renderSearch();
    await typeSearch("needle");

    const result = host.querySelector<HTMLButtonElement>(".search-result");
    const marks = [...(result?.querySelectorAll("mark.wb-search-mark") ?? [])];
    expect(marks).toHaveLength(1);
    expect(marks[0]?.textContent).toBe("needle");
    expect(host.textContent).toContain("Enter 下一条");
  });

  it("cycles fixed-seed results forward and backward with Enter and Shift+Enter", async () => {
    const fixedMessages = [
      { id: "fixed-newest", senderInboxId: "sender-inbox", content: "needle 最新", createdAt: "2026-11-29T10:00:00.000Z" },
      { id: "fixed-middle", senderInboxId: "sender-inbox", content: "needle 中间", createdAt: "2026-11-29T09:00:00.000Z" },
      { id: "fixed-oldest", senderInboxId: "sender-inbox", content: "needle 最早", createdAt: "2026-11-29T08:00:00.000Z" },
    ];
    const fixedDisplay = fixedMessages.map((message, index) => ({
      ...displayMessage,
      id: message.id,
      content: message.content,
      created_at: message.createdAt,
      sender_name: `固定成员${index + 1}`,
    }));
    const onSelectMessage = vi.fn();
    await act(async () => root.render(<Harness onSelectMessage={onSelectMessage} messages={fixedMessages} displayMessages={fixedDisplay} />));
    await typeSearch("needle");
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索消息"]');
    expect(input).not.toBeNull();

    await act(async () => input?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
    expect(onSelectMessage).toHaveBeenNthCalledWith(1, "fixed-newest", "needle");
    expect(host.querySelector('.search-result[aria-current="location"]')?.textContent).toContain("needle 最新");

    await act(async () => input?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
    expect(onSelectMessage).toHaveBeenNthCalledWith(2, "fixed-middle", "needle");

    await act(async () => input?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true })));
    expect(onSelectMessage).toHaveBeenNthCalledWith(3, "fixed-newest", "needle");
    expect(host.textContent).toContain("第 1 条");
  });

  it("moves to the previous fixed-seed result relative to a focused result with Shift+Enter", async () => {
    const fixedMessages = [
      { id: "fixed-newest", senderInboxId: "sender-inbox", content: "needle 最新", createdAt: "2026-11-29T10:00:00.000Z" },
      { id: "fixed-middle", senderInboxId: "sender-inbox", content: "needle 中间", createdAt: "2026-11-29T09:00:00.000Z" },
      { id: "fixed-oldest", senderInboxId: "sender-inbox", content: "needle 最早", createdAt: "2026-11-29T08:00:00.000Z" },
    ];
    const fixedDisplay = fixedMessages.map((message) => ({
      ...displayMessage,
      id: message.id,
      content: message.content,
      created_at: message.createdAt,
    }));
    const onSelectMessage = vi.fn();
    await act(async () => root.render(<Harness onSelectMessage={onSelectMessage} messages={fixedMessages} displayMessages={fixedDisplay} />));
    await typeSearch("needle");
    const middle = host.querySelectorAll<HTMLButtonElement>(".search-result")[1];

    await act(async () => middle?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true })));

    expect(onSelectMessage).toHaveBeenCalledWith("fixed-newest", "needle");
    expect(host.querySelector('.search-result[aria-current="location"]')?.textContent).toContain("needle 最新");
  });

  it("closes from the input with Escape without clearing results first", async () => {
    const closeSearch = vi.fn();
    const search = staticSearch({ searchQuery: "needle", searchResults: [displayMessage], closeSearch });
    await act(async () => root.render(<RoomSearch search={search} encrypted={true} onSelectMessage={vi.fn()} />));
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索消息"]');

    await act(async () => input?.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })));

    expect(closeSearch).toHaveBeenCalledTimes(1);
    expect(host.querySelector(".search-result")).not.toBeNull();
  });

  it("states the local-only privacy boundary beside the encrypted coverage note", async () => {
    const search = staticSearch({
      range: { count: 12, oldest: Date.parse("2026-11-29T08:00:00.000Z"), newest: Date.parse("2026-11-29T09:00:00.000Z") },
    });
    await act(async () => root.render(<RoomSearch search={search} encrypted={true} onSelectMessage={vi.fn()} />));
    const coverage = host.querySelector(".search-coverage");
    expect(coverage?.textContent).toContain("已加载的 12 条消息");
    expect(coverage?.textContent).toContain("只在这台电脑已解锁的消息里查找，平台看不到聊天内容");
  });

  it("keeps the same privacy boundary when no messages are loaded yet", async () => {
    const search = staticSearch();
    await act(async () => root.render(<RoomSearch search={search} encrypted={true} onSelectMessage={vi.fn()} />));
    expect(host.querySelector(".search-coverage")?.textContent)
      .toContain("只在这台电脑已解锁的消息里查找，平台看不到聊天内容");
    expect(host.querySelector(".wb-search")?.textContent).not.toMatch(/xmtp|vault|e2ee|payload/iu);
  });

  it("does not show the local-only coverage note for hub transport", async () => {
    const search = staticSearch();
    await act(async () => root.render(<RoomSearch search={search} encrypted={false} onSelectMessage={vi.fn()} />));
    expect(host.querySelector(".search-coverage")).toBeNull();
  });

  it("marks encrypted search with local-only scope and mentions not sending to server", async () => {
    const search = staticSearch({
      range: { count: 4, oldest: Date.parse("2026-12-01T08:00:00.000Z"), newest: Date.parse("2026-12-01T09:00:00.000Z") },
    });
    await act(async () => root.render(<RoomSearch search={search} encrypted={true} onSelectMessage={vi.fn()} />));
    expect(host.querySelector(".wb-search")?.getAttribute("data-search-scope")).toBe("local-only");
    expect(host.querySelector(".wb-search")?.textContent).toContain("仅在本机已解密消息中搜索，不发往服务器");
  });

  it("highlights regex metacharacters safely inside encrypted search results", async () => {
    const specialMessages = [
      { id: "msg-regex", senderInboxId: "sender-inbox", content: "确认参数 [a+b]*(c)? 是否一致", createdAt },
    ];
    const specialDisplay = [
      { ...displayMessage, id: "msg-regex", content: "确认参数 [a+b]*(c)? 是否一致" },
    ];
    await act(async () => root.render(<Harness onSelectMessage={vi.fn()} messages={specialMessages} displayMessages={specialDisplay} />));
    await typeSearch("[a+b]*(c)?");
    const mark = host.querySelector("mark.wb-search-mark");
    expect(mark?.textContent).toBe("[a+b]*(c)?");
  });

  it("ignores Escape while IME composition is active", async () => {
    const closeSearch = vi.fn();
    const search = staticSearch({ searchQuery: "needle", closeSearch });
    await act(async () => root.render(<RoomSearch search={search} encrypted={true} onSelectMessage={vi.fn()} />));
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索消息"]');
    const event = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    Object.defineProperty(event, "isComposing", { value: true });
    await act(async () => input?.dispatchEvent(event));
    expect(closeSearch).not.toHaveBeenCalled();
  });

  it("suggests clearing the sender filter when encrypted search has zero matches with sender selected", async () => {
    const search = staticSearch({ searchQuery: "空词", searchSender: "sender-inbox" });
    await act(async () => root.render(<RoomSearch search={search} encrypted={true} onSelectMessage={vi.fn()} />));
    expect(host.querySelector(".search-empty")?.textContent).toContain("切换回全部发送者");
  });
});
