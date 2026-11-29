// @vitest-environment jsdom
import { act, useEffect, useMemo } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMessageSearch } from "../../hooks/room/useMessageSearch";
import type { DisplayMessage, RawXmtpMessage } from "../../lib/domain/displayMessages";
import { RoomSearch } from "./RoomSearch";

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

function Harness({ onSelectMessage }: { onSelectMessage: (messageId: string) => void }) {
  const displayById = useMemo(() => new Map([[displayMessage.id, displayMessage]]), []);
  const search = useMessageSearch({
    roomId: "room", transport: "xmtp", groupId: "group", rawMessages, displayById,
  });
  useEffect(() => {
    search.setShowSearch(true);
  }, [search]);
  return <RoomSearch search={search} encrypted onSelectMessage={onSelectMessage} />;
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

  it("shows a clear empty state after a search finds nothing", async () => {
    await renderSearch();
    await typeSearch("完全不存在的词");

    expect(host.textContent).toContain("没有找到相关消息，试试换个关键词");
  });

  it("waits for a hub search submission before showing empty state and resets it when closed", async () => {
    const search = staticSearch();
    await act(async () => root.render(<RoomSearch search={search} encrypted={false} onSelectMessage={vi.fn()} />));

    expect(host.textContent).not.toContain("没有找到相关消息，试试换个关键词");
    const form = host.querySelector("form");
    await act(async () => form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(search.handleSearch).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("没有找到相关消息，试试换个关键词");

    await act(async () => root.render(<RoomSearch search={{ ...search, showSearch: false }} encrypted={false} onSelectMessage={vi.fn()} />));
    await act(async () => root.render(<RoomSearch search={search} encrypted={false} onSelectMessage={vi.fn()} />));
    expect(host.textContent).not.toContain("没有找到相关消息，试试换个关键词");
  });
});
