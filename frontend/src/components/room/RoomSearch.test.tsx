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

function Harness({ onSelectMessage, messages = rawMessages, transport = "xmtp" }: {
  onSelectMessage: (messageId: string) => void;
  messages?: RawXmtpMessage[];
  transport?: "hub" | "xmtp";
}) {
  const displayById = useMemo(() => new Map([[displayMessage.id, displayMessage]]), []);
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
    expect(onSelectMessage).toHaveBeenCalledWith("message-1");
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

});
